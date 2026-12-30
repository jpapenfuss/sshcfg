"""The whole interface."""
from __future__ import annotations

import codecs
import curses
import errno
import fnmatch
import getpass
import glob
import os
import re
import select
import shlex
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import termios
import textwrap
import time
import tty
from collections import Counter
from contextlib import contextmanager, suppress
from functools import partial
from typing import Callable, Container, Iterable, Iterator, List, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

from ..backups import age, changes, lost_hosts, not_as_before, put_back, show_size, show_time, what_changed
from ..check import (
    AT_ONCE, Problem, _judge, accepted_choices, add_values, check_config, check_value, command_lines, find_token,
    option_hint, puts_first, ssh_algorithms, ssh_command, ssh_complaints, ssh_takes, unsupported, validate,
)
from ..commands import (
    RUNS, Found, Login, add_login, add_logins, days_ago, find_login, history_files, leads_to, literal_user,
    read_command, read_history, suggest_alias, user_fills_in,
)
from ..effective import (
    Effective, Origin, Rejected, Setting, _next_stop, _read_g, effective, fill_tokens, goes_around, reach,
    system_config, with_system,
)
from ..failures import (
    PROBE_MAX, PROBE_WAIT, Failure, Try, advise, after_forgetting, allow_too, host_key_lines, jump_stops, logged_in,
    old_algorithm, probe_config, read_failure,
)
from ..files import ChangedOnDisk, bad_permissions, raw_lines, root_check, scratch_dir
from ..finding import Finder, History, Settings, ago
from ..groups import MovePlan, OrderCheck, group_titles, join_group, match_names, rename_group
from ..hosts import (
    EVERYONE, FORWARD_KEYS, RIVAL, WIDGETS, _HOP, _LEADS, _LISTENS, _NOT_YET, Edit, Forward, MarkedBlock, Missing,
    Scene, Targets, Use, Widget, _cname, _decode, _domain, _is_loopback, _rules, _setting, _spot, _whole, _yes_no,
    about_algorithm, add_host, adds_up, algorithms_used, alias_error, beats, block_label, common_options, copy_host,
    count_hosts, defaults_block, delete_block, delete_lines, drop_line, entries_in, few, find_shadow, forward_says,
    forward_text, forward_trouble, forward_users, free_port, get_values, hops, host_matches, in_words, inherited,
    is_open, jumpers, line_diff, means, name_refused, origins, point_jump, port_number, read_forward, read_refusal,
    refuses_name, relevant, replace_value, same_choice, set_patterns, set_values, spell_out, split_algorithms,
    tidy_forward, typed_values,
)
from ..includes import (
    Order, Row, Source, Unread, _BadInclude, has_match_exec, host_rows, included_files, load_includes, name_lists,
    read_document, ssh_home, stand_in,
)
from ..install import (
    ADD_KEY, KEY_ADDED, KEY_THERE, Installing, accepted_key, allow_password, copy_id_usage, keys_off, parse_public_key,
    read_public_key, undisturbed,
)
from ..keys import (
    KEY_HEADER, STANDARD_KEYS, _STANDARD_KEYS, KeyFile, KeyUse, PublicKey, _key_info, agent_keys, find_keys,
    has_passphrase, key_missing, key_taken, key_types, known_users, load_public, new_key_path, public_of, scan_keys,
    signed_for, strangers, suggest_key_name,
)
from ..model import (
    FIELD, RAW_KEYS, RENAMED, _BRACKETS, _IPV6, Block, Document, Line, describe, is_concrete, option_key, parse_line,
    quote_arg, split_args,
)
from ..notes import _GENERATED, Part, get_note, note_lines, other_comments, set_note, split_parts
from ..problems import (
    NO_JUMP, Finding, Others, Place, Survey, _find_jumps, _some, find_beaten, find_mistakes, jumps_to_none, outdated,
)
from ..screen import GAP, _shell, cells, clean, column_widths, fit, pad, spaced, tilde
from ..sharing import (
    SHARE_ASK, Changed, Common, FarCheck, Ledger, common_settings, compare_gets, differences, every_name, follow_names,
    in_plain, ledger_of, listed_names, lone_names, move_shared, moved_lines, own_block, patterns_error, share_key,
    share_places, shut_out, suggest_pattern, uses_from, why_changed, write_into,
)
from ..ssh import SSH_TIMEOUT, NotChecked, _ssh_g, no_dns
from ..store import (
    Backup, Held, Journal, Leftover, SaveCutOff, Session, Store, Swap, save_together, swap_order, sweep_temp, user_name,
)
from ..testing import HANDFUL, TEST_TICK, HostTest, Tester, Verdict, socket_too_long, socket_trouble
from ..text import *
from ..versions import Clash, and_so_on, compared, line_changes, merge, merge_over, summary
from ..ways import FORWARDS, NO_CONFIG, Plan, Way, Ways, no_address, osc52, run_here, way_forward, way_text

# --- interface ---
#
# Screens and popups are a stack of Layers. Every key repaints all of them from the bottom up,
# so a popup never has to remember what it covered, and a resize needs nothing special.
# menu() and prompt() block until there's an answer, which keeps each form a plain loop.

ENTER = ("\n", "\r", curses.KEY_ENTER)
BACKSPACE = ("\b", "\x7f", curses.KEY_BACKSPACE)
ESC, CTRL_C, CTRL_L = "\x1b", "\x03", "\x0c"
CTRL_N, CTRL_P = "\x0e", "\x10"
WHEEL_UP, WHEEL_DOWN, CLICK = -11, -12, -13  # ours, curses has no negative keys. See App.point()
WHEEL_ROWS = 3
DOUBLE_CLICK = 0.4  # seconds
# clicks and the wheel, and in decimal numbers. Without the second one columns end at 223
MOUSE_ON, MOUSE_OFF = b"\x1b[?1000h\x1b[?1006h", b"\x1b[?1006l\x1b[?1000l"
# hints with a name for the key instead of its letter. The last two are for boxes that any key closes
NAMED_KEYS = {"Enter": "\n", "Esc": ESC, "Space": " ", "Tab": "\t", "Any": ESC, "Other": ESC}
LABEL = 24  # width of the form's first column
PREVIEW = 7  # rows
NOTE_ROWS = 3  # of those, at most
UNDO = ("u", "\x1a")
REDO = "\x12"  # ctrl-r
# the same for these, in the ways terminals send them
CODES = {"H": curses.KEY_HOME, "F": curses.KEY_END, "1~": curses.KEY_HOME, "4~": curses.KEY_END, "7~": curses.KEY_HOME,
         "8~": curses.KEY_END, "5~": curses.KEY_PPAGE, "6~": curses.KEY_NPAGE, "3~": curses.KEY_DC}
ARROWS = {"A": curses.KEY_UP, "B": curses.KEY_DOWN, "C": curses.KEY_RIGHT, "D": curses.KEY_LEFT}
SIZE_TICK = 500  # ms between looks at the window's size. A resize right before we wait for a key never gets reported
PASTE_WAIT = 30  # seconds of silence before we stop waiting for the rest of a paste


def scroll_top(selected: int, top: int, height: int) -> int:
    """The first row to show so that selected is on screen, scrolling as little as possible from top.

    height is how many rows fit.
    """
    if selected < top:
        return selected
    return max(top, selected - height + 1)


def wrap(text: str, width: int) -> list[str]:
    """Cleaned and split into lines of at most width cells, at spaces if it can. At least one line, even if empty.

    All spaces stay, so a config line reads as it is. The one it breaks at hangs off the end, a cell past width.
    With wide characters it breaks anywhere.
    """
    text, width = clean(text), max(width, 1)
    if text.isascii() or all(cells(c) < 2 for c in text):
        out = [""]
        for line in textwrap.wrap(text, width, drop_whitespace=False):
            while out[-1] and line and not cells(line[0]):  # textwrap counts characters, a mark belongs to its letter
                out[-1] += line[0]
                line = line[1:]
            if out[-1] and line[:1] == " " != line[1:2]:  # the space we broke at, hang it off the end
                out[-1] += " "
                line = line[1:]
            out += [line] if line else []
        return out[1:] or out
    out = [""]  # textwrap counts characters, wide ones take two cells
    for c in text:
        if cells(out[-1] + c) > width:
            out.append("")
        out[-1] += c
    return out


Text = Union[str, List[Tuple[str, int]]]  # plain, or pieces with their own attributes
Press = Union[str, int]  # what curses hands us: a character, or a KEY_ number
Index = Union[int, Targets, None]  # which block a form is about. None is Defaults, Targets the marked hosts
Change = Callable[[], object]  # an edit for apply() to run, what it returns gets ignored
Paint = Callable[[Optional["Item"]], Tuple[int, int, int, int]]  # draws around a list, returns its y, x, height, width


def cut(text: Text, width: int) -> list[tuple[str, int]]:
    """Shorten to width, with a ~ so it doesn't pass for the whole thing. Always in pieces, even plain text."""
    parts = [(text, 0)] if isinstance(text, str) else text
    if sum(cells(clean(t)) for t, _ in parts) <= width:
        return parts
    out, room = [], width - 1
    for t, attr in parts:
        out.append((fit(t, room), attr))
        room -= cells(clean(t))
        if room < 0:
            break
    return out + [("~", 0)]


def cut_start(text: str, width: int) -> str:
    """Shorten from the front, for text being typed, where the end is what matters."""
    text = clean(text)
    if cells(text) <= width:
        return text
    if width < 1:
        return ""
    while cells(text) >= width or text and not cells(text[0]):  # no mark without its letter either
        text = text[1:]
    return "~" + text


class Detail(str):
    """A piece of an Item's tail that can go when there's no room, like where the line is that beats this one."""


class Item(NamedTuple):
    """A row of a menu(), and what the bottom of the screen says about it."""
    text: Text
    head: str = ""  # section it's in, titled where a new one starts
    caption: str = ""  # for the rule at the bottom
    help: str | list[Text] = ""  # a list is shown line by line, a string gets wrapped
    tail: Text = ""  # status, stays visible when the text gets cut
    mark: str = ""  # goes left of the row, so marking one doesn't shift anything


class Layer:
    """One screen or popup. The ones below stay painted underneath."""
    def __init__(self, caption: str = "", help: str | Sequence[Text] = "") -> None:
        """caption and help go at the bottom of the screen, for popups.

        Whoever opens it sets paint once it knows what to draw.
        """
        self.caption, self.help = caption, help  # if there's help, frame() shows these instead of its own
        self.paint: Callable[[], None] = lambda: None  # draws all of it, runs again for every key
        self.top = 0  # how far the list is scrolled


class Step(NamedTuple):
    """What undo needs to take an edit back."""
    before: list[Line]
    problems: list[Problem]  # App.problems before it
    edit: Edit  # apply()'s name for it
    gone: Row | None  # the row it deleted or moved
    came_from: Row | None  # the one that was selected before
    doc: Document  # the file it was in
    others: tuple[tuple[Document, list[Line]], ...] = ()  # more files it changed, and what they said before


class Undone(NamedTuple):
    """What redo needs to bring an edit back."""
    change: Step  # its entry in App.undos
    after: list[Line]  # the file with the edit in it
    others: tuple[tuple[Document, list[Line]], ...]  # the same for the other files it changed
    problems: list[Problem]  # App.problems with the edit in it


Names = set[str]  # App has a method called set, so the hints in there can't say it


class Core:
    """The whole interface. One per run, it owns the screen, the document being edited and its undo history.

    Every edit goes through apply(). Nothing touches the real config before save().
    """
    # defaults for what tests leave out when they skip __init__, or what's only known later
    said_yes: bool | None = None  # get it from agreed
    vetted: frozenset[str] | None = None  # the lines that was about, see command_lines()
    recent: History | None = None  # which hosts got used, o sorts by it. Always there after __init__
    found: Finder | None = None  # get it from finder(), this one can be about old rows
    not_here: set[str] | None = None  # options this ssh doesn't have, once somebody wants the list
    known_algorithms: dict[str, tuple[list[str], list[str]]] = {}  # see algorithms(), it makes its own
    behind: dict[str, dict[str, str]] = {}  # see system_wide(), the same goes for this
    matched: list[list[str]] = []  # what matching() said last
    unread: list[Unread] = []  # what kept load_includes() from reading a file
    away: tuple[Document, Store] | None = None  # the config and its store, while doc and store are another file's
    stores: dict[str, Store] = {}  # the included files we may have edits in, by real path. See open_file()
    files: dict[str, Document] = {}  # the included files by real path, see read_file()
    locks: dict[int, str] = {}  # see locked()
    order: tuple[list[list[Line]], Order] | None = None  # get it from reading(). The lines are what it's for
    redos: list[Undone] = []  # what undo took back, a new list whenever an edit clears it
    saved = 0  # how many undos there were at the last save. Fewer now means they undid past it
    # header and alias. The deleted ones stay, undo needs them
    marks: set[tuple[Line, str]] = frozenset()  # type: ignore[assignment]  # so nobody can change the shared one
    renaming = False  # the edit that's going through renames a host, see follow_marks()
    # the block the form made up for the marked hosts, and the hosts and lines it was for
    last_marked: tuple[Targets, Document, Order, MarkedBlock] | None = None
    made: frozenset[str] = frozenset()  # full paths of the keys new_key() made, undo says they stay
    config_arg: str | None = None  # the path they gave us, to pass on to ssh. None is ssh's own default
    started = False  # did we look for leftovers yet
    session: Session | None = None  # which files have unsaved edits, written down once it's more than one
    kept = False  # after run(): whether an included file has edits left for the next session
    stamps: dict[str, tuple[int, int, int]] = {}  # of the included files when we last read them, see reread()
    as_read: dict[str, bytes] = {}  # what was in them then, for read_file() only
    steps: tuple[str, float] = ("", 0.0)  # the last j and k that moved, and when. See choose()
    linked: float = 0.0  # when we last looked where the links go
    led_away: bool = False  # one of them went elsewhere, so the rows are new
    halfway: str = ""  # what a form would lose if they quit now, see unfinished()
    held: Press | None = None  # a key that came while the list got read again, menu() takes it next
    pulse: Callable[[], bool] | None = None  # key() runs it while it waits. True makes that return "", to draw again
    due = False  # pulse wanted that, but a key came first
    no_mouse = False  # from the command line, whatever the settings say
    mouse = False  # whether we asked the terminal for clicks
    moused = 0.0  # when it last sent one
    event: tuple[str | int, int, int] | None = None  # down, up or a wheel, and where. key() leaves it for ask()
    # what's where on the top layer: row, first column, one past the last, and a key to press, the number of a list row or
    # -1 for the text in a prompt
    spots: list[tuple[int, int, int, str | int]] = []
    stale = False  # there may be a click waiting that was about the screen before this one
    clicked: tuple[float, int, int, Layer | None] = (0.0, 0, 0, None)  # the last one, with the layer if it was on a list row
    armed: tuple[str, int, int, int] | None = None  # what letting go of the button does, and where that has to be
    picked: tuple[int, int] = (0, 0)  # the row a CLICK was on, and how far into it
    doubled = False  # that Enter was a double click

    def __init__(self, stdscr: curses.window, store: Store, config_arg: str | None, agreed: bool | None = None,
                 filter: str = "", vetted: frozenset[str] | None = None) -> None:
        """Set everything up without drawing.

        config_arg is the path from -F, None without. agreed is whether ssh may run the config's commands, None if
        nobody asked, and vetted the lines they saw it asked about. filter is what the host list starts out with, from
        the command line.
        """
        self.scr = stdscr
        self.store = store
        self.config_arg = config_arg
        self.checked = agreed is not False  # did ssh get to look last time
        self.doc = store.load()  # the config as edited so far. Its lines get replaced, the Document stays
        self.note, self.note_good, self.note_bad = "", False, False  # set by message(), gone with the next key
        self.filter = "".join(c for c in filter if c.isprintable())  # as if they'd typed it after /
        self.recent = History(store.path)
        odd = [SO_SSHCFG_GOES_ON_WITHOUT.format(path=tilde(file.path), trouble=file.trouble) for file in (self.recent.settings, self.recent)
               if file.trouble]
        if odd:
            self.message(" ".join(odd + [IT_DOESNT_KEEP_TRACK] * (not self.recent.on)))
        # each file at the last save by id(), to tell what got renamed or deleted since
        self.as_saved = {id(self.doc): list(self.doc.lines)}
        self.heirs: dict[int, tuple[Line, Line]] = {}  # by id of a renamed Host line: what it replaced, and itself so the id stays its own
        self.errors = 0  # reads in a row without a key, too many mean the terminal is gone
        self.quitting = False  # quit() is asking about unsaved changes
        self.pasting = False  # the last key was a whole paste
        self.resized = False  # while reading a paste, so nothing has repainted yet
        self.split = 0.0  # monotonic time, until then a [ belongs to the Esc before it
        self.undos: list[Step] = []  # one per edit, whichever file it was in
        self.changed: tuple[str, Text] | None = None  # section and label of the last setting changed, until a save
        self.floor = 0  # how many undos there were when the form opened, u in it stops there
        self.redos = []
        # redos and how many it had when the form opened, Ctrl-R stops there. Another list since then means
        # everything in it was undone in the form
        self.ceiling: tuple[list[Undone], int] = self.redos, 0
        self.stores = {}
        self.warned: set[str] = set()  # paths of generated files they want to edit anyway
        self.locks, self.files = {}, {}
        self.stamps = {}
        self.as_read = {}
        self.rows: list[Row] = []  # every host of ours and the included files, in file order and unfiltered
        self.focus: Row | None = None  # selected in the list, refresh_rows keeps it current
        self.painting: Callable[[], None] | None = None  # paint of the layer whose menu is drawing right now
        self.problems: list[Problem] = []  # ones the user chose to keep
        self.hidden = unsupported(FIELDS)  # keys of options this ssh doesn't have, so the form has no row for them
        self.marks = set()
        self.asked: set[str] = set()  # options without a row that mistakes() already had ssh look at
        self.old: set[str] = set()  # and the ones it complained about
        self.rejects = 0  # how many of mistakes() are ssh's
        self.counted: tuple[list[Row] | None, int, int] = None, 0, 0  # rows they're for, broken, worth a look
        self.refresh_rows()
        self.vetted, self.agreed = vetted, agreed
        curses.raw()  # ctrl-c arrives as a key, and ssh still gets the real thing
        signal.signal(signal.SIGTSTP, self.suspend)
        self.cursor(0)
        self.layers: list[Layer] = []  # bottom one first, the last one gets the keys
        self.full = True  # repaint from scratch next time
        self.caret: tuple[int, int] | None = None  # row and column of the text cursor, None hides it
        self.anchor = 0  # row selected in the topmost list painted so far
        self.bottom = 0  # last row of the newest popup
        self.region = (1, 1)  # first row and how many popups can use without covering the help
        # attributes for put()
        self.accent = self.warn = self.good = self.bad = curses.A_BOLD
        self.dim = curses.A_DIM
        if curses.has_colors():
            curses.use_default_colors()  # or curses paints everything white on black
        if curses.has_colors() and not os.environ.get("NO_COLOR"):
            # the terminal's own palette, so it fits whatever theme they run
            # yellow on white is nearly invisible. Few terminals set this, the rest keep yellow
            light = os.environ.get("COLORFGBG", "").rpartition(";")[2] in ("7", "15")
            names = (curses.COLOR_CYAN, curses.COLOR_MAGENTA if light else curses.COLOR_YELLOW,
                     curses.COLOR_GREEN, curses.COLOR_RED)
            for n, color in enumerate(names, 1):
                curses.init_pair(n, color, -1)
            self.accent, self.warn, self.good, self.bad = (curses.color_pair(n) for n in range(1, 5))
            self.accent |= curses.A_BOLD
        # what boxes are made of: lines across and down, corners from the top left to the bottom right
        try:
            "\u2500".encode(self.scr.encoding)
            self.h, self.v, self.corners = "\u2500", "\u2502", "\u250c\u2510\u2514\u2518"
        except UnicodeEncodeError:
            self.h, self.v, self.corners = "-", "|", "++++"

    @property
    def main(self) -> Document:
        """The config itself. doc is another one while a form edits an included file."""
        return self.away[0] if self.away else self.doc

    @property
    def config(self) -> Store:
        """The store of the config itself."""
        return self.away[1] if self.away else self.store

    @property
    def agreed(self) -> bool | None:
        """May ssh run the commands in Match exec? None if nobody asked, see validate().

        They said yes to the commands there were. So look again every time, somebody may have added one since.
        """
        if self.said_yes and self.vetted is not None:
            docs = [self.main] + [s.doc for s in load_includes(self.main, os.path.join(ssh_home(), ".ssh"), self.peek)[0]]
            if command_lines(docs) - self.vetted:
                self.said_yes = None
        return self.said_yes

    @agreed.setter
    def agreed(self, answer: bool | None) -> None:
        """A yes is for what's in the files right now, the first time."""
        self.said_yes = answer
        if answer and self.vetted is None:
            self.vetted = command_lines([self.main] + [s.doc for s in self.sources])

    def peek(self, path: str) -> Document:
        """An included file as ssh gets to see it now: with our edits, or else from the disk. Doesn't hold on to it."""
        store = self.stores.get(path)
        return self.files[path] if store and store.modified(self.files[path]) else read_document(path)

    def open_files(self) -> list[tuple[Store, Document]]:
        """Every file that can have edits, the config first."""
        return [(self.config, self.main)] + [(s, self.files[path]) for path, s in self.stores.items()]

    def modified(self) -> bool:
        """Whether any file has unsaved edits."""
        return any(s.modified(d) for s, d in self.open_files())

    @contextmanager
    def editing(self, doc: Document) -> Iterator[None]:
        """In here doc and store are that file's, so everything that makes edits goes there. open_file() it first."""
        before, main = (self.doc, self.store, self.away), (self.main, self.config)
        if doc is main[0]:
            self.doc, self.store, self.away = *main, None
        elif doc is not self.doc:
            self.doc, self.store = next((d, s) for s, d in self.open_files() if d is doc)
            self.away = main
        try:
            yield
        finally:
            self.doc, self.store, self.away = before

    def locked(self, doc: Document) -> str:
        """Why we can't edit a file, "" if we can."""
        if doc is self.main:
            return ""
        if id(doc) not in self.locks:
            self.locks[id(doc)] = self.why_locked(doc)
        return self.locks[id(doc)]

    def file_name(self, doc: Document) -> str:
        """What to call a file on screen."""
        return tilde(self.config.target if doc is self.main else
                     next((s.path for s in self.sources if s.doc is doc), ""))

    def why_locked(self, doc: Document) -> str:
        """locked(), looked up fresh."""
        path = next((p for p, d in self.files.items() if d is doc), "")
        if not path or not any(s.doc is doc and s.listed for s in self.sources):
            return SSH_ONLY_READS
        if not self.reading().reads(doc):
            return MATCH_BLOCK_INCLUDES
        folder, name = os.path.split(path)
        try:
            for source in self.sources:
                if source.doc is doc:
                    root_check(source.path)
            if os.stat(path).st_uid != os.geteuid():
                return IT_BELONGS_TO_ANOTHER_USER_2
        except OSError as e:
            return f"{e.strerror}"
        if not os.access(path, os.W_OK) or not os.access(folder, os.W_OK | os.X_OK):
            return YOU_CANT_WRITE_THERE
        # our own files next to it start with a dot, and those would turn into live config
        # what they're called, see Store. The x's stand for mkstemp's eight letters
        ours = [f".{name}.sshcfg-x", f".{name}.sshcfg.lock", f".{name}.sshcfg-xxxxxxxx.tmp", f".{name}.sshcfg.base-xxxxxxxx.tmp"]
        for arg in self.reading().args:
            pattern = os.path.join(ssh_home(), ".ssh", os.path.expanduser(arg))
            where, last = os.path.split(pattern)
            if last[:1] == "." and set(last) & set("*?[") and any(fnmatch.fnmatchcase(o, last) for o in ours) \
                    and fnmatch.fnmatchcase(folder, os.path.realpath(where)):
                return SSH_WOULD_READ_SSHCFGS_OWN.format(arg=arg)
        return ""

    def other_names(self) -> set[str]:
        """The hosts from all files but the one being edited."""
        return listed_names(self.sources, self.doc, self.main)

    def lone_names(self) -> set[str]:
        """The ones of those that make a Host a b here shared settings, see lone_names()."""
        return lone_names(self.sources, self.doc, self.main)

    def ledger(self, new: Document | None = None) -> Ledger:
        """What everybody gets now, or with new in place of the file being edited."""
        return ledger_of(self.main, self.sources, self.doc, new)

    def follow_names(self, change: Callable[[], object], new: dict[str, list[str]]) -> None:
        """follow_names() for the file being edited, and then for the lines in others that share settings by name."""
        follow_names(self.doc, self.sources, change, new, self.main)
        for d in self.naming(new):
            if any(o is d for _, o in self.open_files()):
                follow_names(d, self.sources, lambda: None, new, self.main)

    def naming(self, names: Mapping[str, list[str]]) -> list[Document]:
        """Other files with lines that share settings between any of these hosts, or that leave one out.

        names is as for follow_names().
        """
        return [d for d in self.other_files() if any(len(b.patterns) > 1 and set(names) & set(b.patterns) for b in d.blocks()) and any(
            set(names) & set(b.patterns) for b in name_lists(d.blocks(), lone_names(self.sources, d, self.main)))
            or not self.locked(d) and shut_out(d, names)]

    def other_files(self) -> list[Document]:
        """Every file in the list but the one being edited."""
        docs = {id(d): d for d in [self.main] + [s.doc for s in self.sources if s.listed]}
        return [d for d in docs.values() if d is not self.doc]

    def far_jumpers(self, alias: str) -> list[tuple[Document, Block]]:
        """Blocks in other files that jump through a host of this one. Empty if another file has a host by that name."""
        if alias in self.other_names():
            return []
        return [(d, b) for d in self.other_files() for b in jumpers(d, alias)]

    def in_file(self, doc: Document, work: Callable[[], object]) -> None:
        """Do something that edits a file, if it can be edited."""
        if self.open_file(doc):
            with self.editing(doc):
                work()
            if not self.away:
                self.close_idle()

    def set_on(self, row: Row, options: dict[str, list[str]]) -> bool:
        """set_all() for a host in whichever file."""
        if not self.open_file(row.doc):
            return False
        with self.editing(row.doc):
            return self.set_all(row.block.index, options, row.alias)

    def note_files(self) -> None:
        """Before the working copies get written: say which files belong together."""
        if not self.session:
            self.session = Session(self.config.wanted)
        self.session.note({s.copy: s.target for s, d in self.open_files() if s.modified(d)})

    def put_back(self, others: Iterable[tuple[Document, list[Line]]]) -> None:
        """Give files these lines, in their working copies too."""
        for doc, lines in others:
            doc.lines[:] = lines
            with suppress(OSError):  # only the copy, and save() writes it again
                next(s for s, d in self.open_files() if d is doc).write(doc)

    def open_file(self, doc: Document, ask: bool = True) -> bool:
        """Get ready to edit a file. False, with the reason on screen, if that can't be.

        Without ask it's fine that another program writes it, they've been through that.
        """
        if any(d is doc for _, d in self.open_files()):
            return True
        path = next((p for p, d in self.files.items() if d is doc), "")
        if not path:
            self.message(THAT_FILE_JUST_CHANGED)
            return False
        why = self.locked(doc)
        if why:
            self.message(IS_READ_ONLY_HERE.format(path=tilde(path), why=why))
            return False
        if ask and path not in self.warned and _GENERATED.search(doc.top_comment()) and self.confirm(
                EDIT_PATH.format(path=tilde(path)), [ITS_FIRST_LINES_SAY],
                {"y": EDIT_IT, "n": CANCEL}) != "y":
            return False
        self.warned.add(path)
        try:
            store = Store(self.link_to(path), self.config.wanted)
        except OSError as e:
            self.message(CANT_EDIT.format(path=tilde(path), strerror=e.strerror))
            return False
        if store.original != doc.to_bytes():
            store.close()
            self.refresh_rows()
            self.message(JUST_CHANGED_ON_DISK.format(path=tilde(path)))
            return False
        self.stores[path] = store
        self.as_saved[id(doc)] = list(doc.lines)
        return True

    def link_to(self, path: str) -> str:
        """An included file the way the config names it, which can be a link. path is the real one."""
        doc = self.files.get(path)
        return next((s.path for s in self.sources if s.doc is doc and s.path != path
                     and (os.path.realpath(s.path) == path or os.path.realpath(s.path).lower() != path.lower())), path)  # not another spelling

    def close_idle(self) -> None:
        """Let go of files without edits, not even undone ones, so they follow the disk again."""
        steps = self.undos + [u.change for u in self.redos]
        used = {id(d) for c in steps for d in [c.doc] + [o for o, _ in c.others]}
        for path, store in list(self.stores.items()):
            if id(self.files[path]) not in used and not store.modified(self.files[path]):
                store.close()
                del self.stores[path]
                self.as_saved.pop(id(self.files[path]), None)

    def edited_files(self) -> dict[str, bytes]:
        """The included files with unsaved edits, by real path."""
        return {path: self.files[path].to_bytes() for path, s in self.stores.items() if s.modified(self.files[path])}

    @contextmanager
    def whole(self, data: bytes | None = None, new: Document | None = None) -> Iterator[tuple[str, Callable[[str], str]]]:
        """A config that ssh can check, with the edits in all the files. Gone after this.

        Its path, and what puts the real paths back into ssh's messages. data is what to use for the config itself, None
        for what's in it now. new is another version of the file being edited. NotChecked if there's no way to make one, OSError if we can't write it.
        """
        edited = self.edited_files()
        if new and self.doc is self.main:
            data = new.to_bytes()
        elif new:
            edited[next(p for p, d in self.files.items() if d is self.doc)] = new.to_bytes()
        if data is None and (self.config.behind or self.config.resting):
            data = self.main.to_bytes()
        if not edited and data is None:
            try:
                yield self.config.copy, lambda text: text
            finally:
                self.config.relock()
            return
        folder = ""
        try:
            if edited:
                try:
                    folder = scratch_dir()
                except OSError as e:
                    raise NotChecked(CANT_WRITE_TO_TEMPORARY_FOLDER.format(strerror=e.strerror)) from None
                doc = self.main if data is None else Document.from_bytes(data)
                try:
                    main, stands = stand_in(doc, edited, os.path.join(ssh_home(), ".ssh"), folder)
                except _BadInclude as e:
                    raise NotChecked(CANT_FOLLOW_INCLUDE.format(errors=e)) from None
                path = self.config._temp(main.to_bytes(), folder)
            else:
                assert data is not None
                path, stands = self.config._temp(data, os.path.dirname(self.config.copy)), {}

            def real(text: str) -> str:
                """Put the real paths back."""
                for name, stand in stands.items():
                    text = text.replace(name, stand)
                return text
            try:
                yield path, real
            except NotChecked as e:
                raise NotChecked(real(str(e))) from None
            finally:
                with suppress(OSError):
                    os.unlink(path)
        finally:
            if folder:
                shutil.rmtree(folder, ignore_errors=True)

    def follow_links(self) -> bool:
        """Go along with the links to our files, somebody can point them elsewhere. True if one did."""
        moved, self.linked = self.config.follow(), time.monotonic()
        for path, store in list(self.stores.items()):
            if not store.follow():
                continue
            moved = True
            if store.target not in self.stores:  # else it's one we have already, and saving compares
                self.stores = {store.target if s is store else p: s for p, s in self.stores.items()}
                self.files[store.target] = self.files.pop(path)
        if moved:
            self.note_files()
        return moved

    def refresh_rows(self) -> None:
        """Read the includes and work out the rows again, after any change to doc.lines. Keeps focus and marks."""
        self.follow_links()
        self.sources: list[Source]
        self.sources, self.unread, _ = load_includes(self.main, os.path.join(ssh_home(), ".ssh"), self.read_file)
        self.matched = self.matching()
        old, self.rows = self.rows, host_rows(self.main, self.sources)
        self.locks = {}
        if self.focus:
            self.focus = self.follow(self.focus, old)
        if self.marks:
            self.follow_marks(old)

    def matching(self) -> list[list[str]]:
        """The files every Include stands for right now, to see when there's a new one."""
        out = []
        for d in {id(d): d for d in [self.main] + [s.doc for s in self.sources]}.values():
            for arg in (a for ln in d.lines if ln.key == "include" for a in split_args(ln.value)):
                with suppress(_BadInclude):
                    out.append([f for f in included_files(arg, os.path.join(ssh_home(), ".ssh")) or []
                                if os.path.isfile(f) and os.access(f, os.R_OK)])
        return out

    def read_file(self, path: str) -> Document:
        """An included file for load_includes(). The same Document as last time unless it changed on disk.

        Forms hold on to theirs, and an edit in one file reads all the others again. Only what's new gets parsed.
        """
        if path in self.stores:
            self.as_read.pop(path, None)  # ours to change now, so not what we read anymore
            return self.files[path]
        self.stamps[path] = self.stamp_of(path)
        with open(path, "rb") as f:
            data = f.read()
        old = self.files.get(path)
        # the stamp can't spare us the read, two writes within a tick of the clock look the same. Parsing is the slow part
        if old and self.as_read.get(path) == data:
            return old
        new, self.as_read[path] = Document.from_bytes(data), data
        if not old or [ln.raw for ln in old.lines] != [ln.raw for ln in new.lines]:
            self.files[path] = old = new
        return old

    def near(self, doc: Document, block: Block, alias: str | None) -> list[Block]:
        """The blocks that decide what block's options do for alias, with the ones from other files. See Order.near().

        doc is the file block is in. Just block if ssh only gets to that file for some hosts.
        """
        return self.reading().near(doc, block, alias) or [block]

    def reading(self) -> Order:
        """The order ssh reads all files in, as they are now."""
        now = [self.main.lines[:], *(s.doc.lines[:] for s in self.sources)]
        if not self.order or self.order[0] != now:
            self.order = now, Order(self.main, self.config.target, self.sources)
        return self.order[1]

    def setting_from(self, index: Index, key: str, alias: str | None) -> list[str]:
        """What a form's block gets for an option from elsewhere, see inherited()."""
        block = self.block(self.doc, index)
        return inherited(self.doc, block, key, alias, self.near(self.doc, block, alias))[0]

    def follow(self, row: Row, old: list[Row]) -> Row | None:
        """Find row again after an edit. None if it's gone. old is what rows was before."""
        ours = [r for r in self.rows if r.source == row.source]
        named = [r for r in ours if r.label == row.label]
        for r in named:
            if r.block.header is row.block.header:
                return r
        for r in named:
            if r.block.index == row.block.index:
                return r
        # a line that wasn't there and has our name, while ours is gone: the file changed on disk, or a name went to
        # another block. The index says nothing then, go by the name and the place among the new ones of that name
        was, now = ({id(r.block.header) for r in rows if r.source == row.source} for rows in (old, self.rows))
        fresh = [r for r in named if id(r.block.header) not in was]
        if fresh:
            lost = [r.block.index for r in old if r.source == row.source and r.label == row.label and id(r.block.header) not in now]
            return fresh[min(lost.index(row.block.index) if row.block.index in lost else 0, len(fresh) - 1)]
        if named and row.source:  # it changed on disk, so nothing in it is the same line
            return named[0]

        def count(rows: list[Row]) -> int:
            return len({r.block.index for r in rows if r.source == row.source})
        if count(old) != count(self.rows):
            return None  # blocks moved, the index means nothing now
        # renamed, so go by its place among the block's aliases
        before = [r.label for r in old if r.block is row.block]
        after = [r for r in ours if r.block.index == row.block.index]
        nth = before.index(row.label) if row.label in before else 0
        return after[min(nth, len(after) - 1)] if after else None

    def message(self, text: str, good: bool = False, bad: bool = False) -> None:
        """Say something at the bottom until the next key.

        good: it's done. bad: it failed or won't work. Neither: a heads-up.
        """
        self.note, self.note_good, self.note_bad = text, good, bad

    # widgets

    def cursor(self, how: int) -> None:
        """0 hides it, 1 shows it. Some terminals can't, never mind then."""
        try:
            curses.curs_set(how)
        except curses.error:
            pass

    def charset(self) -> str:
        """What the keyboard sends. With LC_ALL=C that's still UTF-8 nearly everywhere, and dropping what isn't ASCII
        would change names without a word."""
        return "utf-8" if codecs.lookup(self.scr.encoding).name == "ascii" else self.scr.encoding

    def char(self) -> Press:
        """get_wch(), but a byte that isn't text can't swallow the keys behind it. "" for one of those."""
        key = self.scr.getch()
        if key == -1:
            raise curses.error(NO_INPUT)
        if key > 255:
            return key
        if key < 128:
            return chr(key)
        decoder = codecs.getincrementaldecoder(self.charset())()
        try:
            text = decoder.decode(bytes([key]))
            self.scr.timeout(100)  # the rest of it comes right behind, or not at all
            while not text:
                key = self.scr.getch()
                if key == -1:
                    return ""
                if key > 255:
                    curses.ungetch(key)
                    return ""
                try:
                    text = decoder.decode(bytes([key]))
                except UnicodeDecodeError:
                    curses.ungetch(key)  # the start of something else
                    return ""
            return spaced(text)
        except UnicodeDecodeError:
            return ""
        finally:
            self.scr.timeout(-1)

    def key(self) -> Press:
        """Wait for the next key and make sense of what curses doesn't.

        A paste comes back as one string with pasting set, KEY_RESIZE means just repaint, "" is nothing we know.
        Ctrl-C ends up in quit(), so this can raise SystemExit.
        """
        try:
            tick = TEST_TICK if self.pulse else SIZE_TICK
            while True:
                if self.pulse:
                    self.due = self.pulse() or self.due
                # keys go first, or a busy pulse would never let one through
                self.scr.timeout(0 if self.due else tick)
                asked = time.monotonic()
                try:
                    key = self.char()
                    break
                except curses.error:
                    if self.due:
                        self.due = False
                        return ""
                    if time.monotonic() - asked < tick / 2000:  # too soon, so that's no timeout
                        raise
                    if self.outgrown():
                        return curses.KEY_RESIZE
                finally:
                    self.scr.timeout(-1)
        except curses.error:
            # interrupted, or the terminal is gone for good
            self.errors += 1
            if self.errors > 50:
                raise SystemExit(1)
            return curses.KEY_RESIZE
        self.errors = 0
        if key == CTRL_C:
            if self.quitting:
                return ESC
            if self.quit():
                raise SystemExit(0)
            return curses.KEY_RESIZE
        if key == ESC:
            return self.escape()
        if key == curses.KEY_MOUSE:  # a curses that knows how these start, but not what to do with the rest
            return self.code("<") if (curses.tigetstr("kmous") or b"").endswith(b"<") else self.old_click()
        if key == "[" and time.monotonic() < self.split:
            return self.code()
        if key == "O" and time.monotonic() < self.split:  # arrows come like this too. But it's also a letter they can type
            byte = self.byte(0.2)
            if byte is not None and "A" <= chr(byte) <= "Z":  # F1 or Home if it's no arrow
                return {**ARROWS, **CODES}.get(chr(byte), "")
            if byte is not None:
                curses.ungetch(byte)
        if isinstance(key, str):
            self.split = 0.0
        return key

    def drain(self) -> None:
        """Forget what was typed while something else had the terminal.

        Waits for a quiet moment. A terminal can still be answering what a server asked, and the second half of that
        would run as commands.
        """
        end = time.monotonic() + 1
        curses.flushinp()
        self.scr.timeout(100)
        while time.monotonic() < end and self.scr.getch() != -1:
            pass
        self.scr.timeout(-1)

    def escape(self) -> Press:
        """Read what's behind an Esc curses didn't recognize, or its letters would run as commands."""
        try:
            self.scr.timeout(0)
            key = self.char()
            if isinstance(key, int) or not key.isprintable():
                curses.ungetch(key if isinstance(key, int) else ord(key))
                key = ESC
        except curses.error:
            key = ESC
        finally:
            self.scr.timeout(-1)
        if key == ESC:
            # can't hold Esc back to see if a slow line cut a code in two, so remember it
            self.split = time.monotonic() + 2
            return ESC
        if key == "[":
            return self.code()
        if key in tuple("]P_^X"):
            # the terminal answering something a server asked, late. The text can be the server's too
            last = 0
            while True:
                byte = self.byte(0.5)
                if byte in (None, 7) or (last, byte) == (27, ord("\\")):
                    return ""
                last = byte
        # alt and a letter is nothing we use
        if key != "O":
            return ""
        end = self.byte(0.5)
        if end is not None and not "A" <= chr(end) <= "Z":
            curses.ungetch(end)
        return {**ARROWS, **CODES}.get(chr(end or 0), "")

    def old_click(self) -> Press:
        """The three bytes of a click from a terminal that only has the old way to say it."""
        button, x, y = (self.byte(0.5) for _ in range(3))
        if button is not None and x is not None and y is not None:
            self.noticed(button - 32, x - 33, y - 33, button & 3 == 3)
        return ""

    def noticed(self, button: int, x: int, y: int, up: bool) -> None:
        """Note down what the mouse did, if it's something we use. That's the left button and the wheel, with no key held.

        The old way doesn't say which button they let go of, it sends 3 for any.
        """
        self.moused = time.monotonic()
        what: str | int | None = {64: WHEEL_UP, 65: WHEEL_DOWN}.get(button) or ("up" if up and button in (0, 3) else "down" if button == 0 else None)
        self.event = (what, y, x) if what and self.mouse else None

    def code(self, code: str = "") -> Press:
        """The rest of an ESC [ code. Patient, since it may be the start of a paste. code is what we have of it."""
        while not code or not "@" <= code[-1] <= "~":
            byte = self.byte(PASTE_WAIT)
            if byte is None:
                return ""
            if byte < 32:  # not a code after all
                curses.ungetch(byte)
                return ""
            code += chr(byte)
        if code == "[":
            # F1 to F5 on the Linux console are ESC [ [ A to E, the letter belongs to it
            last = self.byte(0.5)
            if last is not None and last < 32:
                curses.ungetch(last)
            return ""
        click = re.fullmatch(r"<(\d{1,5});(\d{1,5});(\d{1,5})([Mm])", code)
        if click:
            self.noticed(int(click[1]), int(click[2]) - 1, int(click[3]) - 1, click[4] == "m")
            return ""
        if code == "M":
            return self.old_click()
        return self.paste() if code == "200~" else {**ARROWS, **CODES}.get(code, "")

    def byte(self, wait: float) -> int | None:
        """Next byte of a code or paste, None after wait seconds without one."""
        # not get_wch, it swallows the end marker along with broken utf-8
        end = time.monotonic() + wait
        try:
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.scr.timeout(int(left * 1000) + 1)
                key = self.scr.getch()
                if 0 <= key < 256:
                    self.errors = 0
                    return key
                self.resized = self.resized or key == curses.KEY_RESIZE
                if key == -1:  # timed out, a signal, or the terminal is gone
                    self.errors += 1
                    if self.errors > 50:
                        raise SystemExit(1)
        finally:
            self.scr.timeout(-1)

    def paste(self) -> Press:
        """The first line of pasted text. No field takes more, and the rest isn't commands."""
        data, end = bytearray(), b"\x1b[201~"
        while not data.endswith(end):
            start = time.monotonic()
            byte = self.byte(PASTE_WAIT)
            # a ctrl-c with nothing around it is the user, any other came with the text
            alone = byte == ord(CTRL_C) and time.monotonic() - start > 0.1
            after = self.byte(0.1) if alone else None
            if byte is None or (alone and after is None):
                self.message(PASTE_NEVER_FINISHED)
                return curses.KEY_RESIZE  # repaints and keeps the message up
            data.append(byte)
            if after is not None:
                data.append(after)
        self.pasting = True
        text = data[:-len(end)].decode(self.charset(), "ignore")
        text = re.sub(r"\\(\r\n?|\n)", " ", text)  # a command over several lines
        line = next((ln for ln in text.splitlines() if ln.strip()), "")
        return "".join(c for c in spaced(line.replace("\t", " ")).strip() if c.isprintable())

    def reports(self, on: bool) -> None:
        """Ask the terminal to mark pastes, so paste() can tell them from typing, and to send clicks. Off again before ssh
        gets it."""
        os.write(1, b"\x1b[?2004h" if on else b"\x1b[?2004l")
        wanted = on and self.wants_mouse()
        if wanted or self.mouse:
            os.write(1, MOUSE_ON if wanted else MOUSE_OFF)
        if self.mouse and not on:
            waiting = True
            with suppress(OSError, ValueError):
                waiting = bool(select.select([0], [], [], 0)[0])
            if waiting or time.monotonic() - self.moused < 1:
                # ssh would take a click for typing. There's no telling what's waiting without reading it, so all of it goes
                time.sleep(0.1)  # one more can be on its way
                curses.flushinp()
        self.mouse = wanted

    def setting(self, key: str) -> bool | str:
        """One of theirs for sshcfg itself, see Settings."""
        return self.recent.settings.get(key) if self.recent else Settings.CHOICES[key][0]

    def wants_mouse(self) -> bool:
        """Whether they want clicks to come to us."""
        return not self.no_mouse and bool(self.setting("mouse"))

    @contextmanager
    def unfinished(self) -> Iterator[None]:
        """In here a form can set halfway, to what would be lost if they quit now."""
        try:
            yield
        finally:
            self.halfway = ""

    @contextmanager
    def layer(self, caption: str = "", help: str | Sequence[Text] = "") -> Iterator[Layer]:
        """Put a layer on top for as long as the with block runs. Anything still above it goes too.

        caption and help are as for Layer.
        """
        layer = Layer(caption, help)
        self.layers.append(layer)
        try:
            yield layer
        finally:
            del self.layers[self.layers.index(layer):]

    def roomy(self) -> bool:
        """Whether the window is big enough to paint in. Layers count on that."""
        h, w = self.scr.getmaxyx()
        return h >= 10 and w >= 60

    def ask(self, typing: bool = False) -> Press | None:
        """Paint every layer and read a key. None if it wasn't one to act on.

        Only typing gets pastes, the others see "". After a resize or Ctrl-L full is set.
        """
        if self.full:
            self.scr.clear()
            self.full = False
        self.scr.erase()
        self.caret, self.event, self.doubled = None, None, False
        before, self.spots = self.spots, []
        # too small to show what a key would do, so don't let it do anything
        ok = self.roomy()
        if ok:
            for layer in list(self.layers):
                self.spots = []  # only the top one's count
                layer.paint()
        else:
            self.put(0, SMALL)
            if self.quitting:  # its question can't show
                self.put(1, SMALL_AND_UNSAVED)
        self.cursor(1 if self.caret else 0)
        if self.caret:
            self.scr.move(*self.caret)
        with suppress(OSError, ValueError):
            # until none are left, they may all be from before
            self.stale = (self.stale or self.spots != before) and bool(select.select([0], [], [], 0)[0])
        self.scr.refresh()
        self.pasting = False
        if self.outgrown():
            return None
        key = self.key()
        if self.resized:
            self.resized = False
            curses.ungetch(curses.KEY_RESIZE)
        if self.pasting and not typing:  # nowhere to put it, and it must not run as commands
            key = ""
        if self.event and key == "":
            return self.point(*self.event) if ok else None
        if key != "":
            self.let_go()
        self.full = key in (curses.KEY_RESIZE, CTRL_L)
        return key if ok and not self.full else None

    def let_go(self) -> None:
        """Forget half a double click and a button that's down. Something else happened, so it's not the same row anymore."""
        self.clicked, self.armed = (0.0, 0, 0, None), None

    def point(self, what: str | int, y: int, x: int) -> Press | None:
        """The key that something the mouse did stands for, None for nothing.

        A row in a list or a place in a text is a CLICK, with where in picked. Anything that acts waits until they let go of
        the button: that's when the terminal is done talking, and ssh may be next.
        """
        if isinstance(what, int):
            self.let_go()
            return what if self.setting("wheel") else None
        if what == "up":
            armed, self.armed = self.armed, None
            if armed and armed[1] == y and armed[2] <= x < armed[3]:
                self.doubled = self.clicked[3] is not None
                self.clicked = 0.0, 0, 0, None
                return armed[0]
            return None
        now, (last, was_y, was_x, layer) = time.monotonic(), self.clicked
        self.armed = None
        if now - last < DOUBLE_CLICK and y == was_y and abs(x - was_x) < 2:
            # the list may have scrolled under it, that's still the row they clicked. And on anything else the second one
            # would land on what the first one opened
            if layer is self.layers[-1]:
                self.armed = "\n", y, x - 1, x + 2
            return None
        self.clicked = now, y, x, None
        spot = next((s for s in self.spots if s[0] == y and s[1] <= x < s[2]), None)
        if not spot or self.stale:
            return None
        target = spot[3]
        if isinstance(target, str):
            self.armed = target, y, spot[1], spot[2]
            return None
        self.clicked = now, y, x, self.layers[-1] if target >= 0 else None
        self.picked = target, x - spot[1]
        return CLICK

    def outgrown(self) -> bool:
        """Whether the window got another size while we painted. curses only tells us with the next key then."""
        try:
            w, h = os.get_terminal_size(1)
        except OSError:
            return False
        if not w or not h or (h, w) == self.scr.getmaxyx():  # some serial lines say 0
            return False
        curses.resizeterm(h, w)
        self.full = True
        return True

    def put(self, y: int, text: Text, attr: int = 0, x: int = 0, width: int | None = None) -> int:
        """Write text at y, x, cut off at width or the edge of the screen. Returns the column after the text.

        attr goes on top of what the pieces have. Safe with any text, and off screen it does nothing.
        """
        h, w = self.scr.getmaxyx()
        end = min(w - 1, w if width is None else x + width)
        for part, own in [(text, 0)] if isinstance(text, str) else text:
            part = fit(part, end - x)
            try:
                part.encode(self.scr.encoding)
            except UnicodeEncodeError:
                part = "".join(c if c.isascii() else "?" * cells(c) for c in part)
            try:
                self.scr.addstr(y, x, part, attr | own)
            except curses.error:
                pass
            x += cells(part)
        return x

    def bar(self, y: int, item: Item, x: int, width: int, selected: bool) -> None:
        """A list row. The selected one is a solid bar, colors in it would be noise. x and width are the list's."""
        width -= 2  # scroll marks go in the last column, after a gap
        text, tail = cut(item.text, width - 2), cut(item.tail, width)
        if sum(cells(clean(t)) for t, _ in text + tail) > width - 2:
            # the value matters more than the details, but never lose that something's wrong
            tail = cut([(t, attr) for t, attr in item.tail if not isinstance(t, Detail)] if isinstance(item.tail, list) else item.tail, width)
            serious = [(t, attr) for t, attr in tail if attr in (self.bad, self.warn)]
            whole, *sizes = (sum(cells(clean(t)) for t, _ in part) for part in (cut(item.text, 9999), serious, tail))
            if whole + sizes[0] <= width - 2 < whole + sizes[1]:
                tail = serious  # then the value fits
            text = cut(item.text, width - 2 - sum(cells(t) for t, _ in tail))
        text = text + tail
        if selected:
            self.put(y, pad("> " + "".join(clean(t) for t, _ in text), width), curses.A_REVERSE, x, width)
        else:
            self.put(y, text, 0, x + 2, width - 2)
        if item.mark:
            self.put(y, item.mark, self.accent, x - 1, 1)

    def hints(self, footer: str, width: int) -> list[Text]:
        """Turns "Enter select  Esc back" into rows with the keys standing out. Two spaces go between hints."""
        def split(width: int) -> list[list[tuple[str, int]]]:
            """Lay the hints out for a width, as rows of pieces. A key and what it does stay together."""
            rows: list[list[tuple[str, int]]] = [[]]
            used = 0
            for hint in footer.split("  "):
                if used and used + len(hint) > width:
                    rows.append([])
                    used = 0
                key, _, what = hint.partition(" ")
                rows[-1] += [(key, self.accent), (f" {what}  ", self.dim)]
                used += len(hint) + 2
            return rows

        rows = split(width)
        # even lines, not one straggler. With a hint per row there's nothing left to even out
        while 1 < len(rows) < footer.count("  ") + 1 and len(split(width - 1)) == len(rows):
            width -= 1
        return list(split(width))

    def put_hints(self, y: int, line: Text, x: int, width: int | None = None) -> None:
        """Write a row from hints(), and note where a click presses which key."""
        self.put(y, line, 0, x, width)
        for (key, _), (what, _) in zip(line[::2], line[1::2]) if isinstance(line, list) else []:
            end = x + cells(key) + cells(what.rstrip())
            press = NAMED_KEYS.get(key) or (key if len(key) == 1 else chr(ord(key[5]) - 64) if re.fullmatch("Ctrl-[A-Z]", key) else "")
            if press:
                self.spots.append((y, x, end, press))
            x += cells(key) + cells(what)

    def flags(self, room: int, keep: int = 0) -> str:
        """What's up with the config, for the title row, in at most room cells. keep of those are for the title.

        A long file name gets cut for the title, down to a few letters. If it's still too much the first ones go: the last
        say whether it can be saved, and that's the one not to miss.
        """
        errors = len(self.problems)
        name = clean(os.path.basename(self.unread[0].path)) if self.unread else ""

        def said(name: str) -> list[str]:
            """Each thing to say, with name for the file we can't read."""
            return [t for t, on in (
                (NOT_CHECKED, not self.checked),
                (CHANGED_ON_DISK, self.outdated()),
                (CANT_READ_NAME.format(name=name), self.unread),
                (ERROR_CANT_SAVE.format(errors=errors, s='s' * (errors > 1)), errors),
                (UNSAVED_CHANGES, self.modified() and not errors)) if on]

        parts = said(name)
        over = cells(", ".join(parts)) - max(room - keep, 0)
        if over > 0 and cells(name) > 8:
            parts = said(fit(name, max(7, cells(name) - over - 1)) + "~")
        text = ", ".join(parts)
        while len(parts) > 1 and cells(text) > room:
            del parts[0]
            text = "~ " + ", ".join(parts)
        return text

    def frame(self, title: str, footer: str, sub: str = "", caption: str = "", help: str | Sequence[Text] = "",
              help_rows: int = 0) -> tuple[int, int]:
        """Draw the chrome around a full screen. Returns the body's first row and height.

        sub goes below the title. caption and help are for the selected item, at the bottom under any message.
        help_rows keeps that many rows for them, so the list doesn't jump when the next item has less to say.
        """
        self.scr.erase()
        h, w = self.scr.getmaxyx()
        x = self.put(0, SSHCFG, self.accent)
        # ? sits up here, so it never costs a line or falls off a full footer
        corner = len(HELP) if footer.endswith(HELP) else 0
        footer = footer[:len(footer) - corner]
        flags = self.flags(w - x - corner - 4, min(cells(clean(title)), 20) + 2)
        wide = cells(flags)
        self.put(0, cut(title, w - x - wide - corner - 6), 0, x + 2)
        self.put(0, flags, self.bad if self.problems else self.warn, max(x + 1, w - wide - corner - 2))
        if corner and self.layers[-1].paint == self.painting:
            self.put_hints(0, self.hints(HELP.strip(), w)[0], w - len(HELP))
        self.put(1, cut(sub, w - 3), self.dim, 1)

        foot = self.hints(footer, w - 3)
        if self.layers[-1].paint != self.painting:  # a popup has its own keys
            foot = [""] * len(foot)
        for i, line in enumerate(foot):
            self.put_hints(h - len(foot) + i, line, 1)

        top = next((ln for ln in reversed(self.layers) if ln.help), None)
        if top:
            caption, help = top.caption, top.help
        color = self.good if self.note_good else self.bad if self.note_bad else self.warn
        note = wrap(self.note, w - 3) if self.note else []
        most = max(4, h // 4)
        if len(note) > most:
            note[most - 1:] = [fit(note[most - 1], w - 4) + "~"]
        lines: list[tuple[Text, int]] = [(ln, color) for ln in note]
        notes = len(lines)
        lines += [(ln, 0) for ln in (wrap(help, w - 3) if isinstance(help, str) else [cut(line, w - 3) for line in help])]
        room = h - 3 - len(foot)
        # keep some list on short screens, but never drop a message
        rows = min(max(help_rows, len(lines)), max(room - 5, notes))
        if rows < 1:
            self.region = 1, room + 1
            return 2, room + 1
        if len(lines) > rows:
            gone = len(lines) - rows
            lines = lines[:rows]
            if isinstance(lines[-1][0], str) and rows > notes:
                lines[-1] = (fit(lines[-1][0], w - 7) + "...", 0)
            elif rows > notes + 1:
                lines[-1] = [(AND_GONE_MORE.format(gone=gone + 1), self.warn)], 0
        y = 2 + room - rows
        self.put(y, self.h * (w - 2), self.dim, 1)
        if caption:
            self.put(y, [(" ", 0)] + cut(caption, w - 10) + [(" ", 0)], self.dim, 3)
        for i, (line, attr) in enumerate(lines):
            self.put(y + 1 + i, line, attr, 1)
        self.region = 1, y - 1
        return 2, y - 2

    def box(self, title: str, rows: int, width: int, footer: str, near: bool = True) -> tuple[int, int, int, int]:
        """Draw an empty popup, near the row it's about if there's space.

        rows and width are what the inside wants, it can get less. near=False centers it.
        Returns the inside's first row, column, height and width.
        """
        h, w = self.scr.getmaxyx()
        width = min(w - 6, max(width, 40, len(footer), cells(clean(title)) + 2))
        foot = self.hints(footer, width)
        first, room = self.region
        room = max(room, len(foot) + 3)
        if near and self.anchor:
            # rather scroll than cover the row, unless that leaves next to nothing
            below, above = first + room - self.anchor - 1, self.anchor - first
            side = below if below >= min(above, rows + len(foot) + 2) else above
            if side - 2 - len(foot) >= min(rows, 3):
                room = side
        rows = max(1, min(rows, room - 2 - len(foot)))
        height = rows + len(foot) + 2
        if height < room:
            foot.insert(0, "")
            height += 1
        first, room = self.region
        y, x = first + max(0, room - height) // 2, (w - width - 4) // 2
        if near and self.anchor:
            x = min(LABEL + 1, w - width - 5)  # lines up with the form's values
        if self.anchor and (near or y <= self.anchor < y + height):
            if self.anchor + 1 + height <= first + room:
                y = self.anchor + 1
            elif self.anchor - height >= first:
                y = self.anchor - height
        a, b, c, d = list(self.corners)
        for i in range(y, y + height):  # half a wide character shifts the rest of the line
            under = self.scr.instr(i, 0).decode(self.scr.encoding, "replace")
            for edge in (x, x + width + 4):
                if cells(fit(under, edge)) < edge:
                    self.put(i, "  ", 0, edge - 1)
        self.put(y, a + self.h * (width + 2) + b, self.accent, x)
        self.put(y, [(" ", 0)] + cut(title, width - 2) + [(" ", 0)], self.accent, x + 2)
        self.bottom = y + height - 1
        for i in range(1, height - 1):
            self.put(y + i, self.v, self.accent, x)
            self.put(y + i, " " * (width + 2), 0, x + 1)
            self.put(y + i, self.v, self.accent, x + width + 3)
        self.put(y + height - 1, c + self.h * (width + 2) + d, self.accent, x)
        for i, line in enumerate(foot):
            self.put_hints(y + 1 + rows + i, line, x + 2, width)
        return y + 1, x + 2, rows, width

    def menu(self, items: list[Item], paint: Paint, selected: int = 0, typing: bool = False,
             helps: bool = False, same: bool = False, letters: bool = False) -> tuple[int, Press]:
        """Move around until some other key is pressed. Returns the selection and that key.

        Uses the current layer. paint(item) draws what's around the list and says where the list goes.
        KEY_RESIZE as the key means the size or the config changed, so build the items again and come back.
        typing leaves letters to the caller instead of moving with them. helps is in popup(). Without items
        the selection is 0 and paint gets None. same means the rows are where they were, so a click can be halfway done.
        letters gives the caller capitals too, for where they start a search. Elsewhere they only get a word about Caps Lock,
        all but the K of the host list, see capital().
        """
        lines: list[tuple[int | None, Item | str]] = []  # what's on screen: items with their index, section titles
        where: list[int] = []  # the line each item is on
        heads = [0]  # first item of each section
        for i, item in enumerate(items):
            if item.head and (not i or item.head != items[i - 1].head):
                lines += ([(None, "")] if lines else []) + [(None, item.head)]
                heads.append(i)
            where.append(len(lines))
            lines.append((i, item))
        page = 1

        def draw() -> None:
            """The list, scrolled as little as it takes to show the selected row and one more."""
            nonlocal page
            self.painting = layer.paint
            y, x, page, width = paint(items[selected] if items else None)
            self.anchor = 0
            top = 0
            if items:
                # bring the section title along
                first = max(0, where[selected] - (selected in heads))
                top = layer.top
                top = scroll_top(first, min(top, max(0, len(lines) - page)), page)
                peek = min(where[selected] + (page > 2), len(lines) - 1)
                top = scroll_top(where[selected], scroll_top(peek, top, page), page)
                self.anchor = y + where[selected] - top
            layer.top = top
            for row, (i, text) in enumerate(lines[top:top + page]):
                if isinstance(text, str):
                    self.put(y + row, cut(text, width - 1), self.accent, x, width)
                else:
                    self.bar(y + row, text, x, width, i == selected)
                    self.spots.append((y + row, x, x + width, i or 0))
            if top + page < len(lines):
                self.put(y + page - 1, "v", self.dim, x + width - 1)
            if top:
                self.put(y, "^", self.dim, x + width - 1)

        layer = self.layers[-1]
        layer.paint = draw
        selected = max(0, min(selected, len(items) - 1))
        if not same:
            self.let_go()  # these can be other rows than last time
        while True:
            if helps:  # the screen below shows it, and that gets painted first
                layer.caption, layer.help = (items[selected].caption, items[selected].help) if items else ("", "")
            if self.news(typing) or (len(self.layers) == 1 and self.reread()):
                return selected, curses.KEY_RESIZE
            key, self.held = self.held or self.ask(typing), None
            if key is None:
                if self.full:  # let the caller lay it out for the new size
                    return selected, curses.KEY_RESIZE
                continue
            if key != "":  # nobody pressed anything, so they may still be reading it
                self.note = ""
            # before acting on a key that was about the old version
            if key != "q" and len(self.layers) == 1 and self.news(typing):
                return selected, curses.KEY_RESIZE
            if len(self.layers) == 1 and self.reread():
                self.held = key if key != CLICK else None  # host_list() drops it if the row it was for is gone
                return selected, curses.KEY_RESIZE
            moves = {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
                     curses.KEY_HOME: -len(items), curses.KEY_END: len(items), CTRL_N: 1, CTRL_P: -1,
                     WHEEL_UP: -WHEEL_ROWS, WHEEL_DOWN: WHEEL_ROWS, CLICK: self.picked[0] - selected}
            if not typing:
                half = max(1, page // 2)
                moves.update({"k": -1, "j": 1, "\x04": half, "\x15": -half, "\x06": page, "\x02": -page,
                              "\t": next((i for i in heads if i > selected), selected) - selected,
                              curses.KEY_BTAB: next((i for i in reversed(heads) if i < selected), 0) - selected})
            if not typing and not letters and self.capital(key):
                continue
            if key not in moves:
                return selected, key
            now = time.monotonic()
            self.steps = ((self.steps[0] if now - self.steps[1] < 1 else "") + str(key) if key in ("j", "k") else "", now)
            selected = max(0, min(selected + moves[key], len(items) - 1))

    def capital(self, key: Press | None) -> bool:
        """Say something about a capital that does nothing, or Caps Lock looks like we hang. False if it's another key."""
        if not (isinstance(key, str) and key.isascii() and key.isupper()) or key == "K" and len(self.layers) == 1:
            return False
        self.message(KEYS_ARE_SMALL_LETTERS)
        return True

    def popup(self, title: str, items: list[Item], footer: str, selected: int = 0, typing: bool = False,
              size: tuple[int, int] | None = None, helps: bool = False, letters: bool = False) -> tuple[int, Press]:
        """A menu in a box, over whatever is already up. size is width and rows, if not the items' own.

        Items in pieces need a size. letters is as in menu(), and so is what it returns.

        With helps the bottom of the screen explains the selected item.
        """
        width, rows = size or (max(cells(clean(i.text)) for i in items if isinstance(i.text, str)) + 4, len(items))
        return self.menu(items, lambda _: self.box(title, rows, width, footer), selected, typing, helps, letters=letters)

    def prompt(self, title: str, initial: str = "", caption: str = "",
               help: str | Sequence[Text] = "", live: Callable[[str], Text] | None = None) -> str | None:
        """One-line editor. None if the user backs out, and "" if they accept an empty line. Strips spaces.

        live says something about the text so far, shown below it.
        """
        text, at = initial, len(initial)
        most = 1  # rows live has needed so far, so the box doesn't jump

        seen = 0  # the first character on screen

        def draw() -> None:
            """The box, with text scrolled sideways so the caret is always in it."""
            nonlocal most, seen
            room = self.scr.getmaxyx()[1] - LABEL - 6  # so it lines up with the values
            says = live(text.strip()) if live else ""
            parts = [(says, 0)] if isinstance(says, str) else says
            told: list[Text] = [says]
            if sum(cells(clean(t)) for t, _ in parts) > min(80, room):
                told = [[(ln, parts[0][1])] for ln in wrap("".join(t for t, _ in parts), min(80, room))]
            most = max(most, len(told))
            y, x, rows, width = self.box(title, 1 + most if live else 1, min(80, room),
                                         ENTER_ACCEPT_CTRL_U_CLEAR)
            start = at
            while start and cells(clean(text[start - 1:at])) < width:
                start -= 1
            shown = fit(text[start:], width)
            self.put(y, shown + " " * (width - cells(shown)), curses.A_UNDERLINE, x, width)
            self.caret = y, x + cells(clean(text[start:at]))
            self.spots.append((y, x, x + width, -1))
            seen = start
            if live:
                for i, line in enumerate(told[:rows - 1]):
                    self.put(y + 1 + i, line, 0, x, width)

        with self.layer(caption, help) as layer:
            layer.paint = draw
            while True:
                key = self.ask(typing=True)
                if key is None:
                    continue
                if key in ENTER or key == ESC:
                    self.note = ""
                    return None if key == ESC else text.strip()
                if key in BACKSPACE:
                    if at:
                        text, at = text[:at - 1] + text[at:], at - 1
                elif key == curses.KEY_DC:
                    text = text[:at] + text[at + 1:]
                elif key == "\x15":
                    text, at = "", 0
                elif key == "\x17":
                    start = len(re.sub(r"\S*\s*$", "", text[:at]))
                    text, at = text[:start] + text[at:], start
                elif key == "\x0b":
                    text = text[:at]
                elif key == curses.KEY_LEFT:
                    at = max(0, at - 1)
                elif key == curses.KEY_RIGHT:
                    at = min(len(text), at + 1)
                elif key in (curses.KEY_HOME, "\x01"):
                    at = 0
                elif key in (curses.KEY_END, "\x05"):
                    at = len(text)
                elif key == CLICK:
                    at = next((n for n in range(seen, len(text)) if cells(clean(text[seen:n + 1])) > self.picked[1]), len(text))
                elif isinstance(key, str) and key.isprintable():
                    text, at = text[:at] + key + text[at:], at + len(key)

    def choose(self, title: str, options: list[str], current: int | None = None, caption: str = "",
               help: str = "", free: list[str] | None = None) -> int | None:
        """Pick one of the options, returns its index or None if they back out. / searches, and so does just typing.

        current is the one that counts now, it gets the dot. An option ending in ... leads to another question.
        With free they can also type something that isn't there: it goes in that list, and the index is one too high.
        """
        # the ... rows open something, they aren't values
        items = [Item(("    " if o.endswith("...") else "(*) " if i == current else "( ) ") + o)
                 for i, o in enumerate(options)]
        size = max(cells(clean(i.text)) for i in items if isinstance(i.text, str)) + 4, len(items)
        at, find, typing = current or 0, "", False
        was = at  # before the search
        lead = ""  # a j or k that starts find, or it only moved
        meant = ""  # find before we took that letter out
        typed_at = 0.0

        def starts(option: str, text: str) -> bool:
            """Whether text looks like the start of that option. An address has to match from its beginning, or
            10.0.0.1 would mean the host at 10.0.0.10."""
            name = option.partition("  ")[0]
            if re.fullmatch(r"\d+(\.\d+){3}", text) and re.match(r"\d", name[len(text):]):
                return False
            return name.lower().startswith(text.lower()) or not re.search("[.:@,]", text) and bool(
                re.search(r"(?<![^\W_])" + re.escape(text), name, re.I))

        def having(text: str) -> list[int]:
            """The options with all the words in it."""
            words = text.lower().split()
            return [i for i, o in enumerate(options) if all(w in o.lower() for w in words)]

        with self.layer(caption, help):
            while True:
                shown = having(find)
                rest = find[len(lead):] if lead and find.startswith(lead) else ""
                if rest and not shown and having(rest):  # so it did only move
                    shown = having(rest)
                    if free is None:  # with free it can still be the start of something new
                        meant, find, lead = find, rest, ""
                own = free is not None and typing and bool(find.strip()) and find.strip() not in options
                footer = ENTER_SELECT_ESC_SHOW if typing else \
                    ENTER_SELECT + (FIND if len(items) > 8 else "") + ESC_CANCEL
                head = f"{title}: {find}{'' if shown or own else NO_MATCH}" if typing else title
                mine = [Item(USE_FIND.format(find=find.strip()))] * own
                # what they typed comes first, unless it's the start of a word in one
                first = own and not any(starts(options[i], find.strip()) for i in shown)
                rows = mine * first + [items[i] for i in shown] + mine * (not first)
                before, self.steps = at, ("", 0.0)
                at, key = self.popup(head, rows, footer, at, typing, size, letters=True)
                if key in ENTER and meant and shown and time.monotonic() - typed_at < 1:
                    # typed blind, and it may be a name that isn't there
                    self.message(NOTHING_HERE_HAS.format(meant=meant, find=find))
                    meant = ""
                    continue
                if key in ENTER or (key == " " and not typing):
                    if own and free is not None and at == (0 if first else len(shown)):
                        free.append(find.strip())
                        return len(options)
                    if shown:
                        return shown[at - first]
                elif key == ESC:
                    if not typing:
                        return None
                    at, find, typing = shown[max(0, min(at - first, len(shown) - 1))] if find and shown else was, "", False
                elif typing:
                    if self.typed(find, key) != find:  # a resize ends up here too
                        find, at, typed_at = self.typed(find, key), 0, time.monotonic()
                        meant = self.typed(meant, key) if meant else ""
                elif key == "/":
                    was, at, typing, lead = at, 0, True, ""
                elif isinstance(key, str) and self.typed("", key):  # they expect it to find that
                    was, at, find, typing, lead, meant = at, 0, self.typed("", key), True, "", ""
                    # a j or k right before it was meant as the first letter, and moved instead
                    first_ones, when = self.steps
                    if 0 < len(first_ones) < 3 and time.monotonic() - when < 1 or len(first_ones) == 1 and any(
                            starts(o, first_ones + find) for o in options):
                        was, lead, find, typed_at = before, first_ones, first_ones + find, time.monotonic()

    @staticmethod
    def typed(text: str, key: Press) -> str:
        """Search text after a key. The same text if the key doesn't edit it."""
        if key in BACKSPACE:
            return text[:-1]
        if key == "\x15":
            return ""
        if key == "\x17":
            return re.sub(r"\S*\s*$", "", text)
        return text + key if isinstance(key, str) and key.isprintable() else text

    def confirm(self, title: str, lines: list[Text], actions: dict[str, str]) -> str:
        """Wait for one of the action keys and return it. Esc means the last one, so make that the harmless one.

        actions is key to what it does. Of a line in pieces only the first one shows.
        """
        footer = "  ".join(f"{key} {what}" for key, what in actions.items())
        top: int | None = None  # not known before the first draw
        page = 1
        laid: tuple[int, int, list[tuple[str, int]]] | None = None  # the rows, and the widths they're for

        def folded(width: int) -> Iterator[tuple[str, int]]:
            """The lines wrapped to width, each part with its attribute."""
            for line in lines:
                text, attr = (line, 0) if isinstance(line, str) else line[0]
                yield from ((part, attr) for part in wrap(text, width))

        def draw() -> None:
            """The box and the part of the text that fits, with a count if there's more."""
            nonlocal top, page, laid
            w = self.scr.getmaxyx()[1] - 6
            if not laid or laid[0] != w:  # wrapping a long diff takes a while, and this runs for every key
                rows = list(folded(w))
                wide = min(w, max([40, len(footer)] + [cells(part) for part, _ in rows]))
                laid = w, wide, rows if wide == w else list(folded(wide))
            _, wide, rows = laid
            if len(rows) + 4 > self.region[1]:  # rather cover what's below than show it three lines at a time
                self.region, self.anchor = (1, self.scr.getmaxyx()[0] - 1), 0
            y, x, page, width = self.box(title, len(rows), wide, footer, near=False)
            if top is None:  # open on the first change, if it's a diff
                top = next((i for i, (_, attr) in enumerate(rows) if attr in (self.good, self.bad)), 0) - 1
            top = max(0, min(top, len(rows) - page))
            for i, (part, attr) in enumerate(rows[top:top + page]):
                self.put(y + i, part, attr, x, width)
            if len(rows) > page:
                text = TOP_TOP2_OF_ROWS.format(top=top + 1, top2=top + page, rows=len(rows))
                self.put(self.bottom, text, self.dim, x + width - len(text))

        with self.layer() as layer:
            layer.paint = draw
            while True:
                key = self.ask()
                if key == ESC:
                    key = list(actions)[-1]
                if isinstance(key, str) and key in actions:
                    self.note = ""
                    return key
                self.capital(key)
                half = max(1, page // 2)
                top = (top or 0) + {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
                                    curses.KEY_HOME: -sys.maxsize, curses.KEY_END: sys.maxsize,
                                    WHEEL_UP: -WHEEL_ROWS, WHEEL_DOWN: WHEEL_ROWS,
                                    "k": -1, "j": 1, "\x04": half, "\x15": -half, "\x06": page, "\x02": -page}.get(key, 0)

    # keys

    def footer(self, *screens: str, when: tuple[str, ...] = ()) -> str:
        """The key hints for these screens, in the order of KEYS. when is what applies now, see Bind.when."""
        binds = [b for b in KEYS if b.screen in screens and b.footer and (not b.when or b.when in when)]

        def line(binds: Iterable[Bind]) -> str:
            return "  ".join(f"{b.keys.split(', ')[0]} {b.footer}" for b in binds)
        full, short = line(binds), line(b for b in binds if not b.spare)
        if "changed" in when and len(short) <= self.scr.getmaxyx()[1] - 3 < len(full):  # only if it saves a line
            full = short
        # no commands while typing, so no ? either
        return full if {"filter", "find"} & set(screens) else full + HELP

    def show_help(self, *screens: str) -> None:
        """What works on these screens, named as in KEYS, and what the marks mean."""
        screens += "any", "mouse"
        groups: dict[str, list[tuple[str, str]]] = {}
        for b in KEYS:
            if b.screen in screens and (b.keys, b.does) not in groups.setdefault(b.group, []):
                groups[b.group].append((b.keys, b.does))
        left = dict.fromkeys(groups, max(len(name) for rows in groups.values() for name, _ in rows) + GAP)
        marks = WHAT_MARKS_MEAN
        groups[marks] = [(mark, means) for screen, mark, means in MARKS if screen in screens]
        left[marks] = max(len(mark) for mark, _ in groups[marks]) + GAP
        top, page, most = 0, 1, 0

        def folded(width: int) -> Iterator[Text]:
            """The groups wrapped to width, with the text lined up behind the longest key."""
            for head, rows in groups.items():
                yield from [""] * (head != next(iter(groups))) + [[(head, self.accent)]]
                for name, text in rows:
                    first, *rest = wrap(text, width - left[head])
                    yield [(name.ljust(left[head]), curses.A_BOLD), (first, 0)]
                    yield from (" " * left[head] + part for part in rest)

        def draw() -> None:
            """The box over the whole screen, with a count if it has to scroll."""
            nonlocal top, page, most
            h, w = self.scr.getmaxyx()
            self.region, self.anchor = (1, h - 1), 0  # nothing below matters now, take all of it
            wide = min(w - 6, max(left[head] + len(text) for head, rows in groups.items() for _, text in rows))
            lines = list(folded(wide))
            fits = len(lines) <= h - 4
            y, x, page, width = self.box(HELP_WORD, len(lines), wide,
                                         ANY_KEY_CLOSES if fits else UP_DOWN_SCROLL_OTHER_KEYS, near=False)
            most = max(0, len(lines) - page)
            top = max(0, min(top, most))
            for i, line in enumerate(lines[top:top + page]):
                self.put(y + i, line, 0, x, width)
            if most:
                text = TOP_TOP2_OF_ROWS.format(top=top + 1, top2=top + page, rows=len(lines))
                self.put(self.bottom, text, self.dim, x + width - len(text))

        with self.layer() as layer:
            layer.paint = draw
            while True:
                key = self.ask()
                if not key:  # a resize, or a code that's no key at all
                    continue
                half = max(1, page // 2)
                step = {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
                        curses.KEY_HOME: -sys.maxsize, curses.KEY_END: sys.maxsize, "k": -1, "j": 1, " ": page,
                        WHEEL_UP: -WHEEL_ROWS, WHEEL_DOWN: WHEEL_ROWS, "\x04": half, "\x15": -half, "\x06": page, "\x02": -page}.get(key)
                if not most and key in (WHEEL_UP, WHEEL_DOWN):
                    continue
                if not most or step is None:
                    return
                top += step

    # changing things

    def check(self, alias: str | None = None) -> list[Problem]:
        """Everything ssh rejects. Slower than validate(), which can miss other hosts."""
        also = (alias, *(p.alias for p in self.problems))
        docs = [self.main] + [s.doc for s in self.sources]
        with self.whole() as (path, real):
            problems = [p._replace(text=real(p.text)) for p in validate(path, None, self.agreed)]
            bad = {p.line for p in problems if p.line}
            data = b"".join(b"\n" if n in bad else ln.raw.encode("utf-8", "surrogateescape")
                            for n, ln in enumerate(self.main.lines, 1))
            if bad and not re.search(rb"%|\$\{|include", data, re.I):
                return problems
            if not bad:
                return [p._replace(text=real(p.text)) for p in check_config(path, self.main, self.agreed, also, docs)]
        # ssh stops at bad lines and never gets to the % ones, so try again without them
        try:
            with self.whole(data) as (path, real):
                return problems + [p._replace(text=real(p.text)) for p in
                                   check_config(path, Document.from_bytes(data), self.agreed, also, docs)]
        except OSError:
            return problems

    def apply(self, change: Change, alias: str | None, what: Edit = Edit(THAT), gone: Row | None = None,
              every: bool = False, told: bool = False) -> bool:
        """Run an edit, let ssh judge it, and undo it if the user says so. what is its name for undo.

        gone is the row it deletes or moves, undo selects it again. every checks all hosts, not just alias.
        told means they already saw what ssh rejects and went ahead.
        False if nothing changed: somebody else is editing the file, change() raised, the copy can't be written, or
        they took it back.
        A ValueError from change() is for the user, its text becomes the message.
        """
        if not self.may_edit(self.doc):
            return False
        # lines are never changed in place, so this shallow copy is a full snapshot
        before, known, came_from = list(self.doc.lines), self.problems, self.focus
        all_others = [(d, list(d.lines)) for _, d in self.open_files() if d is not self.doc]
        others: tuple[tuple[Document, list[Line]], ...] = ()

        def touched() -> tuple[tuple[Document, list[Line]], ...]:
            return tuple((d, was) for d, was in all_others if [ln.raw for ln in d.lines] != [ln.raw for ln in was])
        try:
            change()
            others = touched()
            if not all([self.may_edit(d) for d, _ in others]):
                self.put_back(others)
                return self.revert(before, self.note)
            self.note_files()
            # they come first: a host on its way out of this one is in both copies then, should we die here
            for store, d in self.open_files():
                if any(o is d for o, _ in others):
                    store.write(d)
            self.store.write(self.doc)
        except ValueError as e:
            self.put_back(touched())
            return self.revert(before, str(e))
        except OSError as e:
            self.put_back(touched())
            return self.revert(before, CANT_WRITE_WORKING_COPY.format(strerror=e.strerror))
        except Exception as e:  # a bug here shouldn't cost them the session
            self.put_back(touched())
            return self.revert(before, THAT_DIDNT_WORK_NOTHING.format(e=e))
        problems = []
        try:
            with self.whole() as (path, real):
                problems = [p._replace(text=real(p.text)) for p in validate(path, alias, self.agreed)]
            # validate() only looks at one host, fine until something is wrong
            if problems or self.problems or every:
                problems = self.check(alias)
            self.checked = True
        except NotChecked as e:
            self.checked = False
            if self.agreed is not False:  # they know
                self.message(f"{NOT_CHECKED}: {e}")
            # still there as far as we know, but the lines may have moved
            problems = problems or [p._replace(line=None) for p in self.problems]
        except OSError as e:
            self.checked = False
            self.message(f"{NOT_CHECKED}: {e.strerror}")

        def same(p: Problem) -> str:  # in another file the line number is part of the text
            return re.sub(r" line \d+", "", p.text)
        new = Counter(map(same, problems)) - Counter(map(same, self.problems))
        if new and not told:
            lines: list[Text] = [LINE_LINE_TEXT.format(line=p.line, text=p.text) if p.line else p.text for p in problems if same(p) in new]
            lines += ["", YOU_CAN_ACCEPT]
            if self.confirm(SSH_DOESNT_ACCEPT, lines, {"a": ACCEPT_ANYWAY, "r": REVERT_IT}) == "r":
                # ctrl-c can try a save from here, which looks at the edit we're taking back
                self.problems, self.focus = known, came_from
                self.put_back(others)
                self.revert(before)
                self.refresh_rows()
                return False
        self.renaming = what.kind == "rename"
        if others or [ln.raw for ln in self.doc.lines] != [ln.raw for ln in before]:
            self.saved = min(self.saved, len(self.undos))
            self.undos.append(Step(before, known, what, gone, came_from, self.doc, others))
            self.redos = []
        self.problems = problems
        self.refresh_rows()
        self.renaming = False
        return True

    def may_edit(self, doc: Document) -> bool:
        """Before a change: False if somebody else is editing that file, and then they've been told.

        If nobody has heard from that one in a while, the user can take over.
        """
        store = next((s for s, d in self.open_files() if d is doc), None)
        while store:
            file = self.call(store, False)
            try:
                store.reserve()
                break
            except Held as e:
                who = e.who
            if who.state != "silent":
                self.message(IS_EDITING_ON.format(who=who.who(), file=file, machine=who.machine or CANT_TELL), bad=True)
                return False
            if self.confirm(TAKE_OVER_EDITING.format(file=file), [
                    WAS_EDITING_ON.format(who=who.who(), machine=who.machine or CANT_TELL, when=ago(who.quiet)), "", IF_YOU_TAKE_OVER],
                    {"t": TAKE_OVER, "c": CANCEL}) != "t":
                return False
            try:
                store.reserve(who)
            except Held:
                pass  # it woke up, or somebody was faster
            except OSError as trouble:
                self.message(CANT_TAKE_OVER.format(strerror=trouble.strerror), bad=True)
                return False
        return True

    def undo(self, floor: int = 0) -> None:
        """Forms can't go below the floor, their own block might not be there yet."""
        if len(self.undos) <= floor:
            self.message(NOTHING_TO_UNDO_HERE_GO if self.undos else NOTHING_TO_UNDO)
            return
        if self.may_step(self.undos[-1]):
            self.step_back()

    def may_step(self, step: Step) -> bool:
        """may_edit() for all the files that undoing or redoing it changes."""
        return all(self.may_edit(d) for d in [step.doc, *(d for d, _ in step.others)])

    def redo(self, ceiling: tuple[list[Undone], int] | None = None) -> None:
        """Do the last undone edit again.

        Forms only get back what was undone in them, anything else could be another host's.
        ceiling is where that starts, see can_redo().
        """
        if not self.can_redo(ceiling):
            self.message(NOTHING_TO_REDO_HERE_GO if self.redos else NOTHING_TO_REDO)
            return
        if self.may_step(self.redos[-1].change):
            self.step_forward()

    def can_redo(self, ceiling: tuple[list[Undone], int] | None = None) -> bool:
        """Whether anything undone since ceiling is left. That's self.redos and its length back then, None for all."""
        undone, n = ceiling or (None, 0)
        return len(self.redos) > (n if undone is self.redos else 0)

    def step_back(self, steps: int = 1) -> None:
        """Undo that many edits at once, there have to be enough. The message and the list go by the last one."""
        marked, old, moved = self.marked(), self.rows, any(c.edit.kind == "move" for c in self.undos[-steps:])
        for n in range(steps):
            change = self.undos.pop()
            with self.editing(change.doc):
                was = list(self.doc.lines)
                self.redos.append(Undone(change, was, tuple((d, list(d.lines)) for d, _ in change.others), self.problems))
                self.put_back(change.others)
                self.problems = change.problems
                self.revert(change.before)
                if n < steps - 1:
                    continue
                self.settle(was, change.gone)
                if moved:
                    self.mark_again(marked, old)
                self.follow_move(change)
                if change.came_from and not self.focus:
                    # took back an added host, so return to where they were
                    self.focus = self.follow(change.came_from, self.rows)
                self.message(UNDID_CTRL_R_REDOES.format(what=change.edit.what, now=self.now(was, change.edit), still_there=self.still_there(was)), good=True)

    def still_there(self, was: list[Line]) -> str:
        """For undo's message: it only took a key we made out of the config, not off the disk. Empty if it didn't.

        was are the lines before undo.
        """
        values = [_decode(ln, _rules(ln.key)[0]) for ln in line_diff(was, self.doc.lines)[0] if ln.key == "identityfile"]
        files = {os.path.expanduser(v) for v in values} & self.made
        return KEY_FILE_STILL_ON_DISK.format(s_are_is=S_ARE if len(files) > 1 else IS) if files else ""

    def step_forward(self, steps: int = 1) -> None:
        """step_back() the other way."""
        marked, old, moved = self.marked(), self.rows, any(r[0].edit.kind == "move" for r in self.redos[-steps:])
        for n in range(steps):
            change, after, others, self.problems = self.redos.pop()
            with self.editing(change.doc):
                was, gone = list(self.doc.lines), change.gone
                self.undos.append(change)
                self.put_back(others)
                self.revert(after)
                if n < steps - 1:
                    continue
                rows = self.visible() if gone else []  # still the old ones
                place = next((i for i, r in enumerate(rows) if gone and r.label == gone.label
                              and r.block.header is gone.block.header), None)
                self.settle(was)
                if place is not None and len(self.layers) == 1 and not self.touched(was):
                    rows = self.visible()  # it's deleted again, so whatever took its place
                    self.focus = rows[min(place, len(rows) - 1)] if rows else None
                if moved:
                    self.mark_again(marked, old)
                self.follow_move(change)
                self.message(REDID_U_UNDOES.format(what=change.edit.what, now=self.now(was, change.edit)), good=True)

    def settle(self, was: list[Line], gone: Row | None = None) -> None:
        """Bring the list up to date and select the host that changed.

        was are the lines from before. gone is the row the undone edit had deleted or moved, if any.
        """
        self.note_files()
        old = [r.label for r in self.rows]
        self.refresh_rows()
        rows = self.touched(was)
        if not rows or len(self.layers) != 1:  # a form's own host stays selected behind it
            return
        labels = [gone.label if gone else None, next((r.label for r in rows if r.label not in old), None),
                  self.focus.label if self.focus else None]
        self.focus = next((r for label in labels for r in rows if r.label == label), rows[0])

    def follow_move(self, change: Step) -> None:
        """Select the host an undone or redone move was about. A diff can't tell it from the ones it passed."""
        row = change.gone
        if row and change.edit.kind == "move" and len(self.layers) == 1:
            there = [r for r in self.rows if r.label == row.label]  # maybe in another file by now
            self.focus = next((r for r in there if r.block.header is row.block.header), None) or \
                self.follow(row, self.rows) or next(iter(there), self.focus)

    def changed_block(self, was: list[Line]) -> tuple[Block | None, Line | None]:
        """Where the document differs from was, and the line. If that line's whole block went, there's only the line."""
        went, came = line_diff(was, self.doc.lines)
        # the last line only got the line break it lacked
        came = [ln for ln in came if not any(ln.raw.rstrip("\r\n") == w.raw for w in went)]
        blocks = self.doc.blocks()
        for kind in "header", "option":  # a rename also touches the hosts that jump through it
            for line in came:
                if line.kind == kind:
                    return next(b for b in blocks if line is b.header or line in b.options), line
        for line in went:
            if line.kind == "option":
                header = next(b.header for b in Document(was).blocks() if line in b.options)
                return next((b for b in blocks if b.header is header), None), line
        return None, None

    def touched(self, was: list[Line]) -> list[Row]:
        """Rows of the block that differs from was, if only in its note. Empty if it's gone, or only spacing changed."""
        block, _ = self.changed_block(was)
        if not block:
            went, came = line_diff(was, self.doc.lines)
            for doc, lines in ((self.doc, came), (Document(was), went)):
                ids = {id(ln) for ln in lines if ln.kind == "comment"}
                for b in doc.blocks()[1:] if ids else []:
                    if ids & {id(ln) for ln in note_lines(doc, b)}:
                        return [r for r in self.rows if r.doc is self.doc and r.block.header is b.header]
            return []
        if block.kind == "preamble":  # Defaults shows those lines
            return [r for r in self.rows if r.doc is self.doc and r.block.patterns == ["*"]][-1:]
        return [r for r in self.rows if r.doc is self.doc and r.block.header is block.header]

    def now(self, was: list[Line], edit: Edit) -> str:
        """What the setting is after an undo or redo of edit, if it was just one."""
        went, came = line_diff(was, self.doc.lines)
        block, line = self.changed_block(was)
        if edit.kind != "setting" or not block or not line or line.kind != "option" \
                or len({ln.key for ln in went + came if ln.kind == "option"}) > 1:
            return ""

        def value(lines: list[Line]) -> str:
            text = next((_whole(ln) for ln in lines if ln.key == line.key), "")
            return text if cells(text) <= 60 else fit(text, 60) + "..."
        if not adds_up(line.key) and any(sum(ln.kind == "option" for ln in lines) > 1 for lines in (went, came)):
            return ""  # several hosts, and they can all have another one
        if adds_up(line.key):
            if sum(ln.kind == "option" for ln in went + came) > 1:
                return ""  # more than fits in a message
            return NOW_WITH.format(came=value(came)) if came else NOW_WITHOUT.format(went=value(went))
        return NOW_OPTIONS.format(options=value(block.options) or UNSET)

    def show_changes(self) -> None:
        """Every change since the last save, and a way back to before any of them."""
        at = None
        known: dict[tuple[object, ...], tuple[Item, object]] = {}  # rows from the last pass, a diff of a big file takes a while
        while True:
            entries = [(u.change, [(u.change.doc, u.change.before, u.after)] + [
                (d, was, after) for (d, was), (_, after) in zip(u.change.others, u.others)]) for u in self.redos]
            undone = len(entries)
            now: dict[int, list[Line]] = {}  # by file, how it was after the edit we're at
            for change in reversed(self.undos[self.saved:]):
                files = ((change.doc, change.before), *change.others)
                entries.append((change, [(d, was, now.get(id(d), d.lines)) for d, was in files]))
                now.update((id(d), was) for d, was in files)
            if not entries:
                older = U_STILL_UNDOES_OLDER_CHANGES if self.undos else ""
                self.message(NOTHING_CHANGED_SINCE_LAST.format(older=older))
                return
            items, last, known = [], known, {}
            for n, (change, edits) in enumerate(entries):
                # the lists are in there too, so the ids stay theirs. The newest ends in lines that change under us
                same = (id(change), n < undone, *(i for d, was, after in edits for i in (id(d), id(was), id(after))))
                if same in last and not any(after is d.lines for d, _, after in edits):
                    known[same] = last[same]
                    items.append(last[same][0])
                    continue
                diff: list[Text] = []
                for d, was, after in edits[::-1]:  # the one it's about last, that one names it
                    went, came = line_diff(was, after)
                    diff = [[(self.file_name(d), curses.A_BOLD)]] * (len(edits) > 1 or d is not self.main) + [
                        [(f"-{ln.raw.rstrip()}", self.bad)] for ln in went] + [
                        [(f"+{ln.raw.rstrip()}", self.good)] for ln in came] + diff
                items.append(Item(in_words(change.edit, went, came),
                                  UNDONE_CTRL_R_REDOES_THEM if n < undone else NOT_SAVED_YET,
                                  WHAT_IT_CHANGED, diff))
                known[same] = items[-1], (change, edits)
            # they went back past a save and then changed something else, so that save isn't on the way anymore
            astray = self.saved <= len(self.undos) and any(
                Document(now.get(id(d), d.lines)).to_bytes() != s.original for s, d in self.open_files())
            sub = YOU_ALSO_UNDID_SAVED_CHANGES if astray else \
                NEWEST_FIRST

            def short(help: list[Text], room: int) -> list[Text]:
                return help if len(help) <= room else help[:room - 1] + [
                    [(MORE_LINES_PRESS_ENTER.format(help=len(help) - room + 1), self.dim)]]

            def paint(item: Item | None) -> tuple[int, int, int, int]:
                """The screen around the list, with the start of the selected edit's diff at the bottom."""
                assert item and isinstance(item.help, list)  # there's always one, with its diff
                back = item.head == NOT_SAVED_YET
                footer = ENTER_SHOW_IT_ALL_B.format(which=GO_BACK_TO_BEFORE if back else BRING_IT_BACK)
                h, w = self.scr.getmaxyx()
                # what frame() leaves for it, so the ... line doesn't get lost
                room = h - 8 - len(self.hints(footer, w - 3)) - len(wrap(self.note, w - 3) if self.note else [])
                room = max(1, min(PREVIEW, room))
                y, height = self.frame(TARGET_CHANGES.format(target=tilde(self.store.target)), footer, sub, item.caption,
                                       short(item.help, room), min(room, max(len(i.help) for i in items)))
                return y, 1, height, w - 2

            at = min(undone, len(items) - 1) if at is None else at
            with self.layer():
                at, key = self.menu(items, paint, at)
                back = at >= undone
                text, help = items[at].text, items[at].help
                assert isinstance(text, str) and isinstance(help, list)
                if key in ENTER:
                    does = GO_BACK_TO_BEFORE if back else BRING_IT_BACK
                    if self.confirm(text, help or [ONLY_LINE_ENDINGS_CHANGE],
                                    {"b": does, "c": CLOSE}) == "b":
                        key = "b"
                steps = at - undone + 1 if back else undone - at
                if key == "b":
                    count = STEPS_CHANGE.format(steps=steps, s='s' * (steps > 1))
                    affected = items[undone:at + 1] if back else items[at:undone][::-1]
                    then = CTRL_R_BRINGS_THEM_BACK if back else \
                        U_UNDOES_THEM_AGAIN
                    if self.confirm(f"{UNDO_WORD if back else REDO_WORD} {count}?", [i.text for i in affected] + ["", then],
                                    {"y": UNDO_2 if back else REDO_2, "n": CANCEL}) == "n":
                        continue
            # with the list on top again, so it can select the host
            if key == ESC:
                return
            if key == "b":
                what = text if cells(text) <= 100 else fit(text, 100) + "..."
                if not all(map(self.may_step, self.undos[-steps:] if back else [r.change for r in self.redos[-steps:]])):
                    return
                if back:
                    self.step_back(steps)
                    self.message(UNDID_BACK_TO_BEFORE_CTRL.format(count=count, what=what), good=True)
                else:
                    self.step_forward(steps)
                    self.message(REDID_UP_TO_U_UNDOES.format(count=count, what=what), good=True)
                return
            if key in UNDO:
                self.undo()
                at = None
            elif key == REDO:
                self.redo()
                at = None

    def revert(self, before: list[Line], why: str = "") -> bool:
        """Put the lines back, in the copy too, and say why. Always False, so apply() can return it."""
        self.doc.lines[:] = before
        self.message(why)
        try:
            self.store.write(self.doc)
        except OSError:
            pass  # only the copy, and save() writes it again
        return False

    def blame(self, p: Problem) -> tuple[str, Row | None]:
        """What ssh rejects and where, plus its row in the list if it has one."""
        doc: Document | None = self.main
        n, text, path = p.line, p.text, ""
        match = re.match(r"(/.+?):? line (\d+): (.*)", text)
        if match and not n:
            path, n, text = match[1], int(match[2]), match[3]
            doc = next((s.doc for s in self.sources if s.path == path), None)
        line = doc.lines[n - 1] if doc and n and n <= len(doc.lines) else None
        block = next((b for b in doc.blocks() if line is b.header or line in b.options), None) if doc and line else None
        what, where = THIS, ON_PATTERNS.format(patterns=p.alias) if p.alias else ""
        if block and line and line is block.header:
            what, where = line.raw.strip(), ""
        elif block and line:
            what = line.keyword.replace('"', "") or what
            where = AT_TOP_OF_FILE if not block.header else \
                IN_DEFAULTS if block.patterns == ["*"] else \
                ON_PATTERNS.format(patterns=' '.join(block.patterns)) if block.kind == "host" else IN_MATCH.format(value=block.header.value)
        if path:
            where += IN_PATH.format(path=tilde(path))
        row = next((r for r in self.rows if (r.doc is doc and r.block.index == block.index if block
                                             else p.alias and r.alias == p.alias)), None)
        return f"{what}{where}" + (LINE_N.format(n=n) if n else "") + f": {text}", row

    def save(self) -> bool:
        """Have ssh check it, show the diff, then write it if they agree.

        True if the file now has everything, also when there was nothing to save. False if they backed out,
        ssh rejects it or it can't be written, and the edits are still here then. Also False in the host list if
        there are no edits but the file changed on disk, then it brings that up instead.
        """
        if self.follow_links():
            self.refresh_rows()
        todo = [(s, d) for s, d in self.open_files() if s.modified(d) or s.gone()]
        if not todo:
            behind = next(((s, d) for s, d in self.open_files() if self.look(s)), None)
            if behind and len(self.layers) == 1:  # they said not now, and there's no other way back to it
                with self.editing(behind[1]):
                    self.changed_outside(behind[0].live())
                return False
            self.message(NOTHING_TO_SAVE + FILE_CHANGED_ON_DISK_THOUGH * bool(behind))
            return True
        twice = [t for t, n in Counter(s.target for s, _ in todo).items() if n > 1]
        if twice:
            self.message(CANT_SAVE_TWO_LINKS_LEAD.format(twice=tilde(twice[0])), bad=True)
            return False
        if not all(self.may_edit(d) for _, d in todo):
            return False
        lines: list[Text] = []
        try:
            for store, doc in todo:
                store.write(doc)
            self.problems = self.check()
            self.checked = True
            if self.problems:
                self.refresh_rows()  # an included file may have changed
                text, row = self.blame(self.problems[0])
                self.message(CANT_SAVE_SSH_REJECTS.format(text=text), bad=True)
                if row and len(self.layers) == 1:  # not from inside a form
                    self.focus = row
                    self.filter = self.filter if row in self.visible() else ""
                return False
        except NotChecked as e:
            self.checked = False
            lines = [f"{NOT_CHECKED}: {e}", ""]
            if self.problems:  # don't refuse, they may have fixed it and have no other way to save
                known = IT_REJECTED_THIS_BEFORE_MAKE + self.problems[0].text
                lines = [[(known, self.warn)]] + lines
        except OSError as e:
            return self.cant_save(e)
        try:
            for store, doc in list(todo):
                if os.path.exists(store.path) and store.live() == doc.to_bytes():
                    if not Journal.names(store.target):  # else that save can still be taken back
                        store.rebase(doc.to_bytes())
                    todo.remove((store, doc))
            if not todo:
                self.saved_all()
                self.message(FILE_ALREADY_HAS_THESE_CHANGES)
                return True
            for store, doc in todo:
                answer = self.may_replace(store, doc)
                if answer == "k":
                    with self.editing(doc):
                        live = store.live()
                        both = self.combined(live)[0]
                        if both is None or not self.combine(live, both):
                            return False
                    self.note = ""  # the question that's next has other keys
                    return self.save()
                if answer == "c":
                    return False
            # show what this really replaces, then make sure that's still true after they answer
            seen = [store.live() for store, _ in todo]
            swaps = [Swap(s.target, live if os.path.exists(s.path) else None, d.to_bytes(), 0)
                     for (s, d), live in zip(todo, seen)]
            order, smooth = swap_order(swaps, self.step_works) if len(todo) > 1 else (swaps, True)
            places = [next(n for n, w in enumerate(swaps) if w is s) for s in order]
            if not smooth:
                lines += [[(IF_COMPUTER_DIES_HALFWAY, self.warn)], ""]
            for store, doc in todo:
                if len(todo) > 1 or store is not self.config:
                    lines += [""] * bool(lines and lines[-1]) + [[(tilde(store.target), curses.A_BOLD)]]
                lines += self.difference(store.live(), doc.to_bytes())
            for store, _ in todo:
                if os.path.exists(store.target) and not os.stat(store.target).st_mode & 0o200:
                    lines = [[(IS_WRITE_PROTECTED_SAVING.format(call=self.call(store)), self.warn)], "", *lines]
            title = SAVE_THESE_CHANGES_TO_FILES.format(todo=len(todo)) if len(todo) > 1 else SAVE_THESE_CHANGES
            if self.confirm(title, lines, {"y": SAVE, "n": CANCEL}) == "n":
                return False
            if len(todo) == 1:
                backups = [todo[0][0].save(todo[0][1], seen[0])]
            else:
                backups = save_together(self.config, [todo[n] for n in places], [seen[n] for n in places])
        except ChangedOnDisk:
            self.message(CONFIG_CHANGED_AGAIN_WHILE)
            return False
        except SaveCutOff as e:
            self.message(CANT_SAVE.format(e=e), bad=True)
            return False
        except OSError as e:
            return self.cant_save(e)
        self.saved_all()
        kept = [tilde(b) for b in backups if b]
        self.message(SAVED_BACKUP.format(kept=kept[0]) if len(todo) == 1 and kept else
                     SAVED_FILES_WITH_BACKUP_NEXT.format(todo=len(todo)) if len(kept) == len(todo) > 1 else
                     SAVED_FILES_BACKUP.format(todo=len(todo), kept=few(kept)) if kept else SAVED, good=True)
        return True

    def saved_all(self) -> None:
        """After a save: edits count from here."""
        self.changed, self.saved = None, len(self.undos)
        self.refresh_rows()  # a file that was gone is back, or its hosts would count as deleted
        self.note_files()
        self.carry_history()

    def may_replace(self, store: Store, doc: Document) -> str:
        """Ask if a file changed behind our back: "o" to go on, "c" to cancel, "k" to keep both versions."""
        what = self.call(store)
        if store.gone():
            return self.confirm(IS_GONE.format(what=what), [SOMETHING_DELETED_IT_SINCE, SAVING_CREATES_IT_AGAIN],
                                {"o": CREATE_IT, "c": CANCEL})
        if not store.changed_on_disk():
            return "o"
        # a form would lose its place
        with self.editing(doc):
            both = self.combined(store.live())[0] if len(self.layers) == 1 else None
        return self.confirm(WHAT_CHANGED_ON_DISK.format(what=what), [
            SOMETHING_ELSE_EDITED_IT_SINCE, IF_YOU_OVERWRITE_IT_BACKUP],
            {**({} if both is None else {"k": KEEP_BOTH}), "o": OVERWRITE, "c": CANCEL})

    def call(self, store: Store, start: bool = True) -> str:
        """A file's name for a sentence. start: it's the first word."""
        return (CONFIG_2 if start else CONFIG) if store is self.config else tilde(store.target)

    def step_works(self, done: Mapping[str, bytes]) -> bool:
        """For swap_order(): whether ssh takes the config with only some files saved. If it can't say, that's a yes."""
        far = {path: data for path, data in done.items() if path != self.config.target}
        folder = scratch_dir()
        try:
            # the others come from the disk, and may have changed since they agreed to run what's in them
            data = done.get(self.config.target)
            data = self.config.live() if data is None else data
            agreed = self.trust(data, lambda path: Document.from_bytes(far[path]) if path in far else read_document(path))
            new, _ = stand_in(Document.from_bytes(data), far, os.path.join(ssh_home(), ".ssh"), folder)
            return not validate(self.config._temp(new.to_bytes(), folder), None, agreed)
        except (_BadInclude, NotChecked, OSError):
            return True
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    def cant_save(self, e: OSError) -> bool:
        """Say why. Always False, so save() can return it."""
        self.message(CANT_SAVE_FILE_IS_UNCHANGED.format(strerror=e.strerror), bad=True)
        return False

    def quit(self) -> bool:
        """Whether it's fine to leave. Asks about unsaved changes first, and saves them if they want that."""
        if self.halfway:
            self.quitting = True
            try:
                if self.confirm(QUIT_WITHOUT.format(halfway=self.halfway), [ITS_ONLY_IN_THIS_FORM],
                                {"y": GO_ON_WITHOUT, "c": CANCEL}) != "y":
                    return False
            finally:
                self.quitting = False
        if not self.modified():
            for store, _ in self.open_files():
                store.finished = True  # a copy we couldn't update may still have an undone edit
            return True
        self.quitting = True  # a second ctrl-c cancels instead of asking again
        try:
            answer = self.confirm(UNSAVED_CHANGES_2, [QUIT_WITHOUT_SAVING_THEM],
                                  {"s": SAVE_AND_QUIT, "d": DISCARD_THEM, "c": CANCEL})
            done = answer == "d" or (answer == "s" and self.save())
            for store, _ in self.open_files():
                store.finished = done
            return done
        finally:
            self.quitting = False

    # leftovers, and other programs changing the config

    def outdated(self) -> bool:
        """Whether a file on disk isn't the one we started from, as of the last look()."""
        return any(s.theirs not in (None, s.original) for s, _ in self.open_files())

    @staticmethod
    def stamp_of(path: str) -> tuple[int, int, int]:
        """What changes along with a file: mtime, size and inode."""
        try:
            st = os.stat(path)
            return st.st_mtime_ns, st.st_size, st.st_ino
        except OSError:
            return 0, 0, 0

    def look(self, store: Store) -> bool:
        """Whether a file changed on disk. Cheap enough for every key."""
        stamp = self.stamp_of(store.path)
        if stamp != store.stamp:
            try:
                store.theirs = store.live()
            except OSError:
                return False  # can't read it now, saving will say why
            store.stamp = stamp
        return store.theirs not in (None, store.original)

    def reread(self) -> bool:
        """Read included files again if one changed that we have no edits in. True if so."""
        if self.led_away:  # news() did it already
            self.led_away = False
            return True
        there = {id(s.doc) for s in self.sources}
        if self.matching() == self.matched and all(self.stamp_of(path) == self.stamps.get(path) for path, d in self.files.items()
               if path not in self.stores and id(d) in there):
            return False
        self.refresh_rows()
        if self.unread:
            self.message(CANT_READ_SO_ITS_HOSTS.format(unread=tilde(self.unread[0])), bad=True)
        return True

    def news(self, typing: bool = False) -> bool:
        """Bring up what happened to our files behind our back. True if that took over the screen.

        typing: they're in the middle of a word, so don't ask anything now.
        """
        # once for each key is enough, a slow drive takes a while for this
        if time.monotonic() - self.linked > 0.25 and self.follow_links():
            self.refresh_rows()
            self.led_away = len(self.layers) == 1
        for store, doc in self.open_files():
            if store.lease and store.lease.lost:
                try:
                    store.release_lease()
                    store.reserve()  # they may be done by now
                except Held as e:
                    if store.modified(doc):
                        self.message(TOOK_OVER_WHILE_ASLEEP.format(who=e.who.who(), file=self.call(store, False)), bad=True)
            if (store.lease or not store.resting) and not store.modified(doc):
                store.rest()  # also when they took over and then didn't edit
        if len(self.layers) > 1:
            # a form can't have its block swapped out from under it, so only say it
            for store, _ in self.open_files() if self.started and not self.note else []:
                if self.look(store) and store.told != store.theirs:
                    store.told = store.theirs
                    self.message(CHANGED_ON_DISK_SINCE.format(call=self.call(store))
                                 if not store.gone() else
                                 SOMETHING_DELETED_S_CREATES.format(call=self.call(store, False)))
                    break
            return False
        if typing:
            return False  # the next letters would answer the question
        if not self.started:
            self.started = True
            return self.recover()
        for store, doc in self.open_files():
            if self.look(store) and store.answered != store.theirs:
                store.told = store.answered = store.theirs  # or the next form says it again
                assert store.theirs is not None  # look() says it's another version
                with self.editing(doc):
                    self.changed_outside(store.theirs)
                return True
        return False

    def recover(self) -> bool:
        """Offer the edits of every session that died. Always True, for news()."""
        sweep_temp()
        Session.sweep()
        self.ask_for_ours(self.config, self.main)
        found, busy = self.config.leftovers()
        mine = [(self.config, self.main, old) for old in found]
        folders: dict[str, set[str]] = {}
        unsure: list[str] = []
        shut = list(self.config.shut)
        away: dict[str, list[str]] = {}  # files we can't get at that may have some too, by token
        try:
            for path, doc in list(self.files.items()):
                traces = Store.traces(self.link_to(path), folders)
                if not traces:
                    continue
                if self.locked(doc) or not self.open_file(doc, ask=False):
                    for token in traces:
                        away.setdefault(token, []).append(path)
                    continue
                self.ask_for_ours(self.stores[path], doc)
                more, used = self.stores[path].leftovers()
                shut += self.stores[path].shut
                mine += [(self.stores[path], doc, old) for old in more]
                busy = busy or used
            # one session can have edits in several files, and those only make sense together
            sessions: dict[str, list[tuple[Store, Document, Leftover]]] = {}
            for part in sorted(mine, key=lambda p: -p[2].when):
                sessions.setdefault(Store.token(part[2].path), []).append(part)
            for n, parts in enumerate(sessions.values()):
                left = len(sessions) - n
                mine = [p for p in mine if p not in parts]
                token = Store.token(parts[0][2].path)
                missing = away.pop(token, [])
                missing += [p for p in Session(token).others([old.path for *_, old in parts]) if p not in missing]
                self.offer(parts, LEFT_LEFT.format(left=left) if left > 1 else "", missing)
            unsure = [path for paths in away.values() for path in paths]
        finally:
            for store, _, old in mine:
                store.release(old)
            self.close_idle()
        who = self.config.editor()
        if who and who.state == "here":
            self.message(IS_EDITING_ON.format(who=who.who(), file=self.call(self.config, False), machine=who.machine or CANT_TELL))
        elif shut and not self.note:
            self.message(CANT_OPEN_UNSAVED_EDITS.format(path=tilde(shut[0][0]), why=shut[0][1]))
        elif busy:
            self.message(ANOTHER_ONE_HAS_EDITS.format(note=self.note).strip(), self.note_good and bool(self.note))
        elif unsure and not self.note:
            self.message(MAY_HOLD_UNSAVED_EDITS.format(unsure=tilde(unsure[0])))
        return True

    def ask_for_ours(self, store: Store, doc: Document) -> None:
        """If a session of their own went silent on another machine, only taking over gets its edits back."""
        who = store.editor()
        if who and who.state == "silent" and who.user == user_name(os.geteuid()):
            self.may_edit(doc)

    def offer(self, parts: list[tuple[Store, Document, Leftover]], nth: str, missing: list[str]) -> None:
        """Ask what to do with the edits of a session that died. Lets go of them, one way or the other.

        parts has the files it had edits in, nth goes in the title, it says how many are left. missing are files with
        more of its edits that we can't bring back.
        """
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(max(old.when for *_, old in parts)))
        kept = False
        try:
            while True:
                # on top, small screens only show the first few lines
                warnings: list[Text] = [[(THERE_ARE_MORE_IN_WHICH.format(missing=few([tilde(p) for p in missing])), self.warn)]] if missing else []
                said: list[Text] = []
                after: list[Text] = []
                diff: list[Text] = []
                todo: list[tuple[Document, bytes]] = []
                for store, doc, old in parts:
                    name = self.call(store)
                    now, new, clash = doc.to_bytes(), old.data, ""
                    if old.base is not None:
                        try:
                            new, lost = merge_over(old.base, old.data, now)
                            if lost:
                                clash = ALSO_CONTINUING_UNDOES.format(lost=and_so_on(lost))
                        except Clash as e:
                            clash = ALSO_CONTINUING_UNDOES_ALL.format(e=e, summary=summary(old.base, now))
                    if new == now:
                        continue
                    todo.append((doc, new))
                    far = store is not self.config
                    said.append(f"{name}: " * far + f"{summary(now if old.base is None else old.base, old.data)}.")
                    diff += [[(tilde(store.target), curses.A_BOLD)]] * far + self.difference(now, new)
                    if clash:
                        warnings.append([(HAS_CHANGED_SINCE.format(name=name, clash=clash), self.warn)])
                    elif old.base is None:
                        warnings.append([(CANT_TELL_IF_CHANGED_SINCE.format(call=self.call(store, False)), self.warn)])
                    elif old.base != now:
                        after.append(HAS_CHANGED_SINCE_AND.format(name=name))
                if not todo:
                    return
                lines = [*warnings, *said, "", SSHCFG_ENDED_BEFORE_THESE, *after]
                answer = self.confirm_change(UNSAVED_EDITS.format(when=when, nth=nth), lines, diff, {
                    "c": CONTINUE, "t": THROW_AWAY, "n": NOT_NOW})

                def change() -> None:
                    """Bring them all back at once."""
                    for doc, new in todo:
                        doc.lines[:] = self.reuse(doc, new)
                if answer == "c":
                    with self.editing(todo[0][0]):
                        done = self.apply(change, None, Edit(BRINGING_BACK_UNSAVED_EDITS), every=True)
                    if done:
                        self.message(YOUR_UNSAVED_EDITS_ARE_BACK, good=True)
                        return
                if answer == "t" and self.confirm(THROW_THEM_AWAY, [THIS_CANT_BE_UNDONE], {
                        "t": THROW_AWAY, "k": KEEP}) == "t":
                    self.message(THREW_OLD_EDITS_AWAY, good=True)
                    return
                if answer == "n":
                    kept = True
                    self.message(KEPT_THEM_YOU_GET_ASKED)
                    return
        except BaseException:
            kept = True
            raise
        finally:
            for store, _, old in parts:
                (store.release if kept else store.forget)(old)

    def difference(self, old: bytes, new: bytes) -> list[Text]:
        """A diff in color, for confirm()."""
        a, b = (raw_lines(d) for d in (old, new))
        colors = {"+": self.good, "-": self.bad, "@": self.dim}
        lines = line_changes(a, b)
        if sum(ln.startswith("@") for ln in lines) == 1:
            del lines[0]
        return [[(ln, colors.get(ln[:1], 0))] for ln in lines] or [ONLY_LINE_ENDINGS_CHANGE]

    def confirm_change(self, title: str, lines: list[Text], diff: list[Text], actions: dict[str, str]) -> str:
        """confirm() with a diff a key away, see difference().

        On top it would push the explanation off a small screen.
        """
        keys = list(actions)
        shown = {}
        for k in keys:
            shown[k] = actions[k]
            shown.setdefault("v", VIEW_CHANGES)
        if len(keys) == 1:
            shown = {"v": shown["v"], **actions}  # Esc means the last one
        while True:
            answer = self.confirm(title, lines, shown)
            if answer == "v":
                answer = self.confirm(CHANGES, diff, {**{k: actions[k] for k in keys[:-1]}, "b": BACK})
            if answer != "b":
                return answer

    @staticmethod
    def reuse(doc: Document, data: bytes) -> list[Line]:
        """The lines of data. The ones doc has too keep their identity, so the selection can stay."""
        old, new = doc.lines, Document.from_bytes(data).lines
        for op, i, i2, j, j2 in compared([ln.raw for ln in old], [ln.raw for ln in new]).get_opcodes():
            if op == "equal":
                new[j:j2] = old[i:i2]
        return new

    def replace_all(self, data: bytes) -> None:
        """Make this what the file says."""
        self.doc.lines[:] = self.reuse(self.doc, data)

    def trust(self, data: bytes, read: Callable[[str], Document] | None = None) -> bool | None:
        """agreed for when ssh gets to read this version of one of our files, and whatever that includes.

        read is where it gets those from, None for how they are with our edits.
        """
        if not self.agreed:
            return self.said_yes
        doc = Document.from_bytes(data)
        docs = [doc] + [s.doc for s in load_includes(doc, os.path.join(ssh_home(), ".ssh"), read or self.peek)[0]]
        return None if command_lines(docs) - (self.vetted or frozenset()) else True

    def check_as(self, new: Document, agreed: bool | None, also: tuple[str | None, ...] = ()) -> list[Problem]:
        """What ssh rejects with new in place of the file being edited. Raises NotChecked, or OSError if we can't write.

        agreed and also are as for check_config().
        """
        main = self.doc is self.main
        docs = [new] + [d for d in [self.main] + [s.doc for s in self.sources] if d is not self.doc]
        with self.whole(new=new) as (path, real):
            return [p._replace(text=real(p.text)) for p in check_config(
                path, new if main else self.main, agreed, also, docs)]

    def judge(self, data: bytes) -> tuple[list[Problem], bool]:
        """What ssh thinks of a version of this file that isn't ours yet, and whether it got to look."""
        try:
            return self.check_as(Document.from_bytes(data), self.trust(data)), True
        except (NotChecked, OSError):
            return [], False

    def refused(self, live: bytes) -> str:
        """Why we wouldn't open the file as it is now. Same rules as at startup."""
        if not self.config_arg and bad_permissions(self.store.path):
            return SSH_REJECTS_ITS_NEW_OWNER
        problems = self.judge(live)[0]
        if not problems:
            return ""
        p = problems[0]
        return SSH_REJECTS_NEW_VERSION + (LINE_LINE.format(line=p.line) if p.line else "") + p.text

    def combined(self, live: bytes) -> tuple[bytes | None, str]:
        """The file on disk with our edits on top, or None and why not."""
        why = self.refused(live)
        if why:
            return None, why
        try:
            both = merge(self.store.original, self.doc.to_bytes(), live)
        except Clash as e:
            return None, YOU_BOTH_CHANGED_OR_ADDED.format(e=e)
        known = Counter(p.text for p in self.problems)
        new = [p.text for p in self.judge(both)[0] if not known[p.text]]
        return (None, SSH_REJECTS_TWO_TOGETHER.format(new=new[0])) if new else (both, "")

    def changed_outside(self, live: bytes) -> None:
        """Tell them about the new version on disk, and offer to load it or put their edits on top."""
        title = WHAT_CHANGED_ON_DISK.format(what=self.call(self.store))
        if self.store.gone():
            self.message(SOMETHING_DELETED_S_CREATES.format(call=self.call(self.store, False)))
        elif live == self.doc.to_bytes() and Journal.names(self.store.target):
            # that save can still be taken back, and then these are the only edits left
            self.message(SAVE_GOT_CUT_OFF_THERE.format(title=title), bad=True)
        elif live == self.doc.to_bytes():
            self.store.rebase(live)
            if not self.modified():
                self.saved_all()
            self.message(AND_HAS_YOUR_EDITS.format(title=title), good=True)
        elif not self.store.modified(self.doc):
            why = self.refused(live)
            if why:
                self.message(BUT_THIS_IS_STILL_OLD.format(title=title, why=why), bad=True)
            elif self.confirm_change(title, [
                    SOMETHING_ELSE_EDITED.format(summary=summary(self.store.original, live)), "",
                    YOU_HAVE_NO_UNSAVED_EDITS + IN_IT * self.modified() + SO_NOTHING_GETS_LOST],
                    self.difference(self.store.original, live), {"l": LOAD_IT, "n": NOT_NOW}) == "l":
                self.load(live)
            else:
                self.message(THIS_IS_STILL_OLD_VERSION)
        else:
            both, why = self.combined(live)
            said, diff = SOMETHING_ELSE_EDITED.format(summary=summary(self.store.original, live)), self.difference(self.store.original, live)
            if both is None:
                self.confirm_change(title, [
                    [(CANT_BE_COMBINED.format(why=why), self.warn)], said, "",
                    YOU_CAN_CARRY],
                    diff, {"c": CARRY_ON})
            elif self.confirm_change(title, [
                    said, "", YOUR_UNSAVED_EDITS],
                    diff, {"k": KEEP_BOTH, "n": NOT_NOW}) == "k":
                self.combine(live, both)

    def load(self, live: bytes) -> None:
        """Switch to the version on disk. Only without unsaved edits to this file, and undo starts over."""
        before = list(self.doc.lines)
        checked, agreed = self.judge(live)[1], self.trust(live)
        self.replace_all(live)
        try:
            self.store.write(self.doc, loading=True)
        except OSError as e:
            self.revert(before, CANT_WRITE_WORKING_COPY.format(strerror=e.strerror))
            return
        self.store.rebase(live)
        self.agreed = agreed
        self.forget_steps()
        self.problems, self.changed, self.checked = [], None, checked
        self.refresh_rows()
        self.message(LOADED_NEW_VERSION, good=True)

    def forget_steps(self) -> None:
        """For when what's on disk replaced a file. Any older step, back or forth, could take that out again.

        What's still unsaved, in any file, becomes one step.
        """
        self.undos, self.redos, self.saved = [], [], 0
        self.marks = set()
        self.as_saved, was = {}, {}
        for store, doc in self.open_files():
            self.as_saved[id(doc)] = was[id(doc)] = self.reuse(doc, store.original)
        edited = [(d, was[id(d)]) for s, d in self.open_files() if s.modified(d)]
        if edited:
            (doc, lines), *others = edited
            self.undos = [Step(lines, [], Edit(YOUR_UNSAVED_EDITS_2), None, None, doc, tuple(others))]

    def combine(self, live: bytes, both: bytes) -> bool:
        """Our edits on top of the new version, as one step."""
        agreed, self.agreed = self.agreed, self.trust(both)
        if not self.apply(lambda: self.replace_all(both), None, every=True):
            self.agreed = agreed
            return False
        self.store.rebase(live)
        self.forget_steps()
        self.message(BOTH_ARE_IN_NOW if both != live else
                     NEW_VERSION_ALREADY_HAS, good=True)
        return True

    def included(self, name: str) -> bool:
        """Whether another file already has that alias. Says so if it does."""
        for row in self.rows:
            if row.doc is not self.doc and row.alias == name:
                self.message(IS_ALREADY.format(name=name, source=tilde(row.source or self.config.target)))
                return True
        return False

    def home_of_new(self, row: Row | None) -> Document:
        """The file a new host goes in: the highlighted one's, or the config itself if that's read-only or generated."""
        if row and row.source and not self.locked(row.doc) and not _GENERATED.search(row.doc.top_comment()):
            return row.doc
        return self.main

    def add(self) -> None:
        """Ask for an alias or a whole ssh command, until one works or they back out. Then open the new host's form."""
        name = ""
        while True:
            here = self.group_here()
            into = [fit(group_titles(self.doc)[here[0]], 20)] if here and here[0] >= 0 and not here[1] else []
            into += [fit(self.file_name(self.doc), 30)] if self.away else []
            where = IN_PATH.format(path=', '.join(into)) if into else ""
            name = self.prompt(NEW_HOST_ALIAS_SHORT_NAME.format(where=where), name, ALIAS,
                               SHORT_NAME_YOU_MAKE_UP +
                               IT_GOES_IN_M_MOVES.format(file_name=self.file_name(self.doc)) * any(
                                   not self.locked(d) for d in self.other_files()) +
                               OR_PASTE_SSH_COMMAND) or ""
            if not name:
                return
            try:
                login = read_command(name)
            except ValueError as e:
                self.message(str(e))
                continue
            if login:
                if self.add_command(login):
                    return
                continue
            if self.included(name):
                continue
            if self.apply(self.in_group(lambda: add_host(self.doc, name), name), name, Edit(ADDING_NAME.format(name=name), ADDED_NAME.format(name=name))):
                self.open_new(name)
                return

    def open_new(self, name: str) -> None:
        """Select the host that was just added and open its form on the address."""
        self.focus, self.filter = next(r for r in self.rows if r.alias == name and r.doc is self.doc), ""
        self.edit_block(self.doc, own_block(self.doc, name, self.lone_names()).index, name, at=2)

    # hosts from ssh commands

    def usable(self, login: Login, here: bool) -> Login:
        """Fit it to this machine. here: relative paths may be from the current folder."""
        options, dropped = dict(login.options), list(login.dropped)
        keys = []
        for path in filter(None, options.pop("identityfile", [])):  # -o 'IdentityFile ""' is no key at all
            if path.lower() != "none" and path[0] not in "/~%$":  # a config is no use with those
                full = os.path.join("~/.ssh", path)
                if here and os.path.isfile(path):
                    full = tilde(os.path.abspath(path))
                if not os.path.isfile(os.path.expanduser(full)) and os.path.isfile(os.path.expanduser(f"~/{path}")):
                    full = os.path.join("~", path)  # that's where they typed it
                if not os.path.isfile(os.path.expanduser(full)):
                    dropped.append(KEY_NOT_IN_SSH_PICK.format(path=path, more=OR_THIS_FOLDER if here else ''))
                    continue
                path = os.path.normpath(full).replace("%", "%%")  # it's there by that name, so no % is a token
            keys.append(path)
        if keys:
            options["identityfile"] = keys
        for name in options if here else ():
            if name.lower() == "certificatefile" or name.lower().endswith("knownhostsfile"):
                # those only work from this folder too
                paths = [[p] for p in options[name]] if name.lower() == "certificatefile" else [split_args(p) for p in options[name]]
                full_ones = [[tilde(os.path.abspath(p)).replace("%", "%%") if p and p[0] not in "/~%$" and os.path.isfile(p) else p
                              for p in ps] for ps in paths]
                if full_ones != paths:
                    options[name] = [ps[0] if name.lower() == "certificatefile" else " ".join(map(quote_arg, ps)) for ps in full_ones]
        order = list(login.options)
        for name in [n for n in options if n not in FIELD or n in self.hidden]:
            old = next((k for k, new in RENAMED.items() if new == name.lower()), "")
            old = {"pubkeyacceptedkeytypes": "PubkeyAcceptedKeyTypes", "hostbasedkeytypes": "HostbasedKeyTypes"}.get(old, old)
            if option_hint(name) and old and not option_hint(old):
                options[old] = options.pop(name)  # the same thing to an older ssh
                order[order.index(name)] = old
            elif option_hint(name):
                del options[name]
                dropped.append(YOUR_SSH_DOESNT_HAVE_IT.format(name=name))
        return login._replace(options={k: options[k] for k in order if k in options}, dropped=dropped)

    @staticmethod
    def left_out(login: Login) -> str:
        """What usable() and read_command() had to drop, as a sentence. Empty if nothing."""
        return LEFT_OUT.format(dropped=', '.join(login.dropped)) if login.dropped else ""

    def settings(self, login: Login) -> list[list[tuple[str, int]]]:
        """The options it would set, a line for each value, laid out like in the form."""
        # what runs programs here goes first, so it's never what doesn't fit
        order = sorted(login.options, key=lambda k: option_key(k) not in RUNS)
        rows = [(FIELD[k].label if k in FIELD else k, v, option_key(k) in RUNS) for k in order for v in login.options[k]]
        return [[(pad(label, LABEL - 1) + " ", self.warn if runs else self.dim), (value, 0)] for label, value, runs in rows]

    def new_options(self, name: str, login: Login) -> dict[str, list[str]]:
        """What to write for a new host. Leaves the address out if the config already has one for that name."""
        if login.options.get("hostname") != [name] or not self.ledger().winner(name, "hostname"):
            return login.options
        return {k: v for k, v in login.options.items() if k != "hostname"}

    def add_command(self, login: Login, here: bool = True) -> bool:
        """Ask for an alias, add the host and open its form. False if they back out.

        here is as for usable(): it's a command they just typed, not one from the history.
        """
        login = self.usable(login, here)
        row = find_login(self.rows, login)
        if row and row.alias:  # find_login() only returns ones that have it
            named = row.alias == login.name
            there: dict[str, list[str]] = {"hostname": [row.hostname or row.alias], "user": [row.user],
                                           "port": get_values(row.block, "port")
                                           or inherited(row.doc, row.block, "port", row.alias, self.near(row.doc, row.block, row.alias))[0]}
            goes = GOES_TO.format(alias=row.alias, text=login._replace(options={k: v for k, v in there.items() if any(v)}).text)
            lines: list[Text] = [IS_ALREADY_ALIAS.format(alias=row.alias, goes=goes) if named else goes]
            actions = {"o": OPEN_ALIAS.format(alias=fit(row.alias, 20)), **({} if named else {"a": ADD_ANOTHER}), "c": CANCEL}
            answer = self.confirm(YOU_ALREADY_HAVE, lines, actions)
            if answer == "o":
                self.focus, self.filter = row, ""
                self.command("e", row)
                return True
            if answer == "c":
                return False
        name = suggest_alias(self.doc, login, {r.alias for r in self.rows if r.alias})
        self.message(self.left_out(login))
        while True:
            name = self.prompt(ALIAS_FOR.format(text=login.text), name, WHAT_IT_SETS, self.settings(login)) or ""
            if not name:
                return False
            if self.included(name):
                continue
            options = self.new_options(name, login)
            before = self.ledger()
            before.gets(login.name)
            if self.apply(self.in_group(lambda: add_login(self.doc, name, options), name), name,
                          Edit(ADDING_NAME.format(name=name), ADDED_NAME.format(name=name))):
                if "proxyjump" in login.options and not self.note:
                    self.check_jump(login.options["proxyjump"][0], new=True)
                own = {option_key(k) for k in options}
                if login.options.get("hostname") == [login.name] and before.winner(login.name, "hostname"):
                    own.discard("hostname")  # the config sends that name somewhere else
                own |= {RIVAL[k] for k in own if k in RIVAL}
                lost = {k: v for k, v in differences(before, login.name, self.ledger(), name).items()
                        if k not in own} if name != login.name else {}
                if lost and not self.note:
                    self.message(ADDED_BECAUSE_OF_ITS_NAME.format(name=name, name2=login.name, values='; '.join(lost.values())))
                if not self.note:
                    self.message(ADDED_CHANGE.format(name=name), good=True)
                self.open_new(name)
                return True

    def add_commands(self, logins: list[Login]) -> bool:
        """Several at once, with the aliases we'd suggest."""
        named: dict[str, Login] = {}
        taken = {r.alias for r in self.rows if r.alias}
        for login in logins:
            alias = suggest_alias(self.doc, login, taken)
            taken.add(alias)
            named[alias] = self.usable(login, False)
        wide = min(30, max(map(cells, named)))
        lines: list[Text] = [f"{pad(alias, wide)}  {login.text}" for alias, login in named.items()]
        runs = [ALSO_GETS.format(a=a, k=k, v=v) for a, login in named.items() for k, values in login.options.items()
                if option_key(k) in RUNS for v in values]
        if runs:  # on top, or it's what doesn't fit
            lines = [*([(line, self.warn)] for line in runs), "", *lines]
        lost = list(dict.fromkeys(d for login in named.values() for d in login.dropped))
        lines += ["", THESE_ARE_ALIASES_THEY_GET]
        lines += ["", LEFT_OUT.format(dropped=', '.join(lost))] if lost else []  # plain, confirm() would open there
        if self.confirm(ADD_HOSTS.format(named=len(named)), lines, {"y": ADD, "n": CANCEL}) != "y":
            return False

        each = {alias: self.new_options(alias, login) for alias, login in named.items()}

        def change() -> None:
            add_logins(self.doc, each)
        first = next(iter(named))
        if not self.apply(self.in_group(change, *named), first, Edit(ADDING_HOSTS.format(named=len(named)), ADDED_HOSTS.format(named=len(named))), every=True):
            return False
        self.focus, self.filter = next(r for r in self.rows if r.alias == first and r.doc is self.doc), ""
        if not self.note:
            self.message(ADDED_HOSTS_S_SAVES_THEM.format(named=len(named)), good=True)
        return True

    def add_from_history(self) -> None:
        """Offer hosts from shell history that aren't in the config."""
        files = history_files()
        if not files:
            self.message(NO_SHELL_HISTORY_FOUND_SSHCFG)
            return
        lines: list[Text] = [tilde(path) for path in files]
        lines += ["", ONLY_COMMANDS_STARTING]
        if self.confirm(READ_TO_FIND_HOSTS.format(these_this=THESE if len(files) > 1 else THIS), lines,
                        {"y": READ, "n": CANCEL}) != "y":
            return
        found, secret, errors = read_history(files)
        new, have = [], []
        index: dict[str | None, list[Row]] = {}  # by alias and by where they lead
        for r in self.rows:  # years of history against a big config
            for name in {r.alias, leads_to(r)}:
                index.setdefault(name, []).append(r)
        for f in found:
            address = f.login.options["hostname"][0].lower()
            row = find_login(index.get(f.login.name, []) + index.get(address, []), f.login)
            if row and row.alias:
                have.append(row.alias)
            else:
                new.append(f)
        have = list(dict.fromkeys(have))
        notes = [CANT_READ_E.format(e=e) for e in errors]
        if have:
            notes.append(ALREADY_IN_CONFIG.format(have=', '.join(have[:3]))
                         + (AND_MORE.format(names=len(have) - 3) if len(have) > 3 else "") + ".")
        if secret:
            notes.append(SKIPPED_COMMAND_THAT_MAY_HAVE.format(secret=secret, s='s' * (secret > 1), them_it=THEM if secret > 1 else IT))
        self.message(" ".join(([] if new else [NO_NEW_HOSTS]) + notes))
        if new:
            self.pick_found(new)

    def pick_found(self, found: list[Found]) -> None:
        """Pick from the hosts in shell history and add them, one with its form or several at once."""
        at, find, typing = 0, "", False
        ticked: set[int] = set()  # indexes into found
        used = [(ONCE if f.count == 1 else BLOCKS_TIMES.format(blocks=f.count), days_ago(f.last) if f.last else "") for f in found]
        table: list[tuple[str, ...]] = [(SERVER_WORD, USED, LAST if any(last for _, last in used) else "")]
        table += [(f.login.text, *u) for f, u in zip(found, used)]
        shown = list(range(len(found)))
        tall = min(PREVIEW, max(len(self.settings(f.login)) + bool(f.login.dropped) for f in found))
        fitted: dict[int, Login] = {}  # only for rows they get to, it can mean asking ssh

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The screen around the list, with what the selected host would set. Reads each command once."""
            enter = ENTER_ADD_PICKED.format(ticked=len(ticked)) if ticked else ENTER_ADD
            footer = ESC_SHOW.format(enter=enter) if typing else \
                SPACE_PICK_SEVERAL_FIND_ESC.format(enter=enter, show_all_back=SHOW_ALL if find else BACK)
            i = shown[next(n for n, x in enumerate(items) if x is item)] if item else None
            if i is not None and i not in fitted:
                fitted[i] = self.usable(found[i].login, False)
            login = fitted[i] if i is not None else None
            # wrapped, or they can't read what the list of settings is missing
            left = [[(ln, self.warn)] for ln in wrap(self.left_out(login), self.scr.getmaxyx()[1] - 3)] if login and login.dropped else []
            help: str | list[Text] = [*left, *self.settings(login)] if login else ""
            sub = TICKED_PICKED.format(ticked=len(ticked)) if ticked else ""
            y, height = self.frame(HOSTS_FROM_YOUR_SHELL_HISTORY, footer, "" if find or typing else sub,
                                   login.text if login else "", help, tall)
            if find or typing:
                x = self.put(1, FIND_PART, self.accent, 1)
                x = self.put(1, cut_start(find, self.scr.getmaxyx()[1] - x - 2), 0, x)
                if typing:
                    self.caret = 1, x
            self.put(y, head if item else NOTHING_MATCHES, self.dim if item else 0, 7 if item else 3)
            return y + 1, 1, height - 1, self.scr.getmaxyx()[1] - 2

        with self.layer():
            while True:
                words = find.lower().split()
                shown = [i for i, f in enumerate(found) if all(w in f.login.text.lower() for w in words)]
                widths = column_widths(table, self.scr.getmaxyx()[1] - 10)
                rows = [(" " * GAP).join(pad(c, n) for c, n in zip(cols, widths)) for cols in table]
                head = rows[0]
                items = [Item(f"[{'*' if i in ticked else ' '}] {rows[i + 1]}") for i in shown]
                at, key = self.menu(items, paint, at, typing)
                if key in ENTER:
                    typing = False
                    # like with keys, they mean the one they're on unless they've been ticking boxes
                    picks = sorted(ticked) or shown[at:at + 1]
                    logins = [found[i].login for i in picks]
                    if logins and (self.add_commands(logins) if len(logins) > 1 else
                                   self.add_command(logins[0], False)):
                        return
                elif key == ESC:
                    if not (find or typing):
                        return
                    at, find, typing = shown[at] if shown else 0, "", False
                elif typing:
                    if self.typed(find, key) != find:
                        find, at = self.typed(find, key), 0
                elif key == " " and shown:
                    ticked ^= {shown[at]}
                elif key == "/":
                    find, at, typing = "", 0, True

    def copy(self, row: Row) -> None:
        """Ask for an alias and add a host with the same settings, then open its form."""
        if not row.alias:
            self.message(CAN_ONLY_COPY_SINGLE_HOST.format(label=row.label))
            return
        index, name = row.block.index, row.alias
        while True:
            name = self.prompt(COPY_NEW_ALIAS.format(alias=row.alias), name, ALIAS,
                               NEW_HOST_STARTS_WITH_SAME) or ""
            if not name:
                return
            before = self.ledger()
            before.gets(row.alias)  # it reads the blocks only once, so have it do that now
            if not all(map(self.open_file, self.naming({row.alias: [row.alias, name]}))):
                return
            if not self.included(name) and self.apply(
                    lambda: self.follow_names(lambda: copy_host(
                        self.doc, self.doc.blocks()[index], name), {row.alias or "": [row.alias or "", name]}),
                    name, Edit(COPYING_TO.format(alias=row.alias, name=name), COPIED_TO.format(alias=row.alias, name=name))):
                other = self.by_name(before, row.alias, name)
                if other and not self.note:
                    self.message(other)
                elif row.note and not self.note:
                    self.message(NOTE_CAME_ALONG_CHANGE.format(name=name))
                self.open_new(name)
                return

    def dependents(self, aliases: list[str], block: Block, rest: list[str] = []) -> list[Block]:
        """Blocks that jump through an alias nobody else provides. rest is what block keeps."""
        blocks = self.doc.blocks()
        lists = {b.index for b in name_lists(blocks, self.lone_names())}  # don't make it a host
        others = self.other_names() | {p for b in blocks if b.index != block.index and b.index not in lists for p in b.patterns}
        found = {b.index: b for a in aliases if a not in others and not host_matches(rest, a)
                 for b in jumpers(self.doc, a)}
        return [b for b in found.values() if b.index != block.index]

    def leaving(self, aliases: list[str], doomed: Container[int]) -> dict[str, list[str]]:
        """For follow_names: the aliases that are gone once these blocks don't have them anymore."""
        blocks = self.doc.blocks()
        lists = {b.index for b in name_lists(blocks, self.lone_names())}
        left = {p for b in blocks if b.index not in doomed and b.index not in lists for p in b.patterns}
        return {a: [] for a in aliases if a not in left | self.other_names()}

    def loosely(self, alias: str, block: Block) -> bool:
        """Whether a wildcard in another block covers alias. Might be enough to connect, can't tell."""
        return any(b.index != block.index and b.patterns != ["*"] and host_matches(b.patterns, alias)
                   for b in self.doc.blocks())

    @staticmethod
    def block_names(blocks: list[Block]) -> str:
        """For messages: the first three, then how many more."""
        names = [" ".join(b.patterns) or (MATCH_VALUE.format(value=b.header.value) if b.header else TOP_OF_FILE) for b in blocks]
        return ", ".join(names[:3]) + (AND_MORE.format(names=len(names) - 3) if len(names) > 3 else "")

    def who_jumps(self, blocks: list[Block]) -> str:
        """The start of a sentence, like "web1, web2 jump through"."""
        return BLOCK_NAMES_JUMP_S_THROUGH.format(block_names=self.block_names(blocks), s='s' * (len(blocks) == 1))

    def delete(self, row: Row) -> None:
        """Ask, then delete the host. If its block has other aliases only this name goes."""
        if row.block.kind == "match":
            self.message(MATCH_BLOCKS_ARE_READ)
            return
        index, names = row.block.index, row.block.patterns
        # other aliases may need the block, then only the name goes
        rest = [n for n in names if n != row.alias]
        behind = self.dependents([row.alias], row.block, rest) if row.alias else []
        gone_names = self.leaving([row.alias] if row.alias else [], {index})
        if row.alias in gone_names and not host_matches(rest, row.alias):  # or it's still there for them
            behind += [b for _, b in self.far_jumpers(row.alias)]
        will = MAY if behind and row.alias and self.loosely(row.alias, row.block) else WILL
        warning: list[Text] = [[(IT_AND_STOP_WORKING.format(who_jumps=self.who_jumps(behind), will=will), self.warn)],
                               ""] if behind else []
        gone = DELETED_U_BRINGS_IT_BACK.format(label=row.label)
        far = self.naming(gone_names)
        if far and not all(map(self.open_file, far)):
            return
        if row.alias and any(not n.startswith("!") for n in rest):
            if self.confirm(REMOVE_ALIAS.format(alias=row.alias), warning + [ITS_SETTINGS_STAY_FOR.format(rest=' '.join(rest))],
                            {"y": REMOVE, "n": CANCEL}) == "y" and self.apply(
                    lambda: self.follow_names(lambda: set_patterns(
                        self.doc, self.doc.blocks()[index], rest), gone_names), None, Edit(REMOVING_ALIAS.format(alias=row.alias), REMOVED_ALIAS.format(alias=row.alias), "remove", row.alias),
                    row):
                self.message(gone, good=True)
            return
        lines: list[Text] = [ln.raw.rstrip("\r\n") for ln in delete_lines(self.doc, row.block)]
        also = self.shared_with_nobody(gone_names, {index})
        if also:
            lines += ["", AND_WHAT_ONLY_IT_STILL]
            lines += [ln.raw.rstrip("\r\n") for ln in also]
        if any(ln.key == "include" for ln in row.block.options):
            lines = [THIS_ALSO_REMOVES_INCLUDE, ""] + lines
        actions = {"y": DELETE, "n": CANCEL}
        if self.confirm(DELETE_LABEL.format(label=row.label), warning + lines, actions) == "y" and self.apply(
                lambda: self.follow_names(lambda: delete_block(
                    self.doc, self.doc.blocks()[index]), gone_names), None, Edit(DELETING_LABEL.format(label=row.label), DELETED_LABEL.format(label=row.label)), row):
            self.message(gone + self.another_one([row.alias] if row.alias else []), good=True)

    def shared_with_nobody(self, new: Mapping[str, list[str]], but: Container[int]) -> list[Line]:
        """The shared settings that go along with the last host they're for. new is from leaving(), but the blocks that
        go anyway."""
        return [ln for b in name_lists(self.doc.blocks(), self.lone_names())
                if b.index not in but and all(new.get(p) == [] for p in b.patterns) for ln in delete_lines(self.doc, b)]

    def another_one(self, names: list[str]) -> str:
        """What to say if a deleted host has another block, "" if not."""
        left = [r for r in self.rows if r.alias in names]
        if not left:
            return ""
        header = left[0].block.header
        where = IN_SOURCE.format(source=tilde(left[0].source)) if left[0].source else ON_LINE_LINENO.format(lineno=left[0].doc.lineno(header)) if header else LEFT
        return THERES_ANOTHER.format(alias=left[0].alias, where=where)

    # order and groups

    def group_here(self) -> tuple[int, bool] | None:
        """Where a new host belongs going by the highlighted one: its group's number, -1 for above all groups.

        With True it's in no group, below the "end of" heading of that one. None if there's nothing to go by.
        """
        row = self.focus
        if not row or row.doc is not self.doc or not row.alias or not any(r.group for r in self.rows if r.doc is self.doc):
            return None
        closed = -1
        for part in split_parts(self.doc):
            if part.kind in ("heading", "close"):
                closed = part.group if part.kind == "close" else -1
            elif part.block and part.block.header is row.block.header:
                return (closed, True) if part.group < 0 <= closed else (part.group, False)
        return None

    def in_group(self, change: Change, *names: str) -> Change:
        """The edit that adds these hosts, and then puts them in the group they're in now."""
        here = self.group_here()

        def both() -> None:
            """Add them, then move them together. The ones that move go in the order of names."""
            change()
            group, closed = here or (-1, False)
            for name in join_group(self.doc, names, group, closed, self.lone_names()) if here else []:
                if group >= 0 and not closed:
                    self.message(ISNT_IN_WILDCARD_OR_MATCH.format(name=name, group_titles=group_titles(self.doc)[group]))
        return both

    def move_hosts(self, rows: list[Row]) -> None:
        """What m does: move the blocks of these rows up and down until they like it. One undo step.

        Enter keeps the new place, after asking if that changes what ssh does. g and r are for groups.
        """
        for row in rows:
            if row.block.kind != "host":
                self.message(MATCH_BLOCKS_ARE_READ)
                return
        if not rows:
            self.message(NO_HOST_TO_MOVE)
            return
        moving = {r.block.index for r in rows}
        blocks = [b for b in self.doc.blocks() if b.index in moving]
        names = [block_label(b) or HOST_WITHOUT_NAME_2 for b in blocks]
        name = names[0] if len(names) == 1 else count_hosts(len(names))
        home = plan = MovePlan(self.doc, moving, (), self.lone_names())
        docs = {id(d): d for d in [self.main] + [s.doc for s in self.sources if s.listed]}
        # a block with an Include could end up in the file it includes, and take that out of the config
        stuck = any(ln.key == "include" for b in blocks for ln in b.options)
        files = [d for d in docs.values() if d is self.doc or not (stuck or self.locked(d))]
        check = self.move_check(home, plan)
        at, title = plan.start, ""  # title is for a group that isn't there yet
        with self.layer() as layer:
            while True:
                at, key = self.pick_place(layer, plan, check, at, title, name, files)
                if key == ESC:
                    return
                n = next(n for n, d in enumerate(files) if d is plan.doc)
                if key == "f" and len(files) == 1:
                    self.message(HAS_INCLUDE if stuck else
                                 THERES_NO_OTHER_FILE)
                    continue
                if key == "f":
                    to = self.choose(MOVE_TO_FILE, [self.file_name(d) for d in files], n, FILES,
                                     EVERY_FILE_WITH_HOSTS)
                else:  # past the last place, or the first
                    to = n + 1 if key == curses.KEY_DOWN else n - 1 if key == curses.KEY_UP else None
                if to is not None and to != n:
                    plan = home if files[to] is self.doc else MovePlan(
                        files[to], set(), home.moving, lone_names(self.sources, files[to], self.main))
                    check, title = self.move_check(home, plan), ""
                    at = 0 if key == curses.KEY_DOWN else len(plan.anchors) if key == curses.KEY_UP else \
                        plan.end_of(-1) if plan.guests else plan.start
                elif key == "g":
                    at, title = self.pick_group(plan, at, title)
                elif key == "r" and title:
                    title = self.name_group(plan, NAME_OF_NEW_GROUP, title) or title
                elif key == "r":
                    done = False
                    if self.open_file(plan.doc):
                        with self.editing(plan.doc):
                            done = self.ask_rename(plan.group_at(at))
                    elif self.outlived(plan.doc):
                        return
                    if done:
                        home = MovePlan(self.doc, moving, (), self.lone_names())
                        plan = MovePlan(plan.doc, set(), home.moving, lone_names(
                            self.sources, plan.doc, self.main)) if plan.guests else home
                        check = self.move_check(home, plan)
                elif key in ENTER and self.keep_place(home, plan, check, at, title, name, rows[0]):
                    return

    def move_check(self, home: MovePlan, plan: MovePlan) -> Callable[[int, str], tuple[dict[str, list[str]], list[str]]]:
        """What tells what a place in plan changes for ssh, see OrderCheck.changes(). It gets the place and title.

        home is the plan for the file the hosts are in now, and can be the same one.
        """
        moved = [p.block for p in home.moving if p.block]
        if plan is home:
            order, ours = OrderCheck(self.doc, self.sources), {b.index for b in moved}
            return lambda at, title: order.changes(plan.order(at), ours)
        # one can be new since we read the config
        far = FarCheck(self.main, os.path.join(ssh_home(), ".ssh"), lambda path: self.files.get(path) or self.read_file(path),
                       moved)

        def changes(at: int, title: str) -> tuple[dict[str, list[str]], list[str]]:
            """Try it on copies of both files."""
            try:
                return far.changes({id(home.doc): Document(home.leave()), id(plan.doc): Document(plan.take(at, title))})
            except ValueError as e:
                return {}, [str(e)]
        return changes

    def keep_place(self, home: MovePlan, plan: MovePlan, check: Callable[[int, str], tuple[dict[str, list[str]], list[str]]],
                   at: int, title: str, name: str, row: Row) -> bool:
        """Make the move they picked. False if they'd rather look for another place.

        home, plan and check are as for move_check(), at and title as for MovePlan.take(). name is what to call the
        hosts, row the one to select.
        """
        if at == plan.start and plan.together and not title:
            self.message(STAYS_WHERE.format(name=name) if len(plan.moving) == 1 else STAY_WHERE_THEY_WERE.format(name=name))
            return True
        found, maybe = check(at, title)
        lines: list[Text] = [f"{', '.join(names)}: {what}" for what, names in found.items()]
        lines += [""] * bool(lines and maybe) + maybe
        if lines and self.confirm(THIS_CHANGES_WHAT_SSH_DOES if found else THIS_MAY_CHANGE_WHAT_SSH, [
                *lines, "", SSH_TAKES_FIRST_VALUE],
                {"y": MOVE_ANYWAY, "n": PICK_ANOTHER_PLACE}) == "n":
            return False
        if not self.open_file(plan.doc):
            return self.outlived(plan.doc)
        group = title or next(iter(plan.titles[plan.group_at(at):][:1]), "") * (plan.group_at(at) >= 0)
        was = plan.titles[plan.moving[0].group] if plan.moving[0].group >= 0 else ""
        what = OLD_TO_NEW.format(old=name, new=group) if group and (title or group != was) else name
        if plan.guests:
            what = NAME_TO_GROUP_FILE_NAME.format(name=name, group=group + IN if group else '', file_name=self.file_name(plan.doc))

        def change() -> None:
            """The move, in one file or both."""
            if plan.guests:
                home.doc.lines[:], plan.doc.lines[:] = home.leave(), plan.take(at, title)
            else:
                self.doc.lines[:] = plan.take(at, title)
        marked, old = self.marked(), self.rows
        if self.apply(change, row.alias, Edit(MOVING_WHAT.format(what=what), MOVED_WHAT_DONE.format(what=what), "move"), row, every=True):
            self.mark_again(marked, old)
            took = {id(ln) for p in plan.moving for ln in p.lines}  # another host there can have the same alias
            self.focus = next((r for r in sorted(self.rows, key=lambda r: id(r.block.header) not in took)
                               if r.label == row.label and r.doc is plan.doc), self.focus)
            if not self.note:
                sorted_by = {"name": BY_NAME, "recent": BY_LAST_USE}.get(self.recent.order if self.recent else "")
                hint = LIST_IS_SORTED_O_SHOWS.format(sorted_by=sorted_by) if sorted_by else ""
                them = IT if len(plan.moving) == 1 else THEM
                self.message(MOVED_U_PUTS_BACK.format(what=what, them=them, hint=hint), good=True)
            return True
        return False

    def outlived(self, doc: Document) -> bool:
        """Whether a file changed on disk and we read it again, so what's planned with this version is off."""
        return doc is not self.main and not any(d is doc for d in self.files.values())

    def pick_place(self, layer: Layer, plan: MovePlan, check: Callable[[int, str], tuple[dict[str, list[str]], list[str]]],
                   at: int, title: str, name: str, files: list[Document]) -> tuple[int, Press]:
        """Show the whole file with the hosts in the place at, and move them until some other key comes.

        Returns the place and that key. That's Up or Down if they want to go on in the file before or after this one.
        title is for a group that's still to be made, name for the hosts, files are all they can go to.
        """
        label: dict[int, tuple[str, ...]] = {}  # by id() of the Host line
        for r in self.rows:
            if r.doc in (self.doc, plan.doc):
                label.setdefault(id(r.block.header), (block_label(r.block) or r.label, *r.text()[1:]))
        for b in plan.order(at):  # a Host line with nothing but !names has no row
            label.setdefault(id(b.header), (block_label(b),))
        page, here = 1, next(n for n, d in enumerate(files) if d is plan.doc)
        columns = (ALIAS, ADDRESS, USER, KEY)
        drawn: dict[tuple[int, int], str] = {}  # label's key and screen width to its row, the last width only
        said: dict[int, list[Text]] = {}  # by place
        places = plan.places(bool(title))
        footer = self.footer("move", when=("files",) * (len(files) > 1))

        def effect(width: int) -> list[Text]:
            """What this place means to ssh, for the bottom of the screen."""
            if at not in said:
                found, maybe = check(at, title)
                text = [f"{few(names)}: {what}" for what, names in found.items()] + maybe
                said[at] = [[(line, self.warn)] for t in text[:PREVIEW] for line in wrap(t, width)] or [
                    line for line in wrap(ORDER_ONLY_MATTERS_TO_SSH, width)]
                if at == places[-1] and here + 1 < len(files):
                    said[at].append(DOWN_GOES.format(file_name=self.file_name(files[here + 1])))
                if at == places[0] and here:
                    said[at].append(UP_GOES.format(file_name=self.file_name(files[here - 1])))
            return said[at]

        def listed(width: int) -> tuple[list[tuple[str, Text]], int, int]:
            """Every line of the list with its kind, and where the hosts being moved start and end."""
            if (-1, width) not in drawn:
                wide = column_widths([columns] + [c for c in label.values() if any(c[1:])], width)
                drawn.clear()
                drawn.update({(i, width): Finder.line(c, wide) for i, c in [(-1, columns), *label.items()]})
            many = len(plan.moving)
            out: list[tuple[str, Text]] = []

            def head(text: str) -> None:
                out.extend([("", "")] * bool(out) + [("head", text)])

            def add(part: Part, kind: str) -> None:
                """One anchor or moving host."""
                if part.kind == "heading":
                    head(part.title)
                elif part.kind == "close":
                    head(NO_GROUP)
                elif part.block:
                    out.append((kind, drawn[id(part.block.header), width]))
            for part in plan.anchors[:at]:
                add(part, "")
            if title:
                head(title)
            start = len(out)
            if many > 1 and many > page // 2:  # so there's something left to see around them
                named = few([block_label(p.block) for p in plan.moving if p.block])
                out.append(("move", f"{count_hosts(many)}: {named}"))
            else:
                for part in plan.moving:
                    add(part, "move")
            end = len(out)
            for part in plan.anchors[at:]:
                add(part, "")
            return out, start, end

        def draw() -> None:
            """The screen, scrolled so there's a bit of the list on both sides of the hosts."""
            nonlocal page
            self.painting = layer.paint
            h, w = self.scr.getmaxyx()
            y, height = self.frame(FILE_NAME_MOVE_NAME.format(file_name=self.file_name(plan.doc), name=name), footer, (
                                   FROM_TO.format(file_name=self.file_name(self.doc), file_name2=self.file_name(plan.doc)) if plan.guests else
                                   IN_ORDER_OF_FILE) + MARKED_HOSTS_TOGETHER * (len(plan.moving) > 1),
                                   WHAT_IT_CHANGES, effect(w - 3), 2)
            page = max(1, height - 1)
            lines, start, end = listed(w - 6)
            self.put(y, drawn[-1, w - 6], self.dim, 3)
            top = min(layer.top, max(0, len(lines) - page))
            around = min(2, max(0, page - (end - start)) // 2)
            top = scroll_top(max(0, start - around), top, page)
            top = scroll_top(start, scroll_top(min(len(lines), end + around) - 1, top, page), page)
            layer.top, self.anchor = top, y + 1 + start - top
            for n, (kind, text) in enumerate(lines[top:top + page], y + 1):
                if kind == "head":
                    self.put(n, cut(text, w - 4), self.accent, 1, w - 3)
                elif text:
                    self.bar(n, Item(text), 1, w - 2, kind == "move")
            if top + page < len(lines):
                self.put(y + page, "v", self.dim, w - 2)
            if top:
                self.put(y + 1, "^", self.dim, w - 2)

        layer.paint = draw
        ends = {plan.end_of(g) for g in range(-1, len(plan.titles))}
        stops = [i for i, p in enumerate(places) if title or p in ends]
        while True:
            key = self.ask()
            if key is None:
                continue
            self.note = ""
            n, half = places.index(at), max(1, page // 2)
            step = {curses.KEY_UP: -1, curses.KEY_DOWN: 1, "k": -1, "j": 1, CTRL_P: -1, CTRL_N: 1, WHEEL_UP: -1, WHEEL_DOWN: 1,
                    curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page, "\x02": -page, "\x06": page,
                    "\x15": -half, "\x04": half, curses.KEY_HOME: -len(places), curses.KEY_END: len(places),
                    "\t": next((i for i in stops if i > n), n) - n,
                    curses.KEY_BTAB: next((i for i in reversed(stops) if i < n), n) - n}.get(key)
            # only one step at a time leaves the file, not Home or a page that happens to be that short
            if key in (curses.KEY_DOWN, "j", CTRL_N, WHEEL_DOWN) and n + 1 == len(places) and here + 1 < len(files):
                return at, curses.KEY_DOWN
            if key in (curses.KEY_UP, "k", CTRL_P, WHEEL_UP) and not n and here:
                return at, curses.KEY_UP
            if step is not None:
                at = places[max(0, min(n + step, len(places) - 1))]
            elif key == "?":
                self.show_help("move")
            elif key in UNDO:
                self.message(NOTHING_HAS_MOVED_YET_ESC)
            elif key in ENTER or key in (ESC, "f", "g", "r"):
                return at, key
            else:
                self.capital(key)

    def pick_group(self, plan: MovePlan, at: int, title: str) -> tuple[int, str]:
        """Ask for a group. Returns the place at its end, or a place for a new one and its title."""
        count = Counter(p.group for p in plan.anchors if p.hosts)
        mine = {p.group for p in plan.moving}
        options = [f"{t}  {count_hosts(count[n]) if count[n] else ONLY_WHAT_YOU_MOVE if n in mine and not plan.guests else EMPTY}" for n, t in enumerate(plan.titles)]
        options += [NO_GROUP] * bool(plan.titles)
        n: int | None = len(options)
        if options:
            here = plan.group_at(at)
            n = self.choose(MOVE_TO_GROUP, options + [NEW_GROUP],
                            None if title else here if here >= 0 else len(plan.titles), GROUPS_WORD,
                            GROUP_IS_HEADING_IN_CONFIG)
        if n is None:
            return at, title
        if n < len(plan.titles):
            return plan.end_of(n), ""
        if n < len(options):
            return plan.end_of(-1), ""
        new = self.name_group(plan, NEW_GROUP_2, "")
        return (at if title else plan.new_place(), new) if new else (at, title)

    def name_group(self, plan: MovePlan, ask: str, name: str) -> str | None:
        """Ask what to call a new group until it's a name that works as a heading. None if they back out.

        ask is the question, name what's filled in already.
        """
        while True:
            name = self.prompt(ask, name, NAME, LIKE_WORK_OR_PRODUCTION) or ""
            if not name:
                return None
            try:
                plan.take(plan.new_place(), name)
                return " ".join(name.split())
            except ValueError as e:
                self.message(str(e))

    def ask_rename(self, group: int) -> bool:
        """Rename a group, its own undo step. False if nothing changed."""
        if group < 0:
            self.message(IT_ISNT_IN_GROUP_HERE)
            return False
        old = group_titles(self.doc)[group]
        new = old
        while True:
            new = self.prompt(RENAME_GROUP.format(old=old), new, NAME,
                              CHANGES_HEADING_IN_CONFIG) or ""
            if not new or new == old:
                return False
            if self.apply(lambda: rename_group(self.doc, group, new), None, Edit(RENAMING_GROUP.format(old=old, new=new), RENAMED_GROUP_TO.format(old=old, new=new), "rename")):
                self.message(RENAMED_GROUP_TO_U.format(old=old, new=new), good=True)
                return True
            if not self.note:
                return False

    # backups

    def pick_backups(self, row: Row | None) -> None:
        """show_backups(), after asking for which file if several have some. row is the highlighted one."""
        docs = [d for d in [self.main, *{id(s.doc): s.doc for s in self.sources if s.listed}.values()] if not self.locked(d)]
        paths = {id(d): path for path, d in self.files.items()}
        have = []
        for d in docs:
            with suppress(OSError):
                if Store.backups_of(self.link_to(paths[id(d)]) if id(d) in paths else self.config.path):
                    have.append(d)
        n: int | None = 0
        if len(have) > 1:
            n = self.choose(BACKUPS_OF_WHICH_FILE, [self.file_name(d) for d in have], next(
                (i for i, d in enumerate(have) if row and d is row.doc), 0), BACKUPS,
                EACH_FILE_HAS_ITS_OWN)
        if n is not None:
            self.in_file(have[n] if have else self.main, self.show_backups)

    def show_backups(self) -> None:
        """Look through the old versions, bring back one or a single host from it, or delete some."""
        at, current, find = 0, "", ""
        # by file, so a second look is free
        texts: dict[tuple[tuple[int, ...], tuple[int, ...] | bytes | None], tuple[str, str]] = {}
        diffs: dict[tuple[int, ...], list[Text]] = {}
        lines: dict[str, Line] = {}  # by what's in them, versions have nearly all of them in common

        def parsed(data: bytes) -> Document:
            """Only for what_changed(): the same line twice is one Line here."""
            return Document([lines.get(raw) or lines.setdefault(raw, parse_line(raw)) for raw in
                             re.findall(r"[^\n]*\n|[^\n]+", data.decode("utf-8", "surrogateescape"))])
        with self.layer():
            while True:
                # read again every time, another sshcfg can add one
                try:
                    backups = self.store.backups()
                except OSError as e:
                    self.message(CANT_LIST_BACKUPS.format(strerror=e.strerror), bad=True)
                    return
                if not backups:
                    if not self.note:
                        self.message(NO_BACKUPS_YET_EVERY_SAVE)
                    return
                try:
                    live = self.store.live()
                except OSError:
                    live = None

                def change(i: int) -> tuple[str, str]:
                    """What came after backup i, and the names in it."""
                    key = backups[i].id, backups[i - 1].id if i else live
                    if key not in texts:
                        said: str | tuple[str, str] = "?"
                        try:
                            new = self.store.read_backup(backups[i - 1]) if i else live
                            old = self.store.read_backup(backups[i])
                            said = "?" if new is None else NOTHING if new == old else \
                                what_changed(parsed(old), parsed(new))
                        except OSError:
                            pass
                        texts[key] = (said, "") if isinstance(said, str) else said
                    return texts[key]

                if find and len(texts) < len(backups) > 50:
                    self.scr.erase()
                    self.put(0, LOOKING_THROUGH_BACKUPS.format(backups=len(backups)))
                    self.scr.refresh()
                shown = [i for i in range(len(backups)) if
                         not find or all(w in change(i)[1].lower() for w in find.lower().split())]
                at = next((n for n, i in enumerate(shown) if backups[i].name == current), at)
                wide = self.scr.getmaxyx()[1] >= 72
                now = time.time()
                labels = [show_time(b.when) + "  " + pad(age(now - b.when), 9) + "  " +
                          (pad(show_size(b.size), 8) + "  " if wide else "") for b in backups]
                items = [Item([(labels[i], 0)]) for i in shown]

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with what restoring the selected one would change."""
                    h, w = self.scr.getmaxyx()
                    n = next((n for n, x in enumerate(items) if x is item), 0)
                    room = max(1, min((h - 4) // 2, h - 9))
                    y, height = self.frame(
                        TARGET_BACKUPS.format(target=tilde(self.store.target)), footer,
                        "" if find else EACH_ONE_IS.format(call=self.call(self.store, False)),
                        IF_YOU_RESTORE if item else "", preview(backups[shown[n]], room) if item else "", room)
                    # comparing hundreds takes a while, so only the ones that can be on screen
                    for x, i in list(zip(items, shown))[max(0, n - height):n + height]:
                        assert isinstance(x.text, list)  # see items
                        x.text[1:] = [(change(i)[0], 0)]
                    if find:
                        self.put(1, cut(find, w - 12), 0, self.put(1, FILTER, self.accent, 1))
                    self.put(y, pad(FROM, 18) + pad(AGE, 11) + (pad(SIZE, 10) if wide else "") +
                             WHAT_CHANGED_NEXT if item else NOTHING_MATCHES, self.dim if item else 0, 3)
                    return y + 1, 1, height - 1, w - 2

                def preview(b: Backup, room: int) -> list[Text]:
                    """The diff from what we have now to that backup, cut to room lines. Kept, reading them is slow."""
                    if b.id not in diffs:
                        try:
                            old = Document.from_bytes(self.store.read_backup(b))
                            diffs[b.id] = self.color_changes(old) or [
                                SAME_AS_WHAT_YOU_HAVE if old.to_bytes() == self.doc.to_bytes()
                                else ONLY_LINE_ENDINGS_CHANGE]
                        except OSError as e:
                            diffs[b.id] = [[(CANT_READ_IT.format(strerror=e.strerror), self.bad)]]
                    lines = diffs[b.id]
                    if len(lines) > room:
                        count = len(lines) - room + 1
                        lines = lines[:room - 1] + [[(LINES_PRESS_ENTER_TO_SEE.format(count=count, more=MORE_PART if room > 1 else ''), self.dim)]]
                    return lines

                footer = ENTER_RESTORE_H_ONE_HOST + (SHOW_ALL if find else BACK)
                at, key = self.menu(items, paint, at)
                b = backups[shown[at]] if shown else None
                current = b.name if b else current
                if key == ESC:
                    if not find:
                        return
                    find = ""
                elif key == "/":
                    word = self.prompt(FIND_CHANGES_TO_WHICH_HOST, find, FIND_WORD,
                                       SHOWS_BACKUPS_WHERE_HOST)
                    find = find if word is None else word
                elif b and key == "d":
                    self.drop_backups(backups, shown[at])
                elif b and (key in ENTER or key == "h"):
                    try:
                        old = Document.from_bytes(self.store.read_backup(b))
                    except OSError as e:
                        why = SWAPPED if isinstance(e, FileNotFoundError) or e.errno == errno.ELOOP else e.strerror
                        self.message(CANT_READ_IT.format(strerror=why), bad=True)
                        continue
                    when = show_time(b.when)
                    if self.restore_host(old, when, change(shown[at])[1].split()) if key == "h" else self.restore(
                            old, GO_BACK.format(when=when), RESTORING_WHEN.format(when=when), RESTORED_WHEN.format(when=when)):
                        return

    def color_changes(self, new: Document) -> list[Text]:
        """What going to new would change, for confirm(). Empty if it's only line endings."""
        colors = {"+": self.good, "-": self.bad}
        return [[(line, colors.get(line[0], self.dim))] for line in changes(self.doc, new)]

    def restore(self, new: Document, title: str, what: str, done: str, alias: str | None = None,
                label: str = "") -> bool:
        """Show what going to new changes, then make it one edit. Saving is still up to them.

        what is the edit's name for undo, done the message after it. alias is the host ssh gets asked about, label the
        row to select. False if it didn't happen.
        """
        if new.to_bytes() == self.doc.to_bytes():
            self.message(THATS_WHAT_YOU_HAVE_NOW)
            return False
        lines: list[Text] = []
        problems: list[Problem] = []
        try:
            known = {p.text for p in self.problems}
            problems = [p for p in self.check_as(new, self.trust(new.to_bytes()), (alias,)) if p.text not in known]
        except NotChecked as e:
            if self.agreed is not False:
                lines = [f"{NOT_CHECKED}: {e}", ""]
        except OSError:
            pass  # apply() checks it again
        if problems:
            lines = [[(SSH_REJECTS_THIS_YOUD_HAVE, self.bad)]]
            lines += [LINE_LINE_TEXT.format(line=p.line, text=p.text) if p.line else p.text for p in problems] + [""]
            # an error can need the right host to show up, so have apply() ask for that one
            alias = next((p.alias for p in problems if p.alias), alias)
        lines += self.color_changes(new) or [ONLY_LINE_ENDINGS_CHANGE]
        if self.confirm(title, lines, {"y": RESTORE, "n": CANCEL}) == "n":
            return False
        row = self.focus
        label = label or (row.label if row else "")

        def change() -> None:
            self.doc.lines[:] = self.reuse(self.doc, new.to_bytes())  # or marks and history lose track
        if not self.apply(change, alias, Edit(what), row, every=True, told=bool(problems)):
            return False
        if not (row and row.doc is not self.doc and self.focus):
            self.focus = next((r for r in self.rows if r.label == label and r.doc is self.doc), None)
        then = FIX_WHAT_SSH_REJECTS_THEN if self.problems else S_SAVES
        self.message(U_UNDOES.format(done=done, then=then), good=not self.problems)
        return True

    def restore_host(self, old: Document, when: str, likely: list[str]) -> bool:
        """Let them pick a host that's gone or different now and bring it back from old.

        when is for the title. Hosts that are gone come first, and among those and the rest the ones in likely.
        False if nothing came back.
        """
        lost = lost_hosts(old, self.doc, self.lone_names(), self.other_names())
        # the ones that changed right after it are probably why they picked this backup
        lost.sort(key=lambda h: (not h[2], not set(h[1].split()) & set(likely)))
        if not lost:
            self.message(EVERY_HOST)
            return False
        width = min(30, max(cells(clean(name)) for _, name, _ in lost))
        pick = self.choose(BRING_BACK_WHICH_HOST, [
            f"{pad(name, width)}  {NOT_THERE_NOW if gone else DIFFERENT_NOW}" for _, name, gone in lost],
            caption=FROM_WHEN.format(when=when), help=ONLY_THIS_HOST_GOES_BACK)
        if pick is None:
            return False
        index, name, _ = lost[pick]
        new = Document(list(self.doc.lines))
        put_back(new, old, index, self.lone_names())
        block = old.blocks()[index]
        now = {p for b in new.blocks() for p in b.patterns}  # shared settings only come back for hosts that are there
        alias = next((p for p in block.patterns if is_concrete(p) and p in now), None)
        if len(block.patterns) > 1:
            name = " ".join(p for p in block.patterns if p in now) or name
        label = alias or (DEFAULTS_HOST if block.patterns == ["*"] else name)
        if not self.restore(new, BRING_BACK.format(name=name), BRINGING_BACK.format(name=name), IS_BACK.format(name=name), alias, label):
            return False
        note, good = self.note, self.note_good
        self.message("")
        self.check_jump((get_values(block, "proxyjump") or ["none"])[0])
        before = self.ledger(old) if self.doc is not self.main else \
            Ledger(old, load_includes(old, os.path.join(ssh_home(), ".ssh"), self.read_file)[0])
        differ = not_as_before(before, self.ledger(), alias) if alias else []
        if differ:
            self.message(DIFFERENT_THEN.format(differ=few(differ), were_was=WERE if differ[1:] else WAS, note=self.note).strip())
        self.message(f"{note} {self.note}".strip(), good=good and not self.note)
        return True

    def drop_backups(self, backups: list[Backup], at: int) -> None:
        """Ask whether to delete the one at that index or all but the newest few, then do it."""
        gone = backups[at:at + 1]
        if len(backups) > 1:
            pick = self.choose(DELETE_WHICH, [THIS_ONE.format(show_time=show_time(gone[0].when)),
                                                 ALL_BUT_NEWEST],
                               caption=DELETE_WORD, help=YOU_SEE_LIST_BEFORE_ANYTHING)
            if pick is None:
                return
            keep = str(min(10, len(backups) - 1))
            while pick:
                keep = self.prompt(KEEP_HOW_MANY_OF_NEWEST, keep, DELETE_WORD,
                                   THERE_ARE_YOU_SEE_WHICH.format(backups=len(backups))) or ""
                if not keep:
                    return
                if not re.fullmatch("0*[1-9][0-9]{0,8}", keep):
                    self.message(TYPE_NUMBER_1_OR_MORE)
                    continue
                gone = backups[int(keep):]
                if gone:
                    break
                self.message(THERE_ARE_ONLY_BACKUPS.format(backups=len(backups)))
        now = time.time()
        lines: list[Text] = [THERES_NO_UNDO, ""]
        lines += [f"{show_time(b.when)}  {pad(age(now - b.when), 9)}  {show_size(b.size)}" for b in gone]
        title = DELETE_THIS_BACKUP if len(gone) == 1 else DELETE_BACKUPS.format(gone=len(gone))
        if self.confirm(title, lines, {"y": DELETE, "n": CANCEL}) == "n":
            return
        failed = []
        for b in gone:
            try:
                self.store.drop_backup(b)
            except OSError as e:
                failed.append(f"{b.name}: {e.strerror}")
        try:
            left = len(self.store.backups()) or "none"
        except OSError:
            left = "?"
        count = len(gone) - len(failed)
        text = DELETED_BACKUP_LEFT.format(count=count, s='s' * (count != 1), left=left)
        if failed:
            text += COULDNT_DELETE.format(failed=failed[0]) + (AND_FAILED_MORE.format(failed=len(failed) - 1) if failed[1:] else "")
        self.message(text, good=not failed)

    # several hosts at once. They go through the normal form and pickers, with Targets for an index

    @staticmethod
    def mark_of(row: Row) -> tuple[Line, str]:
        """What marks holds for a row. Undo puts the same Line back, so a deleted host comes back marked."""
        assert row.block.header  # only the top of the file has none, and that's never a row
        return row.block.header, row.label

    def is_marked(self, row: Row) -> bool:
        """Always False for hosts we can't edit and rows with more than one."""
        return bool(row.alias) and self.mark_of(row) in self.marks and not self.locked(row.doc)

    def marked(self) -> list[Row]:
        """The marked hosts that are still there, in file order. Hidden by a filter counts too."""
        # an alias can be on its line twice
        return list({self.mark_of(r): r for r in self.rows if self.is_marked(r)}.values()) if self.marks else []

    def follow_marks(self, old: list[Row]) -> None:
        """Keep renamed hosts marked. An alias that's gone keeps its mark in case undo brings it back."""
        now = {self.mark_of(r) for r in self.rows if r.alias}
        lost = self.marks - now
        if not lost:
            return

        def names(rows: list[Row]) -> dict[tuple[str | None, int], list[Row]]:
            """Hosts by file and block, to pair up old and new names."""
            out: dict[tuple[str | None, int], list[Row]] = {}
            for r in rows:
                if r.alias:
                    out.setdefault((r.source, r.block.index), []).append(r)
            return out
        before, after = names(old), names(self.rows)
        moved = len({(r.source, r.block.index) for r in old}) != len({(r.source, r.block.index) for r in self.rows})
        for index, was in before.items():
            here = after.get(index, [])
            for r in was if not moved else []:
                if self.mark_of(r) not in lost:
                    continue
                same = [n for n in here if n.label == r.label]
                # renaming keeps the lines, and without one it can be anybody
                new = [n for n in here if n.label not in {w.label for w in was}
                       and (self.renaming or {*map(id, n.block.options), id(n.block.header)} &
                            {*map(id, r.block.options), id(r.block.header)})]
                gone = {w.label for w in was} - {n.label for n in here}
                if same or (len(new) == 1 and gone == {r.label}):
                    self.marks.discard(self.mark_of(r))  # gone already if the alias is there twice
                    self.marks.add(self.mark_of((same or new)[0]))

    def mark_again(self, marked: list[Row], old: list[Row]) -> None:
        """After a move, or undoing one: hosts got other Host lines if the files have different line endings.

        marked and old are marked() and rows from before.
        """
        lost = {r.label for r in marked} - {r.label for r in self.marked()}
        before = {id(r.block.header) for r in old}  # another file can have the same alias
        self.marks |= {self.mark_of(r) for r in self.rows if r.alias in lost and id(r.block.header) not in before}

    def toggle_mark(self, row: Row) -> bool:
        """False, with the reason on screen, if this row can't be marked."""
        if self.locked(row.doc):
            self.message(IS_IN_WHICH_IS_READ.format(label=row.label, file_name=self.file_name(row.doc), locked=self.locked(row.doc)))
            return False
        if not row.alias:
            self.message(ONLY_SINGLE_HOSTS_CAN_BE.format(label=row.label))
            return False
        if not self.marked():
            self.marks.clear()  # or undoing an old delete would mix those in
        self.marks ^= {self.mark_of(row)}
        return True

    def mark_all(self, rows: list[Row]) -> None:
        """Mark every host in rows we can edit, or unmark them if they all are already."""
        ours = {self.mark_of(r) for r in rows if r.alias and not self.locked(r.doc)}
        if not ours:
            self.message(NO_HOSTS_HERE_TO_MARK)
        elif ours <= self.marks:
            self.marks -= ours
            self.message(UNMARKED_HOSTS.format(hosts=count_hosts(len(ours))), good=True)
        else:
            if not self.marked():
                self.marks.clear()
            self.marks |= ours
            # hosts, shared settings in those files have a row too
            far = len({self.mark_of(r) for r in rows if r.alias and self.locked(r.doc)})
            self.message(MARKED_HOSTS.format(hosts=count_hosts(len(ours))) + (
                f" {count_hosts(far)} " + (ISNT_ITS_FILE if far == 1 else ARENT_THEIR_FILES) +
                READ_ONLY_HERE if far else ""), good=True)

    def unmark(self, rows: list[Row]) -> None:
        """Drop all marks. rows are the ones that had one, only for the message."""
        self.marks.clear()
        self.message(UNMARKED_HOSTS.format(hosts=count_hosts(len(rows))), good=True)

    def count_text(self, marked: list[Row], shown: list[Row]) -> str:
        """For the line above the list, with room for a filter behind it. Empty if nothing's marked."""
        if not marked:
            return ""
        away = len(self.out_of_sight(marked, shown))
        return MARKED_MARKED_MORE.format(marked=len(marked), more=AWAY_HIDDEN.format(away=away) if away else '')

    @staticmethod
    def out_of_sight(marked: list[Row], shown: list[Row]) -> list[str]:
        """Labels of the marked rows that aren't in shown.

        Goes by identity, so don't mix in rows from before an edit.
        """
        seen = {id(r) for r in shown}
        return [r.label for r in marked if id(r) not in seen]

    def hidden_text(self, marked: list[Row]) -> list[Text]:
        """A warning for confirm() about marked hosts the filter hides. Empty if they're all in sight."""
        away = self.out_of_sight(marked, self.visible())
        return [[(FILTER_HIDES_OF_THEM.format(away=len(away), away2=few(away, 10)), self.warn)]] if away else []

    @staticmethod
    def sharers(targets: Targets, blocks: list[Block]) -> list[tuple[str, str]]:
        """Names nobody marked in the marked hosts' blocks, each with a marked one it shares with."""
        names: dict[int, list[str]] = {}
        for index, alias in targets:
            names.setdefault(index, []).append(alias)
        return [(p, mine[0]) for index, mine in names.items() for p in blocks[index].patterns
                if p not in mine and not p.startswith("!")]

    def edit_marked(self) -> None:
        """Open the form for all marked hosts. Asks first if that changes more than what's on screen."""
        rows = self.marked()
        targets = tuple((r.block.index, r.label) for r in rows)
        lines, extra = self.hidden_text(rows), self.sharers(targets, self.doc.blocks())
        if len(extra) == 1:
            lines.append([(SHARES_ITS_SETTINGS.format(*extra[0]), self.warn)])
        elif extra:
            lines.append([(THESE_SHARE_SETTINGS.format(extra=few([p for p, _ in extra], 10)), self.warn)])
        if lines and self.confirm(CHANGE_HOSTS.format(hosts=count_hosts(len(rows))), lines, {"y": GO_ON, "n": CANCEL}) == "n":
            return
        self.edit_block(self.doc, targets, None)

    def marked_block(self, targets: Targets) -> MarkedBlock:
        """What the form shows for the marked hosts. Kept until the lines change."""
        # the form asks on every key, and hundreds of hosts take a while
        order = self.reading()  # a new one if any file changed, what they inherit can be in another
        if self.last_marked and self.last_marked[:3] == (targets, self.doc, order):
            return self.last_marked[3]
        blocks = self.doc.blocks()
        each = [(alias, blocks[i]) for i, alias in targets]
        # going over every block for every host is slow in big configs, so find the ones that could matter first
        near = {a: self.near(self.doc, b, a) for a, b in each}
        first = each[0][1]
        block = MarkedBlock(first.index, "marked", parse_line("Host"), first.first, first.start, first.end,
                            common_options([b for _, b in each]), each, near, {})
        self.last_marked = targets, self.doc, order, block
        return block

    def marked_title(self, targets: Targets) -> tuple[str, str]:
        """The form's title, and the line below it with who this is about."""
        extra = [p for p, _ in self.sharers(targets, self.doc.blocks())]
        return TARGETS_MARKED_HOSTS.format(targets=len(targets)), (ALSO_CHANGES.format(extra=few(extra)) if extra else "") + \
            ", ".join(a for _, a in targets)

    def marked_others(self, block: MarkedBlock) -> list[Field]:
        """Options without a widget that only some of the hosts have, or not all the same."""
        same = {ln.key for ln in block.options}
        out: dict[str, Field] = {}
        for _, b in block.each:
            for ln in b.options:
                if ln.key not in same and ln.key != "include" and (ln.key not in FIELD or ln.key in self.hidden):
                    name = ln.keyword.replace('"', "")
                    out.setdefault(ln.key, FIELD.get(ln.key) or Field(
                        ln.key, name, OTHER_OPTIONS, name, "text", "multi", "lines", (), False, describe(name)))
        return list(out.values())

    def marked_row(self, block: MarkedBlock, field: Field) -> tuple[Text, Text, str]:
        """field_row for several: one value if they agree, otherwise how many have which."""
        if field.key not in block.rows:
            block.rows[field.key] = self.compare_marked(block, field)
        text, tail, help = block.rows[field.key]
        rejected = {p.line for p in self.problems if p.line}
        if rejected and any(ln.key == field.key and self.doc.lineno(ln) in rejected
                            for _, b in block.each for ln in b.options):
            tail = [(SSH_REJECTS, self.bad)]
        return text, tail, help

    def compare_marked(self, block: MarkedBlock, field: Field) -> tuple[Text, Text, str]:
        """The slow part of marked_row, which keeps the result. Value, status and help."""
        def show(values: list[str]) -> str:
            return ", ".join(os.path.basename(v) if field.type == "keys" else v for v in values)

        groups: dict[tuple[bool, str], list[str]] = {}  # who has it, by whether it's their own and what it says
        beaten: list[str] = []
        missing: dict[str, int] = {}  # only the keys count, a set would lose the order
        for alias, b in block.each:
            values, text = get_values(b, field.key), ""
            if values:
                text = show(values)
                if find_shadow(self.doc, b, field.key, alias, block.others(alias, b)):
                    beaten.append(alias)
                if field.type == "keys":
                    missing.update((v, 1) for v in values if v not in missing and key_missing(v))
            else:
                theirs, where = inherited(self.doc, b, field.key, alias, block.others(alias, b))
                text = THEIRS_FROM.format(theirs=show(theirs), where=where) if theirs else ""
            groups.setdefault((bool(values), text), []).append(alias)
        tail, why = [(NOT_FOUND_PART, self.bad), (Detail(MISSING_ONES.format(missing=show(list(missing)))), self.bad)] if missing else [], ""
        if beaten:
            tail = [(IGNORED_ON.format(beaten=len(beaten)), self.warn)]
            why = ON_EARLIER_LINE_ALREADY_SETS.format(which=self.which(beaten, block.each))
        if len(groups) == 1:
            own, text = next(iter(groups))
            box = {"yes": "[*] ", "no": "[ ] "}.get(text, "") if own else "[-] "
            return [((box if field.type == "bool" else "") + text, curses.A_BOLD if own else self.dim)], tail, \
                why + field.help
        ranked = sorted(groups.items(), key=lambda g: -len(g[1]))
        text = ", ".join(T_ON_NAMES.format(t=t if own else f'({t})' if t else UNSET, names=len(names)) for (own, t), names in ranked)
        if len(ranked) == len(block.each) > 3:
            text = ALL_DIFFERENT
        who = " ".join(f"{fit(t, 40) if own else f'({fit(t, 40)})' if t else UNSET}: {few(names)}."
                       for (own, t), names in ranked[:4])
        if len(ranked) > 4:
            who += AND_RANKED_MORE.format(ranked=len(ranked) - 4)
        return text, tail, f"{who} {why}{field.help}"

    @staticmethod
    def which(names: list[str], everyone: list[tuple[str, Block]]) -> str:
        """For "on ...", so it doesn't list names when it's everyone."""
        return ALL_OF_THEM if len(names) == len(everyone) else few(names)

    def warn_marked(self, targets: Targets, key: str) -> None:
        """warn_shadow for several. Also says what will happen if their lists differ."""
        block = self.marked_block(targets)
        if key in FIELD and FIELD[key].type in ("list", "keys"):
            if not get_values(block, key) and any(get_values(b, key) for _, b in block.each):
                self.message(THEY_DONT_ALL_HAVE_SAME.format(label=FIELD[key].label))
                return
        beaten = block.shadowed(self.doc, key)
        if beaten:
            self.message(HEADS_UP_ON_EARLIER_LINE.format(which=self.which(beaten, block.each)))

    def unset_marked(self, targets: Targets, key: str) -> bool:
        """False, with the reason on screen, if none of them sets it or they back out."""
        block = self.marked_block(targets)
        if any(ln.key == key for _, b in block.each for ln in b.options):
            return self.set_marked(targets, {key: []})
        self.message(NONE_OF_THEM_SET)
        return False

    def set_marked(self, targets: Targets, options: dict[str, list[str]], nth: int | None = None) -> bool:
        """set_all for the marked hosts, as one undo step. nth only counts if they all have the same lines.

        Asks whether to add or replace if they have different lists. True if they all had it already,
        False, usually with the reason on screen, if it didn't happen.
        """
        block = self.marked_block(targets)

        def label(key: str) -> str:
            """The option's name in the form, or as one of the hosts spells it."""
            if key.lower() in FIELD:
                return FIELD[key.lower()].label
            return next((ln.keyword.replace('"', "") for _, b in block.each for ln in b.options
                         if ln.key == option_key(key)), key)

        # new lines get spelled like the ones that are there
        options = {k if k.lower() in FIELD else label(k): v for k, v in options.items()}
        for key, values in options.items():
            error = next(filter(None, (check_value(key, v) for v in values)), None)
            if error:
                self.message(f"{label(key)} {error}")
                return False
        todo, left_out = block.each, []
        for hop in hops((options.get("proxyjump") or ["none"])[0]):
            left_out += [a for a, b in todo if hop in b.patterns]
            todo = [(a, b) for a, b in todo if hop not in b.patterns]
        if not todo:
            self.message(CANT_JUMP_THROUGH.format(left_out=few(left_out), itself_themselves=ITSELF if len(left_out) == 1 else THEMSELVES))
            return False

        key, values = next(iter(options.items()))
        same, adding = get_values(block, key), False
        if nth is not None and nth >= len(same):
            nth, adding = None, adds_up(key.lower()) and bool(same)
        lists = adds_up(key.lower()) or (key.lower() in FIELD and FIELD[key.lower()].type == "list")
        theirs = [(a, get_values(b, key)) for a, b in todo if set(get_values(b, key)) - set(values)]
        if lists and values and not same and theirs:
            lines: list[Text] = [
                ALREADY_OTHER.format(hosts=count_hosts(len(theirs)), has_have=HAS if len(theirs) == 1 else HAVE, key=label(key))]
            lines += [f"{a}: {', '.join(v)}" for a, v in theirs]
            answer = self.confirm(ADD_OR_REPLACE, lines,
                                  {"a": ADD_TO_THEIRS, "r": REPLACE_THEIRS, "c": CANCEL})
            if answer == "c":
                return False
            adding = answer == "a"

        def result(b: Block, key: str, values: list[str]) -> list[str]:
            """The values one block ends up with: added to its own, one of them replaced, or all new."""
            own = get_values(b, key)
            if adding:
                return add_values(key, own, values)
            return own[:nth] + values + own[nth + 1:] if nth is not None else values

        # ones that already have it don't count, but a line ssh ignores still goes when they unset it
        hit = [(a, b) for a, b in todo if any(
            result(b, k, v) != get_values(b, k) or (not v and any(ln.key == k.lower() for ln in b.options))
            for k, v in options.items())]
        if not hit:
            who = ALREADY_HAS.format(todo=todo[0][0]) if len(todo) == 1 else \
                ALREADY_HAVE.format(both=BOTH if len(todo) == 2 else ALL_TODO.format(todo=len(todo)))
            self.message(THAT_NOTHING_CHANGED.format(who=who))
            return True

        def change() -> None:
            """Set it on every host that doesn't have it yet."""
            # bottom up, so the blocks still to come stay where they are
            blocks = self.doc.blocks()
            for index in sorted({b.index for _, b in hit}, reverse=True):
                for n, (k, v) in enumerate(options.items()):
                    b = self.doc.blocks()[index] if n else blocks[index]
                    if nth is not None:
                        replace_value(self.doc, b, k, nth, v[0])
                    else:
                        set_values(self.doc, b, k, result(b, k, v))

        def brief(values: list[str]) -> str:
            text = ", ".join(os.path.basename(v) if key == "identityfile" else v for v in values)
            return text if cells(text) <= 40 else fit(text, 40) + "..."
        name, dropped = label(key), [v for v in same if v not in values]
        if not any(options.values()) and not (lists and len(same) == 1):
            what = UNSET_NAME.format(name=name)
        elif adding:
            what = ADDED_TO.format(values=brief(values), name=name)
        elif nth is None and dropped and set(values) < set(same):
            what = REMOVED_FROM.format(dropped=brief(dropped), name=name)
        else:
            # one option can go while another comes, like ProxyJump for ProxyCommand none
            *most, last = [OLD_TO_NEW.format(old=label(k), new=brief(v)) for k, v in options.items() if v] + \
                [UNSET_K.format(k=label(k)) for k, v in options.items() if not v]
            what = SET_AND.format(most=', '.join(most), last=last) if most else SET_LAST.format(last=last)
        *most, last = map(label, options)

        def ignored(block: MarkedBlock) -> dict[str, list[str]]:
            """The options we set that an earlier line beats, each with the hosts where it does."""
            doing = {a for a, _ in todo}
            found = {k: [a for a, b in block.each if a in doing and find_shadow(self.doc, b, k, a, block.others(a, b))]
                     for k, v in options.items() if v}
            return {k: names for k, names in found.items() if names}
        # ssh only expands % for the host it's asked about, so ask about one that will use this
        unused = {a for names in ignored(block).values() for a in names}
        asked = next((a for a, _ in hit if a not in unused), hit[0][0])
        self.message("")  # whatever is there after this came from the check
        names = MOST_AND_LAST.format(most=', '.join(most), last=last) if most else last
        if not self.apply(change, asked, Edit(T_ON_NAMES.format(t=names, names=count_hosts(len(hit))), kind="setting"), every=True):
            return False

        trouble = self.note
        self.message("")
        if options.get("proxyjump"):
            self.check_jump(options["proxyjump"][0])
            trouble = " ".join(filter(None, (trouble, self.note)))
        with_them = [p for p, _ in self.sharers(tuple((b.index, a) for a, b in hit), self.doc.blocks())
                     if p not in {a for _, a in targets}]
        text = T_ON_NAMES.format(t=what, names=count_hosts(len(hit)))
        if with_them:
            text += AND_ON_WHICH_SHARE_THEIR.format(with_them=few(with_them), s='s' * (len(with_them) == 1))
        text += "."
        if len(self.undos) > self.floor:
            text += U_UNDOES_IT
        if len(hit) < len(todo):
            text += ALREADY_HAD_IT_THAT_WAY.format(todo=len(todo) - len(hit))
        if left_out:
            text += LEFT_OUT_LEFT_OUT.format(left_out=few(left_out)) + (
                IT_CANT_JUMP_THROUGH_ITSELF if len(left_out) == 1 else THEY_CANT_JUMP_THROUGH)
        # only now, a line this took away doesn't beat anything anymore
        beaten = ignored(self.marked_block(targets))
        for k, losers in beaten.items():
            text += ON_SSH_IGNORES_EARLIER_LINE.format(which=self.which(losers, block.each), it=label(k) if len(options) > 1 else IT)
        self.message(f"{text} {trouble}".strip(), good=not (beaten or trouble))
        return True

    def one_undo(self, done: int) -> None:
        """Merge what happened since there were done undos into one step.

        Picking keys can turn on Only offer these keys too, that's still one change.
        """
        if len(self.undos) > done + 1:
            del self.undos[done + 1:]
            self.message(CHANGED_AND_TURNED.format(what=self.undos[done].edit.what),
                         good=True)

    def with_marked(self, work: Callable[[], object]) -> None:
        """in_file() for the marked hosts, which have to be in the same one."""
        docs = list({id(r.doc): r.doc for r in self.marked()}.values())
        if len(docs) > 1:
            self.message(MARKED_HOSTS_ARE_IN_FILES.format(docs=len(docs), docs2=few([self.file_name(d) for d in docs])))
        else:
            self.in_file(docs[0], work)

    def delete_marked(self, row: Row | None) -> None:
        """Ask, then delete the marked hosts in one undo step. row is the selected one, undo goes back to it."""
        rows, blocks = self.marked(), self.doc.blocks()
        doomed: dict[int, list[str]] = {}  # labels by block
        for r in rows:
            doomed.setdefault(r.block.index, []).append(r.label)
        # other aliases may need a block, then only the names go
        rest = {i: [p for p in blocks[i].patterns if p not in names] for i, names in doomed.items()}
        keep = {i for i, left in rest.items() if any(not p.startswith("!") for p in left)}
        left = {b.index: rest.get(b.index, b.patterns) for b in blocks if b.index not in doomed or b.index in keep}
        for b in name_lists(blocks, self.lone_names()):  # these follow, see leaving()
            left[b.index] = [p for p in b.patterns if p not in {r.label for r in rows}]
        exact = {p for patterns in left.values() for p in patterns}
        gone = {r.label for r in rows if r.label not in exact | self.other_names()
                and not host_matches(left.get(r.block.index, []), r.label)}
        lines: list[Text] = []
        through = {h for b in blocks for v in get_values(b, "proxyjump") for h in hops(v)}
        for alias in [r.label for r in rows if r.label in gone]:
            behind = [b for b in jumpers(self.doc, alias) if b.index in left] if alias in through else []
            behind += [b for _, b in self.far_jumpers(alias)]
            if behind:
                will = MAY if any(p != ["*"] and host_matches(p, alias) for p in left.values()) else WILL
                lines.append([(AND_STOP_WORKING.format(who_jumps=self.who_jumps(behind), alias=alias, will=will), self.warn)])
        lines += self.hidden_text(rows)
        names = [r.label for r in rows]
        lines += [", ".join(names)]
        lines += [SETTINGS_OF_STAY.format(doomed=', '.join(doomed[i]), rest=' '.join(rest[i])) for i in sorted(keep)]
        going = self.leaving(names, doomed)
        cut = [ln for i in doomed if i not in keep for ln in delete_lines(self.doc, blocks[i])]
        cut += self.shared_with_nobody(going, doomed)
        if any(ln.key == "include" for ln in cut):
            lines.append([(THIS_ALSO_REMOVES_INCLUDE, self.warn)])
        if cut:
            lines += ["", THESE_LINES_GO] + [ln.raw.rstrip("\r\n") for ln in cut]

        def change() -> None:
            """Delete the blocks, or only take the names out where unmarked hosts share one."""
            for i in sorted(doomed, reverse=True):  # bottom up, so the rest stay where they are
                if i in keep:
                    set_patterns(self.doc, blocks[i], rest[i])
                else:
                    delete_block(self.doc, blocks[i])
        was = row if row and self.is_marked(row) else None
        them = count_hosts(len(rows))
        far = self.naming(going)
        if far and not all(map(self.open_file, far)):
            return
        if self.confirm(DELETE_LABEL.format(label=them), lines, {"y": DELETE, "n": CANCEL}) == "y" and self.apply(
                lambda: self.follow_names(change, going), None, Edit(DELETING_LABEL.format(label=them), DELETED_LABEL.format(label=them)), was):
            self.message(DELETED_U_BRINGS_THEM_BACK.format(them=them, names=few(names)) + self.another_one(names), good=True)

    # settings several hosts share

    def share_marked(self) -> None:
        """What r does with marked hosts. Says so if there's nothing to share."""
        rows = self.marked()
        if len(rows) < 2:
            self.message(SHARING_TAKES_AT_LEAST_TWO)
            return
        self.share_settings(tuple((r.block.index, r.label) for r in rows))

    def share_settings(self, targets: Targets) -> None:
        """Let them pick what these hosts have in common, and move it to one block for all of them.

        One undo step. Nothing happens unless every host, in other files too, ends up with exactly what it has now.
        """
        blocks = self.doc.blocks()
        mine = [blocks[i] for i in sorted({i for i, _ in targets})]
        names = list(dict.fromkeys(p for b in mine for p in b.patterns))
        odd = next((b for b in mine if any(p.startswith("!") for p in b.patterns)), None)
        if len(mine) < 2:
            self.message(ALREADY_SHARE_EVERYTHING.format(names=few(names)))
            return
        if odd:
            self.message(LEAVES_SOME_HOSTS_OUT.format(odd=_spot(odd)))
            return
        found = common_settings(mine)
        if not found:
            self.message(HAVE_NO_SETTING_IN_COMMON.format(names=few(names)))
            return
        everyone = every_name(self.main, self.sources)
        before = self.ledger()
        new, _ = self.place_shared(before, [c for c in found if not c.why], names, everyone)
        after = self.ledger(new)
        changed = compare_gets(before, after, everyone)
        for i, c in enumerate(found):
            about_what = share_key(c.lines[0]) if c.lines else c.key
            who = next((n for n, keys in changed.items() if about_what in keys), None)
            if who and not c.why:
                found[i] = c._replace(why=why_changed(before, after, who, about_what))
        same, some, stuck = SAME_ON_ALL_OF_THEM, SAME_ON_SOME_OTHERS_KEEP, CANT_BE_SHARED
        head = [stuck if c.why else some if c.keep else same for c in found]
        order = sorted(range(len(found)), key=lambda i: [same, some, stuck].index(head[i]))
        # an address is hardly ever meant to be shared, even if it's the same now
        ticked = {i for i in order if head[i] == same and found[i].key != "hostname"}
        extra = [n for n in names if n not in {a for _, a in targets}]
        sub = f"{few(names, 8)}" + (COME_ALONG_SAME_ENTRY.format(extra=few(extra), s='s' * (len(extra) == 1)) if extra else "")

        def about(i: int) -> str:
            """What the bottom of the screen says about a setting."""
            c = found[i]
            text = c.why and SO_THIS_ONE_STAYS.format(why=c.why)
            if c.keep:
                text = KEEP_DIFFERENT_ONE_AND_HOSTS.format(keep=few([_spot(b) for b in c.keep]), s='s' * (len(c.keep) == 1))
            return text + (FIELD[c.key].help if c.key in FIELD else describe(c.label))

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The screen around the settings, with the selected one explained."""
            assert item
            w = self.scr.getmaxyx()[1]
            y, height = self.frame(SHARE_SETTINGS.format(target=tilde(self.store.target)),
                                   ENTER_GO_ON_SPACE_TICK, sub, item.caption, item.help,
                                   max(len(wrap(about(i), w - 3)) for i in order))
            return y, 1, height, w - 2

        at = 0
        with self.layer():
            while True:
                items = [Item([("    " if found[i].why else f"[{'*' if i in ticked else ' '}] ", 0),
                               (pad(found[i].label, LABEL - 1) + " ", 0),
                               (found[i].value, self.dim if found[i].why else curses.A_BOLD)],
                              head[i], found[i].label, about(i)) for i in order]
                at, key = self.menu(items, paint, at)
                i = order[at]
                if key == ESC:
                    return
                if key == " " and found[i].why:
                    self.message(THIS_ONE_CANT_BE_SHARED)
                elif key == " ":
                    ticked ^= {i}
                elif key in ENTER and not ticked:
                    self.message(NOTHINGS_TICKED_SPACE_TICKS if any(not c.why for c in found) else
                                 NONE_OF_THESE_CAN_BE)
                elif key in ENTER and self.share_with(before, [found[i] for i in sorted(ticked)], names, everyone):
                    return

    def place_shared(self, before: Ledger, picks: list[Common], to: list[str] | int,
                     everyone: list[str]) -> tuple[Document, Changed]:
        """Try the places for a shared block. The first that changes nothing for anyone, or else the least bad one.

        picks and to are as for move_shared(), everyone is every_name().
        """
        blocks, best = self.doc.blocks(), None
        gone = {id(ln) for c in picks for ln in c.lines}
        last = max((b.index for b in blocks for ln in b.options if id(ln) in gone), default=len(blocks) - 1)
        for place in share_places(blocks, last) if isinstance(to, list) else [None]:
            new = move_shared(self.doc, picks, to, place)
            changed = compare_gets(before, self.ledger(new), everyone)
            if best is None or len(changed) < len(best[1]):
                best = new, changed
            if not changed:
                break
        assert best  # there's always at least one place
        return best

    def share_with(self, before: Ledger, picks: list[Common], names: list[str], everyone: list[str]) -> bool:
        """Ask how the shared block should name its hosts, prove it and do it. True if it's done.

        picks is what to share and names the hosts that have it. everyone is every_name().
        """
        options: list[tuple[str, list[str] | int, Document | None]] = []
        lists = {b.index for b in name_lists(self.doc.blocks(), self.lone_names())}
        gone = {id(ln) for c in picks for ln in c.lines}
        for b in self.doc.blocks():
            wild = any(not is_concrete(p) for p in b.patterns)
            if (b.index in lists or wild) and not any(id(ln) in gone for ln in b.options) \
                    and all(host_matches(b.patterns, n) for n in names if is_concrete(n)) and len(options) < 5:
                new, changed = self.place_shared(before, picks, b.index, everyone)
                added = len(new.lines) + len(gone) > len(self.doc.lines)
                if not changed and not (added and b.patterns == ["*"]):  # that's for hosts nobody listed, too
                    how = ADD_IT_THERE if added else HAS_SAME_ALREADY
                    options.append((f"{_spot(b)}, {how}", b.index, new))
        text = HOSTS_OWN_SETTINGS_ALWAYS_WIN
        pattern = suggest_pattern(names) if all(map(is_concrete, names)) else None
        if pattern and not any(b.patterns == [pattern] for b in self.doc.blocks()):
            others = [n for n in everyone if host_matches([pattern], n) and n not in names]
            plain = in_plain(pattern)
            if before.canonical:
                text += ISNT_OFFERED_SSH_LOOKS_UP.format(pattern=pattern)
            elif others:
                text += ISNT_OFFERED_ITS_SO_ALSO.format(pattern=pattern, plain=plain, others=few(others))
            else:
                new, changed = self.place_shared(before, picks, [pattern], everyone)
                if changed:
                    text += ISNT_OFFERED_IT_WOULD_CHANGE.format(pattern=pattern, changed=few(list(changed)))
                else:
                    text += IS_NOW_JUST_THESE_LATER.format(pattern=pattern, plain=plain, names=len(names))
                    options.append((ALSO_FOR_NEW_ONES.format(pattern=pattern), [pattern], new))
        options.append((ONLY_NAMES.format(names=few(names, 4)), names, None))
        options.append((ANOTHER_WILDCARD, [], None))
        at = 0
        while True:
            picked = self.choose(SHARE_WITH, [label for label, _, _ in options], at, WHO_GETS_THESE_SETTINGS, text)
            if picked is None:
                return False
            at = picked
            _, to, ready = options[picked]
            typed, own = "", to == []
            while True:
                if own:
                    said = self.type_patterns(SHARE_WITH, typed or pattern or "", THESE_GET_SETTINGS)
                    if said is None:
                        break
                    typed, to = " ".join(map(quote_arg, said)), said
                    missing = [n for n in names if is_concrete(n) and not host_matches(said, n)]
                    if missing:
                        self.message(THAT_LEAVES_OUT_WHICH.format(missing=few(missing)))
                        continue
                new, changed = (ready, {}) if ready else self.place_shared(before, picks, to, everyone)
                if self.share_now(before, new, changed, to, picks):
                    return True
                if not own:
                    break

    def share_now(self, before: Ledger, new: Document, changed: Changed, to: list[str] | int,
                  picks: list[Common]) -> bool:
        """The last step: refuse if someone would get something else, otherwise show the diff and apply it.

        new and changed are from place_shared(), picks and to are what it got.
        """
        after = self.ledger(new)
        if changed:
            name, keys = next(iter(changed.items()))
            more = THATS_ONE_OF_HOSTS.format(changed=len(changed)) if len(changed) > 1 else ""
            self.message(NOT_LIKE.format(why_changed=why_changed(before, after, name, keys[0]), more=more))
            return False
        where = " ".join(to) if isinstance(to, list) else _spot(self.doc.blocks()[to])
        what = few([c.label for c in picks])
        gone = {id(ln) for c in picks for ln in c.lines}
        touched = [p for b in self.doc.blocks() if any(id(ln) in gone for ln in b.options) for p in b.patterns]
        also = BUT_SSH_LOOKS_UP_FULL \
            if before.canonical and isinstance(to, list) and not all(map(is_concrete, to)) else ""
        if not self.confirm_same(SHARE_WHAT.format(what=what), new, touched, "share", also):
            return False
        if not self.apply(lambda: self.take_lines(new), next(filter(is_concrete, touched), None),
                          Edit(SHARING_WITH.format(what=what, where=where), SHARED_WITH_WHERE.format(what=what, where=where)), every=True):
            return False
        if not self.note:
            self.message(SHARED_LOOK_FOR_UNDER_SHARED.format(what=what, where=fit(where, 60)), good=True)
        return True

    def take_lines(self, new: Document) -> None:
        """Switch to a document made from ours. The lines they have in common stay the same ones, so marks do too."""
        self.doc.lines[:] = new.lines

    def confirm_same(self, title: str, new: Document, touched: list[str], yes: str, also: str = "") -> bool:
        """Show the diff to a config that sshcfg found to do the same, once ssh had a look at it too.

        touched are the hosts to ask ssh about. yes is the label for going ahead,
        also one more thing to warn about.
        """
        try:
            wrong, asked = self.ask_same(new, touched)
        except NotChecked as e:
            wrong, asked = [], 0
            why = "" if self.agreed is False else f" ({e})"
        if wrong:
            self.message(STOPPED_NOTHING_CHANGED_SSH.format(wrong=few(wrong)), bad=True)
            return False
        total = sum(1 for r in self.rows if r.alias)
        said = (THE_ONE_HOST_GETS_EXACTLY if total == 1 else ALL_GET_EXACTLY.format(hosts=count_hosts(total))) + (
            SSH_AGREES.format(more='' if asked >= len(set(touched)) else FOR_IT_WAS_ASKED_ABOUT.format(asked=asked))
            if asked else THATS_BY_SSHCFGS_OWN_COUNT.format(why=why))
        self.message(f"{said}{also and ' ' + also}", good=bool(asked) and not also)
        colors = {"+": self.good, "-": self.bad}
        lines: list[Text] = [[(ln, colors.get(ln[0], self.dim))] for ln in moved_lines(self.doc, new)]
        return self.confirm(title, lines, {"y": yes, "n": CANCEL}) == "y"

    def ask_same(self, new: Document, names: list[str]) -> tuple[list[str], int]:
        """Have ssh print its settings for these hosts, with the config as it is and with new.

        Returns the ones that differ and how many it was asked about. NotChecked if it can't say.
        """
        names = [n for n in dict.fromkeys(names) if is_concrete(n) and not alias_error(n)][:SHARE_ASK]
        if not names:
            raise NotChecked(THERES_NO_SINGLE_HOST)
        more = no_dns({ln.key for d in [self.main] + [s.doc for s in self.sources] for ln in d.lines})
        def ask(job: tuple[str, str]) -> list[str]:
            """All that ssh prints for one host with one of the two configs."""
            out: list[str] = []
            problems = _judge(*job, self.agreed, out, more)
            if problems:
                raise NotChecked(IT_REJECTS_CONFIG.format(job=job[1]))
            return out
        try:
            with self.whole() as (old, _), self.whole(new=new) as (path, _):
                for p in (old, path):  # these look for commands first
                    if validate(p, names[0], self.agreed, None, more):
                        raise NotChecked(IT_REJECTS_CONFIG.format(job=names[0]))
                from concurrent.futures import ThreadPoolExecutor  # slow to import, like in check_config
                with ThreadPoolExecutor(1 if self.agreed else AT_ONCE) as pool:
                    was, now = (list(pool.map(ask, [(p, n) for n in names])) for p in (old, path))
        except OSError as e:
            raise NotChecked(CANT_WRITE_WORKING_COPY_STRERROR.format(strerror=e.strerror)) from None
        return [n for n, a, b in zip(names, was, now) if a != b], len(names)

    def share_row(self, row: Row | None) -> None:
        """What r does without marks. On shared settings it's about those, anywhere else it starts new ones."""
        if not row or row.alias or row.block.kind != "host":
            self.new_shared()
            return
        name = _spot(row.block)
        picked = self.choose(SHARED_SETTINGS, [WHO_USES.format(name=name), NEW_SHARED_SETTINGS], 0, SHARED,
                             SEE_WHICH_HOSTS_GET_THEIR.format(name=name))
        if picked == 0:
            self.unshare(row)
        elif picked == 1:
            self.new_shared()

    def unshare(self, row: Row) -> None:
        """Show who uses a shared block, and offer to write it into those hosts instead. One undo step."""
        block, spot = row.block, _spot(row.block)
        before, everyone = self.ledger(), every_name(self.main, self.sources)
        lines = {n: used for n in everyone for used in [uses_from(before, block, n)]
                 if used or host_matches(block.patterns, n)}
        users = [n for n, used in lines.items() if used]
        spare = [n for n in lines if n not in users]
        where = self.home_of(list(lines), block)
        items = [Item([(pad(n, LABEL - 1) + " ", 0),
                       (", ".join(map(_setting, lines[n])) or NOTHING_IT_HAS_ITS_OWN, 0 if lines[n] else self.dim)],
                      "", n,
                      (GETS_PART + ", ".join(map(_setting, lines[n])) + FROM_SPOT.format(spot=spot) if lines[n] else
                       EVERYTHING_IN_HERE_IS_ALSO) + where[n])
                 for n in users + spare] or [Item(NOBODY, "", spot, NO_HOST_IN_YOUR_LIST)]
        wild = any(not is_concrete(p) for p in block.patterns)
        sub = USE_IT.format(hosts=count_hosts(len(users)), s='s' * (len(users) == 1))
        at = 0

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The screen around the hosts, with what the selected one gets."""
            assert item
            y, height = self.frame(f"{tilde(self.store.target)} > {spot}",
                                   (ENTER_WRITE_IT_INTO_THEM if users else "") + ESC_BACK, sub,
                                   item.caption, item.help, 3)
            return y, 1, height, self.scr.getmaxyx()[1] - 2

        with self.layer():
            while True:
                at, key = self.menu(items, paint, at)
                if key == ESC:
                    return
                if key not in ENTER or not users:
                    continue
                if any(ln.key == "include" for ln in block.options):
                    self.message(INCLUDES_ANOTHER_FILE.format(spot=spot))
                    continue
                lost = next((n for n in users if where[n]), None)
                if lost:
                    self.message(CANT_DO.format(where=where[lost]))
                    continue
                new = write_into(self.doc, block, self.sources, users, self.main)
                changed = compare_gets(before, self.ledger(new), everyone)
                if changed:
                    name, keys = next(iter(changed.items()))
                    self.message(CANT_DO_THAT_WITHOUT_CHANGING.format(why_changed=why_changed(before, self.ledger(new), name, keys[0])))
                    continue
                also = NAMES_THAT_ARENT if wild else ""
                title = WRITE_INTO.format(spot=spot, hosts=count_hosts(len(users)))
                if self.confirm_same(title, new, users, WRITE_AND_REMOVE, also) and self.apply(
                        lambda: self.take_lines(new), users[0], Edit(UNSHARING_SPOT.format(spot=spot), MOVED_INTO_HOSTS.format(spot=spot)), row, every=True):
                    if not self.note:
                        has = HAS if len(users) == 1 else HAVE
                        self.message(SETTINGS_OF_NOW_U_BRINGS.format(users=few(users), has=has, spot=spot), good=True)
                    return

    def home_of(self, names: list[str], shared: Block) -> dict[str, str]:
        """Why each host can't take over settings itself. Empty if it can, it needs an entry in this file."""
        # once for all of them, a wildcard can be for every host there is
        own = {p for b in self.doc.blocks() if b.index != shared.index for p in b.patterns}
        far: dict[str, Row] = {}
        for r in self.rows:
            if r.doc is not self.doc and r.alias:
                far.setdefault(r.alias, r)
        return {n: "" if n in own else
                IS_IN_AND_SETTINGS_CANT.format(n=n, file_name=self.file_name(far[n].doc)) if n in far else
                HAS_NO_ENTRY.format(n=n) for n in names}

    def new_shared(self) -> None:
        """Ask who it's for, then add an empty shared block and open its form."""
        text = ""
        said: list[str] | None = []

        def find() -> Block | None:
            """The block that's for exactly these, if it holds shared settings. With a wildcard next to a name it
            has a row for each name and none of its own."""
            lone = {r.block.index for r in self.rows if r.doc is self.doc and not r.alias}
            return next((b for b in reversed(self.doc.blocks()) if b.kind == "host" and b.patterns == said
                         and (b.index in lone or not all(map(is_concrete, said)))), None)

        while True:
            said = self.type_patterns(NEW_SHARED_SETTINGS_FOR, text,
                                      IF_HOSTS_HAVE_SETTINGS)
            if said is None:
                return
            text = " ".join(map(quote_arg, said))
            block = find()
            if block:
                self.message(IS_THERE_ALREADY_THESE.format(said=' '.join(said)))
            elif not self.apply(lambda: self.add_shared(said), None, Edit(ADDING_SHARED_SETTINGS.format(text=text), ADDED_SHARED_SETTINGS.format(text=text))):
                continue
            block = block or find()
            if not block:
                return
            self.filter = ""
            self.focus = next((r for r in self.rows if r.doc is self.doc and r.block.index == block.index), self.focus)
            self.edit_block(self.doc, block.index, None, at=3)  # not on the address
            return

    def add_shared(self, patterns: list[str]) -> None:
        """Add an empty block for these where shared settings go, behind the hosts."""
        blocks = self.doc.blocks()
        last = max((b.index for b in blocks if any(map(is_concrete, b.patterns))), default=0)
        self.take_lines(move_shared(self.doc, [], patterns, share_places(blocks, last)[0]))

    def type_patterns(self, title: str, text: str, tip: str) -> list[str] | None:
        """Ask which hosts, by name or wildcard, and list the matches while they type. None if they back out.

        text is what's filled in already, tip goes below the explanation of wildcards.
        """
        hosts = list({r.alias: r for r in self.rows if r.alias}.values())
        names, at = {r.alias or "" for r in hosts}, 0

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The text being typed, how many hosts it covers, and what the wildcards mean."""
            w = self.scr.getmaxyx()[1]
            help: list[Text] = [ln for part in (
                IS_ANY_TEXT_ALSO_NONE,
                PUT_SPACES_BETWEEN_SEVERAL, tip) for ln in wrap(part, w - 4)]
            y, height = self.frame(title, ENTER_GO_ON_CTRL_U, "", NAMES_AND_WILDCARDS,
                                   help, len(help))
            x = self.put(1, HOSTS_PART, self.accent, 1)
            x = self.put(1, cut_start(text, w - x - 2), 0, x)
            self.caret = 1, x
            self.put(y, OF_MATCH.format(items=len(items), hosts=count_hosts(len(hosts))) if words else
                     TYPE_NAMES_OR_WILDCARD.format(hosts=count_hosts(len(hosts))), self.dim, 3)
            return y + 1, 1, height - 1, w - 2

        with self.layer():
            while True:
                words = split_args(text)
                shown = [r for r in hosts if host_matches(words, r.alias or "")] if words else hosts
                items = [Item(pad(r.label, LABEL - 1) + " " + r.hostname) for r in shown]
                at, key = self.menu(items, paint, at, typing=True)
                if key == ESC:
                    return None
                if key in ENTER:
                    error = patterns_error(words, names)
                    if not error:
                        return words
                    self.message(error)
                elif self.typed(text, key) != text:
                    text, at = self.typed(text, key), 0

    # forms. index None is the Host * block, which may not exist yet. Targets are the marked hosts

    def block(self, doc: Document, index: Index) -> Block:
        """The block a form is about, looked up again since any edit makes the old one stale.

        For None without a Host * in the file, an empty one that isn't in the file either. Its start is None.
        """
        if isinstance(index, tuple):
            return self.marked_block(index)
        if index is not None:
            return doc.blocks()[index]
        # last one, like ssh_config suggests: general defaults go at the end
        found = [b for b in doc.blocks() if b.patterns == ["*"]]
        return found[-1] if found else Block(-1, "host", parse_line("Host *"), 0, None, 0, [])

    def set(self, index: Index, key: str, values: list[str], alias: str | None, nth: int | None = None) -> bool:
        """Set all values, or with nth just rewrite that line. No values unsets it. False if it didn't happen."""
        return self.set_all(index, {key: values}, alias, nth)

    def set_all(self, index: Index, options: dict[str, list[str]], alias: str | None,
                nth: int | None = None) -> bool:
        """Set several options as one undo step, creating Host * if the defaults need it.

        options is the new values by option. alias is the host ssh gets asked about. nth is as for set().
        False if it didn't happen: they backed out, a value is no good, or apply() says so.
        """
        user = (options.get("user") or [""])[0]
        if "%" in user.replace("%%", "") and user_fills_in() and user not in known_users(self.main, self.sources):
            answer = self.confirm(IS_PART_OF_NAME, [
                IN_USER_IT_MEANS_SOMETHING],
                {"y": PART_OF_NAME, "f": SSH_FILLS_IT, "c": CANCEL})
            if answer == "c":
                return False
            options = {**options, "user": [literal_user(user) if answer == "y" else user]}
        if isinstance(index, tuple):
            return self.set_marked(index, options, nth)
        if index is None and not any(options.values()) and self.block(self.doc, None).start is None:
            return True  # don't create Host * just to unset something in it

        def change() -> None:
            """Set them one by one, each after checking its values. apply() takes it all back if one is no good.
            Creates Defaults if index is None."""
            for key, values in options.items():
                for v in values:
                    error = check_value(key, v)
                    if error:
                        name = FIELD[key.lower()].label if key.lower() in FIELD else key
                        raise ValueError(f"{name} {error}")
                block = defaults_block(self.doc) if index is None else self.doc.blocks()[index]
                if nth is None:
                    set_values(self.doc, block, key, values)
                else:
                    replace_value(self.doc, block, key, nth, values[0])
        *most, last = [FIELD[k.lower()].label if k.lower() in FIELD else k for k in options]
        names = MOST_AND_LAST.format(most=', '.join(most), last=last) if most else last
        ok = self.apply(change, alias, self.on(names, index, alias))
        if ok and options.get("proxyjump"):
            self.check_jump(options["proxyjump"][0])
        for key in _NOT_YET & options.keys() if ok and not self.note else ():
            block = self.block(self.doc, index)
            value, where = inherited(self.doc, block, key, alias, self.near(self.doc, block, alias))
            if [v.lower() for v in options[key]] == ["none"] and value:
                self.message(TO_SSH_NONE_IS_SAME.format(value=value[0], where=where))
        return ok

    def where(self, index: int | None, alias: str | None) -> str:
        """Name for a form's block in undo messages. Never Targets, set_marked has its own."""
        if alias or index is None:
            return alias or DEFAULTS
        return " ".join(self.block(self.doc, index).patterns) or TOP_OF_FILE

    def on(self, name: str, index: int | None, alias: str | None) -> Edit:
        """The edit that changes this option, or the note, in a form's block."""
        where = self.where(index, alias)
        return Edit(T_ON_NAMES.format(t=name, names=where), name + AT_TOP_OF_FILE if where == TOP_OF_FILE else "", "setting")

    def check_jump(self, value: str, new: bool = False, kept: bool = False) -> None:
        """Mention hops in a ProxyJump value that no block here knows. They can still work, so it's only a heads-up.

        new: it came with a host that was just added, whose form has nothing to undo yet. kept: from way_keep(), where
        u isn't a key.
        """
        known = [b.patterns for d in [self.main] + [s.doc for s in self.sources]
                 for b in d.blocks() if b.kind == "host" and b.patterns != ["*"]]
        for hop in hops(value):
            if not set(".:%") & set(hop) and not any(host_matches(p, hop) for p in known):
                self.message(NO_HOST_CALLED_HERE.format(hop=hop))
        if value:
            survey = Survey(self.doc, [Source("", d, True) for d in self.other_files()])
            way, todo = set(), hops(value)  # everything this leads through, an old circle elsewhere is none of its business
            while todo:
                hop = todo.pop()
                if hop not in way:
                    way.add(hop)
                    line = survey.gets.get(hop, {}).get("proxyjump")
                    todo += hops(_next_stop({line.key: [line.value]})[0] or "none")[:1] if line else []
            ring = next((f for f in _find_jumps(survey) if way & set(f.circle)), None)
            if ring:
                self.message(SSH_CANT_CONNECT_NEW_HOST.format(where=ring.where, what=ring.what) if new else
                             SSH_CANT_CONNECT_KEPT.format(where=ring.where, what=ring.what) if kept else
                             SSH_CANT_CONNECT.format(where=ring.where, what=ring.what), bad=True)

    def remove(self, index: Index, key: str, nth: int, alias: str | None) -> bool:
        """Drop the nth line of an option. By position, two can hold the same value."""
        if isinstance(index, tuple):
            values = get_values(self.block(self.doc, index), key)
            return self.set_marked(index, {key: values[:nth] + values[nth + 1:]})
        line = [ln for ln in self.block(self.doc, index).options if ln.key == option_key(key)][nth]
        name = FIELD[key].label if key in FIELD else line.keyword
        return self.apply(lambda: drop_line(self.doc, line), alias, self.on(name, index, alias))

    def removed(self, done: bool, what: str) -> None:
        """Say what's gone, if done. Keeps quiet if there's already a message, that one matters more."""
        if done and not self.note:
            # a long one would push the undo part off the screen
            self.message(REMOVED_U_BRINGS_IT_BACK.format(what=what if cells(what) <= 100 else fit(what, 100) + '...'),
                         good=True)

    def unset(self, index: Index, field: Field, alias: str | None) -> bool:
        """Drop every line of it. False, with the reason on screen, if there's nothing here to unset."""
        if isinstance(index, tuple):
            return self.unset_marked(index, field.key)
        block = self.block(self.doc, index)
        if get_values(block, field.key):
            lines = sum(ln.key == field.key for ln in block.options)
            done = self.set(index, field.key, [], alias)
            if done and lines > 1 and not self.note:  # the form may only have shown one of them
                self.message(UNSET_ALL_LINES_U_BRINGS.format(label=field.label, lines=lines), good=True)
            return done
        blocks = self.near(self.doc, block, alias)
        others, where = inherited(self.doc, block, field.key, alias, blocks, TOP_OF_FILE_3)
        if others:
            then = VALUE_HERE_WOULD_ONLY_ADD if adds_up(field.key) else \
                VALUE_HERE_WOULD_BE_IGNORED if find_shadow(self.doc, block, field.key, alias, blocks) else \
                OR_SET_DIFFERENT_VALUE_HERE
            self.message(NOT_SET_HERE_IT_COMES.format(where=where, then=then))
        else:
            self.message(ALREADY_UNSET)
        return False

    def file_of(self, line: Line) -> Document:
        """Which file a line is in, ours if it's gone."""
        return next((s.doc for s in self.sources if line in s.doc.lines), self.main)

    def line_name(self, line: Line, doc: Document | None = None) -> str:
        """line 5, or line 5 of ~/.ssh/work if that isn't doc. None is the file being edited."""
        there = self.file_of(line)
        path = next((s.path for s in self.sources if s.doc is there), self.config.target)
        return LINE_LINENO.format(lineno=there.lineno(line)) + ("" if there is (doc or self.doc) else OF_PATH.format(path=tilde(path)))

    def shadow_text(self, line: Line, key: str, doc: Document | None = None) -> str:
        """Why key does nothing here: line comes first. line can also be the rival, ProxyCommand for ProxyJump.

        doc is the file here is in, None for the one being edited.
        """
        first = USES_FIRST_ONE_IT_FINDS if line.key == option_key(key) else \
            TAKES_ONLY_FIRST_OF_PROXYJUMP
        return ALREADY_SETS_AND_SSH.format(place=self.place(line, doc), keyword=line.keyword, value=line.value, first=first)

    def place(self, line: Line, doc: Document | None = None) -> str:
        """Host prod-* on line 470. doc is as for line_name()."""
        block = next(b for b in self.file_of(line).blocks() if line in b.options)
        if block.kind == "preamble":
            return AT_TOP_OF_FILE_LINE.format(line_name=self.line_name(line, doc))
        assert block.header  # only the preamble has none
        name = DEFAULTS if block.patterns == ["*"] else f"{block.header.keyword} {block.header.value}"
        return T_ON_NAMES.format(t=name if cells(name) <= 60 else fit(name, 60) + '...', names=self.line_name(line, doc))

    def cause(self, doc: Document, block: Block, key: str, line: Line | None, alias: str | None) -> Line | None:
        """The line that beats a row, or the one it gets its value from. line is the row's own, if it has one.

        doc is the file block is in.
        Asks if there are several. None, with a message unless they backed out, if there's nowhere to go.
        """
        own = next((b for b in doc.blocks() if line in b.options), block)
        alias = None if own.kind == "preamble" else alias
        blocks = self.near(doc, own, alias)
        if isinstance(block, MarkedBlock) and own.kind != "preamble":
            found = self.marked_causes(block, key)
        elif not line or adds_up(key):
            found = origins(doc, own, key, alias, blocks)
        else:
            first = next(ln for ln in own.options if ln.key == key)
            winner = find_shadow(doc, own, key, alias, blocks) or (first if first is not line else None)
            found = [winner] if winner else []
        if not found:
            self.message(NOWHERE_TO_GO_FROM_HERE)
            return None
        if len(found) == 1:
            return found[0]
        name = FIELD[key].label if key in FIELD else found[0].keyword
        picked = self.choose(GO_TO.format(name=name), [f"{self.place(ln, doc)}: {ln.value}" for ln in found], 0)
        return None if picked is None else found[picked]

    def marked_causes(self, block: MarkedBlock, key: str) -> list[Line]:
        """cause() for the marked hosts: every line that beats one of theirs, or that one gets its value from."""
        found: dict[int, Line] = {}
        for alias, b in block.each:
            others = block.others(alias, b)
            if get_values(b, key) and not adds_up(key):
                winner = find_shadow(self.doc, b, key, alias, others)
                lines = [winner] if winner else []
            else:
                lines = origins(self.doc, b, key, alias, others)
            found.update((id(ln), ln) for ln in lines)
        return list(found.values())

    def show_line(self, doc: Document, line: Line, alias: str | None, back: str) -> None:
        """Open the form a line is in, on its row. Read-only if we can't edit it there.

        doc has to be ours or one of the sources. back says where Esc goes.
        """
        block = next(b for b in doc.blocks() if line is b.header or line in b.options)
        index: int | None = block.index
        source = next((s.path for s in self.sources if s.doc is doc), "")
        if doc is self.main and (block.kind == "preamble" or block.header is self.block(doc, None).header):
            index = None  # Defaults shows the top of the file too
        if index is None or alias not in block.patterns:
            alias = None if index is None else next((p for p in block.patterns if is_concrete(p)), None)
        kept = self.floor, self.ceiling
        self.message(THIS_IS_LINE_ESC_GOES.format(lineno=doc.lineno(line), back=back))
        try:
            readonly = block.kind == "match" or bool(self.locked(doc)) or not self.open_file(doc)
            self.edit_block(doc, index, alias, readonly, source=tilde(source), goto=line)
        finally:
            self.floor, self.ceiling = kept

    def warn_shadow(self, index: Index, key: str, alias: str | None) -> None:
        """Before they change key: say so if an earlier line makes that pointless."""
        if isinstance(index, tuple):
            return self.warn_marked(index, key)
        block = self.block(self.doc, index)
        line = find_shadow(self.doc, block, key, alias, self.near(self.doc, block, alias))
        if line:
            self.message(self.shadow_text(line, key))

    def ignored(self, line: Line | None, doc: Document | None = None) -> Text:
        """A row's status when line beats it. Empty without one. doc is as for line_name()."""
        return [(IGNORED, self.warn), (Detail(SEE_LINE_NAME.format(line_name=self.line_name(line, doc))), self.warn)] if line else ""

    def field_row(self, doc: Document, block: Block, field: Field, alias: str | None, known: bool,
                  blocks: list[Block]) -> tuple[Text, Text, str]:
        """Value, status and help. Without known only some hosts get to block's file, so there's nothing to compare to."""
        if isinstance(block, MarkedBlock):
            return self.marked_row(block, field)

        def show(values: list[str]) -> str:
            return ", ".join(os.path.basename(v) if field.type == "keys" else v for v in values)

        values = get_values(block, field.key)
        others, where = inherited(doc, block, field.key, alias, blocks) if known else ([], "")
        if not values:
            mark = "[-] " if field.type == "bool" else ""
            help = field.help
            if mark and known:
                behind = "" if others else self.system_wide(alias).get(field.key, "")
                help = NOT_SET_HERE_SO_SSH.format(behind=VALUE_FROM_BLOCK.format(value=others[0], block=where) if others else behind or ITS_DEFAULT, l_goes_there=L_GOES_THERE if others else '', help=help)
            elif others:
                help = L_GOES.format(help=help)
            return [(MARK_OTHERS.format(mark=mark, others=show(others), where=where) if others else mark, self.dim)], "", help
        shown = show(values)
        if field.type == "bool":
            shown = {"yes": "[*] ", "no": "[ ] "}.get(values[0], "") + shown
        text: Text = [(shown, curses.A_BOLD)]
        missing = [v for v in values if key_missing(v)] if field.type == "keys" else []
        if adds_up(field.key):
            tail: list[tuple[str, int]] = [(NOT_FOUND_PART, self.bad)] if missing else []
            if missing and len(values) > 1:
                tail.append((Detail(MISSING_ONES.format(missing=show(missing))), self.bad))
            if others:
                tail += [(N_OTHERS.format(others=len(others)), self.dim), (Detail(OTHERS_FROM_WHERE.format(where=where)), self.dim)]
            return text, tail, \
                (L_GOES_TO_OTHERS if others else "") + field.help
        winner = find_shadow(doc, block, field.key, alias, blocks) if known else None
        why = SHADOW_TEXT_L_GOES_THERE.format(shadow_text=self.shadow_text(winner, field.key, doc)) if winner else ""
        return text, self.ignored(winner, doc), why + field.help

    def system_wide(self, alias: str | None) -> dict[str, str]:
        """What the machine's own config sets for a host, as value and where, by option. Without what's below a Match."""
        name = alias or "sshcfg-check"  # one that only Host * is about
        if name not in self.behind:
            path = None if self.config_arg else system_config()
            found: dict[str, str] = {}
            whole = with_system(Document([]), path, os.path.join(ssh_home(), ".ssh")) if path else None
            if whole:
                for origin, certain in reach(whole, load_includes(whole, os.path.join(ssh_home(), ".ssh"))[0], name):
                    line = origin.line
                    if certain and beats(line, line):
                        found.setdefault(line.key, VALUE_FROM_BLOCK.format(value=_decode(line, 'single'), block=origin.path or path))
            self.behind = {**self.behind, name: found}
        return self.behind[name]

    def open_row(self, row: Row) -> None:
        """A host's form, wherever it is. Read-only if we can't edit it there."""
        readonly = row.block.kind == "match" or bool(self.locked(row.doc))
        if readonly or self.open_file(row.doc):
            self.edit_block(row.doc, row.block.index, row.alias, readonly, source=tilde(row.source or ""))

    def edit_block(self, doc: Document, index: Index, alias: str | None, readonly: bool = False,
                   at: int = 0, source: str = "", goto: Line | None = None) -> None:
        """The form. Everything a block can hold, on one screen. Returns when they leave it. See fill_form()."""
        with self.editing(self.doc if readonly else doc):
            self.fill_form(doc, index, alias, readonly, at, source, goto)
        if not self.away and len(self.layers) == 1:
            self.close_idle()

    def rejected_lines(self, doc: Document) -> Container[int]:
        """The lines of a file that ssh rejects."""
        if doc is self.main:
            return {p.line for p in self.problems if p.line}
        paths = {s.path for s in self.sources if s.doc is doc} | {p for p, d in self.files.items() if d is doc}
        found = (re.match(r"(/.+?):? line (\d+): ", p.text) for p in self.problems if not p.line)
        return {int(m[2]) for m in found if m and m[1] in paths}

    def fill_form(self, doc: Document, index: Index, alias: str | None, readonly: bool, at: int, source: str,
                  goto: Line | None) -> None:
        """edit_block() once doc is the one edits go to.

        alias is the host they came in with, None if it's not about a single one. It decides
        what counts as inherited or ignored. at is the row to start on, goto a line to start on instead. source is
        the file it's from if that isn't ours, only for show. Undo and redo stay within what's done in here.
        """
        ours = doc is self.doc
        self.floor, find, typing = len(self.undos), "", False
        self.ceiling = self.redos, len(self.redos)
        again = None if at or goto else self.changed  # doing the same to several hosts is common. See open_setting() too
        at = at or int(isinstance(index, tuple))  # past Address, that's the one thing hosts never have in common
        had: list[Line] = []  # every Host line this block has had: an edit or undo can take a block away above it

        def rename() -> None:
            """Change the aliases, and go where that leaves the block."""
            nonlocal index
            assert isinstance(index, int)
            index = self.edit_patterns(index)

        def find_again() -> None:
            """Go where the block is now. A form l went to can take one away above it as well."""
            nonlocal index
            if isinstance(index, int) and had:
                now = doc.blocks()
                if index >= len(now) or not any(now[index].header is h for h in had):
                    index = next((b.index for h in reversed(had) for b in now if b.header is h), index)
        with self.layer():
            while True:
                find_again()
                block = self.block(doc, index)
                if isinstance(index, int) and block.header and not any(block.header is h for h in had):
                    had.append(block.header)
                # rebuilt after every action, any edit can add, drop or move rows
                blocks = self.near(doc, block, alias)
                known = ours or any(s.doc is doc and s.listed for s in self.sources) and self.reading().reads(doc)
                items: list[Item] = []
                actions: list[tuple[Callable[[], object], Callable[[], object] | None]] = []  # change it, unset it
                held: list[list[Line] | tuple[Line, ...]] = []  # the lines each row is about
                head = ""

                rejected = self.rejected_lines(doc)

                def row(label: str, value: Text, caption: str, help: str, edit: Callable[[], object],
                        unset: Callable[[], object] | None = None, tail: Text = "",
                        lines: list[Line] | tuple[Line, ...] = ()) -> None:
                    """Add one to the form. If edit returns an option's name, the form goes to its row."""
                    if rejected and any(doc.lineno(ln) in rejected for ln in lines):
                        tail = [(SSH_REJECTS, self.bad)]
                    if isinstance(value, str):
                        value = [(value, curses.A_BOLD)]
                    items.append(Item([(pad(label, LABEL - 1) + " ", 0)] + value, head, caption, help, tail))
                    actions.append((edit, unset))
                    held.append(lines)

                def raw_row(line: Line, i: Index, alias: str | None) -> None:
                    """A single line as is, for options without a row of their own and those above the first host."""
                    field = FIELD.get(line.key)
                    own = block if i == index else doc.blocks()[0]
                    same = [ln for ln in own.options if ln.key == line.key]

                    def edit() -> None:
                        """The option's own widget for the first one at the top of the file, or else edit_line()."""
                        if field and i == 0 and line is same[0]:  # top of file
                            self.edit_field(0, field, None)
                        else:
                            self.edit_line(i, line, alias)
                    winner = None
                    if known and not adds_up(line.key):
                        if isinstance(own, MarkedBlock):
                            winner = next(iter(self.marked_causes(own, line.key)), None)
                        else:
                            winner = find_shadow(doc, own, line.key, alias, blocks)
                        winner = winner or (same[0] if line is not same[0] else None)
                    row(field.label if field else line.keyword, line.value, field.name if field else line.keyword,
                        (SHADOW_TEXT_L_GOES_THERE.format(shadow_text=self.shadow_text(winner, line.key, doc)) if winner else "")
                        + describe(line.keyword.replace('"', "")),
                        edit,
                        lambda: self.removed(
                            self.remove(i, line.key, next(n for n, ln in enumerate(same) if ln is line), alias),
                            f"{line.keyword} {line.value}"),
                        self.ignored(winner, doc), [line])

                title, sub = " ".join(block.patterns) or (
                    f"{block.header.keyword} {block.header.value}".strip() if block.header else TOP_OF_FILE_4), ""
                if block.patterns == ["*"]:
                    title = DEFAULTS_HOST
                    sub = THESE_APPLY_TO_EVERY_HOST
                    if get_note(doc, block):
                        assert not isinstance(index, tuple)  # marked blocks have no patterns
                        row(*self.note_row(doc, block, index, alias))
                    head = TOP_OF_FILE_BEATS_EVERY
                    for line in doc.blocks()[0].options if index is None else []:
                        if line.key != "include":
                            raw_row(line, 0, None)
                elif block.kind == "host":
                    assert isinstance(index, int)  # None is always Host *, and marked ones have their own kind
                    row(ALIAS, title, ALIAS,
                        SHORT_NAME_YOU_TYPE,
                        rename,
                        lambda: self.message(HOST_NEEDS_ALIAS_TO_DELETE))
                    row(*self.note_row(doc, block, index, alias))
                    if len(block.patterns) > 1:
                        sub = SHARED_BY_CHANGES_HERE_APPLY.format(patterns=', '.join(block.patterns))
                if isinstance(block, MarkedBlock):
                    assert isinstance(index, tuple)  # nothing else gets one
                    title, sub = self.marked_title(index)
                if readonly:
                    why = SSHCFG_DOESNT_CHANGE_MATCH if block.kind == "match" else self.locked(doc)
                    sub = READ_ONLY_WORD + ("" if doc is self.main else FROM_SOURCE.format(source=source)) + (
                        f": {why}" if why else "") + V_SHOWS_WHAT_SSH_DOES
                for group in GROUPS:
                    head = group
                    for f in FIELDS:
                        if f.group == group and f.key not in self.hidden:
                            text, tail, help = self.field_row(doc, block, f, alias, known, blocks)
                            row(f.label, text, f.name, help, partial(self.edit_field, index, f, alias),
                                partial(self.unset, index, f, alias), tail,
                                [ln for ln in block.options if ln.key == f.key])
                head = OTHER_OPTIONS
                for line in block.options:
                    if line.key == "include":
                        row("Include", line.value, "Include",
                            READS_MORE_SETTINGS,
                            lambda: self.message(INCLUDE_LINES_ARE_READ),
                            lambda: self.message(INCLUDE_LINES_ARE_READ))
                    elif line.key not in FIELD or line.key in self.hidden:
                        raw_row(line, index, alias)
                for f in self.marked_others(block) if isinstance(block, MarkedBlock) else []:
                    text, tail, help = self.field_row(doc, block, f, None, known, blocks)
                    row(f.label, text, f.name, help, partial(self.edit_text, index, f, "", None),
                        partial(self.unset, index, f, None), tail)
                if not readonly:
                    row(ADD_OPTION, "", OTHER_OPTIONS,
                        EVERYTHING_ELSE_SSH_CAN_DO,
                        lambda: self.add_other(index, alias), lambda: self.message(NOTHING_TO_UNSET_HERE))

                if goto:
                    # its own row, or the one it was in before it went
                    found = [i for i, lines in enumerate(held) if goto in lines] or [
                        i for i, x in enumerate(items) if not again and option_key(x.caption) == goto.key
                        and x.head != TOP_OF_FILE_BEATS_EVERY]
                    if found or goto is block.header:
                        at, again = found[0] if found else 0, None
                    goto = None
                if again:
                    at, again = next((i for i, x in enumerate(items) if (x.head, x.text[0][0]) == again), at), None

                def matches() -> list[int]:
                    """Rows that match what's typed after /, best first."""
                    # names first, or a word in some help text would win over the option itself
                    want = find.lower()
                    names = [i for i, x in enumerate(items) if want in f"{x.text[0][0]} {x.caption}".lower()]
                    return names + [i for i, x in enumerate(items) if want in str(x.help).lower() and i not in names]

                screens = ("form",) if readonly else ("form", "edit")
                footer = self.footer("find") if typing else self.footer(*screens, when=("found",) * bool(find))
                wide = max(20, self.scr.getmaxyx()[1] - 3)
                rows = max(len(wrap(str(i.help), wide)) for i in items)

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the form, with the selected option's help at the bottom."""
                    assert item  # the form always has rows
                    y, height = self.frame(f"{tilde(self.store.target)} > {title}", footer, sub,
                                           item.caption, item.help, rows)
                    if typing:
                        self.put(1, " " * (self.scr.getmaxyx()[1] - 1))
                        x = self.put(1, FIND_PART, self.accent, 1)
                        x = self.put(1, cut_start(find, self.scr.getmaxyx()[1] - x - 12), 0, x)
                        self.caret = 1, x
                        self.put(1, "" if matches() else self.elsewhere(find, readonly), self.warn, x)
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, key = self.menu(items, paint, at, typing)
                edit, unset = actions[at]
                was = list(self.doc.lines)
                row_key, done = (items[at].head, items[at].text[0][0]), len(self.undos)
                if typing:
                    if key == ESC or key in ENTER:
                        typing = False
                    elif self.typed(find, key) != find:  # a resize ends up here too
                        find = self.typed(find, key)
                        at = next(iter(matches()), at)
                    continue
                if key == ESC:
                    return
                if key == "?":
                    self.show_help(*screens, "find")
                elif key == "/":
                    find, typing = "", True
                elif key == "n" and find:
                    found = matches()
                    if not found:
                        self.message(NOTHING_MATCHES_FIND.format(find=find))
                    else:
                        at = found[(found.index(at) + 1) % len(found)] if at in found else found[0]
                elif key == "v":
                    self.view(alias, block)
                elif key == "l":
                    mine = next(iter(held[at]), None)
                    target = None
                    if known:
                        target = self.cause(doc, block, mine.key if mine else items[at].caption.lower(), mine, alias)
                    else:
                        self.message(SSH_ONLY_READS_THIS_FILE)
                    if target and any(target in lines for lines in held):
                        goto = target
                        self.message(THIS_IS_LINE.format(lineno=doc.lineno(target)))
                    elif target:
                        self.show_line(self.file_of(target), target, alias, title)
                        goto, again = mine, row_key  # an edit in there can move the rows here
                        done = len(self.undos)
                elif readonly:
                    if key in ENTER + UNDO + (REDO, " ", "x", "s"):
                        self.message(THIS_IS_MATCH_BLOCK if block.kind == "match" else
                                     IS_READ_ONLY_HERE.format(path=source, why=self.locked(doc)) if self.locked(doc) else
                                     THIS_FILE_IS_READ)
                elif key == "s":
                    self.save()
                elif key in UNDO:
                    self.undo(self.floor)
                    find_again()
                    goto = self.moved(index, was)
                elif key == REDO:
                    self.redo(self.ceiling)
                    find_again()
                    goto, done = self.moved(index, was), len(self.undos)
                elif key == "x" and unset:
                    before = len(self.undos)
                    if unset() and len(self.undos) > before and not self.note:
                        name = items[at].caption
                        name = FIELD[name.lower()].label if name.lower() in FIELD else name
                        self.message(UNSET_U_BRINGS_IT_BACK.format(name=name), good=True)
                elif key in ENTER or key == " ":
                    row_to = edit()
                    if isinstance(row_to, str):  # it has a row of its own
                        at = next((i for i, x in enumerate(items) if x.caption == row_to and x.text[0][0].strip()
                                   == FIELD[row_to.lower()].label and i), at)
                if len(self.undos) > done:
                    self.changed = row_key
                find_again()
                if index is not None and block.kind == "host" and ours:
                    assert isinstance(index, int)  # marked ones aren't kind host
                    names = doc.blocks()[index].patterns
                    if alias not in names:
                        alias = next((n for n in names if is_concrete(n)), None)

    def moved(self, index: Index, was: list[Line]) -> Line | None:
        """The line of this form an undo or redo changed. Or removed, then it's one of was."""
        block, line = self.changed_block(was)
        here = self.block(self.doc, index)
        if index is None and (not block or line is here.header):  # Host * came or went along with it
            return next((ln for lines in line_diff(was, self.doc.lines) for ln in lines if ln.kind == "option"), None)
        ours = block and (block.header is here.header or (index is None and block.kind == "preamble"))
        return line if ours else None

    def edit_patterns(self, index: int) -> int:
        """Change the aliases of a Host block. On a rename, offers to update the hosts that jump through it.

        Returns where the block is now: taking a name away can fold a list of names above it into another block.
        """
        header = self.block(self.doc, index).header
        assert header  # it's a Host block, those have one
        text = header.value
        while True:
            said = self.prompt(ALIAS, text, ALIAS,
                               SEPARATE_SEVERAL_WITH_SPACES)
            if said is None:
                return index
            text = said
            names = split_args(text)
            if names != self.block(self.doc, index).patterns:  # as it was, it stays as it was
                names = list(dict.fromkeys(names))  # the same one twice would look like two hosts
            alias = next((n for n in names if is_concrete(n)), None)
            if any(self.included(n) for n in names if n not in self.block(self.doc, index).patterns):
                continue
            block = self.block(self.doc, index)
            # more likely a note that landed here, the form opens on this row. Only one more behind the first is no accident
            if len(block.patterns) == 1 and len(names) > 1 and all(map(is_concrete, block.patterns + names)) and (block.patterns[0] != names[0] or len(names) > 2):
                note = {} if get_note(self.doc, block) else {"n": MAKE_IT_NOTE}
                answer = self.confirm(GIVE_IT_ALIASES.format(n=len(names)), [EACH_WORD_IS_ALIAS.format(n=len(names), names=few(names))],
                                      {"y": USE_AS_ALIASES, **note, "c": CANCEL})
                if answer == "n":
                    self.write_note(index, text, block.patterns[0])
                    return index
                if answer != "y":
                    continue
            old = list(dict.fromkeys(n for n in block.patterns if is_concrete(n) and n not in names))
            new = list(dict.fromkeys(n for n in names if is_concrete(n) and n not in block.patterns))
            pairs = list(zip(old, new)) if len(old) == len(new) else []  # what became what. Else there's no telling
            behind = self.dependents(old, block)
            far = list({(id(d), b.index): (d, b) for was, _ in pairs for d, b in self.far_jumpers(was)}.values())
            # unless there's one for each, a block's first name stands for the ones that are new to it
            moves = dict(self.leaving(old, {index}))
            stays = next((n for n in block.patterns if is_concrete(n) and n in names), None)
            for was, now in pairs:
                moves[was] = ([] if was in moves else [was]) + [now]
            if new and not pairs and (old or stays):
                was = old[0] if old else stays or ""
                moves[was] = ([] if was in moves else [was]) + new
            wide = [b for b in self.doc.blocks() if b.options and b.patterns not in (["*"], block.patterns)
                    and not all(map(is_concrete, b.patterns))
                    and any(host_matches(b.patterns, was) and not host_matches(b.patterns, now) for was, now in pairs)]
            stuck = [b for b in behind if b.kind == "match"] + [b for d, b in far if b.kind == "match" or self.locked(d)]
            far = [(d, b) for d, b in far if b not in stuck]
            behind = sorted((b for b in behind if b.kind != "match"), key=lambda b: b.index)
            follow = False
            # without an address the alias is the address, so a new one connects somewhere else
            before = self.ledger()
            bare = [(was, now) for was, now in pairs if not any(ln.kind == "option" and ln.key == "hostname" and not when
                                                                for _, ln, when in before.lines(was))]
            # with other names on the line it'd be their address too
            stay = len(pairs) == len(bare) == 1 and block.patterns == old and names == new and bool(re.search(r"[.:]", old[0]))
            if stay:
                answer = self.confirm(KEEP_CONNECTING.format(old=old[0]), [
                    IT_HAS_NO_ADDRESS.format(new=new[0], new2=new[0])],
                    {"y": SET_ADDRESS.format(old=fit(old[0], 30)), "n": LEAVE_IT_OUT, "c": CANCEL})
                if answer == "c":
                    continue
                stay = answer == "y"
            fixed = MATCH_BLOCKS_ARE_READ_ONLY if all(b.kind == "match" for b in stuck) else THOSE_ARE_READ_ONLY_HERE
            every = behind + [b for _, b in far]
            behind_pairs = [(was, now) for was, now in pairs if any(
                b.kind != "match" for b in self.dependents([was], block) + [b for _, b in self.far_jumpers(was)])]
            if pairs and every:
                them = IT if len(every) == 1 else THEM
                lines: list[Text] = [POINT_TO_TOO.format(who_jumps=self.who_jumps(every), behind_pairs=few([w for w, _ in behind_pairs]), them=them, behind_pairs2=few([n for _, n in behind_pairs]))]
                if stuck:
                    lines.append(WONT_BE_UPDATED.format(block_names=self.block_names(stuck), fixed=fixed))
                answer = self.confirm(RENAME_BEHIND_PAIRS.format(behind_pairs=few([w for w, _ in behind_pairs])), lines, {"y": UPDATE, "n": LEAVE_AS, "c": CANCEL})
                if answer == "c":
                    continue
                follow = answer == "y"
            also = {id(d): d for d in self.naming(moves) + [d for d, _ in far if follow]}
            if also and not all(map(self.open_file, also.values())):
                return index

            was_by = self.ledger()
            for was, _ in pairs:
                was_by.gets(was)  # it reads the blocks only once, so have it do that now

            head: list[Line | None] = []  # its Host line once it's renamed

            def where() -> int:
                return next((b.index for b in self.doc.blocks() if head and b.header is head[0]), index)

            def change() -> None:
                """Rename the host, and in the Jump through of the ones behind it if they said so."""
                def rename() -> None:
                    """Give the block its new names, and remember which Host line that one took over from."""
                    was = self.doc.blocks()[index].header
                    set_patterns(self.doc, self.doc.blocks()[index], names)
                    head[:] = [self.doc.blocks()[index].header]
                    if was and head[0] and head[0] is not was:
                        self.heirs[id(head[0])] = was, head[0]  # for carry_history()
                self.follow_names(rename, moves)
                if stay:
                    set_values(self.doc, self.doc.blocks()[where()], "hostname", [old[0]])
                for was, now in pairs if follow else []:
                    blocks = {id(d): d.blocks() for d in [self.doc] + [d for d, _ in far]}  # each one only changes its own line, so these stay good
                    for d, b in [(self.doc, b) for b in behind] + far:
                        point_jump(d, blocks[id(d)][b.index], was, now)
            if self.apply(change, alias, Edit(RENAMING_TO.format(patterns=' '.join(block.patterns), names=' '.join(names)), RENAMED_PATTERNS.format(patterns=' '.join(block.patterns), names=' '.join(names)), "rename")):
                index = where()
                block = self.block(self.doc, index)
                notes = []
                if follow:
                    hosts = sum(b.kind == "host" for b in every)
                    what = [TOP_OF_FILE_3] * (hosts < len(every)) + \
                        [N_HOST.format(n=hosts, s='s' * (hosts > 1))] * bool(hosts)
                    notes.append(RENAMED_TO_AND_UPDATED_U.format(behind_pairs=few([w for w, _ in behind_pairs]), behind_pairs2=few([n for _, n in behind_pairs]), what=AND.join(what)))
                for name in old:
                    left = self.dependents([name], block, names) + ([] if follow or name in names else [
                        b for _, b in self.far_jumpers(name)])
                    if left:
                        why = ONLY_WILDCARDS_MATCH if self.loosely(name, block) else IS_GONE_2
                        notes.append(WHICH_NOW.format(who_jumps=self.who_jumps(left), name=name, why=why))
                to = self.ledger().winner(new[0], "hostname") if stay else None
                if to and to[1].value == quote_arg(old[0]):
                    notes.append(STILL_CONNECTS.format(new=new[0], old=old[0]))
                elif to:
                    notes.append(SETS_ANOTHER_ADDRESS.format(to=_spot(to[0]), new=new[0], value=to[1].value))
                after = self.ledger()
                gone = [] if to else [(was, now) for was, now in bare if not after.winner(now, "hostname") and not any(
                    ln.key == "hostname" for _, ln, when in after.lines(now) if when)]
                if gone:
                    notes.append(SO_SSH_LOOKS_FOR_NOW.format(gone=few([n for _, n in gone]), which=HAS_NO_ADDRESS_2 if len(gone) == 1 else HAVE_NO_ADDRESS, gone2=few([n for _, n in gone]), gone3=few([w for w, _ in gone])))
                if wide:
                    lost = [now for was, now in pairs if any(host_matches(b.patterns, was) and not host_matches(b.patterns, now) for b in wide)]
                    notes.append(NO_LONGER_GET_SHARED_SETTINGS.format(lost=few(lost), s='s' * (len(lost) == 1), block_names=self.block_names(wide)) +
                                 (ITS_NEW_NAME_DOESNT_MATCH if len(lost) == 1 else NEW_NAMES_DONT_MATCH))
                other: dict[str, str] = {}  # what's different by who it's about, without saying the same twice
                for was, now in pairs:
                    said = self.by_name(was_by, was, now, bool(stay))
                    same = next((n for n, text in other.items() if text.replace(n, now).replace(dict((b, a) for a, b in pairs)[n], was) == said), "")
                    if said:
                        other[now] = "" if same else said
                        notes.append(SAME_FOR.format(now=now) if same else said)
                if stuck and notes:
                    were = WASNT if len(stuck) == 1 else WERENT
                    notes.append(BLOCK_NAMES_WERE_UPDATED_FIXED.format(block_names=self.block_names(stuck), were=were, fixed=fixed))
                if notes:
                    self.message(" ".join(notes), good=follow and not stuck and not wide and not other)
                return index

    def by_name(self, before: Ledger, old: str, new: str, moved: bool = False) -> str:
        """What's different for a host only because of its new name, in a sentence. Empty if nothing is.

        before is from before that. moved: it got its old name as the address, so never mind that one.
        """
        after = self.ledger()
        found = differences(before, old, after, new)
        if moved:
            found.pop("hostname", None)
        said = [DOESNT_GET_SAME_AS_BECAUSE.format(new=new, old=old, values='; '.join(found.values()))] * bool(found)
        at = after.winner(new, "hostname")
        if at and "hostname" not in found and "%h" in at[1].value:
            a, b = (_decode(at[1], "single").replace("%h", n) for n in (old, new))
            said.append(CONNECTS_TO.format(new=new, b=b, old=old, a=a))
        early: set[int] = set()  # Match blocks behind the line that sets the address, their host goes by that
        address = False
        for _, line, when in after.lines(new):
            if line.kind == "header" and address:
                early.add(id(line))
            address = address or line.key == "hostname" and not when
        for doc in [self.main] + [s.doc for s in self.sources]:
            for m in doc.blocks():
                if m.kind != "match" or not m.header or not any(
                        host_matches(p, old) != host_matches(p, new) for p in match_names(
                            m.header, ("originalhost",) if id(m.header) in early else ("originalhost", "host"))):
                    continue
                first = [after.winner(new, share_key(ln)) for ln in m.options if ln.key != "include" and not adds_up(ln.key)]
                if m.options and not (len(first) == len(m.options) and all(
                        w and any(w[0].header is b.header for b in doc.blocks()[:m.index]) for w in first)):
                    said.append(GOES_BY_NAME.format(m=_spot(m), new=new))
        return " ".join(said)

    def edit_field(self, index: Index, field: Field, alias: str | None) -> None:
        """Change an option with whatever fits its type. Yes/no ones flip right away."""
        values = get_values(self.block(self.doc, index), field.key)
        current = values[0] if values else ""
        block = self.block(self.doc, index)
        blocks = self.near(self.doc, block, alias)
        other = inherited(self.doc, block, field.key, alias, blocks)[0]
        if field.type == "bool":
            # start with the value that changes something
            order = ["no", "yes"] if other == ["yes"] else ["yes", "no"]
            following = {order[0]: [order[1]], order[1]: []}.get(current, [order[0]])
            if self.set(index, field.key, following, alias) and field.key == "identitiesonly" and following == ["yes"] \
                    and not isinstance(index, tuple) \
                    and not get_values(block, "identityfile") + inherited(self.doc, block, "identityfile", alias, blocks)[0]:
                self.message(NO_KEY_CHOSEN_YET)
            return
        self.warn_shadow(index, field.key, alias)
        if field.type == "enum":
            self.pick(index, field, current, alias, [(c, c) for c in accepted_choices(field)],
                      SOMETHING_ELSE_END if field.custom else None)
        elif field.type == "user":
            self.pick_user(index, field, current, alias)
        elif field.type == "keys":
            done = len(self.undos)
            self.pick_keys(index, field, alias)
            if isinstance(index, tuple):
                self.one_undo(done)
        elif field.type == "list":
            self.edit_list(index, field, alias)
        elif field.key == "proxyjump":
            self.pick_jump(index, field, current, alias)
        else:
            self.edit_text(index, field, current, alias)

    def edit_text(self, index: Index, field: Field, text: str, alias: str | None) -> None:
        """Ask for a value until it's a good one or they back out. text is what to start with, empty unsets it.

        A whole ssh command as the address gets split up over the other options.
        """
        while True:
            said = self.ask_value(field.name, text) if field.key in MORE or field.key in ALGORITHMS else \
                self.prompt(field.label, text, field.name, field.help)
            if said is None:
                return
            text = said
            if field.key == "hostname" and _BRACKETS.fullmatch(text):
                text = text[1:-1]  # copied from a URL
            options = {field.key: typed_values(field.key, text)[:1] if text else []}
            if self.direct(field.key, options[field.key]):
                options = {"proxycommand": ["none"], "proxyjump": []}
            try:
                login = read_command(text) if field.key == "hostname" else None
            except ValueError as e:
                self.message(str(e))
                continue
            if login:
                login = self.usable(login, True)
                options = dict(login.options)
                parts = [f"{FIELD[k].label} {options[k][0]}" for k in ("user", "hostname", "port") if k in options]
                lines: list[Text] = [", ".join(parts)]
                lines += ["".join(t for t, _ in row) for row in self.settings(login._replace(
                    options={k: v for k, v in options.items() if k not in ("user", "hostname", "port")}))]
                lines += [self.left_out(login)] if login.dropped else []
                if self.confirm(SPLIT_THIS_UP, lines, {"y": SPLIT, "n": KEEP_EDITING}) == "n":
                    continue
                for key in filter(adds_up, options):  # next to the ones it has
                    old = get_values(self.block(self.doc, index), key)
                    options[key] = old + [v for v in options[key] if v not in old]
            if self.set_all(index, options, alias):
                return

    def pick_user(self, index: Index, field: Field, current: str, alias: str | None) -> None:
        """Choose from the users the config has already, and their own name here."""
        users = [(u, u) for u in known_users(self.main, self.sources)]
        self.pick(index, field, current, alias, users, SOMEONE_ELSE)

    def pick_jump(self, index: Index, field: Field, current: str, alias: str | None) -> None:
        """Choose a host to go through, the ones already used for that first."""
        block = self.block(self.doc, index)
        used = {h for d in [self.main] + [s.doc for s in self.sources] for b in d.blocks() for v in get_values(b, "proxyjump") for h in hops(v)}
        hosts: dict[str, str] = {}  # address by alias
        for r in self.rows:
            if r.alias and r.alias not in block.patterns:
                hosts[r.alias] = hosts.get(r.alias) or r.hostname  # an alias can have two blocks, the first wins
        names = sorted(hosts, key=lambda n: n not in used)  # bastions first
        # a very long alias gets cut on its own, it doesn't push out the other addresses
        room = self.scr.getmaxyx()[1] - 16 - max(map(cells, hosts.values()), default=0)
        wide = min(max(map(cells, names), default=0), max(20, room))
        options = [(f"{n}{' ' * (wide - cells(n))}  {hosts[n]}".rstrip(), n) for n in names]
        if current == "none" or inherited(self.doc, block, "proxyjump", alias, self.near(self.doc, block, alias))[0]:
            options.insert(0, (NONE_CONNECT_DIRECTLY, "none"))
        self.pick(index, field, current, alias, options, SOMEWHERE_ELSE)

    def pick(self, index: Index, field: Field, current: str, alias: str | None,
             options: list[tuple[str, str]], other: str | None) -> None:
        """Choose a value and set it. options are what to show and the value behind it.

        other is the label of the row to type one instead, None if only these will do.
        """
        if current and current not in [v for _, v in options]:
            options.insert(0, (current, current))
        values = [v for _, v in options]
        free: list[str] = []
        picked = self.choose(field.label, [label for label, _ in options] + ([other] if other else []) + [UNSET_WORD],
                             values.index(current) if current else None, field.name, field.help, free if other else None)
        if picked is None:
            return
        if free and self.direct(field.key, free):
            self.set_all(index, {"proxycommand": ["none"], "proxyjump": []}, alias)
            return
        if free:
            self.set(index, field.key, free, alias)
            return
        if other and picked == len(values):
            keep = field.type == "enum" or current not in values[1:]
            self.edit_text(index, field, current if keep else "", alias)
        elif self.direct(field.key, values[picked:picked + 1]):
            self.set_all(index, {"proxycommand": ["none"], "proxyjump": []}, alias)
        elif picked < len(values):
            self.set(index, field.key, [values[picked]], alias)
        else:
            self.unset(index, field, alias)

    @staticmethod
    def direct(key: str, values: list[str]) -> bool:
        """Whether that's no jump host, for an ssh that takes ProxyJump none for a host called none.

        Then it has to be ProxyCommand none.
        """
        return key == "proxyjump" and [v.lower() for v in values] == ["none"] and jumps_to_none()

    def pick_keys(self, index: Index, field: Field, alias: str | None) -> None:
        """Tick the private keys to use, from ~/.ssh or by path. The first ones may bring up IdentitiesOnly."""
        old = get_values(self.block(self.doc, index), field.key)
        found = find_keys(os.path.expanduser("~/.ssh"))
        # existing values keep their own spelling, even when we know the key
        rows: list[list[str]] = []  # name, value, info, and * if it's ticked
        for value in old:
            known = next((k for k in found if k.path == os.path.expanduser(value.replace("%%", "%"))), None)
            if known:
                found.remove(known)
            info = known.info if known else NOT_FOUND if key_missing(value) else ""
            rows.append([known.name if known else value, value, info, "*"])
        rows += [[k.name, tilde(k.path).replace("%", "%%"), k.info, ""] for k in found]
        at, touched, find = 0, None, ""  # last row toggled, and the name they're typing
        lead = ""  # a j or k that starts it, or only moved
        dropped = None  # old keys that went without being unticked one by one
        if not rows:
            self.message(NO_PRIVATE_KEYS_IN_SSH)

        def named(text: str) -> list[int]:
            """The rows with that in their name, the ones that start with it first."""
            return [i for how in (str.startswith, str.__contains__) for i, r in enumerate(rows) if text and how(r[0].lower(), text.lower())]

        with self.layer(field.name, field.help):
            while True:
                wide, _ = column_widths([(name, info) for name, _, info, _ in rows] or [("", "")],
                                        self.scr.getmaxyx()[1] - 14)
                items = [Item([(f"[{'*' if on else ' '}] {pad(name, wide)}  ", 0),
                               (info, self.bad if info == NOT_FOUND else 0)]) for name, _, info, on in rows]
                size = wide + 10 + max((cells(clean(r[2])) for r in rows), default=0), len(rows) + 2
                self.steps = "", 0.0
                at, key = self.popup(field.label + f": {find}" * bool(find), items + [Item(ENTER_PATH), Item(NEW_KEY_END)],
                                     ENTER_USE_SPACE_PICK_SEVERAL, at, bool(find), size=size, letters=True)
                if key == ESC and find:
                    find = ""
                    continue
                if key == ESC:
                    return
                if key == "/" and not find:
                    continue  # finds in other lists, and here typing does that anyway
                if key != " " and self.typed(find, key) != find:
                    moved_by, when = self.steps  # a j or k that was the first letter
                    if not find:
                        lead = moved_by if 0 < len(moved_by) < 3 and time.monotonic() - when < 1 else ""
                        find = lead
                    find = self.typed(find, key)
                    hits = named(find)
                    if not hits and lead and find.startswith(lead) and named(find[len(lead):]):  # so it did only move
                        find, lead = find[len(lead):], ""
                        hits = named(find)
                    at = (hits or [len(rows)])[0]  # with no such key they likely want to type where it is
                    continue
                if key in ENTER or key == " ":
                    if find and key != " " and touched is not None and at < len(rows):
                        rows[at][3] = "*"  # typed its name, so they want that one as well
                    find = ""
                if at == len(rows) and (key in ENTER or key == " "):
                    path = self.prompt(PATH_TO_PRIVATE_KEY, "~/.ssh/", field.name, field.help)
                    if path:
                        path = re.sub(r"^~/\.ssh/(?=[~/\"'])", "", path)  # typed after the prefill
                        path = split_args(path)[0] if path[0] in "\"'" and len(split_args(path)) == 1 else path
                        if "%" in path and os.path.isfile(os.path.expanduser(path)):
                            path = path.replace("%", "%%")  # that's its name, and ssh would fill something in
                        if path.endswith("/") or os.path.isdir(os.path.expanduser(path)):
                            self.message(THATS_FOLDER_ADD_KEYS_FILE)
                            continue
                        if path.endswith(".pub"):
                            self.message(THATS_PUBLIC_HALF_SPACE.format(path=path[:-4]))
                        there = next((i for i, r in enumerate(rows)
                                      if os.path.expanduser(r[1]) == os.path.expanduser(path)), None)
                        if there is not None:
                            at = touched = there
                            rows[at][3] = "*"
                            continue
                        touched = at
                        rows.append([path, path, NOT_FOUND if key_missing(path) else "", "*"])
                elif at == len(rows) + 1 and (key in ENTER or key == " "):
                    path = self.new_key(self.key_purpose(index, alias))
                    if path:
                        self.pick_new_key(index, field, alias, [r[1] for r in rows if r[3]], path)
                        return
                elif key == " ":
                    rows[at][3], touched = "" if rows[at][3] else "*", at
                elif key in ENTER:
                    # they mean the one they're on, unless they've been ticking boxes
                    if not rows[at][3] and (touched is None or (touched != at and not any(r[3] for r in rows))):
                        for i, r in enumerate(rows):
                            r[3] = "*" if i == at else ""
                        dropped = [r[0] for i, r in enumerate(rows[:len(old)]) if i != at]
                    break
        values = [value for _, value, _, on in rows if on]
        done = self.set(index, field.key, values, alias)
        if not done or old or not values:
            if done and dropped and not self.note:
                self.say_switched(rows[at][0], dropped, at < len(old),
                                  bool(self.setting_from(index, field.key, alias)))
            return
        only = FIELD["identitiesonly"]
        stays = self.other_keys(index, alias)
        if not get_values(self.block(self.doc, index), only.key) and not self.setting_from(index, only.key, alias) \
                and self.confirm(
                ONLY_OFFER_CHOSEN_KEYS,
                [OTHERWISE_SSH_ALSO_TRIES_ANY,
                 TOO_MANY_WRONG_ONES, *stays],
                {"y": ONLY_THESE, "n": LEAVE_IT}) == "y":
            self.set(index, only.key, ["yes"], alias)

    def other_keys(self, index: Index, alias: str | None) -> list[Text]:
        """A line about the keys a host gets from elsewhere, IdentitiesOnly doesn't stop those. Empty without any."""
        block = self.block(self.doc, index)
        each = [(a, b, block.others(a, b)) for a, b in block.each] if isinstance(block, MarkedBlock) else \
            [(alias, block, self.near(self.doc, block, alias))]
        found: dict[str, list[str]] = {}
        for a, b, blocks in each:
            values, where = inherited(self.doc, b, "identityfile", a, blocks)
            mine = get_values(b, "identityfile")
            found.setdefault(where, []).extend(v for v in values if v not in mine and v.lower() != "none" and not key_missing(v))
        said = [VALUE_FROM_BLOCK.format(value=few(list(dict.fromkeys(os.path.basename(v) for v in values))), block=where) for where, values in found.items() if values]
        return [[(SSH_GOES_ON_OFFERING.format(said=few(said)), self.warn)]] if said else []

    # making a key

    def key_purpose(self, index: Index, alias: str | None) -> str:
        """What a new key is for in a word, to name it after: the alias, or what the marked ones have in common."""
        if isinstance(index, tuple):
            names = [a for _, a in index]
            if len(names) == 1:
                return names[0]
            same = os.path.commonprefix(names).rstrip("0123456789-_.")
            return same if len(same) > 1 else "shared"
        return alias or next((p for p in self.block(self.doc, index).patterns if not p.startswith("!")), "")

    def pick_new_key(self, index: Index, field: Field, alias: str | None, ticked: list[str], path: str) -> None:
        """Add a key we just made to the ticked ones, as one undo step, and say what's left to do.

        Doesn't offer to turn on Only offer these keys: no server knows this one yet, so that could lock them out.
        """
        block = self.block(self.doc, index)
        old = get_values(block, field.key)
        first = not old and not inherited(self.doc, block, field.key, alias, self.near(self.doc, block, alias))[0]
        self.message("")  # whatever is there after this came from the edit
        if isinstance(index, tuple) and old and ticked == old:  # they all have these, so it's only adding one
            done = self.set(index, field.key, [path], alias, len(old))
        else:
            done = self.set(index, field.key, ticked + [path], alias)
        said, pub = self.note, os.path.basename(path) + ".pub"
        if not done:
            self.message(NEW_KEY_IS.format(said=said, path=path).strip())
            return
        if isinstance(index, tuple):
            self.message(IF_YOU_UNDO_FILE_STAYS.format(said=said, path=path, pub=pub), good=self.note_good)
            return
        folder = os.path.expanduser("~/.ssh")
        tried = [n for n in _STANDARD_KEYS if first and os.path.exists(os.path.join(folder, n))
                 and os.path.join(folder, n) != os.path.expanduser(path)]
        # naming one key stops ssh from trying these, and that may be how they get in now
        until = UNTIL_THEN_SSH_ONLY_TRIES.format(tried=few(tried), them_it=THEM if tried[1:] else IT) \
            if tried else ""
        self.message(MADE_AND_PICKED_IT_NEXT.format(path=path, pub=pub, until=until, said=said).strip(), good=not said)

    def new_key(self, name: str = "", comment: str = "", installing: bool = False) -> str | None:
        """Ask what key to make and let ssh-keygen make it, which asks for the passphrase itself. Changes no settings.

        name is what it's for, an alias say, to suggest a file name from. comment is what to suggest for that,
        empty for user@machine. installing: it goes on a server next, so don't tell them to. Returns the path as the config spells it, ~/.ssh/id_web1. None if there's no new key,
        then the message says why unless they backed out.
        """
        if not shutil.which("ssh-keygen"):
            self.message(CANT_FIND_SSH_KEYGEN_WHICH)
            return None
        text = suggest_key_name(name)
        while True:
            said = self.prompt(FILE_NAME_FOR_NEW_KEY, text, NEW_KEY_3,
                               GOES_IN_SSH_UNLESS)
            if said is None:
                return None
            text = said
            try:
                path = new_key_path(text)
            except ValueError as e:
                self.message(str(e))
                continue
            if not self.key_folder(os.path.dirname(path)):
                continue
            taken = key_taken(path)
            if not taken:
                break
            self.message(EXISTS_ALREADY_PICK.format(taken=tilde(taken)))
        kind = self.pick_key_type()
        if not kind:
            return None
        if not comment:
            try:
                comment = f"{getpass.getuser()}@{os.uname().nodename.partition('.')[0]}"
            except (KeyError, OSError):
                pass
        said = self.prompt(COMMENT, clean(comment), NEW_KEY_3,
                           LABEL_AT_END_OF_PUBLIC)
        if said is None or not self.run_keygen(kind, path, said):
            return None
        self.made |= {path}
        shown = tilde(path)
        self.message(MADE_KEY.format(shown=shown) if installing else
                     MADE_NEXT_GET_PUB_ONTO.format(shown=shown, path=os.path.basename(path)), good=True)
        return shown

    def pick_key_type(self) -> KeyType | None:
        """Choose from what ssh-keygen can make here. The bottom of the screen explains each. None if they back out."""
        kinds = key_types()
        items = [Item(k.label + (SUGGESTED if k is KEY_TYPES[0] else ""), "", k.label, k.help) for k in kinds]
        at = 0
        with self.layer():
            while True:
                at, key = self.popup(TYPE_OF_KEY, items, ENTER_SELECT_ESC_CANCEL, at, helps=True)
                if key == ESC:
                    return None
                if key in ENTER or key == " ":
                    return kinds[at]

    def key_folder(self, folder: str) -> bool:
        """Whether a new key can go in there. Offers to fix the permissions, says what's wrong if that's no use.

        A missing ~/.ssh is fine, run_keygen() makes it. Other folders are theirs to make.
        """
        shown = tilde(folder)
        try:
            root_check(folder)
            st = os.stat(folder)
        except FileNotFoundError:
            if folder == os.path.expanduser("~/.ssh") and not os.path.islink(folder):
                return True
            self.message(THERES_NO_FOLDER_MAKE.format(shown=shown))
            return False
        except OSError as e:
            self.message(CANT_GET.format(shown=shown, strerror=e.strerror))
            return False
        if not stat.S_ISDIR(st.st_mode):
            self.message(IS_FILE_NOT_FOLDER.format(shown=shown))
            return False
        shut = not os.access(folder, os.W_OK | os.X_OK)
        if st.st_uid != os.getuid():
            if os.geteuid() == 0:
                self.message(BELONGS_TO_ANOTHER_USER.format(shown=shown))
                return False
            if shut:
                self.message(BELONGS_TO_SOMEONE_ELSE.format(shown=shown))
            return not shut
        if not shut and not st.st_mode & 0o022:
            return True
        if shut:
            answer = self.confirm(MAKE_WRITABLE.format(shown=shown), [ITS_YOUR_FOLDER],
                                  {"y": MAKE_IT_WRITABLE, "n": CANCEL})
        else:
            answer = self.confirm(CLOSE_TO_OTHERS.format(shown=shown), [OTHER_USERS_CAN_WRITE],
                                  {"y": ONLY_LET_YOU_WRITE, **({"l": LEAVE_IT} if os.geteuid() else {}), "c": CANCEL})
        if answer != "y":
            return answer == "l"
        try:
            os.chmod(folder, (stat.S_IMODE(st.st_mode) | 0o700) & ~0o022)
        except OSError as e:
            self.message(CANT_CHANGE_PERMISSIONS.format(shown=shown, strerror=e.strerror))
            return False
        if os.access(folder, os.W_OK | os.X_OK):
            return True
        self.message(STILL_CANT_WRITE_TO_DISK.format(shown=shown))
        return False

    def run_keygen(self, kind: KeyType, path: str, comment: str) -> bool:
        """Hand the terminal to ssh-keygen, like connect() does. False if there's no key, with the reason on screen."""
        folder = os.path.dirname(path)
        try:
            root_check(path)
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
        except OSError as e:
            self.message(CANT_MAKE.format(folder=tilde(folder), strerror=e.strerror))
            return False
        taken = key_taken(path)
        if taken:  # somebody else made it while we were asking
            self.message(EXISTS_BY_NOW.format(taken=tilde(taken)))
            return False
        why, status = "", None
        try:
            with self.outside():
                if kind.sign == "FIDO":
                    print(PLUG_IN_YOUR_SECURITY_KEY)
                print(SSH_KEYGEN_ASKS_FOR_PASSPHRASE, flush=True)
                status = subprocess.call(["ssh-keygen", *kind.args, "-C", comment, "-f", path])
                if status and status != -signal.SIGINT:
                    self.any_key(NO_KEY_WAS_MADE_PRESS)
        except OSError as e:
            why = CANT_RUN_SSH_KEYGEN.format(strerror=e.strerror)
        if status == 0 and os.path.isfile(path):
            return True
        if not why:
            why = CANCELLED_NO_KEY_WAS_MADE if status == -signal.SIGINT else \
                SSH_KEYGEN_DIDNT_MAKE_KEY + (
                    WITH_SECURITY_KEY_PLUGGED if kind.sign == "FIDO" else
                    OR_PICK_ANOTHER_TYPE)
        left = [tilde(p) for p in (path, path + ".pub") if os.path.lexists(p)]
        if left:  # a full disk, say. Not ours to delete
            why += IT_LEFT_BEHIND_SOMETHING.format(left=AND.join(left)) + (
                THEM_END if left[1:] else IT_END)
        self.message(why)
        return False

    def say_switched(self, name: str, dropped: list[str], kept: bool, more: bool) -> None:
        """Say which keys went when Enter picked just one.

        kept: name was in use before. more: other blocks add keys, so it isn't the only one.
        """
        if len(dropped) == 1 and not kept:
            self.message(NOW_USING_INSTEAD_OF_U.format(name=name, dropped=dropped[0]), good=True)
            return
        what, them = (dropped[0], IT) if len(dropped) == 1 else (DROPPED_OTHERS.format(dropped=len(dropped)), THEM)
        self.message(NOW_USING_REMOVED_U_BRINGS.format(only='' if more else ONLY, name=name, what=what, them=them),
                     good=True)

    def edit_list(self, index: Index, field: Field, alias: str | None) -> None:
        """Add, change and remove the values of an option that takes several. Each one is its own undo step."""
        at, floor = 0, len(self.undos)  # only what's done in here, or u would change rows nobody can see
        ceiling = self.redos, len(self.redos)
        with self.layer(field.name, field.help):
            while True:
                values = get_values(self.block(self.doc, index), field.key)
                forwards = field.key in FORWARD_KEYS
                items = self.forward_items(index, field, alias, values) if forwards else \
                    [Item(v) for v in values] + [Item(ADD_END)]
                at, key = self.popup(field.label, items, ENTER_EDIT_D_REMOVE_U, at, helps=forwards)
                if key == ESC:
                    return
                if key in UNDO or key == REDO:
                    if key == REDO:
                        self.redo(ceiling)
                    else:
                        self.undo(floor)
                    now = get_values(self.block(self.doc, index), field.key)
                    if now != values:  # go to the entry that came back or changed
                        at = next((i for i, (a, b) in enumerate(zip(now, values)) if a != b),
                                  min(len(now), len(values)))
                elif key in ("d", "x") and at == len(values):
                    self.message(NOTHING_TO_REMOVE_HERE)
                elif key in ("d", "x"):
                    if field.repeat == "lines":
                        done = self.remove(index, field.key, at, alias)
                    else:
                        done = self.set(index, field.key, values[:at] + values[at + 1:], alias)
                    self.removed(done, values[at])
                elif forwards and (key in ENTER or key == " ") and at == len(values):
                    at += self.add_forward(index, field, alias)  # stay on Add...
                elif forwards and (key in ENTER or key == " ") and read_forward(field.key, values[at]):
                    forward = read_forward(field.key, values[at])
                    assert forward
                    self.edit_forward(index, field, alias, forward, values[at], at)
                elif key in ENTER or key == " ":
                    text = values[at] if at < len(values) else ""
                    own_line = field.repeat == "lines" and at < len(values)
                    while True:
                        said = self.prompt(field.label, text, field.name, field.help)
                        if not said:
                            if said == "" and at < len(values):
                                self.message(LEFT_AS_IT_WAS_D)
                            break
                        text = tidy_forward(said) if field.key in ("localforward", "remoteforward") else said
                        new, whole = typed_values(field.key, text), False
                        if len(new) > 1 and at < len(values):
                            new, whole = [text], True  # that was one before, so it probably still is
                        if own_line and len(new) == 1:
                            done = self.set(index, field.key, new, alias, at)
                        elif at == len(values):
                            own = [] if field.key == "userknownhostsfile" and values == ["none"] else values  # only alone
                            done = self.set(index, field.key, add_values(field.key, own, new), alias)
                        else:
                            done = self.set(index, field.key, values[:at] + new + values[at + 1:], alias)
                        if done and len(new) > 1 and not self.note:
                            self.message(ADDED_IF_THAT_WAS_MEANT.format(new=len(new)), good=True)
                        if done and whole and not self.note:
                            self.message(KEPT_AS_ONE_WITH_SPACE)
                        if done:
                            at += (at == len(values)) * len(new)  # stay on Add...
                            break

    # port forwards

    def forward_scene(self, index: Index, alias: str | None) -> Scene:
        """Look up once what the sentences and warnings about a form's forwards need."""
        block, all_blocks = self.block(self.doc, index), self.doc.blocks()
        if isinstance(block, MarkedBlock):
            hosts = [block.others(a, b) for a, b in block.each]
            edited = {b.index for _, b in block.each}
        else:
            hosts, edited = [relevant(all_blocks, block, alias)], {block.index}

        def counts(key: str) -> set[str]:
            """What ssh takes for an option, over all the hosts. "" where nothing sets it."""
            found = {next((_decode(ln, "single").lower() for b in blocks for ln in b.options if ln.key == key), "")
                     for blocks in hosts}
            return found if key in ("user", "sessiontype") else {_yes_no(v) for v in found}

        near, uses = {b.index for blocks in hosts for b in blocks} | edited, []
        for doc in [self.main] + [s.doc for s in self.sources]:
            for b in doc.blocks() if doc is not self.doc else all_blocks:
                seen: Counter[str] = Counter()
                for line in b.options if b.kind != "match" else []:
                    if line.key in FORWARD_KEYS:
                        f = read_forward(line.key, line.value)
                        if f:
                            ours = doc is self.doc and b.index in near
                            uses.append(Use(f, line.value, line.key, seen[line.key], b, ours,
                                            ours and b.index in edited))
                        seen[line.key] += 1
        names = [p for p in block.patterns if p[:1] != "!"]  # Host web1 web2 is two hosts, and web1 web* is more
        wide = block.kind == "preamble" or (block.kind == "host" and not (len(names) == 1 and is_concrete(names[0])))
        name = alias if alias and not isinstance(index, tuple) else SERVER_2
        return Scene(name if cells(clean(name)) <= 30 else fit(name, 27) + "...", uses,
                     isinstance(block, MarkedBlock), wide or len(edited) > 1, self.gateway_anywhere(),
                     counts("exitonforwardfailure") == {"yes"}, counts("user") == {"root"},
                     "none" in counts("sessiontype"), counts("streamlocalbindunlink") == {"yes"})

    def gateway_anywhere(self) -> bool:
        """Whether GatewayPorts is on anywhere ssh looks, or may be.

        No matter for which host: aliases, Match and CanonicalizeHostname make that too easy to get wrong.
        """
        places = [(self.main, os.path.join(ssh_home(), ".ssh"))]
        system = None if self.config_arg else system_config()
        if system:
            text = f"Include {quote_arg(system)}\n".encode("utf-8", "surrogateescape")
            places.append((Document.from_bytes(text), os.path.dirname(system)))
        for doc, folder in places:
            sources, errors, notes = load_includes(doc, folder, self.read_file)
            if errors or notes or any(ln.key == "gatewayports" and _yes_no(_decode(ln, "single").lower()) != "no"
                                      for d in [doc] + [s.doc for s in sources] for ln in d.lines):
                return True
        return False

    def forward_help(self, says: str, trouble: list[str], more: str = "") -> list[Text]:
        """For the bottom of the screen: what it does, then what may go wrong, then the rest."""
        wide = max(20, self.scr.getmaxyx()[1] - 3)
        parts = [(says, curses.A_BOLD)] + [(t, self.warn) for t in trouble] + [(more, 0)]
        return [[(line, attr)] for text, attr in parts if text for line in wrap(text, wide)]

    def forward_items(self, index: Index, field: Field, alias: str | None, values: list[str]) -> list[Item]:
        """The rows of a forward list: the value as it is, and what it means."""
        scene = self.forward_scene(index, alias)
        wide = min(max((cells(clean(v)) for v in values), default=0), max(16, self.scr.getmaxyx()[1] // 3))
        items = []
        for n, value in enumerate(values):
            f = read_forward(field.key, value)
            says = forward_says(f, scene) if f else ONLY_AS_TEXT
            help = self.forward_help(says, forward_trouble(f, scene, (field.key, n))) if f else \
                SSHCFG_CANT_TAKE.format(help=field.help)
            short = re.sub(r"^localhost:", "port ", says)  # or the end, which matters more, gets cut at 80 columns
            items.append(Item(f"{pad(value, wide)}  {short}", "", f"{field.name} {value}", help))
        return items + [Item(ADD_END, "", field.name, field.help)]

    def add_forward(self, index: Index, field: Field, alias: str | None) -> bool:
        """Start from a common one, an empty form, or a value typed right here. True if it added one to this list."""
        scene = self.forward_scene(index, alias)
        kind = next(k for k, (key, _) in FORWARD_KINDS.items() if key == field.key)
        blank = Forward(kind)
        starts = [(FILL_IN_FORM, blank)]
        if kind == "socks":
            port = free_port(blank, scene)
            starts.append((SOCKS_PROXY_ON_PORT.format(port=port), blank._replace(port=port)))
        for label, port in COMMON_FORWARDS if kind != "socks" else []:
            f = blank._replace(host="localhost", to=port)
            starts.append((LABEL_PORT_PORT.format(label=pad(label, 22), port=port), f._replace(port=free_port(f, scene))))
        find, at = "", 0
        with self.layer():
            while True:
                words = find.lower().split()
                picks: list[tuple[Item, Forward | None]] = []  # None is what they typed
                for label, f in starts:
                    if all(w in label.lower() for w in words):
                        picks.append((Item(label, "", field.name, self.forward_help(
                            forward_says(spell_out(f), scene), [], ENTER_OPENS_IT_IN_FORM)
                            if f.port else SAY_WHAT_YOU_WANT), f))
                value = tidy_forward(find.strip())
                if value:
                    known = read_forward(field.key, value)
                    help = self.forward_help(forward_says(known, scene), forward_trouble(known, scene)) if known else \
                        field.help
                    # a real forward is what they mean, anything else is more likely a search
                    picks.insert(0 if known else len(picks), (Item(USE_VALUE.format(value=value), "", field.name, help), None))
                title = f"{field.label}: {find}" if find else ADD_TO.format(label=field.label)
                at, key = self.popup(title, [item for item, _ in picks],
                                     TYPE_TO_FIND_OR_ENTER, at, True,
                                     (max(44, cells(clean(value)) + 10), len(starts)), helps=True)
                if key == ESC:
                    return False
                if key in ENTER:
                    start = picks[at][1]
                    if start:
                        return self.edit_forward(index, field, alias, start)
                    if self.put_forward(index, field, alias, field.key, value):
                        return True
                elif self.typed(find, key) != find:
                    find, at = self.typed(find, key), 0

    def put_forward(self, index: Index, field: Field, alias: str | None, key: str, value: str,
                    nth: int | None = None, require: list[str] | None = None) -> bool:
        """Write a forward, as one undo step. False if it didn't happen.

        field is the list it was opened from and nth its place there, None for a new one. key is the option it goes
        in now. require is what to set Require forwards to, None leaves that alone.
        """
        block = self.block(self.doc, index)
        old, there = get_values(block, field.key), get_values(block, key)
        moves = nth is not None and key != field.key
        label = FIELD[key].label
        if isinstance(index, tuple):
            if nth is None:
                return self.set(index, key, there + [value], alias)
            if not moves:
                return self.set(index, key, [value], alias, nth)
            assert isinstance(block, MarkedBlock)
            if any(get_values(b, key) != there for _, b in block.each):
                self.message(MARKED_HOSTS_DONT_ALL_HAVE.format(label=label, label2=label))
                return False
            # the new one first, so it can still copy the old one's indent
            done = self.set_all(index, {key: there + [value], field.key: old[:nth] + old[nth + 1:]}, alias)
            if done and self.note_good:
                self.message(MOVED_IT_TO_ON_U.format(label=label, hosts=count_hosts(len(index))), good=True)
            return done

        def fresh() -> Block:
            """Every edit makes the last one stale."""
            return defaults_block(self.doc) if index is None else self.doc.blocks()[index]

        def change() -> None:
            """The new line goes in before the old one goes, so there's always one to copy the indent from."""
            error = check_value(key, value)
            if error:
                raise ValueError(f"{label} {error}")
            line = [ln for ln in fresh().options if ln.key == field.key][nth] if moves and nth is not None else None
            replace_value(self.doc, fresh(), key, len(there) if nth is None or moves else nth, value)
            if line:
                drop_line(self.doc, line)
            if require is not None:
                set_values(self.doc, fresh(), "exitonforwardfailure", require)
        done = self.apply(change, alias, self.on(label, index, alias))
        if done and not self.note and (moves or nth is None):
            f = read_forward(key, value)
            trouble = forward_trouble(f, self.forward_scene(index, alias), (key, len(there))) if f else []
            if key != field.key:
                trouble.insert(0, ITS_UNDER_NOW.format(label=label))
            self.message(" ".join(trouble), good=len(trouble) == 1 and key != field.key)
        return done

    def edit_forward(self, index: Index, field: Field, alias: str | None, start: Forward,
                     raw: str = "", nth: int | None = None) -> bool:
        """The form for one forward. raw and nth are the value it's from and its place, new ones have neither.

        Nothing is written before they accept it. True if that added one to the list it was opened from.
        """
        f, new, scene = start, nth is None, self.forward_scene(index, alias)
        spelled, spelling = start, raw  # sides that stay the same keep this spelling
        only = FIELD["exitonforwardfailure"]
        required = scene.required
        at = -1 if new else 1  # below 0 it goes to what's missing
        with self.layer(), self.unfinished():
            while True:
                key_to, direction = FORWARD_KINDS[f.kind]
                needs = {"port": f.port or f.path}
                if not f.proxy:
                    needs.update(host=f.host or f.to_path, to=f.to or f.to_path)
                missing = [part for part, value in needs.items() if not value]
                # what we'd write. A line they didn't change stays as it is
                final = f if not new and f == start else spell_out(f)
                text = "" if missing else raw if not new and f == start else \
                    forward_text(final, spelled, spelling)
                same = f == start if new else text == raw and key_to == field.key

                near, far = (HERE, THERE_WORD) if f.here else (THERE_WORD, HERE)
                rows = [("kind", DIRECTION, direction.format(scene.name),
                         WHICH_SIDE_GETS_PORT),
                        ("port", f"{SOCKET_WORD if f.path else PORT} {near}",
                         f.path or (N_0_SERVER_PICKS_FREE if f.any_port else f.port),
                         PORT_THAT_PROGRAMS_CONNECT.format(which=ON_THIS_MACHINE if f.here else ON_SERVER)
                         + (PICK_ONE_ABOVE_1023 if f.here else N_0_LETS_SERVER_PICK)
                         + ("" if f.proxy else OR_FULL_PATH_OF_SOCKET))]
                if not f.proxy:
                    side = SERVER_2 if f.here else THIS_MACHINE
                    rows.append(("host", f"{SOCKET_WORD if f.to_path else ADDRESS} {far}", f.to_path or f.host,
                                 WHERE_IT_LEADS_BY_NAME.format(side=side, side2=side)))
                    if not f.to_path:
                        rows.append(("to", PORT_FAR.format(far=far), f.to,
                                     PORT_OF_WHAT_YOU_WANT))
                if not f.path:
                    rows.append(("who", WHO_MAY_USE, forward_users(final, scene),
                                 LEAVE_IT_AT_ONE_MACHINE))
                if not scene.marked:
                    rows.append(("require", only.label, YES if required else NO,
                                 FOR_ALL_FORWARDS.format(help=only.help)))
                rows += [("text", AS_TEXT, text,
                          WHAT_GOES_BEHIND_IN_CONFIG.format(name=FIELD[key_to].name)),
                         ("done", ADD_THIS_FORWARD if new else USE_THIS_FORWARD, "",
                          ENTER_PUTS)]
                names = [row[0] for row in rows]
                if at < 0:
                    at = names.index((missing + ["done"])[0])
                labels = [row[1].lower() for row in rows if row[0] in missing]
                says = STILL_NEEDS.format(labels=', '.join(labels)) if missing else forward_says(final, scene)
                skip = None if nth is None else (field.key, nth)
                trouble = [] if missing else forward_trouble(final, scene, skip, required)
                items = [Item([(pad(label, LABEL - 1) + " ", 0),
                               (NEEDED, self.warn) if part in missing else (value, curses.A_BOLD)],
                              "", label, self.forward_help(says, trouble, help)) for part, label, value, help in rows]
                high, wide = self.scr.getmaxyx()
                title = f"{tilde(self.store.target)} > {scene.name} > {NEW_FORWARD if new else FORWARD}"
                sub = trouble[0] if trouble and high < 16 else ""  # no room for it below
                help_rows = max(len(i.help) for i in items)

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the form. What the forward does is at the bottom."""
                    assert item  # there are always rows
                    y, height = self.frame(title, ENTER_CHANGE_ESC_BACK, sub, item.caption, item.help, help_rows)
                    return y, 1, height, wide - 2

                self.halfway = "" if same and required == scene.required else THIS_FORWARD
                at, key = self.menu(items, paint, at, helps=True)
                if key == ESC:
                    if same and required == scene.required:
                        return False
                    actions = {} if missing else {"y": USE_IT_2}
                    actions.update(n=FORGET_IT, c=KEEP_EDITING)
                    answer = self.confirm(USE_THIS_FORWARD_2, [says], actions)
                    if answer != "y":
                        if answer == "n":
                            return False
                        continue
                    at = len(rows) - 1
                elif key not in ENTER and key != " ":
                    continue
                part, label, _, help = rows[at]
                if part == "done":
                    if missing:
                        self.message(f"{says}.")
                        at = -1
                        continue
                    if not new and same and required == scene.required:
                        return False
                    require = None
                    if required != scene.required:
                        # what it would get anyway needs no line
                        above = self.setting_from(index, only.key, alias) == ["yes"]
                        require = [] if required == above else ["yes" if required else "no"]
                    if self.put_forward(index, field, alias, key_to, text, nth, require):
                        return new and key_to == field.key
                elif part == "require":
                    block = self.block(self.doc, index)
                    line = find_shadow(self.doc, block, only.key, alias, self.near(self.doc, block, alias))
                    if line:
                        self.message(self.shadow_text(line, only.key))
                    else:
                        required = not required
                elif part == "text":
                    said = tidy_forward(self.prompt(label, text, FIELD[key_to].name, help) or "")
                    parts = read_forward(key_to, said) if said else None
                    if parts:
                        f, spelled, spelling = parts, parts, said
                        at = -1
                    elif said and self.put_forward(index, field, alias, key_to, said, nth):
                        return new and key_to == field.key  # no form for that one, ssh had its say
                else:
                    now = self.ask_forward(part, label, help, final if part == "who" else f, scene)
                    if now == final:
                        continue
                    if now.to and not (now.port or now.path):
                        now = now._replace(port=free_port(now, scene))
                    if missing and now != f:
                        at = -1
                    f = now

    def ask_forward(self, part: str, label: str, help: str, f: Forward, scene: Scene) -> Forward:
        """Ask for one row of the form, until it's a good answer. Returns f as it is if they back out.

        part is which one: kind, port, host, to or who. label and help are that row's.
        """
        if part == "kind":
            kinds = list(FORWARD_KINDS)
            picked = self.choose(label, [FORWARD_KINDS[k][1].format(scene.name) for k in kinds], kinds.index(f.kind),
                                 label, help)
            f = f if picked is None else f._replace(kind=kinds[picked])
            if f.proxy:
                f = f._replace(path="", host="", to="", to_path="")
            return f._replace(port="") if f.here and f.any_port else f
        text = {"port": f.path or f.port, "host": f.to_path or f.host or "localhost", "to": f.to, "who": ""}[part]
        if part == "who":
            single = f.bind if f.bind not in (None, *EVERYONE) and not _is_loopback(f.bind) else ""
            opened = is_open(f, scene.gateway)
            picked = self.choose(label, ([ONLY_THIS_MACHINE, ANYONE_ON_YOUR_NETWORK] if f.here else
                                         [ONLY_SERVER_ITSELF, ANYONE_ON_SERVERS_NETWORK])
                                 + [WHOEVER_CAN_REACH_SINGLE.format(single=single or ONE_OF_ITS_ADDRESSES)],
                                 2 if single else None if opened is None else int(opened), label, help)
            if picked is None:
                return f
            if picked == 0:
                return f if _is_loopback(f.bind) else f._replace(bind="localhost" if f.here else None)
            if picked == 1:
                return f if f.bind in EVERYONE else f._replace(bind="*")
            text = single or ""
        near = f.here == (part in ("port", "who"))  # is it something on this machine
        while True:
            said = self.prompt(label, text, label, help)
            if not said:
                return f
            text = said
            if part in ("port", "host") and said[0] in "/~%$" and not (part == "port" and f.proxy):
                path = os.path.expanduser(said) if near else said
                if path[0] == "~":
                    self.message(SSH_DOESNT_KNOW_HERE_USE)
                elif "/" not in path or re.search(r'[:\\"]', path):
                    self.message(THAT_PATH_WONT_WORK)
                elif part == "port":
                    return f._replace(path=path, port="", bind=None)
                else:
                    return f._replace(to_path=path, host="", to="")
                continue
            port = said
            address: str | None = None
            if part == "port":
                pair = _LISTENS.fullmatch(said)
                if pair:
                    port, address = pair[3], pair[1] if pair[1] is not None else pair[2]
            elif part != "to":
                port, address = "", said[1:-1] if said[0] == "[" and said[-1] == "]" else said
                pair = None if re.fullmatch(_IPV6, address) else _LEADS.fullmatch(said)
                if pair and part == "host":
                    port, address = pair[3], pair[1] or pair[2]
                if re.search(r"[\s/\[\]\\\"']", address) or (":" in address and not re.fullmatch(_IPV6, address)):
                    self.message(THATS_NOT_ADDRESS_ONLY_NAME)
                    continue
            number = port_number(port)
            if port and number is None:
                self.message(ISNT_PORT_USE_NUMBER.format(port=port))
            elif number == 0 and (part != "port" or f.here):
                self.message(N_0_ONLY_WORKS)
            elif part == "port":
                return f._replace(port=port, path="", bind=f.bind if address is None else address)
            elif part == "to":
                return f._replace(to=port)
            elif part == "host":
                return f._replace(host=address or "", to=port or f.to, to_path="")
            else:
                return f._replace(bind=address)

    # options without a row of their own

    def _same(self, index: Index, line: Line) -> tuple[str, int]:
        """The keyword as they spelled it, and which of the block's lines for that option this is."""
        lines = [ln for ln in self.block(self.doc, index).options if ln.key == line.key]
        return line.keyword.replace('"', ""), lines.index(line)

    def edit_line(self, index: Index, line: Line, alias: str | None) -> None:
        """Rewrite the value of just this line, for options without a row of their own and repeats."""
        name, n = self._same(index, line)
        text = line.value
        while True:
            said = self.ask_value(name, text)
            if said == "":
                self.message(LEFT_AS_IT_WAS_X)
            if not said or self.set(index, name, [said], alias, n):
                return
            text = said

    def ask_value(self, name: str, text: str) -> str | None:
        """Ask for the value of an option without its own row, or a list of algorithms. text is what it has now.

        Returns what to write on the line, quotes included. The same text if they didn't change anything, however
        odd it is, and None if they back out.
        """
        key = RENAMED.get(name.lower(), name.lower())
        if key in ALGORITHMS:
            return self.ask_algorithms(name, key, text)
        if key in WIDGETS:
            return self.ask_widget(name, key, text)
        return self.prompt(name, text, name, describe(name))

    def ask_widget(self, name: str, key: str, text: str) -> str | None:
        """ask_value() for the options in WIDGETS. Falls back to plain text if the value doesn't fit the widget."""
        widget = WIDGETS[key]
        args = split_args(text)
        if key in ("bindinterface", "tag") or widget.look:
            widget = widget._replace(picks=self.found_here(key, widget) + widget.picks)
        if widget.shape == "two" and len(args) < 3:
            return self.ask_two(name, text, args, widget)
        if widget.shape == " " or widget.shape == "," and len(args) < 2:
            items = args if widget.shape == " " else [i for i in (args or [""])[0].split(",") if i]
            said = self.ask_items(name, key, items, widget)
            if said is None or said == items:
                return None if said is None else text  # empty for a new one they left empty
            return " ".join(map(quote_arg, said)) if widget.shape == " " else ",".join(said)
        if widget.shape != "rest" and len(args) > 1:
            self.message(THERES_MORE_ON_THIS_LINE)
            return self.prompt(name, text, name, describe(name))
        shown = text if widget.shape == "rest" else (args or [""])[0]
        answer = self.ask_one(name, key, shown, widget)
        if not answer:
            return answer
        return text if answer == shown else self.spelled(answer, widget)

    @staticmethod
    def spelled(value: str, widget: Widget) -> str:
        """A single value the way it goes on the line. Quotes they typed themselves around all of it are fine too."""
        if widget.shape == "rest":
            return value
        if value[0] == value[-1] and value[0] in "\"'" and len(value) > 1 and len(split_args(value)) == 1:
            return value
        return quote_arg(value)

    def found_here(self, key: str, widget: Widget) -> tuple[tuple[str, str], ...]:
        """Values worth offering because this machine or the config has them, each with what it is.

        Empty if there's nothing.
        """
        if key == "bindinterface":
            try:
                return tuple((n, LOOPBACK_ONLY_THIS_MACHINE) if n in ("lo", "lo0") else (n, "")
                             for _, n in socket.if_nameindex())
            except OSError:
                return ()
        if key == "tag":
            docs = [self.main] + [s.doc for s in self.sources]
            tags = [a for d in docs for ln in d.lines if ln.key == "tag" for a in split_args(ln.value)[:1]]
            for words in [split_args(ln.value) for d in docs for ln in d.lines if ln.key == "match"]:
                tags += [t for a, b in zip(words, words[1:]) if a.lower() == "tagged" for t in b.split(",")]
            return tuple((t, USED_IN_YOUR_CONFIG) for t in dict.fromkeys(tags) if t and is_concrete(t))
        paths = [p for pattern in widget.look for p in sorted(glob.glob(os.path.expanduser(pattern)))]
        return tuple((p if widget.path == "full" else tilde(p), "") for p in dict.fromkeys(paths))

    def pick_value(self, name: str, key: str, title: str, current: str, picks: Sequence[tuple[str, str]],
                   other: str = SOMETHING_ELSE_END) -> str | None:
        """Choose from picks, or a value they already have. Returns "" for other, None if they back out."""
        rows = list(picks)
        at = next((i for i, (v, _) in enumerate(rows) if v[-1:] not in "=:^" and same_choice(key, v, current)), None)
        if current and at is None:
            at = next((i for i, (v, _) in enumerate(rows) if v[-1:] in "=:^" and v != current
                       and current.lower().startswith(v.lower())), None)
            if at is None:
                rows.insert(0, (current, WHAT_IT_SAYS_NOW))
                at = 0
        # ssh gets asked about what depends on its version, everything else it has always known
        ask = [v for v, _ in rows if v not in ("yes", "no") and v[-1:] not in "=:^"] if len(rows) > 2 else []
        try:
            ask = [v for v in ask if v != "same"]  # ask_two() has that one, and means the first value
            bad = {v for v, said in zip(ask, ssh_complaints([f"{name} {quote_arg(v)}" for v in ask], self.store._temp))
                   if said and said != UNKNOWN}
        except (OSError, NotChecked):
            bad = set()
        labels = [v[:-1] if v[-1:] in "=:" and len(v) > 1 else v for v, _ in rows]
        wide = min(30, max(map(cells, labels), default=0))
        shown = [f"{pad(ln, wide) if cells(ln) <= wide else ln}  {NOT_IN_THIS_SSH if v in bad else why}".rstrip()
                 for ln, (v, why) in zip(labels, rows)]
        picked = self.choose(title, shown + [other] * bool(other), at, name, describe(name))
        if picked is None:
            return None
        if picked == len(rows):
            return ""
        return current if picked == at and current else rows[picked][0]

    def ask_one(self, name: str, key: str, text: str, widget: Widget, several: bool = False) -> str | None:
        """A single value, unquoted: from the picks if there are any, or typed. "" if they cleared it.

        several is as for type_value().
        """
        start = text
        while widget.picks:
            picked = self.pick_value(name, key, name, text, widget.picks)
            if picked is None:
                return None
            opens = next((v for v, _ in widget.picks if v[-1:] in "=:^" and picked.lower().startswith(v.lower())), "")
            if picked and not opens:
                return picked
            start = picked or text
            said = self.type_value(name, name, start, widget, bool(opens), several)
            if said is not None:
                return said
        return self.type_value(name, name, start, widget, several=several)

    def type_value(self, name: str, title: str, text: str, widget: Widget, begun: bool = False,
                   several: bool = False) -> str | None:
        """Type a value, with what it means below it. Asks again while it's wrong, and ssh decides what is.

        begun: text is just the start of a value they picked. several: it may be more than one, see entries_in().
        """
        def parts(text: str) -> list[str]:
            return entries_in(widget, text) if several else [text]

        def reads(text: str) -> str:
            """means(), of the last one if there are more, that's what they're typing."""
            *before, last = parts(text) or [""]
            for part in before:
                means(widget, part)
            return means(widget, last)
        first = text
        while True:
            said = self.prompt(title, text, name, describe(name), lambda t: self.live(widget, t, reads))
            if not said or said == first and not begun:
                return said  # as it was, so none of our business
            text = said
            if widget.path == "full" and text.startswith("~"):
                text = os.path.expanduser(text)
            try:
                reads(text)
                return text
            except Missing as e:
                self.message(HEADS_UP.format(e=str(e)[0].lower(), e2=str(e)[1:]))
                return text
            except ValueError as e:
                trouble = str(e)
            try:
                spelled = ("," if widget.shape == "," else " ").join(self.spelled(part, widget) for part in parts(text))
                verdict = ssh_complaints([f"{name} {spelled}"], self.store._temp)[0]
            except (OSError, NotChecked):
                verdict = SSH_COULDNT_CHECK_VALUE
            if verdict and verdict not in (UNKNOWN, SSH_COULDNT_CHECK_VALUE):
                self.message(f"{trouble}.")
                continue
            lines: list[Text] = [f"{trouble}.", THIS_SSH_DOESNT_HAVE_OPTION if verdict == UNKNOWN else
                                 verdict or SSH_WOULD_TAKE_IT_THOUGH]
            if self.confirm(USE_IT_ANYWAY, lines, {"y": USE_IT_2, "n": KEEP_EDITING}) == "y":
                return text

    def live(self, widget: Widget, text: str, reads: Callable[[str], str] | None = None) -> list[tuple[str, int]]:
        """What the text in a prompt means so far. reads says that, means() if it's None."""
        try:
            return [(reads(text) if reads else means(widget, text), self.dim)]
        except ValueError as e:
            return [(str(e), self.warn if text else self.dim)]

    def ask_two(self, name: str, text: str, args: list[str], widget: Widget) -> str | None:
        """IPQoS: one value for shells, and maybe another for the rest. None if they back out.

        text is the setting's value now, args the same taken apart.
        """
        key, now = name.lower(), (args * 2)[:2] or ["", ""]
        while True:
            first = self.pick_value(name, key, FOR_SHELLS.format(name=name), now[0], widget.picks, TYPE_BOTH)
            if first is None:
                return None
            if not first:
                said = self.prompt(name, text, name, describe(name))
                if said is not None:
                    return said
                continue
            again = ("same", FOR_EVERYTHING.format(first=first))
            second = self.pick_value(name, key, FOR_EVERYTHING_ELSE.format(name=name), now[1] if now[1] != now[0] else "same",
                                     (again, *widget.picks), "") if args else \
                self.pick_value(name, key, FOR_EVERYTHING_ELSE.format(name=name), "", (again, *widget.picks), "")
            if second is not None:
                second = first if second == "same" else second
                if [first, second] == now:
                    return text
                return first if first == second else f"{first} {second}"

    def ask_items(self, name: str, key: str, items: list[str], widget: Widget) -> list[str] | None:
        """Edit a list that sits on one line. None if they back out of the first entry."""
        items, at, had = list(items), 0, bool(items)
        alone = [v for v, _ in widget.picks if v in ("none", "any")] or ["none"] * (widget.read in (_domain, _cname))
        ask_first = not items
        with self.layer(name, describe(name)):
            while True:
                key_pressed: Press = "\r"
                if not ask_first:
                    wide = min(40, max((cells(clean(i)) for i in items), default=0))
                    notes = [self.live(widget, i) for i in items]
                    rows = [Item([(pad(i, wide) + "  ", 0)] + note) for i, note in zip(items, notes)]
                    size = wide + 6 + max((cells(n[0][0]) for n in notes), default=0), len(rows) + 1
                    at, key_pressed = self.popup(name, rows + [Item(ADD_END)], ENTER_EDIT_D_REMOVE_ESC, at,
                                                 size=size)
                if key_pressed == ESC:
                    return items
                if key_pressed in ("d", "x"):
                    if at >= len(items):
                        self.message(NOTHING_TO_REMOVE_HERE)
                    elif had and len(items) == 1:  # the line can't stay without a value
                        self.message(IS_ONLY_ENTRY_TO_UNSET.format(items=items[at], name=name))
                    else:
                        self.message(REMOVED_POP.format(pop=items.pop(at)), good=True)
                elif key_pressed in ENTER or key_pressed == " ":
                    new = at >= len(items)
                    rest = widget._replace(picks=tuple(p for p in widget.picks if p[0] not in items))
                    said = self.ask_one(name, key, "", rest, True) if new else \
                        self.type_value(name, name, items[at], widget, several=True)
                    if ask_first and not said:
                        return None if said is None else []
                    if not said:
                        if said == "" and not new:
                            self.message(IS_ONLY_ENTRY_TO_UNSET.format(items=items[at], name=name) if had and len(items) == 1 else
                                         LEFT_AS_IT_WAS_D)
                        continue
                    ask_first = False
                    entries = entries_in(widget, said)
                    if said in alone:
                        items, at = [said], 0  # ssh takes these only on their own
                    else:
                        items[at:at + 1] = entries
                        items = [i for i in items if i not in alone]
                        at = min(at + len(entries), len(items)) if new else at

    # algorithm lists

    def algorithms(self, key: str) -> tuple[list[str], list[str]]:
        """ssh_algorithms(), but it only gets asked once."""
        if key not in self.known_algorithms:
            self.known_algorithms = {**self.known_algorithms, key: ssh_algorithms(key)}
        return self.known_algorithms[key]

    def ask_algorithms(self, name: str, key: str, text: str) -> str | None:
        """ask_value() for the options in ALGORITHMS: first what to do with ssh's list, then a checklist."""
        title = FIELD[key].label if key in FIELD else name
        known, own = self.algorithms(key)
        args = split_args(text)
        if not known or len(args) > 1:
            return self.prompt(title, text, name, describe(name))
        value = args[0] if args else ""
        sign, names = split_algorithms(value)
        ways = {"+": ADD_TO_SSHS_LIST_BEHIND, "-": TAKE_OUT_OF_SSHS_LIST,
                "^": PUT_FIRST_SSHS_LIST_COMES, "": USE_ONLY_THESE_NOT_SSHS}
        if sign != "^" and not puts_first():
            del ways["^"]
        signs = list(ways)
        at = signs.index(sign) + 1 if value else 0
        while True:
            options = [ADD_WHAT_OLD_SERVER, *ways.values(), TYPE_IT]
            picked = self.choose(title, options, at or None, name, describe(name))
            if picked is None:
                return None
            at = picked if value else 0
            said: str | None
            if picked == 0:
                said = self.for_old_server(name, key, value)
            elif picked == len(signs) + 1:
                said = self.prompt(title, value, name, describe(name))
            else:
                mode = signs[picked - 1]
                ticked = self.tick_algorithms(title, key, mode, names if value and mode == sign else [])
                said = None if ticked is None else mode + ",".join(ticked)
            if said is not None:
                return text if said == value else said
            at = signs.index(sign) + 1 if value else 0

    def tick_algorithms(self, title: str, key: str, sign: str, names: list[str]) -> list[str] | None:
        """The checklist. names are ticked and keep their order and spelling, even ones this ssh doesn't know.

        sign is what the list does to ssh's own: + adds, - takes out, ^ goes first, and without one it replaces it.
        """
        known, own = self.algorithms(key)
        offered = own if sign == "-" else [n for n in known if n not in own] if sign == "+" else \
            own + [n for n in known if n not in own]
        if sign != "-":  # what's safer comes first, otherwise in ssh's order
            offered = sorted(offered, key=lambda n: STRENGTH.index(about_algorithm(n)[0]))
        rows = list(dict.fromkeys(names + offered))
        ticked, at = list(names), 0
        if not rows:
            self.message(THIS_SSH_DOESNT_SAY_WHATS
                         if sign == "-" else SSHS_LIST_ALREADY_HAS_EVERY)
            return None
        ordered = sign in ("^", "")
        head = {"+": TITLE_ADD.format(title=title), "-": TAKE_OUT.format(title=title), "^": TITLE_FIRST.format(title=title), "": TITLE_ONLY.format(title=title)}[sign]
        with self.layer():
            while True:
                items = []
                for n in rows:
                    mark, why = about_algorithm(n)
                    wild = any(c in n for c in "*?!")
                    tail: Text = [(f"  {mark}", self.bad if mark == STRENGTH[-1] else self.warn)] if mark else ""
                    if wild:
                        hits = [k for k in (own if sign == "-" else known) if host_matches([n], k)]
                        tail = [(STANDS_FOR.format(hits=len(hits)), self.dim)]
                        why = STANDS_FOR_HITS.format(hits=', '.join(hits) or NOTHING)
                    elif n not in known:
                        tail, why = [(NOT_IN_THIS_SSH_PART, self.warn)], THIS_SSH_DOESNT_KNOW
                    elif n in own:
                        why += IN_SSHS_OWN_LIST
                    else:
                        why += NOT_IN_SSHS_OWN_LIST if own else ""
                    box = f"[{ticked.index(n) + 1 if ordered else '*'}]" if n in ticked else "[ ]"
                    order = NUMBERS_ARE_ORDER_NEW_TICK if ordered else ""
                    items.append(Item([(f"{box:<4} ", 0), (n, 0)], "", n, why.strip() + order, tail))
                size = max(cells(clean(n)) for n in rows) + 27, len(rows)
                at, pressed = self.popup(head, items, SPACE_TICK_ENTER_USE_ESC, at, size=size, helps=True)
                if pressed == ESC:
                    return None
                if pressed == " ":
                    ticked = [n for n in ticked if n != rows[at]] if rows[at] in ticked else ticked + [rows[at]]
                elif pressed in ENTER:
                    chosen = ticked if ticked or names else [rows[at]]  # just Enter means the one they're on
                    if not chosen:
                        self.message(NOTHING_IS_TICKED_TICK)
                    elif not algorithms_used(sign + ",".join(chosen), own, known) and own:
                        self.message(THAT_LEAVES_SSH_WITH_NOTHING)
                    else:
                        return chosen

    def for_old_server(self, name: str, key: str, value: str) -> str | None:
        """The easy way: add the one algorithm a server needs and leave the rest alone. Returns the new value."""
        about, (known, own) = ALGORITHMS[key], self.algorithms(key)
        used = algorithms_used(value, own, known)
        old = [(n, why) for n, why in about.old if n in known and n not in used]
        wide = max((cells(n) for n, _ in old), default=0)
        while True:
            picked = self.choose(WHAT_DOES_SERVER_NEED, [PASTE_SSHS_ERROR_MESSAGE]
                                 + [f"{pad(n, wide)}  {why}" for n, why in old], None, name,
                                 ERROR_MESSAGE_SAYS_EXACTLY + WITHOUT_IT_TRY_THESE * bool(old))
            if picked is None:
                return None
            pick = old[picked - 1][0] if picked else self.from_refusal(name, key, used)
            if not pick:
                continue
            sign, names = split_algorithms(value)
            if sign in ("-", "^") and value:
                does = TAKES_SOME_OUT if sign == "-" else PUTS_SOME_FIRST
                if self.confirm(REPLACE_WHATS_THERE, [
                        NAME_DOES_NOW_VALUE.format(name=name, does=does, value=value), SSH_CANT_DO.format(pick=pick)],
                        {"y": REPLACE_IT, "n": BACK}) == "n":
                    continue
                return f"+{pick}"
            return f"{value},{pick}" if names else f"+{pick}"

    def from_refusal(self, name: str, key: str, used: list[str]) -> str | None:
        """Ask for ssh's error and find the best algorithm both sides know. None if there's none to add."""
        about, (known, _) = ALGORITHMS[key], self.algorithms(key)
        text = ""
        while True:
            said = self.prompt(SSHS_ERROR_MESSAGE, text, name,
                               PASTE_LINE_THAT_ENDS)
            if not said:
                return None
            text = said
            what, offer = read_refusal(text)
            meant = next((k for k, a in ALGORITHMS.items() if a.what and a.what.lower() == what.lower()), key)
            if meant != key and not (key == "pubkeyacceptedalgorithms" and meant == "hostkeyalgorithms"):
                other = FIELD[meant].label if meant in FIELD else MORE[meant].name
                self.message(THAT_ERROR_IS_ABOUT.format(other=other))
                return None
            if not offer:
                self.message(THERES_NO_LIST)
                continue
            both = [n for n in offer if n in used]
            if both:
                self.message(SSH_AND_SERVER_BOTH_HAVE.format(both=both[0]))
                return None
            can = [n for n in offer if n in known]
            if not can:
                self.message(THIS_SSH_CANT_DO_ANY.format(offer=few(offer)))
                return None
            order = [n for n, _ in about.old]
            best = min(can, key=lambda n: (STRENGTH.index(about_algorithm(n)[0]),
                                           order.index(n) if n in order else len(order)))
            also = THAT_ERROR_IS_ABOUT_SO.format(label=FIELD[meant].label, best=best) if meant != key else ""
            self.message(ADDING_BEST_ONE_THAT_BOTH.format(best=best, also=also), good=True)
            return best

    def refused_options(self) -> Names:
        """Which ones this ssh doesn't have, in lowercase. Only asks the first time.

        Empty if we couldn't ask.
        """
        if self.not_here is None:
            self.not_here = set()
            try:
                said = ssh_complaints([NAME_YES.format(name=o.name) for o in MORE.values()], self.store._temp)
                self.not_here = {o.name.lower() for o, text in zip(MORE.values(), said) if text == UNKNOWN}
            except (OSError, NotChecked):
                pass  # so they get to see a few too many
        return self.not_here

    def elsewhere(self, find: str, readonly: bool) -> str:
        """What to say behind a search that finds nothing in the form. A read-only one has no Add an option."""
        want = find.lower()
        names = [] if readonly else [o.name.lower() for o in MORE.values() if want in f"{o.name} {o.help}".lower()]
        return ADD_OPTION_HAS if names and set(names) - set(self.refused_options()) else NO_MATCH

    def pick_option(self, find: str, used: Names) -> str | None:
        """Every option there is, to look through or find by what it does. None if they back out.

        find is a search to start with. used are the names to show as set, in lowercase. Returns a name as we
        spell it, or whatever they typed if we don't know it.
        """
        known = [(f.name, f.label, f.help) for f in FIELDS if f.key not in self.hidden] + \
            [(o.name, "", o.help) for o in MORE.values() if o.name.lower() not in self.refused_options()]
        known.sort(key=lambda k: k[0].lower())
        wide = min(27, max(len(name) for name, _, _ in known))  # the few longer ones are in full below
        at = 0
        with self.layer():
            while True:
                words, want = find.lower().split(), find.strip().lower()

                def rank(option: tuple[str, str, str]) -> int:
                    """How well an option fits what's typed, 0 is best. 4 means only its help mentions it."""
                    name, label, help = (x.lower() for x in option)
                    return 0 if want == name else 1 if want and name.startswith(want) else \
                        2 if all(w in name for w in words) else 3 if all(w in f"{name} {label}" for w in words) else 4
                shown = sorted((k for k in known if all(w in " ".join(k).lower() for w in words)), key=rank)
                items = [Item([(pad(name, wide) + "  ", curses.A_BOLD), (label or help.partition(". ")[0], 0)],
                              "", name, help, [(SET, self.dim)] if name.lower() in used else "")
                         for name, label, help in shown]
                if len(words) == 1 and not any(want == k[0].lower() for k in shown):
                    # a name ssh or its older versions know is what they mean, not a hit in some description
                    exact = want in {*FIELD, *MORE, *RENAMED, *GONE, "host", "match", "include"}
                    n = 0 if exact else len(shown)
                    items.insert(n, Item(USE_ANYWAY.format(find=find.strip()), "", ANOTHER_OPTION, describe(find.strip())))
                    shown.insert(n, (find.strip(), "", ""))
                head = ADD_OPTION_FIND.format(find=find) + ("" if shown else NO_MATCH)
                at, key = self.popup(head, items, TYPE_TO_FIND_BY_NAME, at,
                                     True, (self.scr.getmaxyx()[1], 12), helps=True)
                if key == ESC:
                    return None
                if key in ENTER:
                    if items:
                        return shown[at][0]
                elif self.typed(find, key) != find:
                    find, at = self.typed(find, key), 0

    def add_other(self, index: Index, alias: str | None) -> str | None:
        """Pick an option, then ask for its value. Returns the option's name if it has a row already."""
        name = ""
        while True:
            picked = self.pick_option(name, {ln.key for ln in self.block(self.doc, index).options})
            if not picked:
                return None
            name = picked
            if option_key(name) in FIELD and option_key(name) not in self.hidden:
                name = FIELD[option_key(name)].name
                self.message(HAS_ITS_OWN_ROW.format(name=name))
                return name
            if not re.fullmatch(r"[A-Za-z0-9]+", name) or name.lower() in ("host", "match", "include"):
                self.message(CANT_ADD_HERE.format(name=name))
                continue
            # they may have told ssh to put up with options it doesn't know
            lenient = any(ln.key == "ignoreunknown" for ln in self.doc.lines if ln.kind == "option")
            hint = None if lenient else option_hint(name)
            if not hint:
                break
            self.message(hint)
        key = option_key(name)
        line = next((ln for ln in self.block(self.doc, index).options if ln.key == key), None)
        if line and not adds_up(key):  # ssh would ignore a second one
            self.message(self.shadow_text(line, key))
            self.edit_line(index, line, alias)
            return None
        text = ""
        while True:
            said = self.ask_value(name, text)
            if not said:
                if said == "":
                    self.message(NEEDS_VALUE_NOTHING_ADDED.format(name=name))
                return None
            text = said
            count = sum(ln.key == key for ln in self.block(self.doc, index).options)
            if self.set(index, name, [text], alias, count) or not self.note:
                return None

    # the note

    def note_row(self, doc: Document, block: Block, index: int | None,
                 alias: str | None) -> tuple[str, str, str, str, Change, Change]:
        """What the form's row() takes: label, value, caption, help, and what Enter and x do.

        alias is the host in the form.
        """
        text, more = " ".join(get_note(doc, block)), other_comments(doc, block)
        help = NOTE_HELP
        wide = self.scr.getmaxyx()[1] - 3
        if cells(clean(text)) > wide - LABEL - 4:  # the row cuts it off, so read it down here
            help = text if cells(clean(text)) <= 4 * wide else fit(text, 4 * wide - 10) + "..."
        elif more:
            help += OTHER_COMMENT_HERE_LOOK.format(more=more, s='s' * (more > 1), it_isn_they_aren=IT_ISN if more == 1 else THEY_AREN)
        return (NOTE, text, NOTE_COMMENT_IN_FILE, help, lambda: self.edit_note(index, alias),
                lambda: self.clear_note(index, alias))

    def write_note(self, index: int | None, text: str, alias: str | None) -> bool:
        """Set the note, empty text removes it. False if that got taken back.

        self.note says why then, and is empty if they chose to.
        """
        return self.apply(lambda: set_note(self.doc, self.block(self.doc, index), text), alias,
                          self.on(THE_NOTE, index, alias))

    def edit_note(self, index: int | None, alias: str | None) -> None:
        """Ask for the note as one line. Asks again if the text won't do, an empty one removes it."""
        text: str | None
        text = " ".join(get_note(self.doc, self.block(self.doc, index)))
        while True:
            text = self.prompt(NOTE, text, NOTE_COMMENT_IN_FILE, NOTE_HELP)
            if text is None:
                return
            if not text:
                self.clear_note(index, alias)
                return
            if self.write_note(index, text, alias) or not self.note:
                return

    def clear_note(self, index: int | None, alias: str | None) -> None:
        """Remove the note. The next comment on the host can turn into the note then, so say so."""
        if not get_note(self.doc, self.block(self.doc, index)):
            self.message(THERES_NO_NOTE)
        elif self.write_note(index, "", alias) and not self.note:
            more = get_note(self.doc, self.block(self.doc, index))
            self.message(NOTE_REMOVED_U_BRINGS.format(this_is_another_=THIS_IS_ANOTHER_COMMENT * bool(more)),
                         good=True)

    def note_preview(self, row: Row) -> list[Text]:
        """The note as the host list shows it, cut to NOTE_ROWS lines."""
        lines = [part for text in row.note[:NOTE_ROWS + 1] for part in wrap(text, self.scr.getmaxyx()[1] - 5)]
        if len(lines) > NOTE_ROWS:
            lines[NOTE_ROWS - 1:] = [fit(lines[NOTE_ROWS - 1], self.scr.getmaxyx()[1] - 9).rstrip() + " ..."]
        return [[("# ", self.dim), (line, 0)] for line in lines]

    # what ssh would really do

    tried = ""  # last name they asked about

    def view(self, alias: str | None, block: Block | None = None) -> None:
        """Everything ssh ends up with for one host. Without an alias, ask for a name to try.

        block is where they came from, to warn when the name they type doesn't match it.
        """
        name = alias or self.name_to_try(block)
        if not name:
            return
        looked = self.look_up(name, bool(alias))
        if not looked:
            return
        note = ""
        if block and block.kind == "host" and not host_matches(block.patterns, name.rpartition("@")[2]):
            note = DOESNT_MATCH_SO_NOTHING.format(name=name, patterns=' '.join(block.patterns))
        at, find, typing = 0, "", False
        with self.layer():
            while True:
                items, origins = looked
                at = min(at, len(items) - 1)
                wide = max(20, self.scr.getmaxyx()[1] - 3)
                rows = max(len(wrap(i.help, wide)) for i in items if isinstance(i.help, str))  # they all are

                def matches() -> list[int]:
                    """Rows to jump to, the ones with a matching name first."""
                    want = find.lower()
                    names = [i for i, x in enumerate(items) if want in f"{x.text[0][0]} {x.caption}".lower()]
                    return names + [i for i, x in enumerate(items) if i not in names
                                    and want in f"{x.text[1][0]} {x.help}".lower()]

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with where the selected value comes from at the bottom."""
                    assert item  # there's always the command
                    footer = ENTER_DONE_CTRL_U_CLEAR if typing else \
                        ENTER_WHOLE_VALUE_FIND_L.format(n_next=N_NEXT if find else '')
                    unsaved = WITH_YOUR_UNSAVED_CHANGES \
                        if self.modified() else ""
                    y, height = self.frame(WHAT_SSH_WILL_DO.format(target=tilde(self.store.target), name=name), footer,
                                           note or unsaved, item.caption, item.help, rows)
                    if typing:
                        width = self.scr.getmaxyx()[1]
                        self.put(1, " " * (width - 1))
                        x = self.put(1, FIND_PART, self.accent, 1)
                        x = self.put(1, cut_start(find, width - x - 12), 0, x)
                        self.caret = 1, x
                        self.put(1, "" if matches() else NO_MATCH, self.warn, x)
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, key = self.menu(items, paint, at, typing)
                if typing:
                    if key == ESC or key in ENTER:
                        typing = False
                    elif self.typed(find, key) != find:
                        find = self.typed(find, key)
                        at = next(iter(matches()), at)
                elif key == ESC:
                    return
                elif key == "/":
                    find, typing = "", True
                elif key == "n" and find:
                    hits = matches()
                    if not hits:
                        self.message(NOTHING_MATCHES_FIND.format(find=find))
                    else:
                        at = hits[(hits.index(at) + 1) % len(hits)] if at in hits else hits[0]
                elif key == "l":
                    before = self.reading()
                    self.show_origin(origins[at], name)
                    if self.reading() is not before:
                        looked = self.look_up(name, bool(alias))
                        if not looked:
                            return
                elif key in ENTER or key == " ":
                    item = items[at]
                    assert isinstance(item.help, str)
                    self.confirm(item.text[0][0].strip(), [item.text[1][0].strip() or NOT_SET, "", item.help],
                                 {"c": CLOSE})

    def look_up(self, name: str, listed: bool) -> tuple[list[Item], list[Origin | None]] | None:
        """What v shows, and the line behind each row. None with the reason on screen if ssh won't say.

        listed: name is a host from the list, not one they typed.
        """
        try:
            found = self.effective(name)
        except (NotChecked, ValueError) as e:  # ValueError is a NUL in the alias
            self.message(CANT_SHOW_WHAT_SSH_WOULD.format(e=e))
            return None
        except Rejected as e:
            if "jumphost loop" in e.args[0].text:
                self.message(SSH_WONT_CONNECT_TO.format(name=name, name2=name), bad=True)
                return None
            if e.args[0].text == name_refused(name):
                self.message(e.args[0].text, bad=True)
                return None
            p = find_token(self.main, e.args[0]._replace(alias=name.rpartition("@")[2]))
            if p.text.startswith("RefuseConnection: "):
                self.message(SSH_WONT_CONNECT_TO_REFUSECONNECTION.format(name=name, partition=p.text.partition(': ')[2]))
                return None
            self.message(SSH_REJECTS_THIS_CONFIG.format(blame=self.blame(p)[0]), bad=True)
            return None
        return self.view_items(found, listed)

    def show_origin(self, origin: Origin | None, name: str) -> None:
        """Go to the line a value comes from, or say why we can't. name is the host v was looking at."""
        doc = None
        if origin:
            doc = self.main if origin.path is None else next(
                (s.doc for s in self.sources if s.path == origin.path), None)
        # ssh's view read the files again, so find the same line in ours
        line = doc.lines[origin.lineno - 1] if doc and origin and origin.lineno <= len(doc.lines) else None
        if not origin:
            self.message(NO_LINE_SETS)
        # not the line ending: with_system() gives our last line one if it has none
        elif not doc or not line or line.raw.rstrip("\r\n") != origin.line.raw.rstrip("\r\n") or line.kind != "option":
            self.message(THATS_WHICH_ISNT_PART.format(origin_text=self.origin_text(origin)))
        else:
            self.show_line(doc, line, name.rpartition("@")[2], WHAT_SSH_WILL_DO_FOR.format(name=name))

    def name_to_try(self, block: Block | None) -> str | None:
        """Ask for a name to look up. Starts with the last one if it fits block. None if they back out."""
        fits = block and block.kind == "host" and host_matches(block.patterns, self.tried.rpartition("@")[2])
        name: str | None
        name = self.tried if fits or not block or block.kind != "host" else ""
        while True:
            name = self.prompt(WHAT_WOULD_SSH_DO, name, HOST_WORD,
                               THIS_ISNT_SINGLE_HOST)
            if not name:
                return None
            if "://" in name or alias_error(name.rpartition("@")[2]):
                self.message(JUST_ONE_NAME_WAY_YOUD)
                continue
            self.tried = name
            return name

    def effective(self, name: str, saved: bool = False) -> Effective:
        """What ssh would do with name, unsaved edits and the system-wide config included.

        saved leaves the edits out and goes by the file on disk, like ssh itself.
        Raises NotChecked, Rejected, or ValueError for a NUL in name.
        """
        doc, agreed, data = self.main, self.agreed, None
        if saved:
            try:
                data = self.config.live()  # once, so what we judge is what ssh gets to see
            except OSError as e:
                raise NotChecked(CANT_READ_CONFIG.format(strerror=e.strerror)) from None
            doc, agreed = Document.from_bytes(data), self.trust(data, read_document)
        # with -F ssh skips the system-wide file, so ours have to go in one
        system = None if self.config_arg else system_config()
        both = with_system(doc, system, os.path.join(ssh_home(), ".ssh")) if system else None
        if both:
            doc, data = both, both.to_bytes()
        unread = "" if both else system or ""
        try:
            if saved:
                assert data is not None
                path = self.config._temp(data, os.path.dirname(self.config.copy))
                try:
                    return effective(path, doc, name, agreed, unread)
                finally:
                    with suppress(OSError):
                        os.unlink(path)
            with self.whole(data) as (path, real):
                try:
                    return effective(path, doc, name, agreed, unread, self.read_file)
                except Rejected as e:
                    raise Rejected(e.args[0]._replace(text=real(e.args[0].text))) from None
        except OSError as e:
            raise NotChecked(CANT_WRITE_WORKING_COPY_STRERROR.format(strerror=e.strerror)) from None

    def origin_text(self, origin: Origin | None, short: bool = False) -> str:
        """Where a line is, in words. short leaves out the host if it's in another file. Empty without an origin."""
        if not origin:
            return ""
        block = origin.block
        # a Match has no patterns, so its conditions say which one it is
        under = MATCH_VALUE.format(value=block.header.value) if block.kind == "match" and block.header else \
            HOST_PATTERNS.format(patterns=' '.join(block.patterns))
        name = TOP_OF_FILE_3 if block.kind == "preamble" else DEFAULTS if block.patterns == ["*"] else under
        if not origin.path:
            return NAME_LINE_LINENO.format(name=name, lineno=origin.lineno)
        file = tilde(origin.path)
        return NAME_LINE_LINENO.format(name=file, lineno=origin.lineno) if short else \
            NAME_LINE_LINENO.format(name=file, lineno=origin.lineno) + ("" if block.kind == "preamble" else UNDER_UNDER.format(under=under))

    def view_items(self, found: Effective, listed: bool) -> tuple[list[Item], list[Origin | None]]:
        """The rows for v, and the line behind each: the way there, then what's not ssh's default, then the rest.

        listed is as for look_up().
        """
        items: list[Item] = []
        origins: list[Origin | None] = []
        by_key: dict[str, list[Setting]] = {}
        for s in found.settings:
            by_key.setdefault(s.key, []).append(s)

        def add(head: str, label: str, value: str, name: str, help: str, tail: Text = "",
                origin: Origin | None = None, strong: bool = True) -> None:
            """One row. name goes in the rule at the bottom, strong is for values that aren't just the default."""
            if origin:
                raw = origin.line.raw.strip()
                help = FROM_ORIGIN_TEXT_RAW_HELP.format(origin_text=self.origin_text(origin), raw=raw if cells(raw) <= 120 else fit(raw, 120) + '...', help=help)
                tail = ([] if isinstance(tail, str) else tail) + [(Detail(FROM_ORIGIN_TEXT.format(origin_text=self.origin_text(origin, True))), self.dim)]
            items.append(Item([(pad(label, LABEL - 1) + " ", 0), (value, curses.A_BOLD if strong else self.dim)],
                              head, name, help, tail))
            origins.append(origin)

        def one(key: str) -> Setting:
            """The first value, an empty one if ssh has none."""
            return by_key.get(key, [Setting(key, "", None, None)])[0]

        # the way there, in the order ssh goes about it
        head = CONNECTING_TO.format(name=found.name)
        command = " ".join(map(shlex.quote, ssh_command(found.name, self.config_arg)))
        add(head, COMMAND, command, COMMAND,
            WHAT_SSHCFG_RUNS if listed
            else WHAT_YOUD_TYPE_TO_CONNECT)
        address, user, port = one("hostname"), one("user"), one("port")
        bare = found.name.rpartition("@")[2]
        add(head, ADDRESS, address.value, "HostName", FIELD["hostname"].help,
            [(NAME_ITSELF, self.dim), (Detail(NO_ADDRESS_IS_SET), self.dim)] if not address.origin and address.value == bare else "",
            address.origin)
        if found.lookup:
            add(head, NAME_LOOKUP, SSH_ASKS_DNS_FIRST, found.lookup.line.keyword,
                SSH_MAY_SWAP_NAME, [(NOT_DONE_HERE, self.warn)], found.lookup)
        add(head, USER, user.value, USER, FIELD["user"].help,
            [(YOUR_NAME_ON_THIS_MACHINE, self.dim)] if user.default is None else "", user.origin)
        add(head, PORT, port.value, PORT, FIELD["port"].help,
            [(DEFAULT_PART, self.dim)] if port.default is None and not port.origin else "", port.origin)
        self.view_route(found, head, one, add)
        self.view_keys(found, head, by_key, add)
        if found.unread:
            add(head, NOT_INCLUDED, tilde(found.unread), "",
                SSH_READS_THIS_SYSTEM_WIDE, [(SYSTEM_WIDE_SETTINGS, self.warn)])
        if found.unsure:
            add(head, SOURCES, UNKNOWN_WORD, "Include", CONFIG_HAS_INCLUDE_ONLY_SSH)

        shown = {"hostname", "user", "port", "proxyjump", "proxycommand", "identityfile", "certificatefile"}
        rank = {f.key: n for n, f in enumerate(FIELDS)}
        rest = sorted((s for s in found.settings if s.key not in shown),
                      key=lambda s: (s.default is None, rank.get(s.key, len(rank)), "" if s.key in rank else s.key))
        # ssh takes a keyword in quotes, they're not part of its name
        words = {ln.key: ln.keyword.replace('"', "") for d in [self.main] + [s.doc for s in self.sources]
                 for ln in d.lines if ln.keyword}
        for s in rest:
            field = FIELD.get(s.key)
            help = describe(words.get(s.key, s.key))
            if s.key not in found.values:
                help = SSH_DOESNT_REPORT.format(help=help)
            elif s.default is not None:
                usual = ", ".join(self.view_value(s.key, v) for v in s.default) or NOTHING
                if not field and cells(usual) <= 60:
                    help = SSHS_OWN_DEFAULT_IS.format(usual=usual, help=help)
                if not s.origin and not found.unsure:
                    help = SSHCFG_CANT_TELL_WHICH_LINE.format(help=help)
            keyword = field.name if field else words.get(s.key, s.key)
            add(EVERYTHING_ELSE_SAME_AS_SSHS if s.default is None else DIFFERENT_FROM_SSHS_DEFAULTS,
                field.label if field else keyword, self.view_value(s.key, s.value), keyword, help, "", s.origin,
                s.default is not None)
        return items, origins

    @staticmethod
    def view_value(key: str, value: str) -> str:
        """ssh's spelling, in the form's words."""
        if key in RAW_KEYS:
            return value
        if key in ("connecttimeout", "serveraliveinterval", "controlpersist", "addkeystoagent") and \
                value.isdigit() and int(value):
            return VALUE_SECONDS.format(value=value)
        return {"true": "yes", "false": "no"}.get(value, value)

    def view_route(self, found: Effective, head: str, one: Callable[[str], Setting],
                   add: Callable[..., None]) -> None:
        """Rows for the jump hosts and the proxy command.

        head is the section they go in, one and add are view_items()'s.
        """
        jump, command = one("proxyjump"), one("proxycommand")
        for n, hop in enumerate(found.hops, 1):
            where = f"[{hop.address}]" if ":" in hop.address else hop.address
            text = hop.name + (f"  ({hop.user}@{where}:{hop.port})" if where else "")
            help = STOP_OF_ON_WAY_THERE.format(n=n, hops=len(found.hops)) if len(found.hops) > 1 else ""
            tail = []
            if hop.circle:
                tail = [(GOES_IN_CIRCLES, self.bad)]
                help += IS_REACHED_THROUGH_WHICH_ITSELF.format(owner=hop.owner, name=hop.name)
            elif not where:
                tail = [(COULDNT_LOOK_IT_UP, self.warn)]
            elif hop.command:
                help += SSH_GETS.format(command=hop.command)
            if hop.owner != found.name:
                help += ITS_HERE_BECAUSE.format(owner=hop.owner)
                if not tail:
                    tail = [(TO_REACH.format(owner=hop.owner), self.dim)]
            add(head, JUMP_THROUGH if n == 1 else THEN_THROUGH, text, "ProxyJump", help + FIELD["proxyjump"].help,
                tail, jump.origin if hop.owner == found.name else None)
        if command.value:
            add(head, PROXY_COMMAND, command.value, "ProxyCommand", FIELD["proxycommand"].help, "", command.origin)

    def view_keys(self, found: Effective, head: str, by_key: dict[str, list[Setting]],
                  add: Callable[..., None]) -> None:
        """Rows for what ssh logs in with, in the order it tries them.

        head is the section they go in, by_key found.settings by option. add is view_items()'s.
        """
        def value(key: str, default: str = "") -> str:
            return found.values.get(key, [default])[0]

        help = FIELD["identityfile"].help
        methods = value("preferredauthentications")
        why = IS_OFF.format(label=FIELD['pubkeyauthentication'].label) if value("pubkeyauthentication") in ("no", "false") else \
            LEAVES_OUT_PUBLICKEY.format(label=FIELD['preferredauthentications'].label) \
            if methods and "publickey" not in methods.split(",") else ""
        if why:
            add(head, KEYS_WORD, NONE_TRIED.format(why=why), "IdentityFile", SSH_WONT_LOG.format(help=help))
            return

        def state(path: str) -> str:
            """What's wrong with a key file: "half" with only its .pub, or "gone". Empty if it's there or we can't tell."""
            real = fill_tokens(path, found.name, found.values)
            if real is None or not key_missing(real):
                return ""
            return "gone" if key_missing(real + ".pub") else "half"

        tails: dict[str, Text] = {"": "", "half": [(ONLY_PUB_IS_HERE, self.warn)],
                                  "gone": [(NOT_FOUND_PART, self.bad)]}

        only = value("identitiesonly") in ("yes", "true")
        socket = value("identityagent") or os.environ.get("SSH_AUTH_SOCK", "")
        name = "SSH_AUTH_SOCK" if socket == "SSH_AUTH_SOCK" else socket[1:].strip("{}") if socket.startswith("$") else ""
        if name and not os.environ.get(name):
            add(head, KEYS_IN_YOUR_AGENT, NONE_ISNT_SET.format(name=name), "IdentityAgent", SSH_FINDS_AGENT + FIELD["identityagent"].help)
        elif socket and socket.lower() != "none":
            socket = os.environ[name] if name else socket
            gone = socket.startswith(("/", "~")) and key_missing(socket)
            add(head, KEYS_IN_YOUR_AGENT, FIRST_BUT_ONLY_ONES_BELOW if only else FIRST_ALL_OF_THEM,
                "IdentityAgent", KEYS_SSH_AGENT + FIELD["identityagent"].help,
                [(NO_AGENT_THERE, self.warn)] if gone else "")
        for s in by_key.get("certificatefile", []):
            add(head, CERTIFICATE, s.value, "CertificateFile", GOES_TOGETHER_WITH_ITS_KEY,
                tails[state(s.value)], s.origin)
        keys = [s for s in by_key.get("identityfile", []) if s.value.lower() != "none"]
        standard = bool(keys) and keys[0].default is None and not keys[0].origin
        if standard:
            names = ", ".join(s.value for s in keys)
            help = NO_KEY_IS_SET_SO.format(names=names, help=help)
            keys = [s for s in keys if not key_missing(s.value)]
        for n, s in enumerate(keys, 1):
            wrong = state(s.value)
            about = {"": "", "half": SSH_CAN_USE,
                     "gone": SSH_SKIPS_IT_FILE_ISNT}[wrong]
            add(head, KEY_N.format(n=n), s.value, "IdentityFile", about + help,
                tails[wrong] or ([(STANDARD_NAME, self.dim)] if standard else ""), s.origin)
        if not keys:
            add(head, KEY_FILES, NONE_NO_STANDARD_KEY_EXISTS if standard else "none", "IdentityFile", help)

    # keys

    def show_keys(self) -> None:
        """What K opens: every private key, who uses it and whether the agent has it."""
        at, on = 0, ""  # row and the key it's about, which can move to another section
        floor, ceiling = len(self.undos), (self.redos, len(self.redos))
        learned: dict[str, PublicKey] = {}  # keys without a .pub, once the agent told us
        other: dict[str | None, PublicKey] = {}  # and what the ones really are that we had to ask about
        socket, off = self.key_agent()
        held, silent = agent_keys(socket) if not off else ([], off)
        scanned, keys = None, []
        with self.layer():
            while True:
                self.floor = floor  # forms move it
                if scanned is not self.rows:
                    scanned = self.rows
                    keys = scan_keys(os.path.expanduser("~/.ssh"), self.doc, self.sources, self.rows, self.made)
                    at = next((i for i, k in enumerate(keys) if (k.path or k.value) == on), at)
                for k in keys:  # one without a .pub goes by its path, that's what ssh-add calls old ones
                    if k.path in other:
                        k.know(other[k.path])
                    k.public = k.public or learned.get(k.path or "") or next(
                        (h for h in held if k.path and h.comment == k.path and not h.certificate), None)
                # with only a certificate for a key in there it still logs in, so that's as good as the key
                plain = [k.public for k in keys if k.public] + [h for h in held if not h.certificate]
                loaded = {next((p.text for p in plain if signed_for(h, p)), h.text) for h in held}
                inside = {h.text for h in held} | loaded
                titles, lines = self.key_columns(keys, inside)
                vague = any(k.state == CANT_TELL for k in keys)
                items = [Item([(line, 0), (self.key_users(k), 0)],
                              MISSING if k.state == NOT_FOUND else
                              "" if k.uses or k.standard else NOT_USED_BY_ANY_HOST,
                              clean(k.value.replace("%%", "%")),
                              tail=[(f"  {k.state}", self.bad if k.serious else self.warn)] if k.state else "")
                         for k, line in zip(keys, lines)]
                others = len(loaded - {k.public.text for k in keys if k.public})
                wide = max(20, self.scr.getmaxyx()[1] - 3)
                room = min(8, max((len(self.key_help(k, inside, silent, vague)) for k in keys[:50]), default=0))
                marked = self.marked()

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with all about the selected key at the bottom."""
                    k = next((k for k, x in zip(keys, items) if x is item), None)
                    when = ["marked" if marked else "unmarked"] if k and k.usable else []
                    if k:
                        when += ["used"] * bool(self.key_rows(k)) + ["open"] * k.fixable
                        when += ["in"] if k.public and k.public.text in inside else \
                            ["out"] * (self.key_loads(k) and not silent and not k.fixable)
                    when += ["changed"] * (len(self.undos) > floor or self.modified())
                    agent = silent or YOUR_SSH_AGENT_HOLDS_KEY.format(loaded=len(loaded) or 'no', s='s' * (len(loaded) != 1)) + (
                        NOT_FROM_THIS_LIST.format(others=others) if others else ".")
                    y, height = self.frame(TARGET_KEYS.format(target=tilde(self.store.target)), self.footer("keys", when=tuple(when)),
                                           agent, item.caption if item else "",
                                           self.key_help(k, inside, silent, vague) if k else "", room)
                    if not item:
                        self.put(y + 1, NO_PRIVATE_KEYS_IN_SSH_AND, 0, 3)
                        return y + 1, 1, height - 1, wide + 1
                    self.put(y, titles, self.dim, 3)
                    return y + 1, 1, height - 1, wide + 1

                at, key = self.menu(items, paint, at)
                now = keys[at] if keys else None
                on = (now.path or now.value) if now else ""
                if key == ESC:
                    return
                if key == "?":
                    self.show_help("keys")
                elif key == "s":
                    self.save()
                elif key in UNDO:
                    self.undo(floor)
                elif key == REDO:
                    self.redo(ceiling)
                elif key == "n":
                    made = self.new_key()
                    if made:
                        on, scanned = os.path.expanduser(made), None
                elif not now:
                    continue
                elif key in ENTER or key == " ":
                    if self.go_to_users(now):
                        return
                elif key == "h":
                    self.use_key(now)
                elif key == "f":
                    self.close_key(now)
                    scanned, self.counted = None, (None, 0, 0)
                elif key == "a":
                    if silent:
                        self.message(f"{silent} {self.agent_hint(socket, off)}".strip())
                        continue
                    before = inside
                    shown = bool(now.public and now.public.text in inside)
                    own = public_of(now.path) if now.path and not now.sure and self.key_loads(now) else None
                    if own:
                        other[now.path] = own
                        now.know(own)
                        if (now.public is not None and now.public.text in inside) != shown:  # don't do the opposite of what it said
                            self.message(PUB_BELONGS_TO_ANOTHER_KEY.format(name=now.name, name2=now.name)
                                         if shown else YOUR_SSH_AGENT_HAS_ALREADY.format(name=now.name))
                            continue
                    twin = next((k for k in keys if k is not now and shown and k.public and now.public and k.public.text == now.public.text
                                 and self.key_loads(k) and k.head != now.head), None)
                    if twin and not now.sure and self.key_loads(now) and not strangers(twin.public, twin.path and public_of(twin.path) or None):
                        self.message(PUB_AND_PUB_ARE_SAME.format(name=now.name, name2=twin.name, name3=now.name, path=_shell(tilde(now.path or ''))))
                        continue
                    if now.public and now.public.text in inside:
                        said, dropped = self.agent_drop(now, now.public, socket), True
                    else:
                        said, dropped = self.agent_add(now, socket), False
                    if said is None:
                        continue
                    held, silent = agent_keys(socket)
                    came = [h for h in held if h.text not in before and not h.certificate]
                    if now.path and now.public and len(came) == 1 and not now.sure:
                        other[now.path] = came[0]
                        now.know(came[0])
                    if now.swapped and said[1] and not dropped:
                        self.message(ADDED_BUT_PUB_BELONGS.format(name=now.name, name2=now.name))
                        continue
                    if now.path and not now.public and len(came) == 1:
                        learned[now.path] = came[0]
                    elif now.path and not now.public and said[1]:
                        said = YOUR_SSH_AGENT_HAS_WITHOUT.format(name=now.name), True
                    elif now.public and said[1] and not dropped and all(h.text != now.public.text for h in held):
                        said = YOUR_SSH_AGENT_HAS.format(name=now.name, name2=now.name), True
                    self.message(said[0], good=said[1])
                elif key == "y":
                    self.send_key(now)
                    scanned, self.counted = None, (None, 0, 0)  # it may have written the .pub, or set the key for the host

    def key_agent(self) -> tuple[str, str]:
        """The socket of the agent ssh asks for a host without its own Agent socket, and why there's none to ask."""
        value = next((v for b in self.near(self.main, self.main.blocks()[0], None)
                      for v in get_values(b, "identityagent") if v), "")
        if value.lower() == "none":
            return "", AGENT_SOCKET_IS_NONE
        if value and value != "SSH_AUTH_SOCK":
            name = re.fullmatch(r"\$(\w+)", value)
            # no host here, so these would turn into a path ssh never opens
            if not name and set("hnprCk") & set(re.findall("%(.?)", value.replace("%%", ""))):
                return "", AGENT_SOCKET_IN_YOUR_DEFAULTS
            path = os.environ.get(name[1], "") if name else fill_tokens(value, "", {})
            return os.path.expanduser(path or ""), "" if path else CANT_TELL_WHICH_SSH_AGENT
        return os.environ.get("SSH_AUTH_SOCK", ""), ""

    @staticmethod
    def agent_hint(socket: str, off: str) -> str:
        """How to get an agent going. socket and off are from key_agent(), off when the config is why there's none."""
        if socket != os.environ.get("SSH_AUTH_SOCK", "") and not off:
            return AGENT_SOCKET_IN_YOUR_DEFAULTS_SAYS.format(socket=tilde(socket))
        return "" if off else TO_START_ONE_QUIT_RUN

    @staticmethod
    def key_loads(key: KeyFile) -> bool:
        """Whether ssh-add could do something with it."""
        return key.path is not None and KEY_HEADER.match(key.head) is not None and key.state != DAMAGED

    @staticmethod
    def key_rows(key: KeyFile) -> list[KeyUse]:
        """The ones using a key that the host list has a row for."""
        return [u for u in key.uses.values() if u.row]

    @staticmethod
    def key_users(key: KeyFile) -> str:
        """Who uses it, short enough for a column."""
        names = [u.name for u in key.uses.values() if not u.via]
        through: dict[str, int] = {}
        for u in key.uses.values():
            if u.via:
                through[u.via] = through.get(u.via, 0) + 1
        bare = through.pop(NO_KEY_SET, 0)
        # Defaults alone would leave them wondering how many that is
        parts = [few(names)] * bool(names) + [N_THROUGH_SPOT.format(n=n, spot=spot) for spot, n in through.items()]
        if key.standard:
            parts.append(WITHOUT_KEY.format(hosts=count_hosts(bare)) if bare else HOSTS_WITHOUT_KEY)
        return ", ".join(parts)

    def key_columns(self, keys: list[KeyFile], inside: Names) -> tuple[str, list[str]]:
        """The title line and every row, lined up. inside is what the agent holds, see PublicKey.text."""
        old = re.compile(rb"-----BEGIN (RSA|DSA|EC) ")

        def kind(k: KeyFile) -> str:
            """Type and size, or what the header gives away without a .pub."""
            found = old.match(k.head)
            return k.public.kind if k.public else found[1].decode().replace("EC", "ECDSA") if found else ""
        rows: list[tuple[str, ...]] = [(KEY, TYPE, AGENT)]
        rows += [
            (k.name, kind(k), "yes" if k.public and k.public.text in inside else "") for k in keys]
        # the names give way first, who uses it matters more
        widths = [min(w, most) for w, most in zip(column_widths(rows, 1 << 16), (
            max(16, self.scr.getmaxyx()[1] // 3), 14, 5))]
        lines = [(" " * GAP).join(pad(c, w) for c, w in zip(r, widths)) + " " * GAP for r in rows]
        return lines[0] + USED_BY, lines[1:]

    def key_help(self, key: KeyFile, inside: Names, silent: str, vague: bool) -> list[Text]:
        """Everything we know about a key, for the bottom of the screen. inside is what the agent holds.

        silent is why the agent said nothing. vague: the config has a name only ssh can fill in, it could be this key.
        """
        wide = max(20, self.scr.getmaxyx()[1] - 3)

        def fold(text: str, attr: int = 0) -> list[Text]:
            """Wrapped, without the spaces wrap() leaves at the end. Those would count as too long."""
            return [[(part.rstrip(), attr)] for part in wrap(text, wide)] if text else []
        help = fold(key.why, self.bad if key.serious else self.warn)
        if key.public:
            help += fold(key.public.print)
            help += fold(key.public.comment and COMMENT_COMMENT.format(comment=key.public.comment))[:2]
        if key.swapped:
            help += fold(PUB_BELONGS_TO_ANOTHER_KEY_SSH.format(name=key.name), self.warn)
        elif not key.public and self.key_loads(key):
            help += fold(THERES_NO_PUB_FILE_NEXT)
        locked = has_passphrase(key.head)
        facts = [] if locked is None else [HAS_PASSPHRASE] if locked else [
            NO_PASSPHRASE if key.public and "-SK" in key.public.kind
            else NO_PASSPHRASE_SO_ANYBODY_WHO]
        if key.public and not silent:
            facts.append(IN_YOUR_SSH_AGENT if key.public.text in inside else NOT_IN_YOUR_SSH_AGENT)
        help += fold(" ".join(facts))
        if key.half:
            help += fold(WHERE_CONFIG_NAMES_ITS_PUB)
        story = self.key_story(key)
        if vague and not key.uses and not key.standard:
            story += IT_MAY_ALSO_BE
        return help + fold(story)

    @staticmethod
    def key_story(key: KeyFile) -> str:
        """Who uses a key, in sentences."""
        names = [u.name for u in key.uses.values() if not u.via]
        said = [USED_BY_NAMES.format(names=few(names, 8))] if names else []
        through: dict[str, list[str]] = {}
        for u in key.uses.values():
            if u.via:
                through.setdefault(u.via, []).append(u.name)
        bare = through.pop(NO_KEY_SET, [])
        said += [THROUGH_BY.format(spot=spot, who=few(who, 5)) for spot, who in through.items()]
        if key.standard:
            said.append(SSH_TRIES_IT_FOR_EVERY + (
                f": {few(bare, 5)}." if bare else ".") +
                MATCH_BLOCK_OR_INCLUDED_FILE * key.maybe)
        return " ".join(said) or NO_HOST_IN_YOUR_CONFIG

    def go_to_users(self, key: KeyFile) -> bool:
        """Pick a host that uses a key, or mark them all. True if the host list is where to go now."""
        uses = self.key_rows(key)
        if not uses:
            self.message(NOTHING_IN_HOST_LIST_USES.format(name=key.name, h_gives_it_to_a_=H_GIVES_IT_TO_HOST * key.usable))
            return False
        ours = [u.row for u in uses if u.row and u.row.alias and not self.locked(u.row.doc)]
        every = [MARK_ALL_IN_HOST_LIST.format(ours=len(ours))] if len(ours) > 1 else []
        picked: int | None = 0
        if len(uses) > 1:
            picked = self.choose(HOSTS_WITH.format(name=key.name), every + [
                u.name + (THROUGH_VIA.format(via=u.via) if u.via and u.via != NO_KEY_SET else f"  {u.via}" if u.via else "")
                for u in uses])
        if picked is None:
            return False
        if every and not picked:
            others = len({self.mark_of(r) for r in self.marked()} - {self.mark_of(r) for r in ours})
            self.marks = {self.mark_of(r) for r in ours}
            self.focus = ours[0]
            before = OTHER_GOT_UNMARKED.format(others=others, s='s' * (others > 1)) if others else ""
            self.message(MARKED_HOSTS_WITH_E_CHANGES.format(ours=len(ours), name=key.name, before=before), good=True)
            return True
        self.focus = uses[picked - len(every)].row
        if len(uses) == 1:
            self.message(IS_ONLY.format(name=uses[0].name, name2=key.name))
        return True

    def send_key(self, key: KeyFile) -> None:
        """Install a key on the server of a host they pick, the ones that use it first."""
        if not key.path:
            self.message(CANT_BE_INSTALLED_ON_SERVER.format(name=key.name, why=key.why))
            return
        using = {id(u.row) for u in self.key_rows(key)}
        rows = sorted((r for r in self.rows if r.alias), key=lambda r: id(r) not in using)
        if not rows:
            self.message(NO_HOSTS_YET_GO_BACK)
            return
        wide = min(30, max(cells(clean(r.label)) for r in rows))
        picked = self.choose(INSTALL_ON.format(name=key.name), [
            f"{pad(r.label, wide)}  {USES_IT if id(r) in using else r.hostname}".rstrip() for r in rows])
        if picked is not None:
            self.install_key(rows[picked], key.path)

    def use_key(self, key: KeyFile) -> None:
        """Give a key to the marked hosts, or to one they pick. One undo step."""
        if not key.usable:
            self.message(CANT_BE_USED.format(name=key.name, why=key.why))
            return
        has = {u.name for u in key.uses.values() if u.row and u.row.alias and u.via != NO_KEY_SET}
        rows = self.marked()
        lines: list[Text] = []
        if rows:
            todo = [r for r in rows if r.label not in has]
            if not todo:
                self.message(MARKED_HOSTS_ALL_USE_ALREADY.format(name=key.name))
                return
            lines = [few([r.label for r in todo], 20)] + self.hidden_text(rows)
            more = len(rows) - len(todo)
            if more:
                lines.append(ALREADY_USE.format(hosts=count_hosts(more), s='s' * (more == 1)))
        else:
            ours = [r for r in self.rows if r.alias and not self.locked(r.doc)]
            if not ours:
                self.message(NO_HOSTS_YET_GO_BACK)
                return
            wide = min(30, max(cells(clean(r.label)) for r in ours))
            picked = self.choose(USE_FOR.format(name=key.name), [
                f"{pad(r.label, wide)}  {HAS_IT if r.label in has else r.key}".rstrip() for r in ours])
            if picked is None:
                return
            todo = [ours[picked]]
            if todo[0].label in has:
                via = next(u.via for u in key.uses.values() if u.row and u.name == todo[0].label)
                self.message(ALREADY_USES.format(label=todo[0].label, name=key.name, more=THROUGH_HOPS.format(hops=via) if via else ''))
                return
        if len({id(r.doc) for r in todo}) > 1:
            self.message(THESE_HOSTS_ARE_IN_DIFFERENT)
            return
        self.in_file(todo[0].doc, lambda: self.give_key(key, todo, lines))

    def give_key(self, key: KeyFile, todo: list[Row], lines: list[Text]) -> None:
        """use_key() once it's clear who gets it. lines is what to say before asking."""
        targets = tuple((r.block.index, r.label) for r in todo)
        extra = [p for p, _ in self.sharers(targets, self.doc.blocks())]
        if extra:
            lines.append([(SHARES_SETTINGS_SO_IT_CHANGES.format(extra=few(extra, 10)), self.warn)])
        if lines and self.confirm(USE_NAME_FOR_HOSTS.format(name=key.name, hosts=count_hosts(len(todo))), lines,
                                  {"y": USE_IT_2, "n": CANCEL}) == "n":
            return
        block, field, only = self.marked_block(targets), FIELD["identityfile"], FIELD["identitiesonly"]
        same, values = get_values(block, field.key), [key.value]
        if same:  # set_marked() only asks when they differ
            who = todo[0].label if len(todo) == 1 else ALL_TODO.format(todo=len(todo))
            answer = self.confirm(ADD_OR_REPLACE, [WHO_ALREADY_HAS_HAVE_SAME.format(who=who, has_have=HAS if len(todo) == 1 else HAVE, same=', '.join(same))],
                                  {"a": ADD_IT, "r": REPLACE, "c": CANCEL})
            if answer == "c":
                return
            values = same + values if answer == "a" else values
        fresh = not any(get_values(b, field.key) for _, b in block.each)
        settled = any(get_values(b, only.key) or inherited(self.doc, b, only.key, a, block.others(a, b))[0]
                      for a, b in block.each)
        done = len(self.undos)
        if self.set_marked(targets, {field.key: values}) and len(self.undos) > done and fresh and not settled:
            said = self.note, self.note_good, self.note_bad
            if self.confirm(ONLY_OFFER_THIS_KEY, [
                    OTHERWISE_SSH_ALSO_TRIES_ANY,
                    TOO_MANY_WRONG_ONES_AND,
                    *self.other_keys(targets, None)],
                    {"y": ONLY_THIS, "n": LEAVE_IT}) == "y" and self.set_marked(targets, {only.key: ["yes"]}):
                self.one_undo(done)
            else:
                self.message(*said)

    def close_key(self, key: KeyFile) -> None:
        """Take everybody else's access to a key away, after asking."""
        if not key.fixable or key.path is None:
            self.message(NOTHING_TO_FIX.format(name=key.name) if not key.state else key.why)
            return
        try:
            root_check(key.path)
            old = stat.S_IMODE(os.stat(key.path).st_mode)
            if self.confirm(FIX_PERMISSIONS, [MAKES_READABLE.format(path=tilde(key.path)),
                                                 SAME_AS_CHMOD_600.format(path=_shell(tilde(key.path)))],
                            {"y": FIX_WORD, "n": CANCEL}) == "n":
                return
            os.chmod(key.path, 0o600)
        except OSError as e:
            self.message(CANT_CHANGE.format(name=key.name, strerror=e.strerror), bad=True)
            return
        self.message(ONLY_YOU_CAN_READ_NOW.format(name=key.name, old=old), good=True)

    def agent_add(self, key: KeyFile, socket: str) -> tuple[str, bool] | None:
        """Let ssh-add load a key in the plain terminal, where it asks for the passphrase itself.

        Returns what to say and whether it worked. None if it didn't run, with the reason on screen.
        """
        if not self.key_loads(key) or key.path is None or key.fixable:
            self.message(key.why or CANT_GO_IN_AGENT.format(name=key.name))
            return None
        try:
            with self.outside():
                status = subprocess.call(["ssh-add", key.path], env={**os.environ, "SSH_AUTH_SOCK": socket})
                if status > 0:
                    self.any_key(PRESS_ANY_KEY_TO_GO)
        except OSError as e:
            self.message(CANT_RUN_SSH_ADD_STRERROR.format(strerror=e.strerror))
            return None
        if status:
            return ISNT_IN_AGENT_SSH_ADD.format(name=key.name), False
        return ADDED_TO_YOUR_SSH_AGENT.format(name=key.name), True

    def agent_drop(self, key: KeyFile, public: PublicKey, socket: str) -> tuple[str, bool] | None:
        """Take a key out of the agent, certificates for it too. The file stays. Returns the same as agent_add()."""
        temp = ""
        has, silent = agent_keys(socket)
        if silent:
            return MAY_STILL_BE_IN_AGENT.format(name=key.name, silent=silent), False
        # it can be gone already, but let ssh-add say so
        mine = [h for h in has if h.text == public.text or signed_for(h, public)] or [public]
        try:
            # ssh-add wants a file to go by, and the ones on disk can be newer than what the agent has. So lend it the agent's own
            temp = scratch_dir()
            paths = []
            for n, h in enumerate(mine):
                paths.append(os.path.join(temp, f"key{n}"))
                with open(paths[-1] + ".pub", "x") as f:
                    f.write(h.text + "\n")
            out = subprocess.run(["ssh-add", "-d", *paths], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                 errors="replace", timeout=5, env={**os.environ, "SSH_AUTH_SOCK": socket})
        except subprocess.TimeoutExpired:
            self.message(YOUR_SSH_AGENT_DOESNT_ANSWER)
            return None
        except OSError as e:
            self.message(CANT_RUN_SSH_ADD_STRERROR.format(strerror=e.strerror))
            return None
        finally:
            if temp:
                shutil.rmtree(temp, ignore_errors=True)
        has, silent = agent_keys(socket)
        if silent:
            return MAY_STILL_BE_IN_AGENT.format(name=key.name, silent=silent), False
        if out.returncode or any(h.text == public.text or signed_for(h, public) for h in has):
            why = next((ln for ln in out.stderr.strip().splitlines() if not ln.startswith("Identity removed")), "")
            return AGENT_KEPT.format(name=key.name) + (SSH_ADD_SAYS.format(why=why) if why else IT_DOESNT_SAY), False
        return TOOK_OUT_OF_YOUR_SSH.format(name=key.name), True

    # problems

    def mistakes(self) -> list[Finding]:
        """What p lists. Asks ssh about options only when a file has one we haven't asked about.

        Leaves out files that are read-only here, somebody else has to fix those. What ssh rejects is always in.
        """
        docs = {id(d): d for d in [self.main] + [s.doc for s in self.sources if s.listed and not self.locked(s.doc)]}
        other = {ln.key: ln for d in docs.values() for ln in d.lines if ln.kind == "option" and ln.key not in FIELD}
        if not set(other) <= self.asked:
            self.asked, self.old = set(other), outdated(Document(list(other.values())))
        # ProxyJump has a row, so outdated() never got to see it
        old = self.old | {NO_JUMP} if any(ln.key == "proxyjump" and _decode(ln, "single").lower() == "none"
                                          for d in docs.values() for ln in d.lines) and jumps_to_none() else self.old
        found = []
        for p in self.problems:
            text, row = self.blame(p)
            line = self.main.lines[p.line - 1] if p.line and p.line <= len(self.main.lines) else None
            block = next((b for b in self.main.blocks() if line is b.header or line in b.options), None) if line else None
            places = [Place(block.index, "host" if line is block.header else line.key, p.line, p.alias or next(
                (n for n in block.patterns if is_concrete(n)), None), line.raw.strip())] \
                if block and line and p.line else []
            if row and not places and not self.locked(row.doc):
                assert row.block.header  # only the top of the file has none, and that never gets a row
                places = [Place(row.block.index, "host", row.doc.lineno(row.block.header), row.alias, row.label)]
            found.append(Finding(True, _spot(block) if block else row.label if row else CONFIG,
                                 _setting(line) if block and line and line.keyword else p.text,
                                 SSH_REJECTS_YOU_CANT_SAVE.format(text=text), places, None,
                                 row.doc if row and not block else self.main))
        self.rejects = len(found)
        more: list[Finding] = []
        others = Others([self.main] + [s.doc for s in self.sources])
        for d in docs.values():
            rest = self.sources if d is self.main else \
                [Source(self.config.target, self.main, True)] + [s for s in self.sources if s.doc is not d]
            # what another program writes only gets a mention if it doesn't work
            made = _GENERATED.search(d.top_comment()) if d is not self.main else None
            more += [f._replace(doc=d) for f in find_mistakes(d, rest, old, others) if f.broken or not made]
        more += [f for f in find_beaten(self.main, self.sources, self.file_name) if id(f.doc) in docs]
        found += sorted(more, key=lambda f: not f.broken)
        self.counted = self.rows, sum(f.broken for f in found), sum(not f.broken for f in found)
        return found

    def problem_count(self) -> str:
        """For the host list. Only counts again after an edit."""
        if self.counted[0] is not self.rows:
            self.mistakes()
        _, broken, look = self.counted
        parts = [BROKEN_PROBLEM.format(broken=broken, s='s' * (broken > 1))] * bool(broken) + \
            [THING_WORTH_LOOK.format(look=look, s='s' * (look > 1))] * bool(look)
        return PRESS_P.format(parts=', '.join(parts)) if parts else ""

    def show_problems(self) -> None:
        """What p opens: every finding, with a way to go there or let sshcfg fix it."""
        at, was, floor = 0, None, len(self.undos)
        ceiling = self.redos, len(self.redos)
        found: list[Finding] = []
        stale = True  # p itself always looks, a key file may have changed since the last edit
        with self.layer():
            while True:
                self.floor = floor  # forms move it
                if stale or self.counted[0] is not self.rows:
                    found = self.mistakes()
                at = next((i for i, f in enumerate(found) if (f.where, f.what, id(f.doc)) == was), at)
                wide = min(20, max((cells(clean(f.where)) for f in found), default=0))
                heads = [SSH_REJECTS_THIS if i < self.rejects else DOESNT_WORK if f.broken else WORTH_LOOK
                         for i, f in enumerate(found)]
                same = Counter((f.where, f.what) for f in found)
                items = [Item([(pad(f.where, wide) + "  ", 0), (f.what, 0),
                               *([(IN_PATH.format(path=self.file_name(f.doc)), self.dim)] if f.doc and same[f.where, f.what] > 1 else [])], head,
                              NAME_LINE_LINENO.format(name=f.where, lineno=f.places[0].line) + (
                                  OF_PATH.format(path=self.file_name(f.doc)) if f.doc and f.doc is not self.main else "")
                              if f.places else f.where,
                              f.why + (f" f {f.fix.todo}." if f.fix else ""))
                         for f, head in zip(found, heads)]
                screen = max(20, self.scr.getmaxyx()[1] - 3)
                rows = max((len(wrap(i.help, screen)) for i in items[:50] if isinstance(i.help, str)),
                           default=0)  # enough to keep it from jumping

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with the selected problem explained at the bottom."""
                    fix = F_FIX if item and found[next(i for i, x in enumerate(items) if x is item)].fix else ""
                    y, height = self.frame(TARGET_PROBLEMS.format(target=tilde(self.store.target)),
                                           (ENTER_GO if item else "") + fix + U_UNDO_S_SAVE_ESC,
                                           SETTINGS_THAT_DONT_WORK if item else "",
                                           item.caption if item else "", item.help if item else "", rows)
                    if not item:
                        self.put(y + 1, NO_PROBLEMS_FOUND, 0, 3)
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, key = self.menu(items, paint, at)
                f = found[at] if found else None
                was = (f.where, f.what, id(f.doc)) if f else None  # two files can have the same one
                if key == ESC:
                    return
                # nothing else changes what's wrong, and going through a big config takes a while
                stale = key in ("s", *UNDO, REDO) or f is not None and (key == "f" and bool(f.fix) or key in ENTER or key == " ")
                if key == "s":
                    self.save()
                elif key in UNDO:
                    self.undo(floor)
                    was = None
                elif key == REDO:
                    self.redo(ceiling)
                    was = None
                elif key == "f" and f:
                    fix = f.fix
                    if not fix:
                        self.message(THIS_ONE_NEEDS)
                        continue
                    if fix.close:
                        file = KeyFile(tilde(fix.close), fix.close, {})
                        file.judge()
                        self.close_key(file)
                        continue
                    before, to = len(self.undos), f.places[0]
                    alias = to.alias if to.key != "host" else None  # that name is what's wrong, ssh can't check it
                    doc = f.doc or self.main
                    if self.open_file(doc):
                        with self.editing(doc):
                            done = self.apply(lambda: fix.change(self.doc), alias, Edit(FIX_FOR.format(where=f.where)))
                        if done and len(self.undos) > before and not self.note:
                            self.message(DONE_U_UNDOES.format(done=fix.done), good=True)
                elif f and (key in ENTER or key == " "):
                    self.open_place(f)

    def open_place(self, f: Finding) -> None:
        """Open the form at the line a finding is about, after asking which if there are several."""
        if not f.places:
            self.message(f.why)
            return
        doc = f.doc or self.main
        if not self.open_file(doc):
            return
        n: int | None
        n = 0
        if len(f.places) > 1:
            blocks = doc.blocks()
            n = self.choose(WHICH_ONE, [BLOCKS_TEXT_LINE_LINE.format(blocks=_spot(blocks[p.index]), text=p.text, line=p.line) for p in f.places])
            if n is None:
                return
        p, block = f.places[n], self.block(doc, f.places[n].index)
        index: int | None = p.index
        defaults = self.block(doc, None)
        if block.kind == "preamble" or block.index == defaults.index:
            index = None
        field = FIELD.get(p.key) if p.key not in self.hidden else None
        label = ALIAS if p.key == "host" else field.label if field else \
            next((ln.keyword for ln in block.options if ln.key == p.key), "")
        head = "" if p.key == "host" else field.group if field else OTHER_OPTIONS
        if block.kind == "preamble":
            head, label = TOP_OF_FILE_BEATS_EVERY, FIELD[p.key].label if p.key in FIELD else label
        # the form opens at the last setting changed, so borrow that
        old, self.changed = self.changed, (head, pad(label, LABEL - 1) + " ")
        ours = self.changed
        self.edit_block(doc, index, None if index is None else p.alias, block.kind == "match",
                            source=self.file_name(doc) if doc is not self.main else "")
        if self.changed is ours:
            self.changed = old

    # why it didn't connect

    def in_a_circle(self, row: Row) -> bool:
        """Whether a host is reached through itself in the saved config, said on screen. ssh would start one ssh after
        the other then, until the machine gives up."""
        # unsaved edits say nothing about the saved file
        if not row.alias or not self.modified() and not any(
                ln.key in ("proxyjump", "proxycommand") for d in [self.main] + [s.doc for s in self.sources] for ln in d.lines):
            return False  # it's quick, but not free
        try:
            ring = next((h for h in self.effective(row.alias, saved=True).hops if h.circle), None)
        except (NotChecked, Rejected, ValueError):
            return False
        if ring:
            self.message(goes_around(ring), bad=True)
        return bool(ring)

    def bad_name(self, row: Row) -> bool:
        """Whether ssh won't even try because of the host's name, said on screen."""
        if not row.alias or not refuses_name(row.alias):
            return False
        self.message(name_refused(row.alias), bad=True)
        return True

    def explain_failure(self, row: Row) -> None:
        """Say why ssh couldn't connect to a host, and lead to what fixes it.

        Asks first, since finding out takes another connection.
        """
        if not row.alias:
            return
        text = [SSHCFG_DOESNT_SEE_WHAT_SSH.format(alias=row.alias),
                IT_CANT_ASK_FOR_PASSWORDS]
        if self.setting_of(row, "proxycommand"):
            text.append(YOUR_PROXY_COMMAND_RUNS_AGAIN)
        if self.confirm(FIND_OUT, [*text], {"y": CONNECT_ONCE_MORE, "c": CANCEL}) != "y":
            return
        if self.in_a_circle(row):
            return
        failure = self.probe(row.alias)
        if failure and failure.kind == "works":
            with suppress(NotChecked, Rejected, ValueError, OSError):
                found = self.effective(row.alias, saved=True)
                for name in [h.name for h in found.hops] + [row.alias]:
                    values = self.effective(name, saved=True).values
                    trouble = socket_trouble(values)
                    if trouble:
                        failure.host, failure.socket, failure.no_start = name, trouble, socket_too_long(values)
                        break
        if failure:
            self.show_failure(failure)

    def probe(self, alias: str) -> Failure | None:
        """Connect in the background to see what goes wrong. None if they stopped it or it couldn't start.

        No terminal and no askpass, so nothing on the way can ask them anything.
        """
        fork = False
        # it ends up in a shell command without quotes, ssh does that for jump hosts
        folder = tempfile.gettempdir()
        folder = folder if re.fullmatch(r"[\w/.+-]+", folder) else "/tmp"
        env = {k: v for k, v in os.environ.items() if k not in ("SSH_ASKPASS", "DISPLAY", "WAYLAND_DISPLAY")}
        env["SSH_ASKPASS_REQUIRE"] = "never"
        scratch = ""
        ssh: subprocess.Popen[bytes] | None = None
        try:
            # what's on disk, that's what failed
            stores = {id(d): s for s, d in self.open_files()}
            for doc in [self.main] + [s.doc for s in self.sources]:
                with suppress(OSError):  # gone, then what we have is all there is
                    doc = Document.from_bytes(stores[id(doc)].live()) if id(doc) in stores else doc
                fork = fork or any(ln.key == "forkafterauthentication" for ln in doc.lines)
            data = probe_config(self.store.live(), None if self.config_arg else system_config(), fork)
            scratch = scratch_dir(where=folder)
            path = os.path.join(scratch, "config")
            with open(path, "xb") as f:
                f.write(data)
            # its own log, or a server's welcome text could pass for it
            ssh = subprocess.Popen(["ssh", "-v", "-N", "-T", "-F", path, "-E", path + ".log", "--", alias],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env,
                                   start_new_session=True)
            own, around, late = self.listen(ssh, alias, path + ".log")
            key_name = ""
            if own and "hostkeyalias" in own:
                with suppress(NotChecked):
                    key_name = _read_g(_ssh_g(["-F", path, "--", alias]).stdout).get("hostkeyalias", [""])[0]
        except (OSError, ValueError) as e:  # ValueError is a NUL in the alias
            self.message(CANT_FIND_OUT.format(strerror=e.strerror if isinstance(e, OSError) else e))
            return None
        finally:
            if ssh:
                self.stop_probe(ssh)
            if scratch:
                shutil.rmtree(scratch, ignore_errors=True)
        return None if own is None else read_failure(own, alias, path, late, around, key_name)

    def listen(self, ssh: subprocess.Popen[bytes], alias: str, log: str) -> tuple[str | None, str, bool]:
        """What ssh says until it ends, gets in or takes too long, which is what the last value says.

        First what it wrote in its log, None if they pressed Esc. Then everything else, see read_failure().
        """
        assert ssh.stderr  # we asked for it
        pipe, heard, start = ssh.stderr.fileno(), b"", time.monotonic()
        with self.layer() as layer:
            def draw() -> None:
                """The box to look at meanwhile."""
                y, x, _, width = self.box(ASKING_SSH_ABOUT.format(alias=alias), 1, 48, ESC_STOP, near=False)
                self.put(y, UP_TO_HALF_MINUTE_LONGER, 0, x, width)
            layer.paint = draw
            while True:
                if self.full:
                    self.scr.clear()
                    self.full = False
                self.scr.erase()
                if self.roomy():
                    for each in list(self.layers):
                        each.paint()
                else:
                    self.put(0, SMALL)
                self.cursor(0)
                self.scr.refresh()
                ready = select.select([pipe, 0], [], [], 0.5)[0]
                if 0 in ready and self.ask() == ESC:
                    return None, "", False
                got = os.read(pipe, 65536) if pipe in ready else b""
                heard = (heard + got)[:PROBE_MAX]
                around = heard.decode("utf-8", "replace").replace("\r\n", "\n")  # any other counts, see log_size()
                own = ""
                with suppress(OSError), open(log, "rb") as f:
                    own = f.read(PROBE_MAX).decode("utf-8", "replace").replace("\r\n", "\n")
                # something it started can hold the pipe open, so don't count on the end of it
                over = not got and (pipe in ready or ssh.poll() is not None)
                if over or logged_in(own) or max(len(heard), len(own)) >= PROBE_MAX:
                    return own, around, False
                if time.monotonic() - start > PROBE_WAIT * (1 + min(8, len(jump_stops(own, around)))):
                    return own, around, True

    @staticmethod
    def stop_probe(ssh: subprocess.Popen[bytes]) -> None:
        """End it, along with the proxies and jumps it started."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with suppress(OSError):  # all gone
                os.killpg(ssh.pid, sig)
            with suppress(subprocess.TimeoutExpired):
                ssh.wait(1)
        if ssh.stderr:
            ssh.stderr.close()

    def show_failure(self, f: Failure) -> None:
        """The screen with the reason and what to try. Enter goes to the setting, or does what the row says."""
        algorithm = old_algorithm(f.option, f.offer) if f.kind == "algorithms" else ""
        at, floor = 0, len(self.undos)
        ceiling = self.redos, len(self.redos)
        with self.layer():
            while True:
                self.floor = floor  # forms move it
                row = next((r for r in self.rows if r.alias == f.host), None)
                title, why, tries = advise(f, lambda key: self.setting_of(row, key), algorithm)
                # follow_advice() only opens the form for these
                tries = [t._replace(help=THIS_NEEDS_BUT_LIST.format(add=t.add)) if t.add and row and (
                    self.locked(row.doc) or not allow_too(self.setting_of(row, t.key), t.add)) else t for t in tries]
                h, w = self.scr.getmaxyx()
                text = [part for line in why for part in wrap(line, max(20, w - 5))]
                rows = max(len(wrap(t.help, max(20, w - 3))) for t in tries)
                # title, rule, help and footer, and at least a few rows to pick from
                fits = len(text) + 1 <= h - 5 - rows - min(4, len(tries) + 1)
                if not fits:
                    tries.insert(0, Try(WHAT_IT_MEANS, " ".join(why)))
                items = []
                rows_of = [next((r for r in self.rows if r.alias == t.on), None) if t.on else row for t in tries]
                for t, r in zip(tries, rows_of):
                    now = self.setting_of(r, t.key) if t.key else ""
                    value = [(now or NOT_SET_2, curses.A_BOLD if now else self.dim)] if t.key and r else []
                    caption = FIELD[t.key].name if t.key in FIELD else t.label if t.key else ""
                    items.append(Item([(pad(t.label, LABEL - 1) + " " if value else t.label, 0), *value], WHAT_TO_TRY,
                                      caption, t.help))

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The reason above the list, or just its title if there's no room."""
                    y, height = self.frame(WHY_IT_DIDNT_CONNECT.format(target=tilde(self.store.target), target2=f.target),
                                           self.footer("failure"), "", item.caption if item else "",
                                           item.help if item else "", rows)
                    self.put(1, title, self.bad, 1)
                    if fits:
                        for i, line in enumerate(text):
                            self.put(y + i, line, 0, 3)
                        y, height = y + len(text) + 1, height - len(text) - 1
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, key = self.menu(items, paint, at)
                if key == ESC:
                    return
                if key == "s":
                    self.save()
                elif key in UNDO:
                    self.undo(floor)
                elif key == REDO:
                    self.redo(ceiling)
                elif key == "?":
                    self.show_help("failure")
                elif key in ENTER or key == " ":
                    self.follow_advice(f, tries[at], rows_of[at])

    def setting_of(self, row: Row | None, key: str) -> str:
        """What the config sets for a host, its defaults included. Empty if nothing does."""
        if not row:
            return ""
        own = get_values(row.block, key)
        blocks = self.near(row.doc, row.block, row.alias)
        return ", ".join(own or inherited(row.doc, row.block, key, row.alias, blocks)[0])

    def follow_advice(self, f: Failure, t: Try, row: Row | None) -> None:
        """Enter on one of the things to try. row is the host it's about, None if that isn't in the list."""
        if t.forget:
            self.forget_host_key(f, self.setting_of(row, "stricthostkeychecking"))
        elif t.install and row:
            self.install_key(row)
        elif not t.key and not t.install:
            self.confirm(t.label, [t.help], {"c": CLOSE})
        elif not row:
            self.message(ISNT_IN_YOUR_LIST.format(host=t.on or f.host))
        elif t.add and not self.locked(row.doc):
            name = FIELD[t.key].name if t.key in FIELD else f.option
            value = allow_too(self.setting_of(row, t.key), t.add)
            if not value:  # a list that takes away or reorders
                self.open_setting(row, t.key)
            elif self.confirm(ALLOW_FOR.format(add=t.add, host=f.host), [f"{name} {value}", "", t.help],
                              {"y": ADD_IT, "c": CANCEL}) == "y" and \
                    self.set_on(row, {name: [value]}) and not self.note:
                self.message(ADDED_TO_S_SAVES.format(host=f.host), good=True)
        else:
            self.open_setting(row, t.key)

    def open_setting(self, row: Row, key: str) -> None:
        """Open a host's form at one setting. key is lowercase."""
        field = FIELD.get(key) if key not in self.hidden else None
        head = field.group if field else OTHER_OPTIONS
        label = field.label if field else next((ln.keyword for ln in row.block.options if ln.key == key), key)
        # the form opens at the last setting changed, so borrow that
        old, self.changed = self.changed, (head, pad(label, LABEL - 1) + " ")
        ours = self.changed
        self.open_row(row)
        if self.changed is ours:
            self.changed = old

    def forget_host_key(self, f: Failure, strict: str = "") -> None:
        """Let ssh-keygen drop the key ssh remembers for a host, after showing exactly what goes.

        strict is the host's StrictHostKeyChecking, "" if it's not set.
        """
        if not f.known:
            self.message(SSHCFG_CANT_TELL_WHICH_ENTRY)
            return
        path, _, name = f.known
        real = os.path.realpath(path)  # ssh-keygen would swap a symlink for a plain file
        try:
            root_check(path)
            if os.stat(real).st_uid != os.getuid():
                self.message(ISNT_YOURS_SO_ITS_OWNER.format(path=tilde(path)))
                return
            lines = host_key_lines(name, real)
            with open(real, errors="replace") as file:
                raw = file.read().split("\n")
        except (OSError, subprocess.TimeoutExpired) as e:
            reason = e.strerror if isinstance(e, OSError) else IT_TAKES_TOO_LONG
            self.message(CANT_LOOK_INTO.format(path=tilde(path), reason=reason))
            return
        if not lines:
            self.message(NOTHING_TO_REMOVE_HAS.format(path=tilde(path), name=name))
            return
        others = [n for i, _ in lines if i <= len(raw) for n in (raw[i - 1].split() or [""])[0].split(",")
                  if n.lower() != name.lower() and not n.startswith("|")]
        kept = f"{tilde(real)}.old"
        text: list[Text] = [IF_YOU_DONT_KNOW, "",
                            SERVERS_KEY_NOW.format(fingerprint=f.fingerprint or UNKNOWN_WORD), "",
                            WHAT_GOES_FROM_SAVED.format(path=tilde(path), name=name),
                            *[LINE_LINE_TEXT.format(line=n, text=key) for n, key in lines], ""]
        if others:
            text += [THOSE_LINES_ARE_ALSO.format(others=_some(others)), ""]
        asks = after_forgetting(strict)
        if not asks.endswith("asks."):
            text += [[(asks, self.warn)], ""]
        text.append(FILE_AS_IT_IS_NOW.format(kept=kept) +
                    (REPLACING_ONE_THATS_THERE if os.path.lexists(real + ".old") else "."))
        if self.confirm(FORGET_OLD_KEY_OF.format(host=f.host), text, {"f": FORGET_IT, "c": CANCEL}) != "f":
            return
        error = ""
        try:
            run = subprocess.run(["ssh-keygen", "-R", name, "-f", real], stdin=subprocess.DEVNULL, capture_output=True,
                                 text=True, errors="replace", timeout=SSH_TIMEOUT)
            still = bool(run.returncode)
            with suppress(OSError, subprocess.TimeoutExpired):  # it said it did, that has to do then
                still = still or bool(host_key_lines(name, real))
            if still:
                error = (run.stderr.strip().splitlines() or [SSH_KEYGEN_DIDNT_REMOVE])[-1]
        except (OSError, subprocess.TimeoutExpired) as e:
            error = (e.strerror or "") if isinstance(e, OSError) else SSH_KEYGEN_TAKES_TOO_LONG
        if error:
            self.message(OLD_KEY_IS_STILL_THERE.format(error=error))
            return
        more = []
        with suppress(NotChecked, Rejected, ValueError, OSError, subprocess.TimeoutExpired):
            values = self.effective(f.host, saved=True).values
            files = [os.path.realpath(os.path.expanduser(p)) for k in ("userknownhostsfile", "globalknownhostsfile")
                     for v in values.get(k, []) for p in v.split()]
            for p in dict.fromkeys(files):
                with suppress(OSError):  # it may not be ours to read, and the next one is
                    more += [p] if p != real and os.path.isfile(p) and host_key_lines(name, p) else []
        if more:
            self.message(FORGOTTEN_THERE_BUT_HAS_KEY.format(more=_some([tilde(p) for p in more]), name=name))
        else:
            self.message(FORGOTTEN_ASKS.format(asks=asks) + (
                ONLY_TYPE_YES.format(fingerprint=f.fingerprint or RIGHT_ONE) if asks.endswith("asks.") else
                IT_SHOULD_BE.format(fingerprint=f.fingerprint) if f.fingerprint else ""), good=True)

    # host list

    def finder(self) -> Finder:
        """The Finder for the current rows, a new one after an edit."""
        if not self.found or self.found.rows is not self.rows:
            self.found = Finder(self.rows, self.reading())
        return self.found

    def visible(self) -> list[Row]:
        """The rows that match the filter, best match first, or in the picked order if it has no plain words."""
        finder = self.finder()
        rows = finder.ordered(self.recent.order, self.recent.hosts) if self.recent else self.rows
        words = finder.words(self.filter)
        if not words:
            return rows
        ranked = [(r, rank) for r in rows for rank in [finder.rank(r, words)] if rank is not None]
        # can't connect to the shared ones, so they never go on top. Without plain words the ranks are all empty
        return [r for r, _ in sorted(ranked, key=lambda x: (not x[0].alias, x[1]))]

    def heads(self, rows: list[Row]) -> list[str]:
        """The section title for each row. A ranked list only has Shared settings, others would be all over it."""
        if any(not term for term, _ in self.finder().words(self.filter)):
            return ["" if r.alias else SHARED for r in rows]
        assert self.recent
        used = self.recent.hosts if self.recent.order == "recent" else {}
        rest = OTHER_HOSTS if any(r.alias in used for r in rows) else ""
        out: list[str] = []
        for r in rows:
            # below the end of a group it has to say so, or it would pass for part of it
            after = NO_GROUP if out and out[-1] else ""
            out.append(RECENTLY_USED if r.alias in used else self.section(r) or rest or after)
        return out

    def usage(self, row: Row) -> str:
        """When and how often they connected to it, to go after its caption. Empty if never or history is off."""
        assert self.recent
        last, count = self.recent.hosts.get(row.alias, (0, 0)) \
            if self.recent.on and row.alias is not None else (0, 0)
        if not count:
            return ""
        when = ago(time.time() - last)
        return USED_WHEN.format(when=when) if count == 1 else USED_TIMES_LAST.format(count=count, when=when)

    def carry_history(self) -> None:
        """After a save: renamed hosts keep their history, deleted ones take it along."""
        if not self.recent:
            return
        docs = {id(d): d for _, d in self.open_files()}
        before = [Document(lines) for doc, lines in self.as_saved.items() if doc in docs]
        self.as_saved = {doc: list(d.lines) for doc, d in docs.items()}
        have = {r.alias for r in self.rows}
        now = {id(ln): b for d in docs.values() for b in d.blocks() for ln in b.options + [b.header] if ln}
        # a rename replaces the Host line, and that can be the only line there is
        for b in [b for d in docs.values() for b in d.blocks() if b.header]:
            first = b.header
            while first and id(first) in self.heirs:
                first = self.heirs[id(first)][0]
            if first:
                now.setdefault(id(first), b)
        self.heirs = {}
        names = {}
        for b in (b for d in before for b in d.blocks()):
            gone = [p for p in b.patterns if is_concrete(p) and p not in have]
            # lines never change, so one they share means it's the same block
            same = next((now[id(ln)] for ln in [b.header] + b.options if id(ln) in now), None) if gone else None
            new = [p for p in same.patterns if is_concrete(p) and p not in b.patterns] if same else []
            names.update({old: new[i] if i < len(new) else None for i, old in enumerate(gone)})
        self.recent.move(names)

    def pick_order(self) -> None:
        """What o does: the order of the list, and the history behind it."""
        history = self.recent
        assert history
        orders = [("file", AS_IN_FILE), ("name", BY_NAME_2)] + [("recent", RECENTLY_USED_FIRST)] * history.on
        other = [("clear", FORGET_RECENT_HOSTS)] * any(history.all_hosts(history.raw).values()) + \
            ([("off", TURN_HISTORY_OFF)] if history.on else [("on", TURN_HISTORY)])
        keep = SSHCFG_KEEPS_WHICH_HOSTS.format(path=tilde(history.path)) if history.on else \
            HISTORY_IS_OFF_SO_SSHCFG
        picked = self.choose(ORDER, [label for _, label in orders + other],
                             [o for o, _ in orders].index(history.order), ORDER, keep)
        if picked is None:
            return
        what = (orders + other)[picked][0]
        if what in ("clear", "off", "on"):
            self.switch_history(what)
        else:
            self.sort_by(what)

    def sort_by(self, order: str) -> None:
        """Change the order of the list, and say so."""
        assert self.recent
        self.settled({"file": SORTED_AS_IN_FILE, "name": SORTED_BY_NAME,
                      "recent": RECENTLY_USED_HOSTS_GO_FIRST if self.recent.hosts else
                      NOTHING_USED_YET_HOSTS}[order], self.recent.sort(order))

    def switch_history(self, what: str) -> None:
        """Turn the history on or off, or clear it. Asks before anything gets lost."""
        assert self.recent
        if what != "on":
            title = FORGET_RECENT_HOSTS_2 if what == "clear" else TURN_HISTORY_OFF_2
            lines: list[Text] = [FORGETS_WHEN_AND_HOW_OFTEN]
            yes = FORGET_THEM if what == "clear" else TURN_OFF
            if self.confirm(title, lines, {"y": yes, "n": CANCEL}) == "n":
                return
        if what == "clear":
            self.settled(FORGOT_THEM, self.recent.clear(), self.recent.path)
        else:
            error, kept = self.recent.turn(what == "on")
            path = tilde(self.recent.path)
            self.settled(HISTORY_IS_ON_HOSTS if what == "on" else
                         HISTORY_IS_OFF.format(path=path, kept=kept) if kept else
                         HISTORY_IS_OFF_AND_FORGOTTEN, error, good=not kept)

    def settled(self, done: str, error: str, path: str = "", good: bool = True) -> None:
        """Say what a change to our own settings did, and if it won't last. path is the file, if it isn't the settings.

        good: nothing else went wrong.
        """
        assert self.recent
        if error:
            self.message(BUT_ONLY_UNTIL_YOU_QUIT.format(done=done, path=tilde(path or self.recent.settings.path), error=error))
        else:
            self.message(done, good=good)

    def show_settings(self) -> None:
        """What a comma opens: the settings of sshcfg itself."""
        assert self.recent
        history, own = self.recent, self.recent.settings
        clicks = {"connect": CONNECTS, "edit": OPENS_ITS_SETTINGS, "select": ONLY_SELECTS}
        orders = {"file": AS_IN_FILE_2, "name": BY_NAME, "recent": RECENTLY_USED_FIRST_2}
        at = 0
        with self.layer():
            while True:
                def switch(key: str) -> Text:
                    """Yes or no, like in the forms."""
                    return [(YES if own.get(key) else NO, curses.A_BOLD)]
                rows: list[tuple[str, str, Text, str]] = [
                    ("mouse", MOUSE, switch("mouse"),
                     CLICK_TO_SELECT_DOUBLE_CLICK),
                    ("double_click", DOUBLE_CLICK_ON_HOST, [(clicks[str(own.get("double_click"))], curses.A_BOLD)],
                     WHAT_IT_DOES_IN_HOST),
                    ("wheel", WHEEL_SCROLLS, switch("wheel"), WHETHER_WHEEL_MOVES_THROUGH),
                    ("order", ORDER_OF_LIST, [(orders[history.order], curses.A_BOLD)],
                     HOW_HOST_LIST_IS_SORTED),
                    ("history", REMEMBER_RECENT_HOSTS, [(YES if history.on else NO, curses.A_BOLD)],
                     WHICH_HOSTS_YOU_CONNECT.format(path=tilde(history.path)))]
                items = [Item([(pad(label, LABEL - 1) + " ", 0), *([(value, 0)] if isinstance(value, str) else value)], "", label, help,
                              tail=[(OFF_FOR_NOW, self.warn), (Detail(BY_NO_MOUSE), self.warn)] if key == "mouse" and self.no_mouse else "")
                         for key, label, value, help in rows]

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list."""
                    y, height = self.frame(SETTINGS_OF_SSHCFG_ITSELF, ENTER_CHANGE_ESC_BACK + HELP, SAVED_IN.format(path=tilde(own.path)),
                                           item.caption if item else "", item.help if item else "", 3)
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, pressed = self.menu(items, paint, at)
                if pressed == ESC:
                    return
                if pressed == "?":
                    self.show_help("settings")
                if pressed not in ENTER and pressed != " ":
                    continue
                key = rows[at][0]
                if key == "history":
                    self.switch_history("off" if history.on else "on")
                elif key in ("mouse", "wheel"):
                    on = not own.get(key) or key == "mouse" and self.no_mouse
                    self.no_mouse = self.no_mouse and key != "mouse"
                    self.settled(MOUSE_WHEEL_IS_ON_OFF.format(the_mouse_the_wheel=MOUSE_2 if key == 'mouse' else WHEEL, on_off=ON_WORD if on else OFF), own.set(key, on))
                    self.reports(True)
                else:
                    names = clicks if key == "double_click" else {k: v for k, v in orders.items() if k != "recent" or history.on}
                    now = str(own.get(key)) if key == "double_click" else history.order
                    picked = self.choose(rows[at][1], [v[0].upper() + v[1:] for v in names.values()], list(names).index(now), rows[at][1], rows[at][3])
                    if picked is None:
                        continue
                    if key == "order":
                        self.sort_by(list(names)[picked])
                    else:
                        self.settled(DOUBLE_CLICK_ON_HOST_NOW.format(values=list(names.values())[picked]), own.set(key, list(names)[picked]))

    def section(self, row: Row) -> str:
        """The title a row goes under when nothing is ranked: its group or file. Empty for the config's own hosts
        outside any group."""
        if not row.source:
            return row.group if row.alias else SHARED
        return (FROM_WHEN.format(when=tilde(row.source)) + f", {row.group}" * bool(row.group) if row.alias else
                WHERE_IN_FILE.format(where=SHARED, file=tilde(row.source))) + \
            READ_ONLY_PART * bool(self.locked(row.doc))

    def preview(self, row: Row) -> list[Text]:
        """The bottom of the host list: note, settings, a jump host from elsewhere. At most PREVIEW lines.

        If that leaves room, also the user and key it gets from elsewhere, the columns only have its own.
        """
        options, extra, note = row.block.options, [], self.note_preview(row)
        blocks = self.near(row.doc, row.block, row.alias)
        if row.alias and not get_values(row.block, "proxyjump"):
            via, where = inherited(row.doc, row.block, "proxyjump", row.alias, blocks)
            if via:
                extra = [[(PROXYJUMP_FROM.format(via=via[0], where=where), self.dim)]]
        room = PREVIEW - len(extra) - len(note)
        lines = []
        for ln in options[:room]:
            winner = None
            if not adds_up(ln.key):
                first = next(o for o in options if o.key == ln.key)
                winner = find_shadow(row.doc, row.block, ln.key, row.alias, blocks)
                winner = winner or (first if first is not ln else None)
            lines.append([(ln.keyword + " ", self.dim), (ln.value, 0), *self.ignored(winner, row.doc)])
        if len(options) > room:
            lines[-1] = [(MORE_PRESS_E_TO_SEE.format(options=len(options) - room + 1), self.dim)]
        for key in ("user", "identityfile") if row.alias else ():
            if len(options) < room and not get_values(row.block, key):
                got, where = inherited(row.doc, row.block, key, row.alias, blocks)
                extra += [[(NAME_GOT.format(name=FIELD[key].name, got=', '.join(got), where=where), self.dim)]] * bool(got)
                room -= bool(got)
        return note + (lines + extra or [[(NOTHING_SET, self.dim)]])

    def run(self, find: str = "") -> None:
        """find is a filter to start with. A host with exactly that alias gets selected, never connected to."""
        self.filter = find or self.filter
        self.focus = next((r for r in self.rows if find and r.alias == find), None)
        self.reports(True)
        try:
            with self.layer():
                self.host_list()
        finally:
            self.reports(False)
            self.kept = any([store.leave() for store in self.stores.values()])
            if self.session and not self.kept:
                self.session.note({})

    def host_list(self) -> None:
        """The main screen. Returns when they quit."""
        assert self.recent
        row: Row | None
        selected, typing, was = 0, bool(self.filter), None  # was: the row they were on before filtering
        key: Press = ""
        seen: set[tuple[str, str | None]] = set()  # what was on screen last
        while True:
            rows = self.visible()
            if self.focus and rows and key not in (*UNDO, REDO) and (self.focus.label, self.focus.source) in seen and \
                    not any(r is self.focus for r in rows):
                # an edit took it out of the filter, and they may be going through the others
                if not self.note:
                    self.message(DOESNT_MATCH_FILTER_ANYMORE.format(label=self.focus.label))
                self.focus = None
            if self.focus:
                if not any(r is self.focus for r in rows):  # it's new, or came back
                    self.filter = ""
                    rows = self.visible()
                selected = next(i for i, r in enumerate(rows) if r is self.focus)
            seen = {(r.label, r.source) for r in rows}
            names = (ALIAS, ADDRESS, USER, KEY)
            finder, heads = self.finder(), self.heads(rows)
            words = finder.words(self.filter)
            widths, lines = finder.layout(names, self.scr.getmaxyx()[1] - 6)
            marked, items = self.marked(), []
            # looked up now, an edit can replace the lines while we're still painted under a popup
            docs = [self.main] + [s.doc for s in self.sources]
            linenos = {id(ln): n for d in docs for n, ln in enumerate(d.lines, 1)}
            captions = [NAME_LINE_LINENO.format(name=r.label, lineno=linenos[id(r.block.header)]) +
                        (OF_PATH.format(path=tilde(r.source)) + READ_ONLY_PART * bool(self.locked(r.doc)) if r.source and head != self.section(r) else "") +
                        (R_SHOWS_WHO_USES if not r.alias and r.block.kind == "host" and not marked else "")
                        for r, head in zip(rows, heads)]
            # underlined, bold alone hardly shows on some terminals
            mark = self.accent | curses.A_UNDERLINE
            for row, head in zip(rows, heads):
                text, on = finder.marked(row, lines[id(row)], widths, words, mark), self.is_marked(row)
                if on:
                    parts = [(text, 0)] if isinstance(text, str) else text
                    text = [(part, attr | curses.A_BOLD) for part, attr in parts]
                items.append(Item(text, head, mark="*" * on))
            order = SORTED_BY_NAME_2 if self.recent.order == "name" else ""  # recent has a section title
            changed = self.undos or self.modified()
            footer = self.footer("filter") if typing else self.footer("marked" if marked else "list", when=(
                "filtered" if self.filter else "unfiltered", *["changed"] * bool(changed)))
            if not self.rows and not typing:
                footer = "  ".join(h for h in footer.split("  ") if h.split(" ")[0] not in (
                    "Enter", "e", "c", "d", "y", "w", "t", "m", "v", "/", "Space", "r", "o"))
            empty = NOTHING_MATCHES if self.filter else NO_HOSTS_YET_ADDS
            # one line for both, the problems matter more
            above = "" if typing or self.filter or marked else "  ".join(filter(None, (self.problem_count(), order)))
            previews: dict[int, list[Text]] = {}  # same reason, and only for rows they get to
            room = min(PREVIEW if self.scr.getmaxyx()[0] >= 20 else 2, max((len(r.block.options) + finder.gets_up_to * bool(r.alias) + min(len(r.note), NOTE_ROWS)
                                     for r in self.rows), default=0))

            def paint(item: Item | None) -> tuple[int, int, int, int]:
                """The screen around the list, with a preview of the selected host at the bottom."""
                i = next((i for i, x in enumerate(items) if x is item), None)
                if i is not None and i not in previews:
                    previews[i] = self.preview(rows[i])
                y, height = self.frame(tilde(self.store.target), footer, above,
                                       captions[i] + self.usage(rows[i]) if i is not None else "",
                                       previews[i] if i is not None else "", room)
                x = self.put(1, self.count_text(marked, rows), self.accent, 1)
                if typing or self.filter:
                    x = self.put(1, FILTER, self.accent, x)
                    x = self.put(1, cut_start(self.filter, self.scr.getmaxyx()[1] - x - 2), 0, x)
                    if typing:
                        self.caret = 1, x
                        if not self.filter:
                            self.put(1, NAME_OR_VIA_BASTION +
                                     GROUP_PROD * any(r.group for r in self.rows), self.dim, x)
                if item:
                    self.put(y, finder.line(names, widths), self.dim, 3)
                else:
                    self.put(y + 1, empty, 0, 3)
                return y + 1, 1, height - 1, self.scr.getmaxyx()[1] - 2

            shown, self.focus = self.rows, None
            selected, key = self.menu(items, paint, selected, typing)
            row = rows[selected] if rows else None
            if self.rows is not shown:  # ctrl-c tried to save, and that read them again
                self.focus = self.focus or (row and self.follow(row, shown))
                # follow() can settle for whatever took its place, that's not what they pressed the key for
                if self.held and row and (not self.focus or (self.focus.label, self.focus.source) != (row.label, row.source)):
                    self.held = None
                    self.message(CANT_READ_SO_ITS_HOSTS.format(unread=tilde(self.unread[0])) if self.unread
                                 else CHANGED_ON_DISK_SO.format(source=tilde(row.source or self.config.target)))
                continue
            self.focus = row
            if key in ENTER and self.doubled and row and self.setting("double_click") != "connect":
                typing = False
                if self.setting("double_click") == "edit":
                    self.open_row(row)
            elif key in ENTER:
                typing = False
                if row:
                    self.connect(row)
                else:
                    self.message(NOTHING_MATCHES_FILTER_ESC if self.filter else NO_HOSTS_YET_ADDS_ONE)
            elif key == ESC and marked and not typing:
                self.unmark(marked)
            elif key == ESC:
                self.filter, typing = "", False
                if not row and was:  # nothing matched, so back to where they were
                    self.focus = self.follow(was, self.rows)
            elif typing:
                if key == "\t":
                    typing = False
                elif self.typed(self.filter, key) != self.filter:
                    self.filter, self.focus, selected = self.typed(self.filter, key), None, 0
            elif key == "/":
                self.filter, typing, was = "", True, row or was
            elif key == "?":
                self.show_help("list", "filter", "marked")
            elif key == " " and row:
                if self.toggle_mark(row):
                    self.focus = rows[min(selected + 1, len(rows) - 1)]
            elif key == "*":
                self.mark_all(rows)
            elif not row and isinstance(key, str) and key in tuple("ecdyw") and not self.marked():
                self.message(NOTHING_MATCHES_FILTER_ESC if self.filter else NO_HOSTS_YET_ADDS_ONE)
            elif isinstance(key, str) and self.command(key, row):
                return

    def command(self, key: str, row: Row | None) -> bool:
        """Act on a key in the host list. row is the highlighted one.

        Returns True to leave the program.
        """
        if key == "q":
            return self.quit()
        if key == "s":
            self.save()
        elif key in UNDO:
            self.undo()
        elif key == REDO:
            self.redo()
        elif key == "h":
            self.show_changes()
        elif key == "c" and row:
            self.in_file(row.doc, partial(self.copy, row))
        elif key == "a":
            self.in_file(self.home_of_new(row), self.add)
        elif key == "v":
            self.view(row and row.alias, row and row.block)
        elif key == "y" and row:
            self.install_key(row)
        elif key == "i":
            self.add_from_history()
        elif key == "K":  # a small one moves up
            self.show_keys()
        elif key == "g":
            self.edit_block(self.doc, None, None)
        elif key in ("d", "e") and len(self.marked()) > 1:
            self.with_marked(self.edit_marked if key == "e" else lambda: self.delete_marked(row))
        elif key == "m" and self.marked():
            self.with_marked(lambda: self.move_hosts(self.marked()))
        elif key == "m":
            self.in_file(row.doc if row else self.doc, lambda: self.move_hosts([row] if row else []))
        elif key == "p":
            self.show_problems()
            self.close_idle()
        elif key == "e" and row:
            to = next(iter(self.marked()), row)
            if not any(r is to for r in self.visible()):
                if self.confirm(EDIT_PATH.format(path=to.label), [IS_ONE_YOU_MARKED_FILTER.format(label=to.label)],
                                {"y": EDIT_IT, "n": CANCEL}) == "n":
                    return False
            else:
                self.focus = to
            self.open_row(to)
        elif key == "d" and row:
            row = next(iter(self.marked()), row)
            self.in_file(row.doc, partial(self.delete, row))
        elif key == "o":
            self.pick_order()
        elif key == ",":
            self.show_settings()
        elif key == "r" and self.marked():
            self.with_marked(self.share_marked)
        elif key == "r":
            self.in_file(row.doc if row and not row.alias else self.doc, lambda: self.share_row(row))
        elif key == "b":
            self.pick_backups(row)
        elif key == "t":
            self.test_hosts(self.marked() or ([row] if row else []))
        elif key == "w" and row:
            self.connect_ways(row)
        return False

    def connect(self, row: Row) -> bool:
        """Hand the terminal to ssh and come back when it's done. Offers to save first, ssh only sees the file.

        False if ssh never ran.
        """
        if not row.alias:
            hint = "" if row.block.kind == "match" else PRESS_E_TO_EDIT
            self.message(CANT_CONNECT_IT_ISNT_SINGLE.format(label=row.label, hint=hint))
            return False
        ready = self.saved_for_ssh(row, "connect")
        if not ready or not ready.alias:
            return False
        row = ready
        if self.bad_name(row) or self.in_a_circle(row):
            return False
        assert self.recent and row.alias
        self.recent.used(row.alias)  # now, a session can last for days
        explain, patience = False, self.may_flash(row.alias)
        try:
            with self.outside() as hit:
                start = time.monotonic()
                status = run_here(ssh_command(row.alias, self.config_arg))
                if status == 255 and hit and self.only_forwards(row.alias):
                    pass  # that's how those end
                elif status == 255:  # ssh's own failure, not the remote command's
                    explain = self.any_key(PRESS_ANY_KEY_TO_GO_BACK) == "w"
                elif status not in (-signal.SIGINT, 128 + signal.SIGINT) and time.monotonic() - start < patience:
                    self.any_key(SSH_IS_DONE_PRESS_ANY)
        except OSError as e:
            self.message(CANT_RUN_SSH.format(strerror=e.strerror))
            return False
        if explain:
            self.explain_failure(row)
        return True

    def as_run(self, alias: str, *keys: str) -> dict[str, list[str]]:
        """The first word of each of these settings, as the ssh that connects to alias has them.

        That one reads the saved file, and only ssh knows where a Match applies. So with unsaved edits or a Match
        that sets one of them, this asks ssh. Without, or if ssh won't say, it goes by the lines.
        """
        lines = [(origin.line, sure) for origin, sure in reach(self.main, self.sources, alias) if origin.line.key in keys]
        if self.modified() or not all(sure for _, sure in lines):
            with suppress(NotChecked, Rejected, ValueError):
                values = self.effective(alias, saved=True).values
                return {k: values[k][0].split()[:1] for k in keys if values.get(k)}
        return {line.key: split_args(line.value)[:1] for line, _ in reversed(lines)}

    def only_forwards(self, alias: str) -> bool:
        """Whether a host has Session type none, like ssh -N."""
        return [t.lower() for t in self.as_run(alias, "sessiontype").get("sessiontype", [])] == ["none"]

    def may_flash(self, alias: str) -> int:
        """A session shorter than this many seconds likely said something and hung up. Going back would wipe that.

        More for a git server or a remote command, there could be a passphrase to type first.
        """
        got = self.as_run(alias, "user", "remotecommand")
        return 60 if got.get("user") == ["git"] or got.get("remotecommand", ["none"]) != ["none"] else 5

    @contextmanager
    def outside(self) -> Iterator[list[int]]:
        """Give the terminal to somebody else for as long as the with block runs. Gets a signal for every Ctrl-C."""
        self.scr.erase()
        self.scr.refresh()
        self.reports(False)  # first, it can't see what's waiting anymore after endwin()
        curses.endwin()
        hit: list[int] = []
        # a handler, not SIG_IGN: ssh would inherit that and shrug off ctrl-c
        old = signal.signal(signal.SIGINT, lambda signum, _: hit.append(signum))
        # a ctrl-z stops us along with ssh, and must leave the screen and the terminal's settings alone after fg
        stop = signal.signal(signal.SIGTSTP, signal.SIG_DFL)
        try:
            yield hit
        finally:
            signal.signal(signal.SIGTSTP, stop)
            signal.signal(signal.SIGINT, old)
            self.scr.refresh()
            self.reports(True)
            self.drain()
            self.full = True

    def suspend(self, *_: object) -> None:
        """Somebody sent us a SIGTSTP. curses has a handler of its own, but nobody could put that back after outside()."""
        self.reports(False)  # first, it can't see what's waiting anymore after endwin()
        curses.endwin()
        signal.signal(signal.SIGTSTP, signal.SIG_DFL)
        os.kill(os.getpid(), signal.SIGTSTP)  # returns once they're back
        signal.signal(signal.SIGTSTP, self.suspend)
        self.scr.refresh()
        self.reports(True)
        self.full = True

    @staticmethod
    def any_key(prompt: str) -> str:
        """Wait for a key while curses is off, so ssh's error stays up long enough to read.

        Returns it if it's a single plain one, "" for a paste or an arrow.
        """
        def surely(work: Callable[[], object]) -> None:
            """Both of these wait for a slow terminal, and resizing the window cuts that short."""
            while True:
                try:
                    work()
                    return
                except termios.error as e:
                    if e.args[0] != errno.EINTR:
                        raise
        saved = termios.tcgetattr(0)
        # the shell resets that when they come back from a ctrl-z
        back = signal.signal(signal.SIGCONT, lambda *_: surely(lambda: tty.setcbreak(0)))
        try:
            surely(lambda: tty.setcbreak(0))  # flushes input, so do it before asking
            print(prompt, end="", flush=True)
            key = os.read(0, 1)
            # curses isn't back yet to spot a paste, so wait for the rest of it
            while select.select([0], [], [], 0.1)[0] and os.read(0, 4096):
                key = b""
            return key.decode("ascii", "ignore")
        finally:
            signal.signal(signal.SIGCONT, signal.SIG_DFL if back is None else back)
            surely(lambda: termios.tcsetattr(0, termios.TCSADRAIN, saved))

    # installing a key

    def install_key(self, row: Row, key: str | None = None) -> bool:
        """Put a public key on row's server, so logging in needs no password. True if it's there now.

        key is the path of a private key, or its .pub. Without one it's the host's own, or they pick.
        Says what will happen before anything does, and offers to check it and to set the key for the host after.
        """
        if not row.alias:
            self.message(CANT_INSTALL_KEY_IT_ISNT.format(label=row.label))
            return False
        if not ssh_takes(row.alias):  # ssh-copy-id has no -- in front of it
            self.message(SSH_DOESNT_TAKE_AS_NAME.format(alias=row.alias))
            return False
        ready = self.saved_for_ssh(row)
        if not ready:
            return False
        alias, unchecked = row.alias, ""
        try:
            found = self.effective(alias, saved=True)
        except NotChecked as e:
            # ssh reads the config itself, so it still works. We just know less
            found, unchecked = None, str(e)
            if self.agreed is False or unchecked == NEEDS_CONSENT:
                unchecked = CONFIG_MAY_HAVE_COMMANDS
        except (Rejected, ValueError) as e:
            why = e.args[0].text if isinstance(e, Rejected) else str(e)
            self.message(SSH_CANT_USE.format(alias=alias, why=why), bad=True)
            return False
        ring = next((h for h in found.hops if h.circle), None) if found else None
        if ring:
            self.message(goes_around(ring), bad=True)
            return False
        values = found.values if found else {}
        own = self.keys_for(ready, found)
        path, other = key or (own[0] if len(own) == 1 else None), False
        while True:
            path = path or self.pick_install(alias, own, other)
            pick = path and self.public_half(path)
            if not pick:
                return False
            others = [k for k in own if os.path.realpath(k) != os.path.realpath(pick.path)]
            command, send, how = self.installer(alias, pick, values, others if found else None)
            answer = self.confirm(INSTALL_KEY.format(alias=alias), self.install_lines(alias, pick, found, how, unchecked),
                                  {"i": INSTALL_IT, "o": OTHER_KEY, "n": CANCEL})
            if answer == "n":
                return False
            if answer == "i":
                break
            path, other = None, True
        there = self.run_install(alias, pick, command, send)
        if there is None:
            return False
        if there and not send:  # ssh-copy-id found out by logging in with it
            said, good = ALREADY_HAD_AND_LOGGING.format(alias=alias, name=pick.name), True
        else:
            said, good = self.offer_check(alias, pick, values, there)
        self.offer_to_set(ready, pick, own if found else None, not self.names_keys(found), said, good)
        return True

    def saved_for_ssh(self, row: Row, then: str = GO_ON) -> Row | None:
        """Offer to save first, ssh only sees the file. The row as it is after that, None if they'd rather not.

        then is what comes after it, for the answers.
        """
        if not self.modified():
            return row
        try:
            disk = Document.from_bytes(self.config.live())
        except OSError:
            disk = Document([])
        there = host_rows(disk, load_includes(disk, os.path.join(ssh_home(), ".ssh"))[0])
        lines: list[Text] = [SSH_READS_SAVED_FILE]
        actions = {"y": SAVE_THEN.format(then=then), "n": THEN_ANYWAY.format(then=then), "c": CANCEL}
        if not any(r.alias == row.alias for r in there):
            lines.append(ISNT_IN_THERE_YET.format(alias=row.alias))
            del actions["n"]
        answer = self.confirm(SAVE_FIRST, lines, actions)
        shown = self.rows
        if answer == "c" or (answer == "y" and not self.save()):
            return None
        # saving can bring in somebody else's changes
        now = row if self.rows is shown else self.follow(row, shown)
        if not now:
            self.message(ISNT_IN_CONFIG_ANYMORE.format(alias=row.alias))
        return now

    @staticmethod
    def names_keys(found: Effective | None) -> bool:
        """Whether the config says which keys to use, even if that's none. If not, ssh goes through its standard names."""
        settings = [s for s in found.settings if s.key == "identityfile"] if found else []
        return bool(settings) and (settings[0].default is not None or settings[0].origin is not None)

    def keys_for(self, row: Row, found: Effective | None) -> list[str]:
        """Paths of the keys the config sets for a host, if they exist. ssh's standard names don't count."""
        if not found:
            paths: list[str | None] = [os.path.expanduser(v) for v in get_values(row.block, "identityfile")]
        else:
            if not self.names_keys(found):
                return []
            paths = [fill_tokens(s.value, found.name, found.values) for s in found.settings if s.key == "identityfile"]
        full = [os.path.expanduser(p) for p in paths if p and p.lower() != "none"]
        full = [p[:-4] if p.endswith(".pub") else p for p in full]
        return [p for p in dict.fromkeys(full) if os.path.isfile(p) or os.path.isfile(p + ".pub")]

    def pick_install(self, alias: str, own: list[str], other: bool = False) -> str | None:
        """Ask which key, the host's own first, or a path, or to make a new one. Doesn't ask if the only key there is
        isn't the host's, unless they want another one. None if they back out."""
        found = [k for k in find_keys(os.path.expanduser("~/.ssh")) if k.path not in own]
        if not own and len(found) == 1 and not other:
            return found[0].path
        rows = [(tilde(p), _key_info(p), USED_FOR.format(alias=alias)) for p in own]
        rows += [(k.name, k.info, "") for k in found]
        if not rows:
            self.message(YOU_HAVE_NO_KEY)
        # the fingerprint is long, and what it's used for matters more
        widths = column_widths([(name, info.split(" ")[0], used) for name, info, used in rows or [("", "", "")]],
                               self.scr.getmaxyx()[1] - 16)
        options = [(" " * GAP).join(pad(c, w) for c, w in zip((name, info.split(" ")[0], used), widths)).rstrip()
                   for name, info, used in rows]
        n = self.choose(WHICH_KEY, options + [ENTER_PATH_END, NEW_KEY_4], None, INSTALL_KEY_2,
                        ONLY_PUBLIC_HALF_GOES)
        if n is None:
            return None
        if n < len(rows):
            return own[n] if n < len(own) else found[n - len(own)].path
        if n > len(rows):
            made = self.new_key(alias, installing=True)
            return os.path.expanduser(made) if made else None
        path = self.prompt(PATH_TO_KEY, "~/.ssh/", INSTALL_KEY_2, PRIVATE_KEY_OR_ITS_PUB)
        return re.sub(r"^~/\.ssh/(?=[~/])", "", path) if path else None  # typed after the prefill

    def public_half(self, path: str) -> Installing | None:
        """The public half of a key, checked. Asks before working it out if there's no .pub. None if there's no way."""
        path = os.path.abspath(os.path.expanduser(path))
        path = path[:-4] if path.endswith(".pub") else path
        name, pub = os.path.basename(path), path + ".pub"
        try:
            own = public_of(path) if os.path.isfile(pub) else None
            if own and strangers(load_public(pub), own):
                if self.confirm(NAME_PUB_BELONGS.format(name=name), [
                        WITH_THAT_ON_SERVER_OTHER.format(name=name), "",
                        SSH_GOES_BY_PUB_TOO.format(name=name)],
                        {"r": SEND_RIGHT, "c": CANCEL}) == "c":
                    return None
                return Installing(name, path, parse_public_key(f"{own.text} {name}".encode()), False)
            if os.path.lexists(pub):
                return Installing(name, path, read_public_key(pub), True)
        except ValueError as e:
            self.message(MOVE_IT_AWAY_AND_PRESS.format(pub=tilde(pub), e=e), bad=True)
            return None
        except OSError as e:
            self.message(CANT_READ_PUB_STRERROR.format(pub=tilde(pub), strerror=e.strerror), bad=True)
            return None
        if not os.path.isfile(path):
            self.message(THERES_NO_KEY.format(path=tilde(path)))
            return None
        answer = self.confirm(HAS_NO_PUB_FILE.format(name=name), [
            THATS_PUBLIC_HALF_PART_SERVER, "", NEW_FILE_WOULD_BE.format(pub=tilde(pub))],
            {"w": WRITE_FILE, "o": ONLY_USE_IT_NOW, "c": CANCEL})
        if answer == "c":
            return None
        status, out = self.in_terminal(["ssh-keygen", "-y", "-f", path])
        try:
            if status:
                raise ValueError
            public = parse_public_key(out)
        except ValueError:
            if status is not None:  # or there's a message already
                self.message(SSH_KEYGEN_COULDNT_GET_PUBLIC.format(name=name))
            return None
        if answer == "w":
            made = False
            try:
                root_check(pub)
                # x, so it never replaces one that turned up meanwhile
                with open(pub, "x", encoding="utf-8", errors="surrogateescape",
                          opener=lambda name, flags: os.open(name, flags, 0o644)) as f:
                    made = True
                    os.fchmod(f.fileno(), 0o644)
                    f.write(public.line + "\n")
            except OSError as e:
                if made:
                    with suppress(OSError):
                        os.unlink(pub)  # half of one would only get in the way
                self.message(CANT_WRITE_YOU_CAN_STILL.format(pub=tilde(pub), strerror=e.strerror))
                answer = "o"
        return Installing(name, path, public, answer == "w")

    def installer(self, alias: str, pick: Installing, values: dict[str, list[str]],
                  others: list[str] | None) -> tuple[list[str], str, str]:
        """What to run, what to feed it and how to explain that. Nothing to feed means it's ssh-copy-id.

        values is what ssh -G says for alias. others are the host's other keys, None if we don't know them.
        """
        config = ["-F", self.config_arg] if self.config_arg else []
        extra = undisturbed(values) + allow_password(values)
        usage, pub = copy_id_usage(), pick.path + ".pub"
        if usage is None:
            why = SSH_COPY_ID_ISNT
        elif not usage:
            why = SSH_COPY_ID_DOESNT_RUN
        elif not re.search(r"-o\b", usage) or (config and not re.search(r"-F\b", usage)):
            why = YOUR_SSH_COPY_ID
        elif others is None:
            why = SSH_COPY_ID_COULD_MISTAKE
        elif others:
            why = SSH_COPY_ID_COULD_MISTAKE_FOR.format(others=os.path.basename(others[0]), alias=alias)
        elif os.path.lexists(pick.path + "-cert.pub") or values.get("certificatefile", ["none"])[0].lower() != "none":
            why = SSH_COPY_ID_WOULD_TAKE  # and then not install it
        elif not pick.saved or not pick.public.alone or not os.access(pick.path, os.R_OK) or \
                not re.fullmatch(r"[\w@+=:,./ -]+", pub):  # it puts the path in an eval, and ssh fills in a %
            why = SSH_COPY_ID_CANT_USE
        else:
            return ["ssh-copy-id", "-i", pub, *config, *extra, "--", alias], "", ""
        # -a -x like ssh-copy-id: no agent or X11 for a server that only gets a line of text
        return ["ssh", "-a", "-x", "-T", *config, *extra, "--", alias, ADD_KEY], pick.public.line + "\n", why

    def install_lines(self, alias: str, pick: Installing, found: Effective | None, how: str,
                      unchecked: str) -> list[Text]:
        """What's about to happen and where, for them to agree to.

        how is why it isn't ssh-copy-id, if it isn't. unchecked is why ssh didn't say what the config does.
        """
        values = found.values if found else {}

        def value(key: str, default: str = "") -> str:
            return values.get(key, [default])[0]
        where = f"{value('user')}@{value('hostname')}" if found else AS_YOUR_CONFIG_HAS.format(alias=alias)
        port = value("port", "22")
        lines: list[Text] = [[(KEY_PUB.format(name=pick.name, kind=pick.public.kind), curses.A_BOLD)],
                             [(SERVER_WHERE.format(where=where) + (PORT_PORT.format(port=port) if port != "22" else ""), curses.A_BOLD)]]
        if found and found.hops:
            names = THEN.join(h.name for h in found.hops)
            lines.append(THROUGH_WHICH_MAY_ASK.format(names=names))
        elif value("proxycommand", "none") != "none":
            lines.append(THROUGH_ITS_PROXY_COMMAND)
        # up here, a small screen has to scroll for the rest
        if unchecked:
            lines.append([(f"{NOT_CHECKED}: {unchecked}", self.warn)])
        if allow_password(values):
            lines.append([(YOUR_CONFIG_TURNS_OFF_WAY, self.warn)])
        if keys_off(values):
            lines.append([(YOUR_CONFIG_HAS_KEYS_TURNED,
                           self.warn)])
        return lines + [
            "", ADDS_PUBLIC_KEY_TO_SSH.format(user=value('user', THAT_USER)), "",
            PLAIN_SSH_DOES_IT_INSTEAD.format(how=how) if how else
            SSH_COPY_ID_DOES, SSHCFG_NEVER_SEES]

    def in_terminal(self, args: list[str], send: str = "", say: str = "", quiet: bool = False,
                    ) -> tuple[int | None, bytes]:
        """Run a program that asks its own questions in the plain terminal. Returns its status and what it printed.

        send is its input, the terminal if empty. say goes above it. Errors stay on screen until a key if it fails,
        with quiet they're in what it printed instead. The status is None, with a message, if it didn't start.
        """
        try:  # files and not pipes: a shared connection left in the background would keep a pipe open forever
            out, feed = tempfile.TemporaryFile(), tempfile.TemporaryFile()
            feed.write(send.encode("utf-8", "surrogateescape"))
            feed.seek(0)
        except OSError as e:
            self.message(CANT_WRITE_TO_TEMPORARY_FOLDER_STRERROR.format(strerror=e.strerror), bad=True)
            return None, b""
        with out, feed:
            try:
                with self.outside():
                    if say:
                        print(clean(say) + "\n", flush=True)
                    status = subprocess.call(args, stdin=feed if send else None, stdout=out,
                                             stderr=subprocess.STDOUT if quiet else None)
                    out.seek(0)
                    printed = out.read(1 << 20)
                    if status and not quiet:
                        for line in printed.decode("utf-8", "replace").splitlines():  # some servers explain it here
                            print(clean(line))
                        self.any_key(THAT_DIDNT_WORK_PRESS_ANY)
                    return status, printed
            except OSError as e:
                self.message(CANT_RUN.format(args=args[0], strerror=e.strerror), bad=True)
                return None, b""

    def run_install(self, alias: str, pick: Installing, command: list[str], send: str) -> bool | None:
        """Do it. True if the key was there already, False if it's new, None if it failed, with the reason on screen.

        command and send are from installer().
        """
        status, out = self.in_terminal(command, send, INSTALLING_PUB.format(name=pick.name, alias=alias))
        if status is None:
            return None
        lines = out.decode("utf-8", "replace").splitlines()
        if not send and status == 0:
            # it exits with 0 either way, and only says this if it did something
            return not any(ln.startswith(("Number of key(s) added", "Now try logging into")) for ln in lines)
        # some shells print something on the way in, and don't end the line
        if send and any(ln.endswith(KEY_ADDED) for ln in lines):
            return False
        if send and any(ln.endswith(KEY_THERE) for ln in lines):
            return True
        if status in (-signal.SIGINT, 128 + signal.SIGINT):
            why = YOU_STOPPED
        elif not send:
            why = SSH_COPY_ID_COULDNT_LOG
        elif status == 255:
            why = SSH_COULDNT_CONNECT_OR_LOG
        else:
            why = SSH_GOT_IN_BUT_SERVER
        self.message(ISNT_INSTALLED.format(name=pick.name, alias=alias, why=why), bad=True)
        return None

    def offer_check(self, alias: str, pick: Installing, values: dict[str, list[str]], there: bool) -> tuple[str, bool]:
        """Log in with the key if they want that. Returns what to tell them about it all, and False if that failed.

        values is what ssh -G says for alias. there: the server had the key already.
        """
        done = ALREADY_HAD.format(alias=alias, name=pick.name) if there else INSTALLED_ON.format(name=pick.name, alias=alias)
        if self.confirm(CHECK_THAT_IT_WORKS, [
                ALIAS_ALREADY_HAD_NAME.format(alias=alias, name=pick.name) if there else IS_ON_NOW.format(name=pick.name, alias=alias), "",
                THIS_LOGS_IN_WITH_KEY],
                {"c": CHECK_IT, "n": NO_NEED}) == "n":
            return f"{done}.", True
        # its own connection, or it would ride along on a shared one. -v says which key did it
        # the .pub will do if an agent has the rest
        path = pick.path if os.path.exists(pick.path) else pick.path + ".pub"
        status, out = self.in_terminal(
            ["ssh", "-v", "-a", "-x", "-T", *(["-F", self.config_arg] if self.config_arg else []),
             *(["-o", f"IdentityFile={quote_arg(path.replace('%', '%%'))}"] if "%" in path else ["-i", path]),
             "-o", "IdentitiesOnly=yes", "-o", "PreferredAuthentications=publickey", "-o", "ControlPath=none",
             "-o", "FingerprintHash=sha256", *undisturbed(values), "--", alias, "exit"],
            say=LOGGING_IN.format(alias=alias, name=pick.name), quiet=True)
        if status is None:
            return BUT_SSH_DIDNT_START.format(done=done), False
        log = out.decode("utf-8", "replace")
        if status == 255 or status < 0:
            said = [ln for ln in log.splitlines() if ln.strip() and not re.match(r"debug\d: |OpenSSH_", ln)]
            return BUT_LOGGING.format(done=done, said=said[-1].strip() if said else SSH_GAVE_NO_REASON), False
        if accepted_key(log) == pick.public.fingerprint:
            return LOGGING_IN_WITH_IT_WORKS.format(done=done), True
        return SSH_GOT.format(done=done), True

    def offer_to_set(self, row: Row, pick: Installing, own: list[str] | None, standard: bool, said: str,
                     good: bool) -> None:
        """Offer to put the key in the host's settings if ssh wouldn't use it there. Then say how it all went.

        own are the keys it uses now, None if we don't know. standard: it has none set, so ssh goes through its
        standard names. said is about the install, good is whether it works as far as we know.
        """
        tried = [os.path.join(ssh_home(), ".ssh", n) for n in STANDARD_KEYS] if standard else own or []
        used = own is None or os.path.realpath(pick.path) in map(os.path.realpath, tried)
        path = tilde(pick.path).replace("%", "%%")  # % means something to ssh
        old = get_values(self.block(row.doc, row.block.index), "identityfile")
        if not used and good and any(os.path.realpath(os.path.expanduser(v.replace("%%", "%"))) ==
                                     os.path.realpath(pick.path) for v in old):  # ssh only knows what's saved
            self.message(IS_SET_TO_USE.format(said=said, alias=row.alias), good=True)
            return
        if used or not good:
            self.message(said, good=good)
            return
        if self.locked(row.doc):
            self.message(SSH_DOESNT_KNOW_TO_USE.format(said=said, alias=row.alias, path=path, file_name=self.file_name(row.doc)))
            return
        lines: list[Text] = [said, "", ISNT_SET_TO_USE.format(alias=row.alias)]
        names = [p for p in row.block.patterns if p != row.alias]
        if names:
            lines.append(THIS_ALSO_SETS.format(names=few(names)))
        if self.confirm(USE_NAME_FOR_HOSTS.format(name=pick.name, hosts=row.alias), lines, {"y": USE_IT_2, "n": LEAVE_IT}) == "n":
            self.message(said, good=True)
            return
        old = [v for v in old if v.lower() != "none"]
        if self.set_on(row, {"identityfile": old + [path]}) and not self.note:
            self.message(USES_IT_NOW_S_SAVES.format(said=said, alias=row.alias), good=True)

    # testing hosts

    def test_data(self) -> tuple[bytes, dict[str, bytes], bool, str]:
        """The config to test with, unsaved edits and the system-wide one included, and Tester.load()'s edited.

        Also whether it can run commands just by being read, and the path of the system-wide config if we had to leave
        that out.
        """
        ssh_dir = os.path.join(ssh_home(), ".ssh")
        sources, _, notes = load_includes(self.main, ssh_dir, self.read_file)  # not self.sources, those can be old
        # with -F ssh skips the system-wide file
        system = None if self.config_arg else system_config()
        both = with_system(self.main, system, ssh_dir) if system else None
        return (both or self.main).to_bytes(), self.edited_files(), \
            has_match_exec(self.main, sources) or bool(notes), system if system and not both else ""

    def may_test(self, count: int, commands: bool, more: Sequence[Text] = ()) -> bool:
        """Ask before testing more than a handful, or if that runs commands. more goes below the text."""
        lines: list[Text] = []
        if count > HANDFUL:
            lines += [SSH_LOGS_IN_TO_EACH, *more]
        if commands and not self.agreed:
            lines += [""] * bool(lines) + [CONFIG_HAS_MATCH_EXEC]
        return not lines or self.confirm(TEST_HOSTS.format(hosts=count_hosts(count)), lines, {"y": TEST, "n": CANCEL}) == "y"

    def test_hosts(self, rows: list[Row]) -> None:
        """Log in to each of these and show how that went, without opening a session. Unsaved changes count."""
        named: dict[str, Row] = {}
        for r in rows:
            if r.alias:
                named.setdefault(r.alias, r)
        if not named:
            self.message(CANT_TEST_IT_ISNT_SINGLE.format(label=rows[0].label) if rows else NO_HOST_TO_TEST)
            return
        data, edited, commands, unread = self.test_data()
        if not self.may_test(len(named), commands, self.hidden_text(rows) if len(rows) > 1 else []):
            return
        try:
            tester = Tester(data, commands, bool(self.config_arg), edited)
        except OSError as e:
            self.message(CANT_TEST.format(strerror=e.strerror))
            return
        tester.tests = [HostTest(r) for r in named.values()]
        self.pulse = tester.pulse
        try:
            with self.layer():
                self.show_tests(tester, WITHOUT_SSHCFG_CANT_USE.format(unread=unread) if unread else "")
        finally:
            self.pulse = None
            tester.close()

    def show_tests(self, tester: Tester, warning: str) -> None:
        """The list of tests while they run and after. warning goes above it once they're done."""
        tests, at = tester.tests, 0
        wide = min(24, max(cells(clean(t.alias)) for t in tests))
        names = [pad(t.alias, wide) + "  " for t in tests]
        colors = {"works": self.good, "asks": self.warn, "fails": self.bad, "none": self.dim}

        def item(t: HostTest, name: str) -> Item:
            """One host: how long it took so far, and how it went."""
            v = t.verdict
            took = t.took if v else time.monotonic() - t.started if t.started else 0
            clock = f"{took:.1f} s" if v and took else f"{took:.0f} s" if t.started and not v else ""
            text, attr = (v.text, colors[v.kind]) if v else (TESTING if t.started else WAITING, self.dim)
            return Item([(name, 0), (clock.rjust(6) + "  ", self.dim), (text, attr)], "", t.alias, v.why if v else "")

        key: Press | None = None
        while True:
            items = [item(t, name) for t, name in zip(tests, names)]
            left = tester.left()
            kinds = Counter(t.verdict.kind for t in tests if t.verdict)
            counts = ", ".join(f"{kinds[k]} {text}" for k, text in (
                ("works", "work" if kinds["works"] != 1 else "works"), ("asks", WILL_ASK_YOU_SOMETHING),
                ("fails", DONT_WORK if kinds["fails"] != 1 else DOESNT_WORK_2), ("none", NOT_TESTED)) if kinds[k])
            above = TESTING_TO_GO.format(left=left, counts=counts) if left else f"{counts}. {warning}"
            if self.modified():
                above = WITH_YOUR_UNSAVED_CHANGES_ABOVE.format(above=above)

            def paint(item: Item | None) -> tuple[int, int, int, int]:
                """The screen around the list, with what the selected result means at the bottom."""
                v = tests[next((i for i, x in enumerate(items) if x is item), 0)].verdict
                enter = "" if not v else ENTER_TEST_AGAIN if v.kind == "none" else \
                    ENTER_WHAT_TO_DO if v.key == "changed" else ENTER_ITS_SETTINGS if v.kind == "fails" else ENTER_CONNECT
                footer = enter + SPACE_DETAILS_T_TEST_AGAIN * bool(v) + (ESC_STOP if left else ESC_BACK)
                y, height = self.frame(TARGET_TEST.format(target=tilde(self.store.target)), footer, above,
                                       item.caption if item else "", item.help if item else "", 3)
                return y, 1, height, self.scr.getmaxyx()[1] - 2

            at, key = self.menu(items, paint, at, same=key == "")
            t = tests[at]
            v = t.verdict
            if key == ESC:
                if not tester.left():
                    return
                tester.cancel()
                if not any(t.verdict and t.verdict.kind != "none" for t in tests):
                    self.message(STOPPED)
                    return
                self.message(STOPPED_ESC_AGAIN_GOES_BACK)
            elif (key in ENTER or key in (" ", "t")) and not v:
                self.message(ISNT_DONE_YET.format(alias=t.alias))
            elif key == " " and v:
                lines: list[Text] = [v.text[:1].upper() + v.text[1:], "", v.why]
                if v.said:
                    lines += ["", [(WHAT_SSH_SAYS_2, self.dim)], *v.said]
                self.confirm(t.alias, lines, {"c": CLOSE})
            elif v and (key == "t" or (key in ENTER and v.kind == "none")):
                data, edited, commands, _ = self.test_data()
                if (commands and tester.commands) or self.may_test(1, commands):
                    self.reload_tests(tester, data, commands, edited)
                    tester.again(t)
            elif key in ENTER and v:
                self.open_test(tester, t, v)

    def reload_tests(self, tester: Tester, data: bytes, commands: bool, edited: Mapping[str, bytes]) -> None:
        """Have the tests that are still to come use this config. The ones running start over if it's another one.

        data, commands and edited are as for Tester.load().
        """
        try:
            if data != tester.data or commands != tester.commands or edited != tester.edited:
                tester.pause()
                tester.load(data, commands, edited)
        except OSError as e:
            self.message(STILL_TESTING_OLD_VERSION_CANT.format(strerror=e.strerror))

    def open_test(self, tester: Tester, t: HostTest, v: Verdict) -> None:
        """Connect to a host that was tested, or open its form if that can't work. The other tests wait."""
        row = next((r for r in self.rows if r is t.row), None) or next(
            (r for r in self.rows if r.alias == t.alias and r.source == t.row.source), None)
        if not row:
            self.message(ISNT_IN_LIST_ANYMORE.format(alias=t.alias))
            return
        self.pulse = None
        tester.pause()
        try:
            if v.kind != "fails":
                if self.connect(row):
                    t.verdict = Verdict("none", CONNECTED_SINCE, IT_WAS_T_TESTS.format(text=v.text))
                return
            if v.key == "changed":
                self.explain_failure(row)
                return
            field = FIELD.get(v.key)
            old = self.changed
            if field and field.key not in self.hidden:
                self.changed = field.group, pad(field.label, LABEL - 1) + " "  # the form opens there
            ours, before, rows = self.changed, self.test_data()[:2], self.rows
            self.open_row(row)
            if self.changed is ours:
                self.changed = old
            data, edited = self.test_data()[:2]
            if (data, edited) != before:
                t.row = self.follow(row, rows) or t.row
                t.verdict = Verdict("none", CHANGED_SINCE, IT_WAS_T_TESTS_IT.format(text=v.text))
                self.reload_tests(tester, data, tester.commands, edited)
        finally:
            self.pulse = tester.pulse

    # another way to connect

    def connect_ways(self, row: Row) -> None:
        """Connect to row as somebody else, with another key and so on. Only this time, unless they ask to keep it."""
        if not row.alias:
            hint = "" if row.block.kind == "match" else PRESS_E_TO_EDIT
            self.message(CANT_CONNECT_IT_ISNT_SINGLE.format(label=row.label, hint=hint))
            return
        ready = self.saved_for_ssh(row, GO_ON)
        if not ready or not ready.alias:
            return
        row = ready
        assert row.alias
        if self.bad_name(row):
            return
        try:
            data = self.config.live()
            saved = Document.from_bytes(data)
        except OSError as e:
            self.message(CANT_READ_CONFIG_STRERROR.format(strerror=e.strerror))
            return
        ways, way, at = Ways(saved, self.config_arg, row.alias, self.trust(data, read_document)), Way(), 0
        with self.layer():
            while True:
                if ways.commands and way not in ways.plans:  # ssh -G reads it again for every new plan
                    with suppress(OSError):
                        ways.commands = bool(self.trust(self.config.live(), read_document))
                row = self.way_row(row)
                plan, keeps = ways.plan(way), bool(self.way_keeps(row, way))
                rows = self.way_items(ways, way)
                names, items = [name for name, _ in rows], [item for _, item in rows]

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with the command right below it."""
                    name = next(n for n, x in rows if x is item)
                    footer = ENTER_C_COPY_COMMAND.format(start_change=START if name == 'go' else CHANGE) + \
                        X_AS_IN_CONFIG * bool(getattr(way, name, "")) + P_PUT_IN_CONFIG * keeps + ESC_BACK_PART
                    assert item
                    y, height = self.frame(ANOTHER_WAY.format(target=tilde(self.store.target), alias=ways.alias), footer,
                                           ONLY_THIS_TIME_CONFIG_STAYS, item.caption, item.help, 2)
                    return self.way_command(plan, y, height, len(items) + 4)

                at, key = self.menu(items, paint, at)
                name = names[at]
                if key == ESC:
                    return
                if key in ENTER and name == "go":
                    self.way_start(ways.alias, way, plan, bool(way.port) or self.has_forwards(ways))
                    if keeps and not self.note:
                        self.message(IF_YOU_NEED_THIS_AGAIN)
                elif key in ENTER or key == " ":
                    after = self.way_change(name, ways, way)
                    if key in ENTER and after != way:
                        at = 0  # so the next Enter starts it. Space stays, to change more
                    way = after
                elif key == "x" and hasattr(way, name):
                    way = way._replace(**{name: type(getattr(way, name))()})
                elif key == "c":
                    self.way_copy(plan)
                elif key == "p":
                    self.way_keep(row, way)

    def way_command(self, plan: Plan, y: int, height: int, wanted: int) -> tuple[int, int, int, int]:
        """Draw the command at the bottom of the body, whatever the size. Returns where the list goes, as for menu().

        y and height are the body's, wanted is how many rows the list could use.
        """
        w = self.scr.getmaxyx()[1]
        command: list[Text] = [[(part, curses.A_BOLD)] for part in wrap(way_text(plan.args), w - 3)]
        said = [(SSH_WONT_TAKE.format(error=plan.error), self.bad)] * bool(plan.error)
        said += [(n, self.warn) for n in plan.notes]
        more: list[Text] = [[(part, color)] for text, color in said for part in wrap(text, w - 3)]
        room = max(1, height - 1 - min(wanted, max(3, height // 2)))
        more = more[:max(0, room - 1)]  # a warning matters more than the end of the command
        if len(command) > room - len(more):
            short = C_SHOWS
            command = command[:room - len(more)]
            command[-1] = cut(command[-1], w - 3 - len(short)) + [(short, self.dim)]
        top = y + height - len(command) - len(more)
        self.put(top - 1, self.h * (w - 2), self.dim, 1)
        self.put(top - 1, COMMAND_PART, self.dim, 3)
        for i, line in enumerate(command + more):
            self.put(top + i, line, 0, 1)
        return y, 1, max(1, top - 1 - y), w - 2

    @staticmethod
    def has_forwards(ways: Ways) -> bool:
        """Whether the config opens any for this host. True if ssh won't say, so nobody gets stopped for that."""
        return bool(ways.why) or any(k in ways.now for k in FORWARDS) or \
            ways.now.get("clearallforwardings", ["no"])[0] in ("yes", "true")  # then ssh -G hides them

    def way_items(self, ways: Ways, way: Way) -> list[tuple[str, Item]]:
        """The rows and what each is about: go, a do: and how, or a field of Way."""
        rows: list[tuple[str, Item]] = []
        now, here = ways.now, JUST_THIS_TIME
        user, jump = now.get("user", [""])[0], now.get("proxyjump", [""])[0]
        via = jump or ITS_PROXY_COMMAND * ("proxycommand" in now)
        keys = [os.path.basename(k) for k in now.get("identityfile", []) if k.lower() != "none"]
        with_keys = SSHS_STANDARD_ONES if now.get("identityfile") == ways.usual.get("identityfile") else few(keys) or "none"

        how = [AS_USER.format(user=way.user or user)] * bool(way.user or user)
        how += [WITH_KEY.format(key=os.path.basename(way.key))] * bool(way.key)
        how += [DIRECTLY] * (way.jump == "none") or [THROUGH_JUMP.format(jump=way.jump or via)] * bool(way.jump or via)
        start, then = {
            "connect": (CONNECT, LOGGING_OUT_BRINGS_YOU_BACK),
            "run": (RUN_IT, WHEN_ITS_DONE_YOU_SEE),
            "browse": (BROWSE_FILES, LS_AND_CD_LOOK_AROUND),
            "forward": (OPEN_FORWARDS, THEY_STAY_OPEN_UNTIL)}[way.do]
        rows.append(("go", Item([(start, curses.A_BOLD)], "", start,
                                LOGS_IN.format(it=' '.join([ways.alias, *how]), then=then))))

        own = now.get("remotecommand", ["none"])[0]
        ports = [f"{k.replace('forward', '')} {v}" for k in FORWARDS for v in now.get(k, [])]
        for do, label, extra, help in (
                ("connect", CONNECT_AS_USUAL, "",
                 SHELL_ON_SERVER if own == "none" else RUNS_THATS_IN_CONFIG.format(own=own)),
                ("run", RUN_ONE_COMMAND, way.command, RUNS_ONE_COMMAND_ON_SERVER),
                ("browse", BROWSE_FILES, "", STARTS_SFTP_TO_LOOK_AROUND),
                ("forward", ONLY_ITS_FORWARDS, "", NO_SHELL_ONLY_FORWARDS + (
                    IN_CONFIG.format(ports=', '.join(ports)) if ports else
                    "" if self.has_forwards(ways) else CONFIG_HAS_NONE))):
            on = way.do == do
            text: Text = [(f"({'*' if on else ' '}) {label}", 0), (f"  {extra}" * (on and bool(extra)), curses.A_BOLD)]
            rows.append((f"do:{do}", Item(text, WHAT_TO_DO, label, help)))
        if way.do == "run":
            rows.append(("terminal", Item(NEEDS_TERMINAL.format(n='*' if way.terminal else ' '), WHAT_TO_DO,
                                          NEEDS_TERMINAL_2, FOR_COMMANDS_THAT_FILL_SCREEN)))

        def setting(name: str, label: str, chosen: str, config: str, help: str) -> None:
            """A row for a field of Way. config is what goes without a choice."""
            value: list[tuple[str, int]] = [(chosen, curses.A_BOLD)] if chosen else [(config, self.dim)]
            rows.append((name, Item([(pad(label, LABEL - 1) + " ", 0), *value], here, label, help)))
        setting("user", USER, way.user, user, LOG_IN_AS_SOMEBODY_ELSE)
        setting("key", KEY, tilde(way.key), with_keys,
                LOG_IN_WITH_JUST + (
                    NEXT_TO_CONFIG_SSH_WOULD
                    if NO_CONFIG in ways.plan(way).args else ""))
        setting("jump", JUMP_THROUGH, NOTHING_DIRECTLY if way.jump == "none" else way.jump, via or NOTHING,
                GO_THROUGH_ANOTHER_HOST)
        if way.do != "browse":
            ends = re.fullmatch(r"((?:[\w.*-]+:)?\d+):([\w.-]+:\d+)", way.port)
            setting("port", FORWARD_PORT, way.port, NONE_EXTRA, (
                WHAT_CONNECTS.format(ends=ends[1], ends2=ends[2], alias=ways.alias) if ends else
                REACH_PORT_ON_SERVER)
                + FORWARDS_IN_CONFIG_OPEN_TOO)
        rows.append(("debug", Item(f"{pad(DEBUGGING_OUTPUT, LABEL - 1)} [{'*' if way.debug else ' '}]", here,
                                   DEBUGGING_OUTPUT, SSH_TELLS_WHAT_IT_DOES)))
        return rows

    def way_change(self, name: str, ways: Ways, way: Way) -> Way:
        """Ask for what a row is about. The same Way if they back out."""
        if name == "debug":
            return way._replace(debug=not way.debug)
        if name == "terminal":
            return way._replace(terminal=not way.terminal)
        if name == "user":
            return self.way_user(ways, way)
        if name == "key":
            return self.way_key(way)
        if name == "jump":
            return self.way_jump(ways, way)
        if name == "port":
            return self.way_port(way)
        do = name.rpartition(":")[2]
        if do == "run":
            said = self.prompt(COMMAND_TO_RUN_ON_SERVER, way.command, RUN_ONE_COMMAND,
                               LIKE_UPTIME_OR_DF_H)
            return way._replace(do=do, command=said) if said else way
        if do == "forward" and not way.port and not self.has_forwards(ways):
            asked = self.way_port(way)
            return asked._replace(do=do) if asked.port else way
        return way._replace(do=do) if name != "go" else way

    def way_user(self, ways: Ways, way: Way) -> Way:
        """Pick a user from the ones in the config, or type one."""
        now = ways.now.get("user", [""])[0]
        fills = user_fills_in()  # the config's spelling, and no use here if ssh fills something in
        known = [u.replace("%%", "%") if fills else u for u in known_users(self.main, self.sources)
                 if not fills or "%" not in u.replace("%%", "") and "${" not in u]
        users = list(dict.fromkeys(filter(None, [now, way.user, *known])))
        help = ONLY_THIS_TIME_X
        at = users.index(way.user or now) if way.user or now else None
        picked = self.choose(USER, users + [SOMEONE_ELSE], at, USER, help)
        if picked is None:
            return way
        user = users[picked] if picked < len(users) else self.prompt(USER, "", USER, help)
        while user and check_value("user", user):
            self.message(USER_CHECK_VALUE.format(check_value=check_value('user', user)))
            user = self.prompt(USER, user, USER, help)
        if not user:
            return way
        return way._replace(user="" if user == now else user)

    def way_key(self, way: Way) -> Way:
        """Pick one key, from ~/.ssh, the config or by path."""
        help = ONLY_THIS_KEY_GETS_OFFERED
        keys = {k.path: (k.name, k.info) for k in find_keys(os.path.expanduser("~/.ssh"))}
        for value in [v for d in [self.main] + [s.doc for s in self.sources] for b in d.blocks()
                      for v in get_values(b, "identityfile")] + [way.key]:
            path = os.path.expanduser(value)
            if path not in keys and "%" not in value and os.path.isfile(path):
                keys[path] = value if path != way.key else tilde(path), ""
        paths = list(keys)
        path = ""
        if paths:
            wide, _ = column_widths(list(keys.values()), self.scr.getmaxyx()[1] - 16)
            picked = self.choose(KEY, [f"{pad(name, wide)}  {info}".rstrip() for name, info in keys.values()]
                                 + [ENTER_PATH_END], paths.index(way.key) if way.key in paths else None, KEY, help)
            if picked is None:
                return way
            path = paths[picked] if picked < len(paths) else ""
        else:
            self.message(NO_PRIVATE_KEYS_IN_SSH_IF)
        text = "~/.ssh/"
        while not path:
            said = self.prompt(PATH_TO_PRIVATE_KEY, text, KEY, help)
            if not said:
                return way
            text = said
            said = re.sub(r"^~/\.ssh/(?=[~/])", "", said)  # typed after the prefill
            full = os.path.abspath(os.path.expanduser(said))
            if "${" in full:
                self.message(SSH_WOULD_FILL)
            elif said.endswith("/") or os.path.isdir(full):
                self.message(THATS_FOLDER_ADD_KEYS_FILE)
            elif not os.path.isfile(full):  # ssh would shrug and offer the others
                self.message(THERES_NO_FILE.format(full=tilde(full)))
            else:
                path = full
        if path.endswith(".pub"):
            self.message(THATS_PUBLIC_HALF)
        return way._replace(key=path)

    def way_jump(self, ways: Ways, way: Way) -> Way:
        """Pick a host to go through, or none."""
        used = {h for b in self.doc.blocks() for v in get_values(b, "proxyjump") for h in hops(v)}
        hosts: dict[str, str] = {}  # address by alias
        for r in self.rows:
            if r.alias and r.alias != ways.alias:
                hosts[r.alias] = hosts.get(r.alias) or r.hostname
        names = sorted(hosts, key=lambda n: n not in used)  # bastions first
        wide = min(max(map(cells, names), default=0), 30)
        now = ways.now.get("proxyjump", [""])[0]
        options = {"none": NOTHING_DIRECTLY} if now or way.jump or "proxycommand" in ways.now or ways.why else {}
        options.update({v: v for v in (now, way.jump) if v and v != "none"})
        options.update({n: f"{n}{' ' * (wide - cells(n))}  {hosts[n]}".rstrip() for n in names})
        help = ONLY_THIS_TIME_JUMP_HOST
        values = list(options)
        at = values.index(way.jump or now) if way.jump or now else None
        picked = self.choose(JUMP_THROUGH, [*options.values(), SOMEWHERE_ELSE], at, JUMP_THROUGH, help)
        if picked is None:
            return way
        jump = values[picked] if picked < len(values) else ""
        while not jump:
            jump = self.prompt(JUMP_THROUGH, "", JUMP_THROUGH, ADDRESS_OR_USER_ADDRESS_PORT) or ""
            if not jump:
                return way
            if jump.startswith("-") or not all(m and m[3] for m in map(_HOP.fullmatch, jump.split(","))) or " " in jump:
                self.message(THATS_NOT_JUMP_HOST_TYPE)
                jump = ""
        return way._replace(jump="" if jump == now else jump)

    def way_port(self, way: Way) -> Way:
        """Ask for a port to forward."""
        text = way.port
        while True:
            said = self.prompt(FORWARD_PORT, text, FORWARD_PORT,
                               N_5432_MAKES_SERVERS_PORT)
            if not said:
                return way
            text = said
            try:
                port = way_forward(said)
            except ValueError as e:
                self.message(str(e))
                continue
            return way._replace(port=port, do="connect" if way.do == "browse" else way.do)

    def way_start(self, alias: str, way: Way, plan: Plan, forwards: bool) -> None:
        """Hand the terminal to the command and come back when it's done. forwards: there's something to open."""
        if plan.error:
            self.message(SSH_WONT_TAKE.format(error=plan.error), bad=True)
            return
        if way.key and not os.path.isfile(way.key):
            self.message(IS_GONE_AND_WITHOUT.format(key=tilde(way.key)))
            return
        if way.do == "forward" and not forwards:
            self.message(THERES_NOTHING_TO_OPEN_PICK)
            return
        assert self.recent
        self.recent.used(alias)
        patience = self.may_flash(alias)
        try:
            with self.outside() as hit:
                if way.do == "forward":
                    print(FORWARDS_FOR_THEY_STAY_OPEN.format(alias=clean(alias)), flush=True)
                start = time.monotonic()
                status = run_here(plan.args)
                # ssh says 255 for a Ctrl-C too, and that's the way to end this one
                stopped = status in (-signal.SIGINT, 128 + signal.SIGINT) or way.do == "forward" and bool(hit)
                # going back wipes what's on the screen, so wait if there's something to read
                read = way.do in ("run", "forward") or way.debug or way.do == "browse" and status
                if (status == 255 or read or way.do == "connect" and time.monotonic() - start < patience) and not stopped:
                    ended = ENDED_WITH_STATUS.format(status=status) if status and way.do == "run" else \
                        SSH_IS_DONE if way.do == "connect" and status != 255 else ""
                    self.any_key(ENDED_PRESS_ANY_KEY.format(ended=ended))
        except OSError as e:
            self.message(CANT_RUN_ARGS_STRERROR.format(args=plan.args[0], strerror=e.strerror))

    def way_copy(self, plan: Plan) -> None:
        """Offer the command to the terminal's clipboard. Shows it too, there's no telling if that worked."""
        text = way_text(plan.args)
        if not text.isprintable():  # what they'd paste isn't what they see
            self.message(THERE_ARE_CHARACTERS)
            return
        sent = os.environ.get("TERM") not in ("linux", "dumb")  # no clipboard to speak of
        if sent:
            os.write(1, osc52(text))
        if sent and cells(text) <= self.scr.getmaxyx()[1] - 3:
            self.message(SENT_TO_YOUR_TERMINALS)
            return
        # selecting it in here would give them our line breaks
        with self.outside():
            print(f"\n{text}\n\n" + (SENT_TO_YOUR_TERMINALS_CLIPBOARD if sent else
                                     THIS_TERMINAL_HAS_NO_CLIPBOARD))
            self.any_key(PRESS_ANY_KEY_TO_GO_END)

    def way_row(self, row: Row) -> Row:
        """The same host after an edit, or a save in here."""
        same = [r for r in self.rows if r.alias == row.alias and r.source == row.source]
        return next((r for r in same if r.block.header is row.block.header), same[0] if same else row)

    def way_keeps(self, row: Row, way: Way) -> dict[str, list[str]]:
        """The options that would make way's choices stick, minus what the host has already."""
        def has(key: str) -> list[str]:
            return get_values(row.block, key)
        out: dict[str, list[str]] = {}
        if way.user:
            out["user"] = [way.user]
        if way.key:
            if [os.path.expanduser(v) for v in has("identityfile")] != [way.key.replace("%", "%%")]:
                out["identityfile"] = [tilde(way.key).replace("%", "%%")]
            out["identitiesonly"] = ["yes"]
        others = [b for b in self.near(row.doc, row.block, row.alias) if b.index != row.block.index]
        if way.jump == "none" and (jumps_to_none() or any(get_values(b, "proxycommand") for b in others)):
            out["proxycommand"] = ["none"]  # ProxyJump none doesn't stop those in OpenSSH 9.6
            if has("proxyjump"):
                out["proxyjump"] = []
        elif way.jump:
            out["proxyjump"] = [way.jump]
            if has("proxycommand"):
                out["proxycommand"] = []  # whichever comes first wins
        port = way.port * (way.do != "browse")  # sftp opens none, and the row for it is gone
        # it only listened on this machine, so keep it that way
        local = "localhost:" * (bool(port) and no_address(port) and self.gateway_anywhere())
        if port and tidy_forward(local + port) not in has("localforward"):
            out["localforward"] = [*has("localforward"), tidy_forward(local + port)]
        return {k: v for k, v in out.items() if v != has(k)}

    def way_keep(self, row: Row, way: Way) -> None:
        """Put the choices in the config after asking, as one edit. They still have to save it."""
        options = self.way_keeps(row, way)
        if not options:
            self.message(NOTHING_TO_PUT_IN_CONFIG)
            return
        if not any(r is row for r in self.rows):
            self.message(ISNT_IN_CONFIG_ANYMORE.format(alias=row.alias))
            return
        lines: list[Text] = []
        for key, values in list(options.items()):
            label, old = FIELD[key].label, get_values(row.block, key)
            winner = find_shadow(row.doc, row.block, key, row.alias, self.near(row.doc, row.block, row.alias))
            if values and winner and not any(winner is ln for ln in row.block.options):
                del options[key]
                lines.append(NOT_SETS_IT_FIRST.format(label=label, line_name=self.line_name(winner)))
                continue
            new = [v for v in values if v not in old]
            gone = [v for v in old if v not in values]
            instead = INSTEAD_OF.format(gone=', '.join(gone)) if gone and new else ""
            lines.append(f"{label}: {', '.join(new) or UNSET}{instead}")
        if not options:
            self.message(" ".join(str(ln) for ln in lines))
            return
        more, where = inherited(row.doc, row.block, "identityfile", row.alias, self.near(row.doc, row.block, row.alias))
        if "identityfile" in options and more:
            lines += ["", SSH_KEEPS_OFFERING_KEYS.format(where=where)]
        others = [p for p in row.block.patterns if p != row.alias]
        if others:
            lines += ["", THESE_SETTINGS_AND_CHANGES_TOO.format(others=few(others), share_shares='share' if len(others) > 1 else 'shares')]
        answer = self.confirm(PUT_THIS_IN_CONFIG.format(alias=row.alias), lines, {"y": PUT_IT, "n": CANCEL})
        if answer == "y" and self.set_on(row, options):
            if self.note and options.get("proxyjump"):
                self.check_jump(options["proxyjump"][0], kept=True)
            if not self.note:
                self.message(ITS_IN_CONFIG_NOW, good=True)
