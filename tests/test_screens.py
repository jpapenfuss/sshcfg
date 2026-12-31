"""What the screens say about random configs, next to what ssh does. SEEDS=1000 for more of them, FIRST=5000 for others."""
from __future__ import annotations

import os
import random
import re
import subprocess
import tempfile
import unittest
from typing import Any

import screens
from helpers import Tui, load, since, write
from test_trees import NAMES, Tree

m = load()

MORE = ("ServerAliveInterval {n}", "ServerAliveInterval none", "ForwardX11Timeout {n}", "ForwardX11Timeout none", "ConnectTimeout none",
        "ProxyJump j{n}", "ProxyJump none", "ProxyCommand x{n}", "ProxyCommand none", "ControlPath none", "Compression yes", "Compression no")
KEYS = {"Address": "hostname", "User": "user", "Port": "port", "Jump through": "proxyjump", "Proxy command": "proxycommand",
        "Compress traffic": "compression", "Connect timeout": "connecttimeout", "Keepalive interval": "serveraliveinterval",
        "Keepalive misses": "serveralivecountmax", "Private keys": "identityfile", "Shared socket path": "controlpath",
        "ForwardX11Timeout": "forwardx11timeout"}


class ScreenCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = os.path.realpath(tmp.name)
        os.mkdir(self.top + "/bin")

    def ssh(self, name: str, config: str = "") -> dict[str, list[str]]:
        """What ssh does for name, by lowercase option."""
        if (name, config) not in self.asked:
            run = subprocess.run(["ssh", "-T", "-G", "-F", config or self.config, "--", name], stdin=subprocess.DEVNULL, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            out: dict[str, list[str]] = {}
            for line in run.stdout.splitlines():
                key, _, value = line.partition(" ")
                out.setdefault(key, []).append(value)
            if out.get("compression") == ["UNKNOWN"]:  # what the one in macOS 15 says for yes
                out["compression"] = ["yes"]
            self.asked[name, config] = out
        return self.asked[name, config]

    def wrong(self, name: str, key: str, value: str, where: str, status: str) -> str:
        """What ssh does instead, if a row for this host isn't true. An empty value stands for ssh's default."""
        got = self.ssh(name).get(key, ["none"])
        usual = [name] if key == "hostname" else self.ssh(name, "/dev/null").get(key, ["none"])
        said = f"{value or 'nothing'}{where and ' from ' + where}{status and '  ' + status}, ssh uses {', '.join(got)}"
        if status.startswith("not certain"):
            self.unsure += 1
            return ""  # no promise, so nothing to be wrong about
        self.sure += 1
        if key == "identityfile":
            keys = [os.path.basename(k) for k in got]
            if status.startswith("ignored"):
                return said if set(value.split(", ")) & set(keys) else ""
            more = re.search(r"\+(\d+)", status)
            shown = [os.path.basename(v) for v in value.split(", ")] if value else []
            if not value:
                return "" if got == usual else said
            return "" if set(shown) <= set(keys) and len(shown) + int(more[1] if more else 0) == len(keys) else said
        if status.startswith("ignored"):
            real = re.search("ssh uses (.*?), see", status)
            if real:
                return said if [real[1]] != got else ""
            return said if value not in ("none", "yes", "no") and [value] == got else ""
        return "" if got == ([value] if value and value != "none" else usual) else said

    def wrong_view(self, folder: str, name: str, row: screens.Row) -> str:
        """The same for a row of what ssh will do, and whether the line it names has that value."""
        key = KEYS.get(row.label)
        if not key or key == "proxyjump":  # that one has more to it, see test_effective
            return ""
        value = re.sub(r"^(\d+) seconds$", r"\1", row.value)
        got = self.ssh(name).get(key, ["none"])
        if value not in got:
            return f"{row.label} {row.value}, ssh uses {', '.join(got)}"
        at = re.search(r"from (.*), line (\d+)$", row.status)
        if not at:
            return ""
        path = f"{folder}/{at[1][2:]}" if at[1].startswith("~/") else self.config
        with open(path) as f:
            line = f.read().split("\n")[int(at[2]) - 1]
        return "" if value in re.split(r"[\s=\"]+", line) else f"{row.label} {row.value} isn't on line {at[2]} of {path}: {line}"

    def wrong_problem(self, line: str) -> bool:
        """Whether the list of problems calls a line ignored that ssh uses for somebody."""
        said = re.search(r"  (\S.*) (\S+) is ignored$", line.rstrip())
        key = KEYS.get(said[1]) if said else None
        return bool(said and key and any(said[2] in self.ssh(n).get(key, []) for n in NAMES) and not said[2].isalpha())

    def look(self, seed: int, match: float) -> list[str]:
        """Everything the list, the forms and v get wrong about one tree."""
        folder = f"{self.top}/{seed}"
        self.config, self.asked, self.sure, self.unsure = f"{folder}/config", {}, 0, 0
        Tree(folder, random.Random(seed), MORE, match)
        os.makedirs(folder + "/bin")
        self.patterns: set[str] = set()
        self.nearly: set[str] = set()  # what lines set that hold for all but some
        for where, _, names in os.walk(folder):
            for path in (os.path.join(where, n) for n in names):
                with open(path) as f:
                    nearly = False
                    for words in (re.split(r"[\s=]+", ln.strip()) for ln in f):
                        if words[0] == "Host":
                            self.patterns.update(words[1:])
                            nearly = any(p[0] == "!" for p in words[1:]) and any(set(p) & set("*?") for p in words[1:] if p[0] != "!")
                        elif nearly:
                            self.nearly.add(words[0].strip('"').lower())
        out: list[str] = []
        t = Tui(self.config, folder, folder + "/bin")
        try:
            t.wait_for("q quit")
            t.resize(150, 170)
            t.redraw()
            lines = t.lines()
            head = next((i for i, ln in enumerate(lines) if ln.startswith("   Alias ")), len(lines))
            end = max((i for i, ln in enumerate(lines) if ln.startswith(" ──")), default=0)
            count = sum(bool(re.match(r" [> ] \S", ln)) for ln in lines[head + 1:end])
            for n in range(count):
                t.redraw()
                label = re.split(r"  +", screens.selected(t)[3:])[0]
                name = self.probe(label)
                if name:
                    for key, value, status in screens.preview(t):
                        where = status[5:] if status.startswith("from ") else ""
                        if key.lower() in KEYS.values() and key.lower() != "identityfile" and (name in NAMES or not self.blurred(key.lower())):
                            said = self.wrong(name, key.lower(), value, where, "" if where else status)
                            out += [f"list, {label} as {name}: {key} {said}"] * bool(said)
                t.send("e")
                t.wait_for("Esc back")
                title, rows = screens.form(t)
                for r in rows if name else []:
                    if r.label in KEYS:
                        if name not in NAMES and (not r.value or self.blurred(KEYS[r.label])):
                            continue  # nothing there is no claim, others can still set it for some
                        said = self.wrong(name, KEYS[r.label], r.value, r.where, r.status)
                        out += [f"form, {label} as {name}: {r.label} {said}"] * bool(said)
                t.send("\x1b")
                t.wait_for("q quit")
                if name in NAMES:
                    t.send("v")
                    t.wait_for("what ssh will do")
                    out += [f"v, {name}: {said}" for r in screens.form(t)[1] for said in [self.wrong_view(folder, name, r)] if said]
                    t.send("\x1b")
                    t.wait_for("q quit")
                t.send("j")
            t.send("p")
            t.wait_for("Problems")
            t.redraw()
            out += [f"problems: {ln.strip()}" for ln in t.lines() if self.wrong_problem(ln)]
        finally:
            t.close()
        return out

    def blurred(self, key: str) -> bool:
        """Whether some line sets this for all but a few. A wildcard's form can't count on those, and Include leads anywhere."""
        return bool(self.nearly & {key, "include", *(("proxyjump", "proxycommand") if key.startswith("proxy") else ())})

    def probe(self, label: str) -> str:
        """A name to ask ssh about for a row of the list, "" if there's none that settles it."""
        if label in NAMES:
            return label
        if label.startswith("Defaults"):
            return "qz"
        own = label.split(" ")
        wild = next((p for p in own if set(p) & set("*?") and p[0] != "!"), "")
        if not wild or own[0] == "Match" or sum(p[0] != "!" for p in own) > 1:
            return ""  # that, or several at once
        name = wild.replace("*", "qz").replace("?", "q")

        def hit(pattern: str) -> bool:
            return bool(re.fullmatch(re.escape(pattern).replace(r"\*", ".*").replace(r"\?", "."), name))
        # one that another pattern takes too can get something from there, and the form can't know which name you'll type
        return "" if any(hit(p.lstrip("!")) for p in self.patterns if p not in own and p != "*") or any(
            hit(p[1:]) for p in own if p[0] == "!") else name


class RowTests(ScreenCase):
    def rows(self, text: str, host: str, **files: str) -> dict[str, tuple[str, str]]:
        """What a host's form says: value and status by label, only the rows that say something."""
        for name, inside in files.items():
            write(f"{self.top}/{name}", inside)
        t = self.t = Tui(write(self.top + "/config", text), self.top, self.top + "/bin")
        self.addCleanup(t.close)
        t.until(lambda: "q quit" in t.screen() or "[y/N]" in t.screen(), "no list")
        if "[y/N]" in t.screen():  # it only has ssh check an Include it can't follow if they say so
            t.send("n\r", "q quit")
        t.resize(90, 150)
        while re.split("  +", screens.selected(t)[3:])[0] != host:
            before = screens.selected(t)
            t.send("j")
            t.redraw()
            self.assertNotEqual(screens.selected(t), before, f"no {host}")
        t.send("e", "Esc back")
        return {r.label: (r.value, r.status) for r in screens.form(t)[1] if (r.value or r.status) and r.label != "Alias"}

    NONE = "Host a\n  ConnectTimeout none\n\nHost *\n  ConnectTimeout 5\n"

    def test_a_none_that_ssh_skips(self) -> None:
        self.assertEqual(self.rows(self.NONE, "a"), {"Connect timeout": ("none", "ignored, ssh uses 5, see line 5")})
        self.t.send("/connect\rl", "This is line 5")
        self.t.send("\x1b", "Esc back")
        self.t.send("\x1b", "q quit")
        self.assertEqual(screens.preview(self.t), [("ConnectTimeout", "none", "ignored, ssh uses 5, see line 5")])

    def test_the_problem_and_its_fix(self) -> None:
        self.rows(self.NONE, "a")
        self.t.send("\x1b", "1 problem. Press p")
        self.t.send("p", "Connect timeout none does nothing")
        self.assertIn("uses Connect timeout 5, on line 5 in Defaults", self.t.redraw())
        self.t.send("f", "Set it to 0")
        self.t.send("\x1b", "q quit")
        self.assertEqual(screens.preview(self.t), [("ConnectTimeout", "0", "")])

    def test_both_in_one_host(self) -> None:
        text = "Host a\n  ConnectTimeout none\n  ConnectTimeout 5\n  ConnectTimeout 6\n"
        self.assertEqual(self.rows(text, "a"), {"Connect timeout": ("none", "ignored, ssh uses 5, see line 3")})
        self.t.send("\x1b", "q quit")
        self.assertEqual([status for _, _, status in screens.preview(self.t)], ["ignored, ssh uses 5, see line 3", "", "ignored, see line 3"])

    def test_fix_for_both_in_one_host(self) -> None:
        self.rows("Host a\n  ConnectTimeout none\n  ConnectTimeout 5\n", "a")
        self.t.send("\x1b", "q quit")
        self.t.send("p", "does nothing")
        self.t.send("f", "Removed the ignored line")  # 0 would change what it does now

    def test_a_none_with_nothing_behind_it(self) -> None:
        self.assertEqual(self.rows("Host a\n  ConnectTimeout none\n", "a"), {"Connect timeout": ("none", "")})
        self.t.send("\x1b", "q quit")
        self.assertNotIn("problem", self.t.redraw())

    def test_a_host_its_own_line_leaves_out(self) -> None:
        got = self.rows("Host a !a\n  Port 5\n  IdentityFile /k/one\n\nHost *\n  User x\n", "a")
        out = "ignored, !a leaves it out"
        self.assertEqual((got["Port"], got["User"]), (("5", out), ("x", "")))
        self.assertTrue(got["Private keys"][1].startswith(out))
        self.t.send("\x1b", "q quit")
        self.t.send("p", "doesn't apply to a")

    MATCH = "Host a\n  Port 5\n\nMatch {}\n  Port 6\n  User m\n  IdentityFile /k/m\n\nHost *\n  User x\n  ConnectTimeout 5\n"

    def test_what_a_match_may_change(self) -> None:
        got = self.rows(self.MATCH.format("user root"), "a")
        self.assertEqual(got, {"Port": ("5", ""), "User": ("x", "not certain, see line 6"), "Connect timeout": ("5", ""),
                               "Private keys": ("", "not certain, see line 7")})
        self.t.send("/user\r", "sets User m if its Match applies. l goes there.")
        self.assertEqual(self.t.redraw().count(" l goes "), 1)
        self.t.send("l", "User: go to")  # it could be either
        for place in "Defaults on line 10: x", "Match user root on line 6: m":
            self.assertIn(place, self.t.redraw())
        self.t.send("\x1b", "Esc back")
        self.t.send("/private\rl", "This is line 7")

    def test_a_match_for_somebody_else(self) -> None:
        for other in "originalhost b*", "host b,c user root":
            with self.subTest(other):
                self.assertEqual(self.rows(self.MATCH.format(other), "a")["User"], ("x", ""))
        got = self.rows("Host a\n  HostName b.lan\n" + self.MATCH.format("host b.lan"), "a")
        self.assertEqual(got["User"], ("x", "not certain, see line 8"), "it goes by the address")

    def test_includes_only_ssh_can_find(self) -> None:
        for name in "f[1-3]", "%h":
            with self.subTest(name):
                got = self.rows(f"Host a\n  Port 5\n\nHost *\n  Include {self.top}/{name}\n  User x\n", "a", f1="User one\n")
                self.assertEqual((got["Port"], got["User"], got["Address"]),
                                 (("5", ""), ("x", "not certain, see line 5"), ("", "not certain, see line 5")))

    def test_a_file_behind_a_match(self) -> None:
        got = self.rows(f"Host b\n  Port 1\n\nMatch all\n  Include {self.top}/more\n", "a", more="Host a\n  Port 5\n")
        self.assertEqual(got["Port"], ("5", f"not certain, see line 5 of {self.top}/config".replace(self.top, "~")))

    def test_a_none_in_another_file_takes_the_jump_away(self) -> None:
        self.rows(f"Include {self.top}/more\n\nHost a\n  ProxyJump j1\n  ProxyCommand x1\n", "a", more="ProxyJump none\n")
        self.t.send("\x1b", "q quit")
        self.t.send("p", "Problems")
        self.assertEqual("Proxy command x1 is ignored" in self.t.redraw(), not m.none_lets_by())

    def test_the_same_wildcard_with_an_include_in_it(self) -> None:
        text = f"Host *.lan\n  Port 5\n\nHost *.lan\n  Include {self.top}/more\n  IdentityFile /k/one\n  User x\n"
        got = self.rows(text, "*.lan", more="User more\n")
        self.assertEqual((got["User"], got["Private keys"]), (("more", ""), ("one", "")))

    def test_a_match_that_takes_the_winner_away(self) -> None:
        got = self.rows("Match user root\n  ProxyJump none\n\nHost a\n  ProxyJump j1\n\nHost a*\n  ProxyCommand x\n", "a*")
        self.assertEqual(got["Proxy command"], ("x", "not certain, see line 2"))
        got = self.rows("Match user root\n  ProxyJump none\n\nHost a\n  ProxyJump j1\n  ProxyCommand x\n", "a")
        self.assertEqual(got["Proxy command"], ("x", "not certain, see line 2"))

    def test_a_file_that_a_match_reads_first(self) -> None:
        more, text = "Host a\n  User x\n  Port 5\n", f"Match user root\n  Include {self.top}/more\n\nHost *\n  User top\n  Include {self.top}/more\n"
        got = self.rows(text, "a", more=more)
        self.assertEqual((got["User"], got["Port"]), (("x", "not certain, see line 5 of ~/config"), ("5", "")))
        self.t.send("/user\r", "sets User top, and that counts unless a Match leads here first. l goes there.")
        self.t.send("l", "This is line 5")
        got = self.rows(text.replace("  User top\n", "").replace("\n\n", "\n  User top\n\n"), "a", more=more)  # the Match has both
        self.assertEqual((got["User"], got["Port"]), (("x", "not certain, see line 3 of ~/config"), ("5", "")))

    def test_the_same_wildcard_in_two_places(self) -> None:
        got = self.rows(f"Include {self.top}/team\n\nHost *.lan\n  User x\n", "*.lan", team="Host *.lan\n  User team\n  Port 5\n")
        self.assertEqual((got["User"], got["Port"]), (("x", "ignored, see line 2 of ~/team"), ("5", "")))

    def test_a_jump_behind_a_none(self) -> None:
        """That one doesn't count in any ssh, so it can't take the place of a command either."""
        text = "ProxyJump none\n\nHost a\n  Port 5\n\nHost a*\n  ProxyJump j1\n\nHost *\n  ProxyCommand x1\n"
        got, uses = self.rows(text, "a"), m.none_lets_by()
        self.assertEqual((got["Jump through"], got.get("Proxy command")), (("none", ""), ("x1", "") if uses else None))

    def test_several_marked(self) -> None:
        self.rows("Host a\n  ConnectTimeout none\n\nHost b\n  ConnectTimeout none\n\nMatch user q\n  User m\n\nHost *\n  ConnectTimeout 5\n", "a")
        self.t.send("\x1b", "q quit")
        self.t.send("*", "2 marked")
        self.t.send("e", "Esc back")
        got = {r.label: (r.value, r.status) for r in screens.form(self.t)[1]}
        self.assertEqual((got["Connect timeout"], got["User"]), (("none", "ignored on 2"), ("", "not certain on 2")))

    @since(7, 8)
    def test_small_and_large_say_the_same(self) -> None:
        """A small window cuts off details, but never says something else."""
        folder = self.top + "/tree"
        config = f"{folder}/config"
        Tree(folder, random.Random(7), MORE, 0.2)
        os.makedirs(folder + "/bin")
        t = Tui(config, folder, folder + "/bin")
        self.addCleanup(t.close)
        t.wait_for("q quit")
        t.send("e", "Esc back")
        small = [row for _, row, _ in screens.walk(t)]
        t.resize(120, 170)
        large = screens.form(t)[1]
        self.assertEqual([r.label for r in small], [r.label for r in large])
        for a, b in zip(small, large):
            whole = f"{b.value}, from {b.where}  {b.status}" if b.where else f"{b.value}  {b.status}"
            part = (f"{a.value}, from {a.where}" if a.where else a.value).rstrip("~")
            self.assertTrue(whole.startswith(part) and b.status.startswith(a.status), (a, b))


class RandomTests(ScreenCase):
    @since(7, 8)
    def test_random_screens(self) -> None:
        first = int(os.environ.get("FIRST", 0))
        for seed in range(first, first + int(os.environ.get("SEEDS", 4))):
            with self.subTest(seed):
                self.assertEqual(self.look(seed, 0), [])

    @since(7, 8)
    def test_random_screens_with_a_match(self) -> None:
        first = int(os.environ.get("FIRST", 0))
        for seed in range(first, first + int(os.environ.get("SEEDS", 4))):
            with self.subTest(seed):
                self.assertEqual(self.look(seed, 0.3), [])


if __name__ == "__main__":
    unittest.main()
