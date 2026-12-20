"""Fees, invoices, payments, deposits, the dashboard, the overview and the settings (part 2).

As in rm_core: every function takes the database and the user, and anything out of scope is 404.
"""
import calendar
import datetime
import json
import re

import rm_billing
import rm_core as core
import rm_db
import rm_notify as notify
from rm_errors import ApiError, bad_field, not_found

STAFF = core.STAFF
MONTH_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
DEDUCT_ITEMS = ("rent_arrears", "power_arrears", "damage")
STATUSES = ("unpaid", "partial", "paid", "overdue")


def month_value(value, key="month"):
    if not isinstance(value, str) or not MONTH_RE.fullmatch(value) or value.startswith("0000"):
        raise bad_field("%s must be YYYY-MM." % key)
    return value


def month_bounds(month):
    year, number = int(month[:4]), int(month[5:])
    return datetime.date(year, number, 1), datetime.date(year, number, calendar.monthrange(year, number)[1])


def days_lived(tenant, first, last):
    return rm_billing.overlap_days(first, last, rm_billing.day(tenant["move_in"]), rm_billing.last_day(tenant))


def scoped_tenants(db, user):
    """Tenant rows (with property_id) the user may see, by id."""
    rows = db.execute("SELECT t.*, u.property_id FROM tenants t JOIN units u ON u.id=t.unit_id ORDER BY t.id").fetchall()
    if user["role"] == "tenant":
        return [r for r in rows if r["account_id"] == user["id"]]
    ids = core.property_ids(db, user)
    return [r for r in rows if r["property_id"] in ids]


# ---- fees

def fee_json(row):
    return {k: row[k] for k in ("id", "property_id", "name", "amount", "mode", "from_month", "to_month")}


def create_fee(db, user, property_id, body):
    core.need(user, *STAFF)
    core.get_property(db, user, property_id)
    core.only_fields(body, "name", "amount", "mode", "from_month", "to_month")
    name = core.name_field(body)
    amount = core.money_field(body, "amount")
    mode = body.get("mode")
    if mode not in ("per_unit", "split"):
        raise bad_field("mode must be per_unit or split.")
    first = month_value(body.get("from_month"), "from_month")
    last = month_value(body["to_month"], "to_month") if body.get("to_month") is not None else None
    if last and last < first:
        raise bad_field("to_month must not be before from_month.")
    fee_id = db.execute("INSERT INTO fees(property_id, name, amount, mode, from_month, to_month) VALUES(?,?,?,?,?,?)",
                        (property_id, name, amount, mode, first, last)).lastrowid
    core.log(db, user, "fee_create", "fee:%d" % fee_id, property_id)
    return fee_json(db.execute("SELECT * FROM fees WHERE id=?", (fee_id,)).fetchone())


def list_fees(db, property_id):
    return [fee_json(r) for r in db.execute("SELECT * FROM fees WHERE property_id=? ORDER BY id", (property_id,))]


# ---- invoices

def invoice_lines(db, tenant, month):
    first, last = month_bounds(month)
    lived = days_lived(tenant, first, last)
    rent = rm_billing.round_half_up(rm_billing.Fraction(tenant["monthly_rent"] * lived, (last - first).days + 1))
    lines = [{"type": "rent", "amount": rent}]
    periods = db.execute('SELECT * FROM periods WHERE property_id=? AND status=\'settled\' AND "end">=? AND "end"<=? '
                         'ORDER BY "end", id', (tenant["property_id"], first.isoformat(), last.isoformat())).fetchall()
    for period in periods:
        entry = core.share_of(core.compute_bill(db, period), tenant["id"])
        for line in sorted(entry["lines"] if entry else [], key=lambda x: x["meter_id"]):
            lines.append({"type": period["service"], "period_id": period["id"], "meter_kind": line["kind"],
                          "qty_summer": line["qty_summer"], "qty_nonsummer": line["qty_nonsummer"],
                          "amount": line["amount"]})
    person_days = {t["id"]: n for t in core.property_tenants(db, tenant["property_id"])
                   for n in [days_lived(t, first, last)] if n}
    if tenant["id"] in person_days:
        for fee in list_fees(db, tenant["property_id"]):
            if fee["from_month"] <= month and (fee["to_month"] is None or month <= fee["to_month"]):
                amount = fee["amount"]
                if fee["mode"] == "split":
                    amount = rm_billing.split(amount, person_days)[tenant["id"]]
                lines.append({"type": "fee", "fee_id": fee["id"], "name": fee["name"], "amount": amount})
    return lines


