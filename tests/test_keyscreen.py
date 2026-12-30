"""The keys screen: what it knows about key files, and what it does with them."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from typing import Any
from unittest import mock

from helpers import Tui, doc, load, write
from test_edit import EditCase

m = load()


def keygen(path: str, kind: str = "ed25519", secret: str = "", *more: str) -> str:
    """Make a real key. secret is its passphrase. Returns path."""
    subprocess.run(["ssh-keygen", "-q", "-t", kind, "-N", secret, "-C", "me@home", "-f", path, *more], check=True,
                   stdin=subprocess.DEVNULL)
    return path


class Case(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home)
        self.ssh = self.home + "/.ssh"
        os.mkdir(self.ssh)
        patch = mock.patch.dict(os.environ, HOME=self.home, SSH_AUTH_SOCK="")
        patch.start()
        self.addCleanup(patch.stop)

    def fake(self, name: str) -> str:
        """A file that looks like a private key, but isn't a valid one. Returns its path."""
        return write(f"{self.ssh}/{name}", "-----BEGIN OPENSSH PRIVATE KEY-----\nxx\n")

    def scan(self, text: str = "", *included: str, listed: bool = True) -> dict[str, m.KeyFile]:
        """The keys it finds, by how the config spells them. included are the texts of included files."""
        d = doc(text)
        sources = [m.Source(f"{self.home}/inc{n}", doc(t), listed) for n, t in enumerate(included)]
        return {k.value: k for k in m.scan_keys(self.ssh, d, sources, m.host_rows(d, sources))}

    def uses(self, key: m.KeyFile) -> list[tuple[str, str]]:
        """Who uses it, and where they get it from."""
        return [(u.name, u.via) for u in key.uses.values()]


