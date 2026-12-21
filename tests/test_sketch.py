"""Sketches held together by rules (2B): the rules, the solver, and the solids they make."""

import json
import math
import random
import time
from dataclasses import replace

import pytest
from test_tools import build, volume

from datum import solver
from datum import sketch_edit as edit
from datum.build import flat_shape, sketch_loops
from datum.model import (
    DesignError,
    Document,
    Piece,
    Pocket,
    Pull,
    Rectangle,
    Rule,
    Sketch,
    Spot,
    fits,
)
from datum.solver import Clash, describe_rule, solve


def drawn(points, closed=True):
    """Lines through these points, the way the mouse draws them."""
    sketch, numbers = Sketch(id=1), []
    for x, y in points:
        sketch, number = edit.add_spot(sketch, x, y)
        numbers.append(number)
    pairs = list(zip(numbers, numbers[1:] + numbers[:1] if closed else numbers[1:]))
    for a, b in pairs:
        sketch, _ = edit.add_line(sketch, a, b)
    return sketch


def rule(sketch, kind, *things, value=None):
    answer = edit.add_rule(sketch, kind, things)
    if value is not None:
        answer = edit.set_value(answer.sketch, answer.sketch.rules[-1].number, value)
    return answer.sketch


def corners(sketch):
    return [(s.x, s.y) for s in sketch.spots]


# --- drawing -----------------------------------------------------------------------


def test_nearly_level_lines_are_made_level():
    sketch = drawn([(0, 0), (40, 1), (41, 30), (-1, 29)])
    assert [r.kind for r in sketch.rules] == ["horizontal", "vertical", "horizontal", "vertical"]
    xs = {round(x, 9) for x, _ in corners(sketch)}
    ys = {round(y, 9) for _, y in corners(sketch)}
    assert len(xs) == 2 and len(ys) == 2  # a true rectangle now


def test_a_slanted_line_is_left_alone():
    sketch = drawn([(0, 0), (40, 0), (20, 30)])
    assert [r.kind for r in sketch.rules] == ["horizontal"]
    assert corners(sketch)[2] == (20, 30)


def test_an_arc_goes_through_the_third_click():
    sketch, a = edit.add_spot(Sketch(id=1), 0, 0)
    sketch, b = edit.add_spot(sketch, 20, 0)
    up, _ = edit.add_arc(sketch, a, b, (10, 10))
    down, _ = edit.add_arc(sketch, a, b, (10, -10))
    for made, side in ((up, 1), (down, -1)):
        arc = next(p for p in made.pieces if p.kind == "arc")
        centre, start, end = (made.where(n) for n in arc.spots)
        assert centre == pytest.approx((10, 0))
        # Arcs go anticlockwise, so the middle of the sweep is on the clicked side.
        mid = (math.atan2(start[1], start[0] - 10) + math.atan2(end[1], end[0] - 10)) / 2
        assert math.copysign(1, math.sin(mid)) in (side, -side)
        edge_middle = flat_shape(
            replace(made, pieces=(*made.pieces, Piece(9, "line", (a, b)))), None or _ground()
        )
        assert edge_middle.area == pytest.approx(math.pi * 100 / 2)


def _ground():
    from datum.build import GROUND

    return GROUND


def test_three_points_in_a_line_make_no_arc():
    sketch, a = edit.add_spot(Sketch(id=1), 0, 0)
    sketch, b = edit.add_spot(sketch, 20, 0)
    with pytest.raises(DesignError, match="straight line"):
        edit.add_arc(sketch, a, b, (10, 0))


def test_clicking_finds_points_before_lines():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    assert edit.nearest(sketch, 0.5, 0.4, 1) == "s1"
    assert edit.nearest(sketch, 20, 0.5, 1) == "p1"
    assert edit.nearest(sketch, 20, 15, 1) is None


# --- rules ------------------------------------------------------------------------------


def test_rules_offered_for_what_is_picked():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch, middle = edit.add_spot(sketch, 20, 15)
    sketch, _ = edit.add_circle(sketch, middle, 5)
    assert edit.choices(sketch, ["p1"]) == ["horizontal", "vertical", "length", "width", "height"]
    assert edit.choices(sketch, ["p1", "p3"]) == ["parallel", "square", "equal", "distance", "angle"]
    assert edit.choices(sketch, ["p5"]) == ["diameter", "radius", "x", "y"]
    assert edit.choices(sketch, ["s1", "s3"]) == [
        "joined", "horizontal", "vertical", "width", "height", "distance"
    ]
    assert edit.choices(sketch, ["p5", "p1"]) == ["touching", "centred", "distance"]
    assert edit.choices(sketch, ["s1"]) == ["x", "y"]


