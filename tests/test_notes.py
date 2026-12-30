from __future__ import annotations

import os
import unittest

from helpers import doc, load, write
from test_edit import EditCase

m = load()

LONG = ("billing server, ask Sam before rebooting because the nightly export holds a lock on the "
        "ledger and nobody has fixed that since the move")


def host(d: m.Document, alias: str = "web") -> m.Block:
    return next(b for b in d.blocks() if alias in b.patterns)


def note(text: str, alias: str = "web") -> list[str]:
    d = doc(text)
    return m.get_note(d, host(d, alias))


class ReadTests(unittest.TestCase):
    def above(self, *lines: str) -> list[str]:
        """The note of a host with these lines above it."""
        return note("Port 1\n\n" + "".join(ln + "\n" for ln in lines) + "Host web\n  User x\n")

    def test_comment_above_the_host(self):
        self.assertEqual(self.above("# billing server, ask Sam"), ["billing server, ask Sam"])
        self.assertEqual(self.above("#billing", "##  ask Sam "), ["billing", "ask Sam"])
        self.assertEqual(self.above("# one", "#", "# two"), ["one", "two"])
        self.assertEqual(self.above(), [])

    def test_blank_line_between(self):
        self.assertEqual(self.above("# loose", ""), [])
        self.assertEqual(self.above("# loose", "", "# mine"), ["mine"])

    def test_switched_off_settings(self):
        for line in ("#  Port 2222", "#Port=2222", "# User bob", "# hostname 10.0.0.4", "#LogLevel DEBUG",
                     "# ProxyCommand nc the %h", "# LocalForward 80 a:80", "# Compression yes", "## Tunnel yes",
                     "# IdentityFile \"~/my key\"", "# Include ~/work", "# Match user git", "# Host old",
                     "# Host old old.x", "# Port 22 # was this"):
            self.assertEqual(self.above(line), [], line)
            self.assertEqual(self.above("# mine", line)[1:], [], line)

    def test_prose_that_starts_like_a_setting(self):
        for line in ("Host for billing", "Host key changed in May", "Port 2222 is blocked, use 22", "User: bob",
                     "User", "Port forwarding box", "Compression broken", "Include this in the audit",
                     "Match the staging setup", "Tunnel to the office", "Tag", "User bob, not root"):
            self.assertEqual(self.above("# " + line), [line], line)

    def test_note_next_to_a_switched_off_setting(self):
        self.assertEqual(self.above("# billing", "#Port 22", "# ask Sam"), ["billing", "ask Sam"])

    def test_switched_off_host_keeps_its_comments(self):
        self.assertEqual(self.above("# the old box", "#Host old", "# slow", "#  Port 22"), [])
        self.assertEqual(self.above("# the old box", "#Host old", "#  Port 22", "# billing"), ["billing"])

    def test_headings(self):
        for lines in (["######## PROD ########"], ["#### PROD"], ["# --- prod ---"], ["# == prod =="],
                      ["#----------", "# PROD", "#----------"], ["#####", "# PROD", "# east", "#####"],
                      ["# \u2500\u2500\u2500 prod"], ["#", "#"], ["# *****"]):
            self.assertEqual(self.above(*lines), [], lines)
            self.assertEqual(self.above(*lines, "# mine"), ["mine"], lines)

    def test_lines_for_programs(self):
        for line in ("# vim: set ft=sshconfig:", "# vim:ts=4", "# ex: ts=4", "# -*- mode: conf -*-",
                     "# BEGIN ANSIBLE MANAGED BLOCK"):
            self.assertEqual(self.above(line), [], line)
        self.assertEqual(self.above("# ex: the old box"), ["ex: the old box"])

    def test_other_places(self):
        self.assertEqual(note("Host web # billing\n  Port 1\n"), ["billing"])
        self.assertEqual(note("Host web\n  # billing\n  # ask Sam\n  Port 1\n  # odd port\n"), ["billing", "ask Sam"])
        self.assertEqual(note("# above\nHost web # behind\n  # below\n  Port 1\n"), ["above"])
        self.assertEqual(note("# above\nHost web # Port 1\n"), ["above"])

    def test_next_hosts_note_isnt_ours(self):
        text = "Host web\n# theirs\nHost b\n"
        self.assertEqual((note(text), note(text, "b")), ([], ["theirs"]))

    def test_odd_bytes(self):
        d = m.Document.from_bytes(b"# caf\xe9\r\nHost web\r\n")
        self.assertEqual(m.get_note(d, host(d)), ["caf\udce9"])
        self.assertEqual(self.above("# \u0431\u0438\u043b\u043b\u0438\u043d\u0433"), ["\u0431\u0438\u043b\u043b\u0438\u043d\u0433"])

    def test_match_has_none(self):
        d = doc("# x\nMatch user git\n")
        self.assertEqual(m.get_note(d, d.blocks()[1]), [])


