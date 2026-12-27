"""Small things that go wrong in daily use, and lists typed in one go."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, since, write
from test_edit import EditCase
from test_failed import read

m = load()


class TypedListTests(EditCase):
    def test_several_at_once(self):
        for option, text, wrong in (("CanonicalDomains", "example.com corp.example.com", "example.com -x"),
                                    ("LogVerbose", "kex.c:*:1, packet.c:*:2", "")):
            with self.subTest(option):
                t = self.edit("a", "Host a\n  Port 5\n")
                t.send("\x1b[F")
                self.pick(t, "Add an option...")
                t.wait_for("Enter choose")
                t.send(option + "\r", "Enter accept")
                if wrong:
                    self.type(t, wrong)
                    t.wait_for("A domain starts with a letter")
                self.type(t, text)
                t.wait_for("Add...")
                t.send("\x1b", "Esc back")
                self.save(t)
                self.assertIn(f"{option} " + (", ".join(text.split(", ")).replace(", ", ",")), self.text())

    def test_apart(self):
        w = m.WIDGETS
        self.assertEqual(m.entries_in(w["logverbose"], "a, b c"), ["a", "b", "c"])
        self.assertEqual(m.entries_in(w["canonicaldomains"], "a,b c"), ["a,b", "c"])
        self.assertEqual(m.entries_in(w["globalknownhostsfile"], "/a b"), ["/a b"])

    def test_none_and_the_like(self):
        for key, text in (("knownhostscommand", "none"), ("forwardx11timeout", "none"), ("obscurekeystroketiming", "false")):
            self.assertTrue(m.means(m.WIDGETS[key], text))

    def test_a_variable_with_braces(self):
        self.assertTrue(m.check_value("SendEnv", "${EDITOR}").endswith(": EDITOR"))

    def test_a_changed_entry_stays_one(self):
        t = self.edit("a", "Host a\n  SetEnv A=1\n")
        self.pick(t, "Set variables")
        t.wait_for("Add...")
        t.send("\r", "Enter accept")
        self.type(t, "A=1 B=2")
        t.wait_for("Kept as one")


class KeyTests(EditCase):
    def keys(self) -> None:
        """Three to pick from."""
        for name in ("id_aaa", "id_kate", "id_web"):
            write(f"{self.ssh_dir}/{name}", "-----BEGIN OPENSSH PRIVATE KEY-----\n")

    def test_typing_a_name_goes_to_it(self):
        for name in ("id_web", "kate"):
            t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
            self.keys()
            self.pick(t, "Private keys")
            t.wait_for("New key...")
            t.send(name, f"Private keys: {name}")
            t.send("\r", "Only offer the chosen")
            t.send("n", "Esc back")
            self.assertIn(name, next(ln for ln in t.lines() if "Private keys" in ln))

    def test_no_such_key_is_no_other_key(self):
        t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
        self.keys()
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        t.send("zzz", "> Enter a path...")
        t.send("\x1b", "Private keys")
        self.assertNotIn("zzz", t.redraw())

    def test_says_which_ones_stay(self):
        self.keys()
        t = self.edit("a", "Host a\n  Port 5\nHost *\n  IdentityFile ~/.ssh/id_aaa\n", HOME=self.home)
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        t.send("id_web\r", "ssh goes on offering id_aaa from Defaults as well.")

    def test_a_path_in_quotes(self):
        t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        self.pick(t, "Enter a path...")
        t.wait_for("Enter accept")
        self.type(t, '"~/.ssh/my key"')
        t.wait_for("[*] ~/.ssh/my key")
        t.send("\r")
        t.send("n") if "Only offer" in t.redraw() else None
        self.save(t)
        self.assertIn('IdentityFile "~/.ssh/my key"', self.text())


class SaysTests(unittest.TestCase):
    def test_a_socket_file_is_no_proxy(self):
        out = m._read_g("dynamicforward /tmp/a\ndynamicforward 1080\nlocalforward /tmp/a /run/b\n")
        self.assertEqual(out["dynamicforward"], ["1080"])
        self.assertNotIn("dynamicforward", m._read_g("dynamicforward 2375\nlocalforward 2375 /run/b\n"))
        self.assertIn("dynamicforward", m._read_g("dynamicforward 2375\nlocalforward 2376 [db]:1\n"))

    def test_what_the_system_sets(self):
        with tempfile.TemporaryDirectory() as d:
            path = write(d + "/ssh_config", "Host *\n  HashKnownHosts yes\n  SendEnv LANG\nMatch user x\n  Compression yes\n")
            app = m.App.__new__(m.App)
            app.config_arg = None
            with mock.patch.object(m, "system_config", lambda: path):
                got = app.system_wide("web")
                self.assertEqual(got["hashknownhosts"], f"yes from {path}")
                self.assertNotIn("compression", got)
                app.config_arg, app.behind = "x", {}
                self.assertEqual(app.system_wide("web"), {})

    def test_a_variable_nobody_set(self):
        f = read("debug1: Connecting to a [1.1.1.1] port 22.\nvdollar_percent_expand: env var ${NOPE} has no value\ninvalid environment variable expansion\n")
        title, _, tries = m.advise(f, lambda key: "", "")
        self.assertEqual((f.kind, f.said), ("variable", "vdollar_percent_expand: env var ${NOPE} has no value"))
        self.assertIn("isn't set", title)

    def test_git_servers(self):
        f = read("debug1: Authenticating to github.com:22 as 'git'\ndebug1: Offering public key: /k ED25519 SHA256:x explicit\n"
                 "git@github.com: Permission denied (publickey).\n")
        said = " ".join(t.help for t in m.advise(f, lambda key: "", "")[2])
        self.assertIn("your account's settings", said)
        self.assertNotIn("ubuntu", said)

    def test_flat_enough_to_read_back(self):
        got = {"obscurekeystroketiming": ["80"], "escapechar": ["\\^B"], "remotecommand": ["date +%s"], "xauthlocation": ["/a b/x"]}
        with mock.patch.object(m, "fills_setenv", lambda: True):
            out = m.way_flat(m.Way(), {**got, "setenv": ["A=5%"]}, {}, [], None)
        self.assertEqual(out[1::2], ["ObscureKeystrokeTiming=interval:80", "EscapeChar=^B", "RemoteCommand=date +%%s",
                                     'XAuthLocation="/a b/x"', "SetEnv=A=5%%"])


class RightAlreadyTests(EditCase):
    """Nothing was wrong with these, but nothing would have noticed either."""

    def test_pasted_commands_that_log_in_nowhere(self):
        for text in ("ssh -G web", "ssh -Q cipher"):
            with self.assertRaisesRegex(ValueError, "doesn't log in anywhere"):
                m.read_command(text)
        with self.assertRaisesRegex(ValueError, "quote in it that never closes"):
            m.read_command('ssh "u@h')

    def test_a_web_address_as_alias(self):
        self.assertIn("web address", m.alias_error("https://web1"))

    def test_nothing_moved_yet(self):
        t = self.start("Host a\nHost b\n")
        t.send("m", "a")
        t.send("u", "Nothing has moved yet.")

    def test_both_ends_of_a_boxed_title(self):
        d = doc("#### work ####\nHost a\n#### end of work ####\n")
        m.rename_group(d, 0, "home")
        self.assertEqual(d.to_bytes(), b"#### home ####\nHost a\n#### end of home ####\n")


class NamedAsIsTests(EditCase):
    @since(9, 6)
    def test_the_choices_of_ipqos(self):
        t = self.edit("a", "Host a\n  IPQoS ef\n")
        self.pick(t, "IPQoS")
        t.wait_for("IPQoS for shells")
        t.send("\r", "ef for everything")
        self.assertNotIn("not in this ssh", t.screen())


if __name__ == "__main__":
    unittest.main()
