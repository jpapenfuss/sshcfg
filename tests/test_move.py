"""Moving hosts around in the file, and groups made of heading comments."""
from __future__ import annotations

import fnmatch
import os
import random
import unittest
from collections import Counter
from typing import Iterable

from helpers import Tui, doc, load, write
from test_bulk import BulkCase

m = load()

GROUPED = """\
# my servers

Host jump
  HostName jump.example.com
  User ops

#### PROD ####

# billing, ask Sam
Host web1
  HostName 10.0.0.1
  User deploy
  #Port 2222

Host web2
  HostName 10.0.0.2

#### LAB ####

Host nas
  HostName 192.168.1.5

Host web*
  User www

Host *
  User me
"""


def plan(text: str, *names: str) -> m.MovePlan:
    """For moving the hosts with these names."""
    d = doc(text)
    return m.MovePlan(d, {b.index for b in d.blocks() if set(names) & set(b.patterns)})


def moved(text: str, names: str, at: int, title: str = "") -> str:
    """The file after moving hosts to place at. title is a new group for them."""
    return "".join(ln.raw for ln in plan(text, *names.split()).take(at, title))


def changes(text: str, name: str, at: int, sources: Iterable[m.Source] = ()) -> tuple[dict[str, list[str]], list[str]]:
    """What moving a host to place at does to what ssh does, see OrderCheck.changes()."""
    p = plan(text, name)
    return m.OrderCheck(p.doc, list(sources)).changes(p.order(at), {b.block.index for b in p.moving})


class HeadingTests(unittest.TestCase):
    def test_headings(self):
        for text in ("#### PROD ####", "#### PROD", "# --- PROD ---", "# == PROD ==", "# ---- PROD ----------------",
                     "########\n# PROD\n########", "#------\n#  PROD    #\n#------"):
            for gap in ("\n", "\n\n"):
                d = doc(f"Host a\n\n{text}{gap}Host b\n")
                self.assertEqual(m.block_groups(d), {2: "PROD"}, text)

    def test_unsure_means_no(self):
        for text in ("# PROD", "#Port 22", "#####Port 22", "########", "# PROD\n#======", "# vim: ft=ssh ####",
                     "#### BEGIN ANSIBLE MANAGED BLOCK ####", "  #### PROD ####\n  User x",
                     "#### Do not ever change this file by hand please ####", "#####\n# My config\n# by me\n#####"):
            self.assertEqual(m.group_titles(doc(f"Host a\n  User y\n\n{text}\n\nHost b\n")), [], text)

    def test_inside_a_block_is_not_one(self):
        self.assertEqual(m.group_titles(doc("Host a\nUser x\n#### net ####\nPort 2\n")), [])

    def test_label_of_one_host(self):
        text = "#### web1 ####\nHost web1\n  User x\n\n#### web2 ####\nHost web2\n"
        self.assertEqual(m.group_titles(doc(text)), [])
        self.assertEqual(moved(text, "web1", 1), "#### web2 ####\nHost web2\n\n#### web1 ####\nHost web1\n  User x\n")

    def test_a_label_stays_one_when_its_alias_goes(self):
        text = "# ----- web1 -----\nHost web1 www\n  User x\n\nHost db1\n"
        d = doc(text)
        m.set_patterns(d, d.blocks()[1], ["www"])
        self.assertEqual(d.to_bytes().decode(), "# ----- www -----\nHost www\n  User x\n\nHost db1\n")
        self.assertEqual(m.block_groups(d), {})
        d = doc(text.replace("web1 www", "web1 *.lan www"))
        m.set_patterns(d, d.blocks()[1], ["*.lan", "www"])  # the name of a host says more than a wildcard
        self.assertEqual(d.to_bytes().decode(), "# ----- www -----\nHost *.lan www\n  User x\n\nHost db1\n")
        d = doc(text)
        m.set_patterns(d, d.blocks()[1], ["web1"])  # still its label
        self.assertEqual(d.to_bytes().decode(), "# ----- web1 -----\nHost web1\n  User x\n\nHost db1\n")

    def test_end_of_a_group(self):
        text = "#### a ####\nHost x\n\n#### end a ####\n\nHost y\n"
        self.assertEqual(m.block_groups(doc(text)), {1: "a"})

    def test_delete_takes_its_label_but_not_the_heading(self):
        d = doc("#### PROD ####\n#### web1 ####\nHost web1\n\nHost web2\n")
        m.delete_block(d, d.blocks()[1])
        self.assertEqual(d.to_bytes(), b"#### PROD ####\nHost web2\n")

    def test_rename_keeps_the_look(self):
        for old, new in (("#### PROD ####", "#### stage ####"), ("# --- PROD ---", "# --- stage ---"),
                         ("# --- PROD ------------", "# --- stage -----------"),
                         ("#-----\n# PROD     #\n#-----", "#-----\n# stage    #\n#-----")):
            d = doc(f"{old}\nHost a\n")
            m.rename_group(d, 0, "stage")
            self.assertEqual(d.to_bytes().decode(), f"{new}\nHost a\n")

    def test_rename_leaves_a_bare_end_alone(self):
        for old in ("d", "en", "E", "prod"):  # all but the last are in the word end
            d = doc(f"# --- {old} ---\n\nHost a\n\n# --- end ---\n\nHost b\n")
            m.rename_group(d, 0, "work")
            self.assertEqual(d.to_bytes().decode(), "# --- work ---\n\nHost a\n\n# --- end ---\n\nHost b\n", old)
        for close in ("end of PROD", "End prod", "/prod"):
            d = doc(f"# --- prod ---\n\nHost a\n\n# --- {close} ---\n\nHost b\n")
            m.rename_group(d, 0, "work")
            self.assertEqual(d.to_bytes().decode(), f"# --- work ---\n\nHost a\n\n# --- {close[:-4]}work ---\n\nHost b\n")
            self.assertEqual(m.block_groups(d), {1: "work"})

    def test_rename_refuses(self):
        for name in ("", "lab", "x" * 50, "----"):
            d = doc(GROUPED)
            with self.assertRaises(ValueError):
                m.rename_group(d, 0, name)
            self.assertEqual(d.to_bytes().decode(), GROUPED)


