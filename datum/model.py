"""The design: a list of steps, with undo and saving.

A step only remembers its settings. The solid is worked out from the steps in
build.py, so any size can be changed later. Nothing in here knows about windows
or OpenCascade. All sizes are in millimetres.
"""

import json
import math
import os
import time
from dataclasses import asdict, dataclass, fields, replace
from typing import ClassVar

FORMAT_VERSION = 1

BIGGEST = 2000.0
SIZE = (0.01, BIGGEST)
PLACE = (-BIGGEST, BIGGEST)
COUNT = (1, 20)


class DesignError(Exception):
    """Something is wrong that the person designing can read and fix."""


@dataclass(frozen=True)
class Rectangle:
    kind: ClassVar[str] = "rectangle"
    title: ClassVar[str] = "Rectangle"
    limits: ClassVar[dict] = {"width": SIZE, "depth": SIZE, "x": PLACE, "y": PLACE}

    id: int
    width: float = 60.0
    depth: float = 40.0
    x: float = 0.0
    y: float = 0.0

    def summary(self) -> str:
        return f"{self.width:g} × {self.depth:g} mm"


@dataclass(frozen=True)
class Circle:
    kind: ClassVar[str] = "circle"
    title: ClassVar[str] = "Circle"
    limits: ClassVar[dict] = {"diameter": SIZE, "x": PLACE, "y": PLACE}

    id: int
    diameter: float = 30.0
    x: float = 0.0
    y: float = 0.0

    def summary(self) -> str:
        return f"{self.diameter:g} mm across"


@dataclass(frozen=True)
class Pull:
    kind: ClassVar[str] = "pull"
    title: ClassVar[str] = "Pull"
    limits: ClassVar[dict] = {"height": SIZE}

    id: int
    sketch: int
    height: float = 5.0

    def summary(self) -> str:
        return f"{self.height:g} mm up"


@dataclass(frozen=True)
class Holes:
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


SKETCHES = (Rectangle, Circle)
STEP_TYPES = {step.kind: step for step in (Rectangle, Circle, Pull, Holes)}


def _check(step) -> None:
    for name, (low, high) in step.limits.items():
        value = getattr(step, name)
        if not low <= value <= high:
            raise DesignError(f"{step.title}: {name} has to be between {low:g} and {high:g}")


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
        """Sketches that haven't been pulled into a solid yet."""
        used = {s.sketch for s in self.steps if isinstance(s, Pull)}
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
        # Never reuse a number that undo could bring back.
        everything = [self.steps, *self._undo, *self._redo]
        step_id = 1 + max((s.id for steps in everything for s in steps), default=0)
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
            if s.id == step_id or (isinstance(s, Pull) and s.sketch == step_id)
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
            steps.append(_read_step(number, saved, steps))
        return cls(steps)


def _read_step(number, saved, earlier):
    """Turn one saved step back into a real one, trusting nothing in the file."""
    damaged = DesignError(f"This design file is damaged at step {number}.")
    if not isinstance(saved, dict) or not isinstance(saved.get("kind"), str):
        raise damaged
    step_type = STEP_TYPES.get(saved["kind"])
    if step_type is None:
        raise DesignError(f"Step {number} is a kind this version of Datum doesn't know.")

    settings = {}
    for field in fields(step_type):
        value = saved.get(field.name)
        if field.type in (float, "float"):
            good = type(value) in (int, float) and math.isfinite(value)
            value = float(value) if good else value
        else:
            good = type(value) is field.type
        if not good:
            raise damaged
        settings[field.name] = value
    step = step_type(**settings)
    _check(step)

    if step.id < 1 or any(s.id == step.id for s in earlier):
        raise damaged
    if isinstance(step, Pull):
        if not any(isinstance(s, SKETCHES) and s.id == step.sketch for s in earlier):
            raise damaged
        if any(isinstance(s, Pull) and s.sketch == step.sketch for s in earlier):
            raise damaged
    return step
