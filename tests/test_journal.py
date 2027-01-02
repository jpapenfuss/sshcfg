"""Saving several files at once, and what's left when that gets cut off."""
from __future__ import annotations

import errno
import io
import itertools
import json
import os
import random
import signal
import stat
import sys
import tempfile
import unittest
from types import FrameType
from typing import Any, Callable
from unittest import mock

from helpers import doc, load, write
from test_saving import died, no_root, read

m = load()
# mv goes from the config to work, so work has to be first
OLD = {"config": "Include work\nInclude home\nHost a\nHost mv\n  Port 1\n", "work": "Host w\n", "home": "Host h\n"}
NEW = {"config": "Include work\nInclude home\nHost a\n", "work": "Host w\nHost mv\n  Port 1\n", "home": "Host h\n  Port 5\n"}
ORDER = ("work", "home", "config")


class JournalCase(unittest.TestCase):
    def setUp(self) -> None:
        self.fresh()

    def fresh(self) -> None:
        """A new folder with the old version of everything."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        patch = mock.patch.dict(os.environ, XDG_STATE_HOME=f"{self.dir}/state")
        patch.start()
        self.addCleanup(patch.stop)
        self.journal = m.Journal.name(f"{self.dir}/config")
        for name, text in OLD.items():
            write(f"{self.dir}/{name}", text)

    def stores(self) -> list[tuple[m.Store, m.Document]]:
        """What save_together() gets."""
        out = []
        for name in ORDER:
            s = m.Store(f"{self.dir}/{name}")
            self.addCleanup(s.close)
            out.append((s, doc(NEW[name])))
        return out

    def save(self, **kw: Any) -> list[str | None]:
        """All of them at once. Returns the backups."""
        stores = self.stores()
        out = m.save_together(stores[-1][0], stores, **kw)
        for s, _ in stores:
            s.close()  # or the next save has to wait for this one
        return out

    def now(self) -> dict[str, str]:
        """What's in the files."""
        return {n: read(f"{self.dir}/{n}") for n in OLD}

    def files(self, part: str) -> list[str]:
        """Files with that in their name, in the folder and in sshcfg's own."""
        return sorted(n for _, _, names in os.walk(self.dir) for n in names if part in n)

    def find(self) -> m.Journal | None:
        return m.Journal.find(f"{self.dir}/config")

    def disk(self) -> list[tuple[str, int, int, int, int, int, bytes]]:
        """Everything in the folder, as someone coming after a dead process would find it."""
        out = []
        for folder, folders, files in os.walk(self.dir):
            for name in folders + files:
                path = os.path.join(folder, name)
                s, data = os.lstat(path), b""
                if stat.S_ISLNK(s.st_mode):
                    data = os.fsencode(os.readlink(path))
                elif stat.S_ISREG(s.st_mode):
                    with open(path, "rb") as f:
                        data = f.read()
                out.append((path, s.st_ino, s.st_mode, s.st_nlink, s.st_mtime_ns, s.st_ctime_ns, data))
        return sorted(out)

    def traced(self, work: Callable[[], object], line: Callable[[int], None]) -> int:
        """Run work in a child that calls line() before each line of sshcfg, with its number. Returns the status."""
        pid = os.fork()
        if not pid:
            status, count = 1, 0

            def trace(frame: FrameType, event: str, _arg: Any) -> Any:
                nonlocal count
                if event == "line" and frame.f_code.co_filename == m.__file__:
                    count += 1
                    line(count)
                return trace
            try:
                ready = work()
                sys.settrace(trace)
                ready()
                sys.settrace(None)
                status = 0
            finally:
                os._exit(status)
        return os.waitpid(pid, 0)[1]

    def lines_after_a_change(self, work: Callable[[], object], before: Callable[[], object]) -> list[int]:
        """The numbers of the lines of work that find something new on disk.

        A process that dies at any other line leaves what it would at the one of these before it.
        """
        self.fresh()
        before()
        numbers = f"{self.dir}.lines"
        self.addCleanup(os.unlink, numbers)
        last: list[Any] = []

        def look(n: int) -> None:
            nonlocal last
            now = self.disk()
            if now != last:
                last = now
                with open(numbers, "a") as f:
                    print(n, file=f)
        self.assertEqual(self.traced(work, look), 0)
        with open(numbers) as f:
            return [int(n) for n in f]

    def killed_after_every_change(self, work: Callable[[], object], before: Callable[[], object] = lambda: None) -> Any:
        """Run work in processes that die further and further along, and yield after each. The last one gets through."""
        for n in [*self.lines_after_a_change(work, before), 0]:  # there's no line 0
            self.fresh()
            before()

            def die(at: int) -> None:
                if at == n:
                    os.kill(os.getpid(), signal.SIGKILL)
            self.assertEqual(self.traced(work, die), signal.SIGKILL if n else 0, n)
            yield n

    def whole(self) -> None:
        """Every file is one version or the other, and no host is missing."""
        now = self.now()
        for name, text in now.items():
            self.assertIn(text, (OLD[name], NEW[name]))
        for host in "a", "w", "h", "mv":
            self.assertTrue(any(f"Host {host}\n" in t for t in now.values()), host)


