"""The commands behind another way to connect: other user, other key, sftp, a forward."""
from __future__ import annotations

import base64
import os
import re
import shlex
import signal
import subprocess
from contextlib import suppress
from typing import Iterable, NamedTuple

from .check import Problem, _wanted_commands, fills_setenv
from .commands import _FORWARD, literal_user
from .effective import Rejected, _read_g, goes_around, jump_chain, reach, system_config, with_system
from .files import true_path
from .hosts import RIVAL, WIDGETS, _HOP, _rules, adds_up, few, port_number, unquoted
from .includes import Source, load_includes, ssh_home
from .keys import load_public, signed_for
from .model import FIELD, RAW_KEYS, RENAMED, Document, Line, quote_arg, split_args
from .ssh import CANONICAL, NotChecked, _ssh_g, no_dns
from .text import *

# --- another way to connect ---
#
# ssh takes the first value it finds and reads its own command line before any config, so -l, -J and -o always win.
# Keys are the exception: every IdentityFile adds up, -i only goes first, and nothing on the command line takes the
# config's away. So for just one key we leave the config out, and hand ssh what it says about the host as -o.
# ssh -G gets asked about every command before we show it, with the same arguments.

NO_CONFIG = "/dev/null"
# sftp puts these before our options and after them, so ssh -G has to see them too
SFTP_FIRST = ["-oForwardX11 no", "-oPermitLocalCommand no", "-oClearAllForwardings yes", "-oControlMaster no"]
SFTP_LAST = ["-oForwardAgent no", "-s"]
FORWARDS = ("localforward", "remoteforward", "dynamicforward")


class Way(NamedTuple):
    """How to connect this one time. Whatever is empty stays as in the config."""
    do: str = "connect"  # or run, browse, forward
    command: str = ""  # for run
    terminal: bool = False  # for run
    user: str = ""
    key: str = ""  # full path, no ~
    jump: str = ""  # none is directly
    port: str = ""  # a forward, as it goes after -L
    debug: bool = False


class Plan(NamedTuple):
    """A command to run, and what ssh -G thinks of it."""
    args: list[str]
    notes: list[str] = []  # what won't be the way they asked
    error: str = ""  # why ssh won't run it


def no_address(forward: str) -> bool:
    """Whether a forward only says a port to listen on, so GatewayPorts decides who else can use it."""
    match = _FORWARD.fullmatch(forward)
    return not match or not re.search("[:/]", match[1])


def way_forward(text: str) -> str:
    """A port, two, or all of it, as ssh -L wants it. ValueError if it's none of those."""
    text = re.sub(r"^-L\s*", "", text.strip())
    short = re.fullmatch(r"([\w-]+)(?::([\w-]+))?", text)
    if short and (text[:1].isdigit() or all(port_number(p) for p in short.groups() if p)):  # or it's host:port, which is neither
        text = f"{short[1]}:localhost:{short[2] or short[1]}"
    text = re.sub(r"\s+", ":", text)
    match = _FORWARD.fullmatch(text)
    if not match or match[2].startswith(":"):  # only the side that listens can do without an address
        raise ValueError(TYPE_PORT_LIKE_5432_TWO)
    ports = [side.rpartition(":")[2] for side in (match[1], match[2]) if "/" not in side]
    bad = next((port for port in ports if not port_number(port)), None)
    if bad is not None:
        raise ValueError(ISNT_PORT_PORT_IS_NUMBER.format(bad=bad))
    return text


def way_text(args: list[str]) -> str:
    """args the way they'd go in a shell. Paths in the home folder get their ~ back."""
    home = os.path.expanduser("~").rstrip("/") + "/"
    return " ".join("~/" + shlex.quote(a[len(home):]) if a.startswith(home) and a != home else shlex.quote(a)
                    for a in args)


