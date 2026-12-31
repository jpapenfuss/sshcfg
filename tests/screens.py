"""Reads sshcfg's screens like a person would, by the text on them. Knows nothing of how sshcfg came up with it."""
from __future__ import annotations

import re
from typing import NamedTuple

from helpers import Tui

LABEL = 24  # how wide the first column is
RULE = "──"


class Row(NamedTuple):
    """One line of a form, or of what ssh will do."""
    label: str
    value: str  # without the check box, and without where it's from
    where: str  # which place it's from, if it isn't set here
    status: str  # what's behind the value, like "ignored, see line 4"


def read_row(line: str) -> Row:
    """Take a line of a form apart."""
    text = line[3:]
    label, rest = text[:LABEL].strip(), text[LABEL:].rstrip()
    value, _, status = rest.partition("  ")  # with nothing set the value is empty, and the two spaces come first
    if re.fullmatch(r"\[.\]", value) and not status:
        value = ""
    value = re.sub(r"^\[.\] ?", "", value)
    value, _, where = value.partition(", from ")
    return Row(label, value, where, status.strip())


def selected(t: Tui) -> str:
    """The highlighted line, "" if there's none."""
    return next((ln for ln in t.lines() if ln.startswith(" > ")), "")


def bottom(t: Tui) -> tuple[str, list[str]]:
    """The title of the rule near the bottom, and the lines between that and the keys."""
    lines = t.lines()
    at = max((i for i, ln in enumerate(lines) if ln.startswith((" " + RULE, RULE))), default=len(lines))
    if at == len(lines):
        return "", []
    return lines[at].strip(" ─"), [ln.strip() for ln in lines[at + 1:-1] if ln.strip()]


def form(t: Tui) -> tuple[str, list[Row]]:
    """The title of the form that's open, and its rows. The terminal has to be high enough for all of them."""
    t.redraw()
    lines = t.lines()
    rule = max(i for i, ln in enumerate(lines) if ln.startswith(" " + RULE))
    rows = [read_row(ln) for ln in lines[2:rule] if re.match(r" [> ] \S", ln)]
    return lines[0].rpartition(" > ")[2].partition("  ")[0].strip(), rows


def walk(t: Tui, most: int = 200) -> list[tuple[str, Row, str]]:
    """The same row by row with j, for a screen that has to scroll: section, row and the text at the bottom."""
    out: list[tuple[str, Row, str]] = []
    for _ in range(most):
        t.redraw()
        title, text = bottom(t)
        now = title, read_row(selected(t)), " ".join(text)
        if out and now == out[-1]:
            break  # the last one
        out.append(now)
        t.send("j")
    return out


def preview(t: Tui) -> list[tuple[str, str, str]]:
    """What the host list says about the highlighted host: option, value, and what's behind that."""
    out = []
    for line in bottom(t)[1]:
        text, _, status = line.partition("  ")
        text, _, where = text.partition(", from ")
        key, _, value = text.partition(" ")
        out.append((key, value, status.strip() or (f"from {where}" if where else "")))
    return out
