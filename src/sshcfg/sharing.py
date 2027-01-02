"""Settings that several hosts share, and whether a change to them leaves every host with what it has."""
from __future__ import annotations

import re
from collections import Counter
from typing import Callable, Dict, Iterable, Iterator, List, Mapping, NamedTuple, Tuple, Union

from .groups import ANYWHERE, OrderCheck, Said, anywhere_changes, match_asks, share_value, taken_anywhere
from .hosts import (
    RIVAL, Reach, _common_name, _decode, _indent, _insert, _insert_header, _label, _rules, _setting, _spot, adds_up,
    alias_error, applies, beats, delete_block, hops, host_matches,
)
from .includes import ONLY_SSH, Source, load_includes, name_lists, pulled_in
from .model import RENAMED, _WS, Block, Document, Line, is_concrete, parse_line, quote_arg, split_args
from .notes import _above, note_lines
from .text import *

# --- sharing settings between hosts ---
#
# ssh takes the first value it finds, so moving a line can change a host nobody was thinking of. That's why nothing
# here argues about whether a move is safe. We make the new config and compare what every host gets before and after.

SHARE_ASK = 64  # hosts ssh gets asked about before a move, twice each. Our own comparison covers all of them
Got = Tuple[Tuple[str, ...], str, Union[str, Tuple[str, ...]]]  # the Match lines it depends on, option and value
GETS = Dict[str, Tuple[Got, ...]]  # what counts for a name, by option, in the order ssh comes across it


def share_key(line: Line) -> str:
    """What a line is about: the option under its current name, and one for the two that rule each other out."""
    key = RENAMED.get(line.key, line.key)
    return "proxyjump" if key in RIVAL else key


def full_names(doc: Document, sources: list[Source]) -> bool:
    """Whether ssh may look up the full name of a host, and then go by that. No telling what it'll be."""
    return any(ln.key == "canonicalizehostname" and ln.value.strip('"').lower() not in ("no", "false")
               for d in [doc] + [s.doc for s in sources] for ln in d.lines)


