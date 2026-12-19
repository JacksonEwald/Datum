"""Drives the real window with a fake mouse: `python -m datum --selftest <folder>`.

Writes a report and screenshots to the folder, and returns 1 if anything failed.
The packaged Windows program runs this too, before I download it.
"""

import math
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
    except Exception:
        failed += 1
        lines.append("FAIL  crashed\n" + traceback.format_exc())

    lines.append(f"{'FAILED' if failed else 'ALL PASSED'}  screen scale {viewer.devicePixelRatioF()}")
    report = "\n".join(lines)
    (out / "report.txt").write_text(report + "\n", encoding="utf-8")
    return 1 if failed else 0
