from __future__ import annotations

import dataclasses
import os
import random
import subprocess
import tempfile
import unittest
from typing import Any, Callable, Iterable

from helpers import Tui, doc, load, since, write
from test_edit import EditCase

m = load()


class CopyTests(unittest.TestCase):
    def copy(self, text: str, alias: str = "a", new: str = "b") -> str:
        """The file after copying a host."""
        d = doc(text)
        m.copy_host(d, next(b for b in d.blocks() if alias in b.patterns), new)
        return d.to_bytes().decode()

    def test_commented_out_options_stay_with_the_original(self):
        old = "Host a\n    Port 1\n#   User old\n#   Port 9\n"
        new = "\nHost b\n    Port 1\n"
        self.assertEqual(self.copy(old), old + new)
        self.assertEqual(self.copy(old[:-1]), old + new)
        self.assertEqual(self.copy(old + "\nHost c\n"), old + new + "\nHost c\n")
        self.assertEqual(self.copy(old + "\n# loose\n"), old + new + "\n# loose\n")

    def test_next_hosts_comment_stays_with_it(self):
        self.assertEqual(self.copy("Host a\n  Port 1\n# c\nHost c\n"),
                         "Host a\n  Port 1\n\nHost b\n  Port 1\n\n# c\nHost c\n")

    def test_goes_above_an_earlier_match(self):
        old = "# git\nMatch user git\n  Port 9\n\nHost a\n  Port 1\n"
        self.assertEqual(self.copy(old), "Host b\n  Port 1\n\n" + old)


class LineTests(unittest.TestCase):
    def test_lone_cr_at_the_end(self):
        d = doc("Host a\r\n  Port 1\r")
        m.set_values(d, d.blocks()[1], "user", ["x"])
        self.assertEqual([ln.key for ln in m.Document.from_bytes(d.to_bytes()).lines], ["host", "port", "user"])

    def test_replacement_is_verbatim(self):
        d = doc('Host a\n  IdentityFile k\n  IdentityFile "my key" # x\n')
        m.replace_value(d, d.blocks()[1], "identityfile", 1, '"my key2"')
        self.assertEqual(d.to_bytes(), b'Host a\n  IdentityFile k\n  IdentityFile "my key2" # x\n')

    def test_comment_isnt_glued_to_a_first_value(self):
        # ssh takes both of these with nothing but a comment
        d = doc("Host # c\n  UserKnownHostsFile # c\n")
        m.set_values(d, d.blocks()[1], "userknownhostsfile", ["/k"])
        m.set_patterns(d, d.blocks()[1], ["a"])
        self.assertEqual(d.to_bytes(), b"Host a # c\n  UserKnownHostsFile /k # c\n")

    def test_removing_the_last_option_keeps_its_comment_off_the_next_host(self):
        old = "Host a\n# mine\n  Port 1\n# about b\nHost b\n"
        for remove in (lambda d, b: m.set_values(d, b, "port", []), lambda d, b: m.drop_line(d, b.options[0])):
            for text in (old, old.replace("Host a\n", "").replace("  ", "")):
                d = doc(text)
                b = next(b for b in d.blocks() if b.options)
                remove(d, b)
                self.assertEqual(d.to_bytes().decode(), text.replace("Port 1", "").replace("  ", ""))
                m.delete_block(d, d.blocks()[-1])
                self.assertIn(b"# mine\n", d.to_bytes())

    def test_replacing_the_last_option_adds_no_blank_line(self):
        d = doc("Host a\n# mine\n  IdentityFile /1\nHost b\n")
        m.set_values(d, d.blocks()[1], "identityfile", ["/2"])
        self.assertEqual(d.to_bytes(), b"Host a\n# mine\n  IdentityFile /2\nHost b\n")

    def test_one_line_per_value_ends_up_in_the_order_asked(self):
        # ssh tries keys in file order, so the order is the caller's to choose
        text = "Host a\n  IdentityFile ~/.ssh/one # old\n  User x\n  IdentityFile  ~/.ssh/two\n"
        one, user, two = text.splitlines(True)[1:]
        for values, want in (
                (["~/.ssh/two", "~/.ssh/one"], user + two + one),
                (["~/.ssh/new", "~/.ssh/two"], "  IdentityFile ~/.ssh/new\n" + user + two),
                (["~/.ssh/new", "~/.ssh/one", "~/.ssh/two"], "  IdentityFile ~/.ssh/new\n" + one + user + two),
                (["~/.ssh/one", "~/.ssh/new", "~/.ssh/two"], one + user + "  IdentityFile ~/.ssh/new\n" + two),
                (["~/.ssh/one", "~/.ssh/new"], one + user + "  IdentityFile ~/.ssh/new\n"),
                (["~/.ssh/two", "~/.ssh/new", "~/.ssh/one"], user + two + "  IdentityFile ~/.ssh/new\n" + one)):
            with self.subTest(values):
                d = doc(text)
                m.set_values(d, d.blocks()[1], "IdentityFile", values)
                self.assertEqual(m.get_values(d.blocks()[1], "IdentityFile"), values)
                self.assertEqual(d.to_bytes().decode(), "Host a\n" + want)

    def test_a_moved_line_gets_a_line_ending(self):
        d = doc("Host a\r\n  SendEnv A\r\n  SendEnv B")
        m.set_values(d, d.blocks()[1], "SendEnv", ["B", "A"])
        self.assertEqual(d.to_bytes(), b"Host a\r\n  SendEnv B\r\n  SendEnv A\r\n")

    def test_the_same_value_twice(self):
        d = doc("Host a\n  SendEnv A\n  SendEnv B # b\n  SendEnv A # again\n")
        m.set_values(d, d.blocks()[1], "SendEnv", ["B", "A", "A"])
        self.assertEqual(d.to_bytes().decode(), "Host a\n  SendEnv B # b\n  SendEnv A # again\n  SendEnv A\n")

    def test_odd_names_already_there_dont_block_a_rename(self):
        d = doc("Host web git@x\n")
        m.set_patterns(d, d.blocks()[1], ["git@x"])
        self.assertEqual(d.to_bytes(), b"Host git@x\n")


