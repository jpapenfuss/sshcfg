"""Drives without locks: a lease next to the working copy says who has it open."""
from __future__ import annotations

import errno
import json
import os
import signal
import subprocess
import threading
import time
import unittest
from typing import Any
from unittest import mock

import helpers
from helpers import SCRIPT, doc, load, write
from test_edit import EditCase
from test_saving import SaveCase, read

m = load()


def no_locks() -> Any:
    return mock.patch.object(m.fcntl, "flock", side_effect=OSError(errno.ENOTSUP, "Operation not supported"))


class LeaseCase(SaveCase):
    def setUp(self) -> None:
        super().setUp()
        patch = no_locks()
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(m.Lease.held.clear)

    def open(self, text: str = "Host b\n", path: str = "") -> m.Store:
        s = self.store(*[path] * bool(path))
        s.write(doc(text))
        return s

    def edit_lease(self, s: m.Store, quiet: float = 0, **said: object) -> None:
        """Make it another machine's, last renewed that long ago."""
        m.Lease.held.clear()
        path = s.lease.path
        said = {**json.loads(read(path)), "boot": "another", "machine": "laptop", **said}
        with open(path, "w") as f:
            json.dump(said, f)
        os.utime(path, (time.time() - quiet,) * 2)

    def look(self) -> tuple[m.Store, list[m.Leftover], bool, list[str]]:
        """What another session finds."""
        s = self.store()
        found, busy, unsure = s.leftovers()
        s.close()  # or the next look finds this one
        return s, found, busy, unsure

    def files(self) -> list[str]:
        return sorted(os.listdir(self.dir))


