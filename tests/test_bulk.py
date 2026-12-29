from __future__ import annotations

import os
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, since, takes_trailing_comments, write
from test_edit import EditCase

m = load()
WHY = " # why" if takes_trailing_comments() else ""

HOSTS = f"""\
Host web1
  HostName 10.0.0.1
  User deploy

Host web2
  HostName 10.0.0.2
  User admin{WHY}

Host web3
  HostName 10.0.0.3

Host db1 db
  HostName 10.0.0.9
  User admin

Host *.lab
  User lab

Host *
  Compression yes
"""


class BulkCase(EditCase):
    """EditCase with several hosts marked."""

    def saved(self, t: Tui) -> str:
        """Save, and return what's in the config then."""
        self.save(t)
        return self.text()

    def stars(self, t: Tui) -> list[str]:
        """The hosts with a mark, as far as they're on screen."""
        t.redraw()
        return [ln[3:].split()[0] for ln in t.lines() if ln[:1] == "*"]

    def back(self, t: Tui, expect: str) -> None:
        """Esc on its own, or the next letter counts as Alt."""
        t.send("\x1b", expect)
        t.pump(0.1)

    def marked(self, keys: str, text: str = HOSTS, **env: str) -> Tui:
        """Start with that config and press keys in the list, to mark some."""
        t = self.start(text, **env)
        t.wait_for("Shared settings")
        t.send(keys)
        return t


class MarkTests(BulkCase):
    def test_space_marks_and_moves_down(self):
        t = self.marked(" ")
        t.wait_for("1 marked")
        self.assertTrue(any(ln.startswith("*  web1") for ln in t.lines()), t.lines())
        self.assertIn("> web2", t.redraw())
        t.send("k", "> web1")
        self.assertTrue(any(ln.startswith("*> web1") for ln in t.lines()), t.lines())
        t.send(" ")
        t.until(lambda: "1 marked" not in t.screen(), "still marked")

    def test_star_marks_what_the_filter_shows(self):
        t = self.marked("/web\t*")
        t.wait_for("3 marked")
        t.send("\x15/db1\t*", "4 marked, 3 hidden")
        t.send("*", "3 marked, 3 hidden")

    def test_star_fills_up_then_clears(self):
        t = self.marked(" *")
        t.wait_for("5 marked")
        t.send("*", "Unmarked 5 hosts")
        self.assertNotIn("5 marked", t.redraw())

    def test_esc_clears_marks_then_filter(self):
        t = self.marked("/web\t*")
        t.wait_for("3 marked")
        t.send("\x1b", "Unmarked 3 hosts")
        self.assertIn("Filter: web", t.redraw())
        t.send("\x1b")
        t.until(lambda: "Filter:" not in t.screen(), "still filtered")

    def test_only_hosts_we_can_edit(self):
        inc = write(os.path.join(self.home, "work"), "Host far\n  User x\n", 0o400)
        t = self.marked("*", f"Include {inc}\n\n" + HOSTS)
        t.wait_for("5 marked")
        self.assertIn("Marked 5 hosts. 1 host isn't, its file is read-only here.", t.screen())
        self.pick(t, "far", " ")
        t.wait_for("read-only here")
        self.pick(t, "*.lab", " ")
        t.wait_for("Only single hosts")
        self.assertIn("5 marked", t.redraw())

    def test_counts_hosts_we_cannot_edit_not_rows(self):
        inc = write(os.path.join(self.home, "work"), "Host far1\n\nHost far2\n\nHost far*\n  User x\n", 0o400)
        t = self.marked("*", f"Include {inc}\n\n" + HOSTS)
        t.wait_for("Marked 5 hosts. 2 hosts aren't, their files are read-only here.")

    def test_enter_connects_to_the_highlighted_one(self):
        t = self.marked("  ")
        t.wait_for("2 marked")
        t.send("\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- web3"], "no connect")

    def test_mark_follows_a_rename(self):
        t = self.marked(" ke")
        t.wait_for("Alias")
        self.pick(t, "Alias")
        self.type(t, "www")
        t.wait_for("> Alias www")
        t.send("\x1b")
        t.wait_for("1 marked")
        self.assertTrue(any("www" in ln for ln in t.lines() if ln.startswith("*")), t.lines())
        t.send("u", "Undid")
        self.assertEqual(self.stars(t), ["web1"])

    def test_mark_stays_when_undo_puts_another_name_back_on_its_line(self):
        t = self.marked("", "Host a b\n  User shared\n\nHost b\n  HostName 2.2.2.2\n\nHost *\n")
        self.pick(t, "a", "e")
        self.pick(t, "Alias")
        self.type(t, "a")
        t.wait_for("unsaved changes")
        self.back(t, "Shared settings")
        self.pick(t, "a", " ")
        t.wait_for("1 marked")
        t.send("u", "Undid")
        self.assertEqual(self.stars(t), ["a"])

    def test_mark_goes_with_a_removed_alias_and_comes_back(self):
        t = self.marked("jjj ")
        self.pick(t, "db1", "e")
        t.wait_for("Alias")
        self.pick(t, "Alias")
        self.type(t, "db")
        t.wait_for("> Alias db")
        self.back(t, "A add")
        self.assertEqual(self.stars(t), [])
        t.send("u", "Undid")
        self.assertEqual(self.stars(t), ["db1"])

    def test_marks_survive_a_save(self):
        t = self.marked("  e")
        self.pick(t, "Port")
        self.type(t, "22")
        t.wait_for("on 2 hosts")
        self.back(t, "Space mark")
        t.send("s", "Save these changes?")
        t.send("y", "Saved")
        self.assertEqual(self.stars(t), ["web1", "web2"])

    def test_space_in_the_filter_is_text(self):
        t = self.marked("/web 10")
        t.wait_for("Filter: web 10")
        self.assertNotIn("marked", t.redraw())

    def test_small_and_plain(self):
        t = self.marked("*", LC_ALL="C")
        t.resize(10, 60)
        t.wait_for("5 marked")
        self.assertTrue(any(ln.startswith("*") for ln in t.lines()), t.lines())
        t.send("e", "5 marked hosts")
        self.back(t, "Space mark")
        t.send("d", "Delete 5 hosts?")


