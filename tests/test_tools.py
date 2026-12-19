"""The 1B tools, and whether later steps survive a change to an earlier one."""

import math

import pytest
from build123d import GeomType, import_step

from datum.build import Builder, export_step, measure, separate
from datum.model import (
    Chamfer,
    Circle,
    DesignError,
    Document,
    Hollow,
    Holes,
    Pocket,
    Pull,
    Rectangle,
    Round,
    Slot,
)

TOP, BOTTOM = (0, 0, 1), (0, 0, -1)
FRONT, BACK, RIGHT, LEFT = (0, -1, 0), (0, 1, 0), (1, 0, 0), (-1, 0, 0)


def build(doc, good=True):
    result = Builder().build(doc.steps)
    assert (result.failed_id is None) == good, result.problem
    return result


def volume(doc):
    return build(doc).part.volume


def flat_faces(result, direction):
    """Flat faces pointing this way, the furthest out first."""
    found = []
    for face in result.part.faces().filter_by(GeomType.PLANE):
        normal, middle = face.normal_at(), face.center()
        if sum(a * b for a, b in zip((normal.X, normal.Y, normal.Z), direction)) > 0.999:
            reach = sum(a * b for a, b in zip((middle.X, middle.Y, middle.Z), direction))
            found.append((reach, face.wrapped))
    return [face for _, face in sorted(found, key=lambda pair: -pair[0])]


def face(doc, direction, number=0):
    result = build(doc)
    return result.body.face_ref(flat_faces(result, direction)[number])


def edges(doc, test):
    result = build(doc)
    return result.body.edge_refs([e.wrapped for e in result.part.edges() if test(e)])


def upright(edge):
    return abs(edge.tangent_at(0.5).Z) > 0.999


def block(width=60, depth=40, height=20):
    doc = Document()
    doc.add(Pull, sketch=doc.add(Rectangle, width=width, depth=depth).id, height=height)
    return doc


def reopened(doc, tmp_path):
    path = tmp_path / "part.datum.json"
    doc.save(path)
    again = Document.open(path)
    assert again.steps == doc.steps
    return again


# --- drawing on faces ------------------------------------------------------


@pytest.mark.parametrize("direction, size", [
    (TOP, (60, 40, 25)),
    (BOTTOM, (60, 40, 25)),
    (FRONT, (60, 45, 20)),
    (BACK, (60, 45, 20)),
    (RIGHT, (65, 40, 20)),
    (LEFT, (65, 40, 20)),
])
def test_a_boss_on_any_side_grows_outwards_and_stays_on_after_a_change(direction, size):
    doc = block()
    on = face(doc, direction)
    y = 10 if direction not in (TOP, BOTTOM) else 0
    doc.add(Pull, sketch=doc.add(Circle, diameter=8, y=y, on=on).id, height=5)
    assert measure(build(doc).part).size == size
    doc.change(1, width=90, depth=70)
    doc.change(2, height=30)
    changed = measure(build(doc).part)
    assert changed.size == tuple(
        new + 5 * abs(d) for new, d in zip((90, 70, 30), direction)
    )
    assert changed.volume == pytest.approx(90 * 70 * 30 + math.pi * 16 * 5)


def test_positions_on_a_side_are_measured_from_the_ground():
    doc = block()
    sketch = doc.add(Circle, diameter=4, x=10, y=15, on=face(doc, BACK))
    doc.add(Pocket, sketch=sketch.id, depth=3)
    hole = build(doc).part.faces().filter_by(GeomType.CYLINDER)[0].bounding_box().center()
    assert (round(hole.X, 3), round(hole.Z, 3)) == (10, 15)


def test_drawing_on_a_sloped_face():
    doc = block()
    doc.add(Chamfer, size=10, edges=edges(doc, lambda e: e.center().X > 29 and e.center().Z > 19))
    result = build(doc)
    slope = next(
        f for f in result.part.faces() if 0.1 < f.normal_at().Z < 0.9
    )
    place = slope.center()
    ref = result.body.face_ref(slope.wrapped)
    from datum.geometry import face_placement

    x, y = face_placement(slope.wrapped).position((place.X, place.Y, place.Z))
    before = result.part.volume
    doc.add(Pull, sketch=doc.add(Circle, diameter=4, x=x, y=y, on=ref).id, height=3)
    assert volume(doc) == pytest.approx(before + math.pi * 4 * 3)


