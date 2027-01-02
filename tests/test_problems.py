from __future__ import annotations

import os
import random
import shutil
import subprocess
import tempfile
import time
import unittest
from typing import Any, Iterable
from unittest import mock

from helpers import doc, load, since, write
from test_edit import EditCase

m = load()
ROOM = m.SOCKET_ROOM


def setUpModule() -> None:
    """A Mac's temporary folder is so long that hardly any socket fits in there."""
    m.SOCKET_ROOM = 1000


def tearDownModule() -> None:
    """Other modules may share this process."""
    m.SOCKET_ROOM = ROOM


class Case(unittest.TestCase):
    """The analysis alone, with a home of its own."""

    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        os.mkdir(self.home + "/.ssh")
        patch = mock.patch.dict(os.environ, HOME=self.home)
        patch.start()
        self.addCleanup(patch.stop)

    def key(self, name: str, mode: int = 0o600) -> str:
        return write(f"{self.home}/.ssh/{name}", "x", mode)

    def find(self, text: str, *included: str, outdated: Iterable[str] = ()) -> list[m.Finding]:
        """All problems with a config. included are the texts of included files."""
        self.doc = doc(text)
        sources = [m.Source(f"/inc{n}", doc(t), True) for n, t in enumerate(included)]
        return m.find_mistakes(self.doc, sources, set(outdated))

    def one(self, text: str, *included: str, **kw: Any) -> m.Finding:
        """The only problem with it."""
        found = self.find(text, *included, **kw)
        self.assertEqual(len(found), 1, [(f.where, f.what) for f in found])
        return found[0]

    def none(self, text: str, *included: str, **kw: Any) -> None:
        """There's nothing wrong with it."""
        self.assertEqual([(f.where, f.what) for f in self.find(text, *included, **kw)], [])

    def fixed(self, text: str, *included: str, **kw: Any) -> str:
        """The file after the only fix, which has to take the problem away."""
        f = self.one(text, *included, **kw)
        self.assertTrue(f.fix, f)
        f.fix.change(self.doc)
        out = self.doc.to_bytes().decode()
        self.none(out, *included, **kw)
        return out