class ProxyTests(unittest.TestCase):
    """ssh takes ProxyJump or ProxyCommand, whichever it sees first."""

    def test_shadow(self):
        d = doc("Host a\n  ProxyCommand x\n  ProxyJump j\nHost b\n  ProxyJump j\n  ProxyCommand x\n"
                "Host c\n  ProxyCommand x\nHost *\n  ProxyJump k\n")
        _, a, b, c, rest = d.blocks()
        self.assertIs(m.find_shadow(d, a, "proxyjump", "a"), a.options[0])
        self.assertIsNone(m.find_shadow(d, a, "proxycommand", "a"))
        self.assertIsNone(m.find_shadow(d, b, "proxyjump", "b"))
        self.assertIs(m.find_shadow(d, b, "proxycommand", "b"), b.options[0])
        self.assertIs(m.find_shadow(d, c, "proxyjump", "c"), c.options[0])  # one added now would go below
        self.assertIs(m.find_shadow(d, rest, "proxyjump", "c"), c.options[0])

    def test_inherited(self):
        d = doc("Host a\n  ProxyCommand x\nHost b\n  User x\nHost *\n  ProxyJump k\n")
        self.assertEqual(m.inherited(d, d.blocks()[1], "proxyjump", "a"), ([], ""))
        self.assertEqual(m.inherited(d, d.blocks()[2], "proxyjump", "b"), (["k"], "Defaults"))


