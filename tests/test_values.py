"""What we say about a value, and what this ssh makes of it."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, since, write
from test_edit import EditCase

m = load()
NEW = not getattr(since(9, 0)(lambda: 0), "__unittest_skip__", False)


def refusal() -> str:
    """What this ssh says about RefuseConnection x."""
    return subprocess.run(["ssh", "-G", "-F", "/dev/null", "-o", "RefuseConnection=x", "h"], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True).stderr


class NamesNobodyCanLookUp(unittest.TestCase):
    """A config is fine even if a name in it can't be resolved right now."""

    def setUp(self):
        # a slow nameserver would take longer than we wait for ssh
        quick = mock.patch.dict(os.environ, RES_OPTIONS="timeout:1 attempts:1")
        quick.start()
        self.addCleanup(quick.stop)

    def problems(self, text: str) -> list[str]:
        """What check_config() has against it."""
        with tempfile.TemporaryDirectory() as d:
            path = write(os.path.join(d, "config"), text)
            return [p.text for p in m.check_config(path, doc(text))]

    @since(8, 8)
    def test_cname_rules_for_everybody(self):
        self.assertEqual(self.problems("Host a\n  HostName nas.home.invalid\n  User %%x\nHost *\n  CanonicalizeHostname yes\n"
                                       "  CanonicalDomains example.invalid\n"
                                       "  CanonicalizePermittedCNAMEs *.a.invalid:*.b.invalid\n"), [])

    def test_no_fallback(self):
        self.assertEqual(self.problems("Host a\n  HostName nas.home.invalid\nHost *\n  CanonicalizeHostname yes\n"
                                       "  CanonicalDomains example.invalid\n  CanonicalizeFallbackLocal no\n"), [])

    def test_what_only_counts_after_dns_is_still_checked(self):
        text = ("Host a\n  HostName localhost\nHost *\n  CanonicalizeHostname yes\n  CanonicalDomains example.invalid\n"
                "Match canonical host a\n  ControlPath %z\n")
        with tempfile.TemporaryDirectory() as d:
            path = write(os.path.join(d, "config"), text)
            run = subprocess.run(["ssh", "-G", "-F", path, "a"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual("%z" in run.stderr, any("%z" in p for p in self.problems(text)))

    def test_a_bad_value_still_counts(self):
        self.assertNotEqual(self.problems("Host *\n  CanonicalizeHostname maybe\n"), [])


class PathTests(unittest.TestCase):
    def said(self, key: str, text: str) -> str:
        """The line below the prompt."""
        try:
            return str(m.means(m.WIDGETS[key], text))
        except ValueError as e:
            return str(e)

    def test_only_promise_what_ssh_fills_in(self):
        self.assertIn("takes the path from that variable", self.said("securitykeyprovider", "$MYSK"))
        self.assertIn("without braces", self.said("securitykeyprovider", "${MYSK}"))
        for key in ("globalknownhostsfile", "pkcs11provider", "xauthlocation"):
            for text in ("%d/x", "${HOME}/x", "/x/$Y"):
                self.assertIn("% or $ here", self.said(key, text), key)
        self.assertIn("fills this in", self.said("certificatefile", "%d/x-cert.pub"))
        self.assertIn("with braces", self.said("certificatefile", "/$X/x-cert.pub"))


class SpellingTests(unittest.TestCase):
    """Ours should say no when ssh does, and only then."""

    def test_agrees_with_ssh(self):
        for key, text in (("escapechar", "NONE"), ("escapechar", "none"), ("escapechar", "\u00e9"),
                          ("obscurekeystroketiming", "INTERVAL:80"), ("rekeylimit", "DEFAULT NONE"),
                          ("rekeylimit", "default none"), ("rekeylimit", "1T"), ("rekeylimit", "99999999999G"),
                          ("tunneldevice", "2147483647"), ("tunneldevice", "2147483645"), ("canonicaldomains", "-x"),
                          ("canonicaldomains", "x.com"), ("permitremoteopen", "a:http"), ("permitremoteopen", "a:nope!"),
                          ("forwardx11timeout", "NONE"), ("obscurekeystroketiming", "Yes"), ("obscurekeystroketiming", "yes"),
                          ("obscurekeystroketiming", "FALSE"), ("obscurekeystroketiming", "false"),
                          ("obscurekeystroketiming", "Interval:80"), ("rekeylimit", "9223372036854775808"),
                          ("rekeylimit", "9223372036854775807"), ("rekeylimit", "8388608T"), ("canonicaldomains", "NONE")):
            if text == "a:nope!" and not NEW:
                continue  # 8.9 takes that, and forwards nothing
            with self.subTest(key=key, text=text):
                run = subprocess.run(["ssh", "-G", "-F", "/dev/null", "-o", f"{key}={text}", "127.0.0.1"],
                                     stdin=subprocess.DEVNULL, capture_output=True, text=True)
                if "Bad configuration option" in run.stderr:
                    continue
                try:
                    m.means(m.WIDGETS[key], text)
                    ours = True
                except ValueError:
                    ours = False
                self.assertEqual(ours, run.returncode == 0, run.stderr)

    def test_typos_ssh_says_nothing_about(self):
        for key, bad, good in (("PreferredAuthentications", "pubkey", "publickey,password"),
                               ("PreferredAuthentications", "PublicKey", "keyboard-interactive"),
                               ("ControlPath", "$HOME/.ssh/cm-%C", "${HOME}/.ssh/cm-%C"),
                               ("UserKnownHostsFile", "$HOME/kh", "~/.ssh/kh"),
                               ("PreferredAuthentications", "gssapi", "publickey,gssapi"),
                               ("ControlPath", "$TMP/cm-%C", "/tmp/cm-$USER-%C"),
                               ("SendEnv", "LANG,LC_ALL", "LC_*"), ("SendEnv", "$LANG", "-LANG"),
                               ("SetEnv", "export FOO=1", "FOO=a,b")):
            with self.subTest(bad):
                self.assertTrue(m.check_value(key, bad))
                self.assertIsNone(m.check_value(key, good))
        self.assertIn("calls it publickey", m.check_value("PreferredAuthentications", "pubkey"))

    def test_a_command_cant_start_with_equals(self):
        # ssh would leave it out, and say nothing
        for key in ("ProxyCommand", "RemoteCommand", "LocalCommand", "KnownHostsCommand", "ProxyJump"):
            self.assertEqual(m.check_value(key, "=ls"), "can't start with =, because ssh would leave that out", key)
            self.assertIsNone(m.check_value(key, "ls =x"), key)
        self.assertIsNone(m.check_value("VersionAddendum", "=x"))

    def test_equals_in_front_of_a_command(self):
        for key, value in (("ProxyCommand", "echo hi"), ("RemoteCommand", "tmux"), ("ProxyJump", "j")):
            with tempfile.NamedTemporaryFile("w") as f:
                f.write(f"{key} = ={value}\n")
                f.flush()
                run = subprocess.run(["ssh", "-G", "-F", f.name, "127.0.0.1"], stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True)
            said = [ln.partition(" ")[2] for ln in run.stdout.splitlines() if ln.startswith(key.lower() + " ")]
            self.assertEqual([m.parse_line(f"{key} = ={value}").value], said, key)

    def test_capitals_ssh_refuses_get_a_reason(self):
        for text in ("Yes", "FALSE", "Interval:80"):
            with self.assertRaisesRegex(ValueError, f"ssh only takes this in lowercase: {text.lower()}$"):
                m.means(m.WIDGETS["obscurekeystroketiming"], text)

    def test_none_in_capitals_is_no_escape_character(self):
        with self.assertRaisesRegex(ValueError, "ssh only takes this in lowercase: none$"):
            m.means(m.WIDGETS["escapechar"], "NONE")

    def test_none_in_capitals_is_no_domain(self):
        self.assertEqual(m.means(m.WIDGETS["canonicaldomains"], "NONE"), m.means(m.WIDGETS["canonicaldomains"], "none"))

    def test_a_domain_only_newer_ssh_takes(self):
        m.means(m.WIDGETS["canonicaldomains"], "_x.com")  # an old one says no by itself

    def test_the_right_name_for_it(self):
        self.assertIn("calls it gssapi-with-mic", m.check_value("PreferredAuthentications", "gssapi"))

    def test_version_addendum_has_no_comments(self):
        d = doc("Host a\n  VersionAddendum foo # q\n")
        self.assertEqual(m.get_values(d.blocks()[1], "versionaddendum"), ["foo # q"])


class FormTests(EditCase):
    def test_none_gives_way(self):
        t = self.edit("a", "Host a\n  CanonicalDomains none\n")
        self.pick(t, "CanonicalDomains")
        t.wait_for("no domains, the default")
        t.send("j\r")
        self.type(t, "example.com")
        t.wait_for("web1.example.com")
        t.send("\x1b", "Esc back")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  CanonicalDomains example.com\n")

    def test_none_gives_way_to_a_known_hosts_file(self):
        t = self.edit("a", "Host a\n  UserKnownHostsFile none\n")
        self.pick(t, "Known hosts files")
        t.wait_for("Add...")
        t.send("j\r")
        self.type(t, "~/.ssh/kh2")
        t.wait_for("kh2")
        t.send("\x1b", "Esc back")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  UserKnownHostsFile ~/.ssh/kh2\n")

    @unittest.skipUnless("Bad configuration option" not in refusal(), "no RefuseConnection")
    def test_refused_on_purpose(self):
        t = self.start('Host a\n  RefuseConnection "moved to web2"\n')
        self.pick(t, "a", "v")
        t.wait_for("RefuseConnection stops it: moved to web2")
