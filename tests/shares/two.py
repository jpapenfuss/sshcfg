"""Two machines on one network share: who's editing, both saving, one that sleeps, and one that dies while it edits.

From the top folder, on a Linux machine with Docker and the image from Dockerfile:
  python3 -B tests/shares/two.py nfs       or squash, or smb

It starts a container for the server and one each for a laptop and a desktop, and tells the last two what to do, see
machine.py. Some cases wait out the two minutes until sshcfg calls a machine silent, so it takes about ten.

"volume" has no server and no network, the two share a Docker volume. It needs no kernel modules, for working on this.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from typing import Any, Callable

KIND = sys.argv[1] if len(sys.argv) == 2 else ""
if KIND not in ("nfs", "squash", "smb", "volume"):
    sys.exit("usage: two.py nfs|squash|smb|volume")
IMAGE = "sshcfg-shares"
RUN = f"sshcfg-{uuid.uuid4().hex[:8]}"  # containers, network and volume all start with it
SHARE = {"smb": "/mnt/smb", "volume": "/mnt/volume"}.get(KIND, "/mnt/nfs")
CONFIG = SHARE + "/config"
TEXT = "Host a\n  HostName 10.0.0.1\n  Port 1\n\nHost b\n  HostName 10.0.0.2\n  Port 2\n"
SILENT = 130  # seconds without a renewal and then some, see Lease in store.py
failed: list[str] = []


def docker(*args: str, data: str | None = None) -> str:
    """Run it and return what it printed."""
    done = subprocess.run(["docker", *args], input=data, capture_output=True, text=True, timeout=120)
    if done.returncode:
        raise OSError(f"docker {' '.join(args)}\n{done.stderr}{done.stdout}")
    return done.stdout.strip()


def check(what: str, good: bool, seen: str = "") -> None:
    """Print how one thing went, with what there was to see if it didn't."""
    print(f"{KIND:7} {what:60} {'ok' if good else 'FAILED' + chr(10) + seen}", flush=True)
    if not good:
        failed.append(what)


def server(command: str, data: str | None = None) -> str:
    """A shell command where the files really are."""
    folder = SHARE if KIND == "volume" else "/srv/share/s"
    return docker("exec", "-i", f"{RUN}-server", "sh", "-c", f"cd {folder} && {command}", data=data)


def text() -> str:
    """The config as the server has it."""
    return server("cat config") + "\n"


def block(host: str) -> str:
    """The lines of one host in it."""
    return next((b for b in text().split("Host ") if b.startswith(host + "\n")), "")


def listing() -> str:
    return server("ls -A")


