"""2B part 2: touching, symmetrical and centred, and turning older shapes into sketches."""

import math
from pathlib import Path

import pytest
from test_tools import build, volume

from datum import sketch_edit as edit
from datum.build import flat_shape
from datum.convert import as_sketch, renamer
from datum.errors import DesignError
from datum.model import (
    Circle, Corner, Document, Outline, Polygon, Pull, Rectangle, Round, Sketch, Slot,
)
from datum.solver import describe_rule, solve

EXAMPLES = Path(__file__).parent.parent / "examples"


def spots(sketch, *places):
    numbers = []
    for x, y in places:
        sketch, n = edit.add_spot(sketch, x, y)
        numbers.append(n)
    return sketch, numbers


def line(sketch, a, b, guide=False):
    return edit.add_line(sketch, a, b, guide)


def off_line(point, sketch, piece):
    ends = [sketch.where(n) for n in sketch.piece(piece).spots]
    return edit._off_line(point, ends)


def centre(sketch, piece):
    return sketch.where(sketch.piece(piece).spots[0])


def radius(sketch, piece):
    p = sketch.piece(piece)
    return p.radius if p.kind == "circle" else math.dist(*(sketch.where(n) for n in p.spots[:2]))


def a_line_and_a_circle():
    sk, (a, b, c) = spots(Sketch(1), (0, 0), (30, 5), (10, 20))
    sk, ln = line(sk, a, b)
    sk, ci = edit.add_circle(sk, c, 5)
    return sk, ln, ci


# --- which rules are offered ---------------------------------------------------------


def test_the_new_rules_are_offered_for_the_right_things():
    sk, ln, ci = a_line_and_a_circle()
    assert edit.choices(sk, [f"p{ln}", f"p{ci}"]) == ["touching", "centred", "distance"]
    point = f"s{sk.piece(ln).spots[0]}"
    assert "touching" in edit.choices(sk, [point, f"p{ci}"])
    sk, (d,) = spots(sk, (-10, 20))
    sk, other = edit.add_circle(sk, d, 5)
    # Three things, picked in any order.
    for picked in ([f"p{ci}", f"p{other}", f"p{ln}"], [f"p{ln}", f"p{ci}", f"p{other}"]):
        assert edit.choices(sk, picked) == ["symmetrical"]
    assert edit.choices(sk, [f"p{ci}", f"p{other}", f"p{ln}", point]) == []


# --- touching ------------------------------------------------------------------------


def test_a_circle_touching_a_line_moves_to_it_and_keeps_its_size():
    sk, ln, ci = a_line_and_a_circle()
    got = edit.add_rule(sk, "touching", (f"p{ci}", f"p{ln}")).sketch
    assert radius(got, ci) == pytest.approx(5)
    assert off_line(centre(got, ci), got, ln) == pytest.approx(5)


def test_a_point_touching_a_line_or_circle_ends_up_on_it():
    sk, ln, ci = a_line_and_a_circle()
    sk, (p, q) = spots(sk, (15, 10), (20, 25))
    sk, _ = line(sk, p, q)
    got = edit.add_rule(sk, "touching", (f"s{p}", f"p{ln}")).sketch
    assert off_line(got.where(p), got, ln) == pytest.approx(0, abs=1e-6)
    got = edit.add_rule(got, "touching", (f"s{q}", f"p{ci}")).sketch
    assert math.dist(got.where(q), centre(got, ci)) == pytest.approx(radius(got, ci))


@pytest.mark.parametrize("far, inside", [(20, False), (3, True)])
def test_two_circles_touch_from_outside_or_inside_as_they_are_now(far, inside):
    sk, (a, b) = spots(Sketch(1), (0, 0), (far, 0))
    sk, one = edit.add_circle(sk, a, 10)
    sk, two = edit.add_circle(sk, b, 3)
    got = edit.add_rule(sk, "touching", (f"p{one}", f"p{two}")).sketch
    gap = math.dist(centre(got, one), centre(got, two))
    assert gap == pytest.approx(7 if inside else 13)
    assert (radius(got, one), radius(got, two)) == pytest.approx((10, 3))


def test_a_line_and_an_arc_joined_end_to_end_are_fully_fixed_when_touching():
    """Touching where they meet is held at that point, so the solver can tell
    nothing can slide. Held anywhere along, a level slot looked 4 ways free."""
    slot, _ = as_sketch(Slot(1, length=20, width=6, turn=0))
    got = solve(slot)
    assert got.free == 0 and not got.extra


def test_arcs_touching_end_to_end_meet_smoothly():
    sk, (c1, a, b, c2, d) = spots(Sketch(1), (0, 0), (10, 0), (0, 10), (15, 2), (20, 0))
    sk, one = edit._add_piece(sk, "arc", (c1, a, b), False)
    sk, two = edit._add_piece(sk, "arc", (c2, d, a), False)
    got = edit.add_rule(sk, "touching", (f"p{one}", f"p{two}")).sketch
    # The centres and the point where they meet are in one line.
    (x1, y1), (x2, y2), (x3, y3) = (got.where(n) for n in (c1, c2, a))
    assert (x2 - x1) * (y3 - y1) - (y2 - y1) * (x3 - x1) == pytest.approx(0, abs=1e-6)


