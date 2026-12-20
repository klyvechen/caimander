"""Part 2 of roommeter: settling and amending periods, fees, invoices, payments, deposits, checkout,
the dashboard, the overview and the per-owner settings. The routes go into core.ROUTES."""
import calendar
import csv
import io
import json
import re
from datetime import date
from fractions import Fraction

import billing
from core import (O, C, T, STAFF, ApiError, PRICE_RE, bad, check_fields, is_int, need_date, need_name, not_found,
                  residence_end, route)

MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
DEDUCT_ITEMS = ("rent_arrears", "power_arrears", "damage")


def need_month(v, what="month"):
    m = MONTH_RE.match(v) if isinstance(v, str) else None
    if not m or not 1 <= int(m.group(2)) <= 12 or int(m.group(1)) < 1:
        raise bad("%s must be YYYY-MM" % what)
    return v


def month_bounds(month):
    y, m = int(month[:4]), int(month[5:7])
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def tenant_dates(t):
    return date.fromisoformat(t["move_in"]), residence_end(t)


def days_in_month(t, month):
    first, last = month_bounds(month)
    start, end = tenant_dates(t)
    return billing.overlap_days(start, end, first, last)


# ---------------------------------------------------------------- settling and amending

def owner_of_property(app, pid):
    return app.db.one("SELECT owner_id FROM properties WHERE id=?", pid)["owner_id"]


def store_revision(app, actor, period, revision, reason, rate_id, readings):
    bill = app.compute_period_bill(period, readings=readings, rate_id=rate_id, status="settled", revision=revision)
    app.db.run("INSERT INTO revisions(period_id, revision, reason, total, time, actor, rate_id, readings, bill) VALUES(?,?,?,?,?,?,?,?,?)",
               period["id"], revision, reason, bill["total"], app.clock.iso(), actor["name"], rate_id, json.dumps(readings), json.dumps(bill))
    app.db.run("UPDATE periods SET status='settled', revision=?, rate_id=?, readings=? WHERE id=?",
               revision, rate_id, json.dumps(readings), period["id"])
    return bill


@route("POST", r"/api/periods/(\d+)/settle", STAFF)
def api_settle(app, ctx, per_id):
    p = app.period_for(ctx.actor, int(per_id))
    if p["status"] != "draft":
        raise ApiError(409, "period_settled", "this period is already settled")
    store_revision(app, ctx.actor, p, 1, "settled", p["rate_id"], json.loads(p["readings"]))
    app.audit(ctx.actor["name"], "period_settle", "period:%d" % p["id"], owner_of_property(app, p["property_id"]), p["property_id"])
    return 200, app.period_out(app.db.one("SELECT * FROM periods WHERE id=?", p["id"]), True)


@route("POST", r"/api/periods/(\d+)/amend", (O,))
def api_amend(app, ctx, per_id):
    p = app.period_for(ctx.actor, int(per_id))
    b = ctx.body
    check_fields(b, {"reason", "readings", "rate_id"})
    reason = b.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ApiError(400, "reason_required", "an amendment needs a reason")
    if len(reason) > 500:
        raise bad("the reason is at most 500 characters")
    if p["status"] == "draft":
        raise ApiError(409, "not_settled", "only a settled period is amended; change a draft with PUT")
    prop = app.db.one("SELECT * FROM properties WHERE id=?", p["property_id"])
    rate_id = p["rate_id"]
    if "rate_id" in b:
        rate_id = app.rate_for_period(prop, p["service"], b["rate_id"])["id"]
    readings = json.loads(p["readings"])
    if "readings" in b:
        readings = app.check_readings(ctx.actor, prop, p["service"], b["readings"])
    store_revision(app, ctx.actor, p, p["revision"] + 1, reason, rate_id, readings)
    app.audit(ctx.actor["name"], "period_amend", "period:%d" % p["id"], prop["owner_id"], prop["id"])
    return 200, app.period_out(app.db.one("SELECT * FROM periods WHERE id=?", p["id"]), True)


