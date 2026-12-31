"""Files the config includes, and the rows of the host list, which come from all of them."""
from __future__ import annotations

import glob
import os
import pwd
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import replace
from functools import cached_property, lru_cache
from typing import Callable, Iterable, Mapping, NamedTuple

from .hosts import (
    RIVAL, Reach, _common_name, _decode, adds_up, applies, beats, get_values, host_matches, leaves_out, settler,
)
from .model import Block, Document, FarBlock, Line, is_concrete, quote_arg, split_args
from .notes import block_groups, get_note
from .screen import tilde
from .ssh import NotChecked, _ssh_g
from .text import *

# --- included files ---

MAX_NESTING = 16  # same as ssh
ONLY_SSH = set("%[\\")  # an Include with one of these isn't for us to follow, or not all of it


class Source(NamedTuple):
    """A file an Include pulled in. There's one for each time ssh reads it."""
    path: str
    doc: Document
    listed: bool  # False when ssh only reads it for some hosts
    line: Line | None = None  # the Include that names it
    again: bool = False  # the file with that Include got read before, so its line has a Source like this already


def pulled_in(sources: list[Source]) -> dict[int, list[Source]]:
    """What each Include line reads, in order, by the line's id()."""
    out: dict[int, list[Source]] = {}
    for s in sources:
        if not s.again:
            out.setdefault(id(s.line), []).append(s)
    return out


class _NotSet(Exception):
    """A ${NAME} for a variable that isn't set."""


class _BadInclude(Exception):
    """An Include ssh would refuse the config for. The message says why, path is the file it's about."""
    def __init__(self, text: str, path: str) -> None:
        super().__init__(text)
        self.path = path


class Unread(str):
    """Why an included file can't be used, ready to show. path is the file it's about."""
    path: str

    def __new__(cls, text: str, path: str) -> Unread:
        """A str takes its text here, so the path has to come along."""
        self = super().__new__(cls, text)
        self.path = path
        return self


def ssh_home() -> str:
    """The home folder ssh goes by, which is the account's. It ignores $HOME."""
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except KeyError:
        return os.path.expanduser("~")


def _expand_env(path: str) -> str:
    """Fill in ${NAME} like ssh does. _NotSet if one isn't set, _BadInclude if ssh would refuse the config for it."""
    def value(match: re.Match[str]) -> str:
        """What a ${NAME} stands for."""
        if not match[1]:
            raise _BadInclude(HAS_NO_NAME.format(path=path), path)
        if match[1] not in os.environ:
            raise _NotSet(match[1])
        return os.environ[match[1]]
    if re.search(r"\$\{[^}]*$", path):  # ssh gets that far even if one before it isn't set
        raise _BadInclude(AFTER_IS_MISSING.format(path=path), path)
    return re.sub(r"\$\{([^}]*)\}", value, path)


@lru_cache(maxsize=None)
def fills_includes() -> bool | None:
    """Whether this ssh fills in ${NAME} in an Include. Before 9.9 or so it looks for a file that's really called that.

    None if it can't be asked.
    """
    try:
        with tempfile.TemporaryDirectory(prefix="sshcfg-") as folder:
            for name, text in (("a", "Include ${SSHCFG_FOLDER}/b\n"), ("b", "Port 77\n")):
                with open(os.path.join(folder, name), "x") as f:
                    f.write(text)
            run = _ssh_g(["-F", os.path.join(folder, "a"), "--", "sshcfg-check"], more={"SSHCFG_FOLDER": folder})
    except (OSError, NotChecked):
        return None
    return bool(re.search("^port 77$", run.stdout, re.M)) if run.returncode == 0 else None


def included_files(arg: str, ssh_dir: str) -> list[str] | None:
    """The files one argument of an Include stands for, in ssh's order. None if only ssh knows.

    ssh_dir is what relative paths start from. _BadInclude if ssh would refuse it.
    """
    if set(arg) & set("%[\\\0"):  # tokens, globs python and ssh disagree on, or a NUL that ends the line for ssh
        return None
    fills = "${" not in arg or fills_includes()
    if fills is None:
        literal = ssh_home() + arg[1:] if arg.startswith("~/") else arg
        if glob.glob(os.path.join(ssh_dir, os.path.expanduser(literal))):
            return None  # that one or what it stands for, who knows
    try:
        path = arg if fills is False else _expand_env(arg)
    except _NotSet:
        return []  # ssh skips that one
    if path.startswith("~/"):
        path = ssh_home() + path[1:]
    return sorted(glob.glob(os.path.join(ssh_dir, os.path.expanduser(path))))


