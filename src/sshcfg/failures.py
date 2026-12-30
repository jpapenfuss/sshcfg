"""Making sense of ssh -v after a login that failed, and what to do about it."""
from __future__ import annotations

import errno
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Callable, NamedTuple, Sequence

from .check import ssh_algorithms
from .commands import local_user
from .keys import STANDARD_KEYS
from .model import FIELD, quote_arg
from .problems import SOCKET, _some
from .screen import _shell, tilde
from .ssh import SSH_TIMEOUT
from .text import *
from .text import _ALGORITHMS, _SHORT_RSA

# --- why it didn't connect ---
#
# ssh's output goes straight to the terminal and we never see it, that's what keeps a session a plain ssh session.
# So after a failure, and only if they ask, a second ssh finds out: with -v, unable to ask anything, and gone
# again as soon as it's logged in. Its log goes through a private scratch folder that's removed right after, and what
# it said stays in memory until the screen closes.

# These go on top of a copy of the config, where they beat everything in it. On the command line they'd only count
# for the last stop: ssh starts another ssh for each jump host, and all that one gets is -F and -v
PROBE_FIRST = ("BatchMode yes", "ConnectionAttempts 1", "ControlMaster no", "ControlPath none",
               "ClearAllForwardings yes", "PermitLocalCommand no", "UpdateHostKeys no", "AddKeysToAgent no",
               "ForwardAgent no", "ForwardX11 no")
PROBE_LAST = "ConnectTimeout 15"  # at the bottom, so theirs wins
PROBE_WAIT = 25  # seconds for each stop on the way
PROBE_MAX = 1 << 18  # bytes, a server can send as much as it likes
_JUMP = re.compile(r"^debug1: Setting implicit ProxyCommand from ProxyJump: .* -W '?\[%h\]:%p'? (?:-- )?(\S+)$", re.M)
_OFFER = re.compile(r"debug1: Offering (?:\S+ )?public key: (.*?) ?([A-Z][\w-]*) ((?:SHA256|MD5):\S+) ?(.*)$", re.M)


@dataclass
class Failure:
    """What a second try told us about a failed connection."""
    kind: str  # what went wrong, see read_failure()
    host: str  # the stop that failed: a jump host or the host itself
    target: str  # the host they wanted
    via: str = ""  # the stop before it, empty if that's this machine
    said: str = ""  # ssh's own words
    user: str = ""
    address: str = ""
    port: str = ""
    command: str = ""  # the proxy command, unless ssh made it up for a jump host
    offered: tuple[str, ...] = ()  # keys the server didn't want: files, or names from the agent
    locked: tuple[str, ...] = ()  # keys we couldn't use without their passphrase
    known_only: tuple[str, ...] = ()  # keys the server takes, but we don't have the private half
    wrong_pub: tuple[str, ...] = ()  # key files with a .pub next to them that belongs to another key
    unsigned: str = ""  # why the agent or a security key wouldn't sign, in ssh's words
    socket: str = ""  # what's wrong with the path for shared connections, see socket_trouble()
    no_start: bool = False  # and it's so long that ssh quits right away, see socket_too_long()
    half: str = ""  # what it took if it wants a second step, see first_step()
    missing: tuple[str, ...] = ()  # key files that aren't there
    unusable: tuple[str, ...] = ()  # key files ssh can't read
    public: str = ""  # the .pub it tried to log in with, as if that was the private key
    old_rsa: bool = False  # a key was left out because ssh and the server share no signature for it
    barred: str = ""  # the kind of a key the config allows no signature for
    late: bool = False  # we stopped waiting
    shut: bool = False  # the server lets nobody log in, by any method
    short: tuple[str, ...] = ()  # RSA keys below the size the config asks for
    no_rsa: bool = False  # an RSA key was left out because the server takes none
    lonely: str = ""  # a certificate ssh has no key for
    methods: tuple[str, ...] = ()  # what the server lets people log in with
    fingerprint: str = ""  # of the key the server showed
    known: tuple[str, int, str] | None = None  # file, line and name of the host key ssh remembers
    option: str = ""  # the one that lists the algorithms they don't share
    offer: tuple[str, ...] = ()  # the server's


class Try(NamedTuple):
    """Something to do about a failure, one row on the screen."""
    label: str
    help: str
    key: str = ""  # lowercase setting Enter goes to
    add: str = ""  # or the value Enter adds to it
    on: str = ""  # the host it's about, if that isn't the one that failed
    forget: bool = False  # Enter removes the old host key
    install: bool = False  # Enter puts their public key on the server


def probe_config(live: bytes, system: str | None, fork: bool) -> bytes:
    """The config for the second try: theirs, unable to ask, forward, share or write anything.

    live is their file. system is the system-wide one, None with -F. fork: they use ForkAfterAuthentication, which older
    ssh don't know.
    """
    first = PROBE_FIRST + (("ForkAfterAuthentication no",) if fork else ())
    text = live if not live or live.endswith(b"\n") else live + b"\n"
    last = f"Host *\n{PROBE_LAST}\n"
    if system:
        last = f"Host *\nInclude {quote_arg(system)}\n{last}"
    return "".join(f"{ln}\n" for ln in first).encode() + text + last.encode("utf-8", "surrogateescape")


def logged_in(own: str) -> bool:
    """True once ssh is logged in at the last stop. own is what it wrote in its log so far.

    A server can get that line in there itself, before ssh looks at its key. So it only counts if ssh was done with
    that, which is when it switches to the new keys, before the server had a say. After a host certificate the line has
    to be further down than its name can reach, see cert_reach(): ssh doesn't read on until it checked the key.
    """
    if not re.search("^Authenticated to ", own, re.M):
        return False
    m, cert = _PEER.search(own), _HOST_CERT.search(own)
    if cert and (not m or cert.start() < m.start()) and cert_reach(own, cert) != cert.end():
        # what ssh says next, in case the login itself is still within reach
        return bool(re.search(r"^(?:Authenticated to |debug1: Entering interactive session\.$|debug1: client_input_global_request: )",
                              own[cert_reach(own, cert):], re.M))
    return bool(re.search("^debug1: SSH2_MSG_NEWKEYS received", before_peer(own), re.M))


