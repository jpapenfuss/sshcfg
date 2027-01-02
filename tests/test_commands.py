"""Random ssh commands, to see if the host made from one does what the command did. SEEDS=5000 for more of them."""
from __future__ import annotations

import os
import random
import shlex
import subprocess
import tempfile
import unittest

from helpers import load, write

m = load()

# ssh says which name it was given, that's the one thing that has to differ
IGNORE = {"host"}
# what a flag that gets left out can change. -N without a tunnel goes too, and ssh doesn't ask for a terminal with it
LEFT_OUT = {"-n": {"stdinnull"}, "-v": {"loglevel"}, "-q": {"loglevel"}, "-N": {"sessiontype", "requesttty"},
            "-f": {"stdinnull", "forkafterauthentication"}}


def option(rng: random.Random, d: str) -> str:
    """One Keyword=value for -o."""
    n = rng.randint(2, 9)
    key = rng.choice([f"{d}/k1", f"{d}/k2", f"{d}/sp ace"])
    name, value = rng.choice([
        ("User", f"o{n}"), ("Port", f"{2000 + n}"), ("HostName", f"h{n}.lan"), ("HostName", "%h.lan"),
        ("Compression", rng.choice(["yes", "no"])), ("ForwardAgent", rng.choice(["yes", "no"])),
        ("ForwardX11", rng.choice(["yes", "no"])), ("RequestTTY", rng.choice(["yes", "no", "force", "auto"])),
        ("ConnectTimeout", rng.choice([str(n), "none"])), ("ServerAliveInterval", str(n)),
        ("StrictHostKeyChecking", rng.choice(["yes", "no", "accept-new"])),
        ("UserKnownHostsFile", rng.choice(["/dev/null", "/k/a /k/b", f"/k/{n}"])),
        ("SendEnv", rng.choice(["LANG", "LC_* TERM", f"V{n}"])), ("SetEnv", rng.choice([f"A={n}", f'B="x {n}"'])),
        ("IdentityFile", f'"{key}"'), ("IdentitiesOnly", "yes"), ("IdentityAgent", rng.choice(["none", "/tmp/a"])),
        ("ProxyJump", rng.choice(["none", f"j{n}", f"u@j{n}:22{n}"])), ("ProxyCommand", rng.choice(["none", "nc %h %p"])),
        ("LocalForward", f"{3000 + n} db:{n}"), ("RemoteForward", f"{4000 + n} db:{n}"), ("DynamicForward", f"{5000 + n}"),
        ("ControlMaster", rng.choice(["yes", "no", "auto", "ask"])), ("ControlPath", rng.choice(["none", f"/tmp/c{n}"])),
        ("AddressFamily", rng.choice(["any", "inet", "inet6"])), ("LogLevel", rng.choice(["QUIET", "DEBUG", "VERBOSE"])),
        ("GatewayPorts", rng.choice(["yes", "no"])), ("Ciphers", rng.choice(["aes256-ctr", "+aes128-cbc", "-aes128-ctr"])),
        ("GSSAPIAuthentication", rng.choice(["yes", "no"])), ("HostKeyAlias", f"alias{n}"),
        ("PreferredAuthentications", "publickey,password"), ("RemoteCommand", "uptime -p"), ("BindAddress", "10.0.0.1"),
    ])
    if rng.random() < 0.1:
        name = name.lower()
    return f"{name}{rng.choice(['=', '=', ' '])}{value}"


def command(rng: random.Random, d: str) -> list[str]:
    """The arguments of an ssh command."""
    groups: list[list[str]] = []
    key = rng.choice([f"{d}/k1", f"{d}/k2", f"{d}/sp ace"])
    for _ in range(rng.randint(0, 6)):
        n = rng.randint(2, 9)
        flag, value = rng.choice([
            ("p", f"{1000 + n}"), ("l", f"l{n}"), ("i", key), ("J", rng.choice([f"j{n}", f"u@j{n}:22{n}", "a,b"])),
            ("L", rng.choice([f"{3000 + n}:db:{n}", f"127.0.0.1:{3000 + n}:db:{n}", f"[::1]:{3000 + n}:[fe80::1]:{n}"])),
            ("R", rng.choice([f"{4000 + n}:db:{n}", f"*:{4000 + n}:db:{n}", f"{4000 + n}"])), ("D", f"{5000 + n}"),
            ("o", option(rng, d)), ("o", option(rng, d)), ("o", option(rng, d)), ("o", option(rng, d)),
            ("c", "aes256-ctr"), ("m", "hmac-sha2-512"), ("b", "10.0.0.2"), ("B", "lo"), ("S", rng.choice(["none", f"/tmp/s{n}"])),
            ("e", rng.choice(["~", "none", "^a"])), ("w", rng.choice(["0:1", "any", "3"])),
            *[(f, "") for f in "AaC46NTtXxYgMKkvqfn"],
        ])
        if not value:
            groups.append([f"-{flag}"])
        elif rng.random() < 0.3:
            groups.append([f"-{flag}{value}"])
        else:
            groups.append([f"-{flag}", value])
    # ssh lets single flags share a dash
    i = 0
    while i + 1 < len(groups):
        a, b = groups[i], groups[i + 1]
        if len(a) == 1 and len(a[0]) == 2 and a[0][1] in "AaC46NTtXxYgMKkv" and rng.random() < 0.2:
            groups[i:i + 2] = [[a[0] + b[0][1:], *b[1:]]]
        i += 1
    host = rng.choice(["web1", "10.0.0.5", "www.example.com", "fe80::1"])
    user = rng.choice(["", "", "deploy@"])
    target = user + host
    if rng.random() < 0.15:
        port = rng.choice(["", ":2200"])
        target = f"ssh://{user}[{host}]{port}" if ":" in host else f"ssh://{user}{host}{port}"
    groups.insert(rng.randint(0, len(groups)), [target])  # ssh takes flags behind the host too
    return [word for group in groups for word in group]


