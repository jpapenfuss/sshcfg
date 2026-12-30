"""Clicks and the wheel, sent as the codes a terminal sends."""
from __future__ import annotations

import os
import time
import unittest
from typing import Any

from helpers import Tui, fake_ssh, load, write
from test_edit import EditCase

m = load()
HOSTS = "".join(f"Host h{i:02}\n  HostName 10.0.0.{i}\n" for i in range(40))


class MouseCase(EditCase):
    TERM = "xterm-256color"

    def start(self, *args: Any, **env: Any) -> Tui:
        """On a terminal that has a mouse, as its description says."""
        return super().start(*args, **{"TERM": self.TERM, "NO_COLOR": "1", **env})

    def selected(self, t: Tui) -> str:
        """The row with the bar."""
        t.redraw()
        return next(" ".join(ln.split()[1:]) for ln in t.lines() if ln.lstrip(" │").startswith("> "))


    def slow(self, seconds: float = 0) -> None:
        """Make ssh -G take that long from now on."""
        write(self.home + "/slow", str(seconds))
        fake_ssh(self.bin, '''case " $* " in *" -G "*) sleep $(cat "$HOME/slow"); exec /usr/bin/ssh "$@";; esac
echo "$@" >> "$FAKE_LOG"
eval "$FAKE_DO"
''')


class HalfwayTests(MouseCase):
    """Something else happens before the second click, or before they let go."""

    def test_wheel_or_key_in_a_double_click(self):
        for between in ("65M", "j"):
            t = self.start(HOSTS)
            y, x = t.spot("h05")
            t.mouse(y, x)
            if between == "j":
                t.send("j")
            else:
                t.mouse(y, x, between)
            t.mouse(y, x)
            t.pump(0.3)
            self.assertIn("q quit", t.redraw())
            self.assertEqual(t.connects(), [])

    def test_held_button(self):
        t = self.start(HOSTS)
        y, x = t.spot("d delete")
        t.mouse(y, x, "0M")
        t.send("jjj")
        t.mouse(y, x, "0m")
        self.assertNotIn("Delete", t.redraw())

    def test_an_included_file_changes(self):
        inc = write(os.path.join(self.home, ".ssh", "inc"), "Host z1\n")
        for gap in (0.05, 0.2):
            t = self.start(f"Include {inc}\n" + HOSTS)
            t.redraw()
            time.sleep(0.3)
            y, x = t.spot("h05")
            write(inc, f"Host z1\n  Port {int(gap * 100)}\n")
            t.mouse(y, x)
            time.sleep(gap)
            t.mouse(y, x)
            t.pump(0.5)
            self.assertEqual(t.connects(), [])
            t.close()

    def test_two_clicks_while_its_busy(self):
        """Both were about the old screen."""
        self.slow()
        t = self.start("".join(f"Host h{i}\n  Port {i + 1}\n" for i in range(9)))
        t.send("d", "y delete")
        t.send("y", "s save")
        t.redraw()
        row, hint = t.spot("h5"), t.spot("e edit")
        self.slow(1)
        t.send("d", "y delete")
        t.send("y")
        time.sleep(0.3)
        t.mouse(*row)
        time.sleep(0.1)
        t.mouse(*hint)
        t.pump(1.5)
        self.assertIn("q quit", t.redraw())


class TestingTests(MouseCase):
    """The test screen paints itself again all the time while it's busy."""

    def busy(self) -> Tui:
        """The first host is done, the second one never gets there."""
        fake_ssh(self.bin, '''case " $* " in *" -G "*) exec /usr/bin/ssh "$@";; *" slow "*|*" slow") exec sleep 20;; esac
echo "$@" >> "$FAKE_LOG"
exit 255
''')
        t = self.start("Host quick\n  HostName h\nHost slow\n  HostName h\n")
        t.send("*", "marked")
        t.send("t")
        t.wait_for("1 to go. 1 doesn't work")
        return t

    def test_slow_click_on_a_hint(self):
        t = self.busy()
        y, x = t.spot("Esc stop")
        t.mouse(y, x, "0M")
        t.pump(0.7)  # at least two repaints
        t.mouse(y, x, "0m")
        t.wait_for("Stopped")

    def test_double_click_with_a_repaint_in_between(self):
        t = self.busy()
        y, x = t.spot("quick  ")
        for _ in range(8):  # on a busy machine the second one can come too late
            t.mouse(y, x)
            t.pump(0.3)  # there's always a repaint in that time
            t.mouse(y, x)
            t.pump(0.8)
            if "> Alias" in t.screen():
                return
        self.fail("never opened")


