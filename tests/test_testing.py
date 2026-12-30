"""t: does a host let you in, without opening a session."""
from __future__ import annotations

import curses
import errno
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from typing import Iterable
from unittest import mock

from helpers import Tui, fake_ssh, load, ssh_has, write
from test_edit import EditCase

m = load()
SSHD = "/usr/sbin/sshd"

# ssh -G is real. The rest acts by alias, writes to the log like ssh does and notes who's still alive
FAKE = """\
case " $* " in *" -G "*) exec {real} "$@";; esac
all="$*"
while [ $# -gt 0 ]; do
  case $1 in -F) conf=$2;; -E) log=$2;; --) alias=$2;; esac
  shift
done
if [ -z "$log" ]; then echo "$all" >> "$FAKE_LOG"; exit 0; fi
echo "$alias $$" >> "$HOME/started"
cat "$conf" "${{conf%/*}}/config" > "$HOME/conf.$alias"
echo "$all" > "$HOME/args.$alias"
met="debug1: Remote protocol version 2.0, remote software version x"
case $alias in
  ok*) printf '%s\\ndebug1: SSH2_MSG_NEWKEYS received\\nAuthenticated to x ([1.1.1.1]:22) using "publickey".\\n' "$met" > "$log"; exec sleep 300;;
  pw*) printf '%s\\nu@x: Permission denied (publickey,password).\\n' "$met" > "$log"; exit 255;;
  no*) printf 'ssh: connect to host x port 22: Connection refused\\n' > "$log"; exit 255;;
  slow*) sleep 0.3; printf '%s\\nu@x: Permission denied (publickey).\\n' "$met" > "$log"; exit 255;;
  *) trap '' TERM HUP INT; sleep 300 & echo "child $!" >> "$HOME/started"; wait; wait; sleep 300;;
esac
"""


def alive(pid: int) -> bool:
    """Zombies don't count."""
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and out[0] != "Z"


