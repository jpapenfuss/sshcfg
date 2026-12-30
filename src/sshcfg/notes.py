"""The comments above hosts: their notes, the settings switched off in there, and the headings of groups."""
from __future__ import annotations

import re
import sys
import textwrap
from dataclasses import dataclass

from .model import FIELD, RENAMED, Block, Document, Line, _top_of, is_concrete, parse_line, split_args
from .screen import fold
from .text import *

# --- notes ---
#
# A host's note is just the comment people already write above it, so there's nothing to convert or mark.
# The hard part is what isn't one: an edit must never eat a commented-out setting. When it's not clear
# we leave the line alone and the form says it's there.

# every option without a form row. Only for telling "#Tunnel yes" from prose
OTHER_KEYS = {"include", *MORE, *RENAMED, *GONE}
_MATCH_ON = {"all", "canonical", "final", "exec", "host", "originalhost", "tagged", "command", "user", "localuser",
             "localnetwork", "version", "sessiontype"}
_PROSE = set("the an is are was were in on at of for from to and or with without behind via that this it its not "
             "has needs only uses key keys".split())
_COMMENT = re.compile(r"([ \t\r\f\v]*#+[ \t\r\f\v]*)(.*?)([ \t\r\f\v]*)", re.S)
_DECO = r"[-=~+_#\u2500-\u257f]"
_BANNER = re.compile(rf"{_DECO}{{3}}|.*{_DECO}{{3}}$|{_DECO}{{2}}.*{_DECO}{{2}}$", re.S)
# a file some program writes over
_GENERATED = re.compile(r"\b(?:auto-?|automatically )?generated\b|\bdo(?: not|n't) (?:edit|modify|change)\b|\bmanaged by\b", re.I)
# editors and tools look for these
_MARKER = re.compile(r"-\*-|(?:^|\s)(?:vim?:|ex:\s*(?:set?\s|\w+=))|^(?:BEGIN|END)\b.*\b(?:MANAGED|BLOCK|GENERATED)\b")
NOTE_WIDTH = 76


def _split_comment(line: Line) -> tuple[str, str, str]:
    """Marks, text and trailing space, also for the comment behind a Host line."""
    text = line.trail if line.kind == "header" else line.raw[:len(line.raw) - len(line.eol)]
    match = _COMMENT.fullmatch(text)
    return (match[1], match[2], match[3]) if match else (text, "", "")


def _words(text: str) -> list[str]:
    """Split at plain whitespace only. str.split() would also eat no-break spaces."""
    return re.findall(r"[^ \t\r\n\f\v]+", text)


def _switched_off(text: str) -> str:
    """header or option if this is config with a # in front, else nothing."""
    line = parse_line(text)
    if not line.value or not (line.key in ("host", "match") or line.key in FIELD or line.key in OTHER_KEYS):
        return ""
    args = split_args(line.value)
    prose = len(args) > 1 and any(a.lower() in _PROSE or a[-1:] in tuple(",.:;)!") for a in args)
    if line.key == "match":
        return "header" if args and args[0].lower().lstrip("!").partition("=")[0] in _MATCH_ON else ""
    if line.key == "host":
        return "" if prose else "header"
    field = FIELD.get(line.key)
    if not field:
        return "" if prose else "option"
    if field.syntax != "single" or field.repeat == "one_line":
        return "option"  # commands and lists can look like anything, so play safe
    if len(args) != 1:
        return ""
    if field.type == "int":
        return "option" if args[0].isdigit() else ""
    known = field.choices or (("yes", "no", "true", "false") if field.type == "bool" else ())
    return "" if known and not field.custom and args[0].lower() not in known else "option"


def _comment_kind(line: Line) -> str:
    """What a comment is: note, blank (a bare #), rule (a line of dashes and such), other (banners, editor markers),
    or header or option for config that's switched off.
    """
    marks, text, _ = _split_comment(line)
    if not text:
        return "rule" if marks.count("#") > 2 else "blank"
    if not re.search(r"[^\W_]|[^\x00-\x7f\u2500-\u257f]", text):
        return "rule"  # nothing but punctuation
    if marks.count("#") > 3 or _BANNER.match(text) or _MARKER.search(text):
        return "other"
    return _switched_off(text) or "note"


def _heading(lines: list[Line]) -> int:
    """How many of these comment lines are a section title, with whatever is above it. 0 if there's none."""
    end = 0
    for i, line in enumerate(lines, 1):
        marks, text, _ = _split_comment(line)
        if _comment_kind(line) == "rule" or text and (marks.count("#") > 3 or _BANNER.match(text)):
            end = i
    return end


