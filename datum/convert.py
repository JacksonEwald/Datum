"""Turning an older shape (rectangle, circle, slot, polygon, outline) into a sketch.

The sketch comes out exactly the same shape, held by rules, and fully fixed. Its
sizes keep their named sizes and sums. The sides get new names (side-1, side-2...),
so whatever later steps were told to use is renamed to match, and nothing after
it notices the change.
"""

import math
import re
from dataclasses import fields, replace

from datum.errors import DesignError
from datum.model import (
    Circle, EdgeRef, FaceRef, Outline, Piece, Polygon, Rectangle, Rule, Sketch, Slot, Spot,
    plain_number,
)

TURNS_INTO_SKETCH = (Rectangle, Circle, Slot, Polygon, Outline)
MARK = 1.0  # the diameter of the small guide circle that marks a shape's middle
LEVEL_WITHIN = 1e-9  # degrees


class _Maker:
    """Collects points, pieces and rules, numbering them from 1."""

    def __init__(self, step):
        self.step = step
        self.spots, self.pieces, self.rules, self.sums = [], [], [], {}

    def spot(self, x, y) -> int:
        number = len(self.spots) + 1
        self.spots.append(Spot(number, round(x, 9) + 0.0, round(y, 9) + 0.0))
        return number

    def piece(self, kind, spots, radius=0.0, guide=False, number=None) -> int:
        number = number or len(self.pieces) + 1
        self.pieces.append(Piece(number, kind, tuple(spots), radius, guide or self.step.guide))
        return number

    def rule(self, kind, *things, total=None) -> int:
        """`total` is the sum for its size, as text, if it has one."""
        number = len(self.rules) + 1
        self.rules.append(Rule(number, kind, tuple(things)))
        if total:
            self.sums[f"rules.{number}.value"] = total
        return number

    def middle_mark(self, ends, x_total, y_total) -> None:
        """A guide line between two points, and a small guide circle in its middle,
        placed at the step's X and Y. Changing a size then keeps the shape centred."""
        line = self.piece("line", ends, guide=True)
        mark = self.piece("circle", [self.spot(self.step.x, self.step.y)], MARK / 2, guide=True)
        self.rule("centred", f"p{mark}", f"p{line}")
        self.rule("x", f"p{mark}", total=x_total)
        self.rule("y", f"p{mark}", total=y_total)
        self.rule("diameter", f"p{mark}")

    def facing(self, line, start, turn) -> None:
        """Holds which way a line points: level, upright, or at an angle to a level guide."""
        turn = turn % 180
        if min(turn, 180 - turn) < LEVEL_WITHIN:
            self.rule("horizontal", f"p{line}")
        elif abs(turn - 90) < LEVEL_WITHIN:
            self.rule("vertical", f"p{line}")
        else:
            x, y = self.spots[start - 1].x, self.spots[start - 1].y
            level = self.piece("line", [start, self.spot(x + 10, y)], guide=True)
            self.rule("horizontal", f"p{level}")
            self.rule("length", f"p{level}")
            self.rule("angle", f"p{line}", f"p{level}")

    def sketch(self) -> Sketch:
        from datum.sketch_edit import measure  # the sizes are exactly what's there now

        sketch = Sketch(self.step.id, spots=tuple(self.spots), pieces=tuple(self.pieces))
        rules = []
        for rule in self.rules:
            value = measure(rule.kind, rule.things, replace(sketch, rules=tuple(rules)))
            if rule.kind == "diameter" and value == 0:
                value = MARK
            rules.append(replace(rule, value=round(value, 9) + 0.0))
        return replace(sketch, rules=tuple(rules), sums=tuple(sorted(self.sums.items())))


def _part(step, setting) -> str:
    """A setting's sum in brackets, or its number."""
    text = step.sum_for(setting)
    return f"({text})" if text else plain_number(step.size(setting))


def _total(step, settings, make) -> str | None:
    """A sum built from some settings, only if any of them has a sum of its own."""
    if not any(step.sum_for(s) for s in settings):
        return None
    return make(*(_part(step, s) for s in settings))


