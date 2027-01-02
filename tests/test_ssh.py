from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from typing import Any
from unittest import mock

from helpers import doc, fake_ssh, load, write

m = load()


class SshTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def write(self, text: str | bytes) -> str:
        return write(os.path.join(self.dir, "c"), text)

    def fake_ssh(self, script: str) -> Any:
        """A patch that puts an ssh running script first in PATH."""
        fake_ssh(os.path.join(self.dir, "bin"), script)
        return mock.patch.dict(os.environ, PATH=os.path.join(self.dir, "bin") + ":/bin:/usr/bin")

    def test_problems(self):
        for text, alias, line in (("Host b\n  Prot 1\n", "a", 2), ("Host b\n  Port x\n", "a", 2),
                                  ("Host a\n  HostName %z\n", "a", None)):
            p = m.validate(self.write(text), alias)
            self.assertTrue(p)
            self.assertEqual(p[0].line, line)
            self.assertFalse([x for x in p if "terminating" in x.text])

    def test_valid(self):
        self.assertEqual(m.validate(self.write("Host a\n  User x\n"), "a"), [])

    def test_problem_in_included_file_names_it(self):
        inc = write(os.path.join(self.dir, "inc"), "Prot 1\n")
        p = m.validate(self.write(f"Include {inc}\n"), None)
        self.assertIsNone(p[0].line)
        self.assertIn(inc, p[0].text)

    def test_silent_failure_is_still_a_failure(self):
        with self.fake_ssh("exit 3\n"):
            self.assertIn("3", m.validate("c", None)[0].text)

    def test_timeout_is_not_a_verdict(self):
        with self.fake_ssh("exec sleep 5\n"), mock.patch.object(m, "SSH_TIMEOUT", 0.2):
            with self.assertRaises(m.NotChecked):
                m.validate("c", None)

    def test_no_ssh(self):
        with mock.patch.dict(os.environ, PATH=self.dir), self.assertRaisesRegex(m.NotChecked, "ssh not found"):
            m.validate(self.write(""), None)

    def test_a_crash_is_not_a_verdict(self):
        with self.fake_ssh("kill -9 $$\n"), self.assertRaisesRegex(m.NotChecked, "crashed, with signal 9"):
            m.validate("c", None)

    def test_check_config(self):
        def check(text: str) -> list[m.Problem]:
            return m.check_config(self.write(text), doc(text))
        self.assertEqual(check(""), [])
        self.assertEqual(check("Host a\n  HostName %h.x\nHost b\n"), [])
        self.assertTrue(check("Host b\nHost a\n  HostName %z\n"))
        self.assertEqual(check("Host a\n  Prot 1\n")[0].line, 2)
        # in a wildcard, or in another file
        self.assertTrue(check("Host web1\n  User x\nHost web*\n  HostName %z\n"))
        self.assertTrue(check("Host web*\n  HostName %z\n"))
        inc = write(os.path.join(self.dir, "inc"), "Host x\n  HostName %z\n")
        self.assertTrue(check(f"Include {inc}\n"))
        for odd in ("web*,db*", "-x*", "web?.{a}", '"foo bar*"'):  # nobody can connect to those, but ssh doesn't mind
            self.assertEqual(check(f"Host {odd}\n  ControlPath ~/.ssh/%C\n"), [], odd)
        # the hosts that have their own never get to the wildcard's line, so ask one that does
        own = "".join(f"Host {n}.x\n  HostName 1.1.1.1\n" for n in "abc")
        wild = "Host *.x\n  HostName %z.example.com\n"
        self.assertEqual(m.token_hosts([doc(own + "Host d.x\n  User me\n" + wild)]), ["d.x", "a.x", "b.x"])
        self.assertTrue(check(own + "Host d.x\n  User me\n" + wild))
        self.assertEqual(m.token_hosts([doc(own + wild)]), ["a.x", "b.x", "c.x", "x.x"])
        self.assertTrue(check(own + wild))
        both = "Host *.x\n  HostName %h.example.com\n  ControlPath ~/%z\n"
        self.assertEqual(m.token_hosts([doc(own + "Host d.x\n  ControlPath none\n" + both)]), ["a.x", "b.x", "c.x", "d.x"])
        self.assertEqual(m.token_hosts([doc(own + "Host !a.x *.x\n  HostName %z\n")]), ["b.x", "c.x", "x.x"])
        many = "".join(f"Host web{n}\n" for n in range(500))
        self.assertEqual(len(m.token_hosts([doc(many + "Host web*\n  HostName %h.x\nHost *\n  ControlPath %C\n")])), 3)

    def test_tokens_in_a_wildcard_that_nobody_matches(self):
        # two settings with a % and only a made-up name to ask about. It used to crash on starting
        wild = "Host *.example.com\n  ControlPath ~/%h\n  ProxyCommand nc %h %p\n"
        for text in (wild, "Host web1\n" + wild, "Host db.example.com\n  ControlPath none\n" + wild):
            with self.subTest(text):
                names = m.token_hosts([doc(text)])
                self.assertTrue(names and all(n.endswith(".example.com") for n in names), names)
                self.assertEqual(m.check_config(write(os.path.join(self.dir, "c"), text), doc(text)), [])

    def test_unsupported(self):
        fake = m.FIELD["port"]._replace(key="nonsense", name="Nonsense")
        self.assertEqual(m.unsupported([m.FIELD["port"], m.FIELD["identityfile"], fake]), {"nonsense"})

    def test_address_that_a_shell_would_run(self):
        """ssh -G takes these, and %h in a ProxyCommand goes through a shell."""
        for bad in ("a;id", "a$(id)", "a|id", "a`id`", "a&id", "a>x", "a'b", 'a"b', "a\\"):
            self.assertIn("can't contain", m.check_value("HostName", bad), bad)
        for good in ("%h.example.com", "10.0.0.5", "fe80::1%en0", "web_1.example.com", "a%%b"):
            self.assertIsNone(m.check_value("HostName", good), good)

    def test_check_value(self):
        for key, value in (("hostname", "a b"), ("hostname", "-x"), ("user", "-x"), ("user", "a -b"),
                           ("remotecommand", "a\nb")):
            self.assertTrue(m.check_value(key, value), (key, value))
        for key, value in (("hostname", "10.0.0.1"), ("remotecommand", "ls -l"), ("user", ""), ("user", "John Smith"), ("user", "svc$"), ("connecttimeout", "2m")):
            self.assertIsNone(m.check_value(key, value))

    def test_command(self):
        self.assertEqual(m.ssh_command("a", None), ["ssh", "--", "a"])
        self.assertEqual(m.ssh_command("a", "/c"), ["ssh", "-F", "/c", "--", "a"])

    def test_awkward_key_path_survives(self):
        d = doc("Host a\n")
        m.set_values(d, d.blocks()[1], "identityfile", ["/tmp/clé perso"])
        path = self.write(d.to_bytes())
        out = subprocess.run(["ssh", "-T", "-G", "-F", path, "--", "a"], capture_output=True).stdout.decode()
        self.assertIn("\nidentityfile /tmp/clé perso\n", out)
        with open(path, "rb") as f:
            again = m.Document.from_bytes(f.read())
        self.assertEqual(m.get_values(again.blocks()[1], "identityfile"), ["/tmp/clé perso"])


if __name__ == "__main__":
    unittest.main()