def way_overrides(way: Way, got: dict[str, list[str]]) -> dict[str, str]:
    """What the config has that gets in the way, and the option that stops it. got is what ssh -G says about it."""
    def says(key: str) -> str:
        return got.get(key, ["none"])[0].lower()
    out = {}
    alone = way.user or way.key or way.jump or way.port or way.debug or way.do == "forward"
    if alone and says("controlpath") != "none":
        # over a connection that's already open these do nothing, and a forward could outlive us
        out["controlpath"] = "ControlPath=none"
    if way.do != "connect":
        if says("remotecommand") != "none":  # ssh won't take two
            out["remotecommand"] = "RemoteCommand=none"
        if way.do == "browse" and says("requesttty") in ("yes", "true", "force"):  # sftp needs the line to itself
            out["requesttty"] = "RequestTTY=no"
        if says("forkafterauthentication") in ("yes", "true"):
            out["forkafterauthentication"] = "ForkAfterAuthentication=no"
    if way.do == "run" and got.get("sessiontype", ["default"]) != ["default"]:
        out["sessiontype"] = "SessionType=default"
    if (way.port or way.do == "forward") and says("clearallforwardings") in ("yes", "true"):
        out["clearallforwardings"] = "ClearAllForwardings=no"
    if way.key:
        if says("pkcs11provider") != "none":
            out["pkcs11provider"] = "PKCS11Provider=none"
        if says("pubkeyauthentication") in ("no", "false"):
            out["pubkeyauthentication"] = "PubkeyAuthentication=yes"
        methods = got.get("preferredauthentications", ["publickey"])[0]
        if "publickey" not in methods.split(","):
            out["preferredauthentications"] = f"PreferredAuthentications=publickey,{methods}"
    return out


def way_options(way: Way, got: dict[str, list[str]], flat: list[str] | None = None) -> list[str]:
    """The options for ssh, or for sftp if that's what browses. Without -F and the host.

    got is what ssh -G says without them. flat is way_flat()'s if the config gets left out, that covers the jump host.
    """
    sftp = way.do == "browse"
    args = ["-v"] * way.debug + ["-N"] * (way.do == "forward") + ["-t"] * (way.do == "run" and way.terminal)
    if way.user:
        args += ["-o", f"User={quote_arg(literal_user(way.user))}"] if sftp else ["-l", way.user]
    if way.key:
        # ssh fills in % either way, but -i looks for the file before it does
        args += ["-o", f"IdentityFile={quote_arg(way.key.replace('%', '%%'))}"] if "%" in way.key else ["-i", way.key]
        args += ["-o", "IdentitiesOnly=yes"]
    if way.jump == "none" and flat is None:
        args += ["-o", "ProxyCommand=none"]  # stops a ProxyJump too. -J none leaves a ProxyCommand alone in 9.6
    elif way.jump and flat is None:
        args += ["-o", f"ProxyJump={way.jump}"] if sftp else ["-J", way.jump]
    if way.port and not sftp:
        # we say it's for this machine, so never leave that to GatewayPorts
        args += ["-L", "localhost:" * no_address(way.port) + way.port]
    return args + ([a for v in way_overrides(way, got).values() for a in ("-o", v)] if flat is None else flat)


def way_through(jump: str, config: str | None, debug: bool = False) -> str:
    """The proxy command ssh itself makes of a ProxyJump, but one that still reads the config. debug adds -v.

    ValueError if it isn't a jump host we understand.
    """
    *before, last = unquoted(jump).split(",")
    match = _HOP.fullmatch(last)
    if not match or not match[3]:
        raise ValueError(SSHCFG_CANT_MAKE_OUT_JUMP.format(last=last))
    user, port = (match[2] or "")[:-1], (match[4] or "").strip(":/")
    args = ["ssh"] + ["-v"] * debug + (["-F", config] if config else []) + (["-J", ",".join(before)] if before else [])
    args += (["-l", user] if user else []) + (["-p", port] if port else [])
    return " ".join(shlex.quote(a.replace("%", "%%")) for a in args) + ' -W "[%h]:%p" -- ' + \
        shlex.quote(match[3].strip("[]").replace("%", "%%"))


