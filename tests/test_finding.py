from __future__ import annotations

import itertools
import json
import os
import stat
import tempfile
import threading
import time
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, write
from test_edit import EditCase

m = load()

HOSTS = """\
Host old-web
  HostName 10.0.0.1
  User web

Host myweb
  HostName web.example.com

Host web-old
  User deploy

Host web
  IdentityFile ~/.ssh/first
  IdentityFile ~/.ssh/second

Host db
  HostName web9
  ProxyJump ops@gate:22

Host *
  Compression yes
"""


def finder(text: str) -> m.Finder:
    d = doc(text)
    return m.Finder(m.host_rows(d, []), m.Order(d, "config", []))


def find(text: str, filter: str) -> list[str]:
    """Aliases in the order they'd be listed."""
    f = finder(text)
    words = f.words(filter)
    ranks = [(f.rank(r, words), r) for r in f.rows]
    return [r.label for rank, r in sorted((x for x in ranks if x[0] is not None), key=lambda x: x[0])]


class RankTests(unittest.TestCase):
    def test_order(self):
        self.assertEqual(find(HOSTS, "web"), ["web", "web-old", "old-web", "myweb", "db"])

    def test_first_word_decides(self):
        text = "Host prod-web\n\nHost web-prod\n\nHost web-x\n  User prod\n"
        self.assertEqual(find(text, "web prod"), ["web-prod", "web-x", "prod-web"])
        self.assertEqual(find(text, "prod web"), ["prod-web", "web-prod", "web-x"])

    def test_word_start_further_on(self):
        self.assertEqual(find("Host aweb\n\nHost xweb.web\n\nHost z_web\n", "web"), ["xweb.web", "z_web", "aweb"])

    def test_ties_keep_their_order(self):
        self.assertEqual(find("Host web2\n\nHost web1\n", "web"), ["web2", "web1"])

    def test_case_and_accents(self):
        text = "Host x\n  User Jose\u0301\n\nHost y\n  User STRASSE\n\nHost WEB\n"
        self.assertEqual(find(text, "jos\u00e9"), ["x"])
        self.assertEqual(find(text, "stra\u00dfe"), ["y"])
        self.assertEqual(find(text, "web"), ["WEB"])

    def test_names_sort_like_people_count(self):
        names = ["web10", "Web2", "db", "web02", "web" + "9" * 5000]
        self.assertEqual(sorted(names, key=m.by_name)[:4], ["db", "Web2", "web02", "web10"])


