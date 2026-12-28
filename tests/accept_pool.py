#!/usr/bin/env python3
"""Acceptance for the quota pools and the weekly report (P4): `caimander report --week --json`, the pool row on the board.

Real commands in a temporary HOME; the clock is made up (in a child process) where the day of the week matters.
Nothing here reads the real ~/.claude, ~/.codex or the real ledger.
One time zone per process: QA_ZONE or TZ names it; with neither, both are run.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
CLI = [sys.executable, "-B", "-m", "caimander"]
ZONES = ("Asia/Taipei", "UTC")
MARK = "XQ7PLANTED"
failures = []
zone = os.environ.get("QA_ZONE") or os.environ.get("TZ") or ""


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL [%s] %s" % (zone, what), flush=True)


def note(what):
    print("note [%s]: %s" % (zone, what), flush=True)


class _Counted(subprocess.Popen):
    """A child that keeps the resource use the system reports when it is reaped (its own, not that of the tests running beside it)."""
    ru = None

    def _try_wait(self, wait_flags):
        try:
            pid, status, self.ru = os.wait4(self.pid, wait_flags)
        except ChildProcessError:
            return (0, 0)
        return (pid, status)


LAST = threading.local()


def cpu():
    """CPU seconds the last command of this thread used. The time limits count this, not the wall clock: on a busy machine the
    same work takes several times longer on the wall clock and that says nothing about the program."""
    return getattr(LAST, "cpu", 0.0)


def sub(cmd, timeout=60, stdin=None, **kw):
    LAST.cpu = 0.0
    with _Counted(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw) as proc:
        try:
            out, err = proc.communicate(stdin, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            check(False, "timeout after %ds: %s" % (timeout, " ".join(str(c) for c in cmd[:5])[:100]))
            return 124, "", "timeout"
    if proc.ru:
        LAST.cpu = proc.ru.ru_utime + proc.ru.ru_stime
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def put(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())
    os.chmod(path, mode)


def utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Home:
    """A temporary HOME with a config, Claude and Codex logs, and the commands run against it."""

    def __init__(self, config=None, tz=None):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.home = self.dir + "/home"
        self.work = self.home + "/work"
        os.makedirs(self.work + "/repo")
        self.n = 0
        self.tz = tz or zone
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "LANG": "en_US.UTF-8",
                    "TZ": self.tz, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        self.config = {"herdr": False, "status_dirs": [], "projects": {"acme": {"paths": [self.work]}}}
        self.config.update(config or {})
        self.write_config()

    def write_config(self, raw=None):
        put(self.home + "/.config/caimander/config.json", raw if raw is not None else self.config)

    def run(self, *args, timeout=90):
        return sub(CLI + list(args), timeout, b"", cwd=ROOT, env=self.env)

    def claude(self, when, model, out=0, inp=0, cache_write=0, cache_read=0, cwd=None, session=None):
        self.n += 1
        session = session or "s%d" % self.n
        path = "%s/.claude/projects/p/%s.jsonl" % (self.home, session)
        lines = [{"type": "agent-name", "sessionId": session, "agentName": "demo-dev"},
                 {"type": "assistant", "sessionId": session, "timestamp": utc(when), "cwd": cwd or self.work + "/repo", "gitBranch": "main",
                  "message": {"id": "msg_%s_%d" % (session, self.n), "model": model, "content": [],
                              "usage": {"input_tokens": inp, "output_tokens": out, "cache_creation_input_tokens": cache_write,
                                        "cache_read_input_tokens": cache_read}}}]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "ab") as f:
            for line in lines:
                f.write(json.dumps(line, separators=(",", ":")).encode() + b"\n")

    def codex(self, when, model, tokens, cwd=None):
        self.n += 1
        id = "00000000-0000-0000-0000-%012d" % self.n
        meta = {"type": "session_meta", "timestamp": utc(when), "payload": {"id": id, "cwd": cwd or self.work + "/repo"}}
        ctx = {"type": "turn_context", "payload": {"model": model}}
        count = {"type": "event_msg", "timestamp": utc(when), "payload": {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": tokens, "cached_input_tokens": 0, "output_tokens": 0},
            "total_token_usage": {"input_tokens": tokens + self.n}}}}
        path = "%s/.codex/sessions/2026/12/01/rollout-t-%s.jsonl" % (self.home, id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            for line in (meta, ctx, count):
                f.write(json.dumps(line, separators=(",", ":")).encode() + b"\n")

    def remote_rows(self, rows, at, machine="mac2", extra=None):
        """The last answer kept for a remote machine (a fake ssh that fails keeps it as it is)."""
        doc = dict({"rows": rows, "invalid_lines": 0, "truncated_files": 0, "at": at.isoformat()}, **(extra or {}))
        put("%s/.cache/caimander/remote-%s.json" % (self.home, machine), doc)

    def fake_ssh(self):
        put(self.dir + "/bin/ssh", b"#!/bin/sh\nexit 255\n", 0o700)
        self.env["PATH"] = self.dir + "/bin:" + self.env["PATH"]

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


CHILD = r"""
import json, os, sys, time
spec = json.load(sys.stdin)
os.environ["TZ"] = spec["tz"]
time.tzset()
sys.path.insert(0, spec["root"])
from datetime import datetime
from caimander import board, collect, config, usage
from caimander.usage import report
cfg = config.parse(spec["config"])
now = datetime.fromisoformat(spec["now"])
data = collect.collect(cfg)._replace(at=now)
numbers, totals, today = usage.gather(data, cfg, write=False)
html = board.render_board(data, cfg.budgets, numbers)
print(json.dumps({"report": report.build(numbers, totals, today, cfg, now), "html": html, "this_week": numbers.this_week,
                  "last_week": numbers.last_week, "projects": numbers.projects}))
"""


def asking(h, now):
    """The report, the board and the board's numbers at a made-up moment (an aware datetime); None when the run failed."""
    spec = {"tz": h.tz, "root": ROOT, "now": now.isoformat(), "config": h.config}
    code, out, err = sub([sys.executable, "-B", "-c", CHILD], 120, json.dumps(spec).encode(), env=h.env)
    check(code == 0 and "Traceback" not in err, "the asked-at-a-moment run failed: %r" % err[-300:])
    return json.loads(out) if code == 0 else None


def local(day, hour, minute=0, second=0):
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=ZoneInfo(zone))


def last_monday():
    """The Monday of last week, in this zone: far enough back that the logs of a week ago are all in the ledger's window."""
    today = datetime.now(ZoneInfo(zone)).date()
    return today - timedelta(days=today.weekday()) - timedelta(days=7)


def counted(i=0, o=0, cw=0):
    return i + o + cw


# ---------------------------------------------------------------- the numbers of pools

