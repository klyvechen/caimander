"""M4.1 acceptance: token totals from another machine over ssh.

python3 -B tests/accept_m41.py [repo root]. A fake ssh on PATH plays the other machine with its own
temporary HOME; nothing real is read and nothing leaves this machine.
"""
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
PLANTED = "PLANTED7Q"
failures = []
T = tempfile.mkdtemp()
BIN = T + "/bin"
# The page of a hanging remote is limited by the program's own 5 s for ssh; here it is 1 s, so the test waits seconds.
# The status files over ssh have 5 s in the program. With the machine full (test-all, many copies of this script) the fake
# ssh alone can need that long to start, and the page then lacks the numbers: so renders get 30 s, the program is unchanged.
RENDER = [sys.executable, "-c", "import sys; from caimander.sources import command; "
          "command.run.__defaults__ = (b'', 1 << 20, 30); from caimander.cli import main; sys.exit(main())", "render"]
SERVE = [sys.executable, "-c", "import sys; from caimander.sources import command; "
         "command.run.__defaults__ = (b'', 1 << 20, 1); from caimander.cli import main; sys.exit(main())", "serve", "--port", "0"]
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


class Machines:
    """This machine ("here") and the one reached by the fake ssh ("there"), in a directory of their own, with
    their own mode and payload files: tests that do not share a machine can run at the same time."""

    def __init__(self, copy_of=None):
        self.dir = tempfile.mkdtemp(dir=T)
        self.HERE, self.THERE = self.dir + "/here", self.dir + "/there"
        if copy_of:
            shutil.rmtree(self.dir)
            shutil.copytree(copy_of.dir, self.dir)
            return
        put(self.HERE + "/.config/caimander/config.json", json.dumps({
            "lang": "zh-Hant", "herdr": False, "budgets": {"acme": {"weekly_tokens": 100000}},
            "remotes": [{"machine": "far", "host": "demo-host", "usage": True}]}))
        status = {"csf": 0, "agent": "far-dev", "project": "acme", "updated": NOW.isoformat(timespec="seconds"),
                  "tasks": [{"id": "login", "title": "demo card", "status": "doing"}]}
        put(self.THERE + "/.caimander/status/far-dev.json", json.dumps(status))
        put(self.THERE + "/.config/caimander/config.json", json.dumps({"lang": "zh-Hant", "herdr": False}))


def env(m):
    return {"HOME": m.HERE, "PATH": BIN + ":" + os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1", "QA_MACHINES": m.dir,
            **({"TZ": os.environ["TZ"]} if "TZ" in os.environ else {})}   # the rows are dated by this process's clock: the program under test must read the same day


def setup():
    # fake ssh: record argv, then answer according to the mode file of the machines named in $QA_MACHINES
    put(BIN + "/ssh", """#!%s
import json, os, sys, time
a = sys.argv[1:]
command = " ".join(a[a.index("--") + 2:])
base = os.environ["QA_MACHINES"]
open(base + "/argv.log", "a").write(json.dumps(a) + "\\n")
mode = open(base + "/mode").read()
if mode == "down":
    sys.exit(255)
if mode == "hang":
    time.sleep(120)
if command == "caimander usage --json" and mode != "real":
    sys.stdout.buffer.write(open(base + "/payload", "rb").read()); sys.exit(0)
os.environ["HOME"] = base + "/there"
os.execv("/bin/sh", ["sh", "-c", command])
""" % sys.executable, 0o700)
    put(BIN + "/caimander", "#!/bin/sh\ncd %s && exec %s -B -m caimander \"$@\"\n"
        % (shlex.quote(ROOT), shlex.quote(sys.executable)), 0o700)


def far_log(m, *outputs):
    lines = [{"type": "agent-name", "sessionId": "s1", "agentName": "far-dev"}]
    lines += [{"type": "assistant", "sessionId": "s1", "timestamp": NOW.isoformat(timespec="seconds"),
               "cwd": m.THERE + "/" + PLANTED, "gitBranch": "feat/" + PLANTED,
               "message": {"id": "msg_%d" % i, "model": "claude-demo", "content": PLANTED,
                           "usage": {"input_tokens": 0, "output_tokens": n}}} for i, n in enumerate(outputs)]
    put(m.THERE + "/.claude/projects/%s/s1.jsonl" % PLANTED,
        "".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines))


