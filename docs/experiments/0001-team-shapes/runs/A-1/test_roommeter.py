#!/usr/bin/env python3
"""Tests of roommeter (part 1): the arithmetic of billing.py, and the HTTP program end to end.

    python3 test_roommeter.py            (or: python3 -m unittest -v test_roommeter)
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import billing  # noqa: E402

PROGRAM = os.path.join(HERE, "roommeter.py")
ADMIN = ("root", "rootpass123")


# ---------------------------------------------------------------- arithmetic

class Arithmetic(unittest.TestCase):
    def test_round_half_up(self):
        self.assertEqual(billing.round_half_up(Fraction(5, 2)), 3)
        self.assertEqual(billing.round_half_up(Fraction(3, 2)), 2)
        self.assertEqual(billing.round_half_up(Fraction(249, 100)), 2)
        self.assertEqual(billing.fmt2(Fraction(1, 200)), "0.01")
        self.assertEqual(billing.fmt2(Fraction(1, 3)), "0.33")
        self.assertEqual(billing.fmt2(Fraction(2, 3)), "0.67")
        self.assertEqual(billing.fmt2(100), "100.00")

    def test_allocate_adds_up_and_ties_go_to_lower_id(self):
        self.assertEqual(billing.allocate(1, {5: 10, 3: 10}), {3: 1, 5: 0})
        self.assertEqual(billing.allocate(10, {1: 1, 2: 1, 3: 1}), {1: 4, 2: 3, 3: 3})
        shares = billing.allocate(101, {1: 7, 2: 13, 3: 31})
        self.assertEqual(sum(shares.values()), 101)
        self.assertEqual(billing.allocate(5, {}), {})

    def test_largest_remainder_wins(self):
        # 10 * 1/6 = 1.67, 10 * 2/6 = 3.33, 10 * 3/6 = 5 -> floors 1,3,5, one left goes to id 1 (0.67)
        self.assertEqual(billing.allocate(10, {1: 1, 2: 2, 3: 3}), {1: 2, 2: 3, 3: 5})

    def test_summer_days(self):
        self.assertEqual(billing.summer_days(date(2031, 5, 25), date(2031, 6, 4), "06-01", "09-30"), 4)
        self.assertEqual(billing.summer_days(date(2031, 1, 1), date(2031, 12, 31), "06-01", "09-30"), 122)

    def test_tiers_scale_with_days(self):
        tiers = [{"upto": 120, "price": "3.50"}, {"upto": 330, "price": "4.80"}, {"upto": None, "price": "7.00"}]
        # 30 days, 400 units: 120*3.5 + 210*4.8 + 70*7 = 420 + 1008 + 490
        self.assertEqual(billing.tier_charge(Fraction(400), 30, tiers, 30), 420 + 1008 + 490)
        # 15 days: limits 60 and 165
        self.assertEqual(billing.tier_charge(Fraction(100), 15, tiers, 30), Fraction(60 * 35, 10) + Fraction(40 * 48, 10))
        self.assertEqual(billing.tier_charge(Fraction(100), 0, tiers, 30), 0)

    def test_quantity(self):
        self.assertEqual(billing.quantity({"start": 50, "end": 40, "rollover": True}, 4), 9990)
        self.assertEqual(billing.quantity({"start": 10, "end": 5, "replaced": {"old_end": 30, "new_start": 0}}, 4), 25)

    def test_csv_guards_formulas(self):
        bill = {"tenants": [{"tenant_id": 1, "name": "=SUM(A1)", "lines": [{"meter_id": 2, "kind": "unit", "qty_summer": "1.00",
                                                                             "qty_nonsummer": "0.00", "amount": 6}]}],
                "landlord_absorbed": 0}
        text = billing.bill_csv(bill)
        self.assertEqual(text.split("\r\n")[1], "1,'=SUM(A1),2,unit,1.00,0.00,6")
        self.assertTrue(text.endswith(",(landlord),,,,,0\r\n"))


# ---------------------------------------------------------------- end to end

def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Server:
    def __init__(self, *extra):
        self.dir = tempfile.mkdtemp()
        self.db = os.path.join(self.dir, "r.db")
        self.clock = os.path.join(self.dir, "clock.txt")
        self.set_clock("2031-05-10T00:00:00Z")
        self.port = free_port()
        self.proc = subprocess.Popen([sys.executable, PROGRAM, "--port", str(self.port), "--db", self.db,
                                      "--admin", "%s:%s" % ADMIN, "--clock-file", self.clock] + list(extra),
                                     cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(200):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)

    def set_clock(self, iso):
        with open(self.clock, "w") as f:
            f.write(iso + "\n")

    def client(self):
        return Client(self.port)

    def login(self, name, pw):
        c = self.client()
        assert c.login(name, pw) == 200, name
        return c

    def owner(self, name="owner1", pw="ownerpass1"):
        a = self.login(*ADMIN)
        status, _ = a.json("POST", "/api/owners", {"name": name, "password": pw})
        assert status in (201, 409)
        return self.login(name, pw)

    def cli(self, *args):
        p = subprocess.run([sys.executable, PROGRAM, "--db", self.db, "--clock-file", self.clock] + list(args),
                           cwd=self.dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return p.returncode, p.stdout.decode(), p.stderr.decode()

    def db_bytes(self):
        out = b""
        for suffix in ("", "-wal", "-journal"):
            if os.path.exists(self.db + suffix):
                with open(self.db + suffix, "rb") as f:
                    out += f.read()
        return out

    def close(self):
        self.proc.terminate()
        self.proc.wait(10)
        shutil.rmtree(self.dir, ignore_errors=True)


class Client:
    def __init__(self, port):
        self.port, self.token, self.csrf = port, None, None

    def req(self, method, path, body=None, headers=None):
        h = dict(headers or {})
        if self.token and "Cookie" not in h:
            h["Cookie"] = "session=" + self.token
        if self.csrf and method not in ("GET", "HEAD") and "X-CSRF-Token" not in h:
            h["X-CSRF-Token"] = self.csrf
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        finally:
            c.close()

    def json(self, method, path, body=None, **kw):
        status, _, raw = self.req(method, path, body, **kw)
        try:
            return status, json.loads(raw.decode())
        except ValueError:
            return status, None

    def login(self, name, pw):
        status, headers, raw = self.req("POST", "/api/login", {"name": name, "password": pw})
        if status == 200:
            doc = json.loads(raw)
            self.token, self.csrf = doc["token"], doc["csrf"]
            assert "HttpOnly" in headers["set-cookie"] and "SameSite" in headers["set-cookie"]
        return status


class Base(unittest.TestCase):
    def setUp(self):
        self.s = Server()
        self.o = self.s.owner()

    def tearDown(self):
        self.s.close()

    def make(self, units=1, name="North", digits=None):
        st, p = self.o.json("POST", "/api/properties", {"name": name})
        self.assertEqual(st, 201)
        us = []
        for i in range(units):
            body = {"name": "S%d" % (i + 1)}
            if digits:
                body["digits"] = digits
            st, u = self.o.json("POST", "/api/properties/%d/units" % p["id"], body)
            self.assertEqual(st, 201)
            us.append(u)
        return p["id"], us

    def tenant(self, unit_id, name, acct, move_in="2031-01-01", move_out=None, client=None):
        body = {"name": name, "unit_id": unit_id, "move_in": move_in, "account": {"name": acct, "password": acct + "pass123"}}
        if move_out:
            body["move_out"] = move_out
        st, t = (client or self.o).json("POST", "/api/tenants", body)
        self.assertEqual(st, 201, t)
        return t

    def rate(self, pid, body=None):
        body = body or {"name": "f", "service": "power", "kind": "flat", "flat": {"summer": "6.00", "nonsummer": "4.00"}}
        st, r = self.o.json("POST", "/api/properties/%d/rates" % pid, body)
        self.assertEqual(st, 201, r)
        return r["id"]

    def period(self, pid, start, end, rid, readings, expect=201):
        st, doc = self.o.json("POST", "/api/properties/%d/periods" % pid,
                              {"start": start, "end": end, "rate_id": rid, "readings": readings})
        self.assertEqual(st, expect, doc)
        return doc



class EndToEnd(Base):
    # ---- billing through the API

    def test_split_by_season_and_person_days(self):
        pid, us = self.make(units=1)
        a = self.tenant(us[0]["id"], "A", "ta", move_out="2031-06-03")
        b = self.tenant(us[0]["id"], "B", "tb", move_in="2031-06-04")
        rid = self.rate(pid)
        # May 22 .. June 10: 20 days, 10 summer; 200 kWh -> 100 at 6 + 100 at 4 = 1000
        doc = self.period(pid, "2031-05-22", "2031-06-10", rid, [{"meter_id": us[0]["meter_id"], "start": 0, "end": 200}])
        bill = doc["bill"]
        self.assertEqual(bill["total"], 1000)
        self.assertEqual((bill["meters"][0]["qty_summer"], bill["meters"][0]["qty_nonsummer"]), ("100.00", "100.00"))
        days = {t["tenant_id"]: t["days"] for t in bill["tenants"]}
        self.assertEqual(days, {a["id"]: 13, b["id"]: 7})
        totals = {t["tenant_id"]: t["total"] for t in bill["tenants"]}
        self.assertEqual(totals, {a["id"]: 650, b["id"]: 350})
        self.assertEqual(sum(totals.values()) + bill["landlord_absorbed"], bill["total"])

    def test_tiered_and_rate_kind(self):
        pid, us = self.make()
        self.tenant(us[0]["id"], "A", "ta")
        tiered = {"name": "t", "service": "power", "kind": "tiered", "tier_days": 30,
                  "tiered": {"summer": [{"upto": 100, "price": "1"}, {"upto": None, "price": "2"}],
                             "nonsummer": [{"upto": 100, "price": "1"}, {"upto": None, "price": "3"}]}}
        rid = self.rate(pid, tiered)
        m = us[0]["meter_id"]
        st, err = self.o.json("POST", "/api/properties/%d/periods" % pid,
                              {"start": "2031-07-01", "end": "2031-07-30", "rate_id": rid, "readings": [{"meter_id": m, "start": 0, "end": 150}]})
        self.assertEqual((st, err["error"]), (422, "rate_kind_mismatch"))
        self.assertEqual(self.o.json("PUT", "/api/properties/%d" % pid, {"rate_kind": "tiered"})[0], 200)
        rates = self.o.json("GET", "/api/properties/%d/rates" % pid)[1]
        self.assertEqual(rates[0]["kind"], "tiered")
        self.assertTrue(any(r["example"] and r.get("note") for r in rates))
        doc = self.period(pid, "2031-07-01", "2031-07-30", rid, [{"meter_id": m, "start": 0, "end": 150}])
        self.assertEqual(doc["bill"]["total"], 100 + 50 * 2)

    def test_reading_errors(self):
        pid, us = self.make(units=2, digits=3)
        rid = self.rate(pid)
        m1, m2 = us[0]["meter_id"], us[1]["meter_id"]

        def err(readings):
            st, doc = self.o.json("POST", "/api/properties/%d/periods" % pid,
                                  {"start": "2031-01-01", "end": "2031-01-31", "rate_id": rid, "readings": readings})
            return st, doc.get("error")
        ok2 = {"meter_id": m2, "start": 0, "end": 1}
        self.assertEqual(err([{"meter_id": m1, "start": 0, "end": 1000}, ok2]), (422, "reading_out_of_range"))
        self.assertEqual(err([{"meter_id": m1, "start": 0, "end": 1}]), (422, "missing_reading"))
        self.assertEqual(err([{"meter_id": m1, "start": 0, "end": 5, "rollover": True}, ok2]), (422, "rollover_not_needed"))
        self.assertEqual(err([{"meter_id": m1, "start": 10, "end": 5, "replaced": {"old_end": 8, "new_start": 0}}, ok2]),
                         (422, "reading_decreased"))
        self.assertEqual(err([{"meter_id": m1, "start": "1", "end": 5}, ok2]), (400, "bad_request"))
        pid2, us2 = self.make(name="Other")
        self.assertEqual(err([{"meter_id": m1, "start": 0, "end": 1}, ok2, {"meter_id": us2[0]["meter_id"], "start": 0, "end": 1}]),
                         (422, "unknown_meter"))
        self.assertEqual(err([{"meter_id": m1, "start": 0, "end": 1}, ok2, {"meter_id": 99999, "start": 0, "end": 1}])[0], 404)
        doc = self.period(pid, "2031-01-01", "2031-01-31", rid,
                          [{"meter_id": m1, "start": 990, "end": 5, "rollover": True},
                           {"meter_id": m2, "start": 10, "end": 5, "replaced": {"old_end": 30, "new_start": 0}}])
        usages = [m["usage"] for m in doc["bill"]["meters"]]
        self.assertEqual(usages, ["15.00", "25.00"])
        self.assertEqual(doc["bill"]["landlord_absorbed"], doc["bill"]["total"])   # nobody lives there
        self.assertEqual(err([{"meter_id": m1, "start": 0, "end": 1}, ok2])[1], "period_overlap")

    def test_put_delete_and_report(self):
        pid, us = self.make()
        t = self.tenant(us[0]["id"], "=Bob", "tb")
        rid = self.rate(pid)
        m = us[0]["meter_id"]
        doc = self.period(pid, "2031-07-01", "2031-07-31", rid, [{"meter_id": m, "start": 0, "end": 10}])
        st, doc2 = self.o.json("PUT", "/api/periods/%d" % doc["id"], {"readings": [{"meter_id": m, "start": 0, "end": 20}]})
        self.assertEqual((st, doc2["bill"]["total"]), (200, 120))
        code, out, _ = self.s.cli("report", "--period", str(doc["id"]))
        self.assertEqual(out.splitlines()[1:], ["=Bob: 120", "landlord: 0", "total: 120"])
        code, out, _ = self.s.cli("report", "--period", str(doc["id"]), "--csv")
        self.assertEqual(out.split("\r\n")[1], "%d,'=Bob,%d,unit,20.00,0.00,120" % (t["id"], m))
        st, headers, raw = self.o.req("GET", "/api/periods/%d/bill.csv" % doc["id"])
        self.assertEqual(headers["content-type"], "text/csv; charset=utf-8")
        self.assertEqual(raw.decode().split("\r\n")[0], "tenant_id,tenant,meter_id,meter_kind,qty_summer,qty_nonsummer,amount")
        self.assertEqual(self.o.json("DELETE", "/api/periods/%d" % doc["id"])[0], 200)
        code, out, err = self.s.cli("report", "--period", str(doc["id"]))
        self.assertEqual((code, err.strip()), (1, "roommeter: no such period"))

    # ---- accounts and safety

    def test_csrf_origin_and_login_required(self):
        self.assertEqual(self.s.client().json("GET", "/api/me")[1]["error"], "login_required")
        st, doc = self.o.json("POST", "/api/properties", {"name": "X"}, headers={"X-CSRF-Token": "nope"})
        self.assertEqual((st, doc["error"]), (403, "csrf"))
        st, doc = self.o.json("POST", "/api/properties", {"name": "X"}, headers={"Origin": "http://evil.example"})
        self.assertEqual((st, doc["error"]), (403, "origin"))
        st, _, raw = self.o.req("POST", "/api/properties", b"[1]", headers={"Content-Type": "application/json"})
        self.assertEqual((st, json.loads(raw)["error"]), (400, "bad_json"))
        st, _, _ = self.o.req("POST", "/api/properties", b"x" * (6 * 1024 * 1024 + 10))
        self.assertEqual(st, 413)
        self.assertEqual(self.o.json("POST", "/api/logout")[0], 200)
        self.assertEqual(self.o.json("GET", "/api/me")[0], 401)

    def test_lockout_and_session_end(self):
        s = Server("--lockout-seconds", "60", "--session-seconds", "3")
        try:
            a = s.login(*ADMIN)
            s.owner("own", "ownpass123")
            for _ in range(5):
                self.assertEqual(s.client().login("own", "bad-password"), 401)
            self.assertEqual(s.client().login("own", "ownpass123"), 429)
            for _ in range(5):
                s.client().login("ghost", "whatever1")
            self.assertEqual(s.client().json("POST", "/api/login", {"name": "ghost", "password": "x"})[1]["error"], "too_many_attempts")
            s.set_clock("2031-05-10T00:01:01Z")
            c = s.client()
            self.assertEqual(c.login("own", "ownpass123"), 200)
            s.set_clock("2031-09-10T00:00:00Z")       # the program clock does not end sessions: real time does
            self.assertEqual(c.json("GET", "/api/me")[0], 200)
            time.sleep(3.2)
            self.assertEqual(c.json("GET", "/api/me")[0], 401)
            self.assertEqual(a.json("GET", "/api/me")[0], 401)
            log = s.login(*ADMIN).json("GET", "/api/audit")[1]
            self.assertIn("login_fail", [r["action"] for r in log])
            self.assertNotIn(b"ownpass123", s.db_bytes())
        finally:
            s.close()

    def test_tenant_scope_and_roles(self):
        pid, us = self.make(units=2)
        t1 = self.tenant(us[0]["id"], "One", "tone")
        t2 = self.tenant(us[1]["id"], "Two", "ttwo")
        rid = self.rate(pid)
        doc = self.period(pid, "2031-07-01", "2031-07-31", rid,
                          [{"meter_id": us[0]["meter_id"], "start": 0, "end": 10}, {"meter_id": us[1]["meter_id"], "start": 0, "end": 20}])
        c1 = self.s.login("tone", "tonepass123")
        self.assertEqual(c1.json("GET", "/api/tenants/%d/statements" % t2["id"])[0], 404)
        st, stm = c1.json("GET", "/api/tenants/%d/statements" % t1["id"])
        self.assertEqual((st, [x["total"] for x in stm]), (200, [60]))
        self.assertEqual([t["id"] for t in c1.json("GET", "/api/tenants")[1]], [t1["id"]])
        self.assertEqual(c1.json("GET", "/api/periods/%d" % doc["id"])[0], 403)
        self.assertEqual(c1.json("GET", "/api/audit")[0], 403)
        self.assertEqual(c1.json("GET", "/api/periods")[1][0]["total"], 60)
        st, _, raw = c1.req("GET", "/api/periods/%d/bill.csv" % doc["id"])
        self.assertEqual(len(raw.decode().strip().split("\r\n")), 2)
        self.assertNotIn(b"Two", raw)
        admin = self.s.login(*ADMIN)
        self.assertEqual(admin.json("GET", "/api/properties")[0], 403)
        # another owner sees nothing of ours, and our ids in his bodies are 404
        o2 = self.s.owner("owner2", "ownerpass2")
        self.assertEqual(o2.json("GET", "/api/properties")[1], [])
        self.assertEqual(o2.json("GET", "/api/periods/%d/bill" % doc["id"])[0], 404)
        self.assertEqual(o2.json("GET", "/api/periods?property_id=%d" % pid)[0], 404)
        st, p2 = o2.json("POST", "/api/properties", {"name": "South"})
        st, _ = o2.json("POST", "/api/tenants", {"name": "X", "unit_id": us[0]["id"], "move_in": "2031-01-01",
                                                  "account": {"name": "xx", "password": "xxpass123"}})
        self.assertEqual(st, 404)
        st, _ = o2.json("POST", "/api/properties/%d/periods" % p2["id"], {"start": "2031-01-01", "end": "2031-01-02", "rate_id": rid, "readings": []})
        self.assertEqual(st, 404)
        self.assertEqual(o2.json("GET", "/api/tenants")[1], [])
        self.assertEqual(self.o.json("POST", "/api/owners", {"name": "z", "password": "zzzzzzzzz"})[0], 403)

    def test_caretaker(self):
        pid, us = self.make()
        pid_b, _ = self.make(name="B")
        st, ct = self.o.json("POST", "/api/caretakers", {"name": "care", "password": "carepass1"})
        self.assertEqual(st, 201)
        self.assertEqual(self.o.json("PUT", "/api/caretakers/%d/properties" % ct["id"], {"property_ids": [pid]})[0], 200)
        c = self.s.login("care", "carepass1")
        self.assertEqual([p["id"] for p in c.json("GET", "/api/properties")[1]], [pid])
        self.assertEqual(c.json("GET", "/api/properties/%d/rates" % pid_b)[0], 404)
        self.assertEqual(c.json("POST", "/api/properties", {"name": "Mine"})[0], 403)
        self.assertEqual(c.json("POST", "/api/caretakers", {"name": "c2", "password": "carepass2"})[0], 403)
        self.tenant(us[0]["id"], "A", "ta", client=c)
        st, _, page = c.req("GET", "/properties/%d" % pid)
        self.assertEqual(st, 200)
        self.assertEqual(c.req("GET", "/properties/%d" % pid_b)[0], 404)

    def test_validation(self):
        pid, us = self.make()
        st, doc = self.o.json("POST", "/api/tenants", {"name": "A", "unit_id": us[0]["id"], "move_in": "2031-01-01", "phone": "1",
                                                       "account": {"name": "ta", "password": "tapass123"}})
        self.assertEqual((st, doc["error"]), (400, "unknown_field"))
        st, doc = self.o.json("POST", "/api/tenants", {"name": "A", "unit_id": us[0]["id"], "move_in": "2031-02-30",
                                                       "account": {"name": "ta", "password": "tapass123"}})
        self.assertEqual(st, 400)
        st, doc = self.o.json("POST", "/api/tenants", {"name": "A", "unit_id": us[0]["id"], "move_in": "2031-02-01", "move_out": "2031-01-01",
                                                       "account": {"name": "ta", "password": "tapass123"}})
        self.assertEqual(st, 400)
        st, doc = self.o.json("POST", "/api/tenants", {"name": "A", "unit_id": us[0]["id"], "move_in": "2031-02-01",
                                                       "account": {"name": "owner1", "password": "tapass123"}})
        self.assertEqual((st, doc["error"]), (409, "name_taken"))
        t = self.tenant(us[0]["id"], "A", "ta")
        self.assertEqual(self.o.json("PUT", "/api/tenants/%d" % t["id"], {"move_out": "2031-03-01", "name": "B"})[1]["error"], "unknown_field")
        self.assertEqual(self.o.json("PUT", "/api/tenants/%d" % t["id"], {"move_out": "2031-03-01"})[1]["move_out"], "2031-03-01")
        for body in ({"name": "x", "service": "power", "kind": "flat", "flat": {"summer": "1.12345", "nonsummer": "1"}},
                     {"name": "x", "service": "power", "kind": "flat", "flat": {"summer": "-1", "nonsummer": "1"}},
                     {"name": "x", "service": "power", "kind": "flat", "flat": {"summer": 1.5, "nonsummer": "1"}},
                     {"name": "x", "service": "power", "kind": "tiered", "tiered": {"summer": [{"upto": 10, "price": "1"}], "nonsummer": [{"upto": None, "price": "1"}]}},
                     {"name": "x", "service": "power", "kind": "tiered", "tiered": {"summer": [{"upto": 10, "price": "1"}, {"upto": 10, "price": "1"}, {"upto": None, "price": "1"}], "nonsummer": [{"upto": None, "price": "1"}]}},
                     {"name": "x", "service": "power", "kind": "flat", "summer_start": "10-01", "summer_end": "09-01", "flat": {"summer": "1", "nonsummer": "1"}},
                     {"name": "x", "service": "water", "kind": "tiered", "tiered": {"summer": [{"upto": None, "price": "1"}], "nonsummer": [{"upto": None, "price": "1"}]}}):
            st, doc = self.o.json("POST", "/api/properties/%d/rates" % pid, body)
            self.assertEqual((st, doc["error"]), (400, "bad_rate"), body)

    def test_pages(self):
        pid, us = self.make()
        t = self.tenant(us[0]["id"], "<b>Ann</b>", "ann")
        rid = self.rate(pid)
        doc = self.period(pid, "2031-07-01", "2031-07-31", rid, [{"meter_id": us[0]["meter_id"], "start": 0, "end": 10}])
        st, h, body = self.s.client().req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("default-src 'self'", h["content-security-policy"])
        self.assertEqual(h["x-content-type-options"], "nosniff")
        st, _, body = self.s.client().req("GET", "/properties")
        self.assertEqual(st, 401)
        self.assertIn(b'href="/"', body)
        ann = self.s.login("ann", "annpass123")
        paths = ["/app", "/properties", "/properties/%d" % pid, "/periods/%d" % doc["id"], "/periods/%d/readings" % doc["id"],
                 "/receipt/%d/%d" % (doc["id"], t["id"])]
        for path in paths:
            st, _, body = self.o.req("GET", path)
            page = body.decode()
            self.assertEqual(st, 200, path)
            for needle in ('<html lang="en"', 'name="viewport"', "<main>", "<title>"):
                self.assertIn(needle, page, path)
            self.assertNotIn("<b>Ann</b>", page)
            self.assertNotIn(" onclick", page)
            self.assertNotIn("http://", page)
            self.assertNotIn('tabindex="1', page)
        receipt = self.o.req("GET", "/receipt/%d/%d" % (doc["id"], t["id"]))[2].decode()
        self.assertIn("@media print", receipt)
        self.assertIn("&lt;b&gt;Ann&lt;/b&gt;", receipt)
        self.assertEqual(ann.req("GET", "/my")[0], 200)
        self.assertEqual(ann.req("GET", "/receipt/%d/%d" % (doc["id"], t["id"]))[0], 200)
        self.assertEqual(ann.req("GET", "/properties")[0], 403)
        self.assertEqual(self.o.req("GET", "/my")[0], 403)
        self.assertEqual(self.o.req("GET", "/nope")[0], 404)

    def test_audit(self):
        pid, us = self.make()
        self.tenant(us[0]["id"], "A", "ta")
        actions = [r["action"] for r in self.o.json("GET", "/api/audit")[1]]
        for a in ("login_ok", "property_create", "unit_create", "tenant_create"):
            self.assertIn(a, actions)
        o2 = self.s.owner("owner2", "ownerpass2")
        self.assertNotIn("property_create", [r["action"] for r in o2.json("GET", "/api/audit")[1]])
        self.assertNotIn(b"tapass123", self.s.db_bytes())
        self.assertNotIn(b"ownerpass1", self.s.db_bytes())


class PartTwo(Base):
    """Settling, contracts, invoices, fees, deposits, dashboard, overview, settings, pages of part 2."""

    def test_settle_amend_revisions(self):
        pid, us = self.make()
        t = self.tenant(us[0]["id"], "A", "ta")
        m = us[0]["meter_id"]
        doc = self.period(pid, "2031-07-01", "2031-07-31", self.rate(pid), [{"meter_id": m, "start": 0, "end": 10}])
        st, settled = self.o.json("POST", "/api/periods/%d/settle" % doc["id"])
        self.assertEqual((st, settled["status"], settled["bill"]["total"]), (200, "settled", 60))
        self.assertEqual(self.o.json("POST", "/api/periods/%d/settle" % doc["id"])[1]["error"], "period_settled")
        # a settled bill is stored: a later move_out does not change it
        self.o.json("PUT", "/api/tenants/%d" % t["id"], {"move_out": "2031-07-10"})
        self.assertEqual(self.o.json("GET", "/api/periods/%d/bill" % doc["id"])[1]["tenants"][0]["total"], 60)
        st, ct = self.o.json("POST", "/api/caretakers", {"name": "care", "password": "carepass1"})
        self.o.json("PUT", "/api/caretakers/%d/properties" % ct["id"], {"property_ids": [pid]})
        care = self.s.login("care", "carepass1")
        self.assertEqual(care.json("POST", "/api/periods/%d/amend" % doc["id"], {"reason": "x", "readings": []})[0], 403)
        st, am = self.o.json("POST", "/api/periods/%d/amend" % doc["id"], {"reason": "misread", "readings": [{"meter_id": m, "start": 0, "end": 31}]})
        self.assertEqual((st, am["revision"], am["bill"]["revision"]), (200, 2, 2))
        self.assertEqual(am["bill"]["tenants"][0]["total"], 186)      # still the only tenant: he pays the whole meter
        revs = self.o.json("GET", "/api/periods/%d/revisions" % doc["id"])[1]
        self.assertEqual([(r["revision"], r["reason"], r["total"]) for r in revs], [(1, "settled", 60), (2, "misread", 186)])
        self.assertEqual(self.s.cli("report", "--period", str(doc["id"]))[1].splitlines()[0],
                         "period %d power 2031-07-01 2031-07-31 revision 2 settled" % doc["id"])
        draft = self.period(pid, "2031-08-01", "2031-08-31", self.rate(pid), [{"meter_id": m, "start": 31, "end": 40}])
        self.assertEqual(self.o.json("POST", "/api/periods/%d/amend" % draft["id"], {"reason": "x"})[0], 409)

    def test_contracts(self):
        pid, us = self.make()
        u = us[0]["id"]
        body = {"name": "A", "unit_id": u, "move_in": "2031-01-01", "contract_end": "2031-06-30", "move_out": "2031-07-01",
                "account": {"name": "ta", "password": "tapass123"}}
        self.assertEqual(self.o.json("POST", "/api/tenants", body)[0], 400)
        del body["move_out"]
        body.update(deposit=30000, monthly_rent=10000)
        st, t = self.o.json("POST", "/api/tenants", body)
        self.assertEqual(st, 201)
        self.assertEqual([w["code"] for w in t["warnings"]], ["deposit_above_two_months"])
        self.assertTrue(t["warnings"][0]["message"].endswith("請以最新法規為準"))
        self.assertEqual(self.o.json("PUT", "/api/tenants/%d" % t["id"], {"deposit": 20000})[1]["warnings"], [])
        self.assertEqual(self.tenant(u, "B", "tb", move_in="2031-07-01")["move_in"], "2031-07-01")
        st, err = self.o.json("POST", "/api/tenants", {"name": "C", "unit_id": u, "move_in": "2030-01-01",
                                                       "account": {"name": "tc", "password": "tcpass123"}})
        self.assertEqual((st, err["error"]), (409, "contract_overlap"))
        # extending A into B's days overlaps too
        self.assertEqual(self.o.json("PUT", "/api/tenants/%d" % t["id"], {"contract_end": "2031-07-05"})[1]["error"], "contract_overlap")

    def test_invoices_fees_and_payments(self):
        pid, us = self.make(units=2)
        a = self.tenant(us[0]["id"], "A", "ta")
        self.o.json("PUT", "/api/tenants/%d" % a["id"], {"monthly_rent": 3100, "due_day": 10})
        b = self.tenant(us[1]["id"], "=B", "tb", move_in="2031-07-17")      # 15 days of July
        self.o.json("PUT", "/api/tenants/%d" % b["id"], {"monthly_rent": 3100, "contact": "@home"})
        self.assertEqual(self.o.json("POST", "/api/properties/%d/fees" % pid, {"name": "net", "amount": 100, "mode": "per_unit", "from_month": "2031-07"})[0], 201)
        self.assertEqual(self.o.json("POST", "/api/properties/%d/fees" % pid, {"name": "clean", "amount": 47, "mode": "split",
                                                                              "from_month": "2031-01", "to_month": "2031-07"})[0], 201)
        self.assertEqual(self.o.json("POST", "/api/properties/%d/fees" % pid, {"name": "old", "amount": 5, "mode": "split",
                                                                              "from_month": "2031-01", "to_month": "2031-06"})[0], 201)
        rid = self.rate(pid)
        doc = self.period(pid, "2031-07-01", "2031-07-31", rid, [{"meter_id": us[0]["meter_id"], "start": 0, "end": 10},
                                                                 {"meter_id": us[1]["meter_id"], "start": 0, "end": 5}])
        self.o.json("POST", "/api/periods/%d/settle" % doc["id"])
        self.s.set_clock("2031-07-12T08:00:00Z")
        st, made = self.o.json("POST", "/api/invoices/generate", {"month": "2031-07"})
        self.assertEqual(st, 201)
        inv = {i["tenant_id"]: i for i in made["invoices"]}
        la = [(l["type"], l["amount"]) for l in inv[a["id"]]["lines"]]
        lb = [(l["type"], l["amount"]) for l in inv[b["id"]]["lines"]]
        self.assertEqual(la, [("rent", 3100), ("power", 60), ("fee", 100), ("fee", 32)])   # 47 * 31/46 = 31.67
        self.assertEqual(lb, [("rent", 1500), ("power", 30), ("fee", 100), ("fee", 15)])
        ia = inv[a["id"]]
        self.assertEqual((ia["due_date"], ia["overdue_days"], ia["total"]), ("2031-07-10", 2, 3292))
        self.assertEqual(self.o.json("POST", "/api/invoices/%d/payments" % ia["id"], {"amount": 4000, "date": "2031-07-12"})[1]["error"], "overpayment")
        self.assertEqual(self.o.json("POST", "/api/invoices/%d/payments" % ia["id"], {"amount": 3292, "date": "2031-07-12"})[1]["payment_status"], "paid")
        self.assertEqual([i["id"] for i in self.o.json("GET", "/api/invoices?status=paid")[1]], [ia["id"]])
        self.assertEqual(len(self.o.json("GET", "/api/invoices?month=2031-07&status=unpaid")[1]), 1)
        # an amended period: regenerate keeps payments and raises the revision
        self.o.json("POST", "/api/periods/%d/amend" % doc["id"], {"reason": "r", "readings": [{"meter_id": us[0]["meter_id"], "start": 0, "end": 20},
                                                                                            {"meter_id": us[1]["meter_id"], "start": 0, "end": 5}]})
        st, re = self.o.json("POST", "/api/invoices/%d/regenerate" % ia["id"])
        self.assertEqual((re["revision"], re["total"], re["paid"], re["balance"], re["payment_status"]), (2, 3352, 3292, 60, "partial"))
        # the tenant sees only his own
        tb = self.s.login("tb", "tbpass123")
        self.assertEqual([i["tenant_id"] for i in tb.json("GET", "/api/invoices")[1]], [b["id"]])
        self.assertEqual(tb.json("GET", "/api/invoices/%d" % ia["id"])[0], 404)
        self.assertEqual(tb.json("POST", "/api/invoices/generate", {"month": "2031-07"})[0], 403)
        st, _, raw = self.o.req("GET", "/api/invoices.csv?month=2031-07")
        rows = raw.decode().split("\r\n")
        self.assertEqual(rows[0], "invoice_id,tenant_id,tenant,contact,month,total,paid,balance,payment_status,overdue_days")
        self.assertIn(",'=B,'@home,2031-07,", rows[2])
        ov = self.o.json("GET", "/api/overview?month=2031-07")[1]
        self.assertEqual((ov["receivable"], ov["received"]), (3352 + 1645, 3292))
        self.assertEqual(ov["overdue"], 60 + 1645)   # b's invoice was due on the 1st: late too

    def test_deposit_checkout_dashboard_settings(self):
        pid, us = self.make()
        t = self.tenant(us[0]["id"], "A", "ta")
        self.o.json("PUT", "/api/tenants/%d" % t["id"], {"contract_end": "2031-05-30"})
        tid = t["id"]
        self.assertEqual(self.o.json("POST", "/api/tenants/%d/deposit-entries" % tid, {"type": "refund", "amount": 1, "date": "2031-01-01"})[1]["error"],
                         "deposit_insufficient")
        self.assertEqual(self.o.json("POST", "/api/tenants/%d/deposit-entries" % tid, {"type": "receive", "amount": 500, "date": "2031-01-01"})[0], 201)
        self.assertEqual(self.o.json("POST", "/api/tenants/%d/deposit-entries" % tid, {"type": "deduct", "amount": 100, "date": "2031-01-02",
                                                                                      "item": "damage", "reason": ""})[0], 400)
        dash = self.o.json("GET", "/api/dashboard")[1]
        self.assertEqual((dash["today"], [(x["tenant_id"], x["days_left"]) for x in dash["expiring"]]), ("2031-05-10", [(tid, 20)]))
        self.assertEqual(self.o.json("POST", "/api/tenants/%d/checkout" % tid, {"deductions": []})[1]["error"], "not_terminated")
        self.s.set_clock("2031-06-01T00:00:00Z")
        st, co = self.o.json("POST", "/api/tenants/%d/checkout" % tid, {"deductions": [{"item": "rent_arrears", "amount": 120, "reason": "May"}]})
        self.assertEqual((co["deducted"], co["refunded"], co["balance"]), (120, 380, 0))
        self.assertEqual(self.o.json("POST", "/api/tenants/%d/checkout" % tid, {"deductions": []})[1]["error"], "already_checked_out")
        ta = self.s.login("ta", "tapass123")
        self.assertEqual(ta.json("GET", "/api/tenants/%d/deposit" % tid)[1]["refunded"], 380)
        self.assertEqual(ta.json("GET", "/api/settings")[0], 403)
        # settings and the price cap warning
        self.assertEqual(self.o.json("GET", "/api/settings")[1], {"power_max_price": "6.00"})
        st, r = self.o.json("POST", "/api/properties/%d/rates" % pid, {"name": "hi", "service": "power", "kind": "flat", "flat": {"summer": "6.50", "nonsummer": "4"}})
        self.assertEqual([w["code"] for w in r["warnings"]], ["price_above_cap"])
        self.assertEqual(self.o.json("PUT", "/api/settings", {"power_max_price": "7"})[0], 200)
        st, r = self.o.json("POST", "/api/properties/%d/rates" % pid, {"name": "hi2", "service": "power", "kind": "flat", "flat": {"summer": "6.50", "nonsummer": "4"}})
        self.assertEqual(r["warnings"], [])
        self.assertEqual(self.o.json("PUT", "/api/settings", {"power_max_price": 7})[0], 400)
        actions = {x["action"] for x in self.o.json("GET", "/api/audit")[1]}
        self.assertTrue({"deposit_entry", "checkout", "settings_update"} <= actions)

    def test_part_two_pages(self):
        pid, us = self.make()
        t = self.tenant(us[0]["id"], "<i>Z</i>", "tz")
        self.o.json("PUT", "/api/tenants/%d" % t["id"], {"monthly_rent": 1000, "deposit": 5000})
        doc = self.period(pid, "2031-05-01", "2031-05-09", self.rate(pid), [{"meter_id": us[0]["meter_id"], "start": 0, "end": 10}])
        self.o.json("POST", "/api/periods/%d/settle" % doc["id"])
        inv = self.o.json("POST", "/api/invoices/generate", {"month": "2031-05"})[1]["invoices"][0]
        tz = self.s.login("tz", "tzpass123")
        for client, path in ((self.o, "/overview"), (self.o, "/invoices"), (self.o, "/invoices/%d" % inv["id"]), (self.o, "/tenants/%d" % t["id"]),
                             (self.o, "/dashboard"), (self.o, "/properties/%d" % pid), (self.o, "/periods/%d/readings" % doc["id"]),
                             (tz, "/invoices"), (tz, "/invoices/%d" % inv["id"]), (tz, "/tenants/%d" % t["id"])):
            st, _, body = client.req("GET", path)
            page = body.decode()
            self.assertEqual(st, 200, path)
            for needle in ('<html lang="en"', 'name="viewport"', "<main>", "<title>"):
                self.assertIn(needle, page, path)
            self.assertNotIn("<i>Z</i>", page, path)
        self.assertIn("請以最新法規為準", self.o.req("GET", "/tenants/%d" % t["id"])[2].decode())
        self.assertIn("Amend period", self.o.req("GET", "/periods/%d/readings" % doc["id"])[2].decode())
        self.assertEqual(tz.req("GET", "/dashboard")[0], 403)
        self.assertEqual(tz.req("GET", "/tenants/%d" % (t["id"] + 1))[0], 404)


class PartThree(Base):
    """Notifications (rules, tick, quiet time, prefs, outbox, retries, voiding) and water."""

    def rented(self, units=1, rent=10000, due_day=5):
        pid, us = self.make(units=units)
        ts = []
        for i, u in enumerate(us):
            t = self.tenant(u["id"], "T%d" % (i + 1), "t%d" % (i + 1))
            self.o.json("PUT", "/api/tenants/%d" % t["id"], {"monthly_rent": rent, "due_day": due_day})
            ts.append(t)
        return pid, us, ts

    def outbox_lines(self):
        path = os.path.join(self.s.dir, "outbox.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(x) for x in f if x.strip()]

    def tick(self):
        st, doc = self.o.json("POST", "/api/notifications/tick")
        self.assertEqual(st, 200, doc)
        return doc

    def test_schedule_once_and_latest_overdue_only(self):
        pid, us, ts = self.rented()
        self.s.set_clock("2031-06-25T02:00:00Z")
        inv = self.o.json("POST", "/api/invoices/generate", {"month": "2031-07"})[1]["invoices"][0]
        t1 = self.s.login("t1", "t1pass123")
        notes = t1.json("GET", "/api/me/notifications")[1]
        self.assertEqual([n["kind"] for n in notes], ["issued"])
        self.assertEqual(set(notes[0]["content"]), {"kind", "invoice_id", "month", "due_date", "total", "balance", "lines"})
        self.assertEqual(self.tick()["created"], 0)
        self.s.set_clock("2031-07-02T00:59:00Z")             # 08:59 in Taipei: due_soon is at 09:00 on 07-02
        self.assertEqual(self.tick()["created"], 0)
        self.s.set_clock("2031-07-02T01:00:00Z")
        doc = self.tick()
        self.assertEqual((doc["created"], doc["sent"]), (1, 1))
        self.s.set_clock("2031-07-30T02:00:00Z")             # overdue occurrences 07-08 ... 07-29: only k=8 is made
        doc = self.tick()
        self.assertEqual(doc["created"], 2)                  # due_today and the latest overdue
        kinds = [(n["kind"], n["content"].get("occurrence")) for n in t1.json("GET", "/api/me/notifications")[1]]
        self.assertEqual(sorted(k for k, _ in kinds), ["due_soon", "due_today", "issued", "overdue"])
        self.assertIn(("overdue", 8), kinds)
        self.assertEqual(self.tick()["created"], 0)
        # a restart and the command line tick make nothing twice
        code, out, _ = self.s.cli("tick")
        self.assertEqual((code, json.loads(out)["created"]), (0, 0))
        self.assertEqual(len(self.outbox_lines()), 4)
        self.assertEqual(self.outbox_lines()[0]["invoice_id"], inv["id"])
        actions = {a["action"] for a in self.o.json("GET", "/api/audit")[1]}
        self.assertTrue({"notify_create", "notify_sent", "tick"} <= actions)
        self.assertNotIn("10000", json.dumps([a for a in self.o.json("GET", "/api/audit")[1] if a["action"].startswith("notify")]))

    def test_quiet_time_and_prefs(self):
        pid, us, ts = self.rented()
        st, err = self.o.json("PUT", "/api/notification-rules", {"send_time": "23:00", "before_days": 31})
        self.assertEqual(st, 400)
        for bad_body in ({"send_time": "25:00"}, {"timezone": "Mars/Base"}, {"max_attempts": 0}, {"colour": "red"}):
            self.assertEqual(self.o.json("PUT", "/api/notification-rules", bad_body)[0], 400, bad_body)
        self.assertEqual(self.o.json("PUT", "/api/notification-rules", {"send_time": "23:00"})[1]["send_time"], "23:00")
        t1 = self.s.login("t1", "t1pass123")
        self.assertEqual(t1.json("PUT", "/api/me/notification-prefs", {"disabled": ["due_soon", "issued"]})[0], 200)
        self.assertEqual(t1.json("PUT", "/api/me/notification-prefs", {"disabled": ["overdue"]})[1]["error"], "cannot_disable")
        self.s.set_clock("2031-06-25T02:00:00Z")
        self.o.json("POST", "/api/invoices/generate", {"month": "2031-07"})
        self.s.set_clock("2031-07-05T23:30:00Z")             # 07:30 on 07-06 in Taipei, still quiet
        self.assertEqual(self.tick()["created"], 0)
        self.s.set_clock("2031-07-06T00:00:00Z")             # 08:00: the end of the quiet time
        self.assertEqual(self.tick()["created"], 1)
        self.assertEqual([n["kind"] for n in t1.json("GET", "/api/me/notifications")[1]], ["due_today"])
        self.assertEqual(self.o.json("GET", "/api/notification-rules")[1]["timezone"], "Asia/Taipei")
        self.assertEqual(t1.json("GET", "/api/notification-rules")[0], 403)

    def test_retry_fail_cancel_and_void(self):
        pid, us, ts = self.rented(units=2)
        self.o.json("PUT", "/api/notification-rules", {"max_attempts": 2, "retry_minutes": 10})
        open(os.path.join(self.s.dir, "outbox.fail"), "w").close()
        self.s.set_clock("2031-06-25T02:00:00Z")
        invs = self.o.json("POST", "/api/invoices/generate", {"month": "2031-07"})[1]["invoices"]
        rows = self.o.json("GET", "/api/notifications?status=pending")[1]
        self.assertEqual([(r["attempts"], r["next_attempt_at"]) for r in rows], [(1, "2031-06-25T02:10:00Z")] * 2)
        self.assertEqual(self.tick()["retried"], 0)           # not yet due
        self.s.set_clock("2031-06-25T02:10:00Z")
        doc = self.tick()
        self.assertEqual((doc["retried"], doc["failed"]), (2, 2))
        self.assertEqual({r["status"] for r in self.o.json("GET", "/api/notifications")[1]}, {"failed"})
        # pending due_soon rows: one invoice is paid in full -> cancelled; the other regenerated -> voided
        self.s.set_clock("2031-07-02T01:00:00Z")
        self.assertEqual(self.tick()["created"], 2)
        self.o.json("POST", "/api/invoices/%d/payments" % invs[0]["id"], {"amount": 10000, "date": "2031-07-02"})
        self.o.json("PUT", "/api/tenants/%d" % ts[1]["id"], {"monthly_rent": 12000})
        st, re = self.o.json("POST", "/api/invoices/%d/regenerate" % invs[1]["id"])
        self.assertEqual(re["revision"], 2)
        t2 = self.s.login("t2", "t2pass123")
        notes = t2.json("GET", "/api/me/notifications")[1]
        self.assertEqual(notes[0]["kind"], "correction")
        self.assertEqual((notes[0]["content"]["old_total"], notes[0]["content"]["total"], notes[0]["content"]["balance"]), (10000, 12000, 12000))
        self.assertTrue([n for n in notes if n["kind"] == "due_soon"][0]["voided"])
        os.remove(os.path.join(self.s.dir, "outbox.fail"))
        self.s.set_clock("2031-07-02T01:10:00Z")             # the correction failed once at 01:00: retry due at 01:10
        doc = self.tick()
        self.assertEqual((doc["cancelled"], doc["voided"]), (1, 1))
        self.assertEqual((doc["created"], doc["sent"], doc["retried"]), (1, 2, 1))   # due_soon of revision 2, and the correction
        # privacy: a tenant reads only his own
        self.assertTrue(all(n["content"]["invoice_id"] == invs[1]["id"] for n in notes))
        self.assertEqual(t2.json("GET", "/api/notifications")[0], 403)
        self.assertEqual({a["action"] for a in self.o.json("GET", "/api/audit")[1]} >= {"notify_failed", "notify_void", "rules_update"}, True)

    def test_water(self):
        pid, us, ts = self.rented(units=2, rent=0)
        st, w = self.o.json("POST", "/api/properties/%d/meters" % pid, {"name": "Water", "service": "water"})
        self.assertEqual((st, w["kind"], w["service"]), (201, "common", "water"))
        wr = self.rate(pid, {"name": "w", "service": "water", "kind": "flat", "flat": {"summer": "3", "nonsummer": "3"}})
        pr = self.rate(pid)

        def per(service, start, end, rid, readings):
            return self.o.json("POST", "/api/properties/%d/periods" % pid, {"service": service, "start": start, "end": end,
                                                                            "rate_id": rid, "readings": readings})
        self.assertEqual(per("water", "2031-07-01", "2031-07-27", wr, [{"meter_id": w["id"], "start": 0, "end": 9}])[1]["error"], "bad_period")
        self.assertEqual(per("water", "2031-07-01", "2031-09-01", wr, [{"meter_id": w["id"], "start": 0, "end": 9}])[0], 400)
        self.assertEqual(per("power", "2031-07-01", "2031-09-01", pr, [{"meter_id": u["meter_id"], "start": 0, "end": 1} for u in us])[1]["error"], "bad_period")
        self.assertEqual(per("water", "2031-07-01", "2031-08-31", pr, [{"meter_id": w["id"], "start": 0, "end": 9}])[0], 422)
        st, wd = per("water", "2031-07-01", "2031-08-31", wr, [{"meter_id": w["id"], "start": 0, "end": 9}])
        self.assertEqual((st, wd["bill"]["total"], [t["total"] for t in wd["bill"]["tenants"]]), (201, 27, [14, 13]))
        st, pd = per("power", "2031-08-01", "2031-08-31", pr, [{"meter_id": u["meter_id"], "start": 0, "end": 1} for u in us])
        self.assertEqual(st, 201)                             # services may overlap
        stm = self.o.json("GET", "/api/tenants/%d/statements" % ts[0]["id"])[1]
        self.assertEqual([(x["service"], x["start"]) for x in stm], [("water", "2031-07-01"), ("power", "2031-08-01")])
        self.assertEqual([x["service"] for x in self.o.json("GET", "/api/tenants/%d/statements?service=water" % ts[0]["id"])[1]], ["water"])
        for p in (wd, pd):
            self.o.json("POST", "/api/periods/%d/settle" % p["id"])
        inv = self.o.json("POST", "/api/invoices/generate", {"month": "2031-08"})[1]["invoices"][0]
        self.assertEqual([(l["type"], l["amount"]) for l in inv["lines"]], [("rent", 0), ("water", 14), ("power", 6)])   # same end: period id order
        st, _, page = self.o.req("GET", "/properties/%d" % pid)
        self.assertIn("water", page.decode())

    def test_notification_pages(self):
        pid, us, ts = self.rented()
        self.s.set_clock("2031-06-25T02:00:00Z")
        self.o.json("POST", "/api/invoices/generate", {"month": "2031-07"})
        t1 = self.s.login("t1", "t1pass123")
        for client in (self.o, t1):
            st, _, body = client.req("GET", "/notifications")
            page = body.decode()
            self.assertEqual(st, 200)
            for needle in ('<html lang="en"', 'name="viewport"', "<main>", "<title>", 'role="alert"', "aria-describedby"):
                self.assertIn(needle, page)
        self.assertIn("cannot be turned off", t1.req("GET", "/notifications")[2].decode())
        self.assertIn("Run a tick", self.o.req("GET", "/notifications")[2].decode())
        self.assertEqual(self.s.client().req("GET", "/notifications")[0], 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
