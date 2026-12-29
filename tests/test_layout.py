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



class FlagTests(unittest.TestCase):
    """What the title row says is up with the config, see App.flags()."""

    def flags(self, room: int, keep: int = 0, unread: str = "", errors: int = 0, checked: bool = True,
              outdated: bool = False, modified: bool = False) -> str:
        """What the title row says in room cells, keep of them for the title. unread is the file that can't be read."""
        app = m.App.__new__(m.App)
        app.problems, app.checked = ["x"] * errors, checked
        app.unread = [f"/home/x/.ssh/{unread}: Permission denied"] if unread else []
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
