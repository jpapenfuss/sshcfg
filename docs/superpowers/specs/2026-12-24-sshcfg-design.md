# sshcfg design

Status: approved 2026-12-24, then corrected after a sanity check against OpenSSH 10.2p1. Items marked **[call]** are the designer's, not the user's.

Since then, as of 2026-12-30: this is the design as it was approved, kept for the reasoning. The program has moved on in these
places, and there the code and [the docs](../../README.md) count:

- Command keys are small letters and a capital is another key. `K` is the only capital in use. Where this says `E`, `D` and so on,
  read `e` and `d`. Letters no longer work in either case
- Included files can be edited, see [the second design](2026-12-25-included-files-design.md). What this one says about them being
  read-only is from before that
- A config that ssh rejects still doesn't open, but sshcfg offers to open it in an editor at that line, and checks again after
- The order of the list and the switch for the history are in `settings.json` under `$XDG_CONFIG_HOME`, not in `state.json`
- Edits left by a session that died: a copy sshcfg can't open gets named with the reason instead of ignored, and drives
  without file locks offer them too
- Only one sshcfg at a time can have unsaved edits to a config. `.config.sshcfg.lock` next to it says who
- `f` on the problems screen also closes the permissions of a key file, after asking. It doesn't only touch the config
- sshcfg reads the public half out of a private key file, so fingerprints don't only come from the `.pub`
- A session that ends right away stays on screen until a key, with any exit status and not just 255

## Intent

A TUI for managing `~/.ssh/config`. Three reasons it exists, in the user's terms:

1. Simplify managing the file.
2. Reduce syntax and configuration errors.
3. Give a UI for selecting hosts, users and keys.

