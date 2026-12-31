"""Marking hosts, and changing or deleting all the marked ones."""
from __future__ import annotations

import curses
import os
from typing import Callable

from ..check import add_values, check_value
from ..hosts import (
    Edit, MarkedBlock, Targets, adds_up, common_options, count_hosts, delete_block, delete_lines, few, find_shadow,
    get_values, hops, host_matches, inherited, jumpers, loses_to, replace_value, set_patterns, set_values,
)
from ..includes import Row, name_lists
from ..keys import key_missing
from ..model import FIELD, Block, Line, describe, option_key, parse_line
from ..screen import cells, fit
from ..text import *
from .core import Core, Detail, Text


class MarkedPart(Core):
    """A part of App, see core.py."""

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
        doubted: list[str] = []
        missing: dict[str, int] = {}  # only the keys count, a set would lose the order
        for alias, b in block.each:
            values, text = get_values(b, field.key), ""
            if values:
                text = show(values)
                line = next(ln for ln in b.options if ln.key == field.key)
                if loses_to(self.doc, b, line, alias, block.others(alias, b)):
                    beaten.append(alias)
                if field.type == "keys":
                    missing.update((v, 1) for v in values if v not in missing and key_missing(v))
            else:
                theirs, where = inherited(self.doc, b, field.key, alias, block.others(alias, b))
                text = THEIRS_FROM.format(theirs=show(theirs), where=where) if theirs else ""
            if alias not in beaten and self.reading().doubts(self.doc, b, field.key, alias):
                doubted.append(alias)
            groups.setdefault((bool(values), text), []).append(alias)
        tail, why = [(NOT_FOUND_PART, self.bad), (Detail(MISSING_ONES.format(missing=show(list(missing)))), self.bad)] if missing else [], ""
        if beaten:
            tail = [(IGNORED_ON.format(beaten=len(beaten)), self.warn)]
            earlier = set(beaten) <= set(block.shadowed(self.doc, field.key))
            which = self.which(beaten, block.each)
            why = ON_EARLIER_LINE_ALREADY_SETS.format(which=which) if earlier else ON_SSH_GOES_BY_ANOTHER_LINE.format(which=which)
        elif doubted:
            tail = [*tail, (NOT_CERTAIN_ON.format(names=len(doubted)), self.warn)]
            why = ON_MATCH_MAY_CHANGE_IT.format(which=self.which(doubted, block.each))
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
