"""Reading ssh, scp and sftp commands, typed or from the shell history, and making hosts out of them."""
from __future__ import annotations

import getpass
import os
import re
import time
from collections import Counter
from functools import lru_cache
from itertools import chain, count
from typing import Mapping, NamedTuple

from .check import check_value
from .hosts import (
    NOT_YET, PROGRAMS, RIVAL, _insert_header, _rules, _taken, add_host, adds_up, alias_error, get_values, host_matches,
    inherited, insert_index, none_lets_by, port_number, relevant, set_values,
)
from .includes import Row
from .model import FIELD, _IPV6, _WS, Document, is_concrete, parse_line, quote_arg, split_args
from .screen import tilde
from .ssh import NotChecked, _ssh_g
from .text import *
from .text import _LEFT_OUT

# --- ssh commands ---
#
# Turns ssh commands into settings, pasted ones and those in shell history. Never runs or expands anything:
# what only a shell could fill in gets refused.

_PROGRAM = r"(?:[A-Za-z_]\w*=\S*\s+)*(?:\S*/)?(ssh|scp|sftp|ssh-copy-id|sshpass)\s+"
# a prompt may come first. Not if it starts with the command already, or a # comment behind it passes for a prompt
_COMMAND = re.compile(r"\s*(?:(?!" + _PROGRAM + r")(?:(?:[^|;&'\"]{0,80}?[@~:][^|;&'\"]{0,80}?)?[$%>#❯]\s+|➜\s+\S+\s+))?" + _PROGRAM + r"(\S.*)",
                      re.S)
_VALUE_FLAGS = {"l": "user", "i": "identityfile", "J": "proxyjump", "S": "controlpath", "c": "Ciphers", "m": "MACs",
                "b": "BindAddress", "B": "BindInterface", "I": "PKCS11Provider", "e": "EscapeChar", "P": "Tag"}
_YES_FLAGS = {  # the last one wins, as for -S, -e, -c, -m, -b, -B, -I and -w. For -o and -l it's the first
    "A": {"forwardagent": "yes"}, "a": {"forwardagent": "no"}, "C": {"compression": "yes"},
    "4": {"addressfamily": "inet"}, "6": {"addressfamily": "inet6"}, "N": {"SessionType": "none"},
    "T": {"requesttty": "no"}, "t": {"requesttty": "yes"}, "X": {"forwardx11": "yes"}, "x": {"forwardx11": "no"},
    "Y": {"forwardx11": "yes", "ForwardX11Trusted": "yes"}, "g": {"GatewayPorts": "yes"},
    "M": {"controlmaster": "yes"}, "K": {"GSSAPIAuthentication": "yes", "GSSAPIDelegateCredentials": "yes"},
    "k": {"GSSAPIDelegateCredentials": "no"}}
_NO_LOGIN = "OQGV"
_FORWARD_HOST = r"(?:\[[^\]\s]+\]|[^:\s\[\]/]*)"
_FORWARD = re.compile(rf"((?:{_FORWARD_HOST}:)?[\w-]+|/[^:]+):({_FORWARD_HOST}:[\w-]+|/.+)")
_LISTEN = re.compile(rf"(?:{_FORWARD_HOST}:)?[\w-]+")

_DEST = re.compile(rf"(?:(?:ssh|sftp|scp)://)?(?:(.+)@)?(?:\[({_IPV6})\]|([\w.%-]+)|({_IPV6}))(?::(\d+))?/?")
_REMOTE = re.compile(r"(?:sftp|scp)://[^/]+|(?:[^/:]+@)?(?:\[[^\]]+\]|[^/:\[\]@]+)(?=(:|$))")
# what a shell would replace. A * before a port only looks like a glob, and an IPv6 address like a [set]
_LIVE = re.compile(r"[$][\w{(@*#?!$'\"-]|`|[?]|\*(?!:\d)|\[(?!" + _IPV6 + r"\])|\{[^{}\s]*(?:,|\.\.)[^{}\s]*\}")
_LIVE_QUOTED = re.compile(r"[$][\w{(@*#?!$-]|`")


