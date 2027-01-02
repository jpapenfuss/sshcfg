"""Host blocks: the values in them, adding, copying, renaming and deleting, and which block counts for a host."""
from __future__ import annotations

import difflib
import os
import re
import socket
import sys
from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Callable, NamedTuple, Tuple

from .model import (
    FIELD, Block, Document, FarBlock, Line, _top_of, is_concrete, option_key, parse_line, quote_arg, split_args,
)
from .notes import _above, _keep_apart, _next_top, _retitle, _titles, note_lines
from .screen import cells, fit
from .ssh import NotChecked, _ssh_g
from .text import *
from .text import _ABOUT

if TYPE_CHECKING:
    from .ui.core import Text

# --- widgets for the options without a row ---
#
# How to ask for each option in MORE, as data. None of this is the law: ssh versions differ, so what looks
# wrong here only leads to a question, and what ssh itself accepts always goes through.


class Missing(ValueError):
    """A path that leads nowhere. They may be about to create the file, so it's only worth a mention."""


INT_MAX = 2147483647  # where ssh stops for numbers and times
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}


def read_time(text: str) -> int | None:
    """Seconds in a time the way ssh writes them: 90, 90s, 10m, 1h30m. None if it isn't one."""
    if not re.fullmatch(r"(?:[0-9]+[smhdw]?)+", text, re.I):
        return None
    total = sum(int(n) * _UNITS[unit.lower() or "s"] for n, unit in re.findall(r"([0-9]+)([a-z]?)", text, re.I))
    return total if total <= INT_MAX else None


def say_time(seconds: int) -> str:
    """Seconds in words, like 1 hour 30 minutes."""
    parts = []
    for name, size in ((DAY, 86400), (HOUR, 3600), (MINUTE, 60), (SECOND, 1)):
        n, seconds = divmod(seconds, size)
        if n:
            parts.append(f"{n} {name}{'s' * (n != 1)}")
    return " ".join(parts) or N_0_SECONDS


# These say in a few words what a value means. A ValueError is for the user: what's wrong with it, or
# what to type if there's nothing yet.

def _any_text(text: str) -> str:
    """Nothing to check."""
    return ""


def _one_word(text: str) -> str:
    """Names, which can't have spaces."""
    if re.search(r"\s", text):
        raise ValueError(THIS_TAKES_ONE_NAME_WITHOUT)
    return ""


def _number(one: str, low: int = 0, why: str = "", many: str = "") -> Callable[[str], str]:
    """A check for a whole number of something, low or more. It returns the number with its unit.

    one is the unit, many its plural if that isn't just an s. why says what's special about going below low.
    """
    def read(text: str) -> str:
        """The number with its unit."""
        if not re.fullmatch(r"[0-9]+", text) or int(text) > INT_MAX or int(text) < low:
            raise ValueError(why if why and text.isdecimal() and int(text) < low else
                             THIS_TAKES_WHOLE_NUMBER.format(low=low))
        return f"{int(text)} {one if int(text) == 1 else many or one + 's'}"
    return read


def _time(text: str) -> str:
    """A time, with or without units."""
    seconds = read_time(text)
    if seconds is None:
        raise ValueError(THIS_TAKES_TIME_LIKE_90)
    return say_time(seconds)


def _x11_time(text: str) -> str:
    """How long X11 forwarding takes new windows."""
    return NO_LIMIT if read_time(text) == 0 else AS_IF_IT_WASNT_THERE if text == "none" else _time(text)


def _idle(text: str) -> str:
    """ChannelTimeout's type=time."""
    kind, equals, value = text.partition("=")
    seconds = read_time(value)
    if not kind or not equals or seconds is None:
        raise ValueError(THIS_TAKES_KIND_AND_TIME)
    return CLOSES_AFTER_IDLE.format(say_time=say_time(seconds)) if seconds else NEVER_CLOSES


def _rekey(text: str) -> str:
    """RekeyLimit: how much, and optionally how long."""
    size, *rest = text.split() or [""]
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([KMGT]?)", size, re.I)
    if (not match and size != "default") or len(rest) > 1:
        raise ValueError(THIS_TAKES_AMOUNT_WITH_K)
    much = AS_OFTEN_AS_CIPHER
    if match:
        # whole numbers stay whole, a float can't tell the last one ssh counts to from the first it doesn't
        amount = (int(match[1]) if match[1].isdigit() else float(match[1])) * 2 ** (10 * " kmgt".index(match[2].lower() or " "))
        if amount >= 2 ** 63:
            raise ValueError(THATS_MORE_THAN_SSH)
        if 0 < amount < 16:
            raise ValueError(AMOUNT_HAS_TO_BE_16)
        if float(match[1]):
            unit = {"": "bytes", "k": "KB", "m": "MB", "g": "GB", "t": "TB"}[match[2].lower()]
            much = AFTER_MATCH_UNIT.format(match=match[1], unit=unit)
    if not rest or rest[0] == "none":
        return NEW_KEY.format(much=much)
    if read_time(rest[0]) is None:
        raise ValueError(SECOND_PART_IS_TIME)
    return NEW_KEY.format(much=much) + (OR_TIME.format(time=_time(rest[0])) if read_time(rest[0]) else "")


def _interval(text: str) -> str:
    """ObscureKeystrokeTiming's interval:80."""
    if text in ("true", "false"):  # like yes and no, only in lowercase
        return SAME_AS + {"true": "yes", "false": "no"}[text]
    if text != text.lower() and (text.lower() in ("yes", "no", "true", "false") or text.lower().startswith("interval:")):
        raise ValueError(SSH_ONLY.format(text=text.lower()))
    match = re.fullmatch(r"interval:([0-9]+)", text)
    if not match or not 1 <= int(match[1]) <= 1000:
        raise ValueError(THIS_TAKES_INTERVAL_AND_1)
    return SENDS_EVERY_MS.format(match=int(match[1]))


def _mask(text: str) -> str:
    """StreamLocalBindMask, the permissions to leave out."""
    if not re.fullmatch(r"0*[0-7]{1,3}", text):
        raise ValueError(THIS_TAKES_UP_TO_THREE)
    left = 0o666 & ~int(text, 8)
    who = [name for name, bit in ((YOU, 0o200), (YOUR_GROUP, 0o020), (EVERYONE_ELSE, 0o002)) if left & bit]
    return CAN_CONNECT.format(who=', '.join(who)) if who else NOBODY_CAN_CONNECT


def _escape(text: str) -> str:
    """EscapeChar: one character, or ^ and a letter for Ctrl."""
    if re.fullmatch(r"\^[@-_a-z]", text):
        return f"Ctrl-{text[1].upper()}"
    if text.lower() == "none":  # as it should be never gets here, it's one of the picks
        raise ValueError(SSH_ONLY.format(text="none"))
    if len(text) != 1 or not text.isascii():
        raise ValueError(THIS_TAKES_SINGLE_CHARACTER)
    return HANGS_UP.format(text=text)


def _tunnel(text: str) -> str:
    """TunnelDevice: a number here and one on the server."""
    match = re.fullmatch(r"([0-9]+|any)(?::([0-9]+|any))?", text, re.I)
    if not match or any(x and x.isdigit() and int(x) > INT_MAX - 2 for x in match.groups()):
        raise ValueError(THIS_TAKES_TWO_DEVICE_NUMBERS)
    here, there = (NEXT_FREE if x.lower() == "any" else f"tun{x}" for x in (match[1], match[2] or "any"))
    return HERE_ON_SERVER.format(here=here, there=there)


def _address(text: str) -> str:
    """An IP address of this machine, or a name for one."""
    import ipaddress  # only this and _is_private() need it
    if not text or re.search(r"[\s/*\[\]]", text):
        raise ValueError(THIS_TAKES)
    try:
        return IPV_ADDRESS.format(version=ipaddress.ip_address(text.partition('%')[0]).version)
    except ValueError:
        if re.fullmatch(r"[0-9.]+", text):
            raise ValueError(THATS_NO_COMPLETE_IP_ADDRESS) from None
        return NAME_SSH_LOOKS_IT_UP


def _domain(text: str) -> str:
    """One of CanonicalDomains."""
    if text.lower() == "none":
        return NO_DOMAINS_DEFAULT
    if text[:1] and not re.match("[A-Za-z0-9_]", text):
        raise ValueError(DOMAIN_STARTS_WITH_LETTER)
    if not text or text.startswith(".") or ".." in text or re.search(r"[\s,*/:]", text):
        raise ValueError(THIS_TAKES_PLAIN_DOMAIN)
    return WEB1_BECOMES_WEB1.format(text=text.rstrip('.'))


def _cname(text: str) -> str:
    """One from:to pair of CanonicalizePermittedCNAMEs."""
    if text == "none":
        return NO_ALIASES_DEFAULT
    source, colon, target = text.partition(":")
    if not (source and colon and target) or ":" in target:
        raise ValueError(THIS_TAKES_TWO_DOMAINS)
    return MAY_LEAD.format(source=source, target=target)


