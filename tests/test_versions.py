"""What different OpenSSH versions say, recorded from the real ones. ssh_said.json has it by version."""
from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
from unittest import mock

from helpers import load

m = load()
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ssh_said.json")) as f:
    SAID = json.load(f)


def number(version: str) -> tuple[int, ...]:
    """To compare them."""
    return tuple(map(int, version.split(".")))


class ConfigTests(unittest.TestCase):
    def judge(self, version: str, name: str) -> list[tuple[int | None, str]]:
        """The lines and texts sshcfg gets out of it."""
        code, err = SAID[version]["configs"][name]
        with mock.patch.object(m, "_ssh_g", lambda *a, **k: subprocess.CompletedProcess([], code, "", err)):
            return [(p.line, p.text) for p in m._judge("/d/c", "a", None)]

    def test_the_line_and_the_reason(self):
        for version in SAID:
            old = number(version) < (8, 4)
            for name, want in {
                    "fine": [], "unknown option": [(2, "Bad configuration option: bogus")],
                    "bad number": [(2, "Bad number." if version == "7.6" else "Bad port 'x'.")],
                    "bad choice": [(2, 'unsupported option "maybe".')],
                    "loop": [],  # P has that, and only this one host is out of reach
                    "bad include": [(None, "/d/inc: line 2: Bad configuration option: bogus")]}.items():
                with self.subTest(version, name=name):
                    self.assertEqual(self.judge(version, name), want)
            with self.subTest(version):
                self.assertEqual([n for n, _ in self.judge(version, "two bad lines")], [2, 3])
                self.assertEqual([n for n, _ in self.judge(version, "no value")], [2])
                self.assertEqual([n for n, _ in self.judge(version, "quote")], [2])
                (line, text), = self.judge(version, "unknown token")
                self.assertRegex(text, "unknown key %z$")
                self.assertEqual([t for _, t in self.judge(version, "variable")],
                                 [] if old else ["vdollar_percent_expand: env var ${NOPE_X} has no value"])

    def test_match_exec_is_a_question_not_an_error(self):
        for version in SAID:
            with self.subTest(version), self.assertRaises(m.NotChecked) as caught:
                self.judge(version, "match exec")
            self.assertIn(m.NEEDS_CONSENT, str(caught.exception))


class LoginTests(unittest.TestCase):
    def test_what_went_wrong(self):
        for version in SAID:
            wants = {"works": "works", "denied": "denied", "locked": "denied", "unknown": "unknown", "changed": "changed",
                     "refused": "refused", "algorithms": "algorithms", "token": "token",
                     "variable": "works" if number(version) < (8, 4) else "variable"}
            for name, kind in wants.items():
                with self.subTest(version, name=name):
                    f = m.read_failure(SAID[version]["logins"][name], "a", "/d/c")
                    self.assertEqual(f.kind, kind)
                    self.assertTrue(all(m.advise(f, lambda key: "", "")[:2]))

    def test_the_details(self):
        for version in SAID:
            said = SAID[version]["logins"]
            with self.subTest(version):
                self.assertEqual(m.read_failure(said["denied"], "a", "/d/c").offered, ("/d/bad",))
                self.assertEqual(m.read_failure(said["locked"], "a", "/d/c").locked, ("/d/locked",))
                self.assertEqual(m.read_failure(said["changed"], "a", "/d/c").known, ("/d/wrong", 1, "[127.0.0.1]:2222"))
                f = m.read_failure(said["algorithms"], "a", "/d/c")
                self.assertEqual(f.option, "KexAlgorithms")
                self.assertIn("curve25519-sha256", f.offer)
                self.assertEqual(m.read_failure(said["refused"], "a", "/d/c").port, "2223")

    def test_a_host_certificate_and_an_old_server(self):
        """With less to say, the login comes closer to the certificate's line than its name could have written."""
        plan = m.TestPlan({"user": ["claude"], "hostname": ["web1"], "port": ["22"]}, [], "web1", 10)
        for version in SAID:
            log = re.sub(r"^debug1: kex_input_ext_info: \S+ \(unrecognised\)\n", "", SAID[version]["logins"]["works"], flags=re.M)
            log = re.sub("server-sig-algs=<[^>]*>", "server-sig-algs=<ssh-ed25519,ssh-rsa,rsa-sha2-256,rsa-sha2-512,ssh-dss,"
                         "ecdsa-sha2-nistp256,ecdsa-sha2-nistp384,ecdsa-sha2-nistp521>", log)
            key = re.search(r"^debug1: Server host key: (\S+) (\S+)$", log, re.M)
            assert key
            cert = f'debug1: Server host certificate: {key[1]}-cert-v01@openssh.com {key[2]}, serial 0 ID "web1" CA ' \
                f"ssh-ed25519 {key[2]} valid forever"
            log = log.replace(key[0], cert).replace("'[127.0.0.1]:2222' is known and matches the ED25519 host key",
                                                    "'web1' is known and matches the ED25519-CERT host certificate")
            with self.subTest(version):
                self.assertIn("host certificate.\n", log)
                self.assertTrue(m.probe_arrived(log))
                self.assertEqual(m.read_failure(log, "web1", "/d/c").kind, "works")
                self.assertEqual(m.judge_test(log, "", plan).kind, "works")
                # and at every look before ssh is done, once it said the next thing
                stop = log.index("debug1: Entering interactive session.\n") + 38
                for end in (n.end() for n in re.finditer("\n", log) if n.end() >= stop):
                    self.assertTrue(m.logged_in(log[:end]), log[stop:end])
                self.assertFalse(m.logged_in(log[:log.index("Authenticated to ")]))

    def test_fingerprints_can_be_md5(self):
        """FingerprintHash md5 is theirs to set, and the tries read the same log."""
        plan = m.TestPlan({"user": ["claude"], "hostname": ["127.0.0.1"], "port": ["2222"]}, [], "a", 10)
        for version in SAID:
            log, n = re.subn(r"SHA256:[\w+/]{43}", "MD5:6f:4e:2b:5d:0a:11:22:33:44:55:66:77:88:99:aa:bb",
                             SAID[version]["logins"]["locked"])
            with self.subTest(version):
                self.assertTrue(n)
                f = m.read_failure(log, "a", "/d/c")
                self.assertEqual((f.locked, f.offered), (("/d/locked",), ("/d/locked",)))
                self.assertEqual(m._keys_said(log, "Offering"), ["/d/locked"])
                self.assertEqual(m.judge_test(log, "", plan)[:2], m.judge_test(SAID[version]["logins"]["locked"], "", plan)[:2])


if __name__ == "__main__":
    unittest.main()
