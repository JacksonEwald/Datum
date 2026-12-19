"""Measuring: every answer here can be worked out by hand."""

import pytest
from build123d import GeomType
from test_tools import FRONT, LEFT, RIGHT, TOP, block, build, edges, face, flat_faces, upright

from datum.measure import measure_one, measure_two
from datum.model import Chamfer, Corner, Document, Hollow, Holes, Outline, Pull, Round
from datum.naming import corners


def rows(reading):
    return dict(reading.rows)


def corner(result, *spot):
    return min(result.part.vertices(), key=lambda v: (v - type(v)(*spot)).center().length).wrapped


def straight(result, test):
    return next(e.wrapped for e in result.part.edges().filter_by(GeomType.LINE) if test(e))


@pytest.fixture(scope="module")
def plain():
    """60 × 40 × 20, standing on the ground, with two 10 mm holes 30 mm apart."""
    doc = block()
    doc.add(Holes, diameter=10, columns=2, spacing_x=30)
    return build(doc)


def holes_of(result):
    return sorted(
        (f for f in result.part.faces().filter_by(GeomType.CYLINDER)), key=lambda f: f.center().X
    )


def rims(result):
    return [
        e.wrapped for e in sorted(
            (e for e in result.part.edges().filter_by(GeomType.CIRCLE) if e.center().Z > 10),
            key=lambda e: e.center().X,
        )
    ]


def test_a_point():
    result = build(block())
    reading = measure_one(corner(result, 30, -20, 20), result.part.wrapped)
    assert rows(reading) == {"X": "30 mm", "Y": "-20 mm", "Z": "20 mm"}


def test_point_to_point():
    result = build(block())
    reading = measure_two(corner(result, -30, -20, 0), corner(result, 30, 20, 20))
    assert rows(reading) == {
        "Distance": "74.833 mm", "Along X": "60 mm", "Along Y": "40 mm", "Along Z": "20 mm",
    }


def test_a_hole_gives_its_diameter_and_radius(plain):
    whole = plain.part.wrapped
    edge = rows(measure_one(rims(plain)[0], whole))
    assert (edge["Diameter"], edge["Radius"], edge["Centre X"]) == ("10 mm", "5 mm", "-15 mm")
    wall = rows(measure_one(holes_of(plain)[0].wrapped, whole))
    assert (wall["Diameter"], wall["Radius"]) == ("10 mm", "5 mm")


def test_holes_are_measured_centre_to_centre(plain):
    for one, other in (rims(plain), [f.wrapped for f in holes_of(plain)]):
        reading = rows(measure_two(one, other))
        assert (reading["Centre to centre"], reading["Closest gap"]) == ("30 mm", "20 mm")


def test_from_a_hole_to_the_side_of_the_part(plain):
    side = flat_faces(plain, LEFT)[0]
    for hole in (rims(plain)[0], holes_of(plain)[0].wrapped):
        for pair in ((hole, side), (side, hole)):
            reading = measure_two(*pair)
            assert rows(reading)["From the centre"] == "15 mm"
            assert rows(reading)["Closest gap"] == "10 mm"
    along = straight(plain, lambda e: e.center().X < -29 and e.center().Z > 19)
    for hole in (rims(plain)[0], holes_of(plain)[0].wrapped):
        assert rows(measure_two(hole, along))["From the centre"] == "15 mm"
        assert rows(measure_two(along, hole))["From the centre"] == "15 mm"


def test_two_parallel_faces(plain):
    reading = rows(measure_two(flat_faces(plain, LEFT)[0], flat_faces(plain, RIGHT)[0]))
    assert (reading["Distance"], reading["Angle"]) == ("60 mm", "0° (parallel)")


def test_square_faces_and_edges(plain):
    top, side = flat_faces(plain, TOP)[0], flat_faces(plain, LEFT)[0]
    assert rows(measure_two(top, side)) == {"Angle": "90°", "Closest gap": "touching"}
    post = straight(plain, lambda e: abs(e.tangent_at(0.5).Z) > 0.9)
    assert rows(measure_two(top, post))["Angle"] == "90°"  # an edge and the face it meets
    assert rows(measure_two(side, post))["Angle"] == "0° (parallel)"


def test_a_sloped_side():
    doc = Document()  # a triangle: 30 along, 10 up, so 18.435° at one end
    spots = ((0, 0), (30, 0), (30, 10))
    doc.add(Outline, corners=tuple(Corner(n, x, y) for n, (x, y) in enumerate(spots)))
    doc.add(Pull, sketch=1, height=5)
    result = build(doc)
    slope = next(
        f.wrapped for f in result.part.faces()
        if abs(f.normal_at().X) > 0.01 and abs(f.normal_at().Y) > 0.01
    )
    reading = rows(measure_two(slope, flat_faces(result, FRONT)[0]))
    assert reading["Angle"] == "18.435°, or 161.565° the other way"


def test_a_chamfer_leans_45_degrees():
    doc = block()
    doc.add(Chamfer, edges=edges(doc, upright), size=3)
    result = build(doc)
    lean = next(
        f.wrapped for f in result.part.faces()
        if f.normal_at().X > 0.1 and f.normal_at().Y > 0.1
    )
    assert rows(measure_two(lean, flat_faces(result, RIGHT)[0]))["Angle"] == (
        "45°, or 135° the other way"
    )


def test_wall_thickness_flat_and_round():
    doc = block()
    doc.add(Round, edges=edges(doc, upright), radius=5)
    doc.add(Hollow, faces=(face(doc, TOP),), wall=2.4)
    result = build(doc)
    whole = result.part.wrapped
    outside = measure_one(flat_faces(result, FRONT)[0], whole, (3, -20, 11))
    assert rows(outside)["Thickness here"] == "2.4 mm"
    assert outside.line == (pytest.approx((3, -20, 11)), pytest.approx((3, -17.6, 11)))
    floor = measure_one(flat_faces(result, TOP)[1], whole, (0, 0, 2.4))
    assert rows(floor)["Thickness here"] == "2.4 mm"
    # A clicked point comes from the triangles, so it's a little off a round face.
    corners = [f for f in result.part.faces().filter_by(GeomType.CYLINDER) if f.radius > 4]
    for bend in corners:
        spot = bend.center() * 0.9999
        reading = rows(measure_one(bend.wrapped, whole, tuple(spot)))
        assert (reading["Radius"], reading["Thickness here"]) == ("5 mm", "2.4 mm")


def test_a_point_straight_out_from_a_face():
    doc = block()
    doc.add(Holes, diameter=4)
    result = build(doc)
    reading = rows(measure_two(corner(result, 30, 20, 0), flat_faces(result, TOP)[0]))
    assert reading["Straight out"] == "20 mm"


def test_every_pair_on_a_real_case_has_an_answer():
    import itertools
    from pathlib import Path

    case = Path(__file__).parent.parent / "examples" / "raspberry-pi-4-case.datum.json"
    result = build(Document.open(case))
    part = result.part
    things = [t.wrapped for group in (part.faces(), part.edges(), part.vertices())
              for t in group[::4]]
    for shape in things:
        assert measure_one(shape, part.wrapped).rows
    for one, other in itertools.combinations(things, 2):
        assert measure_two(one, other).rows
        assert measure_two(other, one).rows


def test_only_real_corners_count(plain):
    assert len(corners(plain.part.wrapped)) == 8  # not the start of the two holes' circles
