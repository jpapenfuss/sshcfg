"""Where one feature meets another."""
from __future__ import annotations

import os
import unittest

from helpers import Tui, doc, load, since, write
from test_edit import EditCase

m = load()


class HeadingTests(unittest.TestCase):
    def delete(self, text: str, name: str) -> str:
        """The file after deleting a host."""
        d = doc(text)
        m.delete_block(d, next(b for b in d.blocks() if name in b.patterns))
        return d.to_bytes().decode()

    def test_headings_outlive_their_first_host(self):
        for heading in ("#### PROD ####\n", "# --- PROD ---\n", "########\n# PROD\n########\n"):
            self.assertEqual(self.delete(heading + "# ask Sam\nHost a\n  Port 1\n\nHost b\n", "a"), heading + "Host b\n")

    def test_headings_stay_apart(self):
        self.assertEqual(self.delete("#### A ####\nHost a\n\n#### B ####\nHost b\n", "a"),
                         "#### A ####\n\n#### B ####\nHost b\n")

    def test_headings_right_below_each_other_stay_apart_too(self):
        box = "####\n# B\n####\nHost b\n"
        self.assertEqual(self.delete("#### A ####\nHost a\n" + box, "a"), "#### A ####\n\n" + box)

    def test_notes_still_go(self):
        self.assertEqual(self.delete("# ask Sam\nHost a\n\nHost b\n", "a"), "Host b\n")

    def test_copying_leaves_the_heading(self):
        d = doc("#### PROD ####\nHost a\n")
        m.copy_host(d, d.blocks()[1], "b")
        self.assertEqual(d.to_bytes().decode().count("PROD"), 1)


class SharedTests(unittest.TestCase):
    A, B, BOTH = "Host a\n  Port 1\n\n", "Host b\n  Port 2\n\n", "Host a b\n  User x\n\n"

    def test_shared_wherever_the_hosts_are(self):
        for text in (self.A + self.B + self.BOTH, self.A + self.BOTH + self.B, self.BOTH + self.A + self.B):
            with self.subTest(text):
                rows = [(r.alias, r.label) for r in m.host_rows(doc(text), [])]
                self.assertEqual(sorted(rows, key=str), [("a", "a"), ("b", "b"), (None, "a b")])

    def test_one_host_with_two_names_shares_nothing(self):
        for text in ("Host a b\n  User x\n\nHost a\n  Port 1\n", "Host a b\n\nHost a b c\n", "Host a b\n\nHost b a\n"):
            self.assertIn("a", [r.alias for r in m.host_rows(doc(text), []) if r.block.index == 1], text)

    def test_moved_below_what_it_shares_and_renamed(self):
        d = doc(self.A + self.B + self.BOTH)
        plan = m.MovePlan(d, {2})
        self.assertEqual(m.OrderCheck(d, []).changes(plan.order(2), {2}), ({}, []))
        d.lines[:] = plan.take(2)
        self.assertEqual(d.to_bytes().decode(), self.A + self.BOTH + self.B)
        m.follow_names(d, [], lambda: m.set_patterns(d, d.blocks()[3], ["bb"]), {"b": ["bb"]})
        self.assertIn("Host a bb\n  User x\n", d.to_bytes().decode())

    def follow(self, text: str, name: str, *new: str) -> str:
        """The file after deleting, renaming or copying a host, new is what the name becomes."""
        d = doc(text)

        def change() -> None:
            """The edit itself, on the host's own block."""
            block = m.own_block(d, name)
            if name in new:
                m.copy_host(d, block, new[-1])
            elif new:
                m.set_patterns(d, block, list(new))
            else:
                m.delete_block(d, block)
        m.follow_names(d, [], change, {name: list(new)})
        return d.to_bytes().decode()

    def test_the_last_one_takes_settings_from_above(self):
        text = self.follow("Host a b\n  Port 9\n\nHost a\n  Port 1\n\nHost b\n", "b")
        self.assertEqual(text, "Host a\n  Port 9\n  Port 1\n\n")

    def test_the_last_one_keeps_its_note(self):
        text = self.follow("Host a b\n  Port 9\n\nHost a\n  # ask Sam\n  Port 1\n\nHost b\n", "b")
        self.assertEqual(text, "Host a\n  # ask Sam\n  Port 9\n  Port 1\n\n")

    def test_the_last_one_doesnt_change_others(self):
        text = self.follow("Host a c\n\nHost a b\n  User x\n\nHost a\n  Port 1\n\nHost b\n\nHost c\n", "b")
        self.assertEqual(text, "Host a c\n\nHost a\n  User x\n  Port 1\n\nHost c\n")

    def test_a_copy_has_its_own_block(self):
        d = doc(self.follow(self.BOTH + self.A + self.B, "a", "a", "c"))
        self.assertEqual(m.own_block(d, "c").patterns, ["c"])
        self.assertIn("Host a c b\n", d.to_bytes().decode())

    def restore(self, now: str, text: str, index: int) -> str:
        """The file after bringing back one block of text."""
        d = doc(now)
        m.put_back(d, doc(text), index)
        return d.to_bytes().decode()

    def test_restoring_below_what_it_shares(self):
        old = "Host a b c\n  User x\n\n" + self.A + self.B + "Host c\n"
        self.assertEqual(self.restore(self.follow(old, "a"), old, 2).strip(), old.strip())
        # the list is still there, so it doesn't get them twice
        self.assertEqual(self.restore(old.replace("Port 1", "Port 5"), old, 2), old)

    def test_restoring_shared_settings_makes_no_hosts(self):
        three = "Host c\n\nHost a b c\n  User x\n"
        old = self.A + self.B + three
        self.assertEqual(self.restore(self.A + self.B, old, 4), self.A + self.B + "Host a b\n  User x\n")
        self.assertEqual([h[1] for h in m.lost_hosts(doc(old), doc(self.A))], ["b", "c"])  # nobody left to share it


