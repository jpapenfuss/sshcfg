"""Making a key, and editing options that take a list of values."""
from __future__ import annotations

import getpass
import os
import shutil
import signal
import stat
import subprocess

from ..check import add_values
from ..files import root_check
from ..hosts import FORWARD_KEYS, few, get_values, inherited, read_forward, tidy_forward, typed_values
from ..keys import _STANDARD_KEYS, key_taken, key_types, new_key_path, suggest_key_name
from ..screen import clean, tilde
from ..text import *
from .core import ENTER, ESC, REDO, UNDO, Core, Index, Item


class NewKeyPart(Core):
    """A part of App, see core.py."""

    # making a key

    def key_purpose(self, index: Index, alias: str | None) -> str:
        """What a new key is for in a word, to name it after: the alias, or what the marked ones have in common."""
        if isinstance(index, tuple):
            names = [a for _, a in index]
            if len(names) == 1:
                return names[0]
            same = os.path.commonprefix(names).rstrip("0123456789-_.")
            return same if len(same) > 1 else "shared"
        return alias or next((p for p in self.block(self.doc, index).patterns if not p.startswith("!")), "")

    def pick_new_key(self, index: Index, field: Field, alias: str | None, ticked: list[str], path: str) -> None:
        """Add a key we just made to the ticked ones, as one undo step, and say what's left to do.

        Doesn't offer to turn on Only offer these keys: no server knows this one yet, so that could lock them out.
        """
        block = self.block(self.doc, index)
        old = get_values(block, field.key)
        first = not old and not inherited(self.doc, block, field.key, alias, self.near(self.doc, block, alias))[0]
        self.message("")  # whatever is there after this came from the edit
        if isinstance(index, tuple) and old and ticked == old:  # they all have these, so it's only adding one
            done = self.set(index, field.key, [path], alias, len(old))
        else:
            done = self.set(index, field.key, ticked + [path], alias)
        said, pub = self.note, os.path.basename(path) + ".pub"
        if not done:
            self.message(NEW_KEY_IS.format(said=said, path=path).strip())
            return
        if isinstance(index, tuple):
            self.message(IF_YOU_UNDO_FILE_STAYS.format(said=said, path=path, pub=pub), good=self.note_good)
            return
        folder = os.path.expanduser("~/.ssh")
        tried = [n for n in _STANDARD_KEYS if first and os.path.exists(os.path.join(folder, n))
                 and os.path.join(folder, n) != os.path.expanduser(path)]
        # naming one key stops ssh from trying these, and that may be how they get in now
        until = UNTIL_THEN_SSH_ONLY_TRIES.format(tried=few(tried), them_it=THEM if tried[1:] else IT) \
            if tried else ""
        self.message(MADE_AND_PICKED_IT_NEXT.format(path=path, pub=pub, until=until, said=said).strip(), good=not said)

    def new_key(self, name: str = "", comment: str = "", installing: bool = False) -> str | None:
        """Ask what key to make and let ssh-keygen make it, which asks for the passphrase itself. Changes no settings.

        name is what it's for, an alias say, to suggest a file name from. comment is what to suggest for that,
        empty for user@machine. installing: it goes on a server next, so don't tell them to. Returns the path as the config spells it, ~/.ssh/id_web1. None if there's no new key,
        then the message says why unless they backed out.
        """
        if not shutil.which("ssh-keygen"):
            self.message(CANT_FIND_SSH_KEYGEN_WHICH)
            return None
        text = suggest_key_name(name)
        while True:
            said = self.prompt(FILE_NAME_FOR_NEW_KEY, text, NEW_KEY_3,
                               GOES_IN_SSH_UNLESS)
            if said is None:
                return None
            text = said
            try:
                path = new_key_path(text)
            except ValueError as e:
                self.message(str(e))
                continue
            if not self.key_folder(os.path.dirname(path)):
                continue
            taken = key_taken(path)
            if not taken:
                break
            self.message(EXISTS_ALREADY_PICK.format(taken=tilde(taken)))
        kind = self.pick_key_type()
        if not kind:
            return None
        if not comment:
            try:
                comment = f"{getpass.getuser()}@{os.uname().nodename.partition('.')[0]}"
            except (KeyError, OSError):
                pass
        said = self.prompt(COMMENT, clean(comment), NEW_KEY_3,
                           LABEL_AT_END_OF_PUBLIC)
        if said is None or not self.run_keygen(kind, path, said):
            return None
        self.made |= {path}
        shown = tilde(path)
        self.message(MADE_KEY.format(shown=shown) if installing else
                     MADE_NEXT_GET_PUB_ONTO.format(shown=shown, path=os.path.basename(path)), good=True)
        return shown

    def pick_key_type(self) -> KeyType | None:
        """Choose from what ssh-keygen can make here. The bottom of the screen explains each. None if they back out."""
        kinds = key_types()
        items = [Item(k.label + (SUGGESTED if k is KEY_TYPES[0] else ""), "", k.label, k.help) for k in kinds]
        at = 0
        with self.layer():
            while True:
                at, key = self.popup(TYPE_OF_KEY, items, ENTER_SELECT_ESC_CANCEL, at, helps=True)
                if key == ESC:
                    return None
                if key in ENTER or key == " ":
                    return kinds[at]

    def key_folder(self, folder: str) -> bool:
        """Whether a new key can go in there. Offers to fix the permissions, says what's wrong if that's no use.

        A missing ~/.ssh is fine, run_keygen() makes it. Other folders are theirs to make.
        """
        shown = tilde(folder)
        try:
            root_check(folder)
            st = os.stat(folder)
        except FileNotFoundError:
            if folder == os.path.expanduser("~/.ssh") and not os.path.islink(folder):
                return True
            self.message(THERES_NO_FOLDER_MAKE.format(shown=shown))
            return False
        except OSError as e:
            self.message(CANT_GET.format(shown=shown, strerror=e.strerror))
            return False
        if not stat.S_ISDIR(st.st_mode):
            self.message(IS_FILE_NOT_FOLDER.format(shown=shown))
            return False
        shut = not os.access(folder, os.W_OK | os.X_OK)
        if st.st_uid != os.getuid():
            if os.geteuid() == 0:
                self.message(BELONGS_TO_ANOTHER_USER.format(shown=shown))
                return False
            if shut:
                self.message(BELONGS_TO_SOMEONE_ELSE.format(shown=shown))
            return not shut
        if not shut and not st.st_mode & 0o022:
            return True
        if shut:
            answer = self.confirm(MAKE_WRITABLE.format(shown=shown), [ITS_YOUR_FOLDER],
                                  {"y": MAKE_IT_WRITABLE, "n": CANCEL})
        else:
            answer = self.confirm(CLOSE_TO_OTHERS.format(shown=shown), [OTHER_USERS_CAN_WRITE],
                                  {"y": ONLY_LET_YOU_WRITE, **({"l": LEAVE_IT} if os.geteuid() else {}), "c": CANCEL})
        if answer != "y":
            return answer == "l"
        try:
            os.chmod(folder, (stat.S_IMODE(st.st_mode) | 0o700) & ~0o022)
        except OSError as e:
            self.message(CANT_CHANGE_PERMISSIONS.format(shown=shown, strerror=e.strerror))
            return False
        if os.access(folder, os.W_OK | os.X_OK):
            return True
        self.message(STILL_CANT_WRITE_TO_DISK.format(shown=shown))
        return False

    def run_keygen(self, kind: KeyType, path: str, comment: str) -> bool:
        """Hand the terminal to ssh-keygen, like connect() does. False if there's no key, with the reason on screen."""
        folder = os.path.dirname(path)
        try:
            root_check(path)
            os.mkdir(folder, 0o700)
        except FileExistsError:
            pass
        except OSError as e:
            self.message(CANT_MAKE.format(folder=tilde(folder), strerror=e.strerror))
            return False
        taken = key_taken(path)
        if taken:  # somebody else made it while we were asking
            self.message(EXISTS_BY_NOW.format(taken=tilde(taken)))
            return False
        why, status = "", None
        try:
            with self.outside():
                if kind.sign == "FIDO":
                    print(PLUG_IN_YOUR_SECURITY_KEY)
                print(SSH_KEYGEN_ASKS_FOR_PASSPHRASE, flush=True)
                status = subprocess.call(["ssh-keygen", *kind.args, "-C", comment, "-f", path])
                if status and status != -signal.SIGINT:
                    self.any_key(NO_KEY_WAS_MADE_PRESS)
        except OSError as e:
            why = CANT_RUN_SSH_KEYGEN.format(strerror=e.strerror)
        if status == 0 and os.path.isfile(path):
            return True
        if not why:
            why = CANCELLED_NO_KEY_WAS_MADE if status == -signal.SIGINT else \
                SSH_KEYGEN_DIDNT_MAKE_KEY + (
                    WITH_SECURITY_KEY_PLUGGED if kind.sign == "FIDO" else
                    OR_PICK_ANOTHER_TYPE)
        left = [tilde(p) for p in (path, path + ".pub") if os.path.lexists(p)]
        if left:  # a full disk, say. Not ours to delete
            why += IT_LEFT_BEHIND_SOMETHING.format(left=AND.join(left)) + (
                THEM_END if left[1:] else IT_END)
        self.message(why)
        return False

    def say_switched(self, name: str, dropped: list[str], kept: bool, more: bool) -> None:
        """Say which keys went when Enter picked just one.

        kept: name was in use before. more: other blocks add keys, so it isn't the only one.
        """
        if len(dropped) == 1 and not kept:
            self.message(NOW_USING_INSTEAD_OF_U.format(name=name, dropped=dropped[0]), good=True)
            return
        what, them = (dropped[0], IT) if len(dropped) == 1 else (DROPPED_OTHERS.format(dropped=len(dropped)), THEM)
        self.message(NOW_USING_REMOVED_U_BRINGS.format(only='' if more else ONLY, name=name, what=what, them=them),
                     good=True)

    def edit_list(self, index: Index, field: Field, alias: str | None) -> None:
        """Add, change and remove the values of an option that takes several. Each one is its own undo step."""
        at, floor = 0, len(self.undos)  # only what's done in here, or u would change rows nobody can see
        ceiling = self.redos, len(self.redos)
        with self.layer(field.name, field.help):
            while True:
                values = get_values(self.block(self.doc, index), field.key)
                forwards = field.key in FORWARD_KEYS
                items = self.forward_items(index, field, alias, values) if forwards else \
                    [Item(v) for v in values] + [Item(ADD_END)]
                at, key = self.popup(field.label, items, ENTER_EDIT_D_REMOVE_U, at, helps=forwards)
                if key == ESC:
                    return
                if key in UNDO or key == REDO:
                    if key == REDO:
                        self.redo(ceiling)
                    else:
                        self.undo(floor)
                    now = get_values(self.block(self.doc, index), field.key)
                    if now != values:  # go to the entry that came back or changed
                        at = next((i for i, (a, b) in enumerate(zip(now, values)) if a != b),
                                  min(len(now), len(values)))
                elif key in ("d", "x") and at == len(values):
                    self.message(NOTHING_TO_REMOVE_HERE)
                elif key in ("d", "x"):
                    if field.repeat == "lines":
                        done = self.remove(index, field.key, at, alias)
                    else:
                        done = self.set(index, field.key, values[:at] + values[at + 1:], alias)
                    self.removed(done, values[at])
                elif forwards and (key in ENTER or key == " ") and at == len(values):
                    at += self.add_forward(index, field, alias)  # stay on Add...
                elif forwards and (key in ENTER or key == " ") and read_forward(field.key, values[at]):
                    forward = read_forward(field.key, values[at])
                    assert forward
                    self.edit_forward(index, field, alias, forward, values[at], at)
                elif key in ENTER or key == " ":
                    text = values[at] if at < len(values) else ""
                    own_line = field.repeat == "lines" and at < len(values)
                    while True:
                        said = self.prompt(field.label, text, field.name, field.help)
                        if not said:
                            if said == "" and at < len(values):
                                self.message(LEFT_AS_IT_WAS_D)
                            break
                        text = tidy_forward(said) if field.key in ("localforward", "remoteforward") else said
                        new, whole = typed_values(field.key, text), False
                        if len(new) > 1 and at < len(values):
                            new, whole = [text], True  # that was one before, so it probably still is
                        if own_line and len(new) == 1:
                            done = self.set(index, field.key, new, alias, at)
                        elif at == len(values):
                            own = [] if field.key == "userknownhostsfile" and values == ["none"] else values  # only alone
                            done = self.set(index, field.key, add_values(field.key, own, new), alias)
                        else:
                            done = self.set(index, field.key, values[:at] + new + values[at + 1:], alias)
                        if done and len(new) > 1 and not self.note:
                            self.message(ADDED_IF_THAT_WAS_MEANT.format(new=len(new)), good=True)
                        if done and whole and not self.note:
                            self.message(KEPT_AS_ONE_WITH_SPACE)
                        if done:
                            at += (at == len(values)) * len(new)  # stay on Add...
                            break
