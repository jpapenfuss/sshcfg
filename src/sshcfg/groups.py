"""Groups of hosts, and moving hosts around in the file or to another one."""
from __future__ import annotations

import re
from dataclasses import replace
from typing import Callable, Container, Iterable, Sequence, Tuple

from .hosts import (
    RIVAL, Reach, _common_name, _decode, _label, _rules, _whole, adds_up, beats, block_label, few, host_matches,
    read_time,
)
from .includes import Source, name_lists, pulled_in
from .model import RENAMED, Block, Document, Line, is_concrete, parse_line, split_args
from .notes import _END_OF, Part, _comment_kind, _retitle, _words, split_parts
from .screen import fold
from .text import *

# --- groups and moving ---
#
# A group is a heading comment and the hosts below it, up to the next heading. Like notes that's only a way of
# reading the file, nothing marks them. Moving works on the file cut into parts: every line is in exactly one,
# so a move can only shuffle them. What's in between and belongs to nobody stays where it is.

def group_titles(doc: Document) -> list[str]:
    """The title of every group in the file, in order. Part.group is an index in here."""
    return [p.title for p in split_parts(doc) if p.kind == "heading"]


def _check_title(doc: Document, title: str, but: int = -1) -> str:
    """The title, tidied. ValueError if it's no good or another group has it. but is the one being renamed."""
    title = " ".join(_words(title))
    if not title or not all(c.isprintable() for c in title):
        raise ValueError(GROUP_NEEDS_NAME_LIKE_WORK)
    if len(title) > 40 or len(title.split()) > 6:
        raise ValueError(THATS_TOO_LONG_FOR_NAME)
    if any(fold(t) == fold(title) for n, t in enumerate(group_titles(doc)) if n != but):
        raise ValueError(THERES_ALREADY_GROUP.format(title=title))
    return title


def rename_group(doc: Document, n: int, title: str) -> None:
    """Give the nth group another title, counting from 0. The look of the heading stays.

    ValueError if that title won't do.
    """
    title = _check_title(doc, title, n)
    before, parts, old = list(doc.lines), split_parts(doc), group_titles(doc)
    for part in parts:
        if part.group != n or not part.named:
            continue
        end_of = _END_OF.fullmatch(part.title)
        if part.kind == "heading":
            doc.lines[doc.lineno(part.named) - 1] = _retitle(part.named, title)
        elif end_of and end_of[1]:  # "end of work". A bare "end" has no name to change
            doc.lines[doc.lineno(part.named) - 1] = _retitle(part.named, part.title[:end_of.start(1)] + title)
    if [(p.kind, p.group) for p in split_parts(doc)] != [(p.kind, p.group) for p in parts] \
            or group_titles(doc) != old[:n] + [title] + old[n + 1:]:
        doc.lines[:] = before
        raise ValueError(BAD_TITLE)


