"""M10.1 acceptance: program paths of remotes (ssh command injection) and usage with a herdr-only agent.

python3 -B tests/accept_m101.py [repo root]
A fake ssh logs its arguments and runs the command text in a shell, as a real ssh would, with HOME set to
a separate "remote" home.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
# The program gives each ssh call 5 s. With the machine full, the fake ssh alone can need that long, and the remote's
# answers are then missing from the run: so 30 s here; the program is unchanged.
CLI = [sys.executable, "-c", "import sys; from caimander.sources import command; "
       "command.run.__defaults__ = (b'', 1 << 20, 30); from caimander.cli import main; sys.exit(main())"]
CANARY = "pwned-m101"
failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def put(path, data, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())
    if mode:
        os.chmod(path, mode)


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class World:
    def __init__(self):
        self.dir = tempfile.mkdtemp()
        self.home, self.remote = self.dir + "/home", self.dir + "/remote"
        self.log = self.dir + "/ssh.log"
        os.makedirs(self.home)
        os.makedirs(self.remote)
        put(self.dir + "/bin/ssh", ("""#!/bin/sh
# log every argument on its own line, then run the last one the way sshd does
for a in "$@"; do printf '%%s\\n' "$a" >> "%s"; done
printf -- '--end--\\n' >> "%s"
for last; do :; done
cd "%s" && HOME="%s" exec sh -c "$last"
""" % (self.log, self.log, self.remote, self.remote)).encode(), 0o700)
        self.env = {"HOME": self.home, "PATH": self.dir + "/bin:" + os.environ["PATH"],
                    "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8"}

    def config(self, doc):
        put(self.home + "/.config/caimander/config.json", dict({"herdr": False}, **doc))

    def refused(self, doc):
        """Run render with a config in a home of its own, so such runs can go side by side."""
        home = tempfile.mkdtemp(dir=self.dir)
        put(home + "/.config/caimander/config.json", dict({"herdr": False}, **doc))
        return self.run("render", env=dict(self.env, HOME=home))

    def run(self, *args, timeout=120, env=None):
        return subprocess.run(CLI + list(args), cwd=ROOT, env=env or self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as f:
            return [c.strip("\n").split("\n") for c in f.read().split("--end--\n") if c.strip()]

    def clear(self):
        if os.path.exists(self.log):
            os.remove(self.log)

    def close(self):
        shutil.rmtree(self.dir)


def remote(**extra):
    return {"remotes": [dict({"machine": "box", "host": "box", "herdr": True, "usage": True}, **extra)]}


HERDR_JSON = json.dumps({"result": {"agents": [{"name": "far-dev", "agent_status": "working"}]}})
USAGE_JSON = json.dumps({"invalid_lines": 0, "truncated_files": 0, "rows": []})

BAD_BINS = [
    "caimander", "herdr", "x", "", " ", "-x", "--help", "~", "~/", "~root/x", "~/..", "..", "/..", "/x/../y", "/x/..",
    "../x", "/x/..hidden/..", "$HOME/x", "${HOME}/x", "/x$IFS/y", "/x$(id)", "/x`id`", "/x;id", "/x&id", "/x|id",
    "/x||id", "/x&&id", "/x>y", "/x<y", "/x'", '/x"', "/x\\", "/x*", "/x?", "/x[a]", "/x{a,b}", "/x#y", "/x%", "/x!",
    "/x=y", "/x:y", "/x,y", "/x@y", "/x y", "/x\ty", "/x\ny", "/x\n", "/x\r", "/x\x00y", "/ünï",
    "/x٣", "/x／y", "/x․y", "/x‮y", " /x", "/x ", "/" + "a" * 201, "~/" + "a" * 201,
    "ssh://x", "http://x/y", "-oProxyCommand=x", "/x -o ProxyCommand=y", "/x; touch " + CANARY, "/x\n touch " + CANARY,
    None, True, 5, 1.5, [], ["/x"], {}, {"a": "/x"},
]
BAD_HOSTS = ["-oProxyCommand=touch " + CANARY, "-x", "a b", "a;touch " + CANARY, "a`touch " + CANARY + "`",
             "a$(touch " + CANARY + ")", "a\ntouch " + CANARY, "a|b", "a&b", "a'b", 'a"b', "a\\b", "", "@x", ".x", "a/b"]


def injection():
    w = World()
    try:
        pool = ThreadPoolExecutor(10)

        def bad_bin(key, value):
            done = w.refused(remote(**{key: value}))
            shown = repr(value)[:40]
            check(done.returncode == 1 and "Traceback" not in done.stderr, "%s accepted: %s" % (key, shown))
            check(CANARY not in done.stderr and "$(" not in done.stderr, "%s: message repeats the value" % key)

        def bad_host(host):
            check(w.refused(remote(herdr_bin="/opt/herdr", caimander_bin="/opt/caimander", host=host)).returncode == 1,
                  "host accepted: %r" % host)

        jobs = [pool.submit(bad_bin, key, value) for key in ("herdr_bin", "caimander_bin") for value in BAD_BINS
                if not (value in ("caimander", "herdr") and  # the default spelled out is fine
                        value == {"herdr_bin": "herdr", "caimander_bin": "caimander"}[key])]
        jobs += [pool.submit(bad_host, host) for host in BAD_HOSTS]
        # both programs refused in one remote, and in the second of two remotes
        jobs.append(pool.submit(lambda: check(w.refused({"remotes": [{"machine": "a", "host": "a"}, {
            "machine": "b", "host": "b", "herdr": True, "herdr_bin": "/x;id"}]}).returncode == 1,
            "second remote's bad value accepted")))
        for job in jobs:
            job.result()
        check(not w.calls(), "ssh was started with a refused configuration or host")
        check(not os.path.exists(w.remote + "/" + CANARY) and not os.path.exists(w.home + "/" + CANARY)
              and not os.path.exists(ROOT + "/" + CANARY), "canary file created")
        check(not w.calls(), "ssh was started with a refused configuration")
    finally:
        w.close()


def stub(path, body):
    put(path, ("#!/bin/sh\n" + body).encode(), 0o700)


def commands():
    """Accepted values reach ssh as one fixed command, run where they should."""
    w = World()
    try:
        stub(w.remote + "/bin/herdr-x", 'echo "$@" > "%s/herdr.args"; echo \'%s\'\n' % (w.remote, HERDR_JSON))
        stub(w.remote + "/bin/cm-x", 'echo "$@" > "%s/cm.args"; echo \'%s\'\n' % (w.remote, USAGE_JSON))
        stub(w.dir + "/abs/herdr-abs", 'echo "$@" > "%s/abs.args"; echo \'%s\'\n' % (w.remote, HERDR_JSON))
        stub(w.home + "/bin/herdr-x", 'touch "%s/ran-locally"\nexit 1\n' % w.dir)  # same name, local home
        cases = [
            ({"herdr_bin": "~/bin/herdr-x", "caimander_bin": "~/bin/cm-x"},
             '"$HOME"/bin/herdr-x agent list', '"$HOME"/bin/cm-x usage --json'),
            ({"herdr_bin": w.dir + "/abs/herdr-abs"}, w.dir + "/abs/herdr-abs agent list", "caimander usage --json"),
            ({}, "herdr agent list", "caimander usage --json"),
        ]
        for extra, herdr_cmd, usage_cmd in cases:
            w.clear()
            w.config(remote(**extra))
            done = w.run("usage", "--json") if False else w.run("render")
            check(done.returncode == 0, "render failed: %s" % done.stderr[:100])
            seen = [c for c in w.calls()]
            fixed = ["-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "--", "box"]
            commands_seen = [c[-1] for c in seen]
            for call in seen:
                check(call[:-1] == fixed, "ssh arguments changed: %r" % call[:-1])
            check(herdr_cmd in commands_seen, "herdr command not as expected: %r" % commands_seen)
            deadline_wait(w)
            check(not os.path.exists(w.dir + "/ran-locally"), "a program ran on this machine")
            check(not any(CANARY in c for c in commands_seen), "canary in a command")
        # the "~/" form went to the other home
        check(os.path.exists(w.remote + "/herdr.args"), "remote ~/ program did not run on the remote home")
        check(open(w.remote + "/herdr.args").read().strip() == "agent list", "herdr arguments wrong")
        w.clear()
        w.config(remote(herdr_bin="~/bin/herdr-x", caimander_bin="~/bin/cm-x"))
        check(w.run("render").returncode == 0, "render failed")
        deadline_wait(w, "cm.args")
        check(os.path.exists(w.remote + "/cm.args") and open(w.remote + "/cm.args").read().strip() == "usage --json",
              "caimander program was not run with 'usage --json' on the remote")
    finally:
        w.close()


def deadline_wait(w, name=None):
    import time
    for _ in range(600):  # remote usage refreshes in the background
        if name is None or os.path.exists(w.remote + "/" + name):
            return
        time.sleep(0.02)


def herdr_only():
    """M10: herdr knows an agent that has no status file; token totals must still work."""
    w = World()
    try:
        status = w.home + "/.caimander/status/"
        put(status + "shop-dev.json", {"csf": 0, "agent": "shop-dev", "project": "demo-shop", "updated": now(),
                                       "tasks": [{"id": "login", "title": "Login page", "status": "doing"}]})
        month = datetime.now().strftime("%Y-%m")
        line = {"csf": 0, "ts": now(), "provider": "demo", "model": "m", "input": 12345, "output": 100,
                "cache_read": 0, "task": "login"}
        put("%sshop-dev.usage.%s.jsonl" % (status, month), (json.dumps(line) + "\n").encode())
        listing = {"result": {"agents": [{"name": "shop-dev", "agent_status": "working"},
                                         {"name": "ghost-dev", "agent_status": "idle"},
                                         {"name": "other-ghost", "agent_status": "blocked"}]}}
        stub(w.dir + "/bin/herdr", "echo '%s'\n" % json.dumps(listing))
        w.config({"herdr": True})
        for lang in ("en", "zh-Hant"):
            w.config({"herdr": True, "lang": lang})
            for _ in range(2):  # second run reads the saved state
                done = w.run("render")
                check(done.returncode == 0 and done.stdout.lstrip().lower().startswith("<!doctype"),
                      "%s render: not a page (%d)" % (lang, done.returncode))
                check("12.3k" in done.stdout or "12.4k" in done.stdout or "0.0M" in done.stdout, "%s: no token total" % lang)
                check("Can't read token usage" not in done.stdout and "讀不到 token" not in done.stdout,
                      "%s: token usage unreadable" % lang)
                check("caimander: usage" not in done.stdout, "usage error text inside the HTML")
                check("caimander: usage" not in done.stderr, "%s: usage failed: %s" % (lang, done.stderr.strip()[:80]))
        out = w.run("usage", "--json")
        check(out.returncode == 0 and json.loads(out.stdout)["rows"], "usage --json empty or failed: " + out.stderr[:80])
        # the cache holds no herdr-only agent
        for root, _, files in os.walk(w.home + "/.cache"):
            for name in files:
                with open(os.path.join(root, name), "rb") as f:
                    check(b"ghost-dev" not in f.read(), "herdr-only agent saved in " + name)
    finally:
        w.close()


with ThreadPoolExecutor(3) as top:  # three worlds of their own
    for job in [top.submit(f) for f in (injection, commands, herdr_only)]:
        job.result()
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
