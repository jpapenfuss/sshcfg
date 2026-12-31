from __future__ import annotations

import curses
import os
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, since, write
from test_focus import ABC, ListCase
from test_help import Screen

m = load()

REDO, ESC = "\x12", "\x1b"
WILD = "Host web*\n  User top\n  LocalForward 1 a:1\n\nHost web1\n  User deploy\n\n" \
       "Host *\n  Compression yes\n  LocalForward 2 b:2\n"


def words(edit: Any, before: str, after: str) -> str:
    """How the history puts an edit. Just a name is one of a setting."""
    return m.in_words(m.Edit(edit) if isinstance(edit, str) else edit, *m.line_diff(doc(before).lines, doc(after).lines))


class WordsTests(unittest.TestCase):
    def test_settings(self):
        a = "Host a\n  User x\n"
        for what, before, after, text in (
                ("User on a", a, "Host a\n  User y\n", "User on a: x to y"),
                ("User on a", "Host a\n", a, "User on a: set to x"),
                ("User on a", a, "Host a\n", "User on a: unset, was x"),
                ("Local forwards on a", a, a + "  LocalForward 1 b:2\n", "Local forwards on a: added 1 b:2"),
                ("Local forwards on a", a + "  LocalForward 1 b:2\n", a, "Local forwards on a: removed 1 b:2"),
                ("User and Port on a", a, "Host a\n  User y\n  Port 22\n",
                 "User and Port on a: User x to y, Port set to 22"),
                (m.Edit("User on top of file", "User at the top of the file", "setting"), "User x\n", "", "User at the top of the file: unset, was x"),
                ("Compress traffic on Defaults", "", "Host *\n  Compression yes\n",
                 "Compress traffic on Defaults: set to yes")):
            self.assertEqual(words(what, before, after), text)

    def test_hosts(self):
        for what, before, after, text in (
                (m.Edit("", "Added z"), "Host a\n", "Host a\n\nHost z\n", "Added z"),
                (m.Edit("", "Deleted a"), "Host a\n  Port 1\n", "", "Deleted a"),
                (m.Edit("", "Copied a to b"), "Host a\n  Port 1\n", "Host a\n  Port 1\n\nHost b\n  Port 1\n", "Copied a to b"),
                (m.Edit("", "Removed b", "remove", "b"), "Host a b\n", "Host a\n", "Removed b, its settings stay for a"),
                (m.Edit("", "Renamed a to z", "rename"), "Host a\nHost b\n  ProxyJump a\n", "Host z\nHost b\n  ProxyJump z\n",
                 "Renamed a to z and updated 1 jump")):
            self.assertEqual(words(what, before, after), text)

    def test_hosts_with_lines_above_that_follow_them(self):
        shared = "Host web1 db1\n  User x\n\nHost web1\n  Port 1\n\nHost db1\n"
        for what, before, after, text in (
                (m.Edit("", "Renamed web1 to web9", "rename"), shared, shared.replace("web1", "web9"), "Renamed web1 to web9"),
                (m.Edit("", "Renamed gw to gw2", "rename"), "Host * !gw\n  ProxyJump gw\n\nHost gw\n  Port 1\n",
                 "Host * !gw2\n  ProxyJump gw2\n\nHost gw2\n  Port 1\n", "Renamed gw to gw2 and updated 1 jump"),
                (m.Edit("", "Copied web1 to web2"), shared, "Host web1 web2 db1\n  User x\n\nHost web1\n  Port 1\n\nHost web2\n  Port 1\n\n"
                 "Host db1\n", "Copied web1 to web2"),
                (m.Edit("", "Removed b", "remove", "b"), "Host x b\n  User u\nHost a b\n", "Host x\n  User u\nHost a\n",
                 "Removed b, its settings stay for x a"),  # it was on both lines
                (m.Edit("", "Removed b", "remove", "b"), "Host * !b\n  User u\nHost a b\n", "Host *\n  User u\nHost a\n",
                 "Removed b, its settings stay for a")):
            self.assertEqual(words(what, before, after), text)

    def test_jumps_by_command_count_too(self):
        for before, text in (("Host a\nHost b\n  ProxyCommand ssh -W %h:%p a\n", "Renamed a to z and updated 1 jump"),
                             ("Host a\nHost b\n  ProxyJump a\nHost c\n  ProxyCommand ssh -W %h:%p a\n",
                              "Renamed a to z and updated 2 jumps")):
            self.assertEqual(words(m.Edit("", "Renamed a to z", "rename"), before, before.replace("Host a", "Host z").replace(" a\n", " z\n")), text)

    def test_other_wording_is_left_alone(self):
        self.assertEqual(words("5 hosts from hosts.txt", "", "Host a\n"), "5 hosts from hosts.txt")

    def test_edits_in_a_form(self):
        app = m.App.__new__(m.App)
        app.doc = doc("User x\nHost a b\n")
        for index, alias, edit in ((0, None, ("User on top of file", "User at the top of the file")), (1, None, ("User on a b", "")),
                                   (1, "a", ("User on a", "")), (None, None, ("User on Defaults", ""))):
            self.assertEqual(app.on("User", index, alias), m.Edit(*edit, "setting"))

    def test_origins_agree_with_inherited(self):
        d = doc("ProxyCommand x\n" + WILD + "  ProxyJump j\n  User u\n")
        block = d.blocks()[2]
        for key in ("user", "localforward", "compression", "proxyjump", "proxycommand", "port"):
            values = [v for ln in m.origins(d, block, key, "web1") for v in [m._decode(ln, m._rules(key)[0])]]
            self.assertEqual(values, m.inherited(d, block, key, "web1")[0], key)

    def test_a_none_that_ssh_passes_over(self):
        for key in ("ConnectTimeout", "ServerAliveInterval", "ForwardX11Timeout"):
            d = doc(f"Host a\n  HostName h\n\nHost a*\n  {key} none\n\nHost *\n  {key} NONE\n  {key} 5\n  {key} 6\n")
            block = d.blocks()[1]
            self.assertEqual(m.inherited(d, block, key.lower(), "a"), (["5"], "Defaults"), key)
            self.assertEqual([ln.raw for ln in m.origins(d, block, key.lower(), "a")], [f"  {key} 5\n"], key)
        d = doc("Host a\n\nHost *\n  Port none\n  Port 5\n")  # only for those three
        self.assertEqual(m.inherited(d, d.blocks()[1], "port", "a")[0], ["none"])


