from __future__ import annotations

import os
import re
import tempfile
import time
import unittest

from helpers import Tui, doc, load, write
from test_edit import EditCase

m = load()

WEB3 = "# the old box\nHost web3\n  HostName 10.0.0.3\n  User deploy\n"
OLD = f"Host web1\n  HostName 10.0.0.5\n\n{WEB3}\nHost db\n  Port 2200\n\nHost *\n  Compression yes\n"
NOW = OLD.replace(WEB3 + "\n", "")


def put_back(now: str, old: str, name: str) -> str:
    """The file after bringing one host back from old."""
    now, old = doc(now), doc(old)
    m.put_back(now, old, next(b.index for b in old.blocks() if name in b.patterns))
    return now.to_bytes().decode()


class WordsTests(unittest.TestCase):
    def test_what_changed(self):
        for old, new, want in (
                (OLD, OLD, "nothing"),
                (OLD, NOW, "removed web3"),
                (NOW, OLD, "added web3"),
                (OLD, NOW.replace("2200", "22"), "removed web3; changed db"),
                (OLD, OLD.replace("yes", "no"), "changed Defaults"),
                (OLD, "User x\n" + OLD, "changed top of file"),
                (OLD, OLD.replace("Host web1", "Host web1 web"), "added web; changed web1"),
                (OLD, OLD.replace("\n\n", "\n\n\n", 1), "only spacing or comments"),
                (OLD, OLD.replace("\n", "\r\n"), "only spacing or comments"),
                ("Host a\n\nHost b\n", "Host b\n\nHost a\n", "only the order"),
                ("Host a\nHost b\nHost c\nHost d\n", "", "removed a, b and 2 more")):
            with self.subTest(want):
                self.assertEqual(m.what_changed(doc(old), doc(new))[0], want)

    def test_finds_names_the_text_leaves_out(self):
        self.assertIn("d", m.what_changed(doc("Host a\nHost b\nHost c\nHost d\n"), doc(""))[1])

    def test_diff_names_the_host(self):
        self.assertEqual(m.changes(doc(NOW), doc(OLD.replace("2200", "22"))),
                         ["+" + ln for ln in WEB3.splitlines()] + ["+", " Host db", "-  Port 2200", "+  Port 22"])
        self.assertEqual(m.changes(doc(OLD), doc(OLD)), [])

    def test_diff_names_the_host_below_a_changed_comment(self):
        """The Port line used to read as Host a's, or as nobody's."""
        old = "Host a\n  User x\n  Port 1\n\nHost b\n  # jump box\n  User y\n  Port 2\n"
        new = old.replace("User x", "User xx").replace("jump box", "bastion").replace("Port 2", "Port 22")
        b = [" Host b", "-  # jump box", "+  # bastion", "-  Port 2", "+  Port 22"]
        self.assertEqual(m.changes(doc(old), doc(new)), [" Host a", "-  User x", "+  User xx"] + b)
        self.assertEqual(m.changes(doc(old), doc(new.replace("User xx", "User x"))), b)

    def test_diff_names_the_host_once(self):
        old = "Host a\n  User x\n\n  Port 1\n  Compression yes\n\n# about b\n\nHost b\n"
        self.assertEqual(m.changes(doc(old), doc(old.replace("x\n\n", "x\n").replace("yes", "no"))),
                         [" Host a", "-", "-  Compression yes", "+  Compression no"])
        # between two hosts it's nobody's
        self.assertEqual(m.changes(doc(old), doc(old.replace("about b", "b"))), ["-# about b", "+# b"])
        self.assertEqual(m.changes(doc(old), doc(old.replace("Host b", "Host c"))), ["-Host b", "+Host c"])
        gone = old.replace("yes\n\n# about b\n\nHost b\n", "no\n")
        self.assertEqual(m.changes(doc(old), doc(gone)),
                         [" Host a", "-  Compression yes", "-", "-# about b", "-", "-Host b", "+  Compression no"])

    def test_diff_of_thousands_of_changes(self):
        """The screen that confirms a restore took seconds to come up."""
        text = "".join(f"Host h{n}\n  HostName h{n}.x\n  User a\n\n" for n in range(4000))
        start = time.process_time()
        said = m.changes(doc(text), doc(text.replace("User a", "User b")))
        self.assertLess(time.process_time() - start, 2)
        self.assertEqual(said[:6], [" Host h0", "-  User a", "+  User b", " Host h1", "-  User a", "+  User b"])
        self.assertEqual(len(said), 12000)

    def test_age(self):
        for seconds, want in ((-999, "future"), (5, "now"), (150, "2 min"), (3600, "1 hour"), (7300, "2 hours"),
                              (3 * 86400, "3 days"), (20 * 86400, "2 weeks"), (100 * 86400, "3 months"),
                              (800 * 86400, "2 years")):
            self.assertEqual(m.age(seconds), want)


