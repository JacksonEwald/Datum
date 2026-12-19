"""Measures points, edges and faces on the exact shape, never on the triangles.

Nothing in here knows about windows. All sizes are in millimetres.
"""

import math
from dataclasses import dataclass

from build123d import Edge, Face, GeomType, Vertex
from build123d.topology import downcast
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp_Face
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt, gp_Vec
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX

from datum.build import wall_at
from datum.geometry import edge_info, face_info
from datum.model import DesignError

PARALLEL = 1e-6  # how far apart two directions can be and still count as the same


@dataclass(frozen=True)
class Reading:
    title: str
    rows: tuple[tuple[str, str], ...]  # what it is, and the answer
    line: tuple | None = None  # the two ends of what was measured, to draw on the part
    marks: tuple = ()  # points to show a cross on


@dataclass(frozen=True)
class _Thing:
    """What's needed to compare one picked shape with another."""

    shape: object
    point: tuple | None = None  # a corner, or the middle of a round edge
    way: tuple | None = None  # along a straight edge or an axis, or out of a flat face
    flat: bool = False
    round: bool = False
    on: tuple | None = None  # any point on the line, axis or flat face


def _mm(value) -> str:
    return f"{_plain(value)} mm"


def _plain(value) -> str:
    return f"{round(value, 3) + 0.0:.10g}"


def _xyz(point) -> tuple:
    return point.X(), point.Y(), point.Z()


def _minus(a, b) -> tuple:
    return tuple(p - q for p, q in zip(a, b))


def _dot(a, b) -> float:
    return sum(p * q for p, q in zip(a, b))


def _along(point, way, far) -> tuple:
    return tuple(p + w * far for p, w in zip(point, way))


def _place(point) -> tuple:
    return tuple((axis, _mm(value)) for axis, value in zip("XYZ", point))


def _look_at(shape) -> _Thing:
    kind = shape.ShapeType()
    if kind == TopAbs_VERTEX:
        return _Thing(shape, point=_xyz(BRep_Tool.Pnt_s(downcast(shape))))
    if kind == TopAbs_EDGE:
        curve, sort = BRepAdaptor_Curve(downcast(shape)), Edge(shape).geom_type
        if sort == GeomType.LINE:
            line = curve.Line()
            return _Thing(shape, way=_xyz(line.Direction()), on=_xyz(line.Location()))
        if sort == GeomType.CIRCLE:
            circle = curve.Circle()
            middle = _xyz(circle.Location())
            way = _xyz(circle.Axis().Direction())
            return _Thing(shape, point=middle, way=way, round=True, on=middle)
        return _Thing(shape)
    surface, sort = BRepAdaptor_Surface(downcast(shape)), Face(shape).geom_type
    if sort == GeomType.PLANE:
        axis = surface.Plane().Axis()
        return _Thing(shape, way=_xyz(axis.Direction()), flat=True, on=_xyz(axis.Location()))
    if sort == GeomType.CYLINDER:
        axis = surface.Cylinder().Axis()
        return _Thing(shape, way=_xyz(axis.Direction()), round=True, on=_xyz(axis.Location()))
    return _Thing(shape)


# --- one thing ----------------------------------------------------------------


def measure_one(shape, whole, spot=None) -> Reading:
    """A point, an edge, or a face. `spot` is where a face was clicked."""
    kind = shape.ShapeType()
    if kind == TopAbs_VERTEX:
        point = _look_at(shape).point
        return Reading("Point", _place(point), marks=(point,))
    if kind == TopAbs_EDGE:
        return _one_edge(shape)
    return _one_face(shape, whole, spot)


def _size_rows(radius) -> tuple:
    return ("Diameter", _mm(radius * 2)), ("Radius", _mm(radius))


def _one_edge(shape) -> Reading:
    edge = Edge(shape)
    length = ("Length", _mm(edge.length))
    thing = _look_at(shape)
    if thing.round:
        middle = tuple((f"Centre {axis}", size) for axis, size in _place(thing.point))
        rows = (*_size_rows(BRepAdaptor_Curve(downcast(shape)).Circle().Radius()), *middle)
        return Reading("Round edge", (*rows, length), marks=(thing.point,))
    if thing.way is None:
        return Reading("Curved edge", (length,))
    ends = tuple((p.X, p.Y, p.Z) for p in (edge @ 0, edge @ 1))
    return Reading("Straight edge", (length,), line=ends, marks=ends)


def _one_face(shape, whole, spot) -> Reading:
    info, sort = face_info(shape), Face(shape).geom_type
    surface = BRepAdaptor_Surface(downcast(shape))
    title, rows = f"{info.name.split(',')[0]} face", ()
    if sort == GeomType.CYLINDER:
        rows = _size_rows(surface.Cylinder().Radius())
    elif sort == GeomType.SPHERE:
        rows = _size_rows(surface.Sphere().Radius())
    elif sort == GeomType.TORUS:  # what rounding a curved edge leaves behind
        rows = (("Rounded by", _mm(surface.Torus().MinorRadius())),)
    elif info.size:
        rows = (("Size", f"{_plain(info.size[0])} × {_mm(info.size[1])}"),)
    line = None
    if spot is not None:
        start, into = _straight_in(shape, spot)
        thick = wall_at(whole, start, into)
        if thick is not None:
            here = ("Thickness here", _mm(thick))
            rows = (*rows, here) if sort == GeomType.CYLINDER else (here, *rows)
            line = (start, _along(start, into, thick))
    return Reading(title, (*rows, ("Area", f"{_plain(info.area)} mm²")), line, line or ())


