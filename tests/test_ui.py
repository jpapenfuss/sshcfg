from __future__ import annotations

import os
import signal
import tempfile
import unittest
from unittest import mock
from typing import Any

from helpers import Tui, doc, fake_ssh, load, since, write

m = load()

CONFIG = """\
Host web1
  HostName 10.0.0.5
  User deploy
  IdentityFile ~/.ssh/id_work

Host bastion
  HostName b.example.com

Host *.x
  User u

Match user git
  Port 22

Host *
  Compression yes
"""


class UiCase(unittest.TestCase):
    """The real program in a terminal, with a home of its own and a fake ssh."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        self.ssh_dir = os.path.join(self.home, ".ssh")
        os.mkdir(self.ssh_dir, 0o700)
        self.config = os.path.join(self.ssh_dir, "config")
        self.bin = os.path.join(self.home, "bin")
        fake_ssh(self.bin)
        self.running: list[Tui] = []

    def start(self, text: str | None = CONFIG, expect: str | None = "Enter", **env: Any) -> Tui:
        """Open sshcfg on a config with that text, None leaves the file as it is. Waits for expect. env is for Tui().

        With a text, one that's still running goes, and so do its unsaved edits. Only one can edit at a time.
        """
        if text is not None:
            running, self.running = [t for t in self.running if t.status is None], []
            for old in running:
                old.close()
            for name in os.listdir(self.ssh_dir) if running else ():
                if name.startswith(".config.sshcfg"):
                    os.unlink(os.path.join(self.ssh_dir, name))
            write(self.config, text)
        tui = Tui(self.config, self.home, self.bin, **env)
        self.addCleanup(tui.close)
        self.running.append(tui)
        if expect:
            tui.wait_for("a add" if text == "" and expect == "Enter" else expect)  # nothing to press Enter on
        return tui

    def temps(self) -> list[str]:
        """Working copies that are still around."""
        return [n for n in os.listdir(self.ssh_dir) if ".sshcfg-" in n]

    def text(self) -> str:
        """What's in the config on disk."""
        with open(self.config) as f:
            return f.read()


