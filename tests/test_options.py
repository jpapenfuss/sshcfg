"""Every option gets a widget that fits, and none of them disagrees with the real ssh."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest import mock

from helpers import Tui, fake_ssh, load, since, ssh_has
from test_edit import EditCase

m = load()

# values the widgets call fine, for the options where you can type one
GOOD = {
    "bindaddress": ["192.168.1.20", "::1", "myhost"], "bindinterface": ["en0"],
    "canonicaldomains": ["example.com"], "canonicalizemaxdots": ["0", "3"],
    "canonicalizepermittedcnames": ["*.a.example.com:*.b.example.com"], "certificatefile": ["/dev/null"],
    "channeltimeout": ["session=30m", "global=1h", "*=0", "direct-tcpip=90"], "connectionattempts": ["1", "2147483647"],
    "escapechar": ["~", "%", "^B", "^]"], "forwardx11timeout": ["0", "90", "90s", "10m", "1h30m", "1H", "2w"],
    "globalknownhostsfile": ["/dev/null"], "gssapiclientidentity": ["me@EXAMPLE.COM"],
    "gssapiserveridentity": ["host@example.com"], "gssapikexalgorithms": [], "hostkeyalias": ["web"],
    "ignoreunknown": ["Foo*"], "ipqos": ["ef"], "kbdinteractivedevices": ["pam"],
    "knownhostscommand": ["/bin/echo %H"], "localcommand": ["echo hi"], "logverbose": ["kex.c:*:1000"],
    "numberofpasswordprompts": ["0", "3"], "obscurekeystroketiming": ["interval:1", "interval:1000"],
    "permitremoteopen": ["a.example.com:80", "[::1]:22", "*:443", "a:*"], "pkcs11provider": ["/dev/null"],
    "refuseconnection": ["moved to web2", "it's gone"],
    "rekeylimit": ["1G", "1G 1h", "default none", "default 1h", "500M none", "1.5G", "0"],
    "requiredrsasize": ["1024", "2048"], "revokedhostkeys": ["/dev/null"], "securitykeyprovider": ["/dev/null"],
    "streamlocalbindmask": ["0177", "177", "0"], "tag": ["prod"], "tunneldevice": ["any", "3", "0:1", "0:any"],
    "versionaddendum": ["hello there"], "xauthlocation": ["/dev/null"],
}
# and ones they question that this ssh turns down too
BAD = {
    "connectionattempts": ["0", "-1", "1h", "2147483648"], "canonicalizemaxdots": ["x"],
    "forwardx11timeout": ["68y", "5000w", "1h 30m", "soon"], "channeltimeout": ["session", "session=none"],
    "rekeylimit": ["15", "1GB", "none"], "obscurekeystroketiming": ["interval:0", "interval:1001"],
    "streamlocalbindmask": ["1777"], "tunneldevice": ["tun0"], "escapechar": ["ab"],
    "permitremoteopen": ["a"], "canonicaldomains": ["a..b", ".a"], "canonicalizepermittedcnames": ["*.a"],
}


def temp(data: bytes, where: str | None) -> str:
    """Stands in for Store._temp(). Ignores where."""
    fd, path = tempfile.mkstemp()
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return path


def judge(lines: list[str]) -> list[str]:
    """What the real ssh has against each line."""
    return m.ssh_complaints(lines, temp)


class RealSshTests(unittest.TestCase):
    """If ssh changes what it takes, these say which row of the table is off."""

    def test_every_option_has_a_widget(self):
        self.assertEqual([k for k in m.MORE if k not in m.WIDGETS and k not in m.ALGORITHMS], [])
        self.assertEqual({k for k, o in m.MORE.items() if o.choices}, set(m.MEANS))
        for key, means in m.MEANS.items():
            self.assertEqual(len(means), len(m.MORE[key].choices), key)
        typed = {k for k in m.MORE if k in m.WIDGETS and k not in m.MEANS} | {"obscurekeystroketiming"}
        self.assertEqual(typed, set(GOOD))

    @since(8, 0)
    def test_every_choice_and_value(self):
        lines = []
        for key, widget in m.WIDGETS.items():
            values = [v for v, _ in widget.picks if v[-1:] not in "=:^"]
            for value in values + GOOD.get(key, []):
                m.means(widget, value)  # raises if we'd question it
                lines.append(f"{m.MORE[key].name} {m.App.spelled(value, widget)}")
        self.assertGreater(len(lines), 200)
        if not ssh_has("IPQoS=le"):  # the form says so too
            lines.remove("IPQoS le")
        said = judge(lines)
        unknown = {ln.split()[0] for ln, s in zip(lines, said) if s == m.UNKNOWN}
        self.assertLess(len(unknown), 30)  # unverified here, not wrong. But most have to be checked
        self.assertEqual([(ln, s) for ln, s in zip(lines, said) if s and s != m.UNKNOWN
                          and "Unsupported" not in s and "unsupported" not in s], [])

    @since(9, 2)
    def test_questioned_values_are_wrong(self):
        for key, values in BAD.items():
            for value in values:
                with self.subTest(key, value=value):
                    with self.assertRaises(ValueError):
                        m.means(m.WIDGETS[key], value)
                    self.assertTrue(judge([f"{m.MORE[key].name} {value}"])[0])

    @since(8, 0)
    def test_every_algorithm_in_every_mode(self):
        for key in m.ALGORITHMS:
            name = (m.FIELD.get(key) or m.MORE[key]).name
            known, own = m.ssh_algorithms(key)
            if not known:
                continue  # this ssh can't list them, then it's a text field
            self.assertTrue(own, key)
            lines = [f"{name} {sign}{n}" for sign in ("+", "-", "") + ("^",) * m.puts_first() for n in known]
            self.assertEqual([(ln, s) for ln, s in zip(lines, judge(lines)) if s and s != m.UNKNOWN], [])

    def test_a_fatal_line_hides_nothing_behind_it(self):
        said = judge(["ChannelTimeout session", "BatchMode maybe", "BatchMode yes", "RefuseConnection gone",
                      "Port x", "NoSuchThing 1"])
        self.assertTrue(said[0] and said[1] and said[4], said)
        self.assertEqual((said[2], said[5]), ("", m.UNKNOWN))
        self.assertIn(said[3], ("", m.UNKNOWN))  # new in OpenSSH 10

    @since(8, 0)
    def test_result_matches_ssh(self):
        known, own = m.ssh_algorithms("ciphers")
        if not known:
            self.skipTest("ssh -Q doesn't work")
        for value in ("", "+aes128-cbc", "-aes*", "aes256-ctr,aes128-ctr") + ("^aes256-ctr",) * m.puts_first():
            run = m._ssh_g(["-F", "/dev/null"] + ["-o", f"Ciphers={value}"] * bool(value) + ["--", "127.0.0.1"])
            real = next(ln.split()[1].split(",") for ln in run.stdout.splitlines() if ln.startswith("ciphers "))
            self.assertEqual(m.algorithms_used(value, own, known), real, value)

    def test_a_question_mark_is_a_wildcard_too(self):
        own, known = ["ssh-ed25519", "rsa-sha2-512"], ["ssh-ed25519", "rsa-sha2-512", "ssh-rsa", "ssh-dss"]
        for value, want in (("ssh-ed2551?", ["ssh-ed25519"]), ("+ssh-r?a", own + ["ssh-rsa"]), ("^ssh-?s?", ["ssh-rsa", "ssh-dss"] + own),
                            ("-rsa-sha2-51?", ["ssh-ed25519"]), ("ssh-???,nosuch", ["ssh-rsa", "ssh-dss", "nosuch"])):
            self.assertEqual(m.algorithms_used(value, own, known), want, value)

    @since(8, 0)
    def test_a_question_mark_the_way_ssh_reads_it(self):
        known, own = m.ssh_algorithms("hostkeyalgorithms")
        if "ssh-ed25519" not in known:
            self.skipTest("ssh -Q doesn't work")
        for value in ("ssh-ed2551?", "+ssh-ed2551?"):
            run = m._ssh_g(["-F", "/dev/null", "-o", f"HostKeyAlgorithms={value}", "--", "127.0.0.1"])
            real = next(ln.split()[1].split(",") for ln in run.stdout.splitlines() if ln.startswith("hostkeyalgorithms "))
            self.assertEqual(m.algorithms_used(value, own, known), real, value)


class DataTests(unittest.TestCase):
    def test_times(self):
        for text, seconds, said in (("90", 90, "1 minute 30 seconds"), ("90s", 90, "1 minute 30 seconds"),
                                    ("10m", 600, "10 minutes"), ("1h30m", 5400, "1 hour 30 minutes"),
                                    ("1w", 604800, "7 days"), ("0", 0, "0 seconds")):
            self.assertEqual(m.read_time(text), seconds)
            self.assertEqual(m.say_time(seconds), said)
        for text in ("", "h", "1x", "1h 30m", "-1", "5000w"):
            self.assertIsNone(m.read_time(text), text)

    def test_explanations_fit_60_columns(self):
        for key, widget in m.WIDGETS.items():
            wide = max((len(v) for v, _ in widget.picks), default=0)
            for value, why in widget.picks:
                self.assertTrue(why, (key, value))
                self.assertLessEqual(wide + 2 + len(why), 46, (key, value))

    def test_refusals(self):
        self.assertEqual(m.read_refusal("Unable to negotiate with 10.0.0.1 port 22: no matching cipher found. "
                                        "Their offer: aes128-cbc,3des-cbc"), ("cipher", ["aes128-cbc", "3des-cbc"]))
        self.assertEqual(m.read_refusal("aes128-cbc"), ("", ["aes128-cbc"]))
        self.assertEqual(m.read_refusal("it does not work"), ("", []))


class WidgetCase(EditCase):
    def setUp(self):
        super().setUp()
        real = shutil.which("ssh")
        fake_ssh(self.bin, f'case " $* " in *" -G "*|"  -Q "*|" -Q "*) exec {real} "$@";; esac\n'
                 'echo "$@" >> "$FAKE_LOG"\n')

    def add(self, t: Tui, name: str, expect: str) -> None:
        """Pick an option that has no row, expect is what's on screen then."""
        self.pick(t, "Add an option")
        t.wait_for("Type to find")
        t.send(name + "\r", expect)

    def result(self, t: Tui) -> str:
        """Save, and return what's in the config then."""
        self.save(t)
        return self.text()