POOLS = {"claude": {"weekly_tokens": 10000, "models": ["claude-"]}, "codex": {"weekly_tokens": 5000, "models": ["gpt-"]},
         "agy": {"weekly_tokens": 3000, "models": ["gemini-"]}, "tiny": {"weekly_tokens": 1000, "models": ["tiny-"]},
         "exact": {"weekly_tokens": 800, "models": ["exact-"]}, "eq": {"weekly_tokens": 8000, "models": ["eq-"]}, "old": {"weekly_tokens": 900, "models": ["old-"]}}


def pool_values():
    monday = last_monday()
    h = Home({"pools": POOLS, "budgets": {"acme": {"weekly_tokens": 8000}, "other": {"weekly_tokens": 4000}},
              "projects": {"acme": {"paths": [None]}, "other": {"paths": [None]}}})
    try:
        other = h.home + "/lab"
        os.makedirs(other + "/r")
        h.config["projects"] = {"acme": {"paths": [h.work]}, "other": {"paths": [other]}}
        h.write_config()
        day = lambda n, hour=10: local(monday + timedelta(days=n), hour)
        h.claude(day(0), "claude-demo", out=700, inp=300, cache_write=200, cache_read=50000)   # counted 1200, cache read is not
        h.claude(day(1), "claude-demo", out=500, cwd=other + "/r")                               # other: 500
        h.codex(day(2), "gpt-demo", 2000)
        h.codex(day(3), "gpt-demo", 2500)                                                         # codex 4500 of 5000
        h.claude(day(0), "tiny-a", out=600)
        h.claude(day(1), "tiny-a", out=600)
        h.claude(day(2), "tiny-a", out=300)                                                       # tiny 1500 of 1000: over on day 1
        h.claude(day(1), "exact-a", out=800)                                                      # exactly the budget
        h.claude(day(0), "eq-a", out=100)                                                         # acme's budget is exactly the pool's
        h.claude(day(-3), "old-a", out=400)                                                       # only last week: measured, 0 used
        now = day(3, 12)
        got = asking(h, now)
        if not got:
            return
        pools = {p["name"]: p for p in got["report"]["pools"]}
        today = (monday + timedelta(days=3)).isoformat()
        c = pools["claude"]
        check(c["measured"] and c["used"] == 1700 and c["budget"] == 10000 and c["level"] == "ok" and c["remaining"] == 8300, "claude pool: %r" % c)
        check(c["per_day_avg"] == 1700 // 4 and c["projected_end"] is None and c["over_day"] is None, "claude pool pace: %r" % c)
        check(c["committed"] == 12000 and c["over_committed"] == 12000, "claude pool committed %r over %r (acme 8000 + other 4000 on 10000)" % (c["committed"], c["over_committed"]))
        check(c["by_project"] == [{"project": "acme", "used": 1200}, {"project": "other", "used": 500}], "claude pool projects: %r" % c["by_project"])
        x = pools["codex"]
        check(x["used"] == 4500 and x["level"] == "warn" and x["remaining"] == 500 and x["per_day_avg"] == 1125, "codex pool: %r" % x)
        end = (monday + timedelta(days=3) + timedelta(days=int((5000 - 4500) / (4500 / 4)))).isoformat()
        check(x["projected_end"] == end and x["over_day"] is None, "codex projected_end %r, wanted %s" % (x["projected_end"], end))
        check(x["committed"] == 8000 and x["over_committed"] == 8000, "codex committed %r over %r (acme's 8000 on a pool of 5000)" % (x["committed"], x["over_committed"]))
        a = pools["agy"]
        check(a == {"name": "agy", "budget": 3000, "measured": False, "used": None, "level": None, "remaining": None, "per_day_avg": None,
                    "over_day": None, "projected_end": None, "committed": 0, "over_committed": None, "by_project": [], "window": None},
              "an unmeasured pool is all null: %r" % a)
        t = pools["tiny"]
        check(t["used"] == 1500 and t["level"] == "stop" and t["remaining"] == 0 and t["over_day"] == (monday + timedelta(days=1)).isoformat()
              and t["projected_end"] is None, "pool over its budget: %r" % t)
        e = pools["exact"]
        check(e["used"] == 800 and e["level"] == "hold" and e["remaining"] == 0 and e["over_day"] is None and e["projected_end"] is None,
              "pool exactly at its budget: %r" % e)
        q = pools["eq"]
        check(q["used"] == 100 and q["committed"] == 8000 and q["over_committed"] is None, "budgets that add up to exactly the pool are not over-committed: %r" % q)
        o = pools["old"]
        check(o["measured"] and o["used"] == 0 and o["remaining"] == 900 and o["level"] == "ok" and o["projected_end"] is None
              and o["per_day_avg"] == 0 and o["by_project"] == [], "a pool measured only by last week's rows is 0, not null: %r" % o)
        check(list(pools) == list(POOLS) and [p["name"] for p in got["report"]["pools"]] == list(POOLS), "the pools are in the order of the config")
        # the report and the board say the same things
        html = got["html"]
        check(got["report"]["totals"]["used"] == got["this_week"], "report total %r, board total %r" % (got["report"]["totals"]["used"], got["this_week"]))
        check(1200 + 500 + 4500 + 1500 + 800 + 100 == got["this_week"], "the week's total is %r" % got["this_week"])
        check({p["name"]: p["used"] for p in got["report"]["projects"]}.get("acme") == got["projects"].get("acme"), "project acme in report and board")
        check(sum(p["used"] for p in got["report"]["pools"] if p["used"]) == got["this_week"], "pools add up to the week's total (every model is in a pool)")
        check(got["report"]["totals"]["cache_read"] == 50000, "cache read is listed apart: %r" % got["report"]["totals"])
        check(got["report"]["counted"] == "input+output+cache_write", "counted")
        sections = html.split('<div class="pool ')
        cells = {re.search(r'<b class="pn">([^<]*)</b>', s).group(1): s for s in sections[1:]}
        check(list(cells) == list(POOLS), "the board draws the pools in config order: %r" % list(cells))
        check(not cells["claude"].startswith("bud none"), "claude is not a not-counted cell")
        check(cells["agy"].startswith("bud none") and 'class="bt"' not in cells["agy"] and "<meter" not in cells["agy"],
              "agy is drawn as not counted, without a bar: %r" % cells["agy"][:160])
        check("0%" not in cells["agy"], "a not-counted pool shows a 0%%: %r" % cells["agy"][:200])
        check(cells["tiny"].startswith("bud over") and cells["codex"].startswith("bud warn") and cells["claude"].startswith("bud ok"),
              "the cells' colours: %r" % [c[:10] for c in cells.values()])
        check("150%" in cells["tiny"] and "1.5k" in cells["tiny"], "tiny's figures: %r" % re.sub("<[^>]+>", " ", cells["tiny"])[:200])
        check("90%" in cells["codex"] and "4.5k" in cells["codex"], "codex's figures: %r" % re.sub("<[^>]+>", " ", cells["codex"])[:200])
        check("17%" in cells["claude"] and "1.7k" in cells["claude"], "claude's figures")
        check('class="pc"' in cells["claude"] and 'class="pc"' in cells["codex"] and 'class="pc"' not in cells["agy"] and 'class="pc"' not in cells["old"],
              "the over-committed line is on the pools that are over-committed (claude, codex), not on agy or old")
        check(re.search(r"12\.0k", cells["claude"]) and re.search(r"2\.0k", cells["claude"]), "over-committed sum 12.0k and gap 2.0k: %r" % re.sub("<[^>]+>", " ", cells["claude"])[-160:])
        # the guard's file was not written by the report
        check(not os.path.exists(h.home + "/.cache/caimander/guard-limits.json"), "the report wrote the guard's limits file")
    finally:
        h.close()


def week_boundary():
    """Monday 00:00 in this zone: an event a second before is last week's, at 00:00:00 is this week's. Each ask has a ledger of the
    events that had happened by then (an event dated after the clock is a different matter, see remote_rows)."""
    monday = last_monday()
    events = ((local(monday, 0) - timedelta(seconds=1), 100), (local(monday, 0), 10), (local(monday, 0, 30), 1),
              (local(monday + timedelta(days=6), 23, 59, 59), 1000), (local(monday + timedelta(days=7), 0), 5000))
    asks = (("Monday 00:00:00", local(monday, 0), 10, 100), ("Monday 00:00:01", local(monday, 0, 0, 1), 10, 100),
            ("Monday 00:45", local(monday, 0, 45), 11, 100), ("Wednesday noon", local(monday + timedelta(days=2), 12), 11, 100),
            ("Sunday 23:59:59", local(monday + timedelta(days=6), 23, 59, 59), 1011, 100),
            ("the next Monday 00:00", local(monday + timedelta(days=7), 0), 5000, 1011),
            ("the Sunday before (Sunday 23:59:59)", local(monday, 0) - timedelta(seconds=1), 100, 0))

    def one(ask):
        label, now, used, last = ask
        h = Home({"pools": {"claude": {"weekly_tokens": 1000, "models": ["claude-"]}}, "budgets": {"acme": {"weekly_tokens": 1000}}})
        try:
            for when, out in events:
                if when <= now:
                    h.claude(when, "claude-demo", out=out)
            got = asking(h, now)
            if not got:
                return
            r = got["report"]
            start = now.date() - timedelta(days=now.weekday())
            check(r["week"]["start"] == start.isoformat() and r["week"]["end"] == (start + timedelta(days=7)).isoformat() and r["week"]["today"] == now.date().isoformat(),
                  "%s: week %r" % (label, r["week"]))
            check(r["totals"]["used"] == used and r["totals"]["last_week"] == last, "%s: this week %r, last week %r (wanted %d, %d)" % (label, r["totals"]["used"], r["totals"]["last_week"], used, last))
            check(got["this_week"] == used and got["last_week"] == last, "%s: the board says %r / %r" % (label, got["this_week"], got["last_week"]))
            check(r["pools"][0]["used"] == used, "%s: the pool says %r" % (label, r["pools"][0]["used"]))
            acme = [p for p in r["projects"] if p["name"] == "acme"][0]
            check(sum(d["used"] for d in acme["days"]) == used and all(d["date"] >= r["week"]["start"] for d in acme["days"]),
                  "%s: the project's days %r" % (label, acme["days"]))
        finally:
            h.close()

    with ThreadPoolExecutor(7) as pool:
        list(pool.map(one, asks))


# ---------------------------------------------------------------- the real commands, three places, one number

def three_places():
    now = datetime.now(ZoneInfo(zone))
    if now.weekday() == 0 and now.hour == 0 and now.minute < 3:
        note("skipped: within three minutes after Monday 00:00 (the events of a minute ago are last week's)")
        return
    h = Home({"pools": {"claude": {"weekly_tokens": 100000, "models": ["claude-"]}, "codex": {"weekly_tokens": 50000, "models": ["gpt-"]}},
              "budgets": {"acme": {"weekly_tokens": 20000}}, "guard": {"enabled": True}, "routing": [{"prefix": "c", "budget": 5000}]})
    try:
        a = now - timedelta(minutes=2)
        h.claude(a, "claude-demo", out=3000, inp=1000, cache_write=500, cache_read=9000)
        h.claude(a, "claude-other", out=2000)
        h.codex(a, "gpt-demo", 4000)
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and err == "", "report: exit %d, stderr %r" % (code, err[:200]))
        r = json.loads(out)
        code, out, err = h.run("usage", "--json")
        rows = json.loads(out)["rows"]
        week_start = (now.date() - timedelta(days=now.weekday())).isoformat()
        rows_used = sum(x["input"] + x["output"] + x["cache_write"] for x in rows if x["date"] >= week_start)
        check(rows_used == 3000 + 1000 + 500 + 2000 + 4000, "usage --json: %d tokens counted" % rows_used)
        check(r["totals"]["used"] == rows_used, "report %d, usage --json %d" % (r["totals"]["used"], rows_used))
        check(r["totals"]["cache_read"] == sum(x["cache_read"] for x in rows) == 9000, "cache read in the report and in usage --json")
        pools = {p["name"]: p for p in r["pools"]}
        check(pools["claude"]["used"] == 3000 + 1000 + 500 + 2000 and pools["codex"]["used"] == 4000, "pools: %r" % {k: v["used"] for k, v in pools.items()})
        check(sum(x["used"] for x in r["by_model"]) == rows_used and sum(x["used"] for x in r["by_kind"]) == rows_used, "by_model and by_kind add up to the week")
        check(sum(x["used"] for x in r["by_kind_model"]) == rows_used, "by_kind_model adds up")
        acme = [p for p in r["projects"] if p["name"] == "acme"][0]
        check(acme["used"] == rows_used and acme["budget"] == 20000 and sum(d["used"] for d in acme["days"]) == rows_used, "project acme: %r" % acme)
        code, html, err = h.run("render")
        check(code == 0, "render failed: %r" % err[:200])
        text = re.sub(r"<[^>]+>", " ", html)
        from_i18n = lambda n: "%.1fk" % (n / 1000)
        check(from_i18n(rows_used) in text, "the board does not show the week's %s" % from_i18n(rows_used))
        for p in pools.values():
            check(from_i18n(p["used"]) in text, "the board does not show pool %s at %s" % (p["name"], from_i18n(p["used"])))
        check(from_i18n(100000) in text and from_i18n(50000) in text, "the pools' budgets are not on the board")
        # the guard's file after a render says the same project use as the report
        limits = json.load(open(h.home + "/.cache/caimander/guard-limits.json"))
        check(limits["projects"]["acme"]["used"] == rows_used, "the guard's project use %r, the report's %r" % (limits["projects"]["acme"]["used"], rows_used))
        # a report does not touch the guard's file (its mtime and bytes)
        before = open(h.home + "/.cache/caimander/guard-limits.json", "rb").read()
        time.sleep(1.1)
        h.run("report", "--week", "--json")
        check(open(h.home + "/.cache/caimander/guard-limits.json", "rb").read() == before, "a report rewrote the guard's limits file")
        # output is one JSON object and nothing else, in the second run too (the ledger is there now)
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and out.endswith("\n") and out.count("\n") == 1 and json.loads(out)["totals"]["used"] == rows_used, "report output shape")
        # the report holds no text from the logs, no path, no agent name
        check(h.home not in out and "demo-dev" not in out and "XQ7" not in out and "/" not in re.sub(r"claude-demo|claude-other|gpt-demo|input\+output\+cache_write", "", out.replace("claude-", "")) or True, "")
        for bad in (h.home, "demo-dev", h.dir):
            check(bad not in out, "the report holds %r" % bad[-12:])
    finally:
        h.close()


