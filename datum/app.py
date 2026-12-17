"""Datum's main window."""

import os
import sys
import traceback
from pathlib import Path

# OpenCascade's Linux viewer needs X11, so ask Qt for it even on a Wayland desktop.
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from OCP.TopAbs import TopAbs_FACE
from PySide6.QtCore import QStandardPaths, Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
)

from datum import __version__
from datum.build import Result, export_step, export_stl, flat_shape, hole_outlines
from datum.geometry import edge_info, face_info, face_middle, face_placement
from datum.model import (
    EDGE_STEPS,
    SKETCHES,
    Chamfer,
    Circle,
    DesignError,
    Document,
    Hollow,
    Holes,
    Pocket,
    Pull,
    Rectangle,
    Round,
    Slot,
)
from datum.panel import StepPanel
from datum.rebuild import Rebuilder
from datum.updater_ui import Updater
from datum.viewer import VIEWS, Viewer

HINT = "Left drag: spin   ·   Right drag: slide   ·   Wheel: zoom   ·   Shift+click: pick more"
ENDING = ".datum.json"
Key = QKeySequence.StandardKey
DRAW = ["rectangle", "circle", "slot"]
SHAPE = ["pull", "pocket", "holes", "round", "chamfer", "hollow"]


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

        self.panel = StepPanel()
        self.panel.chosen.connect(self.choose)
        self.panel.edited.connect(self.edit)
        self.panel.delete_asked.connect(self.delete)
        self.panel.repick_asked.connect(self.repick)
        dock = QDockWidget("Steps", self)
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        dock.setWidget(self.panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)

        self.updater = Updater(self)
        self._make_actions()
        self.size_label = QLabel()
        self.face_label = QLabel()
        self.statusBar().addWidget(self.size_label)
        self.statusBar().addWidget(self.face_label)
        self.statusBar().addPermanentWidget(QLabel(HINT))
        self.refresh()

    def _make_actions(self) -> None:
        def action(text, slot, shortcut=None, tip=""):
            made = QAction(text, self)
            made.triggered.connect(lambda _=False: slot())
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
            "rectangle": action(
                "Rectangle", lambda: self.draw(Rectangle), "R", f"Draw a rectangle {where}"
            ),
            "circle": action(
                "Circle", lambda: self.draw(Circle), "C", f"Draw a circle {where}"
            ),
            "slot": action("Slot", lambda: self.draw(Slot), "S", f"Draw a slot {where}"),
            "pull": action("Pull", self.add_pull, "P", "Pull a flat shape out into a solid"),
            "pocket": action("Pocket", self.add_pocket, "K", "Cut a flat shape into the part"),
            "holes": action("Holes", lambda: self.draw(Holes), "H", "Drill one hole or a pattern"),
            "round": action(
                "Round", lambda: self.soften(Round), "F", "Round the picked edges"
            ),
            "chamfer": action(
                "Chamfer", lambda: self.soften(Chamfer), "B", "Cut the picked edges at an angle"
            ),
            "hollow": action(
                "Hollow", self.add_hollow, "W", "Empty the part, open at the picked face"
            ),
            "updates": action("Check for updates...", self.updater.check),
            "about": action("About Datum", self.show_about),
        }
        # Y is the other redo key people expect on Windows; Ctrl+Shift+Z works as well.
        a["redo"].setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        views = [
            action(name, lambda n=name: self.viewer.set_view(n), str(number), f"{name} view")
            for number, name in enumerate(VIEWS, start=1)
        ]

        for title, items in (
            ("File", ["new", "open", "save", "save_as", None, "export", "export_step", None, "quit"]),
            ("Edit", ["undo", "redo"]),
            ("Add", [*DRAW, None, *SHAPE]),
        ):
            menu = self.menuBar().addMenu(title)
            for name in items:
                menu.addAction(a[name]) if name else menu.addSeparator()
        self.menuBar().addMenu("View").addActions(views)
        self.menuBar().addMenu("Help").addActions([a["updates"], a["about"]])

        bar = self.addToolBar("Tools")
        bar.setMovable(False)
        for group in (DRAW, SHAPE, ["undo", "redo"], ["export"]):
            bar.addActions([a[name] for name in group])
            bar.addSeparator()
        bar.addActions(views)

    # --- keeping the screen up to date ------------------------------------

    def refresh(self) -> None:
        """Show the steps now, and the part as soon as it's rebuilt."""
        if self.document.step(self.chosen_id) is None:
            self.chosen_id = None
        if self.document.steps != self._asked_for:
            self._asked_for = self.document.steps
            self.rebuilder.ask(self.document.steps)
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
        if self.document.step(failed_id) is None:  # deleted, and not rebuilt yet
            failed_id, problem = None, ""
        self.panel.show_steps(steps, self.chosen_id, failed_id, problem)
        self.viewer.show_outlines(self._outlines())
        if not self.busy:
            self.size_label.setText(self.size.describe() if self.size else "No solid yet")

        a = self.actions_by_name
        a["undo"].setEnabled(self.document.can_undo)
        a["redo"].setEnabled(self.document.can_redo)
        waiting = bool(self.document.waiting_sketches())
        a["pull"].setEnabled(waiting)
        a["pocket"].setEnabled(waiting and part is not None)
        for name in ("holes", "round", "chamfer", "hollow"):
            a[name].setEnabled(part is not None)
        for name in ("export", "export_step"):
            a[name].setEnabled(part is not None and not self.busy)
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
        flats = [flat_shape(s, places[s.id]) for s in sketches if s.id in places]
        if isinstance(step, Holes) and self.result.part is not None:
            if step.on is None or step.id in places:
                flats += hole_outlines(step, self.result.part, places.get(step.id))
        return flats

    def show_picked(self, shapes) -> None:
        self.picked = shapes
        text = ""
        if len(shapes) == 1:
            info = face_info if shapes[0].ShapeType() == TopAbs_FACE else edge_info
            text = info(shapes[0]).describe()
        elif shapes:
            text = f"{len(shapes)} things picked"
        self.face_label.setText(f"|   {text}" if text else "")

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

    def draw(self, step_type) -> None:
        """Draw on the picked face, or on the ground if nothing is picked."""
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
        try:
            if isinstance(step, EDGE_STEPS):
                settings = {"edges": self._picked_edges()}
            elif isinstance(step, Hollow):
                settings = {"faces": self._picked_openings()}
            else:
                settings = self._picked_place()
                if not settings:
                    raise DesignError("Click a face on the part first.")
            self._must_be_earlier(step, settings)
            self.document.change(step_id, **settings)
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
            self.document.change(step_id, **{name: value})
        except DesignError as error:
            self.statusBar().showMessage(str(error), 8000)
        self.refresh()

    def delete(self, step_id) -> None:
        gone = self.document.delete(step_id)
        self.refresh()
        names = " and ".join(s.title for s in gone)
        self.statusBar().showMessage(f"Deleted {names}. Undo brings it back.", 5000)

    def undo(self) -> None:
        self.document.undo()
        self.refresh()

    def redo(self) -> None:
        self.document.redo()
        self.refresh()

    # --- files ------------------------------------------------------------

    def _use(self, document, path) -> None:
        self.document, self.path, self.chosen_id = document, path, None
        self._asked_for = document.steps
        self.rebuilder.ask(document.steps, new_design=True)
        self._slow.start()
        # Forget the old part now, so nothing can be drawn on one of its faces.
        self.result, self.size, self._shown_part = Result(None), None, None
        self.viewer.show_part(None)
        self._home_when_ready = True
        self.refresh()

    def _ok_to_leave(self) -> bool:
        """Offer to save first. False means stay here."""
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
            self._use(Document(), None)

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
        if self.result.failed_id is None:
            return True
        QMessageBox.warning(
            self, "Datum", "One of the steps has a problem. Fix or delete it, then export."
        )
        return False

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
