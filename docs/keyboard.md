# Keyboard and mouse

Every key on every screen. The bottom of the screen names the main ones, and `?` shows the rest where `? help` is in
the top right corner.

- Start here: [The ones to learn first](#the-ones-to-learn-first), [Capitals](#capitals),
  [One key, several meanings](#one-key-several-meanings)
- Hosts: [Host list](#host-list), [Typing a filter](#typing-a-filter), [With hosts marked](#with-hosts-marked),
  [Moving hosts](#moving-hosts)
- Settings and keys: [The form](#the-form), [Finding a setting](#finding-a-setting), [Your keys](#your-keys),
  [When it doesn't connect](#when-it-doesnt-connect), [Settings](#settings)
- Everywhere: [On every screen](#on-every-screen), [Mouse](#mouse), [Marks](#marks)
- Boxes: [Pickers](#pickers), [Text fields](#text-fields), [Questions](#questions), [Saving](#saving),
  [Quitting](#quitting)
- Other screens: [Changes since the last save](#changes-since-the-last-save), [Backups](#backups),
  [Problems](#problems), [Test results](#test-results), [Connect another way](#connect-another-way),
  [What ssh will really do](#what-ssh-will-really-do), [Hosts from shell history](#hosts-from-shell-history),
  [Order of the list](#order-of-the-list), [Shared settings](#shared-settings)
- Changing a value: [Picking private keys](#picking-private-keys), [Lists of values](#lists-of-values),
  [Port forwards](#port-forwards), [Add an option](#add-an-option), [Algorithm lists](#algorithm-lists)
- [Outside the interface](#outside-the-interface)

## The ones to learn first

| Key | In the host list |
|---|---|
| `Up`, `Down` | Move. `k` and `j` do too |
| `/` | Find a host |
| `Enter` | Connect |
| `a` | Add a host |
| `e` | Edit the highlighted one |
| `u` | Undo |
| `s` | Show what changed, then save |
| `Esc` | Go back, on every other screen |
| `?` | Help |
| `q` | Quit |

Nothing is in your real config until you press `s` and then `y`.

## Capitals

Capitals and small letters are different keys. `k` moves up, `K` shows your keys. What's on screen is exactly what to
type.

`K` in the host list is the only capital that does something. Any other one, and `K` on another screen, gets you
`The keys are small letters, except K in the host list. Is Caps Lock on?` and does nothing else. Where you type text or
search, capitals are text like any other. Searches don't care about case.

## One key, several meanings

| Key | Host list | Elsewhere |
|---|---|---|
| `a` | Add a host | Your keys: add to the agent or take out |
| `b` | Backups | Changes: go back to before that one |
| `c` | Copy the host | Another way: copy the command. Questions: usually cancel |
| `d` | Delete the host | Backups: delete some. Lists of values: remove one. Quitting: discard the changes |
| `f` | | Moving: pick another file. Your keys: fix permissions. Problems: fix it |
| `g` | Edit the defaults | Moving: pick a group |
| `h` | Changes since the last save | Your keys: use it for a host. Backups: bring back one host |
| `i` | Find hosts in shell history | Installing a key: go ahead |
| `n` | | Form and what ssh will do: next match. Your keys: make a new one. Questions: no |
| `o` | Order of the list | Installing a key: pick another key. Saving: overwrite |
| `p` | Problems | Another way: put it in the config |
| `r` | Shared settings | Moving: rename the group |
| `t` | Test logging in | Test results: test that one again |
| `v` | What ssh will really do | Form: the same. Questions with a diff: view changes |
| `x` | | Form: unset. Another way: back to what the config says. Lists of values: remove one |
| `y` | Install your public key | Your keys: the same. Questions: yes |

`u`, `Ctrl-R` and `s` always undo, redo and save, on the screens that have them. `s` when quitting saves too.

## Host list

What the actions do in detail is in [Hosts](hosts.md), [Connecting](connecting.md) and [Saving](saving.md).

| Hosts | |
|---|---|
| `Enter` | Connect. Logging out brings you back here |
| `w` | [Connect another way](#connect-another-way): other user or key, one command, sftp, a forward |
| `e` | Edit its settings |
| `a` | Add a host. Takes a whole ssh command too |
| `c` | Copy it under a new alias |
| `d` | Delete it |
| `m` | [Move it](#moving-hosts) up or down in the file, to a group or to another file. Renames groups too |
| `v` | [What ssh will really do](#what-ssh-will-really-do) for it |
| `y` | Install your public key on it, to log in without a password |
| `t` | [Test](#test-results) if you can log in, without opening a session |
| `i` | [Find hosts](#hosts-from-shell-history) to add in your shell history |
| `K` | [Your keys](#your-keys) and who uses them |
| `g` | Edit the defaults (`Host *`), for hosts that don't set their own |

| Find a host | |
|---|---|
| `/` | Filter by alias, address, user, key or note |
| `o` | Pick the [order](#order-of-the-list), and what's kept about recent hosts |
| `Esc` | Show all hosts again |

| Several hosts at once | |
|---|---|
| `Space` | Mark or unmark it and move down |
| `*` | Mark everything shown, or unmark it if all of it is marked |

| Settings several hosts share | |
|---|---|
| `r` | New ones for a group. On shared settings: [who uses them](#shared-settings) |

| Undo and save | |
|---|---|
| `u`, `Ctrl-Z` | Undo the last change |
| `Ctrl-R` | Redo what you undid |
| `h` | [Changes since the last save](#changes-since-the-last-save), go back to any of them |
| `b` | [Backups](#backups), bring back all or one host |
| `s` | Show what changed, then [save](#saving) |
| `q` | Leave sshcfg, asks about unsaved changes |

| Problems, moving around, sshcfg itself | |
|---|---|
| `p` | [What doesn't work](#problems) or may not be what you meant |
| `Tab`, `Shift-Tab` | Next section, previous one |
| `,` | [Settings of sshcfg itself](#settings): the mouse, the order of the list, recent hosts |

## Typing a filter

After `/` in the host list, or when you start with `sshcfg web`. Letters go into the filter, so the keys of the list
don't work until you leave it.

| Key | |
|---|---|
| `Enter` | Connect to the highlighted host |
| `Tab` | Keep the filter, the other keys work again |
| `Esc` | Show all hosts again |
| `Ctrl-W`, `Ctrl-U` | Erase a word, everything |
| `Up`, `Down`, `Ctrl-P`, `Ctrl-N` | Move while you type |

[Hosts](hosts.md) has what you can type, like `via:bastion` or `user:root`.

## With hosts marked

These work on the marked hosts instead of the highlighted one. Marks stay when the filter changes, and `e`, `d`, `m`,
`t` and `r` count the ones it hides too.

| Several hosts at once | |
|---|---|
| `Enter` | Connect to the highlighted one only |
| `Space` | Mark or unmark it and move down |
| `*` | Mark everything shown, or unmark it if all of it is marked |
| `e` | Change a setting on all marked ones |
| `d` | Delete all marked ones |
| `m` | Move all marked ones, also to a group or another file |
| `t` | Test if you can log in to the marked ones |
| `r` | [Share the settings](#shared-settings) they have in common |
| `/` | Filter, the marks stay |
| `Esc` | Unmark all. Once more clears the filter |

| Undo and save | |
|---|---|
| `u`, `Ctrl-Z` | Undo the last change |
| `s` | Show what changed, then save |
| `q` | Leave sshcfg, asks about unsaved changes |

The other keys of the host list still work. `c`, `v`, `w` and `y` go by the highlighted host. With one host marked,
`e` and `d` work on that one, wherever the highlight is.

## Moving hosts

`m` in the host list. The whole file is on screen, and the hosts go up and down in it.

| Key | |
|---|---|
| `Up`, `Down` | One place up or down. Past the first or last place they go on in the file before or after, if there is one |
| `Tab`, `Shift-Tab` | To the next group, the previous one |
| `f` | Pick another file. Going past the end of this one works too |
| `g` | Pick a group or make a new one |
| `r` | Rename the group they're in now |
| `Enter` | Keep them there. Asks first if that changes what ssh does |
| `Esc` | Put them back where they were |

`k`, `j`, the page keys, `Home` and `End` from [On every screen](#on-every-screen) move the hosts as well, and so does
the wheel. A page or `Home` never leaves the file.

## The form

`e` on a host, `g` for the defaults, or `e` with hosts marked. More about it in [Settings](settings.md).

| Change a setting | |
|---|---|
| `Enter`, `Space` | Change it. Yes/no settings just flip |
| `x` | Unset it, so the default counts again |
| `u`, `Ctrl-Z` | Undo, back to when you opened this form |
| `Ctrl-R` | Redo what you undid in this form |

| Find a setting | |
|---|---|
| `/` | Find by name or description |
| `n` | Next match, after `/` |
| `Tab`, `Shift-Tab` | Next section, previous one |

| Where a value comes from | |
|---|---|
| `l` | Go to the line that sets or overrides this one. Asks which if there are several. `Esc` brings you back |
| `v` | [What ssh will really do](#what-ssh-will-really-do) for this host |

| Save and go back | |
|---|---|
| `s` | Show what changed, then save |
| `Esc` | Back to where you were, mostly the list. Your changes stay, unsaved |

In a read-only form you can look around, find, and use `l`, `v`, `?` and `Esc`. The others say why they don't work.

Until you save, the next host you edit opens at the setting you changed last. Handy for making the same change to
several.

## Finding a setting

While typing after `/` in the form. It jumps to the best match as you type, a name before a description.

| Key | |
|---|---|
| `Enter`, `Esc` | Stay on the match, the other keys work again. `n` goes to the next one |
| `Ctrl-U` | Erase everything |
| `Ctrl-W` | Erase a word |

## Your keys

`K` in the host list. What these do is in [SSH keys](ssh-keys.md).

| The highlighted key | |
|---|---|
| `Enter`, `Space` | Go to a host that uses it, or mark them all |
| `h` | Use it for a host, or for all the marked ones |
| `a` | Add it to your ssh-agent, or take it out again |
| `f` | Let only you read the file, or ssh refuses it. `u` doesn't undo this |
| `y` | Install it on a server, to log in without a password |

| More keys | |
|---|---|
| `n` | Make a new one |

| Undo and save | |
|---|---|
| `u`, `Ctrl-Z` | Undo, back to when you opened this screen |
| `Ctrl-R` | Redo what you undid here |
| `s` | Show what changed, then save |

| Move around | |
|---|---|
| `Tab`, `Shift-Tab` | Next section, previous one |
| `Esc` | Back to the list |

## When it doesn't connect

If ssh gives up, its message stays until you press a key. Press `w` there and sshcfg asks, then connects once more to
find out why. `Esc` stops it while it's looking. The screen with the answer has these:

| Key | |
|---|---|
| `Enter`, `Space` | Go to the setting, or do what the row says |
| `u`, `Ctrl-Z` | Undo what you changed from here |
| `Ctrl-R` | Redo what you undid here |
| `s` | Show what changed, then save |
| `Esc` | Back to where you were, the list or the tests |

[Connecting](connecting.md) has the rest.

## Settings

`,` in the host list, for sshcfg itself. Changes count right away, there's nothing to save.

| Key | |
|---|---|
| `Enter`, `Space` | Change it |
| `Esc` | Back to the list |

[Command line](command-line.md) has what's in there and where it's kept.

## On every screen

| Move around | |
|---|---|
| `Up`, `Down`, `k`, `j` | One row |
| `Ctrl-P`, `Ctrl-N` | One row, also while typing |
| `PgUp`, `Ctrl-B` | A page up |
| `PgDn`, `Ctrl-F` | A page down |
| `Ctrl-U`, `Ctrl-D` | Half a page up, down |
| `Home`, `End` | First, last |
| `Tab`, `Shift-Tab` | Next section, previous one, where a list has sections |

| Anywhere | |
|---|---|
| `?` | Help, on the screens with `? help` in the corner |
| `Ctrl-C` | Leave sshcfg, asks about unsaved changes |
| `Ctrl-L` | Redraw a garbled screen |

While you type a filter or a search, `k`, `j` and `?` are text, `Ctrl-U` erases, and `Ctrl-D`, `Ctrl-B` and `Ctrl-F` do
nothing. The arrows, `PgUp`, `PgDn`, `Home` and `End` still move through the list.

In the help, the same keys scroll if it doesn't fit, but not `Tab`, `Ctrl-P` and `Ctrl-N`. `Space` goes a page down. Any
other key closes it.

Pasted text goes into the text you're typing, or nowhere. Of several lines only the first counts, unless they end in
`\` like a long command does. This relies on the terminal supporting bracketed paste, which most do. Without it, text
pasted outside a text field acts as keypresses.

Below 60x10 the screen only says `Terminal too small, needs 60x10`, and only `Ctrl-C` works until there's room. With
unsaved changes that says `Unsaved changes. Make it bigger to quit`, and asks about them once there's room.

## Mouse

| With the mouse | |
|---|---|
| `Click` | Select a row, press a hint at the bottom, put the cursor in a text |
| `Double click` | The same as `Enter` |
| `Wheel` | Scroll |
| `Select text` | Hold `Option` in iTerm2, `fn` in Terminal, `Shift` nearly everywhere else |

Click `e edit` at the bottom instead of pressing `e`. If you change your mind, drag off the hint before you let go. A
single click on a row never connects or changes anything.

> [!IMPORTANT]
> **Selecting text works differently while the mouse is on.** The terminal hands clicks to sshcfg, so dragging doesn't
> select. Hold a key while you drag:
>
> | Terminal | Hold |
> |---|---|
> | iTerm2 | `Option` |
> | Terminal (macOS) | `fn`, or turn off *View > Allow Mouse Reporting* |
> | Nearly all others | `Shift` |
>
> **To turn the mouse off,** press `,` in the host list and `Enter` on `Mouse`. It stays off until you turn it on again.
> `sshcfg --no-mouse` does it for one session.

`,` also has what a double click on a host does (connect, open its settings or only select it), and whether the wheel
scrolls. Everywhere else a double click is always `Enter`. In tmux the mouse needs `set -g mouse on`.

## Marks

| Mark | Where | What it means |
|---|---|---|
| `[*]` | Form | Yes |
| `[ ]` | Form | No |
| `[-]` | Form | Not set here, which isn't the same as no. The defaults decide |
| `from ...` | Anywhere | Set there, and counts here too |
| `ignored` | Anywhere | Does nothing. ssh goes by the line it names, usually because that comes first |
| `not certain` | Anywhere | The line it names may change this when you connect, and only ssh can tell. `v` asks it |
| `ssh rejects this` | Form | ssh can't use it. Fix it or you can't save |
| `can't save` | Top right | ssh rejects something. `s` says what and where |
| `Not checked by ssh` | Top right, and in questions | ssh didn't get to look for mistakes |
| `can't read ...` | Top right | An included file. Its hosts are missing until that works |
| `unsaved changes` | Top right | `s` saves them |
| `changed on disk` | Top right | Something else edited a file since sshcfg read it |
| `*` | In front of a host | It's marked |
| `(*)` | Pickers | What's set now |
| `[1]`, `[2]` | Algorithm lists | Ticked, and the place it gets |
| `^`, `v` | Right edge of a list | There's more above, below |

## Pickers

For a user, a jump host, a group, a file and anything else with a list to choose from.

| Key | |
|---|---|
| `Enter`, `Space` | Take it. While searching only `Enter` does |
| `/` or just type | Search. Words can be in any order |
| `Ctrl-W`, `Ctrl-U` | Erase a word, everything |
| `Esc` | Show all again while searching, else cancel |

`k` and `j` move, unless you type on right away: then they're the start of what you're looking for. Where `(unset)` is
below something like `Someone else...`, as for a user or a jump host, what you type can also be a new value. It shows up
as `Use "..."`.

The type of a new ssh key has a plain list without a search: `Enter` or `Space` takes one, `Esc` cancels.

## Text fields

| Key | |
|---|---|
| `Enter` | Accept |
| `Esc` | Cancel |
| `Left`, `Right` | Move the cursor |
| `Home`, `Ctrl-A` | To the start |
| `End`, `Ctrl-E` | To the end |
| `Backspace`, `Delete` | Erase the character before the cursor, at the cursor |
| `Ctrl-W` | Erase the word before the cursor |
| `Ctrl-K` | Erase from the cursor to the end |
| `Ctrl-U` | Erase everything |

Asking for names or wildcards, for new shared settings say, takes the whole screen and shows the matching hosts below.
There the arrows move through those, and you can only type and erase at the end.

## Questions

The bottom of the box names the answers, like `y delete  n cancel`. Press the letter. `Enter` doesn't answer, so you
can't say yes by accident. `Esc` takes the last answer, which is always the harmless one.

If the text is longer than the box, the keys from [On every screen](#on-every-screen) scroll it, except `Tab`, `Ctrl-P`
and `Ctrl-N`. Where `v view changes` is there, it shows the diff and `b` goes back.

A few have more than yes and no:

| When | Keys |
|---|---|
| Connecting with unsaved changes | `y` shows the diff to save first, `n` connects with the saved file as it is, `c` cancels |
| Installing a key | `i` installs it, `o` picks another key, `n` cancels |
| ssh doesn't accept an edit | `a` accepts it anyway, `r` reverts it |
| Marked hosts have other values already | `a` adds yours to theirs, `r` replaces theirs, `c` cancels |
| The host you're adding is in the list | `o` opens it, `a` adds another one, `c` cancels |
| Unsaved edits from a session that died | `c` continues with them, `t` throws them away, `n` asks again next time, `v` shows them |
| A file changed on disk | `l` loads it, or with edits of your own `k` keeps both. `n` is not now, `v` shows what changed |

## Saving

`s` shows the diff, starting at the first change.

| Key | |
|---|---|
| `y` | Save |
| `n`, `Esc` | Don't, and keep the changes |

If something else changed the file in the meantime, it asks about that first: `k` keeps both versions if they fit
together, `o` overwrites the other one, `c` cancels. See [Saving](saving.md).

## Quitting

`q` in the host list or `Ctrl-C` anywhere. Without unsaved changes that's all. With them it asks:

| Key | |
|---|---|
| `s` | Show what changed, `y` there saves and quits |
| `d` | Discard them |
| `c`, `Esc` | Stay. A second `Ctrl-C` does the same |

In the form of a [port forward](#port-forwards) you haven't put in yet, `Ctrl-C` asks about that first: `y` goes on
without it, `c` stays.

## Changes since the last save

`h` in the host list, the newest change first.

| Key | |
|---|---|
| `Enter` | Show the whole change. `b` in there does the same as here, `c` closes it |
| `b` | Go back to before it, or bring it back if you undid it. Asks first |
| `u`, `Ctrl-Z` | Undo the last one |
| `Ctrl-R` | Redo |
| `Esc` | Back to the list |

## Backups

`b` in the host list. If several files have backups, it asks which one's.

| Key | |
|---|---|
| `Enter` | Show what restoring it changes, then `y` restores it |
| `h` | Bring back one host |
| `d` | Delete this one, or all but the newest few. Shows which before it does |
| `/` | Only show backups where a certain host changed |
| `Esc` | Show all again, or back to the list |

What you restore is an edit like any other: `u` undoes it and `s` saves it. Deleting a backup can't be undone.

## Problems

`p` in the host list.

| Key | |
|---|---|
| `Enter`, `Space` | Go to the setting. Asks which one if there are several |
| `f` | Fix it, where the bottom of the screen says `f fix it` |
| `u`, `Ctrl-Z` | Undo what you changed from here |
| `Ctrl-R` | Redo what you undid here |
| `s` | Show what changed, then save |
| `Tab`, `Shift-Tab` | Next section, previous one |
| `Esc` | Back to the list |

## Test results

`t` in the host list.

| Key | |
|---|---|
| `Enter` | Depends on the result: connect, open its settings, find out what to do, or test it again |
| `Space` | Details, with what ssh says |
| `t` | Test it again |
| `Esc` | Stop the tests that aren't done. After that, back to the list |

The bottom of the screen says what `Enter` does for the highlighted host.

## Connect another way

`w` in the host list. The command it's going to run is at the bottom.

| Key | |
|---|---|
| `Enter` | Start, on the first row. On the others change it, and go to the first row so the next `Enter` starts |
| `Space` | Change it and stay there, to change more |
| `x` | Back to what the config says |
| `c` | Copy the command |
| `p` | Put your choices in the config. Asks first |
| `Esc` | Back to the list |

Forwards stay open until you press `Ctrl-C`. sftp ends with `bye`.

## What ssh will really do

`v` in the host list or a form. On something that isn't a single host it asks for a name to try first.

| Key | |
|---|---|
| `Enter`, `Space` | The whole value and what it's for |
| `/` | Find. `Enter` or `Esc` stays on the match, `Ctrl-U` and `Ctrl-W` erase |
| `n` | Next match, after `/` |
| `l` | Go to the line it comes from |
| `Tab`, `Shift-Tab` | Next section, previous one |
| `Esc` | Back |

## Hosts from shell history

`i` in the host list. It asks before it reads anything.

| Key | |
|---|---|
| `Enter` | Add the highlighted one, or all the ones you picked |
| `Space` | Pick several |
| `/` | Find. `Enter` adds, `Esc` shows all again |
| `Esc` | Back to the list |

## Order of the list

`o` in the host list opens a [picker](#pickers): as in the file, by name or recently used first. It also forgets the
recent hosts, and turns remembering them off or on.

## Shared settings

`r` with hosts marked shows what they have in common:

| Key | |
|---|---|
| `Space` | Tick or untick a setting |
| `Enter` | Go on with the ticked ones. It asks who gets them, then shows the diff |
| `Tab`, `Shift-Tab` | Next section, previous one |
| `Esc` | Back to the list |

`r` on shared settings, with nothing marked, offers `Who uses ...` and `New shared settings...`. In the list of who uses
them, `Enter` writes them into those hosts instead, after showing the diff, and `Esc` goes back.

## Picking private keys

`Enter` on `Private keys` in a form.

| Key | |
|---|---|
| `Enter` | Use the highlighted key. If you've been ticking, use the ticked ones |
| `Space` | Tick or untick, to use several |
| Just type | Go to a key by name. `Esc` forgets what you typed |
| `Esc` | Cancel |

`Enter a path...` and `New key...` are at the end.

## Lists of values

For settings that can have several, like forwards or environment variables.

| Key | |
|---|---|
| `Enter`, `Space` | Edit it, or add one on `Add...` |
| `d`, `x` | Remove it |
| `u`, `Ctrl-Z` | Undo, back to when you opened the list |
| `Ctrl-R` | Redo |
| `Esc` | Done |

An option that keeps its whole list on one line opens a similar box without undo in it. There `Esc` puts the list in the
config as one change, and `u` in the form takes that back.

## Port forwards

`Add...` in a list of forwards has common ones to start from. Type to find one, or type a whole forward like
`8080 localhost:80`. `Enter` accepts and `Esc` cancels. A whole one goes straight in.

The others open in a form first, and so do existing forwards:

| Key | |
|---|---|
| `Enter`, `Space` | Change the row. On the last one, `Add this forward` or `Use this forward`, put it in |
| `Esc` | Back. If you changed something it asks: `y` uses it, `n` forgets it, `c` keeps editing |

## Add an option

`Add an option...` at the end of a form lists everything else ssh can do.

| Key | |
|---|---|
| Just type | Find by name or by what it does, like `old server` or `source address` |
| `Enter` | Choose it |
| `Esc` | Cancel |

The bottom of the screen explains the highlighted one. [Settings](settings.md) has more about them.

## Algorithm lists

For `Ciphers`, `MACs` and the like, after you pick what to do with ssh's own list.

| Key | |
|---|---|
| `Space` | Tick or untick. Where the order counts, the boxes have numbers |
| `Enter` | Use the ticked ones |
| `Esc` | Back |

## Outside the interface

While ssh, ssh-copy-id or ssh-keygen has the terminal, all keys are theirs. `Ctrl-Z` at one of ssh's prompts suspends
both, and `fg` brings you back to it. In sshcfg itself `Ctrl-Z` is undo.

| Prompt | Keys |
|---|---|
| `Press any key to go back, or w to find out why.` | `w` [finds out](#when-it-doesnt-connect), anything else goes back |
| `Press any key to go back.` | Any key |
| `Finish the save, or take it back? [f/t]` | `f` or `t`, then `Enter`. When you start sshcfg after a save got cut off |
| `Check it? [y/N]` | `y` and `Enter` if ssh may run the config's `Match exec` commands |
| `Open ... in ... now? [Y/n]` | `Enter` opens your editor at the line ssh complains about, `n` and `Enter` doesn't |
