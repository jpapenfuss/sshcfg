"""What doesn't work in a config that ssh takes all the same, and how to fix it."""
from __future__ import annotations

import difflib
import os
import re
import stat
import sys
from functools import lru_cache
from typing import Callable, Hashable, Iterator, NamedTuple

from .check import check_value
from .commands import local_user, read_command
from .effective import _next_stop
from .groups import ANYWHERE, match_words
from .hosts import (
    CURLY, RIVAL, _HOP, Forward, Reach, _decode, _indent, _insert, _label, _put_value, _rules, _setting, _spot, adds_up,
    alias_error, applies, beats, command_hop, count_hosts, delete_block, drop_line, few, get_values, hops, host_matches,
    leaves_out, name_character, odd_character, read_forward, same_spot, set_patterns, set_values, settles, unquoted,
)
from .includes import Source, _BadInclude, fills_includes, included_files, ssh_home
from .keys import STANDARD_KEYS, _bad_env, key_damage, key_head
from .model import FIELD, _BRACKETS, _WS, Block, Document, Line, is_concrete, parse_line, quote_arg, split_args
from .notes import block_groups
from .screen import _shell, tilde
from .sharing import Ledger, _own_first, _shared_line, compare_gets, every_name, full_names, share_key
from .ssh import NotChecked, _ssh_g
from .text import *

# --- problems ---
#
# What ssh takes without a word but probably isn't meant. Broken means it doesn't do what it says, the rest is only
# worth a look. A list full of false alarms gets ignored, so anything a Match block or an included file could still
# make right stays out.

SOCKET = "~/.ssh/cm-%C"


class Place(NamedTuple):
    """A line to go to for a problem."""
    index: int  # type: ignore[assignment]  # of the block. Hides tuple.index(), which nobody needs here
    key: str  # setting to open the form at, host for the alias
    line: int  # counts from 1
    alias: str | None  # first plain name on the block, None if it only has wildcards
    text: str  # what's there, for when there are several to pick from


class Fix(NamedTuple):
    """What f does about a problem."""
    todo: str  # finishes "f ..."
    done: str  # what the message says after
    change: Callable[[Document], None]
    close: str = ""  # a key file to take everybody else's access away from, instead of changing the config


class Finding(NamedTuple):
    """One entry in the problem list."""
    broken: bool  # False is only worth a look
    where: str  # hosts it's about, or Defaults
    what: str
    why: str  # and what to do about it
    places: list[Place]  # Enter goes there, and asks which if there are several
    fix: Fix | None = None  # None if only the user can decide
    doc: Document | None = None  # the file its places are in
    circle: tuple[str, ...] = ()  # the hosts whose jumps go round and never arrive


def _some(names: list[str], most: int = 3) -> str:
    """Names without repeats, cut to most entries. The "and 5 more" counts as one."""
    names = list(dict.fromkeys(names))
    if len(names) > most:
        return NAMES_AND_NAMES2_MORE.format(names=', '.join(names[:most - 1]), names2=len(names) - most + 1)
    return ", ".join(names)


class Others:
    """What Survey wants to know about every other file, worked out once for all of them."""

    def __init__(self, docs: list[Document]) -> None:
        """docs are all the files, the config first."""
        self.blocks = [(id(d), b) for d in docs for b in d.blocks()]
        self.home = {id(b): d for d, b in self.blocks}
        self.reach = Reach([b for _, b in self.blocks if b.kind != "match"])
        self.keys: dict[str, set[int]] = {}
        for d, b in self.blocks:
            for ln in b.options:
                self.keys.setdefault(ln.key, set()).add(d)
        self.matches = [(d, b) for d, b in self.blocks if b.kind == "match"]
        self.match_keys = {ln.key for _, b in self.matches for ln in b.options}
        self.lets_by = {d for d, b in self.blocks for ln in b.options if ln.key == "proxyjump" and not settles(ln, "proxycommand")}
        self.forwards_agent = any(ln.key == "forwardagent" and ln.value.strip('"').lower() in ("yes", "true")
                                  for _, b in self.blocks for ln in b.options)
        self.final = any("final" in match_words(b.header) for _, b in self.matches if b.header)
        self.domains = [d for doc in docs for ln in doc.lines if ln.key == "canonicaldomains" for d in split_args(ln.value)]
        self.full = full_names(docs[0], [Source("", d, True) for d in docs[1:]]) if docs else False


class But:
    """A Reach without the blocks of one file."""

    def __init__(self, others: Others, doc: Document) -> None:
        self.others, self.doc = others, id(doc)

    def blocks(self, name: str) -> list[Block]:
        """As in Reach."""
        return [b for b in self.others.reach.blocks(name) if self.others.home[id(b)] != self.doc]


