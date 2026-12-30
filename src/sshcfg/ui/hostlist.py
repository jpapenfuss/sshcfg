"""The host list, its commands, connecting, and the settings of sshcfg itself."""
from __future__ import annotations

import curses
import errno
import os
import select
import signal
import termios
import time
import tty
from contextlib import contextmanager, suppress
from functools import partial
from typing import Callable, Iterator

from ..check import ssh_command
from ..effective import Rejected, reach
from ..finding import Finder, ago
from ..hosts import adds_up, find_shadow, get_values, inherited
from ..includes import Row
from ..model import FIELD, Document, is_concrete, split_args
from ..screen import pad, tilde
from ..ssh import NotChecked
from ..text import *
from ..ways import run_here
from .core import ENTER, ESC, LABEL, NOTE_ROWS, PREVIEW, REDO, UNDO, Core, Detail, Item, Press, Text, cut_start


class HostListPart(Core):
    """A part of App, see core.py."""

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
