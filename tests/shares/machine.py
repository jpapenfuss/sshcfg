"""One of two.py's machines: sshcfg sessions in this container, on the share it mounted, one order a line on stdin.

An order is a JSON list, the name of one of the functions below and its arguments. The answer is a line of JSON too.
Only for the container, see Dockerfile.
"""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from helpers import Tui, load  # noqa: E402

CONFIG = sys.argv[1]
HOME = "/tmp/home"
sessions: dict[str, Tui] = {}
leases: list[Any] = []


def start(name: str) -> None:
    """An sshcfg under that name. They all share a home folder, like two windows would."""
    os.makedirs(HOME + "/bin", exist_ok=True)
    sessions[name] = Tui(CONFIG, HOME, HOME + "/bin")


def tui(name: str, method: str, *args: Any) -> Any:
    """Call a method of that session."""
    return getattr(sessions[name], method)(*args)


def kill(name: str) -> None:
    """A crash: no chance to tidy anything up."""
    sessions.pop(name).close()  # SIGKILL, if it's still running


def reset() -> None:
    """Forget every session and what it left at home."""
    for name in list(sessions):
        kill(name)
    for lease in leases:
        lease.end()
    leases.clear()
    for folder, _, files in os.walk(HOME + "/state"):
        for file in files:
            os.unlink(os.path.join(folder, file))


def take(at: float) -> bool:
    """Try to get the lease at that time, as the other machine does at the same one. Whether we did."""
    m = load()
    folder, name = os.path.split(CONFIG)
    time.sleep(max(at - time.time(), 0))
    try:
        leases.append(m.Lease.take(os.path.join(folder, f".{name}.sshcfg.lock")))
    except m.Held:
        return False
    return True


def drop() -> None:
    """Let go of what take() got."""
    while leases:
        leases.pop().end()


for line in sys.stdin:
    what, *args = json.loads(line)
    try:
        answer = {"value": {f.__name__: f for f in (start, tui, kill, reset, take, drop)}[what](*args)}
    except (AssertionError, OSError) as e:
        answer = {"error": str(e)}
    print(json.dumps(answer), flush=True)