class WriteTests(unittest.TestCase):
    def set(self, old: str, text: str, want: str, alias: str = "web") -> None:
        """Replace a host's note, compare the whole file and read the note back."""
        d = m.Document.from_bytes(old.encode("utf-8", "surrogateescape"))
        m.set_note(d, host(d, alias), text)
        self.assertEqual(d.to_bytes().decode("utf-8", "surrogateescape"), want)
        self.assertEqual(" ".join(m.get_note(d, host(d, alias))).split(), text.split())

    def test_first_note(self):
        self.set("Port 1\nHost web\n", "ask Sam", "Port 1\n# ask Sam\nHost web\n")
        self.set("Port 1\r\n\r\nHost web", "x", "Port 1\r\n\r\n# x\r\nHost web")
        self.set("#Port 2\nHost web\n", "x", "#Port 2\n# x\nHost web\n")

    def test_typed_the_hash_too(self):
        d = doc("Host web\n")
        m.set_note(d, host(d), "# ask Sam")
        self.assertEqual(d.to_bytes(), b"# ask Sam\nHost web\n")

    def test_long_one_wraps_and_reads_back(self):
        d = doc("Host web\n")
        m.set_note(d, host(d), LONG)
        lines = d.to_bytes().decode().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertLess(max(map(len, lines)), 80)
        self.assertEqual(" ".join(m.get_note(d, host(d))), LONG)
        m.set_note(d, host(d), "")
        self.assertEqual(d.to_bytes(), b"Host web\n")

    def test_only_the_changed_line_moves(self):
        old = "#billing\n#Port 22\n#  ask   Sam \n# vpn\nHost web\n"
        self.set(old, "billing ask Sam vpn only", old.replace("# vpn", "# vpn only"))
        self.set(old, "invoices ask Sam vpn", old.replace("#billing", "#invoices"))
        self.set(old, "billing vpn", old.replace("#  ask   Sam \n", ""))
        self.set(old, "", "#Port 22\nHost web\n")

    def test_paragraphs(self):
        old = "# one\n#\n# two\nHost web\n"
        self.set(old, "one three", "# one\n#\n# three\nHost web\n")
        self.set(old, "one", "# one\nHost web\n")
        self.set(old, "two", "# two\nHost web\n")
        self.set(old, "", "Host web\n")

    def test_same_text_changes_nothing(self):
        old = "#a   b\n#\n# c\nHost web\n"
        self.set(old, "a b c", old)
        self.set("# # a\nHost web\n", "# a", "# # a\nHost web\n")

    def test_a_single_long_line_stays_one(self):
        self.set(f"# {LONG}\nHost web\n", LONG + " again", f"# {LONG} again\nHost web\n")

    def test_behind_the_alias(self):
        self.set("Host web  #billing \n", "x # y", "Host web  #x # y \n")
        self.set("Host web # billing\r\n  Port 1\r\n", "", "Host web\r\n  Port 1\r\n")

    def test_inside(self):
        self.set("Host web\r\n\t# a\r\n\tPort 1\r\n", "b", "Host web\r\n\t# b\r\n\tPort 1\r\n")
        self.set("Host web\n  # a", "b", "Host web\n  # b")
        self.set("Host web\n#Port 1\n  # a\nHost b\n", "", "Host web\n#Port 1\n\nHost b\n")
        self.set("Host web\n# a\n  # b\nHost b\n", "c", "Host web\n  # c\nHost b\n")
        self.set("Host web\n# a\n  # b\nHost b\n", "a", "Host web\n  # a\nHost b\n")

    def test_odd_bytes_stay(self):
        self.set("# caf\udce9\n# x\nHost web\n", "caf\udce9 y", "# caf\udce9\n# y\nHost web\n")

    def test_break_never_makes_a_setting(self):
        for pad in range(50, 80):
            text = "w" * pad + " Port 22 Port 23"
            d = doc("Host web\n")
            m.set_note(d, host(d), text)
            self.assertEqual(" ".join(m.get_note(d, host(d))), text)

    def test_what_wouldnt_read_back_is_refused(self):
        for text in ("Port 22", "Host old", "=== prod", "-----", "vim: x"):
            d = doc("Host web\n")
            with self.assertRaisesRegex(ValueError, "Try other words"):
                m.set_note(d, host(d), text)
            self.assertEqual(d.to_bytes(), b"Host web\n", text)

    def test_copy_brings_only_the_note(self):
        for old, new in (("#### PROD\n# ask Sam\n#Port 1\nHost web\n  User x\n", "# ask Sam\nHost b\n  User x\n"),
                         ("Host web # ask Sam\n  User x\n", "Host b # ask Sam\n  User x\n"),
                         ("Host web\n  # ask Sam\n  User x\n", "Host b\n  # ask Sam\n  User x\n")):
            d = doc(old)
            m.copy_host(d, host(d), "b")
            self.assertEqual(d.to_bytes().decode(), old + "\n" + new)


