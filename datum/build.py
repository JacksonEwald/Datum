"""Turns the list of steps into an exact solid."""

import math
import os
import struct
from collections import OrderedDict
from dataclasses import dataclass, field, replace

from build123d import Circle as FlatCircle
from build123d import Edge, Face, Location, Part, Plane, Wire
from build123d import Rectangle as FlatRectangle
from build123d import export_step as write_step
from build123d.topology import downcast
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepOffset import BRepOffset_Skin
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
from OCP.BRepGProp import BRepGProp
from OCP.collections import List_TopoDS_Shape
from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Intersection
from OCP.gp import gp_Dir, gp_Lin, gp_Pnt, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_IN, TopAbs_SOLID
from OCP.TopoDS import TopoDS_Compound

from datum.geometry import Placement, bounds, face_placement
from datum.model import (
    EDGE_STEPS,
    SKETCHES,
    Circle,
    DesignError,
    Hollow,
    Holes,
    Pocket,
    Pull,
    Rectangle,
    Round,
)
from datum.naming import Body, follow, sub_shapes

GROUND = Placement((0, 0, 0), (1, 0, 0), (0, 1, 0), out=(0, 0, 1), into=(0, 0, 1))
PICK_AGAIN = "Click the right one on the part, then use the button below."
NO_PART = "There's nothing to cut yet. Pull a sketch into a solid first."


@dataclass(frozen=True)
class Result:
    part: object | None  # the solid, or None if nothing has been pulled yet
    failed_id: int | None = None  # the step that didn't work
    problem: str = ""
    body: Body | None = None  # the same solid, with its faces named
    places: dict = field(default_factory=dict)  # step id: where its drawing sits


@dataclass(frozen=True)
class Measurements:
    size: tuple[float, float, float]
    volume: float  # mm³
    pieces: int

    def describe(self) -> str:
        x, y, z = self.size
        text = f"{x:g} × {y:g} × {z:g} mm   ·   {self.volume / 1000:.2f} cm³"
        return text if self.pieces == 1 else f"{text}   ·   {self.pieces} separate pieces"


# --- drawing ---------------------------------------------------------------


def flat_shape(sketch, place=GROUND):
    """The sketch as a flat face, where it was drawn."""
    if isinstance(sketch, Rectangle):
        flat = FlatRectangle(sketch.width, sketch.depth)
    elif isinstance(sketch, Circle):
        flat = FlatCircle(sketch.diameter / 2)
    else:
        flat = _slot(sketch.length, sketch.width)
    return _sketch_plane(sketch, place) * flat


def _slot(length, width):
    """Exactly two straight sides and two round ends, so each gets one name."""
    end, side = (length - width) / 2, width / 2
    return Face(
        Wire(
            [
                Edge.make_line((-end, -side), (end, -side)),
                Edge.make_three_point_arc((end, -side), (end + side, 0), (end, side)),
                Edge.make_line((end, side), (-end, side)),
                Edge.make_three_point_arc((-end, side), (-end - side, 0), (-end, -side)),
            ]
        )
    )


def _sketch_plane(sketch, place) -> Plane:
    along, _ = place.turned(getattr(sketch, "turn", 0.0))
    return Plane(origin=place.point(sketch.x, sketch.y), x_dir=along, z_dir=place.out)


def hole_outlines(step: Holes, part, place=None) -> list:
    """Circles where the holes start, for showing where they are."""
    place = place or _top_of(part.wrapped)
    flat = Plane(origin=place.origin, x_dir=place.across, z_dir=place.out)
    circle = Edge.make_circle(step.diameter / 2, flat)
    middle = place.origin
    return [
        circle.moved(Location(tuple(p - m for p, m in zip(place.point(x, y), middle))))
        for x, y in step.centres()
    ]


def _top_of(shape) -> Placement:
    top = bounds(shape)[1][2]
    return replace(GROUND, origin=(0, 0, top), into=(0, 0, -1))


# --- making and joining solids ----------------------------------------------


def _shapes(shapes) -> List_TopoDS_Shape:
    made = List_TopoDS_Shape()
    for shape in shapes:
        made.Append(shape)
    return made


