"""What sshcfg says is all in one section of the file."""
from __future__ import annotations

import ast
import re
import string
import unittest
from collections import Counter
from typing import Iterator

from helpers import SCRIPT

# these put their arguments on screen
SAYS = {"message", "confirm", "prompt", "choose", "popup", "settled", "Item", "Bind", "Finding", "Fix", "Try", "Verdict", "ValueError",
        "NotChecked", "Rejected", "SaveCutOff", "fail", "print", "input"}


def blanks(text: str) -> set[str]:
    """The names in {}."""
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def literals(node: ast.AST) -> Iterator[ast.Constant]:
    """Strings a call gets, but not what's in calls of its own or only gets compared."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            yield child
        elif not isinstance(child, (ast.Call, ast.Compare, ast.Subscript, ast.Lambda)):
            yield from literals(child)


class TextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with open(SCRIPT, encoding="utf-8") as f:
            source = f.read()
        cls.tree = ast.parse(source)
        heads = [n for n, line in enumerate(source.split("\n"), 1) if line.startswith("# --- ")]
        cls.end = heads[1]
        cls.texts = {st.targets[0].id: st.value.value for st in cls.tree.body
                     if st.lineno in range(heads[0], heads[1]) and isinstance(st, ast.Assign)
                     and isinstance(st.targets[0], ast.Name) and isinstance(st.value, ast.Constant)}

    def test_nothing_is_left_over_and_no_name_counts_twice(self) -> None:
        self.assertGreater(len(self.texts), 2000)
        names = [n for n in ast.walk(self.tree) if isinstance(n, ast.Name) and n.id in self.texts]
        self.assertEqual(set(self.texts) - {n.id for n in names if isinstance(n.ctx, ast.Load)}, set())
        self.assertEqual([n for n, c in Counter(n.id for n in names if isinstance(n.ctx, ast.Store)).items() if c > 1], [])

    def test_every_blank_gets_filled(self) -> None:
        filled = set()
        for call in ast.walk(self.tree):
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "format" \
                    and isinstance(call.func.value, ast.Name) and call.func.value.id in self.texts:
                name = call.func.value
                filled.add(id(name))
                if not call.args:
                    with self.subTest(name.id, line=call.lineno):
                        self.assertEqual({k.arg for k in call.keywords}, blanks(self.texts[name.id]))
        # and one that has a blank never goes out without that
        for name in ast.walk(self.tree):
            if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Load) and id(name) not in filled:
                text = self.texts.get(name.id, "")
                if re.search(r"(?<!\$)\{[a-z_0-9]+[}:!]", text):
                    self.fail(f"line {name.lineno}: {name.id} still has its blanks")

    def test_functions_have_no_sentences_of_their_own(self) -> None:
        for call in ast.walk(self.tree):
            if isinstance(call, ast.Call) and call.lineno > self.end:
                func = call.func
                name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                for text in literals(call) if name in SAYS else ():
                    with self.subTest(text.value, line=text.lineno):
                        self.assertIsNone(re.search(r"[A-Za-z']{2,} [a-z']{2,}", text.value))

    def test_every_key_hint_starts_with_its_key(self) -> None:
        key = r"(Enter|Esc|Space|Tab|Any|Other|Up/Down|Ctrl-[A-Z]|[a-zK/*?]|\{\w+\})"
        lines = [(n, t) for n, t in self.texts.items() if re.search(r"(^|  )(Enter|Esc) [a-z{].*", t) and re.search(r"\S  \S", t)]
        self.assertGreater(len(lines), 15)
        for name, text in lines:
            for hint in filter(None, text.split("  ")):
                with self.subTest(name, hint=hint):
                    self.assertRegex(hint, rf"^{key}( |\{{|$)|^Type to ")

    def test_no_word_gets_compared_as_a_literal(self) -> None:
        # two words or more can't be a flag or an option, so it's ours or ssh's. Ours has to be the constant
        ours = {text for text in self.texts.values() if " " in text.strip()}
        for node in ast.walk(self.tree):
            for text in node.comparators + [node.left] if isinstance(node, ast.Compare) else ():
                if isinstance(text, ast.Constant) and text.value in ours:
                    with self.subTest(text.value, line=text.lineno):
                        self.assertIsInstance(node.ops[0], ast.In, "compared with a copy of the text")

    def test_code_never_looks_inside_its_own_text(self) -> None:
        # rewording a message must not change what sshcfg does, so nothing may go by a part of one
        looks = {"startswith", "endswith", "find", "index", "count", "split", "partition", "rpartition", "replace", "removeprefix",
                 "removesuffix"}
        fine = {("CONFIG", "replace"),  # puts it into ssh's text
                ("HELP", "endswith")}  # the same constant on both sides, to put it in the title row
        for node in ast.walk(self.tree):
            found = []
            if isinstance(node, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops):
                found = [(node.left, "in")]
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in looks:
                found = [(a, node.func.attr) for a in node.args]
            for text, how in found:
                if isinstance(text, ast.Name) and text.id in self.texts and (text.id, how) not in fine:
                    with self.subTest(text.id, line=text.lineno):
                        self.fail(f"goes by a part of the text, with {how}")


if __name__ == "__main__":
    unittest.main()
