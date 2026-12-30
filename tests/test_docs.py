"""The documentation against the program: links that go nowhere, and keys and options it doesn't have."""
from __future__ import annotations

import contextlib
import glob
import io
import os
import re
import unittest
from typing import Iterator

from helpers import SCRIPT, load

m = load()
ROOT = os.path.dirname(SCRIPT)
PAGES = [os.path.join(ROOT, "README.md"), *sorted(glob.glob(os.path.join(ROOT, "docs", "*.md")))]
SECTIONS = {"list": "Host list", "filter": "Typing a filter", "marked": "With hosts marked", "move": "Moving hosts",
            "form": "The form", "edit": "The form", "find": "Finding a setting", "keys": "Your keys",
            "failure": "When it doesn't connect", "settings": "Settings", "any": "On every screen", "mouse": "Mouse"}


def read(path: str) -> str:
    """A page without its code blocks, a # in those isn't a heading."""
    with open(path, encoding="utf-8") as f:
        return re.sub(r"(?ms)^ *```.*?^ *```$", "", f.read())


def anchors(text: str) -> set[str]:
    """What GitHub calls the headings. The second one with the same name gets -1."""
    found: set[str] = set()
    for title in re.findall(r"(?m)^#+ (.+?) *$", text):
        title = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", title)
        name = slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        n = 0
        while name in found:
            n += 1
            name = f"{slug}-{n}"
        found.add(name)
    return found


def links(text: str) -> Iterator[str]:
    """Where the links and images of a page go, except to other sites."""
    text = re.sub(r"`[^`\n]*`", "", text)
    for to in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
        if not re.match(r"[a-z]+:", to):
            yield to


def section(text: str, title: str) -> str:
    """What's below a heading, up to the next one that's as high."""
    found = re.search(rf"(?ms)^(#+) {re.escape(title)}\n(.*?)(?=^(?!\1#)#+ |\Z)", text)
    return found[2] if found else ""


class DocsTests(unittest.TestCase):
    def test_links(self):
        for page in PAGES:
            for to in links(read(page)):
                path, _, anchor = to.partition("#")
                there = os.path.normpath(os.path.join(os.path.dirname(page), path)) if path else page
                with self.subTest(page=os.path.relpath(page, ROOT), to=to):
                    self.assertTrue(os.path.exists(there), "no such file")
                    if anchor:
                        self.assertIn(anchor, anchors(read(there)))

    def test_index(self):
        index = set(links(read(os.path.join(ROOT, "docs", "README.md"))))
        self.assertEqual([p for p in map(os.path.basename, PAGES[1:]) if p not in index | {"README.md"}], [])

    def test_keys(self):
        text = read(os.path.join(ROOT, "docs", "keyboard.md"))
        for b in m.KEYS:
            there = section(text, SECTIONS[b.screen])
            for key in re.split(", |/(?=D)", b.keys):
                with self.subTest(section=SECTIONS[b.screen], key=key):
                    self.assertIn(key if b.screen == "mouse" else f"`{key}`", there)

    def test_options(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            m.parse_args(["--help"])
        text = read(os.path.join(ROOT, "docs", "command-line.md"))
        for option in set(re.findall(r"(?<![\w-])--?[a-zA-Z][a-z-]*", out.getvalue().partition("examples:")[0])):
            with self.subTest(option):
                self.assertRegex(text, rf"`[^`\n]*(?<![\w-]){option}(?![\w-])")


if __name__ == "__main__":
    unittest.main()
