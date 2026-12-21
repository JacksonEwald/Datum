"""Works out where a sketch's points go, so that all of its rules are true.

The solving is done by planegcs, FreeCAD's sketch solver. It's C++, so a bad
sketch could crash it, and nothing in Python can catch that. Once the window has
called start(), it runs in its own process, the same way as the geometry: a crash
only takes that process down, and Datum says so and keeps going.

The solver always starts from where the points are now. A sketch can often be
solved two ways, such as an arc bulging in or out, and starting close keeps the
answer close. If it still turns a corner inside out, Datum says no.
"""

import math
import multiprocessing
import sys
from dataclasses import dataclass, replace

from datum.errors import DesignError
from datum.model import RULES, Sketch

CRASHED = "The sketch solver crashed on this. Datum is fine, and nothing was changed."
GAVE_UP = "The sketch solver took too long, so Datum stopped it. Nothing was changed."
CANT = "The rules can't all be true like that."
FLIPPED = "That would turn part of the sketch inside out, so nothing was changed."
LONGEST = 10  # seconds


class Clash(DesignError):
    """Rules that can't all be true together. `rules` are their numbers.

    `fixes` are the rules that would each put it right if taken out on their own,
    and `sketch` is the sketch that was tried, so one of them can be.
    """

    def __init__(self, message, rules=(), fixes=(), sketch=None):
        super().__init__(message)
        self.rules = frozenset(rules)
        self.fixes = tuple(fixes)
        self.sketch = sketch


@dataclass(frozen=True)
class Solved:
    sketch: Sketch
    free: int = 0  # how many ways it can still move. 0 is fully fixed
    fixed: frozenset = frozenset()  # points and pieces that can't move, as "s3" and "p2"
    extra: frozenset = frozenset()  # rules that only repeat what others already say


# --- the solving itself, in whichever process it runs ---------------------------------


