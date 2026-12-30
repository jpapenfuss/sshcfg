"""The filter of the host list, its order, and the files with the settings and the recent hosts."""
from __future__ import annotations

import errno
import fcntl
import json
import os
import stat
import tempfile
import time
from contextlib import contextmanager, suppress
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator

from .files import make_dirs, root_check
from .hosts import RIVAL, get_values, hops, jumps_of
from .includes import Order, Row
from .model import Block, is_concrete
from .screen import GAP, by_name, cells, clean, column_widths, fit, fold, pad
from .store import signals_held, state_dir
from .text import *

if TYPE_CHECKING:
    from .ui.core import Text

# --- finding hosts ---
#
# Filtering ranks, and when a host was last used lives in a small file of its own. Neither ever
# touches the config.

def place(name: str, word: str) -> tuple[int, int] | None:
    """How well word fits name and where, None if it's not in there. Both folded.

    0 is all of it, 1 the start, 2 the start of a part like the db in web-db, 3 anywhere else.
    """
    first = at = name.find(word)
    if at <= 0:
        return None if at else (int(name != word), 0)
    while at > 0:
        if name[at - 1] in "-._":
            return 2, at
        at = name.find(word, at + 1)
    return 3, first


def span(text: str, word: str) -> tuple[int, int] | None:
    """Start and end of the folded word in the original text, None if it's not in there."""
    if text.isascii():
        found = place(fold(text), word)
        return (found[1], found[1] + len(word)) if found else None
    folded, origin, start = "", [], 0  # folding can change the length, so remember what came from where
    for i in range(1, len(text) + 1):
        if i == len(text) or cells(text[i]):  # marks stay with their letter
            new = fold(text[start:i])
            folded += new
            origin += [(start, i)] * len(new)
            start = i
    found = place(folded, word)
    return (origin[found[1]][0], origin[found[1] + len(word) - 1][1]) if found else None


