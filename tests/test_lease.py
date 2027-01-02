"""A file next to the config says who is editing, and nobody else gets to until it's gone. With and without locks."""
from __future__ import annotations

import errno
import itertools
import json
import os
import signal
import subprocess
import sys
import threading
import time
import unittest
from typing import Any
from unittest import mock

import helpers
from helpers import SCRIPT, Tui, doc, load, write
from test_edit import EditCase
from test_saving import SaveCase, no_root, read

m = load()
FLOCK = m.fcntl.flock
SHUTS_OUT = m.shuts_out
LOCK = ".config.sshcfg.lock"
THEIRS = {"user": "dana", "machine": "laptop", "boot": "x", "pid": 1, "started": "", "token": "aaaaaaaa", "id": "1"}


def no_locks() -> Any:
    return mock.patch.object(m.fcntl, "flock", side_effect=OSError(errno.ENOTSUP, "Operation not supported"))


def swap(path: str, text: str) -> str:
    """Put another lease there, as a new file like the real thing. Written into the old one, a late renewal undoes it."""
    os.replace(write(f"{path}~", text, 0o644), path)
    return path


def lease(folder: str, quiet: float = 0, **said: object) -> str:
    """Somebody else's, last renewed that many seconds ago."""
    path = swap(os.path.join(folder, LOCK), json.dumps({**THEIRS, **said}))
    os.utime(path, (time.time() - quiet,) * 2)
    return path


