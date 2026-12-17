"""The guard's decision: a pure function, nothing about any tool in here."""
import re
from typing import NamedTuple

ALLOW, WARN, BLOCK_PROMPT, BLOCK_TOOL = "allow", "warn", "block_prompt", "block_tool"
ORDER = (ALLOW, WARN, BLOCK_PROMPT, BLOCK_TOOL)
MAX_AGE = 600  # seconds; older limits data is not trusted, so everything is let through


class Response(NamedTuple):
    """What a hook process does: exit code, stdout, stderr. Each tool's respond() builds one in its own format."""
    code: int
    out: str = ""
    err: str = ""


class Thresholds(NamedTuple):
    """Percent of the budget. Past warn: say so; past block_prompt: no new prompt; past block_tool: no tool call."""
    warn: int = 80
    block_prompt: int = 100
    block_tool: int = 120


def valid(thresholds):
    values = tuple(thresholds)
    return (len(values) == 3 and all(type(v) is int and 1 <= v <= 1000 for v in values)
            and values[0] <= values[1] <= values[2])


def decide(used, budget, generated, now, thresholds=Thresholds(), max_age=MAX_AGE):
    """allow | warn | block_prompt | block_tool.

    used, budget: tokens. A missing, zero or negative budget means no limit (allow).
    generated, now: seconds; data older than max_age (or from the future) is not trusted: allow.
    Exact integer arithmetic, so 80% of 100 is warn at 80, not at 79.99."""
    if used is None or budget is None or budget <= 0 or generated is None or used < 0:
        return ALLOW
    if abs(now - generated) > max_age:
        return ALLOW
    for decision, limit in ((BLOCK_TOOL, thresholds.block_tool), (BLOCK_PROMPT, thresholds.block_prompt),
                            (WARN, thresholds.warn)):
        if used * 100 >= limit * budget:
            return decision
    return ALLOW


def worse(a, b):
    return a if ORDER.index(a) >= ORDER.index(b) else b


def action(decision, kind):
    """What a hook does with a decision: "allow", "warn" or "deny". Never anything that loosens another hook."""
    if decision == BLOCK_TOOL or (decision == BLOCK_PROMPT and kind == "prompt"):
        return "deny"
    if decision in (WARN, BLOCK_PROMPT) and kind == "prompt":  # a tool call already under way is not stopped yet
        return "warn"
    return "allow"


# Only the user changes limits: these in a tool call are refused whatever the budget says.
_PROTECTED = re.compile(r"guard(?:[\s\"'\\]+-+[\w-]+(?:=\S*)?)*[\s\"'\\]+(?:allow|install|uninstall)|guard-limits|guard-override|caimander/config\.json", re.I)


def touches_limits(text):
    """True when a tool call would run `guard allow|install|uninstall` or write the limits, override or config file.

    shortcut: matches the plain text only; a command built from pieces at run time gets through.
    Real protection is that `guard allow` needs a terminal and the files are mode 0600."""
    return bool(_PROTECTED.search(text))
