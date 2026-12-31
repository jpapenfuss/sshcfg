from __future__ import annotations

import contextlib
import io
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from typing import Any
from unittest import mock

from helpers import SCRIPT, doc, load, write
from test_edit import EditCase
from test_ui import UiCase

m = load()


class ReplyTests(UiCase):
    """A server can make the terminal type. Answers that land after ssh is gone must not run as commands."""

    def test_replies_are_not_commands(self):
        t = self.start()
        for reply in ("\x1b]11;rgb:1e1e/1e1e/1e1e\x07", "\x1b]ldy\x1b\\", "\x1bP1$rdy\x1b\\", "\x1b]52;c;ZHk=dy\x07"):
            with self.subTest(reply):
                t.send(reply)
                screen = t.redraw()
                self.assertIn("q quit", screen)
                self.assertNotIn("unsaved", screen)
                self.assertNotIn("Delete", screen)

    def test_keys_after_a_reply_still_work(self):
        t = self.start()
        t.send("\x1b]ldy\x1b\\a", "New host")
        t.send("\x1b]ldy\x07web9\r", "sshcfg ~/.ssh/config > web9")

    def test_unfinished_reply_does_not_eat_the_next_key(self):
        for wait in (0.6, 2, 6):  # on a busy machine it can still be reading the reply, and then the a is part of it
            t = self.start()
            t.send("\x1b]")
            t.pump()
            time.sleep(wait)
            t.send("a")
            with contextlib.suppress(AssertionError):
                return t.wait_for("New host", 5)
        self.fail("it ate the key")


class FileCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.path = os.path.join(self.dir, ".ssh", "config")
        self.addCleanup(os.umask, os.umask(0o022))  # with 002 a group could write, and as root that counts

    def store(self) -> m.Store:
        s = m.Store(self.path)
        self.addCleanup(s.close)
        return s


class OddFileTests(FileCase):
    def test_fifo_does_not_hang(self):
        os.mkdir(os.path.dirname(self.path))
        os.mkfifo(self.path)
        run = subprocess.run([sys.executable, "-B", SCRIPT, "-F", self.path], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=10)
        self.assertEqual(run.returncode, 1)
        self.assertIn("not a regular file", run.stderr)

    def test_device_is_never_a_config(self):
        # root could save, and that swaps the device for a file
        with self.assertRaises(OSError):
            m.Store("/dev/null")

    def test_nul_in_an_include(self):
        d = doc("Include ~\0x\nInclude ~/a*/\0\n")
        self.assertEqual(len(m.load_includes(d, self.dir)[2]), 2)


class PermissionTests(FileCase):
    """ssh won't read a default config somebody else could have written, and saving would hide that."""

    def main(self, *args: str) -> str:
        """What it prints when it refuses to start."""
        err = io.StringIO()
        old = {s: signal.getsignal(s) for s in (signal.SIGHUP, signal.SIGTERM)}
        try:
            with mock.patch.object(m, "ssh_home", return_value=self.dir), contextlib.redirect_stderr(err), \
                    mock.patch.object(m.sys, "stdin", io.StringIO()):
                self.assertEqual(m.main(list(args)), 1)
        finally:
            for sig, handler in old.items():
                signal.signal(sig, handler)
        return err.getvalue()

    def test_writable_by_others(self):
        for mode in (0o620, 0o602, 0o666):
            write(self.path, "Host a\n", mode)
            self.assertIn("Bad owner or permissions", self.main())
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["config"])

    def test_somebody_elses(self):
        write(self.path, "Host a\n")
        with mock.patch.object(m.os, "getuid", return_value=os.getuid() + 1):
            self.assertIn("Bad owner or permissions", self.main())

    def test_what_ssh_accepts(self):
        write(self.path, "Host a\n", 0o644)
        self.assertIn("needs a terminal", self.main())
        os.chmod(self.path, 0o666)
        self.assertIn("needs a terminal", self.main("-F", self.path))  # ssh doesn't look at -F ones
        os.unlink(self.path)
        self.assertIn("needs a terminal", self.main())


