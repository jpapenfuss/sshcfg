from __future__ import annotations

import curses
import os
import re
import shutil
import signal
import string
import subprocess
import sys
import tempfile
import unittest
from typing import Any, Callable, Iterable
from unittest import mock

from helpers import fake_ssh, load, since, write
from test_edit import EditCase
from test_ui import CONFIG, UiCase

m = load()

MANY = "".join(f"Host h{n}\n  HostName 10.0.0.{n}\n  IdentityFile ~/.ssh/key{n}\n\n" for n in range(40)) + \
    "Host *\n  User u\n"


class Done(BaseException):
    pass


class Screen:
    """What App needs of a curses window. hook hands out the keys."""
    encoding = "utf-8"

    def __init__(self, hook: Callable[[], str | int], rows: int = 24, cols: int = 80) -> None:
        self.hook, self.rows, self.cols = hook, rows, cols
        self.clears = 0
        self.wait = -1
        self.pushed = []
        self.erase()

    def erase(self) -> None:
        self.grid = [[" "] * self.cols for _ in range(self.rows)]

    def clear(self) -> None:
        self.clears += 1
        self.erase()

    def getmaxyx(self) -> tuple[int, int]:
        return self.rows, self.cols

    def addstr(self, y: int, x: int, text: str, attr: int = 0) -> None:
        """Like the real one, it raises when text doesn't fit. Ignores attr."""
        for c in text:
            if y >= self.rows or x >= self.cols:
                raise curses.error("off screen")
            self.grid[y][x] = c
            x += 1

    def instr(self, y: int, x: int) -> bytes:
        return "".join(self.grid[y][x:]).encode()

    def move(self, y: int, x: int) -> None:
        pass

    def refresh(self) -> None:
        pass

    def timeout(self, wait: int) -> None:
        self.wait = wait

    def getch(self) -> int:
        return -1

    def get_wch(self) -> str | int:
        """The next key. One that was pushed back goes first."""
        if self.pushed:
            return self.pushed.pop()
        if self.wait == 0:
            raise curses.error("nothing there")
        return self.hook()

    def lines(self) -> list[str]:
        return ["".join(row).rstrip() for row in self.grid]


