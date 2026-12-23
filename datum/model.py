"""The design: a list of steps, with undo and saving.

A step only remembers its settings. The solid is worked out from the steps in
build.py, so any size can be changed later. Nothing in here knows about windows
or OpenCascade. All sizes are in millimetres.
"""

import json
import math
import os
import re
import time
from dataclasses import asdict, dataclass, field, fields, replace
from typing import ClassVar, NamedTuple

from datum import hardware, kit
from datum.errors import DesignError
from datum.sums import LONGEST_SUM, names_in, swap_name, unknown, work_out

# 2 added faces, edges, pockets, rounding and hollow parts.
# 3 added outlines, polygons, guides, repeats and mirrors.
# 4 added names and switching off.
# 5 added named sizes, and sums that use them. Older files still open.
# 6 added sketches held together by rules.
# 7 added the touching, symmetrical and centred rules.
# 8 added screw holes and the printer correction.
# 9 added kit parts.
FORMAT_VERSION = 9
# Settings that older versions didn't have. Their steps get the normal value.
ADDED_IN = {"on": 2, "guide": 3, "name": 4, "off": 4, "sums": 5,
            "screw": 8, "fit": 8, "style": 8, "correction": 8}

BIGGEST = 2000.0
SIZE = (0.01, BIGGEST)
PLACE = (-BIGGEST, BIGGEST)
COUNT = (1, 20)
TURN = (-180.0, 180.0)
MOST_COPIES = 400
LONGEST_NAME = 60
LONGEST_SIZE_NAME = 40
MOST_SIZES = 500


# Which steps a face's name mentions: "6.in(2.end)" mentions steps 6 and 2.
_STEP_IN_NAME = re.compile(r"(\d+)\.")
_NAME = re.compile(r"[0-9a-z.()|+-]{3,4000}")


def _steps_in(name) -> set[int]:
    return {int(n) for n in _STEP_IN_NAME.findall(name)}


def _order_in(name) -> list[tuple[int, int]]:
    """Which steps had to come before which: "6.in(2.end)" says 2 came before 6."""
    found, around, last = [], [], None
    for number, bracket in re.findall(r"(\d+)\.|([()])", name):
        if number:
            last = int(number)
            found += [(last, outer) for outer in around]
        elif bracket == "(":
            around.append(last)
        elif around:
            around.pop()
    return found


@dataclass(frozen=True)
class FaceRef:
    """A face of the part, remembered by which step made it (see naming.py)."""

    names: tuple[str, ...]
    label: str = ""  # only for showing: "Top", "Front"...

    def made_by(self) -> set[int]:
        return {step_id for name in self.names for step_id in _steps_in(name)}


@dataclass(frozen=True)
class EdgeRef:
    """An edge, remembered as the place where two faces meet."""

    a: tuple[str, ...]
    b: tuple[str, ...]

    def made_by(self) -> set[int]:
        return FaceRef(self.a).made_by() | FaceRef(self.b).made_by()


@dataclass(frozen=True)
class _Step:
    name: str = field(default="", kw_only=True)  # what I called it, or nothing
    off: bool = field(default=False, kw_only=True)
    # Settings that are worked out from named sizes, as (setting, sum). The setting
    # itself always holds the answer, so nothing else has to know about sums.
    sums: tuple[tuple[str, str], ...] = field(default=(), kw_only=True)

    @property
    def called(self) -> str:
        return self.name or self.title

    def sum_for(self, setting) -> str:
        """The sum behind a setting, or nothing if it's a plain number."""
        return dict(self.sums).get(setting, "")

    def size(self, setting):
        """One number. Corners of an outline are called "corners.3.x"."""
        if setting.startswith("corners."):
            _, number, name = setting.split(".")
            return getattr(next(c for c in self.corners if c.number == int(number)), name)
        return getattr(self, setting)

    def with_sizes(self, sizes) -> "_Step":
        """The same step with some of its numbers changed."""
        plain, corners = {}, {}
        for setting, value in sizes.items():
            if setting.startswith("corners."):
                _, number, name = setting.split(".")
                corners.setdefault(int(number), {})[name] = value
            else:
                plain[setting] = value
        if corners:
            plain["corners"] = tuple(replace(c, **corners.get(c.number, {})) for c in self.corners)
        return replace(self, **plain)

    def can_size(self) -> list[str]:
        """Every setting that's a number, so it can be worked out from a sum."""
        found = list(self.limits)
        for corner in getattr(self, "corners", ()):
            found += [f"corners.{corner.number}.{name}" for name in ("x", "y", "arc")]
        return found

    def check(self) -> None:
        """Rules about several settings together."""

    def refs(self) -> tuple:
        """The faces and edges this step was told to use."""
        return ()

    def works_on(self) -> int | None:
        """The earlier step this one was made from."""
        return getattr(self, "sketch", getattr(self, "target", None))

    def faces_needed(self) -> list[tuple[str, ...]]:
        """Every face it has to find. Each can go by any one of its names."""
        found = []
        for ref in self.refs():
            found += [ref.names] if isinstance(ref, FaceRef) else [ref.a, ref.b]
        return found


class _OnFace(_Step):
    def refs(self) -> tuple:
        return (self.on,) if self.on else ()

    def centred_on(self, x, y) -> dict:
        """The settings that put its middle here."""
        return {"x": x, "y": y}


@dataclass(frozen=True)
class Rectangle(_OnFace):
    kind: ClassVar[str] = "rectangle"
    title: ClassVar[str] = "Rectangle"
    limits: ClassVar[dict] = {"width": SIZE, "depth": SIZE, "x": PLACE, "y": PLACE}

    id: int
    width: float = 60.0
    depth: float = 40.0
    x: float = 0.0
    y: float = 0.0
    on: FaceRef | None = None  # None means the ground
    guide: bool = False  # only helps with drawing, and never becomes part of the solid

    def summary(self) -> str:
        return f"{self.width:g} × {self.depth:g} mm"


@dataclass(frozen=True)
class Circle(_OnFace):
    kind: ClassVar[str] = "circle"
    title: ClassVar[str] = "Circle"
    limits: ClassVar[dict] = {"diameter": SIZE, "x": PLACE, "y": PLACE}

    id: int
    diameter: float = 30.0
    x: float = 0.0
    y: float = 0.0
    on: FaceRef | None = None  # None means the ground
    guide: bool = False  # only helps with drawing, and never becomes part of the solid

    def summary(self) -> str:
        return f"{self.diameter:g} mm across"


@dataclass(frozen=True)
class Slot(_OnFace):
    """A rectangle with round ends."""

    kind: ClassVar[str] = "slot"
    title: ClassVar[str] = "Slot"
    limits: ClassVar[dict] = {
        "length": SIZE, "width": SIZE, "turn": TURN, "x": PLACE, "y": PLACE,
    }

    id: int
    length: float = 20.0
    width: float = 5.0
    turn: float = 0.0  # degrees
    x: float = 0.0
    y: float = 0.0
    on: FaceRef | None = None
    guide: bool = False  # only helps with drawing, and never becomes part of the solid

    def check(self) -> None:
        if self.length <= self.width:
            raise DesignError("Slot: length has to be more than width. Use a circle instead?")

    def summary(self) -> str:
        return f"{self.length:g} × {self.width:g} mm"


