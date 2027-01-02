"""Random odd configs, pastes and histories through what reads them. Nothing may raise. SEEDS=20000 for more of them."""
from __future__ import annotations

import os
import random
import tempfile
import traceback
import unittest

from helpers import load, write

m = load()

PATTERNS = ["a", "b", "a.x", "*", "*.x", "a*", "?", "!a", "!*.x", "web??", "x y", '"q q"', "", "#x", "[a]", "a,b", "-x", "%h",
            "${HOME}", "u@h", "\u4e16", "=", "#", "a" * 70]
VALUES = ["u", "%h", "%n.x", "%%", "%z", "%", "${HOME}", "${NOPE}", "${", "none", '"', "'", '"a b"', "\\", "#c", "a #c",
          "=x", "0", "-1", "99999", "1w2d", "a,b", "+x", "-x", "^x", "u@h:22", "ssh://h", "[::1]:2", "2000 x:1", "x:y:z",
          "/tmp/%C", "~/k", "~nobody/k", "nc %h %p", "yes", "no", "ask", "\u4e16", "*", "!x", "x" * 300]
KEYS = ["HostName", "User", "Port", "IdentityFile", "CertificateFile", "ProxyJump", "ProxyCommand", "ControlPath",
        "ControlMaster", "ControlPersist", "LocalForward", "RemoteForward", "DynamicForward", "SendEnv", "SetEnv",
        "UserKnownHostsFile", "GlobalKnownHostsFile", "KnownHostsCommand", "LocalCommand", "PermitLocalCommand",
        "RemoteCommand", "ForwardAgent", "IdentityAgent", "HostKeyAlias", "CanonicalizeHostname", "CanonicalDomains",
        "IgnoreUnknown", "AddKeysToAgent", "RekeyLimit", "StreamLocalBindMask", "ConnectTimeout", "Ciphers", "Tag",
        "NotAnOption", '"User"', '"', "Include"]


def lines(rng: random.Random, d: str, depth: int) -> str:
    """A file, mostly blocks with settings in them."""
    out = []
    for _ in range(rng.randint(0, 12)):
        kind = rng.random()
        if kind < 0.25:
            out.append(rng.choice(["Host ", "Host=", "host\t"]) + " ".join(rng.choice(PATTERNS) for _ in range(rng.choice([1, 1, 1, 2, 3]))))
        elif kind < 0.33:
            out.append("Match " + rng.choice(["all", "host a", "originalhost *.x", "user u", "!host b", "final all", "canonical",
                                              "localuser x", "tagged t", "host", "nonsense", "host a exec true"]))
        elif kind < 0.4:
            out.append(rng.choice(["", "# a", "#### g ####", "#### end of g ####", "#Host old", "#  User u", "  # %h ${X}"]))
        elif kind < 0.47 and depth < 2:
            out.append("Include " + rng.choice([f"{d}/inc{depth}", f"{d}/inc*", f"{d}/nope", f"{d}/%h", "${NOPE}/x", "~nobody/x", '"']))
        else:
            out.append(rng.choice(["    ", "", "\t"]) + rng.choice(KEYS) + rng.choice([" ", " ", "=", " = "]) + " ".join(
                rng.choice(VALUES) for _ in range(rng.choice([1, 1, 1, 2]))))
    eol = rng.choice(["\n", "\n", "\r\n"])
    return eol.join(out) + eol * (rng.random() < 0.9)


def open_it(d: str, seed: int) -> None:
    """What sshcfg does with a config before and right after it shows the list, but for asking ssh about it."""
    rng = random.Random(seed)
    for n in (0, 1):
        write(f"{d}/inc{n}", lines(rng, d, n + 1))
    write(f"{d}/config", lines(rng, d, 0))
    with open(f"{d}/config", "rb") as f:
        doc = m.Document.from_bytes(f.read())
    sources = m.load_includes(doc, d)[0]
    docs = [doc] + [s.doc for s in sources]
    for one in docs:
        m.token_hosts(docs, rng.choice([1, 3, 100]))
        one.blocks()
        m.split_parts(one)
        m.group_titles(one)
        m.find_mistakes(one, [s for s in sources if s.doc is not one], set())
    m.host_rows(doc, sources)
    names = m.every_name(doc, sources)
    ledger = m.Ledger(doc, sources)
    for name in names:
        ledger.gets(name)
    for find in (m.find_beaten, m.find_passed):
        find(doc, sources, lambda one: "a file")
    own = [b for b in doc.blocks() if b.kind == "host"]
    if own:
        picked = {b.index for b in rng.sample(own, min(len(own), rng.choice([1, 2])))}
        m.common_settings([b for b in own if b.index in picked] * 2)
        try:
            plan = m.MovePlan(doc, picked)
            at = rng.choice(plan.places())
            plan.take(at)
            m.OrderCheck(doc, sources).changes(plan.order(at), picked)
            m.FarCheck(doc, d, m.read_document, [b for b in own if b.index in picked])
        except ValueError:
            pass  # it says it can't go there


