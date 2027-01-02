"""Random sharing and unsharing, checked against ssh: what we call the same for everyone has to be. SEEDS=2000 for more."""
from __future__ import annotations

import os
import random
import tempfile
import unittest
from typing import Any

from helpers import load, write
from test_orders import PROBES, blocks, differences, gets, option, text

m = load()


def one_config(d: str, rng: random.Random) -> tuple[Any, list[Any], dict[str, str]]:
    """A config, maybe with an included file, where a few hosts have settings in common."""
    match = rng.choice([0, 0, 0.2])
    include = rng.random() < 0.3
    main = blocks(rng, match, f"Include {d}/inc" if include else "")
    plain = [part for part in main if part[0].startswith("Host ") and not set("*?!") & set(part[0])]
    while len(plain) < 2:
        part = [f"Host {rng.choice(['a', 'b', 'ab', 'a.x', 'b.x', 'zz'])}"]
        main.insert(rng.randint(0, len(main)), part)
        plain.append(part)
    shared = [f"    {option(rng)}" for _ in range(rng.randint(1, 3))]
    for part in rng.sample(plain, rng.randint(2, min(3, len(plain)))):
        for line in shared:
            part.insert(rng.randint(1, len(part)), line)
    files = {"config": text(rng, [option(rng)] if rng.random() < 0.1 else [], main)}
    if include:
        files["inc"] = text(rng, [], blocks(rng, match))
    for name, content in files.items():
        write(f"{d}/{name}", content)
    doc = m.Document.from_bytes(files["config"].encode())
    return doc, m.load_includes(doc, d)[0], files


def tries(doc: Any, sources: list[Any], rng: random.Random) -> list[tuple[str, Any, bool]]:
    """Every shared block the screen could offer for some hosts: what it is, the new document, and whether it's only
    for the names listed, so that nobody else may notice either."""
    all_blocks = doc.blocks()
    hosts = [b for b in all_blocks if b.kind == "host" and all(map(m.is_concrete, b.patterns))]
    if len(hosts) < 2:
        return []
    mine = sorted(rng.sample(hosts, rng.randint(2, min(3, len(hosts)))), key=lambda b: b.index)
    names = list(dict.fromkeys(p for b in mine for p in b.patterns))
    found = [c for c in m.common_settings(mine) if not c.why]
    if not found:
        return []
    picks = rng.sample(found, rng.randint(1, len(found)))
    gone = {id(ln) for c in picks for ln in c.lines}
    last = max((b.index for b in all_blocks for ln in b.options if id(ln) in gone), default=len(all_blocks) - 1)
    everyone = m.every_name(doc, sources)
    out = []
    targets: list[list[str]] = [names]
    pattern = m.suggest_pattern(names)
    if pattern and not any(b.patterns == [pattern] for b in all_blocks) and not any(
            m.host_matches([pattern], n) and n not in names for n in everyone):
        targets.append([pattern])
    for to in targets:
        for place in m.share_places(all_blocks, last):
            out.append((f"{[c.key for c in picks]} from {names} to Host {to} before block {place}",
                        m.move_shared(doc, picks, to, place), to == names))
    for b in all_blocks:
        wild = any(not m.is_concrete(p) for p in b.patterns)
        if wild and not any(id(ln) in gone for ln in b.options) and all(m.host_matches(b.patterns, n) for n in names):
            new = m.move_shared(doc, picks, b.index)
            if not (len(new.lines) + len(gone) > len(doc.lines) and b.patterns == ["*"]):
                out.append((f"{[c.key for c in picks]} from {names} into block {b.index}", new, False))
    return out


