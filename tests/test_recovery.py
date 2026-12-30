"""Edits that outlive the program, and a config that changes while it's open."""
from __future__ import annotations

import difflib
import errno
import itertools
import os
import random
import re
import signal
import tempfile
import time
import unittest
from types import FrameType
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, write
from test_edit import EditCase
from test_rejected import AppCase
from test_saving import SaveCase, died, no_root, read
from test_ui import CONFIG

m = load()
A, B, C = "Host a\n  Port 1\n", "Host b\n  Port 2\n", "Host c\n  Port 3\n"
ABC = "\n".join((A, B, C))


def merge(base: str, mine: str, theirs: str) -> str:
    return m.merge(base.encode(), mine.encode(), theirs.encode()).decode()


class CompareTests(unittest.TestCase):
    def test_random(self):
        rng = random.Random(3)
        for _ in range(3000):
            a = [rng.choice("abcdefghijkl") for _ in range(rng.randrange(12))]
            b = [rng.choice("abcxyz") if rng.random() < .2 else ln for ln in a if rng.random() < .8] + a[:rng.randrange(3)]
            made = [ln for op, i, i2, j, j2 in m.compared(a, b).get_opcodes()
                    for ln in (a[i:i2] if op == "equal" else b[j:j2])]
            self.assertEqual(made, b)
            said = m.line_changes(a, b)
            self.assertEqual(bool(said), a != b)

    def test_says_it_like_diff(self):
        a = [f"line {n}" for n in range(30)]
        b = a[:4] + ["new"] + a[4:20] + a[21:]
        self.assertEqual(m.line_changes(a, b), list(difflib.unified_diff(a, b, lineterm=""))[2:])

    def test_thousands_of_changes(self):
        """Took seconds before every save after a change to all hosts."""
        a = [ln for n in range(4000) for ln in (f"Host h{n}", f"  HostName h{n}.x", "  User a", "")]
        start = time.process_time()
        self.assertEqual(sum(ln[0] == "+" for ln in m.line_changes(a, [ln.replace("User a", "User b") for ln in a])), 4000)
        self.assertLess(time.process_time() - start, 2)


