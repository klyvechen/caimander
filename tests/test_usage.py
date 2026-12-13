import glob
import json
import os
import shutil
import sqlite3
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

    def test_agent_project_takes_precedence_over_cwd(self):
        self.append(self.LOG, {"type": "agent-name", "sessionId": "s1", "agentName": "demo-dev"},
                    self.assistant("m1", 1))
        self.append(".claude/projects/p/s2.jsonl", self.assistant("m2", 2, session="s2"))  # no name: cwd decides
        agents = (snap("demo-dev", "other", "billing"), snap("demo-pm", "acme", "login-page"))
        for mapping, project in (({}, "other"), ({"demo-dev": "third"}, "third")):
            self.config = self.config._replace(agent_projects=mapping)
            data, summary = self.run_usage(*agents)
            self.assertEqual({"demo-dev": 16}, {a: n for r in summary.tables[project].values() for a, n in r.items()})
            self.assertEqual({project, "acme"}, {r["project"] for r in usage.export(data, self.config)["rows"]})


class CodexTest(Case):
    LOG = ".codex/sessions/2026/12/11/"

    def count(self, total, hours_ago=1):
        last = {"input_tokens": 100, "cached_input_tokens": 60, "cache_write_input_tokens": 10,
                "output_tokens": 7}
        return {"type": "event_msg", "timestamp": stamp(hours_ago), "payload": {
            "type": "token_count", "info": {"last_token_usage": last, "note": SECRET,
                                            "total_token_usage": {"input_tokens": total}}}}

    def meta(self, hours_ago=2, **fields):
        return {"type": "session_meta", "timestamp": stamp(hours_ago), "payload": dict({
            "cwd": self.home + "/" + SECRET + "/sub", "git": {"branch": "main"},
            "base_instructions": SECRET}, **fields)}

    def test_sums_last_usage_once_without_session_ids(self):
        meta = self.meta()
        context = {"type": "turn_context", "payload": {"model": "gpt-x", "summary": SECRET}}
        self.append(self.LOG + "a.jsonl", meta, context, self.count(100), self.count(100), self.count(200))
        self.append(self.LOG + "fork.jsonl", meta, self.count(100))
        _, u = self.run_usage(snap())
        (row,) = self.rows()
        self.assertEqual(("codex", "acme", "gpt-x", 60, 14, 20, 120),
                         tuple(row[k] for k in ("agent", "project", "model", "input", "output",
                                                "cache_write", "cache_read")))
        self.assertEqual(94, u.this_week)

    def week(self):
        return self.run_usage()[1].this_week

    def fork(self, parent, child):
        return self.meta(0.5, id=child, parent_thread_id=parent)

    def test_fork_of_a_fork_counts_copied_history_once(self):
        event = self.count(100)
        self.append(self.LOG + "a.jsonl", self.meta(id="a"), event)
        self.append(self.LOG + "b.jsonl", self.fork("a", "b"), event)
        self.assertEqual(47, self.week())  # one level
        self.append(self.LOG + "c.jsonl", self.fork("b", "c"), event)
        self.assertEqual(47, self.week())  # two
        self.append(self.LOG + "d.jsonl", self.fork("c", "d"), event)
        self.assertEqual(47, self.week())  # three
        self.append(self.LOG + "d.jsonl", self.count(200, 0.25))
        self.assertEqual(94, self.week())  # its own new event
        self.assertEqual(94, self.week())

    def test_an_event_logged_again_later_counts_once(self):
        log = self.LOG + "a.jsonl"
        self.append(log, self.meta(id="a"), self.count(100, 1), self.count(100, 0.75))
        self.assertEqual(47, self.week())
        self.append(log, self.count(100, 0.5))  # read in a later run
        self.assertEqual(47, self.week())
        self.append(self.LOG + "b.jsonl", self.fork("a", "b"), self.count(100, 1), self.count(100, 0.75))
        self.assertEqual(47, self.week())

    def session(self, thread, root="p", **fields):
        return self.meta(0.5, id=thread, session_id=root, **fields)

    def test_copied_history_with_new_times_counts_once(self):
        self.append(self.LOG + "p.jsonl", self.session("p"), self.count(100, 1), self.count(200, 1))
        self.append(self.LOG + "c.jsonl", self.session("c", forked_from_id="p"), self.session("p"),
                    self.count(100, 0.4), self.count(200, 0.4), self.count(300, 0.4))
        self.assertEqual(141, self.week())
        self.assertEqual(141, self.week())
        self.assertEqual({"x4:"}, {i[:3] for i in self.codex_ids()})

    def test_three_levels_of_forks_with_new_times(self):
        self.append(self.LOG + "a.jsonl", self.session("a", "a"), self.count(100, 1))
        self.append(self.LOG + "b.jsonl", self.session("b", "a", forked_from_id="a"), self.count(100, 0.75),
                    self.count(200, 0.75))
        self.append(self.LOG + "c.jsonl", self.session("c", "a", forked_from_id="b"),
                    self.session("other", "other"),  # a copied meta line is not this log's own
                    self.count(100, 0.4), self.count(200, 0.4), self.count(300, 0.4))
        self.assertEqual(141, self.week())

    def test_sub_agents_share_the_session_and_count_their_own(self):
        self.append(self.LOG + "p.jsonl", self.session("p"), self.count(100), self.count(200))
        self.append(self.LOG + "s.jsonl", self.session("s", parent_thread_id="p"),
                    self.count(50), self.count(150))
        self.assertEqual(188, self.week())

    def test_logs_without_session_id_keep_time_and_counters(self):
        self.append(self.LOG + "a.jsonl", self.meta(id="a"), self.count(100, 1))
        self.append(self.LOG + "b.jsonl", self.meta(id="b"), self.count(100, 1), self.count(200, 0.5))
        self.assertEqual(94, self.week())
        self.assertEqual({"x3:"}, {i[:3] for i in self.codex_ids()})

    def codex_ids(self):
        with sqlite3.connect(os.path.join(self.home, ".cache/caimander/state.db")) as db:
            return [r[0] for r in db.execute("SELECT id FROM entries WHERE source = 'codex'")]

    def test_same_numbers_at_another_time_count_again(self):
        self.append(self.LOG + "a.jsonl", self.meta(id="a"), self.count(100, 1))
        self.append(self.LOG + "b.jsonl", self.meta(id="b"), self.count(100, 0.5))
        self.assertEqual(94, self.week())

    def test_a_log_without_meta_removes_nothing(self):
        self.append(self.LOG + "a.jsonl", self.meta(id="a"), self.count(100, 1))
        self.append(self.LOG + "b.jsonl", self.meta(id="b"), self.count(100, 0.5))
        self.assertEqual(94, self.week())
        self.append(self.LOG + "0.jsonl", self.count(100, 1), self.count(200, 0.75))  # no session_meta
        self.assertEqual(141, self.week())  # the copy of a's event is not counted, the other one is added
        self.assertEqual(141, self.week())

    def test_older_codex_rows_are_replaced_once_and_nothing_else_changes(self):
        log, other = self.LOG + "a.jsonl", ".claude/projects/p/s1.jsonl"
        self.append(log, self.meta(id="a", session_id="a"), self.count(100))
        self.append(other, self.assistant("m1", 5))
        status = snap("demo-dev", "acme", "oauth")
        self.run_usage(status)
        state = os.path.join(self.home, ".cache/caimander/state.db")

        def ledger():
            with sqlite3.connect(state) as db:
                memo = json.loads(db.execute("SELECT value FROM memo").fetchone()[0])
                return memo, sorted(db.execute("SELECT * FROM entries").fetchall())

        def insert(row_id, source):
            with sqlite3.connect(state) as db:
                db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (row_id, source, NOW.date().isoformat(), source, None, None,
                            "unknown", 30, 7, 10, 60, NOW.timestamp()))

        # what older versions left behind: their codex ids, and the flag of the x3 upgrade
        memo, rows = ledger()
        kept = [r for r in rows if r[1] != "codex"]
        with sqlite3.connect(state) as db:
            db.execute("DELETE FROM entries WHERE source = 'codex'")
            old = dict(memo)
            old["codex_ids"] = "x3:"
            db.execute("UPDATE memo SET value = ?", (json.dumps(old),))
        insert("x:one", "codex")
        insert("x2:two", "codex")
        insert("x3:three", "codex")
        insert("x:not-codex", "records")
        for _ in range(2):
            self.run_usage(status)
            after, rows = ledger()
            self.assertEqual(["x4:"], [r[0][:3] for r in rows if r[1] == "codex"])
            self.assertEqual(sorted(kept), [r for r in rows if r[1] == "claude"])
            self.assertEqual(["x:not-codex"], [r[0] for r in rows if r[1] == "records"])
            self.assertEqual(memo["doing"], after["doing"])
            self.assertEqual(memo["files"], after["files"])
        insert("x:later", "codex")  # the flag is set: no second clean-up
        self.run_usage(status)
        self.assertIn("x:later", [r[0] for r in ledger()[1]])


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
