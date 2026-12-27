"""Typing into pickers, filters and forms, the way fast hands do."""
from __future__ import annotations

import unittest

from helpers import load
from test_edit import EditCase

m = load()
HOSTS = "Host web\n  HostName 10.0.0.1\nHost jump1\n  HostName h1\nHost k8s-gw\n  HostName h2\n"


class PickerTests(EditCase):
    def test_names_that_start_with_a_key_that_moves(self):
        for name in ("jump1", "k8s-gw"):
            t = self.edit("web", HOSTS)
            self.pick(t, "Jump through")
            t.wait_for("Enter select")
            t.send(name, f"Jump through: {name}")
            t.send("\r", "Enter change")
            t.send("\x1b", "Q quit")
            t.send("s", f"ProxyJump {name}")

    def test_a_user_nobody_has_yet(self):
        t = self.edit("web", HOSTS + "Host x\n  User root\n")
        self.pick(t, "User")
        t.wait_for("Enter select")
        t.send("jenkins", 'Use "jenkins"')

    def test_j_still_moves(self):
        t = self.edit("web", HOSTS)
        self.pick(t, "Jump through")
        t.wait_for("Enter select")
        before = [ln for ln in t.screen().split("\n") if "> " in ln]
        t.send("j")
        t.pump(0.2)
        self.assertNotEqual([ln for ln in t.screen().split("\n") if "> " in ln], before)


class FilterTests(EditCase):
    def test_an_edit_keeps_the_filter(self):
        t = self.start("Host a\n  User root\nHost b\n  User root\nHost c\n  User x\n")
        t.send("/user:root\t", "Filter: user:root")
        t.send("e", "> a")
        self.pick(t, "User")
        t.wait_for("Enter select")
        t.send("deploy", 'Use "deploy"')
        t.send("\r", "Enter change")
        t.send("\x1b", "a doesn't match the filter anymore")
        self.assertIn("Filter: user:root", t.screen())
        self.assertIn("> b", t.screen())


class FormTests(EditCase):
    def test_ctrl_c_asks_about_a_forward(self):
        t = self.edit("a", "Host a\n  HostName h\n  LocalForward 8080 localhost:80\n")
        self.pick(t, "Local forwards")
        t.wait_for("localhost:80")
        t.send("\r", "Port here")
        self.pick(t, "Port here")
        self.type(t, "9999")
        t.wait_for("9999")
        t.send("\x03", "Quit without this forward?")
        t.send("c", "Enter change")
        t.send("\x03", "Quit without this forward?")
        t.send("y")
        self.assertEqual(t.wait_exit(), 0)

    def test_letters_without_a_locale(self):
        t = self.start("Host a\n", LC_ALL="C")
        t.send("a", "New host")
        t.send("\x1b[200~ssh m\u00fcller@b\u00fcro.example.com\x1b[201~\r", "What it sets")
        t.send("\r", "Added")
        t.send("\x1b", "Q quit")
        t.send("s", "Save these changes?")
        t.send("y", "Saved")
        self.assertIn("User m\u00fcller", self.text())


if __name__ == "__main__":
    unittest.main()