class IgnoredTests(Case):
    def test_two_defaults_above_the_hosts(self):
        out = self.fixed("Host *\n  User root\n\nHost *\n  Compression yes\n\nHost web1\n  User deploy\n")
        self.assertEqual(out, "Host web1\n  User deploy\n\nHost *\n  User root\n\nHost *\n  Compression yes\n")
        d = doc("Host *\n  User a\n\nHost w\n  User b\n\nHost *\n  Port 1\n\nHost v\n\nHost *\n  Port 2\n")
        m.move_defaults(d, 1)
        self.assertEqual([ln for ln in d.to_bytes().decode().split("\n") if ln], ["Host w", "  User b", "Host v", "Host *", "  User a",
                                                               "Host *", "  Port 1", "Host *", "  Port 2"])

    def test_curly_quotes_around_an_alias(self):
        text = "Host \u201cweb1\u201d\n  Port 5\n"
        self.assertEqual(self.fixed(text), "Host web1\n  Port 5\n")
        self.assertIsNone(self.one(text + "Host web1\n  User x\n").fix)
        self.assertEqual(self.fixed("Host \u201cweb*\u201d\n  Port 5\n"), "Host web*\n  Port 5\n")
        self.assertIn("Rename it", self.one("Host x\u2019s\n  Port 5\n").why)

    def test_the_same_names_as_ssh(self):
        for name in ("R&D", "caf\u00e9", "\u00e0b", "\u65e5\u672c", "a{b", "a#b", "\u201cx\u201d", "na\u00efve", "a\u00a0b"):
            with self.subTest(name):
                refused = m.INVALID_NAME in m._ssh_g(["-F", "/dev/null", "--", name]).stderr
                self.assertLessEqual(refused, bool(m.odd_character(name)))
        for name in ("a,b", "-a", "a-b", "a b"):  # these it asks ssh about, so the answer is this ssh's
            with self.subTest(name):
                refused = m.INVALID_NAME in m._ssh_g(["-F", "/dev/null", "--", name]).stderr
                self.assertLessEqual(refused, bool(m.odd_character(name)))
                self.assertEqual(m.refuses_name(name), refused)
        self.assertEqual(m.odd_character("a-b"), "")

    def test_what_it_says_about_such_a_name(self):
        self.assertEqual(m.name_refused("a,b"), "ssh refuses to connect to a name with a comma in it. Rename a,b with e in the host list.")
        self.assertEqual(m.name_refused("-a"), "ssh refuses to connect to a name that starts with -. Rename -a with e in the host list.")
        self.assertEqual(m.name_refused("a b"), "ssh refuses to connect to a name with a space in it. Rename a b with e in the host list.")
        self.assertEqual(self.one("Host -a\n  Port 5\n").what, "has - at the start of its alias")
        self.none("Host a-b\n  Port 5\n")

    def test_options_where_the_first_doesnt_win(self):
        for a, b in (("StreamLocalBindMask 0111", "StreamLocalBindMask 0177"), ("ForwardAgent yes", "ForwardAgent /two.sock"),
                     ("ConnectTimeout none", "ConnectTimeout 5"), ("RekeyLimit 1G", "RekeyLimit 2G 1h")):
            self.none(f"Host x\n  {a}\nHost x*\n  {b}\n")
            self.none(f"Host x\n  {a}\n  {b}\n")
        self.one("Host x\n  ConnectTimeout 5\n  ConnectTimeout 6\n")
        self.one("Host x\n  RekeyLimit 1G 1h\n  RekeyLimit 2G\n")

    def test_everyone_but_these(self):
        self.assertEqual(self.fixed("Host !web1,web2\n  User x\n"), "Host * !web1 !web2\n  User x\n")
        f = self.one("Host !gw\n  User deploy\nHost web\n  User admin\n")
        self.assertIsNone(f.fix)
        self.assertIn("below everything", f.why)
        self.assertIsNone(self.one("Host !gw\n  User deploy\nMatch host web\n  User admin\n").fix)
        self.assertIsNone(self.one("Host !gw\n  User deploy\n", "Host web\n  User admin\n").fix)

    def test_one_line_keeps_the_comments(self):
        self.assertEqual(self.fixed("Host a\n  SetEnv A=1  # one\n  SetEnv B=2 # ask Bob\n"),
                         "Host a\n  SetEnv A=1 B=2 # one; ask Bob\n")

    def test_an_agent_after_no(self):
        for first in ("no", "/a.sock"):
            self.one(f"Host x\n  ForwardAgent {first}\n  ForwardAgent /b.sock\n")
        self.one("Host x\n  ForwardAgent /a.sock\n  ForwardAgent no\n")

    def test_percent_in_a_command(self):
        self.assertEqual(self.fixed("Host x\n  ProxyCommand sh -c 'date +%s; nc %h %p 100%%'\n"),
                         "Host x\n  ProxyCommand sh -c 'date +%%s; nc %h %p 100%%'\n")
        self.none("Host x\n  ProxyCommand nc %h %p %k\n  LocalCommand echo %C%%q\n  PermitLocalCommand yes\n")

    def test_none_with_a_comment(self):
        out = self.fixed("Host b\n  Port 5\nHost a\n  ProxyJump none  # not that way\nHost *\n  Port 6\n")
        self.assertIn("  # not that way\n  ProxyJump none\n", out)
        self.assertEqual(self.fixed('Host a\n  ProxyJump "none"\n'), "Host a\n  ProxyJump none\n")

    def test_several_domain_lines_become_one(self):
        self.assertEqual(self.fixed("Host a\n  CanonicalDomains x.com\n  CanonicalDomains y.com\n"),
                         "Host a\n  CanonicalDomains x.com y.com\n")

    def test_odd_users_can_work(self):
        self.none('Host a\n  User "John Smith"\nHost b\n  User x$\n')
        self.one("Host a\n  User -x\n")

    def test_the_same_path_on_two_lines(self):
        a, b = (f"Host {n}\n  HostName 10.0.0.{i}\n  ControlMaster auto\n  ControlPath /tmp/cm-%r\n" for i, n in enumerate("ab"))
        f = self.one(a + b)
        self.assertIn("share one socket", f.what)
        self.assertEqual(len(f.places), 2)
        self.assertEqual(self.fixed(a + b).count("ControlPath ~/.ssh/cm-%C"), 2)
        # ssh uses one that's there, whether it may open its own or not
        self.one(a + b.replace("  ControlMaster auto\n", ""))
        self.none(a.replace("auto", "no") + b.replace("  ControlMaster auto\n", ""))
        self.none(a.replace("%r", "a") + b)
        # something else can give one of them another path
        self.none(a + b + "Match originalhost a\n  ControlPath /tmp/other\n")
        self.none(a + b, "Host a\n  ControlPath /tmp/other\n")

    def test_quotes_around_a_list_of_jump_hosts(self):
        text = "Host a\nHost b\n  Port 1\nHost c\n  ProxyJump {}\n"
        self.assertEqual(self.fixed(text.format('"a,b"')), text.format("a,b"))
        self.none(text.format('"a","b"'))

    def test_quotes_around_a_jump_host(self):
        for value in ('"gw"', '"me@gw:22"', '"gw":22', "'gw'"):
            self.assertIn("jumps through itself", self.one(f"Host gw\n  HostName 1.2.3.4\nHost *\n  ProxyJump {value}\n").what)
        self.assertEqual(m.replace_hop('"me@gw:22"', "gw", "new"), "me@new:22")
        chain = m.jump_chain({"proxyjump": ['"gw"']}, "a", lambda name, args: {"proxyjump": ['"gw"']} if name == "gw" else {})
        self.assertTrue(any(h.circle for h in chain))

    def test_an_include_that_belongs_to_a_host(self):
        work = "Host prod\n  HostName 10.1.0.1\n"
        path = write(self.home + "/work", work)
        text = f"Host web1\n  HostName 10.0.0.1\n\nInclude {path}\n"
        f = self.find(text, work)
        d = doc(text)
        found = m.find_mistakes(d, m.load_includes(d, self.home)[0], set())
        self.assertEqual([x.what for x in found], [f"Include {path} only counts for web1"], f)
        self.assertIn("prod never gets", found[0].why)
        found[0].fix.change(d)
        self.assertEqual(d.to_bytes().decode(), f"Include {path}\n\nHost web1\n  HostName 10.0.0.1\n")
        self.assertEqual(m.find_mistakes(d, m.load_includes(d, self.home)[0], set()), [])
        # the blank line above it doesn't stay behind as a second one
        for eol in ("\n", "\r\n"):
            d = doc((text + "\nHost web2\n").replace("\n", eol))
            m.find_mistakes(d, m.load_includes(d, self.home)[0], set())[0].fix.change(d)
            self.assertEqual(d.to_bytes().decode(),
                             f"Include {path}\n\nHost web1\n  HostName 10.0.0.1\n\nHost web2\n".replace("\n", eol))
        # the comment about it goes along
        d = doc(text.replace("\nInclude", "\n# work\nInclude"))
        m.find_mistakes(d, m.load_includes(d, self.home)[0], set())[0].fix.change(d)
        self.assertTrue(d.to_bytes().startswith(f"# work\nInclude {path}\n\nHost web1".encode()))
        for note in ("  # Port 2222\n", "# the shop\n"):  # that's web1's
            d = doc(f"Host web1\n{note}Include {path}\n")
            m.find_mistakes(d, m.load_includes(d, self.home)[0], set())[0].fix.change(d)
            self.assertEqual(d.to_bytes().decode(), f"Include {path}\n\nHost web1\n{note}")
        # no moving it if the host above gets something from it, and nothing's wrong if it's read for all as well
        d = doc(text.replace("Host web1", "Host web*"))
        write(path, work + "Host web5\n  User b\n")
        self.assertIsNone(m.find_mistakes(d, m.load_includes(d, self.home)[0], set())[0].fix)
        d = doc(f"Include {path}\n" + text)
        self.assertEqual(m.find_mistakes(d, m.load_includes(d, self.home)[0], set()), [])
        write(path, "Host web1\n  User x\n")  # that's fine there
        d = doc(text)
        self.assertEqual(m.find_mistakes(d, m.load_includes(d, self.home)[0], set()), [])

    def test_more_that_does_nothing(self):
        self.one("Host a\n  RemoteForward 9000 a:1\n  RemoteForward 9000 b:2\n")
        self.none("Host a\n  RemoteForward 9000 a:1\n  LocalForward 9000 b:2\n")
        self.one("Host a\n  ForwardAgent ask\n")
        self.assertIn("never runs", self.one("Host a\n  LocalCommand echo hi\n").what)
        self.none("Host a\n  LocalCommand echo hi\nHost *\n  PermitLocalCommand yes\n")
        self.one("Host a\n  LocalCommand echo hi\n  PermitLocalCommand False\n")
        self.none("Host a\n  LocalCommand echo hi\nMatch user x\n  PermitLocalCommand yes\n")

    def test_a_comma_and_a_name_thats_taken(self):
        found = self.find("Host web1,web2\n  User x\nHost web1\n  Port 1\n")
        self.assertEqual([f.fix for f in found if "comma" in f.what], [None])

    def test_same_address_behind_other_commands(self):
        # %C doesn't know about the command, so it isn't enough
        for path in ("/tmp/cm-%r@%h:%p", "~/.ssh/cm-%C"):
            text = "".join(f"Host {n}\n  HostName 10.0.0.5\n  ProxyCommand ssh -W %h:%p g{n}\n" for n in "ab") + \
                f"Host *\n  ControlMaster auto\n  ControlPath {path}\n"
            self.assertIn("ControlPath ~/.ssh/cm-%n-%C", self.fixed(text))
            self.none(text.replace("gb", "ga").replace("Host b\n", "Host b\n  Compression yes\n"))
        self.assertIn("share one socket", self.one("Host a\n  HostName x\nHost b\n  HostName x\n  HostKeyAlias a\n  Port 5\nHost *\n"
                                                   "  ControlMaster auto\n  ControlPath /tmp/cm-%k\n").what)

    def test_same_address_on_other_ports_shares_a_socket(self):
        text = "Host a\n  HostName h\n  Port 1\nHost b\n  HostName h\n  Port 2\nHost *\n  ControlMaster auto\n  ControlPath {}\n"
        self.assertIn("share one socket", self.one(text.format("/tmp/%r@%h")).what)
        for good in ("/tmp/%r@%h:%p", "/tmp/%C", "/tmp/%n"):
            self.none(text.format(good))

    def test_other_users_and_jumps_share_a_socket(self):
        text = "Host j1\nHost j2\nHost a\n  HostName 10.0.0.5\n  {}\nHost b\n  HostName 10.0.0.5\n  {}\nHost *\n  ControlMaster auto\n  ControlPath {}\n"
        users, jumps = ("User root", "User deploy"), ("ProxyJump j1", "ProxyJump j2")
        self.assertIn("different users share", self.one(text.format(*users, "/tmp/%h-%p")).what)
        self.none(text.format(*users, "/tmp/%r@%h-%p"))
        self.assertIn("different hosts share", self.one(text.format(*jumps, "/tmp/%r@%h-%p")).what)
        self.none(text.format(*jumps, "/tmp/%C"))
        self.none(text.format("ProxyJump j1", "Port 22", "/tmp/%r@%h-%p"))  # one at home, one from elsewhere
        self.none(text.format(*jumps, "/tmp/%r@%h-%p").replace("10.0.0.5", "db.example.com"))

    def test_old_names_are_the_same_option(self):
        for old, new, label in (
                ("PubkeyAcceptedKeyTypes ssh-ed25519", "PubkeyAcceptedAlgorithms +ssh-rsa", "Key signatures +ssh-rsa"),
                ("ChallengeResponseAuthentication no", "KbdInteractiveAuthentication yes", "KbdInteractiveAuthentication yes")):
            self.assertIn(f"{label} is ignored", self.one(f"Host a\n  {old}\n  {new}\n").what)
        d = doc("Host a\n  KeepAlive no\n")
        m.set_values(d, d.blocks()[1], "TCPKeepAlive", ["yes"])
        self.assertEqual(d.to_bytes(), b"Host a\n  TCPKeepAlive yes\n")

    def test_old_names_can_be_asked_for(self):
        """The form and ssh commands may still use the name in the file."""
        d = doc("Host a\n  KeepAlive yes\n")
        self.assertEqual(m.get_values(d.blocks()[1], "KeepAlive"), ["yes"])
        m.replace_value(d, d.blocks()[1], "KeepAlive", 0, "no")
        self.assertEqual(d.to_bytes(), b"Host a\n  KeepAlive no\n")
        m.set_values(d, d.blocks()[1], "keepalive", [])
        self.assertEqual(d.to_bytes(), b"Host a\n")

    def test_no_false_alarm_about_sockets(self):
        end = "Host *\n  ControlMaster auto\n  ControlPath /tmp/cm-%h\n"
        self.none("Host a\n  User u1\nHost b\n  User u2\nHost a b\n  HostName %h.corp\n" + end)
        self.none("Host a\n  HostName h\n  User %u\nHost b\n  HostName h\n" + end)
        text = "Host gw\nHost a\n  HostName 10.0.0.5\n  ProxyJump {}\nHost b\n  HostName 10.0.0.5\n  ProxyJump {}\n" + end
        self.none(text.format("gw", "me@gw:22"))
        self.assertIn("share one socket", self.one(text.format("gw", "gw:23")).what)

    def test_values_that_stand_alone_arent_joined(self):
        self.assertIsNone(self.one("Host a\n  PermitRemoteOpen any\n  PermitRemoteOpen db:5432\n").fix)
        self.assertEqual(self.fixed("Host a\n  ChannelTimeout session=30m\n  ChannelTimeout global=1h\n"),
                         "Host a\n  ChannelTimeout session=30m global=1h\n")

    def test_brackets_around_an_address(self):
        self.assertEqual(self.fixed("Host a\n  HostName [2001:db8::1]\n"), "Host a\n  HostName 2001:db8::1\n")

    def test_earlier_block_wins(self):
        f = self.one("Host a\n  User x\n\nHost a\n  User y\n")
        self.assertTrue(f.broken)
        self.assertEqual((f.where, f.what), ("a", "User y is ignored"))
        self.assertIn("line 2", f.why)
        self.assertEqual([(p.index, p.key, p.line) for p in f.places], [(2, "user", 5)])

    def test_same_value_is_harmless(self):
        self.none("User x\nCompression true\nHost a\n  User x\n  Compression yes\n")

    def test_general_block_after_specific_is_the_normal_way(self):
        self.none("Host a\n  User x\nHost a b\n  User y\nHost a*\n  User z\nHost *\n  User q\n")

    def test_shared_block_beaten_for_every_name(self):
        self.assertEqual(self.one("Host a\n  Port 1\nHost b\n  Port 2\nHost a b\n  Port 3\n").what, "Port 3 is ignored")

    def test_general_wildcard_above_narrower_one(self):
        f = self.one("Host *.example.com\n  User x\nHost *.prod.example.com\n  User y\n")
        self.assertEqual(f.where, "*.prod.example.com")
        # these only overlap
        self.none("Host ?.com\n  User x\nHost *.com\n  User y\nHost a*\n  User z\nHost *.org !a.b.org\n  User p\n"
                  "Host *.b.org\n  User q\n")

    def test_a_wildcard_that_skips_some_lengths_covers_nothing(self):
        # node and node12 get x, node1 gets y
        self.none("Host node node??*\n  User x\nHost node*\n  User y\n")
        self.none("Host a a? a???*\n  User x\nHost a*\n  User y\n")
        reach = m.Reach(doc("Host node node??*\nHost node?*\nHost n*\nHost node node? node??*\n").blocks())
        self.assertEqual([b.index for b in reach.covering("node*")], [0, 3, 4])
        self.assertEqual([b.index for b in reach.covering("node?*")], [0, 2, 3, 4])
        self.assertIn("is ignored", self.one("Host node node? node??*\n  User x\nHost node*\n  User y\n").what)

    def test_exclusions(self):
        self.none("Host * !b\n  User x\nHost *\n  User y\n")
        self.none("Host * !b\n  User x\nHost * !c\n  User y\n")
        self.assertEqual(self.one("Host *\n  User x\nHost * !c\n  User y\n").where, "* !c")
        # one that takes out nothing the wildcard stands for doesn't save it
        self.assertEqual(self.one("Host * !github.com\n  User x\nHost *.lan\n  User y\n").where, "*.lan")
        self.assertEqual(self.one("Host *.org !b.org\n  User x\nHost *.b.org\n  User y\n").where, "*.b.org")

    def test_proxy_command_and_jump_compete(self):
        self.assertEqual(self.one("Host a\n  ProxyCommand nc %h %p\nHost b\nHost a\n  ProxyJump b\n").what,
                         "Jump through b is ignored")
        self.none("Host a\n  ProxyCommand nc %h %p\n  ProxyJump none\n")

    def test_defaults_above_the_hosts(self):
        hosts = "".join(f"Host h{i}\n  User u{i}\n\n" for i in range(5))
        text = "Host *\n  User x\n\n" + hosts
        f = self.one(text)
        self.assertEqual((f.where, f.what), ("Defaults", "User x overrides 5 hosts"))
        self.assertEqual(len(f.places), 6)
        self.assertEqual(self.fixed(text), hosts + "Host *\n  User x\n")

    def test_moving_defaults_keeps_their_comments_and_order(self):
        out = self.fixed("# mine\nHost *\n  User x\nHost a\n  User y\n# end\n\nHost *\n  Port 5\n# loose")
        self.assertEqual(out, "Host a\n  User y\n# end\n\n# mine\nHost *\n  User x\n\nHost *\n  Port 5\n# loose")

    def test_no_move_that_could_break_something(self):
        self.assertIsNone(self.one("Host *\n  IgnoreUnknown Foo\n  User x\nHost a\n  User y\n").fix)
        self.assertIsNone(self.one("User x\nHost a\n  User y\n").fix)

    def test_repeated_in_one_block(self):
        self.assertEqual(self.fixed("Host a\n  Port 1\n  Port 2\n"), "Host a\n  Port 1\n")
        # those take several, just not on several lines
        self.assertEqual(self.fixed("Host a\n  SetEnv A=1 # c\n  SetEnv B=2 C=3\n"),
                         "Host a\n  SetEnv A=1 B=2 C=3 # c\n")

    def test_options_that_add_up(self):
        self.none("SendEnv A\nHost a\n  LocalForward 1 a:1\n  LocalForward 2 a:2\n  SendEnv B\n")

    def test_same_host_twice(self):
        f = self.one("Host a\n  User x\nHost a\n  Port 5\n")
        self.assertFalse(f.broken)
        self.assertIn("twice", f.what)

    def test_merging_the_last_block_leaves_no_blank_line_at_the_end(self):
        for eol in ("\n", "\r\n"):
            text = "Host a\n  User x\n\nHost b\n\nHost a\n  Port 1\n".replace("\n", eol)
            self.assertEqual(self.fixed(text), "Host a\n  User x\n  Port 1\n\nHost b\n".replace("\n", eol))
            self.assertEqual(self.fixed(text + eol), "Host a\n  User x\n  Port 1\n\nHost b\n\n".replace("\n", eol))


