"""Edits, undo and redo, the changes screen, saving and quitting."""
from __future__ import annotations

import curses
import os
import re
import shutil
from collections import Counter
from typing import Mapping

from ..check import Problem, check_config, validate
from ..files import ChangedOnDisk, scratch_dir
from ..finding import ago
from ..hosts import Edit, _decode, _rules, _whole, adds_up, few, in_words, line_diff
from ..includes import Row, _BadInclude, read_document, ssh_home, stand_in
from ..model import Block, Document, Line
from ..notes import note_lines
from ..screen import cells, fit, tilde
from ..ssh import NotChecked
from ..store import Held, Journal, SaveCutOff, Store, Swap, save_together, swap_order
from ..text import *
from .core import ENTER, ESC, PREVIEW, REDO, UNDO, Change, Core, Item, Step, Text, Undone, wrap


class ChangesPart(Core):
    """A part of App, see core.py."""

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
