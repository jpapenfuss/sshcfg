"""The problems screen."""
from __future__ import annotations

from collections import Counter

from ..hosts import Edit, _decode, _setting, _spot
from ..includes import Source
from ..keys import KeyFile
from ..model import FIELD, Document, is_concrete
from ..notes import _GENERATED
from ..problems import NO_JUMP, Finding, Others, Place, find_beaten, find_mistakes, find_passed, jumps_to_none, outdated
from ..screen import cells, clean, pad, tilde
from ..text import *
from .core import ENTER, ESC, LABEL, REDO, UNDO, Core, Item, wrap


class ProblemsPart(Core):
    """A part of App, see core.py."""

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
        more += [f for find in (find_beaten, find_passed) for f in find(self.main, self.sources, self.file_name) if id(f.doc) in docs]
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
