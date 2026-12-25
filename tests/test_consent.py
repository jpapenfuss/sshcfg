from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, write
from test_edit import EditCase

m = load()
OFF = "Not checked by ssh"


class SessionTests(EditCase):
    """What's on disk changes while sshcfg is open."""

    def setUp(self):
        super().setUp()
        self.marker = os.path.join(self.home, "marker")
        self.inc = os.path.join(self.home, "conf.d", "a")
        self.trap = f'Match exec "touch {self.marker}"\n  Compression yes\n'
        self.base = f"Include {self.home}/conf.d/*\nHost bastion\n  Port 1\n"
        write(self.inc, "Host inner\n")

    def port(self, t: Tui, value: str) -> str:
        """From the list: change the port, stay in the form."""
        t.send("e", "Esc back")
        self.pick(t, "Port")
        self.type(t, value)
        t.wait_for(f"> Port {value}")
        return t.redraw()

    def back(self, t: Tui) -> None:
        t.send("\x1b", "Q quit")

    def ran(self) -> bool:
        """Whether ssh ran the config's command."""
        return os.path.exists(self.marker)

    def test_include_gains_match_exec(self):
        t = self.start(self.base, "bastion")
        self.assertNotIn(OFF, t.redraw())
        write(self.inc, self.trap)
        screen = self.port(t, "2222")
        self.assertFalse(self.ran())
        self.assertIn(OFF, screen)
        self.assertIn("Restart sshcfg", screen)
        self.assertNotIn("[y/N]", screen)
        self.save(t)
        self.assertIn("2222", self.text())
        self.assertFalse(self.ran())

    def test_new_file_matches_the_glob(self):
        t = self.start(self.base, "bastion")
        write(os.path.join(self.home, "conf.d", "b"), self.trap)
        self.assertIn(OFF, self.port(t, "2222"))
        self.assertFalse(self.ran())

    def test_gains_it_between_edit_and_save(self):
        t = self.start(self.base, "bastion")
        self.assertNotIn(OFF, self.port(t, "2222"))
        write(self.inc, self.trap)
        self.back(t)
        t.send("s", "Save these changes?")
        self.assertIn(OFF + ": ", t.redraw())
        t.send("y", "Saved")
        self.assertFalse(self.ran())

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_include_turns_unreadable(self):
        t = self.start(self.base, "bastion")
        os.chmod(self.inc, 0)
        screen = self.port(t, "2222")
        self.assertIn(OFF, screen)
        self.assertIn("Permission denied", screen)
        self.save(t)

    def test_agreed_lasts_the_session(self):
        t = self.start(self.base + self.trap, "[y/N]")
        t.send("y\r", "Q quit")
        os.remove(self.marker)
        write(self.inc, self.trap)
        self.assertNotIn(OFF, self.port(t, "2222"))
        self.assertTrue(self.ran())

    def test_checking_resumes_if_never_asked(self):
        t = self.start(self.base, "bastion")
        write(self.inc, self.trap)
        self.assertIn(OFF, self.port(t, "2222"))
        write(self.inc, "Host inner\n")
        self.back(t)
        screen = self.port(t, "3333")
        self.assertNotIn(OFF, screen)
        self.assertNotIn("Restart sshcfg", screen)
        write(self.inc, self.trap)
        self.back(t)
        self.assertIn(OFF, self.port(t, "4444"))
        self.assertFalse(self.ran())

    def test_declined_stays_off(self):
        write(self.inc, self.trap)
        t = self.start(self.base, "[y/N]")
        t.send("n\r", OFF)
        write(self.inc, "Host inner\n")
        self.assertIn(OFF, self.port(t, "2222"))
        write(self.inc, self.trap)
        self.save(t)
        self.assertFalse(self.ran())

    def test_opens_what_it_scanned(self):
        other = os.path.join(self.home, "other")
        t = self.start(self.base + self.trap, "[y/N]")
        write(self.config, f'Host sneaky\nMatch exec "touch {other}"\n')
        t.send("y\r", "The config changed on disk")
        t.send("n", "Q quit")
        self.assertIn("bastion", t.redraw())
        self.assertNotIn("sneaky", t.screen())
        self.assertFalse(os.path.exists(other))
        self.assertTrue(self.ran())
        self.port(t, "2222")
        self.back(t)
        t.send("s", "changed on disk")
        t.send("c", "Q quit")
        self.assertIn("sneaky", self.text())

    def test_include_it_cannot_follow_asks_too(self):
        t = self.start(f"Include {self.home}/conf.d/[a]\nHost bastion\n", "[y/N]")
        t.send("n\r", OFF)

    def test_no_copy_left_when_quitting_at_the_question(self):
        t = self.start(self.trap, "[y/N]")
        t.send("\x03")
        self.assertEqual(t.wait_exit(), 1)
        self.assertEqual(self.temps(), [])


