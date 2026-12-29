import signal
import unittest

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


if __name__ == "__main__":
    unittest.main()
