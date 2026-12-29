"""What got in people's way when they used it for real."""
from __future__ import annotations

import os
import time
import unittest

from helpers import doc, load, write
from test_edit import EditCase
from test_included import IncludedCase
from test_problems import Case

m = load()
ESC = "\x1b"


class PickerTests(EditCase):
    def test_typing_a_new_user(self):
        t = self.edit("b", "Host a\n  User ann\nHost b\n")
        self.pick(t, "User")
        t.wait_for("Someone else...")
        t.send("deploy", 'Use "deploy"')
        t.send("\r", "> User deploy")

    def test_typing_finds_what_is_there(self):
        t = self.edit("web", "Host a\n  User ann\nHost bastion\nHost web\n")
        self.pick(t, "User")
        t.wait_for("Someone else...")
        t.send("an\r", "> User ann")
        self.pick(t, "Jump through")
        t.wait_for("Somewhere else...")
        t.send("bast\r", "> Jump through bastion")

    def test_fixed_choices_take_nothing_else(self):
        t = self.edit("b", "Host b\n")
        self.pick(t, "Address family")
        t.wait_for("Enter select")
        t.send("zzz", "no match")
        self.assertNotIn('Use "', t.redraw())


class DiskTests(EditCase):
    def test_own_save_is_no_outside_change(self):
        t = self.edit("b", "Host b\n  Port 1\n")
        self.pick(t, "Port")
        self.type(t, "2")
        t.wait_for("> Port 2")
        t.send("sy", "Saved. Backup")
        self.assertNotIn("changed on disk", t.screen())
        self.assertNotIn("changed on disk", t.redraw())

    def test_not_now_can_be_reopened(self):
        t = self.start("Host b\n  Port 1\n")
        t.wait_for("> b")
        write(self.config, "Host b\n  Port 2\n")
        t.send("j", "The config changed on disk")
        t.send("n", "S shows the change again")
        t.send("s", "The config changed on disk")
        t.send("l", "Loaded the new version")

    def broken(self, editor: str) -> str:
        """What an editor for the tests does, as a script."""
        path = os.path.join(self.home, "ed.sh")
        write(path, editor, 0o700)
        return "/bin/sh " + path

    def test_editor_for_a_broken_config(self):
        write(self.config, "Host b\n  Prot 22\n")
        t = self.start(None, "Line 2 says: Prot 22", VISUAL=self.broken('sed s/Prot/Port/ "$1" > "$1.x"; cat "$1.x" > "$1"\n'))
        t.wait_for("Open ~/.ssh/config in sh now?")
        t.send("\r", "> b")

    def test_editor_question_in_a_locale_that_lacks_the_characters(self):
        write(self.config, "Host b\n  Prot \u6f22\n")
        t = self.start(None, "Line 2 says: Prot ?", VISUAL=self.broken("exit 1\n"), PYTHONIOENCODING="ascii")
        t.wait_for("Open ~/.ssh/config in sh now?")
        t.send("n\r")
        self.assertEqual(t.wait_exit(), 1)
        self.assertNotIn(b"Traceback", t.out)

    def test_still_broken_asks_again_and_no_leaves(self):
        write(self.config, "Host b\n  Prot 22\n")
        t = self.start(None, "in sh now?", VISUAL=self.broken("exit 0\n"))
        t.send("\r")
        t.until(lambda: t.screen().count("in sh now?") == 2, "no second question")
        t.send("n\r")
        self.assertEqual(t.wait_exit(), 1)
        self.assertEqual([n for n in os.listdir(self.ssh_dir) if "sshcfg" in n], [])


    def test_what_they_typed_comes_before_a_middle_match(self):
        t = self.edit("b", "Host a\n  User joanna\nHost b\n")
        self.pick(t, "User")
        t.wait_for("Someone else...")
        t.send("ann\r", "> User ann")

    def test_renames_and_addresses(self):
        t = self.edit("10.0.0.1", "Host 10.0.0.1 z\n")
        self.pick(t, "Alias")
        self.type(t, "gate z")
        t.wait_for("gate has no address, so ssh looks for gate now and not 10.0.0.1.")
        t = self.edit("a.example.com", "Host gate*\n  HostName 6.6.6.6\nHost a.example.com\n  User x\n")
        self.pick(t, "Alias")
        self.type(t, "gate")
        t.wait_for("Keep connecting to a.example.com?")
        t.send("y", "gate* sets another address for gate though, 6.6.6.6.")


