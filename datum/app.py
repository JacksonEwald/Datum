"""Datum's main window."""

import math
import os
import sys
import traceback
from pathlib import Path

# OpenCascade's Linux viewer needs X11, so ask Qt for it even on a Wayland desktop.
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from build123d import Compound, Edge
from OCP.TopAbs import TopAbs_FACE, TopAbs_VERTEX
from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QInputDialog,
    QLabel,
    QMainWindow,
    QFrame,
    QMessageBox,
    QScrollArea,
    QStackedWidget,
    QTabWidget,
    QToolTip,
    QWidget,
)

from datum import __version__, solver
from datum.hardware import CORRECTION
from datum.build import (
    GROUND,
    Result,
    export_step,
    export_stl,
    flat_shape,
    guide_sides,
    hole_outlines,
    kit_outlines,
    sketch_sides,
)
from datum.draw import find_spots
from datum.geometry import edge_info, face_info, face_middle, face_placement
from datum.measure import Reading, measure_one, measure_two
from datum.model import (
    CAN_COPY,
    EDGE_STEPS,
    SKETCHES,
    Chamfer,
    Circle,
    DesignError,
    Document,
    GuideLine,
    Hollow,
    Holes,
    KitPart,
    Mirror,
    Outline,
    Pocket,
    Polygon,
    Pull,
    Rectangle,
    Repeat,
    Round,
    Sketch,
    Slot,
    in_words,
    left_out,
    plain_number,
    usable,
)
from datum.panel import MEASURE_HINT, StepPanel
from datum.rebuild import Rebuilder
from datum.sizes_panel import SizesPanel
from datum.sketch_mode import SketchMode
from datum.sketch_panel import SketchPanel
from datum.sketcher import Sketcher
from datum.updater_ui import Updater
from datum.viewer import VIEWS, Viewer