def _open(text: str) -> str:
    """One host:port of PermitRemoteOpen."""
    match = re.fullmatch(r"(\[[^\]\s]+\]|[^\s:\[\]]+):([\w-]+|\*)", text)
    if not match or (match[2] != "*" and not port_number(match[2])):
        raise ValueError(THIS_TAKES_ADDRESS_AND_PORT)
    where = ANY_ADDRESS if match[1] == "*" else match[1]
    return f"{where}, {ANY_PORT if match[2] == '*' else PORT_MATCH.format(match=match[2])}"


def _path(needed: str = "", full: bool = False, fills: str = "%{") -> Callable[[str], str]:
    """A file that should be there. needed says what happens if it isn't, when that's bad.

    full is for the options where ssh doesn't know what ~ means. fills is what else ssh fills in: %{ for tokens and
    ${NAME}, $ for a $NAME that is all there is, or nothing.
    """
    def read(text: str) -> str:
        """Follow it the way ssh will, as far as that's possible without knowing the host."""
        if not text:
            raise ValueError(THIS_TAKES_PATH_TO_FILE)
        there = os.path.exists(os.path.expanduser(text))
        if fills == "$" and text.startswith("$"):
            if re.fullmatch(r"\$\w+", text):
                return SSH_TAKES_PATH
            raise ValueError(SSH_ONLY_TAKES_VARIABLE)
        if fills != "%{" and re.search(r"%\w|\$", text) and not there:
            raise ValueError(SSH_FILLS)
        name = re.search(r"\$(\w+)", text)
        if name and not there:  # ssh takes it as it is
            raise ValueError(SSH_ONLY_FILLS.format(name=name[1]))
        if fills == "%{" and ("%" in text or "$" in text):
            return SSH_FILLS_THIS
        if not text.startswith("/") and (full or not text.startswith("~")):
            raise ValueError(WRITE_WHOLE_PATH_STARTING + ("" if full else OR))
        path = os.path.expanduser(text)
        if os.path.isdir(path):
            raise ValueError(THATS_FOLDER_ADD_FILES_NAME)
        if os.path.exists(path):
            return ITS_THERE if os.access(path, os.R_OK) else ITS_THERE_BUT
        if needed:
            raise ValueError(THERES_NO_SUCH_FILE.format(needed=needed))
        raise Missing(THERES_NO_SUCH_FILE_2)
    return read


def _program(text: str) -> str:
    """A command with arguments, by its full path. Never runs it."""
    if text.lower() == "none":
        return NO_COMMAND
    word = (split_args(text) or [""])[0]
    if not word:
        raise ValueError(THIS_TAKES_FULL_PATH)
    if "%" in word or "$" in word:
        return ""
    if not word.startswith("/"):
        raise ValueError(SSH_NEEDS_PROGRAMS_FULL_PATH)
    if not os.path.isfile(word):
        raise Missing(THERES_NO_PROGRAM.format(word=word))
    if not os.access(word, os.X_OK):
        raise ValueError(IS_THERE_BUT_IT_ISNT.format(word=word))
    return ITS_THERE


class Widget(NamedTuple):
    """How to ask for one option's value."""
    read: Callable[[str], str] = _any_text  # see above. For a list it gets one entry
    # values to choose from, and what each does. One that ends in = : or ^ is a start, the rest gets typed
    picks: tuple[tuple[str, str], ...] = ()
    # one: a single argument, we do the quoting. rest: the whole line as it is. two: one or two of the picks.
    # A space or a comma means a list with that in between
    shape: str = "one"
    path: str = ""  # tilde or full, whether ssh expands ~ in it. Entries with spaces get quoted
    look: tuple[str, ...] = ()  # where such files usually are, to offer the ones that exist
    exact: bool = False  # the picks only count in lowercase, most don't care


def _qos() -> tuple[tuple[str, str], ...]:
    """IPQoS has a lot of values, but most follow a pattern."""
    first = [("none", NO_MARK_OF_ITS_OWN), ("ef", MOST_URGENT_LIKE_PHONE_CALLS),
             ("af21", FOR_THINGS_YOU_WAIT), ("cs1", BACKGROUND_MAY_BE_SLOW),
             ("le", AFTER_EVERYTHING_ELSE), ("cs0", ORDINARY_TRAFFIC)]
    drop = {1: DROPPED_LAST, 2: DROPPED_SOONER, 3: DROPPED_FIRST}
    more = [(f"af{c}{d}", CLASS_OF_4.format(c=c, drop=drop[d])) for c in range(1, 5) for d in drop if (c, d) != (2, 1)]
    more += [(f"cs{n}", LEVEL_OF_7.format(n=n)) for n in range(2, 8)]
    old = [(n, OLD_NAME_NEWER_SSH_IGNORES) for n in ("lowdelay", "throughput", "reliability")]
    return tuple(first + more + old)


WIDGETS = {
    "bindaddress": Widget(_address),
    "bindinterface": Widget(_one_word),  # App offers the ones this machine has
    "canonicaldomains": Widget(_domain, shape=" "),
    "canonicalizemaxdots": Widget(_number("dot")),
    "canonicalizepermittedcnames": Widget(_cname, shape=" "),
    "certificatefile": Widget(_path(), path="tilde", look=("~/.ssh/*-cert.pub",)),
    "channeltimeout": Widget(_idle, (
        ("session=", SHELLS_AND_COMMANDS), ("direct-tcpip=", LOCAL_FORWARDS_SOCKS),
        ("forwarded-tcpip=", REMOTE_FORWARDS), ("agent-connection=", FORWARDED_AGENT),
        ("x11-connection=", WINDOWS_OF_FORWARD_X11), ("global=", WHOLE_CONNECTION),
        ("*=", ALL_BUT_GLOBAL), ("none", NEVER_CLOSE_ANYTHING)), " "),
    "connectionattempts": Widget(_number("try", 1, many="tries")),
    "escapechar": Widget(_escape, (("~", DEFAULT), ("none", OFF_NOTHING_YOU_TYPE),
                                   ("^", CTRL_AND_LETTER_YOU_CHOOSE)), exact=True),
    "forwardx11timeout": Widget(_x11_time),
    "globalknownhostsfile": Widget(_path(fills=""), (("none", DONT_USE_ANY),), " ", "tilde",
                                   ("/etc/ssh/ssh_known_hosts", "/etc/ssh/ssh_known_hosts2")),
    "gssapiclientidentity": Widget(),
    "gssapiserveridentity": Widget(),
    "gssapikexalgorithms": Widget(_one_word, (
        ("gss-group14-sha256-", "fine"), ("gss-group16-sha512-", FINE_SLOWER),
        ("gss-nistp256-sha256-", "fine"), ("gss-curve25519-sha256-", FINE_FAST),
        ("gss-gex-sha1-", "old"), ("gss-group14-sha1-", "old"), ("gss-group1-sha1-", BROKEN_AVOID)), ","),
    "hostkeyalias": Widget(_one_word),
    "ignoreunknown": Widget(_one_word, (
        ("UseKeychain", ONLY_MACS_SSH_HAS), ("AppleMultipath", ONLY_MACS_SSH_HAS),
        ("GSSAPI*", SOME_LINUX_ONES_HAVE_MORE), ("*", EVERYTHING_TYPOS_TOO)), ","),
    "ipqos": Widget(picks=_qos(), shape="two"),
    "kbdinteractivedevices": Widget(_one_word, (("pam", WHAT_MOST_LINUX_SERVERS_USE),
                                                ("bsdauth", WHAT_OPENBSD_USES)), ","),
    "knownhostscommand": Widget(_program, shape="rest"),
    "localcommand": Widget(shape="rest"),
    "logverbose": Widget(_one_word, shape=","),
    "numberofpasswordprompts": Widget(_number("try", many="tries")),
    "obscurekeystroketiming": Widget(_interval, (("interval:", STEADY_AT_PACE_YOU_CHOOSE),), exact=True),
    "permitremoteopen": Widget(_open, (("any", WHEREVER_IT_WANTS_DEFAULT), ("none", "nowhere")), " "),
    "pkcs11provider": Widget(_path(full=True, fills=""), (("none", DONT_USE_ONE_DEFAULT),), path="full", look=(
        "/usr/lib/ssh-keychain.dylib", "/opt/homebrew/lib/opensc-pkcs11.so", "/usr/local/lib/opensc-pkcs11.so",
        "/usr/lib/*/opensc-pkcs11.so", "/usr/lib64/opensc-pkcs11.so", "/usr/lib/opensc-pkcs11.so")),
    "refuseconnection": Widget(),
    "rekeylimit": Widget(_rekey, shape="rest"),
    "requiredrsasize": Widget(_number("bit", 1024, SSH_NEVER_TAKES_KEYS_BELOW), (
        ("1024", DEFAULT_WEAK_TODAY), ("2048", REASONABLE_TODAY), ("3072", WHAT_SSH_KEYGEN_MAKES),
        ("4096", REFUSES_MANY_GOOD_KEYS))),
    "revokedhostkeys": Widget(_path(SSH_WOULD_REFUSE_EVERY_SERVER), (("none", DONT_REFUSE_ANY),),
                              path="tilde"),
    "securitykeyprovider": Widget(_path(full=True, fills="$"), (("internal", SSHS_OWN_DEFAULT),), path="full", look=(
        "/usr/local/lib/libsk-libfido2.*", "/opt/homebrew/lib/libsk-libfido2.*", "/usr/lib/libsk-libfido2.*")),
    "streamlocalbindmask": Widget(_mask, (("0177", ONLY_YOU_DEFAULT), ("0117", YOU_AND_YOUR_GROUP),
                                          ("0111", EVERYONE_ON_THIS_MACHINE))),
    "tag": Widget(_one_word),  # App offers the ones in the config
    "tunneldevice": Widget(_tunnel, (("any:any", NEXT_FREE_ONES_DEFAULT),)),
    "versionaddendum": Widget(picks=(("none", NOTHING_EXTRA_DEFAULT),), shape="rest"),
    "xauthlocation": Widget(_path(full=True, fills=""), path="full", look=(
        "/opt/X11/bin/xauth", "/usr/bin/xauth", "/usr/X11R6/bin/xauth")),
}
for _key, _means in MEANS.items():
    WIDGETS[_key] = WIDGETS.get(_key, Widget())._replace(
        picks=tuple(zip(MORE[_key].choices, _means)) + (WIDGETS[_key].picks if _key in WIDGETS else ()))


