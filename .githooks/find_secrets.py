"""Stops a commit or a push with something in it that looks like a credential or an SSH key.

find_secrets.py commit, or find_secrets.py push REMOTE with what git tells a pre-push hook on stdin.
"""
from __future__ import annotations

import base64
import re
import subprocess
import sys
from typing import Iterator

MARK = b"not-a-secret"  # on the same line, for what only looks like one
DATA = rb"[A-Za-z0-9+/]{40}"
# some of our tests write key headers with nothing behind them, so a key needs its insides too
LOOKS_LIKE = [(what, re.compile(rx)) for what, rx in (
    ("private key", rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----(?s:.{0,300}?)" + DATA),
    ("private key", rb"b3BlbnNzaC1rZXktdjE[A-Za-z0-9+/]{20}"),  # any OpenSSH one starts like that
    # a whole key file in base64, that's how they get into CI settings
    ("private key", b"|".join(re.escape(base64.b64encode(b"-----BEGIN " + kind + b"PRIVATE KEY")[:28 if kind else 24])
                              for kind in (b"", b"RSA ", b"EC ", b"DSA ", b"OPENSSH ", b"ENCRYPTED "))),
    ("PuTTY private key", rb"PuTTY-User-Key-File-\d(?s:.{0,3000}?)Private-Lines: \d+\s+" + DATA),
    ("public key", rb"\b(?:ssh-|ecdsa-sha2-|sk-)[\w@.-]+ +AAAA" + DATA),
    ("AWS key", rb"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", rb"\bgh[pousr]_[A-Za-z0-9]{30}|\bgithub_pat_\w{30}"),
    ("GitLab token", rb"\bglpat-[\w-]{20}"),
    ("API key", rb"\bsk-(?:ant|proj|svcacct|admin)-[\w-]{20}|\bsk-[A-Za-z0-9]{32}|\b[rs]k_live_\w{20}"),
    ("Google key", rb"\bAIza[\w-]{35}"),
    ("Slack token", rb"\bxox[abeoprs]-[\w-]{10}|hooks\.slack\.com/services/T\w+/B\w+/\w{20}"),
    ("package registry token", rb"\bnpm_[A-Za-z0-9]{36}|\bpypi-AgE[\w-]{40}"),
    ("JSON web token", rb"\beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8}"),
    # these want a letter and a digit, and nothing that gets filled in. Or half of our strings would do
    ("password in a URL", rb"://[^\s/:@\"'{}$<>]+:(?=[^\s/@]*\d)[^\s/@\"'{}$<>]{6,}@"),
    ("credential", rb"(?i)(?:password|passwd|passphrase|secret|token|api_?key|access_?key)\w*[\"']?\s*[:=]\s*[\"']"
                   rb"(?=[^\"'\s]*\d)(?=[^\"'\s]*[a-z])[^\"'\s{}$<>]{8,}[\"']"),
    # without quotes, like in YAML and ini files. Not a name from the code
    ("credential", rb"(?im)^[ \t]*(?:- )?[\w.-]*(?:password|passwd|passphrase|secret|token|api[_-]?key|access[_-]?key)[ \t]*[:=][ \t]*"
                   rb"(?![a-z_]+\d{0,2}[ \t\r]*$|[a-z_]\w*(?:\.\w+)+[ \t\r]*$)(?=\S*\d)(?=\S*[a-z])[^\s\"'{}$<>()\[\],]{8,}[ \t\r]*$"),
    ("credential", rb"(?i)\bAuthorization[\"']?\s*[:=]\s*[\"']?(?:Bearer|Basic|token)\s+(?=[\w.~+/=-]*\d)[\w.~+/=-]{16,}"),
    ("password", rb"\bsshpass\s+-p\s*[\"']?(?=[^\s\"']*\d)(?=[^\s\"']*[A-Za-z])[^\s\"'{}$<>]{6,}"),
    ("credential", rb"(?m)^\s*(?:export )?[A-Z_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|ACCESS_?KEY)[A-Z_]*="
                   rb"(?=\S*\d)(?=\S*[A-Za-z])[^\s\"'{}$<>()]{8,}"))]
NAMES = re.compile(r"(?:^|/)(?:id_(?:rsa|dsa|ecdsa|ed25519|xmss)(?:_sk)?|\.env(?!\.example$|\.sample$)(?:\..+)?|\.netrc|\.pgpass"
                   r"|[^/]+\.(?:pem|ppk|p12|pfx|jks|keystore|kdbx))$")


def git(*args: str, given: bytes | None = None) -> bytes:
    """What a git command prints. If it fails so do we, and nothing gets through."""
    return subprocess.run(["git", *args], input=given, stdout=subprocess.PIPE, check=True).stdout


def secrets(data: bytes) -> Iterator[tuple[int, str]]:
    """The line numbers that look bad and what's there, but not the secret. That would end up in some log."""
    found: dict[int, str] = {}
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):  # Windows likes to save text like that
        data = data.decode("utf-16", "replace").encode()
    lines = data.split(b"\n")
    for what, rx in LOOKS_LIKE:
        hit = rx.search(data)
        while hit:
            line = data.count(b"\n", 0, hit.start()) + 1
            end = hit.end()
            if MARK not in lines[line - 1]:
                found.setdefault(line, what)
            else:  # the mark is for its own line, and the match may have run into a real one further down
                end = data.find(b"\n", hit.start()) + 1
            hit = rx.search(data, end) if end else None
    yield from sorted(found.items())