class CostTests(unittest.TestCase):
    """What stays the same between two keys gets worked out once. On a config with thousands of hosts it's what you wait for."""

    def test_changes_screen_diffs_an_edit_once(self):
        d = doc("".join(f"Host h{i}\n  User u\n" for i in range(9)))
        app = m.App.__new__(m.App)
        app.undos, app.redos, app.saved, app.doc, app.away, app.layers = [], [], 0, d, [], []
        app.good, app.bad, app.dim = 1, 2, 3
        for i in range(5):
            before = list(d.lines)
            d.lines[i * 2 + 1] = m.parse_line(f"  User u{i}\n")
            app.undos.append(m.Step(before, [], m.Edit(f"User on h{i}"), None, None, d))
        change = app.undos.pop()
        after = list(d.lines)
        d.lines[:] = change.before
        app.redos.append(m.Undone(change, after, (), []))
        app.open_files, app.file_name = lambda: [], lambda d: "config"
        seen, diffs = [], []

        def menu(items: list[Any], paint: object, at: int) -> tuple[int, str]:
            """Any key the list doesn't take makes it build the rows again."""
            seen.append([(i.text, i.head, i.help) for i in items])
            diffs.append(diff.call_count)
            return at, "x" if len(seen) < 3 else m.ESC
        app.menu = menu
        with mock.patch.object(m, "line_diff", wraps=m.line_diff) as diff:
            app.show_changes()
        self.assertEqual([[text for text, _, _ in rows] for rows in seen],
                         [["User on h4: u to u4"] + [f"User on h{i}: u to u{i}" for i in (3, 2, 1, 0)]] * 3)
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(seen[0][1][2], [[("-  User u", 2)], [("+  User u3", 1)]])
        # only the newest ends in the lines being edited, which change in place
        self.assertEqual(diffs, [5, 6, 7])

    def test_confirm_wraps_once_per_width(self):
        screen = Screen(lambda: None)
        app = m.App.__new__(m.App)
        app.scr, app.layers, app.spots, app.region, app.anchor, app.bottom, app.note = screen, [], [], (1, 20), 0, 0, ""
        app.accent = app.dim = app.warn = 0
        app.good, app.bad, app.h, app.v, app.corners = 1, 2, "-", "|", "++++"
        keys = [curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_RESIZE, curses.KEY_DOWN, "y"]
        wraps, shown = [], []

        def ask(typing: bool = False) -> str | int:
            """Paint like the real one, then the next key. The window gets narrower before the third."""
            if len(wraps) == 2:
                screen.cols = 50
            screen.erase()
            app.layers[-1].paint()
            wraps.append(wrap.call_count)
            shown.append(["".join(row).rstrip() for row in screen.grid])
            return keys[len(wraps) - 1]
        app.ask = ask
        lines = [f"line {i} " + "word " * 20 for i in range(40)]
        with mock.patch.object(m, "wrap", wraps=m.wrap) as wrap:
            self.assertEqual(app.confirm("Save?", lines, {"y": "save", "n": "cancel"}), "y")
        self.assertEqual(wraps[0], wraps[1])
        self.assertGreater(wraps[2], wraps[1])  # another width, so it wraps again
        self.assertEqual(wraps[2:], [wraps[2]] * 3)
        self.assertIn("line 0 word", "\n".join(shown[0]))
        self.assertIn("1-", "\n".join(shown[0]))
        self.assertIn("2-", "\n".join(shown[1]))  # and it still scrolls
        self.assertNotEqual(shown[3], shown[4])


