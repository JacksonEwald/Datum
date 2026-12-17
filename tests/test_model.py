import json

import pytest

from datum.model import Circle, DesignError, Document, Holes, Pull, Rectangle


def plate():
    doc = Document()
    sketch = doc.add(Rectangle, width=60, depth=40)
    doc.add(Pull, sketch=sketch.id, height=5)
    doc.add(Holes, columns=2, rows=2, spacing_x=30, spacing_y=25)
    return doc


def test_undo_and_redo_go_all_the_way():
    doc = plate()
    final = doc.steps
    for _ in range(3):
        doc.undo()
    assert doc.steps == () and not doc.can_undo
    for _ in range(3):
        doc.redo()
    assert doc.steps == final and not doc.can_redo


def test_a_new_change_clears_redo():
    doc = plate()
    doc.undo()
    doc.change(1, width=70)
    assert not doc.can_redo


def test_quick_changes_to_one_size_are_one_undo(monkeypatch):
    clock = [100.0]
    monkeypatch.setattr("datum.model.time.monotonic", lambda: clock[0])
    doc = plate()
    for width in (61, 62, 63):
        doc.change(1, width=width)
        clock[0] += 0.1
    clock[0] += 5
    doc.change(1, width=80)
    doc.undo()
    assert doc.step(1).width == 63
    doc.undo()
    assert doc.step(1).width == 60


def test_deleting_a_sketch_takes_its_pull_and_undo_brings_both_back():
    doc = plate()
    before = doc.steps
    assert [s.kind for s in doc.delete(1)] == ["rectangle", "pull"]
    assert [s.kind for s in doc.steps] == ["holes"]
    doc.undo()
    assert doc.steps == before


def test_new_steps_never_reuse_a_number_undo_could_bring_back():
    doc = Document()
    doc.add(Circle)
    doc.undo()
    assert doc.add(Rectangle).id == 2


def test_hole_pattern_is_centred():
    assert Holes(1, columns=2, rows=2, spacing_x=30, spacing_y=20, x=1).centres() == [
        (-14, -10), (16, -10), (-14, 10), (16, 10),
    ]


@pytest.mark.parametrize("width", [0, -5, 5000, float("nan")])
def test_impossible_sizes_are_refused(width):
    doc = plate()
    with pytest.raises(DesignError):
        doc.change(1, width=width)
    assert doc.step(1).width == 60


def test_save_and_open_give_the_same_design(tmp_path):
    doc = plate()
    assert doc.changed
    path = tmp_path / "plaque été.datum.json"
    doc.save(path)
    assert not doc.changed
    assert Document.open(path).steps == doc.steps
    assert [p.name for p in tmp_path.iterdir()] == [path.name]


def test_designs_from_the_first_version_still_open(tmp_path):
    path = tmp_path / "old.datum.json"
    path.write_text("""{"format": "datum", "version": 1, "units": "mm", "steps": [
      {"kind": "rectangle", "id": 1, "width": 60.0, "depth": 40.0, "x": 0.0, "y": 0.0},
      {"kind": "pull", "id": 2, "sketch": 1, "height": 5.0},
      {"kind": "holes", "id": 3, "diameter": 3.4, "through": true, "depth": 3.0, "columns": 2,
       "rows": 2, "spacing_x": 30.0, "spacing_y": 25.0, "x": 0.0, "y": 0.0}]}""")
    assert Document.open(path).steps == plate().steps


def broken(change):
    def make(data):
        change(data)
        return json.dumps(data)
    return make


@pytest.mark.parametrize("make", [
    lambda d: "not json",
    lambda d: "[]",
    broken(lambda d: d.update(format="other")),
    broken(lambda d: d.update(version=99)),
    broken(lambda d: d.update(version="1")),
    broken(lambda d: d.update(steps=None)),
    broken(lambda d: d["steps"][0].update(width="60")),
    broken(lambda d: d["steps"][0].update(width=-1)),
    broken(lambda d: d["steps"][0].update(width=float("inf"))),
    broken(lambda d: d["steps"][0].pop("width")),
    broken(lambda d: d["steps"][0].update(kind="teapot")),
    broken(lambda d: d["steps"][1].update(sketch=77)),
    broken(lambda d: d["steps"][1].update(id=1)),
    broken(lambda d: d["steps"][2].update(columns=1000000)),
    broken(lambda d: d["steps"][2].update(through=1)),
    broken(lambda d: d["steps"].append(7)),
    broken(lambda d: d["steps"][2].pop("on")),
    broken(lambda d: d["steps"][2].update(on="Top")),
    broken(lambda d: d["steps"][2].update(on={"names": [], "label": "Top"})),
    broken(lambda d: d["steps"][2].update(on={"names": ["<b>"], "label": "Top"})),
    broken(lambda d: d["steps"].append({"kind": "round", "id": 9, "edges": [], "radius": 1})),
    broken(lambda d: d["steps"].append({"kind": "round", "id": 9, "edges": [{"a": ["2.end"]}], "radius": 1})),
    broken(lambda d: d["steps"][0].pop("guide")),
    broken(lambda d: d["steps"].append({"kind": "mirror", "id": 9, "target": 1, "what": "step", "across": "x", "at": 0})),
    broken(lambda d: d["steps"].append({"kind": "mirror", "id": 9, "target": 2, "what": "step", "across": "w", "at": 0})),
    broken(lambda d: d["steps"].append({"kind": "outline", "id": 9, "corners": [{"number": 1}], "x": 0, "y": 0, "on": None, "guide": False})),
    broken(lambda d: d["steps"].append({"kind": "pocket", "id": 9, "sketch": 1, "reach": "all", "depth": 1})),
])
def test_damaged_files_are_refused_with_a_message(tmp_path, make):
    path = tmp_path / "x.datum.json"
    plate().save(path)
    path.write_text(make(json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8")
    with pytest.raises(DesignError):
        Document.open(path)