@pytest.mark.parametrize("shape, sides", [
    ((Rectangle, {"width": 12, "depth": 6}), 4),
    ((Slot, {"length": 12, "width": 6, "turn": 35}), 4),
    ((Circle, {"diameter": 8}), 1),
])
def test_every_picked_face_and_edge_is_found_again(shape, sides):
    kind, sizes = shape
    doc = block()
    doc.add(Pull, sketch=doc.add(kind, on=face(doc, FRONT), y=10, **sizes).id, height=3)
    body = build(doc).body
    made = [names for names in body.names if any(".side" in n and n.startswith("4.") for n in names)]
    assert len(made) == sides and all(len(names) == 1 for names in made)
    for shape in body.faces:
        assert any(shape.IsSame(found) for found in body.find_faces(body.face_ref(shape)))
    for edge, _, _ in body.edges:
        (ref,) = body.edge_refs([edge])
        assert any(edge.IsSame(found) for found in body.find_edges(ref))


# --- pockets -----------------------------------------------------------------


@pytest.mark.parametrize("shape, area", [
    (lambda doc, on: doc.add(Rectangle, width=20, depth=10, on=on), 200),
    (lambda doc, on: doc.add(Circle, diameter=10, on=on), math.pi * 25),
    (lambda doc, on: doc.add(Slot, length=20, width=6, turn=30, on=on), 14 * 6 + math.pi * 9),
])
def test_pockets_to_a_depth_and_all_the_way(shape, area):
    doc = block()
    sketch = shape(doc, face(doc, TOP))
    pocket = doc.add(Pocket, sketch=sketch.id, depth=4)
    assert volume(doc) == pytest.approx(48000 - area * 4)
    doc.change(pocket.id, reach="all")
    assert volume(doc) == pytest.approx(48000 - area * 20)
    doc.change(2, height=35)
    assert volume(doc) == pytest.approx((2400 - area) * 35)


def test_a_pocket_from_the_ground_cuts_up_into_the_part():
    doc = block()
    doc.add(Pocket, sketch=doc.add(Circle, diameter=10).id, depth=4)
    assert volume(doc) == pytest.approx(48000 - math.pi * 25 * 4)


def test_through_one_wall_stops_in_the_space_behind_it():
    doc = block()
    hollow = doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    sketch = doc.add(Rectangle, width=10, depth=6, y=12, on=face(doc, FRONT))
    solid = volume(doc)
    pocket = doc.add(Pocket, sketch=sketch.id, reach="wall")
    assert volume(doc) == pytest.approx(solid - 10 * 6 * 2)
    doc.change(hollow.id, wall=3.5)  # a thicker wall is still cut all the way
    assert solid_minus(doc, pocket) == pytest.approx(10 * 6 * 3.5)
    doc.change(pocket.id, reach="all")
    assert solid_minus(doc, pocket) == pytest.approx(10 * 6 * 3.5 * 2)


def test_an_opening_that_touches_the_floor_doesnt_cut_along_it():
    doc = block()
    doc.add(Hollow, faces=(face(doc, TOP),), wall=3)
    sketch = doc.add(Rectangle, width=10, depth=4, y=4, on=face(doc, FRONT))  # 2 to 6 mm up
    pocket = doc.add(Pocket, sketch=sketch.id, reach="wall")
    assert solid_minus(doc, pocket) == pytest.approx(10 * 4 * 3)


def test_an_opening_into_a_round_space_goes_all_the_way():
    doc = block(40, 40, 20)
    doc.add(Pocket, sketch=doc.add(Circle, diameter=30, on=face(doc, TOP)).id, depth=18)
    sketch = doc.add(Rectangle, width=12, depth=6, y=10, on=face(doc, FRONT))
    pocket = doc.add(Pocket, sketch=sketch.id, reach="wall")
    depth = 20 - math.sqrt(15**2 - 6**2)
    result = build(doc)
    slab = 12 * 20 - (6 * math.sqrt(15**2 - 36) + 225 * math.asin(6 / 15))
    assert 5 < depth < 10 and solid_minus(doc, pocket) == pytest.approx(slab * 6)
    assert measure(result.part).pieces == 1


def solid_minus(doc, step):
    without = Document(s for s in doc.steps if s.id != step.id)
    return volume(without) - volume(doc)


