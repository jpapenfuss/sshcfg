"""Fills a home folder with a config that includes lots of small files of every kind. python3 make_files.py HOME [FILES]

What a team's dotfiles, Ansible and a few tools leave behind together: files with one host or none, nested ones,
read-only ones, links, other line endings. ssh has to accept all of it.
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Callable


def one(n: int, text: str = "") -> str:
    """A host of its own for file n."""
    return f"Host box{n:04}\n  HostName 10.{n >> 8 & 255}.{n & 255}.1\n  User {('deploy', 'ops', 'root')[n % 3]}\n{text}"


# by what's odd about them. Each gets its number and returns the text
KINDS: dict[str, Callable[[int], str]] = {
    "plain": one,
    "five": lambda n: "\n".join(f"Host box{n:04}-{i}\n  HostName 10.{n >> 8 & 255}.{n & 255}.{i}\n" for i in range(5)),
    "groups": lambda n: f"#### Site {n} ####\n\n{one(n)}\n#### Lab {n} ####\n\nHost lab{n:04}\n  Port 2222\n",
    "windows": lambda n: one(n).replace("\n", "\r\n"),
    "no end": lambda n: one(n).rstrip("\n"),
    "read-only": one,
    "for all to read": one,
    "generated": lambda n: "# Ansible managed: do not edit\n\n" + one(n),
    "link": one,
    "empty": lambda n: "",
    "comments": lambda n: f"# nothing here yet, see ticket {n}\n#Host box{n:04}\n#  Port 1\n",
    "match": lambda n: one(n) + f"\nMatch host box{n:04} user nobody\n  Port 2200\n",
    "wildcard": lambda n: one(n) + f"\nHost box{n:04}* !box{n:04}-0\n  ServerAliveInterval {n % 90 + 1}\n",
    "note": lambda n: f"# rack {n}, ask Sam\n# before rebooting\n" + one(n, "  #Port 2222\n"),
    "nested": lambda n: f"Include sub/{n:04}.conf\n\n" + one(n),
    "latin-1": lambda n: "# B\udcfcro\n" + one(n),
    "shared": lambda n: f"Host box{n:04}-a box{n:04}-b\n  User deploy\n\nHost box{n:04}-a\n  Port 1\n\nHost box{n:04}-b\n  Port 2\n",
    "through": lambda n: one(n, "  ProxyJump box0000\n  IdentityFile ~/.ssh/id_team\n"),
}


def main() -> None:
    """Make the files and a config that gets to them in different ways."""
    home, files = os.path.realpath(sys.argv[1]), int((sys.argv[2:] + ["1000"])[0])
    os.umask(0o077)
    folder = home + "/.ssh"
    if os.path.exists(folder + "/config"):
        sys.exit(f"{folder}/config is there already, use an empty folder")
    for name in "conf.d", "team stuff", "sub", "elsewhere":
        os.makedirs(f"{folder}/{name}", exist_ok=True)
    kinds = list(KINDS)
    for n in range(files):
        kind = kinds[n % len(kinds)]
        # every fifth is in a folder with a space in its name
        path = f"{folder}/{'team stuff' if n % 5 == 4 else 'conf.d'}/{n:04}.conf"
        real = f"{folder}/elsewhere/{n:04}" if kind == "link" else path
        with open(real, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(KINDS[kind](n))
        if kind == "link":
            os.symlink(real, path)
        if kind == "nested":
            with open(f"{folder}/sub/{n:04}.conf", "w") as f:
                f.write(f"Host deep{n:04}\n  HostName 10.9.{n >> 8}.{n & 255}\n")
        os.chmod(real, {"read-only": 0o400, "for all to read": 0o644}.get(kind, 0o600))
    with open(f"{folder}/only", "w") as f:
        f.write("Host only-here\n  Port 7\n")
    with open(folder + "/config", "w") as f:
        f.write('Include conf.d/*.conf\nInclude "team stuff/*.conf"\nInclude not-there.conf nothing.d/*\n\n'
                "Host mine\n  HostName 10.0.0.1\n\nHost only-*\n  Include only\n\nHost *\n  User nobody\n")
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", folder + "/id_team"], check=True)
    print(f"{files} files in {folder}")


if __name__ == "__main__":
    main()
