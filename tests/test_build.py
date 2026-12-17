import math

import pytest
import stl

from datum import build as build_module
from datum.build import Builder, export_stl, measure
from datum.model import Circle, Document, Holes, Pull, Rectangle


def plate():
    doc = Document()
    sketch = doc.add(Rectangle, width=60, depth=40)
    doc.add(Pull, sketch=sketch.id, height=5)
    doc.add(Holes, diameter=3.4, columns=2, rows=2, spacing_x=30, spacing_y=25)
    return doc


def built(doc):
    result = Builder().build(doc.steps)
    assert result.failed_id is None, result.problem
    return result.part


def test_the_plate_matches_the_sum_done_by_hand():
    size = measure(built(plate()))
    assert size.size == (60, 40, 5)
    assert size.volume == pytest.approx(60 * 40 * 5 - 4 * math.pi * 1.7**2 * 5)
    assert size.pieces == 1


def test_changing_sizes_updates_everything():
    doc = plate()
    doc.change(1, width=80, depth=50)
    doc.change(3, spacing_x=45, spacing_y=35)
    part = built(doc)
    assert measure(part).size == (80, 50, 5)
    holes = sorted(
        (round(f.center().X, 3), round(f.center().Y, 3))
        for f in part.faces()
        if f.geom_type.name == "CYLINDER"
    )
    middles = {(c[0] > 0, c[1] > 0) for c in holes}
    assert len(holes) == 4 and len(middles) == 4


def test_stl_is_the_right_size_and_has_no_gaps(tmp_path):
    part = built(plate())
    path = tmp_path / "plaque été.stl"
    count = export_stl(part, path)
    triangles = stl.read(path)
    assert len(triangles) == count
    assert stl.size(triangles) == pytest.approx((60, 40, 5), abs=1e-4)
    assert stl.volume(triangles) == pytest.approx(part.volume, rel=2e-4)
    assert stl.is_closed(triangles)


def test_a_hole_to_a_depth_stops_there():
    doc = plate()
    doc.change(3, through=False, depth=2)
    assert built(doc).volume == pytest.approx(12000 - 4 * math.pi * 1.7**2 * 2)


def test_two_pulls_join_and_separate_ones_are_counted():
    doc = plate()
    boss = doc.add(Circle, diameter=10)
    doc.add(Pull, sketch=boss.id, height=12)
    assert measure(built(doc)).size == (60, 40, 12)
    assert measure(built(doc)).pieces == 1
    doc.change(boss.id, x=200)
    assert measure(built(doc)).pieces == 2


@pytest.mark.parametrize("change, words", [
    ({"x": 500}, "misses"),
    ({"diameter": 500}, "whole part"),
])
def test_a_bad_step_is_named_and_the_last_good_part_stays(change, words):
    doc = plate()
    doc.change(3, **change)
    result = Builder().build(doc.steps)
    assert result.failed_id == 3 and words in result.problem
    assert result.part.volume == pytest.approx(12000)


def test_drilling_nothing_explains_itself():
    doc = Document()
    doc.add(Holes)
    result = Builder().build(doc.steps)
    assert result.part is None and "Pull a sketch" in result.problem


def test_only_changed_steps_are_redone(monkeypatch):
    doc, builder, pulls = plate(), Builder(), []
    real = build_module._pull
    monkeypatch.setattr(build_module, "_pull", lambda *a: pulls.append(1) or real(*a))
    builder.build(doc.steps)
    doc.change(3, diameter=4)
    builder.build(doc.steps)
    assert len(pulls) == 1
    doc.change(1, width=70)
    builder.build(doc.steps)
    assert len(pulls) == 2


def test_measuring_keeps_the_triangles_the_screen_is_using():
    part = built(plate())
    part.mesh(0.1)
    measure(part)
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location

    for face in part.faces():
        assert BRep_Tool.Triangulation_s(face.wrapped, TopLoc_Location()) is not None
