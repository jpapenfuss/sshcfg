"""Settings several hosts share: moving them there and back must not change what any host gets."""
from __future__ import annotations

import os
import random
import subprocess
import tempfile
import unittest
from typing import Container

from helpers import Tui, doc, load, since, write
from test_bulk import BulkCase

m = load()

HOSTS = """\
Host web-1
  HostName 10.0.0.1
  User deploy
  IdentityFile ~/.ssh/id_work

Host web-2
  HostName 10.0.0.2
  User deploy # not root
  IdentityFile ~/.ssh/id_work

Host db1
  HostName 10.0.0.9
  User deploy

Host cache
  HostName 10.0.0.7

Host *
  Compression yes
"""


def commons(d: m.Document, *names: str) -> list[m.Common]:
    return m.common_settings([b for b in d.blocks() if set(b.patterns) & set(names)])


def moved(text: str, picks: Container[str], to: list[str] | int, place: int = 0) -> m.Document:
    """The file after sharing some options of the first two hosts. See move_shared() and share_places()."""
    d = doc(text)
    blocks = d.blocks()
    found = [c for c in m.common_settings(blocks[1:3]) if c.key in picks]
    return m.move_shared(d, found, to, m.share_places(blocks, 2)[place])


def differ(a: str | m.Document, b: str | m.Document) -> dict[str, list[str]]:
    """Hosts that get something else in b than in a, and which options."""
    a, b = (doc(x) if isinstance(x, str) else x for x in (a, b))
    names = m.every_name(a, [])
    return m.compare_gets(m.Ledger(a, []), m.Ledger(b, []), names)


class LedgerTests(unittest.TestCase):
    def test_same_values_in_another_place(self):
        self.assertEqual(differ("Host a\n User x\nHost *\n Port 1\n", "Host a\n Port 1\nHost *\n user x\n"), {})

    def test_first_one_wins(self):
        self.assertEqual(differ("Host a\n User x\n User y\n", "Host a\n User x\n"), {})
        self.assertEqual(differ("Host a\n User x\n", "User y\nHost a\n User x\n"), {"a": ["user"]})

    def test_order_of_keys_counts(self):
        one, two = " IdentityFile 1\n", " IdentityFile 2\n"
        self.assertEqual(differ("Host a\n" + one + two, "Host a\n" + two + one), {"a": ["identityfile"]})
        self.assertEqual(differ("Host a\n" + one + two + one, "Host a\n" + one + two), {})

    def test_rivals(self):
        self.assertEqual(differ("Host a\n ProxyJump b\n ProxyCommand c\n", "Host a\n ProxyCommand c\n ProxyJump b\n"),
                         {"a": ["proxyjump"]})

    def test_past_a_match_that_asks_about_it(self):
        def text(header: str, key: str) -> tuple[str, str]:
            return f"Host a\n {key} x\nMatch {header}\n Port 1\n", f"Host a\nMatch {header}\n Port 1\nHost a\n {key} x\n"
        self.assertEqual(differ(*text("user x", "User")), {"a": ["user"]})
        self.assertEqual(differ(*text("exec true", "User")), {"a": ["user"]})
        self.assertEqual(differ(*text("originalhost a", "Compression")), {})
        self.assertEqual(differ(*text("all", "Port")), {"a": ["port"]})

    def test_past_an_unreadable_include(self):
        self.assertEqual(differ("Host a\n User x\nHost *\n Include %d/x\n",
                                "Host a\nHost *\n Include %d/x\n User x\n"), {"a": ["user"]})

    def test_second_pass_goes_by_the_address(self):
        text = "Host a\n HostName a.lan\n%s"
        lan = "Host *.lan\n User x\n"
        self.assertEqual(differ(text % "", text % lan), {})
        final = "Match final all\n Port 1\n"
        self.assertEqual(differ(text % final, text % (final + lan)), {"a": ["user"]})

    def test_included_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            inc = write(os.path.join(tmp, "inc"), "Host a b\n User inc\n")
            d = doc(f"Host a\n User x\nHost *\n Include {inc}\n")
            sources = m.load_includes(d, tmp)[0]
            self.assertEqual(sorted(m.every_name(d, sources)), ["a", "b"])
            new = m.Document(d.lines[:1] + d.lines[2:] + [m.parse_line(" User x\n")])
            changed = m.compare_gets(m.Ledger(d, sources), m.Ledger(new, sources), ["a", "b"])
            self.assertEqual(changed, {"a": ["user"]})