class Ledger:
    """What every name gets from a config, to compare it with another version of that config.

    Nobody knows how a Match or an unreadable Include turns out. So those go in as they are, with the settings they
    could look at or decide on: moving one of these past them counts as a change, whatever ssh would make of it.
    """

    def __init__(self, doc: Document, sources: list[Source], matches: bool = True) -> None:
        """sources are the included files. They still fit after an edit, as long as no Include line changed.

        Without matches it leaves out Match blocks.
        """
        self.doc, self.pulled, self.matches = doc, pulled_in(sources), matches
        self.known: dict[int, tuple[Reach, list[Block]]] = {}  # by document: how to find blocks, and the Match ones
        # by the id() of an Include line, see behind(): its files, the ones to always look in, and where the blocks are
        self.behinds: dict[int, tuple[list[Source], set[int], Reach, dict[int, set[int]]]] = {}
        self.belows: dict[int, list[Block]] = {}  # by document, for below()
        self.everybodys: dict[str, Line] | None = None  # taken_anywhere()'s
        self.canonical = full_names(doc, sources)
        self.twice = self.canonical or any(ln.key == "match" and "final" in ln.value.lower()
                                           for d in [doc] + [s.doc for s in sources] for ln in d.lines)

    def lines(self, name: str) -> Iterator[tuple[Block, Line, tuple[str, ...]]]:
        """Every line that could count for name, in ssh's order. With the Match lines it depends on, if any.

        A Match also shows up itself, and so does an Include that only ssh can follow.
        """
        yield from self.one_pass(name)
        if self.twice:  # ssh starts over then, and Host lines go by the address
            address = next((_decode(ln, "single") for _, ln, _ in self.one_pass(name) if ln.key == "hostname"), name)
            yield from self.one_pass(address.replace("%h", name).lower())

    def one_pass(self, name: str, doc: Document | None = None,
                 when: tuple[str, ...] = ()) -> Iterator[tuple[Block, Line, tuple[str, ...]]]:
        """lines() for ssh going over the config once.

        doc is the included file we're in, if any. when are the Match lines that got us there.
        """
        doc = doc or self.doc
        if id(doc) not in self.known:
            blocks = doc.blocks()
            self.known[id(doc)] = Reach(blocks), [b for b in blocks if b.kind == "match" and b.options and self.matches]
        reach, matches = self.known[id(doc)]
        found = reach.blocks(name)
        for b in sorted(found + matches, key=lambda b: b.index) if matches else found:
            inner = when
            if b.kind == "match":
                assert b.header
                yield b, b.header, when
                inner += b.header.value,
            for line in b.options:
                if line.key != "include":
                    yield b, line, inner
                    continue
                for s in self.behind(line, name):
                    yield from self.one_pass(name, s.doc, inner)
                if set(line.value) & ONLY_SSH:
                    yield b, line, inner

    def behind(self, line: Line, name: str) -> list[Source]:
        """The files an Include reads that can have something for name, in order. Trying them all takes forever with
        a file per host."""
        if id(line) not in self.behinds:
            files = self.pulled.get(id(line), [])
            always: set[int] = set()
            found: dict[int, Block] = {}
            home: dict[int, set[int]] = {}
            for n, s in enumerate(files):
                blocks, open_end = self.below(s.doc, set())
                if open_end:
                    always.add(n)
                for b in blocks:
                    found[id(b)] = b
                    home.setdefault(id(b), set()).add(n)
            self.behinds[id(line)] = files, always, Reach([*found.values()]), home
        files, always, reach, home = self.behinds[id(line)]
        return [files[n] for n in sorted(always.union(*(home[id(b)] for b in reach.blocks(name))))]

    def below(self, doc: Document, seen: set[int]) -> tuple[list[Block], bool]:
        """The blocks in a file and all that it includes, and whether something in there counts whatever the name is."""
        if id(doc) in seen:
            return [], False
        seen.add(id(doc))
        if id(doc) not in self.belows:
            self.belows[id(doc)] = [b for b in doc.blocks() if b.options and (self.matches or b.kind != "match")]
        # an Include at the top of a file is there for every host, but only what it reads matters
        out = [b for b in self.belows[id(doc)] if any(ln.key != "include" for ln in b.options)]
        open_end = False
        for b in self.belows[id(doc)]:
            open_end = open_end or b.kind == "match"
            for ln in b.options:
                if ln.key == "include":
                    open_end = open_end or bool(set(ln.value) & ONLY_SSH)
                    for s in self.pulled.get(id(ln), []):
                        more, end = self.below(s.doc, seen)
                        out += more
                        open_end = open_end or end
        return out, open_end

    def anywhere(self) -> dict[str, Line]:
        """The lines that count for every name, see ANYWHERE."""
        if self.everybodys is None:
            # nearly no config has one, and then a look at the lines is enough
            docs = [self.doc] + [s.doc for files in self.pulled.values() for s in files]
            self.everybodys = taken_anywhere(self.doc.blocks(), lambda line: [
                b for s in self.pulled.get(id(line), []) for b in s.doc.blocks()]) if any(
                    ln.key in ANYWHERE for d in docs for ln in d.lines) else {}
        return self.everybodys

    def gets(self, name: str) -> GETS:
        """What counts for name. Two configs where this is the same do the same for it."""
        out: dict[str, list[Got]] = {}
        done: dict[str, Line] = {}
        for _, line, when in self.lines(name):
            if line.kind == "header":  # what it asks about has to be the same at this point
                for key in match_asks(line):
                    out.setdefault(key, []).append((when, "match", line.value))
                continue
            if line.key == "include":
                for seen in out.values():
                    seen.append((when, "include", line.value))
                continue
            key = share_key(line)
            entry = when, line.key, share_value(line)
            if not beats(line, line) or key in done and beats(done[key], line) or (key in ("identityfile", "certificatefile") and entry in out.get(key, [])):
                continue  # ssh skips a key it already has
            out.setdefault(key, []).append(entry)
            if not when and not adds_up(line.key):
                done.setdefault(key, line)
        for key in ANYWHERE:  # whatever applies to the name, it's this line
            last = self.anywhere().get(key)
            out.pop(key, None)
            if last:
                out[key] = [((), key, share_value(last))]
        return {k: tuple(v) for k, v in out.items()}

    def winner(self, name: str, key: str) -> tuple[Block, Line] | None:
        """The line that settles an option for name, not counting Match. key is share_key()'s."""
        return next(((b, ln) for b, ln, when in self.lines(name)
                     if not when and ln.kind == "option" and share_key(ln) == key and beats(ln, ln)), None)


