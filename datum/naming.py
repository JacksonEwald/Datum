"""Remembers which face is which, so a later step still finds it after a change.

Every face gets a name from the step that made it and its job in that step:
"2.end" is the far end of what step 2 pulled, and "6.in(2.end)" is the inside of
that face after step 6 hollowed the part. The sizes aren't in the name, so it
stays the same when they change. Cutting can split a face into pieces that share
a name, and joining can merge two faces into one that has both names.

Nothing here guesses. If a name is gone, or could mean two different places, the
step stops and asks.
"""

import math
from functools import cached_property

from build123d import Face, GeomType
from build123d.topology import downcast
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
from OCP.collections import (
    DataMap_TopoDS_Shape_int_TopTools_ShapeMapHasher as ShapeNumbers,
)
from OCP.collections import (
    IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as Ancestors,
)
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCP.TopExp import TopExp

from datum.geometry import face_info
from datum.model import DesignError, EdgeRef, FaceRef


def sub_shapes(shape, kind) -> list:
    found = ShapeMap()
    TopExp.MapShapes_s(shape, kind, found)
    return [found.FindKey(i) for i in range(1, found.Extent() + 1)]


def corners(shape) -> list:
    """Points where edges really meet.

    OpenCascade also puts a point where each full circle starts, which nobody can see.
    """
    meeting, found = Ancestors(), []
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_VERTEX, TopAbs_EDGE, meeting)
    around = Ancestors()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, around)
    for i in range(1, meeting.Extent() + 1):
        real = []
        for edge in meeting.FindFromIndex(i):
            faces = list(around.FindFromKey(edge)) if around.Contains(edge) else []
            seam = all(face.IsSame(faces[0]) for face in faces)
            ring = len(sub_shapes(edge, TopAbs_VERTEX)) < 2
            if not seam and not ring and not any(edge.IsSame(other) for other in real):
                real.append(edge)
        if len(real) > 1:
            found.append(meeting.FindKey(i))
    return found


