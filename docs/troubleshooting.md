# Troubleshooting

Search this page for the message you see, or for what's going wrong. Words in capitals, like `FILE`, `HOST` or `PORT`,
stand for yours.

- [sshcfg won't start](#sshcfg-wont-start)
- [ssh won't connect](#ssh-wont-connect)
- [Can't save or edit](#cant-save-or-edit)
- [Unsaved edits and cut-off saves](#unsaved-edits-and-cut-off-saves)
- [The screen and the keyboard](#the-screen-and-the-keyboard)
- [Damaged settings and history](#damaged-settings-and-history)
- [Reporting a bug](#reporting-a-bug)

## sshcfg won't start

### ssh rejects the config

```
sshcfg: ssh rejects /home/deploy/.ssh/config, fix it in an editor first:
  line 3: Bad configuration option: prot
```

There's a mistake in the config that keeps ssh from connecting to anything, so sshcfg doesn't open it either. It shows
the line and offers to open your editor there: `Open FILE in vi now? [Y/n]`. That's `$VISUAL`, `$EDITOR` or `vi`. When
you close the editor, sshcfg checks again.

- `Bad configuration option` is usually a typo. If the option is newer than your ssh, take the line out or update ssh.
- `FILE: Permission denied` is an included file you can't read. Fix its permissions, or take out the `Include`.
- `FILE: includes nested too deep` is mostly a file that includes itself.
- `Bad owner or permissions on FILE` is an included file, see [below](#bad-owner-or-permissions).
- To get back the version from before a save, copy a backup over the config. They're next to it, like
  `~/.ssh/.config.bak-20261224-133000`. Copy the broken config somewhere else first, it's the only one that has what
  you changed since.

`sshcfg --check` prints the same mistakes without opening anything, and `sshcfg --list` works on a broken config too.

### Bad owner or permissions

`ssh rejects FILE: Bad owner or permissions. Somebody else could have changed it, so look through it first.`

ssh doesn't use `~/.ssh/config` if it belongs to somebody else (root is fine) or if others can write to it. Look through
the file. If all of it is yours, close it:

```sh
chmod go-w ~/.ssh/config
```

If it belongs to another user, look through it just the same. Then root has to give it back:
`sudo chown "$USER" ~/.ssh/config`.

On network drives that give every file to one user, like NFS with `all_squash`, you can't fix the owner. ssh takes such
a config only with `-F`, and so does sshcfg: `sshcfg -F ~/.ssh/config`. That doesn't help with included files there.

`Bad owner or permissions on FILE` is about a file your config includes. ssh checks those with `-F` too, and then it
connects to nothing. sshcfg doesn't open the config either, and `--check` prints the same. Look through the file it
names and fix that one the same way. If you only see this when you connect, the file changed since sshcfg started, or
[nothing got checked](#not-checked-by-ssh).

### Match exec: Check it?

```
This config has Match exec, or an Include sshcfg can't follow.
Checking it with ssh runs any Match exec commands in it.
Check it? [y/N]
```

This isn't an error. ssh runs the commands behind `Match exec` whenever it reads the config, so sshcfg asks before it
has ssh check it. Say `y` if you know the commands. With `n` you can still edit and save, but [nothing gets
checked](#not-checked-by-ssh). More in [Saving and safety](saving.md).

### Other messages at the start

| Message | What it means | What to do |
|---|---|---|
| `needs a terminal` | Its input or output is a pipe, a file or a script | Run it right in a terminal. Over ssh use `ssh -t HOST sshcfg`. For scripts there's `--list` and `--check` |
| `can't use this terminal: it can't move the cursor (TERM=dumb)` | `TERM` names a terminal that only prints lines. Editors' shell windows do that | Use a real terminal window |
| `can't use this terminal: setupterm: could not find terminal` | This machine doesn't know the terminal in `TERM`. Common on servers you reach from a newer terminal | `TERM=xterm-256color sshcfg`, or install the terminal's terminfo there |
| `Terminal too small, needs 60x10` | The window has less than 60 columns or 10 rows | Make it bigger or the font smaller. Only `Ctrl-C` works until then |
| `ssh not found` | There's no `ssh` in your `PATH` | Install OpenSSH. The package is often called `openssh-client` or `openssh-clients` |
| `this Python's curses has no wide character support, try another Python 3` | The `python3` that comes first in your `PATH` was built without it | Put another one first, or run `/path/to/python3 /path/to/sshcfg` |
| `SyntaxError` or another Python error before anything shows | `python3` is older than 3.9 | See `python3 --version`, and install 3.9 or newer |
| `env: python3: No such file or directory` | No Python 3 in your `PATH` | Install it |
| `FILE: Permission denied` | You can't read the config or its folder | Fix the permissions, for `~/.ssh` that's `chmod 700 ~/.ssh` |
| `FILE: not a regular file` | The path is a folder, a pipe or a device | Give `-F` the config itself |
| `FILE: its name is too long for the working copy and the backups sshcfg makes of it` | sshcfg puts files next to the config whose names are longer than its own | Give the file a shorter name |
| `-F needs the name of a config` | `-F` got an empty text, mostly from a variable that isn't set | Check the variable |

If your shell can't find `sshcfg` itself, its folder isn't in your `PATH`. See [Getting started](getting-started.md).

### As root

As root sshcfg is stricter, since root can write anywhere a link leads:

| Message | What to do |
|---|---|
| `FILE is a symlink, and sshcfg doesn't follow those as root` | Open the file the link leads to: `sshcfg -F /path/to/the/real/file`. If a folder on the way is the link, use the path without it |
| `another user can change FOLDER, so sshcfg leaves it alone as root` | That folder belongs to another user, or others can write to it. Edit the file as the user it belongs to, or keep root's config in a folder that only root can change |
| `belongs to another user, so run sshcfg as them` | Run it as that user, `sudo -u deploy sshcfg` for example |

`sshcfg --list` still works on a link. The reasons are in [Saving and safety](saving.md).

## ssh won't connect

When ssh gives up, its message stays on screen, and below it `Press any key to go back, or w to find out why.` Press
`w`. sshcfg asks, connects once more in the background, and says what went wrong and what to try. `Enter` goes to the
setting. If a jump host is in between, it says which stop failed.

Below, the headings are what ssh says, or the main part of it. The settings are named as in sshcfg's form, with the name
for the config behind them. How `w` and testing with `t` work is in [Connecting](connecting.md).

If ssh connects from the command line but not from sshcfg, or the other way round, look for `-F`: with it ssh reads only
that file, without it `~/.ssh/config` and `/etc/ssh/ssh_config`. Unsaved changes in sshcfg don't count for connecting
either, only for testing. `v` on the host shows what ssh ends up with.

A test with `t` has shorter names for the same things:

| Test result | See |
|---|---|
| `key refused`, `key left out`, `keys are turned off`, `passwords are turned off`, `private key missing` | [Permission denied](#permission-denied) |
| `too many wrong keys` | [Too many authentication failures](#too-many-authentication-failures) |
| `host key changed` | [Remote host identification has changed](#remote-host-identification-has-changed) |
| `host key unknown`, `host key revoked` | [Host key verification failed](#host-key-verification-failed) |
| `name not found` | [Could not resolve hostname](#could-not-resolve-hostname) |
| `not reachable, connection refused` | [Connection refused](#connection-refused) |
| `timed out` | [Operation timed out](#operation-timed-out) |
| `not reachable, no way to get there` | [No route to host](#no-route-to-host) |
| `server hung up` | [Connection closed by remote host](#connection-closed-by-remote-host) |
| `no matching ...` | [No matching key exchange method found](#no-matching-key-exchange-method-found) |
| `can't share the connection`, `socket path too long` | [ssh quits right after logging in](#ssh-quits-right-after-logging-in) |
| `jump host ...`, `not reachable from HOST, ...` | [When a jump host is in between](#when-a-jump-host-is-in-between) |
| `needs a password`, `needs a passphrase`, `waits for your key` | Nothing is wrong. A test can't type or touch anything, so connect |

### Permission denied

`deploy@10.0.0.5: Permission denied (publickey,password).`

The server is there and didn't let you in. In the brackets is what it would have taken. sshcfg says `HOST doesn't let
USER in`, or something more exact:

| sshcfg says | What it means | In sshcfg | By hand |
|---|---|---|---|
| `HOST doesn't let USER in` | The user is wrong, or the server doesn't know the key | Check `User`, pick the right key under `Private keys`, or `y` in the host list to install yours | `User` and `IdentityFile`. Or `ssh-copy-id -i ~/.ssh/id_ed25519.pub HOST` |
| `No key is set, and ssh found none under its standard names or in your agent.` | ssh had nothing to offer | Pick one under `Private keys`, or `New key...` there | `IdentityFile ~/.ssh/id_work` |
| `The key for HOST needs its passphrase` | sshcfg can't type it for you. If you did, it was wrong | Connect again, or `K`, then `a` to put the key in your agent | `ssh-add ~/.ssh/id_work` |
| `The config names the wrong half of your key for HOST` | `Private keys` has the `.pub` file, and that one is for the server | Pick the one without `.pub` | `IdentityFile` without `.pub` |
| `ssh can't use the key HOST knows` | The server takes your `.pub`, but the private key next to it is missing, damaged or another one | Follow what it lists. `y` in the host list notices a wrong `.pub` too | `ssh-keygen -y -f KEY` prints the right public half |
| `Your key for HOST didn't sign` | Your agent or security key refused, often because nobody approved in time | Try again and look for a window or a blinking key | `ssh-add -l`, then add the key again |
| `Keys are turned off for HOST` | The config says not to use keys | `Enter` goes to the setting | Take out `PubkeyAuthentication no`, or add `publickey` to `PreferredAuthentications` |
| `The server takes a password too, but the config tells ssh not to use one.` | Something like `PasswordAuthentication no` or `BatchMode yes` | `Enter` goes to the setting | Take that line out |
| `HOST wants more than your key` | The key was fine, and the server wants a password, a code or another key on top | Connect and type what it asks for | |
| `HOST lets nobody in` | The server offers no way to log in at all | | Whoever runs it has to change that |

- **The user:** if none is set, ssh takes your name on this machine. Cloud machines often want `ubuntu`, `ec2-user`,
  `admin` or `root`. GitHub, GitLab and the like want `git`.
- **`ssh doesn't use FILE. That RSA key is too short.`** ssh never takes less than 1024 bits, and `RequiredRSASize` can
  ask for more. Better make a new key, `n` under `K`.
- **`ssh left out an RSA key, because it and this server agree on no signature for it.`** The server is too old for the
  signatures ssh uses now. `Enter` on `Key signatures` allows the old one, for this host only. By hand:
  `PubkeyAcceptedAlgorithms +ssh-rsa`, or `PubkeyAcceptedKeyTypes` before OpenSSH 8.5.
- **`ssh left out an RSA key, because this server takes none of those.`** It needs another kind, like Ed25519.

### Permissions 0644 for a key are too open

```
Permissions 0644 for '/home/deploy/.ssh/id_work' are too open.
```

sshcfg says `Your key file is open to others`. ssh doesn't use a private key that other users on this machine have
access to. In sshcfg press `K`, go to the key and press `f`. By hand: `chmod 600 ~/.ssh/id_work`.

### Too many authentication failures

sshcfg says `Too many wrong keys for HOST`. ssh offers every key your agent has, and the server hangs up after a few.
Pick the right one under `Private keys` and turn on `Only offer these keys`. By hand:

```
Host web1
  IdentityFile ~/.ssh/id_work
  IdentitiesOnly yes
```

### Remote host identification has changed

```
@    WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED!     @
```

sshcfg says `HOST shows a different key than before`, and a test says `host key changed`. Every server has a key of its
own, and ssh remembers it from the first time. Now it got another one.

**Harmless, if you know why:** the server was reinstalled or replaced, you rebuilt a virtual machine or container, or
its address went to another machine, as cloud addresses do.

**Not harmless, if nobody knows why.** Somebody may sit between you and the server and pose as it. They'd see
everything, your password too. It's more likely on a network you don't trust, but you can't tell from the message. Don't
log in, and don't remove the old key to make the message go away.

1. Ask whoever runs the server if its key changed. Not over this connection.
2. Compare the fingerprint, `SHA256:` and some letters. `w` shows the one the server has now, and so does ssh's message.
   On the server, through the hosting provider's console for example, this prints the real one:

   ```sh
   ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
   ```

   There's one file for each type of key. Take the type that ssh names.
3. Only if they're the same, forget the old key. In sshcfg press `w`, then `Enter` on `Forget the old key`. It lists the
   lines that go and asks. By hand, with the address or name ssh connects to, not the alias:

   ```sh
   ssh-keygen -R 10.0.0.5
   ```

   If the port isn't 22, it's `ssh-keygen -R '[10.0.0.5]:2222'` instead. If ssh names another file than
   `~/.ssh/known_hosts` behind `Offending`, add `-f` and that file.

4. Connect. ssh shows the new key and asks. Compare it once more before you type `yes`.

If `Unknown host keys` is `accept-new`, `no` or `off`, ssh takes the next key it sees without asking, so step 2 is the
only check you get. sshcfg says so before it removes anything.

The file from before stays as `known_hosts.old`, next to `known_hosts`, until the next time you remove a key. `u` in
sshcfg doesn't bring the old key back. Copy its line from that file, not the whole file, or you lose what ssh added
since. If sshcfg says `Forgotten there, but FILE has a key for HOST too`, there's another known hosts file with a key.
Connect, and if ssh still complains, `w` leads to that one next.

Setting `StrictHostKeyChecking no` isn't a fix. It turns off the check for good.

### Host key verification failed

Without the big warning above, sshcfg says `HOST isn't a known host yet`. ssh doesn't have this server's key, and either
you didn't type `yes` or it wasn't allowed to ask.

- Compare the fingerprint with what the server's admin or the hosting page says. If it's the same, connect again and
  type `yes`.
- If ssh refuses without asking, `Unknown host keys` is `yes`, or the config has `BatchMode yes`. Set the first to `ask`
  or take the second out. By hand: `StrictHostKeyChecking ask`.
- `Certificate invalid: expired`: the server's certificate doesn't count anymore. Its admin has to renew it.
- `Certificate invalid: name is not a listed principal`: the certificate is for another name. Check `Address`, and ask
  the admin before you type `yes`. You may not be talking to the server you meant.

Two more about host keys:

| sshcfg says | What to do |
|---|---|
| `HOST shows a key that was revoked` | Don't connect. Somebody listed this key as one never to trust again, usually because it was stolen. The server needs a new one, ask its admin |
| `ssh can't read the list of revoked keys` | `RevokedHostKeys` names a file that's gone or unreadable, and then ssh trusts no server. Put it back or take the option out |

### Could not resolve hostname

`ssh: Could not resolve hostname web1: nodename nor servname provided, or not known`

The end is worded differently on other systems, like `Name or service not known`. sshcfg says one of two things:

- `HOST has no address`: the host has no address set, so ssh looked for a machine that's really called that. Fill in
  `Address`, by hand `HostName 10.0.0.5`.
- `Can't find ADDRESS`: the name is misspelled or gone, or only known on another network. Check `Address`, and whether
  you're online and on the VPN.

If it's an alias you just added, save first. ssh only sees the file.

### Connection refused

`ssh: connect to host 10.0.0.5 port 22: Connection refused`

sshcfg says `HOST refuses connections on port PORT`. The machine answered, but no ssh server listens there. Usually the
port is wrong, or the server just started and needs a minute. Check `Port` and `Address`, by hand `Port` and `HostName`.
If both are right, somebody with another way in has to start the ssh service.

### Operation timed out

`ssh: connect to host 10.0.0.5 port 22: Operation timed out`, or `Connection timed out`

sshcfg says `No answer from HOST`. The machine is off, the address is wrong, or a firewall drops the connection.

- Are you on the right network, or on the VPN if it needs one? Does another host work?
- Check `Address` and `Port`.
- Some servers can only be reached through another one. Set `Jump through`, by hand `ProxyJump bastion`.
- For a cloud machine, look at its firewall rules or security group. Your own address may have changed.
- `Connect timeout` may be too short for a slow connection.

### No route to host

`No route to host` or `Network is unreachable`

sshcfg says `No way to get to HOST`. ssh never got to talk to the server, that's the network. Check that you're online
and on the VPN. For a server in a private network set `Jump through` to one that's in there too.

### Connection closed by remote host

```
kex_exchange_identification: Connection closed by remote host
Connection closed by 10.0.0.5 port 22
```

sshcfg says `HOST hung up before the login`. The server answered and closed the connection right away. Servers do that
to addresses they've blocked, for example after many failed logins, and when they're overloaded. Wait a bit: blocks
usually end by themselves within the hour, and trying again makes them longer.

### No matching key exchange method found

```
Unable to negotiate with 10.0.0.5 port 22: no matching key exchange method found. Their offer: diffie-hellman-group14-sha1
```

It can also say `host key type`, `cipher` or `MAC`. ssh and the server have nothing in common there.

- `HOST only speaks older ssh`: the server is old. `Enter` adds the algorithm it needs, on top of what ssh allows, for
  this host only. It's weaker, so the real fix is a newer ssh server there. By hand it goes under that host with a `+`:

  | ssh says | Option |
  |---|---|
  | `key exchange method` | `KexAlgorithms +diffie-hellman-group14-sha1` |
  | `host key type` | `HostKeyAlgorithms +ssh-rsa` |
  | `cipher` | `Ciphers +aes128-cbc` |
  | `MAC` | `MACs +hmac-sha1` |

  Take one from `Their offer`, these are only examples.
- `HOST has nothing the config allows`: your config limits what ssh may use. `Enter` adds what's missing. By hand,
  change that list or take it out.
- `Your ssh can't do any of these anymore.`: the server is too old for this ssh. It needs an update.

### ssh quits right after logging in

The messages look like one of these:

```
ControlPath too long
unix_listener: path "..." too long for Unix domain socket
unix_listener: cannot bind to path ...: No such file or directory
```

sshcfg says `HOST lets you in, but the connection can't be shared` or `The shared socket path for HOST is too long`. The
login works, but ssh can't put the socket for shared connections where the config says. With `ControlPath too long` it
quits before it even connects.

- If the folder is missing, make it: `mkdir -m 700 ~/.ssh/sockets`, with the name it says.
- If the path is too long, set `Shared socket path` to `~/.ssh/cm-%C`. That's short, whatever the host is called. By
  hand: `ControlPath ~/.ssh/cm-%C`.
- Or turn off `Share connections`, by hand `ControlMaster no`. That doesn't help with `ControlPath too long`, there the
  path itself has to go or get shorter.

### When a jump host is in between

`Connection closed by UNKNOWN port 65535` at the end only says that the way there failed. The reason is further up, or
under `w`. It starts with `This is a jump host on the way to HOST` if that one failed, and then the fix belongs to the
jump host.

| sshcfg says | What it means | What to do |
|---|---|---|
| `ssh got into VIA, but couldn't get from there to HOST.` | The address has to work on the jump host, not here | Use the address the jump host knows, often a private one |
| `VIA doesn't pass connections on` | You can log in there, but it's not set up as a way to get further. ssh says `administratively prohibited` | Pick another jump host, or its admin allows it with `AllowTcpForwarding` |
| `HOST is reached through NAME, which itself leads back here. This can't connect.` | The hosts jump in a circle, often because `Jump through` is set in the defaults and counts for the jump host too | Set `Jump through` to none on one of them, by hand `ProxyJump none`. If it has a `Proxy command`, unset that |

The jump host logs in with its own user and key, not with those of the host behind it.

### Other reasons ssh doesn't connect

| sshcfg says | What it means | What to do |
|---|---|---|
| `That's no ssh server on port PORT` | Something else answers there, a web server for example | Check `Port` and `Address` |
| `Something answers on port PORT, but not like ssh` | It takes the connection and stays silent. ssh says `Connection timed out during banner exchange` | Check `Port`. If it's right, the server's ssh is stuck or overloaded |
| `HOST stopped answering` | The connection was made, then nothing came | Look for a window that asks to use a key, or a blinking security key |
| `Not allowed to connect to ADDRESS` | Something on this machine stopped it, mostly a firewall. ssh says `Permission denied` or `Operation not permitted` behind the port | Allow ssh in your firewall or security program |
| `The proxy command for HOST doesn't work` | The program in `Proxy command` is missing, or ended before a server answered | Install it or fix the command. Run it in a terminal: an ssh server greets you with `SSH-2.0` |
| `The proxy command for HOST doesn't lead to an ssh server` | It runs, but what comes out isn't what an ssh server says | The same test. It may print text of its own |
| `This machine has no address ADDRESS now` | `Bind address` names an address this machine doesn't have, maybe because the VPN is off | Turn the VPN on, or unset `Bind address`. With `network interface` it's `BindInterface` |
| `The config uses a variable that isn't set` | There's a `${NAME}` in the config, and your shell doesn't have it. ssh says `env var ${NAME} has no value` | Set and export it before you start sshcfg, or write out the path |
| `ssh gives up on a %x in the config` | ssh fills something in for a `%` and doesn't know that one. It says `unknown key %x` | For a `%` that's part of a name write `%%`. Often it's in the name of a key: pick the key again |
| `ssh rejects the saved config` | A mistake in the file keeps ssh from connecting to anything | `p` in the host list shows it |
| `ssh refuses to connect to a name with CHARACTER in it.` | ssh doesn't take every alias, and newer ones take less | Press `e` and change `Alias` |
| `HOST: can't connect because it isn't a single host.` | The highlighted row is a wildcard or shared settings | Pick a host |
| `HOST lets you in now` | The second try worked, so it was temporary or it broke after the login | Connect again. If the session ends right away, look at `Remote command` and `Require forwards` |
| `Can't tell what's wrong with HOST` | ssh gave a reason sshcfg doesn't know | Search for ssh's message, it's below that |

### The connection drops after a while

If a quiet session freezes or ends with `Broken pipe`, something on the way drops idle connections. Set `Keepalive
interval` to 60 or so, by hand `ServerAliveInterval 60`.

### ssh can't use a key file

`K` in the host list shows your keys, and the bottom of the screen says what's wrong with the highlighted one:

| It says | What to do |
|---|---|
| `It has Windows line ends, which ssh can't read in a key.` | Get the file again without them, or run the command it shows |
| `It got cut off. The line that ends it is missing.` | Copy the whole file again, from `-----BEGIN` to `-----END` and with the last line break |
| `It's all on one line, and ssh needs the line breaks it had.` | Copy the file itself, not its text through a field that drops line breaks |
| `The line break at the end is missing, and without that ssh can't read it.` | Run the command it shows |
| `It's in PuTTY's own format, which ssh can't read.` | Export it as an OpenSSH key in PuTTYgen |
| `It belongs to another user, so ssh skips it.` | Use a key of your own |
| `No ssh-agent is running here.` | Not needed to log in, only to type passphrases once. Quit, run `eval "$(ssh-agent)"` and start sshcfg from that window |

More about keys and the agent is in [SSH keys](ssh-keys.md).

## Can't save or edit

Your file doesn't change until a save goes through, so after any of these it's still what it was. The exceptions are
under [A save got cut off](#a-save-of-several-files-got-cut-off).

### ssh doesn't accept this

You changed something that ssh rejects. `r` takes it back. With `a` it stays, so you can fix it with the next edit, but
you can't save like this. The top of the screen then says `1 error, can't save`, and the setting `ssh rejects this`.

If you try, `s` says `Can't save: ssh rejects ...` with the reason. `p` in the host list shows what and where, `Enter`
there goes to it, and `u` undoes.

### Not checked by ssh

It's at the top of the screen, or in front of the reason. ssh didn't get to look for mistakes in the config. You can
still save, but then look closely at what `s` shows.

| Reason | What to do |
|---|---|
| `checking is off for this session` | You said no to checking a config with `Match exec`. Restart sshcfg to be asked again |
| `the config now has Match exec, or an Include sshcfg can't follow. Restart sshcfg to choose whether to check it.` | It got a new command since you started. Restart, and look at it before you say yes |
| `can't follow an Include: FILE: ...` | An included file can't be read. Fix that file |
| `ssh not found` or `can't run ssh: ...` | Install ssh, or fix your `PATH` |
| `ssh took too long to check the config` | Often a slow `Match exec` command or a network drive that hangs |

### This file is read-only here

`FILE is read-only here: REASON.`

It's about an included file. Its hosts that are in the list still connect, but you can't change them here.

| Reason | What to do |
|---|---|
| `you can't write there` | You can't write to the file or its folder. sshcfg needs both, since it swaps the file in whole |
| `it belongs to another user` | Edit it as that user |
| `ssh only reads it for some hosts` | The `Include` is under a `Host` or `Match`. Edit the file by hand, or move the `Include` to the top of the config. What's in the file then counts for every host it matches, and before the rest of the config |
| `a Match block includes it` | The same |
| `ssh would read sshcfg's own files there, through Include PATTERN` | The pattern matches names that start with a dot, like `conf.d/.*`. Change it so it doesn't, to `conf.d/*` for example |
| `FILE is a symlink, and sshcfg doesn't follow those as root` | See [As root](#as-root) |

`Match` blocks are always read-only in sshcfg. Change them in a text editor.

### Its first lines say another program writes this file

`Edit FILE?` `Its first lines say another program writes this file. That may undo your changes.`

Better make the change where that program gets the file from. Or put your own settings for the host in the config
itself, above the `Include`: ssh takes the first value it finds.

### Somebody else is editing

`Another sshcfg of yours is editing the config on MACHINE. You can look around and connect, but not change it until
that's done.`

With somebody else it starts with their name. Only one sshcfg at a time gets to change a file. Save, undo everything or
quit in the other window, and it's free again.

If that one crashed or its machine is asleep, it takes about two minutes. Then your next edit asks `Take over editing
the config?`, and `t` takes over. On the same machine a crashed one doesn't count, and you can go on right away. You
don't need to delete `.config.sshcfg.lock` by hand.

`WHO took over editing FILE while this sshcfg was asleep.` is the other side of that. Your edits are still there, and
you can save them once the other one is done. How this works is in [Saving and safety](saving.md).

### Changed on disk

`The config changed on disk`

Something else edited the file since you opened it: another sshcfg, a text editor, a program that writes your dotfiles.
Nothing is lost yet.

| It says | What to do |
|---|---|
| `You have no unsaved edits, so nothing gets lost if you load it.` | `l` loads the new version |
| `Your unsaved edits are to other hosts, so you can have both.` | `k` keeps both. Look at it with `s` before you save |
| `Can't be combined with your unsaved edits: ...` | You both changed the same host, or ssh rejects the result. Carry on, and `s` asks before it overwrites. The backup then keeps the other version |
| `FILE changed on disk since you opened it. Go back to the list to see how.` | You're in a form. Press `Esc` until you're in the host list |
| `FILE changed on disk, so that key did nothing.` | The host you pressed it for isn't there anymore. Look at the list and press it again |
| `The config is gone`, or `Something deleted the config. s in the list creates it again.` | What you have is still in sshcfg. `s` writes the file again |
| `The config changed on disk while you were looking. Nothing got saved.` | Press `s` again |
| `This is still the old version. s shows the change again.` | You said not now. Press `s` in the host list when you're ready |

### Other messages about saving and editing

| Message | What it means | What to do |
|---|---|---|
| `Can't write the working copy, nothing changed: REASON` | sshcfg keeps your edits in a copy next to the config, and couldn't write that. Mostly the disk is full | Make room and try again |
| `Can't save: REASON. The file is unchanged.` | The system didn't let it write the new file or the backup | With `No space left on device` make room, with `Permission denied` look at the permissions of the folder |
| `The config is write-protected. Saving replaces it anyway, and it stays write-protected.` | A warning, not an error | `y` saves. If something else manages the file, make the change there |
| `Can't save: two links lead to FILE now, and there are edits for both.` | Two paths lead to the same file since you started | Undo the edits through one of them first |
| `Can't read FILE, so its hosts are missing here until that works.` | An included file can't be read right now. The top of the screen says `can't read FILE` | Fix its permissions, or wait for the drive to come back |
| `It can't go there without mixing up the comments around it.` | A move would tear a comment from the host it's about | Pick another place, or put a blank line around the comment in a text editor |
| `Nothing to undo here, go back first.` | In a form `u` only goes back to when you opened it | `Esc`, then `u` in the host list |
| `That didn't work, nothing changed: ...` | A bug in sshcfg. The edit was taken back | Please [report it](#reporting-a-bug) |

## Unsaved edits and cut-off saves

### Unsaved edits from an earlier time

`Unsaved edits from 2026-12-24 13:30` `sshcfg ended before these edits were saved.`

The window closed, the connection broke or the machine crashed while you had unsaved edits. sshcfg kept them.

- `v` shows them.
- `c` continues: they're back as unsaved edits, `s` saves them and `u` takes them out.
- `t` throws them away for good, after asking.
- `n` leaves them, and sshcfg asks again next time.

`sshcfg: kept your unsaved edits, open the config again to pick them up` in the terminal means the same.

If the config has changed since, it says so. `Continuing undoes that` is about the change it names: somebody changed the
same host. Look with `v` first.

`There are more in FILE, which sshcfg can't get at from here.` means that the session had edits in several files, and
one of those can't be opened or edited now. A host that was moving between them could get lost. Press `n`, fix that file
and start again.

### May hold unsaved edits, but sshcfg can't open it

`FILE may hold unsaved edits, but sshcfg can't open it: REASON.`

There's a copy left from a session that died, and sshcfg can't make sure it's still yours alone. Somebody else could
have put something in, so sshcfg doesn't touch it. Your config is fine, and you can go on working.

The copy is a whole config with the edits in it. Look at what's different, with the name from the message:

```sh
diff ~/.ssh/config ~/.ssh/.config.sshcfg-ab12cd34
```

| Reason | What to do if you want the edits |
|---|---|
| `other users have access to it` | If everything in the diff is yours, run `chmod 600` on the copy and start sshcfg again. It then asks about the edits as usual |
| `it belongs to USER` | Another user edited this config with sshcfg. They get asked about these edits when they open it, so leave it to them. If the edits are yours all the same, copy what you need from the diff. It may take `sudo` to read that file |
| `Permission denied` | The copy is yours, but you can't read or write it. `chmod 600` on it, then start again |
| `it has a second name, a hard link` | sshcfg never makes those. Copy what you need by hand |
| Anything else | That's the system's reason, a drive that has gone away for example |

If they're yours and you don't need them, delete the copy, and the one called `.config.sshcfg.base-` with the same
letters at the end. The message only names one file. If there are more, the next one shows up after that.

### May hold unsaved edits, or another sshcfg is using it

`FILE may hold unsaved edits, or another sshcfg is using it. Can't tell here.`

It's about an included file that you can't edit from here, so sshcfg can't look at what's left next to it. If no other
sshcfg is open, find out [why it's read-only](#this-file-is-read-only-here) and fix that, then start again. As the user
the file belongs to, `sshcfg -F FILE` works too.

`Another sshcfg has unsaved edits to this config. If one saves, the other offers to load that.` is only a note. You have
two windows open.

### A save of several files got cut off

```
The last save got cut off, so only some of these files are new:

  ~/.ssh/config: saved
  ~/.ssh/work: not saved yet

Finish the save, or take it back? [f/t]
```

sshcfg died in the middle of saving several files. Each file is whole, but they may not fit together. `f` saves the
rest, `t` puts back what was there before. A file with `changed since, stays as it is` was edited after that, and
neither touches it. If you're not sure, look at the files in another window first. The question waits.

| Message | What to do |
|---|---|
| `a save of several files got cut off, and sshcfg can't read FILE: REASON` | One of the files can't be read right now. Fix that, then restart sshcfg to get the question |
| `a save of several files got cut off, and what it left behind can't be used: it's damaged` | Look at your config and the files it includes, a host may be missing or in two of them. The backups next to each file have the versions from before. If they're right, delete the file it names, `~/.local/state/sshcfg/save-....journal`. Until then sshcfg can only save one file at a time |
| The same with `it isn't private to you` | Others have access to that file, so it could have been changed. Do the same |
| The same with `a newer sshcfg wrote it` | Open the config with that version, or do the same |
| `that didn't work: REASON. You can try again` | Nothing got lost. Fix the reason and restart |
| `Can't save: an earlier save isn't finished. Restart sshcfg to sort it out.` | Restart it and answer the question. If it doesn't come and your files look right, delete the file it names |
| `Can't save: only some files got saved, and putting them back failed: REASON` | Fix the reason, a full disk for example, and restart sshcfg |
| `If the computer dies halfway through this save, ssh may reject the config or miss a host until you start sshcfg again.` | A warning before a save. Nothing is wrong, go ahead |

## The screen and the keyboard

### Nothing happens when I press a key

- `The keys are small letters, except K in the host list. Is Caps Lock on?` Keys are case-sensitive: `k` moves up, `K` shows your keys.
  Turn Caps Lock off, or type exactly what the screen shows.
- `Terminal too small, needs 60x10`: only `Ctrl-C` works until the window is bigger.
- You're typing a filter. Letters go into it then. `Tab` keeps the filter and gives you the keys back, `Esc` clears it.
- Another box is open. The bottom of the screen says which keys work now, and `Esc` goes back.
- `This is a Match block, and sshcfg doesn't change those.` or `This file is read-only here.`: see [This file is
  read-only here](#this-file-is-read-only-here).
- The terminal announced a paste and never finished it. sshcfg waits up to 30 seconds for the rest and then says `The
  paste never finished, so it was ignored.` `Ctrl-C` ends the wait.

All keys are in [Keyboard and mouse](keyboard.md).

### Can't select text with the mouse

While the mouse is on, the terminal hands clicks to sshcfg. Hold a key while you drag:

| Terminal | Hold |
|---|---|
| iTerm2 | `Option` |
| Terminal (macOS) | `fn`, or turn off *View > Allow Mouse Reporting* |
| Nearly all others | `Shift` |

To turn the mouse off, press `,` in the host list and `Enter` on `Mouse`. `sshcfg --no-mouse` does it for one session.

### Pasting

| What happens | Why, and what to do |
|---|---|
| A paste does nothing | Pasted text only goes into a text field. Press `a`, or `Enter` on a setting, then paste |
| Only the first line arrives | No field takes more than one line. A command split with `\` at the end of its lines counts as one |
| Pasted text runs as keys | The terminal doesn't mark pastes (bracketed paste). Most do, so check its settings. Until then only paste into a field, and look at `h` for what changed. `u` undoes it |
| `c` under `w` copied nothing | sshcfg sends the command to the terminal's clipboard and can't tell if that worked. Some terminals ignore it or have to be told to allow it. Select the command by hand |
| `This terminal has no clipboard. Select the command above to copy it.` | The Linux console, for example. There's nothing to turn on |

### tmux

| What happens | What to put in `~/.tmux.conf` |
|---|---|
| Clicks and the wheel do nothing in sshcfg | `set -g mouse on` |
| `c` under `w` doesn't reach the clipboard | `set -g set-clipboard on` |

### Garbled screen and colors

| What happens | What to do |
|---|---|
| The screen is garbled, or has bits of another program's output | `Ctrl-L` draws it again |
| Lines are made of `-`, `\|` and `+`, or letters like ü show wrong | Your locale isn't UTF-8. Try `LC_ALL=C.UTF-8 sshcfg`, or `LC_ALL=en_US.UTF-8 sshcfg` on macOS |
| Yellow is hard to read on a light background | sshcfg turns it magenta if the terminal says that it's light in `COLORFGBG`. Many don't, so try `COLORFGBG='0;15' sshcfg` |
| You don't want colors | `NO_COLOR=1 sshcfg` |
| The colors don't fit | They're your terminal's own cyan, yellow, green and red. Change them in its theme |

## Damaged settings and history

`~/.config/sshcfg/settings.json is damaged, so sshcfg goes on without it.`

It's about sshcfg's own files, never your ssh config. `settings.json` has what you set under `,`, and
`~/.local/state/sshcfg/state.json` has which hosts you used. Without the first you get the defaults, without the second
it starts counting again.

| Instead of `is damaged` | What to do |
|---|---|
| `is damaged` | If you edited it by hand, fix the JSON. Or leave it: as soon as sshcfg has something new to write, it starts a new file and keeps the old one as `settings.json.broken` or `state.json.broken` |
| `is far too big` | That's not sshcfg's data anymore. The same as above |
| `can't be read: REASON` | Fix its permissions, `chmod 600` on the file if it's yours. sshcfg doesn't write over a file it can't read |
| `isn't a file` | There's a folder or something else by that name. Move it away |
| `isn't used: ...` | You're root, and there's a link or somebody else's folder on the way. See [As root](#as-root) |

`It doesn't keep track of which hosts you use until you turn that on under a comma.` You may have turned the history
off, and sshcfg can't tell anymore. To turn it on press `,`, then `Enter` on `Remember recent hosts`.

`But only until you quit. Can't write FILE: REASON` means your change counts now, but not next time. Fix the permissions
of that file or its folder.

A value in `settings.json` that makes no sense counts as the default, without a message. Only for `history` it counts
as `false`. All files and what's in them are under [Command line](command-line.md).

## Reporting a bug

Report it at <https://github.com/jpapenfuss/sshcfg/issues>, with:

- what you pressed, what you expected and what happened
- the exact message
- the output of `sshcfg --version` and `ssh -V`
- your system, the terminal, and tmux or screen if you use one: `echo $TERM`
- if it stopped with a Python error, all of that, and `python3 --version`
- the smallest config that shows it. Try it with a made-up one: `sshcfg -F test.conf`

Issues are public. Take out private hostnames, addresses, user names and key names first, also in screenshots and in
what `ssh -v` prints. Use `web1` and `10.0.0.5` instead. Never post a private key.