Changed = Dict[str, List[str]]  # names to the options that wouldn't be the same


def compare_gets(before: Ledger, after: Ledger, names: Iterable[str]) -> Changed:
    """Who would get something else, and which options. Empty is the proof that a move is safe."""
    out: Changed = {}
    for name in names:
        a, b = before.gets(name), after.gets(name)
        if a != b:
            out[name] = [k for k in dict.fromkeys([*a, *b]) if a.get(k) != b.get(k)]
    return out


def every_name(doc: Document, sources: list[Source]) -> list[str]:
    """All the names this config is used for: aliases here and in included files, and hosts something jumps through."""
    names: dict[str, None] = {}
    for d in [doc] + [s.doc for s in sources]:
        for ln in d.lines:
            if ln.key == "host":
                names.update((p, None) for p in split_args(ln.value) if is_concrete(p))
            elif ln.key == "proxyjump":
                names.update((h, None) for h in hops(ln.value) if is_concrete(h))
    return list(names)


def why_changed(before: Ledger, after: Ledger, name: str, key: str) -> str:
    """In a sentence, what a move would do to one option of one host."""
    if key in ANYWHERE:
        counts = after.anywhere().get(key) or before.anywhere()[key]
        return TAKEN_FROM_ANY_BLOCK.format(label=_label(counts))
    old, new = before.winner(name, key), after.winner(name, key)
    if not old or not new:
        block, line = old or new or (None, None)
        if not block or not line:
            return MATCH_BLOCK_COULD_DECIDE.format(name=name)
        return f"{name} {WOULD_LOSE if old else WOULD_GET} {_setting(line)}."
    if adds_up(key):
        a, b = ({e for e in ln.gets(name).get(key, ()) if e[1] == key} for ln in (before, after))
        how = OTHER_VALUES if a != b else SAME_ONES_IN_ANOTHER_ORDER
        return WOULD_GET_FOR.format(name=name, how=how, label=_label(new[1]))
    if old[1].key == new[1].key and share_value(old[1]) == share_value(new[1]):
        return MATCH_BLOCK_OR_INCLUDE.format(name=name)
    return WOULD_GET_FROM.format(name=name, new=_setting(new[1]), new2=_spot(new[0]))


def said_change(was: Said | None, now: Said | None) -> str:
    """Two versions of an option next to each other. None is for unset."""
    old, had = was or ("", (UNSET,))
    label, has = now or (old, (UNSET,))
    return NEW_HAS_WAS_OLD_HAD.format(new=label, has=', '.join(has), old=(old + ' ') * bool(old and old != label), had=', '.join(had))


def differences(before: Ledger, old: str, after: Ledger, new: str) -> dict[str, str]:
    """What new gets that old didn't, by option, for a host that got another name or a copy. In words."""
    a, b = before.gets(old), after.gets(new)
    said = {k: (FarCheck.said(before, old, k), FarCheck.said(after, new, k))
            for k in dict.fromkeys([*a, *b]) if a.get(k) != b.get(k)}
    return {k: said_change(was, now) for k, (was, now) in said.items() if was != now
            and not (k == "proxyjump" and all(v is None or v[1] == ("none",) for v in (was, now)))}


