"""Own tests of part 3: python3 -m unittest test_notify"""
import json
import os
import re
import sys
import threading
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import harness  # noqa: E402

harness.CMD[:] = [sys.executable, os.path.join(HERE, "roommeter.py")]


class Base(unittest.TestCase):
    def setUp(self):
        self.s = harness.Server()
        self.addCleanup(self.s.close)
        self.o = self.s.owner()
        self.pid, self.units, self.tenants = self.s.setup(self.o, units=2, tenants=2, monthly_rent=1000, due_day=5)
        self.t1 = self.s.login(("t1", "tenantpass1"))

    def ok(self, status, method, path, body=None, client=None):
        got, doc = (client or self.o).json(method, path, body)
        self.assertEqual(got, status, "%s %s: %r" % (method, path, doc))
        return doc

    def generate(self, month="2031-07", when="2031-06-25T02:00:00Z"):
        self.s.set_clock(when)
        return self.ok(201, "POST", "/api/invoices/generate", {"month": month})["invoices"]

    def tick(self, when=None):
        if when:
            self.s.set_clock(when)
        return self.ok(200, "POST", "/api/notifications/tick")

    def kinds(self):
        return [n["kind"] for n in self.ok(200, "GET", "/api/me/notifications", client=self.t1)]


class Notifications(Base):
    def test_quiet_time_and_latest_overdue_only(self):
        self.generate(when="2031-06-25T15:00:00Z")  # 23:00 in Taipei
        self.assertEqual((self.kinds(), self.s.outbox_lines()), (["issued"], []))
        self.assertEqual(self.tick("2031-06-25T23:59:00Z")["sent"], 0)
        self.assertEqual(self.tick("2031-06-26T00:00:00Z")["sent"], 2)
        self.ok(200, "PUT", "/api/notification-rules", {"send_time": "23:00"})
        # due_soon of 07-02 at 23:00 moves to 07-03 08:00 local, which is 00:00 UTC
        self.assertEqual(self.tick("2031-07-02T23:59:00Z")["created"], 0)
        self.assertEqual(self.tick("2031-07-03T00:00:00Z")["created"], 2)
        self.tick("2031-07-20T02:00:00Z")
        self.assertEqual(self.kinds().count("overdue"), 1)
        self.assertEqual(self.tick()["created"], 0)

    def test_retries_until_failed(self):
        self.s.outbox_fail(True)
        self.generate()
        self.assertEqual(self.tick("2031-06-25T02:29:00Z")["retried"], 0)
        self.assertEqual(self.tick("2031-06-25T02:30:00Z"),
                         {"created": 0, "sent": 0, "retried": 2, "failed": 0, "voided": 0, "cancelled": 0})
        self.assertEqual(self.tick("2031-06-25T03:00:00Z")["failed"], 2)
        rows = self.ok(200, "GET", "/api/notifications?status=failed")
        self.assertEqual([(r["attempts"], bool(r["last_error"])) for r in rows], [(3, True)] * 2)
        self.s.outbox_fail(False)
        self.assertEqual(self.tick("2031-06-25T04:00:00Z")["sent"], 0)

    def test_void_and_cancel(self):
        self.s.outbox_fail(True)
        first, second = self.generate()
        self.ok(200, "POST", "/api/invoices/%d/regenerate" % first["id"])
        rows = self.ok(200, "GET", "/api/notifications?tenant_id=%d" % first["tenant_id"])
        self.assertEqual([(r["kind"], r["status"]) for r in rows], [("correction", "pending"), ("issued", "voided")])
        notes = self.ok(200, "GET", "/api/me/notifications", client=self.t1)
        self.assertEqual([(n["kind"], n["voided"]) for n in notes], [("correction", False), ("issued", True)])
        self.assertEqual(notes[0]["content"]["old_total"], 1000)
        self.assertEqual(self.tick()["voided"], 1)
        self.assertEqual(self.tick()["voided"], 0)
        self.tick("2031-07-02T02:00:00Z")  # due_soon, delivery fails
        self.ok(201, "POST", "/api/invoices/%d/payments" % first["id"], {"amount": 1000, "date": "2031-07-02"})
        self.assertEqual(self.tick("2031-07-02T03:00:00Z")["cancelled"], 1)

    def test_once_across_ticks_restart_and_cli(self):
        self.generate()
        self.s.set_clock("2031-07-10T02:00:00Z")
        results = []
        workers = [threading.Thread(target=lambda: results.append(self.tick())) for _ in range(4)]
        workers.append(threading.Thread(target=lambda: results.append(json.loads(self.s.cli("tick")[1]))))
        for w in workers:
            w.start()
        for w in workers:
            w.join()
        self.assertEqual(sum(r["created"] for r in results), 6)
        self.assertEqual(len(self.s.outbox_lines()), 8)
        code, out, err = self.s.cli("tick")
        self.assertEqual((code, json.loads(out)["created"]), (0, 0), err)

    def test_rules_prefs_and_scope(self):
        for bad in ({"before_days": 31}, {"send_time": "9:00"}, {"timezone": "Mars/Base"}, {"other": 1},
                    {"max_attempts": True}):
            self.ok(400, "PUT", "/api/notification-rules", bad)
        care = self.s.caretaker(self.o)
        self.ok(403, "PUT", "/api/notification-rules", {}, care)
        self.ok(403, "GET", "/api/notifications", client=self.t1)
        self.ok(400, "PUT", "/api/me/notification-prefs", {"disabled": ["nothing"]}, self.t1)
        self.ok(200, "PUT", "/api/me/notification-prefs", {"disabled": ["issued"]}, self.t1)
        self.generate()
        self.assertEqual(self.kinds(), [])
        self.assertEqual(self.ok(200, "GET", "/api/notifications", client=care), [])
        other = self.s.owner("owner2", "ownerpass2")
        self.assertEqual(self.ok(200, "GET", "/api/notifications", client=other), [])
        self.ok(404, "GET", "/api/notifications?tenant_id=%d" % self.tenants[0]["id"], client=other)
        self.assertEqual(self.ok(200, "POST", "/api/notifications/tick", {}, other)["created"], 0)

    def test_pages(self):
        self.generate()
        for client in (self.o, self.t1):
            status, _, raw = client.req("GET", "/notifications")
            page = raw.decode()
            self.assertEqual(status, 200)
            ids = re.findall(r'\sid="([^"]+)"', page)
            self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn("T2", page)
        self.assertNotIn("/api/notifications", page)
        self.assertIn("cannot be turned off", page)


