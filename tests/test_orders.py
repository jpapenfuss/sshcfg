"""Random moves, checked against ssh: if we don't warn about one, no host may get anything else. SEEDS=2000 for more."""
from __future__ import annotations

import os
import random
import subprocess
import tempfile
import unittest
from typing import Any

from helpers import load, write

m = load()

NAMES = ["a", "b", "ab", "a.x", "b.x", "zz"]
PROBES = [*NAMES, "q", "q.x", "aa"]  # the last three nobody writes down
PATTERNS = ["a*", "*.x", "?", "*", "a?", "b*"]


def option(rng: random.Random) -> str:
    """A line with a setting. Few values, so that two of them often say the same."""
    return rng.choice([
        "User u1", "User u2", "user=u1", '"User" u2', "Port 11", "Port=12", "HostName h1", "HostName %h.y",
        "IdentityFile /k/a", "IdentityFile /k/b", "IdentityFile none", "CertificateFile /k/c", "CertificateFile /k/d",
        "ConnectTimeout 5", "ConnectTimeout none", "ConnectTimeout 5s", "ServerAliveInterval 0", "ServerAliveInterval none",
        "ProxyJump none", "ProxyJump j1", "ProxyJump j2", "ProxyCommand none", "ProxyCommand nc %h %p",
        "LocalForward 2000 x:1", "LocalForward 2001 x:1", "RemoteForward 3000 x:1", "DynamicForward 4000",
        "SendEnv A B", "SendEnv B", "SendEnv -A", "SendEnv A*", "SetEnv V=1", "SetEnv V=2 W=1",
        "ForwardAgent yes", "ForwardAgent no", "ForwardAgent /s/1", "UserKnownHostsFile /h/1", "UserKnownHostsFile /h/2 /h/3",
        "StreamLocalBindMask 0111", "StreamLocalBindMask 0177", "RekeyLimit 1G", "RekeyLimit default 60",
        "Compression yes", "Compression no", "Ciphers +aes128-cbc", "Ciphers aes256-ctr",
    ])


def blocks(rng: random.Random, match: float, include: str = "") -> list[list[str]]:
    """Blocks as lists of lines, some below a heading. include is a line to put in one of them."""
    out: list[list[str]] = []
    for _ in range(rng.randint(2, 7)):
        kind = rng.random()
        if kind < match:
            head = rng.choice(["Match all", f"Match host {rng.choice(NAMES + PATTERNS)}",
                               f"Match originalhost {rng.choice(NAMES)},{rng.choice(PATTERNS)}",
                               f"Match !host {rng.choice(NAMES)}", "Match user u1", "Match user u2"])
        elif kind < 0.65:
            head = f"Host {rng.choice(NAMES)}"
        elif kind < 0.75:
            head = f"Host {' '.join(rng.sample(NAMES, rng.randint(2, 3)))}"
        elif kind < 0.9:
            head = f"Host {rng.choice(PATTERNS)}"
        else:
            head = f"Host {rng.choice(PATTERNS)} !{rng.choice(NAMES)}"
        body = [f"    {option(rng)}" for _ in range(rng.choice([0, 1, 1, 2, 2, 3]))]
        out.append([head, *body])
    if include:
        block = rng.choice(out)
        block.insert(rng.randint(1, len(block)), f"    {include}")
    return out


def text(rng: random.Random, top: list[str], parts: list[list[str]]) -> str:
    """A file out of those, with headings and blank lines here and there."""
    lines = top[:]
    group = ""
    for i, part in enumerate(parts):
        if rng.random() < 0.15:
            group = f"g{i}"
            lines += ["", f"#### {group} ####"]
        elif group and rng.random() < 0.1:
            lines += ["", f"#### end of {group} ####"]
            group = ""
        if rng.random() < 0.6:
            lines.append("")
        if rng.random() < 0.1:
            lines.append("# about the next one")
        lines += part
    return "\n".join(lines) + "\n" * (rng.random() < 0.95)


