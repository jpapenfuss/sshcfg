"""Real logins: drives the built sshcfg with a real ssh against real servers. Only for the container, see Dockerfile.

The other tests have a fake ssh for everything that connects.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Callable

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from helpers import Tui  # noqa: E402

if not os.path.exists("/.dockerenv"):
    sys.exit("Only in the container, it changes ~/.ssh.")
HOME = os.path.expanduser("~")
CONFIG = HOME + "/.ssh/config"
os.makedirs(HOME + "/.ssh", mode=0o700, exist_ok=True)
os.makedirs(HOME + "/empty", exist_ok=True)
t = Tui(CONFIG, HOME, HOME + "/empty", USER="me")


def go(row: str, keys: str = "\r", expect: str | None = None) -> None:
    """Walk to a row, down and then up, and press something there."""
    for step in ["\x1bOB"] * 50 + ["\x1bOA"] * 50:
        if f"> {row}" in t.redraw():
            t.send(keys, expect)
            return
        t.send(step)
    raise AssertionError(f"no row {row}")


def read_config() -> str:
    """What's saved."""
    with open(CONFIG) as f:
        return f.read()


def shell(command: str, says: str) -> None:
    """Run something in the session that's open, and leave it."""
    t.send(command + "\r", says)
    time.sleep(6)  # sshcfg waits for a key after a shorter one
    t.send("exit\r", "q quit")


def paste() -> None:
    t.wait_for("No hosts yet")
    t.send("a", "New host")
    t.send("ssh -p 2222 deploy@127.0.0.1\r", "Alias for")
    t.send("\x15web1\r", "Added web1")
    t.send("\x1b", "q quit")
    t.send("s", "Save these changes?")
    t.send("y", "Saved")
    assert "Host web1\n    HostName 127.0.0.1\n    User deploy\n    Port 2222\n" in read_config(), read_config()


def password() -> None:
    t.send("\r", "continue connecting")
    t.send("yes\r", "password:")
    t.send("sesame\r", "$")
    shell("echo in-$((40+2))-$USER", "in-42-deploy")


def tested(alias: str, says: str) -> Callable[[], None]:
    """A step that tests one host."""
    def work() -> None:
        go(alias, "t", "Esc back")
        t.wait_for(says, 40)
        t.send("\x1b", "q quit")
    return work


def new_key() -> None:
    go("web1", "y", "New key")  # there's none yet
    if "File name" not in t.redraw():
        go("New key")
    t.wait_for("File name")
    t.send("\r", "Type of key")
    t.send("\r", "Comment")
    t.send("\r", "Enter passphrase")
    t.send("\r", "again")
    t.send("\r", "Install a key on web1")
    t.send("i", "password:")
    t.send("sesame\r", "c check it")
    t.send("c", "Use id_web1 for web1")
    t.send("y", "q quit")
    there = subprocess.run(["sudo", "cat", "/home/deploy/.ssh/authorized_keys"], capture_output=True, text=True).stdout
    assert there.count("ssh-ed25519") == 1, there
    t.send("sy", "Saved")
    assert "IdentityFile ~/.ssh/id_web1\n" in read_config(), read_config()


def by_key() -> None:
    go("web1", "\r", "$")
    shell("echo by-$((1+1))-key", "by-2-key")


def jump() -> None:
    t.send("a", "New host")
    t.send("ssh -J web1 -i ~/.ssh/id_web1 -p 2223 deploy@127.0.0.2\r", "Alias for")
    t.send("\x15inner\r", "Added inner")
    t.send("\x1b", "q quit")
    t.send("sy", "Saved")
    go("inner", "\r", "continue connecting")
    t.send("yes\r", "$")
    shell("echo $SSH_CONNECTION | cut -d' ' -f3,4", "127.0.0.2 2223")


def refused() -> None:
    t.send("a", "New host")
    t.send("ssh -p 9 deploy@127.0.0.1\r", "Alias for")
    t.send("\x15down\r", "Added down")
    t.send("\x1b", "q quit")
    t.send("sy", "Saved")
    go("down", "\r", "w to find out why")
    t.send("w", "Find out why?")
    t.send("y", "refused")
    t.send("\x1b", "q quit")


def leave() -> None:
    t.send("q")
    assert t.wait_exit() == 0
    left = [n for n in os.listdir(HOME + "/.ssh") if "sshcfg" in n]
    assert not left, left


for what, work in (
        ("paste a command and save", paste), ("log in with a password", password), ("the test says it asks", tested("web1", "needs a password")),
        ("make a key, install it, use it", new_key), ("log in with the key", by_key), ("the test says it works", tested("web1", "works")),
        ("through a jump host", jump), ("test that too", tested("inner", "works")), ("why it's refused", refused), ("quit", leave)):
    try:
        work()
    except AssertionError as e:
        sys.exit(f"FAIL  {what}\n{e}\n" + "\n".join(filter(None, t.lines())))
    print(f"ok    {what}", flush=True)
