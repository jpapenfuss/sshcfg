"""A config on a real network share: saving, a crash, two people, somebody else's edit, and a server that goes away.

Only for the container, see Dockerfile. shares.py nfs|squash|smb. squash is NFS that gives every file to one user.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from typing import Callable

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from helpers import Tui  # noqa: E402

if not os.path.exists("/.dockerenv"):
    sys.exit("Only in the container, it empties the share.")
KIND = sys.argv[1]
SHARE, SERVER = ("/mnt/smb", "smbd") if KIND == "smb" else ("/mnt/nfs", "ganesha.nfsd")
CONFIG = SHARE + "/config"
TEXT = "Host a\n  HostName 10.0.0.1\n  Port 1\n\nHost b\n  User x\n"
failed: list[str] = []


def check(what: str, good: bool, seen: str = "") -> None:
    """Print how one thing went, with what there was to see if it didn't."""
    print(f"{KIND:7} {what:52} {'ok' if good else 'FAILED' + chr(10) + seen}", flush=True)
    if not good:
        failed.append(what)


def text() -> str:
    """The config as it is on the share."""
    with open(CONFIG) as f:
        return f.read()


def session(who: str = "me") -> Tui:
    """An sshcfg for somebody with a home folder of their own, up to the host list or a question."""
    home = f"/tmp/home-{who}"
    os.makedirs(home + "/bin", exist_ok=True)
    return Tui(CONFIG, home, home + "/bin")


def edit(t: Tui, port: str) -> None:
    """Give the first host another port, without saving."""
    t.wait_for("q quit")
    t.send("e", "Esc back")
    t.send("/port\r", "n next")
    t.send("\r", "Enter accept")
    t.send(f"\x15{port}\r", "unsaved changes")
    t.send("\x1b", "q quit")


def save(t: Tui) -> None:
    t.send("s", "Save these changes?")
    t.send("y")
    t.wait_for("Saved", 40)


def saving() -> None:
    t = session()
    edit(t, "22")
    save(t)
    t.send("q")
    t.wait_exit()
    check("a save", "Port 22" in text() and "User x" in text(), text())
    left = [n for n in os.listdir(SHARE) if n != "config" and ".bak-" not in n]
    check("leaves nothing but a backup", not left, str(left))


def crash() -> None:
    t = session()
    edit(t, "33")
    os.kill(t.pid, signal.SIGKILL)
    t.close()
    t = session()
    t.wait_for("c continue")
    t.send("c", "are back")
    save(t)
    t.close()
    check("edits of a crashed session come back", "Port 33" in text(), text())


def two() -> None:
    first, second = session(), None
    edit(first, "44")
    try:
        second = session("other")
        second.wait_for("is editing")
        check("a second session hears who's editing", True)
    finally:
        if second:
            second.close()
    save(first)
    first.close()
    check("and doesn't get in the way of the first", "Port 44" in text(), text())


def meanwhile() -> None:
    t = session()
    edit(t, "55")
    with open(CONFIG, "a") as f:
        f.write("\nHost theirs\n  Port 9\n")
    time.sleep(3.5)  # NFS keeps what it knows about a file for 3 seconds
    t.send("j", "changed on disk")
    t.send("k", "q quit")
    save(t)
    t.close()
    check("somebody else's edit and ours both end up in it", "Port 55" in text() and "Host theirs" in text(), text())


def away() -> None:
    t = session()
    edit(t, "66")
    servers = subprocess.run(["pgrep", "-x", SERVER], capture_output=True, text=True).stdout.split()
    subprocess.run(["sudo", "kill", "-STOP", *servers], check=True)
    try:
        t.send("j")
        time.sleep(5)
    finally:
        subprocess.run(["sudo", "kill", "-CONT", *servers], check=True)
    t.redraw()
    save(t)
    t.send("q")
    t.close()
    check("a server that's gone for 5 seconds costs nothing", "Port 66" in text(), text())
    t = session()
    t.wait_for("q quit")
    seen = t.redraw()
    t.close()
    check("and nobody is locked out after that", "editing" not in seen and "nsaved" not in seen, seen)


def run(what: Callable[[], None]) -> None:
    """One of the above, from a fresh share."""
    for name in os.listdir(SHARE):
        os.unlink(f"{SHARE}/{name}")
    for who in "me", "other":
        shutil.rmtree(f"/tmp/home-{who}", ignore_errors=True)
    with open(CONFIG, "w") as f:
        f.write(TEXT)
    try:
        what()
    except (AssertionError, OSError) as e:
        check(what.__name__, False, str(e))


for each in saving, crash, two, meanwhile, away:
    run(each)
sys.exit(f"{len(failed)} failed" if failed else 0)