class MovePlan:
    """Some blocks of a file taken out, and every place they could go. Nothing changes until take() is applied.

    A place is a number: how many of the anchors, the headings and other blocks, are above it.
    Only good until the next edit.
    """

    def __init__(self, doc: Document, moving: set[int], guests: Sequence[Part] = (), more: Iterable[str] = ()) -> None:
        """moving has the indexes of the blocks to move. They stay in file order, and end up next to each other.

        guests come from another file instead, that plan's moving. Then start is only where to begin looking.
        more is as for name_lists().
        """
        self.shared = {b.index for b in name_lists(doc.blocks(), more)}
        self._ends: dict[int, int] | None = None  # end_of()'s
        self.doc, self.parts, self.guests = doc, split_parts(doc), bool(guests)
        if guests:
            self.moving = [replace(p, lines=[self._ours(ln) for ln in p.lines], after=[], group=-1) for p in guests]
            self.anchors = [p for p in self.parts if p.kind not in ("top", "loose")]
            self.titles = [p.title for p in self.anchors if p.kind == "heading"]
            self.start, self.together = 0, False
            return
        self.moving = [p for p in self.parts if p.kind == "block" and p.block and p.block.index in moving]
        kept = [p for p in self.parts if p.kind not in ("top", "loose")]
        self.anchors = [p for p in kept if not p.block or p.block.index not in moving]
        self.titles = [p.title for p in kept if p.kind == "heading"]
        first = kept.index(self.moving[0])
        self.start = first  # where they are now, or the first of them
        self.together = kept[first:first + len(self.moving)] == self.moving

    def _ours(self, line: Line) -> Line:
        """A line with the line ending this file uses."""
        return line if line.eol == self.doc.eol else parse_line(line.raw.rstrip("\r\n") + self.doc.eol)

    def _is_host(self, part: Part) -> bool:
        """Whether it's somebody's own block. What several share by name has to stay below those, like a wildcard."""
        return bool(part.hosts) and not (part.block and part.block.index in self.shared)

    def group_at(self, at: int) -> int:
        """Which group a place is in, -1 for none. at is one of places()."""
        above = self.anchors[at - 1] if at else None
        return above.group if above and above.kind != "close" else -1

    def end_of(self, group: int) -> int:
        """The place below the last host of a group, -1 for no group. Wildcards there stay below it, or they'd win."""
        if self._ends is None:  # all of them in one go, the place picker asks for every group
            self._ends, headed = {}, False
            for i, p in enumerate(self.anchors):
                headed = headed or p.kind == "heading"
                # an empty group ends below its heading. No group is only what's above the first heading
                if p.kind == "heading" or self._is_host(p) and (p.group >= 0 or not headed):
                    self._ends[p.group] = i + 1
        return self._ends.get(group, 0)

    def places(self, new: bool = False) -> list[int]:
        """Where they can go. new is for a group of their own, which mustn't swallow the hosts below it."""
        every = list(range(len(self.anchors) + 1))
        if not new:
            return every
        out, free = [], True
        for at in reversed(every):
            below = self.anchors[at] if at < len(self.anchors) else None
            free = not below or below.kind == "heading" or (free and below.kind == "block" and not self._is_host(below))
            out += [at] * free
        return out[::-1]

    def new_place(self) -> int:
        """Where a new group goes to start with: below all hosts, but above shared settings and defaults."""
        last = max((i + 1 for i, p in enumerate(self.anchors) if self._is_host(p) or p.kind != "block"), default=0)
        return next(at for at in self.places(True) if at >= last)

    def order(self, at: int) -> list[Block]:
        """All blocks as they'd be in the file with the moving ones at that place, see places()."""
        parts = self.anchors[:at] + self.moving + self.anchors[at:]
        return [p.block for p in [self.parts[0], *parts] if p.block]

    def _heading(self, title: str) -> tuple[Part, int]:
        """A new heading in the style of the last one here, and how many blank lines go above it."""
        n = next((n for n in reversed(range(len(self.parts))) if self.parts[n].kind == "heading"), None)
        if n is None:
            line = parse_line(HEADING.format(title) + self.doc.eol)
            return Part("heading", [line], [], title, line), 1
        style = self.parts[n]
        assert style.named
        named = _retitle(style.named, title)
        # new ones, a line can only be in the file once
        lines = [named if ln is style.named else parse_line(ln.raw) for ln in style.lines]
        above = self.parts[n - 1]
        return Part("heading", lines, self._blank(len(style.after) if n + 1 < len(self.parts) else 0), title, named), \
            max(1, len(above.after))

    def _blank(self, n: int) -> list[Line]:
        """n new empty lines."""
        return [parse_line(self.doc.eol) for _ in range(n)]

    def take(self, at: int, title: str = "") -> list[Line]:
        """The lines of the file with the blocks moved there, below a new heading if there's a title.

        ValueError if that would leave a comment with the wrong host, or the title won't do.
        """
        if title:
            title = _check_title(self.doc, title)
        elif at == self.start and self.together:
            return list(self.doc.lines)

        lines = self._checked(self.anchors[:at] + self.moving + self.anchors[at:],
                              lambda careful: self._arrange(at, title, careful), at)
        if lines is None:
            raise ValueError(BAD_TITLE if title else IT_CANT_GO_THERE_WITHOUT)
        return lines

    def leave(self) -> list[Line]:
        """The lines of the file without the moving blocks. ValueError if a comment would end up with the wrong host."""
        def without(careful: bool) -> tuple[list[Part], None]:
            """What _arrange() does, with nothing to put back in."""
            parts, _, met, _ = self._pull()
            self._space(parts, met, careful)
            return parts, None
        lines = self._checked(self.anchors, without)
        if lines is None:
            raise ValueError(IT_CANT_LEAVE_WITHOUT_MIXING)
        return lines

    def _checked(self, order: list[Part], arrange: Callable[[bool], tuple[list[Part], Part | None]],
                 at: int = 0) -> list[Line] | None:
        """The lines arrange() comes up with, once reading them gives these parts again. None if they never do.

        It gets False first, then True to be more careful. The heading it can add goes to place at.
        """
        def shape(parts: list[Part]) -> list[tuple[str, str, list[str]]]:
            """What has to be the same afterwards."""
            return [(p.kind, p.title, [ln.raw.rstrip("\r\n") for ln in p.lines]) for p in parts]
        want = shape(order)
        # a stray comment right below a host can become its own once something else no longer follows. That's fine
        stray = {id(a): shape([b])[0][2] for a, b in zip(self.parts, self.parts[1:])
                 if b.kind == "loose" and not a.after}
        follow = [stray.get(id(p), []) for p in order]
        for careful in (False, True):
            parts, new = arrange(careful)
            lines = [ln for p in parts for ln in p.lines + p.after]
            for i, line in enumerate(lines[:-1]):
                if not line.eol.endswith("\n"):  # was the last one
                    lines[i] = parse_line(line.raw.rstrip("\r\n") + self.doc.eol)
            got = shape([p for p in split_parts(Document(lines)) if p.kind not in ("top", "loose")])
            if new:
                if got[at:at + 1] != shape([new]):
                    continue
                del got[at]
            if len(got) == len(want) and all(g == w or g[:2] == w[:2] and g[2] == w[2] + more[:len(g[2]) - len(w[2])]
                                             for g, w, more in zip(got, want, follow)):
                return lines
        return None

    def _pull(self) -> tuple[list[Part], list[Part], set[tuple[int, int]], int]:
        """Copies of the parts without the moving ones, copies of those, and the spacing: who was next to whom, by
        id(), and how many blank lines usually go below a host."""
        copy = {id(p): replace(p, after=list(p.after)) for p in self.parts}
        parts = [copy[id(p)] for p in self.parts]
        met = {(id(a), id(b)) for a, b in zip(parts, parts[1:])}
        gaps = [bool(a.after) for a, b in zip(parts[1:], parts[2:]) if b.kind == "block"]
        if self.guests:
            return parts, [replace(p) for p in self.moving], met, int(any(gaps) or not gaps)
        moving, usual = [copy[id(p)] for p in self.moving], 0
        for part in moving:
            i = parts.index(part)
            above, below = parts[i - 1], parts[i + 1] if i + 1 < len(parts) else None
            if below and below.kind == "block":
                usual = usual or len(part.after)
                if part.after and not above.after and above.lines and above.kind != "heading":
                    above.after = part.after
            else:  # what sets a group apart stays, not what was between two hosts
                usual = usual or (len(above.after) if above.kind == "block" else 0)
                if above.lines:  # or the file starts with it
                    above.after = part.after
            del parts[i]
        return parts, moving, met, usual or int(any(gaps))

    def _space(self, parts: list[Part], met: set[tuple[int, int]], careful: bool) -> None:
        """Put a blank line between new neighbors where they'd run into each other. careful means between all."""
        for a, b in zip(parts, parts[1:]):
            if a.lines and b.lines and not a.after and (id(a), id(b)) not in met and (
                    careful or (a.lines[-1].kind == "comment" and a.kind != "heading")
                    or _comment_kind(b.lines[0]) == "option" and b.lines[0].kind == "comment"):
                a.after = self._blank(1)

    def _arrange(self, at: int, title: str, careful: bool) -> tuple[list[Part], Part | None]:
        """Put the parts in their new order and sort out the blank lines between them, plus the new heading if any.

        careful puts one in wherever two parts are next to each other that weren't.
        """
        parts, moving, met, usual = self._pull()
        for part in moving:
            part.after = self._blank(usual)
        new, space = self._heading(title) if title else (None, usual)
        group = ([new] if new else []) + moving
        # copies, so go by the lines they share
        anchor = self.anchors[at - 1] if at else self.anchors[0] if self.anchors else None
        i = next((n for n, p in enumerate(parts) if anchor and p.lines is anchor.lines), len(parts)) + (at > 0)
        above, below = parts[i - 1], parts[i] if i < len(parts) else None
        if not at:
            above.after = above.after or self._blank(space if above.lines else 0)
        elif above.kind != "heading" or new:
            moving[-1].after = above.after or (self._blank(usual) if below else [])
            above.after = self._blank(space)
        elif not below or below.kind != "block":  # the group is empty
            style = next((len(a.after) for a, b in zip(parts, parts[1:])
                          if a.kind == "heading" and b.kind == "block"), 0)
            moving[-1].after, above.after = above.after or (self._blank(usual) if below else []), self._blank(style)
        if not below:
            moving[-1].after = moving[-1].after if at and above.kind != "top" else []
        if new and below and not moving[-1].after:
            moving[-1].after = self._blank(1)
        parts[i:i] = group
        self._space(parts, met, careful)
        return parts, new