class CommandHopTests(EditCase):
    def test_finds_the_host(self):
        for command, host in (("ssh -W %h:%p bastion", "bastion"), ("ssh -q -W %h:%p me@bastion", "bastion"),
                              ("exec /usr/bin/ssh -p 22 bastion -W %h:%p", "bastion"), ("ssh bastion nc %h %p", "bastion"),
                              ("ssh -i ~/.ssh/k -qW %h:%p bastion 2>/dev/null", "bastion"), ("nc %h %p", None),
                              ("ssh", None), ("ssh -F /dev/null -W %h:%p bastion", None), ("ssh -W %h:%p", None), ("cloudflared access ssh --hostname %h", None),
                              ('ssh -o "StrictHostKeyChecking no" -W %h:%p bastion', "bastion"),
                              ('ssh -i "~/my key" -W %h:%p me@bastion', "bastion"), ("ssh -oForwardAgent=no -W %h:%p bastion", "bastion"),
                              ("ssh -lFred -W %h:%p \"bastion\"", "bastion"), ("ssh -F/dev/null -W %h:%p bastion", None),
                              ("ssh -qF /dev/null -W %h:%p bastion", None), ("ssh -W %h:%p -- ssh://me@bastion:22", "bastion")):
            at = m.command_hop(command)
            self.assertEqual(at and command[at[0]:at[1]], host, command)

    def test_rename_follows_it(self):
        text = "Host bastion\n  Port 1\n\nHost a\n  ProxyJump bastion\n\nHost b\n  ProxyCommand ssh -q -W %h:%p me@bastion\n"
        t = self.edit("bastion", text)
        self.pick(t, "Alias")
        self.type(t, "gate")
        t.wait_for("a, b jump through bastion")
        t.send("y", "updated 2 hosts")
        self.save(t)
        self.assertEqual(self.text(), text.replace("bastion", "gate"))

    def test_filter_and_delete_know_it(self):
        t = self.start("Host bastion\n\nHost b\n  ProxyCommand ssh -W %h:%p bastion\n\nHost c\n")
        t.send("/via:bastion\t", "Esc show all")
        self.assertIn("> b", t.redraw())
        t.send(ESC, "bastion")
        self.pick(t, "bastion", "d")
        t.wait_for("b jumps through it and will stop working")


class MoveFocusTests(IncludedCase):
    def test_same_alias_in_both_files(self):
        t = self.both("Host dup\n  HostName 10.0.0.1\n", "Host dup\n  HostName 10.0.0.2\n")
        self.pick(t, "dup", "mj")
        t.wait_for("~/work > Move dup")
        t.send("j\r")
        t.pump(0.3)
        if "move anyway" in t.redraw():
            t.send("y")
        t.wait_for("Moved dup to ~/work")
        self.assertIn("> dup 10.0.0.2", t.redraw())

    def test_groups_of_an_included_file(self):
        t = self.both("#### Acme ####\n\nHost db1\n\n#### Initech ####\n\nHost db2\n")
        t.wait_for("From ~/work, Acme")
        t.wait_for("From ~/work, Initech")


class FindingTests(Case):
    def test_two_forwards_on_one_port(self):
        f = self.one("Host a\n  LocalForward 8080 h:80\n  LocalForward 8080 i:80\n")
        self.assertIn("only one of them can work", f.why)
        self.none("Host a\n  LocalForward 8080 h:80\n  LocalForward 8081 i:80\n")
        self.none("Host a\n  LocalForward 8080 x:80\n\nHost *\n  LocalForward 8080 x:80\n")
        # ssh opens neither then
        two = "  LocalForward 8080 h:80\n  LocalForward 8080 i:80\n"
        self.none("Host a\n  ClearAllForwardings yes\n" + two)
        self.none("Host a\n" + two + "Host *\n  ClearAllForwardings yes\n")
        self.one("Host a\n  ClearAllForwardings no\n" + two + "Host *\n  ClearAllForwardings yes\n")

    def test_agent_neither_on_nor_off(self):
        self.assertIn("ForwardAgent no", self.fixed("Host a\n  ForwardAgent yess\n"))
        for good in ("yes", "no", "/run/agent", "$SSH_AUTH_SOCK", "~/s"):
            self.none(f"Host a\n  ForwardAgent {good}\n")

    def test_include_without_a_file(self):
        self.assertIn("finds no file", self.one("Include /nowhere/*\n").what)

    def test_twins_become_one(self):
        self.assertEqual(self.fixed("Host a\n  User x\n\nHost b\n\nHost a\n  Port 2\n"),
                         "Host a\n  User x\n  Port 2\n\nHost b\n")
        # what's in between would win now
        self.assertIsNone(self.one("Host a\n  User x\n\nHost ?\n  Port 1\n\nHost a\n  HostName h\n\nHost *\n  Port 9\n"
                                   .replace("Port 9", "Compression yes").replace("HostName h", "LocalForward 1 a:1")
                                   .replace("  Port 1\n", "  LocalForward 2 b:2\n")).fix)

    def test_twins_with_a_comment_stay(self):
        self.assertIsNone(self.one("Host a\n  Port 1\n\nHost a\n  User u\n  # ask Bob\n  Compression yes\n").fix)

    def test_twins_with_an_include_stay(self):
        path = write(self.home + "/inc", "Host a\n  User z\n")
        found = self.find(f"Host a\n  Port 1\n\nHost a\n  Include {path}\n")
        self.assertEqual([f.fix for f in found if "set up twice" in f.what], [None])

    def test_open_key_can_be_closed(self):
        path = self.key("k", 0o644)
        f = self.one(f"Host a\n  IdentityFile {path}\n")
        self.assertEqual(f.fix.close, path)

    def test_summary_mentions_the_order(self):
        a, b = b"Host a\n  Port 1\nHost b\n  Port 2\n", b"Host b\n  Port 2\nHost a\n  Port 1\n"
        self.assertIn("order differs", m.summary(a, b))
        self.assertIn("Only comments", m.summary(a, b"# x\n\n" + a))

    def test_summary_of_other_line_endings(self):
        """It said every host changed."""
        a = b"Host a\n  Port 1\n\nHost b\n  Port 2\n"
        self.assertEqual(m.summary(a, a.replace(b"\n", b"\r\n")), "Only line endings differ")
        self.assertEqual(m.summary(a.replace(b"\n", b"\r\n"), a), "Only line endings differ")
        self.assertEqual(m.summary(a, a.replace(b"\n", b"\r\n").replace(b"Port 2", b"Port 3")), "Changed: b")
        self.assertEqual(m.summary(a, a[:-1]), "Only line endings differ")


if __name__ == "__main__":
    unittest.main()
