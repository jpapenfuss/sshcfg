"""What a backup has that the config doesn't, and getting one host back out of it."""
from __future__ import annotations

import sys
import time
from bisect import bisect_left
from itertools import chain
from typing import Callable, Hashable, Iterable

from .groups import share_value
from .hosts import _insert, _label, adds_up, block_label, delete_block, host_matches, set_patterns
from .includes import name_lists
from .model import Block, Document, is_concrete, parse_line, quote_arg
from .notes import _titles, block_groups, note_lines, split_parts
from .sharing import Ledger, _own_first, compare_gets, own_block, uses_from
from .text import *
from .versions import compared

# --- backups ---

def show_time(when: float) -> str:
    """Epoch seconds as local time, to the minute."""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(when))


def age(seconds: float) -> str:
    """Short enough for a column, like "3 days". ago() is the one for sentences."""
    if seconds < 60:
        return NOW if seconds > -60 else FUTURE  # somebody set the clock back
    for size, unit, upto in ((60, MIN, 60), (3600, HOUR, 48), (86400, DAY, 14), (7 * 86400, WEEK, 9),
                             (30.44 * 86400, MONTH, 24), (365.25 * 86400, YEAR, sys.maxsize)):
        n = int(seconds / size)
        if n < upto:
            break
    return f"{n} {unit}{'s' * (n != 1 and unit != MIN)}"


def show_size(size: int) -> str:
    """Bytes for people, 1.5 KB rather than 1536."""
    return f"{size} B" if size < 1000 else SIZE_KB.format(size=size / 1024) if size < 1000 << 10 else SIZE_MB.format(size=size / (1 << 20))


def _block_text(doc: Document, block: Block) -> list[str]:
    """Its lines with their own comments but without line endings, so a CRLF copy still counts as the same."""
    return [ln.raw.rstrip("\r\n") for ln in doc.lines[_own_first(doc, block):block.end]]


def pair_blocks(old: Document, new: Document) -> dict[int, int]:
    """Which block of new each one of old became, by index. The same names can be in there twice."""
    def unpaired(doc: Document, taken: set[int], key: Callable[[Document, Block], Hashable]) -> dict[Hashable, list[int]]:
        """Blocks that don't have a partner yet, by whatever key says about them."""
        out: dict[Hashable, list[int]] = {}
        for b in blocks[id(doc)]:
            if b.index not in taken:
                out.setdefault(key(doc, b), []).append(b.index)
        return out

    def name(doc: Document, b: Block) -> Hashable:
        return b.kind, tuple(b.patterns) or (b.header.value if b.header else "")

    blocks = {id(d): d.blocks() for d in (old, new)}
    pairs: dict[int, int] = {}
    for key in (lambda doc, b: (name(doc, b), tuple(_block_text(doc, b))), name):  # identical ones first
        theirs = unpaired(new, set(pairs.values()), key)
        for k, mine in unpaired(old, set(pairs), key).items():
            pairs.update(zip(mine, theirs.get(k, [])))
    return pairs


def what_changed(old: Document, new: Document) -> tuple[str, str]:
    """In a few words, plus every name involved for searching."""
    if old.to_bytes() == new.to_bytes():
        return NOTHING, ""
    pairs, was, now = pair_blocks(old, new), old.blocks(), new.blocks()

    def names(blocks: Iterable[Block]) -> list[str]:
        return [n for b in blocks for n in ([p for p in b.patterns if is_concrete(p)] or [block_label(b)])]
    # by name, so an alias that moved to another block isn't both gone and new
    lost = names(b for b in was if b.index not in pairs)
    taken = set(pairs.values())
    came = names(b for b in now if b.index not in taken)
    before, after = set(names(was)), set(names(now))
    differ = names(b for b in was if b.index in pairs and _block_text(old, b) != _block_text(new, now[pairs[b.index]]))
    parts, found = [], []
    for verb, group in ((REMOVED, [n for n in lost if n not in after]), (ADDED, [n for n in came if n not in before]),
                        (CHANGED_WORD, differ + [n for n in lost + came if n in before and n in after])):
        group = list(dict.fromkeys(group))
        found += group
        if group:
            more = AND_MORE.format(names=len(group) - 2) if len(group) > 3 else ""
            parts.append(f"{verb} {', '.join(group[:2] if more else group)}{more}")
    if parts:
        return "; ".join(parts), " ".join(found)
    moved = [pairs[b.index] for b in was]
    return ONLY_ORDER if moved != sorted(moved) else ONLY_SPACING_OR_COMMENTS, ""


