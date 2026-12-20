"""Rows of a remote are kept by the day of this machine's clock: from the oldest day to tomorrow (a day of slack), in any zone,
at midnight, at the start and the end of a month and of a year."""
import os
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

from caimander.usage import remote


def row(day):
    return {"date": day, "agent": "far-dev", "project": "acme", "feature": "login", "model": "m", "input": 1, "output": 0,
            "cache_write": 0, "cache_read": 0}


class DatesTest(unittest.TestCase):
    def setUp(self):
        self.zone = os.environ.get("TZ")
        self.addCleanup(self.restore)

    def restore(self):
        if self.zone is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self.zone
        time.tzset()

    def kept(self, now, days):
        answer = {"rows": [row(d) for d in days], "invalid_lines": 0, "truncated_files": 0}
        config = mock.Mock(remotes=[mock.Mock(machine="far", usage=True)])
        with mock.patch.object(remote, "load", return_value=(answer, now)):
            found, *_ = remote.rows(config, "cache", now, (now.astimezone().date() - timedelta(days=7)))
        return [r["date"] for r in found]

    def test_the_local_day_decides_in_every_zone_at_every_edge(self):
        edges = ["2026-12-20T23:59:30", "2026-12-21T00:00:30", "2026-12-21T00:25:00", "2026-12-31T23:59:59", "2027-01-01T00:00:01",
                 "2026-02-28T23:59:59", "2028-02-28T23:59:59", "2028-02-29T00:00:00", "2026-03-01T00:00:00", "2026-07-31T23:30:00"]
        for zone in ("UTC", "Asia/Taipei", "Pacific/Kiritimati", "America/Los_Angeles", "Pacific/Pago_Pago"):
            os.environ["TZ"] = zone
            time.tzset()
            for edge in edges:
                now = datetime.fromisoformat(edge).astimezone()   # the wall time of this zone
                today = now.date()
                days = [(today + timedelta(days=n)).isoformat() for n in (-8, -7, -1, 0, 1, 2)]
                self.assertEqual(days[1:5], self.kept(now, days), (zone, edge))   # older than the floor and two days ahead are dropped