class MoveTests(unittest.TestCase):
    WEB1 = "# billing, ask Sam\nHost web1\n  HostName 10.0.0.1\n  User deploy\n  #Port 2222\n\n"

    def test_all_of_it_moves(self):
        rest = GROUPED.replace(self.WEB1, "")
        self.assertEqual(moved(GROUPED, "web1", 5), rest.replace("Host web*", self.WEB1 + "Host web*"))

    def test_switched_off_setting_below_belongs_to_the_host_above(self):
        self.assertEqual(moved("Host a\n  User x\n#Port 1\nHost b\n  User y\n", "b", 0),
                         "Host b\n  User y\nHost a\n  User x\n#Port 1\n")

    def test_no_newline_at_the_end(self):
        self.assertEqual(moved("Host a\n\nHost b", "b", 0), "Host b\n\nHost a\n")

    def test_crlf(self):
        self.assertEqual(moved("Host a\r\n\r\nHost b\r\n", "a", 1), "Host b\r\n\r\nHost a\r\n")

    def test_new_group_copies_the_style(self):
        self.assertIn("\n\n# --- lab ---\nHost b\n",
                      moved("# --- prod ---\nHost a\n\nHost b\n", "b", 2, "lab"))
        self.assertIn("\n\n#### lab ####\nHost b\n", moved("Host a\n\nHost b\n", "b", 1, "lab"))

    def test_new_group_swallows_nobody(self):
        p = plan(GROUPED, "web2")
        for at in p.places(True):
            d = m.Document(p.take(at, "new"))
            found = m.block_groups(d)
            groups = {b.patterns[0]: found.get(b.index) for b in d.blocks()[1:] if m.is_concrete(b.patterns[0])}
            self.assertEqual(groups, {"jump": None, "web1": "PROD", "web2": "new", "nas": "LAB"})

    def test_random_files(self):
        """Nothing gets lost, doubled or handed to another host, wherever it goes."""
        r = random.Random(7)
        for _ in range(400):
            out = [r.choice(["", "# mine\n", "User x\n#Port 1\n\n"])]
            for i in range(r.randint(1, 6)):
                gap = r.choice(["\n", "\n", "", "\n\n\n"])
                out.append(r.choice(["", "", f"#### G{i} ####\n{gap}", f"####\n# G{i}\n####\n", "# stray\n\n",
                                     "#Host old\n#  User z\n\n", "#-------\n"]))
                out.append(r.choice(["", f"# note {i}\n", f"#Port {i}\n"]) + f"Host h{i}\n  User u{i}\n" +
                           r.choice(["", f"#Port 5{i}\n", f"  # in {i}\n", f"# below {i}\n"]) + gap)
            text = "".join(out)
            d = doc(text)
            self.assertEqual("".join(ln.raw for p in m.split_parts(d) for ln in p.lines + p.after), text)
            hosts = [b.index for b in d.blocks()[1:]]
            p = m.MovePlan(d, set(r.sample(hosts, r.randint(1, min(3, len(hosts))))))
            for at in p.places():
                try:
                    new = m.Document(p.take(at))
                except ValueError as e:  # the screen says so and they pick another one
                    self.assertIn("mixing up the comments", str(e))
                    continue
                have = [Counter(ln.raw for ln in x.lines if ln.kind != "blank") for x in (d, new)]
                self.assertEqual(*have, text)
                self.assertEqual([b.patterns for b in new.blocks()], [b.patterns for b in p.order(at)])
                # only the notes right above a host. get_note() leaves out a heading and what's on top of it by itself
                notes = [[[n for n in m.get_note(x, b) if n.startswith("note")] for b in blocks]
                         for x, blocks in ((new, new.blocks()), (d, p.order(at)))]
                self.assertEqual(*notes, text)


