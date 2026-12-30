"""Port forwards: taking them apart, saying what they do, and the form."""
from __future__ import annotations

import os
import tempfile
import time
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, since, write
from test_edit import EditCase, needs_trailing_comments

m = load()
F = m.Forward
ESC = "\x1b"
WEB = "Host web1\n  LocalForward 8080 10.0.0.9:80\n"


def scene(**given: Any) -> m.Scene:
    """A Scene for web1 where nothing is special, except what's given."""
    base = dict(name="web1", uses=[], marked=False, shared=False, gateway=False, required=False, root=False,
                tunnel=False, unlink=False)
    return m.Scene(**{**base, **given})


def use(value: str, key: str = "localforward", host: str = "web2", counts: bool = False, edited: bool = False,
        nth: int = 0) -> m.Use:
    """A forward that host has."""
    block = doc(f"Host {host}\n  {key} {value}\n").blocks()[1]
    return m.Use(m.read_forward(key, value), value, key, nth, block, counts, edited)


class ReadTests(unittest.TestCase):
    GOOD = [
        ("localforward", "8080 h:80", F("local", "8080", host="h", to="80")),
        ("localforward", "*:8080 h:http", F("local", "8080", "*", host="h", to="http")),
        ("localforward", ":8080 h:80", F("local", "8080", "", host="h", to="80")),
        ("localforward", "[::1]:8080 [fe80::1%en0]:80", F("local", "8080", "::1", host="fe80::1%en0", to="80")),
        ("localforward", '"/tmp/a b" h:80', F("local", path="/tmp/a b", host="h", to="80")),
        ("localforward", "8080 /run/x.sock", F("local", "8080", to_path="/run/x.sock")),
        ("remoteforward", "0 h:80", F("remote", "0", host="h", to="80")),
        ("remoteforward", "/tmp/a /tmp/b", F("remote", path="/tmp/a", to_path="/tmp/b")),
        ("remoteforward", "localhost:1080", F("back", "1080", "localhost")),
        ("dynamicforward", "[::]:1080", F("socks", "1080", "::")),
    ]

    def test_and_back(self):
        for key, value, want in self.GOOD:
            with self.subTest(value):
                self.assertEqual(m.read_forward(key, value), want)
                self.assertEqual(m.forward_text(want), value)

    def test_the_port_ssh_would_use(self):
        for port, number in (("80", 80), ("0", 0), ("65535", 65535), ("65536", None), ("00000000080", 80), ("0" * 5000, 0),
                             ("9" * 5000, None), ("-1", None), ("", None), ("8o", None)):
            self.assertEqual(m.port_number(port), number, port[:20])

    def test_stays_text(self):
        for key, value in (("localforward", "8080"), ("localforward", "0 h:80"), ("localforward", "8080 ::1:80"),
                           ("localforward", "70000 h:80"), ("localforward", "8080 h:0"), ("localforward", "nosuch h:1"),
                           ("localforward", "/a:b h:80"), ("localforward", "/a\\:b h:80"), ("localforward", "8080 h"),
                           ("dynamicforward", "0"), ("dynamicforward", "/tmp/s"), ("dynamicforward", "1 h:1"),
                           ("remoteforward", "/tmp/s"), ("localforward", ""), ("localforward", "1 h:1 x"),
                           ("localforward", "\u0661 h:1")):
            with self.subTest(value):
                self.assertIsNone(m.read_forward(key, value))

    def test_unchanged_side_keeps_its_spelling(self):
        raw = "08080   [h]:http"
        was = m.read_forward("localforward", raw)
        self.assertEqual(m.forward_text(was._replace(port="9"), was, raw), "9 [h]:http")
        self.assertEqual(m.forward_text(was._replace(host="i"), was, raw), "08080 i:http")
        self.assertEqual(m.forward_text(was._replace(kind="back"), was, raw), "08080")


