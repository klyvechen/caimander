"""Claude Code: hook JSON in, hook answer out, and the settings.json entries. Everything specific to it is here."""
import json
from typing import NamedTuple

from . import core

NAME = "claude"
MARK = "caimander guard claude"  # the command we add; this is how our entries are found again
SETTINGS = "~/.claude/settings.json"
EVENTS = (("UserPromptSubmit", None), ("PreToolUse", "*"))
KINDS = {"UserPromptSubmit": "prompt", "PreToolUse": "tool"}
MAX_TEXT = 200000


class Response(NamedTuple):
    code: int
    out: str = ""
    err: str = ""


def _strings(value, depth=0):
    if isinstance(value, str):
        yield value
    elif depth < 8 and isinstance(value, dict):
        for k, v in value.items():
            yield str(k)
            yield from _strings(v, depth + 1)
    elif depth < 8 and isinstance(value, list):
        for v in value:
            yield from _strings(v, depth + 1)


def parse(raw):
    """{kind, tool, session, cwd, agent, text} from the hook's stdin, or None when it is not ours to judge.

    text is what a tool call would do (for the protected-files check); it is never printed or stored."""
    try:
        doc = json.loads(raw)
        kind = KINDS.get(doc["hook_event_name"])
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if kind is None:
        return None
    text = "\n".join(_strings(doc.get("tool_input")))[:MAX_TEXT] if kind == "tool" else ""
    return {"kind": kind, "tool": str(doc.get("tool_name") or "")[:64] if kind == "tool" else "",
            "session": _short(doc.get("session_id")), "cwd": _short(doc.get("cwd"), 4096),
            "agent": None, "text": text}


def _short(value, limit=128):
    return value[:limit] if isinstance(value, str) else ""


def respond(action, kind, message=""):
    """The hook's answer. Only ever nothing, a note, or a refusal: never "allow" that would override another hook."""
    if action == "allow" or not message:
        return Response(0)
    if action == "warn":
        return Response(0, json.dumps({"systemMessage": message}))
    if kind == "prompt":
        return Response(0, json.dumps({"decision": "block", "reason": message}))
    return Response(0, json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": message}}))


def entries():
    """The hook entries to add, per event."""
    out = {}
    for event, matcher in EVENTS:
        entry = {"hooks": [{"type": "command", "command": MARK}]}
        if matcher:
            entry["matcher"] = matcher
        out[event] = entry
    return out


def install_snippet():
    return json.dumps({"hooks": {e: [v] for e, v in entries().items()}}, indent=2)


def ours(entry):
    return isinstance(entry, dict) and isinstance(entry.get("hooks"), list) and any(
        isinstance(h, dict) and h.get("command") == MARK for h in entry["hooks"])


def add(settings):
    """settings with our entries added next to the others; the same object when nothing is missing. ValueError if the shape is unknown."""
    hooks = _hooks(settings)
    result = dict(settings)
    result["hooks"] = new = dict(hooks)
    for event, entry in entries().items():
        found = new.get(event, [])
        if not isinstance(found, list):
            raise ValueError("hooks.%s" % event)
        if not any(ours(x) for x in found):
            new[event] = found + [entry]
    return result


def remove(settings):
    """settings without the entries we added: our hook is taken out of an entry, an entry left empty is dropped."""
    hooks = _hooks(settings)
    result = dict(settings)
    result["hooks"] = new = dict(hooks)
    for event, found in hooks.items():
        if not isinstance(found, list):
            raise ValueError("hooks.%s" % event)
        kept = []
        for entry in found:
            if ours(entry):
                rest = [h for h in entry["hooks"] if not (isinstance(h, dict) and h.get("command") == MARK)]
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


def side_by_side(settings):
    """(installed, others): our entry is in every event, and other hooks are there too (so we do not replace them)."""
    hooks = _hooks(settings)
    installed = all(any(ours(x) for x in hooks.get(e, [])) for e, _ in EVENTS)
    others = any(not ours(x) for e, _ in EVENTS for x in hooks.get(e, []))
    return installed, others