class Word(NamedTuple):
    """One word of a shell command, without its quotes."""
    text: str
    fixed: int  # characters before the first thing only a shell can fill in


# options that make ssh run or load something on this machine
RUNS = {"proxycommand", "localcommand", "knownhostscommand", "pkcs11provider", "securitykeyprovider", "xauthlocation"}


class Login(NamedTuple):
    """What an ssh command says about a host, in config terms. options always has a hostname."""
    name: str  # the host as given, could be an alias
    options: dict[str, list[str]]  # for set_values
    dropped: list[str]  # what a config has no place for, and why

    @property
    def text(self) -> str:
        """user@host:port"""
        get = {k: v[0] for k, v in self.options.items()}
        host, port = get["hostname"].replace("%%", "%"), get.get("port", "22")
        user = get.get("user", "")
        if "%%" in user and user_fills_in():
            user = user.replace("%%", "%")  # literal_user() doubled it
        return (user + "@" if "user" in get else "") + (
            host if port == "22" else f"[{host}]:{port}" if ":" in host else f"{host}:{port}")


def shell_words(text: str) -> tuple[list[Word], bool]:
    """The first command's words, and whether anything follows it."""
    words: list[Word] = []
    i = 0
    while i < len(text):
        c = text[i]
        if c in " \t" or text.startswith("\\\n", i):
            i += 1 if c != "\\" else 2
            continue
        if c == "#":  # a comment
            return words, "\n" in text[i:].rstrip()
        start, out, fixed = i, [], None
        while i < len(text) and text[i] not in " \t\n;&|<>()":
            c = text[i]
            if c == "'":
                end = text.find("'", i + 1)
                if end < 0:
                    raise ValueError(THERES_QUOTE)
                out.append(text[i + 1:end])
                i = end + 1
            elif c == '"':
                i += 1
                while text[i:i + 1] != '"':
                    if i >= len(text):
                        raise ValueError(THERES_QUOTE)
                    if text[i] == "\\" and text[i + 1:i + 2] and text[i + 1] in '$`"\\\n':
                        i += 1
                        out.append(text[i].strip("\n"))
                    else:
                        if fixed is None and _LIVE_QUOTED.match(text, i):
                            fixed = len("".join(out))
                        out.append(text[i])
                    i += 1
                i += 1
            elif c == "\\":
                out.append(text[i + 1:i + 2].strip("\n"))
                i += 2
            else:
                if fixed is None and _LIVE.match(text, i):
                    fixed = len("".join(out))
                    if text.startswith("$(", i):
                        out.append("$")  # or the ( ends the command, and it's this word's fault
                        i += 1
                        break
                out.append(c)
                i += 1
        word = "".join(out)
        ended = i < len(text) and text[i] in "\n;&|<>()"
        if i > start and not (ended and text[i] in "<>" and text[start:i].isdigit()):  # the 2 in 2>file
            words.append(Word(word, len(word) if fixed is None else fixed))
        redirect = re.match(r"&?[<>]{1,2}(?:&\d|&-|[ \t]*(?:\$\([^)]*\)|\"[^\"]*\"|'[^']*'|\\.|[^\s;&|<>()])+)", text[i:]) if ended else None
        if redirect and not text.startswith("<<", i):  # where the output goes, the command goes on behind it
            i += redirect.end()
            continue
        if ended:
            return words, bool(text[i:].strip())
    return words, False


def read_command(text: str) -> Login | None:
    """What an ssh command, or a bare user@host:port, says about a host. None if it isn't one.

    ValueError says why a command can't be used.
    """
    found = _COMMAND.fullmatch(text)
    if found:
        return _read(found[2], found[3])  # 1 is the one it didn't start with
    try:
        login = _read("ssh", text)
    except ValueError:
        return None
    # a plain word is more likely an alias, and two are no login
    return login if len(login.options) > 1 and not login.dropped else None


