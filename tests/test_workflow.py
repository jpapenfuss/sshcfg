import os
import unittest

from helpers import doc, load, write
from test_edit import EditCase
from test_ui import CONFIG

m = load()

JUMPS = "Host gate\n  HostName 1.2.3.4\n\nHost db\n  ProxyJump gate\n\nHost *\n  Compression yes\n"


class CopyTests(unittest.TestCase):
    def copy(self, text, alias="a", new="b"):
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
                            ("8080 localhost:80", "8080 localhost:80"), ("/a:/b", "/a:/b")):
            self.assertEqual(m.tidy_forward(given), want)

    def test_split_address(self):
        self.assertEqual(m.split_address("deploy@10.0.0.5:2222"), ("deploy", "10.0.0.5", "2222"))
        self.assertEqual(m.split_address("ssh deploy@h"), ("deploy", "h", ""))
        self.assertEqual(m.split_address("h:22"), ("", "h", "22"))
        for plain in ("h", "fe80::1", "%h.example.com", "a b"):
            self.assertIsNone(m.split_address(plain))


class UndoTests(EditCase):
    def test_in_the_form(self):
        t = self.edit("web1")
        self.pick(t, "Address", "x")
        t.wait_for("U brings it back")
        self.assertNotIn("10.0.0.5", t.redraw())
        t.send("u", "Undid: Address on web1")
        self.assertIn("Address 10.0.0.5", t.redraw())
        self.assertNotIn("unsaved changes", t.screen())
        t.send("u", "Nothing to undo")

    def test_deleted_host_and_ctrl_z(self):
        t = self.start()
        t.send("d", "Delete web1?")
        t.send("y", "U brings it back")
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
        t.send("\x1b", "Q quit")
        t.send("u", "Undid: adding new")
        self.assertNotIn("> new", t.redraw())