class PutBackTests(unittest.TestCase):
    def test_every_host_goes_back_where_it_was(self):
        text = "# my config\n\nUser top\n\n" + OLD
        for name in ("web1", "web3", "db", "*"):
            with self.subTest(name):
                d = doc(text)
                m.delete_block(d, next(b for b in d.blocks() if name in b.patterns))
                self.assertNotEqual(d.to_bytes().decode(), text)
                self.assertEqual(put_back(d.to_bytes().decode(), text, name).rstrip("\n"), text.rstrip("\n"))

    def test_changed_host_leaves_the_rest_alone(self):
        now = OLD.replace("10.0.0.3", "9.9.9.9").replace("2200", "22")
        self.assertEqual(put_back(now, OLD, "web3"), OLD.replace("2200", "22"))

    def test_goes_above_a_newer_wildcard_that_would_win(self):
        now = "Host web*\n  User new\n\n" + NOW
        self.assertTrue(put_back(now, OLD, "web3").startswith(WEB3 + "\nHost web*\n"))

    def test_stays_below_a_wildcard_it_was_below(self):
        old = "Host w*\n  User u\n\nHost web3\n  Port 1\n"
        self.assertEqual(put_back("Host w*\n  User u\n", old, "web3"), old)

    def test_shared_keys_that_are_gone_come_first_again(self):
        old = "Host pi web\n  IdentityFile shared\n\nHost web\n  Port 5\n\nHost pi\n  # note\n  IdentityFile own\n"
        now = doc("Host web\n  Port 5\n")
        m.put_back(now, doc(old), next(b.index for b in doc(old).blocks() if b.patterns == ["pi"]))
        self.assertEqual(now.to_bytes().decode(), "Host web\n  Port 5\n\nHost pi\n  # note\n  IdentityFile shared\n  IdentityFile own\n")

    def test_alias_went_to_another_block(self):
        self.assertEqual(put_back("Host a new\n  Port 9\n", "Host a b\n  Port 1\n", "a"),
                         "Host a b\n  Port 1\n\nHost new\n  Port 9\n")
        self.assertEqual(put_back("Host a\n  Port 9\n\nHost b\n  Port 8\n", "Host a b\n  Port 1\n", "a"),
                         "Host a b\n  Port 1\n")

    def test_same_name_twice(self):
        old = "Host a\n  Port 1\n\nHost a\n  User x\n"
        now = doc("Host a\n  User x\n")
        self.assertEqual([(i, gone) for i, _, gone in m.lost_hosts(doc(old), now)], [(1, False)])
        self.assertEqual(put_back("Host a\n  User x\n", old, "a"), old)

    def test_first_host_of_a_group_leaves_the_heading_alone(self):
        tight = "#### PROD ####\nHost a\n  Port 1\n\nHost b\n\n#### LAB ####\n# note\nHost c\n  Port 3\n\nHost d\n"
        for text in (tight, tight.replace("####\nHost", "####\n\nHost").replace("####\n#", "####\n\n#")):
            for name in "abcd":
                with self.subTest(name, text=text):
                    d = doc(text)
                    m.delete_block(d, next(b for b in d.blocks() if name in b.patterns))
                    self.assertEqual(put_back(d.to_bytes().decode(), text, name).rstrip("\n"), text.rstrip("\n"))

    def test_group_got_another_name(self):
        old = "#### LAB ####\nHost c\n  Port 3\n\nHost d\n"
        now = old.replace("LAB", "TEST")
        self.assertEqual(put_back(now.replace("Port 3", "Port 4"), old, "c"), now)
        self.assertEqual(m.what_changed(doc(old), doc(now))[0], "only spacing or comments")
        self.assertEqual(m.lost_hosts(doc(old), doc(now)), [])

    def delete(self, text: str, name: str) -> str:
        """The file after deleting a host the way the UI does, so it leaves shared settings too."""
        d = doc(text)
        m.follow_names(d, [], lambda: m.delete_block(d, next(b for b in d.blocks() if b.patterns == [name])), {name: []})
        return d.to_bytes().decode()

    def test_gets_its_shared_settings_back(self):
        own = "Host a\n  Port 1\n\nHost b\n  Port 2\n\nHost c\n  Port 3\n\n"
        old = own + "Host a b c\n  User deploy\n\nHost *\n  Compression yes\n"
        for name in "abc":
            with self.subTest(name):
                now = self.delete(old, name)
                self.assertNotIn("a b c", now)
                self.assertEqual(put_back(now, old, name), old)
        # what they share is something else by now, that's on purpose
        now = self.delete(old, "c").replace("deploy", "admin")
        self.assertEqual(put_back(now, old, "c"), old.replace("deploy", "admin"))

    def test_shared_settings_that_are_gone_go_in_the_host(self):
        old = "Host a\n  Port 1\n\nHost b\n  Port 2\n\nHost a b\n  User deploy\n  Port 9\n"
        now = self.delete(old, "b")
        self.assertEqual(now, "Host a\n  Port 1\n  User deploy\n\n")
        self.assertEqual(put_back(now, old, "b"), now + "Host b\n  Port 2\n  User deploy\n")

    def test_shared_settings_that_are_still_there_stay_shared(self):
        """It got a copy of them in its own block as well."""
        for old in ("Host a b\n  User deploy\n\nHost a\n  Port 1\n\nHost b\n  Port 2\n",
                    "Host a\n  Port 1\n\nHost b\n  Port 2\n\nHost a b\n  User deploy\n"):
            for name in "ab":
                with self.subTest(name, old=old):
                    d, own = doc(old), next(b for b in doc(old).blocks() if b.patterns == [name])
                    m.delete_block(d, d.blocks()[own.index])
                    self.assertEqual([h[:2] for h in m.lost_hosts(doc(old), d)], [(own.index, name)])
                    m.put_back(d, doc(old), own.index)
                    self.assertEqual(d.to_bytes().decode().rstrip("\n"), old.rstrip("\n"))

    def test_line_endings_and_missing_newline(self):
        self.assertEqual(put_back("Host a\r\n  Port 1", "Host a\n  Port 1\n\nHost b\n  Port 2", "b"),
                         "Host a\r\n  Port 1\r\n\r\nHost b\r\n  Port 2\r\n")


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.path = write(os.path.join(self.dir, "config"), NOW)

    def store(self, path: str | None = None) -> m.Store:
        """A Store for the config, or for another file."""
        s = m.Store(path or self.path)
        self.addCleanup(s.close)
        return s

    def add(self, name: str, text: str = "x", mtime: float | None = None, where: str | None = None) -> str:
        """Write a file next to the config, or in the folder where. Returns its path."""
        path = write(os.path.join(where or self.dir, name), text)
        if mtime:
            os.utime(path, (mtime, mtime))
        return path

    def names(self, store: m.Store | None = None) -> list[str]:
        """The backups it finds, newest first."""
        return [b.name for b in (store or self.store()).backups()]

    def test_only_exact_names_and_regular_files(self):
        good = ".config.bak-20261224-133000"
        self.add(good)
        for name in ("config.bak-20261224-133000", good + "~", good + ".txt", good + "-", good + "-x", good + "\n",
                     ".config2.bak-20261224-133000", ".config.bak-2026122-133000", ".config.bak-20261399-133000",
                     ".config.sshcfg-abc", "x" + good, ".config.bak-\u0662\u0660261224-133000"):
            self.add(name)
        os.symlink(self.path, os.path.join(self.dir, ".config.bak-20261224-133001"))
        os.mkdir(os.path.join(self.dir, ".config.bak-20261224-133002"))
        os.mkfifo(os.path.join(self.dir, ".config.bak-20261224-133003"))
        self.assertEqual(self.names(), [good])

    def test_newest_first(self):
        base = ".config.bak-20261224-133000"
        for name in (base, ".config.bak-20251224-133000", base + "-2", base + "-10", ".config.bak-20261224-133001"):
            self.add(name, mtime=1)  # one close to the date in the name could count instead
        self.assertEqual(self.names(), [".config.bak-20261224-133001", base + "-10", base + "-2", base,
                                        ".config.bak-20251224-133000"])

    def test_clocks_going_back(self):
        old = os.environ.get("TZ")

        def restore() -> None:
            os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
            time.tzset()
        self.addCleanup(restore)
        os.environ["TZ"] = "CET-1CEST,M3.5.0,M10.5.0/3"
        time.tzset()
        # 02:50 summer time comes before 02:10 winter time that night
        first = 1792889400  # 2026-10-25 00:50 UTC
        self.add(".config.bak-20261025-025000", mtime=first)
        self.add(".config.bak-20261025-021000", mtime=first + 1200)
        self.assertEqual(self.names(), [".config.bak-20261025-021000", ".config.bak-20261025-025000"])

    def test_a_copy_with_a_new_mtime_keeps_its_date(self):
        self.add(".config.bak-20200101-120000", mtime=time.time())
        self.add(".config.bak-20210101-120000", mtime=1e9)
        self.assertEqual(self.names(), [".config.bak-20210101-120000", ".config.bak-20200101-120000"])

    def test_beside_the_target_of_a_link(self):
        real = write(os.path.join(self.dir, "dots", "sshconf"), OLD)
        link = os.path.join(self.dir, "link")
        os.symlink(real, link)
        self.add(".link.bak-20261224-133000")
        s = self.store(link)
        backup = s.save(doc(NOW))
        self.assertEqual(self.names(s), [os.path.basename(backup), ".link.bak-20261224-133000"])  # from before it was a link
        self.assertEqual(s.read_backup(s.backups()[0]), OLD.encode())

    def test_looks_again_before_deleting(self):
        name = ".config.bak-20261224-133000"
        s = self.store()
        for swap in ("link", "other", "gone"):
            path = self.add(name)
            backup = s.backups()[0]
            os.unlink(path)
            if swap == "link":
                os.symlink(self.path, path)
            elif swap == "other":
                self.add(name, "something else")
            with self.subTest(swap):
                with self.assertRaises(OSError):
                    s.drop_backup(backup)
                with self.assertRaises(OSError):
                    s.read_backup(backup)
                self.assertEqual(os.path.lexists(path), swap != "gone")
            if swap != "gone":
                os.unlink(path)
        with open(self.path) as f:
            self.assertEqual(f.read(), NOW)

    def test_deletes(self):
        self.add(".config.bak-20261224-133000")
        s = self.store()
        s.drop_backup(s.backups()[0])
        self.assertEqual(self.names(s), [])

    def test_huge(self):
        self.add(".config.bak-20261224-133000", "#" * (m.HUGE + 1))
        s = self.store()
        with self.assertRaisesRegex(OSError, "too big"):
            s.read_backup(s.backups()[0])


