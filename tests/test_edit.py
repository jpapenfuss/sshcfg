from __future__ import annotations

import os
import subprocess
import unittest

from helpers import Tui, load, since, takes_trailing_comments, write
from test_ui import CONFIG, UiCase

m = load()
needs_trailing_comments = unittest.skipUnless(takes_trailing_comments(), "this ssh rejects a # after an option")


class EditCase(UiCase):
    """UiCase with the moves nearly every test needs."""

    def pick(self, t: Tui, text: str, keys: str = "\r") -> None:
        """Walk down to the row starting with text, then press keys."""
        t.send("k" * 60)
        for _ in range(60):
            if "> " + text in t.redraw():
                return t.send(keys)
            t.send("j")
        raise AssertionError(f"no row {text!r}\n" + "\n".join(t.lines()))

    def type(self, t: Tui, text: str) -> None:
        """Replace what's in the prompt and accept it."""
        t.send("\x15" + text + "\r")

    def save(self, t: Tui) -> None:
        """Back out to the list and save."""
        for _ in range(5):
            if "q quit" in t.redraw():
                break
            t.send("\x1b")
        t.send("s", "Save these changes?")
        t.send("y", "Saved")

    def edit(self, host: str, text: str | None = CONFIG, **env: str) -> Tui:
        """Start with that config and open a host's form."""
        t = self.start(text, **env)
        self.pick(t, host, "e")
        t.wait_for("Esc back")
        return t

    def backups(self) -> list[str]:
        """File names of the backups, in no order."""
        return [n for n in os.listdir(self.ssh_dir) if ".bak-" in n]