def test_a_fully_fixed_rectangle():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    assert solve(sketch).free == 4
    sketch = rule(sketch, "x", "s1", value=-10)
    sketch = rule(sketch, "y", "s1", value=-5)
    sketch = rule(sketch, "length", "p1", value=60)
    answer = edit.add_rule(sketch, "height", ["p2"])
    sketch = edit.set_value(answer.sketch, answer.sketch.rules[-1].number, 20).sketch
    answer = solve(sketch)
    assert answer.free == 0
    assert corners(sketch) == [(-10, -5), (50, -5), (50, 15), (-10, 15)]
    assert answer.fixed >= {f"s{n}" for n in range(1, 5)} | {f"p{n}" for n in range(1, 5)}


def test_what_can_still_move_is_found():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch = rule(sketch, "x", "s1", value=0)
    sketch = rule(sketch, "y", "s1", value=0)
    sketch = rule(sketch, "length", "p1", value=40)
    answer = solve(sketch)
    assert answer.free == 1  # only the height
    assert {"s1", "s2", "p1"} <= answer.fixed
    assert not {"s3", "s4", "p2", "p3", "p4"} & answer.fixed


def test_a_rule_that_repeats_others_is_kept_but_marked():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch = rule(sketch, "length", "p1", value=40)
    answer = edit.add_rule(sketch, "length", ["p3"])
    assert answer.extra == {answer.sketch.rules[-1].number}


def test_rules_that_fight_change_nothing_and_say_which():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch = rule(sketch, "length", "p1", value=40)
    sketch = rule(sketch, "length", "p3")
    with pytest.raises(Clash) as clash:
        edit.set_value(sketch, sketch.rules[-1].number, 50)
    assert sketch.rules[-1].number in clash.value.rules
    assert "can't all be true" in str(clash.value)


def test_the_same_rule_twice_is_refused():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    with pytest.raises(DesignError, match="already"):
        edit.add_rule(sketch, "horizontal", ["p1"])


@pytest.mark.parametrize("kind, things, expected", [
    ("parallel", ("p1", "p3"), None),
    ("square", ("p1", "p2"), None),
    ("equal", ("p1", "p3"), None),
    ("angle", ("p1", "p2"), 90),
    ("angle", ("p2", "p1"), 90),
    ("distance", ("s1", "s3"), 50),
    ("distance", ("s3", "p1"), 30),
    ("distance", ("p1", "p3"), 30),
    ("width", ("s1", "s3"), 40),
    ("height", ("s1", "s3"), 30),
])
def test_each_rule_measures_what_is_there(kind, things, expected):
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    answer = edit.add_rule(sketch, kind, things)
    if expected is not None:
        assert answer.sketch.rules[-1].value == pytest.approx(expected)
    flat = [v for spot in corners(answer.sketch) for v in spot]
    assert flat == pytest.approx([v for spot in corners(sketch) for v in spot])  # nothing moved


def test_angle_and_distance_rules_move_things():
    sketch = drawn([(0, 0), (40, 0), (20, 30)])  # one level line and two slanted ones
    sketch = rule(sketch, "x", "s1", value=0)
    sketch = rule(sketch, "y", "s1", value=0)
    sketch = rule(sketch, "length", "p1", value=40)
    equal_sides = rule(sketch, "angle", "p1", "p3", value=60)
    equal_sides = rule(equal_sides, "angle", "p1", "p2", value=60)  # inside each corner
    assert equal_sides.where(3) == pytest.approx((20, 20 * math.sqrt(3)))
    low = rule(sketch, "angle", "p1", "p3", value=45)
    low = rule(low, "distance", "s3", "p1", value=10)
    assert low.where(3) == pytest.approx((10, 10))


def test_width_keeps_which_side_is_which():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch = rule(sketch, "x", "s1", value=0)
    sketch = rule(sketch, "width", "p3", value=25)  # drawn right to left
    assert sketch.where(4)[0] == pytest.approx(0)
    assert sketch.where(3)[0] == pytest.approx(25)


