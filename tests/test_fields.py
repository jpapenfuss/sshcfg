from __future__ import annotations

import os
import subprocess
import tempfile
import textwrap
import unittest
from typing import Iterable

from helpers import doc, load, since
from test_edit import EditCase

m = load()


class EditTests(unittest.TestCase):
    def edit(self, text: str, key: str, values: list[str], want: str) -> None:
        """Set an option of the first host and compare the whole file."""
        d = doc(text)
        m.set_values(d, d.blocks()[1], key, values)
        self.assertEqual(d.to_bytes().decode(), want)

    def test_change_keeps_style(self):
        self.edit("Host a\n\tuser=x # me\n", "user", ["y"], "Host a\n\tuser=y # me\n")

    def test_add_goes_after_last_option(self):
        self.edit("Host a\n  User x\n\nHost b\n", "port", ["22"],
                  "Host a\n  User x\n  Port 22\n\nHost b\n")

    def test_add_to_empty_block_and_missing_newline(self):
        self.edit("Host a", "user", ["x"], "Host a\n    User x\n")

    def test_unset_removes_all_duplicates(self):
        self.edit("Host a\n  User x\n  User y\n", "user", [], "Host a\n")

    def test_repeating_key_touches_only_changed_lines(self):
        self.edit("Host a\n  IdentityFile k1 # old\n  IdentityFile k2\n",
                  "identityfile", ["k1", "my key"],
                  'Host a\n  IdentityFile k1 # old\n  IdentityFile "my key"\n')

    def test_removing_middle_value_keeps_comments_in_place(self):
        self.edit("Host a\n  IdentityFile k1 # 1\n  IdentityFile k2 # 2\n  IdentityFile k3 # 3\n",
                  "identityfile", ["k1", "k3"],
                  "Host a\n  IdentityFile k1 # 1\n  IdentityFile k3 # 3\n")

    def test_unknown_key_shows_every_line(self):
        d = doc("Host a\n  CertificateFile /a\n  CertificateFile /b\n")
        self.assertEqual(m.get_values(d.blocks()[1], "certificatefile"), ["/a", "/b"])

    def test_setenv_stays_on_one_line(self):
        self.edit("Host a\n", "setenv", ["A=1", "B=x y"], 'Host a\n    SetEnv A=1 "B=x y"\n')

    def test_proxyjump_keeps_comment_apart(self):
        self.edit("Host a\n  ProxyJump b # why\n", "proxyjump", ["c,d"], "Host a\n  ProxyJump c,d # why\n")

    def test_command_never_quoted(self):
        self.edit("Host a\n", "remotecommand", ["tmux new -A"], "Host a\n    RemoteCommand tmux new -A\n")

    def test_forward_not_quoted_whole(self):
        self.edit("Host a\n", "localforward", ["8080 localhost:80"], "Host a\n    LocalForward 8080 localhost:80\n")

    def test_duplicate_single_edits_the_live_one(self):
        self.edit("Host a\n  Port 1\n  Port 2\n", "port", ["3"], "Host a\n  Port 3\n  Port 2\n")

    def test_new_line_follows_file_eol(self):
        self.edit("Host a\r\n", "port", ["22"], "Host a\r\n    Port 22\r\n")

    def test_empty_value_means_unset(self):
        self.edit("Host a\n  User x\n", "user", [""], "Host a\n")

    def test_unknown_key_keeps_typed_spelling(self):
        self.edit("Host a\n", "CertificateFile", ["/c"], "Host a\n    CertificateFile /c\n")

    def test_odd_prefix_is_not_copied_as_indent(self):
        self.edit("Host a\n  =User x\n", "port", ["1"], "Host a\n  =User x\n  Port 1\n")

    def test_replace_value_in_place(self):
        d = doc("Host a\n  localforward=1 h:1 # web\n  LocalForward 2 h:2\n  LogLevel DEBUG # live\n  LogLevel QUIET\n")
        m.replace_value(d, d.blocks()[1], "localforward", 0, "9 h:1")
        m.replace_value(d, d.blocks()[1], "LogLevel", 0, "INFO")
        self.assertEqual(d.to_bytes(), b"Host a\n  localforward=9 h:1 # web\n  LocalForward 2 h:2\n"
                                       b"  LogLevel INFO # live\n  LogLevel QUIET\n")

    def test_same_value_changes_nothing(self):
        text = 'Host a\n  User "x"\n  IdentitiesOnly TRUE\n'
        self.edit(text, "user", ["x"], text)
        self.edit(text, "identitiesonly", ["yes"], text)

    def test_get_values(self):
        b = doc('Host a\n  User "a b"\n  User c\n  IdentitiesOnly TRUE\n  SetEnv A=1 "B=x y"\n'
                "  SetEnv C=3\n  LocalForward 1 h:2\n  LocalForward 3 h:4\n").blocks()[1]
        for key, want in (("user", ["a b"]), ("identitiesonly", ["yes"]), ("port", []),
                          ("setenv", ["A=1", "B=x y"]), ("localforward", ["1 h:2", "3 h:4"])):
            self.assertEqual(m.get_values(b, key), want)