class FieldTests(EditCase):
    def test_text_field_and_save(self):
        t = self.edit("web1")
        self.pick(t, "Address")
        self.type(t, "10.9.9.9")
        t.wait_for("10.9.9.9")
        self.assertEqual(self.text(), CONFIG)
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("10.0.0.5", "10.9.9.9"))
        with open(os.path.join(self.ssh_dir, self.backups()[0])) as f:
            self.assertEqual(f.read(), CONFIG)

    def test_bad_value_asks_again(self):
        t = self.edit("web1")
        self.pick(t, "Address")
        self.type(t, "a b")
        t.wait_for("can't contain spaces")
        self.type(t, "ab")
        self.save(t)
        self.assertIn("HostName ab\n", self.text())

    def test_checkbox_cycles(self):
        t = self.edit("bastion")
        row = "> Only offer these keys "
        self.pick(t, "Only offer these keys [-]", " ")
        t.wait_for(row + "[*] yes")
        t.send(" ", row + "[ ] no")
        t.send(" ", row + "[-]")
        t.send("  ", row + "[ ] no")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("b.example.com\n", "b.example.com\n  IdentitiesOnly no\n"))

    def test_unset(self):
        t = self.edit("web1")
        self.pick(t, "User", "x")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("  User deploy\n", ""))

    def test_choices(self):
        t = self.edit("bastion")
        self.pick(t, "Unknown host keys")
        self.pick(t, "( ) accept-new")
        self.save(t)
        self.assertIn("  StrictHostKeyChecking accept-new\n", self.text())

    @since(8, 6)
    def test_choice_with_custom_value(self):
        t = self.edit("bastion")
        self.pick(t, "Add keys to agent")
        self.pick(t, "Something else")
        self.type(t, "confirm 30m")
        self.save(t)
        self.assertIn("  AddKeysToAgent confirm 30m\n", self.text())

    def test_help_follows_the_selection(self):
        t = self.edit("bastion")
        hidden = m.unsupported(m.FIELDS)
        t.send("j", "> Note")
        for f in m.FIELDS:
            if f.key in hidden:
                continue
            t.send("j")
            screen = t.redraw()
            self.assertIn(f.help, screen)
            self.assertIn(f" {f.name} ", screen)
            for other in m.FIELDS:
                if other is not f:
                    self.assertNotIn(other.help, screen)

    def test_help_stays_while_editing(self):
        t = self.edit("bastion")
        for label in ("Address", "User", "Unknown host", "Private keys", "Local forwards"):
            self.pick(t, label)
            field = next(f for f in m.FIELDS if f.label.startswith(label))
            self.assertIn(field.help, t.redraw())
            self.assertNotIn("Tab section", t.screen())
            t.send("\x1b", "Tab section")

    def test_help_on_unknown_options(self):
        t = self.edit("a", "Host a\n  CertificateFile /1\n")
        self.pick(t, "CertificateFile", "")
        self.assertIn(m.describe("CertificateFile"), t.redraw())

    def test_help_gives_way_on_a_short_screen(self):
        t = self.edit("bastion")
        t.resize(10, 80)
        self.pick(t, "Keepalive misses")
        self.type(t, "7")
        t.wait_for("> Keepalive misses 7")

    def test_everything_is_on_one_form(self):
        t = self.edit("web1")
        t.resize(25, 80)
        t.wait_for("Private keys")
        screen = t.redraw()
        for text in ("Connection", "Address 10.0.0.5", "Authentication", "Private keys id_work"):
            self.assertIn(text, screen)

    def test_tab_moves_by_section(self):
        t = self.edit("web1")
        for row in ("Address", "Private keys", "Unknown host keys", "Local forwards", "Allocate a terminal",
                    "Add an option"):
            t.send("\t", "> " + row)
        t.send("\x1b[Z")  # vt100 has no shift-tab, so this only has to be harmless
        t.redraw()

    def test_popup_keeps_the_form_in_view(self):
        t = self.edit("web1")
        self.pick(t, "Address")
        t.wait_for("Esc cancel")
        self.assertIn("Keepalive misses", t.redraw())
        t.resize(30, 100)
        t.wait_for("Esc cancel")
        self.assertIn("Private keys", t.redraw())
        self.type(t, "10.1.1.1")
        t.wait_for("> Address 10.1.1.1")

    def test_popup_sits_next_to_its_row(self):
        t = self.edit("bastion")
        for label in ("Address", "Private keys"):  # below, then above
            self.pick(t, label)
            t.wait_for("Esc cancel")
            t.redraw()
            lines = t.lines()
            row = next(i for i, ln in enumerate(lines) if ln.startswith(" > " + label))
            edges = [i for i, ln in enumerate(lines) if "\u250c" in ln or "\u2514" in ln]
            self.assertIn(1, [abs(row - e) for e in edges])
            t.send("\x1b", "Tab section")

    def test_popup_does_not_wander(self):
        t = self.edit("bastion", "Host bastion\n  IdentityFile /1\n  IdentityFile /2\n")
        self.pick(t, "Private keys")
        t.wait_for("Esc cancel")

        def top() -> int:
            t.redraw()
            return next(i for i, ln in enumerate(t.lines()) if "\u250c" in ln)
        before = top()
        t.send("  j  ")
        self.assertEqual(top(), before)

    def test_next_row_stays_in_view(self):
        t = self.edit("a", "Host a\n  LogLevel INFO\n")
        self.pick(t, "LogLevel", "")
        self.assertIn("Add an option", t.screen())

    def test_partial_redraws_match_a_full_one(self):
        for term in ("vt100", "xterm-256color", "screen-256color"):
            keys, full, seen = "\x06\x02\t/too\x7f\x7f\rjjxu", self.edit("web1", TERM=term), []
            for key in keys:
                full.send(key)
                full.redraw()
                seen.append(full.lines())
            partial = self.edit("web1", TERM=term)
            for key, want in zip(keys, seen):
                partial.send(key)
                partial.until(lambda: partial.lines() == want, f"{term}, {key!r}: isn't\n" + "\n".join(want))

    def test_long_text_scrolls_in_its_box(self):
        t = self.edit("web1")
        self.pick(t, "Address")
        t.send("\x15" + "a" * 100 + "END")
        self.assertIn("aaaEND", t.redraw())
        self.assertTrue(any(ln.rstrip("\u2502").rstrip().endswith("aaaEND") and ln[-1] == "\u2502" for ln in t.lines() if ln))

    def test_inherited_values(self):
        t = self.edit("a", "User top\nHost a\n  Port 1\nHost *\n  Compression yes\n  User late\n")
        self.assertIn("User top, from top of file", t.redraw())
        self.assertIn("Compress traffic [-] yes, from Defaults", t.screen())

    def test_overridden_value_is_marked(self):
        t = self.edit("web", "Host w*\n  Port 1\nHost web\n  Port 2\n")
        self.assertIn("Port 2 ignored, see line 2", t.redraw())

    def test_save_from_the_form(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "23")
        t.wait_for("unsaved changes")
        t.send("s", "Save these changes?")
        t.send("y", "Saved")
        self.assertIn("Tab section", t.redraw())
        self.assertNotIn("unsaved changes", t.screen())
        self.assertIn("  Port 23\n", self.text())

    def test_save_preview_wraps_long_lines(self):
        t = self.edit("web1")
        self.pick(t, "Remote command")
        self.type(t, "echo " + "x" * 90 + " END")
        t.send("s", "Save these changes?")
        self.assertIn("END", t.redraw())
        self.assertNotIn("+++", t.screen())

    def test_two_edits_stay_in_their_block(self):
        text = "Host a\n  Port 22\n\nHost b\n  Port 22\n"
        t = self.edit("a", text)
        self.pick(t, "Address")
        self.type(t, "h")
        self.pick(t, "Port")
        self.type(t, "23")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Port 23\n  HostName h\n\nHost b\n  Port 22\n")

    def test_list_field(self):
        t = self.edit("bastion")
        self.pick(t, "Local forwards")
        for value in ("8080 localhost:80", "9090 localhost:90"):
            self.pick(t, "Add...")
            self.type(t, value)
            t.wait_for(value)
        self.pick(t, "8080", "d")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("b.example.com\n", "b.example.com\n  LocalForward 9090 localhost:90\n"))

    @needs_trailing_comments
    def test_editing_a_list_entry_keeps_its_line(self):
        t = self.edit("a", "Host a\n  localforward=1 h:1 # web\n  LocalForward 2 h:2\n")
        self.pick(t, "Local forwards")
        self.pick(t, "1 h:1")
        self.pick(t, "As text")
        self.type(t, "9 h:1")
        self.pick(t, "Use this forward")
        t.wait_for("9 h:1")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  localforward=localhost:9 h:1 # web\n  LocalForward 2 h:2\n")

    def test_users(self):
        t = self.edit("bastion")
        self.pick(t, "User")
        self.pick(t, "( ) deploy")
        t.wait_for("deploy")
        self.pick(t, "User")
        self.pick(t, "Someone else")
        self.type(t, "root")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("b.example.com\n", "b.example.com\n  User root\n"))

    def test_shadow_warning(self):
        t = self.edit("web", "Host w*\n  Port 1\nHost web\n  User x\n")
        self.pick(t, "Port")
        t.wait_for("line 2")
        self.type(t, "5")
        t.wait_for("Port 5 ignored, see line 2")


