"""Sums typed into a size box, such as `case_width - 2 * wall_thickness`.

This reads them itself instead of handing them to Python, so a design file from
someone else can only ever do arithmetic.
"""

import difflib
import math
import re

from datum.errors import DesignError

LONGEST_SUM = 200
DEEPEST = 30  # brackets inside brackets

_PIECE = re.compile(
    r"\s*(?:(?P<number>\d+(?:[.,]\d*)?|[.,]\d+)(?:\s*(?:mm\b|°))?"
    r"|(?P<name>[^\W\d]\w*)"
    r"|(?P<sign>[-+*/()×÷−]))"
)
_SAME = {"×": "*", "÷": "/", "−": "-"}


def _pieces(text) -> list[tuple[str, str, int, int]]:
    """Every number, name and sign as (kind, text, start, end)."""
    if len(text) > LONGEST_SUM:
        raise DesignError(f"That's too long. A sum can be up to {LONGEST_SUM} letters.")
    found, place = [], 0
    while text[place:].strip():
        piece = _PIECE.match(text, place)
        if piece is None:
            odd = text[place:].strip()[0]
            raise DesignError(f"Datum can't use “{odd}” in a size. Sums can use + - * / and brackets.")
        kind = piece.lastgroup
        found.append((kind, piece[kind], *piece.span(kind)))
        place = piece.end()
    return found


def names_in(text) -> set[str]:
    return {word for kind, word, _, _ in _pieces(text) if kind == "name"}


def swap_name(text, old, new) -> str:
    """The same sum with one name changed, or a number put in its place."""
    for kind, word, start, end in reversed(_pieces(text)):
        if kind == "name" and word.casefold() == old.casefold():
            text = text[:start] + new + text[end:]
    return text


def unknown(name, known) -> DesignError:
    close = difflib.get_close_matches(name.casefold(), [n.casefold() for n in known], 1, 0.6)
    meant = next((n for n in known if close and n.casefold() == close[0]), None)
    hint = f" Did you mean {meant}?" if meant else ""
    return DesignError(f"There's no size called {name}.{hint}")


class _Reader:
    """Works a sum out from left to right, with * and / before + and -."""

    def __init__(self, text, values):
        self.pieces = [(kind, _SAME.get(word, word)) for kind, word, _, _ in _pieces(text)]
        self.names = list(values)
        self.values = {name.casefold(): value for name, value in values.items()}
        self.place = self.depth = 0

    def next_is(self, *signs) -> str | None:
        """Take the next piece if it's one of these signs."""
        if self.place < len(self.pieces):
            kind, word = self.pieces[self.place]
            if kind == "sign" and word in signs:
                self.place += 1
                return word
        return None

    def whole(self) -> float:
        if not self.pieces:
            raise DesignError("Type a number, or a sum such as 2 * 3.")
        answer = self.adding()
        if self.place < len(self.pieces):
            word = self.pieces[self.place][1]
            if word == ")":
                raise DesignError("There's a ) without a ( before it.")
            before = self.pieces[self.place - 1][1]
            raise DesignError(f"Something is missing between {before} and {word}. Use * to multiply.")
        if not math.isfinite(answer):
            raise DesignError("That comes to a number that's far too big.")
        return round(answer, 9) + 0.0  # so 0.1 + 0.2 is 0.3

    def adding(self) -> float:
        answer = self.multiplying()
        while sign := self.next_is("+", "-"):
            other = self.multiplying()
            answer = answer + other if sign == "+" else answer - other
        return answer

    def multiplying(self) -> float:
        answer = self.one()
        while sign := self.next_is("*", "/"):
            other = self.one()
            if sign == "/" and not other:
                raise DesignError("That divides by zero.")
            answer = answer * other if sign == "*" else answer / other
        return answer

    def one(self) -> float:
        flip = 1
        while sign := self.next_is("-", "+"):
            flip = -flip if sign == "-" else flip
        if self.next_is("("):
            self.depth += 1
            if self.depth > DEEPEST:
                raise DesignError("That has too many brackets inside each other.")
            answer = self.adding()
            if not self.next_is(")"):
                raise DesignError("There's a ( without a ) after it.")
            self.depth -= 1
            return flip * answer
        if self.place == len(self.pieces):
            raise DesignError(f"Something is missing after {self.pieces[-1][1]}.")
        kind, word = self.pieces[self.place]
        if kind == "sign":
            raise DesignError(f"Something is missing before {word}.")
        self.place += 1
        if kind == "number":
            return flip * float(word.replace(",", "."))
        if word.casefold() not in self.values:
            raise unknown(word, self.names)
        return flip * self.values[word.casefold()]


def work_out(text, values) -> float:
    """The answer to a sum. `values` are the named sizes it can use."""
    return _Reader(text, values).whole()
