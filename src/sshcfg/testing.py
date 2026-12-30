"""Testing if hosts let you in, many at once."""
from __future__ import annotations

import errno
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager, suppress
from typing import Iterator, Mapping, NamedTuple

from .check import _wanted_commands, ssh_algorithms, unsupported
from .effective import Hop, _next_stop, _read_g, goes_around, jump_chain
from .failures import (
    _ASKED, _BAD_CERT, _NOT_OURS, _NO_REVOKED, _REVOKED_BY, _blind_keys, _keys_said, _left_out, _too_short, before_peer,
    first_step, logged_in, never_asks, probe_arrived, turned_off,
)
from .files import scratch_dir
from .hosts import INVALID_NAME, few
from .includes import Row, _BadInclude, ssh_home, stand_in
from .model import FIELD, Document, quote_arg
from .screen import fit, tilde
from .ssh import NO_SHELL, SSH_TIMEOUT
from .text import *
from .text import _ALGORITHMS, _SHORT_RSA

# --- testing hosts ---
#
# Real ssh logs in and we stop it right there, so no shell, command or forward ever starts. It reads a config of ours
# with a few settings in front of theirs. Options on the command line won't do: ssh doesn't hand those on to jump hosts.

TEST_TICK = 50  # ms between looks at the running ones
TESTS_AT_ONCE = 8
TESTS_PER_SERVER = 3  # sshd drops logins if too many are pending, and a jump host gets one for every host behind it
TEST_ANSWER = 10  # seconds for a server to answer, if the config doesn't say
TEST_LOGIN = 15  # and on top of that for logging in
HANDFUL = 5  # more than this and we ask first
# the first value wins, so these beat whatever the config says. LogLevel is for jump hosts, the test itself has its own
TEST_FIRST = (
    "BatchMode yes", "StrictHostKeyChecking yes", "UpdateHostKeys no", "CheckHostIP no", "AddKeysToAgent no",
    "ControlMaster no", "PermitLocalCommand no", "RemoteCommand none", "ClearAllForwardings yes", "ForwardAgent no",
    "ForwardX11 no", "Tunnel no", "ConnectionAttempts 1", "VisualHostKey no", "LogLevel INFO")


class Verdict(NamedTuple):
    """How a test went."""
    kind: str  # works, asks (it will once you connect), fails, or none if it never got tested or something changed since
    text: str  # for the list
    why: str  # what it means and what to do about it
    key: str = ""  # the setting to look at if it fails, or changed if its host key did
    said: tuple[str, ...] = ()  # ssh's own words


class HostTest:
    """One host on the test screen."""
    def __init__(self, row: Row) -> None:
        """row has to have an alias."""
        self.row = row
        self.alias = row.alias or ""
        self.verdict: Verdict | None = None  # None until it's done
        self.plan: TestPlan | None = None  # None until ssh -G said how it connects
        self.started = 0.0  # monotonic time, 0 while it waits
        self.took = 0.0  # seconds, once it's done


class TestPlan(NamedTuple):
    """What we need to know about a host to test it."""
    values: dict[str, list[str]]  # from ssh -G
    hops: list[Hop]  # nearest first
    server: str  # the one this machine connects to itself, or the command that does
    answer: int  # seconds to wait for one
    settings: dict[str, dict[str, list[str]]] = {}  # what ssh -G says about the jump hosts, by name


class TestRun(NamedTuple):
    """A process of ours, and what it's for."""
    process: subprocess.Popen[bytes]
    test: HostTest
    asking: tuple[str, tuple[str, ...]] | None  # the host and arguments of an ssh -G, None for the real thing
    files: str  # what its output files start with
    log: str  # the file with ssh's own messages, empty for ssh -G
    until: float  # monotonic time


class _NotAsked(Exception):
    """ssh -G has to run first. Carries the host and the arguments."""


def _with_reason(reason: str, port: str) -> tuple[str, str, str]:
    """Why a connection failed: for the list, in full, and the setting to look at.

    reason is the system's text, port is what we tried and only for the explanation.
    """
    low = reason.lower()
    if "refused" in low:
        return CONNECTION_REFUSED, MACHINE_IS_THERE_BUT_NOTHING.format(port=port), "port"
    if "timed out" in low:
        return TIMED_OUT, MACHINE_MAY_BE_OFF_ADDRESS, "hostname"
    if re.search("no route|unreachable|host is down", low):
        return NO_WAY_TO_GET_THERE, CHECK_ADDRESS_AND_THAT_YOURE, "hostname"
    if re.search("not known|name resolution|no address|nodename", low):
        return NAME_NOT_FOUND, CHECK_ADDRESS_AND_THAT_YOURE, "hostname"
    return clean_end(reason), CHECK_ADDRESS_AND_PORT, "hostname"


def clean_end(text: str) -> str:
    """One of ssh's messages, ready to go inside a sentence."""
    return text.strip().rstrip(".")


def _key_names(log: str, what: str) -> list[str]:
    """_keys_said(), for the user."""
    return [tilde(name) for name in _keys_said(log, what)]


SOCKET_LIMIT = 108 if sys.platform == "linux" else 104  # what the system has room for, with the zero at the end


def socket_too_long(values: dict[str, list[str]]) -> bool:
    """Whether the shared socket path is one ssh won't even start with. values is what ssh -G says."""
    path = os.path.expanduser(values.get("controlpath", ["none"])[0])
    return path != "none" and len(os.fsencode(path)) >= SOCKET_LIMIT