class Survey:
    """Who gets which line. One pass over the file, so a thousand hosts stay quick.

    Only good until the next edit. Match blocks and included files aren't worked out, see elsewhere().
    """

    def __init__(self, doc: Document, sources: list[Source], others: Others | None = None) -> None:
        """Work out once what every line does for every name, so each check only has to look it up."""
        self.doc, self.blocks = doc, doc.blocks()
        self.lines = {id(ln): n for n, ln in enumerate(doc.lines, 1)}  # by id(), like the rest here
        self.home = {id(ln): b for b in self.blocks for ln in ([b.header] if b.header else []) + b.options}
        self.reach = Reach([b for b in self.blocks if b.kind != "match"])
        others = others or Others([doc] + [s.doc for s in sources])
        self.sources, self.included = sources, But(others, doc)
        self.let_by = bool(others.lets_by - {id(doc)})  # whether another file has a ProxyJump none that can, see unsure()
        self.matched = [b for b in self.blocks if b.kind == "match"] + [b for d, b in others.matches if d != id(doc)]
        self.forwards_agent = others.forwards_agent
        self.domains = others.domains if others.full else []
        self.twice = others.full or others.final
        self.anywhere = others.match_keys | {
            k for k, where in others.keys.items() if len(where) > 1 or id(doc) not in where}  # in a Match or an included file
        self.setting: dict[str, tuple[Reach, bool]] = {}  # see elsewhere()
        self.names = list(dict.fromkeys(p for b in self.blocks for p in b.patterns if is_concrete(p)))
        self.uses: dict[int, list[str]] = {}  # line to the names and wildcards it works for
        self.gets: dict[str, dict[str, Line]] = {}  # name to the line that wins for each key
        self.lost: dict[int, tuple[Line, Line]] = {}  # line to the one that beat it
        for name in self.names:
            self.walk(name, self.reach.blocks(name))
        wild = [(p, b) for b in self.blocks for p in b.patterns if not is_concrete(p) and not p.startswith("!")]
        for p in dict.fromkeys(["*"] + [p for p, _ in wild]):
            self.walk(p, self.reach.covering(p))
        for p, b in wild:
            if any(q.startswith("!") for q in b.patterns):  # not sure to cover anything but its own names
                sure = [o for o in self.reach.covering(p) if o is not b] + [b]
                self.walk(f"{p} on {b.index}", sorted(sure, key=lambda o: o.index))

    def walk(self, name: str, blocks: list[Block]) -> None:
        """Note which lines win and lose for one name. blocks are the ones that apply to it, in file order."""
        got = self.gets[name] = {}
        for line in (ln for b in blocks for ln in b.options if ln.key != "include"):
            # ProxyCommand and ProxyJump fight over one place
            slot = "proxyjump" if line.key in RIVAL else line.key
            if slot in got and got[slot] is not line and (not beats(got[slot], got[slot]) or
                                                          got[slot].key != line.key and not beats(got[slot], line)):
                got[slot] = line  # what was there doesn't count, or not for this
            first = got.setdefault(slot, line)
            if first is line or adds_up(line.key) or not beats(first, line):
                self.uses.setdefault(id(line), []).append(name)
            elif id(line) not in self.lost or self.same(*self.lost[id(line)]):
                self.lost[id(line)] = line, first

    @staticmethod
    def same(line: Line, other: Line) -> bool:
        """Whether two lines say the same thing, however it's spelled."""
        def value(ln: Line) -> str | list[str]:  # yes and true are the same
            return _decode(ln, "single") if ln.key in FIELD and FIELD[ln.key].type == "bool" else split_args(ln.value)
        return line.key == other.key and (line.value == other.value or value(line) == value(other))

    def ignored(self) -> list[tuple[Line, Line]]:
        """Lines that do nothing for anyone, and what beats them. Not ones that say the same."""
        return [(line, first) for key, (line, first) in self.lost.items()
                if key not in self.uses and not self.same(line, first) and not self.unsure(line, first)]

    def unsure(self, line: Line, first: Line) -> bool:
        """Whether some name may still get to use line, one that two wildcards have in common. A ProxyJump none higher up
        can rule out first there, and lets a ProxyCommand by. One in another file may come before all of this.

        Same for the path of an agent behind a ForwardAgent no: a yes that comes before both makes the path count.
        """
        if line.key == "forwardagent" and self.forwards_agent and first.value.strip('"').lower() in ("no", "false") \
                and line.value.strip('"').lower() not in ("yes", "true", "no", "false"):
            return True
        return line.key == "proxycommand" and first.key == "proxyjump" and (self.let_by or any(
            ln.key == "proxyjump" and not settles(ln, "proxycommand")
            for b in self.blocks if b.index < self.home[id(first)].index for ln in b.options))

    def active(self, *keys: str) -> list[Line]:
        """Lines for these options that work for somebody. Leaves out Match blocks."""
        return [ln for b in self.blocks if b.kind != "match" for ln in b.options if ln.key in keys and id(ln) in self.uses]

    def names_using(self, line: Line) -> list[str]:
        """The names and wildcards a line works for. None at all if something above always beats it."""
        return self.uses.get(id(line), [])

    def value(self, name: str, key: str) -> str:
        """What a name ends up with. "" if nothing sets it, KeyError for a name that isn't in gets."""
        line = self.gets[name].get("proxyjump" if key in RIVAL else key)
        return _decode(line, _rules(key)[0]) if line and line.key == key else ""

    def elsewhere(self, key: str, names: list[str]) -> bool:
        """Whether a Match block or an included file may set it for one of them. Or a Host with the full name, if ssh
        goes over the config twice."""
        if self.twice:
            if key not in self.setting:
                blocks = [b for b in self.blocks if b.kind == "host" and b.patterns != ["*"] and any(ln.key == key for ln in b.options)]
                self.setting[key] = Reach(blocks), not all(is_concrete(p) for b in blocks for p in b.patterns)
            reach, loose = self.setting[key]
            for n in names:
                if not is_concrete(n):
                    if loose:
                        return True
                    continue
                address = ((self.value(n, "hostname") if n in self.gets else "") or n).replace("%h", n).lower()
                if any(not host_matches(b.patterns, n) for a in [address, *(f"{address}.{d}" for d in self.domains)]
                       for b in reach.blocks(a)):
                    return True
        if key in self.anywhere:
            wild = not all(map(is_concrete, names))  # could be any host in there
            return wild or any(ln.key == key for b in self.matched for ln in b.options) or any(
                ln.key == key for n in names for b in self.included.blocks(n) for ln in b.options)
        return False

    def free_to_sink(self, block: Block) -> bool:
        """Whether no Match comes after a block. One could go by what it sets, or set the same and win from then on."""
        ours = {id(b) for b in self.blocks if b.index < block.index}
        return not any(b.options and id(b) not in ours for b in self.matched)

    def broad(self, line: Line) -> bool:
        """Whether a line is for every host."""
        return applies(self.home[id(line)], None)

    def place(self, line: Line, key: str = "") -> Place:
        """Where a line is. key opens the form at another setting, one that's missing say."""
        block = self.home[id(line)]
        alias = next((p for p in block.patterns if is_concrete(p)), None)
        return Place(block.index, key or line.key, self.lines[id(line)], alias, f"{_label(line)} {line.value}")

    def spots(self, lines: list[Line]) -> str:
        """The blocks these lines are in, for where."""
        return _some([_spot(self.home[id(ln)]) for ln in lines])


def _swap(line: Line, value: str) -> Callable[[Document], None]:
    """A fix that gives a line a new value. value goes in as is, so quote it first."""
    def change(doc: Document) -> None:
        doc.lines[doc.lineno(line) - 1] = line.with_value(value)
    return change


def _drop(line: Line) -> Callable[[Document], None]:
    """A fix that removes a line."""
    def change(doc: Document) -> None:
        drop_line(doc, line)
    return change


def _set(index: int, key: str, value: str) -> Callable[[Document], None]:
    """A fix that sets an option in the block with that index."""
    def change(doc: Document) -> None:
        set_values(doc, doc.blocks()[index], key, [value])
    return change


def _all(changes: list[Callable[[Document], None]]) -> Callable[[Document], None]:
    """Several fixes as one."""
    def change(doc: Document) -> None:
        for c in changes:
            c(doc)
    return change


def _early_defaults(doc: Document, index: int) -> list[Block]:
    """That Host * block and the ones after it that still have a host below them."""
    blocks = doc.blocks()
    last = max((b.index for b in blocks if b.patterns != ["*"]), default=-1)
    return [b for b in blocks[index:last] if b.patterns == ["*"]]


def merge_blocks(doc: Document, indexes: list[int]) -> None:
    """Move the options of the later blocks into the first, without the ones ssh ignores there, and delete them."""
    blocks = doc.blocks()
    first, rest = blocks[indexes[0]], [blocks[i] for i in indexes[1:]]
    have = {share_key(ln) for ln in first.options}
    lines = []
    for b in rest:
        mine = [ln for ln in b.options if adds_up(ln.key) or share_key(ln) not in have]
        lines += mine
        have |= {share_key(ln) for ln in mine}
    ended = bool(doc.lines) and doc.lines[-1].kind == "blank"
    for b in reversed(rest):
        delete_block(doc, doc.blocks()[b.index])
    while not ended and doc.lines and doc.lines[-1].kind == "blank":  # the last block went, not its separator
        del doc.lines[-1]
    first, indent = doc.blocks()[first.index], _indent(first if first.options else rest[0])
    for n, ln in enumerate(lines):
        _insert(doc, first.end + n, indent + ln.raw.strip(_WS + "\n"))


def move_defaults(doc: Document, index: int) -> None:
    """Put a Host * block where defaults belong, after every host. The Host * ones below come along, their order counts."""
    early, blocks = _early_defaults(doc, index), doc.blocks()
    last = max(b.index for b in blocks if b.patterns != ["*"])
    tail = blocks[last + 1].header if last + 1 < len(blocks) else None  # what's at the end already stays last
    for block in early:
        _move_default(doc, next(b for b in doc.blocks() if b.header is block.header), tail)


def _move_default(doc: Document, block: Block, tail: Line | None) -> None:
    """Move one Host * block in front of the block that starts with tail, to the end of the file for None."""
    groups, index = block_groups(doc), block.index
    # a heading that's also about hosts stays with them, one for just the defaults goes along
    alone = list(groups.values()).count(groups.get(index, "")) == 1
    if alone:
        body = doc.lines[block.first:block.end]
        blank = [ln.kind for ln in doc.lines[block.end:block.end + 1]] == ["blank"]
        del doc.lines[block.first:block.end + blank]
    else:
        body = doc.lines[_own_first(doc, block):block.end]
        delete_block(doc, block)
    while not block.first and doc.lines and doc.lines[0].kind == "blank":  # nothing above to keep apart from
        del doc.lines[0]
    at = next((b.first for b in doc.blocks() if tail and b.header is tail), len(doc.lines))
    if at == len(doc.lines):
        while at and doc.lines[at - 1].kind == "blank":
            at -= 1
        del doc.lines[at:]
    else:
        body = body + [parse_line(doc.eol)]
    if at and not doc.lines[at - 1].eol.endswith("\n"):
        doc.lines[at - 1] = parse_line(doc.lines[at - 1].raw.rstrip("\r\n") + doc.eol)
    if at and doc.lines[at - 1].kind != "blank":  # or a comment up there would pass for theirs
        body = [parse_line(doc.eol)] + body
    if not body[-1].eol.endswith("\n"):
        body[-1] = parse_line(body[-1].raw.rstrip("\r\n") + doc.eol)
    doc.lines[at:at] = body