WORDS = ["ssh", "scp", "sftp", "ssh-copy-id", "sshpass", "-p", "-o", "-i", "-J", "-L", "-R", "-D", "-l", "-F", "-w", "-t",
         "--", "-", "-p22", "-oPort=", "=", "a@", "@b", "u@h", "h:", ":22", "[::1]", "ssh://", "sftp://u@[h]:1/p", "%", "%h",
         "$X", "${", "$(", "`", "'", '"', "\\", "|", ";", "&&", ">", "2>", "<<", "#", "~", "*", "{a,b}", "\n", "\t", " ",
         " ", " ", " ", "x", "1", "99999999999999999999", "-1", "\u4e16", "\x00", "\x1b[31m", "Host", "none", "yes", "include=x"]


def junk(rng: random.Random) -> str:
    """Something like a command, mostly not one."""
    text = "".join(rng.choice(WORDS) + " " * rng.randint(0, 1) for _ in range(rng.randint(0, 12)))
    return rng.choice(["ssh ", "ssh ", "scp ", "sftp ", "ssh-copy-id ", "$ ssh ", ""]) + text


def paste_it(d: str, seed: int) -> None:
    """What a paste and the shell history go through."""
    rng = random.Random(seed)
    text = junk(rng)
    try:
        login = m.read_command(text)
    except ValueError:
        login = None  # it says why
    if login:
        doc = m.Document([])
        alias = m.suggest_alias(doc, login, set())
        try:
            m.add_login(doc, alias, login.options)
        except ValueError:
            pass
        login.text
    history = "\n".join(rng.choice(["", ": 1700000000:0;", "- cmd: ", "#1700000000\n", "  when: "]) + junk(rng) +
                        "\\" * (rng.random() < 0.1) for _ in range(rng.randint(0, 8)))
    name = rng.choice([".bash_history", ".zsh_history", "fish_history"])
    write(f"{d}/{name}", history.encode("utf-8", "surrogateescape") + bytes([rng.randrange(256)]) * (rng.random() < 0.3))
    m.read_history([f"{d}/{name}"])


class CrashTests(unittest.TestCase):
    """What the random configs found, so that it stays found."""

    def test_a_host_line_that_is_only_a_comment(self) -> None:
        # ssh takes it, as a block for nobody
        doc = m.Document.from_bytes(b"Host #web1\n    HostName 10.0.0.1\nHost a\n    HostName 10.0.0.1\n")
        m.find_mistakes(doc, [], set())


class RandomTests(unittest.TestCase):
    def test_nothing_raises(self) -> None:
        first = int(os.environ.get("FIRST", "0"))
        seeds = int(os.environ.get("SEEDS", "300"))
        bad: dict[str, str] = {}  # by the last line of the traceback, one of each is enough
        with tempfile.TemporaryDirectory() as d:
            for seed, one in ((s, f) for s in range(first, first + seeds) for f in (open_it, paste_it)):
                try:
                    one(d, seed)
                except Exception:
                    trace = traceback.format_exc()
                    where = " ".join(trace.strip().splitlines()[-4:])
                    bad.setdefault(where.rpartition('", ')[2], f"seed {seed}, {one.__name__}\n{trace}")
        if os.environ.get("SHOW"):
            for one in bad.values():
                print(f"BAD {one}")
        self.assertFalse(bad, f"{len(bad)} kinds\n\n" + "\n\n".join(list(bad.values())[:3]))


if __name__ == "__main__":
    unittest.main()
