"""Every function says what it's for, and every argument what it is. In the script, and in what the tests share."""
import ast
import os
import unittest

from helpers import SCRIPT


def functions(node, prefix="", inside=False):
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
            yield prefix + child.name, child, inside
            yield from functions(child, f"{prefix}{child.name}.", inside or isinstance(child, ast.FunctionDef))
        else:
            yield from functions(child, prefix, inside)


HERE = os.path.dirname(os.path.abspath(__file__))
# None is all of it. Of a test file only the class others build on
SHARED = {"helpers.py": None, "run.py": None, "test_ui.py": "UiCase", "test_edit.py": "EditCase",
          "test_focus.py": "ListCase", "test_bulk.py": "BulkCase", "test_rejected.py": "AppCase",
          "test_saving.py": "SaveCase", "test_install.py": "InstallCase"}


class DocumentedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(SCRIPT) as f:
            cls.tree = ast.parse(f.read())
        cls.all = list(functions(cls.tree))
        for file, only in SHARED.items():
            with open(os.path.join(HERE, file)) as f:
                found = [x for x in functions(ast.parse(f.read())) if not only or x[0].split(".")[0] == only]
            assert found, file
            cls.all += [(f"{file}: {name}", node, inside) for name, node, inside in found
                        if not name.endswith((".__init__", ".setUp"))]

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