def due_date(tenant, month):
    return "%s-%02d" % (month, tenant["due_day"])


def invoice_json(db, row):
    payments = [dict(r) for r in db.execute("SELECT id, amount, date FROM payments WHERE invoice_id=? ORDER BY id",
                                            (row["id"],))]
    paid = sum(p["amount"] for p in payments)
    balance = row["total"] - paid
    late = (rm_db.today() - rm_billing.day(row["due_date"])).days
    return {"id": row["id"], "tenant_id": row["tenant_id"], "month": row["month"], "lines": json.loads(row["lines"]),
            "total": row["total"], "due_date": row["due_date"], "payments": payments, "paid": paid, "balance": balance,
            "payment_status": "paid" if balance <= 0 else "partial" if paid else "unpaid",
            "overdue_days": max(0, late) if balance > 0 else 0, "revision": row["revision"], "warnings": []}


def generate_invoices(db, user, body):
    core.need(user, *STAFF)
    core.only_fields(body, "month")
    month = month_value(body.get("month"))
    first, last = month_bounds(month)
    out = []
    for tenant in scoped_tenants(db, user):
        if not days_lived(tenant, first, last):
            continue
        row = db.execute("SELECT * FROM invoices WHERE tenant_id=? AND month=?", (tenant["id"], month)).fetchone()
        if not row:
            lines = invoice_lines(db, tenant, month)
            new_id = db.execute("INSERT INTO invoices(tenant_id, month, lines, total, due_date) VALUES(?,?,?,?,?)",
                                (tenant["id"], month, json.dumps(lines), sum(x["amount"] for x in lines),
                                 due_date(tenant, month))).lastrowid
            row = db.execute("SELECT * FROM invoices WHERE id=?", (new_id,)).fetchone()
            notify.issued(db, user, invoice_json(db, row))
        out.append(invoice_json(db, row))
    core.log(db, user, "invoice_generate", "month:%s" % month)
    return {"invoices": out}


def find_invoice(db, user, invoice_id):
    """(invoice row, tenant row) within scope."""
    core.need(user, "owner", "caretaker", "tenant")
    row = db.execute("SELECT * FROM invoices WHERE id=?", (invoice_id,)).fetchone()
    if not row:
        raise not_found()
    return row, core.get_tenant(db, user, row["tenant_id"])


def get_invoice(db, user, invoice_id):
    return invoice_json(db, find_invoice(db, user, invoice_id)[0])


def regenerate_invoice(db, user, invoice_id, body):
    core.need(user, *STAFF)
    row, tenant = find_invoice(db, user, invoice_id)
    core.only_fields(body)
    lines = invoice_lines(db, tenant, row["month"])
    db.execute("UPDATE invoices SET lines=?, total=?, due_date=?, revision=revision+1 WHERE id=?",
               (json.dumps(lines), sum(x["amount"] for x in lines), due_date(tenant, row["month"]), invoice_id))
    core.log(db, user, "invoice_regenerate", "invoice:%d" % invoice_id, tenant["property_id"])
    out = get_invoice(db, user, invoice_id)
    notify.corrected(db, user, out, row["total"])
    return out


def add_payment(db, user, invoice_id, body):
    core.need(user, *STAFF)
    row, tenant = find_invoice(db, user, invoice_id)
    core.only_fields(body, "amount", "date")
    amount = core.money_field(body, "amount", least=1)
    date = core.date_field(body, "date")
    if amount > invoice_json(db, row)["balance"]:
        raise ApiError(422, "overpayment", "The payment is more than what is still to pay.")
    db.execute("INSERT INTO payments(invoice_id, amount, date) VALUES(?,?,?)", (invoice_id, amount, date))
    core.log(db, user, "payment_create", "invoice:%d" % invoice_id, tenant["property_id"])
    return get_invoice(db, user, invoice_id)