def _read(program: str, text: str) -> Login:
    """read_command() once it's clear which program it is. text is everything after its name.

    ValueError if it can't be used, worded for the user.
    """
    if program == "sshpass":
        raise ValueError(SSHCFG_NEVER_HANDLES_PASSWORD)
    words, more = shell_words(text)
    options: dict[str, list[str]] = {}
    dropped: list[str] = []
    jumps: list[str] = []  # what came with -J

    def fixed(word: Word, upto: int | None = None) -> str:
        """The word's text. ValueError if a shell would change its first upto characters, or any without it."""
        if word.fixed < (len(word.text) if upto is None else upto):
            raise ValueError(HAS_SOMETHING_ONLY_YOUR_SHELL.format(text=word.text))
        return word.text

    def taken(other: str | None, name: str) -> bool:
        """Whether what's there for other keeps a later name from counting. A none doesn't always."""
        if other not in options:
            return False
        if [v.lower() for v in options[other]] != ["none"]:
            return True
        passed_over = other.lower() in NOT_YET or (other, name) == ("proxyjump", "proxycommand") and none_lets_by()
        return not passed_over

    def put(name: str, values: list[str], last: bool = False) -> None:
        """Set an option by ssh's rules: the first one wins, or they add up. last overrides what's there."""
        name = next((k for k in options if k.lower() == name.lower()), name)
        if name == "port":  # 022 is 22 to ssh
            values = [str(int(v)) if v.isascii() and v.isdigit() else v for v in values]
        if name == "port" and options.get(name, values) != values:
            raise ValueError(IT_NAMES_TWO_PORTS.format(options=options[name][0], values=values[0]))
        if adds_up(name.lower()):
            values = options.get(name, []) + [v for v in values if v not in options.get(name, [])]
        elif not last and (taken(name, name) or taken(RIVAL.get(name), name)):
            return  # ssh uses the first
        options[name] = values

    def leave_out(what: str, why: str) -> None:
        if f"{what} ({why})" not in dropped:
            dropped.append(f"{what} ({why})")

    def option(text: str) -> None:
        """What comes after -o."""
        line = parse_line(text.strip(_WS))
        if line.kind != "option" or not line.value or not re.fullmatch(r"\w+", line.key):
            raise ValueError(O_ISNT_SETTING_THOSE_LOOK.format(text=text))
        if line.key == "include":
            return leave_out("Include", READS_ANOTHER_CONFIG_FILE)
        if line.key in FIELD and _rules(line.key) == ("single", None) and len(split_args(line.value)) > 1:
            raise ValueError(O_HAS_MORE_THAN.format(text=text))
        # let the file's own rules sort out the quoting
        block = Document([parse_line("Host x\n"), line]).blocks()[-1]
        put(line.key if line.key in FIELD else line.keyword.replace('"', ""), get_values(block, line.key))

    def value_flag(flag: str, value: str) -> None:
        """Turn a flag with a value into options. ValueError if it can't be part of a host."""
        flag = "p" if flag == "P" and program in ("scp", "sftp") else flag
        if flag in _NO_LOGIN and program == "ssh":
            raise ValueError(WITH_SSH_DOESNT_LOG.format(flag=flag))
        elif flag == "p":
            put("port", [value])
        elif flag == "o":
            option(value)
        elif flag == "D" and program == "ssh":
            if not _LISTEN.fullmatch(value) or port_number(value.rpartition(":")[2]) is None:
                raise ValueError(D_SHOULD_BE_PORT.format(value=value))
            put("dynamicforward", [value])
        elif flag in "LR" and program == "ssh":
            match = _FORWARD.fullmatch(value)
            port = (match[1] if match else value).rpartition(":")[2]
            if not match and not (flag == "R" and re.fullmatch(_LISTEN.pattern + "|/[^:]+", value)) or port[:1] != "/" and port_number(port) is None:
                raise ValueError(SHOULD_LOOK_LIKE_8080.format(flag=flag, value=value, flag2=flag))
            put("localforward" if flag == "L" else "remoteforward", [" ".join(map(quote_arg, match.groups())) if match else value])
        elif flag == "w" and program == "ssh":
            put("Tunnel", ["point-to-point"])
            put("TunnelDevice", [quote_arg(value)], last=True)
        elif flag in "iJ" or flag == "c" or (flag in _VALUE_FLAGS and program == "ssh"):
            if program == "ssh-copy-id" and value.endswith(".pub"):
                value = value[:-4]  # it takes either half, ssh wants the private one
            name = _VALUE_FLAGS[flag]
            if flag == "J":
                if jumps:
                    raise ValueError(IT_HAS_J_TWICE.format(jumps=jumps[0], value=value))
                jumps.append(value)
            value = spelled(value) if name == "user" else value
            put(name, [value if name in FIELD else quote_arg(value)], last=program == "ssh" and flag in "SecmbBI")
        elif program == "ssh" or flag == "F":
            leave_out(f"-{flag}", _LEFT_OUT.get(flag, SSHCFG_DOESNT_KNOW))

    def yes_flag(flag: str) -> None:
        """Same for a flag without a value. Ones that only matter for a single connection go in the left out list."""
        if flag in _NO_LOGIN and program == "ssh":
            raise ValueError(WITH_SSH_DOESNT_LOG.format(flag=flag))
        if flag in _YES_FLAGS and (program == "ssh" or flag in "C46" or (flag == "A" and program != "ssh-copy-id")):
            for name, value in _YES_FLAGS[flag].items():
                if flag == "t" and options.get(name) == ["yes"]:
                    value = "force"  # -tt. A third one is back to yes, as for ssh
                if flag == "M" and options.get(name) == ["yes"]:
                    value = "ask"  # and -MM
                put(name, [value], last=True)
        elif program == "ssh":
            if flag not in "vqfnyskK":
                raise ValueError(SSH_HAS.format(flag=flag))
            leave_out(f"-{flag}", _LEFT_OUT.get(flag, SSHCFG_DOESNT_KNOW))

    def spelled(user: str, url: bool = False) -> str:
        """The user the way the config needs it. A URL has odd characters as %40.

        ValueError if there's no way to say it: here it's always just a name, but the config would fill in a ${VAR}.
        """
        if url:
            user = user.replace("+", " ")
            user = re.sub("(?:%[0-9A-Fa-f]{2})+", lambda m: bytes.fromhex(m[0].replace("%", "")).decode(errors="replace"), user)
        if "${" in user:
            raise ValueError(USER_CANT_GO_IN_CONFIG.format(user=user))
        return literal_user(user)

    def user_of(target: str) -> None:
        """The part before the @ counts where it stands: ssh takes whichever comes first, that or -l."""
        match = _DEST.fullmatch(target)
        if match and match[1] and ":" not in match[1]:
            put("user", [spelled(match[1], "://" in target)])

    target, rest, flags = None, [], True
    todo = list(reversed(words))
    while todo:
        word = todo.pop()
        if flags and word.text == "--":
            flags = False
        elif flags and word.text[:1] == "-" and len(word.text) > 1:
            for at, flag in enumerate(word.text[1:], 2):
                if flag not in PROGRAMS[program]:
                    fixed(word, at)
                    yes_flag(flag)
                    continue
                if at == len(word.text):
                    if program == "ssh-copy-id" and flag == "i" and (len(todo) < 2 or todo[-1].text[:1] == "-"):
                        break  # it finds one itself then
                    if not todo:
                        raise ValueError(NEEDS_SOMETHING_AFTER.format(flag=flag))
                    value = fixed(todo.pop())
                else:
                    value = fixed(word)[at:]
                if not value:
                    raise ValueError(NEEDS_SOMETHING_AFTER.format(flag=flag))
                value_flag(flag, value)
                break
        elif program == "ssh":
            if target is None:
                target = fixed(word)
                user_of(target)
            else:
                rest = [word, *reversed(todo)]
                break
        else:
            match = _REMOTE.match(word.text)
            # scp's local files have no colon
            if match and (program != "scp" or match[1] or "://" in match[0]):
                fixed(word, match.end())
                if target not in (None, match[0]):
                    raise ValueError(IT_NAMES_TWO_SERVERS_SSHCFG)
                target = match[0]
    if rest:
        # don't repeat it, there could be a password in it
        leave_out(COMMAND_TO_RUN_THERE, TYPE_IT_AFTER_ALIAS)
    if more:
        leave_out(EVERYTHING_FROM_FIRST, THATS_FOR_YOUR_SHELL)

    if not target:
        raise ValueError(THERES_NO_SERVER)
    match = _DEST.fullmatch(target)
    if not match or target.startswith("-"):
        raise ValueError(DOESNT_LOOK_LIKE_SERVER.format(target=target))
    user, host, port = match[1], match[2] or match[3] or match[4], match[5]
    if user and ":" in user:
        raise ValueError(THERE_SEEMS_TO_BE_PASSWORD)
    if ":" in host:
        host = host.replace("%", "%%")  # a network interface, but % means something in a config
    put("hostname", [host])
    if user:
        put("user", [spelled(user, "://" in target)])
    if port:
        put("port", [port])
    port = options.get("port", ["22"])[0]
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 0 < int(port) < 65536:
        raise ValueError(PORT_HAS_TO_BE_NUMBER.format(port=port))
    for key, values in options.items():
        for value in values:
            error = check_value(key, value)
            if error:
                raise ValueError(f"{FIELD[key].label if key in FIELD else key} {error}")
    if "SessionType" in options and not {"localforward", "remoteforward", "dynamicforward"} & set(options):
        # without a tunnel that's a host you can never get a shell on
        del options["SessionType"]
        leave_out("-N", THATS_ONLY_USEFUL_TOGETHER)
    first = [k for k in ("hostname", "user", "port") if k in options]
    # it won't be called that in the config. If it is the name they typed, %h is meant for the config
    if host and options.get("hostname") != [host] and "%h" in (options.get("hostname") or [""])[0].replace("%%", ""):
        options["hostname"] = [re.sub("%(.)", lambda m: host if m[1] == "h" else m[0], options["hostname"][0])]
    return Login(host, {k: options[k] for k in first + [k for k in options if k not in first]}, dropped)


