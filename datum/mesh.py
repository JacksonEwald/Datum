"""Checks that the triangles for a 3D printer close up, with no gaps between them."""

import math
from collections import Counter

NEAR = 1e-4  # mm. Points closer than this are the same point.


def has_gaps(points, triangles) -> bool:
    """Every edge of a closed shape is used once in each direction."""
    rounded = [tuple(round(v, 5) + 0.0 for v in p) for p in points]
    uses = Counter()
    for triangle in triangles:
        _add(uses, [rounded[i] for i in triangle])
    if not any(uses.values()):
        return False

    # Try the leftovers again. Rounding can pull one point two ways, and one side of a
    # straight edge can be split where the other isn't. Neither is a gap.
    corners = _merged({point for edge, n in uses.items() if n for point in edge})
    if len(set(corners.values())) > 3000:
        return True
    left = Counter()
    for (a, b), n in uses.items():
        a, b = corners.get(a), corners.get(b)
        if not n or a == b:
            continue
        along = [a, *_between(a, b, set(corners.values())), b]
        for start, end in zip(along, along[1:]):
            _use(left, start, end, n)
    return any(left.values())


def _add(uses, corners) -> None:
    if len(set(corners)) == 3:
        for a, b in zip(corners, (*corners[1:], corners[0])):
            _use(uses, a, b, 1)


def _use(uses, a, b, times) -> None:
    """Count one direction up and the other down, so a matched edge is zero."""
    if a < b:
        uses[a, b] += times
    else:
        uses[b, a] -= times


def _merged(points) -> dict:
    """Give points that are nearly the same one shared position."""
    kept, found = {}, {}
    for point in sorted(points):
        cell = tuple(math.floor(v / NEAR) for v in point)
        around = (
            kept.get((cell[0] + i, cell[1] + j, cell[2] + k))
            for i in (0, -1, 1)
            for j in (0, -1, 1)
            for k in (0, -1, 1)
        )
        same = next((p for p in around if p and math.dist(p, point) < NEAR), None)
        found[point] = same or kept.setdefault(cell, point)
    return found


def _between(a, b, points) -> list:
    """The points lying on the straight line from a to b, in order."""
    length = math.dist(a, b)
    way = [(v - u) / length for u, v in zip(a, b)]
    found = []
    for point in points:
        along = sum((p - u) * w for p, u, w in zip(point, a, way))
        if NEAR < along < length - NEAR:
            nearest = [u + along * w for u, w in zip(a, way)]
            if math.dist(nearest, point) < NEAR:
                found.append((along, point))
    return [point for _, point in sorted(found)]
