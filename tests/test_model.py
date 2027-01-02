import time
import unittest

from helpers import doc, load

m = load()


class LineTests(unittest.TestCase):
    def test_parse_parts(self):
        ln = m.parse_line("  Port = 22  # why\n")
        self.assertEqual((ln.key, ln.value, ln.kind), ("port", "22", "option"))
        self.assertEqual(ln.with_value("2222").raw, "  Port = 2222  # why\n")

    def test_kinds(self):
        for raw, kind in ((" \t\n", "blank"), ("  # x\n", "comment"),
                          ("mAtCh all\n", "header"), ("Host a\n", "header")):
            self.assertEqual(m.parse_line(raw).kind, kind, raw)

    def test_raw_keys_keep_hash_and_quotes(self):
        self.assertEqual(m.parse_line('RemoteCommand "a b" # c\n').value, '"a b" # c')

    def test_commands_and_jumps_start_after_every_equals(self):
        # ssh skips all of them there, not just the one a separator has
        for raw, sep, value in (("ProxyCommand ==echo hi\n", " ==", "echo hi"), ("RemoteCommand = =tmux\n", " = =", "tmux"),
                                ("LocalCommand\t=\t= =x\r\n", "\t=\t= =", "x"), ("ProxyJump = = j # c\n", " = = ", "j"),
                                ("KnownHostsCommand==/bin/x =y\n", "==", "/bin/x =y"), ("ProxyCommand = = \n", " = = ", ""),
                                ('ProxyCommand "=x"\n', " ", '"=x"'), ("VersionAddendum ==x\n", " =", "=x"),
                                ("User ==x\n", " =", "=x")):
            ln = m.parse_line(raw)
            self.assertEqual((ln.sep, ln.value), (sep, value), raw)
            self.assertEqual(ln.indent + ln.keyword + ln.sep + ln.value + ln.trail + ln.eol, raw)
        self.assertEqual(m.parse_line("ProxyCommand ==a\n").with_value("b").raw, "ProxyCommand ==b\n")

    def test_whitespace_the_way_ssh_sees_it(self):
        # only spaces and tabs split arguments, and ssh trims the line before it looks at a backslash
        for raw, want in (("SendEnv a\fb\vc d\n", ["a\fb\vc", "d"]), ("SendEnv a \f\n", ["a"]),
                          ("SendEnv a \r\n", ["a"]), ("SendEnv a\\ \n", ["a\\"]), ("SendEnv a\\ b\n", ["a b"])):
            self.assertEqual(m.split_args(m.parse_line(raw).value), want, raw)
        self.assertEqual(m.parse_line("User\u00a0x\n").key, "user\u00a0x")
        self.assertEqual(m.parse_line("\f\n").kind, "blank")

    def test_unclosed_quote_in_the_keyword(self):
        # ssh skips the whole line, so it can't start a block
        for raw in ('Host"web\n', 'User"x y\n', '"User x\n'):
            line = m.parse_line(raw)
            self.assertEqual((line.kind, line.key, line.raw), ("option", "", raw))
        self.assertEqual(m.parse_line('Us"er"x\n').value, "x")

    def test_quotes_whitespace_ssh_would_trim(self):
        for arg in ("a\f", "a\r", "\fa", "a\\ "):
            line = m.parse_line(f"SendEnv {m.quote_arg(arg)}\n")
            self.assertEqual(m.split_args(line.value), [arg])

    def test_hash_inside_word_is_not_a_comment(self):
        self.assertEqual(m.parse_line("HostName foo#bar\n").value, "foo#bar")
        self.assertEqual(m.parse_line('User "a # b" # c\n').value, '"a # b"')

    def test_quoted_keyword(self):
        self.assertEqual(m.parse_line('"User" x\n').key, "user")

    def test_leading_equals_or_empty_quotes(self):
        # ssh skips one of these before the keyword
        for raw in ("=User x\n", ' = User x\n', '""User x\n', '"" User x\n', '"User"x\n'):
            ln = m.parse_line(raw)
            self.assertEqual((ln.key, ln.value), ("user", "x"), raw)
        self.assertEqual([b.kind for b in doc("Host a\n=Host b\n").blocks()], ["preamble", "host", "host"])

    def test_quotes_inside_keyword(self):
        for raw in ('Us"er" x\n', 'Us"er"x\n'):
            self.assertEqual((m.parse_line(raw).key, m.parse_line(raw).value), ("user", "x"), raw)
        self.assertEqual(doc('Ho"st" b\n').blocks()[1].patterns, ["b"])

    def test_with_value_leaves_original_alone(self):
        ln = m.parse_line("Port 22\r\n")
        self.assertEqual(ln.with_value("23").raw, "Port 23\r\n")
        self.assertEqual(ln.raw, "Port 22\r\n")