class ColumnTests(unittest.TestCase):
    OWN = "Host a\n  HostName a.x\n\nHost b\n  HostName b.x\n\n"
    BOTH = "Host a b\n  User sam\n  IdentityFile ~/.ssh/work\n\n"

    def columns(self, text: str) -> dict[str, tuple[str, ...]]:
        """Address, user and key of each host in the list."""
        return {r.alias: r.text()[1:] for r in m.host_rows(doc(text), []) if r.alias}

    def test_shared_settings_show_on_each_host(self):
        for text in (self.OWN + self.BOTH, self.BOTH + self.OWN):
            with self.subTest(text):
                self.assertEqual(self.columns(text), {"a": ("a.x", "sam", "work"), "b": ("b.x", "sam", "work")})

    def test_the_first_one_wins(self):
        own = self.OWN.replace("a.x\n", "a.x\n  User root\n  IdentityFile ~/.ssh/a\n")
        self.assertEqual(self.columns(own + self.BOTH)["a"], ("a.x", "root", "a"))
        self.assertEqual(self.columns(self.BOTH + own)["a"], ("a.x", "sam", "work"))

    def test_not_if_something_else_beats_it(self):
        for first in ("User top\n\n", "Host *\n  User top\n\n", "Host a*\n  User top\n\n"):
            with self.subTest(first):
                self.assertEqual(self.columns(first + self.OWN + self.BOTH)["a"], ("a.x", "", "work"))
        self.assertEqual(self.columns("Host !a *\n  User top\n\n" + self.OWN + self.BOTH)["a"][1], "sam")

    def test_defaults_stay_out_of_it(self):
        text = self.OWN + "Host a b\n  Port 1\n\nHost *\n  User top\n  IdentityFile ~/.ssh/top\n"
        self.assertEqual(self.columns(text)["a"], ("a.x", "", ""))

    def test_filter_finds_shared_users_and_keys(self):
        own = self.OWN.replace("a.x\n", "a.x\n  IdentityFile ~/.ssh/mine\n")
        d = doc(own + self.BOTH)
        f = m.Finder(m.host_rows(d, []), m.Order(d, "config", []))
        for text, names in (("user:sam", ["a", "b"]), ("key:work", ["a", "b"]), ("key:mine", ["a"])):
            with self.subTest(text):
                self.assertEqual([r.alias for r in f.rows if r.alias and f.rank(r, f.words(text)) is not None], names)


class MoveTests(unittest.TestCase):
    def test_a_key_thats_there_twice_only_counts_once(self):
        d = doc("Host a\n  IdentityFile x\n  IdentityFile y\n\nHost *\n  IdentityFile x\n")
        self.assertEqual(m.OrderCheck(d, []).changes(m.MovePlan(d, {1}).order(1), {1}), ({}, []))


class CommandTests(unittest.TestCase):
    def test_no_shell_only_with_a_tunnel(self):
        login = m.read_command("ssh -N u@h")
        self.assertNotIn("SessionType", login.options)
        self.assertIn("-N", " ".join(login.dropped))
        self.assertEqual(m.read_command("ssh -N -L 1:h:2 u@h").options["SessionType"], ["none"])

    def test_names_a_shell_would_choke_on(self):
        for user in ("a;b", "$(id)", "a`b", "a|b", "x\\"):
            self.assertIn("can't contain", m.check_value("user", user))
        for user in ("jo", "DOMAIN\\jo", "jo.doe-x_1", "${USER}", "%u", "jo@corp"):
            self.assertIsNone(m.check_value("user", user), user)


