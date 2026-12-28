"""The git hooks that keep credentials out. Every secret here is made up, and put together so the hooks don't mind."""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import tempfile
import unittest

HOOKS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".githooks")
BODY = "b3BlbnNz" + "aC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
HEAD = "-----BEGIN OPENSSH PRIVATE" + " KEY-----"
RSA = "-----BEGIN RSA PRIVATE" + " KEY-----"
MIXED = "Ab1" * 20
BAD = {
    "an OpenSSH key": f"{HEAD}\n{BODY}",
    "one in a Python string": f'KEY = "{HEAD}\\n{BODY.strip()}"\n',
    "an old key with a passphrase": f"{RSA}\nProc-Type: 4,ENCRYPTED\nDEK-Info: AES-128-CBC,AB12\n\n{MIXED}\n",
    "only the inside of a key": BODY,
    "a PuTTY key": f"PuTTY-User-Key-File-3: ssh-rsa\nPrivate-Lines: 1\n{MIXED}\n",
    "a public key": "ssh-ed25519 AAAA" + "C3NzaC1lZDI1NTE5AAAAI" + "Ab1" * 14 + "x me@here\n",
    "AWS": "AK" + "IA" + "ABCD1234EFGH5678\n",
    "GitHub": "gh" + "p_" + "Ab1" * 12 + "\n",
    "GitHub's other kind": "github" + "_pat_" + "Ab1" * 12 + "\n",
    "Anthropic": "sk-" + "ant-api03-" + "Ab1" * 12 + "\n",
    "Slack": "xo" + "xb-123456789012-abcdefghij\n",
    "a JWT": "ey" + "JhbGciOiJIUzI1NiJ9.ey" + "JzdWIiOiIxMjM0In0.c2lnbmF0dXJl\n",
    "a password in a URL": "https://me:" + "hunter22@example.com/\n",
    "a password in code": "db_password = " + '"s3cretpass99"\n',
    "a token in JSON": '{"api_key": ' + '"0a1b2c3d4e5f"}\n',
    "a password in YAML": "  password: " + "hunter22xyz\n",
    "a password in an ini file": "db_password = " + "s3cr3t/pass99\n",
    "an AWS secret": "aws_secret_access" + "_key = " + "wJalrXUtnFEMI/K7MDENG/" + "bPxRfiCY1234567890\n",
    "a header": "curl -H 'Authorization: " + "Bearer " + "0a1b2c3d4e5f6a7b8c9d' https://example.com\n",
    "sshpass": "sshpass -p " + "hunter22 ssh a@b\n",
    "an env line": "export API_TOKEN=" + "0a1b2c3d4e5f\n",
}
BAD.update({f"{kind}, all of it in base64": "KEY: " + base64.b64encode(f"-----BEGIN {kind}PRIVATE KEY-----\n{MIXED}\n".encode()).decode() + "\n"
            for kind in ("", "RSA ", "EC ", "OPENSSH ", "ENCRYPTED ")})
FINE = {
    "names in code": "token = next_token2\npassword = config.db.password1\nsecret: str\napi_key = load_key(1234)\n",
    "a certificate in base64": base64.b64encode(f"-----BEGIN CERTIFICATE-----\n{MIXED}\n".encode()).decode() + "\n",
    "a header with no key": f'KEY = "{HEAD}\\n"\nxx\n',
    "a cut off public key": "ssh-ed25519 AAAAnew me@here\n",
    "an algorithm": "sk-ssh-ed25519-cert-v01@openssh.com\n",
    "words": '{"password": "PasswordAuthentication"}\n',
    "a variable": "password=$PASSWORD1234\ntoken: ${{ secrets.TOKEN1234 }}\nhttps://{user}:{pw12}@host/\n",
}


