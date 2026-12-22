import glob
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from caimander import board, collect, config, i18n, usage
from caimander.sources.base import Unavailable
from caimander.usage import remote
from caimander.sources.base import AgentSnapshot

# Everything here is made up. SECRET stands for conversation text and paths.
SECRET = "PLANTED-CONVERSATION-TEXT"
NOW = datetime.fromisoformat("2026-12-11T22:40:00+08:00")
FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "bad", "usage")


def stamp(hours_ago=1):
    return (NOW - timedelta(hours=hours_ago)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def snap(agent="demo-dev", project="acme", *doing, machine="laptop", hours_ago=48):
    tasks = tuple({"id": i, "title": "Task " + i, "desc": "", "status": "doing"} for i in doing)
    return AgentSnapshot(machine, agent, project, tasks=tasks, updated=NOW - timedelta(hours=hours_ago))


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        env = mock.patch.dict(os.environ, HOME=self.home)
        env.start()
        self.addCleanup(env.stop)
        self.config = config.Config("laptop", (os.path.join(self.home, "status"),), {"acme": 1000}, False,
                                    project_paths=((self.home + "/" + SECRET, "acme"),))

    def append(self, path, *lines, raw=b""):
        path = os.path.join(self.home, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "ab") as f:
            for line in lines:
                f.write(json.dumps(line, separators=(",", ":")).encode() + b"\n")
            f.write(raw)

    def run_usage(self, *snaps):
        data = collect.Collected(list(snaps), (), 1, NOW)
        return data, usage.update(data, self.config)

    def rows(self):
        with open(os.path.join(self.home, ".cache/caimander/usage.json")) as f:
            return json.load(f)

    def assistant(self, message_id, out, session="s1", branch="main", hours_ago=1, **usage_fields):
        message_id = "msg_01Ab_" + message_id  # the real shape, with underscores
        counts = dict({"input_tokens": 10, "output_tokens": out, "cache_creation_input_tokens": 5,
                       "cache_read_input_tokens": 100}, **usage_fields)
        return {"type": "assistant", "sessionId": session, "timestamp": stamp(hours_ago),
                "cwd": self.home + "/" + SECRET, "gitBranch": branch, "toolUseResult": SECRET,
                "message": {"id": message_id, "model": "claude-x", "usage": counts,
                            "content": [{"type": "text", "text": SECRET}]}}


class MemoShapeTest(Case):
    """The board of a serve that ran for days read a doing history another version had written: 'too many values to unpack'
    made the whole usage part fail ('usage ValueError' on every load). Entries of another shape are dropped, not fatal."""
    def memo(self, doing):
        import sqlite3
        db = sqlite3.connect(os.path.join(self.home, ".cache/caimander/state.db"))
        (value,) = db.execute("SELECT value FROM memo").fetchone()
        memo = json.loads(value)
        memo["doing"] = doing
        db.execute("UPDATE memo SET value = ?", (json.dumps(memo),))
        db.commit()
        db.close()

    def test_a_history_entry_of_another_shape_does_not_stop_the_report(self):
        self.run_usage(snap("demo-dev", "acme", "t1"))
        now = NOW.timestamp()
        for doing in ({"demo-dev": [[now - 90000, ["t1"]]]},                                # older version: no project
                      {"demo-dev": [[now - 90000, ["t1"], "acme"]]},                         # this version
                      {"demo-dev": [[now - 90000, ["t1"], "acme", "extra"], [now - 80000, ["t1"], "acme"]]},   # a newer one
                      {"demo-dev": [None, 7, "x", [1], [now, "t1"], [now, ["t1"], "acme"]]},
                      {"demo-dev": "text", "other": 5}, [], None):
            self.memo(doing)
            data, result = self.run_usage(snap("demo-dev", "acme", "t1"))
            self.assertIsNotNone(result, doing)


class ClaudeTest(Case):
    LOG = ".claude/projects/p/s1.jsonl"

    def test_dedup_incremental_names_and_no_content_anywhere(self):
        self.append(self.LOG, {"type": "custom-title", "sessionId": "s1", "customTitle": "free text " + SECRET},
                    self.assistant("m1", 1), self.assistant("m1", 20),
                    {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    {"type": "user", "message": SECRET}, raw=b'{"type":"assistant", half')
        _, first = self.run_usage(snap())
        self.assertEqual(35, first.projects["acme"])  # 10 + 20 + 5; cache_read apart
        self.assertEqual(100, first.cache_read["acme"])
        self.assertEqual(["demo-dev"], [r["agent"] for r in self.rows()])
        self.append(self.LOG, raw=b"\n")  # the half line completes, and is not JSON
        self.append(self.LOG, self.assistant("m2", 5), self.assistant("m1", 20))
        self.append(".claude-two/projects/p/s1/subagents/agent-1.jsonl", self.assistant("m3", 5))
        data, second = self.run_usage(snap())
        self.assertEqual(35 + 20 + 20, second.projects["acme"])
        self.assertEqual({"demo-dev"}, {r["agent"] for r in self.rows()})
        self.assertEqual(second, self.run_usage(snap())[1])  # nothing new, nothing added

        pages = [board.render_board(data, self.config.budgets, second),
                 board.render_project(data, "acme", self.config.budgets, second)]
        cached = []
        for path in glob.glob(self.home + "/.cache/caimander/*"):
            with open(path, "rb") as f:
                cached.append(f.read())
        self.assertEqual(2, len(cached))
        for text in pages:
            self.assertNotIn(SECRET, text)
        for raw in cached:
            self.assertNotIn(SECRET.encode(), raw)
            self.assertNotIn(self.home.encode(), raw)

    def test_iterations_are_summed(self):
        step = {"input_tokens": 1, "output_tokens": 2}
        self.append(self.LOG, self.assistant("m1", 2, iterations=[step, step, step]))
        _, u = self.run_usage(snap("claude"))
        self.assertEqual(9, u.this_week)

    def test_feature_by_branch_then_single_doing_card(self):
        self.append(self.LOG, {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    self.assistant("branch", 1, branch="feat/login-page"),
                    self.assistant("doing", 2),
                    self.assistant("before", 3, hours_ago=72),
                    self.assistant("not-a-word", 4, branch="feat/xpricingx", hours_ago=72))
        _, u = self.run_usage(snap("demo-dev", "acme", "oauth", hours_ago=48),
                              snap("demo-pm", "acme", "login-page", "pricing"))
        self.assertEqual({"login-page": {"demo-dev": 16}, "oauth": {"demo-dev": 17},
                          None: {"demo-dev": 18 + 19}}, u.tables["acme"])

    def test_doing_card_of_the_agents_earlier_project_is_not_this_projects_feature(self):
        self.run_usage(snap("demo-dev", "other", "oauth", hours_ago=48))
        self.append(self.LOG, {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    self.assistant("old-place", 1, hours_ago=40))
        _, u = self.run_usage(snap("demo-dev", "acme", hours_ago=30))
        self.assertEqual({None: {"demo-dev": 16}}, u.tables["acme"])

    def test_agent_mapped_to_another_project_than_its_status_file_keeps_its_doing_card(self):
        self.config = self.config._replace(agent_projects={"demo-dev": "acme"})
        self.append(self.LOG, {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    self.assistant("mapped", 1))
        _, u = self.run_usage(snap("demo-dev", "other", "oauth", hours_ago=48))
        self.assertEqual({"oauth": {"demo-dev": 16}}, u.tables["acme"])


class CodexTest(Case):
    def test_sums_last_usage_once(self):
        def count(total, hours_ago=1):
            last = {"input_tokens": 100, "cached_input_tokens": 60, "cache_write_input_tokens": 10,
                    "output_tokens": 7}
            return {"type": "event_msg", "timestamp": stamp(hours_ago), "payload": {
                "type": "token_count", "info": {"last_token_usage": last, "note": SECRET,
                                                "total_token_usage": {"input_tokens": total}}}}
        meta = {"type": "session_meta", "timestamp": stamp(), "payload": {
            "cwd": self.home + "/" + SECRET + "/sub", "git": {"branch": "main"}, "base_instructions": SECRET}}
        context = {"type": "turn_context", "payload": {"model": "gpt-x", "summary": SECRET}}
        self.append(".codex/sessions/2026/12/11/a.jsonl", meta, context, count(100), count(100), count(200))
        self.append(".codex/sessions/2026/12/11/fork.jsonl", meta, count(100))  # replayed history
        _, u = self.run_usage(snap())
        (row,) = self.rows()
        self.assertEqual(("codex", "acme", "gpt-x", 60, 14, 20, 120),
                         tuple(row[k] for k in ("agent", "project", "model", "input", "output",
                                                "cache_write", "cache_read")))
        self.assertEqual(94, u.this_week)


class CodexProjectTest(Case):
    """Which project a Codex session belongs to: the same folder as the guard finds, worktrees, and the session it came from."""

    def setUp(self):
        super().setUp()
        self.n = 0
        self.repo = os.path.realpath(self.home) + "/repo"
        os.makedirs(self.repo + "/.git/worktrees/wt")
        with open(self.repo + "/.git/worktrees/wt/commondir", "w") as f:
            f.write("../..\n")
        self.wt = os.path.realpath(self.home) + "/wt"
        os.makedirs(self.wt)
        with open(self.wt + "/.git", "w") as f:
            f.write("gitdir: %s/.git/worktrees/wt\n" % self.repo)
        with open(self.repo + "/.git/worktrees/wt/gitdir", "w") as f:  # git writes this: where the worktree's .git is
            f.write(self.wt + "/.git\n")
        self.config = self.with_paths((self.repo, "acme"))

    def with_paths(self, *paths):
        return config.Config("laptop", (os.path.join(self.home, "status"),), {"acme": 1000}, False, project_paths=tuple(paths))

    def session(self, cwd, parent=None, id=None):
        """A Codex session file (named after its id, as Codex does) with one token count whose numbers are its own."""
        self.n += 1
        id = id or "%036d" % self.n
        meta = {"type": "session_meta", "timestamp": stamp(), "payload": dict(
            {"id": id, "cwd": cwd, "base_instructions": SECRET}, **({"parent_thread_id": parent} if parent else {}))}
        last = {"input_tokens": 100 + self.n, "cached_input_tokens": 0, "output_tokens": 7}
        context = {"type": "turn_context", "payload": {"model": "m%d" % self.n}}
        count = {"type": "event_msg", "timestamp": stamp(), "payload": {"type": "token_count", "info": {
            "last_token_usage": last, "total_token_usage": {"input_tokens": 100 * self.n}}}}
        self.append(".codex/sessions/2026/12/11/rollout-t-%s.jsonl" % id, meta, context, count)
        return id

    def projects(self):
        """{n: project}: the project of the session made n-th (each has a model of its own, so its own row)."""
        return {int(r["model"][1:]): r["project"] for r in self.rows()}

    def test_a_worktree_belongs_to_the_project_of_its_main_repository(self):
        self.session(self.wt + "/src")  # a folder inside the worktree
        self.run_usage(snap())
        self.assertEqual({1: "acme"}, self.projects())
        from caimander.guard import limits
        dirs = limits.directories(self.config.project_paths)
        self.assertEqual("acme", limits.project_at(dirs, self.wt))  # the guard finds the same project
        self.assertEqual("acme", limits.project_at(dirs, self.wt + "/not/made/yet"))
        self.assertIsNone(limits.project_at(limits.directories(()), self.wt))

    def test_a_worktree_that_is_gone_is_matched_by_its_text_or_not_at_all(self):
        self.config = self.with_paths((self.repo, "acme"), (self.home + "/gone", "other"))
        self.session(self.home + "/gone/wt-x")       # no such folder, but it lies under a configured path
        self.session(self.home + "/nowhere/wt-y")    # no such folder and no path: stays empty
        self.run_usage(snap())
        self.assertEqual({1: "other", 2: None}, self.projects())

    def forge(self, where, gitdir, commondir="../.."):
        """A folder that only says it is a worktree: a .git file and a commondir anyone can write."""
        os.makedirs(where + "/.git-fake/worktrees/w", exist_ok=True)
        with open(where + "/.git", "w") as f:
            f.write("gitdir: %s\n" % gitdir)
        with open(gitdir + "/commondir", "w") as f:
            f.write(commondir)

    def test_a_folder_inside_a_project_cannot_move_itself_to_another_by_claiming_to_be_a_worktree(self):
        from caimander.guard import limits
        wide = os.path.realpath(self.home) + "/wide"
        os.makedirs(wide + "/.git/worktrees")
        self.config = self.with_paths((self.repo, "acme"), (wide, "wide"))
        dirs = limits.directories(self.config.project_paths)
        sub = self.repo + "/sub"
        os.makedirs(sub)
        self.forge(sub, sub + "/.git-fake/worktrees/w", wide + "/.git")  # says: I am a worktree of wide
        self.assertEqual("acme", limits.project_at(dirs, sub))   # the folder it lies in decides first
        self.session(sub)
        self.run_usage(snap())
        self.assertEqual({1: "acme"}, self.projects())

    def test_a_claim_that_the_main_repository_does_not_confirm_gives_no_project(self):
        from caimander.guard import limits
        wide = os.path.realpath(self.home) + "/wide"
        os.makedirs(wide + "/.git/worktrees/theirs")
        with open(wide + "/.git/worktrees/theirs/commondir", "w") as f:
            f.write("../..")
        with open(wide + "/.git/worktrees/theirs/gitdir", "w") as f:  # the real worktree of wide is somewhere else
            f.write(self.home + "/theirs/.git\n")
        self.config = self.with_paths((wide, "wide"))
        dirs = limits.directories(self.config.project_paths)
        away = os.path.realpath(self.home) + "/away"
        os.makedirs(away)
        with open(away + "/.git", "w") as f:  # names wide's real worktree directory, but it is not that worktree
            f.write("gitdir: %s/.git/worktrees/theirs\n" % wide)
        self.assertIsNone(limits.project_at(dirs, away))
        forged = os.path.realpath(self.home) + "/forged"      # the same lie with files of its own: wide never agrees
        os.makedirs(forged)
        self.forge(forged, forged + "/.git-fake/worktrees/w", wide + "/.git")
        self.assertIsNone(limits.project_at(dirs, forged))
        self.session(away)
        self.run_usage(snap())
        self.assertEqual({1: None}, self.projects())
        for name, text in (("none", None), ("outside", "gitdir: %s/elsewhere\n" % self.home)):
            if text:
                with open(away + "/.git", "w") as f:
                    f.write(text)
            self.assertIsNone(limits.project_at(limits.directories(self.config.project_paths), away), name)

    def admin(self, name, top, back=True, common=True, gitfile=True, repo=None):
        """A worktree's administrative folder in self.repo (or repo), and its top folder, each file as git writes it unless left out."""
        admin = (repo or self.repo) + "/.git/worktrees/" + name
        os.makedirs(admin, exist_ok=True)
        os.makedirs(top, exist_ok=True)
        for file, text, wanted in (("gitdir", top + "/.git\n", back), ("commondir", "../..\n", common)):
            if wanted:
                with open(admin + "/" + file, "w") as f:
                    f.write(text)
        if gitfile:
            with open(top + "/.git", "w") as f:
                f.write("gitdir: %s\n" % admin)
        return admin

    def test_a_pipe_where_a_git_file_should_be_is_not_waited_for(self):
        import signal
        from caimander.guard import limits
        for name in ("gitdir", "commondir", "top"):
            where = os.path.realpath(self.home) + "/pipe-" + name
            admin = self.admin("pipe-" + name, where, back=name != "gitdir", common=name != "commondir", gitfile=name != "top")
            os.mkfifo({"gitdir": admin + "/gitdir", "commondir": admin + "/commondir", "top": where + "/.git"}[name])
            signal.signal(signal.SIGALRM, lambda *a: (_ for _ in ()).throw(AssertionError("waited for a pipe")))
            signal.alarm(5)
            try:
                self.assertEqual("", limits._worktree_top(self.repo + "/.git", "pipe-" + name), name)
                self.assertIsNone(limits.project_at(limits.directories(self.config.project_paths), where), name)
            finally:
                signal.alarm(0)

    def test_a_first_line_that_is_too_long_is_no_session_header(self):
        root = self.session(self.repo)
        long_line = self.home + "/.codex/sessions/2026/12/11/rollout-t-%036d.jsonl" % 777
        os.makedirs(os.path.dirname(long_line), exist_ok=True)
        with open(long_line, "wb") as f:  # a first line past 1 MiB, then a token count of its own
            f.write(b'{"type":"session_meta","payload":{"id":"x","cwd":"' + b"a" * (1 << 21) + b'"}}\n')
            f.write(json.dumps({"type": "turn_context", "payload": {"model": "m50"}}).encode() + b"\n")
            f.write(json.dumps({"type": "event_msg", "timestamp": stamp(), "payload": {"type": "token_count", "info": {
                "last_token_usage": {"input_tokens": 150}, "total_token_usage": {"input_tokens": 5000}}}}).encode() + b"\n")
        self.session(self.home + "/elsewhere", parent="%036d" % 777)  # whose parent has such a line: no cwd from it
        self.run_usage(snap())
        found = self.projects()
        self.assertEqual("acme", found[1])
        self.assertIsNone(found[50])   # no header, so no folder: no project
        self.assertIsNone(found[2])    # its parent had no header: its own folder is all there is

    def test_a_broken_or_odd_git_file_is_no_worktree(self):
        from caimander.guard import limits
        odd = os.path.realpath(self.home) + "/odd"
        self.admin("odd", odd)
        self.assertEqual(odd, limits._worktree_top(self.repo + "/.git", "odd"))
        for text in ("", "gitdir:", "gitdir: /nonexistent/x", "not a gitdir line", "gitdir: " + "x" * 10000):
            with open(odd + "/.git", "w") as f:
                f.write(text)
            self.assertEqual("", limits._worktree_top(self.repo + "/.git", "odd"), text[:20])
            self.assertIsNone(limits.project_at(limits.directories(self.config.project_paths), odd), text[:20])

    def test_the_scan_lists_the_worktrees_and_the_guard_reads_no_git_file(self):
        from caimander.guard import limits
        dirs = limits.directories(self.config.project_paths)
        self.assertEqual({limits.identity(os.stat(self.wt)), limits.identity(os.stat(self.repo))}, set(dirs))
        self.assertEqual(["acme", "acme"], sorted(dirs.values()))
        os.remove(self.wt + "/.git")                      # with the file gone the list still holds, until the next scan
        self.assertEqual("acme", limits.project_at(dirs, self.wt + "/src"))
        self.assertIsNone(limits.project_at(limits.directories(self.config.project_paths), self.wt))
        self.assertFalse(hasattr(limits, "main_repo"))

    def test_a_worktree_made_after_the_scan_is_unknown_until_the_next_scan(self):
        from caimander.guard import limits
        dirs = limits.directories(self.config.project_paths)
        late = os.path.realpath(self.home) + "/late"
        self.admin("late", late)
        self.assertIsNone(limits.project_at(dirs, late))                                    # the stated gap
        self.assertEqual("acme", limits.project_at(limits.directories(self.config.project_paths), late))

    def test_a_worktree_is_found_in_a_repository_directly_under_the_project_folder_and_not_deeper(self):
        from caimander.guard import limits
        base = os.path.realpath(self.home) + "/work"
        for rel in ("under", "deep/er"):
            os.makedirs(base + "/" + rel + "/.git/worktrees/w")
            top = os.path.realpath(self.home) + "/wt-" + rel.replace("/", "-")
            os.makedirs(top)
            with open(base + "/" + rel + "/.git/worktrees/w/commondir", "w") as f:
                f.write("../..\n")
            with open(base + "/" + rel + "/.git/worktrees/w/gitdir", "w") as f:
                f.write(top + "/.git\n")
            with open(top + "/.git", "w") as f:
                f.write("gitdir: %s/%s/.git/worktrees/w\n" % (base, rel))
        dirs = limits.directories(((base, "wide"),))
        self.assertEqual("wide", limits.project_at(dirs, os.path.realpath(self.home) + "/wt-under"))
        self.assertIsNone(limits.project_at(dirs, os.path.realpath(self.home) + "/wt-deep-er"))

    def test_W1_a_top_above_a_project_folder_or_the_home_directory_is_no_worktree(self):
        from caimander.guard import limits
        home = os.path.realpath(self.home)
        anc = home + "/anc"
        a, b = anc + "/a", anc + "/b"
        for repo in (a, b):
            os.makedirs(repo + "/.git")
        os.makedirs(anc + "/prj/c")
        os.makedirs(anc + "/docs")
        self.admin("up", anc, repo=a)                      # a worktree whose top is the folder above both projects
        paths = ((a, "A"), (b, "B"))
        dirs = limits.directories(paths)
        for where in (anc, anc + "/prj/c", anc + "/docs"):
            self.assertIsNone(limits.project_at(dirs, where), where)
        self.assertEqual(("A", "B"), (limits.project_at(dirs, a), limits.project_at(dirs, b)))
        self.assertEqual(anc, limits._worktree_top(a + "/.git", "up"))                      # it checks out; the scan is what refuses it
        self.admin("home", home, repo=a)                   # the home directory itself
        self.assertIsNone(limits.project_at(limits.directories(paths), home + "/elsewhere"))
        ok = home + "/real"
        self.admin("real", ok, repo=a)                     # a real one next to them is taken
        self.assertEqual("A", limits.project_at(limits.directories(paths), ok))

    def test_W2_one_project_cannot_fill_the_list_and_the_cut_is_counted(self):
        from caimander.guard import limits
        home = os.path.realpath(self.home)
        z, a = home + "/z", home + "/a"
        for repo in (z, a):
            os.makedirs(repo + "/.git/worktrees")
        for n in range(600):                                   # entries that are no worktree at all
            os.makedirs("%s/.git/worktrees/fake%03d" % (z, n))
        for n in range(150):
            self.admin("zz%03d" % n, "%s/zt/%03d" % (home, n), repo=z)
        self.admin("real-a", home + "/wt-a", repo=a)
        paths = ((z, "Z"), (a, "A"))
        dirs, dropped = limits.directories_counted(paths)
        self.assertEqual("A", limits.project_at(dirs, home + "/wt-a"))
        self.assertEqual(100, sum(v == "Z" for v in dirs.values()) - 1)    # the 100 of Z (and its own folder)
        self.assertEqual(50, dropped)
        self.assertEqual(0, limits.directories_counted(((a, "A"),))[1])
        for n in range(500):                                   # more entries than are looked at: the rest is counted too
            os.makedirs("%s/.git/worktrees/more%03d" % (z, n))
        self.assertEqual(250, limits.directories_counted(paths)[1])    # 1250 entries, 1000 looked at: 250 are not, and said so

    def test_W3_plain_folders_do_not_push_a_repository_out(self):
        from caimander.guard import limits
        base = os.path.realpath(self.home) + "/many"
        for n in range(250):
            os.makedirs("%s/a%03d" % (base, n))
        os.makedirs(base + "/zrepo/.git/worktrees")
        self.admin("w", os.path.realpath(self.home) + "/wt-z", repo=base + "/zrepo")
        dirs = limits.directories(((base, "many"),))
        self.assertEqual("many", limits.project_at(dirs, os.path.realpath(self.home) + "/wt-z"))
        self.assertEqual(["zrepo"], [os.path.basename(r) for r in limits._repos(base)])

    def test_W1_the_same_folder_written_in_another_case_or_normalization_is_still_refused(self):
        import unicodedata
        from caimander.guard import limits
        home = os.path.realpath(self.home)
        if not os.path.isdir(home.swapcase()):
            self.skipTest("this file system tells upper and lower case apart")
        a = home + "/prj/a"
        os.makedirs(a + "/.git")
        parent = home + "/prj"
        paths = ((a, "A"),)
        for name, top in (("home", home.swapcase()), ("above", parent.swapcase())):
            self.admin("case-" + name.split()[0], top, repo=a)
            dirs = limits.directories(paths)
            self.assertEqual({limits.identity(os.stat(a))}, set(dirs), name)           # the project's own folder, and nothing else
        # the same with a name that has an accent, written composed and decomposed
        nfc = home + "/caf\u00e9"
        os.makedirs(nfc + "/proj/.git")
        if not os.path.isdir(unicodedata.normalize("NFD", nfc)):
            return
        self.admin("accent", unicodedata.normalize("NFD", nfc), repo=nfc + "/proj")
        self.assertEqual({limits.identity(os.stat(nfc + "/proj"))}, set(limits.directories(((nfc + "/proj", "P"),))))

    def test_W1_a_repository_at_the_home_directory_brings_no_worktree_in(self):
        from caimander.guard import limits
        home = os.path.realpath(self.home)
        os.makedirs(home + "/.git/worktrees", exist_ok=True)
        out = os.path.realpath(self.home) + "-elsewhere/wt-home"
        os.makedirs(out)
        self.addCleanup(__import__("shutil").rmtree, os.path.dirname(out), True)
        self.admin("w", out, repo=home)
        dirs = limits.directories(((home, "all"),))
        self.assertEqual({limits.identity(os.stat(home))}, set(dirs))     # the project folder is HOME: no worktree of it
        self.assertIsNone(limits.project_at(dirs, out))

    def test_the_cut_is_counted_in_the_usage_the_report_and_the_board_json(self):
        from caimander import collect, overview, usage
        from caimander.usage import report
        home = os.path.realpath(self.home)
        z = home + "/z"
        os.makedirs(z + "/.git/worktrees")
        for n in range(103):
            self.admin("w%03d" % n, "%s/zt/%03d" % (home, n), repo=z)
        self.config = self.with_paths((z, "Z"))
        data = collect.Collected([], (), 1, datetime.now(timezone.utc))
        numbers, totals, today = usage.gather(data, self.config, write=False)
        self.assertEqual(3, numbers.worktrees_truncated)
        view = report.build(numbers, totals, today, self.config, data.at, {})
        self.assertEqual(3, view["quality"]["worktrees_truncated"])
        self.assertEqual(3, overview.build(data, numbers, totals, today, self.config, data.at, text=False)["quality"]["worktrees_truncated"])

    def test_the_cut_is_a_note_in_both_languages(self):
        from caimander import i18n
        for lang, word in (("en", "worktrees"), ("zh-Hant", "worktree")):
            i18n.set_lang(lang)
            self.addCleanup(i18n.set_lang, "en")
            self.assertIn("7", i18n.t("guard.worktrees_truncated", n=7))
            self.assertIn(word, i18n.t("guard.worktrees_truncated", n=7))

    def test_the_numbers_are_capped_and_a_linked_admin_folder_or_a_repo_link_is_not_followed(self):
        from caimander.guard import limits
        os.symlink(self.repo + "/.git/worktrees/wt", self.repo + "/.git/worktrees/alias")
        self.assertEqual("", limits._worktree_top(self.repo + "/.git", "alias"))
        self.assertEqual(self.wt, limits._worktree_top(self.repo + "/.git", "wt"))
        for n in range(limits.MAX_WORKTREES + 5):
            self.admin("w%03d" % n, os.path.realpath(self.home) + "/many/%03d" % n)
        dirs = limits.directories(self.config.project_paths)
        self.assertLessEqual(len(dirs), limits.MAX_WORKTREES + 2)

    def test_a_session_started_from_another_follows_the_one_it_came_from(self):
        root = self.session(self.repo)
        review = self.session(self.home + "/elsewhere", parent=root)     # a review in some other folder
        sub = self.session(self.home + "/elsewhere/2", parent=review)    # and one started from that
        self.run_usage(snap())
        self.assertEqual({1: "acme", 2: "acme", 3: "acme"}, self.projects())

    def test_a_chain_that_ends_outside_every_project_stays_empty_and_loops_stop(self):
        a, b = "%036d" % 901, "%036d" % 902
        self.session(self.home + "/free", parent=b, id=a)
        self.session(self.home + "/free2", parent=a, id=b)              # a and b are each other's parent
        self.session(self.home + "/free3", parent="%036d" % 999)         # a parent that is not there
        ids = ["%036d" % (800 + i) for i in range(12)]                   # a chain longer than the limit, root in acme
        for i, id in enumerate(ids):
            self.session(self.repo if i == 11 else self.home + "/chain", parent=ids[i + 1] if i < 11 else None, id=id)
        self.run_usage(snap())
        found = self.projects()
        self.assertEqual([None, None, None], [found[1], found[2], found[3]])
        # sessions 4..15 are the chain: the last one (15) is in the project; each reaches at most MAX_PARENTS above itself
        self.assertEqual("acme", found[15])
        self.assertEqual("acme", found[7])   # 8 steps up is the root
        self.assertIsNone(found[6])          # 9 steps: too far, left where it is read

    def test_numbers_and_content_are_untouched_and_nothing_is_read_but_first_lines(self):
        root = self.session(self.repo)
        self.session(self.home + "/elsewhere", parent=root)
        self.run_usage(snap())
        with open(os.path.join(self.home, ".cache/caimander/usage.json")) as f:
            self.assertNotIn(SECRET, f.read())

    def test_a_row_that_was_empty_gets_its_project_when_the_config_gains_the_folder(self):
        self.config = self.with_paths()
        self.session(self.repo + "/src")
        self.run_usage(snap())
        (before,) = self.rows()
        self.assertIsNone(before["project"])
        self.config = self.with_paths((self.repo, "acme"))
        self.run_usage(snap())
        (after,) = self.rows()
        self.assertEqual("acme", after["project"])
        self.assertEqual({k: v for k, v in before.items() if k != "project"}, {k: v for k, v in after.items() if k != "project"})

    def test_a_row_that_has_a_project_keeps_it_when_the_config_changes(self):
        self.session(self.repo)
        self.run_usage(snap())
        self.config = self.with_paths((self.repo, "renamed"))
        self.run_usage(snap())
        (row,) = self.rows()
        self.assertEqual("acme", row["project"])


class RecordsTest(Case):
    def fixture(self, name, agent):
        os.makedirs(os.path.join(self.home, "status"), exist_ok=True)
        shutil.copy(os.path.join(FIXTURES, name),
                    os.path.join(self.home, "status", "%s.usage.2026-12.jsonl" % agent))

    def line(self, **fields):
        return dict({"csf": 0, "ts": "2026-12-11T10:00:00+08:00", "provider": "anthropic",
                     "model": "m", "input": 1, "output": 2}, **fields)

    def test_bad_lines(self):
        self.fixture("bad-lines.usage.2026-12.jsonl", "bot")
        data, u = self.run_usage(snap("bot"))
        self.assertTrue(u.invalid_lines)
        rows = self.rows()
        self.assertEqual(27, u.invalid_lines)  # README rows 2, 3, 5-24 (not 4), 27-29, 31, 32
        pages = board.render_board(data, {}, u) + board.render_project(data, "acme", {}, u)
        self.assertNotIn("<script", pages)
        self.assertNotIn('href="http', pages)

    def test_dedup_keeps_the_last(self):
        self.fixture("dedup.usage.2026-12.jsonl", "bot")
        self.run_usage(snap("bot"))
        self.assertEqual((400, 80), (sum(r["input"] for r in self.rows()), sum(r["output"] for r in self.rows())))

    def test_bom_truncation_and_file_names(self):
        self.fixture("bom.usage.2026-12.jsonl", "bot")
        _, u = self.run_usage(snap("bot"))
        self.assertEqual(1, u.invalid_lines)
        one = json.dumps(self.line(x="y" * 1000)).encode() + b"\n"
        self.append("status/big.usage.2026-12.jsonl", raw=one * (4 * 1024 * 1024 // len(one) + 50))
        self.append("status/Bad Name.usage.2026-12.jsonl", self.line())
        self.append("status/a.usage.2026-13.jsonl", self.line())
        os.symlink("/dev/zero", os.path.join(self.home, "status", "z.usage.2026-12.jsonl"))
        os.mkfifo(os.path.join(self.home, "status", "f.usage.2026-12.jsonl"))
        data, u = self.run_usage(snap("big"))
        self.assertEqual(1, u.truncated_files)
        self.assertGreater(u.projects["acme"], 0)
        self.assertEqual({"big"}, {r["agent"] for r in self.rows()})  # the BOM line was the only one
        i18n.set_lang("zh-Hant")  # not left over from another test
        self.assertIn("只讀前段", board.render_board(data, {}, u))

    def test_records_of_a_logged_agent_are_ignored(self):
        self.append(".claude/projects/p/s1.jsonl",
                    {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"}, self.assistant("m1", 1))
        self.append("status/demo-dev.usage.2026-12.jsonl", self.line(task="t"))
        self.append("status/bot.usage.2026-12.jsonl", self.line(task="t"), self.line(task="t"))
        _, u = self.run_usage(snap(), snap("bot"))
        self.assertEqual({None: {"demo-dev": 16}, "t": {"bot": 6}}, u.tables["acme"])


class LedgerTest(Case):
    def test_damaged_ledger_is_rebuilt(self):
        self.append(".claude/projects/p/s1.jsonl", self.assistant("m1", 1))
        self.run_usage(snap())
        with open(os.path.join(self.home, ".cache/caimander/state.db"), "wb") as f:
            f.write(b"junk" * 1000)
        _, u = self.run_usage(snap())
        self.assertEqual(16, u.this_week)


class RemoteTest(Case):
    def setUp(self):
        i18n.set_lang("zh-Hant")
        super().setUp()
        self.config = self.config._replace(remotes=(config.Remote("box", "h", ("~",), False, True),))
        self.cache = os.path.join(self.home, ".cache/caimander")
        remote._tried.clear()
        remote._threads.clear()

    def row(self, **fields):
        return dict({"date": "2026-12-11", "machine": "lies", "agent": "demo-dev", "project": "acme",
                     "feature": None, "model": "m", "input": 100, "output": 0, "cache_write": 0,
                     "cache_read": 0}, **fields)

    def answer(self, *rows):
        return {"rows": list(rows), "invalid_lines": 0, "truncated_files": 0}

    def fetch(self, text):
        """Run the real fetch with the ssh command replaced by one that prints text."""
        remote._tried.clear()
        with mock.patch.object(remote, "ssh_args", lambda host, cmd: [sys.executable, "-c", "print(%r)" % text]):
            usage.refresh_remotes(self.config, wait=True)

    def test_replaces_never_adds_and_labels_shared_names(self):
        self.append("status/demo-dev.usage.2026-12.jsonl",
                    {"csf": 0, "ts": "2026-12-11T10:00:00+08:00", "provider": "x", "model": "m",
                     "input": 1, "output": 0})
        agents = (snap(), snap(machine="box"), snap("only-there", machine="box"))
        _, before = self.run_usage(*agents)
        self.assertEqual(("box 的 token 還讀不到",), before.notes)
        for _ in range(2):
            self.fetch(json.dumps(self.answer(self.row(secret=SECRET), self.row(agent="only-there"))))
        data, u = self.run_usage(*agents)
        self.assertEqual(201, u.this_week)
        self.assertEqual({"demo-dev@laptop": 1, "demo-dev@box": 100, "only-there": 100}, u.tables["acme"][None])
        with open(os.path.join(self.cache, "remote-box.json")) as f:
            stored = f.read()
        self.assertNotIn(SECRET, stored)
        self.assertNotIn("lies", stored)

    def test_failure_keeps_the_old_answer_and_says_how_old(self):
        self.fetch(json.dumps(self.answer(self.row())))
        self.fetch("garbage")
        late = collect.Collected([snap(machine="box")], (), 1, datetime.now(timezone.utc) + timedelta(hours=1))
        u = usage.update(late, self.config)
        self.assertIn("box 的 token 資料停在", u.notes[0])
        self.assertIn(u.notes[0], board.render_board(late, {}, u))
        self.assertIn(u.notes[0], board.render_project(late, "acme", {}, u))

    def test_dates_after_tomorrow_are_dropped(self):
        self.fetch(json.dumps(self.answer(self.row(), self.row(date="9999-12-31"),
                                          self.row(date="2026-12-13"), self.row(date="2026-12-12", input=1))))
        _, u = self.run_usage(snap(machine="box"))
        self.assertEqual(101, u.this_week)

    def test_untrusted_answers_are_rejected_whole(self):
        for bad in (self.row(agent="<b>"), self.row(input=-1), self.row(input=True), self.row(project="../x"),
                    self.row(date="soon"), self.row(model="a b"), self.row(feature=5), {}):
            self.assertRaises(Unavailable, remote.validate, self.answer(self.row(), bad))
        for doc in ([], {"rows": 1}, {"rows": []}):
            self.assertRaises(Unavailable, remote.validate, doc)

    def test_export_round_trips_and_carries_no_paths_or_ids(self):
        self.append(".claude/projects/p/s1.jsonl", self.assistant("m1", 1))
        here = self.config._replace(remotes=())
        sent = json.dumps(usage.export(collect.Collected([snap()], (), 1, NOW), here))
        self.assertEqual(1, len(remote.validate(json.loads(sent))["rows"]))
        for private in (SECRET, self.home, "msg_", "main"):
            self.assertNotIn(private, sent)


class SummaryTest(Case):
    def test_weeks_budget_and_unreadable(self):
        i18n.set_lang("zh-Hant")  # not left over from another test
        for name, days in (("a", 0), ("b", 4), ("c", 5), ("d", 11), ("e", 12), ("f", 40)):
            self.append("status/bot.usage.2026-12.jsonl",
                        {"csf": 0, "ts": (NOW - timedelta(days=days)).isoformat(), "provider": "x",
                         "model": "m", "input": 1000, "output": 0, "cache_read": 7, "req": name})
        data, u = self.run_usage(snap("bot"), snap("away", "far", machine="box"))
        # NOW is a Friday: 0 and 4 days back are this week, 5 and 11 last week, 12 before that.
        self.assertEqual((2000, 2000, 1000), (u.this_week, u.last_week, u.prev_week))
        self.assertEqual(5, len(u.days["acme"]))
        self.assertEqual({"far"}, u.unreadable)
        html = board.render_board(data, {"acme": 1000, "far": 5}, u)
        self.assertIn("超出配額 <b>200%</b>", html)
        self.assertIn("本週用量讀不到・配額", html)
