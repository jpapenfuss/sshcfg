"""Everything sshcfg says, and the tables of options, keys and algorithms."""
from __future__ import annotations

import re
from typing import NamedTuple

# --- text ---
#
# Everything sshcfg says, in one place to read and reword. The code fills in the {}, sometimes with a word that's here too:
# {has_have} gets one of those two. Every text is on one line, so a search finds it. They're grouped by who uses them,
# then come the tables of options, keys and algorithms.
#
# In a line of key hints like "Enter select  Esc back" every hint starts with its key, and two spaces go between them.
# That's what makes them clickable.

# used all over
DAY = "day"
HOUR = "hour"
MINUTE = "minute"
YOU = "you"
PORT_MATCH = "port {match}"
TOP_OF_FILE = "top of file"
DEFAULTS = "Defaults"
WHERE_IN_FILE = "{where} in {file}"
AND = " and "
OLD_TO_NEW = "{old} to {new}"
ADDED = "added"
REMOVED = "removed"
AT_TOP_OF_FILE = " at the top of the file"
HERE = "here"
THIS_MACHINE = "this machine"
ONLY_THIS_MACHINE = "Only this machine"
ONLY_SERVER_ITSELF = "Only the server itself"
ANYONE_ON_YOUR_NETWORK = "Anyone on your network"
ANYONE_ON_SERVERS_NETWORK = "Anyone on the server's network"
ON_SERVER = "on the server"
ON_PATTERNS = " on {patterns}"
VALUE_FROM_BLOCK = "{value} from {block}"
CLOSE = "close"
NEW_HAS_WAS_OLD_HAD = "{new} {has}, was {old}{had}"
BOTH_AND = "both {p} and {q}"
ANY_HOST_AT_ALL = "every host"
TAKEN_FROM_ANY_BLOCK = "ssh takes {label} from any block, so every host would get another one."
AND_MORE = " and {names} more"
N_HOST = "{n} host{s}"
DEFAULTS_HOST = "Defaults (Host *)"
MATCH_VALUE = "Match {value}"
YOUR_SSH_AGENT_DOESNT_ANSWER = "Your ssh-agent doesn't answer."
NOT_FOUND = "not found"
CANT_TELL = "can't tell"
OPEN_TO_OTHERS = "open to others"
NO_KEY_SET = "no key set"
MONTH = "month"
YEAR = "year"
CHECKING_IS_OFF = "checking is off for this session"
CANT_READ_CONFIG = "can't read the config: {strerror}"
CANT_FOLLOW_INCLUDE = "can't follow an Include: {errors}"
SSH_NOT_FOUND = "ssh not found"
CANT_RUN_SSH = "can't run ssh: {strerror}"
SSH_EXITED_WITH_STATUS = "ssh exited with status {returncode}"
DID_YOU_MEAN = " Did you mean {near}?"
BLOCKS_TIMES = "{blocks} times"
DOESNT_EXIST = "doesn't exist"
PROXY_COMMAND = "Proxy command"
JUMP_THROUGH = "Jump through"
JUMPS_THROUGH_ITSELF = "jumps through itself"
OR_PART = " or "
ADDRESS = "Address"
PORT = "Port"
SERVER = "The server"
IT = "it"
USER = "User"
SECOND_ONE = "a second one."
AS_WELL = "{methods} as well."
THROUGH_HOPS = ", through {hops}"
NOT_TESTED = "not tested"
CONFIG = "the config"
UNSET = "unset"
CANT_READ = "can't read {filename}: {strerror}"
TOP_OF_FILE_3 = "the top of the file"
NOTHING = "nothing"
CHANGED_WORD = "changed"
ISNT_FILE = "isn't a file"
IS_READ_ONLY_HERE = "{path} is read-only here: {why}."
EDIT_PATH = "Edit {path}?"
EDIT_IT = "edit it"
CANCEL = "cancel"
NO_MATCH = "  no match"
TOP_TOP2_OF_ROWS = " {top}-{top2} of {rows} "
CANT_WRITE_WORKING_COPY = "Can't write the working copy, nothing changed: {strerror}"
LINE_LINE_TEXT = "line {line}: {text}"
ONLY_LINE_ENDINGS_CHANGE = "Only line endings change."
THIS = "this"
IN_PATH = " in {path}"
WHAT_CHANGED_ON_DISK = "{what} changed on disk"
KEEP_BOTH = "keep both"
CANT_READ_SO_ITS_HOSTS = "Can't read {unread}, so its hosts are missing here until that works."
BACK = "back"
ALIAS = "Alias"
ADDING_NAME = "adding {name}"
ADDED_NAME = "Added {name}"
THEM = "them"
SHOW_ALL = "show all"
FIND_PART = "Find: "
NOTHING_MATCHES = "Nothing matches."
MATCH_BLOCKS_ARE_READ = "Match blocks are read-only."
MAY = "may"
WILL = "will"
THIS_ALSO_REMOVES_INCLUDE = "This also removes an Include."
DELETE = "delete"
DELETE_LABEL = "Delete {label}?"
DELETING_LABEL = "deleting {label}"
DELETED_LABEL = "Deleted {label}"
BY_NAME = "by name"
KEY = "Key"
NO_GROUP = "No group"
FILTER = "Filter: "
FROM_WHEN = "From {when}"
GO_ON = "go on"
OTHER_OPTIONS = "Other options"
SSH_REJECTS = "  ssh rejects this"
T_ON_NAMES = "{t} on {names}"
HAS = "has"
HAVE = "have"
ADD_OR_REPLACE = "Add or replace?"
ALL_TODO = "All {todo}"
MOST_AND_LAST = "{most} and {last}"
CANT_WRITE_WORKING_COPY_STRERROR = "can't write a working copy: {strerror}"
ESC_BACK = "Esc back"
OF_PATH = " of {path}"
NOT_FOUND_PART = "  not found"
MISSING_ONES = ": {missing}"
TOP_OF_FILE_BEATS_EVERY = "Top of file, beats every host"
NOTHING_MATCHES_FIND = "Nothing matches {find}."
SOMETHING_ELSE_END = "Something else..."
KEEP_EDITING = "keep editing"
SOMEONE_ELSE = "Someone else..."
SOMEWHERE_ELSE = "Somewhere else..."
PATH_TO_PRIVATE_KEY = "Path to a private key"
THATS_FOLDER_ADD_KEYS_FILE = "That's a folder. Add the key's file name."
OTHERWISE_SSH_ALSO_TRIES_ANY = "Otherwise ssh also tries any others in your ssh-agent."
LEAVE_IT = "leave it"
ADD_END = "Add..."
NOTHING_TO_REMOVE_HERE = "Nothing to remove here."
LEFT_AS_IT_WAS_D = "Left as it was. d removes it."
YES = "[*] yes"
NO = "[ ] no"
ENTER_CHANGE_ESC_BACK = "Enter change  Esc back"
USE_IT_2 = "use it"
FORGET_IT = "forget it"
NAME_LINE_LINENO = "{name}, line {lineno}"
USE_NAME_FOR_HOSTS = "Use {name} for {hosts}?"
ADD_IT = "add it"
ESC_STOP = "Esc stop"
PRESS_E_TO_EDIT = " Press e to open it."
CANT_CONNECT_IT_ISNT_SINGLE = "{label}: can't connect because it isn't a single host.{hint}"
ISNT_IN_CONFIG_ANYMORE = "{alias} isn't in the config anymore."
ENTER_PATH_END = "Enter a path..."
CANT_RUN_ARGS_STRERROR = "can't run {args}: {strerror}"

# options
OLD_NAME = "Old name for {name}. {describe}"
SSHCFG_DOESNT_KNOW_IT_COULD = "sshcfg doesn't know {name}. It could be misspelled, or newer than sshcfg."

# widgets for the options without a row
SECOND = "second"
N_0_SECONDS = "0 seconds"
THIS_TAKES_ONE_NAME_WITHOUT = "This takes one name without spaces"
THIS_TAKES_WHOLE_NUMBER = "This takes a whole number, {low} or more"
THIS_TAKES_TIME_LIKE_90 = "This takes a time like 90, 90s, 10m or 1h30m, up to 68 years. A bare number is seconds"
NO_LIMIT = "no limit"
AS_IF_IT_WASNT_THERE = "as if it wasn't there"
THIS_TAKES_KIND_AND_TIME = "This takes a kind and a time, like session=30m or global=1h"
CLOSES_AFTER_IDLE = "closes after {say_time} idle"
NEVER_CLOSES = "never closes"
THIS_TAKES_AMOUNT_WITH_K = "This takes an amount with K, M or G, like 1G, and maybe a time behind it: 1G 1h"
AS_OFTEN_AS_CIPHER = "as often as the cipher needs"
THATS_MORE_THAN_SSH = "That's more than ssh can count. 1G is common"
AMOUNT_HAS_TO_BE_16 = "The amount has to be 16 bytes or more. You probably want a G behind it"
AFTER_MATCH_UNIT = "after {match} {unit}"
NEW_KEY = "new key {much}"
SECOND_PART_IS_TIME = "The second part is a time like 30m or 1h, or none"
OR_TIME = " or {time}"
SAME_AS = "the same as "
SSH_ONLY = "ssh only takes this in lowercase: {text}"
THIS_TAKES_INTERVAL_AND_1 = "This takes interval: and 1 to 1000 milliseconds, like interval:80"
SENDS_EVERY_MS = "sends every {match} ms"
THIS_TAKES_UP_TO_THREE = "This takes up to three digits from 0 to 7, like 0177"
YOUR_GROUP = "your group"
EVERYONE_ELSE = "everyone else"
CAN_CONNECT = "{who} can connect"
NOBODY_CAN_CONNECT = "nobody can connect"
THIS_TAKES_SINGLE_CHARACTER = "This takes a single character, or ^ and a letter for Ctrl, like ^B"
HANGS_UP = "{text}. hangs up"
THIS_TAKES_TWO_DEVICE_NUMBERS = "This takes two device numbers, or any: 0:1 is the first here and the second there"
NEXT_FREE = "the next free one"
HERE_ON_SERVER = "{here} here, {there} on the server"
THIS_TAKES = "This takes one of this machine's addresses, like 192.168.1.20"
IPV_ADDRESS = "IPv{version} address"
THATS_NO_COMPLETE_IP_ADDRESS = "That isn't a complete IP address. It needs four numbers up to 255"
NAME_SSH_LOOKS_IT_UP = "a name, ssh looks it up"
NO_DOMAINS_DEFAULT = "no domains, the default"
DOMAIN_STARTS_WITH_LETTER = "A domain starts with a letter or a number"
THIS_TAKES_PLAIN_DOMAIN = "This takes a plain domain like example.com"
WEB1_BECOMES_WEB1 = "web1 becomes web1.{text}"
NO_ALIASES_DEFAULT = "no aliases, the default"
THIS_TAKES_TWO_DOMAINS = "This takes two domains with a : between them, like *.a.example.com:*.b.example.com"
MAY_LEAD = "{source} may lead to {target}"
THIS_TAKES_ADDRESS_AND_PORT = "This takes an address and a port, like db.example.com:5432. * works for either"
ANY_ADDRESS = "any address"
ANY_PORT = "any port"
THIS_TAKES_PATH_TO_FILE = "This takes the path to a file"
SSH_TAKES_PATH = "ssh takes the path from that variable when it connects"
SSH_ONLY_TAKES_VARIABLE = "ssh only takes a variable by itself here, without braces, like $MY_LIBRARY"
SSH_FILLS = "ssh doesn't fill in % or $ here. Write the whole path"
SSH_ONLY_FILLS = "ssh only fills that in with braces: ${{{name}}}"
SSH_FILLS_THIS = "ssh fills this in when it connects, so it can't be checked here"
WRITE_WHOLE_PATH_STARTING = "Write the whole path, starting with /"
OR = " or ~/"
THATS_FOLDER_ADD_FILES_NAME = "That's a folder. Add the file's name"
ITS_THERE = "it's there"
ITS_THERE_BUT = "it's there, but you may not read it"
THERES_NO_SUCH_FILE = "There's no such file, and {needed}"
THERES_NO_SUCH_FILE_2 = "There's no such file"
NO_COMMAND = "no command"
THIS_TAKES_FULL_PATH = "This takes the full path of a program, and what to pass to it"
SSH_NEEDS_PROGRAMS_FULL_PATH = "ssh needs the program's full path here, starting with /"
THERES_NO_PROGRAM = "There's no program at {word}"
IS_THERE_BUT_IT_ISNT = "{word} is there, but it isn't a program you can run"
NO_MARK_OF_ITS_OWN = "no mark of its own"
MOST_URGENT_LIKE_PHONE_CALLS = "most urgent, like phone calls"
FOR_THINGS_YOU_WAIT = "for things you wait for"
BACKGROUND_MAY_BE_SLOW = "background, may be slow"
AFTER_EVERYTHING_ELSE = "after everything else"
ORDINARY_TRAFFIC = "ordinary traffic"
DROPPED_LAST = "dropped last"
DROPPED_SOONER = "dropped sooner"
DROPPED_FIRST = "dropped first"
CLASS_OF_4 = "class {c} of 4, {drop}"
LEVEL_OF_7 = "level {n} of 7"
OLD_NAME_NEWER_SSH_IGNORES = "old name, newer ssh ignores it"
SHELLS_AND_COMMANDS = "shells and commands"
LOCAL_FORWARDS_SOCKS = "Local forwards, SOCKS"
REMOTE_FORWARDS = "Remote forwards"
FORWARDED_AGENT = "forwarded agent"
WINDOWS_OF_FORWARD_X11 = "windows of Forward X11"
WHOLE_CONNECTION = "the whole connection"
ALL_BUT_GLOBAL = "all but global"
NEVER_CLOSE_ANYTHING = "never close anything"
DEFAULT = "the default"
OFF_NOTHING_YOU_TYPE = "off, nothing you type is special"
CTRL_AND_LETTER_YOU_CHOOSE = "Ctrl and a letter you choose"
DONT_USE_ANY = "don't use any"
FINE_SLOWER = "fine, slower"
FINE_FAST = "fine, fast"
BROKEN_AVOID = "broken, avoid it"
ONLY_MACS_SSH_HAS = "only a Mac's ssh has it"
SOME_LINUX_ONES_HAVE_MORE = "some Linux ones have more"
EVERYTHING_TYPOS_TOO = "everything, typos too"
WHAT_MOST_LINUX_SERVERS_USE = "what most Linux servers use"
WHAT_OPENBSD_USES = "what OpenBSD uses"
STEADY_AT_PACE_YOU_CHOOSE = "steady, at a pace you choose"
WHEREVER_IT_WANTS_DEFAULT = "wherever it wants, the default"
DONT_USE_ONE_DEFAULT = "don't use one, the default"
SSH_NEVER_TAKES_KEYS_BELOW = "ssh never takes keys below 1024 bits, whatever this says"
DEFAULT_WEAK_TODAY = "the default, weak today"
REASONABLE_TODAY = "reasonable today"
WHAT_SSH_KEYGEN_MAKES = "what ssh-keygen makes"
REFUSES_MANY_GOOD_KEYS = "refuses many good keys"
SSH_WOULD_REFUSE_EVERY_SERVER = "ssh would refuse every server"
DONT_REFUSE_ANY = "don't refuse any"
SSHS_OWN_DEFAULT = "ssh's own, the default"
ONLY_YOU_DEFAULT = "only you, the default"
YOU_AND_YOUR_GROUP = "you and your group"
EVERYONE_ON_THIS_MACHINE = "everyone on this machine"
NEXT_FREE_ONES_DEFAULT = "the next free ones, the default"
NOTHING_EXTRA_DEFAULT = "nothing extra, the default"
THIS_ONE_IS_FOR_CERTIFICATES = " This one is for certificates."

# host blocks
ALIAS_IS_EMPTY = "alias is empty"
ALIAS_CANT_CONTAIN = "alias can't contain * or ?, or start with !"
ALIAS_CANT_START = "alias can't start with -"
ALIAS_CANT_BE_WEB_ADDRESS = "alias can't be a web address. Make up a short name, like web1"
ALIAS_CANT_CONTAIN_MAKE_UP = "alias can't contain {bad!r}. Make up a short name, like web1"
SPACE = "a space"
COMMA = "a comma"
INVISIBLE_CHARACTER = "an invisible character"
CHARACTER_IT_DOESNT_TAKE = "a character it doesn't take"
SSH_REFUSES_TO_CONNECT = "ssh refuses to connect to a name {which}. Rename {alias} with e in the host list."
THAT_STARTS = "that starts with -"
WITH_IN = "with {name_character} in it"
HOST = "Host "
TOP_OF = "the top of {file}"
ITS_SETTINGS_STAY = ", its settings stay for {stay}"
AND_UPDATED_JUMP = " and updated {jumps} jump{s}"
SET_TO = "set to"
UNSET_WAS = "unset, was"
ON_NAME = "on {name}"
SOCKET_PATH_OURS = "the socket {path} {ours}"
FREE_PORT = "a free port {ours}"
PORT_HERE_MAYBE_OPEN = "port {port} here, maybe open to your network,"
PORT_OPEN_TO_NETWORK = "port {port} {ours}, open to {your_its} network,"
YOUR = "your"
ITS = "its"
IS_SOCKS_PROXY_PROGRAMS = " is a SOCKS proxy. Programs that use it go out through {theirs}"
OPENS_SOCKET = " opens the socket {to_path} on {theirs}"
OPENS_PORT_ON_ITSELF = " opens port {to} on {theirs} itself"
OPENS_AS_SEES = " opens {bracket}:{to} as {theirs} sees it"
SSH_SAYS_WHICH_PORT = ". ssh says which port when you connect"
MAYBE_YOUR_NETWORK_TOO = "Maybe your network too"
WHOEVER_CAN_REACH = "Whoever can reach {bind}"
IS_ALREADY_TAKEN = "{spot}{spot2} {where} is already taken by {mine}. Only one of them can work."
SEVERAL_HOSTS_GET = "Several hosts get this one, but only one connection at a time can have {spot} here."
USE_HERE_TOO_THEY_CANT = "{others} use{s} {spot} here too. They can't have it at once, so whichever connects second goes without."
PORTS_BELOW_1024_USUALLY_NEED = "Ports below 1024 usually need root here. {number} doesn't."
ON_SERVER_ONLY_ROOT = "On the server only root can open ports below 1024. Log in as root or pick a higher one."
THIS_MAY_BE_OPEN = "This may be open to your network, without a password: GatewayPorts is or may be on for some hosts. Choosing Only this machine under Who may use it settles it."
ANYONE_WHO_CAN_REACH = "Anyone who can reach this machine over the network can use it, without a password."
SERVER_HAS_TO_ALLOW = "The server has to allow that, with GatewayPorts in its own sshd_config. Usually it doesn't, and then only the server itself can use it."
SSH_DOESNT_KNOW_HERE = "ssh doesn't know ~ here and looks for a folder with that name. Use the full path."
IF_SOCKET_FILE_IS_STILL = "If the socket file is still there from last time, this fails. StreamLocalBindUnlink yes replaces it."
IF_IT_FAILS_SSH_CONNECTS = "If it fails ssh connects anyway and only warns. Turn on Require forwards to have it stop instead."
IS_ALREADY_ON_LINE = "{alias} is already on line {lineno}"
HOST_NEEDS_AT_LEAST = "a host needs at least one alias"

# notes
THAT_LOOKS_LIKE_SWITCHED_OFF = "That looks like a switched-off setting or a heading, not a note. Try other words."

# groups and moving
GROUP_NEEDS_NAME_LIKE_WORK = "A group needs a name, like work."
THATS_TOO_LONG_FOR_NAME = "That's too long for the name of a group. 40 characters and 6 words at most."
THERES_ALREADY_GROUP = "There's already a group {title}."
IT_CANT_GO_THERE_WITHOUT = "It can't go there without mixing up the comments around it."
IT_CANT_LEAVE_WITHOUT_MIXING = "It can't leave without mixing up the comments around it."
OTHER_NAMES_THAT_MATCH = "other names that match {both}"
ON_LINE = "{block_label} on line {lineno}"
OR_HAS_INCLUDE = "{block_label} or {where} has an Include that only ssh can follow, so sshcfg can't tell if the order matters there."
INCLUDES_MATCH_THAT_SETS = "{block_label} includes a Match that sets {labels}. Only ssh knows when that applies, so this may change what"
ALSO_SETS_ONLY_SSH_KNOWS = "{where} also sets {labels}. Only ssh knows when that applies, so this may change what {block_label} gets."
LOOKS_AT_SSH_ONLY_GOES = "{where} looks at {looks}. ssh only goes by what's above it, so this may change what {block_label} gets."
GET = "get"
GETS_WORD = "gets"

# included files
HAS_NO_NAME = "{path}: ${{}} has no name in it"
AFTER_IS_MISSING = "{path}: the }} after ${{ is missing"
UNRESOLVED_ONLY_SSH_KNOWS = "{arg}: unresolved, only ssh knows which file this is"
PATH_WHY = "{path}: {why}"
INCLUDES_NESTED_TOO_DEEP = "{path}: includes nested too deep"
SSH_WOULD_READ_THIS_NAME = "{odd}: ssh would read this name as a pattern"
READ_ONLY = " (read-only)"
HOST_WITHOUT_NAME = "Host without a name"

# keys and users
THATS_FOLDER_ADD_FILE_NAME = "That's a folder. Add a file name."
KEY_NEEDS_FILE_NAME = "The key needs a file name."
LEAVE_OFF_PUB_SSH_KEYGEN = "Leave off the .pub. ssh-keygen adds that to the public half."
NAME_CANT_CONTAIN_THAT_MEANS = "The name can't contain {odd}. That means something else in ssh's config."
SSH_USES_NAME_FOR_SOMETHING = "ssh uses the name {name} for something else. Pick another one."
THAT_NAME_IS_TOO_LONG = "That name is too long."

# key files
ITS_ALL_ON_ONE_LINE = "It's all on one line, and ssh needs the line breaks it had. Get it again from where you have it."
IT_GOT_CUT_OFF_LINE = "It got cut off. The line that ends it is missing. Get it again from where you have it."
IT_HAS_WINDOWS_LINE_ENDS = "It has Windows line ends, which ssh can't read in a key. Get it again without them, or run: perl -pi -e 's/\\r//g' {path}"
THERES_SPACE_BEHIND_ITS_LAST = "There's a space behind its last line, and with that ssh can't read it. Take it out."
LINE_BREAK_AT_END = "The line break at the end is missing, and without that ssh can't read it. To add it, run: echo >> {path}"
NO_SSH_AGENT_IS_RUNNING = "No ssh-agent is running here."
CANT_RUN_SSH_ADD = "Can't run ssh-add, so sshcfg can't tell what your ssh-agent holds."
CANT_REACH_YOUR_SSH_AGENT = "Can't reach your ssh-agent."
FOLDER = "a folder"
NOT_KEY = "not a key"
DAMAGED = "damaged"
ONLY_PUB = "only the .pub"
CANT_WORK = "can't work"
ONLY_SSH_KNOWS_WHICH_FILE = "Only ssh knows which file this is. The name depends on the host."
NO_FOLDER = "no folder"
SSH_LOOKS = "ssh looks for it in the folder you run it from. It needs the whole path."
CANT_BE_READ = "can't be read"
YOU_HAVE_NO_ACCESS = "You have no access to the folder it's in."
PRIVATE_HALF_ISNT_HERE = "The private half isn't here. That only works while your agent holds it."
FILE_ISNT_THERE_SO_SSH = "The file isn't there, so ssh skips it."
SSH_NEEDS_KEY_FILE_ITSELF = "ssh needs the key file itself."
OTHER_USERS_ON_THIS_MACHINE = "Other users on this machine have access to it, so ssh refuses to use it. f fixes that."
YOU_ARENT_ALLOWED_TO_READ = "You aren't allowed to read it yourself, so ssh can't either. f fixes that."
IT_BELONGS_TO_ANOTHER_USER = "It belongs to another user, so ssh skips it."
ITS_IN_PUTTYS_OWN_FORMAT = "It's in PuTTY's own format, which ssh can't read. PuTTYgen can export it as an OpenSSH key."
IT_DOESNT_LOOK_LIKE_PRIVATE = "It doesn't look like a private key, so ssh can't use it."

# ssh commands
THERES_QUOTE = "There's a quote in it that never closes."
SSHCFG_NEVER_HANDLES_PASSWORD = "sshcfg never handles a password. Take out sshpass and what belongs to it."
HAS_SOMETHING_ONLY_YOUR_SHELL = "{text} has something only your shell can fill in. Put in what it stands for."
IT_NAMES_TWO_PORTS = "It names two ports, {options} and {values}."
O_ISNT_SETTING_THOSE_LOOK = "-o {text} isn't a setting. Those look like -o Port=22."
READS_ANOTHER_CONFIG_FILE = "reads another config file"
O_HAS_MORE_THAN = "-o {text} has more than one value."
WITH_SSH_DOESNT_LOG = "With -{flag} ssh doesn't log in anywhere."
D_SHOULD_BE_PORT = "-D {value} should be a port, like -D 1080."
SHOULD_LOOK_LIKE_8080 = "-{flag} {value} should look like -{flag2} 8080:localhost:80."
IT_HAS_J_TWICE = "It has -J twice, and ssh takes only one. Put the jumps in one -J with a comma between them, like -J {jumps},{value}."
SSHCFG_DOESNT_KNOW = "sshcfg doesn't know it as a setting"
SSH_HAS = "ssh has no -{flag}."
USER_CANT_GO_IN_CONFIG = "The user {user} can't go in a config. ssh would fill in the ${{ part there."
NEEDS_SOMETHING_AFTER = "-{flag} needs something after it."
IT_NAMES_TWO_SERVERS_SSHCFG = "It names two servers. sshcfg can only add one at a time."
COMMAND_TO_RUN_THERE = "the command to run there"
TYPE_IT_AFTER_ALIAS = "type it after the alias"
EVERYTHING_FROM_FIRST = "everything from the first | > ; or & on"
THATS_FOR_YOUR_SHELL = "that's for your shell"
THERES_NO_SERVER = "There's no server in that command."
DOESNT_LOOK_LIKE_SERVER = "{target} doesn't look like a server."
THERE_SEEMS_TO_BE_PASSWORD = "There seems to be a password before the @, and sshcfg never handles those. Take it out."
PORT_HAS_TO_BE_NUMBER = "The port has to be a number up to 65535, not {port}."
THATS_ONLY_USEFUL_TOGETHER = "that's only useful together with a tunnel"

# shell history
YESTERDAY = "yesterday"
TODAY = "today"
S_AGO = "{n} {unit}s ago"

# talking to ssh
SSH_TOOK_TOO_LONG = "ssh took too long to check the config"
SSH_CRASHED_WITH_SIGNAL = "ssh crashed, with signal {it}"
SSH_GIVES_NO_REASON = "ssh gives no reason"
YOUR_SSH_DOESNT_HAVE_ONES = "Your ssh doesn't have {name}. The ones from Debian and Fedora do."
YOUR_SSH_DOESNT_HAVE = "Your ssh doesn't have {name}. Only the one that comes with a Mac does."
YOUR_SSH_IS_TOO_OLD = "Your ssh is too old for {name}."
IT_MAY_KNOW = " It may know it as {old}."
SSH_HAS_NO_OPTION_CALLED = "ssh has no option called {name}."
CANT_CONTAIN_LINE_BREAK = "can't contain a line break"
CANT_START_WITH_SSH_WOULD = "can't start with =, because ssh would leave that out"
CANT_START = "can't start with -"
CANT_CONTAIN_SPACES = "can't contain spaces"
CANT_CONTAIN_THAT_KIND = "can't contain that kind of space"
GOES_WITHOUT_BRACKETS_HERE = "goes without the brackets here"
IS_JUST_SERVERS_NAME = "is just the server's name or IP, without https:// or a path"
IS_JUST_ADDRESS_PART_BEFORE = "is just the address. The part before @ goes in User"
CANT_CONTAIN = "can't contain {odd}"
CANT_CONTAIN_SPACES_SSH_WOULD = "can't contain spaces, because ssh would skip the methods after them"
CANT_HAVE_SSH = "can't have {odd_one}. ssh "
CALLS_IT = "calls it {near}"
KNOWS_NO_SUCH_METHOD = "knows no such method"
CANT_HAVE_SSH_ONLY_FILLS = "can't have ${bare}, because ssh only fills that in with braces: ${{{bare2}}}"
TAKES_JUST_NAMES_WITHOUT = "takes just the names, without the $: {sub}"
TAKES_NAMES_WITH_SPACES = "takes names with spaces between them, not commas: {filter}"
GOES_WITHOUT_EXPORT_JUST_NAME = "goes without export, just NAME=value"
GOES_WITHOUT_JUST_NAME_VALUE = "goes without the $, just NAME=value"

# what ssh ends up with
IS_REACHED_THROUGH_WHICH = "{owner} is reached through {name}, which itself leads back here. This can't connect. One of them has to go directly, with Jump through set to none and no Proxy command."

