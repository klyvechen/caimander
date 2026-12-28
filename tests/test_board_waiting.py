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
        waiting.observe(data(agent("demo", "acme"))._replace(at=self.later.at))
        self.assertEqual({}, waiting.read())

    def test_remote_away_and_back(self):
        remote = self.start.agents[0]._replace(machine="remote")
        waiting.observe(data(remote))
        waiting.observe(data(agent("demo", "acme"))._replace(at=NOW + timedelta(days=6)))
        waiting.observe(data(remote)._replace(at=NOW + timedelta(days=6)))
        self.assertEqual([NOW.timestamp()], list(waiting.read().values()))
        waiting.observe(data()._replace(at=NOW + timedelta(days=8)))
        self.assertEqual(1, len(waiting.read()))
        waiting.observe(data()._replace(at=NOW + timedelta(days=13)))
        self.assertEqual({}, waiting.read())

    def test_broken_file_and_state_only_agent_do_not_reset_wait(self):
        waiting.observe(self.start)
        for error in ("bad", "unsupported", "missing", None):
            waiting.observe(data(agent("demo", None, error=error))._replace(at=NOW + timedelta(minutes=1)))
        waiting.observe(self.later)
        self.assertIn(">5h<", board.render_board(self.later, {}))

    def test_done_then_asked_again(self):
        waiting.observe(self.start)
        done = agent("demo", "acme", dict(self.old, status="done"))
        waiting.observe(data(done)._replace(at=NOW + timedelta(minutes=1)))
        self.assertEqual({}, waiting.read())
        waiting.observe(self.later)
        self.assertEqual({self.later.at.timestamp()}, set(waiting.read().values()))

    def test_old_numbers_migrate_without_losing_first_sight(self):
        self.path.parent.mkdir(parents=True)
        key = waiting.key("laptop", "demo", self.old)
        first = (NOW - timedelta(days=20)).timestamp()
        self.path.write_text(json.dumps({key: first}))
        self.assertEqual({key: first}, waiting.read())
        waiting.observe(self.start)
        self.assertEqual({"first": first, "last": int(NOW.timestamp() // 3600) * 3600}, json.loads(self.path.read_text())[key])

    def test_read_only_questions_on_both_pages(self):
        secret = "0123456789abcdef" * 2
        pick = dict(self.old, ask={"options": [{"id": "a", "label": "<Red>"},
                                               {"id": "b", "label": "Blue " + secret}],
                                   "kind": "spend", "text": None})
        write = dict(self.new, ask={"options": None, "kind": None, "text": {"max": 20, "hint": ""}})
        for directory, view in (("/demo", board.Ask("/answer", None, lambda *_: None)),
                                ("/demo", None), ("", board.Ask("/answer", "unused-token", lambda *_: self.fail("remote answer read")))):
            d = data(agent("demo", "acme", pick, write, directory=directory))
            for html in (board.render_board(d, {}, ask=view), board.render_project(d, "acme", {}, ask=view)):
                self.assertIn("Choose · Needs a second confirmation", html)
                self.assertIn("Type an answer", html)
                self.assertIn("<li>&lt;Red&gt;</li><li>Blue ", html)
                self.assertIn("Answer on the computer" if directory else "in the terminal.", html)
                for forbidden in ("<form", "<button", "<input", "unused-token", secret, "<Red>"):
                    self.assertNotIn(forbidden, html)

    def test_first_day_note_and_full_title(self):
        note = i18n.t("board.age_note")
        html = board.render_board(self.later, {})
        self.assertEqual(1, html.count(note))
        self.assertNotIn("Full title", html)
        self.assertNotIn(note, board.render_board(data(), {}))
        waiting.observe(self.start)
        self.assertNotIn(note, board.render_board(self.later, {}))
        d = data(agent("demo", "acme", dict(self.old, title="x" * 70)))
        self.assertIn("<dt>Full title</dt><dd>" + "x" * 70, board.render_board(d, {}))
        self.assertNotIn("Full title", board.render_project(d, "acme", {}))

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
        self.assertIn('Longest wait </span><span aria-hidden="true">—</span><span class="vh">Unknown</span>', board.render_board(self.later, {}))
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
            self.assertEqual(["two", "one"], [entry["card"] for entry in result["waiting"]])
            write.assert_not_called()

    def test_health_groups_and_missing_ages(self):
        stale = agent("old", "demo", task("No ID", "waiting"), stale=True)._replace(updated=NOW - timedelta(days=9))
        d = data(stale, *(agent("stuck%d" % i, "demo", state="blocked") for i in range(4)),
                 *(agent(error, None, error=error) for error in board.ERRORS))
        d = d._replace(problems=("Unavailable <remote>",))
        waiting.observe(d)
        html = board.render_board(d, {})
        self.assertIn('Longest wait </span><span aria-hidden="true">—</span><span class="vh">Unknown</span>', html)
        self.assertIn('href="#health">Needs a look 8</a>', html.split("</header>")[0])
        self.assertIn("Counts may be low", html.split("</header>")[0])
        self.assertIn('<b>demo <small class="blk">Blocked 4</small>', html)
        self.assertIn("<details><summary>Blocked · 4</summary>", html)
        self.assertIn("Outdated files · 1", html)
        self.assertIn("old @ laptop has not updated its status file", html)
        self.assertNotIn("Stale ·", html)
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

    def test_unchanged_hour_and_bounded_cache(self):
        start = self.start._replace(at=NOW.replace(minute=10))
        waiting.observe(start)
        with mock.patch.object(waiting, "write_atomic") as write:
            waiting.observe(start._replace(at=start.at + timedelta(minutes=30)))
            write.assert_not_called()
        size = self.path.stat().st_size
        with mock.patch.object(waiting, "LIMIT", size + 10):
            waiting.observe(data(agent("other", "acme", self.new))._replace(at=start.at + timedelta(hours=1)))
            self.assertEqual([waiting.key("laptop", "other", self.new)], list(waiting.read()))
            self.assertLessEqual(self.path.stat().st_size, waiting.LIMIT)

    def test_observation_failure_does_not_fail_page(self):
        web = server.Board(config.Config("laptop", (), {}, False), "t" * 43)
        with mock.patch("caimander.server.collect", return_value=self.start), \
                mock.patch("caimander.server.usage.safe_update", return_value=None), \
                mock.patch.object(waiting, "observe", side_effect=RuntimeError):
            self.assertEqual(200, web.route("/b/" + web.token + "/", "127.0.0.1")[0])

    def test_done_preview_at_scale(self):
        d = data(*(agent("demo%d" % i, "acme%d" % i, *(
            task("Completed work %d" % j, "done", "task%d-%d" % (i, j)) for j in range(300))) for i in range(60)))
        base = "/b/" + "t" * 43 + "/"
        html = board.render_board(d, {}, base=base)
        self.assertLess(len(html.encode()), 300000)
        self.assertEqual(60, html.count("290 more cards"))
        self.assertIn('href="%sp/acme0#work"' % base, html)
        self.assertIn("Completed work 9<", html)
        self.assertNotIn("Completed work 10<", html)
        self.assertIn("Completed work 299<", board.render_project(d, "acme0", {}))
        self.assertLess(html.index("<h2"), html.index("<h3"))
