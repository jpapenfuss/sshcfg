"""The keys screen."""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess

from ..effective import fill_tokens
from ..files import root_check, scratch_dir
from ..hosts import count_hosts, few, get_values, inherited
from ..includes import Row
from ..keys import (
    KEY_HEADER, KeyFile, KeyUse, PublicKey, agent_keys, has_passphrase, public_of, scan_keys, signed_for, strangers,
)
from ..model import FIELD
from ..screen import GAP, _shell, cells, clean, column_widths, pad, tilde
from ..text import *
from .core import ENTER, ESC, REDO, UNDO, Core, Item, Names, Text, wrap


class KeyScreenPart(Core):
    """A part of App, see core.py."""

    # keys

    def show_keys(self) -> None:
        """What K opens: every private key, who uses it and whether the agent has it."""
        at, on = 0, ""  # row and the key it's about, which can move to another section
        floor, ceiling = len(self.undos), (self.redos, len(self.redos))
        learned: dict[str, PublicKey] = {}  # keys without a .pub, once the agent told us
        other: dict[str | None, PublicKey] = {}  # and what the ones really are that we had to ask about
        socket, off = self.key_agent()
        held, silent = agent_keys(socket) if not off else ([], off)
        scanned, keys = None, []
        with self.layer():
            while True:
                self.floor = floor  # forms move it
                if scanned is not self.rows:
                    scanned = self.rows
                    keys = scan_keys(os.path.expanduser("~/.ssh"), self.doc, self.sources, self.rows, self.made)
                    at = next((i for i, k in enumerate(keys) if (k.path or k.value) == on), at)
                for k in keys:  # one without a .pub goes by its path, that's what ssh-add calls old ones
                    if k.path in other:
                        k.know(other[k.path])
                    k.public = k.public or learned.get(k.path or "") or next(
                        (h for h in held if k.path and h.comment == k.path and not h.certificate), None)
                # with only a certificate for a key in there it still logs in, so that's as good as the key
                plain = [k.public for k in keys if k.public] + [h for h in held if not h.certificate]
                loaded = {next((p.text for p in plain if signed_for(h, p)), h.text) for h in held}
                inside = {h.text for h in held} | loaded
                titles, lines = self.key_columns(keys, inside)
                vague = any(k.state == CANT_TELL for k in keys)
                items = [Item([(line, 0), (self.key_users(k), 0)],
                              MISSING if k.state == NOT_FOUND else
                              "" if k.uses or k.standard else NOT_USED_BY_ANY_HOST,
                              clean(k.value.replace("%%", "%")),
                              tail=[(f"  {k.state}", self.bad if k.serious else self.warn)] if k.state else "")
                         for k, line in zip(keys, lines)]
                others = len(loaded - {k.public.text for k in keys if k.public})
                wide = max(20, self.scr.getmaxyx()[1] - 3)
                room = min(8, max((len(self.key_help(k, inside, silent, vague)) for k in keys[:50]), default=0))
                marked = self.marked()

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the list, with all about the selected key at the bottom."""
                    k = next((k for k, x in zip(keys, items) if x is item), None)
                    when = ["marked" if marked else "unmarked"] if k and k.usable else []
                    if k:
                        when += ["used"] * bool(self.key_rows(k)) + ["open"] * k.fixable
                        when += ["in"] if k.public and k.public.text in inside else \
                            ["out"] * (self.key_loads(k) and not silent and not k.fixable)
                    when += ["changed"] * (len(self.undos) > floor or self.modified())
                    agent = silent or YOUR_SSH_AGENT_HOLDS_KEY.format(loaded=len(loaded) or 'no', s='s' * (len(loaded) != 1)) + (
                        NOT_FROM_THIS_LIST.format(others=others) if others else ".")
                    y, height = self.frame(TARGET_KEYS.format(target=tilde(self.store.target)), self.footer("keys", when=tuple(when)),
                                           agent, item.caption if item else "",
                                           self.key_help(k, inside, silent, vague) if k else "", room)
                    if not item:
                        self.put(y + 1, NO_PRIVATE_KEYS_IN_SSH_AND, 0, 3)
                        return y + 1, 1, height - 1, wide + 1
                    self.put(y, titles, self.dim, 3)
                    return y + 1, 1, height - 1, wide + 1

                at, key = self.menu(items, paint, at)
                now = keys[at] if keys else None
                on = (now.path or now.value) if now else ""
                if key == ESC:
                    return
                if key == "?":
                    self.show_help("keys")
                elif key == "s":
                    self.save()
                elif key in UNDO:
                    self.undo(floor)
                elif key == REDO:
                    self.redo(ceiling)
                elif key == "n":
                    made = self.new_key()
                    if made:
                        on, scanned = os.path.expanduser(made), None
                elif not now:
                    continue
                elif key in ENTER or key == " ":
                    if self.go_to_users(now):
                        return
                elif key == "h":
                    self.use_key(now)
                elif key == "f":
                    self.close_key(now)
                    scanned, self.counted = None, (None, 0, 0)
                elif key == "a":
                    if silent:
                        self.message(f"{silent} {self.agent_hint(socket, off)}".strip())
                        continue
                    before = inside
                    shown = bool(now.public and now.public.text in inside)
                    own = public_of(now.path) if now.path and not now.sure and self.key_loads(now) else None
                    if own:
                        other[now.path] = own
                        now.know(own)
                        if (now.public is not None and now.public.text in inside) != shown:  # don't do the opposite of what it said
                            self.message(PUB_BELONGS_TO_ANOTHER_KEY.format(name=now.name, name2=now.name)
                                         if shown else YOUR_SSH_AGENT_HAS_ALREADY.format(name=now.name))
                            continue
                    twin = next((k for k in keys if k is not now and shown and k.public and now.public and k.public.text == now.public.text
                                 and self.key_loads(k) and k.head != now.head), None)
                    if twin and not now.sure and self.key_loads(now) and not strangers(twin.public, twin.path and public_of(twin.path) or None):
                        self.message(PUB_AND_PUB_ARE_SAME.format(name=now.name, name2=twin.name, name3=now.name, path=_shell(tilde(now.path or ''))))
                        continue
                    if now.public and now.public.text in inside:
                        said, dropped = self.agent_drop(now, now.public, socket), True
                    else:
                        said, dropped = self.agent_add(now, socket), False
                    if said is None:
                        continue
                    held, silent = agent_keys(socket)
                    came = [h for h in held if h.text not in before and not h.certificate]
                    if now.path and now.public and len(came) == 1 and not now.sure:
                        other[now.path] = came[0]
                        now.know(came[0])
                    if now.swapped and said[1] and not dropped:
                        self.message(ADDED_BUT_PUB_BELONGS.format(name=now.name, name2=now.name))
                        continue
                    if now.path and not now.public and len(came) == 1:
                        learned[now.path] = came[0]
                    elif now.path and not now.public and said[1]:
                        said = YOUR_SSH_AGENT_HAS_WITHOUT.format(name=now.name), True
                    elif now.public and said[1] and not dropped and all(h.text != now.public.text for h in held):
                        said = YOUR_SSH_AGENT_HAS.format(name=now.name, name2=now.name), True
                    self.message(said[0], good=said[1])
                elif key == "y":
                    self.send_key(now)
                    scanned, self.counted = None, (None, 0, 0)  # it may have written the .pub, or set the key for the host

    def key_agent(self) -> tuple[str, str]:
        """The socket of the agent ssh asks for a host without its own Agent socket, and why there's none to ask."""
        value = next((v for b in self.near(self.main, self.main.blocks()[0], None)
                      for v in get_values(b, "identityagent") if v), "")
        if value.lower() == "none":
            return "", AGENT_SOCKET_IS_NONE
        if value and value != "SSH_AUTH_SOCK":
            name = re.fullmatch(r"\$(\w+)", value)
            # no host here, so these would turn into a path ssh never opens
            if not name and set("hnprCk") & set(re.findall("%(.?)", value.replace("%%", ""))):
                return "", AGENT_SOCKET_IN_YOUR_DEFAULTS
            path = os.environ.get(name[1], "") if name else fill_tokens(value, "", {})
            return os.path.expanduser(path or ""), "" if path else CANT_TELL_WHICH_SSH_AGENT
        return os.environ.get("SSH_AUTH_SOCK", ""), ""

    @staticmethod
    def agent_hint(socket: str, off: str) -> str:
        """How to get an agent going. socket and off are from key_agent(), off when the config is why there's none."""
        if socket != os.environ.get("SSH_AUTH_SOCK", "") and not off:
            return AGENT_SOCKET_IN_YOUR_DEFAULTS_SAYS.format(socket=tilde(socket))
        return "" if off else TO_START_ONE_QUIT_RUN

    @staticmethod
    def key_loads(key: KeyFile) -> bool:
        """Whether ssh-add could do something with it."""
        return key.path is not None and KEY_HEADER.match(key.head) is not None and key.state != DAMAGED

    @staticmethod
    def key_rows(key: KeyFile) -> list[KeyUse]:
        """The ones using a key that the host list has a row for."""
        return [u for u in key.uses.values() if u.row]

    @staticmethod
    def key_users(key: KeyFile) -> str:
        """Who uses it, short enough for a column."""
        names = [u.name for u in key.uses.values() if not u.via]
        through: dict[str, int] = {}
        for u in key.uses.values():
            if u.via:
                through[u.via] = through.get(u.via, 0) + 1
        bare = through.pop(NO_KEY_SET, 0)
        # Defaults alone would leave them wondering how many that is
        parts = [few(names)] * bool(names) + [N_THROUGH_SPOT.format(n=n, spot=spot) for spot, n in through.items()]
        if key.standard:
            parts.append(WITHOUT_KEY.format(hosts=count_hosts(bare)) if bare else HOSTS_WITHOUT_KEY)
        return ", ".join(parts)

    def key_columns(self, keys: list[KeyFile], inside: Names) -> tuple[str, list[str]]:
        """The title line and every row, lined up. inside is what the agent holds, see PublicKey.text."""
        old = re.compile(rb"-----BEGIN (RSA|DSA|EC) ")

        def kind(k: KeyFile) -> str:
            """Type and size, or what the header gives away without a .pub."""
            found = old.match(k.head)
            return k.public.kind if k.public else found[1].decode().replace("EC", "ECDSA") if found else ""
        rows: list[tuple[str, ...]] = [(KEY, TYPE, AGENT)]
        rows += [
            (k.name, kind(k), "yes" if k.public and k.public.text in inside else "") for k in keys]
        # the names give way first, who uses it matters more
        widths = [min(w, most) for w, most in zip(column_widths(rows, 1 << 16), (
            max(16, self.scr.getmaxyx()[1] // 3), 14, 5))]
        lines = [(" " * GAP).join(pad(c, w) for c, w in zip(r, widths)) + " " * GAP for r in rows]
        return lines[0] + USED_BY, lines[1:]

    def key_help(self, key: KeyFile, inside: Names, silent: str, vague: bool) -> list[Text]:
        """Everything we know about a key, for the bottom of the screen. inside is what the agent holds.

        silent is why the agent said nothing. vague: the config has a name only ssh can fill in, it could be this key.
        """
        wide = max(20, self.scr.getmaxyx()[1] - 3)

        def fold(text: str, attr: int = 0) -> list[Text]:
            """Wrapped, without the spaces wrap() leaves at the end. Those would count as too long."""
            return [[(part.rstrip(), attr)] for part in wrap(text, wide)] if text else []
        help = fold(key.why, self.bad if key.serious else self.warn)
        if key.public:
            help += fold(key.public.print)
            help += fold(key.public.comment and COMMENT_COMMENT.format(comment=key.public.comment))[:2]
        if key.swapped:
            help += fold(PUB_BELONGS_TO_ANOTHER_KEY_SSH.format(name=key.name), self.warn)
        elif not key.public and self.key_loads(key):
            help += fold(THERES_NO_PUB_FILE_NEXT)
        locked = has_passphrase(key.head)
        facts = [] if locked is None else [HAS_PASSPHRASE] if locked else [
            NO_PASSPHRASE if key.public and "-SK" in key.public.kind
            else NO_PASSPHRASE_SO_ANYBODY_WHO]
        if key.public and not silent:
            facts.append(IN_YOUR_SSH_AGENT if key.public.text in inside else NOT_IN_YOUR_SSH_AGENT)
        help += fold(" ".join(facts))
        if key.half:
            help += fold(WHERE_CONFIG_NAMES_ITS_PUB)
        story = self.key_story(key)
        if vague and not key.uses and not key.standard:
            story += IT_MAY_ALSO_BE
        return help + fold(story)

    @staticmethod
    def key_story(key: KeyFile) -> str:
        """Who uses a key, in sentences."""
        names = [u.name for u in key.uses.values() if not u.via]
        said = [USED_BY_NAMES.format(names=few(names, 8))] if names else []
        through: dict[str, list[str]] = {}
        for u in key.uses.values():
            if u.via:
                through.setdefault(u.via, []).append(u.name)
        bare = through.pop(NO_KEY_SET, [])
        said += [THROUGH_BY.format(spot=spot, who=few(who, 5)) for spot, who in through.items()]
        if key.standard:
            said.append(SSH_TRIES_IT_FOR_EVERY + (
                f": {few(bare, 5)}." if bare else ".") +
                MATCH_BLOCK_OR_INCLUDED_FILE * key.maybe)
        return " ".join(said) or NO_HOST_IN_YOUR_CONFIG

    def go_to_users(self, key: KeyFile) -> bool:
        """Pick a host that uses a key, or mark them all. True if the host list is where to go now."""
        uses = self.key_rows(key)
        if not uses:
            self.message(NOTHING_IN_HOST_LIST_USES.format(name=key.name, h_gives_it_to_a_=H_GIVES_IT_TO_HOST * key.usable))
            return False
        ours = [u.row for u in uses if u.row and u.row.alias and not self.locked(u.row.doc)]
        every = [MARK_ALL_IN_HOST_LIST.format(ours=len(ours))] if len(ours) > 1 else []
        picked: int | None = 0
        if len(uses) > 1:
            picked = self.choose(HOSTS_WITH.format(name=key.name), every + [
                u.name + (THROUGH_VIA.format(via=u.via) if u.via and u.via != NO_KEY_SET else f"  {u.via}" if u.via else "")
                for u in uses])
        if picked is None:
            return False
        if every and not picked:
            others = len({self.mark_of(r) for r in self.marked()} - {self.mark_of(r) for r in ours})
            self.marks = {self.mark_of(r) for r in ours}
            self.focus = ours[0]
            before = OTHER_GOT_UNMARKED.format(others=others, s='s' * (others > 1)) if others else ""
            self.message(MARKED_HOSTS_WITH_E_CHANGES.format(ours=len(ours), name=key.name, before=before), good=True)
            return True
        self.focus = uses[picked - len(every)].row
        if len(uses) == 1:
            self.message(IS_ONLY.format(name=uses[0].name, name2=key.name))
        return True

    def send_key(self, key: KeyFile) -> None:
        """Install a key on the server of a host they pick, the ones that use it first."""
        if not key.path:
            self.message(CANT_BE_INSTALLED_ON_SERVER.format(name=key.name, why=key.why))
            return
        using = {id(u.row) for u in self.key_rows(key)}
        rows = sorted((r for r in self.rows if r.alias), key=lambda r: id(r) not in using)
        if not rows:
            self.message(NO_HOSTS_YET_GO_BACK)
            return
        wide = min(30, max(cells(clean(r.label)) for r in rows))
        picked = self.choose(INSTALL_ON.format(name=key.name), [
            f"{pad(r.label, wide)}  {USES_IT if id(r) in using else r.hostname}".rstrip() for r in rows])
        if picked is not None:
            self.install_key(rows[picked], key.path)

    def use_key(self, key: KeyFile) -> None:
        """Give a key to the marked hosts, or to one they pick. One undo step."""
        if not key.usable:
            self.message(CANT_BE_USED.format(name=key.name, why=key.why))
            return
        has = {u.name for u in key.uses.values() if u.row and u.row.alias and u.via != NO_KEY_SET}
        rows = self.marked()
        lines: list[Text] = []
        if rows:
            todo = [r for r in rows if r.label not in has]
            if not todo:
                self.message(MARKED_HOSTS_ALL_USE_ALREADY.format(name=key.name))
                return
            lines = [few([r.label for r in todo], 20)] + self.hidden_text(rows)
            more = len(rows) - len(todo)
            if more:
                lines.append(ALREADY_USE.format(hosts=count_hosts(more), s='s' * (more == 1)))
        else:
            ours = [r for r in self.rows if r.alias and not self.locked(r.doc)]
            if not ours:
                self.message(NO_HOSTS_YET_GO_BACK)
                return
            wide = min(30, max(cells(clean(r.label)) for r in ours))
            picked = self.choose(USE_FOR.format(name=key.name), [
                f"{pad(r.label, wide)}  {HAS_IT if r.label in has else r.key}".rstrip() for r in ours])
            if picked is None:
                return
            todo = [ours[picked]]
            if todo[0].label in has:
                via = next(u.via for u in key.uses.values() if u.row and u.name == todo[0].label)
                self.message(ALREADY_USES.format(label=todo[0].label, name=key.name, more=THROUGH_HOPS.format(hops=via) if via else ''))
                return
        if len({id(r.doc) for r in todo}) > 1:
            self.message(THESE_HOSTS_ARE_IN_DIFFERENT)
            return
        self.in_file(todo[0].doc, lambda: self.give_key(key, todo, lines))

    def give_key(self, key: KeyFile, todo: list[Row], lines: list[Text]) -> None:
        """use_key() once it's clear who gets it. lines is what to say before asking."""
        targets = tuple((r.block.index, r.label) for r in todo)
        extra = [p for p, _ in self.sharers(targets, self.doc.blocks())]
        if extra:
            lines.append([(SHARES_SETTINGS_SO_IT_CHANGES.format(extra=few(extra, 10)), self.warn)])
        if lines and self.confirm(USE_NAME_FOR_HOSTS.format(name=key.name, hosts=count_hosts(len(todo))), lines,
                                  {"y": USE_IT_2, "n": CANCEL}) == "n":
            return
        block, field, only = self.marked_block(targets), FIELD["identityfile"], FIELD["identitiesonly"]
        same, values = get_values(block, field.key), [key.value]
        if same:  # set_marked() only asks when they differ
            who = todo[0].label if len(todo) == 1 else ALL_TODO.format(todo=len(todo))
            answer = self.confirm(ADD_OR_REPLACE, [WHO_ALREADY_HAS_HAVE_SAME.format(who=who, has_have=HAS if len(todo) == 1 else HAVE, same=', '.join(same))],
                                  {"a": ADD_IT, "r": REPLACE, "c": CANCEL})
            if answer == "c":
                return
            values = same + values if answer == "a" else values
        fresh = not any(get_values(b, field.key) for _, b in block.each)
        settled = any(get_values(b, only.key) or inherited(self.doc, b, only.key, a, block.others(a, b))[0]
                      for a, b in block.each)
        done = len(self.undos)
        if self.set_marked(targets, {field.key: values}) and len(self.undos) > done and fresh and not settled:
            said = self.note, self.note_good, self.note_bad
            if self.confirm(ONLY_OFFER_THIS_KEY, [
                    OTHERWISE_SSH_ALSO_TRIES_ANY,
                    TOO_MANY_WRONG_ONES_AND,
                    *self.other_keys(targets, None)],
                    {"y": ONLY_THIS, "n": LEAVE_IT}) == "y" and self.set_marked(targets, {only.key: ["yes"]}):
                self.one_undo(done)
            else:
                self.message(*said)

    def close_key(self, key: KeyFile) -> None:
        """Take everybody else's access to a key away, after asking."""
        if not key.fixable or key.path is None:
            self.message(NOTHING_TO_FIX.format(name=key.name) if not key.state else key.why)
            return
        try:
            root_check(key.path)
            old = stat.S_IMODE(os.stat(key.path).st_mode)
            if self.confirm(FIX_PERMISSIONS, [MAKES_READABLE.format(path=tilde(key.path)),
                                                 SAME_AS_CHMOD_600.format(path=_shell(tilde(key.path)))],
                            {"y": FIX_WORD, "n": CANCEL}) == "n":
                return
            os.chmod(key.path, 0o600)
        except OSError as e:
            self.message(CANT_CHANGE.format(name=key.name, strerror=e.strerror), bad=True)
            return
        self.message(ONLY_YOU_CAN_READ_NOW.format(name=key.name, old=old), good=True)

    def agent_add(self, key: KeyFile, socket: str) -> tuple[str, bool] | None:
        """Let ssh-add load a key in the plain terminal, where it asks for the passphrase itself.

        Returns what to say and whether it worked. None if it didn't run, with the reason on screen.
        """
        if not self.key_loads(key) or key.path is None or key.fixable:
            self.message(key.why or CANT_GO_IN_AGENT.format(name=key.name))
            return None
        try:
            with self.outside():
                status = subprocess.call(["ssh-add", key.path], env={**os.environ, "SSH_AUTH_SOCK": socket})
                if status > 0:
                    self.any_key(PRESS_ANY_KEY_TO_GO)
        except OSError as e:
            self.message(CANT_RUN_SSH_ADD_STRERROR.format(strerror=e.strerror))
            return None
        if status:
            return ISNT_IN_AGENT_SSH_ADD.format(name=key.name), False
        return ADDED_TO_YOUR_SSH_AGENT.format(name=key.name), True

    def agent_drop(self, key: KeyFile, public: PublicKey, socket: str) -> tuple[str, bool] | None:
        """Take a key out of the agent, certificates for it too. The file stays. Returns the same as agent_add()."""
        temp = ""
        has, silent = agent_keys(socket)
        if silent:
            return MAY_STILL_BE_IN_AGENT.format(name=key.name, silent=silent), False
        # it can be gone already, but let ssh-add say so
        mine = [h for h in has if h.text == public.text or signed_for(h, public)] or [public]
        try:
            # ssh-add wants a file to go by, and the ones on disk can be newer than what the agent has. So lend it the agent's own
            temp = scratch_dir()
            paths = []
            for n, h in enumerate(mine):
                paths.append(os.path.join(temp, f"key{n}"))
                with open(paths[-1] + ".pub", "x") as f:
                    f.write(h.text + "\n")
            out = subprocess.run(["ssh-add", "-d", *paths], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                 errors="replace", timeout=5, env={**os.environ, "SSH_AUTH_SOCK": socket})
        except subprocess.TimeoutExpired:
            self.message(YOUR_SSH_AGENT_DOESNT_ANSWER)
            return None
        except OSError as e:
            self.message(CANT_RUN_SSH_ADD_STRERROR.format(strerror=e.strerror))
            return None
        finally:
            if temp:
                shutil.rmtree(temp, ignore_errors=True)
        has, silent = agent_keys(socket)
        if silent:
            return MAY_STILL_BE_IN_AGENT.format(name=key.name, silent=silent), False
        if out.returncode or any(h.text == public.text or signed_for(h, public) for h in has):
            why = next((ln for ln in out.stderr.strip().splitlines() if not ln.startswith("Identity removed")), "")
            return AGENT_KEPT.format(name=key.name) + (SSH_ADD_SAYS.format(why=why) if why else IT_DOESNT_SAY), False
        return TOOK_OUT_OF_YOUR_SSH.format(name=key.name), True