# another way to connect
TYPE_PORT_LIKE_5432_TWO = "Type a port like 5432, two like 8080:80, or port:host:port like 8080:db1:80."
ISNT_PORT_PORT_IS_NUMBER = "{bad} isn't a port. A port is a number from 1 to 65535, or a name like http."
SSHCFG_CANT_MAKE_OUT_JUMP = "sshcfg can't make out the jump host {last}"
IT_SAYS = "it says: {text}"
THERES_MATCH_EXEC_NOBODY = "there's a Match exec nobody agreed to run"
SSH_COULDNT_CHECK_THIS_CONFIG = "ssh couldn't check this, {why}. The config may have a say in it."
KEYS_FROM_CONFIG_GET_OFFERED = "Keys from the config get offered too."
SSH_MAKES_OF_THAT_USER = "ssh makes {got} of that user."
SOMETHING_ELSE = "something else"
SSH_ALSO_OFFERS_FROM_CONFIG = "ssh also offers {others}, from the config. sshcfg can't leave that out for this host."

# problems
NAMES_AND_NAMES2_MORE = "{names} and {names2} more"
LINE_IN_SAME_BLOCK_ALREADY = "Line {n} in the same block already has {first}, and ssh only uses the first."
SEVERAL_VALUES_HAVE_TO_GO = " Several values have to go on one line."
BUT_ONLY_WORKS_BY_ITSELF = " But {alone} only works by itself, so remove what you don't want."
PUTS_THEM_ON_ONE_LINE = "puts them on one line"
NOW_ON_ONE_LINE = "Now on one line"
IF_THIS_IS_RIGHT_VALUE = " If this is the right value, press Enter and set it there."
REMOVES_IGNORED_LINE = "removes the ignored line"
REMOVED_IGNORED_LINE = "Removed the ignored line"
JUMP_THROUGH_AND_PROXY_COMMAND = " Jump through and Proxy command can't be used together. Unset one."
IS_IGNORED = "{line} is ignored"
MOVES_DEFAULTS_TO_END = "moves Defaults to the end of the file, so what a host sets itself wins"
MOVED_DEFAULTS_TO_END = "Moved Defaults to the end, so what a host sets itself wins"
TOP_OF_FILE_2 = "The top of the file"
REMOVE_ONE_YOU_DONT_WANT = " Remove the one you don't want."
ALREADY_SETS_ON_LINE = "{where} already sets {first} on line {n}, and ssh uses the first one it finds.{todo}"
FIRST_OVERRIDES_HOSTS = "{first} overrides {hosts}"
SSH_USES_FIRST_VALUE = "ssh uses the first value it finds and this one is above theirs, so what they set is ignored: {spots}.{todo}"
NAMES_WITH_ONLY_TAKE_HOSTS = "Names with ! only take hosts out of what the others on the line cover, and there are no others."
APPLIES_TO_NO_HOST = "applies to no host at all"
DOESNT_APPLY_TO = "doesn't apply to {names}"
PATTERN_LEAVES_IT_OUT_WHATEVER = "{pattern} on the same line leaves {name} out, whatever else is there. Remove one of the two."
LINE_DOES_NOTHING = "{line} does nothing"
TO_SSH_NONE_IS_LIKE_NOT_SET = "To ssh none is the same as not set, so it goes on and uses {wins}, on line {n} in {where}."
TURNS_IT_OFF_WITH_ZERO = "sets it to 0, which does turn it off"
TURNED_IT_OFF = "Set it to 0"
ADD_TO_IT_FOR_EVERY = " Add * to it for every host but these, and move it below everything that sets the same, or it overrides that."
ADDS_FOR_EVERY_HOST = "adds * for every host but these"
ADDED_2 = "Added *"
HAS_COMMA_IN_ITS_ALIAS = "has a comma in its alias"
SEVERAL_ALIASES_ARE_SEPARATED = "Several aliases are separated by spaces. With a comma ssh takes it as part of the name, so this never applies."
THERES_ANOTHER_ALREADY_SO_TAKE = " There's another {clash_with} already, so take that name out."
REPLACES_COMMAS_WITH_SPACES = "replaces commas with spaces"
REPLACED_COMMAS = "Replaced the commas"
HAS_USER_IN_ITS_ALIAS = "has a user in its alias"
SSH_TAKES_PART_BEFORE = "ssh takes the part before @ as the user and looks for the rest here, so this never applies. Rename it and set User instead."
HAS_AT_START = "has - at the start of its alias"
HAS_IN_ITS_ALIAS = "has {name_character} in its alias"
THOSE_ARE_CURLY_QUOTES_SSH = "Those are curly quotes. ssh takes them as part of the name."
MACS_SSH_REFUSES_TO_CONNECT = "A Mac's ssh refuses to connect to a name with that letter in it. Rename it."
SSH_REFUSES_TO_CONNECT_TO = "ssh refuses to connect to a name like that since OpenSSH 9.6. Rename it."
TAKES_QUOTES_OFF = "takes the quotes off"
TOOK_QUOTES_OFF = "Took the quotes off"
MOVES_EVERYTHING_INTO_FIRST = "moves everything into the first one"
PUT_INTO_ONE_BLOCK = "Put into one block"
IS_SET_UP = "is set up {twice}"
TWICE = "twice"
IT_HAS_BLOCKS_ON_LINES = "It has blocks on lines {where}. ssh combines them, but it's easy to change the wrong one. "
MOVE_EVERYTHING_INTO = "Move everything into one and delete the other."
IS_JUST_SERVERS_NAME_OR = "is just the server's name or IP. A user or port has its own setting"
SPLITS_IT_UP = "splits it up"
SPLIT_INTO = "Split into "
TAKES_THEM_OFF = "takes them off"
ADDRESS_IS_NOW = "Address is now {bare}"
LINE_CANT_WORK = "{line} can't work"
KEY_CANT_WORK = "key {value} can't work"
KEY_HAS = "key {value} has a {odd} in it"
SSH_FILLS_SOMETHING = "ssh fills something in for a % and doesn't know this one, so it won't connect. A % that's part of the name is written %%."
STANDS_FOR_HOME_FOLDER = "~{user} stands for the home folder of the user {user2}, and this machine has no such user. ssh doesn't connect at all then. It won't just skip this."
KEY_HAS_NO_FOLDER = "key {value} has no folder"
SSH_LOOKS_FOR = "ssh looks for it in the folder you run it from. Give the whole path, like ~/.ssh/id_work."
KEY_DOESNT_EXIST = "key {value} doesn't exist"
SSH_SKIPS_IT_PRESS_ENTER = "ssh skips it. Press Enter to pick another one."
KEY_IS_FOLDER = "key {value} is a folder"
SSH_NEEDS_KEY_FILE_ITSELF_PRESS = "ssh needs the key file itself. Press Enter to pick one."
KEY_IS_PUBLIC_HALF = "key {value} is the public half"
THIS_ONLY_WORKS_WHILE = "This only works while your agent holds the key. ssh wants the private one, without .pub."
KEY_IS_OPEN_TO_OTHERS = "key {value} is open to others"
OTHER_USERS_ON_THIS_MACHINE_HAVE = "Other users on this machine have access to the file, so ssh refuses to use it. f does the same as: chmod 600 {value}"
FILES_PERMISSIONS_DONT_LET = "The file's permissions don't let you. Run: chmod 600 {value}"
FILE_BELONGS_TO_SOMEONE_ELSE = "The file belongs to someone else, so ssh skips it."
KEY_CANT_BE_READ = "key {value} can't be read"
KEY_IS_DAMAGED = "key {value} is damaged"
SSH_FILLS_IN_NAME = "ssh fills in ${NAME} from your shell's variables, and gives up here because "
THERES_NO_NAME = "there's no name in it."
IS_MISSING = "the } is missing."
VARIABLE_ISNT_SET = "The variable {unset} isn't set in this terminal. Since OpenSSH 8.4 ssh doesn't connect at all then. It won't just skip this."
CHANGES_IT = "changes it to {better}"
CHANGED_TO = "Changed to {better}"
LETS_ONLY_YOU_READ = "lets only you read it"
ONLY_OFFERS_CHOSEN_KEYS = "only offers chosen keys, but none is chosen"
IS_ON_NO_KEY = "{label} is on, no key is set and ~/.ssh has none with a standard name, so ssh has nothing to offer. Press Enter to pick a key."
HAS_THAT_SSH_DOESNT_KNOW = "{label} has a %{wrong} that ssh doesn't know"
SSH_FILLS_IN_EVERY_ITSELF = "ssh fills in every % itself, and gives up on one it doesn't know. Write %% for a % that's meant as it is. It knows {tokens}."
WRITES_THERE = "writes %% there"
SSH_LEAVES_THAT_ALONE_NOW = "ssh leaves that % alone now"
JUMPS_THROUGH_HOST_CALLED_NONE = "jumps through a host called none"
SSH_ONLY_TAKES_NONE = "ssh only takes none for no jump host if there's nothing else on the line, no quotes and no comment either."
PUTS_NONE_ON_LINE = "puts none on a line of its own"
CONNECTS_DIRECTLY_NOW = "Connects directly now"
HAS_QUOTES_AROUND_SEVERAL_JUMP = "has quotes around several jump hosts"
SSH_TAKES_LIST_APART = "ssh takes the list apart at the commas and leaves half a pair of quotes in each command, so it can't connect."
JUMPS_THROUGH_WHICH_ISNT = "jumps through {hop}, which isn't in your list"
SSH_WILL_LOOK_UP = "ssh will look up {hop} as an address. If it isn't one, press Enter to pick a host."
JUMP_IN_CIRCLE = "jump in a circle: {ring}"
EACH_ONE = "Each one needs another to be reached, so none of them can. One has to connect directly: set its Jump through to none"
AND_UNSET_ITS_PROXY_COMMAND = " and unset its Proxy command."
MAKES_CONNECT_DIRECTLY = "makes {name} connect directly"
NAME_CONNECTS_DIRECTLY_NOW = "{name} connects directly now"
SSH_GIVES_UP = "ssh gives up on that, and on every host behind it. "
SSH_STARTS_ANOTHER_SSH = "ssh starts another ssh to get there, and that one another, without end. "
UNSET_HERE_OR_PICK = "Unset {which} here, or pick another host."
ON_LINE_SETS = "{block} on line {lines} sets it for {name} too. Exclude it there with !{name2}."
ON_LINE_SETS_IT = "{block} on line {lines} sets it for {name} too."
ADD_HOST_CALLED_ABOVE = " Add a host called {name} above it, with Jump through set to none."
WANTS_PORT_THATS_TAKEN = "{line} wants a port that's taken"
ON_LINE_IS_FOR_SAME = "{other} on line {lines} is for the same one, so only one of them can work."
INCLUDE_ONLY_COUNTS = "Include {arg} only counts for {around}"
IT_BELONGS_TO_HOST_ABOVE = "It belongs to the host above it. A blank line doesn't end that. So {lost} never get{s} what's in there. Move the line to the top of the file, above the first host."
MOVES_IT_TO_TOP = "moves it to the top"
MOVED_TO_TOP = "Moved to the top"
INCLUDE_FINDS_NO_FILE = "Include {arg} finds no file"
SSH_SKIPS = "ssh skips it."
ISNT_SET = " {unset} isn't set."
THIS_SSH_DOESNT_FILL = " This ssh doesn't fill in ${NAME} here. It looks for a file with that in its name. Write out the path. A ~ works."
WITHOUT_OR_IN_FRONT = " Without a / or ~ in front it looks in {ssh_dir}, not next to this file."
DOES_NOTHING = "{label} does nothing"
SHARING_ALSO_NEEDS_SHARED = "Sharing also needs a Shared socket path, and none is set."
SETS_IT = "sets it to {socket}"
SHARED_SOCKET_PATH_IS_NOW = "Shared socket path is now {socket}"
FOLDER_DOESNT_EXIST = "folder {folder} doesn't exist"
SHARED_CONNECTIONS_PUT_THEIR = "Shared connections put their socket there. Without the folder ssh quits right after logging in. Run: mkdir -m 700 {folder}"
GETS_TOO_LONG = "{label} gets too long for {long}"
THERES_ROOM_FOR_CHARACTERS = "There's room for {socket_room} characters here, because ssh puts {socket_extra} of its own behind them. With more it quits right after logging in."
DIFFERENT_SHARE_ONE_SOCKET = "different {users_hosts} share one socket"
USERS = "users"
HOSTS = "hosts"
IS_SAME_FOR_EACH = "{label} {value} is the same for each, so while you're connected to one, connecting to another gets you the first one again. {tells} makes it different for each."
IT_COUNTS_MISSED_KEEPALIVE = "It counts missed keepalive checks, and those are off. Set Keepalive interval too, 30 for example."
NEVER_RUNS = "{label} never runs"
SSH_ONLY_RUNS = "ssh only runs it if PermitLocalCommand is yes, and that's off. Turn it on if you want this command to run every time you connect."
CONNECTS_EVEN_IF_SERVERS = "connects even if the server's identity changed"
IS_SO_YOU_WONT_NOTICE = "{label} is {loose}, so you won't notice someone posing as the server. accept-new doesn't ask about new servers either, but refuses a changed one."
CHANGES_IT_TO_ACCEPT_NEW = "changes it to accept-new"
CHANGED_TO_ACCEPT_NEW = "Changed to accept-new"
IS_NEITHER_YES_NOR = "{line} is neither yes nor no"
SSH_TAKES_ANYTHING_ELSE = "ssh takes anything else for the path of an agent's socket, and looks for it in the folder it's started from. For a socket, write the full path."
TURNS_IT_OFF = "turns it off"
IS_OFF_NOW = "{label} is off now"
LENDS_YOUR_KEYS_TO_EVERY = "lends your keys to every host"
IS_ON = "{label} is on for all of them. Whoever has root on any one can log in elsewhere as you while you're connected. Unset it here and turn it on just for hosts that need it."
HAVE_EXACTLY_SAME_SETTINGS = "have exactly the same settings"
DID_YOU_COPY = "Did you copy one and forget to change it? If they're meant to be the same server, one host can have several aliases."
THIS_SSH_IS_TOO_OLD = "This ssh is too old to know that none means no jump host here. ProxyCommand none does the same, and it knows that one."
CHANGES_IT_TO_PROXYCOMMAND = "changes it to ProxyCommand none"
SET_PROXY_COMMAND_TO_NONE = "Set Proxy command to none instead"
IS_NO_LONGER_SUPPORTED = "{name} is no longer supported"
SSH_IGNORES_IT_AND_COMPLAINS = "ssh ignores it, and complains about it whenever it reads the config."
REMOVES_IT = "removes it"
REMOVED_NAME = "Removed {name}"
THEIR_IS_IGNORED = "their {label} is ignored"
IN_ALREADY_SETS_ON_LINE = "{where} in {name_of} already sets {wins} on line {n}. ssh reads that file first there, and uses the first value it finds."

# why it didn't connect
M_AGENT = "{m} (agent)"
NOTHING_MORE_FOR_SECONDS = "Nothing more after {probe_wait} seconds."
ADDRESS_PORT_PORT = "{address} port {port}"
FROM_VIA = "from {via}"
FROM_HERE = "from here"
YOUR_NETWORK = "Your network"
ARE_YOU_ONLINE = "Are you online, and on the VPN if this server needs one? Try another host."
CHECK_IT_FOR_TYPOS = "Check it for typos. It may also have changed since you set it."
IT_TRIED_PORT_SERVERS = "It tried port {port}. Servers that don't use 22 usually say so in their instructions."
SHARED_SOCKET_PATH = "The shared socket path for {host} is too long"
SSH_QUITS_BEFORE_IT_EVEN = "ssh quits before it even connects. {socket} sshcfg tried without it just now, and got in."
SHARED_SOCKET_PATH_2 = "Shared socket path"
IS_SHORT_WHATEVER_HOST = "{socket} is short, whatever the host is called. The folder has to be there."
LETS_YOU_IN_BUT_CONNECTION = "{host} lets you in, but the connection can't be shared"
SSH_QUITS_AFTER_LOGIN = "ssh quits after the login if it can't put the socket for that where the config says. {socket}"
SHARE_CONNECTIONS = "Share connections"
OR_DONT_SHARE_THEM_THEN = "Or don't share them, then the path doesn't matter."
LETS_YOU_IN_NOW = "{host} lets you in now"
THIS_TIME_SSH_GOT = "This time ssh got in, and left again. So it was temporary, or the connection broke after logging in."
TRY_AGAIN = "Try again"
GO_BACK_WITH_ESC = "Go back to the list with Esc and press Enter on the host."
KEEPALIVE_INTERVAL = "Keepalive interval"
IF_IT_BREAKS_OFF_AFTER = "If it breaks off after a while, something on the way drops quiet connections. 60 seconds or so here prevents that."
REMOTE_COMMAND = "Remote command"
IF_IT_ENDS_RIGHT_AWAY = "If it ends right away, the login works but this command may fail there."
IF_IT_ENDS_RIGHT_AWAY_2 = "If it ends right away"
THEN_LOGIN_WORKS_BUT_SHELL = "Then the login works, but the shell on the server fails to start. Its admin can look at why."
REQUIRE_FORWARDS = "Require forwards"
SSH_GIVES_UP_IF = "ssh gives up if it can't set up a forward, for example because the port is in use by another session. This try left the forwards out."
SSH_REJECTS_SAVED_CONFIG = "ssh rejects the saved config"
IT_HAS_TO_BE_FIXED = "It has to be fixed before ssh connects to anything."
LOOK_AT_PROBLEMS = "Look at the problems"
GO_BACK_WITH_ESC_AND = "Go back with Esc and press p in the list."
HAS_NO_ADDRESS = "{host} has no address"
NONE_IS_SET_SO_SSH = "None is set, so ssh looked for a machine that's really called {host}, and found none."
FILL_IN_SERVERS_NAME = "Fill in the server's name or IP address."
CANT_FIND = "Can't find {address}"
LOOKING_UP_THAT_NAME_GAVE = "Looking up that name {asker} gave nothing. It's misspelled, gone, or only known on another network."
SSH_STUMBLES_OVER_IN_CONFIG = "ssh gives up on a {split} in the config"
IT_FILLS_SOMETHING = "It fills something in for a %, and doesn't know that one. A % that's part of a name is written %%."
PRIVATE_KEYS = "Private keys"
IS_IT_IN_NAME = "Is it in the name of a key? Pick the key again, and sshcfg writes it right."
CONFIG_USES_VARIABLE_THAT_ISNT = "The config uses a variable that isn't set"
SSH_FILLS_IN_NAME_FROM = "ssh fills in ${NAME} from your shell's variables. Without that one it doesn't connect at all."
IS_IT_IN_PATH = "Is it in the path of a key? Write that out, or set the variable before you start sshcfg."
REFUSES_CONNECTIONS_ON_PORT = "{host} refuses connections on port {port}"
SOMETHING_AT_ANSWERED = "Something at {address} answered, but no ssh server is listening on that port."
IF_IT_JUST_STARTED_WAIT = "If it just started, wait a minute. Otherwise the ssh service may be off, and someone with another way in has to start it."
SOMETHING_ANSWERS_ON_PORT = "Something answers on port {port}, but not like ssh"
TAKES_CONNECTION_AND_THEN = "{spot} takes the connection and then stays silent. An ssh server would say hello."
IF_PORT_IS_RIGHT = "If the port is right, its ssh service may be stuck or overloaded."
NO_ANSWER = "No answer from {host}"
NOTHING_CAME_BACK_FROM_MACHINE = "Nothing came back from {spot}. The machine is off, the address is wrong, or a firewall drops it."
SOME_SERVERS_CAN_ONLY_BE = "Some servers can only be reached through another one. If this is one, pick that here."
CONNECT_TIMEOUT = "Connect timeout"
SSH_STOPS_WAITING_AFTER = "ssh stops waiting after this many seconds. Too few for a slow connection?"
NO_WAY_TO_GET = "No way to get to {host}"
THERES_NO_PATH = "There's no path to {address} {asker}. That's the network. ssh didn't get to talk to the server."
IF_ITS_IN_PRIVATE_NETWORK = "If it's in a private network, a server that's in there too can take you to it."
NOT_ALLOWED_TO_CONNECT = "Not allowed to connect to {address}"
CONNECTION_WAS_STOPPED = "The connection was stopped on this machine, before it reached the server. Usually by a firewall."
YOUR_FIREWALL = "Your firewall"
LOOK_FOR_FIREWALL_OR_SECURITY = "Look for a firewall or security program that blocks ssh or this port."
DOESNT_PASS_CONNECTIONS = "{via} doesn't pass connections on"
YOU_CAN_LOG = "You can log in to {via}, but it isn't set up as a way to get to {host}."
PICK_ANOTHER_SERVER_TO_GO = "Pick another server to go through."
ADMIN_OF = "The admin of {via}"
THEY_CAN_ALLOW = "They can allow it with AllowTcpForwarding in the server's settings."
YOUR_KEY_FILE_IS_OPEN = "Your key file is open to others"
OTHER_USERS_ON_THIS_MACHINE_HAVE_ACCESS = "Other users on this machine have access to {it}, so ssh refuses to use it."
CLOSE_IT = "Close it"
K_IN_LIST_SHOWS = "K in the list shows your keys, and f there takes it away."
OR_RUN_CHMOD_600 = " Or run: chmod 600 {path}"
OR_PICK_ANOTHER_KEY = "Or pick another key."
TOO_MANY_WRONG_KEYS = "Too many wrong keys for {host}"
N_1_KEY = "1 key"
OFFERED_KEYS = "{offered} keys"
SEVERAL = "several"
SSH_OFFERED_AND_SERVER_HUNG = "ssh offered {many} and the server hung up before the right one's turn. Your agent's keys go first, unless the host is limited to its own."
PICK_ONE_KEY = "Pick the one key that's for this server."
ONLY_OFFER_THESE_KEYS = "Only offer these keys"
TURN_THIS_ON_SO_SSH = "Turn this on, so ssh skips the others your agent has."
SHOWS_DIFFERENT_KEY_THAN = "{host} shows a different key than before"
HARMLESS_SERVER = "Harmless: the server was reinstalled, or its address now belongs to another machine."
DANGEROUS_SOMEONE_SITS = "Dangerous: someone sits in between and would see everything, your password too."
SSH_REMEMBERS_ANOTHER_KEY = "ssh remembers another key in {known}, line {known2}."
FORGET_OLD_KEY = "Forget the old key"
ONLY_ONCE_YOU_KNOW_NEW = "Only once you know the new one is right. "
ASK_FIRST = "Ask first"
DONT_CONNECT_UNTIL_YOU_KNOW = "Don't connect until you know why. Ask whoever runs the server if the key changed, and compare: "
SSH_SHOWS_NEW = "ssh shows the new one."
OLD_KEY = "The old key"
SSHCFG_CANT_TELL_FOR_SURE = "sshcfg can't tell for sure which one it is. ssh names the file and the line when you connect. Only remove it once you know the new one is right."
SHOWS_KEY_THAT_WAS_REVOKED = "{host} shows a key that was revoked"
YOUR_KNOWN_HOSTS_FILES = "Your known hosts files or RevokedHostKeys say this key must never be trusted again, usually because it was stolen."
ASK_ADMIN = "Ask the admin"
DONT_WORK_AROUND = "Don't work around this one. They have to give the server a new key."
SSH_CANT_READ_LIST = "ssh can't read the list of revoked keys"
REVOKEDHOSTKEYS_NAMES_FILE = "RevokedHostKeys names a file that ssh can't use, and then it doesn't trust any server."
PUT_FILE_BACK = "Put the file back where this says, or take it out."
ISNT_KNOWN_HOST_YET = "{host} isn't a known host yet"
FIRST_TIME_SSH_SHOWS_SERVERS = "The first time, ssh shows the server's key so you can check that it's the right machine. "
UNKNOWN_HOST_KEYS_IS_SET = "Unknown host keys is set to yes, so ssh refuses instead of asking."
CONFIG_KEEPS_SSH_FROM_ASKING = "The config keeps ssh from asking, with BatchMode, so it refuses."
IT_ONLY_GOES = "It only goes on if you type yes."
CHECK_KEY = "Check the key"
COMPARE_THIS_WITH_WHAT_SERVERS = "Compare this with what the server's admin or hosting page says: "
SSH_SHOWS = "ssh shows it when you connect."
IF_ITS_SAME_CONNECT_AGAIN = " If it's the same, connect again and type yes."
UNKNOWN_HOST_KEYS = "Unknown host keys"
SET_IT_TO_ASK = "Set it to ask, and ssh lets you decide."
ACCEPT_NEW_TAKES_NEW_KEYS = "accept-new takes new keys without asking and still stops for changed ones."
TAKE_THIS_OUT_AND_SSH = "Take this out, and ssh asks."
HAS_NOTHING_CONFIG_ALLOWS = "{host} has nothing the config allows"
SSH_AND_SERVER_SHARE = "ssh and the server share no {what}, because the config limits what ssh may use. The server has: {offer}."
SSH_SAID = "ssh said: {said}"
ENTER_ADDS_WHICH_SSH_USES = "Enter adds {algorithm}, which ssh uses by itself if the config doesn't say otherwise."
ONLY_SPEAKS_OLDER_SSH = "{host} only speaks older ssh"
YOUR_SSH_AND_SERVER_SHARE = "Your ssh and the server share no {what}. The server has: {offer}."
ENTER_ADDS_ON_TOP = "Enter adds {algorithm}, on top of what ssh allows anyway. It's weaker than what ssh uses today, so only for this host."
YOUR_SSH_CANT_DO_ANY = "Your ssh can't do any of these anymore."
REAL_FIX_IS_NEWER_SSH = "The real fix is a newer ssh server there."
PROXY_COMMAND_FOR_DOESNT_WORK = "The proxy command for {host} doesn't work"
SSH_RUNS_IT_TO_GET = "ssh runs it to get to the server: {command}"
THERES_NO_PROGRAM_CALLED_HERE = "There's no program called {program} here."
ITS_STILL_RUNNING = "It's still running, but no server answered."
IT_ENDED_BEFORE_SERVER = "It ended before a server answered."
INSTALL_WHAT = "Install what it needs, or fix the command. To test it, run it in a terminal: an ssh server greets you with SSH-2.0."
COMMAND_GETS_THIS_ADDRESS = "The command gets this address, with the port."
NETWORK_INTERFACE = "network interface {m}"
ADDRESS_M = "address {m}"
THIS_MACHINE_HAS_NO_NOW = "This machine has no {what} now"
CONFIG_TELLS_SSH_TO_CONNECT = "The config tells ssh to connect from there, so it can't even start to connect to {host}."
BIND_ADDRESS = "Bind address"
UNSET_IT_OR_FILL = "Unset it, or fill in one this machine has now. On a VPN it may only be there while that's up."
IS_VPN_OR_CABLE = "Is the VPN or the cable it belongs to connected?"
THATS_NO_SSH_SERVER = "That's no ssh server on port {port}"
SOMETHING_ELSE_ANSWERS_AT_WEB = "Something else answers at {spot}, a web server for example."
PROXY_COMMAND_FOR_DOESNT_LEAD = "The proxy command for {host} doesn't lead to an ssh server"
WHAT_COMES_OUT = "What comes out of it isn't what an ssh server says."
IT_MAY_PRINT_TEXT = "It may print text of its own, or connect to something else. To test it, run it in a terminal: an ssh server greets you with SSH-2.0."
HUNG_UP_BEFORE_LOGIN = "{host} hung up before the login"
IT_ANSWERED_AND_CLOSED = "It answered and closed the connection right away. Servers do that to addresses they've blocked, for example after many failed logins, and when they're overloaded."
WAIT_BIT = "Wait a bit"
BLOCKS_AFTER_FAILED_LOGINS = "Blocks after failed logins usually end by themselves within the hour. Trying again makes them longer."
STOPPED_ANSWERING = "{host} stopped answering"
CONNECTION_WAS_MADE_THEN = "The connection was made, then nothing more came. Your agent or a security key may be waiting for you to approve, or the server or network is stuck."
LOOK_AROUND = "Look around"
IS_WINDOW_ASKING_TO_USE = "Is a window asking to use a key, or a security key blinking?"
CANT_TELL_WHATS_WRONG = "Can't tell what's wrong with {host}"
SSH_GAVE_UP_FOR_REASON = "ssh gave up, for a reason sshcfg doesn't know."
WHAT_SSH_SAYS = "What ssh says"
SEARCH_FOR_MESSAGE_OR_ASK = "Search for the message, or ask whoever runs the server."
SSH_GOT_INTO_BUT_COULDNT = "ssh got into {via}, but couldn't get from there to {host}. The address has to work on {via2}."
THIS_IS_JUMP_HOST = "This is a jump host on the way to {target}"
SO_SSH_NEVER_GOT = ", so ssh never got that far."
NONE_IS_SET_SO_SSH_TRIED = "None is set, so ssh tried {user}, your name on this machine. "
SSH_TRIED = "ssh tried {user}. "
IS_THAT_YOUR_NAME = "Is that your name on the server? Cloud machines often want ubuntu, ec2-user, admin or root."
GITHUB_GITLAB_AND_LIKE_WANT = "GitHub, GitLab and the like want git here, whoever you are. They tell you apart by your key."
ON_GITHUB_GITLAB = "On GitHub, GitLab and the like, add it to the SSH keys in your account's settings. "
PICK_KEY = "Pick the key that's for this server."
DOESNT_LET = "{host} doesn't let {user} in"
LETS_NOBODY = "{host} lets nobody in"
SERVER_TAKES_NO_WAY = "The server takes no way of logging in at all, no key and no password."
WHOEVER_RUNS_IT_HAS = "Whoever runs it has to allow one, with PubkeyAuthentication for example."
CONFIG_NAMES_WRONG_HALF = "The config names the wrong half of your key for {host}"
IS_PUBLIC_HALF = "{public} is the public half, the one for the server. ssh needs the private one here, {private}, unless your agent holds it."
PICK_INSTEAD = "Pick {private} instead."
WANTS_MORE_THAN = "{host} wants more than {first}"
YOUR_KEY = "your key"
YOUR_TICKET = "your Kerberos ticket"
THIS_MACHINES_KEY = "this machine's own key"
SERVER_TOOK_YOUR_KEY = "The server took {first}, and then wants a password or code as well. The config tells ssh not to use one."
TAKE_THIS_OUT_AND_SSH_ASKS = "Take this out, and ssh asks for it."
SERVER_TOOK_YOUR_KEY_AND = "The server took {first}, and then wants "
SERVER_TOOK_YOUR_KEY_AND_THEN = "The server took {first}, and then wants a password or code as well. ssh asks for that when you connect. If you typed one, it was wrong."
CONNECT_AND_TYPE = "Connect, and type what it asks for."
YOUR_KEY_FOR_DIDNT_SIGN = "Your key for {host} didn't sign"
SERVER_KNOWS_KEY_BUT_LOGGING = "The server knows the key, but logging in takes a signature, and your agent or security key wouldn't make one: {unsigned}."
LOOK_FOR_WINDOW_OR_BLINKING = "Look for a window or a blinking key that asks you to approve."
YOUR_AGENT = "Your agent"
IT_MAY_BE_LOCKED = "It may be locked, or hold a key it can't use anymore. K in the list shows its keys, and ssh-add adds one again."
SSH_KEYGEN_Y_F_NEW = "ssh-keygen -y -f {key} > {key2}.new && mv {key3}.new {key4}.pub"
SSH_CANT_USE_KEY_KNOWS = "ssh can't use the key {host} knows"
SERVER_TAKES_PUB = "The server takes {key}.pub, but "
THATS_NOT_PUBLIC_HALF = "that's not the public half of the key next to it. ssh offers the one and can't sign with the other."
PRIVATE_HALF_ISNT_THERE = "the private half isn't there, and no agent ssh asked has it."
SSH_CANT_READ_PRIVATE_HALF = "ssh can't read the private half."
PUB_FILE = "The .pub file"
SERVER_NEEDS_RIGHT = "The server needs the right one for the key. "
THIS_MAKES = "This makes it: {make}"
SSH_KEYGEN_Y_MAKES = "ssh-keygen -y makes it from the private key."
IF_PASSWORD_MANAGER = "If a password manager or another agent holds it, check that it's running and unlocked. Agent socket says which one ssh asks."
KEY_FILE = "The key file"
IT_MAY_HAVE_BEEN_CUT = "It may have been cut off or changed when it was copied. Get it again from where you have it."
KEYS_ARE_TURNED_OFF = "Keys are turned off for {host}"
CONFIG_TELLS_SSH = "The config tells ssh not to use any, and the server takes them."
TAKE_THIS_OUT_AND_SSH_OFFERS = "Take this out, and ssh offers your keys again."
KEY_FOR_NEEDS_ITS_PASSPHRASE = "The key for {host} needs its passphrase"
SERVER_MAY_WELL_TAKE = "The server may well take {locked}, but only you can unlock it. If you typed the passphrase, it was wrong."
SSH_ASKS_FOR_PASSPHRASE = "ssh asks for the passphrase when you connect. If you've forgotten it, you need a new key."
SERVER_MAY_WELL_TAKE_BUT = "The server may well take {locked}, but the config keeps ssh from asking for the passphrase, with BatchMode."
TAKE_THIS_OUT_AND_SSH_ASKS_OR = "Take this out, and ssh asks. Or add the key to your agent first, with ssh-add."
IT_DIDNT_TAKE_KEY_SSH = "It didn't take {any_of}the key{s} ssh offered: {offered}."
ANY_OF = "any of "
INSTALL_YOUR_KEY = "Install your key"
SERVER_MAY_NOT_KNOW = "The server may not know your key yet. This puts the public half there, if you can still log in with a password."
ON_SERVER_2 = "On the server"
PUBLIC_HALF_OF_YOUR_KEY = "The public half of your key has to be in ~/.ssh/authorized_keys there."
PUBLIC_HALF_OF_YOUR_KEY_HAS = "The public half of your key has to be in ~/.ssh/authorized_keys there. The server takes no passwords, so ask whoever runs it."
SSH_HAD_NO_KEY = "ssh had no key to offer."
NO_KEY_IS_SET = "No key is set, and ssh found none under its standard names or in your agent."
NOT_THERE = "Not there: {missing}."
SSH_CANT_READ_IT_ISNT = "ssh can't read {unusable}. It isn't a private key, or it's damaged."
SSH_DOESNT_USE_THAT_RSA = "ssh doesn't use {short}. That RSA key is too short. {short_rsa}"
ALLOW_SHORTER_KEYS_HERE = "Allow shorter keys here, or better make a new one."
NEW_KEY_2 = "A new key"
N_UNDER_K_IN_LIST = "n under K in the list makes one."
THERES_CERTIFICATE_BUT_SSH_HAS = "There's a certificate, {lonely}, but ssh has no key that goes with it. The key itself is missing, or your agent should have it."
SSH_LEFT_OUT_RSA_KEY = "ssh left out an RSA key, because this server takes none of those. It needs another kind, like Ed25519."
SSH_LEFT_OUT_RSA_KEY_BECAUSE = "ssh left out an RSA key, because it and this server agree on no signature for it."
KEY_SIGNATURES = "Key signatures"
ENTER_ADDS_SSH_RSA_WHICH = "Enter adds ssh-rsa, which old servers need for RSA keys. It's weaker, so only for this host."
SSH_LEFT_OUT_KEY = "ssh left out a key of the kind {barred}, because Key signatures doesn't allow it."
THIS_NEEDS_BUT_LIST = "This needs {add}, but sshcfg can't just add that to what the host has now. Enter opens the setting."
ENTER_ADDS_SO_SSH = "Enter adds {add}, so ssh can use that key."
SERVER_TAKES_PASSWORD_TOO = "The server takes a password too, but the config tells ssh not to use one."
SERVER_ONLY_TAKES_PASSWORD = "The server only takes a password, and the config tells ssh not to use one."
TAKE_THIS_OUT = "Take this out if you log in there with a password."
THIS_SERVER_DOESNT_TAKE_KEYS = "This server doesn't take keys, only a password. So that was wrong, or the user is."
IT_ALSO_TAKES_PASSWORD = "It also takes a password. If you typed one, it was wrong or isn't for this user."
SSH_THEN_WONT_CONNECT_UNTIL = "ssh then won't connect until the new key is in there, Unknown host keys is set to yes."
SSH_THEN_TAKES_NEXT_KEY = "ssh then takes the next key it sees without asking, Unknown host keys is set to {strict}."
SSH_THEN_SHOWS_NEW = "ssh then shows the new one and asks."
SSH_KEYGEN_DIDNT_FINISH = "ssh-keygen didn't finish"

