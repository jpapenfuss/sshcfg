# Command line

`sshcfg` opens the host list. With `--list` and `--check` it prints something and exits, for scripts, other tools and
git hooks.

- [Options](#options)
- [Starting with a filter](#starting-with-a-filter)
- [`--list`](#--list)
- [`--check`](#--check)
- [Exit status](#exit-status)
- [Recipes](#recipes): fzf, a loop over hosts, a git hook, Tab completion
- [Environment variables](#environment-variables)
- [Settings of sshcfg itself](#settings-of-sshcfg-itself)
- [Where sshcfg keeps its files](#where-sshcfg-keeps-its-files)

## Options

```
sshcfg [-F file] [--no-mouse] [filter ...]
sshcfg [-F file] --list [--long]
sshcfg [-F file] --check
```

| | |
|---|---|
| `sshcfg web` | Start with a filter. If a host is called exactly that, it's selected |
| `--list` | Print the aliases, one per line, included files too |
| `--list --long` | Alias, address, user and key, separated by tabs |
| `--check` | Print what ssh rejects in the config |
| `--no-mouse` | Leave the mouse to the terminal this time |
| `-F file` | Use another config instead of `~/.ssh/config`. Works with all of these |
| `--version` | Print the version |
| `-h`, `--help` | Print a short version of this page |

`--list` and `--check` don't go together, `--long` needs `--list`, and a filter works with neither `--list` nor
`--check`. Options can't be shortened: `--lis` is an error.

`-F` does what it does for ssh, and sshcfg passes it on when it runs ssh. Two things about it are ssh's own rules:

- A relative `Include` starts from `~/.ssh`, not from the folder the file is in.
- ssh wants `~/.ssh/config` to be yours and writable by nobody else. It doesn't look at that for a file you give it with
  `-F`.

Without `-F`, sshcfg goes by the home folder of your account, like ssh does. Setting `$HOME` doesn't point it at another
config.

## Starting with a filter

`sshcfg web` is the same as starting sshcfg, pressing `/` and typing `web`. `Enter` connects to the highlighted host,
`Tab` keeps the filter so the other keys work, and `Esc` shows all hosts again. Several words work too:
`sshcfg web deploy`. It never connects by itself, even if only one host is left. What a filter can look for is in
[Hosts](hosts.md).

## `--list`

The examples here use this file, `ssh/config`:

```
Host web1
    HostName 10.0.0.5
    User deploy
    IdentityFile ~/.ssh/id_work

Host web2
    HostName 10.0.0.6
    User deploy

Host db
    HostName db.example.com
    ProxyJump bastion

Host bastion
    HostName bastion.example.com
    Port 2222

Host *
    User admin
```

```console
$ sshcfg --list -F ssh/config
web1
web2
db
bastion
```

One alias per line, each only once, in the order of the file. Hosts from included files come after those of the config
itself. Patterns like `Host *` aren't hosts, so they're not in there.

It leaves out aliases ssh wouldn't take on its command line, and ones with characters that mean something to a shell,
like spaces, quotes, `$` or `;`. What it prints is safe to use in a script.

It only reads the files. It doesn't need a terminal or ssh, and it works on a config that ssh rejects. If an included
file can't be read, you get the rest, the reason on stderr and exit status 1.

### `--list --long`

```console
$ sshcfg --list --long -F ssh/config
web1	10.0.0.5	deploy	id_work
web2	10.0.0.6	deploy	
db	db.example.com		
bastion	bastion.example.com		
```

There are always four columns with a tab between them: alias, address, user, key. The key is the file's name without its
folder, and only the first one if a host has several.

A column is empty if the host doesn't set that itself. `db` gets the user `admin` from `Host *`, but that's not in the
list. For what ssh ends up with, use `ssh -G db`, or `v` in sshcfg. A host that's set up in two places has two lines
here.

## `--check`

Runs the check that sshcfg does when it opens a config, and prints what ssh rejects:

```console
$ sshcfg --check -F ssh/config
ssh/config: OK
```

With a wrong port and a typo in the file:

```console
$ sshcfg --check -F ssh/config
ssh/config:3: Bad port '22x'.
ssh/config:4: Bad configuration option: compresion
```

Each line is the file, the line number if there is one, and ssh's own message. That goes to stdout. If the mistake is in
an included file, the line starts with the config, and the message names the other file and the line in it.

A host that's set up twice is fine with ssh, so that's only a note on stderr and the exit status stays 0:

```
ssh/config: note: web1 is set up more than once, on lines 4, 7. For most options ssh uses the first value it finds.
```

`p` in sshcfg finds a lot more than that, see [Settings](settings.md).

If the config has a `Match exec`, or an `Include` sshcfg can't follow, checking it runs the commands in it. In a
terminal it asks first. Without one it runs nothing, says so on stderr and exits with 2:

```
sshcfg: ssh/config: not checked, it has Match exec, or an Include sshcfg can't follow, and checking runs those commands. Run this in a terminal to be asked about it
```

"In a terminal" means stdin and stdout both are one, so `sshcfg --check > log` doesn't ask either. See [Match
exec](saving.md#match-exec).

`--check` never changes the config. While it runs there's a temp copy next to it, or in the system's temp folder if you
can't write there.

## Exit status

| Status | `sshcfg` | `--list` | `--check` |
|---|---|---|---|
| 0 | You quit, whether or not you saved | Everything is there | ssh accepts the config |
| 1 | It couldn't start, or you pressed `Ctrl-C` at a question before it did | The config can't be read, or an included file | ssh rejects it, or it can't read an included file |
| 2 | Wrong options | Wrong options, or it can't write the output | It couldn't be checked, wrong options, or it can't write the output |
| 129, 143 | The window closed, or something ended it. [Unsaved edits are kept](saving.md#if-it-gets-killed) | | The same |

The less obvious ones:

| | `--list` | `--check` |
|---|---|---|
| No `~/.ssh/config` | 0, prints nothing | 0, `doesn't exist, nothing to check` |
| No such file with `-F` | 1 | 2 |
| `-F ""`, like from a variable that isn't set | 1 | 1 |
| `~/.ssh/config` isn't yours, or others can write to it | 0 if it can be read | 1, `Bad owner or permissions` |
| `Match exec`, and no terminal or you say no | 0 | 2 |
| ssh isn't installed, or takes longer than five seconds | 0 | 2 |

`sshcfg` itself needs a terminal and ssh, or it exits with 1. If ssh rejects the config, it prints why and offers to
open an editor. It exits with 1 if you say no.

Everything that went wrong is on stderr and starts with `sshcfg: `. What `--check` found out about the config is on
stdout, so `sshcfg --list 2>/dev/null` and `sshcfg --check > problems.txt` do what you'd expect. The interface always
exits with 0 when you quit. The status of an ssh session doesn't come through.

## Recipes

### Pick a host with fzf

[fzf](https://github.com/junegunn/fzf) is a separate program, and sshcfg doesn't need it:

```sh
ssh "$(sshcfg --list | fzf)"
```

This one shows address, user and key too, and does nothing if you leave fzf with `Esc`:

```sh
host=$(sshcfg --list --long | fzf | cut -f1) && [ -n "$host" ] && ssh "$host"
```

### Do something on every host

```sh
for host in $(sshcfg --list); do
    echo "== $host"
    ssh -o BatchMode=yes -o ConnectTimeout=5 "$host" uptime
done
```

`BatchMode` makes ssh fail instead of asking for a password. Don't feed the names to `while read`: the first ssh would
swallow the rest of the list.

Only the hosts where you log in as `deploy`:

```sh
sshcfg --list --long | awk -F '\t' '$3 == "deploy" {print $1}'
```

To only find out where you can log in, mark the hosts in sshcfg and press `t`, see [Connecting](connecting.md).

### Check a config before you commit it

For dotfiles in git. Put this in `.git/hooks/pre-commit` and run `chmod +x .git/hooks/pre-commit`:

```sh
#!/bin/sh
exec sshcfg --check -F ssh/config
```

The path is from the top of the repository. It checks the file on disk, not what's staged.

This also stops the commit if the config couldn't be checked. Git gives this hook no terminal, so with a `Match exec` in
the config that's always. To stop only what ssh really rejects:

```sh
#!/bin/sh
sshcfg --check -F ssh/config
[ $? -ne 1 ]
```

### Complete aliases with Tab

For bash, add this to `~/.bashrc`:

```sh
complete -o default -W '$(sshcfg --list 2>/dev/null)' sshcfg
```

For zsh, add this to `~/.zshrc`, after `compinit`:

```sh
_sshcfg() { compadd -- ${(f)"$(sshcfg --list 2>/dev/null)"} }
compdef _sshcfg sshcfg
```

Both read your config each time you press Tab, so a new host is there right away. They complete the hosts in
`~/.ssh/config`, also after `-F`.

## Environment variables

| Variable | What it does |
|---|---|
| `NO_COLOR` | Turns colors off if it's set to anything |
| `COLORFGBG` | Set by some terminals. If it says the background is light, what would be yellow is magenta. Many terminals don't say |
| `VISUAL`, `EDITOR` | The editor sshcfg offers for a config that ssh rejects. The first one that's set, or else `vi` |
| `XDG_CONFIG_HOME` | Where sshcfg's settings go, instead of `~/.config` |
| `XDG_STATE_HOME` | Where recent hosts and unfinished saves go, instead of `~/.local/state` |
| `TERM` | Has to fit your terminal. If it says the terminal can't move the cursor, sshcfg won't start. With `linux` or `dumb` it doesn't try the clipboard |
| `ESCDELAY` | How many milliseconds to wait after `Esc`, since arrow keys start with the same code. sshcfg uses 25 if it's not set. Try 100 if arrow keys act like `Esc` on a slow line |
| `LANG`, `LC_ALL` | The character set. If your system doesn't have the one they name, sshcfg uses UTF-8 |
| `TMPDIR` | The system's temp folder, for copies that ssh checks, and for unsaved edits if the config's folder isn't writable |
| `SSH_AUTH_SOCK` | Your ssh-agent, as for ssh. An `IdentityAgent` in the config goes first |
| `HISTFILE`, `ZDOTDIR`, `XDG_DATA_HOME` | More places to look for your shell history, only for `i` |

The two `XDG` folders for sshcfg's own files have to be full paths. A relative one is ignored, as the standard says.

## Settings of sshcfg itself

Press `,` in the host list. These are about sshcfg, not about ssh, and your ssh config stays out of it. Changes count
right away and for all your configs.

| Setting | |
|---|---|
| `Mouse` | On or off. While it's on, selecting text takes a key, see [Keyboard and mouse](keyboard.md) |
| `Double click on host` | Connects, opens its settings, or only selects it |
| `Wheel scrolls` | Whether the wheel moves through lists and long texts |
| `Order of the list` | As in the file, by name, or recently used first. Never changes the file. `o` in the host list does the same |
| `Remember recent hosts` | Which hosts you connect to from sshcfg, when and how often. That never leaves your machine. Turning it off also forgets what's there |

`--no-mouse` turns the mouse off for one session and leaves the setting alone. Turning `Mouse` on under `,` ends that.

They're in `settings.json`, which is fine to keep with your dotfiles. If it's a link, it stays one, but
[root](saving.md#as-root) doesn't use it then. Edit it by hand if you like:

```json
{
 "mouse": true,
 "wheel": true,
 "double_click": "connect",
 "order": "file",
 "history": true
}
```

`double_click` can be `connect`, `edit` or `select`, and `order` can be `file`, `name` or `recent`. What's missing
counts as the default, which is what you see above. So does a value that makes no sense, and the others still work. Only
for `history` it counts as `false`.

## Where sshcfg keeps its files

| File | What's in it | If you delete it |
|---|---|---|
| `~/.config/sshcfg/settings.json` | What you set under `,` | Everything is back to the defaults: the mouse and the history are on |
| `~/.local/state/sshcfg/state.json` | Which hosts you connected to, when and how often | It starts counting again |
| `~/.local/state/sshcfg/save-*.journal` | Only during a save of several files, or after one got cut off | sshcfg can't finish that save or take it back |
| `~/.local/state/sshcfg/edits-*` | Only while several files have unsaved edits: which files those are | After a crash it can't tell you if one is missing |

`$XDG_CONFIG_HOME` and `$XDG_STATE_HOME` move the two folders, as in the [XDG
standard](https://specifications.freedesktop.org/basedir-spec/latest/): settings go in the first, what's only handy to
have after a restart in the second. That goes for macOS too. sshcfg makes both only when it has something to put there,
readable only for you.

Backups and unsaved edits aren't in there, they're next to the config. See
[Saving](saving.md#files-next-to-your-config).

If `settings.json` or `state.json` is damaged, sshcfg says so and goes on without it. It never touches your ssh config
over that. It doesn't write over the damaged file until it has something new to put in it, and then keeps the old one as
`settings.json.broken` or `state.json.broken`, in place of an earlier one. If it can't tell whether you had turned the
history off, it stays off until you turn it on.
