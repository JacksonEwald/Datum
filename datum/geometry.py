"""Describes faces picked in the 3D view. Nothing in here knows about windows or screens.

All sizes are in millimetres.
"""

from dataclasses import dataclass

from build123d import Face, GeomType
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib

DIRECTIONS = {
    (0, 0, 1): "Top",
    (0, 0, -1): "Bottom",
    (0, -1, 0): "Front",
    (0, 1, 0): "Back",
    (1, 0, 0): "Right",
    (-1, 0, 0): "Left",
}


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
