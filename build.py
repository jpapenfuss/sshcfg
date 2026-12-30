#!/usr/bin/env python3
"""Put the sshcfg script together from src/sshcfg.

python3 build.py                 writes ./sshcfg, if anything changed
python3 build.py --force         also if somebody edited ./sshcfg by hand, which is gone then
python3 build.py --where 18433   says which source line that line of ./sshcfg comes from

The sources are a normal package, and this takes its imports out and joins the rest in the order of MODULES. It works on
the text, so every comment survives. The parts of App are a class each in ui/, and one class again in the script.
"""
from __future__ import annotations

import ast
import builtins
import hashlib
import os
import re
import sys
import tempfile
from contextlib import suppress
from typing import Iterator, NamedTuple, Union

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join("src", "sshcfg")
# the order of the script. Nothing may need what comes later, except for hints
MODULES: tuple[str, ...] = (
    "text.py", "screen.py", "model.py", "ssh.py", "notes.py", "hosts.py", "includes.py", "check.py", "effective.py",
    "groups.py", "commands.py", "keys.py", "files.py", "ways.py", "sharing.py", "problems.py", "failures.py",
    "testing.py", "store.py", "versions.py", "backups.py", "finding.py", "install.py", "ui/core.py",
    "ui/widgets.py", "ui/hints.py", "ui/changes.py", "ui/outside.py", "ui/adding.py", "ui/moving.py",
    "ui/backups.py", "ui/marked.py", "ui/sharing.py", "ui/form.py", "ui/newkey.py", "ui/forwards.py",
    "ui/options.py", "ui/algorithms.py", "ui/note.py", "ui/effective.py", "ui/keyscreen.py", "ui/problems.py",
    "ui/failure.py", "ui/hostlist.py", "ui/install.py", "ui/testing.py", "ui/ways.py", "cli.py",
)
HEADER, CORE, APP = "header.py", "ui/core.py", "ui/app.py"
BANNER = "# Built from src/sshcfg by build.py. Change it there, a change in here gets lost."
BUILT = ".sshcfg-built"  # the hash of what we wrote last, to notice if somebody edited that
HEADING = re.compile(r"# --- .+ ---")

Import = Union[ast.Import, ast.ImportFrom]


class BuildError(Exception):
    """What's wrong, and where."""


class Module(NamedTuple):
    """One source file."""
    name: str  # as in MODULES
    lines: list[str]
    tree: ast.Module
    library: dict[str, tuple[str, int]]  # from the standard library: name to what's imported, and the line
    ours: dict[str, tuple[str, int]]  # from other modules: name to which one
    hints: dict[str, tuple[str, int]]  # the same under TYPE_CHECKING
    star: bool  # has all of text.py
    defined: dict[str, int]  # at the top level

    def stop(self, line: int, text: str) -> BuildError:
        """An error about a line in here."""
        return BuildError(f"{os.path.join(SOURCE, self.name)}:{line}: {text}")


def is_part(name: str) -> bool:
    """Whether that module is one class with a part of App."""
    return name.startswith("ui/") and name not in (CORE, APP)


def target(name: str, node: ast.ImportFrom) -> str:
    """The module a relative import in name is about."""
    folder = name.split("/")[:-1]
    up = node.level - 1
    return "/".join([*folder[:len(folder) - up], *(node.module or "").split(".")]) + ".py"


def read_module(source: str, name: str) -> Module:
    """Read and parse one, and sort out its imports."""
    where = os.path.join(SOURCE, name)
    try:
        with open(os.path.join(source, name), encoding="utf-8") as f:
            text = f.read()
        tree = ast.parse(text)
        compile(text, where, "exec", dont_inherit=True)  # finds more than ast does
    except OSError as e:
        raise BuildError(f"{where}: {e.strerror}") from e
    except SyntaxError as e:
        raise BuildError(f"{where}:{e.lineno}: {e.msg}") from e
    m = Module(name, text.split("\n"), tree, {}, {}, {}, any(
        isinstance(n, ast.ImportFrom) and n.level and n.names[0].name == "*" for n in tree.body), {})
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            take_import(m, node, False)
        elif isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING":
            for sub in node.body:
                if not isinstance(sub, (ast.Import, ast.ImportFrom)):
                    raise m.stop(sub.lineno, "only imports go under TYPE_CHECKING")
                take_import(m, sub, True)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            define(m, node.name, node.lineno)
        else:
            for name, line in assigned(node):
                m.defined.setdefault(name, line)
    return m


