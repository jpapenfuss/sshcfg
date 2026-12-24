import os
import shutil
import unittest
from unittest import mock

from helpers import Tui, load, write
from test_edit import EditCase
from test_ui import CONFIG, UiCase

m = load()

# what 8.7 and older say, going by their readconf.c
OLD_SSH = """#!/bin/sh
for a in "$@"; do
  case "$a" in
    PubkeyAuthentication=unbound|PubkeyAuthentication=host-bound)
      echo "command-line line 0: unsupported option \\"${{a#*=}}\\"." >&2; exit 255;;
  esac
done
exec {real} "$@"
"""

# python loads this before sshcfg, so it sees a curses built without wide characters
NARROW = """\
import curses
real = curses.initscr


class window:
    def __init__(self, scr):
        self.scr = scr

    def __getattr__(self, name):
        if name == "get_wch":
            raise AttributeError(name)
        return getattr(self.scr, name)


curses.window = window
curses.initscr = lambda: window(real())
"""


class ChoiceTests(EditCase):
    def choices(self):
        t = self.edit("web1")
        self.pick(t, "Public key login")
        t.wait_for("(unset)")
        return t.screen()

    def test_old_ssh_is_not_offered_new_choices(self):
        os.chmod(write(os.path.join(self.bin, "ssh"), OLD_SSH.format(real=shutil.which("ssh"))), 0o700)
        screen = self.choices()
        self.assertIn(") yes", screen)
        self.assertNotIn(") unbound", screen)  # the help still names them
        self.assertNotIn(") host-bound", screen)

    def test_no_verdict_keeps_every_choice(self):
        field = m.FIELD["pubkeyauthentication"]
        with mock.patch.dict(os.environ, PATH=self.home):
            self.assertEqual(m.accepted_choices(field), list(field.choices))


class LocaleTests(UiCase):
    TEXT = "Host a\n  User \u6f22b\n"

    def test_missing_locale_keeps_borders_and_text(self):
        screen = self.start(self.TEXT, LC_ALL="xx_YY.UTF-8").redraw()
        self.assertIn("\u2500" * 5, screen)
        self.assertIn("\u6f22", screen)

    def test_one_bad_category_leaves_the_charset_alone(self):
        # python turns a plain C into UTF-8 by itself unless told not to
        t = self.start(self.TEXT, LC_ALL="", LANG="", LC_CTYPE="C", LC_TIME="xx_YY.UTF-8", PYTHONCOERCECLOCALE="0")
        self.assertIn("-----", t.redraw())
        self.assertTrue(t.out.isascii())

    def test_c_locale_stays_ascii(self):
        t = self.start(self.TEXT, LC_ALL="C")
        self.assertIn("-----", t.redraw())
        self.assertTrue(t.out.isascii())


class CursesTests(UiCase):
    def test_narrow_curses_is_refused(self):
        write(os.path.join(self.home, "py", "sitecustomize.py"), NARROW)
        t = self.start(CONFIG, "wide character", PYTHONPATH=os.path.join(self.home, "py"))
        self.assertEqual(t.wait_exit(), 1)
        self.assertNotIn(b"Traceback", t.out)
        self.assertNotIn(Tui.CLEAR, t.out)
        self.assertEqual(self.temps(), [])


if __name__ == "__main__":
    unittest.main()