def test_circles_follow_their_rules():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    for x in (10, 30):
        sketch, middle = edit.add_spot(sketch, x, 15)
        sketch, _ = edit.add_circle(sketch, middle, 3)
    sketch = rule(sketch, "diameter", "p5", value=8)
    sketch = rule(sketch, "equal", "p5", "p6")
    assert [p.radius for p in sketch.pieces if p.kind == "circle"] == pytest.approx([4, 4])
    sketch = rule(sketch, "distance", "p5", "p6", value=12)
    a, b = (sketch.where(p.spots[0]) for p in sketch.pieces if p.kind == "circle")
    assert math.dist(a, b) == pytest.approx(12)


def test_joining_two_points_makes_them_one():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30), (1, 1)], closed=False)
    with pytest.raises(DesignError, match="open end"):
        sketch_loops(sketch)
    joined = edit.add_rule(sketch, "joined", ["s1", "s5"]).sketch
    assert len(joined.spots) == 4
    assert [len(loop) for loop in sketch_loops(joined)] == [4]
    assert joined.where(1) == pytest.approx((0, 0)) or joined.where(1) == pytest.approx((1, 1))


def test_joining_both_ends_of_a_line_is_refused():
    sketch = drawn([(0, 0), (40, 0), (40, 30)])
    with pytest.raises(DesignError, match="nothing"):
        edit.add_rule(sketch, "joined", ["s1", "s2"])


def test_rule_names():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch, middle = edit.add_spot(sketch, 20, 15)
    sketch, _ = edit.add_circle(sketch, middle, 5)
    words = {
        ("length", ("p1",)): "Length of line 1",
        ("parallel", ("p1", "p3")): "Parallel: line 1 and line 3",
        ("distance", ("s1", "p5")): "Distance between point 1 and circle 5",
        ("x", ("s5",)): "X of centre of circle 5",
    }
    for (kind, things), text in words.items():
        assert describe_rule(Rule(1, kind, things), sketch) == text


# --- deleting -----------------------------------------------------------------------------


def test_deleting_a_line_takes_its_rules_and_lonely_points():
    sketch = drawn([(0, 0), (40, 0), (40, 30)], closed=False)
    sketch = rule(sketch, "length", "p2", value=30)
    gone = edit.remove(sketch, ["p2"])
    assert [p.number for p in gone.pieces] == [1]
    assert [r.kind for r in gone.rules] == ["horizontal"]
    assert [s.number for s in gone.spots] == [1, 2]


def test_deleting_a_rule_drops_its_sum():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch = rule(sketch, "length", "p1", value=40)
    sketch = replace(sketch, sums=((f"rules.{sketch.rules[-1].number}.value", "wall * 10"),))
    gone = edit.remove(sketch, [f"r{sketch.rules[-1].number}"])
    assert gone.sums == ()


# --- the solid --------------------------------------------------------------------------


def plate():
    """60 × 40 with a cut corner and two holes, all in one sketch."""
    sketch = drawn([(0, 0), (60, 0), (60, 20), (40, 40), (0, 40)])
    for x in (15, 45):
        sketch, middle = edit.add_spot(sketch, x, 15)
        sketch, _ = edit.add_circle(sketch, middle, 3)
    return sketch


def test_shapes_inside_others_become_holes():
    sketch = plate()
    area = 60 * 40 - 20 * 20 / 2 - 2 * math.pi * 9
    assert flat_shape(sketch).area == pytest.approx(area)
    loops = sorted(len(loop) for loop in sketch_loops(sketch))
    assert loops == [1, 1, 5]


def test_a_plate_from_one_sketch():
    doc = Document()
    sketch = plate()
    made = doc.add(Sketch, spots=sketch.spots, pieces=sketch.pieces, rules=sketch.rules)
    doc.add(Pull, sketch=made.id, height=5)
    assert volume(doc) == pytest.approx((60 * 40 - 200 - 2 * math.pi * 9) * 5)


def test_a_hole_inside_a_hole_is_solid_again():
    sketch = drawn([(0, 0), (60, 0), (60, 60), (0, 60)])
    for reach in (20, 10):
        sketch, middle = edit.add_spot(sketch, 30, 30)
        sketch, _ = edit.add_circle(sketch, middle, reach)
    area = 3600 - math.pi * 400 + math.pi * 100
    assert flat_shape(sketch).area == pytest.approx(area)


def test_two_separate_shapes_in_one_sketch():
    sketch = drawn([(0, 0), (10, 0), (10, 10), (0, 10)])
    sketch, middle = edit.add_spot(sketch, 30, 5)
    sketch, _ = edit.add_circle(sketch, middle, 5)
    assert flat_shape(sketch).area == pytest.approx(100 + math.pi * 25)


