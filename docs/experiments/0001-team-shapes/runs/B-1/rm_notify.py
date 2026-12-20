"""Notifications (part 3): the rules, the channels, the tick and what each role may read.

A tick and each delivery run inside one database transaction, so a notification is made once.
"""
import datetime
import json
import os
import re
import zoneinfo

import rm_billing
import rm_core as core
import rm_db
from rm_errors import ApiError, bad_field, not_found

KINDS = ("issued", "due_soon", "due_today", "overdue", "correction")
TIMED = ("due_soon", "due_today", "overdue")  # made by the tick, and only while something is still to pay
STATUSES = ("pending", "sent", "failed", "voided", "cancelled")
DEFAULT_RULES = {"before_days": 3, "overdue_every_days": 3, "send_time": "09:00", "quiet_start": "22:00",
                 "quiet_end": "08:00", "timezone": "Asia/Taipei", "max_attempts": 3, "retry_minutes": 30}
RANGES = {"before_days": (0, 30), "overdue_every_days": (1, 30), "max_attempts": (1, 10), "retry_minutes": (1, 1440)}
TIME_RE = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
UTC = datetime.timezone.utc


def stamp(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- rules and time

def rules_of(db, owner_id):
    row = db.execute("SELECT body FROM rules WHERE owner_id=?", (owner_id,)).fetchone()
    return dict(DEFAULT_RULES, **(json.loads(row[0]) if row else {}))


def get_rules(db, user):
    core.need(user, *core.STAFF)
    return rules_of(db, user["owner_id"])


def put_rules(db, user, body):
    core.need(user, "owner")
    core.only_fields(body, *DEFAULT_RULES)
    for key, value in body.items():
        if key in RANGES:
            low, high = RANGES[key]
            if not core.is_int(value) or not low <= value <= high:
                raise bad_field("%s must be %d to %d." % (key, low, high))
        elif key == "timezone":
            if not isinstance(value, str) or value not in zoneinfo.available_timezones():
                raise bad_field("timezone must be an IANA name such as Asia/Taipei.")
        elif not isinstance(value, str) or not TIME_RE.fullmatch(value):
            raise bad_field("%s must be HH:MM." % key)
    rules = dict(rules_of(db, user["id"]), **body)
    db.execute("INSERT OR REPLACE INTO rules VALUES(?,?)", (user["id"], json.dumps(rules)))
    core.log(db, user, "rules_update", "owner:%d" % user["id"])
    return rules


def clock_time(text):
    return datetime.time(int(text[:2]), int(text[3:]))


def after_quiet(rules, moment):
    """The moment itself, or the end of the quiet time it falls in."""
    start, end = clock_time(rules["quiet_start"]), clock_time(rules["quiet_end"])
    local = moment.astimezone(zoneinfo.ZoneInfo(rules["timezone"]))
    at = local.time()
    quiet = start <= at < end if start < end else start != end and (at >= start or at < end)
    if not quiet:
        return moment
    day = local.date()
    if at >= end:  # the quiet time crosses midnight and ends tomorrow
        day += datetime.timedelta(days=1)
    return datetime.datetime.combine(day, end, local.tzinfo).astimezone(UTC)


def send_moment(rules, day):
    """send_time of that local day, moved out of the quiet time."""
    zone = zoneinfo.ZoneInfo(rules["timezone"])
    return after_quiet(rules, datetime.datetime.combine(day, clock_time(rules["send_time"]), zone).astimezone(UTC))


# ---- preferences

def disabled_kinds(db, tenant_id):
    row = db.execute("SELECT disabled FROM prefs WHERE tenant_id=?", (tenant_id,)).fetchone()
    return json.loads(row[0]) if row else []


def get_prefs(db, user):
    core.need(user, "tenant")
    return {"disabled": disabled_kinds(db, core.own_tenant(db, user)["id"])}


def put_prefs(db, user, body):
    core.need(user, "tenant")
    core.only_fields(body, "disabled")
    wanted = body.get("disabled")
    if not isinstance(wanted, list) or not all(isinstance(k, str) and k in KINDS for k in wanted):
        raise bad_field("disabled is a list of notification kinds.")
    if "overdue" in wanted:
        raise ApiError(400, "cannot_disable", "Overdue notices cannot be turned off.")
    tenant = core.own_tenant(db, user)
    kinds = [k for k in KINDS if k in wanted]
    db.execute("INSERT OR REPLACE INTO prefs VALUES(?,?)", (tenant["id"], json.dumps(kinds)))
    core.log(db, user, "prefs_update", "tenant:%d" % tenant["id"],
             min(core.property_ids(db, user), default=None))
    return {"disabled": kinds}


# ---- channels
# Every notification is handed to every channel of CHANNELS. A channel is a function
# (db, context, notification_id); email or LINE would be one more function here.

def inapp_channel(db, context, notification_id):
    db.execute("INSERT INTO inbox(notification_id) VALUES(?)", (notification_id,))


def outbox_channel(db, context, notification_id):
    now = rm_db.moment()
    due = after_quiet(context["rules"], now)
    row_id = db.execute("INSERT INTO outbox(notification_id, status, attempts, next_attempt_at) VALUES(?,'pending',0,?)",
                        (notification_id, stamp(due))).lastrowid
    if due <= now:
        deliver(db, context, row_id)


CHANNELS = {"inapp": inapp_channel, "outbox": outbox_channel}


def record(db, context, action, notification_id):
    rm_db.audit(db, context["actor"], action, "notification:%d" % notification_id, context["owner_id"],
                context["property_id"])


def count(context, key):
    if context.get("counts") is not None:
        context["counts"][key] += 1


def database_folder(db):
    return os.path.dirname(db.execute("PRAGMA database_list").fetchone()[2])


def deliver(db, context, row_id):
    """One try to append an outbox row to outbox.jsonl."""
    row = db.execute("SELECT o.attempts, n.* FROM outbox o JOIN notifications n ON n.id=o.notification_id "
                     "WHERE o.id=?", (row_id,)).fetchone()
    if row["attempts"]:
        count(context, "retried")
    folder = database_folder(db)
    error = None
    if os.path.exists(os.path.join(folder, "outbox.fail")):
        error = "The delivery channel is failing (outbox.fail)."
    else:
        line = json.dumps({"outbox_id": row_id, "notification_id": row["id"], "tenant_id": row["tenant_id"],
                           "kind": row["kind"], "created_at": row["created_at"],
                           "content": json.loads(row["content"])})
        try:
            with open(os.path.join(folder, "outbox.jsonl"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError as problem:
            error = "Could not write outbox.jsonl: %s" % (problem.strerror or "error")
    if error is None:
        db.execute("UPDATE outbox SET status='sent', next_attempt_at=NULL, last_error=NULL WHERE id=?", (row_id,))
        count(context, "sent")
        record(db, context, "notify_sent", row["id"])
        return
    rules = context["rules"]
    attempts = row["attempts"] + 1
    final = attempts >= rules["max_attempts"]
    again = None if final else stamp(after_quiet(
        rules, rm_db.moment() + datetime.timedelta(minutes=rules["retry_minutes"])))
    db.execute("UPDATE outbox SET status=?, attempts=?, next_attempt_at=?, last_error=? WHERE id=?",
               ("failed" if final else "pending", attempts, again, error, row_id))
    if final:
        count(context, "failed")
    record(db, context, "notify_failed", row["id"])


# ---- making notifications

def context_for(db, actor, tenant_id, counts=None):
    row = db.execute("SELECT p.id AS property_id, p.owner_id FROM tenants t JOIN units u ON u.id=t.unit_id "
                     "JOIN properties p ON p.id=u.property_id WHERE t.id=?", (tenant_id,)).fetchone()
    return {"actor": actor, "owner_id": row["owner_id"], "property_id": row["property_id"],
            "rules": rules_of(db, row["owner_id"]), "counts": counts}


def make(db, context, invoice, kind, occurrence=0, old_total=None):
    """invoice: the invoice as the API shows it. Makes nothing if the kind is off or it was made before."""
    if kind in disabled_kinds(db, invoice["tenant_id"]):
        return
    if db.execute("SELECT 1 FROM notifications WHERE invoice_id=? AND kind=? AND occurrence=? AND revision=?",
                  (invoice["id"], kind, occurrence, invoice["revision"])).fetchone():
        return
    content = {"kind": kind, "invoice_id": invoice["id"]}
    content.update({k: invoice[k] for k in ("month", "due_date", "total", "balance", "lines")})
    if kind == "correction":
        content["old_total"] = old_total
    new_id = db.execute("INSERT INTO notifications(tenant_id, invoice_id, kind, occurrence, revision, created_at, "
                        "content) VALUES(?,?,?,?,?,?,?)",
                        (invoice["tenant_id"], invoice["id"], kind, occurrence, invoice["revision"],
                         stamp(rm_db.moment()), json.dumps(content))).lastrowid
    count(context, "created")
    record(db, context, "notify_create", new_id)
    for channel in CHANNELS.values():
        channel(db, context, new_id)


def issued(db, user, invoice):
    make(db, context_for(db, user["name"], invoice["tenant_id"]), invoice, "issued")


def corrected(db, user, invoice, old_total):
    """After a regenerate: what was said about older revisions is void, and a correction is made."""
    context = context_for(db, user["name"], invoice["tenant_id"])
    old = db.execute("SELECT id FROM notifications WHERE invoice_id=? AND revision<? AND voided=0",
                     (invoice["id"], invoice["revision"])).fetchall()
    for row in old:
        db.execute("UPDATE notifications SET voided=1 WHERE id=?", (row["id"],))
        db.execute("UPDATE outbox SET status='voided', next_attempt_at=NULL, uncounted=1 "
                   "WHERE notification_id=? AND status='pending'", (row["id"],))
        record(db, context, "notify_void", row["id"])
    make(db, context, invoice, "correction", old_total=old_total)


def due_occurrences(rules, invoice, now, made_overdue):
    """(kind, occurrence) of the timed notifications whose time has come."""
    due = rm_billing.day(invoice["due_date"])
    out = []
    for kind, days_before in (("due_soon", rules["before_days"]), ("due_today", 0)):
        if send_moment(rules, due - datetime.timedelta(days=days_before)) <= now:
            out.append((kind, 0))
    every = rules["overdue_every_days"]
    today = now.astimezone(zoneinfo.ZoneInfo(rules["timezone"])).date()
    k = (today - due).days // every
    while k >= 1 and send_moment(rules, due + datetime.timedelta(days=k * every)) > now:
        k -= 1
    if k >= 1 and k > made_overdue:  # only the latest one; older ones are skipped for good
        out.append(("overdue", k))
    return out


def run_tick(db, actor, property_ids=None):
    """One round over the invoices of those properties (None: all)."""
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")  # another tick (server or command line) waits here
    counts = dict.fromkeys(("created", "sent", "retried", "failed", "voided", "cancelled"), 0)
    now = rm_db.moment()
    invoices = db.execute(
        "SELECT i.*, u.property_id, COALESCE((SELECT SUM(amount) FROM payments WHERE invoice_id=i.id), 0) AS paid "
        "FROM invoices i JOIN tenants t ON t.id=i.tenant_id JOIN units u ON u.id=t.unit_id ORDER BY i.id").fetchall()
    invoices = [i for i in invoices if property_ids is None or i["property_id"] in property_ids]
    contexts = {}
    for row in invoices:
        context = contexts[row["id"]] = context_for(db, actor, row["tenant_id"], counts)
        for item in db.execute("SELECT o.id, o.notification_id, o.status, o.uncounted, n.kind FROM outbox o "
                               "JOIN notifications n ON n.id=o.notification_id WHERE n.invoice_id=?",
                               (row["id"],)).fetchall():
            if item["uncounted"]:
                counts["voided"] += 1
                db.execute("UPDATE outbox SET uncounted=0 WHERE id=?", (item["id"],))
            elif item["status"] == "pending" and item["kind"] in TIMED and row["total"] <= row["paid"]:
                db.execute("UPDATE outbox SET status='cancelled', next_attempt_at=NULL WHERE id=?", (item["id"],))
                counts["cancelled"] += 1
                record(db, context, "notify_void", item["notification_id"])
    for row in invoices:
        context = contexts[row["id"]]
        rules = context["rules"]
        if row["total"] <= row["paid"] or after_quiet(rules, now) > now:
            continue
        invoice = dict(row, balance=row["total"] - row["paid"], lines=json.loads(row["lines"]))
        made = db.execute("SELECT COALESCE(MAX(occurrence), 0) FROM notifications WHERE invoice_id=? AND kind='overdue' "
                          "AND revision=?", (row["id"], row["revision"])).fetchone()[0]
        for kind, occurrence in due_occurrences(rules, invoice, now, made):
            make(db, context, invoice, kind, occurrence)
    pending = db.execute("SELECT o.id, o.next_attempt_at, n.invoice_id FROM outbox o "
                         "JOIN notifications n ON n.id=o.notification_id WHERE o.status='pending' ORDER BY o.id").fetchall()
    for item in pending:
        context = contexts.get(item["invoice_id"])
        if context and after_quiet(context["rules"], now) <= now and item["next_attempt_at"] <= stamp(now):
            deliver(db, context, item["id"])
    return counts


def tick(db, user, body):
    core.need(user, *core.STAFF)
    core.only_fields(body)
    counts = run_tick(db, user["name"], core.property_ids(db, user))
    core.log(db, user, "tick", "owner:%d" % user["owner_id"])
    return counts


def tick_all(db):
    """The command line form: every owner."""
    counts = run_tick(db, "system")
    for row in db.execute("SELECT id FROM accounts WHERE role='owner'").fetchall():
        rm_db.audit(db, "system", "tick", "owner:%d" % row["id"], row["id"])
    return counts


# ---- reading

def notification_json(row):
    return {"id": row["id"], "kind": row["kind"], "invoice_id": row["invoice_id"], "created_at": row["created_at"],
            "voided": bool(row["voided"]), "content": json.loads(row["content"])}


def my_notifications(db, user):
    core.need(user, "tenant")
    rows = db.execute("SELECT n.* FROM notifications n JOIN inbox b ON b.notification_id=n.id WHERE n.tenant_id=? "
                      "ORDER BY n.created_at DESC, n.id DESC", (core.own_tenant(db, user)["id"],))
    return [notification_json(r) for r in rows]


def list_outbox(db, user, tenant_id=None, status=None):
    core.need(user, *core.STAFF)
    if status is not None and status not in STATUSES:
        raise bad_field("status is one of %s." % ", ".join(STATUSES))
    ids = core.property_ids(db, user)
    visible = {r["id"] for r in db.execute("SELECT t.id, u.property_id FROM tenants t JOIN units u ON u.id=t.unit_id")
               if r["property_id"] in ids}
    if tenant_id is not None:
        if tenant_id not in visible:
            raise not_found()
        visible = {tenant_id}
    rows = db.execute("SELECT o.id AS outbox_id, o.status, o.attempts, o.next_attempt_at, o.last_error, n.* FROM outbox o "
                      "JOIN notifications n ON n.id=o.notification_id ORDER BY o.id DESC")
    return [{"id": r["outbox_id"], "notification_id": r["id"], "tenant_id": r["tenant_id"], "kind": r["kind"],
             "invoice_id": r["invoice_id"], "status": r["status"], "attempts": r["attempts"],
             "next_attempt_at": r["next_attempt_at"], "last_error": r["last_error"],
             "notification": notification_json(r)}
            for r in rows if r["tenant_id"] in visible and (status is None or r["status"] == status)]
