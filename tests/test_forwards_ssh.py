"""Random port forwards, to see that taking one apart and writing it back is the same to ssh. SEEDS=5000 for more."""
from __future__ import annotations

import os
import random
import subprocess
import tempfile
import unittest

from helpers import load, write

m = load()

KEYS = ["localforward", "remoteforward", "dynamicforward"]
PORTS = ["80", "8080", "00080", "0", "65535", "65536", "http", "https", "ssh", "nope", "-1", "8o", ""]
HOSTS = ["db", "10.0.0.5", "localhost", "a.b-c", "::1", "fe80::1%lo", "*", "", "0.0.0.0", "h_1", "%h", "a,b"]
PATHS = ["/tmp/s", "/tmp/a b", "/s#1", "./rel", "a/b", "/tmp/%h", "/tmp/x:y", "~/s"]


def side(rng: random.Random) -> str:
    """One of the two words of a forward, likely or not."""
    kind = rng.random()
    if kind < 0.1:
        return rng.choice(PATHS)
    port = rng.choice(PORTS if rng.random() < 0.3 else PORTS[:3])
    if kind < 0.35:
        return port
    host = rng.choice(HOSTS)
    if (":" in host and rng.random() < 0.9) or rng.random() < 0.1:
        host = f"[{host}]"
    return f"{host}:{port}"


def value(rng: random.Random) -> str:
    """What might stand behind LocalForward."""
    words = [side(rng) for _ in range(rng.choice([1, 2, 2, 2, 2, 3]))]
    words = [f'"{w}"' if " " in w or not w or rng.random() < 0.15 else w for w in words]
    return rng.choice([" ", " ", "  ", "\t"]).join(words) + rng.choice([""] * 8 + [" # why", " #x"])


def ssh_says(d: str, key: str, text: str) -> list[str] | None:
    """What ssh makes of one line, None if it rejects it."""
    write(f"{d}/config", f"Host x\n    {key} {text}\n")
    result = subprocess.run(["ssh", "-G", "-F", f"{d}/config", "x"], capture_output=True, text=True, errors="replace",
                            timeout=30)
    if result.returncode:
        return None
    return [ln for ln in result.stdout.splitlines() if ln.startswith(key + " ")]


def try_one(d: str, seed: int) -> str:
    """"" if all is well, or what went wrong."""
    rng = random.Random(seed)
    key = rng.choice(KEYS)
    line = m.parse_line(f"    {key} {value(rng)}\n")
    raw = line.value
    f = m.read_forward(key, raw)
    theirs = ssh_says(d, key, raw)
    if f is None or theirs is None:
        return ""  # it stays text, or it says so when they save

    def same(what: str, text: str, want: list[str] | None, expect: object) -> str:
        got = ssh_says(d, key, text)
        if got != want:
            return f"{what}: {key} {raw!r} as {text!r}: ssh says {got}, not {want}"
        again = m.read_forward(key, text)
        return "" if again == expect else f"{what}: {key} {raw!r} as {text!r} reads as {again}, not {expect}"

    result = same("written afresh", m.forward_text(f), theirs, f) or same("written back", m.forward_text(f, f, raw), theirs, f)
    if result:
        return result
    # one side changes and the other keeps its spelling
    other = f._replace(**rng.choice([{"port": "2222", "path": ""}, {"bind": "127.0.0.2"}, {"bind": None}]
                                    + ([] if f.proxy else [{"host": "web", "to": "22", "to_path": ""},
                                                           {"to_path": "/tmp/other", "host": "", "to": ""}])))
    if other.path and other.bind is not None:
        other = other._replace(bind=None)
    fresh = m.forward_text(other)
    want = ssh_says(d, key, fresh)
    if want is None:
        return ""
    return same(f"changed to {other}", m.forward_text(other, f, raw), want, m.read_forward(key, fresh))


class RandomTests(unittest.TestCase):
    def test_a_forward_means_the_same_written_back(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "300"))
        with tempfile.TemporaryDirectory() as d:
            bad = [f"seed {seed}: {result}" for seed in range(first, first + seeds) for result in [try_one(d, seed)] if result]
        if os.environ.get("SHOW"):
            for one in sorted(bad, key=len)[:int(os.environ["SHOW"]) * 10]:
                print(f"BAD {one}")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n".join(sorted(bad, key=len)[:10]))


if __name__ == "__main__":
    unittest.main()