# testing hosts
CONNECTION_REFUSED = "connection refused"
MACHINE_IS_THERE_BUT_NOTHING = "The machine is there, but nothing listens on port {port}. ssh may not be running, or it uses another port."
TIMED_OUT = "timed out"
MACHINE_MAY_BE_OFF_ADDRESS = "The machine may be off, the address wrong, or a firewall in between."
NO_WAY_TO_GET_THERE = "no way to get there"
CHECK_ADDRESS_AND_THAT_YOURE = "Check the address, and that you're on the right network or VPN."
NAME_NOT_FOUND = "name not found"
CHECK_ADDRESS_AND_PORT = "Check the address and port."
IS_CHARACTERS_LONG_AND_SSH = "{path} is {fsencode} characters long, and ssh gives up at {room}."
FOLDER_FOLDER_DOESNT_EXIST = "The folder {folder} doesn't exist."
YOU_CANT_WRITE_TO_FOLDER = "You can't write to the folder {folder}."
IS_CHARACTERS_LONG = "{path} is {size} characters long, and only {most} fit."
JUMP_HOST = "jump host "
CONFIG_KEEPS_SSH_FROM_ASKING_ANYTHING = "{why} The config keeps ssh from asking anything, with BatchMode."
KEY_REVOKED = "{whose}key revoked"
HOST_PART = "host "
SERVERS_KEY_IS_ON_LIST = "The server's key is on a list of ones not to trust anymore. Don't connect before you've asked whoever runs it."
OLD_ONE_IS_IN_LINE = " The old one is in {m}, line {m2}."
KEY_CHANGED = "{whose}key changed"
THIS_ISNT_KEY_SERVER_HAD = "This isn't the key the server had before. It may have been set up again, or something else is answering in its place. Ask whoever runs it first.{at}"
ENTER_LOOKS_CLOSER = " Enter looks closer and can forget the old one."
CANT_CHECK_ITS_KEY = "{whose}can't check its key"
REVOKEDHOSTKEYS_NAMES_FILE_THAT = "RevokedHostKeys names a file that ssh can't read, and then it trusts no server at all. Put the file back, or take that option out."
JUMP_HOST_2 = "the jump host"
JUMP_HOST_NOT_REACHABLE = "jump host not reachable, not allowed"
LETS_YOU_IN_BUT_DOESNT = "{via} lets you in, but doesn't let you go on to {name}. Ask whoever runs it."
JUMP_HOST_NOT_REACHABLE_SHORT = "jump host not reachable, {short}"
WORKS_BUT_CANT_GET = "{via} works, but can't get to the next one, {name}. {why}"
NOT_REACHABLE_FROM_NOT_ALLOWED = "not reachable from {via}, not allowed"
LETS_YOU_IN_BUT_DOESNT_LET = "{via} lets you in, but doesn't let you go on to this host. Ask whoever runs it."
NOT_REACHABLE = "not reachable from {via}, {short}"
WORKS_BUT_CANT_GET_TO = "{via} works, but can't get to this host. {why}"
JUMP_HOST_3 = "a jump host"
NOT_REACHABLE_FROM = "not reachable from {via}"
SHARED_CONNECTION_TO_WORKS = "The shared connection to {via} works, but there's no getting from there to {this_host_the_next_one}. ssh doesn't say why. Check the address and port, {values} port {port}. They have to work from {via2}, and it has to allow that."
THIS_HOST = "this host"
NEXT_ONE = "the next one"
WHOSE_NAME_NOT_FOUND = "{whose}name not found"
THERES_NO_ADDRESS_FOR_CHECK = "There's no address for {m}. Check the spelling, and that you're on the right network or VPN."
CANT_CONNECT_FROM_THERE = "{whose}can't connect from there"
CONFIG_TELLS_SSH_TO_CONNECT_FROM = "The config tells ssh to connect from {m}, and this machine doesn't have that now."
WHOSE_NOT_REACHABLE_SHORT = "{whose}not reachable, {short}"
NAMED_PORT_M_M2 = "{named}, port {m}: {m2}. {why}"
KEY_UNKNOWN = "{whose}key unknown"
ANSWERS_BUT_SSH_DOESNT_KNOW = "The {whose}answers, but ssh doesn't know its key yet. Unknown host keys is set to yes"
SERVER_PART = "server "
THERE = " there"
SO_SSH_REFUSES_INSTEAD = ", so ssh refuses instead of asking. Set it to ask to see the key."
KEY_UNKNOWN_2 = "key unknown"
HOST_KEY_UNKNOWN = "host key unknown"
ITS_SHOWN = " It's {shown}"
ANSWERS_BUT_SSH_DOESNT_KNOW_ITS = "The {whose}answers, but ssh doesn't know its key yet."
ITS_CERTIFICATE_DOESNT_COUNT = " Its certificate doesn't count: {bad}."
CONNECTING_ADDS_IT_WITHOUT = "{why} Connecting adds it without asking. That's how it's set up here.{its}"
CONNECT_TO_SEE_KEY = "Connect to see the key and say if it's the right one.{its}"
PRIVATE_HALF_ISNT_THERE_AND = "the private half isn't there and your agent doesn't have it"
THATS_NOT_PUBLIC_HALF_OF = "that's not the public half of the key next to it"
LETS_NOBODY_IN = "{whose}lets nobody in"
TAKES_NO_WAY_OF_LOGGING = "{the_server} takes no way of logging in at all. Whoever runs it has to change that."
JUMP_HOST_NAMED = "The jump host {named}"
SSH_COULDNT_USE = " ssh couldn't use {broken}: {broken2}."
SIGNING_WITH_KEY_FAILED = " Signing with the key failed: {failed}."
SSH_DOESNT_USE_THAT_RSA_KEY = " ssh doesn't use {small}. That RSA key is too short. {short_rsa}"
WANTS_PASSWORD_TOO = "{whose}wants a password too"
TOOK_YOUR_KEY_AND_WANTS = "{by} took {first}, and wants a password or code after that. The config tells ssh not to use one, with {iter}."
WANTS_ANOTHER_KEY = "{whose}wants another key"
WHOSE_WANTS_MORE_THAN = "{whose}wants more than your key"
TOOK_YOUR_KEY_AND_THEN = "{by} took {first}, and then wants "
NEEDS_PASSWORD_OR_CODE = "needs a password or code"
TOOK_YOUR_KEY_AND_WANTS_SECOND = "{by} took {first}, and wants a second step after that."
CONNECT_AND_IT_ASKS = "Connect and it asks."
NEEDS_PASSPHRASE = "needs a passphrase"
TAKES_BUT_IT_HAS_PASSPHRASE = "{by} takes {good}, but it has a passphrase."
SSH_ASKS = "ssh asks for that when you connect."
SSH_CANT_TRY_WITHOUT = "ssh can't try {locked} without its passphrase."
IT_ASKS = "It asks for that when you connect."
IT_DIDNT_TAKE = " It didn't take {keys}."
IT_TAKES_PUB = " It takes {k}.pub, but {lack}."
NEEDS_PASSWORD = "{whose}needs a password"
ANSWERS_AND_ASKS_FOR_PASSWORD = "{by} answers, and asks for a password when you connect.{tried}{cant}"
PRIVATE_KEY_MISSING = "{whose}private key missing"
WRONG_PUB_FILE = "{whose}wrong .pub file"
TAKES_PUB = "{by} takes {k}.pub, but {lack}."
JUMP_HOST_DIDNT_LET = "jump host didn't let you in"
TAKES_AND_CONFIG_TELLS_SSH = "{by} takes {off}, and the config tells ssh not to use that, with {iter}. Test or edit it by itself."
JUMP_HOST_REFUSED_YOUR_KEY = "jump host refused your key"
ONLY_TAKES_KEYS_AND_YOURS = "{by} only takes keys, and yours isn't one it knows.{cant} Test or edit it by itself."
KEYS_ARE_TURNED_OFF_2 = "keys are turned off"
SERVER_WANTS_KEY_AND_CONFIG = "The server wants a key, and the config tells ssh not to use any, with {off}."
PASSWORDS_ARE_TURNED_OFF = "passwords are turned off"
SERVER_ONLY_TAKES_PASSWORD_AND = "The server only takes a password, and the config tells ssh not to use one, with {iter}."
KEY_OF_WRONG_KIND = "key of the wrong kind"
SERVER_TAKES_NO_RSA_KEYS = "The server takes no RSA keys at all, so ssh didn't try yours. It needs another kind, like Ed25519."
KEY_LEFT_OUT = "key left out"
SERVER_ONLY_TAKES_KEYS = "The server only takes keys, and "
YOURS_IS_RSA_KEY = "yours is an RSA key it only takes with the old ssh-rsa signature. ssh doesn't use that unless Key signatures allows it."
KEY_SIGNATURES_DOESNT_ALLOW = "Key signatures doesn't allow yours, {barred}, so ssh didn't try it."
IT_WOULD_TAKE_PASSWORD_TOO = " It would take a password too, but the config turns that off."
NONE_OF_THESE = "none of these is one it knows: {keys}"
SSH_HAD_NONE_TO_OFFER = "ssh had none to offer"
KEY_REFUSED = "key refused"
IT_DIDNT_LET = "It didn't let you in: "
YOUR_KEY_CANT_BE_USED = "your key can't be used"
CHECK_KEY_AND_USER_SERVER = ".{cant} Check the key and the user, {values}. The server needs the .pub half."
WHOSE_TOO_MANY_WRONG_KEYS = "{whose}too many wrong keys"
SSH_OFFERED_MORE_KEYS_THAN = "ssh offered more keys than the server puts up with. Pick the right one"
AND_TURN_ON_ONLY_OFFER = ", and turn on Only offer these keys"
SSH_AND_SERVER_HAVE_NOTHING = "ssh and the server have nothing in common there, "
BECAUSE_CONFIG_LIMITS_WHAT_SSH = "because the config limits what ssh may use. ssh by itself would do. "
USUALLY_BECAUSE_ONE_IS_LOT = "usually because one is a lot older. "
SERVER_OFFERS = "The server offers {m}."
PROXY_COMMAND_IS_RUNNING = "The proxy command is running, but no ssh server answers through it."
WHOSE_TIMED_OUT = "{whose}timed out"
SOMETHING_ACCEPTS_CONNECTION = "Something accepts the connection but doesn't answer like an ssh server. Check the port."
JUMP_HOST_CANT_SHARE = "jump host can't share"
LOGIN_WORKS_BUT_ONLY_WITHOUT = "The login works, but only without shared connections. ssh can't put the socket for {name} where the config says, and quits. {shared}"
SOCKET_PATH_TOO_LONG = "socket path too long"
LOGIN_WOULD_WORK_BUT_SSH = "The login would work, but ssh quits before it connects. {trouble}"
CANT_SHARE_CONNECTION = "can't share the connection"
LOGIN_WORKS_BUT_THEN_SSH = "The login works, but then ssh quits: it can't put the socket for shared connections where the config says. {trouble}"
LOGGED_IN_AS_AT_PORT = "Logged in as {user} at {host}, port {port}"
WITH_KEYS = ", with {keys}"
IT_LEFT_AGAIN_WITHOUT_RUNNING = ". It left again without running anything."
NO_ANSWER_FROM_PORT_THROUGH = "No answer from {host}, port {port}, through {name}. The machine may be off, the address wrong from there, or a firewall in between."
JUMP_HOST_STOPPED_ANSWERING = "jump host stopped answering"
ANSWERED_BUT_LOGGING_IN_GOT = "{name} answered, but logging in got stuck. Your agent or a security key may be waiting for you to approve, or it's busy."
JUMP_HOST_TIMED_OUT = "jump host timed out"
NO_ANSWER_FROM = "No answer from {name}. It may be off, or a firewall is in between."
NOT_SSH_SERVER = "not an ssh server"
SOMETHING_ELSE_ANSWERS_AT_PORT = "Something else answers at {host}, port {port}, a web server for example. It says: {odd}"
WAITS_FOR_YOUR_KEY = "waits for your key"
SERVER_TAKES_BUT_NOTHING = "The server takes {keys}, but nothing confirmed using it. If it's a security key it wants a touch, so connect and do that."
SERVER_ANSWERED_BUT_LOGGING = "The server answered, but logging in took too long. It may be busy."
NO_ANSWER_FROM_PORT_MACHINE = "No answer from {host}, port {port}. The machine may be off, the address wrong, or a firewall in between."
JUMP_HOST_FAILED = "jump host failed"
PROXY_COMMAND_FAILED = "proxy command failed"
HUNG_UP = "hung up"
LET_SSH_THROUGH_BUT_WHATEVER = "{name} let ssh through, but whatever is at {host}, port {port} closed the connection right away. It may be busy, only let some addresses in, or not be an ssh server."
IT_ENDED_BEFORE_SERVER_ANSWERED = "It ended before the server answered{last}."
SERVER_HUNG_UP = "server hung up"
IT_ANSWERED_AND_CLOSED_CONNECTION = "It answered and closed the connection before the login. It may be busy, or only let some addresses in."
SSH_SAYS = "ssh says: {said}."
SSH_ENDED_WITHOUT_REASON = "ssh ended without a reason."
JUMPS_IN_CIRCLE = "jumps in a circle"
CANT_WRITE = "Can't write to {dir}: {strerror}."
CANT_RUN_SSH_WHY = "Can't run ssh: {why}."
SSH_CRASHED_WHEN_IT_SHOULD = "ssh crashed when it should read the config."
SSH_TOOK_TOO_LONG_TO = "ssh took too long to read the config."
CONFIG_RUNS_COMMANDS_NOW = "The config runs commands now, with Match exec. t tests it again and asks about that first."
SSH_WONT_CONNECT = "ssh won't connect like that. Set Jump through to none on the last one in the circle."
SSH_REFUSES_NAME = "ssh refuses the name"
THERES_CHARACTER_IN_ALIAS = "There's a character in the alias that ssh doesn't take. Rename it."
STARTS_WITH_DASH = "It starts with -, and ssh doesn't take that. Rename it."
NO_REASON_GIVEN = "no reason given"
SSH_REJECTS_CONFIG = "ssh rejects the config"
YOU_STOPPED_BEFORE = "You stopped before this one was done. t tests it."

# sharing settings between hosts
MATCH_BLOCK_COULD_DECIDE = "A Match block could decide differently for {name}."
WOULD_LOSE = "would lose"
WOULD_GET = "would get"
OTHER_VALUES = "other values"
SAME_ONES_IN_ANOTHER_ORDER = "the same ones in another order"
WOULD_GET_FOR = "{name} would get {how} for {label}."
MATCH_BLOCK_OR_INCLUDE = "A Match block or an Include in between could decide differently for {name}."
WOULD_GET_FROM = "{name} would get {new} from {new2}."
OTHER_NAMES_THAT_MATCH_PART = "other names that match "
MATCH_BLOCK_OR_INCLUDE_COULD = "A Match block or an Include could decide differently for {names}."
HAS_OTHERS_AFTER_IT_SHARED = "{who} has others after it. Shared ones come last, and order counts."
STARTS_WITH = "starts with {start}"
ENDS_WITH = "ends with {end}"
EVERY_NAME = "every name that {both}"
EVERY_NAME_2 = "every name"
EVERY_NAME_THAT_LOOKS = "every name that looks like {pattern}"
ONLY_LEAVES_HOSTS_OUT_SAY = "! only leaves hosts out. Say who's in, too."
TYPE_AT_LEAST_ONE_NAME = "Type at least one name or wildcard."
ALONE_IS_EVERY_HOST = "* alone is every host. That's what Defaults are for, g in the list opens them."
PUT_SPACES_BETWEEN_NAMES = "Put spaces between the names, not commas."
ISNT_IN_YOUR_LIST_ADD = "{lost} isn't in your list. Press a in the list to add it first."
THATS_ONLY_TO_CHANGE = "That's only {patterns}. To change one host, press e on it in the list."

# saving
IS_SYMLINK_AND_SSHCFG_DOESNT = "{at} is a symlink, and sshcfg doesn't follow those as root"
ANOTHER_USER_CAN_CHANGE = "another user can change {theirs}, so sshcfg leaves it alone as root"
ITS_NAME_IS_TOO_LONG = "its name is too long for the working copy and the backups sshcfg makes of it"
NOT_REGULAR_FILE = "not a regular file"
BELONGS_TO_ANOTHER_USER_RUN = "belongs to another user, so run sshcfg as them"
NOT_OURS = "not ours"
HAS_ANOTHER_NAME = "it has a second name, a hard link"
TOO_BIG_FOR_CONFIG = "too big for a config"

# saving several files
NEWER_SSHCFG_WROTE = "a newer sshcfg wrote it"
ITS_DAMAGED = "it's damaged"
EARLIER_SAVE_ISNT_FINISHED = "an earlier save isn't finished. Restart sshcfg to sort it out. If that doesn't help and your files look right, delete {name}"
SOME_FILES_MAY_BE_SAVED = "some files may be saved and others not, and sshcfg can't read them anymore: {strerror}"
ONLY_SOME_FILES_GOT_SAVED = "only some files got saved, and putting them back failed: {strerror}"

# two versions of a config
ADDED_WORD = "Added"
CHANGED = "Changed"
REMOVED_WORD = "Removed"
ORDER_DIFFERS = "The order differs, and that can matter to ssh"
ONLY_LINE_ENDINGS_DIFFER = "Only line endings differ"
ONLY_COMMENTS_OR_EMPTY_LINES = "Only comments or empty lines differ"
LINES_BETWEEN_HOSTS = "the lines between hosts"
GROUP_TITLE = "the group {title}"

# backups
NOW = "now"
FUTURE = "future"
MIN = "min"
WEEK = "week"
SIZE_KB = "{size:.1f} KB"
SIZE_MB = "{size:.1f} MB"
ONLY_ORDER = "only the order"
ONLY_SPACING_OR_COMMENTS = "only spacing or comments"

# finding hosts
N_NAME_S_AGO = "{n} {name}{s} ago"
JUST_NOW = "just now"
ISNT_USED = "isn't used: {strerror}"
IS_FAR_TOO_BIG = "is far too big"
CANT_BE_READ_STRERROR = "can't be read: {strerror}"
IS_DAMAGED = "is damaged"

# installing a key
HOLDS_PRIVATE_KEY_SO_SSHCFG = "holds a private key, so sshcfg won't send it anywhere"
HAS_KEYS = "has {keys} keys in it, and it should be one"
ISNT_PUBLIC_KEY_SO_SSHCFG = "isn't a public key, so sshcfg won't send it anywhere"
ISNT_WHOLE_PART_OF_KEY = "isn't whole, part of the key is missing or there's more behind it"

# interface
SO_SSHCFG_GOES_ON_WITHOUT = "{path} {trouble}, so sshcfg goes on without it."
IT_DOESNT_KEEP_TRACK = "It doesn't keep track of which hosts you use until you turn that on under a comma."
SSH_ONLY_READS = "ssh only reads it for some hosts"
MATCH_BLOCK_INCLUDES = "a Match block includes it"
IT_BELONGS_TO_ANOTHER_USER_2 = "it belongs to another user"
YOU_CANT_WRITE_THERE = "you can't write there"
SSH_WOULD_READ_SSHCFGS_OWN = "ssh would read sshcfg's own files there, through Include {arg}"
THAT_FILE_JUST_CHANGED = "That file just changed on disk, try again."
ITS_FIRST_LINES_SAY = "Its first lines say another program writes this file. That may undo your changes."
CANT_EDIT = "Can't edit {path}: {strerror}"
JUST_CHANGED_ON_DISK = "{path} just changed on disk. This is the new version, try again."
CANT_WRITE_TO_TEMPORARY_FOLDER = "can't write to the temporary folder: {strerror}"

# screens: widgets
NO_INPUT = "no input"
PASTE_NEVER_FINISHED = "The paste never finished, so it was ignored."
CHANGED_ON_DISK = "changed on disk"
CANT_READ_NAME = "can't read {name}"
ERROR_CANT_SAVE = "{errors} error{s}, can't save"
UNSAVED_CHANGES = "unsaved changes"
SSHCFG = " sshcfg"
AND_GONE_MORE = "... and {gone} more"
ENTER_ACCEPT_CTRL_U_CLEAR = "Enter accept  Ctrl-U clear  Esc cancel"
ENTER_SELECT_ESC_SHOW = "Enter select  Esc show all"
ENTER_SELECT = "Enter select  "
FIND = "/ find  "
ESC_CANCEL = "Esc cancel"
USE_FIND = '    Use "{find}"'
NOTHING_HERE_HAS = "Nothing here has \"{meant}\", so this is \"{find}\". Enter again if that's right."

# screens: pressing keys
WHAT_MARKS_MEAN = "What the marks mean"
HELP_WORD = "Help"
ANY_KEY_CLOSES = "Any key closes"
UP_DOWN_SCROLL_OTHER_KEYS = "Up/Down scroll  Other keys close"

