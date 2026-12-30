"""The screen for moving hosts."""
from __future__ import annotations

import curses
import os
from collections import Counter
from typing import Callable

from ..finding import Finder
from ..groups import MovePlan, OrderCheck, group_titles, join_group, rename_group
from ..hosts import Edit, block_label, count_hosts, few
from ..includes import Row, ssh_home
from ..model import Document
from ..notes import Part, split_parts
from ..screen import column_widths
from ..sharing import FarCheck, lone_names
from ..text import *
from .core import (
    CTRL_N, CTRL_P, ENTER, ESC, PREVIEW, UNDO, WHEEL_DOWN, WHEEL_UP, Change, Core, Item, Layer, Press, Text, cut,
    scroll_top, wrap,
)


class MovingPart(Core):
    """A part of App, see core.py."""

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