def probe_arrived(own: str) -> bool:
    """logged_in(), and nothing's wrong with the server's key. With StrictHostKeyChecking no ssh goes on all the same."""
    return logged_in(own) and not re.search("^(?:Host key verification failed|@.*(?:IDENTIFICATION HAS CHANGED|REVOKED))",
                                            own, re.M)


def jump_stops(own: str, around: str) -> list[str]:
    """The jump hosts in read_failure()'s two texts, in the order ssh gets to them."""
    # all of them are named before the first server has a chance to say something
    return [stop for text in (around, own) for stop in _JUMP.findall(
        re.split("^(?:.*Remote protocol version|Authenticated to )", text, maxsplit=1, flags=re.M)[0])[::-1]]


# from RevokedHostKeys, without the big warning. And if that can't be read, ssh trusts no server at all
_REVOKED_BY = r"^Host key \S+ \S+ revoked by file .*$"
_NO_REVOKED = r"^Error checking host key .* in revoked keys file (.*?):.*$"
# ssh's own reasons and nothing else, the name in a certificate can fake a line like this
_BAD_CERT = "^Certificate invalid: (expired|not yet valid|name is not a listed principal|not a host certificate)$"
# a BindAddress or BindInterface this machine doesn't have
_NOT_OURS = r"^(?:bind (\S+): Can(?:'t|not) assign |getifaddrs: (\S+): no suitable ).*$"
# where a server's own words start: its goodbye, debug messages or algorithms
_PEER = re.compile(r"^(?:debug1: Remote: |Received disconnect from |Disconnected from |.*Their offer: |"
                   r"debug1: kex_(?:input_ext_info|ext_info_client_parse): |(?:debug1: )?Authentications that can continue: )",
                   re.M)
# the name in a host certificate too. If that has line breaks, the end of the line shows up somewhere below
_HOST_CERT = re.compile(r'^(debug1: Server host certificate: \S+ [^\s,]+)(, serial \d+ ID "[^"\n]*" CA \S+ \S+ valid [^"\n]*$)?', re.M)
_CERT_END = re.compile(r'" CA \S+ \S+ valid ')
LOG_LINE = 1000  # characters. ssh cuts its messages off at 1024, and then the real end is missing


def log_size(log: str) -> int:
    """How long that was in ssh's log at most. Every line break can have been two characters there."""
    return len(log) + log.count("\n")


def cert_reach(log: str, cert: re.Match[str]) -> int:
    """Where in log the lines end that the name in a host certificate can have written. cert is where _HOST_CERT found it.

    That's the end of its own line if the name did nothing: the line is whole and nothing got cut off. ssh cuts where
    LOG_LINE characters or a few more are full and breaks the line there, so if it did, it was at one of the line
    breaks that can be that far down, and the last of them is the limit.
    """
    start, far = cert.start(), cert.start() + LOG_LINE + 50
    breaks = [m.start() for m in re.finditer("\n", log[:far + 1]) if m.start() > start]
    if len(log) <= far and not log.endswith("\n"):
        breaks.append(len(log))  # still writing
    cuts = [n for n in breaks if log_size(log[start:n]) >= LOG_LINE]
    if cuts:
        return cuts[-1]
    return cert.end() if cert[2] and len(_CERT_END.findall(log)) == 1 else far


def before_peer(log: str) -> str:
    """The part of a log only ssh can have written. Those end up in there as they are, line breaks included."""
    m, cert = _PEER.search(log), _HOST_CERT.search(log)
    end = m.start() if m else len(log)
    if cert and cert.start() < end and cert_reach(log, cert) != cert.end():
        end = cert.end(1)
    return log[:end]


def _why_unreachable(text: str) -> str:
    """Which kind of failure ssh's reason for not connecting is, without the host's name. Empty if it's none we know."""
    for kind, words in (("name", r"could not resolve|not known|name resolution|no address associated"),
                        ("refused", "refused"), ("timeout", "timed out"),
                        ("route", "no route|unreachable|host is down|can't assign"),
                        ("blocked", "permission denied|not permitted"), ("forbidden", "prohibited")):
        if re.search(words, text, re.I):
            return kind
    return ""


def first_step(log: str) -> str:
    """What the server took if it wants more after that. Empty if it never said so."""
    took = re.findall('^(?:debug1: )?Authenticated using "?([a-z-]*).* with partial success', log, re.M)
    return "" if not took else YOUR_TICKET if took[-1].startswith("gssapi") else THIS_MACHINES_KEY if took[-1] == "hostbased" else YOUR_KEY


def _blind_keys(log: str) -> tuple[list[str], list[str]]:
    """Key files without a .pub, which ssh can't offer first: those it sent and the server refused, and those it couldn't
    open to begin with, for lack of a passphrase.
    """
    sent = re.findall("^debug1: Trying private key: (.*)\ndebug1: Authentications that can continue", log, re.M)
    return sent, [k for k in re.findall("^debug1: Trying private key: (.*)$", log, re.M) if k not in sent and k not in _too_short(log)]


def _too_short(log: str) -> list[str]:
    """RSA keys ssh finds too short."""
    return list(dict.fromkeys(re.findall(r'^(?:debug\d: )?(?:load pubkey|Load key) "(.*?)": Invalid key length', log, re.M)))


def _left_out(log: str) -> tuple[bool, str, bool]:
    """Keys ssh didn't try: whether an RSA one has no signature the server takes too, the kind of one the config rules
    out with PubkeyAcceptedAlgorithms, and whether there was an RSA one but the server takes none, whatever the signature.
    """
    # only kinds there are, Enter adds it to their config and a server could have written that line
    m = re.search(r"^debug1: Skipping ((?:ssh-rsa|ssh-ed25519|ecdsa-sha2-nistp\d{3}|sk-ssh-ed25519|sk-ecdsa-sha2-nistp256)"
                  r"(?:-cert-v01)?(?:@openssh\.com)?) key .* not in PubkeyAccepted", log, re.M)
    rsa = bool(re.search("no mutual signature algorithm|ssh-rsa key .* corresponding algorithm not supp", log))
    takes = re.findall("^debug1: .*server-sig-algs=<([^>]*)>", log, re.M)
    none = rsa and bool(takes) and not {"ssh-rsa", "rsa-sha2-256", "rsa-sha2-512"} & set(takes[-1].split(","))
    return rsa and not none, m[1] if m else "", none