class _Problem:
    """One sketch, given to planegcs."""

    def __init__(self, sketch, keep=()):
        from planegcs import Sketch as Solver  # only the solving process needs it

        self.sketch = sketch
        self.s = s = Solver()
        self.points = {spot.number: s.add_point(spot.x, spot.y) for spot in sketch.spots}
        self.lines, self.arcs, self.circles, self.radii = {}, {}, {}, {}
        for piece in sketch.pieces:
            ends = [self.points[n] for n in piece.spots]
            if piece.kind == "line":
                self.lines[piece.number] = s.add_line(*ends)
            elif piece.kind == "circle":
                self.radii[piece.number] = radius = s.add_param(piece.radius)
                self.circles[piece.number] = s.add_circle(ends[0], radius)
            else:
                centre, start, end = (sketch.where(n) for n in piece.spots)
                first = math.atan2(start[1] - centre[1], start[0] - centre[0])
                last = math.atan2(end[1] - centre[1], end[0] - centre[0])
                while last <= first:
                    last += 2 * math.pi
                arc = s.add_arc_cse(*ends, math.dist(centre, start), first, last)
                s.arc_rules(arc)
                self.arcs[piece.number] = arc
        self.tags = {}  # planegcs's number for a rule: our number
        for rule in sketch.rules:
            for tag in self._add(rule):
                self.tags[tag] = rule.number
        for thing, where in keep:  # where something is being dragged to
            self._hold(thing, where)

    def _round(self, number):
        return self.circles.get(number, self.arcs.get(number))

    def _centre(self, thing):
        """A point, or the centre of a circle or arc."""
        if thing[0] == "s":
            return self.points[int(thing[1:])]
        return self.points[self.sketch.piece(int(thing[1:])).spots[0]]

    def _ends(self, thing):
        """The two points of a line, or two points."""
        piece = self.sketch.piece(int(thing[1:]))
        return [self.points[n] for n in piece.spots]

    def _add(self, rule) -> list:
        s, kind, things = self.s, rule.kind, rule.things
        sk = self.sketch
        kinds = [sk.thing_kind(t) for t in things]
        size = rule.value
        fixed = lambda value: s.add_param(value, fixed=True)  # noqa: E731

        if kind == "joined":
            return [s.coincident(*(self._centre(t) for t in things))]
        if kind in ("horizontal", "vertical"):
            if kinds == ["line"]:
                line = self.lines[int(things[0][1:])]
                return [s.horizontal(line) if kind == "horizontal" else s.vertical(line)]
            ends = [self._centre(t) for t in things]
            return [s.horizontal_points(*ends) if kind == "horizontal" else s.vertical_points(*ends)]
        if kind in ("parallel", "square", "angle"):
            one, other = (self.lines[int(t[1:])] for t in things)
            if kind == "parallel":
                return [s.parallel(one, other)]
            if kind == "square":
                return [s.perpendicular(one, other)]
            # At a corner, the angle is the one inside it: between the lines going
            # away from where they meet, whichever way round they were drawn.
            ways = away(sk, *things)
            ends = [e if w > 0 else e[::-1] for e, w in zip((self._ends(t) for t in things), ways)]
            turn = _turn_between(*ends, s)
            angle = math.copysign(math.radians(size), turn) + (math.pi if ways[0] != ways[1] else 0)
            return [s.l2l_angle(one, other, fixed(angle))]
        if kind == "equal":
            if kinds == ["line", "line"]:
                return [s.equal_length(*(self.lines[int(t[1:])] for t in things))]
            one, other = (int(t[1:]) for t in things)
            a, b = kinds
            if a == b == "circle":
                return [s.equal_radius_cc(self.circles[one], self.circles[other])]
            if a == b == "arc":
                return [s.equal_radius_aa(self.arcs[one], self.arcs[other])]
            if a == "arc":
                one, other = other, one
            return [s.equal_radius_ca(self.circles[one], self.arcs[other])]
        if kind == "touching":
            return [self._touching(*things)]
        if kind == "symmetrical":
            one, other, line = things
            return [s.symmetric_line(self._centre(one), self._centre(other),
                                            self.lines[int(line[1:])])]
        if kind == "centred":
            start, end = self._ends(things[1])
            return [s.symmetric_point(start, end, self._centre(things[0]))]
        if kind == "length":
            return [s.p2p_distance(*self._ends(things[0]), fixed(size))]
        if kind in ("width", "height"):
            ends = self._ends(things[0]) if kinds == ["line"] else [self._centre(t) for t in things]
            pick = 0 if kind == "width" else 1
            one, other = (s.get_point_param_ids(e)[pick] for e in ends)
            # Whichever way round they are now, they stay: that's never a guess, because
            # solving starts from here.
            now = [s.get_point(e)[pick] for e in ends]
            return [s.difference(one, other, fixed(size if now[1] >= now[0] else -size))]
        if kind == "distance":
            if "line" not in kinds:
                return [s.p2p_distance(*(self._centre(t) for t in things), fixed(size))]
            if kinds == ["line", "line"]:
                start = self._ends(things[0])[0]
                return [s.p2l_distance(start, self.lines[int(things[1][1:])], fixed(size))]
            point, line = (things if kinds[1] == "line" else things[::-1])
            return [s.p2l_distance(self._centre(point), self.lines[int(line[1:])], fixed(size))]
        if kind in ("diameter", "radius"):
            number = int(things[0][1:])
            value = fixed(size)
            if kinds[0] == "circle":
                add = s.circle_diameter if kind == "diameter" else s.circle_radius
                return [add(self.circles[number], value)]
            add = s.arc_diameter if kind == "diameter" else s.arc_radius
            return [add(self.arcs[number], value)]
        if kind in ("x", "y"):
            add = s.coordinate_x if kind == "x" else s.coordinate_y
            return [add(self._centre(things[0]), fixed(size))]
        raise DesignError(f"Datum doesn't know the rule {kind}.")

    def _touching(self, one, other):
        """A point on a line or round, a line touching a round, or two rounds touching.
        Whether a circle touches another from inside or outside is decided by how
        they are now."""
        s, sk = self.s, self.sketch
        a, b = sk.thing_kind(one), sk.thing_kind(other)
        n, m = int(one[1:]), int(other[1:])
        if a == "point":
            point = self.points[n]
            if b == "line":
                return s.point_on_line(point, self.lines[m])
            if b == "circle":
                return s.point_on_circle(point, self.circles[m])
            return s.point_on_arc(point, self.arcs[m])
        # Where a line or arc ends on the arc it touches, it's held at that point:
        # square to the arc's radius there, or in line with both centres. Touching
        # anywhere along it can't tell how far the end may slide, which leaves the
        # solver guessing how free the sketch is.
        joint = self._joint(n, m) if b == "arc" else None
        if a == "arc" and joint is None:
            joint = self._joint(m, n)
            if joint is not None:
                n, m = m, n
        if joint is not None:
            radius = s.add_line(self._centre(f"p{m}"), self.points[joint])
            if a == "line":
                return s.perpendicular(self.lines[n], radius)
            return s.point_on_line(self._centre(f"p{n}"), radius)
        if a == "line":
            if b == "circle":
                return s.tangent_line_circle(self.lines[n], self.circles[m])
            return s.tangent_line_arc(self.lines[n], self.arcs[m])
        if a == "arc" and b == "circle":
            a, b, n, m = b, a, m, n
        if a == b == "circle":
            return s.tangent_circle_circle(self.circles[n], self.circles[m])
        if a == "circle":
            return s.tangent_circle_arc(self.circles[n], self.arcs[m])
        return s.tangent_arc_arc(self.arcs[n], self.arcs[m])

    def _joint(self, piece, arc):
        """The point where a line or arc ends on an arc's end, if it does."""
        ends = self.sketch.piece(piece).spots[-2:]
        shared = set(ends) & set(self.sketch.piece(arc).spots[1:])
        return min(shared) if len(shared) == 1 else None

    def _hold(self, thing, where) -> None:
        if thing.startswith("r"):  # the size of a circle
            self.s.circle_radius(self.circles[int(thing[1:])], self.s.add_param(where, fixed=True))
        else:
            self.s.fix_point(self.points[int(thing[1:])], *where)

    def solve(self):
        """Returns planegcs's diagnosis, after moving the points if it can."""
        from planegcs import SolveStatus

        status = self.s.solve()
        diagnosis = self.s.diagnose()
        return status in (SolveStatus.Success, SolveStatus.Converged), diagnosis

    def answer(self) -> Sketch:
        sketch = self.sketch
        spots = tuple(
            replace(spot, x=_tidy(self.s.get_point(self.points[spot.number])[0]),
                    y=_tidy(self.s.get_point(self.points[spot.number])[1]))
            for spot in sketch.spots
        )
        pieces = tuple(
            replace(p, radius=_tidy(self.s.get_param(self.radii[p.number])))
            if p.kind == "circle" else p
            for p in sketch.pieces
        )
        return replace(sketch, spots=spots, pieces=pieces)

    def fixed(self, free) -> frozenset:
        """Every point and piece that can't move, found by pinning each one and
        seeing if that takes away any freedom."""
        if free == 0:
            return frozenset(
                [f"s{n}" for n in self.points] + [f"p{p.number}" for p in self.sketch.pieces]
            )
        stuck = set()
        for number, point in self.points.items():
            x, y = self.s.get_point(point)
            tags = self.s.fix_point(point, x, y)
            if self.s.diagnose().dof == free:
                stuck.add(f"s{number}")
            for tag in tags:
                self.s.clear_by_tag(tag)
        sizes = set()
        for number, circle in self.circles.items():
            tag = self.s.set_circle_radius(circle, self.s.get_circle(circle).radius)
            if self.s.diagnose().dof == free:
                sizes.add(number)
            self.s.clear_by_tag(tag)
        for piece in self.sketch.pieces:
            ends = all(f"s{n}" in stuck for n in piece.spots)
            if ends and (piece.kind != "circle" or piece.number in sizes):
                stuck.add(f"p{piece.number}")
        return frozenset(stuck)


