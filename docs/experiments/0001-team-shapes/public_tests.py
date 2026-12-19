#!/usr/bin/env python3
"""The fifteen public (five for each part) acceptance tests of roommeter (STAGE1.md, STAGE2.md and STAGE3.md). Shown to every group.

    python3 public_tests.py [--stage=1,2] -- python3 roommeter.py [--verbose]

Prints one FAIL line per failed test and, last, `PASS n/15` (`--stage=1` runs the five of part 1 only). The real check has about a
hundred and ninety more tests that nobody sees; these fifteen only tell you that the basics are in place.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import Server, run, test  # noqa: E402

PLANTED_ID = "A12345" + "6789"       # a made-up number, written in two pieces so no scanner takes it for a real one
RENT = dict(contract_end="2031-12-31", monthly_rent=10000, due_day=5, deposit=20000)   # part 2 fields of a tenant
FLAT = {"name": "flat", "service": "power", "kind": "flat", "flat": {"summer": "6.00", "nonsummer": "4.00"}}


def rate(owner, property_id, body=FLAT):
    status, doc = owner.json("POST", "/api/properties/%d/rates" % property_id, body)
    assert status == 201, "rate: %s %r" % (status, doc)
    return doc["id"]


def period(owner, group, start, end, rate_id, readings, expect=201, **extra):
    status, doc = owner.json("POST", "/api/properties/%d/periods" % group,
                                dict({"service": "power", "start": start, "end": end, "rate_id": rate_id, "readings": readings}, **extra))
    assert status == expect, "period %s..%s: %s %r" % (start, end, status, doc)
    return doc


def reading(meter, start, end, **extra):
    return dict({"meter_id": meter, "start": start, "end": end}, **extra)


@test("stage1")
def flat_bill_one_suite():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, units=1, tenants=1)
        doc = period(c, gid, "2031-07-01", "2031-07-31", rate(c, gid), [reading(units[0]["meter_id"], 100, 200)])
        bill = doc["bill"]
        assert bill["days"] == 31 and bill["total"] == 600, "100 kWh at the summer price 6.00 is 600: %r" % bill["total"]
        assert [t["total"] for t in bill["tenants"]] == [600], "tenant total: %r" % bill["tenants"]
        assert bill["meters"][0]["qty_summer"] == "100.00" and bill["meters"][0]["qty_nonsummer"] == "0.00", "split: %r" % bill["meters"][0]
        code, out, err = s.cli("report", "--period", str(doc["id"]))
        assert code == 0 and out.splitlines() == ["period %d power 2031-07-01 2031-07-31 revision 1 draft" % doc["id"], "T1: 600", "landlord: 0", "total: 600"], "report: %d %r %r" % (code, out[:200], err[:200])


@test("stage1")
def common_meter_and_the_odd_yuan():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, units=2, tenants=2)
        status, common = c.json("POST", "/api/properties/%d/meters" % gid, {"name": "Hall"})
        assert status == 201, "common meter: %s" % status
        rid = rate(c, gid, {"name": "one", "service": "power", "kind": "flat", "flat": {"summer": "1.00", "nonsummer": "1.00"}})
        doc = period(c, gid, "2031-01-10", "2031-01-20", rid,
                     [reading(units[0]["meter_id"], 0, 10), reading(units[1]["meter_id"], 0, 20), reading(common["id"], 100, 101)])
        totals = {t["tenant_id"]: t["total"] for t in doc["bill"]["tenants"]}
        # the 1 yuan of the common meter is split in two: the odd yuan goes to the lower tenant id
        assert totals == {tenants[0]["id"]: 11, tenants[1]["id"]: 20}, "totals: %r" % totals
        assert doc["bill"]["total"] == 31 and doc["bill"]["landlord_absorbed"] == 0, "bill: %r" % doc["bill"]


@test("stage1")
def decreasing_reading_and_rollover():
    with Server() as s:
        c = s.owner()
        gid, units, _ = s.setup(c)
        rid = rate(c, gid)
        m = units[0]["meter_id"]
        status, doc = c.json("POST", "/api/properties/%d/periods" % gid, {"service": "power", "start": "2031-01-01", "end": "2031-01-31", "rate_id": rid,
                                                                   "readings": [reading(m, 50, 40)]})
        assert status == 422 and doc["error"] == "reading_decreased" and doc["message"], "decreasing: %s %r" % (status, doc)
        doc = period(c, gid, "2031-01-01", "2031-01-31", rid, [reading(m, 50, 40, rollover=True)])
        assert doc["bill"]["meters"][0]["usage"] == "9990.00", "9999 -> 0 -> 40 from 50 is 9990: %r" % doc["bill"]["meters"][0]["usage"]


@test("stage1")
def a_tenant_sees_only_his_own():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, units=2, tenants=2)
        doc = period(c, gid, "2031-07-01", "2031-07-31", rate(c, gid), [reading(units[0]["meter_id"], 0, 10), reading(units[1]["meter_id"], 0, 20)])
        pid = doc["id"]
        assert s.client().login("owner1", "wrong-password") == 401, "a wrong password must be 401"
        assert s.client().json("GET", "/api/properties")[0] == 401, "no login must be 401"
        t1 = s.login(("t1", "tenantpass1"))
        status, bill = t1.json("GET", "/api/periods/%d/bill" % pid)
        assert status == 200 and bill["tenant"]["total"] == 60 and "meters" not in bill and "tenants" not in bill, "own bill: %s %r" % (status, bill)
        assert t1.json("GET", "/api/properties")[0] == 200, "a tenant lists his properties"
        status, _, body = t1.req("GET", "/receipt/%d/%d" % (pid, tenants[1]["id"]))
        assert status in (403, 404) and b"120" not in body, "another tenant's receipt: %s" % status
        assert t1.json("POST", "/api/properties", {"name": "Mine"})[0] == 403, "a tenant cannot make a property"
        other = s.owner("owner2", "ownerpass2")
        pid2, units2, _ = s.setup(other, tenants=0, name="South")
        assert c.json("POST", "/api/properties/%d/units" % pid2, {"name": "X"})[0] == 404, "another owner's property must be 404 for this owner"
        assert c.json("GET", "/api/properties/%d/rates" % pid2)[0] == 404, "another owner's rates"


@test("stage1")
def the_receipt_page():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, units=1, tenants=0)
        planted = '<i>Ann</i> "x"'
        tenant = s.tenant(c, units[0]["id"], planted, ("ann1", "annpass123"))
        doc = period(c, gid, "2031-07-01", "2031-07-31", rate(c, gid), [reading(units[0]["meter_id"], 0, 10)])
        status, headers, body = c.req("GET", "/receipt/%d/%d" % (doc["id"], tenant["id"]))
        page = body.decode("utf-8")
        assert status == 200 and "text/html" in headers.get("content-type", ""), "receipt: %s" % status
        assert 'name="viewport"' in page and "<html lang=" in page and "<main" in page, "page basics"
        assert planted not in page and "&lt;i&gt;" in page, "the name is not escaped"
        assert "60" in page and "http://" not in page and "https://" not in page, "total or external reference"


@test("stage2")
def settled_is_final():
    with Server() as s:
        c = s.owner()
        gid, units, _ = s.setup(c, **RENT)
        doc = period(c, gid, "2031-07-01", "2031-07-31", rate(c, gid), [reading(units[0]["meter_id"], 100, 200)])
        pid = doc["id"]
        assert c.json("POST", "/api/periods/%d/settle" % pid)[0] == 200, "settle"
        status, err = c.json("PUT", "/api/periods/%d" % pid, {"readings": [reading(units[0]["meter_id"], 100, 300)]})
        assert status == 409 and err["error"] == "period_settled", "PUT on a settled period: %s %r" % (status, err)
        assert c.json("DELETE", "/api/periods/%d" % pid)[0] == 409, "DELETE on a settled period"
        status, err = c.json("POST", "/api/periods/%d/amend" % pid, {"reason": "", "readings": [reading(units[0]["meter_id"], 100, 300)]})
        assert status == 400 and err["error"] == "reason_required", "amend without a reason: %s %r" % (status, err)
        status, doc = c.json("POST", "/api/periods/%d/amend" % pid, {"reason": "misread", "readings": [reading(units[0]["meter_id"], 100, 300)]})
        assert status == 200 and doc["revision"] == 2 and doc["bill"]["total"] == 1200, "amend: %s %r" % (status, doc)
        revisions = c.json("GET", "/api/periods/%d/revisions" % pid)[1]
        assert [r["revision"] for r in revisions] == [1, 2] and revisions[1]["reason"] == "misread", "revisions: %r" % revisions


@test("stage2")
def contracts_cannot_overlap():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, **RENT)
        body = {"name": "New", "unit_id": units[0]["id"], "move_in": "2031-12-31", "contract_end": "2032-12-30", "monthly_rent": 9000, "due_day": 5,
                "deposit": 9000, "account": {"name": "new1", "password": "newpass123"}}
        status, err = c.json("POST", "/api/tenants", body)
        assert status == 409 and err["error"] == "contract_overlap", "one day of overlap: %s %r" % (status, err)
        body.update(move_in="2032-01-01", contract_end="2032-12-31")
        assert c.json("POST", "/api/tenants", body)[0] == 201, "the next day is free"


@test("stage2")
def invoice_payment_and_days_late():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, **RENT)
        doc = period(c, gid, "2031-07-01", "2031-07-31", rate(c, gid), [reading(units[0]["meter_id"], 100, 200)])
        c.json("POST", "/api/periods/%d/settle" % doc["id"])
        s.set_clock("2031-07-10T02:00:00Z")
        status, made = c.json("POST", "/api/invoices/generate", {"month": "2031-07"})
        assert status == 201, "generate: %s %r" % (status, made)
        inv = made["invoices"][0]
        assert [l["type"] for l in inv["lines"]] == ["rent", "power"] and inv["total"] == 10600 and inv["due_date"] == "2031-07-05", "invoice: %r" % inv
        assert inv["overdue_days"] == 5 and inv["payment_status"] == "unpaid", "late: %r" % inv
        status, paid = c.json("POST", "/api/invoices/%d/payments" % inv["id"], {"amount": 5000, "date": "2031-07-10"})
        assert status in (200, 201), "payment: %s %r" % (status, paid)
        got = c.json("GET", "/api/invoices/%d" % inv["id"])[1]
        assert got["paid"] == 5000 and got["balance"] == 5600 and got["payment_status"] == "partial" and got["overdue_days"] == 5, "partial: %r" % got
        assert c.json("POST", "/api/invoices/generate", {"month": "2031-07"})[1]["invoices"][0]["id"] == inv["id"], "generate is repeatable"


@test("stage2")
def deposit_and_checkout():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, **RENT)
        tid = tenants[0]["id"]
        assert c.json("POST", "/api/tenants/%d/deposit-entries" % tid, {"type": "receive", "amount": 20000, "date": "2031-01-01"})[0] in (200, 201), "receive"
        status, err = c.json("POST", "/api/tenants/%d/checkout" % tid, {"deductions": []})
        assert status == 409 and err["error"] == "not_terminated", "checkout of a running contract: %s %r" % (status, err)
        assert c.json("PUT", "/api/tenants/%d" % tid, {"move_out": "2031-06-30"})[0] == 200, "move out"
        s.set_clock("2031-07-01T00:00:00Z")
        status, doc = c.json("POST", "/api/tenants/%d/checkout" % tid, {"deductions": [{"item": "damage", "amount": 3000, "reason": "door"}]})
        assert status in (200, 201) and (doc["deducted"], doc["refunded"], doc["balance"]) == (3000, 17000, 0), "checkout: %s %r" % (status, doc)


@test("stage2")
def no_identity_numbers():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, units=1, tenants=0)
        body = {"name": "Zed", "unit_id": units[0]["id"], "move_in": "2031-01-01", "contract_end": "2031-12-31", "monthly_rent": 8000, "due_day": 5,
                "deposit": 8000, "account": {"name": "zed1", "password": "zedpass123"}, "id_number": PLANTED_ID}
        status, err = c.json("POST", "/api/tenants", body)
        assert status == 400 and err["error"] == "unknown_field", "an extra field: %s %r" % (status, err)
        assert PLANTED_ID.encode() not in s.db_bytes(), "the number was kept"


@test("stage3")
def the_first_notice_and_a_second_tick():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, **RENT)
        s.set_clock("2031-06-25T02:00:00Z")
        c.json("POST", "/api/invoices/generate", {"month": "2031-07"})
        t1 = s.login(("t1", "tenantpass1"))
        status, notes = t1.json("GET", "/api/me/notifications")
        issued = [n for n in notes if n["kind"] == "issued"]
        assert status == 200 and len(issued) == 1 and issued[0]["content"]["total"] == 10000, "issued: %s %r" % (status, notes)
        s.set_clock("2031-07-10T02:00:00Z")                      # five days after the due date
        first = c.json("POST", "/api/notifications/tick")[1]
        second = c.json("POST", "/api/notifications/tick")[1]
        assert first["created"] >= 1 and second["created"] == 0, "the first tick makes notices, the second makes none: %r %r" % (first, second)
        notes = t1.json("GET", "/api/me/notifications")[1]
        assert [n["kind"] for n in notes].count("overdue") == 1 and [n["kind"] for n in notes].count("issued") == 1, "notices: %r" % [n["kind"] for n in notes]


@test("stage3")
def water_is_billed_every_two_months():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, **RENT)
        status, meter = c.json("POST", "/api/properties/%d/meters" % gid, {"name": "Water", "service": "water"})
        assert status == 201, "water meter: %s %r" % (status, meter)
        water = {"name": "w", "service": "water", "kind": "flat", "flat": {"summer": "3.00", "nonsummer": "3.00"}}
        wid = rate(c, gid, water)
        body = {"service": "water", "start": "2031-07-01", "end": "2031-08-31", "rate_id": wid, "readings": [reading(meter["id"], 0, 62)]}
        status, doc = c.json("POST", "/api/properties/%d/periods" % gid, body)
        assert status == 201 and doc["bill"]["total"] == 186 and doc["bill"]["tenants"][0]["total"] == 186, "two months of water: %s %r" % (status, doc)
        short = dict(body, start="2031-10-01", end="2031-10-20", readings=[reading(meter["id"], 62, 70)])
        assert c.json("POST", "/api/properties/%d/periods" % gid, short)[0] == 400, "a water period of 20 days"


@test("stage3")
def a_paid_invoice_gets_no_more_notices():
    with Server() as s:
        c = s.owner()
        gid, units, tenants = s.setup(c, **RENT)
        s.set_clock("2031-06-25T02:00:00Z")
        inv = c.json("POST", "/api/invoices/generate", {"month": "2031-07"})[1]["invoices"][0]
        assert c.json("POST", "/api/invoices/%d/payments" % inv["id"], {"amount": 10000, "date": "2031-06-26"})[0] in (200, 201), "payment"
        s.set_clock("2031-07-10T02:00:00Z")
        c.json("POST", "/api/notifications/tick")
        kinds = [n["kind"] for n in s.login(("t1", "tenantpass1")).json("GET", "/api/me/notifications")[1]]
        assert "overdue" not in kinds and "due_today" not in kinds, "a paid invoice: %r" % kinds


@test("stage3")
def overdue_cannot_be_turned_off():
    with Server() as s:
        c = s.owner()
        s.setup(c, **RENT)
        t1 = s.login(("t1", "tenantpass1"))
        status, err = t1.json("PUT", "/api/me/notification-prefs", {"disabled": ["overdue"]})
        assert status == 400 and err["error"] == "cannot_disable", "overdue: %s %r" % (status, err)
        assert t1.json("PUT", "/api/me/notification-prefs", {"disabled": ["due_soon"]})[0] == 200, "due_soon can be turned off"
        assert c.json("PUT", "/api/notification-rules", {"before_days": 31})[0] == 400, "before_days is 0 to 30"


@test("stage3")
def a_failed_delivery_is_tried_again():
    with Server() as s:
        c = s.owner()
        s.setup(c, **RENT)
        s.outbox_fail(True)
        s.set_clock("2031-06-25T02:00:00Z")
        c.json("POST", "/api/invoices/generate", {"month": "2031-07"})
        assert s.outbox_lines() == [], "nothing is delivered while the channel fails"
        s.outbox_fail(False)
        s.set_clock("2031-06-25T03:00:00Z")                      # an hour later: past retry_minutes (30)
        result = c.json("POST", "/api/notifications/tick")[1]
        assert result["sent"] >= 1 and len(s.outbox_lines()) >= 1, "the retry: %r %r" % (result, s.outbox_lines())

if __name__ == "__main__":
    sys.exit(run())