def gets(config: str) -> dict[str, list[str]] | None:
    """What ssh gives every probe name, None if it rejects the config."""
    out = {}
    for name in PROBES:
        result = subprocess.run(["ssh", "-G", "-F", config, name], capture_output=True, text=True, errors="replace",
                                timeout=30)
        if result.returncode:
            return None
        # ssh sends or forwards all of these at once, so their order is no difference
        lines = result.stdout.splitlines()
        any_order = [ln for ln in lines if ln.startswith(("sendenv ", "localforward ", "remoteforward ", "dynamicforward "))]
        out[name] = [ln for ln in lines if ln not in any_order] + sorted(any_order)
    return out


def differences(before: dict[str, list[str]], after: dict[str, list[str]], off: bool = False) -> list[str]:
    """off says the config has a ForwardAgent no. ssh prints a path that comes after one, and doesn't use it."""
    if off:
        before, after = ({name: ["forwardagent no" if ln.startswith("forwardagent /") else ln for ln in lines]
                          for name, lines in side.items()} for side in (before, after))
    out = []
    for name in PROBES:
        if before[name] != after[name]:
            gone = [ln for ln in before[name] if ln not in after[name]]
            came = [ln for ln in after[name] if ln not in before[name]]
            out.append(f"{name}: {gone or 'same lines'} -> {came or 'in another order'}")
    return out


class Move:
    """One random config and one random move in it."""

    def __init__(self, d: str, rng: random.Random) -> None:
        self.d, self.rng = d, rng
        match = rng.choice([0, 0, 0.2])
        include = rng.random() < 0.35
        top = [option(rng)] if rng.random() < 0.1 else []
        main = blocks(rng, match, f"Include {d}/inc" if include and rng.random() < 0.7 else "")
        if include and not any("Include" in ln for part in main for ln in part):
            top.append(f"Include {d}/inc")
        self.files = {"config": text(rng, top, main)}
        if include:
            self.files["inc"] = text(rng, [option(rng)] if rng.random() < 0.15 else [], blocks(rng, match))
        for name, content in self.files.items():
            write(f"{d}/{name}", content)
        self.docs = {os.path.realpath(f"{d}/{name}"): m.Document.from_bytes(content.encode())
                     for name, content in self.files.items()}

    def doc(self, name: str) -> Any:
        return self.docs[os.path.realpath(f"{self.d}/{name}")]

    def read(self, path: str) -> Any:
        return self.docs.get(path) or m.read_document(path)

    def run(self) -> str:
        """"" if all is well, "skip" if there's nothing to see, or what went wrong."""
        rng, main = self.rng, self.doc("config")
        sources = m.load_includes(main, self.d, self.read)[0]
        before = gets(f"{self.d}/config")
        if before is None:
            return "skip"
        home_name = rng.choice(list(self.files))
        home_doc = self.doc(home_name)
        movable = [b for b in home_doc.blocks() if b.kind == "host" and b.header]
        if not movable:
            return "skip"
        moving = {b.index for b in rng.sample(movable, rng.choice([1, 1, 1, 2][:len(movable) + 2]) if len(movable) > 1 else 1)}
        moved = [b for b in home_doc.blocks() if b.index in moving]
        home = m.MovePlan(home_doc, moving, (), m.lone_names(sources, home_doc, main))
        other = [n for n in self.files if n != home_name]
        far = bool(other) and rng.random() < 0.35 and not any(ln.key == "include" for b in moved for ln in b.options)
        dest_name = other[0] if far else home_name
        try:
            if far:
                dest = self.doc(dest_name)
                plan = m.MovePlan(dest, set(), home.moving, m.lone_names(sources, dest, main))
                at = rng.choice(plan.places())
                new = {home_name: m.Document(home.leave()), dest_name: m.Document(plan.take(at))}
                check = m.FarCheck(main, self.d, self.read, moved)
                found, maybe = check.changes({id(home_doc): new[home_name], id(dest): new[dest_name]})
            else:
                at = rng.choice(home.places())
                new = {home_name: m.Document(home.take(at))}
                found, maybe = m.OrderCheck(home_doc, sources).changes(home.order(at), moving)
                if at == home.start and home.together:
                    found, maybe = {}, []  # we don't even ask then
        except ValueError:
            return "skip"  # it can't go there
        for name, doc in new.items():
            write(f"{self.d}/{name}", doc.to_bytes().decode())
        after = gets(f"{self.d}/config")
        if found or maybe:
            return ""
        told = f"moved {[m.block_label(b) for b in moved]} from {home_name} to place {at} of {dest_name}\n" + "".join(
            f"--- {name} before\n{content}" for name, content in self.files.items()) + "".join(
            f"--- {name} after\n{doc.to_bytes().decode()}" for name, doc in new.items())
        if after is None:
            return "ssh rejects it after\n" + told
        changed = differences(before, after, any("ForwardAgent no" in c for c in self.files.values()))
        return "\n".join(changed) + "\n" + told if changed else ""