class SaveTests(JournalCase):
    def test_all_or_nothing_left_over(self):
        backups = self.save()
        self.assertEqual(self.now(), NEW)
        self.assertEqual([read(b) for b in backups], [OLD[n] for n in ORDER])
        self.assertEqual((self.files("journal"), self.files(".tmp")), ([], []))

    def test_edits_count_from_the_new_version(self):
        stores = self.stores()
        m.save_together(stores[-1][0], stores)
        for store, d in stores:
            self.assertFalse(store.modified(d) or store.changed_on_disk())

    def test_new_file(self):
        os.unlink(f"{self.dir}/config")
        self.assertEqual(self.save()[-1], None)
        self.assertEqual(self.now(), NEW)

    def test_changed_on_disk(self):
        seen = [OLD[n].encode() for n in ORDER]
        write(f"{self.dir}/home", "Host theirs\n")
        with self.assertRaises(m.ChangedOnDisk):
            self.save(seen=seen)
        self.assertEqual(self.now(), {**OLD, "home": "Host theirs\n"})
        self.assertEqual(self.files(".bak-") + self.files("journal") + self.files(".tmp"), [])

    def test_changed_while_swapping(self):
        real = m.Store._move

        def move(temp: str, path: str) -> None:
            real(temp, path)
            if path.endswith("/work"):
                write(f"{self.dir}/home", "Host theirs\n")
        stores = self.stores()
        with mock.patch.object(m.Store, "_move", staticmethod(move)), self.assertRaises(m.ChangedOnDisk):
            m.save_together(stores[-1][0], stores)
        self.assertEqual(self.now(), {**OLD, "home": "Host theirs\n"})
        self.assertEqual(self.files("journal") + self.files(".tmp"), [])

    def test_failing_anywhere_puts_everything_back(self):
        for name in "replace", "fsync", "open", "unlink":
            for n in range(1, 60):
                self.fresh()
                stores, real, count = self.stores(), getattr(os, name), 0

                def fail(*a: Any, **k: Any) -> Any:
                    nonlocal count
                    count += 1
                    if count == n:
                        raise OSError(errno.EIO, "no")
                    return real(*a, **k)
                with mock.patch.object(os, name, fail):
                    try:
                        m.save_together(stores[-1][0], stores)
                        saved = True
                    except OSError:
                        saved = False
                self.assertEqual(self.now(), NEW if saved else OLD, (name, n))
                self.assertIsNone(self.find())
                self.assertEqual(self.files("journal"), [], (name, n))
                if count < n:
                    break
            self.assertGreater(n, 1, name)  # it did fail once

    def test_cant_even_put_it_back(self):
        """The journal stays for the next start."""
        stores, real = self.stores(), os.replace

        def fail(a: str, b: str) -> None:
            if b.endswith("/config") or read(a) == OLD["work"]:
                raise OSError(errno.EIO, "no")
            real(a, b)
        with mock.patch.object(os, "replace", fail), self.assertRaises(m.SaveCutOff):
            m.save_together(stores[-1][0], stores)
        self.whole()
        journal = self.find()
        self.assertEqual(journal.settle(False), [])
        self.assertEqual(self.now(), OLD)

    def test_cant_even_look_anymore(self):
        real = m._read_or_none
        broken = []

        def read_or_none(path: str) -> bytes | None:
            if broken:
                raise OSError(errno.EIO, "Input/output error")
            return real(path)

        def move(temp: str, path: str) -> None:
            if path.endswith("/home"):
                broken.append(path)
                raise OSError(errno.EIO, "Input/output error")
            os.replace(temp, path)
        with mock.patch.object(m, "_read_or_none", read_or_none), mock.patch.object(m.Store, "_move", staticmethod(move)):
            self.assertRaisesRegex(m.SaveCutOff, "may be saved", self.save)

    def test_journal_that_wouldnt_go_doesnt_block_the_next_save(self):
        """Every save of several files after it failed until a restart."""
        real = os.unlink

        def fail(path: str) -> None:
            if path == self.journal:
                raise OSError(errno.EIO, "no")
            real(path)
        with mock.patch.object(os, "unlink", fail):
            self.save()
        self.assertEqual(self.now(), NEW)
        self.assertEqual(self.files("journal"), [os.path.basename(self.journal)])
        self.save()
        self.assertEqual(self.now(), NEW)
        self.assertEqual(self.files("journal"), [])

    def test_not_over_an_unfinished_one(self):
        write(self.journal, "{}")
        with self.assertRaises(m.SaveCutOff):
            self.save()
        self.assertEqual(self.now(), OLD)

    @no_root
    def test_private(self):
        os.chmod(f"{self.dir}/home", 0o640)
        seen = []
        real = m.Store._move

        def move(temp: str, path: str) -> None:
            real(temp, path)
            seen.append(stat.S_IMODE(os.stat(self.journal).st_mode))
            if path.endswith("/config") and len(seen) == 4:  # the journal was the first
                raise OSError(errno.EIO, "no")
        stores = self.stores()
        with mock.patch.object(m.Store, "_move", staticmethod(move)), self.assertRaises(OSError):
            m.save_together(stores[-1][0], stores)
        self.assertEqual(set(seen), {0o600})
        self.assertEqual(self.now(), OLD)
        self.assertEqual(stat.S_IMODE(os.stat(f"{self.dir}/home").st_mode), 0o640)


