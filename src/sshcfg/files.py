"""Small things for touching files with care."""
from __future__ import annotations

import errno
import os
import shutil
import tempfile

from .screen import tilde
from .text import *

# --- saving ---

def raw_lines(data: bytes) -> list[str]:
    """The lines as ssh sees them, without their endings. str.splitlines() also splits at a form feed and others."""
    lines = data.decode("utf-8", "surrogateescape").split("\n")
    return [ln[:-1] if ln.endswith("\r") else ln for ln in (lines if lines[-1] else lines[:-1])]


def make_dirs(path: str) -> None:
    """os.makedirs() that lets nobody else in, also on the way there and whatever the umask."""
    old = os.umask(0o077)
    try:
        os.makedirs(path, exist_ok=True)
    finally:
        os.umask(old)


def true_path(path: str) -> str:
    """abspath() that goes where the kernel and ssh go: a .. behind a symlink is up from what the link points to."""
    at = "/"
    for part in os.path.join(os.getcwd(), path).split("/"):
        if part == "..":
            at = os.path.dirname(os.path.realpath(at) if os.path.islink(at) else at)
        elif part not in ("", "."):
            at = os.path.join(at, part)
    return at


def root_check(path: str) -> None:
    """OSError if we're root and there's a symlink on the way to path, or at the end, or if another user can change a
    folder on the way.

    Root can write wherever a link leads, and whoever can change the folder can put one there after we looked. So there's
    no judging which ones are fine. Only links right in / are, that's how the system itself is laid out, like /var on
    macOS. What doesn't exist yet is fine too.
    """
    if os.geteuid() != 0:
        return
    at, theirs = "/", ""
    parts = [p for p in os.path.join(os.getcwd(), path).split("/") if p not in ("", ".")]
    for n, part in enumerate(parts, 1):  # abspath() would drop a link in front of a ..
        top = at == "/"
        at = os.path.dirname(at) if part == ".." else os.path.join(at, part)
        try:
            if os.path.islink(at):
                if not top:
                    raise OSError(errno.ELOOP, IS_SYMLINK_AND_SSHCFG_DOESNT.format(at=tilde(at)))
                at = os.path.realpath(at)
            st = os.lstat(at)
        except FileNotFoundError:
            break
        if n < len(parts) and (st.st_uid != 0 or st.st_mode & 0o022):
            theirs = theirs or at
    if theirs:
        raise OSError(errno.EPERM, ANOTHER_USER_CAN_CHANGE.format(theirs=tilde(theirs)))


class ChangedOnDisk(Exception):
    """The live file isn't what the user agreed to replace. Nothing was saved."""


SCRATCH = ".made-by-sshcfg"  # in every folder scratch_dir() makes, the name alone could be somebody else's


def scratch_dir(prefix: str = "sshcfg-", where: str | None = None) -> str:
    """A private folder for copies ssh gets to read, None for the system's temp folder. The caller removes it."""
    folder = tempfile.mkdtemp(prefix=prefix, dir=where)
    try:
        with open(os.path.join(folder, SCRATCH), "wb"):
            pass
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)  # without the marker nobody would sweep it up
        raise
    return folder


def bad_permissions(path: str) -> bool:
    """ssh's own rule for the default config, it doesn't look at -F ones. Saving would quietly get around it."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return st.st_uid not in (0, os.getuid()) or bool(st.st_mode & 0o022)
