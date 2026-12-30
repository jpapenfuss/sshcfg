"""Features meeting each other."""
import time
import unittest

from helpers import since
from test_edit import EditCase
from test_ui import CONFIG


class InterruptTests(EditCase):
    """Ctrl-C can save from anywhere, also halfway through something else."""

    def test_failed_save_from_the_list(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.send("", "ssh doesn't accept this")
        t.send("a", "ssh rejects this")
        t.send("\x1b", "q quit")
        self.pick(t, "bastion", "")
        t.send("\x03", "Unsaved changes")
        t.send("s", "Can't save: ssh rejects Port on web1")
        self.assertIn("> web1", t.redraw())
        t.send("u", "Undid: Port on web1")

    def test_failed_save_then_revert(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.send("", "ssh doesn't accept this")
        t.send("\x03", "Unsaved changes")
        t.send("s", "Can't save: ssh rejects Port on web1")
        t.send("r")
        t.send("\x1b", "s save Esc back")
        self.assertNotIn("can't save", t.redraw())

    def test_failed_save_then_accept_and_undo(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.send("", "ssh doesn't accept this")
        t.send("\x03", "Unsaved changes")
        t.send("s", "Can't save: ssh rejects Port on web1")
        t.send("a", "1 error, can't save")
        t.send("u", "Undid: Port on web1")
        self.assertNotIn("can't save", t.redraw())
        self.assertNotIn("ssh rejects this", t.redraw())


class PickerTests(EditCase):
    def test_resize_while_searching_keeps_the_place(self):
        hosts = "".join(f"Host box{n}\n  HostName 10.0.0.{n}\n\n" for n in range(9))
        t = self.edit("web1", CONFIG + "\n" + hosts)
        self.pick(t, "Jump through")
        t.send("/box", "Jump through: box")
        t.send("\x1b[B\x1b[B", "> ( ) box2")
        t.resize(30, 90)
        t.redraw()
        self.assertIn("> ( ) box2", t.redraw())


class PolishTests(EditCase):
    @since(7, 8)
    def test_undo_in_a_popup_stays_in_the_popup(self):
        t = self.edit("a", "Host a\n  Port 1\n  LocalForward 1 h:1\n")
        self.pick(t, "Port")
        self.type(t, "2")
        t.wait_for("> Port 2")
        self.pick(t, "Local forwards")
        t.wait_for("Esc done")
        t.send("u", "Nothing to undo here")
        t.send("d", "Removed 1 h:1")
        t.send("u", "Undid: Local forwards")
        t.send("\x1b", "Tab section")
        self.pick(t, "Port 2", "")

    def test_unsetting_a_repeated_option_says_so(self):
        t = self.edit("a", "Host a\n  Port 1\n  Port 2\n")
        self.pick(t, "Port", "x")
        t.wait_for("Port unset, all 2 lines. u brings it back.")

    def test_host_without_a_name(self):
        t = self.start("Host # todo\n  Port 1\n\nHost a\n")
        t.wait_for("Host without a name")
        self.assertNotIn("Match", t.redraw())

    def test_kept_filter_says_how_to_clear_it(self):
        t = self.start()
        self.assertNotIn("Esc show all", t.redraw())
        t.send("/bas\t", "Esc show all")
        t.send("\x1b")
        t.until(lambda: "Esc show all" not in t.screen(), "still filtered")

    def test_late_replies_after_ssh(self):
        # the rest of one can show up a moment after ssh is gone
        t = self.start(FAKE_DO="sleep 5.2; echo hi")  # any shorter and it waits for a key first, which takes them too
        t.send("\r")
        end = time.monotonic() + 15
        while b"hi" not in t.out and time.monotonic() < end:  # until() would read on until it's quiet
            t.pump()
        for piece in ("\x1b]l", "d", "y"):
            t.send(piece)
            t.pump(0.03)
        t.wait_for("q quit")
        t.pump(0.3)
        self.assertNotIn("unsaved", t.redraw())
        self.assertNotIn("Delete", t.screen())


if __name__ == "__main__":
    unittest.main()