def away(sketch, one, other) -> tuple[int, int]:
    """For two lines that meet: 1 if a line is drawn away from the meeting point, -1
    if towards it. Lines that don't meet count as drawn the way they were."""
    a, b = (sketch.piece(int(t[1:])).spots for t in (one, other))
    shared = set(a) & set(b)
    if len(shared) != 1:
        return 1, 1
    corner = shared.pop()
    return (1 if a[0] == corner else -1), (1 if b[0] == corner else -1)


def _turn_between(one, other, s) -> float:
    """The angle from one line to the other, left turns counting as more than 0."""
    (a, b), (c, d) = ([s.get_point(p) for p in ends] for ends in (one, other))
    first = math.atan2(b[1] - a[1], b[0] - a[0])
    second = math.atan2(d[1] - c[1], d[0] - c[0])
    return math.remainder(second - first, 2 * math.pi) or 1.0


def _tidy(value) -> float:
    """Drop the last few digits of rounding, so 40 is saved as 40 and not 40.0000000001."""
    return round(value, 9) + 0.0


def _turns(sketch) -> dict:
    """Which way each corner turns, and which side each arc's centre is on."""
    found = {}
    lines = [p for p in sketch.pieces if p.kind == "line"]
    meeting = {}
    for line in lines:
        for n in line.spots:
            meeting.setdefault(n, []).append(line)
    for corner, there in meeting.items():
        if len(there) != 2:
            continue
        a = next(n for n in there[0].spots if n != corner)
        b = next(n for n in there[1].spots if n != corner)
        found[("corner", corner)] = _side(*(sketch.where(n) for n in (a, corner, b)))
    for arc in (p for p in sketch.pieces if p.kind == "arc"):
        centre, start, end = (sketch.where(n) for n in arc.spots)
        found[("arc", arc.number)] = _side(start, end, centre)
    return found


