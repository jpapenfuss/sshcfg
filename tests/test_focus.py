from __future__ import annotations

import os
import unittest

from helpers import Tui, write
from test_edit import EditCase

ABC = "Host a\n  Port 1\n\nHost b\n  Port 2\n\nHost c\n  Port 3\n"


class ListCase(EditCase):
    """EditCase for tests about the host list."""

    def at(self, t: Tui, host: str, line: int) -> None:
        """The marker and the caption agree on which host is selected."""
        screen = t.redraw()
        self.assertIn(f"> {host}", screen)
        self.assertIn(f" {host}, line {line} ", screen)

    def back(self, t: Tui) -> None:
        """Leave the form for the list."""
        t.send("\x1b", "Q quit")

    def drop(self, t: Tui, host: str) -> None:
        """Delete a host, from the list."""
        self.pick(t, host, "d")
        t.wait_for(f"Delete {host}?")
        t.send("y", f"Deleted {host}")


class UndoFocusTests(ListCase):
    def test_restored_host_is_selected(self):
        t = self.start(ABC)
        self.drop(t, "a")
        self.pick(t, "c", "")
        t.send("u", "Undid: deleting a")
        self.at(t, "a", 1)
        t.send("\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- a"], "wrong host")

    def test_restored_alias_is_selected(self):
        t = self.start("Host a b\n  Port 1\n\nHost c\n")
        self.pick(t, "b", "d")
        t.wait_for("Remove b?")
        t.send("y", "Deleted b")
        self.pick(t, "a", "")
        t.send("u", "Undid: removing b")
        self.at(t, "b", 1)

    def test_restored_host_shows_despite_a_filter(self):
        t = self.start(ABC)
        self.drop(t, "a")
        t.send("/c\t", "Filter: c")
        t.send("u", "Undid: deleting a")
        self.at(t, "a", 1)
        self.assertNotIn("Filter:", t.screen())

    def test_undoing_a_copy_above_keeps_the_host(self):
        t = self.start(ABC)
        t.send("c", "Copy a")
        self.type(t, "a2")
        t.wait_for("> Address")
        self.back(t)
        self.at(t, "a2", 4)
        self.pick(t, "b", "")
        t.send("u", "Undid: copying a")
        self.at(t, "b", 4)
        t.send("\r")
        t.until(lambda: t.connects() == [f"-F {self.config} -- b"], "wrong host")

    def test_undoing_a_rename_keeps_the_host(self):
        t = self.start(ABC)
        self.pick(t, "b", "e")
        self.pick(t, "Alias")
        self.type(t, "z")
        t.wait_for("> Alias z")
        self.back(t)
        self.at(t, "z", 4)
        t.send("u", "Undid: renaming b")
        self.at(t, "b", 4)

    def test_included_host_stays_selected(self):
        inc = write(os.path.join(self.home, "work"), "Host w1\n\nHost w2\n")
        t = self.start(f"Include {inc}\n\n{ABC}")
        self.drop(t, "a")
        self.pick(t, "w1", "")
        # moved down in its own file meanwhile
        write(inc, "Host w0\n\nHost w1\n\nHost w2\n")
        t.send("g", "Esc back")
        self.pick(t, "Compress traffic", " ")
        self.back(t)
        self.at(t, "w1", 3)


class LoadedFocusTests(ListCase):
    """The config changed on disk and they loaded it: every line is a new one, only the names are left to go by."""

    def load(self, t: Tui, text: str) -> None:
        """Change the config behind its back and take the new version."""
        write(self.config, text)
        t.send("j", "The config changed on disk")
        t.send("l", "Loaded the new version")

    def test_reordered_config_keeps_the_host(self):
        t = self.start(ABC + "\nHost d\n  Port 4\n")
        self.pick(t, "c", "")
        self.load(t, "Host d\n  Port 4\n\nHost c\n  Port 3\n\nHost b\n  Port 2\n\nHost a\n  Port 1\n")
        self.at(t, "c", 4)

    def test_host_moved_to_the_end_stays_selected(self):
        t = self.start(ABC)
        self.pick(t, "a", "")
        self.load(t, "Host b\n  Port 2\n\nHost c\n  Port 3\n\nHost a\n  Port 1\n")
        self.at(t, "a", 7)

    def test_host_moved_among_more_hosts_stays_selected(self):
        t = self.start(ABC)
        self.pick(t, "b", "")
        self.load(t, "Host x\n\nHost c\n  Port 3\n\nHost b\n  Port 2\n\nHost a\n  Port 1\n\nHost y\n")
        self.at(t, "b", 6)