class Water(Base):
    def setUp(self):
        super().setUp()
        self.meter = self.ok(201, "POST", "/api/properties/%d/meters" % self.pid, {"name": "W", "service": "water"})
        self.rate = self.ok(201, "POST", "/api/properties/%d/rates" % self.pid,
                            {"name": "w", "service": "water", "kind": "flat", "flat": {"summer": "1", "nonsummer": "1"}})

    def post(self, status, start, end, service="water"):
        return self.ok(status, "POST", "/api/properties/%d/periods" % self.pid,
                       {"service": service, "start": start, "end": end, "rate_id": self.rate["id"],
                        "readings": [{"meter_id": self.meter["id"], "start": 0, "end": 11}]})

    def test_water(self):
        self.ok(400, "POST", "/api/properties/%d/meters" % self.pid, {"name": "x", "service": "water", "kind": "unit"})
        self.ok(400, "POST", "/api/properties/%d/units" % self.pid, {"name": "x", "service": "water"})
        for start, end in (("2031-07-01", "2031-07-27"), ("2031-07-01", "2031-09-01")):
            self.assertEqual(self.post(400, start, end)["error"], "bad_period")
        made = self.post(201, "2031-07-01", "2031-07-28")
        self.assertEqual([t["total"] for t in made["bill"]["tenants"]], [6, 5])
        rate = self.ok(200, "GET", "/api/properties/%d/rates" % self.pid)[0]
        self.ok(201, "POST", "/api/properties/%d/periods" % self.pid,
                {"start": "2031-07-01", "end": "2031-07-28", "rate_id": rate["id"],
                 "readings": [{"meter_id": u["meter_id"], "start": 0, "end": 1} for u in self.units]})
        listed = self.ok(200, "GET", "/api/tenants/%d/statements" % self.tenants[0]["id"])
        self.assertEqual([x["service"] for x in listed], ["power", "water"])
        self.ok(200, "POST", "/api/periods/%d/settle" % made["id"])
        lines = self.generate()[0]["lines"]
        self.assertEqual([x["type"] for x in lines], ["rent", "water"])
        for path in ("/properties/%d" % self.pid, "/periods/%d" % made["id"], "/periods/%d/readings" % made["id"],
                     "/periods/new/readings?property=%d&service=water" % self.pid):
            status, _, raw = self.o.req("GET", path)
            ids = re.findall(r'\sid="([^"]+)"', raw.decode())
            self.assertEqual((status, len(ids)), (200, len(set(ids))), path)


if __name__ == "__main__":
    unittest.main()