def means(widget: Widget, text: str) -> str:
    """What a value does, in a few words. ValueError with what's wrong, like its read()."""
    for value, why in widget.picks:
        if (value == text if widget.exact else value.lower() == text.lower()) and value[-1:] not in "=:^":
            return why
    return widget.read(text)


def entries_in(widget: Widget, text: str) -> list[str]:
    """What they typed for a list on one line, taken apart. A path can have spaces, so that's always one."""
    return [text] if widget.path else [e for e in re.split(r"[\s,]+" if widget.shape == "," else r"\s+", text) if e]


def same_choice(key: str, a: str, b: str) -> bool:
    """Whether two spellings are one value to ssh."""
    also = {"true": "yes", "false": "no", "debug1": "debug"}
    a, b = (also.get(x.lower(), x.lower()) for x in (a, b))
    return a == b or key == "tunneldevice" and {a, b} == {"any", "any:any"} or \
        key == "streamlocalbindmask" and a.lstrip("0") == b.lstrip("0")


def about_algorithm(name: str) -> tuple[str, str]:
    """How far to trust an algorithm, one of STRENGTH, and a sentence about it."""
    found = next(((mark, why) for rx, mark, why in _ABOUT if rx.fullmatch(name)), ("", ""))
    return found[0], found[1] + (THIS_ONE_IS_FOR_CERTIFICATES if "-cert-" in name else "")


def split_algorithms(value: str) -> tuple[str, list[str]]:
    """+a,b as + and its names. The sign is empty if the list replaces ssh's."""
    sign = value[0] if value[:1] in ("+", "-", "^") else ""
    return sign, [n for n in value[len(sign):].split(",") if n]


def algorithms_used(value: str, own: list[str], known: list[str]) -> list[str]:
    """What ssh ends up with for a value, best first.

    own is its built-in list, known are all it could do, for wildcards.
    """
    sign, names = split_algorithms(value)
    if not value:
        return own
    if sign == "-":
        return [n for n in own if not host_matches(names, n)]
    named = [n for name in names for n in ([k for k in known if host_matches([name], k)] if "*" in name or "?" in name else [name])]
    return list(dict.fromkeys({"+": own + named, "^": named + own}.get(sign, named)))


def read_refusal(text: str) -> tuple[str, list[str]]:
    """What ssh was missing and what the server has, from ssh's error or just the server's list."""
    what = re.search(r"no matching (.+?) found", text, re.I)
    offer = re.search(r"their offer:\s*(\S+)", text, re.I)
    names = offer[1] if offer else text.strip()
    return what[1] if what else "", names.strip(".,'\"").split(",") if re.fullmatch(r"[\w@.,'\"-]+", names) else []


# two ways to say the same thing, ssh drops whichever comes second
RIVAL = {"proxyjump": "proxycommand", "proxycommand": "proxyjump"}


def _rules(key: str) -> tuple[str, str | None]:
    """An option's syntax and repeat, as in Field. key is lowercase."""
    field = FIELD.get(key)
    if key in ("canonicaldomains", "canonicalizepermittedcnames", "permitremoteopen", "channeltimeout"):
        return "multi", "one_line"
    if key == "globalknownhostsfile":
        return "single", "one_line"
    # unknown options may well repeat, so show every line
    return (field.syntax, field.repeat) if field else ("multi", "lines")


def _decode(line: Line, syntax: str) -> str:
    """A line's value the way the form shows it. syntax is Field.syntax.

    Unquoted if single, and for a yes or no option true and false become yes and no.
    """
    if syntax != "single":
        return line.value
    value = (split_args(line.value) or [""])[0]
    if line.key in FIELD and FIELD[line.key].type == "bool":
        return {"true": "yes", "false": "no"}.get(value.lower(), value.lower())
    return value


def _whole(line: Line) -> str:
    """_decode(), but all of it if the option takes several values on one line. To compare or to show."""
    syntax, repeat = _rules(line.key)
    return line.value if repeat == "one_line" else _decode(line, syntax)


def get_values(block: Block, key: str) -> list[str]:
    """What this block alone sets, minus lines ssh would ignore as repeats."""
    key = option_key(key)
    syntax, repeat = _rules(key)
    lines = [ln for ln in block.options if ln.key == key]
    if repeat == "lines":
        return [_decode(ln, syntax) for ln in lines]
    if repeat == "one_line":
        return split_args(lines[0].value) if lines else []
    return [_decode(ln, syntax) for ln in lines[:1]]


def _insert(doc: Document, at: int, raw: str) -> None:
    """Put a line in front of index at. raw comes without a line ending, and the line before gets one if it had none."""
    if at and not doc.lines[at - 1].eol.endswith("\n"):  # a lone \r doesn't end a line
        doc.lines[at - 1] = parse_line(doc.lines[at - 1].raw.rstrip("\r\n") + doc.eol)
    doc.lines.insert(at, parse_line(raw + doc.eol))


def _indent(block: Block) -> str:
    """The indent for a new option: same as the last one here, else four spaces, or none at the top of the file."""
    return re.findall(r"\s*", block.options[-1].indent)[0] if block.options else "    " if block.header else ""