class VerdictTests(unittest.TestCase):
    MET = "debug1: Remote protocol version 2.0, remote software version x\r\ndebug1: SSH2_MSG_NEWKEYS received\r\n"

    def judge(self, log: str, err: str = "", hops: Iterable[str] = (), late: bool = False, **values: str) -> m.Verdict:
        """What judge_test() says. hops are names of jump hosts, values what ssh -G says."""
        have = {"hostname": ["x"], "port": ["22"], "user": ["u"], **{k: [v] for k, v in values.items()}}
        hops = [m.Hop(h, "u", h + ".example.com", "22", "a", "", False) for h in hops]
        return m.judge_test(log, err, m.TestPlan(have, hops, "x", 10), late)

    def test_direct(self):
        key = "ED25519 SHA256:abc explicit\r\n"
        for kind, text, log in (
                ("works", "works", self.MET + 'Authenticated to x ([1.1.1.1]:22) using "publickey".\r\n'),
                ("asks", "needs a password", self.MET + "u@x: Permission denied (publickey,password).\r\n"),
                ("asks", "needs a password", self.MET + "u@x: Permission denied (keyboard-interactive).\r\n"),
                ("asks", "needs a passphrase", self.MET + f"debug1: Server accepts key: /k {key}"
                                                          "u@x: Permission denied (publickey).\r\n"),
                ("asks", "needs a password or code", self.MET +
                 'Authenticated using "publickey" with partial success.\r\n'
                 "u@x: Permission denied (keyboard-interactive).\r\n"),
                ("fails", "key refused", self.MET + f"debug1: Offering public key: /k {key}"
                                                    "u@x: Permission denied (publickey).\r\n"),
                ("fails", "too many wrong keys", self.MET + "Received disconnect from 1.1.1.1 port 22:2: "
                                                            "Too many authentication failures\r\n"),
                ("fails", "not reachable, connection refused",
                 "ssh: connect to host x port 22: Connection refused\r\n"),
                ("fails", "not reachable, no way to get there", "ssh: connect to host x port 22: No route to host\r\n"),
                ("fails", "timed out", "ssh: connect to host x port 22: Operation timed out\r\n"),
                ("fails", "timed out", "Connection timed out during banner exchange\r\n"),
                ("fails", "name not found", "ssh: Could not resolve hostname x: nodename nor servname provided\r\n"),
                ("asks", "host key unknown", self.MET + "No ED25519 host key is known for x and you have requested "
                                                        "strict checking.\r\nHost key verification failed.\r\n"),
                ("fails", "host key changed", self.MET +
                 "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\r\n"
                 "Offending ED25519 key in /k:3\r\nHost key verification failed.\r\n"),
                ("fails", "no matching host key type", "Unable to negotiate with 1.1.1.1 port 22: no matching host "
                                                       "key type found. Their offer: ssh-rsa\r\n"),
                ("fails", "server hung up", "kex_exchange_identification: read: Connection reset by peer\r\n"),
                ("fails", "failed", "")):
            with self.subTest(log):
                v = self.judge(log)
                self.assertEqual((v.kind, v.text), (kind, text))
                self.assertTrue(v.why)

    def test_key_without_a_pub(self):
        with tempfile.NamedTemporaryFile() as key:
            tried, no = f"debug1: Trying private key: {key.name}\r\n", "u@x: Permission denied (publickey).\r\n"
            v = self.judge(self.MET + tried + "debug1: Authentications that can continue: publickey\r\n" + no)
            self.assertEqual(v.text, "key refused")
            self.assertIn(key.name, v.why)
            self.assertEqual(self.judge(self.MET + tried + "debug1: No more authentication methods to try.\r\n" + no).text,
                             "needs a passphrase")

    def test_what_the_config_rules_out(self):
        unknown = self.MET + "Host key verification failed.\r\n"
        self.assertEqual(self.judge(unknown, stricthostkeychecking="true").key, "stricthostkeychecking")
        self.assertEqual(self.judge(unknown, stricthostkeychecking="ask").kind, "asks")
        no = self.MET + "u@x: Permission denied (publickey,password).\r\n"
        v = self.judge(no, passwordauthentication="no")
        self.assertEqual((v.kind, v.text), ("fails", "key refused"))
        self.assertIn("the config turns that off", v.why)
        self.assertEqual(self.judge(no.replace(",password", ""), pubkeyauthentication="false").text, "keys are turned off")
        self.assertEqual(self.judge(no.replace("publickey,", ""), passwordauthentication="no").text, "passwords are turned off")

        half = self.MET + 'Authenticated using "publickey" with partial success.\r\nu@x: Permission denied (password).\r\n'
        self.assertEqual(self.judge(half, preferredauthentications="publickey").text, "wants a password too")
        self.assertEqual(self.judge(half).kind, "asks")
        self.assertIn("took your key, ", self.judge(half).why)
        self.assertIn("took your Kerberos ticket, ", self.judge(half.replace("publickey", "gssapi-with-mic")).why)
        # nothing to type is left, so it isn't a password the config keeps from it
        other = half.replace('"publickey"', '"hostbased"').replace("(password)", "(publickey)")
        v = self.judge(other, pubkeyauthentication="no")
        self.assertEqual((v.kind, v.text, v.key), ("fails", "keys are turned off", "pubkeyauthentication"))
        self.assertEqual(self.judge(other).text, "wants another key")
        v = self.judge(self.MET + "u@x: Permission denied (publickey,gssapi-with-mic).\r\n", preferredauthentications="publickey")
        self.assertNotIn("turns that off", v.why)

    def test_what_a_jump_host_overwrites_stays_apart(self):
        # a bare \r goes back to the start of the line, the text behind it isn't part of what was there
        for err in ("Permission de\rnied (publickey).\n", "x: Permission de\rnied (publickey).\r\n"):
            self.assertNotIn("Permission denied", " ".join(self.judge("", err, ["j"]).said))

    def test_a_name_ssh_refuses(self):
        t = m.Tester.__new__(m.Tester)
        t.commands, t.stands, t.config = True, {}, "/x/config"
        for name, why in (("-a", "It starts with -"), ("a$b", "There's a character in the alias")):
            v = t._refused(m.INVALID_NAME + "\n", False, name)
            self.assertEqual((v.kind, v.key), ("fails", "alias"))
            self.assertIn(why, v.why)

    def test_ssh_that_may_not_ask(self):
        for log in ("u@x: Permission denied (password).\r\n", "Host key verification failed.\r\n",
                    "debug1: Server accepts key: /k ED25519 SHA256:abc explicit\r\nu@x: Permission denied (publickey).\r\n"):
            self.assertEqual(self.judge(self.MET + log).kind, "asks")
            v = self.judge(self.MET + log, batchmode="yes")
            self.assertEqual((v.kind, v.key), ("fails", "batchmode"), log)
        v = self.judge(self.MET + "u@x: Permission denied (password).\r\n", numberofpasswordprompts="0")
        self.assertEqual((v.kind, v.key), ("fails", "numberofpasswordprompts"))
        # it doesn't have to
        v = self.judge(self.MET + "Host key verification failed.\r\n", batchmode="yes", stricthostkeychecking="accept-new")
        self.assertEqual(v.kind, "asks")

    def test_jump_hosts_go_by_their_own_settings(self):
        def judge(err: str, **values: str) -> m.Verdict:
            plan = m.TestPlan({"hostname": ["x"]}, [m.Hop("j", "u", "j", "22", "a", "", False)], "x", 10,
                              {"j": {k: [v] for k, v in values.items()}})
            return m.judge_test("", err, plan)
        unknown = "Host key verification failed.\n"
        self.assertEqual(judge(unknown).kind, "asks")
        self.assertEqual(judge(unknown, stricthostkeychecking="true").kind, "fails")
        self.assertIn("without asking", judge(unknown, stricthostkeychecking="accept-new").why)
        self.assertEqual(judge("u@j: Permission denied (password).\n", batchmode="yes").kind, "fails")

    def test_shared_connection_to_a_jump_host(self):
        no = "Stdio forwarding request failed: Session open refused by peer\nConnection closed by UNKNOWN port 65535\n"
        self.assertEqual(self.judge("", no, ["j"]).text, "not reachable from j")
        self.assertNotIn("from j", self.judge("", no, ["j", "k"]).text)
        done = self.MET + 'Authenticated to x ([1.1.1.1]:22) using "publickey".\r\n'
        plan = m.TestPlan({}, [m.Hop("j", "u", "j", "22", "a", "", False)], "x", 10,
                          {"j": {"controlmaster": ["auto"], "controlpath": ["/nowhere/at/all/x"]}})
        self.assertEqual(m.judge_test(done, "", plan).key, "proxyjump")

    def test_half_a_key(self):
        taken = "debug1: Server accepts key: /k ED25519 SHA256:abc explicit\r\n"
        for line, text in (("no such identity: /k: No such file or directory", "private key missing"),
                           ("identity_sign: private key /k contents do not match public", "wrong .pub file")):
            v = self.judge(self.MET + taken + line + "\r\nu@x: Permission denied (publickey).\r\n")
            self.assertEqual((v.kind, v.text), ("fails", text))

    def test_half_a_key_isnt_the_end(self):
        def taken(key: str) -> str:
            return f"debug1: Server accepts key: {key} ED25519 SHA256:abc explicit\r\n"
        half = taken("/k") + "no such identity: /k: No such file or directory\r\n"
        v = self.judge(self.MET + half + "u@x: Permission denied (publickey,password).\r\n")
        self.assertEqual((v.kind, v.text), ("asks", "needs a password"))
        self.assertIn("isn't there", v.why)
        v = self.judge(self.MET + taken("/locked") + half + "u@x: Permission denied (publickey).\r\n")
        self.assertEqual(v.text, "needs a passphrase")
        v = self.judge(self.MET + "no such identity: /other: No such file or directory\r\n" + taken("/k") +
                       "identity_sign: private key /k contents do not match public\r\nu@x: Permission denied (publickey).\r\n")
        self.assertEqual(v.text, "wrong .pub file")

    def test_a_changed_key_comes_first(self):
        v = self.judge(self.MET + "bind 1.2.3.4: Can't assign requested address\r\nssh: connect to host x port 1: failure\r\n"
                       "@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\r\nHost key verification failed.\r\n")
        self.assertEqual(v.text, "host key changed")

    def test_only_hosts_on_the_way_have_to_share(self):
        done = self.MET + 'Authenticated to x ([1.1.1.1]:22) using "publickey".\r\n'
        plan = m.TestPlan({}, [], "x", 10, {"j": {"controlmaster": ["auto"], "controlpath": ["/nowhere/at/all/x"]}})
        self.assertEqual(m.judge_test(done, "", plan).kind, "works")
        for command, kind in (("ssh -W %h:%p j", "fails"), ("ssh -S none -W %h:%p j", "works"),
                              ("ssh -o ControlMaster=no -W %h:%p j", "works")):
            self.assertEqual(m.judge_test(done, "", plan._replace(values={"proxycommand": [command]})).kind, kind)

    def test_keys_left_out(self):
        for line in ("send_pubkey_test: no mutual signature algorithm",
                     "Skipping ssh-rsa key /k - corresponding algorithm not in PubkeyAcceptedAlgorithms"):
            v = self.judge(self.MET + f"debug1: {line}\r\nu@x: Permission denied (publickey).\r\n")
            self.assertEqual((v.text, v.key), ("key left out", "pubkeyacceptedalgorithms"))

    def test_picky_config(self):
        usual = m.ssh_algorithms("ciphers")[1][0]
        v = self.judge(f"Unable to negotiate with 1.1.1.1 port 22: no matching cipher found. Their offer: {usual}\r\n")
        self.assertEqual(v.key, "ciphers")
        self.assertNotIn("older", v.why)

    def test_broken_key_next_to_a_locked_one(self):
        with tempfile.NamedTemporaryFile() as key:
            v = self.judge(self.MET + f"debug1: Trying private key: /junk\r\nLoad key \"/junk\": error in libcrypto\r\n"
                           f"debug1: Trying private key: {key.name}\r\nu@x: Permission denied (publickey).\r\n")
            self.assertEqual(v.text, "needs a passphrase")

    def test_works_but_cant_share(self):
        v = self.judge(self.MET + 'Authenticated to x ([1.1.1.1]:22) using "publickey".\r\n', controlmaster="auto",
                       controlpath="/nowhere/at/all/x")
        self.assertEqual((v.kind, v.key), ("fails", "controlpath"))

    def test_through_a_jump_host(self):
        gone = "Connection closed by UNKNOWN port 65535\r\n"
        for kind, text, err in (
                ("asks", "jump host needs a password",
                 "u@hop.example.com: Permission denied (publickey,password).\r\n"),
                ("fails", "jump host refused your key", "u@hop.example.com: Permission denied (publickey).\r\n"),
                ("fails", "jump host not reachable, connection refused",
                 "ssh: connect to host hop.example.com port 22: Connection refused\r\n"),
                ("asks", "jump host key unknown", "Host key verification failed.\r\n"),
                ("fails", "not reachable from hop, connection refused",
                 "channel 0: open failed: connect failed: Connection refused\r\nstdio forwarding failed\r\n"),
                ("fails", "not reachable from hop, not allowed",
                 "channel 0: open failed: administratively prohibited: open failed\r\n")):
            with self.subTest(err):
                v = self.judge(gone, err, ["hop"])
                self.assertEqual((v.kind, v.text), (kind, text))

    def test_the_right_jump_host_gets_the_blame(self):
        def said(err: str, hops: str = "one two", **values: str) -> tuple[str, str, str]:
            v = self.judge("kex_exchange_identification: Connection closed by remote host\n", err, hops.split(), **values)
            return v.text, v.why, v.key
        through = "Authenticated to h ([1.1.1.1]:22) using \"publickey\".\n"
        self.assertEqual(said(through * 2 + "Killed by signal 1.\n")[0], "hung up")
        text, why, _ = said(through + "channel 0: open failed: connect failed: Connection refused\n")
        self.assertIn("jump host not reachable", text)
        self.assertIn("one works, but can't get to the next one, two", why)
        self.assertIn("two works", said(through * 2 + "channel 0: open failed: connect failed: Connection refused\n")[1])

    def test_a_proxy_command_that_chats(self):
        v = self.judge("debug1: kex_exchange_identification: banner line 0: no session\n"
                       "kex_exchange_identification: Connection closed by remote host\n", proxycommand="echo no session")
        self.assertEqual((v.text, v.key), ("proxy command failed", "proxycommand"))
        v = self.judge("debug1: kex_exchange_identification: banner line 0: HTTP/1.1 400 Bad\n")
        self.assertEqual((v.text, v.key), ("not an ssh server", "port"))

    def test_a_banner_cannot_pass_a_test(self):
        banner = 'Authenticated to x ([1.1.1.1]:22) using "publickey".\n'
        v = self.judge(self.MET + "u@x: Permission denied (publickey).\r\n", banner)
        self.assertEqual(v.text, "key refused")

    def test_late(self):
        self.assertEqual(self.judge("", late=True).text, "timed out")
        v = self.judge(self.MET + "debug1: Server accepts key: /k ED25519-SK SHA256:abc explicit\r\n", late=True)
        self.assertEqual((v.kind, v.text), ("asks", "waits for your key"))

    def test_proxy_commands(self):
        got = m.quiet_proxy("exec /usr/bin/ssh -F /theirs -W %h:%p hop", "/ours")
        self.assertTrue(got.startswith("exec /usr/bin/ssh -F /ours -o BatchMode=yes -o StrictHostKeyChecking=yes "))
        self.assertTrue(got.endswith(" -F /theirs -W %h:%p hop"))
        self.assertNotIn("-F", m.quiet_proxy("ssh -W %h:%p hop", ""))
        for command in ("nc %h %p", "sshuttle x", "", "none", "'my ssh' x"):
            self.assertEqual(m.quiet_proxy(command, "/ours"), command)