def way_flat(way: Way, got: dict[str, list[str]], usual: dict[str, list[str]], quiet: list[Line],
             config: str | None) -> list[str]:
    """What the config says about a host as -o options, minus its keys and what way sets itself.

    got is leave_out()'s start. usual is what ssh -G says for a plain ssh without a config. quiet is
    from way_quiet().
    """
    skip = {"identityfile", "certificatefile", "identitiesonly", "controlmaster", "controlpath", "controlpersist",
            *CANONICAL, *way_overrides(way, got), *(["user"] if way.user else []),
            *(["sessiontype"] if way.do != "connect" else []),
            *(["forwardagent"] if way.do == "browse" else [])}  # sftp has its own
    out = []
    for key, values in got.items():
        if key in skip or values == usual.get(key):
            continue
        known = FIELD.get(key) or MORE.get(key)
        name = known.name if known else key
        if key == "proxyjump":
            name, values = "ProxyCommand", [way_through(values[0], config, way.debug)]
        elif key == "setenv":  # ssh only takes the first line of these
            values = [" ".join(map(quote_arg, values))]
        for value in values:
            value = value.replace(" [socks]:0", "")  # what ssh -G makes of a RemoteForward with just a port
            if key in ("hostname", "remotecommand") or key == "setenv" and "%" in value and fills_setenv():  # it did that already
                value = value.replace("%", "%%")
            elif key == "obscurekeystroketiming" and value.isdigit():
                value = f"interval:{value}"
            elif key == "escapechar":
                value = value[1:] if len(value) > 2 and value[0] == "\\" else value
            elif key == "user":
                value = literal_user(value)
            if key in FIELD and key not in RAW_KEYS and _rules(key) == ("single", None) or \
                    key not in FIELD and key in WIDGETS and WIDGETS[key].path and WIDGETS[key].shape == "one":
                value = quote_arg(value)
            out += ["-o", f"{name}={value}"]
    # IgnoreUnknown only helps the ones after it
    for line in sorted(quiet, key=lambda ln: ln.key != "ignoreunknown"):
        out += ["-o", f"{line.keyword}={line.value}"]
    return out


def way_quiet(doc: Document, sources: list[Source], alias: str, known: Iterable[str]) -> list[Line] | None:
    """The lines alias gets that ssh -G keeps quiet about, like UseKeychain. None if it's up to a Match.

    known is what ssh -G does have.
    """
    found: dict[str, Line] = {}
    for origin, certain in reach(doc, sources, alias):
        line = origin.line
        key = RENAMED.get(line.key, line.key)
        if key in known or key in found or adds_up(key) or key in RIVAL or key in GONE or line.value.lower() == "none":
            continue
        if not certain:
            return None
        found[key] = line
    return list(found.values())


