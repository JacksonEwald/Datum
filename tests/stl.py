"""A small STL reader, separate from Datum's writer so it can catch its mistakes."""

import struct
from collections import Counter


def read(path):
    data = open(path, "rb").read()
    count = struct.unpack_from("<I", data, 80)[0]
    assert len(data) == 84 + 50 * count
    triangles = []
    for i in range(count):
        values = struct.unpack_from("<12f", data, 84 + 50 * i)
        triangles.append((values[:3], values[3:6], values[6:9], values[9:12]))
    return triangles


def size(triangles):
    points = [p for t in triangles for p in t[1:]]
    return tuple(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))


def volume(triangles):
    total = 0
    for _, a, b, c in triangles:
        total += (
            a[0] * (b[1] * c[2] - b[2] * c[1])
            - a[1] * (b[0] * c[2] - b[2] * c[0])
            + a[2] * (b[0] * c[1] - b[1] * c[0])
        )
    return total / 6


def is_closed(triangles):
    """Every edge is used once in each direction, so there are no gaps for a slicer to fix."""
    edges = Counter()
    for _, a, b, c in triangles:
        edges.update([(a, b), (b, c), (c, a)])
    return all(n == 1 and edges[(b, a)] == 1 for (a, b), n in edges.items())
