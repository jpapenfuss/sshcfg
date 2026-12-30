"""y: putting a public key on a server. Nothing here connects, ssh and ssh-copy-id are stand-ins."""
from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from unittest import mock

from helpers import STUB, Tui, load, write
from test_focus import ListCase

m = load()

HOSTS = "Host web1\n  HostName 10.0.0.5\n  User deploy\n  Port 2222\n  IdentityFile ~/.ssh/id_work\n\nHost plain\n"
USAGE = "Usage: ssh-copy-id [-h|-?|-f|-n|-s] [-i [identity_file]] [-F ssh_config] [[-o ssh_option] ...] host"
OLD = "Usage: ssh-copy-id [-i [identity_file]] [user@]machine"
# logs its arguments, then does what COPY_DO says
COPY = """\
[ "$1" = -h ] && { echo '%s' >&2; exit 1; }
printf '%%s\\n' "$*" >> "$FAKE_LOG.copy"
eval "$COPY_DO"
"""
# sshcfg with $HOME as the account's home folder, which it is for everybody but these tests
REAL_HOME = f"""\
import os, sys
sys.path.insert(0, {os.path.dirname(os.path.abspath(__file__))!r})
from helpers import load
m = load()
m.ssh_home = lambda: os.environ["HOME"]
sys.exit(m.main(sys.argv[1:]))
"""
ADDED = 'echo; echo "Number of key(s) added:        1"'
# runs the remote command here, with SERVER as the home folder there
SERVER = """\
case " $* " in *" -G "*) exec %s "$@";; esac
echo "$@" >> "$FAKE_LOG"
[ -z "$FAKE_RC" ] || exit "$FAKE_RC"
for last; do :; done
[ "$last" = exit ] && { printf '%%s\\n' "$FAKE_V" >&2; exit "${CHECK_RC:-0}"; }
HOME=$SERVER; export HOME
eval "$last"
"""


def make_key(path: str, comment: str = "me@here", *more: str) -> str:
    """Make a key without a passphrase, more goes to ssh-keygen. Returns what's in the .pub file."""
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, *more, "-f", path], check=True,
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    with open(path + ".pub") as f:
        return f.read()


class PublicKeyTests(unittest.TestCase):
    GOOD = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIE" + "A" * 42 + " me@here"

    def bad(self, text: str, says: str) -> None:
        """It isn't a public key, and the error says why."""
        with self.assertRaises(ValueError) as e:
            m.parse_public_key(text.encode())
        self.assertIn(says, str(e.exception))

    def test_good(self):
        key = m.parse_public_key(self.GOOD.encode() + b"\r\n")
        self.assertEqual((key.line, key.kind, key.alone), (self.GOOD, "ED25519", True))
        self.assertTrue(key.fingerprint.startswith("SHA256:"))
        self.assertFalse(m.parse_public_key(b"# mine\n" + self.GOOD.encode()).alone)

    def test_not_one(self):
        self.bad("-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n", "private key")
        self.bad(self.GOOD + "\n-----BEGIN RSA PRIVATE KEY-----\n", "private key")
        self.bad("", "isn't a public key")
        self.bad("---- BEGIN SSH2 PUBLIC KEY ----\nabc\n", "isn't a public key")
        self.bad("ssh-rsa " + self.GOOD.split()[1], "isn't a public key")  # says one type, is another
        self.bad("ssh-ed25519 AAAA", "isn't a public key")
        self.bad('command="x" ' + self.GOOD, "isn't a public key")
        self.bad(self.GOOD + "\n" + self.GOOD, "2 keys")

    def test_fingerprint_is_ssh_keygens(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "k")
            text = make_key(path)
            self.assertIn(m.parse_public_key(text.encode()).fingerprint, m._key_info(path))