class TableTests(unittest.TestCase):
    def test_table_is_consistent(self):
        self.assertEqual(len(m.FIELD), len(m.FIELDS))
        self.assertEqual([g for i, g in enumerate(f.group for f in m.FIELDS)
                          if g not in [x.group for x in m.FIELDS[:i]]], m.GROUPS)
        for f in m.FIELDS:
            self.assertEqual(f.key, f.name.lower())
            self.assertEqual(bool(f.choices), f.type == "enum", f.name)
            self.assertTrue(f.label)
            # enough to explain it, short enough for the bottom of an 80x24 screen
            self.assertGreater(len(f.help), 60, f.name)
            self.assertLessEqual(len(textwrap.wrap(f.help, 77)), 4, f.name)

    def test_ssh_accepts_every_choice(self):
        for f in m.FIELDS:
            for c in f.choices or (("yes", "no") if f.type == "bool" else ()):
                r = subprocess.run(["ssh", "-T", "-G", "-F", "/dev/null", "-o", f"{f.name}={c}", "h"],
                                   stdin=subprocess.DEVNULL, capture_output=True, text=True)
                if c in ("unbound", "host-bound") and "unsupported option" in r.stderr:
                    continue  # older than 8.9
                if "Bad configuration option" not in r.stderr:
                    self.assertEqual(r.returncode, 0, (f.name, c, r.stderr))

    def ssh(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["ssh", "-T", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)

    @since(7, 8)
    def test_ssh_accepts_every_probe(self):
        # a rejected one makes startup ask again and again, and could hide a good option
        for f in m.FIELDS:
            r = self.ssh("-G", "-F", "/dev/null", "-o", f"{f.name}={m._sample(f)}", "h")
            if "Bad configuration option" not in r.stderr:
                self.assertEqual(r.returncode, 0, (f.name, r.stderr))

    @since(7, 8)
    def test_repeat_rules_match_ssh(self):
        two = {"hostname": "h1 h2", "user": "u1 u2", "port": "1 2", "identityfile": "/1 /2", "sendenv": "A B",
               "setenv": "A=1 B=2", "userknownhostsfile": "/1 /2", "dynamicforward": "1 2",
               "identityagent": "/1 /2", "proxycommand": "c1 c2", "preferredauthentications": "a b"}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c")
            for key, values in two.items():
                with open(path, "w") as f:
                    f.write("".join(f"{key} {v}\n" for v in values.split()))
                got = [ln for ln in self.ssh("-G", "-F", path, "h").stdout.splitlines() if ln.startswith(key + " ")]
                self.assertEqual(len(got), 2 if m.adds_up(key) else 1, key)

    def test_spaces_in_method_order(self):
        # ssh -G is fine with it, then never tries the second one
        self.assertIn("spaces", m.check_value("PreferredAuthentications", "publickey, password"))
        self.assertIsNone(m.check_value("PreferredAuthentications", "publickey,password"))

    def test_help_says_what_ssh_does_when_unset(self):
        r = subprocess.run(["ssh", "-G", "-F", "/dev/null", "h"], capture_output=True, text=True)  # -T would show here
        out = r.stdout.splitlines()
        off = {ln.split()[0] for ln in out if ln.endswith((" no", " false"))}
        for f in m.FIELDS:
            if f.type in ("bool", "enum") and f.key in off:
                self.assertRegex(f.help, "Off by default|no, the default", f.name)

    def test_remote_command_blocks_other_commands(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "c")
            with open(path, "w") as f:
                f.write("RemoteCommand top\n")
            r = self.ssh("-G", "-F", path, "h", "ls")
        self.assertIn("Cannot execute command-line and remote command", r.stderr)
        self.assertIn("rsync", m.FIELD["remotecommand"].help)


class ProxyTests(unittest.TestCase):
    """ssh takes ProxyJump or ProxyCommand, whichever it reads first."""

    def check(self, text: str, key: str, shadow: int | None, others: Iterable[str] = ()) -> None:
        """For host a: the line number that beats its own value, and what it gets from others."""
        d = doc(text)
        b = next(b for b in d.blocks() if b.patterns == ["a"])
        line = m.find_shadow(d, b, key, "a")
        self.assertEqual(line and d.lineno(line), shadow, (text, key))
        self.assertEqual(m.inherited(d, b, key, "a")[0], list(others), (text, key))

    def test_same_block(self):
        text = "Host a\n  ProxyJump b\n  ProxyCommand nc\n"
        self.check(text, "proxycommand", 2)
        self.check(text, "proxyjump", None)
        self.check("Host a\n  ProxyCommand nc\n", "proxyjump", 2)  # where a new one would go

    def test_earlier_block(self):
        text = "Host *\n  ProxyCommand nc\nHost a\n  ProxyJump b\n"
        self.check(text, "proxyjump", 2)
        self.check(text, "proxycommand", 2, ["nc"])

    def test_own_one_beats_later_defaults(self):
        text = "Host a\n  ProxyCommand nc\nHost *\n  ProxyJump b\n"
        self.check(text, "proxyjump", 2)
        self.check(text, "proxycommand", None)

    def test_only_the_first_is_inherited(self):
        text = "Host a\n  User x\nHost *\n  ProxyJump b\n  ProxyCommand nc\n"
        self.check(text, "proxyjump", None, ["b"])
        self.check(text, "proxycommand", None)

    def test_other_options_dont_care(self):
        self.check("Host a\n  User x\n  User y\n", "user", None)


class FormTests(EditCase):
    def test_proxy_command_is_written_as_typed(self):
        t = self.edit("a", "Host a\n  User x\n")
        self.pick(t, "Proxy command")
        self.type(t, 'nc -X 5 "%h" %p # x')
        t.wait_for('Proxy command nc -X 5 "%h" %p # x')
        self.save(t)
        self.assertEqual(self.text(), 'Host a\n  User x\n  ProxyCommand nc -X 5 "%h" %p # x\n')

    def test_jump_after_proxy_command_is_marked(self):
        t = self.start("Host a\n  ProxyCommand nc %h %p\n\nHost *\n  ProxyJump b\n")
        self.assertNotIn("from Defaults", t.redraw())
        self.pick(t, "a", "e")
        t.wait_for("Esc back")
        self.assertNotIn("b, from Defaults", t.redraw())
        self.pick(t, "Jump through")
        t.wait_for("ssh takes only the first of ProxyJump and ProxyCommand")
        self.pick(t, "Somewhere else...")
        self.type(t, "10.0.0.1")
        t.wait_for("10.0.0.1 ignored, see line 2")

    def test_agent_path_with_spaces(self):
        t = self.edit("a", "Host a\n  User x\n")
        self.pick(t, "Agent socket")
        self.type(t, "~/Group Containers/agent.sock")
        t.wait_for("Agent socket ~/Group Containers")
        self.save(t)
        self.assertIn('  IdentityAgent "~/Group Containers/agent.sock"\n', self.text())

    @since(8, 6)
    def test_add_an_option_and_find_know_the_new_ones(self):
        t = self.edit("a", "Host a\n  User x\n")
        for name, label in (("ProxyCommand", "Proxy command"), ("IdentityAgent", "Agent socket"),
                            ("HostKeyAlgorithms", "Host key types"), ("ForwardX11", "Forward X11"),
                            ("PubkeyAcceptedAlgorithms", "Key signatures"),
                            ("ExitOnForwardFailure", "Require forwards")):
            self.pick(t, "Add an option")
            self.type(t, name.lower())
            t.wait_for(f"> {label}")
            self.assertIn(f"{name} has its own row", t.redraw())
            t.send("/", "Find:")
            t.send(name + "\r", f"> {label}")


if __name__ == "__main__":
    unittest.main()
