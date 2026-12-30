from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from itertools import accumulate
from typing import Any
from unittest import mock

from helpers import STUB, doc, fake_ssh, load, since, write
from test_rejected import AppCase

m = load()

REAL = shutil.which("ssh")

# what upstream says to an option only Apple has, and like upstream it stops there
PICKY = """\
echo "$@" >> "$0.calls"
for a; do
  case "$a" in {bad})
    name=$(echo "${{a%%=*}}" | tr A-Z a-z)
    echo "command-line: line 0: Bad configuration option: $name" >&2
    exit 255;;
  esac
done
exec {real} "$@"
"""

OVERLAP = 'echo + >> "$0.calls"\nsleep 0.2\necho - >> "$0.calls"\n'  # see at_once()


class StartupCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.bin = os.path.join(self.dir, "bin")

    def ssh(self, script: str) -> None:
        """Put an ssh running script first in PATH for this test."""
        fake_ssh(self.bin, script)
        patch = mock.patch.dict(os.environ, PATH=self.bin + ":/usr/bin:/bin")
        patch.start()
        self.addCleanup(patch.stop)

    def calls(self, program: str = "ssh") -> list[str]:
        with open(os.path.join(self.bin, program + ".calls")) as f:
            return f.read().splitlines()

    def at_once(self, program: str = "ssh") -> int:
        """The most of them that ran side by side. For a script that's OVERLAP."""
        return max(accumulate(1 if c == "+" else -1 for c in self.calls(program)))


class HarnessTests(StartupCase):
    def test_fake_ssh_is_never_a_new_executable(self):
        fake_ssh(self.bin)
        self.assertEqual(os.path.realpath(os.path.join(self.bin, "ssh")), STUB)

    def test_own_ssh_leaves_the_stub_alone(self):
        with open(STUB) as f:
            before = f.read()
        fake_ssh(self.bin)
        write(os.path.join(self.bin, "ssh"), "x")
        with open(STUB) as f:
            self.assertEqual(f.read(), before)


class UnsupportedTests(StartupCase):
    @since(8, 6)
    def test_all_known_takes_one_call(self):
        self.ssh(f'echo "$@" >> "$0.calls"\nexec {REAL} "$@"\n')
        known = [f for f in m.FIELDS if f.key != "usekeychain"]  # only Apple has that one
        self.assertEqual(m.unsupported(known), set())
        self.assertEqual(len(self.calls()), 1)

    @since(8, 6)
    def test_upstream_ssh(self):
        for bad in ("UseKeychain=*", "UseKeychain=*|HostName=*|ControlPersist=*"):
            with self.subTest(bad):
                self.ssh(PICKY.format(bad=bad, real=REAL))
                want = {b.split("=")[0].lower() for b in bad.split("|")}
                self.assertEqual(m.unsupported(m.FIELDS) - {"usekeychain"}, want - {"usekeychain"})
                self.assertIn("usekeychain", m.unsupported(m.FIELDS))
        for call in self.calls():
            self.assertIn("-F /dev/null", call)

    @since(8, 6)
    def test_bad_value_doesnt_mask_a_bad_option(self):
        # an ssh that dislikes one of our sample values still knows the option
        self.ssh('case "$*" in *Port=*) echo "Bad number" >&2; exit 255;; esac\n'
                 + PICKY.format(bad="UseKeychain=*", real=REAL))
        self.assertEqual(m.unsupported(m.FIELDS), {"usekeychain"})

    def test_hung_ssh_costs_one_timeout(self):
        self.ssh("exec sleep 5\n")
        with mock.patch.object(m, "SSH_TIMEOUT", 0.3), mock.patch.object(m, "_ssh_g", wraps=m._ssh_g) as asked:
            self.assertEqual(m.unsupported(m.FIELDS), set())
        self.assertEqual(len(asked.call_args_list), 1)


class CheckConfigTests(StartupCase):
    TEXT = "".join(f"Host h{i}\n  ControlPath ~/%C\n" for i in range(24))

    def check(self) -> list[m.Problem]:
        return m.check_config(write(os.path.join(self.dir, "c"), self.TEXT), doc(self.TEXT))

    def test_every_host_gets_checked(self):
        self.ssh('echo "$@" >> "$0.calls"\n')
        self.assertEqual(self.check(), [])
        # they're all alike, so a few tell about the rest
        self.assertEqual({c.split()[-1] for c in self.calls()}, {"sshcfg-check"} | {f"h{i}" for i in range(m.ALIKE)})

    def test_every_host_once_theres_trouble(self):
        self.ssh('echo "$@" >> "$0.calls"\ncase "$*" in *h3) echo no h3 >&2; exit 1;; esac\n')
        self.assertEqual([p.text for p in self.check()], ["no h3"])
        self.assertEqual(len({c.split()[-1] for c in self.calls()}), 25)

    def test_only_the_ones_that_are_alike(self):
        def hosts(text: str) -> int:
            return len(m.token_hosts([doc(text)], 8))
        same = "".join(f"Host h{i}\n  HostName %h.x\n  Port {i + 1}\n" for i in range(20))
        self.assertEqual(hosts(same), 8)
        self.assertEqual(hosts(same + "Host odd\n  HostName %h.%z\nHost h15\n  User ${X}\n"), 10)
        fork = "".join(f"Host f{i}\n  HostName %h.x\n  ForkAfterAuthentication no\n" for i in range(9))
        self.assertEqual(hosts(fork + "Host g\n  HostName %h.x\n  ForkAfterAuthentication yes\n"), 9)
        self.assertEqual(hosts(same + "Match user x\n  Port 1\n"), 20)

    def test_hosts_overlap(self):
        self.ssh(OVERLAP)
        self.assertEqual(self.check(), [])
        self.assertGreater(self.at_once(), 1)

    def test_errors_come_in_file_order(self):
        # h3 fails last but comes first
        self.ssh('case "$*" in *h3) sleep 0.5; echo no h3 >&2; exit 1;; *h4|*h20) echo no >&2; exit 1;; esac\n')
        self.assertEqual([p.text for p in self.check()], ["no h3", "no"])

    def test_error_before_a_hang_wins_and_after_it_doesnt(self):
        script = 'case "$*" in *h{}) echo no >&2; exit 1;; *h4) exec sleep 5;; esac\n'
        with mock.patch.object(m, "SSH_TIMEOUT", 1):
            self.ssh(script.format(3))
            self.assertEqual([p.text for p in self.check()], ["no"])
            self.ssh(script.format(5))
            with self.assertRaises(m.NotChecked):
                self.check()

    def test_all_hung_costs_one_timeout(self):
        self.ssh('case "$*" in *sshcfg-check) exit 0;; esac\nexec sleep 5\n')
        with mock.patch.object(m, "SSH_TIMEOUT", 0.5), mock.patch.object(m, "_judge", wraps=m._judge) as asked, \
                self.assertRaises(m.NotChecked):
            self.check()
        self.assertLessEqual(len(asked.call_args_list), 1 + m.AT_ONCE)  # the first look, then one batch


