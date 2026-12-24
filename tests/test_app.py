"""Features meeting each other."""
import unittest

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
        t.send("\x1b", "Q quit")
        self.pick(t, "bastion", "")
        t.send("\x03", "Unsaved changes")
        t.send("s", "Can't save, ssh rejects Port on web1")
        self.assertIn("> web1", t.redraw())
        t.send("u", "Undid: Port on web1")

    def test_failed_save_then_revert(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.send("", "ssh doesn't accept this")
        t.send("\x03", "Unsaved changes")
        t.send("s", "Can't save, ssh rejects Port on web1")
        t.send("r")
        t.send("\x1b", "S save Esc back")
        self.assertNotIn("can't save", t.redraw())

    def test_failed_save_then_accept_and_undo(self):
        t = self.edit("web1")
        self.pick(t, "Port")
        self.type(t, "abc")
        t.send("", "ssh doesn't accept this")
        t.send("\x03", "Unsaved changes")
        t.send("s", "Can't save, ssh rejects Port on web1")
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


if __name__ == "__main__":
    unittest.main()
