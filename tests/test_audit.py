"""What reading every function against its docstring turned up."""
from __future__ import annotations

import os
import signal
import subprocess
import tempfile
import unittest
from typing import Any
from unittest import mock

from helpers import doc, load, since, write
from test_edit import EditCase
from test_failed import START, FailedCase
from test_ui import UiCase

m = load()

LIST_ABOVE = """\
Host a b
  User shared

Host a
  HostName 1.1.1.1

Host b
  HostName 2.2.2.2

Host z
  HostName 9.9.9.9
"""


class FormTests(EditCase):
    def to_wildcard(self) -> Any:
        """b's form, after its alias became a wildcard. That folds Host a b into Host a, a block less above us."""
        t = self.edit("b", LIST_ABOVE)
        self.pick(t, "Alias")
        self.type(t, "*.b")
        t.wait_for("unsaved changes")
        return t

    def test_stays_on_its_host_when_a_block_above_goes(self):
        t = self.to_wildcard()
        self.assertIn("config > *.b", t.redraw())
        self.pick(t, "Address")
        self.type(t, "5.5.5.5")
        t.wait_for("5.5.5.5")
        self.save(t)
        self.assertIn("Host *.b\n  HostName 5.5.5.5\n", self.text())
        self.assertIn("Host z\n  HostName 9.9.9.9\n", self.text())

    def test_and_when_undo_brings_it_back(self):
        t = self.to_wildcard()
        t.send("u")
        t.wait_for("config > b")
        self.pick(t, "Address")
        self.type(t, "5.5.5.5")
        t.wait_for("5.5.5.5")
        self.save(t)
        self.assertIn("Host b\n  HostName 5.5.5.5\n", self.text())

    def test_says_who_jumped_through_it(self):
        t = self.edit("b", LIST_ABOVE + "  ProxyJump b\n")
        self.pick(t, "Alias")
        self.type(t, "*.b")
        t.wait_for("z jumps through b, which is gone now.")

    def test_same_alias_twice_is_one(self):
        t = self.edit("web1", "Host web1\n  HostName 10.0.0.5\n")
        self.pick(t, "Alias")
        self.type(t, "x x")
        t.wait_for("config > x ")
        self.assertNotIn("Shared by", t.redraw())
        self.save(t)
        self.assertEqual(self.text(), "Host x\n  HostName 10.0.0.5\n")

    def through_l(self, rest: str = "") -> Any:
        """z1's form, back from the one l went to, where an alias went and Host a b folded into Host a above z1."""
        t = self.edit("z1", "Host b z*\n  Port 2222\n\nHost a\n  HostName 1.1.1.1\n\nHost a b\n  User shared\n\n"
                      "Host z1\n  HostName 9.9.9.9\n" + rest)
        self.pick(t, "Port", "l")
        t.wait_for("Esc goes back to z1.")
        self.pick(t, "Alias")
        self.type(t, "z*")
        t.wait_for("config > z*")
        t.send("\x1b", "config > z1")
        return t

    def test_outer_form_stays_on_its_host_too(self):
        t = self.through_l("\nHost y\n  HostName 8.8.8.8\n")
        self.assertIn("2222, from Host z*", t.screen())  # as y it wouldn't get that
        self.pick(t, "Address")
        self.type(t, "5.5.5.5")
        t.wait_for("5.5.5.5")
        self.save(t)
        self.assertIn("Host z1\n  HostName 5.5.5.5\n", self.text())
        self.assertIn("Host y\n  HostName 8.8.8.8\n", self.text())

    def test_outer_form_of_the_last_host(self):
        t = self.through_l()
        self.pick(t, "Address")
        self.type(t, "5.5.5.5")
        t.wait_for("5.5.5.5")
        self.save(t)
        self.assertIn("Host a\n  HostName 1.1.1.1\n  User shared\n", self.text())
        self.assertIn("Host z1\n  HostName 5.5.5.5\n", self.text())

    def test_redo_for_the_last_host(self):
        t = self.edit("b", LIST_ABOVE[:LIST_ABOVE.index("Host z")])
        self.pick(t, "Alias")
        self.type(t, "*.b")
        t.wait_for("config > *.b")
        t.send("u", "config > b")
        t.send("\x12", "config > *.b")
        self.pick(t, "Address")
        self.type(t, "5.5.5.5")
        t.wait_for("5.5.5.5")
        self.save(t)
        self.assertIn("Host *.b\n  HostName 5.5.5.5\n", self.text())