def _in_order(old: list[str], new: list[str]) -> dict[int, int]:
    """The most of old that can stay where it is to end up as new: index in old to index in new, earliest first."""
    # longest common subsequence. These are a handful of values, the table is tiny
    most = [[0] * (len(new) + 1) for _ in range(len(old) + 1)]
    for i in reversed(range(len(old))):
        for j in reversed(range(len(new))):
            most[i][j] = most[i + 1][j + 1] + 1 if old[i] == new[j] else max(most[i + 1][j], most[i][j + 1])
    out, i, j = {}, 0, 0
    while i < len(old) and j < len(new):
        if old[i] == new[j]:
            out[i] = j
            i, j = i + 1, j + 1
        elif most[i + 1][j] >= most[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


def _put_value(doc: Document, line: Line, value: str, near: int = 0) -> None:
    """Rewrite one line's value where it stands, verbatim. near is for Document.lineno()."""
    i, new = doc.lineno(line, near) - 1, line.with_value(value)
    if line.key == "proxyjump" and value.lower() == "none" and new.trail.strip():
        # with a comment behind it ssh takes none for a jump host's name
        new = parse_line(new.indent + new.keyword + new.sep + value + new.eol)
        doc.lines[i] = new
        _insert(doc, i, line.indent + line.trail.strip())
        return
    doc.lines[i] = new


def set_values(doc: Document, block: Block, key: str, values: list[str]) -> None:
    """Replace an option's values. An empty list unsets it. They come unquoted, unless its syntax is verbatim.

    With a line per value, the lines end up in the order of values.
    """
    name = FIELD[key.lower()].name if key.lower() in FIELD else key  # an old ssh may only know the old one
    key = option_key(key)
    syntax, repeat = _rules(key)
    values = [v for v in values if v]
    if values == get_values(block, key):
        return
    lines = [ln for ln in block.options if ln.key == key]
    encode = quote_arg if syntax == "single" else str
    indent = _indent(block)
    at, top = block.end, _next_top(doc, block)

    if repeat == "lines":
        # order counts, ssh tries keys in it. So keep the most lines that are in the order asked for already, and
        # move or write the rest around them
        kept = _in_order([_decode(ln, syntax) for ln in lines], values)
        spare = [ln for n, ln in enumerate(lines) if n not in kept]

        def put(where: int, some: list[str]) -> None:
            """New lines in front of index where. One that only moves keeps its spelling and its comment."""
            for n, value in enumerate(some):
                moved = next((ln for ln in spare if _decode(ln, syntax) == value), None)
                if moved:
                    spare.remove(moved)
                _insert(doc, where + n, moved.raw.rstrip("\r\n") if moved else f"{indent}{name} {encode(value)}")

        done, slot = 0, None
        for n, line in enumerate(lines):
            i = doc.lineno(line, block.first) - 1
            if n in kept:
                ahead = values[done:kept[n]]
                put(i if slot is None else slot, ahead)
                done, slot, at = kept[n] + 1, None, i + len(ahead) + 1
            else:
                # keep the slot, new values go where the old ones were
                del doc.lines[i]
                slot = at = i
        put(at, values[done:])
        _keep_apart(doc, top, block.first)
        return

    text = " ".join(map(encode, values))
    if values and lines:
        _put_value(doc, lines[0], text, block.first)
    elif values:
        _insert(doc, at, f"{indent}{name} {text}")
    else:
        for line in lines:
            del doc.lines[doc.lineno(line, block.first) - 1]
        _keep_apart(doc, top, block.first)


def replace_value(doc: Document, block: Block, key: str, n: int, value: str) -> None:
    """Rewrite the nth line of an option where it stands, value verbatim. Order can decide which one wins.

    n counts from 0. One past the last adds a line.
    """
    lines = [ln for ln in block.options if ln.key == option_key(key)]
    if n == len(lines):
        name = FIELD[key.lower()].name if key.lower() in FIELD else key
        _insert(doc, doc.lineno(lines[-1], block.first) if lines else block.end, f"{_indent(block)}{name} {value}")
        return
    _put_value(doc, lines[n], value, block.first)


# --- host blocks ---

# what web pages and word processors make of plain quotes. ssh takes them for part of the text
CURLY = "\u201c\u201d\u201e\u2018\u2019"
INVALID_NAME = "hostname contains invalid characters"  # ssh about its own argument, never about the config


@lru_cache(maxsize=4096)
def _pattern(pattern: str) -> re.Pattern[str]:
    """A Host pattern with wildcards as a regex."""
    return re.compile("".join({"*": ".*", "?": "."}.get(c) or re.escape(c) for c in pattern), re.S)


def host_matches(patterns: list[str], alias: str) -> bool:
    """Whether a Host line with these patterns applies to alias. A ! that hits rules it out, whatever else does."""
    # not fnmatch: ssh has no [sets]
    def hit(pattern: str) -> bool:
        """One pattern, without its !, against the alias."""
        if "*" not in pattern and "?" not in pattern:
            return pattern == alias  # nearly all of them, and compiling thousands of regexes is slow
        return _pattern(pattern).fullmatch(alias) is not None

    if any(p.startswith("!") and hit(p[1:]) for p in patterns):
        return False
    return any(hit(p) for p in patterns if not p.startswith("!"))


def alias_error(alias: str) -> str | None:
    """What's wrong with a new alias, None if it's fine. Doesn't check if it's taken."""
    if not alias:
        return ALIAS_IS_EMPTY
    if not is_concrete(alias):
        return ALIAS_CANT_CONTAIN
    if alias.startswith("-"):
        return ALIAS_CANT_START
    if "://" in alias:
        return ALIAS_CANT_BE_WEB_ADDRESS
    # ssh's own list, plus @ which it splits off as the user
    bad = [c for c in alias if not "!" <= c <= "~" or c in "'`\"$\\;&<>|(){},@"]
    return ALIAS_CANT_CONTAIN_MAKE_UP.format(bad=bad[0]) if bad else None


def odd_character(alias: str) -> str:
    """The first character that makes ssh refuse to connect to a name, "" without one. OpenSSH does that since 9.6.

    A - only counts at the start, so "-" back means that.
    """
    def odd(c: str) -> bool:
        """A Mac also takes some bytes of other letters for control characters, so it's fine with \u00e9 but not \u00e0."""
        return c in "'`\"$\\;&<>|(){}," + CURLY or c.isspace() or not c.isprintable() or \
            sys.platform == "darwin" and any(0x80 <= b <= 0xa0 or b == 0xad for b in c.encode("utf-8", "surrogateescape"))
    return "-" if alias.startswith("-") else next(filter(odd, alias), "")


def refuses_name(alias: str) -> bool:
    """Whether this ssh won't connect to a host only because of how it's called."""
    if not odd_character(alias):
        return False
    try:
        return INVALID_NAME in _ssh_g(["-F", "/dev/null", "--", alias]).stderr
    except (OSError, NotChecked, ValueError):
        return False


def name_character(c: str) -> str:
    """What to call one in a sentence."""
    return SPACE if c == " " else COMMA if c == "," else c if c.isprintable() and c else INVISIBLE_CHARACTER if c else CHARACTER_IT_DOESNT_TAKE


def name_refused(alias: str) -> str:
    """What to say about a host with a name ssh won't take."""
    c = odd_character(alias)
    return SSH_REFUSES_TO_CONNECT.format(which=THAT_STARTS if c == '-' else WITH_IN.format(name_character=name_character(c)), alias=alias)


def insert_index(doc: Document, alias: str) -> int:
    """Line index where a new block for alias should go: above the first one that could beat it."""
    for block in doc.blocks():
        # can't evaluate Match without running ssh, so assume it applies
        if block.kind == "match" or host_matches(block.patterns, alias):
            return block.first
    return len(doc.lines)


def applies(block: Block, alias: str | None) -> bool:
    """Whether a block's options reach alias, or every host without one. No idea about Match."""
    if block.sure:
        return True
    if block.kind == "host" and not alias:
        return "*" in block.patterns and not any(p.startswith("!") for p in block.patterns)
    return block.kind == "preamble" or (block.kind == "host" and host_matches(block.patterns, alias or ""))


def adds_up(key: str) -> bool:
    """True if ssh uses every line for this option, not just the first."""
    return key == "certificatefile" or (key in FIELD and FIELD[key].repeat == "lines")


# with these none is as good as not there, and ssh goes on looking
NOT_YET = {"connecttimeout", "serveraliveinterval", "forwardx11timeout"}


@lru_cache(maxsize=None)
def none_lets_by() -> bool:
    """Whether this ssh still uses a ProxyCommand that comes after ProxyJump none. All but the one macOS has."""
    try:
        return "proxycommand x" in _ssh_g(["-F", "/dev/null", "-o", "ProxyJump=none", "-o", "ProxyCommand=x", "--",
                                           "sshcfg-check"]).stdout.splitlines()
    except (OSError, NotChecked):
        return True


def settles(line: Line, key: str) -> bool:
    """Whether a line keeps later ones for key from counting: it's for that option or for its rival."""
    return line.key == key or line.key == RIVAL.get(key) and not (
        line.key == "proxyjump" and line.value.strip().strip('"').lower() == "none" and none_lets_by())


def settler(key: str) -> Callable[[Line], bool]:
    """settles() for the lines of a config one after the other, in ssh's order. Behind a ProxyJump none that lets a
    ProxyCommand by, no other ProxyJump gets a say."""
    passed = False

    def check(line: Line) -> bool:
        """Whether this one keeps later ones for key from counting."""
        nonlocal passed
        if key != "proxycommand" or line.key != "proxyjump":
            return settles(line, key)
        if passed:
            return False
        passed = not settles(line, key)
        return not passed
    return check


def beats(first: Line, line: Line) -> bool:
    """Whether a line that comes first really makes ssh ignore a later one for the same option. Nearly always.

    first can be the line itself, for whether it's worth anything.
    """
    key = first.key
    words = split_args(first.value)
    if key in NOT_YET:
        return [w.lower() for w in words] != ["none"]
    if first is line:
        return True
    if key != line.key:
        return settles(first, line.key) if key in RIVAL else True
    if key == "streamlocalbindmask":
        return False  # the last one wins
    if key == "forwardagent":  # yes leaves it open which agent. ssh -G shows the path after a no too, but doesn't use it
        return [w.lower() for w in words] not in (["yes"], ["true"]) or \
            (split_args(line.value) or ["yes"])[0].lower() in ("yes", "no", "true", "false")
    if key == "rekeylimit":  # a later one can still say how often
        return len(words) > 1 and words[1].lower() != "none" or len(split_args(line.value)) < 2
    return True


def find_shadow(doc: Document, block: Block, key: str, alias: str | None,
                blocks: list[Block] | None = None) -> Line | None:
    """Earlier line that beats this block's value for key, if any.

    Without an alias, only counts lines that hit every host. blocks is relevant()'s, if you have it.
    """
    key = key.lower()
    if adds_up(key):
        return None
    blocks = doc.blocks() if blocks is None else blocks
    last = max((n for n, b in enumerate(blocks) if b.index == block.index), default=-1)
    own = next((ln for b in blocks if b.index == block.index for ln in b.options if ln.key == key), None)
    stops = settler(key)
    for n, other in enumerate(blocks):
        if other.index == block.index:
            # only a rival above our own line can beat it here. A none that ssh passes over isn't our line yet
            line = next((ln for ln in other.options if stops(ln) and beats(ln, ln)), None)
            if line or n == last:  # an Include cuts it in pieces, see Order
                return line if line and line.key != key else None
            continue
        if applies(other, alias):
            for line in other.options:
                if stops(line) and beats(line, own or line):
                    return line
    return None


def leaves_out(block: Block, alias: str | None) -> str:
    """The pattern on a block's own Host line that keeps it from a host it names, like !a in Host a !a. Empty if none does."""
    if not alias or block.kind != "host" or host_matches(block.patterns, alias):
        return ""
    return next((p for p in block.patterns if p.startswith("!") and host_matches([p[1:]], alias)), "")


def loses_to(doc: Document, block: Block, line: Line, alias: str | None, blocks: list[Block] | None = None) -> Line | None:
    """The line ssh goes by instead of this one of block's, None if this one counts. blocks is as for find_shadow().

    That's an earlier one, or a later one if this is a none that ssh passes over. The block's header if that leaves alias out.
    """
    if leaves_out(block, alias):
        return block.header
    if adds_up(line.key):
        return None
    winner = find_shadow(doc, block, line.key, alias, blocks)
    if winner:
        return winner
    same = [ln for ln in block.options if ln.key == line.key]
    first = next((ln for ln in same if beats(ln, ln)), None)
    if first:
        return first if first is not line else None
    return next(iter(origins(doc, block, line.key, alias, blocks)), None)


def relevant(blocks: list[Block], block: Block, alias: str | None) -> list[Block]:
    """The ones find_shadow and inherited care about, to look up many options without going over the whole file."""
    return [b for b in blocks if b.index == block.index or applies(b, alias)]


def _whence(block: Block, top: str = TOP_OF_FILE) -> str:
    """Where a value comes from, for the form. With the file if that's another one. top is what the top of ours is called."""
    where = top if block.kind == "preamble" else DEFAULTS if block.patterns == ["*"] else HOST + " ".join(block.patterns)
    if isinstance(block, FarBlock):
        return TOP_OF.format(file=block.file) if block.kind == "preamble" else WHERE_IN_FILE.format(where=where, file=block.file)
    return where


def inherited(doc: Document, block: Block, key: str, alias: str | None,
              blocks: list[Block] | None = None, top: str = TOP_OF_FILE) -> tuple[list[str], str]:
    """What an option gets from the rest of the file, and where in words. Skips Match, like find_shadow.

    key is lowercase, top is as for _whence(). Values from several places add up if the option does, otherwise it's the first that has any.
    """
    found, places = [], []
    stops, out = settler(key), leaves_out(block, alias)
    for other in doc.blocks() if blocks is None else blocks:
        if key in RIVAL and (other.index == block.index and not out or applies(other, alias)):
            if next((ln.key for ln in other.options if stops(ln)), key) != key:
                break  # nothing after this counts
        values = get_values(other, key) if other.index != block.index and applies(other, alias) else []
        if values and key in NOT_YET:  # ssh passes over a none, and the next line can be right below it
            values = next(([_decode(ln, _rules(key)[0])] for ln in other.options if ln.key == key and beats(ln, ln)), [])
        if values:
            found += values
            places.append(_whence(other, top))
            if not adds_up(key):
                break
    return found, AND.join(dict.fromkeys(places))


def origins(doc: Document, block: Block, key: str, alias: str | None,
            blocks: list[Block] | None = None) -> list[Line]:
    """The lines inherited() gets its values from, one per block. blocks is relevant()'s, if you have it."""
    found = []
    stops, out = settler(key), leaves_out(block, alias)
    for other in relevant(doc.blocks(), block, alias) if blocks is None else blocks:
        if out and other.index == block.index:
            continue
        first = next((ln for ln in other.options if stops(ln) and beats(ln, ln)), None)  # not a none ssh passes over
        if first and first.key != key:
            break  # the rival wins from here on
        if first and other.index != block.index:
            found.append(first)
            if not adds_up(key):
                break
    return found


def _rising(seq: list[int]) -> list[int]:
    """Where in seq one of its longest runs of rising numbers is, as indexes."""
    tails: list[int] = []  # the lowest number a run of each length can end on
    tops: list[int] = []  # and where that one is
    back = []
    for n, value in enumerate(seq):
        k = bisect_left(tails, value)
        tails[k:k + 1], tops[k:k + 1] = [value], [n]
        back.append(tops[k - 1] if k else -1)
    out, n = [], tops[-1] if tops else -1
    while n >= 0:
        out.append(n)
        n = back[n]
    return out[::-1]


def line_diff(before: list[Line], after: list[Line]) -> tuple[list[Line], list[Line]]:
    """Lines that went and lines that came. One that moved is in both."""
    was = {id(x) for x in before}

    def same(x: Line, y: Line) -> bool:
        """Not a line from elsewhere that happens to read the same, or a move would start and end in the wrong place."""
        return x is y or x.raw == y.raw and id(y) not in was
    a = 0
    while a < min(len(before), len(after)) and same(before[a], after[a]):
        a += 1
    b = 0
    while b < min(len(before), len(after)) - a and same(before[-1 - b], after[-1 - b]):
        b += 1
    # what's left is tiny, difflib on the whole file isn't
    old, new = before[a:len(before) - b], after[a:len(after) - b]
    # a line that wasn't touched is the same object. After a move those are in another order, and the most that still
    # follow each other stayed where they were. difflib can't tell: with a lot of lines it takes the moved ones for that
    spot = {id(x): n for n, x in enumerate(old)}
    kept = [(spot[id(x)], n) for n, x in enumerate(new) if id(x) in spot]
    if any(one[0] >= two[0] for one, two in zip(kept, kept[1:])):
        kept = [kept[n] for n in _rising([i for i, _ in kept])]
    went, came, i, j = [], [], 0, 0
    for to_i, to_j in kept + [(len(old), len(new))]:
        gone, fresh = old[i:to_i], new[j:to_j]
        i, j = to_i + 1, to_j + 1
        if not {x.raw for x in gone} & {x.raw for x in fresh}:
            went += gone
            came += fresh
            continue
        # written again as it was. Only between two lines that stayed, changes all over a big file take difflib forever
        for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [x.raw for x in gone], [x.raw for x in fresh]).get_opcodes():
            if op != "equal":
                went += gone[i1:i2]
                came += fresh[j1:j2]
    return went, came


