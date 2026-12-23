"""Turns the list of steps into an exact solid."""

import math
import os
import struct
from collections import OrderedDict
from dataclasses import dataclass, field, replace

from build123d import Compound, Edge, Face, Location, Part, Plane, Vector, Wire
from build123d import export_step as write_step
from build123d.topology import downcast
from OCP.BRep import BRep_Builder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy, BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepClass3d import BRepClass3d_SolidClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepOffset import BRepOffset_Skin
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakePrism
from OCP.BRepGProp import BRepGProp
from OCP.collections import List_TopoDS_Shape
from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Intersection
from OCP.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_SOLID
from OCP.TopoDS import TopoDS_Compound

from datum import hardware, kit
from datum.geometry import Placement, bounds, face_placement
from datum.mesh import has_gaps
from datum.model import (
    DRAWINGS,
    EDGE_STEPS,
    Circle,
    DesignError,
    Hollow,
    Holes,
    KitPart,
    Mirror,
    Outline,
    Pocket,
    Polygon,
    Pull,
    Rectangle,
    Repeat,
    Round,
    Sketch,
    Slot,
    usable,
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
    if isinstance(sketch, Sketch):
        return _sketch_faces(sketch, place)
    sides = [edge for _, edge in sketch_sides(sketch, place)]
    if isinstance(sketch, Outline):
        _must_not_cross(sides)
    return Face(Wire(sides))


def sketch_sides(sketch, place=GROUND) -> list:
    """Every side as (name, edge), named by its job whatever size the sketch is."""
    if isinstance(sketch, Circle):
        flat = Plane(origin=place.point(sketch.x, sketch.y), x_dir=place.across, z_dir=place.out)
        return [("side", Edge.make_circle(sketch.diameter / 2, flat))]
    if isinstance(sketch, Sketch):
        return [
            (f"side-{p.number}", _piece_edge(sketch, p, place)) for p in sketch.pieces if not p.guide
        ]
    if isinstance(sketch, Outline):
        return [
            (f"side-{number}", _side(place, start, middle, end, corner.arc != 0))
            for corner, (number, start, middle, end) in zip(sketch.corners, sketch.sides())
        ]
    if isinstance(sketch, Polygon):
        spots = sketch.points()
        return [
            (f"side-{i}", _side(place, spot, None, spots[(i + 1) % len(spots)], False))
            for i, spot in enumerate(spots)
        ]

    along, up = place.turned(getattr(sketch, "turn", 0.0))
    middle = replace(place, origin=place.point(sketch.x, sketch.y), across=along, up=up)
    if isinstance(sketch, Rectangle):
        x, y, bulge = sketch.width / 2, sketch.depth / 2, 0.0
    else:
        x, y, bulge = (sketch.length - sketch.width) / 2, sketch.width / 2, sketch.width / 2
    return [
        ("side-low", _side(middle, (-x, -y), None, (x, -y), False)),
        ("side-right", _side(middle, (x, -y), (x + bulge, 0), (x, y), bulge > 0)),
        ("side-high", _side(middle, (x, y), None, (-x, y), False)),
        ("side-left", _side(middle, (-x, y), (-x - bulge, 0), (-x, -y), bulge > 0)),
    ]


def _side(place, start, middle, end, curved) -> Edge:
    if curved:
        return Edge.make_three_point_arc(*(place.point(*spot) for spot in (start, middle, end)))
    return Edge.make_line(place.point(*start), place.point(*end))


def guide_sides(sketch, place=GROUND) -> list:
    """The guide lines of a sketch, which never become part of the solid."""
    return [_piece_edge(sketch, p, place) for p in sketch.pieces if p.guide]


def _piece_edge(sketch, piece, place) -> Edge:
    spots = [sketch.where(n) for n in piece.spots]
    if piece.kind == "line":
        return _side(place, spots[0], None, spots[1], False)
    if piece.kind == "circle":
        flat = Plane(origin=place.point(*spots[0]), x_dir=place.across, z_dir=place.out)
        return Edge.make_circle(piece.radius, flat)
    (cx, cy), start, end = spots
    first = math.atan2(start[1] - cy, start[0] - cx)
    last = math.atan2(end[1] - cy, end[0] - cx)
    while last <= first:
        last += 2 * math.pi  # arcs go anticlockwise, from start to end
    halfway, reach = (first + last) / 2, math.dist((cx, cy), start)
    middle = (cx + reach * math.cos(halfway), cy + reach * math.sin(halfway))
    return _side(place, start, middle, end, True)


def sketch_loops(sketch) -> list[list]:
    """The pieces of each closed shape, in order round it. Guides aren't part of any.

    Says what's wrong if a line is left open or three meet at one point.
    """
    joined = {}  # a point that's joined to another by a rule counts as that one

    def same(n):
        while n in joined:
            n = joined[n]
        return n

    for rule in sketch.rules:
        if rule.kind == "joined" and all(t[0] == "s" for t in rule.things):
            a, b = (same(int(t[1:])) for t in rule.things)
            if a != b:
                joined[b] = a
    loops, ends = [], {}
    for piece in sketch.pieces:
        if piece.guide:
            continue
        if piece.kind == "circle":
            loops.append([piece])
            continue
        for n in piece.spots[-2:]:  # an arc's centre isn't one of its ends
            ends.setdefault(same(n), []).append(piece)
    for point, there in ends.items():
        x, y = sketch.where(point)
        if len(there) == 1:
            raise DesignError(
                f"{there[0].kind.capitalize()} {there[0].number} has an open end at {x:g}, {y:g}. "
                "Join it to another line, or make it a guide."
            )
        if len(there) > 2:
            raise DesignError(
                f"{len(there)} lines meet at {x:g}, {y:g}. A shape's corners join two lines each."
            )
    left = {p.number: p for there in ends.values() for p in there}
    while left:
        first = next(iter(left.values()))
        loop, piece, point = [], first, same(first.spots[-2])
        while True:
            loop.append(left.pop(piece.number))
            point = next(same(n) for n in piece.spots[-2:] if same(n) != point)
            piece = next((p for p in ends[point] if p.number != piece.number), None)
            if piece is None or piece.number not in left:
                break
        loops.append(loop)
    return loops


def _sketch_faces(sketch, place):
    """Each closed shape as a face, with the shapes inside it as holes."""
    loops = sketch_loops(sketch)
    if not loops:
        raise DesignError("This sketch has no closed shape to use. Draw one that joins up.")
    wires = []
    for loop in loops:
        edges = [_piece_edge(sketch, p, place) for p in loop]
        if len(edges) > 1:
            _must_not_cross(edges)
        try:
            wires.append(Wire(edges))
        except Exception:
            raise DesignError("One of this sketch's shapes doesn't join up.") from None
    faces = [Face(wire) for wire in wires]
    for i, one in enumerate(wires):
        for other in wires[i + 1:]:
            if BRepExtrema_DistShapeShape(one.wrapped, other.wrapped).Value() < 1e-6:
                raise DesignError("Two shapes in this sketch touch or cross. Move one of them.")
    # A shape inside an odd number of others is a hole.
    inside = [
        [j for j, face in enumerate(faces) if j != i and _contains(face, wires[i])]
        for i in range(len(wires))
    ]
    made = []
    for i, face in enumerate(faces):
        if len(inside[i]) % 2:
            continue
        holes = [wires[j] for j in range(len(wires)) if i in inside[j] and len(inside[j]) == len(inside[i]) + 1]
        made.append(Face(wires[i], holes) if holes else face)
    return made[0] if len(made) == 1 else Compound(made)


def _contains(face, wire) -> bool:
    point = wire.edges()[0] @ 0.5
    return BRepClass_FaceClassifier(face.wrapped, gp_Pnt(point.X, point.Y, point.Z), 1e-7).State() == TopAbs_IN


def _must_not_cross(sides) -> None:
    """Sides may only touch where one ends and the next starts."""
    crossing = DesignError("This outline crosses itself. Move one of its corners.")
    count = len(sides)
    for i, one in enumerate(sides):
        for j in range(i + 1, count):
            other = sides[j]
            gap = BRepExtrema_DistShapeShape(one.wrapped, other.wrapped)
            if gap.Value() > 1e-6:
                continue
            shared = []
            if j == i + 1 or (i == 0 and j == count - 1):
                # Whichever way round each side runs. Sides that meet smoothly, such as
                # a line touching an arc, are within a hair of each other for a short
                # way either side of the corner, so a little room is allowed there.
                shared = [end for end in (one @ 0, one @ 1)
                          if min((end - other @ 0).length, (end - other @ 1).length) < 1e-4]
            for n in range(1, gap.NbSolution() + 1):
                spot = gap.PointOnShape1(n)
                where = Vector(spot.X(), spot.Y(), spot.Z())
                if all((where - corner).length > 0.01 for corner in shared):
                    raise crossing


def hole_outlines(step: Holes, part, place=None) -> list:
    """Circles where the holes start, for showing where they are."""
    place = place or _top_of(part.wrapped)
    flat = Plane(origin=place.origin, x_dir=place.across, z_dir=place.out)
    circle = Edge.make_circle(step.hole_size() / 2, flat)
    middle = place.origin
    return [
        circle.moved(Location(tuple(p - m for p, m in zip(place.point(x, y), middle))))
        for x, y in step.centres()
    ]


def kit_outlines(step: KitPart, part, place=None) -> list:
    """The board's outline and every hole and opening, for showing where it goes."""
    place = _turned(place or _top_of(part.wrapped), step)
    wide, tall = kit.PARTS[step.part].board
    found = [edge for _, edge in sketch_sides(Rectangle(id=step.id, width=wide, depth=tall), place)]
    for cut in step.cuts():
        found += [edge for _, edge in sketch_sides(_cut_sketch(step, cut), place)]
    return found


def _turned(place, step) -> Placement:
    """The face's directions, moved to the kit part's middle and turned with it."""
    along, up = place.turned(step.turn)
    return replace(place, origin=place.point(step.x, step.y), across=along, up=up)


def _cut_sketch(step, cut):
    """One of a kit part's cuts as a sketch, around the part's own middle."""
    grow = step.correction
    if cut.shape == "circle":
        return Circle(id=step.id, diameter=cut.width + grow, x=cut.x, y=cut.y)
    if cut.shape == "slot":
        return Slot(id=step.id, length=cut.width + grow, width=cut.height + grow, x=cut.x, y=cut.y)
    return Rectangle(id=step.id, width=cut.width + grow, depth=cut.height + grow, x=cut.x, y=cut.y)


def _top_of(shape) -> Placement:
    top = bounds(shape)[1][2]
    return replace(GROUND, origin=(0, 0, top), into=(0, 0, -1))


# --- making and joining solids ----------------------------------------------


def _shapes(shapes) -> List_TopoDS_Shape:
    made = List_TopoDS_Shape()
    for shape in shapes:
        made.Append(shape)
    return made


def _prism(sketch, place, direction, length, name) -> Body:
    """Push a sketch along a straight line into a solid. `name` names its faces."""
    flat = flat_shape(sketch, place).wrapped
    maker = BRepPrimAPI_MakePrism(flat, gp_Vec(*(d * length for d in direction)))
    made = Body(maker.Shape())
    for face in sub_shapes(flat, TopAbs_FACE):  # a sketch can have several shapes
        made.add_names(maker.FirstShape(face), [name("start")])
        made.add_names(maker.LastShape(face), [name("end")])
    middles = [(side, edge @ 0.5) for side, edge in sketch_sides(sketch, place)]
    for shape in sub_shapes(flat, TopAbs_EDGE):
        middle = Edge(shape) @ 0.5
        side = min(middles, key=lambda pair: (pair[1] - middle).length)[0]
        for face in maker.Generated(shape):
            made.add_names(face, [name(side)])
    return made


NOT_SOUND = "This shape couldn't be worked out. Try a slightly different size."


def _combine(operation, body, tools) -> Body:
    operation.SetArguments(_shapes([body.shape]))
    operation.SetTools(_shapes(tool.shape for tool in tools))
    operation.SetNonDestructive(True)
    operation.SetRunParallel(True)
    operation.Build()
    if not operation.IsDone():
        raise DesignError(NOT_SOUND)
    operation.SimplifyResult()  # flat faces that line up become one face
    return follow(operation, [body, *tools], operation.Shape())


def _join(body, solids) -> Body:
    joined = _combine(BRepAlgoAPI_Fuse(), body, solids)
    _must_be_sound(joined, DesignError(NOT_SOUND))
    largest = max(_volume(solid.shape) for solid in (body, *solids))
    if _volume(joined.shape) < largest * (1 - 1e-6):
        raise DesignError(NOT_SOUND)  # joining can't make it smaller
    return joined


def _volume(shape) -> float:
    found = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, found)
    return found.Mass()