class PickerTests(EditCase):
    def setUp(self):
        super().setUp()
        for name in ("id_a", "id_b"):
            write(os.path.join(self.ssh_dir, name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")

    def keys(self, text, keys):
        t = self.edit("a", text)
        self.pick(t, "Identity files")
        t.wait_for("Esc cancel")
        t.send(keys)
        t.pump(0.3)
        if "Only offer the chosen" in t.screen():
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

    def test_full_path_over_the_prefill(self):
        t = self.edit("a", "Host a\n")
        self.pick(t, "Identity files")
        self.pick(t, "Enter a path")
        t.send("~/.ssh/id_a\r", "[*] ~/.ssh/id_a")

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

    def test_typo_is_pointed_out(self):
        t = self.edit("web1")
        self.pick(t, "Jump through")
        self.pick(t, "Somewhere else")
        self.type(t, "bastoin")
        t.wait_for("No host called bastoin here")

    def test_delete_says_who_depends_on_it(self):
        t = self.start(JUMPS)
        t.send("d", "Delete gate?")
        t.wait_for("db jumps through it")

    def test_rename_can_follow(self):
        t = self.edit("gate", JUMPS)
        self.pick(t, "Alias")
        self.type(t, "bast")
        t.wait_for("db jumps through gate")
        t.send("y", "> Alias bast")
        self.save(t)
        self.assertEqual(self.text(), JUMPS.replace("Host gate", "Host bast").replace("ProxyJump gate", "ProxyJump bast"))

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
        t.pump(0.3)
        self.assertIn("> Port", t.redraw())

    def test_unknown_option_is_refused_with_a_hint(self):
        t = self.edit("web1")
        self.pick(t, "Add an option")
        self.type(t, "timeout")
        t.wait_for("ssh has no option called timeout. Did you mean ConnectTimeout?")

    def test_checkbox_flips_an_inherited_yes_first(self):
        t = self.edit("web1")
        self.pick(t, "Compress traffic [-] yes, from Defaults", " ")
        t.wait_for("> Compress traffic [ ] no")

    def test_rejected_value_is_marked(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "99999")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "Port 99999 ssh rejects this")
        t.wait_for("1 error, can't save")

    def test_included_host_shows_only_its_own(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\nHost *\n  User other\n  Compression yes\n")
        self.pick(t, "db1", "e")
        t.wait_for("Read-only, from ~/work")
        self.assertNotIn("ignored", t.redraw())
        self.assertNotIn("from Defaults", t.screen())
        t.wait_for("User admin")


class InputTests(EditCase):
    def test_alt_key_is_not_a_command(self):
        t = self.start()
        t.send("a", "New host")
        t.send("foo\x1bd")
        t.pump(0.2)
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
        t.pump(0.2)
        self.assertNotIn("unsaved", t.redraw())
        self.assertIn("web1", t.screen())
        self.assertNotIn("Delete web1", t.screen())

    def test_paste_mode_is_switched_off(self):
        t = self.start()
        t.send("q")
        t.wait_exit()
        self.assertGreater(t.out.rfind(b"\x1b[?2004l"), t.out.rfind(b"\x1b[?2004h"))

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
        t.pump(0.2)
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
        self.assertTrue(any("Address" in l and l.endswith("~") for l in t.lines()))
        self.pick(t, "Identity files", "j")  # off the bottom row, the scroll mark sits there
        t.redraw()
        lines = t.lines()
        self.assertTrue(any("Identity files" in l and l.endswith("~  not found") for l in lines))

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
        t.pump(0.3)
        self.pick(t, "Address")
        self.type(t, "h")
        t.pump(0.3)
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
        t.send("y", "changed again")
        self.assertEqual(self.text(), "Host theirs\n")

    def test_unsetting_nothing_changes_nothing(self):
        t = self.start("Host a\n")
        t.send("g", "Esc back")
        t.send("x")
        self.assertNotIn("unsaved", t.redraw())

    def test_adding_an_option_that_has_a_row(self):
        t = self.edit("a", "Host a\n  Compression no\n")
        self.pick(t, "Add an option")
        self.type(t, "compression")
        t.wait_for("> Compress traffic [ ] no")

    def test_unset_takes_the_right_duplicate(self):
        t = self.edit("a", "Host a\n  Ciphers aes128-ctr\n  Ciphers aes256-ctr\n  Ciphers aes128-ctr\n")
        self.pick(t, "Ciphers aes256-ctr ignored, see line 2", "")
        self.pick(t, "Ciphers", "x")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Ciphers aes256-ctr\n  Ciphers aes128-ctr\n")

    def test_duplicates_at_the_top_of_the_file(self):
        t = self.start("User a\nUser b\n\nHost x\n")
        t.send("g", "Top of file")
        self.pick(t, "User b", "x")
        self.save(t)
        self.assertEqual(self.text(), "User a\n\nHost x\n")

    def test_unknown_escape_sequence(self):
        t = self.edit("web1")
        t.send("\x1b[1;5D")
        t.pump(0.2)
        self.assertIn("Esc back", t.redraw())
        self.assertNotIn("Delete", t.screen())

    def test_scrolling_a_rejection_does_not_accept_it(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.wait_for("ssh doesn't accept this")
        t.send("jk")
        self.assertIn("ssh doesn't accept this", t.redraw())

    def test_keys_that_add_up_are_all_listed(self):
        t = self.edit("a", "IdentityFile /k1\nHost b\n  IdentityFile /k3\nHost a\nHost *\n  IdentityFile /k2\n")
        self.assertIn("k1, k2, from top of file and Defaults", t.redraw())
        t.send("\x1b", "Q quit")
        self.pick(t, "b", "e")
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
        t.send("\x1b", "> zed")

    def test_tiny_terminal_with_a_form_open(self):
        t = self.edit("web1")
        t.resize(1, 1)
        t.pump(0.3)
        t.send("j")
        t.pump(0.2)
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
        t.pump(0.2)
        t.resize(24, 80)
        t.wait_for("D discard them")
        t.send("c", "Esc back")

    def test_wrap_counts_cells(self):
        self.assertEqual(m.wrap("\u6f22" * 5, 4), ["\u6f22" * 2, "\u6f22" * 2, "\u6f22"])


if __name__ == "__main__":
    unittest.main()