class Finder:
    """What filtering needs to know about the rows, worked out once per edit instead of once per key.

    Rows and documents go by id(), so it's only good as long as these rows are around.
    """
    # what can go before a colon. user and key are where the columns are, the others have none
    TERMS = ("via", "user", "key", "group")

    def __init__(self, rows: list[Row], order: Order) -> None:
        """Fold everything there is to search in once, typing a filter goes over all of it for every key."""
        self.rows = rows
        self.order = order  # of the same files as the rows
        self.columns = {id(r): tuple(map(fold, r.text())) for r in rows}  # folded, like the notes
        self.notes = {id(r): fold(" ".join(r.note)) for r in rows}
        # the rest fills up as it's needed
        self.hops: dict[str, list[str]] = {}  # by alias, only the direct ones
        self.vias: dict[int, list[str]] = {}  # by id() of the row, like the next one
        self.gets: dict[int, tuple[list[str], list[str]]] = {}  # users and keys, see used_by()
        # how many lines what a host gets from elsewhere can take in the preview
        docs = {id(d): d for d in [order.doc] + [r.doc for r in rows]}
        shared = [b for d in docs.values() for b in d.blocks()
                  if b.kind == "preamble" or b.kind == "host" and not all(map(is_concrete, b.patterns))]
        self.gets_up_to = max(1, sum(any(get_values(b, k) for b in shared) for k in ("proxyjump", "user", "identityfile")))
        self.layouts: dict[int, tuple[list[int], dict[int, str]]] = {}  # by screen width, just the last one
        # what ordered() last returned, and the order and history it was for
        self.listed: tuple[tuple[str, dict[str, tuple[float, int]]] | None, list[Row]] = (None, [])

    def reach(self, row: Row) -> list[Block]:
        """The blocks that decide what the row gets, in the order ssh reads them. From other files too."""
        return self.order.near(row.doc, row.block, row.alias) or [row.block]

    def used_by(self, row: Row) -> tuple[list[str], list[str]]:
        """The users and the keys to find a row by: its own, and what it gets from wildcards and defaults."""
        if id(row) not in self.gets:
            users, keys = [row.user], list(row.keys)
            for b in self.reach(row) if row.alias else []:
                users += get_values(b, "user") if len(users) == 1 else []
                keys += get_values(b, "identityfile")
            self.gets[id(row)] = list(dict.fromkeys(filter(None, users))), list(dict.fromkeys(keys))
        return self.gets[id(row)]

    @staticmethod
    def first_hops(blocks: list[Block]) -> list[str]:
        """The hosts in the first ProxyJump, or the one in a ProxyCommand that comes before it. blocks in file order."""
        for b in blocks:
            line = next((ln for ln in b.options if ln.key in RIVAL), None)
            if line:
                return hops(get_values(b, "proxyjump")[0]) if line.key == "proxyjump" else \
                    jumps_of(replace(b, options=[line]))
        return []

    def via(self, row: Row) -> list[str]:
        """Every host on the way to this one, folded."""
        def direct(name: str) -> list[str]:
            """The hops this name's own ProxyJump lists, without theirs."""
            if name not in self.hops:
                self.hops[name] = self.first_hops(self.order.all_for(name))
            return self.hops[name]

        if id(row) in self.vias:
            return self.vias[id(row)]
        way = self.first_hops(self.reach(row) if row.alias else [row.block])
        seen = {row.alias}
        out = []
        while way:
            out += [fold(h) for h in way if h != row.alias]
            # ssh only looks up a jump of its own for the first one
            if way[0] in seen:
                break
            seen.add(way[0])
            way = direct(way[0])
        self.vias[id(row)] = out
        return out

    def words(self, text: str) -> list[tuple[str, str]]:
        """The filter as (term, word), with an empty term for plain text."""
        split = [w.partition(":") for w in fold(text).split()]
        return [(a, c) if b and a in self.TERMS else ("", a + b + c) for a, b, c in split]

    def rank(self, row: Row, words: list[tuple[str, str]]) -> list[int] | None:
        """Lower is better, the first word counts most. None if it doesn't match.

        One number per plain word: place()'s for the alias, 4 for another column, 5 for the note. Terms like
        user: only have to match. words is from words().
        """
        out, columns = [], self.columns[id(row)]
        for term, word in words:
            if term:
                has = self.via(row) if term == "via" else [fold(row.group)] if term == "group" else \
                    [fold(v) for v in self.used_by(row)[term == "key"]]
                if not any(v and word in v for v in has):
                    return None
                continue
            found = place(columns[0], word)
            elsewhere = any(word in c for c in columns[1:])
            if not found and not elsewhere and word not in self.notes[id(row)]:
                return None
            out.append(found[0] if found else 4 if elsewhere else 5)
        return out

    def ordered(self, order: str, used: dict[str, tuple[float, int]]) -> list[Row]:
        """The rows as the list shows them without a filter.

        order is one of History.ORDERS, used is History.hosts.
        """
        key = order, dict(used) if order == "recent" else {}
        if self.listed[0] != key:
            files: dict[str | None, int] = {}
            for r in self.rows:
                files.setdefault(r.source, len(files) + 1 if r.source else 0)
            groups: dict[tuple[str | None, str], tuple[int, str]] = {}
            for r in self.rows:  # included files have groups too
                groups.setdefault((r.source, r.group), (len(groups) + 1 if r.group else 0, ""))

            def place_in_list(r: Row) -> tuple[int, float, list[str | tuple[int, str]]]:
                """Sort key: recently used first, then the rest by file, and wildcards last."""
                if not r.alias:
                    return 2, 0, []  # their order means something to ssh, leave it
                if r.alias in key[1]:
                    return 0, -key[1][r.alias][0], []
                # groups stay, the names are sorted inside of them
                return 1, files[r.source], [groups[r.source, r.group], *by_name(r.alias)] if order == "name" else []
            self.listed = key, sorted(self.rows, key=place_in_list)
        return self.listed[1]

    def layout(self, names: tuple[str, ...], width: int) -> tuple[list[int], dict[int, str]]:
        """Column widths, and every row laid out in them, by id(). names are the column titles."""
        if width not in self.layouts:
            # sized for every row, so filtering doesn't move the columns
            # a row that's only a label can run across, or a long Match squeezes every address
            widths = column_widths([names] + [r.text() for r in self.rows if any(r.text()[1:])], width)
            self.layouts = {width: (widths, {id(r): self.line(r.text(), widths) for r in self.rows})}
        return self.layouts[width]

    @staticmethod
    def line(columns: tuple[str, ...], widths: list[int]) -> str:
        """Columns side by side. With only a first one it isn't cut, it can run across the rest."""
        return (" " * GAP).join(pad(c, n) for c, n in zip(columns, widths)) if any(columns[1:]) else columns[0]

    def marked(self, row: Row, line: str, widths: list[int], words: list[tuple[str, str]], attr: int) -> Text:
        """The row's line with what matched standing out in attr.

        line and widths are from layout(), words from words(). A via: or group: match has no column to show it in.
        What user: or key: found in the defaults or a wildcard fills the column, that's empty otherwise.
        """
        columns: tuple[str, ...] = row.text()
        spans = []
        folded = self.columns[id(row)]
        for term, word in words:
            at = self.TERMS.index(term) + 1 if term in ("user", "key") else 0
            if at and word and not columns[at]:
                got = next((v for v in self.used_by(row)[term == "key"] if word in fold(v)), "")
                got = os.path.basename(got) if term == "key" else got
                columns = (*columns[:at], got, *columns[at + 1:])
        if columns != row.text():
            line, folded = self.line(columns, widths), tuple(map(fold, columns))
        for term, word in words:
            if not word or term in ("via", "group"):
                continue
            tries = [self.TERMS.index(term) + 1] if term else range(len(columns))
            n = next((n for n in tries if word in folded[n]), None)
            found = span(columns[n], word) if n is not None else None
            if n is None or not found:
                continue
            start, end = 0, len(columns[n])
            if any(columns[1:]):
                ascii = line.isascii()  # then cells and characters are the same thing, and that's much faster
                start = sum(widths[:n]) + GAP * n if ascii else sum(
                    len(pad(c, w)) + GAP for c, w in zip(columns[:n], widths))
                # a column cut off before its wide characters leaves an ASCII line too
                if (end if ascii and columns[n].isascii() else cells(clean(columns[n]))) > widths[n]:
                    end = len(fit(columns[n], widths[n] - 1))
            if found[0] < end:
                spans.append((start + found[0], start + min(found[1], end)))
        out, at = [], 0
        for a, b in sorted(spans):
            if b > at:
                out += [(line[at:max(a, at)], 0), (line[max(a, at):b], attr)]
                at = b
        return [p for p in out + [(line[at:], 0)] if p[0]] if out else line


