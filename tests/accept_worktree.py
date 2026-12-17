#!/usr/bin/env python3
"""Acceptance for git worktrees in the guard (SPEC 11, "paths"): real `git worktree add`, real scan, real Codex hook.

A Codex session has no status file; it is held to the project of the folder it works in. A worktree is such a folder.
The scan (render) lists the worktrees of the repositories at or directly under a project directory; the hook reads no
.git file. The ledger (report --week --json) and the hook must say the same project for the same folder.
Temporary HOME, made-up names, nothing from the real ~/.codex. One time zone per process: QA_ZONE or TZ; with neither, both run.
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
ZONES = ("Asia/Taipei", "UTC")
failures = []
zone = os.environ.get("QA_ZONE") or os.environ.get("TZ") or ""
GIT = ["git", "-c", "user.name=demo", "-c", "user.email=demo" + chr(64) + "example.invalid", "-c", "commit.gpgsign=false"]


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL [%s] %s" % (zone, what), flush=True)


def sub(cmd, timeout=60, stdin=b"", **kw):
    try:
        done = subprocess.run(cmd, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, **kw)
        return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        check(False, "timeout after %ds: %s" % (timeout, " ".join(str(c) for c in cmd[:5])[:100]))
        return 124, "", "timeout"


def put(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())
    os.chmod(path, mode)


def verdict(done):
    code, out, err = done
    if "Traceback" in out + err:
        return "crash"
    if not out.strip():
        return "allow" if code == 0 and not err.strip() else "crash"
    try:
        doc = json.loads(out)
    except ValueError:
        return "odd"
    inner = doc.get("hookSpecificOutput") if isinstance(doc, dict) else None
    if isinstance(inner, dict) and inner.get("permissionDecision") == "deny":
        return "deny"
    if isinstance(doc, dict) and doc.get("decision") == "block":
        return "deny"
    return "other"


class World:
    """acme is the directory work/acme (budget 1 token: always over), other is work/other (budget so big it never is)."""

    def __init__(self, acme_paths=None):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.home = self.dir + "/home"
        self.acme = self.home + "/work/acme"
        self.other = self.home + "/work/other"
        os.makedirs(self.acme)
        os.makedirs(self.other)
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "LANG": "en_US.UTF-8", "TZ": zone,
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        put(self.home + "/.config/caimander/config.json", {
            "herdr": False, "status_dirs": [], "guard": {"enabled": True},
            "projects": {"acme": {"paths": acme_paths or [self.acme]}, "other": {"paths": [self.other]}},
            "budgets": {"acme": {"weekly_tokens": 1}, "other": {"weekly_tokens": 10 ** 12}}})
        self.n = 0
        self.sessions = {}       # cwd -> tokens
        self.limits_path = self.home + "/.cache/caimander/guard-limits.json"

    def git(self, repo, *args):
        code, out, err = sub(GIT + ["-C", repo] + list(args), 60, b"", env=self.env)
        check(code == 0, "git %s: %s" % (" ".join(args)[:60], err.strip()[:120]))
        return out

    def repo(self, path):
        os.makedirs(path)
        self.git(path, "init", "-q")
        self.git(path, "commit", "-q", "--allow-empty", "-m", "first")
        return path

    def worktree(self, repo, path):
        self.git(repo, "worktree", "add", "-q", "-f", "--detach", path)
        return path

    def session(self, cwd):
        """A Codex session that worked in cwd; its tokens are 100 * 2^n, so the sum of any set of them says which are in it."""
        self.n += 1
        tokens = 100 * 2 ** self.n
        id = "00000000-0000-0000-0000-%012d" % self.n
        when = (datetime.now(timezone.utc) - timedelta(seconds=30 + self.n)).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines = [{"type": "session_meta", "timestamp": when, "payload": {"id": id, "cwd": cwd}},
                 {"type": "turn_context", "payload": {"model": "gpt-demo"}},
                 {"type": "event_msg", "timestamp": when, "payload": {"type": "token_count", "info": {
                     "last_token_usage": {"input_tokens": tokens, "cached_input_tokens": 0, "output_tokens": 0},
                     "total_token_usage": {"input_tokens": tokens + self.n}}}}]
        path = "%s/.codex/sessions/2026/12/18/rollout-t-%s.jsonl" % (self.home, id)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            for line in lines:
                f.write(json.dumps(line, separators=(",", ":")).encode() + b"\n")
        self.sessions[cwd] = tokens
        return tokens

    def scan(self):
        code, out, err = sub(CLI + ["render"], 90, b"", cwd=ROOT, env=self.env)
        check(code == 0, "render: %r" % err[:200])

    def ledger(self):
        """{project: tokens} of this week, as the report says it."""
        code, out, err = sub(CLI + ["report", "--week", "--json"], 90, b"", cwd=ROOT, env=self.env)
        check(code == 0, "report: %r" % err[:200])
        return {p["name"]: p["used"] for p in json.loads(out)["projects"]}

    def quality(self, *command):
        code, out, err = sub(CLI + list(command), 90, b"", cwd=ROOT, env=self.env)
        check(code == 0, "%s: %r" % (" ".join(command), err[:200]))
        return json.loads(out)["quality"]

    def listed(self):
        with open(self.limits_path) as f:
            return json.load(f)["paths"]

    def hook(self, cwd, event="PreToolUse"):
        doc = {"session_id": "cx-new", "turn_id": "t1", "transcript_path": None, "cwd": cwd, "hook_event_name": event, "model": "gpt-demo",
               "permission_mode": "default", "tool_name": "shell", "tool_use_id": "call_1", "tool_input": {"command": ["bash", "-lc", "ls"]}}
        if event == "UserPromptSubmit":
            doc = {k: v for k, v in doc.items() if k not in ("tool_name", "tool_use_id", "tool_input")}
            doc["prompt"] = "hello"
        started = time.time()
        got = sub(CLI + ["guard", "codex"], 25, json.dumps(doc).encode(), cwd=ROOT, env=self.env)
        return verdict(got), time.time() - started

    def judge(self, expect, what):
        """expect: {cwd: project or None}. The ledger's projects and the hook's answers must be those, and agree."""
        want = {"acme": 0, "other": 0}
        for cwd, project in expect.items():
            if project:
                want[project] += self.sessions[cwd]
        got = self.ledger()
        check({"acme": got.get("acme", 0), "other": got.get("other", 0)} == want, "%s: ledger %r, wanted %r" % (what, got, want))
        for cwd, project in expect.items():
            answer, took = self.hook(cwd)
            check(answer == ("deny" if project == "acme" else "allow"), "%s: hook in %s: %s (the project is %s)" % (
                what, cwd.replace(self.home, "~"), answer, project))
            check(took < 20, "%s: the hook took %.1f s" % (what, took))

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def outside_and_inside():
    w = World()
    try:
        repo = w.repo(w.acme + "/repo")
        out = w.worktree(repo, w.home + "/elsewhere/wt-out")          # not in any project
        inside = w.worktree(repo, w.other + "/wt-in")                  # lies in the other project's folder
        under = w.worktree(repo, w.acme + "/wt-under")                 # lies in its own project's folder
        for cwd in (repo, out, inside, under):
            w.session(cwd)
        w.session(out + "/")                                           # the same folder, written with a slash
        w.scan()
        paths = w.listed()
        check(len(paths) == 3, "paths: acme, other and the worktree outside (the two inside a project folder are decided by that folder): %r" % (paths,))
        w.judge({repo: "acme", out: "acme", inside: "other", under: "acme", out + "/": "acme"}, "worktrees")
        for command in (("report", "--week", "--json"), ("board", "--json")):
            check(w.quality(*command).get("worktrees_truncated") == 0, "%s: worktrees_truncated is not 0 when all fit" % command[0])
        # below a worktree, a folder not made yet, and a link to it: the same project
        os.makedirs(out + "/src/deep")
        os.symlink(out, w.home + "/link-to-wt")
        for cwd in (out + "/src/deep", out + "/not/made/yet", w.home + "/link-to-wt/src", w.home + "//elsewhere/wt-out/../wt-out"):
            answer, _ = w.hook(cwd)
            check(answer == "deny", "inside the worktree (%s): %s" % (cwd.replace(w.home, "~"), answer))
        answer, _ = w.hook(w.home + "/elsewhere")
        check(answer == "allow", "the folder the worktree lies in is not the project: %s" % answer)
        answer, _ = w.hook(inside + "/src")
        check(answer == "allow", "a folder in the worktree that lies in the other project: %s" % answer)
        # the prompt, too
        check(w.hook(out, "UserPromptSubmit")[0] == "deny", "prompt in the worktree is not held")
    finally:
        w.close()


def same_folder_as_repo():
    # the project directory is the repository itself; its worktree is outside; and a repository two levels down is not looked at
    w = World()
    try:
        repo = w.repo(w.home + "/work/acme-repo")
        put(w.home + "/.config/caimander/config.json", {
            "herdr": False, "status_dirs": [], "guard": {"enabled": True},
            "projects": {"acme": {"paths": [repo]}, "other": {"paths": [w.other]}},
            "budgets": {"acme": {"weekly_tokens": 1}, "other": {"weekly_tokens": 10 ** 12}}})
        wt = w.worktree(repo, w.home + "/elsewhere/wt-a")
        deep = w.repo(w.other + "/a/b/deep-repo")                      # two levels below a project directory
        deep_wt = w.worktree(deep, w.home + "/elsewhere/wt-deep")
        for cwd in (repo, wt, deep, deep_wt):
            w.session(cwd)
        w.scan()
        w.judge({repo: "acme", wt: "acme", deep: "other", deep_wt: None}, "the project directory is the repository")
    finally:
        w.close()


def git_file_gone():
    w = World()
    try:
        repo = w.repo(w.acme + "/repo")
        wt = w.worktree(repo, w.home + "/elsewhere/wt1")
        w.session(wt)
        w.scan()
        # the .git file is taken away AFTER the scan: the hook never read it, so it still knows the folder
        os.remove(wt + "/.git")
        w.judge({wt: "acme"}, "no .git file, before the next scan")
        # the .git file is a pipe that nobody writes to: nothing may wait for it
        put(wt + "/x", b"")
        os.mkfifo(wt + "/.git")
        answer, took = w.hook(wt + "/x")
        check(answer == "deny" and took < 20, ".git as a pipe: %s in %.1f s" % (answer, took))
        # the next scan finds a worktree that does not check out any more: it is no longer listed
        w.scan()
        check(len(w.listed()) == 2, "the scan after the .git file was lost still lists the worktree: %r" % (w.listed(),))
        os.remove(wt + "/.git")
        old = w.sessions[wt]
        new = w.session(wt)
        ledger = w.ledger()
        check(ledger.get("acme", 0) == old and ledger.get("other", 0) == 0, "no .git file, after the next scan: the new session is no project: %r (old %d, new %d)" % (ledger, old, new))
        check(w.hook(wt)[0] == "allow", "no .git file, after the next scan: held")
    finally:
        w.close()


def pruned():
    w = World()
    try:
        repo = w.repo(w.acme + "/repo")
        wt = w.worktree(repo, w.home + "/elsewhere/wt1")
        keep = w.worktree(repo, w.home + "/elsewhere/wt-keep")
        w.session(wt)
        w.session(keep)
        w.scan()
        w.judge({wt: "acme", keep: "acme"}, "before prune")
        shutil.rmtree(wt)
        w.git(repo, "worktree", "prune")
        check(not os.path.exists(repo + "/.git/worktrees/wt1"), "git did not prune")
        os.makedirs(wt)                                                   # another folder with the same name
        w.session(wt)
        answer, _ = w.hook(wt)
        # the old list is not renewed yet: the folder is a new one (another inode), so it is not the project either way
        check(answer == "allow", "a new folder where a pruned worktree was, before the scan: %s" % answer)
        w.scan()
        paths = w.listed()
        check(len(paths) == 3, "after prune and scan the list is acme, other and the one worktree: %r" % (paths,))
        ledger = w.ledger()
        check(ledger.get("acme", 0) == w.sessions[keep] + 0 or ledger.get("acme", 0) >= w.sessions[keep],
              "the ledger keeps the old sessions: %r" % ledger)
        answer, _ = w.hook(wt)
        check(answer == "allow", "a pruned worktree is no project: %s" % answer)
        answer, _ = w.hook(keep)
        check(answer == "deny", "the other worktree is still held: %s" % answer)
        # the folder is gone and not pruned yet: its administrative folder is still there, but it checks out nowhere
        shutil.rmtree(keep)
        w.scan()
        check(len(w.listed()) == 2, "a worktree whose folder is gone is listed: %r" % (w.listed(),))
        # a worktree made again at the same place is a new one
        w.session(repo)
        again = w.worktree(repo, keep)
        w.scan()
        check(len(w.listed()) == 3, "the worktree made again at the same place: %r" % (w.listed(),))
        check(w.hook(again)[0] == "deny", "worktree made again at the same place is not held")
    finally:
        w.close()


def new_worktree():
    w = World()
    try:
        repo = w.repo(w.acme + "/repo")
        first = w.worktree(repo, w.home + "/elsewhere/wt1")
        w.session(first)
        w.scan()
        # made after the scan
        fresh = w.worktree(repo, w.home + "/elsewhere/wt-new")
        w.session(fresh)
        check(w.hook(fresh)[0] == "allow", "a worktree made after the scan is held before the next scan")
        check(w.hook(first)[0] == "deny", "the worktree of the scan is held")
        # the scan above ran the ledger too (report scans); so the new worktree is known to both from this moment
        w.scan()
        w.judge({first: "acme", fresh: "acme"}, "after the next scan")
        # a worktree removed with git: gone after the scan
        w.git(repo, "worktree", "remove", "--force", fresh)
        w.scan()
        os.makedirs(fresh)
        check(w.hook(fresh)[0] == "allow", "a worktree removed with git is no project")
    finally:
        w.close()


def forged_and_foreign():
    w = World()
    try:
        repo = w.repo(w.acme + "/repo")
        real = w.worktree(repo, w.home + "/elsewhere/wt-real")
        # a worktree of a repository that is not in any project is not listed
        stranger = w.repo(w.home + "/stranger")
        foreign = w.worktree(stranger, w.home + "/elsewhere/wt-foreign")
        # two small files anyone can write: the administrative folder claims a folder, the folder does not say so
        claimed = w.home + "/elsewhere/claimed"
        os.makedirs(claimed)
        admin = repo + "/.git/worktrees/claimed"
        put(admin + "/gitdir", (claimed + "/.git\n").encode())
        put(admin + "/commondir", b"../..\n")
        # the folder says so, the administrative folder of another repository does not know it
        liar = w.home + "/elsewhere/liar"
        os.makedirs(liar)
        put(liar + "/.git", ("gitdir: " + repo + "/.git/worktrees/liar\n").encode())
        # a link in place of the administrative folder, aimed at a real one
        os.symlink(repo + "/.git/worktrees/wt-real", repo + "/.git/worktrees/linked")
        # a .git that is a link instead of a folder: that repository is not looked at
        linked_repo = w.acme + "/linked-repo"
        os.makedirs(linked_repo)
        os.symlink(stranger + "/.git", linked_repo + "/.git")      # the stranger's worktrees must not come in through it
        # the administrative folder is right and the worktree says so, but its commondir leads to another repository
        wrong = w.home + "/elsewhere/wrong-common"
        os.makedirs(wrong)
        admin = repo + "/.git/worktrees/wrong-common"
        put(admin + "/gitdir", (wrong + "/.git\n").encode())
        put(admin + "/commondir", ("../../../../stranger/.git\n").encode())
        put(wrong + "/.git", ("gitdir: " + admin + "\n").encode())
        # the worktree's .git is a link to a file that says the right thing
        via_link = w.home + "/elsewhere/via-link"
        os.makedirs(via_link)
        admin = repo + "/.git/worktrees/via-link"
        put(admin + "/gitdir", (via_link + "/.git\n").encode())
        put(admin + "/commondir", b"../..\n")
        put(w.home + "/elsewhere/gitfile", ("gitdir: " + admin + "\n").encode())
        os.symlink(w.home + "/elsewhere/gitfile", via_link + "/.git")
        for cwd in (real, foreign, claimed, liar, stranger, wrong, via_link):
            w.session(cwd)
        w.scan()
        w.judge({real: "acme", foreign: None, claimed: None, liar: None, stranger: None, wrong: None, via_link: None}, "forged and foreign")
        check(len(w.listed()) == 3, "forged or foreign worktrees are listed: %r" % (w.listed(),))
    finally:
        w.close()


def many():
    w = World()
    try:
        repo = w.repo(w.acme + "/repo")
        w.session(repo)
        tops = [w.worktree(repo, w.home + "/elsewhere/wt%03d" % i) for i in range(102)]
        w.scan()
        paths = w.listed()
        # at most 100 worktrees of one repository are listed (and acme, other): the names are taken in order
        check(len(paths) == 102, "100 worktrees and the two project directories: %d" % len(paths))
        check(w.hook(tops[0])[0] == "deny" and w.hook(tops[99])[0] == "deny", "the first 100 are held")
        check(w.hook(tops[101])[0] == "allow", "the 102nd is not listed, so not held")
    finally:
        w.close()


def two_projects_one_repo_each():
    # the worktree of a repository belongs to the project of that repository, not to the one that has the biggest budget
    w = World()
    try:
        a = w.repo(w.acme + "/repo-a")
        b = w.repo(w.other + "/repo-b")
        wa = w.worktree(a, w.home + "/elsewhere/wt-a")
        wb = w.worktree(b, w.home + "/elsewhere/wt-b")
        for cwd in (wa, wb):
            w.session(cwd)
        w.scan()
        w.judge({wa: "acme", wb: "other"}, "one repository in each project")
    finally:
        w.close()


def git_above_and_home():
    # W1: a .git above a project directory, or the one of the home directory, brings no worktree in
    w = World()
    try:
        w.git(w.home, "init", "-q")
        w.git(w.home, "commit", "-q", "--allow-empty", "-m", "first")
        wt = w.worktree(w.home, w.dir + "/elsewhere/wt-of-home")
        w.session(wt)
        w.session(w.acme)
        w.scan()
        w.judge({wt: None, w.acme: "acme"}, "HOME is a repository")
        check(len(w.listed()) == 2, "a worktree of the repository at HOME is listed: %r" % (w.listed(),))
        # the project directory is HOME itself
        put(w.home + "/.config/caimander/config.json", {
            "herdr": False, "status_dirs": [], "guard": {"enabled": True}, "projects": {"acme": {"paths": [w.home]}, "other": {"paths": [w.other]}},
            "budgets": {"acme": {"weekly_tokens": 1}, "other": {"weekly_tokens": 10 ** 12}}})
        w.scan()
        check(len(w.listed()) == 2, "the project directory is HOME, which is a repository: %r" % (w.listed(),))
        check(w.hook(wt)[0] == "allow", "a worktree of the repository at HOME is held")
    finally:
        w.close()
    w = World()
    try:
        # the repository is above the project directory: its worktrees are not the project's
        w.git(w.home + "/work", "init", "-q")
        w.git(w.home + "/work", "commit", "-q", "--allow-empty", "-m", "first")
        wt = w.worktree(w.home + "/work", w.dir + "/elsewhere/wt-above")
        w.session(wt)
        w.session(w.acme)
        w.scan()
        w.judge({wt: None, w.acme: "acme"}, "the repository is above the project directory")
        check(len(w.listed()) == 2, "a worktree of a repository above the project directory is listed: %r" % (w.listed(),))
    finally:
        w.close()


def cap_per_project():
    # W2: at most 100 worktrees for a project, over all its repositories
    w = World()
    try:
        one, two = w.repo(w.acme + "/repo-one"), w.repo(w.acme + "/repo-two")
        w.session(one)
        tops = [w.worktree(one, w.home + "/elsewhere/a%03d" % i) for i in range(51)] + [w.worktree(two, w.home + "/elsewhere/b%03d" % i) for i in range(51)]
        w.scan()
        check(len(w.listed()) == 102, "100 worktrees of the project and its two directories: %d" % len(w.listed()))
        held = [w.hook(t)[0] == "deny" for t in tops]
        check(sum(held) == 100, "worktrees held: %d of 102" % sum(held))
        for command in (("report", "--week", "--json"), ("board", "--json")):
            check(w.quality(*command).get("worktrees_truncated") == 2, "%s: worktrees_truncated is %r, wanted 2" % (command[0], w.quality(*command).get("worktrees_truncated")))
        code, html, err = sub(CLI + ["render"], 90, b"", cwd=ROOT, env=w.env)
        check("2 git worktrees were not listed" in html, "the board has no note about the 2 worktrees that did not fit")
        # four fewer: 98 are left, no note and the count is back to 0
        for top in tops[:4]:
            w.git(one, "worktree", "remove", "--force", top)
        w.scan()
        check(w.quality("report", "--week", "--json").get("worktrees_truncated") == 0, "after 4 worktrees are gone, 98 are left: worktrees_truncated is not 0")
    finally:
        w.close()


def repos_among_many_folders():
    # W3: a project directory with many folders that are no repository: the repositories are still found
    w = World()
    try:
        for i in range(250):
            os.makedirs(w.acme + "/a%03d" % i)
        repo = w.repo(w.acme + "/z-repo")                               # sorts after the 250 plain folders
        wt = w.worktree(repo, w.home + "/elsewhere/wt-z")
        w.session(repo)
        w.session(wt)
        w.scan()
        w.judge({repo: "acme", wt: "acme"}, "a repository after 250 plain folders")
    finally:
        w.close()


def top_is_home_or_above():
    # a worktree whose top is HOME or a folder above a project directory would make every folder in it that project
    for name, top_of, spell in (("home", lambda w: w.home, str), ("above", lambda w: w.home + "/work", str), ("root", lambda w: "/", str),
                                ("home, other case", lambda w: w.home, str.swapcase), ("above, other case", lambda w: w.home + "/work", str.swapcase)):
        w = World()
        try:
            repo = w.repo(w.acme + "/repo")
            top = top_of(w)
            if top == "/":
                continue                                              # not made: the scan reads no file at the root
            admin = repo + "/.git/worktrees/big"
            put(admin + "/gitdir", (spell(top) + "/.git\n").encode())   # on a disk that ignores case this is the same folder
            put(admin + "/commondir", b"../..\n")
            put(top + "/.git", ("gitdir: " + admin + "\n").encode())
            os.makedirs(w.home + "/work/misc", exist_ok=True)
            os.makedirs(w.home + "/misc", exist_ok=True)
            w.session(repo)
            w.session(w.home + "/misc")
            w.session(w.home + "/work/misc")
            w.session(w.other)
            w.scan()
            w.judge({repo: "acme", w.home + "/misc": None, w.home + "/work/misc": None, w.other: "other"}, "a worktree at %s" % name)
            check(len(w.listed()) == 2, "a worktree whose top is %s is listed: %r" % (name, w.listed()))
        finally:
            w.close()


def run_all():
    for test in (outside_and_inside, same_folder_as_repo, git_file_gone, pruned, new_worktree, forged_and_foreign, many, two_projects_one_repo_each,
                 git_above_and_home, cap_per_project, repos_among_many_folders,
                 top_is_home_or_above):
        try:
            test()
        except Exception as error:  # a test that breaks is a failure, not the end of the others
            check(False, "%s broke: %s: %s" % (test.__name__, type(error).__name__, error))


if __name__ == "__main__":
    if zone:
        run_all()
        print("%d failure(s)" % len(failures))
        sys.exit(1 if failures else 0)
    procs = [subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__)], env=dict(os.environ, QA_ZONE=z)) for z in ZONES]
    sys.exit(max(p.wait() for p in procs))