class KeyCase(unittest.TestCase):
    """The real App on a fake screen, quick enough to try every key there is."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        os.mkdir(os.path.join(self.dir, ".ssh"))
        patches = [mock.patch.multiple(curses, curs_set=mock.DEFAULT, raw=mock.DEFAULT, endwin=mock.DEFAULT,
                                       flushinp=mock.DEFAULT, has_colors=lambda: False),
                   mock.patch.multiple(m, ssh_home=lambda: self.dir, unsupported=lambda _: set(),
                                       validate=lambda *_: [], accepted_choices=lambda f: list(f.choices)),
                   mock.patch.object(m.App, "reports"),
                   mock.patch.object(m.App, "char", lambda app: app.scr.get_wch()),  # the fake screen has whole keys
                   mock.patch.object(m.App, "effective", side_effect=m.NotChecked("no ssh in here")),
                   mock.patch.object(m.subprocess, "call", return_value=0), mock.patch.object(m, "run_here", return_value=0),
                   mock.patch.dict(os.environ, HOME=self.dir, SSH_AUTH_SOCK="", HISTFILE="", ZDOTDIR="", XDG_DATA_HOME="",
                                   XDG_STATE_HOME=os.path.join(self.dir, "state"))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def session(self, keys: Iterable[str | int], text: str = MANY, size: tuple[int, int] = (24, 80),
                find: str = "", then: Iterable[str | int] = ()) -> list[tuple[list[str], int] | None]:
        """Send the keys, then more until one changes the screen.

        Returns the screens from the last key on, None if that quit.
        """
        store = m.Store(write(os.path.join(self.dir, "c"), text))
        self.addCleanup(store.close)
        keys, shots = list(keys), []
        then = iter(then)

        def hook() -> str | int:
            if len(keys) < 2:
                shots.append((screen.lines(), screen.clears))
            if not keys:
                if shots[-2:-1] and shots[-1] != shots[-2] and self.last:
                    raise Done
                self.last = next(then, None)
                if self.last is None:
                    raise Done
                return self.last
            return keys.pop(0)
        self.last = None
        screen = Screen(hook, *size)
        try:
            with mock.patch.object(curses, "ungetch",
                                   lambda k: screen.pushed.append(k if k > 255 else chr(k))), \
                    mock.patch.object(m.App, "any_key", lambda *_: ""):
                self.app = m.App(screen, store, None)
                self.app.run(find)
            shots.append(None)
        except Done:
            pass
        except SystemExit:
            shots.append(None)
        store.close()
        return shots[-2:]

    def working(self, *states: Iterable[str | int], **kwargs: Any) -> set[str | int]:
        """Every key that changes the screen in one of the states."""
        works = set()
        for before in states:
            left = [k for k in EVERY_KEY if k not in works]
            while left:  # keys that do nothing can share a session
                shots = self.session(before, then=left, **kwargs)
                if self.last is None:
                    break
                self.assertNotEqual(*shots)
                works.add(self.last)
                left = left[left.index(self.last) + 1:]
        return works


NAMES = {"Enter": m.ENTER, "Esc": ("\x1b",), "Space": (" ",), "Tab": ("\t",), "Shift-Tab": (curses.KEY_BTAB,),
         "Up": (curses.KEY_UP,), "Down": (curses.KEY_DOWN,), "PgUp": (curses.KEY_PPAGE,),
         "PgDn": (curses.KEY_NPAGE,), "Home": (curses.KEY_HOME,), "End": (curses.KEY_END,),
         "Backspace": m.BACKSPACE}
CAPITALS: set[str | int] = set(string.ascii_uppercase)
EVERY_KEY = [chr(n) for n in range(1, 128)] + sorted(
    {v for k, v in vars(curses).items() if k.startswith("KEY_")} - {curses.KEY_RESIZE, curses.KEY_MOUSE})


def codes(name: str) -> set[str | int]:
    """What the terminal sends for a key as the table writes it."""
    if name in NAMES:
        return set(NAMES[name])
    if name.startswith("Ctrl-"):
        return {chr(ord(name[5]) & 31)}
    assert len(name) == 1, f"no idea what key {name!r} is"
    return {name}


def listed(*screens: str) -> set[str | int]:
    """What the terminal sends for every key KEYS has for these screens."""
    return {c for b in m.KEYS if b.screen in screens for name in b.keys.split(", ") for c in codes(name)}


class CaseTests(EditCase):
    """What's on screen is what to press, and a capital is another key."""

    def test_k_and_shift_k(self):
        t = self.start("Host a\nHost b\n")
        t.send("j", "> b")
        t.send("k", "> a")
        t.send("K", "Keys")

    def test_capitals_do_nothing(self):
        t = self.start("Host a\nHost b\n")
        for key in "DQS":
            t.send(key, "Is Caps Lock on?")
            t.send("j")
            t.wait_for("q quit")
        t.send("d", "y delete")
        t.send("Y", "Is Caps Lock on?")
        self.assertIn("y delete", t.redraw())
        t.send("n", "q quit")
        self.assertIn("> b", t.redraw())

    def test_the_same_on_other_screens(self):
        for keys, there in (("e", "Alias"), ("K", "Keys"), ("v", "what ssh will do"), ("m", "Move b"), (",", "Settings")):
            with self.subTest(there):
                t = self.start("Host a\nHost b\n")
                t.send("j", "> b")
                t.send(keys, there)
                t.send("S", "Is Caps Lock on?")
                self.assertIn(there, t.redraw())
                t.close()

    def test_the_same_in_a_list_of_values(self):
        t = self.edit("a", "Host a\n  LocalForward 8080 10.0.0.1:80\n")
        self.pick(t, "Local forwards")
        t.wait_for("Add...")
        t.send("D", "Is Caps Lock on?")
        self.assertIn("Add...", t.redraw())

    def test_capitals_still_search(self):
        t = self.edit("a", "Host a\nHost Big\n")
        self.pick(t, "Jump through")
        t.wait_for("Enter select")
        t.send("B")
        self.assertNotIn("Caps Lock", t.redraw())
        t.send("\r", "> Jump through Big")