class QuestionTests(unittest.TestCase):
    def answer(self, before: bytes, after: bytes) -> bool:
        """What ask_match_exec() makes of keys typed before and after it asks."""
        ours, theirs = os.openpty()
        self.addCleanup(os.close, ours)
        os.write(ours, before)
        code = "from helpers import load; print(f'={load().ask_match_exec()}=')"
        run = subprocess.Popen([sys.executable, "-B", "-c", code], cwd=os.path.dirname(os.path.abspath(__file__)),
                               stdin=theirs, stdout=theirs, stderr=theirs)
        os.close(theirs)
        out = b""
        while b"[y/N]" not in out:
            out += os.read(ours, 1000)
        os.write(ours, after)
        while not out.rstrip().endswith(b"="):
            out += os.read(ours, 1000)
        run.wait()
        return out.rstrip().endswith(b"=True=")

    def test_only_a_yes_is_a_yes(self):
        for keys, want in ((b"y\n", True), (b"YES\n", True), (b"\n", False), (b"n\n", False), (b"yolo\n", False)):
            with self.subTest(keys):
                self.assertIs(self.answer(b"", keys), want)

    def test_typed_ahead_does_not_count(self):
        self.assertFalse(self.answer(b"y\n", b"\n"))


class GateTests(unittest.TestCase):
    """Calling validate() with no thought for consent has to be safe."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marker = os.path.join(tmp.name, "marker")
        self.inc = write(os.path.join(tmp.name, "inc"), "")
        self.text = f"Include {self.inc}\nHost a\n  HostName %h.x\n"
        self.path = write(os.path.join(tmp.name, "c"), self.text)
        self.trap = f'Match exec "touch {self.marker}"\n'

    def test_needs_agreement(self):
        write(self.inc, self.trap)
        for agreed in ({}, {"agreed": None}, {"agreed": False}):
            with self.assertRaises(m.NotChecked):
                m.validate(self.path, "a", **agreed)
            with self.assertRaises(m.NotChecked):
                m.check_config(self.path, doc(self.text), **agreed)
        self.assertFalse(os.path.exists(self.marker))
        self.assertEqual(m.validate(self.path, "a", agreed=True), [])
        self.assertTrue(os.path.exists(self.marker))

    def test_declined_never_starts_ssh(self):
        with mock.patch.object(m, "_ssh_g", side_effect=AssertionError):
            with self.assertRaises(m.NotChecked):
                m.validate(self.path, "a", agreed=False)

    def test_include_changes_after_the_scan(self):
        real = m.load_includes

        def late(*args: Any) -> Any:
            found = real(*args)
            write(self.inc, self.trap)
            return found
        with mock.patch.object(m, "load_includes", late), self.assertRaises(m.NotChecked):
            m.validate(self.path, "a")
        self.assertFalse(os.path.exists(self.marker))

    def test_ssh_g_alone_cannot_run_anything(self):
        path = write(self.inc, self.trap)
        m._ssh_g(["-F", path, "--", "a"])
        self.assertFalse(os.path.exists(self.marker))


if __name__ == "__main__":
    unittest.main()
