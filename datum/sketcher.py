"""Draws with the mouse in the 3D view: what each click and key does."""

import math

from PySide6.QtCore import QObject, QPointF, Qt, Signal

from datum.build import sketch_sides
from datum.draw import GRID, OutlineDrawing, Spot, dragged, side_edges, snap
from datum.model import Circle, GuideLine, Outline, Polygon, Rectangle, Slot

HOW = {
    Rectangle: "Rectangle: drag from corner to corner",
    Circle: "Circle: drag out from the centre",
    Slot: "Slot: drag from one end to the other",
    Polygon: "Polygon: drag out from the centre",
    GuideLine: "Guide line: drag from one end to the other",
}
KEYS = "Enter: place one to type in   ·   Esc: stop   ·   Ctrl: no snapping"
OUTLINE_KEYS = (
    "L: line   ·   A: arc   ·   Backspace: undo a click   ·   Enter: close   ·   Esc: stop"
)


class Sketcher(QObject):
    finished = Signal(object, dict)  # step type, its settings (empty for the normal sizes)
    changed = Signal()  # started, stopped, or switched between lines and arcs
    says = Signal(str, QPointF)  # the size so far, and where the mouse is

    def __init__(self, viewer):
        super().__init__(viewer)
        self.viewer = viewer
        self.kind = None
        self.outline = None
        self._place = None
        self._spots = []
        self._start = None
        self._pressed = None
        self._aim = None
        self._mouse = QPointF()

    @property
    def active(self) -> bool:
        return self.kind is not None

    @property
    def hint(self) -> str:
        if self.outline is None:
            return f"{HOW[self.kind]}   ·   {KEYS}"
        if self.outline.bending is not None:
            now = "Click where the arc should go through"
        elif not self.outline.points:
            now = "Click the first corner"
        else:
            now = f"Click the end of the {'arc' if self.outline.curved else 'line'}"
            if len(self.outline.points) > 2:
                now += ", or the first corner to finish"
        return f"{now}   ·   {OUTLINE_KEYS}"

    def start(self, kind, place, spots, curved=False) -> None:
        self.kind, self._place, self._spots = kind, place, spots
        self._start = self._pressed = self._aim = None
        self.outline = OutlineDrawing() if kind is Outline else None
        if self.outline:
            self.outline.curved = curved
        self.viewer.drawing = self
        self.viewer.setCursor(Qt.CursorShape.CrossCursor)
        self.viewer.setFocus()
        self.viewer.show_preview([], [])
        self.changed.emit()

    def stop(self) -> None:
        if not self.active:
            return
        self.kind = self.outline = None
        self.viewer.drawing = None
        self.viewer.unsetCursor()
        self.viewer.show_preview([], [])
        self.viewer.look_back()
        self.says.emit("", QPointF())
        self.changed.emit()

    def bend(self, curved) -> None:
        """Make the next side of an outline an arc, or a straight line."""
        self.outline.curved = curved
        self.outline.bending = None
        self.changed.emit()
        self._show()

    def take_back(self) -> None:
        """Undo while drawing: the last click, or the whole thing if there isn't one."""
        if self.outline is not None and self.outline.back():
            self.changed.emit()
            self._show()
        else:
            self.stop()

    def _finish(self, settings) -> None:
        kind = self.kind
        self.stop()
        self.finished.emit(kind, settings)

    # --- what the 3D view passes on ---------------------------------------

    def _find(self, event) -> bool:
        point = self.viewer.point_on(event.position(), self._place)
        if point is None:  # the face is edge-on, so there's no telling where
            return False
        pixel = self.viewer.pixel_size()
        free = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if self.outline is not None and self.outline.bending is not None:
            free = True  # only the bend follows the mouse now
        spots = list(self._spots)
        if self.outline is not None:
            spots += self._own_corners()
        self._aim = snap(*point, [] if free else spots, pixel, grid=not free)
        self._mouse = event.position()
        return True

    def _own_corners(self) -> list:
        found = [Spot(*point, "corner") for point in self.outline.points]
        if found:
            found[0] = Spot(*self.outline.points[0], "first corner")
        return found

    def press(self, event) -> None:
        if not self._find(event):
            return
        self._pressed = event.position()
        if self.outline is not None:
            if self.outline.click(self._aim.point, 10 * self.viewer.pixel_size()):
                self._finish(self.outline.settings())
                return
            self.changed.emit()
        elif self._start is None:
            self._start = self._aim.point
        else:  # clicked once to start and again to finish, instead of dragging
            self._end()
            return
        self._show()

    def move(self, event) -> None:
        if self._find(event):
            self._show()

    def release(self, event) -> None:
        if self.outline is not None or self._pressed is None or self._start is None:
            return
        moved = (event.position() - self._pressed).manhattanLength()
        if moved > 6 and self._find(event):
            self._end()

    def _end(self) -> None:
        settings = dragged(self.kind, self._start, self._aim.point)
        if settings:
            self._finish(settings)

    def key(self, event) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.stop()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.outline is None:
                self._finish({})
            elif self.outline.close():
                self._finish(self.outline.settings())
        elif key == Qt.Key.Key_Backspace and self.outline is not None:
            self.take_back()
        else:
            return False
        return True

    # --- showing it ---------------------------------------------------------

    def _show(self) -> None:
        if self._aim is None or not self.active:
            return
        aim, place = self._aim, self._place
        edges, text = [], ""
        if self.outline is not None:
            sides = self.outline.preview(aim.point)
            edges = side_edges(place, sides)
            if sides:
                start, _, end = sides[-1]
                text = f"{math.dist(start, end):.4g} mm"
        elif self._start is not None:
            settings = dragged(self.kind, self._start, aim.point)
            if settings:
                step = self.kind(id=0, **settings)
                text = step.summary()
                if self.kind is GuideLine:
                    edges = side_edges(place, [((step.x, step.y), None, (step.x2, step.y2))])
                else:
                    edges = [edge for _, edge in sketch_sides(step, place)]
        marks = [place.point(*aim.point)]
        for spot in aim.lines:
            if math.dist((spot.x, spot.y), aim.point) > 0.01:
                edges += side_edges(place, [((spot.x, spot.y), None, aim.point)])
        self.viewer.show_preview(edges, marks)
        where = f"{aim.x:g}, {aim.y:g}"
        if aim.name and aim.name != GRID:
            where += f"   {aim.name}"
        self.says.emit(f"{text}\n{where}" if text else where, self._mouse)