class CommonTests(unittest.TestCase):
    def test_what_they_share(self):
        found = commons(doc(HOSTS), "web-1", "web-2")
        self.assertEqual([c.key for c in found], ["user", "identityfile"])
        self.assertEqual(found[0].raw, ["User deploy # not root"])

    def test_one_keeps_its_own(self):
        d = doc("Host a\n User x\nHost b\n User x\nHost c\n User z\n")
        c, = commons(d, "a", "b", "c")
        self.assertEqual([b.patterns for b in c.keep], [["c"]])
        self.assertEqual(differ(d, m.move_shared(d, [c], ["a", "b", "c"])), {})

    def test_only_the_last_keys_can_move(self):
        d = doc("Host a\n IdentityFile 1\n IdentityFile 2\nHost b\n IdentityFile 2\n")
        c, = commons(d, "a", "b")
        self.assertEqual((c.raw, c.why), (["IdentityFile 2"], ""))
        self.assertEqual(differ(d, m.move_shared(d, [c], ["a", "b"])), {})
        d = doc("Host a\n IdentityFile 2\n IdentityFile 1\nHost b\n IdentityFile 2\n")
        c, = commons(d, "a", "b")
        self.assertIn("a has others after it", c.why)

    def test_ignoreunknown_and_include_stay(self):
        self.assertEqual(commons(doc("Host a\n IgnoreUnknown x\n Include y\nHost b\n IgnoreUnknown x\n Include y\n"),
                                 "a", "b"), [])

    def test_comments_all_survive(self):
        c, = commons(doc("Host a\n User x # one\nHost b\n User x # two\n"), "a", "b")
        self.assertEqual(c.raw, ["User x # one; two"])


