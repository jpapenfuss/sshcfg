"""The list of test results."""
from __future__ import annotations

import os
import time
from collections import Counter
from typing import Mapping, Sequence

from ..effective import system_config, with_system
from ..hosts import count_hosts
from ..includes import Row, has_match_exec, load_includes, ssh_home
from ..model import FIELD
from ..screen import cells, clean, pad, tilde
from ..testing import HANDFUL, HostTest, Tester, Verdict
from ..text import *
from .core import ENTER, ESC, LABEL, Core, Item, Press, Text


class TestingPart(Core):
    """A part of App, see core.py."""

    # testing hosts

    def test_data(self) -> tuple[bytes, dict[str, bytes], bool, str]:
        """The config to test with, unsaved edits and the system-wide one included, and Tester.load()'s edited.

        Also whether it can run commands just by being read, and the path of the system-wide config if we had to leave
        that out.
        """
        ssh_dir = os.path.join(ssh_home(), ".ssh")
        sources, _, notes = load_includes(self.main, ssh_dir, self.read_file)  # not self.sources, those can be old
        # with -F ssh skips the system-wide file
        system = None if self.config_arg else system_config()
        both = with_system(self.main, system, ssh_dir) if system else None
        return (both or self.main).to_bytes(), self.edited_files(), \
            has_match_exec(self.main, sources) or bool(notes), system if system and not both else ""

    def may_test(self, count: int, commands: bool, more: Sequence[Text] = ()) -> bool:
        """Ask before testing more than a handful, or if that runs commands. more goes below the text."""
        lines: list[Text] = []
        if count > HANDFUL:
            lines += [SSH_LOGS_IN_TO_EACH, *more]
        if commands and not self.agreed:
            lines += [""] * bool(lines) + [CONFIG_HAS_MATCH_EXEC]
        return not lines or self.confirm(TEST_HOSTS.format(hosts=count_hosts(count)), lines, {"y": TEST, "n": CANCEL}) == "y"

    def test_hosts(self, rows: list[Row]) -> None:
        """Log in to each of these and show how that went, without opening a session. Unsaved changes count."""
        named: dict[str, Row] = {}
        for r in rows:
            if r.alias:
                named.setdefault(r.alias, r)
        if not named:
            self.message(CANT_TEST_IT_ISNT_SINGLE.format(label=rows[0].label) if rows else NO_HOST_TO_TEST)
            return
        data, edited, commands, unread = self.test_data()
        if not self.may_test(len(named), commands, self.hidden_text(rows) if len(rows) > 1 else []):
            return
        try:
            tester = Tester(data, commands, bool(self.config_arg), edited)
        except OSError as e:
            self.message(CANT_TEST.format(strerror=e.strerror))
            return
        tester.tests = [HostTest(r) for r in named.values()]
        self.pulse = tester.pulse
        try:
            with self.layer():
                self.show_tests(tester, WITHOUT_SSHCFG_CANT_USE.format(unread=unread) if unread else "")
        finally:
            self.pulse = None
            tester.close()

    def show_tests(self, tester: Tester, warning: str) -> None:
        """The list of tests while they run and after. warning goes above it once they're done."""
        tests, at = tester.tests, 0
        wide = min(24, max(cells(clean(t.alias)) for t in tests))
        names = [pad(t.alias, wide) + "  " for t in tests]
        colors = {"works": self.good, "asks": self.warn, "fails": self.bad, "none": self.dim}

        def item(t: HostTest, name: str) -> Item:
            """One host: how long it took so far, and how it went."""
            v = t.verdict
            took = t.took if v else time.monotonic() - t.started if t.started else 0
            clock = f"{took:.1f} s" if v and took else f"{took:.0f} s" if t.started and not v else ""
            text, attr = (v.text, colors[v.kind]) if v else (TESTING if t.started else WAITING, self.dim)
            return Item([(name, 0), (clock.rjust(6) + "  ", self.dim), (text, attr)], "", t.alias, v.why if v else "")

        key: Press | None = None
        while True:
            items = [item(t, name) for t, name in zip(tests, names)]
            left = tester.left()
            kinds = Counter(t.verdict.kind for t in tests if t.verdict)
            counts = ", ".join(f"{kinds[k]} {text}" for k, text in (
                ("works", "work" if kinds["works"] != 1 else "works"), ("asks", WILL_ASK_YOU_SOMETHING),
                ("fails", DONT_WORK if kinds["fails"] != 1 else DOESNT_WORK_2), ("none", NOT_TESTED)) if kinds[k])
            above = TESTING_TO_GO.format(left=left, counts=counts) if left else f"{counts}. {warning}"
            if self.modified():
                above = WITH_YOUR_UNSAVED_CHANGES_ABOVE.format(above=above)

            def paint(item: Item | None) -> tuple[int, int, int, int]:
                """The screen around the list, with what the selected result means at the bottom."""
                v = tests[next((i for i, x in enumerate(items) if x is item), 0)].verdict
                enter = "" if not v else ENTER_TEST_AGAIN if v.kind == "none" else \
                    ENTER_WHAT_TO_DO if v.key == "changed" else ENTER_ITS_SETTINGS if v.kind == "fails" else ENTER_CONNECT
                footer = enter + SPACE_DETAILS_T_TEST_AGAIN * bool(v) + (ESC_STOP if left else ESC_BACK)
                y, height = self.frame(TARGET_TEST.format(target=tilde(self.store.target)), footer, above,
                                       item.caption if item else "", item.help if item else "", 3)
                return y, 1, height, self.scr.getmaxyx()[1] - 2

            at, key = self.menu(items, paint, at, same=key == "")
            t = tests[at]
            v = t.verdict
            if key == ESC:
                if not tester.left():
                    return
                tester.cancel()
                if not any(t.verdict and t.verdict.kind != "none" for t in tests):
                    self.message(STOPPED)
                    return
                self.message(STOPPED_ESC_AGAIN_GOES_BACK)
            elif (key in ENTER or key in (" ", "t")) and not v:
                self.message(ISNT_DONE_YET.format(alias=t.alias))
            elif key == " " and v:
                lines: list[Text] = [v.text[:1].upper() + v.text[1:], "", v.why]
                if v.said:
                    lines += ["", [(WHAT_SSH_SAYS_2, self.dim)], *v.said]
                self.confirm(t.alias, lines, {"c": CLOSE})
            elif v and (key == "t" or (key in ENTER and v.kind == "none")):
                data, edited, commands, _ = self.test_data()
                if (commands and tester.commands) or self.may_test(1, commands):
                    self.reload_tests(tester, data, commands, edited)
                    tester.again(t)
            elif key in ENTER and v:
                self.open_test(tester, t, v)

    def reload_tests(self, tester: Tester, data: bytes, commands: bool, edited: Mapping[str, bytes]) -> None:
        """Have the tests that are still to come use this config. The ones running start over if it's another one.

        data, commands and edited are as for Tester.load().
        """
        try:
            if data != tester.data or commands != tester.commands or edited != tester.edited:
                tester.pause()
                tester.load(data, commands, edited)
        except OSError as e:
            self.message(STILL_TESTING_OLD_VERSION_CANT.format(strerror=e.strerror))

    def open_test(self, tester: Tester, t: HostTest, v: Verdict) -> None:
        """Connect to a host that was tested, or open its form if that can't work. The other tests wait."""
        row = next((r for r in self.rows if r is t.row), None) or next(
            (r for r in self.rows if r.alias == t.alias and r.source == t.row.source), None)
        if not row:
            self.message(ISNT_IN_LIST_ANYMORE.format(alias=t.alias))
            return
        self.pulse = None
        tester.pause()
        try:
            if v.kind != "fails":
                if self.connect(row):
                    t.verdict = Verdict("none", CONNECTED_SINCE, IT_WAS_T_TESTS.format(text=v.text))
                return
            if v.key == "changed":
                self.explain_failure(row)
                return
            field = FIELD.get(v.key)
            old = self.changed
            if field and field.key not in self.hidden:
                self.changed = field.group, pad(field.label, LABEL - 1) + " "  # the form opens there
            ours, before, rows = self.changed, self.test_data()[:2], self.rows
            self.open_row(row)
            if self.changed is ours:
                self.changed = old
            data, edited = self.test_data()[:2]
            if (data, edited) != before:
                t.row = self.follow(row, rows) or t.row
                t.verdict = Verdict("none", CHANGED_SINCE, IT_WAS_T_TESTS_IT.format(text=v.text))
                self.reload_tests(tester, data, tester.commands, edited)
        finally:
            self.pulse = tester.pulse
