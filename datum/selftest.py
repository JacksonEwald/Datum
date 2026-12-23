"""Drives the real window with a fake mouse: `python -m datum --selftest <folder>`.

Writes a report and screenshots to the folder, and returns 1 if anything failed.
The packaged Windows program runs this too, before I download it.
"""

import math
import sys
import traceback
from pathlib import Path

from build123d import GeomType
from OCP.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
from PySide6.QtCore import QElapsedTimer, QEvent, QPoint, QPointF, Qt, QThread
from PySide6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QToolBar

from datum.build import GROUND, export_step
from datum.geometry import face_placement
from datum.model import Document
from datum.panel import STEP_ID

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
    problem = problem or window.panel.missing.text()
    check("losing a face says which step was deleted", "which was deleted" in problem, problem)
    check("and the rest of the part is still there", abs(solid().volume - 24000) < 0.01)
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


def _make_motor_plate(tools) -> None:
    """The stage 1C test part: a NEMA 17 motor plate, drawn with the mouse.

    The motor has a 22 mm ring in the middle and M3 screws 31 mm apart. Every hole is a
    slot, so the motor can slide 10 mm to tighten a belt.
    """
    window, viewer, out = tools["window"], tools["viewer"], tools["out"]
    press, choose, key, pixel = tools["press"], tools["choose"], tools["key"], tools["pixel"]
    drag_on, click, click_at = tools["drag_on"], tools["click"], tools["click_at"]
    type_in, pick_step, check = tools["type_in"], tools["pick_step"], tools["check"]
    picture, settle, mouse = tools["picture"], tools["settle"], tools["mouse"]

    def solid():
        return window.result.part

    def chosen():
        return window.document.step(window.chosen_id)

    def start(name):
        window.actions_by_name[name].trigger()
        settle()

    def hover(place, x, y):
        mouse(QEvent.Type.MouseMove, pixel(place, x, y), NONE, NONE)
        settle()

    window._use(Document(), None)
    settle()
    # A guide up the middle, then half of the plate against it: lines and one arc.
    start("guide")
    check("drawing looks straight at the ground", viewer.view.Camera().Direction().Z() < -0.999)
    drag_on(GROUND, (0, -40), (0, 40))
    line = chosen()
    ends = (line.x, line.y), (line.x2, line.y2)
    check("a guide line is drawn where it was dragged", ends == ((0, -40), (0, 40)), str(ends))

    start("line")
    for spot in ((0, -30), (35, -30), (35, 20)):
        click(pixel(GROUND, *spot))
    start("arc")
    click(pixel(GROUND, 25, 30))
    hover(GROUND, 31, 26)
    picture("11-drawing")
    click(pixel(GROUND, 31, 26))
    start("line")
    click(pixel(GROUND, -0.2, 30.2))  # close to the guide, so it snaps onto it
    click(pixel(GROUND, 20, 0))
    start("undo")  # takes back that last corner, not the whole shape
    click(pixel(GROUND, 0.3, -29.8))
    shape = chosen()
    spots = [(c.x, c.y) for c in shape.corners] if shape.kind == "outline" else shape
    wanted = [(0, -30), (35, -30), (35, 20), (25, 30), (0, 30)]
    check("lines and an arc close into a shape", spots == wanted, str(spots))
    check("the arc went through the click", shape.corners[2].arc > 1, shape.summary())
    press("pull")
    type_in("height", "5")
    press("mirror")
    check("mirror makes the other half", window.size_label.text().startswith("70 × 60 × 5 mm"),
          window.size_label.text())
    check("in one piece", len(solid().solids()) == 1)

    def on_top():
        viewer.set_view("Top")
        click_at(0, -27, 5)
        check("the top is picked", len(window.picked) == 1, window.face_label.text())
        return face_placement(window.picked[0])

    # The slot for the ring: from one end to the other, then its exact width.
    top = on_top()
    start("slot")
    drag_on(top, (-10, 0), (10, 0))
    check("a size box is ready for typing", window.panel.boxes["length"].hasFocus()
          or not window.isActiveWindow())
    type_in("length", "32.5")
    type_in("width", "22.5")
    press("pocket")
    choose("reach", "all")
    # One screw slot, then three more like it.
    top = on_top()
    start("slot")
    drag_on(top, (-20, -20), (-10, -20))
    slot = chosen()
    check("a slot can be dragged", (slot.length, slot.turn) == (15, 0), slot.summary())
    type_in("x", "-15.5")
    type_in("y", "-15.5")
    type_in("length", "13.4")
    type_in("width", "3.4")
    press("pocket")
    choose("reach", "all")
    before = solid().volume
    press("repeat")
    type_in("rows", "2")
    type_in("spacing_x", "31")
    type_in("spacing_y", "31")
    one = (10 * 3.4 + math.pi * 1.7**2) * 5
    check("one slot becomes four", abs(before - solid().volume - 3 * one) < 0.01)
    # A screw hole with a trap for an M4 nut in one corner, mirrored to the other side.
    top = on_top()
    start("circle")
    drag_on(top, (30, -25), (35, -25))
    type_in("diameter", "4.5")
    type_in("x", "30")  # on a small screen the mouse snaps to something nearby
    type_in("y", "-25")
    press("pocket")
    choose("reach", "all")
    press("mirror")
    top = on_top()
    start("polygon")
    drag_on(top, (30, -25), (35, -25))
    type_in("size", "7.2")
    type_in("x", "30")  # on a small screen the mouse snaps to something nearby
    type_in("y", "-25")
    type_in("turn", "0")
    press("pocket")
    type_in("depth", "3")
    before = solid().volume
    press("mirror")
    nut = (6 * 3.6**2 * math.tan(math.pi / 6) - math.pi * 2.25**2) * 3
    check("one nut trap becomes two", abs(before - solid().volume - nut) < 0.01)
    viewer.set_view("Home")
    picture("12-motor-plate")
    steps, faces = window.document.steps, len(solid().faces())

    # A bigger plate with its screws 47.14 mm apart. Only early sizes change.
    row = next(i for i, s in enumerate(steps) if s.kind == "outline")
    pick_step(row)
    table = window.panel.boxes["corners"]
    for spot, (x, y) in enumerate(((0, -40), (45, -40), (45, 30), (35, 40), (0, 40))):
        table.item(spot, 0).setText(str(x))
        table.item(spot, 1).setText(str(y))
    settle()
    for setting, value in (("spacing_x", "47.14"), ("spacing_y", "47.14")):
        pick_step(next(i for i, s in enumerate(steps) if s.kind == "repeat"))
        type_in(setting, value)
    small = [i for i, s in enumerate(steps) if s.kind == "slot"][1]
    pick_step(small)
    type_in("x", "-23.57")
    type_in("y", "-23.57")
    for row in (i for i, s in enumerate(steps) if s.kind in ("circle", "polygon")):
        pick_step(row)
        type_in("x", "39")
        type_in("y", "-35")
    viewer.set_view("Home")
    picture("13-motor-plate-changed")
    size = window.size_label.text()
    check("the plate grows on both sides", size.startswith("90 × 80 × 5 mm"), size)
    check("every slot and trap is still there",
          window.result.failed_id is None and len(solid().faces()) == faces,
          window.panel.problem.text() or f"{len(solid().faces())} faces")
    while window.document.steps != steps and window.document.can_undo:
        press("undo")
    check("undo goes back to the small plate", window.document.steps == steps)
    check("the plate saves", window.save_to(out / "motor-plate.datum.json"))
    volume = solid().volume
    window._use(Document(), None)
    check("and opens again", window.open_from(out / "motor-plate.datum.json"))
    settle()
    check("as the same plate", abs(solid().volume - volume) < 0.01)

    # Drawing on the side of something, and changing your mind.
    window._use(Document(), None)
    settle()
    start("rectangle")
    drag_on(GROUND, (-20, -10), (30, 20))
    box = chosen()
    check("a rectangle is dragged corner to corner",
          (box.width, box.depth, box.x, box.y) == (50, 30, 5, 5), box.summary())
    press("pull")
    type_in("height", "30")
    viewer.set_view("Home")
    view = viewer.view.Camera().Direction()
    click_at(5, -10, 15)
    front = face_placement(window.picked[0])
    start("circle")
    drag_on(front, (5, 15), (15, 15))
    ring = chosen()
    check("a circle is drawn on the side", ring.on is not None and ring.on.label == "Front"
          and (ring.diameter, ring.x, ring.y) == (20, 5, 15), ring.summary())
    check("the view comes back after drawing",
          viewer.view.Camera().Direction().IsEqual(view, 0.001))
    count = len(window.document.steps)
    start("circle")
    key(Qt.Key.Key_Escape)
    check("Esc stops drawing", not window.sketcher.active
          and len(window.document.steps) == count)


