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
UNITS = ["", "", "s", "m", "h", "d", "w", "S", "M", "H", "D", "W", "x", " ", "-", "."]


def ssh_says(d: str, key: str, value: str) -> str | None:
    """What ssh -G prints for one line, None if it rejects it."""
    write(f"{d}/config", f"Host x\n    {key} {value}\n")
    result = subprocess.run(["ssh", "-G", "-F", f"{d}/config", "x"], capture_output=True, text=True, errors="replace",
                            timeout=30)
    if result.returncode:
        return None
    return next((ln.partition(" ")[2] for ln in result.stdout.splitlines() if ln.startswith(key + " ")), "")


def algorithms(d: str, seed: int, lists: dict[str, tuple[list[str], list[str]]]) -> str:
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
    return "" if ours == [n for n in theirs.split(",") if n] else f"{key} {value}: we say {ours}, ssh says {theirs}"


def times(d: str, seed: int) -> str:
    """"" if we read a time as ssh does, or what went wrong."""
    rng = random.Random(seed)
    value = "".join(rng.choice(["0", "1", "5", "90", "3600", "007", "99999999", ""]) + rng.choice(UNITS)
                    for _ in range(rng.choice([1, 1, 2, 3]))).strip()
    # ssh takes -0 for nought. Nobody writes that, and it can stay text
    if not value or " " in value or "-0" in value:
        return ""
    theirs = ssh_says(d, "connecttimeout", value)
    ours = m.read_time(value)
    if theirs is None:
        return "" if ours is None else f"time {value}: we read {ours}, ssh rejects it"
    return "" if theirs == str(ours) else f"time {value}: we read {ours}, ssh says {theirs}"


class RandomTests(unittest.TestCase):
    def test_lists_and_times_come_to_what_ssh_says(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "300"))
        lists = {key: m.ssh_algorithms(key) for key in KEYS}
        self.assertTrue(all(known and own for known, own in lists.values()))
        with tempfile.TemporaryDirectory() as d:
            bad = [f"seed {seed}: {result}" for seed in range(first, first + seeds)
                   for result in (algorithms(d, seed, lists), times(d, seed)) if result]
        if os.environ.get("SHOW"):
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"]) * 10]:
                print(f"BAD {one}")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n".join(sorted(bad, key=len)[:10]))


if __name__ == "__main__":
    unittest.main()
