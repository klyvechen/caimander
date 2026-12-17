"""A read-only agent (config guard.read_only_agents, the chef): which tool calls it may make. Judged here, by argv.

Only what is listed passes; anything this file cannot read with certainty is refused. It starts fast: nothing but `re`.
Whether a session is the chef comes from the limits file (its agent name in the tool's log); see SPEC section 11."""
import json
import os
import re

from ..files import read_regular

# Tools with no effect outside the session: the shell (further limited below), loading a skill, loading a tool's schema,
# the session's own to-do list. Anything else, an MCP tool, Edit, Write, NotebookEdit, Read, a sub-agent, the web: refused.
TOOLS = frozenset(("Bash", "Skill", "ToolSearch", "TodoWrite"))
SKILLS = frozenset(("chef",))   # the only skill `Skill` may load
# Who is a read-only agent: a session started with CAIMANDER_ROLE=chef. The hook is started by the tool and inherits the
# variable, an agent cannot change it, and it needs no file and no scan. Only these values count.
ROLE_ENV = "CAIMANDER_ROLE"
ROLES = frozenset(("chef",))
BIG = 1 << 20   # input larger than this is refused for a read-only session: its top-level keys could not all be checked


def duplicate_keys(raw):
    """True when the JSON in raw has an object with the same key twice, at any depth (a reader that takes the first and one that
    takes the last would see two different calls). Input that is not JSON is not this function's to judge: False."""
    def pairs(items):
        keys = [k for k, _ in items]
        if len(set(keys)) != len(keys):
            raise KeyError("duplicate")
        return dict(items)
    try:
        json.loads(raw, object_pairs_hook=pairs)
    except KeyError:
        return True
    except (ValueError, RecursionError):
        return False
    return False
MAX_COMMAND = 4000
MAX_PROMPT = 600
MARKERS = ("主廚開卡", "主廚派工")  # what a hand-off to a PM starts with (skills/chef)
# caimander subcommand -> (its only allowed arguments, the ones it must have)
CAIMANDER = {("board",): ({"--json", "--no-text"}, {"--json"}), ("usage",): ({"--json"}, {"--json"}),
             ("report",): ({"--week", "--json"}, {"--week", "--json"}), ("guard", "status"): ({"--json"}, set())}
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,63}")
# herdr agent read <name> [options]: exactly the options herdr has, each once, with fixed values
_READ_VALUES = {"--source": ("visible", "recent", "recent-unwrapped", "detection"), "--format": ("text", "ansi")}
# outside quotes: the shell would act on these (chaining, redirection, substitution, globbing, home, comments, escapes)
_BARE_BAD = set(";&|<>`$(){}\\*?[]~!#^\n\r\t\v\f")
_DOUBLE_BAD = set('$`\\!^"\n\r')
_SINGLE_BAD = set("'\n\r")


def words(command):
    """The words of a command as the shell would read them, or None for anything that is not plain: no chaining, no
    redirection, no substitution (not even inside double quotes), no globbing, no escapes, no control characters."""
    if not isinstance(command, str) or not command.strip() or len(command) > MAX_COMMAND:
        return None
    if any(ord(c) < 32 and c != " " or 127 <= ord(c) <= 159 for c in command):
        return None
    out, current, quote, have = [], [], None, False
    for c in command:
        if quote == "'":
            if c == "'":
                quote = None
            elif c in _SINGLE_BAD:
                return None
            else:
                current.append(c)
        elif quote == '"':
            if c == '"':
                quote = None
            elif c in _DOUBLE_BAD:
                return None
            else:
                current.append(c)
        elif c in "'\"":
            quote, have = c, True
        elif c == " ":
            if current or have:
                out.append("".join(current))
            current, have = [], False
        elif c in _BARE_BAD:
            return None
        else:
            current.append(c)
    if quote is not None:
        return None
    if current or have:
        out.append("".join(current))
    return out or None


def _args_ok(args, allowed, required):
    return all(a in allowed for a in args) and len(set(args)) == len(args) and required <= set(args)


