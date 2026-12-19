import os
import time
import unittest
from datetime import datetime
from unittest import mock

from types import SimpleNamespace

from caimander import board, config, i18n
from caimander.config import Pool
from caimander.usage import report

H = 3600
T0 = 1_800_000_000  # an arbitrary instant; windows depend on differences only


def cfg(**kw):
    return config.Config(machine="laptop", status_dirs=(), budgets={}, herdr=False, **kw)


class WindowOfTest(unittest.TestCase):
    def test_a_window_starts_at_the_first_use_and_lasts_the_hours(self):
        events = [(T0, 10), (T0 + 2 * H, 5)]
        self.assertEqual((T0, 15), report.window_of(events, 5, T0 + 3 * H))

    def test_use_exactly_at_the_boundary_starts_the_next_window(self):
        events = [(T0, 10), (T0 + 5 * H, 7)]
        self.assertEqual((T0 + 5 * H, 7), report.window_of(events, 5, T0 + 5 * H))
        self.assertEqual((T0, 10), report.window_of(events, 5, T0 + 5 * H - 1))

    def test_across_windows_only_the_current_one_counts(self):
        events = [(T0, 10), (T0 + 4 * H, 1), (T0 + 6 * H, 100), (T0 + 8 * H, 20), (T0 + 11 * H, 3)]
        # windows: [T0, T0+5h) = 11, [T0+6h, T0+11h) = 120, [T0+11h, ...) = 3
        self.assertEqual((T0 + 6 * H, 120), report.window_of(events, 5, T0 + 10 * H))
        self.assertEqual((T0 + 11 * H, 3), report.window_of(events, 5, T0 + 12 * H))

    def test_no_window_between_windows_or_without_use(self):
        events = [(T0, 10)]
        self.assertEqual((None, 0), report.window_of(events, 5, T0 + 5 * H))   # ended: the next starts with a message
        self.assertEqual((None, 0), report.window_of(events, 5, T0 + 9 * H))   # nothing in the middle
        self.assertEqual((None, 0), report.window_of([], 5, T0))
        self.assertEqual((None, 0), report.window_of([(T0 + H, 1)], 5, T0))    # a use in the future is ignored

    def test_unsorted_events_give_the_same_answer(self):
        events = [(T0 + 6 * H, 100), (T0, 10), (T0 + 4 * H, 1)]
        self.assertEqual((T0 + 6 * H, 100), report.window_of(events, 5, T0 + 7 * H))


class TableTest(unittest.TestCase):
    pools = (Pool("claude", 1000, ("claude-",), 5, 200), Pool("codex", 500, ("gpt-",)))
    totals = {("2026-12-16", "laptop", "a", "acme", "f", "claude-x"): [10, 0, 0, 0],
              ("2026-12-16", "laptop", "a", "acme", "f", "gpt-x"): [10, 0, 0, 0]}

    def table(self, events, now=T0 + H):
        return {p["name"]: p for p in report.pools_table(self.totals, __import__("datetime").date(2026, 12, 16),
                                                         cfg(pools=self.pools), events, now)}

    def test_window_field_only_for_a_pool_with_window_hours(self):
        t = self.table({"claude": [(T0, 40)]})
        self.assertIsNone(t["codex"]["window"])
        w = t["claude"]["window"]
        self.assertEqual((5, 40, 200), (w["hours"], w["used"], w["limit"]))
        self.assertEqual(w["resets_at"], datetime.fromtimestamp(T0 + 5 * H).astimezone().isoformat(timespec="seconds"))

    def test_idle_window_has_no_times(self):
        w = self.table({}, now=T0)["claude"]["window"]
        self.assertEqual((0, None, None), (w["used"], w["start"], w["resets_at"]))

    def test_times_follow_the_local_time_zone(self):
        old = os.environ.get("TZ")
        try:
            seen = {}
            for zone in ("Asia/Taipei", "UTC"):
                os.environ["TZ"] = zone
                time.tzset()
                w = self.table({"claude": [(T0, 1)]})["claude"]["window"]
                seen[zone] = w["resets_at"]
                self.assertEqual(datetime.fromtimestamp(T0 + 5 * H).astimezone().isoformat(timespec="seconds"), w["resets_at"])
            self.assertTrue(seen["Asia/Taipei"].endswith("+08:00") and seen["UTC"].endswith("+00:00"))
            self.assertNotEqual(seen["Asia/Taipei"], seen["UTC"])
        finally:
            if old is None:
                os.environ.pop("TZ", None)
            else:
                os.environ["TZ"] = old
            time.tzset()


