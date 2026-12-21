"""The side panel while a sketch is being drawn: tools, rules and what's picked."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from datum.model import RULE_LIMITS, RULES
from datum.size_box import RuleTable, wrap
from datum.solver import describe_rule

CLASH, EXTRA = "#c0392b", "#b9770e"
TIPS = {
    "joined": "Make two points into one",
    "horizontal": "Keep it level",
    "vertical": "Keep it upright",
    "parallel": "Keep two lines going the same way",
    "square": "Keep two lines at 90°",
    "equal": "Keep two lines the same length, or two circles the same size",
    "touching": "Keep a point on a line or circle, or a line or circle touching a circle or arc",
    "symmetrical": "Mirror two points or circles about a line. Pick both, then the line",
    "centred": "Keep a point or circle in the middle of a line",
    "length": "Set how long a line is",
    "width": "Set the distance across, along X",
    "height": "Set the distance up, along Y",
    "distance": "Set the distance between two things. A circle counts from its centre",
    "diameter": "Set the size across a circle or arc",
    "radius": "Set the radius of a circle or arc",
    "angle": "Set the angle between two lines",
    "x": "Set where it is across",
    "y": "Set where it is up",
}


MOST_TAKE_OUTS = 4


class SketchPanel(QWidget):
    tool_asked = Signal(object)  # "line", "arc", "circle"
    guide_asked = Signal()
    rule_asked = Signal(str)
    delete_asked = Signal()
    done_asked = Signal()
    cancel_asked = Signal()
    take_out_asked = Signal(int)  # a rule to take out, to make room for the last change
    repeat_asked = Signal()  # take out a rule that only repeats others

    def __init__(self, names):
        super().__init__()
        self.setMinimumWidth(270)
        layout = QVBoxLayout(self)
        self.title = QLabel("Sketch")
        self.title.setStyleSheet("font-weight: bold")
        self.status = QLabel()
        self.message = QLabel()
        for label in (self.title, self.status, self.message):
            wrap(label)
        self.message.setStyleSheet(f"color: {CLASH}")

        tools = QHBoxLayout()
        self.tools = {}
        for name, text in (("line", "Line"), ("arc", "Arc"), ("circle", "Circle")):
            button = QPushButton(text)
            button.setCheckable(True)
            button.setToolTip(f"Draw a {name} ({text[0]})")
            button.clicked.connect(lambda _=False, n=name: self.tool_asked.emit(n))
            tools.addWidget(button)
            self.tools[name] = button
        self.guide = QPushButton("Guide")
        self.guide.setCheckable(True)
        self.guide.setToolTip(
            "Lines that help with drawing but never become part of the solid (G). "
            "With something picked, it switches that."
        )
        self.guide.clicked.connect(lambda _=False: self.guide_asked.emit())
        tools.addWidget(self.guide)

        # Made up front and reused, so they share the panel's width like the rest.
        self.take_outs = []
        for _ in range(MOST_TAKE_OUTS):
            button = QPushButton()
            button.clicked.connect(lambda _=False, b=button: self.take_out_asked.emit(b.number))
            button.hide()
            self.take_outs.append(button)
        self.more = QLabel()
        wrap(self.more)
        self.repeat = QPushButton("Take out the repeat")
        self.repeat.setToolTip("Delete the orange rule, which only says what others already do")
        self.repeat.clicked.connect(self.repeat_asked)

        self.picked = QLabel()
        wrap(self.picked)
        self.rule_buttons = {}
        grid = QGridLayout()
        grid.setSpacing(4)
        for place, (kind, (title, _)) in enumerate(RULES.items()):
            button = QPushButton(title)
            button.setToolTip(TIPS[kind])
            button.clicked.connect(lambda _=False, k=kind: self.rule_asked.emit(k))
            grid.addWidget(button, place // 3, place % 3)
            self.rule_buttons[kind] = button
        self.delete = QPushButton("Delete picked")
        self.delete.clicked.connect(self.delete_asked)

        self.rules_title = QLabel("Rules")
        self.rules_title.setStyleSheet("font-weight: bold")
        self.rules = RuleTable(names)

        finish = QHBoxLayout()
        done = QPushButton("Done")
        done.setToolTip("Put the sketch in the design (Enter)")
        done.setDefault(True)
        done.clicked.connect(self.done_asked)
        cancel = QPushButton("Cancel")
        cancel.setToolTip("Leave without changing the design")
        cancel.clicked.connect(self.cancel_asked)
        finish.addWidget(done)
        finish.addWidget(cancel)

        layout.addWidget(self.title)
        layout.addWidget(self.status)
        layout.addLayout(tools)
        layout.addWidget(self.message)
        for button in self.take_outs:
            layout.addWidget(button)
        layout.addWidget(self.more)
        layout.addWidget(self.repeat)
        layout.addWidget(self.picked)
        layout.addLayout(grid)
        layout.addWidget(self.delete)
        layout.addWidget(self.rules_title)
        layout.addWidget(self.rules, 1)
        layout.addLayout(finish)
        # Buttons share out the panel's width, so their words never make it wider.
        for button in self.findChildren(QPushButton):
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            button.setMinimumWidth(40)

    def show_mode(self, mode) -> None:
        sketch, solved = mode.sketch, mode.solved
        text, colour = mode.status()
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {colour}; font-weight: bold")
        self.message.setText(mode.message)
        self.message.setVisible(bool(mode.message))
        for place, button in enumerate(self.take_outs):
            if place < len(mode.fixes):
                button.number = mode.fixes[place]
                words = describe_rule(mode._attempt.rule(button.number), mode._attempt)
                button.setText(f"Take out: {words}")
                button.setToolTip(f"Take out {words}, and make the change you just tried")
            button.setVisible(place < len(mode.fixes))
        left = len(mode.fixes) - MOST_TAKE_OUTS
        self.more.setText(f"Or one of {left} more, shown in red below." if left > 0 else "")
        self.more.setVisible(left > 0)
        self.repeat.setVisible(bool(solved and solved.extra) and not mode.fixes)
        for name, button in self.tools.items():
            button.setChecked(mode.tool == name)
        pieces = [t for t in mode.picked if t[0] == "p"]
        self.guide.setChecked(
            all(sketch.piece(int(t[1:])).guide for t in pieces) if pieces else mode.guide
        )
        picked = mode.describe_picked()
        if picked:
            self.picked.setText(f"Picked: {picked}")
        else:
            self.picked.setText("Click a line, arc, circle or point to add a rule to it. "
                                "Shift+click picks more than one.")
        offered = mode.choices()
        for kind, button in self.rule_buttons.items():
            button.setVisible(kind in offered)
        self.delete.setVisible(bool(mode.picked))
        extra = solved.extra if solved else frozenset()
        rows = []
        for rule in sketch.rules:
            colour = CLASH if rule.number in mode.clash else EXTRA if rule.number in extra else None
            words = describe_rule(rule, sketch)
            if rule.number in extra:
                words += " (repeats another rule)"
            value = rule.value if rule.kind in RULE_LIMITS else None
            rows.append((rule.number, words, value, sketch.sum_for(f"rules.{rule.number}.value"), colour))
        self.rules.show_rules(rows, mode.chosen_rule)
        # At 125% scaling, buttons that were just hidden can leave a sliver behind.
        self.update()
        if self.parentWidget() is not None:
            self.parentWidget().update()
        self.rules_title.setText(f"Rules ({len(rows)})" if rows else "Rules: none yet")