def ago(seconds: float) -> str:
    """How long ago in one unit, for sentences. age() is the short one for tables."""
    for size, name in ((365 * 86400, YEAR), (30 * 86400, MONTH), (86400, DAY), (3600, HOUR), (60, MINUTE)):
        n = int(seconds // size)
        if n > 0:
            return N_NAME_S_AGO.format(n=n, name=name, s='s' * (n > 1))
    return JUST_NOW


Raw = Dict[str, Any]  # what json has for an object. Anybody can edit these files, so check every value


class Kept:
    """A small JSON file of ours. Nothing in here raises, whatever is in it or in its place.

    What can't be read counts as empty, and what can't be written lasts until sshcfg quits. Entries we don't know stay in
    there, a newer version may have put them in.
    """
    MOST = 1 << 24  # bytes, more isn't ours
    KEEP_MODE = False  # else it's 0600, whatever it was

    def __init__(self, path: str) -> None:
        """Read what's there. It doesn't have to exist."""
        self.path = path
        self.trouble = ""  # why there's no using what's in it
        self.blind = False  # because we can't read it. Then there's no writing over it either
        self.pending: list[Callable[[Raw], object]] = []  # what changed since, for when it can be written
        self.forget = False  # the next write also takes out the copy of a damaged one
        self.raw = self._load()

    def _load(self) -> Raw:
        """What's in the file now. Sets trouble if that's nothing we can use."""
        self.trouble, self.blind = "", False
        try:
            root_check(self.path)
        except OSError as e:
            self.trouble, self.blind = ISNT_USED.format(strerror=e.strerror), True
            return {}
        try:
            st = os.stat(self.path)
            if not stat.S_ISREG(st.st_mode):  # a fifo would hang
                self.trouble, self.blind = ISNT_FILE, True
                return {}
            if st.st_size > self.MOST:
                self.trouble = IS_FAR_TOO_BIG
                return {}
            with open(self.path, "rb") as f:
                data = json.loads(f.read(self.MOST + 1))
        except (FileNotFoundError, NotADirectoryError):
            return {}
        except OSError as e:
            self.trouble, self.blind = CANT_BE_READ_STRERROR.format(strerror=e.strerror), True
            return {}
        except (ValueError, RecursionError, MemoryError):
            data = None
        if not isinstance(data, dict):
            self.trouble = IS_DAMAGED
            return {}
        return data

    def update(self, change: Callable[[Raw], object]) -> str:
        """Apply change to what's in the file now, another sshcfg may have written it. Returns what went wrong.

        change edits what it gets in place. It still counts for this session if writing fails, and goes in with the next
        one that doesn't.
        """
        done = False
        try:
            folder = os.path.dirname(self.path)
            root_check(self.path)  # sudo can keep HOME, and a file of root's in there would lock them out
            make_dirs(folder)
            with self._locked(folder):
                now = self._load()
                if self.blind:
                    raise OSError(errno.EACCES, self.trouble)
                for earlier in self.pending:
                    earlier(now)
                change(now)
                self.raw, done = now, True
                self._write(json.dumps(now, indent=1).encode() + b"\n")
            self.pending, self.trouble, self.forget = [], "", False
            return ""
        except OSError as e:
            if not done:
                change(self.raw)
            self.pending.append(change)
            return e.strerror or str(e)

    @staticmethod
    @contextmanager
    def _locked(folder: str) -> Iterator[None]:
        """Keep other sshcfgs out while we read and write. After 0.2 seconds it goes ahead without the lock, and on a drive
        without locks right away."""
        fd = os.open(folder, os.O_RDONLY)
        try:
            for _ in range(20):
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(0.01)  # and if that's not enough, losing one entry beats waiting
                except OSError:
                    break  # a drive without locks, so no use in waiting
            yield
        finally:
            os.close(fd)

    def _write(self, data: bytes) -> None:
        """Swap the whole file at once, so nobody reads half of one. OSError if that fails, the old one stays then.

        A link stays one, it can lead to their dotfiles. A damaged file is kept next to it, unless they want it forgotten.
        """
        real = os.path.realpath(self.path)
        with signals_held():
            fd, temp = tempfile.mkstemp(prefix=".sshcfg-", dir=os.path.dirname(real))  # 0600
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(data)
                if self.trouble and not self.forget:
                    os.replace(real, f"{real}.broken")
                elif self.KEEP_MODE and os.path.exists(real):
                    os.chmod(temp, stat.S_IMODE(os.stat(real).st_mode))
                if self.forget and os.path.lexists(f"{real}.broken"):
                    os.unlink(f"{real}.broken")  # first: if it fails after the swap, update() applies the change twice
                os.replace(temp, real)
            except BaseException:
                with suppress(OSError):
                    os.unlink(temp)
                raise


def config_dir() -> str:
    """Our folder for what they set. It may not exist yet."""
    base = os.environ.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):  # the spec says to ignore those
        base = os.path.expanduser("~/.config")
    return os.path.join(base, "sshcfg")