class ArgTests(unittest.TestCase):
    def test_args(self):
        self.assertEqual(m.split_args('"a b" c\\ d \'e f\''), ["a b", "c d", "e f"])
        for s in ("plain", "a b", 'q"q', "back\\slash", "has#hash", "#x", "=x", ""):
            self.assertEqual(m.split_args(m.quote_arg(s)), [s])
        self.assertEqual(m.quote_arg("~/.ssh/id"), "~/.ssh/id")

    def test_backslashes(self):
        # ssh only drops one in front of a quote or another backslash, and before a space outside quotes
        self.assertEqual(m.split_args(r'a\ b "a\ b" \n'), ["a b", r"a\ b", r"\n"])
        for arg in ("a b\\", r"\\nas\my keys", r"a \' b", r'a \" b', r"a\b", ""):
            with self.subTest(arg):
                self.assertEqual(m.split_args(m.quote_arg(arg)), [arg])

    def test_leading_equals_survives_a_line(self):
        ln = m.parse_line("User x\n").with_value(m.quote_arg("=y"))
        self.assertEqual(m.split_args(ln.value), ["=y"])


class DocumentTests(unittest.TestCase):
    def test_round_trip_is_byte_identical(self):
        for data in (b"", b"Host a\n  User x", b"Host a\r\n\tPort=22\r\n",
                     b"# caf\xe9\nHost a\n", b"\n\n# x\n  hOsT  a b # c\n",
                     b"Host a\n  User x\x0b\x0c\n  Port\n"):
            self.assertEqual(m.Document.from_bytes(data).to_bytes(), data)

    def test_eol_detected(self):
        self.assertEqual(doc("Host a\r\n").eol, "\r\n")
        self.assertEqual(doc("").eol, "\n")

    def test_quoted_and_equals_headers(self):
        self.assertEqual(doc('Host="a" b\n').blocks()[1].patterns, ["a", "b"])

    def test_preamble_always_first(self):
        b = doc("Host a\n").blocks()
        self.assertEqual([x.kind for x in b], ["preamble", "host"])
        self.assertEqual((b[0].start, b[0].options), (None, []))

    def test_comment_ownership(self):
        d = doc("Host a\n  User x\n  # Port 22\n\n# loose\n\n# about b\nHost b\n  User y\n")
        _, a, b = d.blocks()
        self.assertEqual((a.first, a.end), (0, 3))
        self.assertEqual((b.first, b.start, b.end, b.index), (6, 7, 9, 2))

    def test_preamble_ends_at_last_option(self):
        p = doc("# top\nUser x\n\n# about a\nHost a\n").blocks()[0]
        self.assertEqual((p.first, p.end, len(p.options)), (0, 2, 1))

    def test_lineno_uses_identity(self):
        d = doc("Host a\n  Port 22\nHost b\n  Port 22\n")
        self.assertEqual(d.lineno(d.blocks()[2].options[0]), 4)

    def test_lineno_from_a_block(self):
        d = doc("Host a\n  Port 22\nHost b\n  Port 22\n")
        a, b = d.blocks()[1:]
        self.assertEqual(d.lineno(b.options[0], b.first), 4)
        self.assertEqual(d.lineno(a.options[0], b.first), 2)  # a stale block, still found
        with self.assertRaises(ValueError):
            d.lineno(m.parse_line("  Port 22\n"), b.first)

    def test_an_edit_of_every_host_is_quick(self):
        # each one used to look for its lines from the top of the file
        text = "".join(f"# host {n}\nHost h{n}\n  HostName 10.0.0.1\n  User u\n  IdentityFile ~/.ssh/k\n\n" for n in range(12000))
        for key, values in (("User", []), ("User", ["v"]), ("IdentityFile", ["~/.ssh/new"])):
            for _ in range(3):  # a shared machine can hiccup in the middle of one
                start = time.process_time()
                d = doc(text)
                blocks = d.blocks()
                parsed = time.process_time()
                for b in reversed(blocks[1:]):  # bottom up, the way a bulk edit goes
                    m.set_values(d, b, key, values)
                took = (time.process_time() - parsed) / (parsed - start)
                if took < 12:
                    break
            self.assertLess(took, 12, key)  # 4 times the parsing at most, and 25 to 70 the old way. A slow machine is slow at both
            self.assertEqual({tuple(m.get_values(b, key)) for b in d.blocks()[1:]}, {tuple(values)})