def allowed_command(command, pms):
    """Whether a shell command is one the chef may run. pms: the agents a hand-off may go to."""
    argv = words(command)
    if not argv:
        return False
    if argv[0] == "caimander":
        for subcommand, (allowed, required) in CAIMANDER.items():
            if tuple(argv[1:1 + len(subcommand)]) == subcommand:
                return _args_ok(argv[1 + len(subcommand):], allowed, required)
        return False
    if argv[0] == "herdr" and argv[1:2] == ["agent"] and len(argv) >= 3:
        if argv[2] == "list":
            return len(argv) == 3
        if argv[2] == "get":
            return len(argv) == 4 and bool(_WORD.fullmatch(argv[3]))
        if argv[2] == "read":
            return len(argv) >= 4 and bool(_WORD.fullmatch(argv[3])) and _read_options(argv[4:])
        if argv[2] == "prompt":
            # exactly: herdr agent prompt <a PM> "<one short hand-off>"
            return (len(argv) == 5 and argv[3] in (pms or ()) and 0 < len(argv[4]) <= MAX_PROMPT
                    and argv[4].startswith(MARKERS))
    return False


def _read_options(args):
    seen, i = set(), 0
    while i < len(args):
        name, _, value = args[i].partition("=")
        i += 1
        if name in seen:
            return False
        seen.add(name)
        if name == "--ansi":
            if value or args[i - 1] != "--ansi":
                return False
        elif name == "--lines":
            if not value:
                value, i = (args[i], i + 1) if i < len(args) else ("", i)
            if not (value.isascii() and value.isdigit() and 1 <= len(value) <= 6):
                return False
        elif name in _READ_VALUES:
            if not value:
                value, i = (args[i], i + 1) if i < len(args) else ("", i)
            if value not in _READ_VALUES[name]:
                return False
        else:
            return False
    return True


def check(tool, tool_input, pms):
    """True when the call may go on. tool_input is None when it was too big to read: then only a tool without input passes."""
    if tool not in TOOLS:
        return False
    if tool == "Skill":
        return isinstance(tool_input, dict) and isinstance(tool_input.get("skill"), str) and tool_input["skill"] in SKILLS
    if tool != "Bash":
        return True
    return isinstance(tool_input, dict) and allowed_command(tool_input.get("command"), pms)


HEAD = 64 << 10   # how much of a session's log is read to find its name
LOGS = "~/.claude/projects"
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


def name_in_log(path, session, root=LOGS):
    """The agent name a Claude Code session's log gives it, or None. For a session the limits file does not know yet (the scan
    has not met it): the name is on one of the first lines of the log, so the hook reads that much itself.

    Only a regular file below root (a link anywhere on the way is refused), only the first HEAD bytes, only a line of this
    session, only a plain name. agent-name beats a custom title, as in the scan (usage/claude.py)."""
    try:
        if not (isinstance(path, str) and isinstance(session, str) and session and os.path.isabs(path)):
            return None
        top, path = os.path.normpath(os.path.expanduser(root)), os.path.normpath(path)
        # below the logs, and no link on the way below them (a link above them, like /var on a Mac, is the user's own)
        if not path.startswith(top + os.sep) or os.path.realpath(path) != os.path.join(os.path.realpath(top), os.path.relpath(path, top)):
            return None
        data = read_regular(path, HEAD)
    except (OSError, ValueError):
        return None
    lines = data.split(b"\n")
    if len(data) > HEAD:
        lines = lines[:-1]  # the last line is cut
    found = None
    for line in lines:
        if b'"sessionId"' not in line or not (b'"agent-name"' in line or b'"custom-title"' in line):
            continue
        try:
            doc = json.loads(line)
            kind, name = doc["type"], doc["agentName" if doc["type"] == "agent-name" else "customTitle"]
            if doc["sessionId"] != session or kind not in ("agent-name", "custom-title"):
                continue
        except (ValueError, KeyError, TypeError, RecursionError):
            continue
        if isinstance(name, str) and _NAME.fullmatch(name) and (kind == "agent-name" or found is None):
            found = name
    return found
