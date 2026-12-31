"""Keys that arrive in odd ways, and Ctrl-Z while something else has the terminal."""
from __future__ import annotations

import fcntl
import os
import pty
import signal
import struct
import subprocess
import sys
import termios
import time

from helpers import SCRIPT, UTF8, Term, Tui, fake_ssh, load, write
from test_edit import EditCase


class KeyTests(EditCase):
    def raw(self, t: Tui, *parts: bytes, wait: float = 0.15) -> None:
        """Send bytes as they are, with a pause between the parts."""
        for part in parts:
            os.write(t.fd, part)
            end = time.monotonic() + wait
            while time.monotonic() < end:
                t.pump(.02)

    def test_a_byte_that_isnt_text(self):
        for junk in (b"\xfc", b"\xc3", b"\xe2\x82", b"\xf0\x9f", b"\xc3\xe2"):
            with self.subTest(junk):
                t = self.edit("a", "Host a\n  HostName x\n")
                self.pick(t, "Address")
                t.wait_for("Enter accept")
                self.raw(t, junk + "a\u00fcb".encode(), wait=.4)
                t.wait_for("xa\u00fcb")
                t.send("\x1b", "Esc back")
                t.close()

    def test_an_arrow_in_two_parts(self):
        many = "".join(f"Host h{n}\n  HostName 10.0.0.{n}\n" for n in range(5))
        for parts in ((b"\x1b", b"OB"), (b"\x1bO", b"B"), (b"\x1b", b"[B"), (b"\x1b[", b"B")):
            with self.subTest(parts):
                t = self.start(many)
                self.raw(t, *parts)
                t.wait_for("> h1")
                self.assertIn("q quit", t.redraw())
                t.close()

    def test_esc_and_then_o_is_still_a_command(self):
        t = self.start("Host a\nHost b\n")
        self.raw(t, b"\x1b", b"o")
        t.wait_for("Esc cancel")

    def test_picker_prefers_a_host_there_is(self):
        t = self.edit("nas", "Host nas\nHost aws-bastion\n  HostName 10.0.0.1\n")
        self.pick(t, "Jump through")
        t.send("/bast")
        t.wait_for("Use")
        t.send("\r", "Esc back")
        self.save(t)
        self.assertIn("ProxyJump aws-bastion\n", self.text())

    def test_picker_takes_an_address_as_typed(self):
        for typed in ("10.0.0.1", "gw.example.com"):
            with self.subTest(typed):
                t = self.edit("nas", "Host nas\nHost aws-db\n  HostName 10.0.0.10\nHost old-gw.example.com\n")
                self.pick(t, "Jump through")
                t.send("/" + typed)
                t.wait_for("Use")
                t.send("\r", "Esc back")
                self.save(t)
                self.assertIn(f"ProxyJump {typed}\n", self.text())
                t.close()

    def test_whole_addresses(self):
        for whole in ("10.0.0.1", "root@10.0.0.1", "10.0.0.1:22", "fe80::1", "[2001:db8::1]", "[2001:db8::1]:22", "gw:22", "root@gw:22"):
            self.assertTrue(load()._WHOLE_ADDRESS.fullmatch(whole), whole)
        for part in ("10.0.0", "gw", "gw.exa", "root@gw", "root@", "10.0.0.1.example"):
            self.assertFalse(load()._WHOLE_ADDRESS.fullmatch(part), part)

    def test_a_shorter_address_than_the_one_there(self):
        t = self.edit("nas", "Host nas\n  ProxyJump root@10.0.0.10\n")
        self.pick(t, "Jump through")
        t.send("/root@10.0.0.1", "Use")
        t.send("\r", "Esc back")
        self.save(t)
        self.assertIn("ProxyJump root@10.0.0.1\n", self.text())

    def test_an_address_that_starts_another_one(self):
        t = self.edit("nas", "Host nas\nHost 10.0.0.10\n")
        self.pick(t, "Jump through")
        t.send("/10.0.0.1", "Use")
        t.send("\r", "Esc back")
        self.save(t)
        self.assertIn("ProxyJump 10.0.0.1\n", self.text())

    def test_other_keys_in_two_parts(self):
        t = self.start("Host a\nHost b\n")
        for rest in (b"OH", b"OP", b"[H"):
            self.raw(t, b"\x1b", rest, wait=.4)
            self.assertIn("q quit", t.redraw())

    def test_enter_when_nothing_matches(self):
        t = self.start("Host a\n")
        t.send("/zz\t", "Nothing matches")
        t.send("\r", "/ starts a new one")

    def test_a_long_hint_is_all_there(self):
        t = self.edit("a", "Host a\n  RekeyLimit 1G\n")
        self.pick(t, "RekeyLimit")
        t.wait_for("Enter accept")
        t.send("\x15", "1G 1h")

    def test_empty_list_says_so(self):
        t = self.start("")
        self.assertNotIn("Enter connect", t.redraw())
        for key in "\redcyw":
            t.send(key, "No hosts yet. Press a to add one.")
            t.send("\x0c")

    def test_dumb_terminal(self):
        t = Tui(write(os.path.join(self.home, "c"), "Host a\n"), self.home, self.bin, TERM="dumb")
        self.assertEqual(t.wait_exit(), 1)
        self.assertIn(b"can't move the cursor", t.out)


