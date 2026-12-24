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


class Tui:
    """sshcfg in a pty. screen() is whatever got drawn since the last clear."""
    CLEAR = b"\x1b[H\x1b[J"

    def __init__(self, config, home, path_dir, **env):
        self.out = b""
        self.status = None
        self.log = os.path.join(home, "ssh.log")
        env = dict(os.environ, HOME=home, TERM="vt100", FAKE_LOG=self.log,
                   PATH=path_dir + ":/usr/bin:/bin:/usr/sbin:/sbin", **{"LC_ALL": "en_US.UTF-8", **env})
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
            wait = 0
        return True

    def screen(self):
        text = self.out.rsplit(self.CLEAR, 1)[-1].decode("utf-8", "replace")
        text = re.sub(r"\x1b\[[\d;]*[Hf]", " ", text)
        text = re.sub(r"\x1b\[[?\d;]*[A-Za-z]|\x1b[()].|\x1b[=>78DEHM]|[\x00\x0e\x0f\x08]", "", text)
        return re.sub(r"\s+", " ", text)

    def until(self, check, what, timeout=5):
        end = time.time() + timeout
        while time.time() < end:
            alive = self.pump()
            if check():
                return
            if not alive:
                break
        raise AssertionError(f"{what}\n--- screen ---\n{self.screen()}")

    def wait_for(self, text, timeout=5):
        self.until(lambda: text in self.screen(), f"never saw {text!r}", timeout)

    def send(self, keys, expect=None):
        os.write(self.fd, keys.encode())
        if expect:
            self.wait_for(expect)

    def redraw(self):
        """Ctrl-L, so screen() holds the whole screen."""
        self.pump()
        n = self.out.count(self.CLEAR)
        self.send("\x0c")
        self.until(lambda: self.out.count(self.CLEAR) > n, "no redraw")
        self.pump(0.1)
        return self.screen()

    def resize(self, rows, cols):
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
            raise AssertionError(f"still running\n--- screen ---\n{self.screen()}")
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