def _refuse_sums(step, settings, why) -> None:
    for setting in settings:
        if step.sum_for(setting):
            raise DesignError(f"{step.called}: {setting} uses a named size, and {why}")


def as_sketch(step) -> tuple[Sketch, dict[str, str]]:
    """The same shape as a sketch, and what each old side is called now."""
    if not isinstance(step, TURNS_INTO_SKETCH):
        raise DesignError(f"A {step.title.lower()} can't be turned into a sketch.")
    make = _Maker(step)
    if isinstance(step, Rectangle):
        renames = _rectangle(step, make)
    elif isinstance(step, Circle):
        renames = _circle(step, make)
    elif isinstance(step, Slot):
        renames = _slot(step, make)
    elif isinstance(step, Polygon):
        renames = _polygon(step, make)
    else:
        renames = _outline(step, make)
    return make.sketch(), renames


def _rectangle(step, make) -> dict:
    x, y, w, d = step.x, step.y, step.width / 2, step.depth / 2
    corners = [make.spot(x + a * w, y + b * d) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    sides = [make.piece("line", (corners[i], corners[(i + 1) % 4])) for i in range(4)]
    make.rule("horizontal", f"p{sides[0]}")
    make.rule("vertical", f"p{sides[1]}")
    make.rule("horizontal", f"p{sides[2]}")
    make.rule("vertical", f"p{sides[3]}")
    make.rule("width", f"p{sides[0]}", total=step.sum_for("width"))
    make.rule("height", f"p{sides[1]}", total=step.sum_for("depth"))
    make.middle_mark((corners[0], corners[2]), step.sum_for("x"), step.sum_for("y"))
    return dict(zip(("side-low", "side-right", "side-high", "side-left"),
                    (f"side-{n}" for n in sides)))


def _circle(step, make) -> dict:
    circle = make.piece("circle", [make.spot(step.x, step.y)], step.diameter / 2)
    make.rule("diameter", f"p{circle}", total=step.sum_for("diameter"))
    make.rule("x", f"p{circle}", total=step.sum_for("x"))
    make.rule("y", f"p{circle}", total=step.sum_for("y"))
    return {"side": f"side-{circle}"}


def _turned(step):
    turn = math.radians(step.turn)
    across, up = (math.cos(turn), math.sin(turn)), (-math.sin(turn), math.cos(turn))
    return lambda a, b: (step.x + a * across[0] + b * up[0], step.y + a * across[1] + b * up[1])


def _slot(step, make) -> dict:
    _refuse_sums(step, ["turn"], "a sketch can't keep that yet.")
    at = _turned(step)
    a, b = (step.length - step.width) / 2, step.width / 2
    corners = [make.spot(*at(p, q)) for p, q in ((-a, -b), (a, -b), (a, b), (-a, b))]
    right, left = make.spot(*at(a, 0)), make.spot(*at(-a, 0))
    low = make.piece("line", (corners[0], corners[1]))
    right_end = make.piece("arc", (right, corners[1], corners[2]))
    high = make.piece("line", (corners[2], corners[3]))
    left_end = make.piece("arc", (left, corners[3], corners[0]))
    for line in (low, high):
        for end in (right_end, left_end):
            make.rule("touching", f"p{line}", f"p{end}")
    make.rule("equal", f"p{right_end}", f"p{left_end}")
    make.rule("diameter", f"p{right_end}", total=step.sum_for("width"))
    make.rule("distance", f"p{left_end}", f"p{right_end}",
              total=_total(step, ["length", "width"], lambda l, w: f"{l} - {w}"))
    make.middle_mark((left, right), step.sum_for("x"), step.sum_for("y"))
    make.facing(make.pieces[-2].number, left, step.turn)  # the guide between the ends
    return dict(zip(("side-low", "side-right", "side-high", "side-left"),
                    (f"side-{n}" for n in (low, right_end, high, left_end))))


def _polygon(step, make) -> dict:
    _refuse_sums(step, ["sides", "turn"], "a sketch can't keep that yet.")
    points = step.points()
    corners = [make.spot(*p) for p in points]
    n = len(corners)
    sides = [make.piece("line", (corners[i], corners[(i + 1) % n])) for i in range(n)]
    around = make.piece("circle", [make.spot(step.x, step.y)],
                        math.dist(points[0], (step.x, step.y)), guide=True)
    for corner in corners:
        make.rule("touching", f"s{corner}", f"p{around}")
    for side in sides[1:]:
        make.rule("equal", f"p{sides[0]}", f"p{side}")
    make.rule("x", f"p{around}", total=step.sum_for("x"))
    make.rule("y", f"p{around}", total=step.sum_for("y"))
    make.rule("distance", f"p{around}", f"p{sides[0]}",
              total=_total(step, ["size"], lambda s: f"{s} / 2"))
    make.facing(sides[0], corners[0], step.turn)
    return {f"side-{i}": f"side-{side}" for i, side in enumerate(sides)}


def _outline(step, make) -> dict:
    _refuse_sums(step, [f"corners.{c.number}.arc" for c in step.corners],
                 "a sketch holds an arc by its radius instead.")
    from datum.sketch_edit import _centre

    sides = step.sides()
    corners = [make.spot(*start) for _, start, _, _ in sides]
    count = len(corners)
    for i, (corner, (number, start, middle, end)) in enumerate(zip(step.corners, sides)):
        here, there = corners[i], corners[(i + 1) % count]
        if not corner.arc:
            make.piece("line", (here, there), number=number)
            continue
        centre = make.spot(*_centre(start, middle, end))
        # An arc goes anticlockwise, so one bulging the other way runs from its end.
        cross = (end[0] - start[0]) * (middle[1] - start[1]) - (end[1] - start[1]) * (middle[0] - start[0])
        ends = (here, there) if cross < 0 else (there, here)
        make.piece("arc", (centre, *ends), number=number)
        make.rule("radius", f"p{number}")
    for corner, spot in zip(step.corners, corners):
        for axis in ("x", "y"):
            setting = f"corners.{corner.number}.{axis}"
            make.rule(axis, f"s{spot}",
                      total=_total(step, [setting, axis], lambda c, o: f"{c} + {o}"))
    return {}


# --- what later steps use -------------------------------------------------------------


def renamer(users, renames):
    """Changes "5.side-low" into "5.side-1" in a face name, for each step in `users`."""
    if not renames or not users:
        return lambda name: name
    sides = "|".join(re.escape(old) for old in sorted(renames, key=len, reverse=True))
    numbers = "|".join(str(n) for n in sorted(users))
    found = re.compile(rf"(?<![0-9])({numbers})\.({sides})(?![a-z0-9-])")
    return lambda name: _in_order(found.sub(lambda m: f"{m.group(1)}.{renames[m.group(2)]}", name))


def _in_order(name) -> str:
    """Names joined with | and + are kept sorted (see build._pair_name), so a renamed
    one has to be sorted again to match what the part will call it."""

    def split(text, mark):
        parts, depth, start = [], 0, 0
        for i, ch in enumerate(text):
            depth += {"(": 1, ")": -1}.get(ch, 0)
            if ch == mark and depth == 0:
                parts.append(text[start:i])
                start = i + 1
        return [*parts, text[start:]]

    def tidy(text):
        if "(" not in text:
            return text
        head, rest = text.split("(", 1)
        inside, tail = rest[: rest.rindex(")")], rest[rest.rindex(")") + 1:]
        return f"{head}({group(inside)}){tail}"

    def group(text):
        return "|".join(sorted("+".join(sorted(tidy(p) for p in split(one, "+")))
                               for one in split(text, "|")))

    return group(name)


def _renamed(value, rename):
    if isinstance(value, FaceRef):
        return replace(value, names=tuple(rename(n) for n in value.names))
    if isinstance(value, EdgeRef):
        return EdgeRef(tuple(rename(n) for n in value.a), tuple(rename(n) for n in value.b))
    if isinstance(value, tuple):
        return tuple(_renamed(v, rename) for v in value)
    return value


def renamed_step(step, rename):
    """The step, using the new names for any faces and edges it was told to use."""
    changes = {}
    for f in fields(step):
        value = getattr(step, f.name)
        new = _renamed(value, rename)
        if new != value:
            changes[f.name] = new
    return replace(step, **changes) if changes else step