Inspired by [sshs](https://github.com/quantumsheep/sshs), which only picks and connects. Option reference: https://man.openbsd.org/ssh_config.5

End goal: manage the whole ssh config environment. v1 focuses on `~/.ssh/config` itself. Users who split their config across files are not the main audience, so keep `Include` support light.

## Goals

- Browse and filter hosts, connect to them, add/edit/delete them
- Edit global settings
- Associate private keys with hosts
- Cover common options with typed widgets, everything else with a generic field
- Never put a broken config in place

## Non-goals (v1)

- Editing `Include`d files: shown read-only for now. That's a later goal, so don't bake in a one-file assumption where avoiding it is free
- **[call]** Editing `Match` blocks: shown read-only
- Deleting, moving or renaming key files
- Managing `known_hosts`, beyond forgetting one changed host key
- Windows

Making and installing keys, adding them to the agent and moving hosts were on this list too. They got built after all, see [Around the config](#around-the-config-keys-connecting-organizing).

## Anti-goals

- Reformatting or losing anything the user wrote by hand
- Handling secrets. sshcfg never asks for, reads or stores a password or passphrase

## Constraints

- Python 3, everything in the single executable `./sshcfg`
- Portable across macOS and mainstream Linux, using stdlib `curses`
- **[call]** Python 3.9+, stdlib only
- **[call]** Tests live outside the tool, in `tests/`, on stdlib `unittest`. The shipped tool is still one file

## Approaches

- **A. Edit in place (picked).** Keep every original line, change only what was edited. Comments, order and unknown options survive. More parser work.
- **B. Parse and regenerate.** Simpler code, uniform output, but reformats hand-written files and can lose or detach comments.
- **C. Own hosts in a separate `Include`d file.** Dropped: can't edit the hosts the user already has.

A wins because losing hand-written content or changing block order can change what ssh does.

## What the user decided

- Approach A
- menuconfig-style UI: checkboxes, select boxes, and text fields where appropriate
- Always operate on a temp copy, make date-suffixed backups, swap atomically
- `E` edits, `Enter` connects
- Check the config with the `ssh` binary before opening it, and refuse to operate on one that fails
- Hosts from `Include`d files appear as read-only rows for now
- The UI never prompts for passwords. It runs `ssh`, whose own prompts handle key passphrases and passwords

## Screens

Sketches show intent, not exact layout.

Host list. The bottom panel shows the selected block:

```
 sshcfg  ~/.ssh/config                                   unsaved changes

   Alias    Address        User    Key
 > web1     10.0.0.5       deploy  id_work
   bastion  b.example.com

 From ~/work, read-only
   db1      10.0.0.9       admin

 Shared settings
   Defaults (Host *)
 -- web1, line 5 -------------------------------------------------------
 HostName 10.0.0.5
 User deploy
 Enter connect  E edit  A add  C copy  D delete  G defaults  / filter  Q quit
```

Edit form. One scrolling form, not nested menus. Pickers and text fields pop up next to the row they edit:

```
 sshcfg  ~/.ssh/config > web1

   Alias                   web1

 Connection
 > Address                 10.0.0.5
   User  +- Address ------------------------------------+
   Port  | 10.0.0.5                                     |
         | Enter accept  Ctrl-U clear  Esc cancel       |
         +----------------------------------------------+
   Compress traffic        [-] yes, from Host *
 -- HostName -----------------------------------------------------------
 What the selected option does, and its default.
```

- **[call]** The rule above the help names the ssh_config keyword.
- **[call]** An unset option shows what it inherits from another `Host` block or the top of the file. A set one says when an earlier line makes ssh ignore it, or that ssh rejects it. Options that add up show how many more come from elsewhere. These ignore `Match` and `Include`, like the warning below.
- **[call]** Colors come from the terminal's own palette, and `NO_COLOR` turns them off. Line drawing falls back to ASCII outside UTF-8.
- **[call]** `Tab` jumps between sections. `S` saves from the form too. `/` finds an option by label, ssh name or help text, `N` goes to the next match.
- **[call]** A form opens at the setting changed last, if this block has it, until a save. Making one change to many hosts is the most common chore.
- **[call]** `U` or `Ctrl-Z` undoes the last edit, `X` unsets. A form can't undo past the point where it was opened, its block may not have existed yet.
- **[call]** `?` lists every key of the current screen by purpose, plus what the marks mean. One table, `KEYS`, feeds it and the footers, and a test presses every key to compare the two.
- **[call]** The footer is for what you can't get by without: act on the selected thing, find, undo, save, leave. Second ways to do something, moving around and occasional tools are only in `?`. `? help` sits in the title bar, where a full footer can't push it out.
- **[call]** `Ctrl-R` redoes. A form only redoes what was undone in it, for the same reason. Every redo entry holds the whole document after the edit, so undoing and redoing gives back the same bytes. An edit that changes something clears them.
- **[call]** On the list, undo and redo select the host they changed, and drop the filter if it hides that host. Redoing a delete selects the host that took its place. In a form they select the changed row instead, and the list behind keeps its host.
- **[call]** `H` lists the changes since the last save, plus undone ones. The words come from comparing the lines before and after, so an edit only has to name itself. Going back asks first and says how many changes it undoes.
- **[call]** `L` in a form goes to the line that beats the selected one, or the one the value comes from. It opens that block's form on top, `Esc` returns. The inner form can't undo past where it was opened, the outer one can undo what was done in the inner. That's safe: forms never remove blocks, and only ever add `Host *` at the end, so the outer form's index stays right.
- **[call]** `C` copies a host under a new alias, right below the original unless an earlier block would beat it there.
- **[call]** Pasting puts the first line in the current field. Outside a field it does nothing, so pasted text never runs as commands. Unknown escape sequences are ignored too.

**[call]** Behavior:

- One row per concrete alias. `Host web web1` gives two rows; editing either says the block is shared. Wildcard-only blocks get one row and can't be connected to.
- An alias that appears in several blocks gets one row per block. Each row edits its own block.
- HostName, User and Key columns show what the host's own block says or shares with others by name, if that's what ssh ends up using. Values inherited from `Host *` or a pattern stay out.
- `Enter` connects only on the host list. Inside forms it opens or edits the selected field, as in menuconfig.
- Booleans are tri-state: `[*]` yes, `[ ]` no, `[-]` unset. Unset removes the line, which differs from writing `no`.
- Letters work in either case. Arrows and `j`/`k` move. `/` filters on alias, hostname, user, key and note. Every word has to match.
- **[call]** A filter ranks: exact alias, start of the alias, start of a word in it, anywhere in it, other columns, the note. The first word typed decides, ties keep the list's order. Without a filter nothing gets reordered. The ranked list is flat, since an exact match in an included file has to beat a loose one in this file, and the caption says which file it's from. Shared settings stay last, `Enter` can't do anything with them.
- **[call]** `via:` follows ssh: the first value wins, including inherited ones, and only the first hop of a `ProxyJump` uses a jump of its own. `user:` and `key:` look at the same settings as the columns.
- **[call]** `O` picks the order. Shared settings keep the file's, there it means something. A new key always selects the best match, so what `Enter` connects to never depends on how fast someone types.
- Too-small terminals get a message rather than a crash. Resizing redraws. Color is optional.

## Fields

**[call]** A table in the script maps each option to a group, label, type, choices and help text. The help for the selected option always shows at the bottom of the screen. Types: `bool`, `enum`, `int`, `text`, `user`, `keys`, `list`.

Each option also has a value syntax, which decides quoting:

- **single**: one argument, quoted if it needs it
- **multi**: several arguments, each quoted separately. `LocalForward "8080 localhost:80"` is an error. `ProxyJump` goes here too, unquoted, since ssh takes its quotes literally
- **raw**: rest of the line as is. Never add quotes, and `#` is part of the value. `RemoteCommand`, `ProxyCommand`, `LocalCommand`, `KnownHostsCommand`

And each `list` option has a repeat rule:

- **repeats**: one line per item, all count. `IdentityFile`, `LocalForward`, `RemoteForward`, `DynamicForward`, `SendEnv`
- **one line**: all items on a single line, because only the first line counts. `SetEnv`, `UserKnownHostsFile`. Treat these as single-value options for the first-wins, unset and shadowing rules

| Group | Options |
|---|---|
| Connection | HostName, User, Port, ProxyJump, ProxyCommand, AddressFamily, Compression, ConnectTimeout, ServerAliveInterval, ServerAliveCountMax |
| Authentication | IdentityFile, IdentitiesOnly, AddKeysToAgent, IdentityAgent, ForwardAgent, UseKeychain, PubkeyAuthentication, PubkeyAcceptedAlgorithms, PasswordAuthentication, PreferredAuthentications |
| Host keys | StrictHostKeyChecking, UserKnownHostsFile, HashKnownHosts, HostKeyAlgorithms |
| Forwarding | LocalForward, RemoteForward, DynamicForward, ExitOnForwardFailure, ForwardX11 |
| Session | RequestTTY, RemoteCommand, SendEnv, SetEnv, ControlMaster, ControlPath, ControlPersist |
| Other | Every other option, once it's set. **[call]** `Add an option...` lists them all and searches names and descriptions |

- **Every option ssh has gets a description**, old spellings and retired ones included. Never send people to a manual. A test checks this against ssh's own keyword list and what `ssh -G` prints.
- Host names (the patterns on the `Host` line) are editable at the top of the form.
- Enums that also take free text (AddKeysToAgent, ForwardAgent, ControlPersist) offer the choices plus "custom". `PubkeyAuthentication` is an enum too: it has more values than yes and no.
- At startup, probe the installed `ssh` for each option in the table, with `-F /dev/null` so the real config isn't read, and hide what it rejects. `UseKeychain` is Apple-only, for example. If a hidden option is already in the file, show it under Other.
- The user picker lists `User` values already in the config plus the local username, plus "type a new one".

### Several hosts at once

**[call]** `Space` and `*` mark hosts, `E` and `D` then work on the marked ones.

- Only single hosts in this file can be marked. A wildcard or `Host *` in the mix would change hosts nobody picked.
- `E` opens the normal form on a stand-in block that holds what all of them have in common, so find and the pickers work as usual. Rows where they differ count the values, the help names the hosts.
- One change is one undo step, checked once. ssh only expands `%` tokens for the host it's asked about, so it's asked about one that really uses the new value.
- Options that add up, and lists: ask whether to add or replace when the hosts differ. Everything else is replaced.
- Aliases that share a block with a marked host, and marked hosts the filter hides, are named before anything changes.
- A host is never made to jump through itself, it's left out and the message says so.
- The message says what changed on how many hosts, how many already had it, and where an earlier line makes ssh ignore it.
- Deleting removes only the marked aliases from a shared block. It names the hosts that jump through a deleted one, unless they go too.
- A mark is the header line plus the alias. Undo restores the same line, so a deleted host comes back marked. Marks follow a rename, survive a save, and are gone after `Esc`.
- With one host marked, `E` and `D` are the ordinary ones for that host.

### Jump hosts

**[call]** `ProxyJump` gets a picker of known aliases, ones already used as jumps first.

- A bare name that matches no `Host` gets a warning, not a refusal: it may be a real DNS name.
- Deleting a host names the blocks that jump through it. Renaming one offers to update them.

### Keys

- Candidates: regular files in `~/.ssh` whose first line is a private key header. Read only that line.
- Show the file name, and type and fingerprint from `ssh-keygen -lf` on the `.pub` when there is one.
- `Enter` uses the highlighted key alone, `Space` picks several. Plus "enter a path" for keys elsewhere. Write paths under home as `~/...`.
- `IdentityFile` entries accumulate, so picking a key doesn't stop ssh offering others. On a host's first key, offer to set `IdentitiesOnly yes`.
- Warn, don't block, when an `IdentityFile` doesn't exist. Skip the check for values holding `%` tokens or `${}`.

### Hosts from ssh commands

- New host and Address take a whole `ssh`, `scp`, `sftp` or `ssh-copy-id` command. One parser, `read_command`, for both and for shell history.
- It splits words like a shell but never expands anything. A variable, glob or command substitution in a part we'd keep is refused, in the remote command it doesn't matter.
- Same precedence as ssh: the first value wins, except for switches like `-A` and `-t`.
- Flags become the option they stand for. The rest is left out and named on screen. A remote command isn't turned into `RemoteCommand`, that would break plain logins, and its text isn't shown since it can hold a password.
- Options this ssh doesn't have are left out too.
- Relative key paths only work from one folder, so they're resolved against the current folder (pasted commands only) and `~/.ssh`, or left out.
- A host counts as already there if the command names its alias, or if address, port, user and jump agree. Anything the command doesn't say about user or jump agrees. A match on address can still be added again on purpose.
- If a wildcard block such as `Host *.corp.lan` covers the address, the suggested alias is the full name, or its settings would be lost.

Shell history (`I`):

- Asks each time, naming the files, before opening any. Looks at `$HISTFILE`, `$ZDOTDIR` and the usual zsh, bash and fish places, at most the last 16 MB of each.
- Only lines that start an ssh command are parsed. `sshpass`, `SetEnv` and anything that looks like a password or token skips the whole line, better one too many. Only the number skipped is shown.
- One entry per address, user and port, with the options used most. Each use counts half as much for every month of age. Without timestamps, a thousand commands count as a month.
- Adding several is one undo step.
- `known_hosts` is out: usually hashed, and it has no users.

## File model

**[call]** The document is an ordered list of lines with original text and line endings. Blocks are views over it: the preamble before the first header, then each `Host` or `Match` block.

- Load then save with no edits is byte-identical. This includes CRLF, tabs, missing final newline and non-UTF-8 bytes.
- Parse as OpenSSH does: case-insensitive keywords, `Key value` and `Key=value`, quoted arguments, trailing `#` comments. Raw options are the exception, see Fields.
- Changing a value rewrites only the value. Indent, keyword case, separator and trailing comment stay.
- New options go after the block's last option, using that block's indent (default four spaces). Quote by the option's value syntax.
- If a single-value option repeats in a block, the first one is live, so edit that one. Unset removes all of them.
- Comment ownership: unindented comment lines directly above a header, with no blank line between, belong to that header's block. Indented comments belong to the block above. Any other comment after a block's last option belongs to no block.
- Deleting a block removes its header, options and own comments. Comments that belong to no block stay. One blank line after the block goes with it. Confirm first and show exactly which lines go. Call out any `Include` among them, since ssh treats one after the last host as part of that host.
- Deleting an alias that shares a block removes just that alias.

### Notes

**[call]** A host's note is the comment that belongs to it, no marker or special format. Notes written by hand show up and ones written here look the same.

- Taken from the first of these that has one: above the header, behind the patterns on the `Host` line, directly below the header. Only `Host` blocks, all aliases of a shared one get the same note. `Defaults` shows the row only if there's a note.
- Not notes: commented-out options and hosts, along with the comments above and inside a commented-out host. Headings (four or more `#`, decorated or boxed lines). Editor modelines and markers of tools like Ansible. When in doubt it's not a note: hiding one is a nuisance, overwriting a commented-out setting loses something. The form counts what it left out.
- `#User bob` counts as an option if the keyword is real and the value could be one. `# Port 2222 is blocked` has too many words for `Port`, so it's a note.
- The field joins the lines with spaces. An edit keeps every line whose words didn't change and rewraps the rest at 78 columns, in the style of the line it replaces. One that was a single long line stays one. New notes go directly above the header as `# text`.
- What's written has to read back as the same note. A line break that would leave `Port 22` alone on a line moves, and a note that is nothing but `Port 22` is refused.
- A copy gets the note, with a reminder to check it. Commented-out options and headings stay with the original.
- No mark or column in the list: the preview already shows the note, and the columns need the width.

### Included files

- Follow `Include` as ssh does: `~`, globs in lexical order, relative paths from `~/.ssh`, nesting up to 16 deep. Skip missing files. Report unreadable ones and too-deep nesting as errors, since ssh refuses the whole config over them. Expand `${VAR}`; show paths with `%` tokens as unresolved.
- Their hosts get a section per file, with its name and "read-only" in the heading. Filter and `Enter` work; `E` opens the form read-only; `D` says which file to edit.
- **[call]** List hosts only from `Include` lines in the preamble or under `Host *`. Under any other block, ssh applies the included file only when that block matches, so listing its hosts would mislead. Show those lines read-only in the block's form instead.
- `User` values from included files feed the user picker.
- The form and the preview count included files where ssh reads them: a value can come from one, or be ignored because of one. That goes both ways, a host from an included file shows what it gets from the config. Files ssh only reads for some hosts aren't compared.

### Order matters

ssh uses the first value it finds for most options. `ProxyJump` and `ProxyCommand` compete: whichever comes first, even as `none`, makes ssh ignore the other, so the warnings and inherited values treat them as one option.

- Insert a new host before the first block that would match its alias, or before the first `Match`, whichever is earlier. Go above that block's own comments. Otherwise append.
- Globals edit the `Host *` block, created at the end of the file if missing. Existing preamble options are listed on the same screen as "Top of file (overrides hosts)" and are editable, but new ones don't go there.
- Warn when an earlier matching block already sets a single-value option the user is editing. Name the line. This is a static check across `Host` blocks and the preamble; it ignores `Match` and `Include`.

### Problems

**[call]** `P` on the list shows what ssh accepts but probably isn't meant. The list shows the count, and nothing when it's zero.

- Two groups, "Doesn't work" and "Worth a look". False alarms make people ignore the list, so a check has to be nearly always right to get in. A setting that's overridden by the same value isn't listed, and neither is `StrictHostKeyChecking no` next to `UserKnownHostsFile /dev/null`.
- One cause is one entry. A `Host *` above 50 hosts is one problem, not 50.
- "Ignored" means for every name the block covers. `Host web1` above `Host web1 web2` is how ssh_config is meant to be used. For wildcards, only an earlier pattern that covers all of theirs counts.
- Anything about something missing (a socket path, a key, a jump that ends a circle) stays quiet if a `Match` block or an included file might set it.
- Jumps are followed through the first hop only. ssh passes the hops before it to each later one with `-J`, which beats that one's own `ProxyJump`.
- A missing key isn't a problem if its `.pub` is there: ssh then asks the agent for the other half.
- Keys are checked with `stat`, never opened.
- `ssh -G` with `/dev/null` as config says which options it no longer supports. ssh skips others, like `Protocol`, without a word, so those aren't listed.
- `F` appears only where there's one clear fix. It's an ordinary edit: checked by ssh and undoable. It never touches files other than the config, so for permissions and folders the text gives the command.

## Startup check

Before drawing anything, read the config once into the working copy, then scan, check and open that copy. If `ssh -G` fails, print ssh's error with file and line to stderr and exit 1. No UI, no copy left behind, no repair mode: the user fixes it in an editor.

- Check a dummy name, plus each concrete alias whose block contains a `%`, since bad tokens only show for the matching host
- No `ssh` on `PATH` is also a refusal
- So is a default config that's writable by others or owned by someone else. ssh rejects those too, but `-F <copy>` can't show it. With `-F` ssh doesn't care, so neither does sshcfg
- And a config that isn't a regular file
- A missing or empty config passes
- **[call]** `Match exec` consent is asked here, on the plain terminal. If declined, or if the check times out, open anyway and show `Not checked by ssh`: that config hasn't failed, it's unknown

## Saving

1. On start, copy the config to a `0600` temp file in the same directory. All edits go to that copy. A missing config starts empty. If `~/.ssh` is missing or not writable, keep the copy in the system temp directory; on first save create a missing `~/.ssh` as `0700` and write a new temp file there to swap in.
2. After each edit, update the copy and validate it with `ssh -G -F <copy> -- <alias>`, using the alias being edited, or a dummy name for globals and wildcard blocks. Give it a timeout, since `CanonicalizeHostname` may do DNS lookups. A timeout means not checked, not invalid. Show errors against the field when the line number maps to one.
3. On `S`, show a diff and confirm. Refuse to save while validation fails.
4. The diff is against the live file, so it shows exactly what a save replaces. If that file changed since it was loaded, say so. Offer to keep both if that's safe (see Two versions), overwrite (the backup keeps the other version) or cancel. If it's gone, offer to create it again. Compare once more after the diff is confirmed and right before the swap, and save nothing if it changed.
5. Write and fsync the new version to a temp file, then copy the live file, if there is one, to `.config.bak-YYYYMMDD-HHMMSS` beside it (the prefix follows the config's name), never overwriting an existing backup. Never prune backups.
6. `os.replace` the `0600` temp file onto the live path. If anything fails before that, remove the temp file and the backup. SIGTERM, SIGHUP and SIGINT wait until the save is done. As root, keep the old file's mode instead: `sudo sshcfg -F /etc/ssh/ssh_config` mustn't lock everyone else out. Root can't open another user's config, saving would take it away from them.

If the config is a symlink, resolve it at save time and replace the target, so dotfile setups keep their link. Backups and temp files go beside the target. Both names start with a dot: `*` in an `Include` skips dotfiles, so an old backup can't be read as live config.

Quitting with unsaved edits asks: save, discard or cancel. After that the temp copy goes. On any other way out it goes too, unless it has unsaved edits.

### Leftover edits

**[call]** Next to the copy is a base file, the config those edits started from. Without it there's no telling an edit from a change somebody else made later.

- The copy is `flock`ed while sshcfg runs. The kernel drops that lock however the process ends, so an unlocked copy is a leftover. A pid can be reused, a lock can't. The copy is locked before it gets its name, and each edit swaps a new, locked one in, so there's never half a copy or an unlocked live one
- Drives without locks: name the copy, but don't offer or delete it
- Copies in the system temp folder carry a hash of the config's path, since everybody's copies are there
- Only take a regular file of our own, `0600`, with one link, and never follow a symlink. Ignore the rest without a word
- No difference with its base or with the config: delete it quietly. Otherwise offer it, newest first, one at a time
- Merge onto the config as it is now, as one `apply()`. If that clashes, or an older sshcfg left no base, continuing puts the whole old version back. Say so first
- Delete a leftover only once its edits are in our own copy, or when the user confirms

### Two versions

**[call]** On a key, and before waiting for one, `stat` the config. If it changed, read it. No timer. On the list, ask, and drop the key: it was about the old version. Not while typing a filter, the letters would answer the question. A form only gets a message, since loading would move its block. Ask once per version, the title bar keeps showing it.

- A new version has to pass the same checks as at startup before it can be loaded or combined
- If it brings a `Match` or `Include` line ours didn't have, an earlier yes to running commands doesn't cover it. It counts as not checked
- Loading or combining clears the undo steps, since those would take the other change out again. Our own edits become one step
- Merge by block, matched by name. Refuse if both touch the same block. Also refuse if both add hosts in one spot and their order could matter (a pattern among them, or the same alias), if an alias ends up in more blocks than before, or if a host one side jumps through was removed by the other
- ssh checks the combined version, and saving still shows its diff

### Backups

`B` on the host list. **[call]** on everything but the first two points:

- Never prune on its own. Deleting is by hand, one or all but the newest N, after a list of what goes
- Restoring loads the content into the working copy through the same path as any edit, so it's one undo step, ssh judges it and only a save touches the live file. If ssh rejects the backup, say so before restoring
- Each line says what changed between that backup and the next newer one, the newest against the live file. So `removed web3` is on the backup that still has it. The diff at the bottom is against the working copy instead, since that's what a restore replaces
- A single host is the whole block with its comments. If the same block is still there it's replaced in place. Otherwise it goes below the block it used to follow, but above any newer block that would beat it. Names other blocks have taken since move back, their other names and settings stay
- The heading of a group isn't part of its first host, so it's neither restored nor renamed with it. A host goes back on the lists it shared settings through. If such a list is gone, what it got from there is written into the host. Anything that still differs from then, from a wildcard or the defaults say, is named in the message
- Only regular files named exactly like a backup of this config count, beside the symlink's target. Before reading or deleting one, check it's still the same file. Links are never followed
- Order by the time in the name, which is local. If the file's own time is off by whole time zones, use that instead: it's right when clocks go back or after a trip
- The list is read again after every key that isn't a move, another sshcfg may have saved. Backups over 1 MB aren't opened, but can be deleted

### Limits of `ssh -G`

Tested on OpenSSH 10.2p1:

- It catches unknown keywords and bad values with line numbers, even in blocks that don't match. Bad `%` tokens are only caught for the host that matches, hence validating against the edited alias
- It accepts odd HostName and User values such as `-foo` or `"foo bar"`, so sshcfg rejects whitespace, a leading dash and web addresses itself
- It rejects some alias characters without a line number, so sshcfg applies the same rule when an alias is typed
- It does not catch missing key files or shadowed values, so sshcfg checks those itself
- It **runs** `Match exec` commands. If the config or a file it includes has one, ask once per session before validating. If declined, use only sshcfg's own checks for the whole session and say so on the save screen
- Includes can change while sshcfg is open, so `validate` rescans before every run. If that finds a `Match exec` nobody agreed to, or an include it can't read, ssh doesn't run and the config counts as not checked. It never asks mid-session. If nobody was ever asked, checking resumes once a scan is clean. Unless the user agreed, ssh also gets an unusable `$SHELL`, so a file that changes after the scan can't run anything

## Connecting

- Leave curses, run `ssh -- <alias>` with the terminal inherited, then return to the list. **[call]** Returning matches sshs's default.
- If ssh exits 255, its own error status, wait for a keypress so the message can be read. Other codes come from the remote shell, so just return.
- Use a no-op SIGINT handler while ssh runs, then restore the old one. Not `SIG_IGN`: ssh would inherit it and Ctrl-C couldn't stop a hanging connection.
- With unsaved edits, ask whether to save first, since ssh reads the live file.

### History

**[call]** `$XDG_STATE_HOME/sshcfg/state.json` (default `~/.local/state`), `0600` in a `0700` folder. Per real config path it has alias, last use and count, plus the order of the list and whether history is on.

- Written when connecting starts, since a session can last for days
- Every write reads the file again under a lock and changes only its own entry, so two windows don't undo each other. The order changes only in the window where it was picked, others get it next time
- A broken file counts as empty. An unwritable one means history lasts until sshcfg quits, and only `O` says so
- Renamed hosts keep their entry and deleted ones lose it, both on save. Hosts edited by hand elsewhere leave an entry nobody sees until it's cleared
- Root doesn't write into another user's folder, `sudo` can keep `HOME`

## What ssh ends up with

**[call]** `V` in the list or a form shows the result of `ssh -G` on the working copy. The form's notes are a static guess, this is ssh's own answer. For rows that aren't a single host it asks for a name.

- It goes through `validate`, so the `Match exec` rules hold here too. A config ssh rejects has no answer, so there's only a message.
- `ssh -G` doesn't say where a value comes from. sshcfg walks the files in ssh's order to find the line, then runs `ssh -G -F /dev/null` with just the lines it found as `-o` options. A line gets named only if ssh gets the same value from it, which also covers ssh's own spellings, like 120 for 2m. Past a `Match` that sets the same option there's no claim.
- Without `-F`, ssh also reads the system-wide config. The view checks a temp copy with an `Include` of that file at the end. If the file has `Match exec` or an `Include` sshcfg can't follow, it's left out and the view says so: nobody was asked about those.
- If the config canonicalizes names, the view turns that off for its own runs and says so. Looking shouldn't cause DNS traffic.
- ssh reaches the first jump host by that host's own settings, its own jump included, and the others through the one before. The chain follows that, and flags one that leads back to itself.
- `-T` overrides `RequestTTY`, so these runs leave it out.
- It never asks the agent what it holds, that can pop up a password manager.

## Around the config: keys, connecting, organizing

All of this is **[call]**, built on 2026-12-24.

- **Nobody else asks for secrets.** ssh, ssh-keygen, ssh-add and ssh-copy-id run in the plain terminal and do their own asking. Background runs (`T`, finding out why a login failed) get no terminal, so they can't ask at all. A host that would ask counts as reachable. One gap: a ProxyCommand that is itself `ssh` doesn't get those options, so it may send empty passwords.
- **Why a connection failed takes a second try.** Reading ssh's errors from the real session would need a pipe or a pty in between, and that changes prompts and sessions. So `W` after a failure runs `ssh -v -N` once more, after asking.
- **`-i` doesn't mean only that key.** ssh adds it to the ones in the config. Connecting with another key therefore leaves the config out with `-F /dev/null` and spells out the rest.
- **ssh-copy-id can be fooled.** It decides a key is installed by logging in, which works with any other key the host has. With several keys plain ssh does the job.
- **A private forward always says `localhost:`.** Without an address GatewayPorts decides, and that can come from any block, `Match` or included file. We don't try to work out which hosts it hits: if it's on anywhere, a line without an address "may be open to your network".
- **Sharing settings has to prove itself.** What every host gets is compared before and after, by our rules and by `ssh -G`. Any difference means it doesn't happen. The shared block goes behind the hosts, since ssh takes the first value.
- **Several names on a Host line are shared settings if each also has its own block**, above or below. Going by order made hosts show up twice after moving one, and a rename then lost what they shared.
- **Groups are just comments.** A heading is what the notes already don't count as one. When it's not clear, it isn't a heading. One that repeats the alias below it belongs to that host.
- **Consent is for what was there.** A yes to running a config's commands doesn't cover ones that show up in the file later.

## Command line

**[call]** `sshcfg [-F file] [filter ...]`, or `--list [--long]`, `--check`, `--version`, `--help`. `-F` picks another config, works with all of them and is passed on to `ssh`.

- A filter starts the list filtered and selects the host with exactly that alias. It never connects by itself: a typo would log you in somewhere.
- `--list` only parses. No ssh, no terminal, and a config ssh rejects still lists. It leaves out names ssh refuses on its command line, since the output ends up in shells. `--long` prints the rows of the host list, so an alias in two blocks has two lines.
- `--check` shares its check with opening. Exit status 0 is fine, 1 is rejected, 2 is anything that kept it from finding out: `Match exec` with nobody to ask, a timeout, no ssh, an unreadable file. A hook that treats "don't know" as fine would be lying.
- A missing default config is fine, as it is for ssh. A missing `-F` file is an error for `--list` and `--check`: that's a typo, and the hook would pass forever. Opening still starts a new file there.

## Testing

- Unit: byte-identical round trip over a fixture set, each edit touching only the expected lines, insertion position, shadow detection, key discovery, include expansion
- Integration: save flow in a temp directory (backup, permissions, symlink, changed-underneath, failed validation leaves live file alone), against real `ssh -G`
- UI: drive the program in a pty with `-F` on a fixture and a fake `ssh` on `PATH` for connecting
- `tests/run.py` runs one process per test class, several at a time
- Tests never touch the real `~/.ssh`

## Left to the builder

Internal structure, exact layout and colors, help text, message wording.
