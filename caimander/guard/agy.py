"""Antigravity CLI (agy 1.5.x): hook JSON in, hook answer out, and the entries of its hooks.json.

Read from the official page antigravity.google/docs/hooks (CLI tab) and from `agy changelog`, not from running agy:
- file: ~/.gemini/config/hooks.json (global; the settings.json of agy does not load hooks). It maps a hook NAME to
  {Event: [...]}: PreToolUse as [{matcher, hooks: [{type, command, timeout}]}], PreInvocation as a flat list of handlers.
- stdin (camelCase): hookEventName, conversationId, rootConversationId, cwd (empty without a workspace), workspacePaths,
  lastUserInput; a tool call has toolCall {id, name, args}. Tool names run_command, write_file, edit_file, ...
- a refusal is exit 0 with JSON on stdout: PreToolUse {"decision": "deny", "reason"}; PreInvocation
  {"injectSteps": [{"errorMessage": {"userMessage"}}], "terminationBehavior": "terminate"}. Any non-zero exit, a timeout
  or bad JSON FAILS OPEN (the call goes through), so this tool never answers with exit 2. Default timeout 30 s.
- no trust step is documented for the global file (the workspace one waits for folder trust).
shortcut: PreInvocation fires before every model call, not only after a new prompt, and the page does not say whether
invocationNum restarts per turn; so past the budget it can only stop the model (at 110%) or leave a wrap-up note
(100%), never tell "a new prompt" from "the rest of this turn". Check against a real run when one is at hand."""
import json

from . import claude
from .core import Response

NAME = "agy"
MARK = "caimander guard agy"  # what is written when no command is given
SETTINGS = "~/.gemini/config/hooks.json"
BY_CWD = True  # no status files: a conversation belongs to the project its working directory is in
GROUP = "caimander-guard"  # the name of our entry in hooks.json; everything under it is ours
TIMEOUT = claude.TIMEOUT
KINDS = {"PreToolUse": "tool", "PreInvocation": "invocation"}
EVENTS = tuple(KINDS)
TOOLS = {"run_command": "Bash", "write_file": "Write", "edit_file": "Edit", "read_file": "Read", "search_web": "WebSearch"}
ARGS = {"commandline": "command", "path": "file_path"}  # the names core.touches_limits reads, for names of any case
MAX_WORKSPACES = 32


def _args(tool, args):
    """The arguments under the names the core reads, whatever case agy writes them in. Two that become the same
    name are both kept (as a list)."""
    out = {}
    for key, value in args.items():
        low = str(key).lower()
        name = "command" if tool == "manage_task" and low == "input" else ARGS.get(low, key)
        out[name] = [out[name], value] if name in out else value
    return out


def _workspaces(raw):
    """The strings of the top-level workspacePaths array of raw (also of input that is too big or cut off), read the way
    claude.top_level reads: a workspacePaths deeper down (in a tool's arguments) is not it. The first one found counts."""
    depth, previous, stage, nest, found = 0, b"", 0, 0, []
    for match in claude.TOKEN.finditer(raw):
        token = match.group()
        if stage == 3:  # inside the array: its own strings count, what is nested in it does not
            if token in (b"[", b"{"):
                nest += 1
            elif token in (b"]", b"}"):
                if nest == 0:
                    return found
                nest -= 1
            elif nest == 0 and token[:1] == b'"':
                try:
                    found.append(json.loads(token))
                except ValueError:
                    pass
                if len(found) >= MAX_WORKSPACES:
                    return found
            continue
        if stage == 0 and depth == 1 and previous in (b"{", b",") and token == b'"workspacePaths"':
            stage = 1
        elif stage == 1:
            stage = 2 if token == b":" else 0
        elif stage == 2:
            stage = 3 if token == b"[" else 0
            if stage == 3:
                continue
        if token in (b"{", b"["):
            depth += 1
        elif token in (b"}", b"]"):
            depth -= 1
        previous = token
    return found


def parse(raw):
    """{kind, tool, session, cwd, agent, input} like the others; None for an event that is not ours to judge.
    ValueError when the input cannot be read (over claude.MAX_INPUT only its top-level strings are read)."""
    if len(raw) > claude.MAX_INPUT:
        doc = claude.top_level(raw)
    else:
        try:
            doc = json.loads(raw)
            doc["hookEventName"]
        except (ValueError, KeyError, TypeError, RecursionError):
            raise ValueError("unreadable")
    name = doc.get("hookEventName")
    if not isinstance(name, str):
        raise ValueError("unreadable")
    kind = KINDS.get(name)
    if kind is None:
        return None
    call = doc.get("toolCall") if kind == "tool" and isinstance(doc.get("toolCall"), dict) else {}
    args = call.get("args")
    tool = str(call.get("name") or "")[:64]
    if isinstance(args, dict):
        args = _args(tool, args)
    cwd = doc.get("cwd")
    cwds = []
    if not (isinstance(cwd, str) and cwd):  # no working directory: every workspace is looked at, the strictest counts
        paths = doc.get("workspacePaths") if len(raw) <= claude.MAX_INPUT else _workspaces(raw)
        cwd = ""
        cwds = [claude._short(p, 4096) for p in paths[:MAX_WORKSPACES] if isinstance(p, str)] if isinstance(paths, list) else []
    return {"kind": kind, "tool": TOOLS.get(tool, tool), "session": claude._short(doc.get("conversationId")),
            "cwd": claude._short(cwd, 4096), "cwds": cwds, "agent": None, "input": args}


