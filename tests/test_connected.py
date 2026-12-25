"""Where the features about keys, failures, groups and notes lead to each other."""
from __future__ import annotations

import os
import stat
import unittest
from typing import Any

from helpers import doc, load, write
from test_focus import ListCase
from test_install import HOSTS, InstallCase

m = load()


class KeyScreenTests(InstallCase):
    def test_install_from_the_keys_screen(self):
        self.copier()
        t = self.begin()
        t.send("K", "> Keys")
        t.send("y", "Install id_work on")
        t.send("\r", "Install a key on")
        self.assertIn("id_work.pub", t.redraw())

    def test_new_key_from_the_keys_screen(self):
        t = self.begin()
        t.send("K", "> Keys")
        t.send("n", "File name for the new key")

    def test_both_are_in_the_help(self):
        t = self.begin()
        t.send("K", "> Keys")
        t.send("?", "Help")
        keys = [b.keys for b in m.KEYS if b.screen == "keys"]
        self.assertTrue({"N", "Y"} <= set(keys))


class AdviceTests(unittest.TestCase):
    def advice(self, *methods: str, **more: Any) -> list[m.Try]:
        """What to try when the server only takes these methods. more goes to Failure."""
        f = m.Failure("denied", "web1", "web1", user="deploy", methods=methods, **more)
        return m.advise(f, lambda key: "", "")[2]

    def test_offers_to_install_the_key_if_a_password_works(self):
        rows = self.advice("publickey", "password", offered=("/k/id_work",))
        self.assertEqual([t.label for t in rows if t.install], ["Install your key"])

    def test_not_without_a_password(self):
        self.assertFalse(any(t.install for t in self.advice("publickey", offered=("/k/id_work",))))


class HeadingTests(unittest.TestCase):
    def test_label_follows_a_rename(self):
        d = doc("#### web1 ####\nHost web1\n  Port 1\n")
        m.set_patterns(d, d.blocks()[1], ["web2"])
        self.assertEqual(d.to_bytes().decode(), "#### web2 ####\nHost web2\n  Port 1\n")
        self.assertEqual(m.group_titles(d), [])

    def test_label_stays_if_the_name_does(self):
        d = doc("#### web1 ####\nHost web1\n")
        m.set_patterns(d, d.blocks()[1], ["web1", "w"])
        self.assertIn("#### web1 ####", d.to_bytes().decode())

    def test_group_stays_on_a_rename(self):
        d = doc("#### PROD ####\nHost web1\n")
        m.set_patterns(d, d.blocks()[1], ["web2"])
        self.assertIn("#### PROD ####", d.to_bytes().decode())

    def test_comment_above_a_group_is_nobodys_note(self):
        d = doc("# ask Sam about these\n#### PROD ####\nHost web1\n")
        self.assertEqual(m.get_note(d, d.blocks()[1]), [])
        m.set_note(d, d.blocks()[1], "mine")
        self.assertEqual(d.to_bytes().decode(), "# ask Sam about these\n#### PROD ####\n# mine\nHost web1\n")

    def test_comment_above_a_label_still_is(self):
        d = doc("# billing\n#### web1 ####\nHost web1\n")
        self.assertEqual(m.get_note(d, d.blocks()[1]), ["billing"])


class MarkTests(ListCase):
    def test_alias_twice_on_its_line(self):
        t = self.start("Host a b b\n  Port 1\n\nHost c\n")
        t.send("j ", "1 marked")
        t.send("ke", "> a b b")
        t.send("k" * 40 + "\r", "Enter accept")
        t.send("\x15a z\r", "> a z")
        self.assertNotIn("didn't work", t.redraw())


class OwnKeyTests(InstallCase):
    @unittest.skipIf(os.geteuid() == 0, "root can read everything")
    def test_own_key_without_permission(self):
        os.chmod(self.key, 0)
        self.addCleanup(os.chmod, self.key, stat.S_IRUSR | stat.S_IWUSR)
        found = m._key_trouble(self.key)
        self.assertIn("chmod 600", " ".join(map(str, found)))


if __name__ == "__main__":
    unittest.main()
