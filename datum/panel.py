"""The right-hand side: the list of steps, and the sizes of the chosen one."""


from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from datum.hardware import SCREWS
from datum.kit import PARTS
from datum.model import LONGEST_NAME
from datum.model import RULE_LIMITS
from datum.size_box import CornerTable, RuleTable, SizeBox, names_model, wrap
from datum.solver import describe_rule

MEASURE_HINT = (
    "Click a corner, edge or face. Then click another to measure between them, "
    "or empty space to start again."
)
STEP_ID = Qt.ItemDataRole.UserRole
STEP_NAME = STEP_ID + 1
PROBLEM, WAITING = "#c0392b", "#b9770e"

START_HINT = "Click Rectangle or Circle, then drag to draw your first shape."

# Setting name and label. {u} and {v} are the across and up directions of the face
# it's drawn on: X and Y on the ground, X and Z on the front of a case.
FORMS = {
    "rectangle": [
        ("width", "Size along {u}"),
        ("depth", "Size along {v}"),
        ("x", "Centre {u}"),
        ("y", "Centre {v}"),
    ],
    "circle": [("diameter", "Diameter"), ("x", "Centre {u}"), ("y", "Centre {v}")],
    "slot": [
        ("length", "Length"),
        ("width", "Width"),
        ("turn", "Turned"),
        ("x", "Centre {u}"),
        ("y", "Centre {v}"),
    ],
    "polygon": [
        ("sides", "Sides"),
        ("size", "Flat to flat"),
        ("turn", "Turned"),
        ("x", "Centre {u}"),
        ("y", "Centre {v}"),
    ],
    "sketch": [("rules", "")],
    "outline": [("corners", ""), ("x", "Move along {u}"), ("y", "Move along {v}")],
    "line": [
        ("x", "Start {u}"),
        ("y", "Start {v}"),
        ("x2", "End {u}"),
        ("y2", "End {v}"),
    ],
    "pull": [("height", "Height")],
    "pocket": [("reach", "How far"), ("depth", "Depth")],
    "round": [("radius", "Radius")],
    "chamfer": [("size", "Size")],
    "hollow": [("wall", "Wall thickness")],
    "repeat": [
        ("way", "Pattern"),
        ("columns", "Columns ({u})"),
        ("rows", "Rows ({v})"),
        ("spacing_x", "Spacing {u}"),
        ("spacing_y", "Spacing {v}"),
        ("count", "How many"),
        ("x", "Middle {u}"),
        ("y", "Middle {v}"),
        ("angle", "Spread over"),
    ],
    "mirror": [("what", "Copy"), ("across", "Direction"), ("at", "Mirror line at")],
    "kitpart": [
        ("part", "Part"),
        ("cut", "Cut"),
        ("reach", "How far"),
        ("depth", "Depth"),
        ("turn", "Turned"),
        ("x", "Centre {u}"),
        ("y", "Centre {v}"),
    ],
    "holes": [
        ("screw", "Screw"),
        ("style", "Hole for"),
        ("fit", "Fit"),
        ("diameter", "Diameter"),
        ("through", "All the way through"),
        ("depth", "Depth"),
        ("columns", "Columns ({u})"),
        ("rows", "Rows ({v})"),
        ("spacing_x", "Spacing {u}"),
        ("spacing_y", "Spacing {v}"),
        ("x", "Centre {u}"),
        ("y", "Centre {v}"),
    ],
}
CHOICES = {
    "depth": "To a depth",
    "wall": "Through one wall",
    "all": "All the way through",
    "rows": "Rows",
    "circle": "Around a circle",
    "part": "The whole part",
    "step": "Just that step",
    "x": "Left to right (X)",
    "y": "Front to back (Y)",
    "z": "Top to bottom (Z)",
    "none": "None, type it",
    **{screw: screw for screw in SCREWS},
    "plain": "Just the screw",
    "countersunk": "Countersunk",
    "nut": "Screw and nut",
    "insert": "Heat-set insert",
    "both": "Screw holes and openings",
    "holes": "Just the screw holes",
    "openings": "Just the openings",
    **{name: part.title for name, part in PARTS.items()},
    "close": "Close",
    "normal": "Normal",
    "loose": "Loose",
}
COUNTS = ("columns", "rows", "sides", "count")
AXES = {
    "": ("X", "Y"),
    "Top": ("X", "Y"),
    "Bottom": ("X", "Y"),
    "Front": ("X", "Z"),
    "Back": ("X", "Z"),
    "Left": ("Y", "Z"),
    "Right": ("Y", "Z"),
}