def _keys_said(log: str, what: str) -> list[str]:
    """The keys in ssh's debug lines that start with what, by file or by their comment in the agent."""
    names, last = [], ""
    # before 7.8 or so the file came after the fingerprint, and "accepts" didn't name the key at all
    for said, text in re.findall(r"^debug1: (Offering|Server accepts) (?:public )?key: (.+)", log, re.M):
        m = re.match(r"(.+?) \S+ (?:SHA256|MD5):|\S+ (?:SHA256|MD5):\S+ (.+)", text)
        last = (m[1] or m[2]) if m else last
        if said == what and last:
            names.append(last)
    return list(dict.fromkeys(names))


def read_failure(own: str, target: str, path: str = "", late: bool = False, around: str = "",
                 key_name: str = "") -> Failure:
    """Make sense of ssh -v. path is the config it used, late means we stopped waiting for it.

    own is ssh's log. around is what else came out: the ssh for each jump host, proxy commands, and what the servers
    say before the login. Any of those can write lines that look like ssh's, about whatever host they like. So who the
    target is and which key it has only ever comes from own, and a jump host only speaks for itself.
    key_name is the target's HostKeyAlias, the log alone could be lying about that.

    Kinds: works, config, bind, permissions, changed, revoked, revokes, unknown, algorithms, many, variable, token, denied,
    proxy, not_ssh, closed, mute, silent, other, and those of _why_unreachable().
    """
    stops = jump_stops(own, around) + [target]
    greeted = "Remote protocol version" in own
    # each ssh logs in before the next one gets anywhere, so logins split the output by stop
    parts = re.split(r"^Authenticated to .*$", around, flags=re.M)
    at, now = len(stops) - 1, own
    if at and not greeted and len(parts) <= at:
        at = len(parts) - 1
        now = parts[at]
        greeted = "Remote protocol version" in now
    elif at and not greeted:  # the last jump host says why it gets no further
        now += "\n".join(re.findall("^(?:debug1: channel_connect_stdio_fwd: |channel \\d+: open failed: ).*$", parts[-1], re.M))
    f = Failure("other", stops[at], target, stops[at - 1] if at else "", late=late)
    lines = [ln for ln in now.split("\n") if ln.strip() and not ln.startswith(("debug", "OpenSSH_"))]

    def said(pattern: str) -> re.Match[str] | None:
        """Look for a line and remember it as what ssh said."""
        m = re.search(pattern, now, re.M | re.I)
        if m:
            f.said = m[0].strip()
        return m

    if probe_arrived(own):
        f.kind = "works"
        return f
    if path and any(ln.startswith(path) for ln in (own + "\n" + around).split("\n")):
        line = next(ln for ln in (own + "\n" + around).split("\n") if ln.startswith(path))
        m = re.match(r":? line (\d+): (.*)", line[len(path):])
        f.kind = "config"
        f.said = m[2] if m else line[len(path):].strip(": ")
        return f

    commands = re.findall("^debug1: Executing proxy command: (?:exec )?(.*)$", own + "\n" + around, re.M)
    if at == 0 and len(commands) >= len(stops):  # the jump hosts take one each, so the last is theirs
        f.command = commands[len(stops) - 1]
        lines = [ln for ln in around.split("\n") if ln.strip() and not ln.startswith(("debug", "OpenSSH_"))]
    # for a later jump host it's only to show, and the ones before it had their say already
    sure = before_peer(now) if now is own or not at else now
    m = re.search(r"^debug1: Authenticating to (.*):(\d+) as '(.*)'$", sure, re.M)
    if m:
        f.address, f.port, f.user = m[1], m[2], m[3]

    m = re.search(r"^debug1: Server host (?:key|certificate): \S+ ([^\s,]+)", sure, re.M)
    f.fingerprint = m[1] if m else ""
    alias = re.search("^debug1: using hostkeyalias: (.*)$", sure, re.M)
    name = alias[1] if alias else f.address if f.port in ("", "22") else f"[{f.address}]:{f.port}"
    f.offered = tuple(dict.fromkeys((M_AGENT.format(m=m[1] or m[4]) if "agent" in m[4].split() else m[1] or m[4])
                                    for m in _OFFER.finditer(now)))
    f.short = tuple(_too_short(now))
    blind, tried = _blind_keys(now)
    f.offered = tuple(dict.fromkeys(f.offered + tuple(blind)))
    accepted = _keys_said(now, "Server accepts")
    f.missing = tuple(re.findall("^no such identity: (.*): No such file", now, re.M))
    f.unusable = tuple(k for k in re.findall('^Load key "(.*)": ', now, re.M) if k not in f.short)
    tried = [k for k in tried if k not in f.missing + f.unusable and os.path.exists(k)]
    m = re.search("^sign_and_send_pubkey: signing failed for .*: ((?:agent|device|communication) .*)$", now, re.M)
    if m:
        f.unsigned, accepted = m[1], []  # it's not about a passphrase then
    f.half = first_step(now)
    f.wrong_pub = tuple(re.findall("^identity_sign: private key (.*) contents do not match public$", now, re.M))
    f.known_only = tuple(k for k in dict.fromkeys(accepted) if k in f.missing + f.unusable + f.wrong_pub)
    f.locked = () if f.half else tuple(k for k in dict.fromkeys(accepted + tried) if k not in f.known_only)
    open_to = re.search("^Permissions .* for '(.*)' are too open", now, re.M)
    f.public = next((k for k in (*f.unusable, *(open_to.groups() if open_to else ())) if k.endswith(".pub") and not k.endswith("-cert.pub")), "")
    f.lonely = next((k for k in f.unusable if k.endswith("-cert.pub")), "")
    f.unusable = tuple(k for k in f.unusable if k != f.lonely)
    f.old_rsa, f.barred, f.no_rsa = _left_out(now)
    m = None  # the last one counts, it can want a second step
    for m in re.finditer(r"^(?:.+: )?Permission denied \((.*)\)\.?$|^debug1: Authentications that can continue: (.*)$",
                         now, re.M):
        pass
    f.methods = tuple(filter(None, (m[1] or m[2] or "").split(","))) if m else ()  # a server can have none at all
    f.shut = bool(m) and not f.methods

    if f.command and not greeted and "banner line" not in now:
        # first, it can be another ssh with troubles of its own
        f.kind = "proxy"
        f.said = next((ln for ln in lines if not re.match("@|kex_exchange|ssh_exchange|Connection (closed|reset)|banner",
                                                          ln)), "")
    elif "REVOKED HOST KEY DETECTED" in now:
        f.kind = "revoked"
    elif "REMOTE HOST IDENTIFICATION HAS CHANGED" in now:
        f.kind = "changed"
        where = re.search(r"^Offending \S+ key in (.+):(\d+)$", sure, re.M)
        named = re.search("^Host key for (.*) has changed", sure, re.M)
        # the welcome text of a jump host ends up in here too, so don't let it name some other host
        trusted = where is not None and not where[1].startswith("KnownHostsCommand-") and (now is own or at == 0) and (not alias or now is own and alias[1] == key_name)
        if where and name and trusted and (not named or named[1].lower() == name.lower()):
            f.known = where[1], int(where[2]), name
    # after the changed one, or a server could hide that by writing these itself
    elif re.search(_REVOKED_BY, before_peer(now), re.M):
        f.kind = "revoked"
    elif re.search(_NO_REVOKED, before_peer(now), re.M):
        f.kind = "revokes"
    elif said("^Host key verification failed.*$"):
        f.kind = "unknown"
        said(_BAD_CERT)
    elif m := said(r"^.*no matching (.*?)(?: method| type)? found\. Their offer: (.*)$"):
        f.option = _ALGORITHMS.get(m[1].lower(), ("",))[0]
        f.offer = tuple(a for a in m[2].split(",") if not a.startswith(("ext-info", "kex-strict")))
        f.kind = "algorithms" if f.option else "other"
    elif said("^.*Too many authentication failures.*$"):
        f.kind = "many"
    elif now is own and said(r"^(?:\w+: )?env var \$\{.*\} has no value$"):
        f.kind = "variable"
    elif said("unknown key %.?") and "percent" in now:
        f.kind = "token"
    elif said(r"^(?:.+: )?Permission denied \(.*\)\.?$"):
        # the unusable key may be the one that would have worked
        f.kind = "permissions" if "are too open" in now and not f.public else "denied"
        m = re.search("^Permissions .* are too open.*$", now, re.M)
        f.said = m[0] if m else f.said
    elif at == 0 and said(_NOT_OURS):
        f.kind = "bind"
    elif m := said(r"^(?:ssh: connect to host (.*) port (\d+)|ssh: Could not resolve hostname (.*?)): (.*)$"):
        f.address, f.port = m[1] or m[3], m[2] or f.port
        f.kind = "name" if m[3] else _why_unreachable(m[4]) or "other"  # the reason alone, the host's name is no clue
    elif at and (m := said("^channel \\d+: open failed: (.*)$")):
        f.kind = _why_unreachable(m[1]) or "other"
        m = re.search(r"^debug1: channel_connect_stdio_fwd: (.*):(\d+)", now, re.M)
        if m:
            f.address, f.port = m[1], m[2]
    elif not greeted and said("^debug1: .*banner line 0: (?:Not allowed at this time|Exceeded MaxStartups).*$"):
        f.kind, f.said = "closed", f.said.partition("line 0: ")[2]  # sshd's own words
    elif not greeted and said("^debug1: .*banner line 0: .*$"):
        f.kind, f.said = "not_ssh", f.said.partition("line 0: ")[2]
    elif len(stops) == 1 and not f.command and said("^.*timed out during banner exchange.*$"):  # else it's the way there
        f.kind = "mute"
    elif said("^.*timed out.*$"):
        f.kind = "timeout"
    elif late:
        f.kind = "silent" if greeted else "timeout"
        f.said = NOTHING_MORE_FOR_SECONDS.format(probe_wait=PROBE_WAIT * min(9, len(stops)))  # how long listen() waits
    elif said("^.*(?:Connection (?:closed|reset)|closed by remote host).*$"):
        f.kind = "closed"
    elif now is not own and re.search("^.*timed out during banner exchange", own, re.M):
        # the ssh for the host itself runs out of patience first, and ends this one before it says so
        f.kind = "silent" if greeted else "mute" if "debug1: Connection established" in now else "timeout"
    else:
        f.said = lines[-1] if lines else ""
    if not f.address:
        m = re.search(r"^debug1: Connecting to (\S+) .*port (\d+)", now, re.M)
        f.address, f.port = (m[1], m[2]) if m else ("", "")
    f.said = f.said.strip()
    if now is not own and at:  # the jump host before it could have written that
        f.fingerprint = ""
    return f