class AddOptionTests(EditCase):
    def add_other(self, t: Tui, name: str, value: str, expect: str = "") -> None:
        """Set an option that has no row. expect is what it says when it asks for the value."""
        self.pick(t, "Add an option")
        self.type(t, name)
        t.wait_for(expect)
        self.type(t, value)
        t.wait_for(value.partition(" #")[0])  # the row leaves a comment out

    @since(8, 6)
    def test_edits_the_line_that_counts(self):
        t = self.edit("a", "Host a\n  Ciphers aes128-ctr # live\n  Ciphers aes192-ctr\n")
        self.add_other(t, "ciphers", "aes256-ctr", "line 2 already sets Ciphers aes128-ctr")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  Ciphers aes256-ctr # live\n  Ciphers aes192-ctr\n")

    def test_options_that_add_up_get_a_line(self):
        t = self.edit("a", "Host a\n  CertificateFile /1\n")
        self.add_other(t, "CertificateFile", "/2")
        self.save(t)
        self.assertEqual(self.text(), "Host a\n  CertificateFile /1\n  CertificateFile /2\n")

    def without_keychain(self) -> None:
        """Make ssh turn down UseKeychain, as any but Apple's does."""
        ssh = os.path.join(self.bin, "ssh.sh")
        with open(ssh) as f:
            script = f.read()
        write(ssh, 'case "$*" in *UseKeychain=*) echo "Bad configuration option: usekeychain" >&2; exit 255;; esac\n'
              + script)

    def test_hidden_option_is_written_as_is(self):
        self.without_keychain()
        t = self.edit("a", "IgnoreUnknown UseKeychain\nHost a\n  Port 1\n")
        self.add_other(t, "UseKeychain", "yes # mac only")
        self.save(t)
        self.assertEqual(self.text(), "IgnoreUnknown UseKeychain\nHost a\n  Port 1\n  UseKeychain yes # mac only\n")

    def test_hidden_option_keeps_one_value(self):
        self.without_keychain()
        t = self.edit("a", "IgnoreUnknown UseKeychain\nHost a\n  UseKeychain yes\n")
        self.add_other(t, "UseKeychain", "no")
        self.save(t)
        self.assertEqual(self.text(), "IgnoreUnknown UseKeychain\nHost a\n  UseKeychain no\n")


VALUES = {
    "HostName": ["h.example.com", "10.0.0.5", "::1"],
    "User": ["bob", "al#ice", "x"],
    "Port": ["1", "22", "2222"],
    "Compression": ["yes", "no"],
    "LogLevel": ["DEBUG", "INFO", "QUIET"],
    "IdentityFile": ["/k1", "/my key", "/k3", "/k#4"],
    "CertificateFile": ["/c1", "/c2", "/c3"],
    "LocalForward": ["8080 localhost:80", "8081 [::1]:81", "127.0.0.1:82 h:82"],
    "SendEnv": ["LANG", "LC_* FOO", "BAR"],
    "SetEnv": ["A=1", "B=x y", "C=#3"],
    "ProxyCommand": ['nc "%h" %p # not a comment', "none", "sh -c 'x = y'"],
    "ProxyJump": ["j1", "u@j2:22,j3", "none"],
    "UserKnownHostsFile": ["/h1", "/my hosts"],
}
IN_G = {"hostname", "user", "port", "compression", "loglevel", "identityfile", "certificatefile", "proxyjump",
        "proxycommand"}


