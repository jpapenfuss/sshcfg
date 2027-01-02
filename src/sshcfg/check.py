"""Whether ssh takes a config. That runs its Match exec commands, so this knows what to ask about first."""
from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys
from collections import Counter
from functools import lru_cache
from typing import Callable, Hashable, Iterable, NamedTuple

from .hosts import INVALID_NAME, Reach, adds_up, alias_error, applies, host_matches, name_refused
from .includes import Unread, has_match_exec, load_includes, ssh_home
from .model import EQUALS_KEYS, FIELD, RENAMED, _BRACKETS, Document, is_concrete, option_key
from .ssh import CANONICAL, NO_SHELL, SSH_TIMEOUT, NotChecked, _ssh_g, no_dns
from .text import *

# --- talking to ssh ---

ALIKE = 8  # hosts of the same kind to ask ssh about, see token_hosts()
AT_ONCE = min(8, max(4, os.cpu_count() or 1))  # ssh and ssh-keygen we run side by side. They may just be waiting


class Problem(NamedTuple):
    """Something ssh rejects about the config."""
    line: int | None  # None when it's not in the file we checked
    text: str
    alias: str | None = None  # the host it showed up for, None if any will do


class NoSsh(NotChecked):
    """The same, because ssh didn't run or crashed. It may well work the next time."""


def ssh_command(alias: str, config: str | None) -> list[str]:
    """What to run to connect. config is the -F they started us with, if any."""
    return ["ssh"] + (["-F", config] if config else []) + ["--", alias]


def _wanted_commands(err: str) -> bool:
    """Whether ssh -G stopped at a Match exec it couldn't run without a shell. Before 8.0 or so it said that differently."""
    return f'Shell "{NO_SHELL}"' in err or bool(re.search("^Unable to execute '.*': Permission denied", err, re.M))


def command_lines(docs: Iterable[Document]) -> frozenset[str]:
    """The lines that can make ssh run a command just from reading them, or read another file that does."""
    return frozenset(ln.raw.strip() for d in docs for ln in d.lines if ln.key in ("include", "match")
                     or "match" in re.sub(r"[\"'\\]", "", ln.raw).lower() and ln.kind != "comment")


def options_in(docs: Iterable[Document]) -> set[str]:
    """Every option in there, and "canonical" if there's a Match for that. Those only count once ssh asked DNS."""
    lines = [ln for d in docs for ln in d.lines]
    return {ln.key for ln in lines} | {"canonical" for ln in lines if ln.key == "match" and "canonical" in ln.value.lower()}


def scan_config(path: str, keys: set[str] | None = None) -> tuple[list[Unread], bool, frozenset[str]]:
    """Include errors, whether ssh might run commands just reading this, and the command_lines() that's about.

    keys gets the options_in() it, if you want them.
    """
    try:
        with open(path, "rb") as f:
            doc = Document.from_bytes(f.read())
    except FileNotFoundError:
        doc = Document([])
    sources, errors, notes = load_includes(doc, os.path.join(ssh_home(), ".ssh"))
    if keys is not None:
        keys.update(options_in([doc] + [s.doc for s in sources]))
    return errors, has_match_exec(doc, sources) or bool(notes), command_lines([doc] + [s.doc for s in sources])


def validate(path: str, alias: str | None, agreed: bool | None = None, out: list[str] | None = None,
             more: tuple[str, ...] = ()) -> list[Problem]:
    """ssh -G on a real config, after a new scan. agreed is the user's answer about Match exec, None if never asked.

    No problems means ssh takes it, for alias at least. NotChecked if it never got to look.
    out gets what ssh printed, if you want it. more is extra arguments.
    """
    if agreed is False:
        raise NotChecked(CHECKING_IS_OFF)
    try:
        # includes can change any time, so never trust an older scan
        written: set[str] = set()
        errors, risky, _ = scan_config(path, written)
    except OSError as e:
        raise NotChecked(CANT_READ_CONFIG.format(strerror=e.strerror)) from None
    if errors:
        raise NotChecked(CANT_FOLLOW_INCLUDE.format(errors=errors[0]))
    if risky and not agreed:
        raise NotChecked(NEEDS_CONSENT)
    if not more and written & set(CANONICAL) and "canonical" not in written:
        more = no_dns(written)  # or a name nobody can look up right now makes it a bad config
    return _judge(path, alias, agreed, out, more)


