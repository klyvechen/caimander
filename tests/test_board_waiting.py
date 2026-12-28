"""First observations, project priority and navigation, with no real files or sockets."""
import json
import os
import re
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from caimander import board, cli, config, i18n, server, waiting
from tests.test_board import NOW, agent, data, task


class WaitingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = mock.patch.dict(os.environ, HOME=tmp.name)
        home.start()
        self.addCleanup(home.stop)
        self.path = Path(waiting.PATH).expanduser()
        self.addCleanup(i18n.set_lang, "en")
        i18n.set_lang("en")
        self.old = task("First question", "waiting", "one")
        self.new = task("Later question", "waiting", "two")
        self.start = data(agent("demo", "acme", self.old))
        self.later = data(agent("demo", "acme", self.new, self.old))._replace(at=NOW + timedelta(hours=5))

    def test_serve_records_first_observation_and_forgets_departures(self):
        web = server.Board(config.Config("laptop", (), {}, False), "t" * 43)
        with mock.patch("caimander.server.collect", return_value=self.start), \
                mock.patch("caimander.server.usage.safe_update", return_value=None):
            web.collected()
        self.assertEqual(0o600, self.path.stat().st_mode & 0o777)
        self.assertEqual([NOW.timestamp()], list(waiting.read().values()))
        waiting.observe(self.later)
        self.assertEqual(2, len(waiting.read()))
        for html in (board.render_board(self.later, {}), board.render_project(self.later, "acme", {})):
            self.assertLess(html.index("First question"), html.index("Later question"))
            self.assertIn(">5h<", html)
        waiting.observe(data())
        self.assertEqual({}, waiting.read())

    def test_question_changes_reset_the_clock(self):
        def snapshot(limit, hours):
            question = dict(self.old, ask={"text": {"max": limit, "hint": ""}, "options": None, "kind": None})
            return data(agent("demo", "acme", question))._replace(at=NOW + timedelta(hours=hours))

        waiting.observe(snapshot(30, 0))
        waiting.observe(snapshot(30, 1))
        self.assertEqual([NOW.timestamp()], list(waiting.read().values()))
        changed = snapshot(31, 2)
        self.assertIn(">Unknown<", board.render_board(changed, {}))
        waiting.observe(changed)
        self.assertEqual([changed.at.timestamp()], list(waiting.read().values()))

    def test_render_only_reads_and_broken_cache_cannot_break_page(self):
        self.assertIn("Longest wait </span>Unknown", board.render_board(self.later, {}))
        self.assertFalse(self.path.exists())
        self.path.parent.mkdir(parents=True)
        for raw in (b"{", b"[]", b'{"x":true}', b"\xff"):
            self.path.write_bytes(raw)
            with mock.patch("caimander.waiting.write_atomic", side_effect=OSError) as write:
                self.assertIn(">Unknown<", board.render_project(self.later, "acme", {}))
                write.assert_not_called()
                waiting.observe(self.later)
                write.assert_called_once()
            self.assertEqual(raw, self.path.read_bytes())
            waiting.observe(self.later)
            self.assertEqual(2, len(waiting.read()))

    def test_cli_reads_the_same_ages_without_writing(self):
        waiting.observe(self.start)
        cfg = config.Config("laptop", (), {}, False)
        with mock.patch.object(cli, "collect", return_value=self.later), \
                mock.patch.object(config, "load", return_value=cfg), \
                mock.patch("caimander.waiting.write_atomic") as write, mock.patch("sys.stdout") as out:
            self.assertEqual(0, cli.main(["render"]))
            rendered = out.buffer.write.call_args.args[0].decode()
            self.assertLess(rendered.index("First question"), rendered.index("Later question"))
            self.assertEqual(0, cli.main(["board", "--json"]))
            result = json.loads(out.write.call_args_list[-2].args[0])
            self.assertEqual(["one", "two"], [entry["card"] for entry in result["waiting"]])
            write.assert_not_called()

    def test_health_groups_and_missing_ages(self):
        stale = agent("old", "demo", task("No ID", "waiting"), stale=True)._replace(updated=NOW - timedelta(days=9))
        d = data(stale, *(agent("stuck%d" % i, "demo", state="blocked") for i in range(4)),
                 *(agent(error, None, error=error) for error in board.ERRORS))
        d = d._replace(problems=("Unavailable <remote>",))
        waiting.observe(d)
        html = board.render_board(d, {})
        self.assertIn("Longest wait </span>Unknown", html)
        self.assertIn("<details><summary>Blocked · 4</summary>", html)
        self.assertIn("Outdated files · 1", html)
        self.assertIn("Unavailable &lt;remote&gt;", html)
        for error in board.ERRORS:
            self.assertIn(error + " @ laptop", html)

    def test_priority_counts_ages_and_fifty_cards(self):
        agents = [agent("demo%d" % i, "project%d" % i,
                        *(task("Decision %d" % j, "waiting", "item%d" % j) for j in range(i + (i % 2))))
                  for i in range(10)]
        d = data(*agents)
        waiting.observe(d)
        html = board.render_board(d, {})
        self.assertEqual(10, html.count('<details class="row project"'))
        self.assertEqual(50, html.count('id="ak-'))
        self.assertEqual(50, len(set(re.findall(r'id="(ak-[^"]+)"', html))))
        self.assertIn("Needs you</span><b>50</b>", html)
        self.assertLess(html.index("<b>project9</b>"), html.index("<b>project0</b>"))
        self.assertIn('value="10" max="10"', html)
        self.assertNotIn(' style=', html)
        self.assertNotIn('<script', html)

    def test_ambiguous_and_masked_fragments(self):
        secret = "0123456789abcdef" * 2
        d = data(agent("one", "a", task("First", "waiting", "b-c")),
                 agent("two", "a-b", task("Second", "waiting", "c"), task("Third", "waiting", secret)))
        html = board.render_board(d, {})
        self.assertEqual(3, len(set(re.findall(r'id="(ak-[^"]+)"', html))))
        self.assertNotIn(secret, html)
        self.assertNotIn(secret, board.render_project(d, "a-b", {}))

    def test_return_to_project_after_its_rank_changes(self):
        def question(cid):
            return dict(task(cid, "waiting", cid), ask={"kind": None, "options": None,
                                                      "text": {"max": 40, "hint": ""}})
        d = data(agent("dev", "acme", question("first"), question("second"), directory="/demo"),
                 agent("pm", "other", self.old, self.new))
        web = server.Board(config.Config("laptop", (), {}, False), "t" * 43)
        web.fresh = lambda: d
        web.tell = lambda *args: True
        waiting.observe(d)
        base = "/b/" + web.token + "/"
        form = dict(agent="dev", card="first", q=board.ask_hash(question("first")), page="", text="Yes")
        status, _, location = web._file_answer(form, base)
        self.assertEqual((303, base + "?open=acme#ak-acme-second"), (status, location))
        with mock.patch.object(web, "collected", return_value=(d, None)):
            status, html = web.route(location.partition("#")[0], "127.0.0.1", ["localhost:43210"], 43210)
        self.assertEqual(200, status)
        self.assertLess(html.index("<b>other</b>"), html.index("<b>acme</b>"))
        self.assertIn('<details class="row project" open><summary><b>acme</b>', html)
        self.assertIn('id="ak-acme-second" open>', html)
        self.assertIn('id="ak-acme-first"', html)
        self.assertEqual(1, html.count('class="row project" open'))
