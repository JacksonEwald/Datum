"""Turns the list of steps into an exact solid."""

import os
import struct
from collections import OrderedDict
from dataclasses import dataclass

from build123d import Align, Circle as FlatCircle, Cylinder, Pos, Rectangle as FlatRectangle
from build123d import extrude

from datum.geometry import bounds
from datum.model import DesignError, Holes, Pull, Rectangle

GROUND_UP = (Align.CENTER, Align.CENTER, Align.MIN)


@dataclass(frozen=True)
class Result:
    part: object | None  # the solid, or None if nothing has been pulled yet
    failed_id: int | None = None  # the step that didn't work
    problem: str = ""


@dataclass(frozen=True)
class Measurements:
    size: tuple[float, float, float]
    volume: float  # mm³
    pieces: int

    def describe(self) -> str:
        x, y, z = self.size
        text = f"{x:g} × {y:g} × {z:g} mm   ·   {self.volume / 1000:.2f} cm³"
        return text if self.pieces == 1 else f"{text}   ·   {self.pieces} separate pieces"


def flat_shape(sketch):
    """The sketch as a flat face on the ground."""
    if isinstance(sketch, Rectangle):
        flat = FlatRectangle(sketch.width, sketch.depth)
    else:
        flat = FlatCircle(sketch.diameter / 2)
    return Pos(sketch.x, sketch.y, 0) * flat


def hole_outlines(step: Holes, part) -> list:
    """Flat circles at the top of the part, for showing where the holes are."""
    top = bounds(part.wrapped)[1][2]
    return [Pos(x, y, top) * FlatCircle(step.diameter / 2) for x, y in step.centres()]


def _pull(part, step, earlier):
    sketch = next(s for s in earlier if s.id == step.sketch)
    solid = extrude(flat_shape(sketch), amount=step.height)
    return solid if part is None else part + solid


def _drill(part, step):
    if part is None:
        raise DesignError("There's nothing to drill yet. Pull a sketch into a solid first.")
    low, high = bounds(part.wrapped)
    bottom, top = low[2], high[2]
    # Go a little past each surface, so the drill never ends exactly on one.
    start = bottom - 1 if step.through else top - step.depth
    drill = Cylinder(step.diameter / 2, top + 1 - start, align=GROUND_UP)
    drilled = part - [Pos(x, y, start) * drill for x, y in step.centres()]

    if not drilled or drilled.volume < 1e-6:
        raise DesignError("This would remove the whole part.")
    if part.volume - drilled.volume < 1e-6:
        raise DesignError("This misses the part completely. Check its position.")
    return drilled


class Builder:
    """Rebuilds the part, reusing every step up to the first one that changed."""

    KEEP = 200

    def __init__(self):
        self._done = OrderedDict()

    def build(self, steps) -> Result:
        part = None
        for count, step in enumerate(steps, start=1):
            key = tuple(steps[:count])
            if key in self._done:
                self._done.move_to_end(key)
                part = self._done[key]
                continue
            try:
                if isinstance(step, Pull):
                    part = _pull(part, step, steps[: count - 1])
                elif isinstance(step, Holes):
                    part = _drill(part, step)
            except DesignError as error:
                return Result(part, step.id, str(error))
            except Exception as error:  # OpenCascade gave up on this shape
                return Result(part, step.id, f"This shape couldn't be made. ({error})")
            self._done[key] = part
            while len(self._done) > self.KEEP:
                self._done.popitem(last=False)
        return Result(part)


def measure(part) -> Measurements:
    low, high = bounds(part.wrapped)
    size = tuple(round(h - l, 3) for l, h in zip(low, high))
    return Measurements(size, part.volume, len(part.solids()))


def export_stl(part, path) -> int:
    """Write a binary STL and return how many triangles it has.

    0.01 mm is far finer than a 3D printer can print.
    """
    points, triangles = part.tessellate(0.01, 0.1)
    points = [(p.X, p.Y, p.Z) for p in points]
    out = bytearray(b"Datum, millimetres".ljust(80, b" "))
    out += struct.pack("<I", len(triangles))
    for triangle in triangles:
        a, b, c = (points[i] for i in triangle)
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        normal = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        length = sum(n * n for n in normal) ** 0.5 or 1.0
        out += struct.pack("<12fH", *(n / length for n in normal), *a, *b, *c, 0)

    unfinished = f"{path}.saving"
    with open(unfinished, "wb") as file:
        file.write(out)
    os.replace(unfinished, path)
    return len(triangles)