class TableTests(KeyCase):
    """The table against what the program does: try every key, see if anything happens.

    A key counts as working if it changes the screen in at least one of the states.
    """
    MIDDLE = "j" * 15
    FORM = MIDDLE + "e" + "j" * 6

    def same(self, works: set[str | int], table: set[str | int]) -> None:
        works, table = works - CAPITALS, table - CAPITALS  # nearly all of them get a word about Caps Lock
        self.assertEqual(sorted(map(repr, works - table)), [], "these work but aren't in KEYS")
        self.assertEqual(sorted(map(repr, table - works)), [], "these are in KEYS but do nothing")

    def test_list(self):
        self.same(self.working(self.MIDDLE, "/h\t" + self.MIDDLE), listed("any", "list"))

    def test_form(self):
        self.same(self.working(self.FORM, self.MIDDLE + "e/key\r"), listed("any", "form", "edit"))

    def test_read_only_form(self):
        text = f"Include {write(os.path.join(self.dir, 'inc'), MANY, 0o400)}\n"
        states = self.FORM, self.MIDDLE + "e/key\r"
        works, table = self.working(*states, text=text), listed("any", "form")
        for key in works - table - CAPITALS:
            self.session([*self.FORM, key], text=text)
            self.assertTrue(self.app.note.endswith("/inc is read-only here: you can't write there."), repr(key))
        self.assertEqual(table - works, set())

    def test_while_typing(self):
        # letters and backspace need no explaining, and the arrows are in the other half of the help
        for before, screen, home in (("/h", "filter", "list"), (self.FORM + "/key", "find", "form")):
            with self.subTest(screen):
                works = {k for k in self.working(before) if not (isinstance(k, str) and k.isprintable())}
                works -= set(m.BACKSPACE)
                self.assertEqual(works - listed("any", home, screen), set())
                self.assertEqual(listed(screen) - works, set())

    def test_question_mark_opens_it_and_is_listed(self):
        for screen, before in (("list", ""), ("form", "e")):
            _, (lines, _) = self.session(before + "?")
            self.assertIn(" Help ", "\n".join(lines))

    def test_every_key_shows_up(self):
        for before, screens in (("", ("any", "list", "filter")), ("e", ("any", "form", "edit", "find"))):
            _, (lines, _) = self.session(before + "?", size=(90, 140))
            text = " ".join(" ".join(lines).split())
            for b in m.KEYS:
                if b.screen in screens:
                    self.assertIn(f"{b.keys} {b.does}"[:45], text)

    def test_marks_are_explained(self):
        _, (lines, _) = self.session("e?", size=(90, 80))
        for mark in ("[*]", "[ ]", "[-]", "from ", "ignored", "ssh rejects this"):
            self.assertIn(mark, "\n".join(lines))


class FooterTests(KeyCase):
    LIST = "Enter connect  e edit  a add  c copy  d delete  g defaults  / filter  q quit"

    def foot(self, keys: Iterable[str | int], rows: int = 1, **kwargs: Any) -> str:
        """The bottom rows of the screen after these keys."""
        lines = self.session(["j", *keys], **kwargs)[-1][0]
        return "  ".join(ln.strip() for ln in lines[-rows:])

    def test_same_words_as_before(self):
        for keys, want in (
                ("", self.LIST),
                ("/h", "Enter connect  Tab keep filter  Esc clear"),
                ("/h\t", "Enter connect  e edit  a add  c copy  d delete  / filter  Esc show all  q quit"),
                ("cn\r\x1b", "Enter connect  e edit  a add  d delete  / filter  u undo  s save  q quit"),
                ("e", "Enter change  x unset  u undo  / find  Tab section  s save  Esc back"),
                ("e/x", "Enter done  Ctrl-U clear"),
                ("e/x\r", "Enter change  x unset  u undo  / find  n next  Tab section  s save  Esc back")):
            with self.subTest(keys):
                rows = 1 if len(want) <= 77 else 2
                self.assertEqual(self.foot(keys, rows), want)

    def test_nothing_goes_missing_when_it_wraps(self):
        self.assertEqual(self.foot("", 2, size=(24, 60)), self.LIST)
        self.assertEqual(self.foot("cn\r\x1b", 2, size=(24, 60)),
                         self.LIST.replace("q quit", "u undo  s save  q quit"))

    def test_read_only(self):
        text = f"Include {write(os.path.join(self.dir, 'inc'), MANY, 0o400)}\n"
        self.assertEqual(self.foot("e", text=text), "/ find  Tab section  Esc back")

    def test_help_is_always_in_the_corner(self):
        long = "Host " + "x" * 90 + "\n  Port 1\n\nHost b\n"
        for size in ((10, 60), (24, 80), (50, 200)):
            for keys in ("kj", "e", "/x\t", "cn\r\x1b", "cn\r"):
                with self.subTest(size=size, keys=keys):
                    lines = self.session(keys, long, size)[-1][0]
                    self.assertTrue(lines[0].endswith("  ? help"), lines[0])

    def test_not_where_it_does_nothing(self):
        for keys in ("a", "/x", "e/x", "d", "?"):
            with self.subTest(keys):
                self.assertNotIn("? help", self.session(keys)[-1][0][0])