def _pick_note(lines: list[Line]) -> list[Line]:
    """The lines of one comment that are for people."""
    kinds = [_comment_kind(ln) for ln in lines]
    if "header" in kinds:
        # a whole host switched off. What's above and inside it is about that one
        last = max(i for i, k in enumerate(kinds) if k in ("header", "option"))
        kinds[:last + 1] = ["other"] * (last + 1)
    for i, kind in enumerate(kinds):
        end = i + 1
        while end < len(kinds) and kinds[end] in ("note", "blank"):
            end += 1
        if kind == "rule" and end < len(kinds) and kinds[end] == "rule":
            kinds[i + 1:end] = ["other"] * (end - i - 1)  # a title in a box
    out: list[Line] = []
    gap: list[Line] = []
    for line, kind in zip(lines, kinds):
        if kind == "note":
            out += gap + [line]
            gap = []
        elif kind == "blank" and out:
            gap.append(line)  # a bare # between paragraphs is part of it
        else:
            gap = []
    return out


_DECOS = rf"(?:{_DECO}|\s)*"


def _title(line: Line, boxed: bool = False) -> str:
    """The title if this line is a heading, or with boxed if it would be one between two lines of dashes.

    Empty when that's not clear.
    """
    kind, text = _comment_kind(line), _split_comment(line)[1]
    if line.kind != "comment" or line.indent or kind not in ("other", "note") or (kind == "note" and not boxed) \
            or _MARKER.search(text):
        return ""
    title = re.sub(rf"^{_DECOS}|{_DECOS}$", "", text)
    if not re.search(r"[^\W_]", title) or len(title) > 40 or len(title.split()) > 6:
        return ""  # a warning or an explanation, not a name
    # nothing behind it, so it can still be a setting that somebody switched off with a lot of #
    return "" if text.endswith(title) and _switched_off(title) else title


def _titles(run: list[Line]) -> list[tuple[int, int, Line, str]]:
    """The headings in run, which is one comment.

    For each where it starts and ends, lines of dashes included, its line and its title.
    """
    kinds, out, at = [_comment_kind(ln) for ln in run], [], 0
    while at < len(run):
        n = at
        while n < len(run) and kinds[n] == "rule":
            n += 1
        inside = n
        while n > at and n < len(run) and kinds[n] not in ("rule", "header", "option"):
            n += 1
        text = [ln for ln, k in zip(run[inside:n], kinds[inside:n]) if k != "blank"]
        found = None
        if len(text) == 1 and n < len(run) and kinds[n] == "rule" and _title(text[0], True):
            found, end = text[0], n
        elif inside < len(run) and _title(run[inside]):
            found, end = run[inside], inside + 1
        if not found:
            at = max(at, inside) + 1
            continue
        if end == n < len(run) and kinds[n] == "rule":
            end += 1  # its own bottom line
        while end < len(run) and kinds[end] == "rule":
            if len(run) > end + 2 and kinds[end + 1] != "rule" and kinds[end + 2] == "rule" and _title(run[end + 1], True):
                break  # the top of the next box
            end += 1
        out.append((at, end, found, _title(found, True)))
        at = end
    return out


def _note_places(doc: Document, block: Block) -> list[list[Line]]:
    """Comments that can hold the note, best first: above the Host line, behind it, right below it.

    Only hosts have notes, anything else gets an empty list.
    """
    if block.kind != "host" or block.start is None or block.header is None:
        return []
    end = block.start + 1
    while end < block.end and doc.lines[end].kind == "comment":
        end += 1
    behind = [block.header] if block.patterns and "#" in block.header.trail else []
    above = doc.lines[block.first:block.start]
    titles = _titles(above)
    if not titles or titles[-1][3] not in block.patterns:
        above = above[_heading(above):]  # what's on top of a group's heading is about the group
    return [above, behind, doc.lines[block.start + 1:end]]


def note_lines(doc: Document, block: Block) -> list[Line]:
    """The lines that make up a host's note. Just the header if it's behind the alias."""
    return next(filter(None, map(_pick_note, _note_places(doc, block))), [])


def get_note(doc: Document, block: Block) -> list[str]:
    """The note, line by line, without the # and bare ones. Empty if there's none."""
    return [text for text in (_split_comment(ln)[1] for ln in note_lines(doc, block)) if text]


def other_comments(doc: Document, block: Block) -> int:
    """How many comment lines around the Host line aren't in the note. Bare ones and lines of dashes don't count."""
    note = note_lines(doc, block)
    return sum(ln not in note and _comment_kind(ln) not in ("rule", "blank")
               for place in _note_places(doc, block) for ln in place)


def _next_top(doc: Document, block: Block) -> Line | None:
    """The next block's first line, None if this is the last. Get it before an edit, for _keep_apart() after."""
    # look for it from here, blocks() for each of thousands of marked hosts takes seconds
    i = next((i for i in range(block.end, len(doc.lines)) if doc.lines[i].kind == "header"), None)
    return None if i is None else doc.lines[_top_of(doc.lines, i, block.end)]


