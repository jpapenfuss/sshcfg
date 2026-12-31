"""Reading keys and the mouse, drawing, menus, boxes to pick or type in, and questions."""
from __future__ import annotations

import codecs
import curses
import os
import re
import select
import sys
import time
from contextlib import contextmanager, suppress
from typing import Callable, Iterator, Sequence

from ..finding import Settings
from ..model import _WHOLE_ADDRESS
from ..screen import cells, clean, fit, pad, spaced
from ..testing import TEST_TICK
from ..text import *
from .core import (
    ARROWS, BACKSPACE, CLICK, CODES, CTRL_C, CTRL_L, CTRL_N, CTRL_P, DOUBLE_CLICK, ENTER, ESC, LABEL, MOUSE_OFF,
    MOUSE_ON, NAMED_KEYS, PASTE_WAIT, SIZE_TICK, WHEEL_DOWN, WHEEL_ROWS, WHEEL_UP, Core, Detail, Item, Layer, Paint,
    Press, Text, cut, scroll_top, wrap,
)


class WidgetsPart(Core):
    """A part of App, see core.py."""

    # widgets

    def cursor(self, how: int) -> None:
        """0 hides it, 1 shows it. Some terminals can't, never mind then."""
        try:
            curses.curs_set(how)
        except curses.error:
            pass

    def charset(self) -> str:
        """What the keyboard sends. With LC_ALL=C that's still UTF-8 nearly everywhere, and dropping what isn't ASCII
        would change names without a word."""
        return "utf-8" if codecs.lookup(self.scr.encoding).name == "ascii" else self.scr.encoding

    def char(self) -> Press:
        """get_wch(), but a byte that isn't text can't swallow the keys behind it. "" for one of those."""
        key = self.scr.getch()
        if key == -1:
            raise curses.error(NO_INPUT)
        if key > 255:
            return key
        if key < 128:
            return chr(key)
        decoder = codecs.getincrementaldecoder(self.charset())()
        try:
            text = decoder.decode(bytes([key]))
            self.scr.timeout(100)  # the rest of it comes right behind, or not at all
            while not text:
                key = self.scr.getch()
                if key == -1:
                    return ""
                if key > 255:
                    curses.ungetch(key)
                    return ""
                try:
                    text = decoder.decode(bytes([key]))
                except UnicodeDecodeError:
                    curses.ungetch(key)  # the start of something else
                    return ""
            return spaced(text)
        except UnicodeDecodeError:
            return ""
        finally:
            self.scr.timeout(-1)

    def key(self) -> Press:
        """Wait for the next key and make sense of what curses doesn't.

        A paste comes back as one string with pasting set, KEY_RESIZE means just repaint, "" is nothing we know.
        Ctrl-C ends up in quit(), so this can raise SystemExit.
        """
        try:
            tick = TEST_TICK if self.pulse else SIZE_TICK
            while True:
                if self.pulse:
                    self.due = self.pulse() or self.due
                # keys go first, or a busy pulse would never let one through
                self.scr.timeout(0 if self.due else tick)
                asked = time.monotonic()
                try:
                    key = self.char()
                    break
                except curses.error:
                    if self.due:
                        self.due = False
                        return ""
                    if time.monotonic() - asked < tick / 2000:  # too soon, so that's no timeout
                        raise
                    if self.outgrown():
                        return curses.KEY_RESIZE
                finally:
                    self.scr.timeout(-1)
        except curses.error:
            # interrupted, or the terminal is gone for good
            self.errors += 1
            if self.errors > 50:
                raise SystemExit(1)
            return curses.KEY_RESIZE
        self.errors = 0
        if key == CTRL_C:
            if self.quitting:
                return ESC
            if self.quit():
                raise SystemExit(0)
            return curses.KEY_RESIZE
        if key == ESC:
            return self.escape()
        if key == curses.KEY_MOUSE:  # a curses that knows how these start, but not what to do with the rest
            return self.code("<") if (curses.tigetstr("kmous") or b"").endswith(b"<") else self.old_click()
        if key == "[" and time.monotonic() < self.split:
            return self.code()
        if key == "O" and time.monotonic() < self.split:  # arrows come like this too. But it's also a letter they can type
            byte = self.byte(0.2)
            if byte is not None and "A" <= chr(byte) <= "Z":  # F1 or Home if it's no arrow
                return {**ARROWS, **CODES}.get(chr(byte), "")
            if byte is not None:
                curses.ungetch(byte)
        if isinstance(key, str):
            self.split = 0.0
        return key

    def drain(self) -> None:
        """Forget what was typed while something else had the terminal.

        Waits for a quiet moment. A terminal can still be answering what a server asked, and the second half of that
        would run as commands.
        """
        end = time.monotonic() + 1
        curses.flushinp()
        self.scr.timeout(100)
        while time.monotonic() < end and self.scr.getch() != -1:
            pass
        self.scr.timeout(-1)

    def escape(self) -> Press:
        """Read what's behind an Esc curses didn't recognize, or its letters would run as commands."""
        try:
            self.scr.timeout(0)
            key = self.char()
            if isinstance(key, int) or not key.isprintable():
                curses.ungetch(key if isinstance(key, int) else ord(key))
                key = ESC
        except curses.error:
            key = ESC
        finally:
            self.scr.timeout(-1)
        if key == ESC:
            # can't hold Esc back to see if a slow line cut a code in two, so remember it
            self.split = time.monotonic() + 2
            return ESC
        if key == "[":
            return self.code()
        if key in tuple("]P_^X"):
            # the terminal answering something a server asked, late. The text can be the server's too
            last = 0
            while True:
                byte = self.byte(0.5)
                if byte in (None, 7) or (last, byte) == (27, ord("\\")):
                    return ""
                last = byte
        # alt and a letter is nothing we use
        if key != "O":
            return ""
        end = self.byte(0.5)
        if end is not None and not "A" <= chr(end) <= "Z":
            curses.ungetch(end)
        return {**ARROWS, **CODES}.get(chr(end or 0), "")

    def old_click(self) -> Press:
        """The three bytes of a click from a terminal that only has the old way to say it."""
        button, x, y = (self.byte(0.5) for _ in range(3))
        if button is not None and x is not None and y is not None:
            self.noticed(button - 32, x - 33, y - 33, button & 3 == 3)
        return ""

    def noticed(self, button: int, x: int, y: int, up: bool) -> None:
        """Note down what the mouse did, if it's something we use. That's the left button and the wheel, with no key held.

        The old way doesn't say which button they let go of, it sends 3 for any.
        """
        self.moused = time.monotonic()
        what: str | int | None = {64: WHEEL_UP, 65: WHEEL_DOWN}.get(button) or ("up" if up and button in (0, 3) else "down" if button == 0 else None)
        self.event = (what, y, x) if what and self.mouse else None

    def code(self, code: str = "") -> Press:
        """The rest of an ESC [ code. Patient, since it may be the start of a paste. code is what we have of it."""
        while not code or not "@" <= code[-1] <= "~":
            byte = self.byte(PASTE_WAIT)
            if byte is None:
                return ""
            if byte < 32:  # not a code after all
                curses.ungetch(byte)
                return ""
            code += chr(byte)
        if code == "[":
            # F1 to F5 on the Linux console are ESC [ [ A to E, the letter belongs to it
            last = self.byte(0.5)
            if last is not None and last < 32:
                curses.ungetch(last)
            return ""
        click = re.fullmatch(r"<(\d{1,5});(\d{1,5});(\d{1,5})([Mm])", code)
        if click:
            self.noticed(int(click[1]), int(click[2]) - 1, int(click[3]) - 1, click[4] == "m")
            return ""
        if code == "M":
            return self.old_click()
        return self.paste() if code == "200~" else {**ARROWS, **CODES}.get(code, "")

    def byte(self, wait: float) -> int | None:
        """Next byte of a code or paste, None after wait seconds without one."""
        # not get_wch, it swallows the end marker along with broken utf-8
        end = time.monotonic() + wait
        try:
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                self.scr.timeout(int(left * 1000) + 1)
                key = self.scr.getch()
                if 0 <= key < 256:
                    self.errors = 0
                    return key
                self.resized = self.resized or key == curses.KEY_RESIZE
                if key == -1:  # timed out, a signal, or the terminal is gone
                    self.errors += 1
                    if self.errors > 50:
                        raise SystemExit(1)
        finally:
            self.scr.timeout(-1)

    def paste(self) -> Press:
        """The first line of pasted text. No field takes more, and the rest isn't commands."""
        data, end = bytearray(), b"\x1b[201~"
        while not data.endswith(end):
            start = time.monotonic()
            byte = self.byte(PASTE_WAIT)
            # a ctrl-c with nothing around it is the user, any other came with the text
            alone = byte == ord(CTRL_C) and time.monotonic() - start > 0.1
            after = self.byte(0.1) if alone else None
            if byte is None or (alone and after is None):
                self.message(PASTE_NEVER_FINISHED)
                return curses.KEY_RESIZE  # repaints and keeps the message up
            data.append(byte)
            if after is not None:
                data.append(after)
        self.pasting = True
        text = data[:-len(end)].decode(self.charset(), "ignore")
        text = re.sub(r"\\(\r\n?|\n)", " ", text)  # a command over several lines
        line = next((ln for ln in text.splitlines() if ln.strip()), "")
        return "".join(c for c in spaced(line.replace("\t", " ")).strip() if c.isprintable())

    def reports(self, on: bool) -> None:
        """Ask the terminal to mark pastes, so paste() can tell them from typing, and to send clicks. Off again before ssh
        gets it."""
        os.write(1, b"\x1b[?2004h" if on else b"\x1b[?2004l")
        wanted = on and self.wants_mouse()
        if wanted or self.mouse:
            os.write(1, MOUSE_ON if wanted else MOUSE_OFF)
        if self.mouse and not on:
            waiting = True
            with suppress(OSError, ValueError):
                waiting = bool(select.select([0], [], [], 0)[0])
            if waiting or time.monotonic() - self.moused < 1:
                # ssh would take a click for typing. There's no telling what's waiting without reading it, so all of it goes
                time.sleep(0.1)  # one more can be on its way
                curses.flushinp()
        self.mouse = wanted

    def setting(self, key: str) -> bool | str:
        """One of theirs for sshcfg itself, see Settings."""
        return self.recent.settings.get(key) if self.recent else Settings.CHOICES[key][0]

    def wants_mouse(self) -> bool:
        """Whether they want clicks to come to us."""
        return not self.no_mouse and bool(self.setting("mouse"))

    @contextmanager
    def unfinished(self) -> Iterator[None]:
        """In here a form can set halfway, to what would be lost if they quit now."""
        try:
            yield
        finally:
            self.halfway = ""

    @contextmanager
    def layer(self, caption: str = "", help: str | Sequence[Text] = "") -> Iterator[Layer]:
        """Put a layer on top for as long as the with block runs. Anything still above it goes too.

        caption and help are as for Layer.
        """
        layer = Layer(caption, help)
        self.layers.append(layer)
        try:
            yield layer
        finally:
            del self.layers[self.layers.index(layer):]

    def roomy(self) -> bool:
        """Whether the window is big enough to paint in. Layers count on that."""
        h, w = self.scr.getmaxyx()
        return h >= 10 and w >= 60

    def ask(self, typing: bool = False) -> Press | None:
        """Paint every layer and read a key. None if it wasn't one to act on.

        Only typing gets pastes, the others see "". After a resize or Ctrl-L full is set.
        """
        if self.full:
            self.scr.clear()
            self.full = False
        self.scr.erase()
        self.caret, self.event, self.doubled = None, None, False
        before, self.spots = self.spots, []
        # too small to show what a key would do, so don't let it do anything
        ok = self.roomy()
        if ok:
            for layer in list(self.layers):
                self.spots = []  # only the top one's count
                layer.paint()
        else:
            self.put(0, SMALL)
            if self.quitting:  # its question can't show
                self.put(1, SMALL_AND_UNSAVED)
        self.cursor(1 if self.caret else 0)
        if self.caret:
            self.scr.move(*self.caret)
        with suppress(OSError, ValueError):
            # until none are left, they may all be from before
            self.stale = (self.stale or self.spots != before) and bool(select.select([0], [], [], 0)[0])
        self.scr.refresh()
        self.pasting = False
        if self.outgrown():
            return None
        key = self.key()
        if self.resized:
            self.resized = False
            curses.ungetch(curses.KEY_RESIZE)
        if self.pasting and not typing:  # nowhere to put it, and it must not run as commands
            key = ""
        if self.event and key == "":
            return self.point(*self.event) if ok else None
        if key != "":
            self.let_go()
        self.full = key in (curses.KEY_RESIZE, CTRL_L)
        return key if ok and not self.full else None

    def let_go(self) -> None:
        """Forget half a double click and a button that's down. Something else happened, so it's not the same row anymore."""
        self.clicked, self.armed = (0.0, 0, 0, None), None

    def point(self, what: str | int, y: int, x: int) -> Press | None:
        """The key that something the mouse did stands for, None for nothing.

        A row in a list or a place in a text is a CLICK, with where in picked. Anything that acts waits until they let go of
        the button: that's when the terminal is done talking, and ssh may be next.
        """
        if isinstance(what, int):
            self.let_go()
            return what if self.setting("wheel") else None
        if what == "up":
            armed, self.armed = self.armed, None
            if armed and armed[1] == y and armed[2] <= x < armed[3]:
                self.doubled = self.clicked[3] is not None
                self.clicked = 0.0, 0, 0, None
                return armed[0]
            return None
        now, (last, was_y, was_x, layer) = time.monotonic(), self.clicked
        self.armed = None
        if now - last < DOUBLE_CLICK and y == was_y and abs(x - was_x) < 2:
            # the list may have scrolled under it, that's still the row they clicked. And on anything else the second one
            # would land on what the first one opened
            if layer is self.layers[-1]:
                self.armed = "\n", y, x - 1, x + 2
            return None
        self.clicked = now, y, x, None
        spot = next((s for s in self.spots if s[0] == y and s[1] <= x < s[2]), None)
        if not spot or self.stale:
            return None
        target = spot[3]
        if isinstance(target, str):
            self.armed = target, y, spot[1], spot[2]
            return None
        self.clicked = now, y, x, self.layers[-1] if target >= 0 else None
        self.picked = target, x - spot[1]
        return CLICK

    def outgrown(self) -> bool:
        """Whether the window got another size while we painted. curses only tells us with the next key then."""
        try:
            w, h = os.get_terminal_size(1)
        except OSError:
            return False
        if not w or not h or (h, w) == self.scr.getmaxyx():  # some serial lines say 0
            return False
        curses.resizeterm(h, w)
        self.full = True
        return True

    def put(self, y: int, text: Text, attr: int = 0, x: int = 0, width: int | None = None) -> int:
        """Write text at y, x, cut off at width or the edge of the screen. Returns the column after the text.

        attr goes on top of what the pieces have. Safe with any text, and off screen it does nothing.
        """
        h, w = self.scr.getmaxyx()
        end = min(w - 1, w if width is None else x + width)
        for part, own in [(text, 0)] if isinstance(text, str) else text:
            part = fit(part, end - x)
            try:
                part.encode(self.scr.encoding)
            except UnicodeEncodeError:
                part = "".join(c if c.isascii() else "?" * cells(c) for c in part)
            try:
                self.scr.addstr(y, x, part, attr | own)
            except curses.error:
                pass
            x += cells(part)
        return x

    def bar(self, y: int, item: Item, x: int, width: int, selected: bool) -> None:
        """A list row. The selected one is a solid bar, colors in it would be noise. x and width are the list's."""
        width -= 2  # scroll marks go in the last column, after a gap
        text, tail = cut(item.text, width - 2), cut(item.tail, width)
        if sum(cells(clean(t)) for t, _ in text + tail) > width - 2:
            # the value matters more than the details, but never lose that something's wrong
            tail = cut([(t, attr) for t, attr in item.tail if not isinstance(t, Detail)] if isinstance(item.tail, list) else item.tail, width)
            serious = [(t, attr) for t, attr in tail if attr in (self.bad, self.warn)]
            whole, *sizes = (sum(cells(clean(t)) for t, _ in part) for part in (cut(item.text, 9999), serious, tail))
            if whole + sizes[0] <= width - 2 < whole + sizes[1]:
                tail = serious  # then the value fits
            text = cut(item.text, width - 2 - sum(cells(t) for t, _ in tail))
        text = text + tail
        if selected:
            self.put(y, pad("> " + "".join(clean(t) for t, _ in text), width), curses.A_REVERSE, x, width)
        else:
            self.put(y, text, 0, x + 2, width - 2)
        if item.mark:
            self.put(y, item.mark, self.accent, x - 1, 1)

    def hints(self, footer: str, width: int) -> list[Text]:
        """Turns "Enter select  Esc back" into rows with the keys standing out. Two spaces go between hints."""
        def split(width: int) -> list[list[tuple[str, int]]]:
            """Lay the hints out for a width, as rows of pieces. A key and what it does stay together."""
            rows: list[list[tuple[str, int]]] = [[]]
            used = 0
            for hint in footer.split("  "):
                if used and used + len(hint) > width:
                    rows.append([])
                    used = 0
                key, _, what = hint.partition(" ")
                rows[-1] += [(key, self.accent), (f" {what}  ", self.dim)]
                used += len(hint) + 2
            return rows

        rows = split(width)
        # even lines, not one straggler. With a hint per row there's nothing left to even out
        while 1 < len(rows) < footer.count("  ") + 1 and len(split(width - 1)) == len(rows):
            width -= 1
        return list(split(width))

    def put_hints(self, y: int, line: Text, x: int, width: int | None = None) -> None:
        """Write a row from hints(), and note where a click presses which key."""
        self.put(y, line, 0, x, width)
        for (key, _), (what, _) in zip(line[::2], line[1::2]) if isinstance(line, list) else []:
            end = x + cells(key) + cells(what.rstrip())
            press = NAMED_KEYS.get(key) or (key if len(key) == 1 else chr(ord(key[5]) - 64) if re.fullmatch("Ctrl-[A-Z]", key) else "")
            if press:
                self.spots.append((y, x, end, press))
            x += cells(key) + cells(what)

    def flags(self, room: int, keep: int = 0) -> str:
        """What's up with the config, for the title row, in at most room cells. keep of those are for the title.

        A long file name gets cut for the title, down to a few letters. If it's still too much the first ones go: the last
        say whether it can be saved, and that's the one not to miss.
        """
        errors = len(self.problems)
        name = clean(os.path.basename(self.unread[0].path)) if self.unread else ""

        def said(name: str) -> list[str]:
            """Each thing to say, with name for the file we can't read."""
            return [t for t, on in (
                (NOT_CHECKED, not self.checked),
                (CHANGED_ON_DISK, self.outdated()),
                (CANT_READ_NAME.format(name=name), self.unread),
                (ERROR_CANT_SAVE.format(errors=errors, s='s' * (errors > 1)), errors),
                (UNSAVED_CHANGES, self.modified() and not errors)) if on]

        parts = said(name)
        over = cells(", ".join(parts)) - max(room - keep, 0)
        if over > 0 and cells(name) > 8:
            parts = said(fit(name, max(7, cells(name) - over - 1)) + "~")
        text = ", ".join(parts)
        while len(parts) > 1 and cells(text) > room:
            del parts[0]
            text = "~ " + ", ".join(parts)
        return text

    def frame(self, title: str, footer: str, sub: str = "", caption: str = "", help: str | Sequence[Text] = "",
              help_rows: int = 0) -> tuple[int, int]:
        """Draw the chrome around a full screen. Returns the body's first row and height.

        sub goes below the title. caption and help are for the selected item, at the bottom under any message.
        help_rows keeps that many rows for them, so the list doesn't jump when the next item has less to say.
        """
        self.scr.erase()
        h, w = self.scr.getmaxyx()
        x = self.put(0, SSHCFG, self.accent)
        # ? sits up here, so it never costs a line or falls off a full footer
        corner = len(HELP) if footer.endswith(HELP) else 0
        footer = footer[:len(footer) - corner]
        flags = self.flags(w - x - corner - 4, min(cells(clean(title)), 20) + 2)
        wide = cells(flags)
        self.put(0, cut(title, w - x - wide - corner - 6), 0, x + 2)
        self.put(0, flags, self.bad if self.problems else self.warn, max(x + 1, w - wide - corner - 2))
        if corner and self.layers[-1].paint == self.painting:
            self.put_hints(0, self.hints(HELP.strip(), w)[0], w - len(HELP))
        self.put(1, cut(sub, w - 3), self.dim, 1)

        foot = self.hints(footer, w - 3)
        if self.layers[-1].paint != self.painting:  # a popup has its own keys
            foot = [""] * len(foot)
        for i, line in enumerate(foot):
            self.put_hints(h - len(foot) + i, line, 1)

        top = next((ln for ln in reversed(self.layers) if ln.help), None)
        if top:
            caption, help = top.caption, top.help
        color = self.good if self.note_good else self.bad if self.note_bad else self.warn
        note = wrap(self.note, w - 3) if self.note else []
        most = max(4, h // 4)
        if len(note) > most:
            note[most - 1:] = [fit(note[most - 1], w - 4) + "~"]
        lines: list[tuple[Text, int]] = [(ln, color) for ln in note]
        notes = len(lines)
        lines += [(ln, 0) for ln in (wrap(help, w - 3) if isinstance(help, str) else [cut(line, w - 3) for line in help])]
        room = h - 3 - len(foot)
        # keep some list on short screens, but never drop a message
        rows = min(max(help_rows, len(lines)), max(room - 5, notes))
        if rows < 1:
            self.region = 1, room + 1
            return 2, room + 1
        if len(lines) > rows:
            gone = len(lines) - rows
            lines = lines[:rows]
            if isinstance(lines[-1][0], str) and rows > notes:
                lines[-1] = (fit(lines[-1][0], w - 7) + "...", 0)
            elif rows > notes + 1:
                lines[-1] = [(AND_GONE_MORE.format(gone=gone + 1), self.warn)], 0
        y = 2 + room - rows
        self.put(y, self.h * (w - 2), self.dim, 1)
        if caption:
            self.put(y, [(" ", 0)] + cut(caption, w - 10) + [(" ", 0)], self.dim, 3)
        for i, (line, attr) in enumerate(lines):
            self.put(y + 1 + i, line, attr, 1)
        self.region = 1, y - 1
        return 2, y - 2

    def box(self, title: str, rows: int, width: int, footer: str, near: bool = True) -> tuple[int, int, int, int]:
        """Draw an empty popup, near the row it's about if there's space.

        rows and width are what the inside wants, it can get less. near=False centers it.
        Returns the inside's first row, column, height and width.
        """
        h, w = self.scr.getmaxyx()
        width = min(w - 6, max(width, 40, len(footer), cells(clean(title)) + 2))
        foot = self.hints(footer, width)
        first, room = self.region
        room = max(room, len(foot) + 3)
        if near and self.anchor:
            # rather scroll than cover the row, unless that leaves next to nothing
            below, above = first + room - self.anchor - 1, self.anchor - first
            side = below if below >= min(above, rows + len(foot) + 2) else above
            if side - 2 - len(foot) >= min(rows, 3):
                room = side
        rows = max(1, min(rows, room - 2 - len(foot)))
        height = rows + len(foot) + 2
        if height < room:
            foot.insert(0, "")
            height += 1
        first, room = self.region
        y, x = first + max(0, room - height) // 2, (w - width - 4) // 2
        if near and self.anchor:
            x = min(LABEL + 1, w - width - 5)  # lines up with the form's values
        if self.anchor and (near or y <= self.anchor < y + height):
            if self.anchor + 1 + height <= first + room:
                y = self.anchor + 1
            elif self.anchor - height >= first:
                y = self.anchor - height
        a, b, c, d = list(self.corners)
        for i in range(y, y + height):  # half a wide character shifts the rest of the line
            under = self.scr.instr(i, 0).decode(self.scr.encoding, "replace")
            for edge in (x, x + width + 4):
                if cells(fit(under, edge)) < edge:
                    self.put(i, "  ", 0, edge - 1)
        self.put(y, a + self.h * (width + 2) + b, self.accent, x)
        self.put(y, [(" ", 0)] + cut(title, width - 2) + [(" ", 0)], self.accent, x + 2)
        self.bottom = y + height - 1
        for i in range(1, height - 1):
            self.put(y + i, self.v, self.accent, x)
            self.put(y + i, " " * (width + 2), 0, x + 1)
            self.put(y + i, self.v, self.accent, x + width + 3)
        self.put(y + height - 1, c + self.h * (width + 2) + d, self.accent, x)
        for i, line in enumerate(foot):
            self.put_hints(y + 1 + rows + i, line, x + 2, width)
        return y + 1, x + 2, rows, width

    def menu(self, items: list[Item], paint: Paint, selected: int = 0, typing: bool = False,
             helps: bool = False, same: bool = False, letters: bool = False) -> tuple[int, Press]:
        """Move around until some other key is pressed. Returns the selection and that key.

        Uses the current layer. paint(item) draws what's around the list and says where the list goes.
        KEY_RESIZE as the key means the size or the config changed, so build the items again and come back.
        typing leaves letters to the caller instead of moving with them. helps is in popup(). Without items
        the selection is 0 and paint gets None. same means the rows are where they were, so a click can be halfway done.
        letters gives the caller capitals too, for where they start a search. Elsewhere they only get a word about Caps Lock,
        all but the K of the host list, see capital().
        """
        lines: list[tuple[int | None, Item | str]] = []  # what's on screen: items with their index, section titles
        where: list[int] = []  # the line each item is on
        heads = [0]  # first item of each section
        for i, item in enumerate(items):
            if item.head and (not i or item.head != items[i - 1].head):
                lines += ([(None, "")] if lines else []) + [(None, item.head)]
                heads.append(i)
            where.append(len(lines))
            lines.append((i, item))
        page = 1

        def draw() -> None:
            """The list, scrolled as little as it takes to show the selected row and one more."""
            nonlocal page
            self.painting = layer.paint
            y, x, page, width = paint(items[selected] if items else None)
            self.anchor = 0
            top = 0
            if items:
                # bring the section title along
                first = max(0, where[selected] - (selected in heads))
                top = layer.top
                top = scroll_top(first, min(top, max(0, len(lines) - page)), page)
                peek = min(where[selected] + (page > 2), len(lines) - 1)
                top = scroll_top(where[selected], scroll_top(peek, top, page), page)
                self.anchor = y + where[selected] - top
            layer.top = top
            for row, (i, text) in enumerate(lines[top:top + page]):
                if isinstance(text, str):
                    self.put(y + row, cut(text, width - 1), self.accent, x, width)
                else:
                    self.bar(y + row, text, x, width, i == selected)
                    self.spots.append((y + row, x, x + width, i or 0))
            if top + page < len(lines):
                self.put(y + page - 1, "v", self.dim, x + width - 1)
            if top:
                self.put(y, "^", self.dim, x + width - 1)

        layer = self.layers[-1]
        layer.paint = draw
        selected = max(0, min(selected, len(items) - 1))
        if not same:
            self.let_go()  # these can be other rows than last time
        while True:
            if helps:  # the screen below shows it, and that gets painted first
                layer.caption, layer.help = (items[selected].caption, items[selected].help) if items else ("", "")
            if self.news(typing) or (len(self.layers) == 1 and self.reread()):
                return selected, curses.KEY_RESIZE
            key, self.held = self.held or self.ask(typing), None
            if key is None:
                if self.full:  # let the caller lay it out for the new size
                    return selected, curses.KEY_RESIZE
                continue
            if key != "":  # nobody pressed anything, so they may still be reading it
                self.note = ""
            # before acting on a key that was about the old version
            if key != "q" and len(self.layers) == 1 and self.news(typing):
                return selected, curses.KEY_RESIZE
            if len(self.layers) == 1 and self.reread():
                self.held = key if key != CLICK else None  # host_list() drops it if the row it was for is gone
                return selected, curses.KEY_RESIZE
            moves = {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
                     curses.KEY_HOME: -len(items), curses.KEY_END: len(items), CTRL_N: 1, CTRL_P: -1,
                     WHEEL_UP: -WHEEL_ROWS, WHEEL_DOWN: WHEEL_ROWS, CLICK: self.picked[0] - selected}
            if not typing:
                half = max(1, page // 2)
                moves.update({"k": -1, "j": 1, "\x04": half, "\x15": -half, "\x06": page, "\x02": -page,
                              "\t": next((i for i in heads if i > selected), selected) - selected,
                              curses.KEY_BTAB: next((i for i in reversed(heads) if i < selected), 0) - selected})
            if not typing and not letters and self.capital(key):
                continue
            if key not in moves:
                return selected, key
            now = time.monotonic()
            self.steps = ((self.steps[0] if now - self.steps[1] < 1 else "") + str(key) if key in ("j", "k") else "", now)
            selected = max(0, min(selected + moves[key], len(items) - 1))

    def capital(self, key: Press | None) -> bool:
        """Say something about a capital that does nothing, or Caps Lock looks like we hang. False if it's another key."""
        if not (isinstance(key, str) and key.isascii() and key.isupper()) or key == "K" and len(self.layers) == 1:
            return False
        self.message(KEYS_ARE_SMALL_LETTERS)
        return True

    def popup(self, title: str, items: list[Item], footer: str, selected: int = 0, typing: bool = False,
              size: tuple[int, int] | None = None, helps: bool = False, letters: bool = False) -> tuple[int, Press]:
        """A menu in a box, over whatever is already up. size is width and rows, if not the items' own.

        Items in pieces need a size. letters is as in menu(), and so is what it returns.

        With helps the bottom of the screen explains the selected item.
        """
        width, rows = size or (max(cells(clean(i.text)) for i in items if isinstance(i.text, str)) + 4, len(items))
        return self.menu(items, lambda _: self.box(title, rows, width, footer), selected, typing, helps, letters=letters)

    def prompt(self, title: str, initial: str = "", caption: str = "",
               help: str | Sequence[Text] = "", live: Callable[[str], Text] | None = None) -> str | None:
        """One-line editor. None if the user backs out, and "" if they accept an empty line. Strips spaces.

        live says something about the text so far, shown below it.
        """
        text, at = initial, len(initial)
        most = 1  # rows live has needed so far, so the box doesn't jump

        seen = 0  # the first character on screen

        def draw() -> None:
            """The box, with text scrolled sideways so the caret is always in it."""
            nonlocal most, seen
            room = self.scr.getmaxyx()[1] - LABEL - 6  # so it lines up with the values
            says = live(text.strip()) if live else ""
            parts = [(says, 0)] if isinstance(says, str) else says
            told: list[Text] = [says]
            if sum(cells(clean(t)) for t, _ in parts) > min(80, room):
                told = [[(ln, parts[0][1])] for ln in wrap("".join(t for t, _ in parts), min(80, room))]
            most = max(most, len(told))
            y, x, rows, width = self.box(title, 1 + most if live else 1, min(80, room),
                                         ENTER_ACCEPT_CTRL_U_CLEAR)
            start = at
            while start and cells(clean(text[start - 1:at])) < width:
                start -= 1
            shown = fit(text[start:], width)
            self.put(y, shown + " " * (width - cells(shown)), curses.A_UNDERLINE, x, width)
            self.caret = y, x + cells(clean(text[start:at]))
            self.spots.append((y, x, x + width, -1))
            seen = start
            if live:
                for i, line in enumerate(told[:rows - 1]):
                    self.put(y + 1 + i, line, 0, x, width)

        with self.layer(caption, help) as layer:
            layer.paint = draw
            while True:
                key = self.ask(typing=True)
                if key is None:
                    continue
                if key in ENTER or key == ESC:
                    self.note = ""
                    return None if key == ESC else text.strip()
                if key in BACKSPACE:
                    if at:
                        text, at = text[:at - 1] + text[at:], at - 1
                elif key == curses.KEY_DC:
                    text = text[:at] + text[at + 1:]
                elif key == "\x15":
                    text, at = "", 0
                elif key == "\x17":
                    start = len(re.sub(r"\S*\s*$", "", text[:at]))
                    text, at = text[:start] + text[at:], start
                elif key == "\x0b":
                    text = text[:at]
                elif key == curses.KEY_LEFT:
                    at = max(0, at - 1)
                elif key == curses.KEY_RIGHT:
                    at = min(len(text), at + 1)
                elif key in (curses.KEY_HOME, "\x01"):
                    at = 0
                elif key in (curses.KEY_END, "\x05"):
                    at = len(text)
                elif key == CLICK:
                    at = next((n for n in range(seen, len(text)) if cells(clean(text[seen:n + 1])) > self.picked[1]), len(text))
                elif isinstance(key, str) and key.isprintable():
                    text, at = text[:at] + key + text[at:], at + len(key)

    def choose(self, title: str, options: list[str], current: int | None = None, caption: str = "",
               help: str = "", free: list[str] | None = None) -> int | None:
        """Pick one of the options, returns its index or None if they back out. / searches, and so does just typing.

        current is the one that counts now, it gets the dot. An option ending in ... leads to another question.
        With free they can also type something that isn't there: it goes in that list, and the index is one too high.
        """
        # the ... rows open something, they aren't values
        items = [Item(("    " if o.endswith("...") else "(*) " if i == current else "( ) ") + o)
                 for i, o in enumerate(options)]
        size = max(cells(clean(i.text)) for i in items if isinstance(i.text, str)) + 4, len(items)
        at, find, typing = current or 0, "", False
        was = at  # before the search
        lead = ""  # a j or k that starts find, or it only moved
        meant = ""  # find before we took that letter out
        typed_at = 0.0

        def starts(option: str, text: str) -> bool:
            """Whether text looks like the start of that option. An address has to match from its beginning, or
            10.0.0.1 would mean the host at 10.0.0.10."""
            name = option.partition("  ")[0]
            if _WHOLE_ADDRESS.fullmatch(text):
                return name.lower() == text.lower()
            return name.lower().startswith(text.lower()) or not re.search("[.:@,]", text) and bool(
                re.search(r"(?<![^\W_])" + re.escape(text), name, re.I))

        def having(text: str) -> list[int]:
            """The options with all the words in it."""
            words = text.lower().split()
            return [i for i, o in enumerate(options) if all(w in o.lower() for w in words)]

        with self.layer(caption, help):
            while True:
                shown = having(find)
                rest = find[len(lead):] if lead and find.startswith(lead) else ""
                if rest and not shown and having(rest):  # so it did only move
                    shown = having(rest)
                    if free is None:  # with free it can still be the start of something new
                        meant, find, lead = find, rest, ""
                own = free is not None and typing and bool(find.strip()) and find.strip() not in options
                footer = ENTER_SELECT_ESC_SHOW if typing else \
                    ENTER_SELECT + (FIND if len(items) > 8 else "") + ESC_CANCEL
                head = f"{title}: {find}{'' if shown or own else NO_MATCH}" if typing else title
                mine = [Item(USE_FIND.format(find=find.strip()))] * own
                # what they typed comes first, unless it's the start of a word in one
                first = own and not any(starts(options[i], find.strip()) for i in shown)
                rows = mine * first + [items[i] for i in shown] + mine * (not first)
                before, self.steps = at, ("", 0.0)
                at, key = self.popup(head, rows, footer, at, typing, size, letters=True)
                if key in ENTER and meant and shown and time.monotonic() - typed_at < 1:
                    # typed blind, and it may be a name that isn't there
                    self.message(NOTHING_HERE_HAS.format(meant=meant, find=find))
                    meant = ""
                    continue
                if key in ENTER or (key == " " and not typing):
                    if own and free is not None and at == (0 if first else len(shown)):
                        free.append(find.strip())
                        return len(options)
                    if shown:
                        return shown[at - first]
                elif key == ESC:
                    if not typing:
                        return None
                    at, find, typing = shown[max(0, min(at - first, len(shown) - 1))] if find and shown else was, "", False
                elif typing:
                    if self.typed(find, key) != find:  # a resize ends up here too
                        find, at, typed_at = self.typed(find, key), 0, time.monotonic()
                        meant = self.typed(meant, key) if meant else ""
                elif key == "/":
                    was, at, typing, lead = at, 0, True, ""
                elif isinstance(key, str) and self.typed("", key):  # they expect it to find that
                    was, at, find, typing, lead, meant = at, 0, self.typed("", key), True, "", ""
                    # a j or k right before it was meant as the first letter, and moved instead
                    first_ones, when = self.steps
                    if 0 < len(first_ones) < 3 and time.monotonic() - when < 1 or len(first_ones) == 1 and any(
                            starts(o, first_ones + find) for o in options):
                        was, lead, find, typed_at = before, first_ones, first_ones + find, time.monotonic()

    @staticmethod
    def typed(text: str, key: Press) -> str:
        """Search text after a key. The same text if the key doesn't edit it."""
        if key in BACKSPACE:
            return text[:-1]
        if key == "\x15":
            return ""
        if key == "\x17":
            return re.sub(r"\S*\s*$", "", text)
        return text + key if isinstance(key, str) and key.isprintable() else text

    def confirm(self, title: str, lines: list[Text], actions: dict[str, str]) -> str:
        """Wait for one of the action keys and return it. Esc means the last one, so make that the harmless one.

        actions is key to what it does. Of a line in pieces only the first one shows.
        """
        footer = "  ".join(f"{key} {what}" for key, what in actions.items())
        top: int | None = None  # not known before the first draw
        page = 1
        laid: tuple[int, int, list[tuple[str, int]]] | None = None  # the rows, and the widths they're for

        def folded(width: int) -> Iterator[tuple[str, int]]:
            """The lines wrapped to width, each part with its attribute."""
            for line in lines:
                text, attr = (line, 0) if isinstance(line, str) else line[0]
                yield from ((part, attr) for part in wrap(text, width))

        def draw() -> None:
            """The box and the part of the text that fits, with a count if there's more."""
            nonlocal top, page, laid
            w = self.scr.getmaxyx()[1] - 6
            if not laid or laid[0] != w:  # wrapping a long diff takes a while, and this runs for every key
                rows = list(folded(w))
                wide = min(w, max([40, len(footer)] + [cells(part) for part, _ in rows]))
                laid = w, wide, rows if wide == w else list(folded(wide))
            _, wide, rows = laid
            if len(rows) + 4 > self.region[1]:  # rather cover what's below than show it three lines at a time
                self.region, self.anchor = (1, self.scr.getmaxyx()[0] - 1), 0
            y, x, page, width = self.box(title, len(rows), wide, footer, near=False)
            if top is None:  # open on the first change, if it's a diff
                top = next((i for i, (_, attr) in enumerate(rows) if attr in (self.good, self.bad)), 0) - 1
            top = max(0, min(top, len(rows) - page))
            for i, (part, attr) in enumerate(rows[top:top + page]):
                self.put(y + i, part, attr, x, width)
            if len(rows) > page:
                text = TOP_TOP2_OF_ROWS.format(top=top + 1, top2=top + page, rows=len(rows))
                self.put(self.bottom, text, self.dim, x + width - len(text))

        with self.layer() as layer:
            layer.paint = draw
            while True:
                key = self.ask()
                if key == ESC:
                    key = list(actions)[-1]
                if isinstance(key, str) and key in actions:
                    self.note = ""
                    return key
                self.capital(key)
                half = max(1, page // 2)
                top = (top or 0) + {curses.KEY_UP: -1, curses.KEY_DOWN: 1, curses.KEY_PPAGE: -page, curses.KEY_NPAGE: page,
                                    curses.KEY_HOME: -sys.maxsize, curses.KEY_END: sys.maxsize,
                                    WHEEL_UP: -WHEEL_ROWS, WHEEL_DOWN: WHEEL_ROWS,
                                    "k": -1, "j": 1, "\x04": half, "\x15": -half, "\x06": page, "\x02": -page}.get(key, 0)
