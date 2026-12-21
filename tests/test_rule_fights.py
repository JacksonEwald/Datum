"""2C: when rules fight, which ones could make room, and the L-shaped bracket."""

import math
from dataclasses import replace
from pathlib import Path

import pytest
from build123d import GeomType
from test_tools import build, volume

from datum import sketch_edit as edit
from datum.errors import DesignError
from datum.model import Document, Rule
from datum.selftest import bracket_volume, l_bracket
from datum.solver import Clash, solve

EXAMPLES = Path(__file__).parent.parent / "examples"


def plate():
    return Document.open(EXAMPLES / "mounting-plate.datum.json").steps[0]


def test_a_size_the_others_already_set_names_the_rules_that_could_make_room():
    sketch = edit.add_rule(plate(), "length", ("p3",)).sketch  # the cut corner, a repeat
    number = sketch.rules[-1].number
    with pytest.raises(Clash) as caught:
        edit.set_value(sketch, number, 30)
    clash = caught.value
    assert number in clash.fixes
    lengths = {r.number for r in sketch.rules if r.kind == "length"}
    assert lengths <= set(clash.fixes)  # taking out any of the plate's lengths works
    assert clash.sketch.rule(number).value == 30
    assert "Taking out any one of these would fix it" in str(clash)


def test_taking_out_a_suggested_rule_really_does_make_room():
    sketch = edit.add_rule(plate(), "length", ("p3",)).sketch
    number = sketch.rules[-1].number
    with pytest.raises(Clash) as caught:
        edit.set_value(sketch, number, 30)
    clash = caught.value
    for fix in (f for f in clash.fixes if f != number):
        solved = solve(without(clash.sketch, fix)).sketch
        assert edit.measure("length", ("p3",), solved) == pytest.approx(30)


def without(sketch, number):
    return edit.tidy(replace(sketch, rules=tuple(r for r in sketch.rules if r.number != number)))


def test_a_new_rule_that_fights_says_which_old_ones_could_go():
    with pytest.raises(Clash) as caught:
        edit.add_rule(plate(), "vertical", ("p3",))  # the sloped corner, upright
    fixes = caught.value.fixes
    new = caught.value.sketch.rules[-1].number
    assert new in fixes and len(fixes) > 1


def test_when_no_single_rule_is_to_blame_none_are_offered():
    """Two separate fights: taking out any one rule still leaves the other."""
    sketch = plate()
    extra = (Rule(98, "length", ("p3",), 30.0), Rule(99, "diameter", ("p7",), 10.0))
    with pytest.raises(Clash) as caught:
        solve(replace(sketch, rules=sketch.rules + extra))
    assert caught.value.fixes == ()
    assert "Taking out any one" not in str(caught.value)


def test_a_named_size_that_breaks_a_sketch_says_which_step_and_rules():
    doc = Document.open(EXAMPLES / "pivot-arm.datum.json")
    with pytest.raises(DesignError) as caught:
        doc.change_size("arm_length", "3")  # the ends can't touch the sides any more
    text = str(caught.value)
    assert "Arm outline" in text
    assert doc.size("arm_length").value == 60  # nothing changed


# --- the L-shaped bracket ------------------------------------------------------------


def hole_centres(doc):
    """Where the four 4.5 mm holes are, from the part itself."""
    found = set()
    for edge in build(doc).part.edges().filter_by(GeomType.CIRCLE):
        if abs(edge.radius - 2.25) < 1e-6:
            c = edge.arc_center
            found.add((round(c.X, 6), round(c.Y, 6), round(c.Z, 6)))
    # Each hole has a circle at each end. A base hole's ends share X and Z, an
    # upright hole's share Y and Z. Halfway between them is the hole's middle.
    holes = []
    for keep in ((0, 2), (1, 2)):
        groups = {}
        for c in found:
            groups.setdefault(tuple(round(c[k], 3) for k in keep), []).append(c)
        for ends in groups.values():
            if len(ends) == 2:
                holes.append(tuple((a + b) / 2 for a, b in zip(*ends)))
    return sorted(holes)


def test_the_bracket_is_fully_fixed_and_the_right_size():
    doc = l_bracket()
    assert solve(doc.steps[0]).free == 0
    assert volume(doc) == pytest.approx(bracket_volume(40, 50, 30, 4, 6, 4.5))


def test_the_saved_example_is_the_same_bracket():
    saved = Document.open(EXAMPLES / "l-bracket.datum.json")
    assert volume(saved) == pytest.approx(volume(l_bracket()))


@pytest.mark.parametrize("sizes", [
    {"height": 60}, {"depth": 70}, {"width": 45}, {"thickness": 6}, {"inside_radius": 3},
    {"height": 60, "depth": 70, "width": 40, "thickness": 5, "inside_radius": 8},
])
def test_the_holes_and_rounded_corner_stay_where_they_belong(sizes):
    doc = l_bracket()
    for name, value in sizes.items():
        doc.change_size(name, str(value))
    s = {"height": 40, "depth": 50, "width": 30, "thickness": 4, "inside_radius": 6} | sizes
    h, d, w, t, r = (s[k] for k in ("height", "depth", "width", "thickness", "inside_radius"))
    assert volume(doc) == pytest.approx(bracket_volume(h, d, w, t, r, 4.5))
    middle, gap = w / 2, 15 / 2
    base = (t + r + d) / 2  # the middle of the base's flat part
    upright = (t + r + h) / 2
    expected = sorted(
        [(base, t / 2, middle - gap), (base, t / 2, middle + gap),
         (t / 2, upright, middle - gap), (t / 2, upright, middle + gap)]
    )
    assert len(hole_centres(doc)) == 4
    for got, want in zip(hole_centres(doc), expected):
        assert got == pytest.approx(want)
    # The rounded corner still touches both inside walls.
    side = doc.steps[0]
    arc = next(p for p in side.pieces if p.kind == "arc")
    cx, cy = side.where(arc.spots[0])
    assert (cx, cy) == pytest.approx((t + r, t + r))
    assert math.dist((cx, cy), side.where(arc.spots[1])) == pytest.approx(r)
