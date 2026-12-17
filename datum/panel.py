"""The right-hand side: the list of steps, and the sizes of the chosen one."""

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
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

# Setting name, label, and when to show it.
FORMS = {
    "rectangle": [
        ("width", "Width (X)"),
        ("depth", "Depth (Y)"),
        ("x", "Centre X"),
        ("y", "Centre Y"),
    ],
    "circle": [("diameter", "Diameter"), ("x", "Centre X"), ("y", "Centre Y")],
    "pull": [("height", "Height (Z)")],
    "holes": [
        ("diameter", "Diameter"),
        ("through", "All the way through"),
        ("depth", "Depth from top"),
        ("columns", "Columns (X)"),
        ("rows", "Rows (Y)"),
        ("spacing_x", "Spacing X"),
        ("spacing_y", "Spacing Y"),
        ("x", "Centre X"),
        ("y", "Centre Y"),
    ],
}
SHOW_WHEN = {
    "depth": lambda step: step.kind != "holes" or not step.through,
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


class StepPanel(QWidget):
    chosen = Signal(object)  # step id, or None
    edited = Signal(int, str, object)  # step id, setting name, new value
    delete_asked = Signal(int)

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
        self.delete_button = QPushButton("Delete this step")
        self.delete_button.clicked.connect(lambda: self.delete_asked.emit(self._step.id))

        layout = QVBoxLayout(self)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.problem)
        layout.addWidget(self.title)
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
        if step is None:
            self.title.setText("Click a step to change its sizes." if any_steps else START_HINT)
            return
        self.title.setText(step.title)
        for name, box in self.boxes.items():
            box.blockSignals(True)
            if isinstance(box, QCheckBox):
                box.setChecked(getattr(step, name))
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
            else:
                kind = CountBox if name in ("columns", "rows") else SizeBox
                box = kind(*step.limits[name])
                box.valueChanged.connect(lambda value, n=name: self._on_edit(n, value))
            self.boxes[name] = box
            self.form.addRow(label, box)

    def _on_edit(self, name, value) -> None:
        self.edited.emit(self._step.id, name, value)

    def _on_choose(self, item, _previous) -> None:
        self.chosen.emit(item.data(Qt.ItemDataRole.UserRole) if item else None)
