"""The backups screen."""
from __future__ import annotations

import errno
import os
import re
import time
from contextlib import suppress

from ..backups import age, changes, lost_hosts, not_as_before, put_back, show_size, show_time, what_changed
from ..check import Problem
from ..hosts import Edit, few, get_values
from ..includes import Row, load_includes, ssh_home
from ..model import Document, Line, is_concrete, parse_line
from ..screen import cells, clean, pad, tilde
from ..sharing import Ledger
from ..ssh import NotChecked
from ..store import Backup, Store
from ..text import *
from .core import ENTER, ESC, Core, Item, Text, cut


class BackupsPart(Core):
    """A part of App, see core.py."""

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