class OldSshTests(unittest.TestCase):
    """7.7 and older take ProxyJump none for a host called none, so "no jump host" has to be ProxyCommand none there."""
    DIRECT = {"proxycommand": ["none"], "proxyjump": []}

    def app(self) -> Any:
        app = mock.Mock()
        app.direct = m.App.direct
        return app

    def test_none_typed_in_the_picker(self):
        for old, typed in ((True, "none"), (True, "None"), (False, "none"), (True, "bastion")):
            app = self.app()
            app.choose.side_effect = lambda *a: a[5].append(typed) or 0
            with mock.patch.object(m, "jumps_to_none", return_value=old):
                m.App.pick(app, 3, m.FIELD["proxyjump"], "", "a", [("b", "b")], "Somewhere else...")
            if old and typed != "bastion":
                app.set_all.assert_called_once_with(3, self.DIRECT, "a")
                app.set.assert_not_called()
            else:
                app.set.assert_called_once_with(3, "proxyjump", [typed], "a")
                app.set_all.assert_not_called()

    def test_none_typed_as_somewhere_else(self):
        for old in (True, False):
            app = self.app()
            app.prompt.return_value = app.ask_value.return_value = "none"
            with mock.patch.object(m, "jumps_to_none", return_value=old):
                m.App.edit_text(app, 3, m.FIELD["proxyjump"], "", "a")
            app.set_all.assert_called_once_with(3, self.DIRECT if old else {"proxyjump": ["none"]}, "a")


class CrashTests(UiCase):
    def test_empty_key_in_a_pasted_command(self):
        t = self.start("Host web1\n  HostName 10.0.0.5\n")
        t.send("a", "New host")
        t.send("ssh -o 'IdentityFile \"\"' h2\r", "Alias for h2")
        t.send("\r", "Esc back")
        self.assertIn("config > h2", t.redraw())

    def test_empty_key_in_the_history(self):
        login = m.read_command("ssh -o 'IdentityFile=\"\"' h2")
        self.assertEqual(m.App.usable(mock.Mock(hidden=set()), login, True).options, {"hostname": ["h2"]})

    def test_shared_settings_for_a_wildcard_and_a_name(self):
        t = self.start("Host web1\n  HostName 10.0.0.1\n\nHost db1\n  HostName 10.0.0.2\n\nHost *\n  Compression yes\n")
        t.send("r", "You have 2 hosts")
        t.send("web* db1", "2 of 2 hosts match")
        t.send("\r", "Esc back")
        self.assertIn("config > web* db1", t.redraw())

    def test_shared_settings_that_are_there(self):
        t = self.start("Host web1\n  HostName 10.0.0.1\n\nHost db1\n\nHost web* db1\n  User u\n")
        t.send("r", "You have 2 hosts")
        t.send("web* db1\r", "web* db1 is there already")
        self.assertNotIn("unsaved changes", t.redraw())


class NarrowTests(FailedCase):
    def test_hints_end(self):
        def late(*_: object) -> None:
            raise AssertionError("still at it")
        old = signal.signal(signal.SIGALRM, late)
        signal.alarm(5)
        try:
            for width in range(-2, 30):
                rows = m.App.hints(mock.Mock(accent=1, dim=2), "Enter select  Space mark  Esc back", width)
                self.assertEqual(sum(len(r) for r in rows), 6)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)

    def test_tiny_window_while_asking_ssh(self):
        t = self.explain(START, "Asking ssh about web1", PROBE_DO="exec sleep 60")
        t.resize(24, 12)
        t.send("x")
        t.pump(1)
        t.resize(24, 80)
        t.send("\x1b", "q quit")


class IncludeTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)

    def test_a_file_that_includes_itself(self):
        path = write(f"{self.dir}/a.conf", f"Include {self.dir}/a.conf\nHost inner\n  User u\n")
        main = doc(f"Include {path}\n\nHost web1\n  User a\n\nHost *\n  User x\n")
        sources, errors, _ = m.load_includes(main, self.dir)
        self.assertIn("nested too deep", errors[0])
        self.assertEqual(len(sources), 1)  # none that lead back to themselves
        self.assertIn("user", m.Ledger(main, sources).gets("inner"))
        check = m.OrderCheck(main, sources)
        for block in main.blocks():
            check.says(block)

    def test_two_files_that_include_each_other(self):
        a, b = f"{self.dir}/a.conf", f"{self.dir}/b.conf"
        write(a, f"Include {b}\nHost one\n")
        write(b, f"Include {a}\nHost two\n")
        main = doc(f"Include {a}\n")
        sources, errors, _ = m.load_includes(main, self.dir)
        self.assertIn("nested too deep", errors[0])
        self.assertEqual(sorted(r.alias for r in m.host_rows(main, sources)), ["one", "two"])
        m.Ledger(main, sources).gets("one")

    def test_the_same_names_on_one_line_in_two_files(self):
        for there in ("Host gh github\n  User git\n", "Host github gh\n"):
            path = write(f"{self.dir}/inc", there)
            main = doc(f"Include {path}\nHost gh github\n  HostName github.com\n")
            sources, _, _ = m.load_includes(main, self.dir)
            self.assertEqual([(r.alias, r.source) for r in m.host_rows(main, sources)],
                             [("gh", None), ("github", None), (there.split()[1], path), (there.split()[2], path)])

    def test_shared_with_a_host_from_another_file(self):
        path = write(f"{self.dir}/inc", "Host gh\n  User git\n\nHost github\n")
        main = doc(f"Include {path}\nHost gh github\n  HostName github.com\n")
        sources, _, _ = m.load_includes(main, self.dir)
        self.assertEqual([r.alias for r in m.host_rows(main, sources)], [None, "gh", "github"])

    def test_edits_go_by_the_same_shared_settings_as_the_list(self):
        cases = [("Host gh github\n", "Host gh github\n"), ("Host github gh\n", "Host gh github\n"),
                 ("Host gh\n\nHost github\n", "Host gh github\n"), ("Host gh github\n", "Host x\n\nHost gh x\n"),
                 ("Host gh\n\nHost a b\n", "Host a\n\nHost gh a b\n"), ("Host a b\n", "Host a\n\nHost b\n\nHost a b\n")]
        for there, here in cases:
            path = write(f"{self.dir}/inc", there)
            main = doc(f"Include {path}\n{here}")
            sources, _, _ = m.load_includes(main, self.dir)
            rows = m.host_rows(main, sources)
            for d, root in ((main, None), (sources[0].doc, main)):
                shown = sorted(r.block.index for r in rows if r.doc is d and r.alias is None and r.block.kind == "host")
                lists = [b.index for b in m.name_lists(d.blocks(), m.lone_names(sources, d, root or d))]
                self.assertEqual(lists, shown, (there, here))
        self.assertEqual(m.lone_names(sources, main, main), set())
        self.assertEqual(m.listed_names(sources, main, main), {"a", "b"})  # still all of them

    def test_a_host_another_file_has_is_not_gone(self):
        old, new = doc("Host gh github\n  User git\n\nHost a\n"), doc("Host a\n")
        self.assertEqual(m.lost_hosts(old, new), [(1, "gh github", True)])
        self.assertEqual(m.lost_hosts(old, new, set(), {"gh", "github"}), [(1, "gh github", False)])
        self.assertEqual(m.lost_hosts(old, new, {"gh", "github"}), [(1, "gh github", True)])  # shared settings then


