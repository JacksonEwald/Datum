"""The triangles for a 3D printer must close up."""

import struct

import pytest
from build123d import Box, Pos

from datum.build import Builder, export_stl
from datum.mesh import has_gaps
from datum.model import Document


def triangles_of(part):
    points, triangles = part.tessellate(0.01, 0.2)
    return [(p.X, p.Y, p.Z) for p in points], triangles


def test_a_closed_part_has_no_gaps_and_a_missing_triangle_is_one():
    points, triangles = triangles_of(Box(10, 10, 10) - Pos(2, 0, 0) * Box(3, 3, 30))
    assert not has_gaps(points, triangles)
    for i in range(len(triangles)):
        assert has_gaps(points, triangles[:i] + triangles[i + 1 :])


def test_a_split_on_one_side_of_a_straight_edge_is_not_a_gap():
    points = [(0, 0, 0), (4, 0, 0), (0, 4, 0), (0, 0, 4), (1, 0, 0)]
    closed = [(0, 2, 1), (0, 3, 2), (1, 2, 3)]
    assert not has_gaps(points, [*closed, (0, 4, 3), (4, 1, 3)])
    points[4] = (1, 0.01, 0)  # now it isn't on the line
    assert has_gaps(points, [*closed, (0, 4, 3), (4, 1, 3)])


def test_a_shape_that_leaked_is_made_another_way(tmp_path):
    doc = Document.open("tests/gaps-in-triangles.datum.json")
    part = Builder().build(doc.steps).part
    assert has_gaps(*triangles_of(part))
    part = Builder().build(doc.steps).part
    count = export_stl(part, tmp_path / "part.stl")
    data = (tmp_path / "part.stl").read_bytes()
    volume = 0
    for i in range(count):
        a, b, c = (struct.unpack_from("<3f", data, 84 + 50 * i + 12 * k) for k in (1, 2, 3))
        volume += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - a[1] * (b[0] * c[2] - b[2] * c[0])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        ) / 6
    assert volume == pytest.approx(part.volume, rel=1e-4)
