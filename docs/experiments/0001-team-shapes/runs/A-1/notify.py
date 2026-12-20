"""Part 3 of roommeter: notifications of invoices.

A notification belongs to one invoice and has a kind (issued, due_soon, due_today, overdue, correction), an occurrence
(overdue: k = 1, 2, ...; correction: the new revision; else 0) and the invoice revision it was made for. The database keeps
(invoice, kind, occurrence, revision) unique, so a notification is made once however often the tick runs, also across restarts.

Every notification is handed to every channel of CHANNELS. Two are built: inapp (the tenant reads the notification row) and
outbox (a delivery row, appended to outbox.jsonl in the folder of the database; fails while outbox.fail exists there).
"""
import json
import os
import re
from datetime import date, datetime, time as dtime, timedelta, timezone

from core import O, T, STAFF, ApiError, bad, check_fields, is_int, route
import money

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python without zoneinfo
    ZoneInfo = None

KINDS = ("issued", "due_soon", "due_today", "overdue", "correction")
SCHEDULED = ("due_soon", "due_today", "overdue")
DEFAULT_RULES = {"before_days": 3, "overdue_every_days": 3, "send_time": "09:00", "quiet_start": "22:00", "quiet_end": "08:00",
                 "timezone": "Asia/Taipei", "max_attempts": 3, "retry_minutes": 30}
HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS notification_rules(owner_id INTEGER PRIMARY KEY, rules TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notification_prefs(tenant_id INTEGER PRIMARY KEY, disabled TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL, tenant_id INTEGER NOT NULL,
    property_id INTEGER NOT NULL, owner_id INTEGER NOT NULL, kind TEXT NOT NULL, occurrence INTEGER NOT NULL, revision INTEGER NOT NULL,
    created_at TEXT NOT NULL, voided INTEGER NOT NULL DEFAULT 0, content TEXT NOT NULL,
    UNIQUE(invoice_id, kind, occurrence, revision));
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY, notification_id INTEGER NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL, last_error TEXT, sent_at TEXT, counted INTEGER NOT NULL DEFAULT 0);
"""


def ensure_schema(app):
    if not getattr(app, "_notify_schema", False):
        app.db.conn.executescript(SCHEMA)
        app.db.commit()
        app._notify_schema = True


# ---------------------------------------------------------------- rules and time

def rules_of(app, owner_id):
    ensure_schema(app)
    r = app.db.one("SELECT rules FROM notification_rules WHERE owner_id=?", owner_id)
    out = dict(DEFAULT_RULES)
    if r:
        out.update(json.loads(r["rules"]))
    return out


def tz_of(rules):
    if ZoneInfo is not None:
        try:
            return ZoneInfo(rules["timezone"])
        except Exception:
            pass
    return timezone(timedelta(hours=8)) if rules["timezone"] == "Asia/Taipei" else timezone.utc


def valid_tz(name):
    if not isinstance(name, str) or not name or len(name) > 64 or ".." in name or name.startswith("/"):
        return False
    if ZoneInfo is None:
        return name in ("UTC", "Asia/Taipei")
    try:
        ZoneInfo(name)
        return True
    except Exception:
        return False


def minutes(hhmm):
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def after_quiet(local, rules):
    """A local datetime moved to the end of the quiet time when it falls in it."""
    qs, qe = minutes(rules["quiet_start"]), minutes(rules["quiet_end"])
    if qs == qe:
        return local
    m = local.hour * 60 + local.minute
    end_today = local.replace(hour=qe // 60, minute=qe % 60, second=0, microsecond=0)
    if qs < qe:
        return end_today if qs <= m < qe else local
    if m >= qs:
        return end_today + timedelta(days=1)
    if m < qe:
        return end_today
    return local


def scheduled_at(day, rules):
    """The UTC timestamp of send_time on that local day, moved out of the quiet time."""
    tz = tz_of(rules)
    st = minutes(rules["send_time"])
    local = datetime.combine(day, dtime(st // 60, st % 60), tzinfo=tz)
    return after_quiet(local, rules).timestamp()


def release_time(ts, rules):
    """ts (UTC timestamp) moved to the end of the quiet time when it falls in it."""
    local = datetime.fromtimestamp(ts, tz_of(rules))
    return after_quiet(local, rules).timestamp()


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- channels

class InApp:
    """The tenant reads the notification row itself: nothing more to do."""
    name = "inapp"

    def handle(self, app, note, rules, now):
        return None


class Outbox:
    name = "outbox"

    def handle(self, app, note, rules, now):
        oid = app.db.run("INSERT INTO outbox(notification_id, status, attempts, next_attempt_at) VALUES(?,?,?,?)",
                         note["id"], "pending", 0, release_time(now, rules))
        row = app.db.one("SELECT * FROM outbox WHERE id=?", oid)
        if row["next_attempt_at"] <= now:
            return attempt(app, row, note, rules, now)
        return None


CHANNELS = [InApp(), Outbox()]


def folder(app):
    return os.path.dirname(os.path.abspath(app.db_path))


def attempt(app, row, note, rules, now):
    """One delivery try of an outbox row: 'sent', 'retry' or 'failed'."""
    attempts = row["attempts"] + 1
    target = (note["owner_id"], note["property_id"])
    if os.path.exists(os.path.join(folder(app), "outbox.fail")):
        error = "the delivery channel failed (outbox.fail is present)"
        if attempts >= rules["max_attempts"]:
            app.db.run("UPDATE outbox SET status='failed', attempts=?, last_error=? WHERE id=?", attempts, error, row["id"])
            result = "failed"
        else:
            app.db.run("UPDATE outbox SET attempts=?, last_error=?, next_attempt_at=? WHERE id=?",
                       attempts, error, now + rules["retry_minutes"] * 60, row["id"])
            result = "retry"
        app.audit("system", "notify_failed", "outbox:%d" % row["id"], *target)
        return result
    line = {"outbox_id": row["id"], "notification_id": note["id"], "tenant_id": note["tenant_id"], "invoice_id": note["invoice_id"],
            "kind": note["kind"], "sent_at": iso(now), "content": json.loads(note["content"])}
    with open(os.path.join(folder(app), "outbox.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    app.db.run("UPDATE outbox SET status='sent', attempts=?, sent_at=?, last_error=NULL WHERE id=?", attempts, iso(now), row["id"])
    app.audit("system", "notify_sent", "outbox:%d" % row["id"], *target)
    return "sent"


# ---------------------------------------------------------------- making notifications

def disabled_kinds(app, tenant_id):
    r = app.db.one("SELECT disabled FROM notification_prefs WHERE tenant_id=?", tenant_id)
    return set(json.loads(r["disabled"])) if r else set()


def make(app, inv, kind, occurrence, now, stats=None, old_total=None):
    """Make one notification (once: the unique key), hand it to the channels. Returns the row or None."""
    ensure_schema(app)
    t = app.tenant_row(inv["tenant_id"])
    if kind in disabled_kinds(app, t["id"]):
        return None
    if app.db.one("SELECT id FROM notifications WHERE invoice_id=? AND kind=? AND occurrence=? AND revision=?",
                  inv["id"], kind, occurrence, inv["revision"]):
        return None
    out = money.invoice_out(app, inv, t)
    content = {"kind": kind, "invoice_id": inv["id"], "month": inv["month"], "due_date": inv["due_date"], "total": out["total"],
               "balance": out["balance"], "lines": out["lines"]}
    if kind == "overdue":
        content["occurrence"] = occurrence
    if kind == "correction":
        content["old_total"] = old_total
    owner_id = app.owner_of_property(t["property_id"])
    nid = app.db.run("INSERT INTO notifications(invoice_id, tenant_id, property_id, owner_id, kind, occurrence, revision, created_at, content) "
                     "VALUES(?,?,?,?,?,?,?,?,?)", inv["id"], t["id"], t["property_id"], owner_id, kind, occurrence, inv["revision"],
                     iso(now), json.dumps(content, ensure_ascii=False))
    app.audit("system", "notify_create", "notification:%d" % nid, owner_id, t["property_id"])
    note = app.db.one("SELECT * FROM notifications WHERE id=?", nid)
    rules = rules_of(app, owner_id)
    for ch in CHANNELS:
        result = ch.handle(app, note, rules, now)
        if stats is not None and result in ("sent", "failed"):
            stats[result] += 1
    if stats is not None:
        stats["created"] += 1
    return note


def on_invoice_created(app, actor, inv):
    make(app, inv, "issued", 0, app.clock.now())


def on_invoice_regenerated(app, actor, old, new):
    ensure_schema(app)
    pending = app.db.all("SELECT o.id AS oid, n.id AS nid, n.owner_id, n.property_id FROM outbox o JOIN notifications n ON n.id=o.notification_id "
                         "WHERE n.invoice_id=? AND n.revision<? AND o.status='pending'", new["id"], new["revision"])
    for p in pending:
        app.db.run("UPDATE outbox SET status='voided' WHERE id=?", p["oid"])
        app.db.run("UPDATE notifications SET voided=1 WHERE id=?", p["nid"])
        app.audit("system", "notify_void", "notification:%d" % p["nid"], p["owner_id"], p["property_id"])
    make(app, new, "correction", new["revision"], app.clock.now(), old_total=old["total"])


money.ON_INVOICE_CREATED.append(on_invoice_created)
money.ON_INVOICE_REGENERATED.append(on_invoice_regenerated)


# ---------------------------------------------------------------- the tick

def tick(app, property_ids=None):
    """One round at the clock's time over the invoices of these properties (None: all)."""
    ensure_schema(app)
    now = app.clock.now()
    stats = {"created": 0, "sent": 0, "retried": 0, "failed": 0, "voided": 0, "cancelled": 0}

    def in_scope(pid):
        return property_ids is None or pid in property_ids

    invoices = [i for i in app.db.all("SELECT i.*, u.property_id FROM invoices i JOIN tenants t ON t.id=i.tenant_id "
                                      "JOIN units u ON u.id=t.unit_id ORDER BY i.id") if in_scope(i["property_id"])]
    for inv in invoices:
        out = money.invoice_out(app, inv)
        if out["balance"] <= 0:
            rows = app.db.all("SELECT o.id FROM outbox o JOIN notifications n ON n.id=o.notification_id WHERE n.invoice_id=? "
                              "AND n.kind IN ('due_soon','due_today','overdue') AND o.status='pending'", inv["id"])
            for r in rows:
                app.db.run("UPDATE outbox SET status='cancelled' WHERE id=?", r["id"])
                stats["cancelled"] += 1
            continue
        rules = rules_of(app, app.owner_of_property(inv["property_id"]))
        due = date.fromisoformat(inv["due_date"])
        if scheduled_at(due - timedelta(days=rules["before_days"]), rules) <= now:
            make(app, inv, "due_soon", 0, now, stats)
        if scheduled_at(due, rules) <= now:
            make(app, inv, "due_today", 0, now, stats)
        every = rules["overdue_every_days"]
        k = 0
        while scheduled_at(due + timedelta(days=(k + 1) * every), rules) <= now:
            k += 1
        if k > 0:
            make(app, inv, "overdue", k, now, stats)
    # the outbox: pending rows that are due
    rows = app.db.all("SELECT o.*, n.property_id, n.owner_id FROM outbox o JOIN notifications n ON n.id=o.notification_id "
                      "WHERE o.status='pending' AND o.next_attempt_at<=? ORDER BY o.id", now)
    for row in rows:
        if not in_scope(row["property_id"]):
            continue
        rules = rules_of(app, row["owner_id"])
        if release_time(now, rules) > now:          # quiet time now: wait for its end
            app.db.run("UPDATE outbox SET next_attempt_at=? WHERE id=?", release_time(now, rules), row["id"])
            continue
        note = app.db.one("SELECT * FROM notifications WHERE id=?", row["notification_id"])
        if row["attempts"] > 0:
            stats["retried"] += 1
        result = attempt(app, row, note, rules, now)
        if result == "sent":
            stats["sent"] += 1
        elif result == "failed":
            stats["failed"] += 1
    # voided rows (by a regenerate) not yet counted by a tick
    for row in app.db.all("SELECT o.id, n.property_id FROM outbox o JOIN notifications n ON n.id=o.notification_id "
                          "WHERE o.status='voided' AND o.counted=0"):
        if in_scope(row["property_id"]):
            app.db.run("UPDATE outbox SET counted=1 WHERE id=?", row["id"])
            stats["voided"] += 1
    return stats


