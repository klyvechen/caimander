"""Skill use acceptance (SPEC 7.1), through the real CLI and board pages.

python3 -B tests/accept_skills.py [repo root]. Temporary HOME, made-up names and logs only.
Runs everything twice: TZ=Asia/Taipei and TZ=UTC. The upgrade check needs git history (OLD).
"""
import glob
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
OLD = "d68e1fc"  # the last commit without skill counting
PLANTED = "XQ7PLANTED"  # conversation text: must not reach the ledger, cache, pages or output
TITLE = {"en": "Skills each card used", "zh-Hant": "每張卡用到的 skill"}
UNASSIGNED = "Unassigned"
ZONES = {"Asia/Taipei": timezone(timedelta(hours=8)), "UTC": timezone.utc}
H = 3600
MAIL = "demo" + "@" + "example.com"
failures = []
zone = "UTC"


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL [%s] %s" % (zone, what))


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class World:
    def __init__(self, config=None):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.home = self.dir + "/home"
        self.repo = self.home + "/work/" + PLANTED + "-repo"
        self.log = self.home + "/.claude/projects/p/s1.jsonl"
        self.now = time.time()
        os.makedirs(self.repo)
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8", "TZ": zone,
                    "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
        self.cfg(config or {})
        self.status(48, [("oauth", "doing"), ("login-page", "todo")])
        self.raw({"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"})

    def cfg(self, extra):
        put(self.home + "/.config/caimander/config.json",
            dict({"herdr": False, "projects": {"acme": {"paths": [self.home + "/work"]}}}, **extra))

    def status(self, hours_ago, tasks):
        put(self.home + "/.caimander/status/demo-dev.json", {
            "csf": 0, "agent": "demo-dev", "project": "acme", "updated": iso(self.now - hours_ago * H)[:-5] + "Z",
            "tasks": [{"id": i, "title": "Card " + i, "status": s} for i, s in tasks]})

    def raw(self, *lines, path=None):
        path = path or self.log
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "ab") as f:
            for line in lines:
                if not isinstance(line, bytes):
                    line = json.dumps(line, separators=(",", ":"), ensure_ascii=False).encode()
                f.write(line + b"\n")

    def line(self, kind, hours=1, at=None, branch="main", **fields):
        return dict({"type": kind, "sessionId": "s1", "timestamp": iso(at or self.now - hours * H),
                     "cwd": self.repo, "gitBranch": branch, "extra": PLANTED + "-extra",
                     "toolUseResult": PLANTED + "-result"}, **fields)

    def call(self, ident, *skills, **kw):
        """An assistant response with token numbers and one Skill call per name."""
        blocks = [{"type": "text", "text": PLANTED + "-text"}]
        blocks += [{"type": "tool_use", "id": "toolu_%s_%d" % (ident, n), "name": "Skill",
                    "input": {"skill": s, "args": PLANTED + "-args"}} for n, s in enumerate(skills)]
        return self.line("assistant", message={"id": "msg_" + ident, "model": "claude-demo", "content": blocks,
                                               "usage": {"input_tokens": 10, "output_tokens": 7}}, **kw)

    def user(self, ident, content, **kw):
        return self.line("user", uuid=ident, message={"role": "user", "content": content}, **kw)

    def command(self, ident, name, **kw):
        return self.user(ident, "<command-message>%s</command-message>\n<command-name>/%s</command-name>\n"
                         "<command-args>%s-cmdargs</command-args>" % (name, name, PLANTED), **kw)

    def run(self, *args, root=ROOT, env=None):
        return subprocess.run([sys.executable, "-m", "caimander"] + list(args), cwd=root,
                              env=dict(self.env, **(env or {})), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=120)

    def usage(self, root=ROOT):
        """Update the ledger; the parsed `usage --json`."""
        done = self.run("usage", "--json", root=root)
        check(done.returncode == 0 and not done.stderr, "usage: %d %r" % (done.returncode, done.stderr[:200]))
        self.json = done.stdout
        return json.loads(done.stdout or '{"rows": []}')

    def db(self, sql, *args):
        con = sqlite3.connect(self.home + "/.cache/caimander/state.db")
        with con:
            rows = con.execute(sql, args).fetchall()
        con.close()
        return rows

    def uses(self):
        """{(card, skill): count} in the ledger."""
        out = {}
        for key in self.db("SELECT feature, skill FROM skill_uses"):
            out[key] = out.get(key, 0) + 1
        return out

    def pages(self):
        """(overview, project page) as the server sends them."""
        proc = subprocess.Popen([sys.executable, "-m", "caimander", "serve", "--port", "0"], cwd=ROOT, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True)
        try:
            port = int(re.search(r"127\.0\.0\.1:(\d+)", proc.stdout.readline()).group(1))
            with open(self.home + "/.config/caimander/token") as f:
                base = "http://127.0.0.1:%d/b/%s/" % (port, f.read().strip())
            return tuple(urllib.request.urlopen(base + p, timeout=60).read().decode() for p in ("", "p/acme"))
        finally:
            proc.terminate()
            proc.communicate(timeout=10)

    def everything(self, *pages):
        """Every byte caimander wrote or printed, by name."""
        out = {"page %d" % i: p.encode() for i, p in enumerate(pages)}
        out["usage --json"] = self.json.encode()
        done = self.run("render")
        out["render"], out["render stderr"] = done.stdout.encode(), done.stderr.encode()
        for path in glob.glob(self.home + "/.cache/**", recursive=True):
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    out[os.path.basename(path)] = f.read()
                check(os.stat(path).st_mode & 0o077 == 0, os.path.basename(path) + " readable by others")
        return out

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def table(page, lang="en"):
    """{card cell: {shown name: count}}, or None when the page has no skill table."""
    at = page.find(TITLE[lang])
    if at < 0:
        check('class="sk"' not in page, "skill rows without the table title")
        return None
    out = {}
    for head, items in re.findall(r'<th scope="row">([^<]*)</th><td><ul class="sk">(.*?)</ul>', page[at:]):
        out[head] = {name: int(n) for name, n in re.findall(r"<li>(.*?) <b>(\d+)</b></li>", items)}
    return out