class HelpTests(EditCase):
    def test_scrolls_when_small_and_esc_closes(self):
        t = self.start()
        t.resize(10, 60)
        t.wait_for("? help")
        t.send("?", "Other keys close")
        first = t.redraw()
        self.assertIn("Connect", first)
        self.assertNotIn("Leave sshcfg", first)
        t.send("j" * 150, "ssh rejects")
        t.send("\x1b", "? help")
        self.assertNotIn("Other keys", t.redraw())

    def test_any_key_closes_and_does_nothing_else(self):
        t = self.start()
        t.send("?", "Other keys close")
        t.send("d", "? help")
        self.assertNotIn("Delete web1", t.redraw())
        self.assertIn("> web1", t.screen())

    def test_keeps_the_place_in_a_form(self):
        t = self.edit("web1")
        self.pick(t, "Port", "?")
        t.wait_for("Unset it")
        t.send("\x1b", "? help")
        self.assertIn("> Port", t.redraw())

    def test_resize_keeps_it_open(self):
        t = self.start()
        t.send("?", "Other keys close")
        t.resize(90, 200)
        t.wait_for("Any key closes")
        t.wait_for("Leave sshcfg")

    def test_typable_everywhere(self):
        t = self.start()
        t.send("/?", "Filter: ?")
        t.send("\x1b", "q quit")
        t.send("e", "Esc back")
        t.send("/?", "Find: ?")
        t.send("\x1b", "Esc back")
        self.pick(t, "Address")
        self.type(t, "what?")
        t.wait_for("> Address what?")
        self.pick(t, "Alias")
        self.type(t, "web1 w?")
        t.wait_for("> Alias web1 w?")
        t.send("\x1b", "q quit")

    def test_typable_in_a_picker(self):
        t = self.start("".join(f"Host h{n}\n" for n in range(12)))
        t.send("e", "Esc back")
        self.pick(t, "Jump through")
        t.send("/?", "Jump through: ?")

    def test_ascii(self):
        t = self.start(LC_ALL="C")
        t.send("?", "Other keys close")
        self.assertTrue(t.out.isascii())