class EffectiveTests(unittest.TestCase):
    def forwards(self, text: str) -> tuple[list[str], str]:
        """What we say about agent forwarding for host a, and what ssh -G does."""
        with tempfile.TemporaryDirectory() as tmp:
            path = write(f"{tmp}/c", text)
            ours = m.effective(path, doc(text), "a").values["forwardagent"]
            out = subprocess.run(["ssh", "-G", "-F", path, "a"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return ours, next(ln.split(None, 1)[1] for ln in out.stdout.splitlines() if ln.startswith("forwardagent "))

    def test_a_no_that_is_not_for_this_host(self):
        for match in ("Match host other", "Match user nobody-else", "Host other"):
            ours, theirs = self.forwards(f"{match}\n  ForwardAgent no\nHost a\n  ForwardAgent yes\n")
            self.assertEqual((ours, theirs), (["yes"], "yes"), match)

    @since(8, 2)  # a path there is that new
    def test_a_no_before_a_path(self):
        # ssh -G shows the path, and doesn't forward
        for no in ("no", "No", '"no"', "false"):
            ours, theirs = self.forwards(f"Host a\n  ForwardAgent {no}\nHost *\n  ForwardAgent /tmp/agent.sock\n")
            self.assertEqual((ours, theirs), (["no"], "/tmp/agent.sock"), no)

    @since(8, 2)  # a path there is that new
    def test_a_path(self):
        self.assertEqual(self.forwards("Host a\n  ForwardAgent /tmp/agent.sock\nHost *\n  ForwardAgent no\n")[0],
                         ["/tmp/agent.sock"])


class AddressTests(unittest.TestCase):
    def split(self, value: str) -> str:
        """The file after the fix for an address with a user or port in it, "" if there's no fix. ssh isn't asked."""
        d = doc(f"Host web*\n  HostName {value}\n")
        found = [f for f in m.find_mistakes(d, [], set()) if "can't work" in f.what]
        self.assertEqual(len(found), 1)
        if not found[0].fix:
            return ""
        found[0].fix.change(d)
        return d.to_bytes().decode()

    def test_the_alias_stays_a_token(self):
        self.assertEqual(self.split("%h.example.com:2222"), "Host web*\n  HostName %h.example.com\n  Port 2222\n")
        self.assertEqual(self.split("deploy@%h.internal"), "Host web*\n  HostName %h.internal\n  User deploy\n")
        self.assertEqual(self.split("web-%h.corp:22"), "Host web*\n  HostName web-%h.corp\n  Port 22\n")

    def test_without_one(self):
        self.assertEqual(self.split("deploy@10.0.0.5:2222"),
                         "Host web*\n  HostName 10.0.0.5\n  User deploy\n  Port 2222\n")


class CircleTests(EditCase):
    def test_goes_by_the_saved_file(self):
        t = self.start("Host a\n  HostName h\n  ProxyCommand ssh -W %h:%p a\n")
        self.pick(t, "a", "e")
        t.wait_for("Esc back")
        self.pick(t, "Proxy command", "x")
        t.wait_for("unsaved changes")
        t.send("\x1b", "q quit")
        t.send("\r", "Save first?")
        t.send("n", "This can't connect")
        self.assertEqual(t.connects(), [])


if __name__ == "__main__":
    unittest.main()
