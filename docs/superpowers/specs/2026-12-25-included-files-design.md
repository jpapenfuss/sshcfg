# Editing included files

Draft, not approved yet. Builds on [the main design](2026-12-24-sshcfg-design.md), whose rules all still hold.

## Intent

Hosts from `Include`d files are in the list, but `E` only says "edit it there". The end goal is managing the whole ssh config environment, so sshcfg should edit them where they are.

## Goals

- `E`, `D`, `C`, `M`, `R`, sharing, groups and marks work on a host from an included file like on any other
- A save writes exactly one file
- What the form says about inherited and overridden values is right for a host in an included file, main config included

## Non-goals, for now

- Moving a host from one file to another
- Sharing settings between hosts from different files, or marking hosts across files
- Making new included files, or editing `Include` lines

## Approaches

- **A. One file at a time (picked, pending approval).** The list always shows everything, but only one file is being edited. `E` on a host from another file switches to it. Saving, undo, backups and crash recovery stay per file and work as they do today.
- **B. All files at once.** Edit anything, save everything together. Allows moving hosts between files. But there's no atomic swap for several files: a crash halfway leaves a mix nobody ever checked. Undo, recovery and "changed on disk" would all have to span files.
- **C. Leave it to `sshcfg -F ~/.ssh/work`.** Works today, but checks that file alone. It can't see that the main config sets something first, so shadow warnings and inherited values are wrong.

A doesn't rule out B. Moving hosts between files is the one thing that needs it.

## How it looks

```
 sshcfg  ~/.ssh/work (from ~/.ssh/config)          unsaved changes  ? help
   Alias    Address     User    Key
   web1     10.0.0.1    deploy  id_ed25519

 From ~/.ssh/work, editing this one
 > db1      10.1.0.4    admin   id_work

 From ~/.orbstack/ssh/config, read-only
   orb      127.0.0.1   default id_ed25519
```

- The order of the list doesn't change when the file does.
- The title bar says which file `S` writes. The heading says it too.
- `E` or any other edit on a host from another file switches to it, without asking if nothing is unsaved.
- With unsaved edits it asks first: `S` save them and go on, `D` drop them, `Esc` stay.
- `A` and `G` always mean the main config, since that's where new hosts and Defaults go. They switch back the same way.
- `Enter`, `W`, `T` and the filter don't care which file is being edited.

## What stays read-only

The form still opens, and says why:

- We can't write it, or it belongs to another user
- It isn't in the list to begin with: included under some `Host` or `Match`, or by a path only ssh can work out
- An `Include` pattern would match our own dot files next to it, like `Include conf.d/.*`. ssh would read the backups as live config

If the comments at the top say the file is generated or not to be edited, ask before the first edit: the tool that wrote it may overwrite it. Ask once per file and session.

## Checking an edit

ssh has to read an edited file by way of the main config, or it judges it without its context. So:

1. The edit goes to a working copy next to the included file, as for the main config
2. A stand-in for the main config goes next to that, the same except for its `Include` lines. Each has its files spelled out in ssh's order, with the copy in place of the original. One line stays one line, so line numbers fit
3. If the file is included by another included file, that one gets a stand-in too, all the way up
4. `ssh -G -F` runs on the stand-in. Paths in its errors get mapped back to the real ones

Tried with OpenSSH 10.2: same result for every host as with the glob, edits count, errors have the right file and line.

A stand-in never becomes live config. Only the file being edited gets swapped in by a save.

## Under the hood

- `App.root` is the main config, `App.doc` and `App.store` the file being edited. Usually they're the same
- `load_includes()` and `host_rows()` start from the root and put `App.doc` in where its path comes up. `Row.source` stays `None` for the file being edited, so the checks for "ours" keep working
- `Ledger`, inherited values and shadow warnings go through the root. An edit in one file can change what a host in another gets, and those comparisons have to see it
- An included file that's read more than once shows its hosts once. Edits count everywhere it's read
- Switching starts undo over. Going back past a save is what backups are for
- At startup, look for leftover edits next to every listed file, not just the main config

## Order of work

Each step keeps every test passing and gets merged on its own.

1. Stand-ins: check an included file through the main config. Nothing changes on screen
2. Root and current file apart: rows, inherited values, `Ledger`
3. Switching, title bar, headings, `E` with its form
4. The other edits, one by one: delete, copy, move, groups, sharing, marks, notes, undo
5. Problems, backups, restore and leftovers for included files
6. Random sessions over several files, compared with real ssh as before

## Testing

- For random configs with includes, `ssh -G` says the same with the stand-in as with the real thing, for every host
- After any session, only the files that were saved differ, byte for byte
- Killed at any point, every file is whole, either old or new
- On Mac and Linux, tests never read the real `~/.ssh`

## To decide

- **Switching with unsaved edits.** Asking keeps a save to one file, at the cost of a question now and then. The alternative is keeping unsaved edits in several files and saving one after another, which is most of B's trouble.
