"""Edits left by a session that died, and what other programs do to our files meanwhile."""
from __future__ import annotations

import curses
import os
import time
from collections import Counter
from typing import Callable

from ..check import Problem, check_config, command_lines
from ..commands import read_command
from ..files import bad_permissions, raw_lines
from ..groups import group_titles
from ..hosts import Edit, add_host, few
from ..includes import Row, load_includes, ssh_home
from ..model import Document, Line
from ..notes import _GENERATED
from ..screen import fit, tilde
from ..sharing import own_block
from ..ssh import NotChecked
from ..store import Held, Journal, Leftover, Session, Store, sweep_temp, user_name
from ..text import *
from ..versions import Clash, and_so_on, compared, line_changes, merge, merge_over, summary
from .core import Core, Step, Text


class OutsidePart(Core):
    """A part of App, see core.py."""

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
