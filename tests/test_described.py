"""Every option has a description, and a way to find it without knowing its name."""
from __future__ import annotations

import os
import re
import subprocess
import textwrap
import unittest

from helpers import Tui, load, write
from test_edit import EditCase
from test_saving import no_root

m = load()

# every keyword in OpenSSH's readconf.c, and what Apple and the Kerberos patch in Debian and Fedora add
KNOWN = """
protocol cipher fallbacktorsh globalknownhostsfile2 rhostsauthentication userknownhostsfile2 useroaming usersh
useprivilegedport afstokenpassing kerberosauthentication kerberostgtpassing rsaauthentication rhostsrsaauthentication
compressionlevel gssapiauthentication gssapidelegatecredentials pkcs11provider smartcarddevice forwardagent forwardx11
forwardx11trusted forwardx11timeout exitonforwardfailure xauthlocation gatewayports passwordauthentication
kbdinteractiveauthentication kbdinteractivedevices challengeresponseauthentication skeyauthentication tisauthentication
pubkeyauthentication dsaauthentication hostbasedauthentication identityfile identityfile2 identitiesonly certificatefile
addkeystoagent identityagent hostname hostkeyalias proxycommand port ciphers macs remoteforward localforward
permitremoteopen user tag escapechar globalknownhostsfile userknownhostsfile connectionattempts batchmode checkhostip
stricthostkeychecking compression tcpkeepalive keepalive numberofpasswordprompts syslogfacility loglevel logverbose
dynamicforward preferredauthentications hostkeyalgorithms casignaturealgorithms bindaddress bindinterface
clearallforwardings enablesshkeysign verifyhostkeydns nohostauthenticationforlocalhost rekeylimit connecttimeout
addressfamily serveraliveinterval serveralivecountmax sendenv setenv controlpath controlmaster controlpersist
hashknownhosts tunnel tunneldevice localcommand permitlocalcommand remotecommand visualhostkey kexalgorithms ipqos
requesttty sessiontype stdinnull forkafterauthentication proxyusefdpass canonicaldomains canonicalizefallbacklocal
canonicalizehostname canonicalizemaxdots canonicalizepermittedcnames streamlocalbindmask streamlocalbindunlink
revokedhostkeys fingerprinthash updatehostkeys hostbasedacceptedalgorithms hostbasedkeytypes pubkeyacceptedalgorithms
pubkeyacceptedkeytypes ignoreunknown proxyjump securitykeyprovider knownhostscommand requiredrsasize
enableescapecommandline obscurekeystroketiming channeltimeout versionaddendum refuseconnection warnweakcrypto
usekeychain applemultipath nohostauthenticationforproxycommand gssapikeyexchange gssapiclientidentity
gssapiserveridentity gssapitrustdns gssapirenewalforcesrekey gssapikexalgorithms
""".split()


class DescriptionTests(unittest.TestCase):
    def test_every_option_has_one(self):
        printed = subprocess.run(["ssh", "-G", "-F", "/dev/null", "x"], stdin=subprocess.DEVNULL, capture_output=True,
                                 text=True).stdout.splitlines()
        for key in KNOWN + [ln.split()[0].lower() for ln in printed if not ln.startswith("host ")]:
            with self.subTest(key):
                self.assertNotIn("doesn't know", m.describe(key))
                self.assertGreater(len(m.describe(key)), 60)

    def test_they_fit(self):
        for o in m.MORE.values():
            self.assertLessEqual(len(textwrap.wrap(o.help, 77)), 3, o.name)

    def test_nobody_gets_sent_to_a_manual(self):
        with open(m.__file__) as f:
            shown = [ln for ln in f if not ln.lstrip().startswith("#")]
        self.assertEqual([ln for ln in shown if re.search(r"\bman ssh|manual", ln)], [])

    def test_old_names_lead_to_the_new_one(self):
        self.assertIn("Old name for PubkeyAcceptedAlgorithms", m.describe("PubkeyAcceptedKeyTypes"))
        self.assertIn("can go", m.describe("Protocol"))

    def test_quotes_around_the_name_dont_matter(self):
        # ssh takes "Port" for Port, and v looks an option up by a spelling from anywhere in the config
        for name in ('"Port"', 'Comp"ression"', '"PubkeyAcceptedKeyTypes"', '"Protocol"'):
            self.assertEqual(m.describe(name), m.describe(name.replace('"', "")), name)
        self.assertEqual(m.describe('"Prot"'), "sshcfg doesn't know Prot. It could be misspelled, or newer than sshcfg.")

    def test_choices_are_ones_ssh_takes(self):
        for o in m.MORE.values():
            for choice in o.choices:
                if m.option_hint(o.name) or o.name == "ForkAfterAuthentication" or choice == "subsystem":
                    continue  # not in this ssh, or not without a command
                run = m._ssh_g(["-F", "/dev/null", "-o", f"{o.name}={choice}", "--", "x"])
                self.assertEqual(run.returncode, 0, (o.name, choice, run.stderr))


class AddTests(EditCase):
    def open(self, text: str = "Host a\n  Port 1\n") -> Tui:
        """In the prompt of Add an option."""
        t = self.edit("a", text)
        self.pick(t, "Add an option")
        t.wait_for("Esc cancel")
        return t

    def test_find_by_what_it_does(self):
        t = self.open()
        t.send("bandwidth quality", "no match")
        t.send("\x15source address", "BindAddress")
        self.assertIn(m.describe("bindaddress"), t.redraw())

    def test_help_follows(self):
        t = self.open()
        t.send("old server", "> Ciphers")
        self.assertIn(m.describe("ciphers"), t.redraw())
        t.send("\x0e\x0e", "> KexAlgorithms")
        self.assertIn(m.describe("kexalgorithms"), t.redraw())

    def test_choices_instead_of_typing(self):
        t = self.open()
        t.send("batchmode\r", "( ) yes")
        self.assertIn(m.describe("batchmode"), t.redraw())
        self.pick(t, "( ) yes")
        t.wait_for("> BatchMode yes")
        t.send("\r", "(*) yes")
        t.send("\x1b", "Tab section")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Port 1\n  BatchMode yes\n")

    def test_one_with_its_own_row(self):
        t = self.open()
        t.send("compression\r", "> Compress traffic")

    def test_a_name_nobody_knows(self):
        t = self.open()
        t.send("Prot", 'Use "Prot" anyway')
        t.send("\x0e" * 40 + "\r", "ssh has no option called Prot")

    def test_set_options_explain_themselves(self):
        t = self.edit("a", "Host a\n  VisualHostKey yes\n")
        self.pick(t, "VisualHostKey", "")
        self.assertIn(m.describe("visualhostkey"), t.redraw())

    def test_find_in_the_form_points_to_the_list(self):
        t = self.edit("a", "Host a\n")
        t.send("/visualhost", "Add an option has it")

    @no_root
    def test_a_read_only_form_opens_at_the_same_setting_too(self):
        t = self.edit("b", f"Include {write(os.path.join(self.home, 'inc'), 'Host a', 0o400)}\n\nHost b\n")
        self.pick(t, "Port")
        self.type(t, "99")
        t.send("\x1b", "q quit")
        self.pick(t, "a", "e")
        t.wait_for("> Port")

    @no_root
    def test_a_read_only_form_has_no_such_list(self):
        t = self.edit("a", f"Include {write(os.path.join(self.home, 'inc'), 'Host a', 0o400)}\n")
        t.send("/visualhost", "no match")


if __name__ == "__main__":
    unittest.main()