def _cut(body, tools) -> Body:
    if not tools:
        raise DesignError(MISSES)
    cut = _combine(BRepAlgoAPI_Cut(), body, tools)
    left = _volume(cut.shape)
    if left < 1e-6:
        raise DesignError("This would remove the whole part.")
    if _volume(body.shape) - left < 1e-6:
        raise DesignError(MISSES)
    _must_be_sound(cut, DesignError(NOT_SOUND))
    return cut


def _depth_range(shape, place) -> tuple[float, float]:
    """The nearest and furthest the shape goes, measured straight into the face."""
    flat = Plane(origin=place.origin, x_dir=place.across, z_dir=place.into)
    low, high = bounds(shape.Moved(flat.location.inverse().wrapped))
    return low[2], high[2]


def _past_the_end(body, place) -> float:
    return _depth_range(body.shape, place)[1] + 1


# --- one function for each kind of step --------------------------------------


MISSES = "This misses the part completely. Check its position."


@dataclass(frozen=True)
class _Copy:
    """One place a step is used: the original, or a copy made by a repeat or mirror."""

    change: gp_Trsf
    names: tuple[str, ...] = ()  # the copies around it, such as "9.copy-1-0"

    def name(self, text) -> str:
        for name in reversed(self.names):
            text = f"{name}({text})"
        return text