class OptionTests(unittest.TestCase):
    def test_only_what_is_in_the_way(self):
        self.assertEqual(m.undisturbed({"requesttty": ["auto"], "sessiontype": ["default"]}), [])
        self.assertEqual(m.undisturbed({"requesttty": ["force"], "remotecommand": ["tmux"], "batchmode": ["yes"]}),
                         ["-o", "RemoteCommand=none", "-o", "RequestTTY=no", "-o", "BatchMode=no"])

    def test_passwords_switched_off(self):
        on = {"passwordauthentication": ["yes"], "kbdinteractiveauthentication": ["no"]}
        self.assertEqual(m.allow_password(on), ["-o", "KbdInteractiveAuthentication=yes"])
        self.assertEqual(m.allow_password({k: ["yes"] for k in on}), [])
        off = {"passwordauthentication": ["no"], "kbdinteractiveauthentication": ["no"]}
        self.assertIn("PasswordAuthentication=yes", m.allow_password(off))
        self.assertIn("PreferredAuthentications=publickey,keyboard-interactive,password",
                      m.allow_password({"preferredauthentications": ["publickey"]}))

    def test_which_key_logged_in(self):
        log = ("debug1: Offering public key: /a RSA SHA256:one explicit\n"
               "debug1: Authenticated to bastion using \"publickey\".\n"
               "debug1: Offering public key: /b RSA SHA256:two explicit\n"
               "debug1: Server accepts key: /b RSA SHA256:two explicit\n"
               "Authenticated to web1 using \"publickey\".\n")
        self.assertEqual(m.accepted_key(log), "SHA256:two")
        self.assertEqual(m.accepted_key("nothing"), "")


class ScriptTests(unittest.TestCase):
    """What runs on the server, in whatever login shell it has."""
    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.file = os.path.join(self.home, ".ssh/authorized_keys")

    def run_it(self, line: str = "ssh-ed25519 AAAAnew me@here", shell: str = "sh") -> subprocess.CompletedProcess[str]:
        """Run what the server runs, in that shell. line is the key it gets."""
        return subprocess.run([shell, "-c", m.ADD_KEY], input=line + "\n", text=True, capture_output=True,
                              env={**os.environ, "HOME": self.home})

    def test_new_file(self):
        self.assertIn(m.KEY_ADDED, self.run_it().stdout.splitlines())
        with open(self.file) as f:
            self.assertEqual(f.read(), "ssh-ed25519 AAAAnew me@here\n")
        self.assertEqual(os.stat(self.file).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(self.file)).st_mode & 0o777, 0o700)

    def test_twice(self):
        self.run_it()
        self.assertIn(m.KEY_THERE, self.run_it("ssh-ed25519 AAAAnew other").stdout.splitlines())
        with open(self.file) as f:
            self.assertEqual(len(f.readlines()), 1)

    def test_keeps_the_rest(self):
        old = "ssh-rsa AAAAold x\n#ssh-ed25519 AAAAnew me\nssh-ed25519 AAAAnext y"  # commented out, no newline
        write(self.file, old)
        self.assertIn(m.KEY_ADDED, self.run_it().stdout.splitlines())
        with open(self.file) as f:
            self.assertEqual(f.read(), old + "\nssh-ed25519 AAAAnew me@here\n")

    def test_with_options_in_front(self):
        write(self.file, 'from="10.*" ssh-ed25519 AAAAnew me\n')
        self.assertIn(m.KEY_THERE, self.run_it().stdout.splitlines())

    def test_cant_write(self):
        write(os.path.join(self.home, ".ssh"), "a file")
        done = self.run_it()
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn(m.KEY_ADDED, done.stdout)

    def test_other_shells(self):
        for shell in ("bash", "zsh", "dash", "tcsh", "csh", "ksh", "fish"):
            if shutil.which(shell):
                with self.subTest(shell):
                    shutil.rmtree(os.path.dirname(self.file), ignore_errors=True)
                    self.assertIn(m.KEY_ADDED, self.run_it(shell=shell).stdout.splitlines())


