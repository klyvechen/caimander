"""Claude Code: hook JSON in, hook answer out, and the settings.json entries. Everything specific to it is here."""
import json
import re
import shlex

from .core import Response

NAME = "claude"
MARK = "caimander guard claude"  # what older versions wrote, and what is written when no command is given
SETTINGS = "~/.claude/settings.json"
TIMEOUT = 30  # seconds the tool waits for the hook; a slow start must not be a silent allow
EVENTS = (("UserPromptSubmit", None), ("PreToolUse", "*"))
KINDS = {"UserPromptSubmit": "prompt", "PreToolUse": "tool"}


MAX_INPUT = 1 << 20  # up to this, the whole input is parsed; beyond it only its top-level strings are read
TOKEN = re.compile(rb'"(?:[^"\\]|\\.|\\\Z)*(?:"|\Z)|[{}\[\]:,]|[^\s"{}\[\]:,]+', re.S)


def top_level(raw):
    """{key: string} for the top-level strings of a JSON object, read without parsing the rest.

    Works on big, truncated or broken input, and a key of the same name deeper down cannot stand in for it."""
    found, depth, key, previous = {}, 0, None, b""
    for match in TOKEN.finditer(raw):
        token = match.group()
        if token in (b"{", b"["):
            depth += 1
        elif token in (b"}", b"]"):
            depth -= 1
        elif depth == 1 and token[:1] == b'"':
            try:
                text = json.loads(token)
            except ValueError:
                text = None
            if previous in (b"{", b","):
                key = text
            elif previous == b":" and key is not None and isinstance(text, str):
                found.setdefault(key, text)
        previous = token
    return found


def parse(raw):
    """{kind, tool, session, cwd, agent, input} from the hook's stdin; None for an event that is not ours to judge.

    ValueError when the input cannot be read. Over MAX_INPUT only the top-level strings are read, so input is None:
    the call is judged on its session's budget alone. input is what a tool call would do; it is never printed."""
    if len(raw) > MAX_INPUT:
        doc = top_level(raw)
    else:
        try:
            doc = json.loads(raw)
            doc["hook_event_name"]
        except (ValueError, KeyError, TypeError, RecursionError):
            raise ValueError("unreadable")
    name = doc.get("hook_event_name")
    if not isinstance(name, str):
        raise ValueError("unreadable")  # a list or a dict is no event name (and cannot be hashed)
    kind = KINDS.get(name)
    if kind is None:
        return None
    return {"kind": kind, "tool": str(doc.get("tool_name") or "")[:64] if kind == "tool" else "",
            "session": _short(doc.get("session_id")), "cwd": _short(doc.get("cwd"), 4096),
            "agent": None, "input": doc.get("tool_input") if kind == "tool" else None,
            "transcript": _short(doc.get("transcript_path"), 4096)}


def parse_partial(raw):
    """What can be read of input that is broken or cut off: the top-level strings. Always an event; input is None."""
    doc = top_level(raw)
    kind = KINDS.get(doc.get("hook_event_name"), "tool")
    return {"kind": kind, "tool": _short(doc.get("tool_name"), 64) if kind == "tool" else "",
            "session": _short(doc.get("session_id")), "cwd": _short(doc.get("cwd"), 4096), "agent": None, "input": None,
            "transcript": _short(doc.get("transcript_path"), 4096)}


def session_of(raw):
    """The session id of input that cannot be parsed, from its top-level strings, or ""."""
    return _short(top_level(raw).get("session_id"))


def _short(value, limit=128):
    return value[:limit] if isinstance(value, str) else ""


