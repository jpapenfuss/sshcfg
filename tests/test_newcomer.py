"""Someone who only knows ssh user@ip."""
from __future__ import annotations

import os
import unittest

from helpers import Tui, load, write
from test_edit import EditCase

m = load()
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\n"


class AddressTests(unittest.TestCase):
    def test_login_with_a_port_flag(self):
        for given, want in (("ssh -p 2222 deploy@h", ("deploy", "h", "2222")),
                            ("ssh deploy@h -p2222", ("deploy", "h", "2222")),
                            ("ssh -p 22 h", ("", "h", "22")),
                            ("10.0.0.5 -p 22", ("", "10.0.0.5", "22"))):
            got = m.read_command(given).options
            self.assertEqual(tuple(got.get(k, [""])[0] for k in ("user", "hostname", "port")), want)
        for odd in ("-p 22", "h-p 22"):
            self.assertIsNone(m.read_command(odd), odd)
        for odd in ("ssh -p 22 h:23", "ssh -p 22 -p 23 h", "ssh -p x h"):
            with self.assertRaises(ValueError, msg=odd):
                m.read_command(odd)

    def test_web_address(self):
        self.assertIn("https://", m.check_value("HostName", "https://h.example.com/"))
        self.assertIsNone(m.check_value("HostName", "h.example.com"))


class WordingTests(EditCase):
    def test_errors_name_the_row(self):
        t = self.edit("web1")
        self.pick(t, "Address")
        self.type(t, "a b")
        t.wait_for("Address can't contain spaces")

    def test_new_host_says_what_an_alias_is_without_room_for_help(self):
        t = self.start("")
        t.resize(10, 60)
        t.send("a", "a short name you make up")

    def test_wildcard_alias(self):
        t = self.start("")
        t.send("a", "New host")
        self.type(t, "web*")
        t.wait_for("alias can't contain * or ?")

    def test_find_key_lands_on_the_key_row(self):
        t = self.edit("bastion")
        t.send("/key", "> Private keys")


class KeyTests(EditCase):
    def open(self) -> Tui:
        """In the key picker of a host that has nothing set."""
        t = self.edit("a", "Host a\n")
        self.pick(t, "Private keys")
        t.wait_for("Enter a path...")
        return t

    def test_no_keys(self):
        t = self.open()
        t.wait_for("No private keys in ~/.ssh")
        self.assertIn("ssh-keygen", t.redraw())

    def test_no_message_with_keys(self):
        write(os.path.join(self.ssh_dir, "id_a"), KEY)
        self.assertNotIn("No private keys", self.open().redraw())

    def test_no_message_when_one_is_set(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/k\n")
        self.pick(t, "Private keys")
        t.wait_for("Enter a path...")
        self.assertNotIn("No private keys", t.redraw())

    def test_public_half_says_what_to_do(self):
        t = self.open()
        self.pick(t, "Enter a path")
        self.type(t, "~/k.pub")
        t.wait_for("Space unticks it, then enter ~/k instead")

    def test_only_these_says_which_to_pick(self):
        write(os.path.join(self.ssh_dir, "id_a"), KEY)
        t = self.open()
        t.resize(10, 60)
        t.send("\r", "unsure pick only these")
        self.assertNotIn(" of ", t.redraw())  # all of it fits


if __name__ == "__main__":
    unittest.main()