class Edit(NamedTuple):
    """What to call an edit, and what sort it is."""
    what: str  # for undo, like "deleting web1"
    done: str = ""  # for the list of changes, like "Deleted web1". Empty: what, with the old and new value behind it
    kind: str = ""  # setting (done gets the values too), rename, move or remove if somebody needs to know
    name: str = ""  # the alias that goes, for remove


def in_words(edit: Edit, went: list[Line], came: list[Line]) -> str:
    """One line about an edit: "Deleted web1", or "Port on web1" with the old and new value.

    went and came are line_diff()'s. A copy or a rename says the new name itself: the Host lines that came can't tell,
    the ones that share settings by name follow it.
    """
    if edit.done and edit.kind != "setting":
        text, name = edit.done, edit.name
        if edit.kind == "remove":
            had = [[p for p in split_args(ln.value) if p != name] for ln in went if ln.kind == "header" and name in split_args(ln.value)]
            stay = [p for ln in came if ln.kind == "header" and split_args(ln.value) in had for p in split_args(ln.value)]
            if stay:
                text += ITS_SETTINGS_STAY.format(stay=' '.join(dict.fromkeys(stay)))
        elif edit.kind == "rename":
            jumps = sum(ln.key in ("proxyjump", "proxycommand") for ln in came)
            if jumps:
                text += AND_UPDATED_JUMP.format(jumps=jumps, s='s' * (jumps > 1))
        return text

    def values(lines: list[Line], key: str) -> list[str]:
        return list(dict.fromkeys(_whole(ln) for ln in lines if ln.key == key))

    keys = list(dict.fromkeys(ln.key for ln in went + came if ln.kind == "option"))
    parts = []
    for key in keys:
        old, new = values(went, key), values(came, key)
        if old and new:
            text = OLD_TO_NEW.format(old=', '.join(old), new=', '.join(new))
        elif new:
            text = f"{ADDED if adds_up(key) else SET_TO} {', '.join(new)}"
        else:
            text = f"{REMOVED if adds_up(key) else UNSET_WAS} {', '.join(old)}"
        label = FIELD[key].label if key in FIELD else next(ln.keyword for ln in went + came if ln.key == key)
        parts.append(f"{label} {text}" if len(keys) > 1 else text)
    what = edit.done or edit.what
    return what[:1].upper() + what[1:] + (f": {', '.join(parts)}" if parts else "")


def _insert_header(doc: Document, at: int, raw: str) -> None:
    """Start a block at this index, with blank lines around it where there are none. raw is its Host line."""
    if at < len(doc.lines) and doc.lines[at].kind != "blank":
        doc.lines.insert(at, parse_line(doc.eol))
    _insert(doc, at, raw)
    if at and doc.lines[at - 1].kind != "blank":
        doc.lines.insert(at, parse_line(doc.eol))


def add_host(doc: Document, alias: str) -> Block:
    """Add an empty host where nothing above beats it. ValueError if the alias is bad or taken."""
    error = alias_error(alias) or _taken(doc, alias)
    if error:
        raise ValueError(error)
    _insert_header(doc, insert_index(doc, alias), f"Host {quote_arg(alias)}")
    return next(b for b in doc.blocks() if alias in b.patterns)


