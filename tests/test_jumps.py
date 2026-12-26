from __future__ import annotations

import os
import subprocess
import unittest

from helpers import Tui, doc, load, since, write
from test_edit import EditCase

m = load()

GATE = "Host gate\n  HostName 1.2.3.4\n\n"
DB = "Host db\n  ProxyJump gate\n\n"
MATCH = "Match user git\n  ProxyJump gate\n"
NOT_UPDATED = "Match user git wasn't updated, Match blocks are read-only"


class ParseTests(EditCase):
    def ssh_says(self, value: str) -> str:
        """What ssh makes of a ProxyJump."""
        path = write(self.config, f"Host t\n  ProxyJump {value}\n")
        out = subprocess.run(["ssh", "-G", "-F", path, "t"], capture_output=True, text=True,
                             env={**os.environ, "HOME": self.home})
        self.assertEqual(out.returncode, 0, out.stderr)
        return next(ln.split(" ", 1)[1] for ln in out.stdout.splitlines() if ln.startswith("proxyjump "))

    @since(8, 6)
    def test_hosts_as_ssh_reads_them(self):
        for value, host, plain in (("[fe80::1]:22", "fe80::1", "[fe80::1]:22"),
                                   ("u@[fe80::1]", "fe80::1", "u@[fe80::1]"),
                                   ("[gate]:22", "gate", "gate:22"),
                                   ("u@dom@gate", "gate", "u@dom@gate"),
                                   ("ssh://gate/", "gate", "gate"),
                                   ("ssh://u@gate:22/", "gate", "u@gate:22"),
                                   ("gate:ssh", "gate", "gate:22")):
            with self.subTest(value):
                self.assertEqual(self.ssh_says(value), plain)
                self.assertEqual(m.hops(value), [host])
                self.assertEqual(m.hops(f"a,{value},b"), ["a", host, "b"])

    def test_a_slash_needs_the_scheme(self):
        self.assertEqual(m.hops("gate/"), [])

    def test_replace_keeps_the_rest(self):
        for value, old, new, want in (("[fe80::1]:22", "fe80::1", "gate", "gate:22"),
                                      ("u@gate:22", "gate", "fe80::1", "u@[fe80::1]:22"),
                                      ("[fe80::1],b", "fe80::1", "fe80::2", "[fe80::2],b"),
                                      ("u@dom@gate", "gate", "bast", "u@dom@bast"),
                                      ("u@gate@b", "gate", "bast", "u@gate@b"),
                                      ("a,ssh://gate/", "gate", "bast", "a,ssh://bast/"),
                                      ("ssh://u@gate:22/", "gate", "bast", "ssh://u@bast:22/")):
            with self.subTest(value):
                self.assertEqual(m.replace_hop(value, old, new), want)

    def test_jumpers_are_in_any_kind_of_block(self):
        d = doc("ProxyJump gate\n" + DB + MATCH)
        self.assertEqual([b.kind for b in m.jumpers(d, "gate")], ["preamble", "host", "match"])


class DeleteTests(EditCase):
    def delete(self, text: str, expect: str = "Delete gate?") -> str:
        """The screen that asks before deleting gate."""
        t = self.start(text)
        self.pick(t, "gate", "d")
        t.wait_for(expect)
        return t.redraw()

    def test_top_of_file_and_match_count(self):
        self.assertIn("top of file, Match user git jump through it and will stop working",
                      self.delete("ProxyJump gate\n\n" + GATE + MATCH))

    def test_another_block_still_has_the_alias(self):
        self.assertNotIn("jumps through", self.delete(GATE + DB + "Host gate other\n  Port 1\n"))

    def test_its_own_jump_does_not_count(self):
        self.assertNotIn("through", self.delete("Host gate\n  ProxyJump gate\n"))

    def test_remaining_pattern_still_matches(self):
        self.assertNotIn("jumps through", self.delete("Host gate gate*\n  Port 1\n" + DB, "Remove gate?"))

    def test_remaining_pattern_excludes_it(self):
        self.assertIn("db jumps through it", self.delete("Host gate g* !gate\n  Port 1\n" + DB, "Remove gate?"))

    def test_a_wildcard_elsewhere_may_do(self):
        self.assertIn("db jumps through it and may stop working",
                      self.delete(GATE + DB + "Host g*\n  User u\n"))


