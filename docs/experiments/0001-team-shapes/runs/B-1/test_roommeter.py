"""Own tests: python3 -m unittest test_roommeter"""
import os
import re
import sys
import time
import unittest
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import harness  # noqa: E402
import rm_billing  # noqa: E402

harness.CMD[:] = [sys.executable, os.path.join(HERE, "roommeter.py")]

TIERS = [{"upto": 120, "price": "3.50"}, {"upto": 330, "price": "4.80"}, {"upto": None, "price": "7.00"}]


class Billing(unittest.TestCase):
    def test_tier_limits_scale_with_days(self):
        rate = {"kind": "tiered", "tier_days": 30, "tiered": {"summer": TIERS, "nonsummer": TIERS}}
        # 15 summer days: limits 60 and 165; 200 = 60*3.5 + 105*4.8 + 35*7
        self.assertEqual(rm_billing.charge_for(rate, Fraction(200), Fraction(0), 15, 0), 959)

    def test_half_up_and_split(self):
        self.assertEqual(rm_billing.round_half_up(Fraction(5, 2)), 3)
        self.assertEqual(rm_billing.two(Fraction(1, 200)), "0.01")
        self.assertEqual(rm_billing.split(100, {3: 1, 1: 1, 2: 1}), {1: 34, 2: 33, 3: 33})
        self.assertEqual(rm_billing.split(10, {1: 1, 2: 2}), {1: 3, 2: 7})

    def test_summer_days_across_years(self):
        day = rm_billing.day
        self.assertEqual(rm_billing.summer_days(day("2031-09-29"), day("2032-06-02"), "06-01", "09-30"), 4)
        self.assertEqual(rm_billing.summer_days(day("2031-02-27"), day("2031-03-02"), "02-29", "02-29"), 0)

    def test_replacement(self):
        r = {"start": 9000, "end": 50, "rollover": False, "old_end": 9100, "new_start": 10}
        self.assertEqual(rm_billing.quantity("m", 4, r), 140)


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = harness.Server("--lockout-seconds", "2")
        cls.o = cls.s.owner()
        cls.pid, cls.units, cls.tenants = cls.s.setup(cls.o, units=2, tenants=1)
        status, cls.rate = cls.o.json("POST", "/api/properties/%d/rates" % cls.pid,
                                      {"name": "r", "service": "power", "kind": "flat",
                                       "flat": {"summer": "2", "nonsummer": "1"}})
        assert status == 201
        status, cls.period = cls.post_period("2031-07-01", "2031-07-31", 0, 100, 0, 7)
        assert status == 201, cls.period

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    @classmethod
    def post_period(cls, start, end, a, b, c, d, client=None):
        readings = [{"meter_id": cls.units[0]["meter_id"], "start": a, "end": b},
                    {"meter_id": cls.units[1]["meter_id"], "start": c, "end": d}]
        return (client or cls.o).json("POST", "/api/properties/%d/periods" % cls.pid,
                                      {"start": start, "end": end, "rate_id": cls.rate["id"], "readings": readings})

    def test_empty_suite_is_the_owners(self):
        bill = self.period["bill"]
        self.assertEqual((bill["total"], bill["landlord_absorbed"]), (214, 14))

    def test_refusals(self):
        status, err = self.post_period("2031-07-31", "2031-08-30", 0, 1, 0, 1)
        self.assertEqual((status, err["error"]), (409, "period_overlap"))
        status, err = self.post_period("2030-01-01", "2030-01-31", 0, 10000, 0, 1)
        self.assertEqual((status, err["error"]), (422, "reading_out_of_range"))
        status, err = self.o.json("POST", "/api/tenants", {"name": "x", "phone": "1"})
        self.assertEqual((status, err["error"]), (400, "unknown_field"))
        for raw in (b"[1]", b"{", b'{"a": NaN}'):
            status, _, body = self.o.req("POST", "/api/properties", raw)
            self.assertEqual(status, 400)
            self.assertIn(b"bad_json", body)
        self.assertEqual(self.o.req("POST", "/api/properties", b" " * (6 * 1024 * 1024 + 1))[0], 413)
        self.assertEqual(self.o.req("PATCH", "/api/properties")[0], 405)
        self.assertEqual(self.o.json("GET", "/api/nothing")[0], 404)

    def test_csrf_and_origin(self):
        status, err = self.o.json("POST", "/api/properties", {"name": "n"}, csrf=False)
        self.assertEqual((status, err["error"]), (403, "csrf"))
        status, err = self.o.json("POST", "/api/properties", {"name": "n"}, headers={"Origin": "http://evil.test"})
        self.assertEqual((status, err["error"]), (403, "origin"))

    def test_scope_of_owner_and_caretaker(self):
        other = self.s.owner("owner2", "ownerpass2")
        for path in ("/api/periods/%d" % self.period["id"], "/api/periods/%d/bill" % self.period["id"],
                     "/api/tenants/%d/statements" % self.tenants[0]["id"], "/api/periods?property_id=%d" % self.pid):
            self.assertEqual(other.json("GET", path)[0], 404, path)
        self.assertEqual(other.json("GET", "/api/periods")[1], [])
        care = self.s.caretaker(other, "care2")
        self.assertEqual(care.json("GET", "/api/properties")[1], [])
        self.assertEqual(care.json("GET", "/api/properties/%d/rates" % self.pid)[0], 404)
        self.assertEqual(care.json("POST", "/api/properties", {"name": "n"})[0], 403)
        self.assertEqual(self.s.admin().json("GET", "/api/properties")[0], 403)
        mine = self.s.caretaker(self.o, "care1", properties=[self.pid])
        self.assertEqual(mine.json("GET", "/api/periods/%d" % self.period["id"])[0], 200)
        self.assertEqual(mine.json("GET", "/api/caretakers")[0], 403)

    def test_tenant_view_and_csv(self):
        t = self.s.login(("t1", "tenantpass1"))
        status, listed = t.json("GET", "/api/periods")
        self.assertEqual([p["total"] for p in listed], [200])
        self.assertEqual(t.json("GET", "/api/periods/%d" % self.period["id"])[0], 403)
        status, headers, raw = t.req("GET", "/api/periods/%d/bill.csv" % self.period["id"])
        self.assertEqual(raw.count(b"\r\n"), 2)
        self.assertNotIn(b"landlord", raw)
        status, _, raw = self.o.req("GET", "/api/periods/%d/bill.csv" % self.period["id"])
        self.assertTrue(raw.endswith(b",(landlord),,,,,14\r\n"), raw)
        code, out, _ = self.s.cli("report", "--period", str(self.period["id"]), "--csv")
        self.assertEqual((code, out.encode()), (0, raw))
        code, _, err = self.s.cli("report", "--period", "999")
        self.assertEqual((code, err.strip()), (1, "roommeter: no such period"))

    def test_lockout(self):
        c = self.s.client()
        self.assertEqual([c.login("nobody", "wrongwrong") for _ in range(6)], [401] * 5 + [429])
        time.sleep(2.2)
        self.assertEqual(c.login("nobody", "wrongwrong"), 401)

    def test_logout_and_no_stored_password(self):
        c = self.s.owner()
        self.assertEqual(c.json("POST", "/api/logout", {})[0], 200)
        self.assertEqual(c.json("GET", "/api/me")[0], 401)
        self.assertNotIn(b"ownerpass1", self.s.db_bytes())
        self.assertNotIn(b"tenantpass1", self.s.db_bytes())

    def test_pages(self):
        paths = ["/", "/app", "/properties", "/properties/%d" % self.pid, "/periods/%d" % self.period["id"],
                 "/periods/%d/readings" % self.period["id"], "/periods/new/readings?property=%d" % self.pid,
                 "/receipt/%d/%d" % (self.period["id"], self.tenants[0]["id"])]
        for path in paths:
            status, headers, raw = self.o.req("GET", path)
            page = raw.decode()
            self.assertEqual(status, 200, path)
            self.assertEqual(headers["x-content-type-options"], "nosniff")
            self.assertIn("default-src 'self'", headers["content-security-policy"])
            self.assertEqual(page.count("<main>"), 1)
            self.assertIsNone(re.search(r"\son[a-z]+=|https?://", page), path)
            ids = set(re.findall(r'\sid="([^"]+)"', page))
            self.assertEqual(len(ids), len(re.findall(r'\sid="', page)), "duplicate id on " + path)
            for control in re.findall(r"<(?:input|select)\b[^>]*>", page):
                if 'type="hidden"' not in control:
                    self.assertIn(re.search(r'\sid="([^"]+)"', control).group(1),
                                  re.findall(r'<label for="([^"]+)"', page), path)
            for ref in re.findall(r'aria-describedby="([^"]+)"', page):
                self.assertIn(ref, ids, path)
        status, _, raw = self.s.client().req("GET", "/app")
        self.assertEqual(status, 401)
        self.assertIn(b'href="/"', raw)
        t = self.s.login(("t1", "tenantpass1"))
        self.assertEqual(t.req("GET", "/my")[0], 200)
        self.assertEqual(t.req("GET", "/properties")[0], 403)
        self.assertIn(b"@media print", t.req("GET", paths[-1])[2])

    def test_session_ends(self):
        with harness.Server("--session-seconds", "1") as s:
            c = s.owner()
            time.sleep(1.2)
            self.assertEqual(c.json("GET", "/api/me")[0], 401)


if __name__ == "__main__":
    unittest.main()