def join_group(doc: Document, aliases: Sequence[str], group: int, closed: bool = False,
               more: Iterable[str] = ()) -> list[str]:
    """Move hosts that were just added to the end of a group, -1 for above all groups. Moved ones go in aliases' order.

    closed is for the hosts in no group below that group's "end of" heading instead. more is as for name_lists().
    Returns the ones that had to stay outside, because something above that group would beat them.
    """
    def end(plan: MovePlan) -> tuple[int, Callable[[int], bool]]:
        """The place below its last host, and whether a place is in there at all."""
        if not closed:
            return plan.end_of(group), lambda n: plan.group_at(n) == group
        low = next(i + 1 for i, p in enumerate(plan.anchors) if p.kind == "close" and p.group == group)
        high = next((i for i in range(low, len(plan.anchors)) if plan.anchors[i].kind == "heading"), len(plan.anchors))
        return max((i + 1 for i in range(low, high) if plan._is_host(plan.anchors[i])), default=low), \
            lambda n: low <= n <= high

    found: dict[str, int] = {}
    for block in doc.blocks():
        for p in block.patterns:
            found.setdefault(p, block.index)
    new = {found[a]: a for a in aliases}
    if not new:
        return []
    # one plan for all of them, each takes a pass over the file
    plan = MovePlan(doc, set(new), (), more)
    at, inside = end(plan)
    out, go, above = [], set(), 0
    for part in plan.parts:
        if part.kind in ("top", "loose"):
            continue
        if not part.block or part.block.index not in new:
            above += 1
        elif above >= at:
            go.add(part.block.index)
        elif not inside(above):  # or it's as far down as it can be
            out.append(new[part.block.index])
    if go and len(go) < len(new):
        plan = MovePlan(doc, go, (), more)
        at = end(plan)[0]
    if go:
        order = {a: n for n, a in enumerate(aliases)}
        plan.moving.sort(key=lambda p: order[new[p.block.index]] if p.block else 0)  # as they were asked for
        doc.lines[:] = plan.take(at)
    return out