class FocusTests(ListCase):
    def test_same_alias_twice(self):
        t = self.start("Host a\n  Port 1\n\nHost b\n\nHost a\n  Port 3\n")
        t.send("jj")
        self.at(t, "a", 6)
        t.send("\x1b")
        self.at(t, "a", 6)

    def test_new_host_renamed_before_going_back(self):
        t = self.start(ABC)
        t.send("a", "New host")
        self.type(t, "new")
        t.wait_for("> Address")
        self.pick(t, "Alias")
        self.type(t, "newer")
        t.wait_for("> Alias newer")
        self.back(t)
        self.at(t, "newer", 10)

    def test_starting_a_filter_keeps_the_host(self):
        t = self.start(ABC)
        self.pick(t, "b", "/")
        t.wait_for("Filter:")
        self.at(t, "b", 4)

    def test_rename_out_of_the_filter(self):
        t = self.start(ABC)
        t.send("/b\te", "> Alias b")
        self.pick(t, "Alias")
        self.type(t, "z")
        t.wait_for("> Alias z")
        self.back(t)
        self.at(t, "z", 4)
        self.assertNotIn("Filter:", t.screen())

    def test_rename_within_the_filter_keeps_it(self):
        t = self.start(ABC)
        t.send("/b\te", "> Alias b")
        self.pick(t, "Alias")
        self.type(t, "bb")
        t.wait_for("> Alias bb")
        self.back(t)
        self.at(t, "bb", 4)
        self.assertIn("Filter: b", t.screen())

    def test_dropping_the_selected_alias_stays_on_the_block(self):
        t = self.start("Host a b\n\nHost c\n")
        self.pick(t, "b", "e")
        self.pick(t, "Alias")
        self.type(t, "z")
        t.wait_for("> Alias z")
        self.back(t)
        self.at(t, "z", 1)

    def test_other_aliases_of_the_block_change(self):
        for old, host, new, want in (("x a y", "a", "a y", "a"), ("a b", "b", "a z", "z")):
            with self.subTest(old):
                t = self.start(f"Host {old}\n\nHost c\n")
                self.pick(t, host, "e")
                self.pick(t, "Alias")
                self.type(t, new)
                t.wait_for(f"> Alias {new}")
                self.back(t)
                self.at(t, want, 1)


class NoChangeTests(ListCase):
    def test_same_alias_adds_no_undo(self):
        t = self.edit("a", "Host   a  \"b\"\n")
        self.pick(t, "Alias")
        t.wait_for("Esc cancel")
        t.send("\r", "Esc back")
        self.back(t)
        t.send("u", "Nothing to undo.")
        self.assertNotIn("S save", t.redraw())

    def test_same_raw_value_adds_no_undo(self):
        t = self.edit("a", "Host a\n  Ciphers aes128-ctr\n")
        self.pick(t, "Ciphers")
        t.wait_for("Esc cancel")
        t.send("\r", "Esc back")
        self.back(t)
        t.send("u", "Nothing to undo.")


class WordingTests(ListCase):
    def test_undo_names_the_rows(self):
        t = self.edit("b1", "Host b1\n")
        self.pick(t, "Address")
        self.type(t, "deploy@10.0.0.5:2222")
        t.wait_for("Split this up?")
        t.send("y", "Address 10.0.0.5")
        t.send("u", "Undid: Address, User and Port on b1")

    def test_undoing_an_add_goes_back(self):
        t = self.start("Host a\n\nHost b\n\nHost c\n\nHost *\n")
        t.send("j", "> b")
        t.send("a", "New host")
        self.type(t, "z")
        t.wait_for("> Address")
        t.send("\x1b", "> z")
        t.send("u", "Undid: adding z")
        self.assertIn("> b", t.redraw())

    def test_unset_and_unknown_options(self):
        t = self.edit("a", "Host a\n  HostName h\n  Ciphers aes128-ctr\n")
        self.pick(t, "Address", "x")
        t.wait_for("Address unset. U brings it back")
        t.send("u", "Undid: Address on a")
        self.pick(t, "Ciphers", "x")
        t.wait_for("Removed Ciphers aes128-ctr. U brings it back")
        t.send("u", "Undid: Ciphers on a")


if __name__ == "__main__":
    unittest.main()
