"""Drives the real window with a fake mouse: `python -m datum --selftest <folder>`.

Writes a report and screenshots to the folder, and returns 1 if anything failed.
The packaged Windows program runs this too, before I download it.
"""

import math
import traceback
from pathlib import Path

from build123d import GeomType
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QThread
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest

from datum.model import Document

LEFT, RIGHT, NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.NoButton


def start_log(folder) -> None:
    """Save OpenCascade's own messages, such as graphics errors, next to the report."""
    from OCP.Message import Message, Message_Gravity, Message_PrinterOStream

    Path(folder).mkdir(parents=True, exist_ok=True)
    log = str(Path(folder) / "opencascade.txt")
    Message.DefaultMessenger_s().AddPrinter(
        Message_PrinterOStream(log, False, Message_Gravity.Message_Trace)
    )


def run(app, window, folder) -> int:
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    lines, failed = [], 0
    viewer = window.viewer

    def settle():
        for _ in range(10):
            app.processEvents()
            QThread.msleep(10)

    def mouse(kind, point, button, buttons):
        position = QPointF(point)
        where = QPointF(viewer.mapToGlobal(position))
        app.sendEvent(
            viewer,
            QMouseEvent(kind, position, where, button, buttons, Qt.KeyboardModifier.NoModifier),
        )

    def click(point):
        mouse(QEvent.Type.MouseButtonPress, point, LEFT, LEFT)
        mouse(QEvent.Type.MouseButtonRelease, point, LEFT, NONE)
        settle()

    def drag(start, end, button=LEFT):
        mouse(QEvent.Type.MouseButtonPress, start, button, button)
        for i in range(1, 11):
            mouse(QEvent.Type.MouseMove, start + (end - start) * i / 10, NONE, button)
        mouse(QEvent.Type.MouseButtonRelease, end, button, NONE)
        settle()

    def check(name, ok, detail=""):
        nonlocal failed
        failed += not ok
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}".rstrip())

    def picture(name):
        settle()
        shot = window.screen().grabWindow(window.winId())
        shot.save(str(out / f"{name}.png"))
        image = shot.toImage()
        # Look just inside each corner of the 3D view: pure black means it isn't drawn there.
        ratio = image.width() / window.width()
        place = viewer.mapTo(window, QPoint(0, 0))
        left, top = place.x() + 12, place.y() + 12
        right, bottom = left + viewer.width() - 24, top + viewer.height() - 24
        return [
            image.pixelColor(round(x * ratio), round(y * ratio)).name()
            for x in (left, right)
            for y in (top, bottom)
        ]

    def label():
        return window.face_label.text().removeprefix("|   ") or "No face picked"

    def press(name):
        window.actions_by_name[name].trigger()
        settle()

    def type_in(setting, text):
        """Type into one of the boxes and press Enter, like a person would."""
        box = window.panel.boxes[setting]
        box.setFocus()
        box.selectAll()
        QTest.keyClicks(box, text)
        QTest.keyClick(box, Qt.Key.Key_Return)
        settle()

    def pick_step(row):
        window.panel.list.setCurrentRow(row)
        settle()

    try:
        settle()
        lines.append(viewer.graphics_info())
        centre = QPointF(viewer.width() / 2, viewer.height() / 2)
        corner = QPointF(viewer.width() - 5, 5)

        check("starts with an empty design", window.result.part is None, window.panel.title.text())
        check("3D view works while empty", "#000000" not in picture("0-empty"))
        press("rectangle")
        picture("1-sketch")
        press("pull")
        type_in("height", "20")
        viewer.set_view("Home")
        corners = picture("1-home")
        check("3D view fills its space", "#000000" not in corners, " ".join(corners))

        for view, wanted in (
            ("Top", "Top face: 60 × 40 mm, area 2400 mm²"),
            ("Front", "Front face: 60 × 20 mm, area 1200 mm²"),
            ("Right", "Right face: 40 × 20 mm, area 800 mm²"),
        ):
            viewer.set_view(view)
            click(centre)
            check(f"click in {view} view", label() == wanted, label())

        click(corner)
        check("click on nothing clears the pick", label() == "No face picked", label())

        viewer.set_view("Front")
        drag(centre, centre + QPointF(0, 225))
        click(centre)
        check("drag down spins to look at the top", label().startswith("Top face"), label())

        viewer.set_view("Front")
        drag(centre, centre + QPointF(-225, 0))
        click(centre)
        check("drag left spins to the right side", label().startswith("Right face"), label())

        viewer.set_view("Front")
        drag(centre, centre + QPointF(0, 5000))
        check(
            "spin stops at straight down",
            viewer.view.Camera().Direction().Z() < -0.999,
            f"z {viewer.view.Camera().Direction().Z():.3f}",
        )

        def middle_color():
            settle()
            image = window.screen().grabWindow(window.winId()).toImage()
            spot = viewer.mapTo(window, centre.toPoint())
            ratio = image.width() / window.width()
            return image.pixelColor(round(spot.x() * ratio), round(spot.y() * ratio))

        viewer.set_view("Home")
        click(corner)
        grey = middle_color()
        check("the box is visible", grey.lightness() > 85, grey.name())

        click(centre)
        orange = middle_color()
        picture("2-face-picked")
        check("picked face turns orange", orange.red() > orange.blue() + 60, orange.name())

        before = viewer.view.Scale()
        app.sendEvent(
            viewer,
            QWheelEvent(
                centre, viewer.mapToGlobal(centre), QPoint(), QPoint(0, 120), NONE,
                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
            ),
        )
        after = viewer.view.Scale()
        check("wheel up zooms in", after > before, f"{before:.2f} to {after:.2f}")

        viewer.set_view("Top")
        drag(centre, centre + QPointF(viewer.width() * 0.45, 0), RIGHT)
        click(centre)
        check("right drag slides the part away", label() == "No face picked", label())

        window.resize(window.width() * 3 // 4, window.height() * 3 // 4)
        settle()
        viewer.set_view("Top")
        click(QPointF(viewer.width() / 2, viewer.height() / 2))
        check("picking still works after resizing", label().startswith("Top face"), label())

        viewer.set_view("Home")
        corners = picture("3-smaller-window")
        check("3D view still fills it after resizing", "#000000" not in corners, " ".join(corners))
        window.resize(window.width() * 4 // 3, window.height() * 4 // 3)
        settle()

        # The stage 1 test part, made from nothing.
        plate, stl = out / "plaque été.datum.json", out / "plate.stl"
        window._use(Document(), None)
        press("rectangle")
        type_in("width", "60")
        type_in("depth", "40")
        press("pull")
        type_in("height", "5")
        press("holes")
        type_in("columns", "2")
        type_in("rows", "2")
        type_in("spacing_x", "30")
        type_in("spacing_y", "25")
        picture("4-plate")
        size = window.size_label.text()
        check("plate is the right size", size.startswith("60 × 40 × 5 mm"), size)
        round_faces = len(window.result.part.faces().filter_by(GeomType.CYLINDER))
        check("plate has four holes", round_faces == 4, str(round_faces))

        pick_step(0)
        type_in("width", "80")
        type_in("depth", "50")
        pick_step(2)
        type_in("spacing_x", "45")
        type_in("spacing_y", "35")
        picture("5-plate-changed")
        size = window.size_label.text()
        volume = window.result.part.volume
        right = 80 * 50 * 5 - 4 * math.pi * 1.7**2 * 5
        check("changing sizes updates the part", size.startswith("80 × 50 × 5 mm"), size)
        check("volume matches the sum by hand", abs(volume - right) < 0.01, f"{volume:.2f} mm³")

        steps = window.document.steps
        box = window.panel.boxes["spacing_y"]
        window.activateWindow()
        box.setFocus()
        settle()
        for _ in range(4):
            QTest.keyClick(box.lineEdit(), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
            settle()
        size = window.size_label.text()
        check("Ctrl+Z undoes the design", size.startswith("60 × 40 × 5 mm"), size)
        for _ in range(4):
            press("redo")
        check("redo brings it back", window.document.steps == steps)

        pick_step(2)
        type_in("x", "500")
        picture("6-problem")
        problem = window.panel.problem.text()
        check("a bad step explains itself", "misses the part" in problem, problem)
        check("the last good part stays", abs(window.result.part.volume - 20000) < 0.01)
        press("undo")

        check("saves", window.save_to(plate) and not window.isWindowModified())
        check("exports an STL", window.export_to(stl) and stl.stat().st_size > 84)
        click(centre)
        orange = middle_color()
        check("faces still light up after exporting", orange.red() > orange.blue() + 60, label())
        window._use(Document(), None)
        check("opens the same design again", window.open_from(plate) and window.document.steps == steps)
        again = window.result.part.volume
        check("and the same part", abs(again - right) < 0.01, f"{again:.2f} mm³")
    except Exception:
        failed += 1
        lines.append("FAIL  crashed\n" + traceback.format_exc())

    lines.append(f"{'FAILED' if failed else 'ALL PASSED'}  screen scale {viewer.devicePixelRatioF()}")
    report = "\n".join(lines)
    (out / "report.txt").write_text(report + "\n", encoding="utf-8")
    return 1 if failed else 0