class BigConfigTests(AppCase):
    """Counts work instead of time, a busy machine can't fail these."""
    N = 600  # more than re keeps compiled
    TEXT = "Port 1\nTag t\n\nHost gate\n\n" + "".join(
        f"Host h{i}\n  ProxyJump gate\n  Ciphers a\n  MACs b\n\n" for i in range(N)) + "Host *\n  User u\n"

    def counted(self, owner: Any, name: str) -> Any:
        return mock.patch.object(owner, name, autospec=True, side_effect=getattr(owner, name))

    def test_opening_a_form_reads_the_config_a_few_times_not_per_option(self):
        app = self.app(self.TEXT)
        app.hidden, app.scr = set(), mock.Mock(**{"getmaxyx.return_value": (24, 80)})
        app.dim = app.warn = app.good = app.bad = 0
        app.changed = None
        app.menu = lambda items, *_: seen.append(items) or (0, m.ESC)
        last = app.doc.blocks()[-2]
        for index, alias in ((last.index, last.patterns[0]), (None, None)):
            seen = []
            with self.subTest(alias), self.counted(m.Document, "blocks") as blocks, \
                    self.counted(m, "applies") as applies, mock.patch.object(m, "system_config", lambda: None):
                app.edit_block(app.doc, index, alias)
                self.assertGreater(len(seen[0]), len(m.FIELDS))
                self.assertLess(blocks.call_count, 6)
                self.assertLess(applies.call_count, 2 * self.N)

    def test_plain_aliases_need_no_regex(self):
        blocks = doc(self.TEXT).blocks()
        with self.counted(m.re, "fullmatch") as fullmatch:
            self.assertEqual([b.index for b in blocks if m.applies(b, "h7")], [0, 9, self.N + 2])
        self.assertLess(fullmatch.call_count, 5)

    def test_renaming_a_busy_bastion_reads_the_config_a_few_times(self):
        app = self.app(self.TEXT)
        app.prompt, app.confirm = lambda *_: "door", lambda *_: "y"
        with self.counted(m.Document, "blocks") as blocks:
            app.edit_patterns(1)
        self.assertEqual(app.doc.to_bytes().count(b"ProxyJump door\n"), self.N)
        self.assertLess(blocks.call_count, 40)

    def test_relevant_blocks_give_the_same_answers(self):
        d = doc("User top\n\nHost a b\n  Port 1\n\nHost c\n  Port 9\n\nHost a* !ab\n  Port 2\n  User x\n"
                "  IdentityFile k\n\nMatch user q\n  Port 3\n\nHost *\n  Port 4\n  IdentityFile l\n")
        for block in d.blocks():
            for alias in ("a", "ab", "b", "c", None):
                few = m.relevant(d.blocks(), block, alias)
                for key in ("port", "user", "identityfile", "ciphers"):
                    with self.subTest(block=block.index, alias=alias, key=key):
                        self.assertIs(m.find_shadow(d, block, key, alias, few), m.find_shadow(d, block, key, alias))
                        self.assertEqual(m.inherited(d, block, key, alias, few), m.inherited(d, block, key, alias))


class ManyKeysTests(StartupCase):
    def test_fingerprints_overlap_and_stay_with_their_key(self):
        self.ssh("")
        os.symlink(STUB, os.path.join(self.bin, "ssh-keygen"))
        write(os.path.join(self.bin, "ssh-keygen.sh"), OVERLAP + 'echo "256 $(cat "$2") me (ED25519)"\n')
        names = [f"k{i:02}" for i in range(16)]
        for name in names:
            write(os.path.join(self.dir, "keys", name), "-----BEGIN OPENSSH PRIVATE KEY-----\n")
            write(os.path.join(self.dir, "keys", name + ".pub"), f"print-{name}")
        keys = m.find_keys(os.path.join(self.dir, "keys"))
        self.assertGreater(self.at_once("ssh-keygen"), 1)
        self.assertEqual([(k.name, k.info) for k in keys], [(n, f"ED25519 print-{n}") for n in names])


if __name__ == "__main__":
    unittest.main()