# --- symmetrical and centred ---------------------------------------------------------


def mirror(point, a, b):
    (x, y), (x1, y1), (x2, y2) = point, a, b
    dx, dy = x2 - x1, y2 - y1
    t = ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)
    fx, fy = x1 + t * dx, y1 + t * dy
    return 2 * fx - x, 2 * fy - y


def test_two_circles_are_mirrored_about_a_line():
    sk, (a, b, p, q) = spots(Sketch(1), (0, -10), (1, 10), (-8, 3), (9, 5))
    sk, axis = line(sk, a, b, guide=True)
    sk, one = edit.add_circle(sk, p, 2)
    sk, two = edit.add_circle(sk, q, 2)
    got = edit.add_rule(sk, "symmetrical", (f"p{axis}", f"p{one}", f"p{two}")).sketch
    rule = got.rules[-1]
    assert rule.things == (f"p{one}", f"p{two}", f"p{axis}")
    ends = [got.where(n) for n in got.piece(axis).spots]
    assert mirror(centre(got, one), *ends) == pytest.approx(centre(got, two))
    assert describe_rule(rule, got) == (
        f"Symmetrical: centre of circle {one} and centre of circle {two} about guide line {axis}"
    )


def test_a_point_is_centred_in_the_middle_of_a_line():
    sk, (a, b, p) = spots(Sketch(1), (0, 0), (40, 10), (5, 15))
    sk, ln = line(sk, a, b)
    sk, ci = edit.add_circle(sk, p, 3)
    got = edit.add_rule(sk, "centred", (f"p{ln}", f"p{ci}")).sketch
    middle = [(u + v) / 2 for u, v in zip(*(got.where(n) for n in got.piece(ln).spots))]
    assert centre(got, ci) == pytest.approx(middle)
    assert describe_rule(got.rules[-1], got) == (
        f"Centred: centre of circle {ci} in the middle of line {ln}"
    )


# --- the test part ------------------------------------------------------------------


def arm_by_hand(d, big, small, holes, thick):
    R, r = big / 2, small / 2
    a = math.asin((R - r) / d)
    straight = math.sqrt(d * d - (R - r) ** 2)
    area = R * R * (math.pi / 2 + a) + r * r * (math.pi / 2 - a) + straight * (R + r)
    return (area - math.pi * sum(h * h / 4 for h in holes)) * thick


def test_the_pivot_arm_is_fully_fixed_and_the_right_size():
    doc = Document.open(EXAMPLES / "pivot-arm.datum.json")
    arm = doc.steps[0]
    assert solve(arm).free == 0
    assert volume(doc) == pytest.approx(arm_by_hand(60, 24, 14, [8, 4, 6, 2, 2], 6))


def test_the_pivot_arm_keeps_its_rules_when_its_sizes_change():
    doc = Document.open(EXAMPLES / "pivot-arm.datum.json")
    doc.change_size("arm_length", "80")
    doc.change_size("big_end", "30")
    doc.change_size("screw_gap", "20")
    assert volume(doc) == pytest.approx(arm_by_hand(80, 30, 14, [8, 4, 6, 2, 2], 6))
    arm = doc.steps[0]
    rounds = {p.number: p for p in arm.pieces if p.kind == "arc"}
    for rule in (r for r in arm.rules if r.kind == "touching"):
        ln, rd = (int(t[1:]) for t in rule.things)
        assert off_line(centre(arm, rd), arm, ln) == pytest.approx(radius(arm, rd))
        assert rd in rounds
    screws = [p for p in arm.pieces if p.kind == "circle" and p.radius == pytest.approx(1)]
    found = [v for p in sorted(screws, key=lambda p: centre(arm, p.number)[1])
             for v in centre(arm, p.number)]
    assert found == pytest.approx([0, -10, 0, 10])
    middle = next(p for p in arm.pieces if p.kind == "circle" and p.radius == pytest.approx(3))
    assert centre(arm, middle.number) == pytest.approx((40, 0))


def test_an_arc_that_runs_the_other_way_round_a_shape_is_not_a_crossing():
    """Arcs always go anticlockwise, so one on the far side of a shape runs against
    the lines next to it. That's a normal corner, not the outline crossing itself."""
    arm = Document.open(EXAMPLES / "pivot-arm.datum.json").steps[0]
    assert flat_shape(arm).area > 0


def test_a_shape_with_round_ends_drawn_clockwise_can_be_made():
    """0.6.0 called this "crosses itself", because its arcs run the other way to the
    lines next to them."""
    sk, (tl, tr, br, bl) = spots(Sketch(1), (1, 12), (60.6, 7), (60.6, -7), (1, -12))
    sk, _ = line(sk, tl, tr)
    sk, _ = edit.add_arc(sk, tr, br, (67, 0))
    sk, _ = line(sk, br, bl)
    sk, _ = edit.add_arc(sk, bl, tl, (-12, 0))
    assert flat_shape(sk).area > 1400