def read_document(path: str) -> Document:
    """A file as it is on disk. OSError if it can't be read."""
    with open(path, "rb") as f:
        return Document.from_bytes(f.read())


def one_spelling(real: str, cases: dict[str, str]) -> str:
    """The first way we saw a path spelled. A Mac's disk doesn't mind another case, and that's still one file.

    cases has the ones so far, by their lowercase.
    """
    first = cases.setdefault(unicodedata.normalize("NFC", real.lower()), real)
    try:
        return first if first == real or os.path.samefile(first, real) else real
    except OSError:
        return real


def load_includes(doc: Document, ssh_dir: str,
                  read: Callable[[str], Document] = read_document) -> tuple[list[Source], list[Unread], list[str]]:
    """Included files in ssh's order, errors that sink the config, and harmless notes.

    ssh_dir is what relative paths start from. read gets a real path, once for each file.
    """
    sources: list[Source] = []
    errors: list[Unread] = []
    notes: list[str] = []
    cases: dict[str, str] = {}  # see one_spelling()
    docs: dict[str, Document] = {}  # one per file, however often and by whatever name ssh reads it
    seen: set[int] = set()  # the ones walk() has been through, by id()
    inside: list[int] = []  # the ones it's in right now, outermost first

    def walk(current: Document, listed: bool, depth: int) -> None:
        """Load everything a file includes, in order. listed is whether its hosts go in the host list."""
        again = id(current) in seen
        seen.add(id(current))
        inside.append(id(current))
        for block in current.blocks():
            # an Include under some other host only counts for that host, so its hosts aren't ours to list
            here = listed and (block.kind == "preamble" or block.patterns == ["*"] or
                               block.kind == "match" and block.header is not None and [w.lower() for w in split_args(block.header.value)] == ["all"])
            for line in block.options:
                if line.key != "include":
                    continue
                for arg in split_args(line.value):
                    try:
                        names = included_files(arg, ssh_dir)
                    except _BadInclude as e:
                        errors.append(Unread(str(e), e.path))
                        continue
                    if names is None:
                        notes.append(UNRESOLVED_ONLY_SSH_KNOWS.format(arg=arg))
                    for name in names or []:
                        load(name, here, depth, line, again)
        inside.pop()

    def load(path: str, listed: bool, depth: int, line: Line, again: bool) -> None:
        """One included file and what that includes in turn. ssh skips files that don't exist, so we do too."""
        if depth > MAX_NESTING:
            raise _BadInclude(INCLUDES_NESTED_TOO_DEEP.format(path=path), path)
        if not os.path.isfile(path):
            return
        real = os.path.realpath(path)
        real = one_spelling(real, cases)
        if real not in docs:
            try:
                docs[real] = read(real)
            except OSError as e:
                errors.append(Unread(PATH_WHY.format(path=path, why=e.strerror), path))
                return
        if id(docs[real]) in inside:
            # ssh goes round until it's too deep. Whoever follows our sources would go round forever
            raise _BadInclude(INCLUDES_NESTED_TOO_DEEP.format(path=path), path)
        sources.append(Source(path, docs[real], listed, line, again))
        walk(docs[real], listed, depth + 1)

    try:
        walk(doc, True, 1)
    except _BadInclude as e:
        errors.append(Unread(str(e), e.path))
    return sources, errors, notes


def surely(block: Block) -> Block:
    """A copy of a block that applies() takes for any name, because it covers all the ones somebody asked about."""
    out = replace(block)
    out.sure = True
    return out