def _find_ignored(s: Survey, outdated: set[str]) -> Iterator[Finding]:
    """Lines ssh never uses, because an earlier one has the option already.

    Two in one block are reported one by one, the rest per line that beats them. outdated has its own finding.
    """
    groups: dict[int, tuple[Line, list[Line]]] = {}
    for line, first in s.ignored():
        block, n = s.home[id(line)], s.lines[id(first)]
        if line.key in outdated:
            continue
        if block is not s.home[id(first)]:
            groups.setdefault(id(first), (first, []))[1].append(line)
            continue
        if line.key != first.key and line.value.lower() == "none":
            continue  # a way to say no jump on top of the command, and there is none
        fix, why = None, LINE_IN_SAME_BLOCK_ALREADY.format(n=n, first=_setting(first))
        if line.key == first.key and _rules(line.key)[1] == "one_line":
            why += SEVERAL_VALUES_HAVE_TO_GO
            same = [ln for ln in block.options if ln.key == line.key]

            def join(doc: Document, same: list[Line] = same) -> None:
                """Put all the values on the first line and drop the others."""
                whole = _shared_line(same, " ".join(ln.value for ln in same))
                doc.lines[doc.lineno(same[0]) - 1] = parse_line(same[0].indent + whole + same[0].eol)
                for ln in same[1:]:
                    drop_line(doc, ln)
            alone = next((v for ln in same for v in split_args(ln.value) if v.lower() in ("any", "none")), None)
            if alone:
                why += BUT_ONLY_WORKS_BY_ITSELF.format(alone=alone)
            else:
                fix = Fix(PUTS_THEM_ON_ONE_LINE, NOW_ON_ONE_LINE, join)
        elif line.key == first.key:
            why += IF_THIS_IS_RIGHT_VALUE
            fix = Fix(REMOVES_IGNORED_LINE, REMOVED_IGNORED_LINE, _drop(line))
        else:
            why += JUMP_THROUGH_AND_PROXY_COMMAND
        yield Finding(True, _spot(block), IS_IGNORED.format(line=_setting(line)), why, [s.place(line)], fix)

    for first, lines in groups.values():
        block, n = s.home[id(first)], s.lines[id(first)]
        fix = None
        if block.patterns == ["*"] and any(not s.broad(ln) for ln in lines) and s.free_to_sink(block) \
                and not any(ln.key in ("ignoreunknown", "include") for b in _early_defaults(s.doc, block.index)
                            for ln in b.options):
            def move(doc: Document, i: int = block.index) -> None:
                move_defaults(doc, i)
            fix = Fix(MOVES_DEFAULTS_TO_END,
                      MOVED_DEFAULTS_TO_END, move)
        where = TOP_OF_FILE_2 if block.kind == "preamble" else _spot(block)
        todo = "" if fix else REMOVE_ONE_YOU_DONT_WANT
        if len(lines) == 1:
            yield Finding(True, s.spots(lines), IS_IGNORED.format(line=_setting(lines[0])),
                          ALREADY_SETS_ON_LINE.format(where=where, first=_setting(first), n=n, todo=todo), [s.place(lines[0])], fix)
        else:
            yield Finding(True, _spot(block), FIRST_OVERRIDES_HOSTS.format(first=_setting(first), hosts=count_hosts(len({_spot(s.home[id(ln)]) for ln in lines}))),
                          SSH_USES_FIRST_VALUE.format(spots=s.spots(lines), todo=todo), [s.place(ln) for ln in [first] + lines], fix)


def _find_names(s: Survey) -> Iterator[Finding]:
    """Host lines that can't match what they're meant to, and aliases with more than one block."""
    twins: dict[str, list[Block]] = {}
    clash = {frozenset((s.home[id(a)].index, s.home[id(b)].index)) for a, b in s.ignored()}
    for b in s.blocks:
        if b.kind != "host" or not b.patterns:
            continue
        assert b.header  # every host has one
        place, name = [s.place(b.header, "host")._replace(text=b.header.raw.strip())], " ".join(b.patterns)
        if all(p.startswith("!") for p in b.patterns):
            but = ["*"] + ["!" + n.lstrip("!") for p in b.patterns for n in p.split(",") if n.lstrip("!")]
            tried = Document(list(s.doc.lines))
            everyone = _swap(b.header, " ".join(map(quote_arg, but)))
            everyone(tried)
            now = Survey(tried, [])  # it can beat what hosts further down set themselves
            hurt = {id(ln) for ln, _ in now.ignored()} - {id(ln) for ln, _ in s.ignored()} or \
                s.anywhere & {ln.key for ln in b.options}  # those aren't worked out
            why = NAMES_WITH_ONLY_TAKE_HOSTS
            yield Finding(True, name, APPLIES_TO_NO_HOST, why + (
                ADD_TO_IT_FOR_EVERY if hurt else ""),
                          place, None if hurt else Fix(ADDS_FOR_EVERY_HOST, ADDED_2, everyone))
        elif any("," in p for p in b.patterns):
            names = [n for p in b.patterns for n in p.split(",") if n]

            def respace(doc: Document, i: int = b.index, names: list[str] = names) -> None:
                set_patterns(doc, doc.blocks()[i], names)
            clash_with = next((n for n in names if n in s.names and n not in b.patterns), "")
            yield Finding(True, name, HAS_COMMA_IN_ITS_ALIAS,
                          SEVERAL_ALIASES_ARE_SEPARATED + THERES_ANOTHER_ALREADY_SO_TAKE.format(clash_with=clash_with) * bool(clash_with), place,
                          None if clash_with else Fix(REPLACES_COMMAS_WITH_SPACES, REPLACED_COMMAS, respace))
        elif any("@" in p for p in b.patterns):
            yield Finding(True, name, HAS_USER_IN_ITS_ALIAS,
                          SSH_TAKES_PART_BEFORE, place)
        elif any(set(CURLY) & set(p) or is_concrete(p) and odd_character(p) for p in b.patterns):
            bad = next(p for p in b.patterns if set(CURLY) & set(p) or is_concrete(p) and odd_character(p))
            plain = [p.strip(CURLY) for p in b.patterns]
            fine = not any(p in s.names or is_concrete(p) and alias_error(p) for p in plain if p not in b.patterns)

            def unquote(doc: Document, i: int = b.index, names: list[str] = plain) -> None:
                set_patterns(doc, doc.blocks()[i], names)
            yield Finding(True, name, HAS_AT_START if odd_character(bad) == "-" else
                          HAS_IN_ITS_ALIAS.format(name_character=name_character(odd_character(bad))),
                          THOSE_ARE_CURLY_QUOTES_SSH if plain != b.patterns else
                          MACS_SSH_REFUSES_TO_CONNECT if odd_character(bad).isalpha() else
                          SSH_REFUSES_TO_CONNECT_TO, place,
                          Fix(TAKES_QUOTES_OFF, TOOK_QUOTES_OFF, unquote) if plain != b.patterns and fine else None)
        elif any(leaves_out(b, p) for p in b.patterns if is_concrete(p)):
            out = [p for p in b.patterns if is_concrete(p) and leaves_out(b, p)]
            yield Finding(True, name, DOESNT_APPLY_TO.format(names=few(out)),
                          PATTERN_LEAVES_IT_OUT_WHATEVER.format(pattern=leaves_out(b, out[0]), name=out[0]), place)
        elif len(b.patterns) == 1 and is_concrete(name):
            twins.setdefault(name, []).append(b)
    tries = 0  # each one still costs two looks at what's left of the file
    includes = any(ln.key == "include" for b in s.blocks for ln in b.options)  # one can have a say
    loose: set[int] | None = None
    for name, blocks in twins.items():
        if len(blocks) > 1 and not any(frozenset((a.index, b.index)) in clash for a in blocks for b in blocks):
            where = ", ".join(str(s.lines[id(b.header)]) for b in blocks)

            def join(doc: Document, indexes: list[int] = [b.index for b in blocks]) -> None:
                """Put what the later ones add into the first, and drop them."""
                merge_blocks(doc, indexes)
            same = False
            # comments would get lost, and moving what ssh takes from any block can change it for everybody
            if not includes and tries < 25 and not any(
                    ln.kind == "comment" or "#" in ln.trail or ln.key in ANYWHERE
                    for b in blocks[1:] for ln in s.doc.lines[b.first:b.end]):
                if loose is None:
                    # a block of plain aliases without this one says nothing about it, unless ssh goes by the address
                    twice = Ledger(s.doc, []).twice
                    loose = {b.index for b in s.blocks if twice or b.kind != "host" or not all(map(is_concrete, b.patterns))}
                keep = sorted(loose | {b.index for _, b in s.reach.exact.get(name, [])})
                small = Document([ln for i in keep for ln in s.doc.lines[s.blocks[i].first:s.blocks[i].end]])
                tried, mine = Document(list(small.lines)), {id(b.header) for b in blocks}
                merge_blocks(tried, [b.index for b in small.blocks() if id(b.header) in mine])
                same = not compare_gets(Ledger(small, []), Ledger(tried, []), [name])
            tries += 1
            fix = Fix(MOVES_EVERYTHING_INTO_FIRST, PUT_INTO_ONE_BLOCK, join) if same else None
            yield Finding(False, name, IS_SET_UP.format(twice=TWICE if len(blocks) == 2 else BLOCKS_TIMES.format(blocks=len(blocks))),
                          IT_HAS_BLOCKS_ON_LINES.format(where=where)
                          + ("" if fix else MOVE_EVERYTHING_INTO),
                          [s.place(b.header, "host")._replace(text=b.header.raw.strip())
                           for b in blocks[::-1] if b.header], fix)