def changes(old: Document, new: Document) -> list[str]:
    """A diff that says which host a line is in, instead of line numbers.

    Every line starts with -, + or a space. Empty if only line endings differ.
    """
    a, b = ([ln.raw.rstrip("\r\n") for ln in d.lines] for d in (old, new))
    out, head = [], None
    spans = [[(blk.start, blk.end) for blk in d.blocks()[1:] if blk.start is not None] for d in (old, new)]

    def inside(side: int, at: int) -> bool:
        """Whether that line is one of a block's own, below its header."""
        n = bisect_left(spans[side], (at,)) - 1
        return n >= 0 and at < spans[side][n][1]

    for op, i, i2, j, j2 in compared(a, b).get_opcodes() if a != b else []:
        if op == "equal":
            head = next((ln.raw.strip() for ln in reversed(old.lines[i:i2]) if ln.kind == "header"), head)
            continue
        kinds = [ln.kind for ln in old.lines[i:i2] + new.lines[j:j2] if ln.kind in ("option", "header")]
        # not for lines between two hosts, or if one starts right here
        if head and kinds[:1] != ["header"] and (i < i2 and inside(0, i) or j < j2 and inside(1, j)):
            out.append(" " + head)
            head = None  # once is enough
        if "header" in kinds:
            head = None  # the lines below it are in that one, and it's in the diff
        out += ["-" + ln for ln in a[i:i2]] + ["+" + ln for ln in b[j:j2]]
    return out


def _hosts_now(doc: Document, more: Iterable[str]) -> set[str]:
    """Names that have a block of their own, or that are in more, see name_lists()."""
    blocks = doc.blocks()
    lists = {b.index for b in name_lists(blocks, more)}
    return {p for b in blocks if b.index not in lists for p in b.patterns if is_concrete(p)}.union(more)


def lost_hosts(old: Document, doc: Document, more: Iterable[str] = (),
               others: Iterable[str] | None = None) -> list[tuple[int, str, bool]]:
    """Hosts of old that aren't like that in doc: index, names, and whether they're gone altogether. Those go first.

    Shared settings are only in here if there are still two hosts to share them. more is as for name_lists().
    others is every name another file has, a host isn't gone while it's one of those. Without it that's more.
    """
    pairs, blocks, have = pair_blocks(old, doc), doc.blocks(), _hosts_now(doc, more)
    around = have.union(more if others is None else others)
    lists = {b.index for b in name_lists(old.blocks(), more)}
    out = []
    for b in old.blocks():
        if b.kind != "host" or not b.patterns or (
                b.index in pairs and _block_text(old, b) == _block_text(doc, blocks[pairs[b.index]])):
            continue
        shared = b.index in lists
        if not shared or len(have & set(b.patterns)) > 1:
            out.append((b.index, block_label(b), b.index not in pairs and (shared or not around & set(b.patterns))))
    return sorted(out, key=lambda h: not h[2])


def _place_in_group(doc: Document, after: int, title: str | None) -> int:
    """Line index for a block behind the one with index after, as far down as it goes before the next one.

    There can be headings in between. title is the group it should end up in, None for none, if that's there.
    """
    parts, at, places = split_parts(doc), 0, []
    titles = [p.title for p in parts if p.kind == "heading"]
    seen = False
    for part in parts:
        if seen and part.block:
            break
        seen = seen or bool(part.block and part.block.index == after)
        at += len(part.lines) + len(part.after)
        if seen:
            places.append((at, titles[part.group] if part.group >= 0 and part.kind != "close" else None))
    return next((at for at, group in reversed(places) if group == title), places[-1][0])