class ListTests(MouseCase):
    def test_click_selects_and_nothing_else(self):
        t = self.start(HOSTS)
        t.click("h05")
        self.assertEqual(self.selected(t), "h05 10.0.0.5")
        self.assertEqual(t.connects(), [])
        t.send("e", "> h05")

    def test_double_click_connects(self):
        t = self.start(HOSTS)
        t.click("h05", times=2)
        t.until(lambda: len(t.connects()) == 1, "never connected")
        self.assertIn("h05", t.connects()[0])

    def test_two_slow_clicks_dont(self):
        t = self.start(HOSTS)
        for _ in range(2):
            t.click("h05")
            time.sleep(0.6)
        t.redraw()
        self.assertEqual(t.connects(), [])

    def test_the_second_click_means_the_same_row_if_the_list_moved(self):
        t = self.start(HOSTS)
        y = max(n for n, ln in enumerate(t.lines()) if ln.startswith("   h"))
        name = t.lines()[y].split()[0]
        t.mouse(y, 5, "0M 0m 0M 0m")
        t.until(lambda: t.connects(), "never connected")
        self.assertIn(name, t.connects()[0])

    def test_wheel(self):
        t = self.start(HOSTS)
        t.mouse(5, 5, "65M 65M")
        self.assertEqual(self.selected(t), "h06 10.0.0.6")
        t.mouse(5, 5, "64M")
        self.assertEqual(self.selected(t), "h03 10.0.0.3")
        t.mouse(5, 5, "64M " * 5)
        self.assertEqual(self.selected(t), "h00 10.0.0.0")

    def test_hints(self):
        t = self.start("Host a\n  Port 5\n")
        t.click("? help", "Other keys close")
        t.click("Other keys close", "q quit")
        t.click("e edit", "> Alias")
        t.click("Esc back", "q quit")
        t.click("a add", "New host")
        t.click("Esc cancel", "q quit")
        t.click("q quit")
        self.assertEqual(t.wait_exit(), 0)

    def test_other_buttons_and_places_do_nothing(self):
        t = self.start(HOSTS)
        t.click("h05")
        y, x = t.spot("h08")
        for codes in ("2M 2m", "1M 1m", "32M", "35M", "4M 4m", "16M 16m", "66M", "0m", "99999M"):
            t.mouse(y, x, codes)
        t.mouse(0, 3)
        t.mouse(400, 3)
        t.mouse(y, 9999)
        self.assertEqual(self.selected(t), "h05 10.0.0.5")

    def test_broken_codes(self):
        t = self.start(HOSTS)
        for code in ("\x1b[<0;5M", "\x1b[<;;M", "\x1b[<0;0;0M", "\x1b[<0;99999999999;3M", "\x1b[<0;3;3;3M", "\x1b[<M"):
            t.send(code)
        self.assertEqual(self.selected(t), "h00 10.0.0.0")
        t.send("e", "> Alias")

    def test_the_old_way(self):
        t = self.start(HOSTS)
        y, x = t.spot("h05")
        os.write(t.fd, bytes([27, 91, 77, 32, 33 + x, 33 + y, 27, 91, 77, 35, 33 + x, 33 + y]))
        self.assertEqual(self.selected(t), "h05 10.0.0.5")

    def test_dragging_off_a_hint_takes_it_back(self):
        t = self.start("Host a\n  Port 5\n")
        y, x = t.spot("e edit")
        t.mouse(y, x, "0M")
        t.mouse(2, 40, "0m")
        self.assertIn("q quit", t.redraw())

    def test_another_button_let_go_is_not_the_left_one(self):
        t = self.start("Host a\n  Port 5\n")
        y, x = t.spot("e edit")
        for code in ("2m", "1m", "4m", "16m"):  # right, middle, left with shift or ctrl held
            with self.subTest(code):
                t.mouse(y, x, "0M")
                t.mouse(y, x, code)
                t.settle()
                self.assertIn("q quit", t.screen())
                t.send("j")  # forgets the button that's down
        t.mouse(y, x, "0M")
        t.mouse(y, x, "0m")
        t.wait_for("> Alias")


class OldListTests(ListTests):
    """The same on a terminal whose description knows no mouse."""
    TERM = "vt100"


