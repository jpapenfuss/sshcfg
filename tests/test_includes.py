from __future__ import annotations

import os
import random
import subprocess
import tempfile
import unittest
from unittest import mock

from helpers import doc, load, since, write

m = load()
FILLS = m.fills_includes  # the real one


class IncludeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        filled = mock.patch.object(m, "fills_includes", lambda: True)  # whatever this ssh does
        filled.start()
        self.addCleanup(filled.stop)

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

    def test_unset_environment_is_skipped(self):
        # ssh goes on without it, and with what's behind it
        self.file("x")
        self.assertEqual(self.names("Include ${NOPE_X}/x x\n"), ["x"])
        _, errors, _ = m.load_includes(doc("Include ${}/x\n"), self.dir)
        self.assertIn("no name", errors[0])

    def test_environment_without_the_closing_brace(self):
        self.file("x")
        with mock.patch.dict(os.environ, VV=self.dir):
            for arg in ("${VV", "${VV}/${VV/x", "x${", "${NOPE_X}/${VV"):
                sources, errors, _ = m.load_includes(doc(f"Include {arg}\nInclude x\n"), self.dir)
                self.assertEqual(errors, [f"{arg}: the }} after ${{ is missing"])
                self.assertEqual(len(sources), 1)  # we go on, to show what there is
            self.assertEqual(self.names("Include ${VV}/x}\n"), [])  # that } is just part of the name

    @since(10, 0)  # older ones take ${ for part of the file's name
    def test_ssh_refuses_one_without_the_closing_brace(self):
        path = write(os.path.join(self.dir, "c"), "Include ${VV/x\n")
        out = subprocess.run(["ssh", "-G", "-F", path, "h"], stdin=subprocess.DEVNULL, capture_output=True)
        self.assertNotEqual(out.returncode, 0)

    def test_a_file_that_is_really_called_that(self):
        # an old ssh reads it, and if we can't tell which kind this is we have to ask before it runs
        for name in ("${NOPE_X}", "${HOME}"):
            path = self.file(f"{name}/x", "Match exec y\n")
            d = doc(f"Include {name}/x\n")
            for fills, found, notes in ((True, [], 0), (False, [path], 0), (None, [], 1)):
                with self.subTest(name, fills=fills), mock.patch.object(m, "fills_includes", lambda: fills):
                    sources, errors, said = m.load_includes(d, self.dir)
                    self.assertEqual(([s.path for s in sources], errors, len(said)), (found, [], notes))

    def test_whether_this_ssh_fills_in_variables(self):
        path = self.file("c", "Include ${VV}/x\n")
        self.file("x", "Port 77\n")
        out = subprocess.run(["ssh", "-G", "-F", path, "h"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             env={**os.environ, "VV": self.dir})
        self.assertEqual(FILLS(), "\nport 77\n" in out.stdout)

    def test_an_old_ssh_gets_a_reason(self):
        self.file("x", "Host a\n")
        d = doc("Include ${VV}/x\n")
        with mock.patch.dict(os.environ, VV=self.dir):
            for fills, said in ((True, []), (False, ["doesn't fill in"])):
                with mock.patch.object(m, "fills_includes", lambda: fills):
                    found = m.find_mistakes(d, m.load_includes(d, self.dir)[0], set())
                    self.assertEqual(["doesn't fill in"] * sum("doesn't fill in ${NAME}" in f.why for f in found), said)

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
        sources, errors, _ = m.load_includes(doc("Include ${}/a\nInclude x\n"), self.dir)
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


class SeveralFilesTests(unittest.TestCase):
    """The same file read twice is one document, and edits take the place of what's on disk."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)

    def file(self, name: str, text: str) -> str:
        return write(os.path.join(self.dir, name), text)

    def test_read_twice_is_one_document(self):
        a = self.file("a", "Host x\n  Port 1\n")
        os.symlink(a, self.dir + "/link")
        d = doc("Include a link\nInclude a\n")
        sources, errors, _ = m.load_includes(d, self.dir)
        self.assertEqual((len(sources), len({id(s.doc) for s in sources}), errors), (3, 1, []))
        self.assertEqual([r.alias for r in m.host_rows(d, sources) if r.alias], ["x"])

    def test_edits_instead_of_the_disk(self):
        inner = self.file("inner", "Host x\n  Port 1\n")
        self.file("outer", "Include inner\n")
        self.file("new", "Host new\n")
        for edited, want in (("Host y\n", ["y"]), ("Include new\n", ["new"])):
            mine, d = doc(edited), doc("Include outer\n")
            sources = m.load_includes(d, self.dir, lambda p: mine if p == inner else m.read_document(p))[0]
            self.assertIs(sources[1].doc, mine)
            self.assertEqual([r.alias for r in m.host_rows(d, sources) if r.alias], want)

    def test_nested_include_counts_once_per_reading(self):
        self.file("inner", "Host x\n  LocalForward 1 a:1\n")
        self.file("outer", "Include inner\n")
        d = doc("Include outer\nInclude outer\n")
        sources = m.load_includes(d, self.dir)[0]
        self.assertEqual(len(sources), 4)
        for lines in ([ln for _, ln, _ in m.Ledger(d, sources).lines("x")], [o.line for o, _ in m.reach(d, sources, "x")]):
            self.assertEqual([ln.key for ln in lines], ["localforward"] * 2)
        wins = m.OrderCheck(d, sources).wins(d.blocks(), "x")
        self.assertEqual(len(wins["localforward"]), 2)

    def test_only_looks_in_files_that_lead_to_the_host(self):
        for n in range(3):
            self.file(f"inner{n}", f"Host in{n}\n  Port {n + 1}\n")
            self.file(f"outer{n}", f"Include inner{n}\nHost out{n}\n  User u{n}\n")
        d = doc("Include outer*\n")
        ledger = m.Ledger(d, m.load_includes(d, self.dir)[0])
        for name, want in ("in1", ["outer1"]), ("out2", ["outer2"]), ("nobody", []):
            self.assertEqual([os.path.basename(s.path) for s in ledger.behind(d.lines[0], name)], want, name)
        self.assertEqual([ln.value for _, ln, _ in ledger.lines("in1")], ["2"])

    def test_always_looks_where_a_match_or_ssh_decides(self):
        self.file("plain", "Host a\n  Port 1\n")
        for text in "Match user x\n  Port 2\n", "Include %h.conf\n":
            self.file("deep", text)
            self.file("outer", "Include deep\n")
            d = doc("Include plain outer\n")
            ledger = m.Ledger(d, m.load_includes(d, self.dir)[0])
            self.assertEqual([os.path.basename(s.path) for s in ledger.behind(d.lines[0], "nobody")], ["outer"], text)


class ReadFileTests(unittest.TestCase):
    """App.read_file() hands out the same Document while the file says the same, and never an old one."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = write(os.path.join(os.path.realpath(tmp.name), "work"), "Host a\n  Port 1\n")
        self.app = m.App.__new__(m.App)
        self.app.files, self.app.stores, self.app.stamps, self.app.as_read = {}, {}, {}, {}

    def parses(self) -> tuple[m.Document, int]:
        """What read_file() returns, and how many files it parsed for that."""
        with mock.patch.object(m.Document, "from_bytes", side_effect=m.Document.from_bytes) as parsed:
            return self.app.read_file(self.path), parsed.call_count

    def test_same_content_isnt_parsed_again(self):
        first, n = self.parses()
        self.assertEqual((first.to_bytes(), n), (b"Host a\n  Port 1\n", 1))
        self.assertEqual(self.parses(), (first, 0))

    def test_new_content_under_the_old_stamp_shows(self):
        first = self.app.read_file(self.path)
        st = os.stat(self.path)
        with open(self.path, "r+") as f:  # same inode, same size
            f.write("Host b\n  Port 2\n")
        os.utime(self.path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(m.App.stamp_of(self.path), self.app.stamps[self.path])
        second = self.app.read_file(self.path)
        self.assertEqual(second.to_bytes(), b"Host b\n  Port 2\n")
        self.assertIsNot(second, first)
        self.assertEqual(self.parses(), (second, 0))

    def test_changed_and_changed_back_keeps_the_document(self):
        first = self.app.read_file(self.path)
        write(self.path, "Host b\n")
        self.assertEqual(self.app.read_file(self.path).to_bytes(), b"Host b\n")
        write(self.path, "Host a\n  Port 1\n")
        self.assertEqual(self.app.read_file(self.path).to_bytes(), b"Host a\n  Port 1\n")
        self.assertEqual(first.to_bytes(), b"Host a\n  Port 1\n")

    def test_a_file_that_went_away_raises(self):
        self.app.read_file(self.path)
        os.unlink(self.path)
        with self.assertRaises(OSError):
            self.app.read_file(self.path)

    def test_edited_file_is_ours_and_gets_parsed_after(self):
        first = self.app.read_file(self.path)
        self.app.stores[self.path] = object()  # open for editing
        first.lines[1:] = []
        self.assertEqual(self.parses(), (first, 0))
        del self.app.stores[self.path]  # as after an undo, but say the lines aren't what the file has
        second, n = self.parses()
        self.assertEqual((second.to_bytes(), n), (b"Host a\n  Port 1\n", 1))


class OrderTests(unittest.TestCase):
    """What a host inherits, and what beats it, with the included files where ssh reads them."""

    def near(self, main: str, included: list[str], home: int, index: int, alias: str | None) -> tuple:
        """What Order gives for a block of the config (home -1) or of an included file."""
        d, lines = doc(main), iter(included)
        sources = [m.Source(f"/f{n}", doc(next(lines)), True, ln)
                   for n, ln in enumerate(ln for ln in d.lines if ln.key == "include")]
        here = d if home < 0 else sources[home].doc
        block = here.blocks()[index]
        return here, block, m.Order(d, "/main", sources).near(here, block, alias)

    def test_included_file_beats_the_config(self):
        d, b, near = self.near("Include x\nHost a\n  User me\n  Port 1\n", ["Host *\n  User inc\n  Compression yes\n"],
                               -1, 1, "a")
        self.assertEqual(m.find_shadow(d, b, "user", "a", near).value, "inc")
        self.assertIsNone(m.find_shadow(d, b, "port", "a", near))
        self.assertEqual(m.inherited(d, b, "compression", "a", near), (["yes"], "Defaults in /f0"))
        self.assertEqual([ln.value for ln in m.origins(d, b, "compression", "a", near)], ["yes"])

    def test_config_seen_from_an_included_file(self):
        d, b, near = self.near("User top\nInclude x\nHost *\n  Port 5\n", ["Host a\n  User me\n"], 0, 1, "a")
        self.assertEqual(m.find_shadow(d, b, "user", "a", near).value, "top")
        self.assertEqual(m.inherited(d, b, "user", "a", near), (["top"], "the top of /main"))
        self.assertEqual(m.inherited(d, b, "port", "a", near), (["5"], "Defaults in /main"))

    def test_include_in_the_middle_of_a_block(self):
        main = "User first\nInclude x\nPort 2\n"
        d, b, near = self.near(main, ["User late\nPort 1\n"], -1, 0, None)
        self.assertIsNone(m.find_shadow(d, b, "user", None, near))
        self.assertEqual(m.find_shadow(d, b, "port", None, near).value, "1")

    def test_same_as_ssh(self):
        """For random files, the first value in Order's list is the one ssh uses, whichever block asks."""
        keys, rnd = ("user", "port", "connecttimeout"), random.Random(8)

        def text(includes: list[str]) -> str:
            out = ""
            for n in range(rnd.randint(1, 4)):
                out += rnd.choice(["", "Host a\n", "Host *\n", "Host b\n", "Host a* !ab\n"]) if n else ""
                for _ in range(rnd.randint(0, 2)):
                    key = rnd.choice(keys)
                    out += f"{key} {rnd.randint(1, 999)}\n"
                if includes and rnd.random() < .5:
                    out += f"Include {rnd.choice(includes)}\n"
            return out
        for _ in range(40):
            with tempfile.TemporaryDirectory() as folder:
                folder = os.path.realpath(folder)
                write(folder + "/x", text([]))
                write(folder + "/y", text([folder + "/x"]))
                config = write(folder + "/config", text([folder + "/x", folder + "/y"]))
                with open(config) as f:
                    d = doc(f.read())
                run = subprocess.run(["ssh", "-G", "-F", config, "--", "a"], capture_output=True, text=True)
                said = dict(ln.split(" ", 1) for ln in run.stdout.splitlines() if " " in ln)
                sources = m.load_includes(d, folder)[0]
                order = m.Order(d, config, sources)
                for home in {id(x): x for x in [d] + [s.doc for s in sources]}.values():
                    for b in home.blocks():
                        if not m.applies(b, "a"):
                            continue
                        near = order.near(home, b, "a")
                        if near is None:
                            continue  # ssh never gets there for this host
                        for key in keys:
                            first = next((ln.value for x in near for ln in x.options if ln.key == key), None)
                            if first:
                                self.assertEqual(first, said[key], (d.to_bytes(), key))
                            own = next((ln for ln in b.options if ln.key == key), None)
                            if own and not m.find_shadow(home, b, key, "a", near):
                                self.assertEqual(own.value, said[key], (d.to_bytes(), key))


class StandInTests(unittest.TestCase):
    """Edited files get checked by way of the main config, before any of them is saved."""

    def setUp(self):
        tmp, folder = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(folder.cleanup)
        self.dir, self.folder = os.path.realpath(tmp.name), os.path.realpath(folder.name)
        self.config = os.path.join(self.dir, "config")

    def file(self, name: str, text: str) -> str:
        """Write a file in the ssh folder. Returns its path."""
        return write(os.path.join(self.dir, name), text)

    def stand_in(self, text: str, edited: dict[str, str]) -> tuple[str, dict[str, str]]:
        """Path of the stand-in for a config with that text, and what each file in the folder stands for."""
        new, stands = m.stand_in(doc(text), {p: t.encode() for p, t in edited.items()}, self.dir, self.folder)
        return write(os.path.join(self.folder, "config"), new.to_bytes().decode()), stands

    def said(self, config: str, name: str) -> tuple[int, list[str]]:
        """The exit code and settings, or complaints, ssh has for name."""
        run = subprocess.run(["ssh", "-G", "-F", config, "--", name], capture_output=True, text=True)
        return run.returncode, (run.stdout or run.stderr).splitlines()

    def test_nothing_edited_changes_nothing(self):
        self.file("d/a", "Host a\n")
        text = "Include  d/* # mine\n"
        self.assertEqual(m.stand_in(doc(text), {}, self.dir, self.folder)[0].to_bytes().decode(), text)
        self.assertEqual(os.listdir(self.folder), [])

    def test_edit_counts_and_the_order_stays(self):
        a, b = self.file("d/a", "Host x\n  User a\n"), self.file("d/b", "Host x\n  User b\n  Port 1\n")
        config, stands = self.stand_in("Include d/*\n", {b: "Host x\n  User new\n  Port 2\n"})
        said = self.said(config, "x")[1]
        self.assertIn("user a", said)
        self.assertIn("port 2", said)
        self.assertEqual(list(stands.values()), [b])
        config, _ = self.stand_in("Include d/*\n", {a: ""})
        self.assertIn("user b", self.said(config, "x")[1])

    def test_file_inside_an_included_one(self):
        inner = self.file("inner", "Host x\n  Port 1\n")
        outer = self.file("outer", "# top\nInclude inner\n")
        config, stands = self.stand_in("Include outer\n", {inner: "Host x\n  Port 2\n"})
        self.assertIn("port 2", self.said(config, "x")[1])
        self.assertEqual(set(stands.values()), {inner, outer})

    @since(7, 8)
    def test_errors_keep_their_line(self):
        a = self.file("a", "Host x\n")
        config, stands = self.stand_in("# top\nInclude a\nHost y\n", {a: "Host x\n  Port 1\n  Port nope\n"})
        self.assertIn("line 3: Bad port", self.said(config, "x")[1][0])
        self.assertTrue(self.said(config, "x")[1][0].startswith(next(iter(stands))))

    def test_linked_file(self):
        a = self.file("real", "Host x\n  Port 1\n")
        os.symlink(a, os.path.join(self.dir, "link"))
        self.assertIn("port 2", self.said(self.stand_in("Include link\n", {a: "Host x\n  Port 2\n"})[0], "x")[1])

    def test_two_links_to_an_unedited_file(self):
        a, other = self.file("a", "Host x\n"), self.file("other", "")
        for name in ("l1", "l2"):
            os.symlink(a, os.path.join(self.dir, name))
        text = "Include l1 l2\nInclude other\n"
        self.assertEqual(m.stand_in(doc(text), {other: b"Host y\n"}, self.dir, self.folder)[0].lines[0].raw,
                         "Include l1 l2\n")

    def test_paths_ssh_would_read_differently(self):
        a = self.file("a", "")
        self.file("b[1]", "")
        with self.assertRaises(m._BadInclude):  # spelled out it would be a pattern
            self.stand_in("Include a b*\n", {a: "Host x\n"})
        self.stand_in("Include b*\nInclude a\n", {a: "Host x\n"})  # that line stays as it is

    def test_includes_itself(self):
        a = self.file("a", "Include a\n")
        with self.assertRaises(m._BadInclude):
            self.stand_in("Include a\n", {a: "Include a\nHost x\n"})

    @since(9, 4)  # Tag
    def test_ssh_says_the_same_as_after_saving(self):
        for seed in range(25):
            rnd = random.Random(seed)

            def some(rnd: random.Random = rnd) -> str:
                """A few random blocks."""
                return "".join(f"Host {rnd.choice(['x', 'y', 'x y', '*', '!x *'])}\n  {rnd.choice(['User', 'Tag'])} "
                               f"u{rnd.random()}\n  Port {rnd.randint(1, 9)}\n" for _ in range(rnd.randint(0, 3)))
            files = {n: some() for n in ("d/a", "d/b", "d/c", "e f")}
            d, ef = self.dir + "/d", self.dir + "/e f"  # ssh starts relative ones from the real ~/.ssh
            files["d/b"] = some() * rnd.randint(0, 1) + f"Include '{ef}'\n" + files["d/b"]
            text = some() + rnd.choice([f"Include {d}/*\n", f"Include {d}/c {d}/a '{ef}'\nInclude {d}/b\n"]) + some()
            paths = {n: self.file(n, t) for n, t in files.items()}
            edited = {n: some() for n in rnd.sample(sorted(files), rnd.randint(1, 3))}
            config = self.stand_in(text, {paths[n]: t for n, t in edited.items()})[0]
            before = [self.said(config, n) for n in "xyz"]
            for n, t in edited.items():
                self.file(n, t)
            self.file("config", text)
            self.assertEqual(before, [self.said(self.config, n) for n in "xyz"], seed)


if __name__ == "__main__":
    unittest.main()