class ChangeTests(BulkCase):
    def test_user_on_three(self):
        t = self.marked("   e")
        t.wait_for("3 marked hosts")
        self.assertIn("> User", t.redraw())
        self.assertIn("deploy on 1, admin on 1, unset on 1", t.screen())
        self.assertIn("deploy: web1.", t.screen())
        self.assertIn("web1, web2, web3", t.lines()[1])
        t.send("\r", "Someone else...")
        self.pick(t, "Someone else")
        t.wait_for("Enter accept")
        self.type(t, "ops")
        t.wait_for("Set User to ops on 3 hosts. U undoes it.")
        self.assertIn("> User ops", t.redraw())
        want = HOSTS.replace("User deploy", "User ops").replace(f"User admin{WHY}\n\nHost web3", f"User ops{WHY}\n\nHost web3")
        want = want.replace("10.0.0.3\n", "10.0.0.3\n  User ops\n")
        self.assertEqual(self.saved(t), want)

    def test_one_undo(self):
        t = self.marked("   e")
        self.pick(t, "Port")
        self.type(t, "22")
        t.wait_for("Set Port to 22 on 3 hosts")
        self.back(t, "Space mark")
        t.send("u", "Undid: Port on 3 hosts")
        self.assertIn("3 marked", t.redraw())
        t.send("s", "Nothing to save")

    def test_unset(self):
        t = self.marked("   e")
        self.pick(t, "User", "x")
        t.wait_for("Unset User on 2 hosts. U undoes it. 1 already had it that way.")
        t.send("x", "None of them set")
        want = HOSTS.replace("  User deploy\n", "").replace(f"  User admin{WHY}\n\nHost web3", "\nHost web3")
        self.assertEqual(self.saved(t), want)

    def test_nothing_to_change(self):
        t = self.marked("*e")
        self.pick(t, "Compress traffic [-] yes, from Defaults", " ")
        t.wait_for("Set Compress traffic to no on 5 hosts")
        self.pick(t, "Port")
        self.type(t, "22")
        t.wait_for("Set Port to 22 on 5 hosts")
        t.send("\r", "Enter accept")
        t.send("\r", "All 5 already have that, nothing changed.")

    def test_all_different(self):
        t = self.marked("jjj    kkkk e", HOSTS.replace("Host db1 db", "Host db1\n\nHost db"))
        self.assertIn("Address 10.0.0.2 on 1, unset on 1, 10.0.0.9 on 1", t.redraw())
        t = self.marked("*", HOSTS.replace("Host db1 db", "Host db"))
        t.send("e", "Address all different")

    def test_bad_value(self):
        t = self.marked("  e")
        self.pick(t, "Port")
        self.type(t, "nope")
        t.wait_for("ssh doesn't accept this")
        t.send("r", "Enter accept")
        self.back(t, "Tab section")
        self.pick(t, "Address")
        self.type(t, "a b")
        t.wait_for("can't contain spaces")
        self.back(t, "Tab section")
        self.back(t, "Space mark")
        t.send("s", "Nothing to save")

    def test_shared_block_says_so(self):
        t = self.marked("jjj e")
        # one mark is just that host, whatever is highlighted
        t.wait_for("Shared by: db1, db")
        self.back(t, "1 marked")
        self.assertIn("> db1", t.redraw())
        self.pick(t, "web1", " ")
        t.wait_for("2 marked")
        t.send("e", "Change 2 hosts?")
        self.assertIn("db shares its settings with db1, so it changes too", t.screen())
        t.send("n")
        t.until(lambda: "Change 2 hosts?" not in t.screen(), "still asking")
        t.send("ey", "2 marked hosts")
        self.pick(t, "Port")
        self.type(t, "22")
        t.wait_for("Set Port to 22 on 2 hosts, and on db, which shares their settings")

    def test_hidden_ones_are_named(self):
        t = self.marked("  /web3\t e")
        t.wait_for("Change 3 hosts?")
        self.assertIn("The filter hides 2 of them: web1, web2", t.screen())

    def test_ignored_after_the_change(self):
        text = "Host web*\n  Port 9\n\nHost web1\n\nHost db1\n\nHost *\n"
        t = self.marked("*e", text)
        t.wait_for("2 marked hosts")
        self.pick(t, "Port")
        t.wait_for("on web1 an earlier line already sets this")
        self.type(t, "22")
        t.wait_for("Set Port to 22 on 2 hosts. U undoes it. On web1 ssh ignores it")
        self.assertIn("22 ignored on 1", t.redraw())

    def test_jump_skips_the_bastion(self):
        t = self.marked("*e", HOSTS.replace("Host db1 db\n", "Host gate\n"))
        self.pick(t, "Jump through")
        t.wait_for("Somewhere else")
        self.pick(t, "( ) gate")
        t.wait_for("Set Jump through to gate on 3 hosts. U undoes it. Left out gate, it can't jump through itself.")
        self.assertEqual(self.saved(t).count("ProxyJump gate"), 3)

    def test_one_left_that_already_has_it(self):
        t = self.marked("*e", "Host gate\n\nHost a\n  ProxyJump gate\n\nHost *\n")
        self.pick(t, "Jump through")
        self.pick(t, "( ) gate")
        t.wait_for("a already has that, nothing changed.")

    def test_bad_token_shows_even_if_the_first_host_ignores_it(self):
        text = "Host a*\n  HostName ok\n\nHost a1\n\nHost b1\n\nHost *\n"
        t = self.marked("*e", text)
        self.pick(t, "Address")
        self.type(t, "%z")
        t.wait_for("ssh doesn't accept this")


