"""The right-hand side: the list of steps, and the sizes of the chosen one."""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

START_HINT = "Click Rectangle or Circle to draw your first shape."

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
    "pull": [("height", "Height")],
    "pocket": [("reach", "How far"), ("depth", "Depth")],
    "round": [("radius", "Radius")],
    "chamfer": [("size", "Size")],
    "hollow": [("wall", "Wall thickness")],
    "holes": [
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
}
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
    return step.kind != "pocket" or step.reach == "depth"


SHOW_WHEN = {
    "depth": _show_depth,
    "spacing_x": lambda step: step.columns > 1,
    "spacing_y": lambda step: step.rows > 1,
}


def _is_undo_key(event) -> bool:
    return event.type() == QEvent.Type.ShortcutOverride and (
        event.matches(QKeySequence.StandardKey.Undo)
        or event.matches(QKeySequence.StandardKey.Redo)
    )


class _Careful:
    """Number box manners: no accidental changes, and Ctrl+Z always undoes the design."""

    def _behave(self):
        self.setKeyboardTracking(False)  # wait for Enter or Tab, not every digit
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.lineEdit().installEventFilter(self)

    def wheelEvent(self, event):
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()

    # Both the box and the text inside it try to keep Ctrl+Z for themselves.
    def eventFilter(self, watched, event):
        if _is_undo_key(event):
            event.ignore()
            return True
        return super().eventFilter(watched, event)

    def event(self, event):
        if _is_undo_key(event):
            event.ignore()
            return True
        return super().event(event)


class SizeBox(_Careful, QDoubleSpinBox):
    def __init__(self, low, high):
        super().__init__()
        self.setDecimals(2)
        self.setRange(low, high)
        self.setSuffix(" mm")
        self._behave()

    def textFromValue(self, value):
        text = super().textFromValue(value)
        point = self.locale().decimalPoint()
        return text.rstrip("0").rstrip(point) if point in text else text


class CountBox(_Careful, QSpinBox):
    def __init__(self, low, high):
        super().__init__()
        self.setRange(low, high)
        self._behave()


class ChoiceBox(QComboBox):
    def __init__(self, names):
        super().__init__()
        for name in names:
            self.addItem(CHOICES[name], name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event):
        event.ignore()  # scrolling past it must not change the part


def used_text(step) -> tuple[str, str]:
    """What the step was told to use, and the button that changes it."""
    if step.kind in ("round", "chamfer"):
        return f"Edges: {len(step.edges)}", "Use the picked edges"
    if step.kind == "hollow":
        names = ", ".join(face.label.lower() for face in step.faces)
        return f"Open side: {names}", "Open the picked faces"
    if step.kind == "holes" and step.on is None:
        return "Drilled from: the top of the part", "Move to the picked face"
    if hasattr(step, "on"):
        where = f"the {step.on.label.lower()} face" if step.on else "the ground"
        word = "Drilled from" if step.kind == "holes" else "Drawn on"
        return f"{word}: {where}", "Move to the picked face"
    return "", ""


class StepPanel(QWidget):
    chosen = Signal(object)  # step id, or None
    edited = Signal(int, str, object)  # step id, setting name, new value
    delete_asked = Signal(int)
    repick_asked = Signal(int)  # use what's picked in the 3D view for this step

    def __init__(self):
        super().__init__()
        self.setMinimumWidth(270)
        self._step = None
        self.boxes = {}

        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_choose)
        self.title = QLabel()
        self.title.setStyleSheet("font-weight: bold")
        self.form = QFormLayout()
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.problem.setStyleSheet("color: #c0392b")
        self.used = QLabel()
        self.used.setWordWrap(True)
        self.repick_button = QPushButton()
        self.repick_button.clicked.connect(lambda: self.repick_asked.emit(self._step.id))
        self.delete_button = QPushButton("Delete this step")
        self.delete_button.clicked.connect(lambda: self.delete_asked.emit(self._step.id))

        layout = QVBoxLayout(self)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.problem)
        layout.addWidget(self.title)
        layout.addWidget(self.used)
        layout.addWidget(self.repick_button)
        layout.addLayout(self.form)
        layout.addWidget(self.delete_button)
        layout.addStretch(1)

    def show_steps(self, steps, chosen_id, failed_id, problem) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        chosen = None
        for number, step in enumerate(steps, start=1):
            item = QListWidgetItem(f"{number}.  {step.title}   {step.summary()}")
            item.setData(Qt.ItemDataRole.UserRole, step.id)
            if step.id == failed_id:
                item.setText(f"{item.text()}   (problem)")
                item.setForeground(QColor("#c0392b"))
            self.list.addItem(item)
            if step.id == chosen_id:
                self.list.setCurrentItem(item)
                chosen = step
        self.list.blockSignals(False)

        if failed_id is not None:
            number = next(n for n, s in enumerate(steps, start=1) if s.id == failed_id)
            problem = f"Step {number}: {problem}"
            if number < len(steps):
                problem += " The steps after it are waiting."
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self._show_form(chosen, bool(steps))

    def _show_form(self, step, any_steps) -> None:
        new_form = step is None or self._step is None or step.id != self._step.id
        self._step = step
        if new_form:
            self._make_form(step)
        self.delete_button.setVisible(step is not None)
        used, button = used_text(step) if step else ("", "")
        self.used.setText(used)
        self.used.setVisible(bool(used))
        self.repick_button.setText(button)
        self.repick_button.setVisible(bool(button))
        if step is None:
            self.title.setText("Click a step to change its sizes." if any_steps else START_HINT)
            return
        self.title.setText(step.title)
        on = getattr(step, "on", None)
        across, up = AXES.get(on.label if on else "", ("across", "up"))
        for name, label in FORMS[step.kind]:
            self.form.labelForField(self.boxes[name]).setText(label.format(u=across, v=up))
        for name, box in self.boxes.items():
            box.blockSignals(True)
            if isinstance(box, QCheckBox):
                box.setChecked(getattr(step, name))
            elif isinstance(box, ChoiceBox):
                box.setCurrentIndex(box.findData(getattr(step, name)))
            else:
                box.setValue(getattr(step, name))
            box.blockSignals(False)
            self.form.setRowVisible(box, SHOW_WHEN.get(name, lambda _: True)(step))

    def _make_form(self, step) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self.boxes = {}
        if step is None:
            return
        for name, label in FORMS[step.kind]:
            if name == "through":
                box = QCheckBox()
                box.toggled.connect(lambda value, n=name: self._on_edit(n, value))
            elif name == "reach":
                box = ChoiceBox(step.choices[name])
                box.currentIndexChanged.connect(
                    lambda _, n=name, b=box: self._on_edit(n, b.currentData())
                )
            else:
                kind = CountBox if name in ("columns", "rows") else SizeBox
                box = kind(*step.limits[name])
                if name == "turn":
                    box.setSuffix("°")
                box.valueChanged.connect(lambda value, n=name: self._on_edit(n, value))
            self.boxes[name] = box
            self.form.addRow(label, box)

    def _on_edit(self, name, value) -> None:
        self.edited.emit(self._step.id, name, value)

    def _on_choose(self, item, _previous) -> None:
        self.chosen.emit(item.data(Qt.ItemDataRole.UserRole) if item else None)