def _side_name(edge, sketch, place) -> str:
    """Which side of the sketch an edge is, whatever size the sketch is."""
    along, up = place.turned(getattr(sketch, "turn", 0.0))
    if isinstance(sketch, Circle):
        return "side"
    middle = Edge(edge) @ 0.5
    centre = place.point(sketch.x, sketch.y)
    offset = [m - c for m, c in zip((middle.X, middle.Y, middle.Z), centre)]
    x = sum(o * a for o, a in zip(offset, along))
    y = sum(o * u for o, u in zip(offset, up))
    if abs(x) > abs(y):  # the middle of a side is always straight across or straight up
        return "side-right" if x > 0 else "side-left"
    return "side-high" if y > 0 else "side-low"


def _prism(sketch, place, direction, length, step_id) -> Body:
    """Push a sketch along a straight line into a solid with named faces."""
    flat = flat_shape(sketch, place).faces()[0].wrapped
    maker = BRepPrimAPI_MakePrism(flat, gp_Vec(*(d * length for d in direction)))
    made = Body(maker.Shape())
    made.add_names(maker.FirstShape(), [f"{step_id}.start"])
    made.add_names(maker.LastShape(), [f"{step_id}.end"])
    for edge in sub_shapes(flat, TopAbs_EDGE):
        for face in maker.Generated(edge):
            made.add_names(face, [f"{step_id}.{_side_name(edge, sketch, place)}"])
    return made


def _combine(operation, body, tools) -> Body:
    operation.SetArguments(_shapes([body.shape]))
    operation.SetTools(_shapes(tool.shape for tool in tools))
    operation.SetNonDestructive(True)
    operation.SetRunParallel(True)
    operation.Build()
    if not operation.IsDone():
        raise DesignError("This shape couldn't be worked out. Try a slightly different size.")
    operation.SimplifyResult()  # flat faces that line up become one face
    return follow(operation, [body, *tools], operation.Shape())


def _volume(shape) -> float:
    found = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, found)
    return found.Mass()


def _cut(body, tools, misses) -> Body:
    cut = _combine(BRepAlgoAPI_Cut(), body, tools)
    left = _volume(cut.shape)
    if left < 1e-6:
        raise DesignError("This would remove the whole part.")
    if _volume(body.shape) - left < 1e-6:
        raise DesignError(misses)
    return cut


def _depth_range(shape, place) -> tuple[float, float]:
    """The nearest and furthest the shape goes, measured straight into the face."""
    flat = Plane(origin=place.origin, x_dir=place.across, z_dir=place.into)
    low, high = bounds(shape.Moved(flat.location.inverse().wrapped))
    return low[2], high[2]


def _past_the_end(body, place) -> float:
    return _depth_range(body.shape, place)[1] + 1


# --- one function for each kind of step --------------------------------------


def _pull(body, step, sketch, place):
    solid = _prism(sketch, place, place.out, step.height, step.id)
    return solid if body is None else _combine(BRepAlgoAPI_Fuse(), body, [solid])


def _pocket(body, step, sketch, place):
    if body is None:
        raise DesignError(NO_PART)
    misses = "This misses the part completely. Check its position."
    depth = step.depth
    if step.reach != "depth":
        depth = _past_the_end(body, place)
        if depth <= 1:
            raise DesignError(misses)
    if step.reach == "wall":
        depth = _first_wall(body, sketch, place, misses)
    return _cut(body, [_prism(sketch, place, place.into, depth, step.id)], misses)


def _first_wall(body, sketch, place, misses) -> float:
    """How thick the wall is under this sketch.

    Looks straight in from the middle and from points around the outline. Where
    the outline touches the floor or a side wall it would see a very long way, so
    anything more than twice the middle doesn't count as this wall.
    """
    outline = flat_shape(sketch, place).edges()
    points = [edge @ (step / 4) for edge in outline for step in range(4)]
    middle = _wall_at(body.shape, place.point(sketch.x, sketch.y), place.into)
    around = [_wall_at(body.shape, (p.X, p.Y, p.Z), place.into) for p in points]
    around = [depth for depth in around if depth is not None]
    if middle is None:
        if not around:
            raise DesignError(misses)
        middle = min(around)
    return max([middle, *(depth for depth in around if depth <= 2 * middle)])


