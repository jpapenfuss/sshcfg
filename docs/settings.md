# Settings

The form of a host has a row for every setting people use often, and the last row finds all the others ssh has. Press
`e` on a host to open it, or `g` for the defaults that count for every host.

- [The form](#the-form)
- [What Enter does](#what-enter-does)
- [Where a value comes from](#where-a-value-comes-from)
- [Defaults](#defaults)
- [Every row](#every-row)
- [Options without a row](#options-without-a-row)
- [Port forwards](#port-forwards)
- [Problems](#problems)

## The form

<img src="screenshots/form.png" width="706" alt="The form of a host, with a list of hosts to jump through open next to the setting">

The bottom of the screen explains the highlighted row and has the name ssh uses for it, `ProxyJump` for `Jump through`
say.

- `Enter` or `Space` changes a setting, `x` unsets it. Unset isn't the same as no: ssh falls back to your defaults, then
  to its own.
- `/` finds a row by name or description, `n` goes to the next match. If only an option without a row fits, it says
  `Add an option has it`.
- `u` undoes, back to when you opened the form, and `Ctrl-R` redoes. `s` saves without leaving. `Esc` goes back to the
  list.
- `v` shows [what ssh will really do](connecting.md) for this host, everything counted.

ssh checks every change. If it rejects one, sshcfg shows why, and you can take it back with `r` or accept it for now
with `a`. The row says `ssh rejects this` then, and you can't save until it's fixed.

Until you save, the next host you edit opens at the setting you changed last. Handy for making the same change to
several, or [mark them](hosts.md) and change them all at once.

A few forms are read-only, and the line below the title says why: `Match` blocks, and [included files](hosts.md) that
you can't write to or that ssh only reads for some hosts. `v` works there too.

Rows for options your ssh doesn't have are left out. `Use macOS keychain` only exists in Apple's ssh, for example.

## What Enter does

| Kind of setting | What happens |
|---|---|
| Yes or no | Flips right away: `[*] yes`, `[ ] no`, `[-]` for not set, and around again. If the host inherits a yes it starts with no, since that's what changes something |
| A few choices | A list. `(*)` is what's set here, `(unset)` removes the line. Choices your ssh is too old for aren't in it. Where other values work too there's `Something else...` |
| `User` | The users your config has already, your own name on this machine, and `Someone else...` |
| `Jump through` | Your hosts, the ones others go through already on top, and `Somewhere else...`. You can also type a name that isn't in the list. If the host has a jump from elsewhere, or is set to `none`, `none, connect directly` is there too |
| `Private keys` | The keys in `~/.ssh` and the ones the host has. `Enter` uses the highlighted one, `Space` ticks several. `Enter a path...` is for others, `New key...` [makes one](ssh-keys.md) |
| `Known hosts files`, `Send variables`, `Set variables` | A list with `Add...` at the end. `Enter` edits an entry, `d` removes it, `u` undoes, `Esc` is done |
| The three kinds of forwards | The same list, and [a form](#port-forwards) for each entry |
| `Host key types`, `Key signatures` | A [checklist of algorithms](#algorithm-lists) |
| Everything else | A line to type in. An empty one unsets the setting |

In a list, type to find something. `Address` also takes a whole `ssh` command or `deploy@10.0.0.5:2222` and splits it up
after asking. Private keys, forwards and the rest of the command go in their own rows.

If you pick a key for a host that had none, sshcfg asks `Only offer the chosen keys?`, unless that's set already. It
isn't asked for a key you just made: no server knows that one yet, and then the old way in should stay open.

## Where a value comes from

ssh reads the config from top to bottom, and for nearly every setting **the first value it finds counts**. A host can
get one from its own block, from a wildcard like `Host web*`, from the defaults, or from another file. The rows say
which:

| Row says | Meaning |
|---|---|
| `2222` in bold | Set for this host |
| nothing, or `[-]` | Not set here. The help at the bottom of a yes/no row says what ssh uses then, also when that's from the system-wide config. With `-F` ssh doesn't read that one, so it isn't counted then |
| `yes, from Defaults` | Not set here, the host inherits it. It can also say `from Host web*`, `from top of file`, or name another file |
| `2222  ignored, see line 2` | Set here, but an earlier line has it already. Yours does nothing |
| `none  ignored, ssh uses 5, see line 9` | To ssh this `none` is the same as not set, so it went on to the next line that has something |
| `2222  ignored, !web1 leaves it out` | The `Host` line has `!web1` on it, so nothing in this block counts for `web1` |
| `2222  not certain, see line 12` | Something may change this when you connect, and only ssh can tell. See below |
| `id_work  +1 from Defaults` | Set here, and there's one more from the defaults. Both count |
| `id_work  not found` | There's no such key file |
| `ssh rejects this` | It has to be fixed before you can save |

The list under the hosts marks these lines too.

`l` goes to the line behind it: the one that wins if yours is ignored, the one the value comes from, or the one that
makes it uncertain. That opens the block it's in, on the right row, and `Esc` brings you back to where you were. If
several lines have a part in it, it asks which one. On a row that's only set here, `l` has nowhere to go and says so.

`x` on a value that comes from elsewhere changes nothing, there's no line to remove here. It says where the value is
set. To get rid of it for one host, set another value, `none` for `Jump through` say. That doesn't work if the other
line comes first. Then it has to change there.

Some things don't follow the rule of the first one:

- **Private keys, forwards, `Send variables` and `CertificateFile` add up.** ssh uses all of them, so nothing there gets
  ignored, and you can't take one away for a single host.
- **`Jump through` and `Proxy command` count as one setting.** Whichever comes first wins, and the other does nothing.
  The exception is `none` for `Jump through`: on macOS that stops a `Proxy command` from the defaults too, the ssh of
  other systems still uses it. sshcfg asks yours which one it is. To get rid of the command everywhere, set
  `Proxy command` to `none`.
- **`none` for `Connect timeout`, `Keepalive interval` or `ForwardX11Timeout` is the same as not set**, and ssh goes on
  looking. `0` turns them off.

### When it's not certain

Some things are only settled when you connect, and sshcfg makes no promises about those. The row then says `not
certain`, and names the line that decides:

- **A `Match` block** can depend on your user, the network, or what a command says. One that sets this option before any
  other line does may win. If it's only about other hosts, by `host` or `originalhost`, it doesn't count here.
- **An `Include` with `%h` or `[1-3]` in it**, because only ssh can tell which files that is.
- **A file that ssh only gets to through a `Match`**, or through a `Host` that may not fit.
- **`Match final` and `CanonicalizeHostname`** make ssh go over the config a second time, and then more lines can count.

`v` asks ssh and shows what it would do right now, on this machine. Next time it can be something else.

For a wildcard like `web*`, the form counts the lines that hold for every name it matches. Entries that are only about
some of them, or about all but one, aren't in there, so a host can still get something else. Look at the host itself
for that, or press `v` and type its name.

## Defaults

`g` in the host list opens the settings for every host that doesn't set its own. In the file that's a block called
`Host *`. If you have none, sshcfg adds one at the end once you set something. They're in the list too, as
`Defaults (Host *)` under `Shared settings`.

Good ones to have there are `Keepalive interval`, `Add keys to agent` and `Only offer these keys`.

The defaults belong at the end of the file. Above a host they win over what the host sets itself, because ssh takes the
first value. If yours are too early and that gets in the way, `p` says so, and `f` moves them.

Settings above the first `Host` line count for every host as well, and they beat all of them. If you have some, the form
of the defaults shows them under `Top of file, beats every host`.

With several `Host *` blocks, `g` opens the last one. `g` is always about the config itself. Defaults in an included
file have no row in the list. A setting that comes from there says `from Defaults in ~/.ssh/work`, and `l` opens them.
To share settings between only some hosts, see [Hosts](hosts.md).

## Every row

Rows are in the order of the form. The names in the second column are the ones in the file, and in `man ssh_config`.

### At the top

| Row | In the file | What it does |
|---|---|---|
| `Alias` | `Host` | The name you type to connect. Several, separated by spaces, share all the settings. `*` and `?` are wildcards, `!name` leaves one out. On a rename sshcfg offers to update the hosts that jump through it |
| `Note` | a comment | [Whatever you want to remember](hosts.md). ssh ignores it |

### Connection

| Row | Option | What it does |
|---|---|---|
| `Address` | `HostName` | The DNS name or IP to connect to. Without one ssh uses the alias as the address |
| `User` | `User` | The account to log in as. Without one it's your username on this machine |
| `Port` | `Port` | Where the server listens, 22 if not set |
| `Jump through` | `ProxyJump` | Go through another host first. An alias or `[user@]host[:port]`, with commas between several. `none` cancels a jump set elsewhere |
| `Proxy command` | `ProxyCommand` | Connect through a program, for cloud tunnels and proxies. ssh fills in `%h` and `%p` for address and port. Goes in as you type it, don't quote it. Not together with `Jump through` |
| `Address family` | `AddressFamily` | `inet` for IPv4 only, `inet6` for IPv6 only, `any` for either, the default. Try `inet` if connecting hangs on broken IPv6 |
| `Compress traffic` | `Compression` | Helps on slow links, wastes CPU on fast ones. Off by default |
| `Connect timeout` | `ConnectTimeout` | How long to wait for the server, in seconds or like `2m`. Otherwise it's up to the system, which can take over a minute |
| `Keepalive interval` | `ServerAliveInterval` | Check on the server after hearing nothing for this long. Keeps firewalls from dropping idle sessions and notices dead ones. `0` is off, the default |
| `Keepalive misses` | `ServerAliveCountMax` | How many checks can go unanswered before ssh hangs up, 3 by default. Does nothing without `Keepalive interval` |

### Authentication

| Row | Option | What it does |
|---|---|---|
| `Private keys` | `IdentityFile` | The keys to log in with, tried in order, along with the ones from your defaults. Without any, ssh tries the standard names like `~/.ssh/id_ed25519` |
| `Only offer these keys` | `IdentitiesOnly` | Offer only the keys set in the config, not every key in your agent. Fixes `Too many authentication failures`. Off by default |
| `Add keys to agent` | `AddKeysToAgent` | Hand a key to ssh-agent after its first use, so you type the passphrase once. `ask` checks with you first, `confirm` makes the agent ask on every use, a time like `1h` sets when it forgets the key. Off by default |
| `Agent socket` | `IdentityAgent` | Use the agent at this socket and not the one in `$SSH_AUTH_SOCK`. For password managers and other apps that hold keys, they tell you the path. `none` uses no agent |
| `Forward agent` | `ForwardAgent` | Let the server use your agent to ssh onward. Whoever has root there can use your keys while you're connected, so only for hosts you trust. Also takes the path of an agent socket. Off by default |
| `Use macOS keychain` | `UseKeychain` | Save passphrases in the keychain and read them from there. Only in Apple's ssh. Off by default |
| `Public key login` | `PubkeyAuthentication` | Whether to try keys at all. On by default. `unbound` and `host-bound` are about an extension for agent forwarding, you rarely want either |
| `Key signatures` | `PubkeyAcceptedAlgorithms` | Which signature types your keys may use. `+ssh-rsa` helps if a server older than OpenSSH 7.2 turns down an RSA key |
| `Password login` | `PasswordAuthentication` | Whether ssh may use the plain password method. On by default. Many servers ask in another way, so to never be asked set `Method order` to `publickey` |
| `Method order` | `PreferredAuthentications` | Which login methods to try, in order, like `publickey,keyboard-interactive,password`. Ones you leave out aren't tried |

### Host keys

A host key is how a server proves it's the same one as last time.

| Row | Option | What it does |
|---|---|---|
| `Unknown host keys` | `StrictHostKeyChecking` | What to do about a new server. `ask` is the default, `yes` refuses, `accept-new` trusts it. All three refuse a changed key. `no` and `off` connect even then, which is risky |
| `Known hosts files` | `UserKnownHostsFile` | Where ssh remembers servers. New ones go in the first file. `~/.ssh/known_hosts` by default, then `known_hosts2` there. `/dev/null` forgets them, for throwaway machines |
| `Hash known hosts` | `HashKnownHosts` | Scramble the names in that file, so whoever reads it can't see where you connect. Only for new entries. Off by default |
| `Host key types` | `HostKeyAlgorithms` | Which types of host key to accept, best first. `+ssh-rsa` helps with `no matching host key type found` |

### Forwarding

| Row | Option | What it does |
|---|---|---|
| `Local forwards` | `LocalForward` | A port on this machine that leads to something the server can reach |
| `Remote forwards` | `RemoteForward` | A port on the server that leads to something this machine can reach |
| `SOCKS proxies` | `DynamicForward` | A local proxy. Programs that use it reach the network as if they ran on the server |
| `Require forwards` | `ExitOnForwardFailure` | Disconnect if a forward can't be set up. Otherwise ssh only warns. Off by default |
| `Forward X11` | `ForwardX11` | Show the server's graphical programs on your screen. Needs an X server here, XQuartz on a Mac. Root there can get at your screen too. Off by default |

### Session

| Row | Option | What it does |
|---|---|---|
| `Allocate a terminal` | `RequestTTY` | Whether the remote side gets a terminal. `auto`, the default, does so for login shells. `yes` or `force` are for an interactive `Remote command`, `no` is never |
| `Remote command` | `RemoteCommand` | Run this and not a login shell, like `tmux new -A -s main`. Goes in as you type it, `%%` is a percent sign. Interactive ones need `Allocate a terminal`. While it's set, `ssh web1 command`, git and rsync fail |
| `Send variables` | `SendEnv` | Pass these local environment variables on, like `LANG LC_*`. The server has to accept them |
| `Set variables` | `SetEnv` | Set variables on the server, as `NAME=value`. The server has to accept them |
| `Share connections` | `ControlMaster` | One connection for several sessions, so later ones open at once. `auto` is the usual choice. Needs a `Shared socket path`. Off by default |
| `Shared socket path` | `ControlPath` | Where the socket for that goes. `~/.ssh/cm-%C` is a good value, `%C` is different for each host, port and user |
| `Keep shared open` | `ControlPersist` | Keep the shared connection after you log out. `yes` until you stop it, a time like `10m` until it's been idle that long. `no` is the default |

### Other options

| Row | What it does |
|---|---|
| Any option without a row that the host has | `Enter` changes it, `x` removes it |
| `Include` | Reads settings from another file. Read-only here, change it in a text editor |
| `Add an option...` | [Everything else ssh can do](#options-without-a-row) |

## Options without a row

`Add an option...` at the end of the form has everything else ssh can do. Type a name or what you want it to do, like
`old server` or `source address`, and the bottom of the screen explains the highlighted one. Options that are set
already say `set`. One with a row of its own takes you there. Options your ssh doesn't have aren't in the list.

Each option asks in the way that fits it. Choices say what they do, lists open as a list, and numbers, times and paths
say what they mean while you type:

<img src="screenshots/option.png" width="706" alt="Typing a value for RekeyLimit, with what it means below it">

Times can be `90`, `90s`, `10m` or `1h30m`. If a value looks wrong but your ssh takes it, sshcfg asks `Use it anyway?`
and doesn't refuse. A path that leads nowhere is only a heads-up, you may be about to make the file. A value you don't
change stays exactly as it was.

If you type a name sshcfg doesn't know, `Use "..." anyway` is there. It asks your ssh first, and if that doesn't know it
either, it says so and suggests what you may have meant. With `IgnoreUnknown` in your config it doesn't ask.

`Include`, `Host` and `Match` can't be added here.

### Algorithm lists

`Ciphers`, `MACs`, `KexAlgorithms`, `HostbasedAcceptedAlgorithms`, `CASignatureAlgorithms` and the rows `Host key types`
and `Key signatures` are lists of algorithms. ssh has its own list for each, so start from what you want to do with
that:

| Choice | In the file | What it does |
|---|---|---|
| `Add what an old server needs...` | `+name` | See below |
| `add to ssh's list, behind the rest` | `+a,b` | ssh's list stays, yours are the last resort |
| `take out of ssh's list` | `-a,b` | ssh's list without these |
| `put first, ssh's list comes after` | `^a,b` | Yours first, then ssh's. OpenSSH 8.0 and older can't do that, so it isn't offered there |
| `use only these, not ssh's list` | `a,b` | Nothing but yours. You also miss what later versions of ssh add |
| `Type it...` | | The value as text |

Then you tick algorithms with `Space`. The checklist has what your ssh supports, with `old`, `weak` and `broken` ones
marked, and says about each what it's for. Where the order counts, the boxes have numbers.

**If an old server fails with `no matching ... found`,** pick `Add what an old server needs...`, then
`Paste ssh's error message...`. sshcfg adds the best algorithm both sides have, and nothing else. If the error is about
another setting, it says which. Without the message, try the ones it lists from the top. They're weaker than what ssh
uses by itself, so do this for the one host and not in your defaults. After a failed connection [`w`](connecting.md)
does the same for you.

## Port forwards

A forward makes something on the server's side show up on your machine, or the other way round. A database that only
listens on the server itself, for example: with `localhost:5432 localhost:5432` under `Local forwards`, your programs
reach it at `localhost:5432` for as long as you're connected.

`Local forwards`, `Remote forwards` and `SOCKS proxies` list what a host has, each with what it does. `Add...` starts
from a common one like PostgreSQL or VNC, or from an empty form:

<img src="screenshots/forward.png" width="706" alt="The form for a new port forward">

| Row | What it is |
|---|---|
| `Direction` | One of four: open something on the server's side from here, let the server reach something on this machine, or use either one as a SOCKS proxy. If you change it, the forward moves to the list it belongs in |
| `Port here` or `Port there` | The port that programs connect to, above 1023 if it's here. On the server `0` lets the server pick a free one |
| `Address there` or `Address here` | Where it leads, by the name that side knows it. **`localhost` under `Address there` is the server itself, not your machine** |
| The second port | The port of what you want to reach, 80 for a web site or 5432 for PostgreSQL |
| `Who may use it` | `Only this machine`, `Anyone on your network` or one address |
| `Require forwards` | The [setting](#forwarding) for all forwards of this host. With several hosts marked it isn't here, set it in the main form |
| `As text` | What goes in the config, if you'd rather type it |
| `Add this forward` or `Use this forward` | Puts it in. Nothing changes before that, and a line you only looked at stays exactly as it was |

A SOCKS proxy has no address and no second port, the programs that use it say where to go.

For a socket file, enter its full path and not a port or an address. ssh doesn't know `~` there. sshcfg fills it in for
files on this machine, for ones on the server you have to write it out.

Know the syntax? Type it right into `Add...`, as `8080 localhost:80` or the `8080:localhost:80` you'd give `ssh -L`.

What the form can't show stays text, like a `RemoteForward` proxy on a socket file.

### Who can use a forward

`Anyone on your network` really means that: whoever can reach your machine can use the forward, without a password.
`Only this machine` writes `localhost:` in front of the port, so that `GatewayPorts` can't open it.

A line without an address says `Maybe your network too` if `GatewayPorts` is on anywhere in your config, for whichever
host, or could be. Pick `Only this machine` to settle it.

For a port on the server it's `Only the server itself` or `Anyone on the server's network`. The second one also needs
`GatewayPorts` in the server's own config, and usually that's off.

### When a forward fails

ssh connects anyway and only warns. `Require forwards` makes it stop. The form warns you beforehand about:

- ports below 1024, which usually need root
- a port that another forward of the host has already
- a port that another host uses here too. They can't both have it at the same time, so the one that connects second goes
  without
- a forward that several hosts get, for the same reason
- a socket file, which fails if it's still there from last time. `StreamLocalBindUnlink` replaces it

To open a forward only once, without putting it in the config, use [`w`](connecting.md).

## Problems

ssh accepts a lot that can't work. When sshcfg finds some, a line above the host list says so, like
`1 problem, 2 things worth a look. Press p`. `p` lists them:

<img src="screenshots/problems.png" width="706" alt="The list of problems, sorted into what doesn't work and what's worth a look">

The bottom of the screen says why and what to do.

- `Enter` goes to the setting, or asks which one if there are several.
- `f` fixes it, where one fix is clearly right. The hint `f fix it` is only there then.
- `u` undoes and `s` saves, as everywhere.

It covers the config and the included files you can edit. For files another program writes, it only lists what doesn't
work. If a `Match` block or an included file might supply what's missing, it says nothing. It doesn't look at
`/etc/ssh/ssh_config`, and it never connects anywhere.

In the tables below, "`f`" means there's a fix for it, at least in the clear cases.

### ssh rejects this

ssh itself doesn't take the line, and you can't save until it's fixed. These come first. Go there with `Enter` and
change it, or undo what you did.

### Doesn't work: lines that do nothing

| It says | What's wrong | What to do |
|---|---|---|
| `Port 2222 is ignored` | An earlier line has the setting already, in the same block, in another one or in another file | Remove the one you don't want. In the same block `f` removes the ignored line. If it's your defaults that come too early, `f` moves them to the end |
| `Connect timeout none does nothing` | `none` was probably meant to turn off a value from the defaults. To ssh it's the same as not set, so it uses that value | `f` sets it to `0`, which does turn it off. If the other value is in the same block, `f` removes the `none` |
| `Port 22 overrides 3 hosts` | The same, seen from the line that wins: it's above several hosts that set their own | Remove or move it. `f` moves it if it's your defaults |
| `Jump through ... is ignored`, with a `Proxy command` in the same block | The two can't be used together | Unset one |
| `Set variables ... is ignored`, or `Known hosts files` | Several values have to go on one line, and the second line doesn't count | `f` puts them on one line |
| `Keepalive misses 3 does nothing` | It counts missed checks, and those are off | Set `Keepalive interval`, `Enter` goes there |
| `Share connections does nothing` | There's no `Shared socket path` | `f` sets it to `~/.ssh/cm-%C` |
| `LocalCommand never runs` | ssh only runs it if `PermitLocalCommand` is yes | Turn that on under `Add an option...`, or remove the command |
| `Include work only counts for web1` | The `Include` is below a host, so it belongs to that host. A blank line doesn't end that. Other hosts in the file never get their settings | Move the line to the top of the file. `f` does that if nothing can get in the way |

### Doesn't work: names and addresses

| It says | What's wrong | What to do |
|---|---|---|
| `applies to no host at all` | The `Host` line has only `!` names, and those only take hosts out of the others on the line | `f` adds a `*`, for every host but these |
| `doesn't apply to web1` | The same line has `web1` and something like `!web1` or `!web*`, and the one with the `!` wins | Remove one of the two |
| `has a comma in its alias` | Aliases are separated by spaces. ssh takes the comma as part of the name | `f` replaces it. If one of the names exists already, take that one out |
| `has a user in its alias` | ssh takes the part before `@` as the user and looks for the rest, so `Host deploy@web1` never applies | Rename it and set `User` |
| `has - at the start of its alias`, or some other character in it | ssh refuses to connect to a name like that since OpenSSH 9.6. Apple's ssh also refuses some letters | Rename it. `f` takes curly quotes off |
| `Address ... can't work` | There's a user, a port, `https://`, a space or brackets in it. It takes just the name or IP | `f` splits it into `Address`, `User` and `Port`, or takes the brackets off |
| `User ...`, `Method order ...` or `Shared socket path ... can't work` | A user that starts with `-`, a login method ssh doesn't know, or a `$NAME` that needs braces | The bottom of the screen says which. Change it |

### Doesn't work: keys

| It says | What's wrong | What to do |
|---|---|---|
| `key ... doesn't exist` | ssh skips it | Pick another one. In the defaults this is only worth a look, since people take one config to several machines |
| `key ... is open to others` | Other users can read the file, so ssh refuses to use it | `f` lets only you read it, like `chmod 600`. `u` doesn't undo that |
| `key ... can't be read` | The permissions don't let you either, or it's someone else's file | The bottom of the screen has the command, if it's yours |
| `key ... is a folder` | ssh needs the file itself | Pick one |
| `key ... is damaged` | Lost line breaks, Windows line ends or a missing end, mostly from copying it | Get it again from where you have it. The bottom of the screen says what's wrong with it |
| `key ... has no folder` | ssh looks for it in the folder you run it from | Give the whole path. `f` does if it's in `~/.ssh` |
| `key ... has a %x in it` | ssh fills something in for a `%`, and doesn't know this one. It won't connect at all | Write `%%` for one that's part of the name. `f` does if there's such a file |
| `key ... can't work` | A `${NAME}` that's misspelled or not set in this terminal, or a `~name` for a user that doesn't exist here. ssh doesn't connect at all then | Correct the path, or set the variable |

### Doesn't work: jumps and proxies

| It says | What's wrong | What to do |
|---|---|---|
| `jumps through itself` | Often a `Jump through` in a wildcard or the defaults that also applies to the jump host. ssh gives up or starts one process after the other, so sshcfg doesn't connect to it | Set `Jump through` to `none` on the jump host, or leave it out of the wildcard with `!bastion`. `f` does the first if the host's own block comes first |
| `jump in a circle: a > b > a` | Each one needs another to be reached. sshcfg doesn't connect to these either | One has to connect directly: set its `Jump through` to `none` |
| `jumps through a host called none` | `none` only means no jump host if it's all there is on the line, without quotes or a comment. OpenSSH 7.7 and older never know it | `f` puts it on a line of its own, or uses `ProxyCommand none` for an old ssh |
| `has quotes around several jump hosts` | ssh takes the list apart at the commas and ends up with half a pair of quotes for each | `f` takes them off |
| `Proxy command has a %x that ssh doesn't know`, also `Jump through`, `CertificateFile`, `LocalCommand`, `KnownHostsCommand` | ssh gives up on a `%` it can't fill in. The bottom of the screen lists the ones it knows | `f` writes `%%`, for a percent sign that's meant as one |
| `CertificateFile ... can't work` | A `${NAME}` in it is misspelled or not set | Correct the path, or set the variable |

### Doesn't work: shared connections and the agent

| It says | What's wrong | What to do |
|---|---|---|
| `folder ... doesn't exist` | The socket of shared connections goes there. Without the folder ssh quits right after logging in | Make it, the command is at the bottom of the screen |
| `Shared socket path gets too long for web1` | There's room for 86 characters on a Mac and 90 on Linux, and with more ssh quits right after logging in | `f` changes it to a short one |
| `different hosts share one socket`, or `different users` | The path is the same for each. While you're connected to one, connecting to another gets you the first one again | `f` changes it to one with `%C` or `%n` in it |
| `Forward agent ... is neither yes nor no` | ssh takes anything else for the path of a socket, in the folder you start it from | `f` turns it off. For a socket write the full path |

### Worth a look

These can be what you want.

| It says | Why it's here | What to do |
|---|---|---|
| `jumps through bastoin, which isn't in your list` | ssh will look it up as an address. It may be a typo, and then there's a suggestion | Pick a host, if it isn't an address |
| `is set up twice` | A host with two blocks. ssh combines them, but it's easy to change the wrong one | `f` moves everything into the first if that changes nothing for ssh |
| `have exactly the same settings` | Probably a copy you never changed | Change the address. If it's one server, give one host both aliases |
| `Local forwards ... wants a port that's taken` | Two forwards of the host want the same port, and only one can have it | Change one |
| `Include work finds no file` | ssh skips it. Without a `/` or `~` in front it looks in `~/.ssh`, not next to the config | Correct the path in a text editor |
| `only offers chosen keys, but none is chosen` | `Only offer these keys` is on, no key is set and `~/.ssh` has none with a standard name | Pick a key |
| `key ... is the public half` | A `.pub` only works while your agent has the key | `f` takes off the `.pub` |
| `key ... doesn't exist`, in the defaults | See above | Nothing, if the file is on your other machines |
| `connects even if the server's identity changed` | `Unknown host keys` is `no` or `off`, so you won't notice somebody posing as the server. Localhost and hosts with `/dev/null` as known hosts file are let off | `f` changes it to `accept-new`, which doesn't ask about new servers either |
| `lends your keys to every host` | `Forward agent` is on in the defaults. Whoever has root on any server can log in elsewhere as you while you're connected | Unset it there, turn it on for the hosts that need it |
| `... is no longer supported` | Your ssh ignores the option, and complains every time | `f` removes it |
