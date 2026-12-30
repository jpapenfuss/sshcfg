"""Take the screenshots in the README and docs/*.md again, after the screens have changed.

python3 -B docs/screenshots.py XTERM [NAME ...]

XTERM is where you unpacked xterm.js 6 (npm pack @xterm/xterm), and Chrome has to be in its usual place on a Mac.
sshcfg really runs, with a made-up home folder. xterm.js draws what it writes and Chrome takes the picture. Only the
servers are fake: what they'd say is in SSH.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Callable

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tests"))
from helpers import Tui, fake_ssh, write  # noqa: E402

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

HOME = "/tmp/sam"  # short, because some screens show it

CONFIG = """\
Include {work}

#### PROD ####

# billing server, ask Sam before rebooting
Host web1
  HostName 10.0.0.5
  User deploy
  IdentityFile ~/.ssh/id_work
  ProxyJump bastion

Host web2
  HostName 10.0.0.6
  User deploy
  IdentityFile ~/.ssh/id_work
  ProxyJump bastion

Host web3
  HostName 10.0.0.7
  User deploy
  Port 2222
  IdentityFile ~/.ssh/id_work

Host bastion
  HostName bastion.example.com
  User ops
  IdentityFile ~/.ssh/id_ed25519

#### HOME ####

Host nas
  HostName 192.168.1.20
  User admin

Host pi
  HostName 192.168.1.31
  User pi
  IdentityFile ~/.ssh/id_pi

Host *
  ServerAliveInterval 30
  Compression yes
"""
WORK = "Host db1\n  HostName 10.0.0.9\n  User admin\n  IdentityFile ~/.ssh/id_work\n  ProxyJump bastion\n"

SSH = """\
case " $* " in
  *" -G "*|*" -Q "*|" -V ") exec {real} "$@";;
esac
while [ $# -gt 0 ]; do
  case $1 in -E) log=$2;; --) alias=$2;; esac
  shift
done
no="deploy@10.0.0.5: Permission denied (publickey,password)."
[ -n "$log" ] || {{ echo "$no" >&2; exit 255; }}
met="debug1: Remote protocol version 2.0, remote software version OpenSSH_10.2"
keys="debug1: SSH2_MSG_NEWKEYS received"
case $alias in
  web1) sleep 0.4;; web2) sleep 0.6;; web3) sleep 0.3;; bastion) sleep 0.2;; nas) sleep 0.7;; *) sleep 0.1;;
esac
if [ -n "$WHY" ]; then
  cat "$HOME/says" >> "$log"; exit 255
fi
case $alias in
  web1|web2|bastion) printf '%s\\n%s\\nAuthenticated to x ([10.0.0.5]:22) using "publickey".\\n' "$met" "$keys" > "$log"
    exec sleep 60;;
  nas) printf '%s\\n%s\\nadmin@192.168.1.20: Permission denied (publickey,password).\\n' "$met" "$keys" > "$log";;
  *) printf 'ssh: connect to host x port 22: Connection refused\\n' > "$log";;
esac
exit 255
"""
SAYS = """\
OpenSSH_10.2p1, LibreSSL 3.3.6
debug1: Remote protocol version 2.0, remote software version OpenSSH_10.2
debug1: Authenticating to 10.0.0.5:22 as 'deploy'
debug1: SSH2_MSG_NEWKEYS received
debug1: Authentications that can continue: publickey,password
debug1: Offering public key: {key} ED25519 SHA256:x explicit
debug1: Authentications that can continue: publickey,password
debug1: No more authentication methods to try.
deploy@10.0.0.5: Permission denied (publickey,password).
"""

# Terminal colours that are easy to read on GitHub's light and dark pages
THEME = {"background": "#1c2128", "foreground": "#d5dbe3", "cursor": "#d5dbe3", "black": "#2d333b", "red": "#f47067",
         "green": "#6bc46d", "yellow": "#daaa3f", "blue": "#539bf5", "magenta": "#b083f0", "cyan": "#56c8d8",
         "white": "#d5dbe3", "brightBlack": "#768390", "brightRed": "#ff938a", "brightGreen": "#8ddb8c",
         "brightYellow": "#eac55f", "brightBlue": "#6cb6ff", "brightMagenta": "#dcbdfb", "brightCyan": "#76dbe8",
         "brightWhite": "#ffffff"}
PAGE = """\
<!DOCTYPE html><meta charset="utf-8"><style>%s
html, body { margin: 0; background: transparent }
#t { display: inline-block; padding: 14px 16px; background: %s; border-radius: 10px }
.xterm .xterm-viewport { overflow: hidden !important }
</style><div id="t"></div><script>%s</script><script>
const t = new Terminal({cols: %d, rows: %d, theme: %s, fontFamily: "Menlo", fontSize: 14, scrollback: 0,
                        cursorStyle: "block", cursorInactiveStyle: "block"})
