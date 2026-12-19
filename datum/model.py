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
from typing import ClassVar

# 2 added faces, edges, pockets, rounding and hollow parts.
# 3 added outlines, polygons, guides, repeats and mirrors.
# 4 added names and switching off. Older files still open.
FORMAT_VERSION = 4
# Settings that older versions didn't have. Their steps get the normal value.
ADDED_IN = {"on": 2, "guide": 3, "name": 4, "off": 4}

BIGGEST = 2000.0
SIZE = (0.01, BIGGEST)
PLACE = (-BIGGEST, BIGGEST)
COUNT = (1, 20)
TURN = (-180.0, 180.0)
MOST_COPIES = 400
LONGEST_NAME = 60


class DesignError(Exception):
    """Something is wrong that the person designing can read and fix."""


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

    @property
    def called(self) -> str:
        return self.name or self.title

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
    """One hole, or a rectangle pattern of them, drilled down from the top."""

    kind: ClassVar[str] = "holes"
    title: ClassVar[str] = "Holes"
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

    def summary(self) -> str:
        count = self.columns * self.rows
        text = f"{count} × {self.diameter:g} mm" if count > 1 else f"{self.diameter:g} mm"
        return text if self.through else f"{text}, {self.depth:g} deep"

    def centres(self) -> list[tuple[float, float]]:
        left = self.x - (self.columns - 1) * self.spacing_x / 2
        front = self.y - (self.rows - 1) * self.spacing_y / 2
        return [
            (left + column * self.spacing_x, front + row * self.spacing_y)
            for row in range(self.rows)
            for column in range(self.columns)
        ]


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


SKETCHES = (Rectangle, Circle, Slot, Polygon, Outline)
DRAWINGS = (*SKETCHES, GuideLine)
USES_SKETCH = (Pull, Pocket)
COPIES = (Repeat, Mirror)
CAN_COPY = (Pull, Pocket, Holes, *COPIES)  # what a repeat or mirror can work on
EDGE_STEPS = (Round, Chamfer)
STEP_TYPES = {
    step.kind: step
    for step in (
        *DRAWINGS, Pull, Pocket, Holes, Round, Chamfer, Hollow, Repeat, Mirror
    )
}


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
    """The steps that make the part. Names don't change it, so they're left off."""
    out = left_out(steps)
    return tuple(replace(s, name="") if s.name else s for s in steps if s.id not in out)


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
            raise DesignError(f"{step.title}: {name} has to be between {low:g} and {high:g}")
    for name, allowed in getattr(step, "choices", {}).items():
        if getattr(step, name) not in allowed:
            raise DesignError(f"{step.title}: {name} has to be one of {', '.join(allowed)}")
    if step.name != tidy_name(step.name):
        raise DesignError(f"A step's name can be up to {LONGEST_NAME} ordinary letters.")
    for name in ("edges", "faces"):
        if hasattr(step, name) and not getattr(step, name):
            raise DesignError(f"{step.title} needs at least one of the part's {name}.")
    step.check()


class Document:
    MERGE_SECONDS = 0.8

    def __init__(self, steps=()):
        self.steps = tuple(steps)
        self._saved = self.steps
        self._undo: list[tuple] = []
        self._redo: list[tuple] = []
        self._last_change = (None, 0.0)

    # --- reading ----------------------------------------------------------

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
        for steps in (*reversed(self._undo), *self._redo):
            for step in steps:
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
        return self.steps != self._saved

    # --- changing ---------------------------------------------------------

    def _set(self, steps, merge_key=None) -> None:
        steps = tuple(steps)
        if steps == self.steps:
            return
        # Holding down an arrow on a number box is one undo, not fifty.
        now = time.monotonic()
        key, when = self._last_change
        merge = merge_key is not None and key == merge_key and now - when < self.MERGE_SECONDS
        if not merge:
            self._undo.append(self.steps)
        self._last_change = (merge_key, now)
        self._redo.clear()
        self.steps = steps

    def add(self, step_type, **settings):
        # Never reuse a number that undo could bring back, or that a step still
        # remembers a face by. A new step must not pass for a deleted one.
        everything = [s for steps in (self.steps, *self._undo, *self._redo) for s in steps]
        used = {s.id for s in everything}
        for step in everything:
            for ref in step.refs():
                used |= ref.made_by()
        step_id = 1 + max(used, default=0)
        step = step_type(id=step_id, **settings)
        _check(step)
        self._set((*self.steps, step))
        return step

    def change(self, step_id, **settings) -> None:
        new = replace(self.step(step_id), **settings)
        _check(new)
        # A new name or a tick is always its own undo.
        sizes = not any(type(value) in (str, bool) for value in settings.values())
        self._set(
            (new if s.id == step_id else s for s in self.steps),
            merge_key=(step_id, *sorted(settings)) if sizes else None,
        )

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
            self._redo.append(self.steps)
            self.steps = self._undo.pop()
            self._last_change = (None, 0.0)

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self.steps)
            self.steps = self._redo.pop()
            self._last_change = (None, 0.0)

    # --- files ------------------------------------------------------------

    def save(self, path) -> None:
        data = {
            "format": "datum",
            "version": FORMAT_VERSION,
            "units": "mm",
            "steps": [{"kind": s.kind, **asdict(s)} for s in self.steps],
        }
        # Write next to the old file and swap, so a crash can't leave half a design.
        unfinished = f"{path}.saving"
        with open(unfinished, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
            file.write("\n")
        os.replace(unfinished, path)
        self._saved = self.steps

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
        return cls(steps)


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