def test_guides_are_not_part_of_the_solid():
    sketch = plate()
    sketch, a = edit.add_spot(sketch, -10, -10)
    sketch, b = edit.add_spot(sketch, 70, 50)
    sketch, _ = edit.add_line(sketch, a, b, guide=True)
    assert flat_shape(sketch).area == pytest.approx(flat_shape(plate()).area)


@pytest.mark.parametrize("change, why", [
    (lambda sk: edit.remove(sk, ["p3"]), "open end"),
    (lambda sk: _crossing(), "crosses itself"),
    (lambda sk: _touching(), "touch or cross"),
])
def test_shapes_that_cant_be_made_say_why(change, why):
    with pytest.raises(DesignError, match=why):
        flat_shape(change(plate()))


def _crossing():
    return drawn([(0, 0), (40, 0), (0, 30), (40, 30)])


def _touching():
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch, middle = edit.add_spot(sketch, 20, 15)
    sketch, _ = edit.add_circle(sketch, middle, 15)
    return sketch


def test_three_lines_at_one_corner():
    sketch = plate()
    sketch, _ = edit.add_line(sketch, 1, 3)
    with pytest.raises(DesignError, match="3 lines meet"):
        flat_shape(sketch)


def test_faces_are_named_by_their_lines():
    doc = Document()
    sketch = plate()
    made = doc.add(Sketch, spots=sketch.spots, pieces=sketch.pieces, rules=sketch.rules)
    doc.add(Pull, sketch=made.id, height=5)
    from datum.build import Builder

    result = Builder().build(doc.steps)
    names = {n for names in result.body.names for n in names}
    assert {f"2.side-{n}" for n in range(1, 8)} | {"2.start", "2.end"} == names


def test_a_sketch_can_be_cut_into_a_part():
    doc = Document()
    doc.add(Pull, sketch=doc.add(Rectangle, width=100, depth=100, x=30, y=20).id, height=10)
    sketch = plate()
    made = doc.add(Sketch, spots=sketch.spots, pieces=sketch.pieces, rules=sketch.rules)
    doc.add(Pocket, sketch=made.id, depth=2)
    cut = (60 * 40 - 200 - 2 * math.pi * 9) * 2
    assert volume(doc) == pytest.approx(100 * 100 * 10 - cut)


# --- named sizes, undo and files --------------------------------------------------------


def named_plate(doc):
    doc.add_size("plate_width", "60")
    doc.add_size("hole_gap", "30")
    sketch = plate()
    sketch = rule(sketch, "x", "s1", value=0)
    sketch = rule(sketch, "y", "s1", value=0)
    sketch = rule(sketch, "length", "p1", value=60)
    sketch = rule(sketch, "width", "p6", "p7", value=30)
    made = doc.add(Sketch, spots=sketch.spots, pieces=sketch.pieces, rules=sketch.rules)
    length, gap = (r.number for r in made.rules if r.kind in ("length", "width"))
    doc.type_size(made.id, f"rules.{length}.value", "plate_width")
    doc.type_size(made.id, f"rules.{gap}.value", "hole_gap")
    return made.id


def test_named_sizes_reshape_a_sketch():
    doc = Document()
    sketch_id = named_plate(doc)
    doc.change_size("plate_width", "80")
    doc.change_size("hole_gap", "50")
    sketch = doc.step(sketch_id)
    assert sketch.where(2) == pytest.approx((80, 0))
    a, b = (sketch.where(p.spots[0]) for p in sketch.pieces if p.kind == "circle")
    assert b[0] - a[0] == pytest.approx(50)
    doc.undo()
    doc.undo()
    assert doc.step(sketch_id).where(2) == pytest.approx((60, 0))


def test_a_named_size_the_sketch_cant_take_changes_nothing():
    doc = Document()
    sketch_id = named_plate(doc)
    doc.add_size("tiny", "1")
    before = doc.steps
    with pytest.raises(DesignError, match="doesn't work for Sketch"):
        doc.change_size("plate_width", "-5")
    assert doc.steps == before


def test_a_sketch_is_saved_and_opened_again(tmp_path):
    doc = Document()
    sketch_id = named_plate(doc)
    doc.add(Pull, sketch=sketch_id, height=5)
    path = tmp_path / "plate.datum.json"
    doc.save(path)
    data = json.loads(path.read_text())
    assert data["version"] == 7 and data["steps"][0]["kind"] == "sketch"
    again = Document.open(path)
    assert again.steps == doc.steps and again.sizes == doc.sizes
    assert volume(again) == pytest.approx(volume(doc))