@dataclass(frozen=True)
class Polygon(_OnFace):
    """A shape with equal sides. Its size is flat to flat, the way nuts are measured."""

    kind: ClassVar[str] = "polygon"
    title: ClassVar[str] = "Polygon"
    limits: ClassVar[dict] = {"sides": (3, 60), "size": SIZE, "turn": TURN, "x": PLACE, "y": PLACE}

    id: int
    sides: int = 6
    size: float = 10.0
    turn: float = 0.0  # degrees
    x: float = 0.0
    y: float = 0.0
    on: FaceRef | None = None
    guide: bool = False

    def summary(self) -> str:
        return f"{self.sides} sides, {self.size:g} mm"

    def points(self) -> list[tuple[float, float]]:
        """The corners, starting so that one side lies flat along the bottom."""
        half = math.pi / self.sides
        reach = self.size / 2 / math.cos(half)
        first = math.radians(self.turn) - math.pi / 2 - half
        return [
            (
                self.x + reach * math.cos(first + 2 * half * i),
                self.y + reach * math.sin(first + 2 * half * i),
            )
            for i in range(self.sides)
        ]


@dataclass(frozen=True)
class Corner:
    """A corner of an outline, and the side from here to the next corner."""

    number: int  # never changes, so the side keeps its name when the corner moves
    x: float
    y: float
    arc: float = 0.0  # how far the side bulges outwards from straight, in mm


