"""What it says after an edit, and undo inside popups."""
from __future__ import annotations

import os
import unittest
from typing import Iterable

from helpers import Tui, since, write
from test_edit import EditCase

FORWARDS = "Host a\n  LocalForward 8080 localhost:80\n  LocalForward 9090 localhost:90\n  LocalForward 7070 localhost:70\n"
SWAP = "Host w*\n  User early\nHost web\n  Port 1\nHost *\n  User late\n  Compression yes\n"


class ListPopupTests(EditCase):
    def open(self, text: str = FORWARDS, row: str = "Local forwards") -> Tui:
        """In the popup of an option that can have several values."""
        t = self.edit("a", text)
        self.pick(t, row)
        t.wait_for("Esc done")
        return t

    def test_remove_and_undo(self):
        t = self.open()
        t.wait_for("Enter edit d remove u undo Esc done")
        self.pick(t, "9090", "d")
        t.wait_for("Removed 9090 localhost:90. u brings it back.")
        t.send("k")  # undo has to find the entry, not just stay put
        t.send("u", "Undid: Local forwards on a")
        t.wait_for("> 9090 localhost:90")
        self.assertNotIn("unsaved changes", t.redraw())

    def test_ctrl_z_brings_back_the_last_entry(self):
        t = self.open()
        self.pick(t, "7070", "d")
        t.wait_for("> Add...")
        t.send("\x1a", "> 7070 localhost:70")

    @since(7, 8)
    def test_values_on_one_line(self):
        t = self.open("Host a\n  SetEnv A=1 B=2\n", "Set variables")
        self.pick(t, "A=1", "d")
        t.wait_for("Removed A=1. u brings it back.")
        self.assertIn("> B=2", t.redraw())
        t.send("u", "> A=1")
        self.pick(t, "A=1")
        self.type(t, "A=3")
        t.wait_for("> A=3")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  SetEnv A=3 B=2\n")

    def test_undo_of_an_added_entry(self):
        t = self.open("Host a\n")
        t.send("\r")
        t.wait_for("Enter accept")
        self.type(t, "1080 h:1")
        t.wait_for("> Add...")
        t.send("u", "Undid: Local forwards on a")
        t.wait_for("now without 1080 h:1")
        self.assertIn("─┐", t.redraw())
        self.assertNotIn("│ 1080 h:1", t.screen())

    def test_undo_stops_where_the_form_opened(self):
        t = self.start("Host a\n")
        t.send("a", "New host")
        self.type(t, "new")
        t.wait_for("> Address")
        self.pick(t, "Local forwards")
        t.wait_for("Esc done")
        t.send("u", "Nothing to undo here, go back first.")
        t.wait_for("Esc done")

    def test_remove_on_add(self):
        t = self.open()
        self.pick(t, "Add...", "d")
        t.wait_for("Nothing to remove here.")

    def test_clearing_an_entry(self):
        t = self.open("Host a\n  SendEnv X\n  SendEnv Y\n", "Send variables")
        self.pick(t, "Y")
        t.wait_for("Enter accept")
        self.type(t, "")
        t.wait_for("Left as it was. d removes it.")
        t.wait_for("> Y")


class UnsetTests(EditCase):
    def unset(self, row: str, message: str, text: str, host: str = "web") -> Tui:
        """Press x on a row that has nothing to unset. message says why."""
        t = self.edit(host, text)
        self.pick(t, row, "x")
        t.wait_for(message)
        self.assertNotIn("unsaved changes", t.redraw())
        return t

    def test_from_defaults(self):
        self.unset("Compress traffic", "Not set here. It comes from Defaults. "
                   "Change it there, or set a different value here.", SWAP)

    def test_an_earlier_block_would_win(self):
        self.unset("User", "Not set here. It comes from Host w*. Change it there, a value here would be ignored.", SWAP)

    def test_top_of_file(self):
        self.unset("User", "Not set here. It comes from the top of the file. "
                   "Change it there, a value here would be ignored.", "User x\nHost web\n")

    def test_several_sources(self):
        self.unset("Private keys", "Not set here. It comes from the top of the file and Defaults. "
                   "Change it there, a value here would only add to it.",
                   "IdentityFile /1\nHost web\nHost *\n  IdentityFile /2\n")

    def test_alias(self):
        self.unset("Alias", "A host needs an alias. To delete the host, press d in the list.", SWAP)

    def test_already_unset(self):
        self.unset("Address", "Already unset.", SWAP)

    def test_defaults_that_do_not_exist_yet(self):
        t = self.start("Host a\n")
        t.send("g", "Esc back")
        self.pick(t, "Port", "x")
        t.wait_for("Already unset.")
        self.assertNotIn("unsaved", t.redraw())

    def test_add_an_option(self):
        self.unset("Add an option", "Nothing to unset here.", SWAP)

    def test_include(self):
        self.unset("Include", "Include lines are read-only in sshcfg. Change them in a text editor.", "Host web\n  Include /nope/x\n")

    def test_unset_in_a_picker(self):
        t = self.edit("web", SWAP)
        self.pick(t, "User")
        self.pick(t, "( ) (unset)")
        t.wait_for("Not set here. It comes from Host w*.")

    def test_one_of_two_lines(self):
        t = self.edit("a", "Host a\n  CertificateFile /1\n  CertificateFile /2\n")
        self.pick(t, "CertificateFile /1", "x")
        t.wait_for("Removed CertificateFile /1. u brings it back.")
        t.send("u", "> CertificateFile /1")


