"""Whole tasks in the real program: undo, copy, pickers, find, filter, pasted logins."""
from __future__ import annotations

import os
import unittest

from helpers import Tui, doc, load, since, write
from test_edit import EditCase
from test_ui import CONFIG

m = load()

JUMPS = "Host gate\n  HostName 1.2.3.4\n\nHost db\n  ProxyJump gate\n\nHost *\n  Compression yes\n"


class CopyTests(unittest.TestCase):
    def copy(self, text: str, alias: str = "a", new: str = "b") -> str:
        """The file after copying a host."""
        d = doc(text)
        m.copy_host(d, next(b for b in d.blocks() if alias in b.patterns), new)
        return d.to_bytes().decode()

    def test_goes_right_after_the_original(self):
        self.assertEqual(self.copy("Host a z\n  # why\n  Port 1 # x\n\nHost c\n"),
                         "Host a z\n  # why\n  Port 1 # x\n\nHost b\n  # why\n  Port 1 # x\n\nHost c\n")

    def test_no_final_newline(self):
        self.assertEqual(self.copy("Host a\n  Port 1"), "Host a\n  Port 1\n\nHost b\n  Port 1\n")

    def test_goes_above_a_block_that_would_win(self):
        self.assertEqual(self.copy("Host b*\n  Port 9\n\nHost a\n  Port 1\n"),
                         "Host b\n  Port 1\n\nHost b*\n  Port 9\n\nHost a\n  Port 1\n")

    def test_bad_names(self):
        for name in ("a", "x y", ""):
            with self.assertRaises(ValueError):
                self.copy("Host a\n", new=name)


class ParseTests(unittest.TestCase):
    def test_hops(self):
        self.assertEqual(m.hops("a,u@b:22,ssh://c:1,[::1]:2"), ["a", "b", "c", "::1"])
        self.assertEqual(m.hops("none"), [])

    def test_replace_hop(self):
        self.assertEqual(m.replace_hop("a,u@gate:22,gate2", "gate", "new"), "a,u@new:22,gate2")

    def test_forward(self):
        for given, want in (("8080:localhost:80", "8080 localhost:80"),
                            ("127.0.0.1:8080:h:80", "127.0.0.1:8080 h:80"),
                            ("8080:[::1]:80", "8080 [::1]:80"),
                            ("8080 localhost:80", "8080 localhost:80"), ("/a:/b", "/a /b"), ("localhost:2375:/run/x.sock", "localhost:2375 /run/x.sock")):
            self.assertEqual(m.tidy_forward(given), want)

    def test_split_address(self):
        for given, want in (("deploy@10.0.0.5:2222", {"hostname": ["10.0.0.5"], "user": ["deploy"], "port": ["2222"]}),
                            ("ssh deploy@h", {"hostname": ["h"], "user": ["deploy"]}),
                            ("h:22", {"hostname": ["h"], "port": ["22"]})):
            self.assertEqual(m.read_command(given).options, want)
        for plain in ("h", "fe80::1", "%h.example.com", "a b"):
            self.assertIsNone(m.read_command(plain))


class UndoTests(EditCase):
    def test_in_the_form(self):
        t = self.edit("web1")
        self.pick(t, "Address", "x")
        t.wait_for("u brings it back")
        self.assertNotIn("10.0.0.5", t.redraw())
        t.send("u", "Undid: Address on web1")
        self.assertIn("Address 10.0.0.5", t.redraw())
        self.assertNotIn("unsaved changes", t.screen())
        t.send("u", "Nothing to undo")

    def test_deleted_host_and_ctrl_z(self):
        t = self.start()
        t.send("d", "Delete web1?")
        t.send("y", "u brings it back")
        t.send("\x1a", "Undid: deleting web1")
        self.assertIn("> web1", t.redraw())
        self.save(t) if "unsaved" in t.screen() else None
        self.assertEqual(self.text(), CONFIG)

    def test_form_cannot_undo_its_own_host_away(self):
        t = self.start()
        t.send("a", "New host")
        self.type(t, "new")
        t.wait_for("> Address")
        t.send("u", "Nothing to undo here")
        t.send("\x1b", "q quit")
        t.send("u", "Undid: adding new")
        self.assertNotIn("> new", t.redraw())