def list_invoices(db, user, month=None, tenant_id=None, status=None):
    core.need(user, "owner", "caretaker", "tenant")
    if month is not None:
        month_value(month)
    if status is not None and status not in STATUSES:
        raise bad_field("status is unpaid, partial, paid or overdue.")
    ids = {t["id"] for t in scoped_tenants(db, user)}
    if tenant_id is not None:
        if tenant_id not in ids:
            raise not_found()
        ids = {tenant_id}
    out = []
    for row in db.execute("SELECT * FROM invoices ORDER BY month, tenant_id").fetchall():
        if row["tenant_id"] not in ids or (month is not None and row["month"] != month):
            continue
        invoice = invoice_json(db, row)
        if status is None or (invoice["overdue_days"] > 0 if status == "overdue"
                              else invoice["payment_status"] == status):
            out.append(invoice)
    return out


def invoices_csv(db, user, month=None):
    core.need(user, *STAFF)
    tenants = {t["id"]: t for t in scoped_tenants(db, user)}
    rows = [("invoice_id", "tenant_id", "tenant", "contact", "month", "total", "paid", "balance", "payment_status",
             "overdue_days")]
    for i in list_invoices(db, user, month):
        t = tenants[i["tenant_id"]]
        rows.append((i["id"], t["id"], t["name"], t["contact"], i["month"], i["total"], i["paid"], i["balance"],
                     i["payment_status"], i["overdue_days"]))
    return core.csv_lines(rows)


# ---- deposit

def deposit_summary(db, tenant_id):
    entries = [dict(r) for r in db.execute("SELECT id, type, amount, date, item, reason FROM deposit_entries "
                                           "WHERE tenant_id=? ORDER BY id", (tenant_id,))]
    total = {kind: sum(e["amount"] for e in entries if e["type"] == kind) for kind in ("receive", "deduct", "refund")}
    return {"entries": entries, "received": total["receive"], "deducted": total["deduct"], "refunded": total["refund"],
            "balance": total["receive"] - total["deduct"] - total["refund"]}


def get_deposit(db, user, tenant_id):
    core.need(user, "owner", "caretaker", "tenant")
    core.get_tenant(db, user, tenant_id)
    return deposit_summary(db, tenant_id)


def reason_value(value):
    if value is not None and (not core.text_ok(value) or len(value) > 500):
        raise bad_field("reason is up to 500 characters.")
    return value


def check_deduction(item, reason):
    if item not in DEDUCT_ITEMS:
        raise bad_field("item must be rent_arrears, power_arrears or damage.")
    if not reason_value(reason) or not reason.strip():
        raise bad_field("A deduction needs a reason.")


def insert_entry(db, tenant_id, kind, amount, date, item=None, reason=None):
    if kind != "receive" and amount > deposit_summary(db, tenant_id)["balance"]:
        raise ApiError(422, "deposit_insufficient", "The deposit balance is not enough.")
    return db.execute("INSERT INTO deposit_entries(tenant_id, type, amount, date, item, reason) VALUES(?,?,?,?,?,?)",
                      (tenant_id, kind, amount, date, item, reason)).lastrowid


def add_deposit_entry(db, user, tenant_id, body):
    core.need(user, *STAFF)
    tenant = core.get_tenant(db, user, tenant_id)
    core.only_fields(body, "type", "amount", "date", "item", "reason")
    kind = body.get("type")
    if kind not in ("receive", "deduct", "refund"):
        raise bad_field("type must be receive, deduct or refund.")
    amount = core.money_field(body, "amount", least=1)
    date = core.date_field(body, "date")
    item, reason = body.get("item"), reason_value(body.get("reason"))
    if kind == "deduct":
        check_deduction(item, reason)
    else:
        item = None
    entry_id = insert_entry(db, tenant_id, kind, amount, date, item, reason)
    core.log(db, user, "deposit_entry", "tenant:%d" % tenant_id, tenant["property_id"])
    return {"id": entry_id, "type": kind, "amount": amount, "date": date, "item": item, "reason": reason,
            "balance": deposit_summary(db, tenant_id)["balance"]}