def assigned(node: ast.AST) -> Iterator[tuple[str, int]]:
    """The names a statement sets, with their lines. Those in a comprehension or a lambda are its own."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        yield node.id, node.lineno
    if not isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.Lambda)):
        for child in ast.iter_child_nodes(node):
            yield from assigned(child)


def define(m: Module, name: str, line: int) -> None:
    """Note a function or class. Python would let the second one win."""
    if name in m.defined:
        raise m.stop(line, f"{name} is on line {m.defined[name]} already")
    m.defined[name] = line


def take_import(m: Module, node: Import, hint: bool) -> None:
    """Sort one import statement into library, ours or hints."""
    for alias in node.names:
        if isinstance(node, ast.ImportFrom) and node.level:
            if alias.asname:
                raise m.stop(node.lineno, "no as here, the script has no other name for it")
            if alias.name == "*":
                if target(m.name, node) != "text.py":
                    raise m.stop(node.lineno, "import * is for text.py only")
                continue
            (m.hints if hint else m.ours)[alias.name] = target(m.name, node), node.lineno
            continue
        what = f"from {node.module} import " if isinstance(node, ast.ImportFrom) else "import "
        if what == "from __future__ import " or alias.name == "TYPE_CHECKING":
            continue
        what += alias.name + (f" as {alias.asname}" if alias.asname else "")
        name = alias.asname or alias.name.split(".")[0]
        m.library[name] = what, node.lineno


class Blank(ast.NodeTransformer):
    """Takes the hints out of a tree, and keeps the names in them. Nothing looks those up when the script runs."""

    def __init__(self) -> None:
        self.names: dict[str, int] = {}

    def empty(self, hint: ast.expr) -> ast.expr:
        """Note the names in a hint, and return what to put there."""
        for n in ast.walk(hint):
            if isinstance(n, ast.Name):
                self.names.setdefault(n.id, n.lineno)
        return ast.copy_location(ast.Constant(None), hint)

    def visit(self, node: ast.AST) -> ast.AST:
        """Every kind of node that can have one."""
        self.generic_visit(node)
        for field in "annotation", "returns":
            if getattr(node, field, None) is not None:
                setattr(node, field, self.empty(getattr(node, field)))
        return node


def bound(body: list[ast.AST]) -> set[str]:
    """The names some code sets in its own scope: assigned, imported or defined in there."""
    out: set[str] = set()
    todo = list(body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.add(n.name)
            continue
        if isinstance(n, ast.Lambda):
            continue
        if isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):  # only := gets out of these
            out |= {w.target.id for w in ast.walk(n) if isinstance(w, ast.NamedExpr)}
            continue
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out |= {a.asname or a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
        todo += ast.iter_child_nodes(n)
    return out


def global_names(tree: ast.Module) -> dict[str, int]:
    """The names the code looks up at the top level or in builtins, with the first line of each.

    symtable would know, but Python versions differ in what it says about hints and comprehensions.
    """
    out: dict[str, int] = {}

    def visit(nodes: list[ast.AST], around: tuple[set[str], ...], own: set[str] | None = None) -> None:
        """around are the functions this is in, own is the class body it's in, which its methods can't see."""
        for n in nodes:
            if isinstance(n, ast.Name):
                if isinstance(n.ctx, ast.Load) and not any(n.id in names for names in around) and n.id not in (own or ()):
                    out[n.id] = min(n.lineno, out.get(n.id, n.lineno))
            elif isinstance(n, (ast.FunctionDef, ast.Lambda)):
                a = n.args
                visit([*getattr(n, "decorator_list", []), *a.defaults, *filter(None, a.kw_defaults)], around, own)
                body: list[ast.AST] = [n.body] if isinstance(n, ast.Lambda) else [*n.body]
                names = {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs, *filter(None, (a.vararg, a.kwarg))]}
                visit(body, (*around, names | bound(body)))
            elif isinstance(n, ast.ClassDef):
                visit([*n.decorator_list, *n.bases, *n.keywords], around, own)
                visit([*n.body], around, bound([*n.body]))
            elif isinstance(n, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                visit([n.generators[0].iter], around, own)
                names = {x.id for g in n.generators for x in ast.walk(g.target) if isinstance(x, ast.Name)}
                rest = [n.key, n.value] if isinstance(n, ast.DictComp) else [n.elt]
                visit([*rest, *(x for g in n.generators for x in [*g.ifs, g.target]), *(g.iter for g in n.generators[1:])], (*around, names))
            else:
                visit(list(ast.iter_child_nodes(n)), around, own)
    visit([*tree.body], ())
    return out


def needs(m: Module) -> tuple[dict[str, int], dict[str, int]]:
    """The global names a module uses when it runs, and those only in hints, each with a line."""
    blank = Blank()
    tree = ast.parse("\n".join(m.lines))
    blank.visit(tree)
    known = set(dir(builtins)) | {"__name__", "__file__", "TYPE_CHECKING"}
    used = {n: line for n, line in sorted(global_names(tree).items()) if n not in known}
    return used, {n: line for n, line in sorted(blank.names.items()) if n not in used and n not in known}


def check_names(m: Module, modules: dict[str, Module]) -> None:
    """Everything it uses is there by then, and everything it imports gets used."""
    order = [HEADER, *MODULES]
    order.insert(max((i + 1 for i, n in enumerate(order) if n.startswith("ui/")), default=0), APP)
    texts = {n for n in modules["text.py"].defined if not n.startswith("_")} if m.star and "text.py" in modules else set()
    used, hinted = needs(m)
    for name, line in used.items():
        if name not in m.defined and name not in m.library and name not in m.ours and name not in texts:
            raise m.stop(line, f"{name} is only imported for hints" if name in m.hints else f"{name} isn't defined or imported")
    for name, line in hinted.items():
        if not any(name in there for there in (m.defined, m.library, m.ours, m.hints, texts)):
            raise m.stop(line, f"{name} isn't defined or imported")
    for there in m.library, m.ours, m.hints:
        for name, (_, line) in there.items():
            if name not in used and name not in hinted:
                raise m.stop(line, f"{name} isn't used")
    if m.star and not texts & (used.keys() | hinted.keys()):
        raise m.stop(1, "nothing of text.py is used")
    for there in m.ours, m.hints:
        for name, (other, line) in there.items():
            if other not in modules or name not in modules[other].defined:
                raise m.stop(line, f"{other} has no {name}")
            if there is m.ours and order.index(other) >= order.index(m.name):
                raise m.stop(line, f"{other} comes later in the script. If {name} is only for hints, put it under TYPE_CHECKING")


def top_class(m: Module) -> ast.ClassDef:
    """The class of a file in ui/. It's the last thing in there, and in all but core.py the only one."""
    node = m.tree.body[-1]
    if not isinstance(node, ast.ClassDef):
        raise m.stop(node.lineno, "a class has to come last here")
    if ast.get_docstring(node) is None:
        raise m.stop(node.lineno, f"{node.name} needs a docstring")
    return node