def sources():
    w = World()
    try:
        w.raw(w.call("m1", "ponytail:ponytail"), w.call("m2", "commit", "commit"),
              w.command("u1", "commit"), w.command("u2", "review.v2_x-y"),
              w.user("u3", [{"type": "text", "text": "<command-name>/in-list</command-name>"}]))
        # commands of Claude Code itself
        for n, name in enumerate(("clear", "compact", "model", "resume", "exit", "config", "help", "mcp")):
            w.raw(w.command("b%d" % n, name))
        # text of a tool result, in its three shapes, and an assistant that only talks about commands
        tag = "<command-name>/from-result</command-name>"
        w.raw(w.user("t1", [{"type": "tool_result", "tool_use_id": "x", "content": tag}]),
              w.user("t2", [{"type": "tool_result", "content": [{"type": "text", "text": tag}]}]),
              w.line("user", uuid="t3", message={"role": "user", "content": "ran it"}, toolUseResult=tag),
              w.line("assistant", message={"id": "msg_t4", "model": "claude-demo", "usage": {"output_tokens": 1},
                                           "content": [{"type": "text", "text": tag},
                                                       {"type": "tool_use", "id": "toolu_b", "name": "Bash",
                                                        "input": {"skill": "from-bash", "command": tag}}]}))
        w.usage()
        got = w.uses()
        check(got == {("oauth", "ponytail:ponytail"): 1, ("oauth", "commit"): 3, ("oauth", "review.v2_x-y"): 1,
                      ("oauth", "in-list"): 1}, "two sources: %r" % got)
    finally:
        w.close()