def test_a_changed_size_in_the_file_moves_the_points(tmp_path):
    doc = Document()
    named_plate(doc)
    path = tmp_path / "plate.datum.json"
    doc.save(path)
    data = json.loads(path.read_text())
    data["sizes"][0]["size"] = "90"  # plate_width, changed by hand
    path.write_text(json.dumps(data))
    assert Document.open(path).steps[0].where(2) == pytest.approx((90, 0))


def damaged(data, change):
    step = data["steps"][0]
    change(step)
    return data


@pytest.mark.parametrize("change", [
    lambda s: s["spots"].append({"number": 1, "x": 0, "y": 0}),  # the same number twice
    lambda s: s["pieces"][0].update(spots=[1, 99]),  # a point that isn't there
    lambda s: s["pieces"][0].update(kind="spline"),
    lambda s: s["rules"][0].update(things=["p99"]),
    lambda s: s["rules"][0].update(kind="melt"),
    lambda s: s["rules"].append({"number": 50, "kind": "length", "things": ["p1"], "value": -3}),
    lambda s: s["spots"][0].update(x="0"),
    lambda s: s["spots"][0].update(x=float("nan")),
    lambda s: s.update(spots={"1": 2}),
    lambda s: s["pieces"].append({"number": 60, "kind": "line", "spots": [1, 1],
                                  "radius": 0, "guide": False}),
])
def test_a_damaged_sketch_is_refused(tmp_path, change):
    doc = Document()
    named_plate(doc)
    path = tmp_path / "plate.datum.json"
    doc.save(path)
    data = damaged(json.loads(path.read_text()), change)
    path.write_text(json.dumps(data))
    with pytest.raises(DesignError):
        Document.open(path)


def test_changing_a_sketch_keeps_its_name_and_is_one_undo():
    doc = Document()
    sketch_id = named_plate(doc)
    doc.rename(sketch_id, "Plate")
    old = doc.step(sketch_id)
    new = edit.remove(old, ["p6"])
    doc.replace_sketch(sketch_id, new)
    assert doc.step(sketch_id).name == "Plate"
    assert len(doc.step(sketch_id).pieces) == 6
    doc.undo()
    assert doc.step(sketch_id) == old


# --- the solver in its own process -------------------------------------------------------


def test_the_solver_gives_the_same_answer_in_its_own_process():
    sketch = drawn([(0, 0), (40, 1), (41, 30), (-1, 29)])
    sketch = rule(sketch, "length", "p1", value=50)
    here = solve(sketch)
    solver.start()
    try:
        there = solve(sketch)
    finally:
        solver.stop()
    assert there == here


def test_a_solver_crash_changes_nothing(monkeypatch):
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    solver.start()
    try:
        solver._process.process.kill()  # as if planegcs had crashed
        solver._process.process.join()
        started = time.monotonic()
        with pytest.raises(Clash, match="crashed"):
            solve(sketch)
        assert time.monotonic() - started < 3  # noticed straight away, not after 10 s
        assert solve(sketch).sketch == sketch  # and the next one starts afresh
    finally:
        solver.stop()


def test_random_drags_keep_every_rule_true():
    """Pull corners about at random: the rectangle must stay a rectangle."""
    rng = random.Random(7)
    sketch = drawn([(0, 0), (40, 0), (40, 30), (0, 30)])
    sketch = rule(sketch, "equal", "p1", "p2")  # a square
    for _ in range(40):
        point = f"s{rng.randint(1, 4)}"
        where = (rng.uniform(-50, 50), rng.uniform(-50, 50))
        try:
            sketch = solve(sketch, [(point, where)], look=False).sketch
        except Clash:
            continue
        (a, b, c, d) = corners(sketch)
        assert a[1] == pytest.approx(b[1]) and c[1] == pytest.approx(d[1])
        assert b[0] == pytest.approx(c[0]) and a[0] == pytest.approx(d[0])
        assert math.dist(a, b) == pytest.approx(math.dist(b, c))


def test_every_rule_kind_can_be_read_back():
    sketch = plate()
    for kind, things in (("parallel", ("p1", "p3")), ("diameter", ("p6",))):
        assert fits(kind, things, sketch)
    assert not fits("diameter", ("p1",), sketch)
    assert not fits("parallel", ("p1", "p1"), sketch)
