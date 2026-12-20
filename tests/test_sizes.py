"""Named sizes, and the sums that use them."""

import json
import random
from pathlib import Path

import pytest
from test_tools import block, build, volume

from datum.model import (
    Circle,
    Corner,
    DesignError,
    Document,
    Holes,
    Outline,
    Polygon,
    Pull,
    Rectangle,
    Slot,
    usable,
)
from datum.sums import names_in, swap_name, work_out


@pytest.mark.parametrize("text, answer", [
    ("3", 3), ("3,4", 3.4), (".5", 0.5), ("5.", 5), ("60 mm", 60), ("45°", 45), ("-2", -2),
    ("2 + 3 * 4", 14), ("(2 + 3) * 4", 20), ("10 - 4 - 3", 3), ("12 / 2 / 3", 2),
    ("2 * -3", -6), ("--4", 4), ("-(1 + 2)", -3), ("0.1 + 0.2", 0.3), ("6 ÷ 2 × 5 − 1", 14),
    ("wall * 2", 6), ("WALL+wall", 6), ("(case - 2*wall) / 2", 47), ("épaisseur", 1.5),
    ("0 * -1", 0),
])
def test_sums(text, answer):
    assert work_out(text, {"wall": 3, "case": 100, "épaisseur": 1.5}) == answer


@pytest.mark.parametrize("text, why", [
    ("", "Type a number"), ("   ", "Type a number"), ("2 +", "missing after +"),
    ("* 3", "missing before *"), ("2 ** 3", "missing before *"), ("(2 + 3", "without a )"),
    ("2 + 3)", "without a ("), ("()", "missing before )"), ("2 wall", "Use * to multiply"),
    ("2(3)", "Use * to multiply"), ("1 / 0", "divides by zero"), ("1 / (wall - 3)", "zero"),
    ("wal", "Did you mean wall?"), ("zebra", "no size called zebra."), ("2 ^ 3", "can't use “^”"),
    ("9" * 190 + "*" + "9" * 5, "too big"), ("1" * 201, "too long"), ("(" * 40 + "1" + ")" * 40, "brackets"),
    ("__import__('os')", "can't use"), ("wall.real", "can't use"), ("3 4", "missing between"),
])
def test_sums_that_cannot_work_say_why(text, why):
    with pytest.raises(DesignError, match=".*") as error:
        values = {"wall": 3}
        if text.startswith("9" * 190):
            text, values = "*".join(["wall"] * 30), {"wall": 1e300}
        work_out(text, values)
    assert why in str(error.value)


def test_sums_agree_with_python():
    """Thousands of random sums, worked out both ways."""
    values = {"a": 3.0, "bb": -2.5, "c_1": 7.0}
    dice = random.Random(5)

    def make(deep):
        if deep == 0 or dice.random() < 0.2:
            return dice.choice(["2", "0.5", "11", *values])
        left, right, sign = make(deep - 1), make(deep - 1), dice.choice("+-*/")
        text = f"{left} {sign} {right}"
        return dice.choice([text, f"({text})", f"-({text})"])

    tried = 0
    for _ in range(5000):
        text = make(4)
        if len(text) > 200:
            continue
        try:
            right = eval(text, {}, values)
        except ZeroDivisionError:
            continue
        try:
            assert work_out(text, values) == pytest.approx(right, rel=1e-9, abs=1e-8), text
        except DesignError as error:
            assert "zero" in str(error)
        tried += 1
    assert tried > 3000


def test_swapping_a_name_only_touches_whole_names():
    assert swap_name("wall + wall_2 * Wall", "wall", "side") == "side + wall_2 * side"
    assert names_in("2 * wall + gap - 3 mm") == {"wall", "gap"}


def sized():
    """A 60 × 40 × 20 block that follows its named sizes."""
    doc = block()
    doc.add_size("wall", "3")
    doc.add_size("long", "wall * 20")
    doc.type_size(1, "width", "long")
    doc.type_size(1, "depth", "long - 20")
    return doc


def test_changing_one_size_updates_every_step_that_uses_it():
    doc = sized()
    doc.type_size(2, "height", "wall * 2")
    assert volume(doc) == pytest.approx(60 * 40 * 6)
    doc.change_size("wall", "4")
    assert (doc.step(1).width, doc.step(1).depth, doc.step(2).height) == (80, 60, 8)
    assert volume(doc) == pytest.approx(80 * 60 * 8)
    doc.undo()  # one undo for the size and everything it changed
    assert volume(doc) == pytest.approx(60 * 40 * 6)
    doc.redo()
    assert doc.step(1).width == 80 and doc.size("wall").value == 4


def test_names_are_tidied_and_found_however_they_are_typed():
    doc = Document()
    assert doc.add_size("  Wall thickness ", " = 3 ") == "Wall_thickness"
    assert doc.add_size("case-width", "100") == "case_width"
    doc.add_size("inside", "CASE_WIDTH - 2*wall_thickness")
    assert doc.size("inside").text == "case_width - 2*Wall_thickness"
    assert doc.size("INSIDE").value == 94


