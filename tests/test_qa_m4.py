"""docs/qa/m4-acceptance.md: a lone carriage return and far-future times."""
import json
import unittest

from caimander.usage.common import timestamp
from tests.test_usage import Case, snap


class QaM4Test(Case):
    def test_lone_carriage_return_does_not_hide_later_lines(self):
        line = lambda **f: json.dumps(dict({"csf": 0, "ts": "2026-12-11T10:00:00+08:00", "provider": "anthropic",
                                            "model": "m", "input": 1, "output": 2}, **f)).encode()
        self.append("status/bot.usage.2026-12.jsonl",
                    raw=line(req="a") + b"\rjunk\n" + line(req="c", input=7) + b"\n")
        _, u = self.run_usage(snap("bot"))
        self.assertEqual(1, u.invalid_lines)
        self.assertEqual(7, sum(r["input"] for r in self.rows()))

    def test_far_future_time_is_skipped(self):
        self.assertIsNone(timestamp("9999-12-31T00:00:00Z"))
        self.assertIsNotNone(timestamp("2026-12-11T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