class Fuzz:
    """One random config, one random edit, then compare."""

    def __init__(self, seed: int, include: str) -> None:
        """Everything random comes from seed. include is a file for the config to include."""
        self.rng = random.Random(seed)
        self.include = include

    def some(self, *choices: Any) -> Any:
        """One of these."""
        return self.rng.choice(choices)

    def option(self) -> str:
        """A line with an option, in all kinds of spelling."""
        name = self.rng.choice(list(VALUES))
        value = self.rng.choice(VALUES[name])
        if name == "UserKnownHostsFile" and self.some(0, 0, 1):
            return name + " # none yet"  # ssh takes it
        if name in ("IdentityFile", "SetEnv", "UserKnownHostsFile") or (name in ("User", "Port", "HostName") and self.some(0, 0, 1)):
            value = f'"{value}"'
        trail = self.some("", "", "", " ", " # note", "\t# caf\udce9 \"")
        return self.some(name, name, name.lower(), name.upper()) + self.some(" ", " ", "=", " = ", "\t") + value + trail

    def config(self) -> bytes:
        """A whole file, as messy as people write them."""
        rng, lines, names = self.rng, [], ["a", "bb", "c1", "d"]
        rng.shuffle(names)

        def body(most: int) -> None:
            indent = self.some("", "  ", "    ", "\t")
            for _ in range(rng.randrange(most)):
                kind = rng.random()
                if kind < .7:
                    lines.append(indent + self.option())
                elif kind < .8:
                    lines.append(indent + "# in\udcff " + self.option())
                elif kind < .87:
                    lines.append("#" + self.option())
                elif kind < .93:
                    lines.append(self.some("", "  "))
                else:
                    lines.append(f'{indent}Include "{self.include}"')

        body(3)
        for name in names[:rng.randrange(1, 5)]:
            lines.extend([""] * self.some(0, 1, 1, 2))
            if self.some(0, 0, 1):
                lines.append(self.some("# own", "#Port 9", "# loose\n", "# own\n#Port 9\n#\n#two  words ",
                                       "#### X\n# own", "# old\n#Host old\n#  Port 9\n# own", "#--\n# box\n#--"))
            if self.some(0, 0, 0, 1):
                lines.append(self.some("Match all", "Match user nobody", "match originalhost=c1", "Match host a,bb # x"))
                body(3)
                lines.extend([""] * self.some(0, 1))
            host = self.some(name, name, f'"{name}"', f"{name} {name}.x", f"{name} *.y !z", f"{name}*", f"{name} n*", f"{name} # x", "# x")
            lines.append(self.some("Host ", "Host ", "host=", "  Host\t") + host)
            below = self.some(0, 0, 1)
            if below:
                lines.append(self.some("#Port 9\n  # below", "# below\n  # it", "  # below\n#Port 9", "  # below"))
            body(self.some(1, 1, 6) if below else 6)
        if self.some(0, 1):
            lines.extend(["", "Host *"])
            body(4)
        eol = self.some("\n", "\n", "\r\n")
        text = "\n".join(lines).replace("\n", eol)
        if self.some(0, 0, 0, 1):
            text = "".join(ln.rstrip("\r\n") + self.some("\n", "\r\n") for ln in text.splitlines(True))
        text += self.some(eol, eol, eol + eol, "", "\r")
        return text.encode("utf-8", "surrogateescape")

    def edit(self, d: m.Document, block: m.Block) -> tuple[str, set[m.Line], str | None, dict[str, Any]]:
        """Do something to d. Returns what, the lines it may touch, and what ssh should say for which alias."""
        rng = self.rng
        alias = next((p for p in block.patterns if m.is_concrete(p)), None)
        ops = ["add", "set", "set", "delete"] + ["copy", "copy"] * bool(alias)
        ops += ["patterns", "note", "note", "note"] * (block.kind == "host")
        ops += ["replace", "drop"] * bool(block.options)
        op = rng.choice(ops)
        if op == "add":
            m.add_host(d, "new")
            return op, set(), "new", {}
        if op == "copy":
            want = {k: m.get_values(block, k) for k in IN_G}
            self.note = m.get_note(d, block)
            m.copy_host(d, block, "new")
            return op, set(), "new", want
        if op == "delete":
            gone = set(m.delete_lines(d, block))
            m.delete_block(d, block)
            return op, gone, None, {}
        if op == "patterns":
            new = [p for p in block.patterns if self.some(0, 1)] + ["new", "#x", "*.q"]
            m.set_patterns(d, block, new)
            return op, {block.header}, "new", {}
        if op == "note":
            self.note = m.get_note(d, block)
            words = " ".join(self.note).split()
            at = rng.randrange(len(words) + 1)
            new = self.some([], ["new"], words[:at], words[at:], words[:at] + ["caf\udce9"] + words[at:],
                            ["Port", "9"] + ["long"] * 40 + ["Port", "9"], words + ["Port", "9"] * 30)
            while new != words and new[:1] == ["#"]:  # gets dropped, they typed the mark too
                new = new[1:]
            touched = set(m.note_lines(d, block))
            try:
                m.set_note(d, block, " ".join(new))
            except ValueError:
                assert d.lines == self.before, "refused but changed"
                return op, set(), None, {}
            now = " ".join(m.get_note(d, d.blocks()[block.index])).split()
            # without one, a comment in the next best place gets its turn
            assert now == new or not new, (now, new)
            return op, touched, None, {}
        if op == "set":
            name = rng.choice(list(VALUES))
            field = m.FIELD.get(name.lower())
            old = m.get_values(block, name)
            keep = [v for v in old if self.some(0, 1, 1)]
            many = not field or field.repeat
            new = [v for v in rng.sample(VALUES[name], rng.randrange(3)) if v not in old]
            values = keep + new if many else new[:1]
            if many and self.some(0, 1):
                rng.shuffle(values)  # the order is the caller's
            m.set_values(d, block, name, values)
            return op, {ln for ln in block.options if ln.key == name.lower()}, alias, {name.lower(): values}
        line = rng.choice([ln for ln in block.options if ln.key != "include"] or [None])
        if line is None:
            return "nothing", set(), None, {}
        if op == "drop":
            m.drop_line(d, line)
            return op, {line}, None, {}
        same = [ln for ln in block.options if ln.key == line.key]
        name = next(n for n in VALUES if n.lower() == line.key)
        value = rng.choice(VALUES[name])
        text = m.quote_arg(value) if name in ("IdentityFile", "SetEnv", "UserKnownHostsFile") else value
        m.replace_value(d, block, name, same.index(line), text)
        at = next(i for i, ln in enumerate(self.before) if ln is line)
        after = d.lines[at]
        if after.kind == "comment":  # some ssh take a comment behind a none for part of it, so that went on a line of its own
            assert text == "none" and after.raw.strip() == line.trail.strip(), (line, after)
            line, after = dataclasses.replace(line, trail=""), d.lines[at + 1]
        if not line.value:
            assert after.trail == " " + line.trail, (line, after)
            line = dataclasses.replace(line, trail=after.trail)
        assert (after.indent, after.keyword, after.sep.strip(" \t"), after.value, after.trail, after.eol) == \
            (line.indent, line.keyword, line.sep.strip(" \t"), text, line.trail, line.eol), (line, after)
        return op, {self.before[at]}, None, {}

    @staticmethod
    def owned(d: m.Document, skip: set[m.Line]) -> list[list[str]]:
        """Every block's lines, minus some, without their line endings."""
        return [[ln.raw.rstrip("\r\n") for ln in d.lines[b.first:b.end] if ln not in skip] for b in d.blocks()]

    def run(self) -> None:
        """Make a file, do one edit and check that nothing else changed."""
        self.data, self.out = data, _ = self.config(), b""
        d = m.Document.from_bytes(data)
        assert d.to_bytes() == data
        self.before = before = list(d.lines)
        block = self.rng.choice(d.blocks()[1:])
        owned = self.owned(d, set())
        notes = [m.get_note(d, b) for b in d.blocks()]
        after_block = [ln.raw for ln in before[block.end:]]
        self.op, touched, alias, want = op, touched, alias, want = self.edit(d, block)
        self.out = out = d.to_bytes()

        # reading it back has to give what we have in memory
        again = m.Document.from_bytes(out)
        assert again.to_bytes() == out
        assert [ln.raw for ln in again.lines] == [ln.raw for ln in d.lines], "lines ran together"
        assert [(b.kind, b.patterns, len(b.options)) for b in again.blocks()] == \
            [(b.kind, b.patterns, len(b.options)) for b in d.blocks()]

        # nobody else's bytes move. only a last line without \n may get one
        old = [ln.raw for ln in before if ln not in touched]
        known = {id(ln) for ln in before if ln not in touched}
        kept = [ln.raw for ln in d.lines if id(ln) in known]
        if kept != old:
            assert not before[-1].raw.endswith("\n") and kept == old[:-1], "other lines changed"
            assert any(ln.raw.rstrip("\r\n") == old[-1].rstrip("\r") and ln.raw.endswith("\n") for ln in d.lines), "last line lost"

        # everyone else keeps their note
        for n, b in enumerate(d.blocks()):
            if op == "delete" and n >= block.index:
                n += 1
            elif op in ("add", "copy"):
                i = next(x.index for x in d.blocks() if "new" in x.patterns)
                if n == i:
                    assert m.get_note(d, b) == (self.note if op == "copy" else []), "copy's note"
                    continue
                n -= n > i
            if n != block.index or op in ("add", "copy"):
                assert m.get_note(d, b) == notes[n], ("note moved", b.patterns)

        # comments still belong to the same blocks
        now = self.owned(d, set())
        if op in ("add", "copy"):
            i = next(b.index for b in d.blocks() if "new" in b.patterns)
            copy = now.pop(i)
            assert now == owned, "comments changed owner"
            if op == "copy":
                assert copy[-(block.end - block.start):][1:] == [ln.raw.rstrip("\r\n") for ln in before[block.start + 1:block.end]]
                tail = [ln.raw for ln in d.lines[d.blocks()[block.index].end:]] if i > block.index else after_block
                run = after_block[:next((n for n, r in enumerate(after_block) if r[0] != "#"), 99)]
                nxt = d.blocks()[i + 1:]
                if not (nxt and nxt[0].first < nxt[0].start and i > block.index):
                    assert [r.strip() for r in tail[:len(run)]] == [r.strip() for r in run], "comment stolen"
        else:
            others = [o for n, o in enumerate(owned) if n != block.index]
            if op == "delete" and block.index < len(now):  # its heading is the next one's now
                kept = [ln.raw.rstrip("\r\n") for ln in before[block.first:block.start] if ln not in touched]
                if kept and now[block.index][:len(kept)] == kept:
                    del now[block.index][:len(kept)]
            assert others == [o for n, o in enumerate(now) if op == "delete" or n != block.index]

        if op == "patterns":
            assert again.blocks()[block.index].patterns[-3:] == ["new", "#x", "*.q"]
        if op == "set":
            for key, values in want.items():
                assert again.blocks()[block.index] and m.get_values(again.blocks()[block.index], key) == values, \
                    (key, values, m.get_values(again.blocks()[block.index], key))
        self.check = d, block, alias, want

    def ask_ssh(self, path: str) -> None:
        """Check the edit from run() with ssh. path is a file to use for that."""
        def ask(data: bytes, alias: str) -> list[str]:
            write(path, data)
            r = subprocess.run(["ssh", "-G", "-F", path, "--", alias], stdin=subprocess.DEVNULL,
                               capture_output=True)
            assert r.returncode == 0, r.stderr.decode()
            # the ssh in macOS 15 has no name for yes
            return r.stdout.replace(b"\ncompression UNKNOWN\n", b"\ncompression yes\n").decode("utf-8", "surrogateescape").splitlines()

        d, block, alias, want = self.check
        # hosts we didn't touch get what they always got
        for other in ("a", "c1", "zz") + (("new",) if self.op == "add" else ()):
            hit = block.kind == "match" or m.host_matches(block.patterns, other)
            if self.op in ("add", "copy") or not hit:
                assert ask(self.data, other) == ask(self.out, other), f"{other} changed"
        self.markers(ask)
        if not want or not alias:
            return
        got = ask(self.out, alias)
        block = next(b for b in d.blocks() if alias in b.patterns)
        above = d.blocks()[:block.index]
        if self.op == "copy":
            above = above[:1]  # nothing else up there may beat it
        # can't follow these without being ssh
        murky = any(b.kind == "match" or any(ln.key == "include" for ln in b.options) for b in above + [block])
        beaten = {ln.key for b in above if m.applies(b, alias) for ln in b.options}
        for key, values in want.items():
            said = ["QUIET" if v == "SILENT" else v for v in (ln.split(" ", 1)[1] for ln in got if ln.startswith(key + " "))]
            if key in m.RIVAL:
                said = said or ["none"]  # -G leaves that out
            if key not in IN_G or not values:
                continue
            if m.adds_up(key):
                assert set(values) <= set(said), (key, values, said)
            elif not murky and key not in beaten and m.RIVAL.get(key) not in beaten | {ln.key for ln in block.options}:
                assert said == values[:1], (key, values, said)

    def markers(self, ask: Callable[[bytes, str], list[str]]) -> None:
        """What the form says about where a value comes from, against what ssh does."""
        d = self.check[0]
        if any(b.kind == "match" or any(ln.key == "include" for ln in b.options) for b in d.blocks()):
            return  # not taken into account
        for alias in ("a", "bb"):
            got = ask(self.out, alias)
            for key in IN_G - {"identityfile", "certificatefile"}:
                said = [ln.split(" ", 1)[1] for ln in got if ln.startswith(key + " ")] or ["none"]
                said = ["QUIET" if v == "SILENT" else v for v in said]  # its two names for that
                for b in d.blocks():
                    if not m.applies(b, alias):
                        continue
                    own = m.get_values(b, key)
                    other = m.inherited(d, b, key, alias)[0]
                    if own:
                        winner = m.find_shadow(d, b, key, alias)
                        if winner:
                            own = [m._decode(winner, m._rules(key)[0]) if winner.key == key else "none"]
                        assert said == own[:1], (alias, key, own, said)
                    elif not own and other:
                        assert said == other[:1], (alias, key, other, said)