class Shell(Tui):
    """The program inside an interactive shell, so Ctrl-Z and fg do what they do for people."""

    def __init__(self, home: str, path: str) -> None:
        self.out, self.repaints, self.term, self.status, self.log = b"", 0, Term(24, 80), None, os.path.join(home, "log")
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
            os.execve("/bin/bash", ["bash", "--norc", "--noprofile", "-i"], {
                "HOME": home, "TERM": "xterm-256color", "PATH": path + ":/usr/bin:/bin", "LC_ALL": UTF8,
                "HISTFILE": "", "PS1": "SHELL> ", "FAKE_LOG": self.log})


class SuspendTests(EditCase):
    def run_here(self, command: str) -> tuple[int, str]:
        """How often run_here() stopped for a command, and what it says after. We play the shell that wakes it."""
        code = "import signal, sys\nfrom helpers import load\nstatus = load().run_here(sys.argv[1:])\n" \
               "print(status, signal.getsignal(signal.SIGCONT) == signal.SIG_DFL)\n"
        # a group of its own, like a job has, so nothing here stops along with it
        child = subprocess.Popen([sys.executable, "-B", "-c", code, "/bin/sh", "-c", command], stdout=subprocess.PIPE,
                                 text=True, cwd=os.path.dirname(os.path.abspath(__file__)), preexec_fn=os.setpgrp)
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.addCleanup(child.stdout.close)
        stops, end = 0, time.monotonic() + 20
        while time.monotonic() < end:
            pid, status = os.waitpid(child.pid, os.WUNTRACED | os.WNOHANG)
            if pid and os.WIFSTOPPED(status):
                stops += 1
                time.sleep(.2)  # a person takes longer to type fg
                os.kill(child.pid, signal.SIGCONT)
            elif pid:
                child.returncode = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
                return stops, child.stdout.read().strip()
            else:
                time.sleep(.02)
        self.fail(f"still waiting for: {command}")

    def test_a_session_that_suspends_only_itself(self):
        """What ssh does for ~^Z: we stop along with it, and wake it when the shell wakes us."""
        self.assertEqual(self.run_here("exit 7"), (0, "7 True"))
        self.assertEqual(self.run_here("kill -STOP $$; exit 3"), (1, "3 True"))
        self.assertEqual(self.run_here("kill -STOP $$; kill -TSTP $$; exit 4"), (2, "4 True"))
        self.assertEqual(self.run_here("kill -TERM $$"), (0, f"{-signal.SIGTERM} True"))

    def test_ctrl_z_at_a_password_prompt(self):
        if not os.path.exists("/bin/bash"):
            self.skipTest("no bash")
        path = write(os.path.join(self.ssh_dir, "config"), "Host web1\n  HostName 10.0.0.5\n")
        real = os.path.join(self.home, "realbin")
        fake_ssh(real, 'case " $* " in *" -G "*) exec /usr/bin/ssh "$@";; esac\n'
                       "echo password:; read x; echo got-$x; stty -a; read y; echo did-$y; exit 0\n")
        t = Shell(self.home, real)
        self.addCleanup(t.close)
        t.wait_for("SHELL>", 10)
        t.send(f"{sys.executable} -B {SCRIPT} -F {path}\r")
        t.wait_for("q quit", 15)

        def step(keys: str, want: bytes) -> bytes:
            """Send keys and wait for that in the output, not on the screen."""
            seen = len(t.out)
            t.send(keys)
            t.until(lambda: want in t.out[seen:], f"never saw {want!r} after {keys!r}", 10)
            return t.out[seen:]
        step("\r", b"password:")
        step("\x1a", b"SHELL>")
        said = step("fg\r", b"-F")
        end = time.monotonic() + .5
        while time.monotonic() < end:
            t.pump(.05)
        self.assertNotIn(b"\x1b[?1049h", t.out[t.out.rindex(said):])
        said = step("one\r", b"got-one")
        t.until(lambda: b"icanon" in t.out[-3000:], "no stty")
        self.assertNotIn(b"-icanon", t.out[t.out.index(b"got-one"):])
        self.assertNotIn(b"-isig", t.out[t.out.index(b"got-one"):])
        step("two\r", b"did-two")
        t.wait_for("q quit", 10)