class JoinTests(unittest.TestCase):
    """join_group(), for hosts that were just added."""

    def joined(self, text: str, names: list[str], group: int, closed: bool = False) -> tuple[list[str], list[str]]:
        """Who had to stay outside, and the Host lines of the file afterwards."""
        d = doc(text)
        for name in names:
            m.add_host(d, name)
        out = m.join_group(d, names, group, closed)
        return out, [" ".join(b.patterns) for b in d.blocks()[1:]]

    def test_together_in_the_order_asked_for(self):
        out, hosts = self.joined(GROUPED, ["lost", "web5", "new1"], 1)  # add_host put web5 first, above web*
        self.assertEqual(out, [])
        self.assertEqual(hosts, ["jump", "web1", "web2", "nas", "lost", "web5", "new1", "web*", "*"])

    def test_same_place_as_one_alone(self):
        for group in (-1, 0, 1):
            _, hosts = self.joined(GROUPED, ["lost", "new1"], group)
            _, one = self.joined(GROUPED, ["lost"], group)
            self.assertEqual([h for h in hosts if h != "new1"], one, group)
            self.assertEqual(hosts.index("new1"), hosts.index("lost") + 1, group)

    def test_says_who_stays_outside(self):
        text = "Host *.lab\n  User l\n\n#### PROD ####\n\nHost web1\n"
        out, hosts = self.joined(text, ["a.lab", "b"], 0)
        self.assertEqual(out, ["a.lab"])
        self.assertEqual(hosts, ["a.lab", "*.lab", "web1", "b"])

    def test_stays_where_a_wildcard_of_the_group_needs_it(self):
        text = "#### PROD ####\n\nHost web1\n\nHost web*\n  User w\n\nHost db1\n"
        out, hosts = self.joined(text, ["web5", "new1"], 0)
        self.assertEqual(out, [])
        self.assertEqual(hosts, ["web1", "web5", "web*", "db1", "new1"])

    def test_below_the_end_of_a_group(self):
        text = "#### PROD ####\n\nHost web1\n\n#### end of PROD ####\n\nHost loose\n\n#### LAB ####\n\nHost nas\n"
        out, hosts = self.joined(text, ["a", "b"], 0, True)
        self.assertEqual(out, [])
        self.assertEqual(hosts, ["web1", "loose", "a", "b", "nas"])