# ---------------------------------------------------------------- API

def note_out(n):
    return {"id": n["id"], "kind": n["kind"], "invoice_id": n["invoice_id"], "created_at": n["created_at"], "voided": bool(n["voided"]),
            "content": json.loads(n["content"])}


def outbox_out(r):
    return {"id": r["id"], "notification_id": r["notification_id"], "tenant_id": r["tenant_id"], "invoice_id": r["invoice_id"],
            "kind": r["kind"], "status": r["status"], "attempts": r["attempts"], "next_attempt_at": iso(r["next_attempt_at"]),
            "last_error": r["last_error"], "sent_at": r["sent_at"],
            "notification": {"id": r["notification_id"], "kind": r["kind"], "invoice_id": r["invoice_id"], "created_at": r["created_at"],
                             "voided": bool(r["voided"]), "content": json.loads(r["content"])}}


def outbox_rows(app, actor, tenant_id=None, status=None):
    ensure_schema(app)
    ids = app.scope_property_ids(actor)
    rows = app.db.all("SELECT o.*, n.tenant_id, n.invoice_id, n.kind, n.created_at, n.voided, n.content, n.property_id "
                      "FROM outbox o JOIN notifications n ON n.id=o.notification_id ORDER BY o.id DESC")
    rows = [r for r in rows if r["property_id"] in ids]
    if tenant_id is not None:
        rows = [r for r in rows if r["tenant_id"] == tenant_id]
    if status:
        rows = [r for r in rows if r["status"] == status]
    return rows