class NameTests(Case):
    def test_commas(self):
        self.assertEqual(self.fixed("Host a,b, c\n  User x\n"), "Host a b c\n  User x\n")

    def test_only_exclusions(self):
        self.assertEqual(self.fixed("Host !a # c\n  User x\n"), "Host * !a # c\n  User x\n")
        self.none("Host * !a\n  User x\n")

    def test_login_as_alias(self):
        self.assertTrue(self.one("Host git@github.com\n  Port 5\n").broken)


class AddressTests(Case):
    def test_split(self):
        self.assertEqual(self.fixed("Host a\n  HostName bob@10.0.0.5:2222\n"),
                         "Host a\n  HostName 10.0.0.5\n  User bob\n  Port 2222\n")
        self.assertIsNone(self.one("Host a\n  HostName bob@h.com\n  User x\n").fix)
        self.assertIsNone(self.one("Host a\n  HostName https://h.com/\n").fix)

    def test_fine_ones(self):
        self.none("Host a\n  HostName team{1}\n  ProxyCommand nc gate 22\n")  # odd, but it can work
        self.none("Host a\n  HostName ::1\nHost b\n  HostName fe80::1%en0\nHost c\n  HostName %h.example.com\n")


class KeyTests(Case):
    def test_missing(self):
        f = self.one("Host a\n  IdentityFile ~/.ssh/no\nHost b\n  IdentityFile ~/.ssh/no\n")
        self.assertTrue(f.broken)
        self.assertEqual((f.where, len(f.places)), ("a, b", 2))
        self.assertIn("doesn't exist", f.what)
        self.assertFalse(self.one("Host *\n  IdentityFile ~/.ssh/no\n").broken)

    def test_cant_tell_or_fine(self):
        self.key("ok")
        self.key("agent.pub", 0o644)  # the agent has the other half
        self.none("Host a\n  IdentityFile ~/.ssh/ok\n  IdentityFile ~/.ssh/agent\n  IdentityFile ~/.ssh/agent.pub\n"
                  "  IdentityFile none\n  IdentityFile %d/x\n  IdentityFile ${HOME}/x\n")

    def test_what_ssh_only_dies_of_when_it_connects(self):
        for option in ("IdentityFile", "CertificateFile"):
            for value, why in (("${NOPE_X}/k", "NOPE_X isn't set"), ("/x/${}", "no name in it"), ("/x/${HOME", "the } is missing"),
                               ("/x/%z", "doesn't know")):
                with self.subTest(option, value=value):
                    f = self.one(f"Host a\n  {option} {value}\n")
                    self.assertTrue(f.broken)
                    self.assertIn(why, f.why)
        self.assertIn("%z", self.one("Host a\n  ProxyJump x%z\n").what)

    def test_others_can_read_it(self):
        path = self.key("open", 0o640)
        with mock.patch("builtins.open", side_effect=AssertionError("read a key")):
            f = self.one("Host a\n  IdentityFile ~/.ssh/open\n")
        self.assertTrue(f.broken)
        self.assertIn("chmod 600 ~/.ssh/open", f.why)
        self.key("my key", 0o644)
        self.assertIn("chmod 600 ~/.ssh/my\\ key", self.one('Host a\n  IdentityFile "~/.ssh/my key"\n').why)
        os.chmod(path, 0o400)
        self.none("Host a\n  IdentityFile ~/.ssh/open\n")

    def test_public_half(self):
        self.key("id")
        self.key("id.pub", 0o644)
        self.assertEqual(self.fixed("Host a\n  IdentityFile ~/.ssh/id.pub\n"), "Host a\n  IdentityFile ~/.ssh/id\n")

    def test_no_folder(self):
        self.key("id w")
        self.assertEqual(self.fixed('Host a\n  IdentityFile "id w"\n'), 'Host a\n  IdentityFile "~/.ssh/id w"\n')

    def test_a_user_this_machine_doesnt_have(self):
        f = self.one("Host a\n  IdentityFile ~no-such-user-zz/.ssh/id_x\n")
        self.assertEqual((f.broken, f.what, f.fix), (True, "key ~no-such-user-zz/.ssh/id_x can't work", None))
        self.assertEqual(f.why, "~no-such-user-zz stands for the home folder of the user no-such-user-zz, and this "
                                "machine has no such user. ssh doesn't connect at all then. It won't just skip this.")

    def test_folder(self):
        self.assertIn("folder", self.one("Host a\n  IdentityFile ~/.ssh\n").what)

    def test_only_these_but_none(self):
        text = "Host a\n  IdentitiesOnly yes\n"
        self.assertEqual(self.one(text).places[0].key, "identityfile")
        self.none(text, "Host a\n  IdentityFile %d/x\n")
        self.none(text + "Host *\n  IdentityFile %d/x\n")
        self.none("Host a\nHost *\n  IdentitiesOnly yes\n")
        # no keys at all is another way to say it
        self.none(text + "  PubkeyAuthentication no\n")
        self.none(text + "  PreferredAuthentications password,keyboard-interactive\n")
        self.one(text + "  PreferredAuthentications password,publickey\n")
        self.key("id_ed25519")
        self.none(text)