def _pull(body, step, sketch, places):
    solids = [
        _prism(sketch, place, place.out, step.height, lambda n, c=copy: c.name(f"{step.id}.{n}"))
        for place, copy in places
    ]
    if body is None:
        body, *solids = solids
    return _join(body, solids) if solids else body


def _pocket(body, step, sketch, places):
    if body is None:
        raise DesignError(NO_PART)
    tools = []
    for place, copy in places:
        depth = step.depth
        if step.reach != "depth":
            depth = _past_the_end(body, place)
            if depth <= 1:
                continue
        if step.reach == "wall":
            depth = _first_wall(body, sketch, place)
            if depth is None:
                continue
        tools.append(
            _prism(sketch, place, place.into, depth, lambda n, c=copy: c.name(f"{step.id}.{n}"))
        )
    return _cut(body, tools)


def _first_wall(body, sketch, place) -> float | None:
    """How thick the wall is under this sketch. None if there isn't one.

    Looks straight in from the middle and from points around the outline. Where
    the outline touches the floor or a side wall it would see a very long way, so
    anything more than twice the middle doesn't count as this wall.
    """
    outline = flat_shape(sketch, place).edges()
    points = [edge @ (step / 4) for edge in outline for step in range(4)]
    middle = wall_at(body.shape, _middle_of(sketch, place), place.into)
    around = [wall_at(body.shape, (p.X, p.Y, p.Z), place.into) for p in points]
    around = [depth for depth in around if depth is not None]
    if middle is None:
        if not around:
            return None
        middle = min(around)
    return max([middle, *(depth for depth in around if depth <= 2 * middle)])


