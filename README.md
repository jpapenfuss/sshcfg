# sshcfg

A terminal UI for `~/.ssh/config`. Pick a host and connect, or edit hosts, keys and defaults without having to remember `ssh_config` syntax. Inspired by [sshs](https://github.com/quantumsheep/sshs), which picks and connects but doesn't edit.

That file is where ssh keeps names for your servers. Once it has a host called `web1` with an address, user, port and key, `ssh web1` does the same as `ssh -p 2222 -i ~/.ssh/id_work deploy@10.0.0.5`, with or without sshcfg. The file doesn't have to exist yet.

```
 sshcfg  ~/.ssh/config

   Alias              Address              User    Key
 > web1               10.0.0.5             deploy  id_work
   bastion            bastion.example.com  ops

 From ~/work, read-only
   db1                10.0.0.9             admin

 Shared settings
   Defaults (Host *)

 ── web1, line 3 ──────────────────────────────────────────────────────────────
 # billing server, ask Sam before rebooting
 HostName 10.0.0.5
 User deploy
 IdentityFile ~/.ssh/id_work
 ProxyJump bastion
 Enter connect  E edit  A add  C copy  D delete  G defaults  / filter  Q quit
```

Each host is one form. Pickers open next to the setting they change, and the bottom of the screen says what the setting does:

```
 Connection
   Address                 10.0.0.5
   User                    deploy
   Port
 > Jump through            bastion
   Proxy command         ┌─ Jump through ───────────────────────────┐
   Address family        │ > (*) bastion  bastion.example.com       │
   Compress traffic      │   ( ) db1      10.0.0.9                  │
   Connect timeout       │       Somewhere else...                  │
   Keepalive interval    │   ( ) (unset)                            │
   Keepalive misses      │                                          │
                         │ Enter select  Esc cancel                 │
                         └──────────────────────────────────────────┘
```

## Install

You need Python 3.9 or newer and OpenSSH. No packages.

It's a single file. Try it from this folder with `./sshcfg`, or put it anywhere on your `PATH`:

```sh
mkdir -p ~/.local/bin
install -m 755 sshcfg ~/.local/bin/sshcfg
```

If your shell then can't find `sshcfg`, that folder isn't on your `PATH`. Add this line to `~/.zshrc` or `~/.bashrc` and open a new terminal:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

Run `sshcfg`. `sshcfg web` starts with the hosts that match `web`, and `Enter` connects.

Developed and tested on macOS with OpenSSH 10.2. It's written to run on Linux too, but nobody has tried that yet.

## Your first server

1. Press `A` and make up a short name, the alias. `web1`, say.
2. Press `Enter` on `Address` and type or paste what you give ssh now, like `deploy@10.0.0.5` or `ssh -p 2222 deploy@10.0.0.5`. It offers to split that into address, user and port.
3. If you log in with a key, press `Enter` on `Private keys` and pick it. Keys in `~/.ssh` are listed, for others enter the path.
4. `Esc` goes back to the list. `S` shows what will change and `Y` saves it. `Enter` connects, and you're back in the list when you log out.

Already have a command that works? Press `A` and paste all of it, see below.

To reach a server through another one, add both, then set `Jump through` on the one you can't reach directly.

If a server says `Too many authentication failures`, ssh tried too many wrong keys. Pick the right one and turn on `Only offer these keys`.

## Hosts from commands you already use

Press `A` and paste a whole command in place of an alias:

```
ssh -i ~/.ssh/work.pem -p 2222 -J bastion -L 8080:localhost:80 ubuntu@ec2-1-2-3-4.compute.amazonaws.com
```

sshcfg shows what each part becomes, suggests an alias and opens the new host. `scp`, `sftp`, `ssh-copy-id` and a bare `deploy@10.0.0.5:2222` work too. It never runs the command. What a config has no place for, like `-v` or a command to run on the server, is left out, and it says so. The same works under `Address` in an existing host.

A key without a folder, like `-i work.pem`, is looked for in the current folder and in `~/.ssh`. If it isn't there it's left out.

Press `I` to find hosts in your shell history (zsh, bash, fish) that aren't in the config yet. It names the files and asks before reading them. Recent and often used ones come first. `Enter` adds one, `Space` picks several, which get the suggested aliases. Only lines that start with one of those commands count. Lines that may have a password in them are skipped, and so are ones with variables or wildcards, since only your shell knows what those meant. Nothing from your history is stored or sent, except the hosts you add.

## Keys

The footer shows the main ones, `?` shows all of them and what the marks mean. Letters work in either case, and arrows or `j`/`k` move.

| Host list | |
|---|---|
| `Enter` | Connect |
| `E` | Edit |
| `A` | Add a host |
| `I` | Find hosts in your shell history |
| `C` | Copy a host under a new alias |
| `D` | Delete |
| `Space` | Mark or unmark the host and move down |
| `*` | Mark every host the filter shows, or unmark them if they all are |
| `E`, `D` with hosts marked | Change a setting on all of them, delete them |
| `Esc` | Unmark everything, then clear the filter |
| `G` | Edit the defaults (`Host *`) |
| `V` | See what ssh will really do for this host |
| `P` | Problems: what doesn't work or may not be what you meant |
| `/` | Filter, see below |
| `O` | Order: as in the file, by name or recently used first |
| `B` | Look through the backups |
| `U`, `Ctrl-Z` | Undo |
| `Ctrl-R` | Redo |
| `H` | Changes since the last save |
| `S` | Save |
| `?` | Help |
| `Q` | Quit |

| Form | |
|---|---|
| `Enter` | Change the setting |
| `Space` | Same, handy for checkboxes |
| `X` | Unset it |
| `/`, then `N` | Find a setting by name or description, next match |
| `Tab` | Next section |
| `V` | See what ssh will really do for this host |
| `U`, `Ctrl-Z` | Undo, back to when you opened the form |
| `Ctrl-R` | Redo what you undid in this form |
| `L` | Go to the line that wins, or where the value comes from |
| `S` | Save |
| `?` | Help |
| `Esc` | Back to the list |

The form has rows for the settings people use most. `Add an option...` at the end has all the others: type a name or what you want it to do, like `old server` or `source address`, and the bottom of the screen explains the highlighted one.

Until you save, the next host you edit opens at the setting you changed last. Handy for making the same change to several.

## Finding a host

Press `/`, type part of the name and press `Enter`. The best match is on top and selected: the exact alias first, then aliases that start with what you typed, then ones with a word that does (after `-`, `.` or `_`), then ones that have it anywhere, then matches in the address, user, key or note.

With several words all of them have to match, and the first one decides the order. What matched is underlined. `Ctrl-N` and `Ctrl-P` move while you type, in pickers and in the form's search too. `Tab` keeps the filter so you can use the other keys.

- `via:bastion` finds the hosts you reach through `bastion`, also when the jump comes from your defaults or from another jump host. `via:` alone finds everything behind a jump host.
- `user:root` and `key:id_work` look only at the user or the keys, all of a host's keys and not just the one in the list.

### Recently used

sshcfg remembers which hosts you connect to from its list, so `O` can put those on top and the preview can say when you last used one. It's in `~/.local/state/sshcfg/state.json`, or under `$XDG_STATE_HOME`, and only you can read it. It holds the alias, last use and number of uses per config, plus the order you picked. Nothing goes in your ssh config.

`O` also has `Forget recent hosts` and `Turn history off`, which forgets them too. Deleting the file is fine as well, but turns history back on.

## Undo and changes

`U` undoes one step at a time, `Ctrl-R` redoes it. On the list, undo and redo select the host they changed. A new change clears what you could redo.

`H` lists every change since the last save with its diff, newest first. `B` goes back to before the selected one, after asking, and that undoes the newer ones too. Undone changes stay in the list until you change something else.

## Backups

`B` in the host list shows the version from before each save, newest first, with what changed next. The bottom shows what restoring the highlighted one would do to what you have now, unsaved edits included.

- `Enter` restores all of it, after showing the whole diff.
- `H` brings back a single host and leaves the rest alone. Deleted `web3` last week? Go to the line that says `removed web3`, press `H` and pick it. If one of its names is in use by another host by now, it takes the name back.
- `/` finds the backups where a host changed next.
- `D` deletes the highlighted one, or all but the newest few. It lists what goes and asks first. There's no undo for this.

Restoring is an edit like any other: `U` undoes it, and the real file stays as it is until you save.

Dates come from the file names. If your clock was wrong when you saved, so is the order.

## Changing several hosts

1. Mark them with `Space`, or filter with `/`, press `Tab`, then `*`. Marked hosts have a `*` in front, and the count is above the list. Marks stay when the filter changes, so you can collect hosts from several searches.
2. Press `E`. It's the normal form, on `User` to start with. Where the hosts differ it says how many have what, like `deploy on 7, admin on 3`, and the help at the bottom names them.
3. Change what you want. Each change goes to all the marked hosts and is one step to undo.

If they have different keys, forwards or variables, it asks whether to add yours or replace theirs. A jump host is left out when you send the others through it.

It asks before you start if a marked host shares its settings with one you didn't mark, since that one changes too, or if the filter hides some of them. `D` asks once, with every line that goes.

Marks stay until `Esc`, so you can change something else next. `Enter` still connects to the highlighted host only. With one host marked, `E` and `D` work on that one. Hosts from other files, wildcards and the defaults can't be marked.

## Problems

ssh accepts a lot that can't work. When sshcfg finds some, a line above the host list says how many, and `P` lists them:

```
 Doesn't work
 > Defaults        User admin overrides 2 hosts
   web1            Address deploy@10.0.0.5:2222 can't work
   web1            key ~/.ssh/id_open is open to others

 Worth a look
   web2            jumps through bastoin, which isn't in your list
```

The bottom of the screen says why and what to do. `Enter` goes to the setting, or asks which one if there are several. Where one fix is clearly right, `F` makes it. `U` undoes and `S` saves, as everywhere.

**Doesn't work**

- settings an earlier line overrides for every host they're meant for
- key files that are missing, unreadable, a folder, or that others can read
- hosts that jump through themselves or in a circle
- an address with a user, port or `https://` in it
- aliases with a comma or `@`, or a `Host` line with nothing but `!` names
- shared connections with no socket path, a missing folder for it, or the same socket for different hosts
- `Keepalive misses` without `Keepalive interval`

**Worth a look**

- jumps through a name that isn't in your list
- a host that's set up twice, and copies that were never changed
- `Only offer these keys` with no key to offer
- a key setting that points at the `.pub` file, and missing keys in the defaults
- trusting changed host keys, and forwarding your agent to every host
- options your ssh complains about as unsupported

It only lists problems in this file, not in included ones. If a `Match` block or an included file might supply what's missing, it says nothing. It doesn't look at `/etc/ssh/ssh_config`.

## Reading the form

- `[*]` is yes, `[ ]` is no and `[-]` isn't set here. Not set isn't the same as no: ssh falls back to your defaults, then to its own.
- `yes, from Defaults` means this host inherits the value.
- `ignored, see line 2` means an earlier line already sets this. ssh uses the first value it finds, so yours does nothing. `ProxyJump` and `ProxyCommand` count as one setting here. The preview under the host list marks these too.
- `L` on an ignored or inherited setting opens the block it's about, at that line. `Esc` brings you back to the same row. If several blocks add values, it asks which one.
- `ssh rejects this` has to be fixed before you can save.

## Command line

| | |
|---|---|
| `sshcfg web` | Start with a filter. If a host is called exactly that, it's selected |
| `sshcfg --list` | Print the aliases, one per line, included files too |
| `sshcfg --list --long` | Alias, address, user and key, separated by tabs |
| `sshcfg --check` | Run the check that opening does and print what ssh rejects |
| `-F file` | Use another config. Works with all of these |
| `--version`, `--help` | |

`--list` doesn't need a terminal or run ssh, so it also works on a broken config. It leaves out aliases ssh wouldn't take on its command line. If an included file can't be read, you get the rest and exit status 1.

`--check` exits with 0 if ssh accepts the config, 1 if it doesn't and 2 if it couldn't be checked. That last one includes `Match exec` when there's no terminal to ask in: nothing gets run then. For dotfiles in git, put this in `.git/hooks/pre-commit` and make it executable:

```sh
#!/bin/sh
exec sshcfg --check -F ssh/config
```

It checks the file on disk, not what's staged.

To complete aliases with Tab, add this to `~/.bashrc`:

```sh
complete -o default -W '$(sshcfg --list 2>/dev/null)' sshcfg
```

Or to `~/.zshrc`, after `compinit`:

```sh
_sshcfg() { compadd -- ${(f)"$(sshcfg --list 2>/dev/null)"} }
compdef _sshcfg sshcfg
```

## Notes

A comment above a host is its note:

```
# billing server, ask Sam before rebooting
Host web1
  HostName 10.0.0.5
```

It shows under the host list, and `Note` in the form changes it. Long ones wrap to several comment lines and only the lines whose words you change are touched. A comment behind the alias, or right below the `Host` line, counts too if there's none above. With a blank line in between it isn't the host's.

Switched-off settings like `#Port 2222`, headings like `#### PROD ####` and editor lines like `# vim:` aren't notes. They're left alone, and the form says when a host has some. If it's unclear, sshcfg assumes it's a setting. Copying a host copies its note, not those.

## What ssh will really do

`V` shows what ssh ends up with for a host, unsaved changes included. It asks ssh itself, so it counts everything: defaults, included files, `Match` blocks and, unless you use `-F`, the system-wide `/etc/ssh/ssh_config`.

```
 Connecting to db1
   Command                 ssh -- db1
   Address                 10.0.0.9  from ~/work, line 2
   User                    admin  from ~/work, line 3
   Port                    22  the default
   Jump through            bastion  (ops@bastion.example.com:22)
   Keys in your agent      first, all of them
   Key 1                   ~/.ssh/id_work  not found

 Different from ssh's defaults
   Compress traffic        yes  from Defaults, line 23
```

- On `Defaults` or a wildcard like `*.example.com` it asks for a name to try. That works for any name, also one that isn't in the config.
- `from` names the line a value comes from, and `L` opens it. If a `Match` block could have set it, or one setting changes another, there's no `from`.
- Nothing connects and nothing gets looked up. If `CanonicalizeHostname` is on, ssh asks DNS for the full name first, and the view says so.
- It needs a config ssh accepts, and permission to check it if there's a `Match exec`.

## What it does to your file

- **Edits in place.** Only the lines you change are touched. Comments, order, indentation and options it doesn't know stay as they are.
- **Nothing is written until you save.** Edits go to a temp copy, and saving shows a diff first.
- **Every save backs up the old file** next to the config, like `~/.ssh/.config.bak-20261224-133000`. `B` lists them, see [Backups](#backups). They're never cleaned up on their own.
- **Saves are atomic.** The new file is swapped in whole. If the config is a symlink, its target gets replaced and the link stays. A hard link doesn't: the other name keeps the old version.
- **ssh has the last word.** Each edit is checked with `ssh -G`, and a config ssh rejects can't be saved. sshcfg won't open a broken config either: it prints ssh's error so you can fix the file by hand.
- **It never handles passwords.** Connecting runs plain `ssh`, which does its own asking. Of your private keys it reads only the first few bytes, to recognize them.

### If it gets killed

Close the window, lose the connection or crash with unsaved edits, and the temp copy stays, as `.config.sshcfg-*` and `.config.sshcfg.base-*` next to the config (in the system's temp folder if `~/.ssh` isn't writable). The next time you open that config, sshcfg asks what to do with them: continue, view the changes, throw them away, or not now. Continuing is one step, so `U` takes it all back.

If the config changed in the meantime, your edits go on top of the new version. If both changed the same host, it warns that continuing undoes the other change. Quitting normally leaves nothing behind.

### If something else edits the config

You can open the same config in two windows, sshcfg just mentions it. When the file changes on disk, it says so at your next key or when you come back from ssh:

- Without unsaved edits you can load the new version. Undo starts over from there.
- With unsaved edits to other hosts you can keep both. `S` still shows the result before saving it.
- If both changed the same host, or ssh rejects the result, they can't be combined. You can carry on, and `S` asks before it overwrites. The backup keeps the other version.

In a form you only get a message. Go back to the list to deal with it.

### Match exec

Checking a config with `Match exec` runs the commands in it, so sshcfg asks first. It does the same for an `Include` it can't follow. If you say no you can still edit and save, but nothing gets checked and the title bar says so. Connecting is still plain `ssh`, which runs those commands regardless.

## Limits

- `Match` blocks and hosts from `Include`d files are read-only.
- The "from" and "ignored" notes in the form and `via:` don't take `Match` blocks or included files into account. `V` does.
- Renaming a host updates the `ProxyJump`s in this file, not in included ones.
- Pasted text goes into the current field, or nowhere. That relies on the terminal supporting bracketed paste, which most do. Without it, text pasted outside a field acts as keypresses.
- The smallest usable terminal is 60x10. The help text needs a few more rows than that.

`NO_COLOR` turns colors off. Yellow turns magenta on a light background if the terminal announces it in `COLORFGBG`. Many don't.

## Tests

```sh
python3 tests/run.py
```

They drive the real program in a pseudo-terminal, with a fake `ssh` for connecting and the real one for checking configs. Your own `~/.ssh` isn't touched.

`run.py` runs several at a time and takes well under a minute. `python3 -m unittest discover -s tests` does the same one by one, in a minute or two. For a single class: `cd tests && python3 -m unittest test_edit.KeyTests`.

Every function has a docstring and full type hints, and a test keeps it that way. To check the hints: `pipx run mypy --scripts-are-modules --check-untyped-defs sshcfg`.

The reasoning behind most decisions is in [the design doc](docs/superpowers/specs/2026-12-24-sshcfg-design.md).