# screens: changing things
THAT = "that"
THAT_DIDNT_WORK_NOTHING = "That didn't work, nothing changed: {e!r}"
YOU_CAN_ACCEPT = "You can accept it and fix it later, but not save it like this."
SSH_DOESNT_ACCEPT = "ssh doesn't accept this"
ACCEPT_ANYWAY = "accept anyway"
REVERT_IT = "revert it"
NOTHING_TO_UNDO_HERE_GO = "Nothing to undo here, go back first."
NOTHING_TO_UNDO = "Nothing to undo."
NOTHING_TO_REDO_HERE_GO = "Nothing to redo here, go back first."
NOTHING_TO_REDO = "Nothing to redo."
UNDID_CTRL_R_REDOES = "Undid: {what}{now}. Ctrl-R redoes it.{still_there}"
KEY_FILE_STILL_ON_DISK = " The key file{s_are_is} still on disk."
S_ARE = "s are"
IS = " is"
REDID_U_UNDOES = "Redid: {what}{now}. u undoes it."
NOW_WITH = ", now with {came}"
NOW_WITHOUT = ", now without {went}"
NOW_OPTIONS = ", now {options}"
U_STILL_UNDOES_OLDER_CHANGES = " u still undoes older changes."
NOTHING_CHANGED_SINCE_LAST = "Nothing changed since the last save.{older}"
UNDONE_CTRL_R_REDOES_THEM = "Undone, Ctrl-R redoes them"
NOT_SAVED_YET = "Not saved yet"
WHAT_IT_CHANGED = "What it changed"
YOU_ALSO_UNDID_SAVED_CHANGES = "You also undid saved changes. s in the list shows all a save will change."
NEWEST_FIRST = "Newest first."
MORE_LINES_PRESS_ENTER = "... {help} more lines. Press Enter to see them"
ENTER_SHOW_IT_ALL_B = "Enter show it all  b {which}  u undo  Ctrl-R redo  Esc back"
GO_BACK_TO_BEFORE = "go back to before it"
BRING_IT_BACK = "bring it back"
TARGET_CHANGES = "{target} > Changes"
STEPS_CHANGE = "{steps} change{s}"
CTRL_R_BRINGS_THEM_BACK = "Ctrl-R brings them back one by one, until you change something else."
U_UNDOES_THEM_AGAIN = "u undoes them again one by one."
UNDO_WORD = "Undo"
REDO_WORD = "Redo"
UNDO_2 = "undo"
REDO_2 = "redo"
UNDID_BACK_TO_BEFORE_CTRL = "Undid {count}, back to before: {what}. Ctrl-R redoes."
REDID_UP_TO_U_UNDOES = "Redid {count}, up to: {what}. u undoes."
IN_DEFAULTS = " in Defaults"
IN_MATCH = " in Match {value}"
LINE_N = " (line {n})"
NOTHING_TO_SAVE = "Nothing to save."
FILE_CHANGED_ON_DISK_THOUGH = " The file changed on disk though, s in the list shows how."
CANT_SAVE_TWO_LINKS_LEAD = "Can't save: two links lead to {twice} now, and there are edits for both. Undo the ones through one of them first."
CANT_SAVE_SSH_REJECTS = "Can't save: ssh rejects {text}"
IT_REJECTED_THIS_BEFORE_MAKE = "It rejected this before, make sure it's fixed: "
FILE_ALREADY_HAS_THESE_CHANGES = "The file already has these changes. Nothing to save."
IF_COMPUTER_DIES_HALFWAY = "If the computer dies halfway through this save, ssh may reject the config or miss a host until you start sshcfg again."
IS_WRITE_PROTECTED_SAVING = "{call} is write-protected. Saving replaces it anyway, and it stays write-protected."
SAVE_THESE_CHANGES_TO_FILES = "Save these changes to {todo} files?"
SAVE_THESE_CHANGES = "Save these changes?"
SAVE = "save"
CONFIG_CHANGED_AGAIN_WHILE = "The config changed on disk while you were looking. Nothing got saved. Press s to see it."
CANT_SAVE = "Can't save: {e}."
SAVED_BACKUP = "Saved. Backup: {kept}"
SAVED_FILES_WITH_BACKUP_NEXT = "Saved {todo} files, with a backup next to each."
SAVED_FILES_BACKUP = "Saved {todo} files. Backup: {kept}"
SAVED = "Saved."
IS_GONE = "{what} is gone"
SOMETHING_DELETED_IT_SINCE = "Something deleted it since you opened it."
SAVING_CREATES_IT_AGAIN = "Saving creates it again."
CREATE_IT = "create it"
SOMETHING_ELSE_EDITED_IT_SINCE = "Something else edited it since you opened it."
IF_YOU_OVERWRITE_IT_BACKUP = "If you overwrite it, the backup keeps the other version."
OVERWRITE = "overwrite"
CONFIG_2 = "The config"
CANT_SAVE_FILE_IS_UNCHANGED = "Can't save: {strerror}. The file is unchanged."
QUIT_WITHOUT = "Quit without {halfway}?"
ITS_ONLY_IN_THIS_FORM = "It's only in this form so far."
GO_ON_WITHOUT = "go on without it"
UNSAVED_CHANGES_2 = "Unsaved changes"
QUIT_WITHOUT_SAVING_THEM = "Quit without saving them?"
SAVE_AND_QUIT = "save and quit"
DISCARD_THEM = "discard them"

# screens: leftovers, and other programs changing the config
CHANGED_ON_DISK_SINCE = "{call} changed on disk since you opened it. Go back to the list to see how."
SOMETHING_DELETED_S_CREATES = "Something deleted {call}. s in the list creates it again."
LEFT_LEFT = ", {left} left"
ANOTHER_ONE_HAS_EDITS = "{note} Another sshcfg has unsaved edits to this config. If one saves, the other offers to load that."
CANT_OPEN_UNSAVED_EDITS = "{path} may hold unsaved edits, but sshcfg can't open it: {why}."
IT_BELONGS_TO = "it belongs to {owner}"
OTHERS_HAVE_ACCESS = "other users have access to it"
MAY_HOLD_UNSAVED_EDITS = "{unsure} may hold unsaved edits, or another sshcfg is using it. Can't tell here."
THERE_ARE_MORE_IN_WHICH = "There are more in {missing}, which sshcfg can't get at from here. Without those a host that was moving can get lost."
ALSO_CONTINUING_UNDOES = "also {lost}. Continuing undoes that, other changes stay"
ALSO_CONTINUING_UNDOES_ALL = "also {e}. Continuing undoes all of it. {summary}"
HAS_CHANGED_SINCE = "{name} has changed since, {clash}."
CANT_TELL_IF_CHANGED_SINCE = "Can't tell if {call} changed since. If it did, continuing undoes that."
HAS_CHANGED_SINCE_AND = "{name} has changed since, and that stays."
SSHCFG_ENDED_BEFORE_THESE = "sshcfg ended before these edits were saved."
SOMEBODY = "Somebody"
ANOTHER_SSHCFG_OF_YOURS = "Another sshcfg of yours"
IS_EDITING_IT = "{who} is editing it on {machine}"
IS_EDITING_ON = "{who} is editing {file} on {machine}. You can look around and connect, but not change it until that's done."
TAKE_OVER_EDITING = "Take over editing {file}?"
WAS_EDITING_ON = "{who} was editing it on {machine}, and sshcfg there was last heard from {when}. It may have crashed, or that machine is asleep."
IF_YOU_TAKE_OVER = "If you take over, those edits can't be saved until you're done with yours."
TAKE_OVER = "take over"
CANT_TAKE_OVER = "Can't take over: {strerror}"
TOOK_OVER_WHILE_ASLEEP = "{who} took over editing {file} while this sshcfg was asleep. Your edits are still here, and you can save them once that's done."
UNSAVED_EDITS = "Unsaved edits from {when}{nth}"
CONTINUE = "continue"
THROW_AWAY = "throw away"
NOT_NOW = "not now"
BRINGING_BACK_UNSAVED_EDITS = "bringing back unsaved edits"
YOUR_UNSAVED_EDITS_ARE_BACK = "Your unsaved edits are back. s saves them, u takes them out."
THROW_THEM_AWAY = "Throw them away?"
THIS_CANT_BE_UNDONE = "This can't be undone."
KEEP = "keep"
THREW_OLD_EDITS_AWAY = "Threw the old edits away."
KEPT_THEM_YOU_GET_ASKED = "Kept them. You get asked again next time."
VIEW_CHANGES = "view changes"
CHANGES = "Changes"
SSH_REJECTS_ITS_NEW_OWNER = "ssh rejects its new owner or permissions"
SSH_REJECTS_NEW_VERSION = "ssh rejects the new version, "
LINE_LINE = "line {line}: "
YOU_BOTH_CHANGED_OR_ADDED = "you both changed or added {e}"
SSH_REJECTS_TWO_TOGETHER = "ssh rejects the two together: {new}"
SAVE_GOT_CUT_OFF_THERE = "{title}. A save got cut off there, restart sshcfg to finish it or take it back."
AND_HAS_YOUR_EDITS = "{title} and has your edits in it now."
BUT_THIS_IS_STILL_OLD = "{title}, but {why}. This is still the old one."
SOMETHING_ELSE_EDITED = "Something else edited it. {summary}."
YOU_HAVE_NO_UNSAVED_EDITS = "You have no unsaved edits"
IN_IT = " in it"
SO_NOTHING_GETS_LOST = ", so nothing gets lost if you load it."
LOAD_IT = "load it"
THIS_IS_STILL_OLD_VERSION = "This is still the old version. s shows the change again."
CANT_BE_COMBINED = "Can't be combined with your unsaved edits: {why}."
YOU_CAN_CARRY = "You can carry on. s asks before it overwrites the other version, and the backup keeps it."
CARRY_ON = "carry on"
YOUR_UNSAVED_EDITS = "Your unsaved edits are to other hosts, so you can have both."
LOADED_NEW_VERSION = "Loaded the new version."
YOUR_UNSAVED_EDITS_2 = "your unsaved edits"
BOTH_ARE_IN_NOW = "Both are in now. s saves, u takes your edits out."
NEW_VERSION_ALREADY_HAS = "The new version already has your edits."
IS_ALREADY = "{name} is already in {source}"
NEW_HOST_ALIAS_SHORT_NAME = "New host{where}: alias, a short name you make up"
SHORT_NAME_YOU_MAKE_UP = "A short name you make up for this host, not the address or the user. With the alias web1 you connect with: ssh web1. You set the address, user and key next. "
IT_GOES_IN_M_MOVES = "It goes in {file_name}, m moves it. "
OR_PASTE_SSH_COMMAND = "Or paste the ssh command you use now, and sshcfg takes it apart."

# screens: hosts from ssh commands
KEY_NOT_IN_SSH_PICK = "the key {path} (not in ~/.ssh{more}, pick it under Private keys)"
OR_THIS_FOLDER = " or this folder"
YOUR_SSH_DOESNT_HAVE_IT = "{name} (your ssh doesn't have it)"
LEFT_OUT = "Left out: {dropped}."
GOES_TO = "{alias} goes to {text}."
IS_ALREADY_ALIAS = "{alias} is already an alias. {goes}"
OPEN_ALIAS = "open {alias}"
ADD_ANOTHER = "add another"
YOU_ALREADY_HAVE = "You already have this one"
ALIAS_FOR = "Alias for {text}"
WHAT_IT_SETS = "What it sets"
ADDED_BECAUSE_OF_ITS_NAME = "Added {name}. Because of its name it doesn't get the same from the config as {name2}: {values}."
ADDED_CHANGE = "Added {name}. Change what you like, s saves it."
ALSO_GETS = "{a} also gets {k} {v}"
THESE_ARE_ALIASES_THEY_GET = "These are the aliases they get. To change one, press e on it later."
ADD_HOSTS = "Add {named} hosts?"
ADD = "add"
ADDING_HOSTS = "adding {named} hosts"
ADDED_HOSTS = "Added {named} hosts"
ADDED_HOSTS_S_SAVES_THEM = "Added {named} hosts. s saves them, u takes them back."
NO_SHELL_HISTORY_FOUND_SSHCFG = "No shell history found. sshcfg can read what zsh, bash and fish keep."
ONLY_COMMANDS_STARTING = "Only commands starting with ssh, scp, sftp or ssh-copy-id are used, never ones with a password. Nothing is kept or sent anywhere."
READ_TO_FIND_HOSTS = "Read {these_this} to find hosts?"
THESE = "these"
READ = "read"
CANT_READ_E = "Can't read {e}."
ALREADY_IN_CONFIG = "Already in the config: {have}"
SKIPPED_COMMAND_THAT_MAY_HAVE = "Skipped {secret} command{s} that may have a password in {them_it}."
NO_NEW_HOSTS = "No new hosts in your shell history."
ONCE = "once"
SERVER_WORD = "Server"
USED = "Used"
LAST = "Last"
ENTER_ADD_PICKED = "Enter add the {ticked} picked"
ENTER_ADD = "Enter add"
ESC_SHOW = "{enter}  Esc show all"
SPACE_PICK_SEVERAL_FIND_ESC = "{enter}  Space pick several  / find  Esc {show_all_back}"
TICKED_PICKED = "{ticked} picked"
HOSTS_FROM_YOUR_SHELL_HISTORY = "Hosts from your shell history"
CAN_ONLY_COPY_SINGLE_HOST = "{label}: can only copy a single host."
COPY_NEW_ALIAS = "Copy {alias}: new alias"
NEW_HOST_STARTS_WITH_SAME = "The new host starts with the same settings. You change the address next."
COPYING_TO = "copying {alias} to {name}"
COPIED_TO = "Copied {alias} to {name}"
NOTE_CAME_ALONG_CHANGE = "The note came along. Change it if it isn't true for {name}."
BLOCK_NAMES_JUMP_S_THROUGH = "{block_names} jump{s} through"
IT_AND_STOP_WORKING = "{who_jumps} it and {will} stop working."
DELETED_U_BRINGS_IT_BACK = "Deleted {label}. u brings it back."
REMOVE_ALIAS = "Remove {alias}?"
ITS_SETTINGS_STAY_FOR = "Its settings stay for: {rest}"
REMOVE = "remove"
REMOVING_ALIAS = "removing {alias}"
REMOVED_ALIAS = "Removed {alias}"
AND_WHAT_ONLY_IT_STILL = "And what only it still used:"
IN_SOURCE = "in {source}"
ON_LINE_LINENO = "on line {lineno}"
LEFT = "left"
THERES_ANOTHER = " There's another {alias} {where}."

# screens: order and groups
ISNT_IN_WILDCARD_OR_MATCH = "{name} isn't in {group_titles}: a wildcard or Match above that group could override its settings."
NO_HOST_TO_MOVE = "No host to move."
HOST_WITHOUT_NAME_2 = "a host without a name"
HAS_INCLUDE = "Has an Include in it, so it stays in this file."
THERES_NO_OTHER_FILE = "There's no other file it could go to."
MOVE_TO_FILE = "Move to a file"
FILES = "Files"
EVERY_FILE_WITH_HOSTS = "Every file with hosts that sshcfg can edit, in the order of the list."
NAME_OF_NEW_GROUP = "Name of the new group"
STAYS_WHERE = "{name} stays where it was."
STAY_WHERE_THEY_WERE = "{name} stay where they were."
THIS_CHANGES_WHAT_SSH_DOES = "This changes what ssh does"
THIS_MAY_CHANGE_WHAT_SSH = "This may change what ssh does"
SSH_TAKES_FIRST_VALUE = "ssh takes the first value it finds, so the order matters here."
MOVE_ANYWAY = "move anyway"
PICK_ANOTHER_PLACE = "pick another place"
NAME_TO_GROUP_FILE_NAME = "{name} to {group}{file_name}"
IN = " in "
MOVING_WHAT = "moving {what}"
MOVED_WHAT_DONE = "Moved {what}"
BY_LAST_USE = "by last use"
LIST_IS_SORTED_O_SHOWS = " The list is sorted {sorted_by}, o shows it as in the file."
MOVED_U_PUTS_BACK = "Moved {what}. u puts {them} back.{hint}"
ORDER_ONLY_MATTERS_TO_SSH = "The order only matters to ssh where two entries set the same thing for a host. This changes nothing for any of them."
DOWN_GOES = "Down goes on in {file_name}."
UP_GOES = "Up goes on in {file_name}."
FILE_NAME_MOVE_NAME = "{file_name} > Move {name}"
FROM_TO = "From {file_name} to {file_name2}"
IN_ORDER_OF_FILE = "In the order of the file"
MARKED_HOSTS_TOGETHER = ", the marked hosts together"
WHAT_IT_CHANGES = "What it changes"
NOTHING_HAS_MOVED_YET_ESC = "Nothing has moved yet. Esc goes back and leaves them where they were."
ONLY_WHAT_YOU_MOVE = "only what you move"
EMPTY = "empty"
MOVE_TO_GROUP = "Move to a group"
NEW_GROUP = "New group..."
GROUPS_WORD = "Groups"
GROUP_IS_HEADING_IN_CONFIG = "A group is a heading in the config, a comment like #### work ####. ssh ignores those. Everything up to the next heading is in it."
NEW_GROUP_2 = "New group"
NAME = "Name"
LIKE_WORK_OR_PRODUCTION = "Like work or production. It becomes a heading in the config, a comment that ssh ignores."
IT_ISNT_IN_GROUP_HERE = "It isn't in a group here. g picks one."
RENAME_GROUP = "Rename the group {old}"
CHANGES_HEADING_IN_CONFIG = "Changes the heading in the config. Its hosts stay in it."
RENAMING_GROUP = "renaming the group {old} to {new}"
RENAMED_GROUP_TO = "Renamed the group {old} to {new}"
RENAMED_GROUP_TO_U = "Renamed the group {old} to {new}. u in the host list undoes it."

# screens: backups
BACKUPS_OF_WHICH_FILE = "Backups of which file?"
BACKUPS = "Backups"
EACH_FILE_HAS_ITS_OWN = "Each file has its own. A save makes one for every file it changes."
CANT_LIST_BACKUPS = "Can't list the backups: {strerror}"
NO_BACKUPS_YET_EVERY_SAVE = "No backups yet. Every save makes one."
LOOKING_THROUGH_BACKUPS = " Looking through {backups} backups..."
TARGET_BACKUPS = "{target} > backups"
EACH_ONE_IS = "Each one is {call} as it was right before a save."
IF_YOU_RESTORE = "If you restore it"
FROM = "From"
AGE = "Age"
SIZE = "Size"
WHAT_CHANGED_NEXT = "What changed next"
SAME_AS_WHAT_YOU_HAVE = "Same as what you have now."
CANT_READ_IT = "Can't read it: {strerror}"
LINES_PRESS_ENTER_TO_SEE = "... {count} {more}lines. Press Enter to see them"
MORE_PART = "more "
ENTER_RESTORE_H_ONE_HOST = "Enter restore  h one host  d delete  / find  Esc "
FIND_CHANGES_TO_WHICH_HOST = "Find changes to which host?"
FIND_WORD = "Find"
SHOWS_BACKUPS_WHERE_HOST = "Shows the backups where a host with this in its name changed next. To get back a deleted one, restore it from there."
GO_BACK = "Go back to {when}?"
RESTORING_WHEN = "restoring {when}"
RESTORED_WHEN = "Restored {when}."
THATS_WHAT_YOU_HAVE_NOW = "That's what you have now. Nothing to restore."
SSH_REJECTS_THIS_YOUD_HAVE = "ssh rejects this. You'd have to fix it before you can save:"
RESTORE = "restore"
FIX_WHAT_SSH_REJECTS_THEN = "Fix what ssh rejects, then s saves it."
S_SAVES = "s saves it."
U_UNDOES = "{done} {then} u undoes it."
EVERY_HOST = "Every host in it is the same as now."
BRING_BACK_WHICH_HOST = "Bring back which host?"
NOT_THERE_NOW = "not there now"
DIFFERENT_NOW = "different now"
ONLY_THIS_HOST_GOES_BACK = "Only this host goes back to how it was, everything else stays."
BRING_BACK = "Bring back {name}?"
BRINGING_BACK = "bringing back {name}"
IS_BACK = "{name} is back."
DIFFERENT_THEN = "{differ} {were_was} different then, and that's not set in the host itself. {note}"
WERE = "were"
WAS = "was"
DELETE_WHICH = "Delete which?"
THIS_ONE = "This one, from {show_time}"
ALL_BUT_NEWEST = "All but the newest..."
DELETE_WORD = "Delete"
YOU_SEE_LIST_BEFORE_ANYTHING = "You see the list before anything goes."
KEEP_HOW_MANY_OF_NEWEST = "Keep how many of the newest?"
THERE_ARE_YOU_SEE_WHICH = "There are {backups}. You see which ones go before they do."
TYPE_NUMBER_1_OR_MORE = "Type a number, 1 or more."
THERE_ARE_ONLY_BACKUPS = "There are only {backups} backups, so none are older than that."
THERES_NO_UNDO = "There's no undo for this."
DELETE_THIS_BACKUP = "Delete this backup?"
DELETE_BACKUPS = "Delete {gone} backups?"
DELETED_BACKUP_LEFT = "Deleted {count} backup{s}, {left} left."
COULDNT_DELETE = " Couldn't delete {failed}"
AND_FAILED_MORE = ", and {failed} more"

# screens: several hosts at once
IS_IN_WHICH_IS_READ = "{label} is in {file_name}, which is read-only here: {locked}."
ONLY_SINGLE_HOSTS_CAN_BE = "Only single hosts can be marked, not {label}."
NO_HOSTS_HERE_TO_MARK = "No hosts here to mark."
UNMARKED_HOSTS = "Unmarked {hosts}."
MARKED_HOSTS = "Marked {hosts}."
ISNT_ITS_FILE = "isn't, its file is"
ARENT_THEIR_FILES = "aren't, their files are"
READ_ONLY_HERE = " read-only here."
MARKED_MARKED_MORE = "{marked} marked{more}  "
AWAY_HIDDEN = ", {away} hidden"
FILTER_HIDES_OF_THEM = "The filter hides {away} of them: {away2}"
SHARES_ITS_SETTINGS = "{} shares its settings with {}, so it changes too."
THESE_SHARE_SETTINGS = "These share settings with marked hosts, so they change too: {extra}"
CHANGE_HOSTS = "Change {hosts}?"
TARGETS_MARKED_HOSTS = "{targets} marked hosts"
ALSO_CHANGES = "Also changes {extra}. "
THEIRS_FROM = "{theirs}, from {where}"
IGNORED_ON = "  ignored on {beaten}"
NOT_CERTAIN_ON = "  not certain on {names}"
ON_SSH_GOES_BY_ANOTHER_LINE = "On {which} ssh goes by another line, l goes there. "
ON_MATCH_MAY_CHANGE_IT = "On {which} a Match or an Include may change this, and only ssh can tell when you connect. "
ON_EARLIER_LINE_ALREADY_SETS = "On {which} an earlier line already sets this, so ssh ignores theirs. "
ALL_DIFFERENT = "all different"
AND_RANKED_MORE = " And {ranked} more."
ALL_OF_THEM = "all of them"
THEY_DONT_ALL_HAVE_SAME = "They don't all have the same {label}. Pick or enter one, then choose if it's added to theirs or replaces them."
HEADS_UP_ON_EARLIER_LINE = "Heads up: on {which} an earlier line already sets this, and ssh uses the first."
NONE_OF_THEM_SET = "None of them set this themselves. There's nothing to unset."
CANT_JUMP_THROUGH = "{left_out} can't jump through {itself_themselves}."
ITSELF = "itself"
THEMSELVES = "themselves"
ALREADY_OTHER = "{hosts} already {has_have} other {key}:"
ADD_TO_THEIRS = "add to theirs"
REPLACE_THEIRS = "replace theirs"
ALREADY_HAS = "{todo} already has"
ALREADY_HAVE = "{both} already have"
BOTH = "Both"
THAT_NOTHING_CHANGED = "{who} that, nothing changed."
UNSET_NAME = "Unset {name}"
ADDED_TO = "Added {values} to {name}"
REMOVED_FROM = "Removed {dropped} from {name}"
UNSET_K = "unset {k}"
SET_AND = "Set {most} and {last}"
SET_LAST = "Set {last}"
AND_ON_WHICH_SHARE_THEIR = ", and on {with_them}, which share{s} their settings"
U_UNDOES_IT = " u undoes it."
ALREADY_HAD_IT_THAT_WAY = " {todo} already had it that way."
LEFT_OUT_LEFT_OUT = " Left out {left_out}, "
IT_CANT_JUMP_THROUGH_ITSELF = "it can't jump through itself."
THEY_CANT_JUMP_THROUGH = "they can't jump through themselves."
ON_SSH_IGNORES_EARLIER_LINE = " On {which} ssh ignores {it}. An earlier line already sets it."
CHANGED_AND_TURNED = "Changed {what} and turned on Only offer these keys. u undoes both."
MARKED_HOSTS_ARE_IN_FILES = "The marked hosts are in {docs} files, {docs2}. This only works on hosts from one of them at a time."
AND_STOP_WORKING = "{who_jumps} {alias} and {will} stop working."
SETTINGS_OF_STAY = "The settings of {doomed} stay for {rest}."
THESE_LINES_GO = "These lines go:"
DELETED_U_BRINGS_THEM_BACK = "Deleted {them}: {names}. u brings them back."

# screens: settings several hosts share
SHARING_TAKES_AT_LEAST_TWO = "Sharing takes at least two hosts. Mark another one with Space, then press r."
ALREADY_SHARE_EVERYTHING = "{names} already share everything. They're one entry in the file."
LEAVES_SOME_HOSTS_OUT = "{odd} leaves some hosts out with !, and that can't be shared with others. Unmark it."
HAVE_NO_SETTING_IN_COMMON = "{names} have no setting in common that could be shared."
SAME_ON_ALL_OF_THEM = "The same on all of them"
SAME_ON_SOME_OTHERS_KEEP = "The same on some, the others keep theirs"
CANT_BE_SHARED = "Can't be shared"
COME_ALONG_SAME_ENTRY = ". {extra} come{s} along, same entry"
SO_THIS_ONE_STAYS = "{why} So this one stays where it is. "
KEEP_DIFFERENT_ONE_AND_HOSTS = "{keep} keep{s} a different one, and a host's own setting wins. "
SHARE_SETTINGS = "{target} > share settings"
ENTER_GO_ON_SPACE_TICK = "Enter go on  Space tick or untick  Esc back"
THIS_ONE_CANT_BE_SHARED = "This one can't be shared. The bottom of the screen says why."
NOTHINGS_TICKED_SPACE_TICKS = "Nothing's ticked. Space ticks a setting."
NONE_OF_THESE_CAN_BE = "None of these can be shared without changing a host. Esc goes back."
ADD_IT_THERE = "add it there"
HAS_SAME_ALREADY = "has the same already"
HOSTS_OWN_SETTINGS_ALWAYS_WIN = "A host's own settings always win over shared ones. "
ISNT_OFFERED_SSH_LOOKS_UP = "{pattern} isn't offered: ssh looks up full names here, and those could match it too."
ISNT_OFFERED_ITS_SO_ALSO = "{pattern} isn't offered: it's {plain}, so also {others}."
ISNT_OFFERED_IT_WOULD_CHANGE = "{pattern} isn't offered: it would change {changed}."
IS_NOW_JUST_THESE_LATER = "{pattern} is {plain}: now just these {names}, later also new ones like that."
ALSO_FOR_NEW_ONES = "{pattern}, also for new ones like that"
ONLY_NAMES = "Only {names}"
ANOTHER_WILDCARD = "Another wildcard..."
SHARE_WITH = "Share with"
WHO_GETS_THESE_SETTINGS = "Who gets these settings"
THESE_GET_SETTINGS = "These get the settings."
THAT_LEAVES_OUT_WHICH = "That leaves out {missing}, which you marked."
THATS_ONE_OF_HOSTS = " That's one of {changed} hosts it would change."
NOT_LIKE = "Not like that: {why_changed}{more}"
BUT_SSH_LOOKS_UP_FULL = "But ssh looks up full names here (CanonicalizeHostname), and the wildcard could match some of those."
SHARE_WHAT = "Share {what}?"
SHARING_WITH = "sharing {what} with {where}"
SHARED_WITH_WHERE = "Shared {what} with {where}"
SHARED_LOOK_FOR_UNDER_SHARED = "Shared {what}. Look for {where} under Shared settings. u undoes it."
STOPPED_NOTHING_CHANGED_SSH = "Stopped, nothing changed: ssh says {wrong} would get different settings."
THE_ONE_HOST_GETS_EXACTLY = "Your one host gets exactly what it gets now. "
ALL_GET_EXACTLY = "All {hosts} get exactly what they get now. "
SSH_AGREES = "ssh agrees{more}."
FOR_IT_WAS_ASKED_ABOUT = " for the {asked} it was asked about"
THATS_BY_SSHCFGS_OWN_COUNT = "That's by sshcfg's own count. ssh didn't confirm it{why}."
THERES_NO_SINGLE_HOST = "there's no single host to ask about"
IT_REJECTS_CONFIG = "it rejects the config for {job}"
SHARED_SETTINGS = "Shared settings"
WHO_USES = "Who uses {name}..."
NEW_SHARED_SETTINGS = "New shared settings..."
SEE_WHICH_HOSTS_GET_THEIR = "See which hosts get their settings from {name}, and write them into those hosts if you'd rather not share them. Or make new ones for a group of hosts."
NOTHING_IT_HAS_ITS_OWN = "nothing, it has its own"
GETS_PART = "Gets "
FROM_SPOT = " from {spot}. "
EVERYTHING_IN_HERE_IS_ALSO = "Everything in here is also set earlier for this host, and the first one counts. "
NOBODY = "Nobody"
NO_HOST_IN_YOUR_LIST = "No host in your list gets anything from here. Press d in the list to delete it."
USE_IT = "{hosts} use{s} it"
ENTER_WRITE_IT_INTO_THEM = "Enter write it into them  "
INCLUDES_ANOTHER_FILE = "{spot} includes another file, so it can't be moved into the hosts."
CANT_DO = "Can't do that: {where}"
CANT_DO_THAT_WITHOUT_CHANGING = "Can't do that without changing a host: {why_changed}"
NAMES_THAT_ARENT = "Names that aren't in your list won't get them anymore."
WRITE_INTO = "Write {spot} into {hosts}?"
WRITE_AND_REMOVE = "write and remove"
UNSHARING_SPOT = "unsharing {spot}"
MOVED_INTO_HOSTS = "Moved into the hosts: {spot}"
SETTINGS_OF_NOW_U_BRINGS = "{users} {has} the settings of {spot} now. u brings it back."
IS_IN_AND_SETTINGS_CANT = "{n} is in {file_name}, and settings can't be moved to another file."
HAS_NO_ENTRY = "{n} has no entry of its own. Press a in the list to add it first."
NEW_SHARED_SETTINGS_FOR = "New shared settings for"
IF_HOSTS_HAVE_SETTINGS = "If hosts have settings in common already, mark them in the list with Space, then press r."
IS_THERE_ALREADY_THESE = "{said} is there already. These are its settings."
ADDING_SHARED_SETTINGS = "adding shared settings for {text}"
ADDED_SHARED_SETTINGS = "Added shared settings for {text}"
IS_ANY_TEXT_ALSO_NONE = "* is any text, also none. ? is exactly one character. So web* covers web1 and web-new, and web? only web1."
PUT_SPACES_BETWEEN_SEVERAL = "Put spaces between several. !name leaves one out."
ENTER_GO_ON_CTRL_U = "Enter go on  Ctrl-U clear  Esc cancel"
NAMES_AND_WILDCARDS = "Names and wildcards"
HOSTS_PART = "Hosts: "
OF_MATCH = "{items} of {hosts} match"
TYPE_NAMES_OR_WILDCARD = "Type names or a wildcard, like web*. You have {hosts}."

