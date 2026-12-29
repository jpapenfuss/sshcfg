"""What fits on a line: narrow terminals, wide characters, popups next to their row."""
from __future__ import annotations

import os
import re
import sys
import unittest

from helpers import Term, Tui, load, since, write
from test_edit import EditCase

m = load()


class EmulatorTests(unittest.TestCase):
    def term(self, data: str) -> Term:
        """A tiny terminal that got data."""
        t = Term(2, 10)
        t.feed(data.encode())
        return t

    def test_wide_takes_two(self):
        t = self.term("\u6f22b")
        self.assertEqual((t.grid[0][:3], t.x), (["\u6f22", "", "b"], 3))

    def test_combining_joins_the_one_before(self):
        t = self.term("e\u0301b")
        self.assertEqual((t.grid[0][:2], t.x), (["e\u0301", "b"], 2))
        self.assertEqual(self.term("\u6f22\u0301b").grid[0][:3], ["\u6f22\u0301", "", "b"])

    def test_half_a_wide_one_goes_away_whole(self):
        self.assertEqual(self.term("\u6f22b\rx").grid[0][:3], ["x", " ", "b"])
        self.assertEqual(self.term("\u6f22b\r\x1b[Cx").grid[0][:3], [" ", "x", "b"])
        self.assertEqual(self.term("\u6f22b\r\x1b[C\x1b[K").grid[0][:3], [" ", " ", " "])
        self.assertEqual(self.term("\u6f22b\r\x1b[X").grid[0][:3], [" ", " ", "b"])

    def test_marks_without_a_combining_class(self):
        for text in ("\u0e01\u0e31", "\u0915\u093e", "\u1112\u1161\u11ab"):  # thai, devanagari, loose hangul
            width = 2 if text[0] == "\u1112" or text[0] == "\u0915" and sys.platform == "linux" else 1
            self.assertEqual((self.term(text).x, m.cells(text)), (width, width))


LONG = "web1.production.example.com"
SHADOWED = f"Host web*\n  HostName gateway.internal.example.com\n  User ops\n\nHost web1\n  HostName {LONG}\n" \
           "  User deploy\n"
CJK = "\u6f22\u5b57\u30db\u30b9\u30c8"


class RowCase(EditCase):
    def size(self, t: Tui, cols: int, rows: int) -> None:
        t.resize(rows, cols)
        t.redraw()

    def form(self, text: str, cols: int, rows: int = 24, host: str = "web1") -> Tui:
        """In a host's form, in a window of that size."""
        t = self.edit(host, text)
        self.size(t, cols, rows)
        return t

    def row(self, t: Tui, label: str) -> str:
        """The row's text from its label on, without the scroll mark."""
        line = next(ln for ln in t.term.grid if "".join(ln[3:]).startswith(label))
        return "".join(line[3:-2]).rstrip()

    def value(self, t: Tui, label: str) -> str:
        return self.row(t, label)[m.LABEL:]

    def box(self, t: Tui) -> tuple[int, int]:
        """First and last row of the popup, its edges have to be straight."""
        grid = t.term.grid
        top = max(i for i, ln in enumerate(grid) if "\u250c" in ln)
        left, right = grid[top].index("\u250c"), grid[top].index("\u2510")
        end = next(i for i in range(top, len(grid)) if grid[i][left] == "\u2514")
        for line in grid[top + 1:end]:
            self.assertEqual((line[left], line[right]), ("\u2502", "\u2502"), "\n".join(t.lines()))
        return top, end

    def selected(self, t: Tui) -> int:
        return next(i for i, ln in enumerate(t.term.grid) if ln[1] == ">")