def _find_addresses(s: Survey) -> Iterator[Finding]:
    """Values that can't work, like a whole user@host:port as the address."""
    for line in s.active("hostname", "user", "preferredauthentications", "controlpath"):
        value, block, fix = _decode(line, "single"), s.home[id(line)], None
        error = check_value(line.key, value, new=False)
        if line.key == "user" and not value.startswith("-"):
            error = None  # odd ones are worth stopping while they type, but they can work
        login = None
        if line.key == "hostname" and set("@:") & set(value):
            try:
                login = read_command(value)
            except ValueError:
                pass
        if login:
            user, address, port = ((login.options.get(k) or [""])[0] for k in ("user", "hostname", "port"))
            error = IS_JUST_SERVERS_NAME_OR
            new = {k: v for k, v in (("user", user), ("port", port)) if v}
            if not check_value("hostname", address) and all(get_values(block, k) in ([], [v]) for k, v in new.items()):
                def split(doc: Document, i: int = block.index,
                          new: dict[str, str] = {"hostname": address, **new}) -> None:
                    """Give each part of the address its own option."""
                    for k, v in new.items():
                        set_values(doc, doc.blocks()[i], k, [v])
                fix = Fix(SPLITS_IT_UP, SPLIT_INTO + ", ".join(
                    f"{FIELD[k].label} {v}" for k, v in {"hostname": address, **new}.items()), split)
        bare = _BRACKETS.fullmatch(value) if line.key == "hostname" else None
        if bare:
            fix = Fix(TAKES_THEM_OFF, ADDRESS_IS_NOW.format(bare=bare[1]), _swap(line, bare[1]))
        if error:
            yield Finding(True, _spot(block), LINE_CANT_WORK.format(line=_setting(line)), f"{_label(line)} {error}.",
                          [s.place(line)], fix)


class KeyTrouble(NamedTuple):
    """What's wrong with an IdentityFile."""
    broken: bool  # as in Finding, like what and why
    what: str
    why: str
    better: str = ""  # a value that would work
    kind: str = ""  # missing or open, those two get treated differently


def _key_trouble(value: str) -> KeyTrouble | None:
    """What's wrong with the key file in an IdentityFile. None if it's fine or we can't tell.

    Looks at the file's permissions, and only at its ends for damage.
    """
    env = _bad_env(value)
    if env:
        return KeyTrouble(True, KEY_CANT_WORK.format(value=value), env)
    odd = re.search("%[^CdhijkLlnpru]|%$", value.replace("%%", ""))
    if odd:
        return KeyTrouble(True, KEY_HAS.format(value=value, odd=odd[0]), SSH_FILLS_SOMETHING,
                value.replace("%", "%%") if os.path.exists(os.path.expanduser(value)) else "")
    if value.lower() == "none" or "%" in value or "${" in value:
        return None
    path = os.path.expanduser(value)
    if path == value and value.startswith("~"):
        user = value[1:].partition("/")[0]
        return KeyTrouble(True, KEY_CANT_WORK.format(value=value), STANDS_FOR_HOME_FOLDER.format(user=user, user2=user))
    if not os.path.isabs(path):
        there = os.path.exists(os.path.expanduser(f"~/.ssh/{value}"))
        return KeyTrouble(True, KEY_HAS_NO_FOLDER.format(value=value),
                SSH_LOOKS_FOR,
                f"~/.ssh/{value}" if there else "")
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        if os.path.exists(path) or os.path.exists(path + ".pub"):
            return None  # with the public half ssh can ask the agent for the other
        return KeyTrouble(True, KEY_DOESNT_EXIST.format(value=value), SSH_SKIPS_IT_PRESS_ENTER, kind="missing")
    if stat.S_ISDIR(st.st_mode):
        return KeyTrouble(True, KEY_IS_FOLDER.format(value=value), SSH_NEEDS_KEY_FILE_ITSELF_PRESS)
    if path.endswith(".pub"):
        if not os.path.exists(path[:-4]):
            return None
        return KeyTrouble(False, KEY_IS_PUBLIC_HALF.format(value=value),
                THIS_ONLY_WORKS_WHILE, value[:-4])
    if st.st_uid == os.getuid() and st.st_mode & 0o077:
        return KeyTrouble(True, KEY_IS_OPEN_TO_OTHERS.format(value=value),
                OTHER_USERS_ON_THIS_MACHINE_HAVE.format(value=_shell(value)), kind="open")
    if not os.access(path, os.R_OK):
        why = FILES_PERMISSIONS_DONT_LET.format(value=_shell(value)) if st.st_uid == os.getuid() else \
            FILE_BELONGS_TO_SOMEONE_ELSE
        return KeyTrouble(True, KEY_CANT_BE_READ.format(value=value), why)
    damage = key_damage(path, key_head(path))
    return KeyTrouble(True, KEY_IS_DAMAGED.format(value=value), damage) if damage else None


def _find_keys(s: Survey) -> Iterator[Finding]:
    """Key files ssh will skip, and hosts told to use only chosen keys without choosing one."""
    keys: dict[str, list[Line]] = {}
    for line in s.active("identityfile"):
        keys.setdefault(_decode(line, "single"), []).append(line)
    for value, lines in keys.items():
        trouble = _key_trouble(value)
        if not trouble:
            continue
        broken, what, why, better, kind = trouble
        if kind == "missing" and all(map(s.broad, lines)):
            broken = False  # people list a few and take the file to all their machines
        yield Finding(broken, s.spots(lines), what, why, [s.place(ln) for ln in lines], Fix(
            CHANGES_IT.format(better=better), CHANGED_TO.format(better=better), _all([_swap(ln, quote_arg(better)) for ln in lines]))
            if better else Fix(LETS_ONLY_YOU_READ, "", _all([]), os.path.expanduser(value))
            if kind == "open" else None)

    folder = os.path.expanduser("~/.ssh/")
    if any(os.path.exists(folder + k + end) for k in STANDARD_KEYS for end in ("", ".pub")):
        return
    for line in s.active("identitiesonly"):
        names = s.names_using(line)
        others = ("identityfile", "certificatefile", "pkcs11provider", "securitykeyprovider")
        if s.broad(line) or _decode(line, "single") != "yes" or any(k in s.gets[n] for k in others for n in names) \
                or any(s.value(n, "pubkeyauthentication") == "no" for n in names) \
                or any(s.value(n, "preferredauthentications") and "publickey" not in s.value(n, "preferredauthentications").lower().split(",") for n in names) \
                or any(s.elsewhere(k, names) for k in others):
            continue
        yield Finding(False, s.spots([line]), ONLY_OFFERS_CHOSEN_KEYS,
                      IS_ON_NO_KEY.format(label=_label(line)), [s.place(line, "identityfile")])


