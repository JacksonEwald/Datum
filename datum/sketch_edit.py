"""Changing a sketch: drawing lines, arcs and circles, adding rules, deleting.

Every change gives back a new sketch, so undo is only a list of old ones. Nothing
here knows about the window, which keeps it easy to test.
"""

import math
from dataclasses import replace
from itertools import permutations

from datum.errors import DesignError
from datum.model import RULE_LIMITS, RULES, Piece, Rule, Sketch, Spot, fits
from datum.solver import Clash, solve

LEVEL = math.tan(math.radians(2))  # a line closer to level than this is made level


def _next(items) -> int:
    return 1 + max((item.number for item in items), default=0)


def add_spot(sketch, x, y) -> tuple[Sketch, int]:
    number = _next(sketch.spots)
    spot = Spot(number, round(x, 6) + 0.0, round(y, 6) + 0.0)
    return replace(sketch, spots=(*sketch.spots, spot)), number


def _add_piece(sketch, kind, spots, guide, radius=0.0) -> tuple[Sketch, int]:
    number = _next(sketch.pieces)
    piece = Piece(number, kind, tuple(spots), radius, guide)
    new = replace(sketch, pieces=(*sketch.pieces, piece))
    new.check()
    return new, number


def _add_rules(sketch, rules) -> Sketch:
    for kind, things in rules:
        number = _next(sketch.rules)
        sketch = replace(sketch, rules=(*sketch.rules, Rule(number, kind, tuple(things))))
    return sketch


def add_line(sketch, start, end, guide=False) -> tuple[Sketch, int]:
    """A line between two points. A nearly level or upright one is made exactly so."""
    if start == end:
        raise DesignError("A line needs two different ends.")
    new, number = _add_piece(sketch, "line", (start, end), guide)
    (x1, y1), (x2, y2) = new.where(start), new.where(end)
    dx, dy = abs(x2 - x1), abs(y2 - y1)
    if dy <= LEVEL * dx:
        new = _add_rules(new, [("horizontal", [f"p{number}"])])
    elif dx <= LEVEL * dy:
        new = _add_rules(new, [("vertical", [f"p{number}"])])
    if new.rules != sketch.rules:
        new = _settle(new)
    return new, number


def add_arc(sketch, start, end, through, guide=False) -> tuple[Sketch, int]:
    """An arc from one point to another, going through a third place."""
    a, b = sketch.where(start), sketch.where(end)
    centre = _centre(a, b, through)
    if centre is None:
        raise DesignError("Those three points are in a straight line, so there's no arc. Use a line.")
    # Arcs go anticlockwise. If this one goes the other way, swap its ends.
    first = math.atan2(a[1] - centre[1], a[0] - centre[0])
    last = (math.atan2(b[1] - centre[1], b[0] - centre[0]) - first) % (2 * math.pi)
    middle = (math.atan2(through[1] - centre[1], through[0] - centre[0]) - first) % (2 * math.pi)
    if middle > last:
        start, end = end, start
    new, middle_number = add_spot(sketch, *centre)
    # Snap the ends onto the circle exactly, so the arc is round to start with.
    reach = math.dist(centre, a)
    spots = []
    for spot in new.spots:
        if spot.number in (start, end):
            angle = math.atan2(spot.y - centre[1], spot.x - centre[0])
            spot = replace(spot, x=centre[0] + reach * math.cos(angle),
                           y=centre[1] + reach * math.sin(angle))
        spots.append(spot)
    moved = new.where(start) != a or new.where(end) != b
    new, number = _add_piece(replace(new, spots=tuple(spots)), "arc", (middle_number, start, end), guide)
    if moved:  # rounding moved an end that other lines may have rules about
        new = _settle(new, check=False)
    return new, number


def _centre(a, b, c):
    """The middle of the circle through three points, or None if they're in a line."""
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9 * max(1.0, math.dist(a, b) ** 2):
        return None
    sq = [p[0] ** 2 + p[1] ** 2 for p in (a, b, c)]
    x = (sq[0] * (b[1] - c[1]) + sq[1] * (c[1] - a[1]) + sq[2] * (a[1] - b[1])) / d
    y = (sq[0] * (c[0] - b[0]) + sq[1] * (a[0] - c[0]) + sq[2] * (b[0] - a[0])) / d
    return x, y


def add_circle(sketch, centre, radius, guide=False) -> tuple[Sketch, int]:
    if radius < 0.005:
        raise DesignError("That circle is too small to make.")
    return _add_piece(sketch, "circle", (centre,), guide, round(radius, 6))


