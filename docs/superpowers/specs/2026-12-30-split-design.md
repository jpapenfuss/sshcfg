# Splitting sshcfg into files

Status: approved 2026-12-30. The user asked for the split and picked the approach. Items marked **[call]** are the
designer's, and the user had them in front of them when they said "Looks good".

## Intent

sshcfg is one Python file of 24,000 lines. The user wants its components in separate files, and the release to stay what
it is: one script that can simply be dropped into place.

**[call]** We take the reason to be that it gets easier to work on: files one can read, changes that stay in one place,
several people or agents at once.

## Goals

- Source files that are normal Python: real imports, and each says itself what it needs
- One command that turns them into the script, with nothing but Python 3.9 or newer
- The released script stays readable, with its comments and docstrings, in one piece, `#!` line and all
- Proof that the split itself changes nothing

## Not part of this

- Other behaviour, new features, bug fixes. What turns up gets its own commit, before or after
- A Python package to install or import, on PyPI or elsewhere
- Untangling what the features of `App` call from each other. The split shows it, doing something about it is later work
- Shrinking the code

It would be a failure if the release needed a second file, an install step or a newer Python, or if a fix ever got made
in the built script and then lost with the next build.

## What's there now

Measured on 2026-12-30, the numbers will have moved a little by the time this gets built.

- A header (imports, `VERSION`), then 31 sections that start with `# --- name ---`. The first is all the text, 3,000
  lines and 2,327 names
- Every section but the text can reach every other one through what it uses, so as files they'd import each other in
  circles
- That's nearly all misplacement. 66 things are used by a section that comes before theirs, most of them helpers of a
  few lines like `clean()`, `few()` and `tilde()`. The only real circle across sections is `Store`, `Journal` and
  `Lease`
- `App` has 9,250 lines and 368 methods, under 21 comment headings like `# backups`. 125 of the methods get called from
  under another heading
- No two functions or classes at the top level share a name

What relies on the one file:

- `tests/helpers.py` loads and runs `sshcfg` in the top folder. Two test classes make a changed copy by replacing text
  around `VERSION = `, and `test_text.py` finds the text by the first two section headings
- `mypy.ini`, `docs/screenshots.py`, `tests/scale/Dockerfile`
- The GitHub workflow runs the tests in containers with the repository mounted read-only
- The Homebrew formula and the README download the release asset `sshcfg`. Neither has to change

## Approaches

- **A. Real modules, flattened by a build script.** Picked. Normal files with imports, which the build takes out again
  before it joins the rest in order. Costs moving the misplaced helpers first
- **B. Pieces glued together.** The same without imports. Quicker, but no piece says what it needs, editors see
  undefined names everywhere, and the circles stay
- **C. A zip that Python can run.** Hardly any build, but then the release isn't a script to read or patch

## Layout

```
build.py                 tracked
src/sshcfg/
  header.py              #!, licence, docstring, every import from the standard library, VERSION
  text.py                all the text and the tables, as now
  model.py  hosts.py  groups.py  includes.py  keys.py  ssh.py  problems.py  store.py  ...
  ui/
    core.py              class Core: what App keeps, and the methods everything needs
    widgets.py  form.py  moving.py  backups.py  sharing.py  forwards.py  ...
    app.py               class App(Core, Widgets, Form, ...), nothing else
  cli.py                 startup, --list, --check, main()
sshcfg                   built, not tracked
```

- **[call]** One file per section, small neighbours together: line model with options, shell history with ssh commands,
  `Store`, `Journal` and `Lease` in `store.py`. The names above are examples, the plan settles them
- **[call]** The helpers that measure and clean text for the screen (`clean`, `cells`, `fit`, `pad`, `GAP` and so on)
  get a file of their own near the start. Half of the program uses them
- **[call]** All the text stays in one file. That's on purpose since the text got pulled together: one place to read and
  reword it
- **[call]** `App`'s files follow its 21 headings. Nothing moves between them in this work

## The source files

A module has a docstring, then imports, then its section heading (`# --- name ---`) and the code.

- Imports from the standard library stay at the top of each file that needs them, so the file says what it uses
- Modules import names from each other, not modules: `from .model import Document`, never `model.Document`. That's what
  lets the build drop the line
- `from .text import *` is fine for the text only. The few names in there with an underscore get imported by name
- What's only for type hints goes under `if TYPE_CHECKING:`, and may come from a later module
- The few imports inside functions stay where they are, for startup time

A file in `ui/` has one class, `class Backups(Core):`, with a docstring and then its comment heading and methods. A
method can call one from another file through `self`, as now.

## The build

