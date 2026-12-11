"""Codex CLI logs: token_count events, plus cwd, branch and model for attribution."""
import glob
import hashlib
import json
import os

from .common import BRANCH, ID, MODEL, Event, key, new_lines, number, open_regular, timestamp

PATTERN = "~/.codex/sessions/**/*.jsonl"
WANTED = (b'"token_count"', b'"turn_context"')
FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
          "reasoning_output_tokens")


def scan(files, since):
    for path in sorted(glob.glob(os.path.expanduser(PATTERN), recursive=True)):
        try:
            if os.path.getmtime(path) < since:
                continue
        except OSError:
            continue
        f = open_regular(path)
        if f is None:
            continue
        with f:
            cwd, branch, session, parent, started = _meta(f.readline())  # first line; cwd is not kept between runs
            memo = files.setdefault(key(path), {})
            if not memo.get("session_keys"):
                memo.clear()  # replay existing logs once to upgrade their ledger keys
            for _, line in new_lines(f, memo):
                if any(w in line for w in WANTED):
                    event = _line(line, memo, cwd, branch, session, parent, started)
                    if event:
                        yield event
            memo["session_keys"] = True


def _meta(line):
    try:
        d = json.loads(line)
        if d["type"] != "session_meta":
            return "", "", "", "", None
        payload = d["payload"]
        cwd, branch = payload.get("cwd"), (payload.get("git") or {}).get("branch")
        session, parent = payload.get("id"), payload.get("forked_from_id")
        return (cwd if isinstance(cwd, str) else "",
                branch if isinstance(branch, str) and BRANCH.fullmatch(branch) else "",
                session if isinstance(session, str) and ID.fullmatch(session) else "",
                parent if isinstance(parent, str) and ID.fullmatch(parent) else "",
                timestamp(payload.get("timestamp") or d.get("timestamp")))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return "", "", "", "", None


def _line(line, memo, cwd, branch, session, parent, started):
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
        # Identical cumulative counters are common across independent sessions.
        # Inherited events retain their timestamp from before the fork.
        numbers = [number(u.get(name)) for u in (running, last) for name in FIELDS]
        legacy_id = "x:" + hashlib.sha256(repr(numbers).encode()).hexdigest()[:24]
        owner = parent if parent and started and when < started else session
        event_id = legacy_id
        if owner:
            event_id = "x2:" + hashlib.sha256((owner + legacy_id).encode()).hexdigest()[:32]
        return Event(
            id=event_id, legacy_id=legacy_id if owner else None, source="codex",
            when=when, agent="codex", model=memo.get("model", "unknown"),
            # OpenAI counts cached and cache-written tokens inside input_tokens (SPEC 9.3).
            input=max(0, n["input_tokens"] - n["cached_input_tokens"] - n["cache_write_input_tokens"]),
            output=output, cache_write=n["cache_write_input_tokens"],
            cache_read=n["cached_input_tokens"], cwd=cwd, branch=branch)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None
