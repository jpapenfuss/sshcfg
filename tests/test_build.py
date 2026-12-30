"""build.py: the script it makes, and everything it refuses."""
from __future__ import annotations

import contextlib
import io
import os
import stat
import tempfile
import time
import unittest
from unittest import mock

import helpers
from helpers import SCRIPT, write

b = helpers.builder()
ROOT = os.path.dirname(SCRIPT)
MODULES = ("text.py", "a.py", "b.py", "ui/core.py", "ui/x.py", "end.py")
FILES = {
    "header.py": '#!/bin/python\n"""It."""\nfrom __future__ import annotations\n\nimport os\n\nVERSION = "1"\n',
    "text.py": '"""T."""\nfrom __future__ import annotations\n\n# --- text ---\n# about it\nHELLO = "hi"\n_OWN = "x"\n',
    "a.py": '"""A."""\nfrom __future__ import annotations\n\nfrom typing import TYPE_CHECKING\n\nfrom .text import _OWN\n\nif TYPE_CHECKING:\n'
            '    from .b import B\n\n\n# --- a ---\n\ndef a(b: B) -> str:\n    return _OWN  # why\n\n\n\n',
    "b.py": '"""B."""\nfrom __future__ import annotations\n\nimport os\n\nfrom .a import a\nfrom .text import *\n\n# --- b ---\n\nclass B:\n'
            '    def b(self) -> str:\n        return a(self) + HELLO + os.sep\n\n\n# --- more b ---\n\nC = B()\n',
    "ui/core.py": '"""Core."""\nfrom __future__ import annotations\n\nfrom ..b import B\n\n# --- interface ---\n\nKEY = "k"\n\n\nclass Core(B):\n'
                  '    """All of it."""\n    seen = 0\n\n    def one(self) -> str:\n        return self.two()\n',
    "ui/x.py": '"""X."""\nfrom __future__ import annotations\n\nfrom .core import KEY, Core\n\n\nclass X(Core):\n    """More of it."""\n\n'
               '    # more\n\n    def two(self) -> str:\n        return KEY\n',
    "ui/app.py": '"""App."""\nfrom .core import Core\nfrom .x import X\n\n\nclass App(X, Core):\n    """Everything."""\n',
    "end.py": '"""End."""\nfrom __future__ import annotations\n\nfrom .header import VERSION\nfrom .ui.app import App\n\n# --- end ---\n\n'
              'print(App().one(), VERSION)\n',
}
BUILT = '''#!/bin/python
# Built from src/sshcfg by build.py. Change it there, a change in here gets lost.
"""It."""
from __future__ import annotations

import os

VERSION = "1"

# --- text ---
# about it
HELLO = "hi"
_OWN = "x"


# --- a ---

def a(b: B) -> str:
    return _OWN  # why


# --- b ---

class B:
    def b(self) -> str:
        return a(self) + HELLO + os.sep


# --- more b ---

C = B()


# --- interface ---

KEY = "k"


class App(B):
    """All of it."""
    seen = 0

    def one(self) -> str:
        return self.two()

    # more

    def two(self) -> str:
        return KEY


# --- end ---

print(App().one(), VERSION)
'''


class BuildCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.script = os.path.join(self.root, "sshcfg")
        for name, text in FILES.items():
            self.put(name, text)
        patch = mock.patch.object(b, "MODULES", MODULES)
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, name: str, text: str) -> None:
        """Write one source file."""
        path = os.path.join(self.root, "src", "sshcfg", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write(path, text)

    def built(self) -> str:
        """What the script says now."""
        with open(self.script) as f:
            return f.read()


class ScriptTests(BuildCase):
    def test_joins_in_order(self) -> None:
        self.assertTrue(b.build(self.root))
        self.assertEqual(self.built(), BUILT)
        self.assertEqual(stat.S_IMODE(os.stat(self.script).st_mode), 0o755)

    def test_same_twice(self) -> None:
        b.build(self.root)
        os.utime(self.script, (1, 1))
        self.assertTrue(b.stale(self.root))
        self.assertFalse(b.build(self.root))
        self.assertEqual(self.built(), BUILT)
        self.assertFalse(b.stale(self.root), "or every test builds again")
        self.put("a.py", FILES["a.py"].replace("# why", "# because"))
        self.assertTrue(b.build(self.root))
        self.assertIn("# because", self.built())

    def test_where(self) -> None:
        text, origin = b.assemble(os.path.join(self.root, "src", "sshcfg"))
        lines = text.split("\n")
        self.assertEqual(len(origin), len(lines) - 1)
        for line, (name, n) in zip(lines, origin):
            if line and line not in ("class App(B):", b.BANNER):
                self.assertEqual(FILES[name].split("\n")[n - 1], line)
        self.assertEqual({name for name, _ in origin}, {"header.py", *MODULES})

    def test_command_line(self) -> None:
        for args, code, said in (([], 0, "built sshcfg\n"), ([], 0, "sshcfg is up to date\n"), (["--where", "10"], 0, "src/sshcfg/text.py:4\n"),
                                 (["--where", "999"], 1, "sshcfg has 54 lines\n"), (["--what"], 2, b.__doc__.strip() + "\n")):
            out = io.StringIO()
            with self.subTest(args), mock.patch.object(b, "ROOT", self.root), contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.assertEqual((b.main(args), out.getvalue()), (code, said))

    def test_edited_by_hand(self) -> None:
        b.build(self.root)
        edited = BUILT.replace("return KEY", "return KEY * 2")
        write(self.script, edited)
        self.put("text.py", FILES["text.py"].replace("hi", "hello"))  # that's no reason to point there
        self.assertTrue(b.stale(self.root), "nobody should test that one")
        with self.assertRaises(b.BuildError) as said:
            b.build(self.root)
        self.assertIn("\n-        return KEY\n+        return KEY * 2\n", str(said.exception))
        self.assertNotIn("hello", str(said.exception))
        self.assertEqual(self.built(), edited)
        self.assertTrue(b.build(self.root, force=True))
        self.assertIn("hello", self.built())
        with open(self.script + ".edited") as f:
            self.assertEqual(f.read(), edited)

    def test_the_same_change_in_the_source(self) -> None:
        b.build(self.root)
        write(self.script, BUILT.replace("return KEY", "return KEY * 2"))
        self.put("ui/x.py", FILES["ui/x.py"].replace("return KEY", "return KEY * 2"))
        self.assertFalse(b.build(self.root))
        self.assertFalse(b.stale(self.root))

    def test_one_we_never_built(self) -> None:
        write(self.script, "somebody's\n")
        with self.assertRaises(b.BuildError):
            b.build(self.root)

    def test_killed_halfway(self) -> None:
        b.build(self.root)
        self.put("a.py", FILES["a.py"].replace("# why", "# because"))
        with mock.patch.object(b.os, "replace", side_effect=[None, KeyboardInterrupt]), self.assertRaises(KeyboardInterrupt):
            b.build(self.root)
        self.assertTrue(b.build(self.root))
        real = os.replace

        def last_one(old: str, new: str) -> None:
            """Dies between the script and its copy."""
            if new.endswith(b.BUILT):
                raise KeyboardInterrupt
            real(old, new)
        self.put("a.py", FILES["a.py"].replace("# why", "# so"))
        with mock.patch.object(b.os, "replace", last_one), self.assertRaises(KeyboardInterrupt):
            b.build(self.root)
        self.put("a.py", FILES["a.py"])
        self.assertTrue(b.build(self.root), "nobody edited anything")

    def test_saved_while_it_builds(self) -> None:
        read = b.read_module
        for folder, _, names in os.walk(self.root):
            for name in (".", *names):
                os.utime(os.path.join(folder, name), (1, 1))
        os.utime(os.path.join(self.root, "src", "sshcfg", "b.py"))  # some time before that
        time.sleep(0.02)

        def slow(source: str, name: str) -> object:
            """Somebody saves a.py right after we read it."""
            m = read(source, name)
            if name == "a.py":
                self.put("a.py", FILES["a.py"].replace("# why", "# because"))
            return m
        with mock.patch.object(b, "read_module", slow):
            b.build(self.root)
        self.assertTrue(b.stale(self.root))

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_a_read_only_folder(self) -> None:
        b.build(self.root)
        self.addCleanup(os.chmod, self.root, 0o700)
        os.chmod(self.root, 0o500)
        self.assertFalse(b.build(self.root))
        self.put("a.py", FILES["a.py"].replace("# why", "# because"))
        err = io.StringIO()
        with mock.patch.object(b, "ROOT", self.root), contextlib.redirect_stderr(err):
            self.assertEqual(b.main([]), 1)
        self.assertIn("Permission denied", err.getvalue())

    def test_the_real_one(self) -> None:
        with mock.patch.object(b, "MODULES", REAL), open(SCRIPT, encoding="utf-8") as f:
            self.assertEqual(b.assemble(os.path.join(ROOT, "src", "sshcfg"))[0], f.read())


REAL = b.MODULES


class StopTests(BuildCase):
    def stops(self, name: str, old: str, new: str, says: str) -> None:
        """Swap old for new in one file, and see what the build says about that."""
        with self.subTest(says):
            self.assertIn(old, FILES[name])
            self.put(name, FILES[name].replace(old, new, 1))
            try:
                with self.assertRaises(b.BuildError) as said:
                    b.assemble(os.path.join(self.root, "src", "sshcfg"))
                self.assertIn("src/sshcfg/" + says, str(said.exception))
            finally:
                self.put(name, FILES[name])

    def test_names(self) -> None:
        self.stops("a.py", "return _OWN", "return HELLO", "a.py:15: HELLO isn't defined or imported")
        self.stops("a.py", "-> str", "-> Path", "a.py:14: Path isn't defined or imported")
        self.stops("a.py", "return _OWN", "return _OWN or B()", "a.py:15: B is only imported for hints")
        self.stops("a.py", "return _OWN", "return ''", "a.py:6: _OWN isn't used")
        self.stops("b.py", " + os.sep", "", "b.py:4: os isn't used")
        self.stops("b.py", " + HELLO", "", "b.py:1: nothing of text.py is used")
        self.stops("a.py", "import _OWN", "import _OWN, GONE", "a.py:6: GONE isn't used")
        self.stops("a.py", "return _OWN", "return _OWN + GONE\n\n\nfrom .text import GONE", "a.py:18: text.py has no GONE")

    def test_a_name_thats_not_there(self) -> None:
        self.stops("b.py", "import a\n", "import a, z\n\n# --- b ---\nz()\n", "b.py:6: a.py has no z")

    def test_order(self) -> None:
        self.stops("a.py", "if TYPE_CHECKING:\n    from .b import B", "from .b import B",
                   "a.py:8: b.py comes later in the script. If B is only for hints, put it under TYPE_CHECKING")

    def test_a_loop_variable_is_nobodys_name(self) -> None:
        self.put("text.py", FILES["text.py"] + "L = [n for n in HELLO]\n")
        self.put("a.py", FILES["a.py"] + "D = {n: 1 for n in 'x' if n}\n")
        b.build(self.root)
        self.assertIn("D = {n: 1 for n in 'x' if n}", self.built())

    def test_library(self) -> None:
        self.stops("b.py", "import os\n", "import os\nimport re\n", "b.py:5: re isn't used")
        self.stops("b.py", "C = B()", "C = B(), re.I", "b.py:18: re isn't defined or imported")
        self.stops("header.py", "import os\n", "import os\nimport re\n", "header.py:6: nobody needs this: import re")
        self.stops("header.py", "import os\n", "", "b.py:4: header.py needs this too: import os")

    def test_what_would_get_lost(self) -> None:
        self.stops("b.py", "# --- b ---", "Y = 1\n\n# --- b ---", "b.py:9: this wouldn't make it into the script")
        self.stops("b.py", "# --- b ---\n", "", "b.py:10: this wouldn't make it into the script")
        self.stops("text.py", "# --- text ---", "# text", "text.py:1: needs a heading")
        self.stops("b.py", "C = B()", "from .text import _OWN\nC = B(), _OWN", "b.py:18: imports go above the heading")
        self.put("stray.py", "")
        self.stops("a.py", "why", "why", "stray.py: isn't in MODULES")

    def test_the_same_name_twice(self) -> None:
        self.stops("b.py", "class B:", "def a() -> None:\n    pass\n\n\nclass B:", "b.py:")
        self.stops("text.py", "_OWN = ", "C = 1\n_OWN = ", "b.py:18: text.py has a C too")
        self.stops("a.py", "def a(", "def a() -> None:\n    pass\n\n\ndef a(", "a.py:18: a is on line 14 already")

    def test_classes(self) -> None:
        self.stops("ui/x.py", "def two(", "def one(self) -> None:\n        pass\n\n    def two(", "ui/x.py:12: ui/core.py has a one too")
        self.stops("ui/x.py", "    # more", "    seen = 1\n\n    # more", "ui/x.py:10: ui/core.py has a seen too")
        self.stops("ui/x.py", "return KEY", "return KEY + super().one()", "ui/x.py:13: super is something else in the script")
        self.stops("ui/x.py", "return KEY", "return KEY + X.__name__", "ui/x.py:13: X is something else in the script")
        self.stops("ui/x.py", "return KEY", "return KEY + self.__k", "ui/x.py:13: __k means another name in each class")
        self.stops("ui/x.py", '    """More of it."""\n', "", "ui/x.py:7: X needs a docstring")
        self.stops("ui/x.py", "class X(Core)", "class X(Core, str)", "ui/x.py:7: X has to be a Core")
        self.stops("ui/app.py", "from .x import X\n\n\nclass App(X, Core)", "\n\nclass App(Core)", "ui/app.py:5: App needs every class in ui/ once. Look at X")
        self.stops("ui/app.py", '    """Everything."""', '    """Everything."""\n    more = 1', "ui/app.py:6: this file doesn't get into the script")
        self.stops("ui/x.py", "class X(Core)", "@print\nclass X(Core)", "ui/x.py:8: X has to be a Core and nothing else")
        self.stops("ui/x.py", "        return KEY\n", "        return KEY\n\n\nlast = 1\n", "ui/x.py:16: a class has to come last here")
        self.stops("ui/x.py", "def two(self)", "def two(self, k=one)", "ui/x.py:12: one isn't defined")
        self.stops("ui/app.py", "from .x import X\n", "", "ui/app.py:5: X isn't defined or imported")

    def test_what_only_a_package_can_do(self) -> None:
        self.stops("a.py", "return _OWN", "return _OWN\n\n\ndef len() -> None:\n    pass", "a.py:18: in the script, this len would be everybody's len")
        self.stops("a.py", "return _OWN", "return _OWN\n\n\nos = 1", "a.py:18: in the script, this os would be everybody's os")
        self.stops("a.py", "return _OWN", "global Z\n    Z = 1\n    return _OWN", "a.py:15: no global here")
        self.stops("a.py", "return _OWN", "from .text import HELLO\n    return _OWN + HELLO", "a.py:15: the script has nothing to import this from")
        self.stops("b.py", "C = B()", "if TYPE_CHECKING:\n    from .text import _OWN\nC: _OWN = B()", "b.py:18: imports go above the heading")
        self.stops("end.py", "from .ui.app import App\n", "from .ui.app import App\nfrom .ui.core import Core\n\nif TYPE_CHECKING:\n    from .ui.x import X\n",
                   "end.py:")
        self.stops("a.py", "import _OWN", "import _OWN as z", "a.py:6: no as here")
        self.stops("b.py", "from .a import a", "from .a import *", "b.py:6: import * is for text.py only")
        self.stops("a.py", "    from .b import B", "    from .b import B\n    x = 1", "a.py:10: only imports go under TYPE_CHECKING")

    def test_the_class_of_a_part(self) -> None:
        self.stops("end.py", "print(App().one(), VERSION)", "print(App().one(), VERSION, Core)", "end.py:9: Core isn't defined or imported")
        self.put("end.py", FILES["end.py"].replace("import App\n", "import App\nfrom .ui.core import Core\n").replace("VERSION)", "VERSION, Core)"))
        with self.assertRaisesRegex(b.BuildError, "end.py:6: the script has no Core, only App"):
            b.assemble(os.path.join(self.root, "src", "sshcfg"))

    def test_a_default_that_would_find_a_method(self) -> None:
        self.put("text.py", FILES["text.py"] + "one = 1\n")
        self.put("ui/x.py", FILES["ui/x.py"].replace("from .core", "from ..text import *\nfrom .core").replace("def two(self)", "def two(self, k=one)"))
        with self.assertRaisesRegex(b.BuildError, "ui/x.py:13: in the script this one is the one of ui/core.py"):
            b.assemble(os.path.join(self.root, "src", "sshcfg"))

    def test_code_that_isnt(self) -> None:
        self.stops("a.py", "return _OWN", "return (_OWN", "a.py:")
        self.stops("a.py", "return _OWN", "return _OWN\n    global b", "a.py:")


if __name__ == "__main__":
    unittest.main()