class RenameTests(EditCase):
    def rename(self, text: str, new: str = "bast", expect: str | None = None) -> Tui:
        """Give gate another name. expect is what shows up if that asks something."""
        t = self.edit("gate", text)
        self.pick(t, "Alias")
        self.type(t, new)
        if expect:
            t.wait_for(expect)
        else:
            t.wait_for("> Alias " + new)
        return t

    def test_esc_goes_back_to_the_prompt(self):
        t = self.rename(GATE + DB, expect="Rename gate?")
        t.wait_for("C cancel")
        t.send("\x1b", "Enter accept")
        self.assertIn("bast", t.redraw())
        t.send("ion\r", "Rename gate?")
        t.send("y", "> Alias bastion")
        self.save(t)
        self.assertEqual(self.text(), (GATE + DB).replace("gate", "bastion"))

    def test_giving_up_changes_nothing(self):
        t = self.rename(GATE + DB, expect="Rename gate?")
        t.send("\x1b", "Enter accept")
        t.send("\x1b", "> Alias gate")
        self.assertNotIn("unsaved changes", t.redraw())

    def test_update_is_confirmed(self):
        t = self.rename(GATE + DB, expect="Rename gate?")
        t.send("y", "Renamed gate to bast and updated 1 host. U undoes it.")
        t.send("u", "Undid: renaming gate")
        self.assertIn("> Alias gate", t.redraw())
        self.assertNotIn("unsaved changes", t.screen())

    def test_plural(self):
        t = self.rename(GATE + DB + "Host web\n  ProxyJump u@gate:22\n", expect="Rename gate?")
        t.send("y", "Renamed gate to bast and updated 2 hosts. U undoes it.")

    def test_top_of_file_is_updated(self):
        text = "ProxyJump gate\n\n" + GATE
        t = self.rename(text, expect="top of file jumps through gate. Point it to bast too?")
        t.send("y", "Renamed gate to bast and updated the top of the file. U undoes it.")
        self.save(t)
        self.assertEqual(self.text(), text.replace("gate", "bast"))

    def test_top_of_file_is_not_a_host(self):
        t = self.rename("ProxyJump gate\n\n" + GATE + DB, expect="Rename gate?")
        t.send("y", "Renamed gate to bast and updated the top of the file and 1 host. U undoes it.")

    def test_match_is_left_alone(self):
        t = self.rename(GATE + DB + MATCH, expect="db jumps through gate. Point it to bast too?")
        t.wait_for("Match user git won't be updated, Match blocks are read-only")
        t.send("y", "updated 1 host. U undoes it.")
        t.wait_for("Match user git jumps through gate, which is gone now")
        self.assertIn(NOT_UPDATED, t.redraw())
        self.save(t)
        self.assertEqual(self.text(), (GATE + DB).replace("gate", "bast") + MATCH)

    def test_only_a_match(self):
        t = self.rename(GATE + MATCH)
        t.wait_for("Match user git jumps through gate, which is gone now")
        self.assertIn(NOT_UPDATED, t.redraw())

    def test_two_matches(self):
        t = self.rename(GATE + MATCH + MATCH.replace("git", "svn"))
        t.wait_for("Match user git, Match user svn jump through gate, which is gone now")
        t.wait_for("Match user git, Match user svn weren't updated")

    def test_leave_as_is(self):
        t = self.rename(GATE + DB, expect="Rename gate?")
        t.send("n", "db jumps through gate, which is gone now")
        self.save(t)
        self.assertEqual(self.text(), GATE.replace("gate", "bast") + DB)

    def test_another_block_still_has_the_alias(self):
        t = self.rename(GATE + DB + "Host other gate\n  Port 1\n")
        self.assertNotIn("jumps through", t.redraw())

    def test_its_own_jump_does_not_count(self):
        t = self.rename("Host gate\n  ProxyJump gate\n")
        self.assertNotIn("gone", t.redraw())

    def test_remaining_pattern_still_matches(self):
        t = self.rename("Host gate gate*\n  Port 1\n\n" + DB, "gate*")
        self.assertNotIn("jumps through", t.redraw())

    def test_replaced_by_a_pattern_that_misses(self):
        t = self.rename(GATE + DB, "gate?")
        t.wait_for("db jumps through gate, which is gone now")

    def test_left_with_a_wildcard_elsewhere(self):
        t = self.rename(GATE + DB + "Host g*\n  User u\n", expect="Rename gate?")
        t.send("n", "db jumps through gate, which only wildcards match now")
        self.assertNotIn("gone", t.redraw())

    def test_ipv6_alias(self):
        text = "Host fe80::1\n  Port 1\n\nHost db\n  ProxyJump u@[fe80::1]:22\n"
        t = self.edit("fe80::1", text)
        self.pick(t, "Alias")
        self.type(t, "fe80::2")
        t.wait_for("Keep connecting to fe80::1?")
        t.send("n", "Rename fe80::1?")
        t.send("y", "updated 1 host")
        self.save(t)
        self.assertEqual(self.text(), text.replace("fe80::1", "fe80::2"))


if __name__ == "__main__":
    unittest.main()
