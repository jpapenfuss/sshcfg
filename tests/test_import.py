"""Hosts from ssh commands: pasted ones and the ones in shell history."""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from typing import Iterable
from unittest import mock

from helpers import Tui, doc, load, since, write
from test_edit import EditCase
from test_ui import CONFIG

m = load()
AWS = ("ssh -i ~/.ssh/work.pem -p 2222 -J bastion -L 8080:localhost:80 -o ServerAliveInterval=30 "
       "ubuntu@ec2-1-2-3-4.compute.amazonaws.com")
KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\n"
PASTE = "\x1b[200~{}\x1b[201~"


def options(text: str) -> dict[str, list[str]]:
    return m.read_command(text).options


class ReadTests(unittest.TestCase):
    def test_the_whole_thing(self):
        self.assertEqual(options(AWS), {
            "hostname": ["ec2-1-2-3-4.compute.amazonaws.com"], "user": ["ubuntu"], "port": ["2222"],
            "identityfile": ["~/.ssh/work.pem"], "proxyjump": ["bastion"], "localforward": ["8080 localhost:80"],
            "serveraliveinterval": ["30"]})
        self.assertEqual(m.read_command(AWS).dropped, [])

    def test_logins_without_ssh(self):
        for text, want in (("deploy@10.0.0.5:2222", ("10.0.0.5", "deploy", "2222")),
                           ("h:22", ("h", None, "22")), ("10.0.0.5 -p 22", ("10.0.0.5", None, "22")),
                           ("ssh://jo@h:23/", ("h", "jo", "23")), ("jo@corp@h", ("h", "jo@corp", None)),
                           ("jo@[2001:db8::1]:22", ("2001:db8::1", "jo", "22")), ("jo@fe80::1", ("fe80::1", "jo", None)),
                           ("$ ssh jo@h", ("h", "jo", None)), ("TERM=xterm /usr/bin/ssh h", ("h", None, None))):
            got = options(text)
            self.assertEqual(tuple(got.get(k, [None])[0] for k in ("hostname", "user", "port")), want, text)

    def test_not_a_command(self):
        for text in ("", "ssh", "web1", "10.0.0.5", "fe80::1", "%h.x", "a b", "h-p 22", "-p 22", "it's", "https://h/",
                     "8080 localhost:80", "8080:localhost:80", "jo:pw@h", "sshfs jo@h", "https://h:8443"):
            self.assertIsNone(m.read_command(text), text)

    def test_flags(self):
        for flags, want in (("-A", {"forwardagent": ["yes"]}), ("-a", {"forwardagent": ["no"]}),
                            ("-C4", {"compression": ["yes"], "addressfamily": ["inet"]}),
                            ("-6", {"addressfamily": ["inet6"]}), ("-N -D 1080", {"SessionType": ["none"], "dynamicforward": ["1080"]}),
                            ("-T", {"requesttty": ["no"]}), ("-t", {"requesttty": ["yes"]}),
                            ("-tt", {"requesttty": ["force"]}), ("-X", {"forwardx11": ["yes"]}),
                            ("-Y", {"forwardx11": ["yes"], "ForwardX11Trusted": ["yes"]}),
                            ("-l jo", {"user": ["jo"]}), ("-ljo", {"user": ["jo"]}),
                            ("-Cp23", {"compression": ["yes"], "port": ["23"]}),
                            ("-D 1080 -D*:1081", {"dynamicforward": ["1080", "*:1081"]}),
                            ("-R 9000:localhost:3000 -R 9001", {"remoteforward": ["9000 localhost:3000", "9001"]}),
                            ("-L 127.0.0.1:1:[::1]:2", {"localforward": ["127.0.0.1:1 [::1]:2"]}),
                            ("-L 1:/var/run/x.sock", {"localforward": ["1 /var/run/x.sock"]}),
                            ("-L /a:/b", {"localforward": ["/a /b"]}),
                            ("-i a -i b", {"identityfile": ["a", "b"]}),
                            ("-i 'my key'", {"identityfile": ["my key"]}), ("-i my\\ key", {"identityfile": ["my key"]}),
                            ("-o 'Port 23' -o user=jo", {"port": ["23"], "user": ["jo"]}),
                            ('-o "ProxyCommand=nc -x \'a b\' %h %p"', {"proxycommand": ["nc -x 'a b' %h %p"]}),
                            ("-J a,b:23 -o ProxyCommand=x", {"proxyjump": ["a,b:23"]}),
                            ("-o Ciphers=aes128-ctr -c x", {"Ciphers": ["x"]}),
                            ("-g -M -S ~/s", {"GatewayPorts": ["yes"], "controlmaster": ["yes"], "controlpath": ["~/s"]})):
            for text in (f"ssh {flags} h", f"ssh h {flags}"):
                self.assertEqual(options(text), {"hostname": ["h"], **want}, text)

    @since(8, 6)
    def test_ssh_takes_what_we_write(self):
        text = ("ssh -4ACNtt -p 23 -l jo -i '/a b/k' -J b1,jo@b2:22 -L 1:h:80 -L /a:/b -L [::1]:2:h:80 -R 3 "
                "-R '*:4:h:5' -D 6 -Y -g -c aes128-ctr -m hmac-sha2-256 -b 1.2.3.4 -S '/s %C' -o SetEnv='A=\"x y\" B=2' "
                "-o LogLevel=ERROR fe80::1%en0")
        d = doc("Host *\n  Port 1\n")
        m.add_login(d, "x", options(text))
        with tempfile.NamedTemporaryFile() as f:
            f.write(d.to_bytes())
            f.flush()
            run = subprocess.run(["ssh", "-G", "-F", f.name, "--", "x"], stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        for want in ("hostname fe80::1%en0", "port 23", "user jo", "identityfile /a b/k", "proxyjump b1,jo@b2:22",
                     "localforward /a /b", "forwardagent yes", "requesttty force", "setenv A=x y", "loglevel ERROR"):
            self.assertIn(want + "\n", run.stdout.replace('"', ""))

    def test_several_at_once_like_one_by_one(self):
        logins = {"lost": {"hostname": ["lost.example.com"], "user": ["jo"]}, "b5": {}, "zed": {"hostname": ["z"]},
                  "srv5": {"identityfile": ["~/.ssh/a", "~/.ssh/b"], "port": ["23"]}, "b9": {"HostName": ["x y"]}}
        for text in ("", "Host a\n", "Host a\n  Port 1\n\nHost srv*\n  User w\n\n# shared\nHost *\n  User me\n",
                     "Host a\r\n\r\nMatch user x\r\n  Port 2\r\n", "Host srv*\nHost b* !b9",  # no line ending
                     "\tHost a\n\t# note\n\n# about z\nHost z*\n"):
            one, all = doc(text), doc(text)
            for alias, options in logins.items():
                m.add_login(one, alias, options)
            m.add_logins(all, logins)
            self.assertEqual(all.to_bytes(), one.to_bytes(), text)

    def test_several_at_once_stop_at_a_bad_one(self):
        for bad, said in (("a", "a is already on line 1"), ("x*", "can't contain *")):
            d = doc("Host a\n")
            with self.assertRaises(ValueError) as e:
                m.add_logins(d, {"new": {"port": ["1"]}, bad: {}, "more": {}})
            self.assertIn(said, str(e.exception))
            self.assertEqual(d.to_bytes(), b"Host a\n\nHost new\n    Port 1\n")

    def test_no_place_in_a_config(self):
        login = m.read_command("ssh -vvf -F x h -p 23 tail -f 'my log' | grep $X")
        self.assertEqual(login.options, {"hostname": ["h"], "port": ["23"]})
        dropped = " ".join(login.dropped)
        for word in ("-v ", "-f ", "-F ", "after the alias", "|"):
            self.assertIn(word, dropped)
        self.assertNotIn("my log", dropped)  # could hold anything

    def test_command_with_shell_things_in_it(self):
        for text in ("ssh h ls *.log $X", "ssh h 'a; b'", "ssh h -- `x`", "ssh h && ssh k", "ssh h 2>/dev/null", "ssh h # x"):
            self.assertEqual(options(text), {"hostname": ["h"]}, text)
        self.assertEqual(m.read_command("ssh h -p 23 2>/dev/null").dropped, m.read_command("ssh h >x").dropped)

    def test_continued_line(self):
        self.assertEqual(options("ssh -p 23 \\\n  jo@h"), options("ssh -p 23 jo@h"))

    def test_only_the_shell_knows(self):
        for text in ("ssh $H", "ssh jo@${H}", 'ssh "$H"', "ssh `x`", "ssh $(x)", "ssh h*", "ssh -i ~/k-? h",
                     "ssh web{1,2}", "ssh -p $P h", "ssh h{1..3}"):
            with self.assertRaisesRegex(ValueError, "shell", msg=text):
                m.read_command(text)
        self.assertEqual(options("ssh '-i$k' h")["identityfile"], ["$k"])

    def test_cant_use(self):
        for text, why in (("ssh -p x h", "port"), ("ssh -p 70000 h", "port"), ("ssh -p 22 h:23", "two ports"),
                          ("ssh -v", "no server"), ("ssh user@<ip>", "server"), ("ssh -p", "-p"), ("ssh -L 80 h", "-L"),
                          ("ssh -Z h", "-Z"), ("ssh jo:pw@h", "password"), ("sshpass -p x ssh h", "password"),
                          ("ssh 'h", "quote"), ("ssh -O exit h", "-O"), ("ssh -- -h", "server"), ("ssh -o Port h", "-o"),
                          ("ssh -o 'Host x' h", "-o"), ("scp a b", "server"), ("scp a:x b:y", "two servers"),
                          ("ssh -o 'User=a b' h", "more than one"), ("ssh -J a -J b h", "-J twice"), ("scp -J a -J a f h:", "-J twice"),
                          ("ssh -o 'User=\"a;b\"' h", "User can't"), ("ssh -l '' h", "-l")):
            with self.assertRaisesRegex(ValueError, why, msg=text):
                m.read_command(text)

    def test_port_with_zeros_in_front(self):
        for text in ("ssh -p 022 h", "ssh h:0022", "ssh -o Port=022 h", "ssh -p 022 h:22", "sftp -P 022 h"):
            self.assertEqual(options(text), {"hostname": ["h"], "port": ["22"]}, text)

    def test_copy_id_without_a_key(self):
        want = {"hostname": ["h.example.com"], "user": ["u"]}
        self.assertEqual(options("ssh-copy-id -i u@h.example.com"), want)
        self.assertEqual(options("ssh-copy-id -i -p 23 u@h.example.com"), {**want, "port": ["23"]})

    def test_prompts_come_along(self):
        for prompt in ("$ ", "u@mac ~ % ", "\u279c  ~ ", "root@box:~# ", "~/src \u276f "):
            self.assertEqual(options(prompt + "ssh u@h.example.com"), {"hostname": ["h.example.com"], "user": ["u"]}, prompt)
        for text in ("make deploy # ssh root@1.2.3.4", "cat x > ssh notes"):
            self.assertIsNone(m._COMMAND.fullmatch(text))

    def test_comment_is_no_prompt(self):
        for text, want in (("ssh -p 2222 me@host.example.com   # ssh to prod", "me@host.example.com:2222"),
                           ("ssh me@prod1 # ssh key was rotated", "me@prod1"),
                           ("ssh -i ~/.ssh/work db1 # ssh as deploy next time", "db1"),
                           ("scp f me@host:/tmp/ # scp again later", "me@host"),
                           ("LC_ALL=C /usr/bin/sftp me@h:x # ssh works too", "me@h"),
                           ("u@mac ~ % ssh me@prod1 # ssh key was rotated", "me@prod1")):
            self.assertEqual(m.read_command(text).text, want, text)

    def test_friends(self):
        self.assertEqual(options("scp -rP 23 -i k *.txt jo@h:/a/*"),
                         {"hostname": ["h"], "user": ["jo"], "port": ["23"], "identityfile": ["k"]})
        self.assertEqual(options("scp -p h:x ./a:b"), {"hostname": ["h"]})
        self.assertEqual(options("sftp -P 23 jo@h:dir"), {"hostname": ["h"], "user": ["jo"], "port": ["23"]})
        self.assertEqual(options("ssh-copy-id -i ~/.ssh/k.pub -p 23 h"),
                         {"hostname": ["h"], "port": ["23"], "identityfile": ["~/.ssh/k"]})

    def test_text_shows_the_user_as_typed(self):
        for fills, typed in ((True, "a%b"), (False, "a%b"), (False, "a%%b")):
            with mock.patch.object(m, "user_fills_in", return_value=fills):
                login = m.read_command(f"ssh '{typed}@h'")
                self.assertEqual(login.options["user"], ["a%%b" if fills else typed])
                self.assertEqual(login.text, f"{typed}@h")

    def test_address_given_as_an_option(self):
        login = m.read_command("ssh -o HostName=10.0.0.1 web")
        self.assertEqual((login.name, login.options), ("web", {"hostname": ["10.0.0.1"]}))


class AliasTests(unittest.TestCase):
    def suggest(self, host: str, taken: Iterable[str] = (), config: str = "") -> str:
        """The alias a new host gets, which has to be a valid one."""
        alias = m.suggest_alias(doc(config), m.read_command(f"ssh '{host}'"), set(taken))
        self.assertIsNone(m.alias_error(alias))
        return alias

    def test_names(self):
        for host, want in (("ec2-1-2-3-4.compute.amazonaws.com", "ec2-1-2-3-4"), ("web1.example.com", "web1"),
                           ("www.example.com", "example"), ("example.com", "example"), ("nas", "nas"),
                           ("10.0.0.5", "host-10-0-0-5"), ("fe80::1%en0", "host-fe80-1"), ("\u00fcber.de", "ber"),
                           ("\u65e5\u672c.jp", "host"), ("My_Box.lan", "my_box")):
            self.assertEqual(self.suggest(host), want)

    def test_taken(self):
        self.assertEqual(self.suggest("web1.prod.example.com", ["web1"]), "web1-prod")
        self.assertEqual(self.suggest("web1.prod.example.com", ["web1", "web1-prod"]), "web1-2")
        self.assertEqual(self.suggest("nas", ["nas", "nas-2"]), "nas-3")

    def test_wildcard_settings_still_apply(self):
        self.assertEqual(self.suggest("a.corp.lan", config="Host *.corp.lan\n  User x\n"), "a.corp.lan")

    def test_given_a_name(self):
        self.assertEqual(m.suggest_alias(doc(""), m.read_command("ssh -o HostName=1.2.3.4 web"), set()), "web")


class FindTests(unittest.TestCase):
    CONFIG = ("Host web1\n  HostName 10.0.0.5\n  User deploy\n  Port 2222\n"
              "Host db.x\nHost git\n  HostName %h.x\nHost me\n  HostName me.x\nHost *\n  User top\n")

    def find(self, text: str) -> str | None:
        """The host that a command already leads to, None if there's none."""
        d = doc(self.CONFIG)
        row = m.find_login(m.host_rows(d, []), m.read_command(text))
        return row and row.alias

    def test_find(self):
        for text, want in (("deploy@10.0.0.5:2222", "web1"), ("ssh -p 2222 10.0.0.5", "web1"), ("ssh web1", "web1"),
                           ("ssh root@web1 -v", "web1"), ("root@10.0.0.5:2222", None), ("deploy@10.0.0.5", "none"),
                           ("ssh DB.x", "db.x"), ("ssh git.x", "git"), ("top@me.x", "me"), ("jo@me.x", None)):
            self.assertEqual(self.find(text), None if want == "none" else want, text)

    def test_where_a_row_leads(self):
        rows = m.host_rows(doc("Host Git\n  HostName %h.X\nHost lit\n  HostName a%%h\nHost plain\n"), [])
        self.assertEqual([m.leads_to(r) for r in rows], ["git.x", "a%%h", "plain"])  # as the config has it, %% and all

    def test_jump_has_to_agree(self):
        # 10.0.0.5 behind a bastion is another machine than 10.0.0.5 around here
        for jump, text, want in (("", "ssh -J bast 10.0.0.5", None), ("ProxyJump none", "ssh -J bast 10.0.0.5", None),
                                 ("ProxyJump bast", "ssh -J bast 10.0.0.5", "web"),
                                 ("ProxyJump other", "ssh -J bast 10.0.0.5", None),
                                 ("ProxyJump other", "ssh 10.0.0.5", "web"), ("", "ssh -J none 10.0.0.5", "web")):
            rows = m.host_rows(doc(f"Host web\n  HostName 10.0.0.5\n  {jump}\n"), [])
            row = m.find_login(rows, m.read_command(text))
            self.assertEqual(row and row.alias, want, (jump, text))


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.realpath(tmp.name)
        env = {"HOME": self.home, "HISTFILE": "", "ZDOTDIR": "", "XDG_DATA_HOME": "", "SHELL": "/bin/zsh"}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, name: str, text: str | bytes) -> str:
        """Write a file in the home folder. Returns its path."""
        return write(os.path.join(self.home, name), text)

    def texts(self) -> list[str]:
        """The commands it finds in the shell history, best first."""
        return [f.login.text for f in m.read_history(m.history_files())[0]]

    def test_files(self):
        self.assertEqual(m.history_files(), [])
        z = self.put(".zsh_history", "")
        os.symlink(z, os.path.join(self.home, ".bash_history"))
        os.mkfifo(os.path.join(self.home, ".histfile"))
        self.assertEqual(m.history_files(), [z])
        other, fish = self.put("z/.zsh_history", ""), self.put("x/fish/fish_history", "")
        mine = self.put("mine", "")
        with mock.patch.dict(os.environ, ZDOTDIR=f"{self.home}/z", XDG_DATA_HOME=f"{self.home}/x", HISTFILE=mine):
            self.assertEqual(m.history_files(), [mine, other, z, fish])

    def test_zsh(self):
        self.put(".zsh_history", b": 1700000000:0;ssh jo@old\n: 1700000100:3;ssh -p 23 \\\\\n  jo@multi\n"
                                 b"ssh jo@plain\n: 1700000200:0;echo x\\\nssh jo@inside\n"
                                 b": 1700000300:0;ssh jo@h '\\\nssh jo@quoted'\n"
                                 b": 1700000400:0;ssh j\xc3\x83\x9c@meta\n")
        self.assertEqual(set(self.texts()), {"jo@old", "jo@multi:23", "jo@plain", "jo@h", "j\u00fc@meta"})

    def test_zsh_files_under_a_bash_login_shell(self):
        text = ": 1700000000:0;ssh jo@old\n: 1700000100:0;ssh jo@new\n"
        with mock.patch.dict(os.environ, SHELL="/bin/bash"):
            for name in (".zsh_history", ".zhistory", ".histfile", "mine"):
                with self.subTest(name), mock.patch.dict(os.environ, HISTFILE=os.path.join(self.home, "mine")):
                    path = self.put(name, text)
                    self.assertEqual(set(self.texts()), {"jo@old", "jo@new"})
                    os.unlink(path)
            # and one that is bash's, whatever it's called
            with mock.patch.dict(os.environ, HISTFILE=self.put("mine", "#1700000000\ncat <<X\nssh a@no\nX\n#1700000001\nssh a@yes\n")):
                self.assertEqual(self.texts(), ["a@yes"])

    def test_bash(self):
        self.put(".bash_history", "ssh a@one\nssh -p 23 \\\na@two\n#1700000000\nssh a@three\n#1700000001\ncat <<X\nssh a@no\n")
        self.assertEqual(set(self.texts()), {"a@one", "a@two:23", "a@three"})

    def test_bash_that_stopped_writing_the_time(self):
        self.put(".bash_history", "#1700000000\nls\nssh a@one\nssh b@two\ncd /\nssh -p 23 \\\nc@three\n")
        self.assertEqual(set(self.texts()), {"a@one", "b@two", "c@three:23"})

    def test_bash_without_the_time_after_any_command(self):
        # all of these are over before the ssh lines, whatever is in them
        for text in ('git commit -m "don\'t"', "for i in 1 2; do echo $i; done", "echo $((1<<4))", "echo $((1<<x))", "ls # don't",
                     "cat <<X\nssh a@no\nX", "cat <<-'E O'\nssh a@no\n\tE O", "echo 'one\nssh a@no\n'", "echo \\\nx",
                     "if true; then ls; fi", "echo $'it\\'s'", "go() { ls; }", "function go { ls; }", "echo if for {a,b} \\'",
                     "case $x in a) ls;; esac", "while read x; do\nssh a@no\ndone", "cat <<<x", 'echo "a\\"" "$(echo ")")"'):
            with self.subTest(text):
                self.put(".bash_history", f"#1700000000\nls\n{text}\nssh a@one\ncd /\nssh b@two\n")
                self.assertEqual(set(self.texts()), {"a@one", "b@two"})

    def test_bash_command_that_never_ends(self):
        # nobody types a hundred lines, so it's us who got the quote wrong
        rest = "".join(f"ls {i}\n" for i in range(150))
        self.put(".bash_history", f"#1700000000\necho 'open\nssh a@no\n{rest}ssh a@late\nssh b@later\n")
        self.assertEqual(set(self.texts()), {"a@late", "b@later"})

    def test_bash_long_stretch_without_the_time(self):
        lines = "".join(f"ls -l /tmp/{i}\nssh u@h{i}\n" for i in range(20000))
        for first in ("ls", "echo 'open", "cat <<X"):
            self.put(".bash_history", f"#1700000000\n{first}\n{lines}")
            start = time.process_time()
            self.assertGreater(len(self.texts()), 19900)
            self.assertLess(time.process_time() - start, 20)  # hours, when every ssh line looked at all before it

    def test_bash_commands_with_ssh_inside(self):
        for text in ("cat <<X\nssh a@no\nX", "echo 'one\nssh a@no\n'", "for i in 1 2; do\nssh a@no\ndone", "go() {\nssh a@no\n}",
                     'echo "one\nssh a@no\n"', "ls |\nssh a@no", "true &&\nssh a@no", "if true\nthen\nssh a@no\nfi", "(cd /\nssh a@no)",
                     "function go {\nssh a@no\n}", "while read x\ndo\nssh a@no\ndone <f", "cat <<A <<B\nA\nssh a@no\nB"):
            with self.subTest(text):
                self.put(".bash_history", f"#1700000000\n{text}\n#1700000001\nssh a@yes\n")
                self.assertEqual(self.texts(), ["a@yes"])

    def test_fish(self):
        self.put(".local/share/fish/fish_history", "- cmd: ssh a@one\n  when: 1700000000\n  paths:\n    - ssh a@no\n"
                                                   "- cmd: ssh -p 23 \\\\\\n a@two\n  when: 1700000001\n- cmd: ls\n")
        self.assertEqual(self.texts(), ["a@two:23", "a@one"])

    def test_only_lines_that_start_with_ssh(self):
        self.put(".zsh_history", "echo ssh a@h\nssh-keygen -t x\nsshfs a@h: x\nls; ssh a@h\nssh a@yes\nscp f a@s:\n")
        self.assertEqual(set(self.texts()), {"a@yes", "a@s"})

    def test_passwords_and_shell_syntax_are_skipped(self):
        self.put(".zsh_history", "\n".join([
            "ssh a@ok -o PasswordAuthentication=no -o PreferredAuthentications=password", "sshpass -p x ssh a@h",
            "ssh a@h -o SetEnv=X=hunter2", "ssh a@h mysql --password=x", "ssh a:pw@h",
            "ssh -o 'ProxyCommand=nc -x http://u:p@x %h' a@h", "ssh $H", "ssh a@h*", "ssh `x`", "ssh 'open", "ssh -J b:22,c@d a@ok2"]))
        found, secret, errors = m.read_history(m.history_files())
        self.assertEqual({f.login.text for f in found}, {"a@ok", "a@ok2"})
        self.assertEqual((secret, errors), (4, []))

    def test_order(self):
        now = int(time.time())
        lines = [(400, "often")] * 9 + [(40, "month")] * 2 + [(1, "new"), (0, "newest")]
        self.put(".zsh_history", "".join(f": {now - days * 86400}:0;ssh {h}\n" for days, h in lines))
        found = m.read_history(m.history_files())[0]
        self.assertEqual([f.login.text for f in found], ["newest", "new", "month", "often"])
        self.assertEqual([f.count for f in found], [1, 1, 2, 9])

    def test_users_differ_by_case(self):
        self.put(".zsh_history", "ssh Jo@h\nssh jo@h\nssh jo@H\n")
        self.assertEqual({(f.login.text.lower(), f.count) for f in m.read_history(m.history_files())[0]}, {("jo@h", 1), ("jo@h", 2)})
        self.assertEqual(len(m.read_history(m.history_files())[0]), 2)

    def test_most_used_options_win(self):
        self.put(".zsh_history", "ssh -C a@h\nssh -C a@h\nssh -L 1:h:1 a@h\n")
        found = m.read_history(m.history_files())[0]
        self.assertEqual([(f.count, f.login.options.get("compression")) for f in found], [(3, ["yes"])])

    def test_huge_and_unreadable(self):
        self.put(".zsh_history", "ssh a@early\n" + "x" * 99 + "\n" + "ssh a@late\n")
        with mock.patch.object(m, "HISTORY_MAX", 50):
            self.assertEqual(self.texts(), ["a@late"])
        if os.getuid():
            os.chmod(self.put(".bash_history", "ssh a@b\n"), 0)
            self.assertEqual(len(m.read_history(m.history_files())[2]), 1)


