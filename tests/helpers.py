from __future__ import annotations

import codecs
import contextlib
import fcntl
import importlib.util
import locale
import marshal
import os
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unicodedata
import unittest
from functools import lru_cache
from importlib.machinery import SourceFileLoader
from typing import Any, Callable, Iterable

sys.dont_write_bytecode = True  # no .pyc litter. Too late for this file and the one that imports it, -B gets those too

# a test that forgets to say where our own files go must not end up in the real ones. Nothing can exist below a file
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_STATE_HOME"] = "/dev/null/sshcfg-tests"

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "sshcfg")
OURS = SCRIPT  # some tests run another one


@lru_cache(maxsize=None)
def builder() -> Any:
    """build.py as a module. Not on sys.path, others have a build too."""
    spec = importlib.util.spec_from_file_location("sshcfg_build", os.path.join(ROOT, "build.py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules["sshcfg_build"] = module
    spec.loader.exec_module(module)
    return module


# the tests are about the script people get, so it has to be there and up to date
if os.path.exists(os.path.join(ROOT, "build.py")) and builder().stale(ROOT):
    try:
        builder().build(ROOT)
    except builder().BuildError as e:
        sys.exit(str(e))

# Python never keeps the compiled code of a script, and compiling this one is most of what starting it takes. So do that
# once and lend it to every start, in a file without a name
BOOT = """\
import marshal, os, sys
fd, sys.argv = int(sys.argv[1]), sys.argv[2:]
sys.path[0], __file__ = os.path.dirname(sys.argv[0]), sys.argv[0]
code = marshal.loads(os.pread(fd, os.fstat(fd).st_size, 0))
os.close(fd)
del fd, marshal, os, sys
exec(code)
"""


@lru_cache(maxsize=None)
def compiled() -> int:
    """The descriptor of that file."""
    with open(OURS, "rb") as f:
        code = compile(f.read(), OURS, "exec", dont_inherit=True)
    with tempfile.TemporaryFile() as out:
        out.write(marshal.dumps(code))
        out.flush()
        fd = os.dup(out.fileno())
    os.set_inheritable(fd, True)
    return fd


def load() -> Any:
    """The script as a module. Always the same one, so its classes compare equal between tests."""
    if "sshcfg" in sys.modules:
        return sys.modules["sshcfg"]
    loader = SourceFileLoader("sshcfg", SCRIPT)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("sshcfg", loader))
    # dataclasses look the module up here on 3.9
    sys.modules["sshcfg"] = module
    loader.exec_module(module)
    return module


def doc(text: str) -> Any:
    """A Document of that text."""
    return load().Document.from_bytes(text.encode())


def utf8_locale() -> str:
    """A UTF-8 locale this machine has. Slim linux images only have C.UTF-8, older macOS doesn't have that one."""
    old = locale.setlocale(locale.LC_ALL)
    try:
        for name in ("en_US.UTF-8", "C.UTF-8"):
            try:
                locale.setlocale(locale.LC_ALL, name)
                return name
            except locale.Error:
                pass
    finally:
        locale.setlocale(locale.LC_ALL, old)
    return "C.UTF-8"


UTF8 = utf8_locale()


def once(question: str, ask: Callable[[], str]) -> str:
    """ask() about this machine's ssh, once. The answer goes in the environment, where the processes we start find it.

    tests/run.py imports every test before it starts them, so they don't all launch ssh to ask the same.
    """
    key = "SSHCFG_TESTS_" + question.replace("=", ":")  # no = in a name
    if key not in os.environ:
        os.environ[key] = ask()
    return os.environ[key]


def takes_trailing_comments() -> bool:
    """Whether this ssh does. 8.5 and older call a # after an option garbage."""
    return ssh_has("Port=1 # x")


def since(*version: int) -> Callable[[Any], Any]:
    """Skip a test that's about something ssh does only since that version."""
    text = once("VERSION", lambda: subprocess.run(["ssh", "-V"], stdin=subprocess.DEVNULL, capture_output=True,
                                                  text=True).stderr)
    m = re.search(r"OpenSSH_(\d+)\.(\d+)", text)
    return unittest.skipIf(bool(m) and tuple(map(int, m.groups())) < version, f"needs OpenSSH {version[0]}.{version[1]}")


def ssh_has(*options: str) -> bool:
    """Whether this ssh takes these options, like Tag=x."""
    args = ["ssh", "-T", "-G", "-F", "/dev/null", *(a for o in options for a in ("-o", o)), "h"]
    return once("HAS " + " ".join(options), lambda: "yes" if subprocess.run(
        args, stdin=subprocess.DEVNULL, capture_output=True).returncode == 0 else "") == "yes"


def write(path: str, text: str | bytes, mode: int = 0o600) -> str:
    """Make a file, its folder too, and return path. ssh rejects group-writable includes, so don't trust the umask."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.realpath(path) == STUB:
        os.unlink(path)  # a test with its own ssh, don't write through fake_ssh's link
    with open(path, "wb") as f:
        f.write(text.encode() if isinstance(text, str) else text)
    os.chmod(path, mode)
    return path


FAKE_SSH = """\
case " $* " in *" -G "*) exec {real} "$@";; esac
echo "$@" >> "$FAKE_LOG"
eval "$FAKE_DO"
exit ${{FAKE_RC:-0}}
"""
STUB = os.path.join(os.path.dirname(os.path.realpath(__file__)), "bin", "ssh")


def fake_ssh(path_dir: str, script: str | None = None) -> None:
    """Put an ssh in path_dir. It does a real ssh -G, but connecting only logs. Or run script, in sh, instead.

    $FAKE_LOG is where it logs, $FAKE_DO runs after that and $FAKE_RC is what it exits with.
    """
    # macOS scans every new executable before it runs, and now and then that hangs for 60s.
    # So never write one: link to a stub that sources the script, which is just data
    if not os.access(STUB, os.X_OK):
        raise RuntimeError(f"{STUB} isn't executable, tests would run the real ssh")
    write(os.path.join(path_dir, "ssh.sh"), script or FAKE_SSH.format(real=shutil.which("ssh")))
    link = os.path.join(path_dir, "ssh")
    if not os.path.lexists(link):
        os.symlink(STUB, link)


@lru_cache(maxsize=None)
def wide(char: str) -> bool:
    """Whether it takes two columns."""
    return unicodedata.east_asian_width(char[0]) in "WF" if char else False


class Term:
    """Just enough of a terminal to know what's on screen.

    A wide character sits in its first cell and leaves "" in the second, so a grid index is a real column.
    """
    CODES = re.compile(r"\x1b\[([?>\d;]*)([A-Za-z@])|\x1b[()].|\x1b[=>78DEHM]")

    def __init__(self, rows: int, cols: int) -> None:
        self.text = ""  # an escape sequence that's still incomplete
        self.last = " "  # what "repeat" repeats, linux has that one for xterm
        self.wiped: list[list[str]] = []  # what was on screen just before the last clear
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.resize(rows, cols)

    def resize(self, rows: int, cols: int) -> None:
        """Start over with an empty screen of that size."""
        self.rows, self.cols = rows, cols
        self.grid = [[" "] * cols for _ in range(rows)]
        self.y = self.x = 0
        self.top, self.bottom = 0, rows - 1  # scroll region
        self.saved = 0, 0

    def shift(self, a: int, b: int, n: int) -> None:
        """Move rows a to b up by n, or down if negative."""
        blank = [[" "] * self.cols for _ in range(min(abs(n), b - a + 1))]
        rows = self.grid[a:b + 1]
        self.grid[a:b + 1] = rows[n:] + blank if n > 0 else blank + rows[:n]

    def feed(self, data: bytes) -> None:
        """Take in what the program wrote, cut off anywhere."""
        self.text += self.decoder.decode(data)
        i = 0
        while i < len(self.text):
            c = self.text[i]
            if c == "\x1b":
                code = self.CODES.match(self.text, i)
                if code:
                    if code.group(0) == "\x1b7":
                        self.saved = self.y, self.x
                    elif code.group(0) == "\x1b8":
                        self.y, self.x = self.saved
                    elif code.group(0) == "\x1bM":
                        if self.y == self.top:
                            self.shift(self.top, self.bottom, -1)
                        else:
                            self.y = max(0, self.y - 1)
                    self.escape(code.group(1), code.group(2))
                    i = code.end()
                    continue
                if len(self.text) - i < 20:  # the rest is still on its way
                    break
            i += 1
            if c == "\r":
                self.x = 0
            elif c == "\n":
                if self.y == self.bottom:
                    self.shift(self.top, self.bottom, 1)
                else:
                    self.y = min(self.rows - 1, self.y + 1)
            elif c == "\b":
                self.x = max(0, self.x - 1)
            elif c == "\t":
                self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
            elif c >= " ":
                self.last = c
                self.draw(c)
        self.text = self.text[i:]

    def draw(self, c: str) -> None:
        """Put one character at the cursor and move on."""
        inside = self.y < self.rows and self.x < self.cols
        beside = sys.platform == "linux" and unicodedata.category(c) == "Mc"  # gets a column of its own there
        if unicodedata.category(c)[0] == "M" and not beside or "\u1160" <= c <= "\u11ff":  # goes on top of the one before
            if inside and self.x:
                row = self.grid[self.y]
                row[self.x - (2 if row[self.x - 1] == "" and self.x > 1 else 1)] += c
            return
        size = 2 if wide(c) else 1
        if inside:
            row = self.grid[self.y]
            whole = size == 1 and row[self.x] != "" and not wide(row[self.x])  # nearly always, and mend() takes a while
            row[self.x:self.x + size] = [c, ""][:min(size, self.cols - self.x)]
            if not whole:
                self.mend(row)
        self.x += size

    @staticmethod
    def mend(row: list[str]) -> None:
        """Overwriting half of a wide character takes the other half with it."""
        text = "".join(row)
        if text.isascii() and len(text) == len(row):  # hardly any row has one, and this runs for every character
            return
        for x, c in enumerate(row):
            if c == "" and not (x and wide(row[x - 1])) or wide(c) and row[x + 1:x + 2] != [""]:
                row[x] = " "

    def escape(self, args: str | None, code: str | None) -> None:
        """Do one escape sequence: its numbers, and the letter at the end. Ignores the ones it doesn't know."""
        nums = [int(n) if n.isdigit() else 0 for n in (args or "").split(";")]
        n = max(1, nums[0])
        row = self.grid[min(self.y, self.rows - 1)]
        if code == "H":
            self.y, self.x = n - 1, max(1, (nums + [1])[1]) - 1
        elif code == "A":
            self.y = max(0, self.y - n)
        elif code == "B":
            self.y = min(self.rows - 1, self.y + n)
        elif code == "C":
            self.x += n
        elif code == "D":
            self.x = max(0, self.x - n)
        elif code == "G":
            self.x = n - 1
        elif code == "d":
            self.y = n - 1
        elif code == "K":
            a, b = [(self.x, self.cols), (0, self.x + 1), (0, self.cols)][nums[0]]
            row[a:b] = [" "] * (b - a)
        elif code == "b":
            for _ in range(n):
                self.draw(self.last)
        elif code == "X":
            end = min(self.cols, self.x + n)
            row[self.x:end] = [" "] * (end - self.x)
        elif code == "P":
            row[self.x:] = row[self.x + n:] + [" "] * min(n, self.cols - self.x)
        elif code == "@":
            row[self.x:] = ([" "] * n + row[self.x:])[:self.cols - self.x]
        elif code == "L":
            self.shift(self.y, self.bottom, -n)
        elif code == "M":
            self.shift(self.y, self.bottom, n)
        elif code == "S":
            self.shift(self.top, self.bottom, n)
        elif code == "T":
            self.shift(self.top, self.bottom, -n)
        elif code == "r":
            self.top, self.bottom = n - 1, ((nums + [0])[1] or self.rows) - 1
            self.y = self.x = 0
        elif code == "J":
            if nums[0] == 2 or self.y == self.x == 0:
                self.wiped = [r[:] for r in self.grid]
            for y in range(0 if nums[0] == 2 else self.y, self.rows):
                a = self.x if y == self.y and nums[0] == 0 else 0
                self.grid[y][a:] = [" "] * (self.cols - a)
        self.mend(row)