def other_builtins():
    """SPEC 7.1: the tool's own commands "and the like" are not skills."""
    w = World()
    try:
        # built-in rows of code.claude.com/docs/en/commands (not the ones marked Skill or Workflow)
        names = ("skills", "tasks", "effort", "plan", "stats", "copy", "diff", "btw", "branch", "background",
                 "sandbox", "goal", "chrome", "keybindings", "remote-control", "voice", "workflows")
        w.raw(*[w.command("b%d" % n, name) for n, name in enumerate(names)])
        w.usage()
        got = sorted(s for _, s in w.uses())
        check(not got, "Claude Code's own commands counted as skills: %r" % got)
    finally:
        w.close()


def quoted_tag():
    """Not a failure by itself: a message that only quotes the tag was not a typed command."""
    w = World()
    try:
        w.raw(w.user("q1", "the log says <command-name>/quoted-skill</command-name>, why?"))
        w.usage()
        if w.uses():
            print("note [%s]: a <command-name> tag quoted inside typed text is counted: %r" % (zone, w.uses()))
    finally:
        w.close()


def bad_names():
    w = World()
    try:
        bad = ["", "x" * 65, "two words", "a<b", "a>b", 'a"b', "<img src=x onerror=alert(1)>", "a&b", "a'b", "a/b",
               "a\nb", "commit\n", " commit", "提交", "сommit", "a\x00b", "a‮b"]
        for n, name in enumerate(bad):
            w.raw(w.call("m%d" % n, name), w.command("u%d" % n, name))
        for n, value in enumerate((5, None, True, ["commit"], {"a": 1})):
            w.raw(w.call("v%d" % n, value))
        # broken lines must not stop the reader
        head = b'{"type":"user","sessionId":"s1","uuid":"z","timestamp":"2026-01-01T00:00:00Z",'
        w.raw(b'<command-name>/garbage</command-name> not json', head + b'"message":{"content":5},"x":"<command-name>"}',
              head + b'"message":[],"x":"<command-name>"}', b'["<command-name>"]',
              b'{"x":"<command-name>",' + b'"a":[' * 100000,
              w.line("assistant", message={"content": [{"type": "tool_use", "name": "Skill", "id": "toolu_q", "input": [1]}]}),
              w.command("no-time", "x", at=None) | {"timestamp": "yesterday"},
              w.command("future", "from-the-future", at=w.now + 2 * 86400))
        w.raw(w.call("ok", "x" * 64, "A.b_c:d-9"))
        w.usage()
        got = w.uses()
        check(got == {("oauth", "x" * 64): 1, ("oauth", "A.b_c:d-9"): 1}, "bad names kept: %r" % got)
    finally:
        w.close()


def shown_names():
    """Masking, and escaping even for a row somebody wrote into the ledger by hand."""
    w = World()
    try:
        secrets = ["sk-" + "abcdefgh12345678", "ghp_" + "abcdefgh12345678", "AKIA" + "ABCDEFGH12345678",
                   "0123456789abcdef" * 2 + "0123", "plugin:" + "Ab3" * 12]
        fine = ["anthropic-skills:docx", "ui-ux-pro-max:ui-ux-pro-max", "impeccable:impeccable"]
        w.raw(*[w.command("s%d" % n, s) for n, s in enumerate(secrets + fine)])
        w.status(48, [("oauth", "doing")])
        put(w.home + "/.caimander/status/demo-pm.json", {"csf": 0, "agent": "demo-pm", "project": "acme",
            "updated": iso(w.now)[:-5] + "Z", "tasks": [{"id": "x", "title": "<script>alert(1)</script>", "status": "todo"}]})
        w.raw(w.call("t", "for-x", branch="feat/x"))
        w.usage()
        day, at = datetime.fromtimestamp(w.now, ZONES[zone]).date().isoformat(), w.now
        w.db("INSERT INTO skill_uses VALUES ('hand','%s','demo-dev','acme','oauth','<b>hand</b>',?)" % day, at)
        overview, page = w.pages()
        rows = table(page) or {}
        names = set().union(*rows.values()) if rows else set()
        for s in secrets:
            check(s not in page and s not in overview, "key-like skill name shown: " + s[:10])
        for s in fine:
            check(s in names, "ordinary skill name not shown: " + s)
        check("&lt;b&gt;hand&lt;/b&gt;" in names and "<b>hand</b>" not in page, "skill name not escaped")
        check("<script>alert" not in page and "&lt;script&gt;" in "".join(rows), "card title not escaped: %r" % list(rows))
    finally:
        w.close()