def _middle_of(sketch, place) -> tuple:
    if isinstance(sketch, (Outline, Sketch)):
        centre = flat_shape(sketch, place).center()
        return centre.X, centre.Y, centre.Z
    return place.point(sketch.x, sketch.y)


def wall_at(shape, point, into) -> float | None:
    """How far it is through solid material from here. None if there isn't any."""
    just_inside = gp_Pnt(*(p + 1e-3 * i for p, i in zip(point, into)))
    if BRepClass3d_SolidClassifier(shape, just_inside, 1e-5).State() != TopAbs_IN:
        return None
    look = IntCurvesFace_ShapeIntersector()
    look.Load(shape, 1e-6)
    look.Perform(gp_Lin(gp_Pnt(*point), gp_Dir(*into)), 1e-3, 1e6)
    hits = [look.WParameter(i) for i in range(1, look.NbPnt() + 1)]
    return min(hits, default=None)


def _drill(body, step, places):
    if body is None:
        raise DesignError("There's nothing to drill yet. Pull a sketch into a solid first.")
    drills = []
    for place, copy in places:
        depth = _past_the_end(body, place) if step.through else step.depth
        if depth <= 0:
            continue
        for number, (x, y) in enumerate(step.centres()):
            row, column = divmod(number, step.columns)
            # Each hole in the pattern needs its own name.
            end = f"-{column}-{row}"
            name = lambda n, c=copy, e=end: c.name(f"{step.id}.{n}{e}")  # noqa: E731
            one = Circle(id=step.id, diameter=step.hole_size(), x=x, y=y)
            drills.append(_prism(one, place, place.into, depth, name))
            if step.screw != "none" and step.style in ("countersunk", "nut"):
                # The head or nut has to fit in the wall this hole starts in.
                wall = wall_at(body.shape, place.point(x, y), place.into)
                room = depth if wall is None else min(depth, wall)
                make = _countersink if step.style == "countersunk" else _nut_pocket
                drills.append(make(step, place, (x, y), room, name))
    return _cut(body, drills)


