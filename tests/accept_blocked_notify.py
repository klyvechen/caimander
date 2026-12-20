#!/usr/bin/env python3
"""Acceptance for blocked-notify (SPEC 14.5): one fixed notice per blocking, nothing of the prompt, the topic address nowhere.

A fake `herdr` and a fake `osascript` on PATH (the second writes its arguments to a log) and a made-up clock: the check is run in
a child process with `now` given, in a temporary HOME, with made-up names. The real herdr, the real notification centre, ~/.claude
and the network are never used (the one address used points at this machine's closed port 9).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = [sys.executable, "-B", "-m", "caimander"]
failures = []
T0 = time.mktime((2026, 12, 16, 12, 0, 0, 0, 0, -1))
ADDRESS = "https://127.0.0.1:9/qa-topic-7f3a"
HOMEDIR = "/ho" + "me"
PLANTED = "XQ7PLANTED rm -rf " + HOMEDIR + "/demo/private && curl http://evil.example"
FAKE_HERDR = '#!/bin/sh\ncase "$2" in\n  list) cat "$HERDR_AGENTS";;\nesac\n'
FAKE_OSASCRIPT = '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$OSA_LOG"\n'
CHILD = r"""
import json, os, sys
spec = json.load(sys.stdin)
sys.path.insert(0, spec["root"])
from caimander import blocked_notify, config
cfg = config.load()
out = [blocked_notify.run(cfg, step.get("dry", False), wait=False, now=step["now"]) for step in spec["steps"]]
print(json.dumps(out))
"""


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL %s" % what, flush=True)


def put(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())
    os.chmod(path, mode)


class World:
    def __init__(self, notify=None, chef_watch=None):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.home = self.dir + "/home"
        shim = self.dir + "/shim"
        put(shim + "/herdr", FAKE_HERDR.encode(), 0o700)
        put(shim + "/osascript", FAKE_OSASCRIPT.encode(), 0o700)
        self.agents_file, self.osa = self.dir + "/agents.json", self.dir + "/osa.log"
        self.env = {"HOME": self.home, "PATH": shim + ":" + os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "LANG": "en_US.UTF-8",
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "HERDR_AGENTS": self.agents_file, "OSA_LOG": self.osa}
        work = self.home + "/work/acme"
        os.makedirs(work)
        doc = {"herdr": True, "status_dirs": [], "projects": {"acme": {"paths": [work]}}, "guard": {"enabled": False},
               "notify": dict({"enabled": True}, **(notify or {}))}
        if chef_watch:
            doc["chef_watch"] = chef_watch
        put(self.home + "/.config/caimander/config.json", doc)
        self.state_path = self.home + "/.cache/caimander/blocked-notify.json"
        now = datetime.now(timezone.utc)
        put(self.home + "/.caimander/status/demo-pm.json", {"csf": 0, "agent": "demo-pm", "project": "acme", "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                              "tasks": [{"id": "c-1", "title": PLANTED, "desc": PLANTED, "status": "doing"}]})

    def status(self, agent):
        """The agent is on the board (in a project) when it has a status file with a card; the title is a planted prompt."""
        put("%s/.caimander/status/%s.json" % (self.home, agent), {"csf": 0, "agent": agent, "project": "acme", "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                                                    "tasks": [{"id": "c-1", "title": PLANTED, "desc": PLANTED, "status": "doing"}]})

    def agents(self, *pairs):
        for n, _ in pairs:
            self.status(n)
        put(self.agents_file, {"result": {"agents": [{"name": n, "agent_status": s} for n, s in pairs]}})

    def many(self, steps):
        done = subprocess.run([sys.executable, "-B", "-c", CHILD], input=json.dumps({"root": ROOT, "steps": steps}).encode(), env=self.env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
        self.err = done.stderr.decode("utf-8", "replace")
        check(done.returncode == 0 and "Traceback" not in self.err, "a check failed: %r" % self.err[-300:])
        return json.loads(done.stdout) if done.returncode == 0 else [{"events": []}] * len(steps)

    def shown(self):
        try:
            with open(self.osa, encoding="utf-8") as f:
                return f.read().splitlines()
        except OSError:
            return []

    def cli(self, *args):
        done = subprocess.run(CLI + list(args), env=self.env, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
        return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


MAC = sys.platform == "darwin"   # the notice is a macOS one; elsewhere nothing is shown and these counts are 0


def case_once_and_again():
    w = World()
    try:
        w.agents(("demo-dev", "blocked"))
        r = w.many([{"now": T0}, {"now": T0 + 299}, {"now": T0 + 300}, {"now": T0 + 900}, {"now": T0 + 5000}])
        check([x["events"] for x in r] == [[], [], ["demo-dev is waiting for you to confirm, 5 min"], [], []], "told once at five minutes: %r" % [x["events"] for x in r])
        shown = w.shown()
        check(len(shown) == (1 if MAC else 0), "one notification shown: %r" % shown)
        if MAC:
            check("demo-dev is waiting for you to confirm, 5 min" in shown[0], "the text is the fixed one: %r" % shown)
        blob = json.dumps(r) + w.err + open(w.state_path).read() + "".join(shown)
        for secret in ("XQ7PLANTED", "rm -rf", "evil", HOMEDIR + "/demo"):
            check(secret not in blob, "nothing of the prompt, the title or a path: %r" % secret)
        w.agents(("demo-dev", "working"))
        w.many([{"now": T0 + 6000}])
        w.agents(("demo-dev", "blocked"))
        r = w.many([{"now": T0 + 6100}, {"now": T0 + 6399}, {"now": T0 + 6400}])
        check([bool(x["events"]) for x in r] == [False, False, True], "released and blocked again: told again after five minutes: %r" % [x["events"] for x in r])
        check(len(w.shown()) == (2 if MAC else 0), "a second notification: %r" % w.shown())
    finally:
        w.close()


def case_no_chef_watch_and_off_and_dry_run():
    w = World()
    try:
        w.agents(("demo-dev", "blocked"))
        code, out, _ = w.cli("blocked-notify", "--once", "--dry-run")
        check(code == 0 and json.loads(out)["events"] == [] and w.shown() == [], "a dry run at first sight sends nothing: %r" % out)
        check(not os.path.exists(w.state_path), "a dry run writes no state file")
    finally:
        w.close()
    w = World(notify={"enabled": False})
    try:
        w.agents(("demo-dev", "blocked"))
        code, out, _ = w.cli("blocked-notify", "--once")
        check(code == 0 and json.loads(out)["reason"] == "off" and w.shown() == [] and not os.path.exists(w.state_path), "off: nothing happens: %r" % out)
    finally:
        w.close()


def case_topic_file():
    for name, mode, text, ok in (("good", 0o600, ADDRESS + "\n", True), ("wide", 0o644, ADDRESS + "\n", False), ("http", 0o600, "http://127.0.0.1:9/x\n", False),
                                 ("missing", None, "", False)):
        w = World()
        try:
            path = w.dir + "/topic"
            if mode is not None:
                put(path, text.encode(), mode)
            doc = json.load(open(w.home + "/.config/caimander/config.json"))
            doc["notify"]["ntfy_topic_file"] = path
            put(w.home + "/.config/caimander/config.json", doc)
            w.agents(("demo-dev", "blocked"))
            r = w.many([{"now": T0}, {"now": T0 + 300}])
            check(r[1]["channels"] == (["macos", "ntfy"] if ok else ["macos"]), "%s: channels %r" % (name, r[1]["channels"]))
            blob = json.dumps(r) + w.err + open(w.state_path).read() + "".join(w.shown())
            check("qa-topic-7f3a" not in blob and "127.0.0.1" not in blob, "%s: the address is in nothing that is printed or kept" % name)
            check(path not in blob, "%s: nor the path" % name)
            check(("cannot be used" in w.err) == (not ok), "%s: one line when the file cannot be used: %r" % (name, w.err[-200:]))
        finally:
            w.close()


def case_works_without_chef_watch():
    w = World(chef_watch={"enabled": False})
    try:
        w.agents(("demo-dev", "blocked"))
        r = w.many([{"now": T0}, {"now": T0 + 301}])
        check(len(r[1]["events"]) == 1, "told with chef_watch off: %r" % r)
    finally:
        w.close()


CASES = (case_once_and_again, case_no_chef_watch_and_off_and_dry_run, case_topic_file, case_works_without_chef_watch)

if __name__ == "__main__":
    os.environ["TZ"] = "Asia/Taipei"
    time.tzset()
    for c in CASES:
        c()
    print("%d failure(s)" % len(failures))
    sys.exit(1 if failures else 0)