def cards():
    w = World()
    try:
        w.raw(w.call("m1", "by-branch", branch="feat/login-page"), w.call("m2", "by-doing"),
              w.call("m3", "before", hours=72), w.command("u1", "typed", branch="feat/login-page"),
              w.command("u2", "typed-before", hours=72))
        w.usage()
        want = {("login-page", "by-branch"): 1, ("oauth", "by-doing"): 1, (None, "before"): 1,
                ("login-page", "typed"): 1, (None, "typed-before"): 1}
        check(w.uses() == want, "branch / doing / none: %r" % w.uses())
        rows = table(w.pages()[1])
        check(rows == {"Card login-page": {"by-branch": 1, "typed": 1}, "Card oauth": {"by-doing": 1},
                       UNASSIGNED: {"before": 1, "typed-before": 1}}, "page rows: %r" % rows)
        # two doing cards: none of them
        w.status(0.5, [("oauth", "doing"), ("login-page", "doing")])
        w.raw(w.call("m4", "two-doing", hours=0.1))
        w.usage()
        check(w.uses().get((None, "two-doing")) == 1, "two doing cards: %r" % w.uses())
        # a commit, made later, places what nothing else could; it takes nothing from the others
        env = dict(w.env, GIT_AUTHOR_NAME="demo", GIT_AUTHOR_EMAIL=MAIL,
                   GIT_COMMITTER_NAME="demo", GIT_COMMITTER_EMAIL=MAIL)
        for args in (["init", "-q", "-b", "main"],
                     ["-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m",
                      "[late-card] done\n\nAgent: demo-dev"]):
            subprocess.run(["git"] + args, cwd=w.repo, env=env, check=True)
        memo = json.loads(w.db("SELECT value FROM memo")[0][0])
        if "commits" in memo:
            memo["commits"]["at"] = 0  # the commit list is read at most every 5 minutes
            w.db("UPDATE memo SET value = ?", json.dumps(memo))
        w.usage()
        rows = table(w.pages()[1]) or {}
        # "before" is over 24 hours older than the commit, so it stays unassigned
        check(rows.get("late-card") == {"two-doing": 1} and rows.get(UNASSIGNED) == {"before": 1, "typed-before": 1}
              and rows.get("Card oauth") == {"by-doing": 1}, "commit later: %r" % rows)
    finally:
        w.close()
    # the same without any doing card: everything recent goes to the commit
    w = World()
    try:
        w.status(48, [])
        w.raw(w.call("m1", "a", hours=3), w.command("u1", "b", hours=2))
        w.usage()
        check((table(w.pages()[1]) or {}) == {UNASSIGNED: {"a": 1, "b": 1}}, "no card at all")
        env = dict(w.env, GIT_AUTHOR_NAME="demo", GIT_AUTHOR_EMAIL=MAIL,
                   GIT_COMMITTER_NAME="demo", GIT_COMMITTER_EMAIL=MAIL)
        subprocess.run(["git", "init", "-q"], cwd=w.repo, env=env, check=True)
        subprocess.run(["git", "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m",
                        "[late-card] done\n\nAgent: demo-dev"], cwd=w.repo, env=env, check=True)
        memo = json.loads(w.db("SELECT value FROM memo")[0][0])
        if "commits" in memo:
            memo["commits"]["at"] = 0
            w.db("UPDATE memo SET value = ?", json.dumps(memo))
        w.usage()
        rows = table(w.pages()[1])
        check(rows == {"late-card": {"a": 1, "b": 1}}, "backfill: %r" % rows)
    finally:
        w.close()