class MoveTests(unittest.TestCase):
    def test_new_block_before_defaults(self):
        out = moved(HOSTS, ["user", "identityfile"], ["web-*"]).to_bytes().decode()
        self.assertEqual(out, """\
Host web-1
  HostName 10.0.0.1

Host web-2
  HostName 10.0.0.2

Host db1
  HostName 10.0.0.9
  User deploy

Host cache
  HostName 10.0.0.7

Host web-*
  User deploy # not root
  IdentityFile ~/.ssh/id_work

Host *
  Compression yes
""")
        self.assertEqual(differ(HOSTS, out), {})

    def test_comment_doesnt_go_to_the_next_host(self):
        out = moved("Host a\n  Port 1\n# old\n  User x\n# b's\nHost b\n  User x\n", ["user"], ["a", "b"])
        self.assertEqual(m.get_note(out, out.blocks()[2]), ["b's"])

    def test_no_newline_at_the_end(self):
        out = moved("Host a\n User x\nHost b\n User x", ["user"], ["a", "b"]).to_bytes().decode()
        self.assertEqual(out, "Host a\nHost b\n\nHost a b\n User x\n")

    def test_crlf(self):
        out = moved(HOSTS.replace("\n", "\r\n"), ["user"], ["web-*"]).to_bytes()
        self.assertEqual(out.count(b"\n"), out.count(b"\r\n"))

    def test_two_of_three(self):
        """One value of an option is enough for two to have. Of keys and the like, it takes all of them."""
        d = doc("Host a\n  User bob\n  IdentityFile ~/k\nHost b\n  User bob\n  IdentityFile ~/k\nHost c\n  Port 22\n")
        self.assertEqual([(c.key, c.value, len(c.lines), c.why) for c in m.common_settings(d.blocks()[1:])], [("user", "bob", 2, "")])
        self.assertEqual([c.key for c in m.common_settings(d.blocks()[1:3])], ["user", "identityfile"])

    def test_into_a_block_that_has_it(self):
        text = HOSTS.replace("Host *\n", "Host web-*\n  User deploy\n\nHost *\n")
        d = doc(text)
        user = [c for c in m.common_settings(d.blocks()[1:3]) if c.key == "user"]
        out = m.move_shared(d, user, 5)
        self.assertEqual(sum(ln.key == "user" for ln in out.lines), 2)  # db1's and the shared one
        self.assertEqual(differ(d, out), {})

    def test_wildcard_in_the_way(self):
        text = HOSTS.replace("Host *\n", "Host web*\n  User other\n\nHost *\n")
        self.assertEqual(differ(text, moved(text, ["user"], ["web-*"])), {"web-1": ["user"], "web-2": ["user"]})
        self.assertEqual(differ(text, moved(text, ["user"], ["web-*"], 1)), {})

    def test_diff_goes_by_host(self):
        text = "Host a\n User x\nHost b\n User x\n"
        new = m.move_shared(d := doc(text), commons(d, "a", "b"), ["a", "b"])
        self.assertEqual(m.moved_lines(d, new), [" Host a", "- User x", " Host b", "- User x", "+", "+Host a b", "+ User x"])
        back = m.write_into(new, new.blocks()[3], [], ["a", "b"])
        self.assertEqual(m.moved_lines(new, back), [" Host a", "+ User x", " Host b", "+ User x", "-Host a b", "- User x"])

    def test_and_back(self):
        d = doc(HOSTS)
        shared = moved(HOSTS, ["user", "identityfile"], ["web-*"])
        block = next(b for b in shared.blocks() if b.patterns == ["web-*"])
        back = m.write_into(shared, block, [], ["web-1", "web-2"])
        self.assertEqual(differ(d, back), {})
        self.assertNotIn("web-*", back.to_bytes().decode())


class PatternTests(unittest.TestCase):
    def test_suggestions(self):
        for names, want in ((["web1", "web2"], "web*"), (["web1", "web12"], "web*"), (["web-1", "web-new"], "web-*"),
                            (["a.example.com", "b.example.com"], "*.example.com"), (["prod-web", "prod-worker"], "prod-*"),
                            (["webfront", "webback"], None), (["web1", "db1"], None), (["web1"], None),
                            (["eu-web.lan", "eu-db.lan"], "eu-*.lan"), (["a-b", "a-"], "a-*")):
            self.assertEqual(m.suggest_pattern(names), want, names)
            if want:
                self.assertTrue(all(m.host_matches([want], n) for n in names))

    def test_errors(self):
        for patterns in ([], ["!a"], ["*"], ["a,b*"], ["nope"], ["web1"], ["we b*"]):
            self.assertTrue(m.patterns_error(patterns, {"web1", "a"}), patterns)
        for patterns in (["web*"], ["web1", "a"], ["*", "!a"], ["web?", "a"]):
            self.assertIsNone(m.patterns_error(patterns, {"web1", "a"}), patterns)