def _keep_apart(doc: Document, top: Line | None, near: int = 0) -> None:
    """Put a blank line above top, a block's first line, if there's a comment right there now.

    With the option between them gone, that comment would pass for the next host's and go with it. near is for
    Document.lineno().
    """
    i = doc.lineno(top, near) - 1 if top else 0
    header = next((n for n in range(i, len(doc.lines)) if doc.lines[n].kind == "header"), i)
    if i and _top_of(doc.lines, header) < i:
        doc.lines.insert(i, parse_line(doc.eol))


def _write_note(doc: Document, block: Block, words: list[str], keep: bool, width: int) -> None:
    """Replace the note with words, wrapped at width. A new one goes above the Host line.

    Without keep every line gets rewritten, not just the ones that changed. Doesn't check how it reads afterwards,
    set_note() does.
    """
    assert block.header and block.start is not None  # nothing else has a note
    old, text = note_lines(doc, block), " ".join(words)
    if old and old[0] is block.header:
        marks, _, space = _split_comment(old[0])
        raw = old[0].raw[:len(old[0].raw) - len(old[0].eol) - len(old[0].trail)]
        doc.lines[block.start] = parse_line(raw + (marks + text + space if words else "") + old[0].eol)
        return
    if not old:
        eol = block.header.eol if block.header.eol.endswith("\n") else doc.eol
        doc.lines[block.start:block.start] = [
            parse_line(f"{block.header.indent}# {part}{eol}") for part in _wrap_note(text, width)]
        return

    lines = [_words(_split_comment(ln)[1]) for ln in old]
    a, b = 0, len(old)  # old[a:b] is what changes
    if keep:
        while a < b and words[:len(lines[a])] == lines[a]:
            words = words[len(lines[a]):]
            a += 1
        while a < b and len(lines[b - 1]) <= len(words) and words[len(words) - len(lines[b - 1]):] == lines[b - 1]:
            words = words[:len(words) - len(lines[b - 1])]
            b -= 1
        if words and a == b:  # only added something, so it continues the line it's next to
            if a and lines[a - 1]:
                a -= 1
                words = lines[a] + words
            else:
                words = words + lines[b]
                b += 1
        elif not words:  # don't leave a bare # at either end
            while a and b == len(old) and not lines[a - 1]:
                a -= 1
            while b < len(old) and not a and not lines[b]:
                b += 1
    gone = old[a:b]
    if not gone:
        return
    styles = [ln for ln in gone if _split_comment(ln)[1]] or gone
    # only an indented comment is sure to stay with the host above it
    style = next((ln for ln in styles if ln.indent), styles[0])
    marks = _split_comment(style)[0] if keep else style.indent + "# "
    longest = max(len(ln.raw.rstrip()) for ln in gone)
    parts = _wrap_note(" ".join(words), sys.maxsize if longest > 80 else width - len(style.indent))
    eol = style.eol if style.eol.endswith("\n") else doc.eol
    raws = [marks + part + eol for part in parts]
    ending, new = doc.lines[-1].eol, [parse_line(raw) for raw in raws]
    top = _next_top(doc, block)
    at = doc.lineno(gone[0]) - 1
    for line in gone:
        del doc.lines[doc.lineno(line) - 1]
    doc.lines[at:at] = new
    _keep_apart(doc, top)
    if not ending.endswith("\n") and doc.lines:  # only the last one can go without
        doc.lines[:-1] = [ln if ln.eol.endswith("\n") else parse_line(ln.raw + eol) for ln in doc.lines[:-1]]
        if new and doc.lines[-1] is new[-1]:
            doc.lines[-1] = parse_line(new[-1].raw[:-len(eol)] + ending)


def _wrap_note(text: str, width: int) -> list[str]:
    """Wrap at width, never below 20. Long words like URLs stay whole."""
    return textwrap.wrap(text, max(20, width), break_long_words=False, break_on_hyphens=False)


def set_note(doc: Document, block: Block, text: str) -> None:
    """Change the note's own lines and nothing around them. Empty text removes it.

    ValueError, and nothing changed, if it would read as a setting or a heading however it's wrapped.
    """
    words, old = _words(text), _words(" ".join(get_note(doc, block)))
    while words != old and words and not words[0].strip("#"):  # typed the # too
        del words[0]
    if words == old:
        return
    if not words:
        _write_note(doc, block, words, False, NOTE_WIDTH)
        return
    before = list(doc.lines)
    # a line that happens to start with "Port 22" would read as a setting, so break it somewhere else
    for keep in (True, False):
        for width in (NOTE_WIDTH, NOTE_WIDTH - 10, NOTE_WIDTH - 20, sys.maxsize):
            _write_note(doc, doc.blocks()[block.index], words, keep, width)
            if _words(" ".join(get_note(doc, doc.blocks()[block.index]))) == words:
                return
            doc.lines[:] = before
    raise ValueError(THAT_LOOKS_LIKE_SWITCHED_OFF)


