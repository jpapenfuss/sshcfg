"""Values ssh rejects and the user kept anyway."""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, since, write
from test_edit import EditCase

m = load()

TWO = "Host a\n  User u\n\nHost b\n  Port 22\n"


class AppCase(unittest.TestCase):
    """App without curses, but with the real ssh -G."""

    def app(self, text: str) -> m.App:
        """An App on a config with that text. It says yes to every question and keeps them in asked."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        app = m.App.__new__(m.App)
        app.files, app.heirs = {}, {}
        app.store = m.Store(write(os.path.join(self.dir, "c"), text))
        self.addCleanup(app.store.close)
        app.doc, app.checked, app.note, app.note_good = app.store.load(), True, "", False
        app.problems, app.undos, app.layers, app.focus, app.filter = [], [], [None], None, ""
        app.rows = []
        app.refresh_rows()
        app.asked = []
        app.confirm = lambda title, lines, actions: app.asked.append(lines) or "a"
        return app

    def set(self, app: m.App, host: str, key: str, value: str) -> int:
        """Set it from host's own form. Returns how often it asked."""
        before = len(app.asked)
        index = next(b.index for b in app.doc.blocks() if host in b.patterns)
        self.assertTrue(app.set(index, key, [value], host if m.is_concrete(host) else None), app.note)
        return len(app.asked) - before

    def marked(self, app: m.App) -> list[str]:
        """The lines it lists as problems."""
        return [app.doc.lines[p.line - 1].raw.strip() for p in app.problems if p.line]


class AcceptedTests(AppCase):
    def test_editing_another_host_keeps_it(self):
        app = self.app(TWO)
        self.assertEqual(self.set(app, "a", "hostname", "%z"), 1)
        self.assertEqual(self.set(app, "b", "port", "23"), 0)
        self.assertEqual(self.marked(app), ["HostName %z"])
        self.assertEqual(len(app.problems), 1)

    def test_fixing_it_clears_it(self):
        app = self.app(TWO)
        self.set(app, "a", "hostname", "%z")
        self.assertEqual(self.set(app, "a", "hostname", "h"), 0)
        self.assertEqual(app.problems, [])

    def test_undo_on_a_full_disk(self):
        app = self.app(TWO)
        self.set(app, "a", "port", "99")
        with mock.patch.object(app.store, "_publish", side_effect=OSError(28, "No space left")):
            app.undo()
        with app.whole() as (path, _), open(path) as f:  # what v and every check read
            self.assertEqual(f.read(), TWO)
        self.assertTrue(app.quit())
        self.assertFalse(app.store.leave())  # or the next start offers the undone edit

    @since(7, 8)
    def test_a_syntax_error_does_not_hide_it(self):
        # ssh gives up on those before it looks at any %
        app = self.app(TWO)
        self.set(app, "a", "hostname", "%z")
        self.assertEqual(self.set(app, "b", "port", "99999"), 1)
        self.assertCountEqual(self.marked(app), ["HostName %z", "Port 99999"])
        self.assertEqual(len([n for n in os.listdir(self.dir) if ".sshcfg-" in n]), 1)  # checking takes a second copy
        self.assertEqual(self.set(app, "b", "port", "23"), 0)
        self.assertEqual(self.marked(app), ["HostName %z"])

    def test_wildcard_and_environment(self):
        # neither host has a % of its own
        for text, key, value in (("Host w1\n  Port 1\n\nHost w*\n  Port 2\n\nHost b\n", "hostname", "%z"),
                                 ("Host w1\n  Port 1\n\nHost w*\n  Port 2\n\nHost b\n", "user", "${SSHCFG_NOPE}")):
            app = self.app(text)
            alone = write(os.path.join(self.dir, "alone"), f"{key} {value}\n")
            if m._ssh_g(["-F", alone, "--", "x"]).returncode == 0:
                continue  # OpenSSH 9.6 leaves a ${} in User as it is
            self.set(app, "w*", key, value)
            self.assertEqual(self.set(app, "w1", "port", "3"), 1)
            self.assertEqual(self.set(app, "b", "port", "4"), 0)
            self.assertEqual(self.marked(app), [f"{m.FIELD[key].name} {value}"])

    def test_timeout_keeps_it(self):
        app = self.app(TWO)
        self.set(app, "a", "hostname", "%z")
        with mock.patch.object(m, "validate", side_effect=m.NotChecked("too long")):
            self.assertEqual(self.set(app, "b", "port", "23"), 0)
        self.assertEqual(len(app.problems), 1)

    def test_ordinary_edit_runs_ssh_once(self):
        app = self.app("Host a\n  HostName %h\n\nHost b\n  HostName %h.x\n")
        with mock.patch.object(m, "_ssh_g", wraps=m._ssh_g) as ssh:
            self.set(app, "b", "port", "23")
        self.assertEqual(ssh.call_count, 1)