class RootTests(FileCase):
    """sudo sshcfg -F /etc/ssh/ssh_config, or on somebody's own."""

    def save(self, mode: int, euid: int) -> list[int]:
        """Save a config with that mode as user euid. Returns the modes of the config and the backup."""
        write(self.path, "Host a\n", mode)
        s = self.store()
        # as if it was theirs
        with mock.patch.object(m.os, "geteuid", return_value=euid), mock.patch.object(m.Store, "check_ours"):
            backup = s.save(doc("Host b\n"))
            s.close()
        return [stat.S_IMODE(os.stat(p).st_mode) for p in (self.path, backup)]

    def test_system_config_stays_readable(self):
        self.assertEqual(self.save(0o644, 0), [0o644, 0o600])
        self.assertEqual(self.save(0o666, 0), [0o644, 0o600])  # but not writable
        self.assertEqual(self.save(0o600, 0), [0o600, 0o600])

    def test_so_does_everyone_else(self):
        # an included file at 0600 would stop ssh for the others who read it
        self.assertEqual(self.save(0o644, 501)[0], 0o644)
        self.assertEqual(self.save(0o664, 501)[0], 0o644)
        self.assertEqual(self.save(0o400, 501)[0], 0o400)

    @unittest.skipIf(os.geteuid() == 0, "it's root's own then")
    def test_leaves_other_peoples_files_alone(self):
        write(self.path, "Host a\n")
        with mock.patch.object(m.os, "geteuid", return_value=0), self.assertRaisesRegex(OSError, "another user"):
            self.store()

    def test_no_links_as_root(self):
        """To the file, to a folder on the way, to nothing yet, or out and back in."""
        write(self.dir + "/real/config", "Host a\n")
        os.symlink("real/config", self.dir + "/file")
        os.symlink("real", self.dir + "/folder")
        os.symlink("missing", self.dir + "/nowhere")
        with mock.patch.object(m.os, "geteuid", return_value=0):
            for path in ("file", "folder/config", "nowhere", "folder/new"):
                with self.assertRaisesRegex(OSError, "/(file|folder|nowhere) is a symlink, and sshcfg doesn't follow those as root"):
                    m.Store(f"{self.dir}/{path}")
            with self.assertRaisesRegex(OSError, "folder is a symlink"):
                m.root_check(f"{self.dir}/folder/../real/config")
            with self.assertRaisesRegex(OSError, "folder is a symlink"):
                m.Store(f"{self.dir}/folder/../real/config")
        with self.root():
            m.root_check(f"{self.dir}/real/../real/config")
            m.Store(f"{self.dir}/real/config").close()
            os.chmod(self.dir + "/real", 0o777)
            self.assertRaisesRegex(OSError, "another user can change .*/real, ", m.Store, f"{self.dir}/real/config")
        self.assertEqual(sorted(os.listdir(self.dir + "/real")), ["config"])
        m.Store(self.dir + "/file").close()  # everybody else can

    def test_no_journal_through_a_link_as_root(self):
        path = write(self.path, "Host a\n")
        os.makedirs(self.dir + "/elsewhere")
        os.makedirs(self.dir + "/.local")
        os.symlink("../elsewhere", self.dir + "/.local/state")
        s = self.store()
        with mock.patch.object(m.os, "geteuid", return_value=0), mock.patch.object(m, "ssh_home", return_value=self.dir):
            with self.assertRaisesRegex(OSError, "symlink"):
                m.Journal.start(s, [m.Swap(path, b"Host a\n", b"Host b\n", 0o600)])
            with self.assertRaisesRegex(OSError, "symlink"):
                m.Journal.find(path)
            note = m.Session("x")
            note.note({"a": "b", "c": "d"})
            m.Session.sweep()
        self.assertEqual(os.listdir(self.dir + "/elsewhere"), [])

    def root(self) -> Any:
        """Be root, and everything is root's. Outside of the test's folder nobody else can write either."""
        def roots(real: Any) -> Any:
            """stat() or lstat() that says so."""
            def fake(path: Any, **kw: Any) -> os.stat_result:
                st = list(real(path, **kw))
                st[4] = 0
                if not str(path).startswith(self.dir):
                    st[0] &= ~0o022
                return os.stat_result(st)
            return fake
        return mock.patch.multiple(m.os, geteuid=lambda: 0, getuid=lambda: 0, lstat=roots(os.lstat), stat=roots(os.stat))

    def app(self) -> m.App:
        """Just enough of one to call things on. What it says ends up in note."""
        app = m.App.__new__(m.App)
        app.confirm = lambda *_, **kw: self.fail("asked")
        return app

    def test_an_included_link_is_read_only_as_root(self):
        real = write(self.dir + "/real", "Host b\n")
        os.symlink("real", self.dir + "/link")
        app, inside = self.app(), doc("Host b\n")
        app.doc, app.files = doc(""), {real: inside}
        app.sources = [m.Source(self.dir + "/link", inside, True)]
        with mock.patch.object(app, "reading") as reading:
            reading.return_value.reads.return_value = True
            reading.return_value.dotted = []
            app.locks = {}
            self.assertEqual(app.locked(inside), "")
            app.locks = {}
            with mock.patch.object(m.os, "geteuid", return_value=0):
                self.assertIn("link is a symlink, and sshcfg doesn't follow those as root", app.locked(inside))

    def test_compares_the_files_once_for_all_locks(self):
        """It does that line by line, so once for each of a thousand files took seconds."""
        app = self.app()
        app.doc, app.files, app.sources, app.locks = doc(""), {}, [], {}
        for n in range(3):
            d, path = doc(f"Host h{n}\n"), write(f"{self.dir}/f{n}", f"Host h{n}\n")
            app.files[path] = d
            app.sources.append(m.Source(path, d, True))
        with mock.patch.object(app, "reading") as reading:
            reading.return_value.reads.return_value = True
            reading.return_value.dotted = []
            self.assertEqual([app.locked(s.doc) for s in app.sources], [""] * 3)
            reading.assert_called_once_with()

    def test_nothing_others_could_swap_as_root(self):
        """While it asks they'd have all the time to put a link there."""
        path, app = write(self.dir + "/open/ssh/file", "h ssh-ed25519 AAAA\n", 0o644), self.app()
        os.chmod(self.dir + "/open", 0o777)
        key = mock.Mock(fixable=True, path=path)
        key.name = "file"
        failure = mock.Mock(known=(path, 1, "h"))
        with self.root():
            for work in (lambda: app.forget_host_key(failure), lambda: app.close_key(key), lambda: app.key_folder(self.dir + "/open/ssh")):
                app.note = ""
                work()
                self.assertIn("another user can change", app.note)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)

    def test_no_key_in_a_folder_others_can_write_as_root(self):
        folder, app = os.path.dirname(write(self.dir + "/keys/x", "")), self.app()
        os.chmod(folder, 0o777)
        asked = []
        app.confirm = lambda title, lines, keys: asked.append(keys) or "c"
        with self.root():
            self.assertFalse(app.key_folder(folder))
            self.assertEqual(list(asked[0]), ["y", "c"])
            self.assertFalse(app.run_keygen(m.KEY_TYPES[0], folder + "/id_new", ""))
            self.assertIn("another user can change", app.note)
        self.assertEqual(os.listdir(folder), ["x"])

    def test_finishing_a_save_looks_again_as_root(self):
        """The question can stay on the screen for hours."""
        write(self.dir + "/real/c", "Host a\n")
        path = self.dir + "/there/c"
        for finish in (True, False):
            old, new = (b"Host a\n", b"Host b\n") if finish else (b"Host b\n", b"Host a\n")
            journal = m.Journal(self.dir + "/x.journal", os.open(write(self.dir + "/x.journal", "{}"), os.O_RDWR),
                                [m.Swap(path, old, new, 0o600)])
            os.symlink("real", self.dir + "/there")
            with mock.patch.object(m.os, "geteuid", return_value=0), self.assertRaisesRegex(OSError, "there is a symlink"):
                journal.settle(finish)
            journal.release()
            os.unlink(self.dir + "/there")
            with open(self.dir + "/real/c") as f:
                self.assertEqual(f.read(), "Host a\n")

    def test_no_other_file_through_a_link_as_root(self):
        """Known hosts, keys and the folder for new ones."""
        real = write(self.dir + "/real/file", "h ssh-ed25519 AAAA\n", 0o644)
        os.symlink("real", self.dir + "/link")
        path, app = self.dir + "/link/file", self.app()
        key = mock.Mock(fixable=True, path=path)
        key.name = "file"
        failure = mock.Mock(known=(path, 1, "h"))
        with self.root():
            for work in (lambda: app.forget_host_key(failure), lambda: app.close_key(key), lambda: app.key_folder(self.dir + "/link")):
                app.note = ""
                work()
                self.assertIn("link is a symlink, and sshcfg doesn't follow those as root", app.note)
        self.assertEqual(stat.S_IMODE(os.stat(real).st_mode), 0o644)


