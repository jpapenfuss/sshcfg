"""The screens for settings that several hosts share."""
from __future__ import annotations

import curses

from ..check import AT_ONCE, _judge, validate
from ..hosts import Edit, Targets, _setting, _spot, alias_error, count_hosts, few, host_matches
from ..includes import Row, name_lists
from ..model import FIELD, Block, Document, describe, is_concrete, quote_arg, split_args
from ..screen import fit, pad, tilde
from ..sharing import (
    SHARE_ASK, Changed, Common, Ledger, common_settings, compare_gets, every_name, in_plain, move_shared, moved_lines,
    patterns_error, share_key, share_places, suggest_pattern, uses_from, why_changed, write_into,
)
from ..ssh import NotChecked, no_dns
from ..text import *
from .core import ENTER, ESC, LABEL, Core, Item, Text, cut_start, wrap


class SharingPart(Core):
    """A part of App, see core.py."""

    # settings several hosts share

    def share_marked(self) -> None:
        """What r does with marked hosts. Says so if there's nothing to share."""
        rows = self.marked()
        if len(rows) < 2:
            self.message(SHARING_TAKES_AT_LEAST_TWO)
            return
        self.share_settings(tuple((r.block.index, r.label) for r in rows))

    def share_settings(self, targets: Targets) -> None:
        """Let them pick what these hosts have in common, and move it to one block for all of them.

        One undo step. Nothing happens unless every host, in other files too, ends up with exactly what it has now.
        """
        blocks = self.doc.blocks()
        mine = [blocks[i] for i in sorted({i for i, _ in targets})]
        names = list(dict.fromkeys(p for b in mine for p in b.patterns))
        odd = next((b for b in mine if any(p.startswith("!") for p in b.patterns)), None)
        if len(mine) < 2:
            self.message(ALREADY_SHARE_EVERYTHING.format(names=few(names)))
            return
        if odd:
            self.message(LEAVES_SOME_HOSTS_OUT.format(odd=_spot(odd)))
            return
        found = common_settings(mine)
        if not found:
            self.message(HAVE_NO_SETTING_IN_COMMON.format(names=few(names)))
            return
        everyone = every_name(self.main, self.sources)
        before = self.ledger()
        new, _ = self.place_shared(before, [c for c in found if not c.why], names, everyone)
        after = self.ledger(new)
        changed = compare_gets(before, after, everyone)
        for i, c in enumerate(found):
            about_what = share_key(c.lines[0]) if c.lines else c.key
            who = next((n for n, keys in changed.items() if about_what in keys), None)
            if who and not c.why:
                found[i] = c._replace(why=why_changed(before, after, who, about_what))
        same, some, stuck = SAME_ON_ALL_OF_THEM, SAME_ON_SOME_OTHERS_KEEP, CANT_BE_SHARED
        head = [stuck if c.why else some if c.keep else same for c in found]
        order = sorted(range(len(found)), key=lambda i: [same, some, stuck].index(head[i]))
        # an address is hardly ever meant to be shared, even if it's the same now
        ticked = {i for i in order if head[i] == same and found[i].key != "hostname"}
        extra = [n for n in names if n not in {a for _, a in targets}]
        sub = f"{few(names, 8)}" + (COME_ALONG_SAME_ENTRY.format(extra=few(extra), s='s' * (len(extra) == 1)) if extra else "")

        def about(i: int) -> str:
            """What the bottom of the screen says about a setting."""
            c = found[i]
            text = c.why and SO_THIS_ONE_STAYS.format(why=c.why)
            if c.keep:
                text = KEEP_DIFFERENT_ONE_AND_HOSTS.format(keep=few([_spot(b) for b in c.keep]), s='s' * (len(c.keep) == 1))
            return text + (FIELD[c.key].help if c.key in FIELD else describe(c.label))

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The screen around the settings, with the selected one explained."""
            assert item
            w = self.scr.getmaxyx()[1]
            y, height = self.frame(SHARE_SETTINGS.format(target=tilde(self.store.target)),
                                   ENTER_GO_ON_SPACE_TICK, sub, item.caption, item.help,
                                   max(len(wrap(about(i), w - 3)) for i in order))
            return y, 1, height, w - 2

        at = 0
        with self.layer():
            while True:
                items = [Item([("    " if found[i].why else f"[{'*' if i in ticked else ' '}] ", 0),
                               (pad(found[i].label, LABEL - 1) + " ", 0),
                               (found[i].value, self.dim if found[i].why else curses.A_BOLD)],
                              head[i], found[i].label, about(i)) for i in order]
                at, key = self.menu(items, paint, at)
                i = order[at]
                if key == ESC:
                    return
                if key == " " and found[i].why:
                    self.message(THIS_ONE_CANT_BE_SHARED)
                elif key == " ":
                    ticked ^= {i}
                elif key in ENTER and not ticked:
                    self.message(NOTHINGS_TICKED_SPACE_TICKS if any(not c.why for c in found) else
                                 NONE_OF_THESE_CAN_BE)
                elif key in ENTER and self.share_with(before, [found[i] for i in sorted(ticked)], names, everyone):
                    return

    def place_shared(self, before: Ledger, picks: list[Common], to: list[str] | int,
                     everyone: list[str]) -> tuple[Document, Changed]:
        """Try the places for a shared block. The first that changes nothing for anyone, or else the least bad one.

        picks and to are as for move_shared(), everyone is every_name().
        """
        blocks, best = self.doc.blocks(), None
        gone = {id(ln) for c in picks for ln in c.lines}
        last = max((b.index for b in blocks for ln in b.options if id(ln) in gone), default=len(blocks) - 1)
        for place in share_places(blocks, last) if isinstance(to, list) else [None]:
            new = move_shared(self.doc, picks, to, place)
            changed = compare_gets(before, self.ledger(new), everyone)
            if best is None or len(changed) < len(best[1]):
                best = new, changed
            if not changed:
                break
        assert best  # there's always at least one place
        return best

    def share_with(self, before: Ledger, picks: list[Common], names: list[str], everyone: list[str]) -> bool:
        """Ask how the shared block should name its hosts, prove it and do it. True if it's done.

        picks is what to share and names the hosts that have it. everyone is every_name().
        """
        options: list[tuple[str, list[str] | int, Document | None]] = []
        lists = {b.index for b in name_lists(self.doc.blocks(), self.lone_names())}
        gone = {id(ln) for c in picks for ln in c.lines}
        for b in self.doc.blocks():
            wild = any(not is_concrete(p) for p in b.patterns)
            if (b.index in lists or wild) and not any(id(ln) in gone for ln in b.options) \
                    and all(host_matches(b.patterns, n) for n in names if is_concrete(n)) and len(options) < 5:
                new, changed = self.place_shared(before, picks, b.index, everyone)
                added = len(new.lines) + len(gone) > len(self.doc.lines)
                if not changed and not (added and b.patterns == ["*"]):  # that's for hosts nobody listed, too
                    how = ADD_IT_THERE if added else HAS_SAME_ALREADY
                    options.append((f"{_spot(b)}, {how}", b.index, new))
        text = HOSTS_OWN_SETTINGS_ALWAYS_WIN
        pattern = suggest_pattern(names) if all(map(is_concrete, names)) else None
        if pattern and not any(b.patterns == [pattern] for b in self.doc.blocks()):
            others = [n for n in everyone if host_matches([pattern], n) and n not in names]
            plain = in_plain(pattern)
            if before.canonical:
                text += ISNT_OFFERED_SSH_LOOKS_UP.format(pattern=pattern)
            elif others:
                text += ISNT_OFFERED_ITS_SO_ALSO.format(pattern=pattern, plain=plain, others=few(others))
            else:
                new, changed = self.place_shared(before, picks, [pattern], everyone)
                if changed:
                    text += ISNT_OFFERED_IT_WOULD_CHANGE.format(pattern=pattern, changed=few(list(changed)))
                else:
                    text += IS_NOW_JUST_THESE_LATER.format(pattern=pattern, plain=plain, names=len(names))
                    options.append((ALSO_FOR_NEW_ONES.format(pattern=pattern), [pattern], new))
        options.append((ONLY_NAMES.format(names=few(names, 4)), names, None))
        options.append((ANOTHER_WILDCARD, [], None))
        at = 0
        while True:
            picked = self.choose(SHARE_WITH, [label for label, _, _ in options], at, WHO_GETS_THESE_SETTINGS, text)
            if picked is None:
                return False
            at = picked
            _, to, ready = options[picked]
            typed, own = "", to == []
            while True:
                if own:
                    said = self.type_patterns(SHARE_WITH, typed or pattern or "", THESE_GET_SETTINGS)
                    if said is None:
                        break
                    typed, to = " ".join(map(quote_arg, said)), said
                    missing = [n for n in names if is_concrete(n) and not host_matches(said, n)]
                    if missing:
                        self.message(THAT_LEAVES_OUT_WHICH.format(missing=few(missing)))
                        continue
                new, changed = (ready, {}) if ready else self.place_shared(before, picks, to, everyone)
                if self.share_now(before, new, changed, to, picks):
                    return True
                if not own:
                    break

    def share_now(self, before: Ledger, new: Document, changed: Changed, to: list[str] | int,
                  picks: list[Common]) -> bool:
        """The last step: refuse if someone would get something else, otherwise show the diff and apply it.

        new and changed are from place_shared(), picks and to are what it got.
        """
        after = self.ledger(new)
        if changed:
            name, keys = next(iter(changed.items()))
            more = THATS_ONE_OF_HOSTS.format(changed=len(changed)) if len(changed) > 1 else ""
            self.message(NOT_LIKE.format(why_changed=why_changed(before, after, name, keys[0]), more=more))
            return False
        where = " ".join(to) if isinstance(to, list) else _spot(self.doc.blocks()[to])
        what = few([c.label for c in picks])
        gone = {id(ln) for c in picks for ln in c.lines}
        touched = [p for b in self.doc.blocks() if any(id(ln) in gone for ln in b.options) for p in b.patterns]
        also = BUT_SSH_LOOKS_UP_FULL \
            if before.canonical and isinstance(to, list) and not all(map(is_concrete, to)) else ""
        if not self.confirm_same(SHARE_WHAT.format(what=what), new, touched, "share", also):
            return False
        if not self.apply(lambda: self.take_lines(new), next(filter(is_concrete, touched), None),
                          Edit(SHARING_WITH.format(what=what, where=where), SHARED_WITH_WHERE.format(what=what, where=where)), every=True):
            return False
        if not self.note:
            self.message(SHARED_LOOK_FOR_UNDER_SHARED.format(what=what, where=fit(where, 60)), good=True)
        return True

    def take_lines(self, new: Document) -> None:
        """Switch to a document made from ours. The lines they have in common stay the same ones, so marks do too."""
        self.doc.lines[:] = new.lines

    def confirm_same(self, title: str, new: Document, touched: list[str], yes: str, also: str = "") -> bool:
        """Show the diff to a config that sshcfg found to do the same, once ssh had a look at it too.

        touched are the hosts to ask ssh about. yes is the label for going ahead,
        also one more thing to warn about.
        """
        try:
            wrong, asked = self.ask_same(new, touched)
        except NotChecked as e:
            wrong, asked = [], 0
            why = "" if self.agreed is False else f" ({e})"
        if wrong:
            self.message(STOPPED_NOTHING_CHANGED_SSH.format(wrong=few(wrong)), bad=True)
            return False
        total = sum(1 for r in self.rows if r.alias)
        said = (THE_ONE_HOST_GETS_EXACTLY if total == 1 else ALL_GET_EXACTLY.format(hosts=count_hosts(total))) + (
            SSH_AGREES.format(more='' if asked >= len(set(touched)) else FOR_IT_WAS_ASKED_ABOUT.format(asked=asked))
            if asked else THATS_BY_SSHCFGS_OWN_COUNT.format(why=why))
        self.message(f"{said}{also and ' ' + also}", good=bool(asked) and not also)
        colors = {"+": self.good, "-": self.bad}
        lines: list[Text] = [[(ln, colors.get(ln[0], self.dim))] for ln in moved_lines(self.doc, new)]
        return self.confirm(title, lines, {"y": yes, "n": CANCEL}) == "y"

    def ask_same(self, new: Document, names: list[str]) -> tuple[list[str], int]:
        """Have ssh print its settings for these hosts, with the config as it is and with new.

        Returns the ones that differ and how many it was asked about. NotChecked if it can't say.
        """
        names = [n for n in dict.fromkeys(names) if is_concrete(n) and not alias_error(n)][:SHARE_ASK]
        if not names:
            raise NotChecked(THERES_NO_SINGLE_HOST)
        more = no_dns({ln.key for d in [self.main] + [s.doc for s in self.sources] for ln in d.lines})
        def ask(job: tuple[str, str]) -> list[str]:
            """All that ssh prints for one host with one of the two configs."""
            out: list[str] = []
            problems = _judge(*job, self.agreed, out, more)
            if problems:
                raise NotChecked(IT_REJECTS_CONFIG.format(job=job[1]))
            return out
        try:
            with self.whole() as (old, _), self.whole(new=new) as (path, _):
                for p in (old, path):  # these look for commands first
                    if validate(p, names[0], self.agreed, None, more):
                        raise NotChecked(IT_REJECTS_CONFIG.format(job=names[0]))
                from concurrent.futures import ThreadPoolExecutor  # slow to import, like in check_config
                with ThreadPoolExecutor(1 if self.agreed else AT_ONCE) as pool:
                    was, now = (list(pool.map(ask, [(p, n) for n in names])) for p in (old, path))
        except OSError as e:
            raise NotChecked(CANT_WRITE_WORKING_COPY_STRERROR.format(strerror=e.strerror)) from None
        return [n for n, a, b in zip(names, was, now) if a != b], len(names)

    def share_row(self, row: Row | None) -> None:
        """What r does without marks. On shared settings it's about those, anywhere else it starts new ones."""
        if not row or row.alias or row.block.kind != "host":
            self.new_shared()
            return
        name = _spot(row.block)
        picked = self.choose(SHARED_SETTINGS, [WHO_USES.format(name=name), NEW_SHARED_SETTINGS], 0, SHARED,
                             SEE_WHICH_HOSTS_GET_THEIR.format(name=name))
        if picked == 0:
            self.unshare(row)
        elif picked == 1:
            self.new_shared()

    def unshare(self, row: Row) -> None:
        """Show who uses a shared block, and offer to write it into those hosts instead. One undo step."""
        block, spot = row.block, _spot(row.block)
        before, everyone = self.ledger(), every_name(self.main, self.sources)
        lines = {n: used for n in everyone for used in [uses_from(before, block, n)]
                 if used or host_matches(block.patterns, n)}
        users = [n for n, used in lines.items() if used]
        spare = [n for n in lines if n not in users]
        where = self.home_of(list(lines), block)
        items = [Item([(pad(n, LABEL - 1) + " ", 0),
                       (", ".join(map(_setting, lines[n])) or NOTHING_IT_HAS_ITS_OWN, 0 if lines[n] else self.dim)],
                      "", n,
                      (GETS_PART + ", ".join(map(_setting, lines[n])) + FROM_SPOT.format(spot=spot) if lines[n] else
                       EVERYTHING_IN_HERE_IS_ALSO) + where[n])
                 for n in users + spare] or [Item(NOBODY, "", spot, NO_HOST_IN_YOUR_LIST)]
        wild = any(not is_concrete(p) for p in block.patterns)
        sub = USE_IT.format(hosts=count_hosts(len(users)), s='s' * (len(users) == 1))
        at = 0

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The screen around the hosts, with what the selected one gets."""
            assert item
            y, height = self.frame(f"{tilde(self.store.target)} > {spot}",
                                   (ENTER_WRITE_IT_INTO_THEM if users else "") + ESC_BACK, sub,
                                   item.caption, item.help, 3)
            return y, 1, height, self.scr.getmaxyx()[1] - 2

        with self.layer():
            while True:
                at, key = self.menu(items, paint, at)
                if key == ESC:
                    return
                if key not in ENTER or not users:
                    continue
                if any(ln.key == "include" for ln in block.options):
                    self.message(INCLUDES_ANOTHER_FILE.format(spot=spot))
                    continue
                lost = next((n for n in users if where[n]), None)
                if lost:
                    self.message(CANT_DO.format(where=where[lost]))
                    continue
                new = write_into(self.doc, block, self.sources, users, self.main)
                changed = compare_gets(before, self.ledger(new), everyone)
                if changed:
                    name, keys = next(iter(changed.items()))
                    self.message(CANT_DO_THAT_WITHOUT_CHANGING.format(why_changed=why_changed(before, self.ledger(new), name, keys[0])))
                    continue
                also = NAMES_THAT_ARENT if wild else ""
                title = WRITE_INTO.format(spot=spot, hosts=count_hosts(len(users)))
                if self.confirm_same(title, new, users, WRITE_AND_REMOVE, also) and self.apply(
                        lambda: self.take_lines(new), users[0], Edit(UNSHARING_SPOT.format(spot=spot), MOVED_INTO_HOSTS.format(spot=spot)), row, every=True):
                    if not self.note:
                        has = HAS if len(users) == 1 else HAVE
                        self.message(SETTINGS_OF_NOW_U_BRINGS.format(users=few(users), has=has, spot=spot), good=True)
                    return

    def home_of(self, names: list[str], shared: Block) -> dict[str, str]:
        """Why each host can't take over settings itself. Empty if it can, it needs an entry in this file."""
        # once for all of them, a wildcard can be for every host there is
        own = {p for b in self.doc.blocks() if b.index != shared.index for p in b.patterns}
        far: dict[str, Row] = {}
        for r in self.rows:
            if r.doc is not self.doc and r.alias:
                far.setdefault(r.alias, r)
        return {n: "" if n in own else
                IS_IN_AND_SETTINGS_CANT.format(n=n, file_name=self.file_name(far[n].doc)) if n in far else
                HAS_NO_ENTRY.format(n=n) for n in names}

    def new_shared(self) -> None:
        """Ask who it's for, then add an empty shared block and open its form."""
        text = ""
        said: list[str] | None = []

        def find() -> Block | None:
            """The block that's for exactly these, if it holds shared settings. With a wildcard next to a name it
            has a row for each name and none of its own."""
            lone = {r.block.index for r in self.rows if r.doc is self.doc and not r.alias}
            return next((b for b in reversed(self.doc.blocks()) if b.kind == "host" and b.patterns == said
                         and (b.index in lone or not all(map(is_concrete, said)))), None)

        while True:
            said = self.type_patterns(NEW_SHARED_SETTINGS_FOR, text,
                                      IF_HOSTS_HAVE_SETTINGS)
            if said is None:
                return
            text = " ".join(map(quote_arg, said))
            block = find()
            if block:
                self.message(IS_THERE_ALREADY_THESE.format(said=' '.join(said)))
            elif not self.apply(lambda: self.add_shared(said), None, Edit(ADDING_SHARED_SETTINGS.format(text=text), ADDED_SHARED_SETTINGS.format(text=text))):
                continue
            block = block or find()
            if not block:
                return
            self.filter = ""
            self.focus = next((r for r in self.rows if r.doc is self.doc and r.block.index == block.index), self.focus)
            self.edit_block(self.doc, block.index, None, at=3)  # not on the address
            return

    def add_shared(self, patterns: list[str]) -> None:
        """Add an empty block for these where shared settings go, behind the hosts."""
        blocks = self.doc.blocks()
        last = max((b.index for b in blocks if any(map(is_concrete, b.patterns))), default=0)
        self.take_lines(move_shared(self.doc, [], patterns, share_places(blocks, last)[0]))

    def type_patterns(self, title: str, text: str, tip: str) -> list[str] | None:
        """Ask which hosts, by name or wildcard, and list the matches while they type. None if they back out.

        text is what's filled in already, tip goes below the explanation of wildcards.
        """
        hosts = list({r.alias: r for r in self.rows if r.alias}.values())
        names, at = {r.alias or "" for r in hosts}, 0

        def paint(item: Item | None) -> tuple[int, int, int, int]:
            """The text being typed, how many hosts it covers, and what the wildcards mean."""
            w = self.scr.getmaxyx()[1]
            help: list[Text] = [ln for part in (
                IS_ANY_TEXT_ALSO_NONE,
                PUT_SPACES_BETWEEN_SEVERAL, tip) for ln in wrap(part, w - 4)]
            y, height = self.frame(title, ENTER_GO_ON_CTRL_U, "", NAMES_AND_WILDCARDS,
                                   help, len(help))
            x = self.put(1, HOSTS_PART, self.accent, 1)
            x = self.put(1, cut_start(text, w - x - 2), 0, x)
            self.caret = 1, x
            self.put(y, OF_MATCH.format(items=len(items), hosts=count_hosts(len(hosts))) if words else
                     TYPE_NAMES_OR_WILDCARD.format(hosts=count_hosts(len(hosts))), self.dim, 3)
            return y + 1, 1, height - 1, w - 2

        with self.layer():
            while True:
                words = split_args(text)
                shown = [r for r in hosts if host_matches(words, r.alias or "")] if words else hosts
                items = [Item(pad(r.label, LABEL - 1) + " " + r.hostname) for r in shown]
                at, key = self.menu(items, paint, at, typing=True)
                if key == ESC:
                    return None
                if key in ENTER:
                    error = patterns_error(words, names)
                    if not error:
                        return words
                    self.message(error)
                elif self.typed(text, key) != text:
                    text, at = self.typed(text, key), 0