@dataclass(frozen=True)
class Outline(_OnFace):
    """Lines and arcs joined into one closed shape."""

    kind: ClassVar[str] = "outline"
    title: ClassVar[str] = "Outline"
    limits: ClassVar[dict] = {"x": PLACE, "y": PLACE}

    id: int
    corners: tuple[Corner, ...]
    x: float = 0.0  # moves the whole shape
    y: float = 0.0
    on: FaceRef | None = None
    guide: bool = False

    def check(self) -> None:
        curved = any(corner.arc for corner in self.corners)
        if len(self.corners) < (2 if curved else 3):
            raise DesignError("An outline needs at least three corners, or two and an arc.")
        if len(self.corners) > 500:
            raise DesignError("That's too many corners for one outline.")
        for here, there in zip(self.corners, (*self.corners[1:], self.corners[0])):
            if math.dist((here.x, here.y), (there.x, there.y)) < 0.01:
                raise DesignError("Two corners of this outline are in the same place.")
            for value in (here.x, here.y, here.arc):
                if not -BIGGEST <= value <= BIGGEST:
                    raise DesignError(f"Corners have to be within {BIGGEST:g} mm of the middle.")
        if len({corner.number for corner in self.corners}) != len(self.corners):
            raise DesignError("Two corners of this outline have the same number.")

    def summary(self) -> str:
        arcs = sum(1 for corner in self.corners if corner.arc)
        lines = len(self.corners) - arcs
        return ", ".join(_count(range(n), w) for n, w in ((lines, "line"), (arcs, "arc")) if n)

    def centred_on(self, x, y) -> dict:
        wide, tall = [c.x for c in self.corners], [c.y for c in self.corners]
        return {
            "x": x - (min(wide) + max(wide)) / 2,
            "y": y - (min(tall) + max(tall)) / 2,
        }

    def sides(self) -> list[tuple[int, tuple, tuple, tuple]]:
        """Every side as (number, start, middle, end)."""
        spots = [(c.x + self.x, c.y + self.y) for c in self.corners]
        # Bulging outwards depends on which way round it was drawn.
        area = sum(
            a[0] * b[1] - b[0] * a[1] for a, b in zip(spots, (*spots[1:], spots[0]))
        )
        out = 1 if area >= 0 else -1
        found = []
        for corner, a, b in zip(self.corners, spots, (*spots[1:], spots[0])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            push = out * corner.arc / length
            middle = ((a[0] + b[0]) / 2 + dy * push, (a[1] + b[1]) / 2 - dx * push)
            found.append((corner.number, a, middle, b))
        return found


@dataclass(frozen=True)
class GuideLine(_OnFace):
    """A line to draw against. It never becomes part of the solid."""

    kind: ClassVar[str] = "line"
    title: ClassVar[str] = "Guide line"
    limits: ClassVar[dict] = {"x": PLACE, "y": PLACE, "x2": PLACE, "y2": PLACE}

    id: int
    x: float = -50.0
    y: float = 0.0
    x2: float = 50.0
    y2: float = 0.0
    on: FaceRef | None = None

    def check(self) -> None:
        if math.dist((self.x, self.y), (self.x2, self.y2)) < 0.01:
            raise DesignError("A guide line needs two different ends.")

    def centred_on(self, x, y) -> dict:
        across, up = x - (self.x + self.x2) / 2, y - (self.y + self.y2) / 2
        return {
            "x": self.x + across, "y": self.y + up, "x2": self.x2 + across, "y2": self.y2 + up,
        }

    def ends(self) -> tuple:
        return (self.x, self.y), (self.x2, self.y2)

    def summary(self) -> str:
        return f"{math.dist(*self.ends()):.4g} mm"


# --- sketches held together by rules (2B) ----------------------------------------

ANGLE = (0.01, 179.99)


@dataclass(frozen=True)
class Spot:
    """A point of a sketch. Lines that share a point are joined there."""

    number: int  # never changes, so rules keep pointing at the same point
    x: float
    y: float


@dataclass(frozen=True)
class Piece:
    """A line, arc or circle in a sketch.

    A line goes between two points. An arc has its centre, start and end, and goes
    the other way round from a clock. A circle has its centre and a radius.
    """

    number: int  # never changes, so a side of the solid keeps its name
    kind: str  # "line", "arc" or "circle"
    spots: tuple[int, ...]
    radius: float = 0.0  # circles only
    guide: bool = False  # only helps with drawing, and never becomes part of the solid


PIECE_SPOTS = {"line": 2, "arc": 3, "circle": 1}


@dataclass(frozen=True)
class Rule:
    """Something that must stay true, such as "line 3 is level" or "this is 40 mm".

    `things` are the points and pieces it's about: "s4" is point 4, "p2" is piece 2.
    A circle or arc in a distance, X, Y, symmetrical or centred means its centre.
    Symmetrical is about two things and the line between them, in that order.
    """

    number: int
    kind: str
    things: tuple[str, ...]
    value: float = 0.0  # only for rules with a size


# The kinds of rule, and what each one can be about. "round" is a circle or arc.
RULES = {
    "joined": ("Joined", [("point", "point")]),
    "horizontal": ("Horizontal", [("line",), ("point", "point")]),
    "vertical": ("Vertical", [("line",), ("point", "point")]),
    "parallel": ("Parallel", [("line", "line")]),
    "square": ("Square", [("line", "line")]),
    "equal": ("Equal", [("line", "line"), ("round", "round")]),
    "touching": (
        "Touching", [("point", "line"), ("point", "round"), ("line", "round"), ("round", "round")]
    ),
    "symmetrical": ("Symmetrical", [("point", "point", "line"), ("round", "round", "line")]),
    "centred": ("Centred", [("point", "line"), ("round", "line")]),
    "length": ("Length", [("line",)]),
    "width": ("Width", [("line",), ("point", "point"), ("round", "round")]),
    "height": ("Height", [("line",), ("point", "point"), ("round", "round")]),
    "distance": (
        "Distance",
        [("point", "point"), ("point", "line"), ("round", "round"), ("point", "round"),
         ("round", "line"), ("line", "line")],
    ),
    "diameter": ("Diameter", [("round",)]),
    "radius": ("Radius", [("round",)]),
    "angle": ("Angle", [("line", "line")]),
    "x": ("X", [("point",), ("round",)]),
    "y": ("Y", [("point",), ("round",)]),
}
RULE_LIMITS = {
    "length": SIZE, "width": SIZE, "height": SIZE, "distance": SIZE, "diameter": SIZE,
    "radius": (SIZE[0] / 2, BIGGEST / 2), "angle": ANGLE, "x": PLACE, "y": PLACE,
}
MOST_SPOTS, MOST_PIECES, MOST_RULES = 2000, 1000, 2000


@dataclass(frozen=True)
class Sketch(_OnFace):
    """Lines, arcs and circles held together by rules. Closed shapes inside others are holes.

    The points always hold where the rules put them, worked out when something
    changes. Making the solid only ever reads them, so it never needs the solver.
    """

    kind: ClassVar[str] = "sketch"
    title: ClassVar[str] = "Sketch"
    limits: ClassVar[dict] = {}

    id: int
    spots: tuple[Spot, ...] = ()
    pieces: tuple[Piece, ...] = ()
    rules: tuple[Rule, ...] = ()
    on: FaceRef | None = None

    @property
    def guide(self) -> bool:
        """Nothing in it can become part of the solid."""
        return all(piece.guide for piece in self.pieces)

    def spot(self, number) -> Spot:
        return next(s for s in self.spots if s.number == number)

    def piece(self, number) -> Piece:
        return next(p for p in self.pieces if p.number == number)

    def rule(self, number) -> Rule:
        return next(r for r in self.rules if r.number == number)

    def where(self, number) -> tuple[float, float]:
        spot = self.spot(number)
        return spot.x, spot.y

    def thing_kind(self, thing) -> str | None:
        """"point", "line", "arc" or "circle", or None if it isn't there."""
        try:
            number = int(thing[1:])
            if thing[0] == "s":
                return "point" if any(s.number == number for s in self.spots) else None
            if thing[0] == "p":
                return next((p.kind for p in self.pieces if p.number == number), None)
        except (ValueError, IndexError, TypeError):
            pass
        return None

    def summary(self) -> str:
        made = [p for p in self.pieces if not p.guide]
        words = [
            _count([p for p in made if p.kind == kind], kind)
            for kind in ("line", "arc", "circle")
            if any(p.kind == kind for p in made)
        ]
        if not words:
            return "guides only" if self.pieces else "empty"
        return ", ".join(words)

    def size(self, setting):
        if setting.startswith("rules."):
            return self.rule(int(setting.split(".")[1])).value
        return super().size(setting)

    def can_size(self) -> list[str]:
        return [f"rules.{r.number}.value" for r in self.rules if r.kind in RULE_LIMITS]

    def with_sizes(self, sizes) -> "Sketch":
        """New sizes for its rules, and every point moved to suit them."""
        values = {int(setting.split(".")[1]): value for setting, value in sizes.items()}
        rules = tuple(
            replace(r, value=float(values[r.number])) if r.number in values else r
            for r in self.rules
        )
        new = replace(self, rules=rules)
        if new.rules == self.rules:
            return new
        _check(new)
        from datum.solver import solve  # here, so the model can be read without it

        return solve(new).sketch

    def check(self) -> None:
        if len(self.spots) > MOST_SPOTS or len(self.pieces) > MOST_PIECES:
            raise DesignError("That's too much for one sketch. Split it into two.")
        if len(self.rules) > MOST_RULES:
            raise DesignError("That's too many rules for one sketch.")
        numbers = [s.number for s in self.spots]
        if len(set(numbers)) != len(numbers) or min(numbers, default=1) < 1:
            raise DesignError("Two points of this sketch have the same number.")
        for spot in self.spots:
            for value in (spot.x, spot.y):
                if not (math.isfinite(value) and -BIGGEST <= value <= BIGGEST):
                    raise DesignError(f"A sketch has to stay within {BIGGEST:g} mm of the middle.")
        known = set(numbers)
        numbers = [p.number for p in self.pieces]
        if len(set(numbers)) != len(numbers) or min(numbers, default=1) < 1:
            raise DesignError("Two lines of this sketch have the same number.")
        for piece in self.pieces:
            if PIECE_SPOTS.get(piece.kind) != len(piece.spots) or not set(piece.spots) <= known:
                raise DesignError("This sketch is damaged: a line has the wrong points.")
            if len(set(piece.spots)) != len(piece.spots):
                raise DesignError("A line in this sketch starts and ends at the same point.")
            spots = [self.where(n) for n in piece.spots]
            if piece.kind == "line" and math.dist(*spots) < 0.01:
                raise DesignError(f"Line {piece.number} is too short to make.")
            if piece.kind == "circle" and not 0.005 <= piece.radius <= BIGGEST:
                raise DesignError(f"Circle {piece.number} is too small to make.")
            if piece.kind == "arc":
                centre, start, end = spots
                reach, other = math.dist(centre, start), math.dist(centre, end)
                if reach < 0.005 or math.dist(start, end) < 0.01:
                    raise DesignError(f"Arc {piece.number} is too small to make.")
                if abs(reach - other) > 1e-4 * max(1.0, reach):
                    raise DesignError("This sketch is damaged: an arc isn't round.")
        numbers = [r.number for r in self.rules]
        if len(set(numbers)) != len(numbers) or min(numbers, default=1) < 1:
            raise DesignError("Two rules of this sketch have the same number.")
        for rule in self.rules:
            if rule.kind not in RULES or not fits(rule.kind, rule.things, self):
                raise DesignError("This sketch is damaged: one of its rules can't be read.")
            if rule.kind in RULE_LIMITS:
                low, high = RULE_LIMITS[rule.kind]
                if not low <= rule.value <= high:
                    title = RULES[rule.kind][0]
                    raise DesignError(
                        f"{title} has to be between {low:g} and {high:g}, not {rule.value:g}."
                    )


def _as(kind) -> str:
    """What a piece counts as in a rule."""
    return {"arc": "round", "circle": "round"}.get(kind, kind)


def fits(kind, things, sketch) -> bool:
    """Can this kind of rule be about these things?"""
    if not isinstance(things, tuple) or kind not in RULES:
        return False
    found = tuple(_as(sketch.thing_kind(t)) for t in things)
    if None in found or "None" in found or len(set(things)) != len(things):
        return False
    return found in RULES[kind][1]


@dataclass(frozen=True)
class Pull(_Step):
    kind: ClassVar[str] = "pull"
    title: ClassVar[str] = "Pull"
    limits: ClassVar[dict] = {"height": SIZE}

    id: int
    sketch: int
    height: float = 5.0

    def summary(self) -> str:
        return f"{self.height:g} mm"


@dataclass(frozen=True)
class Holes(_OnFace):
    """One hole, or a rectangle pattern of them, drilled down from the top.

    With a screw picked, the hole is sized for it, and can be countersunk, have a
    nut pocket, or be made for a heat-set insert."""

    kind: ClassVar[str] = "holes"
    title: ClassVar[str] = "Holes"
    choices: ClassVar[dict] = {
        "screw": ("none", *hardware.SCREWS),
        "fit": hardware.FITS,
        "style": ("plain", "countersunk", "nut", "insert"),
    }
    limits: ClassVar[dict] = {
        "diameter": SIZE,
        "depth": SIZE,
        "columns": COUNT,
        "rows": COUNT,
        "spacing_x": SIZE,
        "spacing_y": SIZE,
        "x": PLACE,
        "y": PLACE,
    }

    id: int
    diameter: float = 3.4
    through: bool = True
    depth: float = 3.0
    columns: int = 1
    rows: int = 1
    spacing_x: float = 30.0
    spacing_y: float = 25.0
    x: float = 0.0
    y: float = 0.0
    on: FaceRef | None = None  # None means from the top of the part
    screw: str = "none"  # or M2 to M5, which sets the size
    fit: str = "normal"
    style: str = "plain"
    # How much bigger every hole is made, because printed holes come out small.
    # It's the same for every Holes step, and set for the whole design.
    correction: float = 0.0

    def summary(self) -> str:
        count = self.columns * self.rows
        if self.screw == "none":
            what = f"{self.diameter:g} mm"
        else:
            what = self.screw + {"plain": "", "countersunk": " countersunk",
                                 "nut": " + nut", "insert": " insert"}[self.style]
            if self.fit != "normal" and self.style != "insert":
                what += f", {self.fit}"
        text = f"{count} × {what}" if count > 1 else what
        return text if self.through else f"{text}, {self.depth:g} deep"

    def hole_size(self) -> float:
        """How wide the hole is really made."""
        if self.screw == "none":
            size = self.diameter
        elif self.style == "insert":
            size = hardware.INSERT[self.screw][0]
        else:
            size = hardware.clearance(self.screw, self.fit)
        return size + self.correction

    def check(self) -> None:
        low, high = hardware.CORRECTION
        if not low <= self.correction <= high:
            raise DesignError(
                f"The printer correction has to be between {low:g} and {high:g} mm."
            )
        if self.hole_size() < 0.1:
            raise DesignError("With the printer correction, these holes would be too small.")

    def chosen(self, settings) -> dict:
        """An insert needs a hole just deeper than itself, so picking one sets that."""
        after = replace(self, **settings)
        picked = {"style", "screw"} & set(settings)
        if picked and after.style == "insert" and after.screw != "none":
            return {**settings, "through": False, "depth": hardware.insert_depth(after.screw)}
        return settings

    def centres(self) -> list[tuple[float, float]]:
        left = self.x - (self.columns - 1) * self.spacing_x / 2
        front = self.y - (self.rows - 1) * self.spacing_y / 2
        return [
            (left + column * self.spacing_x, front + row * self.spacing_y)
            for row in range(self.rows)
            for column in range(self.columns)
        ]


HOLES_ONLY = ("holes", "openings")


@dataclass(frozen=True)
class KitPart(_OnFace):
    """The screw holes and openings for one of my kit's parts, cut into a face.

    Its sizes come from kit.py. It goes through the first wall it meets unless told
    otherwise, because a part's openings are usually in the front of a case."""

    kind: ClassVar[str] = "kitpart"
    title: ClassVar[str] = "Kit part"
    choices: ClassVar[dict] = {
        "part": tuple(kit.PARTS),
        "cut": ("both", *HOLES_ONLY),
        "reach": ("wall", "all", "depth"),
    }
    limits: ClassVar[dict] = {"depth": SIZE, "turn": TURN, "x": PLACE, "y": PLACE}

    id: int
    part: str = "oled"
    cut: str = "both"  # or just the screw holes, or just the openings
    reach: str = "wall"
    depth: float = 3.0
    turn: float = 0.0  # degrees
    x: float = 0.0
    y: float = 0.0
    on: FaceRef | None = None  # None means from the top of the part
    correction: float = 0.0  # the printer correction, as for Holes

    def summary(self) -> str:
        text = kit.PARTS[self.part].title
        if self.cut != "both":
            text += f", {self.cut} only"
        if self.turn:
            text += f", turned {self.turn:g}°"
        return text

    def cuts(self) -> tuple:
        return kit.cuts(self.part, self.cut)

    def check(self) -> None:
        low, high = hardware.CORRECTION
        if not low <= self.correction <= high:
            raise DesignError(
                f"The printer correction has to be between {low:g} and {high:g} mm."
            )
        if not self.cuts():
            what = "screw holes" if self.cut == "holes" else "openings"
            raise DesignError(f"The {kit.PARTS[self.part].title} has no {what}.")
        if min(c.width for c in self.cuts()) + self.correction < 0.1:
            raise DesignError("With the printer correction, these holes would be too small.")


@dataclass(frozen=True)
class Pocket(_Step):
    """Cuts a sketch into the part."""

    kind: ClassVar[str] = "pocket"
    title: ClassVar[str] = "Pocket"
    limits: ClassVar[dict] = {"depth": SIZE}
    # "wall" goes through the first wall it meets and stops in the space behind it.
    choices: ClassVar[dict] = {"reach": ("depth", "wall", "all")}

    id: int
    sketch: int
    reach: str = "depth"
    depth: float = 2.0

    def summary(self) -> str:
        return {"wall": "through one wall", "all": "all the way through"}.get(
            self.reach, f"{self.depth:g} mm deep"
        )


@dataclass(frozen=True)
class Round(_Step):
    kind: ClassVar[str] = "round"
    title: ClassVar[str] = "Round"
    limits: ClassVar[dict] = {"radius": SIZE}

    id: int
    edges: tuple[EdgeRef, ...]
    radius: float = 2.0

    def refs(self) -> tuple:
        return self.edges

    def summary(self) -> str:
        return f"{self.radius:g} mm, {_count(self.edges, 'edge')}"


@dataclass(frozen=True)
class Chamfer(_Step):
    kind: ClassVar[str] = "chamfer"
    title: ClassVar[str] = "Chamfer"
    limits: ClassVar[dict] = {"size": SIZE}

    id: int
    edges: tuple[EdgeRef, ...]
    size: float = 1.0

    def refs(self) -> tuple:
        return self.edges

    def summary(self) -> str:
        return f"{self.size:g} mm, {_count(self.edges, 'edge')}"


@dataclass(frozen=True)
class Hollow(_Step):
    """Empties the part, leaving walls. The outside keeps its size."""

    kind: ClassVar[str] = "hollow"
    title: ClassVar[str] = "Hollow"
    limits: ClassVar[dict] = {"wall": SIZE}

    id: int
    faces: tuple[FaceRef, ...]  # the open sides
    wall: float = 2.0

    def refs(self) -> tuple:
        return self.faces

    def summary(self) -> str:
        return f"{self.wall:g} mm walls"


@dataclass(frozen=True)
class Repeat(_Step):
    """More copies of an earlier step, in rows or around a circle."""

    kind: ClassVar[str] = "repeat"
    title: ClassVar[str] = "Repeat"
    limits: ClassVar[dict] = {
        "columns": (1, 100),
        "rows": (1, 100),
        "spacing_x": PLACE,
        "spacing_y": PLACE,
        "count": (2, 200),
        "x": PLACE,
        "y": PLACE,
        "angle": (-360.0, 360.0),
    }
    choices: ClassVar[dict] = {"way": ("rows", "circle")}

    id: int
    target: int
    way: str = "rows"
    columns: int = 2
    rows: int = 1
    spacing_x: float = 20.0
    spacing_y: float = 20.0
    count: int = 4
    x: float = 0.0  # the middle of the circle
    y: float = 0.0
    angle: float = 360.0

    def check(self) -> None:
        if self.way == "rows":
            if not 2 <= self.columns * self.rows <= MOST_COPIES:
                raise DesignError(f"Repeat needs between 2 and {MOST_COPIES} in total.")
            if (self.columns > 1 and not self.spacing_x) or (self.rows > 1 and not self.spacing_y):
                raise DesignError("Repeat: the spacing can't be zero.")
        elif not self.angle:
            raise DesignError("Repeat: the angle can't be zero.")

    def summary(self) -> str:
        if self.way == "circle":
            return f"{self.count} around a circle"
        return f"{self.columns} × {self.rows}"


@dataclass(frozen=True)
class Mirror(_Step):
    """The other half: of the whole part, or of one earlier step."""

    kind: ClassVar[str] = "mirror"
    title: ClassVar[str] = "Mirror"
    limits: ClassVar[dict] = {"at": PLACE}
    choices: ClassVar[dict] = {"what": ("part", "step"), "across": ("x", "y", "z")}

    id: int
    target: int
    what: str = "part"
    across: str = "x"
    at: float = 0.0

    def summary(self) -> str:
        sides = {"x": "left to right", "y": "front to back", "z": "top to bottom"}[self.across]
        return f"{'whole part' if self.what == 'part' else 'one step'}, {sides}"


def _step_numbers(numbers) -> str:
    """[4, 5, 6, 9] becomes "Steps 4 to 6 and 9"."""
    runs = []
    for number in numbers:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    parts = []
    for first, last in runs:
        parts += [f"{first} to {last}"] if last > first + 1 else map(str, range(first, last + 1))
    text = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    return f"Step{'s' if len(numbers) > 1 else ''} {text}"


def _count(things, word) -> str:
    return f"{len(things)} {word}{'' if len(things) == 1 else 's'}"


SKETCHES = (Rectangle, Circle, Slot, Polygon, Outline, Sketch)
DRAWINGS = (*SKETCHES, GuideLine)
USES_SKETCH = (Pull, Pocket)
COPIES = (Repeat, Mirror)
CAN_COPY = (Pull, Pocket, Holes, KitPart, *COPIES)  # what a repeat or mirror can work on
EDGE_STEPS = (Round, Chamfer)
CORRECTED = (Holes, KitPart)  # made bigger by the printer correction
STEP_TYPES = {
    step.kind: step
    for step in (
        *DRAWINGS, Pull, Pocket, Holes, KitPart, Round, Chamfer, Hollow, Repeat, Mirror
    )
}


def in_words(things, most=6) -> str:
    """"a, b and c", or "a, b and 5 more"."""
    things = list(things)
    if len(things) > most:
        things = [*things[: most - 1], f"{len(things) - most + 1} more"]
    return things[0] if len(things) == 1 else f"{', '.join(things[:-1])} and {things[-1]}"


def tidy_name(text) -> str:
    """One line of ordinary text, not too long."""
    text = "".join(letter if letter.isprintable() else " " for letter in text)
    return " ".join(text.split())[:LONGEST_NAME].strip()


def left_out(steps) -> dict[int, frozenset[int]]:
    """Steps that can't be used right now, and why.

    The reason is the switched-off or deleted steps behind it. A step that's
    switched off itself has no reason.
    """
    known, out = {step.id for step in steps}, {}
    for step in steps:
        if step.off:
            out[step.id] = frozenset()
            continue
        needs = [[_steps_in(name) for name in names] for names in step.faces_needed()]
        if step.works_on() is not None and not (isinstance(step, Mirror) and step.what == "part"):
            needs.append([{step.works_on()}])
        behind = set()
        for ways in needs:
            missing = [[n for n in way if n not in known or n in out] for way in ways]
            if all(missing):
                for step_id in min(missing, key=len):
                    behind |= out.get(step_id) or {step_id}
        if behind:
            out[step.id] = frozenset(behind)
    return out


def usable(steps) -> tuple:
    """The steps that make the part. Names and sums don't change it, so they're left off."""
    out = left_out(steps)
    return tuple(
        replace(s, name="", sums=()) if s.name or s.sums else s for s in steps if s.id not in out
    )


def _out_of_order(steps):
    """Two steps the wrong way round, and the one that minds. None if it's all fine."""
    place = {step.id: number for number, step in enumerate(steps)}
    for step in steps:
        before = step.works_on()
        if before is not None and place.get(before, -1) > place[step.id]:
            return before, step.id, step.id
        for names in step.faces_needed():
            wrong = []
            for name in names:
                if not _steps_in(name) <= place.keys():
                    continue  # made by a deleted step, so this name can't be found anyway
                pairs = [(n, step.id) for n in sorted(_steps_in(name))] + _order_in(name)
                wrong.append(next((p for p in pairs if place[p[0]] > place[p[1]]), None))
            if wrong and all(wrong):
                return *wrong[0], step.id
    return None


def _check(step) -> None:
    for name, (low, high) in step.limits.items():
        value = getattr(step, name)
        if not low <= value <= high:
            raise DesignError(
                f"{step.title}: {name.replace('_', ' ')} has to be between {low:g} and {high:g}, "
                f"not {value:g}."
            )
    for name, allowed in getattr(step, "choices", {}).items():
        if getattr(step, name) not in allowed:
            raise DesignError(f"{step.title}: {name} has to be one of {', '.join(allowed)}")
    if step.name != tidy_name(step.name):
        raise DesignError(f"A step's name can be up to {LONGEST_NAME} ordinary letters.")
    for name in ("edges", "faces"):
        if hasattr(step, name) and not getattr(step, name):
            raise DesignError(f"{step.title} needs at least one of the part's {name}.")
    step.check()


@dataclass(frozen=True)
class Size:
    """A size with a name, such as wall_thickness = 3."""

    name: str
    text: str  # a number, or a sum that uses other sizes
    value: float = 0.0  # what it comes to


def tidy_size_name(text) -> str:
    """Spaces and dashes become _, because a dash would mean take away."""
    name = re.sub(r"[\s-]+", "_", text.strip())
    if not name:
        raise DesignError("Give the size a name, such as wall_thickness.")
    if len(name) > LONGEST_SIZE_NAME:
        raise DesignError(f"A size's name can be up to {LONGEST_SIZE_NAME} letters.")
    if not re.fullmatch(r"[^\W\d]\w*", name):
        raise DesignError("A size's name starts with a letter, and only uses letters, numbers and _.")
    if name.casefold() == "mm":
        raise DesignError("mm means millimetres, so a size can't be called that.")
    return name


def _tidy_sum(text, names) -> str:
    """One line, without a leading =, and with every name spelled the way it was made."""
    text = " ".join(text.split()).removeprefix("=").strip()
    known = {name.casefold(): name for name in names}
    for name in names_in(text):
        if name.casefold() not in known:
            raise unknown(name, names)
        text = swap_name(text, name, known[name.casefold()])
    return text


def work_out_sizes(sizes) -> tuple[Size, ...]:
    """Every size with its value, whatever order they depend on each other."""
    sizes = tuple(sizes)
    waiting, values = {size.name: size for size in sizes}, {}
    uses = {}
    for size in sizes:
        uses[size.name] = names_in(size.text)
        for name in uses[size.name]:
            if name not in waiting:
                raise unknown(name, list(waiting))
    while waiting:
        ready = [size for size in waiting.values() if uses[size.name] <= values.keys()]
        if not ready:
            # Follow what they need until it comes round again.
            trail = [next(iter(waiting))]
            while trail[-1] not in trail[:-1]:
                trail.append(sorted(uses[trail[-1]] & waiting.keys())[0])
            circle = trail[trail.index(trail[-1]):-1]
            if len(circle) == 1:
                raise DesignError(f"{circle[0]} can't use itself.")
            raise DesignError(
                f"{', '.join(circle[:-1])} and {circle[-1]} depend on each other, "
                "so none of them can be worked out."
            )
        for size in ready:
            try:
                values[size.name] = work_out(size.text, values)
            except DesignError as error:
                raise DesignError(f"{size.name}: {error}") from None
            del waiting[size.name]
    return tuple(replace(size, value=values[size.name]) for size in sizes)


def _whole_numbers(step) -> set[str]:
    return {f.name for f in fields(step) if f.type is int}


def _work_out_step(step, values):
    """The step with every sum worked out again."""
    if not step.sums:
        return step
    whole, answers = _whole_numbers(step), {}
    for setting, text in step.sums:
        answer = work_out(text, values)
        if setting in whole:
            if answer != round(answer):
                raise DesignError(
                    f"{step.title}: {setting} has to be a whole number, not {answer:g}."
                )
            answer = int(answer)
        answers[setting] = answer
    new = step.with_sizes(answers)
    _check(new)
    return new


class _State(NamedTuple):
    """Everything that undo brings back."""

    steps: tuple = ()
    sizes: tuple[Size, ...] = ()


class Document:
    MERGE_SECONDS = 0.8

    def __init__(self, steps=(), sizes=(), correction=0.0):
        self.steps = tuple(steps)
        self.sizes = tuple(sizes)
        self._correction = correction  # for holes made from now on
        self._saved = self._now
        self._undo: list[_State] = []
        self._redo: list[_State] = []
        self._last_change = (None, 0.0)

    # --- reading ----------------------------------------------------------

    @property
    def _now(self) -> _State:
        return _State(self.steps, self.sizes)

    @_now.setter
    def _now(self, state) -> None:
        self.steps, self.sizes = state

    @property
    def values(self) -> dict[str, float]:
        return {size.name: size.value for size in self.sizes}

    def size(self, name) -> Size | None:
        return next((s for s in self.sizes if s.name.casefold() == name.casefold()), None)

    def users_of(self, name) -> list[str]:
        """What uses a size: other sizes first, then steps."""
        return [s.name for s in self.sizes if name in names_in(s.text)] + [
            self.describe(step.id)
            for step in self.steps
            if any(name in names_in(text) for _, text in step.sums)
        ]

    def step(self, step_id):
        return next((s for s in self.steps if s.id == step_id), None)

    def waiting_sketches(self) -> list:
        """Sketches that haven't been pulled or cut yet."""
        used = {s.sketch for s in self.steps if isinstance(s, USES_SKETCH)}
        return [
            s
            for s in self.steps
            if isinstance(s, SKETCHES) and s.id not in used and not s.guide and not s.off
        ]

    def describe(self, step_id) -> str:
        """What to call a step in a message, even one that was deleted."""
        for number, step in enumerate(self.steps, start=1):
            if step.id == step_id:
                return f"{step.called} (step {number})"
        for state in (*reversed(self._undo), *self._redo):
            for step in state.steps:
                if step.id == step_id:
                    return step.called
        return "a step"

    def left_out_for_good(self) -> bool:
        """Is something waiting for a step that was deleted?"""
        known = {s.id for s in self.steps}
        return any(not behind <= known for behind in left_out(self.steps).values())

    def explain_left_out(self) -> list[str]:
        """One message for each switched-off or deleted step that others need."""
        numbers = {step.id: number for number, step in enumerate(self.steps, start=1)}
        groups = {}
        for step_id, behind in left_out(self.steps).items():
            if behind:
                groups.setdefault(behind, []).append(numbers[step_id])
        messages = []
        for behind, waiting in groups.items():
            many = len(waiting) > 1
            who, need = _step_numbers(waiting), "need" if many else "needs"
            gone = sorted(behind - numbers.keys())
            if gone:
                names = " and ".join(self.describe(step_id) for step_id in gone)
                messages.append(
                    f"{who} {need} {names}, which {'were' if len(gone) > 1 else 'was'} deleted. "
                    f"Click step {waiting[0]} and pick something new for it, or delete it."
                )
            else:
                names = " and ".join(
                    self.describe(step_id) for step_id in sorted(behind, key=numbers.get)
                )
                are, it = ("are", "them") if len(behind) > 1 else ("is", "it")
                messages.append(
                    f"{names} {are} switched off. {who} {need} {it}, so "
                    f"{'they are' if many else 'it is'} left out too."
                )
        return messages

    @property
    def changed(self) -> bool:
        return self._now != self._saved

    @property
    def correction(self) -> float:
        """How much bigger printed holes are made, for the whole design."""
        holes = [s for s in self.steps if isinstance(s, CORRECTED)]
        return holes[0].correction if holes else self._correction

    # --- changing ---------------------------------------------------------

    def _set(self, steps, merge_key=None, sizes=None) -> None:
        state = _State(tuple(steps), self.sizes if sizes is None else tuple(sizes))
        if state == self._now:
            return
        # Holding down an arrow on a number box is one undo, not fifty.
        now = time.monotonic()
        key, when = self._last_change
        merge = merge_key is not None and key == merge_key and now - when < self.MERGE_SECONDS
        if not merge:
            self._undo.append(self._now)
        self._last_change = (merge_key, now)
        self._redo.clear()
        self._now = state

    def add(self, step_type, **settings):
        # Never reuse a number that undo could bring back, or that a step still
        # remembers a face by. A new step must not pass for a deleted one.
        everything = [s for state in (self._now, *self._undo, *self._redo) for s in state.steps]
        used = {s.id for s in everything}
        for step in everything:
            for ref in step.refs():
                used |= ref.made_by()
        step_id = 1 + max(used, default=0)
        if step_type in CORRECTED:
            settings = {"correction": self.correction, **settings}
        step = step_type(id=step_id, **settings)
        if hasattr(step, "chosen"):
            step = replace(step, **step.chosen(settings))
        _check(step)
        self._set((*self.steps, step))
        return step

    def change(self, step_id, **settings) -> None:
        """Set some settings. A number set this way is no longer worked out from a sum."""
        old = self.step(step_id)
        if hasattr(old, "chosen"):
            settings = old.chosen(settings)
        new = replace(old, **settings)
        left = {number.split(".")[1] for number in new.can_size() if "." in number}
        sums = []
        for setting, text in new.sums:
            if setting.startswith("corners."):
                kept = setting.split(".")[1] in left and new.size(setting) == old.size(setting)
            elif "." in setting:  # a rule of a sketch, which may have gone
                kept = setting in new.can_size() and new.size(setting) == old.size(setting)
            else:
                kept = setting not in settings
            if kept:
                sums.append((setting, text))
        new = replace(new, sums=tuple(sums))
        _check(new)
        # A new name or a tick is always its own undo.
        sizes = not any(type(value) in (str, bool) for value in settings.values())
        self._set(
            (new if s.id == step_id else s for s in self.steps),
            merge_key=(step_id, *sorted(settings)) if sizes else None,
        )

    def set_correction(self, value) -> None:
        """The printer correction, for every hole in the design. One undo takes it back."""
        low, high = hardware.CORRECTION
        if not low <= value <= high:
            raise DesignError(f"The printer correction has to be between {low:g} and {high:g} mm.")
        steps = [replace(s, correction=value) if isinstance(s, CORRECTED) else s for s in self.steps]
        for step in steps:
            _check(step)
        self._correction = value
        self._set(steps)

    def type_size(self, step_id, setting, text) -> None:
        """Use what was typed into a size box: a number, or a sum with named sizes."""
        step = self.step(step_id)
        text = _tidy_sum(text, self.values)
        sums = {name: old for name, old in step.sums if name != setting}
        if names_in(text):
            sums[setting] = text
            new = _work_out_step(replace(step, sums=tuple(sorted(sums.items()))), self.values)
        else:
            alone = _work_out_step(replace(step, sums=((setting, text),)), self.values)
            new = replace(alone, sums=tuple(sorted(sums.items())))
        self._set(
            (new if s.id == step_id else s for s in self.steps), merge_key=(step_id, setting)
        )

    # --- named sizes ------------------------------------------------------

    def _set_sizes(self, sizes, steps=None) -> None:
        """Work everything out again. If any step can't use the answer, change nothing."""
        sizes = work_out_sizes(sizes)
        values = {size.name: size.value for size in sizes}
        new = []
        for step in self.steps if steps is None else steps:
            try:
                new.append(_work_out_step(step, values))
            except DesignError as error:
                raise DesignError(f"That doesn't work for {self.describe(step.id)}. {error}") from None
        self._set(new, sizes=sizes)

    def add_size(self, name, text) -> str:
        """Returns the tidied name."""
        name = tidy_size_name(name)
        if self.size(name):
            raise DesignError(f"There's already a size called {self.size(name).name}.")
        if len(self.sizes) >= MOST_SIZES:
            raise DesignError(f"A design can have up to {MOST_SIZES} named sizes.")
        text = _tidy_sum(text, [*self.values, name])
        self._set_sizes((*self.sizes, Size(name, text)))
        return name

    def change_size(self, name, text) -> None:
        text = _tidy_sum(text, self.values)
        self._set_sizes(replace(s, text=text) if s.name == name else s for s in self.sizes)

    def rename_size(self, name, new_name) -> str:
        """Everything that uses it follows."""
        new_name = tidy_size_name(new_name)
        other = self.size(new_name)
        if other and other.name != name:
            raise DesignError(f"There's already a size called {other.name}.")
        self._swap_size(
            name, new_name, [replace(s, name=new_name) if s.name == name else s for s in self.sizes]
        )
        return new_name

    def delete_size(self, name) -> None:
        """Anything that used it keeps the number, so the part doesn't change."""
        value = plain_number(self.size(name).value)
        self._swap_size(
            name, f"({value})" if value.startswith("-") else value,
            [s for s in self.sizes if s.name != name],
        )

    def _swap_size(self, name, new, sizes) -> None:
        """Put `new` wherever this size was used."""
        steps = []
        for step in self.steps:
            if any(name in names_in(text) for _, text in step.sums):
                sums = [(setting, swap_name(text, name, new)) for setting, text in step.sums]
                # With no names left it's a plain number again.
                step = replace(step, sums=tuple((s, text) for s, text in sums if names_in(text)))
            steps.append(step)
        changed = [
            replace(s, text=swap_name(s.text, name, new)) if name in names_in(s.text) else s
            for s in sizes
        ]
        for text in [s.text for s in changed] + [text for step in steps for _, text in step.sums]:
            if len(text) > LONGEST_SUM:
                raise DesignError("One of the sums that uses it would get too long.")
        self._set_sizes(changed, steps)

    # --- steps ------------------------------------------------------------

    def replace_sketch(self, step_id, sketch) -> None:
        """A sketch changed in sketch mode. Its name and the face it's on stay."""
        old = self.step(step_id)
        new = replace(sketch, id=step_id, name=old.name, off=old.off, on=old.on)
        new = _work_out_step(new, self.values)
        _check(new)
        self._set(new if s.id == step_id else s for s in self.steps)

    def to_sketch(self, step_id) -> None:
        """Turn an older shape into a sketch with rules. Steps that used its sides
        are told their new names, so nothing after it changes."""
        from datum.convert import as_sketch, renamed_step, renamer

        old = self.step(step_id)
        sketch, renames = as_sketch(old)
        sums = tuple((setting, _tidy_sum(text, self.values)) for setting, text in sketch.sums)
        new = replace(sketch, id=step_id, name=old.name, off=old.off, on=old.on, sums=sums)
        new = _work_out_step(new, self.values)
        _check(new)
        rename = renamer({s.id for s in self.steps if s.works_on() == step_id}, renames)
        self._set(new if s.id == step_id else renamed_step(s, rename) for s in self.steps)

    def delete(self, step_id) -> list:
        """Delete a step and anything that can't exist without it."""
        lost, gone = {step_id}, []
        for s in self.steps:
            if s.id in lost or s.works_on() in lost:
                lost.add(s.id)
                gone.append(s)
        self._set(s for s in self.steps if s not in gone)
        return gone

    def rename(self, step_id, text) -> None:
        """No text brings back the normal name."""
        self.change(step_id, name=tidy_name(text))

    def move(self, step_id, place) -> None:
        """Put a step at this place in the list, counting from 0."""
        moving = self.step(step_id)
        steps = [s for s in self.steps if s.id != step_id]
        steps.insert(max(0, place), moving)
        wrong = _out_of_order(steps)
        if wrong:
            first, then, minds = wrong
            name = self.describe(step_id)
            if step_id == then == minds:
                why = f"above {self.describe(first)}, because it needs it."
            elif step_id == first and then == minds:
                why = f"below {self.describe(then)}, because that step needs it."
            else:
                why = f"there, because {self.describe(minds)} uses a face that would be lost."
            raise DesignError(f"{name} can't go {why}")
        self._set(steps)

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> None:
        if self._undo:
            self._redo.append(self._now)
            self._now = self._undo.pop()
            self._last_change = (None, 0.0)

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self._now)
            self._now = self._redo.pop()
            self._last_change = (None, 0.0)

    # --- files ------------------------------------------------------------

    def save(self, path) -> None:
        data = {
            "format": "datum",
            "version": FORMAT_VERSION,
            "units": "mm",
            "printer_correction": self.correction,
            "sizes": [{"name": s.name, "size": s.text} for s in self.sizes],
            "steps": [{"kind": s.kind, **asdict(s), "sums": dict(s.sums)} for s in self.steps],
        }
        # Write next to the old file and swap, so a crash can't leave half a design.
        unfinished = f"{path}.saving"
        with open(unfinished, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
            file.write("\n")
        os.replace(unfinished, path)
        self._saved = self._now

    @classmethod
    def open(cls, path) -> "Document":
        try:
            with open(path, encoding="utf-8") as file:
                data = json.load(file)
        except (ValueError, RecursionError):
            raise DesignError("This isn't a Datum design file, or it's damaged.") from None
        if not isinstance(data, dict) or data.get("format") != "datum":
            raise DesignError("This isn't a Datum design file.")
        version = data.get("version")
        if type(version) is not int or version < 1:
            raise DesignError("This design file is damaged: it has no version number.")
        if version > FORMAT_VERSION:
            raise DesignError("This design was made with a newer version of Datum.")
        if not isinstance(data.get("steps"), list):
            raise DesignError("This design file is damaged: it has no steps.")
        steps = []
        for number, saved in enumerate(data["steps"], start=1):
            steps.append(_read_step(number, saved, steps, version))
        sizes = _read_sizes(data.get("sizes")) if version >= ADDED_IN["sums"] else ()
        # The sums decide, so a size changed in the file by hand works too.
        values = {size.name: size.value for size in sizes}
        for place, step in enumerate(steps):
            try:
                sums = tuple((setting, _tidy_sum(text, values)) for setting, text in step.sums)
                steps[place] = _work_out_step(replace(step, sums=sums), values)
            except DesignError as error:
                raise DesignError(
                    f"This design file is damaged at step {place + 1}. {error}"
                ) from None
        correction = data.get("printer_correction", 0.0)
        low, high = hardware.CORRECTION
        if type(correction) not in (int, float) or not low <= correction <= high:
            raise DesignError("This design file is damaged: its printer correction can't be read.")
        return cls(steps, sizes, float(correction))


def plain_number(value) -> str:
    """A number the way someone would type it: never 1e-05."""
    return f"{value:.9f}".rstrip("0").rstrip(".")


def _read_sizes(saved) -> tuple[Size, ...]:
    damaged = DesignError("This design file is damaged: its named sizes can't be read.")
    if not isinstance(saved, list) or len(saved) > MOST_SIZES:
        raise damaged
    sizes = []
    for one in saved:
        if not isinstance(one, dict):
            raise damaged
        name, text = one.get("name"), one.get("size")
        if not isinstance(name, str) or not isinstance(text, str):
            raise damaged
        sizes.append(Size(name, text))
    names = [size.name for size in sizes]
    if len({name.casefold() for name in names}) != len(names):
        raise damaged
    try:
        if any(tidy_size_name(name) != name for name in names):
            raise damaged
        return work_out_sizes(replace(s, text=_tidy_sum(s.text, names)) for s in sizes)
    except DesignError as error:
        raise damaged if error is damaged else DesignError(f"{damaged} {error}") from None


def _read_names(value):
    good = (
        isinstance(value, list)
        and 1 <= len(value) <= 100
        and all(isinstance(name, str) and _NAME.fullmatch(name) for name in value)
    )
    return tuple(value) if good else None


def _read_face(value):
    names = _read_names(value.get("names")) if isinstance(value, dict) else None
    label = value.get("label") if names else None
    return FaceRef(names, label) if isinstance(label, str) and len(label) <= 40 else None


def _read_edge(value):
    if not isinstance(value, dict):
        return None
    a, b = _read_names(value.get("a")), _read_names(value.get("b"))
    return EdgeRef(a, b) if a and b else None


def _read_corner(value):
    if not isinstance(value, dict) or type(value.get("number")) is not int:
        return None
    sizes = [_read_setting(name, float, value.get(name)) for name in ("x", "y", "arc")]
    if value["number"] < 0 or not all(good for good, _ in sizes):
        return None
    return Corner(value["number"], *(size for _, size in sizes))


def _read_spot(value):
    if not isinstance(value, dict) or type(value.get("number")) is not int:
        return None
    sizes = [_read_setting(name, float, value.get(name)) for name in ("x", "y")]
    return Spot(value["number"], *(v for _, v in sizes)) if all(g for g, _ in sizes) else None


def _read_piece(value):
    if not isinstance(value, dict) or type(value.get("number")) is not int:
        return None
    spots, kind = value.get("spots"), value.get("kind")
    good, radius = _read_setting("radius", float, value.get("radius"))
    if not (good and kind in PIECE_SPOTS and isinstance(spots, list)):
        return None
    if not all(type(n) is int for n in spots) or type(value.get("guide")) is not bool:
        return None
    return Piece(value["number"], kind, tuple(spots), radius, value["guide"])


def _read_rule(value):
    if not isinstance(value, dict) or type(value.get("number")) is not int:
        return None
    things, kind = value.get("things"), value.get("kind")
    good, size = _read_setting("value", float, value.get("value"))
    if not (good and isinstance(kind, str) and isinstance(things, list) and len(things) <= 4):
        return None
    if not all(isinstance(t, str) and len(t) < 12 for t in things):
        return None
    return Rule(value["number"], kind, tuple(things), size)


_SKETCH_PARTS = {"spots": _read_spot, "pieces": _read_piece, "rules": _read_rule}


def _read_setting(name, kind, value):
    """One setting from a file. Returns (is it good, the value)."""
    if name == "on":
        face = _read_face(value)
        return value is None or face is not None, face
    if name in ("edges", "faces"):
        if not isinstance(value, list) or len(value) > 1000:
            return False, None
        found = tuple((_read_edge if name == "edges" else _read_face)(v) for v in value)
        return None not in found, found
    if name == "corners":
        if not isinstance(value, list) or len(value) > 500:
            return False, None
        found = tuple(_read_corner(v) for v in value)
        return None not in found, found
    if name in _SKETCH_PARTS:
        if not isinstance(value, list) or len(value) > MOST_SPOTS:
            return False, None
        found = tuple(_SKETCH_PARTS[name](v) for v in value)
        return None not in found, found
    if name == "sums":
        good = isinstance(value, dict) and all(isinstance(text, str) for text in value.values())
        return good, tuple(sorted(value.items())) if good else None
    if kind is float:
        good = type(value) in (int, float) and math.isfinite(value)
        return good, float(value) if good else None
    return type(value) is kind, value


def _read_step(number, saved, earlier, version):
    """Turn one saved step back into a real one, trusting nothing in the file."""
    damaged = DesignError(f"This design file is damaged at step {number}.")
    if not isinstance(saved, dict) or not isinstance(saved.get("kind"), str):
        raise damaged
    step_type = STEP_TYPES.get(saved["kind"])
    if step_type is None:
        raise DesignError(f"Step {number} is a kind this version of Datum doesn't know.")

    settings = {}
    for field in fields(step_type):
        if version < ADDED_IN.get(field.name, 1):
            continue
        if field.name not in saved:
            raise damaged
        good, value = _read_setting(field.name, field.type, saved.get(field.name))
        if not good:
            raise damaged
        settings[field.name] = value
    step = step_type(**settings)
    _check(step)
    if any(setting not in step.can_size() for setting, _ in step.sums):
        raise damaged

    if step.id < 1 or any(s.id == step.id for s in earlier):
        raise damaged
    if isinstance(step, USES_SKETCH):
        if not any(isinstance(s, SKETCHES) and s.id == step.sketch for s in earlier):
            raise damaged
        if any(isinstance(s, USES_SKETCH) and s.sketch == step.sketch for s in earlier):
            raise damaged
    if isinstance(step, COPIES):
        if not any(isinstance(s, CAN_COPY) and s.id == step.target for s in earlier):
            raise damaged
    return step