def _kit_part(body, step, places):
    """Every hole and opening of a kit part, each as far as the step reaches."""
    if body is None:
        raise DesignError(NO_PART)
    tools = []
    for place, copy in places:
        middle = _turned(place, step)
        end = _past_the_end(body, place)
        for number, cut in enumerate(step.cuts()):
            sketch = _cut_sketch(step, cut)
            if step.reach == "depth":
                depth = step.depth
            elif step.reach == "all":
                depth = end
            else:
                depth = _first_wall(body, sketch, middle)
                if depth is None:
                    continue  # nothing behind this one
            if cut.depth:
                depth = min(depth, cut.depth)  # a pocket the part sits in
            if depth <= 0:
                continue
            name = lambda n, c=copy, k=number: c.name(f"{step.id}.cut{k}-{n}")  # noqa: E731
            tools.append(_prism(sketch, middle, middle.into, depth, name))
    return _cut(body, tools)


def _countersink(step, place, centre, depth, name) -> Body:
    """A 90° cone for a flat screw head, wide enough that the head sits just below."""
    top = hardware.HEAD[step.screw] + hardware.HEAD_ROOM + step.correction
    deep = (top - step.hole_size()) / 2  # 90°, so as deep as it is wide on each side
    if deep >= depth:
        raise DesignError(
            f"The part is too thin here for a countersunk {step.screw} head. "
            f"It needs more than {math.ceil(deep * 10) / 10:g} mm."
        )
    axis = gp_Ax2(gp_Pnt(*place.point(*centre)), gp_Dir(*place.into))
    cone = BRepPrimAPI_MakeCone(axis, top / 2, step.hole_size() / 2, deep).Shape()
    made = Body(cone)
    for face in sub_shapes(cone, TopAbs_FACE):
        made.add_names(face, [name("countersink")])
    return made


