"""Sketch mode: drawing a sketch held together by rules, in the 3D view.

While it's on, the 3D view looks straight at the face, and the side panel shows
the sketch's tools and rules. Nothing goes into the design until Done, and then
it's one step that a single undo takes back.
"""

import math
from dataclasses import replace

from PySide6.QtCore import QObject, QPointF, Qt, Signal

from datum import sketch_edit as edit
from datum.build import _piece_edge
from datum.draw import GRID, Spot, side_edges, snap
from datum.errors import DesignError
from datum.model import RULE_LIMITS, Sketch, _tidy_sum
from datum.solver import Clash, Solved, describe_rule, describe_thing, solve
from datum.sums import names_in, work_out

FREE, FIXED, EXTRA, CLASH = "#4ea8ff", "#3ddc84", "#ffa94d", "#ff5c5c"
PICKED, GUIDE, DRAWING = "#ffd166", "#8c96a3", "#ffd166"
TOOLS = {"line": "Line", "arc": "Arc", "circle": "Circle"}
HINTS = {
    None: "Click to pick, Shift+click for more   ·   Drag to move",
    "line": "Click where the line starts, then each corner   ·   Esc: stop the line",
    "arc": "Click where the arc starts, where it ends, then where it goes through",
    "circle": "Click the centre, then the edge",
}
KEYS = "L, A, C, G: line, arc, circle, guide   ·   Enter: done"
DRAG_SLACK = 4  # pixels the mouse can move and still be a click


