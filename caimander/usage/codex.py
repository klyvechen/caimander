"""Codex CLI logs: token_count events, plus cwd, branch and model for attribution."""
import glob
import hashlib
import json
import os

from .common import BRANCH, MODEL, Event, key, new_lines, number, open_regular, timestamp

PATTERN = "~/.codex/sessions/**/*.jsonl"
WANTED = (b'"token_count"', b'"turn_context"')
FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
          "reasoning_output_tokens")


MAX_PARENTS = 8  # a chain of sessions longer than this (or one that loops) is not followed further
MAX_FIRST_LINE = 1 << 20  # a first line longer than this is no session header
ID = 36  # a session file ends in its id and ".jsonl": rollout-<time>-<id>.jsonl


def forget(files):
    """Drop the read positions of the Codex logs: the next scan reads them from the start (an event already in the
    ledger keeps its numbers; only a place it lacked is filled in)."""
    for path in glob.glob(os.path.expanduser(PATTERN), recursive=True):
        files.pop(key(path), None)


def scan(files, since):
    paths = sorted(glob.glob(os.path.expanduser(PATTERN), recursive=True))
    by_id = {os.path.basename(p)[-ID - 6:-6]: p for p in paths}
    roots = {}  # id of a session -> (its working directory, its parent's id), read once per scan
    for path in paths:
        try:
            if os.path.getmtime(path) < since:
                continue
        except OSError:
            continue
        f = open_regular(path)
        if f is None:
            continue
        with f:
            line = _first(f)
            cwd, branch = _meta(line)  # first line; cwd is not kept between runs
            cwd = _root_cwd(line, cwd, by_id, roots)
            memo = files.setdefault(key(path), {})
            for _, line in new_lines(f, memo):
                if any(w in line for w in WANTED):
                    event = _line(line, memo, cwd, branch)
                    if event:
                        yield event


def _first(f):
    """The first line of a session file, or b"" when it is longer than MAX_FIRST_LINE (then it has no header for us)."""
    line = f.readline(MAX_FIRST_LINE + 1)
    return line if len(line) <= MAX_FIRST_LINE else b""


def _parent(line):
    """The id of the session this one was started from (a subagent, a review), or ""."""
    try:
        parent = json.loads(line)["payload"].get("parent_thread_id")
        return parent if isinstance(parent, str) else ""
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return ""


def _root_cwd(line, cwd, by_id, seen):
    """The working directory of the session at the top of this one's chain of parents: a session started from another
    belongs to the work of the one it came from. Only the first line of each file is read (never the conversation).
    A parent that is missing, a chain that loops or is longer than MAX_PARENTS: the last directory that was read."""
    visited, parent = set(), _parent(line)
    for _ in range(MAX_PARENTS):
        if not parent or parent in visited or parent not in by_id:
            break
        visited.add(parent)
        if parent not in seen:
            f = open_regular(by_id[parent])
            if f is None:
                break
            with f:
                first = _first(f)
            seen[parent] = (_meta(first)[0], _parent(first))
        parent_cwd, grand = seen[parent]
        cwd = parent_cwd or cwd
        parent = grand
    return cwd


def _meta(line):
    try:
        d = json.loads(line)
        if d["type"] != "session_meta":
            return "", ""
        payload = d["payload"]
        cwd, branch = payload.get("cwd"), (payload.get("git") or {}).get("branch")
        return (cwd if isinstance(cwd, str) else "",
                branch if isinstance(branch, str) and BRANCH.fullmatch(branch) else "")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return "", ""


def _line(line, memo, cwd, branch):
    try:
        d = json.loads(line)
        payload = d["payload"]
        if d["type"] == "turn_context":
            model = payload.get("model")
            if isinstance(model, str) and MODEL.fullmatch(model):
                memo["model"] = model
            return None
        if d["type"] != "event_msg" or payload.get("type") != "token_count":
            return None
        info = payload["info"]
        last, running = info["last_token_usage"], info["total_token_usage"]
        when = timestamp(d["timestamp"])
        if when is None:
            return None
        n = {name: number(last.get(name)) for name in FIELDS}
        output = n["output_tokens"]
        if info.get("last_usage_includes_reasoning") is False:
            output += n["reasoning_output_tokens"]
        # Repeated events and history replayed into a forked session carry the same numbers,
        # so the numbers themselves are the id.
        numbers = [number(u.get(name)) for u in (running, last) for name in FIELDS]
        return Event(
            id="x:" + hashlib.sha256(repr(numbers).encode()).hexdigest()[:24], source="codex",
            when=when, agent="codex", model=memo.get("model", "unknown"),
            # OpenAI counts cached and cache-written tokens inside input_tokens (SPEC 9.3).
            input=max(0, n["input_tokens"] - n["cached_input_tokens"] - n["cache_write_input_tokens"]),
            output=output, cache_write=n["cache_write_input_tokens"],
            cache_read=n["cached_input_tokens"], cwd=cwd, branch=branch)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
