"""3D: the screw holes and openings for the parts in my ELEGOO kit."""

import json
import math
from pathlib import Path

import pytest
from build123d import GeomType
from test_tools import build, volume

from datum import kit
from datum.build import kit_outlines
from datum.errors import DesignError
from datum.model import Document, FaceRef, KitPart, Mirror, Pull, Rectangle, Repeat
from datum.selftest import kit_panel, kit_panel_volume

EXAMPLES = Path(__file__).parent.parent / "examples"


def plate(thick=4.0, width=200.0, depth=100.0, **part):
    doc = Document()
    drawn = doc.add(Rectangle, width=width, depth=depth)
    doc.add(Pull, sketch=drawn.id, height=thick)
    step = doc.add(KitPart, **part)
    return doc, step.id


def area(cut, grow=0.0):
    w, h = cut.width + grow, cut.height + grow
    if cut.shape == "circle":
        return math.pi * w * w / 4
    if cut.shape == "slot":
        return (w - h) * h + math.pi * h * h / 4
    return w * h


def gone(name, thick, which="both", grow=0.0):
    """By hand: what the part's cuts take out of a plate this thick."""
    return sum(area(c, grow) * (min(c.depth, thick) if c.depth else thick)
               for c in kit.cuts(name, which))


SHARED = {"keypad": 21 * 3 * 1}  # its ribbon slot starts inside its 1 mm pocket


@pytest.mark.parametrize("name", kit.PARTS)
def test_every_part_cuts_exactly_its_holes_and_openings(name):
    doc, _ = plate(thick=5, part=name)
    assert volume(doc) == pytest.approx(200 * 100 * 5 - gone(name, 5) + SHARED.get(name, 0))


@pytest.mark.parametrize("name", kit.PARTS)
def test_every_part_is_sensible(name):
    part = kit.PARTS[name]
    assert part.title and part.cuts and not part.checked  # none measured yet
    wide, tall = part.board
    for cut in part.cuts:
        assert cut.shape in ("circle", "rect", "slot") and cut.width > 0
        assert cut.shape == "circle" or cut.height > 0
        if cut.shape == "slot":
            assert cut.width > cut.height
        # Everything sits on or near the board it belongs to.
        assert abs(cut.x) <= wide / 2 + 4 and abs(cut.y) <= tall / 2 + 4


def test_screw_holes_or_openings_only():
    doc, step = plate(part="sg90")
    holes, openings = gone("sg90", 4, "holes"), gone("sg90", 4, "openings")
    assert volume(doc) == pytest.approx(200 * 100 * 4 - holes - openings)
    doc.change(step, cut="holes")
    assert volume(doc) == pytest.approx(200 * 100 * 4 - holes)
    doc.change(step, cut="openings")
    assert volume(doc) == pytest.approx(200 * 100 * 4 - openings)


def test_asking_for_holes_a_part_doesnt_have_says_so():
    doc, step = plate(part="led")
    with pytest.raises(DesignError, match="LED .* has no screw holes"):
        doc.change(step, cut="holes")
    with pytest.raises(DesignError, match="no openings"):
        doc.change(doc.add(KitPart, part="relay").id, cut="openings")


def test_the_sg90_sizes():
    servo = kit.PARTS["sg90"]
    body = next(c for c in servo.cuts if c.shape == "rect")
    holes = sorted(c.x for c in servo.cuts if c.hole)
    assert (body.width, body.height) == (23.2, 12.6)  # 22.8 × 12.2 body, plus room
    assert holes[1] - holes[0] == pytest.approx(27.8)


def test_the_28byj_48_shaft_is_off_the_middle():
    motor = kit.PARTS["28byj-48"]
    boss = next(c for c in motor.cuts if not c.hole)
    holes = sorted(c.x for c in motor.cuts if c.hole)
    assert (boss.x, boss.y) == (0, 8.0) and holes[1] - holes[0] == pytest.approx(35)


def test_turning_moves_the_cuts_but_not_how_much_they_take():
    doc, step = plate(part="7seg-4")
    flat = volume(doc)
    doc.change(step, turn=90)
    assert volume(doc) == pytest.approx(flat)
    walls = [f for f in build(doc).part.faces().filter_by(GeomType.PLANE)
             if abs(f.normal_at().Z) < 1e-6 and f.area < 300]
    longest = max(walls, key=lambda f: f.area)
    assert abs(longest.normal_at().X) == pytest.approx(1)  # its long sides now run front to back


