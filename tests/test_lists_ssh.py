"""Random algorithm lists and times, to see that what we say they come to is what ssh says. SEEDS=5000 for more."""
from __future__ import annotations

import os
import random
import subprocess
import tempfile
import unittest

from helpers import load, write

m = load()

KEYS = ["ciphers", "macs", "kexalgorithms", "hostkeyalgorithms"]


def ssh_says(d: str, key: str, value: str) -> str | None:
    """What ssh -G prints for one line, None if it rejects it."""
    write(f"{d}/config", f"Host x\n    {key} {value}\n")
    result = subprocess.run(["ssh", "-G", "-F", f"{d}/config", "x"], capture_output=True, text=True, errors="replace",
                            timeout=30)
    if result.returncode:
        return None
    return next((ln.partition(" ")[2] for ln in result.stdout.splitlines() if ln.startswith(key + " ")), "")


def algorithms(d: str, seed: int, lists: dict[str, tuple[list[str], list[str]]], ordered: bool) -> str:
    """"" if a list comes to what we say, or what went wrong."""
    rng = random.Random(seed)
    key = rng.choice(KEYS)
    known, own = lists[key]
    names = []
    for _ in range(rng.randint(1, 4)):
        name = rng.choice(own if rng.random() < 0.5 else known)
        how = rng.random()
        if how < 0.15:
            name = name[:rng.randint(1, len(name))] + "*"
        elif how < 0.2:
            name = "*" + name[-rng.randint(1, len(name)):]
        elif how < 0.25:
            at = rng.randrange(len(name))
            name = name[:at] + "?" + name[at + 1:]
        elif how < 0.28:
            name = "!" + name
        names.append(name)
    value = rng.choice(["", "+", "-", "^"]) + ",".join(names)
    theirs = ssh_says(d, key, value)
    if theirs is None:
        return ""  # it says so when they save
    ours = m.algorithms_used(value, own, known)
    said = [n for n in theirs.split(",") if n]
    if not ordered and key == "hostkeyalgorithms":
        ours, said = sorted(ours), sorted(said)
    return "" if ours == said else f"{key} {value}: we say {ours}, ssh says {theirs}"


def times(d: str, seed: int, most: int) -> str:
    """"" if we read a time as ssh does, or what went wrong.

    Only the way people write one: a number, or units from big to small. Past that versions of ssh disagree, about
    decimals, a unit that comes twice, a number without one at the end, or too many seconds for them.
    """
    rng = random.Random(seed)
    value = rng.choice(["0", "90", "3600", "007"]) if rng.random() < 0.2 else "".join(
        rng.choice(["0", "1", "5", "90", "007"]) + rng.choice([unit, unit.upper()])
        for unit in sorted(rng.sample("wdhms", rng.randint(1, most)), key="wdhms".index))
    theirs = ssh_says(d, "connecttimeout", value)
    return "" if theirs == str(m.read_time(value)) else f"time {value}: we read {m.read_time(value)}, ssh says {theirs}"


class RandomTests(unittest.TestCase):
    def test_lists_and_times_come_to_what_ssh_says(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "300"))
        lists = {key: m.ssh_algorithms(key) for key in KEYS}
        self.assertTrue(all(known and own for known, own in lists.values()))
        with tempfile.TemporaryDirectory() as d:
            # RHEL 8's ssh counts what follows a unit in that unit, and takes 1m30s for 31 minutes
            most = 5 if ssh_says(d, "connecttimeout", "1m30s") == "90" else 1
            # older ones can't list these by name, so we don't know the order a wildcard brings them in
            ordered = not subprocess.run(["ssh", "-Q", "HostKeyAlgorithms"], capture_output=True).returncode
            bad = [f"seed {seed}: {result}" for seed in range(first, first + seeds)
                   for result in (algorithms(d, seed, lists, ordered), times(d, seed, most)) if result]
        if os.environ.get("SHOW"):
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"]) * 10]:
                print(f"BAD {one}")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n".join(sorted(bad, key=len)[:10]))


if __name__ == "__main__":
    unittest.main()
