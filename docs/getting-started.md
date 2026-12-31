# Getting started

You know `ssh deploy@10.0.0.5` and have never opened `~/.ssh/config`. This gets you from there to a list of servers you
pick from, with nothing to remember.

- [What the file is](#what-the-file-is)
- [Install](#install)
- [First start](#first-start)
- [The host list](#the-host-list)
- [Your first server](#your-first-server)
- [A command you already use](#a-command-you-already-use)
- [A server behind another one](#a-server-behind-another-one)
- [Change something, undo it](#change-something-undo-it)
- [Where to go next](#where-to-go-next)

## What the file is

`~/.ssh/config` is where ssh keeps names for your servers. An entry looks like this:

```
Host web1
    HostName 10.0.0.5
    User deploy
    Port 2222
    IdentityFile ~/.ssh/id_work
```

With that in the file, `ssh web1` does the same as `ssh -p 2222 -i ~/.ssh/id_work deploy@10.0.0.5`. So do `scp`, `sftp`,
`rsync` and `git` when you give them `web1`, since they all go through ssh.

sshcfg edits that file, and connects. It doesn't keep a list of its own: what you set up works with plain `ssh` too,
also on a machine without sshcfg. The file doesn't have to exist yet.

## Install

You need Python 3.9 or newer and OpenSSH. No Python packages.

### Homebrew

On macOS or Linux, with [Homebrew](https://brew.sh):

```sh
brew install jpapenfuss/tap/sshcfg
```

`brew upgrade sshcfg` updates it.

### A single file

Without Homebrew, put the one file it is anywhere on your `PATH`:

```sh
mkdir -p ~/.local/bin
curl -fsSLo ~/.local/bin/sshcfg https://github.com/jpapenfuss/sshcfg/releases/latest/download/sshcfg
chmod 755 ~/.local/bin/sshcfg
```

That gets the latest release. Run it again to update.

### From a clone

The script gets put together from the files in `src/`, with `make` or without:

```sh
python3 build.py
```

Try it with `./sshcfg`, or install it:

```sh
install -m 755 sshcfg ~/.local/bin/sshcfg
```

### If your shell can't find it

Then `~/.local/bin` isn't on your `PATH`. Add this line to `~/.zshrc` or `~/.bashrc` and open a new terminal:

```sh
export PATH="$HOME/.local/bin:$PATH"
```

`sshcfg --version` shows which version you have.

### Where it runs

It's developed on macOS with OpenSSH 10.2, and tested on Ubuntu 24.04 with real logins, by key and by password. The
automatic tests also cover Debian, Ubuntu, Fedora, AlmaLinux, Rocky Linux, Amazon Linux, openSUSE, Arch and Alpine. It
works with the ssh clients of Debian and Ubuntu from OpenSSH 7.6 on. What an old ssh can't do isn't offered.

- openSUSE has a part of Python that sshcfg needs in a package of its own: `python3-curses`.
- On Alpine install `python3`, `openssh` and `ncurses-terminfo`.

The terminal needs at least 60 columns and 10 rows.

## First start

```sh
sshcfg
```

`sshcfg web` starts with the hosts that match `web`. `sshcfg -F work.conf` opens another file, good for a first look
around. [Command line](command-line.md) has the rest.

Nothing you do changes the config until you save, and saving shows you what changes and asks first.

If you have a config already, one of these can come up before the list does:

- `ssh rejects ~/.ssh/config, fix it in an editor first`, with your own path in it. The file has a mistake that stops
  ssh too. sshcfg names the line and offers to open your editor there. After that it looks again.
- `Bad owner or permissions`: other users could write to the file, or it isn't yours, so ssh won't read it. Look through
  it before you run the command in the message, see [Troubleshooting](troubleshooting.md#bad-owner-or-permissions).
- `Check it? [y/N]`: the config has a `Match exec` in it, which runs a command. See [Saving](saving.md).

## The host list

<img src="screenshots/hosts.png" width="706" alt="The host list: hosts in groups with address, user and key, and below them the settings of the highlighted one">

From top to bottom:

- **The first line** has the file you're editing. On the right it says `unsaved changes` when there are some, and
  `can't save` when ssh rejects something. `? help` is there too, except while you type a filter.
- **The line below** is empty most of the time. It shows the filter while there is one, how many hosts are marked, and
  whether sshcfg found [problems](settings.md#problems) in your config: `1 problem. Press p`.
- **The columns** are the alias, which is the name you type behind `ssh`, then address, user and key. They only show
  what's set for the host itself. An empty one isn't a mistake: the value can come from your defaults, or ssh uses its
  own.
- **The sections** are groups, like `PROD` above, and other files that your config includes, like `From ~/.ssh/work`.
  You only have those if they're in your file.
- **`Shared settings`** come last: settings for several hosts at once. `Defaults (Host *)` are the ones for every host.
  You can edit these but not connect to them.
- **The part below the list** is about the highlighted host: its line in the file, when you last connected to it from
  here, its note, and its settings the way they are in the file. Values it gets from elsewhere say so, like
  `User deploy, from Defaults`.
- **The last line** has the main keys. `u undo` and `s save` join them once you've changed something.

`>` is the highlighted host. Arrows move it, or `j` and `k`. `Tab` jumps to the next section. Keys are case-sensitive:
`k` moves up, `K` shows your ssh keys. You can also click, see [Keyboard and mouse](keyboard.md).

An empty list says `No hosts yet. Press a to add one, i to find some in shell history.`

## Your first server

### 1. Add it

Press `a` and make up a short name, `web1` say. That's the alias. It isn't the address or the user, those come next.
Press `Enter`, and the form of the new host opens with `Address` highlighted.

An alias can't have spaces, `*` or `?` in it.

### 2. The address

Press `Enter` on `Address` and type or paste what you give ssh now. A plain `10.0.0.5` or `web1.example.com` goes in as
it is. With more than that, like `deploy@10.0.0.5` or `ssh -p 2222 deploy@10.0.0.5`, it asks `Split this up?` and shows
the parts. `y` puts each where it belongs: `Address`, `User` and `Port`.

If you typed only the address, set `User` too, unless it's the same name as on your own machine. `Enter` on it lists the
users your config has already and your own name here. `Someone else...` lets you type one.

### 3. The key

Skip this if you log in with a password and want to keep it that way.

Press `Enter` on `Private keys`. It lists the keys in `~/.ssh`.

- `Enter` uses the highlighted one. `Space` ticks several.
- `Enter a path...` is for a key somewhere else.
- `New key...` makes one. It asks for a file name, a type and a comment, and what it suggests is fine for all three.
  Then `ssh-keygen` asks for a passphrase. [Making a key](ssh-keys.md) explains the choices.

After you pick a key you had already, it asks `Only offer the chosen keys?`. `y` keeps ssh from trying every other key
your agent has as well. Servers hang up after too many wrong ones.

### 4. Save

`Esc` goes back to the list. `web1` is there, but only in sshcfg so far. Press `s`. You see the lines that get added to
the file, and `y` saves them. If there was a file before, sshcfg keeps the old version next to it and says where, see
[Saving](saving.md).

ssh checks every change you make. If it rejects one, you hear about it right away and can take it back.

### 5. Connect

Press `Enter` on the host. ssh takes over the terminal, and everything you see from here on is ssh itself: the question
about an unknown server the first time, the password, the session. Log out and you're back in the list. A session that
ends by itself right away, like GitHub's hello, stays on screen until you press a key.

If you have unsaved changes, it asks to save first, because ssh only reads the saved file.

If ssh gives up, its message stays on screen. Press `w` there and sshcfg [finds out why](connecting.md). The usual one
with many keys is `Too many authentication failures`: ssh tried too many wrong ones. Pick the right one under
`Private keys` and turn on `Only offer these keys`.

From now on `ssh web1` works in any terminal.

### 6. Stop typing the password

A key only works once the server knows it. Press `y` on the host. If it has no key set and there isn't exactly one in
`~/.ssh`, sshcfg asks which one, and `New key...` makes one. Then it shows which key goes to which server, and nothing
connects before you press `i`. ssh may ask for the key's passphrase first. Then you type the password one more time,
into ssh and not into sshcfg.

After that it offers to check: `c` logs in once with the key and out again. If the host isn't set to use that key yet,
it offers that too. That's an edit like any other, so `s` saves it. [Installing a key](ssh-keys.md) has the details.

## A command you already use

If you have a command that works, you don't need the form. Press `a` and paste all of it in place of an alias:

```
ssh -p 2222 -i ~/.ssh/id_work deploy@web2.example.com
```

sshcfg takes it apart, suggests `web2` as the alias and lists what it's going to set. `Enter` accepts and opens the form
of the new host. This goes in the file once you save:

```
Host web2
    HostName web2.example.com
    User deploy
    Port 2222
    IdentityFile ~/.ssh/id_work
```

It never runs the command. What a config has no place for, like `-v`, is left out, and it says so. If your config goes
to that server already, it offers to open that host instead.

`i` in the list looks for such commands in your shell history, after asking. [Hosts](hosts.md) has more on both.

## A server behind another one

Say `db` can only be reached from `bastion`, a server you can reach.

1. Add `bastion` like any other host: `a`, then its address, user and key.
2. Add `db`. Its address is the one `bastion` knows it by, so an internal one like `10.0.0.9` is right.
3. In the form of `db`, press `Enter` on `Jump through` and pick `bastion`. Hosts that others go through already are on
   top.
4. `Esc`, then `s` and `y`.

`Enter` on `db` now goes through `bastion` in one step, and so does `ssh db`. Your user and key for `bastion` come from
its own entry. If both want a password, ssh asks twice. `y` works for both, so install the key on `bastion` first.

Paste a command with `-J bastion` in it, and `Jump through` is set from the start.

## Change something, undo it

1. Press `e` on `web1`. The form has all its settings, and the bottom of the screen explains the highlighted one.
2. Go to `Port` and press `Enter`. Type another number, press `Enter`.
3. Press `u`. The old port is back, and the message says what it undid. `Ctrl-R` does it again.
4. `x` on a setting removes it, and ssh goes back to your defaults or its own.

In the form `u` goes back to when you opened it. In the list it goes back through everything since you started sshcfg,
one step at a time, deleted hosts too. It also works after a save. That's a change again then, so `s` puts it in the
file. Only if another program changed the file and sshcfg read it again, the steps before that are gone.

`h` in the list shows every change since the last save. `q` quits, and asks if there are unsaved ones.

## Where to go next

- [Settings](settings.md): what every row in the form does, defaults for all hosts, port forwards.
- [Hosts](hosts.md): finding one among many, groups, notes, changing several at once.
- [Connecting](connecting.md): testing logins, connecting as someone else, finding out why it doesn't work.
- [SSH keys](ssh-keys.md): which keys you have and who uses them.
- [Saving](saving.md): backups, and what sshcfg does to your file.
- [Keyboard and mouse](keyboard.md): every key. `?` shows them in the program too.
- [Troubleshooting](troubleshooting.md): what a message means.
