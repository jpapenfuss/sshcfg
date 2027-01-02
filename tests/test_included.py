"""Editing hosts in included files, from the host list to the save."""
from __future__ import annotations

import os
import shutil
import signal
import tempfile
import unittest
from unittest import mock

from helpers import Tui, doc, load, write
from test_edit import EditCase
from test_rejected import AppCase
from test_saving import no_root, read

m = load()
ESC = "\x1b"
WORK = "# by hand\nHost db1\n  User admin\n\nHost db2\n  Port 1\n"
SAME = "Host gh github\n  HostName github.com\n"


class IncludedCase(EditCase):
    def both(self, work: str = WORK, rest: str = "Host a\n  Port 5\n", mode: int = 0o600) -> Tui:
        """sshcfg with a config that includes ~/work."""
        self.work = write(os.path.join(self.home, "work"), work, mode)
        self.full = f"Include {self.work}\n\n{rest}"
        return self.start(self.full)

    def change(self, t: Tui, host: str, row: str, value: str) -> None:
        """Set an option of a host, and go back to the list."""
        self.pick(t, host, "e")
        t.wait_for(f"> {host}")
        self.pick(t, row, "\r")
        t.wait_for("Enter accept")
        self.type(t, value)
        t.wait_for(f"{row} {value}")
        t.send(ESC, "Enter connect")

    def ours(self) -> list[str]:
        """What sshcfg left next to the included file, backups aside."""
        return [n for n in os.listdir(self.home) if n.startswith(".work.sshcfg")]


