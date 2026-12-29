"""Connecting another way: what the menu says against what ssh -G makes of the command."""
from __future__ import annotations

import base64
import os
import re
import shlex
import subprocess
import tempfile
import time
import unittest
from typing import Iterable
from unittest import mock

from helpers import STUB, Tui, doc, load, since, write
from test_edit import EditCase

m = load()
SSHD = "/usr/sbin/sshd"

CONFIG = """\
Host web1
  HostName 10.0.0.5
  User deploy
  Port 2222
  IdentityFile ~/.ssh/id_work
  ProxyJump bastion
  LocalForward 8080 localhost:80

Host bastion
  HostName b.example.com
  User ops

Host db1 db2
  ProxyCommand nc %h %p

Host *
  ServerAliveInterval 30
"""


class WaysCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        env = mock.patch.dict(os.environ, HOME=self.dir)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("SSH_AUTH_SOCK", None)
        self.config = os.path.join(self.dir, "c")
        self.new = self.file("id_new")

    def file(self, name: str, text: str = "") -> str:
        return write(os.path.join(self.dir, name), text)

    def ways(self, text: str, alias: str = "web1", agreed: bool | None = None) -> m.Ways:
        write(self.config, text)
        return m.Ways(doc(text), self.config, alias, agreed)

    def said(self, args: list[str]) -> dict[str, list[str]]:
        """What ssh itself says it would do with a command from the menu."""
        self.assertEqual(args[0], "ssh")
        run = subprocess.run(["ssh", "-G", *args[1:]], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        return m._read_g(run.stdout)

    def result(self, text: str, way: m.Way, alias: str = "web1",
               notes: Iterable[str] = ()) -> tuple[list[str], dict[str, list[str]]]:
        """The command for way and what ssh makes of it. notes are what it has to warn about."""
        plan = self.ways(text, alias).plan(way)
        self.assertEqual((plan.error, plan.notes), ("", list(notes)))
        return plan.args, self.said(plan.args)


class CommandTests(WaysCase):
    def test_nothing_picked_is_plain_connect(self):
        self.assertEqual(self.result(CONFIG, m.Way())[0], m.ssh_command("web1", self.config))

    def test_command_line_beats_the_config(self):
        args, got = self.result("User top\n" + CONFIG, m.Way(user="root", jump="other"))
        self.assertEqual(args, ["ssh", "-F", self.config, "-l", "root", "-J", "other", "--", "web1"])
        self.assertEqual((got["user"], got["proxyjump"], got["port"]), (["root"], ["other"], ["2222"]))

    def test_without_jump_host_or_proxy_command(self):
        for alias in ("web1", "db1"):
            _, got = self.result(CONFIG, m.Way(jump="none"), alias)
            self.assertFalse({"proxyjump", "proxycommand"} & set(got), alias)

    def test_directly_works_on_older_ssh(self):
        """Up to 9.6 at least, -J none leaves a ProxyCommand alone."""
        for do in ("connect", "browse"):
            args = m.way_options(m.Way(do=do, jump="none"), {})
            self.assertEqual(args, ["-o", "ProxyCommand=none"])

    def test_directly_in_the_config(self):
        host, proxy = "Host web1\n  HostName h\n", "\nHost *\n  ProxyCommand nc %h %p\n"
        jump = "  ProxyJump b\n"
        direct: dict[str, list[str]] = {"proxycommand": ["none"], "proxyjump": []} if m.jumps_to_none() else {"proxyjump": ["none"]}
        for text, want in ((host + jump, direct),
                           (host + proxy, {"proxycommand": ["none"]}),
                           (host + jump + proxy, {"proxycommand": ["none"], "proxyjump": []}),
                           (host + "  ProxyCommand x\n", {"proxycommand": ["none"]} if m.jumps_to_none() else {"proxycommand": [], "proxyjump": ["none"]})):
            with self.subTest(text):
                row = m.host_rows(doc(text), [])[0]
                app = m.App.__new__(m.App)
                app.doc, app.sources, app.store = row.doc, [], mock.Mock(target=self.config)
                self.assertEqual(app.way_keeps(row, m.Way(jump="none")), want)
                for key, values in want.items():
                    m.set_values(row.doc, row.doc.blocks()[1], key, values)
                write(self.config, row.doc.to_bytes().decode())
                got = self.said(["ssh", "-F", self.config, "--", "web1"])
                self.assertFalse({"proxyjump", "proxycommand"} & set(got))

    def test_i_alone_would_offer_the_configs_keys_too(self):
        """Why way_flat() exists. If ssh ever changes this, it can go."""
        self.ways(CONFIG)
        got = self.said(["ssh", "-F", self.config, "-o", "IdentitiesOnly=yes", "-i", self.new, "--", "web1"])
        self.assertEqual(got["identityfile"], [self.new, "~/.ssh/id_work"])

    @since(7, 8)
    def test_only_the_picked_key_and_all_else_the_same(self):
        extra = "  SetEnv \"A=b c\" D=e\n  SendEnv X Y\n  RemoteForward 1080\n  DynamicForward 1081\n" \
            "  RemoteCommand tmux attach\n  LocalCommand echo %h\n  UserKnownHostsFile ~/k ~/l\n  Ciphers aes256-ctr\n" \
            "  CertificateFile ~/cert\n  IdentityAgent \"/a b\"\n  RequestTTY force\n"
        text = CONFIG.replace("  Port 2222\n", "  Port 2222\n" + extra) + "  IdentityFile ~/shared\n"
        before = self.result(text, m.Way())[1]
        args, got = self.result(text, m.Way(key=self.new))
        self.assertEqual((got["identityfile"], got["identitiesonly"]), ([self.new], ["yes"]))
        self.assertNotIn("certificatefile", got)
        differ = {k for k in {*before, *got} if before.get(k) != got.get(k)}
        self.assertEqual(differ, {"identityfile", "identitiesonly", "certificatefile", "proxyjump", "proxycommand"})
        self.assertEqual(got["proxycommand"], [f'ssh -F {self.config} -W "[%h]:%p" -- bastion'])

    def test_short_if_the_config_has_no_keys(self):
        args, got = self.result("Host web1\n  User u\n", m.Way(key=self.new, user="root"))
        self.assertEqual(args, ["ssh", "-F", self.config, "-l", "root", "-i", self.new, "-o", "IdentitiesOnly=yes",
                                "--", "web1"])
        self.assertEqual((got["identityfile"], got["user"]), ([self.new], ["root"]))

    def test_odd_key_paths(self):
        for name in ("my key", "50%d", "it's"):
            _, got = self.result(CONFIG, m.Way(key=self.file(name)))
            self.assertEqual([k.replace("%%", "%") for k in got["identityfile"]], [os.path.join(self.dir, name)])

    @since(7, 8)
    def test_key_with_everything_else(self):
        _, got = self.result(CONFIG, m.Way(key=self.new, user="root", jump="a,x@b:23", port="1:h:2", debug=True))
        self.assertEqual((got["identityfile"], got["user"], got["localforward"]),
                         ([self.new], ["root"], ["[localhost]:1 [h]:2", "8080 [localhost]:80"]))
        self.assertEqual(got["proxycommand"], [f'ssh -v -F {self.config} -J a -l x -p 23 -W "[%h]:%p" -- b'])

    def test_keys_switched_off_in_the_config(self):
        _, got = self.result("Host web1\n  PubkeyAuthentication no\n  PreferredAuthentications password\n"
                             "  PKCS11Provider /x.so\n", m.Way(key=self.new))
        self.assertIn(got["pubkeyauthentication"], (["yes"], ["true"]))
        self.assertEqual(got["preferredauthentications"], ["publickey,password"])
        self.assertNotIn("pkcs11provider", got)

    def test_known_hosts_files_stay_apart(self):
        text = "Host web1\n  UserKnownHostsFile /a /b\n  IdentityFile /k\n"
        self.assertIn("UserKnownHostsFile=/a /b", self.result(text, m.Way(key=self.new))[0])
        plan = self.ways(text.replace("/a /b", '"/a /b"')).plan(m.Way(key=self.new))
        self.assertIn("ssh also offers k", plan.notes[0])  # ssh -G prints the same for both

    def test_says_so_if_other_keys_stay(self):
        text = "CanonicalizeHostname yes\n" + CONFIG
        plan = self.ways(text).plan(m.Way(key=self.new))
        self.assertIn("ssh also offers id_work", plan.notes[0])
        self.assertIn(self.config, plan.args)

    def test_options_ssh_g_leaves_out(self):
        args, _ = self.result("IgnoreUnknown Foo\n" + CONFIG + "  Foo bar\n", m.Way(key=self.new))
        self.assertLess(args.index("IgnoreUnknown=Foo"), args.index("Foo=bar"))
        plan = self.ways("IgnoreUnknown Foo\nMatch user nobody-here\n  Foo bar\n" + CONFIG).plan(m.Way(key=self.new))
        self.assertTrue(plan.notes)  # only ssh knows if that one counts

    def test_shared_connections_stay_out_of_it(self):
        text = CONFIG + "  ControlPath /tmp/cm-%h\n  ControlMaster auto\n"
        for way in (m.Way(user="root"), m.Way(key=self.new), m.Way(jump="none"), m.Way(debug=True), m.Way(do="forward")):
            self.assertNotIn("controlpath", self.result(text, way)[1], way)
        self.assertIn("controlpath", self.result(text, m.Way(do="run", command="id"))[1])

    @since(8, 6)
    def test_one_command(self):
        text = CONFIG.replace("  Port", "  RemoteCommand tmux\n  SessionType none\n  ForkAfterAuthentication yes\n  Port")
        args, got = self.result(text, m.Way(do="run", command="echo 'a  b'; id", terminal=True))
        self.assertEqual(args[-2:], ["web1", "echo 'a  b'; id"])
        self.assertIn("-t", args)
        self.assertNotIn("remotecommand", got)
        self.assertEqual((got["sessiontype"], got["forkafterauthentication"]), (["default"], ["no"]))

    @since(8, 6)
    def test_forwards_only(self):
        args, got = self.result(CONFIG + "  ClearAllForwardings yes\n", m.Way(do="forward", port="1:h:2", key=self.new))
        self.assertIn("-N", args)
        self.assertEqual((got["sessiontype"], got["localforward"]), (["none"], ["[localhost]:1 [h]:2", "8080 [localhost]:80"]))

    @since(7, 8)
    def test_a_forward_stays_on_this_machine(self):
        _, got = self.result("GatewayPorts yes\n", m.Way(port="5432:localhost:5432"))
        self.assertEqual(got["localforward"], ["[localhost]:5432 [localhost]:5432"])
        args, _ = self.result("GatewayPorts yes\n", m.Way(port="http-alt:localhost:80"))
        self.assertIn("localhost:http-alt:localhost:80", args)
        for text, bare in (("80:h:80", True), ("http:h:80", True), ("0.0.0.0:80:h:80", False), ("*:80:h:80", False),
                           ("[::]:80:h:80", False), (":80:h:80", False), ("/s:h:80", False)):
            self.assertEqual(m.no_address(text), bare, text)
        with self.assertRaises(ValueError):
            m.way_forward("nosuchport:h:80")

    @since(9, 2)
    def test_ssh_refuses(self):
        self.assertIn("invalid characters", self.ways(CONFIG).plan(m.Way(user="a;b")).error)

    def test_not_checked(self):
        marker = os.path.join(self.dir, "ran")
        text = f'Match exec "touch {marker}"\n  User x\n' + CONFIG
        for agreed in (None, False):
            plan = self.ways(text, agreed=agreed).plan(m.Way(user="root", key=self.new))
            self.assertIn("couldn't check", plan.notes[0])
            self.assertIn("Keys from the config", plan.notes[1])
            self.assertEqual(plan.args[-1], "web1")
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(self.ways(text, agreed=True).plan(m.Way(user="root")).notes, [])
        with mock.patch.dict(os.environ, PATH=self.dir):
            self.assertIn("can't run ssh", self.ways(CONFIG).plan(m.Way(user="root")).notes[0])

    @since(8, 7)
    def test_ssh_refuses_the_plain_command_but_not_this_one(self):
        text = "Host web1\n  IdentityFile ~/.ssh/id_work\n  ForkAfterAuthentication yes\n"
        args, got = self.result(text, m.Way(do="run", command="id", key=self.new))
        self.assertEqual((got["identityfile"], got["forkafterauthentication"]), ([self.new], ["no"]))
        args, got = self.result(text, m.Way(do="run", command="id"))
        self.assertEqual(args, ["ssh", "-F", self.config, "-o", "ForkAfterAuthentication=no", "--", "web1", "id"])
        # nothing about this one stops the fork, so ssh still can't say
        ways = self.ways(text)
        plan = ways.plan(m.Way(user="root"))
        self.assertEqual(plan.notes, ["ssh couldn't check this, it says: Cannot fork into background without a command "
                                      "to execute. The config may have a say in it."])
        self.assertEqual((plan.args, plan.error), (["ssh", "-F", self.config, "-l", "root", "-o", "ControlPath=none", "--", "web1"], ""))
        self.assertEqual(ways.plan(m.Way()), m.Plan(["ssh", "-F", self.config, "--", "web1"]))

    def sftp(self, args: list[str]) -> list[str]:
        """The ssh command sftp makes of it."""
        stub = write(os.path.join(self.dir, "stub"), '#!/bin/sh\nprintf "%s\\0" "$@" >&2\n', 0o700)
        run = subprocess.run([args[0], "-S", stub, *args[1:]], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return ["ssh", *run.stderr.rpartition("\0")[0].split("\0")]

    @since(8, 6)
    def test_sftp_asks_ssh_for_the_same(self):
        text = CONFIG.replace("  Port", "  RemoteCommand tmux\n  SessionType none\n  Port")
        for alias in ("web1", "we:b1"):
            ways = self.ways(text.replace("web1", alias), alias)
            for way in (m.Way(do="browse", user="root", jump="other"), m.Way(do="browse", key=self.new)):
                plan = ways.plan(way)
                self.assertEqual((plan.args[0], plan.error, plan.notes), ("sftp", "", []))
                got = self.said(self.sftp(plan.args))
                self.assertEqual(got["user"], [way.user or "deploy"])
                self.assertEqual(got["hostname"], ["10.0.0.5"])
                self.assertEqual(got["identityfile"], [way.key or "~/.ssh/id_work"])
                self.assertNotIn("remotecommand", got)

    def test_sftp_with_one_key_on_a_host_that_wants_a_terminal(self):
        for tty in ("yes", "force"):
            ways = self.ways(f"Host web1\n  User deploy\n  IdentityFile ~/.ssh/id_work\n  RequestTTY {tty}\n")
            plan = ways.plan(m.Way(do="browse", key=self.new))
            self.assertEqual((plan.args[0], plan.error, plan.notes), ("sftp", "", []), tty)
            got = self.said(self.sftp(plan.args))
            self.assertEqual((got["identityfile"], got["user"]), ([self.new], ["deploy"]))
            self.assertNotIn(got["requesttty"][0], ("yes", "true", "force"))

    def test_quick_with_many_hosts(self):
        text = "".join(f"Host h{i}\n  HostName 10.0.0.{i % 250}\n  User u{i}\n" for i in range(1000)) + CONFIG
        ways, asked = self.ways(text), []
        real = ways.ask
        # ssh starts as fast as the machine lets it, so count those and only time ours
        with mock.patch.object(ways, "ask", side_effect=lambda *a: asked.append(real(*a)) or asked[-1]):
            ways.plan(m.Way(key=self.new))
        self.assertEqual(len(asked), 2)
        with mock.patch.object(ways, "ask", side_effect=[ways.now, *asked]):
            start = time.process_time()
            ways.plan(m.Way(key=self.new, user="x"))
            self.assertLess(time.process_time() - start, 0.05)


class TextTests(unittest.TestCase):
    def test_forwards(self):
        for given, want in (("5432", "5432:localhost:5432"), ("8080:80", "8080:localhost:80"),
                            ("-L 1:db:2", "1:db:2"), ("8080 localhost:80", "8080:localhost:80"),
                            ("127.0.0.1:1:h:2", "127.0.0.1:1:h:2"), ("1:[::1]:2", "1:[::1]:2")):
            self.assertEqual(m.way_forward(given), want)
        for bad in ("", "x", "0", "70000", "1:h:99999", "1:h", "8080::80", "8080 :80", ":80", "1:h:"):
            with self.assertRaises(ValueError, msg=bad):
                m.way_forward(bad)
        # a name from /etc/services works wherever a number does, and the message says which part is wrong
        self.assertEqual(m.way_forward("http"), "http:localhost:http")
        self.assertEqual(m.way_forward("8080:http"), "8080:localhost:http")
        for bad, port in (("70000", "70000"), ("1:h:99999", "99999"), ("nosuchport:h:80", "nosuchport"), ("0:80", "0")):
            with self.assertRaisesRegex(ValueError, f"^{port} isn't a port\\. "):
                m.way_forward(bad)
        with self.assertRaisesRegex(ValueError, "^Type a port"):
            m.way_forward("db1:80")

    def test_shell_gets_the_same_arguments(self):
        home = os.path.expanduser("~")
        args = ["ssh", "-i", home + "/my key", "-o", "A=~/x", "--", "a'b", "echo $HOME; `id`", home]
        text = m.way_text(args)
        self.assertIn("~/'my key'", text)
        out = subprocess.run(["sh", "-c", f'for a in {text}; do printf "%s\\0" "$a"; done'], capture_output=True, text=True)
        self.assertEqual(out.stdout.split("\0")[:-1], args)

    def test_clipboard_code(self):
        self.assertEqual(m.osc52("ssh é"), b"\x1b]52;c;" + base64.b64encode("ssh é".encode()) + b"\x07")


@unittest.skipUnless(os.access(SSHD, os.X_OK), "no sshd to try it on")
class OfferedTests(WaysCase):
    @since(7, 8)
    def test_server_sees_one_key(self):
        """A private sshd on a pipe that takes nobody. No port, no network."""
        path = {}
        for name in ("host", "id_a", "id_b", "id_c"):
            path[name] = os.path.join(self.dir, name)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path[name]], check=True)
        conf = self.file("sshd_config", f"HostKey {path['host']}\nAuthorizedKeysFile none\nPidFile none\n"
                                        "PasswordAuthentication no\nKbdInteractiveAuthentication no\n")
        if subprocess.run([SSHD, "-t", "-f", conf], capture_output=True).returncode:
            self.skipTest("this sshd won't run like that")
        text = f"Host web1\n  IdentityFile {path['id_a']}\n  ProxyCommand {SSHD} -i -f {conf}\n" \
            f"  UserKnownHostsFile {self.dir}/known\n  StrictHostKeyChecking no\nHost *\n  IdentityFile {path['id_b']}\n"
        ways = self.ways(text)
        for way, want in ((m.Way(debug=True), ["id_a", "id_b"]), (m.Way(debug=True, key=path["id_c"]), ["id_c"])):
            run = subprocess.run(ways.plan(way).args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
            self.assertEqual(re.findall(r"Offering public key: \S*/(\S+)", run.stderr), want, run.stderr)


class CertificateTests(WaysCase):
    @since(8, 0)  # ssh -G in 7.6 keeps quiet about certificates
    def test_the_keys_own_certificate_stays(self):
        path = {}
        for name in ("ca", "id_a", "id_b"):
            path[name] = os.path.join(self.dir, name)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path[name]], check=True)
        for name in ("id_a", "id_b"):
            subprocess.run(["ssh-keygen", "-q", "-s", path["ca"], "-I", "x", path[name] + ".pub"], check=True)
            os.rename(path[name] + "-cert.pub", f"{self.dir}/{name}.crt")
        text = f"Host web1\n  IdentityFile {path['id_a']}\n  CertificateFile {self.dir}/id_a.crt\n" \
            f"Host *\n  IdentityFile {path['id_b']}\n  CertificateFile {self.dir}/id_b.crt\n"
        args = " ".join(self.ways(text).plan(m.Way(key=path["id_a"])).args)
        self.assertIn("id_a.crt", args)
        self.assertNotIn("id_b", args)
        self.assertNotIn(".crt", " ".join(self.ways(text).plan(m.Way(key=path["ca"])).args))


