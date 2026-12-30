"""Typing and picking values of options that have no row in the form, and the list of values of those that take several."""
from __future__ import annotations

import glob
import os
import socket
from typing import Callable, Sequence

from ..check import add_values, ssh_complaints
from ..hosts import (
    FORWARD_KEYS, WIDGETS, Missing, Widget, _cname, _domain, entries_in, get_values, means, read_forward, same_choice,
    tidy_forward, typed_values,
)
from ..model import RENAMED, Line, describe, is_concrete, quote_arg, split_args
from ..screen import cells, clean, pad, tilde
from ..ssh import NotChecked
from ..text import *
from .core import ENTER, ESC, REDO, UNDO, Core, Index, Item, Press, Text


class OptionsPart(Core):
    """A part of App, see core.py."""

    # options without a row of their own

    def _same(self, index: Index, line: Line) -> tuple[str, int]:
        """The keyword as they spelled it, and which of the block's lines for that option this is."""
        lines = [ln for ln in self.block(self.doc, index).options if ln.key == line.key]
        return line.keyword.replace('"', ""), lines.index(line)

    def edit_line(self, index: Index, line: Line, alias: str | None) -> None:
        """Rewrite the value of just this line, for options without a row of their own and repeats."""
        name, n = self._same(index, line)
        text = line.value
        while True:
            said = self.ask_value(name, text)
            if said == "":
                self.message(LEFT_AS_IT_WAS_X)
            if not said or self.set(index, name, [said], alias, n):
                return
            text = said

    def ask_value(self, name: str, text: str) -> str | None:
        """Ask for the value of an option without its own row, or a list of algorithms. text is what it has now.

        Returns what to write on the line, quotes included. The same text if they didn't change anything, however
        odd it is, and None if they back out.
        """
        key = RENAMED.get(name.lower(), name.lower())
        if key in ALGORITHMS:
            return self.ask_algorithms(name, key, text)
        if key in WIDGETS:
            return self.ask_widget(name, key, text)
        return self.prompt(name, text, name, describe(name))

    def ask_widget(self, name: str, key: str, text: str) -> str | None:
        """ask_value() for the options in WIDGETS. Falls back to plain text if the value doesn't fit the widget."""
        widget = WIDGETS[key]
        args = split_args(text)
        if key in ("bindinterface", "tag") or widget.look:
            widget = widget._replace(picks=self.found_here(key, widget) + widget.picks)
        if widget.shape == "two" and len(args) < 3:
            return self.ask_two(name, text, args, widget)
        if widget.shape == " " or widget.shape == "," and len(args) < 2:
            items = args if widget.shape == " " else [i for i in (args or [""])[0].split(",") if i]
            said = self.ask_items(name, key, items, widget)
            if said is None or said == items:
                return None if said is None else text  # empty for a new one they left empty
            return " ".join(map(quote_arg, said)) if widget.shape == " " else ",".join(said)
        if widget.shape != "rest" and len(args) > 1:
            self.message(THERES_MORE_ON_THIS_LINE)
            return self.prompt(name, text, name, describe(name))
        shown = text if widget.shape == "rest" else (args or [""])[0]
        answer = self.ask_one(name, key, shown, widget)
        if not answer:
            return answer
        return text if answer == shown else self.spelled(answer, widget)

    @staticmethod
    def spelled(value: str, widget: Widget) -> str:
        """A single value the way it goes on the line. Quotes they typed themselves around all of it are fine too."""
        if widget.shape == "rest":
            return value
        if value[0] == value[-1] and value[0] in "\"'" and len(value) > 1 and len(split_args(value)) == 1:
            return value
        return quote_arg(value)

    def found_here(self, key: str, widget: Widget) -> tuple[tuple[str, str], ...]:
        """Values worth offering because this machine or the config has them, each with what it is.

        Empty if there's nothing.
        """
        if key == "bindinterface":
            try:
                return tuple((n, LOOPBACK_ONLY_THIS_MACHINE) if n in ("lo", "lo0") else (n, "")
                             for _, n in socket.if_nameindex())
            except OSError:
                return ()
        if key == "tag":
            docs = [self.main] + [s.doc for s in self.sources]
            tags = [a for d in docs for ln in d.lines if ln.key == "tag" for a in split_args(ln.value)[:1]]
            for words in [split_args(ln.value) for d in docs for ln in d.lines if ln.key == "match"]:
                tags += [t for a, b in zip(words, words[1:]) if a.lower() == "tagged" for t in b.split(",")]
            return tuple((t, USED_IN_YOUR_CONFIG) for t in dict.fromkeys(tags) if t and is_concrete(t))
        paths = [p for pattern in widget.look for p in sorted(glob.glob(os.path.expanduser(pattern)))]
        return tuple((p if widget.path == "full" else tilde(p), "") for p in dict.fromkeys(paths))

    def pick_value(self, name: str, key: str, title: str, current: str, picks: Sequence[tuple[str, str]],
                   other: str = SOMETHING_ELSE_END) -> str | None:
        """Choose from picks, or a value they already have. Returns "" for other, None if they back out."""
        rows = list(picks)
        at = next((i for i, (v, _) in enumerate(rows) if v[-1:] not in "=:^" and same_choice(key, v, current)), None)
        if current and at is None:
            at = next((i for i, (v, _) in enumerate(rows) if v[-1:] in "=:^" and v != current
                       and current.lower().startswith(v.lower())), None)
            if at is None:
                rows.insert(0, (current, WHAT_IT_SAYS_NOW))
                at = 0
        # ssh gets asked about what depends on its version, everything else it has always known
        ask = [v for v, _ in rows if v not in ("yes", "no") and v[-1:] not in "=:^"] if len(rows) > 2 else []
        try:
            ask = [v for v in ask if v != "same"]  # ask_two() has that one, and means the first value
            bad = {v for v, said in zip(ask, ssh_complaints([f"{name} {quote_arg(v)}" for v in ask], self.store._temp))
                   if said and said != UNKNOWN}
        except (OSError, NotChecked):
            bad = set()
        labels = [v[:-1] if v[-1:] in "=:" and len(v) > 1 else v for v, _ in rows]
        wide = min(30, max(map(cells, labels), default=0))
        shown = [f"{pad(ln, wide) if cells(ln) <= wide else ln}  {NOT_IN_THIS_SSH if v in bad else why}".rstrip()
                 for ln, (v, why) in zip(labels, rows)]
        picked = self.choose(title, shown + [other] * bool(other), at, name, describe(name))
        if picked is None:
            return None
        if picked == len(rows):
            return ""
        return current if picked == at and current else rows[picked][0]

    def ask_one(self, name: str, key: str, text: str, widget: Widget, several: bool = False) -> str | None:
        """A single value, unquoted: from the picks if there are any, or typed. "" if they cleared it.

        several is as for type_value().
        """
        start = text
        while widget.picks:
            picked = self.pick_value(name, key, name, text, widget.picks)
            if picked is None:
                return None
            opens = next((v for v, _ in widget.picks if v[-1:] in "=:^" and picked.lower().startswith(v.lower())), "")
            if picked and not opens:
                return picked
            start = picked or text
            said = self.type_value(name, name, start, widget, bool(opens), several)
            if said is not None:
                return said
        return self.type_value(name, name, start, widget, several=several)

    def type_value(self, name: str, title: str, text: str, widget: Widget, begun: bool = False,
                   several: bool = False) -> str | None:
        """Type a value, with what it means below it. Asks again while it's wrong, and ssh decides what is.

        begun: text is just the start of a value they picked. several: it may be more than one, see entries_in().
        """
        def parts(text: str) -> list[str]:
            return entries_in(widget, text) if several else [text]

        def reads(text: str) -> str:
            """means(), of the last one if there are more, that's what they're typing."""
            *before, last = parts(text) or [""]
            for part in before:
                means(widget, part)
            return means(widget, last)
        first = text
        while True:
            said = self.prompt(title, text, name, describe(name), lambda t: self.live(widget, t, reads))
            if not said or said == first and not begun:
                return said  # as it was, so none of our business
            text = said
            if widget.path == "full" and text.startswith("~"):
                text = os.path.expanduser(text)
            try:
                reads(text)
                return text
            except Missing as e:
                self.message(HEADS_UP.format(e=str(e)[0].lower(), e2=str(e)[1:]))
                return text
            except ValueError as e:
                trouble = str(e)
            try:
                spelled = ("," if widget.shape == "," else " ").join(self.spelled(part, widget) for part in parts(text))
                verdict = ssh_complaints([f"{name} {spelled}"], self.store._temp)[0]
            except (OSError, NotChecked):
                verdict = SSH_COULDNT_CHECK_VALUE
            if verdict and verdict not in (UNKNOWN, SSH_COULDNT_CHECK_VALUE):
                self.message(f"{trouble}.")
                continue
            lines: list[Text] = [f"{trouble}.", THIS_SSH_DOESNT_HAVE_OPTION if verdict == UNKNOWN else
                                 verdict or SSH_WOULD_TAKE_IT_THOUGH]
            if self.confirm(USE_IT_ANYWAY, lines, {"y": USE_IT_2, "n": KEEP_EDITING}) == "y":
                return text

    def live(self, widget: Widget, text: str, reads: Callable[[str], str] | None = None) -> list[tuple[str, int]]:
        """What the text in a prompt means so far. reads says that, means() if it's None."""
        try:
            return [(reads(text) if reads else means(widget, text), self.dim)]
        except ValueError as e:
            return [(str(e), self.warn if text else self.dim)]

    def ask_two(self, name: str, text: str, args: list[str], widget: Widget) -> str | None:
        """IPQoS: one value for shells, and maybe another for the rest. None if they back out.

        text is the setting's value now, args the same taken apart.
        """
        key, now = name.lower(), (args * 2)[:2] or ["", ""]
        while True:
            first = self.pick_value(name, key, FOR_SHELLS.format(name=name), now[0], widget.picks, TYPE_BOTH)
            if first is None:
                return None
            if not first:
                said = self.prompt(name, text, name, describe(name))
                if said is not None:
                    return said
                continue
            again = ("same", FOR_EVERYTHING.format(first=first))
            second = self.pick_value(name, key, FOR_EVERYTHING_ELSE.format(name=name), now[1] if now[1] != now[0] else "same",
                                     (again, *widget.picks), "") if args else \
                self.pick_value(name, key, FOR_EVERYTHING_ELSE.format(name=name), "", (again, *widget.picks), "")
            if second is not None:
                second = first if second == "same" else second
                if [first, second] == now:
                    return text
                return first if first == second else f"{first} {second}"

    def ask_items(self, name: str, key: str, items: list[str], widget: Widget) -> list[str] | None:
        """Edit a list that sits on one line. None if they back out of the first entry."""
        items, at, had = list(items), 0, bool(items)
        alone = [v for v, _ in widget.picks if v in ("none", "any")] or ["none"] * (widget.read in (_domain, _cname))
        ask_first = not items
        with self.layer(name, describe(name)):
            while True:
                key_pressed: Press = "\r"
                if not ask_first:
                    wide = min(40, max((cells(clean(i)) for i in items), default=0))
                    notes = [self.live(widget, i) for i in items]
                    rows = [Item([(pad(i, wide) + "  ", 0)] + note) for i, note in zip(items, notes)]
                    size = wide + 6 + max((cells(n[0][0]) for n in notes), default=0), len(rows) + 1
                    at, key_pressed = self.popup(name, rows + [Item(ADD_END)], ENTER_EDIT_D_REMOVE_ESC, at,
                                                 size=size)
                if key_pressed == ESC:
                    return items
                if key_pressed in ("d", "x"):
                    if at >= len(items):
                        self.message(NOTHING_TO_REMOVE_HERE)
                    elif had and len(items) == 1:  # the line can't stay without a value
                        self.message(IS_ONLY_ENTRY_TO_UNSET.format(items=items[at], name=name))
                    else:
                        self.message(REMOVED_POP.format(pop=items.pop(at)), good=True)
                elif key_pressed in ENTER or key_pressed == " ":
                    new = at >= len(items)
                    rest = widget._replace(picks=tuple(p for p in widget.picks if p[0] not in items))
                    said = self.ask_one(name, key, "", rest, True) if new else \
                        self.type_value(name, name, items[at], widget, several=True)
                    if ask_first and not said:
                        return None if said is None else []
                    if not said:
                        if said == "" and not new:
                            self.message(IS_ONLY_ENTRY_TO_UNSET.format(items=items[at], name=name) if had and len(items) == 1 else
                                         LEFT_AS_IT_WAS_D)
                        continue
                    ask_first = False
                    entries = entries_in(widget, said)
                    if said in alone:
                        items, at = [said], 0  # ssh takes these only on their own
                    else:
                        items[at:at + 1] = entries
                        items = [i for i in items if i not in alone]
                        at = min(at + len(entries), len(items)) if new else at

    def edit_list(self, index: Index, field: Field, alias: str | None) -> None:
        """Add, change and remove the values of an option that takes several. Each one is its own undo step."""
        at, floor = 0, len(self.undos)  # only what's done in here, or u would change rows nobody can see
        ceiling = self.redos, len(self.redos)
        with self.layer(field.name, field.help):
            while True:
                values = get_values(self.block(self.doc, index), field.key)
                forwards = field.key in FORWARD_KEYS
                items = self.forward_items(index, field, alias, values) if forwards else \
                    [Item(v) for v in values] + [Item(ADD_END)]
                at, key = self.popup(field.label, items, ENTER_EDIT_D_REMOVE_U, at, helps=forwards)
                if key == ESC:
                    return
                if key in UNDO or key == REDO:
                    if key == REDO:
                        self.redo(ceiling)
                    else:
                        self.undo(floor)
                    now = get_values(self.block(self.doc, index), field.key)
                    if now != values:  # go to the entry that came back or changed
                        at = next((i for i, (a, b) in enumerate(zip(now, values)) if a != b),
                                  min(len(now), len(values)))
                elif key in ("d", "x") and at == len(values):
                    self.message(NOTHING_TO_REMOVE_HERE)
                elif key in ("d", "x"):
                    if field.repeat == "lines":
                        done = self.remove(index, field.key, at, alias)
                    else:
                        done = self.set(index, field.key, values[:at] + values[at + 1:], alias)
                    self.removed(done, values[at])
                elif forwards and (key in ENTER or key == " ") and at == len(values):
                    at += self.add_forward(index, field, alias)  # stay on Add...
                elif forwards and (key in ENTER or key == " ") and read_forward(field.key, values[at]):
                    forward = read_forward(field.key, values[at])
                    assert forward
                    self.edit_forward(index, field, alias, forward, values[at], at)
                elif key in ENTER or key == " ":
                    text = values[at] if at < len(values) else ""
                    own_line = field.repeat == "lines" and at < len(values)
                    while True:
                        said = self.prompt(field.label, text, field.name, field.help)
                        if not said:
                            if said == "" and at < len(values):
                                self.message(LEFT_AS_IT_WAS_D)
                            break
                        text = tidy_forward(said) if field.key in ("localforward", "remoteforward") else said
                        new, whole = typed_values(field.key, text), False
                        if len(new) > 1 and at < len(values):
                            new, whole = [text], True  # that was one before, so it probably still is
                        if own_line and len(new) == 1:
                            done = self.set(index, field.key, new, alias, at)
                        elif at == len(values):
                            own = [] if field.key == "userknownhostsfile" and values == ["none"] else values  # only alone
                            done = self.set(index, field.key, add_values(field.key, own, new), alias)
                        else:
                            done = self.set(index, field.key, values[:at] + new + values[at + 1:], alias)
                        if done and len(new) > 1 and not self.note:
                            self.message(ADDED_IF_THAT_WAS_MEANT.format(new=len(new)), good=True)
                        if done and whole and not self.note:
                            self.message(KEPT_AS_ONE_WITH_SPACE)
                        if done:
                            at += (at == len(values)) * len(new)  # stay on Add...
                            break
