"""Usage guard: a decision from numbers (core), a file the scan writes (limits), one class per tool (claude, ...)."""
from typing import NamedTuple, Optional

from . import core, limits


class Verdict(NamedTuple):
    decision: str
    subject: str = ""      # "project/card" or "project": what ran out
    percent: int = 0


def judge(event, doc, overrides, now):
    """The worse of the card's and the project's decision for the session's one doing card.

    A session with no known agent, no doing card or more than one: no verdict, so no block."""
    if not doc or not isinstance(doc, dict):
        return Verdict(core.ALLOW)
    try:
        thresholds = core.Thresholds(*doc["thresholds"])
        max_age, generated = doc["max_age"], doc["generated"]
        agent = event.get("agent") or doc["sessions"].get(event.get("session"))
        if not core.valid(thresholds) or agent in doc["exempt"] or agent not in doc["agents"]:
            return Verdict(core.ALLOW)
        entry = doc["agents"][agent]
        project, doing = entry["project"], entry["doing"]
        if len(doing) != 1 or doing[0] is None:
            return Verdict(core.ALLOW)
        candidates = []
        for key, item in ((project + "/" + doing[0], doc["cards"].get(project + "/" + doing[0])),
                          (project, doc["projects"].get(project))):
            if item and item.get("budget"):
                candidates.append((key, item["used"], item["budget"] + limits.extra(overrides, key)))
        best = Verdict(core.ALLOW)
        for key, used, budget in candidates:
            decision = core.decide(used, budget, generated, now, thresholds, max_age)
            if core.ORDER.index(decision) > core.ORDER.index(best.decision):
                best = Verdict(decision, key, used * 100 // budget)
        return best
    except (KeyError, TypeError, ValueError, AttributeError):
        return Verdict(core.ALLOW)  # a file we cannot read lets everything through