class FilterArgTests(UiCase):
    TEXT = "Host web1\n  User a\n\nHost web\n  User b\n\nHost db\n  HostName web.x\n\nHost other\n"

    def test_exact_alias_is_highlighted_and_enter_connects(self):
        t = self.start(self.TEXT, "Filter: web", args=["web"])
        self.assertIn("> web ", t.redraw())
        self.assertIn("web1", t.screen())
        self.assertNotIn("other", t.screen())
        self.assertEqual(t.connects(), [])
        t.send("\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- web"], "no connect")

    def test_no_exact_match_starts_at_the_top(self):
        t = self.start(self.TEXT, "Filter: we", args=["we"])
        self.assertIn("> web1", t.redraw())
        self.assertEqual(t.connects(), [])
        t.send("\x1b", "other")
        self.assertNotIn("Filter", t.redraw())

    def test_several_words(self):
        t = self.start(self.TEXT, "Filter: web x", args=["web", "x"])
        self.assertIn("> db ", t.redraw())
        self.assertNotIn("web1", t.screen())

    def test_no_match(self):
        t = self.start(self.TEXT, "Nothing matches", args=["nope"])
        t.send("\r")
        self.assertIn("Nothing matches", t.redraw())
        self.assertEqual(t.connects(), [])
        t.send("\x1b", "other")

    def test_included_host(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\n" + self.TEXT, "Filter: db1", args=["db1"])
        self.assertIn("> db1", t.redraw())

    def test_control_characters_stay_out_of_the_terminal(self):
        t = self.start(self.TEXT, "Nothing matches", args=["a\x1b]0;x\x07"])
        self.assertNotIn(b"\x1b]0;", t.out)


# main() with somewhere else for a home, since ssh_home() doesn't care about $HOME
RUN = """import sys
sys.path.insert(0, {tests!r})
from helpers import load
m = load()
m.ssh_home = lambda: {home!r}
sys.exit(m.main(sys.argv[1:]))
"""


class CliCase(UiCase):
    """No terminal anywhere."""

    def setUp(self):
        super().setUp()
        self.calls = os.path.join(self.home, "calls")
        fake_ssh(self.bin, f'echo "$@" >> {self.calls}\nexec {shutil.which("ssh")} "$@"\n')
        self.marker = os.path.join(self.home, "marker")

    def argv(self, *args: str) -> list[str]:
        """The command line for sshcfg with args, going by our home instead of the real one."""
        tests = os.path.dirname(os.path.abspath(__file__))
        return [sys.executable, "-B", "-c", RUN.format(tests=tests, home=self.home), *args]

    def env(self, **env: str) -> dict[str, str]:
        return {"HOME": self.home, "PATH": self.bin + ":/usr/bin:/bin:/usr/sbin:/sbin", **env}

    def run_(self, *args: str, text: str | None = None, **env: str) -> tuple[int, str]:
        """Run sshcfg without a terminal. Returns the exit code and what it printed, errors are in self.err."""
        if text is not None:
            write(self.config, text)
        done = subprocess.run(self.argv(*args), stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                              env=self.env(**env))
        self.err = done.stderr.decode()
        self.assertNotIn("Traceback", self.err)
        self.assertEqual(self.temps(), [])
        return done.returncode, done.stdout.decode()

    def ssh_ran(self) -> bool:
        return os.path.exists(self.calls)


class ListArgTests(CliCase):
    def test_aliases_one_per_line(self):
        text = "Host b a\nHost *.x\nHost a\n  Port 1\nMatch user q\nHost c !d\nHost *\n"
        self.assertEqual(self.run_("--list", text=text), (0, "b\na\nc\n"))
        self.assertEqual(self.err, "")
        self.assertFalse(self.ssh_ran())

    def test_other_config_and_included_hosts(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        only = write(os.path.join(self.home, "only"), "Host inner\n")
        other = write(os.path.join(self.home, "other"), f"Include {inc}\nHost z\n  Include {only}\n")
        self.assertEqual(self.run_("-F", other, "--list", text="Host mine\n"), (0, "z\ndb1\n"))
        self.assertEqual(self.run_("-F", other, "--list", "--long"), (0, "z\t\t\t\ndb1\t\tadmin\t\n"))

    def test_long(self):
        text = "Host w\n  HostName h\n  User u\n  IdentityFile ~/.ssh/k\nHost v\n  User \"a\tb\x1b[1m\"\n"
        self.assertEqual(self.run_("--list", "--long", text=text), (0, "w\th\tu\tk\nv\t\ta b?[1m\t\n"))

    def test_names_ssh_would_refuse_stay_out(self):
        # they end up on command lines
        text = 'Host ok $(id) a;b x\x1b[1m "sp ace" -oProxyCommand=x u@h \u6f22\n'
        self.assertEqual(self.run_("--list", text=text, LC_ALL="C"), (0, "ok\n\u6f22\n"))

    @since(9, 2)
    def test_ssh_agrees_on_the_names(self):
        for c in "!#%+-./:=[]^_~'`\"$\\;&<>|(){}, \x1b\u6f22":
            real = subprocess.run(["ssh", "-G", "-F", "/dev/null", "--", f"a{c}b"], capture_output=True).returncode
            if c != "," or real:  # openSUSE's takes it
                self.assertEqual(m.ssh_takes(f"a{c}b"), real == 0, repr(c))

    def test_rejected_config_still_lists(self):
        self.assertEqual(self.run_("--list", text="Nonsense 1\nHost a\n  Port x\n"), (0, "a\n"))
        self.assertFalse(self.ssh_ran())

    def test_match_exec_does_not_run(self):
        text = f'Match exec "touch {self.marker}"\nHost a\n'
        self.assertEqual(self.run_("--list", text=text), (0, "a\n"))
        self.assertFalse(os.path.exists(self.marker))

    def test_missing_config(self):
        self.assertEqual(self.run_("--list"), (0, ""))
        self.assertEqual(self.run_("-F", self.home + "/typo", "--list"), (1, ""))
        self.assertIn("typo: No such file", self.err)
        self.assertEqual(self.run_("-F", self.home, "--list"), (1, ""))

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_unreadable_include_says_the_list_is_short(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n", 0)
        self.assertEqual(self.run_("--list", text=f"Include {inc}\nHost a\n"), (1, "a\n"))
        self.assertIn("Permission denied", self.err)

    def test_works_without_ssh(self):
        write(self.config, "Host a\n")
        self.assertEqual(self.run_("--list", PATH="/nowhere"), (0, "a\n"))

    def test_closed_pipe_is_quiet(self):
        for flag, text in (("--list", "Host a\n"), ("--check", "Port x\n")):
            with self.subTest(flag):
                write(self.config, text)
                r, w = os.pipe()
                os.close(r)
                done = subprocess.run(self.argv(flag), stdin=subprocess.DEVNULL, stdout=w, stderr=subprocess.PIPE,
                                      env=self.env())
                os.close(w)
                self.assertEqual((done.returncode, done.stderr), (-signal.SIGPIPE, b""))
                self.assertEqual(self.temps(), [])


class CheckArgTests(CliCase):
    def test_fine(self):
        self.assertEqual(self.run_("--check", text=CONFIG), (0, f"{self.config}: OK\n"))
        self.assertTrue(self.ssh_ran())
        self.assertEqual(self.text(), CONFIG)

    def test_a_host_thats_there_twice(self):
        self.assertEqual(self.run_("--check", text="Host a\n  HostName x\nHost a\n  HostName y\n"), (0, f"{self.config}: OK\n"))
        self.assertIn("a is set up more than once, on lines 1, 3.", self.err)
        self.run_("--check", text=CONFIG)
        self.assertEqual(self.err, "")

    def test_problems(self):
        code, out = self.run_("--check", text="Host a\n  Port x\n")
        self.assertEqual(code, 1)
        self.assertIn(f"{self.config}:2: ", out)

    def test_token_only_one_host_trips_over(self):
        code, out = self.run_("--check", text="Host a\n  HostName %z\n")
        self.assertEqual(code, 1)
        self.assertIn(f"{self.config}:2: ", out)

    def test_other_config(self):
        other = write(os.path.join(self.home, "other"), "Port x\n", 0o666)
        code, out = self.run_("-F", other, "--check", text=CONFIG)
        self.assertEqual((code, out.startswith(f"{other}:1: ")), (1, True))

    def test_included_file(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  Port x\n")
        code, out = self.run_("--check", text=f"Include {inc}\n")
        self.assertEqual(code, 1)
        self.assertIn(f"{inc} line 2: ", out)

    def test_missing_config(self):
        self.assertEqual(self.run_("--check"), (0, f"{self.config}: doesn't exist, nothing to check\n"))
        self.assertEqual(self.run_("-F", self.home + "/typo", "--check"), (2, ""))
        self.assertIn("typo", self.err)
        os.rmdir(self.ssh_dir)
        done = subprocess.run(self.argv("--check"), stdin=subprocess.DEVNULL, capture_output=True, env=self.env())
        self.assertEqual((done.returncode, done.stderr), (0, b""))

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_not_allowed_to_look(self):
        write(self.config, CONFIG, 0)
        self.assertEqual(self.run_("--check"), (2, ""))
        self.assertIn("Permission denied", self.err)

    def test_match_exec_without_a_terminal(self):
        code, out = self.run_("--check", text=f'Match exec "touch {self.marker}"\n  Port 1\n')
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not checked", self.err)
        self.assertIn("Match exec", self.err)
        self.assertFalse(os.path.exists(self.marker))
        self.assertFalse(self.ssh_ran())

    def test_match_exec_in_a_terminal_asks(self):
        text = f'Match exec "touch {self.marker}"\n  Port 1\n'
        t = self.start(text, "[y/N]", args=["--check"])
        t.send("n\r")
        self.assertEqual(t.wait_exit(), 2)
        self.assertFalse(os.path.exists(self.marker))
        t = self.start(text, "[y/N]", args=["--check"])
        t.send("y\r")
        t.until(lambda: b": OK" in t.out, "no verdict")
        self.assertEqual(t.wait_exit(), 0)
        self.assertTrue(os.path.exists(self.marker))
        t = self.start(text, "[y/N]", args=["--check"])
        self.assertEqual(t.interrupt(), 2)
        self.assertEqual(self.temps(), [])

    def test_writable_by_others(self):
        write(self.config, CONFIG, 0o666)
        code, out = self.run_("--check")
        self.assertEqual(code, 1)
        self.assertIn("chmod", out)

    def test_no_ssh(self):
        write(self.config, CONFIG)
        self.assertEqual(self.run_("--check", PATH="/nowhere"), (2, ""))
        self.assertIn("ssh not found", self.err)

    def test_not_a_file(self):
        self.assertEqual(self.run_("-F", "/dev/null", "--check"), (2, ""))


class ArgTests(CliCase):
    def test_version_and_help(self):
        self.assertRegex(m.VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(self.run_("--version"), (0, f"sshcfg {m.VERSION}\n"))
        code, out = self.run_("--help")
        self.assertEqual(code, 0)
        for text in ("examples:", "sshcfg web", "--list", "--check", "-F file"):
            self.assertIn(text, out)
        self.assertLessEqual(max(map(len, out.splitlines())), 80)

    def test_what_makes_no_sense_is_refused(self):
        for args in (["--list", "--check"], ["--long"], ["--list", "web"], ["--check", "web"], ["--check", "--long"]):
            with self.subTest(args):
                self.assertEqual(self.run_(*args, text=CONFIG), (2, ""))
                self.assertIn("usage:", self.err)

    def test_filter_without_a_terminal(self):
        self.assertEqual(self.run_("web", text=CONFIG), (1, ""))
        self.assertIn("needs a terminal", self.err)

    def test_match_exec_without_a_terminal(self):
        # nobody there to answer, so no question
        self.assertEqual(self.run_(text=f'Match exec "touch {self.marker}"\n  Port 1\n'), (1, ""))
        self.assertEqual(self.err, "sshcfg: needs a terminal\n")
        self.assertFalse(os.path.exists(self.marker))
        self.assertFalse(self.ssh_ran())

    def test_completion_in_the_docs(self):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "command-line.md")) as f:
            line = re.search(r"^complete .* sshcfg$", f.read(), re.M).group(0)
        write(self.config, "Host web1 web2 db\n")
        write(os.path.join(self.home, "argv"), "\0".join(self.argv("--list")))
        script = f"""sshcfg() {{ local a=(); while IFS= read -r -d '' x; do a+=("$x"); done < <(cat {self.home}/argv; printf '\\0')
            "${{a[@]}}"; }}
            {line}
            words=$(complete -p sshcfg | sed "s/.*-W '\\(.*\\)' sshcfg/\\1/")
            compgen -W "$words" -- we"""
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=self.env())
        self.assertEqual(done.stdout.split(), ["web1", "web2"], done.stderr)


if __name__ == "__main__":
    unittest.main()