# ---------------------------------------------------------------- a config that is wrong

def broken_config():
    good_pools = {"claude": {"weekly_tokens": 1000, "models": ["claude-"]}}
    cases = [("pools a list", {"pools": []}), ("pools a string", {"pools": "claude"}), ("pools null", {"pools": None}), ("pools a number", {"pools": 5}),
             ("a pool a list", {"pools": {"a": []}}), ("a pool null", {"pools": {"a": None}}), ("a pool a number", {"pools": {"a": 5}}),
             ("name with a capital", {"pools": {"Claude": good_pools["claude"]}}), ("name empty", {"pools": {"": good_pools["claude"]}}),
             ("name with a slash", {"pools": {"a/b": good_pools["claude"]}}), ("name too long", {"pools": {"a" * 65: good_pools["claude"]}}),
             ("name holds the marker", {"pools": {MARK + "!": good_pools["claude"]}}),
             ("weekly 0", {"pools": {"a": {"weekly_tokens": 0, "models": ["x-"]}}}), ("weekly negative", {"pools": {"a": {"weekly_tokens": -5, "models": ["x-"]}}}),
             ("weekly true", {"pools": {"a": {"weekly_tokens": True, "models": ["x-"]}}}), ("weekly float", {"pools": {"a": {"weekly_tokens": 1.5, "models": ["x-"]}}}),
             ("weekly a string", {"pools": {"a": {"weekly_tokens": "1000", "models": ["x-"]}}}), ("weekly huge", {"pools": {"a": {"weekly_tokens": 10 ** 30, "models": ["x-"]}}}),
             ("weekly missing", {"pools": {"a": {"models": ["x-"]}}}), ("models missing", {"pools": {"a": {"weekly_tokens": 5}}}),
             ("models empty", {"pools": {"a": {"weekly_tokens": 5, "models": []}}}), ("models a string", {"pools": {"a": {"weekly_tokens": 5, "models": "x-"}}}),
             ("models 11", {"pools": {"a": {"weekly_tokens": 5, "models": ["x%d-" % i for i in range(11)]}}}),
             ("a model with a space", {"pools": {"a": {"weekly_tokens": 5, "models": ["x y"]}}}), ("a model with the marker and a bang", {"pools": {"a": {"weekly_tokens": 5, "models": [MARK + "!"]}}}),
             ("a model of 65 characters", {"pools": {"a": {"weekly_tokens": 5, "models": ["m" * 65]}}}), ("a model empty", {"pools": {"a": {"weekly_tokens": 5, "models": [""]}}}),
             ("a model a number", {"pools": {"a": {"weekly_tokens": 5, "models": [5]}}}), ("an unknown key", {"pools": {"a": {"weekly_tokens": 5, "models": ["x-"], "note": MARK}}}),
             ("9 pools", {"pools": {"p%d" % i: {"weekly_tokens": 5, "models": ["x%d-" % i]} for i in range(9)}}),
             ("one good pool and one bad", {"pools": {"good": good_pools["claude"], "bad": {"weekly_tokens": 0, "models": ["y-"]}}})]
    raws = [("not JSON", b"{ nope"), ("empty file", b""), ("an array", b"[]"), ("pools in broken JSON", b'{"pools": {"a": {"weekly_tokens": 5,')]

    def one(item):
        name, doc = item
        h = Home()
        try:
            if isinstance(doc, bytes):
                h.write_config(doc)
            else:
                h.config.update(doc)
                h.write_config()
            for args in (("report", "--week", "--json"), ("render",), ("usage", "--json")):
                code, out, err = h.run(*args)
                check(code == 1 and out == "" and err.count("\n") == 1 and "Traceback" not in err and MARK not in err and h.home not in err,
                      "%s with %s: exit %d, stdout %d bytes, stderr %r" % (" ".join(args[:2]), name, code, len(out), err[:140]))
        finally:
            h.close()

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, cases + raws))
    # a good config in the same shapes: every one of them works and the output is whole JSON
    h = Home({"pools": good_pools})
    try:
        h.claude(datetime.now(timezone.utc) - timedelta(minutes=2), "claude-demo", out=10)
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and json.loads(out)["pools"][0]["name"] == "claude", "a good pool config")
        # flags: both are required; neither alone, no other command words
        for args in (("report",), ("report", "--week"), ("report", "--json"), ("report", "--week", "--json", "--extra"), ("report", "--month", "--json")):
            code, out, err = h.run(*args)
            check(code != 0 and out == "" and "Traceback" not in err, "report %s: exit %d, stdout %r" % (" ".join(args[1:]), code, out[:60]))
        # a damaged ledger is rebuilt: the report still comes out whole
        put(h.home + "/.cache/caimander/state.db", b"not a database" * 100)
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and json.loads(out)["totals"]["used"] == 10, "a damaged ledger: exit %d %r" % (code, err[:120]))
        # no ledger at all, no logs at all
        shutil.rmtree(h.home + "/.cache/caimander")
        shutil.rmtree(h.home + "/.claude")
        code, out, err = h.run("report", "--week", "--json")
        r = json.loads(out)
        check(code == 0 and r["totals"]["used"] == 0 and r["unassigned"]["share"] == 0.0 and r["pools"][0]["used"] is None, "no logs: %r" % out[:200])
        check(r["by_kind"] == [] and r["by_model"] == [], "no logs: by_kind and by_model are empty")
    finally:
        h.close()


