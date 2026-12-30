"""The screen with what ssh will really do for a host."""
from __future__ import annotations

import curses
import os
import shlex
from contextlib import suppress
from typing import Callable

from ..check import find_token, ssh_command
from ..effective import Effective, Origin, Rejected, Setting, effective, fill_tokens, system_config, with_system
from ..hosts import alias_error, host_matches, name_refused
from ..includes import read_document, ssh_home
from ..keys import key_missing
from ..model import FIELD, RAW_KEYS, Block, Document, describe
from ..screen import cells, fit, pad, tilde
from ..ssh import NotChecked
from ..text import *
from .core import ENTER, ESC, LABEL, Core, Detail, Item, Text, cut_start, wrap


class EffectivePart(Core):
    """A part of App, see core.py."""

    # what ssh would really do

    tried = ""  # last name they asked about

    def view(self, alias: str | None, block: Block | None = None) -> None:
        """Everything ssh ends up with for one host. Without an alias, ask for a name to try.

        block is where they came from, to warn when the name they type doesn't match it.
        """
        name = alias or self.name_to_try(block)
        if not name:
            return
        looked = self.look_up(name, bool(alias))
        if not looked:
            return
        note = ""
        if block and block.kind == "host" and not host_matches(block.patterns, name.rpartition("@")[2]):
            note = DOESNT_MATCH_SO_NOTHING.format(name=name, patterns=' '.join(block.patterns))
        at, find, typing = 0, "", False
        with self.layer():
            while True:
                items, origins = looked
                at = min(at, len(items) - 1)
                wide = max(20, self.scr.getmaxyx()[1] - 3)
                rows = max(len(wrap(i.help, wide)) for i in items if isinstance(i.help, str))  # they all are

                def matches() -> list[int]:
                    """Rows to jump to, the ones with a matching name first."""
                    want = find.lower()
                    names = [i for i, x in enumerate(items) if want in f"{x.text[0][0]} {x.caption}".lower()]
                    return names + [i for i, x in enumerate(items) if i not in names
                                    and want in f"{x.text[1][0]} {x.help}".lower()]

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with where the selected value comes from at the bottom."""
                    assert item  # there's always the command
                    footer = ENTER_DONE_CTRL_U_CLEAR if typing else \
                        ENTER_WHOLE_VALUE_FIND_L.format(n_next=N_NEXT if find else '')
                    unsaved = WITH_YOUR_UNSAVED_CHANGES \
                        if self.modified() else ""
                    y, height = self.frame(WHAT_SSH_WILL_DO.format(target=tilde(self.store.target), name=name), footer,
                                           note or unsaved, item.caption, item.help, rows)
                    if typing:
                        width = self.scr.getmaxyx()[1]
                        self.put(1, " " * (width - 1))
                        x = self.put(1, FIND_PART, self.accent, 1)
                        x = self.put(1, cut_start(find, width - x - 12), 0, x)
                        self.caret = 1, x
                        self.put(1, "" if matches() else NO_MATCH, self.warn, x)
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, key = self.menu(items, paint, at, typing)
                if typing:
                    if key == ESC or key in ENTER:
                        typing = False
                    elif self.typed(find, key) != find:
                        find = self.typed(find, key)
                        at = next(iter(matches()), at)
                elif key == ESC:
                    return
                elif key == "/":
                    find, typing = "", True
                elif key == "n" and find:
                    hits = matches()
                    if not hits:
                        self.message(NOTHING_MATCHES_FIND.format(find=find))
                    else:
                        at = hits[(hits.index(at) + 1) % len(hits)] if at in hits else hits[0]
                elif key == "l":
                    before = self.reading()
                    self.show_origin(origins[at], name)
                    if self.reading() is not before:
                        looked = self.look_up(name, bool(alias))
                        if not looked:
                            return
                elif key in ENTER or key == " ":
                    item = items[at]
                    assert isinstance(item.help, str)
                    self.confirm(item.text[0][0].strip(), [item.text[1][0].strip() or NOT_SET, "", item.help],
                                 {"c": CLOSE})

    def look_up(self, name: str, listed: bool) -> tuple[list[Item], list[Origin | None]] | None:
        """What v shows, and the line behind each row. None with the reason on screen if ssh won't say.

        listed: name is a host from the list, not one they typed.
        """
        try:
            found = self.effective(name)
        except (NotChecked, ValueError) as e:  # ValueError is a NUL in the alias
            self.message(CANT_SHOW_WHAT_SSH_WOULD.format(e=e))
            return None
        except Rejected as e:
            if "jumphost loop" in e.args[0].text:
                self.message(SSH_WONT_CONNECT_TO.format(name=name, name2=name), bad=True)
                return None
            if e.args[0].text == name_refused(name):
                self.message(e.args[0].text, bad=True)
                return None
            p = find_token(self.main, e.args[0]._replace(alias=name.rpartition("@")[2]))
            if p.text.startswith("RefuseConnection: "):
                self.message(SSH_WONT_CONNECT_TO_REFUSECONNECTION.format(name=name, partition=p.text.partition(': ')[2]))
                return None
            self.message(SSH_REJECTS_THIS_CONFIG.format(blame=self.blame(p)[0]), bad=True)
            return None
        return self.view_items(found, listed)

    def show_origin(self, origin: Origin | None, name: str) -> None:
        """Go to the line a value comes from, or say why we can't. name is the host v was looking at."""
        doc = None
        if origin:
            doc = self.main if origin.path is None else next(
                (s.doc for s in self.sources if s.path == origin.path), None)
        # ssh's view read the files again, so find the same line in ours
        line = doc.lines[origin.lineno - 1] if doc and origin and origin.lineno <= len(doc.lines) else None
        if not origin:
            self.message(NO_LINE_SETS)
        # not the line ending: with_system() gives our last line one if it has none
        elif not doc or not line or line.raw.rstrip("\r\n") != origin.line.raw.rstrip("\r\n") or line.kind != "option":
            self.message(THATS_WHICH_ISNT_PART.format(origin_text=self.origin_text(origin)))
        else:
            self.show_line(doc, line, name.rpartition("@")[2], WHAT_SSH_WILL_DO_FOR.format(name=name))

    def name_to_try(self, block: Block | None) -> str | None:
        """Ask for a name to look up. Starts with the last one if it fits block. None if they back out."""
        fits = block and block.kind == "host" and host_matches(block.patterns, self.tried.rpartition("@")[2])
        name: str | None
        name = self.tried if fits or not block or block.kind != "host" else ""
        while True:
            name = self.prompt(WHAT_WOULD_SSH_DO, name, HOST_WORD,
                               THIS_ISNT_SINGLE_HOST)
            if not name:
                return None
            if "://" in name or alias_error(name.rpartition("@")[2]):
                self.message(JUST_ONE_NAME_WAY_YOUD)
                continue
            self.tried = name
            return name

    def effective(self, name: str, saved: bool = False) -> Effective:
        """What ssh would do with name, unsaved edits and the system-wide config included.

        saved leaves the edits out and goes by the file on disk, like ssh itself.
        Raises NotChecked, Rejected, or ValueError for a NUL in name.
        """
        doc, agreed, data = self.main, self.agreed, None
        if saved:
            try:
                data = self.config.live()  # once, so what we judge is what ssh gets to see
            except OSError as e:
                raise NotChecked(CANT_READ_CONFIG.format(strerror=e.strerror)) from None
            doc, agreed = Document.from_bytes(data), self.trust(data, read_document)
        # with -F ssh skips the system-wide file, so ours have to go in one
        system = None if self.config_arg else system_config()
        both = with_system(doc, system, os.path.join(ssh_home(), ".ssh")) if system else None
        if both:
            doc, data = both, both.to_bytes()
        unread = "" if both else system or ""
        try:
            if saved:
                assert data is not None
                path = self.config._temp(data, os.path.dirname(self.config.copy))
                try:
                    return effective(path, doc, name, agreed, unread)
                finally:
                    with suppress(OSError):
                        os.unlink(path)
            with self.whole(data) as (path, real):
                try:
                    return effective(path, doc, name, agreed, unread, self.read_file)
                except Rejected as e:
                    raise Rejected(e.args[0]._replace(text=real(e.args[0].text))) from None
        except OSError as e:
            raise NotChecked(CANT_WRITE_WORKING_COPY_STRERROR.format(strerror=e.strerror)) from None

    def origin_text(self, origin: Origin | None, short: bool = False) -> str:
        """Where a line is, in words. short leaves out the host if it's in another file. Empty without an origin."""
        if not origin:
            return ""
        block = origin.block
        # a Match has no patterns, so its conditions say which one it is
        under = MATCH_VALUE.format(value=block.header.value) if block.kind == "match" and block.header else \
            HOST_PATTERNS.format(patterns=' '.join(block.patterns))
        name = TOP_OF_FILE_3 if block.kind == "preamble" else DEFAULTS if block.patterns == ["*"] else under
        if not origin.path:
            return NAME_LINE_LINENO.format(name=name, lineno=origin.lineno)
        file = tilde(origin.path)
        return NAME_LINE_LINENO.format(name=file, lineno=origin.lineno) if short else \
            NAME_LINE_LINENO.format(name=file, lineno=origin.lineno) + ("" if block.kind == "preamble" else UNDER_UNDER.format(under=under))

    def view_items(self, found: Effective, listed: bool) -> tuple[list[Item], list[Origin | None]]:
        """The rows for v, and the line behind each: the way there, then what's not ssh's default, then the rest.

        listed is as for look_up().
        """
        items: list[Item] = []
        origins: list[Origin | None] = []
        by_key: dict[str, list[Setting]] = {}
        for s in found.settings:
            by_key.setdefault(s.key, []).append(s)

        def add(head: str, label: str, value: str, name: str, help: str, tail: Text = "",
                origin: Origin | None = None, strong: bool = True) -> None:
            """One row. name goes in the rule at the bottom, strong is for values that aren't just the default."""
            if origin:
                raw = origin.line.raw.strip()
                help = FROM_ORIGIN_TEXT_RAW_HELP.format(origin_text=self.origin_text(origin), raw=raw if cells(raw) <= 120 else fit(raw, 120) + '...', help=help)
                tail = ([] if isinstance(tail, str) else tail) + [(Detail(FROM_ORIGIN_TEXT.format(origin_text=self.origin_text(origin, True))), self.dim)]
            items.append(Item([(pad(label, LABEL - 1) + " ", 0), (value, curses.A_BOLD if strong else self.dim)],
                              head, name, help, tail))
            origins.append(origin)

        def one(key: str) -> Setting:
            """The first value, an empty one if ssh has none."""
            return by_key.get(key, [Setting(key, "", None, None)])[0]

        # the way there, in the order ssh goes about it
        head = CONNECTING_TO.format(name=found.name)
        command = " ".join(map(shlex.quote, ssh_command(found.name, self.config_arg)))
        add(head, COMMAND, command, COMMAND,
            WHAT_SSHCFG_RUNS if listed
            else WHAT_YOUD_TYPE_TO_CONNECT)
        address, user, port = one("hostname"), one("user"), one("port")
        bare = found.name.rpartition("@")[2]
        add(head, ADDRESS, address.value, "HostName", FIELD["hostname"].help,
            [(NAME_ITSELF, self.dim), (Detail(NO_ADDRESS_IS_SET), self.dim)] if not address.origin and address.value == bare else "",
            address.origin)
        if found.lookup:
            add(head, NAME_LOOKUP, SSH_ASKS_DNS_FIRST, found.lookup.line.keyword,
                SSH_MAY_SWAP_NAME, [(NOT_DONE_HERE, self.warn)], found.lookup)
        add(head, USER, user.value, USER, FIELD["user"].help,
            [(YOUR_NAME_ON_THIS_MACHINE, self.dim)] if user.default is None else "", user.origin)
        add(head, PORT, port.value, PORT, FIELD["port"].help,
            [(DEFAULT_PART, self.dim)] if port.default is None and not port.origin else "", port.origin)
        self.view_route(found, head, one, add)
        self.view_keys(found, head, by_key, add)
        if found.unread:
            add(head, NOT_INCLUDED, tilde(found.unread), "",
                SSH_READS_THIS_SYSTEM_WIDE, [(SYSTEM_WIDE_SETTINGS, self.warn)])
        if found.unsure:
            add(head, SOURCES, UNKNOWN_WORD, "Include", CONFIG_HAS_INCLUDE_ONLY_SSH)

        shown = {"hostname", "user", "port", "proxyjump", "proxycommand", "identityfile", "certificatefile"}
        rank = {f.key: n for n, f in enumerate(FIELDS)}
        rest = sorted((s for s in found.settings if s.key not in shown),
                      key=lambda s: (s.default is None, rank.get(s.key, len(rank)), "" if s.key in rank else s.key))
        # ssh takes a keyword in quotes, they're not part of its name
        words = {ln.key: ln.keyword.replace('"', "") for d in [self.main] + [s.doc for s in self.sources]
                 for ln in d.lines if ln.keyword}
        for s in rest:
            field = FIELD.get(s.key)
            help = describe(words.get(s.key, s.key))
            if s.key not in found.values:
                help = SSH_DOESNT_REPORT.format(help=help)
            elif s.default is not None:
                usual = ", ".join(self.view_value(s.key, v) for v in s.default) or NOTHING
                if not field and cells(usual) <= 60:
                    help = SSHS_OWN_DEFAULT_IS.format(usual=usual, help=help)
                if not s.origin and not found.unsure:
                    help = SSHCFG_CANT_TELL_WHICH_LINE.format(help=help)
            keyword = field.name if field else words.get(s.key, s.key)
            add(EVERYTHING_ELSE_SAME_AS_SSHS if s.default is None else DIFFERENT_FROM_SSHS_DEFAULTS,
                field.label if field else keyword, self.view_value(s.key, s.value), keyword, help, "", s.origin,
                s.default is not None)
        return items, origins

    @staticmethod
    def view_value(key: str, value: str) -> str:
        """ssh's spelling, in the form's words."""
        if key in RAW_KEYS:
            return value
        if key in ("connecttimeout", "serveraliveinterval", "controlpersist", "addkeystoagent") and \
                value.isdigit() and int(value):
            return VALUE_SECONDS.format(value=value)
        return {"true": "yes", "false": "no"}.get(value, value)

    def view_route(self, found: Effective, head: str, one: Callable[[str], Setting],
                   add: Callable[..., None]) -> None:
        """Rows for the jump hosts and the proxy command.

        head is the section they go in, one and add are view_items()'s.
        """
        jump, command = one("proxyjump"), one("proxycommand")
        for n, hop in enumerate(found.hops, 1):
            where = f"[{hop.address}]" if ":" in hop.address else hop.address
            text = hop.name + (f"  ({hop.user}@{where}:{hop.port})" if where else "")
            help = STOP_OF_ON_WAY_THERE.format(n=n, hops=len(found.hops)) if len(found.hops) > 1 else ""
            tail = []
            if hop.circle:
                tail = [(GOES_IN_CIRCLES, self.bad)]
                help += IS_REACHED_THROUGH_WHICH_ITSELF.format(owner=hop.owner, name=hop.name)
            elif not where:
                tail = [(COULDNT_LOOK_IT_UP, self.warn)]
            elif hop.command:
                help += SSH_GETS.format(command=hop.command)
            if hop.owner != found.name:
                help += ITS_HERE_BECAUSE.format(owner=hop.owner)
                if not tail:
                    tail = [(TO_REACH.format(owner=hop.owner), self.dim)]
            add(head, JUMP_THROUGH if n == 1 else THEN_THROUGH, text, "ProxyJump", help + FIELD["proxyjump"].help,
                tail, jump.origin if hop.owner == found.name else None)
        if command.value:
            add(head, PROXY_COMMAND, command.value, "ProxyCommand", FIELD["proxycommand"].help, "", command.origin)

    def view_keys(self, found: Effective, head: str, by_key: dict[str, list[Setting]],
                  add: Callable[..., None]) -> None:
        """Rows for what ssh logs in with, in the order it tries them.

        head is the section they go in, by_key found.settings by option. add is view_items()'s.
        """
        def value(key: str, default: str = "") -> str:
            return found.values.get(key, [default])[0]

        help = FIELD["identityfile"].help
        methods = value("preferredauthentications")
        why = IS_OFF.format(label=FIELD['pubkeyauthentication'].label) if value("pubkeyauthentication") in ("no", "false") else \
            LEAVES_OUT_PUBLICKEY.format(label=FIELD['preferredauthentications'].label) \
            if methods and "publickey" not in methods.split(",") else ""
        if why:
            add(head, KEYS_WORD, NONE_TRIED.format(why=why), "IdentityFile", SSH_WONT_LOG.format(help=help))
            return

        def state(path: str) -> str:
            """What's wrong with a key file: "half" with only its .pub, or "gone". Empty if it's there or we can't tell."""
            real = fill_tokens(path, found.name, found.values)
            if real is None or not key_missing(real):
                return ""
            return "gone" if key_missing(real + ".pub") else "half"

        tails: dict[str, Text] = {"": "", "half": [(ONLY_PUB_IS_HERE, self.warn)],
                                  "gone": [(NOT_FOUND_PART, self.bad)]}

        only = value("identitiesonly") in ("yes", "true")
        socket = value("identityagent") or os.environ.get("SSH_AUTH_SOCK", "")
        name = "SSH_AUTH_SOCK" if socket == "SSH_AUTH_SOCK" else socket[1:].strip("{}") if socket.startswith("$") else ""
        if name and not os.environ.get(name):
            add(head, KEYS_IN_YOUR_AGENT, NONE_ISNT_SET.format(name=name), "IdentityAgent", SSH_FINDS_AGENT + FIELD["identityagent"].help)
        elif socket and socket.lower() != "none":
            socket = os.environ[name] if name else socket
            gone = socket.startswith(("/", "~")) and key_missing(socket)
            add(head, KEYS_IN_YOUR_AGENT, FIRST_BUT_ONLY_ONES_BELOW if only else FIRST_ALL_OF_THEM,
                "IdentityAgent", KEYS_SSH_AGENT + FIELD["identityagent"].help,
                [(NO_AGENT_THERE, self.warn)] if gone else "")
        for s in by_key.get("certificatefile", []):
            add(head, CERTIFICATE, s.value, "CertificateFile", GOES_TOGETHER_WITH_ITS_KEY,
                tails[state(s.value)], s.origin)
        keys = [s for s in by_key.get("identityfile", []) if s.value.lower() != "none"]
        standard = bool(keys) and keys[0].default is None and not keys[0].origin
        if standard:
            names = ", ".join(s.value for s in keys)
            help = NO_KEY_IS_SET_SO.format(names=names, help=help)
            keys = [s for s in keys if not key_missing(s.value)]
        for n, s in enumerate(keys, 1):
            wrong = state(s.value)
            about = {"": "", "half": SSH_CAN_USE,
                     "gone": SSH_SKIPS_IT_FILE_ISNT}[wrong]
            add(head, KEY_N.format(n=n), s.value, "IdentityFile", about + help,
                tails[wrong] or ([(STANDARD_NAME, self.dim)] if standard else ""), s.origin)
        if not keys:
            add(head, KEY_FILES, NONE_NO_STANDARD_KEY_EXISTS if standard else "none", "IdentityFile", help)