class Ways:
    """Works out the commands for one host and has ssh -G check them. One per visit, it remembers the answers."""

    def __init__(self, doc: Document, config: str | None, alias: str, agreed: bool | None) -> None:
        """doc is the config as saved, since that's what ssh will read. config is its path for -F, None for ssh's own.

        agreed is the answer about Match exec, see validate().
        """
        self.alias = alias
        self.config = true_path(config) if config else None
        self.commands = bool(agreed)
        self.plans: dict[Way, Plan] = {}
        self.why = ""  # why there's no asking ssh
        self.refused = False  # it's because ssh won't run the plain command, another way may be fine
        self.now: dict[str, list[str]] = {}  # what ssh -G says without any changes
        self.usual: dict[str, list[str]] = {}  # and without a config
        self.quiet: list[Line] | None = None  # see way_quiet()
        self.no_dns: tuple[str, ...] = ()
        ssh_dir = os.path.join(ssh_home(), ".ssh")
        if agreed is False:
            self.why = CHECKING_IS_OFF
            return
        system = None if config else system_config()
        whole = with_system(doc, system, ssh_dir) if system else doc
        if not whole and agreed:
            self.commands = False  # they said yes to theirs, not to what's in the system-wide one
        sources, _, notes = load_includes(whole or doc, ssh_dir)
        lines = [ln for d in [whole or doc] + [s.doc for s in sources] for ln in d.lines]
        self.no_dns = no_dns({ln.key for ln in lines})
        # ssh -G doesn't show where one of these ends and the next one starts
        spaced = any(re.search(r"\s", a) for ln in lines if ln.key in ("userknownhostsfile", "globalknownhostsfile")
                     for a in split_args(ln.value))
        try:
            self.usual = self.ask(Way(), [], NO_CONFIG)
            self.now = self.ask(Way(), [])
        except NotChecked as e:
            self.why = str(e)
        except Rejected as e:
            self.why, self.refused = IT_SAYS.format(text=e.args[0].text.rstrip('.')), True
        # without the config ssh wouldn't look the full name up, and an include we can't read may have more
        if whole and not notes and not spaced and not any(ln.key in CANONICAL for ln in lines):
            self.quiet = way_quiet(whole or doc, sources, alias, {*self.now, *self.usual})

    def args(self, way: Way, options: list[str], config: str | None = None) -> list[str]:
        """The whole command. options go in front of the alias. config replaces the one ssh would use."""
        config, sftp = config or self.config, way.do == "browse"
        # sftp takes what's behind a colon for a path
        name = f"[{self.alias}]" if sftp and ":" in self.alias else self.alias
        return ["sftp" if sftp else "ssh"] + (["-F", config] if config else []) + options + ["--", name] + \
            [way.command] * (way.do == "run")

    def ask(self, way: Way, options: list[str], config: str | None = None) -> dict[str, list[str]]:
        """What ssh -G makes of args() with the same arguments.

        Rejected if ssh wouldn't run it, NotChecked if it can't say.
        """
        args = self.args(way._replace(do="connect") if way.do == "browse" else way, options, config)
        if way.do == "browse":  # that's how sftp runs it
            at = args.index("--")
            args = ["ssh", *SFTP_FIRST, *args[1:at], *SFTP_LAST, "--", self.alias, "sftp"]
        try:
            run = _ssh_g([*self.no_dns, *args[1:]], self.commands, tty=True)
        except (OSError, ValueError) as e:  # ValueError is a NUL
            raise NotChecked(CANT_RUN_SSH.format(strerror=e.strerror if isinstance(e, OSError) else e)) from None
        if run.returncode == 0:
            return _read_g(run.stdout)
        if not self.commands and _wanted_commands(run.stderr):
            raise NotChecked(THERES_MATCH_EXEC_NOBODY)
        # -v talks on stderr too, and so does a missing terminal
        said = [ln.strip() for ln in run.stderr.splitlines()
                if ln.strip() and not re.match(r"debug\d|Pseudo-t|OpenSSH_", ln)]
        raise Rejected(Problem(None, said[-1] if said else SSH_EXITED_WITH_STATUS.format(returncode=run.returncode)))

    def offered(self, got: dict[str, list[str]]) -> list[str]:
        """Every key and certificate ssh would offer, as full paths. got is what ask() said."""
        return [os.path.expanduser(p.replace("%%", "%")) for k in ("identityfile", "certificatefile")
                for p in got.get(k, []) if p.lower() != "none"]

    def plan(self, way: Way) -> Plan:
        """The command for way."""
        if way not in self.plans:
            try:
                self.plans[way] = self.work_out(way)
            except Rejected as e:
                if not self.refused:  # or it's the same refusal again
                    self.plans[way] = Plan(self.args(way, way_options(way, self.now)), [], e.args[0].text)
            except NotChecked as e:
                self.why = str(e)
        if self.why and not (self.refused and way in self.plans):
            blind = {"controlpath": ["maybe"], "remotecommand": ["maybe"]}  # these do no harm if there isn't one
            notes = [SSH_COULDNT_CHECK_THIS_CONFIG.format(why=self.why)] * (way != Way())
            notes += [KEYS_FROM_CONFIG_GET_OFFERED] * bool(way.key)
            return Plan(self.args(way, way_options(way, blind)), notes)
        return self.plans[way]

    def no_circle(self, got: dict[str, list[str]]) -> None:
        """Rejected if the jump hosts lead back to one another, ssh would start one after the other. got is what it says
        about ours."""
        def hop(host: str, args: tuple[str, ...]) -> dict[str, list[str]]:
            """What ssh -G says about a jump host."""
            run = _ssh_g([*self.no_dns, *(["-F", self.config] if self.config else []), *args, "--", host], self.commands)
            return _read_g(run.stdout) if run.returncode == 0 else {}
        with suppress(OSError, ValueError):
            ring = next((h for h in jump_chain(got, self.alias, hop) if h.circle), None)
            if ring:
                raise Rejected(Problem(None, goes_around(ring)))

    def work_out(self, way: Way) -> Plan:
        """plan(), when ssh does answer. Raises Rejected or NotChecked."""
        if way == Way():
            if self.refused:
                raise Rejected(Problem(None, self.why))
            self.no_circle(self.now)
            return Plan(self.args(way, []))
        first = Way(user=way.user, jump=way.jump)
        if self.refused:
            start = self.cured(way)
        else:
            start = self.ask(first, way_options(first, {})) if first != Way() else self.now
            clear = way_overrides(way, start).get("clearallforwardings")
            if clear:  # or it says nothing about the forwards we're letting back in
                start = {**self.ask(first, ["-o", clear] + way_options(first, {})), "clearallforwardings": ["yes"]}
        options = way_options(way, start)
        got, notes = self.ask(way, options), []
        self.no_circle(got)
        if way.user and got.get("user") != [way.user]:
            notes.append(SSH_MAKES_OF_THAT_USER.format(got=got.get('user', [SOMETHING_ELSE])[0]))
        certs = self.certificates(way, got)
        if way.key and set(self.offered(got)) != {way.key, *certs.values()}:
            alone = self.leave_out(way, start, got, list(certs))
            if alone:
                return Plan(self.args(way, alone, NO_CONFIG), notes)
            others = few([os.path.basename(p) for p in self.offered(got) if p not in (way.key, *certs.values())])
            notes.append(SSH_ALSO_OFFERS_FROM_CONFIG.format(others=others))
        return Plan(self.args(way, options), notes)

    def cured(self, way: Way) -> dict[str, list[str]]:
        """What to start from when ssh refuses the plain command: its answer once all that way may switch off is off.
        What it can't do without counts as set in the config, so it stays off. Rejected if ssh refuses that too."""
        every = {"controlpath": ["yes"], "remotecommand": ["yes"], "requesttty": ["yes"],
                 "forkafterauthentication": ["yes"], "sessiontype": ["none"]}
        start = self.ask(way, way_options(way, every))
        for key in way_overrides(way, every):
            try:  # with this one left alone ssh says what the config has for it, if it still answers
                real = self.ask(way, way_options(way, {k: v for k, v in every.items() if k != key})).get(key)
            except Rejected:
                real = every[key]
            start.pop(key, None)
            if real:
                start[key] = real
        return start

    @staticmethod
    def certificates(way: Way, got: dict[str, list[str]]) -> dict[str, str]:
        """The certificates in the config that are for way's key, as ssh -G says them, and their full paths."""
        key = load_public(way.key + ".pub") if way.key else None
        paths = {p: os.path.expanduser(p.replace("%%", "%")) for p in got.get("certificatefile", []) if p.lower() != "none"}
        return {p: path for p, path in paths.items() if key and signed_for(load_public(path), key)}

    def leave_out(self, way: Way, start: dict[str, list[str]], got: dict[str, list[str]],
                  certs: list[str]) -> list[str] | None:
        """Options that do the same as got without a config, so without its keys. None if they wouldn't.

        start is what ssh -G says with only way's user and jump host, or cured()'s. certs are the ones to keep.
        """
        if self.quiet is None:
            return None
        try:
            options = way_options(way, start, way_flat(way, start, self.usual, self.quiet, self.config))
            options += [a for c in certs for a in ("-o", f"CertificateFile={quote_arg(c)}")]
            alone = self.ask(way, options, NO_CONFIG)
        except (ValueError, Rejected):
            return None
        # what's meant to differ
        fine = {"identityfile", "certificatefile", "controlmaster", "controlpersist", "proxyjump",
                "preferredauthentications", *(["proxycommand"] if "proxyjump" in got else []),
                # got has our RequestTTY=no, alone ssh's own auto. With a subsystem to run, auto is no
                *(["requesttty"] if way.do == "browse" and alone.get("requesttty", ["auto"]) == ["auto"] else [])}
        if set(self.offered(alone)) != {way.key, *(os.path.expanduser(c.replace("%%", "%")) for c in certs)} or any(got.get(k) != alone.get(k) for k in {*got, *alone} - fine):
            return None
        return options