def old_algorithm(option: str, offer: tuple[str, ...]) -> str:
    """The first of a server's algorithms this ssh can still do, best one it does by itself. Empty if there's none.

    option is the setting it's for, one of those in _ALGORITHMS. offer is the server's list.
    """
    ours, usual = ssh_algorithms(option.lower())
    offer = tuple(a for a in offer if re.fullmatch(r"[\w.@-]+", a))
    return next((a for a in offer if a in usual), next((a for a in offer if a in ours or not ours), ""))


def allow_too(now: str, algorithm: str) -> str:
    """An algorithm list with one more in it. now is the setting's value. Empty if it's a list that can't take it."""
    if not now:
        return f"+{algorithm}"
    return "" if now[0] in "-^" else now if algorithm in now.lstrip("+").split(",") else f"{now},{algorithm}"


def never_asks(value: Callable[[str], str]) -> bool:
    """Whether the config keeps ssh from asking anything. value is as in turned_off()."""
    return value("batchmode").lower() in ("yes", "true")


def advise(f: Failure, value: Callable[[str], str], algorithm: str = "") -> tuple[str, list[str], list[Try]]:
    """A failure in plain words: a title, what it means, and what to try, best first.

    value gives what the config sets for the host that failed, or "". algorithm is old_algorithm()'s answer.
    """
    host, port = f.host, f.port or value("port") or "22"
    address = f.address or value("hostname") or host
    spot = ADDRESS_PORT_PORT.format(address=address, port=port)
    asker = FROM_VIA.format(via=f.via) if f.via else FROM_HERE
    network = Try(YOUR_NETWORK, ARE_YOU_ONLINE)
    addr = Try(ADDRESS, CHECK_IT_FOR_TYPOS, "hostname")
    ports = Try(PORT, IT_TRIED_PORT_SERVERS.format(port=port),
                "port")
    why: list[str]
    tries: list[Try]

    if f.kind == "works" and f.no_start:
        title = SHARED_SOCKET_PATH.format(host=host)
        why = [SSH_QUITS_BEFORE_IT_EVEN.format(socket=f.socket)]
        tries = [Try(SHARED_SOCKET_PATH_2, IS_SHORT_WHATEVER_HOST.format(socket=SOCKET),
                     "controlpath")]
    elif f.kind == "works" and f.socket:
        title = LETS_YOU_IN_BUT_CONNECTION.format(host=host)
        why = [SSH_QUITS_AFTER_LOGIN.format(socket=f.socket)]
        tries = [Try(SHARED_SOCKET_PATH_2, IS_SHORT_WHATEVER_HOST.format(socket=SOCKET),
                     "controlpath"),
                 Try(SHARE_CONNECTIONS, OR_DONT_SHARE_THEM_THEN, "controlmaster")]
    elif f.kind == "works":
        title = LETS_YOU_IN_NOW.format(host=host)
        why = [THIS_TIME_SSH_GOT]
        tries = [Try(TRY_AGAIN, GO_BACK_WITH_ESC),
                 Try(KEEPALIVE_INTERVAL, IF_IT_BREAKS_OFF_AFTER, "serveraliveinterval"),
                 Try(REMOTE_COMMAND, IF_IT_ENDS_RIGHT_AWAY,
                     "remotecommand") if value("remotecommand") else
                 Try(IF_IT_ENDS_RIGHT_AWAY_2, THEN_LOGIN_WORKS_BUT_SHELL)]
        if value("exitonforwardfailure").lower() == "yes":
            tries.insert(0, Try(REQUIRE_FORWARDS, SSH_GIVES_UP_IF,
                                "exitonforwardfailure"))
    elif f.kind == "config":
        title, why = SSH_REJECTS_SAVED_CONFIG, [IT_HAS_TO_BE_FIXED]
        tries = [Try(LOOK_AT_PROBLEMS, GO_BACK_WITH_ESC_AND)]
    elif f.kind == "name" and not f.via and not value("hostname") and address == host:
        title = HAS_NO_ADDRESS.format(host=host)
        why = [NONE_IS_SET_SO_SSH.format(host=host)]
        tries = [Try(ADDRESS, FILL_IN_SERVERS_NAME, "hostname"), network]
    elif f.kind == "name":
        title = CANT_FIND.format(address=address)
        why = [LOOKING_UP_THAT_NAME_GAVE.format(asker=asker)]
        tries = [addr, network]
    elif f.kind == "token":
        title = SSH_STUMBLES_OVER_IN_CONFIG.format(split=f.said.split()[-1])
        why = [IT_FILLS_SOMETHING]
        tries = [Try(PRIVATE_KEYS, IS_IT_IN_NAME, "identityfile"),
                 Try(LOOK_AT_PROBLEMS, GO_BACK_WITH_ESC_AND)]
    elif f.kind == "variable":
        title = CONFIG_USES_VARIABLE_THAT_ISNT
        why = [SSH_FILLS_IN_NAME_FROM]
        tries = [Try(PRIVATE_KEYS, IS_IT_IN_PATH, "identityfile"),
                 Try(LOOK_AT_PROBLEMS, GO_BACK_WITH_ESC_AND)]
    elif f.kind == "refused":
        title = REFUSES_CONNECTIONS_ON_PORT.format(host=host, port=port)
        why = [SOMETHING_AT_ANSWERED.format(address=address)]
        tries = [ports, addr, Try(SERVER, IF_IT_JUST_STARTED_WAIT)]
    elif f.kind == "mute":
        title = SOMETHING_ANSWERS_ON_PORT.format(port=port)
        why = [TAKES_CONNECTION_AND_THEN.format(spot=spot)]
        tries = [ports, addr, Try(SERVER, IF_PORT_IS_RIGHT)]
    elif f.kind == "timeout":
        title = NO_ANSWER.format(host=host)
        why = [NOTHING_CAME_BACK_FROM_MACHINE.format(spot=spot)]
        tries = [addr, network, ports, Try(
            JUMP_THROUGH, SOME_SERVERS_CAN_ONLY_BE,
            "proxyjump")]
        if value("connecttimeout").isdigit():
            tries.append(Try(CONNECT_TIMEOUT, SSH_STOPS_WAITING_AFTER, "connecttimeout"))
    elif f.kind == "route":
        title = NO_WAY_TO_GET.format(host=host)
        why = [THERES_NO_PATH.format(address=address, asker=asker)]
        tries = [network, addr, Try(JUMP_THROUGH, IF_ITS_IN_PRIVATE_NETWORK, "proxyjump")]
    elif f.kind == "blocked":
        title = NOT_ALLOWED_TO_CONNECT.format(address=address)
        why = [CONNECTION_WAS_STOPPED]
        tries = [Try(YOUR_FIREWALL, LOOK_FOR_FIREWALL_OR_SECURITY), ports]
    elif f.kind == "forbidden":
        title = DOESNT_PASS_CONNECTIONS.format(via=f.via)
        why = [YOU_CAN_LOG.format(via=f.via, host=host)]
        tries = [Try(JUMP_THROUGH, PICK_ANOTHER_SERVER_TO_GO, "proxyjump", on=f.target),
                 Try(ADMIN_OF.format(via=f.via), THEY_CAN_ALLOW)]
    elif f.kind == "denied":
        title, why, tries = _advise_denied(f, value)
    elif f.kind == "permissions":
        bad = re.search("'(.*)'", f.said)
        path = bad[1] if bad else ""
        title = YOUR_KEY_FILE_IS_OPEN
        # the log could name any file, a server can write to it
        ours = path in [os.path.expanduser(k.replace("%%", "%")) for k in value("identityfile").split(", ")] + [
            os.path.expanduser(f"~/.ssh/{k}") for k in STANDARD_KEYS]
        why = [OTHER_USERS_ON_THIS_MACHINE_HAVE_ACCESS.format(it=tilde(path) if ours else IT)]
        tries = [Try(CLOSE_IT, K_IN_LIST_SHOWS +
                     OR_RUN_CHMOD_600.format(path=_shell(tilde(path))) * ours),
                 Try(PRIVATE_KEYS, OR_PICK_ANOTHER_KEY, "identityfile")]
    elif f.kind == "many":
        title = TOO_MANY_WRONG_KEYS.format(host=host)
        many = N_1_KEY if len(f.offered) == 1 else OFFERED_KEYS.format(offered=len(f.offered) or SEVERAL)
        why = [SSH_OFFERED_AND_SERVER_HUNG.format(many=many)]
        tries = [Try(PRIVATE_KEYS, PICK_ONE_KEY, "identityfile")]
        if value("identitiesonly").lower() != "yes":
            tries.append(Try(ONLY_OFFER_THESE_KEYS, TURN_THIS_ON_SO_SSH,
                             "identitiesonly"))
    elif f.kind == "changed":
        title = SHOWS_DIFFERENT_KEY_THAN.format(host=host)
        why = [HARMLESS_SERVER,
               DANGEROUS_SOMEONE_SITS]
        if f.known:
            why.append(SSH_REMEMBERS_ANOTHER_KEY.format(known=tilde(f.known[0]), known2=f.known[1]))
        forget = Try(FORGET_OLD_KEY, ONLY_ONCE_YOU_KNOW_NEW +
                     after_forgetting(value("stricthostkeychecking")), forget=True)
        tries = [Try(ASK_FIRST, DONT_CONNECT_UNTIL_YOU_KNOW + (f.fingerprint or SSH_SHOWS_NEW)),
                 forget if f.known else
                 Try(OLD_KEY, SSHCFG_CANT_TELL_FOR_SURE)]
    elif f.kind == "revoked":
        title = SHOWS_KEY_THAT_WAS_REVOKED.format(host=host)
        why = [YOUR_KNOWN_HOSTS_FILES]
        tries = [Try(ASK_ADMIN, DONT_WORK_AROUND)]
    elif f.kind == "revokes":
        title = SSH_CANT_READ_LIST
        why = [REVOKEDHOSTKEYS_NAMES_FILE]
        tries = [Try("RevokedHostKeys", PUT_FILE_BACK, "revokedhostkeys")]
    elif f.kind == "unknown":
        strict, mute = value("stricthostkeychecking").lower() == "yes", never_asks(value)
        title = ISNT_KNOWN_HOST_YET.format(host=host)
        why = [FIRST_TIME_SSH_SHOWS_SERVERS +
               (UNKNOWN_HOST_KEYS_IS_SET if strict else
                CONFIG_KEEPS_SSH_FROM_ASKING if mute else
                IT_ONLY_GOES)]
        check = Try(CHECK_KEY, COMPARE_THIS_WITH_WHAT_SERVERS +
                    (f.fingerprint or SSH_SHOWS) +
                    ("" if strict or mute else IF_ITS_SAME_CONNECT_AGAIN))
        tries = [check, Try(UNKNOWN_HOST_KEYS, SET_IT_TO_ASK if strict else
                            ACCEPT_NEW_TAKES_NEW_KEYS,
                            "stricthostkeychecking")]
        if mute and not strict:
            tries.insert(1, Try("BatchMode", TAKE_THIS_OUT_AND_SSH, "batchmode"))
    elif f.kind == "algorithms":
        what = next(w for name, w in _ALGORITHMS.values() if name == f.option)
        label = FIELD[f.option.lower()].label if f.option.lower() in FIELD else f.option
        if algorithm in ssh_algorithms(f.option.lower())[1]:  # it's the config that's picky, or old
            title = HAS_NOTHING_CONFIG_ALLOWS.format(host=host)
            return title, [SSH_AND_SERVER_SHARE.format(what=what, offer=', '.join(f.offer)), SSH_SAID.format(said=f.said)], [
                Try(label, ENTER_ADDS_WHICH_SSH_USES.format(algorithm=algorithm),
                    f.option.lower(), algorithm)]
        title = ONLY_SPEAKS_OLDER_SSH.format(host=host)
        why = [YOUR_SSH_AND_SERVER_SHARE.format(what=what, offer=', '.join(f.offer))]
        if algorithm:
            tries = [Try(label, ENTER_ADDS_ON_TOP.format(algorithm=algorithm), f.option.lower(), algorithm)]
        else:
            why.append(YOUR_SSH_CANT_DO_ANY)
            tries = []
        tries.append(Try(SERVER, REAL_FIX_IS_NEWER_SSH))
    elif f.kind == "proxy":
        program = f.command.split(" ")[0]
        gone = re.search("not found|no such file", f.said, re.I)
        title = PROXY_COMMAND_FOR_DOESNT_WORK.format(host=host)
        why = [SSH_RUNS_IT_TO_GET.format(command=f.command),
               THERES_NO_PROGRAM_CALLED_HERE.format(program=program) if gone and program in f.said else
               ITS_STILL_RUNNING if f.late else IT_ENDED_BEFORE_SERVER]
        tries = [Try(PROXY_COMMAND, INSTALL_WHAT, "proxycommand"),
                 Try(ADDRESS, COMMAND_GETS_THIS_ADDRESS, "hostname")]
    elif f.kind == "bind":
        m, card = re.search(_NOT_OURS, f.said), not f.said.startswith("bind")
        what = NETWORK_INTERFACE.format(m=m[2]) if m and card else ADDRESS_M.format(m=m[1]) if m else "address"
        title = THIS_MACHINE_HAS_NO_NOW.format(what=what)
        why = [CONFIG_TELLS_SSH_TO_CONNECT.format(host=host)]
        tries = [Try("BindInterface" if card else BIND_ADDRESS, UNSET_IT_OR_FILL, "bindinterface" if card else "bindaddress"), Try(YOUR_NETWORK, IS_VPN_OR_CABLE)]
    elif f.kind == "not_ssh":
        title = THATS_NO_SSH_SERVER.format(port=port)
        why = [SOMETHING_ELSE_ANSWERS_AT_WEB.format(spot=spot)]
        tries = [ports, addr]
        if f.command:
            title, why = PROXY_COMMAND_FOR_DOESNT_LEAD.format(host=host), [
                SSH_RUNS_IT_TO_GET.format(command=f.command), WHAT_COMES_OUT]
            tries.insert(0, Try(PROXY_COMMAND, IT_MAY_PRINT_TEXT, "proxycommand"))
    elif f.kind == "closed":
        title = HUNG_UP_BEFORE_LOGIN.format(host=host)
        why = [IT_ANSWERED_AND_CLOSED]
        tries = [Try(WAIT_BIT, BLOCKS_AFTER_FAILED_LOGINS), ports, network]
    elif f.kind == "silent":
        title = STOPPED_ANSWERING.format(host=host)
        why = [CONNECTION_WAS_MADE_THEN]
        tries = [Try(LOOK_AROUND, IS_WINDOW_ASKING_TO_USE), network]
    else:
        title, why = CANT_TELL_WHATS_WRONG.format(host=host), [SSH_GAVE_UP_FOR_REASON]
        tries = [Try(WHAT_SSH_SAYS, SEARCH_FOR_MESSAGE_OR_ASK)]

    if f.via and f.kind in ("name", "refused", "timeout", "route"):
        why.insert(0, SSH_GOT_INTO_BUT_COULDNT.format(via=f.via, host=host, via2=f.via))
    if host != f.target:
        why.insert(0, THIS_IS_JUMP_HOST.format(target=f.target) + (SO_SSH_NEVER_GOT if f.kind != "works" else "."))
    if f.said:
        why.append(SSH_SAID.format(said=f.said))
    return title, why, tries


