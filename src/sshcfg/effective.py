"""What ssh ends up with for a host, and where each value comes from."""
from __future__ import annotations

import getpass
import os
import re
import shutil
from contextlib import suppress
from typing import Callable, NamedTuple

from .check import _judge, validate
from .hosts import RIVAL, _HOP, adds_up, beats, command_hop, host_matches, unquoted
from .includes import (
    Source, _BadInclude, _NotSet, _expand_env, has_match_exec, load_includes, pulled_in, read_document, ssh_home,
)
from .model import RENAMED, Block, Document, Line, parse_line, quote_arg, split_args
from .ssh import CANONICAL, NotChecked, _ssh_g, no_dns
from .text import *

# --- what ssh ends up with ---
#
# ssh -G gives the values, but not where they come from. So we walk the files ourselves for that,
# hand ssh just the lines we think count, and only name one if ssh gets to the same value with it.

class Rejected(Exception):
    """ssh won't take the config. Carries the Problem."""


class Origin(NamedTuple):
    """Where a setting comes from."""
    path: str | None  # None for the file we're editing
    block: Block
    lineno: int  # in path, from 1
    line: Line


class Hop(NamedTuple):
    """One stop on the way to a host."""
    name: str
    user: str
    address: str  # empty if we couldn't ask
    port: str
    owner: str  # whose settings put it in the chain
    command: str  # the proxy command it needs itself
    circle: bool


class Setting(NamedTuple):
    """One value ssh ends up with. An option with several has one of these for each."""
    key: str
    value: str
    origin: Origin | None  # None if no line sets it, or we can't tell which
    default: list[str] | None  # what ssh does by itself, None if it is just that


class Effective(NamedTuple):
    """All that ssh would do for one name."""
    name: str  # as asked, can have a user@
    values: dict[str, list[str]]  # what ssh -G says, by lowercase option
    settings: list[Setting]  # the same with origins, and what ssh -G keeps quiet about
    hops: list[Hop]  # nearest first
    lookup: Origin | None  # the line that makes ssh ask DNS for the name first
    unread: str  # system-wide config we had to leave out
    unsure: bool  # there's an Include only ssh can follow


def system_config() -> str | None:
    """The one ssh reads after ~/.ssh/config, and doesn't with -F."""
    prefix = os.path.dirname(os.path.dirname(shutil.which("ssh") or ""))
    if prefix not in ("", "/", "/usr") and os.path.isdir(os.path.join(prefix, "etc/ssh")):  # homebrew and such
        places = [os.path.join(prefix, "etc/ssh/ssh_config")]
    else:
        places = ["/etc/ssh/ssh_config", "/usr/etc/ssh/ssh_config"]
    return next((p for p in places if os.path.isfile(p)), None)


def with_system(doc: Document, path: str, ssh_dir: str) -> Document | None:
    """doc with the system-wide config behind it. None if we can't read that one safely.

    path is the system-wide one. ssh_dir is as for load_includes().
    """
    extra = Document.from_bytes(f"Host *\nInclude {quote_arg(path)}\n".encode("utf-8", "surrogateescape"))
    sources, errors, notes = load_includes(extra, ssh_dir)
    # nobody was asked about its Match exec. And relative paths mean another folder in there
    if errors or notes or has_match_exec(extra, sources) or any(
            not a.startswith("/") for s in sources for ln in s.doc.lines if ln.key == "include"
            for a in split_args(ln.value)):
        return None
    lines = list(doc.lines)
    if lines and not lines[-1].eol.endswith("\n"):
        lines[-1] = parse_line(lines[-1].raw.rstrip("\r\n") + "\n")
    return Document(lines + extra.lines)


def reach(doc: Document, sources: list[Source], name: str) -> list[tuple[Origin, bool]]:
    """Every line that counts for name, in the order ssh reads them. False for the ones a Match decides on."""
    pulled = pulled_in(sources)
    out: list[tuple[Origin, bool]] = []

    def walk(current: Document, path: str | None, sure: bool) -> None:
        """Collect the lines that apply in one file, going into its includes where they stand.

        path is None for the config itself. sure is False below a Match, where only ssh knows if it applies.
        """
        linenos = {id(ln): n for n, ln in enumerate(current.lines, 1)}
        for block in current.blocks():
            if block.kind == "host" and not host_matches(block.patterns, name):
                continue
            certain = sure and block.kind != "match"
            for line in block.options:
                if line.key == "include":
                    for s in pulled.get(id(line), []):
                        walk(s.doc, s.path, certain)
                else:
                    out.append((Origin(path, block, linenos[id(line)], line), certain))

    walk(doc, None, True)
    return out


