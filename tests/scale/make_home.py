"""Fills a home folder with far more hosts and keys than anybody has. python3 make_home.py HOME [HOSTS] [KEYS]

The keys are real, made here and good for nothing. Never put any in the repository.
"""
from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HOSTS_A_FILE = 200


def make_key(n: int, folder: str) -> str:
    """Make key n somewhere in ~/.ssh, and return its path. Most are alike, but there's one of everything."""
    where = folder if n % 4 else f"{folder}/keys/team{n // 100:03}"
    os.makedirs(where, mode=0o700, exist_ok=True)
    path = f"{where}/id_{n:05}"
    kind = ["-t", "rsa", "-b", "2048"] if n % 100 == 7 else ["-t", "ecdsa"] if n % 10 == 3 else ["-t", "ed25519"]
    subprocess.run(["ssh-keygen", "-q", *kind, "-N", "secret" if n % 9 == 0 else "", "-C", f"key{n}@scale", "-f", path], check=True)
    if n % 50 == 11:
        os.unlink(path + ".pub")
    return path


def host(n: int, keys: list[str], home: str) -> str:
    """The block for host n. Its key is one of keys, they get used by several once there are more hosts."""
    lines = [f"Host web{n:05} web{n:05}.dc{n % 40}.example.com", f"  HostName 10.{n >> 16}.{n >> 8 & 255}.{n & 255}"]
    if n % 3:
        lines.append(f"  User {('deploy', 'ops', 'root')[n % 7 % 3]}")
    if n % 5 == 0:
        lines.append(f"  Port {2200 + n % 50}")
    if n % 10 == 9:
        lines.append(f"  ProxyJump web{n - n % 10:05}")
    if n % 6:
        lines.append("  IdentityFile " + keys[n % len(keys)].replace(home, "~", 1))
    return "\n".join(lines) + "\n\n"


def main() -> None:
    """Make the keys, the config with its included files, and a known_hosts."""
    home = os.path.realpath(sys.argv[1])
    hosts, count = (int(n) for n in (sys.argv[2:4] + ["20000", "10000"][len(sys.argv[2:4]):]))
    os.umask(0o077)
    folder = home + "/.ssh"
    if os.path.exists(folder + "/config"):
        sys.exit(f"{folder}/config is there already, use an empty folder")
    os.makedirs(folder + "/conf.d", exist_ok=True)
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        keys = list(pool.map(lambda n: make_key(n, folder), range(count)))
    # half in the config itself, half in included files
    for start in range(0, hosts // 2, HOSTS_A_FILE):
        with open(f"{folder}/conf.d/{start // HOSTS_A_FILE:03}.conf", "w") as f:
            f.writelines(host(n, keys, home) for n in range(start, min(start + HOSTS_A_FILE, hosts // 2)))
    with open(folder + "/config", "w") as f:
        f.write("Include conf.d/*.conf\n\n")
        for n in range(hosts // 2, hosts):
            if n % 500 == 0:
                f.write(f"# --- Rack {n // 500} ---\n\n")
            f.write(host(n, keys, home))
        f.writelines(f"Host *.dc{n}.example.com\n  ServerAliveInterval {10 + n}\n\n" for n in range(40))
        f.write("Host *\n  User nobody\n  Compression yes\n")
    with open(keys[1] + ".pub") as pub, open(folder + "/known_hosts", "w") as f:
        key = " ".join(pub.read().split()[:2])
        f.writelines(f"10.{n >> 16}.{n >> 8 & 255}.{n & 255} {key}\n" for n in range(hosts))
    print(f"{hosts} hosts and {count} keys in {folder}")


if __name__ == "__main__":
    main()