def socket_trouble(values: dict[str, list[str]]) -> str:
    """Why ssh can't share a connection the way the config says, in a sentence. values is what ssh -G says."""
    path = os.path.expanduser(values.get("controlpath", ["none"])[0])
    room = SOCKET_LIMIT
    if socket_too_long(values):  # it looks for one there even if it may not make any
        return IS_CHARACTERS_LONG_AND_SSH.format(path=tilde(path), fsencode=len(os.fsencode(path)), room=room)
    if path == "none" or values.get("controlmaster", ["no"])[0] in ("no", "false") or os.path.exists(path):
        return ""
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        return FOLDER_FOLDER_DOESNT_EXIST.format(folder=tilde(folder))
    if not os.access(folder or ".", os.W_OK | os.X_OK):
        return YOU_CANT_WRITE_TO_FOLDER.format(folder=tilde(folder or '.'))
    # it makes one with 17 more characters first, and the system has a limit
    most = room - 18
    size = len(os.fsencode(path))
    return IS_CHARACTERS_LONG.format(path=tilde(path), size=size, most=most) if size > most else ""


def _login_trouble(text: str, plan: TestPlan, hop: bool) -> Verdict | None:
    """Find what stopped ssh in its messages. hop: they're from a jump host's ssh, not the one for the host itself."""
    values, hops = plan.values, plan.hops
    port = values.get("port", ["22"])[0]
    whose = JUMP_HOST if hop else ""

    # each one logs in before the next gets anywhere
    passed = len(re.findall("^Authenticated to ", text, re.M)) if hop else 0

    def named(host: str) -> str:
        """The jump host a message is about, or the address if it's the host itself."""
        if not hop:
            return host
        if passed < len(hops):
            return hops[passed].name
        return next((h.name for h in hops if host in (h.name, h.address)), hops[0].name if len(hops) == 1 else host)

    def find(pattern: str) -> re.Match[str] | None:
        return re.search(pattern, text, re.M)

    # the settings of the one that's talking
    theirs = values if not hop else plan.settings.get(hops[passed].name, {}) if passed < len(hops) else {}

    def setting(key: str) -> str:
        return theirs.get(key, [""])[0]

    def asks(short: str, why: str, then: str) -> Verdict:
        """It works once they type something. then is what ssh does about that. Fails if it may not ask."""
        if never_asks(setting):
            return Verdict("fails", f"{whose}{short}", CONFIG_KEEPS_SSH_FROM_ASKING_ANYTHING.format(why=why),
                           "proxyjump" if hop else "batchmode")
        return Verdict("asks", f"{whose}{short}", f"{why} {then}")

    # first, the name in a certificate can fake the lines below
    # the ones before it had their say, and the rest is only good up to where the server can write
    sure = before_peer(re.split("^Authenticated to .*$", text, flags=re.M)[-1] if hop else text)
    listed = setting("revokedhostkeys").lower() not in ("", "none") and not find("HOST IDENTIFICATION HAS CHANGED")
    if find("REVOKED HOST KEY") or listed and re.search(_REVOKED_BY, sure, re.M):
        return Verdict("fails", KEY_REVOKED.format(whose=whose or HOST_PART), SERVERS_KEY_IS_ON_LIST, "hostname")
    if find("HOST IDENTIFICATION HAS CHANGED"):
        m = find(r"^Offending .*key in (.+):(\d+)")
        at = OLD_ONE_IS_IN_LINE.format(m=tilde(m[1]), m2=m[2]) if m else ""
        return Verdict("fails", KEY_CHANGED.format(whose=whose or HOST_PART), THIS_ISNT_KEY_SERVER_HAD.format(at=at) + ENTER_LOOKS_CLOSER * (not hop or bool(hops) and not passed),
                       "changed" if not hop or hops and not passed else "proxyjump")
    if listed and re.search(_NO_REVOKED, sure, re.M):
        return Verdict("fails", CANT_CHECK_ITS_KEY.format(whose=whose), REVOKEDHOSTKEYS_NAMES_FILE_THAT, "proxyjump" if hop else "revokedhostkeys")
    m = find(r"^channel \d+: open failed: ([^:\n]+): ?(.*)$")
    if hop and m:
        via = hops[min(passed, len(hops)) - 1].name if hops else JUMP_HOST_2
        if passed and passed < len(hops):
            if "prohibited" in m[1]:
                return Verdict("fails", JUMP_HOST_NOT_REACHABLE, LETS_YOU_IN_BUT_DOESNT.format(via=via, name=hops[passed].name), "proxyjump")
            short, why, _ = _with_reason(m[2] or m[1], hops[passed].port or "22")
            return Verdict("fails", JUMP_HOST_NOT_REACHABLE_SHORT.format(short=short), WORKS_BUT_CANT_GET.format(via=via, name=hops[passed].name, why=why), "proxyjump")
        if "prohibited" in m[1]:
            return Verdict("fails", NOT_REACHABLE_FROM_NOT_ALLOWED.format(via=via),
                           LETS_YOU_IN_BUT_DOESNT_LET.format(via=via),
                           "proxyjump")
        short, why, key = _with_reason(m[2] or m[1], port)
        return Verdict("fails", NOT_REACHABLE.format(via=via, short=short),
                       WORKS_BUT_CANT_GET_TO.format(via=via, why=why), key)
    if hop and hops and find("^(?:mux_client_request_stdio_fwd: )?Stdio forwarding request failed: "):
        # there's no telling which one it is if there are more, only the shared one keeps quiet
        via = hops[0].name if len(hops) == 1 else JUMP_HOST_3
        return Verdict("fails", NOT_REACHABLE_FROM.format(via=via), SHARED_CONNECTION_TO_WORKS.format(via=via, this_host_the_next_one=THIS_HOST if len(hops) == 1 else NEXT_ONE, values=values.get('hostname', ['?'])[0], port=port, via2=via), "hostname" if len(hops) == 1 else "proxyjump")
    m = find(r"Could not resolve hostname (.*?): ")
    if m:
        return Verdict("fails", WHOSE_NAME_NOT_FOUND.format(whose=whose), THERES_NO_ADDRESS_FOR_CHECK.format(m=m[1]), "proxyjump" if hop else "hostname")
    m = find(_NOT_OURS)
    if m:
        return Verdict("fails", CANT_CONNECT_FROM_THERE.format(whose=whose), CONFIG_TELLS_SSH_TO_CONNECT_FROM.format(m=m[1] or m[2]), "proxyjump" if hop else "bindaddress" if m[1] else "bindinterface")
    m = find(r"^ssh: connect to host (.+) port (\d+): (.+)$")
    if m:
        short, why, key = _with_reason(m[3], m[2])
        late = short == TIMED_OUT
        return Verdict("fails", f"{whose}{short}" if late else WHOSE_NOT_REACHABLE_SHORT.format(whose=whose, short=short),
                       NAMED_PORT_M_M2.format(named=named(m[1]), m=m[2], m2=clean_end(m[3]), why=why), "proxyjump" if hop else key)
    m = find(r"^No (\S+) host key is known for (.+?) and you")
    if m or find("^Host key verification failed"):
        strict = setting("stricthostkeychecking")
        takes = strict in ("accept-new", "no", "false", "off")
        if strict in ("yes", "true"):
            return Verdict("fails", KEY_UNKNOWN.format(whose=whose or HOST_PART), ANSWERS_BUT_SSH_DOESNT_KNOW.format(whose=whose or SERVER_PART) + THERE * hop + SO_SSH_REFUSES_INSTEAD, "proxyjump" if hop else "stricthostkeychecking")
        shown = find(r"^debug1: Server host (?:key|certificate): \S+ ([^\s,]+)")
        what, its = KEY_UNKNOWN_2 if hop else HOST_KEY_UNKNOWN, ITS_SHOWN.format(shown=shown[1]) if shown and not hop else ""
        why = ANSWERS_BUT_SSH_DOESNT_KNOW_ITS.format(whose=whose or SERVER_PART)
        bad = find(_BAD_CERT)
        if bad:
            why += ITS_CERTIFICATE_DOESNT_COUNT.format(bad=clean_end(bad[1]))
        if takes:
            return Verdict("asks", f"{whose}{what}", CONNECTING_ADDS_IT_WITHOUT.format(why=why, its=its))
        return asks(what, why, CONNECT_TO_SEE_KEY.format(its=its))
    m = find(r"^(?:.*@)?(.*?):? ?Permission denied \(([^)]*)\)")
    if m:
        # the hops before it logged in fine, so this one starts after that
        text = re.split("^Authenticated to .*$", text, flags=re.M)[-1] if hop else text
        ways, keys = m[2].split(","), _key_names(text, "Offering")
        accepted = _keys_said(text, "Server accepts")
        # it takes the .pub of these, and we have nothing to sign with
        halves = {k: (why, short) for why, short, line in (
            (PRIVATE_HALF_ISNT_THERE_AND, PRIVATE_KEY_MISSING.format(whose=whose), "no such identity: {}: No such file"),
            (THATS_NOT_PUBLIC_HALF_OF, WRONG_PUB_FILE.format(whose=whose), "identity_sign: private key {} contents do not match"))
            for k in accepted if find("^" + line.replace("{}", re.escape(k)))}
        good = [tilde(k) for k in accepted if k not in halves]
        blind, locked = _blind_keys(text)
        keys += [tilde(k) for k in blind]
        theirs = plan.settings.get(named(m[1]), {}) if hop else values
        if not any(ways):
            return Verdict("fails", LETS_NOBODY_IN.format(whose=whose), TAKES_NO_WAY_OF_LOGGING.format(the_server=JUMP_HOST_NAMED.format(named=named(m[1])) if hop else SERVER), "proxyjump" if hop else "hostname")
        small = _too_short(text)
        off = turned_off(ways, setting)
        broken = find(r'^Load key "(.+)": (.+)$')
        cant = SSH_COULDNT_USE.format(broken=tilde(broken[1]), broken2=clean_end(broken[2])) if broken else ""
        failed = find(r"^sign_and_send_pubkey: signing failed for .*: (.+)$")
        if failed:
            cant += SIGNING_WITH_KEY_FAILED.format(failed=clean_end(failed[1]))
        if small:
            cant += SSH_DOESNT_USE_THAT_RSA_KEY.format(small=tilde(small[0]), short_rsa=_SHORT_RSA)
        by = JUMP_HOST_NAMED.format(named=named(m[1])) if hop else SERVER
        half = first_step(text)
        asked = {w for w in ways if w in _ASKED}
        if half and asked and off.keys() >= asked:
            return Verdict("fails", WANTS_PASSWORD_TOO.format(whose=whose), TOOK_YOUR_KEY_AND_WANTS.format(by=by, first=half, iter=next(iter(off.values()))), "proxyjump" if hop else next(iter(off.values())).lower())
        if half and not asked and "publickey" not in off:
            return Verdict("fails", WANTS_ANOTHER_KEY.format(whose=whose) if "publickey" in ways else WHOSE_WANTS_MORE_THAN.format(whose=whose),
                           TOOK_YOUR_KEY_AND_THEN.format(by=by, first=half) + (SECOND_ONE if "publickey" in ways else
                                                                     AS_WELL.format(methods=OR_PART.join(ways))),
                           "proxyjump" if hop else "identityfile")
        if half and asked:
            return asks(NEEDS_PASSWORD_OR_CODE, TOOK_YOUR_KEY_AND_WANTS_SECOND.format(by=by, first=half), CONNECT_AND_IT_ASKS)
        if good and not cant:
            return asks(NEEDS_PASSPHRASE, TAKES_BUT_IT_HAS_PASSPHRASE.format(by=by, good=good[-1]), SSH_ASKS)
        locked = [k for k in locked if os.path.exists(k) and not (broken and broken[1] == k)]
        if locked and not failed and "publickey" in ways and "publickey" not in off:
            return asks(NEEDS_PASSPHRASE, SSH_CANT_TRY_WITHOUT.format(locked=few([tilde(k) for k in locked])),
                        IT_ASKS)
        if {"password", "keyboard-interactive"} & set(ways) - set(off):
            tried = IT_DIDNT_TAKE.format(keys=few(keys)) if keys and not accepted else ""
            for k, (lack, _) in list(halves.items())[-1:]:
                tried = IT_TAKES_PUB.format(k=tilde(k), lack=lack)
            return Verdict("asks", NEEDS_PASSWORD.format(whose=whose),
                           ANSWERS_AND_ASKS_FOR_PASSWORD.format(by=by, tried=tried, cant=cant))
        for k, (lack, short) in [] if good or locked else list(halves.items())[-1:]:
            return Verdict("fails", short,
                           TAKES_PUB.format(by=by, k=tilde(k), lack=lack), "proxyjump" if hop else "identityfile")
        if hop and off:
            return Verdict("fails", JUMP_HOST_DIDNT_LET, TAKES_AND_CONFIG_TELLS_SSH.format(by=by, off=OR_PART.join(off), iter=next(iter(off.values()))), "proxyjump")
        if hop:
            return Verdict("fails", JUMP_HOST_REFUSED_YOUR_KEY, ONLY_TAKES_KEYS_AND_YOURS.format(by=by, cant=cant), "proxyjump")
        if "publickey" in off:
            return Verdict("fails", KEYS_ARE_TURNED_OFF_2, SERVER_WANTS_KEY_AND_CONFIG.format(off=off['publickey']), off["publickey"].lower())
        if off and "publickey" not in ways:
            return Verdict("fails", PASSWORDS_ARE_TURNED_OFF, SERVER_ONLY_TAKES_PASSWORD_AND.format(iter=next(iter(off.values()))), next(iter(off.values())).lower())
        old, barred, none = _left_out(text)
        if none and not keys:
            return Verdict("fails", KEY_OF_WRONG_KIND, SERVER_TAKES_NO_RSA_KEYS, "identityfile")
        if (old or barred) and not keys:
            return Verdict("fails", KEY_LEFT_OUT, SERVER_ONLY_TAKES_KEYS + (
                YOURS_IS_RSA_KEY if old else KEY_SIGNATURES_DOESNT_ALLOW.format(barred=barred)),
                "pubkeyacceptedalgorithms")
        cant += IT_WOULD_TAKE_PASSWORD_TOO * bool(off)
        offered = NONE_OF_THESE.format(keys=few(keys, 5)) if keys else SSH_HAD_NONE_TO_OFFER
        return Verdict("fails", KEY_REFUSED, (SERVER_ONLY_TAKES_KEYS if not off else IT_DIDNT_LET) + (
            offered if not (broken or failed) else YOUR_KEY_CANT_BE_USED) + CHECK_KEY_AND_USER_SERVER.format(cant=cant, values=values.get('user', ['?'])[0]), "identityfile")
    if find("Too many authentication failures"):
        return Verdict("fails", WHOSE_TOO_MANY_WRONG_KEYS.format(whose=whose), SSH_OFFERED_MORE_KEYS_THAN + (AND_TURN_ON_ONLY_OFFER if setting("identitiesonly") != "yes" else "") + ".", "proxyjump" if hop else "identityfile")
    m = find(r"^Unable to negotiate with .*?: (no matching .*?) found\. Their offer: (.*)$")
    if m:
        option = next((o for name, (o, _) in _ALGORITHMS.items() if name in m[1].lower()), "").lower()
        limited = bool(option and {*m[2].split(",")} & {*ssh_algorithms(option)[1]})
        return Verdict("fails", f"{whose}{m[1]}", SSH_AND_SERVER_HAVE_NOTHING + (
            BECAUSE_CONFIG_LIMITS_WHAT_SSH if limited else USUALLY_BECAUSE_ONE_IS_LOT) +
            SERVER_OFFERS.format(m=m[2]), "proxyjump" if hop else option if limited else "hostname")
    if find("timed out during banner exchange") and not hop and not hops and values.get("proxycommand", ["none"])[0] != "none":
        return Verdict("fails", TIMED_OUT, PROXY_COMMAND_IS_RUNNING, "proxycommand")
    if find("timed out during banner exchange"):
        return Verdict("fails", WHOSE_TIMED_OUT.format(whose=whose), SOMETHING_ACCEPTS_CONNECTION, "proxyjump" if hop else "port")
    return None