class LeaseTests(LeaseCase):
    def test_none_where_locks_work(self):
        mock.patch.stopall()
        with mock.patch.object(m.fcntl, "flock"):
            s = self.open()
        self.assertIsNone(s.lease)
        self.assertEqual([n for n in self.files() if "lease" in n], [])

    def test_private_and_gone_after_closing(self):
        s = self.open()
        self.assertEqual(os.stat(s.lease.path).st_mode & 0o777, 0o600)
        s.close()
        self.assertEqual(self.files(), ["config"])
        self.assertEqual(m.Lease.held, [])

    def test_running_here(self):
        other = self.open()
        self.assertEqual(self.look()[1:], ([], True, []))
        os.utime(other.lease.path, (1, 1))  # stopped with ctrl-z since yesterday, and still there
        self.assertEqual(self.look()[1:], ([], True, []))

    def test_died_here(self):
        dead = self.open()
        child = subprocess.Popen(["true"])
        child.wait()
        said = json.loads(read(dead.lease.path))
        for change in ({"pid": child.pid}, {"started": "another time"}):
            with self.subTest(change):
                with open(dead.lease.path, "w") as f:
                    json.dump({**said, **change}, f)
                _, found, busy, unsure = self.look()
                self.assertEqual(([f.data for f in found], [f.who.quiet for f in found], busy, unsure), ([b"Host b\n"], [0], False, []))

    def test_left_with_edits(self):
        s = self.open()
        self.assertTrue(s.leave())
        self.assertEqual([f.data for f in self.look()[1]], [b"Host b\n"])

    def test_elsewhere(self):
        """Three missed renewals are fine, after that somebody gets asked."""
        s = self.open()
        for quiet, there in ((0, True), (115, True), (-500, True), (130, False), (90000, False)):
            with self.subTest(quiet):
                self.edit_lease(s, quiet)
                _, found, busy, unsure = self.look()
                self.assertEqual((busy, len(found), unsure), (there, int(not there), []))
                for f in found:
                    self.assertEqual((f.who.machine, f.who.quiet >= 120), ("laptop", True))
        self.assertTrue(os.path.exists(s.copy))

    def test_age_goes_by_the_drives_clock(self):
        s = self.open()
        self.edit_lease(s)
        with mock.patch.object(m.time, "time", return_value=time.time() + 5000):
            self.assertTrue(self.look()[2])

    def test_cant_tell_the_time_there(self):
        s = self.open()
        self.edit_lease(s, 5000)
        with mock.patch.object(m.Lease, "now", return_value=None):
            self.assertEqual(self.look()[1:], ([], False, [s.copy]))

    def test_no_edits_to_ask_about(self):
        """Nobody gets asked, and it stays for a while in case that one is only asleep."""
        s = self.open("Host a\n")
        self.edit_lease(s, 5000)
        self.assertEqual(self.look()[1:], ([], False, []))
        self.assertTrue(os.path.exists(s.copy))
        self.edit_lease(s, 8 * 86400)
        self.assertEqual(self.look()[1:], ([], False, []))
        self.assertFalse(os.path.exists(s.copy) or os.path.exists(s.lease.path))

    def test_older_version_or_junk(self):
        s = self.open()
        for text in ("", "[]", "{}", '{"boot": 1, "pid": "x"}', "nope"):
            with self.subTest(text):
                m.Lease.held.clear()
                write(s.lease.path, text, 0o600)
                self.assertEqual(self.look()[1:], ([], False, [s.copy]))
        os.unlink(s.lease.path)
        self.assertEqual(self.look()[1:], ([], False, [s.copy]))

    def test_locks_work_only_for_us(self):
        """The other machine couldn't lock it, so getting the lock here means nothing."""
        s = self.open()
        self.edit_lease(s)
        with mock.patch.object(m.fcntl, "flock"):
            self.assertEqual(self.look()[1:], ([], True, []))

    def test_woke_up_while_they_were_asked(self):
        s = self.open()
        self.edit_lease(s, 5000)
        mine, (old,), _, _ = self.look()
        os.utime(s.lease.path)
        mine.forget(old)
        self.assertEqual(read(s.copy), "Host b\n")

    def test_woke_up_after_somebody_decided(self):
        s = self.open()
        said = read(s.lease.path)
        self.edit_lease(s, 5000)
        mine, (old,), _, _ = self.look()
        mine.forget(old)
        self.assertFalse(os.path.exists(s.copy))
        self.assertFalse(s.taken)
        s.write(doc("Host c\n"))
        self.assertTrue(s.taken)
        self.assertEqual((read(s.copy), read(s._base(s.copy))), ("Host c\n", "Host a\n"))
        self.assertNotEqual(read(s.lease.path), "")
        self.assertEqual(json.loads(said)["pid"], json.loads(read(s.lease.path))["pid"])
        self.assertEqual(self.look()[1:], ([], True, []))

    def test_somebody_cleaned_up_only_the_lease(self):
        s = self.open()
        os.unlink(s.lease.path)
        s.write(doc("Host c\n"))
        self.assertFalse(s.taken)
        self.assertTrue(os.path.exists(s.lease.path))

    def test_orphans_go(self):
        old, new = (os.path.join(self.dir, f".config.sshcfg.lease-{n * 8}") for n in "ab")
        for path in (old, new):
            write(path, "{}", 0o600)
        os.utime(old, (1, 1))
        self.look()
        self.assertEqual((os.path.exists(old), os.path.exists(new)), (False, True))
        os.utime(new, (1, 1))
        m.Store.traces(self.path, {})
        self.assertFalse(os.path.exists(new))

    def test_renewed_while_the_main_thread_is_busy(self):
        with mock.patch.object(m.Lease, "EVERY", 0.05):
            s = self.open()
            os.utime(s.lease.path, (1, 1))
            threading.Thread(target=m.Lease._keep, daemon=True).start()  # an earlier test's is asleep
            end = time.monotonic() + 10
            while os.stat(s.lease.path).st_mtime < 1000 and time.monotonic() < end:
                time.sleep(0.02)
        self.assertGreater(os.stat(s.lease.path).st_mtime, 1000)

    def test_keeper_takes_no_signals(self):
        """One that lands there would end up in the main thread, right through signals_held()."""
        self.open()
        self.assertEqual([t.name for t in threading.enumerate()].count("lease"), 1)
        got = []
        old = signal.signal(signal.SIGTERM, lambda *_: got.append(1))
        self.addCleanup(signal.signal, signal.SIGTERM, old)
        with m.signals_held():
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.2)
            self.assertEqual(got, [])
        self.assertEqual(got, [1])