class WidgetTests(WidgetCase):
    def test_choices_explain_themselves(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "LogLevel", "each step")
        self.pick(t, "( ) DEBUG ")
        t.wait_for("> LogLevel")
        self.assertEqual(self.result(t), "Host a\n  Port 1\n  LogLevel DEBUG\n")

    def test_other_spellings_stay(self):
        text = "Host a\n  BatchMode TRUE\n"
        t = self.edit("a", text)
        self.pick(t, "BatchMode")
        t.wait_for("(*) yes")
        t.send("\r", "> BatchMode TRUE")
        self.assertNotIn("unsaved", t.redraw())

    def test_a_time_says_what_it_means(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "ForwardX11Timeout", "Enter accept")
        t.send("1h30m", "1 hour 30 minutes")
        t.send("\x15soon\r", "takes a time like")
        self.type(t, "10m")
        t.wait_for("> ForwardX11Timeout 10m")
        self.assertIn("ForwardX11Timeout 10m\n", self.result(t))

    @since(9, 2)
    def test_what_ssh_takes_goes_through(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "RequiredRSASize", "reasonable today")
        self.pick(t, "Something else")
        self.type(t, "512")
        t.wait_for("Use it anyway?")
        t.send("y", "> RequiredRSASize 512")

    def test_sentences_get_quotes(self):
        if judge(["RefuseConnection x"])[0] == m.UNKNOWN:
            self.skipTest("this ssh has no RefuseConnection")
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "RefuseConnection", "Enter accept")
        self.type(t, "moved to web2")
        t.wait_for("> RefuseConnection")
        self.assertNotIn("ssh doesn't accept", t.redraw())
        self.assertIn('RefuseConnection "moved to web2"\n', self.result(t))
        self.pick(t, "a", "v")
        t.wait_for("RefuseConnection stops it: moved to web2")

    def test_missing_file_is_mentioned(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "CertificateFile", "Enter accept")
        self.type(t, "/nowhere/x")
        t.wait_for("no such file")
        self.assertIn("CertificateFile /nowhere/x\n", self.result(t))

    def test_list(self):
        t = self.edit("a", "Host a\n  CanonicalDomains a.com   b.com\n")
        self.pick(t, "CanonicalDomains")
        t.wait_for("Add...")
        t.send("\x1b", "Tab section")
        self.assertNotIn("unsaved", t.redraw())  # looking changes nothing
        self.pick(t, "CanonicalDomains")
        t.wait_for("Add...")
        t.send("jj\r", "Enter accept")
        self.type(t, "c.com")
        t.wait_for("web1.c.com")
        t.send("\x1b", "Tab section")
        self.assertEqual(self.result(t), "Host a\n  CanonicalDomains a.com b.com c.com\n")

    def test_list_keeps_its_last_entry(self):
        """An empty list can't go on the line, so d doesn't claim to have removed what stays."""
        text = "Host a\n  CanonicalDomains a.com b.com\n"
        t = self.edit("a", text)
        self.pick(t, "CanonicalDomains")
        t.wait_for("Add...")
        t.send("d", "Removed a.com.")
        t.send("d", "b.com is the only entry. To unset CanonicalDomains, press Esc, then x in the form.")
        self.assertNotIn("Removed b.com", t.screen())
        t.send("\r", "Enter accept")
        t.send("\x15\r", "b.com is the only entry.")
        self.assertNotIn("d removes it", t.redraw())
        t.send("\x1b", "> CanonicalDomains b.com")
        self.assertNotIn("Left as it was", t.screen())
        self.assertEqual(self.result(t), "Host a\n  CanonicalDomains b.com\n")

    def test_new_list_left_empty(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "CanonicalDomains", "Enter accept")
        self.type(t, "a.com")
        t.wait_for("> Add...")
        t.send("kd", "Removed a.com.")
        t.send("\x1b", "CanonicalDomains needs a value. Nothing added.")
        self.assertNotIn("unsaved", t.redraw())

    @since(8, 6)
    def test_defaults_and_marked_hosts(self):
        t = self.start("Host a\n  Port 1\n\nHost b\n  Port 2\n\nHost *\n  User u\n")
        t.send("g", "Defaults (Host *)")
        self.add(t, "StdinNull", "( ) yes")
        self.pick(t, "( ) yes")
        t.wait_for("> StdinNull yes")
        t.send("\x1b", "q quit")
        t.send("k" * 9 + "  ", "2 marked")
        t.send("e", "2 marked hosts")
        self.add(t, "Ciphers", "old server")
        t.send("\r", "What does the server need?")
        self.pick(t, "( ) aes128-cbc")
        t.wait_for("Set Ciphers to +aes128-cbc on 2 hosts")
        self.assertEqual(self.result(t).count("Ciphers +aes128-cbc"), 2)