def judge_test(log: str, err: str, plan: TestPlan, late: bool = False) -> Verdict:
    """Make sense of a finished test. log is what its ssh said, err what jump hosts and proxy commands did.

    Banners from servers end up in err too, so nothing in there can make a test pass. late: we ran out of patience.
    """
    log, err = log.replace("\r\n", "\n"), err.replace("\r\n", "\n")  # any other \r counts, see log_size()
    values = plan.values
    user, host, port = (values.get(k, ["?"])[0] for k in ("user", "hostname", "port"))
    noise = re.compile("debug|OpenSSH_|Authenticated to |Transferred: |Bytes per second: |Killed by signal ")
    said = tuple(ln for ln in f"{log}\n{err}".split("\n") if ln and not noise.match(ln))[-40:]
    if probe_arrived(log):
        keys = _key_names(log, "Server accepts")
        trouble = socket_trouble(values)
        stop, own = _next_stop(values)
        if not own or re.search(r"\s-\w*S|control(master|path)", values["proxycommand"][0], re.IGNORECASE):
            stop = ""  # that ssh has its own say about it
        for name in [h.name for h in plan.hops] + [stop] * bool(stop):
            shared = socket_trouble(plan.settings.get(name, {}))
            if shared and not trouble:
                return Verdict("fails", JUMP_HOST_CANT_SHARE, LOGIN_WORKS_BUT_ONLY_WITHOUT.format(name=name, shared=shared), "proxycommand" if own else "proxyjump", said)
        if trouble:
            return Verdict("fails", SOCKET_PATH_TOO_LONG, LOGIN_WOULD_WORK_BUT_SSH.format(trouble=trouble), "controlpath",
                           said) if socket_too_long(values) else \
                Verdict("fails", CANT_SHARE_CONNECTION, LOGIN_WORKS_BUT_THEN_SSH.format(trouble=trouble), "controlpath", said)
        return Verdict("works", "works", LOGGED_IN_AS_AT_PORT.format(user=user, host=host, port=port)
                       + (WITH_KEYS.format(keys=keys[-1]) if keys else "")
                       + (THROUGH_HOPS.format(hops=AND.join(h.name for h in plan.hops)) if plan.hops else "")
                       + IT_LEFT_AGAIN_WITHOUT_RUNNING, said=said)
    met = re.search("^debug1: Remote protocol version", log, re.M)
    proxied = plan.hops or values.get("proxycommand", ["none"])[0] != "none"
    found = _login_trouble(err, plan, True) if proxied and not met else None
    if found and found.key == "proxyjump" and not plan.hops:  # an ssh in their own proxy command
        found = found._replace(key="proxycommand")
    if not found and plan.hops and not met and re.search("timed out during banner exchange", log):
        passed = len(re.findall("^Authenticated to ", err, re.M))
        found = Verdict("fails", TIMED_OUT, NO_ANSWER_FROM_PORT_THROUGH.format(host=host, port=port, name=plan.hops[-1].name), "hostname") if passed >= len(plan.hops) else \
            Verdict("fails", JUMP_HOST_STOPPED_ANSWERING, ANSWERED_BUT_LOGGING_IN_GOT.format(name=plan.hops[passed].name), "proxyjump") \
            if "debug1: Remote protocol version" in re.split("^Authenticated to .*$", err, flags=re.M)[-1] else \
            Verdict("fails", JUMP_HOST_TIMED_OUT, NO_ANSWER_FROM.format(name=plan.hops[passed].name),
                    "proxyjump")
    found = found or _login_trouble(log, plan, False)
    odd = re.search("^debug1: .*banner line 0: (.*)$", log, re.M)
    if odd and not found and not met and values.get("proxycommand", ["none"])[0] == "none" and not re.match("Not allowed at this time|Exceeded MaxStartups", odd[1]):
        found = Verdict("fails", NOT_SSH_SERVER, SOMETHING_ELSE_ANSWERS_AT_PORT.format(host=host, port=port, odd=fit(odd[1], 60)), "port")
    if late and (not found or found.kind != "asks"):
        keys = _key_names(log, "Server accepts")
        if keys:
            found = Verdict("asks", WAITS_FOR_YOUR_KEY, SERVER_TAKES_BUT_NOTHING.format(keys=keys[-1]))
        elif met:
            found = Verdict("fails", TIMED_OUT, SERVER_ANSWERED_BUT_LOGGING)
        elif not found:
            found = Verdict("fails", TIMED_OUT, NO_ANSWER_FROM_PORT_MACHINE.format(host=host, port=port), "proxyjump" if plan.hops else "hostname")
    if not found and proxied and not met:
        last = next((clean_end(ln) for ln in reversed(err.split("\n")) if ln.strip() and not noise.match(ln)), "")
        what = JUMP_HOST_FAILED if plan.hops else PROXY_COMMAND_FAILED
        if plan.hops and not last:  # it would have said something
            return Verdict("fails", HUNG_UP, LET_SSH_THROUGH_BUT_WHATEVER.format(name=plan.hops[-1].name, host=host, port=port), "port", said)
        found = Verdict("fails", what, IT_ENDED_BEFORE_SERVER_ANSWERED.format(last=': ' + last if last else ''),
                        "proxyjump" if plan.hops else "proxycommand")
    if not found and re.search("^(kex_exchange_identification|Connection (closed|reset)|Received disconnect)",
                               log, re.M):
        found = Verdict("fails", SERVER_HUNG_UP, IT_ANSWERED_AND_CLOSED_CONNECTION, "hostname")
    if not found:
        said = said[:-1] if len(said) > 1 and said[-1].startswith("invalid environment variable") else said  # the one before names it
        found = Verdict("fails", "failed",
                        SSH_SAYS.format(said=clean_end(said[-1])) if said else SSH_ENDED_WITHOUT_REASON)
    return found._replace(said=said)


