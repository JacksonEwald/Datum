"""Outlines, polygons, guides, repeats and mirrors (1C)."""

import math

import pytest
from build123d import GeomType
from test_tools import (
    BACK, BOTTOM, FRONT, LEFT, RIGHT, TOP, block, build, edges, face, reopened, upright, volume,
)

from datum.build import measure
from datum.model import (
    Circle, Corner, DesignError, Document, GuideLine, Hollow, Holes, Mirror, Outline, Pocket,
    Polygon, Pull, Rectangle, Repeat, Round, Slot,
)


def corners(*spots):
    return tuple(Corner(i, *spot) for i, spot in enumerate(spots))


L_SHAPE = corners((0, 0), (40, 0), (40, 10), (10, 10), (10, 30), (0, 30))


def pulled(sketch_type, height=5, **settings):
    doc = Document()
    doc.add(Pull, sketch=doc.add(sketch_type, **settings).id, height=height)
    return doc


# --- outlines and polygons ----------------------------------------------------


@pytest.mark.parametrize("shape", [L_SHAPE, tuple(reversed(L_SHAPE))])
def test_an_outline_becomes_a_solid_whichever_way_it_was_drawn(shape):
    doc = pulled(Outline, corners=shape)
    assert volume(doc) == pytest.approx((40 * 10 + 10 * 20) * 5)


@pytest.mark.parametrize("flip", [False, True])
def test_a_side_can_bulge_out_or_in(flip):
    square = [(0, 0), (20, 0), (20, 20), (0, 20)]
    if flip:  # drawn the other way round: this arc is still on the right
        square = [(0, 20), (20, 20), (20, 0), (0, 0)]
    for arc, sign in ((10, 1), (-10, -1)):
        shape = corners(*((*spot, arc if i == 1 else 0) for i, spot in enumerate(square)))
        doc = pulled(Outline, corners=shape)
        assert volume(doc) == pytest.approx((400 + sign * math.pi * 50) * 5)


def test_two_corners_and_two_arcs_make_a_circle():
    doc = pulled(Outline, corners=corners((-10, 0, 10), (10, 0, 10)))
    assert volume(doc) == pytest.approx(math.pi * 100 * 5)


@pytest.mark.parametrize("shape", [
    corners((0, 0), (20, 20), (20, 0), (0, 20)),
    corners((0, 0), (20, 0), (10, 0), (10, 10)),
    corners((0, 0), (20, 0), (20, 20), (10, 0), (0, 20)),
    corners((5, 0), (20, 0, -18), (20, 20), (5, 20)),
])
def test_an_outline_that_crosses_itself_says_so(shape):
    doc = pulled(Outline, corners=shape)
    result = build(doc, good=False)
    assert result.failed_id == 1 and "crosses itself" in result.problem


@pytest.mark.parametrize("shape", [
    corners((0, 0), (20, 0)),
    corners((0, 0), (20, 0), (20, 0)),
    (Corner(1, 0, 0), Corner(1, 10, 0), Corner(2, 10, 10)),
])
def test_impossible_outlines_are_refused(shape):
    with pytest.raises(DesignError):
        Document().add(Outline, corners=shape)


def test_moving_a_corner_keeps_what_was_built_on_its_sides(tmp_path):
    doc = pulled(Outline, height=20, corners=L_SHAPE)
    side = face(doc, RIGHT)  # the outside end of the L
    assert side.names == ("2.side-1",)
    doc.add(Holes, diameter=3, through=False, depth=4, y=10, x=5, on=side)
    doc = reopened(doc, tmp_path)
    moved = list(L_SHAPE)
    moved[1], moved[2] = Corner(1, 60, 0), Corner(2, 60, 10)
    doc.change(1, corners=tuple(moved))
    part = build(doc).part
    assert part.volume == pytest.approx((600 + 200) * 20 - math.pi * 2.25 * 4)
    hole = part.faces().filter_by(GeomType.CYLINDER)[0].bounding_box()
    assert round(hole.max.X, 3) == 60