Said = Tuple[str, Tuple[str, ...]]  # an option's name for the user, and its values


# what the words on a Match line look at. exec gets most of it through %
_ASKS = {"user": ("user",), "host": ("hostname",), "tagged": ("tag",),
         "exec": ("hostname", "user", "port", "proxyjump", "hostkeyalias")}


def match_words(header: Line) -> set[str]:
    """What a Match line asks, without the answers it wants."""
    words, args = set(), split_args(header.value)
    while args:
        word, given, _ = args.pop(0).lower().lstrip("!").partition("=")
        words.add(word)
        if not given and word not in ("all", "canonical", "final"):
            del args[:1]
    return words


def match_names(header: Line, words: Container[str]) -> list[list[str]]:
    """The patterns behind these words of a Match line, which are host or originalhost."""
    out, args = [], split_args(header.value)
    while args:
        word, given, value = args.pop(0).partition("=")
        word = word.lower().lstrip("!")  # not the names, host_matches() minds their case
        if not given and word not in ("all", "canonical", "final"):
            value = args.pop(0) if args else ""
        if word in words:
            out.append(value.split(","))
    return out


def match_asks(header: Line) -> list[str]:
    """The options that decide whether a Match applies, as in share_key()."""
    words = match_words(header)
    return list(dict.fromkeys(key for word, keys in _ASKS.items() if word in words for key in keys))