@pytest.mark.parametrize("name, why", [
    ("", "a name"), ("3wall", "starts with a letter"), ("a+b", "starts with"), ("mm", "millimetres"),
    ("WALL", "already a size called wall"), ("x" * 41, "up to 40"),
])
def test_names_that_cannot_be_used(name, why):
    doc = sized()
    with pytest.raises(DesignError) as error:
        doc.add_size(name, "3")
    assert why in str(error.value) and len(doc.sizes) == 2


def test_sizes_can_be_listed_in_any_order_but_not_in_a_circle():
    doc = Document()
    doc.add_size("a", "1")
    doc.add_size("b", "a + 1")
    doc.add_size("c", "b + 1")
    doc.add_size("d", "5")
    doc.change_size("a", "d * 2")  # d comes later in the list
    assert [s.value for s in doc.sizes] == [10, 11, 12, 5]
    before = doc.sizes
    with pytest.raises(DesignError) as error:
        doc.change_size("d", "c")
    assert "depend on each other" in str(error.value)
    with pytest.raises(DesignError, match="a can't use itself"):
        doc.change_size("a", "a + 1")
    with pytest.raises(DesignError, match="new can't use itself"):
        doc.add_size("new", "new")
    assert doc.sizes == before


def test_a_size_that_breaks_a_step_changes_nothing():
    doc = sized()
    doc.rename(1, "Outside")
    before = doc.steps, doc.sizes
    with pytest.raises(DesignError) as error:
        doc.change_size("wall", "1")  # the depth would be 0
    assert "Outside (step 1)" in str(error.value) and "depth" in str(error.value)
    assert (doc.steps, doc.sizes) == before


def test_renaming_follows_everywhere():
    doc = sized()
    doc.rename_size("long", "case_length")
    assert doc.step(1).sum_for("depth") == "case_length - 20"
    doc.rename_size("wall", "Wall")  # only the capital
    assert doc.size("case_length").text == "Wall * 20"
    with pytest.raises(DesignError, match="already"):
        doc.rename_size("Wall", "Case_Length")
    doc.undo()
    doc.undo()
    assert doc.step(1).sum_for("width") == "long"


def test_deleting_a_size_leaves_its_number_and_the_same_part():
    doc = sized()
    doc.add_size("gap", "-2.5")
    doc.type_size(1, "x", "4 - gap")
    part = usable(doc.steps)
    assert doc.users_of("long") == ["Rectangle (step 1)"] and doc.users_of("wall") == ["long"]
    doc.delete_size("wall")
    assert doc.size("long").text == "3 * 20"
    doc.delete_size("gap")
    assert doc.step(1).x == 6.5
    doc.delete_size("long")
    assert doc.step(1).sums == () and usable(doc.steps) == part
    for _ in range(3):
        doc.undo()
    assert doc.step(1).sum_for("width") == "long" and len(doc.sizes) == 3


def test_typing_a_number_unties_a_size():
    doc = sized()
    doc.type_size(1, "width", "75 mm")
    assert doc.step(1).width == 75 and doc.step(1).sum_for("width") == ""
    assert doc.step(1).sum_for("depth") == "long - 20"
    doc.change(1, depth=30.0)  # from an arrow
    assert doc.step(1).sums == ()
    doc.type_size(1, "width", "150 / 4")
    assert doc.step(1).width == 37.5 and doc.step(1).sums == ()


def test_counts_have_to_be_whole():
    doc = sized()
    doc.add(Holes, columns=2)
    doc.type_size(3, "columns", "wall - 1")
    assert doc.step(3).columns == 2 and type(doc.step(3).columns) is int
    with pytest.raises(DesignError, match="whole number"):
        doc.type_size(3, "columns", "wall / 2")
    with pytest.raises(DesignError, match="whole number"):
        doc.type_size(3, "rows", "1.5")
    doc.type_size(3, "spacing_x", "wall * 5")
    build(doc)


def test_limits_still_hold():
    doc = sized()
    for text in ("0", "-5", "5000", "wall - 3"):
        with pytest.raises(DesignError, match="has to be between"):
            doc.type_size(1, "width", text)
    doc.add(Slot, length=20, width=5)
    with pytest.raises(DesignError, match="length has to be more"):
        doc.type_size(3, "width", "wall * 9")


def bracket():
    """An L drawn as an outline, with both legs the same thickness."""
    doc = Document()
    spots = [(0, 0), (50, 0), (50, 4), (4, 4), (4, 40), (0, 40)]
    doc.add(Outline, corners=tuple(Corner(n, *spot) for n, spot in enumerate(spots, 1)))
    doc.add(Pull, sketch=1, height=20)
    doc.add_size("thick", "4")
    for setting in ("corners.3.y", "corners.4.x", "corners.4.y", "corners.5.x"):
        doc.type_size(1, setting, "thick")
    return doc


