"""Random deletes, renames and copies, checked against ssh: no other host may notice. SEEDS=2000 for more."""
from __future__ import annotations

import os
import random
import tempfile
import unittest
from typing import Any

from helpers import load, write
from test_orders import NAMES, PROBES, blocks, differences, gets, option, text

m = load()


def change(doc: Any, sources: list[Any], rng: random.Random) -> tuple[str, str] | None:
    """Delete, rename or copy one host the way the screen does. Returns what, and the names that may notice."""
    all_blocks = doc.blocks()
    lists = {b.index for b in m.name_lists(all_blocks, m.lone_names(sources, doc, doc))}
    own = [b for b in all_blocks if b.kind == "host" and len(b.patterns) == 1 and m.is_concrete(b.patterns[0])
           and b.index not in lists and not any(ln.key == "include" for ln in b.options)]
    if not own:
        return None
    block = rng.choice(own)
    name = block.patterns[0]
    # another block of its own keeps the name going
    if any(b.index != block.index and b.index not in lists and name in b.patterns for b in all_blocks) or any(
            name in b.patterns for s in sources for b in s.doc.blocks()):
        return None
    # those two settings are everybody's, and going away with a host is a change. Nothing we can do there
    if any(ln.key in m.ANYWHERE for ln in block.options):
        return None
    how = rng.choice(["delete", "rename", "copy"])
    index = block.index
    if how == "delete":
        m.follow_names(doc, sources, lambda: m.delete_block(doc, doc.blocks()[index]), {name: []})
        return f"delete {name}", name
    new = "nn"
    if how == "rename":
        m.follow_names(doc, sources, lambda: m.set_patterns(doc, doc.blocks()[index], [new]), {name: [new]})
    else:
        m.follow_names(doc, sources, lambda: m.copy_host(doc, doc.blocks()[index], new), {name: [name, new]})
    return f"{how} {name} to {new}", name if how == "rename" else ""


class RandomTests(unittest.TestCase):
    def test_nobody_else_notices(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "60"))
        bad: list[str] = []
        skipped = 0
        for seed in range(first, first + seeds):
            rng = random.Random(seed)
            with tempfile.TemporaryDirectory() as d:
                match = rng.choice([0, 0, 0.2])
                include = rng.random() < 0.3
                main = blocks(rng, match, f"Include {d}/inc" if include else "")
                # something to share with and something to lose it from
                for _ in range(rng.randint(0, 2)):
                    shared = rng.sample(NAMES, 2)
                    main += [[f"Host {one}", f"    {option(rng)}"] for one in shared if rng.random() < 0.8]
                    main.append([f"Host {' '.join(shared)}", f"    {option(rng)}", f"    {option(rng)}"])
                files = {"config": text(rng, [option(rng)] if rng.random() < 0.1 else [], main)}
                if include:
                    files["inc"] = text(rng, [], blocks(rng, match))
                for name, content in files.items():
                    write(f"{d}/{name}", content)
                doc = m.Document.from_bytes(files["config"].encode())
                sources = m.load_includes(doc, d)[0]
                before = gets(f"{d}/config")
                done = change(doc, sources, rng) if before is not None else None
                if not done:
                    skipped += 1
                    continue
                what, gone = done
                write(f"{d}/config", doc.to_bytes().decode())
                after = gets(f"{d}/config")
                told = f"{what}\n" + "".join(f"--- {n}\n{c}" for n, c in files.items()) + \
                    f"--- config after\n{doc.to_bytes().decode()}"
                if after is None:
                    result = "ssh rejects it after\n" + told
                else:
                    off = any("ForwardAgent no" in c for c in files.values())
                    changed = [c for c in differences(before, after, off) if c.split(":")[0] not in (gone, "nn")]
                    result = "\n".join(changed) + "\n" + told if changed else ""
                if result:
                    bad.append(f"seed {seed}\n{result.replace(d, '')}")
        if os.environ.get("SHOW"):
            print(f"{skipped} skipped, {len(PROBES)} probes")
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"])]:
                print(f"BAD {one}\n")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n\n".join(sorted(bad, key=len)[:3]))


if __name__ == "__main__":
    unittest.main()