def _wall_at(shape, point, into) -> float | None:
    """How far it is through solid material from here. None if there isn't any."""
    just_inside = gp_Pnt(*(p + 1e-3 * i for p, i in zip(point, into)))
    if BRepClass3d_SolidClassifier(shape, just_inside, 1e-5).State() != TopAbs_IN:
        return None
    look = IntCurvesFace_ShapeIntersector()
    look.Load(shape, 1e-6)
    look.Perform(gp_Lin(gp_Pnt(*point), gp_Dir(*into)), 1e-3, 1e6)
    hits = [look.WParameter(i) for i in range(1, look.NbPnt() + 1)]
    return min(hits, default=None)


def _drill(body, step, place):
    if body is None:
        raise DesignError("There's nothing to drill yet. Pull a sketch into a solid first.")
    if place is None:
        place = _top_of(body.shape)
    depth = _past_the_end(body, place) if step.through else step.depth
    misses = "This misses the part completely. Check its position."
    if depth <= 0:
        raise DesignError(misses)
    drills = []
    for number, (x, y) in enumerate(step.centres()):
        row, column = divmod(number, step.columns)
        one = Circle(id=step.id, diameter=step.diameter, x=x, y=y)
        drill = _prism(one, place, place.into, depth, step.id)
        # Each hole in the pattern needs its own name.
        drill.names = [
            frozenset(f"{name}-{column}-{row}" for name in names) for names in drill.names
        ]
        drills.append(drill)
    return _cut(body, drills, misses)


def _pair_name(body, one, other) -> str:
    return "|".join(sorted("+".join(sorted(body.names_of(face))) for face in (one, other)))


def _soften(body, step):
    """Rounds or chamfers edges."""
    if body is None:
        raise DesignError("There's nothing to round yet. Pull a sketch into a solid first.")
    if isinstance(step, Round):
        maker, size = BRepFilletAPI_MakeFillet(body.shape), step.radius
    else:
        maker, size = BRepFilletAPI_MakeChamfer(body.shape), step.size
    wanted = []
    for ref in step.edges:
        for edge in body.find_edges(ref):
            if not any(edge.IsSame(other) for other in wanted):
                wanted.append(edge)
    too_big = DesignError(f"{size:g} mm is too big for one of these edges. Try a smaller size.")
    try:
        for edge in wanted:
            # Rounding one edge also takes the ones that run smoothly on from it.
            if maker.Contour(downcast(edge)) == 0:
                maker.Add(size, downcast(edge))
        maker.Build()
        if not maker.IsDone():
            raise too_big
        result = maker.Shape()
    except DesignError:
        raise
    except Exception:
        raise too_big from None
    after = follow(maker, [body], result)
    for edge, one, other in body.edges():
        for face in maker.Generated(edge):
            after.add_names(face, [f"{step.id}.{step.kind}({_pair_name(body, one, other)})"])
    after.name_the_rest(f"{step.id}.corner")
    _must_be_sound(after, too_big)
    return after


def _hollow(body, step):
    if body is None:
        raise DesignError("There's nothing to hollow yet. Pull a sketch into a solid first.")
    solids = sub_shapes(body.shape, TopAbs_SOLID)
    if len(solids) != 1:
        raise DesignError("This only works on one solid piece. Join the pieces first.")
    opened = [face for ref in step.faces for face in body.find_faces(ref)]
    # Sharp inside corners first. Some shapes only work with rounded ones.
    for corners in (GeomAbs_Intersection, GeomAbs_Arc):
        after = _try_hollow(body, step, solids[0], opened, corners)
        if after is not None:
            return after
    raise DesignError(
        f"{step.wall:g} mm walls don't fit inside this shape. Try thinner walls. If small "
        "rounded edges are in the way, hollow the part first and round the outside after."
    )