@route("GET", r"/api/periods/(\d+)/revisions", STAFF)
def api_revisions(app, ctx, per_id):
    p = app.period_for(ctx.actor, int(per_id))
    return 200, [{"revision": r["revision"], "reason": r["reason"], "total": r["total"], "time": r["time"], "actor": r["actor"]}
                 for r in app.db.all("SELECT * FROM revisions WHERE period_id=? ORDER BY revision", p["id"])]


# ---------------------------------------------------------------- settings

@route("GET", "/api/settings", (O,))
def api_settings_get(app, ctx):
    return 200, {"power_max_price": app.power_cap(ctx.actor["id"])}


@route("PUT", "/api/settings", (O,))
def api_settings_put(app, ctx):
    b = ctx.body
    check_fields(b, {"power_max_price"})
    v = b.get("power_max_price")
    if not isinstance(v, str) or not PRICE_RE.match(v):
        raise bad("power_max_price is a decimal string, 0 or more, with at most 4 decimals")
    app.db.run("INSERT INTO settings(owner_id, power_max_price) VALUES(?,?) ON CONFLICT(owner_id) DO UPDATE SET power_max_price=excluded.power_max_price",
               ctx.actor["id"], v)
    app.audit(ctx.actor["name"], "settings_update", "settings:%d" % ctx.actor["id"], ctx.actor["id"])
    return 200, {"power_max_price": v}


# ---------------------------------------------------------------- fees

def fee_out(f):
    return {"id": f["id"], "property_id": f["property_id"], "name": f["name"], "amount": f["amount"], "mode": f["mode"],
            "from_month": f["from_month"], "to_month": f["to_month"]}


