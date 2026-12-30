"""Starting up, and what sshcfg does without its interface: --list and --check."""
from __future__ import annotations

import argparse
import curses
import errno
import locale
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import termios
from contextlib import suppress
from typing import Callable

from .check import NoSsh, Problem, check_config, scan_config, ssh_takes
from .files import bad_permissions
from .header import VERSION
from .hosts import few
from .includes import host_rows, load_includes, ssh_home
from .model import Document, Line, is_concrete
from .screen import clean, tilde
from .ssh import NotChecked
from .store import Journal, SaveCutOff, Store
from .text import *
from .ui.app import App

# --- startup ---

def fail(text: str) -> int:
    """Complain on stderr. Returns the exit code, so callers can return it right away."""
    print(SSHCFG_TEXT.format(text=clean(text)), file=sys.stderr)
    return 1


def settle_save(config: str) -> None:
    """If a save of several files got cut off, ask whether to finish it or take it back. config is the real path."""
    try:
        journal = Journal.find(config)
        try:
            states = journal.states() if journal else []
        except OSError as e:  # find() could read them a moment ago
            assert journal
            journal.release()
            raise SaveCutOff(CANT_READ.format(filename=tilde(str(e.filename)), strerror=e.strerror)) from e
    except BlockingIOError:
        return  # another sshcfg is at it right now
    except SaveCutOff as e:
        fail(SAVE_OF_SEVERAL_FILES_GOT.format(e=e))
        print(ONCE_THAT_WORKS_AGAIN_RESTART)
        input(PRESS_ENTER_TO_GO)
        return
    except (OSError, ValueError) as e:
        if not os.path.lexists(Journal.name(config)):
            return  # we can't get into our own folder, so there's no telling and nothing in the way either
        why = IT_ISNT_PRIVATE if isinstance(e, OSError) and e.errno == errno.EPERM else \
            e.strerror if isinstance(e, OSError) else e
        fail(SAVE_OF_SEVERAL_FILES_GOT_CUT.format(why=why))
        print(LOOK_AT_YOUR_CONFIG.format(name=clean(tilde(Journal.name(config)))))
        input(PRESS_ENTER_TO_GO)
        return
    if not journal:
        return
    print(LAST_SAVE_GOT_CUT_OFF)
    for path, state in states:
        print(f"  {clean(tilde(path))}: " + {"new": SAVED_WORD, "old": NOT_SAVED_YET_2}.get(state, CHANGED_SINCE_STAYS))
    print()
    try:
        while True:
            answer = input(FINISH_SAVE_OR_TAKE).strip().lower()
            if answer in ("f", "t"):
                break
        left = journal.settle(answer == "f")
        print((DONE_EVERYTHING_IS_SAVED if answer == "f" else DONE_EVERYTHING) +
              (EXCEPT_FOR.format(left=clean(few([tilde(p) for p in left]))) if left else "."))
    except OSError as e:
        fail(THAT_DIDNT_WORK.format(strerror=e.strerror))
    finally:
        journal.release()


def ask_match_exec() -> bool:
    """Ask before ssh gets to run the config's commands. Raises EOFError or KeyboardInterrupt if they don't answer."""
    if sys.stdin.isatty():
        termios.tcflush(0, termios.TCIFLUSH)  # nothing typed before the question counts as a yes
    print(THIS_CONFIG_HAS_MATCH_EXEC)
    return input(CHECK_IT_Y_N).strip().lower() in ("y", "yes")


def _terminate(signum: int, _frame: object) -> None:
    """Signal handler. Exits through SystemExit, so the terminal gets restored and the working copy dealt with."""
    # closing a window can send two, and the second would interrupt the cleanup
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, signal.SIG_IGN)
    raise SystemExit(128 + signum)


# --- without the interface ---

def emit(lines: list[str]) -> None:
    """Print for scripts, one per line. Exits with 2 if it can't."""
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # go quietly when head or fzf has seen enough
    # the config's own bytes, whatever the locale
    data = "".join(line + "\n" for line in lines).encode("utf-8", "surrogateescape")
    try:
        while data:
            data = data[os.write(1, data):]
    except OSError as e:
        fail(CANT_WRITE_OUTPUT.format(strerror=e.strerror))
        raise SystemExit(2)


def list_hosts(path: str, given: bool, long: bool) -> int:
    """--list. Only reads, so it's quick, works on a broken config and never runs ssh. Returns the exit code.

    given: the path came from -F, so a missing file is an error.
    """
    doc = Document([])
    try:
        with open(path, "rb") as f:
            doc = Document.from_bytes(f.read())
    except OSError as e:
        if given or not isinstance(e, FileNotFoundError):
            return fail(f"{path}: {e.strerror}")
    sources, errors, notes = load_includes(doc, os.path.join(ssh_home(), ".ssh"))
    rows = [r for r in host_rows(doc, sources) if r.alias and ssh_takes(r.alias)]
    # clean() turns tabs into spaces, so the ones here are ours
    emit(["\t".join(clean(c) for c in r.text()) for r in rows] if long else list(
        dict.fromkeys(r.alias for r in rows if r.alias)))
    for text in errors + notes:  # their hosts are missing
        fail(text)
    return 1 if errors else 0