class Settings(Kept):
    """What they chose for sshcfg itself, the same for all configs. Not to be confused with what's in those."""
    MOST = 1 << 20
    KEEP_MODE = True
    CHOICES: dict[str, tuple[bool | str, ...]] = {  # the first is the default
        "mouse": (True, False), "wheel": (True, False), "double_click": ("connect", "edit", "select"),
        "order": ("file", "name", "recent"), "history": (True, False)}

    def __init__(self, before: Kept) -> None:
        """before is the history file. Older versions had the order and the history switch in there."""
        super().__init__(os.path.join(config_dir(), "settings.json"))
        self.before = before

    def get(self, key: str) -> bool | str:
        """A setting, its default if there's none or one that makes no sense."""
        choices = self.CHOICES[key]

        def fine(value: object) -> bool:  # 1 == True, but it's not what we write
            return any(value == c and type(value) is type(c) for c in choices)
        old = self.before.raw.get(key) if key in ("order", "history") else None
        if key == "history" and (old is not None and old is not True or key not in self.raw and (self.trouble or self.before.trouble)
                                 or key in self.raw and not fine(self.raw[key])):
            return False  # they may have turned it off, and it's not ours to turn on again
        return next((c for v in (self.raw.get(key), old) if fine(v) for c in choices if c == v), choices[0])

    def set(self, key: str, value: object) -> str:
        """Change one. Returns what went wrong, "" if it's in the file. It counts for this session either way."""
        before = Kept(self.before.path)
        # their first time in this file. If the older one can't be read right now, what's in there still counts later
        old = {} if before.trouble else {k: self.get(k) for k in ("order", "history")}
        off = bool(self.trouble) or before.raw.get("history", True) is not True  # that was the careful answer, so it stays

        def change(raw: Raw) -> None:
            """Put it in, and what the older file had."""
            for k, v in old.items():
                raw.setdefault(k, v)
            if off:
                raw["history"] = False
            raw[key] = value
        error = self.update(change)
        if not error and not before.trouble and before.raw.keys() & {"order", "history"}:
            self.before.update(lambda raw: [raw.pop(k, None) for k in ("order", "history")])  # or they'd count again later
        return error