def add_login(doc: Document, alias: str, options: dict[str, list[str]]) -> None:
    """Add a host with a Login's options. ValueError if the alias is taken or no good."""
    add_host(doc, alias)
    for key, values in options.items():
        set_values(doc, next(b for b in doc.blocks() if alias in b.patterns), key, values)


def add_logins(doc: Document, logins: Mapping[str, dict[str, list[str]]]) -> None:
    """add_login() for each of them in turn, without reading the whole file again every time. alias to options."""
    blocks = doc.blocks()
    taken = {p for b in blocks for p in b.patterns}
    # only a Match or a wildcard can beat a new name, and the lines stay the same ones while their numbers change
    rivals = [(b, doc.lines[b.first]) for b in blocks if b.kind == "match" or not all(map(is_concrete, b.patterns))]
    for alias, options in logins.items():
        error = alias_error(alias) or (_taken(doc, alias) if alias in taken else None)
        if error:
            raise ValueError(error)
        top = next((line for b, line in rivals if b.kind == "match" or host_matches(b.patterns, alias)), None)
        try:
            at = doc.lineno(top) - 1 if top else len(doc.lines)
        except ValueError:  # it was the last line and had no line ending, so there's another one in its place
            at = insert_index(doc, alias)
        _insert_header(doc, at, f"Host {quote_arg(alias)}")
        start = at + (doc.lines[at].kind == "blank")
        own = Document([doc.lines[start]])  # the options only care about their own block
        for key, values in options.items():
            set_values(own, own.blocks()[1], key, values)
        doc.lines[start + 1:start + 1] = own.lines[1:]
        taken.add(alias)