# what a % can stand for where ssh -G doesn't look. ssh only dies of a wrong one when it connects
_TOKENS = {"proxyjump": "hknpr", "certificatefile": "CdhijkLlnpru", "proxycommand": "hknpr", "localcommand": "CdhijkLlnprTu", "knownhostscommand": "CdfHhIijKkLlnprtu"}


def _find_tokens(s: Survey) -> Iterator[Finding]:
    """A % that ssh can't fill in, and variables it can't find for a certificate."""
    for line in s.active("certificatefile"):
        env = _bad_env(_decode(line, "single"))
        if env:
            yield Finding(True, s.spots([line]), LINE_CANT_WORK.format(line=_setting(line)), env, [s.place(line)])
    for line in s.active(*_TOKENS):
        wrong = [t for t in re.findall("%(.?)", line.value.replace("%%", "")) if not t or t not in _TOKENS[line.key]]
        if line.value.lower() == "none" or not wrong:
            continue
        yield Finding(True, s.spots([line]), HAS_THAT_SSH_DOESNT_KNOW.format(label=_label(line), wrong=wrong[0]),
                      SSH_FILLS_IN_EVERY_ITSELF.format(tokens=', '.join('%' + t for t in _TOKENS[line.key])), [s.place(line)],
                      Fix(WRITES_THERE, SSH_LEAVES_THAT_ALONE_NOW, _double_percent(line)))


def _double_percent(line: Line) -> Callable[[Document], None]:
    """Write %% for every token ssh doesn't know, the others stay."""
    known = _TOKENS[line.key]
    return lambda doc: _put_value(doc, line, re.sub("%(.?)", lambda m: m[0] if m[1] and m[1] in known + "%" else "%" + m[0], line.value))


def _bare_none(line: Line) -> Callable[[Document], None]:
    """Write a ProxyJump none the way ssh gets it."""
    return lambda doc: _put_value(doc, line, "none")


def _find_jumps(s: Survey) -> Iterator[Finding]:
    """Jump hosts nobody has heard of, and jumps that end up where they started."""
    nowhere = [ln for ln in s.active("proxyjump") if _decode(ln, "single").lower() == "none"]
    lines = [ln for ln in s.active("proxyjump") if ln not in nowhere]
    for line in nowhere:
        if line.trail.strip() or line.value.lower() != "none":
            yield Finding(True, s.spots([line]), JUMPS_THROUGH_HOST_CALLED_NONE, SSH_ONLY_TAKES_NONE, [s.place(line)],
                          Fix(PUTS_NONE_ON_LINE, CONNECTS_DIRECTLY_NOW, _bare_none(line)))
    missing: dict[str, list[Line]] = {}
    known: dict[str, bool] = {}
    for line in lines:
        if "," in line.value and any(part.count(q) % 2 for part in line.value.split(",") for q in "\"'"):
            yield Finding(True, s.spots([line]), HAS_QUOTES_AROUND_SEVERAL_JUMP, SSH_TAKES_LIST_APART, [s.place(line)],
                          Fix(TAKES_QUOTES_OFF, TOOK_QUOTES_OFF, _swap(line, unquoted(line.value))))
        for hop in hops(line.value):
            if hop not in known:
                known[hop] = bool(set(".:%") & set(hop)) or hop.lower() == "localhost" or any(
                    b.kind == "host" and b.patterns != ["*"] for r in (s.reach, s.included) for b in r.blocks(hop)
                ) or any(hop in b.header.value for b in s.matched if b.header)
            if not known[hop]:
                missing.setdefault(hop, []).append(line)
    for n, (hop, users) in enumerate(missing.items()):
        near = difflib.get_close_matches(hop, s.names, 1) if n < 20 else []  # slow, and nobody mistypes that many
        yield Finding(False, s.spots(users), JUMPS_THROUGH_WHICH_ISNT.format(hop=hop),
                      SSH_WILL_LOOK_UP.format(hop=hop)
                      + (DID_YOU_MEAN.format(near=near[0]) if near else ""), [s.place(ln) for ln in users])

    def itself(name: str, hop: str) -> bool:
        """Whether ssh takes the last jump host for the server itself. It goes by address, port and user then."""
        m = _HOP.fullmatch(unquoted(hop))
        user = (m[2] or "")[:-1] if m else ""
        address, port, own = (s.value(name, k) if name in s.gets else "" for k in ("hostname", "port", "user"))
        return m is not None and m[3].strip("[]") == (address or name).replace("%h", name).lower() and \
            user in ("", own or local_user()) and (m[4].strip(":/") or "22") == (port or "22")

    def next_hops(line: Line) -> list[str]:
        """The hosts a ProxyJump or an ssh in a ProxyCommand goes through."""
        return hops(_next_stop({line.key: [line.value]})[0] or "none")

    def leads_to(name: str) -> tuple[Line, str] | None:
        """The line that sends name on, and where. None if it connects directly or we can't be sure.

        A hop further down gets the ones before it, not its own.
        """
        got = s.gets.get(name) or {}
        if not got:
            got = next(({"proxyjump": ln} for b in s.reach.blocks(name) for ln in b.options if ln.key in RIVAL), {})
        line = got.get("proxyjump")
        to = next_hops(line) if line else []
        if line and to and line.key == "proxyjump" and itself(name, line.value.rpartition(",")[2]):
            to = [name]
        if not line or not to or "%" in to[0] \
                or s.elsewhere("proxyjump", [name]) or s.elsewhere("proxycommand", [name]):
            return None
        return line, to[0]

    done: set[str] = set()
    for start in s.names + [h for ln in s.active(*RIVAL) for h in next_hops(ln)[:1]]:
        path, name = {}, start
        while name not in path and name not in done:
            step = leads_to(name)
            if not step:
                break
            path[name] = step
            name = step[1]
        done.update(path, [start])
        if name not in path:
            continue
        ring = list(path)[list(path).index(name):]
        via = list(dict.fromkeys(path[n][0] for n in ring))
        if len(ring) > 1:
            yield Finding(True, _some(ring), JUMP_IN_CIRCLE.format(ring=' > '.join(ring + ring[:1])),
                          EACH_ONE
                          + (AND_UNSET_ITS_PROXY_COMMAND if any(ln.key == "proxycommand" for ln in via) else "."),
                          [s.place(ln) for ln in via], circle=tuple(ring))
            continue
        block = s.home[id(via[0])]
        own = next((b for b in s.reach.blocks(name) if b.patterns == [name]), None)
        fix = None
        if own and own.index < block.index:
            fix = Fix(MAKES_CONNECT_DIRECTLY.format(name=name), NAME_CONNECTS_DIRECTLY_NOW.format(name=name),
                      _set(own.index, "proxyjump", "none"))
        command = via[0].key == "proxycommand"
        why = SSH_GIVES_UP if not command and itself(name, via[0].value.rpartition(",")[2]) else \
            SSH_STARTS_ANOTHER_SSH
        if name in block.patterns:
            why += UNSET_HERE_OR_PICK.format(which=PROXY_COMMAND if command else JUMP_THROUGH)
        elif own and not fix:
            why += ON_LINE_SETS.format(block=_spot(block), lines=s.lines[id(via[0])], name=name, name2=name)
        else:
            why += ON_LINE_SETS_IT.format(block=_spot(block), lines=s.lines[id(via[0])], name=name) + (
                "" if fix else ADD_HOST_CALLED_ABOVE.format(name=name))
        yield Finding(True, name, JUMPS_THROUGH_ITSELF, why, [s.place(via[0])], fix, circle=(name,))