class RowTests(unittest.TestCase):
    TEXT = "Host a\n User x\nHost b\n User y\nHost a b\n Port 1\n"

    def rows(self, d: m.Document) -> list[tuple[str | None, str]]:
        return [(r.alias, r.label) for r in m.host_rows(d, [])]

    def test_a_list_of_hosts_is_one_shared_row(self):
        self.assertEqual(self.rows(doc(self.TEXT)), [("a", "a"), ("b", "b"), (None, "a b")])

    def test_aliases_are_still_hosts(self):
        self.assertEqual(self.rows(doc("Host a b\n User x\n")), [("a", "a"), ("b", "b")])
        self.assertEqual(self.rows(doc("Host a\nHost a b\n")), [("a", "a"), ("a", "a"), ("b", "b")])

    def test_names_follow(self):
        d = doc("Host a\nHost b\nHost c\nHost a b c\n Port 1\n")
        m.follow_names(d, [], lambda: m.set_patterns(d, d.blocks()[1], ["z"]), {"a": ["z"]})
        self.assertEqual(d.blocks()[4].patterns, ["z", "b", "c"])
        m.follow_names(d, [], lambda: m.delete_block(d, d.blocks()[2]), {"b": []})
        self.assertEqual(d.blocks()[3].patterns, ["z", "c"])
        m.follow_names(d, [], lambda: m.delete_block(d, d.blocks()[2]), {"c": []})
        self.assertEqual(d.to_bytes(), b"Host z\n Port 1\n")


