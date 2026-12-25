import unittest

from helpers import doc, load

m = load()


class BlockTests(unittest.TestCase):
    def test_matching(self):
        self.assertTrue(m.host_matches(["*.x", "!b.x"], "a.x"))
        self.assertFalse(m.host_matches(["*.x", "!b.x"], "b.x"))
        self.assertFalse(m.host_matches(["!b.x"], "a.x"))
        self.assertFalse(m.host_matches(["[ab]"], "a"))

    def test_insert_above_first_match_and_its_comment(self):
        t = "Host a\n  User x\n\n# defaults\nHost *\n  User y\n"
        self.assertEqual(m.insert_index(doc(t), "new"), 3)

    def test_insert_above_match_block(self):
        self.assertEqual(m.insert_index(doc("Host a\n\nMatch user git\n"), "new"), 2)

    def test_insert_ignores_unrelated_wildcard(self):
        d = doc("Host *.corp\n  User x\n")
        self.assertEqual(m.insert_index(d, "new"), 2)

    def test_shadow(self):
        d = doc("User top\nHost w*\n  Port 1\n  IdentityFile k\nMatch all\n  Compression yes\nHost web\n  Port 2\n")
        b = d.blocks()[-1]
        self.assertEqual(m.find_shadow(d, b, "port", "web").value, "1")
        self.assertEqual(m.find_shadow(d, b, "user", "web").value, "top")
        self.assertIsNone(m.find_shadow(d, b, "identityfile", "web"))  # accumulates
        self.assertIsNone(m.find_shadow(d, b, "compression", "web"))   # Match not checked

    def test_add_host(self):
        d = doc("Host *\n  User y\n")
        m.add_host(d, "new")
        self.assertEqual(d.to_bytes(), b"Host new\n\nHost *\n  User y\n")

    def test_bad_aliases(self):
        for a in ("-x", "a b", "a;b", "a,b", "u@h", "Ünï", "", "*"):
            with self.assertRaises(ValueError):
                m.add_host(doc(""), a)

    def test_add_duplicate_names_line(self):
        with self.assertRaisesRegex(ValueError, "line 2"):
            m.add_host(doc("\nHost a b\n"), "b")

    def test_delete_keeps_neighbors_comment(self):
        d = doc("# a\nHost a\n  User x\n\n# b\nHost b\n")
        m.delete_block(d, d.blocks()[1])
        self.assertEqual(d.to_bytes(), b"# b\nHost b\n")

    def test_defaults_created_last(self):
        d = doc("Host a\n")
        m.defaults_block(d)
        self.assertEqual(d.to_bytes(), b"Host a\n\nHost *\n")

    def test_new_host_at_end(self):
        d = doc("Host a\n  User x")
        m.add_host(d, "new")
        self.assertEqual(d.to_bytes(), b"Host a\n  User x\n\nHost new\n")

    def test_new_host_in_empty_file(self):
        d = doc("")
        b = m.add_host(d, "new")
        self.assertEqual(d.to_bytes(), b"Host new\n")
        self.assertEqual((b.index, b.patterns), (1, ["new"]))

    def test_defaults_reuses_existing(self):
        d = doc("Host *\n  User x\n")
        before = d.to_bytes()
        self.assertEqual(m.defaults_block(d).index, 1)
        self.assertEqual(d.to_bytes(), before)
        self.assertEqual(m.defaults_block(doc("Host *\nHost a\nHost *\nHost b\n")).index, 3)  # the one the form shows

    def test_delete_lines_match_what_goes(self):
        d = doc("Host a\n  User x\n\n# loose\n\nHost b\n")
        going = [ln.raw for ln in m.delete_lines(d, d.blocks()[1])]
        self.assertEqual(going, ["Host a\n", "  User x\n", "\n"])
        m.delete_block(d, d.blocks()[1])
        self.assertEqual(d.to_bytes(), b"# loose\n\nHost b\n")

    def test_set_patterns(self):
        d = doc("Host web web1 # x\n")
        m.set_patterns(d, d.blocks()[1], ["web", "*.y"])
        self.assertEqual(d.to_bytes(), b"Host web *.y # x\n")
        for bad in ([], ["a;b"]):
            with self.assertRaises(ValueError):
                m.set_patterns(d, d.blocks()[1], bad)

    def test_names_that_look_like_syntax(self):
        for name in ("#foo", "=foo"):
            d = doc("Host a\n")
            self.assertEqual(m.add_host(d, name).patterns, [name])
            m.set_patterns(d, d.blocks()[1], ["b", name + "1"])
            m.set_patterns(d, d.blocks()[2], [name + "2", "c"])
            self.assertEqual([b.patterns for b in d.blocks()[1:]], [["b", name + "1"], [name + "2", "c"]])

    def test_shadow_without_an_alias(self):
        d = doc("Port 1\nHost a\n  User x\nHost *\n  Compression yes\nHost *\n  Port 2\n")
        last = d.blocks()[-1]
        self.assertEqual(m.find_shadow(d, last, "port", None).value, "1")
        self.assertEqual(m.find_shadow(d, last, "compression", None).value, "yes")
        self.assertIsNone(m.find_shadow(d, last, "user", None))  # only hits one host

    def test_set_patterns_refuses_a_taken_name(self):
        d = doc("Host a\nHost b b2\nHost b\n")
        with self.assertRaisesRegex(ValueError, "line 1"):
            m.set_patterns(d, d.blocks()[2], ["a"])
        m.set_patterns(d, d.blocks()[2], ["b"])  # was already a duplicate, not ours to judge

    def test_inherited(self):
        d = doc("User top\nHost a\n  Port 1\nMatch user x\n  Compression no\n"
                "Host *\n  Compression yes\n  User late\nHost b\n  Ciphers x\n")
        a = d.blocks()[1]
        self.assertEqual(m.inherited(d, a, "user", "a"), (["top"], "top of file"))
        self.assertEqual(m.inherited(d, a, "compression", "a"), (["yes"], "Defaults"))
        self.assertEqual(m.inherited(d, a, "port", "a"), ([], ""))  # its own doesn't count
        self.assertEqual(m.inherited(d, a, "ciphers", "a"), ([], ""))
        self.assertEqual(m.inherited(d, a, "compression", None), (["yes"], "Defaults"))  # hits everyone


if __name__ == "__main__":
    unittest.main()