`python3 build.py` writes `sshcfg` and makes it executable. The list of modules in it, in order, is the order of the
release.

1. `header.py` as it is
2. Each module from its section heading on. What's above, docstring and imports, is left out
3. `ui/core.py` the same way, with `class Core:` turned into `class App:`. Then the body of each `ui/` class, without
   the `class` line and its docstring, so in the release `App` is one class as before. `ui/app.py` adds nothing to the
   release
4. The rest

It works on the text and never prints parsed code, so every comment and blank line survives. The same sources give the
same bytes on any machine and any Python from 3.9 on.

It stops with file and line if:

- a module uses a name it doesn't define or import, or imports one it doesn't use
- a module imports, outside of `TYPE_CHECKING`, from one that comes later
- an import from the standard library isn't in `header.py`, or one in there isn't needed by anybody
- there's anything but a docstring and imports above a section heading
- two modules define the same name at the top level, or two `ui/` classes the same method
- `ui/app.py` doesn't list every `ui/` class, or a file in `src/` isn't in the list
- the result doesn't compile
- `sshcfg` isn't what the last build wrote, so somebody edited it. The build keeps a copy of its last output next to it,
  untracked. It shows the change and stops, `--force` goes ahead and saves the edited one. Otherwise a fix made in the wrong file would be gone
  without a word, and git doesn't show it anymore

**[call]** `python3 build.py --where 18433` says which source file and line that line of the built script comes from,
for tracebacks.

**[call]** The built script starts like today's, plus one comment line that says it's built and from where. That line
comes last, in a commit of its own, so it doesn't get in the way of comparing.

## Tests and checks

- The tests keep running against the built `sshcfg`. That's what people get. None of them import from `src/`
- `tests/run.py` builds first. `tests/helpers.py` builds if a source file is newer than `sshcfg`, for running a single
  class. A build that would write what's there already writes nothing, so both work where the repository is read-only
- mypy keeps checking the built script, strictly, as now. **[call]** It checks the modules outside `ui/` as well. Not
  `ui/`, where methods come from other files' classes and mypy would complain about each
- A new test file for `build.py`: every reason to stop, that building twice gives the same, and `--where`
- `test_documented.py`, `test_text.py` and the two test classes that change a copy go on working on the built script.
  Its headings stay

## GitHub and releases

- The workflow builds once at the start of each job, before the repository gets mounted read-only into a container
- **[call]** A tag `v*` starts a new workflow: build, then the tests on all images and both macOS versions, and only
  then a release with `sshcfg` attached, both in one step. So `releases/latest/download/sshcfg` never points at a
  release without the file. It stops if the tag isn't `VERSION`. The notes are the tag's message, and can be edited
  after. The Homebrew formula stays a step by hand, it's in another repository
- `sshcfg` in the top folder goes into `.gitignore` as `/sshcfg`. **[call]** It isn't tracked: every change would be in
  the history twice, the two could drift apart, and branches would conflict over it. A fresh clone then needs
  `python3 build.py` before `./sshcfg` works. The user was asked about this together with the approach
- README, `docs/getting-started.md` and the comment in the scale `Dockerfile` say so

## Order of work

Nothing else may be changing `sshcfg` meanwhile, or it gets lost in the moves. So first `docs-library` goes to `main`,
with everything in it, and the split starts from there.

1. **The build, with everything in one module.** `header.py` and one more file. The output has to be today's `sshcfg`
   byte for byte. The tests, GitHub and the docs switch over here, and `sshcfg` stops being tracked
2. **Put the misplaced things where they belong,** still in one file, until no section uses a later one. Nothing but
   moves: a check compares the parsed top-level statements before and after, the same ones in another order. Before
   that, in a commit of its own: `Names`, a type alias inside `App` that hints under several headings use, moves out of
   the class. In separate classes they couldn't see it
3. **Cut it into modules,** all but `App`. The output stays byte for byte what step 2 left
4. **Cut up `App`.** The same, byte for byte
5. **The release workflow, the comment line, the docs**

After each step the whole suite runs on a machine that isn't the MacBook, and on GitHub with all images. Each step is a
branch of its own and goes to `main` before the next one starts.

A throwaway version of steps 3 and 4 already worked in memory: cut into 53 pieces, 21 of them from `App`, and put back
together without a byte of difference.

`git blame` on the new files needs `-C -C` to see past the moves. Step 1 is a rename for git, so `git log --follow` gets
through that one.

## Left to the builder

- The exact files and where each of the 66 things goes
- How the build finds names (`symtable`, `ast`), and how its errors read
- Whether steps 3 and 4 are one commit per file or a few larger ones, as long as each builds the same bytes