class ProofTests(unittest.TestCase):
    """Random configs: whenever our comparison says a move is safe, ssh has to agree."""

    def ssh(self, path: str, name: str) -> bytes:
        """What ssh -G prints for name."""
        run = subprocess.run(["ssh", "-T", "-G", "-F", path, "--", name], stdin=subprocess.DEVNULL, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    @since(8, 0)
    def test_ssh_agrees(self):
        rnd = random.Random(7)
        options = ["User x", "User y", "Port 1", "Port 2", "IdentityFile /k1", "IdentityFile /k2", "IdentityFile /k3",
                   "LocalForward 1 a:1", "LocalForward 2 a:2", "ProxyJump j", "ProxyCommand nc", "SendEnv A", "SendEnv B",
                   "SetEnv A=1 B=2", "Compression yes", "CertificateFile /c1", "CertificateFile /c2"]
        safe = unsafe = 0
        with tempfile.TemporaryDirectory() as tmp:
            for n in range(80):
                def body(k: int) -> str:
                    return "".join(f" {o}\n" for o in rnd.sample(options, k))
                text = "".join(f"Host {h}\n HostName {h}.lan\n{body(5)}\n" for h in ("w1", "w2", "w3"))
                text += rnd.choice(["", "Host w*\n" + body(2), "Match user x\n" + body(1), "Match host w1.lan\n" + body(2),
                                    "Match final all\n" + body(1), "Host *.lan\n" + body(2) + "Match final all\n Port 9\n"])
                text += "Host *\n" + body(3)
                d = doc(text)
                picks = [c for c in m.common_settings(d.blocks()[1:4]) if not c.why]
                for c in picks:
                    new = m.move_shared(d, [c], rnd.choice([["w1", "w2", "w3"], ["w*"], ["*.lan", "w?"]]),
                                        m.share_places(d.blocks(), 3)[0])
                    if differ(d, new):
                        unsafe += 1
                        continue
                    safe += 1
                    a, b = (write(os.path.join(tmp, x), y.to_bytes()) for x, y in (("a", d), ("b", new)))
                    for name in ("w1", "w2", "w3"):
                        self.assertEqual(self.ssh(a, name), self.ssh(b, name), f"{c}\n{text}\n{new.to_bytes().decode()}")
        self.assertGreater(safe, 20)
        self.assertGreater(unsafe, 20)


class SharedCase(BulkCase):
    def marked(self, keys: str, text: str = HOSTS, **env: str) -> Tui:
        return super().marked(keys, text, **env)


@since(8, 6)
class ShareTests(SharedCase):
    def share(self, keys: str = "  r", text: str = HOSTS, **env: str) -> Tui:
        """At the list of what the marked hosts have in common."""
        t = self.marked(keys, text, **env)
        t.wait_for("The same on all of them")
        return t

    def test_share_with_a_wildcard(self):
        t = self.share()
        self.assertIn("[*] User", t.redraw())
        t.send("\r", "web-*, also for new ones")
        t.wait_for("every name that starts with web-")
        t.send("\r", "Share User, Private keys?")
        t.wait_for("All 4 hosts get exactly what they get now. ssh agrees.")
        self.assertIn("+Host web-*", t.screen())
        t.send("y", "Shared User, Private keys")
        want = moved(HOSTS, ["user", "identityfile"], ["web-*"]).to_bytes().decode()
        t.send("u", "Undid: sharing User, Private keys with web-*")
        t.send("\x12", "Redid")
        self.assertEqual(self.saved(t), want)

    def test_share_by_name(self):
        t = self.share("   r")
        t.send("\r", "Only web-1, web-2, db1")
        t.send("\r", "ssh agrees")
        t.send("y", "Shared User")
        self.assertIn("web-1 web-2 db1", t.redraw())
        self.assertIn("Host web-1 web-2 db1\n  User deploy # not root\n\nHost *\n", self.saved(t))

    def test_wildcard_that_covers_another(self):
        t = self.share(text=HOSTS.replace("Host db1", "Host web-old"))
        t.send("\r", "web-* isn't offered: it's every name that starts with web-, so also web-old")
        self.assertIn("Only web-1, web-2", t.screen())
        self.pick(t, "Another wildcard")
        t.wait_for("exactly one character")
        t.send("\r", "Not like that: web-old would get Private keys")
        t.send("\x15web-?", "2 of 4 hosts match")
        t.send("\r", "ssh agrees")
        t.send("y", "Shared User")
        self.assertIn("Host web-?\n", self.saved(t))

    def test_one_that_there_is(self):
        t = self.share(text=HOSTS.replace("Host *\n", "Host web-*\n  Port 22\n\nHost *\n"))
        t.send("\r", "web-*, add it there")
        t.send("\r", "ssh agrees")
        t.send("y", "Shared User")
        self.assertIn("Host web-*\n  Port 22\n  User deploy # not root\n  IdentityFile", self.saved(t))

    def test_stuck_ones_say_why(self):
        t = self.marked("  j r")  # cache has no user
        t.wait_for("Can't be shared")
        t.wait_for("cache would get User deploy")
        t.send(" ", "This one can't be shared")
        t.send("\r", "None of these can be shared")

    def test_too_few(self):
        t = self.marked(" r")
        t.wait_for("at least two hosts")

    def test_nothing_in_common(self):
        t = self.marked("jj  r")
        t.wait_for("have no setting in common")

    def test_small_screen(self):
        t = self.marked("  ")
        t.resize(10, 60)
        t.send("r", "[*] User")
        t.send("\r", "web-*")
        t.send("\r", "Share User")
        t.send("n", "web-*")

    def test_ssh_may_not_be_asked(self):
        text = "Match exec true\n  Port 1\n\n" + HOSTS
        t = self.start(text, expect=None)
        t.wait_for("[y/N]")
        t.send("n\r", "web-1")
        t.send("j" * 9 + "k" * 9 + "  r", "The same on all of them")
        t.send("\r", "web-*")
        t.send("\r", "ssh didn't confirm it")
        t.send("n", "web-*")


@since(8, 6)
class UnshareTests(SharedCase):
    SHARED = moved(HOSTS, ["user", "identityfile"], ["web-*"]).to_bytes().decode()

    def test_write_it_back(self):
        t = self.marked("", self.SHARED)
        self.pick(t, "web-*", "r")
        t.wait_for("Who uses web-*")
        t.send("\r", "2 hosts use it")
        self.assertIn("User deploy, Private keys", t.screen())
        t.send("\r", "ssh agrees")
        t.wait_for("won't get them anymore")
        t.send("y", "have the settings of web-* now")
        t.send("u", "Undid: unsharing web-*")
        t.send("\x12", "Redid")
        out = self.saved(t)
        self.assertNotIn("web-*", out)
        self.assertEqual(differ(HOSTS, out), {})

    def test_a_host_in_another_file_stays_as_it_is(self):
        inc = write(os.path.join(self.home, "work"), "Host web-far\n  Port 1\n")
        t = self.marked("", f"Include {inc}\n\n" + self.SHARED)
        self.pick(t, "web-*", "r")
        t.send("\r", "3 hosts use it")
        t.send("\r", "web-far is in ~/work, and settings can't be moved")

    def test_a_name_without_an_entry_has_nowhere_to_put_them(self):
        t = self.marked("", "Host web-1\n  ProxyJump web-gate\n\nHost web-*\n  User x\n\nHost *\n  Compression yes\n")
        self.pick(t, "web-*", "r")
        t.send("\r", "2 hosts use it")
        t.send("\r", "Can't do that: web-gate has no entry of its own. Press a in the list to add it first.")

    def test_two_names_in_one_block(self):
        t = self.marked("", "Host web-1 old\n  Port 1\n\nHost web-*\n  User x\n\nHost *\n  Compression yes\n")
        self.pick(t, "web-*", "r")
        t.send("\r", "1 host uses it")
        t.send("\r", "Can't do that without changing a host: old would get User x")

    def test_caption_says_so(self):
        t = self.marked("", self.SHARED)
        self.pick(t, "web-*", "")
        t.wait_for("r shows who uses it")

    def test_with_marks_r_is_for_those(self):
        t = self.marked(" ", self.SHARED)
        self.pick(t, "web-*", "")
        self.assertNotIn("r shows who uses it", t.redraw())

    def test_new_one(self):
        t = self.marked("r")
        t.wait_for("You have 4 hosts")
        t.send("web-", "0 of 4 hosts match")
        t.send("*", "2 of 4 hosts match")
        t.send("\r", "> ")
        t.wait_for("Esc back")
        self.pick(t, "Port")
        self.type(t, "2222")
        self.assertIn("Host web-*\n    Port 2222\n\nHost *\n", self.saved(t))

    def test_new_one_for_a_list_of_names(self):
        t = self.marked("r")
        t.send("web-1 db1\r", "Shared by: web-1, db1.")
        self.pick(t, "Port")
        self.type(t, "2222")
        self.back(t, "Shared settings")
        self.assertIn("Host web-1 db1\n    Port 2222\n\nHost *\n", self.saved(t))
        t.send("r", "Who uses web-1 db1...")
        t.send("j\r", "You have 4 hosts")
        t.send("web-1 db1\r", "web-1 db1 is there already. These are its settings.")
        self.assertIn("config > web-1 db1", t.redraw())

    def test_new_one_wants_known_names(self):
        t = self.marked("r")
        t.wait_for("You have 4 hosts")
        t.send("web-1 nope\r", "nope isn't in your list")
        t.send("\x15*\r", "every host")


@since(8, 6)
class FollowTests(SharedCase):
    LIST = HOSTS.replace("Host *\n", "Host web-1 db1\n  Port 2222\n\nHost *\n")

    def test_rename(self):
        t = self.marked("e", self.LIST)
        self.pick(t, "Alias")
        self.type(t, "www")
        t.wait_for("> Alias www")
        self.assertIn("Host www db1\n", self.saved(t))

    def test_rename_out_of_a_wildcard(self):
        t = self.marked("e", UnshareTests.SHARED)
        self.pick(t, "Alias")
        self.type(t, "www")
        t.wait_for("www no longer gets the shared settings of web-*")

    def test_copy(self):
        t = self.marked("c", self.LIST)
        t.wait_for("new alias")
        self.type(t, "web-9")
        t.wait_for("> Address")
        self.assertIn("Host web-1 web-9 db1\n", self.saved(t))

    def rename(self, text: str, old: str, new: str) -> Tui:
        """Start with that config and give a host another alias."""
        t = self.start(text)
        self.pick(t, old, "e")
        t.wait_for("> Alias")
        self.pick(t, "Alias")
        self.type(t, new)
        return t

    def test_left_out_stays_out(self):
        t = self.rename("Host hop\n  HostName h\n\nHost a\n  HostName a\n\nHost * !hop\n  ProxyJump hop\n", "hop", "jump")
        t.wait_for("Point it to jump too?")
        t.send("y", "updated 1 host")
        self.assertNotIn("doesn't get the same", t.redraw())
        self.assertIn("Host * !jump\n  ProxyJump jump\n", self.saved(t))

    def test_two_names_at_once(self):
        t = self.rename("Host web1 web1.lan\n  Port 2222\n\nHost web*\n  User www\n", "web1", "app1 app1.lan")
        t.wait_for("app1, app1.lan have no address")
        t.wait_for("app1, app1.lan no longer get the shared settings of web*")
        said = " ".join(t.redraw().split())
        self.assertIn("User unset, was www", said)
        self.assertIn("Same for app1.lan.", said)

    def test_two_names_stay_out_each_on_its_own(self):
        for left_out, want in (("!a1", "!a2"), ("!b1", "!b2"), ("!a1 !b1", "!a2 !b2")):
            with self.subTest(left_out):
                t = self.rename(f"Host a1 b1\n  HostName h\n\nHost * {left_out}\n  User www\n", "a1", "a2 b2")
                t.wait_for("> Alias a2 b2")
                self.assertNotIn("doesn't get the same", t.redraw())
                self.assertIn(f"Host a2 b2\n  HostName h\n\nHost * {want}\n", self.saved(t))

    def test_two_names_with_hosts_behind_them(self):
        t = self.rename("Host a1 b1\n  HostName h\n\nHost x\n  ProxyJump a1\n\nHost y\n  ProxyJump me@b1\n\n"
                        "Host z\n  ProxyJump a1,b1\n", "a1", "a2 b2")
        t.wait_for("jump through a1, b1. Point them to a2, b2 too?")
        t.send("y", "updated 3 hosts")
        self.assertRegex(self.saved(t), r"(?s)x\n  ProxyJump a2\n.*y\n  ProxyJump me@b2\n.*z\n  ProxyJump a2,b2\n")

    def test_copy_of_one_left_out(self):
        t = self.start("Host hop\n  HostName h\n\nHost * !hop\n  ProxyJump hop\n")
        self.pick(t, "hop", "c")
        t.wait_for("new alias")
        self.type(t, "hop2")
        t.wait_for("> Address")
        self.assertIn("Host * !hop !hop2\n", self.saved(t))

    def test_another_name_gets_other_settings(self):
        t = self.rename("Host db1\n  HostName h\n\nHost web*\n  User www\n", "db1", "web9")
        t.wait_for("because of its name or its place in the file: User www, was unset.")

    def test_another_name_is_another_address(self):
        t = self.rename("Host db1\n  HostName %h.example.com\n", "db1", "db2")
        t.wait_for("db2 connects to db2.example.com, db1 to db1.example.com.")

    def test_loses_one_wildcard_and_gains_another(self):
        t = self.rename("Host web1\n  HostName h\n\nHost web*\n  User x\n\nHost db*\n  Port 99\n", "web1", "db1")
        t.wait_for("db1 no longer gets the shared settings of web-*".replace("-", ""))
        t.wait_for("Port 99, was unset")

    def test_copy_says_what_it_doesnt_get(self):
        t = self.start("Host web-1\n  HostName h\n\nHost web-*\n  User www\n")
        self.pick(t, "web-1", "c")
        t.wait_for("new alias")
        self.type(t, "app")
        t.wait_for("app doesn't get the same as web-1, because of its name or its place in the file: User unset, was www.")

    def test_delete(self):
        t = self.marked("d", self.LIST)
        t.send("y", "Deleted web-1")
        out = self.saved(t)
        self.assertNotIn("web-1", out)
        self.assertIn("Host db1\n  HostName 10.0.0.9\n  User deploy\n  Port 2222\n", out)

    def test_delete_marked(self):
        t = self.marked("  d", self.LIST)
        t.send("y", "Deleted 2 hosts")
        self.assertNotIn("web-1", self.saved(t))


if __name__ == "__main__":
    unittest.main()
