"""Editing lists of algorithms, and Add an option."""
from __future__ import annotations

import curses
import re

from ..check import option_hint, puts_first, ssh_algorithms, ssh_complaints
from ..hosts import about_algorithm, adds_up, algorithms_used, few, host_matches, read_refusal, split_algorithms
from ..model import FIELD, RENAMED, describe, option_key, split_args
from ..screen import cells, clean, pad
from ..ssh import NotChecked
from ..text import *
from .core import ENTER, ESC, Core, Index, Item, Names, Text


class AlgorithmsPart(Core):
    """A part of App, see core.py."""

    # algorithm lists

    def algorithms(self, key: str) -> tuple[list[str], list[str]]:
        """ssh_algorithms(), but it only gets asked once."""
        if key not in self.known_algorithms:
            self.known_algorithms = {**self.known_algorithms, key: ssh_algorithms(key)}
        return self.known_algorithms[key]

    def ask_algorithms(self, name: str, key: str, text: str) -> str | None:
        """ask_value() for the options in ALGORITHMS: first what to do with ssh's list, then a checklist."""
        title = FIELD[key].label if key in FIELD else name
        known, own = self.algorithms(key)
        args = split_args(text)
        if not known or len(args) > 1:
            return self.prompt(title, text, name, describe(name))
        value = args[0] if args else ""
        sign, names = split_algorithms(value)
        ways = {"+": ADD_TO_SSHS_LIST_BEHIND, "-": TAKE_OUT_OF_SSHS_LIST,
                "^": PUT_FIRST_SSHS_LIST_COMES, "": USE_ONLY_THESE_NOT_SSHS}
        if sign != "^" and not puts_first():
            del ways["^"]
        signs = list(ways)
        at = signs.index(sign) + 1 if value else 0
        while True:
            options = [ADD_WHAT_OLD_SERVER, *ways.values(), TYPE_IT]
            picked = self.choose(title, options, at or None, name, describe(name))
            if picked is None:
                return None
            at = picked if value else 0
            said: str | None
            if picked == 0:
                said = self.for_old_server(name, key, value)
            elif picked == len(signs) + 1:
                said = self.prompt(title, value, name, describe(name))
            else:
                mode = signs[picked - 1]
                ticked = self.tick_algorithms(title, key, mode, names if value and mode == sign else [])
                said = None if ticked is None else mode + ",".join(ticked)
            if said is not None:
                return text if said == value else said
            at = signs.index(sign) + 1 if value else 0

    def tick_algorithms(self, title: str, key: str, sign: str, names: list[str]) -> list[str] | None:
        """The checklist. names are ticked and keep their order and spelling, even ones this ssh doesn't know.

        sign is what the list does to ssh's own: + adds, - takes out, ^ goes first, and without one it replaces it.
        """
        known, own = self.algorithms(key)
        offered = own if sign == "-" else [n for n in known if n not in own] if sign == "+" else \
            own + [n for n in known if n not in own]
        if sign != "-":  # what's safer comes first, otherwise in ssh's order
            offered = sorted(offered, key=lambda n: STRENGTH.index(about_algorithm(n)[0]))
        rows = list(dict.fromkeys(names + offered))
        ticked, at = list(names), 0
        if not rows:
            self.message(THIS_SSH_DOESNT_SAY_WHATS
                         if sign == "-" else SSHS_LIST_ALREADY_HAS_EVERY)
            return None
        ordered = sign in ("^", "")
        head = {"+": TITLE_ADD.format(title=title), "-": TAKE_OUT.format(title=title), "^": TITLE_FIRST.format(title=title), "": TITLE_ONLY.format(title=title)}[sign]
        with self.layer():
            while True:
                items = []
                for n in rows:
                    mark, why = about_algorithm(n)
                    wild = any(c in n for c in "*?!")
                    tail: Text = [(f"  {mark}", self.bad if mark == STRENGTH[-1] else self.warn)] if mark else ""
                    if wild:
                        hits = [k for k in (own if sign == "-" else known) if host_matches([n], k)]
                        tail = [(STANDS_FOR.format(hits=len(hits)), self.dim)]
                        why = STANDS_FOR_HITS.format(hits=', '.join(hits) or NOTHING)
                    elif n not in known:
                        tail, why = [(NOT_IN_THIS_SSH_PART, self.warn)], THIS_SSH_DOESNT_KNOW
                    elif n in own:
                        why += IN_SSHS_OWN_LIST
                    else:
                        why += NOT_IN_SSHS_OWN_LIST if own else ""
                    box = f"[{ticked.index(n) + 1 if ordered else '*'}]" if n in ticked else "[ ]"
                    order = NUMBERS_ARE_ORDER_NEW_TICK if ordered else ""
                    items.append(Item([(f"{box:<4} ", 0), (n, 0)], "", n, why.strip() + order, tail))
                size = max(cells(clean(n)) for n in rows) + 27, len(rows)
                at, pressed = self.popup(head, items, SPACE_TICK_ENTER_USE_ESC, at, size=size, helps=True)
                if pressed == ESC:
                    return None
                if pressed == " ":
                    ticked = [n for n in ticked if n != rows[at]] if rows[at] in ticked else ticked + [rows[at]]
                elif pressed in ENTER:
                    chosen = ticked if ticked or names else [rows[at]]  # just Enter means the one they're on
                    if not chosen:
                        self.message(NOTHING_IS_TICKED_TICK)
                    elif not algorithms_used(sign + ",".join(chosen), own, known) and own:
                        self.message(THAT_LEAVES_SSH_WITH_NOTHING)
                    else:
                        return chosen

    def for_old_server(self, name: str, key: str, value: str) -> str | None:
        """The easy way: add the one algorithm a server needs and leave the rest alone. Returns the new value."""
        about, (known, own) = ALGORITHMS[key], self.algorithms(key)
        used = algorithms_used(value, own, known)
        old = [(n, why) for n, why in about.old if n in known and n not in used]
        wide = max((cells(n) for n, _ in old), default=0)
        while True:
            picked = self.choose(WHAT_DOES_SERVER_NEED, [PASTE_SSHS_ERROR_MESSAGE]
                                 + [f"{pad(n, wide)}  {why}" for n, why in old], None, name,
                                 ERROR_MESSAGE_SAYS_EXACTLY + WITHOUT_IT_TRY_THESE * bool(old))
            if picked is None:
                return None
            pick = old[picked - 1][0] if picked else self.from_refusal(name, key, used)
            if not pick:
                continue
            sign, names = split_algorithms(value)
            if sign in ("-", "^") and value:
                does = TAKES_SOME_OUT if sign == "-" else PUTS_SOME_FIRST
                if self.confirm(REPLACE_WHATS_THERE, [
                        NAME_DOES_NOW_VALUE.format(name=name, does=does, value=value), SSH_CANT_DO.format(pick=pick)],
                        {"y": REPLACE_IT, "n": BACK}) == "n":
                    continue
                return f"+{pick}"
            return f"{value},{pick}" if names else f"+{pick}"

    def from_refusal(self, name: str, key: str, used: list[str]) -> str | None:
        """Ask for ssh's error and find the best algorithm both sides know. None if there's none to add."""
        about, (known, _) = ALGORITHMS[key], self.algorithms(key)
        text = ""
        while True:
            said = self.prompt(SSHS_ERROR_MESSAGE, text, name,
                               PASTE_LINE_THAT_ENDS)
            if not said:
                return None
            text = said
            what, offer = read_refusal(text)
            meant = next((k for k, a in ALGORITHMS.items() if a.what and a.what.lower() == what.lower()), key)
            if meant != key and not (key == "pubkeyacceptedalgorithms" and meant == "hostkeyalgorithms"):
                other = FIELD[meant].label if meant in FIELD else MORE[meant].name
                self.message(THAT_ERROR_IS_ABOUT.format(other=other))
                return None
            if not offer:
                self.message(THERES_NO_LIST)
                continue
            both = [n for n in offer if n in used]
            if both:
                self.message(SSH_AND_SERVER_BOTH_HAVE.format(both=both[0]))
                return None
            can = [n for n in offer if n in known]
            if not can:
                self.message(THIS_SSH_CANT_DO_ANY.format(offer=few(offer)))
                return None
            order = [n for n, _ in about.old]
            best = min(can, key=lambda n: (STRENGTH.index(about_algorithm(n)[0]),
                                           order.index(n) if n in order else len(order)))
            also = THAT_ERROR_IS_ABOUT_SO.format(label=FIELD[meant].label, best=best) if meant != key else ""
            self.message(ADDING_BEST_ONE_THAT_BOTH.format(best=best, also=also), good=True)
            return best

    def refused_options(self) -> Names:
        """Which ones this ssh doesn't have, in lowercase. Only asks the first time.

        Empty if we couldn't ask.
        """
        if self.not_here is None:
            self.not_here = set()
            try:
                said = ssh_complaints([NAME_YES.format(name=o.name) for o in MORE.values()], self.store._temp)
                self.not_here = {o.name.lower() for o, text in zip(MORE.values(), said) if text == UNKNOWN}
            except (OSError, NotChecked):
                pass  # so they get to see a few too many
        return self.not_here

    def elsewhere(self, find: str, readonly: bool) -> str:
        """What to say behind a search that finds nothing in the form. A read-only one has no Add an option."""
        want = find.lower()
        names = [] if readonly else [o.name.lower() for o in MORE.values() if want in f"{o.name} {o.help}".lower()]
        return ADD_OPTION_HAS if names and set(names) - set(self.refused_options()) else NO_MATCH

    def pick_option(self, find: str, used: Names) -> str | None:
        """Every option there is, to look through or find by what it does. None if they back out.

        find is a search to start with. used are the names to show as set, in lowercase. Returns a name as we
        spell it, or whatever they typed if we don't know it.
        """
        known = [(f.name, f.label, f.help) for f in FIELDS if f.key not in self.hidden] + \
            [(o.name, "", o.help) for o in MORE.values() if o.name.lower() not in self.refused_options()]
        known.sort(key=lambda k: k[0].lower())
        wide = min(27, max(len(name) for name, _, _ in known))  # the few longer ones are in full below
        at = 0
        with self.layer():
            while True:
                words, want = find.lower().split(), find.strip().lower()

                def rank(option: tuple[str, str, str]) -> int:
                    """How well an option fits what's typed, 0 is best. 4 means only its help mentions it."""
                    name, label, help = (x.lower() for x in option)
                    return 0 if want == name else 1 if want and name.startswith(want) else \
                        2 if all(w in name for w in words) else 3 if all(w in f"{name} {label}" for w in words) else 4
                shown = sorted((k for k in known if all(w in " ".join(k).lower() for w in words)), key=rank)
                items = [Item([(pad(name, wide) + "  ", curses.A_BOLD), (label or help.partition(". ")[0], 0)],
                              "", name, help, [(SET, self.dim)] if name.lower() in used else "")
                         for name, label, help in shown]
                if len(words) == 1 and not any(want == k[0].lower() for k in shown):
                    # a name ssh or its older versions know is what they mean, not a hit in some description
                    exact = want in {*FIELD, *MORE, *RENAMED, *GONE, "host", "match", "include"}
                    n = 0 if exact else len(shown)
                    items.insert(n, Item(USE_ANYWAY.format(find=find.strip()), "", ANOTHER_OPTION, describe(find.strip())))
                    shown.insert(n, (find.strip(), "", ""))
                head = ADD_OPTION_FIND.format(find=find) + ("" if shown else NO_MATCH)
                at, key = self.popup(head, items, TYPE_TO_FIND_BY_NAME, at,
                                     True, (self.scr.getmaxyx()[1], 12), helps=True)
                if key == ESC:
                    return None
                if key in ENTER:
                    if items:
                        return shown[at][0]
                elif self.typed(find, key) != find:
                    find, at = self.typed(find, key), 0

    def add_other(self, index: Index, alias: str | None) -> str | None:
        """Pick an option, then ask for its value. Returns the option's name if it has a row already."""
        name = ""
        while True:
            picked = self.pick_option(name, {ln.key for ln in self.block(self.doc, index).options})
            if not picked:
                return None
            name = picked
            if option_key(name) in FIELD and option_key(name) not in self.hidden:
                name = FIELD[option_key(name)].name
                self.message(HAS_ITS_OWN_ROW.format(name=name))
                return name
            if not re.fullmatch(r"[A-Za-z0-9]+", name) or name.lower() in ("host", "match", "include"):
                self.message(CANT_ADD_HERE.format(name=name))
                continue
            # they may have told ssh to put up with options it doesn't know
            lenient = any(ln.key == "ignoreunknown" for ln in self.doc.lines if ln.kind == "option")
            hint = None if lenient else option_hint(name)
            if not hint:
                break
            self.message(hint)
        key = option_key(name)
        line = next((ln for ln in self.block(self.doc, index).options if ln.key == key), None)
        if line and not adds_up(key):  # ssh would ignore a second one
            self.message(self.shadow_text(line, key))
            self.edit_line(index, line, alias)
            return None
        text = ""
        while True:
            said = self.ask_value(name, text)
            if not said:
                if said == "":
                    self.message(NEEDS_VALUE_NOTHING_ADDED.format(name=name))
                return None
            text = said
            count = sum(ln.key == key for ln in self.block(self.doc, index).options)
            if self.set(index, name, [text], alias, count) or not self.note:
                return None