def _finish_case(tools) -> None:
    """The stage 1D test part: the same case, named, reworked and measured."""
    window, viewer, out, app = tools["window"], tools["viewer"], tools["out"], tools["app"]
    press, click, click_at, key = tools["press"], tools["click"], tools["click_at"], tools["key"]
    type_in, pick_step, check = tools["type_in"], tools["pick_step"], tools["check"]
    picture, settle = tools["picture"], tools["settle"]
    steps_list, panel = window.panel.list, window.panel

    def solid():
        return window.result.part

    def row_of(kind, number=0):
        rows = [i for i, s in enumerate(window.document.steps) if s.kind == kind]
        return rows[number]

    def names():
        return [s.called for s in window.document.steps]

    def rename(row, name):
        """Double-click, type, Enter."""
        steps_list.scrollToItem(steps_list.item(row))
        spot = steps_list.visualItemRect(steps_list.item(row)).center()
        QTest.mouseClick(steps_list.viewport(), LEFT, pos=spot)
        QTest.mouseDClick(steps_list.viewport(), LEFT, pos=spot)
        editor = steps_list.viewport().findChild(QLineEdit)
        editor.selectAll()
        QTest.keyClicks(editor, name)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        settle()

    def switch(row, on):
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        steps_list.item(row).setCheckState(state)
        settle()

    def answer():
        return panel.measured.text()

    window._use(Document(), None)
    settle()
    check("the case from before opens", window.open_from(out / "pi-case.datum.json"))
    settle()
    full, faces = solid().volume, len(solid().faces())
    part = window.result.part

    rename(1, "Outside")
    check("double-click and typing names a step", names()[1] == "Outside"
          and "Outside" in steps_list.item(1).text(), steps_list.item(1).text())
    check("a new name doesn't rebuild the part", window.result.part is part)
    for row, name in (
        (2, "Round corners"), (3, "Inside"), (row_of("holes"), "Screw holes"),
        (row_of("pocket", 0), "USB-C power"), (row_of("pocket", 1), "Screen 1"),
        (row_of("pocket", 2), "Screen 2"), (row_of("pocket", 3), "Sound"),
        (row_of("pocket", 4), "Network"), (row_of("pocket", 5), "USB 3"),
        (row_of("pocket", 6), "USB 2"), (row_of("pocket", 7), "Memory card"),
        (row_of("chamfer"), "Bottom edge"),
    ):
        rename(row, name)
    check("every name is kept", "Memory card" in names() and "Bottom edge" in names())

    # Off and on again.
    row = row_of("holes")
    switch(row, False)
    check("a step switches off", solid().volume > full + 1 and "(off)" in steps_list.item(row).text(),
          steps_list.item(row).text())
    switch(row, True)
    check("and back on", abs(solid().volume - full) < 0.001)
    pick_step(3)
    switch(3, False)
    words = panel.missing.text()
    check("steps that needed it say so", words.startswith("Inside (step 4) is switched off.")
          and "left out" in words, words)
    check("and the rest of the part is still there", window.result.failed_id is None
          and solid().volume > full)
    viewer.set_view("Home")
    picture("14-switched-off")
    press("undo")
    check("undo switches it back on", abs(solid().volume - full) < 0.001
          and not panel.missing.isVisible())

    # Moving steps. A step never goes above something it needs.
    before = window.document.steps
    panel.list.setCurrentRow(row_of("slot"))
    settle()
    steps_list.setFocus()
    sketch = window.document.steps[row_of("slot")]
    steps_list.scrollToTop()
    target = steps_list.visualItemRect(steps_list.item(4)).top() + 2
    steps_list.drop_at(sketch.id, target)
    settle()
    check("a step can be moved", window.document.steps.index(sketch) == 4,
          f"to place {window.document.steps.index(sketch) + 1}")
    check("and the part is the same", abs(solid().volume - full) < 0.001)
    steps_list.drop_at(sketch.id, 0)
    settle()
    words = window.statusBar().currentMessage()
    check("but not above what it needs", "can't go above" in words, words)
    check("the list stays as it was", steps_list.item(4).data(STEP_ID) == sketch.id
          and window.document.steps.index(sketch) == 4)
    QTest.keyClick(steps_list, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    settle()
    check("Alt+Down moves a step too", window.document.steps.index(sketch) == 5)
    while window.document.steps != before and window.document.can_undo:
        press("undo")
    check("undo puts it all back", window.document.steps == before)

    # Measuring.
    viewer.set_view("Top")
    window.actions_by_name["measure"].trigger()
    settle()
    check("measuring says what to do", "Click a corner" in answer(), answer())
    click_at(-39 + 1.1, -24.5, 6)
    check("a screw hole's size", "Diameter:  2.2 mm" in answer(), answer())
    click_at(19 + 1.1, -24.5, 6)
    check("centre to centre", "Centre to centre:  58 mm" in answer(), answer())
    viewer.set_view("Home")
    picture("15-measured")
    screen = window.screen().availableGeometry().height()
    check("the window still fits on the screen", window.height() <= screen,
          f"{window.height()} of {screen}")
    viewer.set_view("Front")
    click_at(38, -32, 24)
    check("wall thickness", "Thickness here:  2 mm" in answer(), answer())
    viewer.spin(60, 60)
    picture("16-wall")
    viewer.set_view("Home")
    click(QPointF(viewer.width() - 5, 5))
    check("clicking beside the part starts again", "Click a corner" in answer(), answer())
    click_at(43, -32, 28)
    point = "Point" in answer() and "X:  43 mm" in answer() and "Z:  28 mm" in answer()
    check("a corner gives X, Y and Z", point, answer())
    key(Qt.Key.Key_Escape)
    check("Esc stops measuring", not viewer.measuring and not panel.measured.isVisible()
          and not window.actions_by_name["measure"].isChecked())
    click_at(43, -32, 28)
    kinds = [shape.ShapeType() for shape in window.picked]
    check("corners can't be picked any more", TopAbs_VERTEX not in kinds)
    check("measuring didn't change the design", window.document.steps == before)

    # The whole point of stage 1: a different size, and everything follows.
    for row, setting, value in ((0, "width", "104"), (0, "depth", "70"), (1, "height", "32"),
                                (3, "wall", "2.5")):
        pick_step(row)
        type_in(setting, value)
    check("the finished case still resizes", window.size_label.text().startswith("104 × 70 × 32")
          and len(solid().faces()) == faces, window.size_label.text())
    viewer.set_view("Front")
    window.actions_by_name["measure"].trigger()
    click_at(38, -35, 28)
    check("the new wall measures right", "Thickness here:  2.5 mm" in answer(), answer())
    window.actions_by_name["measure"].trigger()
    settle()
    while window.document.steps != before and window.document.can_undo:
        press("undo")

    design = out / "finished-case.datum.json"
    check("the finished case saves", window.save_to(design))
    window._use(Document(), None)
    check("and opens with its names", window.open_from(design) and window.document.steps == before)
    settle()
    check("as the same case", abs(solid().volume - full) < 0.001)


def _name_sizes(tools) -> None:
    """The stage 2A test part: the case again, held together by named sizes."""
    window, viewer, out, app = tools["window"], tools["viewer"], tools["out"], tools["app"]
    press, click_at = tools["press"], tools["click_at"]
    type_in, pick_step, check = tools["type_in"], tools["pick_step"], tools["check"]
    picture, settle = tools["picture"], tools["settle"]
    sizes, panel, boxes = window.sizes, window.panel, lambda name: window.panel.boxes[name]

    def solid():
        return window.result.part

    def step(number):
        return window.document.step(number)

    def add(text):
        sizes.new.setFocus()
        sizes.new.selectAll()
        QTest.keyClicks(sizes.new, text)
        QTest.keyClick(sizes.new, Qt.Key.Key_Return)
        settle()

    def retype(name, column, text):
        """Double-click a size in the list, type, Enter."""
        window.tabs.setCurrentWidget(sizes)
        settle()
        table = sizes.table
        row = [size.name for size in window.document.sizes].index(name)
        table.scrollToItem(table.item(row, column))
        spot = table.visualItemRect(table.item(row, column)).center()
        QTest.mouseClick(table.viewport(), LEFT, pos=spot)
        QTest.mouseDClick(table.viewport(), LEFT, pos=spot)
        editor = table.viewport().findChild(QLineEdit)
        was = editor.text()
        editor.selectAll()
        QTest.keyClicks(editor, text)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        settle()
        return was

    window._use(Document(), None)
    settle()
    window.open_from(out / "finished-case.datum.json")
    settle()
    window.activateWindow()
    full, faces, part = solid().volume, len(solid().faces()), window.result.part

    press("size")
    check("Named size is ready for typing", sizes.isVisible() and sizes.new.hasFocus())
    for text in (
        "wall_thickness = 2", "post_height = 4", "board_length = 85", "board_width = 56",
        "case_length = board_length + 5 + 2 * wall_thickness",
        "case_width = board_width + 4 + 2 * wall_thickness",
        "case_height = wall_thickness + 26",
        "board_top = wall_thickness + post_height + 1.4",
    ):
        add(text)
    values = window.document.values
    check("sizes can use other sizes", len(values) == 8 and values["case_length"] == 94
          and values["board_top"] == 7.4, str(values))
    add("wall_thickness = 9")
    check("a name can only be used once", "already a size" in sizes.wrong.text()
          and sizes.new.text() == "wall_thickness = 9", sizes.wrong.text())

    window.tabs.setCurrentWidget(panel)
    settle()
    for number, setting, text in (
        (1, "width", "case_length"), (1, "depth", "case_width"), (2, "height", "case_height"),
        (3, "radius", "wall_thickness + 2"), (4, "wall", "wall_thickness"),
        (9, "height", "post_height"), (10, "height", "post_height"),
        (11, "height", "post_height"), (12, "height", "post_height"),
        (13, "depth", "post_height + 1"), (14, "y", "board_top + 1.6"),
        (16, "y", "board_top + 1.6"), (18, "y", "board_top + 1.6"), (20, "y", "board_top + 3"),
        (22, "y", "board_top + 7"), (24, "y", "board_top + 8"), (26, "y", "board_top + 8"),
        (28, "y", "board_top - 2.2"),
    ):
        pick_step(number - 1)
        type_in(setting, text)
        tools["widths"].add(window.tabs.width())
    tied = sum(len(s.sums) for s in window.document.steps)
    check("size boxes take names and sums", tied == 18 and panel.wrong.isHidden(), str(tied))
    check("the part didn't change or rebuild", window.result.part is part)
    pick_step(2)
    panel.list.setFocus()
    settle()
    text = boxes("radius").lineEdit().text()
    check("a box shows the answer and the sum", text == "4 mm  =  wall_thickness + 2", text)
    boxes("radius").setFocus()
    settle()
    text = boxes("radius").lineEdit().text()
    check("and the sum on its own for changing", text == "wall_thickness + 2", text)

    # A mistake explains itself, and what was typed stays there.
    type_in("radius", "wal_thickness + 2")
    words = panel.wrong.text()
    check("a misspelled name gets a hint", "Did you mean wall_thickness?" in words
          and panel.wrong.isVisible() and step(3).radius == 4
          and boxes("radius").lineEdit().text() == "wal_thickness + 2", words)
    picture("17-misspelled")
    QTest.keyClick(boxes("radius"), Qt.Key.Key_Escape)
    settle()
    check("Esc brings the old sum back",
          boxes("radius").lineEdit().text() == "wall_thickness + 2")

    # Names finish themselves.
    box = boxes("radius")
    box.selectAll()
    QTest.keyClicks(box, "2 + wall")
    settle()
    popup = box.lineEdit().completer().popup()
    check("names are offered while typing", popup.isVisible())
    QTest.keyClick(popup, Qt.Key.Key_Down)
    QTest.keyClick(popup, Qt.Key.Key_Return)
    settle()
    check("and picking one finishes it", box.lineEdit().text() == "2 + wall_thickness",
          box.lineEdit().text())
    QTest.keyClick(box, Qt.Key.Key_Return)
    settle()
    check("then Enter uses it", step(3).sum_for("radius") == "2 + wall_thickness")
    press("undo")

    # The whole point: one size, and everything follows.
    before = window.document.steps
    was = retype("wall_thickness", 1, "3")
    size = window.size_label.text()
    check("one size changes the whole case", was == "2" and size.startswith("96 × 66 × 29 mm")
          and len(solid().faces()) == faces, f"{size}, {len(solid().faces())} faces")
    check("the openings move up with the floor", step(14).y == 10 and step(22).y == 15.4
          and step(28).y == 6.2 and window.result.failed_id is None)
    viewer.set_view("Home")
    words = sizes.about.text()
    check("a size says what uses it", "case_length" in words and "Inside (step 4)" in words, words)
    picture("18-named-sizes")
    screen = window.screen().availableGeometry().height()
    check("the window fits with named sizes", window.height() <= screen,
          f"{window.height()} of {screen}")
    viewer.set_view("Front")
    window.actions_by_name["measure"].trigger()
    window.tabs.setCurrentWidget(panel)
    settle()
    click_at(38, -33, 25)
    check("the wall measures 3 mm", "Thickness here:  3 mm" in panel.measured.text(),
          panel.measured.text())
    window.actions_by_name["measure"].trigger()
    settle()
    press("undo")
    check("one undo puts the case back", window.document.steps == before
          and abs(solid().volume - full) < 0.001)

    was = retype("wall_thickness", 1, "case_length / 47")
    words = sizes.wrong.text()
    check("sizes can't go round in a circle", "depend on each other" in words, words)
    retype("wall_thickness", 1, "0")
    words = sizes.wrong.text()
    check("a size no step can use is refused", "Inside (step 4)" in words
          and window.document.steps == before, words)
    was = retype("case_length", 1, "board_length + 7 + 2 * wall_thickness")
    check("a sum is shown for changing", was == "board_length + 5 + 2 * wall_thickness", was)
    words = sizes.about.text()
    check("and in full under the list",
          words.startswith("case_length = board_length + 7 + 2 * wall_thickness"), words)
    check("and can be changed", window.size_label.text().startswith("96 × 64"),
          window.size_label.text())
    press("undo")
    retype("post_height", 0, "leg height")
    check("renaming a size follows it", step(9).sum_for("height") == "leg_height"
          and sizes.chosen == "leg_height" and not sizes.wrong.isVisible())
    press("undo")

    design = out / "named-sizes-case.datum.json"
    check("named sizes save", window.save_to(design))

    from datum import app as main

    asked, ask = [], main.QMessageBox.question
    main.QMessageBox.question = lambda *words: asked.append(words[2]) or (
        main.QMessageBox.StandardButton.Yes
    )
    try:
        retype("post_height", 1, "4")  # picks it
        sizes.delete_button.click()
        settle()
    finally:
        main.QMessageBox.question = ask
    check("deleting a used size asks first", asked and "keep 4 in its place" in asked[0],
          " ".join(asked))
    check("and keeps the number", step(9).height == 4 and not step(9).sum_for("height")
          and window.document.size("post_height") is None and abs(solid().volume - full) < 0.001)
    window._use(Document(), None)
    check("named sizes open again", window.open_from(design) and window.document.steps == before
          and len(window.document.sizes) == 8)
    settle()
    check("as the same part", abs(solid().volume - full) < 0.001)
    window.tabs.setCurrentWidget(panel)


def _smart_sketch(tools) -> None:
    """The stage 2B test part: a mounting plate with a cut corner and two holes, drawn
    with the mouse as one sketch and held together by rules and named sizes."""
    window, viewer, out, app = tools["window"], tools["viewer"], tools["out"], tools["app"]
    press, check, settle, picture = tools["press"], tools["check"], tools["settle"], tools["picture"]
    click, drag, key, pixel = tools["click"], tools["drag"], tools["key"], tools["pixel"]
    pick_step = tools["pick_step"]
    mode, side = window.sketch_mode, window.sketch_panel

    def at(x, y):
        return pixel(mode.place, x, y)

    def spot(x, y):
        """The sketch's point nearest to here."""
        return min(mode.sketch.spots, key=lambda s: math.dist((s.x, s.y), (x, y)))

    def type_rule(number, text):
        """Double-click a rule's size in the table, type, Enter."""
        table = side.rules
        row = [r.number for r in mode.sketch.rules].index(number)
        open_ = [e for e in table.viewport().findChildren(QLineEdit) if e.isVisible()]
        if not open_:  # the box a new rule opens is already there to type in
            table.scrollToItem(table.item(row, 1))
            spot_ = table.visualItemRect(table.item(row, 1)).center()
            QTest.mouseClick(table.viewport(), LEFT, pos=spot_)
            QTest.mouseDClick(table.viewport(), LEFT, pos=spot_)
            settle()
            open_ = [e for e in table.viewport().findChildren(QLineEdit) if e.isVisible()]
        editor = open_[0]
        editor.selectAll()
        QTest.keyClicks(editor, text)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        settle()

    def rule(kind, *where, text=None):
        """Click the things (Shift for more), press the rule's button, type its size."""
        key(Qt.Key.Key_Escape)  # no tool: clicking picks
        for number, (x, y) in enumerate(where):
            click(at(x, y), more=number > 0)
        before = len(mode.sketch.rules)
        side.rule_buttons[kind].click()
        settle()
        added = len(mode.sketch.rules) > before
        if added and text is not None:
            type_rule(mode.sketch.rules[-1].number, text)
        return added

    window._use(Document(), None)
    settle()
    for text in ("plate_width = 80", "plate_height = 50", "corner = 20", "hole = 8",
                 "hole_gap = 40"):
        name, _, size = text.partition("=")
        window.document.add_size(name.strip(), size.strip())
    window.refresh()
    settle()

    press("sketch")
    check("Sketch opens sketch mode, ready to draw lines",
          mode.active and mode.tool == "line" and side.isVisible())
    outline = [(-40, -25), (40, -25), (40, 5), (20, 25), (-40, 25), (-40, -25)]
    for x, y in outline:
        click(at(x, y))
    key(Qt.Key.Key_C)
    for x, y in ((-20, 0), (20, 0)):
        click(at(x, y))
        click(at(x + 4, y))
    sketch = mode.sketch
    lines = [p for p in sketch.pieces if p.kind == "line"]
    circles = [p for p in sketch.pieces if p.kind == "circle"]
    check("draws five joined lines and two circles", len(lines) == 5 and len(circles) == 2
          and len(sketch.spots) == 7, sketch.summary())
    level = sorted(r.kind for r in sketch.rules)
    check("level and upright lines are kept that way",
          level == ["horizontal", "horizontal", "vertical", "vertical"], ", ".join(level))
    check("a new sketch can still move", mode.solved.free > 0, side.status.text())
    picture("19-sketch-drawn")

    # Drag the right side's top corner up: the side stays upright.
    key(Qt.Key.Key_Escape)
    drag(at(40, 5), at(40, 12))
    moved, below = spot(40, 12), spot(40, -25)
    check("dragging a corner moves it, and the rules still hold",
          abs(moved.y - 12) < 0.5 and abs(moved.x - below.x) < 1e-6, f"{moved.x:g}, {moved.y:g}")
    press("undo")
    check("undo while sketching takes back the drag", abs(spot(40, 5).y - 5) < 1e-6)

    rule("x", (-40, -25), text="-plate_width / 2")
    rule("y", (-40, -25), text="-plate_height / 2")
    rule("length", (0, -25), text="plate_width")
    rule("length", (-40, 0), text="plate_height")
    rule("length", (40, -10), text="plate_height - corner")
    rule("length", (-10, 25), text="plate_width - corner")
    rule("diameter", (-16, 0), text="hole")
    rule("equal", (-16, 0), (24, 0))
    rule("x", (-20, 0), text="-hole_gap / 2")
    rule("y", (-20, 0), text="0")
    rule("width", (-16, 0), (24, 0), text="hole_gap")
    added = rule("y", (24, 0), text="0")
    check("rules with sizes take named sizes and sums", added and mode.sketch.sums and not mode.message,
          mode.message or f"{len(mode.sketch.sums)} sums")
    text = side.status.text()
    check("the sketch says when it's fully fixed", mode.solved.free == 0 and "Fully fixed" in text, text)
    picture("20-sketch-fixed")

    rule("length", (30, 15))  # the cut corner's length is already set by the others
    extra = mode.solved.extra
    check("a rule that repeats others is shown as one", len(extra) == 1, side.status.text())
    number = mode.sketch.rules[-1].number
    before = mode.sketch
    type_rule(number, "50")
    check("a size the other rules won't allow changes nothing, and says why",
          mode.sketch == before and number in mode.clash and "can't be 50" in mode.message,
          mode.message)
    picture("21-sketch-clash")
    check("it says what the size already is", "is already 28.2843" in mode.message, mode.message)
    offered = [b for b in side.take_outs if b.isVisible()]
    check("and offers rules to take out instead, sizes first",
          len(offered) == 4 and all(b.text().startswith("Take out: Length") for b in offered),
          " / ".join(b.text() for b in offered))
    before = mode.sketch
    offered[0].click()
    settle()
    took = mode.sketch.rule(number).value
    check("taking one out makes the change after all",
          took == 50 and len(mode.sketch.rules) == len(before.rules) - 1 and not mode.message
          and mode.solved.free == 0, mode.message or f"{took:g}")
    picture("21b-took-out")
    press("undo")
    check("one undo brings both back", mode.sketch == before)
    check("a rule that repeats others can be taken out with one button",
          side.repeat.isVisible() and mode.solved.extra)
    side.rules.selectRow(len(mode.sketch.rules) - 1)
    QTest.keyClick(side.rules, Qt.Key.Key_Delete)
    settle()
    check("a rule can be deleted from the list", len(mode.sketch.rules) == 16 and not mode.solved.extra,
          f"{len(mode.sketch.rules)} rules")

    key(Qt.Key.Key_Return)
    check("Done puts it in the design as one step",
          not mode.active and len(window.document.steps) == 1
          and window.document.steps[0].kind == "sketch")
    press("pull")
    window.panel.boxes["height"].setFocus()
    tools["type_in"]("height", "5")

    def volume(width, height, corner, hole):
        return (width * height - corner * corner / 2 - 2 * math.pi * hole * hole / 4) * 5

    viewer.set_view("Home")
    picture("22-mounting-plate")
    made = window.result.part.volume
    check("the plate's volume matches the sum by hand", abs(made - volume(80, 50, 20, 8)) < 0.01,
          f"{made:.2f} mm³")

    def centres():
        sketch = window.document.steps[0]
        return sorted(sketch.where(p.spots[0]) for p in sketch.pieces if p.kind == "circle")

    window.change_size("plate_width", "100")
    window.change_size("plate_height", "60")
    settle()
    picture("23-plate-changed")
    made = window.result.part.volume
    size = window.size_label.text()
    check("changing named sizes reshapes the sketch", size.startswith("100 × 60 × 5 mm")
          and abs(made - volume(100, 60, 20, 8)) < 0.01, f"{size}, {made:.2f} mm³")
    check("the holes stay where they belong", centres() == [(-20.0, 0.0), (20.0, 0.0)], centres())
    window.change_size("hole_gap", "60")
    settle()
    check("and move when their own size changes", centres() == [(-30.0, 0.0), (30.0, 0.0)], centres())

    pick_step(0)
    picture("24-sketch-step")
    check("leaving sketch mode brings the other tools back",
          all(window.actions_by_name[n].isEnabled() for n in ("sketch", "rectangle", "line", "holes")))
    table = window.panel.boxes["rules"]
    row = next(n for n, r in enumerate(r for r in window.document.steps[0].rules
                                        if r.kind in ("length", "x", "y", "width", "diameter"))
               if r.kind == "diameter")
    table.scrollToItem(table.item(row, 1))
    rect = table.visualItemRect(table.item(row, 1)).center()
    QTest.mouseClick(table.viewport(), LEFT, pos=rect)
    QTest.mouseDClick(table.viewport(), LEFT, pos=rect)
    editor = table.viewport().findChild(QLineEdit)
    editor.selectAll()
    QTest.keyClicks(editor, "6")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    settle()
    made = window.result.part.volume
    check("a sketch's sizes can be changed from the step list",
          abs(made - volume(100, 60, 20, 6)) < 0.01, f"{made:.2f} mm³")
    press("undo")

    window.panel.repick_button.click()
    settle()
    check("Change the sketch opens it again", mode.active and len(mode.sketch.pieces) == 7)
    key(Qt.Key.Key_L)
    for x, y in ((-30, 20), (-10, 20), (-20, 28)):
        click(at(x, y))
    key(Qt.Key.Key_Escape)
    window.sketch_panel.done_asked.emit()
    settle()
    check("a line left open can't be put in, and says where",
          mode.active and "open end" in mode.message, mode.message)
    press("undo")
    press("undo")
    window.sketch_panel.cancel_asked.emit()
    settle()
    check("Cancel leaves the design as it was",
          not mode.active and len(window.document.steps[0].pieces) == 7)

    path = out / "mounting-plate.datum.json"
    steps = window.document.steps
    check("saves the sketch", window.save_to(path))
    window._use(Document(), None)
    check("and opens it again the same", window.open_from(path) and window.document.steps == steps)
    settle()
    made = window.result.part.volume
    check("and makes the same part", abs(made - volume(100, 60, 20, 8)) < 0.01, f"{made:.2f} mm³")


def pivot_arm() -> Document:
    """The stage 2B part 2 test part: two round ends joined by lines that touch both,
    a hole centred between them, and two screw holes mirrored about the middle.
    The same as examples/pivot-arm.datum.json, made here because the installed
    program doesn't come with the examples."""
    from datum import sketch_edit as edit
    from datum.model import Pull, Sketch

    doc = Document()
    for name, text in (("arm_length", "60"), ("big_end", "24"), ("small_end", "14"),
                       ("pivot_hole", "8"), ("end_hole", "4"), ("middle_hole", "6"),
                       ("screw_hole", "2"), ("screw_gap", "16"), ("thickness", "6")):
        doc.add_size(name, text)
    d, big, small = 60, 12, 7
    s = (big - small) / d
    c = math.sqrt(1 - s * s)
    sketch = Sketch(id=1)

    def spot(x, y):
        nonlocal sketch
        sketch, number = edit.add_spot(sketch, x, y)
        return number

    def piece(kind, spots, radius=0.0, guide=False):
        nonlocal sketch
        sketch, number = edit._add_piece(sketch, kind, spots, guide, radius)
        return f"p{number}"

    pivot_at, end_at = spot(0, 0), spot(d, 0)
    top_big, top_small = spot(big * s, big * c), spot(d + small * s, small * c)
    low_big, low_small = spot(big * s, -big * c), spot(d + small * s, -small * c)
    big_end = piece("arc", (pivot_at, top_big, low_big))
    top = piece("line", (top_big, top_small))
    small_end = piece("arc", (end_at, low_small, top_small))
    bottom = piece("line", (low_small, low_big))
    axis = piece("line", (pivot_at, end_at), guide=True)
    pivot = piece("circle", (pivot_at,), 4)
    end = piece("circle", (end_at,), 2)
    middle = piece("circle", (spot(30, 0),), 3)
    screw_a = piece("circle", (spot(0, 8),), 1)
    screw_b = piece("circle", (spot(0, -8),), 1)
    sizes = {}

    def rule(kind, *things, size=None):
        nonlocal sketch
        sketch = edit.add_rule(sketch, kind, things).sketch
        if size is not None:
            sizes[sketch.rules[-1].number] = size

    rule("x", f"s{pivot_at}", size="0")
    rule("y", f"s{pivot_at}", size="0")
    rule("horizontal", axis)
    rule("length", axis, size="arm_length")
    rule("diameter", big_end, size="big_end")
    rule("diameter", small_end, size="small_end")
    for line in (top, bottom):
        for end_ in (big_end, small_end):
            rule("touching", line, end_)
    rule("diameter", pivot, size="pivot_hole")
    rule("diameter", end, size="end_hole")
    rule("centred", middle, axis)
    rule("diameter", middle, size="middle_hole")
    rule("diameter", screw_a, size="screw_hole")
    rule("equal", screw_a, screw_b)
    rule("symmetrical", screw_a, screw_b, axis)
    rule("distance", screw_a, screw_b, size="screw_gap")
    rule("x", screw_a, size="0")
    step = doc.add(Sketch, spots=sketch.spots, pieces=sketch.pieces, rules=sketch.rules)
    doc.rename(step.id, "Arm outline")
    for number, text in sizes.items():
        doc.type_size(step.id, f"rules.{number}.value", text)
    pull = doc.add(Pull, sketch=step.id, height=6)
    doc.type_size(pull.id, "height", "thickness")
    return doc


def arm_volume(d, big, small, holes, thick) -> float:
    """By hand: the shape round two circles, less the holes."""
    big, small = big / 2, small / 2
    a = math.asin((big - small) / d)
    straight = math.sqrt(d * d - (big - small) ** 2)
    area = big * big * (math.pi / 2 + a) + small * small * (math.pi / 2 - a) + straight * (big + small)
    return (area - math.pi * sum(h * h / 4 for h in holes)) * thick


def l_bracket() -> Document:
    """The stage 2 test part: an L-shaped bracket, drawn from the side as one sketch
    with a rounded inside corner, pulled out to its width, with two holes in each
    flange. It lies on its side, which is also the strongest way to print it."""
    from datum import sketch_edit as edit
    from datum.model import FaceRef, Holes, Pull, Sketch

    doc = Document()
    for name, text in (("height", "40"), ("depth", "50"), ("width", "30"), ("thickness", "4"),
                       ("inside_radius", "6"), ("hole", "4.5"), ("hole_gap", "15")):
        doc.add_size(name, text)
    t, r, depth, height = 4, 6, 50, 40
    sketch = Sketch(id=1)
    spots = []
    for x, y in ((0, 0), (depth, 0), (depth, t), (t + r, t), (t, t + r), (t, height), (0, height),
                 (t + r, t + r)):
        sketch, number = edit.add_spot(sketch, x, y)
        spots.append(number)
    corner, base_end, base_top, arc_low, arc_high, top, top_out, centre = spots
    pieces = []
    for kind, ends in (("line", (corner, base_end)), ("line", (base_end, base_top)),
                       ("line", (base_top, arc_low)), ("arc", (centre, arc_high, arc_low)),
                       ("line", (arc_high, top)), ("line", (top, top_out)),
                       ("line", (top_out, corner))):
        sketch, number = edit._add_piece(sketch, kind, ends, False)
        pieces.append(f"p{number}")
    bottom, end, flat, bend, inside, cap, back = pieces
    sizes = {}

    def rule(kind, *things, size=None):
        nonlocal sketch
        sketch = edit.add_rule(sketch, kind, things).sketch
        if size is not None:
            sizes[sketch.rules[-1].number] = size

    rule("x", f"s{corner}", size="0")
    rule("y", f"s{corner}", size="0")
    for line in (bottom, flat, cap):
        if not any(r.kind == "horizontal" and r.things == (line,) for r in sketch.rules):
            rule("horizontal", line)
    for line in (end, inside, back):
        if not any(r.kind == "vertical" and r.things == (line,) for r in sketch.rules):
            rule("vertical", line)
    rule("length", bottom, size="depth")
    rule("length", back, size="height")
    rule("length", end, size="thickness")
    rule("length", cap, size="thickness")
    rule("touching", flat, bend)
    rule("touching", inside, bend)
    rule("radius", bend, size="inside_radius")
    step = doc.add(Sketch, spots=sketch.spots, pieces=sketch.pieces, rules=sketch.rules)
    doc.rename(step.id, "Side view")
    for number, text in sizes.items():
        doc.type_size(step.id, f"rules.{number}.value", text)
    pull = doc.add(Pull, sketch=step.id, height=30)
    doc.type_size(pull.id, "height", "width")
    doc.rename(pull.id, "Bracket")
    for face, label, along, name in (
        (flat, "Back", "depth", "Base holes"), (back, "Left", "height", "Upright holes"),
    ):
        holes = doc.add(Holes, on=FaceRef((f"{pull.id}.side-{face[1:]}",), label),
                        diameter=4.5, rows=2, spacing_y=15)
        # Centred on the flat part of the flange, past the rounded corner.
        doc.type_size(holes.id, "x", f"(thickness + inside_radius + {along}) / 2")
        doc.type_size(holes.id, "y", "width / 2")
        doc.type_size(holes.id, "diameter", "hole")
        doc.type_size(holes.id, "spacing_y", "hole_gap")
        doc.rename(holes.id, name)
    return doc


PLATE_ROWS = ("M2", "M2.5", "M3", "M4", "M5")
PLATE_KINDS = ("countersunk", "nut", "insert")


def hole_test_plate() -> Document:
    """The plate I print once I have a printer: every screw size front to back, close,
    normal and loose fits left to right, and an M3 countersink, nut pocket and insert
    hole along the back. Measuring it tells me the printer correction."""
    from datum import hardware
    from datum.model import Holes, Pull, Rectangle

    doc = Document()
    doc.add_size("thickness", "6")
    plate = doc.add(Rectangle, name="Plate", width=60, depth=96)
    pull = doc.add(Pull, name="Thickness", sketch=plate.id, height=6)
    doc.type_size(pull.id, "height", "thickness")
    for row, screw in enumerate(PLATE_ROWS):
        for column, fit in enumerate(hardware.FITS):
            doc.add(Holes, screw=screw, fit=fit,
                    x=-18 + 18 * column, y=-38 + 15 * row)
    for column, style in enumerate(PLATE_KINDS):
        doc.add(Holes, screw="M3", style=style, x=-18 + 18 * column, y=38)
    return doc


def hole_plate_volume(correction=0.0, thick=6.0) -> float:
    """By hand. Each fit's hole is a cylinder through the plate. The countersink adds
    a cone's frustum, the nut pocket a hexagon prism, both less the hole they hold."""
    from datum import hardware

    def disc(d):
        return math.pi * d * d / 4

    gone = 0.0
    for screw in PLATE_ROWS:
        gone += sum(disc(size + correction) * thick for size in hardware.CLEARANCE[screw])
    hole = hardware.clearance("M3", "normal") + correction
    gone += disc(hole) * thick * 2  # the countersunk one and the nut one
    top = hardware.HEAD["M3"] + hardware.HEAD_ROOM + correction
    deep = (top - hole) / 2
    gone += math.pi * deep / 3 * ((top / 2) ** 2 + top / 2 * hole / 2 + (hole / 2) ** 2) - disc(hole) * deep
    flats = hardware.NUT["M3"][0] + hardware.NUT_ROOM + correction
    nut_deep = hardware.NUT["M3"][1] + hardware.NUT_DEPTH_ROOM
    gone += (math.sqrt(3) / 2 * flats * flats - disc(hole)) * nut_deep
    gone += disc(hardware.INSERT["M3"][0] + correction) * min(thick, hardware.insert_depth("M3"))
    return 60 * 96 * thick - gone


PANEL_TOP = (  # part, x, y on the top of the case
    ("oled", -30.0, 15.0),
    ("ultrasonic", 25.0, 20.0),
    ("joystick", 30.0, -18.0),
    ("button-6", -40.0, -22.0),
    ("button-6", -25.0, -22.0),
    ("led", -5.0, -22.0),
)


def kit_panel() -> Document:
    """The 3D test part: a case for an ESP32 project, open underneath. The top is the
    front panel, with the OLED, the ultrasonic sensor's eyes, the joystick, two buttons
    and an LED. The ESP32's USB-C port is in the left wall, the power module's jack and
    USB in the right one. Every hole and opening comes from the kit parts list."""
    from datum.model import FaceRef, Hollow, KitPart, Pull, Rectangle

    doc = Document()
    for name, size in (("width", "120"), ("depth", "80"), ("height", "30"), ("wall", "2.5")):
        doc.add_size(name, size)
    box = doc.add(Rectangle, name="Case", width=120, depth=80)
    doc.type_size(box.id, "width", "width")
    doc.type_size(box.id, "depth", "depth")
    pull = doc.add(Pull, name="Height", sketch=box.id, height=30)
    doc.type_size(pull.id, "height", "height")
    hollow = doc.add(Hollow, name="Open underneath", wall=2.5,
                     faces=(FaceRef((f"{pull.id}.start",), "Bottom"),))
    doc.type_size(hollow.id, "wall", "wall")
    top = FaceRef((f"{pull.id}.end",), "Top")
    for part, x, y in PANEL_TOP:
        doc.add(KitPart, part=part, x=x, y=y, on=top)
    doc.add(KitPart, part="esp32-usb", x=0, y=8, on=FaceRef((f"{pull.id}.side-left",), "Left"))
    doc.add(KitPart, part="power-module", x=0, y=10,
            on=FaceRef((f"{pull.id}.side-right",), "Right"))
    return doc


def kit_panel_volume(correction=0.0, wall=2.5) -> float:
    """By hand: the box less its inside, less every cut through one wall."""
    from datum import kit

    def area(cut):
        w, h = cut.width + correction, cut.height + correction
        if cut.shape == "circle":
            return math.pi * w * w / 4
        if cut.shape == "slot":
            return (w - h) * h + math.pi * h * h / 4
        return w * h

    parts = [p for p, _, _ in PANEL_TOP] + ["esp32-usb", "power-module"]
    gone = sum(area(c) * wall for p in parts for c in kit.PARTS[p].cuts)
    inside = (120 - 2 * wall) * (80 - 2 * wall) * (30 - wall)
    return 120 * 80 * 30 - inside - gone


def bracket_volume(height, depth, width, thick, radius, hole) -> float:
    """By hand: the L's side view times its width, plus the inside corner's fill,
    less four holes through the thickness."""
    side = depth * thick + (height - thick) * thick + radius * radius * (1 - math.pi / 4)
    return side * width - 4 * math.pi * hole * hole / 4 * thick


def _bracket(tools) -> None:
    """The stage 2 test part: the L-shaped bracket, whose holes and rounded inside
    corner have to stay where they belong when its sizes change."""
    window, viewer = tools["window"], tools["viewer"]
    check, settle, picture, pick_step = tools["check"], tools["settle"], tools["picture"], tools["pick_step"]

    def holes():
        """Each 4.5 mm hole's middle, halfway between the circles at its two ends."""
        ends = set()
        for edge in window.result.part.edges().filter_by(GeomType.CIRCLE):
            if abs(edge.radius - 2.25) < 1e-6:
                c = edge.arc_center
                ends.add((round(c.X, 6), round(c.Y, 6), round(c.Z, 6)))
        found = []
        for keep in ((0, 2), (1, 2)):
            groups = {}
            for c in ends:
                groups.setdefault(tuple(round(c[k], 3) for k in keep), []).append(c)
            found += [tuple((a + b) / 2 for a, b in zip(*pair))
                      for pair in groups.values() if len(pair) == 2]
        return sorted(found)

    def where_holes_belong(h, d, w, t, r):
        base, upright, gap = (t + r + d) / 2, (t + r + h) / 2, 7.5
        return sorted([(base, t / 2, w / 2 - gap), (base, t / 2, w / 2 + gap),
                       (t / 2, upright, w / 2 - gap), (t / 2, upright, w / 2 + gap)])

    def right(sizes):
        made = window.result.part.volume
        want = bracket_volume(*sizes, 4.5)
        spots = holes()
        good = (window.result.failed_id is None and abs(made - want) < 0.01 and len(spots) == 4
                and all(math.dist(a, b) < 1e-4 for a, b in zip(spots, where_holes_belong(*sizes))))
        return good, f"{made:.2f} of {want:.2f} mm³, {len(spots)} holes"

    from datum.solver import solve

    window._use(l_bracket(), None)
    settle()
    viewer.set_view("Home")
    picture("29-l-bracket")
    check("the L-shaped bracket is fully fixed", solve(window.document.steps[0]).free == 0)
    check("its volume and holes match the sums by hand", *right((40, 50, 30, 4, 6)))
    for name, text in (("height", "60"), ("depth", "70"), ("width", "40"), ("thickness", "5"),
                       ("inside_radius", "8")):
        window.change_size(name, text)
    settle()
    picture("30-bracket-bigger")
    check("bigger, thicker and rounder, the holes and corner stay where they belong",
          *right((60, 70, 40, 5, 8)))
    refused = window.change_size("inside_radius", "80")  # bigger than the bracket
    settle()
    words = window.sizes.wrong.text()
    check("a named size that would break the sketch says which step, and changes nothing",
          not refused and "Side view" in words and window.document.size("inside_radius").value == 8,
          words)
    pick_step(2)
    picture("31-bracket-holes")


def _screw_holes(tools) -> None:
    """3A: holes for real screws, and the printer correction, from the window."""
    window, viewer = tools["window"], tools["viewer"]
    check, settle, picture, pick_step = tools["check"], tools["settle"], tools["picture"], tools["pick_step"]
    from datum.model import Holes

    window._use(hole_test_plate(), None)
    settle()
    viewer.set_view("Home")
    picture("32-hole-plate")
    viewer.set_view("Top")
    picture("32b-hole-plate-top")
    made = window.result.part.volume
    check("the hole test plate matches the sums by hand",
          window.result.failed_id is None and abs(made - hole_plate_volume()) < 0.01,
          f"{made:.2f} of {hole_plate_volume():.2f} mm³")

    def shown(name):
        return window.panel.form.isRowVisible(window.panel.boxes[name])

    pick_step(9)  # M3, normal
    step = window.document.steps[9]
    check("a screw hole's form has the screw and fit, and no diameter to type",
          step.screw == "M3" and shown("screw") and shown("style") and shown("fit")
          and not shown("diameter"))
    box = window.panel.boxes["style"]
    box.setCurrentIndex(box.findData("insert"))
    settle()
    step = window.document.steps[9]
    check("picking an insert makes the hole just deeper than the insert, and hides the fit",
          step.style == "insert" and not step.through and abs(step.depth - 6.7) < 1e-9
          and shown("depth") and not shown("fit") and window.result.failed_id is None,
          step.summary())
    picture("33-insert-form")
    window.actions_by_name["undo"].trigger()
    settle()
    box = window.panel.boxes["screw"]
    box.setCurrentIndex(box.findData("none"))
    settle()
    check("with no screw, the diameter is typed again",
          shown("diameter") and not shown("style") and not shown("fit"))
    window.actions_by_name["undo"].trigger()
    settle()

    check("the printer correction is in the Edit menu",
          window.actions_by_name["correction"] in window.menuBar().actions()[1].menu().actions())
    window.set_correction(0.2)
    settle()
    made = window.result.part.volume
    check("a printer correction makes every hole bigger",
          all(s.correction == 0.2 for s in window.document.steps if isinstance(s, Holes))
          and abs(made - hole_plate_volume(0.2)) < 0.01
          and "0.2 mm bigger" in window.statusBar().currentMessage(),
          f"{made:.2f} of {hole_plate_volume(0.2):.2f} mm³")
    window.actions_by_name["undo"].trigger()
    settle()
    check("and one undo takes it back", window.document.correction == 0
          and abs(window.result.part.volume - hole_plate_volume()) < 0.01)


def _kit_parts(tools) -> None:
    """3D: the ESP32 case made from kit parts, and the Kit part form."""
    window, viewer = tools["window"], tools["viewer"]
    check, settle, picture, pick_step = tools["check"], tools["settle"], tools["picture"], tools["pick_step"]
    from datum.model import KitPart

    window._use(kit_panel(), None)
    settle()
    viewer.set_view("Home")
    picture("34-esp32-case")
    viewer.set_view("Top")
    picture("34b-esp32-case-top")
    made = window.result.part.volume
    check("the ESP32 case matches the sums by hand",
          window.result.failed_id is None and abs(made - kit_panel_volume()) < 0.01,
          f"{made:.2f} of {kit_panel_volume():.2f} mm³")

    def shown(name):
        return window.panel.form.isRowVisible(window.panel.boxes[name])

    pick_step(3)  # the OLED
    viewer.set_view("Home")
    used = window.panel.used.text()
    check("a kit part's form has the part, what to cut and how far, and no depth",
          shown("part") and shown("cut") and shown("reach") and not shown("depth")
          and "not checked" in used and "Top" in used.title(), used)
    picture("35-kit-part-form")
    box = window.panel.boxes["part"]
    box.setCurrentIndex(box.findData("7seg-4"))
    settle()
    step = window.document.steps[3]
    check("picking another part swaps the cuts", step.part == "7seg-4"
          and window.result.failed_id is None, step.summary())
    window.actions_by_name["undo"].trigger()
    settle()
    box = window.panel.boxes["reach"]
    box.setCurrentIndex(box.findData("depth"))
    settle()
    check("cutting to a depth shows the depth", shown("depth"))
    window.actions_by_name["undo"].trigger()
    settle()

    window.set_correction(0.2)
    settle()
    made = window.result.part.volume
    check("the printer correction makes every kit cut bigger",
          all(s.correction == 0.2 for s in window.document.steps if isinstance(s, KitPart))
          and abs(made - kit_panel_volume(0.2)) < 0.01,
          f"{made:.2f} of {kit_panel_volume(0.2):.2f} mm³")
    window.actions_by_name["undo"].trigger()
    settle()

    action = window.actions_by_name["kitpart"]
    check("Kit part is in the Add menu",
          action.isEnabled() and action in window.menuBar().actions()[2].menu().actions())
    before = len(window.document.steps)
    action.trigger()  # nothing picked, so it goes on top
    settle()
    check("Add → Kit part puts one on top of the part",
          len(window.document.steps) == before + 1
          and isinstance(window.document.steps[-1], KitPart)
          and window.result.failed_id is None)
    picture("36-kit-part-added")


def _more_rules(tools) -> None:
    """2B part 2: touching, symmetrical and centred with the mouse, the pivot arm, and
    turning an older shape into a sketch."""
    window, viewer = tools["window"], tools["viewer"]
    press, check, settle, picture = tools["press"], tools["check"], tools["settle"], tools["picture"]
    click, key, pixel, pick_step = tools["click"], tools["key"], tools["pixel"], tools["pick_step"]
    mode, side = window.sketch_mode, window.sketch_panel

    def at(x, y):
        return pixel(mode.place, x, y)

    def rule(kind, *where):
        key(Qt.Key.Key_Escape)  # no tool: clicking picks
        for number, (x, y) in enumerate(where):
            click(at(x, y), more=number > 0)
        before = len(mode.sketch.rules)
        side.rule_buttons[kind].click()
        settle()
        return len(mode.sketch.rules) > before

    def centre_of(number):
        sketch = mode.sketch
        return sketch.where(sketch.piece(number).spots[0])

    def use(tool):
        while mode.tool or mode._clicks:  # put the last tool away first
            key(Qt.Key.Key_Escape)
        if tool:
            key(tool)

    window._use(Document(), None)
    settle()
    press("sketch")
    for x, y in ((-30, -10), (30, -10)):
        click(at(x, y))
    use(Qt.Key.Key_L)
    for x, y in ((0, -4), (0, 26)):
        click(at(x, y))
    use(Qt.Key.Key_C)
    for x, y in ((-15, 5), (15, 10), (5, 20)):  # on the grid, which clicks snap to
        click(at(x, y))
        click(at(x + 5, y))
    use(None)
    click(at(0, 15))
    key(Qt.Key.Key_G)
    pieces = mode.sketch.pieces
    check("draws a line, a guide and three circles",
          [p.kind for p in pieces] == ["line", "line", "circle", "circle", "circle"]
          and pieces[1].guide, f"{mode.sketch.summary()} {mode.message}")
    bottom, axis, left, right, high = (p.number for p in pieces)

    def guide_middle():
        ends = [mode.sketch.where(n) for n in mode.sketch.piece(axis).spots]
        return tuple((a + b) / 2 for a, b in zip(*ends))

    added = rule("touching", (-10, 5), (-20, -10))
    level = mode.sketch.where(mode.sketch.piece(bottom).spots[0])[1]
    gap = centre_of(left)[1] - level
    check("Touching puts a circle on a line, the same size",
          added and abs(gap - 5) < 1e-6 and mode.sketch.piece(left).radius == 5,
          mode.message or f"{gap:g} mm from the line")
    lx, ly = centre_of(left)
    added = rule("symmetrical", (lx + 5, ly), (20, 10), guide_middle())
    (lx, ly), (rx, ry) = centre_of(left), centre_of(right)
    gx = guide_middle()[0]
    check("Symmetrical mirrors two circles about a guide",
          added and abs(lx + rx - 2 * gx) < 1e-6 and abs(ly - ry) < 1e-6,
          mode.message or f"{lx:g}, {ly:g} and {rx:g}, {ry:g}")
    gx, gy = guide_middle()
    added = rule("centred", (10, 20), (gx, gy + 8))
    check("Centred puts a circle in the middle of a line",
          added and math.dist(centre_of(high), guide_middle()) < 1e-6,
          mode.message or str(centre_of(high)))
    table = side.rules
    words = [table.item(row, 0).text() for row in range(table.rowCount())]
    check("the rules say what they hold, in words",
          any(w.startswith("Touching:") for w in words)
          and any(w.startswith("Symmetrical:") and " about guide line" in w for w in words)
          and any(w.startswith("Centred:") and "in the middle of" in w for w in words),
          " / ".join(words))
    picture("25-touching-rules")
    window.sketch_panel.cancel_asked.emit()
    settle()

    window._use(pivot_arm(), None)
    settle()
    viewer.set_view("Home")
    picture("26-pivot-arm")
    from datum.solver import solve

    check("the pivot arm is fully fixed", solve(window.document.steps[0]).free == 0)
    made = window.result.part.volume
    right = arm_volume(60, 24, 14, [8, 4, 6, 2, 2], 6)
    check("the arm's volume matches the sum by hand", abs(made - right) < 0.01,
          f"{made:.2f} of {right:.2f} mm³")
    window.change_size("arm_length", "80")
    window.change_size("big_end", "30")
    settle()
    picture("27-arm-longer")
    made = window.result.part.volume
    right = arm_volume(80, 30, 14, [8, 4, 6, 2, 2], 6)
    check("a longer arm with a bigger end still touches at both ends",
          window.result.failed_id is None and abs(made - right) < 0.01,
          f"{made:.2f} of {right:.2f} mm³")

    from datum.model import EdgeRef, Pull, Rectangle, Round

    doc = Document()
    rect = doc.add(Rectangle, width=60, depth=40)
    pull = doc.add(Pull, sketch=rect.id, height=8)
    doc.add(Round, edges=(EdgeRef((f"{pull.id}.side-low",), (f"{pull.id}.side-right",)),),
            radius=6)
    window._use(doc, None)
    settle()
    before = window.result.part.volume
    pick_step(0)
    check("an older shape offers Make it a sketch", window.panel.sketch_button.isVisible())
    window.panel.sketch_button.click()
    settle()
    first = window.document.steps[0]
    made = window.result.part.volume
    check("Make it a sketch keeps the same part, and the rounded corner",
          first.kind == "sketch" and window.result.failed_id is None and abs(made - before) < 0.01,
          window.panel.problem.text() or f"{first.kind}, {made:.2f} of {before:.2f} mm³")
    pick_step(0)
    picture("28-made-a-sketch")
    window.panel.repick_button.click()
    settle()
    check("and it opens fully fixed", mode.active and mode.solved.free == 0, side.status.text())
    window.sketch_panel.cancel_asked.emit()
    settle()
    press("undo")
    check("undo turns it back", window.document.steps[0].kind == "rectangle"
          and window.result.failed_id is None)
    pick_step(0)
    check("and shows the rectangle's own sizes again", "width" in window.panel.boxes,
          ", ".join(window.panel.boxes))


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
        detail = ", ".join(str(detail).splitlines())
        lines.append(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}".rstrip())

    hidden = []  # errors in the window that only went to the log

    def caught(kind, error, trace):
        hidden.append("".join(traceback.format_exception(kind, error, trace))[-600:])
        sys.__excepthook__(kind, error, trace)

    sys.excepthook = caught
    messy = []  # pictures with bits of old text left in the side panel
    widths = set()  # of the side panel, which shouldn't change with what it says

    def picture(name):
        settle()
        widths.add(window.side.width())
        shot = window.screen().grabWindow(window.winId())
        shot.save(str(out / f"{name}.png"))
        image = shot.toImage()
        # Nothing belongs below the last button, so it should all be one colour there.
        button = window.panel.delete_button
        if button.isVisible():
            ratio = image.width() / window.width()
            edge = button.mapTo(window, QPoint(0, button.height()))
            area = button.visibleRegion().boundingRect()
            bottom = window.panel.mapTo(window, QPoint(0, window.panel.height())).y()
            if area.height() == button.height():
                colours = {
                    image.pixelColor(x, y).name()
                    for y in range(round((edge.y() + 6) * ratio), round((bottom - 3) * ratio))
                    for x in range(round((edge.x() + 4) * ratio),
                                   round((edge.x() + button.width() - 4) * ratio))
                }
                if len(colours) > 1:
                    messy.append(name)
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
        if window.sketcher.active:
            key(Qt.Key.Key_Return)  # just place it, to type its sizes

    def key(which, text=""):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            app.sendEvent(viewer, QKeyEvent(kind, which, Qt.KeyboardModifier.NoModifier, text))
        settle()

    def pixel(place, x, y):
        return viewer.pixel_of(*place.point(x, y))

    def drag_on(place, start, end):
        """Drag from one spot to another on the face being drawn on."""
        drag(pixel(place, *start), pixel(place, *end))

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

        hidden = [
            action.text()
            for bar in window.findChildren(QToolBar)
            for action in bar.actions()
            if action.text() and not bar.widgetForAction(action).isVisible()
        ]
        check("every button fits on the toolbars", not hidden, ", ".join(hidden))

        def color_at(point):
            settle()
            image = window.screen().grabWindow(window.winId()).toImage()
            spot = viewer.mapTo(window, point.toPoint())
            ratio = image.width() / window.width()
            return image.pixelColor(round(spot.x() * ratio), round(spot.y() * ratio))

        viewer.set_view("Home")
        click(corner)
        top = viewer.pixel_of(0, 0, 20)  # the middle of the top face
        grey = color_at(top)
        check("the box is visible", grey.lightness() > 85, grey.name())

        click(top)
        orange = color_at(top)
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
        orange = color_at(centre)
        check("faces still light up after exporting", orange.red() > orange.blue() + 60, label())
        window._use(Document(), None)
        check("opens the same design again", window.open_from(plate) and window.document.steps == steps)
        settle()
        again = window.result.part.volume
        check("and the same part", abs(again - right) < 0.01, f"{again:.2f} mm³")

        _make_case(locals())
        _make_motor_plate(locals())
        _finish_case(locals())
        _name_sizes(locals())
        _smart_sketch(locals())
        _more_rules(locals())
        _bracket(locals())
        _screw_holes(locals())
        _kit_parts(locals())
        check("the side panel keeps its width", max(widths) - min(widths) <= 10,
              f"{min(widths)} to {max(widths)} of {window.width()}")
        check("no bits of old text are left behind", not messy, ", ".join(messy))
        check("nothing went wrong out of sight", not hidden, hidden[0] if hidden else "")
    except Exception:
        failed += 1
        lines.append("FAIL  crashed\n" + traceback.format_exc())

    lines.append(f"{'FAILED' if failed else 'ALL PASSED'}  screen scale {viewer.devicePixelRatioF()}")
    report = "\n".join(lines)
    (out / "report.txt").write_text(report + "\n", encoding="utf-8")
    return 1 if failed else 0