class SmallTests(EditCase):
    def test_every_switched_off_option_is_not_a_note(self):
        for name in [*m.MORE, *m.RENAMED, *m.GONE]:  # the ones in the form have checks of their own
            d = doc(f"#{name} yes\nHost a\n")
            self.assertEqual(m.get_note(d, d.blocks()[1]), [], name)

    def test_rejected_line_in_a_match_block_has_a_name(self):
        t = self.start("Match user git\n  HostName %z\n\nHost a\n  Port 1\n")
        spot = m._spot(doc("Match user git\n").blocks()[1])
        self.assertEqual(spot, "Match user git")
        t.wait_for("Q quit")

    def test_already_saved_forgets_the_last_setting(self):
        text = "Host a\n  Port 1\n\nHost b\n"
        t = self.edit("a", text)
        self.pick(t, "Port")
        self.type(t, "2")
        t.wait_for("> Port 2")
        write(self.config, text.replace("Port 1", "Port 2"))
        t.send("s", "already has these changes")
        t.send("\x1b", "Q quit")
        t.send("j", "> b")
        t.send("e", "Esc back")
        self.assertIn("> Alias", t.redraw())

    def test_l_on_marked_hosts(self):
        t = self.start("Host p-*\n  User x\n\nHost p-1\n  User y\n\nHost p-2\n  User y\n")
        t.send("*e", "marked hosts")
        self.pick(t, "User", "l")
        t.wait_for("This is line 2")


class ScreenTests(EditCase):
    def test_v_leads_to_the_line(self):
        t = self.edit("a", "Host a\n  HostName h\n\nHost *\n  User u\n")
        t.send("v", "what ssh will do")
        self.pick(t, "User", "l")
        t.wait_for("This is line 5")
        t.wait_for("> User")
        self.pick(t, "User", "x")
        t.wait_for("User unset")
        t.send("\x1b", "what ssh will do")
        self.assertNotIn(" u ", next(ln for ln in t.lines() if "User" in ln))  # looked again

    def test_v_leads_into_an_included_file(self):
        inc = write(os.path.join(self.home, "work"), "Host db\n  User admin\n", 0o400)
        t = self.start(f"Include {inc}\n")
        t.send("v", "what ssh will do")
        self.pick(t, "User", "l")
        t.wait_for("Read-only, from ~/work")

    def test_v_with_nowhere_to_go(self):
        t = self.edit("a", "Host a\n  HostName h\n")
        t.send("v", "what ssh will do")
        self.pick(t, "Port", "l")
        t.wait_for("No line sets this")

    def test_filter_finds_notes_after_everything_else(self):
        t = self.start("# the billing box\nHost web1\n\nHost db\n  User billing\n\nHost other\n")
        t.send("/bill", "Filter: bill")
        text = t.redraw()
        self.assertLess(text.index("> db"), text.index("web1"))
        self.assertNotIn("other", text)

    def test_shared_settings_never_beat_a_host(self):
        t = self.start("Host web*\n  User x\n\nHost my-web\n")
        t.send("/web", "Filter: web")
        self.assertIn("> my-web", t.redraw())
        self.assertIn("web*", t.screen())

    def test_every_new_host_gets_checked(self):
        write(os.path.join(self.home, ".zsh_history"), "ssh u@one.lan\nssh -o ControlPath=%Z u@two.lan\n")
        t = self.start("Host a\n")
        t.send("i", ".zsh_history")
        t.send("y", "one.lan")
        t.send(" j \r", "Add")
        t.send("y", "ssh doesn't accept this")

    def test_keys_are_on_the_first_screen(self):
        t = self.edit("a", "Host a\n  HostName h\n")
        self.assertIn("Private keys", t.redraw())