def check_app(modules: dict[str, Module]) -> None:
    """The classes in ui/ can become one without anything changing."""
    if CORE not in modules:
        return
    methods: dict[str, str] = {}
    classes = [top_class(modules[n]) for n in MODULES if n == CORE or is_part(n)]
    names = {c.name for c in classes}
    for m, node in zip([modules[n] for n in MODULES if n == CORE or is_part(n)], classes):
        if m.name != CORE and [ast.unparse(b) for b in node.bases] != [classes[0].name]:
            raise m.stop(node.lineno, f"{node.name} has to be a {classes[0].name}")
        for item in node.body:
            for name, line in [(item.name, item.lineno)] if isinstance(item, ast.FunctionDef) else assigned(item):
                if name in methods and (methods[name] != m.name or not getattr(item, "decorator_list", [])):  # a setter can
                    raise m.stop(line, f"{methods[name]} has a {name} too")
                methods[name] = m.name
            for n in ast.walk(item):
                if not isinstance(n, (ast.Name, ast.Attribute)):
                    continue
                word = n.id if isinstance(n, ast.Name) else n.attr
                if isinstance(n, ast.Name) and word in names | {"super", "__class__"}:
                    raise m.stop(n.lineno, f"{word} is something else in the script, where all of this is one class")
                if word.startswith("__") and not word.endswith("__"):
                    raise m.stop(n.lineno, f"{word} means another name in each class")
    app = modules[APP]
    bases = [ast.unparse(b) for b in top_class(app).bases]
    if sorted(bases) != sorted(names):
        odd = sorted(names.symmetric_difference(bases)) or bases
        raise app.stop(top_class(app).lineno, f"App needs every class in ui/ once. Look at {', '.join(odd)}")