class KeyTests(EditCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.ssh_dir + "/work"], check=True)

    def test_first_key_offers_identities_only(self):
        t = self.edit("bastion")
        self.pick(t, "Private keys")
        t.wait_for("ED25519")
        self.pick(t, "[ ] work", " ")
        t.send("\r", "Only offer the chosen")
        t.send("y")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace(
            "b.example.com\n", "b.example.com\n  IdentityFile ~/.ssh/work\n  IdentitiesOnly yes\n"))

    @needs_trailing_comments
    def test_other_values_survive(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/%r # mine\n")
        self.pick(t, "Private keys")
        t.wait_for("[*] ~/.ssh/%r")
        self.pick(t, "[ ] work", " ")
        t.send("\r")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  IdentityFile ~/.ssh/%r # mine\n  IdentityFile ~/.ssh/work\n")

    def test_typed_path(self):
        t = self.edit("bastion")
        self.pick(t, "Private keys")
        self.pick(t, "Enter a path")
        self.type(t, "/opt/my key")
        t.wait_for("[*] /opt/my key")
        t.send("k\r", "Only offer the chosen")
        t.send("n")
        self.save(t)
        self.assertIn('  IdentityFile "/opt/my key"\n', self.text())
        self.assertNotIn("IdentitiesOnly", self.text())

    def test_missing_key_is_flagged(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/nope\n")
        self.pick(t, "Private keys", "")
        t.wait_for("nope not found")


class BlockTests(EditCase):
    def test_shared_block_and_rename(self):
        t = self.edit("web1", "Host web web1\n  User x\n")
        t.wait_for("Shared by: web, web1")
        self.pick(t, "Alias")
        self.type(t, "web web2")
        self.save(t)
        self.assertEqual(self.text(), "Host web web2\n  User x\n")

    def test_a_note_typed_as_the_alias(self):
        """The form opens on Alias, and a sentence there would turn one host into several."""
        t = self.edit("nas", "Host nas\n  User x\n")
        t.send("\r")
        self.type(t, "me on nas LAN")
        t.wait_for("Give this host 4 aliases?")
        t.send("c")  # back to what they typed
        t.wait_for("me on nas LAN")
        t.send("\r", "Give this host 4 aliases?")
        t.send("n", "Esc back")
        self.save(t)
        self.assertEqual(self.text(), "# me on nas LAN\nHost nas\n  User x\n")

    def test_a_note_that_starts_with_the_alias(self):
        t = self.edit("nas", "Host nas\n  User x\n")
        t.send("\r")
        self.type(t, "nas in the basement")
        t.wait_for("Give this host 4 aliases?")
        t.send("n", "Esc back")
        self.save(t)
        self.assertEqual(self.text(), "# nas in the basement\nHost nas\n  User x\n")

    def test_several_aliases_on_purpose(self):
        t = self.edit("nas", "# mine\nHost nas\n  User x\n")
        t.send("\r")
        self.type(t, "nas box")  # one more behind the one it has, that's no accident
        t.wait_for("Shared by: nas, box")
        t.send("\r")
        self.type(t, "nas")
        t.send("\r")
        self.type(t, "disk shelf")
        t.wait_for("Give this host 2 aliases?")
        self.assertNotIn("make it the note", t.redraw())  # there's one already
        t.send("y", "Shared by: disk, shelf")

    def test_rename_onto_another_host_is_refused(self):
        t = self.edit("bastion")
        self.pick(t, "Alias")
        self.type(t, "web1")
        t.wait_for("already on line 1")

    def test_rename_onto_an_included_host_is_refused(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n")
        t = self.edit("a", f"Include {inc}\nHost a\n")
        self.pick(t, "Alias")
        self.type(t, "db1")
        t.wait_for("db1 is already in ~/work")

    def test_new_name_gets_its_own_notes(self):
        t = self.edit("a", "Host w*\n  Port 1\nHost a\n  Port 2\n")
        self.assertNotIn("ignored", t.redraw())
        self.pick(t, "Alias")
        self.type(t, "web")
        t.wait_for("Port 2 ignored, see line 2")

    def test_add(self):
        t = self.start()
        t.send("a", "New host")
        t.wait_for("Alias")
        t.wait_for("not the address or the user")
        self.type(t, "web1")
        t.wait_for("already on line 1")
        self.type(t, "new")
        t.wait_for("> Address")
        self.save(t)
        self.assertIn("> new", t.redraw())
        self.assertEqual(self.text(), CONFIG.replace("Match user", "Host new\n\nMatch user"))

    def test_add_a_name_from_an_included_file(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\nHost a\n")
        t.send("a", "New host")
        self.type(t, "db1")
        t.wait_for("already in ~/work")

    def test_first_host_ever(self):
        t = self.start(None, "No hosts yet")
        t.send("a", "New host")
        self.type(t, "new")
        t.wait_for("Esc back")
        self.save(t)
        self.assertEqual(self.text(), "Host new\n")
        self.assertEqual(self.backups(), [])

    def test_delete(self):
        t = self.start()
        t.send("d", "Delete web1?")
        t.send("n", "bastion")
        self.assertIn("web1", t.redraw())
        t.send("d", "Delete web1?")
        t.send("y")
        self.assertNotIn("10.0.0.5", t.redraw())
        self.save(t)
        self.assertEqual(self.text(), CONFIG[CONFIG.index("Host bastion"):])

    def test_delete_one_alias_of_two(self):
        t = self.start("Host web web1\n  User x\n")
        self.pick(t, "web1", "d")
        t.wait_for("Remove web1?")
        t.send("n")
        self.assertNotIn("unsaved", t.redraw())
        self.assertIn("> web1", t.screen())
        t.send("d", "Remove web1?")
        t.send("y")
        self.save(t)
        self.assertEqual(self.text(), "Host web\n  User x\n")

    def test_include_inside_a_host(self):
        t = self.start("Host a\n  Include /nope/x\n")
        t.send("d", "also removes an Include")
        t.send("n")
        t.send("e", "Esc back")
        self.pick(t, "Include /nope/x")
        t.wait_for("read-only")

    def test_included_host_is_read_only(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n", 0o400)
        t = self.start(f"Include {inc}\nHost a\n")
        self.pick(t, "db1", "d")
        t.wait_for("~/work is read-only here")
        t.send("e", "Esc back")
        self.pick(t, "User", "x")
        t.wait_for("~/work is read-only here: you can't write there.")
        t.wait_for("admin")

    def test_match_is_read_only(self):
        t = self.start()
        self.pick(t, "Match user git", "d")
        t.wait_for("Match blocks are read-only.")

    def test_globals(self):
        t = self.start("User top\n\nHost a\n")
        t.send("g", "Top of file, beats every host")
        self.pick(t, "Port")
        self.type(t, "23")
        self.save(t)
        self.assertEqual(self.text(), "User top\n\nHost a\n\nHost *\n    Port 23\n")
        t.send("g", "Top of file")
        self.pick(t, "User", "x")
        self.save(t)
        self.assertNotIn("User", self.text())

    def test_overridden_global_warns(self):
        t = self.start("Compression yes\n\nHost a\n")
        t.send("g", "Top of file")
        self.pick(t, "Compress traffic [-]", " ")
        t.wait_for("line 1 already sets Compression")

    def test_looking_at_globals_changes_nothing(self):
        t = self.start("Host a\n")
        t.send("g", "Connection")
        t.send("\x1b", "q quit")
        self.assertNotIn("unsaved changes", t.redraw())


class OtherTests(EditCase):
    def add_other(self, t: Tui, name: str, value: str | None = None) -> None:
        """Pick an option that has no row, and with value also set it."""
        self.pick(t, "Add an option")
        self.type(t, name)
        if value is not None:
            self.type(t, value)

    def test_add_and_edit_unknown_option(self):
        t = self.edit("a", "Host a\n  CertificateFile /1\n  CertificateFile /2\n")
        self.pick(t, "CertificateFile /2")
        self.type(t, "/3")
        t.wait_for("/3")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  CertificateFile /1\n  CertificateFile /3\n")

    @needs_trailing_comments
    def test_editing_first_duplicate_stays_live(self):
        t = self.edit("a", "Host a\n  Ciphers aes128-ctr # live\n  Ciphers aes192-ctr\n")
        self.pick(t, "Ciphers aes128-ctr")
        self.type(t, "aes256-ctr")
        t.wait_for("aes256-ctr")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Ciphers aes256-ctr # live\n  Ciphers aes192-ctr\n")

    def test_headers_are_refused(self):
        t = self.edit("bastion")
        self.add_other(t, "Host")
        t.wait_for("can't add Host here")

    def test_bad_option_can_be_reverted_or_kept(self):
        t = self.edit("bastion")
        self.add_other(t, "Ciphers", "nope")
        t.wait_for("ssh doesn't accept this")
        t.wait_for("nope")
        t.send("r")
        self.assertNotIn("Ciphers", t.redraw())
        self.add_other(t, "Ciphers", "nope")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "Ciphers nope")
        t.send("\x1b", "q quit")
        t.send("s", "Can't save")
        self.assertEqual(self.text(), CONFIG)


class SaveTests(EditCase):
    def change(self, t: Tui) -> None:
        """From a form: change the port and go back to the list, without saving."""
        self.pick(t, "Port")
        self.type(t, "2222")
        t.wait_for("2222")
        t.send("\x1b", "q quit")
        t.wait_for("unsaved changes")

    def test_changed_underneath(self):
        t = self.edit("bastion")
        self.change(t)
        write(self.config, "Host theirs\n")
        t.send("s", "changed on disk")
        t.send("c", "q quit")
        self.assertEqual(self.text(), "Host theirs\n")
        t.send("s", "changed on disk")
        t.send("o", "Save these changes?")
        t.send("y", "Saved")
        self.assertIn("2222", self.text())
        with open(os.path.join(self.ssh_dir, self.backups()[0])) as f:
            self.assertEqual(f.read(), "Host theirs\n")

    def test_quit(self):
        t = self.edit("bastion")
        self.change(t)
        for no in ("c", "\x1b"):
            t.send("q", "Unsaved changes")
            t.send(no, "q quit")
            self.assertIn("unsaved changes", t.redraw())
        t.send("q", "Unsaved changes")
        t.send("d")
        self.assertEqual(t.wait_exit(), 0)
        self.assertEqual(self.text(), CONFIG)
        t = self.edit("bastion")
        self.change(t)
        t.send("q", "Unsaved changes")
        t.send("s", "Save these changes?")
        t.send("y")
        self.assertEqual(t.wait_exit(), 0)
        self.assertIn("2222", self.text())

    def test_backing_out_of_a_save(self):
        t = self.edit("bastion")
        self.change(t)
        for keys in ("s", "qs"):  # the second one must not quit either
            for no in ("n", "\x1b"):
                t.send(keys, "Save these changes?")
                t.send(no, "q quit")
                self.assertIn("unsaved changes", t.redraw())
                self.assertEqual(self.text(), CONFIG)
        self.assertEqual(self.backups(), [])

    def test_ctrl_c_in_a_form_asks(self):
        t = self.edit("bastion")
        self.pick(t, "Port")
        self.type(t, "2222")
        t.wait_for("2222")
        for no in ("c", "\x03"):
            t.send("\x03", "Unsaved changes")
            t.send(no, "Esc back")
            self.assertIn("Port 2222", t.redraw())
        t.send("\x03", "Unsaved changes")
        t.send("d")
        self.assertEqual(t.wait_exit(), 0)

    def test_connect_with_unsaved_changes(self):
        t = self.edit("bastion")
        self.change(t)
        for no in ("c", "\x1b", "yn"):  # the last one says no to the diff
            t.send("\r", "Save first?")
            t.send(no)
            self.assertIn("unsaved changes", t.redraw())
            self.assertEqual(t.connects(), [])
        t.send("\r", "Save first?")
        t.send("n")
        t.until(lambda: len(t.connects()) == 1, "no connect")
        t.wait_for("q quit")
        self.assertEqual(self.text(), CONFIG)
        t.send("\r", "Save first?")
        t.send("y", "Save these changes?")
        t.send("y")
        t.until(lambda: len(t.connects()) == 2, "no connect")
        self.assertIn("2222", self.text())

    def test_declined_match_exec_never_runs(self):
        marker = os.path.join(self.home, "marker")
        t = self.start(f'Host bastion\n  User x\nMatch exec "touch {marker}"\n', "[y/N]")
        t.send("n\r", "Not checked by ssh")
        t.send("e", "Esc back")
        self.change(t)
        t.send("s", "Save these changes?")
        self.assertIn("Not checked by ssh", t.redraw())
        t.send("y", "Saved")
        self.assertIn("2222", self.text())
        self.assertFalse(os.path.exists(marker))

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_failed_save_keeps_edits(self):
        t = self.edit("bastion")
        self.change(t)
        os.chmod(self.ssh_dir, 0o500)
        self.addCleanup(os.chmod, self.ssh_dir, 0o700)
        t.send("s", "Save these changes?")
        t.send("y", "Can't save")
        t.wait_for("unsaved changes")
        self.assertEqual(self.text(), CONFIG)
        t.send("qs", "Save these changes?")
        t.send("y", "Can't save")  # and no quitting
        self.assertIn("unsaved changes", t.redraw())
        os.chmod(self.ssh_dir, 0o700)
        t.send("s", "Save these changes?")
        t.send("y", "Saved")
        self.assertIn("2222", self.text())


if __name__ == "__main__":
    unittest.main()