class FarCheck:
    """OrderCheck for blocks that go to another file. Looks at what everybody gets before and after."""

    def __init__(self, root: Document, ssh_dir: str, files: Callable[[str], Document], moved: list[Block]) -> None:
        """root is the config, files gives the included ones by real path, always the same one. moved are the blocks."""
        self.root, self.ssh_dir, self.files, self.moved = root, ssh_dir, files, moved
        self.sources = load_includes(root, ssh_dir, files)[0]
        self.before = Ledger(root, self.sources)
        known = every_name(root, self.sources)
        self.names = {n: n for n in known if self.before.twice or any(applies(b, n) for b in moved)}
        docs = {id(d): d for d in [root] + [s.doc for s in self.sources]}
        others = {p for d in docs.values() for b in d.blocks() if b.kind == "host" for p in b.patterns}
        # a wildcard with an Include below it narrows what's in there. A name can take that one, a second that has the
        # same setting and the one that moves. Only a wildcard moving can get to a name nobody wrote down, and with
        # thousands of files it's too much to try them all for any less
        moving = [p for b in moved for p in b.patterns if not is_concrete(p)]
        if moving:
            keys = {share_key(ln) for b in moved for ln in b.options}
            guards = {p for d in docs.values() for b in d.blocks() if any(ln.key == "include" for ln in b.options)
                      for p in b.patterns if not is_concrete(p) and not p.startswith("!")}
            same = {p for d in docs.values() for b in d.blocks() if b.kind == "host" and any(
                share_key(ln) in keys for ln in b.options) for p in b.patterns if not is_concrete(p) and not p.startswith("!")}
            for guard in guards:
                for q in same:
                    shared = None if q == guard else _common_name(guard, q)
                    if shared is not None and any(host_matches([p], shared) for p in moving):
                        self.names.setdefault(shared, OTHER_NAMES_THAT_MATCH_PART + BOTH_AND.format(p=guard, q=q))
        for p in dict.fromkeys(p for b in moved for p in b.patterns):
            # out from under a narrow Include it reaches names it never did, whether another wildcard has them or not
            alone = p[p.startswith("!"):]
            shared = None if is_concrete(alone) else _common_name(alone, "*")
            for name in [] if shared is None else [shared, shared.replace("\ue000", ""), shared.replace("\ue000", "\ue000" * 8)]:
                if host_matches([alone], name):
                    self.names.setdefault(name, OTHER_NAMES_THAT_MATCH_PART + alone)
            for q in others:  # names nobody wrote down, or only to shut them out
                a, b = p[p.startswith("!"):], q[q.startswith("!"):]
                if is_concrete(a) or is_concrete(b):
                    for name, written in ((a, p), (b, q)):
                        if written.startswith("!") and is_concrete(name):
                            self.names.setdefault(name, name)
                    continue
                shared = _common_name(a, b)
                if shared is not None:
                    self.names.setdefault(shared, OTHER_NAMES_THAT_MATCH_PART + (
                        a if b in ("*", a) else b if a == "*" else BOTH_AND.format(p=a, q=b)))

    def changes(self, new: Mapping[int, Document]) -> tuple[dict[str, list[str]], list[str]]:
        """Like OrderCheck.changes(). new has the documents to use in place of others, by id()."""
        root = new.get(id(self.root), self.root)

        def read(path: str) -> Document:
            """The new version, if there is one."""
            doc = self.files(path)
            return new.get(id(doc), doc)
        after = Ledger(root, load_includes(root, self.ssh_dir, read)[0])
        out = anywhere_changes(self.before.anywhere(), after.anywhere())
        maybe: dict[str, None] = {}
        def conditional(ledger: Ledger, name: str) -> list[Got]:
            """What could give name a proxy, without the nones that are there whatever happens."""
            return [got for got in ledger.gets(name).get("proxyjump", ()) if got[0] or got[2] not in ("none", ("none",))]
        for name, keys in compare_gets(self.before, after, self.names).items():
            for key in keys:
                if key in ANYWHERE:
                    continue  # anywhere_changes() has said so
                was, now = (self.said(ledger, name, key) for ledger in (self.before, after))
                if key == "proxyjump" and all(said is None or said[1] == ("none",) for said in (was, now)) \
                        and conditional(self.before, name) == conditional(after, name):
                    continue  # no proxy either way
                if was == now:
                    maybe[MATCH_BLOCK_OR_INCLUDE_COULD.format(names=self.names[name])] = None
                    continue
                text = said_change(was, now)
                called = out.setdefault(text, [])
                called += [self.names[name]] * (self.names[name] not in called)
        return out, list(maybe)

    @staticmethod
    def said(ledger: Ledger, name: str, key: str) -> Said | None:
        """What name gets for an option, not counting Match. None if nothing sets it."""
        lines: list[Line] = []
        for _, ln, when in ledger.lines(name):
            if ln.kind == "option" and not when and share_key(ln) == key and not any(
                    ln.key == o.key and share_value(ln) == share_value(o) for o in lines):
                lines.append(ln)
                if not adds_up(ln.key):
                    break
        return OrderCheck.value(lines) if lines else None