class StatusTests(RowCase):
    def test_value_comes_first(self):
        t = self.form(SHADOWED, 80)
        self.assertEqual(self.value(t, "Address"), LONG + "  ignored, see line 2")
        self.assertEqual(self.value(t, "User"), "deploy  ignored, see line 3")

    def test_narrow(self):
        t = self.form(SHADOWED, 60)
        self.assertEqual(self.value(t, "User"), "deploy  ignored, see line 3")
        self.assertEqual(self.value(t, "Address"), LONG[:20] + "~  ignored")

    def test_errors_stay(self):
        text = f"Host web1\n  IdentityFile ~/.ssh/{'k' * 80}\n  HostName {'h' * 80}\n" \
               f"Host *\n  IdentityFile ~/.ssh/other\n"
        t = self.form(text, 60)
        self.pick(t, "Private keys", "")
        self.assertRegex(self.value(t, "Private keys"), r"^k{10,}~  not found  \+1$")

    def test_rejected_stays(self):
        t = self.form("Host web1\n  User u\n", 60)
        self.pick(t, "Connect timeout")
        self.type(t, "x" * 80)
        t.wait_for("ssh doesn't accept this")
        t.send("a", "can't save")
        t.redraw()
        self.assertRegex(self.value(t, "Connect timeout"), r"^x{10,}~  ssh rejects this$")

    def test_scroll_mark_stands_apart(self):
        t = self.start("".join(f"Host {i}{'h' * 60}\n  HostName {'a' * 60}\n  User {'u' * 60}\n  IdentityFile {'k' * 60}\n"
                               for i in range(20)))
        self.size(t, 60, 24)
        self.assertTrue(any(ln.endswith("~ v") for ln in t.lines()), t.lines())

    def test_which_key_is_missing(self):
        keys = "  IdentityFile ~/.ssh/one\n  IdentityFile ~/.ssh/two\n"
        t = self.form("Host web1\n" + keys, 80)
        self.pick(t, "Private keys", "")
        self.assertEqual(self.value(t, "Private keys"), "one, two  not found: one, two")

    def test_help_says_what_wins_for_other_options(self):
        t = self.form("Host web*\n  Ciphers aes128-ctr\nHost web1\n  Ciphers aes256-ctr\n", 80)
        self.pick(t, "Ciphers aes256-ctr ignored, see line 2", "")
        self.assertIn("line 2 already sets Ciphers aes128-ctr", t.screen())

    @since(8, 6)
    def test_long_option_name_leaves_a_gap(self):
        t = self.form("Host web1\n  KbdInteractiveAuthentication no\n  HostbasedAcceptedAlgorithms ssh-rsa\n", 80)
        self.pick(t, "Add an option", "")
        self.assertIn("HostbasedAcceptedAlgor~ ssh-rsa", t.screen())
        self.assertIn("KbdInteractiveAuthenti~ no", t.screen())


class FooterTests(RowCase):
    def footer(self, t: Tui) -> list[str]:
        """Lines from the one with the first hint on."""
        lines = [ln.strip() for ln in t.lines()]
        return lines[max(i for i, ln in enumerate(lines) if ln.startswith(("Enter ", "/ find"))):]

    def check(self, t: Tui, *hints: str) -> None:
        """The footer has these hints on one line, and splits evenly in a narrower window."""
        self.size(t, 80, 24)
        self.assertEqual(len(self.footer(t)), 1, self.footer(t))
        for hint in hints:
            self.assertIn(hint, self.footer(t)[0])
        self.size(t, 60, 24)
        lines = self.footer(t)
        if len(lines) > 1:
            self.assertEqual(len(lines), 2)
            self.assertLess(abs(len(lines[0]) - len(lines[1])), 16, lines)

    def test_form(self):
        t = self.edit("web1", SHADOWED)
        self.check(t, "Tab section", "Esc back")
        t.send("/", "Find:")
        self.check(t)
        t.send("user\r", "N next")
        self.check(t, "N next", "Tab section", "Esc back")

    def test_read_only_form(self):
        t = self.edit("Match", "Host a\n  User u\nMatch user git\n  Port 1\n")
        t.send("/", "Find:")
        t.send("user\r", "N next")
        self.check(t, "Tab section", "Esc back")

    def test_list(self):
        t = self.start(SHADOWED)
        self.check(t, "C copy", "G defaults", "Q quit")
        t.send("d", "Delete web1?")
        t.send("y", "S save")
        self.check(t, "U undo", "S save", "Q quit")
        self.size(t, 120, 24)
        self.assertIn("C copy  D delete  G defaults", "  ".join(self.footer(t)))
        t.send("/", "Tab keep filter")
        self.check(t)