@pytest.mark.parametrize("sides", [3, 5, 6, 8])
def test_polygons_are_measured_flat_to_flat(sides):
    doc = pulled(Polygon, sides=sides, size=10)
    assert volume(doc) == pytest.approx(sides * 25 * math.tan(math.pi / sides) * 5)
    low = build(doc).part.bounding_box().min.Y
    assert low == pytest.approx(-5)  # one side lies flat along the bottom


def test_an_uneven_shape_isnt_flipped_on_any_face():
    for direction in (TOP, BOTTOM, FRONT, BACK, LEFT, RIGHT):
        doc = block(40, 40, 40)
        low = 0 if direction in (TOP, BOTTOM) else 20
        shape = corners((0, low), (15, low), (0, low + 10))
        doc.add(Pull, sketch=doc.add(Outline, corners=shape, on=face(doc, direction)).id, height=2)
        result = build(doc)
        boss = next(f for f, n in zip(result.part.faces(), [1] * 99)
                    if abs(f.area - 75) < 1e-6)
        spots = {tuple(round(v, 3) for v in p) for p in boss.vertices()}
        skip = next(i for i, v in enumerate(direction) if v)
        flat = {tuple(v for i, v in enumerate(p) if i != skip) for p in spots}
        assert flat == {(0, low), (15, low), (0, low + 10)}, direction


# --- guides ---------------------------------------------------------------------


def test_guides_never_become_part_of_the_solid():
    doc = block()
    doc.add(GuideLine)
    ring = doc.add(Circle, diameter=20, guide=True)
    assert doc.waiting_sketches() == [] and volume(doc) == pytest.approx(48000)
    doc.change(ring.id, guide=False)
    pull = doc.add(Pull, sketch=ring.id, height=30)
    doc.change(ring.id, guide=True)
    result = build(doc, good=False)
    assert result.failed_id == pull.id and "guide" in result.problem


# --- repeats ----------------------------------------------------------------------


def test_a_post_repeated_in_rows_follows_every_change(tmp_path):
    doc = block(80, 60, 5)
    post = doc.add(Circle, diameter=6, x=-20, y=-15, on=face(doc, TOP))
    pull = doc.add(Pull, sketch=post.id, height=8)
    step = doc.add(Repeat, target=pull.id, columns=3, rows=2, spacing_x=20, spacing_y=30)
    assert volume(doc) == pytest.approx(24000 + 6 * math.pi * 9 * 8)
    doc = reopened(doc, tmp_path)
    doc.change(post.id, diameter=8)
    doc.change(pull.id, height=10)
    doc.change(2, height=9)
    doc.change(step.id, columns=2, spacing_x=40)
    assert volume(doc) == pytest.approx(80 * 60 * 9 + 4 * math.pi * 16 * 10)
    tops = [f for f in build(doc).part.faces() if f.center().Z > 18.9]
    middles = {(round(f.center().X), round(f.center().Y)) for f in tops}
    assert middles == {(-20, -15), (20, -15), (-20, 15), (20, 15)}


def test_repeats_around_a_circle():
    doc = pulled(Circle, diameter=60)
    hole = doc.add(Holes, diameter=4, x=20)
    step = doc.add(Repeat, target=hole.id, way="circle", count=6)
    full = math.pi * 900 * 5
    one = math.pi * 4 * 5
    assert volume(doc) == pytest.approx(full - 6 * one)
    doc.change(step.id, count=3, angle=90)  # part of the way: both ends are used
    centres = {
        tuple(round(v, 2) for v in f.bounding_box().center())[:2]
        for f in build(doc).part.faces().filter_by(GeomType.CYLINDER) if f.area < 100
    }
    assert centres == {(20, 0), (14.14, 14.14), (0, 20)}


def test_repeated_openings_measure_the_wall_at_each_place():
    doc = block(80, 40, 20)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    vent = doc.add(Rectangle, width=3, depth=8, x=-30, y=10, on=face(doc, FRONT))
    cut = doc.add(Pocket, sketch=vent.id, reach="wall")
    before = volume(doc)
    doc.add(Repeat, target=cut.id, columns=8, spacing_x=8)
    assert volume(doc) == pytest.approx(before - 7 * 3 * 8 * 2)