def _try_hollow(body, step, solid, opened, corners):
    maker = BRepOffsetAPI_MakeThickSolid()
    try:
        maker.MakeThickSolidByJoin(
            solid, _shapes(opened), -step.wall, 1e-4, BRepOffset_Skin, False, False, corners
        )
        if not maker.IsDone():
            return None
        after = follow(maker, [body], maker.Shape())
    except Exception:  # how OpenCascade says it can't
        return None
    for face, names in body.named_faces():
        for inside in maker.Generated(face):
            after.add_names(inside, [f"{step.id}.in({name})" for name in names])
    after.name_the_rest(f"{step.id}.corner")
    sound = BRepCheck_Analyzer(after.shape).IsValid()
    smaller = 0 < _volume(after.shape) < _volume(body.shape) - 1e-6
    return after if sound and smaller else None


def _must_be_sound(body, error) -> None:
    """OpenCascade can return a broken shape without saying so."""
    if not BRepCheck_Analyzer(body.shape).IsValid() or _volume(body.shape) <= 0:
        raise error


# --- running the list ---------------------------------------------------------


@dataclass(frozen=True)
class _State:
    body: Body | None = None
    places: dict = field(default_factory=dict)


def _place_on(body, ref) -> Placement:
    if body is None:
        raise DesignError("The face it was put on isn't there any more.")
    return face_placement(body.find_faces(ref, one_place=True)[0])


def _do(state, step, earlier) -> _State:
    body, places = state.body, state.places
    try:
        if getattr(step, "on", None) is not None:
            places = {**places, step.id: _place_on(body, step.on)}
        elif isinstance(step, SKETCHES):
            places = {**places, step.id: GROUND}
        if body is not None:
            for ref in step.refs():
                if hasattr(ref, "names"):
                    body.find_faces(ref)
                else:
                    body.find_edges(ref)
    except DesignError as error:
        raise DesignError(f"{error} {PICK_AGAIN}") from None

    if isinstance(step, (Pull, Pocket)):
        sketch = next(s for s in earlier if s.id == step.sketch)
        make = _pull if isinstance(step, Pull) else _pocket
        body = make(body, step, sketch, places[sketch.id])
    elif isinstance(step, Holes):
        body = _drill(body, step, places.get(step.id))
    elif isinstance(step, EDGE_STEPS):
        body = _soften(body, step)
    elif isinstance(step, Hollow):
        body = _hollow(body, step)
    return _State(body, places)


class Builder:
    """Rebuilds the part, reusing every step up to the first one that changed."""

    KEEP = 200

    def __init__(self):
        self._done = OrderedDict()

    def build(self, steps, starting=lambda step: None) -> Result:
        """`starting` is told about each step just before it's worked out."""
        state, failed_id, problem = _State(), None, ""
        for count, step in enumerate(steps, start=1):
            key = tuple(steps[:count])
            if key in self._done:
                self._done.move_to_end(key)
                state = self._done[key]
                continue
            starting(step)
            try:
                state = _do(state, step, steps[: count - 1])
            except DesignError as error:
                failed_id, problem = step.id, str(error)
                break
            except Exception as error:  # OpenCascade gave up on this shape
                failed_id, problem = step.id, f"This shape couldn't be made. ({error})"
                break
            self._done[key] = state
            while len(self._done) > self.KEEP:
                self._done.popitem(last=False)
        return result_of(state.body, failed_id, problem, state.places)


def result_of(body, failed_id=None, problem="", places=None) -> Result:
    part = None if body is None else Part(_as_compound(body.shape))
    return Result(part, failed_id, problem, body, places or {})


def _as_compound(shape):
    if isinstance(shape, TopoDS_Compound):
        return shape
    made, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(made)
    builder.Add(made, shape)
    return made


def separate(result: Result) -> Result:
    """A copy that shares nothing with the builder, safe to show while it works."""
    if result.body is None:
        return result
    body = result.body.copy()
    # Work out the triangles for the screen here, because it's slow on big parts.
    low, high = bounds(body.shape)
    finest = max(h - l for l, h in zip(low, high)) / 1000
    BRepMesh_IncrementalMesh(body.shape, finest, False, math.radians(15), True)
    return result_of(body, result.failed_id, result.problem, result.places)


# --- measuring and exporting ---------------------------------------------------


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


def export_step(part, path) -> None:
    """Write the exact shape, for machine shops and other CAD programs."""
    unfinished = f"{path}.saving"
    if not write_step(part, unfinished):
        raise OSError("OpenCascade couldn't write the file.")
    os.replace(unfinished, path)
