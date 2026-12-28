"""`caimander board --json`: the whole board as data for the chef role (SPEC section 13).

Nothing is computed here that the board or the report does not already compute: levels come from board.guard_level,
the pools, projects and the share of unassigned usage from usage.report.build. Only fields on the list below leave:
names, ids and numbers that passed the name rules, the states and statuses, and, unless asked not to, the title of a card
that is not done, which is text from an agent: masked, cut, and marked untrusted so a reader treats it as data."""
from . import board, waiting as waits
from .mask import mask
from .usage import report

VERSION = 1
MAX_PROJECTS = 50
MAX_CARDS = 100   # per project
MAX_WAITING = 100
TITLE_STATUSES = ("todo", "doing", "waiting")
MAX_TITLE = 80


def _level(usage, used, budget, own=False):
    return board.guard_level(usage, used, budget, reminder=own)[0][2:]  # "g-warn" -> "warn"


def _model(name, pools):
    """A suggested AI is a word an agent wrote: shown only as the report shows a model, else "other"."""
    return None if name is None else report.shown_model(name, pools)


def _title(text):
    clean = "".join(" " if c < " " or "\x7f" <= c <= "\x9f" or c in "  " else c for c in str(text))
    return mask(clean)[:MAX_TITLE]


def _card(usage, project, task, text, pools=()):
    item = board.guard_item(usage, project.name, task["id"])
    row = usage.tables.get(project.name, {}).get(task["id"], {})
    used = item["used"] if item else sum(row.values())
    budget = (item["budget"] or item["own"]) if item else None
    card = {"id": task["id"], "status": task["status"], "from": task.get("from"), "agent": task["agent"],
            "ai": _model(item["ai"] if item else task.get("ai"), pools), "budget": budget, "used": used,
            "level": _level(usage, used, budget, item["self"]) if item else "none"}
    if text and task["status"] in TITLE_STATUSES and task["title"]:
        card["text"] = {"title": _title(task["title"]), "untrusted": True}
    return card


def build(data, usage, totals, today, config, generated, text=True):
    """The overview (version 1). usage, totals and today are what usage.gather returned."""
    projects = board.projects(data.agents)
    chef = report.chef_cards_of(projects)
    weekly = report.build(usage, totals, today, config, generated, chef)
    levels = {p["name"]: p["level"] for p in weekly["projects"]}
    result, waiting = [], []
    saved = waits.read()
    for project in projects[:MAX_PROJECTS]:
        cards = []
        for task in waits.ordered(project.of("waiting"), data.at.timestamp(), saved):
            if task["id"] and len(waiting) < MAX_WAITING:
                waiting.append({"project": project.name, "card": task["id"], "agent": task["agent"]})
        for task in project.tasks:
            if not task["id"]:
                continue  # a card without an id cannot be named in a message to its PM
            if len(cards) < MAX_CARDS:
                cards.append(_card(usage, project, task, text, config.pools))
        result.append({"name": project.name, "level": levels.get(project.name, "none"),
                       "budget": config.budgets.get(project.name), "used": usage.projects.get(project.name, 0),
                       "agents": [{"name": a.agent, "state": a.state} for a in project.agents],
                       "cards": cards})
    agents = [{"name": name, "budget": budget, "used": usage.agents.get(name, 0),
               "level": _level(usage, usage.agents.get(name, 0), budget)} for name, budget in config.guard.agent_budgets]
    return {"version": VERSION, "updated": generated.isoformat(timespec="seconds"),
            "guard": {"enabled": usage.guard, "stale_seconds": usage.guard_stale},
            "week": weekly["week"], "projects": result, "agents": agents, "waiting": waiting,
            "unassigned": weekly["unassigned"], "pools": weekly["pools"], "chef_cards": weekly["chef_cards"],
            "quality": weekly["quality"]}