class InstallCase(ListCase):
    """ListCase with a key, and an ssh that runs commands in a folder standing in for the server."""

    def setUp(self) -> None:
        super().setUp()
        self.key = os.path.join(self.ssh_dir, "id_work")
        self.pub = make_key(self.key)
        self.server = os.path.join(self.home, "server")
        os.mkdir(self.server)
        write(os.path.join(self.bin, "ssh.sh"), SERVER % shutil.which("ssh"))

    def copier(self, usage: str = USAGE) -> None:
        """Add an ssh-copy-id that logs what it's called with and says usage when asked for help."""
        write(os.path.join(self.bin, "ssh-copy-id.sh"), COPY % usage)  # not a new executable, see fake_ssh()
        os.symlink(STUB + "-copy-id", os.path.join(self.bin, "ssh-copy-id"))

    def begin(self, text: str = HOSTS, do: str = ADDED, **env: str) -> Tui:
        """Start sshcfg. do is the shell code ssh-copy-id runs."""
        return self.start(text, SSH_AUTH_SOCK="", SERVER=self.server, COPY_DO=do, **env)

    def copies(self) -> list[str]:
        """The arguments of every ssh-copy-id so far."""
        if not os.path.exists(self.home + "/ssh.log.copy"):
            return []
        with open(self.home + "/ssh.log.copy") as f:
            return f.read().splitlines()

    def installed(self) -> str:
        """The server's authorized_keys."""
        path = os.path.join(self.server, ".ssh/authorized_keys")
        if not os.path.exists(path):
            return ""
        with open(path) as f:
            return f.read()


class CopyIdTests(InstallCase):
    def test_says_what_and_where_then_runs_it(self):
        self.copier()
        t = self.begin()
        t.send("y", "Install a key on web1")
        for text in ("id_work.pub", "deploy@10.0.0.5", "port 2222", "ssh-copy-id"):
            t.wait_for(text)
        self.assertEqual(self.copies(), [])
        t.send("i", "id_work is on web1 now")
        self.assertEqual(self.copies(), [f"-i {self.key}.pub -F {self.config} -- web1"])
        t.send("n", "Installed id_work on web1.")

    def test_already_there(self):
        self.copier()
        t = self.begin(do="exit 0")
        t.send("y", "Install a key")
        t.send("i", "web1 already had id_work")
        self.assertEqual(t.connects(), [])  # ssh-copy-id just logged in with it, no need to check

    def test_failure(self):
        self.copier()
        t = self.begin(do="echo 'Permission denied' >&2; exit 1")
        t.send("y", "Install a key")
        t.send("i", "Press any key to go back")
        self.assertIn("Permission denied", t.screen())
        t.send(" ", "id_work isn't installed on web1")

    def test_cancel(self):
        self.copier()
        t = self.begin()
        t.send("y", "Install a key")
        t.send("\x1b", "q quit")
        self.assertEqual(self.copies() + t.connects(), [])

    def test_unsaved_changes(self):
        self.copier()
        t = self.begin()
        self.pick(t, "web1", "e")
        self.pick(t, "Address")
        self.type(t, "10.9.9.9")
        t.wait_for("> Address 10.9.9.9")
        self.back(t)
        t.send("y", "Save first?")
        t.send("n", "deploy@10.0.0.5")  # what ssh will read, not what we have here
        t.send("n", "q quit")
        t.send("y", "Save first?")
        t.send("y", "Save these changes?")
        t.send("y", "deploy@10.9.9.9")

    def test_unsaved_host(self):
        self.copier()
        t = self.begin()
        t.send("a", "New host")
        self.type(t, "fresh")
        t.wait_for("> Address")
        self.back(t)
        t.send("y", "Save first?")
        self.assertNotIn("without saving", t.redraw())
        t.send("\x1b", "q quit")
        self.assertEqual(self.copies(), [])

    def test_not_a_host(self):
        t = self.begin("Host *.x\n  User u\n")
        t.send("y", "*.x: can't install a key because it isn't a single host")