def suggest_alias(doc: Document, login: Login, taken: set[str]) -> str:
    """An alias for a new host that isn't in taken.

    Usually the first part of its name, with more behind it if need be.
    """
    host = login.name.partition("%")[0]
    if host not in taken and not alias_error(host) and any(
            p != ["*"] and host_matches(p, host) for p in (b.patterns for b in doc.blocks() if b.kind == "host")):
        return host  # a shorter one would lose what Host *.example.com sets
    parts = host.lower().split(".")
    if ":" in host or re.fullmatch(r"[\d.]+", host):
        parts = ["host-" + re.sub(r"\W+", "-", host.lower())]
    elif parts[0] == "www" and len(parts) > 2:
        del parts[0]
    parts = [re.sub(r"[^a-z0-9_-]+", "", p).strip("-") for p in parts]
    name = parts[0] or "host"
    # the last two are the domain
    more = [f"{name}-{parts[1]}"] if len(parts) > 3 and parts[1] else []
    return next(n for n in chain([name], more, (f"{name}-{i}" for i in count(2))) if n not in taken)


def leads_to(row: Row) -> str:
    """The address a row connects to, in lowercase and with a % still doubled. Without a HostName that's the alias."""
    return re.sub("%(.)", lambda m: (row.alias or "") if m[1] == "h" else m[0], row.hostname or row.alias or "").lower()


