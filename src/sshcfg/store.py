"""The working copy of a config, the lease of whoever edits it, and saving, also several files in one go."""
from __future__ import annotations

import base64
import difflib
import errno
import fcntl
import glob
import hashlib
import json
import os
import pwd
import re
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager, suppress
from functools import lru_cache
from itertools import permutations
from typing import Callable, Container, Iterator, Literal, Mapping, NamedTuple, Sequence, Union

from .files import SCRATCH, ChangedOnDisk, make_dirs, raw_lines, root_check, true_path
from .includes import ssh_home
from .model import Document, is_concrete, split_args
from .screen import clean, tilde
from .text import *

# --- one at a time ---
#
# Several people or machines can share a config. While somebody has unsaved edits, a file next to it says who:
# .config.sshcfg.lock. Nobody else gets to edit until it's gone. It's readable for everybody, and works on network drives
# that have no locks. Its owner renews it every 30 seconds. Two minutes without that and the next one may take over, if
# they say so: that machine may only be asleep. So whoever wakes up has to get it back before they can save.

NO_LOCKS = (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOLCK, errno.ENOSYS, errno.EINVAL)  # what flock() says there


@lru_cache(maxsize=None)
def this_boot() -> str:
    """The same for every process that can see our process ids: this machine since it started. "" if we can't tell."""
    with suppress(OSError), open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
        return f"{f.read().strip()} {os.readlink('/proc/self/ns/pid')}"  # a container has its own ids
    with suppress(OSError, subprocess.SubprocessError):
        return subprocess.run(["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=5).stdout.strip()
    return ""


def started(pid: int) -> str:
    """When a process started, in whatever way this system says it. Tells it from a later one with the same id."""
    with suppress(OSError, IndexError), open(f"/proc/{pid}/stat", "rb") as f:
        return f.read().rpartition(b")")[2].split()[19].decode()
    with suppress(OSError, subprocess.SubprocessError):
        return subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=5, env={**os.environ, "LC_ALL": "C", "TZ": "UTC"}).stdout.strip()
    return ""


def running(pid: int, since: str) -> bool:
    """Whether that process is still there. since is what started() said about it, "" if it couldn't tell."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass  # somebody else's
    now = started(pid)
    return not now or not since or now == since


class Holder(NamedTuple):
    """What a lease says about who has it. Anybody may have written that, so clean() the names."""
    state: Literal["here", "silent", "gone"]
    user: str = ""
    machine: str = ""
    quiet: float = 0  # seconds since the last renewal, for a silent one
    token: str = ""  # of the working copies that go with it
    seen: tuple[bytes, int] = (b"", 0)  # what's in the file and when that was written, a renewal changes it
    running: bool = False  # its process is on this machine and still there, that beats any lock

    def who(self) -> str:
        """For the start of a sentence."""
        return ANOTHER_SSHCFG_OF_YOURS if self.user == user_name(os.geteuid()) else self.user or SOMEBODY


class Held(OSError):
    """Somebody else has the lease."""

    def __init__(self, who: Holder) -> None:
        super().__init__(errno.EBUSY, IS_EDITING_IT.format(who=who.who(), machine=who.machine or CANT_TELL))
        self.who = who


def user_name(uid: int) -> str:
    """The number if there's no name."""
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return str(uid)


class Lease:
    """Ours, on one file. Renews itself until end()."""
    EVERY = 30.0  # seconds
    MISSED = 3
    held: list[Lease] = []
    ended: set[bytes] = set()  # what ours said. One can still be there, if its drive was away when we let go
    guard = threading.RLock()  # for held, and for the files of those in there

    def __init__(self, path: str, token: str = "") -> None:
        """Take it. path is where the lease goes. FileExistsError if there's one, any other OSError if we can't write it."""
        self.path = path
        self.lost = False  # somebody removed it or has their own there now
        self.said = json.dumps({"user": user_name(os.geteuid()), "machine": socket.gethostname(), "boot": this_boot(),
                                "pid": os.getpid(), "started": started(os.getpid()), "token": token, "id": os.urandom(8).hex()}).encode()
        self._create()
        with Lease.guard:
            Lease.held.append(self)
            if not any(t.name == "lease" for t in threading.enumerate()):
                # it inherits this. Python hands signals to the main thread, held or not, so they mustn't arrive here
                old = signal.pthread_sigmask(signal.SIG_BLOCK, signal.valid_signals())
                try:
                    threading.Thread(target=Lease._keep, name="lease", daemon=True).start()
                finally:
                    signal.pthread_sigmask(signal.SIG_SETMASK, old)

    def _create(self) -> None:
        """Put it there, whole, unless there's one. Dying halfway must not leave an empty one that nobody can tell is ours."""
        fd, temp = tempfile.mkstemp(prefix=f"{os.path.basename(self.path)}_", suffix=".tmp", dir=os.path.dirname(self.path))
        try:
            with suppress(OSError):
                os.fchmod(fd, 0o644)  # the others have to read who it is. Not by name, somebody could swap that for a link
            Store._fill(fd, temp, self.said)
            try:
                os.link(temp, self.path, follow_symlinks=False)  # unlike a rename that doesn't replace anything
            except FileExistsError:
                if os.stat(temp).st_nlink != 2:  # NFS can say that when it was us
                    raise
            except (OSError, NotImplementedError):  # no hard links on this drive
                fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                with suppress(OSError):
                    os.fchmod(fd, 0o644)
                Store._fill(fd, self.path, self.said)
        finally:
            with suppress(OSError):
                os.unlink(temp)

    @classmethod
    def take(cls, path: str, token: str = "", anyway: Holder | None = None) -> Lease:
        """Get the lease at path, also from somebody who died. Held if it's taken, any other OSError if we can't write there.

        anyway is one to take over, as we last saw it. If it's been renewed since, it's Held too.
        """
        who = None
        for _ in range(5):
            try:
                return cls(path, token)
            except FileExistsError:
                who = cls.holder(path)
            if not who:
                time.sleep(0.4)  # an SMB share can go on saying there's one for a second after it was removed
            if who and who.state != "gone" and not (anyway and who.seen == anyway.seen):
                break
            if who:
                cls._clear(path, who)
        raise Held(who or Holder("here"))

    @staticmethod
    def _clear(path: str, who: Holder) -> None:
        """Remove somebody's lease. If two do that at once, the second must not take the new one of the first."""
        aside = f"{path}-{os.urandom(4).hex()}"
        try:
            os.rename(path, aside)
        except FileNotFoundError:
            return
        if Lease._look(aside) != who.seen and not os.path.lexists(path):
            os.rename(aside, path)
        else:
            os.unlink(aside)

    @staticmethod
    def _keep() -> None:
        """Renew them all, also while ssh has the terminal or nobody presses a key."""
        while True:
            time.sleep(Lease.EVERY)
            with Lease.guard:
                for lease in Lease.held:
                    lease.renew()

    @staticmethod
    def _open(path: str, how: int) -> int:
        """Open a lease, anybody's. OSError if it's no regular file."""
        fd = os.open(path, how | os.O_NOFOLLOW | os.O_NONBLOCK)
        if stat.S_ISREG(os.fstat(fd).st_mode):
            return fd
        os.close(fd)
        raise OSError(errno.EINVAL, NOT_REGULAR_FILE)

    @classmethod
    def _look(cls, path: str) -> tuple[bytes, int]:
        """What it says and when that was written. Opening makes a network drive ask its server. OSError if there's none."""
        try:
            with open(cls._open(path, os.O_RDONLY), "rb") as f:
                return f.read(4096), os.fstat(f.fileno()).st_mtime_ns
        except FileNotFoundError:
            raise
        except OSError:
            return b"", os.lstat(path).st_mtime_ns  # not for us, but it's there

    def renew(self) -> bool:
        """Say we're still here. False if it isn't ours anymore. A drive that doesn't answer right now doesn't count."""
        with Lease.guard:
            if not self.lost:
                try:
                    with open(self._open(self.path, os.O_RDWR), "r+b") as f:
                        if f.read() != self.said:
                            self.lost = True
                        else:
                            f.seek(0)
                            f.write(self.said)  # the same again, so the drive's own clock dates it
                            f.flush()
                            os.fsync(f.fileno())
                except (FileNotFoundError, PermissionError):
                    self.lost = True
                except OSError:
                    pass
            return not self.lost

    def end(self) -> None:
        """Stop renewing and remove it."""
        with Lease.guard:
            if self in Lease.held:
                Lease.held.remove(self)
            Lease.ended.add(self.said)
            with suppress(OSError):
                if Lease._look(self.path)[0] == self.said:  # even a lost one, it can be back and would lock us out
                    os.unlink(self.path)

    @staticmethod
    def now(path: str) -> float | None:
        """The time where path is, by the clock of that drive. Ours can be minutes off. None if we can't write there."""
        folder, name = os.path.split(path)
        try:
            fd, temp = tempfile.mkstemp(prefix=f"{'' if name.startswith('.') else '.'}{name}_", suffix=".tmp", dir=folder)
            try:
                with open(fd, "wb") as f:
                    f.write(b"\n")
                    f.flush()
                    os.fsync(fd)
                    return os.fstat(fd).st_mtime
            finally:
                os.unlink(temp)
        except OSError:
            return None

    @classmethod
    def holder(cls, path: str) -> Holder | None:
        """Who has the lease at path, None if nobody. If it says nothing we can read, only its age counts."""
        try:
            seen = cls._look(path)
            owner = user_name(os.lstat(path).st_uid)
        except OSError:
            return None
        if seen[0] in cls.ended:
            return Holder("gone", owner, seen=seen)  # our process is still there, so that wouldn't tell
        user, machine, token, boot, since, pid = owner, "", "", "", "", 0
        with suppress(ValueError, KeyError, TypeError, RecursionError):
            said = json.loads(seen[0])
            if type(said["pid"]) is int and 0 < said["pid"] < 1 << 31:  # or os.kill() raises, and True is an int too
                pid = said["pid"]
            boot, since = str(said["boot"]), str(said["started"])  # only to compare, so as they are
            user, machine, token = (clean(str(said[k]))[:60] for k in ("user", "machine", "token"))
        if pid and boot and boot == this_boot():
            alive = running(pid, since)
            return Holder("here" if alive else "gone", user, machine, 0, token, seen, alive)
        now = cls.now(path)
        quiet = 0 if now is None else max(now - seen[1] / 1e9, 0)  # can't write there, so we can't edit anyway
        return Holder("silent" if quiet > cls.EVERY * (cls.MISSED + 1) else "here", user, machine, quiet, token, seen)


# --- the working copy ---

def shuts_out(fd: int) -> bool:
    """Whether a lock on this open file would keep everybody else from even reading it, ssh and ourselves included.

    On an SMB share Linux does that. Trying it out is no good, what's still in its cache can be read all the same.
    """
    dev = os.fstat(fd).st_dev
    try:
        with open("/proc/self/mountinfo", encoding="utf-8", errors="replace") as f:
            mounts = f.read()
    except OSError:  # a Mac has no such file, and there others can read it
        return False
    return bool(re.search(rf"^\S+ \S+ {os.major(dev)}:{os.minor(dev)} .* - (cifs|smb3) ", mounts, re.M))


@contextmanager
def signals_held() -> Iterator[None]:
    """SIGHUP, SIGTERM and ctrl-c wait until this is done, so they can't leave half a save behind. Nests fine."""
    old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGHUP, signal.SIGTERM, signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


HUGE = 1 << 20  # a config with thousands of hosts is still well below this


class Backup(NamedTuple):
    """An older version of the config, as Store.backups() found it. It may have changed since."""
    path: str
    name: str  # without the folder
    when: float  # epoch seconds, see backup_time()
    size: int  # bytes
    id: tuple[int, ...]  # to tell if it's still the same file


def _identity(st: os.stat_result) -> tuple[int, ...]:
    """What to compare to see if somebody edited the file or put another one in its place."""
    return st.st_mode, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def backup_time(stamp: str, mtime: float) -> float:
    """The name has local time, which is ambiguous when clocks go back and off after a trip.

    If the file's own time differs by a whole time zone it's the better one. Else it's from a copy or a touch.
    ValueError if stamp isn't a real date, OverflowError if it's out of range.
    """
    named = time.mktime(time.strptime(stamp, "%Y%m%d-%H%M%S"))
    off = mtime - named
    return mtime if abs(off) < 27 * 3600 and (off + 5) % 900 < 10 else named


class Store:
    """Owns the working copy. Only save(), save_together() and Journal.settle() touch the live file.

    Edits go to the copy, and that's what ssh checks. It sits next to the config, or in the system's temp folder if we
    can't write there. Only the copy is locked, never the live file. Others can change that any time, so save() compares.
    Whoever has edits also has a Lease. App has the copy rest() while there are none.

    Killed at any point, the live file is whole, either the old or the new version. The copy and its base stay for
    leftovers() to find, and at worst a .tmp or a backup nobody needed.

    Opening raises OSError for anything but a regular file or none yet, and as root for somebody else's.
    """

    def __init__(self, path: str, token: str = "") -> None:
        """Find the real file behind path and start a working copy. OSError if it's one we shouldn't touch.

        token is another store's from the same session, so the leftovers of both can be told to belong together.
        """
        root_check(os.path.expanduser(path))  # true_path() takes a link in front of a .. out of sight
        self.path = true_path(os.path.expanduser(path))
        self.wanted = token
        self.copy = ""  # its path. write() can move it, so don't hold on to this
        self.shut: list[tuple[str, str]] = []  # what leftovers() couldn't open, and why
        self.strays: set[str] = set()  # copies on a drive that went away, for when it's back
        self.resting = False  # there's no file at that path, nothing's been edited
        self.lock = -1  # open file that holds the copy's lock, -1 for none
        self.locks = True  # whether the drive has any we can use, see shuts_out()
        self.lease: Lease | None = None  # what tells everybody else that we have unsaved edits
        self.finished = False  # the user saved or gave up what's in the copy
        self.behind = False  # the last write() failed, so the copy still has what was there before
        self.resolve()
        self.check_ours()
        self.original = self.live()  # what edits count from, see rebase()
        # for App.look()
        self.stamp: tuple[int, int, int] | None = None  # mtime, size and inode when we last read it
        self.theirs: bytes | None = None  # what it said then
        self.answered: bytes | None = None  # the version they've already been asked about
        self.told: bytes | None = None  # same, for the message in forms
        usable = os.path.isdir(self.dir) and os.access(self.dir, os.W_OK | os.X_OK)
        try:
            with signals_held():
                try:
                    self._publish(self.original, self.dir if usable else None)
                except OSError as e:
                    if e.errno == errno.ENAMETOOLONG:  # ours are some 20 longer, and strerror alone reads like a riddle
                        raise OSError(e.errno, ITS_NAME_IS_TOO_LONG) from None
                    if not usable or e.errno not in (errno.ENOSPC, errno.EDQUOT):
                        raise
                    self._publish(self.original, None)  # it's enough to look around and connect
        except BaseException:
            self.close()  # nobody else can yet
            raise

    def resolve(self) -> None:
        """Find the file to replace. Follows symlinks, so dotfile setups keep their link. Not as root, see check_ours()."""
        self.target = os.path.realpath(self.path)
        self.dir, self.name = os.path.split(self.target)

    def check_ours(self) -> None:
        """OSError if the target is one we shouldn't touch."""
        root_check(self.path)
        if os.path.exists(self.target):
            if not os.path.isfile(self.target):
                # a fifo hangs, and root would swap /dev/null for a file
                raise OSError(errno.EINVAL, NOT_REGULAR_FILE)
            if os.geteuid() == 0 != os.stat(self.target).st_uid:
                # saving would make it root's, and their ssh skips a config it can't read
                raise OSError(errno.EPERM, BELONGS_TO_ANOTHER_USER_RUN)

    def retarget(self) -> bool:
        """Look where the link goes now. True if that's another file than before.

        OSError if we shouldn't touch that one, and then the target stays what it was. So asking again is no way in.
        """
        moved, _ = self._retarget()
        return moved

    def stay(self) -> None:
        """retarget(), but ChangedOnDisk if it's another file than the one they saw. follow() goes there then."""
        moved, was = self._retarget()
        if moved:
            self.target = was
            self.dir, self.name = os.path.split(was)
            raise ChangedOnDisk

    def _retarget(self) -> tuple[bool, str]:
        """For the two above. Also the target from before."""
        was = self.target
        self.resolve()
        try:
            self.check_ours()
        except BaseException:
            self.target = was
            self.dir, self.name = os.path.split(was)
            raise
        return self.target != was, was

    def follow(self) -> bool:
        """Go along if the link to the file points elsewhere by now, working copy and all. True if it did.

        Stays where it is if that's a file we shouldn't touch, and saving says so.
        """
        old = self.copy
        try:
            if not self.retarget():
                return False
        except OSError:
            return False
        with signals_held():
            resting = self.resting
            try:
                if resting:
                    data = self.original
                else:
                    written = self._written()
                    if written is None:
                        raise FileNotFoundError(errno.ENOENT, SWAPPED)
                    data = written
                usable = os.path.isdir(self.dir) and os.access(self.dir, os.W_OK | os.X_OK)
                self._publish(data, self.dir if usable else None)
            except OSError:
                self.copy = old  # still good where it is
                return True
            for path in (old, self._base(old)):
                with suppress(OSError):
                    os.unlink(path)
            if resting:
                self.rest()
            elif self.lease:
                self.release_lease()  # that was for the other file
                with suppress(Held):  # saving says it
                    self.reserve()
        return True

    def _read(self) -> bytes | None:
        """The live file, None if there is none. Any other trouble is an OSError."""
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)  # or a fifo that took its place would hang us
        except FileNotFoundError:
            return None
        mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(mode):
            os.close(fd)
            code, why = (errno.EISDIR, os.strerror(errno.EISDIR)) if stat.S_ISDIR(mode) else (errno.EINVAL, NOT_REGULAR_FILE)
            raise OSError(code, why, self.path)
        with os.fdopen(fd, "rb") as f:
            return f.read()

    def live(self) -> bytes:
        """What's on disk right now. A missing file counts as empty, gone() can tell."""
        return self._read() or b""

    def _temp(self, data: bytes, where: str | None) -> str:
        """Write a private file next to the config or wherever, None for the system's temp folder. Returns its path.

        Not locked, and the caller has to remove or rename it. leftovers() sweeps it up if we die first.
        """
        # leading dot keeps it out of Include globs, mkstemp makes it 0600
        # .tmp ones live for a moment, so an old one is junk
        # the tag is how leftovers() knows ours among everybody's, so the copy's later ones there need it too
        shared = where in (None, tempfile.gettempdir()) and where != self.dir
        tag = self._tag() if shared else ""
        fd, path = tempfile.mkstemp(prefix=f".{self.name}.sshcfg-{tag}", suffix=".tmp", dir=where)
        self._fill(fd, path, data)
        return path

    @staticmethod
    def _fill(fd: int, path: str, data: bytes) -> None:
        """All of it on disk, or no file. Closes fd."""
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(fd)
        except BaseException:
            os.unlink(path)
            raise

    def load(self) -> Document:
        """The config edits count from, parsed fresh. Not the copy, and not read from disk again."""
        return Document.from_bytes(self.original)

    def write(self, doc: Document, loading: bool = False) -> None:
        """Update the working copy, so ssh can check it and a crash can't lose it. Never the live file.

        Swaps in a whole new one that's locked already. Only in a folder that went read-only does it write over the old
        one in place, and being killed right then can leave half. If the copy is gone, a new one takes its place. If its
        folder is gone too, or read-only by then, the new one goes to the system's temp folder. OSError if nothing works.
        Held if there are edits in it and somebody else is editing. loading: it's what they just saved, that's fine.
        """
        data = doc.to_bytes()
        if data != self.original and not loading:
            self.reserve()
        self.behind = True
        with signals_held():
            try:
                try:
                    # a resting one's name is only ours if it's still free
                    self._publish(data, os.path.dirname(self.copy), "" if self.resting else self.copy)
                except PermissionError:  # the folder went read-only, the copy itself is still ours
                    if self.resting:
                        self._publish(data, None)
                    else:
                        still = self._still_open()  # see _written()
                        with open(self.lock if still else self._open_ours(self.copy), "r+b", closefd=not still) as f:
                            f.seek(0)
                            f.write(data)
                            f.truncate()
                        self.relock()
            except FileNotFoundError:
                old = self.copy
                self._publish(data, None)
                self.strays.add(old)
            self._drop_strays()
        self.behind = False

    def _lease(self) -> str:
        """Where the lease for editing the config goes."""
        return os.path.join(self.dir, f".{self.name}.sshcfg.lock")

    def _leased(self) -> bool:
        """Whether we have the lease, and for the file we'd save to. follow() can fail with the old one's."""
        return self.lease is not None and self.lease.path == self._lease() and self.lease.renew()

    def editor(self) -> Holder | None:
        """Who else has unsaved edits, None if nobody does."""
        if self._leased():
            return None
        who = Lease.holder(self._lease())
        return who if who and who.state != "gone" and not self._rebooted(who) else None

    def _rebooted(self, who: Holder) -> bool:
        """Whether that was us before this machine restarted. Then there's no need to wait or to ask."""
        if who.running or not self.locks or who.user != user_name(os.geteuid()) or who.machine != clean(socket.gethostname())[:60] \
                or not re.fullmatch("[a-z0-9_]+", who.token):
            return False
        try:
            os.close(self._claim(os.path.join(self.dir, f".{self.name}.sshcfg-{who.token}")))
            return True  # a name can be on two machines, but this one held that lock
        except OSError:
            return False

    def reserve(self, anyway: Holder | None = None) -> None:
        """Before an edit or a save: have the lease. Held if somebody else does.

        anyway is a silent one the user takes over from. That can raise any OSError.
        """
        if self._leased():
            return
        self.release_lease()
        with signals_held():
            try:
                try:
                    self.lease = Lease.take(self._lease(), self.token(self.copy), anyway)
                except Held as e:
                    if anyway or not self._rebooted(e.who):
                        raise
                    self.lease = Lease.take(self._lease(), self.token(self.copy), e.who)
            except Held:
                raise
            except OSError:
                if anyway:
                    raise
                # we can't write there, and saving says why

    def release_lease(self) -> None:
        """Let others edit."""
        if self.lease:
            self.lease.end()
            self.lease = None

    def rest(self) -> None:
        """Remove the working copy until the next write(), if there are no edits in it. That one gets the name again if it's free."""
        with signals_held():
            if self.resting:
                self.release_lease()  # a save without edits, after somebody deleted the config
            if self.resting or self.behind or self._written() not in (None, self.original):
                return
            self._remove()
            self.resting = True
            self.release_lease()

    def modified(self, doc: Document) -> bool:
        """Unsaved edits? Compares bytes, so undoing them all counts as none."""
        return doc.to_bytes() != self.original

    def changed_on_disk(self) -> bool:
        """Whether somebody else changed the live file since we last took it in. Deleting it counts too."""
        return self.live() != self.original

    def gone(self) -> bool:
        """The config had something in it and was deleted since."""
        return bool(self.original) and not os.path.exists(self.path)

    def diff(self, doc: Document) -> list[str]:
        """Against what's on disk now, since that's what a save replaces."""
        old, new = (raw_lines(d) for d in (self.live(), doc.to_bytes()))
        return list(difflib.unified_diff(old, new, "saved", "edited", lineterm=""))

    def _backup(self, data: bytes) -> str:
        """Write data to a new backup next to the config and return its path. Never replaces an older one."""
        base = os.path.join(self.dir, f".{self.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
        path, n = base, 0
        while True:
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                break
            except FileExistsError:
                n += 1
                path = f"{base}-{n}"
        self._fill(fd, path, data)
        return path

    def save(self, doc: Document, seen: bytes | None = None) -> str | None:
        """Back up, then swap the new version in. Returns the backup's path, None if there was no file yet.

        seen is what the user agreed to replace, b"" for no file. ChangedOnDisk if the live file is something else, or
        changes while we write. Without seen only the second counts. It isn't locked, so a change in the instant between
        the last look and the swap goes unnoticed.

        The swap is a rename: readers get the old version or the new one, never half. On an error the live file is
        untouched and our .tmp and backup are gone again. A network drive can fail a swap that did happen, then the
        backup stays. Killed before the swap both can stay, after it the save is complete.
        """
        data = doc.to_bytes()
        with signals_held():
            # the link may point elsewhere by now
            if seen is None:
                self.retarget()
            else:
                self.stay()
            make_dirs(self.dir)
            self.reserve()  # they can take hours to answer, and somebody else may have taken over
            old = self._read()
            if seen is not None and (old or b"") != seen:
                raise ChangedOnDisk
            temp = backup = None
            try:
                temp = self._temp(data, self.dir)
                if old is not None:
                    _dress(temp, self.target, _new_mode(stat.S_IMODE(os.stat(self.target).st_mode)))
                if old is not None:
                    backup = self._backup(old)
                # writing those took a moment
                if self._read() != old:
                    raise ChangedOnDisk
                os.replace(temp, self.target)
            except BaseException:
                with suppress(OSError):
                    if temp:
                        os.unlink(temp)
                with suppress(OSError):
                    # a failed swap can still have happened, on a network drive say
                    if backup and self._read() == old:
                        os.unlink(backup)
                raise
            try:
                fd = os.open(self.dir, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            except OSError:
                pass  # some filesystems won't, the swap already happened
            self.rebase(data)
        return backup

    def close(self) -> None:
        """Remove the working copy and its base, edits and all, and let go of the lock. leave() is the careful one."""
        with signals_held():
            self._remove()
            self.release_lease()

    def _remove(self) -> None:
        """The copy, its base and the lock."""
        for path in (self.copy, self._base(self.copy)):
            with suppress(OSError):
                os.unlink(path)
        self._unlock()
        self._drop_strays()

    def _drop_strays(self) -> None:
        """Remove what's in strays, or the next session takes them for unsaved edits. What's still away stays in there."""
        for path in self.strays - {self.copy}:
            with suppress(OSError):
                os.unlink(path)
                self.strays.discard(path)
                os.unlink(self._base(path))

    # The copy is locked for as long as we run, and the lock goes when we do, however that happens.
    # So an unlocked one is what's left of a session that died. Its base is the config that session started from.

    def _tag(self) -> str:
        """The system's temp folder has everybody's copies, this says which config one is of."""
        return hashlib.sha256(os.fsencode(self.target)).hexdigest()[:12] + "-"

    @staticmethod
    def _base(copy: str) -> str:
        """Where a copy's base is, "" if that's not the name of a copy."""
        head, _, token = copy.rpartition(".sshcfg-")
        return f"{head}.sshcfg.base-{token}" if head else ""

    @staticmethod
    def token(copy: str) -> str:
        """The random part of a copy's name. All copies of a session have the same."""
        return re.split("[-]", copy)[-1]

    def _publish(self, data: bytes, where: str | None, copy: str = "") -> None:
        """Put the working copy in place, whole. It's locked before it gets its name, or it could pass for a leftover.

        where is the folder, None for the system's temp folder. copy is the path to replace, "" picks a new one.
        Writes a base if there's none yet. The old lock goes only once the new copy is in place, and on an error it
        stays.
        """
        temp, lock = self._temp(data, where), -1
        try:
            lock, self.locks = self._lock(temp)
            if not copy:
                copy = temp[:-len(".tmp")]
                same = copy[:-len(self.token(copy))] + self.wanted
                if self.wanted and not os.path.lexists(same):
                    copy = same
                self.wanted = self.wanted or self.token(copy)  # if the name was taken, the session's others still match
            self.copy = copy
            if not os.path.exists(self._base(self.copy)):
                self._write_base()
            self._move(temp, self.copy)
        except BaseException:
            with suppress(OSError):
                os.unlink(temp)
            if lock >= 0:
                os.close(lock)
            raise
        self._unlock()
        self.lock = lock
        self.resting = False

    @staticmethod
    def _move(temp: str, path: str) -> None:
        """os.replace(), but believes what's on disk over the error."""
        try:
            os.replace(temp, path)
        except OSError:
            if os.path.lexists(temp):  # network drives can say it failed when it didn't
                raise

    def _still_open(self) -> bool:
        """Whether the copy is the file we have open. Not if it's gone or swapped, or the drive makes up its file numbers."""
        try:
            return self.lock >= 0 and os.path.samestat(os.fstat(self.lock), os.stat(self.copy, follow_symlinks=False))
        except OSError:
            return False

    def _written(self) -> bytes | None:
        """What's in the copy, None if it's gone.

        Goes through the file we have open. On an SMB share macOS drops the lock once we close any other one on it.
        """
        if not self._still_open():
            return _read_or_none(self.copy)
        os.lseek(self.lock, 0, os.SEEK_SET)
        return self._slurp(self.lock)

    @staticmethod
    def _lock(path: str) -> tuple[int, bool]:
        """Open a file of ours and lock it. False if its drive can't, or only in a way that's no use to us.

        Then it can also be -1 for the file: an SMB share won't let us replace one that's still open.
        """
        fd = os.open(path, os.O_RDWR)
        if shuts_out(fd):
            os.close(fd)
            return -1, False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return fd, False
        return fd, True

    def relock(self) -> None:
        """After something here had to open the copy by its name, see _written()."""
        if self.lock >= 0 and self.locks:
            with suppress(OSError):
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(self) -> None:
        """Let go of the copy. From here on it's a leftover to any other sshcfg."""
        if self.lock >= 0:
            os.close(self.lock)
            self.lock = -1

    def _write_base(self) -> None:
        """Put original next to the copy, whole. If we die, that tells the next session what was edited."""
        temp = self._temp(self.original, os.path.dirname(self.copy))
        try:
            self._move(temp, self._base(self.copy))
        except BaseException:
            with suppress(OSError):
                os.unlink(temp)
            raise

    def rebase(self, data: bytes) -> None:
        """data is what's on disk now, as far as we know. Edits count from here. Leaves both files alone."""
        self.original = self.theirs = data
        self.answered = self.told = None  # if that version comes back, it's news again
        if self.resting:
            return
        with signals_held():
            try:
                self._write_base()
            except OSError:
                with suppress(OSError):  # none beats a wrong one
                    os.unlink(self._base(self.copy))

    def leave(self) -> bool:
        """Clean up, but keep edits nobody decided about for the next session. True if there were any.

        Those stay in the copy, unlocked, next to their base. Don't close() after that, it removes them.
        """
        with signals_held():
            if not self.finished:
                with suppress(OSError):
                    self.follow()  # the next session looks there
                    if self._written() not in (None, self.original):
                        self._drop_strays()
                        self._unlock()
                        self.release_lease()
                        return True
            self.close()
            return False

    @staticmethod
    def _open_ours(path: str, strict: bool = False) -> int:
        """Open a private file of our own. Anything else could be somebody's idea of our edits, and is an OSError.

        strict is for what isn't next to the config, see _owner_in().
        """
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK)
        st = os.fstat(fd)
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and not st.st_mode & 0o077 and (
                st.st_uid == os.geteuid() or not strict and st.st_uid == Store._owner_in(os.path.dirname(path))):
            return fd
        os.close(fd)
        raise PermissionError(errno.EPERM, NOT_OURS)

    @staticmethod
    def _owner_in(folder: str) -> int:
        """Who owns a new file of ours there. Some network drives give everybody's to one user, and whoever could plant
        a file then can write the config too. -1 if we can't tell, or as root: that one can end up as nobody.
        Also for the system's temp folder and others like it. Everybody gets to write there, but not to the config.
        """
        if os.geteuid() == 0:
            return -1
        try:
            if os.stat(folder or ".").st_mode & stat.S_ISVTX or os.path.samefile(folder or ".", tempfile.gettempdir()):
                return -1
            with tempfile.TemporaryFile(prefix=".sshcfg-", dir=folder or ".") as f:
                return os.fstat(f.fileno()).st_uid
        except OSError:
            return -1

    @classmethod
    def _claim(cls, path: str, strict: bool = False) -> int:
        """Lock a leftover and return the open file. BlockingIOError if its sshcfg is still running.

        Any other OSError if it's gone, isn't ours or the drive has no locks.
        """
        for _ in range(5):
            fd = cls._open_ours(path, strict)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if os.path.samestat(os.fstat(fd), os.stat(path, follow_symlinks=False)):
                    return fd
            except BaseException:
                os.close(fd)
                raise
            os.close(fd)  # just replaced, so look again
        raise BlockingIOError(errno.EWOULDBLOCK, "busy")

    @classmethod
    def _claim_leased(cls, path: str, who: Holder | None, strict: bool = False) -> int:
        """_claim(), but who has the lease comes first: its owner may have no locks on this drive, or we don't. The errors are
        the same, but a drive without locks is none here: then the file comes back open and unlocked.
        """
        if who and who.state != "gone" and who.token in ("", cls.token(path)):
            raise BlockingIOError(errno.EWOULDBLOCK, "busy")
        try:
            return cls._claim(path, strict)
        except OSError as e:
            if e.errno not in NO_LOCKS:
                raise
            return cls._open_ours(path, strict)

    @classmethod
    def traces(cls, path: str, seen: dict[str, set[str]]) -> set[str]:
        """The tokens of any working copies of a file, for one nobody has opened yet.

        Sweeps up what's left of half a save, as leftovers() does. seen holds what's in each folder, for the next file.
        """
        out, spots = set(), []
        for folder, name in cls.places(path):
            tag = hashlib.sha256(os.fsencode(os.path.join(folder, name))).hexdigest()[:12] + "-"
            spots += [(folder, name, ""), (tempfile.gettempdir(), name, tag)]
        for where, name, tag in spots:
            copy, base = f".{name}.sshcfg-{tag}", f".{name}.sshcfg.base-{tag}"
            with suppress(OSError):
                if where not in seen:
                    seen[where] = {n for n in os.listdir(where) if ".sshcfg" in n}
                names = seen[where]
                out |= {cls.token(n) for n in names if n.startswith(copy) and not n.endswith(".tmp")}
                for n in names:
                    if n.startswith(copy) and n.endswith(".tmp") or \
                            n.startswith(base) and n.replace(".sshcfg.base-", ".sshcfg-") not in names:
                        cls._sweep(os.path.join(where, n))
        return out

    @staticmethod
    def places(path: str) -> list[tuple[str, str]]:
        """The folder and name of the real file, and of the link to it. Things from before it was one are still there."""
        path = true_path(path)
        return list(dict.fromkeys([os.path.split(os.path.realpath(path)),
                                   (os.path.realpath(os.path.dirname(path)), os.path.basename(path))]))

    def leftovers(self) -> tuple[list[Leftover], bool]:
        """Edits from sessions that died, newest first and locked, so forget() or release() each one.

        Then whether another sshcfg has some of its own. Copies without any edits go right away, unless a save got cut
        off that had this file in it, or the drive has no locks and the copy is under an hour old. What's left of half
        a save goes after an hour. What we can't open goes in shut.
        """
        found, busy = [], False
        self.shut = []
        who = Lease.holder(self._lease())
        if who and (who.state == "gone" or self._rebooted(who)):
            with suppress(OSError):
                Lease._clear(self._lease(), who)
            who = None
        token, spots = "[a-z0-9_]+", []
        for folder, name in self.places(self.path):
            tag = hashlib.sha256(os.fsencode(os.path.join(folder, name))).hexdigest()[:12] + "-"
            spots += [(folder, name, ""), (tempfile.gettempdir(), name, tag)]
        for folder, name, tag in spots:
            start = rf"\.{re.escape(name)}\.sshcfg"
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for path in (os.path.join(folder, n) for n in names if re.match(start, n)):
                name = os.path.basename(path)
                if path == self.copy:
                    continue
                if re.fullmatch(rf"{start}\.lock[-_]\w+(\.tmp)?", name):  # somebody died while taking or clearing one
                    with suppress(OSError):
                        if time.time() - os.lstat(path).st_mtime > 3600:
                            os.unlink(path)
                if re.fullmatch(rf"{start}-{tag}{token}\.tmp", name):
                    self._sweep(path)
                elif re.fullmatch(rf"{start}\.base-{tag}{token}", name):
                    if not os.path.lexists(path.replace(".sshcfg.base-", ".sshcfg-")):
                        self._sweep(path)
                elif re.fullmatch(rf"{start}-{tag}{token}", name):
                    try:
                        fd = self._claim_leased(path, who)
                    except BlockingIOError:
                        busy = True
                        continue
                    except OSError as e:
                        self._cant_open(path, e, bool(tag))
                        continue
                    old = Leftover(path, self._slurp(fd), self._old_base(path), os.fstat(fd).st_mtime, fd)
                    if old.data in (old.base, self.original):
                        if Journal.names(self.target):
                            self.release(old)  # taking that save back would make this the only one with its edits
                        elif not self.locks and time.time() - old.when < 3600:
                            self.release(old)  # somebody may just be starting
                        else:
                            self.forget(old)  # nothing in it to lose
                    else:
                        found.append(old)
        return sorted(found, key=lambda o: -o.when), busy

    def _cant_open(self, path: str, e: OSError, shared: bool) -> None:
        """Note a copy for shut. shared: it's in the system's temp folder, and what others have there is their business."""
        with suppress(OSError):
            st = os.lstat(path)
            theirs = st.st_uid != os.geteuid() and (shared or st.st_uid != self._owner_in(os.path.dirname(path)))
            if stat.S_ISREG(st.st_mode) and not (theirs and shared):
                self.shut.append((path, IT_BELONGS_TO.format(owner=user_name(st.st_uid)) if theirs else
                                  OTHERS_HAVE_ACCESS if st.st_mode & 0o077 else HAS_ANOTHER_NAME if st.st_nlink > 1 else
                                  str(e.strerror)))

    @staticmethod
    def _slurp(fd: int) -> bytes:
        """Read an open file and leave it open, closing it would drop the lock."""
        with open(fd, "rb", closefd=False) as f:
            return f.read()

    def _old_base(self, copy: str) -> bytes | None:
        """What a leftover's edits started from. copy is its working copy. None if we can't tell."""
        try:
            fd = self._open_ours(self._base(copy))
        except OSError:
            return None  # an older sshcfg didn't write one
        try:
            return self._slurp(fd)
        finally:
            os.close(fd)

    @classmethod
    def _sweep(cls, path: str) -> None:
        """Remove half a file somebody died over, not one that's being written."""
        with suppress(OSError):
            os.close(cls._open_ours(path))
            if time.time() - os.stat(path).st_mtime > 3600:
                os.unlink(path)

    def forget(self, old: Leftover) -> None:
        """Delete a leftover for good, base included, and let go of it."""
        with signals_held():
            for path in (old.path, self._base(old.path)):
                with suppress(OSError):
                    os.unlink(path)
        self.release(old)

    @staticmethod
    def release(old: Leftover) -> None:
        """Let go of a leftover but keep it, so it comes up again next time."""
        os.close(old.lock)

    def backups(self) -> list[Backup]:
        """backups_of() this file."""
        return self.backups_of(self.path)

    @staticmethod
    def backups_of(path: str) -> list[Backup]:
        """Newest first. Only plain files named exactly like _backup() does it."""
        found = []
        for folder, start in Store.places(path):
            rx = re.compile(re.escape(f".{start}.bak-") + r"([0-9]{8}-[0-9]{6})(?:-([0-9]{1,9}))?")
            try:
                names = os.listdir(folder)
            except FileNotFoundError:
                continue
            for name in names:
                m = rx.fullmatch(name)
                if not m:
                    continue
                path = os.path.join(folder, name)
                try:
                    st = os.lstat(path)
                    when = backup_time(m[1], st.st_mtime)
                except (OSError, ValueError, OverflowError):
                    continue  # just went away, or that's no date
                if stat.S_ISREG(st.st_mode):
                    found.append((int(when), int(m[2] or 0), Backup(path, name, when, st.st_size, _identity(st))))
        return [b for *_, b in sorted(found, key=lambda f: f[:2] + (f[2].name,), reverse=True)]

    @staticmethod
    def read_backup(backup: Backup) -> bytes:
        """OSError if it's not the file backups() saw anymore, or too big. It may be a link or a fifo by now."""
        fd = os.open(backup.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            if _identity(os.fstat(fd)) != backup.id:
                raise OSError(errno.ESTALE, SWAPPED)
            if backup.size > HUGE:
                raise OSError(errno.EFBIG, TOO_BIG_FOR_CONFIG)
            return f.read(HUGE)

    @staticmethod
    def drop_backup(backup: Backup) -> None:
        """Delete a backup for good. OSError if it's not the file backups() saw anymore."""
        folder, name = os.path.split(backup.path)
        fd = os.open(folder, os.O_RDONLY)  # so both calls mean the same folder
        try:
            if _identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != backup.id:
                raise OSError(errno.ESTALE, SWAPPED)
            os.unlink(name, dir_fd=fd)
        finally:
            os.close(fd)


class Leftover(NamedTuple):
    """Working copy of a session that died. Ours while lock is open."""
    path: str
    data: bytes
    base: Union[bytes, None]  # what the edits started from, None if we can't tell
    when: float  # last edit
    lock: int  # open file, forget() and release() close it


def sweep_temp() -> None:
    """Remove the scratch folders that an sshcfg died over. They only hold copies."""
    ours = tempfile.gettempdir()
    # Tester and probe() go to /tmp if the name isn't safe in ssh's shell command
    for where in dict.fromkeys([ours] + ["/tmp"] * (not re.fullmatch(r"[\w/.+-]+", ours, re.A))):
        with suppress(OSError):
            for name in os.listdir(where):
                path = os.path.join(where, name)
                with suppress(OSError):
                    if not name.startswith("sshcfg-") or not os.path.isfile(os.path.join(path, SCRATCH)):
                        continue
                    st = os.lstat(path)
                    # tests can stay on screen for a while, the others only last as long as ssh takes
                    old = time.time() - st.st_mtime > (7 * 86400 if name.startswith("sshcfg-test-") else 3600)
                    if old and stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o077:
                        shutil.rmtree(path, ignore_errors=True)


# --- saving several files ---
#
# Nothing can swap several files at once. So before the first swap we write a journal, with the old and new contents of
# them all. From then on sshcfg can finish the save or take it back, without anything else.
#
# It goes in our own folder, not next to the config: somebody's archive could bring one along, to write a ~/.bashrc.

def state_dir() -> str:
    """Our folder for what should outlive a run. It may not exist yet."""
    base = os.environ.get("XDG_STATE_HOME", "")
    if not os.path.isabs(base):  # the spec says to ignore those
        base = os.path.expanduser("~/.local/state")
    return os.path.join(base, "sshcfg")


class Session:
    """Which files a running sshcfg has unsaved edits in, if it's more than one.

    Each has its own working copy. After a crash one of them can be out of reach: moved, or included by another config
    only. If a host was on its way from one file to the other, that's how it would get lost without a word.
    """

    def __init__(self, token: str) -> None:
        """token is the one all its working copies share."""
        self.path = os.path.join(self.folder(), f"edits-{token}.json")
        self.noted: dict[str, str] = {}

    @staticmethod
    def folder() -> str:
        """Where the journal goes too, that knows about sudo."""
        return os.path.dirname(Journal.name("x"))

    def note(self, copies: dict[str, str]) -> None:
        """Keep what to look for: files by working copy. Best effort, it only makes for a better warning."""
        copies = copies if len(copies) > 1 else {}
        if copies == self.noted:
            return
        with suppress(OSError), signals_held():
            root_check(self.path)
            if copies:
                folder = os.path.dirname(self.path)
                make_dirs(folder)
                if os.stat(folder).st_uid != os.geteuid():
                    return
                fd, temp = tempfile.mkstemp(prefix="edits-", suffix=".tmp", dir=folder)
                with open(fd, "w") as f:
                    json.dump(copies, f)
                os.replace(temp, self.path)
            else:
                os.unlink(self.path)
        self.noted = copies

    def others(self, there: Container[str]) -> list[str]:
        """The files whose working copy still waits somewhere, minus the copies in there."""
        try:
            root_check(self.path)
            with open(self.path, "rb") as f:
                copies = json.loads(f.read(1 << 20))
            return [str(name) for copy, name in copies.items() if copy not in there and os.path.isfile(copy)
                    and _read_or_none(copy) != _read_or_none(Store._base(copy))]
        except (OSError, ValueError, AttributeError, RecursionError):
            return []

    @classmethod
    def sweep(cls) -> None:
        """Remove the notes nobody needs anymore."""
        with suppress(OSError):
            root_check(cls.folder())
            for name in os.listdir(cls.folder()):
                m = re.fullmatch(r"edits-([a-z0-9_]+)\.json", name)
                if re.fullmatch(r"edits-[a-z0-9_]+\.tmp", name):
                    Store._sweep(os.path.join(cls.folder(), name))
                elif m and not cls(m[1]).others(()) and time.time() - os.stat(cls(m[1]).path).st_mtime > 3600:
                    os.unlink(cls(m[1]).path)


class SaveCutOff(Exception):
    """A save stopped halfway and some files are new, some old. The journal is still there, see Journal.find()."""


class Swap(NamedTuple):
    """One file of a save."""
    path: str  # the real one, not a link
    old: bytes | None  # None if there was none
    new: bytes
    mode: int  # the old one's permissions, 0 without one


def _sync(folder: str) -> None:
    """Make renames in a folder survive a power cut. Some filesystems won't, never mind then."""
    with suppress(OSError):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _dress(temp: str, path: str, mode: int) -> None:
    """Give the new version of a file the mode and the group of the one it replaces. mode is from _new_mode(), or the old one's.

    Without the group it's not for whoever has the folder's group instead. OSError if temp is a link by now: in a folder
    others can write to, it could lead to another file of ours. No look at its owner, some network drives make those up.
    """
    fd = os.open(temp, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if os.fstat(fd).st_nlink > 1:
            raise OSError(errno.EPERM, SWAPPED)
        if mode & 0o070:
            try:
                group = os.stat(path).st_gid
                if os.fstat(fd).st_gid != group:
                    os.fchown(fd, -1, group)
            except OSError:  # gone, or a group we aren't in. A save taken back can have the bit to write
                mode &= 0o707 if not mode & 0o004 else 0o757
        os.fchmod(fd, mode)
    finally:
        os.close(fd)


def _new_mode(old: int) -> int:
    """Permissions for a file we save: the old ones, or 0600 for a new file. Others may need to read it, ssh stops at an
    Include it can't open. But nobody else gets to write, ssh refuses that."""
    return old & 0o755 | 0o400 if old else 0o600


class Journal:
    """A save of several files that's going on or got cut off. Locked for as long as we have it."""

    def __init__(self, path: str, lock: int, swaps: list[Swap], lease: Lease | None = None) -> None:
        # lock is the open file that holds it, -1 on a drive where that's no use
        self.path, self.lock, self.swaps, self.lease = path, lock, swaps, lease

    @staticmethod
    def name(config: str) -> str:
        """Where the journal for a config goes. config is its real path."""
        # sudo can keep HOME, and what root leaves in there would lock its owner out
        folder = os.path.join(ssh_home(), ".local", "state", "sshcfg") if os.geteuid() == 0 else state_dir()
        return os.path.join(folder, f"save-{hashlib.sha256(os.fsencode(config)).hexdigest()[:24]}.journal")

    @classmethod
    def names(cls, path: str) -> bool:
        """Whether a save got cut off that had this file in it, with whatever config. path is a real one."""
        for name in glob.glob(os.path.join(glob.escape(os.path.dirname(cls.name(path))), "save-*.journal")):
            try:
                fd = Store._open_ours(name, strict=True)
                try:
                    if any(f["path"] == path for f in json.loads(Store._slurp(fd))["files"]):
                        return True
                finally:
                    os.close(fd)
            except FileNotFoundError:
                pass
            except (OSError, ValueError, KeyError, TypeError):
                return True  # can't tell
        return False

    @staticmethod
    def checksum(files: object) -> str:
        """For the files part of a journal. What's in there goes into their config, so it has to be exactly what we wrote."""
        return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()

    @classmethod
    def start(cls, store: Store, swaps: list[Swap]) -> Journal:
        """Write a new one, whole and locked. store is the main config's. From here on the save counts as decided."""
        files = [{"path": s.path, "old": None if s.old is None else base64.b64encode(s.old).decode(),
                  "new": base64.b64encode(s.new).decode(), "mode": s.mode} for s in swaps]
        path, lock = cls.name(store.target), -1
        root_check(path)
        make_dirs(os.path.dirname(path))
        temp = store._temp(json.dumps({"version": 1, "sum": cls.checksum(files), "files": files}).encode(), os.path.dirname(path))
        lease = None
        try:
            lock, locked = store._lock(temp)
            if not locked:
                with suppress(OSError):
                    lease = Lease.take(f"{path}.lease")
            store._move(temp, path)
        except BaseException:
            if lease:
                lease.end()
            with suppress(OSError):
                os.unlink(temp)
            if lock >= 0:
                os.close(lock)
            raise
        _sync(os.path.dirname(path))
        return cls(path, lock, swaps, lease)

    @classmethod
    def find(cls, config: str) -> Journal | None:
        """The journal of a save that got cut off with only some files done. settle() or release() it.

        config is the main one's real path. One that got through all the same, or never got to the first file, goes
        right away: there's nothing to decide, and those edits are still in their working copies. BlockingIOError if
        that save is still going on, ValueError if we can't read the journal, any other OSError if it isn't ours. SaveCutOff
        if the journal is fine but one of the files can't be read right now.
        """
        path = cls.name(config)
        root_check(path)
        for junk in glob.glob(os.path.join(glob.escape(os.path.dirname(path)), ".*.sshcfg-*.tmp")):
            Store._sweep(junk)  # died while writing one
        try:
            who = Lease.holder(f"{path}.lease")
            lock = Store._claim_leased(path, who if who and who.state == "here" else None, strict=True)
            if who:
                Lease._clear(f"{path}.lease", who)
        except FileNotFoundError:
            if who and who.state != "here":  # died right before writing the journal, or after removing it
                Lease._clear(f"{path}.lease", who)
            return None
        try:
            said = json.loads(Store._slurp(lock))
            if said["version"] != 1:
                raise ValueError(NEWER_SSHCFG_WROTE)
            if said["sum"] != cls.checksum(said["files"]):
                raise ValueError(ITS_DAMAGED)
            swaps = [Swap(str(f["path"]), None if f["old"] is None else base64.b64decode(f["old"], validate=True),
                          base64.b64decode(f["new"], validate=True), int(f["mode"])) for f in said["files"]]
            for swap in swaps:
                root_check(swap.path)
            journal = cls(path, lock, swaps)
        except (KeyError, TypeError, AttributeError, RecursionError, MemoryError) as e:
            os.close(lock)
            raise ValueError(ITS_DAMAGED) from e
        except ValueError as e:  # json's and base64's own words help nobody
            os.close(lock)
            raise ValueError(NEWER_SSHCFG_WROTE if e.args[:1] == (NEWER_SSHCFG_WROTE,) else ITS_DAMAGED) from e
        except BaseException:
            os.close(lock)
            raise
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:  # no locks there. Two at once could have one finish it and the other take it back
            try:
                journal.lease = Lease.take(f"{path}.lease")
            except Held as e:
                journal.release()
                raise BlockingIOError(errno.EWOULDBLOCK, "busy") from e
            except OSError:
                pass  # can't write there
            if not os.path.lexists(path):  # somebody just dealt with it
                journal.release()
                return None
        try:
            states = {s for _, s in journal.states()}
        except OSError as e:
            journal.release()
            raise SaveCutOff(CANT_READ.format(filename=tilde(str(e.filename)), strerror=e.strerror)) from e
        if not {"old", "new"} <= states:
            journal.drop()
            return None
        return journal

    def states(self) -> list[tuple[str, str]]:
        """Each file with what it is now: old, new, or other if somebody changed it since."""
        out = []
        for s in self.swaps:
            now = _read_or_none(s.path)
            out.append((s.path, "new" if now == s.new else "old" if now == s.old else "other"))
        return out

    def settle(self, finish: bool) -> list[str]:
        """Finish the save, or take it back, and remove the journal. Returns the files somebody changed since.

        Those stay as they are. On an OSError the journal stays too, and trying again is fine.
        """
        left = []
        # taking it back goes the other way around, so a host on its way is still never missing
        for s in self.swaps if finish else self.swaps[::-1]:
            root_check(s.path)  # again, they had all the time in the world to answer
            now = _read_or_none(s.path)
            want, instead = (s.new, s.old) if finish else (s.old, s.new)
            if now == want:
                continue
            if now != instead:
                left.append(s.path)
                continue
            if want is None:
                os.unlink(s.path)
            else:
                folder, name = os.path.split(s.path)
                fd, temp = tempfile.mkstemp(prefix=f".{name}.sshcfg-", suffix=".tmp", dir=folder)
                Store._fill(fd, temp, want)
                try:
                    _dress(temp, s.path, _new_mode(s.mode) if finish else s.mode)
                    Store._move(temp, s.path)
                except BaseException:
                    with suppress(OSError):
                        os.unlink(temp)
                    raise
            _sync(os.path.dirname(s.path))
        self.drop()
        return left

    def drop(self) -> None:
        """Remove it, the files are how they should be."""
        try:
            os.unlink(self.path)
        finally:
            self.release()
        _sync(os.path.dirname(self.path))

    def release(self) -> None:
        """Let go of it but keep it, so it comes up again next time."""
        if self.lock >= 0:
            os.close(self.lock)
            self.lock = -1
        if self.lease:
            self.lease.end()
            self.lease = None


def _read_or_none(path: str) -> bytes | None:
    """A file's content, None if there is none."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def swap_order(swaps: list[Swap], fine: Callable[[Mapping[str, bytes]], bool]) -> tuple[list[Swap], bool]:
    """The order to save files in, and whether every step on the way is one ssh can live with.

    Dying in between leaves that step live until sshcfg runs again. So no host may be missing in one, and fine() has
    to agree: it gets the new contents by path, for the files that are done.
    """
    def hosts(data: bytes | None) -> set[str]:
        return {p for ln in Document.from_bytes(data or b"").lines if ln.key == "host"
                for p in split_args(ln.value) if is_concrete(p)}
    old, new = {s.path: hosts(s.old) for s in swaps}, {s.path: hosts(s.new) for s in swaps}
    keep = set().union(*old.values()) & set().union(*new.values())
    known: dict[frozenset[str], bool] = {}

    def good(order: Sequence[Swap]) -> bool:
        """Try every step between the first file and the last."""
        for n in range(1, len(order)):
            done = {s.path: s.new for s in order[:n]}
            key = frozenset(done)
            if key not in known:
                there = set().union(*(new[p] if p in done else old[p] for p in old))
                known[key] = keep <= there and fine(done)
            if not known[key]:
                return False
        return True

    # files that only get hosts first, ones that only lose some last
    first = sorted(swaps, key=lambda s: (bool(old[s.path] - new[s.path]), not new[s.path] - old[s.path]))
    if good(first):
        return first, True
    if len(swaps) <= 5:  # 120 orders, but only 30 different steps to ask about
        for order in permutations(first):
            if good(order):
                return list(order), True
    return first, False


def save_together(config: Store, changes: list[tuple[Store, Document]], seen: list[bytes] | None = None) -> list[str | None]:
    """Store.save() for several files, in this order. Returns the backups, None for a file that wasn't there yet.

    config is the main one's store, whether or not that's among the changes. seen is what the user agreed to replace,
    file by file. ChangedOnDisk and OSError mean every file is as it was, SaveCutOff that not even that worked,
    or that an earlier save isn't finished.
    Killed at any point each file is whole, and Journal.find() knows if there's something to sort out.
    """
    with signals_held():
        for each in {id(s): s for s in [config, *(s for s, _ in changes)]}.values():
            if seen is None:
                each.retarget()
            else:
                each.stay()
        make_dirs(config.dir)
        for store, _ in changes:
            store.reserve()
        root_check(Journal.name(config.target))
        # only two saves in the same instant could both get past this
        if os.path.lexists(Journal.name(config.target)):
            stale: Journal | None = None
            with suppress(OSError, ValueError, SaveCutOff):
                stale = Journal.find(config.target)  # one that's all done but wouldn't go last time goes now
            if stale:
                stale.release()
        if os.path.lexists(Journal.name(config.target)):
            raise SaveCutOff(EARLIER_SAVE_ISNT_FINISHED.format(name=tilde(Journal.name(config.target))))
        swaps: list[Swap] = []
        temps: list[str] = []
        backups: list[str | None] = []
        journal = None
        try:
            for n, (store, doc) in enumerate(changes):
                old = store._read()
                if seen is not None and (old or b"") != seen[n]:
                    raise ChangedOnDisk
                mode = 0 if old is None else stat.S_IMODE(os.stat(store.target).st_mode)
                swaps.append(Swap(store.target, old, doc.to_bytes(), mode))
            for (store, _), s in zip(changes, swaps):
                make_dirs(store.dir)
                temps.append(store._temp(s.new, store.dir))
                _dress(temps[-1], s.path, _new_mode(s.mode))
                backups.append(None if s.old is None else store._backup(s.old))
            if any(store._read() != s.old for (store, _), s in zip(changes, swaps)):
                raise ChangedOnDisk  # writing those took a moment
            journal = Journal.start(config, swaps)
            for (store, _), s, temp in zip(changes, swaps, temps):
                if _read_or_none(s.path) != s.old:
                    raise ChangedOnDisk
                store._move(temp, s.path)
        except BaseException:
            for temp in temps:
                with suppress(OSError):
                    os.unlink(temp)
            if journal:
                try:
                    journal.settle(False)
                except OSError as e:
                    journal.release()
                    try:
                        cut = {"old", "new"} <= {state for _, state in journal.states()}
                    except OSError:
                        raise SaveCutOff(SOME_FILES_MAY_BE_SAVED.format(strerror=e.strerror)) from e
                    if cut:
                        raise SaveCutOff(ONLY_SOME_FILES_GOT_SAVED.format(strerror=e.strerror)) from e
            for backup in filter(None, backups):
                with suppress(OSError):
                    os.unlink(backup)
            raise
        for folder in {store.dir for store, _ in changes}:
            _sync(folder)
        with suppress(OSError):  # it's all saved, and find() sees that
            journal.drop()
        for (store, _), s in zip(changes, swaps):
            store.rebase(s.new)
    return backups