class PasteTests(EditCase):
    def paste(self, t: Tui, text: str) -> None:
        """Paste text as the name of a new host."""
        t.send("a", "New host")
        t.send("\x15" + PASTE.format(text))
        t.send("\r")

    def test_whole_command(self):
        t = self.start()
        self.paste(t, AWS)
        t.wait_for("Alias for ubuntu@ec2-1-2-3-4.compute")
        for word in ("Private keys ~/.ssh/work.pem", "Jump through bastion", "Local forwards 8080 localhost:80",
                     "Keepalive interval 30", "ec2-1-2-3-4 "):
            self.assertIn(word, t.redraw())
        self.type(t, "work")
        t.wait_for("> Address")
        self.assertIn("Added work", t.redraw())
        self.save(t)
        self.assertIn("Host work\n    HostName ec2-1-2-3-4.compute.amazonaws.com\n    User ubuntu\n    Port 2222\n"
                      "    IdentityFile ~/.ssh/work.pem\n    ProxyJump bastion\n    LocalForward 8080 localhost:80\n"
                      "    ServerAliveInterval 30\n", self.text())
        t.send("u", "Undid: adding work")
        self.assertNotIn("ec2-", t.redraw())

    def test_jump_into_a_circle(self):
        """The new host's form has nothing to undo yet, so it can't say u does."""
        t = self.start("Host x\n  ProxyJump y\nHost y\n  ProxyJump x\n")
        self.paste(t, "ssh -J x deploy@10.0.0.9")
        t.wait_for("Alias for deploy@10.0.0.9")
        self.type(t, "web")
        t.wait_for("x, y jump in a circle: x > y > x. Change Jump through, or go back and u takes the host out again.")
        t.send("u", "Nothing to undo here")
        t.send("\x1b", "q quit")
        t.send("u", "Undid: adding web")

    def test_suggestion_and_what_is_left_out(self):
        t = self.start()
        self.paste(t, "ssh -v jo@nas.lan uptime")
        t.wait_for("Alias for jo@nas.lan")
        screen = t.redraw()
        self.assertIn("Left out: -v", screen)
        self.assertIn("type it after the alias", screen)
        t.send("\r", "> Address")
        self.save(t)
        self.assertIn("Host nas\n    HostName nas.lan\n    User jo\n", self.text())
        self.assertNotIn("uptime", self.text())

    def test_keeps_the_address_a_wildcard_gives_it(self):
        t = self.start("Host web*\n  HostName %h.corp.example\n")
        self.paste(t, "ssh -p 23 web5")
        t.wait_for("Alias for")
        t.send("\r", "%h.corp.example, from")
        self.save(t)
        self.assertIn("Host web5\n    Port 23\n", self.text())

    def test_small_screen(self):
        t = self.start()
        t.resize(10, 60)
        self.paste(t, "ssh -v jo@nas.lan uptime")
        t.wait_for("Alias for jo@nas.lan")
        t.wait_for("Left out: -v")

    def test_esc_goes_back_to_the_command(self):
        t = self.start()
        self.paste(t, "jo@nas.lan")
        t.wait_for("Alias for")
        t.send("\x1b", "New host")
        self.assertIn("jo@nas.lan", t.redraw())
        t.send("\x1b", "q quit")
        self.assertNotIn("unsaved", t.redraw())

    def test_taken_alias_asks_again(self):
        t = self.start()
        self.paste(t, "jo@web1.lan")
        t.wait_for("web1-2")
        self.type(t, "bastion")
        t.wait_for("already on line")

    def test_already_there(self):
        t = self.start()
        self.paste(t, "deploy@10.0.0.5")
        t.wait_for("You already have this one")
        t.wait_for("web1 goes to deploy@10.0.0.5")
        t.send("o", "Esc back")
        self.assertIn("config > web1", t.redraw())
        self.assertNotIn("unsaved", t.screen())

    def test_already_there_but_add_it_anyway(self):
        t = self.start()
        self.paste(t, "deploy@10.0.0.5")
        t.send("a", "Alias for")
        self.type(t, "again")
        t.wait_for("Added again")

    def test_existing_alias(self):
        t = self.start()
        self.paste(t, "ssh -L 1:h:2 bastion")
        t.wait_for("bastion is already an alias")
        self.assertNotIn("add another", t.redraw())
        t.send("c", "New host")

    def test_bad_command_says_why(self):
        t = self.start()
        self.paste(t, "ssh $HOST")
        t.wait_for("only your shell")
        self.assertIn("New host", t.redraw())

    def test_relative_key(self):
        write(os.path.join(self.ssh_dir, "aws.pem"), KEY)
        t = self.start()
        self.paste(t, "ssh -i aws.pem -i gone.pem ubuntu@h.lan")
        t.wait_for("Private keys ~/.ssh/aws.pem")
        t.wait_for("gone.pem")
        self.assertIn("Left out", t.redraw())

    def test_paths_from_this_folder(self):
        here = os.getcwd()
        with tempfile.TemporaryDirectory() as home:
            folder = os.path.join(os.path.realpath(home), "100%")
            os.mkdir(folder)
            for name in ("k.pem", "k.crt", "known"):
                write(os.path.join(folder, name), "x")
            os.chdir(folder)
            self.addCleanup(os.chdir, here)
            login = m.read_command("ssh -i k.pem -o CertificateFile=k.crt -o UserKnownHostsFile=known h")
            got = m.App.usable(mock.Mock(hidden=set()), login, True).options
            os.chdir(here)
        for key, name in (("identityfile", "k.pem"), ("certificatefile", "k.crt"), ("userknownhostsfile", "known")):
            values = next(v for k, v in got.items() if k.lower() == key)
            self.assertEqual(values, [os.path.join(folder, name).replace("%", "%%")])

    def test_option_ssh_does_not_have(self):
        t = self.start()
        self.paste(t, "ssh -o Nonsense=1 jo@h.lan")
        t.wait_for("Left out: Nonsense")

    def test_command_over_several_lines(self):
        t = self.start()
        self.paste(t, "ssh -p 2222 \\\n    jo@nas.lan")
        t.wait_for("Alias for jo@nas.lan:2222")

    def test_in_address(self):
        t = self.edit("web1")
        self.pick(t, "Address")
        self.type(t, "ssh -v -i ~/other -A root@h2")
        t.wait_for("Split this up?")
        self.assertIn("User root, Address h2", t.redraw())
        self.assertIn("Forward agent yes", t.screen())
        self.assertIn("Left out: -v", t.screen())
        t.send("y", "h2")
        self.save(t)
        self.assertIn("  HostName h2\n  User root\n  IdentityFile ~/.ssh/id_work\n  IdentityFile ~/other\n"
                      "  ForwardAgent yes\n", self.text())


