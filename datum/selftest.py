"""Drives the real window with a fake mouse: `python -m datum --selftest <folder>`.

Writes a report and screenshots to the folder, and returns 1 if anything failed.
The packaged Windows program runs this too, before I download it.
"""

import math
import traceback
from pathlib import Path

from build123d import GeomType
from OCP.TopAbs import TopAbs_EDGE
from PySide6.QtCore import QElapsedTimer, QEvent, QPoint, QPointF, Qt, QThread
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from datum.build import export_step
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


def _make_case(tools) -> None:
    """The stage 1B test part: an open case for a Raspberry Pi 4, made by clicking.

    The board is 85 × 56 mm with its holes 58 × 49 mm apart. Its middle sits at 0, 0.
    Sizes are from Raspberry Pi's own drawing, RP-008343-DS.
    """
    window, viewer, out = tools["window"], tools["viewer"], tools["out"]
    draw, press, choose = tools["draw"], tools["press"], tools["choose"]
    click_at, type_in, pick_step = tools["click_at"], tools["type_in"], tools["pick_step"]
    check, picture, settle = tools["check"], tools["picture"], tools["settle"]

    def solid():
        return window.result.part

    def no_problem(name):
        text = window.panel.problem.text() or window.statusBar().currentMessage()
        check(name, window.result.failed_id is None, text if window.result.failed_id else "")

    window._use(Document(), None)
    settle()
    draw("rectangle", width=94, depth=64)
    draw("pull", height=28)

    # The four upright corners. The last one is round the back.
    viewer.set_view("Home")
    click_at(47, -32, 14)
    check("an edge can be picked", window.face_label.text().endswith("Straight edge, 28 mm long"),
          window.face_label.text())
    click_at(-47, -32, 14, more=True)
    click_at(47, 32, 14, more=True)
    viewer.spin(-450, 0)
    click_at(-47, 32, 14, more=True)
    kinds = [shape.ShapeType() for shape in window.picked]
    check("Shift+click picks more", kinds == [TopAbs_EDGE] * 4, window.face_label.text())
    draw("round", radius=4)
    volume = solid().volume
    right = (94 * 64 - (4 - math.pi) * 16) * 28
    check("four corners are rounded", abs(volume - right) < 0.01, f"{volume:.2f} mm³")

    viewer.set_view("Top")
    click_at(0, 0, 28)
    draw("hollow", wall=2)
    inside = (90 * 60 - (4 - math.pi) * 4) * 26
    volume = solid().volume
    check("the case is hollow", abs(volume - (right - inside)) < 0.01, f"{volume:.2f} mm³")

    # Four posts on the floor, then one step drills all four.
    click_at(0, 0, 2)
    for x in (-39, 19):
        for y in (-24.5, 24.5):
            draw("circle", diameter=6, x=x, y=y)
    for _ in range(4):
        draw("pull", height=4)
    viewer.set_view("Top")
    click_at(-39, -24.5, 6)
    press("holes")
    for setting, value in (
        ("diameter", 2.2), ("columns", 2), ("rows", 2), ("spacing_x", 58), ("spacing_y", 49),
        ("x", -10), ("y", 0),
    ):
        type_in(setting, str(value))
    window.panel.boxes["through"].setChecked(False)
    settle()
    type_in("depth", "5")
    no_problem("mounting posts")
    viewer.set_view("Home")
    picture("7-posts")

    def opening(view, at, name, **sizes):
        viewer.set_view(view)
        click_at(*at)
        draw(name, **sizes)
        press("pocket")
        choose("reach", "wall")

    # Power, two screens and sound along the front; network and USB on the right.
    opening("Front", (38, -32, 24), "slot", length=12, width=7, x=-31.3, y=9)
    opening("Front", (38, -32, 24), "slot", length=11, width=7, x=-16.5, y=9)
    opening("Front", (38, -32, 24), "slot", length=11, width=7, x=-3, y=9)
    opening("Front", (38, -32, 24), "circle", diameter=8, x=11.5, y=10.4)
    opening("Right", (47, 0, 26), "rectangle", width=17, depth=14.5, x=17.75, y=14.4)
    opening("Right", (47, 0, 26), "rectangle", width=15.5, depth=17, x=-1, y=15.4)
    opening("Right", (47, 0, 26), "rectangle", width=15.5, depth=17, x=-19, y=15.4)
    # The memory card, on the left.
    viewer.set_view("Right")
    viewer.spin(-450, 0)
    click_at(-47, 0, 20)
    draw("slot", length=16, width=4, x=0, y=5.2)
    press("pocket")
    choose("reach", "wall")
    no_problem("cable openings")

    # Picking the bottom face takes every edge around it.
    viewer.set_view("Front")
    viewer.spin(0, -300)
    click_at(0, 0, 0)
    draw("chamfer", size=0.6)
    no_problem("chamfer around the bottom")
    viewer.set_view("Home")
    picture("8-case")
    size = window.size_label.text()
    check("the case is the right size", size.startswith("94 × 64 × 28 mm"), size)

    design, step, stl = out / "pi-case.datum.json", out / "pi-case été.step", out / "pi-case.stl"
    check("the case saves", window.save_to(design))
    check("the case exports an STL", window.export_to(stl) and stl.stat().st_size > 84)
    check("the case exports a STEP file", window.export_to(step, export_step))
    from build123d import import_step

    back = import_step(step)
    check(
        "the STEP file is the same exact shape",
        abs(back.volume - solid().volume) < 0.01 and len(back.faces()) == len(solid().faces()),
        f"{back.volume:.2f} mm³, {len(back.faces())} faces",
    )

    # Now change early steps. Everything after them has to follow.
    faces, edges, steps = len(solid().faces()), len(solid().edges()), window.document.steps
    pick_step(0)
    type_in("width", "110")
    type_in("depth", "72")
    pick_step(1)
    type_in("height", "34")
    pick_step(3)
    type_in("wall", "3")
    viewer.set_view("Home")
    picture("9-case-changed")
    no_problem("a bigger case with thicker walls still works")
    size = window.size_label.text()
    check("it has the new size", size.startswith("110 × 72 × 34 mm"), size)
    found = len(solid().faces()), len(solid().edges())
    check("every feature is still there", found == (faces, edges), f"{found[0]} faces")
    check("it's one solid piece", len(solid().solids()) == 1)

    for _ in range(4):
        press("undo")
    check("undo puts the case back", window.document.steps == steps)
    window._use(Document(), None)
    settle()
    check("the case opens again", window.open_from(design) and window.document.steps == steps)
    settle()
    check("as the same solid", abs(solid().volume - back.volume) < 0.01)

    # Lose the face some holes were on, then pick a new one.
    window._use(Document(), None)
    settle()
    draw("rectangle", width=60, depth=40)
    draw("pull", height=10)
    draw("circle", diameter=30)
    draw("pull", height=20)
    viewer.set_view("Top")
    click_at(0, 0, 20)
    draw("holes", diameter=3)
    pick_step(3)
    window.panel.delete_button.click()
    settle()
    pick_step(3)
    problem = window.panel.problem.text()
    check("losing a face stops and asks", "isn't there any more" in problem, problem)
    picture("10-pick-again")
    viewer.set_view("Top")
    click_at(5, 5, 10)
    window.panel.repick_button.click()
    settle()
    right = 60 * 40 * 10 - math.pi * 1.5**2 * 10
    check("picking another face fixes it", window.result.failed_id is None
          and abs(solid().volume - right) < 0.01, window.panel.used.text())
    viewer.set_view("Top")
    click_at(20, 10, 10)
    pick_step(0)
    window.panel.repick_button.click()
    settle()
    check("a step can't sit on something made after it", window.document.step(1).on is None,
          window.statusBar().currentMessage())

    # The window has to keep answering while a slow part is rebuilt.
    window._use(Document(), None)
    draw("rectangle", width=200, depth=200)
    draw("pull", height=5)
    press("holes")
    type_in("columns", "20")
    window.panel.boxes["spacing_x"].setValue(9)
    window.panel.boxes["spacing_y"].setValue(9)
    settle()
    window.panel.boxes["rows"].setValue(20)
    timer, gaps, last = QElapsedTimer(), [0], 0
    timer.start()
    while window.busy:
        QApplication.processEvents()
        now = timer.elapsed()
        gaps.append(now - last)
        last = now
    check(
        "the window keeps answering during a slow rebuild",
        window.result.failed_id is None and max(gaps[:-1]) < 500,
        f"400 holes: {last / 1000:.1f} s, longest pause {max(gaps[:-1])} ms, "
        f"showing it {gaps[-1]} ms",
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
        waited = 0
        while window.busy and waited < 60000:
            app.processEvents()
            QThread.msleep(10)
            waited += 10
        app.processEvents()

    def mouse(kind, point, button, buttons, keys=Qt.KeyboardModifier.NoModifier):
        position = QPointF(point)
        where = QPointF(viewer.mapToGlobal(position))
        app.sendEvent(
            viewer,
            QMouseEvent(kind, position, where, button, buttons, keys),
        )

    def click(point, more=False):
        keys = Qt.KeyboardModifier.ShiftModifier if more else Qt.KeyboardModifier.NoModifier
        mouse(QEvent.Type.MouseButtonPress, point, LEFT, LEFT, keys)
        mouse(QEvent.Type.MouseButtonRelease, point, LEFT, NONE, keys)
        settle()

    def click_at(x, y, z, more=False):
        """Click where this point of the part is on screen."""
        click(viewer.pixel_of(x, y, z), more)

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

    def choose(setting, value):
        box = window.panel.boxes[setting]
        box.setCurrentIndex(box.findData(value))
        settle()

    def draw(name, **sizes):
        press(name)
        for setting, value in sizes.items():
            type_in(setting, str(value))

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
        settle()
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
        settle()
        again = window.result.part.volume
        check("and the same part", abs(again - right) < 0.01, f"{again:.2f} mm³")

        _make_case(locals())
    except Exception:
        failed += 1
        lines.append("FAIL  crashed\n" + traceback.format_exc())

    lines.append(f"{'FAILED' if failed else 'ALL PASSED'}  screen scale {viewer.devicePixelRatioF()}")
    report = "\n".join(lines)
    (out / "report.txt").write_text(report + "\n", encoding="utf-8")
    return 1 if failed else 0
