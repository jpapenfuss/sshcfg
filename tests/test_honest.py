"""What we say has to be what ssh does. One test for each time it wasn't."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import time
import unittest
from unittest import mock

from helpers import SCRIPT, Tui, doc, load, since, write
from test_edit import EditCase
from test_failed import HELLO, HUNG_UP, JUMP, START, hello, read, words
from test_problems import Case
from test_ways import WaysCase

m = load()
KNOWN = "Host web1\n  HostName 10.0.0.1\n  UserKnownHostsFile ~/k1 ~/k2\n\nHost web*\n  UserKnownHostsFile ~/k1 ~/k3\n"


def loops(text: str, name: str) -> bool:
    """Whether ssh itself says name jumps through itself."""
    run = subprocess.run(["ssh", "-G", "-F", "/dev/stdin", name], input=text, capture_output=True, text=True)
    return "jumphost loop" in run.stderr


class SeveralValuesTests(unittest.TestCase):
    def test_moving_past_one_that_differs_in_the_second(self):
        d = doc(KNOWN)
        plan = m.MovePlan(d, {1})
        changed, _ = m.OrderCheck(d, []).changes(plan.order(1), {1})
        self.assertIn("~/k1 ~/k3, was ~/k1 ~/k2", str(changed))

    def test_in_words(self):
        old, new = (doc(f"Host a\n  SetEnv A=1 B={n}\n").lines[1] for n in (2, 3))
        self.assertEqual(m.in_words(m.Edit("Set variables on a"), [old], [new]), "Set variables on a: A=1 B=2 to A=1 B=3")


class LoopTests(Case):
    @unittest.skipUnless(loops("Host b\n  ProxyJump b\n", "b"), "this ssh doesn't look for loops")
    @since(8, 7)  # 8.0 doesn't care whether the user is another
    def test_agrees_with_ssh(self):
        gw = "Host gw\n  HostName 203.0.113.1\n"
        for text, name in (
                (gw + "Host db1\n  HostName 10.0.0.2\nHost * !gw\n  ProxyJump gw,db1\n", "db1"),
                (gw + "Host db1\nHost * !gw\n  ProxyJump gw,db1\n", "db1"),
                ("Host b.com\n  ProxyJump none\nHost b\n  HostName b.com\nHost *\n  ProxyJump b.com\n", "b"),
                ("Host b\n  HostName b.com\n  User x\n  ProxyJump b.com\n", "b"),
                ("Host b\n  HostName b.com\n  User x\n  ProxyJump x@b.com\n", "b"),
                ("Host b\n  HostName b.com\n  User x\n  ProxyJump y@b.com\n", "b"),
                ("Host b\n  HostName b.com\n  Port 23\n  ProxyJump b.com\n", "b"),
                ("Host b\n  HostName b.com\n  Port 23\n  ProxyJump b.com:23\n", "b")):
            with self.subTest(text):
                ours = any(f.what == "jumps through itself" and f.where == name for f in self.find(text))
                self.assertEqual(ours, loops(text, name))

    def test_without_end(self):
        text = "Host gw\n  HostName 203.0.113.1\nHost *\n  ProxyJump gw\n"
        self.assertFalse(loops(text, "gw"))
        self.assertIn("without end", self.one(text).why)


class QuietTests(Case):
    def test_defaults_dont_sink_below_a_match(self):
        text = "Host *\n  User deploy\n  Port 22\nMatch user deploy\n  IdentityFile ~/.ssh/a\nHost web\n  Port 2222\n"
        self.assertIsNone(next(f for f in self.find(text) if "ignored" in f.what).fix)

    def test_the_full_name_can_bring_the_rest(self):
        for second in ("CanonicalizeHostname yes\n", "Match final host *.x.com\n  Compression yes\n"):
            self.none(second + "Host web\n  HostName web.x.com\n  ServerAliveCountMax 5\n"
                      "Host *.x.com\n  ServerAliveInterval 30\n")

    def test_but_what_it_cant_bring_stays(self):
        for second in ("CanonicalizeHostname yes\nCanonicalDomains x.com\n", "Match final host nas\n  Compression yes\n"):
            for text in ("Host a\n  ProxyJump b\nHost b\n  ProxyJump a\n", "Host web\n  ServerAliveCountMax 5\n",
                         "Host gw\n  HostName 1.2.3.4\nHost *\n  ProxyJump gw\n"):
                self.assertTrue(self.one(second + text).broken)

    def test_a_match_can_tell_copies_apart(self):
        two = "Host a\n  HostName x.com\nHost b\n  HostName x.com\n"
        self.assertEqual(self.one(two).what, "have exactly the same settings")
        self.none(two + "Match originalhost b\n  Port 2222\n")
        self.none(two, "Host b\n  Port 2222\n")
        self.assertTrue(self.find(two + "Match user root\n  Port 2222\n"))

    def test_the_name_they_type_can_tell_copies_apart(self):
        two = "Host a\n  HostName x.com\nHost b\n  HostName x.com\n"
        key = "  IdentityFile ~/.ssh/%n\n"
        for text in (two + "Host *\n" + key, key.strip() + "\n" + two, two + "Match user git\n" + key,
                     two.replace("x.com\n", "x.com\n  RemoteCommand tenant-shell %n\n"),
                     two.replace("x.com\n", "x.com\n  ControlPath ~/.ssh/s-%k\n")):
            self.none(text)
        self.none(two, "Host *\n" + key)
        for text in (two + "Host *\n  IdentityFile ~/.ssh/%%n\n", two + "Host *\n  IdentityFile ~/.ssh/%h\n",
                     two + "Host c\n" + key):
            self.assertEqual(self.one(text).what, "have exactly the same settings", text)

    def test_unknown_token_in_a_key(self):
        path = self.key("a%b")
        f = self.one(f"Host a\n  IdentityFile {path}\n")
        self.assertTrue(f.broken)
        self.assertIn("a%%b", self.fixed(f"Host a\n  IdentityFile {path}\n"))
        self.none("Host a\n  IdentityFile ~/.ssh/%h-%r\n")


class FailureTests(unittest.TestCase):
    def test_the_public_half(self):
        f = read(hello() + "debug1: Authentications that can continue: publickey\n"
                 "Permissions 0644 for '/k/half.pub' are too open.\nLoad key \"/k/half.pub\": bad permissions\n"
                 "u@h: Permission denied (publickey).\n")
        said, tries = words(f)
        self.assertIn("wrong half", said)
        self.assertNotIn("chmod", said + str(tries))
        self.assertIn("/k/half ", tries[0].help)

    def test_after_forgetting(self):
        changed = hello() + ("@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @\nOffending ED25519 key in /k:1\n"
                             "Host key for 10.0.0.5 has changed\nHost key verification failed.\n")
        self.assertIn("shows the new one and asks", str(words(read(changed))[1]))
        self.assertIn("without asking", str(words(read(changed), stricthostkeychecking="accept-new")[1]))
        self.assertIn("won't connect", str(words(read(changed), stricthostkeychecking="yes")[1]))

    def test_second_step_that_is_turned_off(self):
        f = read(hello() + "debug1: Authentications that can continue: publickey\n"
                 'Authenticated using "publickey" with partial success.\n'
                 "debug1: Authentications that can continue: password\nu@h: Permission denied (password).\n")
        self.assertEqual(f.methods, ("password",))
        self.assertIn("tells ssh not to use one", words(f, passwordauthentication="no")[0])

    def test_nobody_waits_for_a_made_up_chain(self):
        self.assertEqual(m.jump_stops(START + JUMP.format("a"), HELLO.format("a", 22, "x") + JUMP.format("b") * 50), ["a"])
        self.assertEqual(read(START + JUMP.format("a") + HUNG_UP, HELLO.format("a", 22, "x")).host, "a")


class CommandTests(unittest.TestCase):
    def test_h_is_the_name_they_typed(self):
        login = m.read_command("ssh -o HostName=%h.example.com foo.bar")
        self.assertEqual(login.options["hostname"], ["foo.bar.example.com"])

    def test_redirects_dont_end_it(self):
        for text in ("ssh 2>/dev/null bob@foo", "ssh >log -p 22 bob@foo", "ssh bob@foo 2>&1 uptime",
                     "ssh bob@foo > log-$(date +%F).txt", "ssh bob@foo > a,b",
                     'ssh bob@foo uptime > "my log.txt"', "ssh > 'my log.txt' bob@foo", "ssh bob@foo > my\\ log.txt"):
            self.assertEqual(m.read_command(text).name, "foo", text)

    def test_the_last_flag_wins(self):
        got = m.read_command("ssh -S a -S /b -c x,y -c aes256-ctr -M -M -R /tmp/r.sock foo").options
        self.assertEqual((got["controlpath"], got["Ciphers"], got["controlmaster"], got["remoteforward"]),
                         (["/b"], ["aes256-ctr"], ["ask"], ["/tmp/r.sock"]))
        self.assertEqual(m.read_command("ssh -l a -l b foo").options["user"], ["a"])
        self.assertEqual(m.read_command("ssh ssh://al+x@foo").options["user"], ["al x"])

    def test_an_empty_bind_address(self):
        self.assertEqual(m.tidy_forward(":80:db:80"), ":80 db:80")
        self.assertEqual(m.tidy_forward("80:db:80"), "80 db:80")


class WayTests(WaysCase):
    def test_only_this_key_with_agent_forwarding(self):
        other = self.file("other")
        plan = self.ways(f"Host web1\n  HostName h\n  IdentityFile {other}\n  ForwardAgent yes\n").plan(
            m.Way(do="browse", key=self.new))
        self.assertEqual((plan.error, plan.notes), ("", []))

    def test_a_jump_that_leads_back(self):
        text = "Host web1\n  HostName h\nHost gate\n  HostName g\n  ProxyJump web1\n"
        self.assertEqual(self.ways(text).plan(m.Way(jump="gate")).error, "")  # web1 goes direct, so it ends there
        text = text.replace("HostName h\n", "HostName h\n  ProxyJump gate\n")
        for way in (m.Way(), m.Way(user="root"), m.Way(jump="gate")):
            self.assertIn("leads back here", self.ways(text).plan(way).error)
        self.assertEqual(self.ways(text).plan(m.Way(jump="none")).error, "")

    def test_a_user_with_a_percent_sign(self):
        self.result("Host web1\n  HostName h\n  User a%%b\n  IdentityFile ~/x\n", m.Way(key=self.new))


class ScreenTests(EditCase):
    def test_renaming_away_from_a_match(self):
        t = self.start("Match originalhost web1\n  User deploy\n\nHost web1\n  HostName 10.0.0.1\n")
        self.pick(t, "web1", "e")
        self.pick(t, "Alias")
        self.type(t, "web-old")
        t.wait_for("goes by the name")

    def test_renaming_away_from_a_match_host(self):
        t = self.start("Match host web1\n  User deploy\n\nHost web1\n  HostName 10.0.0.1\n")
        self.pick(t, "web1", "e")
        self.pick(t, "Alias")
        self.type(t, "web-old")
        t.wait_for("goes by the name")

    def test_renaming_away_from_a_match_with_an_equals_sign(self):
        t = self.start("Match originalhost=Web1\n  User deploy\n\nHost Web1\n  HostName 10.0.0.1\n")
        self.pick(t, "Web1", "e")
        self.pick(t, "Alias")
        self.type(t, "web-old")
        t.wait_for("goes by the name")

    def test_a_timeout_of_none(self):
        t = self.edit("a", "Host a\n  HostName h\nHost *\n  ConnectTimeout 5\n")
        self.pick(t, "Connect timeout")
        self.type(t, "none")
        t.wait_for("same as not set")

    def test_pasting_under_a_shorter_alias(self):
        t = self.start("Host *.example.com\n  User deploy\n")
        t.send("a", "New host")
        self.type(t, "ssh web.example.com")
        t.wait_for("What it sets")
        self.type(t, "web")
        t.wait_for("was deploy")

    def test_a_circle_never_starts(self):
        t = self.start("Host a\n  HostName h\n  ProxyJump b\nHost b\n  HostName g\n  ProxyJump a\n")
        t.send("\r", "leads back here")
        t.send("w", "leads back here")
        t.send("\r", "ssh won't take this")
        t.send("\x1b", "Q quit")
        t.send("y", "leads back here")
        self.assertEqual(t.connects(), [])

    def test_a_circle_from_a_match(self):
        t = self.start("Host gw\n  HostName h\n\nMatch originalhost *\n  ProxyJump gw\n")
        t.send("\r", "leads back here")
        self.assertEqual(t.connects(), [])

    def test_a_circle_goes_by_the_saved_file(self):
        text = "Host a\n  HostName h\n  ProxyCommand ssh -W %h:%p a\n"
        t = self.edit("a", text)
        self.pick(t, "Proxy command", "x")
        t.wait_for("unsaved changes")
        t.send("\x1b", "Q quit")
        t.send("\r", "Save first?")
        t.send("n", "leads back here")  # ssh would read the file, and that still has it
        self.assertEqual((t.connects(), self.text()), ([], text))

    def test_a_wildcard_alias_gains_something(self):
        t = self.start("Host db-*\n  User postgres\n")
        t.send("a", "New host")
        self.type(t, "ssh 10.0.0.5")
        t.wait_for("What it sets")
        self.type(t, "db-1")
        t.wait_for("doesn't get the same")
        t.wait_for("User postgres, was unset")

    def test_a_key_with_a_percent_sign(self):
        path = os.path.join(self.ssh_dir, "a%b")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path], check=True)
        t = self.edit("a", "Host a\n  HostName h\n")
        self.pick(t, "Private keys")
        t.wait_for("Enter a path...")
        self.pick(t, "Enter a path...")
        self.type(t, path)
        t.wait_for("a%")
        t.send("\r")
        t.until(lambda: "Only offer" in t.redraw(), "set")
        if "only these" in t.screen():
            t.send("n")
        self.save(t)
        self.assertIn("a%%b", self.text())


class FileTests(EditCase):
    def test_write_protected(self):
        write(self.config, "Host a\n  Port 1\n", 0o400)
        t = self.start(None)
        self.pick(t, "a", "e")
        self.pick(t, "Port")
        self.type(t, "2")
        t.send("\x1b", "Q quit")
        t.send("s", "write-protected")
        t.send("y", "Saved")
        self.assertEqual(stat.S_IMODE(os.stat(self.config).st_mode), 0o400)

    def crash(self, t: Tui) -> None:
        """kill -9."""
        os.kill(t.pid, 9)
        t.wait_exit()

    def test_edits_from_before_it_was_a_link(self):
        t = self.start("Host a\n  Port 1\n")
        self.pick(t, "a", "e")
        self.pick(t, "Port")
        self.type(t, "2")
        t.wait_for("unsaved changes")
        self.crash(t)
        os.mkdir(self.home + "/dots")
        os.rename(self.config, self.home + "/dots/ssh_config")
        os.symlink(self.home + "/dots/ssh_config", self.config)
        t = self.start(None, "Unsaved edits from")
        t.send("c", "edits are back")

    def test_half_of_a_move_is_out_of_reach(self):
        inc = write(self.home + "/extra", "Host x\n")
        t = self.start(f"Include {inc}\n\nHost mv\n  HostName h\n")
        self.pick(t, "mv", "m")
        t.wait_for("Move mv")
        t.send("f", "Move to a file")
        t.send("j\r")
        t.until(lambda: "Move to a file" not in t.redraw(), "file picked")
        t.send("\r", "Moved mv")
        self.crash(t)
        os.mkdir(self.home + "/dots")
        os.rename(inc, self.home + "/dots/extra")
        os.symlink(self.home + "/dots/extra", inc)
        # as if another config had it
        write(self.config, "Host mv\n  HostName h\n")
        for name in os.listdir(self.ssh_dir):
            if name.startswith(".config.sshcfg.base"):
                write(os.path.join(self.ssh_dir, name), "Host mv\n  HostName h\n")
            elif name.startswith(".config.sshcfg-"):
                write(os.path.join(self.ssh_dir, name), "Host y\n")
        t = self.start(None, "Unsaved edits from")
        self.assertIn("There are more in ~/extra", t.redraw())

    def test_group_is_kept_or_shut_out(self):
        path, temp = write(self.home + "/f", "x"), write(self.home + "/t", "x")
        group = os.stat(path).st_gid
        # the last three are a save taken back, that gets the old mode as it was
        for fails, mode, want in ((False, 0o640, 0o640), (True, 0o640, 0o600), (True, 0o644, 0o644),
                                  (False, 0o664, 0o664), (True, 0o664, 0o644), (True, 0o660, 0o600)):
            with mock.patch.object(m.os, "chown", side_effect=OSError if fails else None) as chown, \
                    mock.patch.object(m.os, "stat", side_effect=lambda p, *a, **k: mock.Mock(st_gid=group + (p == path))):
                m._dress(temp, path, mode)
            self.assertEqual(chown.call_args[0], (temp, -1, group + 1))
            self.assertEqual(stat.S_IMODE(os.stat(temp).st_mode), want)

    def test_no_warning_after_an_undone_move(self):
        inc = write(self.home + "/extra", "Host x\n")
        t = self.start(f"Include {inc}\n\nHost mv\n  HostName h\n")
        self.pick(t, "mv", "m")
        t.wait_for("Move mv")
        t.send("f", "Move to a file")
        t.send("j\r")
        t.until(lambda: "Move to a file" not in t.redraw(), "file picked")
        t.send("\r", "Moved mv")
        folder = os.path.join(self.home, "state", "sshcfg")
        there = lambda: [n for d, _, names in os.walk(self.home) for n in names if n.startswith("edits-")]
        self.assertEqual(len(there()), 1, folder)
        t.send("u", "Undid")
        self.assertEqual(there(), [])

    def test_edits_of_an_included_file_that_became_a_link(self):
        inc = write(self.home + "/extra", "Host x\n  Port 1\n")
        t = self.start(f"Include {inc}\n")
        self.pick(t, "x", "e")
        self.pick(t, "Port")
        self.type(t, "2")
        t.wait_for("unsaved changes")
        self.crash(t)
        os.mkdir(self.home + "/dots")
        os.rename(inc, self.home + "/dots/extra")
        os.symlink(self.home + "/dots/extra", inc)
        t = self.start(None, "Unsaved edits from")
        t.send("c", "edits are back")
        t.send("s", "Port 2")
        t.send("y", "Saved")
        with open(self.home + "/dots/extra") as f:
            self.assertEqual(f.read(), "Host x\n  Port 2\n")
        self.assertTrue(os.path.islink(inc))

    def test_notes_dont_pile_up(self):
        with_state = os.path.join(self.home, "s")
        os.makedirs(with_state + "/sshcfg")
        path = write(with_state + "/sshcfg/edits-abc_1.json", json.dumps({self.home + "/gone": "x"}))
        old = time.time() - 9999
        os.utime(path, (old, old))
        with mock.patch.dict(os.environ, XDG_STATE_HOME=with_state):
            m.Session.sweep()
        self.assertFalse(os.path.exists(path))