def _judge(path: str, alias: str | None, agreed: bool | None, out: list[str] | None = None,
           more: tuple[str, ...] = ()) -> list[Problem]:
    """validate() without the scan, for more hosts right after one. The arguments are the same.

    Unless they agreed ssh gets no shell anyway.
    """
    try:
        run = _ssh_g(["-F", path, *more, "--", alias or "sshcfg-check"], commands=bool(agreed), tty=out is not None)
    except OSError as e:
        raise NoSsh(SSH_NOT_FOUND if isinstance(e, FileNotFoundError) else CANT_RUN_SSH.format(strerror=e.strerror)) from None
    if run.returncode < 0:
        raise NoSsh(SSH_CRASHED_WITH_SIGNAL.format(it=-run.returncode))
    if run.returncode == 0:
        if out is not None:
            out.append(run.stdout)
        return []
    if not agreed and _wanted_commands(run.stderr):
        raise NotChecked(NEEDS_CONSENT)
    if alias and INVALID_NAME in run.stderr:  # it didn't even look at the config
        if out is None:
            return _judge(path, None, agreed, None, more)
        return [Problem(None, name_refused(alias))]
    problems, refuses = [], False
    for text in run.stderr.splitlines():
        match = re.match(re.escape(path) + r":? line (\d+): (.*)", text)
        if match and match[2].startswith("RefuseConnection: ") and out is None:
            refuses = True  # ssh fails on purpose here, that's what the option is for. But it prints no settings
        elif match:
            problems.append(Problem(int(match[1]), match[2]))
        elif re.search(r"expand:? failed$|^invalid environment variable expansion$|^Pseudo-terminal will not be allocated", text):
            continue  # same error again, less detail, or no error at all
        elif out is None and text.startswith("jumphost loop via "):
            refuses = True  # only that one host is out of reach. p has it, and the rest of the config is fine
        elif out is None and text.lower().startswith("could not resolve hostname"):
            refuses = True  # that's DNS, not the config
        elif text.strip() and ": terminating, " not in text:
            problems.append(Problem(None, text.strip()))
    return problems or ([] if refuses else [Problem(None, SSH_EXITED_WITH_STATUS.format(returncode=run.returncode))])


# ssh -G takes any % in these
UNEXPANDED = {"identityfile", "certificatefile", "proxycommand", "localcommand", "knownhostscommand", "hostkeyalias"}


def find_token(doc: Document, problem: Problem) -> Problem:
    """ssh gives no line for a bad % or ${}, so look for the one it meant."""
    token = re.search(r"unknown key (%.)|env var (\$\{.*?\})", problem.text)
    if problem.line or not token:
        return problem
    seen, found = set(), []
    for block in doc.blocks():
        for line in block.options if applies(block, problem.alias or "sshcfg-check") else []:
            if line.key in UNEXPANDED or (line.key in seen and not adds_up(line.key)):
                continue
            seen.add(line.key)
            if (token[1] or token[2]) in line.value.replace("%%", ""):
                found.append(line)
    # ssh expands HostName first, and it takes fewer tokens
    found.sort(key=lambda ln: ln.key != "hostname")
    return problem._replace(line=doc.lineno(found[0])) if found else problem


def token_hosts(docs: Iterable[Document], most: int = sys.maxsize) -> list[str]:
    """Hosts to ask ssh about for bad % tokens and ${}, those only show up for a host that uses them.

    For a wildcard that's a few it covers, the ones that get to its lines if there are any. Host * needs none, ssh gets
    to that one for any name. most is how many to take of hosts that are alike: ssh reads the same options with the same
    tokens for them, in the same order. A thousand times HostName %h.example.com takes it a while.
    """
    docs = list(docs)
    blocks = [b for d in {id(d): d for d in docs}.values() for b in d.blocks() if b.kind == "host"]
    known = list(dict.fromkeys(p for b in blocks for p in b.patterns if is_concrete(p)))
    own: dict[str, set[str]] = {n: set() for n in known}  # what each sets under its own name
    for b in blocks:
        for p in b.patterns:
            if p in own:
                own[p].update(ln.key for ln in b.options)
    out: dict[str, None] = {}
    for b in blocks:
        if b.patterns == ["*"] or not any("%" in ln.value or "${" in ln.value for ln in b.options):
            continue
        out.update((p, None) for p in b.patterns if is_concrete(p))
        if not all(map(is_concrete, b.patterns)):
            some = [re.sub(r"[*?]", "x", p) for p in b.patterns if not p.startswith("!")]
            keys = {ln.key for ln in b.options if "%" in ln.value or "${" in ln.value}
            # a host with its own HostName never gets to the one here, so first those that leave the most to this block
            covered: list[str] = []
            free = 0
            for n in known:
                if host_matches(b.patterns, n):
                    covered.append(n)
                    free += not keys & own[n]
                    if free == 3:
                        break  # no need to look at thousands more
            picked = sorted(covered, key=lambda n: len(keys & own[n]))[:3]
            for key in keys:
                if all(key in own.get(n, ()) for n in picked):  # a made-up one sets nothing of its own
                    # nobody we took reads that line. A made-up name does, if no host of theirs
                    picked += [n for n in covered if key not in own[n]][:1] or [n for n in some if host_matches(b.patterns, n)][:1]
            out.update((n, None) for n in picked)
    names = [n for n in out if not alias_error(n)]  # or ssh rejects the name, and not the config
    every = [b for d in {id(d): d for d in docs}.values() for b in d.blocks()]
    if len(names) <= most or any(b.kind == "match" for b in every):  # one of those can go by anything
        return names
    reach, says = Reach(every), {id(b): tuple((ln.key, *([ln.value] if ln.key in ("include", "forkafterauthentication", "sessiontype", "remotecommand") else re.findall(
        r"%.?|\$\{[^}]*\}?", ln.value))) for ln in b.options) for b in every}
    alike: Counter[Hashable] = Counter()
    few = []
    for name in names:
        kind = tuple(says[id(b)] for b in reach.blocks(name))
        alike[kind] += 1
        few += [name] * (alike[kind] <= most)
    return few