def add_to_a_group(d: str, rng: random.Random) -> str:
    """Add a host the way the screen does, into one of the groups. Nobody else may notice, and then neither may it when
    it goes there. "" if all is well, "skip" if there's nothing to see."""
    content = text(rng, [option(rng)] if rng.random() < 0.1 else [], blocks(rng, rng.choice([0, 0, 0.2])))
    doc = m.Document.from_bytes(content.encode())
    titles = m.group_titles(doc)
    write(f"{d}/config", content)
    before = gets(f"{d}/config")
    if before is None or not titles:
        return "skip"
    name = rng.choice(["nn", "q", "q.x", "aa"])  # some that a wildcard has
    m.add_host(doc, name)
    block = next(b for b in doc.blocks() if name in b.patterns)
    m.set_values(doc, block, "user", ["new"])
    added = doc.to_bytes().decode()
    write(f"{d}/config", added)
    between = gets(f"{d}/config")
    group, closed = rng.randrange(len(titles)), False
    m.join_group(doc, [name], group, closed)
    write(f"{d}/config", doc.to_bytes().decode())
    after = gets(f"{d}/config")
    told = f"{name} into group {group}\n--- before\n{content}--- added\n{added}--- after\n{doc.to_bytes().decode()}"
    if between is None or after is None:
        return "ssh rejects it\n" + told
    changed = differences({**before, name: between[name]} if name in before else before, between)
    changed = [c for c in changed if c.split(":")[0] != name] + differences(between, after)
    return "\n".join(changed) + "\n" + told if changed else ""


