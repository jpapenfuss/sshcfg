# Hosts

Everything about the entries in the host list: getting them in there, finding them, keeping them in order, and changing
many of them at once. What the settings themselves do is in [Settings](settings.md).

- [Add a host](#add-a-host)
- [Add a host from a command you already use](#add-a-host-from-a-command-you-already-use)
- [Find hosts in your shell history](#find-hosts-in-your-shell-history)
- [Copy a host](#copy-a-host)
- [Rename a host](#rename-a-host)
- [Delete a host](#delete-a-host)
- [Find a host](#find-a-host)
- [Sort the list, and see what you used last](#sort-the-list-and-see-what-you-used-last)
- [Keep hosts in groups](#keep-hosts-in-groups)
- [Move a host](#move-a-host)
- [Work with included files](#work-with-included-files)
- [Write a note on a host](#write-a-note-on-a-host)
- [Change the same setting on several hosts](#change-the-same-setting-on-several-hosts)
- [Keep settings that several hosts share in one place](#keep-settings-that-several-hosts-share-in-one-place)

Nothing on this page reaches your config until you press `s`, and `u` undoes each step. See [Saving](saving.md).

## Add a host

Press `a` and type an alias, a short name you make up. With the alias `web1` you connect with `ssh web1`. The form opens
on `Address`: press `Enter` there and type the IP or the server's name. In the file that's:

```
Host web1
    HostName 10.0.0.1
```

An alias can't have spaces, wildcards, `@`, letters like `ü` or characters that mean something to a shell, can't start
with `-`, and can't be one you already have.

The new host goes in the [group](#keep-hosts-in-groups) and the [file](#work-with-included-files) of the highlighted
one. ssh uses the first value it finds, so sshcfg puts a new host above any wildcard or `Match` block that could
override it. If there's one above the group, the host stays outside the group and sshcfg says so.

## Add a host from a command you already use

Press `a` and paste the whole command in place of an alias:

```
ssh -i ~/.ssh/work.pem -p 2222 -J bastion -L 8080:localhost:80 ubuntu@app.example.com
```

sshcfg shows what each part becomes, suggests an alias and opens the new host. `scp`, `sftp`, `ssh-copy-id` and a bare
`deploy@10.0.0.5:2222` work too. It never runs the command. If you already have a host that goes there, it offers to
open that one.

What a config has no place for is left out, and sshcfg says what: `-v`, or a command to run on the server.

A key without a folder, like `-i work.pem`, is looked for in the current folder, in `~/.ssh` and in your home folder. If
it isn't there it's left out, and you can pick one under `Private keys`.

If the jump hosts in the command lead in a circle, sshcfg adds the host and says that ssh can't connect like that.
Change `Jump through`, or go back to the list and press `u` to take the host out again.

Pasting a command under `Address` in a host you already have works the same way. sshcfg asks before it splits it up.

## Find hosts in your shell history

Press `i` to find hosts in your zsh, bash or fish history that aren't in the config yet. sshcfg names the files and asks
before it reads them.

| | |
|---|---|
| `Enter` | Add the highlighted one, or the ones you picked |
| `Space` | Pick several. They get the suggested aliases |
| `/` | Find one in the list |
| `Esc` | Back |

Hosts you used recently and often come first. Only lines that start with `ssh`, `scp`, `sftp` or `ssh-copy-id` count.
Lines that may have a password in them are skipped, and so are ones with variables or wildcards, since only your shell
knows what those meant. Nothing from your history is stored or sent, except the hosts you add.

These always go in the config itself, not in an included file.

## Copy a host

Press `c` and type the new alias. The copy starts with the same settings and the form opens on `Address`, which is
usually what's different. It goes right below the original, in the same file, or further up if a wildcard or `Match`
above that would override it.

The note comes along. Change it if it isn't true for the new host. A switched-off setting like `#Port 2222` stays behind
if it's above the `Host` line, and comes along if it's indented between the settings.

If the original is on a line with [shared settings](#keep-settings-that-several-hosts-share-in-one-place), the copy is
added to that line and gets them too.

## Rename a host

Press `e`, go to `Alias`, press `Enter` and type the new one.

- If other hosts jump through it, sshcfg offers to point them to the new name, in any file it can edit. `Match` blocks
  and read-only files stay as they are, and it says which ones.
- Lines that share settings by name follow, and so does a `!bastion` on a `Host` line when you rename `bastion`.
- A host without an `Address` connects to its alias. If that alias looks like an address, sshcfg offers to set `Address`
  to the old name, so it goes on working.
- If the new name gets something else from a wildcard or `Match` block than the old one did, sshcfg says what.

Several names with spaces between them are several aliases for one entry:

```
Host web1 www
  HostName 10.0.0.1
```

Each alias has its own row in the list, but they have the same settings: a change to one is a change to both.

## Delete a host

Press `d`. sshcfg shows the lines that go and asks. It also warns about hosts that jump through this one, since they'd
stop working.

Settings that were shared with nobody else by name go too. If the entry has other aliases, only this name goes and the
settings stay for the others. The heading of a group stays, also when its first host goes.

## Find a host

Press `/`, type part of the name and press `Enter` to connect. The best match is on top and selected. While you type:

| | |
|---|---|
| `Enter` | Connect to the highlighted host |
| `Up`, `Down`, `Ctrl-P`, `Ctrl-N` | Move through the matches |
| `Tab` | Keep the filter and use the other keys, like `e` or `*` |
| `Ctrl-W`, `Ctrl-U` | Erase a word, everything |
| `Esc` | Show all hosts again |

`sshcfg web` starts with the hosts that match `web`.

### What you can type

| Filter | Finds |
|---|---|
| `web` | Hosts with `web` in the alias, address, user, key file name or note |
| `web prod` | Hosts that match both words, each of them anywhere |
| `via:bastion` | Hosts you reach through `bastion`, also when the jump comes from your defaults or from another jump host |
| `via:` | Everything behind a jump host |
| `user:root` | Hosts with `root` in the user |
| `user:` | Hosts that get a user from the config |
| `key:id_work` | Hosts with `id_work` in the path of a key, any of their keys and not just the one in the list |
| `key:` | Hosts that get a key from the config |
| `group:prod` | Hosts in a [group](#keep-hosts-in-groups) with `prod` in its title |
| `group:` | Every host that's in a group |

- Capitals don't matter, and part of a word is enough: `user:dep` finds `deploy`.
- You can combine them all: `group:prod via:bastion web`.
- Put no space behind the colon. `user: root` is two words, `user:` and `root`.
- `group:` takes one word. For a group called `big customers`, type `group:customers`.
- Only these four work before a colon. Anything else, like `port:22`, is looked for as it stands.
- `user:` and `key:` also find what hosts get from your defaults or a wildcard, and show it in the column. A plain word
  looks only at what the list shows and the note.
- The filter doesn't take `Match` blocks into account. `v` does, see [Connecting](connecting.md).

### What comes first

1. The exact alias
2. Aliases that start with what you typed
3. Aliases with a word that does, after `-`, `.` or `_`, like the `db` in `web-db`
4. Aliases that have it anywhere
5. Matches in the address, user or key
6. Matches in the note

With several words the first one decides the order. What matched is underlined. With only `via:`, `user:`, `key:` or
`group:` nothing is ranked, so the list keeps its order and its sections.

If an edit takes a host out of the filter, the filter stays, so you can go on with the next one.

## Sort the list, and see what you used last

Press `o` to pick the order:

- **As in the file** is what you start with.
- **By name** sorts hosts within their group and file, `web2` before `web10`.
- **Recently used first** puts those on top. The rest stays in its groups.

This only changes what you see. To change the file, [move the host](#move-a-host). sshcfg remembers the order for the
next time.

For this sshcfg remembers which hosts you connect to from its list, and the line above the settings of a host says when
you last used it. It keeps the alias, the last use and the number of uses, per config, in
`~/.local/state/sshcfg/state.json`. Only you can read that file, and nothing about it goes in your ssh config. A host
you rename keeps its history.

`o` also has `Forget recent hosts...`, and `Turn history off...`, which forgets them too. Both do that for every config
you use, and also delete what's left of a damaged history file. The switch is under `,` as well. Where else sshcfg keeps
things is in [Command line](command-line.md).

## Keep hosts in groups

A comment that looks like a heading starts a group. Everything up to the next heading is in it:

```
#### PROD ####

Host web1
  HostName 10.0.0.1

Host web2
  HostName 10.0.0.2

#### LAB ####

Host db
  HostName 10.0.0.5
```

ssh ignores those comments, so the file works the same without sshcfg. The list shows groups as sections, `Tab` and
`Shift-Tab` jump between them, and `/` with `group:prod` shows only that one.

- **Put a host in a group:** press `m`, then `g`, and pick the group with `Enter`. Press `Enter` again to keep it there,
  `Esc` puts it back.
- **Make a group:** press `m`, then `g`, pick `New group...`, type a name and press `Enter`. Without any groups yet it
  asks for the name right away. It takes the hosts you're moving, once you press `Enter` again to keep them there. A new
  heading looks like the last one in your file, or like `#### work ####` if there's none.
- **Take a host out:** the same, with `No group`.
- **Rename a group:** press `m` on one of its hosts, then `r`. That's done right away, also if you press `Esc` after it.
- **Add a host to a group:** highlight a host in it and press `a`.

A title can have up to 40 characters and 6 words.

### What counts as a heading

| In the file | What sshcfg takes it for |
|---|---|
| `#### work ####`, or any title behind four or more `#` | A heading |
| `# --- work ---` | A heading |
| A title with a line of dashes above and below it | A heading |
| `#### end of work ####` | The end of that group. Hosts below it are in no group |
| `# work` | A [note](#write-a-note-on-a-host) |
| `#### web1 ####` right above `Host web1` | A label of that host. It goes where the host goes |
| A long heading, or a box with several lines of text | Nothing. It's left alone |

## Move a host

Press `m` to move the highlighted host, or all the marked ones together. The list shows the order of the file, and you
see where they land.

| | |
|---|---|
| `Up`, `Down` | One place up or down |
| `Tab`, `Shift-Tab` | To the next group, the previous one |
| `g` | Pick a group or make a new one |
| `r` | Rename the group they're in now |
| `f` | Pick another file |
| `Enter` | Keep them there |
| `Esc` | Put them back where they were |

The note, switched-off settings and blank lines go with the host. After `Enter`, `u` undoes the whole move.

For ssh the first value it finds wins, so the order can matter. The bottom of the screen says what the new place
changes, like `web1: User www, was deploy`, and `Enter` asks before it makes a move like that. If a `Match` block sets
the same thing, or looks at something the host sets, only ssh knows whether it applies, and sshcfg says that instead.

ssh takes `StreamLocalBindMask` and `SyslogFacility` from any block, whether it matches or not. So a move that changes
which line wins is a change for every host, and it says `every host`.

`Match` blocks can't be moved.

## Work with included files

Your config can pull in other files:

```
Include ~/.ssh/work.conf

Host web1
  HostName 10.0.0.1
```

Hosts from `work.conf` are in the list too, below the name of their file. You edit them like the others: changes go to
the file the host is in, and one `s` saves everything, with a diff for each file. `u` and `h` cover all files. Each file
has its own backups, next to it. If several have some, `b` asks which ones you want to see.

Wildcards and `Match` blocks from included files have no row in the list. Settings shared by name, like
`Host web1 web2`, do.

### Where things go

| You press | It goes in |
|---|---|
| `a` | The file of the highlighted host. If you can't edit that one, or another program writes it, the config itself |
| `c` | The file of the original |
| `i` | The config itself |
| `g` in the list | The defaults of the config itself |

sshcfg doesn't make new files to include. Create the file and the `Include` yourself first.

### Move a host to another file

Press `m`, then `f`, and pick the file. Or go on with `Down` past the end of the list, or `Up` past the start, to get to
the next file. Pick a place there and press `Enter`. It's one step for `u`, in both files.

An `Include` counts at the place where it stands, so a host in another file can get other settings. The bottom of the
screen says what changes for ssh, and `Enter` asks first if something does.

Only files you can edit are on offer. A host that has an `Include` line below it stays in its file.

### Hosts that depend on each other

- Renaming a host offers to update the hosts that jump through it, in any file you can edit. Deleting one warns about
  them.
- A `!bastion` on a `Host` line follows when you rename or copy `bastion`, in any file you can edit.
- Hosts from different files can't [share settings](#keep-settings-that-several-hosts-share-in-one-place) through
  sshcfg.

### Which files you can edit

You can edit an included file if it's yours, you can write to it and its folder, and ssh reads it for every host. If its
first lines say that a program writes it, like `generated` or `do not edit`, sshcfg asks before the first edit: that
program may undo your changes.

The others are read-only. The section title says `read-only`, and the form says why:

| Reason on screen | Why |
|---|---|
| `you can't write there` | You have no permission to change the file, or to make files in its folder. sshcfg needs both to save |
| `it belongs to another user` | A save would replace their file with one of yours |
| `ssh only reads it for some hosts` | The `Include` is below a `Host` or `Match` line, so it only counts for some hosts. Hosts from such a file aren't in the list, but `l` in the form can lead there |
| `a Match block includes it` | The `Include` is below `Match all`. The hosts are in the list, but sshcfg doesn't edit what's behind a `Match` |
| `ssh would read sshcfg's own files there, through Include ...` | The pattern, like `conf.d/.*`, also matches the temp files sshcfg makes while it saves |

If a file can't be read at all, its hosts are missing from the list until that works.

## Write a note on a host

A comment above a host is its note:

```
# billing server, ask Sam before rebooting
Host web1
  HostName 10.0.0.5
```

It shows under the host list, and `/` finds words in it. To write or change one, press `e` and `Enter` on `Note`. `x`
removes it. Long notes wrap to several comment lines, and only the lines whose words you change are touched.

If there's no comment above, one behind the alias or right below the `Host` line counts:

```
Host web1  # billing server
  HostName 10.0.0.5
```

With a blank line between the comment and the `Host` line it isn't the host's.

These aren't notes, and sshcfg leaves them alone. The form says when a host has some:

- Switched-off settings like `#Port 2222`. If it's unclear, sshcfg assumes it's a setting.
- Headings like `#### PROD ####`
- Lines for editors like `# vim: ft=sshconfig`

## Change the same setting on several hosts

Say ten servers get a new user:

1. Mark them with `Space`. Or filter with `/`, press `Tab`, then `*` for everything shown. Marked hosts have a `*` in
   front, and the count is above the list.
2. Press `e`. It's the normal form, on `User` to start with. Where the hosts differ it says how many have what, like
   `deploy on 7, admin on 3`, and the help at the bottom names them.
3. Change what you want. Each change goes to all the marked hosts and is one step to undo.

Marks stay when the filter changes, so you can collect hosts from several searches. They also stay after an edit, so you
can change something else next. `Esc` in the list unmarks everything.

| With hosts marked | |
|---|---|
| `Space` | Mark or unmark the highlighted one and move down |
| `*` | Mark every host shown, or unmark them if they all are |
| `e` | Change settings on all of them |
| `d` | Delete them. It asks once, with every line that goes |
| `m` | [Move](#move-a-host) them, also to a group or another file |
| `r` | [Share](#keep-settings-that-several-hosts-share-in-one-place) what they have in common |
| `t` | [Test](connecting.md) if you can log in to them |
| `Enter` | Connect, to the highlighted one only |
| `Esc` | Unmark all |

- **Keys, forwards and variables:** if the hosts have different ones, sshcfg asks whether to add yours or replace
  theirs.
- **Jump hosts:** if you send the marked hosts through one of them, that one is left out.
- **Before the form opens** sshcfg asks if a marked host shares its entry with one you didn't mark, since that one
  changes too, or if the filter hides some of the marked ones.
- **One host marked:** `e` and `d` work on that one, not on the highlighted one.
- **Several files:** you can mark hosts in more than one file, but only `t` takes them all at once. `e`, `d`, `m` and
  `r` want them in one file.
- **What you can't mark:** wildcards, the defaults, and hosts in read-only files.

## Keep settings that several hosts share in one place

When several hosts have the same user and key, that can be in the file once. This:

```
Host web1
  HostName 10.0.0.1
  User deploy
  IdentityFile ~/.ssh/id_work

Host web2
  HostName 10.0.0.2
  User deploy
  IdentityFile ~/.ssh/id_work
```

becomes this:

```
Host web1
  HostName 10.0.0.1

Host web2
  HostName 10.0.0.2

Host web*
  User deploy
  IdentityFile ~/.ssh/id_work
```

That's plain ssh config and works without sshcfg. Such a block has a row under `Shared settings` in the list, and you
edit it with `e` like a host.

### Share what hosts have in common

Mark the hosts with `Space` and press `r`. sshcfg lists what's the same:

<img src="screenshots/share.png" width="706" alt="What three marked hosts have in common, ticked to be shared">

`Space` ticks what to share and `Enter` goes on. A setting can't be shared if a host without it would get it that way,
like `web3`, which has no `Jump through` here. The bottom of the screen says which host. If only some of the marked
hosts have the same value, you can share it and the others keep their own.

Then pick who it's for:

- **A wildcard** like `web*`, if it matches exactly the hosts you marked. New hosts with a name like that get the
  settings too. If it would also match others, sshcfg names them and doesn't offer it.
- **Only the marked hosts**, by name, like `Host web1 web2`. Renaming, copying or deleting one of them in sshcfg updates
  that line.
- **Shared settings you already have**, if they fit.
- **Another wildcard**, which you type yourself.

The shared block goes behind the hosts and normally right before `Defaults`. ssh takes the first value it finds, so a
host's own setting still wins.

### No host changes

Before anything moves, sshcfg compares what every host gets before and after. It also has `ssh -G` print both versions
for the hosts involved, up to 64 of them. If anything would differ, it says for which host and doesn't do it. Otherwise
you see the diff, and `u` undoes it in one step.

- Keys and forwards add up in order, so only the ones that come last in every host can be shared.
- If a `Match` block or an `Include` that sshcfg can't follow could make a difference, that counts as a change.
- If `CanonicalizeHostname` is on, ssh also goes by full names it looks up. sshcfg can't know those, so it doesn't
  suggest a wildcard and warns if you type one.

### See who uses shared settings, or take them apart

Press `r` on a row under `Shared settings` and pick `Who uses ...` to see which hosts get what from there.

`Enter` on that screen writes the settings into those hosts and removes the block, after the same check. If the block
has a wildcard, names that aren't in your list lose the settings.

### Start with empty shared settings

Press `r` with nothing marked, type names or a wildcard, and set what you want in the form. While you type you see which
hosts match. On a row under `Shared settings`, `r` asks first: pick `New shared settings...`.

| | |
|---|---|
| `*` | Any text, also none. `web*` covers `web1` and `web-new` |
| `?` | Exactly one character. `web?` covers `web1`, not `web10` |
| `!web3` | Leaves `web3` out |
| `web* db` | Several, with spaces between them |

For settings that count for every host, press `g` instead. Those are the defaults, `Host *`, see
[Settings](settings.md).
