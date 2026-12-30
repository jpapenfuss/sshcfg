"""Putting a public key on a server."""
from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import subprocess
from typing import NamedTuple

from .keys import key_parts
from .text import *

# --- installing a key ---
#
# ssh-copy-id does it where it can. It decides that a key is there already by logging in, and the config's other keys
# count for that too. It also evals the path, and older ones don't know -F. In all those cases plain ssh does it.

class KeyToSend(NamedTuple):
    """What a .pub file has in it."""
    line: str  # type, key and comment. The only part that ever goes to a server
    kind: str  # like ED25519
    fingerprint: str  # as ssh -v and ssh-keygen -l write it
    alone: bool  # nothing else in the file, not even a comment line


def parse_public_key(data: bytes) -> KeyToSend:
    """Make sure it really is one public key. A ValueError says what it is instead, for after the file's name."""
    if b"PRIVATE KEY" in data:
        raise ValueError(HOLDS_PRIVATE_KEY_SO_SSHCFG)
    lines = [ln.strip() for ln in data.decode("utf-8", "surrogateescape").split("\n") if ln.strip()]
    keys = [ln for ln in lines if not ln.startswith("#")]
    if len(keys) > 1 and all(re.match(r"(ssh|ecdsa|sk)-\S+ AAAA", ln) for ln in keys):
        raise ValueError(HAS_KEYS.format(keys=len(keys)))
    match = re.fullmatch(r"((?:ssh|ecdsa|sk)-[\w@.-]+)[ \t]+([A-Za-z0-9+/]+=*)(?:[ \t].*)?", keys[0]) \
        if len(keys) == 1 else None
    try:
        blob = base64.b64decode(match[2], validate=True) if match else b""
    except binascii.Error:
        blob = b""
    # the key repeats its type, with the length in front
    if not match or "-cert-" in match[1] or len(blob) < 32 + len(match[1]) or \
            blob[:4 + len(match[1])] != len(match[1]).to_bytes(4, "big") + match[1].encode():
        raise ValueError(ISNT_PUBLIC_KEY_SO_SSHCFG)
    if not key_parts(blob):
        raise ValueError(ISNT_WHOLE_PART_OF_KEY)
    kind = next((k for k in ("ed25519", "ecdsa", "rsa") if k in match[1]), match[1]).upper()
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return KeyToSend(keys[0], kind + "-SK" * match[1].startswith("sk-"), f"SHA256:{digest}", len(lines) == 1)


def read_public_key(path: str) -> KeyToSend:
    """Read a .pub file. ValueError if it's something else, OSError if it can't be read."""
    if not os.path.isfile(path):  # opening a fifo would hang
        raise ValueError(ISNT_FILE)
    with open(path, "rb", buffering=0) as f:
        head = f.read(100)
        # never more than this of a private key, whatever it's called
        return parse_public_key(head if b"-----BEGIN" in head else head + f.read(1 << 16))


KEY_ADDED, KEY_THERE = "sshcfg: key added", "sshcfg: key already there"
# Reads the key from stdin. One line without single quotes or backslashes, so any login shell passes it on as it is.
# Same places as ssh-copy-id
ADD_KEY = "exec sh -c '" + " ".join(f"""
cd && umask 077 || exit 1;
f=.ssh/authorized_keys;
if [ -f /etc/openwrt_release ] && [ "$(id -u)" = 0 ]; then f=/etc/dropbear/authorized_keys; fi;
if [ "$(uname -s)" = Haiku ]; then f=config/settings/ssh/authorized_keys; fi;
read -r type key comment && [ -n "$key" ] || exit 1;
if grep -v "^[[:space:]]*#" "$f" 2>/dev/null | grep -qF -e "$key"; then
echo "{KEY_THERE}"; exit 0; fi;
mkdir -p "$(dirname "$f")" || exit 1;
if [ -n "$(tail -c 1 "$f" 2>/dev/null)" ]; then echo >> "$f" || exit 1; fi;
{{ printf %s "$type $key${{comment:+ $comment}}" && echo; }} >> "$f" || exit 1;
if type restorecon >/dev/null 2>&1; then restorecon -F "$(dirname "$f")" "$f"; fi;
echo "{KEY_ADDED}"
""".split("\n")).strip() + "'"


def undisturbed(values: dict[str, list[str]]) -> list[str]:
    """Options that switch off what would keep ssh from running one command and leaving. values is from ssh -G.

    Only the ones that are in the way, an older ssh doesn't know them all.
    """
    def value(key: str) -> str:
        return values.get(key, [""])[0].lower()
    return [a for wrong, option in (
        (value("remotecommand") not in ("", "none"), "RemoteCommand=none"),
        (value("requesttty") not in ("", "no", "false", "auto"), "RequestTTY=no"),
        (value("sessiontype") not in ("", "default"), "SessionType=default"),
        (value("stdinnull") in ("yes", "true"), "StdinNull=no"),
        (value("forkafterauthentication") in ("yes", "true"), "ForkAfterAuthentication=no"),
        (value("batchmode") in ("yes", "true"), "BatchMode=no"),  # or it can't ask for anything
        (value("loglevel") in ("quiet", "fatal"), "LogLevel=ERROR"),  # or it fails without a word
        (any(k in values for k in ("localforward", "remoteforward", "dynamicforward")), "ClearAllForwardings=yes"),
    ) if wrong for a in ("-o", option)]


def allow_password(values: dict[str, list[str]]) -> list[str]:
    """Options that let ssh ask for a password, if the config keeps it from that. Mostly nothing.

    values is what ssh -G says.
    """
    def off(key: str) -> bool:
        return values.get(key, ["yes"])[0].lower() in ("no", "false")
    out = []
    # each on its own, there's no telling which of them the server has
    if off("passwordauthentication"):
        out += ["-o", "PasswordAuthentication=yes"]
    if off("kbdinteractiveauthentication"):
        out += ["-o", "KbdInteractiveAuthentication=yes"]
    methods = values.get("preferredauthentications", [""])[0]
    lacks = [k for k in ("keyboard-interactive", "password") if k not in methods.split(",")]
    if methods and lacks:
        out += ["-o", f"PreferredAuthentications={','.join([methods, *lacks])}"]
    return out


def keys_off(values: dict[str, list[str]]) -> bool:
    """Whether the config keeps ssh from logging in with any key at all. values is what ssh -G says."""
    methods = values.get("preferredauthentications", [""])[0]
    return values.get("pubkeyauthentication", [""])[0].lower() in ("no", "false") or \
        bool(methods) and "publickey" not in methods.split(",")


def accepted_key(log: str) -> str:
    """Fingerprint of the key that got ssh in, from what ssh -v wrote. Empty if it doesn't say.

    A jump host logs in first and writes to the same place, so the last one counts.
    """
    found = re.findall(r"^debug1: (?:Offering public key|Server accepts key): .*?(SHA256:[\w+/]+)", log, re.M)
    return found[-1] if found else ""


def copy_id_usage() -> str | None:
    """What this ssh-copy-id says it takes. None if there is none, empty if it won't run."""
    # it asks the agent for its keys before it even looks at -h
    env = {k: v for k, v in os.environ.items() if k != "SSH_AUTH_SOCK"}
    try:
        run = subprocess.run(["ssh-copy-id", "-h"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                             errors="replace", timeout=5, env=env)
    except FileNotFoundError:
        return None
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return run.stdout + run.stderr


class Installing(NamedTuple):
    """A key on its way to a server."""
    name: str  # the private key's file name, that's what people know it by
    path: str  # the private key, which may not be there if an agent holds it
    public: KeyToSend
    saved: bool  # there's a .pub file with public in it