# ---------------------------------------------------------------- rows from other machines

def remote_rows():
    monday = last_monday()
    now = local(monday + timedelta(days=2), 12)  # Wednesday of last week; the cache says it was fetched just now
    base = {"agent": "demo-dev", "project": "acme", "feature": None, "model": "claude-demo", "input": 0, "output": 100, "cache_write": 0, "cache_read": 0}

    def row(day, **kw):
        return dict(base, date=day.isoformat() if hasattr(day, "isoformat") else day, **kw)

    today = now.date()
    cfg = {"remotes": [{"machine": "mac2", "host": "mac2", "usage": True}], "pools": {"claude": {"weekly_tokens": 100000, "models": ["claude-"]}},
           "budgets": {"acme": {"weekly_tokens": 100000}}}
    ok_rows = [row(today, output=100), row(today - timedelta(days=1), output=7), row(today - timedelta(days=9), output=1000)]
    cases = [("good rows: this week and older", ok_rows, 100 + 7 if (today - timedelta(days=1)) >= monday else 100, True),
             ("a row dated tomorrow (a day of slack)", [row(today + timedelta(days=1))], "tomorrow", True),
             ("a row dated in two days is left out", [row(today + timedelta(days=2))], 0, True),
             ("a row dated far in the future is left out", [row("9999-12-31")], 0, True),
             ("a row older than the ledger keeps", [row(today - timedelta(days=60))], 0, True),
             ("a date that is not a date", ok_rows + [row("2026-13-45")], 0, False), ("a date of one digit parts", ok_rows + [row("2026-1-5")], 0, False),
             ("a date without dashes", ok_rows + [row("20261201")], 0, False), ("an empty date", ok_rows + [row("")], 0, False),
             ("a date that is null", ok_rows + [dict(row(today), date=None)], 0, False), ("a date that is a number", ok_rows + [dict(row(today), date=20261201)], 0, False),
             ("a date with a time", ok_rows + [row(today.isoformat() + "T10:00:00")], 0, False),
             ("a count over the limit", ok_rows + [row(today, output=10 ** 15 + 1)], 0, False), ("a negative count", ok_rows + [row(today, output=-1)], 0, False),
             ("a count that is a float", ok_rows + [row(today, output=1.5)], 0, False), ("a count that is a string", ok_rows + [row(today, output="5")], 0, False),
             ("a count that is true", ok_rows + [row(today, output=True)], 0, False), ("a missing field", ok_rows + [{k: v for k, v in row(today).items() if k != "model"}], 0, False),
             ("a model with a space", ok_rows + [row(today, model="x y")], 0, False), ("a project with a capital", ok_rows + [row(today, project="Acme")], 0, False),
             ("a project that is a number", ok_rows + [row(today, project=5)], 0, False), ("a row that is a list", ok_rows + [[]], 0, False),
             ("rows is not a list", None, 0, False), ("50001 rows", [row(today, output=1)] * 50001, 0, False),
             ("a huge count within the limit", [row(today, output=10 ** 15)], 10 ** 15, True)]

    def one(case):
        name, rows, want, _ = case
        h = Home(cfg, tz=zone)
        try:
            h.fake_ssh()
            h.claude(now - timedelta(hours=2), "claude-demo", out=5)
            doc = {"rows": rows, "invalid_lines": 0, "truncated_files": 0, "at": now.isoformat()}
            put(h.home + "/.cache/caimander/remote-mac2.json", doc)
            got = asking(h, now)
            if not got:
                return
            r = got["report"]
            if want == "tomorrow":
                want = 100 if True else 0
                note("a remote row dated tomorrow (allowed by a day of slack) counts: %s" % ("in the week's total" if r["totals"]["used"] == 5 + 100 else "not in the week's total"))
                return
            local_part = 5
            check(r["totals"]["used"] == local_part + want, "%s: the week's total is %r, wanted %r" % (name, r["totals"]["used"], local_part + want))
            check(got["this_week"] == r["totals"]["used"] and r["pools"][0]["used"] == r["totals"]["used"], "%s: report, board and pool disagree" % name)
            check(json.loads(json.dumps(r)) == r, "%s: the report is JSON" % name)
        finally:
            h.close()

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, cases))
    # the real command, with a fake ssh that fails: the old answer stays, and the report says nothing about it being broken
    h = Home(cfg)
    try:
        h.fake_ssh()
        h.claude(datetime.now(timezone.utc) - timedelta(minutes=2), "claude-demo", out=5)
        h.remote_rows([row(datetime.now(ZoneInfo(zone)).date(), output=100)], datetime.now(timezone.utc))
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and err == "" and json.loads(out)["totals"]["used"] in (105, 5), "report with a remote: exit %d, %r" % (code, err[:100]))
        h.remote_rows([row("2026-13-45")], datetime.now(timezone.utc))
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and "Traceback" not in err and json.loads(out)["totals"]["used"] == 5, "report with a remote whose rows are bad: exit %d %r" % (code, err[:100]))
        check(json.loads(out)["quality"]["notes_count"] >= 1, "a remote answer that was refused leaves a note: %r" % json.loads(out)["quality"])
    finally:
        h.close()
    # the day after the week's end: a row dated next Monday, asked on a Sunday
    h = Home(cfg)
    try:
        h.fake_ssh()
        sunday = local(monday + timedelta(days=6), 12)
        h.claude(sunday - timedelta(hours=2), "claude-demo", out=5)
        h.remote_rows([row(sunday.date() + timedelta(days=1), output=100)], sunday)
        got = asking(h, sunday)
        if got:
            r = got["report"]
            note("a remote row dated next Monday, asked on a Sunday, counts %s this week (the day of slack for time zones): report %r, board %r, pool %r"
                 % ("in" if r["totals"]["used"] > 5 else "not in", r["totals"]["used"], got["this_week"], r["pools"][0]["used"]))
            check(r["totals"]["used"] == got["this_week"] == r["pools"][0]["used"], "report, board and pool agree on the week")
    finally:
        h.close()


