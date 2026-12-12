"""Codex CLI logs: token_count events, plus cwd, branch and model for attribution."""
import glob
import hashlib
import json
import os

from .common import BRANCH, MODEL, Event, key, new_lines, number, open_regular, timestamp

PATTERN = "~/.codex/sessions/**/*.jsonl"
WANTED = (b'"token_count"', b'"turn_context"')
ID_PREFIX = "x3:"
FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
          "reasoning_output_tokens")


def _paths():
    return sorted(glob.glob(os.path.expanduser(PATTERN), recursive=True))


def forget(files):
    """Drop the read positions of the codex logs, so the next scan reads them from the start."""
    for path in _paths():
        files.pop(key(path), None)


def scan(files, since):
    for path in _paths():
        try:
            if os.path.getmtime(path) < since:
                continue
        except OSError:
            continue
        f = open_regular(path)
        if f is None:
            continue
        with f:
            cwd, branch = _meta(f.readline())  # first line; cwd is not kept between runs
            memo = files.setdefault(key(path), {})
            for _, line in new_lines(f, memo):
                if any(w in line for w in WANTED):
                    event = _line(line, memo, cwd, branch)
                    if event:
                        yield event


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
        # A fork (of a fork) copies its parents' events with the same time and numbers, so those are the id.
        # The session is left out on purpose; two sessions matching to the millisecond can be ignored.
        numbers = [number(u.get(name)) for u in (running, last) for name in FIELDS]
        if numbers == memo.get("last"):
            return None  # Codex logs the previous event again, later: the totals did not move
        memo["last"] = numbers
        return Event(
            id=ID_PREFIX + hashlib.sha256(repr([d["timestamp"]] + numbers).encode()).hexdigest()[:32],
            source="codex",
            when=when, agent="codex", model=memo.get("model", "unknown"),
            # OpenAI counts cached and cache-written tokens inside input_tokens (SPEC 9.3).
            input=max(0, n["input_tokens"] - n["cached_input_tokens"] - n["cache_write_input_tokens"]),
            output=output, cache_write=n["cache_write_input_tokens"],
            cache_read=n["cached_input_tokens"], cwd=cwd, branch=branch)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