class DirectTests(InstallCase):
    """Where ssh-copy-id is missing or would get it wrong."""
    def setUp(self):
        super().setUp()
        # hide the system's, everything else has to stay
        for folder in ("/usr/bin", "/bin", "/usr/sbin", "/sbin"):
            for name in os.listdir(folder):
                if name not in ("ssh", "ssh-copy-id") and not os.path.lexists(os.path.join(self.bin, name)):
                    os.symlink(os.path.join(folder, name), os.path.join(self.bin, name))

    def begin(self, text: str = HOSTS, do: str = ADDED, **env: str) -> Tui:
        """Without an ssh-copy-id."""
        return super().begin(text, do, PATH=self.bin, **env)

    def test_somebody_elses_pub(self):
        other = make_key(self.home + "/other", "other@x")
        write(self.key + ".pub", other)
        t = self.begin()
        t.send("y", "id_work.pub belongs to another key")
        t.send("r", "Install a key on web1")
        t.send("i", "id_work is on web1 now")
        self.assertEqual(self.installed().split()[:2], self.pub.split()[:2])

    def test_no_ssh_copy_id(self):
        t = self.begin()
        t.send("y", "ssh-copy-id isn't on this computer")
        t.send("i", "id_work is on web1 now")
        self.assertEqual(self.installed(), self.pub)
        self.assertTrue(t.connects()[0].startswith(f"-a -x -T -F {self.config} -- web1 exec sh -c"))
        self.assertNotIn("AAAA", t.connects()[0])
        t.send("n", "Installed id_work on web1.")
        t.send("y", "Install a key")
        t.send("i", "web1 already had id_work")
        t.send("n")
        t.redraw()
        self.assertEqual(self.installed(), self.pub)

    def test_old_one(self):
        self.copier(OLD)
        t = self.begin()
        t.send("y", "too old")
        t.send("i", "id_work is on web1 now")
        self.assertEqual((self.copies(), self.installed()), ([], self.pub))

    def test_one_kind_of_password_off_is_enough(self):
        self.assertEqual(m.allow_password({"passwordauthentication": ["no"], "kbdinteractiveauthentication": ["yes"]}),
                         ["-o", "PasswordAuthentication=yes"])
        self.assertIn("PreferredAuthentications=gssapi-with-mic,password,keyboard-interactive",
                      m.allow_password({"preferredauthentications": ["gssapi-with-mic,password"]}))

    def test_a_certificate_could_fool_it(self):
        self.copier()
        write(os.path.join(self.ssh_dir, "id_work-cert.pub"), "x")
        t = self.begin()
        t.send("y", "would take a login with your certificate")
        t.send("i", "id_work is on web1 now")
        self.assertEqual((self.copies(), self.installed()), ([], self.pub))

    def test_another_key_could_fool_it(self):
        self.copier()
        make_key(os.path.join(self.ssh_dir, "id_old"))
        t = self.begin(HOSTS.replace("id_work", "id_old"))
        t.send("y", "Install a key")
        t.send("o", "Which key?")
        self.assertIn("used for web1", t.screen())
        self.pick(t, "( ) id_work")
        t.wait_for("could mistake id_old")
        t.send("i", "id_work is on web1 now")
        self.assertEqual((self.copies(), self.installed()), ([], self.pub))

    def test_cant_log_in(self):
        t = self.begin(FAKE_RC="255")
        t.send("y", "Install a key")
        t.send("i", "Press any key to go back")
        t.send(" ", "couldn't connect or log in")

    def test_server_refuses(self):
        write(os.path.join(self.server, ".ssh"), "a file")
        t = self.begin()
        t.send("y", "Install a key")
        t.send("i", "Press any key to go back")
        t.send(" ", "the server didn't take it")

    def test_check_works(self):
        fingerprint = m.parse_public_key(self.pub.encode()).fingerprint
        t = self.begin(FAKE_V=f"debug1: Server accepts key: /k ED25519 {fingerprint} explicit")
        t.send("y", "Install a key")
        t.send("i", "Check")
        self.assertEqual(len(t.connects()), 1)
        t.send("c", "Logging in with it works")
        self.assertIn("PreferredAuthentications=publickey", t.connects()[1])
        self.assertTrue(t.connects()[1].endswith("-- web1 exit"))

    def test_check_fails(self):
        t = self.begin(FAKE_V="deploy@web1: Permission denied (publickey).", CHECK_RC="255")
        t.send("y", "Install a key")
        t.send("i", "Check")
        t.send("c", "logging in with it didn't work: deploy@web1: Permission denied")

    def test_check_used_another_key(self):
        t = self.begin(FAKE_V="debug1: Server accepts key: /k ED25519 SHA256:other explicit")
        t.send("y", "Install a key")
        t.send("i", "Check")
        t.send("c", "with another key")

    def test_offers_to_set_it(self):
        t = self.begin("Host plain other\n  Port 22\n")
        t.send("y", "Install a key")  # the only key there is
        t.send("i", "id_work is on plain now")
        t.send("n", "Use id_work for plain?")
        self.assertIn("other", t.screen())
        t.send("y", "s saves")
        self.assertNotIn("IdentityFile", self.text())
        t.send("s", "+ IdentityFile ~/.ssh/id_work")


    def test_offers_to_set_it_if_the_hosts_own_is_gone(self):
        """ssh doesn't fall back to its standard names once the config says something, even if that leads nowhere."""
        standard = os.path.join(self.ssh_dir, "id_ed25519")
        os.rename(self.key, standard)
        os.rename(self.key + ".pub", standard + ".pub")
        script = write(os.path.join(self.home, "home.py"), REAL_HOME)
        for value in ("~/.ssh/id_work", "none"):
            with self.subTest(value), mock.patch("helpers.SCRIPT", script):
                shutil.rmtree(os.path.join(self.server, ".ssh"), ignore_errors=True)
                t = self.begin(f"Host web1\n  IdentityFile {value}\n")
                t.send("y", "Install a key")
                t.send("i", "id_ed25519 is on web1 now")
                t.send("n", "Use id_ed25519 for web1?")
                t.send("y", "s saves")
                self.save(t)
                self.assertEqual([ln for ln in self.text().splitlines() if "none" in ln], [])
                self.assertIn("IdentityFile ~/.ssh/id_ed25519", self.text())

    def test_set_but_not_saved(self):
        t = self.begin("Host web1\n  Port 22\n")
        t.send("e", "Esc back")
        self.pick(t, "Private keys")
        t.wait_for("New key")
        t.send("\r", "Only offer the chosen")
        t.send("n", "Esc back")
        t.send("\x1b", "q quit")
        t.send("y", "Save first?")
        t.send("n", "Install a key")
        t.send("i", "id_work is on web1 now")
        t.send("n", "is set to use it, s saves that")

    def test_through_a_link(self):
        os.mkdir(os.path.join(self.home, "keys"))
        for end in ("", ".pub"):
            os.rename(self.key + end, os.path.join(self.home, "keys", "id_work" + end))
            os.symlink("../keys/id_work" + end, self.key + end)
        t = self.begin("Host web1\n  IdentityFile ~/keys/id_work\n")
        t.send("K", "> Keys")
        t.send("y", "Install id_work on")
        t.send("\r", "Install a key on web1")
        t.send("i", "id_work is on web1 now")
        t.send("n", "> Keys")
        self.assertNotIn("isn't set to use", t.redraw())