HINT = "Left drag: spin   ·   Right drag: slide   ·   Wheel: zoom   ·   Shift+click: pick more"
MEASURE_KEYS = "Measuring   ·   Click one thing, or two to measure between them   ·   Esc: stop"
ENDING = ".datum.json"
Key = QKeySequence.StandardKey
DRAW = ["sketch", "rectangle", "circle", "slot", "polygon", "line", "arc", "guide"]
SHAPE = ["pull", "pocket", "holes", "kitpart", "round", "chamfer", "hollow", "repeat", "mirror"]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1280, int(screen.width() * 0.9)), min(800, int(screen.height() * 0.85)))

        self.document = Document()
        self.rebuilder = Rebuilder(self)
        self.rebuilder.ready.connect(self._show_result)
        self.result = Result(None)
        self.size = None
        self.picked = []
        self._home_when_ready = False
        self._asked_for = None
        # Quick rebuilds shouldn't flash a message.
        self._slow = QTimer(self, singleShot=True, interval=250)
        self._slow.timeout.connect(lambda: self.size_label.setText("Working..."))
        self.path = None
        self.chosen_id = None
        self._shown_part = None
        self._folder = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )

        self.viewer = Viewer(self)
        self.setCentralWidget(self.viewer)
        self.viewer.picked.connect(self.show_picked)
        self.viewer.measure_done.connect(self.stop_measuring)

        self.panel = StepPanel()
        self.panel.chosen.connect(self.choose)
        self.panel.edited.connect(self.edit)
        self.panel.typed.connect(self.type_size)
        self.panel.moved.connect(self.move_step)
        self.panel.delete_asked.connect(self.delete)
        self.panel.repick_asked.connect(self.repick)
        self.panel.to_sketch_asked.connect(self.to_sketch)
        self.sizes = SizesPanel(self.panel.size_names)
        self.sizes.added.connect(self.add_size)
        self.sizes.changed.connect(self.change_size)
        self.sizes.renamed.connect(self.rename_size)
        self.sizes.delete_asked.connect(self.delete_size)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.panel, "Steps")
        self.tabs.addTab(self.sizes, "Named sizes")
        dock = QDockWidget(self)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        dock.setTitleBarWidget(QWidget())  # the tabs already say what it is
        self.sketch_panel = SketchPanel(self.panel.size_names)
        self.side = QStackedWidget()
        self.side.addWidget(self.tabs)
        # On a small screen the sketch panel scrolls, so it never makes the window taller.
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.sketch_panel)
        for part in (self.sketch_panel, scroll.viewport()):
            part.setAutoFillBackground(False)  # the same colour as the dock around it
        self.side.addWidget(scroll)
        self._sketch_side = scroll
        dock.setWidget(self.side)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)

        self.updater = Updater(self)
        self.sketcher = Sketcher(self.viewer)
        self.sketcher.finished.connect(self.add_drawing)
        self.sketcher.changed.connect(self._show_drawing)
        self.sketcher.says.connect(self._show_size)
        self.sketch_mode = SketchMode(self.viewer)
        self.sketch_mode.changed.connect(self._show_sketch_mode)
        self.sketch_mode.says.connect(self._show_size)
        self.sketch_mode.finished.connect(self.keep_sketch)
        self.sketch_mode.cancelled.connect(self._sketch_closed)
        sp, mode = self.sketch_panel, self.sketch_mode
        sp.tool_asked.connect(mode.set_tool)
        sp.guide_asked.connect(mode.toggle_guide)
        sp.rule_asked.connect(self._add_rule)
        sp.delete_asked.connect(mode.delete_picked)
        sp.done_asked.connect(mode.done)
        sp.cancel_asked.connect(self.cancel_sketch)
        sp.take_out_asked.connect(mode.take_out)
        sp.repeat_asked.connect(mode.take_out_repeat)
        sp.rules.typed.connect(mode.type_value)
        sp.rules.chosen.connect(mode.choose_rule)
        sp.rules.delete_asked.connect(mode.delete_rule)
        self._sketch_id = None  # the step being changed, or None for a new sketch
        solver.start()  # its own process, so a crash in it can't close Datum
        self._drawing_on = {}
        self._fine_while_drawing = [self.draw_line, self.draw_arc, self.undo]
        self._fine_while_measuring = [
            self.toggle_measure, self.undo, self.redo, self.save, self.save_as,
            self.export, self.export_exact,
        ]
        self._make_actions()
        self.size_label = QLabel()
        self.face_label = QLabel()
        self.statusBar().addWidget(self.size_label)
        self.statusBar().addWidget(self.face_label)
        self.hint = QLabel(HINT)
        self.statusBar().addPermanentWidget(self.hint)
        self.refresh()

    def _make_actions(self) -> None:
        def run(slot):
            # Views work while drawing. Anything else ends the drawing first.
            if slot not in self._fine_while_drawing:
                self.sketcher.stop()
            if slot not in self._fine_while_measuring:
                self.stop_measuring()
            slot()

        def action(text, slot, shortcut=None, tip=""):
            made = QAction(text, self)
            made.triggered.connect(lambda _=False: run(slot))
            if shortcut is not None:
                made.setShortcut(QKeySequence(shortcut))
            keys = made.shortcut().toString()
            made.setToolTip((tip or text.rstrip(".")) + (f" ({keys})" if keys else ""))
            return made

        where = "on the ground, or on the picked face"
        self.actions_by_name = a = {
            "new": action("New", self.new, Key.New),
            "open": action("Open...", self.open, Key.Open),
            "save": action("Save", self.save, Key.Save),
            "save_as": action("Save as...", self.save_as, "Ctrl+Shift+S"),
            "export": action("Export STL...", self.export, "Ctrl+E", "Save for 3D printing"),
            "export_step": action(
                "Export STEP...",
                self.export_exact,
                "Ctrl+Shift+E",
                "Save the exact shape for machine shops and other CAD programs",
            ),
            "quit": action("Quit", self.close, "Ctrl+Q"),
            "undo": action("Undo", self.undo, Key.Undo),
            "redo": action("Redo", self.redo, Key.Redo),
            "sketch": action(
                "Sketch", self.start_sketch, "Q",
                f"Draw lines, arcs and circles held together by rules, {where}",
            ),
            "rectangle": action(
                "Rectangle", lambda: self.start_drawing(Rectangle), "R", f"Draw a rectangle {where}"
            ),
            "circle": action(
                "Circle", lambda: self.start_drawing(Circle), "C", f"Draw a circle {where}"
            ),
            "slot": action(
                "Slot", lambda: self.start_drawing(Slot), "S", f"Draw a slot {where}"
            ),
            "polygon": action(
                "Polygon", lambda: self.start_drawing(Polygon), "G", f"Draw a polygon {where}"
            ),
            "line": action("Line", self.draw_line, "L", f"Draw lines into a shape {where}"),
            "arc": action("Arc", self.draw_arc, "A", "Draw an arc as the next side of a shape"),
            "guide": action(
                "Guide",
                lambda: self.start_drawing(GuideLine),
                "D",
                "Draw a line to snap to, which never becomes part of the solid",
            ),
            "pull": action("Pull", self.add_pull, "P", "Pull a flat shape out into a solid"),
            "pocket": action("Pocket", self.add_pocket, "K", "Cut a flat shape into the part"),
            "holes": action("Holes", lambda: self.put(Holes), "H", "Drill one hole or a pattern"),
            "kitpart": action(
                "Kit part", lambda: self.put(KitPart), "J",
                "Cut the screw holes and openings for a part from my electronics kit",
            ),
            "round": action(
                "Round", lambda: self.soften(Round), "F", "Round the picked edges"
            ),
            "chamfer": action(
                "Chamfer", lambda: self.soften(Chamfer), "B", "Cut the picked edges at an angle"
            ),
            "hollow": action(
                "Hollow", self.add_hollow, "W", "Empty the part, open at the picked face"
            ),
            "repeat": action(
                "Repeat", self.add_repeat, "E", "Copy a step in rows or around a circle"
            ),
            "mirror": action("Mirror", self.add_mirror, "M", "Make the other half"),
            "measure": action(
                "Measure", self.toggle_measure, "T", "Measure points, edges, holes and walls"
            ),
            "size": action(
                "Named size", self.new_size, "N", "Name a size to use in more than one place"
            ),
            "correction": action(
                "Printer correction...",
                self.ask_correction,
                tip="Make every hole bigger, because printed holes come out a little small",
            ),
            "updates": action("Check for updates...", self.updater.check),
            "about": action("About Datum", self.show_about),
        }
        # Y is the other redo key people expect on Windows; Ctrl+Shift+Z works as well.
        a["redo"].setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        slots = [lambda n=name: self.viewer.set_view(n) for name in VIEWS]
        self._fine_while_drawing += slots
        self._fine_while_measuring += slots
        a["measure"].setCheckable(True)
        views = [
            action(name, slot, str(number), f"{name} view")
            for number, (name, slot) in enumerate(zip(VIEWS, slots), start=1)
        ]

        for title, items in (
            ("File", ["new", "open", "save", "save_as", None, "export", "export_step", None, "quit"]),
            ("Edit", ["undo", "redo", None, "correction"]),
            ("Add", [*DRAW, None, *SHAPE, None, "size"]),
        ):
            menu = self.menuBar().addMenu(title)
            for name in items:
                menu.addAction(a[name]) if name else menu.addSeparator()
        looking = self.menuBar().addMenu("View")
        looking.addActions(views)
        looking.addSeparator()
        looking.addAction(a["measure"])
        self.menuBar().addMenu("Help").addActions([a["updates"], a["about"]])

        bar = self.addToolBar("Tools")
        bar.setMovable(False)
        for group in (DRAW, ["undo", "redo"], ["measure"], ["export"]):
            bar.addActions([a[name] for name in group])
            bar.addSeparator()
        for name in DRAW:
            a[name].setCheckable(True)
        self.addToolBarBreak()
        second = self.addToolBar("Shape")
        second.setMovable(False)
        second.addActions([a[name] for name in SHAPE])
        second.addSeparator()
        second.addActions(views)

    # --- keeping the screen up to date ------------------------------------

    def refresh(self) -> None:
        """Show the steps now, and the part as soon as it's rebuilt."""
        if self.document.step(self.chosen_id) is None:
            self.chosen_id = None
        steps = usable(self.document.steps)
        if steps != self._asked_for:  # a new name doesn't change the part
            self._asked_for = steps
            self.rebuilder.ask(steps)
            self._slow.start()
        self._show_design()

    def _show_result(self, result, size) -> None:
        self._slow.start() if self.busy else self._slow.stop()
        self.result, self.size = result, size
        part = result.part
        if part is not self._shown_part:
            self.viewer.show_part(part)
            self._shown_part = part
        if self._home_when_ready:
            self._home_when_ready = False
            self.viewer.set_view("Home")
        self._show_design()

    @property
    def busy(self) -> bool:
        return self.rebuilder.busy

    def _show_design(self) -> None:
        steps, part = self.document.steps, self.result.part
        failed_id, problem = self.result.failed_id, self.result.problem
        out = left_out(steps)
        if self.document.step(failed_id) is None or failed_id in out:
            failed_id, problem = None, ""  # deleted or switched off, and not rebuilt yet
        self.panel.show_steps(
            steps, self.chosen_id, failed_id, problem,
            [step_id for step_id, behind in out.items() if behind],
            self.document.explain_left_out(),
        )
        self.sizes.show_sizes(self.document, self.panel.problem.text())
        self.viewer.show_outlines(self._outlines(), self._guides())
        if not self.busy:
            self.size_label.setText(self.size.describe() if self.size else "No solid yet")

        a = self.actions_by_name
        for act in a.values():
            act.setEnabled(True)  # then switched off below where they can't be used
        a["undo"].setEnabled(self.document.can_undo or self.sketcher.active)
        a["redo"].setEnabled(self.document.can_redo)
        waiting = bool(self.document.waiting_sketches())
        a["pull"].setEnabled(waiting)
        a["pocket"].setEnabled(waiting and part is not None)
        for name in ("holes", "kitpart", "round", "chamfer", "hollow", "repeat", "mirror", "measure"):
            a[name].setEnabled(part is not None)
        for name in ("export", "export_step"):
            a[name].setEnabled(part is not None and not self.busy)
        if self.sketch_mode.active:  # only the views, and undo inside the sketch
            for key, act in a.items():
                act.setEnabled(key in ("undo", "redo", "quit"))
            a["sketch"].setChecked(True)
            a["undo"].setEnabled(self.sketch_mode.edited)
        name = self.path.name.removesuffix(ENDING) if self.path else "New design"
        self.setWindowTitle(f"{name}[*] - Datum {__version__}")
        self.setWindowModified(self.document.changed)

    def _outlines(self) -> list:
        """Sketches waiting to be pulled, plus whatever the chosen step draws."""
        waiting, places = self.document.waiting_sketches(), self.result.places
        step = self.document.step(self.chosen_id)
        sketches = list(waiting)
        if isinstance(step, SKETCHES) and step not in waiting:
            sketches.append(step)
        # One that isn't placed yet shows up when the rebuild finishes.
        flats = []
        for s in sketches:
            if s.id not in places or s.id == self._sketch_id and self.sketch_mode.active:
                continue
            try:
                flats.append(flat_shape(s, places[s.id]))
            except DesignError:  # a sketch that doesn't join up: show its lines
                flats.append(Compound([edge for _, edge in sketch_sides(s, places[s.id])]))
        if isinstance(step, Holes) and self.result.part is not None:
            if step.on is None or step.id in places:
                flats += hole_outlines(step, self.result.part, places.get(step.id))
        if isinstance(step, KitPart) and self.result.part is not None:
            if step.on is None or step.id in places:
                flats += kit_outlines(step, self.result.part, places.get(step.id))
        return flats

    def _guides(self) -> list:
        places = self.result.places
        found = []
        for step in self.document.steps:
            if step.id not in places or step.id == self.chosen_id and step.kind != "line":
                continue
            if isinstance(step, Sketch):
                if step.id != self._sketch_id or not self.sketch_mode.active:
                    found += guide_sides(step, places[step.id])
            elif isinstance(step, GuideLine):
                ends = (places[step.id].point(*spot) for spot in step.ends())
                found.append(Edge.make_line(*ends))
            elif getattr(step, "guide", False):
                found += [edge for _, edge in sketch_sides(step, places[step.id])]
        return found

    def show_picked(self, shapes) -> None:
        self.picked = shapes
        if self.viewer.measuring:
            self._show_reading()
            return
        text = ""
        if len(shapes) == 1:
            info = face_info if shapes[0].ShapeType() == TopAbs_FACE else edge_info
            text = info(shapes[0]).describe()
        elif shapes:
            text = f"{len(shapes)} things picked"
        self.face_label.setText(f"|   {text}" if text else "")

    # --- measuring --------------------------------------------------------

    def toggle_measure(self) -> None:
        if self.viewer.measuring:
            self.stop_measuring()
            return
        self.viewer.measure(True)
        self.actions_by_name["measure"].setChecked(True)
        self.hint.setText(MEASURE_KEYS)

    def stop_measuring(self) -> None:
        self.actions_by_name["measure"].setChecked(False)
        if self.viewer.measuring:
            # Keep a picked face or edge for the next tool. Nothing else uses corners.
            kept = [s for s in self.picked if s.ShapeType() != TopAbs_VERTEX]
            keep = bool(kept) and len(kept) == len(self.picked)
            self.viewer.measure(False, keep)
            self.panel.show_reading(None)
            self.hint.setText(HINT)
            if keep:
                self.show_picked(kept)

    def _show_reading(self) -> None:
        """What the picked things measure, beside the steps and drawn on the part."""
        self.face_label.setText("")
        reading = Reading("Measure", (), None)
        try:
            if len(self.picked) == 1:
                whole = self.result.part.wrapped
                reading = measure_one(self.picked[0], whole, self.viewer.spot)
            elif self.picked:
                reading = measure_two(*self.picked[:2])
        except DesignError as error:
            self._tell(str(error))
        except Exception:  # OpenCascade gave up on these two
            self._tell("Datum couldn't measure that. Try clicking something beside it.")
        if not reading.rows:
            self.panel.show_reading(Reading(MEASURE_HINT, ()))
        else:
            self.panel.show_reading(reading)
        ends = reading.line
        line = [Edge.make_line(*ends)] if ends and math.dist(*ends) > 1e-6 else []
        self.viewer.show_preview(line, reading.marks, through=True)

    def _picked_faces(self) -> list:
        return [shape for shape in self.picked if shape.ShapeType() == TopAbs_FACE]

    def _tell(self, message) -> None:
        self.statusBar().showMessage(message, 8000)

    # --- changing the design ----------------------------------------------

    def choose(self, step_id) -> None:
        self.chosen_id = step_id
        self.refresh()

    def add(self, step_type, **settings) -> None:
        try:
            self.chosen_id = self.document.add(step_type, **settings).id
        except DesignError as error:
            self._tell(str(error))
        self.refresh()

    def start_drawing(self, step_type, curved=False) -> None:
        """Draw with the mouse on the picked face, or on the ground if nothing is picked."""
        try:
            self._drawing_on = self._picked_place()
        except DesignError as error:
            self._tell(str(error))
            self._show_drawing()
            return
        shape = self.result.part.wrapped if self.result.part is not None else None
        place = face_placement(self._picked_faces()[0]) if self._drawing_on else GROUND
        spots = find_spots(place, self.document.steps, self.result.places, shape)
        self.viewer.look_at(place)
        self.sketcher.start(step_type, place, spots, curved)

    # --- sketches held together by rules --------------------------------------

    def start_sketch(self, step_id=None) -> None:
        """A new sketch on the picked face or the ground, or change an existing one."""
        step = self.document.step(step_id)
        try:
            if step is not None:
                place = self.result.places.get(step.id)
                if place is None:
                    raise DesignError("Wait for the part to finish rebuilding, then try again.")
                on, sketch = {}, step
            else:
                on = self._picked_place()
                place = face_placement(self._picked_faces()[0]) if on else GROUND
                sketch = Sketch(id=0, on=on.get("on"))
        except DesignError as error:
            self._tell(str(error))
            self._show_design()
            return
        self._sketch_id = step_id
        others = [s for s in self.document.steps if s.id != step_id]
        shape = self.result.part.wrapped if self.result.part is not None else None
        spots = find_spots(place, others, self.result.places, shape)
        self.side.setCurrentWidget(self._sketch_side)
        self.viewer.look_at(place)
        self.sketch_mode.start(sketch, place, spots, self.document.values)
        self.refresh()

    def keep_sketch(self, sketch) -> None:
        step_id = self._sketch_id
        try:
            if not sketch.pieces:
                if step_id is not None:
                    raise DesignError("The sketch is empty now. Delete its step instead.")
            elif step_id is None:
                fields = {"spots": sketch.spots, "pieces": sketch.pieces, "rules": sketch.rules,
                          "sums": sketch.sums, "on": sketch.on}
                self.chosen_id = self.document.add(Sketch, **fields).id
            else:
                self.document.replace_sketch(step_id, sketch)
                self.chosen_id = step_id
        except DesignError as error:
            self._tell(str(error))
        self._sketch_closed()

    def cancel_sketch(self) -> None:
        if self.sketch_mode.active:
            self.sketch_mode.cancel()

    def _sketch_closed(self) -> None:
        self._sketch_id = None
        self.side.setCurrentWidget(self.tabs)
        self.hint.setText(HINT)
        self.actions_by_name["sketch"].setChecked(False)
        self.refresh()

    def _show_sketch_mode(self) -> None:
        mode = self.sketch_mode
        self.sketch_panel.show_mode(mode)
        self.hint.setText(mode.hint)
        self.actions_by_name["undo"].setEnabled(mode.edited)
        self.actions_by_name["redo"].setEnabled(bool(mode._redo))

    def _add_rule(self, kind) -> None:
        self.sketch_mode.add_rule(kind)
        if self.sketch_mode.chosen_rule is not None and not self.sketch_mode.message:
            self.sketch_panel.rules.edit_size(self.sketch_mode.chosen_rule)

    def draw_line(self) -> None:
        self._draw_side(curved=False)

    def draw_arc(self) -> None:
        self._draw_side(curved=True)

    def _draw_side(self, curved) -> None:
        if self.sketcher.outline is not None:
            self.sketcher.bend(curved)
        else:
            self.sketcher.stop()
            self.start_drawing(Outline, curved)

    def add_drawing(self, step_type, sizes) -> None:
        """Keep what was just drawn, ready for typing its exact size."""
        settings = {**self._drawing_on, **sizes}
        if step_type is Outline and self._drawing_on:
            settings |= {"x": 0.0, "y": 0.0}  # its corners already say where it is
        if step_type is GuideLine and not sizes and self._drawing_on:
            settings |= {"x": settings["x"] - 20, "x2": settings["x"] + 20, "y2": settings["y"]}
        self.add(step_type, **settings)
        self.panel.focus_first()

    def _show_drawing(self) -> None:
        a, drawing = self.actions_by_name, self.sketcher
        curved = drawing.outline is not None and drawing.outline.curved
        now = {
            Rectangle: "rectangle", Circle: "circle", Slot: "slot", Polygon: "polygon",
            GuideLine: "guide", Outline: "arc" if curved else "line",
        }.get(drawing.kind)
        for name in DRAW:
            a[name].setChecked(name == now)
        a["undo"].setEnabled(self.document.can_undo or drawing.active)
        self.hint.setText(drawing.hint if drawing.active else HINT)

    def _show_size(self, text, where) -> None:
        if text:
            spot = self.viewer.mapToGlobal(where).toPoint()
            QToolTip.showText(spot, text, self.viewer)
        else:
            QToolTip.hideText()

    def put(self, step_type) -> None:
        """Add a step to the picked face, or the normal place if nothing is picked."""
        try:
            self.add(step_type, **self._picked_place())
        except DesignError as error:
            self._tell(str(error))

    def _picked_place(self) -> dict:
        faces = self._picked_faces()
        if not faces:
            return {}
        if len(faces) > 1:
            raise DesignError("Pick just one face to draw on.")
        place = face_placement(faces[0])
        x, y = place.position(face_middle(faces[0]))
        return {
            "on": self.result.body.face_ref(faces[0]),
            "x": round(x, 2) + 0.0,
            "y": round(y, 2) + 0.0,
        }

    def _use_sketch(self, step_type) -> None:
        waiting = self.document.waiting_sketches()
        if not waiting:
            return
        chosen = next((s for s in waiting if s.id == self.chosen_id), waiting[-1])
        self.add(step_type, sketch=chosen.id)

    def add_pull(self) -> None:
        self._use_sketch(Pull)

    def add_pocket(self) -> None:
        self._use_sketch(Pocket)

    def _step_to_copy(self):
        """The chosen step if it can be copied, or else the newest one that can."""
        able = [
            s
            for s in self.document.steps
            if isinstance(s, CAN_COPY)
            and not (isinstance(s, Mirror) and s.what == "part")
            and s.id not in left_out(self.document.steps)
        ]
        if not able:
            raise DesignError("There's nothing to copy yet. Add a pull, pocket or holes first.")
        chosen = [
            s for s in able if self.chosen_id in (s.id, getattr(s, "sketch", None))
        ]
        return (chosen or able)[-1]

    def add_repeat(self) -> None:
        try:
            self.add(Repeat, target=self._step_to_copy().id)
        except DesignError as error:
            self._tell(str(error))

    def add_mirror(self) -> None:
        try:
            target = self._step_to_copy()
        except DesignError as error:
            self._tell(str(error))
            return
        # Mirroring the first solid means making the other half of everything.
        out = left_out(self.document.steps)
        first = next((s for s in self.document.steps if isinstance(s, Pull) and s.id not in out), None)
        self.add(Mirror, target=target.id, what="part" if target is first else "step")

    def _picked_edges(self) -> tuple:
        if not self.picked:
            raise DesignError(
                "Click an edge first. Shift+click picks more, and a face picks all its edges."
            )
        return self.result.body.edge_refs(self.picked)

    def _picked_openings(self) -> tuple:
        faces = self._picked_faces()
        if not faces:
            raise DesignError("Click the face that should be open first, then Hollow.")
        return tuple(dict.fromkeys(self.result.body.face_ref(face) for face in faces))

    def soften(self, step_type) -> None:
        try:
            self.add(step_type, edges=self._picked_edges())
        except DesignError as error:
            self._tell(str(error))

    def add_hollow(self) -> None:
        try:
            self.add(Hollow, faces=self._picked_openings())
        except DesignError as error:
            self._tell(str(error))

    def repick(self, step_id) -> None:
        """Make a step use what's picked now."""
        step = self.document.step(step_id)
        if isinstance(step, Sketch):
            self.start_sketch(step_id)
            return
        try:
            if isinstance(step, EDGE_STEPS):
                settings = {"edges": self._picked_edges()}
            elif isinstance(step, Hollow):
                settings = {"faces": self._picked_openings()}
            else:
                settings = self._picked_place()
                if not settings:
                    raise DesignError("Click a face on the part first.")
                settings |= step.centred_on(settings["x"], settings["y"])
            self._must_be_earlier(step, settings)
            self.document.change(step_id, **settings)
        except DesignError as error:
            self._tell(str(error))
        self.refresh()

    def to_sketch(self, step_id) -> None:
        """Turn an older shape into a sketch with rules. Undo turns it back."""
        try:
            self.document.to_sketch(step_id)
            self._tell("It's a sketch now. Undo turns it back.")
        except DesignError as error:
            self._tell(str(error))
        self.refresh()

    def _must_be_earlier(self, step, settings) -> None:
        """A step can't use a face that only exists because of it or a later step."""
        place = self.document.steps.index(step)
        later = {s.id for s in self.document.steps[place:]}
        refs = [settings["on"]] if "on" in settings else next(iter(settings.values()))
        if any(ref.made_by() & later for ref in refs):
            raise DesignError("That was made by a later step, so this one can't use it.")

    def edit(self, step_id, name, value) -> None:
        try:
            if name == "name":
                self.document.rename(step_id, value)
            else:
                self.document.change(step_id, **{name: value})
        except DesignError as error:
            self.statusBar().showMessage(str(error), 8000)
        self.refresh()

    def type_size(self, step_id, setting, text) -> None:
        """A number or a sum, from one of a step's size boxes."""
        why = ""
        try:
            self.document.type_size(step_id, setting, text)
        except DesignError as error:
            why = str(error)
        self.refresh()
        if why:
            self.panel.refuse(setting, why)

    # --- named sizes ------------------------------------------------------

    def new_size(self) -> None:
        self.tabs.setCurrentWidget(self.sizes)
        self.sizes.ready_to_add()

    def _sizes_do(self, job):
        """Change the named sizes, or say why not. Returns whether it worked."""
        try:
            job()
        except DesignError as error:
            self.refresh()
            self.sizes.refuse(str(error))
            return False
        self.sizes.refuse("")
        self.refresh()
        return True

    def add_size(self, text) -> None:
        def job():
            name, equals, size = text.partition("=")
            if not equals or not size.strip():
                raise DesignError("Type a name, then =, then its size: wall_thickness = 3")
            self.sizes.chosen = self.document.add_size(name, size)

        if self._sizes_do(job):
            self.sizes.ready_to_add()

    def change_size(self, name, text) -> bool:
        return self._sizes_do(lambda: self.document.change_size(name, text))

    def rename_size(self, name, new_name) -> None:
        def job():
            self.sizes.chosen = self.document.rename_size(name, new_name)

        self._sizes_do(job)

    def delete_size(self, name) -> None:
        users = self.document.users_of(name)
        if users:
            size = self.document.size(name)
            answer = QMessageBox.question(
                self, "Datum",
                f"{name} is used by {in_words(users)}.\n\nDelete it, and keep "
                f"{plain_number(size.value)} in its place? The part stays the same.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        if self._sizes_do(lambda: self.document.delete_size(name)):
            self._tell(f"Deleted {name}. Undo brings it back.")

    def move_step(self, step_id, place) -> None:
        try:
            self.document.move(step_id, place)
            self.chosen_id = step_id
        except DesignError as error:
            self._tell(str(error))
        self.refresh()

    def delete(self, step_id) -> None:
        gone = self.document.delete(step_id)
        self.refresh()
        names = " and ".join(s.called for s in gone)
        self.statusBar().showMessage(f"Deleted {names}. Undo brings it back.", 5000)

    def undo(self) -> None:
        if self.sketch_mode.active:
            self.sketch_mode.undo()
            return
        if self.sketcher.active:
            self.sketcher.take_back()
            return
        self.document.undo()
        self.refresh()

    def redo(self) -> None:
        if self.sketch_mode.active:
            self.sketch_mode.redo()
            return
        self.document.redo()
        self.refresh()

    # --- files ------------------------------------------------------------

    def _use(self, document, path) -> None:
        self.sketcher.stop()
        self.stop_measuring()
        self.statusBar().clearMessage()  # about the last design, not this one
        self.sizes.refuse("")
        self.document, self.path, self.chosen_id = document, path, None
        self._asked_for = usable(document.steps)
        self.rebuilder.ask(self._asked_for, new_design=True)
        self._slow.start()
        # Forget the old part now, so nothing can be drawn on one of its faces.
        self.result, self.size, self._shown_part = Result(None), None, None
        self.viewer.show_part(None)
        self._home_when_ready = True
        self.refresh()

    def _ok_to_leave(self) -> bool:
        """Offer to save first. False means stay here."""
        if self.sketch_mode.active:
            if self.sketch_mode.edited and QMessageBox.question(
                self, "Datum", "You're still drawing a sketch. Leave without keeping it?"
            ) != QMessageBox.StandardButton.Yes:
                return False
            self.cancel_sketch()
        if not self.document.changed:
            return True
        Button = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self,
            "Datum",
            "Save your changes first?",
            Button.Save | Button.Discard | Button.Cancel,
            Button.Save,
        )
        if answer == Button.Save:
            return self.save()
        return answer == Button.Discard

    def _ask_path(self, title, ending, kind) -> Path | None:
        name = self.path.name.removesuffix(ENDING) if self.path else "My part"
        start = str(Path(self._folder) / (name + ending))
        text, _ = QFileDialog.getSaveFileName(self, title, start, f"{kind} (*{ending})")
        if not text:
            return None
        path = Path(text)
        if path.name.lower().endswith(ending):
            return path
        path = path.with_name(path.name.removesuffix(".json") + ending)
        # The dialog only asked about the name as typed, not the finished one.
        if path.exists() and QMessageBox.question(
            self, "Datum", f"{path.name} already exists. Replace it?"
        ) != QMessageBox.StandardButton.Yes:
            return None
        return path

    def _try(self, what, job) -> bool:
        try:
            job()
            return True
        except (DesignError, OSError) as error:
            reason = getattr(error, "strerror", None) or error
            QMessageBox.warning(self, "Datum", f"{what}\n\n{reason}")
            return False

    def new(self) -> None:
        if self._ok_to_leave():
            # The printer is the same, so a new design keeps the correction.
            self._use(Document(correction=self.document.correction), None)

    def ask_correction(self) -> None:
        low, high = CORRECTION
        value, ok = QInputDialog.getDouble(
            self,
            "Printer correction",
            "Printed holes usually come out a little small. Make every hole in this\n"
            "design bigger by (mm). Print the hole test plate and measure it to find out.",
            self.document.correction, low, high, 2,
        )
        if ok:
            self.set_correction(value)

    def set_correction(self, value) -> bool:
        def job():
            self.document.set_correction(value)

        if not self._try("Couldn't change the printer correction.", job):
            return False
        self.refresh()
        self.statusBar().showMessage(f"Every hole is now {value:+g} mm bigger. Undo takes it back.")
        return True

    def open(self) -> None:
        if not self._ok_to_leave():
            return
        text, _ = QFileDialog.getOpenFileName(
            self, "Open a design", self._folder, f"Datum designs (*{ENDING})"
        )
        if text:
            self.open_from(Path(text))

    def open_from(self, path) -> bool:
        def job():
            self._use(Document.open(path), path)
            self._folder = str(path.parent)

        return self._try(f"Couldn't open {path.name}.", job)

    def save(self) -> bool:
        return self.save_to(self.path) if self.path else self.save_as()

    def save_as(self) -> bool:
        path = self._ask_path("Save this design", ENDING, "Datum designs")
        return self.save_to(path) if path else False

    def save_to(self, path) -> bool:
        def job():
            self.document.save(path)
            self.path, self._folder = path, str(path.parent)
            self.refresh()
            self.statusBar().showMessage(f"Saved {path}", 5000)

        return self._try(f"Couldn't save {path.name}.", job)

    def _can_export(self) -> bool:
        if self.result.failed_id is not None or self.document.left_out_for_good():
            QMessageBox.warning(
                self, "Datum", "One of the steps has a problem. Fix or delete it, then export."
            )
            return False
        missing = self.document.explain_left_out()
        if not missing:
            return True
        box = QMessageBox(QMessageBox.Icon.Question, "Datum", "", parent=self)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("\n\n".join([*missing, "Export the part without them?"]))
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        return box.exec() == QMessageBox.StandardButton.Yes

    def export(self) -> None:
        if self._can_export():
            path = self._ask_path("Save for 3D printing", ".stl", "STL files")
            if path:
                self.export_to(path)

    def export_exact(self) -> None:
        if self._can_export():
            path = self._ask_path("Save the exact shape", ".step", "STEP files")
            if path:
                self.export_to(path, export_step)

    def export_to(self, path, write=export_stl) -> bool:
        def job():
            write(self.result.part, path)
            self._folder = str(path.parent)
            self.statusBar().showMessage(f"Saved {path}. It's in millimetres.", 8000)

        return self._try(f"Couldn't save {path.name}.", job)

    def closeEvent(self, event) -> None:
        if self._ok_to_leave():
            self.updater.stop()
            self.rebuilder.stop()
            solver.stop()
            event.accept()
        else:
            event.ignore()

    def show_about(self) -> None:
        QMessageBox.information(
            self,
            "About Datum",
            f"Datum {__version__}\nMade by Jackson Ewald\n\n"
            "Free and open source under the MIT licence. It's built with Open CASCADE, Qt and "
            "other free software: see THIRD-PARTY-LICENSES.txt in Datum's folder.\n\n"
            f"{self.viewer.graphics_info()}",
        )


def show_crash(kind, error, trace) -> None:
    """An unexpected mistake shows a message instead of vanishing silently."""
    text = "".join(traceback.format_exception(kind, error, trace))
    if sys.stderr:
        sys.stderr.write(text)
    box = QMessageBox(QMessageBox.Icon.Warning, "Datum", "Something went wrong in Datum.")
    box.setInformativeText("Your design is still open. Save it, then restart Datum.")
    box.setDetailedText(text)
    box.exec()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Datum")
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("icon.png"))))
    testing = "--selftest" in sys.argv
    if testing:
        from datum.selftest import start_log

        start_log(sys.argv[sys.argv.index("--selftest") + 1])
    else:
        sys.excepthook = show_crash
    try:
        window = MainWindow()
    except Exception:
        if testing:
            raise
        QMessageBox.critical(
            None,
            "Datum",
            "The 3D view couldn't start on this computer.\n\n" + traceback.format_exc(),
        )
        return 1
    window.show()

    if testing:
        from datum.selftest import run

        failed = run(app, window, sys.argv[sys.argv.index("--selftest") + 1])
        window.rebuilder.stop()
        return failed
    return app.exec()
