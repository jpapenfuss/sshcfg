"""Making a key from the Private keys picker. The real ssh-keygen in a temp home, or a stub where it has to fail."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from typing import Any, Callable
from unittest import mock

from helpers import STUB, Tui, doc, load, since, write
from test_edit import EditCase

m = load()
REAL = shutil.which("ssh-keygen")
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\n"
# answers what sshcfg asks about types like the real one, then does what the test wants
STUB_KEYGEN = """\
case " $* " in
*" sshcfg "*|*" -b 1 "*|*" -lf "*) exec {real} "$@";;
esac
for a in "$@"; do echo "$a"; done > "$HOME/keygen.log"
for out; do :; done
{do}
"""


class NameTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        patch = mock.patch.dict(os.environ, HOME=self.home)
        patch.start()
        self.addCleanup(patch.stop)

    def test_suggestion(self):
        for name, want in (("web1", "id_web1"), ("", "id_key"), ("*.example.com", "id_example-com"), ("id_x", "id_x"),
                           ("-rf /", "id_rf"), ("x.pub", "id_x-pub"), ("a" * 300, "id_" + "a" * 40)):
            self.assertEqual(m.suggest_key_name(name), want)

    def test_suggestion_is_free(self):
        write(self.home + "/.ssh/id_web", KEY)
        write(self.home + "/.ssh/id_web_2.pub", "x")
        os.symlink("/nope", self.home + "/.ssh/id_web_3")
        self.assertEqual(m.suggest_key_name("web"), "id_web_4")

    def test_paths(self):
        ssh = self.home + "/.ssh/"
        os.mkdir(self.home + "/keys")
        for text, want in (("id_a", ssh + "id_a"), ("my key", ssh + "my key"), ("-f", ssh + "-f"),
                           ("~/keys/a", self.home + "/keys/a"), ("/x/a", "/x/a"), ("sub/a", ssh + "sub/a")):
            self.assertEqual(m.new_key_path(text), want)
        for text in ("", "a/", "~/keys", "..", "a.pub", "%h", "a$b", 'a"b', "a\\b", "config", "known_hosts",
                     "Authorized_Keys", "a" * 201):
            with self.assertRaises(ValueError, msg=text):
                m.new_key_path(text)


class TypeTests(unittest.TestCase):
    def types(self, complaint: Callable[[str], str], provider: str = "internal", **env: str) -> list[str]:
        """The key types on offer when ssh-keygen says complaint(type) about each."""
        def run(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(args, 255, "", complaint(args[args.index("-t") + 1]))
        said = subprocess.CompletedProcess([], 0, f"securitykeyprovider {provider}\n", "")
        with mock.patch.object(m.subprocess, "run", run), mock.patch.object(m, "_ssh_g", return_value=said), \
                mock.patch.dict(os.environ, env):
            os.environ.pop("SSH_SK_PROVIDER", None) if not env else None
            return [k.args[1] for k in m.key_types()]

    @staticmethod
    def all(kind: str) -> str:
        return "Invalid ECDSA key length" if kind == "ecdsa" else 'Unsupported option "x" for FIDO enrollment'

    def test_everything(self):
        self.assertEqual(self.types(self.all), ["ed25519", "rsa", "ecdsa", "ed25519-sk", "ecdsa-sk"])

    def test_old(self):
        self.assertEqual(self.types(lambda k: self.all(k) if k == "ecdsa" else "Unsupported certificate option"),
                         ["ed25519", "rsa", "ecdsa"])
        self.assertEqual(self.types(lambda k: "unknown key type " + k), ["ed25519", "rsa"])

    def test_no_library_for_hardware_keys(self):
        self.assertEqual(self.types(self.all, "$SSH_SK_PROVIDER"), ["ed25519", "rsa", "ecdsa"])
        self.assertIn("ed25519-sk", self.types(self.all, "$SSH_SK_PROVIDER", SSH_SK_PROVIDER="/x.so"))

    def test_the_real_one(self):
        self.assertEqual([k.args[1] for k in m.key_types()][:2], ["ed25519", "rsa"])


class StillThereTests(unittest.TestCase):
    def said(self, text: str, *made: str) -> str:
        """What undo adds after taking the IdentityFile lines of text away. made are the keys we made, by name."""
        app = m.App.__new__(m.App)
        app.doc = doc("Host a\n")
        app.made = frozenset(os.path.join(os.path.expanduser("~/.ssh"), name) for name in made)
        return app.still_there(doc(text).lines)

    def test_one_key(self):
        self.assertEqual(self.said("Host a\n  IdentityFile ~/.ssh/new\n", "new"), " The key file is still on disk.")

    def test_one_key_after_another_line(self):
        text = "Host a\n  IdentityFile ~/.ssh/old\n  IdentityFile ~/.ssh/new\n"
        self.assertEqual(self.said(text, "new"), " The key file is still on disk.")

    def test_two_keys(self):
        text = "Host a\n  IdentityFile ~/.ssh/one\n  IdentityFile ~/.ssh/two\n"
        self.assertEqual(self.said(text, "one", "two"), " The key files are still on disk.")

    def test_same_key_twice(self):
        text = "Host a\n  IdentityFile ~/.ssh/new\nHost b\n  IdentityFile ~/.ssh/new\n"
        self.assertEqual(self.said(text, "new"), " The key file is still on disk.")

    def test_not_ours(self):
        self.assertEqual(self.said("Host a\n  IdentityFile ~/.ssh/old\n", "new"), "")


class NewKeyCase(EditCase):
    def stub(self, do: str) -> None:
        """Run do, in sh, instead of ssh-keygen when it would make a key."""
        write(os.path.join(self.bin, "ssh-keygen.sh"), STUB_KEYGEN.format(real=REAL, do=do))
        os.symlink(os.path.join(os.path.dirname(STUB), "ssh-keygen"), os.path.join(self.bin, "ssh-keygen"))

    def picker(self, text: str = "Host a\n  User x\n", host: str = "a", **env: str) -> Tui:
        """In the key picker of a host."""
        t = self.edit(host, text, **env)
        self.pick(t, "Private keys")
        t.wait_for("New key...")
        return t

    def ask(self, t: Tui) -> None:
        """From the picker to the first question."""
        self.pick(t, "New key...")
        t.wait_for("File name for the new key")

    def answer(self, t: Tui, name: str = "", kind: str = "Ed25519") -> None:
        """Everything up to where ssh-keygen starts."""
        self.ask(t)
        if name:
            t.send("\x15" + name)
        t.send("\r", "Type of key")
        self.pick(t, kind)
        t.wait_for("A label at the end of the public key")
        t.send("\r")

    def finish(self, t: Tui, words: str = "long words") -> None:
        """Type a passphrase twice, and wait until the key is there."""
        t.wait_for("Enter passphrase")
        t.send(words + "\r", "same passphrase again")
        t.send(words + "\r")
        # it encrypts the key now, which takes a while on a busy machine
        t.until(lambda: "same passphrase again" not in t.screen(), "ssh-keygen never finished", 30)

    def path(self, name: str) -> str:
        return os.path.join(self.ssh_dir, name)


class MakeTests(NewKeyCase):
    def test_make_and_pick(self):
        t = self.picker()
        self.answer(t)
        self.finish(t)
        t.wait_for("Made ~/.ssh/id_a and picked it. Next: get id_a.pub onto the server")
        self.assertIn("> Private keys id_a", t.redraw())
        self.assertNotIn("Only offer the chosen", t.screen())  # it'd lock them out
        self.assertEqual(stat.S_IMODE(os.stat(self.path("id_a")).st_mode), 0o600)
        with open(self.path("id_a.pub")) as f:
            self.assertRegex(f.read(), r"^ssh-ed25519 \S+ \S+@\S+$")
        # their passphrase, not an empty one
        self.assertTrue(subprocess.run([REAL, "-y", "-P", "", "-f", self.path("id_a")], capture_output=True).returncode)
        t.send("u", "Undid: Private keys on a, now without ~/.ssh/id_a. Ctrl-R redoes it. The key file is still on disk.")
        self.assertTrue(os.path.exists(self.path("id_a")))
        t.send("u", "Nothing to undo")
        t.send("\x12", "Redid")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  User x\n  IdentityFile ~/.ssh/id_a\n")

    @since(8, 6)
    def test_keeps_the_keys_there_are(self):
        write(self.path("id_old"), KEY)
        t = self.picker("Host a\n  IdentityFile ~/.ssh/id_old # mine\n")
        self.answer(t, "my key")
        self.finish(t)
        t.wait_for("picked it")
        self.save(t)
        self.assertEqual(self.text(), 'Host a\n  IdentityFile ~/.ssh/id_old # mine\n  IdentityFile "~/.ssh/my key"\n')

    def test_says_what_ssh_stops_trying(self):
        write(self.path("id_rsa"), KEY)
        t = self.picker()
        self.answer(t)
        self.finish(t)
        t.wait_for("ssh only tries id_rsa here if your agent has it")

    def test_arguments(self):
        self.stub('echo "-----BEGIN OPENSSH PRIVATE KEY-----" > "$out"; echo x > "$out.pub"')
        t = self.picker()
        self.ask(t)
        t.send("\x15-odd\r", "Type of key")
        self.pick(t, "RSA 4096")
        t.wait_for("A label at the end")
        t.send("\x15-C me\r", "Made ~/.ssh/-odd")
        with open(os.path.join(self.home, "keygen.log")) as f:
            self.assertEqual(f.read().splitlines(), ["-t", "rsa", "-b", "4096", "-C", "-C me", "-f", self.path("-odd")])

    def test_no_ssh_folder(self):
        config = os.path.join(self.home, "config")
        write(config, "Host a\n  User x\n")
        os.rmdir(self.ssh_dir)
        self.config = config
        t = self.picker()
        self.ask(t)
        self.assertFalse(os.path.exists(self.ssh_dir))
        t.send("\x1b")
        t.until(lambda: "File name" not in t.screen(), "still asking")
        t.pump(0.1)  # or the next letter counts as Alt
        self.answer(t)
        self.finish(t)
        t.wait_for("Made ~/.ssh/id_a")
        self.assertEqual(stat.S_IMODE(os.stat(self.ssh_dir).st_mode), 0o700)

    def test_marked(self):
        t = self.start("Host web1\n  User x\n\nHost web2\n  IdentityFile ~/k\n\nHost db\n  User y\n")
        t.send("k  e", "2 marked hosts")
        self.pick(t, "Private keys")
        self.answer(t)
        self.finish(t)
        t.send("", "Add or replace?")
        t.send("a", "If you undo, the file ~/.ssh/id_web stays. Next: get id_web.pub onto these servers")
        t.send("u", "The key file is still on disk.")
        t.send("\x12", "Redid")
        self.save(t)
        self.assertEqual(self.text(), "Host web1\n  User x\n  IdentityFile ~/.ssh/id_web\n\nHost web2\n"
                                      "  IdentityFile ~/k\n  IdentityFile ~/.ssh/id_web\n\nHost db\n  User y\n")

    def test_marked_with_a_key_in_common(self):
        t = self.start("Host web1\n  IdentityFile ~/k\n  IdentityFile ~/own\n\nHost web2\n  IdentityFile ~/k\n")
        t.send("k  e", "2 marked hosts")
        self.pick(t, "Private keys")
        self.answer(t)
        self.finish(t)
        t.wait_for("Add or replace?")
        t.send("a", "onto these servers")
        self.save(t)
        self.assertEqual(self.text().count("~/own"), 1)
        self.assertEqual(self.text().count("~/.ssh/id_web\n"), 2)

    def test_marked_and_cancelled_at_the_end(self):
        t = self.start("Host web1\n  User x\n\nHost web2\n  IdentityFile ~/k\n")
        t.send("k  e", "2 marked hosts")
        self.pick(t, "Private keys")
        self.answer(t)
        self.finish(t)
        t.wait_for("Add or replace?")
        t.send("c", "The new key is in ~/.ssh/id_web, but not used here.")


class TroubleTests(NewKeyCase):
    def test_ctrl_c(self):
        t = self.picker()
        self.answer(t)
        t.wait_for("Enter passphrase")
        t.send("\x03", "Cancelled, no key was made.")
        self.assertIn("New key...", t.redraw())
        self.assertEqual([n for n in os.listdir(self.ssh_dir) if "config" not in n], [])

    def test_failure(self):
        self.stub('echo "no luck" >&2; exit 1')
        t = self.picker()
        self.answer(t)
        t.wait_for("no luck")
        t.wait_for("Press any key to go back.")
        t.send("x", "ssh-keygen didn't make a key. Try again")
        self.assertIn("New key...", t.redraw())

    def test_half_a_key(self):
        self.stub('echo x > "$out"; exit 1')
        t = self.picker()
        self.answer(t)
        t.wait_for("Press any key")
        t.send("x", "It left ~/.ssh/id_a behind")
        self.assertTrue(os.path.exists(self.path("id_a")))

    def test_taken_names(self):
        write(self.path("id_a"), KEY)
        write(self.path("other.pub"), "mine")
        t = self.picker()
        self.ask(t)
        self.assertIn("id_a_2", t.redraw())
        t.send("\x15id_a\r", "~/.ssh/id_a exists already")
        t.send("\x15other\r", "~/.ssh/other.pub exists already")
        t.send("\x15config\r", "ssh uses the name config")
        t.send("\x15~/nope/k\r", "There's no folder ~/nope.")
        with open(self.path("other.pub")) as f:
            self.assertEqual(f.read(), "mine")

    def test_made_by_someone_else_meanwhile(self):
        t = self.picker()
        self.ask(t)
        t.send("\r", "Type of key")
        t.send("\r", "A label at the end")
        write(self.path("id_a.pub"), "theirs")
        t.send("\r", "~/.ssh/id_a.pub exists by now, so no key was made.")

    def test_folder_open_to_others(self):
        t = self.picker()
        os.chmod(self.ssh_dir, 0o777)
        self.ask(t)
        t.send("\r", "Close ~/.ssh to others?")
        t.send("c", "File name for the new key")
        self.assertEqual(stat.S_IMODE(os.stat(self.ssh_dir).st_mode), 0o777)
        t.send("\r", "Close ~/.ssh to others?")
        t.send("y", "Type of key")
        self.assertEqual(stat.S_IMODE(os.stat(self.ssh_dir).st_mode), 0o755)

    @unittest.skipUnless(os.getuid(), "root can write anywhere")
    def test_folder_not_writable(self):
        folder = os.path.join(self.home, "keys")
        os.mkdir(folder, 0o500)
        self.addCleanup(os.chmod, folder, 0o700)
        t = self.picker()
        self.ask(t)
        t.send("\x15~/keys/k\r", "Make ~/keys writable?")
        t.send("n", "File name for the new key")
        t.send("\r", "Make ~/keys writable?")
        t.send("y", "Type of key")
        self.assertEqual(stat.S_IMODE(os.stat(folder).st_mode), 0o700)

    @unittest.skipUnless(os.getuid(), "root can write anywhere")
    def test_someone_elses_folder(self):
        t = self.picker()
        self.ask(t)
        t.send("\x15/usr/k\r", "/usr belongs to someone else")

    def test_small_screen(self):
        t = self.picker()
        t.resize(10, 60)
        self.ask(t)
        t.send("\r", "Type of key")
        self.pick(t, "RSA 4096", "")
        t.send("\x1b", "New key...")

    def test_missing_program(self):
        app = m.App.__new__(m.App)
        with mock.patch.object(m.shutil, "which", return_value=None):
            self.assertIsNone(app.new_key())
        self.assertIn("Can't find ssh-keygen", app.note)


if __name__ == "__main__":
    unittest.main()