class Order:
    """relevant() across files: the blocks that reach a host, where ssh reads them. Good until the next edit."""

    def __init__(self, doc: Document, path: str, sources: list[Source]) -> None:
        """doc is the config itself, and path what to call it. sources are load_includes()'s."""
        self.doc, self.pulled = doc, pulled_in(sources)
        self.docs = list({id(d): d for d in [doc, *(s.doc for s in sources)]}.values())
        self.names = {id(s.doc): s.path for s in reversed(sources)}
        self.names[id(doc)] = path
        self.through = {id(s.doc): s.line for s in reversed(sources) if s.line}  # the first Include that leads to each file
        self.known: dict[int, tuple[list[Block], Reach]] = {}  # by document
        self.plain: set[int] = set()  # see reads()
        args = [arg for d in [doc] + [s.doc for s in sources] for ln in d.lines if ln.key == "include" for arg in split_args(ln.value)]
        # the ones that can match a name with a dot in front, see App.why_locked()
        self.dotted = [arg for arg in dict.fromkeys(args) if re.match(r"\.[^/]*[*?[]", arg.rpartition("/")[2])]
        # by the id() of an Include line, see behind(): files to always look in, the blocks of all, which file each is in,
        # and the files by id()
        self.behinds: dict[int, tuple[dict[int, Source], Reach, dict[int, tuple[int, Source]], dict[int, dict[int, Source]]]] = {}
        self.always: dict[int, list[Block]] = {}  # by document, the ones for every host
        self.vague: dict[int, bool] = {}  # by document, see is_vague()
        self.called: dict[str, set[str] | None] = {}  # by alias, see names_of()
        self.unsure: dict[tuple[int, int, str | None], list[Block]] = {}  # near() with what's unsure, by document and index

    def behind(self, line: Line, home: Document, alias: str | None, unsure: bool = False,
               wild: Iterable[str] = ()) -> list[Source]:
        """The files an Include reads that can have something for alias, plus home. In order. unsure is as for near(),
        and wild is what a wildcard is called, if that's what it's for.

        With a file per host, going into all of them for every host takes forever.
        """
        if id(line) not in self.behinds:
            always: dict[int, Source] = {}
            blocks: list[Block] = []
            homes: dict[int, tuple[int, Source]] = {}
            every: dict[int, dict[int, Source]] = {}
            for n, s in enumerate(self.pulled.get(id(line), [])):
                every.setdefault(id(s.doc), {})[n] = s
                for b in (b for b in s.doc.blocks() if b.options and b.kind != "match"):
                    if any(ln.key == "include" for ln in b.options):
                        always[n] = s
                    blocks.append(b)
                    homes[id(b)] = n, s
            self.behinds[id(line)] = always, Reach(blocks), homes, every
        always, reach, homes, every = self.behinds[id(line)]
        found = {**always, **dict(homes[id(b)] for b in reach.blocks(alias or "")), **every.get(id(home), {})}
        found.update(homes[id(b)] for p in wild for b in reach.covering(p))
        if unsure:
            found.update((n, s) for n, s in enumerate(self.pulled.get(id(line), [])) if self.is_vague(s.doc))
        return [found[n] for n in sorted(found)]

    def is_vague(self, doc: Document) -> bool:
        """Whether a file, or one it includes, has something in it that only ssh can work out."""
        if id(doc) not in self.vague:
            self.vague[id(doc)] = False  # for one that leads back here
            self.vague[id(doc)] = any(
                ln.key == "match" or ln.key == "include" and (bool(set(ln.value) & ONLY_SSH) or any(
                    self.is_vague(s.doc) for s in self.pulled.get(id(ln), []))) for ln in doc.lines)
        return self.vague[id(doc)]

    def reach(self, doc: Document, alias: str | None) -> list[Block]:
        """The blocks in one file that apply to alias, without trying them all."""
        if id(doc) not in self.known:
            blocks = doc.blocks()
            self.known[id(doc)] = blocks, Reach(blocks)
        blocks, reach = self.known[id(doc)]
        if alias:
            return reach.blocks(alias)
        if id(doc) not in self.always:
            self.always[id(doc)] = [b for b in blocks if applies(b, None)]
        return self.always[id(doc)]

    def near(self, home: Document, block: Block, alias: str | None, unsure: bool = False) -> list[Block] | None:
        """What find_shadow(), inherited() and origins() need for a block of home. None if ssh doesn't get there.

        Without an alias it's about every name that block stands for, so what applies to all of those counts too.
        Blocks from home keep their index, the others are FarBlocks. One with an Include in it comes in pieces, with
        what's included in between. It doesn't look into Match, only block itself can be one. With unsure it does: what
        may count then comes as a FarBlock of kind match, and so does an Include that only ssh can follow.
        """
        out: list[Block] = []
        seen: set[tuple[int, bool]] = set()
        found = False
        wild = [p for p in block.patterns if not p.startswith("!")] if not alias and block.kind == "host" and block.patterns != ["*"] else []

        def those(doc: Document) -> list[Block]:
            """The blocks of a file that count, whatever name it turns out to be."""
            blocks = self.reach(doc, alias)
            if not wild:
                return blocks
            every, reach = self.known[id(doc)]
            sure = [{id(b) for b in reach.covering(p)} for p in wild]
            return [b if applies(b, None) or doc is home and b.index == block.index else surely(b)
                    for b in every if all(id(b) in s for s in sure)]

        def walk(doc: Document, maybe: bool = False) -> None:
            """Go through one file, and into what it includes. The second time a file says nothing new.

            maybe is for what's below a Match."""
            nonlocal found
            if (id(doc), maybe) in seen:
                return
            seen.add((id(doc), maybe))
            blocks = those(doc)
            if unsure and self.is_vague(doc):
                blocks = sorted([*blocks, *(b for b in self.known[id(doc)][0] if b.kind == "match" and self.may_apply(b, alias, wild))],
                                key=lambda b: b.index)
            if doc is home and not maybe:
                found = True
                if all(b.index != block.index for b in blocks):
                    blocks = sorted([*blocks, block], key=lambda b: b.index if b.start is not None or b.index >= 0
                                    else sys.maxsize)
            for b in blocks:
                ours = doc is home and b.index == block.index
                may = maybe or b.kind == "match" and not ours
                piece: list[Line] = []
                for line in b.options:
                    if line.key != "include":
                        piece.append(line)
                        continue
                    if leaves_out(b, alias):  # only block itself can
                        continue
                    if piece:
                        add(doc, b, piece, may)
                        piece = []
                    if unsure and set(line.value) & ONLY_SSH:
                        add(doc, b, [line], True)
                    for s in self.behind(line, home, alias, unsure, wild):
                        walk(s.doc, may)
                add(doc, b, piece, may)

        def add(doc: Document, b: Block, options: list[Line], maybe: bool) -> None:
            """Add a block, or a piece of one."""
            if doc is home and not maybe:
                part = b if len(options) == len(b.options) else replace(b, options=options)
                part.sure = b.sure  # replace() leaves that behind
                out.append(part)
            else:
                far = FarBlock(-2 - len(out), "match" if maybe else b.kind, b.header, b.first, b.start, b.end, options,
                               tilde(self.names[id(doc)]))
                out.append(surely(far) if b.sure and not maybe else far)
        walk(self.doc)
        return out if found else None

    def names_of(self, alias: str) -> set[str] | None:
        """What a Match host can be up against for alias: that and any address it may get. None if there's no telling."""
        if alias not in self.called:
            set_there = any(ln.key == "hostname" for d in self.docs if self.is_vague(d) for b in d.blocks() if b.kind == "match" for ln in b.options)
            found = [_decode(ln, "single") for b in self.all_for(alias) for ln in b.options if ln.key == "hostname"]
            names = {alias, *(v.replace("%h", alias) for v in found)}
            self.called[alias] = None if set_there or self.again or any("%" in n for n in names) else names
        return self.called[alias]

    def may_apply(self, block: Block, alias: str | None, wild: Iterable[str] = ()) -> bool:
        """Whether a Match can apply to alias. False only if the names on it rule that out.

        Without an alias, whether it can for a name these wildcards stand for, or for any host at all.
        """
        assert block.header
        args = split_args(block.header.value)
        while args:
            word, given, value = args.pop(0).partition("=")
            word = word.lower()
            if not given and word.lstrip("!") not in ("all", "canonical", "final"):
                value = args.pop(0) if args else ""
            if word not in ("host", "originalhost"):
                continue
            if alias is None:
                if not any(_common_name(p, q.lstrip("!")) is not None for p in wild for q in value.split(",")):
                    return False  # it's about some hosts
                continue
            names = {alias} if word == "originalhost" else self.names_of(alias)
            if names is not None and not any(host_matches(value.lower().split(","), n.lower()) for n in names):
                return False
        return True

    @cached_property
    def again(self) -> Line | None:
        """The line that makes ssh go over the config a second time, if there's one."""
        return next((ln for d in self.docs for ln in d.lines if ln.key == "match" and "final" in ln.value.lower() or
                     ln.key == "canonicalizehostname" and ln.value.strip('"').lower() not in ("no", "false")), None)

    def doubts(self, home: Document, block: Block, key: str, alias: str | None) -> list[Line]:
        """The lines that can change what alias gets for an option when they connect, and only ssh knows if they will.

        block is the one of home that the form is about. Empty if what we work out ourselves is sure to be right.
        """
        at = id(home), block.index, alias
        if at not in self.unsure:
            self.unsure[at] = self.near(home, block, alias, True) or []
            if self.near(home, block, alias) is None:
                self.unsure[at] = []
        if not self.unsure[at]:
            led = self.through.get(id(home))
            return [led] if led else []  # ssh may not even get to this file
        stops, found = settler(key), []
        for b in self.unsure[at]:
            ours = b.index == block.index and not isinstance(b, FarBlock)
            if b.kind == "match" and not ours:
                # a ProxyJump none settles nothing for a command, but can keep the jump from counting that would
                found += [ln for ln in b.options if ln.key == "include" or ln.key in (key, RIVAL.get(key)) and beats(ln, ln)]
            elif not adds_up(key) and (ours and not leaves_out(b, alias) or applies(b, alias)) and \
                    any(stops(ln) and beats(ln, ln) for ln in b.options):
                return found  # the first one counts, and nothing takes that away
        return [*found, self.again] if self.again else found

    def reads(self, doc: Document) -> bool:
        """Whether ssh gets to a file without going through a Match block."""
        if not self.plain:
            todo = [self.doc]
            while todo:
                current = todo.pop()
                if id(current) not in self.plain:
                    self.plain.add(id(current))
                    todo += [s.doc for b in current.blocks() if b.kind != "match" for ln in b.options if ln.key == "include"
                             for s in self.pulled.get(id(ln), [])]
        return id(doc) in self.plain

    def all_for(self, alias: str) -> list[Block]:
        """The same for any name, also one that no block lists."""
        # its first block applies to everybody, and any that does will do
        return self.near(self.doc, self.reach(self.doc, alias)[0], alias) or []