class SequenceTests(EditCase):
    """One thing after another, where something kept from before was out of date."""
    TEXT = "Host a\n  User deploy\n\nHost b\n  User ops\n\nHost c\n  Port 1\n"

    def included(self) -> Tui:
        """w1 and w2 in another file, their user comes from Defaults."""
        work = write(os.path.join(self.home, "work"), "Host w1\n  HostName x\n\nHost w2\n  HostName y\n")
        return self.start(f"Include {work}\n\nHost web1\n  Port 1\n\nHost *\n  User old\n")

    def test_marked_form_sees_changes_in_other_files(self):
        t = self.included()
        self.pick(t, "w1", " ")
        t.send(" e", "2 marked hosts")
        self.pick(t, "User", "l")
        t.wait_for("> Defaults")
        self.pick(t, "User", "\r")
        t.wait_for("Someone else")
        self.pick(t, "Someone else...")
        t.wait_for("Enter accept")
        self.type(t, "new")
        t.wait_for("User new")
        t.send("\x1b", "new, from Defaults")
        t.send("l", "> Defaults")

    def test_effective_sees_changes_in_other_files(self):
        work = write(os.path.join(self.home, "work"), "Host w1\n  User old\n")
        t = self.start(f"Include {work}\n\nHost web1\n  Port 1\n")
        self.pick(t, "w1", "v")
        t.wait_for("what ssh will do")
        self.pick(t, "User", "l")
        t.wait_for("> w1")
        self.pick(t, "User", "\r")
        t.wait_for("Someone else")
        self.pick(t, "Someone else...")
        t.wait_for("Enter accept")
        self.type(t, "new")
        t.wait_for("User new")
        t.send("\x1b", "what ssh will do")
        self.assertRegex(t.redraw(), "User +new +from")

    def test_mark_never_moves_to_another_host(self):
        """Another program put prod where w2 was. That's no rename."""
        t = self.included()
        self.pick(t, "w2", " ")
        t.wait_for("1 marked")
        write(os.path.join(self.home, "work"), "Host w1\n  HostName x\n\nHost prod\n  HostName z\n")
        self.pick(t, "web1", "e")
        t.wait_for("Esc back")
        t.send("\x1b")
        t.wait_for("prod")
        self.assertNotIn("marked", t.redraw())

    def test_undo_for_several_hosts_names_no_single_value(self):
        t = self.start(self.TEXT)
        t.send("*e", "3 marked hosts")
        self.pick(t, "User", "\r")
        t.wait_for("Someone else")
        self.pick(t, "Someone else...")
        t.wait_for("Enter accept")
        self.type(t, "root")
        t.wait_for("User root")
        t.send("\x1b", "3 marked")
        t.send("u", "Undid: ")
        self.assertNotIn("now deploy", t.redraw())

    def test_mark_follows_a_host_without_settings(self):
        t = self.start("Host web1\n\nHost web2\n")
        self.pick(t, "web1", " ")
        t.send("e", "Esc back")
        self.pick(t, "Alias")
        t.wait_for("Enter accept")
        self.type(t, "new1")
        t.wait_for("> new1")
        t.send("\x1b", "1 marked")

    def test_editing_an_option_under_its_old_name(self):
        t = self.start("Host a\n  KeepAlive yes\n\nHost b\n  KeepAlive yes\n")
        t.send("e", "Esc back")
        self.pick(t, "KeepAlive")
        t.wait_for("( )")
        t.send("j\r", "KeepAlive no")
        t.send("\x1b", "Q quit")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  KeepAlive no\n\nHost b\n  KeepAlive yes\n")

    @since(7, 8)
    def test_changing_a_variable_never_splits_it(self):
        t = self.start('Host a\n  SetEnv "OPTS=mode=fast level=2"\n')
        t.send("e", "Esc back")
        self.pick(t, "Set variables")
        t.wait_for("Add...")
        t.send("k" * 5 + "\r", "Enter accept")
        t.send("\x7f3\r", "level=3")
        t.send("\x1b\x1b", "Q quit")
        self.save(t)
        self.assertEqual(self.text(), 'Host a\n  SetEnv "OPTS=mode=fast level=3"\n')

    def test_redo_a_fix(self):
        t = self.start("Host a\n  Port 1\n  Port 2\n")
        t.send("p", "is ignored")
        t.send("f", "No problems found")
        t.send("u", "is ignored")
        t.send("\x12", "No problems found")

    def test_one_marked_host_behind_the_filter(self):
        t = self.start(self.TEXT)
        self.pick(t, "a", " ")
        t.send("/ops\t", "> b")
        t.send("e", "Edit a?")
        t.send("n", "Filter: ops")
        t.send("ey", "Esc back")
        t.send("\x1b", "Filter: ops")

    def test_connecting_to_a_host_thats_not_saved(self):
        t = self.start(self.TEXT)
        t.send("a", "New host")
        self.type(t, "fresh")
        t.wait_for("Esc back")
        t.send("\x1b", "Q quit")
        for key in "\rw":
            t.send(key, "fresh isn't in there yet")
            self.assertNotIn("anyway", t.redraw())
            t.send("c", "Q quit")

    def test_undoing_a_note_selects_its_host(self):
        t = self.start("# hello\n" + self.TEXT)
        t.send("e", "Esc back")
        self.pick(t, "Note")
        t.wait_for("Enter accept")
        self.type(t, " there")
        t.send("\x1b", "Q quit")
        self.pick(t, "c", "")
        t.send("u", "Undid: ")
        self.assertIn("> a ", t.redraw())
        self.pick(t, "c", "")
        t.send("\x12", "Redid")
        self.assertIn("> a ", t.redraw())


if __name__ == "__main__":
    unittest.main()
