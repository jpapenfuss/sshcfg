from __future__ import annotations

import os
import re
import stat
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, write

m = load()
OLD, NEW = b"Host a\n", b"Host b\n"


def read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def mode(path: str) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.path = os.path.join(self.dir, "config")

    def store(self, path: str | None = None, token: str = "") -> m.Store:
        """A Store for the config, or for another file. token is as for Store."""
        s = m.Store(path or self.path, token)
        self.addCleanup(s.close)
        return s

    def temps(self) -> list[str]:
        return [n for n in os.listdir(self.dir) if n.startswith(".config.sshcfg-")]

    def test_save(self):
        write(self.path, OLD, 0o644)
        s = self.store()
        backup = s.save(doc("Host b\n"))
        self.assertEqual((read(self.path), read(backup)), (NEW, OLD))
        self.assertRegex(backup, r"/\.config\.bak-\d{8}-\d{6}$")
        self.assertEqual((mode(self.path), mode(backup)), (0o644, 0o600))
        self.assertFalse(s.modified(doc("Host b\n")) or s.changed_on_disk())
        self.assertEqual(len(self.temps()), 1)

    def test_two_saves_in_a_second(self):
        write(self.path, OLD)
        s = self.store()
        with mock.patch.object(m.time, "strftime", return_value="20260101-000000"):
            first, second = s.save(doc("Host b\n")), s.save(doc("Host c\n"))
        self.assertEqual((read(first), read(second)), (OLD, NEW))

    def test_symlink_survives(self):
        real = write(os.path.join(self.dir, "dots", "sshconf"), OLD)
        os.symlink(real, self.path)
        backup = self.store().save(doc("Host b\n"))
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(read(real), NEW)
        self.assertTrue(re.match(re.escape(self.dir) + r"/dots/\.sshconf\.bak-", backup))

    def test_token_taken_where_the_link_goes(self):
        """This copy gets another name, but the session's other files still go by the same token."""
        for name in ("A", "B"):
            write(f"{self.dir}/{name}/config", f"Host {name}\n")
        link = f"{self.dir}/link"
        os.symlink("A/config", link)
        s = self.store(link, "abcd1234")
        self.assertEqual(s.copy, f"{self.dir}/A/.config.sshcfg-abcd1234")
        taken = write(f"{self.dir}/B/.config.sshcfg-abcd1234", "Host theirs\n")
        os.unlink(link)
        os.symlink("B/config", link)
        self.assertTrue(s.follow())
        self.assertRegex(s.copy, re.escape(self.dir) + r"/B/\.config\.sshcfg-(?!abcd1234)[a-z0-9_]{8}$")
        self.assertEqual((read(taken), read(s.copy), s.wanted), (b"Host theirs\n", b"Host A\n", "abcd1234"))

    def test_name_too_long_for_our_files(self):
        path = write(os.path.join(self.dir, "c" * 240), OLD)
        with self.assertRaisesRegex(OSError, "its name is too long for the working copy and the backups sshcfg makes of it"):
            m.Store(path)
        self.assertEqual(os.listdir(self.dir), ["c" * 240])
        self.store(write(os.path.join(self.dir, "c" * 230), OLD)).save(doc("Host b\n"))

    def test_dots_behind_a_linked_folder(self):
        """The kernel, and so ssh -F, goes up from where the link points, not from where it is."""
        write(f"{self.dir}/sub/config", "Host kernel\n")
        write(self.path, "Host text\n")
        os.makedirs(f"{self.dir}/sub/deeper")
        os.symlink("sub/deeper", f"{self.dir}/link")
        given = f"{self.dir}/link/../config"
        self.assertEqual(read(given), b"Host kernel\n")
        s = self.store(given)
        self.assertEqual((s.original, s.path, s.target), (b"Host kernel\n",) + (f"{self.dir}/sub/config",) * 2)
        s.save(doc("Host mine\n"))
        self.assertEqual((read(given), read(self.path)), (b"Host mine\n", b"Host text\n"))
        self.assertEqual(len(s.backups()), 1)
        self.assertEqual(m.Store.places(given), [(f"{self.dir}/sub", "config")])
        self.assertEqual(m.Ways(doc(""), given, "a", None).config, f"{self.dir}/sub/config")

    def test_path_is_tidy(self):
        """Dots, doubled slashes and a relative path come out as abspath() has them, links stay."""
        write(f"{self.dir}/real/config", OLD)
        os.symlink("real", f"{self.dir}/folder")
        for given in ("folder/config", "./folder//config", "folder/./config/", "real/../folder/config", "folder/x/../config"):
            self.assertEqual(m.true_path(f"{self.dir}/{given}"), f"{self.dir}/folder/config", given)
        old = os.getcwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.dir)
        self.assertEqual(m.true_path("folder/../real/config"), f"{self.dir}/real/config")
        self.assertEqual(m.true_path("../" * 50 + "etc"), "/etc")
        self.assertEqual(m.true_path("nothing/here/../yet"), f"{self.dir}/nothing/yet")

    def test_link_that_goes_elsewhere(self):
        for name in ("A", "B"):
            write(f"{self.dir}/{name}/config", f"Host {name}\n")
        link = f"{self.dir}/link"
        os.symlink("A/config", link)
        s = m.Store(link)
        s.write(doc("Host mine\n"))
        self.assertFalse(s.follow())
        os.unlink(link)
        os.symlink("B/config", link)
        self.assertTrue(s.leave())
        self.assertEqual(os.listdir(f"{self.dir}/A"), ["config"])
        again = m.Store(link)
        self.addCleanup(again.close)
        found = again.leftovers()[0]
        self.assertEqual([(o.data, o.base) for o in found], [(b"Host mine\n", b"Host A\n")])
        for old in found:
            again.forget(old)

    def test_root_doesnt_follow_a_link_that_turns_up(self):
        for name in ("A", "B"):
            write(f"{self.dir}/{name}/config", f"Host {name}\n")
        link = f"{self.dir}/link"
        os.symlink("A/config", link)
        s = self.store(link)
        os.unlink(link)
        os.symlink("B/config", link)
        with mock.patch.object(os, "geteuid", return_value=0):
            self.assertFalse(s.follow())
            self.assertRaisesRegex(OSError, "symlink", s.save, doc("Host x\n"))
            self.assertRaisesRegex(OSError, "symlink", m.save_together, s, [(s, doc("Host x\n"))])
            for place in ("B/new", "B/deep/er/new"):  # not there yet
                os.unlink(link)
                os.symlink(place, link)
                for _ in range(2):
                    self.assertRaisesRegex(OSError, "symlink", s.save, doc("Host x\n"))
                    self.assertRaisesRegex(OSError, "symlink", m.save_together, s, [(s, doc("Host x\n"))])
        self.assertEqual((read(f"{self.dir}/B/config"), os.listdir(f"{self.dir}/B")), (b"Host B\n", ["config"]))
        os.unlink(link)
        os.mkdir(f"{self.dir}/folder")
        os.symlink("folder", link)
        self.assertFalse(s.follow())

    def test_fifo_in_its_place(self):
        path = write(f"{self.dir}/c", "Host a\n")
        s = m.Store(path)
        self.addCleanup(s.close)
        os.unlink(path)
        os.mkfifo(path)
        self.assertRaises(OSError, s.live)

    def test_a_folder_in_its_place(self):
        path = write(f"{self.dir}/c", "Host a\n")
        s = self.store(path)
        os.unlink(path)
        os.mkdir(path)
        fd = os.open(self.dir, os.O_RDONLY)
        os.close(fd)
        for _ in range(3):
            self.assertRaises(IsADirectoryError, s.live)
        again = os.open(self.dir, os.O_RDONLY)
        os.close(again)
        self.assertEqual(fd, again)  # nothing stayed open

    def test_link_that_moves_under_a_dialog(self):
        for name in ("A", "B"):
            write(f"{self.dir}/{name}/config", "Host a\n")
        link = f"{self.dir}/link"
        os.symlink("A/config", link)
        s = self.store(link)
        os.unlink(link)
        os.symlink("B/config", link)
        self.assertRaises(m.ChangedOnDisk, s.save, doc("Host b\n"), b"Host a\n")
        self.assertRaises(m.ChangedOnDisk, m.save_together, s, [(s, doc("Host b\n"))], [b"Host a\n"])
        self.assertTrue(s.follow())
        s.save(doc("Host b\n"), b"Host a\n")
        self.assertEqual((read(f"{self.dir}/A/config"), read(f"{self.dir}/B/config")), (b"Host a\n", b"Host b\n"))

    def test_missing_directory(self):
        path = os.path.join(self.dir, "ssh", "config")
        s = self.store(path)
        self.assertEqual(s.load().to_bytes(), b"")
        self.assertFalse(os.path.exists(os.path.dirname(path)))
        self.assertIsNone(s.save(doc("Host b\n")))
        self.assertEqual((read(path), mode(path), mode(os.path.dirname(path))), (NEW, 0o600, 0o700))

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_read_only_directory(self):
        write(self.path, OLD)
        os.chmod(self.dir, 0o500)
        self.addCleanup(os.chmod, self.dir, 0o700)
        s = self.store()
        self.assertEqual(s.load().to_bytes(), OLD)
        with self.assertRaises(OSError):
            s.save(doc("Host b\n"))
        self.assertEqual(read(self.path), OLD)

    def test_changed_on_disk(self):
        write(self.path, OLD)
        s = self.store()
        self.assertFalse(s.changed_on_disk())
        write(self.path, b"Host theirs\n")
        self.assertTrue(s.changed_on_disk())
        self.assertEqual(read(s.save(doc("Host b\n"))), b"Host theirs\n")

    def test_copy_and_close(self):
        write(self.path, OLD)
        s = self.store()
        s.write(doc("Host b\n"))
        self.assertEqual((read(s.copy), read(self.path), mode(s.copy)), (NEW, OLD, 0o600))
        self.assertEqual(len(self.temps()), 1)
        s.close(), s.close()
        self.assertEqual(self.temps(), [])

    def test_copy_went_missing(self):
        """A new one takes its place. Without the folder, it goes to the temp one."""
        elsewhere = tempfile.TemporaryDirectory()
        self.addCleanup(elsewhere.cleanup)
        path = write(os.path.join(elsewhere.name, "config"), OLD)
        s = self.store(path)
        was = s.copy
        os.unlink(was)
        s.write(doc("Host b\n"))
        self.assertEqual((s.copy, read(s.copy), read(s._base(s.copy)), s.behind), (was, NEW, OLD, False))
        elsewhere.cleanup()
        with mock.patch.object(m.tempfile, "tempdir", self.dir):
            s.write(doc("Host c\n"))
        self.assertEqual((os.path.dirname(s.copy), read(s.copy), read(s._base(s.copy))), (self.dir, b"Host c\n", OLD))
        self.assertRegex(os.path.basename(s.copy), rf"^\.config\.sshcfg-{s._tag()}[a-z0-9_]{{8}}$")

    def test_failed_swap_leaves_live_file(self):
        write(self.path, OLD)
        s = self.store()
        with mock.patch.object(m.os, "replace", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OSError):
                s.save(doc("Host b\n"))
        self.assertEqual((read(self.path), len(self.temps())), (OLD, 1))
        self.assertTrue(s.modified(doc("Host b\n")))
        s.save(doc("Host b\n"))
        self.assertEqual(read(self.path), NEW)

    def test_diff(self):
        write(self.path, "Host a\n  User x\n")
        d = self.store().diff(doc("Host a\n  User y\n"))
        self.assertIn("-  User x", d)
        self.assertIn("+  User y", d)


if __name__ == "__main__":
    unittest.main()
