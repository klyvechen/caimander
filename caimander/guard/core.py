"""The guard's decision: a pure function, nothing about any tool in here."""
import os
import re
import sys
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


# The user's own things: a tool call that runs one of these, or writes these files, is refused whatever the budget says.
# Looked at: the fields that say what to run or where to write, not free text (a README that mentions them is fine).
_RUN = re.compile(r"guard(?:\s+-+[\w-]+(?:=\S*)?)*\s+\$?(?:allow|install|uninstall)\b", re.I)
_FILE = re.compile(r"guard-[lo]|caimander/config\.json", re.I)  # guard-limits*, guard-override* (a glob too), the config
FIELDS = ("command", "cmd", "script", "file_path", "path", "notebook_path", "new_path", "target", "dest")
MAX_DEPTH = 12


def _plain(text):
    """The text with the quoting and path tricks a shell would undo: al''low, guard-ov""erride, /./, //."""
    text = re.sub(r"['\"\\]", "", text)
    return re.sub(r"/(?:\.?/)+", "/", text)


def touches_limits(value, depth=0):
    """True when a tool call's arguments run `guard allow|install|uninstall` or touch the limits, override or config file.

    value is the tool's input (any nesting). Too deep to read counts as a hit.
    shortcut: a command built at run time (variables, base64, a script file) gets through; the terminal check
    in allow() and install.change() and the 0600 files are the other barrier, and neither stops the same user."""
    if depth > MAX_DEPTH:
        return True
    if isinstance(value, dict):
        for key, item in value.items():
            if key in FIELDS and isinstance(item, str):
                text = _plain(item)
                if _RUN.search(text) or _FILE.search(os.path.normpath(text) if key.endswith("path") else text):
                    return True
            elif isinstance(item, (dict, list)) and touches_limits(item, depth + 1):
                return True
        return False
    return isinstance(value, list) and any(touches_limits(v, depth + 1) for v in value)


def at_terminal():
    """install, uninstall and allow are the user's: a terminal on both ends. An agent's shell has none."""
    return sys.stdin.isatty() and sys.stdout.isatty()
