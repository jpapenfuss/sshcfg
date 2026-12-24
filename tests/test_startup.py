import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from helpers import STUB, doc, fake_ssh, load, write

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


class StartupCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.bin = os.path.join(self.dir, "bin")

    def ssh(self, script):
        fake_ssh(self.bin, script)
        patch = mock.patch.dict(os.environ, PATH=self.bin + ":/usr/bin:/bin")
        patch.start()
        self.addCleanup(patch.stop)

    def calls(self):
        with open(os.path.join(self.bin, "ssh.calls")) as f:
            return f.read().splitlines()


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
    def test_all_known_takes_one_call(self):
        self.ssh(f'echo "$@" >> "$0.calls"\nexec {REAL} "$@"\n')
        known = [f for f in m.FIELDS if f.key != "usekeychain"]  # only Apple has that one
        self.assertEqual(m.unsupported(known), set())
        self.assertEqual(len(self.calls()), 1)

    def test_upstream_ssh(self):
        for bad in ("UseKeychain=*", "UseKeychain=*|HostName=*|ControlPersist=*"):
            with self.subTest(bad):
                self.ssh(PICKY.format(bad=bad, real=REAL))
                want = {b.split("=")[0].lower() for b in bad.split("|")}
                self.assertEqual(m.unsupported(m.FIELDS) - {"usekeychain"}, want - {"usekeychain"})
                self.assertIn("usekeychain", m.unsupported(m.FIELDS))
        for call in self.calls():
            self.assertIn("-F /dev/null", call)

    def test_bad_value_doesnt_mask_a_bad_option(self):
        # an ssh that dislikes one of our sample values still knows the option
        self.ssh('case "$*" in *Port=*) echo "Bad number" >&2; exit 255;; esac\n'
                 + PICKY.format(bad="UseKeychain=*", real=REAL))
        self.assertEqual(m.unsupported(m.FIELDS), {"usekeychain"})

    def test_hung_ssh_costs_one_timeout(self):
        self.ssh("exec sleep 5\n")
        start = time.monotonic()
        with mock.patch.object(m, "SSH_TIMEOUT", 0.3):
            self.assertEqual(m.unsupported(m.FIELDS), set())
        self.assertLess(time.monotonic() - start, 2)


class CheckConfigTests(StartupCase):
    TEXT = "".join(f"Host h{i}\n  ControlPath ~/%C\n" for i in range(24))

    def check(self):
        return m.check_config(write(os.path.join(self.dir, "c"), self.TEXT), doc(self.TEXT))

    def test_every_host_gets_checked(self):
        self.ssh('echo "$@" >> "$0.calls"\n')
        self.assertEqual(self.check(), [])
        self.assertEqual({c.split()[-1] for c in self.calls()}, {"sshcfg-check"} | {f"h{i}" for i in range(24)})

    def test_hosts_overlap(self):
        self.ssh("sleep 0.2\n")
        start = time.monotonic()
        self.assertEqual(self.check(), [])
        self.assertLess(time.monotonic() - start, 3)  # 5s one by one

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
        start = time.monotonic()
        with mock.patch.object(m, "SSH_TIMEOUT", 0.5), self.assertRaises(m.NotChecked):
            self.check()
        self.assertLess(time.monotonic() - start, 2)


if __name__ == "__main__":
    unittest.main()