def respond(action, kind, message=""):
    """The hook's answer. Only ever nothing, a note, or a refusal: never "allow" that would override another hook."""
    if action == "allow" or not message:
        return Response(0)
    if action == "deny" and kind not in ("prompt", "tool"):  # kind unknown: exit 2 stops either event
        return Response(2, "", message)
    if action == "warn":
        return Response(0, json.dumps({"systemMessage": message}))
    if action == "wrapup":  # text for the model next to the tool result; no permissionDecision, so no gate is loosened
        return Response(0, json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": message}}))
    if kind == "prompt":
        return Response(0, json.dumps({"decision": "block", "reason": message}))
    return Response(0, json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": message}}))


def entries(command=MARK):
    """The hook entries to add, per event."""
    out = {}
    for event, matcher in EVENTS:
        entry = {"hooks": [{"type": "command", "command": command, "timeout": TIMEOUT}]}
        if matcher:
            entry["matcher"] = matcher
        out[event] = entry
    return out


def install_snippet(command=MARK):
    return json.dumps({"hooks": {e: [v] for e, v in entries(command).items()}}, indent=2)


def is_ours(command, name=NAME):
    """Whether a hook command is the one we write, in either form and no other: `caimander guard NAME` (older versions,
    needs PATH) or `<python> -m caimander guard NAME` (one word for the interpreter, its full path)."""
    try:
        words = shlex.split(command) if isinstance(command, str) else []
    except ValueError:
        return False
    # exactly these: a command that does anything else as well (`a; python3 -m …`, `sh -c … -m …`) is not ours to touch
    return words == ["caimander", "guard", name] or (len(words) == 5 and words[1:] == ["-m", "caimander", "guard", name])


def ours(entry, name=NAME):
    return isinstance(entry, dict) and isinstance(entry.get("hooks"), list) and any(
        isinstance(h, dict) and is_ours(h.get("command"), name) for h in entry["hooks"])


def commands(settings, name=NAME):
    """The commands of our hooks that are in the settings (what the tool will really run)."""
    found = []
    for event, _ in EVENTS:
        for entry in _hooks(settings).get(event, []):
            for h in entry["hooks"] if ours(entry, name) else []:
                if isinstance(h, dict) and is_ours(h.get("command"), name) and h["command"] not in found:
                    found.append(h["command"])
    return found


def add(settings, command=MARK, name=NAME):
    """settings with our entries added next to the others; the same object when nothing changes. An entry of ours with
    another command (an older form, or another path) gets this command in its place. ValueError if the shape is unknown."""
    hooks = _hooks(settings)
    result = dict(settings)
    result["hooks"] = new = dict(hooks)
    for event, entry in entries(command).items():
        found = new.get(event, [])
        if not isinstance(found, list):
            raise ValueError("hooks.%s" % event)
        if any(ours(x, name) for x in found):
            new[event] = [dict(x, hooks=[dict(h, command=command, timeout=TIMEOUT) if isinstance(h, dict) and is_ours(h.get("command"), name) else h
                                         for h in x["hooks"]]) if ours(x, name) else x for x in found]
        else:
            new[event] = found + [entry]
    return result if result != settings else settings


def remove(settings, name=NAME):
    """settings without the entries we added: our hook is taken out of an entry, an entry left empty is dropped."""
    hooks = _hooks(settings)
    result = dict(settings)
    result["hooks"] = new = dict(hooks)
    for event, found in hooks.items():
        if not isinstance(found, list):
            raise ValueError("hooks.%s" % event)
        kept = []
        for entry in found:
            if ours(entry, name):
                rest = [h for h in entry["hooks"] if not (isinstance(h, dict) and is_ours(h.get("command"), name))]
                if rest:
                    kept.append(dict(entry, hooks=rest))
            else:
                kept.append(entry)
        if kept == found:
            continue  # nothing of ours here: leave the event exactly as it was
        if kept:
            new[event] = kept
        else:
            del new[event]
    if not new:
        del result["hooks"]
    return result


def _hooks(settings):
    if not isinstance(settings, dict):
        raise ValueError("top")
    hooks = settings.get("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks")
    for event, found in hooks.items():
        if not isinstance(found, list) or not all(isinstance(x, dict) for x in found):
            raise ValueError("hooks.%s" % event)
    return hooks


def side_by_side(settings, name=NAME):
    """(installed, others): our entry is in every event, and other hooks are there too (so we do not replace them)."""
    hooks = _hooks(settings)
    installed = all(any(ours(x, name) for x in hooks.get(e, [])) for e, _ in EVENTS)
    others = any(not ours(x, name) for e, _ in EVENTS for x in hooks.get(e, []))
    return installed, others