def check_config(path: str, doc: Document, agreed: bool | None = None, also: tuple[str | None, ...] = (),
                 docs: Iterable[Document] | None = None) -> list[Problem]:
    """validate() for all hosts that could have trouble of their own. doc is what's in path.

    agreed is as for validate(), also names more to try. docs are all the files ssh gets to read, None to look.
    NotChecked if ssh can't judge, unless there's already something wrong.
    """
    problems = validate(path, None, agreed)
    if any(p.line for p in problems):
        return problems  # every host gets the same ones
    if docs is None:
        docs = [doc] + [s.doc for s in load_includes(doc, os.path.join(ssh_home(), ".ssh"))[0]]
    docs = list(docs)
    names = list(dict.fromkeys(token_hosts(docs, ALIKE) + [a for a in also if a]))
    written = options_in([doc, *docs])
    more = no_dns(written) if written & set(CANONICAL) and "canonical" not in written else ()
    # several at once, unless that would run their Match exec commands on top of each other
    size, done = 1 if agreed else AT_ONCE, set[str]()
    hangs = False
    while names:
        # here because it's slow to import and most configs don't need it
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(size) as pool:
            # a batch at a time, so a hung ssh still costs one timeout. map keeps the order
            for i in range(0, len(names), size):
                batch = names[i:i + size]
                try:
                    for alias, found in zip(batch, pool.map(lambda a: _judge(path, a, agreed, None, more), batch)):
                        problems += [p._replace(alias=alias) for p in found]
                except NotChecked:
                    if not problems:
                        raise
                    hangs = True
                    break  # what we have is enough to refuse it
        done = {*names, *done}
        # something's wrong, so now every host that has it
        names = [n for n in token_hosts(docs) if n not in done] if problems and not hangs else []
    # hosts can share a bad line, it's still one error
    unique: dict[tuple[int | None, str], Problem] = {}
    for p in problems:
        p = find_token(doc, p)
        unique.setdefault((p.line, p.text), p)
    return list(unique.values())


def _sample(f: Field) -> str:
    """A value to try an option with, when all we want to know is whether ssh has it."""
    # these reject a bare 1, which would hide the options after them
    odd = {"localforward": "1024 a:1", "setenv": "A=1", "hostkeyalgorithms": "ssh-ed25519",
           "pubkeyacceptedalgorithms": "ssh-ed25519"}
    return odd.get(f.key) or (f.choices[0] if f.choices else "yes" if f.type == "bool" else "1")


def unsupported(fields: list[Field]) -> set[str]:
    """Keys of the options this ssh doesn't have. If it can't be asked they pass as supported."""
    out: set[str] = set()
    left = list(fields)
    while left:
        args = [a for f in left for a in ("-o", f"{f.name}={_sample(f)}")]
        try:
            run = _ssh_g(["-F", "/dev/null"] + args + ["--", "sshcfg-check"])
        except (OSError, NotChecked):
            break
        if run.returncode == 0:
            break
        # ssh stops at the first one it doesn't know, so drop that and ask again
        names = {n.lower() for n in re.findall(r"Bad configuration option: (\S+)", run.stderr)}
        bad = {f.key for f in left} & names
        if not bad:
            # some other complaint, split up so it can't hide a bad option
            half = len(left) // 2
            return out | unsupported(left[:half]) | unsupported(left[half:]) if half else out
        out |= bad
        left = [f for f in left if f.key not in bad]
    return out