class BetweenFilesTests(unittest.TestCase):
    def test_random_files(self):
        """Nothing gets lost or mixed up on the way from one file to another."""
        rng = random.Random(7)
        bits = ["Host a1\n  User x\n", "Host b1 b2\n", "# note\nHost c1\n  Port 1\n  #Port 2\n", "#### G1 ####\n",
                "# loose\n", "Host *\n  User y\n", "\n", "\n\n", "Match user q\n  Port 3\n", "# end of G1\n"]
        done = 0
        for _ in range(1500):
            a, b = (doc("".join(rng.choices(bits, k=rng.randint(1, 8))).replace("\n", eol))
                    for eol in rng.choices(["\n", "\r\n"], k=2))
            hosts = [x.index for x in a.blocks() if x.kind == "host"]
            if not hosts:
                continue
            here = m.MovePlan(a, set(rng.sample(hosts, rng.randint(1, len(hosts)))))
            there = m.MovePlan(b, set(), here.moving)
            at = rng.choice(there.places())
            try:
                left, got = here.leave(), there.take(at)
            except ValueError:
                continue
            done += 1

            def said(parts: Iterable[m.Part]) -> list[str]:
                """Each block with its comments. A loose one can join the host above it."""
                return [" ".join(ln.raw.strip() for ln in p.lines).split("# loose")[0].strip() for p in parts if p.block]

            went, new, old = said(here.moving), said(m.split_parts(m.Document(got))), said(m.split_parts(b))
            self.assertTrue(any(new[i:i + len(went)] == went and new[:i] + new[i + len(went):] == old
                                for i in range(1, len(new))), (went, new, old))
            self.assertEqual(Counter(x.raw.strip() for x in left + got if x.raw.strip()),
                             Counter(x.raw.strip() for x in a.lines + b.lines if x.raw.strip()))
        self.assertGreater(done, 1000)

    def test_only_host_leaves(self):
        here = plan("# mine\n\nHost a\n  Port 1\n", "a")
        self.assertEqual("".join(ln.raw for ln in here.leave()), "# mine\n")
        there = m.MovePlan(doc(""), set(), here.moving)
        self.assertEqual("".join(ln.raw for ln in there.take(0)), "Host a\n  Port 1\n")