class SketchMode(QObject):
    changed = Signal()  # anything the panel shows
    says = Signal(str, QPointF)  # a size while drawing, and where the mouse is
    finished = Signal(object)  # the finished sketch
    cancelled = Signal()

    def __init__(self, viewer):
        super().__init__(viewer)
        self.viewer = viewer
        self.active = False
        self.sketch = None
        self.solved = None
        self.place = None
        self.values = {}  # named sizes, for sums typed into a rule
        self.tool = None
        self.guide = False
        self.picked = []
        self.chosen_rule = None
        self.message = ""
        self.clash = frozenset()  # rules that fought the last change
        self.fixes = []  # rules that would each let the last change happen, if taken out
        self._attempt = None  # the sketch that last change would have made
        self._undo, self._redo = [], []
        self._spots = []
        self._clicks = []  # points of a line, arc or circle being drawn
        self._aim = None
        self._mouse = QPointF()
        self._press = None  # (where, thing) when the mouse went down
        self._drag = None  # (sketch before, thing, where it was)

    # --- starting and finishing ----------------------------------------------------

    def start(self, sketch, place, spots, values) -> None:
        self.active = True
        self.sketch, self.place, self._spots, self.values = sketch, place, spots, values
        self.tool = "line" if not sketch.pieces else None
        self.guide, self.picked, self.chosen_rule = False, [], None
        self.message, self.clash, self.fixes, self._attempt = "", frozenset(), [], None
        self._undo, self._redo, self._clicks, self._press, self._drag = [], [], [], None, None
        self._resolve()
        self.viewer.drawing = self
        self.viewer.setCursor(Qt.CursorShape.CrossCursor)
        self.viewer.setFocus()
        self.changed.emit()
        self._show()

    def _leave(self) -> None:
        self.active = False
        self.viewer.drawing = None
        self.viewer.unsetCursor()
        self.viewer.show_preview([], [])
        self.viewer.look_back()
        self.says.emit("", QPointF())

    def done(self) -> bool:
        """Put the sketch in the design. False if it can't go in yet, and says why."""
        self._stop_drawing()
        sketch = edit.tidy(self.sketch)
        if sketch.pieces and not sketch.guide:
            from datum.build import flat_shape

            try:
                flat_shape(sketch, self.place)
            except DesignError as error:
                self._say(str(error))
                return False
        self._leave()
        self.finished.emit(sketch)
        return True

    def cancel(self) -> None:
        self._leave()
        self.cancelled.emit()

    @property
    def edited(self) -> bool:
        return bool(self._undo)

    # --- the sketch changing --------------------------------------------------------

    def _change(self, job) -> bool:
        """Run a change. If it can't be done, nothing changes and the panel says why."""
        before = self.sketch
        try:
            answer = job(before)
        except Clash as error:
            self._clashed(before, error)
            return False
        except DesignError as error:
            self.fixes, self._attempt = [], None
            self._say(str(error))
            return False
        self.clash, self.message, self.fixes, self._attempt = frozenset(), "", [], None
        if isinstance(answer, Solved):
            self.sketch, self.solved = answer.sketch, answer
        else:
            self.sketch = answer
            self._resolve()
        if self.sketch != before:
            self._undo.append(before)
            self._redo.clear()
        self.changed.emit()
        self._show()
        return True

    def _clashed(self, before, error) -> None:
        """Say why a change can't happen, and which rules could make room for it."""
        attempt = error.sketch
        if attempt is None:
            self.clash, self.fixes, self._attempt = error.rules, [], None
            self._say(str(error))
            return
        old = {r.number: r for r in before.rules}
        changed = [r for r in attempt.rules if old.get(r.number) != r]
        others = [n for n in error.fixes if n not in {r.number for r in changed}]
        if any(r.kind == "joined" for r in changed):
            others = []  # joining merges points, so it can't be retried with one rule less
        # Rules with sizes first: taking out a size is usually what's wanted.
        others.sort(key=lambda n: attempt.rule(n).kind not in RULE_LIMITS)
        self.clash = error.rules | set(error.fixes)
        self.fixes, self._attempt = others, attempt
        self._say(self._explain(before, attempt, changed, others, error))

    def _explain(self, before, attempt, changed, others, error) -> str:
        if len(changed) == 1:
            rule = changed[0]
            words = describe_rule(rule, attempt)
            things = set(rule.things)
            held = self.solved is not None and things <= self.solved.fixed
            if rule.kind in RULE_LIMITS and held:
                now = edit.measure(rule.kind, rule.things, before)
                text = (f"{words} is already {now:g} because of the other rules, "
                        f"so it can't be {rule.value:g}.")
            else:
                text = f"{words} fights the other rules."
        else:
            text = "These rules can't all be true."
        if others:
            return f"{text} Take one of these out to make room for it:"
        if not error.fixes:
            return f"{text} Taking out any one rule isn't enough. Undo, or delete some of the red ones."
        return f"{text} Try another size, or press Undo."

    def take_out(self, number) -> None:
        """Make the last change after all, without this rule. One undo brings both back."""
        attempt = self._attempt
        if attempt is None or number not in self.fixes:
            return
        fewer = edit.tidy(replace(attempt, rules=tuple(r for r in attempt.rules if r.number != number)))
        self._change(lambda sk: solve(fewer))

    def take_out_repeat(self) -> None:
        """Delete the newest rule that only says what others already do."""
        if self.solved is not None and self.solved.extra:
            self.delete_rule(max(self.solved.extra))

    def _resolve(self) -> None:
        """Work out the colours again: what's fixed, and which rules repeat others."""
        try:
            self.solved = solve(self.sketch)
            self.sketch = self.solved.sketch
        except Clash as error:  # only from an older Datum's file, or a crash
            self.solved = Solved(self.sketch, -1)
            self.clash = error.rules
            self.message = str(error)

    def _say(self, message) -> None:
        self.message = message
        self.changed.emit()
        self._show()

    def undo(self) -> None:
        if self._clicks:
            self._stop_drawing()
        elif self._undo:
            self._redo.append(self.sketch)
            self.sketch = self._undo.pop()
            self._after_undo()

    def redo(self) -> None:
        if self._redo:
            self._undo.append(self.sketch)
            self.sketch = self._redo.pop()
            self._after_undo()

    def _after_undo(self) -> None:
        self.picked = [t for t in self.picked if self.sketch.thing_kind(t)]
        self.message, self.clash, self.fixes, self._attempt = "", frozenset(), [], None
        self._resolve()
        self.changed.emit()
        self._show()

    # --- what the panel asks for ----------------------------------------------------

    def set_tool(self, tool) -> None:
        self._stop_drawing()
        self.tool = tool if tool != self.tool else None
        self.changed.emit()
        self._show()

    def toggle_guide(self) -> None:
        """Picked pieces become guides or solid again. With nothing picked, so does
        whatever's drawn next."""
        pieces = [t for t in self.picked if t[0] == "p"]
        if pieces:
            guide = not all(self.sketch.piece(int(t[1:])).guide for t in pieces)
            self._change(lambda sk: edit.set_guide(sk, pieces, guide))
        else:
            self.guide = not self.guide
            self.changed.emit()

    def add_rule(self, kind) -> None:
        if self._change(lambda sk: edit.add_rule(sk, kind, self.picked)):
            if kind in RULE_LIMITS:
                self.chosen_rule = self.sketch.rules[-1].number
            if kind == "joined":
                self.picked = [t for t in self.picked if self.sketch.thing_kind(t)]
            self.changed.emit()

    def type_value(self, number, text) -> None:
        """A number or a sum typed in for a rule's size."""
        setting = f"rules.{number}.value"

        def job(sketch):
            tidy = _tidy_sum(text, self.values)
            value = work_out(tidy, self.values)
            sums = {s: t for s, t in sketch.sums if s != setting}
            if names_in(tidy):
                sums[setting] = tidy
            sums = tuple(sorted(sums.items()))
            try:
                answer = edit.set_value(sketch, number, value)
            except Clash as error:
                if error.sketch is not None:  # so taking out a rule keeps the sum too
                    error.sketch = replace(error.sketch, sums=sums)
                raise
            return replace(answer, sketch=replace(answer.sketch, sums=sums))

        self._change(job)

    def delete_rule(self, number) -> None:
        self._change(lambda sk: edit.remove(sk, [f"r{number}"]))

    def delete_picked(self) -> None:
        if self.picked:
            things, self.picked = self.picked, []
            self._change(lambda sk: edit.remove(sk, things))

    def choose_rule(self, number) -> None:
        """Light up what a rule is about."""
        self.chosen_rule = number
        self._show()

    def describe_picked(self) -> str:
        return edit_words(self.picked, self.sketch)

    def choices(self) -> list[str]:
        return edit.choices(self.sketch, self.picked) if self.picked else []

    def status(self) -> tuple[str, str]:
        """What state the sketch is in, and its colour."""
        if self.solved is None or self.solved.free < 0:
            return "Some rules can't all be true", CLASH
        if not self.sketch.pieces:
            return "Empty: draw something", FREE
        if self.solved.free == 0:
            return "Fully fixed: nothing can move", FIXED
        ways = self.solved.free
        return f"Can still move ({ways} {'way' if ways == 1 else 'ways'})", FREE

    @property
    def hint(self) -> str:
        return f"{HINTS[self.tool]}   ·   {KEYS}"

    # --- the mouse and keys --------------------------------------------------------

    def _find(self, event) -> bool:
        point = self.viewer.point_on(event.position(), self.place)
        if point is None:
            return False
        pixel = self.viewer.pixel_size()
        free = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        own = [Spot(s.x, s.y, "point") for s in self.sketch.spots]
        self._aim = snap(*point, [] if free else [*own, *self._spots], pixel, grid=not free)
        self._raw = point
        self._mouse = event.position()
        return True

    def _reach(self) -> float:
        return 8 * self.viewer.pixel_size()

    def _spot_here(self):
        """The sketch's own point under the mouse, after snapping."""
        x, y = self._aim.point
        return next(
            (s.number for s in self.sketch.spots if math.dist((s.x, s.y), (x, y)) < 1e-6), None
        )

    def press(self, event) -> None:
        if not self._find(event):
            return
        if self.tool is None:
            thing = edit.nearest(self.sketch, *self._raw, self._reach())
            self._press = (event.position(), thing)
            return
        self._click()

    def move(self, event) -> None:
        if not self._find(event):
            return
        if self._press and event.buttons() & Qt.MouseButton.LeftButton:
            where, thing = self._press
            if self._drag is None and (event.position() - where).manhattanLength() > DRAG_SLACK:
                if thing is not None and thing[0] != "r":
                    self._drag = (self.sketch, thing, self._raw)
            if self._drag:
                self._drag_to(self._raw)
                return
        self._show()

    def release(self, event) -> None:
        if self.tool is None and self._press is not None:
            _, thing = self._press
            if self._drag is not None:
                before = self._drag[0]
                self._drag = None
                if self.sketch != before:
                    self._undo.append(before)
                    self._redo.clear()
                    self._resolve()
            else:
                more = event.modifiers() & (
                    Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier
                )
                self._pick(thing, bool(more))
            self._press = None
            self.changed.emit()
            self._show()
        elif self.tool == "circle" and len(self._clicks) == 1 and self._find(event):
            if math.dist(self._clicks[0][1], self._aim.point) > 3 * self.viewer.pixel_size():
                self._click()  # dragged out from the centre

    def _pick(self, thing, more) -> None:
        if thing is None:
            if not more:
                self.picked = []
        elif more:
            self.picked = [t for t in self.picked if t != thing] if thing in self.picked else [
                *self.picked, thing
            ]
        else:
            self.picked = [thing]
        self.chosen_rule = None
        self.message, self.clash, self.fixes, self._attempt = "", frozenset(), [], None

    def key(self, event) -> bool:
        key = event.key()
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return False
        if key == Qt.Key.Key_Escape:
            if self._clicks:
                self._stop_drawing()
            elif self.tool:
                self.set_tool(None)
            else:
                self.picked = []
                self.changed.emit()
                self._show()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.done()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_picked()
        elif key == Qt.Key.Key_L:
            self.set_tool("line")
        elif key == Qt.Key.Key_A:
            self.set_tool("arc")
        elif key == Qt.Key.Key_C:
            self.set_tool("circle")
        elif key == Qt.Key.Key_G:
            self.toggle_guide()
        else:
            return False
        return True

    # --- drawing -----------------------------------------------------------------

    def _click(self) -> None:
        number = self._spot_here()
        self._clicks.append((number, self._aim.point))
        if self.tool == "line" and len(self._clicks) == 2:
            (a, a_at), (b, b_at) = self._clicks
            if math.dist(a_at, b_at) < 0.01:
                self._clicks.pop()
                return
            joined = b is not None
            if self._draw(lambda sk: self._line(sk, a, a_at, b, b_at)):
                end = self._last_end
                self._clicks = [] if joined else [(end, self.sketch.where(end))]
            else:
                self._clicks.pop()
        elif self.tool == "arc" and len(self._clicks) == 3:
            (a, a_at), (b, b_at), (_, through) = self._clicks
            if self._draw(lambda sk: self._arc(sk, a, a_at, b, b_at, through)):
                self._clicks = []
            else:
                self._clicks.pop()
        elif self.tool == "circle" and len(self._clicks) == 2:
            (c, c_at), (_, edge_at) = self._clicks
            self._clicks = []
            self._draw(lambda sk: self._circle(sk, c, c_at, math.dist(c_at, edge_at)))
        self.changed.emit()
        self._show()

    def _draw(self, job) -> bool:
        return self._change(job)

    def _point(self, sketch, number, at):
        """An existing point, or a new one here."""
        if number is not None:
            return sketch, number
        sketch, number = edit.add_spot(sketch, *at)
        if self._aim and self._aim.name == "middle of the grid" and at == (0.0, 0.0):
            for kind in ("x", "y"):  # drawn on the middle, so it stays there
                sketch = edit.add_rule(sketch, kind, [f"s{number}"]).sketch
        return sketch, number

    def _line(self, sketch, a, a_at, b, b_at):
        sketch, a = self._point(sketch, a, a_at)
        sketch, b = self._point(sketch, b, b_at)
        sketch, _ = edit.add_line(sketch, a, b, self.guide)
        self._last_end = b
        return sketch

    def _arc(self, sketch, a, a_at, b, b_at, through):
        sketch, a = self._point(sketch, a, a_at)
        sketch, b = self._point(sketch, b, b_at)
        sketch, _ = edit.add_arc(sketch, a, b, through, self.guide)
        return sketch

    def _circle(self, sketch, c, c_at, radius):
        sketch, c = self._point(sketch, c, c_at)
        sketch, _ = edit.add_circle(sketch, c, radius, self.guide)
        return sketch

    def _stop_drawing(self) -> None:
        self._clicks = []
        self.says.emit("", QPointF())
        if self.active:
            self._show()

    # --- dragging ---------------------------------------------------------------

    def _drag_to(self, where) -> None:
        before, thing, start = self._drag
        dx, dy = where[0] - start[0], where[1] - start[1]
        keep = []
        if thing[0] == "s":
            keep = [(thing, where)]
        else:
            piece = before.piece(int(thing[1:]))
            if piece.kind == "circle":
                keep = [(f"r{piece.number}", max(0.01, math.dist(before.where(piece.spots[0]), where)))]
            else:
                for n in piece.spots:
                    x, y = before.where(n)
                    keep.append((f"s{n}", (x + dx, y + dy)))
        try:
            self.sketch = solve(before, keep, look=False).sketch
            self.message = ""
        except DesignError as error:
            self.message = "That's held in place by its rules." if self.solved and thing in self.solved.fixed else str(error)
        self._show()

    # --- showing it --------------------------------------------------------------

    def _show(self) -> None:
        if not self.active:
            return
        sketch, place, solved = self.sketch, self.place, self.solved
        fixed = solved.fixed if solved else frozenset()
        lit = set(self.picked)
        rules = {r.number: r for r in sketch.rules}
        if self.chosen_rule in rules:
            lit |= set(rules[self.chosen_rule].things)
        warn = {t for n in (solved.extra if solved else ()) if n in rules for t in rules[n].things}
        bad = {t for n in self.clash if n in rules for t in rules[n].things}
        groups = {}
        for piece in sketch.pieces:
            thing = f"p{piece.number}"
            colour = (
                PICKED if thing in lit else CLASH if thing in bad else EXTRA if thing in warn
                else GUIDE if piece.guide else FIXED if thing in fixed else FREE
            )
            width = 3 if thing in lit else 1 if piece.guide else 2
            groups.setdefault((colour, width), []).append(_piece_edge(sketch, piece, place))
        drawing = self._drawing_edges()
        shown = [(edges, colour, width) for (colour, width), edges in groups.items()]
        if drawing:
            shown.append((drawing, DRAWING, 2))
        marks = []
        for spot in sketch.spots:
            thing = f"s{spot.number}"
            colour = (
                PICKED if thing in lit else CLASH if thing in bad else EXTRA if thing in warn
                else FIXED if thing in fixed else FREE
            )
            marks.append((*place.point(spot.x, spot.y), colour))
        if self._aim is not None and self.tool:
            marks.append((*place.point(*self._aim.point), "#ffffff"))
        self.viewer.show_sketch(shown, marks)
        self._say_size()

    def _drawing_edges(self) -> list:
        if not self._clicks or self._aim is None or not self.tool:
            return []
        aim, place = self._aim.point, self.place
        points = [at for _, at in self._clicks]
        if self.tool == "line" or self.tool == "arc" and len(points) == 1:
            if math.dist(points[-1], aim) > 1e-6:
                return side_edges(place, [(points[-1], None, aim)])
        elif self.tool == "arc" and len(points) == 2:
            try:
                return side_edges(place, [(points[0], aim, points[1])])
            except Exception:  # in a straight line, so no arc yet
                return side_edges(place, [(points[0], None, points[1])])
        elif self.tool == "circle":
            from build123d import Edge, Plane

            reach = math.dist(points[0], aim)
            if reach > 1e-3:
                flat = Plane(origin=place.point(*points[0]), x_dir=place.across, z_dir=place.out)
                return [Edge.make_circle(reach, flat)]
        return []

    def _say_size(self) -> None:
        if self._aim is None or not self.tool:
            self.says.emit("", QPointF())
            return
        aim = self._aim
        text = f"{aim.x:g}, {aim.y:g}"
        if aim.name and aim.name != GRID:
            text += f"   {aim.name}"
        if self._clicks:
            start = self._clicks[0][1] if self.tool == "circle" else self._clicks[-1][1]
            size = math.dist(start, aim.point)
            text = f"{'radius ' if self.tool == 'circle' else ''}{size:.4g} mm\n{text}"
        self.says.emit(text, self._mouse)


def edit_words(things, sketch) -> str:
    if not things:
        return ""
    words = [describe_thing(t, sketch) for t in things]
    return ", ".join(words[:5]) + (f" and {len(words) - 5} more" if len(words) > 5 else "")


__all__ = ["SketchMode", "describe_rule", "Sketch"]