def test_a_pocket_that_misses_says_so():
    doc = block()
    sketch = doc.add(Circle, x=500)
    for reach in ("depth", "wall", "all"):
        pocket = doc.add(Pocket, sketch=sketch.id, reach=reach)
        assert "misses" in build(doc, good=False).problem
        doc.delete(pocket.id)


# --- rounding, chamfers and hollow parts ---------------------------------------


def test_rounded_corners_follow_the_part():
    doc = block()
    step = doc.add(Round, edges=edges(doc, upright), radius=5)
    assert len(step.edges) == 4
    lost = (4 - math.pi) * 25
    assert volume(doc) == pytest.approx((2400 - lost) * 20)
    doc.change(1, width=100)
    doc.change(2, height=7)
    assert volume(doc) == pytest.approx((4000 - lost) * 7)
    doc.change(step.id, radius=3)
    assert volume(doc) == pytest.approx((4000 - (4 - math.pi) * 9) * 7)


def test_picking_a_face_takes_all_its_edges():
    doc = block()
    result = build(doc)
    assert len(result.body.edge_refs([flat_faces(result, TOP)[0]])) == 4


def test_chamfer_takes_the_corner_off():
    doc = block()
    doc.add(Chamfer, edges=edges(doc, lambda e: e.center().Z > 19 and e.center().Y < -19), size=2)
    assert volume(doc) == pytest.approx(48000 - 2 * 60)


@pytest.mark.parametrize("step, settings", [(Round, {"radius": 50}), (Chamfer, {"size": 50})])
def test_too_big_a_corner_explains_itself(step, settings):
    doc = block()
    doc.add(step, edges=edges(doc, upright), **settings)
    result = build(doc, good=False)
    assert "too big" in result.problem and result.part.volume == pytest.approx(48000)


def test_hollow_keeps_the_outside_and_leaves_walls():
    doc = block()
    hollow = doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    assert measure(build(doc).part).size == (60, 40, 20)
    assert volume(doc) == pytest.approx(48000 - 56 * 36 * 18)
    doc.change(hollow.id, wall=3)
    doc.change(1, width=80)
    assert volume(doc) == pytest.approx(80 * 40 * 20 - 74 * 34 * 17)


def test_hollow_open_at_both_ends_is_a_tube():
    doc = block()
    doc.add(Hollow, faces=(face(doc, TOP), face(doc, BOTTOM)), wall=2)
    assert volume(doc) == pytest.approx((2400 - 56 * 36) * 20)


def test_walls_that_dont_fit_explain_themselves():
    doc = block()
    doc.add(Hollow, faces=(face(doc, TOP),), wall=25)
    assert "thinner" in build(doc, good=False).problem


def test_hollow_works_under_a_rounded_top():
    doc = block()
    doc.add(Round, edges=edges(doc, lambda e: e.center().Z > 19.9), radius=3)
    before = volume(doc)
    doc.add(Hollow, faces=(face(doc, BOTTOM),), wall=2)
    assert volume(doc) < before / 3


def test_small_corners_go_round_a_hollow_part():
    doc = block()
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    doc.add(Round, edges=edges(doc, lambda e: upright(e) and abs(e.center().X) > 29), radius=2)
    assert volume(doc) == pytest.approx(48000 - 56 * 36 * 18 - (4 - math.pi) * 4 * 20)


# --- remembering faces -----------------------------------------------------------


def test_a_face_cut_in_two_is_still_found():
    doc = block()
    top = face(doc, TOP)
    groove = doc.add(Rectangle, width=10, depth=100, on=top)
    doc.add(Pocket, sketch=groove.id, depth=5)
    assert len(flat_faces(build(doc), TOP)) == 3
    boss = doc.add(Circle, diameter=6, x=20, on=top)
    doc.add(Pull, sketch=boss.id, height=4)
    assert measure(build(doc).part).size == (60, 40, 24)


def test_faces_that_joined_and_then_split_apart_stop_and_ask():
    doc = block()
    other = doc.add(Rectangle, width=60, depth=40, x=60)
    pull = doc.add(Pull, sketch=other.id, height=20)
    top = face(doc, TOP)
    assert len(top.names) == 2  # one flat face made by two pulls
    boss = doc.add(Circle, diameter=6, on=top)
    doc.add(Pull, sketch=boss.id, height=4)
    doc.change(2, height=30)
    doc.change(pull.id, height=30)
    assert measure(build(doc).part).size[2] == 34
    doc.change(pull.id, height=10)
    result = build(doc, good=False)
    assert result.failed_id == boss.id and "split" in result.problem


