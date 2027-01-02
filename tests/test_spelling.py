"""Random quotes, backslashes and comments, to see that we read and write a line the way ssh does. SEEDS=5000 for more."""
from __future__ import annotations

import os
import random
import re
import subprocess
import tempfile
import unittest

from helpers import load, since, write

m = load()

# no % $ or ~, ssh fills those in
ODD = "abc12 .,=#'\"\\:@-_+;{}()[]<>|&*?!^`é/"
# what ssh -G gives back as it read it
KEYS = ["User", "HostName", "IdentityFile", "ProxyCommand", "RemoteCommand", "SetEnv", "SendEnv", "ControlPath",
        "UserKnownHostsFile", "HostKeyAlias", "BindAddress", "ProxyJump"]
LOWERED = {"hostname"}  # newer ssh does that to a name


def ssh_says(d: str, text: str, key: str) -> list[str] | None:
    """The values of one option, None if ssh won't have the config."""
    write(f"{d}/config", text)
    result = subprocess.run(["ssh", "-G", "-F", f"{d}/config", "x"], capture_output=True, encoding="utf-8",
                            errors="surrogateescape", timeout=30)
    if result.returncode:
        return None
    return [value for name, _, value in (ln.partition(" ") for ln in result.stdout.splitlines()) if name == key.lower()]


def word(rng: random.Random, tabs: bool) -> str:
    return "".join(rng.choice(ODD + "\t" * tabs + "abcxyz") for _ in range(rng.randint(1, rng.choice([3, 8, 20]))))


def same(key: str, ours: list[str], theirs: list[str]) -> bool:
    """Whether both come to the same."""
    # macOS's ssh lowercases a name byte by byte, and makes a mess of an é
    if key in ("HostName", "HostKeyAlias") and not all(v.isascii() for v in ours):
        return True
    field = m.FIELD.get(key.lower())
    if key == "SendEnv" or not field and key not in ("RemoteCommand", "ProxyCommand"):  # shown as written, quotes and all
        ours = m.split_args(" ".join(ours))
    if key.lower() in LOWERED:
        ours, theirs = [v.lower() for v in ours], [v.lower() for v in theirs]
    if key.lower() in ("sendenv", "setenv"):  # a word each, and no name twice
        return set(" ".join(theirs).split()) <= set(" ".join(ours).split())
    return " ".join(ours) == " ".join(theirs)


def read(d: str, rng: random.Random) -> str:
    """A line as somebody might have written it. "" if we read what ssh reads."""
    key = rng.choice(KEYS)
    keyword = rng.choice([key, key.lower(), f'"{key}"'])
    line = keyword + rng.choice([" ", " ", "=", " = ", "\t", "  "]) + word(rng, True)
    if rng.random() < 0.4:
        line += rng.choice([" ", " #", "#", " \\", '"', " b"]) + word(rng, True)
    text = f"Host x\n    {line}\n"
    theirs = ssh_says(d, text, key)
    if theirs is None:
        return ""
    block = m.Document.from_bytes(text.encode()).blocks()[-1]
    ours = m.get_values(block, key.lower())
    # ssh -G leaves some out, or fills in what it goes by without one. And it writes a number out as an address
    if not theirs or not ours or ours == ["none"] or ours[0].isdigit():
        return ""
    # ssh takes a jump apart its own way, so only things that could be one
    if key == "ProxyJump" and not re.fullmatch(r"[a-z0-9.@,_-]*[a-z0-9]", ours[0]):
        return ""
    return "" if same(key, ours, theirs) else f"read {line!r}: we say {ours}, ssh says {theirs}"


def written(d: str, rng: random.Random) -> str:
    """A value somebody types. "" if ssh reads it back from what we write."""
    key = rng.choice(KEYS)
    typed = word(rng, False).strip()
    try:
        values = m.typed_values(key.lower(), typed)
    except ValueError:
        return ""
    # a command can't start with =, ssh skips that however it's written
    # nothing but a quote is nothing, and what's behind a # may be meant as a comment
    if not values or not all(values) or [v.lower() for v in values] == ["none"] or typed.startswith("=") or values[0].isdigit() \
            or "#" in typed:
        return ""
    doc = m.Document.from_bytes(b"Host x\n")
    m.set_values(doc, doc.blocks()[-1], key.lower(), values)
    text = doc.to_bytes().decode()
    theirs = ssh_says(d, text, key)
    if theirs is None or not theirs:
        return ""  # it says so when they save
    ours = m.get_values(doc.blocks()[-1], key.lower())
    if key == "ProxyJump" and not re.fullmatch(r"[a-z0-9.@,_-]*[a-z0-9]", values[0]):
        return ""
    if ours != values:
        return f"typed {typed!r} for {key}: wrote {text!r}, reading that gives {ours} and not {values}"
    return "" if same(key, values, theirs) else f"typed {typed!r} for {key}: wrote {text!r}, ssh says {theirs}"


@since(8, 7)  # older ones split a line differently, without single quotes or comments at the end
class LineTests(unittest.TestCase):
    """What the random lines found, so that it stays found."""

    def test_lines_ssh_reads_in_its_own_way(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            for line, key in (('"User"=bob', "User"), ('"User" = bob', "User"), ('"Port" =2200', "Port"),
                              ("ProxyJump bastion#note", "ProxyJump"), ("ProxyJump=a,b #note", "ProxyJump"),
                              ('"ProxyJump"=x', "ProxyJump"), ('Po"rt"=22', "Port")):
                with self.subTest(line):
                    text = f"Host x\n    {line}\n"
                    theirs = ssh_says(d, text, key)
                    doc = m.Document.from_bytes(text.encode())
                    ours = m.get_values(doc.blocks()[-1], key.lower())
                    if theirs is None:
                        continue  # then the form says so
                    self.assertEqual(ours, theirs)
                    self.assertEqual(doc.to_bytes().decode(), text)


@since(8, 7)  # older ones split a line differently, without single quotes or comments at the end
class RandomTests(unittest.TestCase):
    def test_we_read_and_write_what_ssh_reads(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "300"))
        bad: list[str] = []
        with tempfile.TemporaryDirectory() as d:
            for seed in range(first, first + seeds):
                for one in (read, written):
                    result = one(d, random.Random(seed))
                    if result:
                        bad.append(f"seed {seed}: {result}")
        if os.environ.get("SHOW"):
            for one_bad in sorted(bad, key=len)[:int(os.environ["SHOW"]) * 10]:
                print(f"BAD {one_bad}")
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n".join(sorted(bad, key=len)[:10]))


if __name__ == "__main__":
    unittest.main()