@unittest.skipUnless(shutil.which("git"), "no git here")
class SecretHookTests(unittest.TestCase):
    """Real commits and pushes in a repository of their own."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.repo = self.dir + "/repo"
        # no GIT_ variables, or we'd be in the real repository when a hook runs the tests
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "HOME": self.dir,
                    "GIT_CONFIG_NOSYSTEM": "1"}
        self.git("init", "-q", "--bare", self.dir + "/origin", where=self.dir)
        self.git("init", "-q", self.repo, where=self.dir)
        for key, value in (("user.name", "x"), ("user.email", "x@example.com"), ("core.hooksPath", HOOKS)):
            self.git("config", key, value)
        self.git("remote", "add", "origin", self.dir + "/origin")

    def git(self, *args: str, where: str = "", fails: bool = False) -> str:
        """Run git in the repo. Returns all it printed, and checks that it worked, or that it didn't."""
        run = subprocess.run(["git", *args], cwd=where or self.repo, env=self.env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertEqual(run.returncode != 0, fails, run.stdout)
        return run.stdout

    def put(self, text: str, name: str = "file") -> None:
        """Write a file and stage it."""
        with open(f"{self.repo}/{name}", "w") as f:
            f.write(text)
        self.git("add", "-f", name)

    def test_stops_a_commit(self):
        for what, text in BAD.items():
            with self.subTest(what):
                self.put("first\n" + text)
                said = self.git("commit", "-qm", "x", fails=True)
                self.assertRegex(said, r"file:2: ")
                self.assertNotIn(text.strip()[-12:], said)  # it'd be in the scrollback or a log then

    def test_lets_the_rest_through(self):
        for what, text in FINE.items():
            with self.subTest(what):
                self.put(text)
                self.git("commit", "-qm", "x")

    def test_files_that_are_secrets_by_name(self):
        for name in ("id_ed25519", "id_rsa", ".env", "server.pem", "it's a.p12", ".netrc"):
            with self.subTest(name):
                self.put("x\n", name)
                self.assertIn(name, self.git("commit", "-qm", "x", fails=True))
                self.git("rm", "-qf", "--cached", name)
        self.put("x\n", "id_ed25519.pub")
        self.put("x\n", ".env.example")
        self.git("commit", "-qm", "x")

    def test_goes_by_what_is_staged(self):
        self.put(BODY)
        with open(self.repo + "/file", "w") as f:
            f.write("clean\n")
        self.git("commit", "-qm", "x", fails=True)
        self.git("add", "file")
        with open(self.repo + "/file", "w") as f:
            f.write(BODY)
        self.git("commit", "-qm", "x")

    def test_a_key_in_utf_16(self):
        with open(self.repo + "/key.txt", "wb") as f:
            f.write(f"first\r\n{HEAD}\r\n{BODY}".encode("utf-16"))
        self.git("add", "key.txt")
        self.assertIn("key.txt:2: private key", self.git("commit", "-qm", "x", fails=True))

    def test_line_that_says_it_is_none(self):
        self.put(f"{BODY.strip()}  # not-a-secret\n")
        self.git("commit", "-qm", "x")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.put(f"{BODY.strip()}  # not-a-secret\n{BODY}")
        self.assertIn("file:2: ", self.git("commit", "-qm", "x", fails=True))

    def test_mark_only_covers_its_own_line(self):
        for real in (BAD["an old key with a passphrase"], BODY, BAD["a PuTTY key"]):
            for fake in (f'KEY = "{HEAD}"', '"PuTTY-User-Key-File-3: x"'):
                with self.subTest(real[:20], fake=fake[:20]):
                    self.put(f"{fake}  # not-a-secret\n{real}")
                    self.assertIn("file:2: ", self.git("commit", "-qm", "x", fails=True))

    def test_push_looks_at_tag_messages(self):
        self.put("a\n")
        self.git("commit", "-qm", "x")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.git("tag", "fine")
        self.git("tag", "-am", "version 1", "fine-too")
        self.git("push", "-q", "origin", "fine", "fine-too")
        self.git("tag", "-am", BAD["GitHub"], "v1")
        self.git("tag", "-am", "around it", "v2", "v1")
        for name in ("v1", "v2"):
            self.assertIn("message of tag", self.git("push", "-q", "origin", name, fails=True))

    def test_push_looks_at_every_commit(self):
        self.put("a\n")
        self.git("commit", "-qm", "x")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.put(BODY)
        self.git("commit", "-qnm", "oops")
        self.put("gone again\n")
        self.git("commit", "-qm", "x")
        said = self.git("push", "-q", "origin", "HEAD:refs/heads/main", fails=True)
        self.assertIn("file:1: ", said)
        self.git("push", "-q", "origin", "HEAD:refs/heads/new", fails=True)
        self.git("push", "-q", "origin", ":refs/heads/main")  # deleting one sends nothing

    def test_push_looks_at_messages(self):
        self.put("a\n")
        self.git("commit", "-qm", "x " + BAD["GitHub"])
        self.assertIn("message", self.git("push", "-q", "origin", "HEAD:refs/heads/main", fails=True))

    def test_push_does_not_repeat_what_is_there_already(self):
        self.put(BODY)
        self.git("commit", "-qnm", "old sin")
        self.git("push", "-q", "--no-verify", "origin", "HEAD:refs/heads/main")
        self.put("clean\n")
        self.git("commit", "-qm", "x")
        self.git("push", "-q", "origin", "HEAD:refs/heads/main")


if __name__ == "__main__":
    unittest.main()