def find_login(rows: list[Row], login: Login) -> Row | None:
    """The host in the config that already goes there, by its alias or by where it leads."""
    named = next((r for r in rows if r.alias and r.alias == login.name), None)
    if named:
        return named
    mine = {k: v[0] for k, v in login.options.items()}
    for row in rows:
        if not row.alias or leads_to(row) != mine["hostname"].lower():
            continue
        blocks = relevant(row.doc.blocks(), row.block, row.alias)

        def has(key: str, default: str = "") -> str:
            found = get_values(row.block, key) or inherited(row.doc, row.block, key, row.alias, blocks)[0]
            return (found or [default])[0]
        jump = has("proxyjump", "none")
        if has("port", "22") == mine.get("port", "22") \
                and ("user" not in mine or has("user", local_user()) == mine["user"]) \
                and mine.get("proxyjump", jump) == jump:
            return row
    return None


@lru_cache(maxsize=None)
def user_fills_in() -> bool:
    """Whether this ssh gives a % in User a meaning. New ones do, for older ones it's part of the name."""
    try:
        return "user a%b" in _ssh_g(["-F", "/dev/null", "-o", "User=a%%b", "--", "sshcfg-check"]).stdout.splitlines()
    except (OSError, NotChecked):
        return False


def literal_user(name: str) -> str:
    """How to write a user in the config so ssh takes the name as it is."""
    return name.replace("%", "%%") if "%" in name and user_fills_in() else name


def local_user() -> str:
    """Who ssh logs in as without a User. Empty if this machine can't say."""
    try:
        return getpass.getuser()
    except (KeyError, OSError):
        return ""


# --- shell history ---
#
# Private stuff. Only read when asked to, and only lines that start with an ssh command get looked at.

HISTORY_MAX = 16 << 20  # bytes from the end of each file, the rest is ancient
_HISTORY_LINE = re.compile(r"\s*(?:\S*/)?(?:ssh|scp|sftp|ssh-copy-id)\s")
# these only sound like a password
_HARMLESS = re.compile(r"(?i)\w*Authentications?[= ]+[\w,-]+|NumberOfPasswordPrompts")
_SECRET = re.compile(r"(?i)sshpass|passw|passphrase|\bpwd=|secret|token|credential|api.?key|proxy-auth|SetEnv"
                     r"|:[^\s:@/,]+@")


class Found(NamedTuple):
    """A server from shell history, with all the commands that went there counted as one."""
    login: Login
    count: int  # type: ignore[assignment]  # hides tuple.count(), which nobody needs here
    last: int  # unix time, 0 if the file doesn't say
    score: float  # more for often and recently used


_SPAN = 100  # lines. A command that's open for longer was more likely misread
_SHELL_WORD = r"(?<![^\s;|&()]){}(?![^\s;|&()])"
_SHELL = re.compile(
    r"(?P<escape>\\.?)|(?P<quote>\$?['\"])|(?P<comment>(?<![^\s;|&()])#)|<<<"
    r"|<<(?P<tabs>-?)[ \t]*(?:(?P<q>['\"])(?P<quoted>.+?)(?P=q)|\\?(?P<bare>[A-Za-z_][\w.-]*))"
    r"|\(\(.*?\)\)|(?P<on>&&|\|\|?)|(?P<end>[;&()])"
    "|" + _SHELL_WORD.format(r"(?P<word>for|while|until|select|if|case|\{|do|then|else|elif|done|fi|esac|\})"))
