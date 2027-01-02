"""The config as a list of its original lines, and what an edit does to them. And the options ssh has."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import takewhile

from .text import *
from .text import _GONE

# --- line model ---
#
# The file stays a list of its original lines, and an edit only swaps the lines it's about.
# Nothing gets regenerated, so hand-written layout, comments and odd bytes survive.
# A Line never changes once parsed. That's why undo is just an old copy of the list.

# ssh hands these the rest of the line untouched, quotes and # included
RAW_KEYS = {"remotecommand", "proxycommand", "localcommand", "knownhostscommand", "versionaddendum"}
# and for these it skips every = in front, not just the one that separates
EQUALS_KEYS = RAW_KEYS - {"versionaddendum"} | {"proxyjump"}

# what ssh takes for whitespace depends on where: around the keyword, between arguments, and at the end of a line
_WS, _GAP, _TAIL = " \t\r", " \t", " \t\r\f"
_SPECIAL, _PLAIN = re.compile(r"[\\'\"#]"), re.compile(r"[^ \t]+")  # what _scan() has to go through letter by letter, and what not
# ssh skips one stray = or "" before the keyword, and all of a line whose keyword has a quote that never closes
_LINE = re.compile(r'([ \t\r]*(?:(?:=|"")[ \t\r]*)?)("[^"\n]*"|[^ \t\r\n="]+(?:"[^"\n]*"|(?=[ \t\r=]|\Z)))([ \t\r]*=?[ \t\r]*)(.*)', re.S)


@lru_cache(maxsize=4096)
def option_key(name: str) -> str:
    """The option ssh takes a name for: lowercase, no quotes, and an old name counts as the new one."""
    key = name.replace('"', "").lower()
    return RENAMED.get(key, key)


@dataclass(eq=False)  # identical lines are still different lines
class Line:
    """One line of the file. indent, keyword, sep, value, trail and eol are raw cut into pieces, in that order.

    Comments only fill in indent and eol, and so does an option too mangled to have a keyword. Blank lines only eol.
    """
    raw: str  # what gets written back, the rest is only for reading
    kind: str  # blank, comment, option, header
    indent: str = ""
    keyword: str = ""  # as typed, quotes included
    sep: str = ""  # spaces and maybe a =
    value: str = ""  # still quoted
    trail: str = ""  # spaces and a comment behind the value
    eol: str = ""  # empty if the file ends without one

    @property
    def key(self) -> str:
        """The option it sets, see option_key(). Empty if the line has none."""
        return option_key(self.keyword)

    def with_value(self, value: str) -> Line:
        """A new line with another value, the rest as it was. value goes in verbatim, so quote it first."""
        # with no value before it the comment starts right here, don't glue it on
        gap = " " if self.trail.startswith("#") else ""
        return parse_line(self.indent + self.keyword + (self.sep or " ") + value + gap + self.trail + self.eol)


def _scan(text: str) -> tuple[list[str], int]:
    """Tokenize like OpenSSH's argv_split. Returns args and where the last one ends."""
    if not _SPECIAL.search(text):  # nearly every line, and a big config has them by the million
        return _PLAIN.findall(text), len(text.rstrip(_GAP))
    args, i, end = [], 0, 0
    while i < len(text):
        if text[i] in _GAP:
            i += 1
            continue
        if text[i] == "#":
            break
        arg, quote = [], ""
        while i < len(text):
            c, nxt = text[i], text[i + 1:i + 2]
            if c == "\\" and nxt and (nxt in "\\'\"" or (nxt == " " and not quote)):
                arg.append(nxt)
                i += 1
            elif quote:
                if c == quote:
                    quote = ""
                else:
                    arg.append(c)
            elif c in "'\"":
                quote = c
            elif c in _GAP:
                break
            else:
                arg.append(c)
            i += 1
        args.append("".join(arg))
        end = i
    return args, end


def split_args(value: str) -> list[str]:
    """The arguments ssh would see: quotes and escapes resolved, a comment at the end dropped."""
    return _scan(value)[0]


