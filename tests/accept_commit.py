"""Commit attribution acceptance (SPEC 7): privacy, hostile repositories, attribution rules.

python3 -B tests/accept_commit.py [repo root]. Temporary HOME, made-up names only.
"""
import glob
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
# The same program, with git's time limits scaled down (10 s per call, 30 s per round in production): the
# tests with a git that never answers then wait for a few seconds, not minutes. Real git answers in milliseconds.
CLI = [sys.executable, "-c", "import sys; from caimander.usage import commits; commits.LOG_TIMEOUT = 5; "
       "commits.TOTAL_SECONDS = 10; from caimander.cli import main; sys.exit(main())"]
PLANTED = "PLANTED7Q"
failures = []
H = 3600


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())


class World:
    def __init__(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.home = self.dir + "/home"
        self.work = self.home + "/work"
        self.repo = self.work + "/repo"
        self.start = time.time()
        os.makedirs(self.repo)
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_CONFIG_SYSTEM": "/dev/null", "TZ": "UTC"}
        self.cfg({})
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        put(self.home + "/.caimander/status/demo-dev.json", {"csf": 0, "agent": "demo-dev", "project": "acme",
                                                              "updated": stamp, "tasks": []})
        self.git("init", "-q", "-b", "main")
        self.n = 0

    def cfg(self, extra):
        put(self.home + "/.config/caimander/config.json",
            dict({"herdr": False, "projects": {"acme": {"paths": [self.work]}}}, **extra))

    def git(self, *args, cwd=None, when=None, env=None):
        e = dict(self.env, GIT_AUTHOR_NAME=PLANTED + "Author", GIT_AUTHOR_EMAIL=PLANTED + "@example.com",
                 GIT_COMMITTER_NAME=PLANTED + "Committer", GIT_COMMITTER_EMAIL=PLANTED + "@example.org")
        e.update(env or {})
        if when is not None:
            e["GIT_AUTHOR_DATE"] = e["GIT_COMMITTER_DATE"] = "%d +0000" % when
        done = subprocess.run(["git", "-c", "commit.gpgsign=false"] + list(args), cwd=cwd or self.repo, env=e,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return done.stdout.decode().strip()

    def commit(self, hours_ago, message, agent="demo-dev", cwd=None, trailer=None):
        body = message + "\n\n" + PLANTED + " body line\n\n"
        if trailer is not None:
            body += trailer
        elif agent:
            body += "Agent: %s\n" % agent
        self.git("commit", "--allow-empty", "-q", "-m", body, cwd=cwd, when=int(self.start - hours_ago * H))

    def tokens(self, *spec, branch="main", agent="demo-dev", cwd=None):
        """spec: (message id, hours ago, output tokens)."""
        lines = [{"type": "agent-name", "sessionId": "s1", "agentName": agent}]
        for mid, hours, out in spec:
            when = datetime.fromtimestamp(self.start - hours * H, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            lines.append({"type": "assistant", "sessionId": "s1", "timestamp": when, "cwd": cwd or self.repo,
                          "gitBranch": branch, "toolUseResult": PLANTED,
                          "message": {"id": "msg_" + mid, "model": "claude-demo", "content": [], "usage": {
                              "input_tokens": 10, "output_tokens": out, "cache_creation_input_tokens": 5,
                              "cache_read_input_tokens": 0}}})
        path = self.home + "/.claude/projects/p/s1.jsonl"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "ab") as f:
            for line in lines:
                f.write(json.dumps(line, separators=(",", ":")).encode() + b"\n")

    def run(self, command="usage", env=None, timeout=300):
        args = ["usage", "--json"] if command == "usage" else [command]
        return subprocess.run(CLI + args, cwd=ROOT, env=dict(self.env, **(env or {})), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)

    def by_feature(self, **kw):
        """{feature: output tokens} for demo-dev."""
        done = self.run(**kw)
        check(done.returncode == 0, "usage failed: " + done.stderr[:100])
        out = {}
        for row in json.loads(done.stdout)["rows"]:
            if row["agent"] == "demo-dev":
                out[row.get("feature")] = out.get(row.get("feature"), 0) + row["output"]
        return out, done

    def forget_commits(self):
        """The commit list is read at most every 5 minutes; make it due."""
        db = sqlite3.connect(self.home + "/.cache/caimander/state.db")
        row = db.execute("SELECT value FROM memo").fetchone()
        memo = json.loads(row[0])
        memo["commits"]["at"] = 0
        db.execute("UPDATE memo SET value=?", (json.dumps(memo),))
        db.commit()
        db.close()

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def attribution():
    # 24 hours: strictly less than a day counts; a day or more does not
    w = World()
    try:
        w.tokens(("a", 24 * 1 + 0.0, 1), ("b", 24 - 1 / 60, 2), ("c", 23.5, 4))
        w.commit(0, "[feat-a] done")
        got, _ = w.by_feature()
        check(got == {"feat-a": 6, None: 1}, "24 hour limit: %r" % got)
    finally:
        w.close()
    # a commit without [id] is a boundary; the commit after it only gets what came later
    w = World()
    try:
        w.tokens(("a", 10, 1), ("b", 4, 2), ("c", 1, 4))
        w.commit(5, "no id here")
        w.commit(2, "[feat-b] second")
        got, _ = w.by_feature()
        check(got == {None: 5, "feat-b": 2} or got == {None: 1 + 4, "feat-b": 2}, "commit without id as boundary: %r" % got)
    finally:
        w.close()
    # another agent's commit, and a commit without a trailer, end nothing
    w = World()
    try:
        w.tokens(("a", 3, 1))
        w.commit(2, "[feat-x] by someone else", agent="other-dev")
        w.commit(1.5, "[feat-y] no trailer", agent=None)
        w.commit(1, "[feat-z] trailer of a similar name", agent="demo-dev-2")
        got, _ = w.by_feature()
        check(got == {None: 1}, "foreign or trailer-less commits counted: %r" % got)
        w.commit(0.5, "[feat-ok] mine")
        w.forget_commits()
        got, _ = w.by_feature()
        check(got == {"feat-ok": 1}, "tokens first, commit later: %r" % got)
    finally:
        w.close()
    # the first run before the commit exists; a run within 5 minutes may keep the old list (not a defect)
    w = World()
    try:
        w.tokens(("a", 3, 7))
        got, _ = w.by_feature()
        check(got == {None: 7}, "before the commit: %r" % got)
        w.commit(1, "[late-card] later")
        w.forget_commits()
        got, _ = w.by_feature()
        check(got == {"late-card": 7}, "backfill after a commit: %r" % got)
    finally:
        w.close()
    # an existing feature is never replaced: branch name, and a single doing card
    w = World()
    try:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        put(w.home + "/.caimander/status/demo-dev.json", {"csf": 0, "agent": "demo-dev", "project": "acme",
            "updated": stamp, "tasks": [{"id": "login-page", "title": "T", "status": "todo"}]})
        w.tokens(("a", 5, 1), branch="feat/login-page")
        w.tokens(("b", 4, 2), branch="main")
        w.commit(3, "[other-card] x")
        got, _ = w.by_feature()
        check(got == {"login-page": 1, "other-card": 2}, "branch feature overwritten: %r" % got)
        w.commit(0.1, "[later-card] y")
        w.forget_commits()
        got2, _ = w.by_feature()
        check(got2 == got, "result changed after another commit: %r" % got2)
    finally:
        w.close()
    w = World()
    try:
        stamp = (datetime.now(timezone.utc) - timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ")  # before the tokens
        put(w.home + "/.caimander/status/demo-dev.json", {"csf": 0, "agent": "demo-dev", "project": "acme",
            "updated": stamp, "tasks": [{"id": "card-doing", "title": "T", "status": "doing"}]})
        w.by_feature()                     # caimander sees the doing card from now on
        w.start = time.time()
        w.tokens(("a", 0, 5))
        w.commit(-0.0005, "[commit-card] x")
        got, _ = w.by_feature()
        check(got == {"card-doing": 5}, "doing card overwritten by a commit: %r" % got)
    finally:
        w.close()
    # worktrees of one repository are read once
    w = World()
    try:
        w.commit(5, "[feat-a] first")
        for name in ("wt1", "wt2"):
            w.git("worktree", "add", "-q", "-b", "br-" + name, w.work + "/" + name)
        w.tokens(("a", 6, 3), cwd=w.work + "/wt1")
        spy = w.dir + "/spy/git"
        real = shutil.which("git")
        put(spy, ("#!/bin/sh\nfor a; do case \"$a\" in log) echo log >> \"%s/log.count\";; esac; done\n"
                  "exec %s \"$@\"\n" % (w.dir, real)).encode())
        os.chmod(spy, 0o755)
        got, _ = w.by_feature(env={"PATH": w.dir + "/spy:" + os.environ["PATH"]})
        calls = len(open(w.dir + "/log.count").read().split()) if os.path.exists(w.dir + "/log.count") else 0
        check(got == {"feat-a": 3}, "worktree attribution: %r" % got)
        check(calls == 1, "git log run %d times for one repository with 3 worktrees" % calls)
    finally:
        w.close()


def key_like_ids():
    w = World()
    try:
        ids = {"sk-" + "abcdefgh12345678": 1, "ghp_" + "abcdefgh12345678": 2, "github_pat_" + "abcdefgh123": 3,
               "0123456789abcdef" * 2 + "0123": 4, "xoxb-" + "abcdefgh12345678": 5}
        hours = 10.0
        for secret, n in ids.items():
            w.tokens((secret[:6], hours, n))
            w.commit(hours - 1, "[%s] subject %sSUB" % (secret, PLANTED))
            hours -= 2
        w.tokens(("ok", 0.8, 9))
        w.commit(0.5, "[fine-id] ok")
        got, done = w.by_feature()
        check(got == {None: sum(ids.values()), "fine-id": 9}, "key-like ids: %r" % got)
        # AKIA... is uppercase, so not an id at all
        files = scan(w, done)
        for secret in ids:
            check(not any(secret.encode() in d for d in files.values()), "key-like id kept: " + secret[:8])
    finally:
        w.close()


def scan(w, done):
    """Everything caimander wrote or printed, as {name: bytes}."""
    out = {"stdout": done.stdout.encode(), "stderr": done.stderr.encode()}
    for p in glob.glob(w.home + "/.cache/**", recursive=True):
        if os.path.isfile(p):
            with open(p, "rb") as f:
                out[os.path.basename(p)] = f.read()
            check(os.stat(p).st_mode & 0o077 == 0, os.path.basename(p) + " readable by others")
    return out


def privacy():
    w = World()
    try:
        w.tokens(("a", 4, 1), ("b", 2, 2))
        w.commit(3, "[card-one] rest of the subject %s-subject" % PLANTED, trailer="Agent: demo-dev\nSigned-off-by: "
                 + PLANTED + " <" + PLANTED + "@example.com>\nSecret-Note: " + PLANTED + "\n")
        w.git("checkout", "-q", "-b", "feat/" + PLANTED.lower() + "-branch")
        w.git("tag", "tag-" + PLANTED.lower())
        w.commit(1, "[card-two] %s second" % PLANTED)
        hashes = w.git("log", "--all", "--format=%H%n%h").split()
        got, done = w.by_feature()
        check(got == {"card-one": 1, "card-two": 2}, "privacy scenario did not attribute: %r" % got)
        page = w.run("render")
        data = scan(w, done)
        data["render"] = page.stdout.encode()
        data["render stderr"] = page.stderr.encode()
        data["usage again"] = w.run().stdout.encode()
        for name, blob in data.items():
            check(PLANTED.encode() not in blob, name + " holds commit text, author, branch or tag")
            check(w.home.encode() not in blob, name + " holds a path")
            for h in hashes:
                check(h.encode() not in blob, name + " holds a commit hash")
        memo = sqlite3.connect(w.home + "/.cache/caimander/state.db").execute("SELECT value FROM memo").fetchone()[0]
        repos = json.loads(memo)["commits"]["repos"].values()
        check(all(set(r) == {"project", "at", "rows"} for r in repos), "memo repo entries hold more than project, time, rows")
        rows = [row for r in repos if r["project"] == "acme" for row in r["rows"]]
        check(all(len(r) == 3 and isinstance(r[0], int) and r[2] == "demo-dev" for r in rows),
              "memo rows have more than time, id and agent: %r" % rows)
        check({r[1] for r in rows} == {"card-one", "card-two"}, "memo ids: %r" % rows)
        # the ledger has no commit table (skill_uses is the skill-usage card's)
        db = sqlite3.connect(w.home + "/.cache/caimander/state.db")
        check(sorted(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")) == ["entries", "memo", "skill_uses"],
              "unexpected tables in state.db")
    finally:
        w.close()


def weird_trailers():
    w = World()
    try:
        bad = ["Agent: demo-dev\x1b[31m", "Agent: Demo-Dev", "Agent: demo-dev, other-dev", "Agent: ../../etc/x",
               "Agent: demo dev", "Agent: demo-dev​", "Agent: dеmo-dev", "Agent: " + "a" * 65,
               "Agent: ", "Agent: demo-dev;touch x", "Agent: $(id)", "Agent: `id`",
               "Agent: -oProxyCommand=x", "Agent: demo-dev\x00x"]
        w.tokens(("a", 30, 1))
        hours = 20.0
        for t in bad:
            try:
                w.commit(hours, "[bad-%d] x" % int(hours), trailer=t.replace("\x00", "") + "\n")
            except Exception:
                pass
            hours -= 1
        w.commit(2, "[two-trailers] x", trailer="Agent: demo-dev\nAgent: demo-dev\n")
        w.commit(1.9, "[sep-subject] [\x1f] x", trailer="Agent: demo-dev\n")
        w.commit(1.8, "[" + "a" * 65 + "] long id")
        w.commit(1.7, "[UPPER] x")
        w.commit(1.6, "[a/b] x")
        w.commit(1.5, "[ x ] x")
        w.commit(1.4, " [lead-space] x")
        got, done = w.by_feature()
        check(None in got and len(got) == 1, "odd trailers or ids produced a feature: %r" % got)
        check(not done.stderr.strip(), "stderr: " + done.stderr[:100])
        # other tokens close to one good commit still work afterwards
        w.tokens(("z", 0.3, 5))
        w.commit(0.2, "[good-one] x")
        w.forget_commits()
        got, _ = w.by_feature()
        check(got.get("good-one") == 5, "good commit after odd ones: %r" % got)
        db = sqlite3.connect(w.home + "/.cache/caimander/state.db")
        memo = db.execute("SELECT value FROM memo").fetchone()[0]
        check(all(c.isascii() and c.isprintable() for c in memo), "odd characters stored in the memo")
    finally:
        w.close()


def hostile_repos():
    # .git as a symlink or file pointing elsewhere; symlinked repo directory; FIFO .git; broken repos
    w = World()
    try:
        outside = w.dir + "/outside"
        os.makedirs(outside)
        w.git("init", "-q", "-b", "main", cwd=outside)
        w.git("commit", "--allow-empty", "-q", "-m", "[outside-card] elsewhere\n\nAgent: demo-dev\n", cwd=outside,
              when=int(w.start - 1.5 * H))
        w.git("commit", "--allow-empty", "-q", "-m", "[main-card] x\n\nAgent: demo-dev\n", when=int(w.start - 1 * H))
        os.makedirs(w.work + "/linked")
        os.symlink(outside + "/.git", w.work + "/linked/.git")           # .git is a symlink
        os.symlink(outside, w.work + "/dirlink")                         # the repository directory is one
        os.makedirs(w.work + "/gitfile")
        put(w.work + "/gitfile/.git", ("gitdir: " + outside + "/.git\n").encode())   # a ".git" file
        os.makedirs(w.work + "/fifo")
        os.mkfifo(w.work + "/fifo/.git")
        os.makedirs(w.work + "/junk/.git")
        put(w.work + "/junk/.git/HEAD", b"ref: refs/heads/" + PLANTED.encode() + b"\n")
        os.makedirs(w.work + "/cfg/.git")
        w.git("init", "-q", cwd=w.work + "/cfg")
        with open(w.work + "/cfg/.git/config", "a") as f:
            f.write("[core]\n\tfsmonitor = touch %s/fsmonitor-ran\n\tpager = touch %s/pager-ran\n"
                    "\tsshCommand = touch %s/ssh-ran\n[log]\n\tshowSignature = true\n[gpg]\n\tprogram = touch %s/gpg-ran\n"
                    "[diff]\n\texternal = touch %s/diff-ran\n[trailer \"agent\"]\n\tcommand = touch %s/trailer-ran\n"
                    % ((w.dir,) * 6))
        w.git("commit", "--allow-empty", "-q", "-m", "[cfg-card] x\n\nAgent: demo-dev\n", cwd=w.work + "/cfg",
              when=int(w.start - 0.5 * H))
        for marker in glob.glob(w.dir + "/*-ran"):  # git commit above ran them itself; caimander must not
            os.remove(marker)
        w.tokens(("a", 2, 3), cwd=w.repo)
        started = time.time()
        got, done = w.by_feature()
        took = time.time() - started
        check(not done.stderr.strip(), "stderr: " + done.stderr[:120])
        for ran in ("fsmonitor-ran", "pager-ran", "ssh-ran", "gpg-ran", "diff-ran", "trailer-ran", "ran-locally"):
            check(not os.path.exists(w.dir + "/" + ran), "a program from a repository's config ran: " + ran)
        check(PLANTED.encode() not in open(w.home + "/.cache/caimander/state.db", "rb").read(), "junk repo text kept")
        print("note: .git symlink / .git file / FIFO .git run took %.1fs; outside repo %s" % (
            took, "WAS read" if "outside-card" in got else "not used"))
        if took >= 20 and os.getloadavg()[0] > 20:
            print("note: the run took %.0fs on a busy machine (load %.0f), not judged" % (took, os.getloadavg()[0]))
        else:
            check(took < 20, "hostile repositories made the update slow: %.0fs (load %.0f)" % (took, os.getloadavg()[0]))
        # more hanging repositories: time grows with how many there are
        for i in range(3):
            os.makedirs(w.work + "/hang%d" % i)
            os.mkfifo(w.work + "/hang%d/.git" % i)
        w.forget_commits()
        started = time.time()
        w.by_feature()
        print("note: with 3 more FIFO .git directories the update took %.1fs" % (time.time() - started))
    finally:
        w.close()


def fake_git(name, script, scenario):
    w = World()
    try:
        w.tokens(("a", 3, 4))
        w.commit(1, "[real-card] x")
        put(w.dir + "/fake/git", ("#!/bin/sh\n" + script).encode())
        os.chmod(w.dir + "/fake/git", 0o755)
        started = time.time()
        got, done = w.by_feature(env={"PATH": w.dir + "/fake:" + os.environ["PATH"]})
        took = time.time() - started
        check(got == {None: 4}, "%s: tokens lost or misplaced: %r" % (name, got))
        check(not done.stderr.strip() and "Traceback" not in done.stderr, "%s: stderr %r" % (name, done.stderr[:100]))
        check(took < 30 or os.getloadavg()[0] > 20, "%s took %.0fs (load %.0f)" % (name, took, os.getloadavg()[0]))
        check(w.run("render").returncode == 0, name + ": render failed")
        print("note: %s: %.1fs" % (name, took))
    finally:
        w.close()


def many_hanging():
    w = World()
    try:
        w.tokens(("a", 3, 4))
        for i in range(4):
            os.makedirs(w.work + "/r%d/.git" % i)
        # the fake git writes the second it was started at: the round's time limit is a wall-clock one, so the moment of the last
        # start does not depend on how busy the machine is (the total time of the run does)
        put(w.dir + "/fake/git", ("#!/bin/sh\ndate +%%s >> %s/starts\nsleep 600\n" % w.dir).encode())
        os.chmod(w.dir + "/fake/git", 0o755)
        started = time.time()
        w.by_feature(env={"PATH": w.dir + "/fake:" + os.environ["PATH"]})
        took = time.time() - started
        stamps = [int(x) for x in open(w.dir + "/starts").read().split()] if os.path.exists(w.dir + "/starts") else []
        span = max(stamps) - min(stamps) if stamps else 0
        load = os.getloadavg()[0]
        print("note: 5 repositories whose git hangs: update took %.0fs, git was started over %d s (5 s each, 10 s for the round), load %.0f" % (took, span, load))
        # without the round's limit the four would be asked one after the other, 5 s each: the last start is 15 s after the first
        check(stamps and span < 13, "5 hanging repositories: git was started over %d s, the round limit did not hold" % span)
        if took >= 20:
            if load > 20:
                print("note: the run took %.0fs on a busy machine (load %.0f); the round limit held (git started over %d s)" % (took, load, span))
            else:
                check(False, "5 hanging repositories: %.0fs on a machine with load %.0f" % (took, load))
    finally:
        w.close()


FAKES = (("git hangs", "sleep 600\n"), ("huge output", "yes 1234567890abcdef | head -c 5000000\n"),
         ("git fails", "echo '%s secret path' >&2; exit 3\n" % PLANTED), ("binary garbage", "head -c 100000 /dev/urandom\n"),
         ("rev-parse wrong", "echo ../../../../etc\n"),
         ("many lines", "i=0; while [ $i -lt 20000 ]; do printf '1700000000\\037demo-dev\\037[x] y\\n'; i=$((i+1)); done\n"))

# Every scenario makes its own temporary HOME, so they run side by side: the slow ones (a git that never
# answers) wait for their time limit at the same time instead of one after the other.
with ThreadPoolExecutor(12) as pool:
    jobs = [pool.submit(f) for f in (attribution, key_like_ids, privacy, weird_trailers, hostile_repos, many_hanging)]
    jobs += [pool.submit(fake_git, name, script, None) for name, script in FAKES]
    for job in jobs:
        job.result()
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
