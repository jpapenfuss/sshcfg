# Connecting

Press `Enter` on a host and you're logged in. You can also test hosts without opening a session, connect differently
just once, find out why a login failed, and see what ssh makes of your config.

- [Plain connecting](#plain-connecting)
- [Jump hosts](#jump-hosts)
- [Testing hosts](#testing-hosts)
- [Test results](#test-results)
- [Connecting another way](#connecting-another-way)
- [When it doesn't connect](#when-it-doesnt-connect)
- [What ssh will really do](#what-ssh-will-really-do)

## Plain connecting

`Enter` runs your own ssh with nothing but the alias:

```
ssh -- web1
```

If you started sshcfg with `-F work.conf`, the command has that `-F` too. You can type the same in any terminal, sshcfg
doesn't have to be there.

ssh gets the terminal to itself, and sshcfg doesn't see or keep what's in it. `Ctrl-Z` at one of ssh's prompts suspends
both, and `fg` takes you back to the prompt.

**When the session ends** you're back in the host list. Sometimes a line waits for a key first, so you can read what's
on screen:

- ssh gave up, or the connection broke. Press `w` to [find out why](#when-it-doesnt-connect), any other key to go back.
- The session was over within 5 seconds. For the user `git` and hosts with a remote command it's 60, since those say
  something and hang up.

**Unsaved changes** don't count, ssh reads the saved file. sshcfg offers to save first, to connect anyway, or to cancel.
A host that isn't in the saved file yet has to be saved.

**Some rows can't connect.** `Defaults`, wildcards and shared settings aren't a single host. sshcfg also stops before
ssh starts if ssh refuses the alias as a name, or if the jump hosts lead back to where they started.

sshcfg remembers which hosts you connect to, for the [recently used](hosts.md) order. You can turn that off.

## Jump hosts

Some servers can only be reached through another one, often called a bastion. Open the host with `e`, press `Enter` on
`Jump through` and pick the host to go through. The ones you already use for that come first.

```
Host bastion
    HostName bastion.example.com
    User ops

Host web1
    HostName 10.0.0.5
    User deploy
    ProxyJump bastion
```

`Enter` on `web1` now logs in to `bastion` first and goes on from there. You don't have to do anything different.

- **The jump host logs in with its own settings**: the user, key and port of `bastion`, not those of `web1`.
- `Somewhere else...` takes an address or `user@address:port`. For several stops put commas between them, the nearest
  first.
- `none, connect directly` cancels a jump host that comes from your defaults or a wildcard. For OpenSSH 7.7 and older
  sshcfg writes `ProxyCommand none`, which does the same.
- The address of `web1` has to work from `bastion`, not from your machine.
- Each stop may ask for its own password or passphrase.

`v` shows [every stop on the way](#what-ssh-will-really-do), `t` says which one a login fails at. `Proxy command` is for
connecting through a program instead, like a cloud tunnel. A host can't use both.

## Testing hosts

`t` checks if the highlighted host lets you in, or all marked ones, without opening a session:

<img src="screenshots/testing.png" width="706" alt="Test results for seven hosts">

| Key | |
|---|---|
| `Enter` | Connect if that can work, open the host's settings if it can't. On `host key changed` it [looks closer](#when-it-doesnt-connect), on one that wasn't tested it tests again |
| `Space` | Show the details and what ssh said |
| `t` | Test that one again |
| `Esc` | Stop the tests. Once they're done it goes back |

- It's a real login with your own ssh, so jump hosts, `Match` and included files count. It stops as soon as the server
  lets you in: no shell, no command, no forwards, no shared connection.
- Unsaved changes count too, so you can test before you save. If you fix a host's settings from here, the tests still to
  come use the new ones.
- ssh and sshcfg never ask for anything here. A host that wants a password or passphrase says so, and so does a jump
  host on the way. If your agent confirms every use of a key, it still will.
- Unknown host keys are reported and never added.
- Eight run at once, three per server or jump host. With more than five hosts it asks first: servers log every login,
  and some block you for a while after too many failed ones.
- If the config has `Match exec`, testing runs those commands, the same as connecting. Unless you already agreed to that
  when sshcfg started, it asks first.
- A server gets 10 seconds to answer, 10 more for every jump host, or as long as `Connect timeout` says, up to a minute.
  Logging in gets another 15.

## Test results

The bottom of the screen says what the highlighted result means, with the address, key or setting it's about.

### Green: it works

| Result | What it means |
|---|---|
| `works` | The server let you in. The bottom says as which user, with which key and through which jump hosts. It doesn't check that a shell starts |

### Yellow: it will ask you something

Connecting should work, but only you can answer. If the config has `BatchMode`, ssh may not ask, and most of these turn
red.

| Result | What it means |
|---|---|
| `host key unknown` | ssh hasn't seen this server before. Connect, and compare the key it shows with what the server's admin says before you type `yes`. If `Unknown host keys` is `accept-new`, `no` or `off`, connecting adds it without asking. If it's `yes`, ssh refuses, and the result is red |
| `needs a password` | The server asks for one. If it turned down your key first, the bottom says so |
| `needs a passphrase` | Your key has one, and it's not in your agent |
| `needs a password or code` | The server took your key and wants a second step after it |
| `waits for your key` | The server takes the key, but nothing confirmed using it. A security key wants a touch, or your agent asks you to approve |

### Red: it doesn't work

**ssh didn't get to the server**

| Result | What it means |
|---|---|
| `not reachable, connection refused` | The machine is there, but nothing listens on that port |
| `not reachable, no way to get there` | Your network has no path to that address. Are you on the right network or VPN? |
| `not reachable, ...` | Another reason, in your system's words |
| `timed out` | No answer in time. The machine may be off, the address wrong or a firewall in between. It can also be something that takes the connection but doesn't talk like an ssh server, or a login that got stuck |
| `name not found` | There's no address for that name |
| `can't connect from there` | The config tells ssh to connect from an address or network interface this machine doesn't have now |
| `not an ssh server` | Something else answers on that port, a web server for example |
| `server hung up` | It closed the connection before the login. It may be busy, or only let some addresses in |

**ssh doesn't trust the server, or they have nothing in common**

| Result | What it means |
|---|---|
| `host key changed` | This isn't the key the server had before. It may have been set up again, or something else answers in its place. Find out before you connect |
| `host key revoked` | The server's key is on a list of ones not to trust anymore |
| `can't check its key` | `RevokedHostKeys` names a file ssh can't read, so it trusts no server |
| `no matching ...` | ssh and the server share no algorithm, usually because one is a lot older. It can also be the config that allows too little |

**The server doesn't let you in**

| Result | What it means |
|---|---|
| `key refused` | The server only takes keys and knows none of yours, or ssh had none to offer. Check the key and the user |
| `too many wrong keys` | ssh offered more keys than the server puts up with. Pick the right one and turn on `Only offer these keys` |
| `private key missing` | The server takes the `.pub`, but the private half isn't there and your agent doesn't have it |
| `wrong .pub file` | The server takes the `.pub`, but it isn't the public half of the key next to it |
| `key of the wrong kind` | The server takes no RSA keys, so ssh didn't try yours |
| `key left out` | ssh didn't try your key, because `Key signatures` doesn't allow its type or the server only takes the old `ssh-rsa` signature |
| `keys are turned off` | The server wants a key, and the config tells ssh not to use any |
| `passwords are turned off` | The server only takes a password, and the config tells ssh not to use one |
| `wants a password too` | The server took your key and wants a password or code after it. The config tells ssh not to use one |
| `wants another key` | The server took one key and wants a second |
| `wants more than your key` | The server took your key and wants something else as well. The bottom names it |
| `lets nobody in` | The server takes no way of logging in at all |

**The login works, but ssh quits anyway**

| Result | What it means |
|---|---|
| `can't share the connection` | ssh can't put the socket for shared connections where the config says. The folder is missing, you can't write to it, or the path is too long |
| `socket path too long` | The path is so long that ssh quits before it connects |
| `jump host can't share` | The same for a jump host's shared connection |

**Something on the way**

With `jump host` in front, a result from the tables above is about a jump host: `jump host name not found`, `jump host
needs a password`, `jump host key changed`. The bottom says which one. These only exist for the way there:

| Result | What it means |
|---|---|
| `not reachable from bastion, ...` | The jump host works, but can't get to this host. The reasons are the same as above. `not allowed` means that it doesn't pass connections on |
| `not reachable from bastion` | The same over a shared connection, where ssh doesn't say why |
| `jump host not reachable, ...` | ssh can't get to the jump host. With several, one of them may not get to the next |
| `jump host timed out` | No answer from it |
| `jump host stopped answering` | It answered, but logging in got stuck. Your agent or a security key may be waiting for you |
| `jump host refused your key` | It only takes keys, and yours isn't one it knows |
| `jump host didn't let you in` | It takes something the config tells ssh not to use |
| `jump host failed` | It ended before the server answered, for another reason |
| `hung up` | The jump host let ssh through, but whatever is at the address closed the connection right away |
| `proxy command failed` | The host's `Proxy command` ended before the server answered |
| `jumps in a circle`, `jumps through itself` | The jump hosts lead back to where they started. Set `Jump through` to none on one of them |

**The config**

| Result | What it means |
|---|---|
| `ssh refuses the name` | The alias has a character ssh doesn't take, or starts with `-`. Rename it |
| `ssh rejects the config` | ssh finds a mistake in it. The bottom has its message |
| `failed` | None of the above. The bottom has what ssh said last |

### Gray: no result

| Result | What it means |
|---|---|
| `waiting`, `testing` | Not done yet |
| `not tested` | You stopped first, ssh didn't start or took too long to read the config, or the config runs commands now that you didn't agree to |
| `connected since`, `changed since` | You connected to it or changed its settings from here, so the old result may not hold. `t` tests it again |

## Connecting another way

`w` connects to the highlighted host differently, just this once. The config stays as it is.

<img src="screenshots/once.png" width="706" alt="The choices for connecting another way, with the command at the bottom">

Pick what you need, together if you like, then `Enter` on the first row. The command at the bottom is exactly what runs.

| Key | |
|---|---|
| `Enter` | Change a row and go back up to the first one. On that one, start |
| `Space` | Change a row and stay on it |
| `x` | Go back to what the config says |
| `c` | Copy the command |
| `p` | Put the choices in the config after all |
| `Esc` | Back to the list |

**What to do**, one of these:

| Choice | What you get | Command |
|---|---|---|
| `Connect as usual` | A shell, or the remote command from the config | `ssh -- web1` |
| `Run one command` | Its output, then a key brings you back | `ssh -- web1 uptime` |
| `Needs a terminal`, below `Run one command` | For commands that fill the screen or ask something, like top, vim or sudo | `ssh -t -- web1 top` |
| `Browse files` | sftp. `ls` and `cd` look around, `get` and `put` copy files, `bye` leaves. It opens no forwards | `sftp -- web1` |
| `Only its forwards` | No shell. The forwards stay open until `Ctrl-C`. If the config has none, it asks for a port | `ssh -N -- web1` |

**Just this time**, any of these:

| Choice | What you get | Command |
|---|---|---|
| `User` | Log in as somebody else | `ssh -l root -- web1` |
| `Key` | Log in with just this key | `ssh -i ~/.ssh/id_new -o IdentitiesOnly=yes -- web1` |
| `Jump through` | Go through another host | `ssh -J bastion -- web1` |
| `Jump through`, `nothing, directly` | Leave out the jump host or proxy command from the config | `ssh -o ProxyCommand=none -- web1` |
| `Forward a port` | Reach a port on the server, or behind it, while you're connected. The forwards in the config open too | `ssh -L localhost:5432:localhost:5432 -- web1` |
| `Debugging output` | ssh tells what it does: the address, the keys it tries, what the server answers | `ssh -v -- web1` |

For a port, `5432` makes the server's port 5432 reachable as `localhost:5432` here. `8080:80` makes its port 80
reachable as 8080. `8080:db1:80` goes on to `db1`, as the server knows it. Forwards that belong to a host for good go in
[its settings](settings.md).

The command can have a few more options than in the tables, to switch off what the config has in the way. With `Browse
files` some are spelled differently, because sftp has other flags.

Before the command is shown, `ssh -G` gets asked what it makes of it. If something won't be the way you picked it, a
line below the command says so.

- **A key you pick is the only one ssh offers.** `ssh -i` alone doesn't do that: it adds to the keys in the config. If
  the config has some for this host, the command leaves the config out with `-F /dev/null` and spells out the other
  settings, so it gets long. The server may still ask for a password if it doesn't want the key.
- User, key, jump host, forwards and debugging output always get a new connection, not a shared one that's already open.
- The jump host logs in with its own settings, not the user or key you pick here.
- With unsaved changes, sshcfg offers to save first. These commands read the saved file too.
- If one of these fails, there's no `w` to find out why. `Debugging output` shows what ssh was doing.
- If you turned down the check for `Match exec`, ssh isn't asked, and the screen says the config may have a say in it.
  With a key you pick, ssh then offers the keys from the config too.

`c` copies the command through your terminal. Not every terminal allows that, and sshcfg can't tell if yours did. If
pasting gives you something else, select the command by hand. tmux needs `set -g set-clipboard on`.

`p` puts the user, key, jump host or port in the config after all. It shows what changes and asks. That's an edit like
any other: `u` in the host list undoes it, `s` saves it. With a key it also turns on `Only offer these keys`.

## When it doesn't connect

If ssh gives up, its message stays on screen until you press a key. Press `w` there and sshcfg finds out why:

<img src="screenshots/why.png" width="706" alt="Why web1 didn't let deploy in, and what to try">

It connects once more to find out, so it asks first. That second try can't ask for a password or passphrase, sets up no
forwards and leaves as soon as it's logged in. It takes up to half a minute, longer with jump hosts, and `Esc` stops it.
The server's log shows it as another login or failed login. Like the first try, it goes by the saved file.

Then you see what went wrong, what that means and what ssh said. With a jump host in between it says which one failed.
Below that is a list of things to try, the likeliest first:

- **A setting**, like `User` or `Private keys`, with what it's set to now. `Enter` goes there. `u` undoes what you
  changed from here, `s` saves it.
- **`Install your key`**, if the server turned down your key but takes a password. `Enter` [puts the key
  there](ssh-keys.md#logging-in-without-a-password).
- **An algorithm to allow**, for an old server that shares none with your ssh. `Enter` adds the one it needs, for this
  host only.
- **`Forget the old key`**, if the server's host key changed, see below.
- **Something outside of the config**, like your network or the server's admin. `Enter` shows the text in a box.

If the second try gets in, it says so. Then the problem was temporary, or the connection broke after the login. It also
notices when the login works but ssh quits right after, because of a shared connection whose folder is missing or whose
path is too long.

If your key has a passphrase and isn't in your agent, this can't tell whether the login would work. Only you can unlock
the key.

**A changed host key** can be harmless: the server was reinstalled, or its address belongs to another machine now. It
can also be someone in between who sees everything, your password too. The screen says which line of your known hosts
file has the old key, and shows the new fingerprint. Ask whoever runs the server, not over this connection, if that's
its fingerprint. If it isn't, or nobody knows, don't connect and keep the old key. Only if it is, use `Forget the old
key`: it lists the lines that go and asks. `ssh-keygen -R` removes them and keeps the old file as `known_hosts.old`, in
place of an earlier one. Undo doesn't cover this. More in [Troubleshooting](troubleshooting.md).

You also get here with `Enter` on `host key changed` in the [test results](#test-results).

To look up a message ssh gave you, see [Troubleshooting](troubleshooting.md).

## What ssh will really do

`v` shows what ssh ends up with for a host, unsaved changes included. It asks ssh itself, so it counts everything:
defaults, included files, `Match` blocks and, unless you use `-F`, the system-wide `/etc/ssh/ssh_config`.

<img src="screenshots/really.png" width="706" alt="What ssh ends up with for web1, and where each value comes from">

The first section is the way there: the command, address, user, port, every jump host, and the keys in the order ssh
tries them. Then comes what's different from ssh's defaults, and then everything else.

| Key | |
|---|---|
| `Enter` | Show the whole value |
| `/`, then `n` | Find a setting, next match |
| `l` | Go to the line a value comes from |
| `Tab` | Next section |
| `Esc` | Back |

- On `Defaults` or a wildcard like `*.example.com` it asks for a name to try. That works for any name, also one that
  isn't in the config.
- `from` names the line a value comes from. If a `Match` block could have set it, or one setting changes another,
  there's no `from`.
- `Keys in your agent` says `first, all of them`, or `first, but only the ones below` if `Only offer these keys` is on.
  It doesn't look at which keys the agent has, [the keys screen](ssh-keys.md#the-keys-screen) does.
- Nothing connects and nothing gets looked up. If `CanonicalizeHostname` is on, ssh asks DNS for the full name first
  when it connects, and may end up with other settings. The view says so under `Name lookup`.
- It needs a config ssh accepts, and permission to check it if there's a `Match exec`.
- `Not included` means that sshcfg had to leave out the system-wide file, because it has `Match exec` or an `Include`
  sshcfg can't follow.
