"""Every function says what it's for, and every argument what it is."""
import ast
import unittest

from helpers import SCRIPT


def functions(node, prefix="", inside=False):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
            yield prefix + child.name, child, inside
            yield from functions(child, f"{prefix}{child.name}.", inside or isinstance(child, ast.FunctionDef))
        else:
            yield from functions(child, prefix, inside)


class DocumentedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SCRIPT) as f:
            cls.all = list(functions(ast.parse(f.read())))

    def test_docstrings(self):
        # up to three lines, one inside another function can speak for itself. So can an __init__
        self.assertEqual([name for name, node, inside in self.all if not ast.get_docstring(node) and not (
            node.end_lineno - node.lineno < 3 and (inside or name.endswith("__init__")))], [])

    def test_hints(self):
        missing = []
        for name, node, _ in self.all:
            if isinstance(node, ast.FunctionDef):
                a = node.args
                args = a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]
                missing += [f"{name}({x.arg})" for x in args if not x.annotation and x.arg not in ("self", "cls")]
                missing += [f"{name} ->"] * (not node.returns)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
