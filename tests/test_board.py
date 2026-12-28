import glob
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from unittest import mock

from caimander import board, collect, config, i18n, server, spec
from caimander.mask import mask
from caimander.sources import command, files, ssh
from caimander.sources.base import AgentSnapshot, Unavailable
from caimander.sources.herdr import HerdrSource

NOW = datetime.now(timezone.utc)
KEY = "gh" + "p_" + "a1B2" * 8


def task(title, status="todo", task_id=None, desc=""):
    return {"id": task_id, "title": title, "desc": desc, "status": status}


def agent(name, project, *tasks, **extra):
    return AgentSnapshot("laptop", name, project, updated=NOW, tasks=tasks, **extra)


def data(*agents):
    return collect.Collected(list(agents), (), 1, NOW)


class BoardTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("zh-Hant")

    def test_everything_from_files_is_masked_and_escaped(self):
        evil = "<script>x</script> " + KEY
        d = data(agent("a", "p", task(evil, "waiting", desc=evil)))
        for html in (board.render_board(d, {}, base="/b/t/"), board.render_project(d, "p", {})):
            self.assertNotIn("<script", html)
            self.assertNotIn(KEY, html)
            self.assertIn(i18n.t("masked"), html)

    def test_accepted_fixtures_render_masked_and_escaped(self):
        fixtures = os.path.join(os.path.dirname(__file__), "fixtures", "bad")
        now = datetime.fromisoformat("2026-12-11T22:40:00+08:00")
        paths = glob.glob(os.path.join(fixtures, "ok-*.json"))
        self.assertTrue(paths)
        for path in paths:
            with self.subTest(os.path.basename(path)):
                result = spec.load(path, now=now)
                self.assertEqual("ok", result.status, result.error)
                snap = files.snapshot("laptop", "x", result)
                d = collect.Collected([snap], (), 1, now)
                for html in (board.render_board(d, {}, base="/b/t/"),
                             board.render_project(d, snap.project, {})):
                    self.assertNotIn("<script", html)
                    self.assertNotIn("<img", html)
                    # visible text only: a key-shaped project name may sit in its own link (SPEC 6)
                    text = re.sub(r"<[^>]*>", " ", html)
                    self.assertIsNone(re.search(r"sk-[A-Za-z0-9]{3}|ghp_[A-Za-z0-9]{3}", text))
                    self.assertIsNone(re.search(r"&(?!(amp|lt|gt|quot|#x27);)\w*…", html))

    def test_rank_all_projects_and_links(self):
        d = data(agent("a", "alpha"), agent("b", "beta"), agent("c", "gamma"),
                 agent("d", "zeta", task("t", "waiting")), agent("e", "eta", state="blocked"))
        self.assertEqual(["zeta", "eta", "alpha", "beta", "gamma"],
                         [p.name for p in board.projects(d.agents)])
        html = board.render_board(d, {}, base="/b/t/")
        self.assertEqual(5, html.count('<details class="row project"'))
        self.assertIn('href="/b/t/p/zeta"', html)
        self.assertEqual(["#main", "#health", "#projects", "#health", "#usage"], re.findall(r'href="([^"]*)"', board.render_board(d, {})))  # static file
        self.assertNotIn("<meta http-equiv", html)
        self.assertIsNone(board.render_project(d, "nope", {}))

    def test_shared_task_id_shows_once_and_waiting_wins(self):
        newer = agent("a", "p", task("new", "doing", "x"))
        older = agent("b", "p", task("old", "waiting", "x"))._replace(updated=NOW - timedelta(hours=1))
        (p,) = board.projects([newer, older])
        self.assertEqual([("old", "waiting")], [(t["title"], t["status"]) for t in p.tasks])

    def test_long_title_and_budget_levels(self):
        d = data(agent("a", "p", task("x" * 40)))
        self.assertIn("<summary><span>%s…" % ("x" * 37), board.render_board(d, {}))
        for used, level in ((79, "ok"), (80, "warn"), (101, "over")):
            usage = board.Usage(10, 5, used, {"p": used})
            html = board.render_board(d, {"p": 100}, usage)
            self.assertIn('class="bud %s"' % level, html)
            self.assertIn("比前一週 +100%", html)
        self.assertIn("本週用量讀不到・配額", board.render_board(d, {"p": 100}))

    def test_problems_are_named_without_content(self):
        html = board.render_board(data(AgentSnapshot("laptop", "broken", error="bad")), {})
        self.assertIn("進度檔格式錯誤 1：broken @ laptop", html)

    def test_mask_leaves_normal_text(self):
        for text in ("task-list", "重構 refactor-authentication-middleware-and-session-handling", "v1.2.3"):
            self.assertEqual(text, mask(text))
        for secret in (KEY, "sk-" + "a" * 20, "0" * 40, "Ab1" * 12):
            self.assertNotIn(secret, mask("x " + secret))


class SourceTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("zh-Hant")

    def test_herdr_state_wins_and_missing_file_is_listed(self):
        out = json.dumps({"result": {"agents": [
            {"name": "a", "agent_status": "blocked"}, {"name": "new-pm", "agent_status": "weird"},
            {"agent_status": "idle"}, {"name": "Bad Name"}]}}).encode()
        states = HerdrSource("laptop").parse(out)
        merged = collect.merge([agent("a", "p", state="working")], states)
        self.assertEqual([("a", "blocked", None), ("new-pm", None, "missing")],
                         [(s.agent, s.state, s.error) for s in merged])
        self.assertRaises(Unavailable, HerdrSource("laptop").parse, b"nope")

    def test_remote_script_applies_the_same_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = {"csf": 0, "agent": "a", "project": "p", "updated": NOW.isoformat(), "tasks": []}
            with open(os.path.join(tmp, "a.json"), "w") as f:
                json.dump(good, f)
            os.symlink(os.path.join(tmp, "a.json"), os.path.join(tmp, "link.json"))
            os.mkfifo(os.path.join(tmp, "fifo.json"))
            # The script that would go over ssh, run here instead.
            with mock.patch.object(ssh, "ssh_args", lambda host, cmd: [sys.executable, "-I", "-"]):
                snaps = ssh.SshSource("host", [tmp, tmp + "/missing"], "box").collect()
        self.assertEqual([("a", None), ("fifo", "bad"), ("link", "bad")],
                         [(s.agent, s.error) for s in snaps])
        self.assertRaises(Unavailable, ssh.SshSource("h", [], "box").parse, b"[1]")

    def test_command_limits(self):
        py = [sys.executable, "-c"]
        self.assertEqual(b"hi", command.run(py + ["print('hi', end='')"]))
        for code, limit in (("import time; time.sleep(9)", 100), ("print('x' * 999)", 10),
                            ("raise SystemExit(1)", 100)):
            self.assertRaises(Unavailable, command.run, py + [code], limit=limit, timeout=0.5)
        self.assertRaises(Unavailable, command.run, ["/nonexistent"])

    def test_unreachable_remote_is_a_problem_not_a_crash(self):
        cfg = config.Config("laptop", (), {}, False, (config.Remote("box", "h", ("~",), False),))
        with mock.patch.object(ssh, "ssh_args", lambda host, cmd: ["/nonexistent"]):
            result = collect.collect(cfg)
        self.assertEqual((("讀不到 box",), 1), (result.problems, result.machines))

    def test_unreadable_status_directories_are_reported_and_readable_ones_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = {"csf": 0, "agent": "a", "project": "p", "updated": NOW.isoformat(), "tasks": []}
            with open(os.path.join(tmp, "a.json"), "w") as f:
                json.dump(good, f)
            missing, blocked = os.path.join(tmp, "missing"), os.path.join(tmp, "blocked")
            optional = os.path.join(tmp, ".caimander", "status")
            cfg = config.Config("laptop", (optional, tmp, missing, blocked), {}, False)
            listdir = os.listdir

            def read(path):
                if path == blocked:
                    raise PermissionError(path)
                return listdir(path)

            with mock.patch.dict(os.environ, HOME=tmp), mock.patch.object(os, "listdir", side_effect=read):
                partial = collect.collect(cfg)
                failed = collect.collect(cfg._replace(status_dirs=(optional, missing, blocked)))
                fresh = collect.collect(cfg._replace(status_dirs=(optional,)))
        self.assertEqual(["a"], [a.agent for a in partial.agents])
        self.assertEqual((i18n.t("source.dirs_unreadable", machine="laptop", n=2),), partial.problems)
        self.assertEqual(partial.problems, failed.problems)
        self.assertEqual((1, 0, 1), (partial.machines, failed.machines, fresh.machines))
        self.assertEqual((), fresh.problems)

    def test_unreadable_status_directories_are_reported_and_readable_ones_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = {"csf": 0, "agent": "a", "project": "p", "updated": NOW.isoformat(), "tasks": []}
            with open(os.path.join(tmp, "a.json"), "w") as f:
                json.dump(good, f)
            missing, blocked = os.path.join(tmp, "missing"), os.path.join(tmp, "blocked")
            optional = os.path.join(tmp, ".caimander", "status")
            cfg = config.Config("laptop", (optional, tmp, missing, blocked), {}, False)
            listdir = os.listdir

            def read(path):
                if path == blocked:
                    raise PermissionError(path)
                return listdir(path)

            with mock.patch.dict(os.environ, HOME=tmp), mock.patch.object(os, "listdir", side_effect=read):
                partial = collect.collect(cfg)
                failed = collect.collect(cfg._replace(status_dirs=(optional, missing, blocked)))
                fresh = collect.collect(cfg._replace(status_dirs=(optional,)))
        self.assertEqual(["a"], [a.agent for a in partial.agents])
        self.assertEqual((i18n.t("source.dirs_unreadable", machine="laptop", n=2),), partial.problems)
        self.assertEqual(partial.problems, failed.problems)
        self.assertEqual((1, 0, 1), (partial.machines, failed.machines, fresh.machines))
        self.assertEqual((), fresh.problems)

    def test_config_rejects_option_like_host(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "c.json")
            for remote in ({"machine": "m", "host": "-oProxyCommand=x"}, {"machine": "local", "host": "h"},
                           {"host": "h"}, {"machine": "m", "host": "h", "herdr": 1}):
                with open(path, "w") as f:
                    json.dump({"remotes": [remote]}, f)
                self.assertRaises(ValueError, config.load, path)


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = mock.patch.dict(os.environ, HOME=tmp.name)
        home.start()
        self.addCleanup(home.stop)
        path = os.path.join(tmp.name, "sub", "token")
        self.token = server.load_token(path)
        self.assertEqual((43, 0o600), (len(self.token), os.stat(path).st_mode & 0o777))
        self.assertEqual(self.token, server.load_token(path))
        with open(os.path.join(tmp.name, "a.json"), "w") as f:
            json.dump({"csf": 0, "agent": "a", "project": "p", "updated": NOW.isoformat(), "tasks": []}, f)
        self.server = server.make_server(config.Config("laptop", (tmp.name,), {}, False), self.token, 0)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, method="GET"):
        url = "http://127.0.0.1:%d%s" % (self.server.server_port, path)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=5) as r:
                return r.status, r.headers, r.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read().decode()

    def test_routes_headers_and_methods(self):
        base = "/b/%s/" % self.token
        for path in (base, base + "p/p"):
            status, headers, _ = self.get(path)
            self.assertEqual(200, status)
            for name, value in server.HEADERS:
                self.assertEqual(value, headers[name])
        for path in ("/", "/b/%s" % self.token, base + "p/none", base + "p/..", base + "x",
                     base + "?q=1", "/b/wrong/", "/b/%E4%B8%AD/"):
            self.assertEqual(404, self.get(path)[0], path)
        for method in ("POST", "HEAD", "DELETE", "BREW"):
            self.assertEqual(405, self.get(base, method)[0], method)

    def test_wrong_links_are_limited_but_the_right_one_still_works(self):
        codes = [self.get("/b/wrong/")[0] for _ in range(server.MAX_FAILURES + 2)]
        self.assertEqual((404, 429), (codes[0], codes[-1]))
        self.assertEqual(200, self.get("/b/%s/" % self.token)[0])
