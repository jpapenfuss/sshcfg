from __future__ import annotations

import unittest

from helpers import since
from test_edit import EditCase
from test_focus import ListCase

# two of everything that goes wrong in a config that's been around for years
MESSY = """\
Host web1
\tHostName 10.0.0.1
\tUser deploy

Host web2
\tHostName 10.0.0.2
\tUser deploy

Host nas
  HostName nas.lan
  Port 22
  Port 2022

# which one is right??
Host nas
  HostName 192.168.1.10
  User admin
  LocalForward 1 a:1

Host inner
  ProxyJump nas

Match user git
  Port 22

Host *
  Compression yes
"""


class FilterTests(ListCase):
    def test_no_match_keeps_your_place(self):
        t = self.start(MESSY)
        t.send("j/zzz", "Nothing matches")
        t.send("\x1b")
        self.at(t, "web2", 5)

    def test_place_survives_changes_made_in_between(self):
        t = self.start(MESSY)
        t.send("j/zzz\t", "Nothing matches")
        t.send("a", "New host")
        self.type(t, "new")
        t.wait_for("> Address")
        self.back(t)
        t.send("/zzz\t", "Nothing matches")
        t.send("u", "Undid: adding new")
        t.send("\x1b")
        t.redraw()
        self.assertNotIn("Filter", t.screen())
        self.assertIn("\n > ", "\n".join(t.lines()))

    def test_ctrl_w_takes_one_word(self):
        t = self.start(MESSY)
        t.send("/deploy web2\x17", "> web1")
        self.assertIn("Filter: deploy", t.redraw())
        t.send("web2")
        t.wait_for("> web2")


class PickerTests(EditCase):
    def picker(self, keys: str) -> str:
        """The jump host picker after pressing keys."""
        t = self.edit("inner", MESSY)
        self.pick(t, "Jump through")
        t.wait_for("> (*) nas")
        t.send(keys)
        return t.redraw()

    def test_find_then_esc_stays_put(self):
        self.assertIn("> ( ) web2", self.picker("/web2\x1b"))

    def test_nothing_found_then_esc_goes_back(self):
        self.assertIn("> ( ) web1", self.picker("j/zzz\x1b"))

    def test_shows_the_address_ssh_would_use(self):
        self.assertIn("(*) nas nas.lan", self.picker(""))

    @since(7, 8)
    def test_lists_take_the_keys_the_form_does(self):
        t = self.edit("nas", MESSY.replace("  Port 2022\n", "  LocalForward 2 b:2\n"))
        self.pick(t, "Local forwards", " ")
        t.wait_for("Esc done")
        t.send(" ", "Use this forward")
        t.send("\x1b")
        t.redraw()
        t.send("x", "Removed 2 b:2")


class DiffTests(EditCase):
    def test_scrolls_like_the_lists(self):
        t = self.start("".join(f"Host h{n}\n  ProxyJump old\n\n" for n in range(40)) + "Host old\n")
        self.pick(t, "h0", "")
        t.send("/old\t", "> old")
        t.send("e", "> Alias")
        t.send("\r", "Enter accept")
        self.type(t, "new")
        t.send("y", "updated 40 hosts")
        t.send("s", "Save these changes?")
        t.redraw()

        def top() -> int:
            return int(t.redraw().split(" of ")[0].split()[-1].split("-")[0])
        start = top()
        t.send("\x04")
        half = top()
        self.assertGreater(half, start)
        t.send("\x06")
        self.assertGreater(top() - half, half - start)
        t.send("\x02\x15")
        self.assertEqual(top(), start)
        self.assertEqual(self.text().count("old"), 41)


class MessageTests(EditCase):
    def test_match_is_not_offered_for_editing(self):
        t = self.start(MESSY)
        self.pick(t, "Match user git", "\r")
        t.wait_for("can't connect")
        self.assertNotIn("to edit it", t.redraw())


class PreviewTests(EditCase):
    def test_marks_lines_ssh_ignores(self):
        t = self.start(MESSY)
        self.pick(t, "nas", "")
        screen = t.redraw()
        self.assertIn("Port 2022 ignored, see line 11", screen)
        self.assertNotIn("Port 22 ignored", screen)
        t.send("j", "HostName 192.168.1.10 ignored, see line 10")
        self.assertIn("LocalForward 1 a:1", t.redraw())
        self.assertEqual(t.screen().count("ignored"), 1)


class SameAgainTests(EditCase):
    def test_next_form_opens_at_the_last_change(self):
        t = self.edit("web1", MESSY)
        self.pick(t, "User")
        self.pick(t, "( ) admin")
        t.wait_for("> User admin")
        t.send("\x1b", "Q quit")
        t.send("je", "> User deploy")
        t.send("\x1b", "Q quit")
        self.save(t)
        t.send("e", "> Alias web2")

    def test_looking_around_does_not_count(self):
        t = self.edit("web1", MESSY)
        self.pick(t, "User", "")
        t.send("\x1b", "Q quit")
        t.send("je", "> Alias web2")

    def test_missing_row_starts_at_the_top(self):
        t = self.edit("web1", MESSY.replace("\tUser deploy\n", "\tLogLevel DEBUG\n", 1))
        self.pick(t, "LogLevel", "x")
        t.wait_for("Removed LogLevel")
        t.send("\x1b", "Q quit")
        t.send("je", "> Alias web2")


if __name__ == "__main__":
    unittest.main()