class MergeTests(unittest.TestCase):
    def clash(self, base: str, mine: str, theirs: str, what: str) -> None:
        """It can't combine them, whichever is ours. what is in the reason."""
        for one, two in ((mine, theirs), (theirs, mine)):
            with self.assertRaises(m.Clash) as e:
                merge(base, one, two)
            self.assertIn(what, str(e.exception))

    def both(self, base: str, mine: str, theirs: str, want: str) -> None:
        self.assertEqual(merge(base, mine, theirs), want)

    def test_different_hosts(self):
        want = ABC.replace("Port 1", "Port 10").replace("Port 3", "Port 30")
        self.both(ABC, ABC.replace("Port 1", "Port 10"), ABC.replace("Port 3", "Port 30"), want)

    def test_same_host(self):
        self.clash(ABC, ABC.replace("Port 2", "Port 20"), ABC.replace("Port 2", "User x"), "b")

    def test_same_change_twice(self):
        new = ABC.replace("Port 2", "Port 20")
        self.both(ABC, new, new + "\nHost d\n", new + "\nHost d\n")

    def test_deleted_and_edited(self):
        self.clash(ABC, "\n".join((A, C)), ABC.replace("Port 2", "Port 20"), "b")
        self.both(ABC, "\n".join((A, C)), ABC.replace("Port 1", "Port 10"),
                  "\n".join((A.replace("1", "10"), C)))

    def test_both_add_at_the_end(self):
        for base in (ABC, ABC[:-1]):
            self.both(base, ABC + "\nHost mine\n", ABC + "\nHost theirs\n", ABC + "\nHost theirs\n\nHost mine\n")

    def test_both_add_before_the_defaults(self):
        rest = "Host *\n  Compression yes\n"
        self.both(A + "\n" + rest, A + "\nHost x\n\n" + rest, A + "\nHost y\n\n" + rest.replace("yes", "no"),
                  A + "\nHost y\n\nHost x\n\n" + rest.replace("yes", "no"))

    def test_order_that_matters(self):
        # ssh takes the first match, and which of the two comes first would be a guess
        self.clash(ABC, ABC + "\nHost web1\n  Port 1\n", ABC + "\nHost web*\n  Port 2\n", "web")

    def test_new_host_stays_above_the_wildcard(self):
        base = "\n".join((A, B, "Host x*\n  Port 3\n"))
        mine = "\n".join((A, "Host x*\n  Port 7\n", "Host z\n"))
        theirs = "\n".join((A, B, "Host x2\n", "Host x*\n  Port 3\n"))
        self.both(base, mine, theirs, "\n".join((A, "Host x2\n", "Host x*\n  Port 7\n", "Host z\n")))

    def test_same_alias_twice(self):
        self.clash(ABC, ABC + "\nHost n\n  Port 1\n", "Host n\n  Port 2\n\n" + ABC, "n")

    def test_jump_host_went_away(self):
        self.clash(ABC, ABC.replace("Port 1", "ProxyJump c"), "\n".join((A, B)), "c")

    def test_jump_that_was_already_loose(self):
        text = ABC.replace("Port 1", "ProxyJump gone")
        self.both(text, text.replace("Port 2", "Port 20"), text.replace("Port 3", "Port 30"),
                  text.replace("Port 2", "Port 20").replace("Port 3", "Port 30"))

    def test_names_that_read_the_same(self):
        """A host called Defaults counted as Host *, and Host "a b" as Host a b."""
        for one, two in (("Host *", "Host Defaults"), ("Host Defaults", "Host *"), ("Host a b", 'Host "a b"'),
                         ('Host "a b"', "Host a b"), ("Match all", "Host Match all")):
            with self.subTest(one=one, two=two):
                base = f"{A}\n{one}\n  User d\n\n{two}\n  Port 1\n"
                gone, edited = base.replace(f"{one}\n  User d\n\n", ""), base.replace("Port 1\n", "Port 9\n")
                self.both(base, gone, edited, gone.replace("Port 1\n", "Port 9\n"))
                self.both(base, edited, gone, gone.replace("Port 1\n", "Port 9\n"))
                self.clash(base, gone, base.replace("User d", "User e"), "Defaults" if one == "Host *" else one.split(None, 1)[1].strip('"'))

    def test_many_hosts_removed_stays_quick(self):
        """Went over the whole config again for every host that one of them removed."""
        def config(skip: int = 0) -> str:
            return "".join(f"Host h{n}\n  Port 1\n\n" for n in range(3000) if n < 10 or n % 3 >= skip) + "Host *\n  User x\n"
        mine = config().replace("Host h5\n  Port 1", "Host h5\n  ProxyCommand ssh -W %h:%p h7")
        took = []
        for theirs in (config().replace("Host h2000\n  Port 1\n\n", ""), config(1)):  # one gone, then a thousand
            start = time.process_time()
            self.both(config(), mine, theirs, theirs.replace("Host h5\n  Port 1", "Host h5\n  ProxyCommand ssh -W %h:%p h7"))
            took.append(time.process_time() - start)
        self.assertLess(took[1], took[0] * 10)  # really about 3, and 25 the old way. In seconds a slow machine looks like the bug
        self.clash(config(), mine.replace("h7\n", "h12\n"), config(1), "h12")

    def test_deleted_and_moved(self):
        # to a diff a move is a delete and an add, and only the delete is the same
        base = ABC + "\nHost d\n"
        self.clash(base, "\n".join((A, C, "Host d\n")), "\n".join((A, C, "Host d\n", B)), "b")
        self.clash(ABC, "\n".join((A, C)), "\n".join((B, A, C)), "b")

    def test_both_moved_a_wildcard(self):
        wild, new = "Host *.corp\n  User old\n", "Host *.corp\n  User new\n"
        self.clash("\n".join((A, wild, B, C)), "\n".join((wild, A, B, C)), "\n".join((A, B, C, new)), "*.corp")

    def test_nobody_lands_behind_the_defaults(self):
        def config(*names: str) -> str:
            return "".join({"b": "Host b\n  Port 2\n", "*": "Host *\n  Port 9\n"}.get(n, f"Host {n}\n  User {n}\n") for n in names)
        self.clash(config(*"cbde*"), config(*"cdeb*"), config(*"cb*de") + "\n\nHost t2\n  Port 22\n", "b")

    def test_new_host_and_defaults_that_moved(self):
        def config(*names: str) -> str:
            return "".join(f"Host {n}\n  Port {len(n) + ord(n[0])}\n" for n in names)
        self.clash(config("a", "b", "*"), config("a", "b", "new", "*"), config("a", "*", "b"), "new")

    def test_many_hosts_and_wildcards_stay_quick(self):
        base = "".join(f"Host h{n}\n  Port 1\n" for n in range(1500)) + "".join(f"Host *.d{n}\n  Port 2\n" for n in range(80))
        start = time.process_time()
        self.both(base, base.replace("Host h5\n  Port 1", "Host h5\n  Port 3"), base + "Host z\n",
                  base.replace("Host h5\n  Port 1", "Host h5\n  Port 3") + "Host z\n")
        self.assertLess(time.process_time() - start, 5)

    def test_same_heading_twice(self):
        base = "Host z\n\n#### WEB ####\nHost a\n"
        self.clash(base, base.replace("####\nHost", "####\nHost b\n\nHost"), base.replace("####\nHost", "####\nHost c\n\nHost"),
                   "WEB")

    def over(self, mine: str, theirs: str) -> tuple[str, list[str]]:
        text, lost = m.merge_over(ABC.encode(), mine.encode(), theirs.encode())
        return text.decode(), lost

    def test_mine_wins_only_where_both_changed(self):
        mine, theirs = ABC.replace("Port 2", "Port 20"), ABC.replace("Port 2", "Port 5").replace("Port 3", "User x") + "\nHost d\n"
        self.assertEqual(self.over(mine, theirs), (theirs.replace("Port 5", "Port 20"), ["b"]))
        self.assertEqual(self.over("\n".join((A, C)), theirs),
                         ("\n".join((A, C.replace("Port 3", "User x"), "Host d\n")), ["b"]))

    def test_mine_cant_win_against_a_delete(self):
        with self.assertRaises(m.Clash):
            self.over(ABC.replace("Port 2", "Port 20"), "\n".join((A, C)))

    def test_line_endings_and_odd_bytes(self):
        base = ABC.replace("\n", "\r\n").encode() + b"# \xff\r\n"
        mine, theirs = base.replace(b"Port 1", b"Port 10"), base.replace(b"Port 3", b"Port 30")
        self.assertEqual(m.merge(base, mine, theirs), mine.replace(b"Port 3", b"Port 30"))

    def test_random(self):
        """Edits to separate hosts always both land, in whatever order."""
        def change(t: str, n: int) -> str:
            return "" if n == 0 else t + f"  User u{n}\n"

        def tidy(text: str) -> list[str]:
            return text.replace("# loose", "").split()

        r = random.Random(1)
        for _ in range(1500):
            hosts = [f"Host h{i}\n  Port {i + 1}\n" for i in range(r.randint(2, 7))]
            gap = r.choice(("", "\n", "\n\n", "\n# loose\n\n"))
            i, j = r.sample(range(len(hosts)), 2)
            one, two, all_ = list(hosts), list(hosts), list(hosts)
            x, y = r.randint(0, 3), r.randint(0, 3)
            one[i] = all_[i] = change(hosts[i], x)
            two[j] = change(hosts[j], y)
            all_[j] = two[j]
            got = [m.merge(*(gap.join(filter(None, h)).encode() for h in (hosts, *pair))) for pair in ((one, two), (two, one))]
            self.assertEqual(got[0], got[1])
            # deleting the last two can leave what was between them
            self.assertEqual(tidy(got[0].decode()), tidy("\n".join(all_)))


