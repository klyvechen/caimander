"""Own tests of part 2: python3 -m unittest test_money"""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import harness  # noqa: E402

harness.CMD[:] = [sys.executable, os.path.join(HERE, "roommeter.py")]


class Money(unittest.TestCase):
    def setUp(self):
        self.s = harness.Server()
        self.addCleanup(self.s.close)
        self.o = self.s.owner()
        self.pid, self.units, self.tenants = self.s.setup(self.o, units=2, tenants=2, monthly_rent=3100, deposit=7000,
                                                          contract_end="2031-05-31")
        self.t1 = self.tenants[0]["id"]

    def ok(self, status, method, path, body=None, client=None):
        got, doc = (client or self.o).json(method, path, body)
        self.assertEqual(got, status, "%s %s: %r" % (method, path, doc))
        return doc

    def period(self, start="2031-05-01", end="2031-05-31"):
        rate = self.ok(201, "POST", "/api/properties/%d/rates" % self.pid,
                       {"name": "f", "service": "power", "kind": "flat", "flat": {"summer": "1", "nonsummer": "1"}})
        readings = [{"meter_id": u["meter_id"], "start": 0, "end": 10} for u in self.units]
        return self.ok(201, "POST", "/api/properties/%d/periods" % self.pid,
                       {"start": start, "end": end, "rate_id": rate["id"], "readings": readings})

    def test_warnings(self):
        self.assertEqual([w["code"] for w in self.tenants[0]["warnings"]], ["deposit_above_two_months"])
        self.ok(200, "PUT", "/api/settings", {"power_max_price": "0.5"})
        made = self.period()
        self.assertEqual(made["warnings"][0]["code"], "price_above_cap")
        self.assertTrue(made["warnings"][0]["message"].endswith("請以最新法規為準"))

    def test_settled_bill_is_frozen_and_amend_is_owner_only(self):
        pid = self.period()["id"]
        care = self.s.caretaker(self.o, properties=[self.pid])
        self.ok(200, "POST", "/api/periods/%d/settle" % pid, client=care)
        self.ok(409, "POST", "/api/periods/%d/settle" % pid)
        self.ok(200, "PUT", "/api/tenants/%d" % self.t1, {"move_out": "2031-05-10"})
        self.assertEqual(self.ok(200, "GET", "/api/periods/%d/bill" % pid)["tenants"][0]["days"], 31)
        body = {"reason": "why", "readings": [{"meter_id": u["meter_id"], "start": 0, "end": 10} for u in self.units]}
        self.ok(403, "POST", "/api/periods/%d/amend" % pid, body, care)
        amended = self.ok(200, "POST", "/api/periods/%d/amend" % pid, body)
        self.assertEqual((amended["revision"], amended["bill"]["tenants"][0]["days"]), (2, 10))
        totals = [r["total"] for r in self.ok(200, "GET", "/api/periods/%d/revisions" % pid)]
        self.assertEqual(totals, [20, 20])

    def test_contracts(self):
        body = {"name": "n", "unit_id": self.units[0]["id"], "move_in": "2031-06-01",
                "account": {"name": "n1", "password": "password1"}}
        new = self.ok(201, "POST", "/api/tenants", body)
        self.ok(400, "PUT", "/api/tenants/%d" % self.t1, {"move_out": "2031-06-01"})  # after contract_end
        self.ok(200, "PUT", "/api/tenants/%d" % new["id"], {"move_out": "2031-07-01"})

    def test_invoices_fees_and_late_days(self):
        self.ok(200, "PUT", "/api/tenants/%d" % self.t1, {"move_out": "2031-05-10"})
        for fee in ({"name": "=net", "amount": 100, "mode": "split", "from_month": "2031-05"},
                    {"name": "bin", "amount": 50, "mode": "per_unit", "from_month": "2031-01", "to_month": "2031-05"}):
            self.ok(201, "POST", "/api/properties/%d/fees" % self.pid, fee)
        pid = self.period()["id"]
        self.ok(200, "POST", "/api/periods/%d/settle" % pid)
        self.s.set_clock("2031-05-04T00:00:00Z")
        first, second = self.ok(201, "POST", "/api/invoices/generate", {"month": "2031-05"})["invoices"]
        # rent 3100 * 10/31; power 10; split 100 by 10 and 31 days
        self.assertEqual([x["amount"] for x in first["lines"]], [1000, 10, 24, 50])
        self.assertEqual([x["amount"] for x in second["lines"]], [3100, 10, 76, 50])
        self.assertEqual(first["overdue_days"], 3)
        self.ok(422, "POST", "/api/invoices/%d/payments" % first["id"], {"amount": 1085, "date": "2031-05-04"})
        self.ok(201, "POST", "/api/invoices/%d/payments" % first["id"], {"amount": 1084, "date": "2031-05-04"})
        again = self.ok(200, "POST", "/api/invoices/%d/regenerate" % first["id"])
        self.assertEqual((again["revision"], again["payment_status"], again["overdue_days"]), (2, "paid", 0))
        self.assertEqual([i["id"] for i in self.ok(200, "GET", "/api/invoices?status=overdue")], [second["id"]])
        t2 = self.s.login(("t2", "tenantpass2"))
        self.assertEqual([i["id"] for i in self.ok(200, "GET", "/api/invoices", client=t2)], [second["id"]])
        self.ok(404, "GET", "/api/invoices/%d" % first["id"], client=t2)
        self.ok(404, "GET", "/api/tenants/%d/deposit" % self.t1, client=t2)
        self.ok(403, "GET", "/api/overview", client=t2)
        view = self.ok(200, "GET", "/api/overview")
        self.assertEqual((view["receivable"], view["received"], view["overdue"]), (4320, 1084, 3236))
        status, _, raw = self.o.req("GET", "/api/invoices.csv?month=2031-05")
        self.assertEqual(raw.count(b"\r\n"), 3)
        other = self.s.owner("owner2", "ownerpass2")
        self.assertEqual(self.ok(200, "GET", "/api/invoices", client=other), [])
        self.ok(404, "GET", "/api/invoices/%d" % first["id"], client=other)
        self.ok(404, "POST", "/api/invoices/%d/regenerate" % first["id"], client=other)

    def test_deposit_and_dashboard(self):
        base = "/api/tenants/%d" % self.t1
        self.ok(201, "POST", base + "/deposit-entries", {"type": "receive", "amount": 100, "date": "2031-01-01"})
        self.ok(422, "POST", base + "/deposit-entries", {"type": "refund", "amount": 101, "date": "2031-01-01"})
        self.ok(400, "POST", base + "/deposit-entries", {"type": "deduct", "amount": 1, "date": "2031-01-01"})
        self.ok(409, "POST", base + "/checkout", {"deductions": []})
        self.s.set_clock("2031-05-10T00:00:00Z")
        self.assertEqual([e["days_left"] for e in self.ok(200, "GET", "/api/dashboard")["expiring"]], [21, 21])
        self.s.set_clock("2031-06-01T00:00:00Z")
        deductions = [{"item": "damage", "amount": 60, "reason": "r"}] * 2
        self.ok(422, "POST", base + "/checkout", {"deductions": deductions})
        self.assertEqual(self.ok(200, "GET", base + "/deposit")["deducted"], 0, "a refused checkout records nothing")
        done = self.ok(200, "POST", base + "/checkout", {"deductions": deductions[:1]})
        self.assertEqual(done, {"deducted": 60, "refunded": 40, "balance": 0})
        self.ok(409, "POST", base + "/checkout", {"deductions": []})

    def test_pages(self):
        pid = self.period()["id"]
        self.ok(200, "POST", "/api/periods/%d/settle" % pid)
        invoice = self.ok(201, "POST", "/api/invoices/generate", {"month": "2031-05"})["invoices"][0]["id"]
        tenant = self.s.login(("t1", "tenantpass1"))
        pages = ["/app", "/overview", "/overview?month=2031-05", "/dashboard", "/invoices", "/invoices/%d" % invoice,
                 "/tenants/%d" % self.t1, "/properties/%d" % self.pid, "/periods/%d" % pid,
                 "/periods/%d/readings" % pid]
        for path in pages:
            status, _, raw = self.o.req("GET", path)
            page = raw.decode()
            self.assertEqual(status, 200, path)
            ids = re.findall(r'\sid="([^"]+)"', page)
            self.assertEqual(len(ids), len(set(ids)), path)
            labels = re.findall(r'<label for="([^"]+)"', page)
            for control in re.findall(r"<(?:input|select)\b[^>]*>", page):
                if 'type="hidden"' not in control:
                    self.assertIn(re.search(r'\sid="([^"]+)"', control).group(1), labels, path)
        page = self.o.req("GET", "/properties/%d" % self.pid)[2].decode()
        self.assertIn("/api/periods/%d/amend" % pid, page)
        self.assertNotIn('data-api="/api/periods/%d"' % pid, page)
        for path in ("/invoices", "/invoices/%d" % invoice, "/tenants/%d" % self.t1):
            status, _, raw = tenant.req("GET", path)
            self.assertEqual(status, 200, path)
            self.assertNotIn(b"T2", raw)
            self.assertNotIn(b"data-api", raw)
        self.assertEqual(tenant.req("GET", "/overview")[0], 403)
        self.assertEqual(tenant.req("GET", "/tenants/%d" % self.tenants[1]["id"])[0], 404)


class OldDatabase(unittest.TestCase):
    def test_a_part_1_database_is_upgraded(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "old.db")
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE tenants(id INTEGER PRIMARY KEY, name TEXT, unit_id INTEGER, move_in TEXT, "
                       "move_out TEXT, account_id INTEGER)")
            db.commit()
            db.close()
            done = subprocess.run(harness.CMD + ["--db", path, "report", "--period", "1"], stderr=subprocess.PIPE)
            self.assertEqual(done.returncode, 1)
            db = sqlite3.connect(path)
            self.assertIn("contract_end", [r[1] for r in db.execute("PRAGMA table_info(tenants)")])
            db.close()


if __name__ == "__main__":
    unittest.main()