def test_something_can_be_built_on_a_copy():
    doc = block(80, 60, 5)
    post = doc.add(Circle, diameter=10, x=-20, on=face(doc, TOP))
    pull = doc.add(Pull, sketch=post.id, height=8)
    step = doc.add(Repeat, target=pull.id, columns=2, spacing_x=40)
    result = build(doc)
    copy = next(f for f in result.part.faces() if f.center().Z > 12.9 and f.center().X > 0)
    ref = result.body.face_ref(copy.wrapped)
    assert ref.names == (f"{step.id}.copy-1-0({pull.id}.end)",)
    doc.add(Holes, diameter=3, through=False, depth=6, x=20, on=ref)
    doc.change(step.id, columns=4, spacing_x=20)  # this copy is now in the middle
    result = build(doc)  # the hole is at x 20, and copy 1 is at x 0, but its top is level
    assert result.part.volume == pytest.approx(
        24000 + 4 * math.pi * 25 * 8 - math.pi * 2.25 * 6
    )


# --- mirrors -------------------------------------------------------------------------


@pytest.mark.parametrize("across, size", [
    ("x", (80, 30, 20)), ("y", (40, 60, 20)), ("z", (40, 30, 40)),
])
def test_mirroring_the_whole_part(across, size):
    doc = pulled(Outline, height=20, corners=L_SHAPE)
    doc.add(Mirror, target=2, across=across)
    part = build(doc).part
    assert measure(part).size == size and part.volume == pytest.approx(24000)
    assert measure(part).pieces == 1


def test_mirroring_one_step_and_a_repeat_of_it():
    doc = block(100, 60, 5)
    hole = doc.add(Slot, length=10, width=4, turn=30, x=-40, y=15, on=face(doc, TOP))
    cut = doc.add(Pocket, sketch=hole.id, reach="all")
    one = (6 * 4 + math.pi * 4) * 5
    row = doc.add(Repeat, target=cut.id, columns=3, spacing_x=12)
    mirror = doc.add(Mirror, target=row.id, what="step", across="x")
    assert volume(doc) == pytest.approx(30000 - 6 * one)
    doc.add(Mirror, target=mirror.id, what="step", across="y")
    assert volume(doc) == pytest.approx(30000 - 12 * one)


def test_a_mirror_moves_with_the_part_and_can_be_rounded():
    doc = block(60, 40, 20)
    rib = doc.add(Rectangle, width=4, depth=20, x=-20, on=face(doc, TOP))
    pull = doc.add(Pull, sketch=rib.id, height=10)
    doc.add(Mirror, target=pull.id, what="step", across="x")
    far = edges(doc, lambda e: upright(e) and e.center().Z > 21 and e.center().X > 0)
    assert len(far) == 4
    doc.add(Round, edges=far, radius=1)
    doc.change(rib.id, x=-15)
    lost = 4 * (1 - math.pi / 4) * 10
    assert volume(doc) == pytest.approx(48000 + 2 * 4 * 20 * 10 - lost)


def test_copies_go_when_their_step_goes():
    doc = block()
    hole = doc.add(Holes, x=-20)
    row = doc.add(Repeat, target=hole.id, columns=3)
    doc.add(Mirror, target=row.id, what="step", across="y")
    before = doc.steps
    assert [s.kind for s in doc.delete(hole.id)] == ["holes", "repeat", "mirror"]
    doc.undo()
    assert doc.steps == before


def test_copies_that_all_miss_say_so():
    doc = block()
    hole = doc.add(Holes)
    doc.add(Repeat, target=hole.id, columns=2, spacing_x=500)
    assert "misses" in build(doc, good=False).problem


@pytest.mark.parametrize("settings", [
    {"columns": 1, "rows": 1}, {"columns": 100, "rows": 100}, {"spacing_x": 0},
    {"way": "circle", "angle": 0}, {"way": "spiral"},
])
def test_impossible_repeats_are_refused(settings):
    doc = block()
    with pytest.raises(DesignError):
        doc.add(Repeat, target=2, **settings)


def test_moving_to_another_face_puts_the_middle_there():
    shape = Outline(id=1, corners=L_SHAPE)
    assert shape.centred_on(5, 5) == {"x": -15, "y": -10}
    line = GuideLine(id=1, x=0, y=0, x2=10, y2=20).centred_on(0, 0)
    assert line == {"x": -5, "y": -10, "x2": 5, "y2": 10}