def window():
    """The last 7 local days, today included."""
    w = World()
    try:
        today = datetime.fromtimestamp(w.now, ZONES[zone]).replace(hour=0, minute=0, second=0, microsecond=0)
        first = (today - timedelta(days=6)).timestamp()
        w.raw(w.command("in", "first-minute", at=first + 60), w.command("out", "day-before", at=first - 60))
        w.usage()
        rows = table(w.pages()[1]) or {}
        names = sorted(n for row in rows.values() for n in row)
        check(names == ["first-minute"], "7 day window: %r" % names)
    finally:
        w.close()


def once():
    w = World()
    try:
        lines = [w.call("m1", "a"), w.command("u1", "b")]
        w.raw(*lines)
        w.usage()
        want = {("oauth", "a"): 1, ("oauth", "b"): 1}
        w.usage()
        check(w.uses() == want, "second run: %r" % w.uses())
        w.raw(*lines * 3)  # streamed again
        w.raw(*lines, path=w.home + "/.claude-other/projects/q/copy.jsonl")
        w.raw(*lines, path=w.home + "/.claude/projects/p/s1/subagents/agent.jsonl")
        w.usage()
        check(w.uses() == want, "same lines again: %r" % w.uses())
        with open(w.log, "rb") as f:
            old = f.read()
        os.remove(w.log)
        put(w.log, old)  # a new file: read from the start
        w.usage()
        check(w.uses() == want, "rewritten file: %r" % w.uses())
        w.raw(w.call("m2", "a"))
        w.usage()
        check(w.uses() == {("oauth", "a"): 2, ("oauth", "b"): 1}, "a new call: %r" % w.uses())
    finally:
        w.close()


def tokens(rows):
    return sorted(tuple(sorted((k, str(v)) for k, v in row.items())) for row in rows["rows"])


def upgrade():
    w = World()
    old = w.dir + "/old"
    try:
        tar = subprocess.run(["git", "-C", ROOT, "archive", OLD, "caimander"], stdout=subprocess.PIPE, check=True).stdout
        tarfile.open(fileobj=io.BytesIO(tar)).extractall(old)
        w.raw(w.call("m1", "a", hours=60), w.call("m2", "b"), w.command("u1", "c"))
        gone = w.home + "/.claude/projects/p/gone.jsonl"
        w.raw(w.call("g1", "gone"), path=gone)
        before = w.usage(root=old)
        check(before["rows"] and not w.db("SELECT 1 FROM sqlite_master WHERE name = 'skill_uses'"), "old ledger setup")
        os.remove(gone)  # its tokens are only in the ledger now
        after = w.usage()
        check(tokens(after) == tokens(before), "tokens changed by the upgrade: %r -> %r" % (before["rows"], after["rows"]))
        got = w.uses()
        check(got == {(None, "a"): 1, ("oauth", "b"): 1, ("oauth", "c"): 1}, "old lines after upgrade: %r" % got)
        w.db("DELETE FROM skill_uses")  # a second full read would bring them back
        w.usage()
        check(not w.uses(), "read from the start again: %r" % w.uses())
        check(tokens(w.usage()) == tokens(before), "tokens changed later")
    finally:
        w.close()


def settings():
    w = World()
    try:
        w.raw(w.call("m1", "a", "b", "b"), w.command("u1", "plugin:c"))
        w.usage()
        for value, want in (("all", {"a": 1, "b": 2, "plugin:c": 1}), (["b", "plugin:c"], {"b": 2, "plugin:c": 1}),
                            (["nothing"], None), ([], None), ("none", None)):
            w.cfg({"skills": value})
            overview, page = w.pages()
            got = table(page)
            check(got == (want and {"Card oauth": want}), "skills=%r: %r" % (value, got))
            check(TITLE["en"] not in overview and 'class="sk"' not in overview, "skill table on the overview")
            if want is None:
                check('class="sk"' not in page, "skills=%r leaves skill markup" % value)
        w.cfg({"skills": "none", "lang": "zh-Hant"})
        check(TITLE["zh-Hant"] not in w.pages()[1], "none, zh-Hant: table shown")
        w.cfg({"lang": "zh-Hant"})
        check(table(w.pages()[1], "zh-Hant") is not None, "zh-Hant table missing")
    finally:
        w.close()
    with ThreadPoolExecutor(8) as pool:  # a world for each bad value, so they run side by side
        for job in [pool.submit(bad_skills, bad) for bad in (
                "some", "ALL", "", 1, True, None, {"a": 1}, [1], [None], [["a"]], ["a b"], [""], ["<x>"],
                ["x" * 65], ["a"] * 201, ["ok", "no no"])]:
            job.result()