class ConfigTest(unittest.TestCase):
    def test_window_fields(self):
        p = config._pools({"c": {"weekly_tokens": 9, "models": ["x"], "window_hours": 5, "window_tokens": 3}})[0]
        self.assertEqual((5, 3), (p.window_hours, p.window_tokens))
        self.assertEqual((None, None), config._pools({"c": {"weekly_tokens": 9, "models": ["x"]}})[0][3:])
        for bad in ({"window_tokens": 3}, {"window_hours": 0}, {"window_hours": 169}, {"window_hours": True},
                    {"window_hours": 5, "window_tokens": 0}, {"window_hours": 5.5}):
            with self.assertRaises(ValueError):
                config._pools({"c": dict({"weekly_tokens": 9, "models": ["x"]}, **bad)})


class BoardTest(unittest.TestCase):
    def row(self, window, lang="en"):
        pool = dict(name="claude", budget=1000, measured=True, used=100, level="ok", remaining=900, per_day_avg=10,
                    over_day=None, projected_end=None, committed=0, over_committed=None, by_project=[], window=window)
        i18n.set_lang(lang)
        try:
            return board.pool_row(SimpleNamespace(pools=(pool,)))
        finally:
            i18n.set_lang("en")

    def test_text_for_running_idle_and_no_limit(self):
        start = datetime.fromtimestamp(T0).astimezone()
        run = dict(hours=5, used=50, limit=200, start=start.isoformat(), resets_at=datetime.fromtimestamp(T0 + 5 * H).astimezone().isoformat())
        html = self.row(run)
        self.assertIn("25%", html)
        self.assertIn(datetime.fromtimestamp(T0 + 5 * H).strftime("%H:%M"), html)
        self.assertIn("not an official figure", html)
        idle = self.row(dict(run, used=0, start=None, resets_at=None))
        self.assertIn("next window starts with the next message", idle)
        nolimit = self.row(dict(run, limit=None))
        self.assertNotIn("bw", nolimit)
        self.assertEqual(-1, self.row(None).find("pw"))
        zh = self.row(run, "zh-Hant")
        self.assertIn("本段", zh)
        self.assertIn("不是供應商的官方數字", zh)


class LedgerTest(unittest.TestCase):
    def test_events_come_from_the_ledger_times_of_the_pools_models_only(self):
        import sqlite3
        import tempfile
        from caimander import usage
        with tempfile.TemporaryDirectory() as home:
            cache = os.path.join(home, "c")
            os.makedirs(cache)
            db = sqlite3.connect(os.path.join(cache, "state.db"))
            db.execute(usage.ENTRIES)
            now = T0 + 10 * H
            rows = [("a", "claude", "d", "ag", "p", "f", "claude-x", 5, 3, 2, 99, T0 + 9 * H),     # counted: 10 (cache read not)
                    ("b", "claude", "d", "ag", "p", "f", "gpt-x", 7, 0, 0, 0, T0 + 9 * H),          # another pool
                    ("c", "claude", "d", "ag", "p", "f", "claude-x", 1, 0, 0, 0, T0 - 40 * 86400),  # too old
                    ("d", "claude", "d", "ag", "p", "f", "claude-x", 4, 0, 0, 0, None)]             # no exact time
            db.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            db.commit()
            db.close()
            c = cfg(pools=(Pool("claude", 1000, ("claude-",), 5, None), Pool("codex", 500, ("gpt-",))))
            with mock.patch.object(usage, "CACHE_DIR", cache):
                self.assertEqual({"claude": [(T0 + 9 * H, 10)]}, usage._window_events(c, now - 21 * 86400))
                self.assertEqual({}, usage._window_events(cfg(pools=(Pool("claude", 1, ("claude-",)),)), 0))