class TermTests(unittest.TestCase):
    CHAIN = "Host a\n  ProxyJump u@b:22\n\nHost b\n  ProxyJump gate\n\nHost c\n  ProxyJump x,b\n\n" \
            "Host d\n  ProxyCommand nc gate 1\n\nHost e gate\n\nHost f\n  ProxyJump none\n\n" \
            "Host in.*\n  ProxyJump gate\n\nHost in.1\n  Port 1\n"

    def test_via(self):
        # c goes to x first, so b's own jump doesn't count there
        self.assertEqual(find(self.CHAIN, "via:gate"), ["a", "b", "in.*", "in.1"])
        self.assertEqual(find(self.CHAIN, "VIA:b"), ["a", "c"])
        self.assertEqual(find(self.CHAIN, "via:"), ["a", "b", "c", "in.*", "in.1"])

    def test_via_from_the_defaults_and_loops(self):
        self.assertEqual(find("Host a\n\nHost gate\n\nHost *\n  ProxyJump gate\n", "via:gate"),
                         ["a", "Defaults (Host *)"])
        self.assertEqual(find("Host a\n  ProxyJump b\n\nHost b\n  ProxyJump a\n", "via:b"), ["a"])

    def test_user_and_key(self):
        self.assertEqual(find(HOSTS, "user:web"), ["old-web"])
        self.assertEqual(find(HOSTS, "key:second"), ["web"])
        self.assertEqual(find(HOSTS, "user: old"), ["old-web", "web-old"])

    def test_user_and_key_from_elsewhere(self):
        text = "Host a\n  HostName x\n\nHost b\n  User sam\n  IdentityFile ~/.ssh/mine\n\n" \
               "Host c.lan\n\nHost *.lan\n  User pi\n\nHost *\n  User root\n  IdentityFile ~/.ssh/all\n"
        self.assertEqual(find(text, "user:root"), ["a", "Defaults (Host *)"])
        self.assertEqual(find(text, "user:pi"), ["c.lan", "*.lan"])
        self.assertEqual(find(text, "user:sam"), ["b"])
        self.assertEqual(find(text, "key:all"), ["a", "b", "c.lan", "Defaults (Host *)"])

    def test_across_files(self):
        with tempfile.TemporaryDirectory() as home:
            work = write(os.path.join(home, "work"), "Host db\n  ProxyJump gate\n\nHost web\n\nHost *.in\n  User pi\n")
            d = doc(f"Include {work}\n\nHost gate\n  ProxyJump outer\n\nHost a.in\n\nHost b\n  ProxyJump db\n\n"
                    "Host *\n  User root\n")
            sources = m.load_includes(d, home)[0]
            f = m.Finder(m.host_rows(d, sources), m.Order(d, "config", sources))
            for text, names in (("via:outer", {"db", "gate", "b"}), ("via:gate", {"db", "b"}), ("user:pi", {"a.in"}),
                                ("user:root", {"db", "web", "gate", "b"})):
                with self.subTest(text):
                    self.assertEqual({r.alias for r in f.rows if r.alias and f.rank(r, f.words(text)) is not None}, names)

    def test_other_colons_are_text(self):
        self.assertEqual(find("Host a\n  HostName fe80::1\n\nHost b\n", "fe80::1"), ["a"])

    def test_reach_agrees_with_the_slow_way(self):
        d = doc("Port 1\n" + self.CHAIN + "\nHost a in.1 !b\n  Port 2\n\nHost * !a\n  Port 3\n")
        f = m.Finder(m.host_rows(d, []), m.Order(d, "config", []))
        for r in f.rows:
            if r.alias:
                self.assertEqual([b.index for b in f.reach(r)],
                                 [b.index for b in m.relevant(d.blocks(), r.block, r.alias)], r.label)

    def test_reach_of_a_wildcard(self):
        """What's sure to be there for every name it stands for."""
        d = doc("Port 1\nHost *.lan\n  Port 2\nHost x*\n  Port 3\nHost * !a\n  Port 4\nHost * !a.lan\n  Port 5\nHost *.lan !b\n  Port 6\n")
        f = m.Finder(m.host_rows(d, []), m.Order(d, "config", []))
        self.assertEqual([b.index for b in f.reach(next(r for r in f.rows if r.label == "*.lan"))], [0, 1, 3, 5])