_ASKED = ("password", "keyboard-interactive")  # ways to log in where they type something


def turned_off(ways: Sequence[str], value: Callable[[str], str]) -> dict[str, str]:
    """Which of these ways to log in the config rules out, and with which option. value gives what it sets for one, or "".

    Only about keys and passwords, nobody misses the others.
    """
    wanted = value("preferredauthentications").lower()
    options = {"password": "PasswordAuthentication", "keyboard-interactive": "KbdInteractiveAuthentication",
               "publickey": "PubkeyAuthentication"}
    out = {}
    for way in (w for w in options if w in ways):
        if value(options[way].lower()).lower() in ("no", "false"):
            out[way] = options[way]
        elif wanted and way not in re.split(r"[,\s]+", wanted):
            out[way] = "PreferredAuthentications"
        elif way in _ASKED and never_asks(value):
            out[way] = "BatchMode"
        elif way in _ASKED and value("numberofpasswordprompts") == "0":
            out[way] = "NumberOfPasswordPrompts"
    return out


def _advise_denied(f: Failure, value: Callable[[str], str]) -> tuple[str, list[str], list[Try]]:
    """advise() for a login the server turned down. Takes and returns the same."""
    host, user = f.host, f.user
    tried = NONE_IS_SET_SO_SSH_TRIED.format(user=user) \
        if user == local_user() and not value("user") else SSH_TRIED.format(user=user)
    who = Try(USER, tried * bool(user) + IS_THAT_YOUR_NAME, "user")
    if user == "git":
        who = Try(USER, GITHUB_GITLAB_AND_LIKE_WANT, "user")
    account = ON_GITHUB_GITLAB * (user == "git")
    pick = Try(PRIVATE_KEYS, PICK_KEY, "identityfile")
    off = turned_off(f.methods, value)
    typed = [m for m in f.methods if m in ("password", "keyboard-interactive") and m not in off]
    why, tries = [], [who, pick]
    title = DOESNT_LET.format(host=host, user=user or YOU)
    if f.shut:
        return LETS_NOBODY.format(host=host), [SERVER_TAKES_NO_WAY], [
            Try(SERVER, WHOEVER_RUNS_IT_HAS), who]
    if f.public and not f.half:
        private = tilde(f.public[:-4])
        return CONFIG_NAMES_WRONG_HALF.format(host=host), [
            IS_PUBLIC_HALF.format(public=tilde(f.public), private=private)], [
            Try(PRIVATE_KEYS, PICK_INSTEAD.format(private=private), "identityfile"), who]
    if f.half and off and not typed:
        label = next(iter(off.values()))
        return WANTS_MORE_THAN.format(host=host, first=f.half), [
            SERVER_TOOK_YOUR_KEY.format(first=f.half)], [
            Try(label, TAKE_THIS_OUT_AND_SSH_ASKS, label.lower())]
    if f.half and f.methods and not typed:
        return WANTS_MORE_THAN.format(host=host, first=f.half), [
            SERVER_TOOK_YOUR_KEY_AND.format(first=f.half) + (SECOND_ONE if "publickey" in f.methods else
                                                           AS_WELL.format(methods=OR_PART.join(f.methods)))], [pick, who]
    if f.half:
        return WANTS_MORE_THAN.format(host=host, first=f.half), [
            SERVER_TOOK_YOUR_KEY_AND_THEN.format(first=f.half)], [Try(TRY_AGAIN, CONNECT_AND_TYPE), who]
    if f.unsigned:
        title = YOUR_KEY_FOR_DIDNT_SIGN.format(host=host)
        why.append(SERVER_KNOWS_KEY_BUT_LOGGING.format(unsigned=f.unsigned))
        tries = [Try(TRY_AGAIN, LOOK_FOR_WINDOW_OR_BLINKING),
                 Try(YOUR_AGENT, IT_MAY_BE_LOCKED), pick]
    elif f.known_only and not f.locked:
        key = f.known_only[0]
        # the log could name any file, and this is for one of theirs
        ours = key in [os.path.expanduser(k.replace("%%", "%")) for k in value("identityfile").split(", ")]
        make = SSH_KEYGEN_Y_F_NEW.format(key=_shell(tilde(key)), key2=_shell(tilde(key)), key3=_shell(tilde(key)), key4=_shell(tilde(key)))
        title = SSH_CANT_USE_KEY_KNOWS.format(host=host)
        why.append(SERVER_TAKES_PUB.format(key=tilde(key)) + (
            THATS_NOT_PUBLIC_HALF
            if key in f.wrong_pub else
            PRIVATE_HALF_ISNT_THERE if key in f.missing else
            SSH_CANT_READ_PRIVATE_HALF))
        tries = [pick, Try(PUB_FILE, SERVER_NEEDS_RIGHT + (
                     THIS_MAKES.format(make=make) if ours else SSH_KEYGEN_Y_MAKES))
                 if key in f.wrong_pub else
                 Try(YOUR_AGENT, IF_PASSWORD_MANAGER, "identityagent") if key in f.missing else
                 Try(KEY_FILE, IT_MAY_HAVE_BEEN_CUT), who]
    elif "publickey" in off:
        title = KEYS_ARE_TURNED_OFF.format(host=host)
        why.append(CONFIG_TELLS_SSH)
        label = off["publickey"]
        tries = [Try(label, TAKE_THIS_OUT_AND_SSH_OFFERS, label.lower()), who]
    elif f.locked:
        title = KEY_FOR_NEEDS_ITS_PASSPHRASE.format(host=host)
        why.append(SERVER_MAY_WELL_TAKE.format(locked=_some([tilde(k) for k in f.locked])))
        tries = [Try(TRY_AGAIN, SSH_ASKS_FOR_PASSPHRASE), pick, who]
        if never_asks(value):
            why[-1] = SERVER_MAY_WELL_TAKE_BUT.format(locked=_some([tilde(k) for k in f.locked]))
            tries[0] = Try("BatchMode", TAKE_THIS_OUT_AND_SSH_ASKS_OR, "batchmode")
    elif f.offered:
        why.append(IT_DIDNT_TAKE_KEY_SSH.format(any_of=ANY_OF * (len(f.offered) > 1), s='s' * (len(f.offered) > 1), offered=_some([tilde(k) for k in f.offered], 4)))
        if typed:
            tries.append(Try(INSTALL_YOUR_KEY, SERVER_MAY_NOT_KNOW, install=True))
        elif off:
            tries.append(Try(ON_SERVER_2, account or PUBLIC_HALF_OF_YOUR_KEY))
        else:
            tries.append(Try(ON_SERVER_2, account or PUBLIC_HALF_OF_YOUR_KEY_HAS))
        if user == "git":
            tries = [pick, *tries[2:], who]
    elif "publickey" in f.methods:
        why.append(SSH_HAD_NO_KEY if value("identityfile") else
                   NO_KEY_IS_SET)
        tries = [pick, who]
    if f.missing:
        why.append(NOT_THERE.format(missing=_some([tilde(k) for k in f.missing])))
    if f.unusable:
        why.append(SSH_CANT_READ_IT_ISNT.format(unusable=_some([tilde(k) for k in f.unusable])))
    if f.short:
        why.append(SSH_DOESNT_USE_THAT_RSA.format(short=_some([tilde(k) for k in f.short]), short_rsa=_SHORT_RSA))
        tries.insert(0, Try("RequiredRSASize", ALLOW_SHORTER_KEYS_HERE, "requiredrsasize")
                     if value("requiredrsasize") else Try(NEW_KEY_2, N_UNDER_K_IN_LIST))
    if f.lonely:
        why.append(THERES_CERTIFICATE_BUT_SSH_HAS.format(lonely=tilde(f.lonely)))
    if f.no_rsa:
        why.append(SSH_LEFT_OUT_RSA_KEY)
    if f.old_rsa:
        why.append(SSH_LEFT_OUT_RSA_KEY_BECAUSE)
        tries.insert(0, Try(KEY_SIGNATURES, ENTER_ADDS_SSH_RSA_WHICH, "pubkeyacceptedalgorithms", "ssh-rsa"))
    if f.barred:
        # that's the kind of key, and RSA has newer signatures
        add = f.barred.replace("ssh-rsa", "rsa-sha2-512")
        why.append(SSH_LEFT_OUT_KEY.format(barred=f.barred))
        tries.insert(0, Try(KEY_SIGNATURES, ENTER_ADDS_SO_SSH.format(add=add), "pubkeyacceptedalgorithms", add))
    shut = [m for m in off if m != "publickey"]
    if shut and not typed:
        why.append(SERVER_TAKES_PASSWORD_TOO if "publickey" in f.methods else
                   SERVER_ONLY_TAKES_PASSWORD)
        label = off["password" if "password" in shut else shut[0]]
        tries.insert(len(tries) if "publickey" in f.methods else 0,
                     Try(label, TAKE_THIS_OUT, label.lower()))
    if typed and "publickey" not in f.methods:
        why.append(THIS_SERVER_DOESNT_TAKE_KEYS)
        tries = [who]
    elif typed and not f.locked:
        why.append(IT_ALSO_TAKES_PASSWORD)
    return title, why, tries


