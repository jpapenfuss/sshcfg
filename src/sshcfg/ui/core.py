"""What the whole interface builds on: the keys by their codes, and the part of App that everything needs.

App is one class in the script. Here it's in pieces, each in a file of its own and a subclass of Core. They call each
other through self, app.py has them all together."""
from __future__ import annotations

import curses
import fnmatch
import os
import shutil
import signal
import textwrap
import time
from contextlib import contextmanager, suppress
from typing import Callable, Iterable, Iterator, List, Mapping, NamedTuple, Optional, Sequence, Tuple, Union

from ..check import Problem, command_lines, unsupported
from ..files import root_check, scratch_dir
from ..finding import Finder, History
from ..hosts import Edit, MarkedBlock, Targets, inherited, jumpers
from ..includes import (
    Order, Row, Source, Unread, _BadInclude, host_rows, included_files, load_includes, name_lists, read_document,
    ssh_home, stand_in,
)
from ..model import Block, Document, Line, split_args
from ..notes import _GENERATED
from ..screen import cells, clean, fit, tilde
from ..sharing import Ledger, follow_names, ledger_of, listed_names, lone_names, shut_out
from ..ssh import NotChecked
from ..store import Session, Store
from ..text import *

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
    lock_order: Order  # reading()'s, from when locks was last empty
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
            if not self.locks:
                self.lock_order = self.reading()  # once for all of them, it compares every file with what it was
            self.locks[id(doc)] = self.why_locked(doc, self.lock_order)
        return self.locks[id(doc)]

    def file_name(self, doc: Document) -> str:
        """What to call a file on screen."""
        return tilde(self.config.target if doc is self.main else
                     next((s.path for s in self.sources if s.doc is doc), ""))

    def why_locked(self, doc: Document, order: Order) -> str:
        """locked(), looked up fresh. order is reading()'s."""
        path = next((p for p, d in self.files.items() if d is doc), "")
        if not path or not any(s.doc is doc and s.listed for s in self.sources):
            return SSH_ONLY_READS
        if not order.reads(doc):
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
        for arg in order.dotted:
            pattern = os.path.join(ssh_home(), ".ssh", os.path.expanduser(arg))
            where, last = os.path.split(pattern)
            if any(fnmatch.fnmatchcase(o, last) for o in ours) and fnmatch.fnmatchcase(folder, os.path.realpath(where)):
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
