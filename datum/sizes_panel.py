"""The list of named sizes, such as wall_thickness = 3."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from datum.model import in_words
from datum.size_box import WRONG, SumEditor, offer_names, short, sum_cell
from datum.sums import names_in

HINT = (
    "Name a size you use in more than one place, such as wall_thickness = 3. Then type "
    "wall_thickness in any size box, or a sum such as 2 * wall_thickness."
)


class SizesPanel(QWidget):
    added = Signal(str)  # "wall_thickness = 3"
    changed = Signal(str, str)  # name, what was typed
    renamed = Signal(str, str)
    delete_asked = Signal(str)

    def __init__(self, names):
        super().__init__()
        self._names = names
        self._rows = []
        self._document = None
        self.chosen = None  # the name of the size that's picked

        self.new = QLineEdit()
        self.new.setPlaceholderText("wall_thickness = 3")
        offer_names(self.new, names)
        self.new.returnPressed.connect(self._on_add)
        add = QPushButton("Add")
        add.clicked.connect(self._on_add)
        line = QHBoxLayout()
        line.addWidget(self.new, 1)
        line.addWidget(add)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Name", "Size"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(26)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setItemDelegate(SumEditor(names, self.table))
        self.table.itemChanged.connect(self._on_change)
        self.table.itemSelectionChanged.connect(self._on_choose)
        delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        delete.setContext(Qt.ShortcutContext.WidgetShortcut)
        delete.activated.connect(self._on_delete)

        self.wrong, self.problem, self.about = QLabel(), QLabel(), QLabel()
        for label in (self.wrong, self.problem, self.about):
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
        self.wrong.setStyleSheet(f"color: {WRONG}")
        self.problem.setStyleSheet(f"color: {WRONG}")
        self.wrong.hide()
        self.delete_button = QPushButton("Delete this size")
        self.delete_button.clicked.connect(self._on_delete)

        layout = QVBoxLayout(self)
        layout.addLayout(line)
        layout.addWidget(self.wrong)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.problem)
        layout.addWidget(self.about)
        layout.addWidget(self.delete_button)

    def show_sizes(self, document, problem) -> None:
        """`problem` is what's wrong with the part, because a size can cause it."""
        self._document = document
        names = [size.name for size in document.sizes]
        if names != self._names.stringList():
            self._names.setStringList(names)
        self._rows = names
        if self.chosen not in names:
            self.chosen = None
        self.table.blockSignals(True)
        self.table.setRowCount(len(names))
        for row, size in enumerate(document.sizes):
            sum_text = size.text if names_in(size.text) else ""
            answer = f"{short(size.value)}  =  {size.text}" if sum_text else short(size.value)
            self.table.setItem(row, 0, QTableWidgetItem(size.name))
            self.table.setItem(row, 1, sum_cell(size.value, sum_text, answer))
        if self.chosen:
            self.table.selectRow(names.index(self.chosen))
        else:
            self.table.clearSelection()
        self.table.blockSignals(False)
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))
        self._show_about()

    def _show_about(self) -> None:
        text = HINT
        if self.chosen:
            users = self._document.users_of(self.chosen)
            text = f"{self.chosen} is used by {in_words(users)}." if users else (
                f"{self.chosen} isn't used yet. Type its name in any size box."
            )
            size = self._document.size(self.chosen)
            if names_in(size.text):  # the list often cuts it short
                text = f"{size.name} = {size.text}\n\n{text}"
        self.about.setText(text)
        self.delete_button.setVisible(self.chosen is not None)

    def refuse(self, why) -> None:
        """Why the last change didn't happen. Nothing clears it."""
        self.wrong.setText(why)
        self.wrong.setVisible(bool(why))

    def ready_to_add(self) -> None:
        self.new.clear()
        self.new.setFocus()

    def _on_add(self) -> None:
        self.added.emit(self.new.text())

    def _on_change(self, item) -> None:
        signal = self.changed if item.column() else self.renamed
        signal.emit(self._rows[item.row()], item.text())

    def _on_choose(self) -> None:
        rows = {index.row() for index in self.table.selectedIndexes()}
        self.chosen = self._rows[min(rows)] if rows else None
        self._show_about()

    def _on_delete(self) -> None:
        if self.chosen:
            self.delete_asked.emit(self.chosen)