class MarkTests(unittest.TestCase):
    def marked(self, text: str, filter: str, width: int = 70) -> list[list[str]]:
        """The highlighted pieces of each row that has any."""
        f = finder(text)
        widths, lines = f.layout(("Alias", "Address", "User", "Key"), width)
        out = []
        for r in f.rows:
            line = f.marked(r, lines[id(r)], widths, f.words(filter), 7)
            if not isinstance(line, str):
                self.assertEqual("".join(t for t, _ in line), lines[id(r)])
                out.append([t for t, attr in line if attr])
        return out

    def test_what_ranked_it(self):
        self.assertEqual(self.marked("Host xweb.WEB\n  HostName web\n", "web"), [["WEB"]])
        self.assertEqual(self.marked("Host a\n  HostName b\n  User web\n", "web b"), [["b", "web"]])
        self.assertEqual(self.marked("Host a\n  User web\n", "user:we"), [["we"]])
        self.assertEqual(self.marked("Host abc\n", "ab bc"), [["ab", "c"]])

    def test_from_elsewhere_fills_the_column(self):
        f = finder("Host a\n  HostName x\n\nHost b\n  User sam\n\nHost *\n  User root\n  IdentityFile ~/.ssh/all\n")
        widths, lines = f.layout(("Alias", "Address", "User", "Key"), 70)

        def shown(n: int, filter: str) -> tuple[str, list[str]]:
            """A row's text and what stands out in it."""
            line = f.marked(f.rows[n], lines[id(f.rows[n])], widths, f.words(filter), 7)
            parts = [(line, 0)] if isinstance(line, str) else line
            return " ".join("".join(t for t, _ in parts).split()), [t for t, attr in parts if attr]
        self.assertEqual(shown(0, "user:root"), ("a x root", ["root"]))
        self.assertEqual(shown(0, "key:al"), ("a x all", ["al"]))
        self.assertEqual(shown(0, "x"), ("a x", ["x"]))
        self.assertEqual(shown(1, "user:sam key:all"), ("b sam all", ["sam", "all"]))

    def test_wide_and_folded(self):
        text = "Host a\n  HostName \u6f22\u5b57\u6f22\n  User xJose\u0301y\n"
        self.assertEqual(self.marked(text, "\u5b57 jos\u00e9"), [["\u5b57", "Jose\u0301"]])
        self.assertEqual(self.marked("Host a\n  User \u0130x\n", "x"), [["x"]])

    def test_cut_off(self):
        text = f"Host {'a' * 60}zz\n  HostName {'b' * 60}\n"
        self.assertEqual(self.marked(text, "zz", 40), [])

    def test_cut_off_before_wide_characters(self):
        """What's left of the line is ASCII then, and the ~ got the underline."""
        text = "Host gateway\n  HostName 10.0.0.1\n  User We\u65e5\u672c\n"
        self.assertEqual(self.marked(text, "user:\u65e5\u672c", 10), [])
        self.assertEqual(self.marked(text, "user:\u65e5\u672c", 22), [["\u65e5"]])
        self.assertEqual(self.marked(text, "user:we", 10), [["We"]])


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        env = mock.patch.dict(os.environ, XDG_STATE_HOME=self.dir + "/state", XDG_CONFIG_HOME=self.dir + "/config", HOME=self.dir)
        env.start()
        self.addCleanup(env.stop)
        self.file = self.dir + "/state/sshcfg/state.json"

    def history(self, config: str = "/c") -> m.History:
        return m.History(config)

    def test_private_and_only_what_it_says(self):
        self.assertFalse(os.path.exists(self.dir + "/state"))
        h = self.history()
        self.assertFalse(os.path.exists(self.dir + "/state"))
        h.used("a")
        h.used("a")
        self.assertEqual(stat.S_IMODE(os.stat(self.file).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.file)).st_mode), 0o700)
        self.assertEqual(os.listdir(os.path.dirname(self.file)), ["state.json"])
        with open(self.file) as f:
            data = json.load(f)
        self.assertEqual(sorted(data), ["hosts"])
        self.assertEqual(data["hosts"]["/c"]["a"][1], 2)
        self.assertAlmostEqual(self.history().hosts["a"][0], time.time(), delta=60)
        self.assertEqual(self.history("/other").hosts, {})

    def test_relative_state_home_is_ignored(self):
        with mock.patch.dict(os.environ, XDG_STATE_HOME="state"):
            self.assertEqual(self.history().path, self.dir + "/.local/state/sshcfg/state.json")

    def test_broken_files_are_empty(self):
        for text in ("", "{", "[]", "[" * 200000, "\xff", '{"hosts": 3, "order": []}', '{"hosts": {"/c": [1]}}',
                     '{"hosts": {"/c": {"a": [1], "b": ["x", 1], "d": [NaN, 1], "e": [1e999, 1], "f": [true, 1]}}}'):
            write(self.file, text.encode("latin-1"))
            h = self.history()
            known = text[:3] == '{"h'
            # with a file that's beyond reading they may have turned it off
            self.assertEqual((h.hosts, h.order, h.on), ({}, "file", known), text[:50])
            h.used("a")
            self.assertEqual(list(self.history().hosts), ["a"] * known)
            self.assertEqual(h.turn(True), ("", ""))
            h.used("a")
            self.assertEqual(list(self.history().hosts), ["a"])
            self.assertEqual(os.path.exists(self.file + ".broken"), not known)
            for path in (self.dir + "/config/sshcfg/settings.json", self.file + ".broken"):
                if os.path.exists(path):
                    os.unlink(path)
        os.unlink(self.file)
        os.mkfifo(self.file)
        self.assertEqual(self.history().hosts, {})

    def test_change_counts_once_if_the_damaged_copy_wont_go(self):
        """It went in, counted as failed, and went in again with the next one."""
        write(self.file, "{}")
        write(self.file + ".broken", "x")
        kept, real = m.Kept(self.file), os.unlink
        kept.forget = True

        def unlink(path: str) -> None:
            if path.endswith(".broken"):
                raise PermissionError(13, "Permission denied")
            real(path)

        def more(raw: dict[str, Any]) -> None:
            raw["n"] = raw.get("n", 0) + 1
        with mock.patch.object(m.os, "unlink", unlink):
            self.assertEqual(kept.update(more), "Permission denied")
        self.assertEqual(kept.raw, {"n": 1})
        self.assertEqual(kept.update(more), "")
        with open(self.file) as f:
            self.assertEqual(json.load(f), {"n": 2})
        self.assertEqual(os.listdir(os.path.dirname(self.file)), ["state.json"])

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_unwritable_lasts_for_the_session(self):
        write(self.dir + "/state", "a file")
        write(self.dir + "/config", "a file")
        h = self.history()
        h.used("a")
        h.used("a")
        self.assertTrue(h.sort("recent"))
        self.assertEqual((h.hosts["a"][1], h.order), (2, "recent"))

    def test_two_at_once(self):
        a, b = self.history(), self.history()
        a.used("x")
        b.used("y")
        b.sort("name")
        a.used("x")
        self.assertEqual({k: v[1] for k, v in self.history().hosts.items()}, {"x": 2, "y": 1})
        self.assertEqual((a.order, self.history().order), ("file", "name"))

    def test_many_at_once(self):
        def use(n: str) -> None:
            h = self.history()
            for _ in range(10):
                h.used(n)
        # threads share no fd, so flock treats them like processes
        threads = [threading.Thread(target=use, args=(n,)) for n in "abc"]
        # it gives up on the lock after 20 tries, and a busy machine can take longer than the 0.2 seconds that makes
        with mock.patch.object(m, "signals_held", m.suppress), \
                mock.patch.object(m.time, "sleep", lambda _, real=time.sleep: real(0.1)):
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual({k: v[1] for k, v in self.history().hosts.items()}, {"a": 10, "b": 10, "c": 10})

    def test_off_and_clear(self):
        a, b = self.history(), self.history("/other")
        a.used("x")
        b.used("y")
        a.clear()
        self.assertEqual(self.history("/other").hosts, {})
        a.sort("recent")
        a.turn(False)
        b.used("y")  # hasn't noticed yet, and still must not write it
        with open(self.file) as f:
            self.assertEqual(json.load(f)["hosts"], {})
        self.assertEqual((self.history().on, self.history().order), (False, "file"))
        self.assertEqual(self.history("/other").hosts, {})

    def test_moves(self):
        h = self.history()
        for name in ("a", "b", "b", "gone"):
            h.used(name)
        h.move({"a": "b", "gone": None, "never": "x"})
        self.assertEqual({k: v[1] for k, v in self.history().hosts.items()}, {"b": 3})

    def test_ago(self):
        for seconds, text in ((-5, "just now"), (59, "just now"), (60, "1 minute ago"), (7200, "2 hours ago"),
                              (3 * 86400, "3 days ago"), (70 * 86400, "2 months ago"), (800 * 86400, "2 years ago")):
            self.assertEqual(m.ago(seconds), text)


