"""The form with the settings of a host, and the pickers for users, jump hosts and keys."""
from __future__ import annotations

import curses
import os
import re
import time
from functools import partial
from typing import Callable, Container

from ..check import accepted_choices, check_value
from ..commands import literal_user, read_command, user_fills_in
from ..effective import _next_stop, reach, system_config, with_system
from ..groups import match_names
from ..hosts import (
    _NOT_YET, RIVAL, Edit, MarkedBlock, _decode, _spot, adds_up, beats, defaults_block, drop_line, few, find_shadow,
    get_values, hops, host_matches, inherited, leaves_out, line_diff, loses_to, origins, point_jump, replace_value,
    set_patterns, set_values, typed_values,
)
from ..includes import ONLY_SSH, Row, Source, load_includes, ssh_home
from ..keys import find_keys, key_missing, known_users
from ..model import (
    FIELD, _BRACKETS, Block, Document, Line, describe, is_concrete, option_key, parse_line, quote_arg, split_args,
)
from ..notes import get_note
from ..problems import Survey, _find_jumps, jumps_to_none
from ..screen import cells, clean, column_widths, fit, pad, tilde
from ..sharing import Ledger, differences, share_key
from ..text import *
from .core import ENTER, ESC, LABEL, REDO, UNDO, Core, Detail, Index, Item, Text, cut_start, wrap


