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
    block_tool: int = 110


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
    """What a hook does with a decision: "allow", "warn", "wrapup" or "deny". Never anything that loosens another hook.

    Past the budget a tool call still goes through, with a note to the model to wrap up; a new prompt is refused."""
    if decision == BLOCK_TOOL or (decision == BLOCK_PROMPT and kind == "prompt"):
        return "deny"
    if decision in (WARN, BLOCK_PROMPT) and kind == "prompt":
        return "warn"
    if decision == BLOCK_PROMPT:
        return "wrapup"
    return "allow"


# The user's own things: a call that runs one of these, or writes these files, is refused whatever the budget says.
# Looked at: the fields that say what to run or where to write, never free text; and not at all for tools that only read.
READ_ONLY = ("Read", "Grep", "Glob", "LS", "NotebookRead", "WebFetch", "WebSearch", "TodoWrite")
COMMAND_FIELDS = ("command", "cmd", "script", "args", "code")
PATH_FIELDS = ("file_path", "path", "notebook_path", "new_path", "file", "filename", "target", "dest")
_FLAGS = r"(?:\s+-+[\w-]+(?:=\S*)?)*"
_RUN = re.compile(r"\bcaimander\b%s\s+guard\b%s\s+\$?(?:allow|install|uninstall)\b" % (_FLAGS, _FLAGS), re.I)
_NAMES = r"guard-limits\.json|guard-override\.json"
_IN_TEXT = re.compile(r"/caimander/(?:%s|config\.json)\b|(?<![\w/.-])(?:%s)" % (_NAMES, _NAMES), re.I)
_PATH = re.compile(r"(?:(?:^|/)caimander/(?:%s|config\.json)|^(?:%s))$" % (_NAMES, _NAMES), re.I)
MAX_DEPTH = 12


def _plain(text):
    """The text with the quoting and path tricks a shell would undo: al''low, guard-ov""erride, /./, //."""
    text = re.sub(r"['\"\\]", "", text)
    return re.sub(r"/(?:\.?/)+", "/", text)


# The lines of an apply_patch text that name a file. Only these are read: the content of the patch is free text.
_PATCH_FILE = re.compile(r"^\*\*\* (?:Update File|Add File|Delete File|Move to):[ \t]*(.+?)[ \t]*$", re.M)


def _patch_files(text):
    """The paths on the header lines of a patch text, whichever way its lines end (\\n, \\r\\n or \\r)."""
    return [p.strip() for p in _PATCH_FILE.findall(text.replace("\r\n", "\n").replace("\r", "\n"))]


def _words(value, depth=0):
    """Every string in a field's value, a list of words (or a list in a list) too."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list) and depth < MAX_DEPTH:
        for item in value:
            yield from _words(item, depth + 1)


def touches_limits(tool, value, depth=0):
    """True when a tool call runs `caimander guard allow|install|uninstall` or writes the limits, override or config file.

    tool is the tool's name, value its input (any nesting; deeper than MAX_DEPTH is not read).
    shortcut: a command built at run time (variables, base64, a script file) gets through; the terminal check in
    allow() and install.change() and the 0600 files are the other barrier, and neither stops the same user."""
    if tool in READ_ONLY or depth > MAX_DEPTH:
        return False
    if isinstance(value, list):
        return any(touches_limits(tool, item, depth + 1) for item in value)
    if not isinstance(value, dict):
        return False
    for key, item in value.items():
        if key in COMMAND_FIELDS and tool == "apply_patch":
            # a patch is a file edit: only the files it names count, whatever its text says (a README may talk about guard install)
            if any(_PATH.search(os.path.normpath(_plain(p))) for w in _words(item) for p in _patch_files(w)):
                return True
        elif key in COMMAND_FIELDS:
            words = list(_words(item))
            if any(_RUN.search(_plain(w)) or _IN_TEXT.search(_plain(w)) for w in words + [" ".join(words)]):
                return True
            if any(_PATH.search(os.path.normpath(_plain(p))) for w in words for p in _patch_files(w)):
                return True
        elif key in PATH_FIELDS:
            if any(_PATH.search(os.path.normpath(_plain(w))) for w in _words(item)):
                return True
        elif touches_limits(tool, item, depth + 1):
            return True
    return False


def at_terminal():
    """install, uninstall and allow are the user's: a terminal on both ends. An agent's shell has none."""
    return sys.stdin.isatty() and sys.stdout.isatty()
