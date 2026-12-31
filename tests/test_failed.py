"""Why it didn't connect. The -v output is what OpenSSH 10.2 says, minus what nobody looks at."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from typing import Any

from helpers import Tui, fake_ssh, load, since, write
from test_ui import UiCase

m = load()

PRINT = "SHA256:iR2ee+ugFAJK4OL130AxuGe8wuqhLM1ZfCu/RN5fJms"
OLD = "SHA256:eoJ5qsU6OM4aKsnAHjuy5SehTHf8toOIRlG/q6CM7GM"
START = "OpenSSH_10.2p1, LibreSSL 3.3.6\n"
HELLO = "debug1: Remote protocol version 2.0, remote software version OpenSSH_10.2\n" \
    "debug1: Authenticating to {}:{} as '{}'\n" \
    f"debug1: Server host key: ssh-ed25519 {PRINT}\n"
AUTH = "debug1: Authentications that can continue: publickey,password\n"
JUMP = "debug1: Setting implicit ProxyCommand from ProxyJump: ssh -F /tmp/c -v -W '[%h]:%p' {0}\n" \
    "debug1: Executing proxy command: exec ssh -F /tmp/c -v -W '[web1]:22' {0}\n"
KEYS = "debug1: SSH2_MSG_NEWKEYS received\n"  # the server's key is fine
IN = 'Authenticated to {} ([10.0.0.1]:22) using "publickey".\r\n'
HUNG_UP = "kex_exchange_identification: Connection closed by remote host\nConnection closed by UNKNOWN port 65535\n"


def hello(host: str = "10.0.0.5", port: int = 22, user: str = "deploy") -> str:
    """What ssh -v prints up to where the server talks back."""
    return START + HELLO.format(host, port, user)


def offer(path: str, more: str = " explicit") -> str:
    """ssh -v offering a key."""
    return f"debug1: Offering public key: {path} ED25519 {OLD}{more}\n" + AUTH


def changed(file: str, line: int = 1, name: str = "10.0.0.5") -> str:
    """ssh finding another host key than the one in file."""
    return ("@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @\n"
            f"Offending ED25519 key in {file}:{line}\n"
            f"Host key for {name} has changed and you have requested strict checking.\nHost key verification failed.\n")


def denied(user: str = "deploy", host: str = "10.0.0.5", methods: str = "publickey") -> str:
    """ssh -v giving up, with what the server would still have taken."""
    return f"debug1: No more authentication methods to try.\n{user}@{host}: Permission denied ({methods}).\n"


def read(own: str, around: str = "", **more: Any) -> m.Failure:
    """read_failure() for a connection to web1. own is ssh's log, around what jump hosts and servers print."""
    return m.read_failure(own.replace("\r", ""), "web1", around=around.replace("\r", ""), **more)


def words(f: m.Failure, algorithm: str = "", **config: str) -> tuple[str, list[m.Try]]:
    """What advise() says about it, in one string, and what to try. config are the host's settings."""
    title, why, tries = m.advise(f, lambda key: config.get(key, ""), algorithm)
    return " ".join([title, *why]), tries