def _find_forwards(s: Survey) -> Iterator[Finding]:
    """Two forwards on the same host that want the same port, here or on the server."""
    told: set[tuple[int, int]] = set()
    for name, keys in ((n, k) for n in s.names for k in (("localforward", "dynamicforward"), ("remoteforward",))):
        seen: list[tuple[Forward, Line]] = []
        if s.value(name, "clearallforwardings") == "yes":
            continue  # ssh opens none of them
        for line in (ln for b in s.reach.blocks(name) for ln in b.options if ln.key in keys):
            f = read_forward(line.key, line.value)
            if not f:
                continue
            other = next((ln for g, ln in seen if same_spot(f, g) and f != g), None)  # ssh drops the same one twice
            seen.append((f, line))
            if other and (id(other), id(line)) not in told:
                told.add((id(other), id(line)))
                yield Finding(False, s.spots([line]), WANTS_PORT_THATS_TAKEN.format(line=_setting(line)),
                              ON_LINE_IS_FOR_SAME.format(other=_setting(other), lines=s.lines[id(other)]), [s.place(line)])


def _find_includes(s: Survey) -> Iterator[Finding]:
    """Include lines that bring in nothing, or hosts that the Host line above them keeps out."""
    ssh_dir = os.path.join(ssh_home(), ".ssh")
    for line in (ln for b in s.blocks for ln in b.options if ln.key == "include"):
        for arg in split_args(line.value):
            try:
                names = included_files(arg, ssh_dir)
            except _BadInclude:
                continue
            around = s.home[id(line)]
            if around.kind == "host" and around.patterns != ["*"]:
                top = {id(f.doc) for f in s.sources if f.listed}  # those count for everybody by another way
                docs = [f.doc for f in s.sources if f.line is line and f.path in (names or []) and id(f.doc) not in top]
                blocks = [b for d in docs for b in d.blocks() if b.options]
                lost = list(dict.fromkeys(p for b in blocks if b.kind == "host" for p in b.patterns
                                          if is_concrete(p) and not host_matches(around.patterns, p)))
                if lost:
                    # at the top it's read first, so only if it can't get in anybody's way there
                    alone = len(split_args(line.value)) == 1 and all(b.kind == "host" and all(map(is_concrete, b.patterns)) and
                                                                     not set(b.patterns) & set(s.names) and
                                                                     not any(host_matches(around.patterns, p) for p in b.patterns) for b in blocks)

                    def lift(doc: Document, line: Line = line) -> None:
                        """Move it above everything else."""
                        at = first = doc.lineno(line) - 1
                        while doc.lines[first - 1].kind == "comment" and not doc.lines[first - 1].indent:  # that's about it
                            first -= 1
                        if doc.lines[first - 1].kind == "header":  # no, about the host
                            first = at
                        mine = [ln.raw.strip() for ln in doc.lines[first:at + 1]]
                        del doc.lines[first:at + 1]
                        # the blank line above it has nothing left to keep apart
                        if first and doc.lines[first - 1].kind == "blank" and [ln.kind for ln in doc.lines[first:first + 1]] != ["option"]:
                            del doc.lines[first - 1]
                        doc.lines.insert(0, parse_line(doc.eol))
                        for raw in reversed(mine):
                            _insert(doc, 0, raw)
                    yield Finding(True, _spot(around), INCLUDE_ONLY_COUNTS.format(arg=arg, around=_spot(around)),
                                  IT_BELONGS_TO_HOST_ABOVE.format(lost=few(lost), s='s' * (len(lost) == 1)), [s.place(line)],
                                  Fix(MOVES_IT_TO_TOP, MOVED_TO_TOP, lift) if alone else None)
            if names == []:
                old = "${" in arg and fills_includes() is False
                whole = os.path.isabs(arg) or arg.startswith(("~", "${"))
                unset = [n for n in re.findall(r"\$\{([^}]+)\}", arg) if n not in os.environ and not old]
                yield Finding(False, _spot(s.home[id(line)]), INCLUDE_FINDS_NO_FILE.format(arg=arg),
                              SSH_SKIPS + (THIS_SSH_DOESNT_FILL if old else ISNT_SET.format(unset=unset[0]) if unset else "") + ("" if whole else WITHOUT_OR_IN_FRONT.format(ssh_dir=tilde(ssh_dir))), [s.place(line)])


def _is_private(address: str) -> bool:
    """Whether it's an IP that many networks have, so what it leads to depends on where you are."""
    import ipaddress  # only this and _address() need it
    try:
        return ipaddress.ip_address(address).is_private
    except ValueError:
        return False


# what fits in the kernel's address for a socket, minus the end and what ssh puts behind it until the socket is ready
SOCKET_EXTRA = len(".0123456789abcdef")
SOCKET_ROOM = (108 if sys.platform == "linux" else 104) - 1 - SOCKET_EXTRA


def _find_sharing(s: Survey) -> Iterator[Finding]:
    """Shared connections and keepalives that don't work, or put different hosts on one socket."""
    masters: set[str] = set()  # who opens a shared connection. Anybody with the same path uses that, ControlMaster or not
    for line in s.active("controlmaster"):
        if _decode(line, "single").lower() in ("no", "false"):
            continue
        names = s.names_using(line)
        paths = {id(ln): ln for n in names for ln in [s.gets[n].get("controlpath")] if ln}
        masters.update(names)
        if not paths and not s.elsewhere("controlpath", names):
            yield Finding(True, s.spots([line]), DOES_NOTHING.format(label=_label(line)),
                          SHARING_ALSO_NEEDS_SHARED, [s.place(line, "controlpath")],
                          Fix(SETS_IT.format(socket=SOCKET), SHARED_SOCKET_PATH_IS_NOW.format(socket=SOCKET),
                              _set(s.home[id(line)].index, "controlpath", SOCKET)))
    sockets: dict[str, tuple[dict[int, Line], list[str]]] = {}
    for n, got in s.gets.items():
        if "controlpath" in got:
            by, names = sockets.setdefault(_decode(got["controlpath"], "single"), ({}, []))
            by[id(got["controlpath"])] = got["controlpath"]
            names.append(n)
    for value, (by, names) in sockets.items():
        if len(by) > 1 or not masters >= set(names):  # these only belong together if nothing else has a say
            names = [n for n in names if not s.elsewhere("controlpath", [n])]
            by = {id(ln): ln for n in names for ln in [s.gets[n]["controlpath"]]}
        if not masters & set(names):
            continue
        lines, places = list(by.values()), [s.place(ln) for ln in by.values()]
        line = lines[0]
        folder = os.path.dirname(value)
        if value.lower() == "none" or "${" in value:
            continue
        if folder[:1] in ("/", "~") and "%" not in folder and not os.path.isdir(os.path.expanduser(folder)):
            yield Finding(True, s.spots(lines), FOLDER_DOESNT_EXIST.format(folder=folder),
                          SHARED_CONNECTIONS_PUT_THEIR.format(folder=_shell(folder)), places)
        long = ""  # a host whose socket doesn't fit
        # %C has everything but a proxy command in it
        blind = any(s.value(n, "proxycommand").lower() not in ("", "none") for n in names)
        most = max((n for n in names if is_concrete(n)), key=lambda n: len(os.fsencode(n)), default="")
        who = max([local_user(), *(s.value(n, "user") for n in names)], key=len)
        better = next((p for p in ([] if blind else [SOCKET]) + [SOCKET.replace("%C", "%n-%C"), SOCKET.replace("%C", "%r@%n:%p")]
                       if len(os.fsencode(os.path.expanduser(p.replace("%C", "x" * 40).replace("%n", most).replace("%r", who).replace("%p", "65535"))))
                       <= SOCKET_ROOM), "")
        tells = "%C" if better == SOCKET else "%n"
        fix = Fix(CHANGES_IT.format(better=better), CHANGED_TO.format(better=better), _all([_swap(ln, better) for ln in lines])) if better else None
        servers: dict[str, set[tuple[str, str]]] = {}  # by socket
        users: dict[str, set[str]] = {}
        jumps: dict[str, set[str]] = {}  # where the address means something else behind each
        for n in names:
            at = (s.value(n, "hostname") or n).replace("%h", n), s.value(n, "port") or "22"
            way = unquoted(s.value(n, "proxyjump")) or s.value(n, "proxycommand")
            fill = {"h": at[0], "p": at[1], "n": n, "k": s.value(n, "hostkeyalias") or n, "r": s.value(n, "user"),
                    "j": s.value(n, "proxyjump"), "%": "%"}
            fill["C"] = str([at, fill["r"], fill["j"]])  # a proxy command isn't part of it
            socket = "".join(fill.get(t[1:], "") if t[:1] == "%" else t for t in re.split("(%.)", value))
            servers.setdefault(socket, set()).add(at)
            fill.update(C="x" * 40, r=fill["r"] or local_user())
            real = os.path.expanduser("".join(fill.get(t[1:], "") if t[:1] == "%" else t for t in re.split("(%.)", value)))
            if is_concrete(n) and n in masters and len(os.fsencode(real)) > SOCKET_ROOM:
                long = long or n
            users.setdefault(socket, set()).add((s.value(n, "user") or local_user()).replace("%u", local_user()))
            if way.lower() not in ("", "none") and _is_private(at[0]):
                # gw and me@gw:22 lead to the same place
                stops = [m for m in map(_HOP.fullmatch, way.split(",")) if m] if s.value(n, "proxyjump") else []
                hop = None if stops or re.search(r"\s-\w*[po]", way) else command_hop(way)
                jumps.setdefault(socket, set()).add(",".join(
                    f"{m[3]}:{m[4].strip(':/') or 22}" for m in stops) or (f"{way[hop[0]:hop[1]]}:22" if hop else way))
        if long and better:
            yield Finding(True, s.spots(lines), GETS_TOO_LONG.format(label=_label(line), long=long),
                          THERES_ROOM_FOR_CHARACTERS.format(socket_room=SOCKET_ROOM, socket_extra=SOCKET_EXTRA), places, fix)
            continue
        mixed = [u for u in users.values() if len(u) > 1] if not s.elsewhere("user", names) else []
        if any(len(at) > 1 for at in servers.values()) or (
                not re.search("%[Chnk]", value.replace("%%", "")) and not all(map(is_concrete, names))) or \
                mixed or any(len(j) > 1 for j in jumps.values()):
            only_users = bool(mixed) and not any(len(at) > 1 for at in servers.values()) and \
                not any(len(j) > 1 for j in jumps.values())
            yield Finding(True, s.spots(lines), DIFFERENT_SHARE_ONE_SOCKET.format(users_hosts=USERS if only_users else HOSTS),
                          IS_SAME_FOR_EACH.format(label=_label(line), value=value, tells=tells), places, fix)
    for line in s.active("serveralivecountmax"):
        names = s.names_using(line)
        if all(s.value(n, "serveraliveinterval") in ("", "0", "none") for n in names) \
                and not s.elsewhere("serveraliveinterval", names):
            yield Finding(True, s.spots([line]), DOES_NOTHING.format(label=_setting(line)),
                          IT_COUNTS_MISSED_KEEPALIVE, [s.place(line, "serveraliveinterval")])