class PopupTests(RowCase):
    def beside(self, t: Tui) -> None:
        """The popup is right above or below the selected row, not on it."""
        top, end = self.box(t)
        row = self.selected(t)
        self.assertFalse(top <= row <= end, "\n".join(t.lines()))
        self.assertIn(1, (top - row, row - end))

    def test_never_covers_its_row(self):
        t = self.edit("web1", SHADOWED + "".join(f"Host h{i}\n  User u\n" for i in range(12)))
        for rows in (20, 24, 32):
            self.size(t, 80, rows)
            for label in ("Jump through", "Address family", "Add keys", "Public key", "Unknown host keys", "Share connections"):
                self.pick(t, label)
                t.wait_for("Esc cancel")
                t.redraw()
                self.beside(t)
                t.send("\x1b", "Esc back")

    def test_confirm_steps_aside(self):
        t = self.start("".join(f"Host h{i}\n  User u\n" for i in range(9)))
        self.pick(t, "h5", "d")
        t.wait_for("Delete h5?")
        t.redraw()
        self.beside(t)

    def test_cuts_through_wide_names(self):
        hosts = "".join(f"Host {'x' * (i % 2)}{CJK * 4}{i}\n  HostName {CJK * 3}\n  User {CJK * 2}\n" for i in range(8))
        t = self.start(hosts)
        for cols in (60, 80, 81):
            self.size(t, cols, 24)
            t.send("d", "Delete")
            t.redraw()
            self.box(t)
            t.send("n", "Q quit")

    def test_key_details_stay(self):
        for name in ("id_a", "id_" + "x" * 70):
            write(os.path.join(self.ssh_dir, name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")
        t = self.form(f"Host web1\n  IdentityFile ~/.ssh/{'k' * 70}\n", 60)
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        screen = t.redraw()
        self.assertRegex(screen, r"\[\*\] ~/\.ssh/k+~ not found")
        self.assertRegex(screen, r"\[ \] id_a [^~]")

    def test_one_long_alias_does_not_push_the_addresses_out(self):
        t = self.form(f"Host web1\n  User u\nHost {'a' * 60}\n  HostName 10.0.0.1\n"
                      f"Host b\n  HostName 10.0.0.2\nHost {CJK}\n  HostName 10.0.0.3\n", 60)
        self.pick(t, "Jump through")
        t.wait_for("Esc cancel")
        self.assertRegex(t.redraw(), r"\( \) a+~ ")
        t.wait_for("( ) b 10.0.0.2")
        at = {tuple(ln).index(".") for ln in t.term.grid if "10.0.0." in "".join(ln)}
        self.assertEqual(len(at), 1)


class TextTests(RowCase):
    def test_wide_help_is_not_cut_off(self):
        t = self.form(f"Host web*\n  RemoteCommand {CJK * 8}\nHost web1\n  RemoteCommand x\n", 60)
        self.pick(t, "Remote command", "")
        t.redraw()
        self.assertIn(CJK * 8 + ", and ssh", "".join(t.lines()).replace(" ", "").replace(",andssh", ", and ssh"))

    def test_long_message_is_marked(self):
        t = self.form(f"Host web*\n  RemoteCommand {'x' * 400}\nHost web1\n  RemoteCommand y\n", 60)
        self.pick(t, "Remote command")
        t.wait_for("Esc cancel")
        t.redraw()
        self.assertTrue(any(ln.endswith("xx~") for ln in t.lines()), "\n".join(t.lines()))

    def test_wide_help_is_marked_on_a_short_screen(self):
        t = self.form(f"Host web*\n  RemoteCommand {CJK * 40}\nHost web1\n  RemoteCommand x\n", 60, 14)
        self.pick(t, "Remote command", "")
        t.redraw()
        self.assertTrue(any(ln.endswith("...") for ln in t.lines()), "\n".join(t.lines()))

    def test_wrapped_lines_do_not_start_with_the_space(self):
        self.assertEqual(m.wrap("aaaa bbbb", 4), ["aaaa ", "bbbb"])
        self.assertEqual(m.wrap("cafe\u0301 au lait", 7), ["cafe\u0301 ", "au lait"])

    def test_long_section_title_is_marked(self):
        path = write(os.path.join(self.home, "d" * 90), "Host far\n  User u\n")
        t = self.start(f"Include {path}\nHost web1\n  User u\n")
        line = next(ln for ln in t.lines() if ln.startswith(" From "))
        self.assertTrue(line.endswith("~"), line)

    def test_end_of_a_long_search_stays_in_view(self):
        t = self.start(SHADOWED)
        t.send("/", "Filter:")
        t.send("q" * 90 + "END")
        self.assertIn("qEND", t.redraw())
        self.assertIn("Filter: ~q", t.screen())
        t.send("\x1b", "Q quit")
        self.pick(t, "web1", "e")
        t.wait_for("Esc back")
        t.send("/", "Find:")
        t.send("q" * 90 + "END")
        self.assertIn("qEND no match", t.redraw())


class ColorTests(RowCase):
    """Green: done. Yellow: heads-up. Red: broken."""
    RED, GREEN, YELLOW, MAGENTA = "31", "32", "33", "35"
    TERM = {"TERM": "xterm-256color", "NO_COLOR": "", "COLORFGBG": ""}

    def color(self, t: Tui, text: str) -> str:
        """The color text is in, as the number the terminal gets."""
        t.redraw()
        # redraw() paints twice and is back once the second starts, so only the first is sure to be all there
        screen = re.split(rb"\x1b\[H\x1b\[2?J", t.out)[-2].decode()
        self.assertIn(text, screen)
        return re.findall(r"\x1b\[(3\d|)m", screen[:screen.index(text)])[-1]  # "" is a reset

    def test_done_is_green(self):
        t = self.start("Host web1\n  User u\n  Port 22\nHost b\n  User u\n", **self.TERM)
        self.pick(t, "b", "d")
        t.wait_for("Delete b?")
        t.send("y", "Deleted b")
        self.assertEqual(self.color(t, "Deleted b"), self.GREEN)
        t.send("u", "Undid")
        self.assertEqual(self.color(t, "Undid"), self.GREEN)
        t.send("u", "Nothing to undo")
        self.assertEqual(self.color(t, "Nothing to undo"), self.YELLOW)
        self.pick(t, "web1", "e")
        self.pick(t, "Port", "x")
        t.wait_for("Port unset")
        self.assertEqual(self.color(t, "Port unset"), self.GREEN)

    def test_cannot_save_is_as_red_as_the_title_says(self):
        t = self.edit("web1", "Host web1\n  User u\n", **self.TERM)
        self.pick(t, "Connect timeout")
        self.type(t, "abc")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "can't save")
        t.send("s", "Can't save: ssh rejects")
        self.assertEqual(self.color(t, "1 error, can't save"), self.RED)
        self.assertEqual(self.color(t, "Can't save: ssh rejects"), self.RED)
        t.send("j")
        t.send("x", "Already unset")
        self.assertEqual(self.color(t, "Already unset"), self.YELLOW)

    def test_missing_key_is_red_in_the_picker_too(self):
        t = self.edit("web1", "Host web1\n  IdentityFile ~/.ssh/one\n  IdentityFile ~/.ssh/two\n", **self.TERM)
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        t.send("j", "> [*] ~/.ssh/two")
        t.redraw()
        self.box(t)
        self.assertEqual(self.color(t, "not found\x1b"), self.RED)

    def test_no_yellow_on_white(self):
        for value, color in (("0;15", self.MAGENTA), ("0;default;15", self.MAGENTA), ("15;0", self.YELLOW)):
            t = self.start("Host web1\n  User u\n", **{**self.TERM, "COLORFGBG": value})
            t.send("s", "Nothing to save")
            self.assertEqual(self.color(t, "Nothing to save"), color, value)
            t.close()


class ColumnTests(RowCase):
    def test_labels_do_not_squeeze_the_addresses(self):
        address = "api.prod.us-east-1.example.com"
        label = "Match originalhost git user someone"
        t = self.start(f"Host api\n  HostName {address}\n  User ops\n  IdentityFile ~/.ssh/id_work\n"
                       f"{label}\n  Port 22\nHost *.x\n  User u\n")
        self.size(t, 60, 24)
        self.assertIn(address + " ops", t.screen())
        self.assertIn(label, t.screen())
        user = next(ln for ln in t.lines() if "Alias" in ln).index("User")
        self.assertEqual(next(ln for ln in t.lines() if " *.x " in ln)[user:], "u")


if __name__ == "__main__":
    unittest.main()