class JumpTests(Case):
    def test_unknown(self):
        f = self.one("Host a\n  ProxyJump bastoin\nHost bastion\n  Port 5\n")
        self.assertFalse(f.broken)
        self.assertIn("bastion?", f.why)
        self.none("Host a\n  ProxyJump b.com,10.0.0.1,u@c:22,d-1\nHost *-1\n  Port 5\n", "Host c\n")

    def test_through_itself(self):
        f = self.one("Host a\n  ProxyJump a\n")
        self.assertTrue(f.broken)
        self.assertIsNone(f.fix)
        self.assertEqual(self.fixed("Host b\n  User x\nHost a\n  Port 5\nHost *\n  ProxyJump b\n"),
                         "Host b\n  User x\n  ProxyJump none\nHost a\n  Port 5\nHost *\n  ProxyJump b\n")

    def test_circle(self):
        f = self.one("Host a\n  ProxyJump b\nHost b\n  ProxyJump u@c\nHost c\n  ProxyJump a\nHost d\n  ProxyJump a\n")
        self.assertIn("a > b > c > a", f.what)
        self.assertEqual(len(f.places), 3)

    def test_circle_through_a_command(self):
        f = self.one("Host a\n  ProxyJump b\nHost b\n  ProxyCommand ssh -W %h:%p u@a\n")
        self.assertIn("a > b > a", f.what)
        self.assertIn("Proxy command", f.why)
        self.one("Host a\n  ProxyJump b\nHost b\n  ProxyCommand ssh -W %h:%p a\n")
        # ways of its own
        for flag in ("-F /dev/null", "-J c", "-o ProxyJump=none"):
            self.none(f"Host a\n  ProxyJump b\nHost b\n  ProxyCommand ssh {flag} -W %h:%p a\nHost c\n  Port 5\n")

    def test_command_for_the_jump_host_too(self):
        f = self.one("Host gw.corp\n  Port 5\nHost *.corp\n  ProxyCommand ssh -W %h:%p gw.corp\n")
        self.assertEqual((f.what, f.broken), ("jumps through itself", True))
        self.none("Host gw.corp\n  ProxyCommand none\nHost *.corp\n  ProxyCommand ssh -W %h:%p gw.corp\n")

    def test_a_long_circle_names_every_host_in_it(self):
        names = "abcde"  # the list only shows a few of them
        text = "".join(f"Host {n}\n  ProxyJump {to}\n" for n, to in zip(names, names[1:] + names[0]))
        f = self.one(text)
        self.assertEqual(set(f.circle), set(names))
        app = m.App.__new__(m.App)
        app.away, app.doc = [], doc(text)
        app.sources, said = [], []
        app.message = lambda text, **_: said.append(text)
        for name in names:
            app.check_jump(name)
        self.assertEqual(len(said), 5, said)

    def test_address_outside_the_list(self):
        self.assertTrue(self.one("Host *\n  ProxyJump b.com\n").broken)

    def test_only_the_first_hop_uses_its_own_jump(self):
        self.none("Host a\n  ProxyJump c,b\nHost b\n  ProxyJump a\nHost c\n  Port 5\n")

    def test_last_in_its_own_list(self):
        self.assertEqual(self.one("Host a a1\nHost b\n  Port 5\nHost a*\n  ProxyJump b,a\n").what, "jumps through itself")

    def test_included_file_may_break_the_circle(self):
        self.none("Host a\n  ProxyJump b\nHost b\n  ProxyJump a\n", "Host b\n  ProxyJump none\n")