def _show_depth(step) -> bool:
    if step.kind == "holes":
        return not step.through
    return step.kind not in ("pocket", "kitpart") or step.reach == "depth"


def _in_rows(step) -> bool:
    return step.kind != "repeat" or step.way == "rows"


def _has_screw(step) -> bool:
    return getattr(step, "screw", "none") != "none"


SHOW_WHEN = {
    "depth": _show_depth,
    "diameter": lambda step: not _has_screw(step),
    "style": _has_screw,
    "fit": lambda step: _has_screw(step) and step.style != "insert",
    "columns": _in_rows,
    "rows": _in_rows,
    "spacing_x": lambda step: _in_rows(step) and step.columns > 1,
    "spacing_y": lambda step: _in_rows(step) and step.rows > 1,
}


def _show_row(name, step) -> bool:
    if step.kind == "repeat" and name in ("count", "x", "y", "angle"):
        return step.way == "circle"
    return SHOW_WHEN.get(name, lambda _: True)(step)


for _form in ("rectangle", "circle", "slot", "polygon", "outline"):
    FORMS[_form].append(("guide", "Guide only"))


class ChoiceBox(QComboBox):
    def __init__(self, names):
        super().__init__()
        for name in names:
            self.addItem(CHOICES[name], name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # Its longest choice mustn't make the whole panel wider.
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(6)

    def wheelEvent(self, event):
        event.ignore()  # scrolling past it must not change the part


def _drawing_of(step, steps):
    """The drawing or holes that a copy comes from in the end."""
    while step is not None:
        needs = getattr(step, "sketch", getattr(step, "target", None))
        if needs is None:
            return step
        step = next((s for s in steps if s.id == needs), None)
    return None


TURNS_INTO = ("rectangle", "circle", "slot", "polygon", "outline")  # see convert.py


def used_text(step, steps) -> tuple[str, str]:
    """What the step was told to use, and the button that changes it."""
    if step.kind in ("repeat", "mirror"):
        if step.kind == "mirror" and step.what == "part":
            return "", ""
        number, target = next((n, s) for n, s in enumerate(steps, 1) if s.id == step.target)
        return f"Copies step {number}: {target.called}, {target.summary()}", ""
    if step.kind in ("round", "chamfer"):
        return f"Edges: {len(step.edges)}", "Use the picked edges"
    if step.kind == "hollow":
        names = ", ".join(face.label.lower() for face in step.faces)
        return f"Open side: {names}", "Open the picked faces"
    if step.kind == "holes" and step.on is None:
        return "Drilled from: the top of the part", "Move to the picked face"
    if step.kind == "kitpart":
        part = PARTS[step.part]
        where = f"the {step.on.label.lower()} face" if step.on else "the top of the part"
        words = [f"Cut into: {where}", part.note]
        if not part.checked:
            words.append("Sizes from the datasheet, not checked on my parts yet.")
        return "\n".join(w for w in words if w), "Move to the picked face"
    if step.kind == "sketch":
        where = f"the {step.on.label.lower()} face" if step.on else "the ground"
        return f"Drawn on: {where}. Double-click a size to change it.", "Change the sketch"
    if hasattr(step, "on"):
        where = f"the {step.on.label.lower()} face" if step.on else "the ground"
        word = "Drilled from" if step.kind == "holes" else "Drawn on"
        return f"{word}: {where}", "Move to the picked face"
    return "", ""


class _NameEditor(QStyledItemDelegate):
    """Typing over a step in the list changes its name, not its number or sizes."""

    renamed = Signal(int, str)

    def createEditor(self, parent, _option, index):
        editor = QLineEdit(parent)
        editor.setPlaceholderText("Name this step")
        editor.setText(index.data(STEP_NAME))
        editor.setMaxLength(LONGEST_NAME)
        return editor

    def setEditorData(self, editor, index):
        pass  # filled in once, so a rebuild finishing can't wipe what's being typed

    def setModelData(self, editor, _model, index):
        self.renamed.emit(index.data(STEP_ID), editor.text())


class StepList(QListWidget):
    """The steps. Tick to switch on and off, double-click to rename, drag to move."""

    moved = Signal(int, int)  # step id, its new place counting from 0
    switched = Signal(int, bool)  # step id, on or off
    renamed = Signal(int, str)
    delete_asked = Signal(int)

    def __init__(self):
        super().__init__()
        self._dragged = None
        self.setMinimumHeight(150)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self._editor = _NameEditor(self)
        self._editor.renamed.connect(self.renamed)
        self.setItemDelegate(self._editor)
        self.itemChanged.connect(self._on_tick)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(
            lambda spot: self.menu().exec(self.viewport().mapToGlobal(spot))
            if self.itemAt(spot)
            else None
        )
        for keys, by in (("Alt+Up", -1), ("Alt+Down", 1)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda by=by: self.nudge(by))

    def show_steps(self, steps, chosen_id, failed_id, waiting) -> None:
        """`waiting` are the ids of steps left out because of another step."""
        self.blockSignals(True)
        # Reuse the rows when it's the same steps, so a name being typed stays open.
        if [self.item(row).data(STEP_ID) for row in range(self.count())] != [s.id for s in steps]:
            self.clear()
            for step in steps:
                item = QListWidgetItem()
                item.setData(STEP_ID, step.id)
                flag = Qt.ItemFlag
                item.setFlags(
                    flag.ItemIsEnabled | flag.ItemIsSelectable | flag.ItemIsEditable
                    | flag.ItemIsUserCheckable | flag.ItemIsDragEnabled
                )
                self.addItem(item)
        current = None
        for row, step in enumerate(steps):
            item, note, look = self.item(row), "", None
            if step.off:
                note = " (off)"
                look = self.palette().color(
                    QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text
                )
            elif step.id == failed_id:
                note, look = " (problem)", QColor(PROBLEM)
            elif step.id in waiting:
                note, look = " (left out)", QColor(WAITING)
            item.setText(f"{row + 1}.  {step.called}{note}   {step.summary()}")
            item.setToolTip(f"{step.title}, {step.summary()}")
            item.setData(STEP_NAME, step.name)
            item.setData(Qt.ItemDataRole.ForegroundRole, look)
            item.setCheckState(Qt.CheckState.Unchecked if step.off else Qt.CheckState.Checked)
            if step.id == chosen_id:
                current = item
        if current is not self.currentItem() or current is None:
            self.setCurrentItem(current)
            if current is None:
                self.clearSelection()
        self.blockSignals(False)

    def _on_tick(self, item) -> None:
        self.switched.emit(item.data(STEP_ID), item.checkState() == Qt.CheckState.Checked)

    def menu(self) -> QMenu:
        """What right-clicking the current step offers."""
        item, menu = self.currentItem(), QMenu(self)
        step_id, row = item.data(STEP_ID), self.currentRow()
        on = item.checkState() == Qt.CheckState.Checked
        menu.addAction("Rename\tF2", lambda: self.editItem(self.currentItem()))
        menu.addAction(
            "Switch off" if on else "Switch on", lambda: self.switched.emit(step_id, not on)
        )
        menu.addSeparator()
        up = menu.addAction("Move up\tAlt+Up", lambda: self.nudge(-1))
        up.setEnabled(row > 0)
        down = menu.addAction("Move down\tAlt+Down", lambda: self.nudge(1))
        down.setEnabled(row < self.count() - 1)
        menu.addSeparator()
        menu.addAction("Delete", lambda: self.delete_asked.emit(step_id))
        return menu

    def nudge(self, by) -> None:
        row = self.currentRow() + by
        if self.currentItem() and 0 <= row < self.count():
            self.moved.emit(self.currentItem().data(STEP_ID), row)

    # --- dragging a step to a new place --------------------------------------

    def startDrag(self, actions) -> None:
        self._dragged = self.currentItem().data(STEP_ID) if self.currentItem() else None
        super().startDrag(actions)

    def place_at(self, y) -> int:
        """Which gap between the rows is nearest, counting from 0."""
        middles = [self.visualItemRect(self.item(row)).center().y() for row in range(self.count())]
        return sum(middle < y for middle in middles)

    def dropEvent(self, event) -> None:
        """Only say what was asked for. The design decides if the step can go there."""
        event.setDropAction(Qt.DropAction.IgnoreAction)  # so Qt doesn't move the row itself
        event.accept()
        if event.source() is self:
            self.drop_at(self._dragged, event.position().y())

    def drop_at(self, step_id, y) -> None:
        place = self.place_at(y)
        ids = [self.item(row).data(STEP_ID) for row in range(self.count())]
        if step_id in ids:
            place -= ids.index(step_id) < place  # it leaves a gap behind
            # Once Qt has finished with the drag, because this redraws the list.
            QTimer.singleShot(0, lambda: self.moved.emit(step_id, place))


class _Details(QScrollArea):
    """As tall as what's inside if there's room. On a small screen it scrolls."""

    def __init__(self, inside):
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.setWidgetResizable(True)
        self.setWidget(inside)
        for part in (inside, self.viewport()):
            part.setAutoFillBackground(False)  # the same colour as the tab around it
        inside.installEventFilter(self)

    def sizeHint(self):
        return self.widget().sizeHint()

    def minimumSizeHint(self):
        small = self.widget().minimumSizeHint()
        small.setHeight(min(small.height(), 120))
        return small

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # At 125% scaling, a sliver of the old text stays behind along the edge.
        self.parentWidget().update()


class StepPanel(QWidget):
    chosen = Signal(object)  # step id, or None
    moved = Signal(int, int)  # step id, its new place counting from 0
    edited = Signal(int, str, object)  # step id, setting name, new value
    typed = Signal(int, str, str)  # step id, setting name, a number or sum to work out
    delete_asked = Signal(int)
    repick_asked = Signal(int)  # use what's picked in the 3D view for this step
    to_sketch_asked = Signal(int)  # turn an older shape into a sketch with rules

    def __init__(self):
        super().__init__()
        self.setMinimumWidth(270)
        self._step = None
        self.boxes = {}
        self.size_names = names_model(self)

        self.list = StepList()
        self.list.currentItemChanged.connect(self._on_choose)
        self.list.moved.connect(self.moved)
        self.list.delete_asked.connect(self.delete_asked)
        self.list.renamed.connect(lambda step_id, name: self.edited.emit(step_id, "name", name))
        self.list.switched.connect(lambda step_id, on: self.edited.emit(step_id, "off", not on))
        self.measured = QLabel()
        self.measured.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.measured.setStyleSheet(
            "background: #24303d; color: #ffffff; border-radius: 4px; padding: 8px"
        )
        self.measured.hide()
        self.title = QLabel()
        self.title.setStyleSheet("font-weight: bold")
        self.form = QFormLayout()
        self.problem = QLabel()
        self.missing = QLabel()
        self.used = QLabel()
        self.wrong = QLabel()  # why the size just typed can't be used
        self.wrong.hide()
        self.repick_button = QPushButton()
        self.repick_button.clicked.connect(lambda: self.repick_asked.emit(self._step.id))
        self.sketch_button = QPushButton("Make it a sketch")
        self.sketch_button.setToolTip(
            "The same shape as a sketch, held by rules, so you can add touching, "
            "symmetrical and the other rules to it."
        )
        self.sketch_button.clicked.connect(lambda: self.to_sketch_asked.emit(self._step.id))
        self.delete_button = QPushButton("Delete this step")
        self.delete_button.clicked.connect(lambda: self.delete_asked.emit(self._step.id))

        inside = QWidget()
        details = QVBoxLayout(inside)
        details.setContentsMargins(0, 0, 0, 0)
        layout = QVBoxLayout(self)
        for label in (
            self.title, self.problem, self.missing, self.used, self.measured, self.wrong
        ):
            wrap(label)
        self.problem.setStyleSheet(f"color: {PROBLEM}")
        self.wrong.setStyleSheet(f"color: {PROBLEM}")
        layout.addWidget(self.measured)
        layout.addWidget(self.list, 1)
        for label in (self.problem, self.missing, self.title, self.used):
            details.addWidget(label)
        details.addWidget(self.repick_button)
        details.addWidget(self.wrong)
        details.addLayout(self.form)
        details.addWidget(self.sketch_button)
        details.addWidget(self.delete_button)
        details.addStretch(1)
        layout.addWidget(_Details(inside))

    def show_reading(self, reading) -> None:
        """The answer from the Measure tool. None hides the box."""
        self.measured.setVisible(reading is not None)
        if reading is not None:
            rows = [f"{name}:  {answer}" for name, answer in reading.rows]
            self.measured.setText("\n".join([reading.title, *rows]))

    def show_steps(self, steps, chosen_id, failed_id, problem, waiting=(), missing=()) -> None:
        """`missing` says what the `waiting` steps are waiting for."""
        self.list.show_steps(steps, chosen_id, failed_id, waiting)
        chosen = next((step for step in steps if step.id == chosen_id), None)
        self.missing.setText("\n\n".join(missing))
        self.missing.setVisible(bool(missing))
        self.missing.setStyleSheet(f"color: {WAITING}")

        if failed_id is not None:
            number = next(n for n, s in enumerate(steps, start=1) if s.id == failed_id)
            problem = f"Step {number}: {problem}"
            if any(not step.off and step.id not in waiting for step in steps[number:]):
                problem += " The steps after it are waiting."
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self._show_form(chosen, steps)
        boxes = self.boxes.values()
        self.wrong.setVisible(any(isinstance(box, SizeBox) and box.refused for box in boxes))

    def refuse(self, setting, why) -> None:
        """What was typed can't be used. Leave it there to be put right."""
        box = self.boxes.get(setting)
        if isinstance(box, SizeBox):
            box.refuse(why)
        self.wrong.setText(why)
        self.wrong.show()

    def _show_form(self, step, steps) -> None:
        new_form = (step is None or self._step is None or step.id != self._step.id
                    or step.kind != self._step.kind)  # Make it a sketch keeps the number
        self._step = step
        if new_form:
            self._make_form(step)
        self.delete_button.setVisible(step is not None)
        self.sketch_button.setVisible(step is not None and step.kind in TURNS_INTO)
        used, button = used_text(step, steps) if step else ("", "")
        self.used.setText(used)
        self.used.setVisible(bool(used))
        self.repick_button.setText(button)
        self.repick_button.setVisible(bool(button))
        if step is None:
            self.title.setText("Click a step to change its sizes." if steps else START_HINT)
            return
        self.title.setText(f"{step.name} ({step.title})" if step.name else step.title)
        on = getattr(_drawing_of(step, steps), "on", None)
        across, up = AXES.get(on.label if on else "", ("across", "up"))
        for name, label in FORMS[step.kind]:
            if name == "corners":
                self.boxes[name].show_corners(step, across, up)
            elif name == "rules":
                self.boxes[name].show_rules([
                    (r.number, describe_rule(r, step), r.value,
                     step.sum_for(f"rules.{r.number}.value"), None)
                    for r in step.rules if r.kind in RULE_LIMITS
                ])
            else:
                self.form.labelForField(self.boxes[name]).setText(label.format(u=across, v=up))
        for name, box in self.boxes.items():
            if name in ("corners", "rules"):
                continue
            box.blockSignals(True)
            if isinstance(box, QCheckBox):
                box.setChecked(getattr(step, name))
            elif isinstance(box, ChoiceBox):
                box.setCurrentIndex(box.findData(getattr(step, name)))
            else:
                box.show_size(getattr(step, name), step.sum_for(name))
            box.blockSignals(False)
            self.form.setRowVisible(box, _show_row(name, step))

    def _make_form(self, step) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self.boxes = {}
        if step is None:
            return
        for name, label in FORMS[step.kind]:
            if name == "rules":
                box = RuleTable(self.size_names)
                box.typed.connect(lambda number, text: self._on_type(f"rules.{number}.value", text))
                self.boxes[name] = box
                self.form.addRow(box)
                continue
            if name == "corners":
                box = CornerTable(self.size_names)
                box.typed.connect(self._on_type)
                self.boxes[name] = box
                self.form.addRow(box)
                continue
            if name in ("through", "guide"):
                box = QCheckBox()
                box.toggled.connect(lambda value, n=name: self._on_edit(n, value))
            elif name in getattr(step, "choices", {}):
                box = ChoiceBox(step.choices[name])
                box.currentIndexChanged.connect(
                    lambda _, n=name, b=box: self._on_edit(n, b.currentData())
                )
            else:
                unit = "" if name in COUNTS else "°" if name in ("turn", "angle") else " mm"
                box = SizeBox(*step.limits[name], unit, self.size_names)
                box.valueChanged.connect(lambda value, n=name: self._on_edit(n, value))
                box.typed.connect(lambda text, n=name: self._on_type(n, text))
            self.boxes[name] = box
            self.form.addRow(label, box)

    def focus_first(self) -> None:
        """Ready to type the exact size of something just drawn."""
        box = next(iter(self.boxes.values()), None)
        if isinstance(box, SizeBox):
            box.setFocus()
            box.selectAll()

    def _on_edit(self, name, value) -> None:
        self.edited.emit(self._step.id, name, value)

    def _on_type(self, name, text) -> None:
        self.typed.emit(self._step.id, name, text)

    def _on_choose(self, item, _previous) -> None:
        self.chosen.emit(item.data(STEP_ID) if item else None)
