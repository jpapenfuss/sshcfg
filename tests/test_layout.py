import unittest

from helpers import load

m = load()


class LayoutTests(unittest.TestCase):
    def test_pad(self):
        self.assertEqual(m.pad("ab", 4), "ab  ")
        self.assertEqual(m.pad("abcdef", 4), "abc~")
        self.assertEqual(m.pad("\u6f22\u5b57", 6), "\u6f22\u5b57  ")  # two cells each
        self.assertEqual(m.pad("a\x1bb", 3), "a?b")

    def test_column_widths(self):
        rows = [("Alias", "Address"), ("a", "10.0.0.5")]
        self.assertEqual(m.column_widths(rows, 80), [5, 8])
        self.assertEqual(m.column_widths([("abc", "x" * 50)], 30), [3, 25])

    def test_wrap_keeps_indent_and_blank_lines(self):
        self.assertEqual(m.wrap("", 10), [""])
        self.assertEqual(m.wrap("  ab", 10), ["  ab"])
        self.assertEqual("".join(m.wrap("+  " + "x" * 30, 10)), "+  " + "x" * 30)


if __name__ == "__main__":
    unittest.main()