class ListCase(EditCase):
    def names(self, t: Tui) -> list[str]:
        """First word of every row, section titles included."""
        t.redraw()
        lines = t.lines()
        end = next(i for i, ln in enumerate(lines) if ln.startswith(" \u2500\u2500"))
        return [ln.replace(">", " ").split()[0] for ln in lines[3:end] if ln.strip()]

    def state(self) -> dict[str, Any] | None:
        """What's in the history file, None if there's none."""
        path = os.path.join(self.home, "state/sshcfg/state.json")
        if not os.path.exists(path):
            return None
        with open(path) as f:
            return json.load(f)

    def counts(self) -> dict[str, int]:
        """How often each host was used, by alias."""
        return {k: v[1] for k, v in self.state()["hosts"].get(self.config, {}).items()}

    def connect(self, t: Tui, host: str) -> None:
        """Press Enter, and make sure it went to host."""
        n = len(t.connects())
        t.send("\r")
        t.until(lambda: t.connects()[n:] == [f"-F {self.config} -- {host}"], f"not connected to {host}")
        t.wait_for("Enter connect")

    def order(self, t: Tui, keys: str, says: str) -> None:
        """Pick another order for the list. says is what's on screen after."""
        t.send("o", "Order")
        t.send(keys + "\r", says)