@route("POST", r"/api/properties/(\d+)/fees", STAFF)
def api_fee_create(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    b = ctx.body
    check_fields(b, {"name", "amount", "mode", "from_month", "to_month"})
    name = need_name(b.get("name"))
    amount = b.get("amount")
    if not is_int(amount) or amount < 0:
        raise bad("amount is whole yuan, 0 or more")
    if b.get("mode") not in ("per_unit", "split"):
        raise bad("mode is per_unit or split")
    frm = need_month(b.get("from_month"), "from_month")
    to = None
    if b.get("to_month") is not None:
        to = need_month(b["to_month"], "to_month")
        if to < frm:
            raise bad("to_month is before from_month")
    fid = app.db.run("INSERT INTO fees(property_id, name, amount, mode, from_month, to_month) VALUES(?,?,?,?,?,?)",
                     p["id"], name, amount, b["mode"], frm, to)
    app.audit(ctx.actor["name"], "fee_create", "fee:%d" % fid, p["owner_id"], p["id"])
    return 201, fee_out(app.db.one("SELECT * FROM fees WHERE id=?", fid))


@route("GET", r"/api/properties/(\d+)/fees", STAFF)
def api_fee_list(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    return 200, [fee_out(f) for f in app.db.all("SELECT * FROM fees WHERE property_id=? ORDER BY id", p["id"])]


# ---------------------------------------------------------------- invoices

def property_tenants(app, pid):
    return app.db.all("SELECT t.* FROM tenants t JOIN units u ON u.id=t.unit_id WHERE u.property_id=? ORDER BY t.id", pid)


def invoice_lines(app, tenant, month):
    first, last = month_bounds(month)
    ndays = (last - first).days + 1
    lived = days_in_month(tenant, month)
    rent = billing.round_half_up(Fraction((tenant["monthly_rent"] or 0) * lived, ndays))
    lines = [{"type": "rent", "days": lived, "amount": rent}]
    periods = app.db.all("SELECT * FROM periods WHERE property_id=? AND status!='draft' AND end>=? AND end<=? ORDER BY end, id",
                         tenant["property_id"], first.isoformat(), last.isoformat())
    for p in periods:
        view = billing.tenant_view(app.bill(p), tenant["id"])
        if not view:
            continue
        for l in sorted(view["tenant"]["lines"], key=lambda x: x["meter_id"]):
            lines.append({"type": p["service"], "period_id": p["id"], "meter_id": l["meter_id"], "meter_kind": l["kind"],
                          "qty_summer": l["qty_summer"], "qty_nonsummer": l["qty_nonsummer"], "amount": l["amount"]})
    fees = app.db.all("SELECT * FROM fees WHERE property_id=? AND from_month<=? AND (to_month IS NULL OR to_month>=?) ORDER BY id",
                      tenant["property_id"], month, month)
    others = None
    for f in fees:
        if f["mode"] == "per_unit":
            if lived > 0:
                lines.append({"type": "fee", "fee_id": f["id"], "name": f["name"], "amount": f["amount"]})
        else:
            if others is None:
                others = {t["id"]: days_in_month(t, month) for t in property_tenants(app, tenant["property_id"])}
            weights = {tid: w for tid, w in others.items() if w > 0}
            shares = billing.allocate(f["amount"], weights)
            if tenant["id"] in shares:
                lines.append({"type": "fee", "fee_id": f["id"], "name": f["name"], "amount": shares[tenant["id"]]})
    return lines


def invoice_out(app, inv, tenant=None):
    tenant = tenant or app.tenant_row(inv["tenant_id"])
    payments = app.db.all("SELECT id, amount, date FROM payments WHERE invoice_id=? ORDER BY id", inv["id"])
    paid = sum(p["amount"] for p in payments)
    balance = inv["total"] - paid
    if balance <= 0:
        status = "paid"
    elif paid > 0:
        status = "partial"
    else:
        status = "unpaid"
    overdue = 0
    if balance > 0:
        overdue = max(0, (app.clock.today() - date.fromisoformat(inv["due_date"])).days)
    return {"id": inv["id"], "tenant_id": inv["tenant_id"], "tenant": tenant["name"], "property_id": tenant["property_id"],
            "unit_id": tenant["unit_id"], "month": inv["month"], "lines": json.loads(inv["lines"]), "total": inv["total"],
            "due_date": inv["due_date"], "payments": payments, "paid": paid, "balance": balance, "payment_status": status,
            "overdue_days": overdue, "revision": inv["revision"], "warnings": []}


def tenants_in_scope(app, actor):
    out = []
    for pid in sorted(app.scope_property_ids(actor)):
        out.extend(app.tenant_row(t["id"]) for t in property_tenants(app, pid))
    return sorted(out, key=lambda t: t["id"])


def invoices_in_scope(app, actor, month=None, tenant_id=None):
    if actor["role"] == "tenant":
        tenants = [app.tenant_row(actor["tenant_id"])]
    else:
        tenants = tenants_in_scope(app, actor)
    if tenant_id is not None:
        tenants = [t for t in tenants if t["id"] == tenant_id]
    out = []
    for t in tenants:
        sql, args = "SELECT * FROM invoices WHERE tenant_id=?", [t["id"]]
        if month:
            sql += " AND month=?"
            args.append(month)
        out.extend(invoice_out(app, inv, t) for inv in app.db.all(sql, *args))
    out.sort(key=lambda i: (i["month"], i["tenant_id"], i["id"]))
    return out


def invoice_for(app, actor, inv_id):
    inv = app.db.one("SELECT * FROM invoices WHERE id=?", inv_id)
    if not inv:
        raise not_found()
    t = app.tenant_row(inv["tenant_id"])
    if actor["role"] == "tenant":
        if t["id"] != actor["tenant_id"]:
            raise not_found()
    elif not app.in_scope(actor, t["property_id"]):
        raise not_found()
    return inv, t


def generate(app, actor, month):
    out = []
    made = 0
    for t in tenants_in_scope(app, actor):
        if days_in_month(t, month) <= 0:
            continue
        inv = app.db.one("SELECT * FROM invoices WHERE tenant_id=? AND month=?", t["id"], month)
        if not inv:
            lines = invoice_lines(app, t, month)
            due = "%s-%02d" % (month, t["due_day"] or 1)
            iid = app.db.run("INSERT INTO invoices(tenant_id, month, revision, lines, total, due_date, created) VALUES(?,?,?,?,?,?,?)",
                             t["id"], month, 1, json.dumps(lines), sum(l["amount"] for l in lines), due, app.clock.iso())
            inv = app.db.one("SELECT * FROM invoices WHERE id=?", iid)
            made += 1
            for hook in ON_INVOICE_CREATED:
                hook(app, actor, inv)
        out.append(invoice_out(app, inv, t))
    app.audit(actor["name"], "invoice_generate", "month:%s (%d new)" % (month, made), actor["owner_id"])
    return out, made


@route("POST", "/api/invoices/generate", STAFF)
def api_invoice_generate(app, ctx):
    check_fields(ctx.body, {"month"})
    month = need_month(ctx.body.get("month"))
    invoices, made = generate(app, ctx.actor, month)
    return 201, {"month": month, "created": made, "invoices": invoices}


# part 3 hooks (notifications): f(app, actor, invoice row) and f(app, actor, old row, new row)
ON_INVOICE_CREATED = []
ON_INVOICE_REGENERATED = []


@route("GET", "/api/invoices", (O, C, T))
def api_invoice_list(app, ctx):
    q = ctx.query
    month = need_month(q["month"]) if q.get("month") else None
    tid = None
    if q.get("tenant_id"):
        if not q["tenant_id"].isdigit():
            raise bad("tenant_id must be a whole number")
        tid = int(q["tenant_id"])
        app.tenant_for(ctx.actor, tid)
    status = q.get("status") or None
    if status and status not in ("unpaid", "partial", "paid", "overdue"):
        raise bad("status is unpaid, partial, paid or overdue")
    out = invoices_in_scope(app, ctx.actor, month, tid)
    if status == "overdue":
        out = [i for i in out if i["overdue_days"] > 0]
    elif status:
        out = [i for i in out if i["payment_status"] == status]
    return 200, out


@route("GET", r"/api/invoices/(\d+)", (O, C, T))
def api_invoice_get(app, ctx, iid):
    inv, t = invoice_for(app, ctx.actor, int(iid))
    return 200, invoice_out(app, inv, t)


@route("POST", r"/api/invoices/(\d+)/regenerate", STAFF)
def api_invoice_regenerate(app, ctx, iid):
    inv, t = invoice_for(app, ctx.actor, int(iid))
    lines = invoice_lines(app, t, inv["month"])
    due = "%s-%02d" % (inv["month"], t["due_day"] or 1)
    app.db.run("UPDATE invoices SET lines=?, total=?, revision=revision+1, due_date=? WHERE id=?",
               json.dumps(lines), sum(l["amount"] for l in lines), due, inv["id"])
    app.audit(ctx.actor["name"], "invoice_regenerate", "invoice:%d" % inv["id"], app.owner_of_property(t["property_id"]), t["property_id"])
    new = app.db.one("SELECT * FROM invoices WHERE id=?", inv["id"])
    for hook in ON_INVOICE_REGENERATED:
        hook(app, ctx.actor, inv, new)
    return 200, invoice_out(app, new, t)


@route("POST", r"/api/invoices/(\d+)/payments", STAFF)
def api_payment(app, ctx, iid):
    inv, t = invoice_for(app, ctx.actor, int(iid))
    b = ctx.body
    check_fields(b, {"amount", "date"})
    amount = b.get("amount")
    if not is_int(amount) or amount <= 0:
        raise bad("amount is whole yuan above 0")
    day = need_date(b.get("date"), "date")
    cur = invoice_out(app, inv, t)
    if cur["paid"] + amount > inv["total"]:
        raise ApiError(422, "overpayment", "the balance is %d; a payment of %d is too much" % (cur["balance"], amount))
    pid = app.db.run("INSERT INTO payments(invoice_id, amount, date, created, actor) VALUES(?,?,?,?,?)",
                     inv["id"], amount, day.isoformat(), app.clock.iso(), ctx.actor["name"])
    app.audit(ctx.actor["name"], "payment_create", "payment:%d" % pid, app.owner_of_property(t["property_id"]), t["property_id"])
    return 201, invoice_out(app, inv, t)


@route("GET", r"/api/invoices\.csv", STAFF)
def api_invoice_csv(app, ctx):
    month = need_month(ctx.query["month"]) if ctx.query.get("month") else None
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["invoice_id", "tenant_id", "tenant", "contact", "month", "total", "paid", "balance", "payment_status", "overdue_days"])
    for i in invoices_in_scope(app, ctx.actor, month):
        t = app.tenant_row(i["tenant_id"])
        w.writerow([i["id"], i["tenant_id"], billing.safe_cell(t["name"]), billing.safe_cell(t["contact"] or ""), i["month"],
                    i["total"], i["paid"], i["balance"], i["payment_status"], i["overdue_days"]])
    ctx.raw = ("text/csv; charset=utf-8", out.getvalue().encode("utf-8"))
    ctx.extra_headers.append(("Content-Disposition", 'attachment; filename="invoices.csv"'))
    return 200, None


# ---------------------------------------------------------------- deposit and checkout

def deposit_summary(app, tid):
    entries = app.db.all("SELECT id, type, amount, date, item, reason FROM deposit_entries WHERE tenant_id=? ORDER BY id", tid)
    sums = {k: sum(e["amount"] for e in entries if e["type"] == k) for k in ("receive", "deduct", "refund")}
    return {"tenant_id": tid, "entries": entries, "received": sums["receive"], "deducted": sums["deduct"], "refunded": sums["refund"],
            "balance": sums["receive"] - sums["deduct"] - sums["refund"]}


def check_deduction(d):
    if not isinstance(d, dict):
        raise bad("a deduction is {item, amount, reason}")
    if d.get("item") not in DEDUCT_ITEMS:
        raise bad("item is one of %s" % ", ".join(DEDUCT_ITEMS))
    if not isinstance(d.get("reason"), str) or not d["reason"].strip():
        raise bad("a deduction needs a reason")
    if len(d["reason"]) > 500:
        raise bad("the reason is at most 500 characters")
    if not is_int(d.get("amount")) or d["amount"] <= 0:
        raise bad("amount is whole yuan above 0")


@route("POST", r"/api/tenants/(\d+)/deposit-entries", STAFF)
def api_deposit_entry(app, ctx, tid):
    t = app.tenant_for(ctx.actor, int(tid))
    b = ctx.body
    check_fields(b, {"type", "amount", "date", "item", "reason"})
    kind = b.get("type")
    if kind not in ("receive", "deduct", "refund"):
        raise bad("type is receive, deduct or refund")
    if kind == "deduct":
        check_deduction(b)
    elif not is_int(b.get("amount")) or b["amount"] <= 0:
        raise bad("amount is whole yuan above 0")
    if b.get("reason") is not None and (not isinstance(b["reason"], str) or len(b["reason"]) > 500):
        raise bad("the reason is text of at most 500 characters")
    day = need_date(b.get("date"), "date")
    cur = deposit_summary(app, t["id"])
    if kind != "receive" and b["amount"] > cur["balance"]:
        raise ApiError(422, "deposit_insufficient", "the deposit balance is %d" % cur["balance"])
    eid = app.db.run("INSERT INTO deposit_entries(tenant_id, type, amount, date, item, reason, created) VALUES(?,?,?,?,?,?,?)",
                     t["id"], kind, b["amount"], day.isoformat(), b.get("item") if kind == "deduct" else None, b.get("reason"),
                     app.clock.iso())
    app.audit(ctx.actor["name"], "deposit_entry", "deposit_entry:%d" % eid, app.owner_of_property(t["property_id"]), t["property_id"])
    out = deposit_summary(app, t["id"])
    out["entry"] = [e for e in out["entries"] if e["id"] == eid][0]
    return 201, out


@route("GET", r"/api/tenants/(\d+)/deposit", (O, C, T))
def api_deposit(app, ctx, tid):
    t = app.tenant_for(ctx.actor, int(tid))
    return 200, deposit_summary(app, t["id"])


@route("POST", r"/api/tenants/(\d+)/checkout", STAFF)
def api_checkout(app, ctx, tid):
    t = app.tenant_for(ctx.actor, int(tid))
    b = ctx.body
    check_fields(b, {"deductions"})
    if t["checked_out"]:
        raise ApiError(409, "already_checked_out", "this tenant has already checked out")
    today = app.clock.today()
    if not (t["move_out"] or (t["contract_end"] and date.fromisoformat(t["contract_end"]) < today)):
        raise ApiError(409, "not_terminated", "the contract is still running: set move_out first")
    deductions = b.get("deductions", [])
    if not isinstance(deductions, list):
        raise bad("deductions is a list")
    for d in deductions:
        check_deduction(d)
        check_fields(d, {"item", "amount", "reason"})
    cur = deposit_summary(app, t["id"])
    deducted = sum(d["amount"] for d in deductions)
    if deducted > cur["balance"]:
        raise ApiError(422, "deposit_insufficient", "the deposit balance is %d, the deductions %d" % (cur["balance"], deducted))
    for d in deductions:
        app.db.run("INSERT INTO deposit_entries(tenant_id, type, amount, date, item, reason, created) VALUES(?,?,?,?,?,?,?)",
                   t["id"], "deduct", d["amount"], today.isoformat(), d["item"], d["reason"], app.clock.iso())
    refunded = cur["balance"] - deducted
    if refunded > 0:
        app.db.run("INSERT INTO deposit_entries(tenant_id, type, amount, date, item, reason, created) VALUES(?,?,?,?,?,?,?)",
                   t["id"], "refund", refunded, today.isoformat(), None, "checkout", app.clock.iso())
    app.db.run("UPDATE tenants SET checked_out=? WHERE id=?", today.isoformat(), t["id"])
    app.audit(ctx.actor["name"], "checkout", "tenant:%d" % t["id"], app.owner_of_property(t["property_id"]), t["property_id"])
    out = deposit_summary(app, t["id"])
    out.update({"deducted": deducted, "refunded": refunded, "balance": out["balance"]})
    return 201, out


# ---------------------------------------------------------------- dashboard and overview

def dashboard(app, actor):
    today = app.clock.today()
    expiring = []
    for t in tenants_in_scope(app, actor):
        if t["move_out"] or not t["contract_end"]:
            continue
        left = (date.fromisoformat(t["contract_end"]) - today).days
        if 0 <= left <= 30:
            expiring.append({"tenant_id": t["id"], "name": t["name"], "unit_id": t["unit_id"], "contract_end": t["contract_end"],
                             "days_left": left})
    expiring.sort(key=lambda x: (x["days_left"], x["tenant_id"]))
    overdue = [{"invoice_id": i["id"], "tenant_id": i["tenant_id"], "name": i["tenant"], "month": i["month"], "balance": i["balance"],
                "overdue_days": i["overdue_days"]} for i in invoices_in_scope(app, actor) if i["overdue_days"] > 0]
    overdue.sort(key=lambda x: (-x["overdue_days"], x["invoice_id"]))
    return {"today": today.isoformat(), "expiring": expiring, "overdue": overdue}


@route("GET", "/api/dashboard", STAFF)
def api_dashboard(app, ctx):
    return 200, dashboard(app, ctx.actor)


def overview(app, actor, month=None):
    month = month or app.clock.today().isoformat()[:7]
    props = []
    invoices = invoices_in_scope(app, actor)
    for pid in sorted(app.scope_property_ids(actor)):
        p = app.db.one("SELECT * FROM properties WHERE id=?", pid)
        mine = [i for i in invoices if i["property_id"] == pid]
        props.append({"property_id": pid, "name": p["name"],
                      "receivable": sum(i["total"] for i in mine if i["month"] == month),
                      "received": sum(i["paid"] for i in mine if i["month"] == month),
                      "overdue": sum(i["balance"] for i in mine if i["overdue_days"] > 0)})
    return {"month": month, "receivable": sum(p["receivable"] for p in props), "received": sum(p["received"] for p in props),
            "overdue": sum(p["overdue"] for p in props), "properties": props}


@route("GET", "/api/overview", STAFF)
def api_overview(app, ctx):
    month = need_month(ctx.query["month"]) if ctx.query.get("month") else None
    return 200, overview(app, ctx.actor, month)