class PopupTests(MouseCase):
    def test_only_the_top_one_counts(self):
        t = self.start("Host a\n  Port 5\nHost b\n  Port 6\nHost c\n")
        t.send("d", "y delete")
        t.mouse(4, 5)
        t.mouse(23, 2)
        self.assertIn("y delete", t.redraw())
        t.click("n cancel", "q quit")
        self.assertEqual(self.selected(t), "a")

    def test_two_quick_clicks_dont_go_through_to_what_opens(self):
        t = self.start("Host a\n  Port 5\n")
        t.click("d delete", times=2)
        t.wait_for("y delete")
        t.redraw()
        self.assertIn("y delete", t.screen())

    def test_pickers(self):
        t = self.edit("a", "Host a\n  User x\nHost gw1\nHost gw2\n")
        t.click("Jump through", times=2)
        t.wait_for("Enter select")
        t.click("gw2", times=2)
        t.wait_for("> Jump through gw2")

    def test_text_field(self):
        t = self.edit("a", "Host a\n  HostName abcdef\n")
        self.pick(t, "Address")
        t.wait_for("Enter accept")
        y, x = t.spot("abcdef")
        t.mouse(y, x + 3)
        t.send("X\r", "> Address abcXdef")
        t.send("\r", "Enter accept")
        y, x = t.spot("abcXdef")
        t.mouse(y, x + 30)
        t.send("Y\r", "> Address abcXdefY")

    def test_wheel_in_a_diff_and_the_help(self):
        t = self.start("Host a\n  Port 5\n")
        t.resize(12, 80)
        t.send("?", "1-")
        before = t.redraw()
        t.mouse(5, 5, "65M")
        self.assertNotEqual(t.redraw(), before)
        t.mouse(5, 5, "64M")
        self.assertEqual(t.redraw(), before)


class ModeTests(MouseCase):
    ON, OFF = b"\x1b[?1000h\x1b[?1006h", b"\x1b[?1006l\x1b[?1000l"

    def test_off_during_ssh_and_at_the_end(self):
        t = self.start("Host a\n  Port 5\n", FAKE_DO="echo SESSION")
        self.assertIn(self.ON, t.out)
        t.send("\r")
        t.until(lambda: t.out.count(self.ON) == 2, "not on again")
        during = t.out[:t.out.index(b"SESSION")]
        self.assertGreater(during.rfind(self.OFF), during.rfind(self.ON))
        t.wait_for("used just now")
        time.sleep(0.5)  # it ignores what comes right behind ssh
        t.send("q")
        t.wait_exit()
        self.assertGreater(t.out.rfind(self.OFF), t.out.rfind(self.ON))

    def test_nothing_left_for_ssh_to_read(self):
        t = self.start("Host a\n  Port 5\n", FAKE_DO="stty raw -echo; dd bs=100 count=1 2>/dev/null | od -c | head -3; stty sane")
        t.mouse(*t.spot("> a"), "65M 0M 0m 0M 0m 64M 64M")
        t.until(lambda: t.connects(), "never connected")
        time.sleep(0.3)
        t.send("KEY\r")
        t.until(lambda: b"K   E   Y" in t.out, "ssh never got the keys")
        self.assertNotIn(b"033   [", t.out)

    def test_clicks_still_waiting_when_ssh_starts(self):
        """The bar has a host with a jump, so ssh -G runs in between."""
        self.slow()
        t = self.start("Host a\n  ProxyJump gw\nHost gw\n  Port 5\n",
                       FAKE_DO="stty raw -echo; dd bs=100 count=1 2>/dev/null | od -c | head -3; stty sane")
        t.redraw()
        y, x = t.spot("gw")
        self.slow(1)
        t.send("\r")
        time.sleep(0.3)
        t.mouse(y, x)
        t.until(lambda: t.connects(), "never connected")
        time.sleep(0.3)
        t.send("KEY\r")
        t.until(lambda: b"K   E   Y" in t.out, "ssh never got the keys")
        self.assertNotIn(b"033   [", t.out)

    def test_during_a_paste(self):
        t = self.start("Host a\n  Port 5\n")
        t.send("a", "New host")
        t.send("\x1b[200~we\x1b[<0;5;5Mb\x1b[201~", "Enter accept")
        t.redraw()
        self.assertIn("New host", t.screen())
        t.send("\x1b", "q quit")


if __name__ == "__main__":
    unittest.main()