class SaysTests(unittest.TestCase):
    def test_says(self):
        for key, value, want in (
                ("localforward", "8080 10.0.0.9:80", "localhost:8080 here opens 10.0.0.9:80 as web1 sees it"),
                ("localforward", "8080 localhost:80", "localhost:8080 here opens port 80 on web1 itself"),
                ("localforward", "*:8080 h:80", "port 8080 here, open to your network, opens h:80 as web1 sees it"),
                ("localforward", "[::1]:1 [fe80::2]:2", "[::1]:1 here opens [fe80::2]:2 as web1 sees it"),
                ("localforward", "/a /b", "the socket /a here opens the socket /b on web1"),
                ("remoteforward", "9000 localhost:3000", "localhost:9000 on web1 opens port 3000 on this machine itself"),
                ("remoteforward", "0 h:1", "a free port on web1 opens h:1 as this machine sees it. "
                                           "ssh says which port when you connect"),
                ("remoteforward", "1080", "localhost:1080 on web1 is a SOCKS proxy. Programs that use it go out through "
                                          "this machine"),
                ("dynamicforward", "1080", "localhost:1080 here is a SOCKS proxy. Programs that use it go out through "
                                           "web1")):
            with self.subTest(value):
                self.assertEqual(m.forward_says(m.read_forward(key, value), scene()), want)


class TroubleTests(unittest.TestCase):
    def trouble(self, value: str, key: str = "localforward", skip: tuple[str, int] | None = None, **given: Any) -> str:
        """All the warnings about a forward in one string. given is for scene()."""
        return " ".join(m.forward_trouble(m.read_forward(key, value), scene(**given), skip))

    def test_nothing(self):
        self.assertEqual(self.trouble("8080 h:80"), "")
        self.assertEqual(self.trouble("8080 h:80", uses=[use("8081 h:80"), use("8080 h:1", "remoteforward")]), "")

    def test_low_ports(self):
        self.assertIn("8080 doesn't", self.trouble("80 h:80"))
        self.assertIn("only root", self.trouble("80 h:80", "remoteforward"))
        self.assertEqual(self.trouble("80 h:80", "remoteforward", root=True), "")

    def test_same_host(self):
        mine = [use("8080 a:1", counts=True, edited=True)]
        self.assertIn("already taken by 8080 a:1", self.trouble("8080 h:80", uses=mine))
        self.assertEqual(self.trouble("8080 h:80", uses=mine, skip=("localforward", 0)), "")
        self.assertIn("already taken by 8080 a:1 from Defaults",
                      self.trouble("8080 h:80", uses=[use("8080 a:1", host="*", counts=True)]))

    def test_other_host(self):
        text = self.trouble("8080 h:80", uses=[use("8080", "dynamicforward")])
        self.assertIn("web2 uses port 8080 here too", text)
        self.assertIn("Turn on Require forwards", text)
        self.assertNotIn("Require", self.trouble("8080 h:80", uses=[use("8080 h:1")], required=True))

    def test_different_addresses_get_along(self):
        for one, other, clash in (("127.0.0.1", "10.0.0.5", False), ("*", "10.0.0.5", True), ("0.0.0.0", "[::1]", False),
                                  ("localhost", "[::1]", True), ("[::]", "[::1]", True)):
            with self.subTest((one, other)):
                a, b = (m.read_forward("localforward", f"{x}:1 h:1") for x in (one, other))
                self.assertEqual((m.same_spot(a, b), m.same_spot(b, a)), (clash, clash))

    def test_who_can_use_it(self):
        self.assertIn("without a password", self.trouble("*:8080 h:80"))
        self.assertIn("has to allow that", self.trouble("*:8080 h:80", "remoteforward"))

    def test_sockets(self):
        self.assertIn("StreamLocalBindUnlink", self.trouble("/tmp/s h:80"))
        self.assertEqual(self.trouble("/tmp/s h:80", unlink=True), "")
        self.assertIn("doesn't know ~", self.trouble("8080 ~/s"))


class SceneTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def scene(self, text: str, config: str | None = "x") -> m.Scene:
        """What the app makes of host a."""
        app = m.App.__new__(m.App)
        app.doc, app.config_arg = doc(text), config
        app.sources = m.load_includes(app.doc, self.folder)[0]
        return app.forward_scene(next(b.index for b in app.doc.blocks() if "a" in b.patterns), "a")

    def test_gateway_ports_anywhere(self):
        for text, want in (
                ("Host a\n", False), ("Host a\n  GatewayPorts false\n", False), ("Host a\n  GatewayPorts No\n", False),
                ("Host a\n  GatewayPorts yes\n", True), ("Host a\n  GatewayPorts TRUE\n", True),
                ("Host a b\nHost b\n  GatewayPorts yes\n", True), ("Host a\nMatch all\n  GatewayPorts yes\n", True),
                ("CanonicalizeHostname yes\nHost a\nHost a.example.com\n  GatewayPorts yes\n", True),
                ("Host a\n  GatewayPorts no\nHost b\n  GatewayPorts yes\n", True),
                ("Host a\nHost b\n  Include x%h\n", True), ("Host a\n  Include nothing-here\n", False)):
            with self.subTest(text):
                self.assertIs(self.scene(text).gateway, want)

    def test_included_files(self):
        for body, want in (("Host b\n  GatewayPorts true\n", True), ("GatewayPorts no\n", False),
                           ("Include y%h\n", True)):
            path = write(os.path.join(self.folder, "inc"), body)
            with self.subTest(body):
                self.assertIs(self.scene(f"Host a\nHost c\n  Include {path}\n").gateway, want)

    def test_system_config(self):
        write(os.path.join(self.folder, "d", "local"), "GatewayPorts yes\n")
        path = write(os.path.join(self.folder, "ssh_config"), "Host *\n  Include d/*\n")
        with mock.patch.object(m, "system_config", lambda: path):
            self.assertTrue(self.scene("Host a\n", None).gateway)
            self.assertFalse(self.scene("Host a\n", "x").gateway)

    def test_true_is_yes(self):
        s = self.scene("Host a\n  ExitOnForwardFailure true\n  StreamLocalBindUnlink True\n  User True\n")
        self.assertEqual((s.required, s.unlink, s.root), (True, True, False))

    def test_only_a_line_without_an_address_is_unclear(self):
        f = m.read_forward("localforward", "1 h:1")
        self.assertIn("maybe open to your network", m.forward_says(f, scene(gateway=True)))
        self.assertIn("settles it", " ".join(m.forward_trouble(f, scene(gateway=True))))
        for key, value in (("localforward", "localhost:1 h:1"), ("remoteforward", "1 h:1"), ("localforward", "/a h:1")):
            f = m.read_forward(key, value)
            self.assertNotIn("network", m.forward_says(f, scene(gateway=True)))


