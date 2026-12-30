"""Comparing two versions of a config, and putting somebody else's changes and ours together."""
from __future__ import annotations

import difflib
import re
from bisect import bisect_left
from collections import Counter
from typing import Iterable, Literal, NamedTuple, Sequence, Union

from .files import raw_lines
from .groups import group_titles
from .hosts import block_label, host_matches, jumps_of
from .model import Block, Document, is_concrete
from .text import *

# --- two versions of a config ---
#
# Compared a block at a time. Two edits to different hosts go together, two to the same one never do.

def compared(a: Sequence[str], b: Sequence[str]) -> difflib.SequenceMatcher[str]:
    """difflib on two lists of lines, but quick with thousands of changes all over a big file, where it takes seconds.

    Lines that are in both exactly once, like most Host lines, get matched up first. That leaves only small pieces.
    """
    times_a, times_b = Counter(a), Counter(b)
    at = {ln: j for j, ln in enumerate(b)}
    pairs = [(i, at[ln]) for i, ln in enumerate(a) if times_a[ln] == 1 == times_b[ln]]
    # the most of them that are in the same order in both: ends has the smallest last j for every length so far
    ends: list[int] = []
    last: list[int] = []  # their places in pairs
    before: list[int] = []
    for n, (_, j) in enumerate(pairs):
        k = bisect_left(ends, j)
        ends[k:k + 1], last[k:k + 1] = [j], [n]
        before.append(last[k - 1] if k else -1)
    fixed, n = [(len(a), len(b))], last[-1] if last else -1
    while n >= 0:
        fixed.append(pairs[n])
        n = before[n]
    out: list[tuple[Literal["replace", "delete", "insert", "equal"], int, int, int, int]] = []
    i = j = 0
    for x, y in reversed(fixed):
        ops = difflib.SequenceMatcher(None, a[i:x], b[j:y], False).get_opcodes()
        for op, i1, i2, j1, j2 in [(op, i1 + i, i2 + i, j1 + j, j2 + j) for op, i1, i2, j1, j2 in ops] + (
                [("equal", x, x + 1, y, y + 1)] if x < len(a) and y < len(b) else []):
            if out and out[-1][0] == op == "equal":
                out[-1] = op, out[-1][1], i2, out[-1][3], j2
            else:
                out.append((op, i1, i2, j1, j2))
        i, j = x + 1, y + 1
    matcher = difflib.SequenceMatcher(None, a, b, False)
    matcher.opcodes = out  # type: ignore[attr-defined]  # where it keeps them once it worked them out itself
    return matcher


def line_changes(a: Sequence[str], b: Sequence[str]) -> list[str]:
    """A diff in the format of difflib.unified_diff(), without the file names on top. The hunks are compared()'s."""
    def span(start: int, end: int) -> str:
        return f"{start + (end > start)}" + f",{end - start}" * (end - start != 1)
    out = []
    for group in compared(a, b).get_grouped_opcodes(3):
        first, last = group[0], group[-1]
        out.append(f"@@ -{span(first[1], last[2])} +{span(first[3], last[4])} @@")
        for op, i, i2, j, j2 in group:
            if op == "equal":
                out += [" " + ln for ln in a[i:i2]]
            else:
                out += ["-" + ln for ln in a[i:i2]] + ["+" + ln for ln in b[j:j2]]
    return out


class Clash(Exception):
    """Can't combine them. The text is what they both changed, for the user, and names has the blocks it's about."""

    def __init__(self, text: str, names: Iterable[str] = ()) -> None:
        """names can be empty: for the lines in between, and for what merge_over() can't settle."""
        super().__init__(text)
        self.names = list(names)


class Piece(NamedTuple):
    """A block, or the lines between two. Put together in order they are the whole file."""
    text: str  # raw lines
    block: Union[Block, None]  # None for what's between blocks

    @property
    def name(self) -> str:
        """What to call it to the user. Empty for what's between blocks."""
        b = self.block
        return "" if not b else TOP_OF_FILE_3 if not b.header else \
            DEFAULTS if b.patterns == ["*"] else " ".join(b.patterns) or f"{b.header.keyword} {b.header.value}".strip()

    @property
    def key(self) -> str:
        """What it is to merge(). Two names can read the same: a host called Defaults and Host *, Host "a b" and Host a b."""
        b = self.block
        return "\0" + "\0".join(b.patterns) if b and b.patterns else self.name


