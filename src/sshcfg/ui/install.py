"""Installing a key on a server, from the question to the login with it."""
from __future__ import annotations

import curses
import os
import re
import signal
import subprocess
import tempfile
from contextlib import suppress

from ..check import ssh_takes
from ..effective import Effective, Rejected, fill_tokens, goes_around
from ..files import root_check
from ..hosts import few, get_values
from ..includes import Row, host_rows, load_includes, ssh_home
from ..install import (
    ADD_KEY, KEY_ADDED, KEY_THERE, Installing, accepted_key, allow_password, copy_id_usage, keys_off, parse_public_key,
    read_public_key, undisturbed,
)
from ..keys import STANDARD_KEYS, _key_info, find_keys, load_public, public_of, strangers
from ..model import Document, quote_arg
from ..screen import GAP, clean, column_widths, pad, tilde
from ..ssh import NotChecked
from ..text import *
from .core import Core, Text


class InstallPart(Core):
    """A part of App, see core.py."""

    # installing a key

    def install_key(self, row: Row, key: str | None = None) -> bool:
        """Put a public key on row's server, so logging in needs no password. True if it's there now.

        key is the path of a private key, or its .pub. Without one it's the host's own, or they pick.
        Says what will happen before anything does, and offers to check it and to set the key for the host after.
        """
        if not row.alias:
            self.message(CANT_INSTALL_KEY_IT_ISNT.format(label=row.label))
            return False
        if not ssh_takes(row.alias):  # ssh-copy-id has no -- in front of it
            self.message(SSH_DOESNT_TAKE_AS_NAME.format(alias=row.alias))
            return False
        ready = self.saved_for_ssh(row)
        if not ready:
            return False
        alias, unchecked = row.alias, ""
        try:
            found = self.effective(alias, saved=True)
        except NotChecked as e:
            # ssh reads the config itself, so it still works. We just know less
            found, unchecked = None, str(e)
            if self.agreed is False or unchecked == NEEDS_CONSENT:
                unchecked = CONFIG_MAY_HAVE_COMMANDS
        except (Rejected, ValueError) as e:
            why = e.args[0].text if isinstance(e, Rejected) else str(e)
            self.message(SSH_CANT_USE.format(alias=alias, why=why), bad=True)
            return False
        ring = next((h for h in found.hops if h.circle), None) if found else None
        if ring:
            self.message(goes_around(ring), bad=True)
            return False
        values = found.values if found else {}
        own = self.keys_for(ready, found)
        path, other = key or (own[0] if len(own) == 1 else None), False
        while True:
            path = path or self.pick_install(alias, own, other)
            pick = path and self.public_half(path)
            if not pick:
                return False
            others = [k for k in own if os.path.realpath(k) != os.path.realpath(pick.path)]
            command, send, how = self.installer(alias, pick, values, others if found else None)
            answer = self.confirm(INSTALL_KEY.format(alias=alias), self.install_lines(alias, pick, found, how, unchecked),
                                  {"i": INSTALL_IT, "o": OTHER_KEY, "n": CANCEL})
            if answer == "n":
                return False
            if answer == "i":
                break
            path, other = None, True
        there = self.run_install(alias, pick, command, send)
        if there is None:
            return False
        if there and not send:  # ssh-copy-id found out by logging in with it
            said, good = ALREADY_HAD_AND_LOGGING.format(alias=alias, name=pick.name), True
        else:
            said, good = self.offer_check(alias, pick, values, there)
        self.offer_to_set(ready, pick, own if found else None, not self.names_keys(found), said, good)
        return True

    def saved_for_ssh(self, row: Row, then: str = GO_ON) -> Row | None:
        """Offer to save first, ssh only sees the file. The row as it is after that, None if they'd rather not.

        then is what comes after it, for the answers.
        """
        if not self.modified():
            return row
        try:
            disk = Document.from_bytes(self.config.live())
        except OSError:
            disk = Document([])
        there = host_rows(disk, load_includes(disk, os.path.join(ssh_home(), ".ssh"))[0])
        lines: list[Text] = [SSH_READS_SAVED_FILE]
        actions = {"y": SAVE_THEN.format(then=then), "n": THEN_ANYWAY.format(then=then), "c": CANCEL}
        if not any(r.alias == row.alias for r in there):
            lines.append(ISNT_IN_THERE_YET.format(alias=row.alias))
            del actions["n"]
        answer = self.confirm(SAVE_FIRST, lines, actions)
        shown = self.rows
        if answer == "c" or (answer == "y" and not self.save()):
            return None
        # saving can bring in somebody else's changes
        now = row if self.rows is shown else self.follow(row, shown)
        if not now:
            self.message(ISNT_IN_CONFIG_ANYMORE.format(alias=row.alias))
        return now

    @staticmethod
    def names_keys(found: Effective | None) -> bool:
        """Whether the config says which keys to use, even if that's none. If not, ssh goes through its standard names."""
        settings = [s for s in found.settings if s.key == "identityfile"] if found else []
        return bool(settings) and (settings[0].default is not None or settings[0].origin is not None)

    def keys_for(self, row: Row, found: Effective | None) -> list[str]:
        """Paths of the keys the config sets for a host, if they exist. ssh's standard names don't count."""
        if not found:
            paths: list[str | None] = [os.path.expanduser(v) for v in get_values(row.block, "identityfile")]
        else:
            if not self.names_keys(found):
                return []
            paths = [fill_tokens(s.value, found.name, found.values) for s in found.settings if s.key == "identityfile"]
        full = [os.path.expanduser(p) for p in paths if p and p.lower() != "none"]
        full = [p[:-4] if p.endswith(".pub") else p for p in full]
        return [p for p in dict.fromkeys(full) if os.path.isfile(p) or os.path.isfile(p + ".pub")]

    def pick_install(self, alias: str, own: list[str], other: bool = False) -> str | None:
        """Ask which key, the host's own first, or a path, or to make a new one. Doesn't ask if the only key there is
        isn't the host's, unless they want another one. None if they back out."""
        found = [k for k in find_keys(os.path.expanduser("~/.ssh")) if k.path not in own]
        if not own and len(found) == 1 and not other:
            return found[0].path
        rows = [(tilde(p), _key_info(p), USED_FOR.format(alias=alias)) for p in own]
        rows += [(k.name, k.info, "") for k in found]
        if not rows:
            self.message(YOU_HAVE_NO_KEY)
        # the fingerprint is long, and what it's used for matters more
        widths = column_widths([(name, info.split(" ")[0], used) for name, info, used in rows or [("", "", "")]],
                               self.scr.getmaxyx()[1] - 16)
        options = [(" " * GAP).join(pad(c, w) for c, w in zip((name, info.split(" ")[0], used), widths)).rstrip()
                   for name, info, used in rows]
        n = self.choose(WHICH_KEY, options + [ENTER_PATH_END, NEW_KEY_4], None, INSTALL_KEY_2,
                        ONLY_PUBLIC_HALF_GOES)
        if n is None:
            return None
        if n < len(rows):
            return own[n] if n < len(own) else found[n - len(own)].path
        if n > len(rows):
            made = self.new_key(alias, installing=True)
            return os.path.expanduser(made) if made else None
        path = self.prompt(PATH_TO_KEY, "~/.ssh/", INSTALL_KEY_2, PRIVATE_KEY_OR_ITS_PUB)
        return re.sub(r"^~/\.ssh/(?=[~/])", "", path) if path else None  # typed after the prefill

    def public_half(self, path: str) -> Installing | None:
        """The public half of a key, checked. Asks before working it out if there's no .pub. None if there's no way."""
        path = os.path.abspath(os.path.expanduser(path))
        path = path[:-4] if path.endswith(".pub") else path
        name, pub = os.path.basename(path), path + ".pub"
        try:
            own = public_of(path) if os.path.isfile(pub) else None
            if own and strangers(load_public(pub), own):
                if self.confirm(NAME_PUB_BELONGS.format(name=name), [
                        WITH_THAT_ON_SERVER_OTHER.format(name=name), "",
                        SSH_GOES_BY_PUB_TOO.format(name=name)],
                        {"r": SEND_RIGHT, "c": CANCEL}) == "c":
                    return None
                return Installing(name, path, parse_public_key(f"{own.text} {name}".encode()), False)
            if os.path.lexists(pub):
                return Installing(name, path, read_public_key(pub), True)
        except ValueError as e:
            self.message(MOVE_IT_AWAY_AND_PRESS.format(pub=tilde(pub), e=e), bad=True)
            return None
        except OSError as e:
            self.message(CANT_READ_PUB_STRERROR.format(pub=tilde(pub), strerror=e.strerror), bad=True)
            return None
        if not os.path.isfile(path):
            self.message(THERES_NO_KEY.format(path=tilde(path)))
            return None
        answer = self.confirm(HAS_NO_PUB_FILE.format(name=name), [
            THATS_PUBLIC_HALF_PART_SERVER, "", NEW_FILE_WOULD_BE.format(pub=tilde(pub))],
            {"w": WRITE_FILE, "o": ONLY_USE_IT_NOW, "c": CANCEL})
        if answer == "c":
            return None
        status, out = self.in_terminal(["ssh-keygen", "-y", "-f", path])
        try:
            if status:
                raise ValueError
            public = parse_public_key(out)
        except ValueError:
            if status is not None:  # or there's a message already
                self.message(SSH_KEYGEN_COULDNT_GET_PUBLIC.format(name=name))
            return None
        if answer == "w":
            made = False
            try:
                root_check(pub)
                # x, so it never replaces one that turned up meanwhile
                with open(pub, "x", encoding="utf-8", errors="surrogateescape",
                          opener=lambda name, flags: os.open(name, flags, 0o644)) as f:
                    made = True
                    os.fchmod(f.fileno(), 0o644)
                    f.write(public.line + "\n")
            except OSError as e:
                if made:
                    with suppress(OSError):
                        os.unlink(pub)  # half of one would only get in the way
                self.message(CANT_WRITE_YOU_CAN_STILL.format(pub=tilde(pub), strerror=e.strerror))
                answer = "o"
        return Installing(name, path, public, answer == "w")

    def installer(self, alias: str, pick: Installing, values: dict[str, list[str]],
                  others: list[str] | None) -> tuple[list[str], str, str]:
        """What to run, what to feed it and how to explain that. Nothing to feed means it's ssh-copy-id.

        values is what ssh -G says for alias. others are the host's other keys, None if we don't know them.
        """
        config = ["-F", self.config_arg] if self.config_arg else []
        extra = undisturbed(values) + allow_password(values)
        usage, pub = copy_id_usage(), pick.path + ".pub"
        if usage is None:
            why = SSH_COPY_ID_ISNT
        elif not usage:
            why = SSH_COPY_ID_DOESNT_RUN
        elif not re.search(r"-o\b", usage) or (config and not re.search(r"-F\b", usage)):
            why = YOUR_SSH_COPY_ID
        elif others is None:
            why = SSH_COPY_ID_COULD_MISTAKE
        elif others:
            why = SSH_COPY_ID_COULD_MISTAKE_FOR.format(others=os.path.basename(others[0]), alias=alias)
        elif os.path.lexists(pick.path + "-cert.pub") or values.get("certificatefile", ["none"])[0].lower() != "none":
            why = SSH_COPY_ID_WOULD_TAKE  # and then not install it
        elif not pick.saved or not pick.public.alone or not os.access(pick.path, os.R_OK) or \
                not re.fullmatch(r"[\w@+=:,./ -]+", pub):  # it puts the path in an eval, and ssh fills in a %
            why = SSH_COPY_ID_CANT_USE
        else:
            return ["ssh-copy-id", "-i", pub, *config, *extra, "--", alias], "", ""
        # -a -x like ssh-copy-id: no agent or X11 for a server that only gets a line of text
        return ["ssh", "-a", "-x", "-T", *config, *extra, "--", alias, ADD_KEY], pick.public.line + "\n", why

    def install_lines(self, alias: str, pick: Installing, found: Effective | None, how: str,
                      unchecked: str) -> list[Text]:
        """What's about to happen and where, for them to agree to.

        how is why it isn't ssh-copy-id, if it isn't. unchecked is why ssh didn't say what the config does.
        """
        values = found.values if found else {}

        def value(key: str, default: str = "") -> str:
            return values.get(key, [default])[0]
        where = f"{value('user')}@{value('hostname')}" if found else AS_YOUR_CONFIG_HAS.format(alias=alias)
        port = value("port", "22")
        lines: list[Text] = [[(KEY_PUB.format(name=pick.name, kind=pick.public.kind), curses.A_BOLD)],
                             [(SERVER_WHERE.format(where=where) + (PORT_PORT.format(port=port) if port != "22" else ""), curses.A_BOLD)]]
        if found and found.hops:
            names = THEN.join(h.name for h in found.hops)
            lines.append(THROUGH_WHICH_MAY_ASK.format(names=names))
        elif value("proxycommand", "none") != "none":
            lines.append(THROUGH_ITS_PROXY_COMMAND)
        # up here, a small screen has to scroll for the rest
        if unchecked:
            lines.append([(f"{NOT_CHECKED}: {unchecked}", self.warn)])
        if allow_password(values):
            lines.append([(YOUR_CONFIG_TURNS_OFF_WAY, self.warn)])
        if keys_off(values):
            lines.append([(YOUR_CONFIG_HAS_KEYS_TURNED,
                           self.warn)])
        return lines + [
            "", ADDS_PUBLIC_KEY_TO_SSH.format(user=value('user', THAT_USER)), "",
            PLAIN_SSH_DOES_IT_INSTEAD.format(how=how) if how else
            SSH_COPY_ID_DOES, SSHCFG_NEVER_SEES]

    def in_terminal(self, args: list[str], send: str = "", say: str = "", quiet: bool = False,
                    ) -> tuple[int | None, bytes]:
        """Run a program that asks its own questions in the plain terminal. Returns its status and what it printed.

        send is its input, the terminal if empty. say goes above it. Errors stay on screen until a key if it fails,
        with quiet they're in what it printed instead. The status is None, with a message, if it didn't start.
        """
        try:  # files and not pipes: a shared connection left in the background would keep a pipe open forever
            out, feed = tempfile.TemporaryFile(), tempfile.TemporaryFile()
            feed.write(send.encode("utf-8", "surrogateescape"))
            feed.seek(0)
        except OSError as e:
            self.message(CANT_WRITE_TO_TEMPORARY_FOLDER_STRERROR.format(strerror=e.strerror), bad=True)
            return None, b""
        with out, feed:
            try:
                with self.outside():
                    if say:
                        print(clean(say) + "\n", flush=True)
                    status = subprocess.call(args, stdin=feed if send else None, stdout=out,
                                             stderr=subprocess.STDOUT if quiet else None)
                    out.seek(0)
                    printed = out.read(1 << 20)
                    if status and not quiet:
                        for line in printed.decode("utf-8", "replace").splitlines():  # some servers explain it here
                            print(clean(line))
                        self.any_key(THAT_DIDNT_WORK_PRESS_ANY)
                    return status, printed
            except OSError as e:
                self.message(CANT_RUN.format(args=args[0], strerror=e.strerror), bad=True)
                return None, b""

    def run_install(self, alias: str, pick: Installing, command: list[str], send: str) -> bool | None:
        """Do it. True if the key was there already, False if it's new, None if it failed, with the reason on screen.

        command and send are from installer().
        """
        status, out = self.in_terminal(command, send, INSTALLING_PUB.format(name=pick.name, alias=alias))
        if status is None:
            return None
        lines = out.decode("utf-8", "replace").splitlines()
        if not send and status == 0:
            # it exits with 0 either way, and only says this if it did something
            return not any(ln.startswith(("Number of key(s) added", "Now try logging into")) for ln in lines)
        # some shells print something on the way in, and don't end the line
        if send and any(ln.endswith(KEY_ADDED) for ln in lines):
            return False
        if send and any(ln.endswith(KEY_THERE) for ln in lines):
            return True
        if status in (-signal.SIGINT, 128 + signal.SIGINT):
            why = YOU_STOPPED
        elif not send:
            why = SSH_COPY_ID_COULDNT_LOG
        elif status == 255:
            why = SSH_COULDNT_CONNECT_OR_LOG
        else:
            why = SSH_GOT_IN_BUT_SERVER
        self.message(ISNT_INSTALLED.format(name=pick.name, alias=alias, why=why), bad=True)
        return None

    def offer_check(self, alias: str, pick: Installing, values: dict[str, list[str]], there: bool) -> tuple[str, bool]:
        """Log in with the key if they want that. Returns what to tell them about it all, and False if that failed.

        values is what ssh -G says for alias. there: the server had the key already.
        """
        done = ALREADY_HAD.format(alias=alias, name=pick.name) if there else INSTALLED_ON.format(name=pick.name, alias=alias)
        if self.confirm(CHECK_THAT_IT_WORKS, [
                ALIAS_ALREADY_HAD_NAME.format(alias=alias, name=pick.name) if there else IS_ON_NOW.format(name=pick.name, alias=alias), "",
                THIS_LOGS_IN_WITH_KEY],
                {"c": CHECK_IT, "n": NO_NEED}) == "n":
            return f"{done}.", True
        # its own connection, or it would ride along on a shared one. -v says which key did it
        # the .pub will do if an agent has the rest
        path = pick.path if os.path.exists(pick.path) else pick.path + ".pub"
        status, out = self.in_terminal(
            ["ssh", "-v", "-a", "-x", "-T", *(["-F", self.config_arg] if self.config_arg else []),
             *(["-o", f"IdentityFile={quote_arg(path.replace('%', '%%'))}"] if "%" in path else ["-i", path]),
             "-o", "IdentitiesOnly=yes", "-o", "PreferredAuthentications=publickey", "-o", "ControlPath=none",
             "-o", "FingerprintHash=sha256", *undisturbed(values), "--", alias, "exit"],
            say=LOGGING_IN.format(alias=alias, name=pick.name), quiet=True)
        if status is None:
            return BUT_SSH_DIDNT_START.format(done=done), False
        log = out.decode("utf-8", "replace")
        if status == 255 or status < 0:
            said = [ln for ln in log.splitlines() if ln.strip() and not re.match(r"debug\d: |OpenSSH_", ln)]
            return BUT_LOGGING.format(done=done, said=said[-1].strip() if said else SSH_GAVE_NO_REASON), False
        if accepted_key(log) == pick.public.fingerprint:
            return LOGGING_IN_WITH_IT_WORKS.format(done=done), True
        return SSH_GOT.format(done=done), True

    def offer_to_set(self, row: Row, pick: Installing, own: list[str] | None, standard: bool, said: str,
                     good: bool) -> None:
        """Offer to put the key in the host's settings if ssh wouldn't use it there. Then say how it all went.

        own are the keys it uses now, None if we don't know. standard: it has none set, so ssh goes through its
        standard names. said is about the install, good is whether it works as far as we know.
        """
        tried = [os.path.join(ssh_home(), ".ssh", n) for n in STANDARD_KEYS] if standard else own or []
        used = own is None or os.path.realpath(pick.path) in map(os.path.realpath, tried)
        path = tilde(pick.path).replace("%", "%%")  # % means something to ssh
        old = get_values(self.block(row.doc, row.block.index), "identityfile")
        if not used and good and any(os.path.realpath(os.path.expanduser(v.replace("%%", "%"))) ==
                                     os.path.realpath(pick.path) for v in old):  # ssh only knows what's saved
            self.message(IS_SET_TO_USE.format(said=said, alias=row.alias), good=True)
            return
        if used or not good:
            self.message(said, good=good)
            return
        if self.locked(row.doc):
            self.message(SSH_DOESNT_KNOW_TO_USE.format(said=said, alias=row.alias, path=path, file_name=self.file_name(row.doc)))
            return
        lines: list[Text] = [said, "", ISNT_SET_TO_USE.format(alias=row.alias)]
        names = [p for p in row.block.patterns if p != row.alias]
        if names:
            lines.append(THIS_ALSO_SETS.format(names=few(names)))
        if self.confirm(USE_NAME_FOR_HOSTS.format(name=pick.name, hosts=row.alias), lines, {"y": USE_IT_2, "n": LEAVE_IT}) == "n":
            self.message(said, good=True)
            return
        old = [v for v in old if v.lower() != "none"]
        if self.set_on(row, {"identityfile": old + [path]}) and not self.note:
            self.message(USES_IT_NOW_S_SAVES.format(said=said, alias=row.alias), good=True)