def twice_in(doc: Document) -> list[str]:
    """What to say about aliases with more than one block of their own."""
    lines: dict[str, list[str]] = {}
    for b in doc.blocks():
        if b.kind == "host" and len(b.patterns) == 1 and is_concrete(b.patterns[0]) and b.header:
            lines.setdefault(b.patterns[0], []).append(str(doc.lineno(b.header)))
    return [NOTE_IS_SET_UP_MORE.format(name=name, at=', '.join(at))
            for name, at in lines.items() if len(at) > 1]


def check_only(path: str, given: bool) -> int:
    """--check. 0: fine. 1: ssh rejects it. 2: can't tell, which isn't fine.

    given: the path came from -F. Without one a missing file is fine, but its permissions count.
    """
    def ask() -> bool:
        """ask_match_exec(), but only yes gets an answer. Raises NotChecked for the rest."""
        if not (os.isatty(0) and os.isatty(1)):
            raise NotChecked(IT_HAS_MATCH_EXEC)
        if not ask_match_exec():
            raise NotChecked(YOU_SAID)
        return True

    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, _terminate)
    store, why, twice = None, "", []
    try:
        os.stat(path)
        if not shutil.which("ssh"):
            why = NOT_CHECKED_SSH_NOT_FOUND
        elif not given and bad_permissions(path):
            emit([BAD_OWNER_OR_PERMISSIONS_MAKE.format(path=path, path2=path)])
            return 1
        else:
            store = Store(path)
            problems = first_check(store, ask)[0]
            twice = twice_in(store.load())
    except NotChecked as e:
        why = NOT_CHECKED_ARGS.format(args=e.args[0])
    except FileNotFoundError:
        why = DOESNT_EXIST
    except OSError as e:
        why = NOT_CHECKED_ARGS.format(args=e.strerror)
    except (EOFError, KeyboardInterrupt):
        print()
        why = NOT_CHECKED_2
    finally:
        if store:
            store.close()
    if why == DOESNT_EXIST and not given:  # ssh is happy without one
        emit([DOESNT_EXIST_NOTHING_TO_CHECK.format(path=path)])
        return 0
    if why:
        fail(f"{path}: {why}")
        return 2
    for text in twice:  # fine with ssh, so it doesn't change the answer
        print(clean(f"{path}: {text}"), file=sys.stderr)
    emit([clean(f"{path}:{p.line}: {p.text}" if p.line else f"{path}: {p.text}") for p in problems] or [PATH_OK.format(path=path)])
    return 1 if problems else 0


def first_check(store: Store, ask: Callable[[], bool]) -> tuple[list[Problem], bool | None, frozenset[str]]:
    """What has to pass before a config opens, the answer about Match exec if ask() had to be called, and the
    command_lines() there were when it was.

    Raises NotChecked if ssh didn't get to look. A NoSsh carries the answer and the lines.
    """
    agreed = None
    while True:
        errors, risky, lines = scan_config(store.copy)
        store.relock()
        if errors:
            return [Problem(None, e) for e in errors], None, lines
        if not risky or agreed is False:
            break
        agreed = ask()
        again = scan_config(store.copy)[2]
        store.relock()
        if again <= lines:  # or a file changed while they thought about it
            break
    try:
        return check_config(store.copy, store.load(), agreed), agreed, lines
    except NoSsh as e:
        e.args = (*e.args, agreed, lines)
        raise
    finally:
        store.relock()


def edit_broken(path: str, problem: Problem, lines: list[Line]) -> bool:
    """Offer their editor at the line ssh complains about. True if it exited with 0, so it's worth another look."""
    file, at = path, problem.line
    match = re.match(r"(/.+?):? line (\d+): ", problem.text)
    if match and not at:
        file, at = match[1], int(match[2])
    elif at and at <= len(lines):
        print(LINE_SAYS.format(at=at, raw=clean(lines[at - 1].raw.strip())))
    try:
        editor = shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi")
    except ValueError:
        return False
    if not editor or not shutil.which(editor[0]):
        return False
    name = os.path.basename(editor[0])
    try:
        if input(OPEN_IN_NOW_Y_N.format(file=tilde(file), name=name)).strip().lower() not in ("", "y", "yes"):
            return False
        # the ones that know +12, any other would open a file by that name
        there = [f"+{at}"] if at and re.fullmatch(r"(n?vim?|ex|nano|pico|emacs|emacsclient|kak|micro|joe|mg|ne)", name) else []
        return subprocess.call([*editor, *there, file]) == 0
    except OSError as e:
        fail(CANT_RUN_ARGS_STRERROR.format(args=name, strerror=e.strerror))
        return False


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    """The command line, sys.argv if argv is None. Exits by itself on --help, --version and nonsense."""
    parser = argparse.ArgumentParser(prog="sshcfg", description=MANAGE_SSH_CONFIG,
                                     epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter,
                                     allow_abbrev=False)
    parser.add_argument("filter", nargs="*", help=ONLY_SHOW_HOSTS_THAT_MATCH)
    parser.add_argument("-F", metavar="file", dest="config", help=USE_THIS_CONFIG_INSTEAD)
    parser.add_argument("--list", action="store_true", help=PRINT_ALIASES_ONE_PER_LINE)
    parser.add_argument("--long", action="store_true",
                        help=WITH_LIST_ALIAS_ADDRESS_USER)
    parser.add_argument("--check", action="store_true", help=PRINT_WHAT_SSH_REJECTS)
    parser.add_argument("--no-mouse", action="store_true", help=LEAVE_MOUSE_TO_TERMINAL)
    parser.add_argument("--version", action="version", version=SSHCFG_VERSION.format(version=VERSION))
    args = parser.parse_args(argv)
    if args.list and args.check:
        parser.error(USE_EITHER_LIST_OR_CHECK)
    if args.long and not args.list:
        parser.error(LONG_GOES_WITH_LIST)
    if args.filter and (args.list or args.check):
        parser.error(FILTER_ONLY_WORKS_WITHOUT_LIST)
    return args


