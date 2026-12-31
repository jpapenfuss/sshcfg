"""The settings of sshcfg itself: the screen, the file, and what happens if somebody breaks it."""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import stat
import tempfile
import time
import unittest
from typing import Any
from unittest import mock

from helpers import SCRIPT, load, write
from test_edit import EditCase

m = load()
DEFAULTS = {k: v[0] for k, v in m.Settings.CHOICES.items()}


class FileCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.addCleanup(os.umask, os.umask(0o022))
        env = mock.patch.dict(os.environ, XDG_STATE_HOME=self.dir + "/state", XDG_CONFIG_HOME=self.dir + "/config", HOME=self.dir)
        env.start()
        self.addCleanup(env.stop)
        self.settings, self.state = self.dir + "/config/sshcfg/settings.json", self.dir + "/state/sshcfg/state.json"

    def history(self) -> Any:
        """Both files, read fresh."""
        return m.History("/c")

    def everything(self) -> dict[str, Any]:
        """All settings, the way the program sees them."""
        own = self.history().settings
        return {k: own.get(k) for k in DEFAULTS}

    def json(self, path: str) -> Any:
        with open(path) as f:
            return json.load(f)


class FileTests(FileCase):
    def test_nothing_there(self):
        self.assertEqual(self.everything(), DEFAULTS)
        self.assertEqual(os.listdir(self.dir), [])

    def test_where_it_is(self):
        self.assertEqual(self.history().settings.path, self.settings)
        with mock.patch.dict(os.environ, XDG_CONFIG_HOME="relative", XDG_STATE_HOME=""):
            self.assertEqual(self.history().settings.path, self.dir + "/.config/sshcfg/settings.json")
            self.assertEqual(self.history().path, self.dir + "/.local/state/sshcfg/state.json")

    def test_only_for_them_and_keeps_what_it_doesnt_know(self):
        write(self.settings, '{"from the future": [1, 2], "mouse": true}', 0o640)
        self.assertEqual(self.history().settings.set("mouse", False), "")
        self.assertEqual(self.json(self.settings), {"from the future": [1, 2], "mouse": False, "order": "file", "history": True})
        self.assertEqual(stat.S_IMODE(os.stat(self.settings).st_mode), 0o640)  # that was their choice
        shutil.rmtree(self.dir + "/config")
        self.history().settings.set("mouse", False)
        self.assertEqual(stat.S_IMODE(os.stat(self.settings).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(self.settings)).st_mode), 0o700)
        self.assertEqual(os.listdir(os.path.dirname(self.settings)), ["settings.json"])

    def test_the_docs_show_what_there_is(self):
        with open(os.path.join(os.path.dirname(SCRIPT), "docs", "command-line.md")) as f:
            text = f.read()
        self.assertEqual(json.loads(text.partition("```json\n")[2].partition("```")[0]), DEFAULTS)
        for path in (self.settings, self.state, m.Journal.name("/c"), m.Session("x").path):
            path = path.replace(self.dir + "/config", "~/.config").replace(self.dir + "/state", "~/.local/state")
            self.assertRegex(text, re.escape(os.path.dirname(path)) + "/" + re.sub(r"-.*", "-[*]", os.path.basename(path)))

    def test_every_value_on_its_own(self):
        write(self.settings, '{"mouse": "no", "wheel": false, "double_click": 7, "order": ["name"]}')
        self.assertEqual(self.everything(), {**DEFAULTS, "wheel": False})
        write(self.settings, '{"mouse": 0, "wheel": 1, "double_click": "edit", "order": "name", "history": "off"}')
        # there's no telling what they meant with that history, so it's the careful one
        self.assertEqual(self.everything(), {**DEFAULTS, "double_click": "edit", "order": "name", "history": False})

    def test_from_the_old_file(self):
        write(self.state, '{"order": "name", "history": false, "hosts": {}}')
        self.assertEqual(self.everything(), {**DEFAULTS, "order": "name", "history": False})
        self.assertFalse(os.path.exists(self.settings))  # reading doesn't write
        h = self.history()
        h.settings.set("wheel", False)
        self.assertEqual(self.json(self.settings), {"order": "name", "history": False, "wheel": False})
        self.assertEqual(h.turn(True), ("", ""))
        h.used("a")
        self.assertEqual(self.everything(), {**DEFAULTS, "order": "name", "wheel": False})
        self.assertEqual(self.json(self.state), {"hosts": {"/c": mock.ANY}})

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_off_stays_off_if_the_settings_cant_be_written(self):
        write(self.dir + "/config", "a file")
        h = self.history()
        h.used("a")
        h.turn(False)
        self.assertFalse(self.history().on)
        self.history().used("a")
        self.assertEqual(self.json(self.state), {"hosts": {}, "history": False})
        h = self.history()
        self.assertEqual(h.turn(True), ("", ""))  # the note in the other file is gone, so that lasts
        h.used("a")
        self.assertEqual((h.on, list(self.history().hosts)), (True, ["a"]))

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_on_for_this_session_if_the_settings_say_no(self):
        write(self.settings, '{"history": false}')
        os.chmod(os.path.dirname(self.settings), 0o500)
        self.addCleanup(os.chmod, os.path.dirname(self.settings), 0o700)
        h = self.history()
        lasts, forgot = h.turn(True)
        self.assertEqual((bool(lasts), forgot), (True, ""))
        h.used("a")
        self.assertEqual(list(h.hosts), ["a"])
        self.assertFalse(self.history().on)

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_off_but_cant_forget(self):
        self.history().used("a")
        os.chmod(os.path.dirname(self.state), 0o500)
        self.addCleanup(os.chmod, os.path.dirname(self.state), 0o700)
        lasts, forgot = self.history().turn(False)
        self.assertEqual((lasts, bool(forgot)), ("", True))
        self.assertFalse(self.history().on)

    @unittest.skipIf(os.geteuid() == 0, "root can write anywhere")
    def test_off_in_another_window_beats_what_still_waits(self):
        folder = os.path.dirname(self.state)
        a, b = self.history(), self.history()
        b.used("x")
        os.chmod(folder, 0o500)
        b.used("secret")
        os.chmod(folder, 0o700)
        a.turn(False)
        b.move({"secret": "still-secret"})
        self.assertNotIn("secret", str(self.json(self.state)))

    def uses(self) -> dict[str, int]:
        """How often each host was used, as the next sshcfg reads it."""
        return {alias: times for alias, (_, times) in self.history().hosts.items()}

    def used(self, **times: int) -> Any:
        """A history with that many connections to each host."""
        h = self.history()
        for alias, n in times.items():
            for _ in range(n):
                h.used(alias)
        return h

    def test_move_renames_and_forgets(self):
        self.used(a=2, b=1, c=1).move({"a": "x", "b": None})
        self.assertEqual(self.uses(), {"x": 2, "c": 1})

    def test_move_adds_up_with_what_the_new_name_has(self):
        h = self.used(a=2, b=1)
        last = h.hosts["b"][0]
        h.move({"a": "b"})
        self.assertEqual(self.uses(), {"b": 3})
        self.assertEqual(self.history().hosts["b"][0], last)

    def test_move_swaps_two_names(self):
        self.used(a=2, b=1).move({"a": "b", "b": "a"})
        self.assertEqual(self.uses(), {"a": 1, "b": 2})

    def test_move_two_names_into_one(self):
        self.used(a=2, b=1).move({"a": "c", "b": "c"})
        self.assertEqual(self.uses(), {"c": 3})

    def test_move_forgets_the_last_host_of_a_config(self):
        self.used(a=1).move({"a": None})
        self.assertEqual(self.json(self.state), {"hosts": {}})

    def test_move_without_any_of_ours_writes_nothing(self):
        h = self.used(a=1)
        before = os.stat(self.state).st_mtime_ns, self.json(self.state)
        h.move({"b": "c", "d": None})
        self.assertEqual((os.stat(self.state).st_mtime_ns, self.json(self.state)), before)

    def test_move_looks_at_the_history_once(self):
        h = self.used(a=1)
        with mock.patch.object(m.History, "all_hosts", side_effect=m.History.all_hosts) as looked:
            h.move({f"gone{i}": None for i in range(50)})
        self.assertLessEqual(looked.call_count, 1)

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_the_old_order_outlives_a_bad_moment(self):
        write(self.state, '{"order": "name", "history": true, "hosts": {}}', 0)
        self.history().settings.set("mouse", False)
        os.chmod(self.state, 0o600)
        self.assertEqual(self.everything(), {**DEFAULTS, "mouse": False, "order": "name"})

    def test_old_entries_go_once_theyre_in_the_settings(self):
        write(self.state, '{"order": "name", "history": false, "hosts": {}}')
        self.history().settings.set("mouse", False)
        self.assertEqual(self.json(self.state), {"hosts": {}})
        os.unlink(self.settings)
        self.assertEqual(self.everything(), DEFAULTS)

    def test_forgetting_a_damaged_one_doesnt_turn_it_on(self):
        write(self.state, "{oops")
        self.assertEqual(self.history().clear(), "")
        self.assertFalse(self.history().on)

    @unittest.skipIf(os.geteuid() == 0, "root reads everything")
    def test_a_file_we_cant_read_is_left_alone(self):
        for path in (self.settings, self.state):
            text = '{"history": false, "mouse": false}'
            write(path, text, 0)
            h = self.history()
            self.assertFalse(h.on)
            h.used("a")
            self.assertIn("read", h.settings.set("mouse", True) if path == self.settings else h.clear())
            self.assertTrue(h.settings.get("mouse"))
            os.chmod(path, 0o600)
            with open(path) as f:
                self.assertEqual(f.read(), text)
            h.settings.set("wheel", False)  # what they changed before goes in now
            self.assertEqual((h.settings.get("mouse"), self.everything()["mouse"]), (True, True))
            self.assertFalse(self.history().on)
            os.unlink(path)

    def test_a_link_to_the_dotfiles_stays_one(self):
        real = write(self.dir + "/dotfiles/sshcfg.json", '{"mouse": false}', 0o644)
        os.makedirs(os.path.dirname(self.settings))
        os.symlink(real, self.settings)
        self.assertEqual(self.history().settings.set("wheel", False), "")
        self.assertTrue(os.path.islink(self.settings))
        self.assertEqual(self.json(real)["mouse"], False)
        self.assertEqual(self.json(real)["wheel"], False)
        write(real, "{oops")
        self.assertEqual(self.history().settings.set("wheel", False), "")
        self.assertTrue(os.path.islink(self.settings))
        with open(real + ".broken") as f:
            self.assertEqual(f.read(), "{oops")

    def test_forgetting_leaves_no_copy(self):
        broken = self.state + ".broken"
        for forget in (lambda h: h.clear(), lambda h: h.turn(False)[1]):
            for left in (False, True):
                write(self.state, '{"hosts": {"/c": {"secret-host": [17')
                if left:  # from an earlier time
                    write(broken, "secret-host")
                self.assertEqual(forget(self.history()), "")
                self.assertFalse(os.path.exists(broken))
                with open(self.state) as f:
                    self.assertNotIn("secret-host", f.read())

    @unittest.skipIf(os.geteuid() == 0, "root can delete anything")
    def test_it_says_so_if_a_copy_stays(self):
        write(self.state, "{}")
        os.makedirs(self.state + ".broken")  # can't unlink a folder
        h = self.history()
        self.assertNotEqual(h.clear(), "")
        os.rmdir(self.state + ".broken")
        write(self.state + ".broken", "secret-host")
        h.used("a")  # it catches up with the next write
        self.assertFalse(os.path.exists(self.state + ".broken"))

    def test_history_is_always_private(self):
        write(self.state, "{}", 0o644)
        self.history().used("a")
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o600)

    def as_root(self, theirs: str) -> Any:
        """Look like root to the program, with everything root's but what's under theirs."""
        real, real_stat = os.lstat, os.stat

        def lstat(path: Any, **kw: Any) -> os.stat_result:
            """Also for stat(), once the links are out of the path."""
            st = list(real(path, **kw))
            st[4] = 1000 if str(path).startswith(theirs) else 0
            if str(path) != self.dir and not str(path).startswith(self.dir + "/"):
                st[0] &= ~0o022  # wherever the tests run
            return os.stat_result(st)

        def followed(path: Any, **kw: Any) -> os.stat_result:
            return real_stat(path, **kw) if isinstance(path, int) or not kw.get("follow_symlinks", True) else lstat(os.path.realpath(path))
        fake = mock.patch.multiple(m.os, geteuid=lambda: 0, lstat=lstat, stat=followed)
        fake.start()
        self.addCleanup(fake.stop)
        return fake

    def test_root_follows_no_links(self):
        """Not even its own. Nothing gets read through one either, and they hear why."""
        victim = write(self.dir + "/roots/settings.json", '{"mouse": false, "other": "program"}')
        write(self.dir + "/roots/state.json", '{"hosts": {"/c": {"a": [1700000000, 1]}}}')
        self.as_root("nobody")
        for link, to in (("config", "roots"), ("config/sshcfg", "roots"), ("config/sshcfg/settings.json", "roots/settings.json"),
                         ("state/sshcfg", "roots"), ("state/sshcfg/state.json", "roots/state.json"), ("state", "missing")):
            for folder in ("config", "state"):
                shutil.rmtree(f"{self.dir}/{folder}", ignore_errors=True)
            link = f"{self.dir}/{link}"
            os.makedirs(os.path.dirname(link), exist_ok=True)
            os.symlink(f"{self.dir}/{to}", link)
            h = self.history()
            if "/config" in link:
                self.assertTrue(h.settings.get("mouse"))
            file, error = (h.settings, h.settings.set("mouse", False)) if "/config" in link else (h, h.clear())
            for said in (file.trouble, error):
                self.assertIn("is a symlink, and sshcfg doesn't follow those as root", said)
            self.assertEqual((h.hosts, h.on), ({}, False))
            self.assertEqual(self.json(victim), {"mouse": False, "other": "program"})
            self.assertEqual(sorted(os.listdir(self.dir + "/roots")), ["settings.json", "state.json"])
            os.unlink(link)

    def test_root_makes_nothing_in_their_home(self):
        os.makedirs(self.dir + "/home")
        with mock.patch.dict(os.environ, XDG_CONFIG_HOME=self.dir + "/home/.config"):
            self.as_root(self.dir + "/home")
            self.assertIn("another user can change", self.history().settings.set("mouse", False))
        self.assertEqual(os.listdir(self.dir + "/home"), [])

    def test_root_not_where_others_can_write(self):
        os.makedirs(self.dir + "/open")
        os.chmod(self.dir + "/open", 0o1777)
        with mock.patch.dict(os.environ, XDG_CONFIG_HOME=self.dir + "/open"):
            self.as_root("nobody")
            self.assertIn("another user can change", self.history().settings.set("mouse", False))
        self.assertEqual(os.listdir(self.dir + "/open"), [])

    def test_whose_group_can_write(self):
        """Not even root's own, BSD has the admins in there."""
        for group, mode, fine in ((0, 0o775, False), (0, 0o755, True), (50, 0o775, False), (50, 0o755, True)):
            st = os.stat_result((stat.S_IFDIR | mode, 1, 1, 2, 0, group, 0, 0, 0, 0))
            with mock.patch.multiple(m.os, geteuid=lambda: 0, lstat=lambda p: st), self.subTest(group=group, mode=oct(mode)):
                if fine:
                    m.root_check("/x/y")
                else:
                    self.assertRaisesRegex(OSError, "another user can change /x", m.root_check, "/x/y")

    def test_root_without_links_is_fine(self):
        self.as_root("nobody")
        h = self.history()
        self.assertEqual((h.settings.set("mouse", False), h.clear()), ("", ""))
        self.assertFalse(self.everything()["mouse"])

    def test_the_systems_own_links_are_fine(self):
        """/var is one on macOS, and root's home is in there."""
        for link in ("/var", "/etc", "/tmp", "/bin", "/lib"):
            if os.path.islink(link):
                if m.os.geteuid():
                    self.as_root("nobody")
                m.root_check(link + "/nothing/here")

    def test_other_things_in_its_place(self):
        os.makedirs(self.settings)
        self.assertFalse(self.history().on)
        self.assertIn("isn't a file", self.history().settings.set("mouse", False))
        os.rmdir(self.settings)
        os.mkfifo(self.settings)
        self.assertEqual(self.everything(), {**DEFAULTS, "history": False})
        os.unlink(self.settings)
        with open(self.settings, "wb") as f:
            f.truncate(1 << 32)  # takes no room on the disk, and must take none in memory
        self.assertIn("big", self.history().settings.trouble)
        self.assertEqual(self.history().settings.set("mouse", False), "")
        self.assertEqual(self.everything(), {**DEFAULTS, "mouse": False, "history": False})

    def test_full_disk(self):
        write(self.settings, '{"mouse": false}')
        h = self.history()
        with mock.patch.object(m.json, "dumps", side_effect=OSError(28, "No space left on device")):
            self.assertEqual(h.settings.set("wheel", False), "No space left on device")
        self.assertEqual((h.settings.get("wheel"), self.json(self.settings)), (False, {"mouse": False}))
        h.settings.set("order", "name")
        self.assertEqual(self.everything(), {**DEFAULTS, "mouse": False, "wheel": False, "order": "name"})

    def test_two_at_once(self):
        a, b = self.history().settings, self.history().settings
        a.set("mouse", False)
        b.set("wheel", False)
        self.assertEqual(self.everything(), {**DEFAULTS, "mouse": False, "wheel": False})

    def test_damaged_in_every_way(self):
        rng = random.Random(3)
        good = json.dumps({"mouse": False, "wheel": True, "double_click": "edit", "order": "name", "history": True,
                           "hosts": {"/c": {"a": [1700000000.5, 3], "b": [1700000001, 1]}}}).encode()
        odd = [b"null", b"[]", b"{}", b"-1e999", b'"x"', b"NaN", b"{", b"}", b"\xff\xfe", b"\0", b"1" * 5000, b"[" * 99999, b"true", b"\\ud800"]
        for n in range(1500):
            for path in (self.settings, self.state):
                data = bytearray(good)
                for _ in range(rng.randint(0, 4)):
                    at = rng.randrange(len(data) + 1)
                    what = rng.randrange(4)
                    if what == 0:
                        del data[at:]
                    elif what == 1:
                        data[at:at + rng.randint(0, 9)] = rng.choice(odd)
                    elif what == 2:
                        del data[at:at + rng.randint(1, 30)]
                    else:
                        data[at:at + 1] = bytes([rng.randrange(256)])
                write(path, bytes(data))
            h = self.history()
            for key, choices in m.Settings.CHOICES.items():
                self.assertIn(h.settings.get(key), choices)
            for last, times in h.hosts.values():
                self.assertGreater(last, 0)
                self.assertGreater(times, 0)
            was, there = h.on, "z" in h.hosts  # one of ours can have turned into that
            h.used("z")
            self.assertEqual("z" in self.history().hosts, was or there, bytes(data))
            self.assertEqual(h.settings.set("mouse", True), "")
            self.assertEqual(h.sort("recent"), "")
            again = self.history()
            self.assertEqual((again.settings.get("mouse"), again.chosen, again.on), (True, "recent", was))