class SharingTests(Case):
    def test_no_socket_path(self):
        out = self.fixed("Host a\n  ControlMaster auto\n")
        self.assertEqual(out, "Host a\n  ControlMaster auto\n  ControlPath ~/.ssh/cm-%C\n")
        self.none("Host a\n  ControlPath ~/.ssh/%C\nHost *\n  ControlMaster auto\n")
        self.none("Host a\n  ControlMaster auto\n", "ControlPath ~/.ssh/%C\n")
        self.none("Host a\n  ControlMaster no\n")
        self.none("Host *\n  ControlMaster auto\n", "Host b\n  ControlPath ~/.ssh/%C\n")

    def test_a_path_with_no_room(self):
        with mock.patch.dict(os.environ, HOME="/h"), mock.patch.object(m.os.path, "isdir", return_value=True), \
                mock.patch.object(m, "SOCKET_ROOM", ROOM):
            far = "x" * (m.SOCKET_ROOM - len("/h/me@.example.com:22") + 1) + ".example.com"
            text = f"Host web\n  HostName {far}\n  User me\n  ControlMaster auto\n  ControlPath ~/%r@%h:%p\n"
            f = self.one(text)
            self.assertIn("too long for web", f.what)
            self.none(text.replace(far, far[1:]))
            self.assertIn(m.SOCKET, self.fixed(text))
            self.none(f"Host a\n  ControlMaster auto\n  ControlPath ~/%C\n")

    def test_socket_fixes_come_to_an_end(self):
        for home, names in (("/Users/someoneelse", ("appserver-production-1", "appserver-production-2")), ("/h", ("a", "b"))):
            with mock.patch.dict(os.environ, HOME=home), mock.patch.object(m.os.path, "isdir", return_value=True), \
                    mock.patch.object(m, "SOCKET_ROOM", ROOM):
                text = "".join(f"Host {n}\n  HostName 10.0.0.5\n  ProxyCommand ssh -W %h:%p g{n}\n" for n in names) + \
                    "Host *\n  ControlMaster auto\n  ControlPath ~/.ssh/cm-%r@%h:%p\n"
                self.none(self.fixed(text))
                same = text.replace(f"%h:%p g{names[0]}", "%h:%p gw").replace(f"ssh -W %h:%p g{names[1]}", "ssh gw -W %h:%p")
                self.none(same)

    def test_folder_is_missing(self):
        text = "Host *\n  ControlMaster auto\n  ControlPath ~/.ssh/cm/%C\n"
        self.assertIn("mkdir -m 700 ~/.ssh/cm", self.one(text).why)
        os.mkdir(self.home + "/.ssh/cm")
        self.none(text)

    def test_one_socket_for_all(self):
        self.assertIn("ControlPath ~/.ssh/cm-%C\n", self.fixed("Host *\n  ControlMaster auto\n  ControlPath ~/.ssh/s\n"))
        self.none("Host a\n  ControlMaster auto\n  ControlPath ~/.ssh/s\n")

    def test_keepalive_misses_alone(self):
        self.assertTrue(self.one("Host a\n  ServerAliveCountMax 3\n").broken)
        self.assertTrue(self.one("Host a\n  ServerAliveCountMax 3\n  ServerAliveInterval 0\n").broken)
        self.none("Host a\n  ServerAliveInterval 30\nHost *\n  ServerAliveCountMax 3\n")