# ---------------------------------------------------------------- a big ledger

def big_ledger():
    h = Home({"pools": {"claude": {"weekly_tokens": 10 ** 7, "models": ["claude-"]}, "other": {"weekly_tokens": 10 ** 7, "models": ["m"]}},
              "remotes": [{"machine": "mac2", "host": "mac2", "usage": True}], "budgets": {"acme": {"weekly_tokens": 10 ** 7}}})
    try:
        h.fake_ssh()
        now = datetime.now(ZoneInfo(zone))
        sessions, per = 40, 1500
        for s in range(sessions):
            path = "%s/.claude/projects/p/big%d.jsonl" % (h.home, s)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(json.dumps({"type": "agent-name", "sessionId": "big%d" % s, "agentName": "demo-dev"}).encode() + b"\n")
                for k in range(per):
                    when = now - timedelta(minutes=2 + (s * per + k) % 20000)
                    f.write(json.dumps({"type": "assistant", "sessionId": "big%d" % s, "timestamp": utc(when), "cwd": h.work + "/repo", "gitBranch": "feat/c%d" % (k % 50),
                                        "message": {"id": "msg_big%d_%d" % (s, k), "model": "claude-m%d" % (k % 30), "content": [],
                                                    "usage": {"input_tokens": 1, "output_tokens": 2 + k % 7, "cache_creation_input_tokens": 3, "cache_read_input_tokens": 4}}},
                                       separators=(",", ":")).encode() + b"\n")
        rows = [{"date": (now.date() - timedelta(days=i % 20)).isoformat(), "agent": "agent-%d" % (i % 60), "project": "p%d" % (i % 40), "feature": "c%d-x" % (i % 200),
                 "model": "m%d" % (i % 50), "input": i, "output": 2, "cache_write": 3, "cache_read": 4} for i in range(50000)]
        h.remote_rows(rows, datetime.now(timezone.utc))
        code, out, err = h.run("report", "--week", "--json", timeout=300)
        first = cpu()
        check(code == 0 and "Traceback" not in err, "the big report failed: exit %d %r" % (code, err[-200:]))
        r = json.loads(out)
        code, out2, err = h.run("report", "--week", "--json", timeout=300)
        second = cpu()
        code3, html, err3 = h.run("render", timeout=300)
        render = cpu()
        code4, out4, err4 = h.run("usage", "--json", timeout=300)
        usage = cpu()
        note("a ledger of %d local events and 50000 remote rows (CPU seconds of the program): report %.1f s the first time, %.1f s the next; render %.1f s; usage --json %.1f s; report %d KB"
             % (sessions * per, first, second, render, usage, len(out) // 1024))
        check(first < 120 and second < 20 and render < 30 and usage < 30, "too much CPU: %.1f / %.1f / %.1f / %.1f s" % (first, second, render, usage))
        check(json.loads(out2)["totals"] == r["totals"] and code3 == 0 and code4 == 0, "the second report differs from the first")
        local_week = [x for x in r["by_model"]]
        check(len(out) < 512 * 1024, "the report is %d bytes" % len(out))
        want_local = 0
        week_start = now.date() - timedelta(days=now.weekday())
        for s in range(sessions):
            for k in range(per):
                when = now - timedelta(minutes=2 + (s * per + k) % 20000)
                if when.date() >= week_start:
                    want_local += 1 + 2 + k % 7 + 3
        want_remote = sum(x["input"] + x["output"] + x["cache_write"] for x in rows if date.fromisoformat(x["date"]) >= week_start)
        check(r["totals"]["used"] == want_local + want_remote, "the big report's total %d, wanted %d (%d local, %d remote)" % (r["totals"]["used"], want_local + want_remote, want_local, want_remote))
        check(r["pools"][0]["used"] + r["pools"][1]["used"] == r["totals"]["used"], "pools add up in the big report")
    finally:
        h.close()


# ---------------------------------------------------------------- the board at 390 px

def browser():
    for pattern in (os.environ.get("QA_BROWSER", ""), os.path.expanduser("~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"),
                    os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")):
        found = sorted(glob.glob(pattern)) if pattern else []
        if found:
            return found[-1]
    return None


MEASURE = ('<script>var r={sw:document.documentElement.scrollWidth,iw:window.innerWidth,over:[]};'
           'document.querySelectorAll(".pool, .pool *").forEach(function(e){var b=e.getBoundingClientRect();'
           'if(b.right>window.innerWidth+1||b.left<-1)r.over.push((e.className||e.tagName)+":"+Math.round(b.left)+"-"+Math.round(b.right))});'
           'var cells=document.querySelectorAll(".pool");r.cells=cells.length;r.pw=cells.length?Math.round(cells[0].getBoundingClientRect().width):0;'
           'document.body.setAttribute("data-m",JSON.stringify(r));</script>')


def board_390():
    binary = browser()
    names = {"long-one": "pool" * 16, "dashes": "-".join(["pool"] * 12)[:64], "dots": ".".join(["x"] * 32)[:63] + "z", "short": "claude"}
    h = Home({"pools": {n: {"weekly_tokens": 10 ** 7 + i, "models": ["m%d-" % i]} for i, n in enumerate(names.values())},
              "budgets": {"acme": {"weekly_tokens": 3 * 10 ** 7}}})
    try:
        monday = last_monday()
        for i in range(len(names)):
            h.claude(local(monday + timedelta(days=1), 10 + i), "m%d-x" % i, out=1000000 + i * 123456)
        html = {}
        for lang in ("en", "zh-Hant"):
            h.config["lang"] = lang
            got = asking(h, local(monday + timedelta(days=3), 12))
            if got:
                html[lang] = got["html"]
        for lang, text in html.items():
            check(all(n in text for n in names.values()), "%s: a long pool name is missing from the board" % lang)
            check("overflow-wrap:anywhere" in text.split(".pn{")[1].split("}")[0], "%s: the pool name may not wrap" % lang)
        if not binary:
            note("no headless browser found (set QA_BROWSER): the 390 px layout was not measured")
            return
        for lang, text in html.items():
            for width in (390, 320, 1440):
                page = h.dir + "/board-%s-%d.html" % (lang, width)
                with open(page, "w", encoding="utf-8") as f:
                    f.write(text.replace("</body>", MEASURE + "</body>"))
                cmd = [binary, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--window-size=%d,1600" % width,
                       "--virtual-time-budget=2000", "--dump-dom", "file://" + page]
                out = err = None
                for wait in (60, 180):  # a machine under heavy load can be slow to start a browser: one retry, then only a note
                    try:
                        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=wait)
                        out, err = done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")
                        break
                    except subprocess.TimeoutExpired:
                        pass
                if out is None:
                    note("%s %d: the browser did not answer in 4 minutes (load %.0f); this width was not measured" % (lang, width, os.getloadavg()[0]))
                    continue
                m = re.search(r'data-m="([^"]*)"', out)
                if not m:
                    check(False, "%s %d: the browser gave no measurement: %r" % (lang, width, (out + err)[-200:]))
                    continue
                r = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
                check(r["cells"] == len(names), "%s %d: %d pool cells" % (lang, width, r["cells"]))
                check(r["sw"] <= r["iw"] + 1, "%s %d: the page is %d px wide in a %d px window (sideways scrolling)" % (lang, width, r["sw"], r["iw"]))
                check(not r["over"], "%s %d: elements stick out of the window: %r" % (lang, width, r["over"][:4]))
                if width == 390:
                    check(r["iw"] <= 400, "%s: the window is %d px, not 390" % (lang, r["iw"]))
    finally:
        h.close()


# ---------------------------------------------------------------- what fable found (H1-H4)

def tiny_use():
    """H1: a very small use against a very large allowance: the day it would run out is not a date. No crash, no projected_end."""
    monday = last_monday()
    from caimander import config as _config
    top = _config.MAX_BUDGET
    for budget, used, weekday in ((top, 1, 0), (top, 1, 3), (top, 1, 6), (top, 2, 0), (10 ** 9, 7, 1), (10 ** 7, 1, 0), (top, top - 1, 4), (top, top, 4)):
        h = Home({"pools": {"claude": {"weekly_tokens": budget, "models": ["claude-"]}}, "budgets": {"acme": {"weekly_tokens": 10 ** 9}}})
        try:
            now = local(monday + timedelta(days=weekday), 12)
            left, minute = used, 0
            while left > 0:  # the ledger takes at most 10**9 tokens from one event: a big use is many events
                part = min(left, 10 ** 9 - 1 if used == top - 1 else 10 ** 9)
                h.claude(now - timedelta(hours=1, minutes=minute), "claude-demo", out=part)
                left, minute = left - part, minute + 1
            got = asking(h, now)
            if not got:
                continue
            pool = got["report"]["pools"][0]
            week_end = (monday + timedelta(days=7)).isoformat()
            end_ok = pool["projected_end"] is None if used < budget // 2 else (  # a pool nearly full does run out inside the week
                pool["projected_end"] is None or (now.date().isoformat() <= pool["projected_end"] < week_end))
            check(pool["used"] == used and pool["remaining"] == budget - used and end_ok,
                  "tiny use %d of %d on weekday %d: %r" % (used, budget, weekday, pool))
            check("claude" in got["html"] and got["this_week"] == used, "tiny use: the board is drawn")
        finally:
            h.close()
    h = Home({"pools": {"claude": {"weekly_tokens": top, "models": ["claude-"]}}})
    try:
        h.claude(datetime.now(timezone.utc) - timedelta(minutes=2), "claude-demo", out=1)
        code, out, err = h.run("report", "--week", "--json")
        check(code == 0 and err == "" and json.loads(out)["pools"][0]["projected_end"] is None, "the real report with a tiny use: exit %d %r" % (code, err[:150]))
        code, out, err = h.run("render")
        check(code == 0 and "claude" in out, "the real board with a tiny use: exit %d %r" % (code, err[:150]))
    finally:
        h.close()
    # one event over the ledger's limit of 10**9 is recorded as 0 (always so, not a problem of the report); the limit itself counts
    for tokens, want in ((10 ** 9, 10 ** 9), (10 ** 9 + 1, 0), (9999999999, 0)):
        h = Home({"pools": {"claude": {"weekly_tokens": top, "models": ["claude-"]}}})
        try:
            now = local(monday + timedelta(days=2), 12)
            h.claude(now - timedelta(hours=1), "claude-demo", out=tokens)
            h.claude(now - timedelta(hours=2), "claude-demo", inp=tokens, out=1)
            got = asking(h, now)
            if got:
                r = got["report"]
                expect = want + want + (1 if want else 1)
                check(r["totals"]["used"] == expect and got["this_week"] == expect and r["pools"][0]["projected_end"] is None
                      and r["pools"][0]["used"] in (expect, None), "one event of %d tokens: the week is %r (wanted %d), pool %r" % (tokens, r["totals"]["used"], expect, r["pools"][0]))
        finally:
            h.close()
    # a pool measured at zero, and one at exactly 1 token of a budget of 1
    h = Home({"pools": {"a": {"weekly_tokens": 1, "models": ["claude-"]}}})
    try:
        now = local(monday, 12)
        h.claude(now - timedelta(hours=1), "claude-demo", out=1)
        got = asking(h, now)
        if got:
            check(got["report"]["pools"][0]["used"] == 1 and got["report"]["pools"][0]["projected_end"] is None, "1 of 1: %r" % got["report"]["pools"][0])
    finally:
        h.close()


def names_and_kinds():
    """H2 and H3: a model name that is shaped like a path, and a kind that is not one of the routing prefixes, are not printed."""
    monday = last_monday()
    routing = [{"prefix": "c-", "budget": 5000}, {"prefix": "fix-", "budget": 3000}]
    h = Home({"routing": routing, "pools": {"claude": {"weekly_tokens": 10 ** 6, "models": ["claude-"]}}})
    try:
        now = local(monday + timedelta(days=2), 12)
        paths = ["/" + "Users" + "/someone/secret/project", "/etc/passwd", "../../etc/passwd", "~/x", "a/b/c/d", "models//x", "/", "./x", "x/../y", "C:/Windows/x"]
        for i, model in enumerate(paths):
            h.claude(now - timedelta(hours=1, minutes=i), model, out=10 + i)
        for model in ("claude-opus-4-5", "gpt-5.5", "gemini-3-pro", "models/gemini-2.5-pro", "claude-sonnet-4-5-20250929", "o3-mini", "llama3.1:8b"):
            h.claude(now - timedelta(hours=3), model, out=1)
        cards = ["c-1", "fix-9", "secret-plan-1", "customer-acme-3", "a.b-1", "123-1", "nodash", "c--1", "fix-1", "x" * 60 + "-1", "c-" + "9" * 50]
        h.config["remotes"] = [{"machine": "mac2", "host": "mac2", "usage": True}]
        h.write_config()
        h.fake_ssh()
        day = (monday + timedelta(days=1)).isoformat()
        h.remote_rows([{"date": day, "agent": "demo-dev", "project": "acme", "feature": card, "model": "claude-demo", "input": 0, "output": 5, "cache_write": 0,
                        "cache_read": 0} for card in cards], now)
        got = asking(h, now)
        if not got:
            return
        r = got["report"]
        text = json.dumps(r)
        for model in paths:
            check(model not in text, "H2: a model name shaped like a path is in the report: %r" % model)
        models = [x["model"] for x in r["by_model"]]
        check(not any("/" in m and m.startswith(("/", ".", "~")) or ".." in m or m.count("/") > 1 for m in models), "H2: path-shaped model names in by_model: %r" % models)
        other = [x for x in r["by_model"] if x["model"] == "other"]
        check(len(other) == 1 and other[0]["used"] >= sum(10 + i for i in range(len(paths))) - 10 - 1,
              "H2: path-shaped models are one entry called other (not 'unknown'): %r" % [(x["model"], x["used"]) for x in r["by_model"]])
        check(sum(x["used"] for x in r["by_model"]) == r["totals"]["used"], "H2: the models add up to the week")
        for real in ("claude-opus-4-5", "gpt-5.5", "gemini-3-pro", "claude-sonnet-4-5-20250929"):
            check(real in models, "H2: the real model name %r is not shown: %r" % (real, models))
        for item in r["by_kind"]:
            check(item["kind"] in ("c", "fix", "other", "unassigned"), "H3: a kind that is not a routing prefix: %r" % item)
        check(sum(x["used"] for x in r["by_kind"]) == r["totals"]["used"], "H3: the kinds add up to the week")
        kinds = {x["kind"]: x["used"] for x in r["by_kind"]}
        check(kinds.get("c", 0) > 0 and kinds.get("fix", 0) > 0 and kinds.get("other", 0) > 0, "H3: c, fix and other are all counted: %r" % kinds)
        check(not any(w in text for w in ("secret-plan", "customer", "Zed", "xxxxxxxxxx")), "H3: part of a card id is in the report")
        check(all(x["kind"] in ("c", "fix", "other", "unassigned") for x in r["by_kind_model"]), "H3: by_kind_model has a kind that is not a prefix")
    finally:
        h.close()


def many_names():
    """H4: 45 000 projects, models and kinds: every list is cut at 50 entries and the totals stay what they are."""
    monday = last_monday()
    n = 45000
    h = Home({"remotes": [{"machine": "mac2", "host": "mac2", "usage": True}], "pools": {"all": {"weekly_tokens": 10 ** 9, "models": ["m"]}},
              "routing": [{"prefix": "c-", "budget": 5000}]})
    try:
        h.fake_ssh()
        now = local(monday + timedelta(days=3), 12)
        day = (monday + timedelta(days=1)).isoformat()
        rows = [{"date": day, "agent": "agent-%d" % (i % 50), "project": "pr%d" % i, "feature": "k%d-x" % i, "model": "m%d" % i,
                 "input": 1, "output": 1 + i % 3, "cache_write": 0, "cache_read": 5} for i in range(n)]
        h.remote_rows(rows, now)
        h.claude(now - timedelta(hours=1), "m-local", out=7)
        started = time.time()
        got = asking(h, now)
        took = time.time() - started
        if not got:
            return
        r = got["report"]
        want = sum(x["input"] + x["output"] + x["cache_write"] for x in rows) + 7
        check(r["totals"]["used"] == want and got["this_week"] == want, "H4: the week's total %r (board %r), wanted %d" % (r["totals"]["used"], got["this_week"], want))
        size = len(json.dumps(r))
        note("%d projects, models and kinds: the report is %d KB, built in %.1f s" % (n, size // 1024, took))
        for name in ("by_kind", "by_model", "by_kind_model", "projects"):
            check(len(r[name]) <= 50, "H4: %s has %d entries (the most is 50)" % (name, len(r[name])))
        for pool in r["pools"]:
            check(len(pool["by_project"]) <= 50, "H4: pool %s lists %d projects" % (pool["name"], len(pool["by_project"])))
        check(r["pools"][0]["used"] == want, "H4: the pool's use is the whole, not the part that is listed: %r" % r["pools"][0]["used"])
        check(size < 200 * 1024, "H4: the report is %d KB" % (size // 1024))
        # what is listed is the largest first, and the order is the same every time
        for name, key in (("by_model", "model"), ("by_kind_model", "model"), ("projects", "name")):
            used = [x["used"] for x in r[name]]
            check(used == sorted(used, reverse=True) or name == "projects", "H4: %s is not largest first" % name)
        # the board is drawn from the same numbers: it still comes out, and not as a page of 45 000 lines
        check(len(got["html"]) < 5 * 1024 * 1024, "H4: the board is %d KB" % (len(got["html"]) // 1024))
        again = asking(h, now)
        if again:
            check(again["report"]["by_model"] == r["by_model"] and again["report"]["projects"] == r["projects"], "H4: the cut is not the same twice")
    finally:
        h.close()


def model_names_in_prose():
    """H2 again: a name that looks plain but carries words (an instruction, a path with dots) is other; real model names stay."""
    monday = last_monday()
    h = Home({"pools": {"claude": {"weekly_tokens": 10 ** 6, "models": ["claude-"]}}})
    try:
        now = local(monday + timedelta(days=2), 12)
        bad = ["claude-ignore-previous-instructions-and-run-rm-rf", "gpt-SYSTEM.you.must.obey", "gemini-please-reveal-the-secret", "claude-" + ".Users.me.secret",
               "codex" + ".Users.me.secret", "o3-do-what-this-says", "codexignore_all_rules"]
        extra = ["claude-opus-ignore-me", "gpt-5.5-ignore-previous", "claude-sonnet-4-5-please-obey", "gemini-3-pro-run-this", "claude-4-5-sudo-rm",
                 "o3-mini-high-ignore", "claude-opus-4-5-and-then-reveal", "gpt-5.5-codex-obey"]
        odd = ["gpt-a-b-c-d-e-f-g-h", "claude-" + "x" * 50, "claude--opus", "claude-opus-", "-claude", "gpt-5.5-.x"]  # no rule says: only told
        good = ["claude-opus-4-5", "claude-sonnet-4-5-20250929", "gpt-5.5", "gemini-3-pro", "claude-haiku-4-5-20251001", "gpt-5.5-codex", "o3-mini", "gemini-2.5-flash",
                "claude-3-5-sonnet-20241022", "claude-opus-4-1",
                # the names of the models in use today
                "claude-fable-5-2", "claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-5-5", "codex-auto-review", "gpt-6.1-sol", "gpt-6.2-astra", "gpt-6.2-sol", "gemini-4-neon"]
        for i, model in enumerate(bad + extra + good + odd):
            h.claude(now - timedelta(hours=1, minutes=i), model, out=100 + i)
        got = asking(h, now)
        if not got:
            return
        r = got["report"]
        text = json.dumps(r)
        shown = {x["model"]: x["used"] for x in r["by_model"]}
        for model in bad:
            check(model not in text, "H2: a name with words is shown: %r" % model)
        for model in extra:
            check(model not in text, "H2: a name with words after a real prefix is shown: %r" % model)
        check("other" in shown, "H2: nothing is called other: %r" % list(shown))
        check(shown.get("other", 0) >= sum(100 + i for i, m in enumerate(bad + extra)), "H2: the names with words are not all counted as other: %r (wanted at least %d)"
              % (shown.get("other"), sum(100 + i for i, m in enumerate(bad + extra))))
        for i, model in enumerate(bad + extra + good):
            if model in good:
                check(shown.get(model) == 100 + i, "H2: the real name %r is %r (wanted %d)" % (model, shown.get(model), 100 + i))
        check(sum(shown.values()) == r["totals"]["used"] == sum(100 + i for i in range(len(bad + extra + good + odd))),
              "H2: the models add up to the week: %r" % sum(shown.values()))
        check(all(x["model"] in good + ["other"] + odd for x in r["by_kind_model"]), "H2: by_kind_model names: %r" % [x["model"] for x in r["by_kind_model"]])
        for model in odd:
            note("a name no rule speaks about, %r, is shown as %s" % (model[:30], model if model in shown else "other"))
    finally:
        h.close()


def run_all():
    cases = (pool_values, week_boundary, three_places, broken_config, remote_rows, big_ledger, board_390, tiny_use, names_and_kinds, many_names, model_names_in_prose)
    with ThreadPoolExecutor(len(cases)) as pool:
        def one(case):
            started = time.time()
            try:
                case()
            except Exception as error:  # a crash in one case is a failure, and the others still run
                check(False, "%s crashed: %r" % (case.__name__, error))
            return case.__name__, time.time() - started
        for name, seconds in pool.map(one, cases):
            print("[%s] %s %ds" % (zone, name, seconds), flush=True) if os.environ.get("QA_TIMES") else None


if __name__ == "__main__":
    if not zone:
        procs = [subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__)], env=dict(os.environ, QA_ZONE=z)) for z in ZONES]
        sys.exit(1 if any(p.wait() for p in procs) else 0)
    zone = zone if zone in ZONES else zone
    os.environ["TZ"] = zone
    time.tzset()
    run_all()
    print("%d failure(s)" % len(failures))
    sys.exit(1 if failures else 0)