def _nut_pocket(step, place, centre, depth, name) -> Body:
    """A hex pocket where the hole starts, for a nut that mustn't turn."""
    flats, thick = hardware.NUT[step.screw]
    deep = thick + hardware.NUT_DEPTH_ROOM
    if deep >= depth:
        raise DesignError(
            f"The part is too thin here for an {step.screw} nut pocket. "
            f"It needs more than {math.ceil(deep * 10) / 10:g} mm."
        )
    nut = Polygon(id=step.id, sides=6, size=flats + hardware.NUT_ROOM + step.correction,
                  x=centre[0], y=centre[1])
    return _prism(nut, place, place.into, deep, lambda n: name(f"nut-{n}"))


# --- repeats and mirrors -------------------------------------------------------


def _changes(step, place) -> list[_Copy]:
    """Where a repeat or mirror puts its new copies, not counting the original."""
    made = []
    if isinstance(step, Mirror):
        ways = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[step.across]
        change = gp_Trsf()
        change.SetMirror(gp_Ax2(gp_Pnt(*(w * step.at for w in ways)), gp_Dir(*ways)))
        return [_Copy(change, (f"{step.id}.mirror",))]
    if step.way == "rows":
        for row in range(step.rows):
            for column in range(step.columns):
                if row or column:
                    across, up = column * step.spacing_x, row * step.spacing_y
                    change = gp_Trsf()
                    change.SetTranslation(
                        gp_Vec(*(a * across + u * up for a, u in zip(place.across, place.up)))
                    )
                    made.append(_Copy(change, (f"{step.id}.copy-{column}-{row}",)))
        return made
    # All the way round, the last copy would land on the first one.
    full = abs(step.angle) >= 360
    each = step.angle / (step.count if full else step.count - 1)
    axis = gp_Dir(gp_Vec(*place.across).Crossed(gp_Vec(*place.up)))
    for number in range(1, step.count):
        change = gp_Trsf()
        change.SetRotation(
            gp_Ax1(gp_Pnt(*place.point(step.x, step.y)), axis), math.radians(each * number)
        )
        made.append(_Copy(change, (f"{step.id}.copy-{number}",)))
    return made


def _all_copies(step, earlier, places) -> tuple:
    """The pull, pocket or holes at the bottom of it, and everywhere it has been used."""
    if not isinstance(step, (Repeat, Mirror)):
        return step, [_Copy(gp_Trsf())]
    base, before = _all_copies(_find(earlier, step.target), earlier, places)
    return base, [*before, *_new_copies(step, base, before, places)]


def _new_copies(step, base, before, places) -> list:
    place = places[getattr(base, "sketch", base.id)]
    return [
        _Copy(new.change.Multiplied(old.change), (*new.names, *old.names))
        for new in _changes(step, place)
        for old in before
    ]


def _find(steps, step_id):
    return next(s for s in steps if s.id == step_id)


def _copy_step(body, step, earlier, places):
    if body is None:
        raise DesignError("There's nothing to copy yet. Pull a sketch into a solid first.")
    if isinstance(step, Mirror) and step.what == "part":
        return _mirror_part(body, step)
    target = _find(earlier, step.target)
    if isinstance(target, Mirror) and target.what == "part":
        raise DesignError("This can't copy a mirror of the whole part. Pick another step.")
    base, before = _all_copies(target, earlier, places)
    copies = _new_copies(step, base, before, places)
    if len(copies) * _drawn_count(base) > 1000:
        raise DesignError("That's more than 1000 copies. Use fewer.")
    return _use(body, base, earlier, places, copies)


