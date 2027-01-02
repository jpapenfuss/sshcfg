"""Random configs, to see that what the problem list calls ignored really is, and that merging a host that's in two
places changes nothing for ssh. SEEDS=2000 for more of them.
"""
from __future__ import annotations

import os
import random
import tempfile
import unittest
from typing import Any

from helpers import load, write
from test_orders import blocks, differences, gets, option, text

m = load()

# what f offers that's only tidying up
TIDYING = {m.REMOVES_IGNORED_LINE, m.MOVES_EVERYTHING_INTO_FIRST}


def findings(doc: Any, sources: list[Any]) -> list[tuple[Any, Any]]:
    """The problem list's fixes that shouldn't change anything, with the document each one is for."""
    found = [(f, doc) for f in m.find_mistakes(doc, sources, set())]
    for find in (m.find_beaten, m.find_passed):
        found += [(f, f.doc) for f in find(doc, sources, lambda d: "a file")]
    return [(f, d) for f, d in found if f.fix and f.fix.todo in TIDYING]


def claims(doc: Any, sources: list[Any]) -> list[tuple[str, Any, list[Any]]]:
    """Every change that shouldn't be one: what, the document, and its new lines."""
    out = []
    for f, d in findings(doc, sources):
        before = list(d.lines)
        f.fix.change(d)
        out.append((f"f on {f.where}: {f.what}", d, list(d.lines)))
        d.lines[:] = before
    # lines in another file that never count have no fix, but say so all the same
    for f in m.find_beaten(doc, sources, lambda d: "a file"):
        gone = {p.line for p in f.places}
        out.append((f"drop what's called ignored: {f.what}", f.doc, [ln for n, ln in enumerate(f.doc.lines, 1) if n not in gone]))
    others = m.Others([doc] + [s.doc for s in sources])  # as the screen does, or it can't know of the other files
    for d in [doc] + [s.doc for s in sources]:
        for line, first in m.Survey(d, [s for s in sources if s.doc is not d], others).ignored():
            if line.key == first.key:
                out.append((f"drop the ignored line {d.lineno(line)}", d, [ln for ln in d.lines if ln is not line]))
    return out


class AgentTests(unittest.TestCase):
    def test_an_agent_path_after_a_no_may_count(self) -> None:
        # with a yes in front of both, ssh forwards that agent
        with tempfile.TemporaryDirectory() as d:
            write(f"{d}/inc", "Host a\n  ForwardAgent no\n  ForwardAgent /s/1\n")
            main = m.Document.from_bytes(f"Host a\n  ForwardAgent yes\nHost *\n  Include {d}/inc\n".encode())
            inc = m.load_includes(main, d)[0][0].doc
            rest = [m.Source("", main, True)]
            self.assertEqual(m.Survey(inc, rest).ignored(), [])
            self.assertEqual(len(m.Survey(inc, []).ignored()), 1, "without the yes it does nothing")


class MergeTests(unittest.TestCase):
    def test_no_merge_that_moves_what_counts_for_everybody(self) -> None:
        doc = m.Document.from_bytes(b"Host a\n    User u\nHost b\n    StreamLocalBindMask 0111\n"
                                    b"Host a\n    StreamLocalBindMask 0177\n")
        self.assertNotIn(m.MOVES_EVERYTHING_INTO_FIRST, [f.fix.todo for f in m.find_mistakes(doc, [], set()) if f.fix])


class RandomTests(unittest.TestCase):
    def test_what_is_called_ignored_is(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "60"))
        bad: list[str] = []
        skipped = 0
        for seed in range(first, first + seeds):
            rng = random.Random(seed)
            with tempfile.TemporaryDirectory() as d:
                match = rng.choice([0, 0, 0.2])
                include = rng.random() < 0.35
                main = blocks(rng, match, f"Include {d}/inc" if include else "")
                files = {"config": text(rng, [option(rng)] if rng.random() < 0.15 else [], main)}
                if include:
                    files["inc"] = text(rng, [], blocks(rng, match))
                docs = {}
                for name, content in files.items():
                    write(f"{d}/{name}", content)
                    docs[os.path.realpath(f"{d}/{name}")] = m.Document.from_bytes(content.encode())
                doc = docs[os.path.realpath(f"{d}/config")]
                sources = m.load_includes(doc, d, lambda p: docs.get(p) or m.read_document(p))[0]
                before = gets(f"{d}/config")
                if before is None:
                    skipped += 1
                    continue
                off = any("ForwardAgent no" in c for c in files.values())
                for what, changed_doc, lines in claims(doc, sources):
                    name = next(n for n in files if docs[os.path.realpath(f"{d}/{n}")] is changed_doc)
                    new = m.Document(lines).to_bytes().decode()
                    write(f"{d}/{name}", new)
                    after = gets(f"{d}/config")
                    write(f"{d}/{name}", files[name])
                    changed = ["ssh rejects it"] if after is None else differences(before, after, off)
                    if changed:
                        bad.append(f"seed {seed}\n{what}\n" + "\n".join(changed) + "\n" + "".join(
                            f"--- {n}\n{c}" for n, c in files.items()) + f"--- {name} after\n{new}".replace(d, ""))
                        break
        if os.environ.get("SHOW"):
            print(f"{skipped} skipped")
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"])]:
                print(f"BAD {one}\n")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n\n".join(sorted(bad, key=len)[:3]))


if __name__ == "__main__":
    unittest.main()