# screens: forms
IS_PART_OF_NAME = "Is the % part of the name?"
IN_USER_IT_MEANS_SOMETHING = "In User it means something to ssh, like %u for your own name here."
PART_OF_NAME = "part of the name"
SSH_FILLS_IT = "ssh fills it in"
TO_SSH_NONE_IS_SAME = "To ssh none is the same as not set here, so it still uses {value} from {where}. 0 turns it off."
NO_HOST_CALLED_HERE = "No host called {hop} here, so ssh will look it up as an address."
SSH_CANT_CONNECT = "ssh can't connect like that: {where} {what}. u undoes it."
SSH_CANT_CONNECT_KEPT = "ssh can't connect like that: {where} {what}. In the host list, u takes it back."
SSH_CANT_CONNECT_NEW_HOST = "ssh can't connect like that: {where} {what}. Change Jump through, or go back and u takes the host out again."
REMOVED_U_BRINGS_IT_BACK = "Removed {what}. u brings it back."
UNSET_ALL_LINES_U_BRINGS = "{label} unset, all {lines} lines. u brings it back."
VALUE_HERE_WOULD_ONLY_ADD = "a value here would only add to it"
VALUE_HERE_WOULD_BE_IGNORED = "a value here would be ignored"
OR_SET_DIFFERENT_VALUE_HERE = "or set a different value here"
NOT_SET_HERE_IT_COMES = "Not set here. It comes from {where}. Change it there, {then}."
ALREADY_UNSET = "Already unset."
LINE_LINENO = "line {lineno}"
USES_FIRST_ONE_IT_FINDS = "uses the first one it finds"
TAKES_ONLY_FIRST_OF_PROXYJUMP = "takes only the first of ProxyJump and ProxyCommand"
ALREADY_SETS_AND_SSH = "{place} already sets {keyword} {value}, and ssh {first}."
AT_TOP_OF_FILE_LINE = "At the top of the file, {line_name}"
NOWHERE_TO_GO_FROM_HERE = "Nowhere to go from here. l works on settings that are ignored or come from somewhere else."
GO_TO = "{name}: go to"
THIS_IS_LINE_ESC_GOES = "This is line {lineno}. Esc goes back to {back}."
IGNORED = "  ignored"
SEE_LINE_NAME = ", see {line_name}"
SSH_USES_SEE_LINE = ", ssh uses {value}, see {line_name}"
LEAVES_IT_OUT = ", {pattern} leaves it out"
NOT_CERTAIN = "  not certain"
NONE_IS_LIKE_NOT_SET = "To ssh none is the same as not set, 0 would turn it off. {place} sets {keyword} {value}, and ssh goes by that."
PATTERN_LEAVES_HOST_OUT = "{pattern} on the same Host line leaves {alias} out, so ssh uses nothing from here for it."
MATCH_MAY_SET_IT = "What this will be only ssh can tell, and v asks it. {place} sets {keyword} {value} if its Match applies."
INCLUDE_MAY_SET_IT = "What this will be only ssh can tell, and v asks it. {place} includes files that may set it."
THAT_COUNTS_UNLESS_MATCH = "What this will be only ssh can tell, and v asks it. {place} sets {keyword} {value}, and that counts unless a Match leads here first."
MAY_NOT_GET_HERE = "Only ssh can tell if it gets to this file, and v asks it. {place} is what leads here."
NOT_SET_HERE_OTHERS_MAY = "Not set here. Another entry can still set it for some of these hosts. {help}"
SECOND_PASS_MAY_SET_IT = "What this will be only ssh can tell, and v asks it. {place} makes it go over the config again, and more lines may count then."
NOT_SET_HERE_SO_SSH = "Not set here, so ssh uses {behind}. {l_goes_there}{help}"
ITS_DEFAULT = "its default"
L_GOES_THERE = "l goes there. "
L_GOES = "l goes to where it's set. {help}"
MARK_OTHERS = "{mark}{others}, from {where}"
N_OTHERS = "  +{others}"
OTHERS_FROM_WHERE = " from {where}"
L_GOES_TO_OTHERS = "l goes to the others. "
SHADOW_TEXT_L_GOES_THERE = "{shadow_text} l goes there. "
TOP_OF_FILE_4 = "Top of file"
THESE_APPLY_TO_EVERY_HOST = "These apply to every host that doesn't set its own."
SHORT_NAME_YOU_TYPE = "The short name you type to connect, as in: ssh web1. A host can have several."
HOST_NEEDS_ALIAS_TO_DELETE = "A host needs an alias. To delete the host, press d in the list."
SHARED_BY_CHANGES_HERE_APPLY = "Shared by: {patterns}. Changes here apply to all of them."
SSHCFG_DOESNT_CHANGE_MATCH = "sshcfg doesn't change Match blocks"
READ_ONLY_WORD = "Read-only"
FROM_SOURCE = ", from {source}"
V_SHOWS_WHAT_SSH_DOES = ". v shows what ssh does with it."
READS_MORE_SETTINGS = "Reads more settings from another file. They only apply when this host matches."
INCLUDE_LINES_ARE_READ = "Include lines are read-only in sshcfg. Change them in a text editor."
ADD_OPTION = "Add an option..."
EVERYTHING_ELSE_SSH_CAN_DO = "Everything else ssh can do. Look through the list or type what you want it to do."
NOTHING_TO_UNSET_HERE = "Nothing to unset here."
SSH_ONLY_READS_THIS_FILE = "ssh only reads this file for some hosts, so sshcfg can't tell what goes before it."
THIS_IS_LINE = "This is line {lineno}."
THIS_IS_MATCH_BLOCK = "This is a Match block, and sshcfg doesn't change those."
THIS_FILE_IS_READ = "This file is read-only here."
UNSET_U_BRINGS_IT_BACK = "{name} unset. u brings it back."
SEPARATE_SEVERAL_WITH_SPACES = "Separate several with spaces. They all share these settings. * and ? are wildcards, and !name excludes one."
GIVE_IT_ALIASES = "Give this host {n} aliases?"
EACH_WORD_IS_ALIAS = "For ssh every word is an alias of its own, so it'd be in the list {n} times: {names}."
USE_AS_ALIASES = "use as aliases"
MAKE_IT_NOTE = "make it the note"
KEEP_CONNECTING = "Keep connecting to {old}?"
IT_HAS_NO_ADDRESS = "It has no address of its own, so ssh connects to its alias. As {new} it would look for {new2}."
SET_ADDRESS = "set Address to {old}"
LEAVE_IT_OUT = "leave it out"
MATCH_BLOCKS_ARE_READ_ONLY = "Match blocks are read-only"
THOSE_ARE_READ_ONLY_HERE = "those are read-only here"
POINT_TO_TOO = "{who_jumps} {behind_pairs}. Point {them} to {behind_pairs2} too?"
WONT_BE_UPDATED = "{block_names} won't be updated, {fixed}."
RENAME_BEHIND_PAIRS = "Rename {behind_pairs}?"
UPDATE = "update"
LEAVE_AS = "leave as is"
RENAMING_TO = "renaming {patterns} to {names}"
RENAMED_PATTERNS = "Renamed {patterns} to {names}"
RENAMED_TO_AND_UPDATED_U = "Renamed {behind_pairs} to {behind_pairs2} and updated {what}. u undoes it."
ONLY_WILDCARDS_MATCH = "only wildcards match"
IS_GONE_2 = "is gone"
WHICH_NOW = "{who_jumps} {name}, which {why} now."
STILL_CONNECTS = "{new} still connects to {old}."
SETS_ANOTHER_ADDRESS = "{to} sets another address for {new} though, {value}."
SO_SSH_LOOKS_FOR_NOW = "{gone} {which}, so ssh looks for {gone2} now and not {gone3}."
HAS_NO_ADDRESS_2 = "has no address"
HAVE_NO_ADDRESS = "have no address"
NO_LONGER_GET_SHARED_SETTINGS = "{lost} no longer get{s} the shared settings of {block_names}, "
ITS_NEW_NAME_DOESNT_MATCH = "its new name doesn't match."
NEW_NAMES_DONT_MATCH = "the new names don't match."
SAME_FOR = "Same for {now}."
WASNT = "wasn't"
WERENT = "weren't"
BLOCK_NAMES_WERE_UPDATED_FIXED = "{block_names} {were} updated, {fixed}."
DOESNT_GET_SAME_AS_BECAUSE = "{new} doesn't get the same as {old}, because of its name or its place in the file: {values}."
CONNECTS_TO = "{new} connects to {b}, {old} to {a}."
GOES_BY_NAME = "{m} goes by the name, so what it sets isn't the same for {new}."
NO_KEY_CHOSEN_YET = "No key chosen yet, so ssh only tries the standard ones like ~/.ssh/id_ed25519. Pick yours under Private keys."
SPLIT_THIS_UP = "Split this up?"
SPLIT = "split"
NONE_CONNECT_DIRECTLY = "none, connect directly"
UNSET_WORD = "(unset)"
NO_PRIVATE_KEYS_IN_SSH = "No private keys in ~/.ssh. If yours is somewhere else, enter its path. If you don't have one, New key makes it with ssh-keygen."
ENTER_PATH = "    Enter a path..."
NEW_KEY_END = "    New key..."
ENTER_USE_SPACE_PICK_SEVERAL = "Enter use  Space pick several  Esc cancel"
THATS_PUBLIC_HALF_SPACE = "That's the public half. Space unticks it, then enter {path} instead."
ONLY_OFFER_CHOSEN_KEYS = "Only offer the chosen keys?"
TOO_MANY_WRONG_ONES = "Too many wrong ones and the server hangs up, so if unsure pick only these."
ONLY_THESE = "only these"
SSH_GOES_ON_OFFERING = "ssh goes on offering {said} as well."

# screens: making a key
NEW_KEY_IS = "{said} The new key is in {path}, but not used here."
IF_YOU_UNDO_FILE_STAYS = "{said} If you undo, the file {path} stays. Next: get {pub} onto these servers. The key doesn't work before that."
UNTIL_THEN_SSH_ONLY_TRIES = " Until then, ssh only tries {tried} here if your agent has {them_it}."
MADE_AND_PICKED_IT_NEXT = "Made {path} and picked it. Next: get {pub} onto the server, y in the host list does that.{until} u unpicks it, but the file stays. {said}"
CANT_FIND_SSH_KEYGEN_WHICH = "Can't find ssh-keygen, which makes the keys. It comes with OpenSSH, so install that first."
FILE_NAME_FOR_NEW_KEY = "File name for the new key"
NEW_KEY_3 = "New key"
GOES_IN_SSH_UNLESS = "Goes in ~/.ssh, unless you give a folder too. You get two files: this one stays on this machine, the one ending in .pub goes on servers."
EXISTS_ALREADY_PICK = "{taken} exists already. Pick another name."
COMMENT = "Comment"
LABEL_AT_END_OF_PUBLIC = "A label at the end of the public key, so you can tell later whose it is and from which machine. Anyone who sees the public key can read it. Enter makes the key."
MADE_KEY = "Made {shown}."
MADE_NEXT_GET_PUB_ONTO = "Made {shown}. Next: get {path}.pub onto the server, y in the host list does that."
SUGGESTED = "  (suggested)"
TYPE_OF_KEY = "Type of key"
ENTER_SELECT_ESC_CANCEL = "Enter select  Esc cancel"
THERES_NO_FOLDER_MAKE = "There's no folder {shown}. Make it first, or pick another one."
CANT_GET = "Can't get at {shown}: {strerror}."
IS_FILE_NOT_FOLDER = "{shown} is a file, not a folder, so no key can go in it."
BELONGS_TO_ANOTHER_USER = "{shown} belongs to another user, so sshcfg puts no key there as root."
BELONGS_TO_SOMEONE_ELSE = "{shown} belongs to someone else and you can't write to it. Pick another folder, or have its permissions fixed."
MAKE_WRITABLE = "Make {shown} writable?"
ITS_YOUR_FOLDER = "It's your folder, but you can't write to it, so there's no way to put a key in."
MAKE_IT_WRITABLE = "make it writable"
CLOSE_TO_OTHERS = "Close {shown} to others?"
OTHER_USERS_CAN_WRITE = "Other users can write to this folder, so they could swap your key for theirs."
ONLY_LET_YOU_WRITE = "only let you write"
CANT_CHANGE_PERMISSIONS = "Can't change the permissions of {shown}: {strerror}."
STILL_CANT_WRITE_TO_DISK = "Still can't write to {shown}. The disk may be read-only."
CANT_MAKE = "Can't make {folder}: {strerror}."
EXISTS_BY_NOW = "{taken} exists by now, so no key was made. Try another name."
PLUG_IN_YOUR_SECURITY_KEY = "Plug in your security key. When it blinks, touch it."
SSH_KEYGEN_ASKS_FOR_PASSPHRASE = "ssh-keygen asks for a passphrase now. It protects the key if someone gets hold\nof the file. Nothing shows while you type. Ctrl-C cancels.\n"
NO_KEY_WAS_MADE_PRESS = "\nNo key was made. Press any key to go back."
CANT_RUN_SSH_KEYGEN = "Can't run ssh-keygen: {strerror}."
CANCELLED_NO_KEY_WAS_MADE = "Cancelled, no key was made."
SSH_KEYGEN_DIDNT_MAKE_KEY = "ssh-keygen didn't make a key. Try again"
WITH_SECURITY_KEY_PLUGGED = " with the security key plugged in, or pick another type."
OR_PICK_ANOTHER_TYPE = ", or pick another type."
IT_LEFT_BEHIND_SOMETHING = " It left {left} behind. Something may be missing, so don't use "
THEM_END = "them."
IT_END = "it."
NOW_USING_INSTEAD_OF_U = "Now using {name} instead of {dropped}. u switches back."
DROPPED_OTHERS = "{dropped} others"
NOW_USING_REMOVED_U_BRINGS = "Now using {only}{name}, removed {what}. u brings {them} back."
ONLY = "only "
ENTER_EDIT_D_REMOVE_U = "Enter edit  d remove  u undo  Esc done"
ADDED_IF_THAT_WAS_MEANT = "Added {new}. If that was meant to be one, put quotes around it."
KEPT_AS_ONE_WITH_SPACE = "Kept as one, with the space in it. More go in with Add..."

# screens: port forwards
SERVER_2 = "the server"
ONLY_AS_TEXT = "only as text"
SSHCFG_CANT_TAKE = "sshcfg can't take this one apart, so Enter edits it as text. {help}"
FILL_IN_FORM = "Fill in a form..."
SOCKS_PROXY_ON_PORT = "SOCKS proxy on port {port}"
LABEL_PORT_PORT = "{label}port {port}"
ENTER_OPENS_IT_IN_FORM = "Enter opens it in a form, where you can change it."
SAY_WHAT_YOU_WANT = "Say what you want to reach, and sshcfg writes the line for you."
USE_VALUE = 'Use "{value}"'
ADD_TO = "Add to {label}"
TYPE_TO_FIND_OR_ENTER = "Type to find or enter a value  Enter accept  Esc cancel"
MARKED_HOSTS_DONT_ALL_HAVE = "The marked hosts don't all have the same {label}, so sshcfg can't move it there. Add it under {label2} and remove it here."
MOVED_IT_TO_ON_U = "Moved it to {label} on {hosts}. u undoes it."
ITS_UNDER_NOW = "It's under {label} now."
THERE_WORD = "there"
DIRECTION = "Direction"
WHICH_SIDE_GETS_PORT = "Which side gets the port, and which side it leads to. SOCKS is for browsers and other programs that let you set a proxy: they say where to go themselves."
SOCKET_WORD = "Socket"
N_0_SERVER_PICKS_FREE = "0, the server picks a free one"
PORT_THAT_PROGRAMS_CONNECT = "The port {which} that programs connect to."
ON_THIS_MACHINE = "on this machine"
PICK_ONE_ABOVE_1023 = " Pick one above 1023."
N_0_LETS_SERVER_PICK = " 0 lets the server pick a free one."
OR_FULL_PATH_OF_SOCKET = " Or the full path of a socket file."
WHERE_IT_LEADS_BY_NAME = "Where it leads, by the name {side} knows it. localhost is {side2} itself. Or the full path of a socket file."
PORT_FAR = "Port {far}"
PORT_OF_WHAT_YOU_WANT = "The port of what you want to reach, like 80 for a web site or 5432 for PostgreSQL."
WHO_MAY_USE = "Who may use it"
LEAVE_IT_AT_ONE_MACHINE = "Leave it at one machine unless others need it. There's no password on it."
FOR_ALL_FORWARDS = "For all forwards of this host. {help}"
AS_TEXT = "As text"
WHAT_GOES_BEHIND_IN_CONFIG = "What goes behind {name} in the config, if you'd rather type it."
ADD_THIS_FORWARD = "Add this forward"
USE_THIS_FORWARD = "Use this forward"
ENTER_PUTS = "Enter puts it in. Like any edit it's not in the real file until you save."
STILL_NEEDS = "Still needs {labels}"
NEEDED = "needed"
NEW_FORWARD = "New forward"
FORWARD = "Forward"
THIS_FORWARD = "this forward"
USE_THIS_FORWARD_2 = "Use this forward?"
WHOEVER_CAN_REACH_SINGLE = "Whoever can reach {single}..."
ONE_OF_ITS_ADDRESSES = "one of its addresses"
SSH_DOESNT_KNOW_HERE_USE = "ssh doesn't know ~ here. Use the full path, starting with /."
THAT_PATH_WONT_WORK = "That path won't work. It needs a / and can't have a colon, quote or backslash."
THATS_NOT_ADDRESS_ONLY_NAME = "That's not an address. Only a name or IP, like db.internal, 10.0.0.9 or ::1."
ISNT_PORT_USE_NUMBER = "{port} isn't a port. Use a number from 1 to 65535."
N_0_ONLY_WORKS = "0 only works for a port that opens on the server, which then picks a free one."

# screens: options without a row of their own
LEFT_AS_IT_WAS_X = "Left as it was. x removes it."
THERES_MORE_ON_THIS_LINE = "There's more on this line than ssh takes here, so edit it as it is."
LOOPBACK_ONLY_THIS_MACHINE = "loopback, only this machine"
USED_IN_YOUR_CONFIG = "used in your config"
WHAT_IT_SAYS_NOW = "what it says now"
NOT_IN_THIS_SSH = "not in this ssh"
HEADS_UP = "Heads up: {e}{e2}."
THIS_SSH_DOESNT_HAVE_OPTION = "This ssh doesn't have the option, so it can't tell."
SSH_COULDNT_CHECK_VALUE = "ssh couldn't check it."
SSH_WOULD_TAKE_IT_THOUGH = "ssh would take it, though."
USE_IT_ANYWAY = "Use it anyway?"
FOR_SHELLS = "{name} for shells"
TYPE_BOTH = "Type both..."
FOR_EVERYTHING = "{first} for everything"
FOR_EVERYTHING_ELSE = "{name} for everything else"
ENTER_EDIT_D_REMOVE_ESC = "Enter edit  d remove  Esc done"
IS_ONLY_ENTRY_TO_UNSET = "{items} is the only entry. To unset {name}, press Esc, then x in the form."
REMOVED_POP = "Removed {pop}."

# screens: algorithm lists
ADD_TO_SSHS_LIST_BEHIND = "+  add to ssh's list, behind the rest"
TAKE_OUT_OF_SSHS_LIST = "-  take out of ssh's list"
PUT_FIRST_SSHS_LIST_COMES = "^  put first, ssh's list comes after"
USE_ONLY_THESE_NOT_SSHS = "   use only these, not ssh's list"
ADD_WHAT_OLD_SERVER = "Add what an old server needs..."
TYPE_IT = "Type it..."
THIS_SSH_DOESNT_SAY_WHATS = "This ssh doesn't say what's in its own list. Pick Type it... to name what to take out."
SSHS_LIST_ALREADY_HAS_EVERY = "ssh's list already has every algorithm it knows."
TITLE_ADD = "{title}: add"
TAKE_OUT = "{title}: take out"
TITLE_FIRST = "{title}: first"
TITLE_ONLY = "{title}: only"
STANDS_FOR = "  stands for {hits}"
STANDS_FOR_HITS = "Stands for: {hits}."
NOT_IN_THIS_SSH_PART = "  not in this ssh"
THIS_SSH_DOESNT_KNOW = "This ssh doesn't know it. Another version may."
IN_SSHS_OWN_LIST = " In ssh's own list."
NOT_IN_SSHS_OWN_LIST = " Not in ssh's own list."
NUMBERS_ARE_ORDER_NEW_TICK = " The numbers are the order. A new tick goes last."
SPACE_TICK_ENTER_USE_ESC = "Space tick  Enter use  Esc back"
NOTHING_IS_TICKED_TICK = "Nothing is ticked. Tick one, or Esc and x in the form to unset it."
THAT_LEAVES_SSH_WITH_NOTHING = "That leaves ssh with nothing to use. Change what's ticked."
WHAT_DOES_SERVER_NEED = "What does the server need?"
PASTE_SSHS_ERROR_MESSAGE = "Paste ssh's error message..."
ERROR_MESSAGE_SAYS_EXACTLY = "The error message says exactly what the server has."
WITHOUT_IT_TRY_THESE = " Without it, try these from the top. They're weaker than what ssh uses by itself, so set this only for hosts that need it."
TAKES_SOME_OUT = "takes some out"
PUTS_SOME_FIRST = "puts some first"
REPLACE_WHATS_THERE = "Replace what's there?"
NAME_DOES_NOW_VALUE = "{name} {does} now: {value}"
SSH_CANT_DO = "ssh can't do that and add one too, so it becomes +{pick}."
REPLACE_IT = "replace it"
SSHS_ERROR_MESSAGE = "ssh's error message"
PASTE_LINE_THAT_ENDS = "Paste the line that ends in: Their offer: ... The best one that this ssh can do too gets added."
THAT_ERROR_IS_ABOUT = "That error is about {other}, not this setting. Go back and change that one."
THERES_NO_LIST = "There's no list of what the server has in that. It comes after: Their offer:"
SSH_AND_SERVER_BOTH_HAVE = "ssh and the server both have {both} already, so this isn't what's wrong."
THIS_SSH_CANT_DO_ANY = "This ssh can't do any of those. It's too new for that server: {offer}."
THAT_ERROR_IS_ABOUT_SO = " That error is about {label}, so add {best} there too."
ADDING_BEST_ONE_THAT_BOTH = "Adding {best}, the best one that both have.{also}"
NAME_YES = "{name} yes"
ADD_OPTION_HAS = "  Add an option has it"
SET = "  set"
USE_ANYWAY = 'Use "{find}" anyway'
ANOTHER_OPTION = "Another option"
ADD_OPTION_FIND = "Add an option: {find}"
TYPE_TO_FIND_BY_NAME = "Type to find by name or what it does  Enter choose  Esc cancel"
HAS_ITS_OWN_ROW = "{name} has its own row, this one. Enter changes it."
CANT_ADD_HERE = "can't add {name} here"
NEEDS_VALUE_NOTHING_ADDED = "{name} needs a value. Nothing added."

# screens: the note on a host
OTHER_COMMENT_HERE_LOOK = " {more} comment{s} here: {it_isn_they_aren}'t part of the note, so not shown."
IT_ISN = "it isn"
THEY_AREN = "they aren"
NOTE = "Note"
NOTE_COMMENT_IN_FILE = "Note, a comment in the file"
THE_NOTE = "the note"
THERES_NO_NOTE = "There's no note."
NOTE_REMOVED_U_BRINGS = "Note removed{this_is_another_}. u brings it back."
THIS_IS_ANOTHER_COMMENT = ", this is another comment on the same host"

# screens: what ssh would really do
DOESNT_MATCH_SO_NOTHING = "{name} doesn't match {patterns}, so nothing from there applies."
ENTER_DONE_CTRL_U_CLEAR = "Enter done  Ctrl-U clear"
ENTER_WHOLE_VALUE_FIND_L = "Enter whole value  / find{n_next}  l its line  Tab section  Esc back"
N_NEXT = "  n next"
WITH_YOUR_UNSAVED_CHANGES = "With your unsaved changes. Connecting uses the saved file, so save first."
WHAT_SSH_WILL_DO = "{target} > {name}, what ssh will do"
NOT_SET = "Not set."
CANT_SHOW_WHAT_SSH_WOULD = "Can't show what ssh would do: {e}"
SSH_WONT_CONNECT_TO = "ssh won't connect to {name}. It's set to jump through itself. Set Jump through to none on {name2} to stop that."
SSH_WONT_CONNECT_TO_REFUSECONNECTION = "ssh won't connect to {name}, RefuseConnection stops it: {partition}"
SSH_REJECTS_THIS_CONFIG = "ssh rejects this config, so there's nothing to show. Fix {blame}"
NO_LINE_SETS = "No line sets this, or sshcfg can't tell which one."
THATS_WHICH_ISNT_PART = "That's {origin_text}, which isn't part of this config."
WHAT_SSH_WILL_DO_FOR = "what ssh will do for {name}"
WHAT_WOULD_SSH_DO = "What would ssh do for this name?"
HOST_WORD = "Host"
THIS_ISNT_SINGLE_HOST = "This isn't a single host, so type a name to try, like foo.example.com. You see which settings it would get. Nothing connects."
JUST_ONE_NAME_WAY_YOUD = "Just one name, the way you'd type it after ssh."
HOST_PATTERNS = "Host {patterns}"
UNDER_UNDER = ", under {under}"
FROM_ORIGIN_TEXT_RAW_HELP = "From {origin_text}: {raw}  {help}"
FROM_ORIGIN_TEXT = "  from {origin_text}"
CONNECTING_TO = "Connecting to {name}"
COMMAND = "Command"
WHAT_SSHCFG_RUNS = "What sshcfg runs when you press Enter on this host in the list. It works in any terminal too."
WHAT_YOUD_TYPE_TO_CONNECT = "What you'd type to connect. sshcfg only runs it for hosts in the list."
NAME_ITSELF = "  the name itself"
NO_ADDRESS_IS_SET = ", no address is set"
NAME_LOOKUP = "Name lookup"
SSH_ASKS_DNS_FIRST = "ssh asks DNS first"
SSH_MAY_SWAP_NAME = "ssh may swap the name for the full one DNS gives it, and then the address and settings can differ from what's here. sshcfg didn't look it up."
NOT_DONE_HERE = "  not done here"
YOUR_NAME_ON_THIS_MACHINE = "  your name on this machine"
DEFAULT_PART = "  the default"
NOT_INCLUDED = "Not included"
SSH_READS_THIS_SYSTEM_WIDE = "ssh reads this system-wide file after yours. It has Match exec or an Include sshcfg can't follow, so it's left out here. Settings in your own config win over it."
SYSTEM_WIDE_SETTINGS = "  system-wide settings"
SOURCES = "Sources"
UNKNOWN_WORD = "unknown"
CONFIG_HAS_INCLUDE_ONLY_SSH = "The config has an Include only ssh can follow. The values are right, but sshcfg can't tell which line they come from."
SSH_DOESNT_REPORT = "ssh doesn't report this one, so this is just what the config says. {help}"
SSHS_OWN_DEFAULT_IS = "ssh's own default is {usual}. {help}"
SSHCFG_CANT_TELL_WHICH_LINE = "sshcfg can't tell which line this comes from. Another setting or a Match block may cause it. {help}"
EVERYTHING_ELSE_SAME_AS_SSHS = "Everything else, same as ssh's defaults"
DIFFERENT_FROM_SSHS_DEFAULTS = "Different from ssh's defaults"
VALUE_SECONDS = "{value} seconds"
STOP_OF_ON_WAY_THERE = "Stop {n} of {hops} on the way there. "
GOES_IN_CIRCLES = "  goes in circles"
IS_REACHED_THROUGH_WHICH_ITSELF = "{owner} is reached through {name}, which itself leads back here. This can't connect. "
COULDNT_LOOK_IT_UP = "  couldn't look it up"
SSH_GETS = "ssh gets to it with its proxy command: {command}  "
ITS_HERE_BECAUSE = "It's here because {owner} needs it. "
TO_REACH = "  to reach {owner}"
THEN_THROUGH = "Then through"
IS_OFF = "{label} is off"
LEAVES_OUT_PUBLICKEY = "{label} leaves out publickey"
KEYS_WORD = "Keys"
NONE_TRIED = "none tried, {why}"
SSH_WONT_LOG = "ssh won't log in with a key here. {help}"
ONLY_PUB_IS_HERE = "  only the .pub is here"
KEYS_IN_YOUR_AGENT = "Keys in your agent"
NONE_ISNT_SET = "none, {name} isn't set"
SSH_FINDS_AGENT = "ssh finds the agent by that variable, and it isn't set in this terminal. "
FIRST_BUT_ONLY_ONES_BELOW = "first, but only the ones below"
FIRST_ALL_OF_THEM = "first, all of them"
KEYS_SSH_AGENT = "Keys ssh-agent or your password manager holds go before the files, starting with the ones listed below. sshcfg doesn't look at which it has. "
NO_AGENT_THERE = "  no agent there"
CERTIFICATE = "Certificate"
GOES_TOGETHER_WITH_ITS_KEY = "Goes together with its key, and before plain ones."
NO_KEY_IS_SET_SO = "No key is set, so ssh tries its standard names: {names}. {help}"
SSH_CAN_USE = "ssh can use this one if your agent holds the private part. "
SSH_SKIPS_IT_FILE_ISNT = "ssh skips it because the file isn't there. "
KEY_N = "Key {n}"
STANDARD_NAME = "  standard name"
KEY_FILES = "Key files"
NONE_NO_STANDARD_KEY_EXISTS = "none, no standard key exists"

