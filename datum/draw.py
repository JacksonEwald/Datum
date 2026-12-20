"""Turns mouse positions into sketches. Nothing in here knows about windows.

Positions are on the face being drawn on, in mm. The mouse only gets a shape
close: what it saves are ordinary sizes, the same ones that can be typed.
"""

import math
from dataclasses import dataclass
from itertools import combinations

from build123d import Edge, GeomType
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.TopAbs import TopAbs_EDGE

from datum.build import guide_sides, sketch_sides
from datum.model import (
    BIGGEST,
    Circle,
    Corner,
    GuideLine,
    Outline,
    Polygon,
    Rectangle,
    Sketch,
    Slot,
)
from datum.naming import sub_shapes

FLAT = 1e-4  # how close to the face, in mm, still counts as on it
GRID = "grid"
MOST_EDGES = 150  # crossings are only worked out for drawings smaller than this


@dataclass(frozen=True)
class Spot:
    """Somewhere worth snapping to."""

    x: float
    y: float
    name: str


@dataclass(frozen=True)
class Aim:
    """Where the mouse really landed, after snapping."""

    x: float
    y: float
    name: str = ""  # "end", "centre", "grid"... empty when snapping is off
    lines: tuple = ()  # spots it lines up with, to show why it moved

    @property
    def point(self) -> tuple[float, float]:
        return self.x, self.y


# --- what there is to snap to ---------------------------------------------------


def find_spots(place, steps, places, shape=None) -> list[Spot]:
    """Ends, middles, centres and crossings of everything drawn on this face."""
    edges, spots = [], [Spot(0.0, 0.0, "middle of the grid")]
    for step in steps:
        where = places.get(step.id)
        if where is None or not _same_face(where, place):
            continue
        if isinstance(step, GuideLine):
            edges.append(_line(place, step))
        elif hasattr(step, "guide"):
            edges += [edge for _, edge in sketch_sides(step, where)]
            if isinstance(step, Sketch):
                edges += guide_sides(step, where)
                spots += [Spot(*point, "point") for point in ((spot.x, spot.y) for spot in step.spots)]
            elif not isinstance(step, Outline):
                spots.append(Spot(*place.position(where.point(step.x, step.y)), "centre"))
    if shape is not None:
        edges += [edge for edge in map(Edge, sub_shapes(shape, TopAbs_EDGE)) if _on(edge, place)]

    def add(point, name):
        x, y = place.position((point.X, point.Y, point.Z))
        spots.append(Spot(x, y, name))

    for edge in edges:
        round_one = edge.geom_type == GeomType.CIRCLE
        if round_one:
            add(edge.arc_center, "centre")
        if not (round_one and edge.is_closed):
            add(edge @ 0, "end")
            add(edge @ 1, "end")
            add(edge @ 0.5, "middle")
    if len(edges) <= MOST_EDGES:
        for one, other in combinations(edges, 2):
            gap = BRepExtrema_DistShapeShape(one.wrapped, other.wrapped)
            if gap.Value() < FLAT:
                for n in range(1, gap.NbSolution() + 1):
                    at = gap.PointOnShape1(n)
                    x, y = place.position((at.X(), at.Y(), at.Z()))
                    spots.append(Spot(x, y, "crossing"))
    # An end is also where two edges cross. Keep the first, most useful name.
    kept = {}
    for spot in spots:
        kept.setdefault((round(spot.x, 3), round(spot.y, 3)), spot)
    return list(kept.values())


def _line(place, step) -> Edge:
    return Edge.make_line(place.point(step.x, step.y), place.point(step.x2, step.y2))


def _height(point, place) -> float:
    return sum((p - o) * n for p, o, n in zip(point, place.origin, place.out))


def _same_face(one, other) -> bool:
    level = sum(a * b for a, b in zip(one.out, other.out))
    return abs(level) > 1 - 1e-9 and abs(_height(one.origin, other)) < FLAT


def _on(edge, place) -> bool:
    return all(
        abs(_height((p.X, p.Y, p.Z), place)) < FLAT for p in (edge @ 0, edge @ 0.5, edge @ 1)
    )


def grid_step(pixel) -> float:
    """The finest round number that's still at least 5 pixels apart on screen."""
    return next((s for s in (0.1, 0.5, 1, 5, 10, 50) if s >= 5 * pixel), 100.0)


def snap(x, y, spots, pixel, grid=True) -> Aim:
    """Move to the nearest useful place. `pixel` is how many mm one pixel covers."""
    if not grid:
        return Aim(round(x, 2) + 0.0, round(y, 2) + 0.0)
    near = min(spots, key=lambda s: math.dist((s.x, s.y), (x, y)), default=None)
    if near and math.dist((near.x, near.y), (x, y)) <= 10 * pixel:
        return Aim(round(near.x, 3) + 0.0, round(near.y, 3) + 0.0, near.name)
    # Not on a spot, but maybe level with one, or straight above or below it.
    step, lines = grid_step(pixel), []
    over = min(spots, key=lambda s: abs(s.x - x), default=None)
    level = min(spots, key=lambda s: abs(s.y - y), default=None)
    found = [round(x / step) * step, round(y / step) * step]
    if over and abs(over.x - x) <= 5 * pixel:
        found[0] = over.x
        lines.append(over)
    if level and abs(level.y - y) <= 5 * pixel:
        found[1] = level.y
        lines.append(level)
    return Aim(
        round(found[0], 3) + 0.0,
        round(found[1], 3) + 0.0,
        "lined up" if lines else GRID,
        tuple(lines),
    )