def copy_host(doc: Document, block: Block, alias: str) -> None:
    """Same options, note and comments under a new name, right below the original.

    Further up if a block above that would beat it. ValueError if the alias is bad or taken.
    """
    error = alias_error(alias) or _taken(doc, alias)
    if error:
        raise ValueError(error)
    assert block.header and block.start is not None  # only hosts get copied
    body = [ln.raw.rstrip("\r\n") for ln in doc.lines[block.start + 1:block.end]]
    note = [ln for ln in note_lines(doc, block) if ln not in doc.lines[block.start + 1:block.end]]
    behind = note.pop().trail.rstrip() if note == [block.header] else ""
    limit = next((b.first for b in doc.blocks()[block.index + 1:]), len(doc.lines))
    at = block.end
    while at < limit and doc.lines[at].kind == "comment":
        at += 1  # likely commented-out options, they'd read as the copy's
    at = min(at, insert_index(doc, alias))  # no use to it below a block that beats it
    _insert_header(doc, at, f"{block.header.indent}Host {quote_arg(alias)}{behind}")
    new = next(b for b in doc.blocks() if alias in b.patterns)
    assert new.start is not None
    for n, raw in enumerate(body, new.start + 1):
        _insert(doc, n, raw)
    for n, line in enumerate(note, new.start):
        _insert(doc, n, line.raw.rstrip("\r\n"))


def drop_line(doc: Document, line: Line) -> None:
    """Delete one option line. It has to be in doc now, not a copy from before an edit."""
    top = _next_top(doc, next(b for b in doc.blocks() if line in b.options))
    del doc.lines[doc.lineno(line) - 1]
    _keep_apart(doc, top)


# the user ends at the last @, and only a URL can have a slash after it
_HOP = re.compile(r"(ssh://)?([^,]*@)?(\[[^\]]*\]|[^:,@/]*)((?::\w*)?(?(1)/?))")


def unquoted(jump: str) -> str:
    """A ProxyJump the way it works out. ssh keeps quotes in there, but the shell it hands them to doesn't."""
    return re.sub("[\"']", "", jump)


def hops(value: str) -> list[str]:
    """The hosts in a ProxyJump, in order, without user and port. Empty if it's none."""
    value = unquoted(value)
    if value.lower() == "none":
        return []
    return [m[3].strip("[]") for m in map(_HOP.fullmatch, value.split(",")) if m and m[3]]


def replace_hop(value: str, old: str, new: str) -> str:
    """Swap a host in a ProxyJump for another, wherever it's a hop. Users and ports stay."""
    new = f"[{new}]" if ":" in new else new
    parts = []
    for part in unquoted(value).split(","):
        m = _HOP.fullmatch(part)
        parts.append((m[1] or "") + (m[2] or "") + new + (m[4] or "") if m and m[3].strip("[]") == old else part)
    return ",".join(parts)


PROGRAMS = {  # and their flags that take a value
    "ssh": "BbcDEeFIiJLlmOoPpQRSWw", "scp": "cDFiJloPSX", "sftp": "BbcDFiJloPRSsX", "ssh-copy-id": "iopFt"}


def command_hop(value: str) -> tuple[int, int] | None:
    """Where the host is in a ProxyCommand that's just an ssh to a jump host, the way it was done before ProxyJump.

    None for any other command. That's ssh -W %h:%p bastion, or ssh bastion nc %h %p.
    """
    # quotes hold a word together, as in the shell that runs it
    words = [(m[0], m.start()) for m in re.finditer(r"""(?:"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s"'\\]|["'\\])+""", value)]
    if words and words[0][0] == "exec":
        del words[0]
    if not words or os.path.basename(words[0][0]) != "ssh" or not re.search(r"-\w*W|\bnc\b|\bnetcat\b", value):
        return None
    n = 1
    while n < len(words) and words[n][0].startswith("-"):
        flags = words[n][0][1:]
        if flags == "-":
            n += 1
            break
        at = next((i for i, c in enumerate(flags) if c in PROGRAMS["ssh"]), None)
        if at is not None and flags[at] == "F":  # that one doesn't read our config
            return None
        n += 2 if at == len(flags) - 1 else 1  # its value can be glued on
    if n >= len(words):
        return None
    word, start = words[n]
    if len(word) > 2 and word[0] == word[-1] and word[0] in "\"'":
        word, start = word[1:-1], start + 1
    end, web = start + len(word), word.startswith("ssh://")
    if "@" in word or web:
        start += word.rfind("@") + 1 or len("ssh://")
    if web:  # only there a port can follow
        end = start + len(re.sub(r"(?::\d+)?/?$", "", value[start:end]))
    return start, end


def jumps_of(block: Block) -> list[str]:
    """The hosts a block goes through, by ProxyJump or the ProxyCommand from before there was one."""
    out = hops((get_values(block, "proxyjump") or ["none"])[0])
    command = (get_values(block, "proxycommand") or [""])[0]
    at = command_hop(command)
    return out + ([command[at[0]:at[1]]] if at else [])


def jumpers(doc: Document, alias: str) -> list[Block]:
    """Blocks that go through alias."""
    return [b for b in doc.blocks() if alias in jumps_of(b)]


def point_jump(doc: Document, block: Block, old: str, new: str) -> None:
    """Have a block go through new instead of old."""
    jump, command = (next(iter(get_values(block, k)), "") for k in ("proxyjump", "proxycommand"))
    if old in hops(jump or "none"):
        replace_value(doc, block, "proxyjump", 0, replace_hop(jump, old, new))
    at = command_hop(command)
    if at and command[at[0]:at[1]] == old:
        replace_value(doc, doc.blocks()[block.index], "proxycommand", 0, command[:at[0]] + new + command[at[1]:])


def typed_values(key: str, text: str) -> list[str]:
    """What they typed for a list or a text, one entry for each value. Quotes as in the config aren't part of it."""
    if not text or _rules(key)[0] != "single":
        return [text]
    words = split_args(text)
    if len(words) == 1 and text[-1] in "\"'" and (text[0] == text[-1] or key == "setenv" and re.match(r"\w+=[\"']", text)):
        return words
    starts = r"\w+=" if key == "setenv" else r"[~/]" if _rules(key)[1] == "one_line" else "(?!)"
    return words if len(words) > 1 and all(re.match(starts, w) for w in words) else [text]


def tidy_forward(value: str) -> str:
    """Everyone knows the ssh -L spelling, the config wants a space in it."""
    host = r"(?:\[[^\]\s]+\]|[^:\s\[\]/]+)"
    m = re.fullmatch(rf"((?:{host}?:)?[\w-]+|/[^:\s]+):({host}:[\w-]+|/\S+)", value)
    return f"{m[1]} {m[2]}" if m else value


class Forward(NamedTuple):
    """A forward taken apart, from any of the three options. Ports are text, ssh takes names like http too."""
    kind: str  # local, remote, socks: a proxy here, or back: a proxy on the server, a RemoteForward without target
    port: str = ""  # where it listens
    bind: str | None = None  # address it listens on. None leaves it to ssh, "" is every address, like *
    path: str = ""  # socket file it listens on, instead of a port
    host: str = ""  # where it leads
    to: str = ""  # the port there
    to_path: str = ""  # socket file there, instead of both

    @property
    def here(self) -> bool:
        """Whether this machine is the side that listens."""
        return self.kind in ("local", "socks")

    @property
    def proxy(self) -> bool:
        """Whether the program using it says where to go, so there's no target."""
        return self.kind in ("socks", "back")

    @property
    def any_port(self) -> bool:
        """Port 0: the server picks one that's free."""
        return not self.path and port_number(self.port) == 0


FORWARD_KEYS = {key for key, _ in FORWARD_KINDS.values()}
_LISTENS = re.compile(r"(?:(?:\[([^\]\s]*)\]|([^:\s\[\]/]*)):)?([A-Za-z0-9-]+)")
_LEADS = re.compile(r"(?:\[([^\]\s]+)\]|([^:\s\[\]/]+)):([A-Za-z0-9-]+)")


def port_number(port: str) -> int | None:
    """The port ssh would use, None if it's no good. Names come from /etc/services, as in ssh."""
    if re.fullmatch(r"[0-9]+", port):
        port = port.lstrip("0") or "0"  # ssh takes 00080 too
        return int(port) if len(port) < 6 and int(port) < 65536 else None
    try:
        return socket.getservbyname(port, "tcp") if port else None
    except (OSError, UnicodeError):
        return None


def read_forward(key: str, value: str) -> Forward | None:
    """Take a value apart. None for what ssh rejects and for what the form has no place for, both stay text."""
    if "\\" in value or not value.isprintable():
        return None  # ssh takes another round of escapes out of these
    args = split_args(value)
    want = {"localforward": (2,), "remoteforward": (1, 2), "dynamicforward": (1,)}[key]
    if len(args) not in want:
        return None
    kind = "local" if key == "localforward" else "socks" if key == "dynamicforward" else \
        "remote" if len(args) == 2 else "back"
    f = Forward(kind)
    # to ssh anything with a slash is a socket file
    if "/" in args[0]:
        if f.proxy or ":" in args[0]:
            return None
        f = f._replace(path=args[0])
    else:
        m = _LISTENS.fullmatch(args[0])
        number = port_number(m[3]) if m else None
        if not m or number is None or (f.here and not number):
            return None
        f = f._replace(port=m[3], bind=m[1] if m[1] is not None else m[2])
    if f.proxy:
        return f
    if "/" in args[1]:
        return None if ":" in args[1] else f._replace(to_path=args[1])
    m = _LEADS.fullmatch(args[1])
    return f._replace(host=m[1] or m[2], to=m[3]) if m and port_number(m[3]) else None