class ReadingTests(Case):
    def test_same_as_ssh_keygen(self):
        for kind, *more in (("ed25519",), ("rsa", "-b", "2048"), ("ecdsa", "-b", "384")):
            path = keygen(f"{self.ssh}/{kind}", kind, "", *more)
            bits, print_, comment, name = subprocess.run(
                ["ssh-keygen", "-lf", path + ".pub"], capture_output=True, text=True).stdout.split()
            key = m.load_public(path + ".pub")
            self.assertEqual((key.kind, key.print, key.comment), (f"{name.strip('()')} {bits}", print_, comment))

    def test_public_half_inside_a_private_key(self):
        for kind, secret, *more in (("ed25519", ""), ("ed25519", "hunter22"), ("rsa", "", "-b", "4096"), ("ecdsa", "hunter22", "-b", "521")):
            with self.subTest(kind=kind, secret=secret):
                path = keygen(f"{self.ssh}/{kind}{len(secret)}", kind, secret, *more)
                self.assertEqual(m.public_inside(path).text, m.load_public(path + ".pub").text)
        old = keygen(f"{self.ssh}/old", "rsa", "", "-m", "PEM")
        with open(path, "rb") as f:
            whole = f.read()
        for bad in (whole[:120], whole[:60] + b"!!" + whole[62:], b"", self.fake("x").encode()):
            self.assertIsNone(m.public_inside(write(f"{self.ssh}/bad", bad)))
        for none in (old, path + ".pub", self.fake("x"), self.ssh, self.ssh + "/gone"):
            self.assertIsNone(m.public_inside(none))

    def test_garbage_is_no_public_key(self):
        for text in ("", "x", "ssh-rsa", "ssh-rsa !!!", "ssh-rsa AAAA", "ssh-ed25519 AAAAB3NzaC1yc2E=", b"\xff\xfe \0"):
            self.assertIsNone(m.load_public(write(self.ssh + "/x.pub", text)), text)
        os.mkfifo(self.ssh + "/pipe")
        self.assertIsNone(m.load_public(self.ssh + "/pipe"))
        self.assertEqual(m.key_head(self.ssh + "/pipe"), b"")

    def test_passphrase(self):
        for kind, more in (("ed25519", ()), ("rsa", ()), ("rsa", ("-m", "PEM")), ("rsa", ("-m", "PKCS8"))):
            for secret in ("", "hunter22"):
                path = keygen(f"{self.ssh}/{kind}{len(more) and more[1]}{len(secret)}", kind, secret, *more)
                self.assertIs(m.has_passphrase(m.key_head(path)), bool(secret), path)

    def test_something_on_top_of_a_pem(self):
        """What openssl writes. ssh reads these, but nothing may be on top of its own format."""
        plain = keygen(self.ssh + "/plain", "rsa", "", "-b", "2048", "-m", "PEM")
        locked = keygen(self.ssh + "/locked", "rsa", "hunter22", "-b", "2048", "-m", "PEM")
        own = keygen(self.ssh + "/own")
        for path, key, secret in ((plain, True, False), (locked, True, True), (own, False, None)):
            with open(path) as f:
                text = f.read()
            for top in ("\n", "Bag Attributes\n    friendlyName: me\n" + "x" * 200 + "\n"):
                with self.subTest(path, top=top):
                    write(path, top + text)
                    os.chmod(path, 0o600)
                    self.assertIs(m.has_passphrase(m.key_head(path)), secret)
                    self.assertIs(path in [k.path for k in m.find_keys(self.ssh)], key)
                    if not secret:
                        run = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", path], capture_output=True)
                        self.assertIs(run.returncode == 0, key)

    def test_notes_about_keys_are_no_key(self):
        write(self.ssh + "/notes.md", "# Keys\n\n```\n-----BEGIN RSA PRIVATE KEY-----\nMIIE...\n```\n")
        self.assertEqual((m.find_keys(self.ssh), m.private_files(self.ssh)), ([], {}))

    def test_no_access_to_the_folder(self):
        os.chmod(self.ssh, 0o300)
        try:
            if not os.access(self.ssh, os.R_OK):  # root may
                self.assertEqual(m.find_keys(self.ssh), [])
        finally:
            os.chmod(self.ssh, 0o700)

    def test_damaged_by_copying(self):
        path = keygen(self.ssh + "/work")
        with open(path, "rb") as f:
            good = f.read()
        text = "Host a\n  IdentityFile ~/.ssh/work\n"
        self.assertEqual(self.scan(text)["~/.ssh/work"].state, "")
        write(path, good + b"# mine")
        self.assertEqual(self.scan(text)["~/.ssh/work"].state, "")
        for bad in (good.rstrip(b"\n"), good.replace(b"\n", b"\r\n")):
            write(path, bad)
            self.assertNotEqual(subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", path], capture_output=True).returncode, 0)
            self.assertEqual(self.scan(text)["~/.ssh/work"].state, "damaged")
            self.assertTrue(any("is damaged" in f.what for f in m.find_mistakes(doc(text), [], set())))

    def test_unknown_passphrase(self):
        for head in (b"", b"hello", b"-----BEGIN OPENSSH PRIVATE KEY-----\nxx", b"-----BEGIN RSA PRIVATE KEY-----\n",
                     b"-----BEGIN OPENSSH PRIVATE KEY-----\n!!!!"):
            self.assertIsNone(m.has_passphrase(head), head)

    def test_never_reads_more_than_the_start(self):
        path = keygen(self.ssh + "/work")
        self.assertEqual(len(m.key_head(path)), 100)
        real, opened = open, []

        def spy(name: str, *args: Any, **kw: Any) -> Any:
            opened.append((name, kw.get("buffering")))
            return real(name, *args, **kw)
        with mock.patch("builtins.open", spy):
            self.scan("Host a\n  IdentityFile ~/.ssh/work\n")
        self.assertEqual({b for n, b in opened if n == path}, {0})


class UseTests(Case):
    def test_own_defaults_and_shared(self):
        self.fake("work"), self.fake("all"), self.fake("spare")
        found = self.scan("Host a b\n  IdentityFile ~/.ssh/work\nHost *.x\n  IdentityFile ~/.ssh/work\n"
                          "Match user git\n  IdentityFile ~/.ssh/work\nHost *\n  IdentityFile ~/.ssh/all\n")
        self.assertEqual(self.uses(found["~/.ssh/work"]), [("*.x", ""), ("Match user git", ""), ("a", ""), ("b", "")])
        self.assertEqual(self.uses(found["~/.ssh/all"]), [("Defaults", ""), ("a", "Defaults"), ("b", "Defaults")])
        self.assertEqual(self.uses(found["~/.ssh/spare"]), [])
        self.assertEqual(list(found)[-1], "~/.ssh/spare")

    def test_included_files_count(self):
        self.fake("work")
        key = self.scan("Host a\n", "Host z\n  IdentityFile ~/.ssh/work\n")["~/.ssh/work"]
        self.assertEqual(self.uses(key), [("z", "")])
        # only read for some hosts, so no telling who, but not unused either
        key = self.scan("Host a\n", "Host z\n  IdentityFile ~/.ssh/work\n", listed=False)["~/.ssh/work"]
        self.assertEqual(self.uses(key), [("z in ~/inc0", "")])

    def test_other_spellings_are_the_same_key(self):
        path = self.fake("work")
        os.symlink(path, self.home + "/link")
        found = self.scan(f"Host a\n  IdentityFile {path}\nHost b\n  IdentityFile ~/link\n"
                          "Host c\n  IdentityFile %d/.ssh/./work\nHost d\n  IdentityFile \"~/.ssh/work\"\n")
        self.assertEqual([self.uses(k) for k in found.values()], [[(n, "") for n in "abcd"]])

    def test_name_from_the_host(self):
        self.fake("a.example.com"), self.fake("b"), self.fake("root@c"), self.fake("other")
        found = self.scan("Host a\n  HostName %h.example.com\nHost c\n  User root\nHost a b\n"
                          "  IdentityFile ~/.ssh/%h\nHost c\n  IdentityFile ~/.ssh/%r@%n\n")
        self.assertEqual({v: [n for n, _ in self.uses(k)] for v, k in found.items()},
                         {"~/.ssh/a.example.com": ["a"], "~/.ssh/b": ["b"], "~/.ssh/root@c": ["c"], "~/.ssh/other": []})
        self.assertEqual(self.scan("Host a\n  IdentityFile ~/%C\n")["~/%C"].state, "can't tell")

    def test_name_from_an_include_at_the_top(self):
        self.fake("root@a"), self.fake("deploy@a")
        write(self.ssh + "/first", "Host a\n  User root\n")
        d = doc("Include first\nHost a\n  User deploy\n  IdentityFile ~/.ssh/%r@%n\n")
        sources = m.load_includes(d, self.ssh)[0]
        found = {k.value: self.uses(k) for k in m.scan_keys(self.ssh, d, sources, m.host_rows(d, sources))}
        self.assertEqual(found, {"~/.ssh/root@a": [("a", "")], "~/.ssh/deploy@a": []})

    def test_standard_names(self):
        self.fake("id_ed25519"), self.fake("work")
        text = "Host a\nHost b\n  IdentityFile ~/.ssh/work\n"
        key = self.scan(text)["~/.ssh/id_ed25519"]
        self.assertEqual((key.standard, self.uses(key)), (True, [("a", "no key set")]))
        key = self.scan(text + "Host *\n  IdentityFile ~/.ssh/work\n")["~/.ssh/id_ed25519"]
        self.assertEqual((key.standard, self.uses(key)), (False, []))

    def test_none_is_not_a_key(self):
        self.assertEqual(self.scan("Host a\n  IdentityFile none\n"), {})

    def test_config_names_the_public_half(self):
        keygen(self.ssh + "/work")
        found = self.scan("Host a\n  IdentityFile ~/.ssh/work.pub\n")
        self.assertEqual([(k.value, k.half, self.uses(k)) for k in found.values()], [("~/.ssh/work", True, [("a", "")])])

    def test_quick_with_a_thousand_hosts(self):
        text = "".join(f"Host h{n}\n  HostName 10.0.0.{n}\n  IdentityFile ~/.ssh/k{n % 50}\n\n" for n in range(1000))
        for n in range(50):
            self.fake(f"k{n}")
        d = doc(text + "Host *\n  IdentityFile ~/.ssh/k0\n")
        rows, start = m.host_rows(d, []), time.process_time()
        m.scan_keys(self.ssh, d, [], rows)
        self.assertLess(time.process_time() - start, 0.4)


class StateTests(Case):
    def state(self, value: str) -> tuple[str, bool]:
        """What's wrong with a key, and whether it can fix that."""
        key = next(iter(self.scan(f"Host a\n  IdentityFile {value}\n").values()))
        return key.state, key.fixable

    def test_what_is_wrong(self):
        self.assertEqual(self.state("~/.ssh/gone"), ("not found", False))
        self.assertEqual(self.state("work"), ("no folder", False))
        self.assertEqual(self.state("~nobody-by-that-name/key"), ("can't work", False))
        self.assertEqual(self.state("~/.ssh"), ("a folder", False))
        self.assertEqual(self.state(write(self.home + "/text", "hello")), ("not a key", False))
        self.assertEqual(self.state(write(self.home + "/x.ppk", "PuTTY-User-Key-File-3: x")), ("not a key", False))
        path = keygen(self.home + "/work")
        self.assertEqual(self.state(path), ("", False))
        os.chmod(path, 0o644)
        self.assertEqual(self.state(path), ("open to others", True))
        os.remove(path)
        self.assertEqual(self.state(path), ("only the .pub", False))
        self.assertEqual(self.state(path + ".pub"), ("only the .pub", False))

    @unittest.skipIf(os.getuid() == 0, "root can read everything")
    def test_unreadable(self):
        path = keygen(self.home + "/work")
        os.chmod(path, 0)
        self.assertEqual(self.state(path), ("can't be read", True))


TEXT = """\
Host web1
  IdentityFile ~/.ssh/id_work

Host web2
  IdentityFile ~/.ssh/id_work

Host db1
  IdentityFile ~/.ssh/gone

Host bare
"""


class ScreenTests(EditCase):
    def setUp(self):
        super().setUp()
        self.key = keygen(self.ssh_dir + "/id_work", "ed25519", "hunter22")
        keygen(self.ssh_dir + "/spare")

    def keys(self, text: str = TEXT, before: str = "", **env: str) -> Tui:
        """On the keys screen. before are keys to press in the list first."""
        t = self.start(text, **env)
        t.send(before + "K", "> Keys")
        return t

    def agent(self) -> str:
        """Start an ssh-agent of our own. Returns its socket."""
        sock = self.home + "/agent"
        proc = subprocess.Popen(["ssh-agent", "-D", "-a", sock], stdout=subprocess.DEVNULL)

        def stop() -> None:
            proc.send_signal(signal.SIGTERM)
            proc.wait()
        self.addCleanup(stop)
        end = time.monotonic() + 5
        while not os.path.exists(sock) and time.monotonic() < end:
            time.sleep(0.02)
        return sock

    def held(self, sock: str) -> str:
        """The public keys in that agent."""
        return subprocess.run(["ssh-add", "-L"], env={**os.environ, "SSH_AUTH_SOCK": sock}, capture_output=True,
                              text=True).stdout

    def test_list(self):
        t = self.keys()
        screen = t.redraw()
        for text in ("> id_work ED25519 256 web1, web2", "Not used by any host", "Missing", "not found",
                     "SHA256:", "me@home", "Has a passphrase.", "No ssh-agent is running"):
            self.assertIn(text, screen)
        self.pick(t, "spare", "")
        t.wait_for("No passphrase")
        t.wait_for("No host in your config uses it")
        t.send("\x1b", "Enter connect")

    def test_small_k_still_moves(self):
        t = self.start(TEXT)
        t.send("jk")
        self.assertNotIn("> Keys", t.redraw())

    def test_no_keys(self):
        t = self.start("Host a\n")
        for name in os.listdir(self.ssh_dir):
            if name.startswith(("id_work", "spare")):
                os.remove(os.path.join(self.ssh_dir, name))
        t.send("K", "No private keys in ~/.ssh")
        t.send("ahf\r", "Esc back")
        t.send("\x1b", "Enter connect")

    def test_go_to_a_host(self):
        t = self.keys()
        t.send("\r", "Hosts with id_work")
        t.send("jj\r", "Enter connect")
        self.assertIn("> web2", t.redraw())

    def test_mark_them_all(self):
        t = self.keys(before="jjj ")
        t.send("\r", "Mark all 2")
        t.send("\r", "2 marked")
        t.wait_for("1 other got unmarked")

    def test_use_for_a_host(self):
        t = self.keys()
        t.send("h", "Use id_work for")
        t.send("/bare\r")
        t.send("\r", "Only offer this key?")
        t.send("y", "u undoes both")
        self.assertIn("web1, web2, bare", t.redraw())
        t.send("u", "Undid")
        t.send("\x12", "Redid")
        self.save(t)
        self.assertEqual(self.text(), TEXT + "    IdentityFile ~/.ssh/id_work\n    IdentitiesOnly yes\n")

    def test_add_or_replace(self):
        for answer, want in (("a", "gone\n  IdentityFile ~/.ssh/id_work\n"), ("r", "id_work\n")):
            t = self.keys(before="jj ")
            t.send("h", "Use id_work for 1 host?")
            t.send("y", "Add or replace?")
            t.send(answer, "u undoes it")
            self.save(t)
            self.assertIn("Host db1\n  IdentityFile ~/.ssh/" + want, self.text())
            t.close()

    def test_who_has_it_already(self):
        t = self.keys(before="  ")
        t.send("h", "all use id_work already")
        t.send("\x1b", "2 marked")
        self.assertEqual(self.text(), TEXT)

    def test_missing_key_cant_be_used(self):
        t = self.keys()
        self.pick(t, "gone", "h")
        t.wait_for("gone can't be used")

    def test_fix_permissions(self):
        os.chmod(self.key, 0o644)
        t = self.keys()
        t.wait_for("open to others")
        t.send("f", "Fix permissions?")
        t.send("n")
        t.redraw()
        self.assertEqual(os.stat(self.key).st_mode & 0o777, 0o644)
        t.send("f", "Fix permissions?")
        t.send("y", "It was 644")
        self.assertEqual(os.stat(self.key).st_mode & 0o777, 0o600)
        self.assertNotIn("open to others", t.redraw())
        t.send("f", "Nothing to fix")

    def test_install_a_key_without_a_file(self):
        t = self.keys("Host web1\n\nHost *\n  IdentityFile ~/.ssh/key_%h\n  IdentityFile loose_key\n")
        t.resize(30, 120)
        for name, why in (("key_%h", "Only ssh knows which file this is. The name depends on the host."),
                          ("loose_key", "ssh looks for it in the folder you run it from. It needs the whole "
                                        "path.")):
            self.pick(t, name, "y")
            t.wait_for(f"{name} can't be installed on a server. {why}")
            self.assertNotIn("..", t.screen())

    def test_agent(self):
        sock = self.agent()
        t = self.keys(SSH_AUTH_SOCK=sock)
        t.wait_for("holds no keys")
        t.send("a", "Enter passphrase")
        t.send("hunter22\r", "Added id_work")
        t.wait_for("ED25519 256 yes")
        self.assertIn("me@home", self.held(sock))
        t.send("a", "Took id_work out")
        self.assertNotIn("me@home", self.held(sock))
        self.assertTrue(os.path.exists(self.key))

    def test_wrong_passphrase(self):
        t = self.keys(SSH_AUTH_SOCK=self.agent())
        t.send("a", "Enter passphrase")
        t.send("nope\r", "Bad passphrase")
        t.send("\r", "Press any key")
        t.send("x", "didn't take it")

    def test_key_without_a_pub(self):
        os.remove(self.ssh_dir + "/spare.pub")
        sock = self.agent()
        t = self.keys(SSH_AUTH_SOCK=sock)
        self.pick(t, "spare", "a")
        t.wait_for("Added spare")
        t.wait_for("spare ED25519 256 yes")
        t.send("a", "Took spare out")
        self.assertNotIn("ssh-", self.held(sock))

    def test_counts_keys_from_elsewhere(self):
        sock = self.agent()
        env = {**os.environ, "SSH_AUTH_SOCK": sock}
        other = keygen(self.home + "/other")
        subprocess.run(["ssh-keygen", "-q", "-s", self.ssh_dir + "/spare", "-I", "x", "-n", "me", other + ".pub"],
                       check=True, stderr=subprocess.DEVNULL)
        subprocess.run(["ssh-add", "-q", other], env=env, check=True, capture_output=True)
        self.assertEqual(len(self.held(sock).splitlines()), 2)  # its certificate too, which isn't another key
        t = self.keys(SSH_AUTH_SOCK=sock)
        t.wait_for("holds 1 key, 1 not from this list.")

    def test_agent_from_the_defaults(self):
        sock = self.agent()
        t = self.keys(TEXT + f"\nHost *\n  IdentityAgent {sock}\n")
        t.wait_for("holds no keys")

    def test_agent_from_an_included_file(self):
        """ssh goes by where the Include is, not by which file it's in."""
        there = write(self.home + "/inc", "Host *\n  IdentityAgent /included\n")
        d = doc(f"Include {there}\n\nHost *\n  IdentityAgent /main\n")
        order = m.Order(d, "config", m.load_includes(d, self.ssh_dir)[0])
        self.assertEqual(m.App.key_agent(mock.Mock(main=d, near=order.near)), ("/included", ""))

    def test_agent_that_depends_on_the_host(self):
        """With no host to fill in, a path made up from %h is one ssh never opens."""
        by_host = "Agent socket in your defaults depends on the host, so no agent is shown."
        unknown = "Can't tell which ssh-agent your defaults mean."
        for value, want in (("/agents/%h.sock", ("", by_host)), ("/agents/%r@%n.sock", ("", by_host)),
                            ("/agents/%p", ("", by_host)), ("/agents/%C.sock", ("", by_host)),
                            ("/agents/%%h.sock", ("/agents/%h.sock", "")), ("/agents/%i", (f"/agents/{os.getuid()}", "")),
                            ("/agents/%Z", ("", unknown)), ("$SSHCFG_NOT_SET_ANYWHERE", ("", unknown))):
            d = doc(f"Host *\n  IdentityAgent {value}\n")
            order = m.Order(d, "config", [])
            self.assertEqual(m.App.key_agent(mock.Mock(main=d, near=order.near)), want, value)

    def test_agent_that_depends_on_the_host_on_screen(self):
        t = self.keys(TEXT + "\nHost *\n  IdentityAgent ~/.agents/%h.sock\n", SSH_AUTH_SOCK=self.agent())
        t.wait_for("Agent socket in your defaults depends on the host")
        self.assertNotIn("~", t.lines()[1])  # fits the line it has
        t.send("a")
        self.assertNotIn("start the program", t.redraw())

    def test_dead_agent_from_the_defaults(self):
        t = self.keys("Host a\n\nHost *\n  IdentityAgent ~/gone.sock\n", SSH_AUTH_SOCK=self.agent())
        t.send("a", "start the program that belongs to")

    def test_in_the_agent_without_a_pub(self):
        sock = self.agent()
        for end in ("", ".pub"):
            os.remove(self.ssh_dir + "/spare" + end)
        # this format doesn't have it inside, and ssh-keygen can't work it out either while it's locked
        os.remove(keygen(self.ssh_dir + "/spare", "rsa", "hunter22", "-m", "PEM") + ".pub")
        # in there it goes by the path it was added with, and this isn't a whole one
        ask = write(self.home + "/ask", "#!/bin/sh\necho hunter22\n", 0o700)
        subprocess.run(["ssh-add", "-q", "spare"], check=True, capture_output=True, cwd=self.ssh_dir, stdin=subprocess.DEVNULL,
                       env={**os.environ, "SSH_AUTH_SOCK": sock, "SSH_ASKPASS": ask, "SSH_ASKPASS_REQUIRE": "force", "DISPLAY": "x"},
                       start_new_session=True)
        t = self.keys(SSH_AUTH_SOCK=sock)
        self.pick(t, "spare", "a")
        t.wait_for("Enter passphrase")
        t.send("hunter22\r")
        t.wait_for("can't take it out again")

    def test_new_key_outside_of_ssh(self):
        os.mkdir(self.home + "/keys", 0o700)  # or it asks about the folder first
        t = self.keys()
        t.send("n", "File name")
        self.type(t, "~/keys/id_new")
        t.wait_for("Type of key")
        t.send("\r", "Comment")
        t.send("\r")
        for ask in (b"Enter passphrase", b"same passphrase"):
            t.until(lambda: ask in t.out, ask.decode())
            t.pump(0.3)
            t.send("\r")
        t.wait_for("Made ")
        t.send("h", "Use id_new for")

    def test_picker_and_a_percent_in_the_name(self):
        for end in ("", ".pub"):
            os.rename(self.ssh_dir + "/spare" + end, self.ssh_dir + "/100%ok" + end)
        t = self.start("Host a\n\nHost *\n  IdentitiesOnly yes\n")
        t.send("e", "Esc back")
        self.pick(t, "Private keys")
        t.wait_for("New key")
        t.send("\r", "100%%ok")
        self.assertNotIn("Only offer the chosen", t.redraw())  # it's in the defaults already
        self.pick(t, "Private keys")
        t.wait_for("[*] 100%ok")

    def test_picker_ticks_a_key_it_has(self):
        t = self.start("Host a\n  IdentityFile ~/.ssh/id_work\n")
        t.send("e", "Esc back")
        self.pick(t, "Private keys")
        t.wait_for("New key")
        t.send("jj\r", "Path to")
        t.send("id_work\r", "[*] id_work")
        self.assertEqual(t.redraw().count("[*] "), 1)

    def test_a_certificate_goes_out_with_its_key(self):
        path, ca = keygen(self.ssh_dir + "/id_cert"), keygen(self.home + "/ca")

        def sign(name: str) -> None:
            subprocess.run(["ssh-keygen", "-q", "-s", ca, "-I", name, "-n", "me", path + ".pub"], check=True, stdin=subprocess.DEVNULL)
        sign("day1")
        sock = self.agent()
        t = self.keys("Host a\n  IdentityFile ~/.ssh/id_cert\n", SSH_AUTH_SOCK=sock)
        self.pick(t, "id_cert", "a")
        t.wait_for("Added id_cert")
        self.assertEqual(len(self.held(sock).splitlines()), 2)
        sign("day2")  # the agent still has the old one
        t.send("a", "Took id_cert out")
        self.assertIn("no identities", self.held(sock))

    def test_never_says_its_out_without_looking(self):
        public = m.PublicKey("ED25519 256", "SHA256:x", "", "ssh-ed25519 AAAA")
        key = mock.Mock()
        key.name = "id_a"
        for lists, status in (([([], "Can't reach your ssh-agent.")], 0), ([([public], ""), ([], "Your ssh-agent doesn't answer.")], 0),
                              ([([public], ""), ([public], "")], 0), ([([], ""), ([], "")], 1)):
            with mock.patch.object(m, "agent_keys", side_effect=lists), \
                    mock.patch.object(m.subprocess, "run", return_value=mock.Mock(returncode=status, stderr="")):
                said, good = m.App.agent_drop(mock.Mock(), key, public, "/x")
            self.assertFalse(good, said)
            self.assertNotIn("Took", said)

    def test_somebody_elses_pub_twice(self):
        path, spare = keygen(self.ssh_dir + "/id_a"), keygen(self.home + "/b")
        os.replace(spare + ".pub", path + ".pub")
        sock = self.agent()
        t = self.keys("Host a\n  IdentityFile ~/.ssh/id_a\n", SSH_AUTH_SOCK=sock)
        self.pick(t, "id_a", "a")
        t.wait_for("Added id_a, but id_a.pub belongs to another key")
        t.send("a", "Took id_a out")
        self.assertIn("no identities", self.held(sock))

    def add(self, sock: str, path: str) -> str:
        """Put a key without a passphrase in the agent. Returns what it lists for it, from the .pub."""
        with open(path + ".pub") as f:
            text = f.read().split()[1]
        subprocess.run(["ssh-add", "-q", path], env={**os.environ, "SSH_AUTH_SOCK": sock}, check=True, capture_output=True)
        return text

    def two_in_the_agent(self, *more: str) -> tuple[Tui, str, str, str]:
        """id_a and id_b, both in the agent, and id_a.pub is a copy of id_b.pub. With the socket and what it has for each."""
        sock = self.agent()
        a, b = (self.add(sock, keygen(f"{self.ssh_dir}/{name}", *more)) for name in ("id_a", "id_b"))
        shutil.copy(self.ssh_dir + "/id_b.pub", self.ssh_dir + "/id_a.pub")
        return self.keys("Host a\n  IdentityFile ~/.ssh/id_a\n", SSH_AUTH_SOCK=sock), sock, a, b

    def test_a_copied_pub_doesnt_take_the_other_key_out(self):
        for more in ((), ("rsa", "", "-m", "PEM")):
            with self.subTest(more=more):
                t, sock, a, b = self.two_in_the_agent(*more)
                self.pick(t, "id_a", "a")
                t.wait_for("Took id_a out")
                self.assertNotIn(a, self.held(sock))
                self.assertIn(b, self.held(sock))
                t.wait_for("id_a.pub belongs to another key")  # the help at the bottom
                t.send("a", "Added id_a, but id_a.pub belongs to another key")
                self.assertIn(a, self.held(sock))
                self.pick(t, "id_b", "a")
                t.wait_for("Took id_b out")
                self.assertNotIn(b, self.held(sock))
                for name in ("id_a", "id_a.pub", "id_b", "id_b.pub"):
                    os.remove(f"{self.ssh_dir}/{name}")

    def test_a_locked_key_with_a_copied_pub(self):
        sock = self.agent()
        keygen(self.ssh_dir + "/id_a", "rsa", "hunter22", "-m", "PEM")
        b = self.add(sock, keygen(self.ssh_dir + "/id_b"))
        shutil.copy(self.ssh_dir + "/id_b.pub", self.ssh_dir + "/id_a.pub")
        t = self.keys(SSH_AUTH_SOCK=sock)
        self.pick(t, "id_a", "a")
        t.wait_for("id_a.pub and id_b.pub are the same")
        self.assertIn(b, self.held(sock))

    def test_a_copied_pub_when_only_the_other_is_in(self):
        sock = self.agent()
        keygen(self.ssh_dir + "/id_a", "rsa", "", "-m", "PEM")
        b = self.add(sock, keygen(self.ssh_dir + "/id_b"))
        shutil.copy(self.ssh_dir + "/id_b.pub", self.ssh_dir + "/id_a.pub")
        t = self.keys(SSH_AUTH_SOCK=sock)
        self.pick(t, "id_a", "a")
        t.wait_for("id_a isn't. Press a to add it")
        self.assertIn(b, self.held(sock))

    def test_one_key_in_two_formats(self):
        for pub in (False, True):
            with self.subTest(pub=pub):
                path = keygen(self.ssh_dir + "/id_rsa", "rsa")
                shutil.copy(path, path + ".pem")
                shutil.copy(path + ".pub", path + ".pem.pub")
                subprocess.run(["ssh-keygen", "-q", "-p", "-m", "PEM", "-P", "", "-N", "", "-f", path + ".pem"], check=True, capture_output=True)
                sock = self.agent()
                text = self.add(sock, path + ".pem")
                if not pub:
                    os.remove(path + ".pem.pub")
                t = self.keys(SSH_AUTH_SOCK=sock)
                self.pick(t, "id_rsa.pem", "a")
                t.wait_for("Took id_rsa.pem out")
                self.assertNotIn(text, self.held(sock))
                for end in ("", ".pub", ".pem") + (".pem.pub",) * pub:
                    os.remove(path + end)

    def test_a_copy_of_the_pub_in_the_config(self):
        path = keygen(self.ssh_dir + "/id_old", "rsa", "", "-m", "PEM")
        os.mkdir(self.ssh_dir + "/pub")
        shutil.copy(path + ".pub", self.ssh_dir + "/pub/work.pub")
        sock = self.agent()
        t = self.keys("Host a\n  IdentityFile ~/.ssh/pub/work.pub\n", SSH_AUTH_SOCK=sock)
        self.pick(t, "id_old", "a")
        t.wait_for("Added id_old")
        self.pick(t, "work.pub", "a")
        t.wait_for("Took work.pub out")
        self.assertIn("no identities", self.held(sock))

    def test_a_certificate_saved_as_the_pub(self):
        ca = keygen(self.home + "/ca")
        for kind, *more in (("ed25519",), ("rsa", "", "-m", "PEM"), ("ecdsa", "hunter22", "-m", "PEM")):
            with self.subTest(kind=kind):
                path = keygen(self.ssh_dir + "/id_c", kind, *more)
                subprocess.run(["ssh-keygen", "-q", "-s", ca, "-I", "x", "-n", "me", path + ".pub"], check=True, stdin=subprocess.DEVNULL)
                os.replace(path + "-cert.pub", path + ".pub")
                sock = self.agent()
                t = self.keys(SSH_AUTH_SOCK=sock)
                if "hunter22" in more:  # nothing but the certificate to go by until it's unlocked, and the type says so
                    t.wait_for("ECDSA-CERT 256")
                self.pick(t, "id_c", "a")
                if "hunter22" in more:
                    t.wait_for("Enter passphrase")
                    t.send("hunter22\r")
                t.wait_for("Added id_c")
                self.assertNotIn("belongs to another", t.redraw())
                t.send("a", "Took id_c out")
                self.assertIn("no identities", self.held(sock))
                os.remove(path)
                os.remove(path + ".pub")

    def test_the_picker_shows_the_keys_own_fingerprint(self):
        shutil.copy(self.ssh_dir + "/spare.pub", self.ssh_dir + "/id_work.pub")
        own = m.public_inside(self.ssh_dir + "/id_work").print
        self.assertEqual(next(k.info for k in m.find_keys(self.ssh_dir) if k.name == "id_work"), f"ED25519 {own}")

    def test_picker_j_and_then_a_name(self):
        t = self.start("Host a\n")
        t.send("e", "Esc back")
        self.pick(t, "Private keys")
        t.wait_for("New key")
        t.send("jspare", "Private keys: spare")
        self.assertIn("> [ ] spare", t.redraw())

    def test_a_pub_outside_of_ssh_in_the_config(self):
        os.mkdir(self.home + "/keys")
        keygen(self.home + "/keys/work")
        t = self.keys("Host a\n  IdentityFile ~/keys/work.pub\n")
        self.pick(t, "work", "")
        t.wait_for("Where the config names its .pub")
        self.assertNotIn("private half isn't here", t.redraw())

    def test_what_copying_does_to_a_key(self):
        path = keygen(self.ssh_dir + "/id_a")
        with open(path, "rb") as f:
            good = f.read()
        for data, why in ((good, ""), (good + b"\nmore\n", ""), (good + b"\n" * 300, ""), (good + b"ssh-ed25519-cert-v01 " + b"A" * 400 + b"\n", ""), (good[:len(good) // 2], "cut off"), (good.replace(b"\n", b" "), "all on one line"),
                          (good.rstrip(b"\n") + b" \n", "a space behind"), (good.rstrip(b"\n"), "line break at the end")):
            with self.subTest(why):
                write(path, data)
                self.assertIn(why, m.key_damage(path, m.key_head(path)) or "")
                self.assertEqual(bool(why), bool(m.key_damage(path, m.key_head(path))))
                run = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", path], capture_output=True, stdin=subprocess.DEVNULL)
                if why != "line break at the end":  # some versions put up with that
                    self.assertEqual(run.returncode == 0, not why)

    def test_a_certificate_reads_like_ssh_keygen_shows_it(self):
        ca = keygen(self.home + "/ca")
        for kind, *more in (("ed25519",), ("rsa", "", "-b", "3072"), ("ecdsa", "", "-b", "384")):
            with self.subTest(kind=kind):
                path = keygen(f"{self.ssh_dir}/id_{kind}", kind, *more)
                subprocess.run(["ssh-keygen", "-q", "-s", ca, "-I", "x", "-n", "me", path + ".pub"], check=True, stdin=subprocess.DEVNULL)
                cert, own = m.load_public(path + "-cert.pub"), m.load_public(path + ".pub")
                said = subprocess.run(["ssh-keygen", "-lf", path + "-cert.pub"], check=True, capture_output=True, text=True,
                                      stdin=subprocess.DEVNULL).stdout.split()
                self.assertEqual(cert.kind, f"{said[-1].strip('()')} {said[0]}")
                self.assertEqual((cert.print, cert.kind), (said[1], own.kind.replace(" ", "-CERT ")))
                self.assertTrue(cert.certificate and m.signed_for(cert, own))

    def test_a_pub_thats_not_whole(self):
        with open(keygen(self.ssh_dir + "/id_a") + ".pub") as f:
            name, data, _ = f.read().split(" ", 2)
        self.assertTrue(m.read_public(f"{name}\t{data} me"))
        for bad in (data[:60], data + "AAAA"):
            self.assertIsNone(m.read_public(f"{name} {bad} me"))
            with self.assertRaises(ValueError):
                m.parse_public_key(f"{name} {bad} me\n".encode())

    def test_no_agent(self):
        t = self.keys(SSH_AUTH_SOCK=self.home + "/nothing")
        t.wait_for("Can't reach your ssh-agent")
        t.send("a", "To start one")
        t = self.keys(TEXT + "\nHost *\n  IdentityAgent none\n")
        t.wait_for("doesn't use an agent")

    def test_ssh_add_missing_or_stuck(self):
        with mock.patch.object(m.subprocess, "run", side_effect=FileNotFoundError(2, "no")):
            self.assertIn("Can't run ssh-add", m.agent_keys("/x")[1])
        with mock.patch.object(m.subprocess, "run", side_effect=subprocess.TimeoutExpired("x", 5)):
            self.assertIn("doesn't answer", m.agent_keys("/x")[1])

    def test_odd_names(self):
        for name in ("my key", "-rf", "100%", "tab\there", 'q"uote'):
            os.rename(keygen(self.ssh_dir + "/tmp"), os.path.join(self.ssh_dir, name))
        t = self.keys("Host a\n", SSH_AUTH_SOCK=self.agent())
        for name in ("my key", "-rf", "100%", "tab here", 'q"uote'):
            self.pick(t, name, "a")
            t.wait_for(f"Added {name}")
            t.send("h", "Use " + name)
            t.send("\r")
            t.until(lambda: "Only offer" in t.screen() or "Add or replace" in t.screen(), name)
            t.send("n" if "Only offer" in t.screen() else "r")
            t.wait_for("u undoes it")
            self.assertIn(f"{name} ED25519 256 yes a", t.redraw())

    def test_small_screen_and_help(self):
        t = self.keys()
        t.resize(10, 60)
        self.assertIn("> id_work", t.redraw())
        self.assertIn("Esc back", t.screen())
        t.resize(50, 100)
        t.send("?", "The highlighted key")


if __name__ == "__main__":
    unittest.main()
