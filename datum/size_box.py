"""Size boxes: type a number, or a sum that uses named sizes."""

import re

from PySide6.QtCore import QEvent, QSize, QStringListModel, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPalette, QValidator
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCompleter,
    QHeaderView,
    QLineEdit,
    QSizePolicy,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
)

WRONG = "#c0392b"
TIED = "#2471a3"  # a size that's worked out from a sum
SUM = Qt.ItemDataRole.UserRole + 5  # what a table cell shows while it's being edited
_LAST_NAME = re.compile(r"[^\W\d]\w*$")


def short(value) -> str:
    """A number as short as it can be, to a thousandth of a millimetre."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def wrap(label) -> None:
    """Fold the text to fit the panel, so a long message never makes the panel wider."""
    label.setTextFormat(Qt.TextFormat.PlainText)  # shown as typed, never read as formatting
    label.setWordWrap(True)
    policy = label.sizePolicy()
    policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)
    label.setSizePolicy(policy)


# --- offering the named sizes while typing -----------------------------------


def names_model(parent) -> QStringListModel:
    return QStringListModel(parent)


class _NameCompleter(QCompleter):
    """Finishes the name being typed, and leaves the rest of the sum alone."""

    def __init__(self, names, edit):
        super().__init__(names, edit)
        self._edit = edit
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)

    def splitPath(self, text):
        word = _LAST_NAME.search(text)
        # Nothing to offer after a number or a sign, or when the name is finished.
        if word is None or word[0] in self.model().stringList():
            return ["\n"]
        return [word[0]]

    def pathFromIndex(self, index):
        return _LAST_NAME.sub("", self._edit.text()) + index.data()


def offer_names(edit, names) -> None:
    edit.setCompleter(_NameCompleter(names, edit))


# --- one size ----------------------------------------------------------------


def _is_undo_key(event) -> bool:
    return event.type() == QEvent.Type.ShortcutOverride and (
        event.matches(QKeySequence.StandardKey.Undo)
        or event.matches(QKeySequence.StandardKey.Redo)
    )


class SizeBox(QAbstractSpinBox):
    """Shows one size. What's typed is only used after Enter, Tab or a click elsewhere."""

    typed = Signal(str)
    valueChanged = Signal(object)  # from the arrows

    def __init__(self, low, high, unit, names):
        super().__init__()
        self._low, self._high, self._unit = low, high, unit
        self._value, self._sum = None, ""
        self._typed = None  # typed, but not used yet
        self.refused = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        edit = self.lineEdit()
        edit.textEdited.connect(self._on_typing)
        edit.installEventFilter(self)
        offer_names(edit, names)
        edit.completer().activated.connect(self._on_typing)  # picking a name counts as typing

    def value(self):
        return self._value

    def setValue(self, value) -> None:
        value = min(max(value, self._low), self._high)
        if value != self._value or self._sum:
            self._value, self._sum = value, ""
            self._show()
            self.valueChanged.emit(value)

    def show_size(self, value, sum_text="") -> None:
        """What the design says now. Something half typed only goes if the size changed."""
        if (value, sum_text) == (self._value, self._sum) and self._typed is not None:
            return
        self._value, self._sum = value, sum_text
        self._show()

    def refuse(self, why) -> None:
        self.refused = True
        self._colour(WRONG)
        self.setToolTip(why)

    def _show(self) -> None:
        self._typed, self.refused = None, False
        text = short(self._value).replace(".", self.locale().decimalPoint()) + self._unit
        if self._sum:
            text = self._sum if self.hasFocus() else f"{text}  =  {self._sum}"
        if text != self.lineEdit().text():
            self.lineEdit().setText(text)
            if not self.hasFocus():
                self.lineEdit().setCursorPosition(0)  # so the answer shows, not the end of the sum
        self._colour(TIED if self._sum else None)
        self.setToolTip(f"{short(self._value)}{self._unit} = {self._sum}" if self._sum else "")

    def _colour(self, colour) -> None:
        palette = QPalette(self.palette())
        if colour:
            palette.setColor(QPalette.ColorRole.Text, QColor(colour))
        self.lineEdit().setPalette(palette)

    def _on_typing(self, text) -> None:
        self._typed = text
        if self.refused:
            self.refused = False
            self._colour(None)

    def _use(self) -> None:
        if self._typed is not None and not self.refused:
            text, self._typed = self._typed, None
            before = self._value, self._sum
            self.typed.emit(text)
            if self.refused:
                self._typed = text
                self.lineEdit().setText(text)
            elif before == (self._value, self._sum):
                self._show()  # the same size, typed another way

    # --- manners: no accidental changes, and Ctrl+Z always undoes the design ---

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.refused = False  # try again, because something else may have changed
            self._use()
            self.selectAll()
            event.accept()
        elif event.key() == Qt.Key.Key_Escape and self._typed is not None:
            self._show()
            self.selectAll()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        if self._sum and self._typed is None:
            self._show()
            self.selectAll()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self._use()
            if self._typed is None:
                self._show()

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

    # --- the arrows ---

    def validate(self, text, place):
        return QValidator.State.Acceptable, text, place  # sums are checked when they're used

    def stepEnabled(self):
        Can, none = QAbstractSpinBox.StepEnabledFlag, QAbstractSpinBox.StepEnabledFlag.StepNone
        if self._sum or self._value is None:
            return none  # an arrow would throw the sum away
        return (Can.StepUpEnabled if self._value < self._high else none) | (
            Can.StepDownEnabled if self._value > self._low else none
        )

    def stepBy(self, steps):
        self._use()
        if not self._sum and not self.refused:
            self.setValue(self._value + steps)
            self.selectAll()

    def sizeHint(self):
        wide = self.fontMetrics().horizontalAdvance("-2000.000 mm") + 40
        return QSize(wide, super().sizeHint().height())

    def minimumSizeHint(self):
        return QSize(80, super().minimumSizeHint().height())


