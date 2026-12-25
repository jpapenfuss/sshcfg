from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, write

m = load()


class IncludeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def file(self, name: str, text: str = "", mode: int = 0o600) -> str:
        """Write a file in the ssh folder. Returns its path."""
        return write(os.path.join(self.dir, name), text, mode)

    def names(self, text: str) -> list[str]:
        """The files a config with that text includes, in order. Without any complaints."""
        sources, errors, notes = m.load_includes(doc(text), self.dir)
        self.assertEqual((errors, notes), ([], []))
        return [os.path.relpath(s.path, self.dir) for s in sources]

    def test_glob_order_skips_dotfiles(self):
        for n in ("b", "a", ".hidden"):
            self.file("config.d/" + n)
        os.mkdir(os.path.join(self.dir, "config.d", "dir"))
        self.assertEqual(self.names("Include config.d/*\n"), ["config.d/a", "config.d/b"])

    def test_several_paths_and_quotes(self):
        self.file("a b"), self.file("c")
        self.assertEqual(self.names('Include "a b" c\n'), ["a b", "c"])

    def test_environment(self):
        self.file("sub/x")
        with mock.patch.dict(os.environ, VV=self.dir + "/sub"):
            self.assertEqual(self.names("Include ${VV}/x\n"), ["sub/x"])

    def test_unset_environment_is_an_error(self):
        _, errors, _ = m.load_includes(doc("Include ${NOPE_X}/x\n"), self.dir)
        self.assertIn("NOPE_X", errors[0])

    def test_missing_is_silent(self):
        self.assertEqual(self.names("Include nope\n"), [])

    def test_token_path_is_a_note(self):
        sources, errors, notes = m.load_includes(doc("Include %h.conf\n"), self.dir)
        self.assertEqual((sources, errors), ([], []))
        self.assertIn("unresolved", notes[0])

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_unreadable_is_an_error(self):
        path = self.file("secret", mode=0)
        self.assertIn(path, m.load_includes(doc("Include secret\n"), self.dir)[1][0])

    def test_self_include_stops(self):
        self.file("loop", "Include loop\nInclude loop\n")
        errors = m.load_includes(doc("Include loop\n"), self.dir)[1]
        self.assertEqual(len(errors), 1)
        self.assertIn("nested", errors[0])

    def test_match_exec_spellings(self):
        for text in ('Match exec="x"', 'Match !exec "x"', 'match EXEC "x"', 'Match host h !Exec="x"'):
            self.assertTrue(m.has_match_exec(doc(text + "\n"), []), text)
        self.assertFalse(m.has_match_exec(doc("Match user git\n"), []))
        self.assertFalse(m.has_match_exec(doc("Host exec\n"), []))

    def test_match_exec_odd_spellings(self):
        # ssh ran the command for every one of these
        for text in ('=Match exec "x"', '""Match exec "x"', '"" Match exec "x"', '"Match" exec "x"',
                     '"Match"exec "x"', 'Mat"ch"exec "x"', 'Match host "*"exec "x"',
                     'Match "exec" "x"', 'Match ex"ec" "x"', 'Match "exec=x"', "Match 'exec' x"):
            self.assertTrue(m.has_match_exec(doc(text + "\n"), []), text)
        self.assertFalse(m.has_match_exec(doc("# Match exec x\nHost a\n"), []))

    def test_quoted_include_keyword(self):
        self.file("x")
        self.assertEqual(self.names('Incl"ude" x\n'), ["x"])

    def test_scan_continues_after_an_error(self):
        self.file("x", "Match exec y\n")
        sources, errors, _ = m.load_includes(doc("Include ${NOPE_X}/a\nInclude x\n"), self.dir)
        self.assertEqual((len(errors), len(sources)), (1, 1))

    def test_unsure_globs_are_notes(self):
        # python and ssh glob these differently
        for pattern in ("x[[:digit:]]", "x[^a]", "a\\\\\\\\*b"):
            sources, _, notes = m.load_includes(doc(f"Include {pattern}\n"), self.dir)
            self.assertEqual((sources, len(notes)), ([], 1), pattern)

    def test_tilde_ignores_home_like_ssh(self):
        with mock.patch.dict(os.environ, HOME=self.dir), mock.patch.object(m, "ssh_home", return_value=self.dir + "/real"):
            self.file("inc"), self.file("real/inc2")
            self.assertEqual(self.names("Include ~/inc ~/inc2\n"), ["real/inc2"])

    def test_include_under_host(self):
        self.file("x", 'Host inner\nMatch exec "true"\n')
        d = doc("Host a\n  Include x\n")
        sources = m.load_includes(d, self.dir)[0]
        self.assertEqual([r.label for r in m.host_rows(d, sources)], ["a"])
        self.assertTrue(m.has_match_exec(d, sources))

    def test_rows(self):
        self.file("x", "Host inc\n  User u\nHost *.inc\n")
        d = doc("Host web web1\n  HostName h\n  User u\n  IdentityFile ~/.ssh/k\n"
                "Host *.x\nMatch user git\nHost *\n  Include x\n")
        rows = m.host_rows(d, m.load_includes(d, self.dir)[0])
        self.assertEqual([r.label for r in rows],
                         ["web", "web1", "*.x", "Match user git", "Defaults (Host *)", "inc"])
        self.assertEqual([r.alias for r in rows], ["web", "web1", None, None, None, "inc"])
        self.assertIs(rows[0].block.header, rows[1].block.header)
        self.assertEqual((rows[0].hostname, rows[0].user, rows[0].key), ("h", "u", "k"))
        self.assertIsNone(rows[0].source)
        self.assertEqual(rows[-1].source, os.path.join(self.dir, "x"))


if __name__ == "__main__":
    unittest.main()