def _side(a, b, c) -> int:
    """Is c to the left of the line from a to b (1), the right (-1), or on it (0)?"""
    cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    scale = max(math.dist(a, b) * math.dist(a, c), 1e-12)
    return 0 if abs(cross) < 1e-6 * scale else (1 if cross > 0 else -1)


def _work(sketch, keep=(), look=True):
    """Solve in this process. Returns ("ok", Solved) or ("no", message, rule numbers)."""
    problem = _Problem(sketch, keep)
    good, diagnosis = problem.solve()
    clashing = {problem.tags[t] for t in diagnosis.conflicting if t in problem.tags}
    if not good or clashing:
        if not keep:
            return "no", CANT, sorted(clashing), _fixes(sketch, clashing)
        return "no", "That can't move there.", []
    answer = _checked(sketch, problem)
    if isinstance(answer, str):
        return "no", answer, []
    if keep:  # while dragging, only where things go matters
        return "ok", Solved(answer)
    problem = _Problem(answer)  # look at the answer itself, without the drag
    _, diagnosis = problem.solve()
    extra = diagnosis.redundant + diagnosis.partially_redundant
    free = diagnosis.dof
    return "ok", Solved(
        answer,
        free,
        problem.fixed(free) if look else frozenset(),
        frozenset(problem.tags[t] for t in extra if t in problem.tags),
    )


def _checked(sketch, problem):
    """The answer, or what's wrong with it: a corner turned inside out, or a piece
    too small to make."""
    answer = problem.answer()
    before, after = _turns(sketch), _turns(answer)
    if any(before[k] and after.get(k) and before[k] != after[k] for k in before):
        return FLIPPED
    try:
        answer.check()
    except DesignError as error:
        return str(error)
    return answer


MOST_TO_TRY = 300  # rules; past this, finding which one to take out would be slow


def _fixes(sketch, clashing) -> list[int]:
    """The rules that would each put it right if taken out on their own. Tries the
    ones the solver says are fighting, or every rule if it couldn't say."""
    numbers = sorted(clashing) or [r.number for r in sketch.rules]
    if len(numbers) > MOST_TO_TRY:
        return []
    found = []
    for number in numbers:
        fewer = replace(sketch, rules=tuple(r for r in sketch.rules if r.number != number))
        problem = _Problem(fewer)
        good, diagnosis = problem.solve()
        if good and not diagnosis.conflicting and not isinstance(_checked(fewer, problem), str):
            found.append(number)
    return found


# --- the separate process ----------------------------------------------------------------


def serve(pipe) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.kernel32.SetErrorMode(0x0003)  # no "stopped working" box if it crashes
    while True:
        try:
            asked = pipe.recv()
        except (EOFError, OSError):
            return
        try:
            pipe.send(_work(*asked))
        except DesignError as error:
            pipe.send(("no", str(error), []))
        except Exception as error:  # a sketch planegcs can't take
            pipe.send(("no", f"{CANT} ({error})", []))


