from __future__ import annotations

import errno
import json
import os
import resource
import shutil
import signal
import stat
import sys
import tempfile
import time
import unittest
import warnings
from types import FrameType
from typing import Any, Callable
from unittest import mock

from helpers import SCRIPT, Tui, doc, fake_ssh, load, write
from test_edit import EditCase
from test_rejected import AppCase

m = load()
OLD, NEW, THEIRS = "Host a\n", "Host b\n", "Host theirs\n"
no_root = unittest.skipIf(os.geteuid() == 0, "root writes everywhere")


def read(path: str) -> str:
    """The whole file."""
    with open(path) as f:
        return f.read()


def died(s: m.Store) -> None:
    """Leave s the way a killed process does: nothing cleaned up, no lock, and a lease from a process that's gone."""
    s._unlock()
    if s.lease:
        with m.Lease.guard:
            m.Lease.held.remove(s.lease)
        # no system has ids that high
        write(s.lease.path, json.dumps({**json.loads(s.lease.said), "pid": (1 << 31) - 1}), 0o644)


class SaveCase(unittest.TestCase):
    """A config to save, without the UI."""

    def setUp(self) -> None:
        self.fresh()

    def fresh(self, text: str = OLD) -> None:
        """Start over in a new folder."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.path = write(os.path.join(self.dir, "config"), text)

    def store(self, path: str | None = None) -> m.Store:
        """A Store for the config, or for another file."""
        s = m.Store(path or self.path)
        self.addCleanup(s.close)
        return s

    def named(self, part: str, where: str | None = None) -> list[str]:
        """Paths of the files next to the config with part in their name. where is another folder to look in."""
        return [os.path.join(where or self.dir, n) for n in os.listdir(where or self.dir) if part in n]

    def intact(self, temps: int | None) -> tuple[str, list[str]]:
        """Fully old, or fully new with the old one next to it. Returns the config and what's in the backups.

        temps is how many working copies there should be, None if that doesn't matter.
        """
        now, backups = read(self.path), [read(p) for p in self.named(".bak-")]
        self.assertIn(now, (OLD, NEW))
        if now == NEW:
            self.assertEqual(backups, [OLD])
        if temps is not None:
            self.assertEqual(len(self.named(".sshcfg-")), temps)
        return now, backups


class FailingTests(SaveCase):
    def test_every_step(self):
        """Fail each system call in turn, until a save gets through with none left to fail."""
        names = ("makedirs", "open", "fdopen", "fsync", "replace")
        for n in range(30):
            self.fresh()
            s, calls = self.store(), []

            def wrap(name: str, real: Callable[..., Any]) -> Any:
                def call(*args: Any, **kwargs: Any) -> Any:
                    calls.append(name)
                    if len(calls) == n + 1:
                        raise OSError(errno.ENOSPC, "No space left on device")
                    return real(*args, **kwargs)
                return mock.patch.object(m.os, name, call)
            patches = [wrap(name, getattr(os, name)) for name in names]
            for p in patches:
                p.start()
            failed = False
            try:
                s.save(doc(NEW))
            except OSError:
                failed = True
            finally:
                for p in patches:
                    p.stop()
            with self.subTest(n=n, calls=calls):
                now, backups = self.intact(1)
                self.assertEqual((now, backups), (OLD, []) if failed else (NEW, [OLD]))
                if failed:
                    s.save(doc(NEW))
                    self.assertEqual(self.intact(1)[0], NEW)
            if len(calls) <= n:
                break
        self.assertGreater(n, 6)

    def test_no_room_for_the_backup(self):
        big = "# x\n" * 5000
        self.fresh(big)
        s, limits = self.store(), resource.getrlimit(resource.RLIMIT_FSIZE)
        resource.setrlimit(resource.RLIMIT_FSIZE, (8192, limits[1]))
        try:
            with self.assertRaises(OSError):
                s.save(doc(NEW))
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, limits)
        self.assertEqual((read(self.path), self.named(".bak-")), (big, []))

    def test_swap_that_worked_but_said_it_didnt(self):
        # network filesystems do this. The backup is all that's left of the old one
        def replace(a: str, b: str, real: Callable[[str, str], None] = os.replace) -> None:
            real(a, b)
            raise OSError(errno.EIO, "Input/output error")
        with mock.patch.object(m.os, "replace", replace), self.assertRaises(OSError) as e:
            self.store().save(doc(NEW))
        self.assertEqual(e.exception.errno, errno.EIO)
        self.assertEqual(self.intact(1)[0], NEW)


class SignalTests(SaveCase):
    def signalled(self, n: int, *sigs: int) -> int:
        """Open, save and close in a child that gets sigs at the nth line.

        Returns its status, 98 if it was done before they all came.
        """
        pid = os.fork()
        if not pid:
            status = 99
            warnings.simplefilter("ignore")
            try:
                for sig in (signal.SIGHUP, signal.SIGTERM):
                    signal.signal(sig, m._terminate)
                left, seen, s = list(sigs), 0, None

                def trace(frame: FrameType, event: str, _arg: Any) -> Any:
                    nonlocal seen
                    if frame.f_code.co_filename != SCRIPT or frame.f_code is m._terminate.__code__:
                        return None
                    if event == "line":
                        seen += 1
                        if left and seen >= n:
                            os.kill(os.getpid(), left.pop(0))
                    return trace

                def again(*args: Any) -> None:
                    # raising dropped the trace, put it back so the next signal hits the cleanup
                    if 0 < len(left) < len(sigs):
                        sys.settrace(trace)
                sys.settrace(trace)
                try:
                    s = m.Store(self.path)
                    s.save(doc(NEW))
                    sys.settrace(None)  # before close() blocks signals there's a gap of an instruction or two
                finally:
                    again()
                    if s:
                        s.close()
                status = 98 if left else 0
            except SystemExit as e:
                status = e.code
            finally:
                os._exit(status)
        status = os.waitpid(pid, 0)[1]
        if os.WIFSIGNALED(status):
            return -os.WTERMSIG(status)
        return os.WEXITSTATUS(status)

    def every_line(self, want: int, temps: int | None, *sigs: int) -> None:
        """Send sigs at each line in turn. Every time it has to exit with want and leave the file intact()."""
        seen = set()
        for n in range(1, 400):
            self.fresh()
            status = self.signalled(n, *sigs)
            if status == 98:
                break
            with self.subTest(line=n):
                self.assertEqual(status, want)
                seen.add(self.intact(temps)[0])
        self.assertEqual((status, seen), (98, {OLD, NEW}))

    def test_sigkill(self):
        self.every_line(-signal.SIGKILL, None, signal.SIGKILL)

    def test_sigterm(self):
        self.every_line(128 + signal.SIGTERM, 0, signal.SIGTERM)

    def test_hangup_twice(self):
        # closing a window sends one from the shell and one from the terminal
        self.every_line(128 + signal.SIGHUP, 0, signal.SIGHUP, signal.SIGHUP)


class MovedTests(SaveCase):
    def test_link_points_elsewhere_now(self):
        one, two = (write(os.path.join(self.dir, d, "c"), OLD) for d in "xy")
        os.unlink(self.path)
        os.symlink(one, self.path)
        s = self.store()
        os.unlink(self.path)
        os.symlink(two, self.path)
        backup = s.save(doc(NEW))
        self.assertEqual((read(self.path), read(one), read(two)), (NEW, OLD, NEW))
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(os.path.dirname(backup), os.path.join(self.dir, "y"))

    def test_file_became_a_link(self):
        s = self.store()
        real = os.path.join(self.dir, "dots", "c")
        os.mkdir(os.path.dirname(real))
        os.rename(self.path, real)
        os.symlink(real, self.path)
        s.save(doc(NEW))
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(read(real), NEW)

    def test_dangling_link(self):
        real = os.path.join(self.dir, "dots", "c")
        os.unlink(self.path)
        os.symlink(real, self.path)
        self.assertIsNone(self.store().save(doc(NEW)))
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(read(real), NEW)

    def test_folder_deleted(self):
        sub = os.path.join(self.dir, "ssh")
        path = write(os.path.join(sub, "config"), OLD)
        s = self.store(path)
        shutil.rmtree(sub)
        s.write(doc(NEW))
        self.assertEqual(read(s.copy), NEW)
        self.assertIsNone(s.save(doc(NEW)))
        self.assertEqual(read(path), NEW)
        s.close()
        self.assertFalse(os.path.exists(s.copy))

    def test_copy_deleted(self):
        # tmp cleaners do that. It has to come back private
        s = self.store()
        os.unlink(s.copy)
        s.write(doc(NEW))
        self.assertEqual((read(s.copy), stat.S_IMODE(os.stat(s.copy).st_mode)), (NEW, 0o600))

    def test_shorter_copy_leaves_nothing_behind(self):
        s = self.store()
        s.write(doc(NEW * 9))
        s.write(doc(NEW))
        self.assertEqual(read(s.copy), NEW)


class StuckTests(unittest.TestCase):
    def test_ssh_that_wont_die(self):
        with tempfile.TemporaryDirectory() as tmp, warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)  # it's still running, yes
            fake_ssh(tmp, "exec sleep 6\n")
            start = time.monotonic()
            # kill -9 does nothing while a process hangs in the kernel, on a dead network drive say
            with mock.patch.dict(os.environ, PATH=tmp + ":/usr/bin:/bin"), mock.patch.object(m, "SSH_TIMEOUT", 0.2), \
                    mock.patch.object(m.subprocess.Popen, "kill"), self.assertRaises(m.NotChecked):
                m._ssh_g(["x"])
            self.assertLess(time.monotonic() - start, 4)


class AppSaveTests(AppCase):
    def edited(self, *answers: Any) -> m.App:
        """An App with an unsaved change. It gives these answers when it asks, and calls those that are functions."""
        app = self.app(OLD)
        app.good = app.bad = app.dim = app.warn = 0
        app.answers, app.titles = list(answers), []

        def confirm(title: str, lines: Any, actions: Any) -> Any:
            app.titles.append(title)
            app.asked.append(lines)
            answer = app.answers.pop(0)
            return answer() if callable(answer) else answer
        app.confirm = confirm
        app.doc.lines[:] = doc(NEW).lines
        app.path = app.store.path if hasattr(app.store, "path") else app.store.target
        return app

    def backups(self) -> list[str]:
        return [read(os.path.join(self.dir, n)) for n in os.listdir(self.dir) if ".bak-" in n]

    def test_write_right_after_the_backup(self):
        app = self.edited("y", "o", "y")
        real = m.Store._backup

        def backup(store: m.Store, *args: Any) -> Any:
            out = real(store, *args)
            write(app.path, THEIRS)
            return out
        with mock.patch.object(m.Store, "_backup", backup):
            self.assertFalse(app.save())
        self.assertIn("while you were looking", app.note)
        self.assertEqual(read(app.path), THEIRS)
        self.assertTrue(app.save())
        self.assertEqual(read(app.path), NEW)
        self.assertIn(THEIRS, self.backups())

    def test_write_while_looking_at_the_diff(self):
        app = self.edited(lambda: write(app.path, THEIRS) and "y")
        self.assertFalse(app.save())
        self.assertIn("while you were looking", app.note)
        self.assertEqual((read(app.path), self.backups()), (THEIRS, []))

    def test_deleted_on_disk(self):
        app = self.edited("o", "y")
        os.unlink(app.path)
        self.assertTrue(app.save())
        self.assertIn("deleted", str(app.asked[0]))
        self.assertNotIn("backup", str(app.asked[0]))
        self.assertEqual((read(app.path), app.note), (NEW, "Saved."))

    def test_deleted_on_disk_without_edits(self):
        app = self.edited("o", "y")
        app.doc.lines[:] = doc(OLD).lines
        os.unlink(app.path)
        self.assertTrue(app.save())
        self.assertEqual(read(app.path), OLD)

    def test_someone_saved_the_same_thing(self):
        app = self.edited()
        write(app.path, NEW)
        self.assertTrue(app.save())
        self.assertIn("already", app.note)
        self.assertFalse(app.store.modified(app.doc))
        self.assertEqual(self.backups(), [])

    def test_another_editor(self):
        app = self.edited("o", "y")
        write(app.path, THEIRS)  # another sshcfg can't while there are edits here
        self.assertTrue(app.save())
        self.assertIn("changed on disk", app.titles[0])
        self.assertCountEqual(self.backups(), [THEIRS])


@no_root
class ScreenTests(EditCase):
    def locked(self) -> Tui:
        """In the list with an unsaved change, and a folder it can't write to."""
        t = self.edit("web1")
        self.pick(t, "Address")
        self.type(t, "10.9.9.9")
        t.wait_for("10.9.9.9")
        t.send("\x1b", "q quit")
        self.before = self.text()
        os.chmod(self.ssh_dir, 0o500)
        self.addCleanup(os.chmod, self.ssh_dir, 0o700)
        return t

    def refused(self, t: Tui) -> None:
        """It says why it can't save, and nothing changed."""
        t.wait_for("Can't save")
        screen = t.redraw()
        self.assertIn("Permission denied", screen)
        self.assertIn("The file is unchanged", screen)
        self.assertIn("unsaved changes", screen)
        self.assertEqual((self.text(), self.backups()), (self.before, []))

    def test_quit_stays_open_when_it_cant_save(self):
        t = self.locked()
        t.send("q", "Unsaved changes")
        t.send("s", "Save these changes?")
        t.send("y")
        self.refused(t)
        os.chmod(self.ssh_dir, 0o700)
        t.send("q", "Unsaved changes")
        t.send("s", "Save these changes?")
        t.send("y")
        self.assertEqual(t.wait_exit(), 0)
        self.assertIn("10.9.9.9", self.text())
        self.assertEqual(self.temps(), [])

    def test_connect_doesnt_when_it_cant_save(self):
        t = self.locked()
        t.send("\r", "Save first?")
        t.send("y", "Save these changes?")
        t.send("y")
        self.refused(t)
        self.assertEqual(t.connects(), [])


if __name__ == "__main__":
    unittest.main()