class HostileTextTests(UiCase):
    def test_config_text_never_reaches_the_terminal_raw(self):
        # title change, a right-to-left override and a C1 code, in every place that shows config text
        bad = "\x1b]0;pwned\x07\u202egnp.exe\x9b31m"
        t = self.start(f"Host a{bad}\n  HostName h{bad}\n  User u{bad}\n  RemoteCommand r{bad}\nHost b\n")
        t.send("e", "Esc back")
        t.send("\x1b", "q quit")
        t.send("d", "y delete")
        t.pump(0.2)
        for raw in (b"\x1b]0;", "\u202e".encode(), "\x9b".encode()):
            self.assertNotIn(raw, t.out)

    def test_ssh_errors_are_cleaned_too(self):
        t = self.start("Host a\n  Prot\x1b]0;pwned\x07\u202e 1\n", None)
        self.assertEqual(t.wait_exit(), 1)
        self.assertNotIn(b"\x1b]0;", t.out)
        self.assertNotIn("\u202e".encode(), t.out)


class HonestScreenTests(EditCase):
    """What somebody else wrote has to be visible as what it is."""

    def test_a_pasted_command_that_runs_something(self):
        t = self.start("Host a\n")
        many = " ".join(f"-o {o}" for o in (
            "Compression=yes", "ForwardAgent=no", "ServerAliveInterval=5", "ServerAliveCountMax=3", "ConnectTimeout=9",
            "TCPKeepAlive=yes", "HashKnownHosts=yes", "AddressFamily=inet", "LogLevel=ERROR", "VisualHostKey=yes",
            "RequestTTY=yes", "Tunnel=no"))
        t.send("a", "New host")
        self.type(t, f"ssh {many} -o PermitLocalCommand=yes -o 'LocalCommand=touch /nowhere/x' u@srv.example")
        t.wait_for("What it sets")
        self.assertIn("touch /nowhere/x", t.redraw())
        self.assertRegex(t.screen(), r"\.\.\. and \d+ more")

    def test_a_form_feed_is_no_line_ending(self):
        self.assertEqual(m.raw_lines(b"a\x0cb\r\nc\xe2\x80\xa8d\n"), ["a\x0cb", "c\u2028d"])
        self.assertEqual((m.raw_lines(b""), m.raw_lines(b"a"), m.raw_lines(b"\n")), ([], ["a"], [""]))

    def test_folders_on_the_way_are_private_too(self):
        old = os.umask(0)
        try:
            m.make_dirs(os.path.join(self.home, "x/y/z"))
        finally:
            os.umask(old)
        for part in ("x", "x/y", "x/y/z"):
            self.assertEqual(os.stat(os.path.join(self.home, part)).st_mode & 0o777, 0o700, part)


if __name__ == "__main__":
    unittest.main()
