"""How wide text is in a terminal and how to cut it so it fits, and other small things for showing it."""
from __future__ import annotations

import os
import re
import sys
import unicodedata

# --- measuring text ---

def tilde(path: str) -> str:
    """Shorten a path in the home folder to ~/..., for showing it."""
    home = os.path.expanduser("~").rstrip("/")
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def _shell(path: str) -> str:
    """Quote a path for a command the user can paste."""
    return re.sub(r"([^\w@%+=:,./~-])", r"\\\1", path)  # shlex would quote the ~ too


def fold(text: str) -> str:
    """For comparing. An accent can be its own character or not, and that looks the same."""
    return text.lower() if text.isascii() else unicodedata.normalize("NFC", text).casefold()


def by_name(name: str) -> list[str | tuple[int, str]]:
    """Sort key that puts web2 before web10."""
    parts = re.split(r"([0-9]+)", fold(name))
    return [(len(p.lstrip("0")), p.lstrip("0")) if i % 2 else p for i, p in enumerate(parts)]


def spaced(text: str) -> str:
    """Text with plain spaces for all the other kinds. Web pages are full of no-break ones, and Option-Space types one."""
    return text if text.isascii() else "".join(" " if unicodedata.category(c) == "Zs" else c for c in text)


def clean(text: str) -> str:
    """Config text can hold anything, don't let it near the terminal raw."""
    if text.isprintable():
        return text
    return "".join(c if c.isprintable() else " " if c == "\t" else "?" for c in spaced(text))


# vowel signs and the like that take up room. Linux gives them a column, macOS puts them on the letter
_BESIDE = sys.platform == "linux"


def cells(text: str) -> int:
    """How many columns the terminal needs for it. Not for raw config text, clean() that first."""
    if text.isascii():  # nearly all of it, and this runs for everything we draw
        return len(text)
    # marks sit on the character before them, and so do the later parts of a loose hangul syllable
    return sum(1 if _BESIDE and unicodedata.category(c) == "Mc" else
               0 if unicodedata.category(c)[0] == "M" or "\u1160" <= c <= "\u11ff" else
               2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def fit(text: str, width: int) -> str:
    """As much as goes into width cells, cleaned. No sign that something's missing, see pad() and cut() for that."""
    text = clean(text)
    if text.isascii():
        return text[:max(0, width)]
    out, used = [], 0
    for c in text:
        used += cells(c)
        if used > width:
            break
        out.append(c)
    return "".join(out)


def pad(text: str, width: int) -> str:
    """Exactly width cells, cleaned. Ends in a ~ if it had to be cut."""
    text = clean(text)
    if cells(text) > width:
        text = fit(text, width - 1) + "~" * (width > 0)
    return text + " " * (width - cells(text))


GAP = 2


def column_widths(rows: list[tuple[str, ...]], width: int) -> list[int]:
    """As wide as the content, taking from the widest when it doesn't fit. rows can't be empty."""
    widths = [max(cells(clean(c)) for c in col) for col in zip(*rows)]
    while sum(widths) + GAP * (len(widths) - 1) > width and max(widths) > 4:
        widths[widths.index(max(widths))] -= 1
    return widths