def parse_partial(raw):
    """What can be read of input that is broken or cut off: the top-level strings. Always an event; input is None."""
    doc = claude.top_level(raw)
    cwd = claude._short(doc.get("cwd"), 4096)
    return {"kind": KINDS.get(doc.get("hookEventName"), "tool"), "tool": "", "session": claude._short(doc.get("conversationId")),
            "cwd": cwd, "cwds": [] if cwd else [claude._short(p, 4096) for p in _workspaces(raw)], "agent": None, "input": None}


def session_of(raw):
    return claude._short(claude.top_level(raw).get("conversationId"))


def respond(action, kind, message=""):
    """Only ever nothing, a note to the model, or a stop; always exit 0 (anything else lets the call through)."""
    if action in ("allow", "warn") or not message:  # no channel to the user alone: a warning is left out
        return Response(0)
    if action == "wrapup":  # (a tool call's own note is left out)
        if kind != "invocation":
            return Response(0)  # the page names no way to add text to a tool call; the next model call gets it
        return Response(0, json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": message}}]}))
    if kind == "invocation":
        # Only the shape the page shows for sure: errorMessage is left out (its form is not confirmed, and a wrong form
        # would void the whole answer). shortcut: not yet tried on a real agy.
        return Response(0, json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": message}}],
                                      "terminationBehavior": "terminate"}))
    return Response(0, json.dumps({"decision": "deny", "reason": message}))


def _handler(command):
    return {"type": "command", "command": command, "timeout": TIMEOUT}


def group(command=MARK):
    return {"PreToolUse": [{"matcher": "*", "hooks": [_handler(command)]}], "PreInvocation": [_handler(command)]}


def install_snippet(command=MARK):
    return json.dumps({GROUP: group(command)}, indent=2)


def is_ours(command):
    return claude.is_ours(command, NAME)


def _handlers(entries):
    """The handlers of an event's list, whichever shape it has (a matcher entry holding hooks, or a handler itself)."""
    for x in entries if isinstance(entries, list) else []:
        if isinstance(x, dict) and isinstance(x.get("hooks"), list):
            yield from (h for h in x["hooks"] if isinstance(h, dict))
        elif isinstance(x, dict):
            yield x


def _check(settings):
    if not isinstance(settings, dict) or not all(isinstance(v, dict) for v in settings.values()):
        raise ValueError("top")
    return settings


def _ours_group(item):
    """Everything in this group is our command, and it is on."""
    return item.get("enabled") is not False and all(
        is_ours(h.get("command")) for e in EVENTS for h in _handlers(item.get(e)))


def commands(settings):
    """The commands of ours that are in the file, in any group (what agy will really run)."""
    found = []
    for item in _check(settings).values():
        for e in EVENTS:
            for h in _handlers(item.get(e)):
                if is_ours(h.get("command")) and h["command"] not in found:
                    found.append(h["command"])
    return found


def _ours_only(item):
    """The group holds nothing but our two events with our command ("enabled" is agy's own switch, not ours to refuse)."""
    return (isinstance(item, dict) and set(item) <= set(EVENTS) | {"enabled"}
            and all(is_ours(h.get("command")) for e in EVENTS for h in _handlers(item.get(e))))


def add(settings, command=MARK):
    """settings with our group in place (a group of ours with another command gets this one). ValueError when a group of
    that name holds something that is not ours."""
    _check(settings)
    old = settings.get(GROUP)
    if old is not None and not _ours_only(old):
        raise ValueError(GROUP)
    new = dict(settings, **{GROUP: group(command)})
    return new if new != settings else settings


def remove(settings):
    _check(settings)
    old = settings.get(GROUP)
    if old is None:
        return settings
    if not _ours_only(old):
        raise ValueError(GROUP)
    return {k: v for k, v in settings.items() if k != GROUP}


def side_by_side(settings):
    """(installed, others): ours is on for both events, and groups of others have handlers there too."""
    _check(settings)
    item = settings.get(GROUP)
    installed = bool(item) and _ours_group(item) and all(any(True for _ in _handlers(item.get(e))) for e in EVENTS)
    others = any(any(True for _ in _handlers(v.get(e))) for k, v in settings.items() if k != GROUP for e in EVENTS)
    return installed, others
