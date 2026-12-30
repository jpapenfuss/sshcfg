"""Adding hosts, from a command or the shell history too, copying and deleting them."""
from __future__ import annotations

import os
from typing import Container, Mapping

from ..check import option_hint
from ..commands import (
    RUNS, Found, Login, add_login, add_logins, days_ago, find_login, history_files, leads_to, read_history,
    suggest_alias,
)
from ..hosts import (
    RIVAL, Edit, copy_host, delete_block, delete_lines, get_values, host_matches, inherited, jumpers, set_patterns,
)
from ..includes import Row, name_lists
from ..model import FIELD, RENAMED, Block, Line, option_key, quote_arg, split_args
from ..screen import GAP, cells, column_widths, fit, pad, tilde
from ..sharing import differences
from ..text import *
from .core import ENTER, ESC, LABEL, PREVIEW, Core, Item, Text, cut_start, wrap


class AddingPart(Core):
    """A part of App, see core.py."""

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