def _put_block(doc: Document, old: Document, index: int, sharing: list[str]) -> None:
    """put_back() without what the host shares with others.

    If it's gone it comes back where it used to be, and its aliases leave whatever block has them now.
    sharing is for a block with shared settings: the hosts it's for now, which keep their own.
    """
    block = old.blocks()[index]
    lines = [parse_line(raw + doc.eol) for raw in _block_text(old, block)]
    if sharing:
        n = next(n for n, ln in enumerate(lines) if ln.kind == "header")
        lines[n] = lines[n].with_value(" ".join(map(quote_arg, sharing)))
    pairs = pair_blocks(old, doc)
    if index in pairs:
        now = doc.blocks()[pairs[index]]
        doc.lines[_own_first(doc, now):now.end] = lines
        return
    # an alias can only be in one place, so take it from whoever has it now
    names, at = {p for p in block.patterns if is_concrete(p) and not sharing}, None
    for b in reversed(doc.blocks()):
        if b.index in pairs.values() or not names & set(b.patterns):
            continue
        rest, at = [p for p in b.patterns if p not in names], _own_first(doc, b)
        if any(not p.startswith("!") for p in rest):
            set_patterns(doc, b, rest)
        else:
            delete_block(doc, b)
    if at is None:
        # below the one it used to follow, but above any newer one that would beat it
        pairs, blocks = pair_blocks(old, doc), doc.blocks()
        before = {pairs[i] for i in range(index) if i in pairs}
        at = _place_in_group(doc, pairs[max(i for i in range(index) if i in pairs)], block_groups(old).get(index))
        for b in blocks[1:]:
            if b.index not in before and not (sharing and set(b.patterns) & set(sharing)) and (
                    b.kind == "match" or any(host_matches(b.patterns, p) for p in block.patterns)):
                at = min(at, _own_first(doc, b))
                break
    if at < len(doc.lines) and doc.lines[at].kind != "blank":
        doc.lines.insert(at, parse_line(doc.eol))
    under = _own_first(old, block) > block.first and _titles(doc.lines[at - 1:at])  # right below its heading, as before
    if at and doc.lines[at - 1].kind != "blank" and not under:
        _insert(doc, at, "")
        at += 1
    doc.lines[at:at] = lines


def put_back(doc: Document, old: Document, index: int, more: Iterable[str] = ()) -> None:
    """Make one host what it was in old, and leave the others alone. index is its block's place in old.

    That includes what it shared with others by name. If those shared settings are gone, it gets them itself.
    Shared settings only come back for the hosts there are now. more is as for name_lists().
    """
    block = old.blocks()[index]
    lists = name_lists(old.blocks(), more)
    if index in {b.index for b in lists}:
        have = _hosts_now(doc, more)
        _put_block(doc, old, index, [p for p in block.patterns if p in have])
        return
    missing = []
    for name in filter(is_concrete, block.patterns):
        used: set[int] = set()  # the same names can share two blocks
        for shared in lists:
            if name not in shared.patterns:
                continue
            # as if it were back already, or the settings it still shares look like somebody else's
            now = {b.index for b in name_lists(doc.blocks(), chain(more, filter(is_concrete, block.patterns)))}
            # it can be down to one name, so name_lists() won't do
            rest = [b for b in doc.blocks() if b.patterns and set(b.patterns) <= set(shared.patterns) and (
                b.index in now or len(b.patterns) == 1 and (
                    b.patterns[0] in more or own_block(doc, b.patterns[0], more).index != b.index))]
            keys = {ln.key for ln in shared.options}
            rest = [b for b in rest if b.index not in used and keys & {ln.key for ln in b.options}]
            if not rest:
                missing.append((name, shared))
                continue
            said = [(ln.key, ln.value) for ln in shared.options]
            same = next((b for b in rest if [(ln.key, ln.value) for ln in b.options] == said), rest[0])
            used.add(same.index)
            if name not in same.patterns:
                assert same.header and same.start is not None
                names = [p for p in shared.patterns if p == name or p in same.patterns]
                doc.lines[same.start] = same.header.with_value(" ".join(map(quote_arg, names)))
    _put_block(doc, old, index, [])  # after its lists are back to what they were, it can go by those
    above: dict[str, int] = {}  # lines that went in at the top so far
    for name, shared in missing:
        at = own_block(doc, name, more).index
        for ln in uses_from(Ledger(old, []), shared, name):
            own = doc.blocks()[at]
            if shared.index < index and own.start is not None:  # what came first still has to, but below the note
                spot = own.start + 1 + sum(x in doc.lines[own.start + 1:own.end] for x in note_lines(doc, own))
                _insert(doc, spot + above.get(name, 0), ln.raw.rstrip("\r\n"))
                above[name] = above.get(name, 0) + 1
            else:
                _insert(doc, own.end, ln.raw.rstrip("\r\n"))


def not_as_before(old: Ledger, now: Ledger, name: str) -> list[str]:
    """Labels of the options a host gets another value for than it did in old, wherever they come from."""
    ledgers = old, now
    out = []
    for key in compare_gets(ledgers[0], ledgers[1], [name]).get(name, []):
        lines = [w[1] for w in (g.winner(name, key) for g in ledgers) if w]
        # with a Match around the same value can count as different
        if lines and (len(lines) == 1 or adds_up(key) or share_value(lines[0]) != share_value(lines[1])):
            out.append(_label(lines[0]))
    return out
