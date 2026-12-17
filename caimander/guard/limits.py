"""The limits file (written by every scan) and the override file (written only by the user)."""
import json
import os
import re

from ..files import read_regular
from ..spec import NAME

LIMITS = "~/.cache/caimander/guard-limits.json"
OVERRIDE = "~/.config/caimander/guard-override.json"
MAX_BYTES = 1024 * 1024
MAX_SESSIONS = 2000
MAX_EXTRA = 10 ** 10
KEY = re.compile(r"%s(/%s)?" % (NAME.pattern, NAME.pattern))  # "project" or "project/card"


def read(path):
    """The parsed file, or None when it is missing, not a regular file, too big or not a JSON object."""
    try:
        raw = read_regular(os.path.expanduser(path), MAX_BYTES)
        doc = json.loads(raw) if len(raw) <= MAX_BYTES else None
    except (OSError, ValueError, RecursionError):
        return None
    return doc if isinstance(doc, dict) else None


def _count(value):
    return value if type(value) is int and 0 <= value <= MAX_EXTRA else 0


def extra(overrides, key):
    """Tokens the user added to a card or project."""
    allow = (overrides or {}).get("allow")
    item = allow.get(key) if isinstance(allow, dict) else None
    return _count(item.get("tokens")) if isinstance(item, dict) else 0


def build(data, config, summary, sessions, now):
    """What the guard reads: no text of any card, no path, only ids, counts and times."""
    from ..board import projects  # not at the top: the guard command must start fast
    agents = {}
    cards = card_table(config, summary, projects(data.agents))
    for a in data.agents:  # every agent with a status file, a broken one too: spoiling the file must not lift the limit
        project = a.project or config.agent_projects.get(a.agent)
        if a.machine == config.machine and project:
            agents[a.agent] = {"project": project, "doing": [t["id"] for t in a.tasks if t["status"] == "doing"]}
    named = {name: s for name, s in sessions.items() if s in agents}
    guard = config.guard
    return {"version": 1, "generated": int(now.timestamp()), "lang": config.lang,
            "thresholds": list(guard.thresholds), "max_age": guard.max_age, "exempt": list(guard.exempt),
            "agents": agents, "cards": cards,
            "projects": {p: {"used": summary.projects.get(p, 0), "budget": b} for p, b in config.budgets.items()},
            "sessions": dict(list(named.items())[-MAX_SESSIONS:])}


def card_table(config, summary, known):
    """"project/card" -> card_numbers, for the cards that have a budget or a suggested tool."""
    table = {}
    for p in known:
        for task in p.tasks:
            card = card_numbers(config, summary, p.name, task) if task["id"] else None
            if card:
                table["%s/%s" % (p.name, task["id"])] = card
    return table


def card_numbers(config, summary, project, task):
    """{used, budget, ai} for a card with a budget or a suggested tool, else None. The card's own fields win over routing."""
    route = next((r for r in config.routing if (task["id"] or "").startswith(r.prefix)), None)
    own, routed = task.get("budget"), route.budget if route else None
    # The card is written by the agent it limits: it may lower the routing budget, never raise it.
    budget = min(own, routed) if own and routed else own or routed
    ai = task.get("ai") or (route.ai if route else None)
    if not (budget or ai):
        return None
    used = sum(summary.tables.get(project, {}).get(task["id"], {}).values())
    # "self": the only budget is one the agent wrote for itself, so it is a suggestion, not a limit the user set
    return {"used": used, "budget": budget, "ai": ai, "self": bool(own and not routed)}
