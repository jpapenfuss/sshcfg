"""Where one feature meets another."""
import os
import unittest

from helpers import doc, load, write
from test_edit import EditCase

m = load()


class HeadingTests(unittest.TestCase):
    def delete(self, text, name):
        d = doc(text)
        m.delete_block(d, next(b for b in d.blocks() if name in b.patterns))
        return d.to_bytes().decode()

    def test_headings_outlive_their_first_host(self):
        for heading in ("#### PROD ####\n", "# --- PROD ---\n", "########\n# PROD\n########\n"):
            self.assertEqual(self.delete(heading + "# ask Sam\nHost a\n  Port 1\n\nHost b\n", "a"), heading + "Host b\n")

    def test_headings_stay_apart(self):
        self.assertEqual(self.delete("#### A ####\nHost a\n\n#### B ####\nHost b\n", "a"),
                         "#### A ####\n\n#### B ####\nHost b\n")

    def test_notes_still_go(self):
        self.assertEqual(self.delete("# ask Sam\nHost a\n\nHost b\n", "a"), "Host b\n")

    def test_copying_leaves_the_heading(self):
        d = doc("#### PROD ####\nHost a\n")
        m.copy_host(d, d.blocks()[1], "b")
        self.assertEqual(d.to_bytes().decode().count("PROD"), 1)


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
        self.assertNotIn(" u ", next(l for l in t.lines() if "User" in l))  # looked again

    def test_v_leads_into_an_included_file(self):
        inc = write(os.path.join(self.home, "work"), "Host db\n  User admin\n")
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


if __name__ == "__main__":
    unittest.main()
