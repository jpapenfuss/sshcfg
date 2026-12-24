import codecs
import fcntl
import importlib.util
import os
import pty
import re
import select
import shutil
import signal
import struct
import sys
import termios
import time
from importlib.machinery import SourceFileLoader

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sshcfg")


def load():
    if "sshcfg" in sys.modules:
        return sys.modules["sshcfg"]
    # no .pyc litter next to the script
    sys.dont_write_bytecode = True
    loader = SourceFileLoader("sshcfg", SCRIPT)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("sshcfg", loader))
    # dataclasses look the module up here on 3.9
    sys.modules["sshcfg"] = module
    loader.exec_module(module)
    return module


def doc(text):
    return load().Document.from_bytes(text.encode())


def write(path, text, mode=0o600):
    """ssh rejects group-writable includes, so don't trust the umask."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text.encode() if isinstance(text, str) else text)
    os.chmod(path, mode)
    return path


FAKE_SSH = """#!/bin/sh
case " $* " in *" -G "*) exec {real} "$@";; esac
echo "$@" >> "$FAKE_LOG"
eval "$FAKE_DO"
exit ${{FAKE_RC:-0}}
"""


def fake_ssh(path_dir):
    """Real ssh -G, but connecting only logs."""
    os.chmod(write(os.path.join(path_dir, "ssh"), FAKE_SSH.format(real=shutil.which("ssh"))), 0o700)


class Term:
    """Just enough of a terminal to know what's on screen."""
    CODES = re.compile(r"\x1b\[([?>\d;]*)([A-Za-z@])|\x1b[()].|\x1b[=>78DEHM]")

    def __init__(self, rows, cols):
        self.text = ""
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.resize(rows, cols)

    def resize(self, rows, cols):
        self.rows, self.cols = rows, cols
        self.grid = [[" "] * cols for _ in range(rows)]
        self.y = self.x = 0

    def feed(self, data):
        self.text += self.decoder.decode(data)
        i = 0
        while i < len(self.text):
            c = self.text[i]
            if c == "\x1b":
                code = self.CODES.match(self.text, i)
                if code:
                    self.escape(code.group(1), code.group(2))
                    i = code.end()
                    continue
                if len(self.text) - i < 20:  # the rest is still on its way
                    break
            i += 1
            if c == "\r":
                self.x = 0
            elif c == "\n":
                self.y += 1
                if self.y == self.rows:
                    self.y -= 1
                    self.grid = self.grid[1:] + [[" "] * self.cols]
            elif c == "\b":
                self.x = max(0, self.x - 1)
            elif c == "\t":
                self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
            elif c >= " ":
                if self.y < self.rows and self.x < self.cols:
                    self.grid[self.y][self.x] = c
                self.x += 1
        self.text = self.text[i:]

    def escape(self, args, code):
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
        elif code == "X":
            end = min(self.cols, self.x + n)
            row[self.x:end] = [" "] * (end - self.x)
        elif code in ("L", "M"):
            for _ in range(n):  # insert or delete a line, the rest shifts
                self.grid.insert(self.y if code == "L" else self.rows - 1, [" "] * self.cols)
                self.grid.pop(self.rows if code == "L" else self.y)
        elif code == "J":
            for y in range(0 if nums[0] == 2 else self.y, self.rows):
                a = self.x if y == self.y and nums[0] == 0 else 0
                self.grid[y][a:] = [" "] * (self.cols - a)


class Tui:
    """sshcfg in a pty."""
    CLEAR = b"\x1b[H\x1b[J"

    def __init__(self, config, home, path_dir, **env):
        self.out = b""
        self.term = Term(24, 80)
        self.status = None
        self.log = os.path.join(home, "ssh.log")
        env = {**os.environ, "HOME": home, "TERM": "vt100", "FAKE_LOG": self.log, "LC_ALL": "en_US.UTF-8",
               "PATH": path_dir + ":/usr/bin:/bin:/usr/sbin:/sbin", **env}
        for name in ("LINES", "COLUMNS", "ESCDELAY"):
            env.pop(name, None)
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
                os.execve(sys.executable, [sys.executable, SCRIPT, "-F", config], env)
            finally:
                os._exit(127)

    def pump(self, wait=0.05):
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

    def lines(self):
        return ["".join(row).rstrip() for row in self.term.grid]

    def screen(self):
        """All of it, with whitespace squeezed."""
        return " ".join(" ".join(self.lines()).split())

    def until(self, check, what, timeout=5):
        end = time.time() + timeout
        while time.time() < end:
            alive = self.pump()
            if check():
                return
            if not alive:
                break
        raise AssertionError(f"{what}\n--- screen ---\n{chr(10).join(self.lines())}")

    def wait_for(self, text, timeout=5):
        self.until(lambda: text in self.screen(), f"never saw {text!r}", timeout)

    def send(self, keys, expect=None):
        os.write(self.fd, keys.encode())
        if expect:
            self.wait_for(expect)

    def clears(self):
        return len(re.findall(rb"\x1b\[H\x1b\[2?J", self.out))

    def redraw(self):
        """Ctrl-L, so every key before it has been dealt with."""
        self.pump()
        n = self.clears()
        self.send("\x0c")
        self.until(lambda: self.clears() > n, "no redraw")
        self.pump(0.02)
        return self.screen()

    def resize(self, rows, cols):
        self.term.resize(rows, cols)
        fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def connects(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return f.read().splitlines()

    def wait_exit(self, timeout=5):
        end = time.time() + timeout
        while self.status is None and time.time() < end:
            self.pump()
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.status = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
        if self.status is None:
            raise AssertionError(f"still running\n--- screen ---\n{chr(10).join(self.lines())}")
        return self.status

    def close(self):
        if self.fd is not None:
            if self.status is None:
                os.kill(self.pid, signal.SIGKILL)
            # macOS won't let it finish exiting while pty output sits unread
            os.close(self.fd)
            self.fd = None
        if self.status is None:
            self.status = os.waitpid(self.pid, 0)[1]
        return self.status