def _drawn_count(step) -> int:
    if isinstance(step, KitPart):
        return len(step.cuts())
    return step.columns * step.rows if isinstance(step, Holes) else 1


def _mirror_part(body, step):
    change = _changes(step, GROUND)[0]
    maker = BRepBuilderAPI_Transform(body.shape, change.change, True)
    other = Body(
        maker.Shape(),
        [
            (maker.ModifiedShape(face), [change.name(name) for name in names])
            for face, names in body.named_faces()
        ],
    )
    return _join(body, [other])


def _use(body, step, earlier, places, copies):
    """Do a pull, pocket or holes step at each of these places."""
    if isinstance(step, (Holes, KitPart)):
        where = [(places[step.id].moved(c.change), c) for c in copies]
        return (_drill if isinstance(step, Holes) else _kit_part)(body, step, where)
    sketch = _find(earlier, step.sketch)
    if sketch.guide:
        if isinstance(sketch, Sketch):
            raise DesignError("Its sketch only has guide lines. Draw a shape that joins up.")
        raise DesignError("Its drawing is only a guide. Untick \"Guide only\" on it first.")
    where = [(places[sketch.id].moved(c.change), c) for c in copies]
    return (_pull if isinstance(step, Pull) else _pocket)(body, step, sketch, where)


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
    for edge, one, other in body.edges:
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
        elif isinstance(step, DRAWINGS):
            places = {**places, step.id: GROUND}
        elif isinstance(step, (Holes, KitPart)) and body is not None:
            places = {**places, step.id: _top_of(body.shape)}
        if body is not None:
            for ref in step.refs():
                if hasattr(ref, "names"):
                    body.find_faces(ref)
                else:
                    body.find_edges(ref)
    except DesignError as error:
        raise DesignError(f"{error} {PICK_AGAIN}") from None

    if isinstance(step, Outline) or isinstance(step, Sketch) and not step.guide:
        flat_shape(step, places[step.id])  # says so now if it crosses itself
    if isinstance(step, Holes) and body is None:
        _drill(None, step, [])
    if isinstance(step, KitPart) and body is None:
        raise DesignError(NO_PART)
    if isinstance(step, (Pull, Pocket, Holes, KitPart)):
        body = _use(body, step, earlier, places, [_Copy(gp_Trsf())])
    elif isinstance(step, (Repeat, Mirror)):
        body = _copy_step(body, step, earlier, places)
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
        steps = usable(steps)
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


def _closed_triangles(part) -> tuple[list, list]:
    """The whole surface as triangles with no gaps between them.

    The exact shape can be fine and OpenCascade still leaves a gap. Making the
    triangles another way usually closes it, so try a few.
    """
    size = max(measure(part).size)
    for rough, fine, turn in (
        (None, 0.01, 0.2),
        (size / 1000, 0.01, 0.1),
        (0.1, 0.01, 0.2),
        (None, 0.005, 0.1),
        (None, 0.03, 0.3),
    ):
        fresh = part if rough is None and fine == 0.01 else _copy_of(part)
        if rough:
            fresh.mesh(rough, math.radians(15))
        points, triangles = fresh.tessellate(fine, turn)
        points = [(p.X, p.Y, p.Z) for p in points]
        if not has_gaps(points, triangles):
            return points, triangles
    raise OSError(
        "The triangles for printing would have gaps in them. "
        "Change the size or position of the newest step slightly, then try again."
    )


def _copy_of(part) -> Part:
    """The exact shape again, without any triangles."""
    return Part(BRepBuilderAPI_Copy(part.wrapped, True, False).Shape())


def export_stl(part, path) -> int:
    """Write a binary STL and return how many triangles it has.

    0.01 mm is far finer than a 3D printer can print.
    """
    points, triangles = _closed_triangles(part)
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