def quote_arg(arg: str) -> str:
    """Spell arg so split_args() gives it back as one piece. Only adds quotes if it needs them."""
    # a leading = would vanish into the separator, a \ at the end escapes what comes next, and ssh trims more than it
    # splits at
    if arg and arg[0] != "=" and arg[-1] != "\\" and arg == arg.strip(_TAIL) and split_args(arg) == [arg]:
        return arg
    # leave backslashes alone unless they'd be eaten, old ssh has no escapes
    body = re.sub(r"\\(?=[\\'\"]|$)", r"\\\\", arg).replace('"', '\\"')
    return f'"{body}"'


def parse_line(raw: str) -> Line:
    """Take one line apart, line ending included. Never fails: what ssh couldn't read is an option without a key."""
    body = raw.rstrip("\r\n")
    eol = raw[len(body):]
    stripped = body.rstrip(_TAIL).lstrip(_WS)
    if not stripped:
        return Line(raw, "blank", eol=eol)
    indent = body[:len(body) - len(body.lstrip(_WS))]
    match = _LINE.fullmatch(body)
    if stripped.startswith("#") or not match:
        return Line(raw, "comment" if stripped.startswith("#") else "option", indent, eol=eol)
    indent, keyword, sep, rest = match.groups()
    key = keyword.replace('"', "").lower()
    quoted = '"' in keyword
    # behind a quote ssh only skips space, an = there is the start of the value
    if quoted and "=" in sep and key not in EQUALS_KEYS:
        at = sep.index("=")
        sep, rest = sep[:at], sep[at:] + rest
    if key in EQUALS_KEYS:
        more = len(rest) - len(rest.lstrip(_WS + "="))
        sep, rest = sep + rest[:more], rest[more:]
    tail = rest
    rest = rest.rstrip(_TAIL)  # first, a backslash at the end doesn't save the space behind it
    end = len(rest) if key in RAW_KEYS else _scan(rest)[1]
    if key == "proxyjump" and "#" in rest[:end]:  # ssh cuts it there, space or not
        end = len(rest[:rest.index("#")].rstrip(_TAIL))
    kind = "header" if key in ("host", "match") else "option"
    return Line(raw, kind, indent, keyword, sep, rest[:end], tail[end:], eol)


def _top_of(lines: list[Line], start: int, low: int = 0) -> int:
    """Where a block starts, comments on top included. start is its header, or one of those. Never goes below low.

    Some indent the whole file, so what's indented like the header counts too.
    """
    level, i = lines[start].indent, start
    while i > low and lines[i - 1].kind == "comment" and lines[i - 1].indent in ("", level):
        i -= 1
    return i


@dataclass(eq=False)
class Block:
    """A view over doc.lines. Stale after any edit, so re-fetch by index.

    header and start are None for the preamble, the lines above the first Host or Match. Every other block in a
    document has both. The form also makes up a Host * that isn't in the file yet, with a header but no start.
    """
    index: int  # in doc.blocks(), -1 for the made-up one
    kind: str  # preamble, host, match, or marked for a MarkedBlock
    header: Line | None
    first: int  # own comments included
    start: int | None  # where the header is
    end: int  # one past the last line that's ours
    options: list[Line]
    sure: bool = field(default=False, init=False)  # applies() takes it for everybody then, see surely()

    @property
    def patterns(self) -> list[str]:
        """What's on the Host line, unquoted. Empty for anything that isn't a Host."""
        return split_args(self.header.value) if self.header and self.kind == "host" else []


@dataclass(eq=False)
class FarBlock(Block):
    """One from another file than the block somebody asked about. Only for reading, its index means nothing there."""
    file: str  # which one, for the user