class ListTests(UiCase):
    def test_columns_and_connect(self):
        t = self.start()
        t.wait_for("bastion")
        for word in ("web1", "10.0.0.5", "deploy", "id_work", "Defaults (Host *)", "Match user git"):
            self.assertIn(word, t.screen())
        t.send("\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- web1"], "no connect")
        t.wait_for("bastion")
        t.send("j\r")
        t.until(lambda: t.connects()[1:] == [f"-F {self.config} -- bastion"], "list not back")

    def test_preview_shows_the_selected_host(self):
        t = self.start("Host a\n  LogLevel DEBUG\n\nHost b\n  ProxyJump a\n")
        t.wait_for("a, line 1")
        self.assertIn("LogLevel DEBUG", t.redraw())
        self.assertNotIn("ProxyJump", t.screen())
        t.send("j", "b, line 4")
        self.assertIn("ProxyJump a", t.redraw())
        self.assertNotIn("LogLevel", t.screen())

    def test_long_preview_is_cut(self):
        t = self.start("Host a\n" + "".join(f"  SendEnv V{n}\n" for n in range(20)))
        t.wait_for("14 more")

    def test_groups(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n", 0o400)
        screen = self.start(f"Include {inc}\nHost *.x\nHost a\n").redraw()
        spots = [screen.index(x) for x in ("> a ", "From ~/work, read-only", "db1", "Shared settings", "*.x")]
        self.assertEqual(spots, sorted(spots))

    def test_columns_fit_their_content(self):
        t = self.start("Host a\n  HostName h\n")
        t.redraw()
        self.assertIn("   Alias  Address  User  Key", t.lines())
        self.assertIn(" > a      h", t.lines())

    def test_colors(self):
        t = self.start(TERM="xterm-256color")
        self.assertRegex(t.out, rb"\x1b\[[\d;]*3\dm")
        t = self.start(TERM="xterm-256color", NO_COLOR="1")
        self.assertNotRegex(t.out, rb"\x1b\[[\d;]*3\dm")

    def test_plain_ascii_terminal(self):
        t = self.start(LC_ALL="C")
        self.assertIn("-----", t.redraw())
        self.assertTrue(t.out.isascii())
        self.assertIn("\u2500" * 5, self.start().redraw())

    def test_ssh_failure_waits(self):
        t = self.start(FAKE_DO="echo kaboom", FAKE_RC="255")
        t.send("\r", "Press any key")
        self.assertIn("kaboom", t.screen())
        t.send("x", "bastion")

    @since(8, 7)  # SessionType is from then
    def test_ctrl_c_ends_a_tunnel(self):
        # a connection that hangs is worth explaining, and a Match for another host makes it no tunnel
        for more, asks in (("  SessionType none\n", False), ("", True), ("\nMatch host other\n  SessionType none\n", True)):
            t = self.start("Host bastion\n  HostName h\n" + more, FAKE_DO="trap 'exit 255' INT; echo tunnel up; while :; do sleep 0.1; done")
            t.send("\r")
            t.until(lambda: b"tunnel up" in t.out, "ssh didn't start")
            before = len(t.out)
            t.send("\x03")
            if asks:
                t.wait_for("Press any key")
                t.send("x")
            t.until(lambda: b"bastion" in t.out[before:], "didn't come back")
            self.assertEqual(b"Press any key" in t.out, asks)

    def test_ssh_suspends_itself(self):
        # ~^Z in a session. No shell to go back to here, so it just goes on
        t = self.start(FAKE_DO="kill -STOP $$; echo resumed")
        t.send("\r")
        t.until(lambda: b"resumed" in t.out and "bastion" in t.screen(), "still stopped")

    def test_a_short_session_stays_on_screen(self):
        # like github, that says who you are and hangs up
        for status in ("0", "1"):
            t = self.start(FAKE_DO="echo hello", FAKE_RC=status)
            t.reads = True
            t.send("\r")
            t.until(lambda: b"ssh is done. Press any key" in t.out, "gone already")
            self.assertIn("hello", t.screen())
            self.assertNotIn(b"find out why", t.out)  # that's the server's own status
            t.send(" ", "bastion")

    def test_a_longer_one_does_not_wait(self):
        t = self.start(FAKE_DO="echo hello; sleep 5.5", FAKE_RC="1")
        t.send("\r")
        t.until(lambda: b"hello" in t.out and "bastion" in t.screen(), "list not back", 12)
        self.assertNotIn(b"Press any key", t.out)

    def test_how_long_is_short(self):
        app = mock.Mock(sources=[], main=doc("Host hub\n  User git\nHost up\n  RemoteCommand uptime\nHost web up2\n  User git2\n"
                                         "  RemoteCommand none\n"))
        app.as_run, app.modified.return_value = lambda *a: m.App.as_run(app, *a), False
        self.assertEqual([m.App.may_flash(app, n) for n in ("hub", "up", "web", "other")], [60, 60, 5, 5])
        app.effective.assert_not_called()  # the lines say it all
        # ssh reads the saved file, so with unsaved edits only ssh knows. And only ssh knows where a Match applies
        app.modified.return_value, app.effective.return_value = True, mock.Mock(values={"user": ["me"]})
        self.assertEqual(m.App.may_flash(app, "hub"), 5)
        app.modified.return_value, app.main = False, doc("Host a\n  HostName h\nMatch host b\n  User git\n  SessionType none\n")
        self.assertEqual((m.App.may_flash(app, "a"), m.App.only_forwards(app, "a")), (5, False))
        app.effective.return_value = mock.Mock(values={"user": ["git"], "sessiontype": ["none"]})
        self.assertEqual((m.App.may_flash(app, "b"), m.App.only_forwards(app, "b")), (60, True))
        app.effective.side_effect = m.NotChecked("no ssh")  # then the lines are the best guess
        self.assertEqual(m.App.may_flash(app, "b"), 60)

    def test_ctrl_c_stops_ssh_only(self):
        t = self.start(FAKE_DO="echo ready; exec sleep 20")
        t.send("\r")
        t.until(lambda: b"ready" in t.out, "ssh never ran")
        t.send("\x03")
        t.until(lambda: "bastion" in t.screen(), "list not back")

    def test_patterns_and_match_do_not_connect(self):
        t = self.start()
        t.send("jj\r", "*.x: can't connect")
        t.send("j\r", "Match user git: can't connect")
        self.assertEqual(t.connects(), [])

    def test_included_host(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\nHost a\n")
        t.wait_for("db1")
        t.wait_for("From ~/work")
        t.send("j\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- db1"], "no connect")

    def test_filter(self):
        t = self.start()
        t.send("/bas")
        t.wait_for("Filter: bas")
        screen = t.redraw()
        self.assertIn("bastion", screen)
        self.assertNotIn("web1", screen)
        t.send("\r")
        t.until(lambda: len(t.connects()) == 1, "no connect")
        self.assertTrue(t.connects()[0].endswith("bastion"))
        t.wait_for("bastion")
        t.send("\x1b", "web1")

    def test_filter_matches_address_and_user(self):
        t = self.start()
        t.send("/10.0")
        t.wait_for("Filter: 10.0")
        self.assertNotIn("bastion", t.redraw())

    def test_signals_clean_up(self):
        for sig in (signal.SIGHUP, signal.SIGTERM):
            t = self.start()
            self.assertEqual(self.temps(), [])  # only once there's an edit
            os.kill(t.pid, sig)
            self.assertEqual(t.wait_exit(), 128 + sig)
            self.assertEqual(self.temps(), [])

    def test_long_list_scrolls(self):
        self.assertEqual(m.scroll_top(60, 0, 20), 41)
        self.assertEqual(m.scroll_top(5, 41, 20), 5)
        self.assertEqual(m.scroll_top(30, 20, 20), 20)
        t = self.start("".join(f"Host h{n:03}\n" for n in range(100)))
        t.send("j" * 60)
        screen = t.redraw()
        self.assertIn("h060", screen)
        self.assertNotIn("h000", screen)
        t.send("\r")
        t.until(lambda: len(t.connects()) == 1, "no connect")
        self.assertTrue(t.connects()[0].endswith("h060"))

    def test_resize(self):
        t = self.start()
        t.resize(5, 40)
        t.wait_for("Terminal too small")
        t.resize(24, 80)
        t.wait_for("bastion")

    def test_too_small_to_ask_about_edits(self):
        t = self.start()
        t.send("dy", "Deleted")
        t.resize(5, 40)
        t.wait_for("Terminal too small")
        t.send("\x03", "Unsaved changes. Make it bigger to quit")
        t.resize(24, 80)
        t.wait_for("d discard")
        t.send("d")
        self.assertEqual(t.wait_exit(), 0)

    def test_too_small_ignores_keys(self):
        t = self.start()
        t.resize(5, 40)
        t.wait_for("Terminal too small")
        t.send("dy")
        t.redraw()
        t.resize(24, 80)
        t.wait_for("web1")
        self.assertNotIn("unsaved changes", t.redraw())

    def test_resize_nobody_told_us_about(self):
        """The signal can come right before we wait for a key, and then curses keeps it to itself."""
        old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGWINCH})  # that gets inherited, so it never hears of any
        try:
            t = self.start()
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, old)
        t.resize(5, 40)
        t.wait_for("Terminal too small", 5)
        t.resize(24, 80)
        t.wait_for("web1", 5)

    def test_no_config_yet(self):
        t = self.start(None, "No hosts yet")
        for hint in "e edit", "c copy", "d delete":
            self.assertNotIn(hint, t.redraw(), "there's nothing to do that to")
        t.send("q")
        self.assertEqual(t.wait_exit(), 0)
        self.assertFalse(os.path.exists(self.config))
        self.assertEqual(self.temps(), [])

    def test_ctrl_c_quits(self):
        t = self.start()
        t.send("\x03")
        self.assertEqual(t.wait_exit(), 0)


