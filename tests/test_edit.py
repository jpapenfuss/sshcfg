import os
import re
import subprocess
import unittest

from helpers import load, write
from test_ui import CONFIG, UiCase

m = load()


class EditCase(UiCase):
    def pick(self, t, text, keys="\r"):
        """Walk down to the row starting with text, then press keys."""
        t.send("k" * 30)
        for _ in range(30):
            # not the tail of the previous row's --->
            if re.search(r"(?<!-)> " + re.escape(text), t.redraw()):
                return t.send(keys)
            t.send("j")
        raise AssertionError(f"no row {text!r}\n{t.screen()}")

    def type(self, t, text):
        t.send("\x15" + text + "\r")

    def field(self, t, group, label, keys="\r"):
        self.pick(t, group)
        t.pump(0.1)
        self.pick(t, label, keys)
        t.pump(0.1)

    def save(self, t):
        """Back out to the list and save."""
        for _ in range(5):
            if "HostName" in t.redraw() and "Q quit" in t.screen():
                break
            t.send("\x1b")
            t.pump(0.1)
        t.send("s", "Save these changes?")
        t.send("y", "Saved")

    def edit(self, host, text=CONFIG, **env):
        t = self.start(text, **env)
        self.pick(t, host, "e")
        t.wait_for("Host names" if "Defaults" not in host else "Connection")
        return t

    def backups(self):
        return [n for n in os.listdir(self.ssh_dir) if ".bak-" in n]


class FieldTests(EditCase):
    def test_text_field_and_save(self):
        t = self.edit("web1")
        self.field(t, "Connection", "Address")
        self.type(t, "10.9.9.9")
        t.wait_for("10.9.9.9")
        self.assertEqual(self.text(), CONFIG)
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("10.0.0.5", "10.9.9.9"))
        with open(os.path.join(self.ssh_dir, self.backups()[0])) as f:
            self.assertEqual(f.read(), CONFIG)

    def test_bad_value_asks_again(self):
        t = self.edit("web1")
        self.field(t, "Connection", "Address")
        self.type(t, "a b")
        t.wait_for("can't contain spaces")
        self.type(t, "ab")
        self.save(t)
        self.assertIn("HostName ab\n", self.text())

    def test_checkbox_cycles(self):
        t = self.edit("bastion")
        self.pick(t, "Authentication")
        self.pick(t, "[-] Only offer", " ")
        t.wait_for("[*] Only offer")
        t.send(" ", "[ ] Only offer")
        t.send(" ", "[-] Only offer")
        t.send("  ", "[ ] Only offer")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("b.example.com\n", "b.example.com\n  IdentitiesOnly no\n"))

    def test_unset(self):
        t = self.edit("web1")
        self.field(t, "Connection", "User", "u")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("  User deploy\n", ""))

    def test_choices(self):
        t = self.edit("bastion")
        self.field(t, "Host keys", "Unknown host keys")
        self.pick(t, "( ) accept-new")
        self.save(t)
        self.assertIn("  StrictHostKeyChecking accept-new\n", self.text())

    def test_choice_with_custom_value(self):
        t = self.edit("bastion")
        self.field(t, "Authentication", "Add keys to agent")
        self.pick(t, "Something else")
        self.type(t, "confirm 30m")
        self.save(t)
        self.assertIn("  AddKeysToAgent confirm 30m\n", self.text())

    def test_help(self):
        t = self.edit("bastion")
        self.field(t, "Connection", "Address", "?")
        t.wait_for("Real host name or IP")

    def test_two_edits_stay_in_their_block(self):
        text = "Host a\n  Port 22\n\nHost b\n  Port 22\n"
        t = self.edit("a", text)
        self.field(t, "Connection", "Address")
        self.type(t, "h")
        self.pick(t, "Port")
        self.type(t, "23")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Port 23\n  HostName h\n\nHost b\n  Port 22\n")

    def test_list_field(self):
        t = self.edit("bastion")
        self.field(t, "Forwarding", "Local forwards")
        for value in ("8080 localhost:80", "9090 localhost:90"):
            self.pick(t, "Add")
            self.type(t, value)
            t.wait_for(value)
        self.pick(t, "8080", "d")
        t.pump(0.2)
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("b.example.com\n", "b.example.com\n  LocalForward 9090 localhost:90\n"))

    def test_editing_a_list_entry_keeps_its_line(self):
        t = self.edit("a", "Host a\n  localforward=1 h:1 # web\n  LocalForward 2 h:2\n")
        self.field(t, "Forwarding", "Local forwards")
        self.pick(t, "1 h:1")
        self.type(t, "9 h:1")
        t.wait_for("9 h:1")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  localforward=9 h:1 # web\n  LocalForward 2 h:2\n")

    def test_users(self):
        t = self.edit("bastion")
        self.field(t, "Connection", "User")
        self.pick(t, "( ) deploy")
        t.wait_for("deploy")
        self.pick(t, "User")
        self.pick(t, "Someone else")
        self.type(t, "root")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("b.example.com\n", "b.example.com\n  User root\n"))

    def test_shadow_warning(self):
        t = self.edit("web", "Host w*\n  Port 1\nHost web\n  User x\n")
        self.field(t, "Connection", "Port")
        t.wait_for("line 2")
        self.type(t, "5")
        t.wait_for("line 2")