def run_here(args: list[str]) -> int:
    """subprocess.call() for a session in our terminal. If it suspends only itself, like ssh does for ~^Z, we go along."""
    woke: list[int] = []
    old = signal.signal(signal.SIGCONT, lambda signum, _: woke.append(signum))
    try:
        process = subprocess.Popen(args)
        while True:
            try:
                _, status = os.waitpid(process.pid, os.WUNTRACED | os.WCONTINUED)
            except ChildProcessError:
                return 0
            if os.WIFCONTINUED(status):  # linux doesn't mention the stop then
                woke.clear()
                continue
            if not os.WIFSTOPPED(status):
                process.returncode = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status)
                return process.returncode
            # a plain Ctrl-Z stops us too, so then we're only here because they came back. And without a shell to go back
            # to, nobody could wake us
            if not woke and os.getsid(0) != os.getpgrp():
                os.kill(os.getpid(), signal.SIGSTOP)
            woke.clear()
            with suppress(OSError):
                os.kill(process.pid, signal.SIGCONT)
    finally:
        signal.signal(signal.SIGCONT, signal.SIG_DFL if old is None else old)


def osc52(text: str) -> bytes:
    """The code that asks a terminal to put text on the clipboard. They never say if they did."""
    return b"\x1b]52;c;" + base64.b64encode(text.encode("utf-8", "surrogateescape")) + b"\x07"