def stand_in(doc: Document, edited: Mapping[str, bytes], ssh_dir: str, folder: str) -> tuple[Document, dict[str, str]]:
    """The config with its Include lines leading to edited files, so ssh can judge them before they're saved.

    edited has their contents by real path. Those go in folder, and so does any file on the way to one. ssh_dir is as
    for load_includes(). Returns the config, for the caller to write, and what each path in folder stands for.
    No line moves, so ssh's line numbers fit. _BadInclude if it can't be done.
    """
    stands: dict[str, str] = {}
    cases = {unicodedata.normalize("NFC", real.lower()): real for real in edited}
    known: dict[str, str] = {}  # by real path, what to read instead. Empty for the file itself

    def instead(path: str, depth: int) -> str:
        """Where to read a file from. That's the file itself, unless something in it or below it was edited."""
        if depth > MAX_NESTING:
            raise _BadInclude(INCLUDES_NESTED_TOO_DEEP.format(path=path), path)
        real = one_spelling(os.path.realpath(path), cases)
        if real not in known:
            data = edited.get(real)
            try:
                if data is None:
                    with open(real, "rb") as f:
                        data = f.read()
                old = Document.from_bytes(data)
                new = lead(old, depth + 1)
                if new is old and real not in edited:
                    known[real] = ""
                    return path
                fd, known[real] = tempfile.mkstemp(dir=folder)
                with open(fd, "wb") as f:
                    f.write(new.to_bytes())
            except OSError as e:
                raise _BadInclude(PATH_WHY.format(path=path, why=e.strerror), path) from None
            stands[known[real]] = real
        return known[real] or path

    def lead(old: Document, depth: int) -> Document:
        """old with its Include lines changed as needed, or old itself if none has to be."""
        lines, changed = [], False
        for line in old.lines:
            if line.key == "include":
                paths, other, odd = [], False, ""
                for arg in split_args(line.value):
                    names = included_files(arg, ssh_dir)
                    if names is None:
                        paths.append(arg)
                    for name in filter(os.path.isfile, names or []):
                        paths.append(instead(name, depth))
                        other = other or paths[-1] != name
                        odd = odd or (name if set(paths[-1]) & set("*?[\\%\n") or "${" in paths[-1] else "")
                if other:
                    if odd:
                        raise _BadInclude(SSH_WOULD_READ_THIS_NAME.format(odd=odd), odd)
                    line, changed = line.with_value(" ".join(map(quote_arg, paths))), True
            lines.append(line)
        return Document(lines) if changed else old

    return lead(doc, 1), stands