def checkout(db, user, tenant_id, body):
    core.need(user, *STAFF)
    tenant = core.get_tenant(db, user, tenant_id)
    core.only_fields(body, "deductions")
    if db.execute("SELECT 1 FROM checkouts WHERE tenant_id=?", (tenant_id,)).fetchone():
        raise ApiError(409, "already_checked_out", "This tenant is already checked out.")
    today = rm_db.today().isoformat()
    if not tenant["move_out"] and not (tenant["contract_end"] and tenant["contract_end"] < today):
        raise ApiError(409, "not_terminated", "The contract is still running: set a move-out date first.")
    deductions = body.get("deductions")
    if not isinstance(deductions, list):
        raise bad_field("deductions must be a list.")
    deducted = 0
    for d in deductions:
        if not isinstance(d, dict):
            raise bad_field("A deduction is {item, amount, reason}.")
        core.only_fields(d, "item", "amount", "reason")
        check_deduction(d.get("item"), d.get("reason"))
        amount = core.money_field(d, "amount", least=1)
        insert_entry(db, tenant_id, "deduct", amount, today, d["item"], d["reason"])
        deducted += amount
    rest = deposit_summary(db, tenant_id)["balance"]
    if rest:
        insert_entry(db, tenant_id, "refund", rest, today, reason="checkout")
    db.execute("INSERT INTO checkouts VALUES(?,?)", (tenant_id, rm_db.now()))
    core.log(db, user, "checkout", "tenant:%d" % tenant_id, tenant["property_id"])
    return {"deducted": deducted, "refunded": rest, "balance": 0}


# ---- dashboard, overview, settings

def dashboard(db, user):
    core.need(user, *STAFF)
    today = rm_db.today()
    tenants = scoped_tenants(db, user)
    expiring = []
    for t in tenants:
        if t["move_out"] or not t["contract_end"]:
            continue
        left = (rm_billing.day(t["contract_end"]) - today).days
        if 0 <= left <= 30:
            expiring.append({"tenant_id": t["id"], "name": t["name"], "unit_id": t["unit_id"],
                             "contract_end": t["contract_end"], "days_left": left})
    overdue = [{"invoice_id": i["id"], "tenant_id": i["tenant_id"], "balance": i["balance"],
                "overdue_days": i["overdue_days"]} for i in list_invoices(db, user, status="overdue")]
    return {"today": today.isoformat(), "expiring": sorted(expiring, key=lambda e: (e["days_left"], e["tenant_id"])),
            "overdue": sorted(overdue, key=lambda o: (-o["overdue_days"], o["invoice_id"]))}


def overview(db, user, month=None):
    core.need(user, *STAFF)
    month = rm_db.today().isoformat()[:7] if month is None else month_value(month)
    property_of = {t["id"]: t["property_id"] for t in scoped_tenants(db, user)}
    rows = {p["id"]: {"property_id": p["id"], "name": p["name"], "receivable": 0, "received": 0, "overdue": 0}
            for p in core.list_properties(db, user)}
    for invoice in list_invoices(db, user):
        row = rows[property_of[invoice["tenant_id"]]]
        if invoice["month"] == month:
            row["receivable"] += invoice["total"]
            row["received"] += invoice["paid"]
        if invoice["overdue_days"] > 0:
            row["overdue"] += invoice["balance"]
    out = {"month": month}
    for key in ("receivable", "received", "overdue"):
        out[key] = sum(r[key] for r in rows.values())
    out["properties"] = list(rows.values())
    return out


def get_settings(db, user):
    core.need(user, "owner")
    return {"power_max_price": core.max_price(db, user["id"])}


def put_settings(db, user, body):
    core.need(user, "owner")
    core.only_fields(body, "power_max_price")
    value = body.get("power_max_price")
    if not isinstance(value, str) or not core.PRICE_RE.fullmatch(value):
        raise bad_field("power_max_price is a decimal string with at most 4 decimals.")
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (user["id"], value))
    core.log(db, user, "settings_update", "owner:%d" % user["id"])
    return {"power_max_price": value}
