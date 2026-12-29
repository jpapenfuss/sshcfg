# sshcfg

A terminal UI for `~/.ssh/config`. Pick a host and connect, or edit hosts, keys and defaults without having to remember `ssh_config` syntax. Inspired by [sshs](https://github.com/quantumsheep/sshs), which picks and connects but doesn't edit.

That file is where ssh keeps names for your servers. Once it has a host called `web1` with an address, user, port and key, `ssh web1` does the same as `ssh -p 2222 -i ~/.ssh/id_work deploy@10.0.0.5`, with or without sshcfg. The file doesn't have to exist yet.

```
 sshcfg  ~/.ssh/config

   Alias              Address              User    Key
 > web1               10.0.0.5             deploy  id_work
   bastion            bastion.example.com  ops

 From ~/work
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

## Contents

- Start here: [Install](#install), [Your first server](#your-first-server), [Keyboard](#keyboard), [Mouse](#mouse), [Settings of sshcfg itself](#settings-of-sshcfg-itself), [Reading the form](#reading-the-form)
- Hosts: [Hosts from commands you already use](#hosts-from-commands-you-already-use), [Finding a host](#finding-a-host), [Order and groups](#order-and-groups), [Included files](#included-files), [Notes](#notes), [Changing several hosts](#changing-several-hosts), [Settings several hosts share](#settings-several-hosts-share)
- Settings: [Options without a row](#options-without-a-row), [Port forwards](#port-forwards), [Problems](#problems)
- Keys: [Your keys](#your-keys), [Making a key](#making-a-key), [Logging in without a password](#logging-in-without-a-password)
- Connecting: [Testing hosts](#testing-hosts), [Connecting another way](#connecting-another-way), [When it doesn't connect](#when-it-doesnt-connect), [What ssh will really do](#what-ssh-will-really-do)
- Your file: [Undo and changes](#undo-and-changes), [Backups](#backups), [What it does to your file](#what-it-does-to-your-file), [Where sshcfg keeps its files](#where-sshcfg-keeps-its-files)
- The rest: [Command line](#command-line), [Limits](#limits), [Tests](#tests), [License](#license)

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

That gets the latest release, and running it again updates. From a clone, try it with `./sshcfg` or run `install -m 755 sshcfg ~/.local/bin/sshcfg`.

If your shell then can't find `sshcfg`, that folder isn't on your `PATH`. Add this line to `~/.zshrc` or `~/.bashrc` and open a new terminal:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

Run `sshcfg`. `sshcfg web` starts with the hosts that match `web`, and `Enter` connects.

Developed on macOS with OpenSSH 10.2, and tested on Ubuntu 24.04 with real logins, by key and by password. It also runs on Alpine, Rocky Linux 9 and openSUSE Leap, and works with the ssh clients of Debian and Ubuntu from OpenSSH 7.6 on. What an old ssh can't do isn't offered.

## Your first server

1. Press `A` and make up a short name, the alias. `web1`, say.
2. Press `Enter` on `Address` and type or paste what you give ssh now, like `deploy@10.0.0.5` or `ssh -p 2222 deploy@10.0.0.5`. It offers to split that into address, user and port.
3. If you log in with a key, press `Enter` on `Private keys` and pick it. Keys in `~/.ssh` are listed, for others enter the path. `New key...` makes one.
4. `Esc` goes back to the list. `S` shows what will change and `Y` saves it. `Enter` connects, and you're back in the list when you log out. A session that ends by itself right away, like GitHub's hello, stays on screen until you press a key. If it doesn't connect, `W` finds out why.
5. With a new key, press `Y` to put it on the server. After that it won't ask for your password anymore.

Already have a command that works? Press `A` and [paste all of it](#hosts-from-commands-you-already-use).

To reach a server through another one, add both, then set `Jump through` on the one you can't reach directly.

If a server says `Too many authentication failures`, ssh tried too many wrong keys. Pick the right one and turn on `Only offer these keys`.

## Keyboard

The footer shows the main ones, `?` shows all of them and what the marks mean. Letters work in either case, except `K`, and arrows or `j`/`k` move.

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
| `T` | Test if you can log in, on the marked hosts if there are any |
| `W` | Connect another way: other user or key, one command, sftp, a forward |
| `K` | Your keys: who uses them, and what's in your agent. Capital only, `k` moves up |
| `Y` | Install your public key on the server, to log in without a password |
| `M` | Move it, or the marked ones, up or down in the file, to a group or to another file |
| `R` | Share settings between the marked hosts, or see who uses shared ones |
| `P` | Problems: what doesn't work or may not be what you meant |
| `/` | [Filter](#finding-a-host) |
| `O` | Order: as in the file, by name or recently used first |
| `B` | Look through the backups |
| `U`, `Ctrl-Z` | Undo |
| `Ctrl-R` | Redo |
| `H` | Changes since the last save |
| `S` | Save |
| `,` | Settings of sshcfg itself: the mouse, the order, recent hosts |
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

## Mouse

Click a row to select it, double-click it for what `Enter` does, and scroll with the wheel. The hints at the bottom work too: click `E edit` instead of pressing `E`. In a text field a click puts the cursor there. A single click on a row never connects or changes anything.

> [!IMPORTANT]
> **Selecting text works differently while the mouse is on.** The terminal hands clicks to sshcfg, so dragging doesn't select. Hold a key while you drag:
>
> | Terminal | Hold |
> |---|---|
> | iTerm2 | `Option` |
> | Terminal (macOS) | `fn`, or turn off *View > Allow Mouse Reporting* |
> | Nearly all others | `Shift` |
>
> **To turn the mouse off,** press `,` in the host list and `Enter` on `Mouse`. It stays off until you turn it on again. `sshcfg --no-mouse` does it for one session.

`,` also has what a double click on a host does (connect, open its settings or only select it), and whether the wheel scrolls. In tmux the mouse needs `set -g mouse on`.

## Settings of sshcfg itself

`,` in the host list opens them: the mouse, the order of the list, and whether sshcfg remembers recent hosts. Changes count right away and for all your configs. They have nothing to do with your ssh config, see [Where sshcfg keeps its files](#where-sshcfg-keeps-its-files).

## Reading the form

- `[*]` is yes, `[ ]` is no and `[-]` isn't set here. Not set isn't the same as no: ssh falls back to your defaults, then to its own.
- `yes, from Defaults` means this host inherits the value.
- `ignored, see line 2` means an earlier line already sets this. ssh uses the first value it finds, so yours does nothing. `ProxyJump` and `ProxyCommand` count as one setting here. The preview under the host list marks these too.
- `L` on an ignored or inherited setting opens the block it's about, at that line. `Esc` brings you back to the same row. If several blocks add values, it asks which one.
- `ssh rejects this` has to be fixed before you can save.

## Hosts from commands you already use

Press `A` and paste a whole command in place of an alias:

```
ssh -i ~/.ssh/work.pem -p 2222 -J bastion -L 8080:localhost:80 ubuntu@ec2-1-2-3-4.compute.amazonaws.com
```

sshcfg shows what each part becomes, suggests an alias and opens the new host. `scp`, `sftp`, `ssh-copy-id` and a bare `deploy@10.0.0.5:2222` work too. It never runs the command. What a config has no place for, like `-v` or a command to run on the server, is left out, and it says so. The same works under `Address` in an existing host.

A key without a folder, like `-i work.pem`, is looked for in the current folder and in `~/.ssh`. If it isn't there it's left out.

Press `I` to find hosts in your shell history (zsh, bash, fish) that aren't in the config yet. It names the files and asks before reading them. Recent and often used ones come first. `Enter` adds one, `Space` picks several, which get the suggested aliases. Only lines that start with one of those commands count. Lines that may have a password in them are skipped, and so are ones with variables or wildcards, since only your shell knows what those meant. Nothing from your history is stored or sent, except the hosts you add.

## Finding a host

Press `/`, type part of the name and press `Enter`. The best match is on top and selected: the exact alias first, then aliases that start with what you typed, then ones with a word that does (after `-`, `.` or `_`), then ones that have it anywhere, then matches in the address, user, key or note.

With several words all of them have to match, and the first one decides the order. What matched is underlined. `Ctrl-N` and `Ctrl-P` move while you type, in pickers and in the form's search too. `Tab` keeps the filter so you can use the other keys. If an edit takes a host out of the filter, the filter stays, so you can go on with the next one.

- `via:bastion` finds the hosts you reach through `bastion`, also when the jump comes from your defaults or from another jump host. `via:` alone finds everything behind a jump host.
- `user:root` and `key:id_work` look only at the user or the keys, all of a host's keys and not just the one in the list. They also find hosts that get theirs from your defaults or a wildcard, and show it in the column.
- `group:prod` finds the hosts in a [group](#order-and-groups). `group:` alone finds every host that's in one.

### Recently used

sshcfg remembers which hosts you connect to from its list, so `O` can put those on top and the preview can say when you last used one. It's in `~/.local/state/sshcfg/state.json`, and only you can read it: the alias, last use and number of uses per config. Nothing goes in your ssh config.

`O` also has `Forget recent hosts` and `Turn history off`, which forgets them too. Both also delete what's left of a [damaged history file](#where-sshcfg-keeps-its-files). The switch is under `,` as well.

## Order and groups

`M` moves the highlighted host, or the marked ones, to another place in the file. The arrows move it through the list so you see where it lands, `Enter` keeps it there and `Esc` puts it back. Its note, switched-off settings and blank lines go with it. `U` undoes the whole move.

For ssh the first value it finds wins, so the order can matter. The bottom of the screen says what the new place changes, like `web1: User www, was deploy`, and `Enter` asks before it makes a move like that. If a `Match` block sets the same thing, or looks at something the host sets, only ssh knows whether it applies, and sshcfg says that instead.

A comment that looks like a heading starts a group, and everything up to the next heading is in it:

```
#### PROD ####

Host web1
  HostName 10.0.0.1
```

The host list shows groups as sections, and `Tab` jumps between them. Sorted by name, hosts are sorted within their group. With recently used first, those are on top and the rest stays in its groups. `A` adds a new host to the group you're in.

While moving, `G` puts the hosts in another group or a new one, and `R` renames the group they're in. A new heading looks like the last one in your file, or like the one above if there's none.

Lines of four or more `#`, titles between dashes like `# --- work ---` and boxed titles count. A plain `# work` is a note. A heading that only repeats the alias below it belongs to that host. Long ones, and boxes with several lines of text, are left alone. `#### end of work ####` ends a group.

## Included files

Hosts from `Include`d files are in the list too, below the name of their file. You edit them like the others: changes go to the file the host is in, and one `S` saves everything, with a diff for each file. `U` and `H` cover all files.

- `A` adds to the file of the highlighted host. If that's one another program writes, or one you can't edit, the new host goes in the config itself. `I` and `G` are always for the config itself. `C` puts the copy next to the original, in the same file.
- `M` takes a host into another file: go past the end of the list, or press `F` to pick one. The bottom of the screen says what that changes for ssh.
- Renaming a host offers to update the hosts that jump through it, in any file. Deleting one warns about them.
- A `!bastion` on a `Host` line follows when you rename or copy `bastion`, in any file you can edit.
- Each file has its own backups, next to it. If several have some, `B` asks which ones you want to see.

If the first lines of a file say that a program writes it, sshcfg asks before the first edit: that program may undo your changes.

Some files stay read-only, and the form says why: you can't write there or somebody else owns it, ssh only reads it for some hosts, or the `Include` has a pattern like `conf.d/.*` that would make ssh read sshcfg's own temp files. sshcfg doesn't make new files to include, and it can't share settings between hosts from different files.

## Notes

A comment above a host is its note:

```
# billing server, ask Sam before rebooting
Host web1
  HostName 10.0.0.5
```

It shows under the host list, and `Note` in the form changes it. Long ones wrap to several comment lines and only the lines whose words you change are touched. A comment behind the alias, or right below the `Host` line, counts too if there's none above. With a blank line in between it isn't the host's.

Switched-off settings like `#Port 2222`, headings like `#### PROD ####` and editor lines like `# vim:` aren't notes. They're left alone, and the form says when a host has some. If it's unclear, sshcfg assumes it's a setting. Copying a host copies its note, not those.

## Changing several hosts

1. Mark them with `Space`, or filter with `/`, press `Tab`, then `*`. Marked hosts have a `*` in front, and the count is above the list. Marks stay when the filter changes, so you can collect hosts from several searches.
2. Press `E`. It's the normal form, on `User` to start with. Where the hosts differ it says how many have what, like `deploy on 7, admin on 3`, and the help at the bottom names them.
3. Change what you want. Each change goes to all the marked hosts and is one step to undo.

If they have different keys, forwards or variables, it asks whether to add yours or replace theirs. A jump host is left out when you send the others through it.

It asks before you start if a marked host shares its settings with one you didn't mark, since that one changes too, or if the filter hides some of them. `D` asks once, with every line that goes.

Marks stay until `Esc`, so you can change something else next. `Enter` still connects to the highlighted host only. With one host marked, `E` and `D` work on that one. Wildcards, the defaults and hosts in read-only files can't be marked. You can mark hosts in several files, but only `T` takes them all at once: changing, deleting, moving and sharing want them in one file.

## Settings several hosts share

When five hosts have the same user and key, that can be in the file once. Mark them with `Space` and press `R`. sshcfg lists what they have in common:

```
 sshcfg  ~/.ssh/config > share settings
 web-1, web-2, web-3
 The same on all of them
 > [*] Private keys            ~/.ssh/id_work

 The same on some, the others keep theirs
   [ ] User                    deploy

 Can't be shared
       Port                    2222
```

A setting can't be shared if a host without it would get it that way, like a third host with no `Port` here. The bottom of the screen says which host.

`Space` ticks what to share, `Enter` goes on. Then you pick who it's for:

- **A wildcard** like `web-*`, if it matches exactly the hosts you marked. New hosts with a name like that get the settings too. If it would also match others, sshcfg names them and doesn't offer it.
- **Only the marked hosts**, by name. Renaming, copying or deleting one of them in sshcfg updates that line.
- **Shared settings you already have**, if they fit.

What's shared moves to one block behind the hosts and before `Defaults`. ssh takes the first value it finds, so a host's own setting still wins.

**No host changes.** Before anything moves, sshcfg compares what every host in the file gets before and after, and has `ssh -G` print both versions for the hosts involved, up to 64. If anything would differ, it says for which host and doesn't do it. Otherwise you see the diff, and `U` undoes it in one step. Keys and forwards add up in order, so only the ones a host has last can be shared. If a `Match` block or an `Include` it can't follow could make a difference, that counts as a change.

`R` on a row under `Shared settings` does the reverse. Pick `Who uses ...` to see which hosts get what from there, and `Enter` writes it into those hosts and removes the block, with the same check. For a wildcard, names that aren't in your list lose the settings.

To start with empty shared settings, press `R` with nothing marked. While you type a name or wildcard you see which hosts match. `*` is any text, also none, and `?` is exactly one character.

If `CanonicalizeHostname` is on, ssh also goes by full names it looks up. sshcfg can't know those, so it doesn't suggest a wildcard and warns if you type one.

## Options without a row

`Add an option...` has everything else ssh can do. Each one asks in the way that fits it: choices say what they do, lists open as a list, and numbers, times and paths say what they mean while you type:

```
 ┌─ RekeyLimit ───────────────────────────────────────┐
 │ 1G 1h                                              │
 │ new key after 1 GB or 1 hour                       │
 │                                                    │
 │ Enter accept  Ctrl-U clear  Esc cancel             │
 └────────────────────────────────────────────────────┘
```

Times can be `90`, `90s`, `10m` or `1h30m`. If a value looks wrong but your ssh takes it, sshcfg asks instead of refusing. A value you don't change stays exactly as it was.

`Ciphers`, `MACs`, `KexAlgorithms`, `Host key types`, `Key signatures` and the other algorithm lists show what your ssh supports, with old, weak and broken ones marked. You add to ssh's own list, take out of it, put some first, or replace it.

If an old server fails with `no matching ... found`, pick `Add what an old server needs...` and paste the error. sshcfg adds the best algorithm both sides have, and nothing else.

## Port forwards

`Local forwards`, `Remote forwards` and `SOCKS proxies` in the form list what a host has, each with what it does. `Add...` starts from a common one like PostgreSQL or VNC, or from an empty form:

```
   Direction               Open something on web1's side from here
 > Port here               8080
   Address there           10.0.0.9
   Port there              80
   Who may use it          Only this machine
   Require forwards        [ ] no
   As text                 localhost:8080 10.0.0.9:80
   Use this forward

 ── Port here ─────────────────────────────────────────────────────────────────
 localhost:8080 here opens 10.0.0.9:80 as web1 sees it
```

- `Direction` is one of four: reach something on the server's side, let the server reach something here, or use either one as a SOCKS proxy.
- `localhost` under `Address there` is the server itself, not your machine.
- For a socket file, enter its full path instead of a port or an address.
- Know the syntax? Type it right into `Add...`, `8080 localhost:80` or the `ssh -L` spelling, or change it under `As text`.

It warns about ports below 1024, ports another forward of the host has, and ones another host uses, since those can't be open at the same time. ssh connects anyway when a forward fails. `Require forwards` makes it stop instead.

`Anyone on your network` really means that: whoever can reach your machine can use the forward, without a password. `Only this machine` writes `localhost:` in front of the port, so `GatewayPorts` can't open it. A line without an address says `Maybe your network too` if that option is on anywhere in your config, for whichever host.

Nothing changes until you pick the last row, and a line you only looked at stays exactly as it was. What the form can't show, like a `RemoteForward` proxy on a socket file, stays text. With several hosts marked, `Require forwards` isn't in this form, set it in the main one.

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

The bottom of the screen says why and what to do. `Enter` goes to the setting, or asks which one if there are several. Where one fix is clearly right, `F` makes it, and for a key file that others can read that's its permissions. `U` undoes and `S` saves, as everywhere.

**Doesn't work**

- settings an earlier line overrides for every host they're meant for, also one in another file
- key files that are missing, unreadable, a folder, or that others can read
- hosts that jump through themselves or in a circle. sshcfg doesn't connect to those, ssh would start one process after the other
- an address with a user, port or `https://` in it
- aliases with a comma or `@`, or a `Host` line with nothing but `!` names
- shared connections with no socket path, a missing folder for it, or the same socket for different hosts
- `Keepalive misses` without `Keepalive interval`
- `ForwardAgent` with something that's neither yes nor no

**Worth a look**

- jumps through a name that isn't in your list
- a host that's set up twice, and copies that were never changed
- two forwards on the same port
- an `Include` that finds no file
- `Only offer these keys` with no key to offer
- a key setting that points at the `.pub` file, and missing keys in the defaults
- trusting changed host keys, and forwarding your agent to every host
- options your ssh complains about as unsupported

It covers the config and the included files you can edit. For files another program writes, it only lists what doesn't work. If a `Match` block or an included file might supply what's missing, it says nothing. It doesn't look at `/etc/ssh/ssh_config`.

## Your keys

`K` in the host list (with Shift, a small `k` moves up) shows the private keys in `~/.ssh`, plus every other key file the config names:

```
   Key         Type         Agent  Used by
 > deploy.pem  RSA                 prod-1, prod-2  open to others
   id_ed25519  ED25519 256         1 host without a key
   id_work     ED25519 256  yes    web1, web2, n0 and 8 more

 Not used by any host
   spare       ED25519 256

 Missing
   gone                            db1  not found
```

The bottom of the screen has the fingerprint, comment, whether there's a passphrase, and who uses the key, also through your defaults, wildcards and included files. It also says if ssh can't use a file, for example because copying it changed the line ends.

- `Enter` lists the hosts that use it. Pick one to go there, or mark them all and press `E` to change them together.
- `H` uses the key for the marked hosts, or for one you pick. If they have other keys, it asks whether to add or replace.
- `A` adds it to your ssh-agent, or takes it out again. `ssh-add` asks for the passphrase itself, in the plain terminal.
- `Y` installs it on a server, and `N` makes a new one.
- `F` fixes the permissions of a key that others can read, which ssh refuses to use. `U` doesn't undo that.

sshcfg never deletes, moves or renames key files. "Not used by any host" is only about this config, something else like git may still need the key.

Fingerprints come from the `.pub` file next to a key. Without one you only see what the first few bytes of the key give away, unless your agent has it.

The agent is the one your defaults name under `Agent socket`, otherwise the one from `$SSH_AUTH_SOCK`. An `Agent socket` set on a single host doesn't count here.

## Making a key

No key yet, or want a separate one for this server? Press `Enter` on `Private keys` and pick `New key...`. It asks for three things:

1. A file name. It suggests one from the host, like `id_web1`, and never takes a name that's in use. The key goes in `~/.ssh` unless you type another folder.
2. The type. `Ed25519` is right nearly always, `RSA 4096` is for old servers that refuse it. Others are only listed if your `ssh-keygen` can make them, and so are hardware keys. The bottom of the screen explains each.
3. A comment, so you can tell later whose key it is. `you@machine` to start with.

Then `ssh-keygen` takes over the terminal and asks for a passphrase itself, sshcfg never sees it. `Ctrl-C` cancels.

Back in the form the new key is added to the ones the host has. `U` takes it out of the config again, but the key files stay. If you marked several hosts, they all get the same key, as one step.

The server doesn't know the new key yet. `Y` in the host list [puts it there](#logging-in-without-a-password). Until then keep the old way in: if the host had no key set, ssh now only tries your standard ones like `id_rsa` there if your agent has them, and sshcfg says so.

If `~/.ssh` doesn't exist, sshcfg makes it. If you can't write to the folder, or others can, it offers to fix that first.

## Logging in without a password

Press `Y` on a host to install your public key there. After that ssh logs in with the key and the server doesn't ask for your password anymore.

```
 ┌─ Install a key on web1 ────────────────────────────────────────────────────┐
 │ Key     id_work.pub  ED25519                                               │
 │ Server  deploy@10.0.0.5, port 2222                                         │
 │                                                                            │
 │ Adds the public key to ~/.ssh/authorized_keys on the server, the keys that │
 │ may log in as deploy. The private key stays here.                          │
 │ ...                                                                        │
 │ I install it  O other key  N cancel                                        │
 └────────────────────────────────────────────────────────────────────────────┘
```

It takes the key the host is set to use, or the only one you have, and asks if there are several. Nothing connects before you press `I`. Then `ssh-copy-id` runs in the plain terminal and asks for the password itself. Port, user, jump hosts and `-F` all count, since it reads the same config.

If `ssh-copy-id` is missing or too old, plain ssh does the same job. It also does when the host uses other keys too: `ssh-copy-id` would log in with one of those and think the new one is there already.

Afterwards you can have it log in once to check the key, and set the key for the host if it isn't yet. That last part is a normal edit, so `S` saves it.

Only a file that really is a public key gets sent. If a key has no `.pub`, `ssh-keygen` can work it out, and sshcfg asks whether to write the file or only use it this once.

## Testing hosts

`T` checks if the highlighted host lets you in, or all marked ones, without opening a session:

```
 web1         0.4 s  works
 db1          0.6 s  needs a password
 old          0.2 s  not reachable, connection refused
 lab          1.1 s  jump host needs a password
```

The bottom of the screen says what a result means. `Enter` connects if that can work and opens the host's settings if it can't. `Space` shows what ssh said, `T` tests that one again. `Esc` stops the tests, and once they're done it goes back.

- It's a real login with your own ssh, so jump hosts, `Match` and included files count. It stops as soon as the server lets you in: no shell, no command, no forwards, no shared connection.
- Unsaved changes count too, so you can test before you save.
- ssh and sshcfg never ask for anything here. A host that wants a password or passphrase says so, and so does a jump host on the way. If your agent confirms every use of a key, it still will.
- Unknown host keys are reported and never added.
- Eight run at once, three per server or jump host. With more than five hosts it asks first: servers log every login, and some block you for a while after too many failed ones.
- `works` means the login works. It doesn't check that a shell starts.

## Connecting another way

`W` connects to the highlighted host differently, just this once. The config stays as it is.

```
 > Connect

 What to do
   (*) Connect as usual
   ( ) Run one command
   ( ) Browse files
   ( ) Only its forwards

 Just this time
   User                    ops
   Key                     id_work
   Jump through            bastion
   Forward a port          none extra
   Debugging output        [ ]

 ── Command ───────────────────────────────────────────────────────────────────
 ssh -l ops -- web1
```

Pick what you need, together if you like, then `Enter` on `Connect`. `Space` changes a row and stays on it, `X` goes back to what the config says. `Browse files` uses sftp. `Only its forwards` opens no shell and lasts until `Ctrl-C`.

The command at the bottom is exactly what runs. Before it's shown, `ssh -G` gets asked what it makes of it, and if something won't be the way you picked it, a line below the command says so.

- **A key you pick is the only one ssh offers.** `ssh -i` alone doesn't do that: it adds to the keys in the config. If the config has some for this host, the command leaves the config out with `-F /dev/null` and spells out the other settings, so it gets long.
- User, key, jump host, forwards and debugging output always get a new connection, not a shared one that's already open.
- The jump host logs in with its own settings.

`C` copies the command through your terminal. Not every terminal allows that, and sshcfg can't tell if yours did. If pasting gives you something else, select the command by hand. tmux needs `set -g set-clipboard on`.

`P` puts the user, key, jump host or port in the config after all. That's an edit like any other: `U` undoes it, `S` saves it.

If you turned down the check for `Match exec`, ssh isn't asked and the screen says the config may have a say in it.

## When it doesn't connect

If ssh gives up, its message stays on screen until you press a key. Press `W` there and sshcfg finds out why:

```
 web1 doesn't let deploy in
   It didn't take the key ssh offered: ~/.ssh/id_work.
   It also takes a password. If you typed one, it was wrong or isn't for this
   user.
   ssh said: deploy@10.0.0.5: Permission denied (publickey,password).

 What to try
 > User                    deploy
   Private keys            ~/.ssh/id_work
   Install your key
```

`Enter` goes to the setting, or does what the row says. With a jump host in between it says which one failed.

It connects once more to find out, so it asks first. That second try can't ask for a password or passphrase, sets up no forwards and leaves as soon as it's logged in. The server's log shows it as another login or failed login. If your key has a passphrase and isn't in your agent, sshcfg can only say that the server knows the key.

- **An old server** that shares no algorithm with your ssh: `Enter` adds the one it needs, for this host only.
- **A shared connection** (`ControlPath`) whose folder is missing or whose path is too long for the system. The login works then, but ssh quits right after.
- **A changed host key**: it says what that can mean, which line of your known hosts file has the old key, and the new fingerprint. `Forget the old key` lists the lines that go and asks. `ssh-keygen -R` removes them and keeps the old file as `known_hosts.old`. Undo doesn't cover this.

Your real session isn't touched by any of this. ssh has the terminal to itself, and sshcfg doesn't see or keep what's in it. `Ctrl-Z` at one of ssh's prompts suspends both, and `fg` takes you back to the prompt.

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

## Undo and changes

`U` undoes one step at a time, `Ctrl-R` redoes it. On the list, undo and redo select the host they changed. A new change clears what you could redo.

`H` lists every change since the last save with its diff, newest first. `B` goes back to before the selected one, after asking, and that undoes the newer ones too. Undone changes stay in the list until you change something else.

## Backups

`B` in the host list shows the version from before each save, newest first, with what changed next. The bottom shows what restoring the highlighted one would do to what you have now, unsaved edits included.

- `Enter` restores all of it, after showing the whole diff.
- `H` brings back a single host and leaves the rest alone. Deleted `web3` last week? Go to the line that says `removed web3`, press `H` and pick it. If one of its names is in use by another host by now, it takes the name back. It returns to its group and to the settings it shared with others. If something it got from elsewhere, like the defaults, was different then, sshcfg says so.
- `/` finds the backups where a host changed next.
- `D` deletes the highlighted one, or all but the newest few. It lists what goes and asks first. There's no undo for this.

Restoring is an edit like any other: `U` undoes it, and the real file stays as it is until you save.

Dates come from the file names. If your clock was wrong when you saved, so is the order.

## What it does to your file

- **Edits in place.** Only the lines you change are touched. Comments, order, indentation and options it doesn't know stay as they are.
- **Nothing is written until you save.** Edits go to a temp copy, and saving shows a diff first.
- **Every save backs up the old file** next to the config, like `~/.ssh/.config.bak-20261224-133000`. `B` lists them, see [Backups](#backups). They're never cleaned up on their own.
- **Saves are atomic.** The new file is swapped in whole. With several files that's one swap each, see [If it gets killed](#if-it-gets-killed). If the config is a symlink, its target gets replaced and the link stays. A hard link doesn't: the other name keeps the old version. The file keeps its permissions, except that nobody else gets to write. Access lists and extended attributes are lost.
- **ssh has the last word.** Each edit is checked with `ssh -G`, and a config ssh rejects can't be saved. sshcfg won't open a broken config either: it prints ssh's error and the line, offers to open `$VISUAL`, `$EDITOR` or vi there, and checks again after.
- **It never handles passwords.** Connecting runs plain `ssh`, which does its own asking. Of your private keys it reads only the beginning and the end, to recognize them and to see if one got cut off.

### What it reaches into

Besides the config and its backups:

- **Programs it runs:** `ssh`, `ssh-keygen`, `ssh-add`, `ssh-copy-id` and `sftp`, whichever come first in your `PATH`, and your editor for a config that's broken. Commands in the config, like a `ProxyCommand` or `Match exec`, run when ssh runs them.
- **The network:** never by itself. ssh connects when you press `Enter`, test with `T`, install a key with `Y`, or use `W`. A few options, like `CanonicalizeHostname`, make ssh look up names, and `V` says so.
- **Your keys:** `K` lists `~/.ssh` and asks your ssh-agent what it holds. It makes, installs, loads or unloads a key and closes its permissions only when you say so.
- **Your known hosts:** `Forget the old key` takes entries out, after showing them.
- **Your shell history:** only for `I`, and it asks first.
- **Your clipboard:** `C` under `W` sends the command to your terminal, which may put it there.
- **Two folders of its own:** its settings and what it remembers, see below.

### Where sshcfg keeps its files

| File | What's in it | If you delete it |
|---|---|---|
| `~/.config/sshcfg/settings.json` | What you set under `,` | Everything is back to the defaults: the mouse and the history are on |
| `~/.local/state/sshcfg/state.json` | Which hosts you connected to, when and how often | It starts counting again |
| `~/.local/state/sshcfg/save-*.journal` | Only during a save of several files, or after one got cut off | sshcfg can't finish that save or take it back |
| `~/.local/state/sshcfg/edits-*` | Only while several files have unsaved edits: which files those are | After a crash it can't tell you if one is missing |

`$XDG_CONFIG_HOME` and `$XDG_STATE_HOME` move the two folders, as in the [XDG standard](https://specifications.freedesktop.org/basedir-spec/latest/): settings go in the first, what's only handy to have after a restart in the second. That goes for macOS too. sshcfg makes both only when it has something to put there, readable only for you.

`settings.json` is fine to keep with your dotfiles. If it's a link, it stays one, but [root](#as-root) doesn't use it then. Edit it by hand if you like:

```json
{
 "mouse": true,
 "wheel": true,
 "double_click": "connect",
 "order": "file",
 "history": true
}
```

`double_click` can be `connect`, `edit` or `select`, and `order` can be `file`, `name` or `recent`. A value that makes no sense counts as the default, and the others still work. Only for `history` it counts as `false`.

If one of these files is damaged, sshcfg says so and goes on without it. It never touches your ssh config over that. It doesn't write over the damaged file until it has something new to put in it, and then keeps the old one as `settings.json.broken` or `state.json.broken`, in place of an earlier one. If it can't tell whether you had turned the history off, it stays off until you turn it on.

### As root

Better not, but some configs are root's own. sshcfg is stricter then:

- **It follows no symlinks.** If the config is one, or a folder on the way to it, sshcfg names the link and won't open it. An included file behind one is read-only. Its own [settings and history](#where-sshcfg-keeps-its-files) aren't read or written through one, so nothing gets remembered. The same goes for `known_hosts`, your keys, and the folder for new ones. Only links directly in `/` are fine, like `/var` on macOS.
- **It leaves other people's files and folders alone.** It touches none of those files if they belong to another user, or if another user can change a folder on the way. `/tmp` is one of those.

`--list` still works on a link, it only reads.

### If it gets killed

Close the window, lose the connection or crash with unsaved edits, and the temp copy stays, as `.config.sshcfg-*` and `.config.sshcfg.base-*` next to the config (in the system's temp folder if `~/.ssh` isn't writable). The next time you open that config, sshcfg asks what to do with them: continue, view the changes, throw them away, or not now. Continuing is one step, so `U` takes it all back.

If the config changed in the meantime, your edits go on top of the new version. If both changed the same host, it warns that continuing undoes the other change to that host, and the rest stays. If they can't be told apart, for example because the host is gone, it lists everything that continuing would undo. Quitting normally leaves nothing behind. Edits to several files come back together.

If it dies in the middle of saving several files, some are new and some old. Each one is whole, and a host that was moving is in both rather than in neither. The next time you open that config, sshcfg asks in the terminal whether to finish the save or take it back. What it needs for that is in `~/.local/state/sshcfg` (or `$XDG_STATE_HOME/sshcfg`) until the save is done, readable only for you. If sshcfg can't use that file, it says which one it is. Until you delete it, you can only save one file at a time.

### If something else edits the config

You can open the same config in two windows, sshcfg just mentions it. When the file changes on disk, it says so at your next key or when you come back from ssh:

- Without unsaved edits you can load the new version. Undo starts over from there. If other files have unsaved edits, those stay and become one step to undo.
- With unsaved edits to other hosts you can keep both. `S` still shows the result before saving it.
- If both changed the same host, or ssh rejects the result, they can't be combined. You can carry on, and `S` asks before it overwrites. The backup keeps the other version.

The same goes for included files, each on its own. One without any edits of yours just gets read again. In a form you only get a message. Go back to the list to deal with it.

### Match exec

Checking a config with `Match exec` runs the commands in it, so sshcfg asks first. It does the same for an `Include` it can't follow. If you say no you can still edit and save, but nothing gets checked and the title bar says so. Connecting is still plain `ssh`, which runs those commands regardless.

## Command line

| | |
|---|---|
| `sshcfg web` | Start with a filter. If a host is called exactly that, it's selected |
| `sshcfg --list` | Print the aliases, one per line, included files too |
| `sshcfg --list --long` | Alias, address, user and key, separated by tabs |
| `sshcfg --check` | Run the check that opening does and print what ssh rejects |
| `sshcfg --no-mouse` | Leave the [mouse](#mouse) to the terminal this time |
| `-F file` | Use another config. Works with all of these |
| `--version`, `--help` | |

`--list` doesn't need a terminal or run ssh, so it also works on a broken config. It leaves out aliases ssh wouldn't take on its command line. If an included file can't be read, you get the rest and exit status 1.

`--check` exits with 0 if ssh accepts the config, 1 if it doesn't and 2 if it couldn't be checked. That last one includes `Match exec` when there's no terminal to ask in: nothing gets run then. A host that's set up twice is fine with ssh, so that's only a note on stderr. `P` in the program finds a lot more. For dotfiles in git, put this in `.git/hooks/pre-commit` and make it executable:

```sh
#!/bin/sh
exec sshcfg --check -F ssh/config
```

It checks the file on disk, not what's staged.

The output works with other tools too. If you happen to use [fzf](https://github.com/junegunn/fzf), which sshcfg doesn't need:

```sh
ssh "$(sshcfg --list | fzf)"
```

To complete aliases with Tab, add this to `~/.bashrc`:

```sh
complete -o default -W '$(sshcfg --list 2>/dev/null)' sshcfg
```

Or to `~/.zshrc`, after `compinit`:

```sh
_sshcfg() { compadd -- ${(f)"$(sshcfg --list 2>/dev/null)"} }
compdef _sshcfg sshcfg
```

## Limits

- `Match` blocks are read-only, and so are [some included files](#included-files).
- The "from" and "ignored" notes in the form, and the filter, don't take `Match` blocks into account. `V` does.
- Pasted text goes into the current field, or nowhere. That relies on the terminal supporting bracketed paste, which most do. Without it, text pasted outside a field acts as keypresses.
- `B` can delete backups over 1 MB, but not show or restore them.
- The smallest usable terminal is 60x10. The help text needs a few more rows than that.

`NO_COLOR` turns colors off. Yellow turns magenta on a light background if the terminal announces it in `COLORFGBG`. Many don't.

## Tests

```sh
python3 tests/run.py
```

They drive the real program in a pseudo-terminal, with a fake `ssh` for connecting and the real one for checking configs. Your own `~/.ssh` isn't touched.

`run.py` runs several at a time and takes well under a minute. `python3 -B -m unittest discover -s tests` does the same one by one, in a minute or two. For a single class: `cd tests && python3 -B -m unittest test_edit.KeyTests`. `-B` keeps Python from leaving `__pycache__` folders behind.

Functions have docstrings and full type hints, and a test keeps it that way. To check the hints: `pipx run mypy==2.5.0`, the settings are in `mypy.ini`.

GitHub runs both on every push to `main` and every pull request, on macOS and on one Linux drawn at random from `.github/distros.json`. The job is named after the one it got. `gh workflow run tests.yml` runs all of them, and `-f image=debian:12` just that one. Nothing gets uploaded or cached.

`tests/scale` builds a Docker image of a client with 20,000 hosts and 10,000 keys, to see where sshcfg gets slow. The keys get made during the build. How to run it is at the top of its `Dockerfile`.

To keep credentials out of the repository, turn on the git hooks once per clone:

```sh
git config core.hooksPath .githooks
```

They stop a commit or a push with anything in it that looks like an SSH key (public ones too), a token or a password. A push gets checked commit by commit, since what you took out again is still in the history. If it only looks like a secret, write `not-a-secret` on that line. git's own `--no-verify` skips them.

`tests/ssh_said.json` has what OpenSSH 7.6 to 10.6 really print about broken configs and failed logins, so a change in how sshcfg reads that shows up without having them all installed.

The reasoning behind most decisions is in [the design doc](docs/superpowers/specs/2026-12-24-sshcfg-design.md).

## License

[MIT](LICENSE)