def _bracket(host: str) -> str:
    """An IPv6 address needs brackets in front of a port."""
    return f"[{host}]" if ":" in host else host


def forward_text(f: Forward, was: Forward | None = None, raw: str = "") -> str:
    """Spell it for the config. With was, read from raw, a side that didn't change stays as they wrote it."""
    listen = f.path or ("" if f.bind is None else _bracket(f.bind) + ":") + f.port
    sides = [quote_arg(listen)]
    if not f.proxy:
        sides.append(quote_arg(f.to_path or f"{_bracket(f.host)}:{f.to}"))
    old = re.findall(r'"[^"]*"|[^\s"]+', raw) if was else []
    if was and len(old) == 2 - was.proxy:
        if was[1:4] == f[1:4]:
            sides[0] = old[0]
        if was[4:] == f[4:] and not (f.proxy or was.proxy):
            sides[1] = old[1]
    return " ".join(sides)


def _is_loopback(host: str | None) -> bool:
    """Whether an address only means the machine itself."""
    return host in ("localhost", "::1") or bool(host and re.fullmatch(r"127\.[0-9.]+", host))


def is_open(f: Forward, gateway: bool) -> bool | None:
    """Whether other machines can use it. None if it doesn't say and GatewayPorts may decide, see Scene."""
    if f.path:
        return False
    if f.bind is None:
        return None if f.here and gateway else False
    return not _is_loopback(f.bind)


def spell_out(f: Forward) -> Forward:
    """What we write: without an address GatewayPorts decides who can use it, so never leave it out here."""
    return f._replace(bind="localhost") if f.here and not f.path and f.bind is None else f


def _yes_no(value: str) -> str:
    """ssh takes true and false for yes and no too. value is lowercase."""
    return {"true": "yes", "false": "no"}.get(value, value)


class Use(NamedTuple):
    """A forward somewhere in the config, and where."""
    forward: Forward
    value: str  # as it's written
    key: str
    nth: int  # which one of its block's lines for that option
    block: Block
    counts: bool  # for a host we're editing
    edited: bool  # it's even in the block we're editing


class Scene(NamedTuple):
    """What else matters to the forwards of the host in a form, see App.forward_scene()."""
    name: str  # what to call the server
    uses: list[Use]  # all there are, ours included
    marked: bool  # it's about the marked hosts
    shared: bool  # more than one host gets them
    gateway: bool  # GatewayPorts is or may be on for some host, this one or not
    required: bool  # Require forwards is on
    root: bool  # they log in as root
    tunnel: bool  # it's a host for forwards only
    unlink: bool  # StreamLocalBindUnlink is on


EVERYONE = ("", "*", "0.0.0.0", "::")


def forward_says(f: Forward, scene: Scene) -> str:
    """What a complete forward does, in one plain sentence."""
    name = scene.name
    ours, theirs = (HERE, name) if f.here else (ON_NAME.format(name=name), THIS_MACHINE)
    if f.path:
        what = SOCKET_PATH_OURS.format(path=f.path, ours=ours)
    elif f.any_port:
        what = FREE_PORT.format(ours=ours)
    elif is_open(f, scene.gateway) is None:
        what = PORT_HERE_MAYBE_OPEN.format(port=f.port)
    elif f.bind in EVERYONE:
        what = PORT_OPEN_TO_NETWORK.format(port=f.port, ours=ours, your_its=YOUR if f.here else ITS)
    else:
        what = f"{_bracket(f.bind or 'localhost')}:{f.port} {ours}"
    if f.proxy:
        what += IS_SOCKS_PROXY_PROGRAMS.format(theirs=theirs)
    elif f.to_path:
        what += OPENS_SOCKET.format(to_path=f.to_path, theirs=theirs)
    elif _is_loopback(f.host):
        what += OPENS_PORT_ON_ITSELF.format(to=f.to, theirs=theirs)
    else:
        what += OPENS_AS_SEES.format(bracket=_bracket(f.host), to=f.to, theirs=theirs)
    return what + (SSH_SAYS_WHICH_PORT if f.any_port else "")


def same_spot(f: Forward, g: Forward) -> bool:
    """Whether two forwards on the same machine want the same port or socket file."""
    if f.path or g.path:
        return f.path == g.path
    if port_number(f.port) != port_number(g.port) or f.any_port:
        return False

    def spots(bind: str | None) -> set[str]:
        """The addresses it takes. 4 and 6 are all of that family."""
        return {"127.0.0.1", "::1"} if bind in (None, "localhost") else {"4", "6"} if bind in ("", "*") else \
            {{"0.0.0.0": "4", "::": "6"}.get(bind or "", bind or "")}

    def family(spot: str) -> str:
        return "6" if ":" in spot or spot == "6" else "4"
    return any(a == b or (family(a) == family(b) and family(a) in (a, b))
               for a in spots(f.bind) for b in spots(g.bind))


def forward_users(f: Forward, scene: Scene) -> str:
    """Who can connect to it, for the form."""
    if is_open(f, scene.gateway) is None:
        return MAYBE_YOUR_NETWORK_TOO
    if not is_open(f, scene.gateway):
        return ONLY_THIS_MACHINE if f.here else ONLY_SERVER_ITSELF
    if f.bind not in EVERYONE:
        return WHOEVER_CAN_REACH.format(bind=f.bind)
    return ANYONE_ON_YOUR_NETWORK if f.here else ANYONE_ON_SERVERS_NETWORK


def free_port(f: Forward, scene: Scene) -> str:
    """A port to listen on, going by where it leads: the same number, or one that's allowed and nobody has yet."""
    port = port_number(f.to) or 1080
    # macOS has its own screen sharing on 5900
    port += 8000 if port < 1024 else int(port == 5900)
    taken = {port_number(use.forward.port) for use in scene.uses if use.forward.here == f.here}
    return str(next((p for p in range(port, 65536) if p not in taken), port))


def _spot(block: Block) -> str:
    """What to call a block in the list."""
    if not block.header:
        return TOP_OF_FILE
    if block.kind == "match":
        return MATCH_VALUE.format(value=block.header.value)
    return DEFAULTS if block.patterns == ["*"] else " ".join(block.patterns)


def forward_trouble(f: Forward, scene: Scene, skip: tuple[str, int] | None = None,
                    required: bool | None = None) -> list[str]:
    """What may go wrong with a forward, a sentence or two each. skip is the option and place it has now.

    required says if Require forwards will be on, None goes by what's in the config.
    """
    out: list[str] = []
    where, spot = HERE if f.here else ON_SERVER, f.path or PORT_MATCH.format(match=f.port)
    mine: list[str] = []
    others: dict[str, None] = {}
    for use in scene.uses:
        if use.forward.here != f.here or (use.edited and (use.key, use.nth) == skip) or not same_spot(f, use.forward):
            continue
        if use.edited:
            mine.append(use.value + (ON_PATTERNS.format(patterns=use.block.patterns[0]) if scene.marked else ""))
        elif use.counts:
            mine.append(VALUE_FROM_BLOCK.format(value=use.value, block=_spot(use.block)))
        elif f.here and use.block.patterns:
            others[use.block.patterns[0]] = None
    if mine:
        out.append(IS_ALREADY_TAKEN.format(spot=spot[0].upper(), spot2=spot[1:], where=where, mine=few(mine, 2)))
    if f.here and scene.shared:
        out.append(SEVERAL_HOSTS_GET.format(spot=spot))
    elif others:
        out.append(USE_HERE_TOO_THEY_CANT.format(others=few(list(others)), s='s' * (len(others) == 1), spot=spot))
    number = None if f.path else port_number(f.port)
    low = bool(number and number < 1024) and (f.here or not scene.root)
    if low and f.here:
        out.append(PORTS_BELOW_1024_USUALLY_NEED.format(number=(number or 0) + 8000))
    elif low:
        out.append(ON_SERVER_ONLY_ROOT)
    if is_open(f, scene.gateway) is None:
        out.append(THIS_MAY_BE_OPEN)
    elif is_open(f, scene.gateway):
        out.append(ANYONE_WHO_CAN_REACH if f.here else
                   SERVER_HAS_TO_ALLOW)
    if f.path.startswith("~") or f.to_path.startswith("~"):
        out.append(SSH_DOESNT_KNOW_HERE)
    if f.path and f.here and not scene.unlink:
        out.append(IF_SOCKET_FILE_IS_STILL)
    if not (scene.required if required is None else required) and (
            low or scene.tunnel or (f.here and (others or scene.shared))):
        out.append(IF_IT_FAILS_SSH_CONNECTS)
    return out


def _taken(doc: Document, alias: str) -> str | None:
    """The error if a Host line already names alias, None if it's free. A wildcard that covers it doesn't count."""
    for block in doc.blocks():
        if alias in block.patterns:
            assert block.header  # or it had no patterns
            return IS_ALREADY_ON_LINE.format(alias=alias, lineno=doc.lineno(block.header))
    return None


