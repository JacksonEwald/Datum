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
from dataclasses import asdict, dataclass, fields, replace
from typing import ClassVar

# 2 added faces, edges, pockets, rounding and hollow parts. Version 1 files still open.
FORMAT_VERSION = 2

BIGGEST = 2000.0
SIZE = (0.01, BIGGEST)
PLACE = (-BIGGEST, BIGGEST)
COUNT = (1, 20)
TURN = (-180.0, 180.0)


class DesignError(Exception):
    """Something is wrong that the person designing can read and fix."""


# Which steps a face's name mentions: "6.in(2.end)" mentions steps 6 and 2.
_STEP_IN_NAME = re.compile(r"(\d+)\.")
_NAME = re.compile(r"[0-9a-z.()|+-]{3,4000}")


@dataclass(frozen=True)
class FaceRef:
    """A face of the part, remembered by which step made it (see naming.py)."""

    names: tuple[str, ...]
    label: str = ""  # only for showing: "Top", "Front"...

    def made_by(self) -> set[int]:
        return {int(n) for name in self.names for n in _STEP_IN_NAME.findall(name)}


@dataclass(frozen=True)
class EdgeRef:
    """An edge, remembered as the place where two faces meet."""

    a: tuple[str, ...]
    b: tuple[str, ...]

    def made_by(self) -> set[int]:
        return FaceRef(self.a).made_by() | FaceRef(self.b).made_by()


class _Step:
    def check(self) -> None:
        """Rules about several settings together."""

    def refs(self) -> tuple:
        """The faces and edges this step was told to use."""
        return ()


class _OnFace(_Step):
    def refs(self) -> tuple:
        return (self.on,) if self.on else ()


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

    def check(self) -> None:
        if self.length <= self.width:
            raise DesignError("Slot: length has to be more than width. Use a circle instead?")

    def summary(self) -> str:
        return f"{self.length:g} × {self.width:g} mm"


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


def _count(things, word) -> str:
    return f"{len(things)} {word}{'' if len(things) == 1 else 's'}"


SKETCHES = (Rectangle, Circle, Slot)
USES_SKETCH = (Pull, Pocket)
EDGE_STEPS = (Round, Chamfer)
STEP_TYPES = {
    step.kind: step
    for step in (Rectangle, Circle, Slot, Pull, Pocket, Holes, Round, Chamfer, Hollow)
}


def _check(step) -> None:
    for name, (low, high) in step.limits.items():
        value = getattr(step, name)
        if not low <= value <= high:
            raise DesignError(f"{step.title}: {name} has to be between {low:g} and {high:g}")
    for name, allowed in getattr(step, "choices", {}).items():
        if getattr(step, name) not in allowed:
            raise DesignError(f"{step.title}: {name} has to be one of {', '.join(allowed)}")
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
        return [s for s in self.steps if isinstance(s, SKETCHES) and s.id not in used]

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
        self._set(
            (new if s.id == step_id else s for s in self.steps),
            merge_key=(step_id, *sorted(settings)),
        )

    def delete(self, step_id) -> list:
        """Delete a step and anything that can't exist without it."""
        gone = [
            s
            for s in self.steps
            if s.id == step_id or (isinstance(s, USES_SKETCH) and s.sketch == step_id)
        ]
        self._set(s for s in self.steps if s not in gone)
        return gone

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
        if version == 1 and field.name == "on":
            continue  # version 1 only had the ground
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
    return step