class FolderTests(EditCase):
    def test_a_folder_is_not_a_key(self):
        t = self.edit("a", "Host a\n  User x\n")
        self.pick(t, "Private keys")
        self.pick(t, "Enter a path")
        t.wait_for("Path to a private key")
        t.send("\r", "That's a folder")
        self.assertNotIn("[*]", t.redraw())


class KeyPickerTests(EditCase):
    def setUp(self):
        super().setUp()
        for name in ("id_a", "id_b", "id_c", "id_work"):
            write(os.path.join(self.ssh_dir, name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")

    def enter(self, names: Iterable[str], row: str, after: str = "") -> Tui:
        """Press Enter on a row of the key picker, for a host with these keys. after is more config."""
        t = self.edit("a", "Host a\n" + "".join(f"  IdentityFile ~/.ssh/{n}\n" for n in names) + after)
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        self.pick(t, row)
        return t

    def test_several_dropped(self):
        t = self.enter(["id_a", "id_b"], "[ ] id_work")
        t.wait_for("Now using only id_work, removed 2 others. u brings them back.")
        t.send("u", "Private keys id_a, id_b")

    def test_swapped(self):
        t = self.enter(["id_a"], "[ ] id_work")
        t.wait_for("Now using id_work instead of id_a. u switches back.")
        t.send("u", "Private keys id_a")

    def test_not_the_only_one_with_more_from_defaults(self):
        t = self.enter(["id_a", "id_b"], "[ ] id_work", "Host *\n  IdentityFile ~/.ssh/id_c\n")
        t.wait_for("Now using id_work, removed 2 others. u brings them back.")

    def test_back_to_one_of_the_old_ones(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/id_a\n  IdentityFile ~/.ssh/id_b\n")
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        # untick both, then settle on the first
        t.send(" j k\r", "Now using only id_a, removed id_b. u brings it back.")

    def test_ticked_by_hand_needs_no_message(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/id_a\n")
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        t.send(" j \r", "> Private keys id_b")
        self.assertNotIn("Now using", t.redraw())


class OtherTests(EditCase):
    def test_find_next_without_a_match(self):
        t = self.edit("web1")
        t.send("/zzz", "no match")
        t.send("\r", "n next")
        t.send("n", "Nothing matches zzz.")

    def test_option_with_a_row_of_its_own(self):
        t = self.edit("web1")
        self.pick(t, "Add an option")
        self.type(t, "port")
        t.wait_for("Port has its own row, this one. Enter changes it.")
        t.wait_for("> Port")

    def test_new_option_without_a_value(self):
        t = self.edit("web1")
        self.pick(t, "Add an option")
        self.type(t, "Ciphers")
        t.wait_for("Which encryption to use")
        self.type(t, "")
        t.wait_for("Ciphers needs a value. Nothing added.")

    def test_clearing_an_option_line(self):
        t = self.edit("a", "Host a\n  Ciphers aes128-ctr\n")
        self.pick(t, "Ciphers")
        t.wait_for("Enter accept")
        self.type(t, "")
        t.wait_for("Left as it was. x removes it.")
        self.assertIn("> Ciphers aes128-ctr", t.redraw())
        self.assertNotIn("ssh doesn't accept this", t.screen())

    def test_read_only_form_refuses_every_edit_key(self):
        t = self.start("Host a\nMatch user git\n  Port 1\n")
        self.pick(t, "Match user git", "e")
        t.wait_for("Read-only: sshcfg doesn't change Match blocks. v shows what ssh does with it.")
        for key in ("\x1a", "s"):
            t.send("j")
            self.assertNotIn("This is a Match block", t.redraw())
            t.send(key, "This is a Match block, and sshcfg doesn't change those.")


if __name__ == "__main__":
    unittest.main()