class LookTests(Case):
    def test_changed_host_keys(self):
        self.assertEqual(self.fixed("Host a\n  StrictHostKeyChecking no\nHost *\n  StrictHostKeyChecking off\n"),
                         "Host a\n  StrictHostKeyChecking accept-new\nHost *\n  StrictHostKeyChecking accept-new\n")
        # the usual pair for throwaway machines, and this one
        self.none("Host a\n  StrictHostKeyChecking no\n  UserKnownHostsFile /dev/null\n"
                  "Host b\n  HostName 127.0.0.1\n  StrictHostKeyChecking no\n")

    def test_each_value_that_skips_the_check(self):
        one = self.one("Host a\n  StrictHostKeyChecking No\n")
        self.assertIn("Unknown host keys is No, so", one.why)
        two = self.one("Host a\n  StrictHostKeyChecking no\nHost b\n  StrictHostKeyChecking no\nHost *\n  StrictHostKeyChecking off\n")
        self.assertIn("Unknown host keys is no or off, so", two.why)

    def test_an_agent_that_is_a_word(self):
        f = self.one("Host a\n  ForwardAgent agent.sock\n")
        self.assertEqual(f.what, "Forward agent agent.sock is neither yes nor no")
        self.assertIn("looks for it in the folder it's started from", f.why)
        self.assertNotIn("there's none", f.why)  # nobody looked
        self.none("Host a\n  ForwardAgent ~/agent.sock\n")

    def test_agent_for_everyone(self):
        self.assertFalse(self.one("Host *\n  ForwardAgent yes\n").broken)
        self.none("Host a\n  ForwardAgent yes\nHost *\n  ForwardAgent no\n")

    def test_no_jump_host_on_an_old_ssh(self):
        text = "Host a\n  HostName h\n  ProxyJump none\nHost *\n  ProxyJump b\nHost b\n  HostName i\n"
        d = doc(text)
        self.assertFalse([f for f in m.find_mistakes(d, [], set()) if "called none" in f.what])
        with mock.patch.object(m, "jumps_to_none", return_value=True):
            found = next(f for f in m.find_mistakes(d, [], m.outdated(d)) if "called none" in f.what)
        found.fix.change(d)
        self.assertIn("Host a\n  HostName h\n  ProxyCommand none\nHost *\n", d.to_bytes().decode())

    @staticmethod
    def app(text: str) -> Any:
        """Just enough of an App to look for mistakes in a config."""
        app = m.App.__new__(m.App)
        app.doc, app.away, app.sources, app.problems = doc(text), None, [], []
        app.asked, app.old, app.locks, app.rows = set(), set(), {}, []
        return app

    def test_no_jump_host_is_in_the_list(self):
        # what p shows, ProxyJump has a row in the form and still has to get there
        app = self.app("Host a\n  HostName h\n  ProxyJump none\n")
        for old, there in ((True, True), (False, False)):
            with mock.patch.object(m, "jumps_to_none", return_value=old):
                self.assertEqual("jumps through a host called none" in [f.what for f in app.mistakes()], there)

    def test_the_list_only_looks_again_after_a_change(self):
        app = self.app("Host a\n  HostName h\n  ProxyJump a\n")
        app.undos, app.redos, app.layers, app.scr = [], [], [], mock.Mock(getmaxyx=lambda: (24, 80))

        def looks(*keys: Any, **does: Any) -> int:
            """How often p goes through the config when these keys are pressed in it."""
            with mock.patch.object(app, "mistakes", wraps=app.mistakes) as look, \
                    mock.patch.object(app, "menu", side_effect=[(0, k) for k in (*keys, m.ESC)]), \
                    mock.patch.multiple(app, create=True, save=mock.DEFAULT, undo=mock.DEFAULT, redo=mock.DEFAULT,
                                        open_place=mock.DEFAULT, message=mock.DEFAULT, **does):
                app.show_problems()
            return look.call_count
        self.assertEqual(looks(), 1)
        self.assertEqual(looks("x", "?", m.curses.KEY_RESIZE, "f", "j"), 1)  # that one has no fix, so f only says so
        for key in ("s", "u", m.REDO, "\r", " "):
            self.assertEqual(looks("x", key, "x"), 2, key)

        def new_rows(*_: Any) -> tuple[int, str]:
            """A key in the list that ends with other rows, like a Ctrl-C that saved."""
            app.rows = []
            return 0, "x"
        self.assertEqual(looks(menu=mock.Mock(side_effect=lambda *a, **k: new_rows() if app.menu.call_count < 3 else (0, m.ESC))), 3)

    def test_unedited_copy(self):
        f = self.one("Host a\n  HostName h\n  User x\nHost b\n  user x\n  hostname h\n")
        self.assertEqual((f.where, f.places[0].key), ("a, b", "hostname"))
        self.none("Host a\n  HostName h\nHost b\n  HostName h\n  User x\n")
        self.none("Host a\n  HostName h\nHost b\n  HostName h\nHost b*\n  User x\n")
        self.none("Host a\n  HostName %h.com\nHost b\n  HostName %h.com\n")
        self.none("Host a\n  User x\nHost b\n  User x\n")

    def test_outdated(self):
        text = "Host a\n  RSAAuthentication yes\n  Port 5\n"
        self.assertEqual(m.outdated(doc(text)), {"rsaauthentication"})
        self.assertEqual(m.outdated(doc("Host a\n  Port 5\n  KexAlgorithms +ssh-foo\n")), set())
        self.assertEqual(self.fixed(text, outdated={"rsaauthentication"}), "Host a\n  Port 5\n")