class KeyTests(EditCase):
    def setUp(self):
        super().setUp()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.ssh_dir + "/work"], check=True)

    def test_first_key_offers_identities_only(self):
        t = self.edit("bastion")
        self.field(t, "Authentication", "Identity files")
        t.wait_for("ED25519")
        self.pick(t, "[ ] work", " ")
        t.send("\r", "Only offer")
        t.send("y")
        t.pump(0.2)
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace(
            "b.example.com\n", "b.example.com\n  IdentityFile ~/.ssh/work\n  IdentitiesOnly yes\n"))

    def test_other_values_survive(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/%r # mine\n")
        self.field(t, "Authentication", "Identity files")
        t.wait_for("[*] ~/.ssh/%r")
        self.pick(t, "[ ] work", " ")
        t.send("\r")
        t.pump(0.2)
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  IdentityFile ~/.ssh/%r # mine\n  IdentityFile ~/.ssh/work\n")

    def test_typed_path(self):
        t = self.edit("bastion")
        self.field(t, "Authentication", "Identity files")
        self.pick(t, "Enter a path")
        self.type(t, "/opt/my key")
        t.wait_for("[*] /opt/my key")
        t.send("k\r", "Only offer")
        t.send("n")
        t.pump(0.2)
        self.save(t)
        self.assertIn('  IdentityFile "/opt/my key"\n', self.text())
        self.assertNotIn("IdentitiesOnly", self.text())

    def test_missing_key_is_flagged(self):
        t = self.edit("a", "Host a\n  IdentityFile ~/.ssh/nope\n")
        self.pick(t, "Authentication")
        t.wait_for("not found: nope")


class BlockTests(EditCase):
    def test_shared_block_and_rename(self):
        t = self.edit("web1", "Host web web1\n  User x\n")
        t.wait_for("Shared by: web, web1")
        self.pick(t, "Host names")
        self.type(t, "web web2")
        self.save(t)
        self.assertEqual(self.text(), "Host web web2\n  User x\n")

    def test_rename_onto_another_host_is_refused(self):
        t = self.edit("bastion")
        self.pick(t, "Host names")
        self.type(t, "web1")
        t.wait_for("already on line 1")

    def test_add(self):
        t = self.start()
        t.send("a", "New host")
        self.type(t, "web1")
        t.wait_for("already on line 1")
        self.type(t, "new")
        t.wait_for("Host names")
        self.save(t)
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
        t.wait_for("Host names")
        self.save(t)
        self.assertEqual(self.text(), "Host new\n")
        self.assertEqual(self.backups(), [])

    def test_delete(self):
        t = self.start()
        t.send("d", "HostName 10.0.0.5")
        t.send("n", "bastion")
        self.assertIn("web1", t.redraw())
        t.send("d", "HostName 10.0.0.5")
        t.send("y")
        t.pump(0.2)
        self.assertNotIn("web1", t.redraw())
        self.save(t)
        self.assertEqual(self.text(), CONFIG[CONFIG.index("Host bastion"):])

    def test_delete_one_alias_of_two(self):
        t = self.start("Host web web1\n  User x\n")
        self.pick(t, "web1", "d")
        t.wait_for("web1")
        t.send("y")
        t.pump(0.2)
        self.save(t)
        self.assertEqual(self.text(), "Host web\n  User x\n")

    def test_include_inside_a_host(self):
        t = self.start("Host a\n  Include /nope/x\n")
        t.send("d", "also removes an Include")
        t.send("n")
        t.pump(0.1)
        t.send("e", "Host names")
        self.pick(t, "Include /nope/x")
        t.wait_for("read-only")

    def test_included_host_is_read_only(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  User admin\n")
        t = self.start(f"Include {inc}\nHost a\n")
        self.pick(t, "db1", "d")
        t.wait_for("~/work")
        t.send("e", "Host names")
        self.field(t, "Connection", "User", "u")
        t.wait_for("read-only")
        t.wait_for("admin")

    def test_match_is_read_only(self):
        t = self.start()
        self.pick(t, "Match user git", "d")
        t.wait_for("read-only")

    def test_globals(self):
        t = self.start("User top\n\nHost a\n")
        t.send("g", "Top of file (overrides hosts)")
        self.field(t, "Connection", "Port")
        self.type(t, "23")
        self.save(t)
        self.assertEqual(self.text(), "User top\n\nHost a\n\nHost *\n    Port 23\n")
        t.send("g", "Top of file")
        self.pick(t, "Top of file")
        self.pick(t, "User", "u")
        t.pump(0.1)
        self.save(t)
        self.assertNotIn("User", self.text())

    def test_overridden_global_warns(self):
        t = self.start("Compression yes\n\nHost a\n")
        t.send("g", "Top of file")
        self.field(t, "Connection", "[-] Compress", " ")
        t.wait_for("line 1 already sets Compression")

    def test_looking_at_globals_changes_nothing(self):
        t = self.start("Host a\n")
        t.send("g", "Connection")
        t.send("\x1b", "Q quit")
        self.assertNotIn("[modified]", t.redraw())


class OtherTests(EditCase):
    def add_other(self, t, name, value=None):
        self.pick(t, "Other")
        self.pick(t, "Add")
        self.type(t, name)
        if value is not None:
            t.pump(0.1)
            self.type(t, value)

    def test_add_and_edit_unknown_option(self):
        t = self.edit("a", "Host a\n  CertificateFile /1\n  CertificateFile /2\n")
        self.pick(t, "Other")
        self.pick(t, "CertificateFile /2")
        self.type(t, "/3")
        t.wait_for("/3")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  CertificateFile /1\n  CertificateFile /3\n")

    def test_editing_first_duplicate_stays_live(self):
        t = self.edit("a", "Host a\n  LogLevel DEBUG # live\n  LogLevel QUIET\n")
        self.pick(t, "Other")
        self.pick(t, "LogLevel DEBUG")
        self.type(t, "INFO")
        t.wait_for("INFO")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  LogLevel INFO # live\n  LogLevel QUIET\n")

    def test_headers_are_refused(self):
        t = self.edit("bastion")
        self.add_other(t, "Host")
        t.wait_for("can't add Host here")

    def test_bad_option_can_be_reverted_or_kept(self):
        t = self.edit("bastion")
        self.add_other(t, "Prot", "22")
        t.wait_for("ssh doesn't accept this")
        t.wait_for("prot")
        t.send("r")
        t.pump(0.2)
        self.assertNotIn("Prot", t.redraw())
        self.pick(t, "Add")
        self.type(t, "Prot")
        t.pump(0.1)
        self.type(t, "22")
        t.wait_for("ssh doesn't accept this")
        t.send("k", "Prot")
        t.send("\x1b\x1b")
        t.wait_for("Q quit")
        t.send("s", "Can't save")
        self.assertIn("prot", t.screen())
        self.assertEqual(self.text(), CONFIG)


class SaveTests(EditCase):
    def change(self, t):
        self.field(t, "Connection", "Port")
        self.type(t, "2222")
        t.wait_for("2222")
        t.send("\x1b")
        t.pump(0.1)
        t.send("\x1b", "[modified]")

    def test_changed_underneath(self):
        t = self.edit("bastion")
        self.change(t)
        write(self.config, "Host theirs\n")
        t.send("s", "changed on disk")
        t.send("c", "Q quit")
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
        t.send("q", "Unsaved changes")
        t.send("c", "Q quit")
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

    def test_ctrl_c_in_a_form_asks(self):
        t = self.edit("bastion")
        self.field(t, "Connection", "Port")
        self.type(t, "2222")
        t.wait_for("2222")
        t.send("\x03", "Unsaved changes")
        t.send("c", "2222")
        t.send("\x03", "Unsaved changes")
        t.send("d")
        self.assertEqual(t.wait_exit(), 0)

    def test_connect_with_unsaved_changes(self):
        t = self.edit("bastion")
        self.change(t)
        t.send("\r", "Save first?")
        t.send("c")
        t.pump(0.2)
        self.assertEqual(t.connects(), [])
        t.send("\r", "Save first?")
        t.send("n")
        t.until(lambda: len(t.connects()) == 1, "no connect")
        t.wait_for("Q quit")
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
        t.send("e", "Host names")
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
        t.wait_for("[modified]")
        self.assertEqual(self.text(), CONFIG)
        os.chmod(self.ssh_dir, 0o700)
        t.send("s", "Save these changes?")
        t.send("y", "Saved")
        self.assertIn("2222", self.text())


if __name__ == "__main__":
    unittest.main()
