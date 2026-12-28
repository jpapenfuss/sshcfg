import getpass
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, write

m = load()


class KeyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.path = os.path.join(self.dir, "work")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.path], check=True)

    def test_finds_only_private_keys(self):
        write(os.path.join(self.dir, "config"), "Host a\n")
        write(os.path.join(self.dir, "binary"), b"\xff\xfe\x00")
        os.mkdir(os.path.join(self.dir, "sub"))
        os.mkfifo(os.path.join(self.dir, "fifo"))
        keys = m.find_keys(self.dir)
        self.assertEqual([k.name for k in keys], ["work"])
        self.assertEqual(keys[0].path, self.path)
        self.assertIn("ED25519", keys[0].info)
        self.assertIn("SHA256:", keys[0].info)

    def test_other_key_formats(self):
        os.remove(self.path)
        for kind in ("", "RSA ", "ENCRYPTED "):
            write(self.path, f"-----BEGIN {kind}PRIVATE KEY-----\nx\n")
            self.assertEqual(len(m.find_keys(self.dir)), 1, kind)

    def test_no_public_half(self):
        before = [k.info for k in m.find_keys(self.dir)]
        os.remove(self.path + ".pub")
        self.assertEqual([k.info for k in m.find_keys(self.dir)], before)  # the key has it inside
        self.assertIn("SHA256:", before[0])

    def test_no_directory(self):
        self.assertEqual(m.find_keys(self.dir + "/nope"), [])

    def test_tilde(self):
        with mock.patch.dict(os.environ, HOME="/h/me"):
            self.assertEqual(m.tilde("/h/me/.ssh/k"), "~/.ssh/k")
            self.assertEqual(m.tilde("/h/meow/k"), "/h/meow/k")
            self.assertEqual(m.tilde("/opt/k"), "/opt/k")

    def test_key_missing(self):
        with mock.patch.dict(os.environ, HOME=self.dir):
            for value, want in (("~/nope", True), ("~/work", False), ("~/.ssh/%r", False),
                                ("${X}/k", False), ("none", False)):
                self.assertEqual(m.key_missing(value), want, value)

    def test_known_users(self):
        d = doc("Host a\n  User z\nHost b\n  User b\nHost c\n  User z\n")
        inc = m.Source("x", doc("User inc\n"), True)
        self.assertEqual(m.known_users(d, [inc]), ["z", "b", "inc", getpass.getuser()])
        mine = doc(f"User {getpass.getuser()}\nHost a\n  User q\n")
        self.assertEqual(m.known_users(mine, []), [getpass.getuser(), "q"])


if __name__ == "__main__":
    unittest.main()