# --- shapes ------------------------------------------------------------------------


def dragged(kind, start, end) -> dict | None:
    """The sizes of a shape dragged from one point to another. None if it's too small."""
    (x, y), (x2, y2) = start, end
    width, depth, length = abs(x2 - x), abs(y2 - y), math.dist(start, end)
    if kind is Rectangle:
        found = {"width": width, "depth": depth, "x": (x + x2) / 2, "y": (y + y2) / 2}
        small = min(width, depth)
    elif kind is Circle:
        found, small = {"diameter": 2 * length, "x": x, "y": y}, length
    elif kind is Polygon:
        # The mouse is on the middle of a side, and that side keeps facing it.
        turn = math.degrees(math.atan2(y2 - y, x2 - x)) + 90
        found, small = {"size": 2 * length, "turn": _half_turn(turn), "x": x, "y": y}, length
    elif kind is Slot:
        turn = math.degrees(math.atan2(y2 - y, x2 - x))
        wide = Slot(id=0).width
        found = {
            "length": length + wide, "width": wide, "turn": _half_turn(turn),
            "x": (x + x2) / 2, "y": (y + y2) / 2,
        }
        small = length
    else:
        found, small = {"x": x, "y": y, "x2": x2, "y2": y2}, length
    if small < 0.01 or max(width, depth) > BIGGEST / 2:
        return None
    return {name: round(value, 3) + 0.0 for name, value in found.items()}


def _half_turn(degrees) -> float:
    return (degrees + 180) % 360 - 180


class OutlineDrawing:
    """An outline being clicked out, one corner at a time."""

    def __init__(self):
        self.points = []  # corners so far
        self.through = []  # for each finished side: a point its arc goes through, or None
        self.curved = False  # the next side is an arc
        self.bending = None  # the far end of an arc, while the mouse is bending it

    def click(self, point, reach) -> bool:
        """Returns True when the outline is closed and finished."""
        if self.bending is not None:
            end, self.bending = self.bending, None
            bent = abs(arc_height(self.points[-1], end, point)) > 0.01
            self.through.append(point if bent else None)
            if not bent and end == self.points[0] and len(self.points) < 3:
                self.through.pop()  # there and back again isn't a shape
                return False
            if end == self.points[0]:
                return True
            self.points.append(end)
            return False
        if not self.points:
            self.points.append(point)
            return False
        closing = math.dist(point, self.points[0]) <= reach
        if closing:
            point = self.points[0]
        if math.dist(point, self.points[-1]) < 0.01:
            return False  # the same place twice, such as a double click
        if closing and len(self.points) < 3 and not (self.curved or any(self.through)):
            return False  # there and back again isn't a shape
        if self.curved:
            self.bending = point
            return False
        self.through.append(None)
        if closing:
            return True
        self.points.append(point)
        return False

    def back(self) -> bool:
        """Take back the last click. False if there was nothing to take back."""
        if self.bending is not None:
            self.bending = None
        elif self.through:
            self.through.pop()
            self.points.pop()
        elif self.points:
            self.points.pop()
        else:
            return False
        return True

    @property
    def can_close(self) -> bool:
        return self.bending is None and (
            len(self.points) > 2 or (len(self.points) == 2 and any(self.through))
        )

    def close(self) -> bool:
        """Join the last corner to the first with a straight line."""
        if not self.can_close:
            return False
        self.through.append(None)
        return True

    def corners(self) -> tuple[Corner, ...]:
        spots = self.points
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(spots, (*spots[1:], spots[0])))
        out = 1 if area >= 0 else -1
        found = []
        for i, (a, b) in enumerate(zip(spots, (*spots[1:], spots[0]))):
            bend = 0.0 if self.through[i] is None else out * arc_height(a, b, self.through[i])
            found.append(Corner(i + 1, *a, round(bend, 3) + 0.0))
        return tuple(found)

    def settings(self) -> dict:
        return {"corners": self.corners()}

    def preview(self, mouse) -> list[tuple]:
        """The sides so far, as (start, through or None, end), up to the mouse."""
        sides = list(zip(self.points, self.through, self.points[1:]))
        if self.bending is not None:
            bent = abs(arc_height(self.points[-1], self.bending, mouse)) > 0.01
            sides.append((self.points[-1], mouse if bent else None, self.bending))
        elif self.points and math.dist(self.points[-1], mouse) > 0.01:
            sides.append((self.points[-1], None, mouse))
        return sides


def arc_height(start, end, through) -> float:
    """How far an arc through three points bulges to the right of start to end."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    # The third point, measured along the straight line and away from it.
    px, py = through[0] - start[0], through[1] - start[1]
    along = (px * dx + py * dy) / length - length / 2
    away = (px * dy - py * dx) / length
    if abs(away) < 1e-6:
        return 0.0
    half = length / 2
    # The circle's middle is this far from the straight line, on the same axis.
    middle = (along**2 + away**2 - half**2) / (2 * away)
    radius = math.hypot(half, middle)
    return middle + math.copysign(radius, away)


def side_edges(place, sides) -> list[Edge]:
    """Edges to show for `OutlineDrawing.preview`."""
    made = []
    for start, through, end in sides:
        points = [place.point(*spot) for spot in (start, through, end) if spot is not None]
        made.append(
            Edge.make_three_point_arc(*points) if len(points) == 3 else Edge.make_line(*points)
        )
    return made


