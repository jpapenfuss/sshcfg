"""Typing into pickers, filters and forms, the way fast hands do."""
from __future__ import annotations

import unittest
from unittest import mock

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
        before = t.redraw()
        t.send("j")
        t.until(lambda: t.screen() != before, "didn't move")
        self.assertNotIn("Jump through: j", t.screen())

    def choosing(self, typed: str, options: list[str], free: list[str] | None) -> int | None:
        """What choose() returns for some keys that come in all at once."""
        app, keys = m.App.__new__(m.App), iter(typed)
        app.layers = [mock.Mock(top=0), mock.Mock(top=0)]
        app.message = mock.Mock()
        app.held, app.spots, app.accent, app.dim = None, [], 0, 0
        with mock.patch.multiple(app, create=True, layer=mock.MagicMock(), box=lambda *_: (0, 0, 20, 40), bar=mock.Mock(), put=mock.Mock(),
                                 news=lambda _: False, let_go=mock.Mock(), ask=lambda _: next(keys), picked=(0, 0)):
            return app.choose("Pick", options, free=free)

    def test_j_and_then_a_name(self):
        for typed, options, free, want in (
                ("jweb\r", ["db", "web", "mail"], False, 1), ("jjmail\r", ["db", "web", "mail"], False, 2),
                ("jump1", ["web", "jump1"], False, 1), ("kweb\r", ["web", "k8s"], False, 0), ("kprod\x1b\x1b", ["web", "prod"], False, None),
                ("jweb", ["db", "web"], True, "jweb"), ("jroot", ["ops", "root"], True, "jroot"),
                ("joe", ["oracle", "root"], True, "joe"), ("jo", ["oracle", "root"], True, "jo")):
            with self.subTest(typed=typed, free=free):
                own: list[str] = []
                picked = self.choosing(typed + "\r", options, own if free else None)
                self.assertEqual(own[0] if own else picked, want)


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