@route("GET", "/api/notification-rules", STAFF)
def api_rules_get(app, ctx):
    return 200, rules_of(app, ctx.actor["owner_id"])


@route("PUT", "/api/notification-rules", (O,))
def api_rules_put(app, ctx):
    b = ctx.body
    check_fields(b, set(DEFAULT_RULES))
    r = rules_of(app, ctx.actor["id"])
    for key, lo, hi in (("before_days", 0, 30), ("overdue_every_days", 1, 30), ("max_attempts", 1, 10), ("retry_minutes", 1, 1440)):
        if key in b:
            if not is_int(b[key]) or not lo <= b[key] <= hi:
                raise bad("%s is a whole number from %d to %d" % (key, lo, hi))
            r[key] = b[key]
    for key in ("send_time", "quiet_start", "quiet_end"):
        if key in b:
            if not isinstance(b[key], str) or not HHMM_RE.match(b[key]):
                raise bad("%s is HH:MM" % key)
            r[key] = b[key]
    if "timezone" in b:
        if not valid_tz(b["timezone"]):
            raise bad("timezone is an IANA time zone name such as Asia/Taipei")
        r["timezone"] = b["timezone"]
    app.db.run("INSERT INTO notification_rules(owner_id, rules) VALUES(?,?) ON CONFLICT(owner_id) DO UPDATE SET rules=excluded.rules",
               ctx.actor["id"], json.dumps(r))
    app.audit(ctx.actor["name"], "rules_update", "notification-rules:%d" % ctx.actor["id"], ctx.actor["id"])
    return 200, r


@route("GET", "/api/me/notification-prefs", (T,))
def api_prefs_get(app, ctx):
    ensure_schema(app)
    return 200, {"disabled": sorted(disabled_kinds(app, ctx.actor["tenant_id"])), "kinds": list(KINDS), "always_on": ["overdue"]}


@route("PUT", "/api/me/notification-prefs", (T,))
def api_prefs_put(app, ctx):
    ensure_schema(app)
    b = ctx.body
    check_fields(b, {"disabled"})
    kinds = b.get("disabled")
    if not isinstance(kinds, list) or not all(isinstance(k, str) for k in kinds):
        raise bad("disabled is a list of kinds")
    for k in kinds:
        if k not in KINDS:
            raise bad("unknown kind: %s" % k[:40])
    if "overdue" in kinds:
        raise ApiError(400, "cannot_disable", "overdue notices cannot be turned off")
    kinds = sorted(set(kinds))
    app.db.run("INSERT INTO notification_prefs(tenant_id, disabled) VALUES(?,?) ON CONFLICT(tenant_id) DO UPDATE SET disabled=excluded.disabled",
               ctx.actor["tenant_id"], json.dumps(kinds))
    app.audit(ctx.actor["name"], "prefs_update", "tenant:%d" % ctx.actor["tenant_id"], ctx.actor["owner_id"], ctx.actor["property_id"])
    return 200, {"disabled": kinds, "kinds": list(KINDS), "always_on": ["overdue"]}


@route("GET", "/api/me/notifications", (T,))
def api_my_notifications(app, ctx):
    ensure_schema(app)
    rows = app.db.all("SELECT * FROM notifications WHERE tenant_id=? ORDER BY created_at DESC, id DESC", ctx.actor["tenant_id"])
    return 200, [note_out(n) for n in rows]


@route("GET", "/api/notifications", STAFF)
def api_notifications(app, ctx):
    tid = None
    if ctx.query.get("tenant_id"):
        if not ctx.query["tenant_id"].isdigit():
            raise bad("tenant_id must be a whole number")
        tid = int(ctx.query["tenant_id"])
        app.tenant_for(ctx.actor, tid)
    status = ctx.query.get("status") or None
    if status and status not in ("pending", "sent", "failed", "voided", "cancelled"):
        raise bad("status is pending, sent, failed, voided or cancelled")
    return 200, [outbox_out(r) for r in outbox_rows(app, ctx.actor, tid, status)]


@route("POST", "/api/notifications/tick", STAFF)
def api_tick(app, ctx):
    stats = tick(app, app.scope_property_ids(ctx.actor))
    app.audit(ctx.actor["name"], "tick", "notifications", ctx.actor["owner_id"])
    return 200, stats


def cli_tick(app):
    stats = tick(app)
    app.audit("cli", "tick", "notifications")
    app.db.commit()
    return stats