class ConsentTests(InstallCase):
    """They agreed to run the commands in the config they opened, not to ones that turn up later."""
    def test_match_exec_added_from_outside(self):
        ours, theirs = os.path.join(self.home, "ours"), os.path.join(self.home, "theirs")
        text = HOSTS + f'\nMatch exec "touch {ours}"\n  Compression yes\n'
        t = self.start(text, "Match exec", SSH_AUTH_SOCK="", SERVER=self.server, COPY_DO="exit 1")
        t.send("y\r", "q quit")
        self.assertTrue(os.path.exists(ours))
        write(self.config, text + f'\nMatch exec "touch {theirs}"\n  Compression yes\n')
        t.send("y", "The config changed on disk")
        t.send("\x1b", "q quit")
        t.send("y", "Install a key on web1")
        self.assertFalse(os.path.exists(theirs))
        self.assertIn("Match exec", t.redraw())  # ssh will run it, so they have to know
        t.send("n", "q quit")
        self.assertFalse(os.path.exists(theirs))


class PickTests(InstallCase):
    def setUp(self):
        super().setUp()
        self.copier()

    def test_asks_when_unclear(self):
        make_key(os.path.join(self.ssh_dir, "id_two"))
        t = self.begin()
        self.pick(t, "plain", "y")
        t.wait_for("Which key?")
        t.send("\x1b", "q quit")
        self.assertEqual(self.copies(), [])

    def test_no_keys(self):
        os.unlink(self.key)
        os.unlink(self.key + ".pub")
        t = self.begin("Host a\n")
        t.send("y", "no key")
        t.wait_for("Enter a path...")
        t.send("\x1b[B\r", "File name for the new key")

    def test_never_a_private_key(self):
        shutil.copy(self.key, self.key + ".pub")
        t = self.begin()
        t.send("y", "holds a private key")
        self.assertEqual(self.copies() + t.connects(), [])

    def made(self) -> str:
        """The public key as ssh-keygen gets it from the private one. An old one leaves out the comment."""
        return subprocess.run(["ssh-keygen", "-y", "-f", self.key], capture_output=True, text=True, check=True).stdout

    def test_other_key_asks_even_if_theres_just_one(self):
        t = self.begin("Host plain\n  HostName 10.0.0.5\n")
        t.send("y", "Install a key on plain")
        t.send("o", "Which key?")
        self.assertIn("New key", t.redraw())

    def test_missing_pub_is_only_written_after_asking(self):
        os.unlink(self.key + ".pub")
        t = self.begin()
        t.send("y", "has no .pub file")
        self.assertFalse(os.path.exists(self.key + ".pub"))
        t.send("w", "Install a key on web1")
        with open(self.key + ".pub") as f:
            self.assertEqual(f.read(), self.made())

    def test_missing_pub_used_once(self):
        os.unlink(self.key + ".pub")
        t = self.begin()
        t.send("y", "has no .pub file")
        t.send("o", "Install a key on web1")
        t.send("i", "id_work is on web1 now")
        self.assertFalse(os.path.exists(self.key + ".pub"))
        self.assertEqual((self.copies(), self.installed()), ([], self.made()))

    def test_passphrase_goes_to_ssh_keygen(self):
        os.unlink(self.key)
        os.unlink(self.key + ".pub")
        make_key(self.key, "me@here", "-N", "secret")
        os.unlink(self.key + ".pub")
        t = self.begin()
        t.send("y", "has no .pub file")
        t.send("o", "Enter passphrase")
        t.send("wrong\r", "Press any key")
        t.send(" ", "couldn't get the public half")
        t.send("y", "has no .pub file")
        t.send("o", "Enter passphrase")
        t.send("secret\r", "Install a key on web1")

    def test_password_logins_off(self):
        t = self.begin(HOSTS.replace("\n\nHost plain", "\n  PasswordAuthentication no\n"
                                     "  KbdInteractiveAuthentication no\n  RemoteCommand tmux\n\nHost plain"))
        t.send("y", "turns off a way to log in")
        t.send("i", "id_work is on web1 now")
        for option in ("-o RemoteCommand=none", "-o PasswordAuthentication=yes"):
            self.assertIn(option, self.copies()[0])

    def test_small_and_large(self):
        t = self.begin()
        for size in ((10, 60), (60, 200), (24, 80)):
            t.resize(*size)
            t.redraw()
            t.send("y", "Install a key on web1")
            t.wait_for("i install it")
            t.send("n", "web1")
            t.redraw()


if __name__ == "__main__":
    unittest.main()