def quiet_proxy(command: str, config: str) -> str:
    """The same proxy command, but an ssh in it won't ask or change anything either. Others stay as they are.

    config is the -F for it, empty to leave that alone. A later -F in the command still wins.
    """
    m = re.match(r"\s*(?:exec\s+)?(?:[^\s'\"]*/)?ssh(?=\s)", command)
    if not m:
        return command
    options = "".join(f" -o {o.replace(' ', '=')}" for o in TEST_FIRST)
    return m[0] + (f" -F {config}" if config else "") + options + " -v" + command[m.end():]


@contextmanager
def signals_later() -> Iterator[None]:
    """Hold back whatever a signal would do, so a process can't start without us remembering it.

    Not signals_held(), a program started in there would never see those signals.
    """
    came: list[int] = []
    old = {s: signal.signal(s, lambda n, _: came.append(n)) for s in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)}
    try:
        yield
    finally:
        for s, handler in old.items():
            signal.signal(s, signal.SIG_DFL if handler is None else handler)
        if came:
            os.kill(os.getpid(), came[0])


class Tester:
    """Runs the tests, a few at a time. pump() does all the work, so call it often. close() leaves nothing behind.

    Every ssh gets its own process group, which takes jump hosts and proxy commands along when we kill it. That also
    means it has no terminal, so nothing it starts can ask there.
    """
    def __init__(self, data: bytes, commands: bool, given: bool, edited: Mapping[str, bytes] = {}) -> None:
        """Set up a private folder. data is the whole config. OSError if that fails.

        commands: they agreed to Match exec. given: the config came from -F, so ssh in a proxy command doesn't read it.
        edited is as for load().
        """
        self.given = given
        self.tests: list[HostTest] = []
        self.runs: list[TestRun] = []
        self.ending: list[tuple[subprocess.Popen[bytes], float]] = []  # told to stop, and when we stop being nice
        self.changed = True  # is there anything new to show
        self.shown = 0.0  # monotonic time of the last look at it
        self.count = 0  # for file names
        self.env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY", "SSH_ASKPASS")}
        self.env["SSH_ASKPASS_REQUIRE"] = "never"  # or no terminal means a window that asks
        # older ones don't know it, and would refuse to start. With it in a config ssh slips away into the background
        fork = FIELD["port"]._replace(name="ForkAfterAuthentication", key="forkafterauthentication", type="bool",
                                      choices=())
        self.first = TEST_FIRST + (() if unsupported([fork]) else ("ForkAfterAuthentication no",))
        # ssh pastes our path into a shell command for jump hosts, without quotes
        where = tempfile.gettempdir()
        safe = re.fullmatch(r"[\w/.+-]+", where, re.A)
        self.dir = scratch_dir("sshcfg-test-", where if safe else "/tmp")
        try:
            self.load(data, commands, edited)
        except BaseException:
            self.close()
            raise

    def load(self, data: bytes, commands: bool, edited: Mapping[str, bytes] = {}) -> None:
        """Take this version of the config from now on, and forget what ssh -G said about the last one. On an OSError
        nothing changes.

        data is the whole file. commands: they agreed that it may run its commands. edited has the included files with
        unsaved edits by real path, ssh reads those instead of what's on disk.
        """
        whole = data
        stands: dict[str, str] = {}
        if edited:
            try:
                doc, stands = stand_in(Document.from_bytes(data), edited, os.path.join(ssh_home(), ".ssh"),
                                       tempfile.mkdtemp(dir=self.dir))
            except _BadInclude as e:
                raise OSError(errno.EINVAL, CANT_FOLLOW_INCLUDE.format(errors=e)) from None
            whole = doc.to_bytes()
        self.config = os.path.join(self.dir, "config")
        fresh = self.config + ".new"  # if this fails, all of it stays the old version
        try:
            with open(fresh, "wb") as f:
                f.write(whole)
            os.replace(fresh, self.config)
        except OSError:
            with suppress(OSError):
                os.unlink(fresh)
            raise
        self.data, self.commands, self.edited, self.stands = data, commands, dict(edited), stands
        self.asked: dict[tuple[str, tuple[str, ...]], dict[str, list[str]] | Verdict] = {}
        for t in self.tests:
            t.plan = None

    def left(self) -> int:
        """How many aren't done."""
        return sum(not t.verdict for t in self.tests)

    def pulse(self) -> bool:
        """pump(), and whether to draw the screen again: something changed, or the seconds are still counting."""
        self.pump()
        now = time.monotonic()
        if self.changed or (self.runs and now - self.shown > 0.25):
            self.changed, self.shown = False, now
            return True
        return False

    def pump(self) -> None:
        """See what finished and start the next ones. Only a few at a time, the keys wait for this."""
        now = time.monotonic()
        for process, until in self.ending[:]:
            if process.poll() is not None or now > until:
                self._signal(process, signal.SIGKILL)  # also gets what outlived it
                if process.poll() is not None:
                    self.ending.remove((process, until))
        for run in self.runs[:]:
            self._look(run)
        waiting = [t for t in self.tests if not t.verdict and not t.started]
        room, asking = 2, sum(bool(r.asking) for r in self.runs)
        servers = Counter(r.test.plan.server for r in self.runs if r.test.plan)
        busy = {id(r.test) for r in self.runs}
        for t in waiting:
            if not room:
                break
            if id(t) in busy:
                continue
            if not t.plan:
                # Match exec commands don't have to run on top of each other
                if asking < (1 if self.commands else 4):
                    asked = self._prepare(t)
                    asking += asked
                    room -= asked
                if not t.plan:
                    continue
            if sum(servers.values()) < TESTS_AT_ONCE and servers[t.plan.server] < TESTS_PER_SERVER:
                servers[t.plan.server] += 1
                room -= 1
                self._connect(t, t.plan)

    def _prepare(self, t: HostTest) -> bool:
        """Work out the plan from what ssh -G said so far. True if that takes another one, which is running now."""
        def ask(host: str, args: tuple[str, ...]) -> dict[str, list[str]]:
            """What it said about a host. Hosts behind the same jump host share the answer."""
            if (host, args) not in self.asked:
                raise _NotAsked(host, args)
            got = self.asked[host, args]
            if isinstance(got, dict):
                return got
            return {"loop": []} if got.key == "proxyjump" else {}
        settings: dict[str, dict[str, list[str]]] = {}

        def hop(host: str, args: tuple[str, ...]) -> dict[str, list[str]]:
            """ask(), and remember it."""
            settings[host] = ask(host, args)
            return settings[host]
        try:
            values = ask(t.alias, ())
            refused = self.asked[t.alias, ()]
            if isinstance(refused, Verdict):
                self._done(t, refused)
                return False
            hops = jump_chain(values, t.alias, hop)
        except _NotAsked as e:
            host, args = e.args
            return self._start(t, ["-F", self.config, "-T", "-G", *args, "--", host], SSH_TIMEOUT, (host, args))
        ring = next((h for h in hops if h.circle), None)
        if ring:  # ssh would start one after the other, without end
            self._done(t, Verdict("fails", JUMPS_IN_CIRCLE, goes_around(ring), "proxyjump"))
            return False
        first = hops[0] if hops else None
        command = first.command if first else values.get("proxycommand", [""])[0]
        server = command if command not in ("", "none") else (first.address or first.name) if first else \
            values.get("hostname", [t.alias])[0]
        own = values.get("connecttimeout", ["none"])[0]
        # theirs counts, that's how long they'd wait. Otherwise every jump host gets some time too
        t.plan = TestPlan(values, hops, server.lower(), min(int(own), 60) if own.isdigit() and int(own) else
                          TEST_ANSWER * (len(hops) + 1), settings)
        return False

    def _connect(self, t: HostTest, plan: TestPlan) -> None:
        """Start the real thing."""
        self.count += 1
        path = os.path.join(self.dir, str(self.count))
        lines = list(self.first)
        own = plan.values.get("proxycommand", [""])[0]
        for name, command in [(t.alias, own)] + [(h.name, h.command) for h in plan.hops]:
            quiet = quiet_proxy(command, "" if self.given else path)
            if quiet != command:
                lines += [f"Host {quote_arg(name)}", f"ProxyCommand {quiet}"]
        # the end is for whoever doesn't set one, jump hosts mostly
        lines += ["Host *", f"Include {self.config}", "Host *", f"ConnectTimeout {TEST_ANSWER}"]
        try:
            with open(path, "wb") as f:
                f.write("\n".join(lines + [""]).encode("utf-8", "surrogateescape"))
        except OSError as e:
            self._done(t, Verdict("none", NOT_TESTED, CANT_WRITE.format(dir=self.dir, strerror=e.strerror)))
            return
        t.started = time.monotonic()
        # its own log, so nothing a server or proxy command prints can pass for it.
        # A connection that's already open would say nothing about logging in, but jump hosts can use theirs
        self._start(t, ["-F", path, "-E", path + ".log", "-v", "-N", "-T", "-o", "LogLevel=DEBUG1", "-o", "ControlPath=none",
                        "-o", f"ConnectTimeout={plan.answer}", "--", t.alias], plan.answer + TEST_LOGIN,
                    log=path + ".log")

    def _start(self, t: HostTest, args: list[str], limit: float,
               asking: tuple[str, tuple[str, ...]] | None = None, log: str = "") -> bool:
        """Run ssh with args for a test, and stop it after limit seconds.

        False if it won't start, and then the test is over. asking and log are as in TestRun.
        """
        self.count += 1
        files = os.path.join(self.dir, str(self.count))
        # same trick as in _ssh_g(). For the real thing a proxy command needs the shell
        env = {**self.env, "SHELL": NO_SHELL} if asking and not self.commands else self.env
        try:
            with open(files + ".out", "wb") as out, open(files + ".err", "wb") as err, signals_later():
                process = subprocess.Popen(["ssh", *args], stdin=subprocess.DEVNULL, stdout=out, stderr=err, env=env,
                                           start_new_session=True)
                self.runs.append(TestRun(process, t, asking, files, log, time.monotonic() + limit))
        except (OSError, ValueError) as e:  # ValueError is a NUL in the alias
            why = SSH_NOT_FOUND if isinstance(e, FileNotFoundError) else getattr(e, "strerror", None) or str(e)
            self._done(t, Verdict("none", NOT_TESTED, CANT_RUN_SSH_WHY.format(why=why)))
            return False
        self.changed = self.changed or not asking
        return True

    @staticmethod
    def _slurp(path: str) -> str:
        """What's in one of our files so far. Empty if ssh hasn't made it yet."""
        try:
            with open(path, "rb") as f:
                return f.read(1 << 20).decode("utf-8", "replace")
        except OSError:
            return ""

    def _look(self, run: TestRun) -> None:
        """Did it get anywhere?"""
        ended = run.process.poll() is not None
        late = not ended and time.monotonic() > run.until
        if run.asking:
            if ended or late:
                self.runs.remove(run)
                self._stop(run.process)
                self.asked[run.asking] = _read_g(self._slurp(run.files + ".out")) if run.process.returncode == 0 else \
                    Verdict("none", NOT_TESTED, SSH_CRASHED_WHEN_IT_SHOULD) if ended and run.process.returncode < 0 else \
                    self._refused(self._slurp(run.files + ".err"), late, run.asking[0])
            return
        said = self._slurp(run.log)
        if ended or late or logged_in(said):
            assert run.test.plan  # or it wouldn't have started
            self.runs.remove(run)
            self._stop(run.process)
            self._done(run.test, judge_test(said, self._slurp(run.files + ".err"), run.test.plan, late))

    def _refused(self, err: str, late: bool, name: str) -> Verdict:
        """Why ssh -G had nothing to say about name. err is what it printed, late means we stopped waiting for it."""
        if late:
            return Verdict("none", NOT_TESTED, SSH_TOOK_TOO_LONG_TO)
        if not self.commands and _wanted_commands(err):
            return Verdict("none", NOT_TESTED, CONFIG_RUNS_COMMANDS_NOW)
        for copy, stand in self.stands.items():
            err = err.replace(copy, tilde(stand))
        lines = [ln.replace(self.config, CONFIG).strip() for ln in err.split("\n") if ln.strip()]
        if any("jumphost loop" in ln for ln in lines):
            return Verdict("fails", JUMPS_THROUGH_ITSELF, SSH_WONT_CONNECT, "proxyjump", tuple(lines))
        if INVALID_NAME in lines:
            return Verdict("fails", SSH_REFUSES_NAME, STARTS_WITH_DASH if name.startswith("-") else THERES_CHARACTER_IN_ALIAS, "alias",
                           tuple(lines))
        text = next((ln for ln in lines if ": terminating, " not in ln), NO_REASON_GIVEN)
        return Verdict("fails", SSH_REJECTS_CONFIG, SSH_SAYS.format(said=clean_end(text)), "", tuple(lines))

    def _done(self, t: HostTest, verdict: Verdict) -> None:
        """Note down how it went."""
        t.verdict, t.took = verdict, time.monotonic() - t.started if t.started else 0.0
        self.changed = True

    def again(self, t: HostTest) -> None:
        """Put one back in line. It must be done."""
        t.verdict, t.plan, t.started, t.took = None, None, 0.0, 0.0
        self.changed = True

    @staticmethod
    def _signal(process: subprocess.Popen[bytes], signum: int) -> None:
        """Send it to everything the process started. Fine if there's nobody left."""
        with suppress(OSError):
            os.killpg(process.pid, signum)

    def _stop(self, process: subprocess.Popen[bytes]) -> None:
        """Ask it to quit. pump() makes sure of it."""
        with signals_later():
            self._signal(process, signal.SIGTERM)
            self.ending.append((process, time.monotonic() + 0.5))

    def pause(self) -> None:
        """Kill what's running now. Those tests start over with the next pump()."""
        with signals_later():  # or closing the window now could leave some running
            for run in self.runs:
                self._signal(run.process, signal.SIGTERM)
            processes = [r.process for r in self.runs] + [p for p, _ in self.ending]
            end = time.monotonic() + 0.3
            while any(p.poll() is None for p in processes) and time.monotonic() < end:
                time.sleep(0.005)
            for p in processes:
                self._signal(p, signal.SIGKILL)
            for p in processes:
                with suppress(subprocess.TimeoutExpired):  # stuck in the kernel, can't wait for that
                    p.wait(1)
            for run in self.runs:
                run.test.started = 0.0
            self.runs, self.ending, self.changed = [], [], True

    def cancel(self) -> None:
        """Stop now, and call the rest not tested."""
        self.pause()
        for t in self.tests:
            if not t.verdict:
                self._done(t, Verdict("none", NOT_TESTED, YOU_STOPPED_BEFORE))

    def close(self) -> None:
        """Kill everything and remove our files."""
        try:
            self.pause()
        finally:
            shutil.rmtree(self.dir, ignore_errors=True)