# --- turning older shapes into sketches ----------------------------------------------

OLDER = [
    Rectangle(1, width=30, depth=20, x=5, y=-3),
    Circle(1, diameter=12, x=4, y=7),
    Slot(1, length=20, width=6, turn=0, x=3, y=4),
    Slot(1, length=20, width=6, turn=30),
    Slot(1, length=20, width=6, turn=90),
    Polygon(1, sides=6, size=10),
    Polygon(1, sides=5, size=10, turn=17, x=-4),
    Outline(1, corners=(Corner(1, 0, 0), Corner(2, 30, 0, arc=5), Corner(3, 30, 20),
                        Corner(4, 0, 20, arc=-4)), x=2),
]


@pytest.mark.parametrize("step", OLDER, ids=lambda s: f"{s.kind}-{s.summary()}")
def test_an_older_shape_becomes_the_same_shape_fully_fixed(step):
    sketch, _ = as_sketch(step)
    got = solve(sketch)
    assert got.free == 0 and not got.extra
    assert all(math.dist((a.x, a.y), (b.x, b.y)) < 1e-6
               for a, b in zip(sketch.spots, got.sketch.spots))
    assert flat_shape(sketch).area == pytest.approx(flat_shape(step).area)


def test_a_guide_shape_becomes_a_sketch_of_guides():
    sketch, _ = as_sketch(Rectangle(1, guide=True))
    assert sketch.guide


def test_a_turned_slot_or_polygon_with_a_sum_for_its_turn_is_refused():
    doc = Document()
    doc.add_size("tilt", "30")
    slot = doc.add(Slot, length=20, width=6)
    doc.type_size(slot.id, "turn", "tilt")
    with pytest.raises(DesignError, match="turn uses a named size"):
        doc.to_sketch(slot.id)


def test_an_outline_with_a_sum_for_an_arc_is_refused():
    doc = Document()
    doc.add_size("bulge", "5")
    outline = doc.add(Outline, corners=OLDER[-1].corners)
    doc.type_size(outline.id, "corners.2.arc", "bulge")
    with pytest.raises(DesignError, match="by its radius"):
        doc.to_sketch(outline.id)


@pytest.mark.parametrize("name", ["raspberry-pi-4-case", "raspberry-pi-4-lid",
                                  "nema-17-motor-plate"])
def test_every_older_shape_in_an_example_turns_into_a_sketch_and_the_part_stays(name):
    path = EXAMPLES / f"{name}.datum.json"
    doc, plain = Document.open(path), Document.open(path)
    before = volume(doc)
    for step in list(doc.steps):
        if step.kind in ("rectangle", "circle", "slot", "polygon", "outline"):
            doc.to_sketch(step.id)
            assert doc.step(step.id).kind == "sketch"
            assert doc.step(step.id).name == step.name
    assert volume(doc) == pytest.approx(before)
    # Named sizes still work the same way.
    for size in doc.sizes:
        doc.change_size(size.name, f"{size.value * 1.1:.4f}")
        plain.change_size(size.name, f"{size.value * 1.1:.4f}")
    assert volume(doc) == pytest.approx(volume(plain))


def test_turning_a_shape_into_a_sketch_is_one_undo():
    doc = Document()
    rect = doc.add(Rectangle, width=40, depth=30)
    doc.add(Pull, sketch=rect.id, height=5)
    steps = doc.steps
    doc.to_sketch(rect.id)
    assert doc.steps != steps
    doc.undo()
    assert doc.steps == steps


def test_later_steps_use_the_new_side_names(tmp_path):
    doc = Document()
    rect = doc.add(Rectangle, width=40, depth=30)
    pull = doc.add(Pull, sketch=rect.id, height=5)
    from datum.model import EdgeRef

    corner = EdgeRef((f"{pull.id}.side-low",), (f"{pull.id}.side-right",))
    doc.add(Round, edges=(corner,), radius=3)
    before = volume(doc)
    doc.to_sketch(rect.id)
    rounded = doc.steps[-1]
    assert rounded.edges[0] == EdgeRef((f"{pull.id}.side-1",), (f"{pull.id}.side-2",))
    assert volume(doc) == pytest.approx(before)
    path = tmp_path / "turned.datum.json"
    doc.save(path)
    assert Document.open(path).steps == doc.steps


def test_renaming_only_touches_the_steps_that_used_the_shape():
    rename = renamer({2}, {"side-low": "side-1", "side": "side-9"})
    assert rename("2.side-low") == "2.side-1"
    assert rename("12.side-low") == "12.side-low"
    assert rename("2.side") == "2.side-9"
    assert rename("2.side-lower") == "2.side-lower"
    assert rename("3.round(2.side-low|2.side-high)") == "3.round(2.side-1|2.side-high)"
    # Names joined by | are kept in order, the way the part sorts them.
    rename = renamer({2}, {"side-low": "side-3", "side-right": "side-2"})
    assert rename("3.round(2.side-low|2.side-right)") == "3.round(2.side-2|2.side-3)"