def pieces(doc: Document) -> list[Piece]:
    """The whole file, cut up block by block. Leaves out empty pieces."""
    raws = [ln.raw for ln in doc.lines]
    if raws and not raws[-1].endswith("\n"):
        raws[-1] += doc.eol  # adding a host after it does that too, and isn't a change to this one
    out, at = [], 0
    for b in doc.blocks():
        out += [Piece("".join(raws[at:b.first]), None), Piece("".join(raws[b.first:b.end]), b)]
        at = b.end
    return [p for p in out + [Piece("".join(raws[at:]), None)] if p.text]


def keys(some: list[Piece]) -> list[tuple[str, int, bool]]:
    """What makes it the same piece in another version: a block's key, or the block it comes after.

    The number tells blocks with the same name apart. The last one is False for what's between blocks.
    """
    out: list[tuple[str, int, bool]] = []
    seen: Counter[str] = Counter()
    for p in some:
        if p.block:
            seen[p.key] += 1
            out.append((p.key, seen[p.key], True))
        else:
            out.append((*(out[-1][:2] if out else ("", 0)), False))
    return out


def and_so_on(names: list[str]) -> str:
    """The first three names and how many more."""
    return ", ".join(names[:3]) + (AND_MORE.format(names=len(names) - 3) if len(names) > 3 else "")


def hosts_in_order(data: bytes) -> list[str]:
    """What each block is for, from the top."""
    return [block_label(b) for b in Document.from_bytes(data).blocks()]


def summary(old: bytes, new: bytes) -> str:
    """Which hosts differ, in a line."""
    before: dict[str, list[str]] = {}  # name to the text of its blocks
    after: dict[str, list[str]] = {}
    for data, texts in ((old, before), (new, after)):
        for p in pieces(Document.from_bytes(data)):
            if p.block:
                texts.setdefault(p.name, []).append(p.text.replace("\r\n", "\n"))  # CRLF alone is no change to a host
    groups = ((ADDED_WORD, [n for n in after if n not in before]),
              (CHANGED, [n for n in after if n in before and before[n] != after[n]]),
              (REMOVED_WORD, [n for n in before if n not in after]))
    return ". ".join(f"{what}: {and_so_on(names)}" for what, names in groups if names) or \
        (ORDER_DIFFERS if hosts_in_order(old) != hosts_in_order(new) else
         ONLY_LINE_ENDINGS_DIFFER if raw_lines(old) == raw_lines(new) else
         ONLY_COMMENTS_OR_EMPTY_LINES)


def aliases(doc: Document) -> Counter[str]:
    """How many blocks each alias is on."""
    return Counter(p for b in doc.blocks() for p in set(b.patterns) if is_concrete(p))