class KilledTests(JournalCase):
    def cut_off(self, finish: int) -> None:
        """A save that got through that many files."""
        config = m.Store(f"{self.dir}/config")
        self.addCleanup(config.close)
        m.Journal.start(config, [m.Swap(f"{self.dir}/{n}", OLD[n].encode(), NEW[n].encode(), 0o600) for n in ORDER]).release()
        for n in ORDER[:finish]:
            write(f"{self.dir}/{n}", NEW[n])

    def test_killed_at_any_line(self):
        for finish in (True, False):
            seen = set()

            def work() -> Callable[[], object]:
                stores = self.stores()
                return lambda: m.save_together(stores[-1][0], stores)
            for n in self.killed_after_every_change(work):
                self.whole()
                was, journal = self.now(), self.find()
                seen.add(tuple(was[k] == NEW[k] for k in ORDER))
                if journal:
                    self.assertEqual(journal.settle(finish), [])
                    self.assertEqual(self.now(), NEW if finish else OLD, n)
                else:
                    self.assertIn(was, (OLD, NEW))
                self.assertEqual(self.files("journal"), [])
                self.assertIsNone(self.find())
            self.assertEqual(seen, {(False,) * 3, (True, False, False), (True, True, False), (True,) * 3})

    def cut(self) -> None:
        """A save that died with one file done."""
        pid = os.fork()
        if not pid:
            real = m.Store._move

            def move(temp: str, path: str) -> None:
                if path.endswith("/home"):
                    os.kill(os.getpid(), signal.SIGKILL)
                real(temp, path)
            m.Store._move = staticmethod(move)
            self.save()
            os._exit(0)
        os.waitpid(pid, 0)

    def test_killed_again_while_settling(self):
        for finish in (True, False):
            for again in (True, False):
                def work() -> Callable[[], object]:
                    journal = self.find()
                    return lambda: journal.settle(finish)
                for n in self.killed_after_every_change(work, self.cut):
                    self.whole()
                    journal = self.find()
                    if journal:
                        journal.settle(again)
                    self.assertIn(self.now(), (OLD, NEW), n)
                    self.assertEqual(self.files("journal"), [])

    def test_edits_stay_while_a_save_can_be_taken_back(self):
        work = self.stores()[0]
        work[0].write(work[1])
        died(work[0])
        self.cut_off(finish=1)
        again = m.Store(f"{self.dir}/work")
        self.assertEqual(again.leftovers()[0], [])
        again.close()
        journal = self.find()
        assert journal
        journal.settle(False)
        again = m.Store(f"{self.dir}/work")
        self.addCleanup(again.close)
        found = again.leftovers()[0]
        self.assertEqual([o.data.decode() for o in found], [NEW["work"]])
        for old in found:
            again.forget(old)

    @no_root
    def test_not_ours_on_a_drive_where_one_user_owns_everything(self):
        """It isn't next to the config, so whoever put it there may not be able to write that."""
        self.cut_off(finish=1)
        with mock.patch.object(m.os, "geteuid", return_value=os.geteuid() + 1):
            with self.assertRaises(PermissionError):
                self.find()
            self.assertTrue(m.Journal.names(f"{self.dir}/work"))  # can't tell

    def test_no_save_over_one_that_got_cut_off(self):
        self.cut_off(finish=1)
        before = self.now()
        self.assertRaisesRegex(m.SaveCutOff, "an earlier save isn't finished", self.save)
        self.assertEqual(self.now(), before)
        self.assertEqual([s for _, s in self.find().states()], ["new", "old", "old"])

    def test_somebody_elses_change_stays(self):
        for finish, want in ((True, NEW), (False, OLD)):
            self.fresh()
            self.cut()
            write(f"{self.dir}/home", "Host theirs\n")
            journal = self.find()
            self.assertEqual([s for _, s in journal.states()], ["new", "other", "old"])
            self.assertEqual(journal.settle(finish), [f"{self.dir}/home"])
            self.assertEqual(self.now(), {**want, "home": "Host theirs\n"})

    def test_still_running(self):
        stores, tried = self.stores(), []
        real = m.Store._move

        def move(temp: str, path: str) -> None:
            if os.path.basename(path) in ORDER:
                with self.assertRaises(BlockingIOError):
                    self.find()
                tried.append(path)
            real(temp, path)
        with mock.patch.object(m.Store, "_move", staticmethod(move)):
            m.save_together(stores[-1][0], stores)
        self.assertEqual(len(tried), 3)

    def test_root_uses_its_own_folder(self):
        """sudo can keep HOME, and root's files in there would lock its owner out."""
        with mock.patch.object(os, "geteuid", return_value=0), mock.patch.object(m, "ssh_home", return_value="/root"):
            self.assertTrue(m.Journal.name("/etc/ssh/ssh_config").startswith("/root/.local/state/sshcfg/save-"))

    def test_planted_next_to_the_config(self):
        """Somebody's archive can bring a config with anything next to it. That mustn't get to write other files."""
        self.cut()
        for name in ".config.sshcfg.journal", os.path.basename(self.journal):
            os.rename(self.journal, f"{self.dir}/{name}")
            self.assertIsNone(self.find())
            os.rename(f"{self.dir}/{name}", self.journal)

    def test_says_its_damaged_in_plain_words(self):
        stores = self.stores()
        m.Journal.start(stores[-1][0], [m.Swap(s.target, OLD[n].encode(), NEW[n].encode(), 0o600) for n, (s, _) in zip(ORDER, stores)]).release()
        write(f"{self.dir}/{ORDER[0]}", NEW[ORDER[0]])
        good = read(self.journal)
        for bad, why in ((good[:-9], m.ITS_DAMAGED), (good.replace('"new": "', '"new": "!'), m.ITS_DAMAGED), ("\xff", m.ITS_DAMAGED),
                         (good.replace('"version": 1', '"version": 2'), m.NEWER_SSHCFG_WROTE)):
            with self.subTest(bad[-20:]):
                self.assertNotEqual(bad, good)
                write(self.journal, bad, 0o600)
                with self.assertRaises(ValueError) as said:
                    self.find()
                self.assertEqual(str(said.exception), why)

    def test_damaged_ones_never_get_to_the_config(self):
        rng = random.Random(8)
        stores = self.stores()
        m.Journal.start(stores[-1][0], [m.Swap(s.target, OLD[n].encode(), NEW[n].encode(), 0o600) for n, (s, _) in zip(ORDER, stores)]).release()
        write(f"{self.dir}/{ORDER[0]}", NEW[ORDER[0]])  # it died after the first
        good, files = read(self.journal), self.now()
        found = self.find()
        self.assertTrue(found)
        found.release()
        for n in range(600):
            data = bytearray(good.encode())
            at = rng.randrange(len(data))
            how = rng.randrange(5)
            if how == 0:
                del data[at:]
            elif how == 1:
                data[at] ^= 1 << rng.randrange(8)
            elif how == 2:
                del data[at:at + rng.randint(1, 40)]
            elif how == 3:
                data[at:at] = rng.choice([b"[" * 99999, b"\xff", b"null", b'"', b"}"])
            else:
                data[at:at + 4] = b"QUJD"
            if json.loads(good) == self.parsed(bytes(data)):
                continue
            write(self.journal, bytes(data))
            try:
                found = self.find()
            except (ValueError, OSError):
                continue
            if found:
                found.release()
            self.fail(f"took it: {bytes(data)[:300]!r}")
        self.assertEqual(self.now(), files)

    @staticmethod
    def parsed(data: bytes) -> object:
        """None if it isn't JSON."""
        try:
            return json.loads(data)
        except (ValueError, RecursionError):
            return None

    def test_not_ours_or_broken(self):
        path = self.journal
        for text in "", "[]", "{", '[{"path": 1}]', '{"version": 9, "files": []}':
            write(path, text)
            with self.assertRaises(ValueError):
                self.find()
        os.unlink(path)
        write(path, "", 0o644)
        with self.assertRaises(PermissionError):
            self.find()

    def test_a_file_that_cant_be_read_just_before_the_question(self):
        # find() could read it a moment ago
        journal = mock.Mock(states=mock.Mock(side_effect=PermissionError(errno.EACCES, "Permission denied", "/there/work")))
        err = io.StringIO()
        with mock.patch.object(m.Journal, "find", return_value=journal), mock.patch("builtins.input", return_value=""), \
                mock.patch.object(sys, "stdout", io.StringIO()), mock.patch.object(sys, "stderr", err):
            m.settle_save("/there/config")
        self.assertEqual(err.getvalue(), "sshcfg: a save of several files got cut off, and sshcfg can't read "
                                         "/there/work: Permission denied.\n")
        journal.release.assert_called_once_with()