class ScreenTests(EditCase):
    TERM = {"TERM": "xterm-256color", "NO_COLOR": "1"}
    HOSTS = "Host b\n  Port 5\nHost a\n  Port 6\n"

    def file(self) -> str:
        return os.path.join(self.home, "config/sshcfg/settings.json")

    def test_mouse_off_and_on(self):
        t = self.start(self.HOSTS, **self.TERM)
        t.send(",", "> Mouse [*] yes")
        t.send("\r", "The mouse is off.")
        self.assertGreater(t.out.rfind(m.MOUSE_OFF), t.out.rfind(m.MOUSE_ON))
        with open(self.file()) as f:
            self.assertFalse(json.load(f)["mouse"])
        t.send("\x1b", "q quit")
        t.send("q")
        t.wait_exit()
        t = self.start(None, **self.TERM)
        self.assertNotIn(m.MOUSE_ON, t.out)
        t.send(", ", "The mouse is on.")
        self.assertGreater(t.out.rfind(m.MOUSE_ON), t.out.rfind(m.MOUSE_OFF))

    def test_no_mouse_this_time(self):
        t = self.start(self.HOSTS, args=["--no-mouse"], **self.TERM)
        self.assertNotIn(m.MOUSE_ON, t.out)
        t.send(",", "off for now, by --no-mouse")
        self.assertFalse(os.path.exists(self.file()))
        t.send("\r", "The mouse is on.")
        self.assertIn(m.MOUSE_ON, t.out)

    def test_what_a_double_click_does(self):
        for says, check in (("Opens its settings", "> Alias"), ("Only selects it", "q quit")):
            t = self.start(self.HOSTS, **self.TERM)
            t.send(",", "Double click on host")
            self.pick(t, "Double click on host")
            t.wait_for("Connects")
            t.click(says, times=2)
            t.wait_for("A double click on a host")
            t.send("\x1b", "q quit")
            t.click("a ", times=2) if "a " in "".join(t.lines()[:6]) else t.mouse(4, 4, "0M 0m 0M 0m")
            t.wait_for(check)
            self.assertEqual(t.connects(), [])

    def test_wheel_off(self):
        write(self.file(), '{"wheel": false}')
        t = self.start(self.HOSTS, **self.TERM)
        t.mouse(4, 4, "65M")
        self.assertIn("> b", t.redraw())

    def test_order_and_history(self):
        t = self.start(self.HOSTS, **self.TERM)
        t.send(",", "Order of the list")
        self.pick(t, "Order of the list")
        t.wait_for("( ) By name")
        t.click("By name", "Sorted by name.", times=2)
        self.pick(t, "Remember recent hosts")
        t.wait_for("Turn history off?")
        t.send("y", "History is off")
        t.wait_for("Remember recent hosts [ ] no")
        t.send("\x1b", "Sorted by name")

    def test_it_says_so_if_the_file_is_broken(self):
        write(self.file(), "{oops")
        t = self.start(self.HOSTS, **self.TERM)
        t.wait_for("settings.json is damaged, so sshcfg goes on without it.")
        t.wait_for("doesn't keep track")
        t.send("\r")
        t.until(lambda: len(t.connects()) == 1, "never connected")
        with open(self.file()) as f:
            self.assertEqual(f.read(), "{oops")
        t.until(lambda: t.answered, "no question")
        time.sleep(0.6)  # it ignores what comes right behind ssh
        t.send(",")
        t.wait_for("Remember recent hosts [ ] no")
        t.send(" ", "The mouse is off.")
        with open(self.file() + ".broken") as f:
            self.assertEqual(f.read(), "{oops")


if __name__ == "__main__":
    unittest.main()