class FormTests(EditCase):
    def list(self, row: str = "Local forwards", text: str = WEB, host: str = "web1") -> Tui:
        """In the popup with a host's forwards."""
        t = self.edit(host, text)
        self.pick(t, row)
        t.wait_for("Esc done")
        return t

    def fill(self, t: Tui, row: str, value: str) -> None:
        """Fill in one field of the form."""
        self.pick(t, row)
        t.wait_for("Enter accept")
        self.type(t, value)
        t.wait_for("Enter change")

    def test_list_says_what_they_do(self):
        t = self.list()
        t.wait_for("> 8080 10.0.0.9:80 port 8080 here opens 10.0.0.9:80 as web1 sees it")

    def test_new_one_from_scratch(self):
        t = self.list(text="Host web1\n")
        t.send("\r", "Fill in a form")
        t.send("\r", "Still needs port here, address there, port there")
        for ask, value in (("Port here", "8080"), ("Address there", "10.0.0.9"), ("Port there", "80")):
            t.wait_for(f"> {ask}")
            t.send("\r", "Enter accept")
            self.type(t, value)
        t.wait_for("> Add this forward")
        t.wait_for("localhost:8080 here opens 10.0.0.9:80 as web1 sees it")
        t.send("\r", "Esc done")
        self.save(t)
        self.assertEqual(self.text(), "Host web1\n    LocalForward localhost:8080 10.0.0.9:80\n")

    def test_common_one_gets_a_free_port(self):
        t = self.list(text="Host web1\n\nHost b\n  LocalForward 5432 h:5432\n")
        t.send("\rpostgres", "localhost:5433 here opens port 5432 on web1 itself")
        t.send("\r", "> Add this forward")
        t.send("\r", "Esc done")
        self.save(t)
        self.assertIn("LocalForward localhost:5433 localhost:5432\n", self.text())

    def test_https(self):
        """Below 1024 takes root, so it's another port here."""
        t = self.list(text="Host web1\n")
        t.send("\rhttps", "localhost:8443 here opens port 443 on web1 itself")
        t.send("\r", "> Add this forward")
        t.send("\r", "Esc done")
        self.save(t)
        self.assertIn("LocalForward localhost:8443 localhost:443\n", self.text())

    def test_every_common_one_can_be_reached(self):
        for size in ((24, 80), (10, 60)):
            with self.subTest(size):
                t = self.list(text="Host web1\n")
                if size != (24, 80):
                    t.resize(*size)
                t.send("\r", "> Fill in a form")
                for label, port in m.COMMON_FORWARDS:
                    t.send("\x0e", f"> {label} ")
                    self.assertRegex(t.redraw(), rf"> {label} +port {port}\b")

    def test_address_with_a_port(self):
        t = self.list(text="Host web1\n")
        t.send("\r\r", "Still needs")
        self.fill(t, "Address there", "[::1]:3000")
        t.wait_for("localhost:3000 here opens port 3000 on web1 itself")

    @needs_trailing_comments
    def test_change_one_part(self):
        t = self.list(text="Host web1\n  localforward=08080   [h]:http # x\n  LocalForward 2 b:2\n")
        t.send("\r", "> Port here")
        self.fill(t, "Port here", "9090")
        self.pick(t, "Use this forward")
        t.wait_for("Esc done")
        self.save(t)
        self.assertEqual(self.text(), "Host web1\n  localforward=localhost:9090 [h]:http # x\n  LocalForward 2 b:2\n")

    @since(7, 8)
    def test_looking_changes_nothing(self):
        t = self.list(text="Host web1\n  LocalForward 08080   [h]:http\n")
        t.send("\r", "> Port here")
        self.pick(t, "Use this forward")
        t.wait_for("Esc done")
        self.assertNotIn("unsaved", t.redraw())
        # there and back is no change either
        t.send("\r", "> Port here")
        self.fill(t, "Port here", "1")
        self.fill(t, "Port here", "08080")
        t.send(ESC, "Esc done")
        self.assertNotIn("unsaved", t.redraw())

    def test_only_this_machine(self):
        for value, keys, want in (("8080", ESC, "8080"), ("8080", "\r", "localhost:8080"),
                                  ("127.0.0.1:8080", "\r", "127.0.0.1:8080"), ("*:8080", "k\r", "localhost:8080")):
            with self.subTest(value, keys=keys):
                t = self.list(text=f"Host web1\n  LocalForward {value} h:80\n")
                t.send("\r", "> Port here")
                self.pick(t, "Who may use it")
                t.wait_for("Esc cancel")
                t.send(keys, "Enter change")
                t.wait_for(f"As text {want} h:80")
                if value == want:
                    t.send(ESC, "Esc done")
                    self.assertNotIn("unsaved", t.redraw())

    def unsure(self, text: str, says: str = "Maybe your network too") -> None:
        """Never claims it's private, and picking that makes it so."""
        t = self.list(text=text)
        self.assertNotIn("localhost:8080 here", t.redraw())
        t.send("\r", says)
        self.assertNotIn("Who may use it Only", t.redraw())
        self.pick(t, "Who may use it")
        self.pick(t, "( ) Only this machine")
        t.wait_for("As text localhost:8080 10.0.0.9:80")
        t.wait_for("Who may use it Only this machine")
        self.pick(t, "Use this forward")
        t.wait_for("Esc done")
        self.save(t)
        self.assertEqual(self.text(), text.replace(" 8080", " localhost:8080"))

    def test_gateway_ports_true(self):
        self.unsure(WEB + "\nHost *\n  GatewayPorts True\n")

    def test_gateway_ports_in_a_match_block(self):
        self.unsure("Match user git\n  GatewayPorts yes\n\n" + WEB)

    def test_gateway_ports_in_an_included_file(self):
        inc = write(os.path.join(self.home, "work"), "GatewayPorts true\n")
        self.unsure(f"Include {inc}\n\n" + WEB)

    def test_gateway_ports_for_the_other_alias(self):
        self.unsure("Host web1 b\n  LocalForward 8080 10.0.0.9:80\n\nHost b\n  GatewayPorts yes\n")

    def test_gateway_ports_for_the_full_name(self):
        self.unsure("CanonicalizeHostname yes\n\n" + WEB + "\nHost web1.example.com\n  GatewayPorts yes\n")

    def test_socket_to_port_is_private(self):
        t = self.list(text="Host web1\n  LocalForward /tmp/s h:80\n")
        t.send("\r", "> Socket here")
        self.fill(t, "Socket here", "9000")
        t.wait_for("As text localhost:9000 h:80")

    def test_to_a_proxy_and_back_is_private(self):
        t = self.list(text="Host web1\n  LocalForward /tmp/s h:80\n")
        t.send("\r", "> Socket here")
        self.pick(t, "Direction")
        self.pick(t, "( ) Use web1 as a proxy")
        t.wait_for("Still needs port here")
        self.fill(t, "Port here", "1080")
        t.wait_for("As text localhost:1080")
        self.pick(t, "Direction")
        self.pick(t, "( ) Open something")
        self.fill(t, "Address there", "h:80")
        t.wait_for("As text localhost:1080 h:80")

    def test_open_it_up(self):
        t = self.list()
        t.send("\r", "> Port here")
        self.pick(t, "Who may use it")
        self.pick(t, "( ) Anyone on your network")
        t.wait_for("without a password")
        t.send(ESC, "Use this forward?")
        t.send("y", "Esc done")
        self.save(t)
        self.assertIn("LocalForward *:8080 10.0.0.9:80\n", self.text())

    def test_other_direction_moves_the_line(self):
        t = self.list(text="Host web1\n  LocalForward 1080 h:80\n  Port 1\n")
        t.send("\r", "> Port here")
        self.pick(t, "Direction")
        self.pick(t, "( ) Let web1 use this machine")
        t.wait_for("localhost:1080 on web1 is a SOCKS proxy")
        self.pick(t, "Use this forward")
        t.wait_for("It's under Remote forwards now.")
        t.send("u", "Undid: Remote forwards on web1")
        t.wait_for("1080 h:80")
        t.send("\x12", "Redid")
        self.save(t)
        self.assertEqual(self.text(), "Host web1\n  Port 1\n  RemoteForward 1080\n")

    def test_port_0(self):
        t = self.list("Remote forwards", "Host web1\n  RemoteForward 9000 h:80\n")
        t.send("\r", "> Port there")
        self.fill(t, "Port there", "0")
        t.wait_for("a free port on web1 opens h:80")
        self.pick(t, "Direction")
        self.pick(t, "( ) Open something")
        t.wait_for("localhost:8080 here opens h:80")  # the server's 0 is no use here
        self.pick(t, "Port here")
        self.type(t, "0")
        t.wait_for("0 only works for a port on the server")

    def test_sockets(self):
        t = self.list()
        t.send("\r", "> Port here")
        self.fill(t, "Port here", "~/my sock")
        self.assertIn(f"the socket {self.home}/my sock here opens", t.redraw())
        self.pick(t, "Address there")
        self.type(t, "~/x")
        t.wait_for("ssh doesn't know ~ here")
        self.type(t, "/run/x.sock")
        t.wait_for("Socket there /run/x.sock")
        self.pick(t, "Use this forward")
        t.wait_for("Esc done")
        self.save(t)
        self.assertIn(f'LocalForward "{self.home}/my sock" /run/x.sock\n', self.text())

    def test_bad_paths(self):
        t = self.list()
        t.send("\r", "> Port here")
        self.pick(t, "Port here")
        for bad in ("$HOME", "/tmp/a:b", "/tmp/a\\b"):
            self.type(t, bad)
            t.wait_for("That path won't work. It needs a / and can't have a colon, quote or backslash.")
            t.send("\x15")
            t.redraw()

    def test_one_address_of_several(self):
        t = self.list()
        t.send("\r", "> Port here")
        self.pick(t, "Who may use it")
        self.pick(t, "Whoever can reach one of its addresses...")
        self.type(t, "192.168.1.5")
        t.wait_for("Enter change")
        self.pick(t, "Use this forward")
        t.wait_for("Esc done")
        t.send("\r", "> Port here")
        self.pick(t, "Who may use it")
        self.assertIn("> Whoever can reach 192.168.1.5...", t.redraw())
        t.send(ESC + ESC, "Esc done")
        self.save(t)
        self.assertEqual(self.text(), "Host web1\n  LocalForward 192.168.1.5:8080 10.0.0.9:80\n")

    def test_bad_answers(self):
        t = self.list()
        t.send("\r", "> Port here")
        self.pick(t, "Port here")
        for bad in ("70000", "x y", "nosuchservice"):
            self.type(t, bad)
            t.wait_for(f"{bad} isn't a port")
        t.send(ESC, "Enter change")
        self.pick(t, "Address there")
        for bad in ("http://h/", "a b"):
            self.type(t, bad)
            t.wait_for("That's not an address")
            t.send("\x15")
            t.redraw()

    def test_require_forwards_goes_along(self):
        t = self.list()
        t.send("\r", "> Port here")
        self.pick(t, "Require forwards")
        t.wait_for("[*] yes")
        self.pick(t, "Use this forward")
        t.wait_for("Esc done")
        self.save(t)
        self.assertEqual(self.text(), WEB + "  ExitOnForwardFailure yes\n")

    def test_what_it_can_not_show_stays_text(self):
        t = self.list("SOCKS proxies", "Host web1\n  DynamicForward /tmp/s\n")
        t.wait_for("/tmp/s only as text")
        t.send("\r", "Enter accept")
        self.type(t, "1080")
        t.wait_for("> 1080 port 1080 here is a SOCKS proxy")

    def test_defaults(self):
        t = self.start("Host a\n")
        t.send("g", "Esc back")
        self.pick(t, "Local forwards")
        t.send("\r8080:h:80", "Several hosts get this one")
        t.send("\r", "> Add...")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n\nHost *\n    LocalForward 8080 h:80\n")

    def test_a_line_for_several_hosts(self):
        for names, several in (("web1 web2", True), ("web1 web*", True), ("web1 !web2", False), ("web1", False)):
            with self.subTest(names):
                t = self.start(f"Host {names}\n  HostName h\n")
                self.pick(t, "web1", "e")
                t.wait_for("Esc back")
                self.pick(t, "Local forwards")
                t.send("\r8080:h:80", "8080 here opens h:80")
                self.assertEqual("Several hosts get this one" in t.redraw(), several)
                t.close()

    def marked(self, text: str) -> Tui:
        """In the popup with the local forwards of all hosts, marked."""
        t = self.start(text)
        t.send("*e", "marked hosts")
        self.pick(t, "Local forwards")
        t.wait_for("Esc done")
        return t

    def test_marked_hosts(self):
        t = self.marked("Host a\n  LocalForward 1080 h:80\n\nHost b\n  LocalForward 1080 h:80\n")
        t.send("\r", "> Port here")
        self.assertNotIn("Require forwards [", t.redraw())
        self.fill(t, "Port here", "9000")
        self.pick(t, "Use this forward")
        t.wait_for("on 2 hosts")
        t.send("\r", "> Port here")
        self.pick(t, "Direction")
        self.pick(t, "( ) Let the server reach")
        self.pick(t, "Use this forward")
        t.wait_for("Moved it to Remote forwards on 2 hosts")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  RemoteForward localhost:9000 h:80\n\nHost b\n  RemoteForward localhost:9000 h:80\n")

    def test_marked_hosts_with_different_ones_there(self):
        text = "Host a\n  LocalForward 1080 h:80\n  RemoteForward 1 h:1\n\nHost b\n  LocalForward 1080 h:80\n"
        t = self.marked(text)
        t.send("\r", "> Port here")
        self.pick(t, "Direction")
        self.pick(t, "( ) Let the server reach")
        self.pick(t, "Use this forward")
        t.wait_for("The marked hosts don't all have the same Remote forwards, so sshcfg can't move it there.")
        self.assertNotIn("unsaved", t.redraw())

    def test_small_screen(self):
        t = self.list(text=WEB + "\nHost web2\n  LocalForward 8080 h:1\n")
        t.resize(10, 60)
        t.send("\r", "> Port here")
        screen = t.redraw()
        self.assertIn("localhost:8080 here opens 10.0.0.9:80 as web1 sees it", screen)
        self.assertIn("web2 uses port 8080 here too", screen)

    def test_new_direction_stays_private(self):
        t = self.list("Remote forwards", "Host web1\n  RemoteForward 9000 h:80\n")
        t.send("\r", "Only the server itself")
        self.pick(t, "Direction")
        self.pick(t, "( ) Open something")
        t.wait_for("As text localhost:9000 h:80")

    def test_included_hosts_count(self):
        inc = write(os.path.join(self.home, "work"), "Host db1\n  DynamicForward 8080\n")
        self.list(text=WEB + f"\nHost *\n  Include {inc}\n").wait_for("db1 uses port 8080 here too")

    def test_fast_with_many_hosts(self):
        body = "".join(f"  LocalForward {n} h:1\n" for n in range(2000, 2010))
        d = doc("".join(f"Host h{n}\n  LocalForward {n + 3000} h:1\n" for n in range(1000)) + "Host a\n" + body)
        app = m.App.__new__(m.App)
        app.doc, app.sources = d, []
        block = d.blocks()[-1]
        start = time.perf_counter()
        s = app.forward_scene(block.index, "a")
        for value in m.get_values(block, "localforward"):
            m.forward_trouble(m.read_forward("localforward", value), s)
        self.assertLess(time.perf_counter() - start, 0.25)  # about 20 ms, but others may keep the machine busy
        self.assertEqual(len(s.uses), 1010)


if __name__ == "__main__":
    unittest.main()