class SaveTests(IncludedCase):
    def test_edit_and_save_only_that_file(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        t.wait_for("unsaved changes")
        self.assertEqual(read(self.work), WORK)
        t.send("s", "Save these changes?")
        t.wait_for("~/work")
        t.send("y", "Saved. Backup: ~/.work.bak-")
        self.assertEqual(read(self.work), WORK.replace("Port 1", "Port 22"))
        self.assertEqual(self.text(), self.full)
        self.assertNotIn("unsaved", t.redraw())
        t.send("q")
        self.assertEqual(t.wait_exit(), 0)
        self.assertEqual(self.ours(), [])

    def test_link_that_goes_elsewhere(self):
        a, b = (write(os.path.join(self.home, n, "work"), WORK) for n in "ab")
        link = os.path.join(self.home, "work")
        os.symlink(a, link)
        t = self.start(f"Include {link}\n\nHost a\n  Port 5\n")
        self.change(t, "db2", "Port", "22")
        os.unlink(link)
        os.symlink(b, link)
        self.change(t, "db1", "Port", "23")
        t.send("s", "~/b/work")
        t.send("y", "Saved.")
        self.assertEqual(read(a), WORK)
        self.assertIn("Port 22", read(b))
        self.assertIn("Port 23", read(b))

    def test_both_files_at_once(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        self.change(t, "a", "Port", "6")
        t.send("s", "Save these changes to 2 files?")
        t.wait_for("+ Port 22")
        t.send("y", "Saved 2 files, with a backup next to each.")
        self.assertEqual((read(self.work), self.text()),
                         (WORK.replace("Port 1", "Port 22"), self.full.replace("Port 5", "Port 6")))
        self.assertFalse([n for n in os.listdir(os.path.dirname(self.config)) if "journal" in n])

    def test_deleted_and_saved_again(self):
        t = self.both()
        self.pick(t, "db1", "\r")
        t.wait_for("used just now")
        self.change(t, "db2", "Port", "22")
        self.change(t, "a", "Port", "6")
        os.unlink(self.work)
        t.send("j", "Something deleted")
        t.send("s", "is gone")
        t.send("o", "Save these changes to 2 files?")
        t.send("y", "Saved 2 files. Backup: ~/.ssh/.config.bak-")  # nothing to back up for the other one
        screen = t.redraw()
        self.assertIn("db1", screen)
        self.assertIn("db2", screen)
        self.assertIn('"db1"', read(os.path.join(self.home, "state", "sshcfg", "state.json")))

    def test_somebody_else_made_the_same_edit(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        self.change(t, "a", "Port", "6")
        write(self.work, WORK.replace("Port 1", "Port 22"))
        t.send("j", "has your edits in it now")
        self.assertNotIn("Save these", t.redraw())
        self.assertIn("unsaved changes", t.redraw())  # the other file's
        t.send("sy", "Saved. Backup: ~/.ssh/")

    def test_undo_goes_to_the_right_file(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        self.change(t, "a", "Port", "6")
        t.send("h", "Not saved yet")
        t.wait_for("Port on db2")
        t.send(ESC, "Enter connect")
        t.send("u", "Undid: Port on a, now 5")
        t.wait_for("unsaved changes")
        t.send("u", "Undid: Port on db2, now 1")
        self.assertNotIn("unsaved", t.redraw())
        t.send("\x12", "Redid: Port on db2, now 22")
        t.send("sy", "Saved. Backup")
        self.assertEqual((read(self.work), self.text()), (WORK.replace("Port 1", "Port 22"), self.full))
        t.send("u", "Undid: Port on db2, now 1")  # past the save
        t.send("sy", "Saved. Backup")
        self.assertEqual(read(self.work), WORK)

    def test_rename_and_note(self):
        t = self.both()
        self.pick(t, "db1", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "main-db")
        t.wait_for("~/work > main-db")
        t.send(ESC, "Enter connect")
        t.wait_for("> main-db")  # still selected
        t.send("sy", "Saved. Backup")
        self.assertEqual(read(self.work), WORK.replace("db1", "main-db"))

    def test_rename_keeps_the_address_it_had(self):
        t = self.both("Host db.example.com\n  Port 1\n")
        self.pick(t, "db.example.com", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "db")
        t.wait_for("Keep connecting to db.example.com?")
        t.send("y", "db still connects to db.example.com.")
        t.send(ESC, "Enter connect")
        t.send("sy", "Saved. Backup")
        self.assertEqual(read(self.work), "Host db\n  Port 1\n  HostName db.example.com\n")

    def test_name_thats_taken_in_the_config(self):
        t = self.both()
        self.pick(t, "db1", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "a")
        t.wait_for("a is already in ~/.ssh/config")

    def test_v_sees_the_edit(self):
        t = self.both()
        self.change(t, "db2", "Port", "4242")
        t.send("v", "db2, what ssh will do")
        t.wait_for("With your unsaved changes")
        t.wait_for("4242")
        t.wait_for("from ~/work, line 6")

    def test_ssh_rejects_it(self):
        t = self.both()
        self.pick(t, "db2", "e")
        self.pick(t, "Address", "\r")
        t.wait_for("Enter accept")
        self.type(t, "%z.example.com")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "1 error, can't save")
        t.send(ESC, "Enter connect")
        t.send("s", "Can't save: ssh rejects")
        t.send("u", "Undid: Address on db2")
        self.assertNotIn("error", t.redraw())

    def test_defaults_there(self):
        t = self.both(WORK + "\nHost *\n  Compression yes\n")
        self.pick(t, "a", "e")
        self.pick(t, "Compress traffic", "l")
        t.wait_for("~/work > Defaults")
        t.send(" ", "[ ] no")
        t.send(ESC, "[-] no, from Defaults in ~/work")
        t.send(ESC, "Enter connect")
        t.send("sy", "Saved. Backup")
        self.assertIn("Compression no", read(self.work))


class CommandTests(IncludedCase):
    def saved(self, t: Tui, files: int = 1) -> str:
        """Save, and give back what's in the included file."""
        t.send("s", "Save these changes?" if files == 1 else f"Save these changes to {files} files?")
        t.send("y", "Saved")
        return read(self.work)

    def test_delete_and_undo(self):
        t = self.both()
        self.pick(t, "db1", "d")
        t.wait_for("Delete db1?")
        t.send("y", "Deleted db1. u brings it back.")
        self.assertNotIn("admin", t.redraw())
        t.send("u", "> db1")
        t.send("\x12", "Redid: deleting db1")
        self.assertEqual(self.saved(t), "Host db2\n  Port 1\n")
        self.assertEqual(self.text(), self.full)

    def test_new_host_goes_in_the_highlighted_file(self):
        t = self.both()
        self.pick(t, "db2", "a")
        t.wait_for("New host in ~/work")
        self.type(t, "db3")
        t.wait_for("> db3")
        t.send(ESC, "Enter connect")
        t.send("s", "Save these changes?")
        t.send("y", "Saved.")
        self.assertEqual(read(self.work), WORK + "\nHost db3\n")
        self.assertEqual(self.text(), self.full)
        self.pick(t, "a", "a")
        t.wait_for("New host: alias")

    def test_new_host_stays_out_of_generated_files(self):
        t = self.both("# Generated by ansible, do not edit\n" + WORK)
        self.pick(t, "db2", "a")
        t.wait_for("New host: alias")

    def test_copy_stays_in_the_file(self):
        t = self.both()
        self.pick(t, "db2", "c")
        t.wait_for("Copy db2: new alias")
        self.type(t, "db3")
        t.wait_for("~/work > db3")
        t.send(ESC, "> db3")
        self.assertEqual(self.saved(t), WORK + "\nHost db3\n  Port 1\n")

    def test_marks(self):
        t = self.both()
        self.pick(t, "db1", " ")
        t.send(" ", "2 marked")
        t.send("e", "~/work > 2 marked hosts")
        self.pick(t, "Compress traffic", " ")
        t.wait_for("[*] yes")
        t.send(ESC, "Enter connect")
        t.send("d", "Delete 2 hosts?")
        t.send("n", "2 marked")
        self.assertEqual(self.saved(t).count("Compression yes"), 2)

    def test_marks_in_two_files(self):
        t = self.both()
        t.send("*", "Marked 3 hosts")
        for key in "edrm":
            t.send(key, "The marked hosts are in 2 files, ~/.ssh/config, ~/work.")
            t.redraw()

    def test_share_in_the_file(self):
        t = self.both("Host db1\n  User admin\n\nHost db2\n  User admin\n", "Host *\n  Port 5\n")
        self.pick(t, "db1", " ")
        t.send(" ", "2 marked")
        t.send("r", "The same on all of them")
        t.send("\r", "Share with")
        self.pick(t, "( ) Only db1, db2")
        t.wait_for("Share User?")
        t.wait_for("ssh agrees")
        t.send("y", "Shared User.")
        t.wait_for("Shared settings in ~/work")
        text = self.saved(t)
        self.assertEqual(text.count("User admin"), 1)
        self.assertIn("Host db1 db2\n  User admin\n", text)
        t.send(ESC, "Unmarked 2 hosts")
        self.pick(t, "db1 db2", "r")
        t.send("\r", "2 hosts use it")
        t.send("\r", "ssh agrees")
        t.send("y", "u brings it back")
        self.assertEqual(self.saved(t).count("User admin"), 2)

    def test_copy_of_one_left_out_over_there(self):
        t = self.both("Host * !hop\n  ProxyJump hop\n", "Host hop\n  HostName h\n")
        self.pick(t, "hop", "c")
        t.wait_for("new alias")
        self.type(t, "hop2")
        t.wait_for("> Address")
        t.send(ESC, "Enter connect")
        t.send("s", "Save these changes to 2 files?")
        t.send("y", "Saved 2 files")
        self.assertIn("Host * !hop !hop2\n", read(self.work))

    def test_rename_follows_jumps_in_the_other_file(self):
        t = self.both(rest="Host a\n  ProxyJump db1\n")
        self.pick(t, "db1", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "hop")
        t.wait_for("a jumps through db1. Point it to hop too?")
        t.send("y", "Renamed db1 to hop and updated 1 host.")
        t.send(ESC, "Enter connect")
        t.send("h", "~/.ssh/config")  # both files in one step
        t.wait_for("+ ProxyJump hop")
        t.send(ESC, "Enter connect")
        self.assertEqual(self.saved(t, 2), WORK.replace("db1", "hop"))
        self.assertEqual(self.text(), self.full.replace("db1", "hop"))
        t.send("u", "Undid: renaming db1")
        self.assertEqual(self.saved(t, 2), WORK)
        self.assertEqual(self.text(), self.full)
        t.send("\x12", "Redid: renaming db1")
        self.saved(t, 2)
        self.assertEqual(self.text(), self.full.replace("db1", "hop"))

    def test_rename_in_the_config_follows_into_the_file(self):
        t = self.both(WORK + "  ProxyJump a\n")
        self.pick(t, "a", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "b")
        t.wait_for("db2 jumps through a. Point it to b too?")
        t.send("y", "Renamed a to b and updated 1 host.")
        t.send(ESC, "Enter connect")
        self.assertEqual(self.saved(t, 2), WORK + "  ProxyJump b\n")

    def test_delete_warns_about_jumps_from_the_other_file(self):
        t = self.both(rest="Host a\n  ProxyJump db1\n")
        self.pick(t, "db1", "d")
        t.wait_for("a jumps through it and will stop working.")
        t.send("n", "Enter connect")
        t.send(" j ", "2 marked")
        t.send("d", "a jumps through db1 and will stop working.")

    def test_delete_is_quiet_while_the_jump_host_stays(self):
        far = "Host far\n  ProxyJump web1\n"
        t = self.both(far, "Host web1 web*\n  Port 5\n")  # web* still covers it
        self.pick(t, "web1", "d")
        t.wait_for("Its settings stay for: web*")
        self.assertNotIn("stop working", t.redraw())
        t.close()
        t = self.both(far, "Host web1\n  Port 5\n\nHost web1\n  User me\n")  # so does the other block
        self.pick(t, "web1", "d")
        t.wait_for("Delete web1?")
        self.assertNotIn("stop working", t.redraw())

    def test_move_within_the_file(self):
        t = self.both()
        self.pick(t, "db2", "m")
        t.wait_for("~/work > Move db2")
        t.send("k\r", "Moved db2.")
        self.assertLess(self.saved(t).index("Host db2"), read(self.work).index("Host db1"))

    # Host gh github here and in the other file: the list has both names as hosts in both, so nothing is shared

    def test_copy_of_a_name_both_files_have_on_one_line(self):
        t = self.both(SAME, SAME)
        self.pick(t, "gh ", "c")
        t.wait_for("Copy gh: new alias")
        self.type(t, "gh2")
        t.wait_for("> gh2")
        t.send(ESC, "Enter connect")
        self.assertEqual(self.saved(t), SAME)
        self.assertEqual(self.text(), self.full + "\nHost gh2\n  HostName github.com\n")

    def test_rename_of_a_name_both_files_have_on_one_line(self):
        t = self.both(SAME, SAME)
        self.pick(t, "gh ", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "hub github")
        t.wait_for("> hub github")
        t.send(ESC, "Enter connect")
        self.assertEqual(self.saved(t), SAME)
        self.assertEqual(self.text(), self.full.replace("gh ", "hub "))

    def test_delete_one_block_of_a_host_with_two(self):
        rest = "Host gh x\n  User u\n\nHost j\n  ProxyJump x\n"
        t = self.both(SAME, "Host x\n  Port 1\n\n" + rest)
        self.pick(t, "x ", "d")
        t.wait_for("Delete x?")
        self.assertNotIn("stop working", t.redraw())  # Host gh x still has it
        t.send("y", "Deleted x.")
        self.assertEqual(self.saved(t), SAME)
        self.assertEqual(self.text(), f"Include {self.work}\n\n{rest}")

    def test_delete_marked_block_of_a_host_with_two(self):
        rest = "Host gh x\n  User u\n\nHost j\n  ProxyJump x\n"
        t = self.both(SAME, "Host x\n  Port 1\n\nHost y\n\n" + rest)
        self.pick(t, "x ", " ")
        self.pick(t, "y ", " ")
        t.wait_for("2 marked")
        t.send("d", "Delete 2 hosts?")
        self.assertNotIn("stop working", t.redraw())
        t.send("y", "Deleted 2 hosts: x, y. u brings them back. There's another x on line 3.")
        self.assertEqual(self.saved(t), SAME)
        self.assertEqual(self.text(), f"Include {self.work}\n\n{rest}")

    def test_move_below_names_both_files_have_on_one_line(self):
        t = self.both(SAME, "#### GIT ####\n" + SAME + "\n#### LAB ####\nHost other\n")
        self.pick(t, "other", "m")
        t.send("g", "Move to a group")
        self.pick(t, "( ) GIT", "\r")
        t.send("\r", "Moved other")
        text = self.saved(t, 1)
        self.assertEqual(text, SAME)
        self.assertLess(self.text().index("github.com"), self.text().index("Host other"))
        self.assertLess(self.text().index("Host other"), self.text().index("LAB"))


class MoveFileTests(IncludedCase):
    """m past the end of a file, or f, takes a host into another one."""

    def test_down_into_the_next_file_and_back(self):
        t = self.both()
        self.pick(t, "a", "m")
        t.wait_for("Down goes on in ~/work")
        t.send("j", "~/work > Move a")
        t.wait_for("From ~/.ssh/config to ~/work")
        t.send("k", "~/.ssh/config > Move a")
        t.send("jjj\r", "Moved a to ~/work. u puts it back")
        self.assertIn("> a ", t.redraw())
        self.assertEqual((read(self.work), self.text()), (WORK, self.full))
        t.send("h", "~/.ssh/config")
        t.wait_for("~/work")
        t.send(ESC, "Enter connect")
        t.send("s", "Save these changes to 2 files?")
        t.send("y", "Saved 2 files")
        self.assertEqual(self.text(), f"Include {self.work}\n")
        self.assertEqual(read(self.work), WORK + "\nHost a\n  Port 5\n")
        t.send("u", "Undid: moving a to ~/work")
        self.assertIn("> a ", t.redraw())
        t.send("\x12", "Redid: moving a to ~/work")
        self.assertIn("> a ", t.redraw())
        t.send("u", "Undid")
        t.send("sy", "Saved 2 files")
        self.assertEqual((read(self.work), self.text()), (WORK, self.full))

    def test_up_into_the_config(self):
        t = self.both()
        self.pick(t, "db1", "m")
        t.wait_for("~/work > Move db1")
        t.send("k", "~/.ssh/config > Move db1")
        t.send("\r", "Moved db1 to ~/.ssh/config")
        t.send("sy", "Saved 2 files")
        self.assertEqual(self.text(), self.full + "\n# by hand\nHost db1\n  User admin\n")
        self.assertEqual(read(self.work), "Host db2\n  Port 1\n")

    def test_only_the_arrows_leave_the_file(self):
        t = self.both("Host only\n  Port 1\n")  # one place in each file, so every step is 1
        self.pick(t, "only", "m")
        t.wait_for("~/work > Move only")
        for key in ("\x1b[H", "\x1b[5~", "\x15", "\x02"):  # Home, PgUp, Ctrl-U, Ctrl-B
            t.send(key)
            t.settle()
            self.assertIn("~/work > Move only", t.redraw(), repr(key))
        t.send(ESC, "Enter connect")
        self.pick(t, "a", "m")
        t.wait_for("~/.ssh/config > Move a")
        for key in ("\x1b[F", "\x1b[6~", "\x04", "\x06"):
            t.send(key)
            t.settle()
            self.assertIn("~/.ssh/config > Move a", t.redraw(), repr(key))
        t.send("j", "~/work > Move a")

    def test_pick_the_file(self):
        t = self.both()
        self.pick(t, "a", "mf")
        t.wait_for("Move to a file")
        self.pick(t, "( ) ~/work", "\r")
        t.wait_for("~/work > Move a")
        t.send(ESC, "Enter connect")
        self.assertNotIn("unsaved", t.redraw())

    def test_says_what_changes(self):
        t = self.both(rest="Host *\n  User me\n\nHost a\n  User root\n")
        self.pick(t, "a", "mj")
        t.wait_for("a: User root, was me")  # the Include is at the top, so now it wins
        t.send("\r", "This changes what ssh does")
        t.send("n", "~/work > Move a")
        t.send("\ry", "Moved a to ~/work")

    def test_marked_ones(self):
        t = self.both()
        self.pick(t, "db1", " ")
        t.send(" ", "2 marked")
        t.send("mk", "~/.ssh/config > Move 2 hosts")
        t.send("\r", "Moved 2 hosts to ~/.ssh/config")
        self.assertIn("2 marked", t.redraw())
        t.send("sy", "Saved 2 files")
        self.assertTrue(self.text().endswith("Host db2\n  Port 1\n"))
        self.assertNotIn("Host", read(self.work))

    def test_into_a_new_group(self):
        t = self.both()
        self.pick(t, "a", "mj")
        t.wait_for("~/work > Move a")
        t.send("g", "Enter accept")
        t.send("prod\r", "~/work > Move a")
        t.send("\r", "Moved a to prod in ~/work")
        t.send("sy", "Saved 2 files")
        self.assertEqual(read(self.work), WORK + "\n#### prod ####\nHost a\n  Port 5\n")

    def test_line_endings_of_that_file(self):
        t = self.both(WORK.replace("\n", "\r\n"))
        self.pick(t, "a", "mj")
        t.wait_for("~/work > Move a")
        t.send("\r", "Moved a to ~/work")
        self.assertIn("> a ", t.redraw())
        t.send("sy", "Saved 2 files")
        with open(self.work, "rb") as f:
            self.assertNotIn(b"\n", f.read().replace(b"\r\n", b""))

    def test_marks_with_other_line_endings(self):
        """The hosts get new Host lines there, and their old ones back with undo."""
        t = self.both(WORK.replace("\n", "\r\n"), "Host a\n  Port 5\n\nHost b\n  Port 6\n")
        self.pick(t, "a", "  ")
        t.wait_for("2 marked")
        t.send("mj", "~/work > Move 2 hosts")
        t.send("\r", "Moved 2 hosts to ~/work")
        for key, says in (("", "Moved"), ("u", "Undid"), ("\x12", "Redid"), ("u", "Undid")):
            with self.subTest(says):
                if key:
                    t.send(key, says)
                t.send("d", "Delete 2 hosts?")
                t.send("n", "q quit")

    @no_root
    def test_skips_a_read_only_file(self):
        t = self.both(mode=0o400)
        self.pick(t, "a", "m")
        t.wait_for("Move a")
        self.assertNotIn("Down goes on", t.redraw())
        t.send("jj", "~/.ssh/config > Move a")
        t.send("f", "no other file")

    def test_include_stays_where_it_is(self):
        self.work = write(os.path.join(self.home, "work"), WORK)
        t = self.start(f"Host a\n\nHost *\n  Include {self.work}\n")
        self.pick(t, "Defaults", "m")
        t.wait_for("> Move")
        t.send("f", "Has an Include in it, so it stays in this file.")

    def test_generated_file_asks(self):
        t = self.both("# Generated by box, do not edit\nHost db1\n  Port 1\n")
        self.pick(t, "a", "mj")
        t.wait_for("~/work > Move a")
        t.send("\r", "another program writes this file")
        t.send("n", "~/work > Move a")
        t.send("\ry", "Moved a to ~/work")


class ProblemTests(IncludedCase):
    def test_fix_there(self):
        t = self.both("Host db1\n  User a\n  User b\n")
        t.wait_for("1 problem. Press p")
        t.send("p", "db1, line 3 of ~/work")
        t.send("f", "Removed the ignored line. u undoes it.")
        t.wait_for("No problems found.")
        t.send(ESC, "Enter connect")
        t.send("sy", "Saved. Backup")
        self.assertEqual(read(self.work), "Host db1\n  User a\n")

    def test_go_there(self):
        t = self.both("Host db1\n  User a\n  User b\n")
        t.send("p", "db1, line 3 of ~/work")
        t.send("\r", "~/work > db1")
        t.send(ESC, "> Problems")
        t.send(ESC, "Enter connect")
        self.assertEqual(self.ours(), [])

    def test_line_in_another_file_wins(self):
        t = self.both("Host a\n  Port 1\n")
        t.send("p", "Port 5 is ignored")
        t.wait_for("a in ~/work already sets Port 1 on line 2.")
        t.send("\r", "~/.ssh/config > a")

    @no_root
    def test_not_in_a_read_only_file(self):
        t = self.both("Host db1\n  User a\n  User b\n", mode=0o400)
        t.send("p", "No problems found.")

    def test_generated_file_only_if_broken(self):
        twins = "Host x\n  HostName h\n\nHost y\n  HostName h\n"
        t = self.both("# Generated by box, do not edit\n" + twins)
        t.send("p", "No problems found.")
        t = self.both(twins)
        t.send("p", "have exactly the same settings")


class BackupTests(IncludedCase):
    def saved_twice(self) -> Tui:
        """A backup next to each file."""
        t = self.both()
        self.change(t, "db2", "Port", "22")
        self.change(t, "a", "Port", "6")
        t.send("s", "to 2 files?")
        t.send("y", "Saved 2 files")
        return t

    def test_restore(self):
        t = self.saved_twice()
        t.send("b", "Backups of which file?")
        self.pick(t, "( ) ~/work", "\r")
        t.wait_for("~/work > backups")
        t.wait_for("Each one is ~/work as it was")
        t.send("\r", "Go back to")
        t.wait_for("Port 1")
        t.send("y", "Restored")
        t.send("sy", "Saved. Backup: ~/.work.bak-")
        self.assertEqual(read(self.work), WORK)
        self.assertIn("Port 6", self.text())

    def test_one_host(self):
        t = self.saved_twice()
        self.pick(t, "db2", "b")
        t.send("\r", "~/work > backups")
        t.send("h", "Bring back which host?")
        t.send("\r", "Bring back db2?")
        t.send("y", "db2 is back.")
        self.assertIn("> db2", t.redraw())
        t.send("sy", "Saved. Backup")
        self.assertEqual(read(self.work), WORK)

    def test_one_host_with_names_both_files_have_on_one_line(self):
        t = self.both(SAME, SAME + "\nHost a\n")
        self.pick(t, "gh ", " ")
        t.send(" ", "2 marked")
        t.send("d", "Delete 2 hosts?")
        t.send("y", "Deleted 2 hosts")
        t.send("sy", "Saved. Backup")
        self.assertEqual(self.text(), f"Include {self.work}\n\nHost a\n")
        self.pick(t, "a", "b")
        t.send("h", "Bring back which host?")
        t.wait_for("different now")  # the other file still has them
        t.send("\r", "Bring back gh github?")
        t.send("y", "gh github is back.")
        t.send("sy", "Saved. Backup")
        self.assertEqual((self.text(), read(self.work)), (self.full, SAME))

    def test_only_one_file_has_some(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        t.send("sy", "Saved. Backup")
        t.send("b", "~/work > backups")
        t.send(ESC, "Enter connect")

    def test_none(self):
        t = self.both()
        t.send("b", "No backups yet.")


class DiedTests(IncludedCase):
    def test_both_files_come_back_together(self):
        t = self.both()
        self.pick(t, "a", "mj")
        t.wait_for("~/work > Move a")
        t.send("\r", "Moved a to ~/work")
        os.kill(t.pid, signal.SIGKILL)
        t.close()
        self.assertEqual(len(self.ours()), 3)  # with its base and the lock
        for answer in "nc":
            t = self.start(None, "Unsaved edits from")
            t.wait_for("~/work: ")
            t.send("v", "+Host a")
            t.wait_for("-Host a")
            if answer == "n":
                t.send("b", "n not now")
            t.send(answer, "Kept them" if answer == "n" else "Your unsaved edits are back.")
            if answer == "n":
                t.send("q")
                self.assertEqual(t.wait_exit(), 0)
        t.send("u", "Undid: bringing back")
        self.assertNotIn("unsaved changes", t.redraw())
        t.send("\x12", "Redid")
        t.send("sy", "Saved 2 files")
        self.assertEqual(self.text(), f"Include {self.work}\n")
        self.assertIn("Host a", read(self.work))
        t.send("q")
        self.assertEqual((t.wait_exit(), self.ours()), (0, []))

    def test_only_the_included_file(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        os.kill(t.pid, signal.SIGHUP)
        t.wait_exit()
        self.assertEqual(len(self.ours()), 2)  # with its base
        t = self.start(None, "Unsaved edits from")
        t.send("t", "Throw them away?")
        t.send("t", "Threw the old edits away.")
        self.assertEqual((read(self.work), self.ours()), (WORK, []))

    def test_changed_since(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        os.kill(t.pid, signal.SIGHUP)
        t.wait_exit()
        write(self.work, WORK.replace("admin", "root"))
        t = self.start(None, "~/work has changed since, and that stays.")
        t.send("c", "Your unsaved edits are back.")
        t.send("sy", "Saved. Backup")
        self.assertEqual(read(self.work), WORK.replace("admin", "root").replace("Port 1", "Port 22"))

    def test_old_folders_go(self):
        old, new = m.scratch_dir(), m.scratch_dir()
        theirs = os.path.join(tempfile.gettempdir(), "sshcfg-worktree")
        write(theirs + "/x", "", 0o600)
        os.chmod(theirs, 0o700)
        for path in (old, new, theirs):
            self.addCleanup(shutil.rmtree, path, True)
        for path in (old, theirs):
            os.utime(path, (1, 1))
        m.sweep_temp()
        self.assertEqual([os.path.exists(p) for p in (old, new, theirs)], [False, True, True])

    def test_old_folders_go_from_tmp_too(self):
        """Tests and the look at a failed connection use /tmp if the temp folder's name isn't safe in a shell command."""
        looked = []

        def listed(path: str) -> list[str]:
            looked.append(path)
            return []
        for where, want in (("/x/tmp with space", ["/x/tmp with space", "/tmp"]), ("/x/\u00e9", ["/x/\u00e9", "/tmp"]),
                            ("/var/x.y+z-1", ["/var/x.y+z-1"]), ("/tmp", ["/tmp"])):
            del looked[:]
            with mock.patch.object(tempfile, "tempdir", where), mock.patch.object(m.os, "listdir", listed):
                m.sweep_temp()
            self.assertEqual(looked, want)

    @no_root
    def test_part_of_it_is_read_only_now(self):
        t = self.both()
        self.pick(t, "a", "mj")
        t.wait_for("~/work > Move a")
        t.send("\r", "Moved a to ~/work")
        os.kill(t.pid, signal.SIGKILL)
        t.close()
        os.chmod(self.work, 0o400)
        t = self.start(None, "Unsaved edits from")
        t.wait_for("There are more in ~/work")


class OutsideTests(IncludedCase):
    def test_without_edits_the_list_follows(self):
        t = self.both()
        write(self.work, "Host fresh\n")
        t.send("j", "fresh")
        self.assertNotIn("db1", t.redraw())

    def test_keep_both(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        self.change(t, "a", "Port", "6")
        write(self.work, WORK.replace("admin", "root"))
        t.send("j", "~/work changed on disk")
        t.send("k", "Both are in now.")
        t.send("u", "Undid: your unsaved edits")
        self.assertNotIn("unsaved changes", t.redraw())
        t.send("\x12", "Redid: your unsaved edits")
        t.send("sy", "Saved 2 files")
        self.assertEqual(read(self.work), WORK.replace("admin", "root").replace("Port 1", "Port 22"))
        self.assertEqual(self.text(), self.full.replace("Port 5", "Port 6"))

    def test_same_host(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        write(self.work, WORK.replace("Port 1", "Port 7"))
        t.send("j", "Can't be combined with your unsaved edits")
        t.send("c", "changed on disk")
        t.send("s", "~/work changed on disk")
        t.send("o", "- Port 7")

    def test_a_form_doesnt_say_it_again(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        write(self.work, WORK.replace("Port 1", "Port 7"))
        t.send("j", "Can't be combined with your unsaved edits")
        t.send("c", "changed on disk")
        t.send("e", "Esc back")
        t.send("j")
        self.assertNotIn("since you opened it", t.redraw())

    def test_load_it(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        t.send("sy", "Saved. Backup")
        self.change(t, "a", "Port", "6")
        write(self.work, "Host fresh\n")
        t.send("j", "You have no unsaved edits in it")
        t.send("l", "Loaded the new version.")
        t.wait_for("fresh")
        t.send("u", "Undid: your unsaved edits")
        self.assertNotIn("unsaved changes", t.redraw())
        self.assertEqual(read(self.work), "Host fresh\n")

    def test_in_a_form(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        t.send("e", "~/work > db2")
        write(self.work, WORK + "# theirs\n")
        t.send("j", "~/work changed on disk since you opened it.")


    def test_key_was_for_a_host_thats_gone(self):
        t = self.both()
        self.pick(t, "db1", "")
        write(self.work, WORK.replace("db1", "prod"))
        t.send("\r", "changed on disk, so that key did nothing.")
        self.assertEqual(t.connects(), [])
        write(self.work, WORK.replace("Port 1", "Port 2"))
        self.pick(t, "db2", "")
        write(self.work, WORK.replace("Port 1", "Port 3"))
        t.send("\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- db2"], "no connect")

    def test_deleted_file_comes_back(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        t.send("sy", "Saved. Backup")
        os.unlink(self.work)
        t.send("j", "Something deleted ~/work. s in the list creates it again.")
        t.send("s", "~/work is gone")
        t.send("o", "Save these changes?")
        t.send("y", "Saved.")
        self.assertEqual(read(self.work), WORK.replace("Port 1", "Port 22"))

    def test_other_file_changes_while_moving(self):
        t = self.both()
        self.pick(t, "a", "mj")
        t.wait_for("~/work > Move a")
        write(self.work, WORK + "Host new\n")
        t.send("\r", "just changed on disk")
        t.wait_for("Enter connect")
        t.send("mj", "~/work > Move a")
        t.send("\r", "Moved a to ~/work")

    def test_new_file_while_moving(self):
        write(self.home + "/d/one", "Host db1\n")
        t = self.start(f"Include {self.home}/d/*\nHost a\n")
        write(self.home + "/d/two", "Host db2\n")
        self.pick(t, "a", "mj")
        t.wait_for("~/d/one > Move a")
        t.send("\r", "Moved a to ~/d/one")


class LiveTests(IncludedCase):
    """What runs ssh for real, or remembers that it did."""

    def test_test_uses_the_edits(self):
        self.work = write(os.path.join(self.home, "work"), WORK)
        t = self.start(f"Include {self.work}\nHost a\n", TMPDIR=self.home,
                       FAKE_DO='ssh -G "$@" | grep "^port" > "$HOME/port"')
        self.change(t, "db2", "Port", "22")
        self.pick(t, "db2", "t")
        t.wait_for("With your unsaved changes.")
        t.until(lambda: os.path.exists(self.home + "/port") and read(self.home + "/port"), "the test to run")
        self.assertEqual(read(self.home + "/port"), "port 22\n")

    def test_new_host_there_has_to_be_saved_first(self):
        t = self.both()
        self.pick(t, "db2", "c")
        t.wait_for("new alias")
        self.type(t, "db3")
        t.wait_for("~/work > db3")
        t.send(ESC, "> db3")
        t.send("y", "db3 isn't in there yet.")

    def test_history_follows_a_rename(self):
        t = self.both()
        self.pick(t, "db1", "\r")
        t.wait_for("used just now")
        self.pick(t, "db1", "e")
        self.pick(t, "Alias", "\r")
        t.wait_for("Enter accept")
        self.type(t, "main-db")
        t.send(ESC, "Enter connect")
        t.send("sy", "Saved. Backup")
        with open(os.path.join(self.home, "state", "sshcfg", "state.json")) as f:
            said = f.read()
        self.assertIn("main-db", said)
        self.assertNotIn('"db1"', said)  # the quotes matter, a random folder name can have db1 in it


class GuardTests(IncludedCase):
    @no_root
    def test_unwritable(self):
        t = self.both(mode=0o400)
        self.pick(t, "db1", "e")
        t.wait_for("Read-only, from ~/work: you can't write there.")

    def test_generated_file_asks_once(self):
        t = self.both("# Generated by box, do not edit\nHost db1\n  Port 1\n")
        self.pick(t, "db1", "e")
        t.wait_for("another program writes this file")
        t.send("n", "Enter connect")
        t.send("e", "another program writes this file")
        t.send("y", "~/work > db1")
        t.send(ESC, "Enter connect")
        t.send("e", "~/work > db1")

    def test_include_that_would_read_our_files(self):
        folder = os.path.join(self.home, "d")
        write(folder + "/.one", "Host db1\n")
        t = self.start(f"Include {folder}/.*\nHost a\n")
        self.pick(t, "db1", "e")
        t.wait_for("ssh would read sshcfg's own files there")

    def test_include_that_would_read_only_our_working_copies(self):
        for name, pattern in ((".one.tmp", ".*.tmp"), (".two.base-x.tmp", ".*base*"), (".three-xxxxxxxx.tmp", ".*-????????.tmp")):
            folder = os.path.join(self.home, name[1:4])
            write(f"{folder}/{name}", "Host db1\n")
            t = self.start(f"Include {folder}/{pattern}\nHost a\n")
            self.pick(t, "db1", "e")
            t.wait_for("ssh would read sshcfg's own")  # long names, the rest is cut off

    def test_looking_leaves_nothing(self):
        t = self.both()
        self.pick(t, "db1", "e")
        t.wait_for("~/work > db1")
        t.send(ESC, "Enter connect")
        t.until(lambda: self.ours() == [], "left something")

    def test_changed_on_disk(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        write(self.work, WORK + "# theirs\n")
        t.send("s", "so you can have both")
        t.send("n", "Enter connect")
        t.send("s", "If you overwrite it")
        t.send("c", "Enter connect")
        self.assertEqual(read(self.work), WORK + "# theirs\n")
        t.send("s", "~/work changed on disk")
        t.send("o", "-# theirs")
        t.send("y", "Saved. Backup")
        self.assertEqual(read(self.work), WORK.replace("Port 1", "Port 22"))

    def test_quit_asks(self):
        t = self.both()
        self.change(t, "db2", "Port", "22")
        t.send("q", "Quit without saving them?")
        t.send("d")
        self.assertEqual(t.wait_exit(), 0)
        self.assertEqual((read(self.work), self.ours()), (WORK, []))


class ConsentTests(AppCase):
    """They agreed to run what's in the config, not what somebody adds later."""

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(lambda: [s.close() for s in self.agreed.stores.values()])
        self.work, self.marker = write(os.path.join(tmp.name, "work"), "Host w\n"), os.path.join(tmp.name, "ran")
        self.trap = f'Host w\nMatch exec "touch {self.marker}"\n  Port 9\n'
        self.agreed = self.app(f'Include {self.work}\nHost a\nMatch exec "true"\n')
        self.agreed.agreed, self.agreed.warned = True, set()
        self.agreed.stores, self.agreed.as_saved = {}, {}
        self.agreed.good = self.agreed.bad = self.agreed.dim = 0

    def tearDown(self):
        self.assertFalse(os.path.exists(self.marker))

    def test_still_checks(self):
        self.agreed.store.write(self.agreed.doc)
        self.set(self.agreed, "a", "port", "5")
        self.assertTrue(self.agreed.checked)

    def test_steps_of_a_save(self):
        app, work = self.agreed, os.path.realpath(self.work)
        self.assertTrue(app.step_works({work: b"Host w2\n"}))
        write(app.store.target, self.trap)
        app.step_works({work: b"Host w2\n"})

    def test_included_file_in_the_steps(self):
        app = self.agreed
        row = next(r for r in app.rows if r.alias == "w")
        self.assertTrue(app.set_on(row, {"port": ["5"]}))
        write(self.work, self.trap)
        app.step_works({app.store.target: app.doc.to_bytes()})

    def test_included_file_without_edits(self):
        write(self.work, self.trap)
        self.set(self.agreed, "a", "port", "5")
        self.assertFalse(self.agreed.checked)

    def test_backup_that_includes_another_file(self):
        other = write(self.work + "2", self.trap)
        self.agreed.confirm = lambda title, lines, actions: "n"
        # they agreed to the Include line back when that file was harmless
        self.agreed.vetted |= {f"Include {other}"}
        self.agreed.restore(doc(f"Include {other}\nHost a\n"), "Go back?", "restoring", "Restored.")

    def test_saved_version_of_a_file_with_edits(self):
        app = self.agreed
        row = next(r for r in app.rows if r.alias == "w")
        self.assertTrue(app.set_on(row, {"port": ["5"]}))
        write(self.work, self.trap)
        with self.assertRaises(m.NotChecked):
            app.effective("a", saved=True)
        self.assertIsNone(app.trust(app.store.live(), m.read_document))

    def test_changed_during_the_question(self):
        asked = []

        def ask() -> bool:
            """Somebody adds a command while they read it, and this time they say no."""
            asked.append(True)
            write(self.work, self.trap)
            return len(asked) == 1
        with self.assertRaises(m.NotChecked):
            m.first_check(self.agreed.store, ask)
        self.assertEqual(len(asked), 2)

    def test_changed_between_the_question_and_the_list(self):
        vetted = m.first_check(self.agreed.store, lambda: True)[2]
        write(self.work, self.trap)
        self.agreed.said_yes, self.agreed.vetted = True, vetted
        self.agreed.refresh_rows()
        self.assertIsNone(self.agreed.agreed)

    def test_looking_at_a_backup(self):
        self.agreed.confirm = lambda title, lines, actions: "n"
        self.agreed.restore(doc(self.trap), "Go back?", "restoring", "Restored.")


class CutOffTests(IncludedCase):
    def cut(self, third: bool = False) -> None:
        """A save of both files that died after the first."""
        self.work = write(os.path.join(self.home, "work"), WORK)
        self.full = f"Include {self.work}\nHost a\n"
        write(self.config, self.full)
        pid = os.fork()
        if not pid:
            os.environ["XDG_STATE_HOME"] = os.path.join(self.home, "state")  # where Tui has it
            real = m.Store._move

            def move(temp: str, path: str) -> None:
                if path == os.path.realpath(self.config):
                    os.kill(os.getpid(), signal.SIGKILL)
                real(temp, path)
            m.Store._move = staticmethod(move)
            main, work = m.Store(self.config), m.Store(self.work)
            m.Store._move = staticmethod(move)
            files = [(work, doc("Host new\n")), (main, doc(self.full + "Host b\n"))]
            more = write(os.path.join(self.home, "more"), "Host c\n")
            m.save_together(main, [(m.Store(more), doc("Host cc\n"))] * third + files)
            os._exit(1)
        os.waitpid(pid, 0)

    def test_at_startup(self):
        for answer, work, more in (("f", "Host new\n", "Host b\n"), ("t", WORK, "")):
            self.cut()
            self.assertEqual(read(self.work), "Host new\n")
            t = self.start(None, "Finish the save, or take it back?")
            t.wait_for("~/work: saved")
            t.wait_for("~/.ssh/config: not saved yet")
            t.send(answer + "\r", "q quit")
            self.assertEqual((read(self.work), self.text()), (work, self.full + more))
            t.close()

    def test_says_what_it_left(self):
        self.cut(third=True)
        write(os.path.join(self.home, "more"), "Host by-hand\n")
        t = self.start(None, "Finish the save, or take it back?")
        t.send("f\r")
        # the list is right behind it
        t.until(lambda: b"Done, everything is saved, except for ~/more." in t.out, "doesn't say")

    @no_root
    def test_one_file_cant_be_read_now(self):
        self.cut()
        os.chmod(self.work, 0)
        self.addCleanup(os.chmod, self.work, 0o600)
        t = self.start(None, "Press Enter")
        self.assertIn(b"can't read ~/work", t.out)
        self.assertNotIn(b"delete", t.out)

    def test_one_we_cant_use(self):
        self.cut()
        folder = os.path.join(self.home, "state", "sshcfg")
        journal = next(os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".journal"))
        os.chmod(journal, 0o644)
        t = self.start(None, "Press Enter")
        self.assertIn(b"can't be used: it isn't private to you", t.out)
        self.assertIn(b"delete ~/state/sshcfg/save-", t.out)
        t.send("\r", "q quit")
        self.change(t, "new", "Port", "7")
        self.change(t, "a", "Port", "6")
        t.send("sy", "Can't save: an earlier save isn't finished")
        t.wait_for("delete ~/state")


if __name__ == "__main__":
    unittest.main()