def accepted_choices(field: Field) -> list[str]:
    """Without the ones this ssh is too old for. Slow-ish, so only ask when the menu opens."""
    out = []
    for choice in field.choices:
        try:
            run = _ssh_g(["-F", "/dev/null", "-o", f"{field.name}={choice}", "--", "sshcfg-check"])
        except (OSError, NotChecked):
            return list(field.choices)
        if "unsupported option" not in run.stderr:
            out.append(choice)
    return out


@lru_cache(maxsize=None)
def puts_first() -> bool:
    """Whether this ssh takes a ^ in front of an algorithm list. 8.0 and older don't."""
    try:
        return _ssh_g(["-F", "/dev/null", "-o", "Ciphers=^aes256-ctr", "--", "sshcfg-check"]).returncode == 0
    except (OSError, NotChecked):
        return True


def fills_setenv() -> bool:
    """Whether this ssh fills in a % in SetEnv. Older ones pass it on as it is."""
    try:
        return "setenv A=%" in _ssh_g(["-F", "/dev/null", "-o", "SetEnv=A=%%", "--", "sshcfg-check"]).stdout.splitlines()
    except (OSError, NotChecked):
        return False


def ssh_complaints(lines: list[str], temp: Callable[[bytes, str | None], str]) -> list[str]:
    """What this ssh has against each of these config lines, "" for nothing and UNKNOWN if it can't tell.

    Each line is judged for itself, so they can all set the same option. What ssh gives no line number for, like a bad
    % token, only shows when there's a single line. temp is Store._temp.
    Raises NotChecked or OSError like _ssh_g().
    """
    out, start = [""] * len(lines), 0
    while start < len(lines):
        path = temp("".join(ln + "\n" for ln in lines[start:]).encode("utf-8", "surrogateescape"), None)
        try:
            # an address, or CanonicalizeHostname would go and ask DNS
            run = _ssh_g(["-F", path, "--", "127.0.0.1"])
        finally:
            os.unlink(path)
        said = {int(n): text for n, text in re.findall(re.escape(path) + r":? line (\d+): (.*)", run.stderr)}
        for n, text in said.items():
            if not text.startswith("RefuseConnection: "):  # that's just the option at work
                out[start + n - 1] = UNKNOWN if re.match("Bad configuration option|Unsupported option", text) else text
        if run.returncode and not said and len(lines) == 1:
            out[0] = (run.stderr.strip().splitlines() or [SSH_GIVES_NO_REASON])[-1]
        if not run.returncode or not said or ": terminating, " in run.stderr:
            break
        start += max(said)  # some mistakes end it right there, so go on behind that one
    return out


def ssh_algorithms(key: str) -> tuple[list[str], list[str]]:
    """The algorithms this ssh knows for an option in ALGORITHMS, and its built-in list. Empty if it won't say."""
    try:
        run = _ssh_g(["-F", "/dev/null", "--", "127.0.0.1"])
        own = next((ln.split()[1].split(",") for ln in run.stdout.splitlines() if len(ln.split()) == 2
                    and RENAMED.get(ln.split()[0].lower(), ln.split()[0].lower()) == key), [])
        for query in ALGORITHMS[key].queries:
            asked = subprocess.run(["ssh", "-Q", query], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   errors="replace", timeout=SSH_TIMEOUT)
            known = asked.stdout.split()
            if asked.returncode == 0 and known:
                return list(dict.fromkeys(known + own)), own  # old ones leave some out
    except (OSError, NotChecked, subprocess.TimeoutExpired):
        pass
    return [], []


def option_hint(name: str) -> str | None:
    """A message if ssh doesn't know this option. None if it does, or we couldn't ask."""
    try:
        run = _ssh_g(["-F", "/dev/null", "-o", f"{name}=1", "--", "sshcfg-check"])
    except (OSError, NotChecked):
        return None
    if "Bad configuration option" not in run.stderr:
        return None
    want = name.lower()
    ours = FIELD.get(want) or MORE.get(want)
    if ours:
        if want.startswith("gssapi"):
            return YOUR_SSH_DOESNT_HAVE_ONES.format(name=ours.name)
        if want in ("applemultipath", "usekeychain"):
            return YOUR_SSH_DOESNT_HAVE.format(name=ours.name)
        old = next((k for k, new in RENAMED.items() if new == want), "")
        return YOUR_SSH_IS_TOO_OLD.format(name=ours.name) + (IT_MAY_KNOW.format(old=old) if old else "")
    near = [f.name for f in FIELDS if want in f.key or want in f.label.lower()]
    near = near or [(FIELD.get(k) or MORE[k]).name for k in difflib.get_close_matches(want, [*FIELD, *MORE], 1)]
    return SSH_HAS_NO_OPTION_CALLED.format(name=name) + (DID_YOU_MEAN.format(near=near[0]) if near else "")


