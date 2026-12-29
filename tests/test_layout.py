import ctypes
import platform
import signal
import sys
import unicodedata
import unittest
from unittest import mock

from helpers import load

m = load()


class LayoutTests(unittest.TestCase):
    def test_pad(self):
        self.assertEqual(m.pad("ab", 4), "ab  ")
        self.assertEqual(m.pad("abcdef", 4), "abc~")
        self.assertEqual(m.pad("\u6f22\u5b57", 6), "\u6f22\u5b57  ")  # two cells each
        self.assertEqual(m.pad("a\x1bb", 3), "a?b")

    def test_pad_is_as_wide_as_asked(self):
        for text in ("", "abc", "\u6f22\u5b57\u6f22", "cafe\u0301s"):
            for width in range(8):
                self.assertEqual(m.cells(m.pad(text, width)), width, (text, width))
        self.assertEqual((m.pad("abc", 0), m.pad("abc", -1), m.pad("abc", 1)), ("", "", "~"))

    def test_cut_start_ends(self):
        def late(*_: object) -> None:
            raise AssertionError("still at it")
        old = signal.signal(signal.SIGALRM, late)
        signal.alarm(5)
        try:
            self.assertEqual([m.cut_start("abcdef", w) for w in (-1, 0, 1, 2, 4, 6)], ["", "", "~", "~f", "~def", "abcdef"])
            self.assertEqual([m.cut_start("", w) for w in (-1, 0, 1)], [""] * 3)
            self.assertEqual(m.cut_start("\u6f22\u5b57\u6f22\u5b57", 4), "~\u5b57")
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)

    def test_column_widths(self):
        rows = [("Alias", "Address"), ("a", "10.0.0.5")]
        self.assertEqual(m.column_widths(rows, 80), [5, 8])
        self.assertEqual(m.column_widths([("abc", "x" * 50)], 30), [3, 25])

    def test_wrap_keeps_indent_and_blank_lines(self):
        self.assertEqual(m.wrap("", 10), [""])
        self.assertEqual(m.wrap("  ab", 10), ["  ab"])
        self.assertEqual("".join(m.wrap("+  " + "x" * 30, 10)), "+  " + "x" * 30)

    def test_wrap_keeps_marks_on_their_letter(self):
        for text in ("e\u0301" * 6, "ab e\u0301\u0302" + "e\u0301" * 9 + " cd", "\u0301\u0301abc"):
            for width in range(1, 8):
                lines = m.wrap(text, width)
                self.assertEqual("".join(lines), text)
                self.assertFalse([ln for ln in lines[1:] if ln and m.cells(ln[0]) == 0], (text, width, lines))
                self.assertFalse([ln for ln in lines if m.cells(ln.rstrip(" ")) > width], (text, width, lines))

    def test_wrap_in_no_room_at_all(self):
        for width in (0, -3):
            self.assertEqual(m.wrap("ab c", width), m.wrap("ab c", 1))
            self.assertEqual(m.wrap("\u6f22\u5b57", width), m.wrap("\u6f22\u5b57", 1))



class CellTests(unittest.TestCase):
    def test_vowel_signs(self):
        # KA and a vowel sign next to it. Linux gives that a column of its own, with a mark above it never does
        for beside, wide in ((True, 2), (False, 1)):
            with mock.patch.object(m, "_BESIDE", beside):
                self.assertEqual((m.cells("\u0915\u093e"), m.cells("\u0915\u0947")), (wide, 1))

    @unittest.skipUnless(sys.platform == "linux" and platform.libc_ver()[0] == "glibc", "others count differently")
    def test_same_as_the_terminal(self):
        width = ctypes.CDLL(None).wcwidth
        for c in map(chr, [*range(0x300, 0x370), *range(0x900, 0xe00)]):
            if unicodedata.category(c)[0] == "M" and width(ord(c)) >= 0:
                self.assertEqual(m.cells(c), width(ord(c)), hex(ord(c)))


class FlagTests(unittest.TestCase):
    """What the title row says is up with the config, see App.flags()."""

    def flags(self, room: int, keep: int = 0, unread: str = "", errors: int = 0, checked: bool = True,
              outdated: bool = False, modified: bool = False) -> str:
        """What the title row says in room cells, keep of them for the title. unread is the file that can't be read."""
        app = m.App.__new__(m.App)
        app.problems, app.checked = ["x"] * errors, checked
        app.unread = [m.Unread("Permission denied", f"/home/x/.ssh/{unread}")] if unread else []
        app.outdated, app.modified = lambda: outdated, lambda: modified
        return app.flags(room, keep)

    def test_all_of_it_when_it_fits(self):
        self.assertEqual(self.flags(60), "")
        self.assertEqual(self.flags(60, modified=True), "unsaved changes")
        self.assertEqual(self.flags(60, unread="work", errors=2, modified=True), "can't read work, 2 errors, can't save")
        self.assertEqual(self.flags(80, 20, "work", 1, False, True),
                         "Not checked by ssh, changed on disk, can't read work, 1 error, can't save")

    def test_long_file_name_gets_cut(self):
        said = self.flags(40, unread="x" * 60 + ".conf", modified=True)
        self.assertEqual(said, "can't read " + "x" * 11 + "~, unsaved changes")
        self.assertEqual(m.cells(said), 40)

    def test_file_name_makes_room_for_the_title(self):
        self.assertEqual(self.flags(40, 12, "x" * 60, modified=True), "can't read xxxxxxx~, unsaved changes")
        # but a few letters of it stay, the title gets cut then
        self.assertEqual(self.flags(40, 30, "x" * 60, modified=True), "can't read xxxxxxx~, unsaved changes")
        self.assertEqual(self.flags(40, 30, "work.cfg", modified=True), "can't read work.cfg, unsaved changes")

    def test_wide_file_name(self):
        said = self.flags(36, unread="\u914d\u7f6e\u6587\u4ef6\u914d\u7f6e\u6587\u4ef6.conf", modified=True)
        self.assertEqual(said, "can't read \u914d\u7f6e\u6587~, unsaved changes")
        self.assertEqual(m.cells(said), 35)

    def test_file_name_that_is_not_text(self):
        self.assertEqual(self.flags(60, unread="a\x1b[2Jb"), "can't read a?[2Jb")

    def test_the_last_ones_stay_when_not_all_fit(self):
        # whether it can be saved is what they must not miss
        self.assertEqual(self.flags(42, 0, "work.cfg", 1, False, True), "~ can't read work.cfg, 1 error, can't save")
        self.assertEqual(self.flags(41, 0, "work.cfg", 1, False, True), "~ 1 error, can't save")
        self.assertEqual(self.flags(10, errors=12), "12 errors, can't save")

if __name__ == "__main__":
    unittest.main()