def staged() -> Iterator[tuple[str, bytes]]:
    """Path and contents of all that's about to be committed. That's not always what's on the disk."""
    for path in git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z").split(b"\0")[:-1]:
        name = path.decode(errors="surrogateescape")
        yield name, git("cat-file", "blob", f":{name}")


def pushed(remote: str, updates: str) -> Iterator[tuple[str, bytes]]:
    """Every version of every file, and every message, in commits the remote doesn't have. Taking a key out in a later
    commit doesn't take it out of the history."""
    new = [ref.split()[1] for ref in updates.splitlines() if ref.split()[1].strip("0")]  # all zeros deletes a branch
    if not new:
        return
    # an unknown remote excludes nothing, then it all gets looked at
    limits = [*new, "--not", f"--remotes={remote}"]
    for line in git("rev-list", *limits).split():
        yield f"message of {line[:9].decode()}", git("log", "-1", "--format=%B", line.decode())
    listed = [ln.partition(b" ") for ln in git("rev-list", "--objects", *limits).splitlines()]
    kinds = git("cat-file", "--batch-check=%(objecttype)", given=b"".join(sha + b"\n" for sha, _, _ in listed)).split()
    for (sha, _, path), kind in zip(listed, kinds):
        if kind == b"blob":
            yield path.decode(errors="surrogateescape"), git("cat-file", "blob", sha.decode())
        elif kind == b"tag":
            yield f"message of tag {sha[:9].decode()}", git("cat-file", "tag", sha.decode())


def main() -> int:
    """Returns the exit code, 1 stops git."""
    push = sys.argv[1] == "push"
    bad = []
    for name, data in pushed(sys.argv[2], sys.stdin.read()) if push else staged():
        if NAMES.search(name):
            bad.append(f"{name}: a file like that holds a secret")
        bad += [f"{name}:{line}: {what}" for line, what in secrets(data)]
    if not bad:
        return 0
    print(f"This {'push' if push else 'commit'} has what looks like a credential or a key in it:", file=sys.stderr)
    for line in dict.fromkeys(bad):
        print("  " + ascii(line)[1:-1], file=sys.stderr)
    print("Take it out" + (" of the commits, a new one on top isn't enough" if push else "") + ". If it isn't one, write "
          + MARK.decode() + " on that line.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
