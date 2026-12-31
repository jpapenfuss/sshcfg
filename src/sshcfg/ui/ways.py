"""The screen for connecting another way."""
from __future__ import annotations

import curses
import os
import re
import signal
import time
from contextlib import suppress

from ..check import check_value
from ..commands import user_fills_in
from ..hosts import _HOP, few, find_shadow, get_values, hops, inherited, tidy_forward
from ..includes import Row, read_document
from ..keys import find_keys, known_users
from ..model import FIELD, Document
from ..problems import jumps_to_none
from ..screen import cells, clean, column_widths, pad, tilde
from ..text import *
from ..ways import FORWARDS, NO_CONFIG, Plan, Way, Ways, no_address, osc52, run_here, way_forward, way_text
from .core import ENTER, ESC, LABEL, Core, Item, Text, cut, wrap


class WaysPart(Core):
    """A part of App, see core.py."""

    # another way to connect

    def connect_ways(self, row: Row) -> None:
        """Connect to row as somebody else, with another key and so on. Only this time, unless they ask to keep it."""
        if not row.alias:
            hint = "" if row.block.kind == "match" else PRESS_E_TO_EDIT
            self.message(CANT_CONNECT_IT_ISNT_SINGLE.format(label=row.label, hint=hint))
            return
        ready = self.saved_for_ssh(row, GO_ON)
        if not ready or not ready.alias:
            return
        row = ready
        assert row.alias
        if self.bad_name(row):
            return
        try:
            data = self.config.live()
            saved = Document.from_bytes(data)
        except OSError as e:
            self.message(CANT_READ_CONFIG_STRERROR.format(strerror=e.strerror))
            return
        ways, way, at = Ways(saved, self.config_arg, row.alias, self.trust(data, read_document)), Way(), 0
        with self.layer():
            while True:
                if ways.commands and way not in ways.plans:  # ssh -G reads it again for every new plan
                    with suppress(OSError):
                        ways.commands = bool(self.trust(self.config.live(), read_document))
                row = self.way_row(row)
                plan, keeps = ways.plan(way), bool(self.way_keeps(row, way))
                rows = self.way_items(ways, way)
                names, items = [name for name, _ in rows], [item for _, item in rows]

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with the command right below it."""
                    name = next(n for n, x in rows if x is item)
                    footer = ENTER_C_COPY_COMMAND.format(start_change=START if name == 'go' else CHANGE) + \
                        X_AS_IN_CONFIG * bool(getattr(way, name, "")) + P_PUT_IN_CONFIG * keeps + ESC_BACK_PART
                    assert item
                    y, height = self.frame(ANOTHER_WAY.format(target=tilde(self.store.target), alias=ways.alias), footer,
                                           ONLY_THIS_TIME_CONFIG_STAYS, item.caption, item.help, 2)
                    return self.way_command(plan, y, height, len(items) + 4)

                at, key = self.menu(items, paint, at)
                name = names[at]
                if key == ESC:
                    return
                if key in ENTER and name == "go":
                    self.way_start(ways.alias, way, plan, bool(way.port) or self.has_forwards(ways))
                    if keeps and not self.note:
                        self.message(IF_YOU_NEED_THIS_AGAIN)
                elif key in ENTER or key == " ":
                    after = self.way_change(name, ways, way)
                    if key in ENTER and after != way:
                        at = 0  # so the next Enter starts it. Space stays, to change more
                    way = after
                elif key == "x" and hasattr(way, name):
                    way = way._replace(**{name: type(getattr(way, name))()})
                elif key == "c":
                    self.way_copy(plan)
                elif key == "p":
                    self.way_keep(row, way)

    def way_command(self, plan: Plan, y: int, height: int, wanted: int) -> tuple[int, int, int, int]:
        """Draw the command at the bottom of the body, whatever the size. Returns where the list goes, as for menu().

        y and height are the body's, wanted is how many rows the list could use.
        """
        w = self.scr.getmaxyx()[1]
        command: list[Text] = [[(part, curses.A_BOLD)] for part in wrap(way_text(plan.args), w - 3)]
        said = [(SSH_WONT_TAKE.format(error=plan.error), self.bad)] * bool(plan.error)
        said += [(n, self.warn) for n in plan.notes]
        more: list[Text] = [[(part, color)] for text, color in said for part in wrap(text, w - 3)]
        room = max(1, height - 1 - min(wanted, max(3, height // 2)))
        more = more[:max(0, room - 1)]  # a warning matters more than the end of the command
        if len(command) > room - len(more):
            short = C_SHOWS
            command = command[:room - len(more)]
            command[-1] = cut(command[-1], w - 3 - len(short)) + [(short, self.dim)]
        top = y + height - len(command) - len(more)
        self.put(top - 1, self.h * (w - 2), self.dim, 1)
        self.put(top - 1, COMMAND_PART, self.dim, 3)
        for i, line in enumerate(command + more):
            self.put(top + i, line, 0, 1)
        return y, 1, max(1, top - 1 - y), w - 2

    @staticmethod
    def has_forwards(ways: Ways) -> bool:
        """Whether the config opens any for this host. True if ssh won't say, so nobody gets stopped for that."""
        return bool(ways.why) or any(k in ways.now for k in FORWARDS) or \
            ways.now.get("clearallforwardings", ["no"])[0] in ("yes", "true")  # then ssh -G hides them

    def way_items(self, ways: Ways, way: Way) -> list[tuple[str, Item]]:
        """The rows and what each is about: go, a do: and how, or a field of Way."""
        rows: list[tuple[str, Item]] = []
        now, here = ways.now, JUST_THIS_TIME
        user, jump = now.get("user", [""])[0], now.get("proxyjump", [""])[0]
        via = jump or ITS_PROXY_COMMAND * ("proxycommand" in now)
        keys = [os.path.basename(k) for k in now.get("identityfile", []) if k.lower() != "none"]
        with_keys = SSHS_STANDARD_ONES if now.get("identityfile") == ways.usual.get("identityfile") else few(keys) or "none"

        how = [AS_USER.format(user=way.user or user)] * bool(way.user or user)
        how += [WITH_KEY.format(key=os.path.basename(way.key))] * bool(way.key)
        how += [DIRECTLY] * (way.jump == "none") or [THROUGH_JUMP.format(jump=way.jump or via)] * bool(way.jump or via)
        start, then = {
            "connect": (CONNECT, LOGGING_OUT_BRINGS_YOU_BACK),
            "run": (RUN_IT, WHEN_ITS_DONE_YOU_SEE),
            "browse": (BROWSE_FILES, LS_AND_CD_LOOK_AROUND),
            "forward": (OPEN_FORWARDS, THEY_STAY_OPEN_UNTIL)}[way.do]
        rows.append(("go", Item([(start, curses.A_BOLD)], "", start,
                                LOGS_IN.format(it=' '.join([ways.alias, *how]), then=then))))

        own = now.get("remotecommand", ["none"])[0]
        ports = [f"{k.replace('forward', '')} {v}" for k in FORWARDS for v in now.get(k, [])]
        for do, label, extra, help in (
                ("connect", CONNECT_AS_USUAL, "",
                 SHELL_ON_SERVER if own == "none" else RUNS_THATS_IN_CONFIG.format(own=own)),
                ("run", RUN_ONE_COMMAND, way.command, RUNS_ONE_COMMAND_ON_SERVER),
                ("browse", BROWSE_FILES, "", STARTS_SFTP_TO_LOOK_AROUND),
                ("forward", ONLY_ITS_FORWARDS, "", NO_SHELL_ONLY_FORWARDS + (
                    IN_CONFIG.format(ports=', '.join(ports)) if ports else
                    "" if self.has_forwards(ways) else CONFIG_HAS_NONE))):
            on = way.do == do
            text: Text = [(f"({'*' if on else ' '}) {label}", 0), (f"  {extra}" * (on and bool(extra)), curses.A_BOLD)]
            rows.append((f"do:{do}", Item(text, WHAT_TO_DO, label, help)))
        if way.do == "run":
            rows.append(("terminal", Item(NEEDS_TERMINAL.format(n='*' if way.terminal else ' '), WHAT_TO_DO,
                                          NEEDS_TERMINAL_2, FOR_COMMANDS_THAT_FILL_SCREEN)))

        def setting(name: str, label: str, chosen: str, config: str, help: str) -> None:
            """A row for a field of Way. config is what goes without a choice."""
            value: list[tuple[str, int]] = [(chosen, curses.A_BOLD)] if chosen else [(config, self.dim)]
            rows.append((name, Item([(pad(label, LABEL - 1) + " ", 0), *value], here, label, help)))
        setting("user", USER, way.user, user, LOG_IN_AS_SOMEBODY_ELSE)
        setting("key", KEY, tilde(way.key), with_keys,
                LOG_IN_WITH_JUST + (
                    NEXT_TO_CONFIG_SSH_WOULD
                    if NO_CONFIG in ways.plan(way).args else ""))
        setting("jump", JUMP_THROUGH, NOTHING_DIRECTLY if way.jump == "none" else way.jump, via or NOTHING,
                GO_THROUGH_ANOTHER_HOST)
        if way.do != "browse":
            ends = re.fullmatch(r"((?:[\w.*-]+:)?\d+):([\w.-]+:\d+)", way.port)
            setting("port", FORWARD_PORT, way.port, NONE_EXTRA, (
                WHAT_CONNECTS.format(ends=ends[1], ends2=ends[2], alias=ways.alias) if ends else
                REACH_PORT_ON_SERVER)
                + FORWARDS_IN_CONFIG_OPEN_TOO)
        rows.append(("debug", Item(f"{pad(DEBUGGING_OUTPUT, LABEL - 1)} [{'*' if way.debug else ' '}]", here,
                                   DEBUGGING_OUTPUT, SSH_TELLS_WHAT_IT_DOES)))
        return rows

    def way_change(self, name: str, ways: Ways, way: Way) -> Way:
        """Ask for what a row is about. The same Way if they back out."""
        if name == "debug":
            return way._replace(debug=not way.debug)
        if name == "terminal":
            return way._replace(terminal=not way.terminal)
        if name == "user":
            return self.way_user(ways, way)
        if name == "key":
            return self.way_key(way)
        if name == "jump":
            return self.way_jump(ways, way)
        if name == "port":
            return self.way_port(way)
        do = name.rpartition(":")[2]
        if do == "run":
            said = self.prompt(COMMAND_TO_RUN_ON_SERVER, way.command, RUN_ONE_COMMAND,
                               LIKE_UPTIME_OR_DF_H)
            return way._replace(do=do, command=said) if said else way
        if do == "forward" and not way.port and not self.has_forwards(ways):
            asked = self.way_port(way)
            return asked._replace(do=do) if asked.port else way
        return way._replace(do=do) if name != "go" else way

    def way_user(self, ways: Ways, way: Way) -> Way:
        """Pick a user from the ones in the config, or type one."""
        now = ways.now.get("user", [""])[0]
        fills = user_fills_in()  # the config's spelling, and no use here if ssh fills something in
        known = [u.replace("%%", "%") if fills else u for u in known_users(self.main, self.sources)
                 if not fills or "%" not in u.replace("%%", "") and "${" not in u]
        users = list(dict.fromkeys(filter(None, [now, way.user, *known])))
        help = ONLY_THIS_TIME_X
        at = users.index(way.user or now) if way.user or now else None
        picked = self.choose(USER, users + [SOMEONE_ELSE], at, USER, help)
        if picked is None:
            return way
        user = users[picked] if picked < len(users) else self.prompt(USER, "", USER, help)
        while user and check_value("user", user):
            self.message(USER_CHECK_VALUE.format(check_value=check_value('user', user)))
            user = self.prompt(USER, user, USER, help)
        if not user:
            return way
        return way._replace(user="" if user == now else user)

    def way_key(self, way: Way) -> Way:
        """Pick one key, from ~/.ssh, the config or by path."""
        help = ONLY_THIS_KEY_GETS_OFFERED
        keys = {k.path: (k.name, k.info) for k in find_keys(os.path.expanduser("~/.ssh"))}
        for value in [v for d in [self.main] + [s.doc for s in self.sources] for b in d.blocks()
                      for v in get_values(b, "identityfile")] + [way.key]:
            path = os.path.expanduser(value)
            if path not in keys and "%" not in value and os.path.isfile(path):
                keys[path] = value if path != way.key else tilde(path), ""
        paths = list(keys)
        path = ""
        if paths:
            wide, _ = column_widths(list(keys.values()), self.scr.getmaxyx()[1] - 16)
            picked = self.choose(KEY, [f"{pad(name, wide)}  {info}".rstrip() for name, info in keys.values()]
                                 + [ENTER_PATH_END], paths.index(way.key) if way.key in paths else None, KEY, help)
            if picked is None:
                return way
            path = paths[picked] if picked < len(paths) else ""
        else:
            self.message(NO_PRIVATE_KEYS_IN_SSH_IF)
        text = "~/.ssh/"
        while not path:
            said = self.prompt(PATH_TO_PRIVATE_KEY, text, KEY, help)
            if not said:
                return way
            text = said
            said = re.sub(r"^~/\.ssh/(?=[~/])", "", said)  # typed after the prefill
            full = os.path.abspath(os.path.expanduser(said))
            if "${" in full:
                self.message(SSH_WOULD_FILL)
            elif said.endswith("/") or os.path.isdir(full):
                self.message(THATS_FOLDER_ADD_KEYS_FILE)
            elif not os.path.isfile(full):  # ssh would shrug and offer the others
                self.message(THERES_NO_FILE.format(full=tilde(full)))
            else:
                path = full
        if path.endswith(".pub"):
            self.message(THATS_PUBLIC_HALF)
        return way._replace(key=path)

    def way_jump(self, ways: Ways, way: Way) -> Way:
        """Pick a host to go through, or none."""
        used = {h for b in self.doc.blocks() for v in get_values(b, "proxyjump") for h in hops(v)}
        hosts: dict[str, str] = {}  # address by alias
        for r in self.rows:
            if r.alias and r.alias != ways.alias:
                hosts[r.alias] = hosts.get(r.alias) or r.hostname
        names = sorted(hosts, key=lambda n: n not in used)  # bastions first
        wide = min(max(map(cells, names), default=0), 30)
        now = ways.now.get("proxyjump", [""])[0]
        options = {"none": NOTHING_DIRECTLY} if now or way.jump or "proxycommand" in ways.now or ways.why else {}
        options.update({v: v for v in (now, way.jump) if v and v != "none"})
        options.update({n: f"{n}{' ' * (wide - cells(n))}  {hosts[n]}".rstrip() for n in names})
        help = ONLY_THIS_TIME_JUMP_HOST
        values = list(options)
        at = values.index(way.jump or now) if way.jump or now else None
        picked = self.choose(JUMP_THROUGH, [*options.values(), SOMEWHERE_ELSE], at, JUMP_THROUGH, help)
        if picked is None:
            return way
        jump = values[picked] if picked < len(values) else ""
        while not jump:
            jump = self.prompt(JUMP_THROUGH, "", JUMP_THROUGH, ADDRESS_OR_USER_ADDRESS_PORT) or ""
            if not jump:
                return way
            if jump.startswith("-") or not all(m and m[3] for m in map(_HOP.fullmatch, jump.split(","))) or " " in jump:
                self.message(THATS_NOT_JUMP_HOST_TYPE)
                jump = ""
        return way._replace(jump="" if jump == now else jump)

    def way_port(self, way: Way) -> Way:
        """Ask for a port to forward."""
        text = way.port
        while True:
            said = self.prompt(FORWARD_PORT, text, FORWARD_PORT,
                               N_5432_MAKES_SERVERS_PORT)
            if not said:
                return way
            text = said
            try:
                port = way_forward(said)
            except ValueError as e:
                self.message(str(e))
                continue
            return way._replace(port=port, do="connect" if way.do == "browse" else way.do)

    def way_start(self, alias: str, way: Way, plan: Plan, forwards: bool) -> None:
        """Hand the terminal to the command and come back when it's done. forwards: there's something to open."""
        if plan.error:
            self.message(SSH_WONT_TAKE.format(error=plan.error), bad=True)
            return
        if way.key and not os.path.isfile(way.key):
            self.message(IS_GONE_AND_WITHOUT.format(key=tilde(way.key)))
            return
        if way.do == "forward" and not forwards:
            self.message(THERES_NOTHING_TO_OPEN_PICK)
            return
        assert self.recent
        self.recent.used(alias)
        patience = self.may_flash(alias)
        try:
            with self.outside() as hit:
                if way.do == "forward":
                    print(FORWARDS_FOR_THEY_STAY_OPEN.format(alias=clean(alias)), flush=True)
                start = time.monotonic()
                status = run_here(plan.args)
                # ssh says 255 for a Ctrl-C too, and that's the way to end this one
                stopped = status in (-signal.SIGINT, 128 + signal.SIGINT) or way.do == "forward" and bool(hit)
                # going back wipes what's on the screen, so wait if there's something to read
                read = way.do in ("run", "forward") or way.debug or way.do == "browse" and status
                if (status == 255 or read or way.do == "connect" and time.monotonic() - start < patience) and not stopped:
                    ended = ENDED_WITH_STATUS.format(status=status) if status and way.do == "run" else \
                        SSH_IS_DONE if way.do == "connect" and status != 255 else ""
                    self.any_key(ENDED_PRESS_ANY_KEY.format(ended=ended))
        except OSError as e:
            self.message(CANT_RUN_ARGS_STRERROR.format(args=plan.args[0], strerror=e.strerror))

    def way_copy(self, plan: Plan) -> None:
        """Offer the command to the terminal's clipboard. Shows it too, there's no telling if that worked."""
        text = way_text(plan.args)
        if not text.isprintable():  # what they'd paste isn't what they see
            self.message(THERE_ARE_CHARACTERS)
            return
        sent = os.environ.get("TERM") not in ("linux", "dumb")  # no clipboard to speak of
        if sent:
            os.write(1, osc52(text))
        if sent and cells(text) <= self.scr.getmaxyx()[1] - 3:
            self.message(SENT_TO_YOUR_TERMINALS)
            return
        # selecting it in here would give them our line breaks
        with self.outside():
            print(f"\n{text}\n\n" + (SENT_TO_YOUR_TERMINALS_CLIPBOARD if sent else
                                     THIS_TERMINAL_HAS_NO_CLIPBOARD))
            self.any_key(PRESS_ANY_KEY_TO_GO_END)

    def way_row(self, row: Row) -> Row:
        """The same host after an edit, or a save in here."""
        same = [r for r in self.rows if r.alias == row.alias and r.source == row.source]
        return next((r for r in same if r.block.header is row.block.header), same[0] if same else row)

    def way_keeps(self, row: Row, way: Way) -> dict[str, list[str]]:
        """The options that would make way's choices stick, minus what the host has already."""
        def has(key: str) -> list[str]:
            return get_values(row.block, key)
        out: dict[str, list[str]] = {}
        if way.user:
            out["user"] = [way.user]
        if way.key:
            if [os.path.expanduser(v) for v in has("identityfile")] != [way.key.replace("%", "%%")]:
                out["identityfile"] = [tilde(way.key).replace("%", "%%")]
            out["identitiesonly"] = ["yes"]
        others = [b for b in self.near(row.doc, row.block, row.alias) if b.index != row.block.index]
        if way.jump == "none" and (jumps_to_none() or any(get_values(b, "proxycommand") for b in others)):
            out["proxycommand"] = ["none"]  # ProxyJump none doesn't stop those, see none_lets_by()
            if has("proxyjump"):
                out["proxyjump"] = []
        elif way.jump:
            out["proxyjump"] = [way.jump]
            if has("proxycommand"):
                out["proxycommand"] = []  # whichever comes first wins
        port = way.port * (way.do != "browse")  # sftp opens none, and the row for it is gone
        # it only listened on this machine, so keep it that way
        local = "localhost:" * (bool(port) and no_address(port) and self.gateway_anywhere())
        if port and tidy_forward(local + port) not in has("localforward"):
            out["localforward"] = [*has("localforward"), tidy_forward(local + port)]
        return {k: v for k, v in out.items() if v != has(k)}

    def way_keep(self, row: Row, way: Way) -> None:
        """Put the choices in the config after asking, as one edit. They still have to save it."""
        options = self.way_keeps(row, way)
        if not options:
            self.message(NOTHING_TO_PUT_IN_CONFIG)
            return
        if not any(r is row for r in self.rows):
            self.message(ISNT_IN_CONFIG_ANYMORE.format(alias=row.alias))
            return
        lines: list[Text] = []
        for key, values in list(options.items()):
            label, old = FIELD[key].label, get_values(row.block, key)
            winner = find_shadow(row.doc, row.block, key, row.alias, self.near(row.doc, row.block, row.alias))
            if values and winner and not any(winner is ln for ln in row.block.options):
                del options[key]
                lines.append(NOT_SETS_IT_FIRST.format(label=label, line_name=self.line_name(winner)))
                continue
            new = [v for v in values if v not in old]
            gone = [v for v in old if v not in values]
            instead = INSTEAD_OF.format(gone=', '.join(gone)) if gone and new else ""
            lines.append(f"{label}: {', '.join(new) or UNSET}{instead}")
        if not options:
            self.message(" ".join(str(ln) for ln in lines))
            return
        more, where = inherited(row.doc, row.block, "identityfile", row.alias, self.near(row.doc, row.block, row.alias))
        if "identityfile" in options and more:
            lines += ["", SSH_KEEPS_OFFERING_KEYS.format(where=where)]
        others = [p for p in row.block.patterns if p != row.alias]
        if others:
            lines += ["", THESE_SETTINGS_AND_CHANGES_TOO.format(others=few(others), share_shares='share' if len(others) > 1 else 'shares')]
        answer = self.confirm(PUT_THIS_IN_CONFIG.format(alias=row.alias), lines, {"y": PUT_IT, "n": CANCEL})
        if answer == "y" and self.set_on(row, options):
            if self.note and options.get("proxyjump"):
                self.check_jump(options["proxyjump"][0], kept=True)
            if not self.note:
                self.message(ITS_IN_CONFIG_NOW, good=True)
