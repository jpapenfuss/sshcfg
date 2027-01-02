"""Random trees of included files, to see if what we say about them is what ssh does. SEEDS=1000 for more of them, FIRST=5000 for others."""
from __future__ import annotations

import os
import random
import re
import subprocess
import tempfile
import unittest
from typing import Any

from helpers import load, since, write

m = load()

NAMES = ["a", "b", "ab", "a.x", "b.x", "a.y", "zz"]
PATTERNS = ["a", "b", "ab", "a.x", "*", "a*", "*.x", "?", "!b", "!a.x", "a?"]
SINGLE = ["user", "port", "hostname", "serveralivecountmax", "controlpath", "connecttimeout"]  # the first value wins


class Tree:
    """Writes a config and the files it includes. No two lines have the same value, so ssh's answer says which one it was."""

    def __init__(self, folder: str, rng: random.Random, more: tuple[str, ...] = (), match: float = 0) -> None:
        """more are extra settings to pick from, with {n} for a number. match is how many of the blocks are a Match."""
        self.dir, self.rng, self.n, self.more, self.match = folder, rng, 0, more, match
        self.sparse = rng.random() < 0.6  # nearly only plain hosts. With wildcards all over nobody notices a skipped file
        self.tops = [f"f{i}" for i in range(rng.randint(1, 5))]
        self.leaves = [f"d/{i}.conf" for i in range(rng.randint(0, 3))] + ["sp ace/x"] * (rng.random() < 0.4)
        write(f"{folder}/config", self.text(-1))
        for i, name in enumerate(self.tops):
            write(f"{folder}/{name}", self.text(i))
        for name in self.leaves:
            write(f"{folder}/{name}", self.text(len(self.tops)))
        if "d/0.conf" in self.leaves and rng.random() < 0.3:
            os.symlink("0.conf", f"{folder}/d/link.conf")

    def option(self) -> str:
        """A line with a setting."""
        self.n += 1
        n = self.n
        return self.rng.choice([
            f"User u{n}", f'"User" u{n}', f"Port {1000 + n}", f"port={1000 + n}", f"HostName h{n}.lan",
            f"ServerAliveCountMax {n + 3}", f"ControlPath /tmp/c{n}", f"IdentityFile /k/k{n}", f"IdentityFile /k/k{n}",
            f"ConnectTimeout {n + 100}", "ConnectTimeout none", f"LocalForward {2000 + n} x:{n}",
            *(o.replace("{n}", str(n)) for o in self.more)])

    def include(self, i: int) -> str:
        """An Include for file i, which only leads to later ones so that they don't go in circles."""
        names = ["nope", "nope*", *self.leaves, *self.tops[i + 1:] * 3, *["d/*", "d/?.conf"] * bool(self.leaves), *["f*", "f?"] * (i < 0)]
        args = [f"{self.dir}/{name}" for name in self.rng.choices(names, k=self.rng.choice([1, 1, 1, 2, 3]))]
        return self.rng.choice(["Include ", "include\t", "INCLUDE = "]) + " ".join(
            f'"{a}"' if " " in a or self.rng.random() < 0.2 else a for a in args) + self.rng.choice(["", "", " # why"])

    def text(self, i: int) -> str:
        """A whole file. i is -1 for the config."""
        rng, leaf, out = self.rng, i == len(self.tops), []
        out += [self.option() for _ in range(rng.randint(0, 2) * (not self.sparse))]
        out += [self.include(i) for _ in range(rng.randint(i < 0, 2) * (not leaf))]
        for _ in range(rng.randint(0, 4)):
            plain = self.sparse and rng.random() < 0.9
            out.append("Match " + rng.choice(["all", "host a", "originalhost a*", "user nobody-x", "final all"]) if self.match and rng.random() < self.match else
                       "Host " + " ".join(rng.sample(NAMES if plain else PATTERNS, rng.choice([1, 1, 1, 2]))))
            out += ["  " + (self.include(i) if not leaf and rng.random() < 0.3 else self.option()) for _ in range(rng.randint(0, 4))]
        return "".join(ln + rng.choice(["\n"] * 9 + ["\r\n"]) for ln in out)


class TreeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = os.path.realpath(tmp.name)

    def ssh(self, name: str, *more: str, config: str = "") -> tuple[Any, str]:
        """What ssh does for name, by lowercase option, and what it said on the way."""
        run = subprocess.run(["ssh", "-T", *more, "-G", "-F", config or self.config, "--", name], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        out: dict[str, list[str]] = {}
        for line in run.stdout.splitlines():
            key, _, value = line.partition(" ")
            out.setdefault(key, []).append(value)
        out.get("localforward", []).sort()  # it opens all of them, in any order
        return out, run.stderr

    def every(self) -> Any:
        """ssh's answer for each name."""
        return {name: self.ssh(name)[0] for name in NAMES}

    def compare(self, seed: int) -> None:
        """Make a tree and go through what we claim about it."""
        folder, rng = f"{self.top}/{seed}", random.Random(seed)
        self.config = f"{folder}/config"
        Tree(folder, rng)
        docs: dict[str, Any] = {}

        def read(path: str) -> Any:
            if path not in docs:
                docs[path] = m.read_document(path)
            return docs[path]
        root = read(self.config)
        sources, errors, notes = m.load_includes(root, folder, read)
        self.assertEqual((errors, notes), ([], []))
        self.assertEqual([self.config, *(s.path for s in sources)],
                         re.findall("Reading configuration data (.*)", self.ssh("zz", "-v")[1]), "files, in order")
        real, usual = self.every(), self.ssh("zz", config="/dev/null")[0]

        ledger, order = m.Ledger(root, sources), m.Order(root, self.config, sources)
        for name in NAMES:
            for key in SINGLE:
                won = ledger.winner(name, key)
                want = m.split_args(won[1].value)[0] if won else name if key == "hostname" else usual.get(key, [""])[0]
                self.assertEqual(real[name].get(key, [""])[0], want, (name, key))
            for s in m.effective(self.config, root, name).settings:
                if s.origin and s.key in (*SINGLE, "identityfile"):
                    self.assertEqual(m.split_args(s.origin.line.value)[0], s.value, (name, s.key))
        rows = [r for r in m.host_rows(root, sources) if r.block.kind == "host"]
        for row in rows:
            if row.alias not in NAMES or not m.host_matches(row.block.patterns, row.alias):
                continue
            near = order.near(row.doc, row.block, row.alias)
            for key in SINGLE:
                own = next((ln for ln in row.block.options if ln.key == key and m.beats(ln, ln)), None)
                won = m.find_shadow(row.doc, row.block, key, row.alias, near) or own or next(
                    iter(m.origins(row.doc, row.block, key, row.alias, near)), None)
                want = m.split_args(won.value)[0] if won else row.alias if key == "hostname" else usual.get(key, [""])[0]
                self.assertEqual(real[row.alias].get(key, [""])[0], want, (row.label, row.source, key))
        if rows:
            self.move(rng, rng.choice(rows), root, sources, docs, real)

    def move(self, rng: random.Random, row: Any, root: Any, sources: list[Any], docs: dict[str, Any], real: Any) -> None:
        """Move a host to some place in some file. If we say that changes nothing, it shouldn't."""
        block, to = row.block, rng.choice([root, *(s.doc for s in sources if s.listed)])
        home = m.MovePlan(row.doc, {block.index}, (), m.lone_names(sources, row.doc, root))
        try:
            if to is row.doc:
                at = rng.choice(home.places())
                new = {id(to): m.Document(home.take(at))}
                said = m.OrderCheck(to, sources).changes(home.order(at), {block.index}) if at != home.start else ({}, [])
            elif any(ln.key == "include" for ln in block.options):
                return  # could end up in the file it includes, so the screen doesn't offer that
            else:
                plan = m.MovePlan(to, set(), home.moving, m.lone_names(sources, to, root))
                new = {id(row.doc): m.Document(home.leave()), id(to): m.Document(plan.take(rng.choice(plan.places())))}
                said = m.FarCheck(root, os.path.dirname(self.config), docs.__getitem__, [block]).changes(new)
        except ValueError:
            return  # a comment is in the way
        if any(said):
            return
        for path, d in docs.items():
            if id(d) in new:
                write(path, new[id(d)].to_bytes())
        self.assertEqual(self.every(), real, "a move that changes nothing")

    def test_a_none_above_an_include_in_the_same_block(self) -> None:
        """ssh passes over the none, takes what's included, and the line below never counts."""
        write(f"{self.top}/more", "ConnectTimeout 136\n")
        root = m.Document.from_bytes(f"Host a\n  ConnectTimeout none\n  Include {self.top}/more\n  ConnectTimeout 106\n".encode())
        sources = m.load_includes(root, self.top)[0]
        block = root.blocks()[1]
        near = m.Order(root, f"{self.top}/config", sources).near(root, block, "a")
        for line in (block.options[0], block.options[-1]):
            winner = m.loses_to(root, block, line, "a", near)
            self.assertEqual(winner and winner.value, "136", line.value)

    @since(7, 8)
    def test_random_trees(self) -> None:
        first = int(os.environ.get("FIRST", 0))
        for seed in range(first, first + int(os.environ.get("SEEDS", 40))):
            with self.subTest(seed):
                self.compare(seed)


if __name__ == "__main__":
    unittest.main()