class Tui:
    """sshcfg in a pty, 80x24 to start with. Close it when done, or it keeps running."""
    CLEAR = b"\x1b[H\x1b[J"
    reads = False  # True to stay on what a short session left on screen, else we press a key there like anybody
    answered = 0
    escaped = 0.0  # when we last sent an Esc
    before = 0  # and how much it had written by then

    def __init__(self, config: str, home: str, path_dir: str, args: Iterable[str] = (), **env: str) -> None:
        """Start it with -F config and args. path_dir goes first in PATH, for fake_ssh(). env wins over ours."""
        self.out = b""  # everything it ever wrote
        self.repaints = 0  # clears there have to have been, see resize()
        self.term = Term(24, 80)
        self.status: int | None = None  # exit code once it's done, or minus the signal
        self.log = os.path.join(home, "ssh.log")
        ours = {k: v for k, v in os.environ.items() if k not in ("NO_COLOR", "COLORFGBG", "COLORTERM")}
        env = {**ours, "HOME": home, "TERM": "vt100", "FAKE_LOG": self.log, "LC_ALL": UTF8,
               "XDG_STATE_HOME": os.path.join(home, "state"), "XDG_CONFIG_HOME": os.path.join(home, "config"),
               "PATH": path_dir + ":/usr/bin:/bin:/usr/sbin:/sbin",
               # these lead to the real shell history, the last one to the real agent
               "HISTFILE": "", "ZDOTDIR": "", "XDG_DATA_HOME": "", "SSH_AUTH_SOCK": "",
               "VISUAL": "/nowhere", **env}  # or it offers to open theirs
        for name in ("LINES", "COLUMNS", "ESCDELAY"):
            env.pop(name, None)
        start = ["-c", BOOT, str(compiled()), SCRIPT] if SCRIPT == OURS else [SCRIPT]
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                signal.signal(signal.SIGINT, signal.SIG_DFL)  # background jobs start out ignoring it
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
                os.execve(sys.executable, [sys.executable, "-B", *start, "-F", config, *args], env)
            finally:
                os._exit(127)

    def pump(self, wait: float = 0.05) -> bool:
        """Read what's there, waiting that many seconds for the first of it. False once it hung up."""
        while select.select([self.fd], [], [], wait)[0]:
            try:
                data = os.read(self.fd, 65536)
            except OSError:  # linux says EIO at hangup
                return False
            if not data:
                return False
            self.out += data
            self.term.feed(data)
            wait = 0
        return True

    def lines(self) -> list[str]:
        """The screen by row, without the spaces at the end."""
        return ["".join(row).rstrip() for row in self.term.grid]

    def screen(self) -> str:
        """All of it, with whitespace squeezed."""
        return " ".join(" ".join(self.lines()).split())

    def until(self, check: Callable[[], object], what: str, timeout: float = 20) -> None:
        """Wait until check() is true. If that never happens it fails, with what and the screen as the message."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            alive = self.pump()
            if check():
                return self.settle()
            asked = self.out.count(b"ssh is done. Press any key")
            if asked > self.answered and not self.reads:
                self.answered = asked
                os.write(self.fd, b" ")
            if not alive:
                break
        raise AssertionError(f"{what}\n--- screen ---\n{chr(10).join(self.lines())}")

    def settle(self) -> None:
        """Read until it's quiet. A screen comes in pieces: Linux waits for vt100's delays, a Mac's pty holds little."""
        end = time.monotonic() + 1  # some screens never stop
        size = -1
        while size != len(self.out) and time.monotonic() < end:
            size = len(self.out)
            if not self.pump(0.03):
                return

    def wait_for(self, text: str, timeout: float = 20) -> None:
        """Wait until that's somewhere in screen()."""
        self.until(lambda: text in self.screen(), f"never saw {text!r}", timeout)

    def send(self, keys: str, expect: str | None = None) -> None:
        """Type keys. With expect, wait until that's on screen. It may have been there before."""
        # right behind an Esc it'd be Alt and that key. So see it react first, there's nearly always something to repaint
        while (since := time.monotonic() - self.escaped) < 0.15 or since < 2 and len(self.out) == self.before:
            self.pump(0.02)
        self.before = len(self.out)
        os.write(self.fd, keys.encode())
        self.escaped = time.monotonic() if keys.endswith("\x1b") else 0
        if expect:
            self.wait_for(expect)

    def spot(self, text: str) -> tuple[int, int]:
        """The row and column where text starts, the lowest one if there are more."""
        self.redraw()
        for y, line in reversed(list(enumerate(self.lines()))):
            if text in line:
                return y, len(line[:line.index(text)])  # fine as long as nothing before it is wide
        raise AssertionError(f"no {text!r}\n" + "\n".join(self.lines()))

    def mouse(self, y: int, x: int, codes: str = "0M 0m") -> None:
        """Send what a terminal does for the mouse there: button and M for down or m for up. 64 and 65 are the wheel."""
        self.send("".join(f"\x1b[<{c[:-1]};{x + 1};{y + 1}{c[-1]}" for c in codes.split()))

    def click(self, text: str, expect: str | None = None, times: int = 1) -> None:
        """Click on text, then wait for expect like send()."""
        y, x = self.spot(text)
        for _ in range(times):
            self.mouse(y, x)
        if expect:
            self.wait_for(expect)

    def clears(self) -> int:
        """How often it has cleared the screen."""
        return len(re.findall(rb"\x1b\[H\x1b\[2?J", self.out))

    def redraw(self) -> str:
        """screen() after a Ctrl-L, so every key and resize before it has been dealt with. No need to wait first."""
        self.pump(0)
        want = max(self.clears(), self.repaints) + 2
        # nothing says when a repaint is complete, so ask for two: the second starts when the first is done
        self.send("\x0c\x0c")
        self.until(lambda: self.clears() >= want, "no redraw")
        self.term.grid = self.term.wiped  # the rest of the second only paints the same again
        return self.screen()

    def resize(self, rows: int, cols: int) -> None:
        """Change the window's size. The program hears of it by signal, redraw() waits for that."""
        if (rows, cols) != (self.term.rows, self.term.cols):  # no signal otherwise
            self.repaints = self.clears() + 1  # it can come late
        self.term.resize(rows, cols)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
        # it can take more than one repaint, and redraw() would take the last for its own. Give up if it's busy elsewhere
        end, size = time.monotonic() + 1, -1
        while time.monotonic() < end and (self.clears() < self.repaints or size != len(self.out)):
            size = len(self.out)
            self.pump(0.1)

    def connects(self) -> list[str]:
        """The arguments of every connection so far, as fake_ssh() logged them."""
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def wait_exit(self, timeout: float = 20) -> int:
        """Wait for it to quit by itself. Returns the exit code, or minus the signal."""
        end = time.monotonic() + timeout
        while self.status is None and time.monotonic() < end:
            self.pump()
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.status = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
        if self.status is None:
            raise AssertionError(f"still running\n--- screen ---\n{chr(10).join(self.lines())}")
        return self.status

    def interrupt(self) -> int:
        """Ctrl-C at a question on the plain terminal, until it quits. Returns what wait_exit() does.

        Python's input() misses one that comes between the question and the read. Anybody would press it again.
        """
        for _ in range(9):
            self.send("\x03")
            with contextlib.suppress(AssertionError):
                return self.wait_exit(2)
        return self.wait_exit()

    def close(self) -> int:
        """Kill it if it's still there. Fine to call twice."""
        if self.fd is not None:
            if self.status is None:
                os.kill(self.pid, signal.SIGKILL)
            # macOS won't let it finish exiting while pty output sits unread
            os.close(self.fd)
            self.fd = None
        if self.status is None:
            self.status = os.waitpid(self.pid, 0)[1]
        return self.status