t.open(document.getElementById("t"))
t.focus()  // no cursor before that
t.write(Uint8Array.from(atob("%s"), c => c.charCodeAt(0)))
const box = document.querySelector(".xterm-screen").getBoundingClientRect()
document.documentElement.dataset.size = Math.ceil(box.width + 32) + "x" + Math.ceil(box.height + 28)
</script>"""


class Stage:
    """A home folder with a config, keys and servers, and sshcfg running in it."""

    def __init__(self, home: str) -> None:
        self.home = home
        self.ssh_dir = os.path.join(home, ".ssh")
        self.bin = os.path.join(home, "bin")
        os.mkdir(self.ssh_dir, 0o700)
        fake_ssh(self.bin, SSH.format(real=shutil.which("ssh")))
        for name, comment in (("id_work", "sam@work"), ("id_ed25519", "sam@laptop"), ("id_pi", "sam@laptop"),
                              ("id_old", "sam@old-laptop")):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", comment, "-f", f"{self.ssh_dir}/{name}"],
                           check=True)
        write(f"{self.ssh_dir}/work", WORK)
        write(f"{home}/says", SAYS.format(key=f"{self.ssh_dir}/id_work"))
        self.t: Tui
        self.agent: subprocess.Popen[bytes] | None = None

    def close(self) -> None:
        """Stop what runs."""
        self.t.close()
        if self.agent:
            self.agent.kill()
            self.agent.wait()

    def start(self, rows: int, text: str = CONFIG, cols: int = 80, **env: str) -> Tui:
        """Open sshcfg on the made-up config. Tui passes -F, without that it'd open the real one whatever $HOME says."""
        config = write(f"{self.ssh_dir}/config", text.format(work=f"{self.ssh_dir}/work"))
        self.t = Tui(config, self.home, self.bin, TERM="xterm-256color", USER="sam", **env)
        self.t.wait_for("Enter")
        self.t.resize(rows, cols)
        self.t.redraw()
        return self.t

    def go(self, text: str, keys: str = "\r", expect: str | None = None) -> None:
        """Walk down, then up, to the row starting with text, then press keys."""
        for step in ["\x1bOB"] * 60 + ["\x1bOA"] * 60:  # j would be text in a picker
            if re.search(r"> (\* )?" + re.escape(text), self.t.redraw()):
                self.t.send(keys, expect)
                return
            self.t.send(step)
        raise AssertionError(f"no row {text!r}\n" + "\n".join(self.t.lines()))


def hosts(s: Stage) -> None:
    s.start(28)
    s.go("web1", "")


def form(s: Stage) -> None:
    s.start(26)
    s.go("web1", "e", "Esc back")
    s.go("Jump through", "\r", "Esc cancel")


def share(s: Stage) -> None:
    t = s.start(18)
    s.go("web1", " ")
    s.go("web2", " ")
    s.go("web3", " ")
    t.send("r", "share settings")


def option(s: Stage) -> None:
    t = s.start(24)
    s.go("web1", "e", "Esc back")
    s.go("Add an option", "\r", "Esc cancel")
    t.send("rekeylimit", "RekeyLimit")
    t.send("\r", "Enter accept")
    t.send("1G 1h", "1 hour")


def forward(s: Stage) -> None:
    t = s.start(24)
    s.go("web1", "e", "Esc back")
    s.go("Local forwards", "\r", "Add...")
    s.go("Add...", "\r", "Esc cancel")
    s.go("Web site", "\r", "Address there")
    s.go("Address there", "\r", "Enter accept")
    t.send("\x1510.0.0.9\r", "opens 10.0.0.9")
    s.go("Port here", "")


