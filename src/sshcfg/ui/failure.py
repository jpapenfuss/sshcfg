"""Connecting once more to find out why it failed, and the screen with the answer."""
from __future__ import annotations

import curses
import os
import re
import select
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import suppress

from ..effective import Rejected, _read_g, goes_around, system_config
from ..failures import (
    PROBE_MAX, PROBE_WAIT, Failure, Try, advise, after_forgetting, allow_too, host_key_lines, jump_stops, logged_in,
    old_algorithm, probe_config, read_failure,
)
from ..files import root_check, scratch_dir
from ..hosts import applies, get_values, inherited, name_refused, refuses_name
from ..includes import Row
from ..model import FIELD, Document
from ..problems import _some
from ..screen import pad, tilde
from ..ssh import SSH_TIMEOUT, NotChecked, _ssh_g
from ..testing import socket_too_long, socket_trouble
from ..text import *
from .core import ENTER, ESC, LABEL, REDO, UNDO, Core, Item, Text, wrap


class FailurePart(Core):
    """A part of App, see core.py."""

    # why it didn't connect

    def in_a_circle(self, row: Row) -> bool:
        """Whether a host is reached through itself in the saved config, said on screen. ssh would start one ssh after
        the other then, until the machine gives up."""
        # unsaved edits say nothing about the saved file
        if not row.alias or not self.modified() and not any(
                ln.key in ("proxyjump", "proxycommand") for d in [self.main] + [s.doc for s in self.sources] for ln in d.lines):
            return False  # it's quick, but not free
        try:
            ring = next((h for h in self.effective(row.alias, saved=True).hops if h.circle), None)
        except (NotChecked, Rejected, ValueError):
            return False
        if ring:
            self.message(goes_around(ring), bad=True)
        return bool(ring)

    def bad_name(self, row: Row) -> bool:
        """Whether ssh won't even try because of the host's name, said on screen."""
        if not row.alias or not refuses_name(row.alias):
            return False
        self.message(name_refused(row.alias), bad=True)
        return True

    def explain_failure(self, row: Row) -> None:
        """Say why ssh couldn't connect to a host, and lead to what fixes it.

        Asks first, since finding out takes another connection.
        """
        if not row.alias:
            return
        text = [SSHCFG_DOESNT_SEE_WHAT_SSH.format(alias=row.alias),
                IT_CANT_ASK_FOR_PASSWORDS]
        if self.setting_of(row, "proxycommand"):
            text.append(YOUR_PROXY_COMMAND_RUNS_AGAIN)
        if self.confirm(FIND_OUT, [*text], {"y": CONNECT_ONCE_MORE, "c": CANCEL}) != "y":
            return
        if self.in_a_circle(row):
            return
        failure = self.probe(row.alias)
        if failure and failure.kind == "works":
            with suppress(NotChecked, Rejected, ValueError, OSError):
                found = self.effective(row.alias, saved=True)
                for name in [h.name for h in found.hops] + [row.alias]:
                    values = self.effective(name, saved=True).values
                    trouble = socket_trouble(values)
                    if trouble:
                        failure.host, failure.socket, failure.no_start = name, trouble, socket_too_long(values)
                        break
        if failure:
            self.show_failure(failure)

    def probe(self, alias: str) -> Failure | None:
        """Connect in the background to see what goes wrong. None if they stopped it or it couldn't start.

        No terminal and no askpass, so nothing on the way can ask them anything.
        """
        fork = False
        # it ends up in a shell command without quotes, ssh does that for jump hosts
        folder = tempfile.gettempdir()
        folder = folder if re.fullmatch(r"[\w/.+-]+", folder) else "/tmp"
        env = {k: v for k, v in os.environ.items() if k not in ("SSH_ASKPASS", "DISPLAY", "WAYLAND_DISPLAY")}
        env["SSH_ASKPASS_REQUIRE"] = "never"
        scratch = ""
        ssh: subprocess.Popen[bytes] | None = None
        try:
            # what's on disk, that's what failed
            stores = {id(d): s for s, d in self.open_files()}
            for doc in [self.main] + [s.doc for s in self.sources]:
                with suppress(OSError):  # gone, then what we have is all there is
                    doc = Document.from_bytes(stores[id(doc)].live()) if id(doc) in stores else doc
                fork = fork or any(ln.key == "forkafterauthentication" for ln in doc.lines)
            data = probe_config(self.store.live(), None if self.config_arg else system_config(), fork)
            scratch = scratch_dir(where=folder)
            path = os.path.join(scratch, "config")
            with open(path, "xb") as f:
                f.write(data)
            # its own log, or a server's welcome text could pass for it
            ssh = subprocess.Popen(["ssh", "-v", "-N", "-T", "-F", path, "-E", path + ".log", "--", alias],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env,
                                   start_new_session=True)
            own, around, late = self.listen(ssh, alias, path + ".log")
            key_name = ""
            if own and "hostkeyalias" in own:
                with suppress(NotChecked):
                    key_name = _read_g(_ssh_g(["-F", path, "--", alias]).stdout).get("hostkeyalias", [""])[0]
        except (OSError, ValueError) as e:  # ValueError is a NUL in the alias
            self.message(CANT_FIND_OUT.format(strerror=e.strerror if isinstance(e, OSError) else e))
            return None
        finally:
            if ssh:
                self.stop_probe(ssh)
            if scratch:
                shutil.rmtree(scratch, ignore_errors=True)
        return None if own is None else read_failure(own, alias, path, late, around, key_name)

    def listen(self, ssh: subprocess.Popen[bytes], alias: str, log: str) -> tuple[str | None, str, bool]:
        """What ssh says until it ends, gets in or takes too long, which is what the last value says.

        First what it wrote in its log, None if they pressed Esc. Then everything else, see read_failure().
        """
        assert ssh.stderr  # we asked for it
        pipe, heard, start = ssh.stderr.fileno(), b"", time.monotonic()
        with self.layer() as layer:
            def draw() -> None:
                """The box to look at meanwhile."""
                y, x, _, width = self.box(ASKING_SSH_ABOUT.format(alias=alias), 1, 48, ESC_STOP, near=False)
                self.put(y, UP_TO_HALF_MINUTE_LONGER, 0, x, width)
            layer.paint = draw
            while True:
                if self.full:
                    self.scr.clear()
                    self.full = False
                self.scr.erase()
                if self.roomy():
                    for each in list(self.layers):
                        each.paint()
                else:
                    self.put(0, SMALL)
                self.cursor(0)
                self.scr.refresh()
                ready = select.select([pipe, 0], [], [], 0.5)[0]
                if 0 in ready and self.ask() == ESC:
                    return None, "", False
                got = os.read(pipe, 65536) if pipe in ready else b""
                heard = (heard + got)[:PROBE_MAX]
                around = heard.decode("utf-8", "replace").replace("\r\n", "\n")  # any other counts, see log_size()
                own = ""
                with suppress(OSError), open(log, "rb") as f:
                    own = f.read(PROBE_MAX).decode("utf-8", "replace").replace("\r\n", "\n")
                # something it started can hold the pipe open, so don't count on the end of it
                over = not got and (pipe in ready or ssh.poll() is not None)
                if over or logged_in(own) or max(len(heard), len(own)) >= PROBE_MAX:
                    return own, around, False
                if time.monotonic() - start > PROBE_WAIT * (1 + min(8, len(jump_stops(own, around)))):
                    return own, around, True

    @staticmethod
    def stop_probe(ssh: subprocess.Popen[bytes]) -> None:
        """End it, along with the proxies and jumps it started."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with suppress(OSError):  # all gone
                os.killpg(ssh.pid, sig)
            with suppress(subprocess.TimeoutExpired):
                ssh.wait(1)
        if ssh.stderr:
            ssh.stderr.close()

    def show_failure(self, f: Failure) -> None:
        """The screen with the reason and what to try. Enter goes to the setting, or does what the row says."""
        algorithm = old_algorithm(f.option, f.offer) if f.kind == "algorithms" else ""
        at, floor = 0, len(self.undos)
        ceiling = self.redos, len(self.redos)
        with self.layer():
            while True:
                self.floor = floor  # forms move it
                row = next((r for r in self.rows if r.alias == f.host), None)
                title, why, tries = advise(f, lambda key: self.setting_of(row, key), algorithm)
                # follow_advice() only opens the form for these
                tries = [t._replace(help=THIS_NEEDS_BUT_LIST.format(add=t.add)) if t.add and row and (
                    self.locked(row.doc) or not allow_too(self.setting_of(row, t.key), t.add)) else t for t in tries]
                h, w = self.scr.getmaxyx()
                text = [part for line in why for part in wrap(line, max(20, w - 5))]
                rows = max(len(wrap(t.help, max(20, w - 3))) for t in tries)
                # title, rule, help and footer, and at least a few rows to pick from
                fits = len(text) + 1 <= h - 5 - rows - min(4, len(tries) + 1)
                if not fits:
                    tries.insert(0, Try(WHAT_IT_MEANS, " ".join(why)))
                items = []
                rows_of = [next((r for r in self.rows if r.alias == t.on), None) if t.on else row for t in tries]
                for t, r in zip(tries, rows_of):
                    now = self.setting_of(r, t.key) if t.key else ""
                    value = [(now or NOT_SET_2, curses.A_BOLD if now else self.dim)] if t.key and r else []
                    caption = FIELD[t.key].name if t.key in FIELD else t.label if t.key else ""
                    items.append(Item([(pad(t.label, LABEL - 1) + " " if value else t.label, 0), *value], WHAT_TO_TRY,
                                      caption, t.help))

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The reason above the list, or just its title if there's no room."""
                    y, height = self.frame(WHY_IT_DIDNT_CONNECT.format(target=tilde(self.store.target), target2=f.target),
                                           self.footer("failure"), "", item.caption if item else "",
                                           item.help if item else "", rows)
                    self.put(1, title, self.bad, 1)
                    if fits:
                        for i, line in enumerate(text):
                            self.put(y + i, line, 0, 3)
                        y, height = y + len(text) + 1, height - len(text) - 1
                    return y, 1, height, self.scr.getmaxyx()[1] - 2

                at, key = self.menu(items, paint, at)
                if key == ESC:
                    return
                if key == "s":
                    self.save()
                elif key in UNDO:
                    self.undo(floor)
                elif key == REDO:
                    self.redo(ceiling)
                elif key == "?":
                    self.show_help("failure")
                elif key in ENTER or key == " ":
                    self.follow_advice(f, tries[at], rows_of[at])

    def setting_of(self, row: Row | None, key: str) -> str:
        """What the config sets for a host, its defaults included. Empty if nothing does."""
        if not row:
            return ""
        own = get_values(row.block, key)
        blocks = self.near(row.doc, row.block, row.alias)
        return ", ".join(own or inherited(row.doc, row.block, key, row.alias, blocks)[0])

    def follow_advice(self, f: Failure, t: Try, row: Row | None) -> None:
        """Enter on one of the things to try. row is the host it's about, None if that isn't in the list."""
        if t.forget:
            self.forget_host_key(f, self.setting_of(row, "stricthostkeychecking"))
        elif t.install and row:
            self.install_key(row)
        elif not t.key and not t.install:
            self.confirm(t.label, [t.help], {"c": CLOSE})
        elif not row:
            self.message(ISNT_IN_YOUR_LIST.format(host=t.on or f.host))
        elif t.add and not self.locked(row.doc):
            name = FIELD[t.key].name if t.key in FIELD else f.option
            value = allow_too(self.setting_of(row, t.key), t.add)
            if not value:  # a list that takes away or reorders
                self.open_setting(row, t.key)
            elif self.confirm(ALLOW_FOR.format(add=t.add, host=f.host), [f"{name} {value}", "", t.help],
                              {"y": ADD_IT, "c": CANCEL}) == "y" and \
                    self.set_on(row, {name: [value]}) and not self.note:
                self.message(ADDED_TO_S_SAVES.format(host=f.host), good=True)
        else:
            self.open_setting(row, t.key)

    def open_setting(self, row: Row, key: str) -> None:
        """Open a host's form at one setting, or the one it gets that from if there's no row for it here. key is lowercase."""
        field = FIELD.get(key) if key not in self.hidden else None
        if not field and not get_values(row.block, key):
            line = next((ln for b in self.near(row.doc, row.block, row.alias) if applies(b, row.alias)
                         for ln in b.options if ln.key == key), None)
            if line:
                self.show_line(self.file_of(line), line, row.alias, WHY_NOT)
                return
        head = field.group if field else OTHER_OPTIONS
        label = field.label if field else next((ln.keyword for ln in row.block.options if ln.key == key), key)
        # the form opens at the last setting changed, so borrow that
        old, self.changed = self.changed, (head, pad(label, LABEL - 1) + " ")
        ours = self.changed
        self.open_row(row)
        if self.changed is ours:
            self.changed = old

    def forget_host_key(self, f: Failure, strict: str = "") -> None:
        """Let ssh-keygen drop the key ssh remembers for a host, after showing exactly what goes.

        strict is the host's StrictHostKeyChecking, "" if it's not set.
        """
        if not f.known:
            self.message(SSHCFG_CANT_TELL_WHICH_ENTRY)
            return
        path, _, name = f.known
        real = os.path.realpath(path)  # ssh-keygen would swap a symlink for a plain file
        try:
            root_check(path)
            if os.stat(real).st_uid != os.getuid():
                self.message(ISNT_YOURS_SO_ITS_OWNER.format(path=tilde(path)))
                return
            lines = host_key_lines(name, real)
            with open(real, errors="replace") as file:
                raw = file.read().split("\n")
        except (OSError, subprocess.TimeoutExpired) as e:
            reason = e.strerror if isinstance(e, OSError) else IT_TAKES_TOO_LONG
            self.message(CANT_LOOK_INTO.format(path=tilde(path), reason=reason))
            return
        if not lines:
            self.message(NOTHING_TO_REMOVE_HAS.format(path=tilde(path), name=name))
            return
        others = [n for i, _ in lines if i <= len(raw) for n in (raw[i - 1].split() or [""])[0].split(",")
                  if n.lower() != name.lower() and not n.startswith("|")]
        kept = f"{tilde(real)}.old"
        text: list[Text] = [IF_YOU_DONT_KNOW, "",
                            SERVERS_KEY_NOW.format(fingerprint=f.fingerprint or UNKNOWN_WORD), "",
                            WHAT_GOES_FROM_SAVED.format(path=tilde(path), name=name),
                            *[LINE_LINE_TEXT.format(line=n, text=key) for n, key in lines], ""]
        if others:
            text += [THOSE_LINES_ARE_ALSO.format(others=_some(others)), ""]
        asks = after_forgetting(strict)
        if not asks.endswith("asks."):
            text += [[(asks, self.warn)], ""]
        text.append(FILE_AS_IT_IS_NOW.format(kept=kept) +
                    (REPLACING_ONE_THATS_THERE if os.path.lexists(real + ".old") else "."))
        if self.confirm(FORGET_OLD_KEY_OF.format(host=f.host), text, {"f": FORGET_IT, "c": CANCEL}) != "f":
            return
        error = ""
        try:
            run = subprocess.run(["ssh-keygen", "-R", name, "-f", real], stdin=subprocess.DEVNULL, capture_output=True,
                                 text=True, errors="replace", timeout=SSH_TIMEOUT)
            still = bool(run.returncode)
            with suppress(OSError, subprocess.TimeoutExpired):  # it said it did, that has to do then
                still = still or bool(host_key_lines(name, real))
            if still:
                error = (run.stderr.strip().splitlines() or [SSH_KEYGEN_DIDNT_REMOVE])[-1]
        except (OSError, subprocess.TimeoutExpired) as e:
            error = (e.strerror or "") if isinstance(e, OSError) else SSH_KEYGEN_TAKES_TOO_LONG
        if error:
            self.message(OLD_KEY_IS_STILL_THERE.format(error=error))
            return
        more = []
        with suppress(NotChecked, Rejected, ValueError, OSError, subprocess.TimeoutExpired):
            values = self.effective(f.host, saved=True).values
            files = [os.path.realpath(os.path.expanduser(p)) for k in ("userknownhostsfile", "globalknownhostsfile")
                     for v in values.get(k, []) for p in v.split()]
            for p in dict.fromkeys(files):
                with suppress(OSError):  # it may not be ours to read, and the next one is
                    more += [p] if p != real and os.path.isfile(p) and host_key_lines(name, p) else []
        if more:
            self.message(FORGOTTEN_THERE_BUT_HAS_KEY.format(more=_some([tilde(p) for p in more]), name=name))
        else:
            self.message(FORGOTTEN_ASKS.format(asks=asks) + (
                ONLY_TYPE_YES.format(fingerprint=f.fingerprint or RIGHT_ONE) if asks.endswith("asks.") else
                IT_SHOULD_BE.format(fingerprint=f.fingerprint) if f.fingerprint else ""), good=True)