class History(Kept):
    """When each host was last used and how often, plus the order of the list. Only a convenience."""
    ORDERS = tuple(map(str, Settings.CHOICES["order"]))

    def __init__(self, config: str) -> None:
        """Read what's there for this config. A missing or broken file just means no history."""
        self.config = os.path.realpath(config)  # all configs share one file, this is our key in it
        super().__init__(os.path.join(state_dir(), "state.json"))
        self.settings = Settings(self)
        self.insists = False  # they turned it on, but the settings can't be written and say no
        self.chosen = str(self.settings.get("order"))  # another window's choice shouldn't shuffle this one

    @property
    def on(self) -> bool:
        """False once they turned history off. Then used() does nothing."""
        return self.insists or bool(self.settings.get("history"))

    def still_on(self) -> bool:
        """The same, but as the files have it now. Another window may have switched it off meanwhile."""
        return self.insists or bool(Settings(Kept(self.path)).get("history"))

    @property
    def order(self) -> str:
        """The order to show, one of ORDERS. Without history there's no recent, so that falls back to file."""
        return self.chosen if self.on or self.chosen != "recent" else "file"

    @property
    def hosts(self) -> dict[str, tuple[float, int]]:
        """This config's hosts by alias: when last used, in epoch seconds, and how often."""
        return self.all_hosts(self.raw).get(self.config, {})

    @staticmethod
    def all_hosts(raw: Raw) -> dict[str, dict[str, tuple[float, int]]]:
        """The same by config, minus anything that doesn't look right."""
        saved = raw.get("hosts")
        hosts = {}
        for config, entries in saved.items() if isinstance(saved, dict) else []:
            good = {}
            for alias, entry in entries.items() if isinstance(entries, dict) else []:
                if isinstance(entry, (list, tuple)) and len(entry) == 2 and all(type(n) in (int, float) for n in entry) \
                        and 0 < entry[0] < 1e11 and 0 < entry[1] < 1e11:
                    good[alias] = entry[0], int(entry[1])
            if good:
                hosts[config] = good
        return hosts

    def _change(self, change: Callable[[dict[str, dict[str, tuple[float, int]]]], object]) -> str:
        """update() for just the hosts."""
        def whole(raw: Raw) -> None:
            """Also takes out what's in the settings by now."""
            if self.trouble and "history" not in self.settings.raw:
                raw["history"] = False  # nobody can tell anymore if it was off
            hosts = self.all_hosts(raw)
            change(hosts)
            raw["hosts"] = hosts
            for key in ("order", "history"):
                if key in self.settings.raw and not self.settings.pending and raw.get(key) in (None, self.settings.raw[key]):
                    raw.pop(key, None)
        return self.update(whole)

    def used(self, alias: str) -> None:
        """Count a connection to alias, now."""
        def change(every: dict[str, dict[str, tuple[float, int]]]) -> None:
            """Count one more. Asks again, this can wait for the next write."""
            if not self.still_on():
                return
            hosts = every.setdefault(self.config, {})
            hosts[alias] = time.time(), hosts.get(alias, (0, 0))[1] + 1
        if self.on and self.still_on():
            self._change(change)

    def move(self, names: dict[str, str | None]) -> None:
        """After a save, move what we know to the new aliases. names is old to new, None forgets it.

        If the new one has a history they add up.
        """
        def change(every: dict[str, dict[str, tuple[float, int]]]) -> None:
            """Carry the counts over to the new names. None as a new name forgets the host."""
            hosts = every.get(self.config, {})
            taken = [(new, hosts.pop(old)) for old, new in names.items() if old in hosts]
            for new, (last, times) in taken:  # all out first, two can swap names. And two can end up as one
                if new:
                    other = hosts.get(new, (0, 0))
                    hosts[new] = max(last, other[0]), times + other[1]
            if not hosts:
                every.pop(self.config, None)
        ours = self.hosts  # reads every entry each time, so once
        if any(n in ours for n in names):
            self._change(change)

    def sort(self, order: str) -> str:
        """Use this order from now on, here and in the next sshcfg. One of ORDERS."""
        self.chosen = order
        return self.settings.set("order", order)

    def clear(self) -> str:
        """Forget every host, other configs' too."""
        self.forget = True
        return self._change(lambda hosts: hosts.clear())

    def turn(self, on: bool) -> tuple[str, str]:
        """Switch it on or off. Off forgets everything too.

        Returns why it only lasts until they quit, and why the hosts are still in the file. "" for each if all is well.
        """
        self.insists = False
        error = self.settings.set("history", on)

        def change(raw: Raw) -> None:
            """Off is worth writing down twice, if the settings can't be."""
            raw.pop("history", None)
            if not on:
                raw["hosts"] = {}
                raw.update({"history": False} if error else {})
        self.forget = self.forget or not on
        failed = self.update(change) if not on or error or "history" in self.raw or self.trouble else ""
        lasts = Settings(Kept(self.path)).get("history") == on
        self.insists = on and not lasts
        return "" if lasts else error or failed, "" if on else failed