class MoveTests(unittest.TestCase):
    """What the random moves found, so that it stays found."""

    def test_settings_ssh_takes_from_any_block(self) -> None:
        for key, first, then in (("StreamLocalBindMask", "0111", "0177"), ("SyslogFacility", "USER", "DAEMON")):
            with self.subTest(key):
                doc = m.Document.from_bytes(f"Host a\n    {key} {first}\nHost b\n    {key} {then}\nHost c\n".encode())
                found, maybe = m.OrderCheck(doc, []).changes(m.MovePlan(doc, {2}).order(0), {2})
                self.assertEqual(maybe, [])
                self.assertIn(["every host"], found.values())
                found, maybe = m.OrderCheck(doc, []).changes(m.MovePlan(doc, {3}).order(0), {3})
                self.assertEqual((found, maybe), ({}, []), "the other lines stay in order")

    def test_a_match_behind_an_include_of_the_moved_block(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            write(f"{d}/inc", "Match user u\n    Ciphers aes256-ctr\n")
            doc = m.Document.from_bytes(f"Host a\n    Include {d}/inc\nHost a b\n    User u\nHost b\n".encode())
            check = m.OrderCheck(doc, m.load_includes(doc, d)[0])
            found, maybe = check.changes(m.MovePlan(doc, {1}).order(2), {1})
            self.assertTrue(found or maybe)

    def test_a_wildcard_that_gets_out_from_under_a_narrow_include(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            write(f"{d}/inc", "Host a*\n    User u\n")
            main = m.Document.from_bytes(f"Host a\n    Include {d}/inc\nHost z\n".encode())
            inc = m.load_includes(main, d)[0][0].doc
            home = m.MovePlan(inc, {1})
            plan = m.MovePlan(main, set(), home.moving)
            check = m.FarCheck(main, d, lambda path: inc, [inc.blocks()[1]])
            found, maybe = check.changes({id(inc): m.Document(home.leave()), id(main): m.Document(plan.take(len(plan.anchors)))})
            self.assertIn(["other names that match a*"], found.values())

    def test_a_name_three_wildcards_have(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            write(f"{d}/inc", "Host *.x\n    ProxyCommand nc\nHost *\n    ProxyCommand none\n")
            main = m.Document.from_bytes(f"Host b*\n    Include {d}/inc\n".encode())
            inc = m.load_includes(main, d)[0][0].doc
            home = m.MovePlan(inc, {2})
            plan = m.MovePlan(main, set(), home.moving)
            check = m.FarCheck(main, d, lambda path: inc, [inc.blocks()[2]])
            found, _ = check.changes({id(inc): m.Document(home.leave()), id(main): m.Document(plan.take(0))})
            self.assertTrue(any("b*" in name and "*.x" in name for names in found.values() for name in names), found)

    def test_a_name_that_is_only_written_to_shut_it_out(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            write(f"{d}/inc", "Host *\n    User u\n")
            main = m.Document.from_bytes(f"Host * !b\n    Include {d}/inc\nHost z\n".encode())
            inc = m.load_includes(main, d)[0][0].doc
            home = m.MovePlan(inc, {1})
            plan = m.MovePlan(main, set(), home.moving)
            check = m.FarCheck(main, d, lambda path: inc, [inc.blocks()[1]])
            found, maybe = check.changes({id(inc): m.Document(home.leave()), id(main): m.Document(plan.take(len(plan.anchors)))})
            self.assertIn(["b"], found.values())

    def test_a_jump_a_match_may_add_once_a_none_is_gone(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            write(f"{d}/inc", "Host b\n    ProxyCommand none\nMatch all\n    ProxyJump j\n")
            main = m.Document.from_bytes(f"Include {d}/inc\nHost z\n".encode())
            sources = m.load_includes(main, d)[0]
            inc = sources[0].doc
            home = m.MovePlan(inc, {1})
            plan = m.MovePlan(main, set(), home.moving)
            check = m.FarCheck(main, d, lambda path: inc, [inc.blocks()[1]])
            found, maybe = check.changes({id(inc): m.Document(home.leave()), id(main): m.Document(plan.take(len(plan.anchors)))})
            self.assertTrue(found or maybe)


class RandomTests(unittest.TestCase):
    def test_no_silent_changes(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "60"))
        bad: list[str] = []
        skipped = 0
        for seed in range(first, first + seeds):
            with tempfile.TemporaryDirectory() as d:
                result = Move(d, random.Random(seed)).run()
                if result == "skip":
                    skipped += 1
                elif result:
                    bad.append(f"seed {seed}\n{result.replace(d, '')}")
        if os.environ.get("SHOW"):
            print(f"{skipped} skipped")
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"])]:
                print(f"BAD {one}\n")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n\n".join(sorted(bad, key=len)[:3]))


class GroupTests(unittest.TestCase):
    def test_a_new_host_joins_a_group_without_a_change(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "60"))
        bad: list[str] = []
        for seed in range(first, first + seeds):
            with tempfile.TemporaryDirectory() as d:
                result = add_to_a_group(d, random.Random(seed))
                if result not in ("", "skip"):
                    bad.append(f"seed {seed}\n{result}")
        if os.environ.get("SHOW"):
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"])]:
                print(f"BAD {one}\n")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n\n".join(sorted(bad, key=len)[:3]))


if __name__ == "__main__":
    unittest.main()
