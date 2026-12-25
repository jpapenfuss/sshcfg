"""Every function says what it's for, and every argument what it is. In the script and in the tests."""
from __future__ import annotations

import ast
import glob
import os
import re
import unittest
from typing import Iterator, Union

from helpers import SCRIPT

Def = Union[ast.FunctionDef, ast.ClassDef]


def functions(node: ast.AST, prefix: str = "", inside: bool = False) -> Iterator[tuple[str, Def, bool]]:
    """Every function and class below node: its dotted name, itself, and whether it's inside a function."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
            yield prefix + child.name, child, inside
            yield from functions(child, f"{prefix}{child.name}.", inside or isinstance(child, ast.FunctionDef))
        else:
            yield from functions(child, prefix, inside)


HERE = os.path.dirname(os.path.abspath(__file__))
CALLED_BY_UNITTEST = re.compile(r"(.*\.)?(test_\w+|setUp|tearDown|setUpClass|tearDownClass)")  # the name says it all


class DocumentedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SCRIPT) as f:
            cls.tree = ast.parse(f.read())
        cls.all = list(functions(cls.tree))
        cls.tests = []
        for path in sorted(glob.glob(os.path.join(HERE, "*.py"))):
            with open(path) as f:
                cls.tests += [(f"{os.path.basename(path)}: {name}", node, inside)
                              for name, node, inside in functions(ast.parse(f.read()))
                              if isinstance(node, ast.FunctionDef) and not CALLED_BY_UNITTEST.fullmatch(name)]
        assert cls.tests

    def test_docstrings(self):
        # up to three lines, one inside another function can speak for itself. So can an __init__
        self.assertEqual([name for name, node, inside in self.all if not ast.get_docstring(node) and not (
            node.end_lineno - node.lineno < 3 and (inside or name.endswith("__init__")))], [])
        # in the tests a short one can too, and so can a curses window
        self.assertEqual([name for name, node, inside in self.tests if not ast.get_docstring(node) and not (
            inside or node.end_lineno - node.lineno < 4 or name.endswith("__init__") or ": Screen." in name)], [])

    def test_hints(self):
        missing = []
        for name, node, _ in self.all + self.tests:
            if isinstance(node, ast.FunctionDef):
                a = node.args
                args = a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]
                missing += [f"{name}({x.arg})" for x in args if not x.annotation and x.arg not in ("self", "cls")]
                missing += [f"{name} ->"] * (not node.returns)
        self.assertEqual(missing, [])

    def test_hints_say_whats_inside(self):
        hints = [h for n in ast.walk(self.tree) for h in (getattr(n, "annotation", None), getattr(n, "returns", None)) if h]
        vague = []
        for hint in hints:
            full = {id(n.value) for n in ast.walk(hint) if isinstance(n, ast.Subscript)}
            vague += [f"line {n.lineno}: {ast.unparse(hint)}" for n in ast.walk(hint) if isinstance(n, ast.Name)
                      and n.id in ("Any", "Callable", "dict", "list", "set", "tuple") and id(n) not in full]
        self.assertEqual(vague, [])


if __name__ == "__main__":
    unittest.main()
