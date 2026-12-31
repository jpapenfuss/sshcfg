from __future__ import annotations

import os
import re
import shutil
import tempfile
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, fake_ssh, load, since, write
from test_edit import EditCase

m = load()


class EffectiveTests(unittest.TestCase):
    """What ssh says, and which line gets the credit."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.marker = os.path.join(self.dir, "marker")

    def file(self, name: str, text: str | bytes) -> str:
        """Write a file next to the config. Returns its path."""
        return write(os.path.join(self.dir, name), text)

    def ask(self, text: str, name: str = "a", agreed: bool | None = None) -> m.Effective:
        """What ssh would do with name, given a config with that text."""
        return m.effective(self.file("c", text), doc(text), name, agreed)

    def origin(self, found: m.Effective, key: str, value: str | None = None) -> tuple[str | None, int] | None:
        """(file, line) that gets the credit, None without a claim."""
        o = next(s for s in found.settings if s.key == key and value in (None, s.value)).origin
        return o and (o.path and os.path.basename(o.path), o.lineno)

    def test_first_line_wins(self):
        found = self.ask("User top\nHost a\n  User u\n  Port 7\nHost *\n  Port 8\n  Compression yes\n")
        self.assertEqual((found.values["user"], found.values["port"]), (["top"], ["7"]))
        self.assertEqual([self.origin(found, k) for k in ("user", "port", "compression", "loglevel")],
                         [(None, 1), (None, 4), (None, 7), None])

    @since(8, 0)
    def test_a_line_thats_there_twice(self):
        found = self.ask("Host a\n  LocalForward 80 a:80\n  LocalForward 81 a:80\nHost *\n  LocalForward 80 a:80\n"
                         "  LocalForward 82 a:80\n")
        self.assertEqual([self.origin(found, "localforward", f"{n} [a]:80") for n in (80, 81, 82)],
                         [(None, 2), (None, 3), (None, 6)])

    def test_a_value_thats_there_twice(self):
        # ssh sends A once but lists it for both lines
        found = self.ask("Host a\n  SendEnv A B\nHost *\n  SendEnv A\n")
        got = [(s.value, s.origin and s.origin.lineno) for s in found.settings if s.key == "sendenv"]
        self.assertEqual(got, [("A", 2), ("B", 2), ("A", 4)][:len(got)])
        self.assertGreater(len(got), 1)

    def test_ignore_unknown_too(self):
        found = self.ask("IgnoreUnknown Foo\nHost a\n  Foo 1\n")
        self.assertEqual(self.origin(found, "ignoreunknown"), (None, 1))

    def test_defaults_are_marked(self):
        found = self.ask("Host a\n  Compression yes\n  ForwardAgent no\n")
        default = {s.key: s.default for s in found.settings}
        self.assertEqual((default["compression"], default["forwardagent"]), (["no"], None))

    def test_included_files_in_order(self):
        inner = self.file("inner", "Host a\n  User inner\n")
        inc = self.file("inc", f"Host b\n  Port 1\nHost a\n  Port 2\n  Include {inner}\n")
        found = self.ask(f"Include {inc}\nHost a\n  Port 3\n  User late\n  Compression yes\n")
        self.assertEqual([self.origin(found, k) for k in ("port", "user", "compression")],
                         [("inc", 4), ("inner", 2), (None, 5)])

    def test_include_under_another_host(self):
        inc = self.file("inc", "Port 2\n")
        found = self.ask(f"Host b\n  Include {inc}\nHost a\n  Port 3\n")
        self.assertEqual((found.values["port"], self.origin(found, "port")), (["3"], (None, 4)))

    @since(7, 8)
    def test_rewritten_values_keep_their_line(self):
        found = self.ask("Host a\n  HostName %h.x\n  ConnectTimeout 2m\n  HostKeyAlgorithms +ssh-rsa\n"
                         "  ControlPath /tmp/%C\n  SetEnv A=1 \"B=2 3\"\n  ChallengeResponseAuthentication no\n")
        self.assertEqual(found.values["hostname"], ["a.x"])
        for n, key in enumerate(("hostname", "connecttimeout", "hostkeyalgorithms", "controlpath", "setenv",
                                 "kbdinteractiveauthentication"), 2):
            self.assertEqual(self.origin(found, key), (None, n), key)

    def test_options_that_add_up(self):
        found = self.ask("Host a\n  IdentityFile \"/k/my key\"\n  LocalForward 8080 localhost:80\n  SendEnv LANG FOO\n"
                         "Host *\n  IdentityFile /k/b\n  LocalForward 8081 localhost:81\n  SendEnv BAR\n")
        self.assertEqual([self.origin(found, "identityfile", v) for v in found.values["identityfile"]],
                         [(None, 2), (None, 6)])
        self.assertEqual([self.origin(found, "localforward", v) for v in found.values["localforward"]],
                         [(None, 3), (None, 7)])
        self.assertEqual([self.origin(found, "sendenv", v) for v in ("LANG", "FOO", "BAR")],
                         [(None, 4), (None, 4), (None, 8)])

    def test_no_claim_past_a_match(self):
        found = self.ask("Match user nobody-here\n  Port 1\nHost a\n  Port 2\n  Compression yes\n")
        self.assertEqual(found.values["port"], ["2"])
        self.assertIsNone(self.origin(found, "port"))
        self.assertEqual(self.origin(found, "compression"), (None, 5))
        # same value in both, so ssh's answer can't tell them apart
        self.assertIsNone(self.origin(self.ask("Match user nobody-here\n  Port 2\nHost a\n  Port 2\n"), "port"))

    def test_no_claim_for_side_effects(self):
        # changing the known hosts file turns this one off
        found = self.ask("Host a\n  UserKnownHostsFile /tmp/x\n")
        self.assertIsNone(self.origin(found, "updatehostkeys"))

    def test_request_tty_is_the_configs(self):
        self.assertEqual(self.ask("Host a\n  RequestTTY yes\n").values["requesttty"], ["true"])

    def test_unknown_options_dont_cost_the_rest(self):
        found = self.ask("IgnoreUnknown Foo\nHost a\n  Foo x\n  Port 2\n")
        self.assertEqual(self.origin(found, "port"), (None, 4))
        self.assertNotIn("foo", found.values)
        self.assertEqual(self.origin(found, "foo"), (None, 3))

    @since(7, 8)
    def test_user_in_the_name(self):
        found = self.ask("Host a\n  User u\n  Port 2\n", "joe@a")
        self.assertEqual(found.values["user"], ["joe"])
        self.assertIsNone(self.origin(found, "user"))
        self.assertIsNotNone(next(s for s in found.settings if s.key == "user").default)
        self.assertEqual(self.origin(found, "port"), (None, 3))

    def test_rejected(self):
        with self.assertRaises(m.Rejected) as e:
            self.ask("Host b\n  Port x\n")
        self.assertEqual(e.exception.args[0].line, 2)

    def test_consent(self):
        text = f'Match exec "touch {self.marker}"\n  Port 2\n'
        for agreed in (None, False):
            with self.assertRaises(m.NotChecked):
                self.ask(text, agreed=agreed)
        self.assertFalse(os.path.exists(self.marker))
        self.assertEqual(self.ask(text, agreed=True).values["port"], ["2"])
        self.assertTrue(os.path.exists(self.marker))

    def test_no_dns(self):
        text = "Host a\n  ProxyJump b\nHost *\n  CanonicalizeHostname always\n  CanonicalDomains x.invalid\n"
        with mock.patch.object(m, "_ssh_g", wraps=m._ssh_g) as ssh:
            found = self.ask(text)
        for call in ssh.call_args_list:
            args = call[0][0]
            if "/dev/null" not in args or "Port" in args:
                self.assertIn("CanonicalizeHostname=no", args)
        self.assertEqual(found.lookup.lineno, 4)
        # shows what the config says, not our override
        self.assertEqual([s.value for s in found.settings if s.key == "canonicalizehostname"], ["always"])
        self.assertIsNone(self.ask("Host a\n  CanonicalizeHostname no\n").lookup)

    def test_unfollowed_include_claims_nothing(self):
        found = self.ask("Include %h.conf\nHost a\n  Port 2\n", agreed=True)
        self.assertTrue(found.unsure)
        self.assertEqual(found.values["port"], ["2"])
        self.assertFalse([s for s in found.settings if s.origin])

    def chain(self, text: str, name: str = "a") -> list[tuple[str, str, bool]]:
        """The jump hosts, nearest first: name, whose settings add it, whether it's a circle."""
        return [(h.name, h.owner, h.circle) for h in self.ask(text, name).hops]

    def test_jump_chain(self):
        text = ("Host a\n  ProxyJump me@b:2200,c\nHost b\n  HostName b.x\n  ProxyJump d\n"
                "Host c\n  ProxyJump nope\nHost d\n  User u\n  ProxyCommand nc %h %p\n")
        # c is reached through b, whatever c's own block says
        self.assertEqual(self.chain(text), [("d", "b", False), ("b", "a", False), ("c", "a", False)])
        d, b, _ = self.ask(text).hops
        self.assertEqual((b.user, b.address, b.port), ("me", "b.x", "2200"))
        self.assertEqual((d.user, d.command), ("u", "nc %h %p"))
        self.assertEqual(self.chain("Host a\n  ProxyJump none\nHost *\n  ProxyJump b\n"), [])

    @since(8, 6)
    def test_jumps_through_itself(self):
        # the usual slip: a bastion set for every host, itself included
        text = "Host *\n  ProxyJump b\n"
        self.assertEqual(self.chain(text), [("b", "a", True)])
        with self.assertRaises(m.Rejected) as e:
            self.ask(text, "b")
        self.assertIn("jumphost loop", e.exception.args[0].text)
        # c is reached through b, so its own jump doesn't matter
        self.assertEqual(self.chain("Host a\n  ProxyJump b,c\nHost c\n  ProxyJump c\n"),
                         [("b", "a", False), ("c", "a", False)])

    def test_none_turns_off_a_shared_one(self):
        text = "Host a\n  ControlPath none\n  RemoteCommand none\nHost *\n  ControlPath ~/.ssh/%C\n  RemoteCommand tmux\n"
        self.assertFalse([s for s in self.ask(text, "a").settings if s.key in ("controlpath", "remotecommand")])
        self.assertTrue([s for s in self.ask(text, "b").settings if s.key == "remotecommand"])

    def test_none_in_a_match_that_applies(self):
        text = "Match host a\n  ControlPath none\nHost *\n  ControlPath ~/.ssh/%C\n"
        self.assertFalse([s for s in self.ask(text, "a").settings if s.key == "controlpath"])
        self.assertTrue([s for s in self.ask(text, "b").settings if s.key == "controlpath"])

    def test_no_timeout_yet(self):
        got = next(s for s in self.ask("Host a\n  ConnectTimeout none\nHost *\n  ConnectTimeout 5\n", "a").settings
                   if s.key == "connecttimeout")
        assert got.origin
        self.assertEqual((got.value, got.origin.lineno), ("5", 4))

    def test_jumps_in_circles(self):
        self.assertEqual(self.chain("Host a\n  ProxyJump b\nHost b\n  ProxyJump a\n"),
                         [("a", "b", True), ("b", "a", False)])

    def test_circles_through_commands(self):
        a, b = ("Host {}\n  ProxyCommand ssh -W %h:%p u@{}\n".format(*x) for x in ("ab", "ba"))
        self.assertEqual(self.chain(a + b), [("a", "b", True)])
        self.assertEqual(self.chain("Host a\n  ProxyJump b\n" + b), [("a", "b", True), ("b", "a", False)])
        self.assertEqual(self.chain("Host b\n  ProxyJump a\n" + a), [("a", "b", True)])
        self.assertEqual(self.chain("Host a\n  ProxyJump b\nHost b\n  ProxyCommand ssh -W %h:%p c\n"), [("b", "a", False)])
        self.assertEqual(self.chain("Host gw\n  ProxyCommand none\nHost *\n  ProxyCommand ssh -W %h:%p gw\n"), [])

    def test_hung_hop_costs_one_timeout(self):
        asked = []

        def ask(text: str, agreed: bool | None = None) -> m.Effective:
            real = m._judge

            def judge(path: str, alias: str, *args: Any) -> Any:
                if alias == "a":
                    return real(path, alias, *args)
                asked.append(alias)
                raise m.NotChecked("slow")
            with mock.patch.object(m, "_judge", judge):
                return self.ask(text)
        found = ask("Host a\n  ProxyJump b,c,d\n")
        self.assertEqual([(h.name, h.address) for h in found.hops], [("b", ""), ("c", ""), ("d", "")])
        self.assertEqual(asked, ["b"])

    def test_system_wide_file(self):
        extra = self.file("extra", "Host *\n  ForwardAgent yes\n")
        path = self.file("sys conf", f"Include {extra}\nHost *\n  Port 9\n  Compression yes\n")
        mine = doc("Host a\n  Port 2")  # no newline at the end
        both = m.with_system(mine, path, self.dir)
        self.assertEqual(mine.to_bytes(), b"Host a\n  Port 2")
        found = m.effective(self.file("c", both.to_bytes()), both, "a")
        self.assertEqual(found.values["port"], ["2"])
        self.assertEqual([self.origin(found, k) for k in ("port", "compression", "forwardagent")],
                         [(None, 2), ("sys conf", 4), ("extra", 2)])

    def test_system_wide_file_only_without_an_f(self):
        path = self.file("sys", "Host *\n  Port 9\n")
        app = m.App.__new__(m.App)
        app.store = m.Store(self.file("c", "Host a\n  User u\n"))
        self.addCleanup(app.store.close)
        app.doc = app.store.load()
        before = os.listdir(self.dir)
        with mock.patch.object(m, "system_config", return_value=path):
            for arg, port in ((None, "9"), ("c", "22")):
                app.config_arg = arg
                self.assertEqual(app.effective("a").values["port"], [port])
            app.config_arg = None
            self.file("sys", "Match exec true\n  Port 9\n")
            found = app.effective("a")
        self.assertEqual((found.values["port"], found.unread), (["22"], path))
        self.assertEqual(os.listdir(self.dir), before)

    def test_line_of_a_value_without_a_newline_at_the_end(self):
        """l in v. Behind the system-wide file our last line gets a newline it didn't have."""
        path = self.file("sys", "Host *\n  Compression yes\n")
        for text in ("Host a\n  Port 2222\n", "Host a\n  Port 2222", "Host a\r\n  Port 2222"):
            app = m.App.__new__(m.App)
            app.store = m.Store(self.file("c", text.encode()))
            self.addCleanup(app.store.close)
            app.doc, app.config_arg, said = app.store.load(), None, []
            app.message = lambda text, good=False, bad=False: said.append(text)
            app.show_line = lambda doc, line, alias, back: said.append(f"opens line {doc.lineno(line)}")
            with mock.patch.object(m, "system_config", return_value=path), \
                    mock.patch.object(m.App, "sources", new=[], create=True):
                port = next(s for s in app.effective("a").settings if s.key == "port")
                app.show_origin(port.origin, "a")
                self.assertEqual(said, ["opens line 2"], text)
                # a line that changed since ssh looked is still not ours
                app.show_origin(port.origin._replace(line=m.parse_line("  Port 23\n")), "a")
                self.assertEqual(said[-1], "That's Host a, line 2, which isn't part of this config.")

    def test_system_wide_file_we_cant_read_safely(self):
        for text in (f'Match exec "touch {self.marker}"\n', "Include %h\n", "Include conf.d/*\n"):
            self.assertIsNone(m.with_system(doc("Host a\n"), self.file("sys", text), self.dir), text)
        self.assertFalse(os.path.exists(self.marker))

    def test_key_tokens(self):
        values = {"hostname": ["h.x"], "port": ["22"], "user": ["u"]}
        for path, want in (("~/.ssh/%n-%h-%p-%r", "~/.ssh/a-h.x-22-u"), ("%d/k%%", "~/k%"), ("/%C", None),
                           ("/${NOPE_X}", None), ("/plain", "/plain"), ("/\ufffd", None)):
            self.assertEqual(m.fill_tokens(path, "me@a", values), want, path)