class AskTests(AppCase):
    @since(8, 6)
    def test_same_text_on_another_host_asks(self):
        for key, first, second in (("connecttimeout", "abc", "xyz"), ("hostname", "%z", "%z")):
            app = self.app(TWO)
            self.assertEqual(self.set(app, "a", key, first), 1)
            self.assertEqual(self.set(app, "b", key, second), 1)
            self.assertEqual(self.set(app, "b", "port", "23"), 0)
            self.assertEqual(len(app.problems), 2)

    def test_second_percent_error_with_other_text_asks(self):
        app = self.app(TWO)
        self.set(app, "a", "hostname", "%z")
        self.assertEqual(self.set(app, "b", "hostname", "%y"), 1)
        self.assertNotIn("%z", "".join(app.asked[-1]))

    def test_shared_block_is_one_error(self):
        app = self.app("Host a a2\n  User u\n\nHost b\n")
        self.set(app, "a", "hostname", "%z")
        self.assertEqual(self.set(app, "b", "port", "23"), 0)
        self.assertEqual(len(app.problems), 1)

    def test_error_in_defaults_is_one_error(self):
        app = self.app("Host a\n  HostName %h\n\nHost b\n  HostName %h\n\nHost *\n  Port 1\n")
        self.assertEqual(self.set(app, "*", "controlpath", "/x%q"), 1)
        self.assertEqual(self.set(app, "b", "hostname", "%h.x"), 0)
        self.assertEqual(self.marked(app), ["ControlPath /x%q"])


class MarkTests(AppCase):
    def test_follows_its_line(self):
        for key, value, raw in (("connecttimeout", "abc", "ConnectTimeout abc"), ("hostname", "%z", "HostName %z")):
            app = self.app(TWO)
            self.set(app, "b", key, value)
            line = app.problems[0].line
            self.set(app, "a", "port", "24")
            self.assertEqual(self.marked(app), [raw])
            self.assertEqual(app.problems[0].line, line + 1)
            app.undo()
            self.assertEqual(self.marked(app), [raw])
            self.assertEqual(app.problems[0].line, line)

    def test_undo_brings_back_the_problems(self):
        app = self.app(TWO)
        self.set(app, "a", "connecttimeout", "abc")
        accepted = app.problems
        self.set(app, "a", "connecttimeout", "5")
        self.assertEqual(app.problems, [])
        app.undo()
        self.assertEqual(app.problems, accepted)
        app.undo()
        self.assertEqual(app.problems, [])

    def test_skips_lines_ssh_did_not_mean(self):
        # %r is fine in the first two, and ssh never gets to the last
        app = self.app("Host a\n  IdentityFile ~/%r\n  ControlPath /x%r\n  Port 1\n\nHost a*\n  HostName %r\n")
        self.set(app, "a", "hostname", "%r")
        self.assertEqual(app.problems[0].line, 5)