class ScreenTests(EditCase):
    def open(self, text: str = CONFIG, host: str = "web1", **env: str) -> Tui:
        """In the menu for connecting another way."""
        for name in ("id_work", "id_other"):
            write(os.path.join(self.ssh_dir, name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")
        t = self.start(text, **env)
        self.pick(t, host, "w")
        t.wait_for("another way")
        return t

    def choose(self, t: Tui, row: str, option: str) -> None:
        """Pick an option for one row of the menu."""
        self.pick(t, row)
        t.wait_for("Enter select")
        self.pick(t, option)
        t.wait_for("Enter start")  # Enter puts them back on Connect

    def test_user_and_key_together(self):
        t = self.open()
        self.choose(t, "User", "( ) ops")
        self.assertIn("ssh -F ~/.ssh/config -l ops -- web1", t.redraw())
        self.choose(t, "Key", "( ) id_other")
        self.assertIn("-l ops -i ~/.ssh/id_other -o IdentitiesOnly=yes", t.redraw())
        self.assertIn("as ops with id_other through bastion", t.screen())
        t.send("\r", "P puts it in the config")
        self.assertEqual(len(t.connects()), 1)
        self.assertTrue(t.connects()[0].startswith(f"-F /dev/null -l ops -i {self.ssh_dir}/id_other -o IdentitiesOnly"))
        self.assertEqual(self.text(), CONFIG)
        t.send("\x1b", "used just now")

    @since(7, 8)
    def test_put_in_the_config(self):
        t = self.open()
        self.choose(t, "User", "( ) ops")
        self.choose(t, "Jump through", "( ) nothing, directly")
        t.send("p", "Put this in the config for web1?")
        self.assertIn("User: ops, instead of deploy", t.screen())
        t.send("y", "It's in the config now")
        self.assertEqual(self.text(), CONFIG)
        self.assertNotIn("P put in", t.redraw())
        t.send("\x1b", "unsaved changes")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("User deploy", "User ops").replace("Jump bastion", "Jump none"))

    def test_directly_keeps_its_name_in_the_picker(self):
        t = self.open()
        self.choose(t, "Jump through", "( ) nothing, directly")
        self.pick(t, "Jump through")
        t.wait_for("Enter select")
        self.assertIn("(*) nothing, directly", t.screen())
        self.assertNotIn(") none", t.screen())

    def test_one_undo_step_and_what_else_changes(self):
        t = self.open(host="db1")
        self.choose(t, "User", "( ) ops")
        self.choose(t, "Jump through", "( ) bastion")
        t.send("p", "db2 shares these settings and changes too")
        t.send("y", "It's in the config now")
        t.send("\x1b", "unsaved changes")
        self.assertNotIn("nc %h", t.redraw())
        t.send("u", "Undid")
        self.assertNotIn("unsaved changes", t.redraw())

    def test_a_line_that_would_do_nothing_stays_out(self):
        t = self.open("User top\n" + CONFIG)
        self.choose(t, "User", "( ) ops")
        t.send("p", "line 1 sets it first")
        self.assertNotIn("unsaved changes", t.redraw())

    def test_keep_it_in_an_included_file(self):
        inc = write(os.path.join(self.ssh_dir, "inc"), "Host far\n  User u\n")
        t = self.open(f"Include {inc}\n" + CONFIG, "far")
        self.choose(t, "User", "( ) ops")
        t.send("p", "Put this in the config for far?")
        t.send("y", "It's in the config now.")
        self.assertEqual(self.text(), f"Include {inc}\n" + CONFIG)
        t.send("\x1b", "unsaved changes")

    def test_run_a_command(self):
        t = self.open(FAKE_DO="echo it says hello", FAKE_RC="3")
        self.pick(t, "( ) Run one command")
        t.wait_for("Enter accept")
        self.type(t, "df -h | tail")
        t.wait_for("web1 'df -h | tail'")
        t.send("\r", "Ended with status 3. Press any key")
        self.assertIn("it says hello", t.screen())
        t.send("x", "another way")
        self.assertEqual(t.connects(), [f"-F {self.config} -- web1 df -h | tail"])

    def test_forwards_only_asks_for_a_port_if_there_are_none(self):
        t = self.open(host="bastion")
        self.pick(t, "( ) Only its forwards")
        t.wait_for("Enter accept")
        self.type(t, "99999")
        t.wait_for("99999 isn't a port. A port is a number from 1 to 65535")
        self.type(t, "5432")
        t.wait_for("ssh -F ~/.ssh/config -N -L localhost:5432:localhost:5432 -- bastion")
        t.send("\r", "stay open until you press Ctrl-C")

    def test_sftp(self):
        write(os.path.join(self.bin, "sftp.sh"), 'echo "$@"\n')
        os.symlink(STUB, os.path.join(self.bin, "sftp"))
        t = self.open()
        self.pick(t, "( ) Browse files")
        t.wait_for("sftp -F ~/.ssh/config -- web1")
        self.assertNotIn("Forward a port", t.redraw())
        t.send("\r", "another way")
        self.assertEqual(t.connects(), [])

    def test_sftp_leaves_a_picked_port_out(self):
        write(os.path.join(self.bin, "sftp.sh"), 'echo "$@"\n')
        os.symlink(STUB, os.path.join(self.bin, "sftp"))
        t = self.open(host="bastion")
        self.pick(t, "Forward a port")
        t.wait_for("Enter accept")
        self.type(t, "5432")
        t.wait_for("-L localhost:5432")
        self.assertIn("P put in config", t.screen())
        self.pick(t, "( ) Browse files")
        t.wait_for("sftp -F")
        self.assertNotIn("P put in config", t.redraw())  # it opens no forwards, so there's none to keep
        t.send("p", "Nothing to put in the config")
        self.pick(t, "( ) Connect as usual")  # the port is still picked
        t.wait_for("-L localhost:5432")
        self.assertIn("P put in config", t.screen())

    def test_a_kept_port_stays_on_this_machine(self):
        for text, kept in ((CONFIG, "5432 localhost:5432"), (CONFIG + "  GatewayPorts yes\n", "localhost:5432 localhost:5432")):
            with self.subTest(kept):
                t = self.open(text, host="bastion")
                self.pick(t, "Forward a port")
                t.wait_for("Enter accept")
                self.type(t, "5432")
                t.wait_for("-L localhost:5432")
                t.send("p", "Put this in the config for bastion?")
                self.assertIn(f"Local forwards: {kept} ", t.screen() + " ")

    def test_no_key_files_in_the_config(self):
        t = self.open("Host web1\n  HostName 10.0.0.5\n  IdentityFile none\n")
        self.assertRegex(t.screen(), r"Key +none\b")

    def test_a_command_that_turns_up_later_does_not_run(self):
        ran, other = os.path.join(self.home, "ran"), os.path.join(self.home, "other")
        text = f'Match exec "touch {ran}"\n  Compression yes\n' + CONFIG
        t = self.start(text, "[y/N]")
        t.send("y\r", "Q quit")
        self.pick(t, "web1", "w")
        t.wait_for("another way")
        self.choose(t, "User", "( ) ops")
        self.assertNotIn("couldn't check", t.redraw())
        write(self.config, f'Match exec "touch {other}"\n  Compression yes\n' + text)
        self.choose(t, "Jump through", "( ) nothing, directly")
        self.assertIn("ssh couldn't check this, there's a Match exec nobody agreed to run", t.redraw())
        self.assertTrue(os.path.exists(ran))
        self.assertFalse(os.path.exists(other))

    def test_x_takes_a_choice_back(self):
        t = self.open()
        self.choose(t, "User", "( ) ops")
        self.pick(t, "User", "x")
        t.wait_for("ssh -F ~/.ssh/config -- web1")

    def test_copy(self):
        t = self.open()
        t.send("c", "Sent to your terminal's clipboard")
        self.assertIn("sshcfg can't tell", t.screen())
        self.assertIn(m.osc52("ssh -F ~/.ssh/config -- web1"), t.out)
        self.choose(t, "Key", "( ) id_other")
        t.send("c", "Press any key")  # too long for one line, so it's plain text without ours in between
        self.assertIn("ssh -F /dev/null -i", t.screen())
        text = base64.b64decode(re.findall(rb"\x1b\]52;c;([^\x07]*)", t.out)[-1]).decode()
        self.assertEqual(shlex.split(text)[-1], "web1")
        t.send("x", "another way")

    def test_unsaved_changes(self):
        t = self.start(CONFIG)
        self.pick(t, "db1", "d")
        t.send("y", "unsaved changes")
        t.send("w", "Save first?")
        t.send("c")
        self.assertNotIn("another way", t.redraw())

    def test_not_a_single_host(self):
        t = self.start(CONFIG)
        self.pick(t, "Defaults", "w")
        t.wait_for("can't connect because it isn't a single host")

    def test_small_screen(self):
        t = self.open()
        self.choose(t, "Key", "( ) id_other")
        t.resize(10, 60)
        self.assertIn("ssh -F /dev/null -i", t.redraw())
        self.assertIn("C shows all of it", t.screen())
        for _ in range(12):
            t.send("j")
            self.assertRegex(t.redraw(), "> .* ssh -F /dev/null")


if __name__ == "__main__":
    unittest.main()