BASE = """\
Host web1
  HostName 10.0.0.5
  User deploy
  Port 2222
  IdentityFile ~/.ssh/id_work
  IdentityFile ~/.ssh/id_gone
  ProxyJump bastion

Host bastion
  HostName b.example.com

Host *.x
  User u

Host *
  Compression yes
"""


class ViewTests(EditCase):
    SEEN = "what ssh will do"

    def open(self, text: str = BASE, host: str = "web1", **env: str) -> Tui:
        """On the screen with what ssh will do for host."""
        t = self.start(text, **env)
        self.pick(t, host, "v")
        return t

    def row(self, t: Tui, label: str) -> str | None:
        """The row that starts with label, None if it isn't on screen."""
        t.redraw()
        return next((" ".join(ln[2:].split()) for ln in t.lines() if ln[3:].startswith(label)), None)

    def test_summary(self):
        write(os.path.join(self.ssh_dir, "id_work"), "x")
        t = self.start(BASE, SSH_AUTH_SOCK="")
        t.resize(40, 110)
        t.send("v", self.SEEN)
        self.assertRegex(self.row(t, "Command"), rf"^>? ?Command ssh -F {re.escape(self.config[:20])}")
        self.assertEqual(self.row(t, "Address"), "Address 10.0.0.5 from Host web1, line 2")
        self.assertEqual(self.row(t, "User"), "User deploy from Host web1, line 3")
        self.assertEqual(self.row(t, "Port"), "Port 2222 from Host web1, line 4")
        self.assertIn("bastion (", self.row(t, "Jump through"))
        self.assertIn("@b.example.com:22)", self.row(t, "Jump through"))
        self.assertEqual(self.row(t, "Key 1"), "Key 1 ~/.ssh/id_work from Host web1, line 5")
        self.assertEqual(self.row(t, "Key 2"), "Key 2 ~/.ssh/id_gone not found from Host web1, line 6")
        self.assertEqual(self.row(t, "Compress"), "Compress traffic yes from Defaults, line 16")
        self.assertIsNone(self.row(t, "Keys in your agent"))
        self.assertEqual(t.connects(), [])

    def test_ssh_that_cannot_name_its_compression(self):
        """The one in macOS 15 says UNKNOWN for yes."""
        fake_ssh(self.bin, f'{shutil.which("ssh")} "$@" > "$HOME/said"; got=$?\n'
                 "sed 's/^compression yes$/compression UNKNOWN/' \"$HOME/said\"; exit $got\n")
        t = self.start(BASE)
        t.resize(40, 110)
        t.send("v", self.SEEN)
        self.assertEqual(self.row(t, "Compress"), "Compress traffic yes from Defaults, line 16")

    def test_whole_command(self):
        t = self.open()
        t.wait_for(self.SEEN)
        t.send("\r", "c close")
        inside = "".join(ln.strip()[1:-1].strip() for ln in t.lines() if ln.strip()[:1] in "│|" and ln.strip())
        self.assertIn(f"-F{self.config}--web1", inside.replace(" ", ""))
        t.send("\x1b", "Tab section")

    def test_back_to_the_same_row(self):
        t = self.open(host="bastion")
        t.wait_for(self.SEEN)
        t.send("\x1b", "q quit")
        self.assertIn("> bastion", t.redraw())
        t.send("e", "Esc back")
        self.pick(t, "Compress traffic")  # sets it, so there's something unsaved
        before = t.redraw()
        t.send("v", self.SEEN)
        self.assertIn("unsaved changes. Connecting uses the saved file", t.screen())
        self.assertIn("from Host bastion, line 11", self.row(t, "Compress") or t.screen())
        t.send("\x1b", "Enter change")
        self.assertEqual(t.redraw().replace(" u brings it back.", ""), before)
        self.assertEqual(self.text(), BASE)
        self.assertEqual(len(self.temps()), 1)

    def test_included_host(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  HostName 10.0.0.9\n")
        t = self.open(f"Include {inc}\n" + BASE, "db1")
        t.wait_for(self.SEEN)
        self.assertEqual(self.row(t, "Address"), "Address 10.0.0.9 from ~/work, line 2")
        t.send("\x1b", "q quit")
        t.send("e", "~/work > db1")
        t.send("v", self.SEEN)

    def test_wildcard_asks_for_a_name(self):
        t = self.open(host="*.x")
        t.wait_for("What would ssh do for this name?")
        self.type(t, "two words")
        t.wait_for("Just one name")
        self.type(t, "foo.x")
        t.wait_for("> foo.x, " + self.SEEN)
        self.assertEqual(self.row(t, "User"), "User u from Host *.x, line 13")
        self.assertEqual(self.row(t, "Address"), "Address foo.x the name itself, no address is set")
        t.send("\x1b", "q quit")
        t.send("v\r", "> foo.x, " + self.SEEN)  # remembers it
        t.send("\x1b", "q quit")
        t.send("v", "What would ssh")
        self.type(t, "foo.y")
        t.wait_for("foo.y doesn't match *.x")
        t.send("\x1b", "q quit")
        t.send("v", "What would ssh")
        t.send("\x1b", "q quit")
        self.assertIn("> *.x", t.redraw())

    def test_empty_config(self):
        t = self.start("", "No hosts yet")
        t.send("v", "What would ssh")
        self.type(t, "foo")
        t.wait_for("> foo, " + self.SEEN)

    def test_accepted_error(self):
        t = self.edit("web1", BASE)
        self.pick(t, "Port")
        self.type(t, "x")
        t.send("a", "can't save")
        t.send("v", "ssh rejects this config")
        self.assertIn("Port on web1 (line 4)", t.redraw())
        self.assertNotIn(self.SEEN, t.screen())

    @since(8, 6)
    def test_jumps_through_itself(self):
        t = self.open("Host b\n  Compression yes\nHost *\n  ProxyJump b\n", "b")
        t.wait_for("It's set to jump through itself")

    def test_unchecked(self):
        marker = os.path.join(self.home, "marker")
        t = self.start(BASE + f'Match exec "touch {marker}"\n', "[y/N]")
        t.send("n\r", "q quit")
        t.send("v", "Can't show what ssh would do")
        self.assertIn("checking is off", t.redraw())
        self.assertFalse(os.path.exists(marker))

    def test_hung_ssh(self):
        slow = f'[ -e {self.home}/slow ] && exec sleep 30\nexec /usr/bin/ssh "$@"\n'
        fake_ssh(self.bin, slow)
        t = self.start(BASE)
        write(os.path.join(self.home, "slow"), "")
        t.send("v")
        t.wait_for("took too long", 12)
        self.assertIn("> web1", t.redraw())

    def test_find(self):
        t = self.open()
        t.wait_for(self.SEEN)
        t.send("/loglev\r", "> loglevel")
        t.send("/zzz", "no match")
        t.send("\r\x1b", "q quit")

    def test_keys_off(self):
        t = self.open("Host web1\n  PubkeyAuthentication no\n")
        t.wait_for("none tried, Public key login is off")

    def test_agent(self):
        t = self.open("Host web1\n  IdentityAgent /nope/sock\n  IdentitiesOnly yes\n")
        t.wait_for("first, but only the ones below no agent there")

    def test_pub_only(self):
        write(os.path.join(self.ssh_dir, "id_work.pub"), "x")
        self.open("Host web1\n  IdentityFile ~/.ssh/id_work\n").wait_for("only the .pub is here")

    def test_help_for_a_key_that_isnt_there(self):
        """The same sentence with and without colours."""
        write(os.path.join(self.ssh_dir, "id_half.pub"), "x")
        for env in ({}, {"TERM": "xterm-256color"}, {"TERM": "xterm-256color", "NO_COLOR": "1"}):
            t = self.start("Host web1\n  IdentityFile ~/.ssh/id_gone\n  IdentityFile ~/.ssh/id_half\n", **env)
            t.resize(40, 110)
            t.send("v", self.SEEN)
            self.pick(t, "Key 1", "")
            self.assertEqual(self.row(t, "Key 1"), "Key 1 ~/.ssh/id_gone not found from Host web1, line 2")
            self.assertIn("ssh skips it because the file isn't there.", t.screen(), env)
            self.assertNotIn("your agent holds the private part", t.screen(), env)
            self.pick(t, "Key 2", "")
            self.assertIn("ssh can use this one if your agent holds the private part.", t.screen(), env)
            self.assertNotIn("ssh skips it", t.screen(), env)
            t.close()

    def test_keyword_in_quotes(self):
        """ssh takes "Compression" yes. One host spelling it that way must not change what the others read."""
        t = self.start('Host web1\n  "Compression" yes\n  "TCPKeepAlive" no\n\nHost web2\n  HostName x\n')
        t.resize(60, 110)
        for host, lines in (("web1", ("line 2", "line 3")), ("web2", ("", ""))):
            self.pick(t, host, "v")
            t.wait_for(f"{host}, {self.SEEN}")
            self.pick(t, "Compress traffic", "")
            self.assertIn(m.FIELD["compression"].help[:40], t.screen())
            self.assertNotIn("sshcfg doesn't know", t.screen())
            self.assertIn(lines[0], self.row(t, "Compress traffic"))
            t.send("/tcpkeepalive\r", "> TCPKeepAlive")  # no row in the form, so the label is the keyword
            self.assertIn("── TCPKeepAlive ──", t.screen())
            self.assertNotIn("sshcfg doesn't know", t.screen())
            self.assertIn(lines[1], self.row(t, "TCPKeepAlive"))
            t.send("\x1b", "q quit")

    def test_lookup_set_in_a_match_block(self):
        t = self.open("Host web1\n  HostName 10.0.0.5\n\nMatch all\n  CanonicalizeHostname yes\n")
        t.resize(40, 110)
        t.wait_for(self.SEEN)
        self.pick(t, "Name lookup", "")
        self.assertEqual(self.row(t, "Name lookup"),
                         "Name lookup ssh asks DNS first not done here from Match all, line 5")
        self.assertIn("From Match all, line 5: CanonicalizeHostname yes", t.screen())

    def test_where_a_line_is(self):
        d = doc("Port 1\n\nHost a b\n  Port 2\n\nMatch host x user y\n  Port 3\n\nHost *\n  Port 4\n")
        said = []
        for path in (None, os.path.expanduser("~/inc")):  # never opened
            for block in d.blocks():
                line = block.options[0]
                origin = m.Origin(path, block, d.lineno(line), line)
                said.append((m.App.origin_text(None, origin), m.App.origin_text(None, origin, True)))
        self.assertEqual(said[:4], [
            ("the top of the file, line 1",) * 2, ("Host a b, line 4",) * 2, ("Match host x user y, line 7",) * 2,
            ("Defaults, line 10",) * 2])
        self.assertEqual(said[4:], [
            ("~/inc, line 1", "~/inc, line 1"), ("~/inc, line 4, under Host a b", "~/inc, line 4"),
            ("~/inc, line 7, under Match host x user y", "~/inc, line 7"),
            ("~/inc, line 10, under Host *", "~/inc, line 10")])
        self.assertEqual(m.App.origin_text(None, None), "")

    def test_small_ascii_screen(self):
        t = self.start(BASE.replace("10.0.0.5", "x" * 200), LC_ALL="C")
        t.resize(10, 60)
        t.send("v", self.SEEN)
        t.send("j")
        self.assertRegex(self.row(t, "Address"), r"x{20,}~")
        self.assertIn("Esc back", t.screen())
        self.assertTrue(all(ln.isascii() for ln in t.lines()))


if __name__ == "__main__":
    unittest.main()