# screens: the list of keys
MISSING = "Missing"
NOT_USED_BY_ANY_HOST = "Not used by any host"
YOUR_SSH_AGENT_HOLDS_KEY = "Your ssh-agent holds {loaded} key{s}"
NOT_FROM_THIS_LIST = ", {others} not from this list."
TARGET_KEYS = "{target} > Keys"
NO_PRIVATE_KEYS_IN_SSH_AND = "No private keys in ~/.ssh, and the config names none."
PUB_BELONGS_TO_ANOTHER_KEY = "{name}.pub belongs to another key, and that one is in your agent. {name2} isn't. Press a to add it."
YOUR_SSH_AGENT_HAS_ALREADY = "Your ssh-agent has {name} already. Press a to take it out."
PUB_AND_PUB_ARE_SAME = "{name}.pub and {name2}.pub are the same, and {name3} is locked, so sshcfg can't tell which of the two your agent has. ssh-keygen -y -f {path} shows what belongs in its .pub."
ADDED_BUT_PUB_BELONGS = "Added {name}, but {name2}.pub belongs to another key. ssh goes by the .pub, so without the agent logins with it fail. Delete the .pub, or make a new one with ssh-keygen -y."
YOUR_SSH_AGENT_HAS_WITHOUT = "Your ssh-agent has {name}. Without its .pub sshcfg can't tell which one that is in there, so it can't take it out again."
YOUR_SSH_AGENT_HAS = "Your ssh-agent has {name}, but {name2}.pub belongs to another key, so sshcfg can't take it out again."
AGENT_SOCKET_IS_NONE = "Agent socket is none in your defaults, so ssh doesn't use an agent."
AGENT_SOCKET_IN_YOUR_DEFAULTS = "Agent socket in your defaults depends on the host, so no agent is shown."
CANT_TELL_WHICH_SSH_AGENT = "Can't tell which ssh-agent your defaults mean."
AGENT_SOCKET_IN_YOUR_DEFAULTS_SAYS = "Agent socket in your defaults says {socket}, so start the program that belongs to."
TO_START_ONE_QUIT_RUN = 'To start one, quit, run: eval "$(ssh-agent)" and open sshcfg again from that window.'
N_THROUGH_SPOT = "{n} through {spot}"
WITHOUT_KEY = "{hosts} without a key"
HOSTS_WITHOUT_KEY = "hosts without a key"
TYPE = "Type"
AGENT = "Agent"
USED_BY = "Used by"
COMMENT_COMMENT = "Comment: {comment}"
PUB_BELONGS_TO_ANOTHER_KEY_SSH = "{name}.pub belongs to another key. ssh goes by the .pub, so without the agent logins with it fail."
THERES_NO_PUB_FILE_NEXT = "There's no .pub file next to it, so its fingerprint isn't known."
HAS_PASSPHRASE = "Has a passphrase."
NO_PASSPHRASE = "No passphrase, but it only works with the hardware key it was made on."
NO_PASSPHRASE_SO_ANYBODY_WHO = "No passphrase, so anybody who gets the file can use it."
IN_YOUR_SSH_AGENT = "In your ssh-agent."
NOT_IN_YOUR_SSH_AGENT = "Not in your ssh-agent."
WHERE_CONFIG_NAMES_ITS_PUB = "Where the config names its .pub, ssh only uses it while your agent holds it."
IT_MAY_ALSO_BE = " It may also be one that a % in the config stands for."
USED_BY_NAMES = "Used by {names}."
THROUGH_BY = "Through {spot} by {who}."
SSH_TRIES_IT_FOR_EVERY = "ssh tries it for every host without a key of its own, because of its name"
MATCH_BLOCK_OR_INCLUDED_FILE = " A Match block or an included file may give some of them another one."
NO_HOST_IN_YOUR_CONFIG = "No host in your config uses it. Something else still might, like git."
NOTHING_IN_HOST_LIST_USES = "Nothing in the host list uses {name}.{h_gives_it_to_a_}"
H_GIVES_IT_TO_HOST = " h gives it to a host."
MARK_ALL_IN_HOST_LIST = "Mark all {ours} in the host list..."
HOSTS_WITH = "Hosts with {name}"
THROUGH_VIA = "  through {via}"
OTHER_GOT_UNMARKED = " {others} other{s} got unmarked."
MARKED_HOSTS_WITH_E_CHANGES = "Marked the {ours} hosts with {name}. e changes them all.{before}"
IS_ONLY = "{name} is the only one in the list with {name2}."
CANT_BE_INSTALLED_ON_SERVER = "{name} can't be installed on a server. {why}"
NO_HOSTS_YET_GO_BACK = "No hosts to pick from. Go back and press a to add one."
INSTALL_ON = "Install {name} on"
USES_IT = "uses it"
CANT_BE_USED = "{name} can't be used. {why}"
MARKED_HOSTS_ALL_USE_ALREADY = "The marked hosts all use {name} already."
ALREADY_USE = "{hosts} already use{s} it."
USE_FOR = "Use {name} for"
HAS_IT = "has it"
ALREADY_USES = "{label} already uses {name}{more}."
THESE_HOSTS_ARE_IN_DIFFERENT = "These hosts are in different files. This only works on hosts from one of them at a time."
SHARES_SETTINGS_SO_IT_CHANGES = "Also changes, through shared settings: {extra}"
WHO_ALREADY_HAS_HAVE_SAME = "{who} already {has_have} {same}."
REPLACE = "replace"
ONLY_OFFER_THIS_KEY = "Only offer this key?"
TOO_MANY_WRONG_ONES_AND = "Too many wrong ones and the server hangs up, so if unsure pick only this."
ONLY_THIS = "only this"
NOTHING_TO_FIX = "Nothing to fix. Only you can read {name}."
FIX_PERMISSIONS = "Fix permissions?"
MAKES_READABLE = "Makes {path} readable for you and nobody else."
SAME_AS_CHMOD_600 = "Same as: chmod 600 {path}"
FIX_WORD = "fix"
CANT_CHANGE = "Can't change {name}: {strerror}"
ONLY_YOU_CAN_READ_NOW = "Only you can read {name} now. It was {old:03o}, and u doesn't change that back."
CANT_GO_IN_AGENT = "{name} can't go in the agent."
PRESS_ANY_KEY_TO_GO = "\nPress any key to go back."
CANT_RUN_SSH_ADD_STRERROR = "can't run ssh-add: {strerror}"
ISNT_IN_AGENT_SSH_ADD = "{name} isn't in the agent. ssh-add didn't take it."
ADDED_TO_YOUR_SSH_AGENT = "Added {name} to your ssh-agent. Press a to take it out again."
MAY_STILL_BE_IN_AGENT = "{name} may still be in the agent. {silent}"
AGENT_KEPT = "The agent kept {name}. "
SSH_ADD_SAYS = "ssh-add says: {why}"
IT_DOESNT_SAY = "It doesn't say why."
TOOK_OUT_OF_YOUR_SSH = "Took {name} out of your ssh-agent. The file is still there."

# screens: problems
SSH_REJECTS_YOU_CANT_SAVE = "ssh rejects {text}. You can't save until this is fixed."
BROKEN_PROBLEM = "{broken} problem{s}"
THING_WORTH_LOOK = "{look} thing{s} worth a look"
PRESS_P = "{parts}. Press p"
SSH_REJECTS_THIS = "ssh rejects this"
DOESNT_WORK = "Doesn't work"
WORTH_LOOK = "Worth a look"
F_FIX = "f fix it  "
TARGET_PROBLEMS = "{target} > Problems"
ENTER_GO = "Enter go to it  "
U_UNDO_S_SAVE_ESC = "u undo  s save  Esc back"
SETTINGS_THAT_DONT_WORK = "Settings that don't work, or may not do what you think."
NO_PROBLEMS_FOUND = "No problems found."
THIS_ONE_NEEDS = "This one needs you to decide. Enter goes to it."
FIX_FOR = "the fix for {where}"
DONE_U_UNDOES = "{done}. u undoes it."
WHICH_ONE = "Which one?"
BLOCKS_TEXT_LINE_LINE = "{blocks}  {text}, line {line}"

# screens: why it didn't connect
SSHCFG_DOESNT_SEE_WHAT_SSH = "sshcfg has to connect to {alias} once more and listen to what ssh says."
IT_CANT_ASK_FOR_PASSWORDS = "It can't ask for passwords or passphrases, and if it gets in, it leaves right away."
YOUR_PROXY_COMMAND_RUNS_AGAIN = "Your proxy command runs again for that."
FIND_OUT = "Find out why?"
CONNECT_ONCE_MORE = "connect once more"
CANT_FIND_OUT = "Can't find out: {strerror}"
ASKING_SSH_ABOUT = "Asking ssh about {alias}"
UP_TO_HALF_MINUTE_LONGER = "Up to half a minute, longer with jump hosts."
WHAT_IT_MEANS = "What it means"
NOT_SET_2 = "not set"
WHAT_TO_TRY = "What to try"
WHY_NOT = "why it didn't connect"
WHY_IT_DIDNT_CONNECT = "{target} > {target2}, why it didn't connect"
ISNT_IN_YOUR_LIST = "{host} isn't in your list, so there's no setting to go to. Press a in the list to add it."
ALLOW_FOR = "Allow {add} for {host}?"
ADDED_TO_S_SAVES = "Added to {host}. s saves it, then connect again."
SSHCFG_CANT_TELL_WHICH_ENTRY = "sshcfg can't tell which entry it is, but ssh's own message names it."
ISNT_YOURS_SO_ITS_OWNER = "{path} isn't yours, so its owner has to remove the entry."
IT_TAKES_TOO_LONG = "it takes too long"
CANT_LOOK_INTO = "Can't look into {path}: {reason}"
NOTHING_TO_REMOVE_HAS = "Nothing to remove, {path} has no key for {name} now."
IF_YOU_DONT_KNOW = "If you don't know why the key changed, cancel. Someone could be in between."
SERVERS_KEY_NOW = "The server's key now: {fingerprint}"
WHAT_GOES_FROM_SAVED = "What goes from {path}, saved for {name}:"
THOSE_LINES_ARE_ALSO = "That's also saved for {others}, and goes too."
FILE_AS_IT_IS_NOW = "The file as it is now stays as {kept}"
REPLACING_ONE_THATS_THERE = ", replacing the one that's there."
FORGET_OLD_KEY_OF = "Forget the old key of {host}?"
SSH_KEYGEN_DIDNT_REMOVE = "ssh-keygen didn't remove it"
SSH_KEYGEN_TAKES_TOO_LONG = "ssh-keygen takes too long"
OLD_KEY_IS_STILL_THERE = "The old key is still there: {error}"
FORGOTTEN_THERE_BUT_HAS_KEY = "Forgotten there, but {more} has a key for {name} too. If ssh still complains when you connect, w then leads to that one."
FORGOTTEN_ASKS = "Forgotten. {asks} "
ONLY_TYPE_YES = "Only type yes if it's {fingerprint}."
RIGHT_ONE = "the right one"
IT_SHOULD_BE = "It should be {fingerprint}."

# screens: host list
OTHER_HOSTS = "Other hosts"
RECENTLY_USED = "Recently used"
USED_WHEN = ", used {when}"
USED_TIMES_LAST = ", used {count} times, last {when}"
AS_IN_FILE = "As in the file"
BY_NAME_2 = "By name"
RECENTLY_USED_FIRST = "Recently used first"
FORGET_RECENT_HOSTS = "Forget recent hosts..."
OFF = "off"
TURN_HISTORY_OFF = "Turn history off..."
ON_WORD = "on"
TURN_HISTORY = "Turn history on..."
SSHCFG_KEEPS_WHICH_HOSTS = "sshcfg keeps which hosts you connect to from here, when and how often, in {path}. Nothing else, and it never leaves this machine."
HISTORY_IS_OFF_SO_SSHCFG = "History is off, so sshcfg doesn't keep track of which hosts you use."
ORDER = "Order"
SORTED_AS_IN_FILE = "Sorted as in the file."
SORTED_BY_NAME = "Sorted by name."
RECENTLY_USED_HOSTS_GO_FIRST = "Recently used hosts go first."
NOTHING_USED_YET_HOSTS = "Nothing used yet. Hosts you connect to from now on go first."
FORGET_RECENT_HOSTS_2 = "Forget recent hosts?"
TURN_HISTORY_OFF_2 = "Turn history off?"
FORGETS_WHEN_AND_HOW_OFTEN = "Forgets when and how often you used each host, for every config."
FORGET_THEM = "forget them"
TURN_OFF = "turn off"
FORGOT_THEM = "Forgot them."
HISTORY_IS_ON_HOSTS = "History is on. Hosts you connect to from now on are remembered."
HISTORY_IS_OFF = "History is off, but what was recorded is still in {path}. Can't write that: {kept}."
HISTORY_IS_OFF_AND_FORGOTTEN = "History is off and forgotten. o in the list turns it back on."
BUT_ONLY_UNTIL_YOU_QUIT = "{done} But only until you quit. Can't write {path}: {error}"
CONNECTS = "connects"
OPENS_ITS_SETTINGS = "opens its settings"
ONLY_SELECTS = "only selects it"
AS_IN_FILE_2 = "as in the file"
RECENTLY_USED_FIRST_2 = "recently used first"
MOUSE = "Mouse"
CLICK_TO_SELECT_DOUBLE_CLICK = "Click to select, double click for what Enter does, and the wheel scrolls. While it's on, hold a key to select text with the mouse: Option in iTerm2, fn in Terminal, Shift nearly everywhere else. Off gives you that back without a key."
DOUBLE_CLICK_ON_HOST = "Double click on host"
WHAT_IT_DOES_IN_HOST = "What it does in the host list. Everywhere else it's the same as Enter."
WHEEL_SCROLLS = "Wheel scrolls"
WHETHER_WHEEL_MOVES_THROUGH = "Whether the wheel moves through lists and long texts."
ORDER_OF_LIST = "Order of the list"
HOW_HOST_LIST_IS_SORTED = "How the host list is sorted. It never changes the file. o in the list does the same."
REMEMBER_RECENT_HOSTS = "Remember recent hosts"
WHICH_HOSTS_YOU_CONNECT = "Which hosts you connect to from here, when and how often. It's in {path} and never leaves this machine. No also forgets what's there."
OFF_FOR_NOW = "  off for now"
BY_NO_MOUSE = ", by --no-mouse"
SETTINGS_OF_SSHCFG_ITSELF = "Settings of sshcfg itself"
SAVED_IN = "Saved in {path}"
MOUSE_WHEEL_IS_ON_OFF = "{the_mouse_the_wheel} is {on_off}."
MOUSE_2 = "The mouse"
WHEEL = "The wheel"
DOUBLE_CLICK_ON_HOST_NOW = "A double click on a host {values} now."
READ_ONLY_PART = ", read-only"
PROXYJUMP_FROM = "ProxyJump {via}, from {where}"
MORE_PRESS_E_TO_SEE = "... {options} more. Press e to see them"
NAME_GOT = "{name} {got}, from {where}"
NOTHING_SET = "Nothing set."
DOESNT_MATCH_FILTER_ANYMORE = "{label} doesn't match the filter anymore."
R_SHOWS_WHO_USES = ". r shows who uses it"
SORTED_BY_NAME_2 = "Sorted by name"
NO_HOSTS_YET_ADDS = "No hosts yet. Press a to add one, i to find some in shell history."
NAME_OR_VIA_BASTION = "  A name, or via:bastion  user:root  key:id_work"
GROUP_PROD = "  group:prod"
CHANGED_ON_DISK_SO = "{source} changed on disk, so that key did nothing."
NOTHING_MATCHES_FILTER_ESC = "Nothing matches the filter. / starts a new one."
NO_HOSTS_YET_ADDS_ONE = "No hosts yet. Press a to add one."
KEYS_ARE_SMALL_LETTERS = "The keys are small letters, except K in the host list. Is Caps Lock on?"
IS_ONE_YOU_MARKED_FILTER = "{label} is the one you marked, but the filter hides it."
PRESS_ANY_KEY_TO_GO_BACK = "\nPress any key to go back, or w to find out why."
SSH_IS_DONE_PRESS_ANY = "\nssh is done. Press any key to go back."

# screens: installing a key
CANT_INSTALL_KEY_IT_ISNT = "{label}: can't install a key because it isn't a single host."
SSH_DOESNT_TAKE_AS_NAME = "ssh doesn't take {alias} as a name. Rename it first, with e in the host list and then Alias."
CONFIG_MAY_HAVE_COMMANDS = "the config may have commands in it (Match exec), and ssh runs those when it connects."
SSH_CANT_USE = "ssh can't use {alias} like this, so there's no way in: {why}"
INSTALL_KEY = "Install a key on {alias}"
INSTALL_IT = "install it"
OTHER_KEY = "other key"
ALREADY_HAD_AND_LOGGING = "{alias} already had {name}, and logging in with it works."
SSH_READS_SAVED_FILE = "ssh reads the saved file, not your unsaved changes."
SAVE_THEN = "save, then {then}"
THEN_ANYWAY = "{then} anyway"
ISNT_IN_THERE_YET = "{alias} isn't in there yet."
SAVE_FIRST = "Save first?"
USED_FOR = "used for {alias}"
YOU_HAVE_NO_KEY = "You have no key in ~/.ssh yet, and it takes one to log in without a password."
WHICH_KEY = "Which key?"
NEW_KEY_4 = "New key..."
INSTALL_KEY_2 = "Install a key"
ONLY_PUBLIC_HALF_GOES = "Only the public half goes to the server, the .pub file. The private key stays here."
PATH_TO_KEY = "Path to a key"
PRIVATE_KEY_OR_ITS_PUB = "The private key or its .pub, either will do."
NAME_PUB_BELONGS = "{name}.pub belongs to another key"
WITH_THAT_ON_SERVER_OTHER = "With that on the server, the other key could log in there and {name} couldn't. sshcfg can send the right half, which it got from the key itself."
SSH_GOES_BY_PUB_TOO = "ssh goes by the .pub too, so logins with {name} only work once you replace that file or delete it."
SEND_RIGHT = "send the right one"
MOVE_IT_AWAY_AND_PRESS = "{pub} {e}. Move it away and try again to make a new one from the key."
CANT_READ_PUB_STRERROR = "Can't read {pub}: {strerror}"
THERES_NO_KEY = "There's no key at {path}."
HAS_NO_PUB_FILE = "{name} has no .pub file"
THATS_PUBLIC_HALF_PART_SERVER = "That's the public half, the part a server needs. ssh-keygen can get it from the key, and asks for the passphrase if there is one."
NEW_FILE_WOULD_BE = "The new file would be {pub}."
WRITE_FILE = "write the file"
ONLY_USE_IT_NOW = "only use it now"
SSH_KEYGEN_COULDNT_GET_PUBLIC = "ssh-keygen couldn't get the public half of {name}, so there's nothing to install."
CANT_WRITE_YOU_CAN_STILL = "Can't write {pub}: {strerror}. You can still use the key this time."
SSH_COPY_ID_ISNT = "ssh-copy-id isn't on this computer."
SSH_COPY_ID_DOESNT_RUN = "ssh-copy-id doesn't run here."
YOUR_SSH_COPY_ID = "Your ssh-copy-id is too old for this."
SSH_COPY_ID_COULD_MISTAKE = "ssh-copy-id could mistake another key for this one."
SSH_COPY_ID_COULD_MISTAKE_FOR = "ssh-copy-id could mistake {others} for this one. {alias} uses that too."
SSH_COPY_ID_WOULD_TAKE = "ssh-copy-id would take a login with your certificate for one with this key."
SSH_COPY_ID_CANT_USE = "ssh-copy-id can't use this key file."
AS_YOUR_CONFIG_HAS = "{alias}, as your config has it"
KEY_PUB = "Key     {name}.pub  {kind}"
SERVER_WHERE = "Server  {where}"
PORT_PORT = ", port {port}"
THEN = ", then "
THROUGH_WHICH_MAY_ASK = "Through {names}, which may ask for a password too, more than once"
THROUGH_ITS_PROXY_COMMAND = "Through its proxy command"
YOUR_CONFIG_TURNS_OFF_WAY = "Your config turns off a way to log in with a password here. This allows it just this once."
YOUR_CONFIG_HAS_KEYS_TURNED = "Your config has keys turned off here, so ssh won't use it until you change that."
ADDS_PUBLIC_KEY_TO_SSH = "Adds the public key to ~/.ssh/authorized_keys on the server, the keys that may log in as {user}. The private key stays here."
THAT_USER = "that user"
PLAIN_SSH_DOES_IT_INSTEAD = "{how} Plain ssh does it instead and asks for your password there."
SSH_COPY_ID_DOES = "ssh-copy-id does it. It tries the key first, which can ask for the key's passphrase, and then asks for your password there."
SSHCFG_NEVER_SEES = "sshcfg never sees what you type."
CANT_WRITE_TO_TEMPORARY_FOLDER_STRERROR = "Can't write to the temporary folder: {strerror}"
THAT_DIDNT_WORK_PRESS_ANY = "\nThat didn't work. Press any key to go back."
CANT_RUN = "Can't run {args}: {strerror}"
INSTALLING_PUB = "Installing {name}.pub on {alias}"
YOU_STOPPED = "you stopped it."
SSH_COPY_ID_COULDNT_LOG = "ssh-copy-id couldn't log in or the server didn't take it. Enter in the host list connects, to see if that works."
SSH_COULDNT_CONNECT_OR_LOG = "ssh couldn't connect or log in. Enter in the host list connects, to see if that works."
SSH_GOT_IN_BUT_SERVER = "ssh got in, but the server didn't take it. It may not let you run commands or write to ~/.ssh."
ISNT_INSTALLED = "{name} isn't installed on {alias}: {why}"
ALREADY_HAD = "{alias} already had {name}"
INSTALLED_ON = "Installed {name} on {alias}"
CHECK_THAT_IT_WORKS = "Check that it works?"
ALIAS_ALREADY_HAD_NAME = "{alias} already had {name}."
IS_ON_NOW = "{name} is on {alias} now."
THIS_LOGS_IN_WITH_KEY = "This logs in with the key and right out again. If the key has a passphrase, ssh asks for that."
CHECK_IT = "check it"
NO_NEED = "no need"
LOGGING_IN = "Logging in to {alias} with {name}"
BUT_SSH_DIDNT_START = "{done}, but ssh didn't start to check it."
BUT_LOGGING = "{done}, but logging in with it didn't work: {said}"
SSH_GAVE_NO_REASON = "ssh gave no reason"
LOGGING_IN_WITH_IT_WORKS = "{done}. Logging in with it works."
SSH_GOT = "{done}. ssh got in with another key this time, so sshcfg can't tell if this one works."
IS_SET_TO_USE = "{said} {alias} is set to use it, s saves that."
SSH_DOESNT_KNOW_TO_USE = "{said} ssh doesn't know to use it for {alias} yet. Add IdentityFile {path} to it in {file_name}, which is read-only here."
ISNT_SET_TO_USE = "{alias} isn't set to use this key yet, so ssh may never try it."
THIS_ALSO_SETS = "This also sets it for {names}. They share their settings."
USES_IT_NOW_S_SAVES = "{said} {alias} uses it now. s saves that, u undoes it."

# screens: testing hosts
SSH_LOGS_IN_TO_EACH = "ssh logs in to each one and leaves again, without running anything there. Servers log that, and some block you for a while after too many failed logins."
CONFIG_HAS_MATCH_EXEC = "The config has Match exec, or an Include sshcfg can't follow. Testing runs any Match exec commands in it, same as connecting does."
TEST_HOSTS = "Test {hosts}?"
TEST = "test"
CANT_TEST_IT_ISNT_SINGLE = "{label}: can't test because it isn't a single host."
NO_HOST_TO_TEST = "No host to test."
CANT_TEST = "Can't test: {strerror}"
WITHOUT_SSHCFG_CANT_USE = "Without {unread}, sshcfg can't use that one here."
TESTING = "testing"
WAITING = "waiting"
WILL_ASK_YOU_SOMETHING = "will ask you something"
DONT_WORK = "don't work"
DOESNT_WORK_2 = "doesn't work"
TESTING_TO_GO = "Testing, {left} to go. {counts}"
WITH_YOUR_UNSAVED_CHANGES_ABOVE = "With your unsaved changes. {above}"
ENTER_TEST_AGAIN = "Enter test again  "
ENTER_WHAT_TO_DO = "Enter what to do  "
ENTER_ITS_SETTINGS = "Enter its settings  "
ENTER_CONNECT = "Enter connect  "
SPACE_DETAILS_T_TEST_AGAIN = "Space details  t test again  "
TARGET_TEST = "{target} > Test"
STOPPED = "Stopped."
STOPPED_ESC_AGAIN_GOES_BACK = "Stopped. Esc again goes back to the list."
ISNT_DONE_YET = "{alias} isn't done yet."
WHAT_SSH_SAYS_2 = "What ssh says:"
STILL_TESTING_OLD_VERSION_CANT = "Still testing the old version. Can't use the new one: {strerror}"
ISNT_IN_LIST_ANYMORE = "{alias} isn't in the list anymore."
CONNECTED_SINCE = "connected since"
IT_WAS_T_TESTS = "It was: {text}. t tests it again."
CHANGED_SINCE = "changed since"
IT_WAS_T_TESTS_IT = "It was: {text}. t tests it with your changes."