class ImportTests(EditCase):
    HISTORY = ("ssh jo@nas.lan\nssh deploy@10.0.0.5\nssh bastion\nssh -v -p 23 root@10.1.1.1 cat hunter2\n"
               "ssh -C jo@nas.lan\nssh -C jo@nas.lan\necho private\n")

    def open(self, text: str = HISTORY, config: str = CONFIG) -> Tui:
        """At the question before it reads the shell history. text is what's in there."""
        write(os.path.join(self.home, ".zsh_history"), text)
        t = self.start(config)
        t.send("i", "Read this to find hosts?")
        self.assertIn("~/.zsh_history", t.redraw())
        return t

    def test_asks_before_reading(self):
        t = self.open()
        self.assertNotIn("nas.lan", t.screen())
        t.send("n", "q quit")
        self.assertNotIn("nas.lan", t.redraw())

    def test_no_history(self):
        t = self.start()
        t.send("i", "No shell history")

    def test_list(self):
        t = self.open()
        t.send("y", "> [ ] jo@nas.lan")
        screen = t.redraw()
        self.assertIn("3 times", screen)
        self.assertIn("Compress traffic yes", screen)
        self.assertIn("[ ] root@10.1.1.1:23", screen)
        self.assertIn("Already in the config: bastion, web1", screen)
        for word in ("hunter2", "private"):
            self.assertNotIn(word, screen)
        t.send("j")
        self.assertIn("Left out: -v", t.redraw())
        t.send("\x1b", "e edit")
        self.assertNotIn("unsaved", t.redraw())

    def test_all_that_is_left_out_can_be_read(self):
        t = self.open("ssh -v -i nokey -i otherkey lost.example.com\n")
        t.send("y", "> [ ] lost.example.com")
        text = t.redraw()
        for part in ("Left out: -v", "the key nokey (not in ~/.ssh, pick it under Private keys)",
                     "the key otherkey (not in ~/.ssh, pick it under Private keys)."):
            self.assertIn(part, text)

    def test_one(self):
        t = self.open()
        t.send("y", "> [ ] jo@nas.lan")
        t.send("\r", "Alias for jo@nas.lan")
        t.send("\x1b", "> [ ] jo@nas.lan")
        t.send("\r", "Alias for jo@nas.lan")
        t.send("\r", "Added nas")
        t.send("\x1b", "e edit")
        self.assertIn("> nas", t.redraw())
        self.save(t)
        self.assertIn("Host nas\n    HostName nas.lan\n    User jo\n    Compression yes\n", self.text())

    def test_several_are_one_step(self):
        t = self.open()
        t.send("y", "> [ ] jo@nas.lan")
        t.send(" j ", "2 picked")
        t.send("\r", "Add 2 hosts?")
        self.assertIn("host-10-1-1-1", t.redraw())
        t.send("y", "Added 2 hosts")
        self.assertIn("> nas", t.redraw())
        t.send("u", "Undid: adding 2 hosts")
        self.assertNotIn("nas.lan", t.redraw())
        self.assertNotIn("unsaved", t.screen())

    def test_several_join_the_group_in_the_order_shown(self):
        config = ("#### PROD ####\n\nHost web1\n  HostName 10.0.0.1\n\n#### LAB ####\n\nHost nas0\n  HostName 10.0.0.5\n\n"
                  "Host srv*\n  User www\n\nHost *\n  User me\n")
        write(os.path.join(self.home, ".zsh_history"), "ssh lost.example.com\nssh srv5\nssh srv4\n")
        t = self.start(config)
        self.pick(t, "nas0", "i")
        t.wait_for("Read this to find hosts?")
        t.send("y", "> [ ] ")
        t.send(" j j ", "3 picked")
        t.send("\r", "Add 3 hosts?")
        t.redraw()
        shown = [ln.split("│")[1].split()[0] for ln in t.lines() if ln.count("│") == 2 and ln.split("│")[1].strip()]
        shown = [name for name in shown if name in ("lost", "srv5", "srv4")]
        self.assertEqual(sorted(shown), ["lost", "srv4", "srv5"])
        t.send("y", "Added 3 hosts")
        self.save(t)
        hosts = [ln.split()[1] for ln in self.text().splitlines() if ln.startswith("Host ")]
        self.assertEqual(hosts, ["web1", "nas0", *shown, "srv*", "*"])  # srv5 has to be above srv* anyway

    def test_find(self):
        t = self.open()
        t.send("y", "> [ ] jo@nas.lan")
        t.send("/root", "Find: root")
        self.assertNotIn("nas.lan", t.redraw())
        t.send("zz", "Nothing matches")
        t.send("\r")
        t.send("\x1b", "> [ ] jo@nas.lan")

    def test_nothing_new(self):
        t = self.open("ssh bastion\n")
        t.send("y", "No new hosts")
        self.assertIn("bastion", t.redraw())

    def test_first_run(self):
        t = self.open(config="")
        t.send("y", "bastion")
        t.send("\x1b", "i to find")