# --- tables of sizes ---------------------------------------------------------


class SumEditor(QStyledItemDelegate):
    """Editing a cell shows the sum, not its answer."""

    def __init__(self, names, parent):
        super().__init__(parent)
        self._names = names

    def createEditor(self, parent, _option, index):
        editor = QLineEdit(parent)
        if index.column() or index.data(SUM) is not None:
            offer_names(editor, self._names)
        editor.setText(index.data(SUM) if index.data(SUM) is not None else index.data())
        return editor

    def setEditorData(self, editor, index):
        pass  # filled in once, so a rebuild finishing can't wipe what's being typed

    def setModelData(self, editor, model, index):
        before = index.data(SUM) if index.data(SUM) is not None else index.data()
        if editor.text() != before:
            model.setData(index, editor.text())


def sum_cell(value, sum_text, shown=None) -> QTableWidgetItem:
    """A table cell showing the answer, that edits as the sum behind it."""
    item = QTableWidgetItem(shown or short(value))
    item.setData(SUM, sum_text or short(value))
    if sum_text:
        item.setData(Qt.ItemDataRole.ForegroundRole, QColor(TIED))
        item.setToolTip(f"{short(value)} = {sum_text}")
    return item


class CornerTable(QTableWidget):
    """The corners of an outline, with the bulge of the side after each one."""

    typed = Signal(str, str)  # setting, such as "corners.3.x", and what was typed

    def __init__(self, names):
        super().__init__(0, 3)
        self._numbers = []
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setDefaultSectionSize(24)
        self.setMinimumHeight(150)
        self.setToolTip("Arc is how far the side to the next corner bulges out. 0 is straight.")
        self.setItemDelegate(SumEditor(names, self))
        self.itemChanged.connect(self._on_change)

    def show_corners(self, step, across, up) -> None:
        self.blockSignals(True)
        self._numbers = [corner.number for corner in step.corners]
        self.setHorizontalHeaderLabels([across, up, "Arc"])
        self.setRowCount(len(step.corners))
        for row, corner in enumerate(step.corners):
            for column, name in enumerate(("x", "y", "arc")):
                sum_text = step.sum_for(f"corners.{corner.number}.{name}")
                self.setItem(row, column, sum_cell(getattr(corner, name), sum_text))
        self.blockSignals(False)

    def _on_change(self, item) -> None:
        name = ("x", "y", "arc")[item.column()]
        self.typed.emit(f"corners.{self._numbers[item.row()]}.{name}", item.text())


class RuleTable(QTableWidget):
    """A sketch's rules. The ones with a size can have it typed in, or a sum."""

    typed = Signal(int, str)  # rule number, what was typed
    chosen = Signal(object)  # rule number, or None
    delete_asked = Signal(int)

    def __init__(self, names):
        super().__init__(0, 2)
        self._numbers = []
        self.setHorizontalHeaderLabels(["Rule", "Size"])
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(24)
        self.setMinimumHeight(120)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.setItemDelegate(SumEditor(names, self))
        self.itemChanged.connect(self._on_change)
        self.itemSelectionChanged.connect(self._on_choose)

    def show_rules(self, rows, chosen=None) -> None:
        """`rows` are (number, words, value or None, sum, colour or None)."""
        self.blockSignals(True)
        self._numbers = [row[0] for row in rows]
        self.setRowCount(len(rows))
        for place, (number, words, value, sum_text, colour) in enumerate(rows):
            item = QTableWidgetItem(words)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            item.setToolTip(words)
            cell = sum_cell(value, sum_text) if value is not None else QTableWidgetItem("")
            if value is None:
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            for one in (item, cell):
                if colour:
                    one.setData(Qt.ItemDataRole.ForegroundRole, QColor(colour))
            self.setItem(place, 0, item)
            self.setItem(place, 1, cell)
        if chosen in self._numbers:
            self.selectRow(self._numbers.index(chosen))
        else:
            self.clearSelection()
        self.blockSignals(False)
        self._fit_sizes()

    def _fit_sizes(self) -> None:
        """Make the size column wide enough for its numbers. Measured when the table
        appears too, because a hidden table can't measure them right."""
        self.resizeColumnToContents(1)
        wanted = max(self.fontMetrics().horizontalAdvance("-0000.0") + 16, self.columnWidth(1))
        self.horizontalHeader().setMinimumSectionSize(min(wanted, 120))

    def showEvent(self, event):
        super().showEvent(event)
        self._fit_sizes()

    def edit_size(self, number) -> None:
        """Ready to type the exact size of a rule just added."""
        if number in self._numbers:
            self.editItem(self.item(self._numbers.index(number), 1))

    def _on_change(self, item) -> None:
        if item.column() == 1:
            self.typed.emit(self._numbers[item.row()], item.text())

    def _on_choose(self) -> None:
        rows = self.selectionModel().selectedRows()
        self.chosen.emit(self._numbers[rows[0].row()] if rows else None)

    def keyPressEvent(self, event):
        rows = self.selectionModel().selectedRows()
        if rows and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and not self.state() == QTableWidget.State.EditingState:
            self.delete_asked.emit(self._numbers[rows[0].row()])
            return
        super().keyPressEvent(event)