def mode(m, name, payload=None):
    put(m.dir + "/mode", name)
    if payload is not None:
        with open(m.dir + "/payload", "wb") as f:
            f.write(payload)


def render(m):
    started = time.time()
    done = subprocess.run(RENDER, cwd=ROOT, env=env(m),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=200)
    page, err = done.stdout.decode(), done.stderr.decode()
    check(done.returncode == 0 and "Traceback" not in err and "caimander: usage" not in err + page,
          "render failed: %s" % err[-200:])
    return page, time.time() - started


def used(page):
    found = re.search(r"([\d.]+)k / 100\.0k", page) or re.search(r"本週已用 <b>([\d.]+)k", page)
    return found.group(1) if found else None


def cache(m):
    with open(m.HERE + "/.cache/caimander/remote-far.json") as f:
        return json.load(f)


def answer(**row):
    base = {"date": TODAY, "agent": "far-dev", "project": "acme", "feature": "login", "model": "m",
            "input": 1000, "output": 0, "cache_write": 0, "cache_read": 0}
    return {"rows": [dict(base, **row)], "invalid_lines": 0, "truncated_files": 0}


def encode(doc):
    return json.dumps(doc).encode()


def round_trip():
    m = Machines()
    mode(m, "real")
    far_log(m, 1000, 500)
    page, _ = render(m)
    check(used(page) == "1.5", "first fetch shows %s, want 1.5k" % used(page))
    page, _ = render(m)
    check(used(page) == "1.5", "second fetch adds up again: %s" % used(page))
    far_log(m, 1000, 500, 2000)
    page, _ = render(m)
    check(used(page) == "3.5", "new answer does not replace the old one: %s" % used(page))
    text = json.dumps(cache(m)) + page
    check(PLANTED not in text and m.THERE not in text, "remote answer carries log text or paths")
    check("far-dev" in page, "remote agent missing")