def set_patterns(doc: Document, block: Block, patterns: list[str]) -> None:
    """Rewrite the Host line, the settings stay.

    ValueError if there are none left, or a new one is bad or taken. What was there before isn't checked.
    """
    if not patterns:
        raise ValueError(HOST_NEEDS_AT_LEAST)
    if patterns == block.patterns:
        return  # keep their spacing and quotes
    for p in patterns:
        if p in block.patterns:
            continue  # may be odd, but it's not what they're changing
        error = (alias_error(p) if is_concrete(p) else None) or _taken(doc, p)
        if error:
            raise ValueError(error)
    assert block.header and block.start is not None  # only hosts have patterns to change
    label = next((t for t in _titles(doc.lines[block.first:block.start])[-1:] if t[3] in block.patterns), None)
    fresh = [p for p in patterns if p not in block.patterns]
    if label and label[3] not in patterns:
        # a heading with the old name would look like a group's from now on. No new name, so one of the others
        doc.lines[doc.lineno(label[2]) - 1] = _retitle(label[2], (fresh or sorted(patterns, key=is_concrete, reverse=True))[0])
    doc.lines[block.start] = block.header.with_value(" ".join(map(quote_arg, patterns)))


def delete_lines(doc: Document, block: Block) -> list[Line]:
    """What delete_block would remove, one blank separator included."""
    end = block.end
    # a heading is about the hosts below it too, so it outlives the first one
    heading = _above(doc.lines[block.first:block.start], block.patterns)
    after = [ln.kind for ln in doc.lines[end:end + 2]]
    if after[:1] == ["blank"] and not (heading and after[1:] == ["comment"]):  # or it runs into the next comment
        end += 1
    return doc.lines[block.first + heading:end]


def delete_block(doc: Document, block: Block) -> None:
    """Remove a block with its comments. A heading above it stays, see delete_lines()."""
    gone = delete_lines(doc, block)
    at = doc.lineno(gone[0]) - 1
    # in indented files a loose comment below could end up with the host above
    above = doc.blocks()[block.index - 1] if block.header and block.header.indent else None
    last = doc.lines[above.end - 1] if above and above.end else None
    del doc.lines[at:at + len(gone)]
    if above and at < len(doc.lines):
        now = doc.blocks()[above.index]
        if now.end and doc.lines[now.end - 1] is not last:
            doc.lines.insert(at, parse_line(doc.eol))
    header = next((i for i in range(at, len(doc.lines)) if doc.lines[i].kind == "header"), at)
    if at < len(doc.lines) and _top_of(doc.lines, header) < at and (doc.lines[at].kind == "comment" or doc.lines[at - 1].indent):
        doc.lines.insert(at, parse_line(doc.eol))  # or two headings become one, or a comment changes hosts


def defaults_block(doc: Document) -> Block:
    """The last Host *, which is where Defaults go. Adds one at the end of the file if there's none."""
    if not any(b.patterns == ["*"] for b in doc.blocks()):
        _insert_header(doc, len(doc.lines), "Host *")
    return [b for b in doc.blocks() if b.patterns == ["*"]][-1]


# --- several hosts at once ---

Targets = Tuple[Tuple[int, str], ...]  # block index and alias of each marked host


@dataclass(eq=False)
class MarkedBlock(Block):
    """Stands in for a block in the form. Its options are the ones every marked host has the same of.

    Only for reading. Index and position are the first marked host's, the header is a dummy.
    """
    each: list[tuple[str, Block]]  # every marked host, by alias
    near: dict[str, list[Block]]  # App.near() by alias
    rows: dict[str, tuple[Text, Text, str]]  # what the form shows by option, once it's worked out

    def others(self, alias: str, block: Block) -> list[Block]:
        """App.near() for one marked host and its block."""
        return self.near[alias]

    def shadowed(self, doc: Document, key: str) -> list[str]:
        """Hosts where an earlier line beats what their own block says, or would say."""
        return [a for a, b in self.each if find_shadow(doc, b, key, a, self.others(a, b))]


def common_options(blocks: list[Block]) -> list[Line]:
    """The first block's lines, for the options that are the same in all of them."""
    def differs(key: str) -> bool:
        want = get_values(blocks[0], key)
        return any(get_values(b, key) != want for b in blocks[1:])
    skip = {k for k in {ln.key for ln in blocks[0].options} if differs(k)}
    return [ln for ln in blocks[0].options if ln.key not in skip]


def few(names: list[str], most: int = 3) -> str:
    """The first few with commas, and how many more there are."""
    return ", ".join(names[:most]) + (AND_MORE.format(names=len(names) - most) if len(names) > most else "")


def count_hosts(n: int) -> str:
    """1 host or 3 hosts, for messages."""
    return N_HOST.format(n=n, s='s' * (n != 1))


def _common_name(a: str, b: str) -> str | None:
    """A name that two wildcards both match, with a character nobody uses where anything goes. None if there's none."""
    # how we got to each pair of places in the two: from where, and with what character
    came: dict[tuple[int, int], tuple[tuple[int, int], str]] = {}
    todo = [((-1, -1), "", 0, 0)]  # not recursive, long patterns would run into Python's limit
    while todo:
        before, c, i, j = todo.pop()
        here = i, j
        if here in came:
            continue  # it led nowhere
        came[here] = before, c
        p, q = a[i:i + 1], b[j:j + 1]
        if not p and not q:
            name = []
            while here in came:
                here, c = came[here]
                name.append(c)
            return "".join(reversed(name))
        steps = []
        if p == q == "*":
            steps = [("\ue000", i + 1, j), ("\ue000", i, j + 1)]
        elif p == "*":
            steps = [(q.replace("?", "\ue000"), i, j + 1)] * bool(q) + [("", i + 1, j)]
        elif q == "*":
            steps = [(p.replace("?", "\ue000"), i + 1, j)] * bool(p) + [("", i, j + 1)]
        elif p and q and (p == q or "?" in (p, q)):
            steps = [((q if p == "?" else p).replace("?", "\ue000"), i + 1, j + 1)]
        todo += [(here, c, x, y) for c, x, y in reversed(steps)]
    return None


def _label(line: Line) -> str:
    """The option's name in our forms, or as the file spells it if we have none."""
    return FIELD[line.key].label if line.key in FIELD else line.keyword.replace('"', "")


class Reach:
    """Finds the blocks for a name without trying them all."""

    def __init__(self, blocks: list[Block]) -> None:
        """Sort the blocks by what their patterns look like, so a lookup only tries the few that could match."""
        # the numbers are places in blocks, to get them back in file order
        self.exact: dict[str, list[tuple[int, Block]]] = {}
        self.picky = {n for n, b in enumerate(blocks) if any(p.startswith("!") for p in b.patterns)}  # have exclusions
        self.starts: dict[str, list[tuple[int, Block]]] = {}  # by what's in front of the first wildcard
        self.ends: dict[str, list[tuple[int, Block]]] = {}  # or behind the last, for *.example.com
        for n, b in enumerate(blocks):
            for p in ["*"] if b.kind == "preamble" else dict.fromkeys(b.patterns):
                if is_concrete(p):
                    self.exact.setdefault(p, []).append((n, b))
                elif not p.startswith("!"):
                    first, *_, last = re.split(r"[*?]", p)
                    (self.ends if last and not first else self.starts).setdefault(first or last, []).append((n, b))
        # only these can hit, and there are few, however long the names and the list
        self.start_sizes, self.end_sizes = {len(p) for p in self.starts}, {len(p) for p in self.ends}
        self.marks = min(8, max((p.count("?") for b in blocks for p in b.patterns), default=0))

    def blocks(self, name: str) -> list[Block]:
        """The ones that apply to a name, in file order, so the first to set something wins."""
        maybe = dict(self.exact.get(name, []))
        # a long list of aliases takes a while to go through, and without exclusions we know already
        found = {n: b for n, b in maybe.items() if n not in self.picky}
        for size in self.start_sizes:
            maybe.update(self.starts.get(name[:size], []))
        for size in self.end_sizes:
            maybe.update(self.ends.get(name[-size:], []))
        found.update((n, b) for n, b in maybe.items()
                     if n not in found and (b.kind == "preamble" or host_matches(b.patterns, name)))
        return [found[n] for n in sorted(found)]

    def covering(self, pattern: str) -> list[Block]:
        """The ones sure to apply to everything a wildcard stands for."""
        # characters nobody uses, so only a wildcard can match them. Once for * as a lot, and as every length that a
        # pattern with ? in it could tell apart, like node??* next to node*
        long, *short = (pattern.replace("?", "\ue000").replace("*", "\ue001" * n) for n in (64, *range(self.marks + 2)))
        every = [{b.index for b in self.blocks(name)} for name in short]
        return [b for b in self.blocks(long) if all(b.index in found for found in every) and not any(
            p.startswith("!") and _common_name(pattern, p[1:]) is not None for p in b.patterns)]


def _setting(line: Line) -> str:
    """A line the way the list shows it, 50 columns at most."""
    text = f"{_label(line)} {line.value}"
    return text if cells(text) <= 50 else fit(text, 49) + "~"


def block_label(block: Block) -> str:
    """What to call a block when talking about it, all its names included."""
    if block.kind != "host":
        return MATCH_VALUE.format(value=block.header.value) if block.header else TOP_OF_FILE
    return DEFAULTS if block.patterns == ["*"] else " ".join(block.patterns)