def meaning(args: list[str]) -> dict[str, list[str]] | None:
    """What ssh makes of them, None if it won't."""
    result = subprocess.run(["ssh", "-G", *args], capture_output=True, text=True, errors="replace", timeout=30)
    if result.returncode:
        return None
    out: dict[str, list[str]] = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition(" ")
        value = "yes" if (key, value) == ("compression", "UNKNOWN") else value  # how some builds print yes
        if key not in IGNORE:
            out.setdefault(key, []).append(value)
    return out


def compare(argv: list[str], d: str) -> tuple[str, str]:
    """("skip" | "refused" | "same" | "differs", what about it)."""
    config = f"{d}/made"
    want = meaning(["-F", "/dev/null", *argv])
    if want is None:
        return "skip", ""
    try:
        login = m.read_command("ssh " + shlex.join(argv))
        assert login, argv
        # the screen drops what this ssh doesn't have, before 8.7 that's SessionType
        options = {k: v for k, v in login.options.items() if k != "SessionType" or not m.option_hint(k)}
        doc = m.Document([])
        m.add_login(doc, "made", options)
    except ValueError as e:
        return "refused", str(e)
    text = doc.to_bytes().decode()
    write(config, text)
    got = meaning(["-F", config, "made"])
    if got is None:
        return "differs", f"ssh rejects\n{text}"
    may = set().union(*(LEFT_OUT.get(what.split()[0], set()) for what in login.dropped))
    if got.get("sessiontype") == ["none"] or len(options) < len(login.options):
        may = may | {"requesttty"}  # no session, or an ssh that can't be told so in a config
    for key in ("identityfile", "sendenv"):  # ssh lists one twice if it's named twice
        if key in want:
            want[key] = list(dict.fromkeys(want[key]))
    bad = [f"{k}: command {want.get(k)}, host {got.get(k)}"
           for k in sorted((set(want) | set(got)) - may) if want.get(k) != got.get(k)]
    if bad:
        return "differs", "\n".join(bad + [text, f"left out: {login.dropped}"])
    return "same", ""


class FlagTests(unittest.TestCase):
    def test_a_none_that_gives_way(self) -> None:
        """ssh passes over some, so what comes after still counts."""
        with tempfile.TemporaryDirectory() as d:
            for first, then in (("ConnectTimeout none", "ConnectTimeout 3"), ("ServerAliveInterval none", "ServerAliveInterval 3"),
                                ("ForwardX11Timeout none", "ForwardX11Timeout 3"), ("ProxyJump none", "ProxyCommand nc %h %p"),
                                ("ProxyCommand none", "ProxyJump j"), ("User none", "User u")):
                with self.subTest(first):
                    kind, why = compare(["-o", first, "-o", then, "web1"], d)
                    self.assertEqual(kind, "same", why)

    def test_flags_that_add_up(self) -> None:
        """-t and -M change their meaning when repeated, and not just once."""
        with tempfile.TemporaryDirectory() as d:
            for argv in ("-t", "-tt", "-ttt", "-tttt", "-M", "-MM", "-MMM", "-o RequestTTY=force -t", "-T -t", "-tT"):
                with self.subTest(argv):
                    kind, why = compare([*argv.split(), "web1"], d)
                    self.assertEqual(kind, "same", why)


class RandomTests(unittest.TestCase):
    def test_host_does_what_the_command_did(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "150"))
        counts: dict[str, int] = {}
        bad: list[str] = []
        with tempfile.TemporaryDirectory() as d:
            for name in ("k1", "k2", "sp ace"):
                write(f"{d}/{name}", "not a key\n")
                os.chmod(f"{d}/{name}", 0o600)
            for seed in range(first, first + seeds):
                argv = command(random.Random(seed), d)
                kind, why = compare(argv, d)
                counts[kind] = counts.get(kind, 0) + 1
                if kind == "differs":
                    bad.append(f"seed {seed}: ssh {shlex.join(argv)}\n{why}")
                if kind == "refused" and os.environ.get("REFUSED"):
                    print(f"REFUSED {seed}: ssh {shlex.join(argv)}\nWHY {why}")
        if os.environ.get("REFUSED"):
            print(counts)
        self.assertFalse(bad, f"{len(bad)} of {seeds}\n\n" + "\n\n".join(bad[:int(os.environ.get("SHOW", "5"))]))


if __name__ == "__main__":
    unittest.main()
