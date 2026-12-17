"""chef-watch (SPEC section 14): rules over the board's data, and a short fixed message to wake the chef.

No model is called here and no new service starts: `caimander chef-watch --once` does one check, and `serve` repeats it
when the config turns it on. The message holds words from a fixed list, ids that passed the name rule and numbers: never a title,
a description, a log line or any text an agent wrote."""
import contextlib
import fcntl
import json
import os
import re
import subprocess
import time
from datetime import datetime

from .spec import NAME

PREFIX = "caimander-watch 1"
MAX_PARTS = 5          # events in one message
MAX_TEXT = 600
MIN_UNASSIGNED = 100000  # tokens: a share of a few tokens says nothing
AWAKE = ("idle", "done")  # the states of herdr in which the chef is not in the middle of something
URGENT = ("budget_hold", "pool_over", "agent_blocked")
STATE = "~/.cache/caimander/chef-watch.json"
KEEP = 24 * 3600
BLOCKED = "blocked"
RECENT = []   # the wake times of this process: they hold when the state file is deleted or rewritten under it


def _id(value):
    return isinstance(value, str) and bool(NAME.fullmatch(value))


def events(view, data, config, state, now):
    """The things that call for the chef, as {key: (kind, text)}. key is what dedupes: the same key is told once until it
    goes away. view is overview.build's result, data the collected agents. state["since"] is updated: when this check
    first saw a card waiting or an agent blocked (the board has no such time)."""
    watch, found, seen = config.chef_watch, {}, set()

    def add(kind, key, text):
        found[kind + ":" + key] = (kind, text)

    for project in view["projects"]:
        name = project["name"]
        if project["level"] in ("hold", "stop") and _id(name):
            add("budget_hold", name, "budget_hold project=%s" % name)
        for agent in project["agents"]:
            if agent["state"] == BLOCKED and _id(agent["name"]):
                seen.add("blocked:" + agent["name"])
                first = state["since"].setdefault("blocked:" + agent["name"], now)
                if now - first >= watch.blocked_minutes * 60:
                    add("agent_blocked", agent["name"], "agent_blocked agent=%s" % agent["name"])
    for pool in view["pools"]:
        if pool.get("level") in ("hold", "stop") and _id(pool["name"]):
            add("pool_over", pool["name"], "pool_over pool=%s" % pool["name"])
    waiting = view["waiting"]
    if len(waiting) >= watch.waiting_min:
        add("waiting_pile", "all", "waiting_pile n=%d" % len(waiting))
    for item in waiting:
        if _id(item["project"]) and _id(item["card"]):
            mark = "waiting:%s/%s" % (item["project"], item["card"])
            seen.add(mark)
            if now - state["since"].setdefault(mark, now) >= watch.waiting_hours * 3600:
                add("waiting_old", "%s/%s" % (item["project"], item["card"]),
                    "waiting_old project=%s card=%s" % (item["project"], item["card"]))
    share = view["unassigned"]
    if share["used"] >= MIN_UNASSIGNED and share["share"] * 100 > watch.unassigned_percent:
        add("unassigned_high", "all", "unassigned_high share=%d" % round(share["share"] * 100))
    if view["guard"]["stale_seconds"] is not None:
        add("stalled", "guard", "stalled guard=1")
    for a in data.agents:
        if (a.stale and a.updated is not None and now - a.updated.timestamp() >= watch.stalled_hours * 3600
                and a.machine == config.machine and _id(a.agent) and any(t["status"] == "doing" for t in a.tasks)):
            add("stalled", a.agent, "stalled agent=%s" % a.agent)
    for key in [k for k in state["since"] if k not in seen]:
        del state["since"][key]  # it has cleared: the next time starts the clock again
    return found


def in_quiet(quiet, now):
    if not quiet:
        return False
    at = datetime.fromtimestamp(now)
    minute = at.hour * 60 + at.minute
    start, end = quiet
    return start <= minute < end if start < end else minute >= start or minute < end