class PickerTests(EditCase):
    def setUp(self):
        super().setUp()
        for name in ("id_a", "id_b"):
            write(os.path.join(self.ssh_dir, name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")

    def keys(self, text: str, keys: str) -> str:
        """Press keys in the key picker of host a and save. Returns the config."""
        t = self.edit("a", text)
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        t.send(keys)
        if "Only offer the chosen" in t.redraw():
            t.send("n")
        self.save(t)
        return self.text()

    def test_enter_uses_the_highlighted_key(self):
        self.assertEqual(self.keys("Host a\n  User x\n", "j\r"), "Host a\n  User x\n  IdentityFile ~/.ssh/id_b\n")

    def test_enter_swaps_keys(self):
        self.assertEqual(self.keys("Host a\n  IdentityFile ~/.ssh/id_a\n", "j\r"),
                         "Host a\n  IdentityFile ~/.ssh/id_b\n")

    def test_untick_then_enter_elsewhere(self):
        self.assertEqual(self.keys("Host a\n  IdentityFile ~/.ssh/id_a\n", " j\r"),
                         "Host a\n  IdentityFile ~/.ssh/id_b\n")

    def test_untick_all(self):
        self.assertEqual(self.keys("Host a\n  User x\n  IdentityFile ~/.ssh/id_a\n", " \r"), "Host a\n  User x\n")

    def test_esc_forgets_the_ticks(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/id_a\n")
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")
        t.send(" j \x1b", "Esc back")
        self.assertIn("Private keys id_a", t.redraw())
        self.assertNotIn("unsaved", t.screen())

    def test_public_half_is_pointed_out(self):
        t = self.edit("a", "Host a\n")
        self.pick(t, "Private keys")
        self.pick(t, "Enter a path")
        t.send("id_a.pub\r", "That's the public half. Space unticks it, then enter ~/.ssh/id_a instead")

    def test_full_path_over_the_prefill(self):
        t = self.edit("a", "Host a\n")
        self.pick(t, "Private keys")
        self.pick(t, "Enter a path")
        t.send("~/.ssh/id_a\r", "[*] id_a")

    def test_only_these_keys_without_a_key(self):
        t = self.edit("a", "Host a\n")
        self.pick(t, "Only offer these", " ")
        t.wait_for("No key chosen yet")


class JumpTests(EditCase):
    def test_pick_an_alias(self):
        t = self.edit("web1")
        self.pick(t, "Jump through")
        t.wait_for("( ) bastion b.example.com")
        self.assertNotIn("( ) web1", t.redraw())
        self.pick(t, "( ) bastion")
        self.save(t)
        self.assertIn("  ProxyJump bastion\n", self.text())

    @since(7, 8)
    def test_opting_out_of_an_inherited_jump(self):
        text = "Host a\n  Port 1\n\nHost b\n  ProxyJump me@elsewhere:2\n\nHost *\n  ProxyJump a\n"
        t = self.edit("b", text)
        self.pick(t, "Jump through")
        t.wait_for("> (*) me@elsewhere:2")
        self.pick(t, "( ) none, connect directly")
        self.save(t)
        self.assertEqual(self.text(), text.replace("me@elsewhere:2", "none"))

    def test_typo_is_pointed_out(self):
        t = self.edit("web1")
        self.pick(t, "Jump through")
        self.pick(t, "Somewhere else")
        self.type(t, "bastoin")
        t.wait_for("No host called bastoin here")

    def test_delete_says_who_depends_on_it(self):
        t = self.start(JUMPS)
        t.send("d", "Delete gate?")
        t.wait_for("db jumps through it and will stop working.")

    def test_preview_shows_an_inherited_jump(self):
        t = self.start("Host a\n  Port 1\nHost gate\nHost a*\n  ProxyJump gate\n")
        t.wait_for("ProxyJump gate, from Host a*")


class EditingTests(EditCase):
    def test_copy_host(self):
        t = self.start()
        t.send("c", "Copy web1")
        self.type(t, "web2")
        t.wait_for("> Address 10.0.0.5")
        self.save(t)
        block = CONFIG[:CONFIG.index("Host bastion")]
        self.assertEqual(self.text(), block + block.replace("web1", "web2") + CONFIG[len(block):])

    def test_copy_refuses_what_it_cannot_copy(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n", 0o400)
        text = f"Include {inc}\nHost a\n\nHost *.x\n"
        t = self.start(text)
        self.pick(t, "db1", "c")
        t.wait_for("~/work is read-only here: you can't write there.")
        self.pick(t, "*.x", "c")
        t.wait_for("*.x: can only copy a single host.")
        self.pick(t, "a", "c")
        t.wait_for("Copy a")
        self.type(t, "db1")
        t.wait_for("db1 is already in ~/work")
        t.send("\x1b", "q quit")
        self.assertNotIn("unsaved", t.redraw())

    def test_forwards_one_after_another(self):
        t = self.edit("bastion")
        self.pick(t, "Local forwards")
        t.wait_for("Esc done")
        t.send("\r8080:localhost:80\r", "8080 localhost:80")
        t.wait_for("> Add...")
        t.send("\r9090:h:90\r", "9090 h:90")
        self.save(t)
        self.assertIn("  LocalForward 8080 localhost:80\n  LocalForward 9090 h:90\n", self.text())

    def test_pasted_login_is_split(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.pick(t, "Address")
        self.type(t, "deploy@10.0.0.5:2222")
        t.wait_for("Split this up?")
        t.send("n", "Enter accept")
        self.assertNotIn("unsaved", t.redraw())
        t.send("\r", "Split this up?")
        t.send("y", "Address 10.0.0.5")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Port 2222\n  HostName 10.0.0.5\n  User deploy\n")

    def test_long_picker_can_be_narrowed(self):
        t = self.edit("h1", "".join(f"Host h{n}\n  User u{n}\n" for n in range(40)))
        self.pick(t, "User")
        t.wait_for("Esc cancel")
        t.send("/u33", "( ) u33")
        self.assertNotIn("( ) u12", t.redraw())
        t.send("\r", "User u33")

    def test_unset_picker_starts_at_the_top(self):
        t = self.edit("bastion")
        self.pick(t, "Address family")
        t.wait_for("> ( ) any")

    def test_find_in_the_form(self):
        t = self.edit("web1")
        t.send("/", "Find:")
        t.send("timeout", "> Connect timeout")
        t.send("\x15too many", "> Only offer these keys")
        t.send("\x15zzz", "no match")
        t.send("\x15keepalive\r", "> Keepalive interval")
        t.send("n", "> Keepalive misses")

    def test_resize_while_finding_stays_put(self):
        t = self.edit("web1")
        self.pick(t, "Port", "/")
        t.wait_for("Find:")
        t.resize(30, 90)
        self.assertIn("> Port", t.redraw())

    def test_unknown_option_is_refused_with_a_hint(self):
        t = self.edit("web1")
        self.pick(t, "Add an option")
        t.send("Conecttimeout", "Use")
        t.send("\r", "ssh has no option called Conecttimeout. Did you mean ConnectTimeout?")

    def test_checkbox_flips_an_inherited_yes_first(self):
        t = self.edit("web1")
        self.pick(t, "Compress traffic [-] yes, from Defaults", " ")
        t.wait_for("> Compress traffic [ ] no")

    @since(7, 8)
    def test_rejected_value_is_marked(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "99999")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "Port 99999 ssh rejects this")
        t.wait_for("1 error, can't save")

    def test_included_host_gets_the_defaults_too(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\nHost *\n  User other\n  Compression yes\n")
        self.pick(t, "db1", "e")
        t.wait_for("~/work > db1")
        self.assertNotIn("ignored", t.redraw())
        t.wait_for("[-] yes, from Defaults in ~/.ssh/config")
        t.wait_for("User admin")


class InputTests(EditCase):
    def test_alt_key_is_not_a_command(self):
        t = self.start()
        t.send("a", "New host")
        t.send("foo\x1bd")
        self.assertIn("foo", t.redraw())
        self.assertIn("New host", t.screen())
        self.assertNotIn("Delete", t.screen())

    def test_paste_keeps_the_first_line(self):
        t = self.start()
        t.send("a", "New host")
        t.send("\x1b[200~pasted\nqdy\x1b[201~", "pasted")
        self.assertIn("New host", t.redraw())
        self.assertNotIn("qdy", t.screen())

    def test_paste_outside_a_field_does_nothing(self):
        t = self.start()
        t.send("\x1b[200~dy\x1b[201~")
        self.assertNotIn("unsaved", t.redraw())
        self.assertIn("web1", t.screen())
        self.assertNotIn("Delete web1", t.screen())

    def test_pasting_one_letter_is_not_a_key(self):
        t = self.start()
        t.send("\x1b[200~d\x1b[201~")
        self.assertNotIn("Delete", t.redraw())
        t.send("d", "Delete web1?")
        t.send("\x1b[200~y\x1b[201~")
        self.assertIn("Delete web1?", t.redraw())

    def test_paste_skips_blank_lines_and_control_characters(self):
        t = self.start()
        t.send("a", "New host")
        t.send("\x1b[200~\n  \npas\x07ted\n\x1b[201~", "pasted")
        t.send("x", "pastedx")  # typing goes on after it

    def test_paste_mode_is_switched_off(self):
        t = self.start()
        t.send("q")
        t.wait_exit()
        self.assertGreater(t.out.rfind(b"\x1b[?2004l"), t.out.rfind(b"\x1b[?2004h"))

    def test_paste_mode_is_off_during_ssh(self):
        t = self.start(FAKE_DO="echo ready")
        t.send("\r")
        t.until(lambda: b"ready" in t.out and "q quit" in t.screen(), "list not back")
        before, _, after = t.redraw() and t.out.partition(b"ready")
        self.assertGreater(before.rfind(b"\x1b[?2004l"), before.rfind(b"\x1b[?2004h"))
        self.assertIn(b"\x1b[?2004h", after)

    def test_keys_ssh_left_over_are_not_commands(self):
        t = self.start(FAKE_DO="echo ready; read x")
        t.send("\r")
        t.until(lambda: b"ready" in t.out, "ssh never ran")
        t.send("\nd")
        t.wait_for("q quit")
        self.assertNotIn("Delete", t.redraw())

    def test_moving_around_in_a_field(self):
        t = self.edit("web1")
        self.pick(t, "Remote command")
        left, right = "\x1b[D", "\x1b[C"
        t.send(f"cd\x01{left}{left}ab")  # can't go past the start
        t.wait_for("abcd")
        t.send(f"\x05{right}e{left}{left}X")
        t.wait_for("abcXde")
        t.send("\x0b\r", "Remote command abcX")
        self.assertNotIn("de", self.lines_with(t, "Remote command"))

    def lines_with(self, t: Tui, text: str) -> str:
        """The first line on screen that has text in it."""
        t.redraw()
        return next(ln for ln in t.lines() if text in ln)

    def test_word_delete(self):
        t = self.edit("web1")
        self.pick(t, "Remote command")
        t.send("tmux new thing\x17\r", "Remote command tmux new")
        self.assertNotIn("thing", t.redraw())


class FilterTests(EditCase):
    def test_starts_over_and_keeps_the_place(self):
        t = self.start()
        t.send("/bas\t", "Filter: bas")
        t.send("/web", "Filter: web")
        self.assertIn("> web1", t.redraw())
        t.send("\x15bas", "Filter: bas")
        t.redraw()
        t.send("\x1b")
        self.assertIn("> bastion", t.redraw())
        self.assertIn("web1", t.screen())

    def test_words_and_keys(self):
        t = self.start()
        t.send("/dep id_wo", "Filter: dep id_wo")
        self.assertIn("web1", t.redraw())
        self.assertNotIn("bastion", t.screen())

    def test_columns_hold_still(self):
        t = self.start()
        t.redraw()
        before = t.lines()[2]
        t.send("/bas", "Filter: bas")
        t.redraw()
        self.assertEqual(before, t.lines()[2])


class LayoutTests(EditCase):
    LONG = "a-very-long-host-name-that-goes-on.and-on-and-on.compute-1.amazonaws.com"

    def test_cuts_are_marked_and_status_kept(self):
        t = self.edit("a", f"Host a\n  HostName {self.LONG}\n  IdentityFile ~/.ssh/{self.LONG}\n")
        t.redraw()
        self.assertTrue(any("Address" in ln and ln.endswith("~") for ln in t.lines()))
        self.pick(t, "Private keys", "j")  # off the bottom row, the scroll mark sits there
        t.redraw()
        lines = t.lines()
        self.assertTrue(any("Private keys" in ln and ln.endswith("~  not found") for ln in lines))

    def test_resize_refits_the_columns(self):
        t = self.start(f"Host a\n  HostName {self.LONG}\n  User {'u' * 40}\n")
        self.assertNotIn(self.LONG, t.redraw())
        t.resize(24, 160)
        t.wait_for(self.LONG)

    def test_ascii_terminal_keeps_foreign_names_visible(self):
        t = self.start("Host a\n  User \u6f22b\n", LC_ALL="C")
        self.assertIn("??b", t.redraw())

    def test_diff_opens_on_the_change(self):
        t = self.edit("web1")
        t.resize(10, 60)
        self.pick(t, "Address")
        self.type(t, "h")
        t.send("s", "Save these changes?")
        self.assertIn("- HostName 10.0.0.5", t.redraw())


class ReviewTests(EditCase):
    """Things a bug hunt turned up."""
    def test_overwriting_shows_what_goes(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.pick(t, "Port")
        self.type(t, "12")
        t.wait_for("Port 12")
        write(self.config, "Host theirs\n")
        t.send("s", "changed on disk")
        t.send("o", "-Host theirs")

    def test_change_while_the_diff_is_open(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.pick(t, "Port")
        self.type(t, "12")
        t.wait_for("Port 12")
        t.send("s", "Save these changes?")
        write(self.config, "Host theirs\n")
        t.send("y", "while you were looking")
        self.assertEqual(self.text(), "Host theirs\n")

    def test_unset_takes_the_right_duplicate(self):
        t = self.edit("a", "Host a\n  Ciphers aes128-ctr\n  Ciphers aes256-ctr\n  Ciphers aes128-ctr\n")
        self.pick(t, "Ciphers aes256-ctr ignored, see line 2", "")
        self.pick(t, "Ciphers", "x")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Ciphers aes256-ctr\n  Ciphers aes128-ctr\n")

    def test_duplicates_at_the_top_of_the_file(self):
        t = self.start("User a\nUser b\n\nHost x\n")
        t.send("g", "Top of file")
        self.pick(t, "User b")
        self.type(t, "c")
        self.save(t)
        self.assertEqual(self.text(), "User a\nUser c\n\nHost x\n")
        t.send("g", "Top of file")
        self.pick(t, "User c", "x")
        self.save(t)
        self.assertEqual(self.text(), "User a\n\nHost x\n")

    def test_unknown_escape_sequence(self):
        t = self.edit("web1")
        t.send("\x1b[1;5D")
        self.assertIn("Esc back", t.redraw())
        self.assertNotIn("Delete", t.screen())

    def test_scrolling_a_rejection_does_not_accept_it(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.wait_for("ssh doesn't accept this")
        t.send("jk")
        self.assertIn("ssh doesn't accept this", t.redraw())
        t.send("\x1b", "Enter accept")  # Esc reverts, and asks again
        t.send("\x1b", "Esc back")
        self.assertNotIn("abc", t.redraw())
        self.assertNotIn("unsaved", t.screen())

    def test_keys_that_add_up_are_all_listed(self):
        t = self.edit("a", "IdentityFile /k1\nHost b\n  IdentityFile /k3\nHost a\nHost *\n  IdentityFile /k2\n")
        self.pick(t, "Private keys", "")
        self.assertIn("k1, k2, from top of file and Defaults", t.redraw())
        t.send("\x1b", "q quit")
        self.pick(t, "b", "e")
        t.wait_for("> Alias")
        self.pick(t, "Private keys", "")
        t.wait_for("+2 from top of file and Defaults")

    def test_defaults_sees_an_earlier_host_star(self):
        t = self.start("Host *\n  Compression yes\nHost a\nHost *\n  Port 3\n")
        t.send("g", "Esc back")
        t.wait_for("Compress traffic [-] yes, from Defaults")

    def test_repeated_alias_can_be_deleted(self):
        t = self.start("Host web web\n\nHost b !c\n")
        t.send("d", "Delete web?")
        t.send("y", "brings it back")
        t.send("d", "Delete b?")

    def test_added_host_shows_despite_a_filter(self):
        t = self.start()
        t.send("/bas\ta", "New host")
        self.type(t, "zed")
        t.wait_for("> Address")
        t.send("\x1b", "q quit")
        self.assertIn("> zed", t.redraw())

    def test_tiny_terminal_with_a_form_open(self):
        t = self.edit("web1")
        t.resize(1, 1)
        t.send("j")
        t.redraw()
        t.resize(24, 80)
        t.wait_for("Connection")

    def test_quit_dialog_in_a_tiny_terminal(self):
        t = self.edit("web1")
        self.pick(t, "Port", "x")
        self.pick(t, "Address", "x")
        t.wait_for("unsaved changes")
        t.resize(5, 40)
        t.wait_for("too small")
        t.send("\x03jn")
        t.redraw()
        t.resize(24, 80)
        t.wait_for("d discard them")
        t.send("c", "Esc back")

    def test_wrap_counts_cells(self):
        self.assertEqual(m.wrap("\u6f22" * 5, 4), ["\u6f22" * 2, "\u6f22" * 2, "\u6f22"])


if __name__ == "__main__":
    unittest.main()