class Common(NamedTuple):
    """A setting several blocks have, and what sharing it takes."""
    key: str
    label: str
    value: str  # for the list
    lines: list[Line]  # what goes from the hosts
    raw: list[str]  # what comes instead, without an indent
    keep: list[Block]  # blocks that keep a value of their own
    why: str = ""  # why it can't be shared, if that's clear already


def _shared_line(lines: list[Line], value: str = "") -> str:
    """One line for several that say the same, or with this value. The comments behind them all come along."""
    said = dict.fromkeys(ln.trail.strip().lstrip("#").strip() for ln in lines)
    comment = "; ".join(c for c in said if c)
    return f"{lines[0].keyword}{lines[0].sep or ' '}{value or lines[0].value}" + (f" # {comment}" if comment else "")


def common_settings(blocks: list[Block]) -> list[Common]:
    """What at least two of these blocks agree on, in the first one's order. Whether it's safe to move is open.

    Of an option that adds up, like IdentityFile, only what all of them have: last and in the same order, or elsewhere
    and then with why it can't be shared.
    """
    have = [{} for _ in blocks]  # type: list[dict[str, list[Line]]]
    for b, mine in zip(blocks, have):
        for ln in b.options:
            mine.setdefault(ln.key, []).append(ln)
    out = []
    for key in dict.fromkeys(k for mine in have for k in mine):
        # IgnoreUnknown has to stay above what it's for
        if key in ("include", "ignoreunknown"):
            continue
        own = [mine.get(key, []) for mine in have]
        label = _label(next(ln for lines in own for ln in lines))
        if adds_up(key):
            values = [[share_value(ln) for ln in lines] for lines in own]
            n = 0  # the last ones can go behind without changing the order, the first can't
            while all(len(v) > n for v in values) and len({v[-1 - n] for v in values}) == 1:
                n += 1
            if n:
                tails = [lines[-n:] for lines in own]
                raw = [_shared_line(list(same)) for same in zip(*tails)]
                out.append(Common(key, label, ", ".join(ln.value for ln in tails[0]), sum(tails, []), raw, []))
            for v in dict.fromkeys(values[0][:len(values[0]) - n]):
                if all(v in others for others in values):
                    who = next((b for b, vs in zip(blocks, values) if vs[len(vs) - n - 1] != v), blocks[0])
                    out.append(Common(key, label, str(v), [], [], [],
                                      HAS_OTHERS_AFTER_IT_SHARED.format(who=_spot(who))))
            continue
        votes = Counter(share_value(lines[0]) for lines in own if lines)
        value, n = votes.most_common(1)[0]
        if n > 1:
            # every line of it, or a second one that was ignored so far would take over
            same = [lines for lines in own if lines and share_value(lines[0]) == value]
            keep = [b for b, lines in zip(blocks, own) if lines and share_value(lines[0]) != value]
            out.append(Common(key, label, _decode(same[0][0], _rules(key)[0]) if isinstance(value, str) else " ".join(value), sum(same, []),
                              [_shared_line([lines[0] for lines in same])], keep))
    return out


def share_places(blocks: list[Block], last: int) -> list[int | None]:
    """Where a shared block could go, best first. It goes in front of the block with that index, None is the end.

    last is the index of the last block that has these settings now, it has to go behind that one.
    Right before Defaults is what people expect. But a wildcard on the way there may set the same thing.
    """
    behind = blocks[last + 1:]
    out: list[int | None] = [next((b.index for b in reversed(behind) if b.patterns == ["*"]), None)]
    out += [b.index for b in behind if b.kind == "match" or not all(map(is_concrete, b.patterns))][:1]
    out.append(behind[0].index if behind else None)
    return list(dict.fromkeys(out))


