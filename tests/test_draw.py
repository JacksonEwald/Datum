"""Drawing with the mouse: snapping, dragging, and clicking out an outline."""

import math

import pytest
from test_tools import FRONT, TOP, block, build, face, flat_faces

from datum.build import GROUND, flat_shape
from datum.draw import OutlineDrawing, arc_height, dragged, find_spots, grid_step, snap
from datum.geometry import face_placement
from datum.model import (
    Circle, Document, GuideLine, Holes, Outline, Polygon, Rectangle, Slot,
)


def spots_of(doc, place=GROUND, shape=None):
    result = build(doc)
    return {
        (round(s.x, 2), round(s.y, 2)): s.name
        for s in find_spots(place, doc.steps, result.places, shape)
    }


def test_guides_give_ends_centres_and_crossings():
    doc = Document()
    doc.add(GuideLine, x=-30, y=-30, x2=30, y2=30)
    doc.add(GuideLine, x=-30, y=10, x2=30, y2=10)
    doc.add(Circle, diameter=20, x=50, guide=True)
    found = spots_of(doc)
    assert found[(-30, -30)] == "end" and found[(50, 0)] == "centre"
    assert found[(10, 10)] == "crossing" and found[(0, 10)] == "middle"


def test_the_part_gives_spots_only_on_the_face_being_drawn_on():
    doc = block()
    doc.add(Holes, diameter=6, x=12, y=5)
    doc.add(Circle, diameter=4, x=25)  # on the ground, so not on this face
    result = build(doc)
    place = face_placement(flat_faces(result, TOP)[0])
    found = spots_of(doc, place, result.part.wrapped)
    assert found[(12, 5)] == "centre" and found[(30, 20)] == "end" and (25, 0) not in found
    front = face_placement(flat_faces(result, FRONT)[0])
    assert spots_of(doc, front, result.part.wrapped)[(30, 20)] == "end"  # X 30, Z 20


def test_snapping_prefers_a_spot_then_lining_up_then_the_grid():
    doc = Document()
    doc.add(Circle, diameter=10, x=12.34, y=7.7)
    spots = find_spots(GROUND, doc.steps, build(doc).places)
    pixel = 0.1
    assert snap(12.9, 8.2, spots, pixel).point == (12.34, 7.7)
    level = snap(40.2, 7.9, spots, pixel)
    assert level.point == (40, 7.7) and level.name == "lined up"
    assert snap(40.2, 20.3, spots, pixel).point == (40, 20.5)


@pytest.mark.parametrize("pixel, step", [(0.01, 0.1), (0.05, 0.5), (0.15, 1), (0.3, 5), (0.5, 5), (50, 100)])
def test_the_grid_gets_finer_when_zoomed_in(pixel, step):
    assert grid_step(pixel) == step


def test_dragging_makes_ordinary_sizes():
    assert dragged(Rectangle, (10, 20), (-30, -5)) == {
        "width": 40, "depth": 25, "x": -10, "y": 7.5,
    }
    assert dragged(Circle, (1, 2), (4, 6)) == {"diameter": 10, "x": 1, "y": 2}
    slot = dragged(Slot, (0, 0), (0, 20))
    assert (slot["length"], slot["turn"], slot["y"]) == (25, 90, 10)
    assert dragged(Rectangle, (0, 0), (10, 0)) is None and dragged(Circle, (3, 3), (3, 3)) is None


@pytest.mark.parametrize("sides", [3, 5, 6])
@pytest.mark.parametrize("to", [(8, 0), (3, -7), (-5, 5), (0, 9)])
def test_a_dragged_polygon_has_a_side_at_the_mouse(sides, to):
    sizes = dragged(Polygon, (0, 0), to)
    edges = flat_shape(Polygon(id=1, sides=sides, **sizes)).edges()
    assert min(math.dist(((e @ 0.5).X, (e @ 0.5).Y), to) for e in edges) < 0.01


def test_an_arc_goes_through_the_clicked_point():
    for through in ((10, -4), (3, -9), (17, 6), (10, 25), (-4, 8)):
        height = arc_height((0, 0), (20, 0), through)
        radius = (100 + height**2) / (2 * abs(height))
        centre = (10, -(height - math.copysign(radius, height)))
        assert math.dist(centre, through) == pytest.approx(radius)


def drawn(*clicks):
    """Click out an outline. "arc" makes the next side an arc."""
    drawing = OutlineDrawing()
    for click in clicks:
        if click == "arc":
            drawing.curved = True
        elif click == "line":
            drawing.curved = False
        elif click == "back":
            assert drawing.back()
        elif drawing.click(click, reach=0.5):
            return Outline(id=1, **drawing.settings())
    return drawing


@pytest.mark.parametrize("flip", [False, True])
def test_clicking_out_a_shape_with_an_arc(flip):
    clicks = [(0, 0), (30, 0), "arc", (30, 20), (40, 10), "line", (0, 20), (0.2, 0.1)]
    if flip:
        clicks = [(0, 0), (0, 20), (30, 20), "arc", (30, 0), (40, 10), "line", (0.2, 0.1)]
    shape = drawn(*clicks)
    shape.check()
    assert flat_shape(shape).area == pytest.approx(600 + math.pi * 50)


def test_a_last_side_can_be_an_arc():
    shape = drawn((0, 0), (20, 0), (20, 20), (0, 20), "arc", (0, 0), (4, 10))
    assert flat_shape(shape).area < 400 - 4 * 20 / 2


def test_an_arc_bent_flat_is_a_straight_side():
    shape = drawn((0, 0), (20, 0), "arc", (0, 20), (10, 10), "line", (0, 0))
    assert shape.corners[1].arc == 0 and flat_shape(shape).area == pytest.approx(200)
    drawing = drawn((0, 0), "arc", (20, 0), (10, 0), (0, 0), (10, 0))
    assert isinstance(drawing, OutlineDrawing) and len(drawing.points) == 2


def test_taking_back_clicks():
    shape = drawn((0, 0), (99, 99), "back", (20, 0), "arc", (20, 20), "back", "line", (20, 20), (0, 0))
    shape.check()
    assert flat_shape(shape).area == pytest.approx(200)


def test_an_unfinished_outline_cant_close():
    drawing = drawn((0, 0), (10, 0), (10, 0), (0, 0))
    assert isinstance(drawing, OutlineDrawing) and not drawing.close()
    assert drawing.points == [(0, 0), (10, 0)]
    drawing.click((10, 10), 0.5)
    assert drawing.close() and len(drawing.corners()) == 3


def test_drawing_on_a_face_lands_there():
    doc = block()
    ref = face(doc, FRONT)
    sizes = dragged(Rectangle, (-10, 4), (10, 16))
    doc.add(Rectangle, on=ref, **sizes)
    place = build(doc).places[3]
    box = flat_shape(doc.steps[-1], place).bounding_box()
    assert (round(box.min.Z, 3), round(box.max.Z, 3), round(box.min.Y, 3)) == (4, 16, -20)
