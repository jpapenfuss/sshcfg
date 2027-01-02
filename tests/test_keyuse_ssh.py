"""Random configs, to see that the hosts the keys screen lists for a key are the ones ssh offers it for.
SEEDS=2000 for more of them.
"""
from __future__ import annotations

import os
import random
import subprocess
import tempfile
import unittest

from helpers import load, write
from test_orders import blocks, option, text

m = load()


def keys_line(rng: random.Random, d: str) -> str:
    return f"    IdentityFile {rng.choice([f'{d}/k/a', f'{d}/k/b', f'{d}/k/c', f'{d}/k/%u-x', 'none'])}"


def try_one(d: str, seed: int) -> str:
    """"" if both say the same for every host, or what went wrong."""
    rng = random.Random(seed)
    include = rng.random() < 0.4
    files = {}
    for name in ["config"] + ["inc"] * include:
        parts = blocks(rng, 0, f"Include {d}/inc" if include and name == "config" else "")
        for part in parts:
            part[1:] = [ln for ln in part[1:] if "IdentityFile" not in ln]
            while rng.random() < 0.4:
                part.insert(rng.randint(1, len(part)), keys_line(rng, d))
        top = [option(rng).replace("IdentityFile /k", f"IdentityFile {d}/k")] if rng.random() < 0.1 else []
        files[name] = text(rng, top, parts)
        write(f"{d}/{name}", files[name])
    doc = m.Document.from_bytes(files["config"].encode())
    sources = m.load_includes(doc, d)[0]
    rows = m.host_rows(doc, sources)
    uses: dict[str, set[str]] = {}
    for key in m.scan_keys(f"{d}/none", doc, sources, rows):
        for use in key.uses.values():
            if use.row and use.row.alias == use.name:
                uses.setdefault(use.name, set()).add(os.path.basename(key.path or key.value))
    # an Include below a Host only counts for some, and the screen doesn't say for which
    all_listed = all(s.listed for s in sources)
    user = m.local_user()
    for name in dict.fromkeys(r.alias for r in rows if r.alias):
        result = subprocess.run(["ssh", "-G", "-F", f"{d}/config", name], capture_output=True, text=True,
                                errors="replace", timeout=30)
        if result.returncode:
            return ""
        lines = [ln.partition(" ") for ln in result.stdout.splitlines()]
        who = next(v for k, _, v in lines if k == "user")
        # ssh -G leaves the %u in, and the screen fills it in
        theirs = {os.path.basename(v).replace("%u", user) for k, _, v in lines
                  if k == "identityfile" and v.startswith(d)}
        ours = uses.get(name, set())
        if not ours <= theirs or all_listed and theirs != ours:
            told = "".join(f"--- {n}\n{c}\n" for n, c in files.items()).replace(d, "")
            return f"host {name} ({who}): we say {sorted(ours)}, ssh says {sorted(theirs)}\n{told}"
    return ""


class RandomTests(unittest.TestCase):
    def test_who_uses_a_key(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "100"))
        bad = []
        for seed in range(first, first + seeds):
            with tempfile.TemporaryDirectory() as d:
                result = try_one(d, seed)
            if result:
                bad.append(f"seed {seed}: {result}")
        if os.environ.get("SHOW"):
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"])]:
                print(f"BAD {one}")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n".join(sorted(bad, key=len)[:3]))


if __name__ == "__main__":
    unittest.main()