class OldSshTests(unittest.TestCase):
    """What "none, connect directly" does on marked hosts where ssh takes ProxyJump none for a host, 7.7 and older."""
    DIRECT: dict[str, list[str]] = {"proxycommand": ["none"], "proxyjump": []}  # what pick() sends there

    def set(self, text: str, *names: str) -> Any:
        """An App without a screen or ssh, after that edit on those hosts."""
        app = m.App.__new__(m.App)
        app.doc, app.away = doc(text), None
        app.sources, app.problems, app.undos, app.floor = [], [], [], 0
        app.store = mock.Mock(target="/nowhere/config")
        app.rows = m.host_rows(app.doc, [])
        app.message("")

        def apply(change: Any, alias: str | None, what: str = "that", **_: object) -> bool:
            change()
            app.undos.append(what)
            return True
        app.apply = apply
        self.assertTrue(app.set_all(tuple((r.block.index, r.label) for r in app.rows if r.alias in names), self.DIRECT, None))
        return app

    def test_says_what_it_did(self):
        app = self.set("Host a\n  ProxyJump gate\n\nHost b\n  ProxyJump gate\n\nHost gate\n", "a", "b")
        self.assertEqual(app.doc.to_bytes().decode(), "Host a\n  ProxyCommand none\n\nHost b\n  ProxyCommand none\n\nHost gate\n")
        self.assertEqual(app.note, "Set Proxy command to none and unset Jump through on 2 hosts. U undoes it.")
        self.assertTrue(app.note_good)

    def test_still_says_where_ssh_ignores_it(self):
        text = "Host a*\n  ProxyJump gate\n\nHost a1\n  ProxyJump gate\n\nHost b\n  ProxyJump gate\n\nHost gate\n"
        app = self.set(text, "a1", "b")
        self.assertEqual(app.note, "Set Proxy command to none and unset Jump through on 2 hosts. U undoes it. "
                                   "On a1 ssh ignores Proxy command. An earlier line already sets it.")
        self.assertFalse(app.note_good)