class FilterTests(ListCase):
    def test_enter_right_behind_the_text(self):
        t = self.start(HOSTS)
        t.send("/web\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- web"], "wrong host")

    def test_moving_while_typing(self):
        t = self.start(HOSTS)
        t.send("/web\x0e\x0e\x10", "> web-old")
        self.connect(t, "web-old")

    def test_moving_in_a_picker_and_the_form(self):
        t = self.edit("db", HOSTS)
        t.send("/jump", "> Jump through")
        t.send("\x0e", "> Proxy command")
        t.send("\x10", "> Jump through")
        t.send("\r\r", "( ) web")
        t.redraw()
        t.send("/old\x0e", "> ( ) web-old")
        t.send("\r", "Jump through web-old")

    def test_no_filter_no_reordering(self):
        t = self.start(HOSTS)
        self.assertEqual(self.names(t)[:5], ["old-web", "myweb", "web-old", "web", "db"])
        t.send("/")
        t.wait_for("Filter: A name, or via:bastion")
        t.settle()
        self.assertEqual("".join(t.term.grid[t.term.y][t.term.x:t.term.x + 8]), "  A name")  # a block cursor would hide a letter
        self.assertEqual(self.names(t)[:5], ["old-web", "myweb", "web-old", "web", "db"])
        t.send("web")
        t.wait_for("> web ")
        t.send("\x1b")
        t.pump(0.2)
        self.assertIn("> web ", t.redraw())
        self.assertEqual(self.names(t)[:5], ["old-web", "myweb", "web-old", "web", "db"])

    def test_included_exact_match_wins(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\n\nHost old-db1\n\nHost *.db1\n  Port 1\n")
        t.send("/db1", "db1, line 1 of ~/work")
        self.assertEqual(self.names(t), ["db1", "old-db1", "Shared", "*.db1"])
        self.connect(t, "db1")

    def test_starting_with_a_filter(self):
        text = "import sys; sys.path.insert(0, sys.argv.pop(1)); from helpers import load; m = load(); A = m.App\n" \
               "m.App = lambda *a, **k: A(*a, filter='web', **k)\nsys.exit(m.main(sys.argv[1:]))"
        script = write(os.path.join(self.home, "start.py"), text)
        with mock.patch("helpers.SCRIPT", script), mock.patch(
                "os.execve", lambda exe, args, env, run=os.execve: run(
                    exe, [exe, "-B", script, os.path.dirname(os.path.abspath(__file__))] + args[3:], env)):
            t = self.start(HOSTS, "Filter: web")
        self.assertIn("Tab keep filter", t.redraw())
        self.connect(t, "web")

    def test_fits_the_smallest_terminal(self):
        t = self.start(HOSTS, LC_ALL="C")
        t.resize(10, 60)
        t.pump(0.2)
        t.send("/", "key:id_work")
        t.send("web", "> web ")


class OrderTests(ListCase):
    def test_by_name_is_remembered(self):
        t = self.start("Host web10\n\nHost web2\n\nHost a\n\nHost *.z\n\nHost *.b\n")
        self.order(t, "j", "Sorted by name.")
        self.assertIn("> web10", t.redraw())
        self.assertEqual(self.names(t), ["a", "web2", "web10", "Shared", "*.z", "*.b"])
        t.send("q")
        t.wait_exit()
        t = self.start(None)
        self.assertEqual(self.names(t)[:3], ["a", "web2", "web10"])
        self.order(t, "kk", "as in the file")
        self.assertEqual(self.names(t)[:3], ["web10", "web2", "a"])

    def test_by_name_keeps_the_groups_of_an_included_file(self):
        # or their titles come up again for every host that's out of line
        inc = write(os.path.join(self.home, "work"), "#### B ####\n\nHost z\n\nHost c\n\n#### A ####\n\nHost y\n\nHost d\n")
        t = self.start(f"Include {inc}\n\nHost m\n")
        self.order(t, "j", "Sorted by name.")
        self.assertEqual(self.names(t), ["m", "From", "c", "z", "From", "d", "y"])

    def test_recently_used(self):
        inc = write(os.path.join(self.home, "work"), "Host w1\n\nHost w2\n")
        t = self.start(f"Include {inc}\n\nHost a\n\nHost b\n\nHost a\n  Port 2\n")
        self.order(t, "jj", "Nothing used yet")
        self.pick(t, "w2", "")
        self.connect(t, "w2")
        self.assertIn("> w2", t.redraw())
        self.assertIn("w2, line 3 of ~/work, used just now", t.screen())
        self.pick(t, "a", "")
        self.connect(t, "a")
        self.assertEqual(self.names(t), ["Recently", "a", "a", "w2", "Other", "b", "From", "w1"])
        t.send("q")
        t.wait_exit()
        t = self.start(None)
        self.assertIn("> a", t.redraw())

    def test_no_group_in_any_order(self):
        # a host below the end of a group never passes for part of it
        t = self.start("Host a\n  User me\n\n#### PROD ####\n\nHost p1\n  User root\n\n#### end of PROD ####\n\n"
                       "Host c1\n  User root\n")
        self.connect(t, "a")
        t.send("/user:root", "Tab keep filter")
        t.send("\t", "q quit")
        self.assertEqual(self.names(t), ["PROD", "p1", "No", "c1"])
        t.send("\x1b")
        self.order(t, "jj", "Recently used hosts go first.")
        self.assertEqual(self.names(t), ["Recently", "a", "PROD", "p1", "Other", "c1"])
        t.send("/user:root", "Tab keep filter")
        t.send("\t", "q quit")
        self.assertEqual(self.names(t), ["PROD", "p1", "No", "c1"])

    def renamed(self, text: str, port: str = "") -> dict[str, int]:
        """Connect to a, rename it to z, maybe give it another port, and save. What the history counts after that."""
        t = self.start(text)
        self.connect(t, "a")
        self.pick(t, "a", "e")
        self.pick(t, "Alias")
        self.type(t, "z")
        t.wait_for("> Alias")
        if port:
            self.pick(t, "Port")
            self.type(t, port)
            t.wait_for("> Port")
        self.save(t)
        return self.counts()

    def test_history_follows_a_host_without_settings(self):
        self.assertEqual(self.renamed("Host a\n\nHost b\n  User y\n"), {"z": 1})
        self.assertEqual(self.text(), "Host z\n\nHost b\n  User y\n")

    def test_history_follows_a_rename_with_every_setting_changed(self):
        self.assertEqual(self.renamed("Host a\n  Port 1\n\nHost b\n  User y\n", "2"), {"z": 1})
        self.assertEqual(self.text(), "Host z\n  Port 2\n\nHost b\n  User y\n")

    def test_history_of_a_deleted_host_goes_to_nobody(self):
        t = self.start("Host b\n  User y\n\nHost a\n")
        self.pick(t, "a", "")
        self.connect(t, "a")
        t.send("d", "Delete a?")
        t.send("y", "Deleted a")
        t.send("a", "New host")
        self.type(t, "z")
        t.wait_for("> Address")
        self.save(t)
        self.assertEqual((self.counts(), self.text()), ({}, "Host b\n  User y\n\nHost z\n"))

    def test_off_and_on(self):
        t = self.start(HOSTS)
        self.connect(t, "old-web")
        self.assertEqual(self.counts(), {"old-web": 1})
        t.send("o", "Turn history off...")
        t.send("jjjj\r", "Turn history off?")
        t.send("y", "History is off")
        self.assertNotIn("used", t.screen().split("line 1")[1][:20])
        self.connect(t, "old-web")
        self.assertEqual(self.state(), {"hosts": {}})
        with open(os.path.join(self.home, "config/sshcfg/settings.json")) as f:
            self.assertEqual(json.load(f), {"order": "file", "history": False})
        t.send("o", "History is off")
        self.assertNotIn("Recently", t.redraw())
        t.send("jj\r", "History is on")

    def test_clear(self):
        t = self.start(HOSTS)
        self.connect(t, "old-web")
        t.send("o", "Forget recent hosts...")
        t.send("jjj\r", "Forget recent hosts?")
        t.send("\x1b")
        t.pump(0.2)
        self.assertEqual(self.counts(), {"old-web": 1})
        t.send("ojjj\r", "Forget recent hosts?")
        t.send("y", "Forgot them.")
        self.assertEqual(self.state()["hosts"], {})

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_unwritable_never_gets_in_the_way(self):
        write(os.path.join(self.home, "state"), "a file")
        write(os.path.join(self.home, "config"), "a file")
        t = self.start(HOSTS)
        self.connect(t, "old-web")
        self.assertIn("used just now", t.redraw())
        self.order(t, "j", "only until you quit")
        self.assertEqual(self.names(t)[0], "db")


class RenameTests(ListCase):
    def test_follows_once_saved(self):
        t = self.start("Host a\n  Port 1\n\nHost b\n  Port 2\n")
        self.connect(t, "a")
        self.pick(t, "b", "")
        self.connect(t, "b")
        self.pick(t, "a", "e")
        self.pick(t, "Alias")
        self.type(t, "new")
        t.wait_for("> Alias new")
        self.assertEqual(self.counts(), {"a": 1, "b": 1})
        self.save(t)
        self.assertEqual(self.counts(), {"new": 1, "b": 1})
        self.assertIn("used just now", t.screen())
        self.pick(t, "b", "d")
        t.wait_for("Delete b?")
        t.send("y", "Deleted b")
        self.save(t)
        self.assertEqual(self.counts(), {"new": 1})


class SpeedTests(unittest.TestCase):
    def test_a_thousand_included_files(self):
        """One file per few hosts. Going into each of them for each host took 17 seconds."""
        with tempfile.TemporaryDirectory() as home:
            os.mkdir(home + "/inc")
            for n in range(1000):
                write(f"{home}/inc/{n:04}", "".join(f"Host h{n}-{i}\n  HostName x\n\n" for i in range(5)))
            d = doc(f"Include {home}/inc/*\n\nHost *\n  User root\n  ProxyJump gw\n")
            sources = m.load_includes(d, home)[0]
            rows = m.host_rows(d, sources)
            start = time.process_time()
            f = m.Finder(rows, m.Order(d, "config", sources))
            for word in ("user:root", "via:gw"):
                self.assertEqual(sum(f.rank(r, f.words(word)) is not None for r in rows), 5001)
            self.assertLess(time.process_time() - start, 3)  # really about 0.2

    def test_order_takes_no_shortcut_that_shows(self):
        """Skipping files that can't matter gives the same as going into all of them."""
        with tempfile.TemporaryDirectory() as home:
            os.mkdir(home + "/inc")
            for n, text in enumerate(("Host a b\n  User 1\n", "User top\n", "Host x\n  Port 1\n\nHost *.lan !a.lan\n  User 2\n",
                                      "Host a\n  Port 7\n", f"Include {home}/deep\n", "Host b\n\nMatch host a\n  User m\n")):
                write(f"{home}/inc/{n}", text)
            write(home + "/deep", "Host a c.lan\n  User 3\n")
            d = doc(f"Host b\n  Port 1\n\nHost *\n  Include {home}/inc/*\n  User last\n")
            sources = m.load_includes(d, home)[0]
            quick, slow = m.Order(d, "config", sources), m.Order(d, "config", sources)
            slow.behind = lambda line, home, alias, *_: slow.pulled.get(id(line), [])
            for home_doc in [d] + [s.doc for s in sources]:
                for block in home_doc.blocks():
                    for alias, unsure in itertools.product(("a", "b", "x", "c.lan", "a.lan", "nobody", None), (False, True)):
                        got, want = (o.near(home_doc, block, alias, unsure) for o in (quick, slow))
                        self.assertEqual([[id(ln) for ln in b.options] for b in got if b.options],
                                         [[id(ln) for ln in b.options] for b in want if b.options])

    def test_5000_hosts(self):
        text = "".join(f"Host web{i}.prod-{i % 7}\n  HostName 10.0.{i % 256}.{i % 200}\n  User u{i % 9}\n"
                       f"  ProxyJump web{i // 2}.prod-{i // 2 % 7}\n" for i in range(5000))
        f = finder(text)
        for word in ("web", "10.0", "via:web1", "user:u1"):
            for r in f.rows:
                f.rank(r, f.words("via:"))  # works out the jumps
                f.used_by(r)
            start = time.process_time()
            words = f.words(word)
            self.assertTrue([r for r in f.rows if f.rank(r, words) is not None])
            self.assertLess(time.process_time() - start, 0.2)  # really about 5ms, but machines vary


if __name__ == "__main__":
    unittest.main()