def body(m: Module) -> tuple[int, int]:
    """The lines of a module that go in the script, as a range that starts at 0."""
    if m.name == HEADER:
        return 0, len(m.lines)
    if is_part(m.name):
        node = top_class(m)
        first = node.body[0].end_lineno or 0
        above = m.tree.body[:-1]
    else:
        first = next((i for i, ln in enumerate(m.lines) if HEADING.fullmatch(ln)), -1)
        if first < 0:
            raise m.stop(1, "needs a heading like # --- name --- above the code")
        above = [n for n in m.tree.body if n.lineno <= first]
    for n in above:
        if not isinstance(n, (ast.Import, ast.ImportFrom)) and not (n is m.tree.body[0] and isinstance(n, ast.Expr)) and not (
                isinstance(n, ast.If) and ast.unparse(n.test) == "TYPE_CHECKING"):
            raise m.stop(n.lineno, "this wouldn't make it into the script. Only a docstring and imports go up here")
    for n in m.tree.body:
        if n not in above and isinstance(n, (ast.Import, ast.ImportFrom)):
            raise m.stop(n.lineno, "imports go above the heading")
    return first, len(m.lines)


def files_in(source: str) -> Iterator[str]:
    """Every Python file, named as in MODULES."""
    for folder, _, names in os.walk(source):
        for name in names:
            if name.endswith(".py") and name != "__init__.py":
                yield os.path.relpath(os.path.join(folder, name), source).replace(os.sep, "/")


def assemble(source: str) -> tuple[str, list[tuple[str, int]]]:
    """The script, and which file and line each of its lines comes from. source is the folder of the package."""
    wanted = [HEADER, *MODULES, *[APP] * (CORE in MODULES)]
    odd = sorted(set(files_in(source)) - set(wanted))
    if odd:
        raise BuildError(f"{os.path.join(SOURCE, odd[0])}: isn't in MODULES in build.py")
    modules = {name: read_module(source, name) for name in wanted}
    seen: dict[str, str] = {}
    for m in modules.values():
        for name, line in m.defined.items():
            if name in seen:
                raise m.stop(line, f"{seen[name]} has a {name} too")
            seen[name] = m.name
    for m in modules.values():
        if m.name != HEADER:
            check_names(m, modules)
    check_app(modules)
    check_library(modules)

    out: list[str] = []
    origin: list[tuple[str, int]] = []
    for name in [HEADER, *MODULES]:
        m = modules[name]
        start, end = body(m)
        while start < end and not m.lines[start].strip():
            start += 1
        while end > start and not m.lines[end - 1].strip():
            end -= 1
        # one blank line behind the header and between methods, two anywhere else
        for _ in range(0 if name == HEADER else 1 if is_part(name) or name == MODULES[0] else 2):
            out.append("")
            origin.append((name, start + 1))
        for i in range(start, end):
            text = m.lines[i]
            if name == CORE and i + 1 == top_class(m).lineno:
                text = text.replace(f"class {top_class(m).name}", "class App", 1)
            out.append(text)
            origin.append((name, i + 1))
            if name == HEADER and BANNER not in out and not m.lines[i + 1].startswith("#"):  # below the licence
                out.append(BANNER)
                origin.append((name, i + 1))
    text = "\n".join(out) + "\n"
    try:
        compile(text, "sshcfg", "exec", dont_inherit=True)
    except SyntaxError as e:
        name, line = origin[(e.lineno or 1) - 1]
        raise modules[name].stop(line, f"the script doesn't compile here: {e.msg}") from e
    return text, origin


