"""Small things that go wrong in daily use, and lists typed in one go."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest import mock

from helpers import doc, fake_ssh, load, since, ssh_has, write
from test_edit import EditCase
from test_failed import read

m = load()


class TypedListTests(EditCase):
    def test_several_at_once(self):
        for option, text, wrong in (("CanonicalDomains", "example.com corp.example.com", "example.com -x"),
                                    ("LogVerbose", "kex.c:*:1, packet.c:*:2", "")):
            if not ssh_has(f"{option}=x"):
                continue
            with self.subTest(option):
                t = self.edit("a", "Host a\n  Port 5\n")
                t.send("\x1b[F")
                self.pick(t, "Add an option...")
                t.wait_for("Enter choose")
                t.send(option + "\r", "Enter accept")
                if wrong:
                    self.type(t, wrong)
                    t.wait_for("A domain starts with a letter")
                self.type(t, text)
                t.wait_for("Add...")
                t.send("\x1b", "Esc back")
                self.save(t)
                self.assertIn(f"{option} " + (", ".join(text.split(", ")).replace(", ", ",")), self.text())

    def test_apart(self):
        w = m.WIDGETS
        self.assertEqual(m.entries_in(w["logverbose"], "a, b c"), ["a", "b", "c"])
        self.assertEqual(m.entries_in(w["canonicaldomains"], "a,b c"), ["a,b", "c"])
        self.assertEqual(m.entries_in(w["globalknownhostsfile"], "/a b"), ["/a b"])

    def test_none_and_the_like(self):
        for key, text in (("knownhostscommand", "none"), ("forwardx11timeout", "none"), ("obscurekeystroketiming", "false")):
            self.assertTrue(m.means(m.WIDGETS[key], text))

    def test_a_variable_with_braces(self):
        self.assertTrue(m.check_value("SendEnv", "${EDITOR}").endswith(": EDITOR"))

    @since(7, 8)
    def test_a_changed_entry_stays_one(self):
        t = self.edit("a", "Host a\n  SetEnv A=1\n")
        self.pick(t, "Set variables")
        t.wait_for("Add...")
        t.send("\r", "Enter accept")
        self.type(t, "A=1 B=2")
        t.wait_for("Kept as one")


class KeyTests(EditCase):
    def keys(self) -> None:
        """Three to pick from."""
        for name in ("id_aaa", "id_kate", "id_web"):
            write(f"{self.ssh_dir}/{name}", "-----BEGIN OPENSSH PRIVATE KEY-----\n")

    def test_typing_a_name_goes_to_it(self):
        for name in ("id_web", "kate"):
            t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
            self.keys()
            self.pick(t, "Private keys")
            t.wait_for("New key...")
            t.send(name, f"Private keys: {name}")
            t.send("\r", "Only offer the chosen")
            t.send("n", "Esc back")
            self.assertIn(name, next(ln for ln in t.lines() if "Private keys" in ln))

    def test_no_such_key_is_no_other_key(self):
        t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
        self.keys()
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        t.send("zzz", "> Enter a path...")
        t.send("\x1b", "Private keys")
        self.assertNotIn("zzz", t.redraw())

    def test_says_which_ones_stay(self):
        self.keys()
        t = self.edit("a", "Host a\n  Port 5\nHost *\n  IdentityFile ~/.ssh/id_aaa\n", HOME=self.home)
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        t.send("id_web\r", "ssh goes on offering id_aaa from Defaults as well.")

    def test_one_ticked_and_one_typed(self):
        t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
        self.keys()
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        t.send(" id_web\r", "Only offer the chosen")
        t.send("n", "Esc back")
        self.assertIn("id_aaa, id_web", t.redraw())

    def test_a_path_in_quotes(self):
        t = self.edit("a", "Host a\n  Port 5\n", HOME=self.home)
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        self.pick(t, "Enter a path...")
        t.wait_for("Enter accept")
        self.type(t, '"~/.ssh/my key"')
        t.wait_for("[*] ~/.ssh/my key")
        t.send("\r")
        t.send("n") if "Only offer" in t.redraw() else None
        self.save(t)
        self.assertIn('IdentityFile "~/.ssh/my key"', self.text())


class SaysTests(unittest.TestCase):
    def test_a_socket_file_is_no_proxy(self):
        out = m._read_g("dynamicforward /tmp/a\ndynamicforward 1080\nlocalforward /tmp/a /run/b\n")
        self.assertEqual(out["dynamicforward"], ["1080"])
        self.assertNotIn("dynamicforward", m._read_g("dynamicforward 2375\nlocalforward 2375 /run/b\n"))
        self.assertNotIn("dynamicforward", m._read_g("dynamicforward /tmp/a b\nlocalforward /tmp/a b x/c.sock\n"))
        self.assertIn("dynamicforward", m._read_g("dynamicforward 2375\nlocalforward 2376 [db]:1\n"))

    def test_what_the_system_sets(self):
        with tempfile.TemporaryDirectory() as d:
            path = write(d + "/ssh_config", "Host *\n  HashKnownHosts yes\n  SendEnv LANG\nMatch user x\n  Compression yes\n")
            app = m.App.__new__(m.App)
            app.config_arg = None
            with mock.patch.object(m, "system_config", lambda: path):
                got = app.system_wide("web")
                self.assertEqual(got["hashknownhosts"], f"yes from {path}")
                self.assertNotIn("compression", got)
                app.config_arg, app.behind = "x", {}
                self.assertEqual(app.system_wide("web"), {})

    def test_a_variable_nobody_set(self):
        f = read("debug1: Connecting to a [1.1.1.1] port 22.\nvdollar_percent_expand: env var ${NOPE} has no value\ninvalid environment variable expansion\n")
        title, _, tries = m.advise(f, lambda key: "", "")
        self.assertEqual((f.kind, f.said), ("variable", "vdollar_percent_expand: env var ${NOPE} has no value"))
        self.assertIn("isn't set", title)

    def test_things_a_server_can_say(self):
        # any of these used to end the program
        met = "debug1: Remote protocol version 2.0, remote software version x\ndebug1: Authenticating to h:22 as 'u'\n"
        f = read(met + "u@h: Permission denied ().\n")
        self.assertTrue(f.shut)
        self.assertIn("lets nobody in", m.advise(f, lambda key: "", "")[0])
        for text in ("Unable to negotiate with 1.1.1.1 port 22: no matching cipher found. Their offer: \n",
                     "ssh: connect to host a port 22: \n", "ssh: Could not resolve hostname a: \n"):
            f = read(text)
            self.assertTrue(m.advise(f, lambda key: "", "")[0], text)

    def test_revoked_by_a_file(self):
        met = "debug1: Authenticating to h:22 as 'u'\n"
        f = read(met + "Host key ED25519 SHA256:abc revoked by file /r\nHost key verification failed.\n")
        self.assertEqual(f.kind, "revoked")
        f = read(met + "Error checking host key ED25519 SHA256:abc in revoked keys file /r: No such file or directory\n"
                 "Host key verification failed.\n")
        self.assertEqual((f.kind, m.advise(f, lambda key: "", "")[2][0].key), ("revokes", "revokedhostkeys"))

    def test_a_changed_key_cant_be_talked_away(self):
        # a host certificate's name can have line breaks, and ssh logs it before it looks at the key
        fake = "\nError checking host key a in revoked keys file /x: y\nHost key ED25519 SHA256:abc revoked by file /r\n"
        log = (f'debug1: Server host certificate: ssh-ed25519-cert-v01@openssh.com SHA256:abc, serial 0 ID "{fake}" CA x\n'
               "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\nHost key verification failed.\n")
        self.assertEqual(read(log).kind, "changed")
        self.assertEqual(read(log.replace("CHANGED", "x")).kind, "unknown")
        plan = m.TestPlan({"revokedhostkeys": ["/r"]}, [], "", 10)
        self.assertEqual(m.judge_test(log, "", plan).text, "host key changed")
        self.assertEqual(m.judge_test(fake + "Host key verification failed.\n", "", m.TestPlan({}, [], "", 10)).text, "host key unknown")

    def test_revoked_further_down_the_way(self):
        hops = [m.Hop(n, "u", "1.1.1.1", "22", "h", "", False) for n in ("j1", "j2")]
        plan = m.TestPlan({}, hops, "j1", 10, {n: {"revokedhostkeys": ["/r"]} for n in ("j1", "j2")})
        err = ("debug1: Authentications that can continue: publickey\nAuthenticated to 1.1.1.1 ([1.1.1.1]:22) using \"publickey\".\n"
               "debug1: Server host key: ssh-ed25519 SHA256:abc\nHost key ED25519 SHA256:abc revoked by file /r\nHost key verification failed.\n")
        self.assertEqual(m.judge_test("", err, plan).text, "jump host key revoked")

    def test_a_jump_host_that_waits(self):
        plan = m.TestPlan({"hostname": ["h"], "port": ["22"]}, [m.Hop("j", "u", "1.1.1.1", "22", "h", "", False)], "j", 10)
        log = "Connection timed out during banner exchange\n"
        self.assertEqual(m.judge_test(log, "", plan).text, "jump host timed out")
        self.assertEqual(m.judge_test(log, "debug1: Remote protocol version 2.0\n", plan).text, "jump host stopped answering")
        self.assertIn("through j", m.judge_test(log, "Authenticated to 1.1.1.1 ([1.1.1.1]:22) using \"publickey\".\n", plan).why)

    def test_only_our_own_keys_get_a_command(self):
        f = read("debug1: Authenticating to h:22 as 'u'\nPermissions 0644 for '/etc/passwd' are too open.\nu@h: Permission denied (publickey).\n")
        said = " ".join(t.help for t in m.advise(f, lambda key: "", "")[2])
        self.assertNotIn("passwd", said + " ".join(m.advise(f, lambda key: "", "")[1][:1]))
        self.assertIn("chmod 600 /etc/passwd", m.advise(f, lambda key: "/etc/passwd" * (key == "identityfile"), "")[2][0].help)

    def test_rsa_that_never_works(self):
        no = "Skipping"
        log = ("debug1: Authenticating to h:22 as 'u'\ndebug1: kex_ext_info_client_parse: server-sig-algs=<ssh-ed25519>\n"
               "debug1: send_pubkey_test: no mutual signature algorithm\nu@h: Permission denied (publickey).\n")
        f = read(log)
        self.assertEqual((f.old_rsa, f.no_rsa), (False, True), no)
        self.assertNotIn("ssh-rsa", " ".join(t.help for t in m.advise(f, lambda key: "", "")[2]))
        f = read(log.replace("<ssh-ed25519>", "<ssh-ed25519,ssh-rsa>"))
        self.assertEqual((f.old_rsa, f.no_rsa), (True, False))
        f = read('debug1: Authenticating to h:22 as \'u\'\nload pubkey "/k": Invalid key length\ndebug1: Trying private key: /k\n'
                 "debug1: No more authentication methods to try.\nu@h: Permission denied (publickey).\n")
        self.assertEqual((f.short, f.locked), (("/k",), ()))

    def test_a_certificate_without_its_key(self):
        f = read('debug1: Authenticating to h:22 as \'u\'\nLoad key "/k-cert.pub": invalid format\nu@h: Permission denied (publickey).\n')
        title, why, _ = m.advise(f, lambda key: "", "")
        self.assertNotIn("wrong half", title)
        self.assertIn("no key that goes with it", " ".join(why))

    def test_a_socket_path_ssh_cant_even_look_for(self):
        self.assertIn("ssh gives up", m.socket_trouble({"controlpath": ["/tmp/" + "x" * 110]}))
        self.assertEqual(m.socket_trouble({"controlpath": ["/tmp/" + "x" * 90]}), "")

    def test_git_servers(self):
        f = read("debug1: Authenticating to github.com:22 as 'git'\ndebug1: Offering public key: /k ED25519 SHA256:x explicit\n"
                 "git@github.com: Permission denied (publickey).\n")
        said = " ".join(t.help for t in m.advise(f, lambda key: "", "")[2])
        self.assertIn("your account's settings", said)
        self.assertNotIn("ubuntu", said)

    def test_flat_enough_to_read_back(self):
        got = {"obscurekeystroketiming": ["80"], "escapechar": ["\\^B"], "remotecommand": ["date +%s"], "xauthlocation": ["/a b/x"]}
        with mock.patch.object(m, "fills_setenv", lambda: True):
            out = m.way_flat(m.Way(), {**got, "setenv": ["A=5%"]}, {}, [], None)
        self.assertEqual(m.way_flat(m.Way(), {"escapechar": ["none"]}, {}, [], None), ["-o", "EscapeChar=none"])
        self.assertEqual(out[1::2], ["ObscureKeystrokeTiming=interval:80", "EscapeChar=^B", "RemoteCommand=date +%%s",
                                     'XAuthLocation="/a b/x"', "SetEnv=A=5%%"])


class SeveralFilesTests(EditCase):
    def include(self, name: str, text: str) -> str:
        """Another file, returns its path."""
        return write(os.path.join(self.home, name), text)

    def test_hosts_below_match_all(self):
        work = self.include("work", "Host w1\n  HostName 10.0.0.1\nHost w2\n  User y\n")
        t = self.start(f"Host a\n  Port 5\n\nMatch all\n  Include {work}\n")
        t.wait_for("w1 10.0.0.1")
        t.send("a", "Enter accept")
        self.type(t, "w2")
        t.wait_for("w2 is already in")
        t.send("\x1b", "Q quit")
        self.pick(t, "w1", "e")
        t.wait_for("Read-only")
        self.assertIn("a Match block includes it", t.redraw())

    def test_an_address_from_a_match(self):
        t = self.edit("a", "Host a\n  Port 5\n\nMatch all\n  HostName 10.0.0.7\n")
        self.pick(t, "Alias")
        self.type(t, "b")
        t.wait_for("> Alias b")
        self.assertNotIn("has no address", t.redraw())

    def test_moving_defaults_that_include_a_match(self):
        work = self.include("work", "Match all\n  Port 2222\n")
        d = doc(f"Host *\n  Include {work}\n\nHost web\n  Port 22\n")
        sources = m.load_includes(d, self.home)[0]
        blocks = d.blocks()
        check = m.OrderCheck(d, sources)
        said, = check.changes([blocks[0], blocks[2], blocks[1]], {1})[1]
        self.assertIn("Defaults includes a Match that sets Port", said)
        self.assertIn("may change what web on line 4 gets", said)
        d = doc(f"Host a*\n  Include {work}\n\nHost web\n  Port 22\n")
        blocks = d.blocks()
        self.assertEqual(m.OrderCheck(d, m.load_includes(d, self.home)[0]).changes([blocks[0], blocks[2], blocks[1]], {1}), ({}, []))

    def test_shared_settings_without_the_host_thats_gone(self):
        t = self.start("Host web1\n  Port 22\nHost web3\n  Port 23\nHost gw\n  Port 24\nHost web1 web3 gw\n  User joe\n")
        self.pick(t, "web1", "d")
        t.send("y", "Deleted web1")
        self.pick(t, "web3 gw", "d")
        t.send("y", "eleted")
        self.save(t)
        t.send("b", "backups")
        t.send("h", "Bring back which host?")
        self.pick(t, "( ) web1 web3 gw")
        t.wait_for("Bring back web3 gw?")
        t.send("y", "web3 gw is back.")
        self.assertNotIn("different then", t.redraw())

    def test_a_new_file_shows_up(self):
        folder = os.path.dirname(self.include("conf.d/1.conf", "Host b\n"))
        t = self.start(f"Include {folder}/*\nHost a\n  Port 5\n")
        self.include("conf.d/2.conf", "Host new9\n")
        t.send("j", "new9")

    def test_one_file_in_two_spellings(self):
        work = self.include("work", "Host w1\n  User x\nHost w2\n  User y\nHost w3\n  User z\n")
        if not os.path.exists(work.upper().replace(self.home.upper(), self.home)):
            self.skipTest("the disk minds the case")
        t = self.start(f"Include {work}\nInclude {os.path.join(self.home, 'WORK')}\n")
        self.assertEqual(t.redraw().count("w2"), 1)
        for name in ("w1", "w3"):
            self.pick(t, name, "d")
            t.send("y", "eleted")
        self.save(t)
        with open(work) as f:
            self.assertEqual(f.read(), "Host w2\n  User y\n")
        self.assertTrue(any(n.startswith(".work.bak-") for n in os.listdir(self.home)), os.listdir(self.home))


class OutsideTests(EditCase):
    """Things around us that stop working for a while."""

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_an_included_file_comes_back(self):
        work = write(os.path.join(self.home, "work"), "Host w1\nHost w2\n")
        t = self.start(f"Include {work}\nHost a\nHost b\n")
        os.rename(work, work + ".x")
        t.send("j")
        t.until(lambda: "w1" not in t.redraw(), "still there")
        os.rename(work + ".x", work)
        t.send("j", "w1")
        os.chmod(work, 0)
        t.send("j", "can't read work")
        os.chmod(work, 0o600)
        write(work, "Host w3\n")
        t.send("j", "w3")

    def unreadable(self, name: str, cols: int = 80) -> str:
        """The title row with an unsaved change and an included file called name that can't be read."""
        work = write(os.path.join(self.home, name), "Host w1\n")
        self.addCleanup(os.chmod, work, 0o600)
        t = self.start(f"Include {work}\nHost a\nHost b\n")
        t.resize(24, cols)
        t.send("d", "Delete")
        t.send("y", "U undo")
        os.chmod(work, 0)
        t.send("j")
        t.until(lambda: "w1" not in t.redraw(), "still there")
        os.chmod(work, 0o600)  # the next one writes it again
        return t.lines()[0]

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_unreadable_file_with_a_wide_name(self):
        name = "\u914d\u7f6e\u6587\u4ef6\u914d\u7f6e\u6587\u4ef6.conf"
        self.assertRegex(self.unreadable(name, 100), f"^ sshcfg  ~/.ssh/config +can't read {name}, unsaved changes  [?] help$")
        # len() says it fits in 80, but these take two columns each
        self.assertEqual(self.unreadable(name), f" sshcfg  ~/.ssh/config  can't read {name[:-4]}~, unsaved changes  ? help")

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_unreadable_file_with_a_long_name(self):
        for cols in (60, 80, 120):
            with self.subTest(cols):
                row = self.unreadable("x" * 70 + ".conf", cols)
                title = "~/~" if cols == 60 else "~/.ssh/config"  # no room for both there
                self.assertRegex(row, f"^ sshcfg  {title}  can't read x+~, unsaved changes  [?] help$")
                self.assertEqual(len(row), cols - 2)

    def test_no_temporary_folder(self):
        tmp = os.path.join(self.home, "tmp")
        os.mkdir(tmp)
        write(f"{self.ssh_dir}/id_a", "-----BEGIN OPENSSH PRIVATE KEY-----\n")
        work = write(os.path.join(self.home, "work"), "Host w1\nHost w2\n")
        t = self.start(f"Include {work}\nHost a\n  IdentityFile ~/.ssh/id_a\n", TMPDIR=tmp)
        self.pick(t, "w1", "d")
        t.send("y", "eleted")
        self.pick(t, "a", "y")
        t.wait_for("Save first?")
        t.send("n", "no .pub file")
        os.rename(tmp, tmp + ".x")
        t.send("w", "Can't write to the temporary folder")
        t.send("\x1b" * 2, "Q quit")
        t.send("s", "Not checked by ssh")
        t.send("y", "Saved")
        with open(work) as f:
            self.assertEqual(f.read(), "Host w2\n")

    def test_half_a_pub_goes_away(self):
        write(f"{self.ssh_dir}/id_a", "x")
        app = mock.Mock(**{"confirm.return_value": "w", "in_terminal.return_value": (0, b"")})
        with mock.patch.object(m, "parse_public_key", lambda out: mock.Mock(line="k")), \
                mock.patch.object(m.os, "fchmod", side_effect=OSError(28, "No space left on device")):
            self.assertTrue(m.App.public_half(app, f"{self.ssh_dir}/id_a"))
        self.assertEqual(os.listdir(self.ssh_dir), ["id_a"])

    def test_ssh_keygen_that_dies_found_nothing_out(self):
        done = mock.Mock(returncode=-9, stdout="")
        with mock.patch.object(m.subprocess, "run", return_value=done), self.assertRaises(OSError):
            m.host_key_lines("a", "/k")
        done.returncode = 1
        with mock.patch.object(m.subprocess, "run", return_value=done):
            self.assertEqual(m.host_key_lines("a", "/k"), [])

    def test_ssh_crashes_only_once(self):
        ran = os.path.join(self.home, "ran")
        fake_ssh(self.bin, f"""\
case " $* " in *" -G "*) [ -e {ran} ] || {{ touch {ran}; kill -9 $$; }};; esac
exec {shutil.which("ssh")} "$@"
""")
        t = self.start("Host a\n  Port 5\n", "Not checked by ssh")
        self.pick(t, "a", "e")
        self.pick(t, "Port")
        t.wait_for("Enter accept")
        self.type(t, "6")
        t.wait_for("> Port 6")
        self.assertNotIn("Not checked by ssh", t.redraw())