class Machine:
    """A container with the share mounted, and machine.py in it."""

    def __init__(self, name: str, address: str) -> None:
        self.name, self.box = name, f"{RUN}-{name}"
        if KIND == "volume":
            run(self.box, name, "-v", f"{RUN}:{SHARE}", "--entrypoint", "sleep", IMAGE, "infinity")
        else:
            run(self.box, name, IMAGE, KIND, "join", address)
            ready(self.box, f"mountpoint -q {SHARE}")
        self.agent = subprocess.Popen(
            ["docker", "exec", "-i", "-u", "me", "-e", "HOME=/home/me", self.box,
             "python3", "-B", "/src/tests/shares/machine.py", CONFIG],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def tell(self, *order: Any) -> None:
        assert self.agent.stdin
        self.agent.stdin.write(json.dumps(order) + "\n")
        self.agent.stdin.flush()

    def answer(self) -> Any:
        """What came of the last order. AssertionError if it failed, with the screen."""
        assert self.agent.stdout
        line = self.agent.stdout.readline()
        if not line:
            raise OSError(f"{self.name} stopped answering")
        said = json.loads(line)
        if "error" in said:
            raise AssertionError(f"on the {self.name}: {said['error']}")
        return said["value"]

    def __call__(self, *order: Any) -> Any:
        self.tell(*order)
        return self.answer()


class Session:
    """An sshcfg on one of them."""

    def __init__(self, machine: Machine, name: str = "one") -> None:
        self.machine, self.name = machine, name
        machine("start", name)

    def __getattr__(self, method: str) -> Callable[..., Any]:
        """send(), wait_for() and the rest of helpers.Tui."""
        return lambda *args: self.machine("tui", self.name, method, *args)

    def edit(self, host: str, port: str, then: str = "unsaved changes") -> None:
        """From the host list: give a host another port, without saving. then is what that has to lead to.

        A question about taking over stays up, the rest ends in the host list again.
        """
        self.wait_for("q quit")
        self.send("k" if host == "a" else "j")  # there are only those two
        self.send("e", "Esc back")
        self.send("/port\r", "n next")
        self.send("\r", "Enter accept")
        self.send(f"\x15{port}\r", then)
        if not then.startswith("Take over"):
            self.leave_form()

    def leave_form(self) -> None:
        """Back to the host list. There may be a value still open, after a refusal."""
        for _ in range(3):
            if "q quit" in self.redraw():
                break
            self.send("\x1b")
        self.wait_for("q quit")

    def catch_up(self) -> None:
        """Press a key, so it looks at the disk, and take in what somebody else saved if it asks."""
        self.send("k")
        time.sleep(1)
        seen = self.redraw()
        for answer, what in (("k", "k keep both"), ("l", "l load it")):
            if what in seen:
                self.send(answer, "q quit")

    def save(self) -> None:
        """Keeping both versions, if it turns out somebody else saved meanwhile."""
        self.send("s")
        for _ in range(40):
            seen = self.redraw()
            if "Save these changes?" in seen:
                break
            if "k keep both" in seen:
                self.send("k")
            time.sleep(0.5)
        self.send("y")
        self.wait_for("Saved", 40)

    def quit(self) -> None:
        self.send("q")
        self.wait_exit()


def told() -> None:
    """The second machine hears who's editing, and can't until that one is done."""
    first = Session(laptop)
    first.edit("a", "11")
    second = Session(desktop)
    second.wait_for("is editing the config on laptop")
    check("the second machine is told who's editing", True)
    second.edit("b", "22", "is editing the config on laptop")
    check("and its edit is refused", "unsaved changes" not in second.redraw() and "Port 2" in block("b"), second.screen())
    first.save()
    first.quit()
    check("the first saves all the same", "Port 11" in block("a") and "Port 2" in block("b"), text())


def at_once() -> None:
    """Both go for it in the same instant, many times over."""
    wrong = []
    for n in range(40):
        at = time.time() + 0.15
        for machine in laptop, desktop:
            machine.tell("take", at)
        got = [machine.answer() for machine in (laptop, desktop)]
        if got.count(True) != 1:
            wrong.append((n, got))
        for machine in laptop, desktop:
            machine("drop")
    check("of two that want it at once, exactly one gets it", not wrong, str(wrong))
    check("and nothing is left of that", listing().split() == ["config"], listing())


def both_save() -> None:
    """Both had it open before either changed anything. The second saves right behind the first."""
    first, second = Session(laptop), Session(desktop)
    first.wait_for("q quit")
    second.wait_for("q quit")
    first.edit("a", "33")
    first.save()
    # the second hasn't had a key since, so it still shows what was there before. It notices at the next one, or not
    # until it saves: either way it asks, and the edit of the first has to survive that
    second.catch_up()
    second.edit("b", "44")
    second.save()
    check("both edits are there after both saved", "Port 33" in block("a") and "Port 44" in block("b"), text())
    first.quit()
    second.quit()


def asleep() -> None:
    """The first machine sleeps with an edit, the second takes over, and then the first wakes up."""
    first, second = Session(laptop), Session(desktop)
    second.wait_for("q quit")
    first.edit("a", "55")
    docker("pause", laptop.box)
    try:
        second.edit("b", "66", "is editing the config on laptop")
        check("a machine that just fell asleep still counts", "Take over" not in second.screen(), second.screen())
        time.sleep(SILENT)
        second.edit("b", "66", "Take over editing the config?")
    except BaseException:
        docker("unpause", laptop.box)
        raise
    try:
        check("after two minutes of silence it offers to take over", "laptop" in second.redraw(), second.screen())
        # the question came up in the middle of that edit, and taking over carries on with it
        second.send("t", "unsaved changes")
        second.leave_form()
    finally:
        docker("unpause", laptop.box)
    first.send("s", "is editing the config on desktop")
    check("the one that woke up can't save while the other edits", "Port 1\n" in block("a"), text() + first.screen())
    second.save()
    second.quit()
    first.catch_up()
    first.save()
    check("and once that one is done, both edits end up in it", "Port 55" in block("a") and "Port 66" in block("b"), text())
    first.quit()


def recover(what: str, port: str) -> None:
    """On the desktop, after the laptop stopped with an edit that gave a that port."""
    early = Session(desktop, "early")
    early.wait_for("is editing the config on laptop")
    check(f"{what}: it counts as editing at first", True)
    early.quit()
    time.sleep(SILENT)
    t = Session(desktop)
    t.wait_for("Take over editing the config?")
    t.send("t", "Unsaved edits from")
    check(f"{what}: taking over brings up its edits", "Changed: a." in t.redraw(), t.screen())
    t.send("c", "are back")
    t.save()
    t.quit()
    check(f"{what}: and they can be saved", f"Port {port}" in block("a") and "Port 2" in block("b"), text())
    left = [n for n in listing().split() if n != "config" and ".bak-" not in n]
    check(f"{what}: nothing is left of it but a backup", not left, str(left))


def crashed() -> None:
    """sshcfg dies on the first machine, which stays up."""
    first = Session(laptop)
    first.edit("a", "77")
    laptop("kill", first.name)
    recover("a crash", "77")


def unplugged() -> None:
    """The first machine drops off the network and dies there, its server still holding whatever it held."""
    first = Session(laptop)
    first.edit("a", "88")
    if KIND != "volume":
        docker("network", "disconnect", RUN, laptop.box)
    laptop.tell("kill", first.name)  # on a dead network that can take until it's back
    try:
        recover("a machine that's gone", "88")
    finally:
        if KIND != "volume":
            docker("network", "connect", "--ip", laptop_ip, RUN, laptop.box)
        laptop.answer()
    t = Session(laptop, "back")
    t.wait_for("q quit")
    seen = t.redraw()
    t.quit()
    check("and when it's back nothing asks it about old edits", "Unsaved edits" not in seen and "editing" not in seen, seen)


def run(box: str, name: str, *args: str) -> None:
    """A container in the background, on our network. args end the docker run."""
    network = ["--network", "none"] if KIND == "volume" else ["--network", RUN]
    docker("run", "-d", "--privileged", "--name", box, "--hostname", name, *network, *args)


def ready(box: str, test: str) -> None:
    for _ in range(60):
        if not subprocess.run(["docker", "exec", box, "sh", "-c", test], capture_output=True).returncode:
            return
        time.sleep(0.5)
    raise OSError(f"{box} never got there\n{docker('logs', box)}")


def address(box: str) -> str:
    return docker("inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", box)


try:
    if KIND == "volume":
        docker("volume", "create", RUN)
        run(f"{RUN}-server", "server", "-v", f"{RUN}:{SHARE}", "--entrypoint", "sleep", IMAGE, "infinity")
        server("chown me:me .")
        where = ""
    else:
        # a subnet of our own, or a container can't have its address back after being away
        docker("network", "create", "--internal", "--subnet", f"10.{int(RUN[-4:-2], 16)}.{int(RUN[-2:], 16)}.0/24", RUN)
        run(f"{RUN}-server", "server", IMAGE, KIND, "serve")
        ready(f"{RUN}-server", "pgrep -x smbd || pgrep -x ganesha.nfsd")
        where = address(f"{RUN}-server")
    laptop, desktop = Machine("laptop", where), Machine("desktop", where)
    laptop_ip = "" if KIND == "volume" else address(laptop.box)
    for case in told, at_once, both_save, asleep, crashed, unplugged:
        for machine in laptop, desktop:
            machine("reset")
        server("find . -mindepth 1 -delete && cat > config", TEXT)
        server("chmod 600 config && chown --reference=. config")
        try:
            case()
        except (AssertionError, OSError) as e:
            check(case.__name__, False, str(e))
finally:
    for box in "laptop", "desktop", "server":
        subprocess.run(["docker", "exec", f"{RUN}-{box}", "sh", "-c", "umount -l /mnt/smb /mnt/nfs 2>/dev/null"],
                       capture_output=True, timeout=30)
        subprocess.run(["docker", "rm", "-f", "-v", f"{RUN}-{box}"], capture_output=True, timeout=60)
    subprocess.run(["docker", "network", "rm", RUN], capture_output=True)
    subprocess.run(["docker", "volume", "rm", RUN], capture_output=True)
sys.exit(f"{len(failed)} failed" if failed else 0)
