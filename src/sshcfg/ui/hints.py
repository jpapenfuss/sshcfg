"""The key hints at the bottom, and the ? screen."""
from __future__ import annotations

import curses
import sys
from typing import Iterable, Iterator

from ..screen import GAP
from ..text import *
from .core import WHEEL_DOWN, WHEEL_ROWS, WHEEL_UP, Core, Text, wrap


class HintsPart(Core):
    """A part of App, see core.py."""

    # keys

    def footer(self, *screens: str, when: tuple[str, ...] = ()) -> str:
        """The key hints for these screens, in the order of KEYS. when is what applies now, see Bind.when."""
        binds = [b for b in KEYS if b.screen in screens and b.footer and (not b.when or b.when in when)]

        def line(binds: Iterable[Bind]) -> str:
            return "  ".join(f"{b.keys.split(', ')[0]} {b.footer}" for b in binds)
        full, short = line(binds), line(b for b in binds if not b.spare)
        if "changed" in when and len(short) <= self.scr.getmaxyx()[1] - 3 < len(full):  # only if it saves a line
            full = short
        # no commands while typing, so no ? either
        return full if {"filter", "find"} & set(screens) else full + HELP

    def show_help(self, *screens: str) -> None:
        """What works on these screens, named as in KEYS, and what the marks mean."""
        screens += "any", "mouse"
        groups: dict[str, list[tuple[str, str]]] = {}
        for b in KEYS:
            if b.screen in screens and (b.keys, b.does) not in groups.setdefault(b.group, []):
                groups[b.group].append((b.keys, b.does))
        left = dict.fromkeys(groups, max(len(name) for rows in groups.values() for name, _ in rows) + GAP)
        marks = WHAT_MARKS_MEAN
        groups[marks] = [(mark, means) for screen, mark, means in MARKS if screen in screens]
        left[marks] = max(len(mark) for mark, _ in groups[marks]) + GAP
        top, page, most = 0, 1, 0

        def folded(width: int) -> Iterator[Text]:
            """The groups wrapped to width, with the text lined up behind the longest key."""
            for head, rows in groups.items():
                yield from [""] * (head != next(iter(groups))) + [[(head, self.accent)]]
                for name, text in rows:
                    first, *rest = wrap(text, width - left[head])
                    yield [(name.ljust(left[head]), curses.A_BOLD), (first, 0)]
                    yield from (" " * left[head] + part for part in rest)

        def draw() -> None:
            """The box over the whole screen, with a count if it has to scroll."""
            nonlocal top, page, most
            h, w = self.scr.getmaxyx()
            self.region, self.anchor = (1, h - 1), 0  # nothing below matters now, take all of it
            wide = min(w - 6, max(left[head] + len(text) for head, rows in groups.items() for _, text in rows))
            lines = list(folded(wide))
            fits = len(lines) <= h - 4
            y, x, page, width = self.box(HELP_WORD, len(lines), wide,
                                         ANY_KEY_CLOSES if fits else UP_DOWN_SCROLL_OTHER_KEYS, near=False)
            most = max(0, len(lines) - page)
            top = max(0, min(top, most))
            for i, line in enumerate(lines[top:top + page]):
                self.put(y + i, line, 0, x, width)
            if most:
                text = TOP_TOP2_OF_ROWS.format(top=top + 1, top2=top + page, rows=len(lines))
                self.put(self.bottom, text, self.dim, x + width - len(text))

        with self.layer() as layer:
            layer.paint = draw
            while True:
                key = self.ask()
                if not key:  # a resize, or a code that's no key at all
                    continue
                half = max(1, page // 2)
                step = {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
                        curses.KEY_HOME: -sys.maxsize, curses.KEY_END: sys.maxsize, "k": -1, "j": 1, " ": page,
                        WHEEL_UP: -WHEEL_ROWS, WHEEL_DOWN: WHEEL_ROWS, "\x04": half, "\x15": -half, "\x06": page, "\x02": -page}.get(key)
                if not most and key in (WHEEL_UP, WHEEL_DOWN):
                    continue
                if not most or step is None:
                    return
                top += step
