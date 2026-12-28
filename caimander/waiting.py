"""Best-effort first observations. Only the server updates this cache."""
import json
import os

from .files import read_regular, write_atomic
from .spec import ask_hash

PATH = "~/.cache/caimander/waiting.json"
LIMIT = 2 * 1024 * 1024


def key(machine, agent, task):
    # Names cannot contain '/'. Terminal-only questions still have a title and description.
    question = task if task.get("ask") else dict(task, ask={})
    return "/".join((machine, agent, task["id"], ask_hash(question)))


def read():
    try:
        raw = read_regular(os.path.expanduser(PATH), LIMIT)
        if len(raw) <= LIMIT:
            saved = json.loads(raw)
            if isinstance(saved, dict):
                return {k: v for k, v in saved.items() if type(v) in (int, float) and 0 < v < 10**11}
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def observe(data):
    old = read()
    now = data.at.timestamp()
    current = {}
    for a in data.agents:
        for task in a.tasks:
            if task["status"] == "waiting" and task["id"]:
                k = key(a.machine, a.agent, task)
                current[k] = min(old.get(k, now), now)
    if current == old:
        return
    try:
        path = os.path.expanduser(PATH)
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        text = json.dumps(current, separators=(",", ":"))
        if len(text) <= LIMIT:
            write_atomic(path, text)
    except OSError:
        pass


def ordered(tasks, now, saved):
    """Attach ages to the board's copies only. Unknown times sort last."""
    for task in tasks:
        since = saved.get(key(task["machine"], task["agent"], task)) if task["id"] else None
        task["since"] = since if since and since <= now else None
    return sorted(tasks, key=lambda task: task["since"] or float("inf"))