class CarryOnTest(unittest.TestCase):
    H5 = 5 * H

    def test_continuous_use_for_30_days_has_one_start_however_the_floor_moves(self):
        # one use every hour for 30 days: windows are [0,5h), [5h,10h)... from the very first use
        events = [(T0 + n * H, 1) for n in range(30 * 24)]
        truth = lambda now: report.window_of(events, 5, now)
        anchor = None
        for step in range(30 * 24 - 1):                       # a scan every hour; the floor (21 days) moves with it
            now = T0 + step * H + H // 2
            floor = now - 21 * 86400
            seen = [e for e in events if e[0] >= (anchor if anchor is not None else floor)]
            self.assertEqual(truth(now), report.window_of(seen, 5, now), step)
            last = report.last_window_start(seen, 5, now)
            anchor = last if last is not None else anchor
            self.assertEqual(0, (anchor - T0) % self.H5)       # always one of the real starts, never a shifted one

    def test_without_the_carried_start_a_moving_floor_would_shift_the_windows(self):
        events = [(T0 + n * H, 1) for n in range(30 * 24)]
        now = T0 + 29 * 24 * H + 30 * 60
        floor = now - 21 * 86400
        shifted = report.window_of([e for e in events if e[0] >= floor], 5, now)
        self.assertNotEqual(report.window_of(events, 5, now), shifted)   # the case P1 closes

    def test_the_start_is_kept_in_the_ledger_and_dropped_when_the_length_changes(self):
        import tempfile
        from caimander import usage
        with tempfile.TemporaryDirectory() as cache:
            c = cfg(pools=(Pool("claude", 1000, ("claude-",), 5, None),))
            with mock.patch.object(usage, "CACHE_DIR", cache):
                self.assertEqual({}, usage._anchors(c, 0))
                usage._anchors(c, 0, {"claude": T0})
                self.assertEqual({"claude": T0}, usage._anchors(c, 0))
                self.assertEqual({}, usage._anchors(c, T0 + 1))                     # older than the ledger keeps
                c3 = cfg(pools=(Pool("claude", 1000, ("claude-",), 3, None),))
                self.assertEqual({}, usage._anchors(c3, 0))                          # another length: start again

    def test_events_before_the_carried_start_are_not_asked_for(self):
        import sqlite3
        import tempfile
        from caimander import usage
        with tempfile.TemporaryDirectory() as cache:
            db = sqlite3.connect(os.path.join(cache, "state.db"))
            db.execute(usage.ENTRIES)
            db.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           [(str(n), "claude", "d", "ag", "p", "f", "claude-x", 1, 0, 0, 0, T0 + n * H) for n in range(10)])
            db.commit()
            db.close()
            c = cfg(pools=(Pool("claude", 1000, ("claude-",), 5, None),))
            with mock.patch.object(usage, "CACHE_DIR", cache):
                got = usage._window_events(c, T0, {"claude": T0 + 7 * H})
            self.assertEqual([T0 + n * H for n in (7, 8, 9)], [at for at, _ in got["claude"]])


class ResetDayTest(unittest.TestCase):
    def test_a_reset_on_another_day_shows_the_day(self):
        pool = dict(name="claude", budget=1000, measured=True, used=100, level="ok", remaining=900, per_day_avg=10,
                    over_day=None, projected_end=None, committed=0, over_committed=None, by_project=[])
        now = datetime.now().astimezone()
        for hours, expect_day in ((0, False), (30, True)):
            end = now.replace(hour=12, minute=0, second=0, microsecond=0) + __import__("datetime").timedelta(hours=hours)
            win = dict(hours=5, used=1, limit=None, start=now.isoformat(), resets_at=end.isoformat())
            i18n.set_lang("en")
            html = board.pool_row(SimpleNamespace(pools=(dict(pool, window=win),)))
            shown = i18n.when(end.date())
            self.assertEqual(expect_day, shown in html, (hours, shown))


class NoWindowNoTableTest(unittest.TestCase):
    def test_a_config_without_windows_adds_nothing_to_the_ledger(self):
        import sqlite3
        import tempfile
        from caimander import usage
        with tempfile.TemporaryDirectory() as cache:
            c = cfg(pools=(Pool("claude", 1000, ("claude-",)),))
            with mock.patch.object(usage, "CACHE_DIR", cache):
                usage._pools({}, __import__("datetime").date(2026, 12, 16), c, T0)
            self.assertFalse(os.path.exists(os.path.join(cache, "state.db")))