class AlgorithmTests(WidgetCase):
    def test_nothing_to_offer(self):
        """Each sign has its own reason for an empty checklist."""
        full = "ssh's list already has every algorithm it knows."
        blind = "This ssh doesn't say what's in its own list. Pick Type it... to name what to take out."
        for (known, own), sign, want in (((["a", "b"], ["a", "b"]), "+", full), ((["a", "b"], []), "-", blind)):
            app = mock.Mock(algorithms=lambda key: (known, own))
            self.assertIsNone(m.App.tick_algorithms(app, "Ciphers", "ciphers", sign, []))
            app.message.assert_called_once_with(want)

    def test_checklist_keeps_what_it_cant_show(self):
        t = self.edit("a", "Host a\n  Ciphers -*cbc,nope\n")
        self.pick(t, "Ciphers")
        t.wait_for("(*) -")
        t.send("\r", "stands for")
        t.wait_for("not in this ssh")
        t.send("\r", "Tab section")
        self.assertNotIn("unsaved", t.redraw())

    def test_order_when_replacing(self):
        t = self.edit("a", "Host a\n  Ciphers aes256-ctr\n")
        self.pick(t, "Ciphers")
        t.wait_for("use only these")
        t.send("\r", "[1] aes256-ctr")
        self.pick(t, "[ ] aes128-ctr", " ")
        t.wait_for("[2] aes128-ctr")
        t.send("\r", "> Ciphers aes256-ctr,aes128-ctr")

    def test_pasted_error_adds_the_best_one(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "Ciphers", "old server")
        t.send("\r", "What does the server need?")
        t.send("\r", "ssh's error message")
        self.type(t, "no matching cipher found. Their offer: 3des-cbc,aes256-cbc")
        t.wait_for("> Ciphers")
        self.assertIn("Ciphers +aes256-cbc\n", self.result(t))

    def test_error_about_something_else(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.add(t, "Ciphers", "old server")
        t.send("\r", "What does the server need?")
        t.send("\r", "ssh's error message")
        self.type(t, "no matching host key type found. Their offer: ssh-rsa")
        t.wait_for("That error is about Host key types")

    @since(8, 8)  # ssh-rsa was in ssh's own list until then
    def test_host_key_error_under_key_signatures(self):
        """A server that old tends to need ssh-rsa in both, but the error itself only goes away with the other one."""
        t = self.edit("a", "Host a\n  Port 1\n")
        t.resize(30, 120)
        self.pick(t, "Key signatures")
        t.wait_for("old server")
        t.send("\r", "What does the server need?")
        t.send("\r", "ssh's error message")
        self.type(t, "no matching host key type found. Their offer: ssh-rsa")
        t.wait_for("Adding ssh-rsa, the best one that both have. That error is about Host key types, so add ssh-rsa "
                   "there too.")
        self.assertIn("PubkeyAcceptedAlgorithms +ssh-rsa\n", self.result(t))

    @since(8, 6)
    def test_fields_in_the_form(self):
        t = self.edit("a", "Host a\n  Port 1\n")
        self.pick(t, "Host key types")
        t.wait_for("old server")
        t.send("\r", "What does the server need?")
        self.pick(t, "( ) ssh-rsa")
        t.wait_for("+ssh-rsa")
        self.assertIn("HostKeyAlgorithms +ssh-rsa\n", self.result(t))

    def test_small_screen(self):
        t = self.edit("a", "Host a\n  Ciphers +aes128-cbc\n")
        t.resize(10, 60)
        self.pick(t, "Ciphers")
        t.wait_for("(*) +")
        t.send("\r", "[*]")
        t.send("\x1b", "(*) +")


if __name__ == "__main__":
    unittest.main()