def after_forgetting(strict: str) -> str:
    """What ssh does the next time, once it forgot a host's key. strict is StrictHostKeyChecking, or ""."""
    if strict.lower() in ("yes", "true"):
        return SSH_THEN_WONT_CONNECT_UNTIL
    if strict.lower() in ("accept-new", "no", "false", "off"):
        return SSH_THEN_TAKES_NEXT_KEY.format(strict=strict)
    return SSH_THEN_SHOWS_NEW


def host_key_lines(name: str, path: str) -> list[tuple[int, str]]:
    """The lines of a known hosts file ssh-keygen -R would drop for name, with each key's type and fingerprint.

    Raises OSError or subprocess.TimeoutExpired if ssh-keygen doesn't do its part.
    """
    run = subprocess.run(["ssh-keygen", "-l", "-F", name, "-f", path], stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, errors="replace", timeout=SSH_TIMEOUT)
    if run.returncode not in (0, 1):  # 1 is not found
        raise OSError(errno.EIO, SSH_KEYGEN_DIDNT_FINISH)
    # CA and revoked ones say so behind the number, and -R leaves those alone. A comment comes last, if there is one
    return [(int(n), " ".join(key.split()[1:3])) for n, key in
            re.findall(r"^# Host .* found: line (\d+) *\n(.*)$", run.stdout, re.M)]