@dataclass(eq=False)
class Part:
    """Some lines of the file that stay together, and the blank ones below them."""
    kind: str  # top (what counts for every host), heading, close (the end of a group), block, loose
    lines: list[Line]
    after: list[Line]
    title: str = ""  # of a heading or close
    named: Line | None = None  # the line the title is on
    block: Block | None = None
    group: int = -1  # which one it's in, counting from the top. A heading is in its own

    @property
    def hosts(self) -> bool:
        """Whether there's something to connect to in it, so not for wildcards."""
        return bool(self.block and any(map(is_concrete, self.block.patterns)))


def _above(run: list[Line], patterns: list[str]) -> int:
    """How many lines of the comment on top of a Host line aren't about that host, like the heading of its group.

    run is that comment, patterns are the host's. A heading that only repeats the alias is a label, and those go with
    their host.
    """
    found = _titles(run)
    return found[-1][0] if found and found[-1][3] in patterns else _heading(run)


def _below(gap: list[Line], last: bool) -> int:
    """How many comment lines right below a block are still about it. last if there's no host after the gap."""
    n = 0
    while n < len(gap) and gap[n].kind == "comment":
        n += 1
    kinds = [_comment_kind(ln) for ln in gap[:n]]
    if (n < len(gap) or last) and not {"header", "rule", "other"} & set(kinds):
        return n
    # it runs into something else, so only what nobody puts above a host: a switched-off setting
    return next((i for i, k in enumerate(kinds) if k != "option"), n)


_END_OF = re.compile(r"(?i)(?:/|end\b(?:\s+of\b)?)\W*(.*)")  # the title of a heading that closes a group, and whose


def split_parts(doc: Document) -> list[Part]:
    """The whole file in parts, in order. The first is always the top, even if it's empty."""
    blocks, lines = doc.blocks(), doc.lines
    at = blocks[0].end
    out = [Part("top", lines[:at], [], block=blocks[0])]
    for block in [*blocks[1:], None]:
        start = len(lines) if block is None or block.start is None else block.start
        gap = lines[at:start]
        n = _below(gap, not block) if out[-1].lines else 0
        out[-1].lines += gap[:n]
        own: list[Line] = []
        while n < len(gap):
            if gap[n].kind == "blank":
                out[-1].after.append(gap[n])
                n += 1
                continue
            end = n
            while end < len(gap) and gap[end].kind != "blank":
                end += 1
            run, n = gap[n:end], end
            upto = _above(run, block.patterns) if block and end == len(gap) else len(run)
            i = 0
            for a, b, named, title in _titles(run):
                if b <= upto:
                    out += [Part("loose", run[i:a], [])] * (a > i) + [Part("heading", run[a:b], [], title, named)]
                    i = b
            out += [Part("loose", run[i:upto], [])] * (upto > i)
            own = run[upto:]
        if block:
            out.append(Part("block", own + lines[start:block.end], [], block=block))
            at = block.end
    count, group, title = -1, -1, ""
    for part in out:
        if part.kind == "heading":
            # "end of work" closes a group rather than starting one
            end_of = _END_OF.fullmatch(part.title)
            if end_of and group >= 0 and fold(end_of[1]) in ("", fold(title)):
                part.kind, part.group, group = "close", group, -1
                continue
            count, title = count + 1, part.title
            group = count
        part.group = group
    return out


def block_groups(doc: Document) -> dict[int, str]:
    """The title of the group each block is in, by index. Blocks outside of one aren't in here."""
    if not any(ln.kind == "comment" and not ln.indent for ln in doc.lines):
        return {}
    parts = split_parts(doc)
    titles = [p.title for p in parts if p.kind == "heading"]
    return {p.block.index: titles[p.group] for p in parts if p.block and p.group >= 0}


def _retitle(line: Line, title: str) -> Line:
    """The heading with another title. A long line behind it gives or takes, so the right edge stays put."""
    old, (marks, text, space) = _title(line, True), _split_comment(line)
    lead, tail = text[:text.index(old)], text[text.index(old) + len(old):]
    gap = len(tail) - len(tail.lstrip())
    more, front = len(title) - len(old), len((marks + lead).strip())
    if gap > 1:  # the right side of a box
        tail = " " * max(1, gap - more) + tail.lstrip()
    elif len(tail.strip()) > front + 1 and len(set(tail.strip())) == 1:
        tail = tail[:gap] + tail[gap] * max(3, front, len(tail) - gap - more)
    return parse_line(marks + lead + title + tail + space + line.eol)