class ReadTests(unittest.TestCase):
    def connect_error(self, reason: str) -> m.Failure:
        """What we make of ssh not getting through, for that reason."""
        return read(START + "debug1: Connecting to 10.0.0.5 [10.0.0.5] port 2222.\n"
                    f"ssh: connect to host 10.0.0.5 port 2222: {reason}\n")

    def test_connection_errors(self):
        for reason, kind in (("Connection refused", "refused"), ("Operation timed out", "timeout"),
                             ("Connection timed out", "timeout"), ("No route to host", "route"),
                             ("Network is unreachable", "route"), ("Permission denied", "blocked")):
            f = self.connect_error(reason)
            self.assertEqual((f.kind, f.host, f.address, f.port), (kind, "web1", "10.0.0.5", "2222"), reason)
            self.assertIn(reason, words(f)[0])

    def test_the_reason_counts_not_the_name(self):
        for name in ("refused.example.com", "timed-out.lab", "no-route.lab", "notknown.example.com", "prohibited.lab"):
            for reason, kind in (("Operation timed out", "timeout"), ("Connection refused", "refused"),
                                 ("No route to host", "route")):
                f = read(START + f"ssh: connect to host {name} port 22: {reason}\n")
                self.assertEqual((f.kind, f.address, f.said), (kind, name, f"ssh: connect to host {name} port 22: {reason}"))
        for reason in ("Name does not resolve", "Try again"):  # not everyone's resolver says "not known"
            self.assertEqual(read(START + f"ssh: Could not resolve hostname web1: {reason}\n").kind, "name", reason)

    def test_name(self):
        for reason in ("nodename nor servname provided, or not known", "Name or service not known",
                       "Temporary failure in name resolution"):
            f = read(START + f"ssh: Could not resolve hostname web1: {reason}\n")
            self.assertEqual((f.kind, f.address), ("name", "web1"))
        self.assertIn("web1 has no address", words(f)[0])
        self.assertIn("Can't find web1", words(f, hostname="web1")[0])

    def test_denied_names_the_keys(self):
        f = read(hello() + AUTH + offer("/k/id work") + offer("me@laptop", " agent") +
                 "debug1: Trying private key: /k/gone\nno such identity: /k/gone: No such file or directory\n" +
                 denied(methods="publickey,password"))
        self.assertEqual((f.kind, f.user), ("denied", "deploy"))
        self.assertEqual(f.offered, ("/k/id work", "me@laptop (agent)"))
        self.assertEqual((f.missing, f.locked), (("/k/gone",), ()))
        said, tries = words(f)
        for part in ("/k/id work", "me@laptop (agent)", "Not there: /k/gone", "also takes a password"):
            self.assertIn(part, said)
        self.assertEqual([t.key for t in tries[:2]], ["user", "identityfile"])

    def test_denied_old_ssh_spelling(self):
        f = read(hello() + f"debug1: Offering public key: RSA {OLD} /k/id_rsa\n" + denied())
        self.assertEqual(f.offered, ("/k/id_rsa",))

    def test_denied_without_a_key(self):
        said, tries = words(read(hello() + AUTH + denied()))
        self.assertIn("No key is set", said)
        self.assertEqual(tries[0].key, "identityfile")

    def test_denied_password_only(self):
        said, tries = words(read(hello() + denied(methods="password,keyboard-interactive")))
        self.assertIn("doesn't take keys", said)
        self.assertEqual([t.key for t in tries], ["user"])

    def test_user_nobody_set(self):
        me = m.local_user()
        f = read(hello(user=me) + denied(me))
        self.assertIn("None is set", words(f)[1][1].help)
        self.assertNotIn("None is set", words(f, user=me)[1][1].help)

    def test_locked_key_isnt_called_wrong(self):
        f = read(hello() + AUTH + offer("/k/enc") + f"debug1: Server accepts key: /k/enc ED25519 {OLD} explicit\n" +
                 denied())
        self.assertEqual(f.locked, ("/k/enc",))
        self.assertIn("needs its passphrase", words(f)[0])

    def test_key_without_a_pub(self):
        # ssh can't offer it first. If it's not locked it goes out right away
        with tempfile.NamedTemporaryFile() as sent, tempfile.NamedTemporaryFile() as locked:
            f = read(hello() + AUTH + f"debug1: Trying private key: {locked.name}\n"
                     f"debug1: Trying private key: {sent.name}\n" + AUTH + denied())
            self.assertEqual((f.offered, f.locked), ((sent.name,), (locked.name,)))
            f = read(hello() + AUTH + f"debug1: Trying private key: {sent.name}\n" + AUTH + denied())
            said, tries = words(f)
            self.assertIn(f"It didn't take the key ssh offered: {sent.name}", said)
            self.assertEqual(tries[0].key, "user")

    def test_agent_wont_sign(self):
        f = read(hello() + AUTH + offer("/k/a", " agent") + f"debug1: Server accepts key: /k/a ED25519 {OLD} agent\n"
                 'sign_and_send_pubkey: signing failed for ED25519 "/k/a" from agent: agent refused operation\n' + denied())
        self.assertEqual((f.unsigned, f.locked), ("agent refused operation", ()))
        said, _ = words(f)
        self.assertIn("agent refused operation", said)
        self.assertNotIn("passphrase", said)

    def test_ways_the_config_turns_off(self):
        f = read(hello() + AUTH + offer("/k/a") + denied(methods="publickey,password"))
        self.assertIn("also takes a password", words(f)[0])
        for config in ({"passwordauthentication": "no"}, {"preferredauthentications": "publickey"}):
            said, tries = words(f, **config)
            self.assertNotIn("If you typed one", said)
            self.assertFalse([t for t in tries if t.install])
            self.assertEqual(tries[-1].key, next(iter(config)))
        said, tries = words(f, pubkeyauthentication="no")
        self.assertIn("Keys are turned off", said)
        self.assertEqual(tries[0].key, "pubkeyauthentication")

    def test_takes_the_connection_and_says_nothing(self):
        f = read(START + "Connection timed out during banner exchange\nConnection to 10.0.0.5 port 22 timed out\n")
        self.assertEqual(f.kind, "mute")
        self.assertNotIn("machine is off", words(f)[0])

    def test_silence_behind_a_jump_host_is_no_answer(self):
        # ssh words it the same when the jump host is still trying
        f = read(START + JUMP.format("b") + "Connection timed out during banner exchange\n", IN.format("b"))
        self.assertEqual(f.kind, "timeout")

    def test_which_setting_turns_it_off(self):
        f = read(hello() + AUTH + offer("/k/a") + denied(methods="publickey,password"))
        config = {"preferredauthentications": "publickey,password", "pubkeyauthentication": "no"}
        self.assertEqual(words(f, **config)[1][0].key, "pubkeyauthentication")
        f = read(hello() + offer("/k/a").replace(AUTH, "") + denied(methods="publickey,gssapi-with-mic"))
        self.assertNotIn("password too", words(f, preferredauthentications="publickey")[0])
        f = read(hello() + AUTH + 'Authenticated using "publickey" with partial success.\n' + denied(methods="password"))
        said, tries = words(f, passwordauthentication="no")
        self.assertIn("not to use one", said)
        self.assertEqual(tries[0].key, "passwordauthentication")

    def test_shared_socket_that_cant_be(self):
        with tempfile.TemporaryDirectory() as folder:
            def trouble(path: str, master: str = "auto") -> str:
                return m.socket_trouble({"controlmaster": [master], "controlpath": [path]})
            self.assertIn("doesn't exist", trouble(folder + "/no/x"))
            os.chmod(folder, 0o500)
            if not os.access(folder, os.W_OK):  # root may
                self.assertIn("can't write", trouble(folder + "/x"))
            os.chmod(folder, 0o700)
            self.assertIn("characters long", trouble(folder + "/" + "x" * 90))
            self.assertEqual((trouble(folder + "/no/x", "false"), trouble("none"), trouble("/tmp/x")), ("", "", ""))
            self.assertEqual(m.socket_trouble({}), "")
        f = read(hello() + KEYS + IN.format("web1"))
        f.socket = "It's too long."
        said, tries = words(f)
        self.assertIn("can't be shared", said)
        self.assertEqual(tries[0].key, "controlpath")

    def test_too_many(self):
        f = read(hello() + AUTH + offer("/k/a") + offer("/k/b") +
                 "Received disconnect from 10.0.0.5 port 22:2: Too many authentication failures\n")
        self.assertEqual((f.kind, len(f.offered)), ("many", 2))
        self.assertIn("identitiesonly", [t.key for t in words(f)[1]])
        self.assertNotIn("identitiesonly", [t.key for t in words(f, identitiesonly="yes")[1]])

    def test_changed_key(self):
        f = read(hello(port=2222) + changed("/h/my known", 12, "[10.0.0.5]:2222"))
        self.assertEqual((f.kind, f.fingerprint), ("changed", PRINT))
        self.assertEqual(f.known, ("/h/my known", 12, "[10.0.0.5]:2222"))
        said, tries = words(f)
        for part in ("Harmless", "Dangerous", "/h/my known, line 12"):
            self.assertIn(part, said)
        self.assertIn(PRINT, tries[0].help)
        self.assertTrue(tries[1].forget)

    def test_changed_key_with_an_alias(self):
        f = read(hello(port=2222) + "debug1: using hostkeyalias: farm\n" + changed("/h/k", 3, "farm"), key_name="farm")
        self.assertEqual(f.known, ("/h/k", 3, "farm"))

    def test_server_cant_pick_another_host_to_forget(self):
        self.assertIsNone(read(hello() + changed("/h/k", 3, "bank.example.com")).known)

    def test_unknown_key(self):
        f = read(hello() + "Host key verification failed.\n")
        self.assertEqual(f.kind, "unknown")
        self.assertIn(PRINT, words(f)[1][0].help)
        self.assertIn("refuses instead of asking", words(f, stricthostkeychecking="yes")[0])

    def test_key_permissions(self):
        f = read(hello() + AUTH + "Permissions 0644 for '/k/my id' are too open.\n"
                 'Load key "/k/my id": bad permissions\n' + denied())
        self.assertEqual(f.kind, "permissions")
        self.assertIn(r"chmod 600 /k/my\ id", words(f, identityfile="/k/my id")[1][0].help)

    def test_algorithms(self):
        for what, option in (("key exchange method", "KexAlgorithms"), ("host key type", "HostKeyAlgorithms"),
                             ("cipher", "Ciphers"), ("MAC", "MACs")):
            f = read(hello() + f"Unable to negotiate with 10.0.0.5 port 22: no matching {what} found. "
                     "Their offer: old-one,older-one,ext-info-s\n")
            self.assertEqual((f.kind, f.option, f.offer), ("algorithms", option, ("old-one", "older-one")))
            self.assertEqual(words(f, "old-one")[1][0][2:4], (option.lower(), "old-one"))
            self.assertIn("can't do any", words(f)[0])
        self.assertEqual(m.old_algorithm("HostKeyAlgorithms", ("nope", "ssh-rsa")), "ssh-rsa")
        self.assertEqual(m.old_algorithm("HostKeyAlgorithms", ("nope",)), "")

    @since(8, 8)  # ssh-rsa was fine until then
    def test_a_picky_config_isnt_an_old_server(self):
        usual = m.ssh_algorithms("ciphers")[1][-1]
        self.assertEqual(m.old_algorithm("Ciphers", ("aes128-cbc", usual)), usual)
        f = read(hello() + "Unable to negotiate with 10.0.0.5 port 22: no matching cipher found. "
                 f"Their offer: aes128-cbc,{usual}\n")
        said, tries = words(f, usual)
        self.assertIn("nothing the config allows", said)
        self.assertNotIn("older", said + str(tries))
        self.assertEqual(tries[0].add, usual)
        self.assertEqual(m.old_algorithm("HostKeyAlgorithms", ("ssh-rsa", "rsa-sha2-512")), "rsa-sha2-512")

    def test_keys_the_config_rules_out(self):
        for kind, add in (("ssh-rsa", "rsa-sha2-512"), ("ssh-ed25519", "ssh-ed25519")):
            f = read(hello() + AUTH + f"debug1: Skipping {kind} key /k/a - corresponding algorithm not in "
                     "PubkeyAcceptedAlgorithms\n" + denied())
            self.assertEqual(words(f)[1][0][2:4], ("pubkeyacceptedalgorithms", add))

    def test_never_asks(self):
        f = read(hello() + AUTH + offer("/k/a") + denied(methods="publickey,password"))
        said, tries = words(f, batchmode="yes")
        self.assertNotIn("If you typed", said)
        self.assertEqual(tries[-1].key, "batchmode")
        f = read(hello() + "Host key verification failed.\n")
        said, tries = words(f, batchmode="yes")
        self.assertNotIn("type yes", said + str(tries))
        self.assertEqual(tries[1].key, "batchmode")
        f = read(hello() + AUTH + "debug1: Server accepts key: /k/a ED25519 " + OLD + "\n" + denied())
        self.assertEqual(words(f, batchmode="yes")[1][0].key, "batchmode")

    def test_an_address_this_machine_doesnt_have(self):
        end = "ssh: connect to host 10.0.0.5 port 22: failure\n"
        for line, key in (("bind 10.9.9.9: Can't assign requested address\n", "bindaddress"),
                          ("bind 10.9.9.9: Cannot assign requested address\n", "bindaddress"),
                          ("getifaddrs: tun9: no suitable addresses\n", "bindinterface")):
            self.assertEqual(words(read(START + line + end))[1][0].key, key)

    def test_a_certificate_that_doesnt_count(self):
        f = read(hello() + "Certificate invalid: expired\nHost key verification failed.\n")
        self.assertEqual((f.kind, f.said), ("unknown", "Certificate invalid: expired"))

    def test_a_second_key(self):
        f = read(hello() + AUTH + 'Authenticated using "publickey" with partial success.\n' + denied())
        said, tries = words(f)
        self.assertNotIn("password", said)
        self.assertEqual(tries[0].key, "identityfile")

    def test_a_key_we_only_have_half_of(self):
        taken = AUTH + "debug1: Server accepts key: /k/a ED25519 " + OLD + "\n"
        for line, want in (("no such identity: /k/a: No such file or directory", "private half isn't there"),
                           ('Load key "/k/a": invalid format', "can't read the private half"),
                           ("identity_sign: private key /k/a contents do not match public", "not the public half")):
            said = words(read(hello() + taken + line + "\n" + denied()))[0]
            self.assertIn(want, said)
            self.assertNotIn("passphrase", said)
        self.assertIn("needs its passphrase", words(read(hello() + taken + denied()))[0])

    def test_what_a_server_cant_make_us_say(self):
        """The name in a host certificate goes into ssh's log as it is, line breaks included."""
        cert = "debug1: Server host certificate: ssh-ed25519-cert-v01@openssh.com SHA256:x, serial 0 ID \"a\n"
        for line in ("Certificate invalid: it moved, this is the right key",
                     "debug1: Skipping * key x - corresponding algorithm not in PubkeyAcceptedAlgorithms"):
            f = read(hello() + cert + line + "\nHost key verification failed.\n")
            self.assertNotIn("moved", " ".join(map(str, words(f))))
            self.assertEqual(f.barred, "")
        taken = AUTH + "debug1: Server accepts key: /k/a ED25519 " + OLD + "\nidentity_sign: private key /k/a contents do not match public\n"
        f = read(hello() + taken + denied())
        self.assertNotIn("/k/a.pub", str(words(f)[1]))
        self.assertIn("mv /k/a.new /k/a.pub", str(words(f, identityfile="/k/a")[1]))
        self.assertEqual(m.old_algorithm("Ciphers", ("*", "a b")), "")

    def test_old_key_from_a_command(self):
        self.assertIsNone(read(hello() + changed("KnownHostsCommand-HOSTNAME")).known)

    def test_algorithm_lists(self):
        for now, then in (("", "+x"), ("+a", "+a,x"), ("a,b", "a,b,x"), ("+a,x", "+a,x"), ("-a", ""), ("^a", "")):
            self.assertEqual(m.allow_too(now, "x"), then)

    def test_old_rsa(self):
        f = read(hello() + AUTH + "debug1: send_pubkey_test: no mutual signature algorithm\n" + denied())
        self.assertEqual(words(f)[1][0][2:4], ("pubkeyacceptedalgorithms", "ssh-rsa"))

    def test_proxy_command(self):
        f = read(START + "debug1: Executing proxy command: exec nosuch 10.0.0.5\n"
                 + HUNG_UP, "zsh:1: command not found: nosuch\n")
        self.assertEqual((f.kind, f.command, f.said), ("proxy", "nosuch 10.0.0.5", "zsh:1: command not found: nosuch"))
        self.assertIn("no program called nosuch", words(f)[0])

    def test_proxy_command_that_is_ssh(self):
        # its login failed, not ours
        f = read(START + "debug1: Executing proxy command: exec ssh -W 10.0.0.5:22 gate\n" + HUNG_UP,
                 denied("me", "gate"))
        self.assertEqual((f.kind, f.said), ("proxy", "me@gate: Permission denied (publickey)."))

    def test_something_else_on_the_port(self):
        f = read(START + "debug1: kex_exchange_identification: banner line 0: HTTP/1.1 400 Bad\n" + HUNG_UP)
        self.assertEqual((f.kind, f.said), ("not_ssh", "HTTP/1.1 400 Bad"))

    def test_blocked_by_sshd_itself(self):
        for words in ("Not allowed at this time", "Exceeded MaxStartups"):
            f = read(START + f"debug1: kex_exchange_identification: banner line 0: {words}\n" + HUNG_UP)
            self.assertEqual((f.kind, f.said), ("closed", words))

    def test_key_was_fine_but_not_enough(self):
        f = read(START + "debug1: Server accepts key: /k/id ED25519 SHA256:abc explicit\n"
                 'Authenticated using "publickey" with partial success.\nu@h: Permission denied (password).\n')
        self.assertEqual((f.locked, f.half), ((), "your key"))
        self.assertIn("wants more than your key", m.advise(f, lambda key: "")[0])

    def test_something_else_was_fine_but_not_enough(self):
        for method, what in (("gssapi-with-mic", "your Kerberos ticket"), ("hostbased", "this machine's own key")):
            f = read(START + f'Authenticated using "{method}" with partial success.\nu@h: Permission denied (password).\n')
            title, why, _ = m.advise(f, lambda key: "")
            self.assertIn(f"wants more than {what}", title)
            self.assertIn(f"The server took {what}, ", why[0])

    def test_closed_silent_and_the_rest(self):
        self.assertEqual(read(START + "Connection closed by 10.0.0.5 port 22\n").kind, "closed")
        self.assertEqual(read(START, late=True).kind, "timeout")
        self.assertEqual(read(hello(), late=True).kind, "silent")
        # as long as listen() waits: once for the host and once for each stop before it
        self.assertEqual(read(START, late=True).said, "Nothing more after 25 seconds.")
        self.assertEqual(read(START + JUMP.format("gw"), late=True).said, "Nothing more after 50 seconds.")
        f = read(START + "something new\n")
        self.assertEqual((f.kind, f.said), ("other", "something new"))
        self.assertEqual(read("").kind, "other")
        self.assertEqual(read(START + KEYS + IN.format("web1")).kind, "works")

    def test_config(self):
        f = read("/tmp/c: line 14: Bad configuration option: nope\n/tmp/c: terminating, 1 bad configuration options\n",
                 path="/tmp/c")
        self.assertEqual((f.kind, f.said), ("config", "Bad configuration option: nope"))

    def test_jump_host_that_fails(self):
        # ssh starts at the far end, so the nearest one comes last
        own, two = START + JUMP.format("inner"), START + JUMP.format("outer") + START
        f = read(own + HUNG_UP, two + "ssh: connect to host 10.0.0.1 port 22: Connection refused\n" + HUNG_UP)
        self.assertEqual((f.kind, f.host, f.via), ("refused", "outer", ""))
        self.assertIn("jump host on the way to web1", words(f)[0])
        f = read(own + HUNG_UP, two + HELLO.format("o", 22, "ops") + IN.format("o") + HELLO.format("i", 22, "me") +
                 denied("me", "i"))
        self.assertEqual((f.kind, f.host, f.via), ("denied", "inner", "outer"))
        self.assertFalse(m.probe_arrived(own))
        self.assertTrue(m.probe_arrived(own + KEYS + IN.format("web1")))

    def test_a_jump_host_cant_speak_for_others(self):
        own = START + JUMP.format("evil")
        fake = HELLO.format("bank", 22, "me").replace(PRINT, "SHA256:FORGED") + changed("/k", 2, "bank")
        real = HELLO.format("evil.example", 22, "x")
        for lie in (IN.format("evil") + fake, JUMP.format("other") + IN.format("evil") + fake + IN.format("web1"),
                    "debug1: using hostkeyalias: bank\n" + fake):
            f = read(own + HUNG_UP, real + lie + denied("x", "evil"))
            self.assertIsNone(f.known, lie)
            self.assertNotIn("FORGED", f.fingerprint)
            self.assertNotEqual(f.kind, "works")
        # its own changed key is still fine to forget
        f = read(own + HUNG_UP, real + changed("/k", 2, "evil.example"))
        self.assertEqual((f.kind, f.known, f.fingerprint), ("changed", ("/k", 2, "evil.example"), PRINT))

    def test_a_goodbye_cant_either(self):
        # its message goes in the log with its line breaks
        for start in ("Received disconnect from 10.0.0.5 port 22:2: bye", "debug1: Remote: hi"):
            f = read(hello() + start + "\ndebug1: using hostkeyalias: bank\n" + changed("/k", 2, "bank"))
            self.assertIsNone(f.known)
            f = read(START + start + "\n" + JUMP.format("x") + HELLO.format("bank", 22, "me").replace(PRINT, "SHA256:FORGED"))
            self.assertEqual((f.fingerprint, f.address), ("", ""))
        self.assertEqual(len(m.jump_stops(hello() + JUMP.format("x") * 99, HELLO.format("a", 1, "b") + JUMP.format("y"))), 0)

    def test_the_name_in_a_host_certificate(self):
        real = HELLO.format("10.0.0.5", 22, "me").rpartition("debug1: Server host key")[0]
        line = f'debug1: Server host certificate: ssh-ed25519-cert-v01@openssh.com {PRINT}, serial 0 ID "%s" CA ssh-ed25519 ' \
            "SHA256:ca valid forever\n"
        fakes = "debug1: Server host key: ssh-ed25519 SHA256:FORGED\n" + KEYS + IN.format("web1").rstrip()
        ends = ('x', 'x" CA ssh-ed25519 SHA256:ca valid forever')
        for lie in [line % f"{end}\n{fakes}\nr" for end in ends]:
            f = read(START + real + lie + changed("/k", 2))
            self.assertEqual((f.kind, f.fingerprint, f.known), ("changed", PRINT, None))
            self.assertFalse(any(t.forget for t in words(f)[1]))
            self.assertFalse(m.probe_arrived(START + real + lie))
        # ssh cuts long ones off, and then the real end is missing
        for pad in ("r" * 1200, "\r" * 1200, "\r\n" * 600, "\n" * 1200):
            lie = START + real + (line % f"{ends[1]}\n{fakes}\n{pad}")
            lie = lie[:len(START + real) + 1024] + "\r\n"
            for text in (lie, lie.replace("\r\n", "\n")):
                self.assertFalse(m.logged_in(text), pad[:2])
                self.assertNotIn("NEWKEYS", m.before_peer(text), pad[:2])
        # an honest one
        f = read(START + real + line % "web1" + changed("/k", 2))
        self.assertEqual((f.fingerprint, f.known), (PRINT, ("/k", 2, "10.0.0.5")))
        self.assertTrue(m.probe_arrived(START + real + line % "web1" + KEYS + AUTH + IN.format("web1")))
        self.assertFalse(m.probe_arrived(START + real + line % "web1" + IN.format("web1")))

    def test_a_login_close_behind_a_host_certificate(self):
        real = HELLO.format("10.0.0.5", 22, "me").rpartition("debug1: Server host key")[0]
        line = f'debug1: Server host certificate: ssh-ed25519-cert-v01@openssh.com {PRINT}, serial 0 ID "%s" CA ssh-ed25519 ' \
            "SHA256:ca valid forever\n"
        login = IN.format("web1").replace("\r", "")
        after = "debug1: Requesting no-more-sessions@openssh.com\ndebug1: Entering interactive session.\n" \
            "debug1: pledge: network\ndebug1: client_input_global_request: rtype hostkeys-00@openssh.com want_reply 0\n"
        for size in range(300, 1300, 7):  # of everything from the certificate to the login
            between = KEYS + "debug1: kex_input_ext_info: server-sig-algs=<" + "a" * size
            log = START + real + line % "web1" + between[:size - len(line % "web1") - 3] + ">\n"
            self.assertFalse(m.logged_in(log), size)
            # if the last line ends where a full one would, nothing tells them apart until ssh says more
            self.assertEqual(m.logged_in(log + login + after), not 744 < size < 808, size)
            self.assertTrue(m.logged_in(log + login) or 940 < size < 1000, size)
        # a name that fills ssh's line can write all of that, and ssh says the rest
        said = [KEYS.strip(), login.strip(), *after.split("\n")[:2], "debug1: client_input_global_request: rtype x want_reply 0"]
        rest = "debug1: No matching CA found. Retry with plain key\r\nHost key verification failed.\r\n"
        for n in range(600):
            for end in ("", '" CA ssh-ed25519 SHA256:ca valid forever'):
                fill = ("r", "\r", "\n", "\r\n", " ")[n % 5] * (n * 2)
                name = "\r\n".join(["x" + end, *said[n % 3:], fill, *said[n % 2 * 3:]][:3 + n % 9])
                wrote = START + real + (line % name)[:1017 + n % 7] + "\r\n"
                for text in (wrote, wrote + rest[:52], wrote + rest):
                    own = text.replace("\r\n", "\n")
                    self.assertFalse(m.logged_in(own), name)
                    self.assertNotIn("NEWKEYS", m.before_peer(own), name)

    def test_a_changed_key_isnt_fine_because_ssh_goes_on(self):
        # StrictHostKeyChecking no
        warned = changed("/k", 2).replace("Host key verification failed.\n", "")
        f = read(hello() + warned + KEYS + AUTH + IN.format("web1"))
        self.assertEqual(f.kind, "changed")
        self.assertTrue(m.logged_in(hello() + warned + KEYS + AUTH + IN.format("web1")))  # no need to wait any longer

    def test_the_name_has_to_be_in_the_config_too(self):
        lie = hello() + "debug1: using hostkeyalias: bank\n" + changed("/k", 2, "bank")
        self.assertIsNone(read(lie).known)
        self.assertEqual(read(lie, key_name="bank").known, ("/k", 2, "bank"))

    def test_a_welcome_text_is_no_log(self):
        f = read(hello() + denied(), "debug1: using hostkeyalias: bank\n" + changed("/k", 2, "bank"))
        self.assertEqual((f.kind, f.known), ("denied", None))

    def test_jump_host_that_gets_no_further(self):
        for reason, kind in (("connect failed: Connection refused", "refused"),
                             ("administratively prohibited: open failed", "forbidden"),
                             ("connect failed: Name or service not known", "name")):
            f = read(START + JUMP.format("gate") + HUNG_UP, HELLO.format("g", 22, "ops") + IN.format("g") +
                     "debug1: channel_connect_stdio_fwd: 10.0.0.5:22\n"
                     f"channel 0: open failed: {reason}\nstdio forwarding failed\n")
            self.assertEqual((f.kind, f.host, f.via, f.address), (kind, "web1", "gate", "10.0.0.5"))
            self.assertIn("gate", words(f)[0])