class Body:
    """An OpenCascade shape and the names of its faces."""

    def __init__(self, shape, named=()):
        self.shape = shape
        self.faces = sub_shapes(shape, TopAbs_FACE)
        self._numbers = ShapeNumbers()
        for number, face in enumerate(self.faces):
            self._numbers.Bind(face, number)
        self.names = [frozenset()] * len(self.faces)
        for face, names in named:
            self.add_names(face, names)

    def add_names(self, face, names) -> None:
        """Faces that aren't part of this shape are ignored."""
        if self._numbers.IsBound(face):
            self.names[self._numbers.Find(face)] |= frozenset(names)

    def names_of(self, face) -> frozenset:
        return self.names[self._numbers.Find(face)] if self._numbers.IsBound(face) else frozenset()

    def named_faces(self):
        return zip(self.faces, self.names)

    def name_the_rest(self, name) -> "Body":
        self.names = [names or frozenset([name]) for names in self.names]
        return self

    def copy(self) -> "Body":
        """A separate copy, so the screen and a rebuild never share a shape."""
        copier = BRepBuilderAPI_Copy(self.shape, True, False)
        return Body(
            copier.Shape(),
            [(copier.ModifiedShape(face), names) for face, names in self.named_faces()],
        )

    # --- edges ------------------------------------------------------------

    @cached_property
    def edges(self) -> list:
        """Every edge where two different faces meet: (edge, face, other face)."""
        found, around = [], Ancestors()
        TopExp.MapShapesAndAncestors_s(self.shape, TopAbs_EDGE, TopAbs_FACE, around)
        for i in range(1, around.Extent() + 1):
            edge = around.FindKey(i)
            faces = []
            for face in around.FindFromIndex(i):
                if not any(face.IsSame(other) for other in faces):
                    faces.append(face)
            if len(faces) == 2 and not BRep_Tool.Degenerated_s(downcast(edge)):
                found.append((edge, faces[0], faces[1]))
        return found

    # --- remembering what was picked --------------------------------------

    def face_ref(self, face) -> FaceRef:
        names = self.names_of(face)
        if not names or any(_is_vague(name) for name in names):
            raise DesignError("Datum can't keep track of that small corner. Pick another face.")
        return FaceRef(tuple(sorted(names)), face_info(face).name.split(",")[0])

    def edge_refs(self, picked) -> tuple[EdgeRef, ...]:
        """Picked edges, plus every edge around a picked face. No repeats."""
        refs = []
        for edge, one, other in self.edges:
            if any(shape.IsSame(thing) for shape in picked for thing in (edge, one, other)):
                a, b = sorted(tuple(sorted(self.names_of(face))) for face in (one, other))
                if any(_is_vague(name) for name in (*a, *b)):
                    raise DesignError(
                        "Datum can't keep track of an edge beside that small corner. "
                        "Round or chamfer these edges together in one step."
                    )
                if a == b:
                    raise DesignError("Datum can't tell those two faces apart. Pick another edge.")
                if EdgeRef(a, b) not in refs:
                    refs.append(EdgeRef(a, b))
        if not refs:
            raise DesignError("That edge is only where a round face closes. Pick another edge.")
        return tuple(refs)

    # --- finding it again -------------------------------------------------

    def find_faces(self, ref: FaceRef, one_place=False) -> list:
        """Every piece of the face. Drawing needs them all in `one_place`."""
        found = [(face, names) for face, names in self.named_faces() if names & set(ref.names)]
        if not found:
            raise DesignError("The face it used isn't there any more.")
        alike = len({names for _, names in found}) == 1
        found = [face for face, _ in found]
        if not (alike and not one_place) and not _one_surface(found):
            raise DesignError("The face it used has split into different places.")
        return found

    def find_edges(self, ref: EdgeRef) -> list:
        """Every edge between the two faces. An opening can leave more than one."""
        a, b = set(ref.a), set(ref.b)
        found, sides = [], ([], [])
        for edge, one, other in self.edges:
            for first, second in ((one, other), (other, one)):
                if self.names_of(first) & a and self.names_of(second) & b:
                    found.append(edge)
                    sides[0].append(first)
                    sides[1].append(second)
                    break
        if not found:
            raise DesignError("An edge it used isn't there any more.")
        for side in sides:
            if len({self.names_of(face) for face in side}) > 1 and not _one_surface(side):
                raise DesignError("An edge it used has split into different places.")
        return found


def _is_vague(name) -> bool:
    return ".corner" in name


def _one_surface(faces) -> bool:
    """Are these all pieces of one flat or round surface?"""
    if all(face.IsSame(faces[0]) for face in faces):
        return True
    keys = [_surface(face) for face in faces]
    return all(
        key is not None and key[0] == keys[0][0] and math.dist(key[1], keys[0][1]) < 1e-4
        for key in keys
    )


def _surface(shape):
    """What kind of surface it is, and numbers that say exactly where. None if it's complicated."""
    surface = BRepAdaptor_Surface(downcast(shape))
    kind = Face(shape).geom_type
    if kind == GeomType.PLANE:
        axis, radius = surface.Plane().Axis(), 0.0
    elif kind == GeomType.CYLINDER:
        axis, radius = surface.Cylinder().Axis(), surface.Cylinder().Radius()
    else:
        return None
    d, p = axis.Direction(), axis.Location()
    direction, point = (d.X(), d.Y(), d.Z()), (p.X(), p.Y(), p.Z())
    # The same line or plane can be described pointing either way.
    lead = next(v for v in direction if abs(v) > 1e-7)
    direction = tuple(math.copysign(1, lead) * v for v in direction)
    along = sum(a * b for a, b in zip(direction, point))
    if kind == GeomType.PLANE:
        place = (along,)
    else:
        place = tuple(p - along * d for p, d in zip(point, direction))
    return kind, (*direction, *place, radius)


def follow(operation, bodies, result) -> Body:
    """Carry the names through a cut, join, round or hollow."""
    after = Body(result)
    for body in bodies:
        for face, names in body.named_faces():
            changed = list(operation.Modified(face))
            for piece in changed or ([] if operation.IsDeleted(face) else [face]):
                after.add_names(piece, names)
    return after