class LeftoverTests(SaveCase):
    def die(self, text: str = "Host b\n", live: str | None = None) -> m.Store:
        """A session that ended without closing. live is what somebody else wrote to the config since."""
        s = m.Store(self.path)
        s.write(doc(text))
        died(s)
        if live is not None:
            write(self.path, live)
        return s

    def look(self) -> tuple[m.Store, list[m.Leftover], bool]:
        """A new session, and what its leftovers() finds."""
        s = self.store()
        found, busy = s.leftovers()
        self.addCleanup(lambda: [os.close(f.lock) for f in found])
        return s, found, busy

    def everything(self) -> list[str]:
        return sorted(os.listdir(self.dir))

    def test_found_with_its_base(self):
        dead = self.die(live="Host theirs\n")
        _, found, busy = self.look()
        self.assertEqual([(f.path, f.data, f.base) for f in found], [(dead.copy, b"Host b\n", b"Host a\n")])
        self.assertFalse(busy)

    def test_running_one_is_left_alone(self):
        other = self.store()
        other.write(doc("Host b\n"))
        s, found, busy = self.look()
        self.assertEqual((found, busy), ([], True))
        self.assertEqual(read(other.copy), "Host b\n")

    def test_running_one_stays_locked_through_edits_and_saves(self):
        other = self.store()
        for text in ("Host b\n", "Host c\n"):
            other.write(doc(text))
            other.save(doc(text))
            self.assertEqual(self.look()[1:3], ([], True))

    def test_nothing_in_it(self):
        for text, live in (("Host a\n", None), ("Host b\n", "Host b\n"), ("Host a\n", "Host theirs\n")):
            with self.subTest(text=text, live=live):
                self.fresh()
                self.die(text, live)
                s, found, _ = self.look()
                self.assertEqual(found, [])
                s.close()
                self.assertEqual(self.everything(), ["config"])

    def test_saved_then_died(self):
        # it's in the config already, so a change after that isn't ours to take back
        s = m.Store(self.path)
        s.write(doc("Host b\n"))
        os.unlink(s.save(doc("Host b\n")))
        died(s)
        write(self.path, "Host theirs\n")
        s, found, _ = self.look()
        s.close()
        self.assertEqual((found, self.everything()), ([], ["config"]))

    def test_several_newest_first(self):
        for n, text in enumerate(("Host x\n", "Host y\n", "Host z\n")):
            os.utime(self.die(text).copy, (n * 1000, n * 1000))
        self.assertEqual([f.data for f in self.look()[1]], [b"Host z\n", b"Host y\n", b"Host x\n"])

    def test_offered_to_one_window_only(self):
        self.die()
        self.assertEqual(len(self.look()[1]), 1)
        self.assertEqual(self.look()[1:3], ([], True))

    def test_older_version_left_no_base(self):
        write(os.path.join(self.dir, ".config.sshcfg-ab12cd_9"), "Host b\n")
        self.assertEqual([(f.data, f.base) for f in self.look()[1]], [(b"Host b\n", None)])

    def test_planted(self):
        outside = write(os.path.join(self.dir, "x", "evil"), "Host evil\n")
        name = os.path.join(self.dir, ".config.sshcfg-aaaaaaa")
        os.symlink(outside, name + "1")
        os.link(outside, name + "2")
        os.mkfifo(name + "3", 0o600)
        os.mkdir(name + "4", 0o700)
        write(name + "5", "Host evil\n", 0o644)
        write(name + "6", "Host evil\n", 0o620)
        before = self.everything()
        s, found, busy = self.look()
        self.assertEqual((found, busy), ([], False))
        s.close()
        self.assertEqual(self.everything(), before)

    def test_someone_elses(self):
        self.die()
        with mock.patch.object(m.os, "geteuid", return_value=os.geteuid() + 1), \
                mock.patch.object(m.Store, "_owner_in", return_value=os.geteuid() + 1):
            s = m.Store.__new__(m.Store)
            s.__dict__.update(path=self.path, copy="", original=b"", locks=True)
            s.resolve()
            self.assertEqual(s.leftovers()[0], [])

    @no_root
    def test_drive_where_one_user_owns_everything(self):
        """NFS with all_squash. New files of ours there aren't ours either, so that's how to tell."""
        dead = self.die()
        us = os.geteuid()
        with mock.patch.object(m.os, "geteuid", return_value=us + 1):
            self.assertEqual([f.path for f in self.look()[1]], [dead.copy])
        with mock.patch.object(m.os, "geteuid", return_value=0):
            self.assertEqual(m.Store._owner_in(self.dir), -1)

    @no_root
    def test_one_user_owns_everything_in_the_temp_folder(self):
        """Whoever can write there may not be able to write the config."""
        dead = self.die()
        with mock.patch.object(m.os, "geteuid", return_value=os.geteuid() + 1):
            with mock.patch.object(m.tempfile, "gettempdir", return_value=self.dir), self.assertRaises(PermissionError):
                m.Store._open_ours(dead.copy)
            os.chmod(self.dir, 0o1777)
            with self.assertRaises(PermissionError):
                m.Store._open_ours(dead.copy)
            os.chmod(self.dir, 0o700)
            os.close(m.Store._open_ours(dead.copy))

    @no_root
    def test_nor_can_it_be_written_to_by_then(self):
        s = self.store()
        s.write(doc("Host b\n"))
        os.chmod(self.dir, 0o500)
        self.addCleanup(os.chmod, self.dir, 0o700)
        with mock.patch.object(m.os, "geteuid", return_value=os.geteuid() + 1):
            s.write(doc("Host c\n"))
        self.assertEqual(read(s.copy), "Host c\n")

    def test_planted_base_is_ignored(self):
        dead = self.die()
        os.chmod(dead._base(dead.copy), 0o666)
        self.assertIsNone(self.look()[1][0].base)

    @no_root
    def test_says_what_it_cant_open(self):
        dead = self.die()
        os.chmod(dead.copy, 0o644)
        s, found, _ = self.look()
        self.assertEqual((found, s.shut), ([], [(dead.copy, m.OTHERS_HAVE_ACCESS)]))
        os.chmod(dead.copy, 0)
        self.assertEqual(self.look()[0].shut, [(dead.copy, "Permission denied")])
        os.chmod(dead.copy, 0o600)
        os.link(dead.copy, os.path.join(self.dir, "twin"))
        self.assertEqual(self.look()[0].shut, [(dead.copy, m.HAS_ANOTHER_NAME)])
        os.unlink(os.path.join(self.dir, "twin"))
        us = os.geteuid()
        with mock.patch.object(m.os, "geteuid", return_value=us + 1), mock.patch.object(m.Store, "_owner_in", return_value=us + 1):
            s.leftovers()
            # those of the other sessions in here too
            self.assertIn((dead.copy, m.IT_BELONGS_TO.format(owner=m.user_name(us))), s.shut)
            s.shut = []
            s._cant_open(dead.copy, OSError(), True)
            self.assertEqual(s.shut, [], "what others have in the temp folder is their business")
        self.assertEqual(len(self.look()[1]), 1)
        self.assertEqual(s.leftovers(), ([], True))
        self.assertEqual(s.shut, [])

    def test_similar_names(self):
        other = write(os.path.join(self.dir, "config.d"), "Host z\n")
        s = m.Store(other)
        s.write(doc("Host y\n"))
        died(s)
        self.assertEqual(self.look()[1:3], ([], False))

    def test_half_written_files(self):
        old, new, base = (os.path.join(self.dir, n) for n in (
            ".config.sshcfg-aaaaaaaa.tmp", ".config.sshcfg-bbbbbbbb.tmp", ".config.sshcfg.base-cccccccc"))
        for path in (old, new, base):
            write(path, "Host half")
        for path in (old, base):
            os.utime(path, (1, 1))
        s, found, _ = self.look()
        s.close()
        self.assertEqual((found, self.everything()), ([], [".config.sshcfg-bbbbbbbb.tmp", "config"]))

    def test_no_locks_here(self):
        dead = self.die()
        dead.release_lease()
        with mock.patch.object(m.fcntl, "flock", side_effect=OSError(errno.ENOTSUP, "Operation not supported")):
            s, found, busy = self.look()
        self.assertEqual(([f.path for f in found], busy), ([dead.copy], False))

    @no_root
    def test_read_only_folder_uses_the_temp_one(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m.tempfile, "tempdir", tmp):
            other = write(os.path.join(self.dir, "other", "config"), "Host a\n")
            for folder in (self.dir, os.path.dirname(other)):
                os.chmod(folder, 0o500)
                self.addCleanup(os.chmod, folder, 0o700)
            dead = self.die()
            self.assertEqual(os.path.dirname(dead.copy), tmp)
            self.assertEqual([f.data for f in self.look()[1]], [b"Host b\n"])
            s = self.store(other)  # same name, different config
            self.assertEqual(s.leftovers(), ([], False))

    @no_root
    def test_half_written_files_in_the_temp_folder(self):
        """What write() dies over there has the config's tag, or nobody could tell whose it is."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(m.tempfile, "tempdir", tmp):
            os.chmod(self.dir, 0o500)
            self.addCleanup(os.chmod, self.dir, 0o700)
            s = self.store()
            self.assertEqual(os.path.dirname(s.copy), tmp)
            made, real = [], m.tempfile.mkstemp
            with mock.patch.object(m.tempfile, "mkstemp", lambda *args, **kwargs: made.append(real(*args, **kwargs)) or made[-1]):
                s.write(doc("Host b\n"))
                s.rebase(b"Host a\n")
                os.unlink(s._temp(b"for ssh to check", os.path.dirname(s.copy)))
            self.assertEqual(len(made), 3)
            for n, (_, path) in enumerate(made):
                self.assertRegex(path, re.escape(f"{tmp}/.config.sshcfg-{s._tag()}") + r"[a-z0-9_]{8}\.tmp$")
                half = write(path[:-len("12345678.tmp")] + f"half{n}000.tmp", "Host half\n", 0o600)
                os.utime(half, (1, 1))
            fresh = write(f"{tmp}/.config.sshcfg-{s._tag()}fresh000.tmp", "Host half\n", 0o600)
            other = write(f"{tmp}/.config.sshcfg-half0000.tmp", "Host half\n", 0o600)  # of a config that lives here
            os.utime(other, (1, 1))
            m.Store.traces(self.path, {})
            left = sorted(n for n in os.listdir(tmp) if n.endswith(".tmp"))
            self.assertEqual(left, sorted(map(os.path.basename, (fresh, other))))
            half = write(f"{tmp}/.config.sshcfg-{s._tag()}half0000.tmp", "Host half\n", 0o600)
            os.utime(half, (1, 1))
            self.assertEqual(s.leftovers(), ([], False))
            self.assertEqual(sorted(n for n in os.listdir(tmp) if n.endswith(".tmp")), left)

    def test_config_in_the_temp_folder(self):
        """Then its files are next to it, named as anywhere else."""
        with mock.patch.object(m.tempfile, "tempdir", self.dir):
            s = self.store()
            path = s._temp(b"Host half\n", self.dir)
            self.assertRegex(s.copy + " " + path, r"/\.config\.sshcfg-[a-z0-9_]{8} .*/\.config\.sshcfg-[a-z0-9_]{8}\.tmp$")
            os.utime(path, (1, 1))
            self.assertEqual(s.leftovers(), ([], False))
            self.assertFalse(os.path.exists(path))

    def test_folder_went_read_only(self):
        s = self.store()
        os.chmod(self.dir, 0o500)
        self.addCleanup(os.chmod, self.dir, 0o700)
        s.write(doc("Host longer\n"))
        s.write(doc("Host b\n"))
        self.assertEqual(read(s.copy), "Host b\n")

    def test_leave(self):
        for finished, text, kept in ((False, "Host b\n", True), (True, "Host b\n", False), (False, "Host a\n", False)):
            with self.subTest(finished=finished, text=text):
                self.fresh()
                s = m.Store(self.path)
                s.write(doc(text))
                s.finished = finished
                self.assertEqual(s.leave(), kept)
                self.assertEqual(len(self.look()[1]), kept)

    def test_killed_at_any_line_of_an_edit(self):
        """The copy is the old version or the new one, never half of each, and always has its base."""
        seen = set()
        for n in itertools.count(1):
            self.fresh()
            pid = os.fork()
            if not pid:
                import sys
                s, count = m.Store(self.path), 0

                def trace(frame: FrameType, event: str, _arg: Any) -> Any:
                    nonlocal count
                    if event == "line" and frame.f_code.co_filename == m.__file__:
                        count += 1
                        if count == n:
                            os.kill(os.getpid(), signal.SIGKILL)
                    return trace
                sys.settrace(trace)
                s.write(doc("Host b\n"))
                sys.settrace(None)
                os._exit(0)
            status = os.waitpid(pid, 0)[1]
            s, found, busy = self.look()
            self.assertFalse(busy)
            self.assertIn([(f.data, f.base) for f in found], ([], [(b"Host b\n", b"Host a\n")]))
            seen.add(len(found))
            if not status:
                break
        self.assertGreater(n, 10)
        self.assertEqual(seen, {0, 1})


class ScreenTests(EditCase):
    """The real program, killed."""

    def edited(self, value: str = "10.9.9.9", host: str = "web1", text: str = CONFIG) -> Tui:
        """In a form with an unsaved change."""
        t = self.edit(host, text)
        self.pick(t, "Address")
        self.type(t, value)
        t.wait_for("unsaved changes")
        return t

    def kill(self, t: Tui, sig: int = signal.SIGKILL) -> None:
        os.kill(t.pid, sig)
        t.wait_exit()

    def litter(self) -> list[str]:
        """Everything of ours that's still in the ssh folder."""
        return [n for n in os.listdir(self.ssh_dir) if ".sshcfg" in n]

    def quit(self, t: Tui) -> None:
        """Quit without a question, and leave nothing behind."""
        t.send("q")
        self.assertEqual(t.wait_exit(), 0)
        self.assertEqual(self.litter(), [])

    def test_every_way_to_die(self):
        for sig in (signal.SIGKILL, signal.SIGHUP, signal.SIGTERM):
            with self.subTest(sig=sig):
                self.kill(self.edited(), sig)
                self.assertEqual(self.text(), CONFIG)
                t = self.start(None, "Unsaved edits from")
                self.assertIn("Changed: web1", t.redraw())
                t.send("c", "Your unsaved edits are back")
                self.assertIn("unsaved changes", t.redraw())
                t.send("s", "+ HostName 10.9.9.9")
                t.send("n")
                t.send("u", "Undid: bringing back unsaved edits")
                self.assertNotIn("unsaved changes", t.redraw())
                self.quit(t)

    @no_root
    def test_edits_it_cant_open(self):
        """Nobody would know they're there."""
        self.kill(self.edited())
        copy, = [n for n in self.litter() if n.startswith(".config.sshcfg-")]
        os.chmod(os.path.join(self.ssh_dir, copy), 0o644)
        t = self.start(None, "may hold unsaved edits, but sshcfg can't open it: other users have access to it.")
        self.assertIn(copy, t.redraw())
        os.chmod(os.path.join(self.ssh_dir, copy), 0o600)
        t.send("q")
        self.assertEqual(t.wait_exit(), 0)
        self.start(None, "Unsaved edits from")

    def test_terminal_goes_away(self):
        t = self.edited()
        os.close(t.fd)
        t.fd = None
        t.status = os.waitpid(t.pid, 0)[1]
        self.start(None, "Unsaved edits from")

    def test_says_it_kept_them(self):
        t = self.edited()
        self.kill(t, signal.SIGTERM)
        self.assertIn(b"kept your unsaved edits", t.out)

    def test_look_first_and_back(self):
        self.kill(self.edited())
        t = self.start(None, "Unsaved edits from")
        t.send("v", "─ Changes ─")
        screen = t.redraw()
        self.assertIn("- HostName 10.0.0.5", screen)
        self.assertIn("+ HostName 10.9.9.9", screen)
        t.send("b", "Unsaved edits from")
        t.send("\x1b", "asked again next time")
        t.send("q")
        self.assertEqual(t.wait_exit(), 0)
        self.start(None, "Unsaved edits from")

    def test_throw_away(self):
        self.kill(self.edited())
        t = self.start(None, "Unsaved edits from")
        t.send("t", "Throw them away?")
        t.send("k", "Unsaved edits from")
        t.send("t", "Throw them away?")
        t.send("t", "Threw the old edits away")
        self.assertNotIn("unsaved changes", t.redraw())
        self.quit(t)
        self.assertNotIn("Unsaved", self.start(None).redraw())

    def test_discard_leaves_nothing(self):
        t = self.edited()
        t.send("\x03", "Unsaved changes")
        t.send("d")
        self.assertEqual(t.wait_exit(), 0)
        self.assertEqual(self.litter(), [])

    def test_continued_edits_survive_too(self):
        self.kill(self.edited())
        t = self.start(None, "Unsaved edits from")
        t.send("c", "Your unsaved edits are back")
        self.kill(t)
        t = self.start(None, "Unsaved edits from")
        self.assertNotIn("left", t.redraw())

    def test_config_changed_since(self):
        self.kill(self.edited())
        t = self.start(CONFIG.replace("b.example.com", "new.example.com"), "and that stays")
        t.send("c", "Your unsaved edits are back")
        screen = t.redraw()
        self.assertIn("10.9.9.9", screen)
        self.assertIn("new.example.com", screen)

    def test_config_changed_in_the_same_host(self):
        self.kill(self.edited())
        t = self.start(CONFIG.replace("User deploy", "User them"), "also web1. Continuing undoes that")
        t.send("v", "- User them")

    def test_the_rest_of_what_changed_stays(self):
        self.kill(self.edited())
        t = self.start(CONFIG.replace("User deploy", "User them") + "\nHost new\n  Port 7\n", "undoes that, other")
        t.send("c", "are back")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("10.0.0.5", "10.9.9.9") + "\nHost new\n  Port 7\n")

    def test_says_what_goes_if_it_cant(self):
        self.kill(self.edited("10.9.9.9"))
        gone = re.sub(r"Host web1\n(  .*\n)+", "", CONFIG)
        self.assertNotEqual(gone, CONFIG)
        t = self.start(gone + "\nHost new\n  Port 7\n", "Continuing undoes all of it")
        t.wait_for("Added: new")

    def test_several(self):
        one = self.edited()
        self.kill(one)
        two = self.start(None, "Unsaved edits from")
        two.send("n", "Kept them")
        self.pick(two, "bastion", "e")
        self.pick(two, "Address")
        self.type(two, "two.example.com")
        two.wait_for("unsaved changes")
        self.kill(two)
        t = self.start(None, ", 2 left")
        t.send("c", "and that stays")
        t.send("c", "Your unsaved edits are back")
        screen = t.redraw()
        self.assertIn("10.9.9.9", screen)
        self.assertIn("two.example.com", screen)

    def test_rejected_by_ssh(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.wait_for("ssh doesn't accept this")
        self.kill(t)
        t = self.start(None, "Unsaved edits from")
        t.send("c", "ssh doesn't accept this")
        t.send("r", "Unsaved edits from")  # taking that back isn't throwing them away
        t.send("c", "ssh doesn't accept this")
        t.send("a", "1 error, can't save")
        t.send("u", "Undid")
        self.assertNotIn("can't save", t.redraw())

    def test_small_terminal(self):
        self.kill(self.edited())
        t = self.start(CONFIG.replace("User deploy", "User them"), "Unsaved edits from")
        t.resize(10, 60)
        self.assertIn("changed since, also web1", t.redraw())
        self.assertIn("c continue", t.screen())
        self.assertIn("n not now", t.screen())

    def test_two_windows(self):
        one = self.start()
        self.quit_quietly(self.start(None))
        self.edit_in(one)
        two = self.start(None, "Another sshcfg of yours is editing the config on")
        two.send("j", "bastion")
        self.assertNotIn("Another sshcfg", two.redraw())
        self.quit_quietly(two)
        self.assertEqual(len(self.temps()), 1)
        one.send("u", "Undid")
        self.assertEqual(self.temps(), [])

    def edit_in(self, t: Tui) -> None:
        """Change something, back in the list after."""
        self.pick(t, "bastion", "e")
        self.pick(t, "Port")
        self.type(t, "2200")
        t.wait_for("unsaved changes")
        t.send("\x1b", "q quit")

    def quit_quietly(self, t: Tui) -> None:
        t.send("q")
        self.assertEqual(t.wait_exit(), 0)

    def test_load_the_new_version(self):
        t = self.start()
        self.pick(t, "bastion", "")
        write(self.config, "Host first\n\n" + CONFIG.replace("10.0.0.5", "10.7.7.7"))
        t.send("d", "The config changed on disk")
        self.assertNotIn("Delete", t.redraw())
        t.send("l", "Loaded the new version")
        screen = t.redraw()
        self.assertIn("10.7.7.7", screen)
        self.assertIn("> bastion", screen)
        self.assertNotIn("unsaved changes", screen)
        self.assertNotIn("changed on disk", screen)
        t.send("u", "Nothing to undo")
        self.quit(t)

    def test_not_now_asks_once(self):
        t = self.start()
        write(self.config, CONFIG.replace("10.0.0.5", "10.7.7.7"))
        t.send("j", "The config changed on disk")
        t.send("\x1b", "HostName 10.0.0.5 User deploy")
        t.send("jj")
        screen = t.redraw()
        self.assertNotIn("Something else", screen)
        self.assertIn("changed on disk", screen)
        write(self.config, CONFIG.replace("10.0.0.5", "10.8.8.8"))
        t.send("j", "Changed: web1")
        t.send("v", "10.8.8.8")

    def test_new_version_is_broken(self):
        t = self.start()
        write(self.config, CONFIG + "\nHost z\n  Port abc\n")
        t.send("j", "ssh rejects the new version")
        self.assertIn("This is still the old one", t.redraw())

    def test_while_ssh_ran(self):
        t = self.start(FAKE_DO='printf "\\nHost late\\n" >> "$HOME/.ssh/config"')
        t.send("\r", "The config changed on disk")
        t.send("l", "late")

    def test_form_says_it(self):
        t = self.edited()
        write(self.config, CONFIG.replace("b.example.com", "new.example.com"))
        t.send("j", "The config changed on disk since you opened it")
        t.send("\x1b", "so you can have both")
        t.send("k", "Both are in now")
        screen = t.redraw()
        self.assertIn("10.9.9.9", screen)
        self.assertIn("new.example.com", screen)
        t.send("s", "+ HostName 10.9.9.9")
        self.assertNotIn("example.com", t.redraw().split("Save these")[1].split("Enter")[0].replace("b.example", ""))
        t.send("n")
        t.send("u", "Undid: your unsaved edits")
        self.assertNotIn("unsaved changes", t.redraw())
        self.assertIn("new.example.com", t.screen())

    def test_both_changed_one_host(self):
        t = self.edited()
        t.send("\x1b", "q quit")
        write(self.config, CONFIG.replace("User deploy", "User them"))
        t.send("j", "you both changed or added web1")
        self.assertNotIn("keep both", t.redraw())
        t.send("v", "+ User them")
        t.send("b", "c carry on")
        t.send("c")
        t.send("s", "o overwrite")
        self.assertNotIn("keep both", t.redraw())

    def test_keep_both_while_saving(self):
        t = self.edited()
        t.send("\x1b", "q quit")
        write(self.config, CONFIG.replace("b.example.com", "new.example.com"))
        t.send("j", "so you can have both")
        t.send("n")
        t.send("s", "o overwrite")
        t.send("k", "Save these changes?")
        t.send("y", "Saved")
        self.assertIn("10.9.9.9", self.text())
        self.assertIn("new.example.com", self.text())

    def test_typing_a_filter_isnt_interrupted(self):
        t = self.start()
        t.send("/", "Filter:")
        write(self.config, CONFIG.replace("10.0.0.5", "10.7.7.7"))
        t.send("bast", "Filter: bast")
        self.assertNotIn("Something else", t.redraw())
        t.send("\t", "Something else edited it")

    def test_deleted(self):
        t = self.start()
        os.unlink(self.config)
        t.send("j", "Something deleted the config")
        t.send("s", "The config is gone")
        t.send("o", "Save these changes?")
        t.send("y", "Saved")
        self.assertEqual(self.text(), CONFIG)

    def test_two_windows_take_turns(self):
        one, two = self.edited(), self.edit("bastion", None)
        self.save(one)
        self.pick(two, "Port", "")
        two.send("\x1b", "The config changed on disk")
        two.send("l", "Loaded the new version")
        self.assertIn("10.9.9.9", two.redraw())


class CombineTests(AppCase):
    def test_new_commands_need_a_new_yes(self):
        # they agreed to run what was in there, not what somebody adds later
        for edit in (False, True):
            with self.subTest(edit=edit):
                app = self.app(ABC + '\nMatch exec "true"\n')
                app.agreed = True
                marker = os.path.join(self.dir, "marker")
                if edit:
                    self.set(app, "a", "port", "11")
                live = app.store.original + f'\nMatch exec "touch {marker}"\n'.encode()
                write(app.store.path, live)
                if edit:
                    app.combine(live, app.combined(live)[0])
                else:
                    app.load(live)
                self.set(app, "b", "port", "22")
                self.assertIn(b"marker", app.doc.to_bytes())
                self.assertFalse(os.path.exists(marker))
                self.assertFalse(app.checked)

    def test_result_ssh_rejects(self):
        app = self.app(ABC)
        self.set(app, "a", "port", "11")
        with mock.patch.object(m.App, "judge", lambda self, data: (
                [m.Problem(3, "bad")] if b"Port 11" in data and b"Port 33" in data else [], True)):
            both, why = app.combined(ABC.replace("Port 3", "Port 33").encode())
        self.assertIsNone(both)
        self.assertIn("ssh rejects the two together", why)

    def test_undo_keeps_their_change(self):
        app = self.app(ABC)
        self.set(app, "a", "port", "11")
        live = ABC.replace("Port 3", "Port 33").encode()
        app.combine(live, app.combined(live)[0])
        self.assertEqual(len(app.undos), 1)
        app.undo()
        self.assertEqual(app.doc.to_bytes(), live)
        self.assertFalse(app.store.modified(app.doc))


class OtherFeaturesTests(EditCase):
    """Loading replaces every line, so whatever holds on to old ones has to let go."""
    TWO = "Host a\n  Port 1\n\nHost b\n  Port 1\n"

    def outside(self, t: Tui, press: str) -> None:
        """Somebody else adds a host. press answers the question about that."""
        t.wait_for("q quit")
        write(self.config, self.TWO + "\nHost theirs\n  Port 9\n")
        t.send("j", "changed on disk")
        t.send(press)
        t.wait_for("theirs")

    def test_no_redo_past_a_load(self):
        t = self.start(self.TWO)
        t.send("d", "Delete a?")
        t.send("y", "u brings it back")
        t.send("u", "Undid")
        self.outside(t, "l")
        t.send("\x12", "Nothing to redo")
        self.assertIn("theirs", t.redraw())
        self.assertNotIn("unsaved", t.screen())

    def test_marks_and_changes_after_combining(self):
        t = self.start(self.TWO)
        t.send(" ", "1 marked")
        t.send("e", "Esc back")
        self.pick(t, "Port")
        self.type(t, "7")
        t.wait_for("Port 7")
        t.send("\x1b", "q quit")
        self.outside(t, "k")
        self.assertNotIn("marked", t.redraw())
        t.send("h", "Not saved yet")
        self.assertNotIn("theirs", t.redraw())


if __name__ == "__main__":
    unittest.main()
