"""Times what people do all day, on whatever is in ~/.ssh. Only for the container, it changes and saves the config."""
from __future__ import annotations

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from helpers import Tui  # noqa: E402

STEPS = (  # what, keys, what's on screen once it's done
    ("to the last host", "\x1b[F", "Defaults (Host *)"),
    ("filter by name", "/web19", "Filter: web19"),
    ("clear the filter", "\x1b", "q quit"),
    ("all keys", "K", "Used by"),
    ("back", "\x1b", "q quit"),
    ("problems", "p", "> Problems"),
    ("back", "\x1b", "q quit"),
    ("first host, open the form", "\x1b[He", "Esc back"),
    ("find a field", "/user\r", "> User"),
    ("change it", "\r", "Someone else..."),
    ("cancel", "\x1b", "Esc back"),
    ("unset the key", "/private\rx", "unsaved changes"),
    ("back to the list", "\x1b", "q quit"),
    ("what ssh will do", "v", "what ssh will do"),
    ("back", "\x1b", "q quit"),
    ("undo", "u", "Undid"),
    ("redo", "\x12", "unsaved changes"),
    ("see what changed", "s", "Save these changes?"),
    ("save", "y", "Saved"),
)


def main() -> None:
    """Print how long each step took. Goes on after one that never finished, so there's more to see than the first."""
    if not os.path.exists("/.dockerenv"):
        sys.exit("Only in the container, it saves over ~/.ssh/config.")
    home = os.path.expanduser("~")
    with tempfile.TemporaryDirectory() as empty:
        since = time.monotonic()
        t = Tui(home + "/.ssh/config", home, empty)
        t.settle = lambda: None  # type: ignore[method-assign]  # it waits for quiet, and that would count
        for what, keys, seen in (("start", "", "q quit"), *STEPS):
            if keys:
                t.redraw()
                since = time.monotonic()
                t.send(keys)
            try:
                t.wait_for(seen, 120)
                print(f"{what:28} {time.monotonic() - since:7.2f} s", flush=True)
            except AssertionError as e:
                print(f"{what:28} never saw {seen!r}\n{e}", flush=True)
        t.close()


if __name__ == "__main__":
    main()