# screens: another way to connect
CANT_READ_CONFIG_STRERROR = "Can't read the config: {strerror}"
ENTER_C_COPY_COMMAND = "Enter {start_change}  c copy command"
START = "start"
CHANGE = "change"
X_AS_IN_CONFIG = "  x as in config"
P_PUT_IN_CONFIG = "  p put in config"
ESC_BACK_PART = "  Esc back"
ANOTHER_WAY = "{target} > {alias}, another way"
ONLY_THIS_TIME_CONFIG_STAYS = "Only this time. The config stays as it is."
IF_YOU_NEED_THIS_AGAIN = "If you need this again, p puts it in the config."
SSH_WONT_TAKE = "ssh won't take this: {error}"
C_SHOWS = " ... c shows all of it"
COMMAND_PART = " Command "
JUST_THIS_TIME = "Just this time"
ITS_PROXY_COMMAND = "its proxy command"
SSHS_STANDARD_ONES = "ssh's standard ones"
AS_USER = "as {user}"
WITH_KEY = "with {key}"
DIRECTLY = "directly"
THROUGH_JUMP = "through {jump}"
CONNECT = "Connect"
LOGGING_OUT_BRINGS_YOU_BACK = "Logging out brings you back here."
RUN_IT = "Run it"
WHEN_ITS_DONE_YOU_SEE = "When it's done you see what it said, and a key brings you back."
BROWSE_FILES = "Browse files"
LS_AND_CD_LOOK_AROUND = "ls and cd look around, get and put copy files, bye brings you back."
OPEN_FORWARDS = "Open the forwards"
THEY_STAY_OPEN_UNTIL = "They stay open until you press Ctrl-C."
LOGS_IN = "Logs in to {it}. {then}"
CONNECT_AS_USUAL = "Connect as usual"
SHELL_ON_SERVER = "A shell on the server."
RUNS_THATS_IN_CONFIG = "Runs {own}, as set in the config."
RUN_ONE_COMMAND = "Run one command"
RUNS_ONE_COMMAND_ON_SERVER = "Runs one command on the server instead of a shell."
STARTS_SFTP_TO_LOOK_AROUND = "Starts sftp, to look around on the server and copy files both ways. It opens no forwards."
ONLY_ITS_FORWARDS = "Only its forwards"
NO_SHELL_ONLY_FORWARDS = "No shell, only the forwards. "
IN_CONFIG = "In the config: {ports}."
CONFIG_HAS_NONE = "The config has none for this host, so it takes a port from you."
WHAT_TO_DO = "What to do"
NEEDS_TERMINAL = "    [{n}] Needs a terminal"
NEEDS_TERMINAL_2 = "Needs a terminal"
FOR_COMMANDS_THAT_FILL_SCREEN = "For commands that fill the screen or ask you something, like top, vim or sudo."
LOG_IN_AS_SOMEBODY_ELSE = "Log in as somebody else."
LOG_IN_WITH_JUST = "Log in with just this key. ssh offers the server no other one, not from the config and not from your agent. If the server doesn't want it, it may still ask for a password."
NEXT_TO_CONFIG_SSH_WOULD = " Next to the config ssh would offer its keys too, so the command does without it and spells out the rest."
NOTHING_DIRECTLY = "nothing, directly"
GO_THROUGH_ANOTHER_HOST = "Go through another host, or straight there if there's one in between now. The jump host itself logs in with its own settings."
FORWARD_PORT = "Forward a port"
NONE_EXTRA = "none extra"
WHAT_CONNECTS = "What connects to {ends} on this machine ends up at {ends2}, as {alias} sees it."
REACH_PORT_ON_SERVER = "Reach a port on the server, or on a machine behind it, from here for as long as you're connected."
FORWARDS_IN_CONFIG_OPEN_TOO = " Forwards in the config open too."
DEBUGGING_OUTPUT = "Debugging output"
SSH_TELLS_WHAT_IT_DOES = "ssh tells what it does: the address, the keys it tries, what the server answers. To find out why a login fails."
COMMAND_TO_RUN_ON_SERVER = "Command to run on the server"
LIKE_UPTIME_OR_DF_H = "Like uptime or: df -h / | tail -1. The server's shell gets it exactly like that."
ONLY_THIS_TIME_X = "Only this time. x on the row goes back to what the config says."
USER_CHECK_VALUE = "User {check_value}"
ONLY_THIS_KEY_GETS_OFFERED = "Only this key gets offered, and only this time."
NO_PRIVATE_KEYS_IN_SSH_IF = "No private keys in ~/.ssh. If yours is somewhere else, enter its path."
SSH_WOULD_FILL = "ssh would fill in the ${ in there. Rename the file, or pick another."
THERES_NO_FILE = "There's no file {full}."
THATS_PUBLIC_HALF = "That's the public half. It only works if your agent has the private one."
ONLY_THIS_TIME_JUMP_HOST = "Only this time. The jump host logs in with its own settings, not the user or key you pick here."
ADDRESS_OR_USER_ADDRESS_PORT = "An address or user@address:port. Several with commas, the nearest first."
THATS_NOT_JUMP_HOST_TYPE = "That's not a jump host. Type it like ops@bastion.example.com:22."
N_5432_MAKES_SERVERS_PORT = "5432 makes the server's port 5432 reachable as localhost:5432 here. 8080:80 makes its port 80 reachable as 8080. 8080:db1:80 goes on to db1, as the server knows it."
IS_GONE_AND_WITHOUT = "{key} is gone, and without it ssh would offer other keys."
THERES_NOTHING_TO_OPEN_PICK = "There's nothing to open. Pick a port under Forward a port."
FORWARDS_FOR_THEY_STAY_OPEN = "Forwards for {alias}. They stay open until you press Ctrl-C. ssh says below if one can't open."
ENDED_WITH_STATUS = "Ended with status {status}. "
SSH_IS_DONE = "ssh is done. "
ENDED_PRESS_ANY_KEY = "\n{ended}Press any key to go back."
THERE_ARE_CHARACTERS = "There are characters in it that don't show, so it isn't safe to paste."
SENT_TO_YOUR_TERMINALS = "Sent to your terminal's clipboard. Some terminals ignore that and sshcfg can't tell. If pasting gives you something else, select the command above."
SENT_TO_YOUR_TERMINALS_CLIPBOARD = "Sent to your terminal's clipboard. Some terminals\nignore that and sshcfg can't tell. If pasting gives you\nsomething else, select the command above.\n"
THIS_TERMINAL_HAS_NO_CLIPBOARD = "This terminal has no clipboard. Select the command above to copy it.\n"
PRESS_ANY_KEY_TO_GO_END = "Press any key to go back."
NOTHING_TO_PUT_IN_CONFIG = "Nothing to put in the config. A user, key, jump host or port you pick here can go there."
NOT_SETS_IT_FIRST = "Not {label}: {line_name} sets it first, and ssh takes the first one."
INSTEAD_OF = ", instead of {gone}"
SSH_KEEPS_OFFERING_KEYS = "ssh keeps offering the keys from {where} too, and those add up."
THESE_SETTINGS_AND_CHANGES_TOO = "{others} {share_shares} these settings and changes too."
PUT_THIS_IN_CONFIG = "Put this in the config for {alias}?"
PUT_IT = "put it in"
ITS_IN_CONFIG_NOW = "It's in the config now. In the host list, s saves it and u takes it back."

# startup
SSHCFG_TEXT = "sshcfg: {text}"
SAVE_OF_SEVERAL_FILES_GOT = "a save of several files got cut off, and sshcfg {e}."
ONCE_THAT_WORKS_AGAIN_RESTART = "\nOnce that works again, restart sshcfg to finish the save or take it back."
PRESS_ENTER_TO_GO = "Press Enter to go on. "
IT_ISNT_PRIVATE = "it isn't private to you"
SAVE_OF_SEVERAL_FILES_GOT_CUT = "a save of several files got cut off, and what it left behind can't be used: {why}"
LOOK_AT_YOUR_CONFIG = "\nLook at your config and the files it includes. If they're right, delete {name}\nUntil then sshcfg can only save one file at a time."
LAST_SAVE_GOT_CUT_OFF = "The last save got cut off, so only some of these files are new:\n"
SAVED_WORD = "saved"
NOT_SAVED_YET_2 = "not saved yet"
CHANGED_SINCE_STAYS = "changed since, stays as it is"
FINISH_SAVE_OR_TAKE = "Finish the save, or take it back? [f/t] "
DONE_EVERYTHING_IS_SAVED = "Done, everything is saved"
DONE_EVERYTHING = "Done, everything is as it was before the save"
EXCEPT_FOR = ", except for {left}."
THAT_DIDNT_WORK = "that didn't work: {strerror}. You can try again"
THIS_CONFIG_HAS_MATCH_EXEC = "This config has Match exec, or an Include sshcfg can't follow.\nChecking it with ssh runs any Match exec commands in it."
CHECK_IT_Y_N = "Check it? [y/N] "

# without the interface
CANT_WRITE_OUTPUT = "can't write the output: {strerror}"
NOTE_IS_SET_UP_MORE = "note: {name} is set up more than once, on lines {at}. For most options ssh uses the first value it finds."
IT_HAS_MATCH_EXEC = "it has Match exec, or an Include sshcfg can't follow, and checking runs those commands. Run this in a terminal to be asked about it"
YOU_SAID = "you said no"
NOT_CHECKED_SSH_NOT_FOUND = "not checked, ssh not found"
BAD_OWNER_OR_PERMISSIONS_MAKE = "{path}: Bad owner or permissions. Make sure it's yours and run: chmod go-w {path2}"
NOT_CHECKED_ARGS = "not checked, {args}"
NOT_CHECKED_2 = "not checked"
DOESNT_EXIST_NOTHING_TO_CHECK = "{path}: doesn't exist, nothing to check"
PATH_OK = "{path}: OK"
LINE_SAYS = "\nLine {at} says: {raw}"
OPEN_IN_NOW_Y_N = "Open {file} in {name} now? [Y/n] "
MANAGE_SSH_CONFIG = "Manage ~/.ssh/config from the terminal."
ONLY_SHOW_HOSTS_THAT_MATCH = "only show hosts that match, like / does"
USE_THIS_CONFIG_INSTEAD = "use this config instead of ~/.ssh/config"
PRINT_ALIASES_ONE_PER_LINE = "print the aliases, one per line"
WITH_LIST_ALIAS_ADDRESS_USER = "with --list: alias, address, user and key, separated by tabs"
PRINT_WHAT_SSH_REJECTS = "print what ssh rejects in the config"
LEAVE_MOUSE_TO_TERMINAL = "leave the mouse to the terminal this time"
SSHCFG_VERSION = "sshcfg {version}"
USE_EITHER_LIST_OR_CHECK = "use either --list or --check"
LONG_GOES_WITH_LIST = "--long goes with --list"
FILTER_ONLY_WORKS_WITHOUT_LIST = "a filter only works without --list and --check"
F_NEEDS_NAME_OF_CONFIG = "-F needs the name of a config"
THIS_PYTHONS_CURSES_HAS = "this Python's curses has no wide character support, try another Python 3"
SSH_REJECTS_BAD_OWNER = "ssh rejects {path}: Bad owner or permissions. Somebody else could have changed it, so look through it first. Then make sure it's yours and run: chmod go-w {path2}"
NEEDS_TERMINAL_3 = "needs a terminal"
SSH_REJECTS_FIX = "ssh rejects {path}, fix it in an editor first:"
CANT_USE_THIS_TERMINAL = "can't use this terminal: it can't move the cursor (TERM={environ})"
CANT_USE_THIS_TERMINAL_E = "can't use this terminal: {e}"
SSHCFG_KEPT_YOUR_UNSAVED_EDITS = "sshcfg: kept your unsaved edits, open the config again to pick them up"

# more that's used all over, and longer ones the code tells apart by name
NOT_CHECKED = "Not checked by ssh"
SMALL = "Terminal too small, needs 60x10"
SMALL_AND_UNSAVED = "Unsaved changes. Make it bigger to quit"
SHARED = "Shared settings"
NOTE_HELP = "Anything you want to remember about this host. ssh ignores it."
HELP = "  ? help"
HEADING = "#### {} ####"  # for a file that has none to copy
BAD_TITLE = "sshcfg wouldn't recognize that as the name of a group later. Try other words."
SWAPPED = "it changed or went away"
UNKNOWN = "this ssh doesn't have the option"  # not a verdict on the value, it can be right for another ssh
NEEDS_CONSENT = "the config now has Match exec, or an Include sshcfg can't follow. Restart sshcfg to choose whether to check it."
_SHORT_RSA = "It never takes less than 1024 bits, and RequiredRSASize can ask for more."


class Field(NamedTuple):
    """An option with its own row in the form: how to show it, edit it and write it."""
    key: str  # lowercase name, what Line.key gives
    name: str  # as we write it, and as ssh_config(5) spells it, but for HostName
    group: str  # one of GROUPS
    label: str  # what the form calls it
    type: str  # bool, enum, int, text, user, keys, list
    syntax: str  # single: quoted as one arg, multi: verbatim, raw: verbatim and no comments
    repeat: str | None  # lines: every line counts, one_line: only the first does, but it holds several values
    choices: tuple[str, ...]
    custom: bool  # enum that also takes free text
    help: str


def _f(name: str, group: str, label: str, help: str, type: str = "text", syntax: str = "single",
       repeat: str | None = None, choices: str = "", custom: bool = False) -> Field:
    """A Field with the usual defaults. The arguments are its attributes, see there.

    choices is one string, split at spaces.
    """
    return Field(name.lower(), name, group, label, type, syntax, repeat,
                 tuple(choices.split()), custom, help)


_C, _A, _H, _W, _S = GROUPS = ["Connection", "Authentication", "Host keys", "Forwarding", "Session"]

FIELDS = [
    _f("HostName", _C, "Address",
       "The real address to connect to: a DNS name or an IP. If unset, ssh uses the alias itself as the address."),
    _f("User", _C, "User",
       "The account to log in as on the remote machine. If unset, ssh uses your local username.", "user"),
    _f("Port", _C, "Port",
       "The port the remote ssh server listens on. The default is 22, so only set this if the server was moved.",
       "int"),
    _f("ProxyJump", _C, "Jump through",
       "Reach this host by going through another one first, like a bastion. Takes an alias or [user@]host[:port], "
       "commas between several hops. none cancels a jump set elsewhere.", syntax="multi"),
    _f("ProxyCommand", _C, "Proxy command",
       "Connect through a program, for cloud tunnels and SOCKS or HTTP proxies: nc -X 5 -x localhost:1080 %h %p. "
       "ssh fills in address and port. Taken literally, don't quote it. Not together with Jump through.", syntax="raw"),
    _f("AddressFamily", _C, "Address family",
       "Which kind of IP address to use: inet for IPv4 only, inet6 for IPv6 only, any, the default, for either. "
       "Try inet if connecting hangs on broken IPv6.", "enum", choices="any inet inet6"),
    _f("Compression", _C, "Compress traffic",
       "Compress everything sent over the connection. Helps on slow links, wastes CPU on fast ones. Off by default.",
       "bool"),
    _f("ConnectTimeout", _C, "Connect timeout",
       "How long to wait for the server before giving up, in seconds or like 2m. "
       "If unset, the system's own timeout applies, which can be over a minute."),
    _f("ServerAliveInterval", _C, "Keepalive interval",
       "Check on the server after hearing nothing for this long, in seconds or like 2m. Stops firewalls from dropping idle "
       "sessions and notices dead connections. 0, the default, is off."),
    _f("ServerAliveCountMax", _C, "Keepalive misses",
       "How many keepalive checks can go unanswered before ssh disconnects. The default is 3. "
       "Does nothing unless Keepalive interval is set.", "int"),

    _f("IdentityFile", _A, "Private keys",
       "The private keys to log in with, tried in order, along with any set in Defaults. "
       "If none are set, ssh tries the standard names such as ~/.ssh/id_ed25519.", "keys", repeat="lines"),
    _f("IdentitiesOnly", _A, "Only offer these keys",
       "Offer only the keys set in the config, not every key your agent holds. "
       "Fixes 'Too many authentication failures' when you have a lot of keys. Off by default.", "bool"),
    _f("AddKeysToAgent", _A, "Add keys to agent",
       "Hand a key to ssh-agent after its first use, so you type the passphrase once. ask checks with you first, "
       "confirm makes the agent ask on every use. A time like 1h sets when it's forgotten. Off by default.",
       "enum", syntax="multi", choices="yes no ask confirm", custom=True),
    _f("IdentityAgent", _A, "Agent socket",
       "Get keys from the ssh-agent at this socket, not the one in $SSH_AUTH_SOCK, which is the default. "
       "For password managers and other apps that hold your keys. They tell you the path. none uses no agent."),
    _f("ForwardAgent", _A, "Forward agent",
       "Let the remote host use your local ssh-agent, to ssh onward with your keys. Anyone with root there can use "
       "them too while you're connected, so only for hosts you trust. Off by default. Also takes an agent socket.", "enum",
       choices="yes no", custom=True),
    _f("UseKeychain", _A, "Use macOS keychain",
       "Save key passphrases in the macOS keychain and read them from there, so you aren't asked again. "
       "Off by default. Only Apple's ssh knows this option.", "bool"),
    _f("PubkeyAuthentication", _A, "Public key login",
       "Whether to try logging in with keys. On by default. unbound and host-bound (OpenSSH 8.9 and up) also use "
       "keys, but turn off or on an extension that restricted agent forwarding needs. You rarely want either.",
       "enum", choices="yes no unbound host-bound"),
    _f("PubkeyAcceptedAlgorithms", _A, "Key signatures",
       "Which signature types your keys may use. Set +ssh-rsa if a server older than OpenSSH 7.2 turns down your "
       "RSA key: ssh dropped that type as too weak, and + adds it to the defaults. Without + your list replaces them."),
    _f("PasswordAuthentication", _A, "Password login",
       "Whether ssh may use the plain password method. On by default. Many servers ask through keyboard-interactive "
       "instead. To never be asked, set Method order to publickey.",
       "bool"),
    _f("PreferredAuthentications", _A, "Method order",
       "Which login methods to try, in order, separated by commas: publickey,keyboard-interactive,password. "
       "Methods you leave out aren't tried. By default ssh tries keys before passwords."),

    _f("StrictHostKeyChecking", _H, "Unknown host keys",
       "What to do when a server's identity is new. ask (default) checks with you, yes refuses, accept-new trusts it. "
       "Those all refuse a changed key. no and off trust new keys and connect even if a key changed, which is risky.",
       "enum", choices="yes accept-new ask no off"),
    _f("UserKnownHostsFile", _H, "Known hosts files",
       "The files where ssh remembers the identity of servers you've connected to. New ones go in the first file. "
       "The default is ~/.ssh/known_hosts, then known_hosts2 there. /dev/null forgets them, for throwaway machines.", "list", repeat="one_line"),
    _f("HashKnownHosts", _H, "Hash known hosts",
       "Scramble host names saved in the known hosts file, so someone who reads it can't see where you connect. "
       "Only affects new entries. Off by default.", "bool"),
    _f("HostKeyAlgorithms", _H, "Host key types",
       "Which types of host key to accept, best first. Set +ssh-rsa if an old server fails with "
       "'no matching host key type found': + adds that weak old type to the defaults. "
       "Without + your list replaces them."),

    _f("LocalForward", _W, "Local forwards",
       "Open a port on this machine that leads to an address the server can reach. 8080 localhost:80 makes the "
       "server's port 80 show up here as localhost:8080. Usually only this machine can use it, *:8080 opens it to others.", "list", "multi", "lines"),
    _f("RemoteForward", _W, "Remote forwards",
       "The reverse: open a port on the server that leads to an address this machine can reach. "
       "9000 localhost:3000 lets the server use your local port 3000 as its port 9000.", "list", "multi", "lines"),
    _f("DynamicForward", _W, "SOCKS proxies",
       "Open a local SOCKS proxy on this port, like 1080. Programs pointed at it, such as a browser, reach the "
       "network as if they ran on the server.", "list", "multi", "lines"),
    _f("ExitOnForwardFailure", _W, "Require forwards",
       "Disconnect if a forward can't be set up, usually because the port is taken. Otherwise ssh only warns. Good "
       "for connections you open just for the tunnel. Off by default.", "bool"),
    _f("ForwardX11", _W, "Forward X11",
       "Show the server's graphical programs on your own screen. Needs an X server here, XQuartz on a Mac. Root "
       "there can get at your screen too, so only for hosts you trust. Off by default.", "bool"),

    _f("RequestTTY", _S, "Allocate a terminal",
       "Whether the remote side gets a terminal. auto, the default, does so for login shells. Use yes or force "
       "when a remote command is interactive, like top or tmux. no never does.", "enum", choices="no yes force auto"),
    _f("RemoteCommand", _S, "Remote command",
       "Run this instead of a login shell, like tmux new -A -s main. Taken literally, don't quote it, %% is a percent "
       "sign. Interactive ones need Allocate a terminal. While it's set, ssh host command, git and rsync fail.",
       syntax="raw"),
    _f("SendEnv", _S, "Send variables",
       "Pass these local environment variables to the server, wildcards allowed: LANG LC_*. "
       "The server has to be set up to accept them, or it ignores them.", "list", "multi", "lines"),
    _f("SetEnv", _S, "Set variables",
       "Set environment variables on the server, as NAME=value. "
       "The server has to be set up to accept them, or it ignores them.", "list", repeat="one_line"),
    _f("ControlMaster", _S, "Share connections",
       "Reuse one connection for several sessions to the same host, so later ones open at once without logging in. "
       "auto is the usual choice. Needs a Shared socket path. Off by default.", "enum",
       choices="no yes ask auto autoask"),
    _f("ControlPath", _S, "Shared socket path",
       "Where to put the socket that shared connections go through. ~/.ssh/cm-%C is a good value: "
       "%C becomes a unique code for each host, port and user. If unset or none, nothing is shared."),
    _f("ControlPersist", _S, "Keep shared open",
       "Keep a shared connection open after you log out, so the next one is instant. yes keeps it until you stop it, "
       "a time like 10m closes it once idle that long. no, the default, closes it with the first session.", "enum",
       choices="yes no", custom=True),
]


class Option(NamedTuple):
    """An option without its own row. Just enough to explain it and offer its values."""
    name: str
    help: str
    choices: tuple[str, ...]
    custom: bool  # takes other values too


def _o(name: str, help: str, choices: str = "", custom: bool = False) -> Option:
    """An Option, see there for the arguments. choices is one string like in _f()."""
    return Option(name, help, tuple(choices.split()), custom)


# the ones that don't get a row until somebody sets them. Together with FIELDS that's all ssh has
MORE = {o.name.lower(): o for o in [
    _o("BatchMode", "Never ask for anything, not even a password or a new host key, and fail instead. For scripts, where "
       "nobody is there to answer. Off by default.", "yes no"),
    _o("BindAddress", "Connect from this source address, for a machine that has several. By default the system picks one."),
    _o("BindInterface", "Connect through this network interface, like en0 or eth1, for a machine that has several. "
       "By default the system picks one."),
    _o("CanonicalDomains", "The domains to try behind a short name, separated by spaces: example.com corp.example.com. "
       "Only counts when CanonicalizeHostname is on."),
    _o("CanonicalizeFallbackLocal", "What to do if a short name isn't in any of the CanonicalDomains. yes, the default, "
       "leaves it to the system's own lookup. no gives up right away.", "yes no"),
    _o("CanonicalizeHostname", "Turn short names into full ones with DNS and CanonicalDomains, then read the config again "
       "for the full name. yes skips hosts behind a jump host or proxy, always includes them. Off by default.",
       "yes no always"),
    _o("CanonicalizeMaxDots", "Names with more dots than this count as full already, so CanonicalizeHostname leaves them "
       "alone. The default is 1."),
    _o("CanonicalizePermittedCNAMEs", "Which DNS aliases CanonicalizeHostname may follow, as from:to pairs of domains: "
       "*.a.example.com:*.b.example.com. none, the default, follows none."),
    _o("CASignatureAlgorithms", "Which signature types to accept from an authority that signs host certificates, separated "
       "by commas. + in front adds to the defaults, - removes from them. Only for servers with certificates."),
    _o("CertificateFile", "A certificate to log in with, signed by an authority the server trusts. It goes together with "
       "its private key. ssh finds one named like the key with -cert.pub behind it by itself. Several add up."),
    _o("ChannelTimeout", "Close things that have been idle this long, as type=time: session=30m ends an idle shell, "
       "global=1h the whole connection. Separate several with spaces. By default nothing gets closed."),
    _o("CheckHostIP", "Also remember each server's IP address with its key, and warn if they stop matching. Annoying for "
       "servers whose address changes. Off by default since OpenSSH 8.5.", "yes no"),
    _o("Ciphers", "Which encryption to use, best first, separated by commas. + in front adds to the defaults, for old "
       "servers that fail with 'no matching cipher found': +aes128-cbc. - removes, ^ moves to the front."),
    _o("ClearAllForwardings", "Drop every port forward the config sets. Meant for the command line, to connect once "
       "without them: ssh -o ClearAllForwardings=yes web1. Off by default.", "yes no"),
    _o("ConnectionAttempts", "How many times to try connecting, one second apart, before giving up. The default is 1. "
       "Useful in scripts that reach a server that is still starting."),
    _o("EnableEscapeCommandline", "Allow ~C in a session, which opens a small prompt to add or remove port forwards "
       "without reconnecting. Off by default.", "yes no"),
    _o("EnableSSHKeysign", "Lets HostbasedAuthentication use this machine's own key. ssh only looks at it in the "
       "system-wide config, so it does nothing in yours.", "yes no"),
    _o("EscapeChar", "The key that starts ssh's own commands in a session, at the start of a line: ~. hangs up a stuck "
       "connection. ~ is the default, ^ and a letter means Ctrl, none turns it off."),
    _o("FingerprintHash", "How to show key fingerprints. sha256 is the default, md5 helps to compare with an old list.",
       "sha256 md5"),
    _o("ForkAfterAuthentication", "Go to the background once you're logged in, like ssh -f. ssh refuses it without a "
       "Remote command, or SessionType none for a tunnel. Off by default.", "yes no"),
    _o("ForwardX11Timeout", "How long new windows are accepted with Forward X11, like 1h. Ones already open stay. The "
       "default is 20 minutes, 0 means no limit. Doesn't matter with ForwardX11Trusted."),
    _o("ForwardX11Trusted", "Give the server's graphical programs full access to your screen and keyboard, like ssh -Y. "
       "Some don't work without it. Only for servers you trust completely. Off by default.", "yes no"),
    _o("GatewayPorts", "Let other machines on your network use your Local forwards and SOCKS proxies. By default only this "
       "machine can. For a single one, put *: in front of its port instead.", "yes no"),
    _o("GlobalKnownHostsFile", "Where to look for server keys the administrator of this machine collected for everybody. "
       "Usually /etc/ssh/ssh_known_hosts. ssh only reads these, new keys go in your own file."),
    _o("GSSAPIAuthentication", "Log in with a Kerberos ticket, as in many company and university networks. Off by default. "
       "Turning it off where the system has it on can make connecting faster.", "yes no"),
    _o("GSSAPIDelegateCredentials", "Pass your Kerberos ticket on to the server, so you can go on from there without "
       "logging in again. The server can use it as you, so only where you trust it. Off by default.", "yes no"),
    _o("GSSAPIKeyExchange", "Let Kerberos vouch for the server too, so there's no host key to check. Not in every ssh, "
       "Debian and Fedora add it. Off by default.", "yes no"),
    _o("GSSAPIClientIdentity", "Which Kerberos identity to log in with, if you have tickets for several. By default the "
       "main one. Not in every ssh, Debian and Fedora add it."),
    _o("GSSAPIServerIdentity", "Which Kerberos identity the server should have, if it isn't the one that goes with its "
       "name. Not in every ssh, Debian and Fedora add it."),
    _o("GSSAPITrustDns", "Let DNS turn the name you typed into the one Kerberos knows the server by. Whoever controls DNS "
       "can then send you elsewhere. Off by default. Not in every ssh, Debian and Fedora add it.", "yes no"),
    _o("GSSAPIRenewalForcesRekey", "Pass a renewed Kerberos ticket on to servers you're still connected to. Off by "
       "default. Not in every ssh, Debian and Fedora add it.", "yes no"),
    _o("GSSAPIKexAlgorithms", "Which methods GSSAPIKeyExchange may use, best first, separated by commas. Not in every ssh, "
       "Debian and Fedora add it."),
    _o("HostbasedAcceptedAlgorithms", "Which signature types HostbasedAuthentication may use, separated by commas. + in "
       "front adds to the defaults, - removes from them."),
    _o("HostbasedAuthentication", "Log in because the server trusts this whole machine, not because of your key. Needs "
       "setting up by the administrators on both ends. Off by default.", "yes no"),
    _o("HostKeyAlias", "Remember the server's key under this name instead of its address. Stops false alarms when several "
       "servers share one address, like tunnels that all end at localhost."),
    _o("IgnoreUnknown", "Options ssh should skip instead of refusing the config, like UseKeychain in a file you share with "
       "Linux. Separated by commas, * works. Only counts for lines below it, so put it at the top."),
    _o("IPQoS", "How urgent to mark the traffic for routers: one value, or two for shells and for everything else, like "
       "ef none. Some networks drop marked traffic. If connections hang after login, try none."),
    _o("KbdInteractiveAuthentication", "Whether the server may ask you questions, like a password or a one-time code. On "
       "by default. Many servers ask for the password this way.", "yes no"),
    _o("KbdInteractiveDevices", "Which kinds of questions to accept with KbdInteractiveAuthentication, separated by "
       "commas: pam or bsdauth. By default the server decides."),
    _o("KexAlgorithms", "How to agree on a secret when connecting, best first, separated by commas. + in front adds to the "
       "defaults, for old servers that fail with 'no matching key exchange method found'. - removes."),
    _o("KnownHostsCommand", "A program that prints known server keys, on top of the known hosts files. For companies that "
       "keep them in one place. Give the full path, %H stands for the host name."),
    _o("LocalCommand", "Run this on your machine once you're connected, for example to rename the terminal window. %n "
       "stands for the alias. Only counts when PermitLocalCommand is yes."),
    _o("LogLevel", "How much ssh tells you about what it does. DEBUG shows each step, handy when logging in fails, and "
       "QUIET hides even warnings. The default is INFO.", "QUIET FATAL ERROR INFO VERBOSE DEBUG DEBUG2 DEBUG3"),
    _o("LogVerbose", "Detailed messages for single parts of ssh's own source code, as file:function:line. For people who "
       "debug ssh itself. LogLevel is the one for everything else."),
    _o("MACs", "How to protect traffic against changes on the way, best first, separated by commas. + in front adds to the "
       "defaults, for old servers that fail with 'no matching MAC found'. - removes."),
    _o("NoHostAuthenticationForLocalhost", "Don't check the server's key when connecting to this machine itself. For "
       "tunnels and containers on localhost whose keys keep changing. Off by default.", "yes no"),
    _o("NoHostAuthenticationForProxyCommand", "Don't check the server's key when connecting through a Proxy command. The "
       "proxy could then pose as the server. Off by default. Only Apple's ssh knows this option.", "yes no"),
    _o("NumberOfPasswordPrompts", "How often you can try the password before ssh gives up. The default is 3. The server "
       "may stop sooner."),
    _o("ObscureKeystrokeTiming", "Hide the rhythm of your typing from anyone watching the network, by sending at a steady "
       "pace. On by default. interval:80 sends every 80 ms, which takes less traffic than the usual 20.",
       "yes no", True),
    _o("PermitLocalCommand", "Whether LocalCommand may run, and !command after the escape character. Off by default.",
       "yes no"),
    _o("PermitRemoteOpen", "Where a server may connect to through you, when a Remote forward has only a port and so works "
       "as a proxy. host:port, separated by spaces, any or none. By default anywhere."),
    _o("PKCS11Provider", "The library for a smart card or security token that holds your keys, as a full path. none is the "
       "default. On a Mac this turns off Use macOS keychain."),
    _o("ProxyUseFdpass", "The Proxy command opens the connection, hands it to ssh and quits, instead of passing all the "
       "traffic along. Only for programs made for it, like nc -F. Off by default.", "yes no"),
    _o("RefuseConnection", "Don't connect, show this message instead. For servers that are gone or have moved: "
       "\"moved to web2\"."),
    _o("RekeyLimit", "How much traffic to send before switching to a fresh encryption key, and optionally after how long: "
       "1G 1h. The default depends on the cipher and is fine for nearly everyone."),
    _o("RequiredRSASize", "The shortest RSA keys to accept, in bits, from servers and from you. The default is 1024. It "
       "can only go up, 2048 is reasonable today."),
    _o("RevokedHostKeys", "A file with server keys to refuse, because they were stolen or replaced. Careful: if ssh can't "
       "read the file, it refuses every server."),
    _o("SecurityKeyProvider", "The library to talk to a hardware key like a YubiKey, as a full path. By default ssh uses "
       "its own support for USB keys. $NAME takes the path from a variable."),
    _o("SessionType", "What to start on the server. default is a shell or command. none starts nothing, like ssh -N, for "
       "hosts that are only a tunnel. subsystem starts the service Remote command names.", "default none subsystem"),
    _o("StdinNull", "Don't read what you type or pipe in, like ssh -n. Needed when ssh runs in the background, no use for "
       "a shell. Off by default.", "yes no"),
    _o("StreamLocalBindMask", "Who may use socket files that forwards create, as the permissions to leave out, in octal. "
       "The default, 0177, means only you. ssh uses the last one in the file for all hosts, whichever host it's under."),
    _o("StreamLocalBindUnlink", "Replace a socket file that's still there from an earlier forward. Without it, forwards to "
       "socket files fail the second time. Off by default.", "yes no"),
    _o("SyslogFacility", "Which category ssh's messages get in the system log. Only matters when ssh logs there, with "
       "ssh -y. The default is USER. ssh uses the first one in the file for all hosts, whichever host it's under.", "USER DAEMON AUTH LOCAL0 LOCAL1 LOCAL2 LOCAL3 LOCAL4 LOCAL5 LOCAL6 LOCAL7"),
    _o("TCPKeepAlive", "Let the system check now and then if the other side is still there. On by default. Off, a short "
       "network outage can't end your session. Keepalive interval is the better way to keep one alive.", "yes no"),
    _o("Tag", "A label for this host, which Match tagged blocks can pick up to apply the same settings to all hosts that "
       "have it."),
    _o("Tunnel", "Connect the two networks like a VPN. yes and point-to-point do that for IP traffic, ethernet for "
       "everything. Needs administrator rights and a server that allows it. Off by default.",
       "yes no point-to-point ethernet"),
    _o("TunnelDevice", "Which tunnel devices Tunnel uses, here and on the server, by number: 0:1. The default is any:any, "
       "the next free ones."),
    _o("UpdateHostKeys", "Learn a server's new keys when it announces them, so replacing the old one causes no alarm. "
       "Usually on by default. ask checks with you first.", "yes no ask"),
    _o("VerifyHostKeyDNS", "Look the server's key up in DNS. yes trusts a match if the DNS answer is signed, ask only shows "
       "you the result. Off by default.", "yes no ask"),
    _o("VersionAddendum", "Extra text behind ssh's version number, which every server gets to see. none is the default. "
       "Few people ever need it."),
    _o("VisualHostKey", "Draw a little picture of the server's key when you log in, so you notice if it's a different one. "
       "Off by default.", "yes no"),
    _o("WarnWeakCrypto", "Warn when a connection ends up with weak encryption, or one that future quantum computers could "
       "break. On by default. no-pq-kex turns off only the quantum warning.", "yes no no-pq-kex"),
    _o("XAuthLocation", "Where the xauth program is, which Forward X11 needs. Only set this if ssh can't find it."),
    _o("AppleMultipath", "Keep the connection when your Mac switches networks, from Wi-Fi to a phone for example. Needs a "
       "server with Multipath TCP. Off by default. Only Apple's ssh knows this option.", "yes no"),
]}

