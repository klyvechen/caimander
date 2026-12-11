"""M4 acceptance: usage counting never keeps log text, de-duplicates and applies the weekly quota.

python3 -B tests/accept_m4.py [repo root]. Only temporary HOMEs; every value is made up.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.environ["TZ"] = "Asia/Taipei"
time.tzset()
PLANTED = "PLANTED7Q"  # in every field that must never be kept or shown
NOW = datetime.fromisoformat("2026-12-11T22:40:00+08:00")  # a Friday
failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def write(home, path, *lines, raw=b""):
    path = os.path.join(home, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "ab") as f:
        for line in lines:
            f.write(json.dumps(line, separators=(",", ":")).encode() + b"\n")
        f.write(raw)


def iso(when):
    return when.astimezone().isoformat(timespec="seconds")


def claude(home, mid, out, when, cwd, branch="main", session="s1", inp=1000, write_=0, read=0):
    return {"type": "assistant", "sessionId": session, "timestamp": iso(when), "cwd": cwd, "gitBranch": branch,
            "toolUseResult": PLANTED, "x": PLANTED,
            "message": {"id": mid, "model": "claude-demo", "content": [{"type": "text", "text": PLANTED}],
                        "usage": {"input_tokens": inp, "output_tokens": out, "note": PLANTED,
                                  "cache_creation_input_tokens": write_, "cache_read_input_tokens": read}}}


def codex(when, total, last):
    fields = lambda n: {"input_tokens": n, "cached_input_tokens": 0, "output_tokens": 0,
                        "reasoning_output_tokens": 0, "note": PLANTED}
    return {"timestamp": iso(when), "type": "event_msg",
            "payload": {"type": "token_count", "text": PLANTED,
                        "info": {"total_token_usage": fields(total), "last_token_usage": fields(last)}}}


def record(when, **kw):
    return dict({"csf": 0, "ts": iso(when), "provider": "demo", "model": "demo-model",
                 "input": 100, "output": 10}, **kw)


def rows(home):
    with open(home + "/.cache/caimander/usage.json") as f:
        return json.load(f)


def total(table, agent, field):
    return sum(r[field] for r in table if r["agent"] == agent)


def no_planted(home, texts):
    cache = [p for p in glob.glob(home + "/.cache/caimander/**", recursive=True) if os.path.isfile(p)]
    check({"state.db", "usage.json"} <= {os.path.basename(p) for p in cache}, "cache files missing")
    for path in cache:
        with open(path, "rb") as f:
            data = f.read()
        check(PLANTED.encode() not in data, os.path.basename(path) + " holds planted text")
        check(home.encode() not in data, os.path.basename(path) + " holds a cwd or log path")
        check(os.stat(path).st_mode & 0o077 == 0, os.path.basename(path) + " readable by others")
    for name, text in texts.items():
        check(PLANTED not in text, name + " shows planted text")
        check(home not in text, name + " shows a path")


def end_to_end():
    """The real CLI and server over synthetic logs."""
    home = tempfile.mkdtemp()
    try:
        now = datetime.now().astimezone()
        recent = now - timedelta(minutes=5)
        cwd = home + "/work/" + PLANTED + "-repo"
        write(home, ".config/caimander/config.json",
              {"herdr": False, "budgets": {"acme": {"weekly_tokens": 10000}}, "projects": {"acme": {"paths": [cwd]}}})
        write(home, ".caimander/status/demo-dev.json",
              {"csf": 0, "agent": "demo-dev", "project": "acme", "updated": iso(recent),
               "tasks": [{"id": "login", "title": "demo card", "status": "doing"}]})
        log = ".claude/projects/%s/s1.jsonl" % PLANTED
        write(home, log,
              {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
              {"type": "custom-title", "sessionId": "s1", "customTitle": "free text " + PLANTED},
              {"type": "user", "sessionId": "s1", "message": {"content": PLANTED}},
              {"type": "summary", "summary": PLANTED},
              claude(home, "msg_1", 1, recent, cwd, "feat/login"),
              claude(home, "msg_1", 500, recent, cwd, "feat/login", read=900000),
              claude(home, "msg_2", 100, recent, cwd, "feat/" + PLANTED),
              claude(home, "msg_3", 100, recent, cwd, "bad branch " + PLANTED),
              raw=b'{"type":"assistant",' + PLANTED.encode() + b"\n")
        write(home, ".claude/projects/%s/s1/subagents/a.jsonl" % PLANTED,
              claude(home, "msg_1", 500, recent, cwd, "feat/login", read=900000))
        write(home, ".claude-other/projects/p/s1.jsonl", claude(home, "msg_2", 100, recent, cwd, "main"))
        meta = {"type": "session_meta", "payload": {"cwd": cwd, "instructions": PLANTED, "git": {"branch": "feat/login"}}}
        events = [codex(recent, 300, 300), codex(recent, 300, 300), codex(recent, 700, 400)]
        write(home, ".codex/sessions/2026/a.jsonl", meta, {"type": "event_msg", "payload": {"type": "agent_message",
              "message": PLANTED}}, *events)
        write(home, ".codex/sessions/2026/fork.jsonl", meta, *events)  # replayed history
        month = now.strftime("%Y-%m")
        write(home, ".caimander/status/api-bot.usage.%s.jsonl" % month,
              record(recent, req="r1", prompt=PLANTED, **{"x-a": PLANTED}), record(recent, req="r1"),
              record(recent, input=-1, prompt=PLANTED), raw=("not json " + PLANTED + "\n").encode())
        env = {"HOME": home, "PATH": os.environ["PATH"], "TZ": "Asia/Taipei", "PYTHONUNBUFFERED": "1",
               "PYTHONDONTWRITEBYTECODE": "1"}
        cli = [sys.executable, "-m", "caimander"]
        pages = {}
        for run in ("render", "render again"):  # a second read must not count anything twice
            done = subprocess.run(cli + ["render"], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=60)
            check(done.returncode == 0 and b"caimander: usage" not in done.stdout, run + " failed")
            pages[run] = done.stdout.decode()
            pages[run + " stderr"] = done.stderr.decode()
            table = rows(home)
            got = {a: (total(table, a, "input"), total(table, a, "output"), total(table, a, "cache_read"))
                   for a in ("demo-dev", "codex", "api-bot")}
            check(got == {"demo-dev": (3000, 700, 900000), "codex": (700, 0, 0), "api-bot": (100, 10, 0)},
                  "%s totals %s" % (run, got))
        # acme: claude 3700 + codex 700 (by cwd); cache_read 900000 is left out; api-bot has no project.
        check("<b>44%</b>" in pages["render"] and "4.4k / 10.0k" in pages["render"], "quota is not 44%")
        server = subprocess.Popen(cli + ["serve", "--port", "0"], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True)
        try:
            port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
            with open(home + "/.config/caimander/token") as f:
                base = "http://127.0.0.1:%s/b/%s/" % (port, f.read().strip())
            for name, url in (("overview", base), ("project page", base + "p/acme")):
                pages[name] = urllib.request.urlopen(url, timeout=30).read().decode()
                check("4.4k" in pages[name], name + ": no usage shown (later checks prove nothing)")
        finally:
            server.terminate()
            pages["server output"] = server.communicate(timeout=10)[0]
        no_planted(home, pages)
    finally:
        shutil.rmtree(home)


def in_process(setup):
    """usage.update with a fixed clock; returns (rows, Usage)."""
    from caimander import collect, config, usage
    home = tempfile.mkdtemp()
    old = os.environ["HOME"]
    os.environ["HOME"] = home
    try:
        setup(home)
        settings = config.Config("local", (home + "/status",), {}, False, agent_projects={
            "bad-lines": "acme", "dedup": "acme", "bom": "acme", "week": "acme", "cr": "acme"})
        used = usage.update(collect.Collected([], (), 1, NOW), settings)
        return rows(home), used
    finally:
        os.environ["HOME"] = old
        shutil.rmtree(home)


def fixtures():
    def setup(home):
        os.makedirs(home + "/status")
        for path in glob.glob(os.path.join(ROOT, "tests", "fixtures", "bad", "usage", "*.jsonl")):
            shutil.copy(path, home + "/status")
    table, used = in_process(setup)
    got = {a: (total(table, a, "input"), total(table, a, "output")) for a in ("bad-lines", "dedup", "bom")}
    check(got == {"bad-lines": (500, 50), "dedup": (400, 80), "bom": (0, 0)}, "fixture totals %s" % got)
    check(used.invalid_lines == 28, "invalid lines %d, expected 27 bad + 1 BOM" % used.invalid_lines)


def weeks():
    def setup(home):
        at = datetime.fromisoformat
        write(home, "status/week.usage.2026-12.jsonl",
              record(at("2026-12-07T00:00:00+08:00"), input=1, output=0, cache_write=2, cache_read=10 ** 6),
              dict(record(NOW, input=8, output=0), ts="2026-12-06T16:00:00Z"),       # Monday 00:00 here
              dict(record(NOW, input=16, output=0), ts="2026-12-06T23:59:59+08:00"),  # Sunday
              dict(record(NOW, input=32, output=0), ts="2026-11-30T00:00:00+08:00"),
              dict(record(NOW, input=64, output=0), ts="2026-11-29T23:59:59+08:00"))
    _, used = in_process(setup)
    got = (used.this_week, used.last_week, used.prev_week, used.projects.get("acme"), used.cache_read.get("acme"))
    check(got == (11, 48, 64, 11, 10 ** 6), "weeks %s" % (got,))


def bare_cr():
    """One line holding a lone CR must not stop the rest of the file from ever being read."""
    def setup(home):
        write(home, "status/cr.usage.2026-12.jsonl", record(NOW), raw=b"junk\rjunk\n")
        write(home, "status/cr.usage.2026-12.jsonl", record(NOW), record(NOW))
    table, _ = in_process(setup)
    check(total(table, "cr", "input") == 300, "lone CR: counted input %d of 300" % total(table, "cr", "input"))


for test in (end_to_end, fixtures, weeks, bare_cr):
    test()
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
