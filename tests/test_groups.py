"""Groups and deleting, next to blocks that several hosts share by name."""
from __future__ import annotations

import os
import time
import unittest

from helpers import doc, load, write
from test_edit import EditCase

m = load()

SHARED = """\
Host web www
  HostName 1

Host db
  HostName 2

Host c
  HostName 3

Host web www db
  User deploy

Host *
  Compression yes
"""


def titles(text: str) -> list[str]:
    """The groups of a file."""
    return [str(t) for t in m.group_titles(doc(text))]


class PlaceTests(unittest.TestCase):
    def test_new_group_goes_above_what_hosts_share(self):
        d = doc(SHARED)
        plan = m.MovePlan(d, {1})
        out = b"".join(ln.raw.encode() for ln in plan.take(plan.new_place(), "work")).decode()
        self.assertLess(out.index("Host web www\n"), out.index("Host web www db"))
        self.assertLess(out.index("Host c"), out.index("work"))

    def test_so_does_the_end_of_a_group(self):
        d = doc("#### PROD ####\nHost a\n\nHost b\n\n#### LAB ####\nHost c\n\nHost a b\n  User x\n")
        plan = m.MovePlan(d, {1})
        out = "".join(ln.raw for ln in plan.take(plan.end_of(1)))
        self.assertLess(out.index("Host a\n"), out.index("Host a b"))
        self.assertLess(out.index("Host c"), out.index("Host a\n"))

    def test_a_new_host_goes_above_what_hosts_of_another_file_share(self):
        text = "#### LAB ####\nHost c\n\nHost x y\n  User u\n\n#### PROD ####\nHost z\n\nHost n\n"
        for more, above in ((set(), "PROD"), ({"x", "y"}, "Host x y")):
            d = doc(text)
            self.assertEqual(m.join_group(d, ["n"], 0, more=more), [])
            out = "".join(ln.raw for ln in d.lines)
            self.assertEqual(out[out.index("Host n\n") + 8:].split("\n")[0].strip("# "), above)

    def test_no_blank_line_on_top(self):
        d = doc("Host a\n\n#### LAB ####\nHost c\n")
        plan = m.MovePlan(d, {1})
        self.assertTrue(plan.take(plan.end_of(0))[0].raw.startswith("####"))

    def test_where_each_group_ends(self):
        d = doc("Host z\n\nHost a\n\nHost a*\n\n#### ONE ####\nHost b\n\nHost c\n\nHost *.c\n\n#### end ####\n\nHost d\n\n"
                "#### TWO ####\n\n#### THREE ####\nHost *.e\n\n#### FOUR ####\nHost e\n\nHost *\n")
        plan = m.MovePlan(d, {1})
        # anchors: a, a*, ONE, b, c, *.c, end, d, TWO, THREE, *.e, FOUR, e, *. Without a group it's above the first heading
        self.assertEqual([plan.end_of(g) for g in range(-1, 4)], [1, 5, 9, 10, 13])
        self.assertEqual(m.MovePlan(doc("#### ONE ####\nHost b\n\nHost c\n"), {1}).end_of(-1), 0)

    def test_and_that_in_no_time(self):
        d = doc("".join(f"Host h{n}\n  Port 1\n\n" for n in range(20000)))
        plan = m.MovePlan(d, {1})
        start = time.process_time()
        self.assertEqual(plan.end_of(-1), 19999)
        self.assertLess(time.process_time() - start, 1)


class HeadingTests(unittest.TestCase):
    BOX = "########\n# {} #\n########\n"

    def test_two_boxes_in_a_row(self):
        self.assertEqual(titles(self.BOX.format("WORK") + self.BOX.format("PROD") + "Host a\n"), ["WORK", "PROD"])

    def test_a_box_right_below_a_heading(self):
        text = "#### WORK ####\nHost a\n" + self.BOX.format("PROD") + "\nHost b\n"
        d = doc(text)
        m.delete_block(d, d.blocks()[1])
        self.assertEqual([str(t) for t in m.group_titles(d)], ["WORK", "PROD"])
        self.assertIn(self.BOX.format("PROD"), d.to_bytes().decode())

    def test_a_heading_leaves_whats_below_alone(self):
        for below in ("#Host old\n#  HostName x\n", "# Port 22\n"):
            d = doc(f"# ------\n#### Work ####\n{below}Host a\n")
            self.assertEqual(m.group_titles(d), ["Work"])
            self.assertNotIn("Port", "".join(ln.raw for p in m.split_parts(d) if p.kind == "heading" for ln in p.lines))

    def test_a_thick_box_is_still_one(self):
        self.assertEqual(titles("####\n####\n# WORK #\n####\n####\nHost a\n"), ["WORK"])


class DeleteTests(EditCase):
    def test_shared_lines_that_go_are_listed(self):
        text = "Host a\n  HostName 1\n\nHost b\n  HostName 2\n\nHost c\n\n# shared stuff\nHost a b\n  User shared\n"
        t = self.start(text)
        self.pick(t, "a", " ")
        self.pick(t, "b", " ")
        t.send("d", "# shared stuff")
        t.send("y", "Deleted 2 hosts")
        self.save(t)
        self.assertEqual(self.text().strip(), "Host c")

    def test_says_if_there_is_another_one(self):
        t = self.start("Host a\n  User x\n\nHost b\n\nHost a\n  Port 1\n")
        self.pick(t, "a", "d")
        t.wait_for("Delete a?")
        t.send("y", "There's another a on line")

    def test_the_other_one_is_in_another_file(self):
        inc = write(os.path.join(self.home, "work"), "Host c\n\nHost a\n  Port 1\n")
        t = self.start(f"Include {inc}\n\nHost a\n  User x\n")
        t.send("jj")  # the a in work
        t.wait_for("From ~/work")
        t.send("d", "Delete a?")
        t.send("y", "There's another a on line 3")


class OutsideTests(EditCase):
    def test_the_same_change_twice_asks_twice(self):
        old, new = "Host a\n\nHost b\n", "Host a\n\nHost b\n\nHost c\n"
        t = self.start(old)
        for _ in range(2):
            write(self.config, new)
            t.send("j", "The config changed on disk")
            t.send("l", "> ")
            t.until(lambda: "changed on disk" not in t.redraw(), "loaded")
            self.pick(t, "c", "d")
            t.send("y", "Deleted c")
            self.save(t)
            self.assertEqual(self.text().strip(), old.strip())