class _Process:
    def __init__(self):
        context = multiprocessing.get_context("spawn")  # copying the window would be bad
        self.pipe, theirs = context.Pipe()
        self.process = context.Process(target=serve, args=(theirs,), daemon=True)
        self.process.start()
        theirs.close()

    def ask(self, asked):
        message = GAVE_UP
        try:
            self.pipe.send(asked)
            waited = 0.0
            while waited < LONGEST:
                if self.pipe.poll(0.05):
                    return self.pipe.recv()
                # On Windows a crashed process doesn't close the pipe straight away,
                # so look for it, rather than waiting all this time for nothing.
                if not self.process.is_alive():
                    message = CRASHED
                    break
                waited += 0.05
        except (EOFError, OSError, BrokenPipeError):
            message = CRASHED
        self.stop()
        return "crashed", message, []

    def stop(self) -> None:
        self.process.kill()
        self.process.join(5)
        self.pipe.close()


_process = None
_in_use = False


def start() -> None:
    """Solve in a separate process from now on. Takes a moment, so do it early."""
    global _process, _in_use
    _in_use = True
    if _process is None:
        _process = _Process()


def stop() -> None:
    global _process, _in_use
    _in_use = False
    if _process is not None:
        _process.stop()
        _process = None


def solve(sketch, keep=(), look=True) -> Solved:
    """Where every point goes. `keep` holds things where they're being dragged to:
    ("s3", (x, y)) for a point, or ("r5", radius) for a circle. `look` also finds
    what's fixed, which takes a little longer.

    Raises Clash if the rules can't all be true, saying which ones if it knows.
    """
    global _process
    if not sketch.pieces and not sketch.spots:
        return Solved(sketch)
    asked = (sketch, tuple(keep), look)
    if _in_use:
        if _process is None:
            _process = _Process()
        answer = _process.ask(asked)
        if answer[0] == "crashed":
            _process = None  # a fresh one next time
    else:
        answer = _work(*asked)
    if answer[0] == "ok":
        return answer[1]
    _, message, rules, *rest = answer
    fixes = rest[0] if rest else []
    if fixes:
        names = in_words([describe_rule(sketch.rule(n), sketch) for n in fixes], most=4)
        message = f"These rules can't all be true. Taking out any one of these would fix it: {names}."
    elif rules:
        names = in_words([describe_rule(sketch.rule(n), sketch) for n in rules])
        message = f"These rules can't all be true: {names}."
    raise Clash(message, rules, fixes, sketch)


# --- words ---------------------------------------------------------------------------


def describe_thing(thing, sketch, centre=False) -> str:
    kind = sketch.thing_kind(thing)
    if kind in ("line", "arc", "circle") and sketch.piece(int(thing[1:])).guide:
        kind = f"guide {kind}"  # so it's clear it isn't part of the shape
    if centre and kind and kind.endswith(("circle", "arc")):
        return f"centre of {kind} {thing[1:]}"
    if kind == "point":
        number = int(thing[1:])
        middle = next((p for p in sketch.pieces if p.kind != "line" and p.spots[0] == number), None)
        if middle is not None:
            guide = "guide " if middle.guide else ""
            return f"centre of {guide}{middle.kind} {middle.number}"
    return f"{kind} {thing[1:]}" if kind else "something deleted"


def describe_rule(rule, sketch) -> str:
    """"Length of line 3", or "Parallel: line 2 and line 5"."""
    title = RULES[rule.kind][0]
    centre = rule.kind in ("x", "y", "symmetrical", "centred")  # a circle's centre
    words = [describe_thing(t, sketch, centre) for t in rule.things]
    if rule.kind == "symmetrical":
        return f"{title}: {in_words(words[:2])} about {words[2]}"
    if rule.kind == "centred":
        return f"{title}: {words[0]} in the middle of {words[1]}"
    things = in_words(words)
    if rule.kind in ("length", "diameter", "radius", "width", "height", "x", "y"):
        if len(rule.things) == 1:
            return f"{title} of {things}"
    if rule.kind == "distance":
        return f"Distance between {things}"
    return f"{title}: {things}"


def in_words(things, most=6) -> str:
    things = list(things)
    if len(things) > most:
        things = [*things[:most - 1], f"{len(things) - most + 1} more"]
    return things[0] if len(things) == 1 else f"{', '.join(things[:-1])} and {things[-1]}"