class JournalTests(LeaseCase):
    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.dict(os.environ, XDG_STATE_HOME=f"{self.dir}/state")
        patch.start()
        self.addCleanup(patch.stop)

    def cut_off(self) -> m.Journal:
        """A save with one of two files done."""
        s = self.store()
        other = write(os.path.join(self.dir, "other"), "Host y\n")
        write(self.path, "Host b\n")
        return m.Journal.start(s, [m.Swap(s.target, b"Host a\n", b"Host b\n", 0o600), m.Swap(other, b"Host y\n", b"Host z\n", 0o600)])

    def test_going_on(self):
        self.cut_off()
        with self.assertRaises(BlockingIOError):
            m.Journal.find(os.path.realpath(self.path))

    def test_died_before_there_was_a_journal(self):
        journal = self.cut_off()
        os.unlink(journal.path)
        config = os.path.realpath(self.path)
        self.assertIsNone(m.Journal.find(config))
        self.assertTrue(os.path.exists(journal.lease.path))  # still going on
        m.Lease.held.clear()
        write(journal.lease.path, "{}", 0o600)
        self.assertIsNone(m.Journal.find(config))
        self.assertFalse(os.path.exists(journal.lease.path))

    def test_cut_off(self):
        journal = self.cut_off()
        with open(journal.lease.path) as f:
            said = json.load(f)
        m.Lease.held.clear()
        with open(journal.lease.path, "w") as f:
            json.dump({**said, "started": "another time"}, f)
        found = m.Journal.find(os.path.realpath(self.path))
        self.assertEqual({s for _, s in found.states()}, {"old", "new"})
        found.settle(True)
        self.assertEqual(read(os.path.join(self.dir, "other")), "Host z\n")
        self.assertEqual(os.listdir(os.path.dirname(journal.path)), [])


class HistoryTests(LeaseCase):
    def test_doesnt_wait_for_a_lock_that_never_comes(self):
        with mock.patch.object(m.time, "sleep", side_effect=AssertionError("waits")), m.Kept._locked(self.dir):
            pass


class ScreenTests(EditCase):
    def test_says_whose_edits_they_are(self):
        for name, text in ((".config.sshcfg-aaaaaaaa", "Host web1\n  Port 99\n"), (".config.sshcfg.base-aaaaaaaa", "Host web1\n"),
                           (".config.sshcfg.lease-aaaaaaaa", '{"machine": "laptop", "boot": "x", "pid": 1, "started": ""}')):
            write(os.path.join(self.ssh_dir, name), text, 0o600)
        os.utime(os.path.join(self.ssh_dir, ".config.sshcfg.lease-aaaaaaaa"), (time.time() - 310,) * 2)
        t = self.start("Host web1\n", "Unsaved edits from")
        t.wait_for("They're from sshcfg on laptop, last heard from 5 minutes ago")
        t.send("c", "Your unsaved edits are back")
        self.assertEqual([n for n in os.listdir(self.ssh_dir) if "aaaaaaaa" in n], [])


    def test_wakes_up_after_they_decided(self):
        """Two sessions on a drive without locks. The second one takes over while the first is stopped."""
        with open(SCRIPT, encoding="utf-8") as f:
            source = f.read()
        source = source.replace('\nVERSION = ', "\ndef _none(*_): raise OSError(errno.ENOTSUP, 'none')\nfcntl.flock = _none\nVERSION = ", 1)
        script = write(os.path.join(self.home, "nolocks"), source, 0o700)
        with mock.patch.object(helpers, "SCRIPT", script):
            t = self.start("Host web1\n  Port 22\n")
            self.pick(t, "web1", "e")
            self.pick(t, "Port")
            self.type(t, "99")
            t.wait_for("unsaved changes")
            t.send("\x1b", "Q quit")
            lease = os.path.join(self.ssh_dir, next(n for n in os.listdir(self.ssh_dir) if ".lease-" in n))
            os.kill(t.pid, signal.SIGSTOP)
            try:
                with open(lease) as f:
                    said = json.load(f)
                write(lease, json.dumps({**said, "boot": "another"}), 0o600)
                os.utime(lease, (time.time() - 200,) * 2)
                other = self.start(None, "last heard from 3 minutes ago")
                other.send("t", "Throw them away?")
                other.send("t", "Threw the old edits away")
                other.send("q")
                self.assertEqual(other.wait_exit(), 0)
                self.assertFalse(os.path.exists(lease))
            finally:
                os.kill(t.pid, signal.SIGCONT)
            self.pick(t, "web1", "e")
            self.pick(t, "Port")
            self.type(t, "98")
            t.wait_for("Another sshcfg brought back these edits or threw them away")
            t.send("\x1b", "Q quit")
            t.send("s", "Save these changes?")
            t.send("y", "Saved")
            self.assertIn("Port 98", self.text())
            t.send("q")
            self.assertEqual((t.wait_exit(), self.temps()), (0, []))


if __name__ == "__main__":
    unittest.main()
