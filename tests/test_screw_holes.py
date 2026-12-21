"""3A: holes sized for real screws, countersinks, nut pockets, inserts and the
printer correction."""

import json
import math
from pathlib import Path

import pytest
from build123d import GeomType
from test_tools import build, volume

from datum import hardware
from datum.errors import DesignError
from datum.model import Document, Holes, Pull, Rectangle
from datum.selftest import hole_plate_volume, hole_test_plate

EXAMPLES = Path(__file__).parent.parent / "examples"


def plate(thick=6.0, **holes):
    doc = Document()
    drawn = doc.add(Rectangle, width=60, depth=40)
    doc.add(Pull, sketch=drawn.id, height=thick)
    hole = doc.add(Holes, **holes)
    return doc, hole.id


def hole_widths(doc):
    """The width of every round hole wall in the part."""
    return sorted(
        round(face.radius * 2, 6)
        for face in build(doc).part.faces().filter_by(GeomType.CYLINDER)
    )


@pytest.mark.parametrize("screw", hardware.SCREWS)
@pytest.mark.parametrize("fit", hardware.FITS)
def test_a_screw_hole_is_the_iso_size(screw, fit):
    doc, _ = plate(screw=screw, fit=fit, diameter=9.0)  # the typed size doesn't count
    assert hole_widths(doc) == [hardware.clearance(screw, fit)]


def test_no_screw_means_the_typed_size():
    doc, hole = plate(diameter=7.0)
    assert hole_widths(doc) == [7.0]
    doc.change(hole, screw="M4")
    assert hole_widths(doc) == [4.5]
    doc.change(hole, screw="none")
    assert hole_widths(doc) == [7.0]


def test_a_countersink_is_a_90_degree_cone_as_wide_as_the_head():
    doc, _ = plate(screw="M3", style="countersunk")
    part = build(doc).part
    cones = part.faces().filter_by(GeomType.CONE)
    assert len(cones) == 1
    circles = sorted({round(e.radius * 2, 6) for e in cones[0].edges().filter_by(GeomType.CIRCLE)})
    assert circles == pytest.approx([3.4, hardware.HEAD["M3"] + hardware.HEAD_ROOM])
    top, bottom = max(cones[0].vertices(), key=lambda v: v.Z), min(cones[0].vertices(), key=lambda v: v.Z)
    across = (circles[1] - circles[0]) / 2
    assert top.Z - bottom.Z == pytest.approx(across)  # 45° each side, so 90° in all


def test_a_nut_pocket_fits_the_nut_across_its_flats():
    doc, _ = plate(screw="M4", style="nut")
    part = build(doc).part
    flats, thick = hardware.NUT["M4"]
    walls = [f for f in part.faces().filter_by(GeomType.PLANE) if abs(f.normal_at().Z) < 1e-6
             and f.area < 60]
    assert len(walls) == 6
    # How far each wall is from the hole's middle, square to the wall.
    gaps = [abs(w.center().X * w.normal_at().X + w.center().Y * w.normal_at().Y) for w in walls]
    assert gaps == pytest.approx([(flats + hardware.NUT_ROOM) / 2] * 6)
    floor = [f for f in part.faces().filter_by(GeomType.PLANE)
             if f.normal_at().Z > 0.99 and f.center().Z < 6 - 1e-6]
    assert floor[0].center().Z == pytest.approx(6 - thick - hardware.NUT_DEPTH_ROOM)


def test_picking_an_insert_makes_the_hole_just_deeper_than_the_insert():
    doc, hole = plate(thick=20, screw="M3")
    doc.change(hole, style="insert")
    step = doc.step(hole)
    assert not step.through and step.depth == pytest.approx(5.7 + 1)
    assert hole_widths(doc) == [4.0]
    doc.change(hole, screw="M5")
    assert doc.step(hole).depth == pytest.approx(9.5 + 1)
    assert volume(doc) == pytest.approx(60 * 40 * 20 - math.pi * 3.2 ** 2 * 10.5)


@pytest.mark.parametrize(("style", "needs"), [("countersunk", "3.1"), ("nut", "5")])
def test_a_wall_too_thin_for_the_head_or_nut_says_so(style, needs):
    doc, hole = plate(thick=2.5, screw="M5", style=style)
    result = build(doc, good=False)
    assert result.failed_id == hole and f"It needs more than {needs} mm" in result.problem


def test_the_correction_makes_every_hole_bigger_and_one_undo_takes_it_back():
    doc = hole_test_plate()
    before = volume(doc)
    doc.set_correction(0.2)
    assert all(s.correction == 0.2 for s in doc.steps if isinstance(s, Holes))
    assert volume(doc) == pytest.approx(hole_plate_volume(0.2))
    new = doc.add(Holes, screw="M2")
    assert doc.step(new.id).hole_size() == pytest.approx(2.6)
    doc.undo()
    doc.undo()
    assert doc.correction == 0 and volume(doc) == pytest.approx(before)


def test_the_correction_has_limits():
    doc, _ = plate(screw="M3")
    with pytest.raises(DesignError):
        doc.set_correction(1.5)
    doc, _ = plate(diameter=0.5)
    with pytest.raises(DesignError, match="too small"):
        doc.set_correction(-0.5)


def test_the_correction_is_saved_and_opened_again(tmp_path):
    doc = hole_test_plate()
    doc.set_correction(0.15)
    path = tmp_path / "plate.datum.json"
    doc.save(path)
    data = json.loads(path.read_text())
    assert data["version"] == 8 and data["printer_correction"] == 0.15
    again = Document.open(path)
    assert again.correction == 0.15 and again.steps == doc.steps


def test_a_design_with_no_holes_keeps_its_correction_for_new_holes(tmp_path):
    doc = Document()
    doc.set_correction(0.3)
    path = tmp_path / "empty.datum.json"
    doc.save(path)
    again = Document.open(path)
    assert again.correction == 0.3
    assert again.add(Holes, screw="M3").hole_size() == pytest.approx(3.7)


@pytest.mark.parametrize("bad", ["0.2", 3, None])
def test_a_damaged_correction_is_refused(tmp_path, bad):
    path = tmp_path / "bad.datum.json"
    hole_test_plate().save(path)
    data = json.loads(path.read_text())
    data["printer_correction"] = bad
    path.write_text(json.dumps(data))
    with pytest.raises(DesignError, match="printer correction"):
        Document.open(path)


def test_older_designs_open_with_plain_holes_and_no_correction():
    doc = Document.open(EXAMPLES / "l-bracket.datum.json")  # saved by 0.7.0
    holes = [s for s in doc.steps if isinstance(s, Holes)]
    assert holes and all(h.screw == "none" and h.correction == 0 for h in holes)


def test_the_hole_test_plate_matches_the_sums_by_hand_and_the_saved_example():
    doc = hole_test_plate()
    assert volume(doc) == pytest.approx(hole_plate_volume())
    assert Document.open(EXAMPLES / "hole-test-plate.datum.json").steps == doc.steps
    doc.change_size("thickness", "8")
    assert volume(doc) == pytest.approx(hole_plate_volume(thick=8))


def test_each_kind_says_what_it_is():
    doc = hole_test_plate()
    words = [s.summary() for s in doc.steps if isinstance(s, Holes)]
    assert words[:3] == ["M2, close", "M2", "M2, loose"]
    assert words[-3:] == ["M3 countersunk", "M3 + nut", "M3 insert, 6.7 deep"]