class OrderTests(unittest.TestCase):
    def test_other_host_changes_nothing(self):
        self.assertEqual(changes(GROUPED, "web1", 4), ({}, []))

    def test_below_a_wildcard(self):
        self.assertEqual(changes(GROUPED, "web1", 6), ({"User www, was deploy": ["web1"]}, []))

    def test_moving_a_wildcard_names_every_host(self):
        found, _ = changes("Host a\n  User x\nHost b\n  User y\nHost *\n  User z\n", "*", 0)
        self.assertEqual(found, {"User z, was x": ["a"], "User z, was y": ["b"]})

    def test_names_nobody_wrote_down(self):
        found, _ = changes("Host *.lab\n  User x\nHost web*\n  User y\n", "web*", 0)
        self.assertEqual(found, {"User y, was x": ["other names that match both web* and *.lab"]})

    def test_names_nobody_wrote_down_past_a_third_wildcard(self):
        # the first name both match is one a?b has already. ab and axxb aren't
        said = {"User u2, was u1": ["other names that match both a* and *b"]}
        for third in ("a?b", "ab", "a??*b"):
            found, _ = changes(f"Host {third}\n  User u0\nHost a*\n  User u1\nHost *b\n  User u2\n", "a*", 2)
            self.assertEqual(found, said, third)
        found, _ = changes("Host a?b\n  User u1\nHost a*\n  User u1\nHost *b\n  User u2\n", "a*", 2)
        self.assertEqual(found, said)

    def test_very_long_wildcards(self):
        a, b = "x*" * 300, "*x" * 300
        name = m._common_name(a, b)
        self.assertTrue(fnmatch.fnmatchcase(name, a) and fnmatch.fnmatchcase(name, b))
        self.assertIsNone(m._common_name("a" * 1200 + "*b", "a" * 1200 + "*c"))

    def test_order_of_keys(self):
        found, _ = changes("Host a\n  IdentityFile x\nHost *\n  IdentityFile y\n", "a", 1)
        self.assertEqual(found, {"Private keys y, x, was x, y": ["a"]})
        self.assertEqual(changes("Host a\n  SendEnv x\nHost *\n  SendEnv y\n", "a", 1), ({}, []))

    def test_jump_against_proxy_command(self):
        found, _ = changes("Host a\n  ProxyJump j\nHost *\n  ProxyCommand nc x\n", "a", 1)
        self.assertEqual(found, {"Proxy command nc x, was Jump through j": ["a"]})

    def test_match_is_a_maybe(self):
        found, maybe = changes("Host a\n  User x\nMatch host b\n  User y\n", "a", 1)
        self.assertEqual((found, len(maybe)), ({}, 1))
        self.assertIn("also sets User", maybe[0])
        self.assertEqual(changes("Host a\n  User x\nMatch host b\n  Port 2\n", "a", 1), ({}, []))

    def test_what_a_match_looks_at(self):
        for setting, header, label in (("HostName 10.0.0.1", "host 10.*", "Address"), ("Tag work", "tagged work", "Tag"),
                                       ("User git", "user git", "User"), ("Port 2", 'exec "test %p"', "Port")):
            found, maybe = changes(f"Host a\n  {setting}\nMatch {header}\n  Compression yes\n", "a", 1)
            self.assertEqual(found, {})
            self.assertEqual(len(maybe), 1, header)
            self.assertIn(f"looks at {label}", maybe[0])
        self.assertEqual(changes("Host a\n  HostName x\nMatch originalhost a\n  Port 2\n", "a", 1), ({}, []))

    def test_names_on_a_match_are_no_criteria(self):
        for header in ("originalhost host1", "originalhost user", "!localuser host", "final originalhost tagged"):
            self.assertEqual(changes(f"Host a\n  HostName x\n  User u\nMatch {header}\n  Port 2\n", "a", 1), ({}, []), header)
        self.assertEqual(len(changes("Host a\n  HostName x\nMatch final host=h1\n  Port 2\n", "a", 1)[1]), 1)

    def test_behind_an_include_only_what_applies(self):
        inc = doc("User top\nHost a b\n  Port 1\nHost !a *\n  Port 2\n  Compression yes\nMatch all\n  Port 3\nHost b\n")
        main = doc("Host a\n  Include x x\nHost b\n  Include x\nHost *\n  Port 9\n")
        first, second = (ln for ln in main.lines if ln.key == "include")
        check = m.OrderCheck(main, [m.Source("x", inc, False, first), m.Source("x", inc, False, first),
                                    m.Source("x", inc, False, second)])
        for name, gets in (("a", {"user": ["top"], "port": ["1"]}), ("c", {"port": ["9"]}),
                           ("b", {"user": ["top"], "port": ["1"], "compression": ["yes"]})):
            wins = check.wins(check.reach.blocks(name), name)
            self.assertEqual({k: [ln.value for ln in v] for k, v in wins.items()}, gets, name)

    def test_words_of_a_match(self):
        line = doc("Match Final !Host=Web1,DB* user git OriginalHost Web2 exec \"test -f x\" all\n").lines[0]
        self.assertEqual(m.match_words(line), {"final", "host", "user", "originalhost", "exec", "all"})
        # the names keep their case, with = or without
        self.assertEqual(m.match_names(line, ("host", "originalhost")), [["Web1", "DB*"], ["Web2"]])
        self.assertEqual(m.match_names(line, ("originalhost",)), [["Web2"]])
        self.assertEqual(m.match_names(doc("Match host\n").lines[0], ("host",)), [[""]])
        self.assertEqual(m.match_asks(line), m.match_asks(doc("Match exec x host y user z\n").lines[0]))
        self.assertEqual(m.match_asks(doc("Match all\n").lines[0]), [])

    def test_taking_out_of_sendenv(self):
        found, _ = changes("Host a\n  SendEnv -LC_*\nHost *\n  SendEnv LANG LC_*\n", "a", 1)
        self.assertEqual(list(found.values()), [["a"]])

    def test_spelling_is_no_change(self):
        self.assertEqual(changes("Host a\n  ConnectTimeout 60\nHost *\n  ConnectTimeout 1m\n", "a", 1), ({}, []))
        self.assertEqual(changes("Host a\n  LogLevel ERROR\nHost *\n  loglevel ERROR\n", "a", 1), ({}, []))
        self.assertEqual(m.share_value(m.parse_line("ServerAliveInterval 1m")), m.share_value(m.parse_line("ServerAliveInterval 60")))

    def test_hosts_in_included_files(self):
        text = "Host db*\n  User x\nHost *\n  User y\n"
        source = m.Source("inc", doc("Host db1\n  HostName h\n"), True)
        found, _ = changes(text, "*", 0, [source])
        self.assertIn("db1", found["User y, was x"])


