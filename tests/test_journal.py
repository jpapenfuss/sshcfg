"""Saving several files at once, and what's left when that gets cut off."""
from __future__ import annotations

import errno
import itertools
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
from test_saving import no_root, read

m = load()
# mv goes from the config to work, so work has to be first
OLD = {"config": "Host a\nHost mv\n  Port 1\n", "work": "Host w\n", "home": "Host h\n"}
NEW = {"config": "Host a\n", "work": "Host w\nHost mv\n  Port 1\n", "home": "Host h\n  Port 5\n"}
ORDER = ("work", "home", "config")


class JournalCase(unittest.TestCase):
    def setUp(self) -> None:
        self.fresh()

    def fresh(self) -> None:
        """A new folder with the old version of everything."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        for files in OLD, NEW:  # full paths, or they'd be about the real ~/.ssh
            files["config"] = f"Include {self.dir}/work {self.dir}/home\nHost" + files["config"].partition("Host")[2]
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
        stores = self.stores()
        return m.save_together(stores[-1][0], stores, **kw)

    def now(self) -> dict[str, str]:
        """What's in the files."""
        return {n: read(f"{self.dir}/{n}") for n in OLD}

    def files(self, part: str) -> list[str]:
        """Files with that in their name."""
        return sorted(n for n in os.listdir(self.dir) if part in n)

    def find(self) -> m.Journal | None:
        return m.Journal.find(f"{self.dir}/config")

    def killed_at_every_line(self, work: Callable[[], object], before: Callable[[], object] = lambda: None) -> Any:
        """Run work in a process that dies one line later each time, and yield after each. The last one gets through."""
        for n in itertools.count(1):
            self.fresh()
            before()
            pid = os.fork()
            if not pid:
                count = 0

                def trace(frame: FrameType, event: str, _arg: Any) -> Any:
                    nonlocal count
                    if event == "line" and frame.f_code.co_filename == m.__file__:
                        count += 1
                        if count == n:
                            os.kill(os.getpid(), signal.SIGKILL)
                    return trace
                try:
                    ready = work()
                    sys.settrace(trace)
                    ready()
                    sys.settrace(None)
                finally:
                    os._exit(0)
            status = os.waitpid(pid, 0)[1]
            yield n
            if not status:
                return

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

    def test_not_over_an_unfinished_one(self):
        write(f"{self.dir}/.config.sshcfg.journal", "{}")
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
            seen.append(stat.S_IMODE(os.stat(f"{self.dir}/.config.sshcfg.journal").st_mode))
            if path.endswith("/config") and len(seen) == 4:  # the journal was the first
                raise OSError(errno.EIO, "no")
        stores = self.stores()
        with mock.patch.object(m.Store, "_move", staticmethod(move)), self.assertRaises(OSError):
            m.save_together(stores[-1][0], stores)
        self.assertEqual(set(seen), {0o600})
        self.assertEqual(self.now(), OLD)
        self.assertEqual(stat.S_IMODE(os.stat(f"{self.dir}/home").st_mode), 0o640)


class KilledTests(JournalCase):
    def test_killed_at_any_line(self):
        for finish in (True, False):
            seen = set()

            def work() -> Callable[[], object]:
                stores = self.stores()
                return lambda: m.save_together(stores[-1][0], stores)
            for n in self.killed_at_every_line(work):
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
                for n in self.killed_at_every_line(work, self.cut):
                    self.whole()
                    journal = self.find()
                    if journal:
                        journal.settle(again)
                    self.assertIn(self.now(), (OLD, NEW), n)
                    self.assertEqual(self.files("journal"), [])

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

    def test_only_files_of_this_config(self):
        """A planted journal can't get anything else written, like a config from somebody's archive with one next to it."""
        other = f"{self.dir}/bashrc"
        for path, old in ((other, "x"), (other, None), ("work", "Host w\n")):
            self.fresh()
            other = f"{self.dir}/bashrc"
            path = path if path == "work" else f"{self.dir}/{os.path.basename(path)}"
            if old:
                write(other, "x")
            store = m.Store(f"{self.dir}/config")
            self.addCleanup(store.close)
            swaps = [m.Swap(store.target, OLD["config"].encode(), NEW["config"].encode(), 0o600),
                     m.Swap(path, old.encode() if old else None, b"evil", 0o600)]
            m.Journal.start(store, swaps).release()
            write(store.target, NEW["config"])
            with self.assertRaises(ValueError, msg=(path, old)):
                self.find()

    def test_include_that_the_save_itself_adds(self):
        self.fresh()
        extra = write(f"{self.dir}/extra", "Host e\n")
        store = m.Store(f"{self.dir}/config")
        self.addCleanup(store.close)
        new = f"Include {extra}\n" + OLD["config"]
        m.Journal.start(store, [m.Swap(extra, b"Host e\n", b"Host e2\n", 0o600),
                                m.Swap(store.target, OLD["config"].encode(), new.encode(), 0o600)]).release()
        write(extra, "Host e2\n")
        self.assertEqual(self.find().settle(True), [])
        self.assertEqual(read(store.target), new)

    def test_not_ours_or_broken(self):
        path = f"{self.dir}/.config.sshcfg.journal"
        for text in "", "[]", "{", '[{"path": 1}]', '{"version": 9, "files": []}':
            write(path, text)
            with self.assertRaises(ValueError):
                self.find()
        os.unlink(path)
        write(path, "", 0o644)
        with self.assertRaises(PermissionError):
            self.find()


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