def share_value(line: Line) -> str | tuple[str, ...]:
    """A line's value without the spelling, to tell whether two say the same."""
    syntax, repeat = _rules(line.key)
    if repeat == "one_line":
        return tuple(split_args(line.value))
    value = _decode(line, syntax)
    seconds = read_time(value) if line.key in ("connecttimeout", "serveraliveinterval") else None
    return value if seconds is None else str(seconds)


# ssh takes these from any block, matching or not. The number says which line in the file wins
ANYWHERE = {"streamlocalbindmask": -1, "syslogfacility": 0}


def taken_anywhere(blocks: list[Block], behind: Callable[[Line], list[Block]]) -> dict[str, Line]:
    """The lines that count for every host whatever block they're in. behind gives the blocks an Include reads."""
    found: dict[str, list[Line]] = {}

    def walk(block: Block) -> None:
        """Add one block's lines, going into its includes where they stand."""
        for line in block.options:
            if line.key == "include":
                for b in behind(line):
                    walk(b)
            elif line.key in ANYWHERE:
                found.setdefault(line.key, []).append(line)
    for block in blocks:
        walk(block)
    return {key: lines[ANYWHERE[key]] for key, lines in found.items()}


def anywhere_changes(before: dict[str, Line], after: dict[str, Line]) -> dict[str, list[str]]:
    """Like what OrderCheck.changes() finds, for two results of taken_anywhere(). Nothing gets or loses a line."""
    return {NEW_HAS_WAS_OLD_HAD.format(new=_label(line), has=line.value, old="", had=before[key].value): [ANY_HOST_AT_ALL]
            for key, line in after.items() if key in before and share_value(before[key]) != share_value(line)}