class SharedDriveTests(SaveCase):
    """An SMB share on Linux: whoever locks a file keeps everybody from reading it, and one that's open can't be replaced."""

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(m, "shuts_out", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(m.Lease.held.clear)

    def test_keeps_nothing_open(self) -> None:
        s = self.store()
        for text in "Host b\n", "Host c\n":
            s.write(doc(text))
            self.assertEqual((s.lock, s.locks, read(s.copy)), (-1, False, text))
        with open(s.copy, "r+b") as f:
            FLOCK(f, m.fcntl.LOCK_EX | m.fcntl.LOCK_NB)  # nobody has it

    def test_the_lease_says_somebody_is_there(self) -> None:
        s = self.store()
        s.write(doc("Host b\n"))
        other = self.store()
        self.assertEqual(other.leftovers(), ([], True))
        s.lease.end()  # as if it had died
        found, busy = other.leftovers()
        self.assertEqual(([old.data for old in found], busy), ([b"Host b\n"], False))
        other.release(found[0])

    def test_saves(self) -> None:
        s = self.store()
        s.write(doc("Host b\n"))
        s.save(doc("Host b\n"))
        self.assertEqual(read(self.path), "Host b\n")

    def test_only_for_smb(self) -> None:
        with open(self.path) as f:
            dev = os.fstat(f.fileno()).st_dev
            line = "36 35 {} / /mnt rw,noatime shared:1 - {} //server/s rw\n"
            here, there = f"{os.major(dev)}:{os.minor(dev)}", "0:9999"
            for text, want in ((line.format(here, "cifs"), True), (line.format(here, "smb3"), True), (line.format(here, "nfs4"), False),
                               (line.format(there, "cifs"), False), ("", False), ("junk\n", False)):
                with self.subTest(text), mock.patch("builtins.open", mock.mock_open(read_data=text)):
                    self.assertEqual(SHUTS_OUT(f.fileno()), want)
            with mock.patch("builtins.open", side_effect=FileNotFoundError):  # a Mac
                self.assertFalse(SHUTS_OUT(f.fileno()))


class LeaseCase(SaveCase):
    def setUp(self) -> None:
        super().setUp()
        patch = no_locks()
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(m.Lease.held.clear)
        self.lock = os.path.join(self.dir, LOCK)

    def edited(self, text: str = "Host b\n") -> m.Store:
        """A session with an edit."""
        s = self.store()
        s.write(doc(text))
        return s

    def files(self) -> list[str]:
        return sorted(os.listdir(self.dir))

    def held(self, s: m.Store) -> m.Holder:
        """An edit has to fail. Returns who's in the way."""
        with self.assertRaises(m.Held) as e:
            s.write(doc("Host mine\n"))
        return e.exception.who


class LeaseTests(LeaseCase):
    def test_only_while_there_are_edits(self):
        s = self.store()
        s.rest()
        self.assertEqual(self.files(), ["config"])
        s.write(doc("Host b\n"))
        self.assertTrue(os.path.exists(self.lock))
        s.write(doc("Host a\n"))  # undone
        s.rest()
        self.assertEqual(self.files(), ["config"])
        s.write(doc("Host b\n"))
        s.rest()  # not with edits in it
        self.assertTrue(os.path.exists(self.lock))
        os.unlink(s.save(doc("Host b\n")))
        s.rest()
        self.assertEqual(self.files(), ["config"])
        self.assertEqual(m.Lease.held, [])

    def test_everybody_can_read_it(self):
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        self.edited()
        self.assertEqual(os.stat(self.lock).st_mode & 0o777, 0o644)
        said = json.loads(read(self.lock))
        self.assertEqual((said["pid"], said["user"]), (os.getpid(), m.user_name(os.geteuid())))

    def test_somebody_else_is_editing(self):
        """Another user on another machine, that's what this is for."""
        s = self.store()
        lease(self.dir)
        who = self.held(s)
        self.assertEqual((who.state, who.who(), who.machine), ("here", "dana", "laptop"))
        self.assertEqual(json.loads(read(self.lock))["user"], "dana")
        with self.assertRaises(m.Held):
            s.save(doc("Host mine\n"))
        self.assertEqual(read(self.path), "Host a\n")

    def test_loading_what_they_saved_is_fine(self):
        s = self.store()
        lease(self.dir)
        s.write(doc("Host theirs\n"), loading=True)

    def test_another_of_ours(self):
        self.edited()
        self.assertEqual(self.held(self.store()).who(), m.ANOTHER_SSHCFG_OF_YOURS)

    def test_three_missed_renewals_are_fine(self):
        s = self.store()
        for quiet, state in ((0, "here"), (115, "here"), (-500, "here"), (130, "silent"), (90000, "silent")):
            with self.subTest(quiet):
                lease(self.dir, quiet)
                self.assertEqual(self.held(s).state, state)

    def test_age_goes_by_the_drives_clock(self):
        s = self.store()
        lease(self.dir)
        with mock.patch.object(m.time, "time", return_value=time.time() + 5000):
            self.assertEqual(self.held(s).state, "here")

    def test_take_over(self):
        s = self.store()
        lease(self.dir, 500)
        s.reserve(self.held(s))
        s.write(doc("Host mine\n"))
        self.assertEqual(json.loads(read(self.lock))["pid"], os.getpid())
        self.assertEqual([n for n in self.files() if "lock-" in n], [])

    def test_too_late_to_take_over(self):
        for change in ({}, {"id": "2", "user": "kim"}):
            with self.subTest(change):
                s = self.store()
                lease(self.dir, 500)
                who = self.held(s)
                lease(self.dir, 0, **change)
                with self.assertRaises(m.Held):
                    s.reserve(who)
                self.assertEqual(json.loads(read(self.lock)), {**THEIRS, **change})

    def test_only_one_takes_over(self):
        """The slower one looked before the faster one was done, and must not remove the new one."""
        lease(self.dir, 500)
        who = m.Lease.holder(self.lock)
        first = m.Lease.take(self.lock, anyway=who)
        m.Lease._clear(self.lock, who)
        self.assertEqual(read(self.lock).encode(), first.said)

    def test_many_at_once(self):
        got, start = [], threading.Barrier(8)

        def grab() -> None:
            start.wait()
            try:
                got.append(m.Lease.take(self.lock))
            except m.Held:
                pass
        threads = [threading.Thread(target=grab) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(got), 1)

    def test_removed_but_the_drive_still_says_its_there(self):
        """An SMB share does that for a second, if another machine removed it. Nobody is editing then."""
        clock, link, sleep, main = [0.0], os.link, time.sleep, threading.current_thread()

        def cached(*args: Any, **how: Any) -> None:
            if clock[0] < 1:
                raise FileExistsError(errno.EEXIST, "File exists")
            link(*args, **how)

        def nap(seconds: float) -> None:
            if threading.current_thread() is not main:
                return sleep(seconds)
            clock[0] += seconds
        with mock.patch.object(m.os, "link", cached), mock.patch.object(m.time, "sleep", nap):
            m.Lease.take(self.lock).end()

    def test_died_here(self):
        """The process is gone, so there's no need to wait or to ask."""
        child = subprocess.Popen(["true"])
        child.wait()
        for change in ({"pid": child.pid, "started": ""}, {"pid": os.getpid(), "started": "another time"}):
            with self.subTest(change):
                s = self.store()
                lease(self.dir, 0, boot=m.this_boot(), **change)
                s.write(doc("Host mine\n"))
                s.close()

    def test_stopped_here(self):
        """With ctrl-z since yesterday, and it's still there."""
        self.edited()
        os.utime(self.lock, (1, 1))
        self.assertEqual(self.held(self.store()).state, "here")

    def test_woke_up_after_somebody_took_over(self):
        s = self.edited()
        lease(self.dir)
        self.assertEqual(self.held(s).user, "dana")
        with self.assertRaises(m.Held):
            s.save(doc("Host b\n"), b"Host a\n")
        s.close()
        self.assertEqual(json.loads(read(self.lock)), THEIRS)

    def test_ours_after_a_hiccup(self):
        """Renewing failed once, or somebody had it aside for a moment. It's still ours, so it can't lock us out."""
        s = self.edited()
        with mock.patch.object(m.Lease, "_open", side_effect=PermissionError(errno.EACCES, "Permission denied")):
            self.assertFalse(s.lease.renew())
        s.write(doc("Host c\n"))
        s.close()
        self.assertFalse(os.path.exists(self.lock))

    def test_drive_goes_away_and_comes_back(self):
        """The lease on it is one of ours, and so is the old copy."""
        s, away = self.edited(), self.dir + "-away"
        os.rename(self.dir, away)
        try:
            s.write(doc("Host c\n"))
            self.assertNotEqual(os.path.dirname(s.copy), self.dir)
        finally:
            os.rename(away, self.dir)
        s.write(doc("Host d\n"))
        other = self.store()
        self.assertEqual(self.held(other).state, "here")  # we have it again
        other.close()
        os.unlink(s.save(doc("Host d\n")))
        s.close()
        self.assertEqual(self.files(), ["config"])

    def test_quit_while_the_drive_is_away(self):
        """Then nobody can tidy up there, but it mustn't cost the edits or crash."""
        s, away = self.edited(), self.dir + "-away"
        os.rename(self.dir, away)
        try:
            s.write(doc("Host c\n"))
            self.assertTrue(s.leave())
            self.assertEqual(read(s.copy), "Host c\n")
            s.close()
        finally:
            os.rename(away, self.dir)

    def test_somebody_removed_the_copy(self):
        s = self.edited()
        os.unlink(s.copy)
        os.unlink(s.save(doc("Host b\n")))
        s.rest()
        self.assertFalse(os.path.exists(self.lock))

    def test_link_moved_and_we_couldnt_follow(self):
        """The lease has to be for the file a save goes to."""
        for where in ("one", "two"):
            write(os.path.join(self.dir, where, "config"), "Host a\n")
        link = os.path.join(self.dir, "link")
        os.symlink("one/config", link)
        s = self.store(link)
        s.write(doc("Host b\n"))
        os.unlink(s.copy)  # nothing to take along then
        os.unlink(link)
        os.symlink("two/config", link)
        s.follow()
        s.reserve()
        self.assertEqual([os.path.exists(os.path.join(self.dir, where, LOCK)) for where in ("one", "two")], [False, True])

    def test_renewing_while_somebody_takes_over(self):
        """It read its own and writes only after theirs is there."""
        for take_over in (lambda: m.Lease.take(self.lock, anyway=m.Lease.holder(self.lock)).said.decode(),
                          lambda: read(lease(self.dir))):
            with self.subTest():
                self.fresh()
                self.lock = os.path.join(self.dir, LOCK)
                s = self.edited()
                with open(m.Lease._open(self.lock, os.O_RDWR), "r+b") as f:
                    self.assertEqual(f.read(), s.lease.said)
                    theirs = take_over()
                    f.seek(0)
                    f.write(s.lease.said)
                self.assertEqual(read(self.lock), theirs)
                self.assertFalse(s.lease.renew())

    def test_junk_counts_until_its_old(self):
        s = self.store()
        for text in ("", "[]", "{}", '{"boot": 1, "pid": "x"}', "nope", "[" * 5000):
            with self.subTest(text[:20]):
                write(self.lock, text)
                self.assertEqual(self.held(s).state, "here")
                os.utime(self.lock, (1, 1))
                self.assertEqual(self.held(s).state, "silent")

    def test_swapped_for_a_link_halfway(self):
        """In a folder others can write to, a mode set by name could land on another file of ours."""
        victim = write(os.path.join(self.dir, "victim"), "mine", 0o600)
        fill = m.Store._fill

        def swap(fd: int, path: str, data: bytes) -> None:
            fill(fd, path, data)
            os.unlink(path)
            link(victim, path)
        s = self.store()
        for work, link in itertools.product((lambda: s.reserve(), lambda: s.save(doc("Host b\n"))), (os.symlink, os.link)):
            s.release_lease()
            with mock.patch.object(m.Store, "_fill", staticmethod(swap)), m.suppress(OSError):
                work()
            self.assertEqual((read(victim), os.stat(victim).st_mode & 0o777), ("mine", 0o600))
            for path in (self.lock, self.path):
                if os.path.lexists(path) and os.path.samefile(path, victim):
                    os.unlink(path)

    def test_process_ids_that_are_none(self):
        s = self.store()
        for pid in (10 ** 30, 2 ** 31, -1, 0, True, 1.5, "7", 1e400, None):
            with self.subTest(pid):
                lease(self.dir, 500, boot=m.this_boot(), pid=pid)
                self.assertEqual(self.held(s).state, "silent")

    def test_copys_name_taken_while_it_rested(self):
        """In a shared folder anybody can see the name, and put something there before the next edit."""
        s = self.store()
        s.rest()
        victim = write(os.path.join(self.dir, "victim"), "mine")
        name = s.copy
        os.symlink(victim, name)
        s.write(doc("Host b\n"))
        self.assertEqual((read(victim), read(s.copy), os.path.islink(name)), ("mine", "Host b\n", True))
        self.assertNotEqual(s.copy, name)

    @no_root
    def test_folder_went_read_only(self):
        """Writing in place is only for our own file, not for what a link there leads to."""
        for rested in (False, True):
            with self.subTest(rested=rested):
                self.fresh()
                victim = write(os.path.join(self.dir, "victim"), "mine", 0o600)
                s = self.store()
                if rested:
                    s.rest()
                else:
                    os.unlink(s.copy)
                os.symlink(victim, s.copy)
                os.chmod(self.dir, 0o500)
                self.addCleanup(os.chmod, self.dir, 0o700)
                with m.suppress(OSError):
                    s.write(doc("Host b\n"))
                self.assertEqual(read(victim), "mine")

    def test_no_control_characters_from_others(self):
        lease(self.dir, user="\x1b[31mdana\n", machine="x" * 5000)
        who = self.held(self.store())
        self.assertNotIn("\x1b", who.who())
        self.assertLess(len(who.machine), 61)

    @no_root
    def test_one_we_cant_read(self):
        path = lease(self.dir)
        os.chmod(path, 0)
        self.assertEqual(self.held(self.store()).state, "here")

    def test_links_and_fifos(self):
        s = self.store()
        other = write(os.path.join(self.dir, "other"), "mine")
        for make in (lambda: os.symlink(other, self.lock), lambda: os.mkfifo(self.lock)):
            make()
            self.held(s)
            os.unlink(self.lock)
        self.assertEqual(read(other), "mine")

    def test_leftovers(self):
        s = self.edited()
        self.assertEqual(self.store().leftovers(), ([], True))
        s._unlock()
        s.release_lease()  # died, and somebody cleared the file
        found, busy = self.store().leftovers()
        self.assertEqual(([f.data for f in found], busy), ([b"Host b\n"], False))
        for f in found:
            s.release(f)

    def test_quit_with_edits_kept(self):
        self.assertTrue(self.edited().leave())
        self.assertFalse(os.path.exists(self.lock))

    def test_quit_on_a_drive_that_makes_up_file_numbers(self):
        """The copy doesn't look like the file we have open then, and that must not cost the edits."""
        s = self.edited()
        with mock.patch.object(m.os.path, "samestat", return_value=False):
            self.assertTrue(s.leave())
        self.assertEqual(read(s.copy), "Host b\n")

    def test_quit_twice(self):
        """The second time there's no open file to look through."""
        s = self.edited()
        self.assertEqual((s.leave(), s.leave()), (True, True))
        self.assertEqual(read(s.copy), "Host b\n")

    def test_somebody_just_starting(self):
        """It has a copy for a moment, and asks about Match exec with it."""
        s = self.store()
        self.assertEqual(self.store().leftovers(), ([], False))
        self.assertTrue(os.path.exists(s.copy))

    def test_renewed_while_the_main_thread_is_busy(self):
        done, sleep = threading.Event(), time.sleep

        def nap(seconds: float) -> None:
            if done.is_set() and threading.current_thread() is keeper:
                raise SystemExit  # or it renews once more in the middle of the next test
            sleep(seconds)
        keeper = threading.Thread(target=m.Lease._keep, daemon=True)  # an earlier test's is asleep
        with mock.patch.object(m.time, "sleep", nap), mock.patch.object(m.Lease, "EVERY", 0.05):
            self.edited()
            os.utime(self.lock, (1, 1))
            with m.signals_held():  # it inherits that
                keeper.start()
            end = time.monotonic() + 10
            while os.stat(self.lock).st_mtime < 1000 and time.monotonic() < end:
                time.sleep(0.02)
            done.set()
            keeper.join(10)
        self.assertFalse(keeper.is_alive())
        self.assertGreater(os.stat(self.lock).st_mtime, 1000)

    def test_keeper_takes_no_signals(self):
        """One that lands there would end up in the main thread, right through signals_held()."""
        self.edited()
        self.assertIn("lease", [t.name for t in threading.enumerate()])
        got = []
        old = signal.signal(signal.SIGTERM, lambda *_: got.append(1))
        self.addCleanup(signal.signal, signal.SIGTERM, old)
        with m.signals_held():
            os.kill(os.getpid(), signal.SIGTERM)
            time.sleep(0.2)
            self.assertEqual(got, [])
        self.assertEqual(got, [1])

    def test_history_doesnt_wait_for_a_lock_that_never_comes(self):
        with mock.patch.object(m.time, "sleep", side_effect=AssertionError("waits")), m.Kept._locked(self.dir):
            pass


class WithLocksTests(LeaseTests):
    """All of it again on an ordinary drive."""
    test_leftovers = test_somebody_just_starting = None  # the lock itself says it there

    def setUp(self) -> None:
        super().setUp()
        patch = mock.patch.object(m.fcntl, "flock", FLOCK)
        patch.start()
        self.addCleanup(patch.stop)

    def rebooted(self, **said: object) -> m.Store:
        """An edit from before this machine restarted."""
        s = self.edited()
        now = json.loads(read(self.lock))
        m.Lease.held.clear()
        s._unlock()
        swap(self.lock, json.dumps({**now, "boot": "before", **said}))
        return s

    def test_rebooted(self):
        dead = self.rebooted()
        s = self.store()
        found, busy = s.leftovers()
        self.assertEqual(([f.path for f in found], busy, os.path.exists(self.lock)), ([dead.copy], False, False))
        s.forget(found[0])
        self.rebooted()
        self.assertIsNone(self.store().editor())
        self.store().write(doc("Host mine\n"))

    def test_rebooted_and_the_drive_has_trouble(self):
        """Like any other time we can't take it: saving says why."""
        self.rebooted()
        with mock.patch.object(m.Lease, "_clear", side_effect=OSError(errno.EIO, "Input/output error")):
            self.store().reserve()

    def test_running_isnt_rebooted(self):
        """Whatever the drive says about its lock."""
        s = self.edited()
        s._unlock()
        self.assertEqual(self.held(self.store()).state, "here")
        self.assertIsNotNone(self.store().editor())
        self.assertEqual(self.store().leftovers(), ([], True))
        self.assertTrue(os.path.exists(self.lock))

    def test_same_name_but_not_us(self):
        for said in ({"user": "dana"}, {"machine": "another"}, {"token": "../config"}, {"token": "aaaaaaaa"}):
            with self.subTest(said):
                self.fresh()
                self.lock = os.path.join(self.dir, LOCK)
                self.rebooted(**said)
                self.assertEqual(self.held(self.store()).state, "here")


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

    def die(self, journal: m.Journal) -> None:
        """Its process is another one by now."""
        said = json.loads(read(journal.lease.path))
        m.Lease.held.clear()
        swap(journal.lease.path, json.dumps({**said, "started": "another time"}))

    def test_going_on(self):
        self.cut_off()
        with self.assertRaises(BlockingIOError):
            m.Journal.find(os.path.realpath(self.path))

    def test_died_before_there_was_a_journal(self):
        journal = self.cut_off()
        os.unlink(journal.path)
        config = os.path.realpath(self.path)
        with self.assertRaises(BlockingIOError):  # still going on
            m.Journal.find(config)
        self.die(journal)
        self.assertIsNone(m.Journal.find(config))
        self.assertFalse(os.path.exists(journal.lease.path))

    def test_cut_off(self):
        journal = self.cut_off()
        self.die(journal)
        found = m.Journal.find(os.path.realpath(self.path))
        self.assertEqual({s for _, s in found.states()}, {"old", "new"})
        with self.assertRaises(BlockingIOError):  # one of them could finish it and the other take it back
            m.Journal.find(os.path.realpath(self.path))
        found.settle(True)
        self.assertEqual(read(os.path.join(self.dir, "other")), "Host z\n")
        self.assertEqual(os.listdir(os.path.dirname(journal.path)), [])


class LostLockTests(EditCase):
    """The real program on an SMB share, on a Mac: closing a file drops the lock on it, whichever open file has that.

    lockf() is like that everywhere.
    """

    def setUp(self) -> None:
        super().setUp()
        with open(SCRIPT, encoding="utf-8") as f:
            source = f.read()
        patch = mock.patch.object(helpers, "SCRIPT", write(os.path.join(self.home, "smb"), source.replace(
            "\nVERSION = ", "\nfcntl.flock = fcntl.lockf\nVERSION = ", 1), 0o700))
        patch.start()
        self.addCleanup(patch.stop)

    def locked(self) -> bool:
        """Whether somebody has the only working copy there is."""
        copy, = [n for n in os.listdir(self.ssh_dir) if n.startswith(".config.sshcfg-") and not n.endswith(".tmp")]
        with open(os.path.join(self.ssh_dir, copy), "r+b") as f:
            try:
                m.fcntl.lockf(f, m.fcntl.LOCK_EX | m.fcntl.LOCK_NB)
            except OSError:
                return True
        return False

    def test_keeps_its_lock(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "99")
        t.wait_for("unsaved changes")
        t.settle()
        self.assertTrue(self.locked())
        t.send("v", "what ssh will do")  # has ssh look at the copy, and we read it too. Without the lock until it's done
        t.settle()
        self.assertTrue(self.locked())

    def test_first_check_keeps_it_too(self):
        """That one opens the copy by its name, over and over."""
        with mock.patch.object(m.fcntl, "flock", m.fcntl.lockf):
            s = m.Store(write(os.path.join(self.home, "other", "config"), "Host a\n"))
            self.addCleanup(s.close)
            self.assertEqual(m.first_check(s, lambda: True)[0], [])
        # ours never gets in our own way, so another process has to try
        tried = subprocess.run([sys.executable, "-B", "-c", "import fcntl, sys\nwith open(sys.argv[1], 'r+b') as f:\n"
                                "    fcntl.lockf(f, fcntl.LOCK_EX | fcntl.LOCK_NB)", s.copy], capture_output=True, text=True)
        self.assertIn("BlockingIOError", tried.stderr)

    def test_an_open_one_didnt_crash(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "99")
        t.wait_for("unsaved changes")
        two = self.start(None, "Another sshcfg of yours is editing the config on")
        self.assertNotIn("Unsaved edits from", two.redraw())
        t.send("\x1b", "q quit")
        self.save(t)
        self.assertIn("Port 99", self.text())


class ScreenTests(EditCase):
    """The real program on a drive without locks."""
    TEXT = "Host web1\n  Port 22\n"

    def setUp(self) -> None:
        super().setUp()
        with open(SCRIPT, encoding="utf-8") as f:
            source = f.read()
        none = "\ndef _none(*_): raise OSError(errno.ENOTSUP, 'none')\nfcntl.flock = _none\nVERSION = "
        patch = mock.patch.object(helpers, "SCRIPT", write(os.path.join(self.home, "nolocks"), source.replace("\nVERSION = ", none, 1), 0o700))
        patch.start()
        self.addCleanup(patch.stop)
        self.lock = os.path.join(self.ssh_dir, LOCK)

    def port(self, t: Tui, port: str, says: str) -> None:
        """Change it in the form, coming from the list. Stays in the form, back() leaves it."""
        self.pick(t, "web1", "e")
        self.pick(t, "Port")
        self.type(t, port)
        t.wait_for(says)

    def back(self, t: Tui) -> None:
        """To the list."""
        for _ in range(5):
            if "q quit" in t.redraw():
                return
            t.send("\x1b")

    def test_somebody_else_is_editing(self):
        write(self.config, self.TEXT)
        path = lease(self.ssh_dir)
        t = self.start(None, "dana is editing the config on laptop.")
        self.port(t, "99", "dana is editing the config on laptop. You can look around and connect")
        self.back(t)
        self.assertNotIn("unsaved changes", t.redraw())
        os.unlink(path)  # done
        self.port(t, "99", "unsaved changes")
        self.back(t)
        self.save(t)
        t.until(lambda: not os.path.exists(self.lock), "still locked after saving")
        self.assertIn("Port 99", self.text())

    def test_take_over(self):
        write(self.config, self.TEXT)
        lease(self.ssh_dir, 200)
        t = self.start(None)
        for answer, says in (("c", "Port"), ("t", "unsaved changes")):
            self.port(t, "99", "Take over editing the config?")
            t.wait_for("minutes ago. It may have crashed")
            t.send(answer, says)
            self.back(t)
        self.assertNotEqual(json.loads(read(self.lock))["user"], "dana")

    def test_take_over_and_only_look(self):
        """Nobody has to wait for somebody who isn't editing."""
        one = self.start(self.TEXT)
        self.port(one, "99", "unsaved changes")
        said = json.loads(read(self.lock))
        one.close()
        swap(self.lock, json.dumps({**said, "boot": "another"}))
        os.utime(self.lock, (time.time() - 200,) * 2)
        two = self.start(None, "Take over editing the config?")
        two.send("t", "Unsaved edits from")
        two.send("n", "q quit")
        two.send("j")
        two.until(lambda: not os.path.exists(self.lock), "still locked")

    def test_undo_after_saving_is_an_edit_too(self):
        t = self.start(self.TEXT)
        self.port(t, "99", "unsaved changes")
        self.back(t)
        self.save(t)
        t.until(lambda: not os.path.exists(self.lock), "still locked after saving")
        lease(self.ssh_dir)
        t.send("u", "dana is editing the config on laptop")
        self.assertNotIn("unsaved changes", t.redraw())

    def test_wakes_up(self):
        """Two sessions, and the second takes over while the first is stopped."""
        t = self.start(self.TEXT)
        self.port(t, "99", "unsaved changes")
        self.back(t)
        os.kill(t.pid, signal.SIGSTOP)
        try:
            said = json.loads(read(self.lock))
            write(self.lock, json.dumps({**said, "boot": "another"}))
            os.utime(self.lock, (time.time() - 200,) * 2)
            other = self.start(None, "Take over editing the config?")  # it's one of ours, so it asks right away
            other.send("t", "Unsaved edits from")
            other.send("c", "Your unsaved edits are back")
        finally:
            os.kill(t.pid, signal.SIGCONT)
        t.send("s", "Another sshcfg of yours is editing the config on")
        self.assertNotIn("Port 99", self.text())
        other.send("sy", "Saved")
        other.until(lambda: not os.path.exists(self.lock), "still locked after saving")
        self.assertIn("Port 99", self.text())
        other.send("q")
        self.assertEqual(other.wait_exit(), 0)


if __name__ == "__main__":
    unittest.main()