def add_values(key: str, own: list[str], more: list[str]) -> list[str]:
    """own with more behind it. A variable takes the place of the one with its name, ssh only sends the first."""
    if key.lower() == "setenv":
        names = {v.partition("=")[0] for v in more}
        own = [v for v in own if v.partition("=")[0] not in names]
    return own + list(dict.fromkeys(v for v in more if v not in own))


# case matters. The last two only do something with Kerberos, and in some ssh
METHODS = ("publickey", "keyboard-interactive", "password", "hostbased", "none", "gssapi-with-mic", "gssapi-keyex")


def check_value(key: str, value: str, new: bool = True) -> str | None:
    """What's wrong with a value that ssh -G lets through but can't work. None if it's fine.

    new also stops what can work but isn't worth the risk, for when they're only just typing it.
    """
    if "\n" in value or "\r" in value:
        return CANT_CONTAIN_LINE_BREAK
    if option_key(key) in EQUALS_KEYS and value.startswith("="):
        return CANT_START_WITH_SSH_WOULD
    if key.lower() in ("hostname", "user") and value:
        if value.startswith("-"):
            return CANT_START
        if key.lower() == "hostname" and re.search(r"\s", value):
            return CANT_CONTAIN_SPACES
        if re.search(r"[^\S ]|\s-", value):  # some systems have users with a space
            return CANT_CONTAIN_THAT_KIND
        if key.lower() == "hostname" and _BRACKETS.fullmatch(value):
            return GOES_WITHOUT_BRACKETS_HERE
        if key.lower() == "hostname" and "://" in value:
            return IS_JUST_SERVERS_NAME
        if key.lower() == "hostname" and "@" in value:
            return IS_JUST_ADDRESS_PART_BEFORE
        # ssh refuses these on its command line, but takes them from the config and may hand them to a shell,
        # as %r and %h in a ProxyCommand say. No host has one of these in its name
        odd = re.search(r"['`\";&<>|(){}]|\\$", re.sub(r"\$\{\w+\}", "", value) if key.lower() == "user" else value)
        if odd and new:
            return CANT_CONTAIN.format(odd=odd[0])
    if key.lower() == "preferredauthentications" and re.search(r"\s", value):
        return CANT_CONTAIN_SPACES_SSH_WOULD
    if key.lower() == "preferredauthentications":
        methods = [m for m in value.split(",") if m]
        if methods and not set(methods) & set(METHODS):  # it skips the ones it doesn't know, so one good one is enough
            odd_one = methods[0]
            near = [m for m in METHODS if m.startswith(odd_one.lower())] or \
                difflib.get_close_matches(odd_one.lower(), METHODS, 1, .5)
            return CANT_HAVE_SSH.format(odd_one=odd_one) + (CALLS_IT.format(near=near[0]) if near else KNOWS_NO_SUCH_METHOD)
    if key.lower() in ("controlpath", "userknownhostsfile"):
        bare = re.match(r"\$(\w+)", value)  # further in it's odd, but it works
        if bare and not os.path.exists(os.path.expanduser(value)):
            return CANT_HAVE_SSH_ONLY_FILLS.format(bare=bare[1], bare2=bare[1])
    if key.lower() == "sendenv":
        if value.lstrip("-").startswith("$"):
            return TAKES_JUST_NAMES_WITHOUT.format(sub=re.sub('[${}]', '', value))
        if "," in value:
            return TAKES_NAMES_WITH_SPACES.format(filter=' '.join(filter(None, value.split(','))))
    if key.lower() == "setenv":
        name = value.partition("=")[0]
        if name.startswith("export "):
            return GOES_WITHOUT_EXPORT_JUST_NAME
        if name.startswith("$"):
            return GOES_WITHOUT_JUST_NAME_VALUE
    return None


def ssh_takes(alias: str) -> bool:
    """ssh refuses the rest on its command line (or splits them at the @), and in a script they could do worse."""
    return alias.isprintable() and not alias.startswith("-") and not set(alias) & set(" '`\"$\\;&<>|(){},@")