class AddingTests(BulkCase):
    TEXT = """\
Host a
  LocalForward 1 h:1

Host b
  LocalForward 2 h:2
  LogLevel INFO

Host c

Host *
"""

    def forward(self, answer: str) -> Tui:
        """Add a forward to marked hosts that have different ones, and answer the question that brings up."""
        t = self.marked("*e", self.TEXT)
        t.wait_for("3 marked hosts")
        self.pick(t, "Local forwards")
        t.wait_for("don't all have the same")
        t.send("\r", "Enter accept")
        self.type(t, "3 h:3")
        t.wait_for("Add or replace?")
        self.assertIn("a: 1 h:1", t.screen())
        t.send(answer)
        return t

    @since(7, 8)
    def test_add(self):
        t = self.forward("a")
        t.wait_for("Added 3 h:3 to Local forwards on 3 hosts")
        t.send("\x1b")
        text = self.saved(t)
        self.assertEqual(text.count("LocalForward 3 h:3"), 3)
        self.assertIn("LocalForward 1 h:1", text)

    @since(7, 8)
    def test_replace(self):
        t = self.forward("r")
        t.wait_for("Set Local forwards to 3 h:3 on 3 hosts")
        # all the same now, so the list can edit and remove
        self.pick(t, "3 h:3", "d")
        t.wait_for("Removed 3 h:3 from Local forwards on 3 hosts")
        t.send("\x1b")
        self.assertNotIn("LocalForward", self.saved(t))

    def test_cancel(self):
        t = self.forward("c")
        for expect in ("Esc done", "Tab section", "Space mark"):
            self.back(t, expect)
        t.send("s", "Nothing to save")

    def test_edit_one_line_everywhere(self):
        t = self.marked("*e", "Host a\n  SendEnv X\n  SendEnv Y\n\nHost b\n  SendEnv X\n  SendEnv Y\n\nHost *\n")
        self.pick(t, "Send variables")
        t.send("\r", "Enter accept")
        self.type(t, "Z")
        t.wait_for("on 2 hosts")
        t.send("\x1b")
        self.assertEqual(self.saved(t).count("SendEnv Z\n  SendEnv Y\n"), 2)

    @since(7, 8)
    @unittest.skipUnless(takes_trailing_comments(), "this ssh wants no comment behind a value")
    def test_the_same_keys_in_another_order(self):
        for name in ("k1", "k2"):
            write(os.path.join(self.ssh_dir, name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")
        t = self.marked("*e", "Host a\n  IdentityFile ~/.ssh/k1\n  IdentityFile ~/.ssh/k2\n\n"
                              "Host b\n  IdentityFile ~/.ssh/k2 # why\n  IdentityFile ~/.ssh/k1\n\nHost *\n")
        self.pick(t, "Private keys")
        t.wait_for("[ ] k2")
        # ssh tries them in this order, so b did change
        t.send(" j \r", "Set Private keys to k1, k2 on 1 host. U undoes it. 1 already had it that way.")
        t.send("n", "Enter change")
        t.redraw()
        self.assertIn("> Private keys            k1, k2\n", "\n".join(t.lines()) + "\n")
        self.back(t, "Space mark")
        self.assertEqual(self.saved(t), "Host a\n  IdentityFile ~/.ssh/k1\n  IdentityFile ~/.ssh/k2\n\n"
                                        "Host b\n  IdentityFile ~/.ssh/k1\n  IdentityFile ~/.ssh/k2 # why\n\nHost *\n")

    @since(7, 8)
    def test_keys_are_one_undo(self):
        write(os.path.join(self.ssh_dir, "id_new"), "-----BEGIN OPENSSH PRIVATE KEY-----\n")
        t = self.marked("*e", self.TEXT)
        self.pick(t, "Private keys")
        t.wait_for("id_new")
        t.send("\r", "Only offer the chosen keys?")
        t.send("y", "U undoes both")
        self.assertIn("Only offer these keys [*] yes", t.redraw())
        self.back(t, "Space mark")
        t.send("u", "Undid: Private keys on 3 hosts")
        t.send("s", "Nothing to save")

    @since(7, 8)
    def test_other_options(self):
        t = self.marked("*e", self.TEXT)
        self.pick(t, "LogLevel")
        self.assertIn("INFO on 1", t.redraw().replace("unset on 2, ", ""))
        self.pick(t, "( ) ERROR")
        t.wait_for("Set LogLevel to ERROR on 3 hosts")
        self.assertIn("> LogLevel ERROR", t.redraw())
        t.send("\r", "(*) ERROR")
        self.pick(t, "( ) DEBUG")
        t.wait_for("Set LogLevel to DEBUG on 3 hosts")
        self.assertEqual(self.saved(t).count("LogLevel DEBUG"), 3)


class DeleteTests(BulkCase):
    def test_several(self):
        t = self.marked("  d")
        t.wait_for("Delete 2 hosts?")
        t.wait_for("web1, web2")
        t.send("y", "Deleted 2 hosts: web1, web2. U brings them back.")
        self.assertNotIn("marked", t.redraw())
        t.send("u", "Undid: deleting 2 hosts")
        self.assertIn("2 marked", t.redraw())
        t.send("dy", "Deleted 2 hosts")
        self.assertEqual(self.saved(t), HOSTS[HOSTS.index("Host web3"):])

    def test_cancel(self):
        t = self.marked("  d")
        t.wait_for("Delete 2 hosts?")
        t.send("\x1b")
        # 2 marked is behind the dialog too, and an s right after Esc is Alt-s
        t.until(lambda: "Delete 2 hosts?" not in t.screen(), "the dialog stayed")
        self.assertIn("2 marked", t.redraw())
        t.send("s", "Nothing to save")

    def test_shared_block_keeps_the_rest(self):
        t = self.marked("jj  ")
        t.wait_for("2 marked")
        t.send("d", "The settings of db1 stay for db.")
        t.send("y", "Deleted 2 hosts")
        self.assertEqual(self.saved(t), HOSTS.replace("Host web3\n  HostName 10.0.0.3\n\n", "").replace("db1 db", "db"))

    def test_both_names_of_a_block(self):
        t = self.marked("/db\t*")
        t.wait_for("2 marked")
        t.send("d", "Delete 2 hosts?")
        t.send("y", "Deleted 2 hosts")
        self.assertNotIn("10.0.0.9", self.saved(t))

    def test_jump_hosts(self):
        text = HOSTS.replace("10.0.0.3\n", "10.0.0.3\n  ProxyJump web1\n").replace(
            "10.0.0.2\n", "10.0.0.2\n  ProxyJump web1\n")
        t = self.marked("  d", text)
        t.wait_for("web3 jumps through web1 and will stop working.")

    def test_hidden_ones_are_named(self):
        t = self.marked("  /web3\t d")
        t.wait_for("The filter hides 2 of them: web1, web2")

    def test_an_undone_delete_does_not_mix_into_new_marks(self):
        t = self.marked("  dy")
        t.wait_for("Deleted 2 hosts")
        self.pick(t, "web3", " ")
        t.wait_for("1 marked")
        t.send("u", "Undid")
        self.assertEqual(self.stars(t), ["web3"])


if __name__ == "__main__":
    unittest.main()