def _straight_in(shape, spot) -> tuple:
    """The exact point on the face nearest this spot, and the way into the part there."""
    face = downcast(shape)
    near = GeomAPI_ProjectPointOnSurf(gp_Pnt(*spot), BRep_Tool.Surface_s(face))
    if near.NbPoints() == 0:
        raise DesignError("Click a little further from the edge of that face.")
    u, v = near.LowerDistanceParameters()
    point, out = gp_Pnt(), gp_Vec()
    BRepGProp_Face(face).Normal(u, v, point, out)  # already points away from the part
    if out.Magnitude() < 1e-9:
        raise DesignError("That face comes to a point there. Click somewhere else on it.")
    out.Normalize()
    return _xyz(near.NearestPoint()), tuple(-value for value in _xyz(out))


# --- between two things ----------------------------------------------------------


def measure_two(one, other) -> Reading:
    a, b = _look_at(one), _look_at(other)
    rows, line = [], None
    if a.point and b.point:
        line = (a.point, b.point)
        word = "Centre to centre" if a.round and b.round else "Distance"
        if a.round != b.round:
            word = "Point to centre"
        rows.append((word, _mm(math.dist(*line))))
        rows += [
            (f"Along {axis}", _mm(abs(gap))) for axis, gap in zip("XYZ", _minus(*line))
        ]
    elif a.way and b.way:
        angle = _angle(a, b)
        if angle < math.degrees(PARALLEL):
            line = _between_parallel(a, b)
            word = "Centre to centre" if a.round and b.round else "Distance"
            if a.round != b.round:
                word = "From the centre"
            rows.append((word, _mm(math.dist(*line))))
            rows.append(("Angle", "0° (parallel)"))
        else:
            if a.round != b.round and a.flat == b.flat:
                line = _centre_to_edge(*((a, b) if a.round else (b, a)))
                rows.append(("From the centre", _mm(math.dist(*line))))
            wide = "" if angle > 90 - 1e-4 else f", or {_plain(180 - angle)}° the other way"
            rows.append(("Angle", f"{_plain(angle)}°{wide}"))
    elif (a.point and a.round) or (b.point and b.round):
        # From the middle of a hole to a corner, edge or face.
        middle, thing = (a, b) if a.point and a.round else (b, a)
        line = _closest(Vertex(*middle.point).wrapped, thing.shape)
        rows.append(("From the centre", _mm(math.dist(*line))))
    if a.flat != b.flat and (a.round or b.round or a.point or b.point):
        # A hole's middle, or a corner, straight out from a flat face.
        wall, thing = (a, b) if a.flat else (b, a)
        straight = _straight_out(wall, thing)
        if straight and math.dist(*straight) > 1e-6 and not any(name == "From the centre" for name, _ in rows):
            name = "From the centre" if thing.round else "Straight out"
            rows.insert(0, (name, _mm(math.dist(*straight))))
            line = straight
    gap = _closest(one, other)
    size = _mm(math.dist(*gap))
    if not (a.point and b.point and not a.round and not b.round) and size not in (
        answer for name, answer in rows if name == "Distance"
    ):
        rows.append(("Closest gap", "touching" if size == "0 mm" else size))
    if line is None and size != "0 mm":
        line = gap
    return Reading("Between the two", tuple(rows), line, line or ())


def _cross(a, b) -> tuple:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _angle(a, b) -> float:
    """Between 0 and 90 degrees. A flat face leans the way it lies, not the way it faces."""
    across = math.hypot(*_cross(a.way, b.way))
    angle = math.degrees(math.atan2(across, abs(_dot(a.way, b.way))))
    return angle if a.flat == b.flat else max(0.0, 90 - angle)


def _between_parallel(a, b) -> tuple:
    """The shortest straight line between two parallel faces, lines or axes."""
    if a.flat and not b.flat:
        return _between_parallel(b, a)[::-1]
    if b.flat:
        start = _middle(a)
        return start, _along(start, b.way, _dot(_minus(b.on, start), b.way))
    start = _middle(a)
    return start, _along(b.on, b.way, _dot(_minus(start, b.on), b.way))


def _centre_to_edge(hole, edge) -> tuple:
    """From a round edge's middle, or a hole's axis, to a straight edge."""
    if hole.point:
        return _closest(Vertex(*hole.point).wrapped, edge.shape)
    # Where the two lines pass nearest to each other.
    apart = _minus(hole.on, edge.on)
    turn = _dot(hole.way, edge.way)
    far = (turn * _dot(edge.way, apart) - _dot(hole.way, apart)) / (1 - turn * turn)
    start = _along(hole.on, hole.way, far)
    return start, _along(edge.on, edge.way, _dot(_minus(start, edge.on), edge.way))


def _middle(thing) -> tuple:
    """A point to measure from, beside the shape that was picked."""
    if thing.point:
        return thing.point
    shape = Face(thing.shape) if thing.shape.ShapeType() == TopAbs_FACE else Edge(thing.shape)
    centre = shape.center()
    centre = (centre.X, centre.Y, centre.Z)
    if thing.flat:
        return centre
    return _along(thing.on, thing.way, _dot(_minus(centre, thing.on), thing.way))


def _straight_out(wall, thing) -> tuple | None:
    """From a corner, or a hole's middle, straight to a flat face. None if it tilts."""
    if thing.point is None:
        if not thing.round or abs(_dot(thing.way, wall.way)) > PARALLEL:
            return None
    start = _middle(thing)
    return start, _along(start, wall.way, _dot(_minus(wall.on, start), wall.way))


def _closest(one, other) -> tuple:
    found = BRepExtrema_DistShapeShape(one, other)
    if not found.IsDone() or found.NbSolution() == 0:
        raise DesignError("Datum couldn't measure between those two.")
    return _xyz(found.PointOnShape1(1)), _xyz(found.PointOnShape2(1))