_SHELL_CLOSE = {"'": re.compile(r"[^']*'"), '"': re.compile(r'(?:[^"\\]|\\.)*"'), "$'": re.compile(r"(?:[^'\\]|\\.)*'")}


class _Shell:
    """Tells whether bash would want more after the lines it got: an open quote, here document, loop and the like.

    Not a parser. It only has to be right about what people type, and _SPAN covers for the rest.
    """

    def __init__(self) -> None:
        """Before the first line."""
        self.lines = self.closed = 0  # how many it got, and how many of them until nothing was open
        self.quote = ""
        self.here: list[tuple[str, str]] = []  # here documents to come: the word that ends it, - if tabs don't count
        self.depth = self.parens = 0
        self.more = False  # the line ended in a \, | or &&

    @property
    def open(self) -> bool:
        """Whether the next line still belongs to the same command."""
        return bool(self.quote or self.here or self.depth or self.parens or self.more)

    def feed(self, line: str) -> None:
        """Read the next line."""
        self.lines += 1
        self._read(line)
        if not self.open:
            self.closed = self.lines

    def _read(self, line: str) -> None:
        """feed() without the counting."""
        if self.here and not self.quote:
            if (line.lstrip("\t") if self.here[0][1] else line) == self.here[0][0]:
                del self.here[0]
            return
        self.more = False
        at = command = 0  # where the command starts that's being read. Only its first word can be a keyword
        while True:
            if self.quote:
                close = _SHELL_CLOSE[self.quote].match(line, at)
                if not close:
                    return
                at, self.quote = close.end(), ""
            found = _SHELL.search(line, at)
            if not found or found["comment"]:
                return
            at = found.end()
            last = not line[at:].strip()
            if found["escape"]:
                self.more = found["escape"] == "\\"
            elif found["quote"]:
                self.quote = found["quote"]
            elif found["quoted"] or found["bare"]:
                self.here.append((found["quoted"] or found["bare"], found["tabs"]))
            elif found["on"]:
                self.more, command = last, at
            elif found["end"]:
                self.parens = max(0, self.parens + {"(": 1, ")": -1}.get(found["end"], 0))
                command = at
            elif found["word"] and (not line[command:found.start()].strip() or found["word"] == "{" and last):
                if found["word"] in ("for", "while", "until", "select", "if", "case", "{"):
                    self.depth += 1
                elif found["word"] in ("done", "fi", "esac", "}"):
                    self.depth = max(0, self.depth - 1)
                command = at


def history_files() -> list[str]:
    """The ones there are. Doesn't open any."""
    home = os.path.expanduser("~")
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local/share")
    paths = [os.path.expanduser(os.environ.get("HISTFILE") or ""),
             os.path.join(os.environ.get("ZDOTDIR") or home, ".zsh_history"),
             *(os.path.join(home, n) for n in (".zsh_history", ".zhistory", ".histfile", ".bash_history")),
             os.path.join(data, "fish/fish_history")]
    found: dict[str, str] = {}
    for path in paths:
        if os.path.isabs(path) and os.path.isfile(path):  # not a fifo, not /dev/null
            found.setdefault(os.path.realpath(path), path)
    return list(found.values())