def _read_g(text: str) -> dict[str, list[str]]:
    """What ssh -G printed, by lowercase option. Minus host, that's only the name we gave it."""
    out: dict[str, list[str]] = {}
    for line in text.split("\n"):
        key, _, value = line.partition(" ")
        if key and key != "host":
            out.setdefault(key.lower(), []).append(value)
    # it prints a LocalForward to a socket file a second time, as a DynamicForward that isn't there
    for value in out.get("localforward", []):
        # anywhere else it leads to is in brackets. And a path can have spaces
        fake = next((v for v in out.get("dynamicforward", []) if value.startswith(v + " ") and value[len(v) + 1:][:1] != "["), None)
        if fake is not None:
            out["dynamicforward"].remove(fake)
    if out.get("dynamicforward") == []:
        del out["dynamicforward"]
    return out


def _origins(lines: list[tuple[Origin, bool]], values: dict[str, list[str]], name: str,
             more: tuple[str, ...]) -> dict[str, list[Origin | None]]:
    """Which line each value comes from, None where we can't be sure.

    lines are the ones that count for name, in ssh's order, and whether each is certain to. values is what ssh -G says.
    more is extra arguments for asking it again.
    """
    sure: dict[str, list[Origin]] = {}
    seen: dict[str, Line] = {}
    for origin, certain in lines:
        key = RENAMED.get(origin.line.key, origin.line.key)
        if not beats(origin.line, origin.line):
            continue
        group = min(key, RIVAL.get(key, key))
        if adds_up(key):
            if certain:
                sure.setdefault(key, []).append(origin)
        elif group not in seen:
            seen[group] = origin.line
            if certain:
                sure[key] = [origin]
        elif not beats(seen[group], origin.line):
            sure.pop(key, None)  # both have a say
    args = [a for o, certain in lines if certain and o.line.key != "ignoreunknown"
            for a in ("-o", f"{o.line.keyword} {o.line.value}")]
    try:
        run = _ssh_g(["-F", "/dev/null", *more, "-o", "IgnoreUnknown=*", *args, "--", name], tty=True)
    except (OSError, ValueError, NotChecked):  # ValueError is a NUL in some value
        return {}
    alone = _read_g(run.stdout) if run.returncode == 0 else {}
    found: dict[str, list[Origin | None]] = {}
    for key, got in values.items():
        mine = sure.get(key, [])
        if len(mine) > len(got):  # ssh drops a line that's there twice
            once: dict[str, Origin] = {}
            for o in mine:
                once.setdefault(" ".join(split_args(o.line.value)), o)
            mine = list(once.values())
        if key == "ignoreunknown" and mine and split_args(mine[0].line.value)[:1] == got:
            found[key] = [mine[0]]  # we had to ask with our own
            continue
        here: list[Origin | None] = []
        for n, value in enumerate(got):
            if not mine or value not in alone.get(key, []) or (not adds_up(key) and alone[key] != got):
                here.append(None)
            elif not adds_up(key):
                here.append(mine[0])
            else:
                named = [o for o in mine if value in split_args(o.line.value)]
                # the second time ssh lists a value it's from the next line that has it
                named = named[min(got[:n].count(value), len(named) - 1):]
                # ssh rewrites forwards, so those only go by position
                here.append(named[0] if named else mine[n] if len(mine) == len(got) and alone[key] == got else None)
        found[key] = here
    return found


def goes_around(hop: Hop) -> str:
    """What to say about the hop that closes a circle."""
    return IS_REACHED_THROUGH_WHICH.format(owner=hop.owner, name=hop.name)


def _next_stop(got: dict[str, list[str]]) -> tuple[str, bool]:
    """What ssh goes through next, as in a ProxyJump, and whether that's another ssh started by a ProxyCommand.

    got is what ssh -G says. Empty if it goes directly, or by something we can't follow.
    """
    jump, command = (got.get(k, [""])[0] for k in ("proxyjump", "proxycommand"))
    if jump and jump.lower() != "none":
        return unquoted(jump), False
    at = command_hop(command)
    if not at or "%" in command[at[0]:at[1]] or re.search(r"\s-\w*J|proxy(jump|command)", command, re.IGNORECASE):
        return "", False  # with its own way there it doesn't go by the config
    return command[at[0]:at[1]], True


def jump_chain(values: dict[str, list[str]], name: str,
               ask: Callable[[str, tuple[str, ...]], dict[str, list[str]]]) -> list[Hop]:
    """Everything between here and name, nearest first. ask(host, args) gives a hop's own settings.

    values is what ssh -G says about name. An ssh in a ProxyCommand ends the chain, we only go on to see if it closes
    a circle.
    """
    chain: list[Hop] = []
    owner, followed = name, {name.rpartition("@")[2]}
    value, hidden = _next_stop(values)
    while value:
        new = []
        for n, part in enumerate(value.split(",")):
            m = _HOP.fullmatch(part)
            host = m[3].strip("[]") if m else ""
            user, port = ((m[2] or "")[:-1], (m[4] or "").strip(":/")) if m else ("", "")
            more = (("-l", user) if user else ()) + (("-p", port) if port else ())
            if n:  # ssh only reaches the first one by its own rules, the rest go through the one before
                more += ("-o", "ProxyCommand=none")  # see way_options()
            got = ask(host, more) if host else {}
            user, address, port = (got.get(k, [d])[0] for k, d in (("user", user), ("hostname", ""), ("port", port)))
            new.append((Hop(host or part, user, address, port, owner, got.get("proxycommand", [""])[0], "loop" in got), got))
        first, got = new[0]
        value, command = _next_stop(got)
        circle = first.name in followed and bool(value)  # else it ends there
        if not hidden or circle:
            chain = [first._replace(circle=first.circle or circle), *(hop for hop, _ in new[1:])] + chain
        if circle:
            break
        followed.add(first.name)
        owner, hidden = first.name, hidden or command
    return chain