def has_match_exec(doc: Document, sources: list[Source]) -> bool:
    """Whether ssh might run a command just from reading these files."""
    # loose on purpose: ssh takes ex"ec" and "Match"exec, and asking once too often is free
    for d in [doc] + [s.doc for s in sources]:
        for line in d.lines:
            text = re.sub(r"[\"'\\]", "", line.raw)
            if line.kind != "comment" and re.search(r"match.*exec", text, re.I | re.S):
                return True
    return False


class Row(NamedTuple):
    """A line in the list of hosts. Address, user and key are what it sets or shares with others by name.

    What it only gets from the defaults or a wildcard stays empty, or every row would say the same.
    """
    alias: str | None  # None when there's nothing to connect to
    label: str
    block: Block
    source: str | None  # the included file it's in, None for the config we're editing
    hostname: str
    user: str
    key: str  # just the file name
    doc: Document  # the one block belongs to
    note: list[str] = []
    group: str = ""  # title of the heading it's below, empty for shared settings
    keys: list[str] = []  # every IdentityFile, as written

    def text(self) -> tuple[str, str, str, str]:
        """Its columns in the list: alias, address, user, key."""
        note = READ_ONLY if self.block.kind == "match" else ""
        return self.label + note, self.hostname, self.user, self.key


def name_lists(blocks: list[Block], more: Iterable[str] = ()) -> list[Block]:
    """Blocks like Host web1 db1 where each has its own block too, so this only holds what they share.

    more is names that are hosts already in other files, see lone_names().
    """
    # further down only one with a single name counts, or Host a b and Host b a would share with each other
    seen, out = {p for b in blocks if len(b.patterns) == 1 for p in b.patterns}.union(more), []
    for b in blocks:
        if len(b.patterns) > 1 and all(is_concrete(p) and p in seen for p in b.patterns):
            out.append(b)
        seen.update(b.patterns)
    return out