class SharingTests(unittest.TestCase):
    """What the random tries found, so that it stays found."""

    def test_a_setting_ssh_takes_from_any_block(self) -> None:
        doc = m.Document.from_bytes(b"Host a\n    StreamLocalBindMask 0111\nHost b\n    StreamLocalBindMask 0111\n"
                                    b"Host c\n    StreamLocalBindMask 0177\n")
        blocks = doc.blocks()
        new = m.move_shared(doc, m.common_settings(blocks[1:3]), ["a", "b"])  # behind c, so it would be the last
        before, after = m.Ledger(doc, []), m.Ledger(new, [])
        self.assertEqual(sorted(m.compare_gets(before, after, ["a", "b", "c"])), ["a", "b", "c"])
        self.assertIn("any block", m.why_changed(before, after, "c", "streamlocalbindmask"))


class RandomTests(unittest.TestCase):
    def check(self, d: str, doc: Any, sources: list[Any], new: Any, everyone_else: bool, files: dict[str, str],
              what: str, before: dict[str, list[str]]) -> str:
        """"" if sshcfg wouldn't allow it or ssh agrees, otherwise what went wrong."""
        names = m.every_name(doc, sources)
        if m.compare_gets(m.Ledger(doc, sources), m.Ledger(new, m.load_includes(new, d)[0]), names):
            return ""
        write(f"{d}/config", new.to_bytes().decode())
        after = gets(f"{d}/config")
        write(f"{d}/config", doc.to_bytes().decode())
        told = f"{what}\n" + "".join(f"--- {name}\n{content}" for name, content in files.items()) + \
            f"--- config after\n{new.to_bytes().decode()}"
        if after is None:
            return "ssh rejects it after\n" + told
        off = any("ForwardAgent no" in c for c in files.values())
        changed = [c for c in differences(before, after, off) if everyone_else or c.split(":")[0] in names]
        return "\n".join(changed) + "\n" + told if changed else ""

    def test_what_passes_the_check_does_the_same(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "40"))
        bad: list[str] = []
        skipped = 0
        for seed in range(first, first + seeds):
            rng = random.Random(seed)
            with tempfile.TemporaryDirectory() as d:
                doc, sources, files = one_config(d, rng)
                before = gets(f"{d}/config")
                offers = tries(doc, sources, rng) if before is not None else []
                if not offers:
                    skipped += 1
                    continue
                for what, new, only_listed in offers:
                    result = self.check(d, doc, sources, new, only_listed, files, what, before)
                    if not result and what.split()[-1] != "None":  # and taking it apart again
                        result = self.unshare(d, new, only_listed, rng)
                    if result:
                        bad.append(f"seed {seed}\n{result.replace(d, '')}")
                        break
        if os.environ.get("SHOW"):
            print(f"{skipped} skipped")
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"])]:
                print(f"BAD {one}\n")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n\n".join(sorted(bad, key=len)[:3]))

    def unshare(self, d: str, doc: Any, only_listed: bool, rng: random.Random) -> str:
        """Write a shared block back into its hosts, the way the screen does, and check that."""
        all_blocks = doc.blocks()
        shared = [b for b in all_blocks if b.kind == "host" and len(b.patterns) > 1
                  and not any(ln.key == "include" for ln in b.options) and b.options]
        if not shared:
            return ""
        block = rng.choice(shared)
        sources = m.load_includes(doc, d)[0]
        ledger, everyone = m.Ledger(doc, sources), m.every_name(doc, sources)
        users = [n for n in everyone if m.uses_from(ledger, block, n)]
        own = {p for b in all_blocks if b.index != block.index for p in b.patterns}
        if not users or any(n not in own for n in users):
            return ""
        write(f"{d}/config", doc.to_bytes().decode())
        before = gets(f"{d}/config")
        if before is None:
            return ""
        new = m.write_into(doc, block, sources, users, doc)
        files = {"config": doc.to_bytes().decode()}
        everyone_else = all(map(m.is_concrete, block.patterns))  # otherwise it says others lose it
        return self.check(d, doc, sources, new, everyone_else, files, f"unshare block {block.index} into {users}", before)


if __name__ == "__main__":
    unittest.main()
