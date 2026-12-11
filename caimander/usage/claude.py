"""Claude Code logs. Lines are picked by substring first, then only whitelisted fields are kept."""
import glob
import json
import os

from ..spec import NAME
from .common import BRANCH, ID, MODEL, Event, key, new_lines, number, open_regular, timestamp

PATTERNS = ("~/.claude*/projects/*/*.jsonl", "~/.claude*/projects/*/*/subagents/*.jsonl")
WANTED = (b'"type":"assistant"', b'"type":"agent-name"', b'"type":"custom-title"')


def scan(files, sessions, since):
    """files: per-file memo; sessions: session id -> agent name, so subagent files find theirs."""
    for pattern in PATTERNS:  # main logs first: they carry the agent names
        for path in sorted(glob.glob(os.path.expanduser(pattern))):
            try:
                if os.path.getmtime(path) < since:
                    continue
            except OSError:
                continue
            f = open_regular(path)
            if f is None:
                continue
            with f:
                yield from _file(f, files.setdefault(key(path), {}), sessions)


def _file(f, memo, sessions):
    records = []
    for _, line in new_lines(f, memo):
        if not any(w in line for w in WANTED):
            continue
        record = _pick(line)
        if record is None:
            continue
        if record[0] == "name":
            _, session, name, kind = record
            # agent-name wins over a title set by hand
            if kind == "agent-name" or session not in sessions:
                sessions[session] = name
        else:
            records.append(record[1:])
    for session, fields in records:  # after the loop, so a name written later still applies
        yield Event(agent=sessions.get(session, "claude"), source="claude", **fields)


def _pick(line):
    try:
        d = json.loads(line)
        kind, session = d["type"], d["sessionId"]
        if not isinstance(session, str) or not NAME.fullmatch(session):
            return None
        if kind in ("agent-name", "custom-title"):
            name = d["agentName" if kind == "agent-name" else "customTitle"]
            # free-text titles are not names and are never kept
            if isinstance(name, str) and NAME.fullmatch(name):
                return "name", session, name, kind
            return None
        if kind != "assistant":
            return None
        message = d["message"]
        usage, message_id, when = message["usage"], message["id"], timestamp(d["timestamp"])
        if when is None or not isinstance(message_id, str) or not ID.fullmatch(message_id):
            return None
        steps = usage.get("iterations")
        # With several iterations the top-level numbers leave some out.
        parts = [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) and len(steps) > 1 else [usage]
        total = lambda name: sum(number(p.get(name)) for p in parts)
        model, branch, cwd = message.get("model"), d.get("gitBranch"), d.get("cwd")
        return "usage", session, {
            "id": "c:" + message_id, "when": when,
            "model": model if isinstance(model, str) and MODEL.fullmatch(model) else "unknown",
            "input": total("input_tokens"), "output": total("output_tokens"),
            "cache_write": total("cache_creation_input_tokens"),
            "cache_read": total("cache_read_input_tokens"),
            "branch": branch if isinstance(branch, str) and BRANCH.fullmatch(branch) else "",
            "cwd": cwd if isinstance(cwd, str) else ""}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
