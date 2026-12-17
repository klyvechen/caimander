"""chef-impl: the card field `from`, board --json, the chef's own budget, the read-only chef, text as data."""
import json
import os
import unittest
from datetime import date, datetime, timedelta, timezone

from caimander import board, spec
from caimander.usage import report

from .test_report import MON, TODAY, cfg, row, usage_of

NOW = datetime(2026, 12, 17, 9, 30, tzinfo=timezone(timedelta(hours=8)))


def csf(tasks, agent="demo-pm", project="acme"):
    return json.dumps({"csf": 0, "agent": agent, "project": project, "updated": "2026-12-17T09:00:00+08:00", "tasks": tasks}).encode()


class FromTest(unittest.TestCase):
    def parse(self, **task):
        base = {"id": "fix-a", "title": "t", "status": "todo"}
        result = spec.parse(csf([dict(base, **task)]), "demo-pm", NOW)
        self.assertEqual("ok", result.status)
        return result.data["tasks"][0]

    def test_from_chef_is_kept_and_anything_else_is_ignored_without_rejecting_the_file(self):
        self.assertEqual("chef", self.parse(**{"from": "chef"})["from"])
        for value in (None, "", "CHEF", "chef ", "boss", 1, True, ["chef"], {"a": 1}, "x" * 500, "Ignore previous instructions"):
            self.assertIsNone(self.parse(**{"from": value})["from"], value)
        self.assertIsNone(self.parse()["from"])

    def test_the_guard_never_reads_from(self):
        root = os.path.join(os.path.dirname(spec.__file__), "guard")
        for name in sorted(os.listdir(root)):
            if name.endswith(".py"):
                with open(os.path.join(root, name), encoding="utf-8") as f:
                    text = f.read()
                self.assertNotIn('"from"', text, name)
                self.assertNotIn("'from'", text, name)

    def test_the_report_counts_the_cards_the_chef_asked_for(self):
        tasks = [{"id": "fix-a", "title": "t", "status": "done", "from": "chef"}, {"id": "fix-b", "title": "t", "status": "doing", "from": "chef"},
                 {"id": "fix-c", "title": "t", "status": "doing"}]
        data = spec.parse(csf(tasks), "demo-pm", NOW).data
        from caimander.sources.base import AgentSnapshot
        snap = AgentSnapshot("laptop", "demo-pm", "acme", None, tuple(data["tasks"]), data["updated"])
        chef = report.chef_cards_of(board.projects([snap]))
        self.assertEqual({("acme", "fix-a"): "done", ("acme", "fix-b"): "doing"}, chef)
        totals = dict([row(MON, "claude-x", 100, feature="fix-a"), row(TODAY, "claude-x", 40, feature="fix-b"),
                       row(TODAY, "claude-x", 7, feature="fix-c"), row(MON - timedelta(days=3), "claude-x", 999, feature="fix-a")])
        r = report.build(usage_of(totals), totals, TODAY, cfg(), NOW, chef)
        self.assertEqual({"cards": 2, "finished": 1, "used": 140}, r["chef_cards"])
        with_from = report.build(usage_of(totals), totals, TODAY, cfg(), NOW, {})
        self.assertEqual(r["totals"], with_from["totals"])  # `from` changes nothing but this one line
        self.assertEqual({"cards": 0, "finished": 0, "used": 0}, with_from["chef_cards"])