class OrderTests(unittest.TestCase):
    def order(self, files: dict[str, tuple[str, str]], fine: Callable[[Any], bool] = lambda mix: True) -> tuple[str, bool]:
        swaps = [m.Swap(p, a.encode(), b.encode(), 0o600) for p, (a, b) in files.items()]
        out, good = m.swap_order(swaps, fine)
        return "".join(s.path for s in out), good

    def test_gains_first_and_losses_last(self):
        self.assertEqual(self.order({"a": ("Host x\n", ""), "b": ("", "Port 1\n"), "c": ("", "Host x\n")}), ("cba", True))

    def test_another_order_if_ssh_says_no(self):
        files = {p: ("Port 1\n", "Port 2\n") for p in "abc"}
        self.assertEqual(self.order(files, lambda mix: "a" not in mix or "c" in mix)[1], True)
        self.assertEqual(self.order(files, lambda mix: False), ("abc", False))

    def test_two_hosts_that_trade_places(self):
        """One of them has to be missing for a moment."""
        self.assertFalse(self.order({"a": ("Host x\n", "Host y\n"), "b": ("Host y\n", "Host x\n")})[1])

    def test_random_moves_never_lose_a_host(self):
        rnd = random.Random(4)
        for _ in range(300):
            before = {p: set() for p in "abcd"}
            after = {p: set() for p in "abcd"}
            for host in "tuvwx":
                before[rnd.choice("abcd")].add(host)
                after[rnd.choice("abcd")].add(host)

            def text(hosts: set[str]) -> bytes:
                return "".join(f"Host {h}\n" for h in sorted(hosts)).encode()
            swaps = [m.Swap(p, text(before[p]), text(after[p]), 0o600) for p in "abcd"]
            out, good = m.swap_order(swaps, lambda mix: True)
            self.assertCountEqual(out, swaps)
            state, whole = dict(before), True
            for s in out:
                state[s.path] = after[s.path]
                whole = whole and set().union(*state.values()) == set("tuvwx")
            self.assertEqual(whole, good)


if __name__ == "__main__":
    unittest.main()
