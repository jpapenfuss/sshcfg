from __future__ import annotations

import curses
import os
import signal
import time
import unittest
from unittest import mock

from helpers import Tui, load
from test_edit import EditCase

m = load()

START, END = "\x1b[200~", "\x1b[201~"


class PasteCase(EditCase):
    def pieces(self, t: Tui, *pieces: str | bytes, wait: float = 0.15) -> None:
        """Send pieces with a pause of wait seconds after each, like a slow connection."""
        for piece in pieces:
            os.write(t.fd, piece if isinstance(piece, bytes) else piece.encode())
            time.sleep(wait)
        t.pump()

    def untouched(self, t: Tui) -> None:
        """Still on the list with nothing opened or changed."""
        screen = t.redraw()
        for word in ("Delete web1", "unsaved", "u undo", "New host", "Caps Lock"):
            self.assertNotIn(word, screen)
        self.assertIn("q quit", screen)
        self.assertIn("web1", screen)


class ListPasteTests(PasteCase):
    def test_other_kinds_of_spaces(self):
        t = self.start("Host a\n")
        t.send("a", "New host")
        t.send(START + "ssh\u00a0-p\u00a02222\u2003deploy@10.0.0.5" + END, "ssh -p 2222 deploy@10.0.0.5")
        t.send("\x15")
        t.send("x\u00a0y\u3000z", "x y z")
        self.assertEqual(m.clean("\u8acb\u3000\u6c42\x07"), "\u8acb \u6c42?")

    def test_stalled_paste(self):
        t = self.start()
        self.pieces(t, START + "foo\n", "dy" + END, wait=0.8)
        self.untouched(t)

    def test_split_start_marker(self):
        t = self.start()
        for i in range(1, len(START)):
            with self.subTest(START[:i]):
                self.pieces(t, START[:i], START[i:] + "dy" + END)
                self.untouched(t)

    def test_split_end_marker(self):
        t = self.start()
        for i in range(1, len(END)):
            with self.subTest(END[:i]):
                self.pieces(t, START + "dy" + END[:i], END[i:])
                self.untouched(t)

    def test_one_byte_at_a_time(self):
        t = self.start()
        self.pieces(t, *(START + "dy" + END), wait=0.06)
        self.untouched(t)

    def test_resize(self):
        t = self.start()
        self.pieces(t, START + "foo\n")
        t.resize(30, 90)
        self.pieces(t, "dy" + END)
        # no key needed for the repaint
        t.until(lambda: "q quit" in t.lines()[-1], "not laid out for the new size")
        self.untouched(t)

    def test_resize_inside_the_start_marker(self):
        t = self.start()
        self.pieces(t, START[:3])
        t.resize(30, 90)
        self.pieces(t, START[3:] + "dy" + END)
        t.until(lambda: "q quit" in t.lines()[-1], "not laid out for the new size")
        self.untouched(t)

    def test_stop_and_continue(self):
        t = self.start()
        self.pieces(t, START + "foo\n")
        for sig in (signal.SIGSTOP, signal.SIGCONT):
            os.kill(t.pid, sig)
            time.sleep(0.1)
        self.pieces(t, "dy" + END)
        self.untouched(t)

    def test_bytes_that_are_not_text(self):
        t = self.start()
        self.pieces(t, START.encode() + b"\xff\xfe" * 100 + b"\ndy", b"dy" + END.encode())
        self.untouched(t)

    def test_pasted_ctrl_c(self):
        t = self.start()
        self.pieces(t, START + "foo\x03dy" + END)
        self.untouched(t)

    def test_ctrl_c_gets_out(self):
        t = self.start()
        self.pieces(t, START + "foo")

        def gave_up() -> bool:
            # only counts with a gap before it, which a busy machine can swallow. they'd press it again too
            t.send("\x03")
            t.pump(1)
            t.settle()
            return "The paste never finished" in t.screen()
        t.until(gave_up, "stuck in the paste")
        self.untouched(t)
        t.send("\x03")
        self.assertEqual(t.wait_exit(), 0)

    def test_hangup(self):
        t = self.start()
        self.pieces(t, START + "foo")
        os.kill(t.pid, signal.SIGTERM)
        self.assertEqual(t.wait_exit(), 128 + signal.SIGTERM)