def load(path, now):
    """The state file as a dict. Missing is a first run; one that cannot be read counts as a wake just now, so a broken file
    makes the check wait, never wake more."""
    fresh = {"since": {}, "sent": {}, "wakes": []}
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            doc = json.load(f)
        number = lambda v: type(v) in (int, float) and v == v  # noqa: E731
        if not (isinstance(doc, dict) and isinstance(doc.get("since"), dict) and isinstance(doc.get("sent"), dict)
                and isinstance(doc.get("wakes"), list)
                and all(number(v) for v in list(doc["since"].values()) + list(doc["sent"].values()) + doc["wakes"])):
            raise ValueError
        return {"since": doc["since"], "sent": doc["sent"], "wakes": doc["wakes"]}
    except FileNotFoundError:
        return fresh
    except (OSError, ValueError, RecursionError):
        return dict(fresh, wakes=[now])


def save(path, state, now):
    path = os.path.expanduser(path)
    state["wakes"] = [w for w in state["wakes"] if w > now - KEEP]
    state["since"] = dict(list(state["since"].items())[-500:])
    state["sent"] = dict(list(state["sent"].items())[-500:])
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    from .files import write_atomic
    write_atomic(path, json.dumps(state, separators=(",", ":")))


def allowed(state, watch, now):
    """Whether the hourly and the daily limit leave room. A time in the future (a clock that went back) counts as recent."""
    times = set(state["wakes"]) | set(RECENT)
    hour = sum(w > now - 3600 for w in times)
    day = sum(w > now - KEEP for w in times)
    return hour < watch.max_per_hour and day < watch.max_per_day


def text(parts):
    return (PREFIX + " | " + " | ".join(parts))[:MAX_TEXT]


def wake(agent, message, run=subprocess.run):
    """herdr agent prompt <agent> <message>, on this machine, with no shell. True when herdr took it."""
    try:
        done = run(["herdr", "agent", "prompt", agent, message], capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


@contextlib.contextmanager
def _locked(path, dry_run):
    """One check at a time over the state file (serve and a scheduled --once may both run)."""
    if dry_run:
        yield
        return
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with open(path + ".lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def check(view, data, config, now, path=STATE, dry_run=False, run=subprocess.run):
    """One check. Returns {"events": [text], "woke": bool, "reason": str}; reason is "" when it woke or when there was nothing
    new. Nothing is written with dry_run."""
    watch = config.chef_watch
    with _locked(path, dry_run):
        state = load(path, now)
        found = events(view, data, config, state, now)
        for key in [k for k in state["sent"] if k not in found]:
            del state["sent"][key]  # gone: if it comes back it is new
        new = {k: v for k, v in found.items() if k not in state["sent"]}
        if in_quiet(watch.quiet, now):
            new = {k: v for k, v in new.items() if v[0] in URGENT}
        order = sorted(new.items(), key=lambda kv: (kv[1][0] not in URGENT, kv[0]))[:MAX_PARTS]
        result = {"events": [v[1] for _, v in order], "woke": False, "reason": ""}

        def done(reason):
            result["reason"] = reason
            if not dry_run:
                save(path, state, now)
            return result

        if not order:
            return done("")
        chef = next((a for a in data.agents if a.agent == watch.agent and a.machine == config.machine), None)
        mine = next((a for a in view["agents"] if a["name"] == watch.agent), None)
        if chef is None or chef.state not in AWAKE:
            return done("busy")
        if mine and mine["level"] in ("hold", "stop"):
            return done("budget")
        if not allowed(state, watch, now):
            return done("limit")
        if dry_run:
            return done("dry_run")
        if not wake(watch.agent, text([v[1] for _, v in order]), run):
            return done("failed")
        for key, _ in order:
            state["sent"][key] = now
        state["wakes"].append(now)
        RECENT.append(now)
        del RECENT[:-50]
        result["woke"] = True
        return done("")


def run(config, dry_run=False, wait=True, now=None):
    """Scan as `board --json` does (the guard's file is not touched), then check once."""
    from . import overview, usage  # not at the top: the module is read by config tests and by the hook's neighbours
    from .collect import collect
    if wait:
        usage.refresh_remotes(config, wait=True)
    data = collect(config)
    numbers, totals, today = usage.gather(data, config, write=False)
    view = overview.build(data, numbers, totals, today, config, data.at, text=False)
    return check(view, data, config, time.time() if now is None else now, dry_run=dry_run)
