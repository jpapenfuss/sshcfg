"""The form for a port forward."""
from __future__ import annotations

import curses
import os
import re
from collections import Counter

from ..check import check_value
from ..effective import system_config
from ..hosts import (
    EVERYONE, FORWARD_KEYS, _LEADS, _LISTENS, Forward, MarkedBlock, Scene, Use, _decode, _is_loopback, _yes_no,
    count_hosts, defaults_block, drop_line, find_shadow, forward_says, forward_text, forward_trouble, forward_users,
    free_port, get_values, is_open, port_number, read_forward, relevant, replace_value, set_values, spell_out,
    tidy_forward,
)
from ..includes import load_includes, ssh_home
from ..model import FIELD, _IPV6, Block, Document, is_concrete, quote_arg
from ..screen import cells, clean, fit, pad, tilde
from ..text import *
from .core import ENTER, ESC, LABEL, Core, Index, Item, Text, wrap


class ForwardsPart(Core):
    """A part of App, see core.py."""

    # port forwards

    def forward_scene(self, index: Index, alias: str | None) -> Scene:
        """Look up once what the sentences and warnings about a form's forwards need."""
        block, all_blocks = self.block(self.doc, index), self.doc.blocks()
        if isinstance(block, MarkedBlock):
            hosts = [block.others(a, b) for a, b in block.each]
            edited = {b.index for _, b in block.each}
        else:
            hosts, edited = [relevant(all_blocks, block, alias)], {block.index}

        def counts(key: str) -> set[str]:
            """What ssh takes for an option, over all the hosts. "" where nothing sets it."""
            found = {next((_decode(ln, "single").lower() for b in blocks for ln in b.options if ln.key == key), "")
                     for blocks in hosts}
            return found if key in ("user", "sessiontype") else {_yes_no(v) for v in found}

        near, uses = {b.index for blocks in hosts for b in blocks} | edited, []
        for doc in [self.main] + [s.doc for s in self.sources]:
            for b in doc.blocks() if doc is not self.doc else all_blocks:
                seen: Counter[str] = Counter()
                for line in b.options if b.kind != "match" else []:
                    if line.key in FORWARD_KEYS:
                        f = read_forward(line.key, line.value)
                        if f:
                            ours = doc is self.doc and b.index in near
                            uses.append(Use(f, line.value, line.key, seen[line.key], b, ours,
                                            ours and b.index in edited))
                        seen[line.key] += 1
        names = [p for p in block.patterns if p[:1] != "!"]  # Host web1 web2 is two hosts, and web1 web* is more
        wide = block.kind == "preamble" or (block.kind == "host" and not (len(names) == 1 and is_concrete(names[0])))
        name = alias if alias and not isinstance(index, tuple) else SERVER_2
        return Scene(name if cells(clean(name)) <= 30 else fit(name, 27) + "...", uses,
                     isinstance(block, MarkedBlock), wide or len(edited) > 1, self.gateway_anywhere(),
                     counts("exitonforwardfailure") == {"yes"}, counts("user") == {"root"},
                     "none" in counts("sessiontype"), counts("streamlocalbindunlink") == {"yes"})

    def gateway_anywhere(self) -> bool:
        """Whether GatewayPorts is on anywhere ssh looks, or may be.

        No matter for which host: aliases, Match and CanonicalizeHostname make that too easy to get wrong.
        """
        places = [(self.main, os.path.join(ssh_home(), ".ssh"))]
        system = None if self.config_arg else system_config()
        if system:
            text = f"Include {quote_arg(system)}\n".encode("utf-8", "surrogateescape")
            places.append((Document.from_bytes(text), os.path.dirname(system)))
        for doc, folder in places:
            sources, errors, notes = load_includes(doc, folder, self.read_file)
            if errors or notes or any(ln.key == "gatewayports" and _yes_no(_decode(ln, "single").lower()) != "no"
                                      for d in [doc] + [s.doc for s in sources] for ln in d.lines):
                return True
        return False

    def forward_help(self, says: str, trouble: list[str], more: str = "") -> list[Text]:
        """For the bottom of the screen: what it does, then what may go wrong, then the rest."""
        wide = max(20, self.scr.getmaxyx()[1] - 3)
        parts = [(says, curses.A_BOLD)] + [(t, self.warn) for t in trouble] + [(more, 0)]
        return [[(line, attr)] for text, attr in parts if text for line in wrap(text, wide)]

    def forward_items(self, index: Index, field: Field, alias: str | None, values: list[str]) -> list[Item]:
        """The rows of a forward list: the value as it is, and what it means."""
        scene = self.forward_scene(index, alias)
        wide = min(max((cells(clean(v)) for v in values), default=0), max(16, self.scr.getmaxyx()[1] // 3))
        items = []
        for n, value in enumerate(values):
            f = read_forward(field.key, value)
            says = forward_says(f, scene) if f else ONLY_AS_TEXT
            help = self.forward_help(says, forward_trouble(f, scene, (field.key, n))) if f else \
                SSHCFG_CANT_TAKE.format(help=field.help)
            short = re.sub(r"^localhost:", "port ", says)  # or the end, which matters more, gets cut at 80 columns
            items.append(Item(f"{pad(value, wide)}  {short}", "", f"{field.name} {value}", help))
        return items + [Item(ADD_END, "", field.name, field.help)]

    def add_forward(self, index: Index, field: Field, alias: str | None) -> bool:
        """Start from a common one, an empty form, or a value typed right here. True if it added one to this list."""
        scene = self.forward_scene(index, alias)
        kind = next(k for k, (key, _) in FORWARD_KINDS.items() if key == field.key)
        blank = Forward(kind)
        starts = [(FILL_IN_FORM, blank)]
        if kind == "socks":
            port = free_port(blank, scene)
            starts.append((SOCKS_PROXY_ON_PORT.format(port=port), blank._replace(port=port)))
        for label, port in COMMON_FORWARDS if kind != "socks" else []:
            f = blank._replace(host="localhost", to=port)
            starts.append((LABEL_PORT_PORT.format(label=pad(label, 22), port=port), f._replace(port=free_port(f, scene))))
        find, at = "", 0
        with self.layer():
            while True:
                words = find.lower().split()
                picks: list[tuple[Item, Forward | None]] = []  # None is what they typed
                for label, f in starts:
                    if all(w in label.lower() for w in words):
                        picks.append((Item(label, "", field.name, self.forward_help(
                            forward_says(spell_out(f), scene), [], ENTER_OPENS_IT_IN_FORM)
                            if f.port else SAY_WHAT_YOU_WANT), f))
                value = tidy_forward(find.strip())
                if value:
                    known = read_forward(field.key, value)
                    help = self.forward_help(forward_says(known, scene), forward_trouble(known, scene)) if known else \
                        field.help
                    # a real forward is what they mean, anything else is more likely a search
                    picks.insert(0 if known else len(picks), (Item(USE_VALUE.format(value=value), "", field.name, help), None))
                title = f"{field.label}: {find}" if find else ADD_TO.format(label=field.label)
                at, key = self.popup(title, [item for item, _ in picks],
                                     TYPE_TO_FIND_OR_ENTER, at, True,
                                     (max(44, cells(clean(value)) + 10), len(starts)), helps=True)
                if key == ESC:
                    return False
                if key in ENTER:
                    start = picks[at][1]
                    if start:
                        return self.edit_forward(index, field, alias, start)
                    if self.put_forward(index, field, alias, field.key, value):
                        return True
                elif self.typed(find, key) != find:
                    find, at = self.typed(find, key), 0

    def put_forward(self, index: Index, field: Field, alias: str | None, key: str, value: str,
                    nth: int | None = None, require: list[str] | None = None) -> bool:
        """Write a forward, as one undo step. False if it didn't happen.

        field is the list it was opened from and nth its place there, None for a new one. key is the option it goes
        in now. require is what to set Require forwards to, None leaves that alone.
        """
        block = self.block(self.doc, index)
        old, there = get_values(block, field.key), get_values(block, key)
        moves = nth is not None and key != field.key
        label = FIELD[key].label
        if isinstance(index, tuple):
            if nth is None:
                return self.set(index, key, there + [value], alias)
            if not moves:
                return self.set(index, key, [value], alias, nth)
            assert isinstance(block, MarkedBlock)
            if any(get_values(b, key) != there for _, b in block.each):
                self.message(MARKED_HOSTS_DONT_ALL_HAVE.format(label=label, label2=label))
                return False
            # the new one first, so it can still copy the old one's indent
            done = self.set_all(index, {key: there + [value], field.key: old[:nth] + old[nth + 1:]}, alias)
            if done and self.note_good:
                self.message(MOVED_IT_TO_ON_U.format(label=label, hosts=count_hosts(len(index))), good=True)
            return done

        def fresh() -> Block:
            """Every edit makes the last one stale."""
            return defaults_block(self.doc) if index is None else self.doc.blocks()[index]

        def change() -> None:
            """The new line goes in before the old one goes, so there's always one to copy the indent from."""
            error = check_value(key, value)
            if error:
                raise ValueError(f"{label} {error}")
            line = [ln for ln in fresh().options if ln.key == field.key][nth] if moves and nth is not None else None
            replace_value(self.doc, fresh(), key, len(there) if nth is None or moves else nth, value)
            if line:
                drop_line(self.doc, line)
            if require is not None:
                set_values(self.doc, fresh(), "exitonforwardfailure", require)
        done = self.apply(change, alias, self.on(label, index, alias))
        if done and not self.note and (moves or nth is None):
            f = read_forward(key, value)
            trouble = forward_trouble(f, self.forward_scene(index, alias), (key, len(there))) if f else []
            if key != field.key:
                trouble.insert(0, ITS_UNDER_NOW.format(label=label))
            self.message(" ".join(trouble), good=len(trouble) == 1 and key != field.key)
        return done

    def edit_forward(self, index: Index, field: Field, alias: str | None, start: Forward,
                     raw: str = "", nth: int | None = None) -> bool:
        """The form for one forward. raw and nth are the value it's from and its place, new ones have neither.

        Nothing is written before they accept it. True if that added one to the list it was opened from.
        """
        f, new, scene = start, nth is None, self.forward_scene(index, alias)
        spelled, spelling = start, raw  # sides that stay the same keep this spelling
        only = FIELD["exitonforwardfailure"]
        required = scene.required
        at = -1 if new else 1  # below 0 it goes to what's missing
        with self.layer(), self.unfinished():
            while True:
                key_to, direction = FORWARD_KINDS[f.kind]
                needs = {"port": f.port or f.path}
                if not f.proxy:
                    needs.update(host=f.host or f.to_path, to=f.to or f.to_path)
                missing = [part for part, value in needs.items() if not value]
                # what we'd write. A line they didn't change stays as it is
                final = f if not new and f == start else spell_out(f)
                text = "" if missing else raw if not new and f == start else \
                    forward_text(final, spelled, spelling)
                same = f == start if new else text == raw and key_to == field.key

                near, far = (HERE, THERE_WORD) if f.here else (THERE_WORD, HERE)
                rows = [("kind", DIRECTION, direction.format(scene.name),
                         WHICH_SIDE_GETS_PORT),
                        ("port", f"{SOCKET_WORD if f.path else PORT} {near}",
                         f.path or (N_0_SERVER_PICKS_FREE if f.any_port else f.port),
                         PORT_THAT_PROGRAMS_CONNECT.format(which=ON_THIS_MACHINE if f.here else ON_SERVER)
                         + (PICK_ONE_ABOVE_1023 if f.here else N_0_LETS_SERVER_PICK)
                         + ("" if f.proxy else OR_FULL_PATH_OF_SOCKET))]
                if not f.proxy:
                    side = SERVER_2 if f.here else THIS_MACHINE
                    rows.append(("host", f"{SOCKET_WORD if f.to_path else ADDRESS} {far}", f.to_path or f.host,
                                 WHERE_IT_LEADS_BY_NAME.format(side=side, side2=side)))
                    if not f.to_path:
                        rows.append(("to", PORT_FAR.format(far=far), f.to,
                                     PORT_OF_WHAT_YOU_WANT))
                if not f.path:
                    rows.append(("who", WHO_MAY_USE, forward_users(final, scene),
                                 LEAVE_IT_AT_ONE_MACHINE))
                if not scene.marked:
                    rows.append(("require", only.label, YES if required else NO,
                                 FOR_ALL_FORWARDS.format(help=only.help)))
                rows += [("text", AS_TEXT, text,
                          WHAT_GOES_BEHIND_IN_CONFIG.format(name=FIELD[key_to].name)),
                         ("done", ADD_THIS_FORWARD if new else USE_THIS_FORWARD, "",
                          ENTER_PUTS)]
                names = [row[0] for row in rows]
                if at < 0:
                    at = names.index((missing + ["done"])[0])
                labels = [row[1].lower() for row in rows if row[0] in missing]
                says = STILL_NEEDS.format(labels=', '.join(labels)) if missing else forward_says(final, scene)
                skip = None if nth is None else (field.key, nth)
                trouble = [] if missing else forward_trouble(final, scene, skip, required)
                items = [Item([(pad(label, LABEL - 1) + " ", 0),
                               (NEEDED, self.warn) if part in missing else (value, curses.A_BOLD)],
                              "", label, self.forward_help(says, trouble, help)) for part, label, value, help in rows]
                high, wide = self.scr.getmaxyx()
                title = f"{tilde(self.store.target)} > {scene.name} > {NEW_FORWARD if new else FORWARD}"
                sub = trouble[0] if trouble and high < 16 else ""  # no room for it below
                help_rows = max(len(i.help) for i in items)

                def paint(item: Item | None) -> tuple[int, int, int, int]:
                    """The screen around the form. What the forward does is at the bottom."""
                    assert item  # there are always rows
                    y, height = self.frame(title, ENTER_CHANGE_ESC_BACK, sub, item.caption, item.help, help_rows)
                    return y, 1, height, wide - 2

                self.halfway = "" if same and required == scene.required else THIS_FORWARD
                at, key = self.menu(items, paint, at, helps=True)
                if key == ESC:
                    if same and required == scene.required:
                        return False
                    actions = {} if missing else {"y": USE_IT_2}
                    actions.update(n=FORGET_IT, c=KEEP_EDITING)
                    answer = self.confirm(USE_THIS_FORWARD_2, [says], actions)
                    if answer != "y":
                        if answer == "n":
                            return False
                        continue
                    at = len(rows) - 1
                elif key not in ENTER and key != " ":
                    continue
                part, label, _, help = rows[at]
                if part == "done":
                    if missing:
                        self.message(f"{says}.")
                        at = -1
                        continue
                    if not new and same and required == scene.required:
                        return False
                    require = None
                    if required != scene.required:
                        # what it would get anyway needs no line
                        above = self.setting_from(index, only.key, alias) == ["yes"]
                        require = [] if required == above else ["yes" if required else "no"]
                    if self.put_forward(index, field, alias, key_to, text, nth, require):
                        return new and key_to == field.key
                elif part == "require":
                    block = self.block(self.doc, index)
                    line = find_shadow(self.doc, block, only.key, alias, self.near(self.doc, block, alias))
                    if line:
                        self.message(self.shadow_text(line, only.key))
                    else:
                        required = not required
                elif part == "text":
                    said = tidy_forward(self.prompt(label, text, FIELD[key_to].name, help) or "")
                    parts = read_forward(key_to, said) if said else None
                    if parts:
                        f, spelled, spelling = parts, parts, said
                        at = -1
                    elif said and self.put_forward(index, field, alias, key_to, said, nth):
                        return new and key_to == field.key  # no form for that one, ssh had its say
                else:
                    now = self.ask_forward(part, label, help, final if part == "who" else f, scene)
                    if now == final:
                        continue
                    if now.to and not (now.port or now.path):
                        now = now._replace(port=free_port(now, scene))
                    if missing and now != f:
                        at = -1
                    f = now

    def ask_forward(self, part: str, label: str, help: str, f: Forward, scene: Scene) -> Forward:
        """Ask for one row of the form, until it's a good answer. Returns f as it is if they back out.

        part is which one: kind, port, host, to or who. label and help are that row's.
        """
        if part == "kind":
            kinds = list(FORWARD_KINDS)
            picked = self.choose(label, [FORWARD_KINDS[k][1].format(scene.name) for k in kinds], kinds.index(f.kind),
                                 label, help)
            f = f if picked is None else f._replace(kind=kinds[picked])
            if f.proxy:
                f = f._replace(path="", host="", to="", to_path="")
            return f._replace(port="") if f.here and f.any_port else f
        text = {"port": f.path or f.port, "host": f.to_path or f.host or "localhost", "to": f.to, "who": ""}[part]
        if part == "who":
            single = f.bind if f.bind not in (None, *EVERYONE) and not _is_loopback(f.bind) else ""
            opened = is_open(f, scene.gateway)
            picked = self.choose(label, ([ONLY_THIS_MACHINE, ANYONE_ON_YOUR_NETWORK] if f.here else
                                         [ONLY_SERVER_ITSELF, ANYONE_ON_SERVERS_NETWORK])
                                 + [WHOEVER_CAN_REACH_SINGLE.format(single=single or ONE_OF_ITS_ADDRESSES)],
                                 2 if single else None if opened is None else int(opened), label, help)
            if picked is None:
                return f
            if picked == 0:
                return f if _is_loopback(f.bind) else f._replace(bind="localhost" if f.here else None)
            if picked == 1:
                return f if f.bind in EVERYONE else f._replace(bind="*")
            text = single or ""
        near = f.here == (part in ("port", "who"))  # is it something on this machine
        while True:
            said = self.prompt(label, text, label, help)
            if not said:
                return f
            text = said
            if part in ("port", "host") and said[0] in "/~%$" and not (part == "port" and f.proxy):
                path = os.path.expanduser(said) if near else said
                if path[0] == "~":
                    self.message(SSH_DOESNT_KNOW_HERE_USE)
                elif "/" not in path or re.search(r'[:\\"]', path):
                    self.message(THAT_PATH_WONT_WORK)
                elif part == "port":
                    return f._replace(path=path, port="", bind=None)
                else:
                    return f._replace(to_path=path, host="", to="")
                continue
            port = said
            address: str | None = None
            if part == "port":
                pair = _LISTENS.fullmatch(said)
                if pair:
                    port, address = pair[3], pair[1] if pair[1] is not None else pair[2]
            elif part != "to":
                port, address = "", said[1:-1] if said[0] == "[" and said[-1] == "]" else said
                pair = None if re.fullmatch(_IPV6, address) else _LEADS.fullmatch(said)
                if pair and part == "host":
                    port, address = pair[3], pair[1] or pair[2]
                if re.search(r"[\s/\[\]\\\"']", address) or (":" in address and not re.fullmatch(_IPV6, address)):
                    self.message(THATS_NOT_ADDRESS_ONLY_NAME)
                    continue
            number = port_number(port)
            if port and number is None:
                self.message(ISNT_PORT_USE_NUMBER.format(port=port))
            elif number == 0 and (part != "port" or f.here):
                self.message(N_0_ONLY_WORKS)
            elif part == "port":
                return f._replace(port=port, path="", bind=f.bind if address is None else address)
            elif part == "to":
                return f._replace(to=port)
            elif part == "host":
                return f._replace(host=address or "", to=port or f.to, to_path="")
            else:
                return f._replace(bind=address)
