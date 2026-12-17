"""Describes faces picked in the 3D view. Nothing in here knows about windows or screens.

All sizes are in millimetres.
"""

import math
from dataclasses import dataclass

from build123d import Edge, Face, GeomType
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.gp import gp_Pnt, gp_Vec

from datum.model import DesignError

DIRECTIONS = {
    (0, 0, 1): "Top",
    (0, 0, -1): "Bottom",
    (0, -1, 0): "Front",
    (0, 1, 0): "Back",
    (1, 0, 0): "Right",
    (-1, 0, 0): "Left",
}


@dataclass(frozen=True)
class Placement:
    """Where a drawing sits: a flat face, with its across and up directions.

    Positions on a straight face are the same X, Y and Z as everywhere else, so
    "20 mm up" on the side of a case means 20 mm above the ground.
    """

    origin: tuple[float, float, float]
    across: tuple[float, float, float]
    up: tuple[float, float, float]
    out: tuple[float, float, float]  # away from the part
    into: tuple[float, float, float]  # the way a cut goes

    def point(self, x, y) -> tuple[float, float, float]:
        return tuple(o + x * a + y * u for o, a, u in zip(self.origin, self.across, self.up))

    def position(self, point) -> tuple[float, float]:
        offset = [p - o for p, o in zip(point, self.origin)]
        return (
            sum(o * a for o, a in zip(offset, self.across)),
            sum(o * u for o, u in zip(offset, self.up)),
        )

    def moved(self, change) -> "Placement":
        """The same place after a move, turn or mirror (an OpenCascade gp_Trsf)."""

        def turn(direction):
            made = gp_Vec(*direction).Transformed(change)
            return made.X(), made.Y(), made.Z()

        start = gp_Pnt(*self.origin).Transformed(change)
        return Placement(
            (start.X(), start.Y(), start.Z()),
            *(turn(way) for way in (self.across, self.up, self.out, self.into)),
        )

    def turned(self, degrees) -> tuple[tuple, tuple]:
        """The across and up directions after turning a drawing on the face."""
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        across = tuple(c * a + s * u for a, u in zip(self.across, self.up))
        return across, tuple(c * u - s * a for a, u in zip(self.across, self.up))


def face_placement(shape) -> Placement:
    """Where drawings go on this flat face."""
    face = Face(shape)
    if face.geom_type != GeomType.PLANE:
        raise DesignError("Drawing only works on a flat face.")
    normal = face.normal_at()
    out = tuple(round(v, 12) + 0.0 for v in (normal.X, normal.Y, normal.Z))
    middle = face.center()
    reach = sum(m * o for m, o in zip((middle.X, middle.Y, middle.Z), out))
    origin = tuple(reach * o for o in out)  # the point of the face's plane nearest to 0, 0, 0
    x, y, z = out
    if abs(z) > 0.9999:
        across, up = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    elif abs(y) > 0.9999:
        across, up = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
    elif abs(x) > 0.9999:
        across, up = (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    else:  # a sloped face: across is level, up is uphill
        flat = math.hypot(x, y)
        across = (-y / flat, x / flat, 0.0)
        up = (-z * across[1], z * across[0], x * across[1] - y * across[0])
    return Placement(origin, across, up, out, tuple(-v for v in out))


def bounds(shape) -> tuple[tuple, tuple]:
    """The lowest and highest corner of an OpenCascade shape.

    build123d's own bounding_box() throws away the triangles the 3D view is
    using, and then picked faces stop lighting up. This leaves them alone.
    """
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    low, high = box.CornerMin(), box.CornerMax()
    return (low.X(), low.Y(), low.Z()), (high.X(), high.Y(), high.Z())


@dataclass(frozen=True)
class FaceInfo:
    name: str
    size: tuple[float, float] | None
    area: float

    def describe(self) -> str:
        size = f"{self.size[0]:g} × {self.size[1]:g} mm, " if self.size else ""
        return f"{self.name} face: {size}area {self.area:.6g} mm²"


def face_info(shape) -> FaceInfo:
    """Describe one face picked in the 3D view (an OpenCascade shape)."""
    face = Face(shape)
    area = round(face.area, 3)
    if face.geom_type == GeomType.CYLINDER:
        return FaceInfo(f"Round, {round(face.radius * 2, 3):g} mm across,", None, area)
    if face.geom_type != GeomType.PLANE:
        return FaceInfo("Curved", None, area)

    normal = face.normal_at()
    key = tuple(round(v) for v in (normal.X, normal.Y, normal.Z))
    straight = max(abs(v) for v in (normal.X, normal.Y, normal.Z)) > 0.9999
    if not straight:
        return FaceInfo("Angled", None, area)

    # Skip the direction the face points in: a flat face has no thickness there.
    low, high = bounds(shape)
    spans = [round(h - l, 3) for l, h, n in zip(low, high, key) if n == 0]
    return FaceInfo(DIRECTIONS[key], (spans[0], spans[1]), area)


def face_middle(shape) -> tuple[float, float, float]:
    middle = Face(shape).center()
    return middle.X, middle.Y, middle.Z


@dataclass(frozen=True)
class EdgeInfo:
    name: str
    length: float

    def describe(self) -> str:
        return f"{self.name}, {self.length:g} mm long"


def edge_info(shape) -> EdgeInfo:
    """Describe one edge picked in the 3D view."""
    edge = Edge(shape)
    length = round(edge.length, 3)
    if edge.geom_type == GeomType.LINE:
        return EdgeInfo("Straight edge", length)
    if edge.geom_type == GeomType.CIRCLE:
        return EdgeInfo(f"Round edge, {round(edge.radius * 2, 3):g} mm across", length)
    return EdgeInfo("Curved edge", length)