def move_shared(doc: Document, picks: list[Common], to: list[str] | int, place: int | None = None) -> Document:
    """A new document with these settings in one place. picks are from common_settings().

    to is the patterns of a new block, or the index of one that's there.
    place is one of share_places(), for a new block.
    """
    drop = {id(ln) for c in picks for ln in c.lines}
    old = doc.blocks()
    tops = {id(doc.lines[b.first]) for b in old if b.header}
    new = Document([])
    for ln in doc.lines:  # in one go, a thousand hosts take too long one by one
        if id(ln) in drop:
            continue
        # with the option between them gone, a comment would pass for the next host's
        if id(ln) in tops and new.lines and new.lines[-1].kind == "comment" and new.lines[-1].indent in ("", ln.indent):
            new.lines.append(parse_line(doc.eol))
        new.lines.append(ln)
    blocks = new.blocks()
    raws = [(c.key, raw) for c in picks for raw in c.raw]
    if isinstance(to, int):
        at, indent = blocks[to].end, _indent(blocks[to])
        has = {(ln.key, share_value(ln)) for ln in blocks[to].options}
        raws = [(key, raw) for key, raw in raws if (key, share_value(parse_line(raw))) not in has]
    else:
        at = len(new.lines) if place is None else blocks[place].first
        header = parse_line("Host " + " ".join(map(quote_arg, to)))
        first = next((b for b in old for ln in b.options if id(ln) in drop), None)
        indent = _indent(first) if first else "    "
        _insert_header(new, at, header.raw)
        at = 1 + next(i for i in range(at, len(new.lines)) if new.lines[i].kind == "header")
    for n, (_, raw) in enumerate(raws):
        _insert(new, at + n, indent + raw)
    return new


def moved_lines(old: Document, new: Document) -> list[str]:
    """changes() for a document made from old by moving lines, going by which ones they are.

    Hosts have lines in common here, and a plain diff would pair up one host's with another's.
    """
    was, now = {id(ln) for ln in old.lines}, {id(ln) for ln in new.lines}
    out: list[str] = []
    i = j = 0
    head, shown = "", True  # the host we're in, and if it's in out yet. The top of the file has no name to show
    while i < len(old.lines) or j < len(new.lines):
        if i < len(old.lines) and id(old.lines[i]) not in now:
            sign, line = "-", old.lines[i]
            i += 1
        elif j < len(new.lines) and id(new.lines[j]) not in was:
            sign, line = "+", new.lines[j]
            j += 1
        else:  # what stays is in the same order in both
            sign, line = "", new.lines[j]
            i, j = i + 1, j + 1
        if line.kind == "header":
            head, shown = line.raw.strip(), bool(sign)
        if sign and line.kind == "option" and not shown:
            out.append(" " + head)
            shown = True
        if sign:
            out.append(sign + line.raw.rstrip("\r\n"))
    return out


def write_into(doc: Document, block: Block, sources: list[Source], names: list[str],
               root: Document | None = None) -> Document:
    """A new document without that block, where each of the names has the settings itself that it got from there.

    Only an attempt. Names that share a block or sit in another file can come out wrong, so compare after. root is
    as for follow_names().
    """
    root = root or doc
    ledger, blocks = ledger_of(root, sources, doc), doc.blocks()
    lists = {b.index for b in name_lists(blocks, lone_names(sources, doc, root))} | {block.index}
    homes: dict[str, Block] = {}
    for b in blocks:
        for p in b.patterns if b.index not in lists else []:
            homes.setdefault(p, b)
    todo: dict[int, dict[int, Line]] = {}  # lines each block gets. By id(), several of its names can want the same
    for name in names:
        if name in homes:
            for ln in uses_from(ledger, block, name):
                todo.setdefault(homes[name].index, {})[id(ln)] = ln
    new = Document(list(doc.lines))
    for index in sorted(todo, reverse=True):  # bottom up, so the rest stay where they are
        b, indent = blocks[index], _indent(blocks[index] if blocks[index].options else block)
        lines = [ln for ln in block.options if id(ln) in todo[index]]
        at = b.end
        if index > block.index and b.start is not None:  # what came first still has to, but below the note
            at = b.start + 1 + sum(ln in doc.lines[b.start + 1:b.end] for ln in note_lines(doc, b))
        for n, ln in enumerate(lines):
            _insert(new, at + n, indent + ln.raw.strip(_WS + "\n"))
    delete_block(new, new.blocks()[block.index])
    return new