def main(argv: list[str] | None = None) -> int:
    """Everything up to the interface and the cleanup after it. Returns the exit code.

    argv is without the program's name, None takes what the program was started with.
    """
    args = parse_args(argv)
    if args.config == "":  # an unset variable in a script. Don't go for the real one then
        return fail(F_NEEDS_NAME_OF_CONFIG)
    config = args.config and os.path.expanduser(args.config)  # the shell leaves -F~/x alone, and so does ssh
    path = config or os.path.join(ssh_home(), ".ssh", "config")
    if args.list:
        return list_hosts(os.path.expanduser(path), bool(config), args.long)
    if args.check:
        return check_only(os.path.expanduser(path), bool(config))
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        # ssh sessions often carry a LANG this machine doesn't have, the terminal is still UTF-8 though
        for name in ("", "C.UTF-8", "UTF-8"):  # the last is for macOS
            try:
                locale.setlocale(locale.LC_CTYPE, name)
                break
            except locale.Error:
                pass

    if not hasattr(curses.window, "get_wch"):
        return fail(THIS_PYTHONS_CURSES_HAS)
    if hasattr(sys.stdout, "reconfigure"):
        # a name the locale can't spell is no reason to die in a question
        getattr(sys.stdout, "reconfigure")(errors="replace")
    if not shutil.which("ssh"):
        return fail(SSH_NOT_FOUND)
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, _terminate)
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            settle_save(os.path.realpath(os.path.expanduser(path)))
        except (EOFError, KeyboardInterrupt):
            print()
            return 1
    if not config and bad_permissions(path):
        return fail(SSH_REJECTS_BAD_OWNER.format(path=path, path2=path))
    agreed = store = vetted = None
    checked = True
    app: App | None = None

    def ask() -> bool:
        """ask_match_exec(), if somebody's there to answer. NotChecked if not, the terminal check below says why."""
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            raise NotChecked(NEEDS_TERMINAL_3)
        return ask_match_exec()
    try:
        while True:
            # one read: scan, check and open all use this copy, whatever happens to the live file
            store = Store(path)
            try:
                problems, agreed, vetted = first_check(store, ask)
            except NoSsh as e:
                problems, agreed, vetted, checked = [], e.args[1], e.args[2], False  # every edit tries again
            except NotChecked:
                problems, agreed = [], False  # said no, or it hangs and would again on every edit
            if not problems:
                break
            fail(SSH_REJECTS_FIX.format(path=path))
            for p in problems:
                print("  " + clean(LINE_LINE_TEXT.format(line=p.line, text=p.text) if p.line else p.text), file=sys.stderr)
            lines = store.load().lines
            store.close()
            if not (sys.stdin.isatty() and sys.stdout.isatty()) or not edit_broken(path, problems[0], lines):
                return 1
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return fail(NEEDS_TERMINAL_3)
        os.environ.setdefault("ESCDELAY", "25")

        def start(scr: curses.window) -> None:
            """The interface, once curses is up."""
            nonlocal app
            app = App(scr, store, config, agreed, vetted=vetted)
            app.checked, app.no_mouse = app.checked and checked, args.no_mouse
            app.run(" ".join(args.filter))
        curses.setupterm()
        if not curses.tigetstr("cup"):  # it would take keys and show nothing
            return fail(CANT_USE_THIS_TERMINAL.format(environ=os.environ.get('TERM', '')))
        curses.wrapper(start)
    except OSError as e:
        return fail(f"{path}: {e.strerror}")
    except curses.error as e:
        return fail(CANT_USE_THIS_TERMINAL_E.format(e=e))
    except (EOFError, KeyboardInterrupt):  # before curses takes over ctrl-c
        print()
        return 1
    finally:
        if store and store.leave() or app and app.kept:
            with suppress(OSError):  # the terminal may be gone
                print(SSHCFG_KEPT_YOUR_UNSAVED_EDITS, file=sys.stderr, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