def _settle(sketch, check=True) -> Sketch:
    """Move the points so the rules are true. If they can't be, keep it as it was."""
    try:
        return solve(sketch, look=False).sketch
    except Clash:
        if check:
            raise
        return sketch


# --- rules --------------------------------------------------------------------------


def choices(sketch, picked) -> list[str]:
    """The rules that can be about the picked things, in the order they're shown."""
    picked = tuple(picked)
    if len(picked) > 3:
        return []
    return [kind for kind in RULES if _ordered(kind, picked, sketch) is not None]


def _ordered(kind, things, sketch) -> tuple | None:
    """The things in the order the rule takes them, whichever order they were picked in."""
    things = tuple(things)
    return next((o for o in permutations(things) if fits(kind, o, sketch)), None)


def measure(kind, things, sketch) -> float:
    """What the size is now, before a rule holds it there."""
    sk = sketch
    kinds = [sk.thing_kind(t) for t in things]

    def point(thing):
        if thing[0] == "s":
            return sk.where(int(thing[1:]))
        return sk.where(sk.piece(int(thing[1:])).spots[0])  # the centre

    def ends(thing):
        return [sk.where(n) for n in sk.piece(int(thing[1:])).spots]

    def radius(thing):
        piece = sk.piece(int(thing[1:]))
        if piece.kind == "circle":
            return piece.radius
        return math.dist(*ends(thing)[:2])

    if kind == "length":
        return math.dist(*ends(things[0]))
    if kind in ("width", "height"):
        a, b = ends(things[0]) if kinds == ["line"] else [point(t) for t in things]
        pick = 0 if kind == "width" else 1
        return abs(b[pick] - a[pick])
    if kind == "distance":
        if "line" not in kinds:
            return math.dist(*(point(t) for t in things))
        if kinds == ["line", "line"]:
            return _off_line(ends(things[0])[0], ends(things[1]))
        spot, line = things if kinds[1] == "line" else things[::-1]
        return _off_line(point(spot), ends(line))
    if kind == "radius":
        return radius(things[0])
    if kind == "diameter":
        return 2 * radius(things[0])
    if kind == "angle":
        from datum.solver import away

        ways = away(sk, *things)
        (a, b), (c, d) = (e if w > 0 else e[::-1] for e, w in zip(map(ends, things), ways))
        first = math.atan2(b[1] - a[1], b[0] - a[0])
        second = math.atan2(d[1] - c[1], d[0] - c[0])
        return abs(math.degrees(math.remainder(second - first, 2 * math.pi)))
    if kind in ("x", "y"):
        return point(things[0])[0 if kind == "x" else 1]
    return 0.0


def _off_line(spot, line) -> float:
    (x1, y1), (x2, y2) = line
    length = math.dist((x1, y1), (x2, y2))
    return abs((x2 - x1) * (y1 - spot[1]) - (x1 - spot[0]) * (y2 - y1)) / length


def add_rule(sketch, kind, things):
    """Returns the solved sketch, or raises Clash naming the rules that fight."""
    things = _ordered(kind, things, sketch) or tuple(things)
    if not fits(kind, things, sketch):
        raise DesignError(f"{RULES[kind][0]} doesn't work with what's picked.")
    if kind == "joined":
        return _join(sketch, *things)
    value = 0.0
    if kind in RULE_LIMITS:
        low, high = RULE_LIMITS[kind]
        value = round(measure(kind, things, sketch), 9) + 0.0  # exactly as it is now
        if not low <= value <= high:
            if kind == "angle":
                raise DesignError("These lines are parallel. Use the Parallel rule instead.")
            raise DesignError(f"{RULES[kind][0]} would be {value:g} here, which can't be made.")
    rule = Rule(_next(sketch.rules), kind, things, value)
    if any(r.kind == kind and set(r.things) == set(things) for r in sketch.rules):
        raise DesignError("That rule is there already.")
    return _solve_keeping_sizes(replace(sketch, rules=(*sketch.rules, rule)))


def _solve_keeping_sizes(sketch):
    """Try moving circles before making them bigger or smaller, because a circle
    that touches a line should go to the line, not swell up to reach it."""
    holds = tuple((f"r{p.number}", p.radius) for p in sketch.pieces if p.kind == "circle")
    if holds:
        try:
            return solve(solve(sketch, keep=holds).sketch)
        except Clash:
            pass
    return solve(sketch)