class QuotingTests(unittest.TestCase):
    def test_backslash_at_the_end(self):
        for arg in ("CORP\\", "P=C:\\x\\"):
            self.assertEqual(m.split_args(f"{m.quote_arg(arg)} next"), [arg, "next"])

    def test_variables_replace_their_own(self):
        self.assertEqual(m.add_values("setenv", ["FOO=1", "BAR=1"], ["FOO=2"]), ["BAR=1", "FOO=2"])
        self.assertEqual(m.add_values("sendenv", ["A"], ["A", "B"]), ["A", "B"])
        self.assertEqual(m.add_values("sendenv", ["A"], ["B", "A", "B"]), ["A", "B"])

    def test_diff_of_many_changes_is_quick(self):
        d = doc("".join(f"Host h{n}\n  Port 1\n\n" for n in range(3000)))
        new = [m.parse_line("  Port 2\n") if ln.key == "port" else ln for ln in d.lines]
        start = time.process_time()
        went, came = m.line_diff(d.lines, new)
        self.assertEqual((len(went), len(came)), (3000, 3000))
        self.assertLess(time.process_time() - start, 1)

    def test_diff_of_a_move(self):
        d = doc("Host a\n  Port 1\nHost b\n  Port 2\n")
        went, came = m.line_diff(d.lines, d.lines[2:] + d.lines[:2])
        self.assertEqual(len(went), 2)
        self.assertEqual([x.raw for x in went], [x.raw for x in came])

    def test_diff_of_a_long_way_down(self):
        d = doc("".join(f"Host h{n}\n    HostName 10.0.0.{n}\n    User u\n\n" for n in range(600)) + "Host *\n    Port 2\n")
        for moving, to in ((1, 59), (1, 500), (60, 0), (300, 2)):
            after = m.MovePlan(d, {moving}).take(to)
            went, came = m.line_diff(d.lines, after)
            self.assertEqual([x.raw for x in went if x.raw.strip()], [f"Host h{moving - 1}\n", f"    HostName 10.0.0.{moving - 1}\n",
                                                                     "    User u\n"], (moving, to))
            self.assertEqual(sorted(x.raw for x in went), sorted(x.raw for x in came))  # the blank line can end up above it
            self.assertLessEqual(len(went), 4)

    def test_diff_of_a_move_and_an_edit(self):
        d = doc("Host a\n  Port 1\n\nHost b\n  Port 2\n\nHost c\n  Port 3\n")
        a, b, c = d.lines[:3], d.lines[3:6], d.lines[6:]
        new = b + [c[0], m.parse_line("  Port 4\n")] + [m.parse_line("\n")] + a[:2]
        went, came = m.line_diff(d.lines, new)
        self.assertEqual([x.raw for x in went], ["Host a\n", "  Port 1\n", "\n", "  Port 3\n"])
        self.assertEqual([x.raw for x in came], ["  Port 4\n", "\n", "Host a\n", "  Port 1\n"])
        went, came = m.line_diff(d.lines, [m.parse_line(x.raw) for x in a] + c)  # the same text in other objects is no change
        self.assertEqual(([x.raw for x in went], came), (["Host b\n", "  Port 2\n", "\n"], []))


if __name__ == "__main__":
    unittest.main()