def _find_switched_off(s: Survey) -> Iterator[Finding]:
    """A LocalCommand that's never allowed to run."""
    for line in s.active("localcommand"):
        names = s.names_using(line)
        if _decode(line, "rest").lower() != "none" and all(s.value(n, "permitlocalcommand").lower() in ("", "no", "false") for n in names) \
                and not s.elsewhere("permitlocalcommand", names):
            yield Finding(True, s.spots([line]), NEVER_RUNS.format(label=_label(line)), SSH_ONLY_RUNS, [s.place(line, "permitlocalcommand")])


def _find_risks(s: Survey) -> Iterator[Finding]:
    """Settings that work, but are less safe than they look. Localhost and throwaway hosts are let off."""
    loose = []
    for line in s.active("stricthostkeychecking"):
        names = s.names_using(line)
        if _decode(line, "single").lower() in ("no", "off", "false") and (s.broad(line) or not all(
                s.value(n, "userknownhostsfile") == "/dev/null" or
                re.fullmatch(r"localhost|::1|127\.[\d.]+", s.value(n, "hostname") or n) for n in names)):
            loose.append(line)
    if loose:
        yield Finding(False, s.spots(loose), CONNECTS_EVEN_IF_SERVERS,
                      IS_SO_YOU_WONT_NOTICE.format(label=_label(loose[0]), loose=OR_PART.join(dict.fromkeys(_decode(ln, 'single') for ln in loose))),
                      [s.place(ln) for ln in loose],
                      Fix(CHANGES_IT_TO_ACCEPT_NEW, CHANGED_TO_ACCEPT_NEW,
                          _all([_swap(ln, "accept-new") for ln in loose])))
    for line in s.active("forwardagent"):
        said = _decode(line, "single")
        if said.lower() not in ("yes", "no", "true", "false") and not re.match(r"[$/~%]", said):
            yield Finding(True, s.spots([line]), IS_NEITHER_YES_NOR.format(line=_setting(line)),
                          SSH_TAKES_ANYTHING_ELSE,
                          [s.place(line)], Fix(TURNS_IT_OFF, IS_OFF_NOW.format(label=_label(line)), _swap(line, "no")))
            continue
        if s.broad(line) and _decode(line, "single").lower() not in ("no", "false"):
            yield Finding(False, s.spots([line]), LENDS_YOUR_KEYS_TO_EVERY,
                          IS_ON.format(label=_label(line)),
                          [s.place(line)])


def _find_copies(s: Survey) -> Iterator[Finding]:
    """Hosts that differ in nothing but the name, probably copied and never finished. Not if a %n or %k makes use of it."""
    typed: dict[int, bool] = {}

    def by_name(b: Block) -> bool:
        """Whether one of its values has the name they typed in it, which makes it another for every host."""
        if id(b) not in typed:
            typed[id(b)] = any("%" in ln.value and re.search("%[kn]", ln.value.replace("%%", "")) for ln in b.options)
        return typed[id(b)]

    if any(b.options and b.header and (match_words(b.header) & {"host", "originalhost", "exec"} or by_name(b)) for b in s.matched):
        return  # it could tell them apart
    alike: dict[Hashable, list[Block]] = {}  # by their own options and the other blocks that apply
    for b in s.blocks:
        # Host #web1 has no patterns at all, ssh takes that for nobody's block
        address = get_values(b, "hostname") if b.kind == "host" and b.patterns and all(map(is_concrete, b.patterns)) else []
        if address and "%" not in address[0]:
            others = s.reach.blocks(b.patterns[0]), s.included.blocks(b.patterns[0])
            if by_name(b) or any(map(by_name, others[0] + others[1])):
                continue
            mine = tuple(sorted((ln.key, ln.value) for ln in b.options))
            rest = tuple(o.index for o in others[0] if o is not b), tuple(map(id, others[1]))
            alike.setdefault((mine, rest), []).append(b)
    for blocks in alike.values():
        if len(blocks) > 1:
            lines = [next(ln for ln in b.options if ln.key == "hostname") for b in blocks]
            yield Finding(False, s.spots(lines), HAVE_EXACTLY_SAME_SETTINGS,
                          DID_YOU_COPY, [s.place(ln) for ln in lines[::-1]])


def _direct(index: int) -> Callable[[Document], None]:
    """A fix that connects directly in a way that every ssh gets."""
    return _all([_set(index, "proxyjump", ""), _set(index, "proxycommand", "none")])


