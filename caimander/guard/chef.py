"""A read-only agent (config guard.read_only_agents, the chef): which tool calls it may make. Judged here, by argv.

Only what is listed passes; anything this file cannot read with certainty is refused. It starts fast: nothing but `re`.
Whether a session is the chef comes from the limits file (its agent name in the tool's log); see SPEC section 11."""
import re

# Tools with no effect outside the session: the shell (further limited below), loading a skill, loading a tool's schema,
# the session's own to-do list. Anything else, an MCP tool, Edit, Write, NotebookEdit, Read, a sub-agent, the web: refused.
TOOLS = frozenset(("Bash", "Skill", "ToolSearch", "TodoWrite"))
MAX_COMMAND = 4000
MAX_PROMPT = 600
MARKERS = ("主廚開卡", "主廚派工")  # what a hand-off to a PM starts with (skills/chef)
# caimander subcommand -> (its only allowed arguments, the ones it must have)
CAIMANDER = {("board",): ({"--json", "--no-text"}, {"--json"}), ("usage",): ({"--json"}, {"--json"}),
             ("report",): ({"--week", "--json"}, {"--week", "--json"}), ("guard", "status"): ({"--json"}, set())}
HERDR_READ = ("list", "get", "read")
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,63}")
_FLAG = re.compile(r"--[a-z][a-z-]{0,30}(=[A-Za-z0-9._:@/-]{1,64})?")
# outside quotes: the shell would act on these (chaining, redirection, substitution, globbing, home, comments, escapes)
_BARE_BAD = set(";&|<>`$(){}\\*?[]~!#\n\r\t\v\f")
_DOUBLE_BAD = set('$`\\!"\n\r')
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
        if argv[2] in HERDR_READ:
            return len(argv) <= 8 and all(_WORD.fullmatch(a) or _FLAG.fullmatch(a) for a in argv[3:])
        if argv[2] == "prompt":
            # exactly: herdr agent prompt <a PM> "<one short hand-off>"
            return (len(argv) == 5 and argv[3] in (pms or ()) and 0 < len(argv[4]) <= MAX_PROMPT
                    and argv[4].startswith(MARKERS))
    return False


def check(tool, tool_input, pms):
    """True when the call may go on. tool_input is None when it was too big to read: then only a tool without input passes."""
    if tool not in TOOLS:
        return False
    if tool != "Bash":
        return True
    return isinstance(tool_input, dict) and allowed_command(tool_input.get("command"), pms)