def _join(sketch, keep, gone):
    """Two points become one: anything that used the second uses the first."""
    a, b = int(keep[1:]), int(gone[1:])
    for piece in sketch.pieces:
        if {a, b} <= set(piece.spots):
            raise DesignError(f"That would shrink {piece.kind} {piece.number} to nothing.")
    joined = Rule(_next(sketch.rules), "joined", (keep, gone))
    moved = solve(replace(sketch, rules=(*sketch.rules, joined)), look=False).sketch
    a, b = int(keep[1:]), int(gone[1:])
    pieces = []
    for piece in moved.pieces:
        spots = tuple(a if n == b else n for n in piece.spots)
        if len(set(spots)) < len(spots):
            raise DesignError(f"That would shrink {piece.kind} {piece.number} to nothing.")
        pieces.append(replace(piece, spots=spots))
    rules = []
    for rule in moved.rules:
        if rule is not joined and rule.number != joined.number:
            things = tuple(keep if t == gone else t for t in rule.things)
            if len(set(things)) == len(things):
                rules.append(replace(rule, things=things))
    spots = tuple(s for s in moved.spots if s.number != b)
    return solve(tidy(replace(moved, spots=spots, pieces=tuple(pieces), rules=tuple(rules))))


def set_value(sketch, number, value):
    """A new size for a rule. Raises if the sketch can't be made like that."""
    rule = sketch.rule(number)
    new = replace(sketch, rules=tuple(
        replace(r, value=float(value)) if r.number == number else r for r in sketch.rules
    ))
    new.check()
    if rule.kind not in RULE_LIMITS:
        raise DesignError("That rule has no size.")
    return solve(new)


# --- deleting and guides ------------------------------------------------------------


def remove(sketch, things) -> Sketch:
    """Delete points, pieces and rules. Anything that needed them goes too."""
    things = set(things)
    gone_spots = {int(t[1:]) for t in things if t[0] == "s"}
    pieces = [p for p in sketch.pieces if f"p{p.number}" not in things
              and not gone_spots & set(p.spots)]
    rules = [r for r in sketch.rules if f"r{r.number}" not in things]
    return tidy(replace(sketch, pieces=tuple(pieces), rules=tuple(rules)))


def tidy(sketch) -> Sketch:
    """Drop points nothing uses, rules about things that are gone, and their sums."""
    used = {n for p in sketch.pieces for n in p.spots}
    spots = tuple(s for s in sketch.spots if s.number in used)
    new = replace(sketch, spots=spots)
    rules = tuple(r for r in new.rules if fits(r.kind, r.things, new))
    new = replace(new, rules=rules)
    sums = tuple((setting, text) for setting, text in new.sums if setting in new.can_size())
    return replace(new, sums=sums)


def set_guide(sketch, things, guide) -> Sketch:
    numbers = {int(t[1:]) for t in things if t[0] == "p"}
    return replace(sketch, pieces=tuple(
        replace(p, guide=guide) if p.number in numbers else p for p in sketch.pieces
    ))


# --- finding things under the mouse -------------------------------------------------------


def nearest(sketch, x, y, reach) -> str | None:
    """The point or piece at x, y, or None. Points win, because they're smaller."""
    best = None
    for spot in sketch.spots:
        far = math.dist((spot.x, spot.y), (x, y))
        if far <= reach and (best is None or far < best[0]):
            best = (far, f"s{spot.number}")
    if best:
        return best[1]
    for piece in sketch.pieces:
        far = _distance_to(piece, sketch, (x, y))
        if far <= reach * 0.8 and (best is None or far < best[0]):
            best = (far, f"p{piece.number}")
    return best[1] if best else None


def _distance_to(piece, sketch, spot) -> float:
    spots = [sketch.where(n) for n in piece.spots]
    if piece.kind == "line":
        (x1, y1), (x2, y2) = spots
        dx, dy = x2 - x1, y2 - y1
        along = max(0.0, min(1.0, ((spot[0] - x1) * dx + (spot[1] - y1) * dy) / (dx * dx + dy * dy)))
        return math.dist(spot, (x1 + along * dx, y1 + along * dy))
    centre = spots[0]
    reach = piece.radius if piece.kind == "circle" else math.dist(centre, spots[1])
    off_circle = abs(math.dist(spot, centre) - reach)
    if piece.kind == "circle":
        return off_circle
    first = math.atan2(spots[1][1] - centre[1], spots[1][0] - centre[0])
    sweep = (math.atan2(spots[2][1] - centre[1], spots[2][0] - centre[0]) - first) % (2 * math.pi)
    angle = (math.atan2(spot[1] - centre[1], spot[0] - centre[0]) - first) % (2 * math.pi)
    if angle <= sweep:
        return off_circle
    return min(math.dist(spot, spots[1]), math.dist(spot, spots[2]))