class SaveMessageTests(AppCase):
    def rejected(self, text: str, edit: str = "") -> tuple[str, str | None]:
        """Save something ssh rejects. Returns the message, and the row it selects."""
        app = self.app(text)
        app.doc.lines += doc(edit or "# x\n").lines
        self.assertFalse(app.save())
        return app.note, app.focus and app.focus.label

    @since(8, 6)
    def test_says_where(self):
        for text, want, focus in (
                ("Host app01\n  Ciphers foo\n", "Ciphers on app01 (line 2): Bad SSH2 cipher spec 'foo'.", "app01"),
                ("Host a b\n  Ciphers foo\n", "Ciphers on a b (line 2): Bad SSH2", "a"),
                ("Ciphers foo\nHost a\n", "Ciphers at the top of the file (line 1): Bad SSH2", None),
                ("Host *\n  Ciphers foo\n", "Ciphers in Defaults (line 2): Bad SSH2", "Defaults (Host *)"),
                ("Match user git\n  Ciphers foo\n", "Ciphers in Match user git (line 2): Bad SSH2", "Match user git"),
                ("Host a\n  HostName %z\n", "HostName on a (line 2): vdollar_percent_expand: unknown", "a"),
                # two suspects ssh won't choose between, so no line
                ("Match all\n  HostName %z\nHost a\n  Port 1\n  IdentityFile ~/%z\n",
                 "this: vdollar_percent_expand: unknown", None)):
            note, at = self.rejected(text)
            self.assertIn(f"Can't save: ssh rejects {want}", note)
            self.assertEqual(at, focus)

    @since(7, 8)
    def test_included_file(self):
        app = self.app("Host a\n")
        inc = write(os.path.join(self.dir, "inc"), "Host db1\n  Port 1\n")
        app.doc.lines[:0] = doc(f"Include {inc}\n").lines
        app.refresh_rows()
        write(inc, "\nHost db1\n  Port 99999\n")  # broken behind our back
        self.assertFalse(app.save())
        self.assertIn(f"ssh rejects Port on db1 in {inc} (line 3): Bad port", app.note)
        self.assertEqual(app.focus and app.focus.label, "db1")

    def test_no_line_but_a_host(self):
        app = self.app("Host a\n")
        app.doc.lines += doc("# x\n").lines
        with mock.patch.object(app, "check", return_value=[m.Problem(None, "nope", "a")]):
            app.save()
        self.assertEqual(app.note, "Can't save: ssh rejects this on a: nope")
        self.assertEqual(app.focus and app.focus.label, "a")

    def test_unchecked_save_mentions_it(self):
        app = self.app(TWO)
        app.warn = app.good = app.bad = app.dim = 0
        self.set(app, "a", "hostname", "%z")
        with mock.patch.object(m, "validate", side_effect=m.NotChecked("too long")):
            self.assertTrue(app.save())
        self.assertIn("It rejected this before", app.asked[-1][0][0][0])

    def test_form_leaves_the_list_alone(self):
        app = self.app("Host a\n  Ciphers foo\n")
        app.layers = [None, None]
        app.doc.lines += doc("# x\n").lines
        app.save()
        self.assertIsNone(app.focus)


class ScreenTests(EditCase):
    def test_flag_and_mark_survive_and_save_finds_it(self):
        t = self.edit("b", "Host a\n  User u\n\nHost b\n  Port 22\n")
        self.pick(t, "Address")
        self.type(t, "%z")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "Address %z ssh rejects this")
        t.send("\x1b", "q quit")
        self.pick(t, "a", "e")
        t.wait_for("Esc back")
        self.pick(t, "Port")
        self.type(t, "23")
        t.wait_for("Port 23")
        t.wait_for("1 error, can't save")
        t.send("\x1b", "q quit")
        t.send("/a\t", "Filter: a")
        t.send("s", "Can't save: ssh rejects HostName on b (line 7):")
        self.assertIn("> b", t.redraw())


if __name__ == "__main__":
    unittest.main()