def test_through_one_wall_all_the_way_or_to_a_depth():
    doc = Document()
    box = doc.add(Rectangle, width=100, depth=60)
    pull = doc.add(Pull, sketch=box.id, height=30)
    from datum.model import Hollow
    doc.add(Hollow, wall=2, faces=(FaceRef((f"{pull.id}.side-low",), "Front"),))
    step = doc.add(KitPart, part="led", on=FaceRef((f"{pull.id}.end",), "Top"))
    shell = 100 * 60 * 30 - 96 * 58 * 26  # open at the front, top and bottom kept
    led = math.pi * 2.5 ** 2
    assert volume(doc) == pytest.approx(shell - led * 2)  # only the top wall
    doc.change(step.id, reach="all")
    assert volume(doc) == pytest.approx(shell - led * 4)  # top and bottom
    doc.change(step.id, reach="depth", depth=1)
    assert volume(doc) == pytest.approx(shell - led * 1)


def test_a_pocket_stops_at_its_own_depth():
    doc, step = plate(thick=6, part="keypad")
    pocket, slot = kit.PARTS["keypad"].cuts
    assert volume(doc) == pytest.approx(200 * 100 * 6 - 70 * 78 * 1 - 21 * 3 * 5)
    assert pocket.depth == 1 and not slot.depth


def test_the_printer_correction_makes_every_cut_bigger():
    doc, step = plate(part="oled")
    doc.set_correction(0.2)
    assert doc.step(step).correction == 0.2
    assert volume(doc) == pytest.approx(200 * 100 * 4 - gone("oled", 4, grow=0.2))
    added = doc.add(KitPart, part="led", x=60)
    assert added.correction == 0.2  # new ones get the design's correction
    doc.undo()
    doc.undo()
    assert doc.step(step).correction == 0


def test_mirror_and_repeat_copy_a_kit_part():
    doc, step = plate(part="button-6", x=20)
    one = gone("button-6", 4)
    doc.add(Mirror, target=step, what="step", across="x", at=0)
    assert volume(doc) == pytest.approx(200 * 100 * 4 - 2 * one)
    doc, step = plate(part="button-6", x=-40)
    doc.add(Repeat, target=step, way="rows", columns=4, rows=1, spacing_x=20)
    assert volume(doc) == pytest.approx(200 * 100 * 4 - 4 * one)


def test_missing_the_part_says_so():
    doc, step = plate(part="oled", x=500)
    result = build(doc, good=False)
    assert result.failed_id == step and "misses the part" in result.problem


def test_outlines_show_the_board_and_every_cut():
    doc, step = plate(part="ultrasonic")
    part = build(doc).part
    edges = kit_outlines(doc.step(step), part)
    assert len(edges) == 4 + len(kit.PARTS["ultrasonic"].cuts)  # board sides, then each circle


def test_it_says_what_it_is():
    assert KitPart(id=1, part="sg90").summary() == "SG90 servo"
    assert KitPart(id=1, part="relay", cut="holes", turn=90).summary() == (
        "5V relay module, holes only, turned 90°")


def test_saved_and_opened_again(tmp_path):
    doc = kit_panel()
    doc.set_correction(0.1)
    path = tmp_path / "panel.datum.json"
    doc.save(path)
    data = json.loads(path.read_text())
    assert data["version"] == 9
    assert Document.open(path).steps == doc.steps


def test_an_unknown_part_in_a_file_is_refused(tmp_path):
    path = tmp_path / "bad.datum.json"
    kit_panel().save(path)
    data = json.loads(path.read_text())
    data["steps"][-1]["part"] = "flux-capacitor"
    path.write_text(json.dumps(data))
    with pytest.raises(DesignError):
        Document.open(path)


def test_the_esp32_case_matches_the_sums_by_hand_and_the_saved_example():
    doc = kit_panel()
    assert volume(doc) == pytest.approx(kit_panel_volume())
    assert Document.open(EXAMPLES / "esp32-kit-panel.datum.json").steps == doc.steps
    doc.change_size("wall", "3")
    assert volume(doc) == pytest.approx(kit_panel_volume(wall=3))