def test_a_deleted_face_asks_and_can_be_picked_again():
    doc = block()
    post = doc.add(Circle, diameter=20)
    pull = doc.add(Pull, sketch=post.id, height=30)
    hole = doc.add(Holes, diameter=3, through=False, depth=5, on=face(doc, TOP))
    doc.delete(pull.id)
    result = build(doc)  # without the hole, which has nowhere to go
    assert result.part.volume == pytest.approx(48000)
    assert doc.left_out_for_good()
    doc.change(hole.id, on=result.body.face_ref(flat_faces(result, TOP)[0]))
    assert volume(doc) == pytest.approx(48000 - math.pi * 1.5**2 * 5)


def test_a_new_step_never_passes_for_a_deleted_one(tmp_path):
    doc = block()
    pull = doc.add(Pull, sketch=doc.add(Circle, diameter=20).id, height=30)
    doc.add(Holes, diameter=3, through=False, depth=5, on=face(doc, TOP))
    doc.delete(pull.id)
    again = reopened(doc, tmp_path)
    again.delete(5)
    again = reopened(doc, tmp_path)
    assert again.add(Circle).id > 5


def test_rounding_both_sides_of_an_opening_is_one_edge():
    doc = block()
    top_front = edges(doc, lambda e: e.center().Z > 19 and e.center().Y < -19)
    notch = doc.add(Rectangle, width=10, depth=10, y=20, on=face(doc, FRONT))
    doc.add(Pocket, sketch=notch.id, depth=5)
    before = volume(doc)
    doc.add(Round, edges=top_front, radius=2)
    assert volume(doc) == pytest.approx(before - 50 * (4 - math.pi))


def test_holes_on_the_side():
    doc = block()
    doc.add(Holes, diameter=4, columns=2, spacing_x=20, y=10, on=face(doc, FRONT))
    assert volume(doc) == pytest.approx(48000 - 2 * math.pi * 4 * 40)


def test_the_copy_for_the_screen_has_the_same_names():
    doc = block()
    doc.add(Round, edges=edges(doc, upright), radius=5)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    real = build(doc)
    shown = separate(real)
    assert shown.body.names == real.body.names and all(real.body.names)
    for a, b in zip(real.body.faces, shown.body.faces):
        assert not a.IsSame(b)
        from build123d import Face

        assert (Face(a).center() - Face(b).center()).length < 1e-9
        assert real.body.names_of(a) == shown.body.names_of(b)


# --- the three strict rules --------------------------------------------------------


def test_every_tool_survives_an_early_change_and_stays_exact(tmp_path):
    doc = block(80, 60, 25)
    doc.add(Round, edges=edges(doc, upright), radius=6)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2)
    floor = face(doc, TOP, number=1)
    post = doc.add(Circle, diameter=8, x=20, on=floor)
    doc.add(Pull, sketch=post.id, height=6)
    doc.add(Holes, diameter=3, through=False, depth=5, x=20, on=face(doc, TOP, number=1))
    port = doc.add(Slot, length=14, width=6, y=14, on=face(doc, FRONT))
    doc.add(Pocket, sketch=port.id, reach="wall")
    doc.add(Chamfer, size=0.5, edges=edges(
        doc, lambda e: e.center().Z < 0.01 and not upright(e)
    ))
    count = len(build(doc).part.faces())

    doc = reopened(doc, tmp_path)
    doc.change(1, width=110, depth=75)
    doc.change(2, height=32)
    doc.change(4, wall=3)
    result = build(doc)
    assert len(result.part.faces()) == count
    assert measure(result.part).size == (110, 75, 32)
    assert measure(result.part).pieces == 1

    # Still exact: round faces are real cylinders, and STEP gives the same solid back.
    assert len(result.part.faces().filter_by(GeomType.CYLINDER)) >= 8
    path = tmp_path / "boîtier.step"
    export_step(result.part, path)
    back = import_step(path)
    assert back.volume == pytest.approx(result.part.volume, rel=1e-6)
    assert len(back.faces()) == count
    assert len(back.faces().filter_by(GeomType.CYLINDER)) == len(
        result.part.faces().filter_by(GeomType.CYLINDER)
    )
    assert "MILLI" in path.read_text(encoding="utf-8", errors="replace")


def test_a_slot_has_to_be_longer_than_it_is_wide():
    with pytest.raises(DesignError):
        Document().add(Slot, length=5, width=5)