def test_corners_of_an_outline_can_use_sizes(tmp_path):
    doc = bracket()
    doc.change_size("thick", "6")
    assert volume(doc) == pytest.approx((50 * 6 + 34 * 6) * 20)
    # Moving one corner by hand only unties that corner.
    corners = list(doc.step(1).corners)
    corners[2] = Corner(3, 50, 5)
    doc.change(1, corners=tuple(corners))
    assert doc.step(1).sum_for("corners.3.y") == "" and doc.step(1).sum_for("corners.4.y") == "thick"
    doc.save(tmp_path / "l.datum.json")
    assert Document.open(tmp_path / "l.datum.json").steps == doc.steps
    # Taking a corner away takes its sum too.
    doc.change(1, corners=tuple(c for c in corners if c.number != 5))
    assert doc.step(1).sum_for("corners.5.x") == "" and len(doc.step(1).sums) == 2


def test_sums_do_not_rebuild_the_part():
    doc = sized()
    before = usable(doc.steps)
    doc.type_size(1, "depth", "long * 2 / 3")
    doc.rename_size("long", "length")
    doc.add_size("spare", "1")
    assert usable(doc.steps) == before


def test_saving_and_opening(tmp_path):
    doc, path = sized(), tmp_path / "a.datum.json"
    assert doc.changed
    doc.save(path)
    assert not doc.changed
    again = Document.open(path)
    assert (again.steps, again.sizes) == (doc.steps, doc.sizes) and not again.changed
    doc.add_size("spare", "1")
    assert doc.changed
    doc.undo()
    assert not doc.changed
    # A size changed in the file by hand counts.
    data = json.loads(path.read_text())
    data["sizes"][0]["size"] = "5"
    path.write_text(json.dumps(data))
    assert Document.open(path).step(1).width == 100


def test_damaged_sizes_are_refused(tmp_path):
    path = tmp_path / "a.datum.json"
    sized().save(path)
    good = json.loads(path.read_text())

    def opened(change):
        data = json.loads(json.dumps(good))
        change(data)
        path.write_text(json.dumps(data))
        with pytest.raises(DesignError, match="damaged"):
            Document.open(path)

    opened(lambda d: d.pop("sizes"))
    opened(lambda d: d.update(sizes={"wall": 3}))
    opened(lambda d: d["sizes"].append({"name": "WALL", "size": "3"}))
    opened(lambda d: d["sizes"].append({"name": "a b", "size": "3"}))
    opened(lambda d: d["sizes"].append({"name": "x", "size": 3}))
    opened(lambda d: d["sizes"].append({"name": "x", "size": "x"}))
    opened(lambda d: d["sizes"].pop(0))
    opened(lambda d: d["steps"][0].pop("sums"))
    opened(lambda d: d["steps"][0].update(sums=[]))
    opened(lambda d: d["steps"][0].update(sums={"id": "wall"}))
    opened(lambda d: d["steps"][0].update(sums={"corners.1.x": "wall"}))
    opened(lambda d: d["steps"][0].update(sums={"width": "nothing"}))
    opened(lambda d: d["steps"][0].update(sums={"width": "wall - 3"}))


def test_older_files_open_with_no_named_sizes(tmp_path):
    path = tmp_path / "a.datum.json"
    doc = block()
    doc.save(path)
    data = json.loads(path.read_text())
    data["version"] = 4
    del data["sizes"]
    for step in data["steps"]:
        del step["sums"]
    path.write_text(json.dumps(data))
    again = Document.open(path)
    assert again.steps == doc.steps and again.sizes == ()


def test_sizes_come_back_with_a_deleted_step():
    doc = sized()
    doc.delete(1)
    assert doc.steps == () and doc.users_of("long") == []
    doc.change_size("wall", "5")
    doc.undo()
    doc.undo()
    assert doc.step(1).sum_for("width") == "long" and doc.step(1).width == 60


def test_other_shapes_take_sums():
    doc = Document()
    doc.add_size("n", "6")
    doc.add(Polygon)
    doc.type_size(1, "sides", "n")
    doc.type_size(1, "turn", "180 / n")
    doc.add(Circle)
    doc.type_size(2, "diameter", "n + 0.4")
    doc.add(Rectangle)
    doc.change_size("n", "8")
    assert (doc.step(1).sides, doc.step(1).turn, doc.step(2).diameter) == (8, 22.5, 8.4)


EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.mark.parametrize("name, size", [
    ("raspberry-pi-4-case", (96, 66, 29)), ("raspberry-pi-4-lid", (96, 66, 5)),
])
def test_the_examples_follow_one_wall_thickness(name, size):
    doc = Document.open(EXAMPLES / f"{name}.datum.json")
    doc.change_size("wall_thickness", "3")
    box = build(doc).part.bounding_box().size
    assert (box.X, box.Y, box.Z) == pytest.approx(size, abs=1e-4)