class Document:
    """A config as a list of lines. Edits change that list in place, and to_bytes() gives back the rest untouched."""
    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines

    @classmethod
    def from_bytes(cls, data: bytes) -> Document:
        """Parse a whole file. Bytes that aren't UTF-8 survive the round trip."""
        text = data.decode("utf-8", "surrogateescape")
        return cls([parse_line(raw) for raw in re.findall(r"[^\n]*\n|[^\n]+", text)])

    def to_bytes(self) -> bytes:
        """The file's content, ready to write."""
        return "".join(ln.raw for ln in self.lines).encode("utf-8", "surrogateescape")

    @property
    def eol(self) -> str:
        """The line ending for new lines, going by the first one."""
        return "\r\n" if self.lines and self.lines[0].eol.endswith("\r\n") else "\n"

    def top_comment(self) -> str:
        """The comments the file starts with."""
        return " ".join(ln.raw for ln in takewhile(lambda ln: ln.kind != "option" and ln.kind != "header", self.lines))

    def lineno(self, line: Line, near: int = 0) -> int:
        """Line number, from 1. ValueError if it's not in here, so a line from before an edit may fail.

        near is an index it isn't above, for a caller that knows the block. Looking from the top of a big file for
        every line of a bulk edit takes seconds.
        """
        try:
            return self.lines.index(line, near) + 1  # lines compare by identity
        except ValueError:
            if not near:
                raise
            return self.lines.index(line) + 1  # a stale block, it moved up

    def blocks(self) -> list[Block]:
        """The preamble, then one per Host or Match. Block 0 is always the preamble, even if empty."""
        starts = [i for i, ln in enumerate(self.lines) if ln.kind == "header"]
        # a comment right on top of a header is about that host, so it moves and goes with it
        firsts = [_top_of(self.lines, i) for i in starts]
        out = []
        for n, start in enumerate([None] + starts):
            body = 0 if start is None else start + 1
            limit = firsts[n] if n < len(firsts) else len(self.lines)
            # stop at the last option or indented comment, what's after that belongs to nobody. If the header is indented
            # like the comment, that says nothing, so then only without a blank line in between
            end, apart = body, False
            level = "" if start is None else self.lines[start].indent
            for i in range(body, limit):
                ln = self.lines[i]
                if ln.kind == "option" or (ln.kind == "comment" and ln.indent and (ln.indent != level or not apart)):
                    end, apart = i + 1, False
                apart = apart or ln.kind == "blank"
            header = None if start is None else self.lines[start]
            out.append(Block(n, header.key if header else "preamble", header,
                             0 if start is None else firsts[n - 1], start, end,
                             [ln for ln in self.lines[body:end] if ln.kind == "option"]))
        return out


# --- options ---
#
# Everything the form knows about an option is in FIELDS, up with the text. To support another one, add it there.


FIELD = {f.key: f for f in FIELDS}


# spellings from older versions. ssh still takes them
RENAMED = {"pubkeyacceptedkeytypes": "pubkeyacceptedalgorithms", "hostbasedkeytypes": "hostbasedacceptedalgorithms",
           "challengeresponseauthentication": "kbdinteractiveauthentication",
           "skeyauthentication": "kbdinteractiveauthentication", "tisauthentication": "kbdinteractiveauthentication",
           "keepalive": "tcpkeepalive", "dsaauthentication": "pubkeyauthentication", "identityfile2": "identityfile",
           "smartcarddevice": "pkcs11provider"}


def describe(name: str) -> str:
    """What an option does, whether or not it has a row in the form."""
    name = name.replace('"', "")  # ssh doesn't see them either
    key = name.lower()
    if key in FIELD:
        return FIELD[key].help
    if key in MORE:
        return MORE[key].help
    if key in RENAMED:
        new = RENAMED[key]
        return OLD_NAME.format(name=(FIELD.get(new) or MORE[new]).name, describe=describe(new))
    if key in GONE:
        return f"{GONE[key]} {_GONE}"
    return SSHCFG_DOESNT_KNOW_IT_COULD.format(name=name)


def is_concrete(pattern: str) -> bool:
    """Whether it's a plain alias you can connect to, not a wildcard or a !name."""
    return not pattern.startswith("!") and not set("*?") & set(pattern)


_IPV6 = r"[0-9A-Fa-f.]*:[0-9A-Fa-f.]*:[0-9A-Fa-f:.]*(?:%[\w.-]+)?"
_BRACKETS = re.compile(rf"\[({_IPV6})\]")
# user, IP and port, or a name with a port. Nothing's missing from these, so they aren't the start of a longer one
_WHOLE_ADDRESS = re.compile(rf"(?:[^@\s]*@)?(?:\d+(?:\.\d+){{3}}|\[{_IPV6}\]|{_IPV6}|[^@:\s]+(?=:))(?::\d+)?")