def problems(s: Stage) -> None:
    os.chmod(f"{s.ssh_dir}/id_pi", 0o644)
    text = CONFIG.replace("HostName 10.0.0.5", "HostName deploy@10.0.0.5:2222")
    text = text.replace("  User admin\n", "  User admin\n  ProxyJump bastoin\n")
    t = s.start(19, text)
    t.send("p", "Doesn't work")


def keys(s: Stage) -> None:
    sock = f"{s.home}/agent"
    s.agent = subprocess.Popen(["ssh-agent", "-D", "-a", sock], stdout=subprocess.DEVNULL)
    while not os.path.exists(sock):
        time.sleep(0.05)
    subprocess.run(["ssh-add", "-q", f"{s.ssh_dir}/id_work"], env={**os.environ, "SSH_AUTH_SOCK": sock}, check=True)
    t = s.start(24, CONFIG.replace("id_ed25519", "id_ed25519\n\nHost mail\n  HostName mail.example.com\n  "
                                   "IdentityFile ~/.ssh/id_mail"), SSH_AUTH_SOCK=sock)
    t.send("K", "Used by")
    s.go("id_work", "")


def install(s: Stage) -> None:
    s.start(24)
    s.go("web1", "y", "Install a key on")


def testing(s: Stage) -> None:
    t = s.start(20)
    t.send("*", "marked")
    t.send("t", "?")
    t.send("y", "Esc back")


def once(s: Stage) -> None:
    s.start(24)
    s.go("web1", "w", "What to do")


def why(s: Stage) -> None:
    t = s.start(21, WHY="1", SSH_ASKPASS="/x")
    s.go("web1", "\r", "w to find out why")
    t.send("w", "Find out why?")
    t.send("y", "What to try")


def really(s: Stage) -> None:
    s.start(26)
    s.go("web1", "v", "Different from")


SHOTS: dict[str, Callable[[Stage], None]] = {
    "hosts": hosts, "form": form, "share": share, "option": option, "forward": forward, "problems": problems,
    "keys": keys, "install": install, "testing": testing, "once": once, "why": why, "really": really}


def chrome(page: str, *args: str) -> str:
    """Open page and return what Chrome prints."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        return subprocess.run([CHROME, "--headless", "--no-first-run", "--hide-scrollbars", f"--user-data-dir={profile}",
                               "--default-background-color=00000000", "--force-device-scale-factor=2",
                               "--virtual-time-budget=3000", *args, "file://" + page],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, check=True, timeout=60).stdout


def draw(t: Tui, xterm: str, png: str) -> None:
    """Have xterm.js draw what t shows, and save the picture."""
    t.send("\x0c")
    t.pump(0.5)
    # only the last repaint, what came before was for another window size
    cursor = re.findall(rb"\x1b\[\?(?:12;)?25([hl])", t.out)[-1]
    shown = b"\x1b[?25" + cursor + t.out[max(m.start() for m in re.finditer(rb"\x1b\[H\x1b\[2?J", t.out)):]
    with open(f"{xterm}/css/xterm.css") as css, open(f"{xterm}/lib/xterm.js") as js, \
            tempfile.NamedTemporaryFile("w", suffix=".html") as f:
        f.write(PAGE % (css.read(), THEME["background"], js.read(), t.term.cols, t.term.rows, json.dumps(THEME),
                        base64.b64encode(shown).decode()))
        f.flush()
        m = re.search(r'data-size="(\d+)x(\d+)"', chrome(f.name, "--dump-dom"))
        assert m, "xterm.js drew nothing"
        chrome(f.name, f"--window-size={m[1]},{m[2]}", f"--screenshot={png}")


def main() -> None:
    xterm, names = os.path.abspath(sys.argv[1]), sys.argv[2:] or list(SHOTS)
    os.makedirs(f"{HERE}/screenshots", exist_ok=True)
    for name in names:
        os.mkdir(HOME)  # and no further if somebody has one
        try:
            stage = Stage(os.path.realpath(HOME))
            try:
                SHOTS[name](stage)
                draw(stage.t, xterm, f"{HERE}/screenshots/{name}.png")
            finally:
                stage.close()
        finally:
            shutil.rmtree(HOME)
        print(name)


if __name__ == "__main__":
    main()
