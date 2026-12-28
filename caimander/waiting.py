"""Best-effort first observations. Only the server updates this cache."""
import json
import os

from .files import read_regular, write_atomic
from .spec import ask_hash

PATH = "~/.cache/caimander/waiting.json"
RETENTION = 7 * 86400
LIMIT = 2 * 1024 * 1024


def key(machine, agent, task):
    # Names cannot contain '/'. Terminal-only questions still have a title and description.
    question = task if task.get("ask") else dict(task, ask={})
    return "/".join((machine, agent, task["id"], ask_hash(question)))


def _entries():
    try:
        raw = read_regular(os.path.expanduser(PATH), LIMIT)
        saved = json.loads(raw) if len(raw) <= LIMIT else None
    except (OSError, ValueError, RecursionError):
        return {}
    entries = {}
    if isinstance(saved, dict):
        for k, value in saved.items():
            # Old files only recorded first sight. Start their grace period on migration.
            if type(value) in (int, float) and 0 < value < 10**11:
                entries[k] = {"first": value, "last": None}
            elif isinstance(value, dict):
                first, last = value.get("first"), value.get("last")
                if all(type(n) in (int, float) for n in (first, last)) and 0 < first <= last < 10**11:
                    entries[k] = {"first": first, "last": last}
    return entries


def read():
    return {k: entry["first"] for k, entry in _entries().items()}


def observe(data):
    old = _entries()
    now = data.at.timestamp()
    hour = int(now // 3600) * 3600
    # A state-only agent from herdr has no status file to confirm a departure.
    valid = [a for a in data.agents if a.project and not a.error]
    seen = {(a.machine, a.agent) for a in valid}
    recent = {}
    for k, entry in old.items():
        last = entry["last"] or max(entry["first"], hour)
        if now - last < RETENTION:
            recent[k] = {"first": min(entry["first"], now), "last": min(last, now)}
    current = {k: entry for k, entry in recent.items() if tuple(k.split("/", 2)[:2]) not in seen}
    absent = set(current)
    for a in valid:
        for task in a.tasks:
            if task["status"] == "waiting" and task["id"]:
                k = key(a.machine, a.agent, task)
                first = recent[k]["first"] if k in recent else now
                current[k] = {"first": first, "last": max(first, hour)}
    if current == old:
        return
    try:
        path = os.path.expanduser(PATH)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        # Compact JSON is ASCII. Each removed member also frees one comma.
        text = json.dumps(current, separators=(",", ":"))
        if len(text) > LIMIT:
            size = len(text)
            for k in sorted(current, key=lambda k: (k not in absent, current[k]["last"])):
                if size <= LIMIT:
                    break
                size -= len(json.dumps({k: current.pop(k)}, separators=(",", ":"))) - 1
            if current == old:
                return
            text = json.dumps(current, separators=(",", ":"))
        write_atomic(path, text)
    except OSError:
        pass


def ordered(tasks, now, saved):
    """Attach ages to the board's copies only. Unknown times sort last."""
    for task in tasks:
        since = saved.get(key(task["machine"], task["agent"], task)) if task["id"] else None
        task["since"] = since if since and since <= now else None
    return sorted(tasks, key=lambda task: task["since"] or float("inf"))