HOSTILE = {
    "empty": b"", "not json": b"hello", "banner before json": b"welcome\n" + encode(answer()),
    "top is list": b"[]", "rows not list": encode(dict(answer(), rows={})), "row not object": encode(dict(answer(), rows=[1])),
    "missing key": encode(dict(answer(), rows=[{"date": TODAY}])), "deep": b"[" * 200000, "bad utf-8": b"\xff\xfe",
    "over 8 MiB": encode(dict(answer(), pad="x" * (9 * 1024 * 1024))),
    "50001 rows": encode(dict(answer(), rows=[answer()["rows"][0]] * 50001)),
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


def hostile_case(base, good, name, payload):
    m = Machines(copy_of=base)  # a machine that already holds the last good answer
    mode(m, "fixed", payload)
    page, seconds = render(m)
    check(used(page) == "1.0" and cache(m)["rows"] == good, "%s: replaced the last good answer (%s)" % (name, used(page)))
    check("<script" not in page and "<img" not in page, name + ": markup in page")


def hostile_accepted(base, what):
    m = Machines(copy_of=base)
    if what == "whitelist":  # accepted, but only whitelisted fields are kept and the machine name is ours
        mode(m, "fixed", encode(dict(answer(machine="<script>", cwd="/x/" + PLANTED), machine="<script>", extra=PLANTED)))
        page, _ = render(m)
        check(PLANTED not in json.dumps(cache(m)) + page and "<script" not in json.dumps(cache(m)) + page, "extra fields kept")
    elif what == "keys":
        key = "s" + "k-" + "fakefake0000fakefake0000"
        mode(m, "fixed", encode(answer(agent=key, feature=key, project="acme")))
        page, _ = render(m)
        check(key not in page, "key-shaped remote names not masked")
    else:  # a skewed or hostile clock over there must not fill this week's quota
        mode(m, "fixed", encode(answer(date="9999-12-31", input=900000)))
        page, _ = render(m)
        check(used(page) in (None, "0.0"), "a far-future row counts into this week: %sk" % used(page))


def hostile(pool):
    base = Machines()
    mode(base, "fixed", encode(answer()))
    page, _ = render(base)
    check(used(page) == "1.0", "baseline %s" % used(page))
    good = cache(base)["rows"]
    # every case starts from a copy of the baseline machine, so they run side by side
    jobs = [pool.submit(hostile_case, base, good, name, payload) for name, payload in HOSTILE.items()]
    return jobs + [pool.submit(hostile_accepted, base, what) for what in ("whitelist", "keys", "clock")]


def unreachable():
    m = Machines()
    # a local agent keeps the project's column on the board while far is down
    put(m.HERE + "/.caimander/status/near-dev.json", json.dumps({
        "csf": 0, "agent": "near-dev", "project": "acme", "updated": NOW.isoformat(timespec="seconds"), "tasks": []}))
    mode(m, "fixed", encode(answer()))
    render(m)
    mode(m, "down")
    page, seconds = render(m)
    check(used(page) == "1.0", "down: last good numbers gone")
    check("讀不到 far" in page, "down: overview has no note")
    shutil.rmtree(m.HERE + "/.cache")
    page, _ = render(m)
    check("far 的 token 還讀不到" in page, "never fetched: no note")
    # old data is labelled with its time
    mode(m, "fixed", encode(answer()))
    render(m)
    stored = cache(m)
    stored["at"] = (NOW - timedelta(hours=2)).isoformat()
    put(m.HERE + "/.cache/caimander/remote-far.json", json.dumps(stored))
    mode(m, "down")
    page, _ = render(m)
    check("token 資料停在" in page, "old data not labelled")


def serving(m):
    server = subprocess.Popen(SERVE, cwd=ROOT, env=env(m), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              universal_newlines=True)
    port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
    with open(m.HERE + "/.config/caimander/token") as f:
        return server, "http://127.0.0.1:%s/b/%s/" % (port, f.read().strip())


def served():
    """A hanging remote must not hold up the page; the project page must say what is missing."""
    m = Machines()
    put(m.HERE + "/.caimander/status/near-dev.json", json.dumps({  # a local agent: the project exists while far is away
        "csf": 0, "agent": "near-dev", "project": "acme", "updated": NOW.isoformat(timespec="seconds"), "tasks": []}))
    mode(m, "hang")
    server, base = serving(m)
    try:
        started = time.time()
        page = urllib.request.urlopen(base, timeout=40).read().decode()
        seconds = time.time() - started
        check(seconds < 6, "page waits %.0fs for a hanging remote" % seconds)
        check("讀不到 far" in page and "far 的 token 還讀不到" in page, "overview does not say far is missing")
    finally:
        server.terminate()
        server.communicate(timeout=10)
    # project page while far is down
    mode(m, "down")
    server, base = serving(m)
    try:
        page = urllib.request.urlopen(base + "p/acme", timeout=40).read().decode()
        check("far" in page, "project page shows the quota without saying far is missing")
    finally:
        server.terminate()
        server.communicate(timeout=10)


def fixed_arguments():
    seen = set()
    for log in glob.glob(T + "/*/argv.log"):
        with open(log) as f:
            seen |= {tuple(json.loads(line)) for line in f}
    prefix = ("-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "--", "demo-host")
    check(seen <= {prefix + ("caimander usage --json",), prefix + ("python3 -I -",)}, "ssh argv: %s" % seen)


try:
    setup()
    # Each test has machines of its own (and the hostile answers each start from a copy of one), so they run at once.
    with ThreadPoolExecutor(12) as pool:
        jobs = [pool.submit(round_trip), pool.submit(unreachable), pool.submit(served)] + hostile(pool)
        for job in jobs:
            job.result()
    fixed_arguments()
finally:
    shutil.rmtree(T)
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