class AgreesWithSsh(Case):
    NAMES = ["a", "b", "ab", "a.x", "b.x", "a.y.x", "zz"]
    PATTERNS = ["a", "b", "ab", "a.x", "*", "a*", "*.x", "*.y.x", "?", "!b", "!a.x", "a?"]
    OPTIONS = ["User u", "User v", "Port 1", "Port 2", "ProxyJump a", "ProxyJump b,a.x", "ProxyJump none",
               "ProxyJump q@ab", "ProxyCommand x", "ServerAliveCountMax 5", "ServerAliveInterval 7", "Compression yes",
               "Compression no", "SetEnv A=1", "SetEnv B=1", "ControlMaster auto", "ControlPath ~/%C"]

    def ssh(self, lines: list[str], name: str) -> dict[str, list[str]]:
        """What ssh does for name, by lowercase option. Just "loop" if its jumps go in a circle."""
        path = write(self.home + "/config", "".join(ln + "\n" for ln in lines))
        run = subprocess.run(["ssh", "-T", "-G", "-F", path, "--", name], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True)
        if "jumphost loop" in run.stderr:
            return {"loop": [""]}
        self.assertEqual(run.returncode, 0, run.stderr)
        out = {}
        for line in run.stdout.splitlines():
            key, _, value = line.partition(" ")
            out.setdefault(key, []).append(value)
        return out

    def compare(self, rng: random.Random) -> None:
        """Make a random config, and check with ssh what we say about it."""
        lines = [rng.choice(self.OPTIONS) for _ in range(rng.choice([0, 0, 1]))]
        for _ in range(rng.randint(1, 5)):
            lines.append("Host " + " ".join(rng.sample(self.PATTERNS, rng.choice([1, 1, 1, 2, 3]))))
            lines += ["  " + rng.choice(self.OPTIONS) for _ in range(rng.randint(0, 4))]
        text = "\n".join(lines)
        d = doc(text + "\n")
        found = m.find_mistakes(d, [], set())
        real = {n: self.ssh(lines, n) for n in self.NAMES}
        look = m.Survey(d, [])

        dead = {look.lines[id(ln)]: w for ln, w in look.ignored()}
        for n, line in enumerate(lines, 1):
            if line.startswith("Host"):
                continue
            # what ssh does without the line says whether it did anything
            without = lines[:n - 1] + lines[n:]
            if n in dead:
                for name in self.NAMES:
                    self.assertEqual(self.ssh(without, name), real[name], f"line {n} isn't ignored\n{text}")

        def leads(name: str) -> bool:
            seen = []
            while name not in seen:
                seen.append(name)
                out = real.get(name) or self.ssh(lines, name)
                if "loop" in out:
                    return True
                jump = m.hops(out.get("proxyjump", ["none"])[0])
                if not jump:
                    return False
                name = jump[0]
            return True
        circle = any("jumps through itself" in f.what or "in a circle" in f.what for f in found)
        names = {p for b in d.blocks() for p in b.patterns if m.is_concrete(p)} & set(self.NAMES)
        jumps = {h for ln in d.lines if ln.key == "proxyjump" and id(ln) in look.uses for h in m.hops(ln.value)[:1]}
        self.assertEqual(any(map(leads, names | jumps)), circle, text)

        for f in found:
            for p in f.places:
                users = [real[n] for n in names if n in look.names_using(d.lines[p.line - 1])]
                if "Keepalive misses" in f.what and "ignored" not in f.what:
                    self.assertFalse([u for u in users if u.get("serveraliveinterval", ["0"]) != ["0"]], text)
                if "Shared socket path" in f.what and "ignored" not in f.what:
                    self.assertFalse([u for u in users if "controlpath" in u], text)

    @since(7, 8)
    def test_random_configs(self):
        for seed in range(int(os.environ.get("SEEDS", 40))):
            with self.subTest(seed):
                self.compare(random.Random(seed))


