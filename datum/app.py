"""Datum's main window."""

import os
import sys
import traceback
from pathlib import Path

# OpenCascade's Linux viewer needs X11, so ask Qt for it even on a Wayland desktop.
if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

from PySide6.QtCore import QStandardPaths, Qt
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
from datum.build import Builder, export_stl, flat_shape, hole_outlines, measure
from datum.geometry import face_info
from datum.model import SKETCHES, Circle, DesignError, Document, Holes, Pull, Rectangle
from datum.panel import StepPanel
from datum.updater_ui import Updater
from datum.viewer import VIEWS, Viewer

HINT = "Left drag: spin   ·   Right drag: slide   ·   Wheel: zoom"
ENDING = ".datum.json"
Key = QKeySequence.StandardKey


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1280, int(screen.width() * 0.9)), min(800, int(screen.height() * 0.85)))

        self.document = Document()
        self.builder = Builder()
        self.result = self.builder.build(())
        self.path = None
        self.chosen_id = None
        self._shown_part = None
        self._folder = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )

        self.viewer = Viewer(self)
        self.setCentralWidget(self.viewer)
        self.viewer.face_picked.connect(self.show_face)

        self.panel = StepPanel()
        self.panel.chosen.connect(self.choose)
        self.panel.edited.connect(self.edit)
        self.panel.delete_asked.connect(self.delete)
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

        self.actions_by_name = a = {
            "new": action("New", self.new, Key.New),
            "open": action("Open...", self.open, Key.Open),
            "save": action("Save", self.save, Key.Save),
            "save_as": action("Save as...", self.save_as, "Ctrl+Shift+S"),
            "export": action("Export STL...", self.export, "Ctrl+E", "Save for 3D printing"),
            "quit": action("Quit", self.close, "Ctrl+Q"),
            "undo": action("Undo", self.undo, Key.Undo),
            "redo": action("Redo", self.redo, Key.Redo),
            "rectangle": action(
                "Rectangle", lambda: self.add(Rectangle), "R", "Draw a rectangle on the ground"
            ),
            "circle": action("Circle", lambda: self.add(Circle), "C", "Draw a circle on the ground"),
            "pull": action("Pull", self.add_pull, "P", "Pull a flat shape up into a solid"),
            "holes": action("Holes", lambda: self.add(Holes), "H", "Drill one hole or a pattern"),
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
            ("File", ["new", "open", "save", "save_as", None, "export", None, "quit"]),
            ("Edit", ["undo", "redo"]),
            ("Add", ["rectangle", "circle", "pull", "holes"]),
        ):
            menu = self.menuBar().addMenu(title)
            for name in items:
                menu.addAction(a[name]) if name else menu.addSeparator()
        self.menuBar().addMenu("View").addActions(views)
        self.menuBar().addMenu("Help").addActions([a["updates"], a["about"]])

        bar = self.addToolBar("Tools")
        bar.setMovable(False)
        for group in (["rectangle", "circle", "pull", "holes"], ["undo", "redo"], ["export"]):
            bar.addActions([a[name] for name in group])
            bar.addSeparator()
        bar.addActions(views)

    # --- keeping the screen up to date ------------------------------------

    def refresh(self) -> None:
        """Rebuild the part and show everything again."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._refresh()
        finally:
            QApplication.restoreOverrideCursor()

    def _refresh(self) -> None:
        steps = self.document.steps
        self.result = self.builder.build(steps)
        part = self.result.part
        if part is not self._shown_part:
            self.viewer.show_part(part)
            self._shown_part = part

        if self.document.step(self.chosen_id) is None:
            self.chosen_id = None
        self.panel.show_steps(steps, self.chosen_id, self.result.failed_id, self.result.problem)
        self.viewer.show_outlines(self._outlines())
        self.size_label.setText(measure(part).describe() if part is not None else "No solid yet")

        a = self.actions_by_name
        a["undo"].setEnabled(self.document.can_undo)
        a["redo"].setEnabled(self.document.can_redo)
        a["pull"].setEnabled(bool(self.document.waiting_sketches()))
        a["holes"].setEnabled(part is not None)
        a["export"].setEnabled(part is not None)
        name = self.path.name.removesuffix(ENDING) if self.path else "New design"
        self.setWindowTitle(f"{name}[*] - Datum {__version__}")
        self.setWindowModified(self.document.changed)

    def _outlines(self) -> list:
        """Sketches waiting to be pulled, plus whatever the chosen step draws."""
        flats = [flat_shape(s) for s in self.document.waiting_sketches()]
        step = self.document.step(self.chosen_id)
        if isinstance(step, SKETCHES) and step not in self.document.waiting_sketches():
            flats.append(flat_shape(step))
        elif isinstance(step, Holes) and self.result.part is not None:
            flats += hole_outlines(step, self.result.part)
        return flats

    def show_face(self, shape) -> None:
        self.face_label.setText(f"|   {face_info(shape).describe()}" if shape else "")

    # --- changing the design ----------------------------------------------

    def choose(self, step_id) -> None:
        self.chosen_id = step_id
        self.refresh()

    def add(self, step_type, **settings) -> None:
        self.chosen_id = self.document.add(step_type, **settings).id
        self.refresh()

    def add_pull(self) -> None:
        waiting = self.document.waiting_sketches()
        if not waiting:
            return
        chosen = next((s for s in waiting if s.id == self.chosen_id), waiting[-1])
        self.add(Pull, sketch=chosen.id)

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
        self.refresh()
        self.viewer.set_view("Home")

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

    def export(self) -> None:
        if self.result.failed_id is not None:
            QMessageBox.warning(
                self, "Datum", "One of the steps has a problem. Fix or delete it, then export."
            )
            return
        path = self._ask_path("Save for 3D printing", ".stl", "STL files")
        if path:
            self.export_to(path)

    def export_to(self, path) -> bool:
        def job():
            export_stl(self.result.part, path)
            self._folder = str(path.parent)
            self.statusBar().showMessage(f"Saved {path}. It's in millimetres.", 8000)

        return self._try(f"Couldn't save {path.name}.", job)

    def closeEvent(self, event) -> None:
        if self._ok_to_leave():
            self.updater.stop()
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

        return run(app, window, sys.argv[sys.argv.index("--selftest") + 1])
    return app.exec()
