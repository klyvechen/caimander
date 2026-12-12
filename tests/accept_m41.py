"""M4.1 acceptance: token totals from another machine over ssh.

python3 -B tests/accept_m41.py [repo root]. A fake ssh on PATH plays the other machine with its own
temporary HOME; nothing real is read and nothing leaves this machine.
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
PLANTED = "PLANTED7Q"
failures = []
T = tempfile.mkdtemp()
HERE, THERE, BIN = T + "/here", T + "/there", T + "/bin"
NOW = datetime.now().astimezone()
TODAY = NOW.date().isoformat()


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def put(path, text, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def env(home):
    return {"HOME": home, "PATH": BIN + ":" + os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1"}


def setup():
    # fake ssh: record argv, then answer according to $T/mode
    put(BIN + "/ssh", """#!%s
import json, os, sys, time
a = sys.argv[1:]
command = " ".join(a[a.index("--") + 2:])
open(%r, "a").write(json.dumps(a) + "\\n")
mode = open(%r).read()
if mode == "down":
    sys.exit(255)
if mode == "hang":
    time.sleep(120)
if command == "caimander usage --json" and mode != "real":
    sys.stdout.buffer.write(open(%r, "rb").read()); sys.exit(0)
os.environ["HOME"] = %r
os.execv("/bin/sh", ["sh", "-c", command])
""" % (sys.executable, T + "/argv.log", T + "/mode", T + "/payload", THERE), 0o700)
    put(BIN + "/caimander", "#!/bin/sh\ncd %s && exec %s -B -m caimander \"$@\"\n"
        % (shlex.quote(ROOT), shlex.quote(sys.executable)), 0o700)
    put(HERE + "/.config/caimander/config.json", json.dumps({
        "lang": "zh-Hant", "herdr": False, "budgets": {"acme": {"weekly_tokens": 100000}},
        "remotes": [{"machine": "far", "host": "demo-host", "usage": True}]}))
    status = {"csf": 0, "agent": "far-dev", "project": "acme", "updated": NOW.isoformat(timespec="seconds"),
              "tasks": [{"id": "login", "title": "demo card", "status": "doing"}]}
    put(THERE + "/.caimander/status/far-dev.json", json.dumps(status))
    put(THERE + "/.config/caimander/config.json", json.dumps({"lang": "zh-Hant", "herdr": False}))


def far_log(*outputs):
    lines = [{"type": "agent-name", "sessionId": "s1", "agentName": "far-dev"}]
    lines += [{"type": "assistant", "sessionId": "s1", "timestamp": NOW.isoformat(timespec="seconds"),
               "cwd": THERE + "/" + PLANTED, "gitBranch": "feat/" + PLANTED,
               "message": {"id": "msg_%d" % i, "model": "claude-demo", "content": PLANTED,
                           "usage": {"input_tokens": 0, "output_tokens": n}}} for i, n in enumerate(outputs)]
    put(THERE + "/.claude/projects/%s/s1.jsonl" % PLANTED,
        "".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines))


def mode(name, payload=None):
    put(T + "/mode", name)
    if payload is not None:
        with open(T + "/payload", "wb") as f:
            f.write(payload)


def render():
    started = time.time()
    done = subprocess.run([sys.executable, "-m", "caimander", "render"], cwd=ROOT, env=env(HERE),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=200)
    page, err = done.stdout.decode(), done.stderr.decode()
    check(done.returncode == 0 and "Traceback" not in err and "caimander: usage" not in err + page,
          "render failed: %s" % err[-200:])
    return page, time.time() - started


def used(page):
    found = re.search(r"([\d.]+)k / 100\.0k", page) or re.search(r"本週已用 <b>([\d.]+)k", page)
    return found.group(1) if found else None


def cache():
    with open(HERE + "/.cache/caimander/remote-far.json") as f:
        return json.load(f)


def answer(**row):
    base = {"date": TODAY, "agent": "far-dev", "project": "acme", "feature": "login", "model": "m",
            "input": 1000, "output": 0, "cache_write": 0, "cache_read": 0}
    return {"rows": [dict(base, **row)], "invalid_lines": 0, "truncated_files": 0}


def encode(doc):
    return json.dumps(doc).encode()


def round_trip():
    mode("real")
    far_log(1000, 500)
    page, _ = render()
    check(used(page) == "1.5", "first fetch shows %s, want 1.5k" % used(page))
    page, _ = render()
    check(used(page) == "1.5", "second fetch adds up again: %s" % used(page))
    far_log(1000, 500, 2000)
    page, _ = render()
    check(used(page) == "3.5", "new answer does not replace the old one: %s" % used(page))
    text = json.dumps(cache()) + page
    check(PLANTED not in text and THERE not in text, "remote answer carries log text or paths")
    check("far-dev" in page, "remote agent missing")


def hostile():
    mode("fixed", encode(answer()))
    page, _ = render()
    check(used(page) == "1.0", "baseline %s" % used(page))
    good = cache()["rows"]
    row = answer()["rows"][0]
    cases = {
        "empty": b"", "not json": b"hello", "banner before json": b"welcome\n" + encode(answer()),
        "top is list": b"[]", "rows not list": encode(dict(answer(), rows={})), "row not object": encode(dict(answer(), rows=[1])),
        "missing key": encode(dict(answer(), rows=[{"date": TODAY}])), "deep": b"[" * 200000, "bad utf-8": b"\xff\xfe",
        "over 8 MiB": encode(dict(answer(), pad="x" * (9 * 1024 * 1024))),
        "50001 rows": encode(dict(answer(), rows=[row] * 50001)),
        "negative": encode(answer(input=-5)), "too big": encode(answer(input=10 ** 15 + 1)),
        "400 digits": encode(answer(input=10 ** 400)), "float": encode(answer(input=1.5)),
        "1e999": encode(answer()).replace(b'"input": 1000', b'"input": 1e999'),
        "NaN": encode(answer()).replace(b'"input": 1000', b'"input": NaN'),
        "bool": encode(answer(input=True)), "string number": encode(answer(input="5")),
        "negative invalid_lines": encode(dict(answer(), invalid_lines=-1)),
        "agent html": encode(answer(agent="<script>alert(1)</script>")), "agent newline": encode(answer(agent="a\n")),
        "project html": encode(answer(project='"><img src=x>')), "feature path": encode(answer(feature="../../x")),
        "model html": encode(answer(model="<b>")), "date junk": encode(answer(date="<script>")),
    }
    for name, payload in cases.items():
        mode("fixed", payload)
        page, seconds = render()
        check(used(page) == "1.0" and cache()["rows"] == good, "%s: replaced the last good answer (%s)" % (name, used(page)))
        check("<script" not in page and "<img" not in page, name + ": markup in page")
    # accepted, but only whitelisted fields are kept and the machine name is ours
    mode("fixed", encode(dict(answer(machine="<script>", cwd="/x/" + PLANTED), machine="<script>", extra=PLANTED)))
    page, _ = render()
    check(PLANTED not in json.dumps(cache()) + page and "<script" not in json.dumps(cache()) + page, "extra fields kept")
    key = "s" + "k-" + "fakefake0000fakefake0000"
    mode("fixed", encode(answer(agent=key, feature=key, project="acme")))
    page, _ = render()
    check(key not in page, "key-shaped remote names not masked")
    # a skewed or hostile clock over there must not fill this week's quota
    mode("fixed", encode(answer(date="9999-12-31", input=900000)))
    page, _ = render()
    check(used(page) in (None, "0.0"), "a far-future row counts into this week: %sk" % used(page))


def unreachable():
    # a local agent keeps the project's column on the board while far is down
    put(HERE + "/.caimander/status/near-dev.json", json.dumps({
        "csf": 0, "agent": "near-dev", "project": "acme", "updated": NOW.isoformat(timespec="seconds"), "tasks": []}))
    mode("fixed", encode(answer()))
    render()
    for name in ("down",):
        mode(name)
        page, seconds = render()
        check(used(page) == "1.0", name + ": last good numbers gone")
        check("讀不到 far" in page, name + ": overview has no note")
    shutil.rmtree(HERE + "/.cache")
    page, _ = render()
    check("far 的 token 還讀不到" in page, "never fetched: no note")
    # old data is labelled with its time
    mode("fixed", encode(answer()))
    render()
    stored = cache()
    stored["at"] = (NOW - timedelta(hours=2)).isoformat()
    put(HERE + "/.cache/caimander/remote-far.json", json.dumps(stored))
    mode("down")
    page, _ = render()
    check("token 資料停在" in page, "old data not labelled")


def served():
    """A hanging remote must not hold up the page; the project page must say what is missing."""
    shutil.rmtree(HERE + "/.cache", ignore_errors=True)
    mode("hang")
    server = subprocess.Popen([sys.executable, "-m", "caimander", "serve", "--port", "0"], cwd=ROOT,
                              env=env(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    try:
        port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
        with open(HERE + "/.config/caimander/token") as f:
            base = "http://127.0.0.1:%s/b/%s/" % (port, f.read().strip())
        started = time.time()
        page = urllib.request.urlopen(base, timeout=40).read().decode()
        seconds = time.time() - started
        check(seconds < 12, "page waits %.0fs for a hanging remote" % seconds)
        check("讀不到 far" in page and "far 的 token 還讀不到" in page, "overview does not say far is missing")
        mode("real")
        shutil.rmtree(THERE + "/.caimander")
    finally:
        server.terminate()
        server.communicate(timeout=10)
    # project page while far is down
    mode("down")
    server = subprocess.Popen([sys.executable, "-m", "caimander", "serve", "--port", "0"], cwd=ROOT,
                              env=env(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    try:
        port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
        base = base.replace(re.search(r":(\d+)/", base).group(0), ":%s/" % port)
        page = urllib.request.urlopen(base + "p/acme", timeout=40).read().decode()
        check("far" in page, "project page shows the quota without saying far is missing")
    finally:
        server.terminate()
        server.communicate(timeout=10)


def fixed_arguments():
    with open(T + "/argv.log") as f:
        seen = {tuple(json.loads(line)) for line in f}
    prefix = ("-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "--", "demo-host")
    check(seen <= {prefix + ("caimander usage --json",), prefix + ("python3 -I -",)}, "ssh argv: %s" % seen)


try:
    setup()
    for test in (round_trip, hostile, unreachable, served, fixed_arguments):
        test()
finally:
    shutil.rmtree(T)
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