class NoneTests(Case):
    """ProxyJump none in front of a ProxyCommand. The ssh in macOS stops there, others use the command."""
    TEXT = "Host a\n  ProxyJump none\nHost *\n  ProxyCommand x\n"

    @since(7, 8)
    def test_both_ways(self) -> None:
        d = doc(self.TEXT)
        for by, value, shadow in (True, ["x"], None), (False, [], "ProxyJump"):
            with self.subTest(by), mock.patch.object(m, "none_lets_by", lambda by=by: by):
                self.assertEqual(m.inherited(d, d.blocks()[1], "proxycommand", "a")[0], value)
                line = m.find_shadow(d, d.blocks()[2], "proxycommand", "a")
                self.assertEqual(line and line.keyword, shadow)
                self.assertEqual(m.Survey(d, []).value("a", "proxycommand"), "x" * by)
                out = m.Ledger(d, []).gets("a")["proxyjump"]
                self.assertEqual(len(out), 1 + by, "both have a say")

    @since(7, 8)
    def test_a_name_two_wildcards_share(self) -> None:
        d = doc("Host a*\n  ProxyJump none\nHost ?\n  ProxyJump b\nHost ? b\n  ProxyCommand x\n")
        for by in True, False:  # for the host called a it counts, or it doesn't
            with self.subTest(by), mock.patch.object(m, "none_lets_by", lambda by=by: by):
                self.assertEqual([ln.keyword for ln, _ in m.Survey(d, []).ignored()], [] if by else ["ProxyCommand"])

    @since(7, 8)
    def test_what_ssh_does(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run(["ssh", "-T", "-G", "-F", write(os.path.join(tmp, "c"), self.TEXT), "a"], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True).stdout.splitlines()
        self.assertEqual("proxycommand x" in out, m.none_lets_by())


class SpeedTests(Case):
    def test_a_thousand_hosts(self):
        text = "Host *\n  User x\n  ControlMaster auto\n\n" + "".join(
            f"Host h{i} h{i}.*\n  HostName 10.0.{i // 256}.{i % 256}\n  User u{i}\n  IdentityFile ~/.ssh/no{i}\n"
            f"  ProxyJump j{(i + 1) % 1000}\n\n" for i in range(1000))
        start = time.process_time()
        found = self.find(text)
        self.assertLess(time.process_time() - start, 1.5)
        self.assertGreater(len(found), 1000)

    def test_hosts_set_up_twice_dont_each_cost_the_whole_file(self):
        text = "".join(f"Host h{i}\n  HostName 10.0.{i // 256}.{i % 256}\n\n" for i in range(500)) + \
            "Host h*\n  User u\n\n" + "".join(f"Host h{i}\n  Port 2222\n\n" for i in range(30))
        looked = []
        real = m.Ledger

        def ledger(doc: Any, sources: Any) -> Any:
            looked.append(len(doc.lines))
            return real(doc, sources)
        with mock.patch.object(m, "Ledger", ledger):
            found = [f for f in self.find(text) if "twice" in f.what]
        self.assertEqual([bool(f.fix) for f in found], [True] * 25 + [False] * 5)
        self.assertLess(sum(looked), 5000)  # the file has 1600 lines
        found[3].fix.change(self.doc)
        self.assertIn("Host h3\n  HostName 10.0.0.3\n  Port 2222\n\nHost h4\n", self.doc.to_bytes().decode())


CONFIG = """\
Host *
  User top

Host web1
  HostName 10.0.0.5
  User deploy

Host web2
  HostName bob@10.0.0.6
  ProxyJump nope
"""


class ScreenTests(EditCase):
    def test_count_open_fix_undo(self):
        t = self.start(CONFIG)
        t.wait_for("2 problems, 1 thing worth a look. Press p")
        t.send("p", "Doesn't work")
        t.wait_for("Worth a look")
        self.pick(t, "web2 Address bob@", "f")
        t.wait_for("u undoes it")
        self.assertNotIn("Address bob@", t.redraw())
        t.send("u", "Undid:")
        t.wait_for("web2 Address bob@")
        self.pick(t, "web1 User deploy is ignored", "f")
        t.wait_for("u undoes it")
        t.send("\x1b", "q quit")
        self.save(t)
        self.assertEqual(self.text(), CONFIG.replace("Host *\n  User top\n\n", "") + "\nHost *\n  User top\n")

    def test_the_same_one_in_two_files_says_which(self):
        path = write(os.path.join(self.home, "more.conf"), "Host web1\n  LocalCommand echo hi\n")
        t = self.start(f"Include {path}\nHost web2\n  Port 1\nHost web1\n  LocalCommand echo hi\n")
        t.send("p", "never runs")
        said = [ln for ln in t.lines() if "never runs" in ln]
        self.assertEqual((len(said), sum("more.conf" in ln for ln in said)), (2, 1), said)

    def test_enter_goes_to_the_setting(self):
        t = self.start(CONFIG)
        t.send("p", "Doesn't work")
        self.pick(t, "web2 jumps through nope")
        t.wait_for("> Jump through nope")
        t.send("x", "u brings it back")
        t.send("\x1b", "Enter go to it")
        self.assertNotIn("nope", t.redraw())
        t.send("\x1b", "q quit")

    def test_choose_between_several(self):
        t = self.start("Port 5\nHost a\n  Port 6\nHost b\n  Port 7\n")
        t.send("p", "Port 5 overrides 2 hosts")
        t.send("\r", "Which one?")
        t.send("jj\r", "> b")
        self.assertIn("> Port 7", t.redraw())
        t.send("\x1b", "Enter go to it")
        t.send("\r", "Which one?")
        t.send("\r", "> Port 5")
        self.assertIn("Top of file", t.redraw())

    def test_back_on_the_one_they_opened(self):
        # the same finding in two files reads the same, but for the line under the list
        inc = write(os.path.join(self.home, "work"), "Host *\n  ForwardAgent yes\n")
        t = self.start(f"Include {inc}\n\nHost a\n  HostName h\n\nHost *\n  ForwardAgent yes\n")
        t.send("p", "Worth a look")
        t.send("j", "Defaults, line 2 of ~/work")
        t.send("\r", "> Forward agent")
        t.send("\x1b", "Enter go to it")
        self.assertIn("Defaults, line 2 of ~/work", t.redraw())

    def test_nothing_wrong(self):
        t = self.start("Host a\n  Port 5\n")
        self.assertNotIn("Press p", t.redraw())
        t.send("p", "No problems found.")
        t.send("\rf")
        t.send("\x1b", "q quit")

    def test_what_ssh_rejects_comes_first(self):
        t = self.edit("web1", CONFIG)
        self.pick(t, "Port")
        self.type(t, "bad")
        t.wait_for("ssh doesn't accept this")
        t.send("a")
        t.send("\x1b", "q quit")
        t.send("p", "ssh rejects this")
        self.assertRegex(t.redraw(), r"> web1 .*Port bad")
        t.send("\r", "> Port bad")

    def test_name_ssh_would_refuse(self):
        t = self.start("Host a,b\n  Port 5\n")
        t.send("p", "has a comma in its alias")
        self.assertRegex(t.redraw(), r"\bf\s+replaces\b", "that's the key")
        t.send("f", "Replaced the commas. u undoes it.")
        t.send("\x1b", "q quit")
        self.save(t)
        self.assertEqual(self.text(), "Host a b\n  Port 5\n")

    def test_a_name_ssh_refuses(self):
        t = self.start("Host web1\n  HostName 10.0.0.1\nHost R&D\n  HostName 10.0.0.2\n")
        t.send("p", "has & in its alias")
        t.send("\x1b", "q quit")
        t.send("je", "> Alias")
        self.pick(t, "Address")
        t.wait_for("Enter accept")
        self.type(t, "10.0.0.23")
        t.wait_for("Address 10.0.0.23")
        self.assertNotIn("doesn't accept", t.screen())
        t.send("\x1b", "q quit")
        self.save(t)
        self.assertIn("10.0.0.23", self.text())

    @since(9, 6)
    def test_no_use_connecting_to_it(self):
        t = self.start("Host R&D\n  HostName 10.0.0.2\n")
        for key in "\rwv":
            t.send(key, "ssh refuses to connect to a name with & in it. Rename R&D")
            t.send("\x1b", "q quit")

    @since(9, 6)
    def test_nor_to_one_that_starts_with_a_dash(self):
        t = self.start("Host -web1\n  HostName 10.0.0.2\n")
        t.send("\r", "ssh refuses to connect to a name that starts with -. Rename -web1 with e in the host list.")

    def test_jumping_through_itself(self):
        t = self.edit("a", "Host a\n  User x\n")
        self.pick(t, "Jump through")
        t.wait_for("Somewhere else...")
        t.send("\r", "Enter accept")
        self.type(t, "a")
        t.wait_for("ssh can't connect like that: a jumps through itself")
        t.send("\x1b", "1 problem. Press p")
        t.send("s", "Save these changes?")  # only that host is out of reach, that's no reason to block the rest
        t.send("n", "q quit")
        t.send("p", "a jumps through itself")
        self.pick(t, "a jumps through itself")
        t.wait_for("> Jump through a")
        t.send("x", "u brings it back")
        t.send("\x1b", "No problems found.")

    def test_small_and_ascii(self):
        t = self.start(CONFIG.replace("web2", "\u6f22\u5b57" * 9), LC_ALL="C", NO_COLOR="1")
        t.resize(10, 60)
        t.send("p", "Doesn't work")
        for line in t.lines():
            self.assertLess(len(line), 60)
        t.send("\x1b", "q quit")


class MoveDefaultsTests(unittest.TestCase):
    def moved(self, text: str) -> str:
        """The file after moving its first block to the end."""
        d = doc(text)
        m.move_defaults(d, 1)
        return d.to_bytes().decode()

    def test_heading_stays_with_the_hosts(self):
        self.assertEqual(self.moved("#### PROD ####\n# for all\nHost *\n  Port 9\n\nHost a\n"),
                         "#### PROD ####\nHost a\n\n# for all\nHost *\n  Port 9\n")

    def test_no_blank_line_left_at_the_top(self):
        for eol in ("\n", "\r\n"):
            self.assertEqual(self.moved("Host *\n  Port 9\n\n\nHost a\n".replace("\n", eol)),
                             "Host a\n\nHost *\n  Port 9\n".replace("\n", eol))
        self.assertEqual(self.moved("# mine\n\nHost *\n  Port 9\n\n\nHost a\n"), "# mine\n\n\nHost a\n\nHost *\n  Port 9\n")

    def test_heading_of_its_own_goes_along(self):
        self.assertEqual(self.moved("#### DEFAULTS ####\nHost *\n  Port 9\n\n#### PROD ####\nHost a\n"),
                         "#### PROD ####\nHost a\n\n#### DEFAULTS ####\nHost *\n  Port 9\n")


if __name__ == "__main__":
    unittest.main()