class AroundTests(EditCase):
    """What an edit does to everything around it."""

    def test_a_loop_doesnt_lock_the_config(self):
        t = self.edit("gw", "Host gw\n  ControlPath ~/.ssh/s-%C\nHost web\n  HostName 10.0.0.1\nHost *\n  ProxyJump gw\n")
        self.pick(t, "User")
        t.wait_for("Enter")
        self.type(t, "admin")
        t.wait_for("> User admin")
        self.save(t)

    def test_an_old_circle_isnt_this_edits_fault(self):
        t = self.edit("web", "Host x\n  ProxyJump y\nHost y\n  ProxyJump x\nHost gw\n  HostName h\nHost web\n  HostName i\n")
        self.pick(t, "Jump through")
        t.wait_for("Enter select")
        t.send("gw\r", "> Jump through gw")
        self.assertNotIn("can't connect", t.redraw())
        # unless it leads there, however far down
        t = self.edit("web", "Host x\n  ProxyJump y\nHost y\n  ProxyJump x\nHost jump\n  ProxyJump x\nHost web\n  HostName i\n")
        self.pick(t, "Jump through")
        t.wait_for("Enter select")
        t.send("jump\r", "ssh can't connect like that: x, y jump in a circle")

    def test_restoring_everything_keeps_the_marks(self):
        t = self.start("Host a\n  Port 1\nHost b\n  Port 2\nHost c\n  Port 3\n")
        self.pick(t, "c", "d")
        t.send("y", "eleted")
        self.save(t)
        t.send("*", "2 marked")
        t.send("b", "backups")
        t.send("\r", "Y restore")
        t.send("y", "2 marked")
        t.wait_for("c")

    def test_v_names_the_real_reason(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.pick(t, "Address")
        self.type(t, "x-%z")
        t.wait_for("ssh doesn't accept this")
        t.send("a", "> Address x-%z")
        t.send("v", "unknown key %z")
        self.assertNotIn("Pseudo-terminal", t.redraw())

    def test_redo_selects_what_came_back(self):
        t = self.start("Host a\n  User x\nHost b")
        t.send("a", "Enter accept")
        self.type(t, "n")
        t.send("\x1b", "Q quit")
        t.send("u", "Undid")
        t.send("\x12", "Redid")
        self.assertIn("> n", t.redraw())


class RightAlreadyTests(EditCase):
    """Nothing was wrong with these, but nothing would have noticed either."""

    def test_pasted_commands_that_log_in_nowhere(self):
        for text in ("ssh -G web", "ssh -Q cipher"):
            with self.assertRaisesRegex(ValueError, "doesn't log in anywhere"):
                m.read_command(text)
        with self.assertRaisesRegex(ValueError, "quote in it that never closes"):
            m.read_command('ssh "u@h')

    def test_a_web_address_as_alias(self):
        self.assertIn("web address", m.alias_error("https://web1"))

    def test_nothing_moved_yet(self):
        t = self.start("Host a\nHost b\n")
        t.send("m", "a")
        t.send("u", "Nothing has moved yet.")

    def test_both_ends_of_a_boxed_title(self):
        d = doc("#### work ####\nHost a\n#### end of work ####\n")
        m.rename_group(d, 0, "home")
        self.assertEqual(d.to_bytes(), b"#### home ####\nHost a\n#### end of home ####\n")


class NamedAsIsTests(EditCase):
    @since(9, 6)
    def test_the_choices_of_ipqos(self):
        t = self.edit("a", "Host a\n  IPQoS ef\n")
        self.pick(t, "IPQoS")
        t.wait_for("IPQoS for shells")
        t.send("\r", "ef for everything")
        self.assertNotIn("not in this ssh", t.screen())


if __name__ == "__main__":
    unittest.main()