def check_library(modules: dict[str, Module]) -> None:
    """The header has the imports from the standard library that the others need, and no more."""
    header = modules[HEADER]
    there = {what for what, _ in header.library.values()}
    needed = set()
    for m in modules.values():
        for what, line in m.library.values() if m is not header else ():
            if what not in there:
                raise m.stop(line, f"{HEADER} needs this too: {what}")
            needed.add(what)
    for what, line in header.library.values():
        if what not in needed:
            raise header.stop(line, f"nobody needs this: {what}")


def digest(data: bytes) -> str:
    """What goes in BUILT."""
    return hashlib.sha256(data).hexdigest()


def read_or_none(path: str) -> bytes | None:
    """A file's contents, None if there's no such file."""
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def build(root: str, force: bool = False) -> bool:
    """Write the script if it changed. Returns whether it did. force: even if somebody edited the old one."""
    text, origin = assemble(os.path.join(root, SOURCE))
    path, mark = os.path.join(root, "sshcfg"), os.path.join(root, BUILT)
    new, old, last = text.encode(), read_or_none(path), read_or_none(mark)
    if old == new:
        with suppress(OSError):  # a read-only folder has all it needs
            os.utime(path)  # or it looks older than the sources, and everybody builds again
            if last != digest(new).encode():
                write(mark, digest(new).encode(), 0o644)
        return False
    if old is not None and not force and last != digest(old).encode():
        ours, theirs = text.split("\n"), old.decode("utf-8", "replace").split("\n")
        first = next((i for i, (a, b) in enumerate(zip(ours, theirs)) if a != b), min(len(ours), len(theirs)) - 1)
        name, line = origin[min(first, len(origin) - 1)]
        raise BuildError(f"{path} isn't what the last build wrote, so somebody edited it. The first difference is on line {first + 1}, "
                         f"from {os.path.join(SOURCE, name)}:{line}. Put the change there, then build with --force")
    write(path, new, 0o755)
    write(mark, digest(new).encode(), 0o644)
    return True


def write(path: str, data: bytes, mode: int) -> None:
    """Swap a file in whole, others may be building or running it."""
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".sshcfg-build-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        os.unlink(temp)
        raise


def stale(root: str) -> bool:
    """Whether there's no script yet, or something it's made of is newer."""
    try:
        built = os.stat(os.path.join(root, "sshcfg")).st_mtime
    except FileNotFoundError:
        return True
    source = os.path.join(root, SOURCE)
    return any(os.stat(p).st_mtime > built for p in [os.path.abspath(__file__), *(os.path.join(source, n) for n in files_in(source))])


def main(argv: list[str]) -> int:
    """Returns the exit code."""
    try:
        if argv[:1] == ["--where"] and len(argv) == 2 and argv[1].isdigit():
            origin = assemble(os.path.join(ROOT, SOURCE))[1]
            if not 0 < int(argv[1]) <= len(origin):
                raise BuildError(f"sshcfg has {len(origin)} lines")
            name, line = origin[int(argv[1]) - 1]
            print(f"{os.path.join(SOURCE, name)}:{line}")
        elif argv in ([], ["--force"]):
            print("built sshcfg" if build(ROOT, bool(argv)) else "sshcfg is up to date")
        else:
            print(__doc__.strip())
            return 0 if argv in (["-h"], ["--help"]) else 2
    except BuildError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