def effective(path: str, doc: Document, name: str, agreed: bool | None = None, unread: str = "",
              read: Callable[[str], Document] = read_document) -> Effective:
    """What ssh would do with name, by its own account. doc is what's in path. Raises Rejected or NotChecked.

    agreed is as for validate(). unread is a system-wide config that path leaves out, to mention it. read is as for
    load_includes().
    """
    sources, _, notes = load_includes(doc, os.path.join(ssh_home(), ".ssh"), read)
    host = name.rpartition("@")[2]
    lines = reach(doc, sources, host)
    written = {ln.key for d in [doc] + [s.doc for s in sources] for ln in d.lines}
    more = no_dns(written) if notes or written & set(CANONICAL) else ()
    lookup = next((o for o, _ in lines if o.line.key in CANONICAL
                   and (split_args(o.line.value) or ["no"])[0].lower() not in ("no", "false", "none")), None)

    out: list[str] = []
    problems = validate(path, name, agreed, out, more)
    if problems:
        raise Rejected(problems[0])
    values = _read_g(out[0])
    # after a no, ssh -G still shows a later line's path, see beats(). Lines a Match decides on are anybody's guess
    agent = next((o.line for o, sure in lines if sure and o.line.key == "forwardagent"), None)
    if agent and [w.lower() for w in split_args(agent.value)] in (["no"], ["false"]) \
            and values.get("forwardagent") not in (["yes"], ["no"]):
        values["forwardagent"] = ["no"]
    try:
        defaults = _read_g(_ssh_g(["-F", "/dev/null", "--", host], tty=True).stdout)
    except OSError as e:
        raise NotChecked(CANT_RUN_SSH.format(strerror=e.strerror)) from None
    if more:
        for key in CANONICAL:  # these are our own answers, the config's show up below
            values.pop(key, None)
            defaults.pop(key, None)
    for key in defaults:
        values.setdefault(key, ["none"])
    origins = {} if notes else _origins(lines, values, name, more)
    settings = []
    for key, got in values.items():
        usual = defaults.get(key, [])
        settings += [Setting(key, v, o, None if got == usual else usual)
                     for v, o in zip(got, origins.get(key) or [None] * len(got))]
    # ssh -G keeps quiet about a few, like UseKeychain, and about a none
    settled: set[str] = set()
    for origin, certain in lines:
        key = RENAMED.get(origin.line.key, origin.line.key)
        if key in settled:
            continue
        if not certain or origin.line.value.lower() == "none":
            settled.add(key)  # a Match that has it first may have said none
        if key not in values and not adds_up(key) and key not in RIVAL and certain and not notes \
                and origin.line.value.lower() != "none" and all(s.key != key for s in settings):
            settings.append(Setting(key, origin.line.value, origin, []))

    stuck = False

    def ask(hop: str, args: tuple[str, ...]) -> dict[str, list[str]]:
        """A hop's settings. Empty if ssh won't say, just a loop key if it jumps through itself."""
        nonlocal stuck
        out: list[str] = []
        try:
            problems = [] if stuck else _judge(path, hop, agreed, out, more + args)
            if out:
                return _read_g(out[0])
            if any("jumphost loop" in p.text for p in problems):
                return {"loop": []}
        except NotChecked:
            stuck = True  # one timeout is enough
        return {}
    hops = jump_chain(values, name, ask)
    return Effective(name, values, settings, hops, lookup, unread, bool(notes))


def fill_tokens(path: str, name: str, values: dict[str, list[str]]) -> str | None:
    """A key's path as ssh will open it. None if it has a token we don't know.

    values is what ssh -G says for name, or the same from the files alone. Tokens like %h come from there.
    """
    known = {"%": "%", "d": "~", "n": name.rpartition("@")[2], "i": str(os.getuid()),
             **{t: values.get(k, [""])[0] for t, k in (("h", "hostname"), ("p", "port"), ("r", "user"))}}
    with suppress(KeyError, OSError):
        known["u"] = getpass.getuser()
    if "\ufffd" in path or any(t not in known for t in re.findall("%(.?)", path.replace("%%", ""))):
        return None
    try:
        return _expand_env(re.sub("%(.)", lambda m: known[m[1]], path))
    except (_BadInclude, _NotSet):
        return None