def merge(base: bytes, mine: bytes, theirs: bytes) -> bytes:
    """Both sets of changes to base. Raises Clash unless they're clearly about different things.

    Doesn't ask ssh, so check the result before you use it.
    """
    if theirs in (base, mine):
        return mine
    if mine == base:
        return theirs
    docs = [Document.from_bytes(d) for d in (base, theirs, mine)]
    old, *sides = [pieces(d) for d in docs]
    edits = []
    for side, new in enumerate(sides):
        for op, i, j, a, b in difflib.SequenceMatcher(None, keys(old), keys(new), False).get_opcodes():
            if op != "equal":
                edits.append((i, j, side, new[a:b]))
            else:
                edits += [(i + n, i + n + 1, side, [new[a + n]]) for n in range(j - i)
                          if old[i + n].text != new[a + n].text]
    edits.sort(key=lambda e: e[:3])
    out, at, last = [], 0, None
    for edit in edits:
        i, j, side, new = edit
        if last and last[2] != side:
            if last[:2] == (i, j) and [p.text for p in last[3]] == [p.text for p in new]:
                continue  # they did the same thing
            names = [[p.name for p in old[e[0]:e[1]] + e[3] if p.block] for e in (last, edit)]
            if i < at < j and not (new or last[3] or any(p.block for p in old[i:at])):
                i = at  # two neighbors deleted, along with the same empty line
            if i < at:
                both = [n for n in names[0] if n in names[1]] or names[0] + names[1]
                raise Clash(and_so_on(list(dict.fromkeys(both))) or LINES_BETWEEN_HOSTS, dict.fromkeys(both))
            if i == at:
                # new hosts in the same spot. Which goes first is a guess, so it can't matter
                ours, others = ([p for p in e[3] if p.block and p.key not in [o.key for o in old[e[0]:e[1]]]]
                                for e in (last, edit))
                hosts = [set(q for p in new if p.block for q in p.block.patterns or ["*"]) for new in (ours, others)]
                if ours and others and (not all(map(is_concrete, hosts[0] | hosts[1])) or hosts[0] & hosts[1]):
                    raise Clash(and_so_on(list(dict.fromkeys(p.name for p in ours + others))))
        out += [p.text for p in old[at:i]] + [p.text for p in new]
        at, last = j, edit
    text = "".join(out + [p.text for p in old[at:]])
    if not (mine.endswith(b"\n") or theirs.endswith(b"\n")):
        text = re.sub(r"\r?\n\Z", "", text)
    data = text.encode("utf-8", "surrogateescape")
    # fine apart can still be wrong together: one alias added twice, or a jump host one of them removed
    doc = Document.from_bytes(data)
    have, had = aliases(doc), [aliases(d) for d in docs]
    for name, n in have.items():
        if n > max(h[name] for h in had):
            raise Clash(name)
    # a move is a delete and an add, so the add can outlive a delete by the other one
    there = [{p.key: p.name for p in ps if p.block} for ps in (old, *sides, pieces(doc))]
    for key in sorted(there[0].keys() & there[3].keys()):
        if key not in there[1] or key not in there[2]:
            raise Clash(there[0][key])
    named, had_named = (Counter(p.key for p in pieces(doc) if p.block), [Counter(p.key for p in ps if p.block) for ps in (old, *sides)])
    for key, n in named.items():  # both moved it
        if n > max(h[key] for h in had_named):
            raise Clash(there[3][key])
    # the first value wins, so nobody gets to the other side of a shared block without somebody meaning it
    now = pieces(doc)
    spots = [{p.key: n for n, p in enumerate(ps) if p.block} for ps in sides]
    # by name once, this gets to every pair
    known = [(n, p.name, p.block, [s.get(p.key) for s in spots]) for n, p in enumerate(now) if p.block and p.block.kind != "preamble"]
    for w, _, shared, theirs_at in known:
        if shared.patterns and all(map(is_concrete, shared.patterns)):
            continue
        for n, name, block, at_ in known:
            if n == w:
                continue
            was = [a < b for a, b in zip(at_, theirs_at) if a is not None and b is not None]
            if was and (n < w) not in was and (shared.kind == "match" or any(host_matches(shared.patterns, q) for q in block.patterns)):
                raise Clash(name)
    # a heading goes with the host below it, and both can have put another one first
    groups, had_groups = Counter(group_titles(doc)), [Counter(group_titles(d)) for d in docs]
    for title, n in groups.items():
        if n > max(h[title] for h in had_groups):
            raise Clash(GROUP_TITLE.format(title=title))
    gone = [name for name in set(had[1]) | set(had[2]) if name not in have]
    # once for all of them, a config per name takes seconds with hundreds gone
    through = [{hop for b in d.blocks() for hop in jumps_of(b)} for d in ((doc, *docs[1:]) if gone else ())]
    for name in gone:
        if name in through[0] and not any(name not in h and name in t for t, h in zip(through[1:], had[1:])):
            raise Clash(name)
    return data


def merge_over(base: bytes, mine: bytes, theirs: bytes) -> tuple[bytes, list[str]]:
    """merge(), but mine wins on the blocks that both changed. Also returns the names of those.

    Raises Clash if that's not enough, like when they deleted one.
    """
    lost: list[str] = []
    old = [p for p in pieces(Document.from_bytes(base)) if p.block]
    groups = [Counter(group_titles(Document.from_bytes(d))) for d in (base, mine, theirs)]
    while True:
        try:
            both = merge(base, mine, theirs)
            for title, n in Counter(group_titles(Document.from_bytes(both))).items() if lost else []:
                if n > max(g[title] for g in groups):  # came back along with its first host
                    raise Clash(GROUP_TITLE.format(title=title))
            return both, lost
        except Clash as e:
            names = [n for n in e.names if n not in lost]
            now = pieces(Document.from_bytes(theirs))
            if not names or any(sum(p.name == n for p in ps if p.block) != 1 for n in names for ps in (old, now)):
                raise
            back = {p.name: p.text for p in old if p.name in names}
            theirs = "".join(back.get(p.name, p.text) if p.block else p.text for p in now).encode("utf-8", "surrogateescape")
            lost += names