class FormPart(Core):
    """A part of App, see core.py."""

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
        block = next(b for b in self.file_of(line).blocks() if line is b.header or line in b.options)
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
        else:
            winner, doubt = self.verdict(doc, own, key, line, alias, blocks)
            found = origins(doc, own, key, alias, blocks) if not winner and (not line or adds_up(key)) else []
            found += [ln for ln in (winner, doubt) if ln]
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
            own = next((ln for ln in b.options if ln.key == key), None)
            if own and (not adds_up(key) or leaves_out(b, alias)):
                winner = loses_to(self.doc, b, own, alias, others)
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

    def ignored(self, line: Line, winner: Line, doc: Document, pattern: str = "", alias: str = "") -> tuple[Text, str]:
        """standing() for a line when ssh goes by winner instead. pattern is what leaves alias out, if that's why."""
        name = self.line_name(winner, doc)
        if pattern:
            more, why = LEAVES_IT_OUT.format(pattern=pattern), PATTERN_LEAVES_HOST_OUT.format(pattern=pattern, alias=alias)
        elif not beats(line, line):
            more = SSH_USES_SEE_LINE.format(value=winner.value, line_name=name)
            why = NONE_IS_LIKE_NOT_SET.format(place=self.place(winner, doc), keyword=winner.keyword, value=winner.value)
        else:
            more, why = SEE_LINE_NAME.format(line_name=name), self.shadow_text(winner, line.key, doc)
        return [(IGNORED, self.warn), (Detail(more), self.warn)], SHADOW_TEXT_L_GOES_THERE.format(shadow_text=why)

    def verdict(self, doc: Document, block: Block, key: str, line: Line | None, alias: str | None,
                blocks: list[Block]) -> tuple[Line | None, Line | None]:
        """The line that's sure to beat this one, or else one that may change what counts here. As for standing()."""
        winner = loses_to(doc, block, line, alias, blocks) if line else None
        doubts = self.reading().doubts(doc, block, key, alias)
        if not line or not winner:  # if it's this line itself that a Match leads to, it's the same either way
            return None, next((ln for ln in doubts if ln is not line), None)
        # what comes behind a none of ours isn't settled if a Match has a say
        if leaves_out(block, alias) or not doubts or beats(line, line) and all(ln is not line and ln.key == key for ln in doubts):
            return winner, None
        # it can win after all if a Match leads to it earlier, or to one that beats the winner and not ours
        return None, winner if doubts[0] is line else doubts[0]

    def standing(self, doc: Document, block: Block, key: str, line: Line | None, alias: str | None,
                 blocks: list[Block]) -> tuple[Text, str]:
        """What's behind a value in a row, and why. Both empty if nothing's wrong with it.

        line is the row's own, None if the value comes from elsewhere or there's none. block is the one of doc it's in,
        and blocks is near()'s.
        """
        winner, doubt = self.verdict(doc, block, key, line, alias, blocks)
        if line and winner:
            return self.ignored(line, winner, doc, leaves_out(block, alias), alias or "")
        if not doubt or block.kind == "match":  # that one says itself that it's a Match
            return "", ""
        place = self.place(doubt, doc)
        if doubt.key == "include":
            why = INCLUDE_MAY_SET_IT.format(place=place) if set(doubt.value) & ONLY_SSH else MAY_NOT_GET_HERE.format(place=place)
        elif line and doubt is loses_to(doc, block, line, alias, blocks):
            why = THAT_COUNTS_UNLESS_MATCH.format(place=place, keyword=doubt.keyword, value=doubt.value)
        elif doubt.kind == "option" and doubt.key in (key, RIVAL.get(key)):
            why = MATCH_MAY_SET_IT.format(place=place, keyword=doubt.keyword, value=doubt.value)
        else:
            why = SECOND_PASS_MAY_SET_IT.format(place=place)
        return [(NOT_CERTAIN, self.warn), (Detail(SEE_LINE_NAME.format(line_name=self.line_name(doubt, doc))), self.warn)], \
            SHADOW_TEXT_L_GOES_THERE.format(shadow_text=why)

    def field_row(self, doc: Document, block: Block, field: Field, alias: str | None, known: bool,
                  blocks: list[Block]) -> tuple[Text, Text, str]:
        """Value, status and help. Without known only some hosts get to block's file, so there's nothing to compare to."""
        if isinstance(block, MarkedBlock):
            return self.marked_row(block, field)

        def show(values: list[str]) -> str:
            return ", ".join(os.path.basename(v) if field.type == "keys" else v for v in values)

        values = get_values(block, field.key)
        others, where = inherited(doc, block, field.key, alias, blocks) if known else ([], "")
        own = next((ln for ln in block.options if ln.key == field.key), None)
        status, why = self.standing(doc, block, field.key, own, alias, blocks)
        if not values:
            mark = "[-] " if field.type == "bool" else ""
            help = field.help
            if mark and known and not alias and not others and block.kind == "host":
                help = NOT_SET_HERE_OTHERS_MAY.format(help=help)
            elif mark and known:
                behind = "" if others else self.system_wide(alias).get(field.key, "")
                help = NOT_SET_HERE_SO_SSH.format(behind=VALUE_FROM_BLOCK.format(value=others[0], block=where) if others else behind or ITS_DEFAULT, l_goes_there=L_GOES_THERE if others and not why else '', help=help)
            elif others and not why:
                help = L_GOES.format(help=help)
            return [(MARK_OTHERS.format(mark=mark, others=show(others), where=where) if others else mark, self.dim)], status, why + help
        shown = show(values)
        if field.type == "bool":
            shown = {"yes": "[*] ", "no": "[ ] "}.get(values[0], "") + shown
        text: Text = [(shown, curses.A_BOLD)]
        missing = [v for v in values if key_missing(v)] if field.type == "keys" else []
        if adds_up(field.key):
            tail = [] if isinstance(status, str) else list(status)
            tail += [(NOT_FOUND_PART, self.bad)] * bool(missing)
            if missing and len(values) > 1:
                tail.append((Detail(MISSING_ONES.format(missing=show(missing))), self.bad))
            if others:
                tail += [(N_OTHERS.format(others=len(others)), self.dim), (Detail(OTHERS_FROM_WHERE.format(where=where)), self.dim)]
            return text, tail, why + \
                (L_GOES_TO_OTHERS if others and not why else "") + field.help
        return text, status, why + field.help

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
                    status: Text = ""
                    why = ""
                    if isinstance(own, MarkedBlock):
                        winner = None if adds_up(line.key) else next(iter(self.marked_causes(own, line.key)), None) or (
                            same[0] if line is not same[0] else None)
                        doubted = [a for a, b in own.each if self.reading().doubts(doc, b, line.key, a)]
                        if winner:
                            status, why = self.ignored(line, winner, doc)
                        elif doubted:
                            status = [(NOT_CERTAIN_ON.format(names=len(doubted)), self.warn)]
                            why = ON_MATCH_MAY_CHANGE_IT.format(which=self.which(doubted, own.each))
                    else:
                        status, why = self.standing(doc, own, line.key, line, alias, blocks)
                    row(field.label if field else line.keyword, line.value, field.name if field else line.keyword,
                        why + describe(line.keyword.replace('"', "")),
                        edit,
                        lambda: self.removed(
                            self.remove(i, line.key, next(n for n, ln in enumerate(same) if ln is line), alias),
                            f"{line.keyword} {line.value}"),
                        status, [line])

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