class ScreenTests(EditCase):
    def backup(self, stamp: str, text: str | bytes) -> str:
        """Add a backup. stamp is the time in its name."""
        return write(os.path.join(self.ssh_dir, ".config.bak-" + stamp), text)

    def open(self, text: str = NOW, **env: str) -> Tui:
        """On the backups screen."""
        t = self.start(text, **env)
        t.send("b", "What changed next")
        return t

    def three(self) -> None:
        """Three backups, each different from the next."""
        self.backup("20260101-100000", OLD.replace("2200", "1"))
        self.backup("20260201-100000", OLD)
        self.backup("20260301-100000", NOW)

    def test_none_yet(self):
        t = self.start(NOW)
        t.send("b", "No backups yet")
        t.wait_for("Q quit")

    def test_list_and_diff(self):
        self.three()
        t = self.open()
        lines = [ln for ln in t.redraw() and t.lines() if "2026-0" in ln]
        self.assertRegex(lines[0], r"> 2026-03-01 10:00 .* nothing$")
        self.assertRegex(lines[1], r"  2026-02-01 10:00 .* removed web3$")
        self.assertRegex(lines[2], r"  2026-01-01 10:00 .* changed db$")
        self.assertIn("Same as what you have now", t.screen())
        t.send("j", "+Host web3")
        t.send("j", "- Port 2200")
        t.send("\x1b", "Q quit")
        self.assertNotIn("unsaved", t.redraw())

    def test_diff_counts_unsaved_edits(self):
        self.backup("20260301-100000", NOW)
        t = self.start(NOW)
        self.pick(t, "db", "dy")
        t.wait_for("Deleted db")
        t.send("b", "+Host db")

    def test_restore_is_one_edit(self):
        self.three()
        t = self.start(NOW)
        self.pick(t, "db", "b")
        t.wait_for("What changed next")
        t.send("j\r", "Go back to 2026-02-01 10:00?")
        t.send("y", "Restored 2026-02-01 10:00")
        self.assertIn("> db", t.redraw())
        self.assertIn("web3", t.screen())
        self.assertEqual((self.text(), len(self.backups())), (NOW, 3))
        t.send("u", "Undid: restoring 2026-02-01 10:00")
        self.assertIn("> db", t.redraw())
        self.assertNotIn("web3", t.screen())
        self.assertNotIn("unsaved", t.screen())
        t.send("bj\ry", "Restored")
        self.save(t)
        self.assertEqual((self.text(), len(self.backups())), (OLD, 4))

    def test_undo_brings_back_unsaved_edits(self):
        self.backup("20260301-100000", OLD)
        t = self.start(NOW)
        self.pick(t, "db", "dy")
        t.wait_for("Deleted db")
        t.send("b\ry", "Restored")
        self.assertIn("db", t.redraw())
        t.send("u", "Undid: restoring")
        self.assertNotIn(" db ", t.redraw())
        t.send("u", "Undid: deleting db")

    def test_one_host(self):
        self.backup("20260301-100000", OLD.replace("2200", "1"))
        t = self.open()
        t.send("h", "Bring back which host?")
        self.assertRegex(t.redraw(), r"web3 +not there now.*db +different now")
        self.assertNotIn("web1 ", t.screen().split("which host?")[1].split("Enter")[0])
        t.send("\r", "Bring back web3?")
        t.send("y", "web3 is back")
        self.assertIn("> web3", t.redraw())
        self.save(t)
        self.assertEqual(self.text(), OLD)

    def test_the_host_this_backup_is_about_comes_first(self):
        self.backup("20260201-100000", OLD)
        self.backup("20260301-100000", NOW)
        t = self.open("Host db\n  Port 2200\n")
        t.send("jh", "Bring back which host?")
        self.assertRegex(t.redraw(), r"> \( \) web3 .*web1 ")

    def test_a_host_that_is_gone_comes_before_one_that_is_different(self):
        self.backup("20260201-100000", OLD)
        self.backup("20260301-100000", OLD.replace("2200", "22"))  # so db is what the older one is about
        t = self.open(OLD.replace("Host web1\n  HostName 10.0.0.5\n\n", "").replace("2200", "9"))
        t.send("jh", "Bring back which host?")
        self.assertRegex(t.redraw(), r"> \( \) web1 +not there now(.|\n)*db +different now")

    def test_one_host_gets_something_else_from_the_defaults(self):
        old = OLD.replace("  User deploy\n", "").replace("  Compression", "  User ops\n  Compression")
        self.backup("20260301-100000", old)
        t = self.open(NOW)
        t.send("h\ry", "web3 is back")
        self.assertIn("User was different then", t.redraw())

    def test_looking_through_many_says_so(self):
        for n in range(60):
            self.backup(f"202501{n // 24 + 1:02}-{n % 24:02}0000", NOW + f"\nHost h{n}\n")
        t = self.open()
        t.send("/h7\r", "Filter: h7")
        self.assertIn(b"Looking through 60 backups", t.out)

    def test_one_host_whose_jump_is_gone_too(self):
        self.backup("20260301-100000", NOW + "\nHost far\n  ProxyJump gate\n\nHost gate\n")
        t = self.open()
        t.send("h\ry", "far is back")
        self.assertIn("No host called gate", t.redraw())

    def test_nothing_to_bring_back(self):
        self.backup("20260301-100000", NOW)
        t = self.open()
        t.send("h", "Every host in it is the same as now")
        t.send("\r", "Nothing to restore")

    def test_rejected_backup(self):
        self.backup("20260301-100000", NOW.replace("Port 2200", "Prot 2200"))
        t = self.open()
        t.send("\r", "ssh rejects this")
        t.wait_for("prot")
        t.send("n", "What changed next")
        self.assertNotIn("unsaved", t.redraw())
        t.send("\ry", "1 error")  # they've seen what's wrong, so it doesn't ask twice
        self.assertIn("Fix what ssh rejects", t.redraw())

    def test_rejected_for_one_host_only(self):
        self.backup("20260301-100000", NOW.replace("10.0.0.5", "%z"))
        t = self.open()
        t.send("\r", "ssh rejects this")
        t.send("y", "1 error")

    def test_delete_one(self):
        self.three()
        t = self.open()
        t.send("jd", "Delete which?")
        t.send("\r", "Delete this backup?")
        t.send("n", "What changed next")
        self.assertEqual(len(self.backups()), 3)
        t.send("d\ry", "Deleted 1 backup, 2 left")
        self.assertEqual(sorted(self.backups()), [".config.bak-20260101-100000", ".config.bak-20260301-100000"])

    def test_keep_the_newest(self):
        self.three()
        t = self.open()
        t.send("dj\r", "Keep how many")
        t.send("\x150\r", "1 or more")
        t.send("\x159\r", "only 3 backups")
        t.send("dj\r\x151\r", "Delete 2 backups?")
        self.assertRegex(t.redraw(), "2026-02-01 10:00.*2026-01-01 10:00")
        # another sshcfg saves right now, it isn't on the list
        self.backup("20260401-100000", OLD)
        t.send("y", "Deleted 2 backups, 2 left")
        self.assertEqual(sorted(self.backups()), [".config.bak-20260301-100000", ".config.bak-20260401-100000"])

    def test_delete_the_last_one(self):
        self.backup("20260301-100000", NOW)
        t = self.open()
        t.send("d", "Delete this backup?")
        t.send("y", "Deleted 1 backup, none left")
        t.wait_for("Q quit")

    def test_new_one_from_elsewhere_keeps_the_place(self):
        self.three()
        t = self.open()
        t.send("j", "+Host web3")
        self.backup("20260401-100000", "Host zz\n")
        self.assertRegex(t.redraw(), r"2026-04-01.*> 2026-02-01")

    def test_unreadable_huge_and_odd_bytes(self):
        os.chmod(self.backup("20260301-100000", OLD), 0)
        self.backup("20260201-100000", "#" * (m.HUGE + 1))
        self.backup("20260101-100000", NOW.encode() + b"# \xff\x1b[31m\n")
        t = self.open()
        t.wait_for("Can't read it: Permission denied")
        t.send("\rh", "Can't read it: Permission denied")
        t.send("j", "too big")
        t.send("j", "+# ?")
        t.send("\ry", "Restored")
        self.save(t)
        with open(self.config, "rb") as f:
            self.assertEqual(f.read(), NOW.encode() + b"# \xff\x1b[31m\n")

    def test_vanished(self):
        path = self.backup("20260301-100000", OLD)
        self.backup("20260201-100000", OLD)
        t = self.open()
        os.unlink(path)
        t.send("\r", "changed or went away")
        self.assertNotIn("2026-03-01", t.redraw())

    def test_find(self):
        self.three()
        t = self.open()
        t.send("/", "Find changes to which host?")
        t.send("web3\r", "Filter: web3")
        self.assertEqual(re.findall(r"2026-\d\d-\d\d", t.redraw()), ["2026-02-01"])
        t.send("/\x15nope\r", "Nothing matches")
        t.send("\rhd")
        t.send("\x1b", "2026-01-01")
        t.send("\x1b", "Q quit")

    def test_hundreds_on_a_small_screen(self):
        for n in range(300):
            self.backup(f"2025{n // 28 + 1:02}{n % 28 + 1:02}-100000", NOW + f"\nHost h{n}\n")
        t = self.start(NOW)
        t.resize(10, 60)
        t.send("b", "removed h299")
        t.send("\x06" * 100)
        self.assertRegex(t.redraw(), r"> 2025-01-01 10:00 +\d+ (months|years) +removed h0; added h1")
        t.send("\r", "Go back to")
        self.assertIn("Y restore", t.redraw())