_GONE = "ssh doesn't have this option anymore, so the line can go."

GONE = {
    "protocol": "Chose between version 1 and 2 of ssh's own protocol. Only 2 is left.",
    "cipher": "Chose the encryption for version 1 of the protocol. Ciphers is the one for today's connections.",
    "compressionlevel": "Set how hard to compress. Now there's only Compress traffic, on or off.",
    "fallbacktorsh": "Used the old unencrypted rsh if a server had no ssh.",
    "usersh": "Used the old unencrypted rsh for this host.",
    "useprivilegedport": "Connected from a port only administrators can use, which some old servers trusted.",
    "useroaming": "Was meant to resume broken connections, and got removed because it could leak private keys.",
    "globalknownhostsfile2": "Named a second system-wide known hosts file. GlobalKnownHostsFile takes several now.",
    "userknownhostsfile2": "Named a second known hosts file. Known hosts files takes several now.",
    "rhostsauthentication": "Logged in because the server trusted this machine's name, without any key.",
    "rhostsrsaauthentication": "Logged in because the server trusted this machine. HostbasedAuthentication does that now.",
    "rsaauthentication": "Turned on keys for version 1 of the protocol. Public key login is the one for today's keys.",
    "afstokenpassing": "Passed on tokens for the AFS network file system.",
    "kerberosauthentication": "Logged in with Kerberos in version 1 of the protocol. GSSAPIAuthentication does that now.",
    "kerberostgtpassing": "Passed on Kerberos tickets in version 1 of the protocol. GSSAPIDelegateCredentials does now.",
}

# what each of an option's choices does, in the order MORE has them. They have to fit 60 columns
MEANS = {
    "batchmode": ("fail instead of asking", "ask when something needs an answer"),
    "canonicalizefallbacklocal": ("let the system look it up", "give up right away"),
    "canonicalizehostname": ("except behind a jump host or proxy", "use names as they are", "behind jump hosts too"),
    "checkhostip": ("warn if the address stops matching", "only go by the name"),
    "clearallforwardings": ("drop every forward", "keep them"),
    "enableescapecommandline": ("~C opens a prompt for forwards", "~C does nothing"),
    "enablesshkeysign": ("may use this machine's own key", "can't use it"),
    "fingerprinthash": ("what everything shows today", "to compare with an old list"),
    "forkafterauthentication": ("go to the background", "stay in this terminal"),
    "forwardx11trusted": ("full access to screen and keyboard", "limited access"),
    "gatewayports": ("others on your network can use them", "only this machine can"),
    "gssapiauthentication": ("try your Kerberos ticket", "don't use Kerberos"),
    "gssapidelegatecredentials": ("the server can use your ticket", "your ticket stays here"),
    "gssapikeyexchange": ("Kerberos vouches for the server", "check its host key"),
    "gssapitrustdns": ("let DNS name the server", "use the name you typed"),
    "gssapirenewalforcesrekey": ("pass renewed tickets on", "servers keep the old one"),
    "hostbasedauthentication": ("let this machine vouch for you", "only you log in"),
    "kbdinteractiveauthentication": ("answer the server's questions", "skip that method"),
    "loglevel": ("nothing at all", "only why it gave up", "errors", "the usual", "a bit more, like which key worked",
                 "each step", "more detail", "everything"),
    "nohostauthenticationforlocalhost": ("skip the check for this machine", "check it like any other"),
    "nohostauthenticationforproxycommand": ("trust whatever the proxy leads to", "check the server's key"),
    "obscurekeystroketiming": ("send at a steady pace", "send keys as you type them"),
    "permitlocalcommand": ("LocalCommand runs", "LocalCommand is ignored"),
    "proxyusefdpass": ("the program hands over and quits", "it passes all traffic along"),
    "sessiontype": ("a shell or command", "nothing, just a tunnel", "the service Remote command names"),
    "stdinnull": ("ignore what you type or pipe in", "read it as usual"),
    "streamlocalbindunlink": ("replace a leftover socket file", "fail if there's one already"),
    "syslogfacility": ("ordinary programs", "background services", "logins and security",
                       *(f"free for local use, number {n}" for n in range(8))),
    "tcpkeepalive": ("notice when the other side is gone", "sit through network outages"),
    "tunnel": ("the same as point-to-point", "no tunnel", "IP traffic", "everything, like one network"),
    "updatehostkeys": ("learn them without asking", "keep the ones you have", "check with you first"),
    "verifyhostkeydns": ("trust a signed match", "don't look there", "show it, you decide"),
    "visualhostkey": ("draw it at every login", "no picture"),
    "warnweakcrypto": ("warn about all of it", "no warnings", "skip the quantum computer one"),
    "applemultipath": ("survive switching networks", "one network per connection"),
}


class Algorithms(NamedTuple):
    """An option that picks from the algorithms ssh was built with."""
    queries: tuple[str, ...]  # for ssh -Q, newest first, old versions don't know the first
    what: str  # what ssh's error calls them: no matching ... found
    old: tuple[tuple[str, str], ...]  # what old servers need, best first, and which ones those are


_OLD_RSA = (("ssh-rsa", "OpenSSH before 7.2, old devices"), ("ssh-dss", "ancient ones"))

ALGORITHMS = {
    "ciphers": Algorithms(("cipher",), "cipher", (
        ("aes128-cbc", "most old servers and routers"), ("aes256-cbc", "some old servers want this one"),
        ("3des-cbc", "very old routers and switches"))),
    "macs": Algorithms(("mac",), "MAC", (
        ("hmac-sha1", "most old servers and routers"), ("hmac-sha1-96", "very old routers"),
        ("hmac-md5", "ancient ones"))),
    "kexalgorithms": Algorithms(("kex",), "key exchange method", (
        ("diffie-hellman-group14-sha1", "most old servers and devices"),
        ("diffie-hellman-group-exchange-sha1", "some old servers"),
        ("diffie-hellman-group1-sha1", "very old routers"))),
    "hostkeyalgorithms": Algorithms(("HostKeyAlgorithms", "key-sig", "key"), "host key type", _OLD_RSA),
    "pubkeyacceptedalgorithms": Algorithms(("PubkeyAcceptedAlgorithms", "key-sig", "key"), "", _OLD_RSA),
    "hostbasedacceptedalgorithms": Algorithms(("HostbasedAcceptedAlgorithms", "key-sig", "key"), "", _OLD_RSA),
    "casignaturealgorithms": Algorithms(("CASignatureAlgorithms", "sig", "key-plain"), "", _OLD_RSA),
}

STRENGTH = ["", "old", "weak", "broken"]

_ABOUT = [(re.compile(rx), mark, why) for rx, mark, why in (
    (r"arcfour.*|blowfish-cbc|cast128-cbc|none", "broken", "Broken or long abandoned. Only if there's no other way."),
    (r"3des-cbc", "weak", "Slow and weak by today's standards. For very old routers and switches."),
    (r".*-cbc.*", "old", "An older way to encrypt that attackers know tricks against. Newer servers all have better."),
    (r"aes.*-gcm.*|chacha20.*", "", "Modern and fast."),
    (r"aes.*-ctr", "", "Fine. Nearly every server has it."),
    (r"hmac-md5.*", "weak", "Built on MD5, which is broken for most other uses. For ancient servers."),
    (r"hmac-sha1-96.*", "weak", "SHA-1, cut short on top. For very old routers."),
    (r"hmac-sha1.*", "old", "Built on SHA-1. Still holds up for this, but it's on its way out."),
    (r"umac-64.*", "", "Fast, a little shorter than the others."),
    (r"(hmac|umac).*-etm@.*", "", "Fine, and checks traffic in the safer order."),
    (r"(hmac-sha2|umac-128).*", "", "Fine."),
    (r"diffie-hellman-group1-sha1", "broken", "So short that a government can probably break it. For ancient routers."),
    (r"diffie-hellman-.*-sha1", "old", "Built on SHA-1. What many servers and devices from before 2016 need."),
    (r"(mlkem|sntrup).*", "", "Modern. Holds up against future quantum computers too."),
    (r"(curve25519|ecdh|diffie-hellman).*", "", "Safe today. A future quantum computer could read recorded traffic."),
    (r"ssh-dss.*", "broken", "Too short to be safe. ssh has dropped it."),
    (r"ssh-rsa.*", "weak", "RSA signed with SHA-1, which can be forged with enough money. Old servers need it."),
    (r"rsa-sha2.*", "", "The way RSA keys sign today."),
    (r"(sk-|webauthn-).*", "", "For keys that live on a hardware token like a YubiKey."),
    (r"(ssh-ed25519|ecdsa).*", "", "Modern."),
)]

# the option each kind goes in, and what to call it. {} is the host
FORWARD_KINDS = {
    "local": ("localforward", "Open something on {}'s side from here"),
    "remote": ("remoteforward", "Let {} reach something on this machine"),
    "socks": ("dynamicforward", "Use {} as a proxy, SOCKS"),
    "back": ("remoteforward", "Let {} use this machine as a proxy, SOCKS"),
}

COMMON_FORWARDS = [("Web site", "80"), ("Web site, HTTPS", "443"), ("Web app", "8080"), ("Web app, development", "3000"),
                   ("Jupyter", "8888"), ("PostgreSQL", "5432"), ("MySQL, MariaDB", "3306"), ("SQL Server", "1433"),
                   ("MongoDB", "27017"), ("Redis", "6379"), ("VNC, screen sharing", "5900"), ("RDP, Windows desktop", "3389"),
                   ("SMB, file sharing", "445"), ("SSH", "22")]


class KeyType(NamedTuple):
    """A kind of key ssh-keygen can make."""
    label: str
    args: list[str]
    help: str
    probe: list[str]  # a size or option it doesn't have, so it complains and stops before making anything
    sign: str  # in that complaint only if it knows the type. Empty if there's nothing to ask


KEY_TYPES = [
    KeyType("Ed25519", ["-t", "ed25519"],
            "The best choice nearly always: small, fast and safe. Any server from the last ten years takes it.",
            [], ""),
    KeyType("RSA 4096", ["-t", "rsa", "-b", "4096"],
            "For old servers and devices that refuse Ed25519. Safe too, just bigger and slower. "
            "Takes a few seconds to make.", [], ""),
    KeyType("ECDSA", ["-t", "ecdsa"],
            "Only if a server or your company's rules ask for it. Otherwise Ed25519 is the better one.",
            ["-b", "1"], "ECDSA key length"),
    KeyType("Ed25519 on a hardware key", ["-t", "ed25519-sk"],
            "Needs a security key like a YubiKey, plugged in and touched for every login. The file is useless without "
            "it. The server needs OpenSSH 8.2 or newer.", ["-O", "sshcfg"], "FIDO"),
    KeyType("ECDSA on a hardware key", ["-t", "ecdsa-sk"],
            "The same for older security keys that can't do Ed25519. Plugged in and touched for every login, and the "
            "server needs OpenSSH 8.2 or newer.", ["-O", "sshcfg"], "FIDO"),
]

_LEFT_OUT = {
    "v": "only for finding problems", "q": "only hides messages", "f": "add it when you connect",
    "n": "only for scripts", "F": "picks another config file", "W": "only for use by other programs",
    "E": "only says where messages go", "y": "only says where messages go"}

_ALGORITHMS = {"key exchange": ("KexAlgorithms", "way to agree on a secret"),
               "host key": ("HostKeyAlgorithms", "type of host key"),
               "cipher": ("Ciphers", "encryption"), "mac": ("MACs", "check against tampering")}


class Bind(NamedTuple):
    """One line of the ? screen, and maybe a footer hint."""
    screen: str  # where it works, see KEYS
    group: str  # what they're trying to do
    keys: str  # exactly what to press, the footer names the first one
    does: str  # for the ? screen
    footer: str = ""  # only for what you can't get by without. Shortcuts and second ways are for ? alone
    when: str = ""  # the footer only has it then
    spare: bool = False  # leaves the footer first when undo and save need the room


# Every key of the screens that have ?, in footer order. Prompts, pickers and the rest name theirs at the bottom.
# Screens: list, filter (typing one), marked (the list with hosts marked), move, form, edit (a form that isn't
# read-only), find (typing in one), keys, failure, settings, mouse and any (those are on all of them)
KEYS = [
    Bind("list", "Hosts", "Enter", "Connect. Logging out brings you back here", "connect"),
    Bind("list", "Hosts", "w", "Connect another way: other user or key, one command, sftp, a forward"),
    Bind("list", "Hosts", "e", "Edit its settings", "edit"),
    Bind("list", "Hosts", "a", "Add a host", "add"),
    Bind("list", "Hosts", "c", "Copy it under a new alias", "copy", spare=True),
    Bind("list", "Hosts", "d", "Delete it", "delete"),
    Bind("list", "Hosts", "m", "Move it up or down in the file, to a group or to another file. Renames groups too"),
    Bind("list", "Hosts", "v", "What ssh will really do for it"),
    Bind("list", "Hosts", "y", "Install your public key on it, to log in without a password"),
    Bind("list", "Hosts", "t", "Test if you can log in, without opening a session"),
    Bind("list", "Hosts", "i", "Find hosts to add in your shell history"),
    Bind("list", "Hosts", "K", "Your keys and who uses them"),
    Bind("list", "Hosts", "g", "Edit the defaults, for hosts that don't set their own", "defaults", "unfiltered", True),
    Bind("list", "Find a host", "/", "Filter by alias, address, user, key or note", "filter"),
    Bind("list", "Find a host", "o", "Pick the order, and what's kept about recent hosts"),
    Bind("list", "Find a host", "Esc", "Show all hosts again", "show all", "filtered"),
    Bind("filter", "While typing a filter", "Enter", "Connect to the highlighted host", "connect"),
    Bind("filter", "While typing a filter", "Tab", "Keep the filter, the other keys work again", "keep filter"),
    Bind("filter", "While typing a filter", "Esc", "Show all hosts again", "clear"),
    Bind("filter", "While typing a filter", "Ctrl-W, Ctrl-U", "Erase a word, everything"),
    Bind("list", "Several hosts at once", "Space", "Mark or unmark it and move down"),
    Bind("list", "Several hosts at once", "*", "Mark everything shown, or unmark it"),
    Bind("marked", "Several hosts at once", "Enter", "Connect to the highlighted one only", "connect"),
    Bind("marked", "Several hosts at once", "Space", "Mark or unmark it and move down", "mark"),
    Bind("marked", "Several hosts at once", "*", "Mark everything shown, or unmark it", "all"),
    Bind("marked", "Several hosts at once", "e", "Change a setting on all marked ones", "change marked"),
    Bind("marked", "Several hosts at once", "d", "Delete all marked ones", "delete marked"),
    Bind("marked", "Several hosts at once", "m", "Move all marked ones, also to a group or another file", "move marked"),
    Bind("marked", "Several hosts at once", "t", "Test if you can log in to the marked ones"),
    Bind("marked", "Several hosts at once", "r", "Share the settings they have in common", "share"),
    Bind("marked", "Several hosts at once", "/", "Filter, the marks stay", "filter"),
    Bind("marked", "Several hosts at once", "Esc", "Unmark all", "unmark"),
    Bind("marked", "Undo and save", "u, Ctrl-Z", "Undo the last change", "undo", "changed"),
    Bind("marked", "Undo and save", "s", "Show what changed, then save", "save", "changed"),
    Bind("marked", "Undo and save", "q", "Leave sshcfg, asks about unsaved changes", "quit"),
    Bind("list", "Settings several hosts share", "r", "New ones for a group. On shared settings: who uses them"),
    Bind("list", "Undo and save", "u, Ctrl-Z", "Undo the last change", "undo", "changed"),
    Bind("list", "Undo and save", "Ctrl-R", "Redo what you undid"),
    Bind("list", "Undo and save", "h", "Changes since the last save, go back to any of them"),
    Bind("list", "Problems", "p", "What doesn't work or may not be what you meant"),
    Bind("list", "Undo and save", "b", "Backups, bring back all or one host"),
    Bind("list", "Undo and save", "s", "Show what changed, then save", "save", "changed"),
    Bind("list", "Undo and save", "q", "Leave sshcfg, asks about unsaved changes", "quit"),
    Bind("move", "Moving hosts", "Up/Down", "One place up or down", "move"),
    Bind("move", "Moving hosts", "Tab, Shift-Tab", "To the next group, the previous one", "next group"),
    Bind("move", "Moving hosts", "f", "Pick another file. Going past the end of this one works too", "to a file", "files"),
    Bind("move", "Moving hosts", "g", "Pick a group or make a new one", "to a group"),
    Bind("move", "Moving hosts", "r", "Rename the group they're in now", "rename group"),
    Bind("move", "Moving hosts", "Enter", "Keep them there. Asks first if that changes what ssh does", "keep"),
    Bind("move", "Moving hosts", "Esc", "Put them back where they were", "put back"),
    Bind("edit", "Change a setting", "Enter, Space", "Change it. Yes/no settings just flip", "change"),
    Bind("edit", "Change a setting", "x", "Unset it, so the default counts again", "unset"),
    Bind("edit", "Change a setting", "u, Ctrl-Z", "Undo, back to when you opened this form", "undo"),
    Bind("edit", "Change a setting", "Ctrl-R", "Redo what you undid in this form"),
    Bind("form", "Find a setting", "/", "Find by name or description", "find"),
    Bind("form", "Find a setting", "n", "Next match, after /", "next", "found"),
    Bind("find", "While typing after /", "Enter, Esc", "Stay on the match, the other keys work again", "done"),
    Bind("find", "While typing after /", "Ctrl-U", "Erase everything", "clear"),
    Bind("find", "While typing after /", "Ctrl-W", "Erase a word"),
    Bind("form", "Find a setting", "Tab, Shift-Tab", "Next section, previous one", "section"),
    Bind("form", "Where a value comes from", "l", "Go to the line that sets or overrides this one"),
    Bind("form", "Where a value comes from", "v", "What ssh will really do for this host"),
    Bind("edit", "Save and go back", "s", "Show what changed, then save", "save"),
    Bind("form", "Save and go back", "Esc", "Back to where you were", "back"),
    Bind("keys", "The highlighted key", "Enter, Space", "Go to a host that uses it, or mark them all", "hosts", "used"),
    Bind("keys", "The highlighted key", "h", "Use it for a host, or for all the marked ones", "use for a host",
         "unmarked"),
    Bind("keys", "The highlighted key", "h", "Use it for a host, or for all the marked ones", "use for marked hosts",
         "marked"),
    Bind("keys", "The highlighted key", "a", "Add it to your ssh-agent, or take it out again", "add to agent", "out"),
    Bind("keys", "The highlighted key", "a", "Add it to your ssh-agent, or take it out again", "take out of agent",
         "in"),
    Bind("keys", "The highlighted key", "f", "Let only you read the file, or ssh refuses it", "fix permissions",
         "open"),
    Bind("keys", "The highlighted key", "y", "Install it on a server, to log in without a password"),
    Bind("keys", "More keys", "n", "Make a new one", "new key"),
    Bind("keys", "Undo and save", "u, Ctrl-Z", "Undo, back to when you opened this screen", "undo", "changed"),
    Bind("keys", "Undo and save", "Ctrl-R", "Redo what you undid here"),
    Bind("keys", "Undo and save", "s", "Show what changed, then save", "save", "changed"),
    Bind("keys", "Move around", "Tab, Shift-Tab", "Next section, previous one"),
    Bind("keys", "Move around", "Esc", "Back to the list", "back"),
    Bind("failure", "Why it didn't connect", "Enter, Space", "Go to the setting, or do what the row says", "go to it"),
    Bind("failure", "Why it didn't connect", "u, Ctrl-Z", "Undo what you changed from here", "undo"),
    Bind("failure", "Why it didn't connect", "Ctrl-R", "Redo what you undid here"),
    Bind("failure", "Why it didn't connect", "s", "Show what changed, then save", "save"),
    Bind("failure", "Why it didn't connect", "Esc", "Back to where you were", "back"),
    Bind("any", "Move around", "Up, Down, k, j", "One row"),
    Bind("any", "Move around", "Ctrl-P, Ctrl-N", "One row, also while typing"),
    Bind("any", "Move around", "PgUp, Ctrl-B", "A page up"),
    Bind("any", "Move around", "PgDn, Ctrl-F", "A page down"),
    Bind("any", "Move around", "Ctrl-U, Ctrl-D", "Half a page up, down"),
    Bind("any", "Move around", "Home, End", "First, last"),
    Bind("list", "Move around", "Tab, Shift-Tab", "Next section, previous one"),
    Bind("list", "sshcfg itself", ",", "Its settings: the mouse, the order of the list, recent hosts"),
    Bind("settings", "Settings", "Enter, Space", "Change it"),
    Bind("settings", "Settings", "Esc", "Back to the list"),
    Bind("mouse", "With the mouse", "Click", "Select a row, press a hint at the bottom, put the cursor in a text"),
    Bind("mouse", "With the mouse", "Double click", "The same as Enter"),
    Bind("mouse", "With the mouse", "Wheel", "Scroll"),
    Bind("mouse", "With the mouse", "Select text", "Hold Option in iTerm2, fn in Terminal, Shift nearly everywhere else"),
    Bind("any", "Anywhere", "?", "This help"),
    Bind("any", "Anywhere", "Ctrl-C", "Leave sshcfg, asks about unsaved changes"),
    Bind("any", "Anywhere", "Ctrl-L", "Redraw a garbled screen"),
]

# screen, mark, meaning
MARKS = [
    ("form", "[*]", "Yes"),
    ("form", "[ ]", "No"),
    ("form", "[-]", "Not set here, which isn't the same as no. The defaults decide"),
    ("any", "from ...", "Set there, and counts here too"),
    ("any", "ignored", "Does nothing. The line it names already set this. ssh takes the first one"),
    ("form", "ssh rejects this", "ssh can't use it. Fix it or you can't save"),
    ("list", "can't save", "ssh rejects something. s says what and where"),
    ("any", NOT_CHECKED, "ssh didn't get to look for mistakes"),
    ("any", "can't read ...", "An included file. Its hosts are missing until that works"),
]

EXAMPLES = """\
examples:
  sshcfg                        pick a host and connect, or edit the config
  sshcfg web                    the same, starting with the hosts that match web
  sshcfg -F work.conf           use another config
  ssh "$(sshcfg --list | fzf)"  for scripts and other tools, if you use fzf say
  sshcfg --check                look for mistakes, for a git hook say

--check exits with 0 if ssh accepts the config, 1 if it doesn't, and 2 if it
couldn't be checked. Inside sshcfg, ? shows the keys and a comma its settings.
Those are in ~/.config/sshcfg/settings.json, or under $XDG_CONFIG_HOME.
"""