class HistoryCase(ListCase):
    def port(self, t: Tui, host: str, value: str) -> None:
        """From the list: change a host's port, and go back there."""
        self.pick(t, host, "e")
        self.pick(t, "Port")
        self.type(t, value)
        t.wait_for(f"> Port {value}")
        self.back(t)


class RedoTests(HistoryCase):
    def test_undo_and_redo_select_the_host(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        self.pick(t, "c", "")
        t.send("u", "Undid: Port on a, now 1. Ctrl-R redoes it.")
        self.at(t, "a", 1)
        self.pick(t, "c", "")
        t.send(REDO, "Redid: Port on a, now 11. u undoes it.")
        self.at(t, "a", 1)
        t.send("\r", "Save first?")
        t.send("n")
        t.until(lambda: t.connects() == [f"-F {self.config} -- a"], "wrong host")

    def test_a_filter_doesnt_hide_the_host(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        t.send("/c\t", "Filter: c")
        t.send("u", "Undid: Port on a")
        self.at(t, "a", 1)
        self.assertNotIn("Filter:", t.screen())

    def test_new_edit_clears_it(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        t.send("u", "Undid")
        self.port(t, "b", "22")
        t.send(REDO, "Nothing to redo.")

    def test_edit_that_changes_nothing_keeps_it(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        t.send("u", "Undid")
        self.port(t, "b", "2")
        t.send(REDO, "Redid: Port on a")

    def test_redoing_a_delete_selects_the_next_one(self):
        t = self.start(ABC)
        self.drop(t, "b")
        t.send("u", "Undid: deleting b")
        self.at(t, "b", 4)
        t.send(REDO, "Redid: deleting b")
        self.at(t, "c", 4)

    def test_redoing_an_add_selects_it(self):
        t = self.start(ABC)
        t.send("a", "New host")
        self.type(t, "z")
        t.wait_for("> Address")
        self.back(t)
        t.send("u", "Undid: adding z")
        t.send(REDO, "Redid: adding z")
        self.at(t, "z", 10)

    def test_forms_only_redo_their_own(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        t.send("u", "Undid")
        self.pick(t, "b", "e")
        t.wait_for("Esc back")
        t.send(REDO, "Nothing to redo here, go back first.")
        self.pick(t, "Compress traffic", " ")
        self.pick(t, "Alias", "")
        t.send("u", "Undid: Compress traffic on b, now unset")
        self.assertIn("> Compress traffic [-]", t.redraw())
        self.pick(t, "Alias", "")
        t.send(REDO, "Redid: Compress traffic on b, now yes")
        self.assertIn("> Compress traffic [*]", t.redraw())
        t.send(REDO, "Nothing to redo.")

    def test_defaults_that_werent_there(self):
        t = self.start("Host a\n")
        t.send("g", "Defaults (Host *)")
        self.pick(t, "Compress traffic", " ")
        for key, value in (("u", "[-]"), (REDO, "[*]")):
            self.pick(t, "Address", key)
            t.wait_for(f"> Compress traffic {value}")

    @since(7, 8)
    def test_in_a_list_popup(self):
        t = self.start("Host a\n  LocalForward 1 a:1\n  LocalForward 2 b:2\n")
        t.send("e", "> Alias a")
        self.pick(t, "Local forwards")
        t.wait_for("> 1 a:1")
        t.send("jd", "Removed 2 b:2")
        t.send("u", "Undid: Local forwards on a, now with 2 b:2.")
        self.assertIn("> 2 b:2", t.redraw())
        t.send(REDO, "Redid: Local forwards on a, now without 2 b:2.")
        self.assertIn("│ 1 a:1 port", t.redraw())
        self.assertNotIn("│ 2 b:2 port", t.screen())
        t.send(REDO, "Nothing to redo.")

    def test_saving_keeps_it(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        self.port(t, "b", "22")
        t.send("u", "Undid")
        self.save(t)
        t.send(REDO, "Redid: Port on b")
        self.save(t)
        self.assertEqual(self.text(), ABC.replace("1\n", "11\n").replace("2\n", "22\n"))


class HistoryTests(HistoryCase):
    def rows(self, t: Tui) -> list[str]:
        return [ln.strip(" >") for ln in t.lines()[2:12]]

    def three(self) -> Tui:
        """On the history screen after three edits."""
        t = self.start(ABC)
        self.port(t, "a", "11")
        self.port(t, "b", "22")
        self.drop(t, "c")
        t.send("h", "Not saved yet")
        return t

    def test_nothing_yet(self):
        t = self.start(ABC)
        t.send("h", "Nothing changed since the last save.")

    def test_names_the_host_not_a_line_it_shares(self):
        t = self.start("Host web1 db1\n  User x\n\nHost web1\n  Port 1\n\nHost db1\n  Port 2\n")
        self.pick(t, "web1", "e")
        self.pick(t, "Alias")
        self.type(t, "web9")
        t.wait_for("> Alias web9")
        self.back(t)
        t.send("c", "Copy web9")
        self.type(t, "web2")
        t.wait_for("> Address")
        self.back(t)
        t.send("h", "Not saved yet")
        self.assertEqual(self.rows(t)[:3], ["Not saved yet", "Copied web9 to web2", "Renamed web1 to web9"])

    def test_lists_them_with_their_diff(self):
        t = self.three()
        self.assertEqual(self.rows(t)[:4], ["Not saved yet", "Deleted c", "Port on b: 2 to 22", "Port on a: 1 to 11"])
        self.assertIn("-Host c", t.screen())
        t.send("j")
        self.assertIn("- Port 2 + Port 22", t.redraw())
        t.send("\r", "b go back to before it c close")
        t.send(ESC, "Esc back")
        t.pump(0.1)
        t.send(ESC, "Enter connect")

    def test_go_back(self):
        t = self.three()
        t.send("jb", "Undo 2 changes?")
        self.assertIn("Deleted c", t.screen())
        t.send("n", "Esc back")
        t.send("b", "Undo 2 changes?")
        t.send("y", "Undid 2 changes, back to before: Port on b: 2 to 22.")
        self.at(t, "b", 4)
        t.send("h", "Undone, Ctrl-R redoes them")
        self.assertEqual(self.rows(t)[:6], ["Undone, Ctrl-R redoes them", "Deleted c", "Port on b: 2 to 22", "",
                                            "Not saved yet", "Port on a: 1 to 11"])
        t.send("kkb", "Redo 2 changes?")
        t.send("y", "Redid 2 changes, up to: Deleted c.")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Port 11\n\nHost b\n  Port 22\n\n")

    def test_undo_and_redo_in_there(self):
        t = self.three()
        t.send("u", "Undid: deleting c")
        self.assertIn("> Port on b: 2 to 22", t.redraw())
        t.send(REDO, "Redid: deleting c")
        self.assertIn("> Deleted c", t.redraw())

    def test_starts_at_the_save(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        self.save(t)
        t.send("h", "Nothing changed since the last save. u still undoes older changes.")
        self.port(t, "b", "22")
        t.send("h", "Not saved yet")
        self.assertEqual(self.rows(t)[:3], ["Not saved yet", "Port on b: 2 to 22", ""])

    def test_undone_past_the_save(self):
        t = self.start(ABC)
        self.port(t, "a", "11")
        self.port(t, "b", "22")
        self.save(t)
        t.send("u", "Undid")
        self.port(t, "c", "33")
        t.send("h", "You also undid saved changes.")
        self.assertEqual(self.rows(t)[:3], ["Not saved yet", "Port on c: 3 to 33", ""])

    def test_long_change_on_a_small_screen(self):
        body = "".join(f"  LocalForward {n} a:1\n" for n in range(10, 40))
        t = self.start(f"Host a\n{body}\nHost b\n")
        self.drop(t, "a")
        t.send("h", "more lines. Press Enter to see them")
        for size in (14, 60), (10, 60), (50, 200):
            t.resize(*size)
            t.pump(0.3)
            self.assertIn("> Deleted a", t.redraw())
        t.resize(10, 60)
        t.pump(0.3)
        t.send("\r", "-Host a")


class JumpTests(ListCase):
    def form(self, host: str = "web1", text: str = WILD) -> Tui:
        """In a host's form."""
        t = self.start(text)
        self.pick(t, host, "e")
        t.wait_for("Esc back")
        return t

    @since(7, 8)
    def test_to_the_line_that_wins_and_back(self):
        t = self.form()
        self.pick(t, "User", "")
        self.assertIn("Host web* on line 2 already sets User top", t.redraw())
        t.send("l", "This is line 2. Esc goes back to web1.")
        self.assertIn("> User top", t.redraw())
        self.assertIn("> web*", t.lines()[0])
        t.send(ESC, "> User deploy ignored, see line 2")
        self.assertIn("> web1", t.lines()[0])

    @since(7, 8)
    def test_to_where_a_value_comes_from(self):
        t = self.form()
        self.pick(t, "Compress traffic", "")
        self.assertIn("ssh uses yes from Defaults. l goes there.", t.redraw())
        t.send("l", "This is line 9.")
        self.assertIn("> Compress traffic [*] yes", t.redraw())
        self.assertIn("Defaults (Host *)", t.lines()[0])

    @since(7, 8)
    def test_several_places(self):
        t = self.form()
        self.pick(t, "Local forwards", "l")
        t.wait_for("Host web* on line 3: 1 a:1")
        t.send(ESC, "Esc back")
        self.assertNotIn("Nowhere", t.redraw())
        t.send("l", "Defaults on line 10: 2 b:2")
        t.send("j\r", "This is line 10.")
        self.assertIn("> Local forwards 2 b:2", t.redraw())

    def test_top_of_file(self):
        t = self.form("a", "User top\n\nHost a\n  User x\n")
        self.pick(t, "User", "")
        self.assertIn("At the top of the file, line 1 already sets User top", t.redraw())
        t.send("l", "This is line 1.")
        self.assertIn("Top of file, beats every host > User top", t.redraw())

    def test_within_the_form(self):
        t = self.form("a", "Host a\n  Ciphers aes128-ctr\n  Ciphers aes256-ctr\n")
        self.pick(t, "Ciphers aes256-ctr ignored", "l")
        t.wait_for("> Ciphers aes128-ctr")
        t.send(ESC, "Enter connect")

    def test_nowhere_to_go(self):
        t = self.form("a", "Host a\n  User x\n")
        for row in "Alias", "User", "Port", "Add an option":
            self.pick(t, row, "l")
            t.wait_for("Nowhere to go from here.")
            t.send("k")
            t.redraw()

    @since(7, 8)
    def test_edit_over_there(self):
        """Undo there stops at its own changes, back here it can take those back too."""
        t = self.form()
        self.pick(t, "Compress traffic", " ")
        t.wait_for("[ ] no")
        self.pick(t, "User", "l")
        t.wait_for("This is line 2.")
        t.send("u", "Nothing to undo here, go back first.")
        t.send("x", "User unset.")
        t.send(ESC, "> User deploy Port")
        t.send("u", "Undid: User on web*, now top")
        t.wait_for("> User deploy ignored, see line 2")
        t.send("u", "Undid: Compress traffic on web1")
        t.send("u", "Nothing to undo.")
        t.send(ESC, "Enter connect")
        self.at(t, "web1", 5)

    def test_from_a_read_only_form(self):
        t = self.form("Match", "User top\n\nMatch user git\n  User x\n")
        self.pick(t, "User", "l")
        t.wait_for("This is line 1.")
        t.send(ESC, "Read-only")

    def test_from_an_included_file_to_the_config(self):
        inc = write(os.path.join(self.home, "work"), "Host w1\n  User x\n")
        t = self.form("w1", f"User top\nInclude {inc}\nHost *\n  Compression yes\n")
        t.wait_for("User x ignored, see line 1 of ~/.ssh/config")
        t.wait_for("Compress traffic [-] yes, from Defaults in ~/.ssh/config")
        self.pick(t, "Compress traffic", "l")
        t.wait_for("This is line 4.")
        t.send(" ", "[ ] no")  # this one is ours to edit
        t.send(ESC, "~/work > w1")
        t.wait_for("Compress traffic [-] no, from Defaults in ~/.ssh/config")

    def test_from_the_config_to_an_included_file(self):
        inc = write(os.path.join(self.home, "work"), "\nHost *\n  User x\n  Port 5\n")
        t = self.form("a", f"Include {inc}\nHost a\n  User me\nHost b\n  User me\n")
        t.wait_for("User me ignored, see line 3 of ~/work")
        t.wait_for("Port 5, from Defaults in ~/work")
        self.pick(t, "User", "l")
        t.wait_for("This is line 3.")
        t.wait_for("~/work > Defaults")
        t.send(ESC, "User me ignored")
        t.send(ESC, "Enter connect")
        t.wait_for("User me ignored, see line 3 of ~/work")  # the preview
        t.send("*", "2 marked")
        t.send("e", "2 marked hosts")
        t.wait_for("Port 5, from Defaults in ~/work")

    def test_shows_what_cant_be_edited(self):
        app = m.App.__new__(m.App)
        inc = doc("Port 1\n\nHost b\n  User x\n")
        app.doc = doc("Match user git\n  Port 22\n")
        app.stores, app.open_file = {}, lambda d: False
        app.store, app.locks = mock.Mock(target="/config"), {}
        app.sources, app.floor, app.ceiling = [m.Source("/work", inc, True)], 3, ([], 0)
        seen = []
        app.edit_block = lambda *a, **k: seen.append((*a, k["source"], k["goto"]))
        for d, block in (app.doc, 1), (inc, 0), (inc, 1):
            line = d.blocks()[block].options[0]
            app.show_line(d, line, "a", "a")
            self.assertEqual(seen.pop(), (d, block, "b" if block and d is inc else None, True,
                                          "/work" if d is inc else "", line))
        self.assertEqual(app.floor, 3)


if __name__ == "__main__":
    unittest.main()