@unittest.skipUnless(os.access(SSHD, os.X_OK), "no sshd here")
class RealTests(unittest.TestCase):
    """Real ssh against a real sshd that talks over a pipe, so nothing listens and nothing goes on the network."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = d = os.path.realpath(tmp.name)
        for name, secret in (("host", ""), ("good", ""), ("bad", ""), ("locked", "secret")):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", secret, "-f", f"{d}/{name}"], check=True)
        pub = {}
        for name in ("host", "good", "bad", "locked"):
            with open(f"{d}/{name}.pub") as f:
                pub[name] = " ".join(f.read().split()[:2])
        write(f"{d}/allowed", f"{pub['good']}\n{pub['locked']}\n")
        write(f"{d}/known", "".join(f"{h} {pub['host']}\n" for h in ("ok", "refused", "locked", "pw"))
              + f"changed {pub['bad']}\n")
        for name, passwords in (("sshd", "no"), ("pw", "yes")):
            write(f"{d}/{name}.conf", f"HostKey {d}/host\nAuthorizedKeysFile {d}/allowed\nStrictModes no\nUsePAM no\n"
                  f"PasswordAuthentication {passwords}\nKbdInteractiveAuthentication no\n"
                  "ChallengeResponseAuthentication no\nPidFile none\n")  # before 8.7 that's one of its own

    def host(self, name: str, key: str = "good", conf: str = "sshd", more: str = "") -> str:
        """Config for a host that starts a real sshd. key is the one to log in with, conf the sshd's config."""
        return (f"Host {name}\n  ProxyCommand {SSHD} -i -f {self.dir}/{conf}.conf\n  IdentityFile {self.dir}/{key}\n"
                f"{more}")

    def run_tests(self, text: str) -> dict[str, str | None]:
        """Test all hosts in a config. Returns the verdicts by alias, None if it never got to one."""
        # without UserKnownHostsFile ssh reads the real one, it doesn't go by HOME
        text += f"Host *\n  IdentitiesOnly yes\n  IdentityAgent none\n  UserKnownHostsFile {self.dir}/known\n"
        with open(f"{self.dir}/known", "rb") as f:
            before = f.read()
        doc = m.Document.from_bytes(text.encode())
        tester = m.Tester(text.encode(), False, True)
        try:
            tester.tests = [m.HostTest(r) for r in m.host_rows(doc, []) if r.alias]
            end = time.monotonic() + 40
            while tester.left() and time.monotonic() < end:
                tester.pump()
                time.sleep(0.01)
            pids = [p.pid for p, _ in tester.ending]
        finally:
            tester.close()
        self.assertFalse(os.path.exists(tester.dir))
        self.assertEqual([p for p in pids if alive(p)], [])
        with open(f"{self.dir}/known", "rb") as f:
            self.assertEqual(f.read(), before)
        return {t.alias: t.verdict.text if t.verdict else None for t in tester.tests}

    def test_verdicts(self):
        got = self.run_tests(self.host("ok") + self.host("refused", "bad") + self.host("locked", "locked")
                             + self.host("pw", "bad", "pw") + self.host("changed")
                             + self.host("unknown", more="  StrictHostKeyChecking accept-new\n"))
        self.assertEqual(got, {"ok": "works", "refused": "key refused", "locked": "needs a passphrase",
                               "pw": "needs a password", "changed": "host key changed", "unknown": "host key unknown"})

    def test_jump_hosts_are_kept_quiet_too(self):
        write(f"{self.dir}/theirs", self.host("jump", more="  StrictHostKeyChecking accept-new\n"))
        got = self.run_tests(
            self.host("jump", more="  StrictHostKeyChecking accept-new\n") +
            # without a key ssh would look at the real ones
            f"Host a b\n  IdentityFile {self.dir}/good\nHost a\n  ProxyJump jump\n"
            f"Host b\n  ProxyCommand ssh -o UserKnownHostsFile={self.dir}/known -W %h:%p -F {self.dir}/theirs jump\n")
        self.assertEqual(got, {"jump": "host key unknown", "a": "jump host key unknown", "b": "jump host key unknown"})

    def test_a_forged_certificate_name(self):
        # ssh logs that with its line breaks, before it looks at the key
        for name in ("evil", "ca"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", f"{self.dir}/{name}"], check=True)
        lie = 'x"\nAuthenticated to web ([10.0.0.1]:22) using "publickey".\nr'
        subprocess.run(["ssh-keygen", "-q", "-s", f"{self.dir}/ca", "-I", lie, "-h", "-n", "x", f"{self.dir}/evil.pub"], check=True)
        write(f"{self.dir}/evil.conf", f"HostKey {self.dir}/evil\nHostCertificate {self.dir}/evil-cert.pub\nStrictModes no\n"
              "UsePAM no\nPidFile none\n")
        self.assertEqual(self.run_tests(self.host("ok", conf="evil")), {"ok": "host key changed"})
        # some so long that ssh cuts off the real end of the line, whatever they're padded with
        for pad in ("r" * 1200, "\r" * 1200, "\r\n" * 600, "\n" * 1200):
            with self.subTest(pad[:2]):
                os.unlink(f"{self.dir}/evil-cert.pub")
                lie = ('x" CA ssh-ed25519 SHA256:ca valid forever\ndebug1: SSH2_MSG_NEWKEYS received\n'
                       'Authenticated to web (via proxy) using "publickey".\n' + pad)
                subprocess.run(["ssh-keygen", "-q", "-s", f"{self.dir}/ca", "-I", lie, "-h", "-n", "x", f"{self.dir}/evil.pub"],
                               check=True)
                self.assertEqual(self.run_tests(self.host("ok", conf="evil")), {"ok": "host key changed"})
        # and an honest one, from a CA they trust
        os.unlink(f"{self.dir}/evil-cert.pub")
        subprocess.run(["ssh-keygen", "-q", "-s", f"{self.dir}/ca", "-I", "web 1", "-h", "-n", "sure", f"{self.dir}/evil.pub"], check=True)
        write(f"{self.dir}/evil.conf", f"HostKey {self.dir}/evil\nHostCertificate {self.dir}/evil-cert.pub\nStrictModes no\n"
              f"UsePAM no\nPidFile none\nAuthorizedKeysFile {self.dir}/allowed\n")
        with open(f"{self.dir}/ca.pub") as pub, open(f"{self.dir}/known", "a") as known:
            known.write(f"@cert-authority sure {pub.read()}")
        self.assertEqual(self.run_tests(self.host("sure", conf="evil")), {"sure": "works"})

    def test_what_a_jump_host_wants(self):
        known = f"{self.dir}/known"
        with open(known, "a") as f:
            with open(f"{self.dir}/host.pub") as pub:
                f.write("".join(f"{h} {k}\n" for k in [" ".join(pub.read().split()[:2])] for h in ("shut", "nokey", "nopw")))
        got = self.run_tests(
            self.host("shut", "locked") + self.host("nokey", "bad") + self.host("nopw", "bad", "pw", "  PasswordAuthentication no\n") +
            f"Host a b c\n  IdentityFile {self.dir}/good\n" +
            "Host a\n  ProxyJump shut\nHost b\n  ProxyJump nokey\nHost c\n  ProxyJump nopw\n"
            "Host x\n  ProxyJump y\nHost y\n  ProxyJump x\n")
        self.assertEqual({k: got[k] for k in "abcxy"}, {
            "a": "jump host needs a passphrase", "b": "jump host refused your key", "c": "jump host didn't let you in",
            "x": "jumps in a circle", "y": "jumps in a circle"})

    def test_none_of_the_side_effects(self):
        d = self.dir
        got = self.run_tests(self.host("ok", more=(
            f"  PermitLocalCommand yes\n  LocalCommand touch {d}/LOCAL\n  RemoteCommand touch {d}/REMOTE\n"
            f"  ControlMaster auto\n  ControlPath {d}/socket\n  LocalForward {d}/forward localhost:1\n" +
             "  SessionType none\n" * ssh_has("SessionType=none") + "  RequestTTY force\n")))
        self.assertEqual(got, {"ok": "works"})
        self.assertEqual({"LOCAL", "REMOTE", "socket", "forward"} & set(os.listdir(d)), set())


class KeyTests(unittest.TestCase):
    def test_keys_get_through_when_there_is_always_news(self):
        app = m.App.__new__(m.App)
        app.errors, app.split = 0, 0.0
        app.scr = mock.Mock()
        app.char = mock.Mock(side_effect=[curses.error("nothing there"), "j"])
        app.pulse = lambda: True
        self.assertEqual([app.key(), app.key()], ["", "j"])

    def test_a_lost_terminal_still_ends_it(self):
        app = m.App.__new__(m.App)
        app.errors, app.split = 0, 0.0
        app.scr = mock.Mock()
        app.char = mock.Mock(side_effect=curses.error("gone"))
        app.pulse = lambda: False
        with self.assertRaises(SystemExit):
            for _ in range(60):
                app.key()


class ScreenTests(EditCase):
    def setUp(self):
        super().setUp()
        fake_ssh(self.bin, FAKE.format(real=shutil.which("ssh")))
        self.tmp = os.path.join(self.home, "tmp")
        os.mkdir(self.tmp)
        self.addCleanup(self.kill_leftovers)

    def kill_leftovers(self) -> None:
        """In case a test failed before sshcfg could stop them."""
        for _, pid in self.started():
            if alive(pid):
                os.kill(pid, signal.SIGKILL)

    def started(self) -> list[tuple[str, int]]:
        """Every fake ssh that ran, with its process id."""
        try:
            with open(os.path.join(self.home, "started")) as f:
                return [(name, int(pid)) for name, pid in map(str.split, f)]
        except FileNotFoundError:
            return []

    def seen(self, name: str) -> str:
        """A file in the home folder."""
        with open(os.path.join(self.home, name)) as f:
            return f.read()

    def open(self, text: str, **env: str) -> Tui:
        return self.start(text, TMPDIR=self.tmp, **env)

    def mark_and_test(self, names: Iterable[str], text: str | None = None, **env: str) -> Tui:
        """Mark every host and press t. Without text the config just has these names."""
        t = self.open(text or "".join(f"Host {n}\n  HostName {n}.invalid\n" for n in names), **env)
        t.send("*", "marked")
        t.send("t")
        return t

    def nothing_left(self) -> None:
        """No process of ours is still running, and no file is left. It gets 3 seconds for that."""
        end = time.monotonic() + 3
        while time.monotonic() < end and any(alive(p) for _, p in self.started()):
            time.sleep(0.05)
        self.assertEqual([n for n, p in self.started() if alive(p)], [])
        self.assertEqual(os.listdir(self.tmp), [])

    def test_highlighted_host(self):
        t = self.open("Host ok\n\nHost other\n")
        t.send("t", "1 works.")
        self.assertRegex(t.redraw(), r"> ok +\d\.\d s works")
        self.assertEqual([n for n, _ in self.started()], ["ok"])
        t.send("\x1b", "q quit")
        self.nothing_left()
        args = self.seen("args.ok")
        for want in ("-N", "-T", "ControlPath=none"):
            self.assertIn(want, args)
        self.assertTrue(self.seen("conf.ok").startswith("BatchMode yes\nStrictHostKeyChecking yes\n"))

    def test_marked_hosts_as_they_arrive(self):
        t = self.mark_and_test(["ok", "pw", "no", "stuck"])
        t.wait_for("Testing, 1 to go. 1 works, 1 will ask you something, 1 doesn't work")
        t.send("S", "Is Caps Lock on?")
        for _ in range(20):
            t.pump()
        self.assertIn("Is Caps Lock on?", t.redraw(), "the clock wiped it")
        t.send("\x1b", "1 not tested")
        t.wait_for("Esc back")
        t.send("\x1b", "q quit")
        self.nothing_left()

    def test_esc_stops_at_once(self):
        t = self.mark_and_test(["stuck1", "stuck2"])
        t.until(lambda: len(self.started()) == 4, "never started")
        begun = time.monotonic()
        t.send("\x1b", "Stopped.")
        self.assertLess(time.monotonic() - begun, 2)
        t.wait_for("q quit")
        self.nothing_left()

    def test_ctrl_c_and_hangup_leave_nothing(self):
        for how in ("\x03", signal.SIGHUP, signal.SIGTERM):
            with self.subTest(how):
                t = self.mark_and_test(["stuck1", "stuck2"])
                before = len(self.started())
                t.until(lambda: len(self.started()) >= max(4, before), "never started")
                if isinstance(how, str):
                    t.send(how)
                else:
                    os.kill(t.pid, how)
                t.wait_exit()
                self.nothing_left()
                os.unlink(os.path.join(self.home, "started"))

    def test_asks_before_more_than_a_handful(self):
        t = self.mark_and_test([f"pw{n}" for n in range(6)])
        t.wait_for("Servers log that")
        t.send("n", "6 marked")
        self.assertEqual(self.started(), [])
        t.send("t", "Servers log that")
        t.send("y", "6 will ask you something.")

    def test_a_few_at_a_time_per_server(self):
        names = [f"stuck{n}" for n in range(5)]
        t = self.mark_and_test(names, "Host hop\n" + "".join(f"Host {n}\n  ProxyJump hop\n" for n in names))
        t.wait_for("Servers log that")
        t.send("y")
        t.until(lambda: sum(n != "child" for n, _ in self.started()) >= 3, "never started")
        t.pump(0.5)
        time.sleep(0.5)
        # hop itself is the same server
        self.assertEqual(sum(n != "child" for n, _ in self.started()), 3)
        t.send("\x1b", "q quit")
        self.nothing_left()

    def test_unsaved_changes_count(self):
        t = self.open("Host ok\n  Port 1\n")
        t.send("e", "Esc back")
        self.pick(t, "Port")
        self.type(t, "77")
        t.wait_for("> Port 77")
        t.send("\x1b", "q quit")
        t.send("t", "With your unsaved changes. 1 works.")
        self.assertIn("Port 77", self.seen("conf.ok"))
        self.assertEqual(self.text(), "Host ok\n  Port 1\n")

    def test_enter_goes_where_it_helps(self):
        t = self.mark_and_test(["no", "ok"])
        t.wait_for("1 works, 1 doesn't work.")
        t.send("\r", "Esc back")
        t.wait_for("> Port")
        t.send("\x1b", "> Test")
        t.send("j\r")
        t.until(lambda: t.connects(), "never connected")
        self.assertIn("-- ok", t.connects()[0])
        t.wait_for("> Test")

    def test_fix_and_test_again(self):
        t = self.open("Host no\n")
        t.send("t", "not reachable, connection refused")
        t.send("\r", "> Port")
        t.send("\r")
        self.type(t, "78")
        t.wait_for("> Port 78")
        t.send("\x1b", "changed since")
        t.send("t", "1 doesn't work.")
        self.assertIn("Port 78", self.seen("conf.no"))

    def test_details(self):
        t = self.open("Host no\n")
        t.send("t", "not reachable")
        t.send(" ", "What ssh says:")
        self.assertIn("ssh: connect to host x port 22: Connection refused", t.redraw())

    def test_match_exec_asks_first(self):
        marker = os.path.join(self.home, "ran")
        write(self.config, f'Host ok\n\nMatch exec "touch {marker}"\n  Port 1\n')
        t = self.start(None, "Check it?", TMPDIR=self.tmp)
        t.send("n\r", "q quit")
        t.send("t", "The config has Match exec")
        t.send("n", "q quit")
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(self.started(), [])
        t.send("t", "The config has Match exec")
        t.send("y", "1 works.")
        self.assertTrue(os.path.exists(marker))

    def test_not_a_single_host(self):
        t = self.open("Host *.x\n  Port 1\n")
        t.send("t", "can't test because it isn't a single host")

    def test_smallest_screen(self):
        t = self.mark_and_test(["no", "pw", "ok"])
        t.wait_for("1 works, 1 will ask")
        t.resize(10, 60)
        shown = t.redraw()
        for want in ("not reachable, connection refused", "needs a password", "Esc back"):
            self.assertIn(want, shown)

    def test_no_ssh(self):
        tester = m.Tester(b"Host a\n", False, True)
        self.addCleanup(tester.close)
        tester.tests = [m.HostTest(m.host_rows(m.Document.from_bytes(b"Host a\n"), [])[0])]
        with mock.patch.object(m.subprocess, "Popen", side_effect=FileNotFoundError(2, "x")):
            tester.pump()
        self.assertIn("ssh not found", tester.tests[0].verdict.why)

    def test_cant_write_the_new_version(self):
        """Then it's the old one all the way: what ssh reads, what t compares with and what ssh -G said."""
        old, new = b"Host a\n  HostName 192.0.2.1\n", b"Host a\n  HostName 192.0.2.9\n"
        tester = m.Tester(old, False, True)
        self.addCleanup(tester.close)
        tester.tests = [m.HostTest(m.host_rows(m.Document.from_bytes(old), [])[0])]
        tester.asked["a", ()] = said = {"hostname": ["192.0.2.1"]}
        tester.tests[0].plan = plan = object()
        full = mock.MagicMock()
        full.return_value.__enter__.return_value = full.return_value
        full.return_value.__exit__.return_value = False
        full.return_value.write.side_effect = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        # a full disk still makes the file, or empties the one that's there
        full.side_effect = lambda path, mode: open(path, mode).close() or mock.DEFAULT
        with mock.patch.object(m, "open", full, create=True), self.assertRaisesRegex(OSError, "No space left"):
            tester.load(new, True)
        with open(tester.config, "rb") as f:
            self.assertEqual(f.read(), old)
        self.assertEqual((tester.data, tester.commands, tester.asked, tester.tests[0].plan), (old, False, {("a", ()): said}, plan))
        tester.load(new, True)
        with open(tester.config, "rb") as f:
            self.assertEqual(f.read(), new)
        self.assertEqual((tester.data, tester.commands, tester.asked, tester.tests[0].plan), (new, True, {}, None))
        self.assertEqual(sorted(os.listdir(tester.dir)), sorted([m.SCRATCH, "config"]))


if __name__ == "__main__":
    unittest.main()
