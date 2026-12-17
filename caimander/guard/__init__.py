"""Usage guard: a decision from numbers (core), a file the scan writes (limits), one class per tool (claude, ...)."""
import os
from typing import NamedTuple, Optional

from . import core, limits


class Verdict(NamedTuple):
    decision: str
    subject: str = ""      # "project/card" or "project": what ran out
    percent: int = 0


def _project_of(paths, cwd):
    """The project of the longest directory in paths that contains cwd, or None."""
    if not isinstance(paths, dict) or not isinstance(cwd, str) or not cwd.startswith("/"):
        return None
    cwd = os.path.normpath(cwd)
    found = [p for p in paths if cwd == p or cwd.startswith(p.rstrip("/") + "/")]
    return paths[max(found, key=len)] if found else None


def judge(event, doc, overrides, now):
    """The worse of the project's decision and, with exactly one doing card, that card's.

    A session whose agent has no status file (the user's own, ceo) or is exempt: no verdict, so no block."""
    if not doc or not isinstance(doc, dict) or doc.get("enabled") is False:  # off in the config
        return Verdict(core.ALLOW)
    try:
        thresholds = core.Thresholds(*doc["thresholds"])
        max_age, generated = doc["max_age"], doc["generated"]
        if not core.valid(thresholds):
            return Verdict(core.ALLOW)
        if event.get("by_cwd"):
            # A tool with no status files (Codex): the project is the one whose directory the session works in, and only
            # the project's budget counts. A directory that belongs to none, or a tool the user exempted: no verdict.
            project = _project_of(doc.get("paths"), event.get("cwd"))
            if project is None or event.get("source") in doc["exempt"]:
                return Verdict(core.ALLOW)
            pairs = [(project, doc["projects"].get(project))]
        else:
            agent = event.get("agent") or doc["sessions"].get(event.get("session"))
            if agent in doc["exempt"] or agent not in doc["agents"]:
                return Verdict(core.ALLOW)
            entry = doc["agents"][agent]
            project, doing = entry["project"], entry["doing"]
            # The project's budget always counts for an agent that has a status file. The card's only when it is
            # clear which card is meant: the agent writes the cards, so "none" or "two" must not lift a limit.
            pairs = [(project, doc["projects"].get(project))]
            if len(doing) == 1 and doing[0] is not None:
                pairs.insert(0, (project + "/" + doing[0], doc["cards"].get(project + "/" + doing[0])))
        best = Verdict(core.ALLOW)
        for key, item in pairs:
            if not item:
                continue
            # "budget" is the user's (routing, or the project's) and can stop; "own" is what the agent wrote, and only reminds
            for budget, ceiling in ((item.get("budget"), core.BLOCK_TOOL), (item.get("own"), core.WARN)):
                if not budget:
                    continue
                budget += limits.extra(overrides, key, now)
                decision = core.decide(item["used"], budget, generated, now, thresholds, max_age)
                if core.ORDER.index(decision) > core.ORDER.index(ceiling):
                    decision = ceiling
                if core.ORDER.index(decision) > core.ORDER.index(best.decision):
                    best = Verdict(decision, key, item["used"] * 100 // budget)
        return best
    except (KeyError, TypeError, ValueError, AttributeError):
        return Verdict(core.ALLOW)  # a file we cannot read lets everything through