class OrderTests(unittest.TestCase):
    def test_first_user_wins_like_in_ssh(self):
        for command, user in (("ssh deploy@h1 -l root", "deploy"), ("ssh -l root deploy@h1", "root"),
                              ("ssh ssh://deploy@h1 -l root", "deploy")):
            self.assertEqual(m.read_command(command).options["user"], [user], command)

    def test_named_ports(self):
        self.assertEqual(m.read_command("ssh -L http:localhost:80 u@h").options["localforward"], ["http localhost:80"])
        for bad in ("ssh -L nosuchport:localhost:80 h", "ssh -D nosuchport h"):
            with self.assertRaises(ValueError):
                m.read_command(bad)


class ValueTests(unittest.TestCase):
    def get(self, command: str) -> dict[str, list[str]]:
        """The options a command sets, by lowercase name."""
        login = m.read_command(command)
        self.assertEqual(login.dropped, [])
        return {k.lower(): v for k, v in login.options.items()}

    def test_user_with_a_percent(self):
        for takes, spelled in ((True, "bob%%x.com"), (False, "bob%x.com")):
            with mock.patch.object(m, "user_fills_in", lambda: takes):
                for command in ("ssh 'bob%x.com@h'", "ssh -l bob%x.com h"):
                    self.assertEqual(self.get(command)["user"], [spelled])
        with mock.patch.object(m, "user_fills_in", lambda: False):
            self.assertEqual(self.get("ssh ssh://CORP%5Cbob@h")["user"], ["CORP\\bob"])
            self.assertEqual(self.get("ssh ssh://bob%40x.com@h:23")["user"], ["bob@x.com"])

    def test_user_never_gets_filled_in(self):
        for command in ("ssh ssh://a%24%7BHOME%7D@h", "ssh 'a${HOME}@h'", "ssh -l 'a${HOME}' h"):
            with self.assertRaisesRegex(ValueError, "can't go in a config"):
                m.read_command(command)
        with self.assertRaises(ValueError):
            m.read_command("ssh ssh://a%0AProxyCommand%20x@h")

    def test_user_is_the_same_to_ssh(self):
        m.user_fills_in.cache_clear()
        d = doc("")
        m.add_login(d, "h", m.read_command("ssh 'bob%domain@h'").options)
        with tempfile.TemporaryDirectory() as home:
            path = write(os.path.join(home, "config"), d.to_bytes().decode())
            out = subprocess.run(["ssh", "-G", "-F", path, "h"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertIn("user bob%domain", out.stdout.splitlines())

    def test_flags_for_options_without_a_row(self):
        self.assertEqual(self.get("ssh -I /lib/p.so h")["pkcs11provider"], ["/lib/p.so"])
        self.assertEqual(self.get("ssh -e none h")["escapechar"], ["none"])
        self.assertEqual(self.get("ssh -K h")["gssapidelegatecredentials"], ["yes"])
        self.assertEqual(self.get("ssh -w 0:1 h")["tunneldevice"], ["0:1"])

    def test_old_ssh_gets_the_old_name(self):
        """8.4 and older only know PubkeyAcceptedKeyTypes. ssh takes both for the same option later on."""
        login = m.read_command("ssh -o PubkeyAcceptedKeyTypes=+ssh-rsa -o Port=23 h")
        with mock.patch.object(m, "option_hint", lambda name: None if "KeyTypes" in name else "too old"):
            fitted = m.App.usable(mock.Mock(hidden={"pubkeyacceptedalgorithms"}), login, False)
        self.assertEqual((fitted.options["PubkeyAcceptedKeyTypes"], fitted.dropped), (["+ssh-rsa"], []))
        self.assertEqual(list(fitted.options), ["hostname", "port", "PubkeyAcceptedKeyTypes"])
        d = doc("")
        m.add_login(d, "h", fitted.options)
        self.assertIn(b"PubkeyAcceptedKeyTypes +ssh-rsa", d.to_bytes())

    def test_socket_with_a_space(self):
        self.assertEqual(self.get("ssh -L '8080:/tmp/my app/x' h")["localforward"], ['8080 "/tmp/my app/x"'])

    def test_quotes_and_several_at_once(self):
        for key, text, values in (
                ("identityagent", '"~/Library/a b.sock"', ["~/Library/a b.sock"]), ("setenv", 'A="x y"', ["A=x y"]),
                ("setenv", "A=1 B=2", ["A=1", "B=2"]), ("setenv", "A=hello world", ["A=hello world"]),
                ("userknownhostsfile", "~/.ssh/a ~/.ssh/b", ["~/.ssh/a", "~/.ssh/b"]),
                ("userknownhostsfile", "~/my hosts", ["~/my hosts"]), ("proxycommand", '"a b"', ['"a b"']),
                ("hostname", "", [""])):
            with self.subTest(text):
                self.assertEqual(m.typed_values(key, text), values)


if __name__ == "__main__":
    unittest.main()
