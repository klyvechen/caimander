"""Tokens that no branch name or doing card places go to the commit that closes their stretch of work."""
import glob
import json
import os
import sqlite3
import subprocess
import unittest
from datetime import timedelta
from unittest import mock

from caimander import collect, usage
from caimander.usage import commits

from .test_usage import NOW, SECRET, Case, snap

LOG = ".claude/projects/p/s1.jsonl"
GIT = ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.com", "-c", "commit.gpgsign=false"]


class CommitCase(Case):
    def setUp(self):
        super().setUp()
        self.repo = self.home + "/" + SECRET
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")

    def git(self, *args, cwd=None, when=None):
        env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null")
        if when is not None:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = "%d +0000" % when
        done = subprocess.run(GIT + list(args), cwd=cwd or self.repo, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, check=True)
        return done.stdout.decode().strip()

    def commit(self, hours_ago, subject, agent="demo-dev", extra=""):
        body = subject + "\n\n" + extra + ("Agent: %s\n" % agent if agent else "")
        self.git("commit", "--allow-empty", "-q", "-m", body, when=int((NOW - timedelta(hours=hours_ago)).timestamp()))

    def tokens(self, *spec):
        """spec: (message id, hours ago, output tokens); the counted number is 15 + output."""
        self.append(LOG, {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    *[self.assistant(m, out, hours_ago=h) for m, h, out in spec])

    def table(self, *snaps, at=None):
        data = collect.Collected(list(snaps or [snap()]), (), 1, at or NOW)
        return usage.update(data, self.config).tables.get("acme", {})


class AttributionTest(CommitCase):
    def test_stretches_between_commits(self):
        self.tokens(("a", 10, 1), ("b", 6, 2), ("c", 3, 3), ("d", 1, 4))
        self.commit(5, "[feat-a] first")
        self.commit(2, "[feat-b] second")
        self.assertEqual({"feat-a": {"demo-dev": 16 + 17}, "feat-b": {"demo-dev": 18}, None: {"demo-dev": 19}},
                         self.table())

    def test_a_token_at_the_commit_time_belongs_to_that_commit(self):
        self.tokens(("a", 5, 1), ("b", 5.001, 2))
        self.commit(5, "[feat-a] first")
        self.assertEqual({"feat-a": {"demo-dev": 16 + 17}}, self.table())

    def test_one_day_limit(self):
        self.tokens(("old", 24.5, 1), ("near", 23.5, 2))
        self.commit(0.5, "[feat-a] late")
        self.assertEqual({None: {"demo-dev": 16}, "feat-a": {"demo-dev": 17}}, self.table())

    def test_commit_without_id_is_a_boundary_that_gives_nothing(self):
        self.tokens(("a", 6, 1), ("b", 3, 2))
        self.commit(5, "[feat-a] first")
        self.commit(2, "no id here")
        self.assertEqual({"feat-a": {"demo-dev": 16}, None: {"demo-dev": 17}}, self.table())

    def test_commits_that_do_not_count(self):
        self.tokens(("a", 3, 1))
        self.commit(2, "[other-agent] x", agent="someone-else")
        self.commit(1.5, "[no-trailer] x", agent=None)
        self.commit(1, "[wrong] x", agent="Bad Name")
        self.assertEqual({None: {"demo-dev": 16}}, self.table())

    def test_branch_and_doing_rules_come_first(self):
        self.append(LOG, {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    self.assistant("a", 1, branch="feat/login-page", hours_ago=4), self.assistant("b", 2, hours_ago=3))
        self.commit(2, "[feat-b] x")
        got = self.table(snap("demo-dev", "acme", hours_ago=48), snap("demo-pm", "acme", "login-page"))
        self.assertEqual({"login-page": {"demo-dev": 16}, "feat-b": {"demo-dev": 17}}, got)

    def test_a_commit_that_comes_later_fixes_earlier_tokens(self):
        self.tokens(("a", 3, 1))
        self.assertEqual({None: {"demo-dev": 16}}, self.table())
        self.commit(2, "[feat-a] x")
        later = NOW + timedelta(minutes=10)  # past the refresh interval
        self.assertEqual({None: {"demo-dev": 16}}, self.table(at=NOW + timedelta(minutes=1)))
        self.assertEqual({"feat-a": {"demo-dev": 16}}, self.table(at=later))

    def test_nothing_of_a_commit_is_kept(self):
        key = "sk-" + "a" * 30
        self.tokens(("a", 3, 1), ("b", 0.7, 2))
        self.commit(1, "[%s] first" % key, extra="body %s\n\n" % SECRET)
        self.commit(0.5, "[feat-ok] %s" % SECRET)
        got = self.table()
        self.assertEqual({None: {"demo-dev": 16}, "feat-ok": {"demo-dev": 17}}, got)  # key-like id is dropped
        hashes = self.git("rev-list", "--all").split()
        files = []
        for path in glob.glob(self.home + "/.cache/caimander/*"):
            with open(path, "rb") as f:
                files.append(f.read())
        self.assertTrue(files)
        for raw in files:
            for text in [SECRET, key] + hashes + [h[:12] for h in hashes]:
                self.assertNotIn(text.encode(), raw)


class RepoTest(CommitCase):
    def refresh(self, paths, since=NOW.timestamp() - 30 * 86400):
        memo = {}
        commits.refresh(memo, paths, NOW.timestamp(), since)
        return memo["commits"]["by"]

    def test_worktrees_are_read_once(self):
        self.commit(5, "[feat-a] first")
        self.git("worktree", "add", "-q", "-b", "other", self.home + "/wt1")
        self.git("worktree", "add", "-q", "-b", "third", self.home + "/wt2")
        self.git("commit", "--allow-empty", "-q", "-m", "[feat-w] wt\n\nAgent: demo-dev", cwd=self.home + "/wt1",
                 when=int((NOW - timedelta(hours=1)).timestamp()))
        real = commits.command.run
        with mock.patch.object(commits.command, "run", side_effect=real) as run:
            by = self.refresh(((self.repo, "acme"), (self.home + "/wt1", "acme"), (self.home + "/wt2", "acme")))
        self.assertEqual(1, sum("log" in call.args[0] for call in run.call_args_list))
        self.assertEqual(["feat-a", "feat-w"], [row[1] for row in by["acme"]])  # --branches sees the other worktrees' branches

    def test_one_level_down_and_no_deeper(self):
        parent = self.home + "/parent"
        for sub in ("repo-a", "deeper/repo-b"):
            os.makedirs(parent + "/" + sub)
            self.git("init", "-q", "-b", "main", cwd=parent + "/" + sub)
            self.git("commit", "--allow-empty", "-q", "-m", "[x-%s] m\n\nAgent: demo-dev" % sub.split("/")[-1][-1],
                     cwd=parent + "/" + sub, when=int(NOW.timestamp()) - 60)
        by = self.refresh(((parent, "acme"),))
        self.assertEqual(["x-a"], [row[1] for row in by["acme"]])

    def test_no_repo_no_git_or_a_broken_run_is_quiet(self):
        os.makedirs(self.home + "/plain")
        self.assertEqual({}, self.refresh(((self.home + "/plain", "acme"), (self.home + "/missing", "acme"))))
        self.commit(5, "[feat-a] first")
        with mock.patch.object(commits.command, "run", side_effect=commits.Unavailable()):
            self.assertEqual({}, self.refresh(((self.repo, "acme"),)))

    def test_a_commit_older_than_the_window_is_not_read(self):
        self.commit(48, "[feat-a] old")
        self.assertEqual({"acme": []}, self.refresh(((self.repo, "acme"),), since=NOW.timestamp() - 3600))


class UpgradeTest(CommitCase):
    def test_old_ledger_is_rebuilt_but_the_doing_history_stays(self):
        os.makedirs(self.home + "/.cache/caimander")
        db = sqlite3.connect(self.home + "/.cache/caimander/state.db")
        db.execute("CREATE TABLE entries (id TEXT PRIMARY KEY, source TEXT, day TEXT, agent TEXT, project TEXT, "
                   "feature TEXT, model TEXT, input INT, output INT, cache_write INT, cache_read INT)")
        db.execute("INSERT INTO entries VALUES ('old','claude','2026-12-10','x','p','f','m',9,9,9,9)")
        db.execute("CREATE TABLE memo (value TEXT)")
        history = {"demo-dev": [[1000.0, ["task-x"]]]}
        db.execute("INSERT INTO memo VALUES (?)", (json.dumps(
            {"files": {"stale": {"off": 99}}, "sessions": {"s": "x"}, "doing": history, "features": {"acme": ["task-x"]}}),))
        db.commit()
        db.close()
        self.tokens(("a", 3, 1))
        self.commit(2, "[feat-a] x")
        self.assertEqual({"feat-a": {"demo-dev": 16}}, self.table())
        db = sqlite3.connect(self.home + "/.cache/caimander/state.db")
        self.assertIn("at", [r[1] for r in db.execute("PRAGMA table_info(entries)")])
        self.assertEqual(1, db.execute("SELECT COUNT(*) FROM entries").fetchone()[0])  # the made-up old row is gone
        memo = json.loads(db.execute("SELECT value FROM memo").fetchone()[0])
        db.close()
        self.assertEqual(history["demo-dev"], memo["doing"]["demo-dev"][:1])
        self.assertIn("task-x", memo["features"]["acme"])


if __name__ == "__main__":
    unittest.main()
