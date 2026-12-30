# SSH keys

See which keys you have and who uses them, make new ones, and get them onto servers so you can log in without a
password.

- [Private and public keys](#private-and-public-keys)
- [The keys screen](#the-keys-screen)
- [What the statuses mean](#what-the-statuses-mean)
- [Using a key for a host](#using-a-key-for-a-host)
- [The ssh-agent](#the-ssh-agent)
- [Fixing permissions](#fixing-permissions)
- [Making a key](#making-a-key)
- [Logging in without a password](#logging-in-without-a-password)
- [Replacing an old key](#replacing-an-old-key)
- [What sshcfg reads of a private key](#what-sshcfg-reads-of-a-private-key)

## Private and public keys

A key is two files that belong together. The private one, like `id_web1`, stays on your machine. Whoever has it can log
in as you, so never send it to anyone. The public one, `id_web1.pub`, goes on every server you want to log in to. It's
not a secret.

When you connect, the server checks that you have the private half of a public key it knows. The private key itself
never leaves your machine.

A private key can have a passphrase, which makes the file useless to somebody who copies it. An ssh-agent remembers the
unlocked key, so you don't type the passphrase for every login.

## The keys screen

Press `K` in the host list. It shows the private keys in `~/.ssh`, whatever their names are, plus every other key file
the config names:

<img src="screenshots/keys.png" width="706" alt="The keys screen: type, whether the agent has it, and who uses it">

- `Type` is the kind of key and its size.
- `Agent` says `yes` if your ssh-agent has it.
- `Used by` names the hosts. `2 through Defaults` means that two get it from your defaults. Wildcards, shared settings
  and included files count too. `1 host without a key` means the host has no key set, and ssh tries this one because it
  has a standard name: `id_rsa`, `id_ecdsa`, `id_ecdsa_sk`, `id_ed25519` or `id_ed25519_sk`.

Keys nobody uses are under `Not used by any host`. That's only about this config, something else like git may still need
them. Files the config names that don't exist are under `Missing`.

The bottom of the screen has the highlighted key's fingerprint, its comment, whether it has a passphrase, whether it's
in the agent, and who uses it.

| Key | |
|---|---|
| `Enter`, `Space` | List the hosts that use it. Pick one to go there, or `Mark all ... in the host list...` and press `e` there to change them together |
| `h` | Use it for the marked hosts, or for one you pick |
| `a` | Add it to your ssh-agent, or take it out again |
| `f` | Fix the permissions |
| `y` | Install it on a server |
| `n` | Make a new one |
| `u`, `Ctrl-Z`, `Ctrl-R` | Undo and redo what you changed in the config since you opened this screen |
| `s` | Save |
| `Esc` | Back to the list |

If only one host uses the key, `Enter` goes straight to it.

sshcfg never deletes, moves or renames key files.

## What the statuses mean

A word behind a key says that something is off. The bottom of the screen says more.

| Status | What it means | What to do |
|---|---|---|
| `not found` | The file isn't there, so ssh skips it | Pick another key for those hosts, or put the file back |
| `open to others` | Other users on this machine have access to it, so ssh refuses to use it | `f` [fixes it](#fixing-permissions) |
| `can't be read` | You aren't allowed to read it, it belongs to another user, or you can't get into its folder | If it's your own file and you can get into the folder, `f` fixes it |
| `damaged` | Copying broke it: it's all on one line, got cut off, has Windows line ends, a space behind the last line, or no line break at the end | Get it again from where you have it. For the line ends and the missing line break the screen has a command that repairs it |
| `not a key` | It doesn't look like a private key, or it's in PuTTY's format | PuTTYgen can export it as an OpenSSH key |
| `a folder` | The config names a folder | Name the key file itself |
| `only the .pub` | The private half isn't here. ssh can only use this while your agent holds the private one | Fine if an agent or password manager holds your keys |
| `no folder` | The path isn't complete, so ssh looks in whatever folder you start it from | Write the whole path |
| `can't work` | The path has a variable that ssh can't fill in, or starts with `~name` for a user this machine doesn't have. ssh doesn't connect at all then | Set the variable, or write the path out |
| `can't tell` | The name depends on the host, so only ssh knows which file it is | Nothing |

Two more things only show at the bottom:

- **The `.pub` belongs to another key.** ssh goes by the `.pub`, so without the agent logins with that key fail. Delete
  the `.pub`, or make the right one with `ssh-keygen -y`.
- **There's no `.pub` and the fingerprint isn't known.** That's only so for keys in one of the older formats. Newer ones
  have the public half inside. If your agent has the key, the fingerprint can come from there.

## Using a key for a host

On the keys screen, highlight a key and press `h`. It goes to the hosts you marked in the list, or to one you pick now.
If they have other keys, sshcfg asks whether to add this one or replace those. Hosts that have it already are left
alone. If the hosts are in different files, do one file at a time.

In a host's form, press `Enter` on `Private keys`. `Enter` uses the highlighted key, `Space` ticks several. Type to find
one by name. `Enter a path...` is for keys outside of `~/.ssh`, `New key...` [makes one](#making-a-key).

If the host had no key before, sshcfg asks whether to offer only this one. That's the setting `Only offer these keys`.
Without it ssh also tries the others in your agent, and a server hangs up after too many wrong ones. Keys the host gets
from your defaults or a wildcard are still offered, they add up.

All of this is a normal edit: `u` undoes it, `s` saves it. The server has to [know the public
half](#logging-in-without-a-password) too.

## The ssh-agent

An ssh-agent is a program that holds your unlocked keys. The line at the top says how many yours has, and how many of
those aren't in the list, for example because a password manager holds them.

`a` adds the highlighted key. `ssh-add` asks for the passphrase itself in the plain terminal, sshcfg doesn't see it. `a`
again takes the key out, along with any certificates for it. The file stays where it is.

sshcfg can't always take a key out again. If it has no `.pub` and is in an older format, there may be no telling which
one in the agent it is. The screen says so.

**Which agent.** It's the one your defaults name under `Agent socket`, otherwise the one from `$SSH_AUTH_SOCK`. An
`Agent socket` set on a single host doesn't count here. Neither does one in your defaults that depends on the host, like
`~/.agents/%h.sock`: the screen then shows no agent. If `Agent socket` is `none` in your defaults, ssh doesn't use one.

**No agent running?** Quit, run `eval "$(ssh-agent)"` and open sshcfg again from that window. If your defaults name a
socket, start the program it belongs to instead.

To have ssh add a key by itself after its first use, turn on `Add keys to agent` in the [form](settings.md). On a Mac,
`Use macOS keychain` remembers the passphrase.

## Fixing permissions

ssh refuses a private key that other users can get at. Those say `open to others`. Press `f`, then `y`: only you can
read the file afterwards, the same as `chmod 600`. sshcfg says what the permissions were before. `u` doesn't undo this.

It also works for a key of your own that you can't read yourself.

## Making a key

Press `n` on the keys screen, or `Enter` on `Private keys` in a host's form and pick `New key...`. It asks for three
things:

1. **A file name.** In a form it suggests one from the host, like `id_web1`, and never takes a name that's in use. The
   key goes in `~/.ssh` unless you type another folder, which has to exist.
2. **The type.** See below.
3. **A comment**, so you can tell later whose key it is. It starts out as `you@machine`. Anyone who sees the public key
   can read it.

Then `ssh-keygen` takes over the terminal and asks for a passphrase itself, sshcfg never sees it. `Ctrl-C` cancels.

| Type | When to pick it |
|---|---|
| `Ed25519` | Nearly always. Small, fast and safe, and any server from the last ten years takes it |
| `RSA 4096` | For old servers and devices that refuse Ed25519. Safe too, just bigger and slower. Takes a few seconds to make |
| `ECDSA` | Only if a server or your company's rules ask for it |
| `Ed25519 on a hardware key` | You have a security key like a YubiKey. It has to be plugged in and touched for every login, and the file is useless without it. The server needs OpenSSH 8.2 or newer |
| `ECDSA on a hardware key` | The same for older security keys that can't do Ed25519 |

The last three are only listed if your `ssh-keygen` can make them. The one that comes with macOS knows the hardware
types but can't talk to the hardware by itself, so there they're missing unless `$SSH_SK_PROVIDER` names a library that
can. With a hardware key, plug it in and touch it when it blinks.

From a form, the new key is added to the ones the host has. `u` takes it out of the config again, but the key files
stay. If you marked several hosts, they all get the same key, as one step. From the keys screen, the new key isn't used
by any host yet. `h` gives it to one.

**The server doesn't know the new key yet.** `y` in the host list [puts it there](#logging-in-without-a-password). Until
then keep the old way in: if the host had no key set, ssh tried your standard ones like `id_rsa`. Now that it has one,
ssh only tries those there if your agent has them. sshcfg says so when that's the case.

If `~/.ssh` doesn't exist, sshcfg makes it. If you can't write to the folder, or others can, it offers to fix that
first.

## Logging in without a password

Press `y` on a host to install your public key there. After that ssh logs in with the key, and the server doesn't ask
for your password anymore. On the keys screen `y` does the same for the highlighted key and asks for the host.

<img src="screenshots/install.png" width="706" alt="What installing a key on web1 will do, before it happens">

It takes the key the host is set to use, or the only one you have, and asks if there are several. `o` picks another one.
Nothing connects before you press `i`. Then `ssh-copy-id` runs in the plain terminal and asks for the password itself.
Port, user, jump hosts and `-F` all count, since it reads the same config. A jump host may ask for a password too. If
you have unsaved changes, sshcfg offers to save first, because ssh only reads the saved file.

The key goes in `~/.ssh/authorized_keys` on the server, for the user you log in as. If it's there already, nothing
changes.

If the config turns off passwords for this host, sshcfg allows them for this one login. If it turns off keys, ssh won't
use the new one until you change that. Both are on the screen before you press `i`.

Sometimes plain ssh does the job instead of `ssh-copy-id`, with the same result:

- `ssh-copy-id` is missing, doesn't run or is too old.
- The host uses other keys too. `ssh-copy-id` would log in with one of those and think the new one is there already.
- There's a certificate for the key or the host, which could fool it the same way.
- It can't use the key file, for example because of an odd character in its path.

**Afterwards** press `c` to log in once and check the key. If the host isn't set to use it, sshcfg offers to add it to
the host's keys. That last part is a normal edit, so `s` saves it.

**Only a file that really is a public key gets sent.** If a key has no `.pub`, `ssh-keygen` can work it out, and sshcfg
asks whether to write the file or only use it this once. If the `.pub` belongs to another key, sshcfg offers to send the
right one, which it gets from the key itself.

GitHub, GitLab and the like don't work this way. Add the contents of the `.pub` file to the SSH keys in your account's
settings there.

## Replacing an old key

Put the new key everywhere first and take the old one away last, so there's always a way in.

1. **Make the new key.** Press `n` on the keys screen.
2. **Install it.** Highlight the new key, press `y` and pick a server that has the old one. ssh gets in with the old
   key. Press `c` to check the new one. When sshcfg offers to use it for the host, press `n`, the next step does that
   for all of them. Repeat for every server.
3. **Switch the hosts.** On the old key press `Enter` and pick `Mark all ... in the host list...`. Go back to `K`,
   highlight the new key, press `h` and choose to replace. That takes out every key these hosts have set, not just the
   old one. If one still needs another key, choose to add, and untick the old key in its form. If only one host uses the
   old key, there's nothing to mark: `Enter` goes to that host, and you change it in its form. If the old key is set in
   your defaults or a wildcard, change it there too, or ssh goes on offering it.
4. **Save** with `s`, then test the marked hosts with `t`. At the bottom, a result that works says which key got in. If
   it's still the old one, your agent offered it. Take it out with `a` on the keys screen and test again. The test can't
   type a passphrase, so add the new key to your agent first if it has one. Go on only once the new key got in.
5. **Take the old key off the servers.** Remove its line from `~/.ssh/authorized_keys` on each. sshcfg doesn't do that.
   Until then the old key still gets in.
6. **Delete the old files** yourself, once the key is under `Not used by any host` and nothing else needs it, like git.

## What sshcfg reads of a private key

It opens the files to find out what they are, but never shows a private key, copies it, sends it or writes it anywhere.
It doesn't ask for passphrases and can't unlock a key.

- From the start of the file it takes the format, whether there's a passphrase, and in OpenSSH's own format the public
  half, which isn't locked. It reads up to 16 KB for that, which includes the private part of a normal key. That part is
  dropped right away.
- At the end of the file it checks if the key got cut off or damaged.
- Keys in older formats don't have the public half in the open. When you press `a` or `y` on one, sshcfg may ask
  `ssh-keygen` for it. Without a `.pub`, `y` asks you first.
- Everything that takes the unlocked key is up to `ssh`, `ssh-add` and `ssh-keygen`. They ask for the passphrase in the
  plain terminal.

Only the public half ever goes to a server.
