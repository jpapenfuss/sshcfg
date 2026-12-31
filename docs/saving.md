# Saving and safety

Nothing in your ssh config changes until you press `s`, see the diff and say `y`. Until then every edit can be undone,
and after that there's a backup.

- [Saving](#saving)
- [Undo](#undo)
- [Backups](#backups): get back an old version, or a single host
- [What it does to your file](#what-it-does-to-your-file)
- [What it reaches into](#what-it-reaches-into)
- [If it gets killed](#if-it-gets-killed)
- [If something else edits the config](#if-something-else-edits-the-config)
- [If several people share it](#if-several-people-share-it)
- [Match exec](#match-exec)
- [As root](#as-root)
- [Limits](#limits)

## Saving

Edits go to a temp copy first. The top of the screen says `unsaved changes` as long as there are any. While ssh rejects
them it says `1 error, can't save` there instead.

1. Press `s`. ssh checks the result, and you see a diff of what will change on disk.
2. `y` saves it, `n` goes back with your edits still there.
3. The message at the bottom names the backup: `Saved. Backup: ~/.ssh/.config.bak-20261224-133000`.

Hosts can be in [included files](hosts.md) too. One `s` saves all of them, with a diff and a backup for each file that
changes.

ssh only sees the file on disk. If you connect with unsaved edits, sshcfg offers to save them first.

A config that ssh rejects can't be saved. When an edit causes that, sshcfg says so right away: `a` accepts it for now,
so you can fix it later, and `r` takes it back. If ssh couldn't check it at all, you can save, and the diff starts with
`Not checked by ssh` and the reason.

If you quit with unsaved edits, sshcfg asks: `s` saves and quits, `d` discards them, `c` stays.

## Undo

| Key | |
|---|---|
| `u`, `Ctrl-Z` | Undo one step |
| `Ctrl-R` | Redo it |
| `h` | Every change since the last save |

On the list, undo and redo select the host they changed. A new change clears what you could redo. In a form, undo goes
back to when you opened the form. For older changes go back to the list first.

Undo goes past a save too. That changes nothing on disk until you save again.

`h` in the host list shows each change with its diff, newest first. `Enter` shows all of a long one. `b` goes back to
before the selected one, after asking, and that undoes the newer ones too. Undone changes stay in the list until you
change something else, and `b` on one of those brings it back.

A key you made or a login you installed on a server isn't part of this. Undo takes the key out of the config, and its
file stays.

## Backups

Every save keeps the old version. `b` in the host list shows them, newest first, with what changed next. The bottom
shows what restoring the highlighted one would do to what you have now, unsaved edits included. If several files have
backups, it asks which ones you want to see.

- `Enter` restores all of it, after showing the whole diff.
- `h` brings back a single host and leaves the rest alone.
- `/` finds the backups where a host changed next.
- `d` deletes the highlighted one, or all but the newest few. It lists what goes and asks first. There's no undo for
  this.

Restoring is an edit like any other: `u` undoes it, and the real file stays as it is until you save.

### Get back a deleted host

Deleted `web3` last week? Go to the line that says `removed web3`, press `h` and pick it. With many backups, `/` and
`web3` finds that line. Then save with `s`.

It returns to its group and to the settings it shared with others. If one of its names is in use by another host by now,
it takes the name back. If something it got from elsewhere, like the defaults, was different then, sshcfg says so.

### Files next to your config

Backups are plain copies next to the file they're of, called `.config.bak-` with the date and time. They're readable
only for you, and never cleaned up on their own. You can restore one without sshcfg:

```sh
cp ~/.ssh/.config.bak-20261224-133000 ~/.ssh/config
```

If the config is a symlink, they're next to the file it points to. If that's a git repository with your dotfiles, you
may want these lines in its `.gitignore`:

```
.*.bak-*
.*.sshcfg*
```

The second line is for the [temp copy](#if-it-gets-killed) and the [lock file](#if-several-people-share-it).

Dates in the list come from the file names. If your clock was wrong when you saved, so is the order. The first save of a
config that didn't exist makes no backup, there's nothing to keep.

## What it does to your file

- **Edits in place.** Only the lines you change are touched. Comments, order, indentation and options it doesn't know
  stay as they are.
- **Saves are atomic.** The new file is swapped in whole, so ssh never reads half of one. With several files that's one
  swap each, see [If it gets killed](#if-it-gets-killed).
- **Links.** If the config is a symlink, its target gets replaced and the link stays. A hard link doesn't: the other
  name keeps the old version.
- **Permissions.** The file keeps them, except that nobody else gets to write. ssh refuses a config that others can
  write to. A new file is only for you. Access lists and extended attributes are lost.
- **Write-protected files.** Saving replaces one anyway, and it stays write-protected. sshcfg says so above the diff.
- **ssh has the last word.** Each edit is checked with `ssh -G`, which prints settings and doesn't connect. sshcfg won't
  open a broken config either: it prints ssh's error and the line, offers to open `$VISUAL`, `$EDITOR` or vi there, and
  checks again after.
- **It never handles passwords.** Connecting runs plain `ssh`, which does its own asking. It opens your private keys
  only to recognize them and to see if one is damaged, see
  [What sshcfg reads of a private key](ssh-keys.md#what-sshcfg-reads-of-a-private-key).

## What it reaches into

Besides the config and its backups:

- **Programs it runs:** `ssh`, `ssh-keygen`, `ssh-add`, `ssh-copy-id` and `sftp`, whichever come first in your `PATH`,
  and your editor for a config that's broken. Without `/proc`, as on macOS, also `ps` and `sysctl`, to tell if the
  sshcfg behind a [lock file](#if-several-people-share-it) is still running. Commands in the config, like a
  `ProxyCommand` or `Match exec`, run when ssh runs them.
- **The network:** never by itself. ssh connects when you press `Enter`, test with `t`, install a key with `y`, or use
  `w`. A few options, like `CanonicalizeHostname`, make ssh look up names, and `v` says so.
- **Your keys:** `K` lists `~/.ssh` and asks your ssh-agent what it holds. It makes, installs, loads or unloads a key
  and closes its permissions only when you say so. See [SSH keys](ssh-keys.md).
- **Your known hosts:** `Forget the old key` takes entries out, after showing them.
- **Your shell history:** only for `i`, and it asks first.
- **Your clipboard:** `c` under `w` sends the command to your terminal, which may put it there.
- **Two folders of its own:** its settings and what it remembers, see [Where sshcfg keeps its
  files](command-line.md#where-sshcfg-keeps-its-files).

## If it gets killed

Close the window, lose the connection or crash with unsaved edits, and they're still there. The next time you open that
config, sshcfg asks what to do with them:

| Key | |
|---|---|
| `c` | Continue. That's one step, so `u` takes it all back |
| `v` | View the changes first |
| `t` | Throw them away, after asking once more |
| `n` | Not now. It asks again next time |

Edits to several files come back together. Quitting normally leaves nothing behind.

If the config changed in the meantime, your edits go on top of the new version. If both changed the same host, it warns
that continuing undoes the other change to that host, and the rest stays. If they can't be told apart, for example
because the host is gone, it lists everything that continuing would undo.

The edits are in the temp copy, `.config.sshcfg-*`, and `.config.sshcfg.base-*` is what they started from. Both are next
to the config, or in the system's temp folder if `~/.ssh` isn't writable. If there's a copy sshcfg can't open, because
it belongs to somebody else or others have access to it, it names the file and the reason.

### In the middle of a save

A save of one file happens or it doesn't. With several files, some can be new and some old. Each one is whole, and a
host that was moving is in both rather than in neither.

The next time you open that config, sshcfg lists the files and asks in the terminal:

```
Finish the save, or take it back? [f/t]
```

A file that something else changed since then stays as it is.

What it needs for that is in `~/.local/state/sshcfg` (or `$XDG_STATE_HOME/sshcfg`) until the save is done, readable only
for you. If sshcfg can't use that file, it says which one it is. Until you delete it, you can only save one file at a
time.

## If something else edits the config

You can open the same config in two windows, sshcfg only mentions it if the other one has unsaved edits. When the file
changes on disk, it says so at your next key or when you come back from ssh:

- **Without unsaved edits** you can load the new version. Undo starts over from there. If other files have unsaved
  edits, those stay and become one step to undo.
- **With unsaved edits to other hosts** you can keep both. `s` still shows the result before saving it.
- **If both changed the same host,** or ssh rejects the result, they can't be combined. You can carry on, and `s` asks
  before it overwrites. The backup keeps the other version.

The same goes for included files, each on its own. One without any edits of yours gets read again without asking. In a
form you only get a message. Go back to the list to deal with it.

If something deleted the config, `s` creates it again.

## If several people share it

Several people or machines can use the same config, on a shared server or a network drive. Only one of them gets to edit
at a time, and that goes for two windows of your own too.

With your first unsaved edit sshcfg puts `.config.sshcfg.lock` next to the config, with your user name and the
machine's, readable for everybody who can read that folder. It's gone as soon as you save, undo everything or quit. It
also works on network drives that have no file locks, or none that help here, like SMB shares on Linux.

While it's there, others can look around and connect, and sshcfg tells them who is editing. It renews the file every 30
seconds. After about two minutes without that, it asks the next one who wants to edit whether to take over. If your
machine was only asleep, your edits are still there when it wakes up, but you can't save them until the other one is
done.

Some network drives give every file to one user, like NFS with `all_squash`. ssh then refuses `~/.ssh/config` and
included files there with `Bad owner or permissions`, because they aren't yours. It takes a config like that only with
`-F`, and so does sshcfg. That doesn't help with included files there, see
[Troubleshooting](troubleshooting.md#bad-owner-or-permissions).

Other editors don't know about the lock file. If one of those changes the config, [sshcfg notices that
too](#if-something-else-edits-the-config).

## Match exec

`Match exec` in a config runs a command to decide if some settings count. Checking such a config runs those commands, so
sshcfg asks first, each time you start it. It does the same for an `Include` it can't follow, since that file could have
one.

If you say no you can still edit and save, but nothing gets checked and the title bar says `Not checked by ssh`.
Connecting is still plain `ssh`, which runs those commands regardless.

Your yes is for the commands that were in there. If a new one shows up while sshcfg is open, it stops checking until you
restart it and get asked again.

## As root

Better not, but some configs are root's own. sshcfg is stricter then:

- **It follows no symlinks.** If the config is one, or a folder on the way to it, sshcfg names the link and won't open
  it. An included file behind one is read-only. Its own [settings and
  history](command-line.md#where-sshcfg-keeps-its-files) aren't read or written through one, so nothing gets remembered.
  The same goes for `known_hosts`, your keys, and the folder for new ones. Only links directly in `/` are fine, like
  `/var` on macOS.
- **It leaves other people's files and folders alone.** It touches none of those files if they belong to another user,
  or if another user can change a folder on the way. `/tmp` is one of those.

`sshcfg --list` still works on a link, it only reads.

To edit another user's config, run sshcfg as that user.

## Limits

- `Match` blocks are read-only, and so are [some included files](hosts.md).
- The filter doesn't take `Match` blocks into account. The form only says `not certain` where one may change something,
  and `v` asks ssh.
- Pasted text goes into the current field, or nowhere. That relies on the terminal supporting bracketed paste, which
  most do. Without it, text pasted outside a field acts as keypresses.
- `b` can delete backups over 1 MB, but not show or restore them.
- The smallest usable terminal is 60x10. The help scrolls if it doesn't fit.
