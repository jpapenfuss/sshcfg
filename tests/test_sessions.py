"""Random editing over several files, compared with real ssh after a move that warned of nothing and after the save."""
from __future__ import annotations

import contextlib
import os
import random
import shutil
import subprocess
import tempfile
import unittest
from typing import Any
from unittest import mock

from helpers import load, write

m = load()

NAMES = ["a", "b", "c", "web1", "web2"]
SETTINGS = {"port": ("Port", "1 2 3"), "user": ("User", "u v w"), "hostname": ("HostName", "10.0.0.1 10.0.0.2"),
            "compression": ("Compression", "yes no")}


def gets(path: str, name: str) -> list[str]:
    """What ssh makes of a config for a host."""
    out = subprocess.run(["ssh", "-G", "-F", path, name], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                         check=True).stdout
    return [ln for ln in out.splitlines() if ln.split()[0] in SETTINGS]


class SessionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        patches: list[Any] = [mock.patch.dict(os.environ, XDG_STATE_HOME=os.path.join(self.dir, "state")),
                              mock.patch.object(m.curses, "has_colors", lambda: False)]
        patches += [mock.patch.object(m.curses, name) for name in ("raw", "curs_set")]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def config(self, rng: random.Random) -> list[str]:
        """Hosts spread over a config and two included files. Returns the paths, the config first."""
        names = rng.sample(NAMES, len(NAMES))
        i, j = sorted(rng.choices(range(6), k=2))
        paths = [os.path.join(self.dir, n) for n in ("config", "work", "lab")]
        texts = []
        for part in names[:i], names[i:j], names[j:]:
            lines = []
            for name in [*part, *rng.choice([[], ["*"], ["web*"]])]:
                lines += [f"Host {name}"] + [f"  {word} {rng.choice(values.split())}" for word, values in
                                             rng.sample(list(SETTINGS.values()), rng.randint(0, 3))] + [""]
            texts.append("\n".join(lines) + "\n")
        texts[0] = f"Include {paths[1]} {paths[2]}\n\n" + texts[0]
        for path, text in zip(paths, texts):
            write(path, text)
        return paths

    def start(self, path: str) -> Any:
        """An App without a screen. It agrees to everything."""
        scr = mock.MagicMock(encoding="utf-8")
        scr.getmaxyx.return_value = 40, 100
        app = m.App(scr, m.Store(path), path, None)
        app.layers, app.painting, app.started = [m.Layer()], None, True
        app.confirm = lambda title, lines, actions: next(k for k in "ysckoa" if k in actions)
        return app

    def step(self, app: Any, rng: random.Random) -> None:
        """One random edit."""
        rows = [r for r in app.rows if r.alias]
        kind = rng.choice("set move move delete undo redo".split())
        if kind in ("undo", "redo") or not rows:
            app.undo() if kind == "undo" else app.redo()
            return
        row = rng.choice(rows)
        if kind == "set":
            key = rng.choice(list(SETTINGS))
            app.set_on(row, {key: [rng.choice(SETTINGS[key][1].split())]})
        elif kind == "delete":
            app.in_file(row.doc, lambda: app.delete(row))
        elif app.open_file(row.doc):
            with app.editing(row.doc):
                home = m.MovePlan(app.doc, {row.block.index})
                to = rng.choice([app.main, *app.files.values()])
                plan = home if to is app.doc else m.MovePlan(to, set(), home.moving)
                at, check = rng.choice(plan.places()), app.move_check(home, plan)
                said, before = check(at, ""), self.everyone(app)
                self.assertTrue(app.keep_place(home, plan, check, at, "", row.alias, row), app.note)
                if not any(said):
                    self.assertEqual(self.everyone(app), before, "it didn't mention this")

    def everyone(self, app: Any) -> list[list[str]]:
        """What every host gets with the unsaved edits."""
        with app.whole() as (path, _):
            return [gets(path, n) for n in NAMES]

    def test_edits_in_three_files(self) -> None:
        for seed in range(8):
            with self.subTest(seed=seed), contextlib.ExitStack() as stack:
                rng = random.Random(seed)
                paths = self.config(rng)
                app = self.start(paths[0])
                stack.callback(lambda: [s.close() for s, _ in app.open_files()])
                docs = [app.main, *(app.files[p] for p in paths[1:])]
                past = {0: [d.to_bytes() for d in docs]}
                for _ in range(12):
                    self.step(app, rng)
                    for store, d in app.open_files():
                        with open(store.copy, "rb") as f:
                            self.assertEqual(f.read(), d.to_bytes())
                    now = [d.to_bytes() for d in docs]
                    if len(app.undos) not in past or app.redos == []:
                        past[len(app.undos)] = now
                    self.assertEqual(past[len(app.undos)], now, "undo went somewhere else")
                before = self.everyone(app)
                self.assertTrue(app.save(), app.note)
                for path, d in zip(paths, docs):
                    with open(path, "rb") as f:
                        self.assertEqual(f.read(), d.to_bytes())
                self.assertEqual([gets(paths[0], n) for n in NAMES], before)


if __name__ == "__main__":
    unittest.main()