def bad_skills(bad):
    w = World()
    try:
        w.cfg({"skills": bad})
        for lang, message in (("en_US.UTF-8", "config: skills must be"), ("zh_TW.UTF-8", "config: skills 必須是")):
            for command in (("render",), ("usage", "--json"), ("serve", "--port", "0")):
                done = w.run(*command, env={"LANG": lang})
                check(done.returncode == 1 and message in done.stderr and "Traceback" not in done.stderr,
                      "skills=%.30r %s %s: %d %r" % (bad, lang, command[0], done.returncode, done.stderr[-120:]))
    finally:
        w.close()


def privacy():
    w = World()
    try:
        only = "zz-only-in-ledger"
        w.raw(w.call("m1", only), w.command("u1", only),
              w.user("u2", PLANTED + " " + "<command-name>/%s</command-name> " % only + PLANTED),
              w.line("user", uuid="u3", message={"role": "user", "content": [
                  {"type": "text", "text": PLANTED}, {"type": "tool_result", "content": PLANTED}]},
                  note="<command-name>"),
              branch_line(w))
        w.usage()
        columns = [r[1] for r in w.db("PRAGMA table_info(skill_uses)")]
        check(columns == ["id", "day", "agent", "project", "feature", "skill", "at"], "skill_uses columns: %r" % columns)
        pages = w.pages()
        for name, blob in w.everything(*pages).items():
            check(PLANTED.encode() not in blob, name + " holds conversation text or a path")
        for row in w.db("SELECT * FROM skill_uses"):
            check(PLANTED not in repr(row), "planted text in a skill row")
        check(only in pages[1], "setup: the name is not on the page")
        check(only not in w.json and "skill" not in w.json, "usage --json carries skills: " + w.json[:200])
        check(set(json.loads(w.json)) == {"rows", "invalid_lines", "truncated_files"}, "usage --json keys")
    finally:
        w.close()


def branch_line(w):
    return w.call("m9", "on-a-branch", branch="feat/" + PLANTED)


CASES = (sources, other_builtins, quoted_tag, bad_names, shown_names, cards, window, once, upgrade, settings, privacy)

ZONE_CASES = (shown_names, cards, window, once, upgrade)  # these depend on the local day or week


def run_cases():
    """Every case makes its own worlds, so they run side by side (one zone per process: zone is a global)."""
    def one(case):
        try:
            case()
        except Exception as error:
            check(False, "%s crashed: %r" % (case.__name__, error))
    # The others read no local day or week (names, settings, privacy): once, in the first zone.
    cases = CASES if zone == list(ZONES)[0] else [c for c in CASES if c in ZONE_CASES]
    with ThreadPoolExecutor(len(cases)) as pool:
        list(pool.map(one, cases))


if os.environ.get("QA_ZONE"):
    zone = os.environ["QA_ZONE"]
    run_cases()
    print("%d failure(s)" % len(failures))
    sys.exit(1 if failures else 0)
# the two zones are two processes at the same time
children = [subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), ROOT], env=dict(os.environ, QA_ZONE=z),
                             stdout=subprocess.PIPE, universal_newlines=True) for z in ZONES]
bad = 0
for child in children:
    out = child.communicate()[0]
    bad += child.returncode != 0
    print(out, end="")
sys.exit(1 if bad else 0)