def uses_from(ledger: Ledger, block: Block, name: str) -> list[Line]:
    """The lines of one block that name really gets, so not the ones something earlier already sets."""
    mine, out = {id(ln) for ln in block.options}, []
    seen: dict[str, Line] = {}
    for _, line, when in ledger.lines(name):
        if line.kind == "header" or line.key == "include":
            continue
        key = share_key(line)
        if not beats(line, line):
            continue
        if id(line) in mine and (key not in seen or adds_up(line.key) or not beats(seen[key], line)):
            mine.discard(id(line))  # ssh can go over the config twice
            out.append(line)
        if not when:
            seen.setdefault(key, line)
    return out


def shut_out(doc: Document, new: Mapping[str, list[str]]) -> list[Block]:
    """Blocks with a !name for one of these, if that becomes something else. new is as for follow_names()."""
    names = {f"!{old}" for old, now in new.items() if now and now != [old]}
    return [b for b in doc.blocks() if names & set(b.patterns)] if names else []


def own_block(doc: Document, name: str, more: Iterable[str] = ()) -> Block:
    """The block that's about this host, not one with settings it shares. There has to be one with that name.

    more is as for name_lists().
    """
    blocks = doc.blocks()
    lists = {b.index for b in name_lists(blocks, more)}
    return min((b for b in blocks if name in b.patterns), key=lambda b: (b.index in lists, b.index))


def listed_names(sources: list[Source], doc: Document | None = None, root: Document | None = None) -> set[str]:
    """The hosts from included files that show up in the list.

    For an edit in one of those, doc is that one and root the config: then it's the hosts from all files but doc.
    That's every name another file provides. For name_lists() only lone_names() count.
    """
    docs = {id(d): d for d in [s.doc for s in sources if s.listed] + ([root] if root else []) if d is not doc}
    return {p for d in docs.values() for ln in d.lines if ln.key == "host" for p in split_args(ln.value)}


def lone_names(sources: list[Source], doc: Document | None = None, root: Document | None = None) -> set[str]:
    """The hosts from other files that count as hosts already for name_lists(): the ones with a Host line to themselves.

    A name that's only on a line with others doesn't, or the same Host a b in two files would each be what the other
    one's hosts share, and host_rows() goes by this too. doc and root are as for listed_names().
    """
    docs = {id(d): d for d in [s.doc for s in sources if s.listed] + ([root] if root else []) if d is not doc}
    return {ps[0] for d in docs.values() for ps in (split_args(ln.value) for ln in d.lines if ln.key == "host")
            if len(ps) == 1}


def ledger_of(root: Document, sources: list[Source], doc: Document, new: Document | None = None) -> Ledger:
    """What everybody gets from the config root, with new in place of doc, which is root or an included file."""
    if doc is root:
        return Ledger(new or root, sources)
    return Ledger(root, [s._replace(doc=new) if new and s.doc is doc else s for s in sources])