def host_rows(doc: Document, sources: list[Source]) -> list[Row]:
    """One row per alias, so Host a b shows up once for each name. One that name_lists() finds gets a single row."""
    rows: list[Row] = []

    def add(alias: str | None, label: str, block: Block, source: str | None, d: Document, note: list[str]) -> None:
        """One row. source is the included file's path, None if the host is in the config itself."""
        found = {k: get_values(block, k) for k in ("hostname", "user", "identityfile")}
        if alias in sharing:
            mine = lists | {block.index}
            reach = sorted(named[alias] + loose.blocks(alias or ""), key=lambda b: b.index)
            found["identityfile"] = [v for b in reach if b.index in mine for v in get_values(b, "identityfile")]
            for key in ("hostname", "user"):
                first = next((b for b in reach if get_values(b, key)), None)
                if first and first.index in mine:
                    found[key] = get_values(first, key)
        host, user, key = ((v or [""])[0] for v in found.values())
        rows.append(Row(alias, label, block, source, host, user, os.path.basename(key), d, note,
                        groups.get(block.index, "") if alias else "", found["identityfile"]))

    # in how many files each name has a block of its own. Host a b here and there doesn't make either one shared
    known = Counter(p for d in {id(d): d for d in [doc] + [s.doc for s in sources if s.listed]}.values()
                    for p in {ps[0] for ps in (split_args(ln.value) for ln in d.lines if ln.key == "host") if len(ps) == 1})
    # a file that's read twice still has its hosts only once
    once = {id(s.doc): s for s in reversed(sources) if s.listed}
    for path, d in [(None, doc)] + [(s.path, s.doc) for s in sources if once.get(id(s.doc)) is s]:
        # these hosts have a row already, the settings they share get one of their own
        blocks, groups = d.blocks(), block_groups(d)
        shared = name_lists(blocks, {p for b in blocks for p in b.patterns if known[p]})
        lists, sharing = {b.index for b in shared}, {p for b in shared for p in b.patterns}
        # the blocks that list a host by name, so not every host tries them all
        named: dict[str | None, list[Block]] = {}
        wild = []
        for b in blocks:
            if b.kind == "host" and all(map(is_concrete, b.patterns)):
                for p in set(b.patterns):
                    named.setdefault(p, []).append(b)
            else:
                wild.append(b)
        loose = Reach(wild)
        for block in blocks:
            if block.index in lists:
                add(None, " ".join(block.patterns), block, path, d, get_note(d, block))
                continue
            names, note = [p for p in block.patterns if is_concrete(p)], get_note(d, block)
            for name in names:
                add(name, name, block, path, d, note)
            if path or names or block.kind == "preamble":
                continue
            label = DEFAULTS_HOST if block.patterns == ["*"] else " ".join(block.patterns)
            if not label:
                assert block.header  # only the preamble has none
                label = HOST_WITHOUT_NAME if block.kind == "host" else MATCH_VALUE.format(value=block.header.value)
            add(None, label, block, None, d, note)
    return rows