class StartupTests(UiCase):
    def refused(self, t: Tui) -> None:
        """It quit without ever showing the UI, and cleaned up."""
        self.assertEqual(t.wait_exit(), 1)
        self.assertNotIn(Tui.CLEAR, t.out)
        self.assertEqual(self.temps(), [])

    def test_bad_config_is_refused(self):
        t = self.start("Host a\n  Prot 22\n", "line 2")
        self.assertIn("prot", t.screen())
        self.refused(t)

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_unreadable_include_is_refused(self):
        inc = write(os.path.join(self.home, "inc"), "", 0)
        self.refused(self.start(f"Include {inc}\n", inc))

    def test_no_ssh_is_refused(self):
        write(self.config, CONFIG)
        os.remove(os.path.join(self.bin, "ssh"))
        run = m.subprocess.run([m.sys.executable, "-B", m.__file__, "-F", self.config], capture_output=True, text=True,
                               env={"PATH": self.bin, "HOME": self.home})
        self.assertEqual(run.returncode, 1)
        self.assertIn("ssh not found", run.stderr)

    def exec_config(self) -> str:
        """A config with a command in it, which leaves self.marker if it runs."""
        self.marker = os.path.join(self.home, "marker")
        return f'Match exec "touch {self.marker}"\n  User x\n'

    def test_match_exec_declined(self):
        t = self.start(self.exec_config(), "[y/N]")
        self.assertNotIn(Tui.CLEAR, t.out)
        t.send("n\r", "Not checked by ssh")
        self.assertFalse(os.path.exists(self.marker))

    def test_match_exec_accepted(self):
        t = self.start(self.exec_config(), "[y/N]")
        t.send("y\r", "Match exec")
        t.wait_for("Enter")
        self.assertTrue(os.path.exists(self.marker))
        self.assertNotIn("Not checked", t.screen())

    def test_broken_include_never_reaches_ssh(self):
        # we can't rule out a Match exec in a file we couldn't read
        if m.fills_includes() is False:
            self.skipTest("this ssh takes ${} for a file name")
        t = self.start(self.exec_config() + "Include ${}/a\n", "no name in it")
        self.refused(t)
        self.assertFalse(os.path.exists(self.marker))

    def test_errors_cannot_drive_the_terminal(self):
        t = self.start("Host a\n  Bad\x1b]0;pwn\x07 1\n", "line 2")
        self.assertNotIn(b"\x1b]0;", t.out)
        self.refused(t)

    def test_bad_config_never_opens_after_consent(self):
        t = self.start(self.exec_config() + "  Prot 1\n", "[y/N]")
        t.send("y\r", "line 3")
        self.refused(t)


if __name__ == "__main__":
    unittest.main()
