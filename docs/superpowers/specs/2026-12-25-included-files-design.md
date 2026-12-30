# Editing included files

The user picked approach B, everything else here is our call. Builds on [the main design](2026-12-24-sshcfg-design.md), whose rules all still held then.

Since then, as of 2026-12-30: command keys are small letters now, so read `e` for `E` and so on. See the note at the top of the main design.

## Intent

Hosts from `Include`d files are in the list, but `E` only says "edit it there". The end goal is managing the whole ssh config environment, so sshcfg should edit them where they are.

## Goals

- `E`, `D`, `C`, `M`, `R`, sharing, groups and marks work on a host from an included file like on any other
- Edit hosts in any number of files, and save all of it at once
- Move a host from one file to another
- However a save ends, every file is whole, and sshcfg can always finish it or take it back
- What the form says about inherited and overridden values is right for a host in an included file, main config included

## Non-goals, for now

- Sharing settings between hosts from different files. Which file the shared block goes in has no good answer
- Making new included files, or editing `Include` lines

## Approaches

- **A. One file at a time.** The list shows everything, one file is being edited, and switching means saving first. Every save swaps one file, so nothing about saving has to change. Can't move hosts between files.
- **B. All files at once (picked by the user).** Edit anything, save everything together. There's no atomic swap for several files, so the save needs a journal, see below. Undo, recovery and "changed on disk" span files.
- **C. Leave it to `sshcfg -F ~/.ssh/work`.** Works today, but checks that file alone. It can't see that the main config sets something first, so shadow warnings and inherited values are wrong.

## How it looks

```
 sshcfg  ~/.ssh/config and 1 more                  unsaved changes  ? help
   Alias    Address     User    Key
   web1     10.0.0.1    deploy  id_ed25519

 From ~/.ssh/work, unsaved changes
 > db1      10.1.0.4    admin   id_work

 From ~/.orbstack/ssh/config, read-only
   orb      127.0.0.1   default id_ed25519
```

- An edit goes to the file the host is in. There's nothing to switch
- `S` shows one diff per file and saves them all. No saving just some: only the whole set was checked
- `U` takes back the last edit, in whichever files it was
- `A` and `G` mean the main config. `C` puts the copy next to the original, in the same file
- `M` moves a host past the end of its file into the next one. The preview says so, and what that changes for ssh
- Hosts from any editable file can be marked. `T` tests them all, but editing, deleting, moving and sharing want them in one file, and say so. One form over several files isn't worth what it would take

## What stays read-only

The form still opens, and says why:

- We can't write it, or it belongs to another user
- It isn't in the list to begin with: included under some `Host` or `Match`, or by a path only ssh can work out
- An `Include` pattern would match our own dot files next to it, like `Include conf.d/.*`. ssh would read the backups as live config

If the comments at the top say the file is generated or not to be edited, ask before the first edit: the tool that wrote it may overwrite it. Ask once per file and session.

## Checking an edit

ssh has to read an edited file by way of the main config, or it judges it without its context. So:

1. Each edited file has a working copy next to it, as the main config does. It gets one with its first edit
2. A stand-in for the main config goes in a private temp folder, with a copy of every edited file. It's the same except for its `Include` lines. Each has its files spelled out in ssh's order, with the copies in place of the originals. One line stays one line, so line numbers fit
3. If the file is included by another included file, that one gets a stand-in too, all the way up
4. `ssh -G -F` runs on the stand-in. Paths in its errors get mapped back to the real ones

Tried with OpenSSH 10.2: same result for every host as with the glob, edits count, errors have the right file and line.

A stand-in never becomes live config.

## Saving several files

With one file changed, it's the save we have. With more:

1. Compare every file with what we started from. If any changed on disk, stop and ask, as today
2. Write every new version and every backup, and sync them. Nothing is live yet
3. Write the journal in sshcfg's own state folder, not next to the config, or somebody's archive could bring one along and get other files written. It has the old and new content of every file. It needs nothing else to recover, so nobody can clean up the wrong thing in between. Sync it. From here on the save counts as decided
4. Swap the files in one by one, each atomic
5. Remove the journal

If it fails before 3, nothing happened and the temp files go. If a swap fails in 4, put the ones already done back from their backups, and say so. If even that fails, keep the journal.

If we get killed in 4, the live files are a mix until sshcfg runs again. Two things make that bearable:

- **Order.** Files that only gain hosts go first, ones that lose some go last. A host on its way between files is in both for a moment, never in neither
- **Every mix gets checked too.** Before the first swap, ssh looks at each step along the way. If it would refuse one, try another order. If there's none, say so in the save dialog and let the user decide

At startup, a journal nobody holds a lock on means a save got cut off. If all files are new or all old, it goes without asking. Show which files are done and offer to finish it or take it back. A file that matches neither its old nor its new version was changed by somebody else since: leave that one alone and say so.

## Under the hood

- `App.files` has a document, and once edited a store, for every file by its real path. `App.doc` stays the one the current form or row is about, so most code doesn't have to know
- A step in undo holds the lines of every file it touched
- `load_includes()` takes our edited documents in place of what's on disk. A file that's read twice is one document
- `Ledger`, inherited values and shadow warnings start from the main config. An edit in one file can change what a host in another gets, and those comparisons have to see it
- An included file that's read more than once shows its hosts once. Edits count everywhere it's read
- At startup, look for leftover edits next to every listed file, not just the main config. The working copies of one session share the random part of their names, so edits in several files get offered as one

## Order of work

Each step keeps every test passing.

1. Stand-ins: check edited files through the main config. Nothing changes on screen
2. Several documents: rows, inherited values and `Ledger` know which file they're about (done, and forms show what comes from which file)
3. Saving several files: journal, order, recovery. Tested on its own, killed at every step, before anything uses it (done)
4. `E` and its form, undo across files, title bar, save dialog, and what to ask about a cut-off save at startup (done)
5. Delete, copy, groups, sharing within a file, marks, headings in the list, jump hosts that follow a rename in any file (done)
6. Moving a host to another file (done)
7. Problems, backups, restore, leftovers and history for included files, combining when one changed on disk, and `T` with unsaved edits in them (done)
8. Random sessions over several files, compared with real ssh as before (done, `tests/test_sessions.py` has a short version)

Steps 1 to 3 went into `main` early. 4 to 7 went in together, half an editor is worse than none.

## Testing

- For random configs with includes, `ssh -G` says the same with the stand-in as with the real thing, for every host
- After any session, only the files that were saved differ, byte for byte
- Killed at any point of a save, every file is whole, no host is missing, and the next start can finish or take back all of it
- On Mac and Linux, tests never read the real `~/.ssh`