def follow_names(doc: Document, sources: list[Source], change: Callable[[], object],
                 new: dict[str, list[str]], root: Document | None = None) -> None:
    """Run an edit that renames, copies or deletes hosts, and do the same to the lines that share settings by name.

    change is the edit. new is what each name becomes: itself and a copy, another one, or nothing. root is the config
    if doc is an included file. A !name stays out under its new name too, or a jump host could end up behind itself.
    """
    root = root or doc
    barred = [b.header for b in shut_out(doc, new)]
    headers = [b.header for b in name_lists(doc.blocks(), lone_names(sources, doc, root))
               if set(new) & set(b.patterns)]
    change()
    for header in barred:
        start = next((n for n, ln in enumerate(doc.lines) if ln is header), None)
        if start is not None and header:
            names = [f"!{n}" if p[:1] == "!" else p for p in split_args(header.value)
                     for n in (new.get(p[1:]) or [p[1:]] if p[:1] == "!" else [p])]
            doc.lines[start] = header.with_value(" ".join(map(quote_arg, dict.fromkeys(names))))
    alone: list[Line] = []
    for header in headers:
        block = next((b for b in doc.blocks() if b.header is header), None)
        if not block or not block.header or block.start is None:
            continue
        names = list(dict.fromkeys(n for p in block.patterns for n in new.get(p, [p])))
        if names:
            doc.lines[block.start] = block.header.with_value(" ".join(map(quote_arg, names)))
            alone += [doc.lines[block.start]] * (len(names) == 1)
        else:
            delete_block(doc, block)
    for header in alone:  # nobody to share with, and it would look like a second host with that name
        block = next(b for b in doc.blocks() if b.header is header)
        before, after = ledger_of(root, sources, doc), write_into(doc, block, sources, block.patterns, root)
        if not compare_gets(before, ledger_of(root, sources, doc, after), every_name(root, sources)):
            doc.lines[:] = after.lines


def suggest_pattern(names: list[str]) -> str | None:
    """A wildcard these names have in common, None if there's no obvious one. It may well match others too."""
    if len(names) < 2:
        return None

    def shared(names: list[str]) -> str:
        """What they all start with. The first and last by name differ the most."""
        a, b = min(names), max(names)
        return a[:next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))]
    start, end = shared(names), shared([n[::-1] for n in names])[::-1]
    stem = start.rstrip("0123456789")
    if stem and all(re.fullmatch(r"\d+", n[len(stem):]) for n in names):
        return stem + "*"  # web1 and web12 are about web, not web1
    # whole words only, web-front and web-forge aren't about web-f
    start = re.match(r"(?:.*[-._:])?", start, re.S)[0]  # type: ignore[index]  # matches anything
    end = re.search(r"(?:[-._:].*)?$", end, re.S)[0]  # type: ignore[index]
    if not (start or end) or any(len(n) < len(start) + len(end) for n in names):
        return None
    return f"{start}*{end}"


def in_plain(pattern: str) -> str:
    """What a wildcard stands for, without the wildcard."""
    start, star, end = pattern.partition("*")
    if star and is_concrete(start + end):
        both = [STARTS_WITH.format(start=start)] * bool(start) + [ENDS_WITH.format(end=end)] * bool(end)
        return EVERY_NAME.format(both=AND.join(both)) if both else EVERY_NAME_2
    return EVERY_NAME_THAT_LOOKS.format(pattern=pattern)


def patterns_error(patterns: list[str], names: set[str]) -> str | None:
    """What's wrong with who a new shared block is for, None if it's fine. names are the hosts there are."""
    if all(p.startswith("!") for p in patterns):
        return ONLY_LEAVES_HOSTS_OUT_SAY if patterns else TYPE_AT_LEAST_ONE_NAME
    if "*" in patterns and len(patterns) == 1:
        return ALONE_IS_EVERY_HOST
    for p in patterns:
        plain = re.sub("[*?]", "x", p[p.startswith("!"):])
        error = alias_error(plain)
        if error:
            return PUT_SPACES_BETWEEN_NAMES if "," in p else error.replace("alias", p, 1)
    lost = [p for p in patterns if is_concrete(p) and p not in names]
    if lost:
        return ISNT_IN_YOUR_LIST_ADD.format(lost=lost[0])
    if len(patterns) == 1 and is_concrete(patterns[0]):
        return THATS_ONLY_TO_CHANGE.format(patterns=patterns[0])
    return None


def _own_first(doc: Document, block: Block) -> int:
    """Where the lines about the block itself start. The heading of its group can sit right on top of them."""
    if block.start is None or block.first == block.start:
        return block.first
    return block.first + _above(doc.lines[block.first:block.start], block.patterns)