def fuzz(seeds: Iterable[int], ssh_every: int) -> dict[str, int]:
    """One Fuzz per seed, asking ssh for every ssh_every-th. Returns how often each edit came up."""
    ops = {}
    with tempfile.TemporaryDirectory() as tmp:
        include = write(os.path.join(tmp, "inc luded"), "Port 77\nHost c1\n  User included\n")
        for seed in seeds:
            f = Fuzz(seed, include)
            try:
                f.run()
                if seed % ssh_every == 0:
                    f.ask_ssh(os.path.join(tmp, "config"))
            except Exception as e:
                raise AssertionError(f"seed {seed}, {getattr(f, 'op', '?')}: {e!r}\n{f.data!r}\n"
                                     f"{f.out!r}") from e
            ops[f.op] = ops.get(f.op, 0) + 1
    return ops


class IndentedTests(unittest.TestCase):
    """Files where even the Host lines are indented."""
    TEXT = "  # the database\n  Host db1\n    Port 1\n\n  # billing, ask Sam\n  Host web1\n    Port 2\n"

    def test_note_is_the_host_belows(self):
        d = doc(self.TEXT)
        self.assertEqual([m.get_note(d, b) for b in d.blocks()[1:]], [["the database"], ["billing, ask Sam"]])

    def test_delete_takes_its_own(self):
        d = doc(self.TEXT)
        m.delete_block(d, d.blocks()[1])
        self.assertEqual(d.to_bytes().decode().strip("\n"), self.TEXT[self.TEXT.index("  # billing"):].strip("\n"))

    def test_move_leaves_the_others(self):
        d = doc(self.TEXT)
        d.lines[:] = m.MovePlan(d, {1}).take(1)
        self.assertEqual([m.get_note(d, b) for b in d.blocks()[1:]], [["billing, ask Sam"], ["the database"]])

    def test_switched_off_settings_stay_inside(self):
        for text in ("  Host a\n  # Port 1\n\n  Host b\n", "Host a\n  Port 1\n\n  # Port 2\nHost b\n"):
            d = doc(text)
            self.assertIn("# Port", "".join(ln.raw for ln in d.lines[d.blocks()[1].start:d.blocks()[1].end]))

    def test_loose_comments_stay_loose(self):
        d = doc("  Host a\n    Port 1\n  Host b\n\n  # loose\n")
        m.delete_block(d, d.blocks()[2])
        a = d.blocks()[1]
        self.assertNotIn("loose", "".join(ln.raw for ln in d.lines[a.first:a.end]))

    def test_unset_below_mixed_comments(self):
        d = doc("  Host a\n  # mine\n    Port 1\n# his\n  Host b\n")
        m.set_values(d, d.blocks()[1], "port", [])
        self.assertEqual(m.get_note(d, d.blocks()[2]), ["his"])

    def test_new_note_and_copy_line_up(self):
        d = doc("  Host a\n    Port 1\n")
        m.set_note(d, d.blocks()[1], "ask Sam")
        m.copy_host(d, d.blocks()[1], "b")
        self.assertEqual(d.to_bytes().decode(), "  # ask Sam\n  Host a\n    Port 1\n\n  # ask Sam\n  Host b\n    Port 1\n")


class FuzzTests(unittest.TestCase):
    @since(8, 6)
    def test_random_edits(self):
        """More: python3 -B -c 'import test_document as t; print(t.fuzz(range(5000), 10))' from tests/"""
        fuzz(range(400), 40)


if __name__ == "__main__":
    unittest.main()