class FieldPasteTests(PasteCase):
    def test_tab_becomes_a_space(self):
        t = self.start()
        t.send("a", "New host")
        t.send(START + "\t8080\tlocalhost:80\t\n" + END, "8080 localhost:80")

    def test_slow_paste_lands_in_the_field(self):
        t = self.start()
        t.send("a", "New host")
        self.pieces(t, START + "past", "ed\nqdy" + END, wait=0.8)
        self.assertIn("pasted", t.redraw())
        self.assertIn("New host", t.screen())
        self.assertNotIn("qdy", t.screen())

    def test_resize_keeps_the_text(self):
        t = self.start()
        t.send("a", "New host")
        self.pieces(t, START + "past")
        t.resize(30, 90)
        self.pieces(t, "\u00e9d" + END)
        t.wait_for("past\u00e9d")
        self.assertIn("New host", t.screen())

    def test_login_as_alias(self):
        t = self.start()
        for login in ("jo@host:2200", "ssh jo@host", "host:2200"):
            with self.subTest(login):
                t.send("a", "New host")
                t.send(START + login + END, login)
                t.send("\r", "Alias for")
                self.assertIn("host ", t.screen())
                t.send("\x1b", "New host")
                t.send("\x1b", "q quit")

    def test_other_bad_alias(self):
        t = self.start()
        t.send("a", "New host")
        t.send("a,b\r", "alias can't contain ','")


class EscTests(PasteCase):
    def test_esc_is_instant(self):
        t = self.start()
        took = []
        for _ in range(3):
            t.send("a", "New host")
            start = time.monotonic()
            t.send("\x1b")
            t.until(lambda: "New host" not in t.screen(), "still open")
            took.append(time.monotonic() - start)
        self.assertLess(min(took), 0.3)  # a busy machine can slow down some, a built-in wait hits them all

    def test_esc_then_a_command(self):
        t = self.start()
        t.send("/bas\t", "Filter: bas")
        t.send("\x1b")
        t.until(lambda: "Filter:" not in t.screen(), "still filtered")  # any sooner and it's Alt-A
        t.send("a", "New host")

    def test_alt_key_on_the_list(self):
        t = self.start()
        t.send("\x1bd")
        self.untouched(t)

    def test_alt_bracket_does_not_block_ctrl_c(self):
        t = self.start()
        self.pieces(t, "\x1b[")
        t.send("\x03")
        self.assertEqual(t.wait_exit(), 0)

    def test_linux_console_function_keys(self):
        # F1 to F5 there are ESC [ [ A to E, and vt100 doesn't list them. The letter is part of the code, no key of its own
        t = self.start()
        for letter in "ADE":
            with self.subTest(letter):
                t.send("\x1b[[" + letter)
                t.settle()
                self.untouched(t)


class LimitTests(unittest.TestCase):
    def app(self, *keys: str | int) -> m.App:
        """An App with a keyboard that goes quiet after keys."""
        left = list(keys)
        app = m.App.__new__(m.App)
        app.errors, app.resized = 0, False
        app.scr = mock.Mock(encoding="utf-8")
        waits = app.waits = []
        app.scr.timeout = waits.append

        def getch() -> str | int:
            if left:
                return left.pop(0)
            time.sleep(max(0, waits[-1]) / 1000)
            return -1
        app.scr.getch = getch
        return app

    def test_paste_that_never_ends(self):
        with mock.patch.object(m, "PASTE_WAIT", 0.2):
            app = self.app(*b"dy")
            self.assertEqual(app.paste(), curses.KEY_RESIZE)
        self.assertIn("never finished", app.note)
        self.assertEqual(app.waits[-1], -1)  # or no key for a while counts as a lost terminal

    def test_esc_waits_for_the_next_key_again(self):
        app = self.app()
        app.char = mock.Mock(side_effect=curses.error)
        self.assertEqual(app.escape(), m.ESC)
        self.assertEqual(app.waits[-1], -1)

    def test_code_with_a_second_bracket(self):
        for rest in (b"[A", b"[E"):
            app = self.app(*rest)
            self.assertEqual(app.code(), "")
            self.assertEqual(app.scr.getch(), -1, "the letter is still waiting, it would count as a key")

    def test_second_bracket_and_then_nothing(self):
        app = self.app(*b"[")
        start = time.monotonic()
        self.assertEqual(app.code(), "")
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(app.waits[-1], -1)

    def test_second_bracket_before_an_esc(self):
        app = self.app(*b"[\x1b")
        with mock.patch.object(curses, "ungetch") as back:
            self.assertEqual(app.code(), "")
        back.assert_called_once_with(27)

    def test_limit_is_generous(self):
        self.assertGreaterEqual(m.PASTE_WAIT, 10)


class OutsideTests(PasteCase):
    def test_paste_at_press_any_key(self):
        for _ in range(5):
            t = self.start(FAKE_DO="echo kaboom", FAKE_RC="255")
            t.send("\r", "Press any key")
            start = time.monotonic()
            for piece in ("x", "d", "y"):
                t.send(piece)
                time.sleep(0.03)
            if time.monotonic() - start < 0.12:
                break  # or we were too slow to pass for a paste
        else:
            self.skipTest("machine too busy")
        t.wait_for("q quit")
        self.assertNotIn("unsaved", t.redraw())
        self.assertNotIn("Delete", t.screen())


if __name__ == "__main__":
    unittest.main()
