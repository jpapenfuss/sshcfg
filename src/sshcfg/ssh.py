"""Running ssh -G without it touching the network."""
from __future__ import annotations

import os
import re
import subprocess
from contextlib import suppress
from functools import lru_cache
from typing import Container, Mapping

from .text import *

# --- running ssh ---

SSH_TIMEOUT = 5  # CanonicalizeHostname can sit in DNS


class NotChecked(Exception):
    """ssh didn't get to judge the config, so it may be fine or not. The message says why."""


NO_SHELL = "/dev/null"


def _ssh_g(args: list[str], commands: bool = False, tty: bool = False, more: Mapping[str, str] = {}) -> subprocess.CompletedProcess[str]:
    """Run ssh -G, which prints settings and never connects. args go after -G.

    commands lets it run Match exec. tty leaves out our -T, which would hide what RequestTTY says.
    more is for its environment. Raises NotChecked if it takes too long, OSError if it won't start.
    """
    # ssh hands Match exec to $SHELL and dies if it can't, so nothing runs even if a file changed after the scan
    env = {**os.environ, **more, **({} if commands else {"SHELL": NO_SHELL})}
    # -T or it moans about stdin not being a terminal. It also overrides RequestTTY, tty is for when that matters
    ssh = subprocess.Popen(["ssh"] + ([] if tty else ["-T"]) + ["-G"] + args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, errors="replace", env=env)
    try:
        out, err = ssh.communicate(timeout=SSH_TIMEOUT)
    except BaseException as e:
        ssh.kill()
        # run() would wait forever here, but stuck in the kernel (dead network drive) even kill -9 has to wait
        with suppress(subprocess.TimeoutExpired):
            ssh.wait(1)
        assert ssh.stdout and ssh.stderr  # we asked for pipes
        ssh.stdout.close()
        ssh.stderr.close()
        if isinstance(e, subprocess.TimeoutExpired):
            raise NotChecked(SSH_TOOK_TOO_LONG) from None
        raise
    # the 9.9 in macOS 15 has no name for yes there. It does for no, so that's what it means
    out = re.sub("^compression UNKNOWN$", "compression yes", out, flags=re.M)
    return subprocess.CompletedProcess(ssh.args, ssh.returncode, out, err)


CANONICAL = {"canonicalizehostname": "CanonicalizeHostname=no",
             "canonicalizepermittedcnames": "CanonicalizePermittedCNAMEs=none"}


@lru_cache(maxsize=None)
def _takes_no_cnames() -> bool:
    """Whether CanonicalizePermittedCNAMEs can be none. Not before OpenSSH 8.8 or so."""
    try:
        return _ssh_g(["-F", "/dev/null", "-o", CANONICAL["canonicalizepermittedcnames"], "--", "sshcfg-check"]).returncode == 0
    except (OSError, NotChecked):
        return False


def no_dns(written: Container[str]) -> tuple[str, ...]:
    """Arguments that keep ssh -G from asking DNS, nobody expects that from just looking.

    written are the options in the config. An old ssh may still ask if CanonicalizePermittedCNAMEs is one.
    """
    keys = ["canonicalizehostname"]
    if "canonicalizepermittedcnames" in written and _takes_no_cnames():
        keys.append("canonicalizepermittedcnames")
    return tuple(a for k in keys for a in ("-o", CANONICAL[k]))