class OrderCheck:
    """Tells what another order of the blocks means to ssh, which takes the first value it finds.

    Follows included files. Only ssh knows when a Match applies, so those come out as a maybe.
    """

    def __init__(self, doc: Document, sources: list[Source]) -> None:
        """Look everything up once, the screen asks again for every key."""
        self.doc, self.blocks = doc, doc.blocks()
        self.reach = Reach([b for b in self.blocks if b.kind != "match"])
        self.pulled = pulled_in(sources)
        self.inside: dict[int, list[Block]] = {}  # an included document's blocks, by id()
        self.behinds: dict[int, Reach] = {}  # what's behind an Include line, by id()
        every = self.blocks + [b for s in sources for b in self.within(s.doc)]
        # one written only as !name is a name too: it gets what the rest of its line shuts it out of
        self.names = list(dict.fromkeys(q for b in every for p in b.patterns for q in [p[p.startswith("!"):]] if is_concrete(q)))
        # nearly no config has one of these, and then there's nothing to walk through on every key
        self.anywhere = any(ln.key in ANYWHERE for d in [doc] + [s.doc for s in sources] for ln in d.lines)
        self.near: dict[str, list[Block]] = {}  # name to the blocks that apply to it
        self.all_said: dict[int, tuple[dict[str, set[Said]], dict[str, set[Said]]]] = {}  # says() by index

    def within(self, doc: Document) -> list[Block]:
        """The blocks of an included file, cut up only once."""
        if id(doc) not in self.inside:
            self.inside[id(doc)] = doc.blocks()
        return self.inside[id(doc)]

    def behind(self, line: Line, name: str) -> list[Block]:
        """The blocks an Include reads that apply to name, in order. Trying them all for every name takes forever with
        a file per host."""
        if id(line) not in self.behinds:
            self.behinds[id(line)] = Reach([b for s in self.pulled.get(id(line), []) for b in self.within(s.doc)
                                            if b.kind != "match" and b.options])
        return self.behinds[id(line)].blocks(name)

    @staticmethod
    def slot(line: Line) -> str:
        """The name for what a line competes for."""
        key = RENAMED.get(line.key, line.key)
        return min(key, RIVAL.get(key, key))

    @staticmethod
    def value(lines: list[Line]) -> Said:
        """What lines of the same option come down to, to compare and to show."""
        key = lines[0].key
        values = [_whole(ln) for ln in lines]
        if adds_up(key) and key not in ("identityfile", "certificatefile") and not (
                key == "sendenv" and re.search(r"(?:^|\s)-", " ".join(values))):  # -NAME only takes out what's before it
            values.sort()  # ssh uses all of them at once, unlike keys
        return _label(lines[0]), tuple(values)

    def wins(self, blocks: Iterable[Block], name: str) -> dict[str, list[Line]]:
        """The lines that count for name if the blocks come in this order."""
        out: dict[str, list[Line]] = {}

        def walk(block: Block) -> None:
            """Add one block's lines, going into its includes where they stand."""
            for line in block.options:
                if line.key == "include":
                    for b in self.behind(line, name):
                        walk(b)
                elif beats(line, line) and (adds_up(line.key) or self.slot(line) not in out or
                                            not beats(out[self.slot(line)][0], line)):
                    lines = out.setdefault(self.slot(line), [])
                    if line.key not in ("identityfile", "certificatefile") or not any(
                            share_value(ln) == share_value(line) for ln in lines):  # ssh skips a key it already has
                        lines.append(line)
        for block in blocks:
            walk(block)
        return out

    def every_host(self, blocks: list[Block]) -> dict[str, Line]:
        """taken_anywhere() for the blocks in this order."""
        if not self.anywhere:
            return {}
        return taken_anywhere(blocks, lambda line: [b for s in self.pulled.get(id(line), []) for b in self.within(s.doc)])

    def says(self, block: Block) -> tuple[dict[str, set[Said]], dict[str, set[Said]]]:
        """What a block may set: everything, and only what a Match decides on. "include" is one we can't follow."""
        if block.index in self.all_said:
            return self.all_said[block.index]
        every: dict[str, set[Said]] = {}
        maybe: dict[str, set[Said]] = {}

        def walk(b: Block, sure: bool) -> None:
            """Collect one block, and the files it includes."""
            sure = sure and b.kind != "match"
            for line in b.options:
                if line.key == "include":
                    for s in self.pulled.get(id(line), []):
                        for inner in self.within(s.doc):
                            walk(inner, sure)
                    if not set(line.value) & set("%[\\"):
                        continue
                for out in [every] if sure and line.key != "include" else [every, maybe]:
                    out.setdefault(self.slot(line), set()).add(self.value([line]))
        walk(block, True)
        self.all_said[block.index] = every, maybe
        return every, maybe

    def asks(self, block: Block) -> set[str]:
        """The options that decide whether a Match applies, here or in a file this block includes. As in slot()."""
        out: set[str] = set()

        def walk(b: Block) -> None:
            """Collect one block, and the files it includes."""
            if b.kind == "match" and b.header and b.options:
                out.update(min(k, RIVAL.get(k, k)) for k in match_asks(b.header))
            for line in b.options:
                if line.key == "include":
                    for s in self.pulled.get(id(line), []):
                        for inner in self.within(s.doc):
                            walk(inner)
        walk(block)
        return out

    def changes(self, order: list[Block], moving: set[int]) -> tuple[dict[str, list[str]], list[str]]:
        """What the order changes, with the names it's for, and what it may change, in whole sentences.

        moving are the indexes of the blocks that moved, all the others have to be in the order they were.
        """
        place = {b.index: n for n, b in enumerate(order)}
        out = anywhere_changes(self.every_host(self.blocks), self.every_host(order))

        def compare(name: str, called: str) -> None:
            """See what name gets before and after. called is for the user."""
            if name not in self.near:
                self.near[name] = self.reach.blocks(name)
            before = self.near[name]
            after = sorted(before, key=lambda b: place[b.index])
            if after == before:
                return
            was, now = self.wins(before, name), self.wins(after, name)
            for key in was:
                if [id(ln) for ln in was[key]] == [id(ln) for ln in now[key]]:
                    continue
                (old, had), (new, has) = self.value(was[key]), self.value(now[key])
                if (was[key][0].key, had) != (now[key][0].key, has) and \
                        list(map(share_value, was[key])) != list(map(share_value, now[key])):
                    text = NEW_HAS_WAS_OLD_HAD.format(new=new, has=', '.join(has), old=(old + ' ') * (old != new), had=', '.join(had))
                    names = out.setdefault(text, [])
                    names += [called] * (called not in names)

        moved = [b for b in self.blocks if b.index in moving]
        plain = all(is_concrete(p) for b in moved for p in b.patterns)
        for name in dict.fromkeys(p for b in moved for p in b.patterns) if plain else self.names:
            compare(name, name)
        def meet(p: str, q: str) -> bool:
            """Whether some name matches both."""
            if is_concrete(q):
                return host_matches([p], q)
            return host_matches([q], p) if is_concrete(p) else "!" not in (p[0], q[0]) and _common_name(p, q) is not None
        unsure = any(self.says(m)[1] for m in moved)  # then it can clash with whoever it shares a name with
        others = [b for b in self.blocks[1:] if b.index not in moving and (
            unsure and any(meet(p, q) for m in moved for p in m.patterns for q in b.patterns) or b.kind == "match" or self.says(b)[1] or not all(map(is_concrete, b.patterns)))]
        maybe: dict[str, None] = {}
        behind: dict[str, list[str]] = {}  # the same for many hosts, by how it starts
        for m in moved:
            for c in [c for c in others if (c.index < m.index) != (place[c.index] < place[m.index])]:
                for p in m.patterns:
                    for q in c.patterns:
                        if is_concrete(p) or is_concrete(q) or "!" in (p[0:1], q[0:1]):
                            continue  # those are names we know
                        shared = _common_name(p, q)
                        if shared is not None:
                            both = p if q in ("*", p) else q if p == "*" else BOTH_AND.format(p=p, q=q)
                            # a third wildcard can have that one name. So also with nothing and with a lot for anything
                            for name in dict.fromkeys([shared, shared.replace("\ue000", ""), shared.replace("\ue000", "\ue000" * 8)]):
                                if name == shared or host_matches([p], name) and host_matches([q], name):
                                    compare(name, OTHER_NAMES_THAT_MATCH.format(both=both))
                (all_m, maybe_m), (all_c, maybe_c) = self.says(m), self.says(c)
                clash = [k for k in all_m if k in maybe_c or k in maybe_m if k in all_c and all_m[k] != all_c[k]]
                labels = [sorted(all_m[k])[0][0] for k in clash if k != "include"]
                where = ON_LINE.format(block_label=block_label(c), lineno=self.doc.lineno(c.header)) if c.header else ""
                if "include" in all_m or "include" in all_c:
                    maybe[OR_HAS_INCLUDE.format(block_label=block_label(m), where=where)] = None
                elif labels and not set(clash) & set(maybe_c):
                    behind.setdefault(INCLUDES_MATCH_THAT_SETS.format(block_label=block_label(m), labels=', '.join(labels)), []).append(where)
                elif labels:
                    maybe[ALSO_SETS_ONLY_SSH_KNOWS.format(where=where, labels=', '.join(labels), block_label=block_label(m))] = None
                mine = block_label(m) + (ON_LINE.format(block_label="", lineno=self.doc.lineno(m.header)) if m.header else "")
                # a Match looks at what's above it, and either of the two can have one
                for at, asks, sets in ((where, self.asks(c), all_m), (mine, self.asks(m), all_c)):
                    looks = [sorted(sets[k])[0][0] for k in sets if k in asks]
                    if looks:
                        maybe[LOOKS_AT_SSH_ONLY_GOES.format(where=at, looks=', '.join(looks), block_label=block_label(m))] = None
        return out, list(maybe) + [f"{text} {few(who)} {GET if who[1:] else GETS_WORD}." for text, who in behind.items()]