class ScreenTests(BulkCase):
    def titles(self, t: Tui) -> list[str]:
        """The group titles on screen."""
        t.redraw()
        return [ln.strip() for ln in t.lines() if ln.strip() in ("PROD", "LAB", "work", "No group", "Shared settings")]

    def test_move_with_arrows_and_undo(self):
        t = self.marked("jm", GROUPED)
        t.wait_for("changes nothing")
        t.send("j\r", "Moved web1. u puts it back")
        self.assertIn("> web1", t.redraw())
        t.send("u", "Undid: moving web1")
        self.assertIn("> web1", t.redraw())
        t.send("\x12", "Redid: moving web1")
        self.assertIn("> web1", t.redraw())
        self.assertEqual(self.saved(t), moved(GROUPED, "web1", 3))

    def test_esc_changes_nothing(self):
        t = self.marked("jmjj", GROUPED)
        self.back(t, "q quit")
        self.assertNotIn("unsaved", t.redraw())

    def test_asks_when_it_matters(self):
        t = self.marked("jmjjjj\r", GROUPED)
        t.wait_for("web1: User www, was deploy")
        t.send("n", "Up/Down move")
        t.send("\ry", "Moved web1")
        self.assertIn("unsaved", t.redraw())

    def test_marked_ones_move_together(self):
        t = self.marked("j j m", GROUPED)
        t.wait_for("the marked hosts together")
        t.send("g", "Move to a group")
        t.send("\r\r", "Moved 2 hosts")
        self.assertIn("2 marked", t.redraw())
        t.send("u", "Undid: moving 2 hosts")
        self.assertNotIn("unsaved", t.redraw())

    def test_new_group_then_rename(self):
        t = self.marked("jmg", GROUPED)
        t.wait_for("New group...")
        t.send("jjj\r", "Enter accept")
        t.send("work\r\r", "Moved web1 to work")
        self.assertEqual(self.titles(t), ["PROD", "LAB", "work", "Shared settings"])
        t.send("mr", "Rename the group work")
        t.send("\x15prod\r", "already a group")
        t.send("\x15office\r", "Renamed the group work to office")
        self.back(t, "q quit")
        self.assertIn("\n\n#### office ####\n\n# billing", self.saved(t))

    def test_new_host_joins_the_group(self):
        t = self.marked("ja", GROUPED)
        t.wait_for("New host in PROD")
        t.send("web9x\r", "Address")
        self.back(t, "q quit")
        self.assertEqual(self.saved(t), GROUPED.replace("#### LAB", "Host web9x\n\n#### LAB"))

    def test_new_host_stays_below_the_end_of_a_group(self):
        text = GROUPED.replace("#### LAB", "#### end of PROD ####\n\nHost loose\n  Port 5\n\n#### LAB")
        t = self.start(text)
        self.pick(t, "loose", "a")
        t.wait_for("New host: alias")  # it's in no group
        t.send("loose2\r", "Address")
        self.back(t, "q quit")
        self.assertEqual(self.saved(t), text.replace("#### LAB", "Host loose2\n\n#### LAB"))

    def test_new_host_above_all_groups(self):
        text = GROUPED.replace("#### LAB", "#### end of PROD ####\n\nHost loose\n  Port 5\n\n#### LAB")
        t = self.marked("a", text)  # on jump
        t.wait_for("New host: alias")
        t.send("jump2\r", "Address")
        self.back(t, "q quit")
        self.assertEqual(self.saved(t), text.replace("#### PROD", "Host jump2\n\n#### PROD"))

    def test_new_host_that_cant_join_the_group(self):
        text = "#### PROD ####\nHost web1\n\nHost w*\n  User u\n\n#### LAB ####\nHost nas\n"
        t = self.start(text)
        self.pick(t, "nas", "a")
        t.wait_for("New host in LAB")
        t.send("w9\r", "Address")
        t.wait_for("w9 isn't in LAB: a wildcard or Match above that group could override its settings.")
        self.back(t, "q quit")
        self.assertEqual(self.saved(t), text.replace("Host w*", "Host w9\n\nHost w*"))

    def test_filter(self):
        t = self.marked("/group:prod\t", GROUPED)
        t.wait_for("Esc show all")
        text = t.redraw()
        self.assertIn("web2", text)
        self.assertNotIn("nas", text)

    def test_tab_goes_from_group_to_group(self):
        t = self.marked("\t", GROUPED)
        t.wait_for("> web1")
        t.send("\t", "> nas")

    def test_read_only(self):
        inc = write(os.path.join(self.ssh_dir, "inc"), "Host far\n", 0o400)
        t = self.marked("jm", f"Include {inc}\n\nHost a\n\nHost *\n")
        t.wait_for("read-only here")

    def test_without_headings_nothing_shows(self):
        t = self.marked("/")
        t.wait_for("via:bastion")
        self.assertNotIn("group:", t.redraw())

    def test_small_screen(self):
        t = self.start(GROUPED)
        t.resize(10, 60)
        t.send("jmjjjj")
        self.assertIn("> web1", t.redraw())
        t.send("\r", "web1: User www, was deploy")


if __name__ == "__main__":
    unittest.main()