def history_entries(path: str, data: bytes) -> list[tuple[int, str]]:
    """The commands in a shell's history file, oldest first: when, in epoch seconds or 0, and what.

    path only tells which shell it is, data is what's in the file.
    """
    name = os.path.basename(path)
    if name == "fish_history":
        text = data.decode(errors="replace")
        return [(int(m[2] or 0), re.sub(r"\\([\\n])", lambda e: "\n" if e[1] == "n" else "\\", m[1]))
                for m in re.finditer(r"^- cmd: (.*)(?:\n  when: (\d+))?", text, re.M)]
    # .zhistory and .histfile are zsh's, and so is anything with its time stamps in it, whatever the login shell
    bash = "bash" in name or ("zsh" not in name and name not in (".zhistory", ".histfile") and os.environ.get("SHELL", "").endswith("bash")
                              and not re.search(rb"^: *\d+:\d+;", data, re.M))
    if not bash:  # zsh hides some bytes from itself
        data = re.sub(rb"\x83(.)", lambda m: bytes([m[1][0] ^ 32]), data, flags=re.S)
    out: list[tuple[int, list[str]]] = []
    when, stamped, joined = 0, False, False
    loose = False  # these are from a session that wrote no stamps, so every line is a command
    shell = _Shell()
    for line in data.decode(errors="replace").split("\n"):
        stamp = re.fullmatch(r"#(\d{9,})", line) if bash else None
        if stamp:
            when, stamped, joined, loose, shell = int(stamp[1]), True, False, False, _Shell()
            continue
        if joined and stamped and not loose and _HISTORY_LINE.match(line) and not line[:1].isspace():
            for text in out[-1][1][shell.lines:]:  # only the ones since the last time, a long file has many of these
                shell.feed(text)
            # part of a longer command it would be in quotes, in a here document or in a loop
            loose = not shell.open or shell.lines - shell.closed > _SPAN
            joined = not loose
        if joined:
            out[-1][1].append(line)
        else:
            header = None if bash else re.match(r": *(\d+):\d+;", line)
            if header:
                when, line = int(header[1]), line[header.end():]
            out.append((when, [line]))
            when = 0
        joined = line.endswith("\\")
        if joined and not bash:  # zsh put that there for the line break
            out[-1][1][-1] = out[-1][1][-1][:-1]
        joined = joined or stamped and not loose  # up to the next stamp it's all one command
    return [(when, "\n".join(lines)) for when, lines in out]


def read_history(paths: list[str]) -> tuple[list[Found], int, list[str]]:
    """Logins, best first, how many lines may have a password, and what couldn't be read."""
    uses: dict[tuple[str, ...], list[tuple[float, int, Login]]] = {}
    secret, errors, now = 0, [], time.time()
    for path in paths:
        try:
            with open(path, "rb") as f:
                size = f.seek(0, os.SEEK_END)
                f.seek(max(0, size - HISTORY_MAX))
                data = f.read(HISTORY_MAX)
        except OSError as e:
            errors.append(f"{tilde(path)}: {e.strerror}")
            continue
        if size > HISTORY_MAX:
            data = data.partition(b"\n")[2]  # likely half a line
        entries = history_entries(path, data)
        for n, (when, text) in enumerate(entries):
            if not _HISTORY_LINE.match(text):
                continue
            if _SECRET.search(_HARMLESS.sub("", text)):
                secret += 1
                continue
            try:
                login = read_command(text.strip())
            except ValueError:
                continue
            if not login or "\ufffd" in repr(login):
                continue
            # without a time, a thousand commands ago counts like a month
            age = max(0.0, (now - when) / 86400 / 30) if when else (len(entries) - n) / 1000
            host, user, port = ((login.options.get(k) or [""])[0] for k in ("hostname", "user", "port"))
            key = (host.lower(), user, port)  # Jo and jo are two users
            uses.setdefault(key, []).append((age, when, login))
    found = []
    for group in uses.values():
        group.sort(key=lambda use: use[0])
        # the options they use most, the newest if it's a tie
        common = Counter(repr(login.options) for _, _, login in group).most_common(1)[0][0]
        login = next(ln for _, _, ln in group if repr(ln.options) == common)
        # every use counts half as much for each month it's old
        found.append(Found(login, len(group), max(w for _, w, _ in group), sum(0.5 ** min(age, 999) for age, _, _ in group)))
    return sorted(found, key=lambda f: -f.score), secret, errors


def days_ago(when: int) -> str:
    """A unix time in words, like yesterday or 3 months ago."""
    days = max(0, int((time.time() - when) / 86400))
    if days < 2:
        return YESTERDAY if days else TODAY
    n, unit = (days, DAY) if days < 60 else (days // 30, MONTH) if days < 730 else (days // 365, YEAR)
    return S_AGO.format(n=n, unit=unit)