class NoteUiTests(EditCase):
    TEXT = "# billing server, ask Sam\n#Port 9\nHost web\n  HostName 10.0.0.5\n\nHost b\n  Port 2\n"

    def test_preview_form_and_filter(self):
        t = self.start(self.TEXT)
        t.wait_for("# billing server, ask Sam HostName 10.0.0.5")
        t.send("/sam\t", "Filter: sam")
        self.assertNotIn("   b ", "\n".join(t.lines()))
        t.send("\x1b", "g defaults")
        t.send("ej", "> Note billing server, ask Sam")
        self.assertIn("1 comment here: it isn't part of the note", t.redraw())

    def test_edit_clear_undo_save(self):
        t = self.edit("web", self.TEXT)
        self.pick(t, "Note")
        t.wait_for("Ctrl-U clear")
        t.send(" first\r", "> Note billing server, ask Sam first")
        t.send("x", "Note removed. u brings it back.")
        t.send("x", "There's no note.")
        t.send("u", "Undid: the note on web")
        self.save(t)
        self.assertEqual(self.text(), self.TEXT.replace("Sam\n", "Sam first\n"))

    def test_add_and_refusal(self):
        t = self.edit("b", self.TEXT)
        self.pick(t, "Note")
        self.type(t, "Port 22")
        t.wait_for("Try other words")
        self.type(t, "spare")
        t.wait_for("> Note spare")
        self.save(t)
        self.assertEqual(self.text(), self.TEXT.replace("Host b", "# spare\nHost b"))

    def test_esc_leaves_it(self):
        t = self.edit("web", self.TEXT)
        self.pick(t, "Note")
        t.send("zzz\x1b", "> Note billing server, ask Sam")
        t.send("\x1b", "q quit")
        self.assertNotIn("unsaved", t.redraw())

    def test_copy(self):
        t = self.start(self.TEXT)
        t.send("c", "new alias")
        self.type(t, "web2")
        t.wait_for("The note came along")
        self.assertIn("> Address", t.redraw())
        self.assertIn("Note billing server, ask Sam", t.redraw())

    def test_new_host_starts_at_the_address(self):
        t = self.start(self.TEXT)
        t.send("a", "New host")
        self.type(t, "new")
        t.wait_for("> Address")

    def test_included_is_read_only(self):
        inc = write(os.path.join(self.home, "work"), "# ask Kim\nHost db\n  Port 1\n", 0o400)
        t = self.start(f"Include {inc}\n")
        t.wait_for("# ask Kim")
        t.send("ej", "> Note ask Kim")
        t.send("\r", "~/work is read-only here: you can't write there.")
        t.send("x", "~/work is read-only here: you can't write there.")

    def test_long_note(self):
        t = self.start(f"# {LONG} {LONG}\n# {LONG}\nHost web\n  Port 1\n")
        t.wait_for("...")
        self.assertIn("Port 1", t.redraw())
        t.send("ej", "since the move billing server")  # in full, where the help goes

    def test_defaults(self):
        t = self.start("Host a\n\n# keep this last\nHost *\n  User x\n")
        t.send("g", "> Note keep this last")
        t.send("x", "Note removed")
        t.redraw()
        self.assertFalse([ln for ln in t.lines() if ln[3:].startswith("Note  ")])
        self.save(t)
        self.assertEqual(self.text(), "Host a\n\nHost *\n  User x\n")



class LastLineTests(unittest.TestCase):
    def test_file_without_a_newline_at_the_end(self):
        d = doc("Host web1\n  # billing server\n  #Port 2222\n  # ask Sam first")
        m.set_note(d, d.blocks()[1], "Sam's box")
        self.assertEqual(d.to_bytes(), b"Host web1\n  # Sam's box\n  #Port 2222\n")


if __name__ == "__main__":
    unittest.main()
