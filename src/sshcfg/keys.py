"""Users and keys: which there are, who uses them and what's wrong with their files."""
from __future__ import annotations

import base64
import binascii
import getpass
import hashlib
import os
import re
import stat
import subprocess
from contextlib import suppress
from dataclasses import dataclass
from itertools import chain, count
from typing import Callable, Iterable, NamedTuple

from .check import AT_ONCE
from .commands import local_user
from .effective import fill_tokens
from .hosts import Reach, _spot, applies, get_values
from .includes import Order, Row, Source
from .model import Block, Document, is_concrete
from .screen import _shell, by_name, tilde
from .ssh import NotChecked, _ssh_g
from .text import *

# --- keys and users ---

class Key(NamedTuple):
    """A private key somebody can pick."""
    path: str
    name: str
    info: str  # type and fingerprint, empty if it's an old format without a .pub


def _key_info(path: str) -> str:
    """Type and fingerprint of a private key, from its .pub if it doesn't say itself. Empty if neither helps."""
    pub = path + ".pub"
    own = public_inside(path) or load_public(pub)
    if own and not own.certificate:  # nearly all of them, and one ssh-keygen each takes seconds with hundreds
        return f"{own.kind.split()[0]} {own.print}"
    if not os.path.isfile(pub):
        return ""
    try:
        out = subprocess.run(["ssh-keygen", "-lf", pub], stdin=subprocess.DEVNULL, capture_output=True,
                             text=True, errors="replace", timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    # bits, fingerprint, comment, (TYPE)
    words = out.stdout.split()
    return f"{words[-1].strip('()')} {words[1]}" if out.returncode == 0 and len(words) > 2 else ""


def find_keys(ssh_dir: str) -> list[Key]:
    """The private keys in a folder, sorted by name. Goes by what's in the file, any name will do."""
    keys = []
    with suppress(OSError):  # not there, or not ours to look at
        keys = [(path, name) for name in sorted(os.listdir(ssh_dir)) for path in [os.path.join(ssh_dir, name)]
                if KEY_HEADER.match(key_head(path))]
    if not keys:
        return []
    # here because it's slow to import. One ssh-keygen per key adds up, so run several at once
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(AT_ONCE) as pool:
        infos = pool.map(lambda k: _key_info(k[0]), keys)
        return [Key(path, name, info) for (path, name), info in zip(keys, infos)]


def key_missing(value: str) -> bool:
    """True if a key's path leads nowhere. False also when we can't tell."""
    # can't tell without ssh filling these in
    if value.lower() == "none" or "%" in value or "${" in value:
        return False
    return not os.path.exists(os.path.expanduser(value))


_NOT_KEYS = {"config", "known_hosts", "known_hosts2", "authorized_keys", "authorized_keys2", "environment", "rc"}
_STANDARD_KEYS = ["id_rsa", "id_ecdsa", "id_ecdsa_sk", "id_ed25519", "id_ed25519_sk"]  # ssh tries these on its own


def key_types() -> list[KeyType]:
    """The ones the ssh-keygen here can make, best first. Asking makes no key and touches no hardware."""
    def known(kind: KeyType) -> bool:
        """Whether ssh-keygen knows it. No if it won't say."""
        try:
            out = subprocess.run(["ssh-keygen", "-q", *kind.args[:2], *kind.probe, "-N", "", "-f", "/dev/null/x"],
                                 stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return kind.sign in out.stderr
    found = [k for k in KEY_TYPES if not k.sign or known(k)]
    if any(k.sign == "FIDO" for k in found) and not os.environ.get("SSH_SK_PROVIDER"):
        # Apple's knows the types but can't talk to the hardware without an extra library
        try:
            if "$SSH_SK_PROVIDER" in _ssh_g(["-F", "/dev/null", "--", "sshcfg-check"]).stdout:
                found = [k for k in found if k.sign != "FIDO"]
        except (OSError, NotChecked):
            pass
    return found


def key_taken(path: str) -> str:
    """The file that's in the way of a new key, empty if none is. ssh-keygen overwrites a .pub without asking."""
    return next((p for p in (path, path + ".pub") if os.path.lexists(p)), "")


def suggest_key_name(name: str) -> str:
    """A file name in ~/.ssh nobody uses yet, from an alias or whatever the key is for."""
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", name)[:40].strip("-") or "key"
    name = name if name.startswith("id_") else "id_" + name
    folder = os.path.expanduser("~/.ssh")
    return next(n for n in chain([name], (f"{name}_{i}" for i in count(2))) if not key_taken(os.path.join(folder, n)))


def new_key_path(text: str) -> str:
    """The full path for the file name they gave, in ~/.ssh unless it has a folder. ValueError if it's no good."""
    path = os.path.join(os.path.expanduser("~/.ssh"), os.path.expanduser(text) if "/" in text else text)
    if not text or os.path.basename(text) in ("", ".", "..") or os.path.isdir(path):
        raise ValueError(THATS_FOLDER_ADD_FILE_NAME if text else KEY_NEEDS_FILE_NAME)
    path = os.path.normpath(path)
    name = os.path.basename(path)
    if name.endswith(".pub"):
        raise ValueError(LEAVE_OFF_PUB_SSH_KEYGEN)
    odd = re.search(r"[%$\"'\\]", tilde(path))
    if odd:
        raise ValueError(NAME_CANT_CONTAIN_THAT_MEANS.format(odd=odd[0]))
    if name.lower() in _NOT_KEYS:
        raise ValueError(SSH_USES_NAME_FOR_SOMETHING.format(name=name))
    if len(os.fsencode(name)) > 200:
        raise ValueError(THAT_NAME_IS_TOO_LONG)
    return path


def known_users(doc: Document, sources: list[Source]) -> list[str]:
    """Every User in the config, then their own name here. To pick from."""
    users = [v for d in [doc] + [s.doc for s in sources]
             for b in d.blocks() for v in get_values(b, "user")]
    try:
        users.append(getpass.getuser())
    except (KeyError, OSError):
        pass
    return list(dict.fromkeys(users))


# --- key files ---
#
# What the keys screen knows. A key in ssh's own format has its public half in the clear, so the fingerprint comes
# from the key itself, and from the .pub for the old formats. Whether there's a passphrase is in the first 100 bytes,
# or the 100 where the key starts if there's something on top of it: those say what cipher it's locked with.

KEY_NAMES = {"ssh-ed25519": "ED25519", "ssh-rsa": "RSA", "ssh-dss": "DSA", "sk-ssh-ed25519@openssh.com": "ED25519-SK",
             "sk-ecdsa-sha2-nistp256@openssh.com": "ECDSA-SK"}
KEY_HEADER = re.compile(rb"-----BEGIN ((?:[A-Z0-9]+ )*)PRIVATE KEY-----\s*")
# openssl puts curve parameters or a description on top. ssh skips that, but not in its own format
_LATE_HEADER = re.compile(rb"^-----BEGIN (?!OPENSSH )(?:[A-Z0-9]+ )*PRIVATE KEY-----\s*(?:Proc-Type:|[\w+/=]{40,}\s*$)",
                          re.M | re.A)  # notes about keys can have the header too


class PublicKey(NamedTuple):
    """The public half of a key, from the key itself, a .pub file or the agent."""
    kind: str  # ED25519 256, or ED25519-CERT 256
    print: str  # SHA256:... like ssh-keygen shows it. A certificate has the one of its key
    comment: str
    text: str  # type and base64, what two copies of a key have in common

    @property
    def certificate(self) -> bool:
        """Whether it's one signed by a CA. The agent lists those next to their key."""
        return "-cert-v0" in self.text.partition(" ")[0]


# how many parts a public key is made of, its type included
_KEY_PARTS = {"ssh-ed25519": 2, "ssh-rsa": 3, "ssh-dss": 5, "sk-ssh-ed25519@openssh.com": 3, "sk-ecdsa-sha2-nistp256@openssh.com": 4,
              **{f"ecdsa-sha2-nistp{n}": 3 for n in (256, 384, 521)}}


def key_parts(blob: bytes) -> list[bytes]:
    """What a public key consists of, the type first. Empty if it got cut off or there's more behind it.

    A certificate has plain numbers in between, so there it's only good for the parts up to the key.
    """
    parts, at = [], 0  # each has its length in front
    while at + 4 <= len(blob):
        size = int.from_bytes(blob[at:at + 4], "big")
        parts.append(blob[at + 4:at + 4 + size])
        at += 4 + size
    if parts and b"-cert-v0" in parts[0]:
        return parts
    whole = at == len(blob) and parts and _KEY_PARTS.get(parts[0].decode("ascii", "replace"), len(parts)) == len(parts)
    return parts if whole else []


def read_public(line: str) -> PublicKey | None:
    """A line like the one in a .pub file. None if it isn't one."""
    name, data, comment = (line.split(None, 2) + ["", "", ""])[:3]  # ssh is fine with tabs too
    try:
        blob = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return None
    parts = key_parts(blob)
    if len(parts) < 2 or parts[0] != name.encode("utf-8", "replace"):
        return None
    plain, signed = name, ""
    if b"-cert-v0" in parts[0]:
        # ssh-keygen shows the size and fingerprint of the key it's for. That one's parts come behind something random
        own = re.sub(r"-cert-v\d+@openssh\.com$", "@openssh.com" if name.startswith("sk-") else "", name)
        count = _KEY_PARTS.get(own, len(parts))
        if count < len(parts):
            plain, signed, parts = own, "-CERT", [own.encode()] + parts[2:count + 1]
            blob = b"".join(len(p).to_bytes(4, "big") + p for p in parts)
    # the number that makes an RSA key is the third part, DSA has it second
    number = parts[2] if plain == "ssh-rsa" and len(parts) > 2 else parts[1] if plain == "ssh-dss" else b""
    curve = re.search(r"nistp(\d+)", plain)
    bits = int.from_bytes(number, "big").bit_length() or int(curve[1] if curve else 256)
    kind = KEY_NAMES.get(plain) or ("ECDSA" if curve else plain)
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return PublicKey(f"{kind}{signed} {bits}", f"SHA256:{digest}", comment.strip(), f"{name} {data}")


def signed_for(cert: PublicKey | None, key: PublicKey | None) -> bool:
    """Whether a certificate is for this key."""
    if not cert or not key or not cert.certificate:
        return False
    whole, plain = (base64.b64decode(k.text.partition(" ")[2]) for k in (cert, key))

    def skip(blob: bytes, n: int) -> bytes:
        """The rest without the first n parts, each has its length in front."""
        for _ in range(n):
            blob = blob[4 + int.from_bytes(blob[:4], "big"):]
        return blob
    # it has the key's own numbers in it, behind its type and something random
    return cert.text.partition("-cert-v0")[0] == key.text.partition(" ")[0].partition("@")[0] and \
        skip(whole, 2).startswith(skip(plain, 1))


def load_public(path: str) -> PublicKey | None:
    """What's in a .pub file. None if it's missing, unreadable or something else."""
    if not os.path.isfile(path):  # opening a fifo would hang
        return None
    try:
        with open(path, "rb") as f:
            lines = f.read(1 << 16).decode("utf-8", "replace").split("\n")
        return read_public(next((ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")), ""))
    except OSError:
        return None


def key_head(path: str) -> bytes:
    """The first bytes of a private key, from where it starts. Of any other file just the first ones.

    Empty if there's no reading it.
    """
    if not os.path.isfile(path):  # opening a fifo would hang
        return b""
    try:
        with open(path, "rb", buffering=0) as f:
            head = f.read(100)
            if KEY_HEADER.match(head):
                return head
            more = head + f.read(1 << 13)
    except OSError:
        return b""
    late = _LATE_HEADER.search(more)
    return more[late.start():][:100] if late else head


def public_inside(path: str) -> PublicKey | None:
    """The public half of a private key, from the key itself. Works for locked ones too.

    A .pub can be a copy of the wrong one, this can't. None if it's in one of the old formats, those don't have it.
    """
    if not os.path.isfile(path):  # opening a fifo would hang
        return None
    try:
        with open(path, "rb", buffering=0) as f:
            text = f.read(1 << 14)
    except OSError:
        return None
    found = re.search(rb"^-----BEGIN OPENSSH PRIVATE KEY-----\s+([\w+/=\s]+)", text, re.M | re.A)
    body = re.sub(rb"\s", b"", found[1]) if found else b""
    try:
        data = base64.b64decode(body[:len(body) // 4 * 4])
    except (binascii.Error, ValueError):
        return None
    if not data.startswith(b"openssh-key-v1\0"):
        return None
    at, parts = 15, []
    for n in range(4):  # cipher, kdf, its options, then how many keys there are and the first one
        at += 4 * (n == 3)
        size = int.from_bytes(data[at:at + 4], "big")
        parts.append(data[at + 4:at + 4 + size])
        at += 4 + size
    if at > len(data):
        return None
    name = (key_parts(parts[3]) or [b""])[0].decode("ascii", "replace")
    return read_public(f"{name} {base64.b64encode(parts[3]).decode()}")


def public_of(path: str) -> PublicKey | None:
    """public_inside(), and for the old formats what ssh-keygen works out. None if one of those is locked."""
    own = public_inside(path)
    if own or not KEY_HEADER.match(key_head(path)):
        return own
    try:
        out = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", path], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             errors="replace", timeout=5)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    return read_public(out.stdout.strip()) if out.returncode == 0 else None


def strangers(pub: PublicKey | None, own: PublicKey | None) -> bool:
    """Whether a .pub is from another key than its own. A certificate for it is fine there too."""
    return bool(pub and own and pub.text != own.text and not signed_for(pub, own))


def key_damage(path: str, head: bytes) -> str:
    """What copying did to a private key that keeps ssh from reading it. Empty if we see nothing. head is key_head()'s.

    Only looks at the end, and never keeps anything of it.
    """
    if not KEY_HEADER.match(head):
        return ""
    if re.match(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[ \t]*[\w+/]", head):
        return ITS_ALL_ON_ONE_LINE
    with suppress(OSError), open(path, "rb", buffering=0) as f:
        size = os.fstat(f.fileno()).st_size
        f.seek(-min(1 << 16, size), os.SEEK_END)
        if size < 1 << 16 and not re.search(rb"-----END [A-Z0-9 ]*-----", f.read(1 << 16)):  # a certificate or anything else behind it is fine
            return IT_GOT_CUT_OFF_LINE
    if not head.startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----"):
        return ""  # others put up with the rest
    if b"\r" in head:
        return IT_HAS_WINDOWS_LINE_ENDS.format(path=_shell(tilde(path)))
    with suppress(OSError), open(path, "rb", buffering=0) as f:
        end = b"-----END OPENSSH PRIVATE KEY-----"
        f.seek(-min(200, os.fstat(f.fileno()).st_size), os.SEEK_END)
        after = f.read(200).partition(end)
        if after[1] and re.match(rb"[ \t]", after[2]):
            return THERES_SPACE_BEHIND_ITS_LAST
        if after[1] and not after[2]:  # anything behind it is fine with ssh
            return LINE_BREAK_AT_END.format(path=_shell(tilde(path)))
    return ""


def has_passphrase(head: bytes) -> bool | None:
    """Whether a private key is locked, going by key_head(). None if that doesn't say."""
    found = KEY_HEADER.match(head)
    if not found:
        return None
    kind, rest = found[1].strip(), head[found.end():]
    if kind == b"ENCRYPTED":
        return True
    if not kind:
        return False  # the locked kind has another header
    if kind != b"OPENSSH":
        return rest.startswith(b"Proc-Type: 4,ENCRYPTED") if len(rest) >= 22 else None
    text = re.sub(rb"\s", b"", rest)
    try:
        data = base64.b64decode(text[:len(text) // 4 * 4])
    except (binascii.Error, ValueError):
        return None
    # a magic word, then the cipher with its length in front
    size = int.from_bytes(data[15:19], "big")
    if not data.startswith(b"openssh-key-v1\0") or len(data) < 19 + size:
        return None
    return data[19:19 + size] != b"none"


def agent_keys(socket: str) -> tuple[list[PublicKey], str]:
    """The public keys an ssh-agent holds, and in words why there are none to show. socket is its SSH_AUTH_SOCK.

    Asks nothing else of it.
    """
    if not socket:
        return [], NO_SSH_AGENT_IS_RUNNING
    try:
        out = subprocess.run(["ssh-add", "-L"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             errors="replace", timeout=5, env={**os.environ, "SSH_AUTH_SOCK": socket})
    except subprocess.TimeoutExpired:
        return [], YOUR_SSH_AGENT_DOESNT_ANSWER
    except (OSError, ValueError):
        return [], CANT_RUN_SSH_ADD
    if out.returncode == 1 and "no identities" in (out.stdout + out.stderr).lower():
        return [], ""
    if out.returncode:
        return [], CANT_REACH_YOUR_SSH_AGENT
    return [k for k in map(read_public, out.stdout.splitlines()) if k], ""


class KeyUse(NamedTuple):
    """Somebody who uses a key."""
    name: str  # the alias, or Defaults, a wildcard, a Match, a file
    row: Row | None  # where it is in the host list, None if it isn't there
    via: str  # where it gets the key if it doesn't set it itself


def _bad_env(value: str) -> str:
    """What's wrong with a ${NAME} in a path, "" if nothing is. ssh -G takes these, and then every connection dies of it."""
    if not re.search(r"\$\{", value):
        return ""
    if re.search(r"\$\{\}|\$\{[^}]*$", value):
        return SSH_FILLS_IN_NAME + \
            (THERES_NO_NAME if "${}" in value else IS_MISSING)
    unset = next((n for n in re.findall(r"\$\{([^}]*)\}", value) if n not in os.environ), "")
    return VARIABLE_ISNT_SET.format(unset=unset) if unset else ""


@dataclass(eq=False)
class KeyFile:
    """One row of the keys screen."""
    value: str  # how the config spells it, or would
    path: str | None  # the real one. None if it isn't a whole path or only ssh knows
    uses: dict[tuple[bool, str], KeyUse]  # by whether it's a single host, and name
    head: bytes = b""  # see key_head()
    public: PublicKey | None = None  # from the key itself if it says, or else its .pub
    sure: bool = False  # it's from the key itself
    swapped: bool = False  # and its .pub belongs to another key
    standard: bool = False  # ssh tries it for hosts without a key
    maybe: bool = False  # something only ssh can follow may give those hosts one after all
    half: bool = False  # the config names its .pub
    state: str = ""  # what's wrong, empty if nothing is
    why: str = ""  # and what that means
    fixable: bool = False  # chmod is all it takes

    @property
    def name(self) -> str:
        """The file name."""
        return os.path.basename(self.path or self.value) or self.value

    @property
    def usable(self) -> bool:
        """Whether there's any point in giving it to a host."""
        return self.path is not None and self.state not in (NOT_FOUND, FOLDER, NOT_KEY, DAMAGED)

    @property
    def serious(self) -> bool:
        """Whether its state means ssh can't use it, and not only that it's odd."""
        return self.state not in ("", CANT_TELL, ONLY_PUB)

    def look(self) -> None:
        """Fill in public, sure and swapped."""
        path = self.path or ""
        self.public = load_public(path if path.endswith(".pub") else path + ".pub")
        own = public_inside(path)
        if own:
            self.know(own)

    def know(self, own: PublicKey) -> None:
        """Take in what its public half really is. From the key itself, or the agent just got it."""
        self.sure, self.swapped = True, self.swapped or strangers(self.public, own)
        if not self.public or self.public.text != own.text:
            self.public = own  # the .pub's is better if they agree, it has the comment

    def judge(self) -> None:
        """Fill in state, why and fixable from what the file is like. Only reads its end, to see if it got cut off."""
        self.state, self.why, self.fixable = "", "", False
        if self.path is None:
            user = self.value[1:].partition("/")[0]
            if _bad_env(self.value):
                self.state, self.why = CANT_WORK, _bad_env(self.value)
            elif self.value.startswith("~") and os.path.expanduser(self.value) == self.value:
                self.state, self.why = CANT_WORK, STANDS_FOR_HOME_FOLDER.format(user=user, user2=user)
            elif "%" in self.value or "${" in self.value:
                self.state, self.why = CANT_TELL, ONLY_SSH_KNOWS_WHICH_FILE
            else:
                self.state, self.why = NO_FOLDER, \
                    SSH_LOOKS
            return
        try:
            st = os.stat(self.path)
        except (OSError, ValueError) as e:
            if isinstance(e, PermissionError):
                self.state, self.why = CANT_BE_READ, YOU_HAVE_NO_ACCESS
            elif self.public:
                self.state = ONLY_PUB
                self.why = PRIVATE_HALF_ISNT_HERE
            else:
                self.state, self.why = NOT_FOUND, FILE_ISNT_THERE_SO_SSH
            return
        mine = st.st_uid == os.getuid()
        if stat.S_ISDIR(st.st_mode):
            self.state, self.why = FOLDER, SSH_NEEDS_KEY_FILE_ITSELF
        elif self.path.endswith(".pub") and self.public:
            self.state = ONLY_PUB
            self.why = PRIVATE_HALF_ISNT_HERE
        elif mine and st.st_mode & 0o077:
            self.state, self.fixable = OPEN_TO_OTHERS, True
            self.why = OTHER_USERS_ON_THIS_MACHINE
        elif not os.access(self.path, os.R_OK):
            self.state, self.fixable = CANT_BE_READ, mine
            self.why = YOU_ARENT_ALLOWED_TO_READ if mine else \
                IT_BELONGS_TO_ANOTHER_USER
        elif self.head.startswith(b"PuTTY-User-Key-File"):
            self.state = NOT_KEY
            self.why = ITS_IN_PUTTYS_OWN_FORMAT
        else:
            damage = key_damage(self.path, self.head)
            if damage:
                self.state, self.why = DAMAGED, damage
            elif not KEY_HEADER.match(self.head):
                self.state, self.why = NOT_KEY, IT_DOESNT_LOOK_LIKE_PRIVATE


def _key_file(path: str) -> KeyFile:
    """The row for a private key, nobody uses it yet."""
    # % means something to ssh
    key = KeyFile(tilde(path).replace("%", "%%"), path, {}, key_head(path))
    key.look()
    return key


def private_files(ssh_dir: str) -> dict[str, KeyFile]:
    """The private keys in a folder by path, the same ones find_keys() has."""
    found = {}
    with suppress(OSError):
        for name in sorted(os.listdir(ssh_dir)):
            path = os.path.join(ssh_dir, name)
            if KEY_HEADER.match(key_head(path)):
                found[path] = _key_file(path)
    return found


STANDARD_KEYS = ("id_rsa", "id_ecdsa", "id_ecdsa_sk", "id_ed25519", "id_ed25519_sk")


def scan_keys(ssh_dir: str, doc: Document, sources: list[Source], rows: list[Row],
              more: Iterable[str] = ()) -> list[KeyFile]:
    """Every private key in ssh_dir and every other one the config names, with who uses it.

    rows are host_rows()'s. more are paths to list too, if there's a key.
    """
    keys = private_files(ssh_dir)
    keys.update((p, _key_file(p)) for p in sorted(more) if p not in keys and KEY_HEADER.match(key_head(p)))
    same: dict[tuple[int, int], KeyFile] = {}  # links, and other spellings where case doesn't matter
    for key in keys.values():
        with suppress(OSError, TypeError):
            st = os.stat(key.path)  # type: ignore[arg-type]
            same.setdefault((st.st_dev, st.st_ino), key)
    known: dict[str, KeyFile] = {}  # by value, the ones that are the same for every host

    def entry(value: str, name: str, first: Callable[[str], str]) -> KeyFile:
        """The key a value stands for when connecting to name. first looks up its other settings."""
        if value in known:
            return known[value]
        path, each = os.path.expanduser(value), re.search("%[^%dui]", value.replace("%%", "")) is not None
        if "%" in value or "${" in value:
            host = (first("hostname").replace("%h", name).replace("%%", "%") or name).lower()  # ssh does that too
            filled = None if each and not name else fill_tokens(
                value, name, {"hostname": [host], "user": [first("user") or local_user()],
                              "port": [first("port") or "22"]})
            path = os.path.expanduser(filled) if filled else ""
        whole = os.path.normpath(path) if os.path.isabs(path) else None
        key = keys.get(whole or value)
        if not key and whole:
            with suppress(OSError, ValueError):
                st = os.stat(whole)
                key = same.get((st.st_dev, st.st_ino))
            if not key and whole.endswith(".pub") and (whole[:-4] in keys or KEY_HEADER.match(key_head(whole[:-4]))):
                key = keys[whole[:-4]] = keys.get(whole[:-4]) or _key_file(whole[:-4])
                key.half = True
        if not key:
            spelled = value if not each or not whole else tilde(whole).replace("%", "%%")
            key = keys[whole or value] = KeyFile(spelled, whole, {})
            if whole:
                key.head = key_head(whole)
                key.look()
        if not each:
            known[value] = key
        return key

    def use(key: KeyFile, use: KeyUse) -> None:
        """Note who uses it. Setting it themselves goes before getting it from elsewhere."""
        slot = bool(use.row and use.row.alias), use.name
        if slot not in key.uses or key.uses[slot].via and not use.via:
            key.uses[slot] = use

    def values(block: Block) -> list[str]:
        return [v for v in get_values(block, "identityfile") if v]

    files = [(None, doc, True)] + [(s.path, s.doc, s.listed) for s in sources]
    blocks = [(path, b, listed) for path, d, listed in files for b in d.blocks()]
    sets = {id(b): values(b) for _, b, _ in blocks}
    # only the ones with a key, or every host goes through the top of every file
    reach = Reach([b for _, b, listed in blocks if listed and b.kind != "match" and sets[id(b)]])
    everyone = any(sets[id(b)] for _, b, listed in blocks if listed and applies(b, None))
    standard = [keys[p] for p in (os.path.join(ssh_dir, n) for n in STANDARD_KEYS) if p in keys]
    unsure = any(sets[id(b)] for _, b, listed in blocks if not listed or b.kind == "match")
    for key in standard:
        key.standard, key.maybe = not everyone, unsure
    shared = {id(r.block.header): r for r in rows if not r.alias}
    for path, b, listed in blocks:
        if path or not any(map(is_concrete, b.patterns)):
            if sets[id(b)] and not (listed and any(map(is_concrete, b.patterns))):
                row = shared.get(id(b.header)) if b.header else None
                spot = _spot(b) if not path else WHERE_IN_FILE.format(where=_spot(b), file=tilde(path))
                for v in sets[id(b)]:
                    if v.lower() != "none":
                        use(entry(v, "", lambda _: ""), KeyUse(spot, row, ""))
    done, order = set(), Order(doc, "", sources)  # reach has the included files last, whatever the order
    for row in rows:
        if not row.alias or row.alias in done:
            continue
        done.add(row.alias)
        near = reach.blocks(row.alias)

        def first(option: str, alias: str = row.alias) -> str:
            """What the host ends up with for an option, going by the files alone."""
            return next((v for b in order.all_for(alias) for v in get_values(b, option)), "")
        own = [(b, v) for b in near for v in sets[id(b)]]
        for b, v in own:
            if v.lower() != "none":
                use(entry(v, row.alias, first), KeyUse(row.alias, row, "" if row.alias in b.patterns else _spot(b)))
        for key in standard if not own else []:
            use(key, KeyUse(row.alias, row, NO_KEY_SET))
    for key in keys.values():
        key.judge()
    return sorted(keys.values(), key=lambda k: (
        k.state == NOT_FOUND, not k.uses and not k.standard, k.state == CANT_TELL, by_name(k.name)))
