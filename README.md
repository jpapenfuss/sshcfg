# sshcfg

A terminal UI for `~/.ssh/config`. Pick a host and connect, or edit hosts, keys and defaults without having to remember `ssh_config` syntax. Inspired by [sshs](https://github.com/quantumsheep/sshs), which picks and connects but doesn't edit.

<img src="docs/screenshots/hosts.png" width="706" alt="The host list: hosts in groups with address, user and key, and below them the settings of the highlighted one">

That file is where ssh keeps names for your servers. Once it has a host called `web1` with an address, user, port and key, `ssh web1` does the same as `ssh -p 2222 -i ~/.ssh/id_work deploy@10.0.0.5`, with or without sshcfg. The file doesn't have to exist yet.

Each host is one form. Pickers open next to the setting they change, and the bottom of the screen says what the setting does:

<img src="docs/screenshots/form.png" width="706" alt="The form of a host, with a list of hosts to jump through open next to the setting">

It also:

- **Finds out why a login fails,** and offers what to try next. `t` tests one host, or all the marked ones.
- **Finds mistakes ssh doesn't mention,** like a setting that never counts because an earlier line already set it.
- **Turns commands you already use into hosts,** pasted or from your shell history.
- **Makes keys and installs them** on your servers, and shows which host uses which.
- **Changes many hosts at once,** and keeps them in groups or in several files.
- **Leaves your file alone.** It only touches the lines you change, shows a diff before saving and keeps the old version of every save.

## Install

You need Python 3.9 or newer and OpenSSH. No packages.

With [Homebrew](https://brew.sh), on macOS or Linux:

```sh
brew install jpapenfuss/tap/sshcfg
```

Without it, sshcfg is a single file. Put it anywhere on your `PATH`:

```sh
mkdir -p ~/.local/bin
curl -fsSLo ~/.local/bin/sshcfg https://github.com/jpapenfuss/sshcfg/releases/latest/download/sshcfg
chmod 755 ~/.local/bin/sshcfg
```

That gets the latest release, and running it again updates. From a clone, `make` puts the script together, or `python3 build.py` if you don't have make. Then try it with `./sshcfg`, or run `install -m 755 sshcfg ~/.local/bin/sshcfg`.

If your shell then can't find `sshcfg`, that folder isn't on your `PATH`. Add this line to `~/.zshrc` or `~/.bashrc` and open a new terminal:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

Run `sshcfg`. `sshcfg web` starts with the hosts that match `web`, and `Enter` connects.

Developed on macOS with OpenSSH 10.2, and tested on Ubuntu 24.04 with real logins, by key and by password. It also runs on Alpine, Rocky Linux 9 and openSUSE Leap, and works with the ssh clients of Debian and Ubuntu from OpenSSH 7.6 on. What an old ssh can't do isn't offered.

## Your first server

1. Press `a` and make up a short name, `web1` say.
2. Press `Enter` on `Address` and paste what you give ssh now, like `ssh -p 2222 deploy@10.0.0.5`.
3. `Esc` goes back to the list, `s` shows what will change and `y` saves it.
4. `Enter` connects. If ssh gives up, press `w` right there to find out why.

[Getting started](docs/getting-started.md) goes through it step by step, with keys and jump hosts.

## Keyboard

The bottom of the screen shows the main keys, `?` shows all of them. Capitals and small letters are different keys.

| | |
|---|---|
| Arrows, `j`, `k` | Move |
| `/` | Find a host |
| `Enter` | Connect |
| `e`, `a`, `d` | Edit, add, delete |
| `Space` | Mark hosts, to change several at once |
| `t`, `w` | Test the login, connect another way |
| `K` | Your keys |
| `u`, `s` | Undo, save |
| `q` | Quit |

The rest is in [Keyboard and mouse](docs/keyboard.md). While the mouse is on, [selecting text takes a key](docs/keyboard.md#mouse).

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | Install it, add your first server, connect |
| [Keyboard and mouse](docs/keyboard.md) | Every key on every screen |
| [Command line](docs/command-line.md) | Options, output for scripts, Tab completion, settings files |
| [Hosts](docs/hosts.md) | Add, find, group and move them, notes, included files, change several at once |
| [Settings of a host](docs/settings.md) | The form, defaults, every other ssh option, port forwards, problems |
| [SSH keys](docs/ssh-keys.md) | See who uses which, make one, install it on a server |
| [Connecting](docs/connecting.md) | Test a login, connect another way, find out why it fails |
| [Saving and safety](docs/saving.md) | Undo, backups, crashes, sharing a config, what sshcfg does to your files |
| [Troubleshooting](docs/troubleshooting.md) | What a message means and what to do about it |

## Working on it

The source is in `src/sshcfg`, and `make` puts it together into the one script. All that does is run `python3 build.py`. Don't change `sshcfg` itself: git ignores it, and the build stops if somebody did and shows what they changed. For a line number from a traceback, `python3 build.py --where 18433` says where that is in the source.

- `text.py` has everything sshcfg says, and the tables of options. Reword things there
- The other modules in `src/sshcfg` know about configs, keys and ssh, and don't draw anything. `cli.py` has `main()`
- `ui/` has the interface. It's one class, `App`, in a file for each feature. They all build on `ui/core.py`
- `build.py` has the order of the files. None may need a later one, and the build says so if one does

To release, set `VERSION` in `src/sshcfg/header.py`, commit that, and push a tag like `v0.3.0` with the notes as its message: `git tag -a v0.3.0`. GitHub runs all the tests, then puts out the release with the script. If one fails there's no release: fix it, then delete the tag and push it again on the new commit. The [Homebrew formula](https://github.com/jpapenfuss/homebrew-tap) needs the new version and checksum by hand.

## Tests

```sh
python3 tests/run.py
```

They drive the real program in a pseudo-terminal, with a fake `ssh` for connecting and the real one for checking configs. Your own `~/.ssh` isn't touched. They test the built script, and build it first if they have to.

`run.py` runs several at a time and takes a few minutes: three to seven on GitHub's machines, one and a half on one with 48 cores. `python3 -B -m unittest discover -s tests` does the same one by one and takes longer than that. For a single class: `cd tests && python3 -B -m unittest test_edit.KeyTests`. `-B` keeps Python from leaving `__pycache__` folders behind.

Functions have docstrings and full type hints, and a test keeps it that way. To check the hints: `pipx run mypy==2.5.0`, after a build. The settings are in `mypy.ini`. GitHub also checks the modules one by one, see `types` in `.github/workflows/tests.yml`.

GitHub runs both on every push to `main` and every pull request: the tests on macOS and on one Linux drawn at random from `.github/distros.json`, mypy and the logins once. The job is named after the Linux it got. `gh workflow run tests.yml` runs all of them, and `-f image=debian:12` just that one. Nothing gets uploaded or cached.

Some tests make up configs, command lines and edits at random and ask ssh whether sshcfg got them right: `test_screens`,
`test_trees`, `test_commands`, `test_orders`, `test_sharing_ssh`, `test_rename_ssh` and `test_spelling`. A normal run
tries a few. `SEEDS=5000` tries that many, and `FIRST` picks where to start, so several can go at once.

`tests/logins` has a container with real ssh servers, and logs in there by password, by key and through a jump host. GitHub runs that too.

`tests/shares` puts a config on real NFS and SMB shares, and saves, crashes and loses the server there. Then `two.py` mounts one share on two containers, as two machines: one hears who is editing, takes over when the other has gone silent, and recovers what it left when it died. It needs privileged containers, so GitHub does not run it. How to is at the top of its `Dockerfile` and of `two.py`.

`tests/scale` builds a Docker image of a client with 20,000 hosts and 10,000 keys, to see where sshcfg gets slow. The keys get made during the build. It can also make a config that includes thousands of small files of every kind. How to run it is at the top of its `Dockerfile`.

To keep credentials out of the repository, turn on the git hooks once per clone:

```sh
git config core.hooksPath .githooks
```

They stop a commit or a push with anything in it that looks like an SSH key (public ones too), a token or a password. A push gets checked commit by commit, since what you took out again is still in the history. If it only looks like a secret, write `not-a-secret` on that line. git's own `--no-verify` skips them.

`tests/ssh_said.json` has what OpenSSH 7.6 to 10.6 really print about broken configs and failed logins, so a change in how sshcfg reads that shows up without having them all installed.

The reasoning behind most decisions is in [the design doc](docs/superpowers/specs/2026-12-24-sshcfg-design.md).

## License

[MIT](LICENSE)