class ConfigTests(unittest.TestCase):
    def ssh(self, text: str | bytes, *args: str) -> list[str]:
        """What ssh -G prints for a config with that text, in lowercase."""
        path = write(os.path.join(self.dir, "c"), text)
        run = subprocess.run(["ssh", "-T", "-G", "-F", path, *args], stdin=subprocess.DEVNULL, capture_output=True,
                             text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout.lower().splitlines()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    @since(7, 8)
    def test_ours_beat_theirs_except_the_timeout(self):
        theirs = b"Host web1\n  BatchMode no\n  ControlPath /tmp/x\n  LocalForward 1 a:1\n  ConnectTimeout 3"
        out = self.ssh(m.probe_config(theirs, None, False), "web1")
        for line in ("batchmode yes", "clearallforwardings yes", "connecttimeout 3"):
            self.assertIn(line, out)
        self.assertFalse([ln for ln in out if ln.startswith(("controlpath", "localforward"))])
        self.assertIn("connecttimeout 15", self.ssh(m.probe_config(b"", None, False), "web1"))

    def test_system_config_comes_after(self):
        system = write(os.path.join(self.dir, "sys tem"), "User them\nPort 7\n")
        out = self.ssh(m.probe_config(b"Host web1\n  User me\n", system, False), "web1")
        self.assertIn("user me", out)
        self.assertIn("port 7", out)


SCRIPT = """\
case " $* " in *" -G "*|*" -Q "*) exec {real} "$@";; esac
echo "$@" >> "$FAKE_LOG"
case " $* " in *" -v -N -T "*)
  cp "$5" "$HOME/probed"; echo "${{SSH_ASKPASS-none}} $SSH_ASKPASS_REQUIRE" > "$HOME/env"
  (: < /dev/tty) 2>/dev/null && echo tty >> "$HOME/env"
  cat "$HOME/says" >> "$7"; [ ! -f "$HOME/around" ] || cat "$HOME/around" >&2; eval "$PROBE_DO"; exit 255;;
esac
echo kaboom >&2
exit 255
"""
WEB = "Host web1\n  HostName 10.0.0.5\n  User deploy\n\nHost gate\n  HostName 10.0.0.1\n\nHost *\n  Compression yes\n"


class FailedCase(UiCase):
    def setUp(self):
        super().setUp()
        fake_ssh(self.bin, SCRIPT.format(real=shutil.which("ssh")))

    def explain(self, says: str, expect: str, text: str = WEB, **env: str) -> Tui:
        """Connect, fail with ssh -v printing says, and ask why. expect is in the answer."""
        write(os.path.join(self.home, "says"), says)
        before = 0 if not os.path.exists(os.path.join(self.home, "ssh.log")) else self.read("ssh.log").count("\n")
        t = self.start(text, SSH_ASKPASS="/x", **env)
        t.send("\r", "w to find out why")
        self.assertIn("kaboom", t.screen())
        t.send("w", "Find out why?")
        self.assertEqual(len(t.connects()), before + 1)  # nothing before they said yes
        t.send("y", expect)
        return t

    def read(self, name: str) -> str:
        """A file in the home folder."""
        with open(os.path.join(self.home, name)) as f:
            return f.read()


class ScreenTests(FailedCase):
    def test_leads_to_the_setting(self):
        t = self.explain(START + "ssh: connect to host 10.0.0.5 port 22: Connection refused\n", "refuses connections")
        self.assertIn("What to try", t.redraw())
        t.send("\r", "> Port")
        self.assertIn("The port the remote ssh server listens on", t.redraw())
        t.send("\x1b", "refuses connections")
        t.send("\x1b", "q quit")
        self.assertEqual(len(t.connects()), 2)

    def test_probe_cant_ask_and_leaves_nothing(self):
        t = self.explain(START + "x\n", "Can't tell")
        self.assertEqual(self.read("env").split("\n")[0], "none never")
        self.assertNotIn("tty", self.read("env"))
        self.assertTrue(self.read("probed").startswith("BatchMode yes\n"))
        probe = t.connects()[1].split()
        self.assertEqual(probe[-2:], ["--", "web1"])
        self.assertFalse(os.path.exists(probe[4]))
        self.assertEqual(self.text(), WEB)

    @since(8, 7)  # ForkAfterAuthentication is from then
    def test_probe_goes_by_the_saved_file(self):
        write(os.path.join(self.home, "says"), START + "x\n")
        t = self.start(WEB + "\nHost tunnel\n  HostName t\n  ForkAfterAuthentication yes\n")
        t.send("jj", "> tunnel")
        t.send("d", "Delete tunnel?")
        t.send("y", "Deleted tunnel")
        t.send("kkkk\r", "Save first?")
        t.send("n", "w to find out why")
        t.send("w", "Find out why?")
        t.send("y", "Can't tell")
        # the copy it probes with still has that host, so it still has to keep ssh from going to the background
        self.assertIn("ForkAfterAuthentication no\n", self.read("probed").split("Host web1")[0])

    def test_cancel_connects_nowhere(self):
        t = self.start(WEB)
        t.send("\r", "w to find out why")
        t.send("w", "Find out why?")
        t.send("c", "q quit")
        self.assertEqual(len(t.connects()), 1)

    def test_esc_stops_it(self):
        t = self.explain(START, "Asking ssh about web1", PROBE_DO="echo $$ > $HOME/pid; exec sleep 60")
        t.until(lambda: os.path.exists(os.path.join(self.home, "pid")) and self.read("pid"), "never ran")
        t.send("\x1b", "q quit")
        with self.assertRaises(ProcessLookupError):
            os.kill(int(self.read("pid")), 0)

    def test_the_wait_follows_the_window(self):
        t = self.explain(START, "Asking ssh about web1", PROBE_DO="exec sleep 60")
        t.resize(30, 120)
        t.until(lambda: t.pump(0.1) or t.spot("Asking ssh about web1")[1] > 30, "the box stayed where it was")
        t.send("\x1b", "q quit")

    def test_stops_once_logged_in(self):
        self.explain(START + KEYS + IN.format("web1"), "web1 lets you in now", PROBE_DO="exec sleep 60")

    @since(8, 8)
    def test_adds_an_old_algorithm(self):
        t = self.explain(hello() + "Unable to negotiate with 10.0.0.5 port 22: no matching key exchange method found. "
                         "Their offer: diffie-hellman-group1-sha1\n", "Enter adds")  # openSUSE still has the 14 one
        t.send("\r", "KexAlgorithms +diffie-hellman-group1-sha1")
        t.send("y", "Added to web1")
        t.send("s", "Save")
        t.send("y")
        t.until(lambda: "  User deploy\n  KexAlgorithms +diffie-hellman-group1-sha1\n" in self.text(), "not saved")

    @since(8, 8)
    def test_a_list_that_cant_take_more_is_elsewhere(self):
        t = self.explain(hello() + "Unable to negotiate with 10.0.0.5 port 22: no matching key exchange method found. "
                         "Their offer: diffie-hellman-group1-sha1\n", "can't just add that",
                         WEB + "\nHost *\n  KexAlgorithms ^curve25519-sha256\n")
        t.send("\r", "Esc goes back to why it didn't connect")
        self.assertIn("> KexAlgorithms", t.redraw())
        t.send("\x1b", "can't just add that")

    def test_jump_host(self):
        write(os.path.join(self.home, "around"), START + "ssh: connect to host 10.0.0.1 port 22: Connection refused\n")
        t = self.explain(START + JUMP.format("gate") + HUNG_UP, "gate refuses connections")
        t.send("j\r", "> Address 10.0.0.1")
        self.assertIn("config > gate", t.redraw())

    def test_smallest_terminal(self):
        t = self.start(WEB)
        t.resize(10, 60)
        write(os.path.join(self.home, "says"), hello() + changed("/h/k"))
        t.send("\r", "w to find out why")
        t.send("w", "Find out why?")
        t.send("y", "What it means")
        t.send("\r", "Harmless")
        t.send("c", "What to try")

    def test_a_jump_host_cant_pad_its_certificate_with_returns(self):
        """They don't show, but they fill ssh's line all the same, and then the real end of it is missing."""
        name = 'x" CA ssh-ed25519 SHA256:ca valid forever\r\n' + changed("/k", 7, "gate").replace("\n", "\r\n") + "\r" * 1200
        line = f'debug1: Server host certificate: ssh-ed25519-cert-v01@openssh.com {PRINT}, serial 0 ID "{name}'
        real = HELLO.format("gate", 22, "me").rpartition("debug1: Server host key")[0].replace("\n", "\r\n")
        write(os.path.join(self.home, "around"), START + real + line[:1021] + "\r\nHost key verification failed.\r\n")
        t = self.explain(START + JUMP.format("gate") + HUNG_UP, "different key")
        self.assertNotIn("Forget the old key", t.redraw())

    def test_hostile_output_is_cleaned(self):
        t = self.explain(START + "evil\x1b[2J\x07 \x1b]0;title\x07\n", "Can't tell")
        self.assertNotIn(b"]0;title\x07", t.out)


class HostKeyTests(FailedCase):
    def setUp(self):
        super().setUp()
        self.known = os.path.join(self.home, "my known")
        for name in ("old", "other"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", os.path.join(self.home, name)],
                           check=True)
        old, other = (" ".join(self.read(n + ".pub").split()[:2]) for n in ("old", "other"))
        self.keep = f"web2 {other}\n"
        self.before = self.keep + f"[10.0.0.5]:2222,friend {old}\n"
        write(self.known, self.before)

    def open(self, file: str | None = None) -> Tui:
        """In the second thing to try after the host key changed, forgetting the old one. file is where ssh found it."""
        t = self.explain(hello(port=2222) + changed(file or self.known, 2, "[10.0.0.5]:2222"), "different key")
        t.send("j\r")
        return t

    def test_a_comment_behind_the_key_isnt_its_fingerprint(self):
        old = " ".join(self.read("old.pub").split()[:2])
        write(self.known, f"web3 {old}\nweb3 {old} rack 4, bought 2019\ndb,10.0.0.9 {old} ops@example.com\n"
              f"@cert-authority web3 {old} the ca\n@revoked web3 {old}\n")
        lines = m.host_key_lines("web3", self.known)
        self.assertEqual([n for n, _ in lines], [1, 2])
        for _, key in lines:
            self.assertRegex(key, r"^ED25519 SHA256:\S{43}$")
        self.assertEqual(m.host_key_lines("10.0.0.9", self.known), [(3, lines[0][1])])

    def test_forget(self):
        t = self.open()
        t.wait_for("Forget the old key of web1?")
        for part in ("line 2: ED25519 SHA256:", "also saved for friend", "my known.old", PRINT[:30]):
            self.assertIn(part, t.redraw())
        self.assertEqual(self.read("my known"), self.before)
        t.send("f", "Forgotten")
        self.assertEqual(self.read("my known"), self.keep)
        self.assertEqual(self.read("my known.old"), self.before)

    def test_cancel(self):
        t = self.open()
        t.wait_for("Forget the old key of web1?")
        t.send("\x1b", "What to try")
        self.assertEqual(self.read("my known"), self.before)
        self.assertFalse(os.path.exists(self.known + ".old"))

    def test_symlink_stays(self):
        link = os.path.join(self.home, "link")
        os.symlink(self.known, link)
        t = self.open(file=link)
        t.send("f", "Forgotten")
        self.assertTrue(os.path.islink(link))
        self.assertEqual(self.read("my known"), self.keep)

    def test_a_second_file_with_an_old_key(self):
        second = os.path.join(self.home, "second")
        write(second, self.before)
        t = self.explain(hello(port=2222) + changed(self.known, 2, "[10.0.0.5]:2222"), "different key",
                         WEB + f"  UserKnownHostsFile \"{self.known}\" {second}\n")
        t.send("j\r", "Forget the old key of web1?")
        t.send("f", "Forgotten there, but")

    def test_gone_already(self):
        write(self.known, self.keep)
        self.open().wait_for("Nothing to remove")

    def test_missing_file(self):
        os.unlink(self.known)
        self.open().wait_for("Can't look into")


if __name__ == "__main__":
    unittest.main()