def _find_outdated(s: Survey, outdated: set[str]) -> Iterator[Finding]:
    """Options this ssh no longer supports and says so, one finding for each. And ProxyJump none, if it's
    too old for that. outdated is what outdated() said.

    Those it only calls deprecated it skips without a word, and so do we.
    """
    jumps = [ln for ln in s.active("proxyjump") if _decode(ln, "single").lower() == "none"] if NO_JUMP in outdated else []
    if jumps:
        yield Finding(True, s.spots(jumps), JUMPS_THROUGH_HOST_CALLED_NONE,
                      THIS_SSH_IS_TOO_OLD, [s.place(ln) for ln in jumps],
                      Fix(CHANGES_IT_TO_PROXYCOMMAND, SET_PROXY_COMMAND_TO_NONE,
                          _all([_direct(s.home[id(ln)].index) for ln in jumps])))
    old: dict[str, list[Line]] = {}
    for b in s.blocks:
        for ln in b.options if b.kind != "match" else []:
            if ln.key in outdated:
                old.setdefault(ln.key, []).append(ln)
    for lines in old.values():
        name = _label(lines[0])
        yield Finding(False, s.spots(lines), IS_NO_LONGER_SUPPORTED.format(name=name),
                      SSH_IGNORES_IT_AND_COMPLAINS, [s.place(ln) for ln in lines],
                      Fix(REMOVES_IT, REMOVED_NAME.format(name=name),
                          _all([_drop(ln) for ln in lines])))


def find_mistakes(doc: Document, sources: list[Source], outdated: set[str], others: Others | None = None) -> list[Finding]:
    """Everything for the problem list, broken things first, then by line. outdated is what outdated() said.

    Looks at key files and folders on disk. ssh never gets to see the config: at most it's asked, once, whether it
    fills in a ${NAME} in an Include or a % in a user.
    """
    s = Survey(doc, sources, others)
    found = [*_find_ignored(s, outdated), *_find_names(s), *_find_addresses(s), *_find_keys(s), *_find_jumps(s), *_find_tokens(s),
             *_find_forwards(s), *_find_includes(s), *_find_sharing(s), *_find_switched_off(s), *_find_risks(s), *_find_copies(s), *_find_outdated(s, outdated)]
    return sorted(found, key=lambda f: (not f.broken, f.places[0].line))


def find_beaten(root: Document, sources: list[Source], name_of: Callable[[Document], str]) -> list[Finding]:
    """Lines that do nothing because one in another file comes first. find_mistakes() sees only one file at a time.

    name_of gives a file's name for the user.
    """
    docs = {id(d): d for d in [root] + [s.doc for s in sources]}
    # what's in a Match counts as used. Without an Include in one we needn't go there, for a host in thousands of files
    ledger = Ledger(root, sources, any(ln.key == "include" for d in docs.values() for b in d.blocks() if b.kind == "match" for ln in b.options))
    if len(docs) < 2 or ledger.twice:
        return []
    at = {id(ln): (d, n) for d in docs.values() for n, ln in enumerate(d.lines, 1)}
    block_of = {id(ln): b for d in docs.values() for b in d.blocks() for ln in b.options}
    used: set[int] = set()
    lost: dict[int, tuple[Line, Line]] = {}
    for name in every_name(root, sources):
        first: dict[str, Line] = {}
        for _, ln, when in ledger.lines(name):
            if ln.kind != "option" or ln.key == "include":
                continue
            wins = first.get(share_key(ln))
            if when or wins is None or adds_up(ln.key) or Survey.same(ln, wins) or not beats(wins, ln):
                used.add(id(ln))  # or close enough
                if not when and wins is None and beats(ln, ln):
                    first[share_key(ln)] = ln
            elif at[id(ln)][0] is not at[id(wins)][0]:
                lost.setdefault(id(ln), (ln, wins))
    groups: dict[tuple[int, int], list[Line]] = {}
    for key, (ln, wins) in lost.items():
        # a wildcard may still be of use to a name nobody wrote down
        if key not in used and all(map(is_concrete, block_of[key].patterns)) and block_of[key].header:
            groups.setdefault((id(wins), id(at[key][0])), []).append(ln)
    out = []
    for (key, _), lines in groups.items():
        other, n = at[key]
        doc, block = at[id(lines[0])][0], block_of[key]
        wins = other.lines[n - 1]
        where = TOP_OF_FILE_2 if not block.header else _spot(block)
        names = _some([_spot(block_of[id(ln)]) for ln in lines])
        places = [Place(b.index, ln.key, at[id(ln)][1], next(filter(is_concrete, b.patterns), None),
                        f"{_label(ln)} {ln.value}") for ln in lines for b in [block_of[id(ln)]]]
        out.append(Finding(
            True, names, IS_IGNORED.format(line=_setting(lines[0])) if len(lines) == 1 else THEIR_IS_IGNORED.format(label=_label(lines[0])),
            IN_ALREADY_SETS_ON_LINE.format(where=where, name_of=name_of(other), wins=_setting(wins), n=n), places, None, doc))
    return out


def find_passed(root: Document, sources: list[Source], name_of: Callable[[Document], str]) -> list[Finding]:
    """A none that was meant to switch something off, but ssh passes over it and goes by a later line. name_of is as for find_beaten()."""
    docs = {id(d): d for d in [root] + [s.doc for s in sources]}
    if all(beats(ln, ln) for d in docs.values() for ln in d.lines if ln.kind == "option"):
        return []
    ledger = Ledger(root, sources, any(ln.key == "include" for d in docs.values() for b in d.blocks() if b.kind == "match" for ln in b.options))
    passed: dict[int, tuple[Line, Line]] = {}
    for name in every_name(root, sources):
        waiting: dict[str, list[Line]] = {}
        done: set[str] = set()
        for _, ln, when in ledger.lines(name):
            if ln.kind != "option" or when or ln.key in done:
                continue
            if beats(ln, ln):
                done.add(ln.key)
                for none in waiting.get(ln.key, []):
                    passed.setdefault(id(none), (none, ln))
            else:
                waiting.setdefault(ln.key, []).append(ln)
    out = []
    for none, wins in passed.values():
        (doc, block), (other, there) = ((d, b) for ln in (none, wins) for d in docs.values() for b in d.blocks() if ln in b.options)
        n = other.lineno(wins)
        where = TOP_OF_FILE_3 if not there.header else _spot(there)
        place = Place(block.index, none.key, doc.lineno(none), next(filter(is_concrete, block.patterns), None), f"{_label(none)} {none.value}")
        out.append(Finding(
            True, _spot(block), LINE_DOES_NOTHING.format(line=_setting(none)),
            TO_SSH_NONE_IS_LIKE_NOT_SET.format(wins=_setting(wins), n=n, where=where if other is doc else WHERE_IN_FILE.format(where=where, file=name_of(other))),
            [place], Fix(REMOVES_IGNORED_LINE, REMOVED_IGNORED_LINE, _drop(none)) if block is there or doc is other and block.index == there.index else
            Fix(TURNS_IT_OFF_WITH_ZERO, TURNED_IT_OFF, _swap(none, "0")), doc))
    return out


NO_JUMP = "proxyjump none"  # in outdated()'s answer, for an ssh that takes that none for a host


@lru_cache(maxsize=None)
def jumps_to_none() -> bool:
    """Whether this ssh looks for a jump host called none if a config says ProxyJump none. 7.7 and older do."""
    try:
        return NO_JUMP in _ssh_g(["-F", "/dev/null", "-o", "ProxyJump=none", "--", "sshcfg-check"]).stdout.splitlines()
    except (OSError, NotChecked):
        return False


def outdated(doc: Document) -> set[str]:
    """Options this ssh complains about but puts up with, and maybe NO_JUMP. Asks ssh, and an empty set can also mean
    it couldn't.
    """
    none = {NO_JUMP} if any(ln.key == "proxyjump" and _decode(ln, "single").lower() == "none" for ln in doc.lines) \
        and jumps_to_none() else set()
    lines = {ln.key: ln for ln in doc.lines if ln.kind == "option" and ln.key not in FIELD and ln.key != "include"
             and re.fullmatch("[a-z0-9]+", ln.key) and "\0" not in ln.value}
    # a first one wins, and these keep it from stopping at options of others or asking DNS
    args = ["IgnoreUnknown=*", "CanonicalizeHostname=no"] + [f"{ln.key}={ln.value}" for ln in lines.values()]
    if not lines:
        return none
    try:
        run = _ssh_g(["-F", "/dev/null"] + [a for arg in args for a in ("-o", arg)] + ["--", "sshcfg-check"])
    except (OSError, NotChecked):
        return none
    return none | {n.lower() for n in re.findall(r'(?:Unsupported|Deprecated) option "?(\w+)', run.stderr)}
