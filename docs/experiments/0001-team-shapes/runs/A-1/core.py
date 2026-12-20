"""The core of roommeter: database, accounts, sessions, scope, the part 1 API routes and the HTTP handler.
money.py adds the routes of part 2 into the same ROUTES table."""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import traceback
from datetime import date, datetime, timezone
from fractions import Fraction
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import billing  # noqa: E402
from errors import ApiError  # noqa: E402
import pages  # noqa: E402

SERVICES = ("power", "water")
MAX_BODY = 6 * 1024 * 1024
PBKDF2_ITER = 100000
NAME_MAX = 64
EXAMPLE_NOTE = "Example only: these numbers are made up and are not an official current price."

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, role TEXT NOT NULL,
    pw TEXT NOT NULL, owner_id INTEGER, created TEXT);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, account_id INTEGER NOT NULL, csrf TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS caretaker_props(caretaker_id INTEGER NOT NULL, property_id INTEGER NOT NULL,
    PRIMARY KEY(caretaker_id, property_id));
CREATE TABLE IF NOT EXISTS properties(id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL, name TEXT NOT NULL,
    rate_kind TEXT NOT NULL DEFAULT 'flat');
CREATE TABLE IF NOT EXISTS units(id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meters(id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL, unit_id INTEGER, name TEXT NOT NULL,
    service TEXT NOT NULL, kind TEXT NOT NULL, digits INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tenants(id INTEGER PRIMARY KEY, unit_id INTEGER NOT NULL, name TEXT NOT NULL, move_in TEXT NOT NULL,
    move_out TEXT, account_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rates(id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL, name TEXT NOT NULL, service TEXT NOT NULL,
    kind TEXT NOT NULL, summer_start TEXT NOT NULL, summer_end TEXT NOT NULL, tier_days INTEGER NOT NULL, data TEXT NOT NULL,
    example INTEGER NOT NULL DEFAULT 0, note TEXT);
CREATE TABLE IF NOT EXISTS periods(id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL, service TEXT NOT NULL, start TEXT NOT NULL,
    end TEXT NOT NULL, rate_id INTEGER NOT NULL, status TEXT NOT NULL, revision INTEGER NOT NULL, readings TEXT NOT NULL, created TEXT);
CREATE TABLE IF NOT EXISTS revisions(id INTEGER PRIMARY KEY, period_id INTEGER NOT NULL, revision INTEGER NOT NULL, reason TEXT NOT NULL,
    total INTEGER NOT NULL, time TEXT NOT NULL, actor TEXT NOT NULL, rate_id INTEGER NOT NULL, readings TEXT NOT NULL, bill TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fees(id INTEGER PRIMARY KEY, property_id INTEGER NOT NULL, name TEXT NOT NULL, amount INTEGER NOT NULL,
    mode TEXT NOT NULL, from_month TEXT NOT NULL, to_month TEXT);
CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, month TEXT NOT NULL, revision INTEGER NOT NULL,
    lines TEXT NOT NULL, total INTEGER NOT NULL, due_date TEXT NOT NULL, created TEXT, UNIQUE(tenant_id, month));
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL, amount INTEGER NOT NULL, date TEXT NOT NULL,
    created TEXT, actor TEXT);
CREATE TABLE IF NOT EXISTS deposit_entries(id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL, type TEXT NOT NULL, amount INTEGER NOT NULL,
    date TEXT NOT NULL, item TEXT, reason TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS settings(owner_id INTEGER PRIMARY KEY, power_max_price TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, time TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    target TEXT NOT NULL, owner_id INTEGER, property_id INTEGER);
"""


TENANT_COLUMNS = [("contact", "TEXT"), ("contract_end", "TEXT"), ("monthly_rent", "INTEGER NOT NULL DEFAULT 0"),
                  ("due_day", "INTEGER NOT NULL DEFAULT 1"), ("deposit", "INTEGER NOT NULL DEFAULT 0"), ("checked_out", "TEXT")]
LAW_NOTE = "請以最新法規為準"


# ---------------------------------------------------------------- basics

def bad(message, code="bad_request"):
    return ApiError(400, code, message)


def not_found():
    return ApiError(404, "not_found", "not found")


def forbidden():
    return ApiError(403, "forbidden", "this account may not do that")


class Clock:
    """The program's clock: real time, or the moment written in --clock-file (re-read on every use)."""

    def __init__(self, path=None):
        self.path = path

    def now(self):
        if self.path:
            try:
                with open(self.path, encoding="utf-8") as f:
                    s = f.read().strip()
                if s:
                    if s.endswith("Z"):
                        s = s[:-1] + "+00:00"
                    d = datetime.fromisoformat(s)
                    if d.tzinfo is None:
                        d = d.replace(tzinfo=timezone.utc)
                    return d.timestamp()
            except (OSError, ValueError):
                pass
        return time.time()

    def today(self):
        """The business day: the UTC date of the clock."""
        return datetime.fromtimestamp(self.now(), timezone.utc).date()

    def iso(self):
        return datetime.fromtimestamp(self.now(), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hash_password(pw):
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt, PBKDF2_ITER)
    return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_ITER, salt.hex(), digest.hex())


def check_password(pw, stored):
    try:
        _, iters, salt, digest = stored.split("$")
        got = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), int(iters))
        return hmac.compare_digest(got.hex(), digest)
    except (ValueError, AttributeError):
        return False


DUMMY_HASH = hash_password("dummy-password-for-timing")


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class DB:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        have = {r[1] for r in self.conn.execute("PRAGMA table_info(tenants)").fetchall()}
        for col, decl in TENANT_COLUMNS:
            if col not in have:    # a database made by part 1
                self.conn.execute("ALTER TABLE tenants ADD COLUMN %s %s" % (col, decl))
        self.conn.commit()

    def all(self, sql, *args):
        return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def one(self, sql, *args):
        r = self.conn.execute(sql, args).fetchone()
        return dict(r) if r else None

    def run(self, sql, *args):
        return self.conn.execute(sql, args).lastrowid

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()


# ---------------------------------------------------------------- validation helpers

def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def check_fields(body, allowed):
    for k in body:
        if k not in allowed:
            raise ApiError(400, "unknown_field", "unknown field: %s" % k, field=k)


def need_name(v, what="name"):
    if not isinstance(v, str) or not 1 <= len(v) <= NAME_MAX:
        raise bad("%s must be 1 to %d characters" % (what, NAME_MAX))
    return v


def need_password(v):
    if not isinstance(v, str) or len(v) < 8:
        raise bad("the password must be at least 8 characters", "weak_password")
    return v


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def need_date(v, what):
    if not isinstance(v, str) or not DATE_RE.match(v):
        raise bad("%s must be a date YYYY-MM-DD" % what)
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise bad("%s is not a real date" % what)


def need_id(v, what):
    if not is_int(v):
        raise bad("%s must be a whole number" % what)
    return v


def need_digits(v):
    if v is None:
        return 4
    if not is_int(v) or not 1 <= v <= 8:
        raise bad("digits must be a whole number from 1 to 8")
    return v


def need_service(v):
    if v is None:
        return "power"
    if v not in SERVICES:
        raise bad("service must be one of %s" % ", ".join(SERVICES))
    return v


PRICE_RE = re.compile(r"^\d+(\.\d{1,4})?$")
MMDD_RE = re.compile(r"^\d{2}-\d{2}$")


def rate_error(msg):
    return ApiError(400, "bad_rate", msg)


def valid_mmdd(v):
    if not isinstance(v, str) or not MMDD_RE.match(v):
        return False
    try:
        date(2000, int(v[:2]), int(v[3:]))
        return True
    except ValueError:
        return False


def check_price(v):
    if not isinstance(v, str) or not PRICE_RE.match(v):
        raise rate_error("a price must be a decimal string, 0 or more, with at most 4 decimals")
    return v


def check_tiers(tiers):
    if not isinstance(tiers, list) or not tiers:
        raise rate_error("a tiered list needs at least one tier")
    out, prev = [], 0
    for i, t in enumerate(tiers):
        if not isinstance(t, dict) or set(t) != {"upto", "price"}:
            raise rate_error("a tier is {upto, price}")
        last = i == len(tiers) - 1
        if last:
            if t["upto"] is not None:
                raise rate_error("the last tier must have upto null")
        else:
            if not is_int(t["upto"]) or t["upto"] <= prev:
                raise rate_error("upto values must be whole numbers above 0 and strictly rising")
            prev = t["upto"]
        out.append({"upto": t["upto"], "price": check_price(t["price"])})
    return out


def validate_rate(body):
    if not isinstance(body, dict):
        raise rate_error("a rate is an object")
    kind = body.get("kind")
    if kind not in ("flat", "tiered"):
        raise rate_error("kind must be flat or tiered")
    allowed = {"name", "service", "kind", "summer_start", "summer_end", "tier_days", kind}
    for k in body:
        if k not in allowed:
            raise rate_error("unknown field: %s" % k)
    name = body.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= NAME_MAX:
        raise rate_error("name must be 1 to 64 characters")
    service = body.get("service", "power")
    if service not in SERVICES:
        raise rate_error("unknown service")
    if service == "water" and kind != "flat":
        raise rate_error("water rates are always flat")
    ss, se = body.get("summer_start", "06-01"), body.get("summer_end", "09-30")
    if not valid_mmdd(ss) or not valid_mmdd(se) or ss > se:
        raise rate_error("summer_start and summer_end are MM-DD dates, start not after end")
    tier_days = body.get("tier_days", 30)
    if not is_int(tier_days) or tier_days < 1:
        raise rate_error("tier_days must be a whole number above 0")
    nums = body.get(kind)
    if not isinstance(nums, dict) or set(nums) != {"summer", "nonsummer"}:
        raise rate_error("the %s key must hold summer and nonsummer" % kind)
    if kind == "flat":
        data = {"summer": check_price(nums["summer"]), "nonsummer": check_price(nums["nonsummer"])}
    else:
        data = {"summer": check_tiers(nums["summer"]), "nonsummer": check_tiers(nums["nonsummer"])}
    return {"name": name, "service": service, "kind": kind, "summer_start": ss, "summer_end": se,
            "tier_days": tier_days, "data": data}


def residence_end(t):
    """The last day a tenant lives in the suite: move_out, else contract_end, else None (no end)."""
    return billing.to_date(t.get("move_out") or t.get("contract_end"))


def warning(code, message):
    return {"code": code, "message": "%s %s" % (message, LAW_NOTE)}


# ---------------------------------------------------------------- the application

class App:
    def __init__(self, db_path, clock, lockout_seconds=30, session_seconds=3600):
        self.db = DB(db_path)
        self.db_path = db_path
        self.clock = clock
        self.lockout_seconds = lockout_seconds
        self.session_seconds = session_seconds
        self.lock = threading.RLock()
        self.failures = {}       # name -> [times]
        self.locked_until = {}   # name -> time

    # ---- accounts and sessions

    def ensure_admin(self, name, password):
        if not self.db.one("SELECT id FROM accounts WHERE name=?", name):
            self.db.run("INSERT INTO accounts(name, role, pw, created) VALUES(?,?,?,?)", name, "admin",
                        hash_password(password), self.clock.iso())
            self.db.commit()

    def actor_from_token(self, token):
        if not token:
            return None
        s = self.db.one("SELECT * FROM sessions WHERE token_hash=?", token_hash(token))
        if not s:
            return None
        if s["expires"] <= time.time():          # session lifetime is real time (part 2)
            self.db.run("DELETE FROM sessions WHERE token_hash=?", s["token_hash"])
            self.db.commit()
            return None
        acct = self.db.one("SELECT id, name, role, owner_id FROM accounts WHERE id=?", s["account_id"])
        if not acct:
            return None
        acct["csrf"] = s["csrf"]
        acct["token_hash"] = s["token_hash"]
        if acct["role"] == "owner":
            acct["owner_id"] = acct["id"]
        if acct["role"] == "tenant":
            t = self.db.one("SELECT t.id, t.unit_id, u.property_id FROM tenants t JOIN units u ON u.id=t.unit_id "
                            "WHERE t.account_id=?", acct["id"])
            if not t:
                return None
            acct["tenant_id"], acct["unit_id"], acct["property_id"] = t["id"], t["unit_id"], t["property_id"]
            acct["owner_id"] = self.db.one("SELECT owner_id FROM properties WHERE id=?", t["property_id"])["owner_id"]
        return acct

    def audit(self, actor, action, target, owner_id=None, property_id=None):
        self.db.run("INSERT INTO audit(time, actor, action, target, owner_id, property_id) VALUES(?,?,?,?,?,?)",
                    self.clock.iso(), actor, action, target, owner_id, property_id)

    def login(self, name, password):
        """Returns (status, doc, token)."""
        if not isinstance(name, str) or not isinstance(password, str):
            raise ApiError(401, "invalid_login", "wrong name or password")
        now, real = self.clock.now(), time.time()
        until = self.locked_until.get(name)
        # the lockout ends when its time has passed on the program clock or in real time
        if until and now < until[0] and real < until[1]:
            self.audit(name, "login_fail", "account:%s" % name[:64])
            self.db.commit()
            raise ApiError(429, "too_many_attempts", "too many failed logins; try again later")
        acct = self.db.one("SELECT * FROM accounts WHERE name=?", name)
        ok = check_password(password, acct["pw"] if acct else DUMMY_HASH) and acct is not None
        if not ok:
            fails = [t for t in self.failures.get(name, [])
                     if t[0] > now - self.lockout_seconds and t[1] > real - self.lockout_seconds]
            fails.append((now, real))
            self.failures[name] = fails
            if len(fails) >= 5:
                self.locked_until[name] = (now + self.lockout_seconds, real + self.lockout_seconds)
                self.failures[name] = []
            owner_id = None
            if acct:
                owner_id = self.owner_of_account(acct)
            self.audit(name, "login_fail", "account:%s" % name[:64], owner_id)
            self.db.commit()
            raise ApiError(401, "invalid_login", "wrong name or password")
        if acct["role"] == "tenant" and not self.db.one("SELECT id FROM tenants WHERE account_id=?", acct["id"]):
            raise ApiError(401, "invalid_login", "wrong name or password")
        self.failures.pop(name, None)
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.db.run("INSERT INTO sessions(token_hash, account_id, csrf, expires) VALUES(?,?,?,?)",
                    token_hash(token), acct["id"], csrf, real + self.session_seconds)
        self.audit(name, "login_ok", "account:%d" % acct["id"], self.owner_of_account(acct))
        self.db.commit()
        return {"token": token, "csrf": csrf, "role": acct["role"], "name": acct["name"]}, token

    def owner_of_property(self, pid):
        r = self.db.one("SELECT owner_id FROM properties WHERE id=?", pid)
        return r["owner_id"] if r else None

    def owner_of_account(self, acct):
        if acct["role"] == "owner":
            return acct["id"]
        if acct["role"] == "caretaker":
            return acct["owner_id"]
        if acct["role"] == "tenant":
            r = self.db.one("SELECT p.owner_id FROM tenants t JOIN units u ON u.id=t.unit_id JOIN properties p ON p.id=u.property_id "
                            "WHERE t.account_id=?", acct["id"])
            return r["owner_id"] if r else None
        return None

    def create_account(self, name, password, role, owner_id=None):
        need_name(name, "the account name")
        need_password(password)
        if self.db.one("SELECT id FROM accounts WHERE name=?", name):
            raise ApiError(409, "name_taken", "that account name is taken")
        return self.db.run("INSERT INTO accounts(name, role, pw, owner_id, created) VALUES(?,?,?,?,?)",
                           name, role, hash_password(password), owner_id, self.clock.iso())

    # ---- scope

    def scope_property_ids(self, actor):
        role = actor["role"]
        if role == "owner":
            return {r["id"] for r in self.db.all("SELECT id FROM properties WHERE owner_id=?", actor["id"])}
        if role == "caretaker":
            return {r["property_id"] for r in self.db.all(
                "SELECT cp.property_id FROM caretaker_props cp JOIN properties p ON p.id=cp.property_id "
                "WHERE cp.caretaker_id=? AND p.owner_id=?", actor["id"], actor["owner_id"])}
        if role == "tenant":
            return {actor["property_id"]}
        return set()

    def in_scope(self, actor, property_id):
        return property_id in self.scope_property_ids(actor)

    def property_for(self, actor, pid):
        p = self.db.one("SELECT * FROM properties WHERE id=?", pid)
        if not p or not self.in_scope(actor, pid):
            raise not_found()
        return p

    def period_for(self, actor, period_id):
        p = self.db.one("SELECT * FROM periods WHERE id=?", period_id)
        if not p or not self.in_scope(actor, p["property_id"]):
            raise not_found()
        return p

    def tenant_for(self, actor, tenant_id):
        t = self.tenant_row(tenant_id)
        if not t:
            raise not_found()
        if actor["role"] == "tenant":
            if t["id"] != actor["tenant_id"]:
                raise not_found()
        elif not self.in_scope(actor, t["property_id"]):
            raise not_found()
        return t

    def tenant_row(self, tenant_id):
        return self.db.one("SELECT t.*, u.property_id, a.name AS account_name, a.id AS account_id FROM tenants t "
                           "JOIN units u ON u.id=t.unit_id JOIN accounts a ON a.id=t.account_id WHERE t.id=?", tenant_id)

    # ---- output shapes

    @staticmethod
    def tenant_out(t):
        return {"id": t["id"], "name": t["name"], "unit_id": t["unit_id"], "property_id": t["property_id"],
                "move_in": t["move_in"], "move_out": t["move_out"], "contact": t.get("contact"),
                "contract_end": t.get("contract_end"), "monthly_rent": t.get("monthly_rent") or 0,
                "due_day": t.get("due_day") or 1, "deposit": t.get("deposit") or 0,
                "checked_out": bool(t.get("checked_out")),
                "account": {"id": t["account_id"], "name": t["account_name"]}}

    @staticmethod
    def rate_out(r):
        out = {"id": r["id"], "name": r["name"], "service": r["service"], "kind": r["kind"],
               "summer_start": r["summer_start"], "summer_end": r["summer_end"], "tier_days": r["tier_days"],
               r["kind"]: json.loads(r["data"]), "example": bool(r["example"])}
        if r["example"]:
            out["note"] = r["note"]
        return out

    @staticmethod
    def meter_out(m):
        return {"id": m["id"], "property_id": m["property_id"], "unit_id": m["unit_id"], "name": m["name"],
                "service": m["service"], "kind": m["kind"], "digits": m["digits"]}

    @staticmethod
    def property_out(p):
        return {"id": p["id"], "name": p["name"], "rate_kind": p["rate_kind"]}

    # ---- bills

    def rate_dict(self, r):
        d = {"id": r["id"], "kind": r["kind"], "summer_start": r["summer_start"], "summer_end": r["summer_end"],
             "tier_days": r["tier_days"]}
        d[r["kind"]] = json.loads(r["data"])
        return d

    def bill(self, period):
        """The owner's bill of a period: a draft is worked out from its readings and the current tenants,
        a settled period answers the stored bill of its current revision."""
        if period["status"] != "draft":
            r = self.db.one("SELECT bill FROM revisions WHERE period_id=? AND revision=?", period["id"], period["revision"])
            if r:
                return json.loads(r["bill"])
        return self.compute_period_bill(period)

    def compute_period_bill(self, period, readings=None, rate_id=None, status=None, revision=None):
        rate = self.db.one("SELECT * FROM rates WHERE id=?", rate_id or period["rate_id"])
        meters = {m["id"]: m for m in self.db.all("SELECT * FROM meters WHERE property_id=?", period["property_id"])}
        tenants = []
        for t in self.db.all("SELECT t.* FROM tenants t JOIN units u ON u.id=t.unit_id WHERE u.property_id=? ORDER BY t.id",
                             period["property_id"]):
            tenants.append({"id": t["id"], "name": t["name"], "unit_id": t["unit_id"],
                            "move_in": date.fromisoformat(t["move_in"]), "move_out": residence_end(t)})
        p = {"id": period["id"], "revision": revision or period["revision"], "status": status or period["status"],
             "service": period["service"], "start": date.fromisoformat(period["start"]), "end": date.fromisoformat(period["end"])}
        if readings is None:
            readings = json.loads(period["readings"])
        return billing.compute_bill(p, self.rate_dict(rate), meters, tenants, readings)

    def bill_for(self, actor, period_id):
        """(owner bill, view for this actor) or 404."""
        if actor["role"] == "tenant":
            p = self.db.one("SELECT * FROM periods WHERE id=? AND property_id=?", period_id, actor["property_id"])
            if not p:
                raise not_found()
            full = self.bill(p)
            view = billing.tenant_view(full, actor["tenant_id"])
            if view is None:
                raise not_found()
            return p, full, view
        p = self.period_for(actor, period_id)
        full = self.bill(p)
        return p, full, full

    def period_out(self, p, with_readings=False):
        bill = self.bill(p)
        out = {"id": p["id"], "property_id": p["property_id"], "service": p["service"], "start": p["start"],
               "end": p["end"], "rate_id": p["rate_id"], "status": p["status"], "revision": p["revision"],
               "total": bill["total"], "bill": bill}
        if with_readings:
            out["readings"] = json.loads(p["readings"])
        return out

    # ---- readings

    def check_readings(self, actor, prop, service, readings):
        if not isinstance(readings, list):
            raise bad("readings must be a list")
        meters = {m["id"]: m for m in self.db.all("SELECT * FROM meters WHERE property_id=? AND service=?", prop["id"], service)}
        seen, out = set(), []
        for r in readings:
            if not isinstance(r, dict):
                raise bad("a reading is an object")
            check_fields(r, {"meter_id", "start", "end", "rollover", "replaced"})
            mid = need_id(r.get("meter_id"), "meter_id")
            m = meters.get(mid)
            if m is None:
                other = self.db.one("SELECT * FROM meters WHERE id=?", mid)
                if other and self.in_scope(actor, other["property_id"]):
                    raise ApiError(422, "unknown_meter", "meter %d is not a %s meter of this property" % (mid, service),
                                   meter_id=mid)
                raise not_found()
            if mid in seen:
                raise ApiError(422, "duplicate_reading", "meter %r has two readings" % m["name"], meter_id=mid)
            seen.add(mid)
            start, end = r.get("start"), r.get("end")
            if not is_int(start) or not is_int(end):
                raise bad("the readings of meter %r must be whole numbers" % m["name"])
            rollover = r.get("rollover")
            if rollover is None:
                rollover = False
            if not isinstance(rollover, bool):
                raise bad("rollover must be true or false")
            rep = r.get("replaced")
            if rep is not None:
                if not isinstance(rep, dict) or set(rep) != {"old_end", "new_start"} or \
                        not is_int(rep["old_end"]) or not is_int(rep["new_start"]):
                    raise bad("replaced is {old_end, new_start} with whole numbers")
                if rollover:
                    raise bad("a reading cannot be both a rollover and a replacement")
            limit = 10 ** m["digits"]
            values = [start, end] + ([rep["old_end"], rep["new_start"]] if rep else [])
            for v in values:
                if not 0 <= v < limit:
                    raise ApiError(422, "reading_out_of_range", "meter %r (id %d): reading %d is not between 0 and %d"
                                   % (m["name"], mid, v, limit - 1), meter_id=mid)
            item = {"meter_id": mid, "start": start, "end": end}
            if rep:
                if rep["old_end"] < start or end < rep["new_start"]:
                    raise ApiError(422, "reading_decreased", "meter %r (id %d): a replaced meter needs old_end %d >= start %d "
                                   "and end %d >= new_start %d" % (m["name"], mid, rep["old_end"], start, end, rep["new_start"]),
                                   meter_id=mid)
                item["replaced"] = {"old_end": rep["old_end"], "new_start": rep["new_start"]}
            elif rollover:
                if end >= start:
                    raise ApiError(422, "rollover_not_needed", "meter %r (id %d): end reading %d is not below start reading %d, "
                                   "so it is not a rollover" % (m["name"], mid, end, start), meter_id=mid)
                item["rollover"] = True
            elif end < start:
                raise ApiError(422, "reading_decreased", "meter %r (id %d): the end reading %d is below the start reading %d; "
                               "mark a rollover or a meter replacement" % (m["name"], mid, end, start), meter_id=mid)
            out.append(item)
        for mid in sorted(set(meters) - seen):
            raise ApiError(422, "missing_reading", "meter %r (id %d) has no reading" % (meters[mid]["name"], mid), meter_id=mid)
        return sorted(out, key=lambda x: x["meter_id"])

    def rate_for_period(self, prop, service, rate_id):
        need_id(rate_id, "rate_id")
        rate = self.db.one("SELECT * FROM rates WHERE id=? AND property_id=?", rate_id, prop["id"])
        if not rate:
            raise not_found()
        if rate["service"] != service:
            raise ApiError(422, "rate_service_mismatch", "the rate is for %s, the period for %s" % (rate["service"], service))
        if service == "power" and rate["kind"] != prop["rate_kind"]:
            raise ApiError(422, "rate_kind_mismatch", "this property uses %s rates; the rate is %s" % (prop["rate_kind"], rate["kind"]))
        return rate

    def power_cap(self, owner_id):
        r = self.db.one("SELECT power_max_price FROM settings WHERE owner_id=?", owner_id)
        return r["power_max_price"] if r else "6.00"

    def rate_warnings(self, rate, owner_id):
        """price_above_cap when a power rate has a price above the owner's power_max_price."""
        if rate["service"] != "power":
            return []
        data = json.loads(rate["data"])
        if rate["kind"] == "flat":
            prices = [data["summer"], data["nonsummer"]]
        else:
            prices = [t["price"] for part in ("summer", "nonsummer") for t in data[part]]
        cap = self.power_cap(owner_id)
        top = max(prices, key=Fraction)
        if Fraction(top) > Fraction(cap):
            return [warning("price_above_cap", "The rate %r has the price %s per kWh, above the cap %s." % (rate["name"], top, cap))]
        return []

    def make_example_rates(self, pid):
        flat = {"summer": "5.00", "nonsummer": "4.00"}
        tiered = {"summer": [{"upto": 120, "price": "3.50"}, {"upto": 330, "price": "4.80"}, {"upto": None, "price": "7.00"}],
                  "nonsummer": [{"upto": 120, "price": "3.00"}, {"upto": 330, "price": "4.20"}, {"upto": None, "price": "6.00"}]}
        for name, kind, data in (("Example flat", "flat", flat), ("Example tiered", "tiered", tiered)):
            self.db.run("INSERT INTO rates(property_id, name, service, kind, summer_start, summer_end, tier_days, data, example, note) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?)", pid, name, "power", kind, "06-01", "09-30", 30, json.dumps(data), 1, EXAMPLE_NOTE)

    def rates_list(self, prop):
        rows = self.db.all("SELECT * FROM rates WHERE property_id=? ORDER BY id", prop["id"])
        rows.sort(key=lambda r: (r["kind"] != prop["rate_kind"], r["id"]))
        return [self.rate_out(r) for r in rows]

    def periods_visible(self, actor, property_id=None, service=None):
        """[(period row, bill, total for this actor)]"""
        if actor["role"] == "tenant":
            pids = [actor["property_id"]]
        else:
            pids = sorted(self.scope_property_ids(actor))
        if property_id is not None:
            if property_id not in pids:
                raise not_found()
            pids = [property_id]
        out = []
        for pid in pids:
            sql, args = "SELECT * FROM periods WHERE property_id=?", [pid]
            if service:
                sql += " AND service=?"
                args.append(service)
            for p in self.db.all(sql + " ORDER BY start, service, id", *args):
                bill = self.bill(p)
                if actor["role"] == "tenant":
                    view = billing.tenant_view(bill, actor["tenant_id"])
                    if view is None:
                        continue
                    out.append((p, bill, view["tenant"]["total"]))
                else:
                    out.append((p, bill, bill["total"]))
        out.sort(key=lambda x: (x[0]["start"], x[0]["service"], x[0]["id"]))
        return out

    def statements(self, tenant, service=None):
        sql, args = "SELECT * FROM periods WHERE property_id=?", [tenant["property_id"]]
        if service:
            sql += " AND service=?"
            args.append(service)
        out = []
        for p in self.db.all(sql + " ORDER BY start, service, id", *args):
            view = billing.tenant_view(self.bill(p), tenant["id"])
            if view:
                out.append({"period_id": p["id"], "service": p["service"], "start": p["start"], "end": p["end"],
                            "status": p["status"], "revision": p["revision"], "total": view["tenant"]["total"]})
        return out


# ---------------------------------------------------------------- API routes

ROUTES = []


def route(method, pattern, roles):
    rx = re.compile("^" + pattern + "$")

    def mark(fn):
        ROUTES.append((method, rx, roles, fn))
        return fn
    return mark


A, O, C, T = "admin", "owner", "caretaker", "tenant"
STAFF = (O, C)


@route("POST", "/api/logout", (A, O, C, T))
def api_logout(app, ctx):
    app.db.run("DELETE FROM sessions WHERE token_hash=?", ctx.actor["token_hash"])
    ctx.clear_cookie = True
    return 200, {"ok": True}


@route("GET", "/api/me", (A, O, C, T))
def api_me(app, ctx):
    a = ctx.actor
    out = {"id": a["id"], "name": a["name"], "role": a["role"]}
    if a["role"] == "tenant":
        out["tenant_id"] = a["tenant_id"]
        out["property_id"] = a["property_id"]
    if a["role"] == "caretaker":
        out["property_ids"] = sorted(app.scope_property_ids(a))
    return 200, out


@route("POST", "/api/owners", (A,))
def api_owner_create(app, ctx):
    b = ctx.body
    check_fields(b, {"name", "password"})
    oid = app.create_account(b.get("name"), b.get("password"), "owner")
    app.audit(ctx.actor["name"], "owner_create", "owner:%d" % oid, oid)
    return 201, {"id": oid, "name": b["name"]}


@route("GET", "/api/owners", (A,))
def api_owner_list(app, ctx):
    return 200, [{"id": r["id"], "name": r["name"]} for r in app.db.all("SELECT id, name FROM accounts WHERE role='owner' ORDER BY id")]


@route("POST", "/api/caretakers", (O,))
def api_caretaker_create(app, ctx):
    b = ctx.body
    check_fields(b, {"name", "password"})
    cid = app.create_account(b.get("name"), b.get("password"), "caretaker", ctx.actor["id"])
    app.audit(ctx.actor["name"], "caretaker_create", "caretaker:%d" % cid, ctx.actor["id"])
    return 201, {"id": cid, "name": b["name"], "property_ids": []}


def caretaker_out(app, c):
    ids = [r["property_id"] for r in app.db.all("SELECT property_id FROM caretaker_props WHERE caretaker_id=? ORDER BY property_id", c["id"])]
    return {"id": c["id"], "name": c["name"], "property_ids": ids}


@route("GET", "/api/caretakers", (O,))
def api_caretaker_list(app, ctx):
    rows = app.db.all("SELECT id, name FROM accounts WHERE role='caretaker' AND owner_id=? ORDER BY id", ctx.actor["id"])
    return 200, [caretaker_out(app, c) for c in rows]


@route("PUT", r"/api/caretakers/(\d+)/properties", (O,))
def api_caretaker_assign(app, ctx, cid):
    c = app.db.one("SELECT id, name FROM accounts WHERE id=? AND role='caretaker' AND owner_id=?", int(cid), ctx.actor["id"])
    if not c:
        raise not_found()
    check_fields(ctx.body, {"property_ids"})
    ids = ctx.body.get("property_ids")
    if not isinstance(ids, list) or not all(is_int(i) for i in ids):
        raise bad("property_ids must be a list of ids")
    for pid in ids:
        if not app.db.one("SELECT id FROM properties WHERE id=? AND owner_id=?", pid, ctx.actor["id"]):
            raise not_found()
    app.db.run("DELETE FROM caretaker_props WHERE caretaker_id=?", c["id"])
    for pid in sorted(set(ids)):
        app.db.run("INSERT INTO caretaker_props(caretaker_id, property_id) VALUES(?,?)", c["id"], pid)
    app.audit(ctx.actor["name"], "caretaker_assign", "caretaker:%d" % c["id"], ctx.actor["id"])
    return 200, caretaker_out(app, c)


@route("POST", "/api/properties", (O,))
def api_property_create(app, ctx):
    b = ctx.body
    check_fields(b, {"name", "rate_kind"})
    name = need_name(b.get("name"))
    kind = b.get("rate_kind", "flat")
    if kind not in ("flat", "tiered"):
        raise bad("rate_kind must be flat or tiered")
    pid = app.db.run("INSERT INTO properties(owner_id, name, rate_kind) VALUES(?,?,?)", ctx.actor["id"], name, kind)
    app.make_example_rates(pid)
    app.audit(ctx.actor["name"], "property_create", "property:%d" % pid, ctx.actor["id"], pid)
    return 201, {"id": pid, "name": name, "rate_kind": kind}


@route("GET", "/api/properties", (O, C, T))
def api_property_list(app, ctx):
    ids = sorted(app.scope_property_ids(ctx.actor))
    out = []
    for pid in ids:
        p = app.db.one("SELECT * FROM properties WHERE id=?", pid)
        if p:
            out.append(app.property_out(p))
    return 200, out


@route("GET", r"/api/properties/(\d+)", (O, C, T))
def api_property_get(app, ctx, pid):
    return 200, app.property_out(app.property_for(ctx.actor, int(pid)))


@route("PUT", r"/api/properties/(\d+)", STAFF)
def api_property_update(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    b = ctx.body
    check_fields(b, {"name", "rate_kind"})
    name, kind = p["name"], p["rate_kind"]
    if "name" in b:
        name = need_name(b["name"])
    if "rate_kind" in b:
        if b["rate_kind"] not in ("flat", "tiered"):
            raise bad("rate_kind must be flat or tiered")
        kind = b["rate_kind"]
    app.db.run("UPDATE properties SET name=?, rate_kind=? WHERE id=?", name, kind, p["id"])
    app.audit(ctx.actor["name"], "property_update", "property:%d" % p["id"], p["owner_id"], p["id"])
    return 200, {"id": p["id"], "name": name, "rate_kind": kind}


@route("GET", r"/api/properties/(\d+)/rates", STAFF)
def api_rate_list(app, ctx, pid):
    return 200, app.rates_list(app.property_for(ctx.actor, int(pid)))


@route("POST", r"/api/properties/(\d+)/rates", STAFF)
def api_rate_create(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    r = validate_rate(ctx.body)
    rid = app.db.run("INSERT INTO rates(property_id, name, service, kind, summer_start, summer_end, tier_days, data, example) "
                     "VALUES(?,?,?,?,?,?,?,?,0)", p["id"], r["name"], r["service"], r["kind"], r["summer_start"],
                     r["summer_end"], r["tier_days"], json.dumps(r["data"]))
    app.audit(ctx.actor["name"], "rate_create", "rate:%d" % rid, p["owner_id"], p["id"])
    row = app.db.one("SELECT * FROM rates WHERE id=?", rid)
    out = app.rate_out(row)
    out["warnings"] = app.rate_warnings(row, p["owner_id"])
    return 201, out


@route("POST", r"/api/properties/(\d+)/units", STAFF)
def api_unit_create(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    b = ctx.body
    check_fields(b, {"name", "digits"})
    name = need_name(b.get("name"))
    digits = need_digits(b.get("digits"))
    uid = app.db.run("INSERT INTO units(property_id, name) VALUES(?,?)", p["id"], name)
    mid = app.db.run("INSERT INTO meters(property_id, unit_id, name, service, kind, digits) VALUES(?,?,?,?,?,?)",
                     p["id"], uid, name, "power", "unit", digits)
    app.audit(ctx.actor["name"], "unit_create", "unit:%d" % uid, p["owner_id"], p["id"])
    return 201, {"id": uid, "property_id": p["id"], "name": name, "meter_id": mid}


@route("GET", r"/api/properties/(\d+)/units", STAFF)
def api_unit_list(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    out = []
    for u in app.db.all("SELECT * FROM units WHERE property_id=? ORDER BY id", p["id"]):
        m = app.db.one("SELECT id FROM meters WHERE unit_id=? AND kind='unit' AND service='power' ORDER BY id", u["id"])
        out.append({"id": u["id"], "property_id": p["id"], "name": u["name"], "meter_id": m["id"] if m else None})
    return 200, out


@route("POST", r"/api/properties/(\d+)/meters", STAFF)
def api_meter_create(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    b = ctx.body
    check_fields(b, {"name", "service", "digits", "kind"})
    if b.get("kind", "common") != "common":
        raise bad("this makes common meters; a suite's meter is made with the suite")
    name = need_name(b.get("name"))
    service = need_service(b.get("service"))
    digits = need_digits(b.get("digits"))
    mid = app.db.run("INSERT INTO meters(property_id, unit_id, name, service, kind, digits) VALUES(?,?,?,?,?,?)",
                     p["id"], None, name, service, "common", digits)
    app.audit(ctx.actor["name"], "meter_create", "meter:%d" % mid, p["owner_id"], p["id"])
    return 201, app.meter_out(app.db.one("SELECT * FROM meters WHERE id=?", mid))


@route("GET", r"/api/properties/(\d+)/meters", STAFF)
def api_meter_list(app, ctx, pid):
    p = app.property_for(ctx.actor, int(pid))
    return 200, [app.meter_out(m) for m in app.db.all("SELECT * FROM meters WHERE property_id=? ORDER BY id", p["id"])]


CONTRACT_FIELDS = ("move_out", "contact", "contract_end", "monthly_rent", "due_day", "deposit")


def contract_values(b, cur):
    """Validated contract fields: cur (the stored or default values) updated by the body b."""
    v = dict(cur)
    move_in = date.fromisoformat(v["move_in"])
    if "move_out" in b:
        v["move_out"] = None if b["move_out"] is None else need_date(b["move_out"], "move_out").isoformat()
    if "contract_end" in b:
        v["contract_end"] = None if b["contract_end"] is None else need_date(b["contract_end"], "contract_end").isoformat()
    if "contact" in b:
        if b["contact"] is not None and (not isinstance(b["contact"], str) or len(b["contact"]) > 100):
            raise bad("contact is text of up to 100 characters")
        v["contact"] = b["contact"]
    for key, lo, hi, default in (("monthly_rent", 0, None, 0), ("due_day", 1, 28, 1), ("deposit", 0, None, 0)):
        if key in b:
            x = default if b[key] is None else b[key]
            if not is_int(x) or x < lo or (hi is not None and x > hi):
                raise bad("%s must be a whole number %s" % (key, "from 1 to 28" if hi else "of 0 or more"))
            v[key] = x
    if v["move_out"] and v["move_out"] < move_in.isoformat():
        raise bad("move_out is before move_in")
    if v["contract_end"] and v["contract_end"] < move_in.isoformat():
        raise bad("contract_end is before move_in")
    if v["move_out"] and v["contract_end"] and v["move_out"] > v["contract_end"]:
        raise bad("move_out is after contract_end")
    return v


def check_contract_overlap(app, unit_id, move_in, end, tenant_id=None):
    """409 when another tenant of the suite lives there on a day of move_in..end (end None: no end)."""
    for o in app.db.all("SELECT * FROM tenants WHERE unit_id=? AND id IS NOT ?", unit_id, tenant_id):
        if billing.overlap_days(move_in, end, date.fromisoformat(o["move_in"]), residence_end(o) or date.max) > 0:
            raise ApiError(409, "contract_overlap", "tenant %d of this suite lives there in some of those days" % o["id"])


def tenant_warnings(v):
    if v["deposit"] > 2 * v["monthly_rent"]:
        return [warning("deposit_above_two_months", "The deposit %d is more than two months of rent (%d)." % (v["deposit"], 2 * v["monthly_rent"]))]
    return []


@route("POST", "/api/tenants", STAFF)
def api_tenant_create(app, ctx):
    b = ctx.body
    check_fields(b, {"name", "unit_id", "move_in", "account"} | set(CONTRACT_FIELDS))
    acct = b.get("account")
    if isinstance(acct, dict):
        check_fields(acct, {"name", "password"})
    unit_id = need_id(b.get("unit_id"), "unit_id")
    unit = app.db.one("SELECT * FROM units WHERE id=?", unit_id)
    if not unit or not app.in_scope(ctx.actor, unit["property_id"]):
        raise not_found()
    name = need_name(b.get("name"))
    move_in = need_date(b.get("move_in"), "move_in")
    v = contract_values(b, {"move_in": move_in.isoformat(), "move_out": None, "contract_end": None, "contact": None,
                            "monthly_rent": 0, "due_day": 1, "deposit": 0})
    if not isinstance(acct, dict):
        raise bad("account {name, password} is needed")
    need_name(acct.get("name"), "the account name")
    need_password(acct.get("password"))
    check_contract_overlap(app, unit_id, move_in, residence_end(v))
    owner_id = app.db.one("SELECT owner_id FROM properties WHERE id=?", unit["property_id"])["owner_id"]
    aid = app.create_account(acct.get("name"), acct.get("password"), "tenant", owner_id)
    tid = app.db.run("INSERT INTO tenants(unit_id, name, move_in, move_out, account_id, contact, contract_end, monthly_rent, due_day, deposit) "
                     "VALUES(?,?,?,?,?,?,?,?,?,?)", unit_id, name, v["move_in"], v["move_out"], aid, v["contact"], v["contract_end"],
                     v["monthly_rent"], v["due_day"], v["deposit"])
    app.audit(ctx.actor["name"], "tenant_create", "tenant:%d" % tid, owner_id, unit["property_id"])
    out = app.tenant_out(app.tenant_row(tid))
    out["warnings"] = tenant_warnings(v)
    return 201, out


@route("GET", "/api/tenants", (O, C, T))
def api_tenant_list(app, ctx):
    if ctx.actor["role"] == "tenant":
        return 200, [app.tenant_out(app.tenant_row(ctx.actor["tenant_id"]))]
    out = []
    for pid in sorted(app.scope_property_ids(ctx.actor)):
        for t in app.db.all("SELECT t.id FROM tenants t JOIN units u ON u.id=t.unit_id WHERE u.property_id=?", pid):
            out.append(app.tenant_out(app.tenant_row(t["id"])))
    out.sort(key=lambda t: t["id"])
    return 200, out


@route("GET", r"/api/tenants/(\d+)", (O, C, T))
def api_tenant_get(app, ctx, tid):
    return 200, app.tenant_out(app.tenant_for(ctx.actor, int(tid)))


@route("PUT", r"/api/tenants/(\d+)", STAFF)
def api_tenant_update(app, ctx, tid):
    t = app.tenant_for(ctx.actor, int(tid))
    b = ctx.body
    check_fields(b, CONTRACT_FIELDS)
    if not b:
        raise bad("nothing to change")
    v = contract_values(b, t)
    check_contract_overlap(app, t["unit_id"], date.fromisoformat(t["move_in"]), residence_end(v), t["id"])
    app.db.run("UPDATE tenants SET move_out=?, contact=?, contract_end=?, monthly_rent=?, due_day=?, deposit=? WHERE id=?",
               v["move_out"], v["contact"], v["contract_end"], v["monthly_rent"], v["due_day"], v["deposit"], t["id"])
    owner_id = app.db.one("SELECT owner_id FROM properties WHERE id=?", t["property_id"])["owner_id"]
    app.audit(ctx.actor["name"], "tenant_update", "tenant:%d" % t["id"], owner_id, t["property_id"])
    out = app.tenant_out(app.tenant_row(t["id"]))
    out["warnings"] = tenant_warnings(v)
    return 200, out


@route("GET", r"/api/tenants/(\d+)/statements", (O, C, T))
def api_statements(app, ctx, tid):
    t = app.tenant_for(ctx.actor, int(tid))
    service = ctx.query.get("service") or None
    return 200, app.statements(t, service)


@route("POST", r"/api/properties/(\d+)/periods", STAFF)
def api_period_create(app, ctx, pid):
    prop = app.property_for(ctx.actor, int(pid))
    b = ctx.body
    check_fields(b, {"service", "start", "end", "rate_id", "readings"})
    service = need_service(b.get("service"))
    start = need_date(b.get("start"), "start")
    end = need_date(b.get("end"), "end")
    days = (end - start).days + 1
    lo = 28 if service == "water" else 1
    if end < start or not lo <= days <= 62:
        raise ApiError(400, "bad_period", "a %s period is %d to 62 days long; this one is %d" % (service, lo, days))
    if "readings" not in b:
        raise bad("readings are needed")
    rate = app.rate_for_period(prop, service, b.get("rate_id"))
    clash = app.db.one("SELECT id FROM periods WHERE property_id=? AND service=? AND start<=? AND end>=?",
                       prop["id"], service, end.isoformat(), start.isoformat())
    if clash:
        raise ApiError(409, "period_overlap", "this period overlaps period %d" % clash["id"])
    readings = app.check_readings(ctx.actor, prop, service, b.get("readings"))
    per_id = app.db.run("INSERT INTO periods(property_id, service, start, end, rate_id, status, revision, readings, created) "
                        "VALUES(?,?,?,?,?,?,?,?,?)", prop["id"], service, start.isoformat(), end.isoformat(), rate["id"],
                        "draft", 1, json.dumps(readings), app.clock.iso())
    app.audit(ctx.actor["name"], "period_create", "period:%d" % per_id, prop["owner_id"], prop["id"])
    out = app.period_out(app.db.one("SELECT * FROM periods WHERE id=?", per_id), True)
    out["warnings"] = app.rate_warnings(rate, prop["owner_id"])
    return 201, out


@route("GET", r"/api/properties/(\d+)/periods", STAFF)
def api_property_periods(app, ctx, pid):
    prop = app.property_for(ctx.actor, int(pid))
    return 200, [period_item(p, total) for p, _, total in app.periods_visible(ctx.actor, prop["id"], ctx.query.get("service"))]


def period_item(p, total):
    return {"id": p["id"], "property_id": p["property_id"], "service": p["service"], "start": p["start"], "end": p["end"],
            "status": p["status"], "revision": p["revision"], "total": total}


@route("GET", "/api/periods", (O, C, T))
def api_period_list(app, ctx):
    pid = ctx.query.get("property_id")
    if pid:
        if not pid.isdigit():
            raise bad("property_id must be a whole number")
        pid = int(pid)
    else:
        pid = None
    service = ctx.query.get("service") or None
    return 200, [period_item(p, total) for p, _, total in app.periods_visible(ctx.actor, pid, service)]


@route("GET", r"/api/periods/(\d+)", STAFF)
def api_period_get(app, ctx, per_id):
    return 200, app.period_out(app.period_for(ctx.actor, int(per_id)), True)


@route("PUT", r"/api/periods/(\d+)", STAFF)
def api_period_update(app, ctx, per_id):
    p = app.period_for(ctx.actor, int(per_id))
    if p["status"] != "draft":
        raise ApiError(409, "period_settled", "only a draft period can be changed")
    prop = app.db.one("SELECT * FROM properties WHERE id=?", p["property_id"])
    b = ctx.body
    check_fields(b, {"readings", "rate_id"})
    rate_id = p["rate_id"]
    if "rate_id" in b:
        rate_id = app.rate_for_period(prop, p["service"], b["rate_id"])["id"]
    readings = json.loads(p["readings"])
    if "readings" in b:
        readings = app.check_readings(ctx.actor, prop, p["service"], b["readings"])
    app.db.run("UPDATE periods SET rate_id=?, readings=? WHERE id=?", rate_id, json.dumps(readings), p["id"])
    app.audit(ctx.actor["name"], "period_update", "period:%d" % p["id"], prop["owner_id"], prop["id"])
    return 200, app.period_out(app.db.one("SELECT * FROM periods WHERE id=?", p["id"]), True)


@route("DELETE", r"/api/periods/(\d+)", STAFF)
def api_period_delete(app, ctx, per_id):
    p = app.period_for(ctx.actor, int(per_id))
    if p["status"] != "draft":
        raise ApiError(409, "period_settled", "only a draft period can be deleted")
    prop = app.db.one("SELECT * FROM properties WHERE id=?", p["property_id"])
    app.db.run("DELETE FROM periods WHERE id=?", p["id"])
    app.audit(ctx.actor["name"], "period_delete", "period:%d" % p["id"], prop["owner_id"], prop["id"])
    return 200, {"id": p["id"], "deleted": True}


@route("GET", r"/api/periods/(\d+)/bill", (O, C, T))
def api_bill(app, ctx, per_id):
    return 200, app.bill_for(ctx.actor, int(per_id))[2]


@route("GET", r"/api/periods/(\d+)/bill\.csv", (O, C, T))
def api_bill_csv(app, ctx, per_id):
    _, full, _ = app.bill_for(ctx.actor, int(per_id))
    tid = ctx.actor["tenant_id"] if ctx.actor["role"] == "tenant" else None
    ctx.raw = ("text/csv; charset=utf-8", billing.bill_csv(full, tid).encode("utf-8"))
    ctx.extra_headers.append(("Content-Disposition", 'attachment; filename="period-%d.csv"' % int(per_id)))
    return 200, None


@route("GET", "/api/audit", (A, O, C))
def api_audit(app, ctx):
    a = ctx.actor
    if a["role"] == "admin":
        rows = app.db.all("SELECT * FROM audit ORDER BY id")
    elif a["role"] == "owner":
        rows = app.db.all("SELECT * FROM audit WHERE owner_id=? ORDER BY id", a["id"])
    else:
        ids = app.scope_property_ids(a)
        rows = [r for r in app.db.all("SELECT * FROM audit WHERE owner_id=? ORDER BY id", a["owner_id"])
                if r["property_id"] in ids or r["actor"] == a["name"]]
    return 200, [{"id": r["id"], "time": r["time"], "actor": r["actor"], "action": r["action"], "target": r["target"]} for r in rows]


# ---------------------------------------------------------------- HTTP

class Ctx:
    def __init__(self, actor, body, query):
        self.actor, self.body, self.query = actor, body, query
        self.clear_cookie = False
        self.raw = None
        self.extra_headers = []


def security_headers():
    return [("X-Content-Type-Options", "nosniff"),
            ("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                                        "img-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"),
            ("Referrer-Policy", "same-origin"),
            ("X-Frame-Options", "DENY"),
            ("Cache-Control", "no-store")]


class Handler(BaseHTTPRequestHandler):
    server_version = "roommeter"
    sys_version = ""
    app = None  # set by serve()

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self.handle_any("GET")

    def do_HEAD(self):
        self.handle_any("HEAD")

    def do_POST(self):
        self.handle_any("POST")

    def do_PUT(self):
        self.handle_any("PUT")

    def do_DELETE(self):
        self.handle_any("DELETE")

    def do_PATCH(self):
        self.handle_any("PATCH")

    # ---- output

    def send(self, status, ctype, data, headers=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in security_headers():
            self.send_header(k, v)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_json(self, status, doc, headers=()):
        self.send(status, "application/json; charset=utf-8", json.dumps(doc, ensure_ascii=False).encode("utf-8"), headers)

    def send_error_json(self, err):
        doc = {"error": err.code, "message": err.message}
        doc.update(err.extra)
        self.send_json(err.status, doc)

    def send_html(self, status, text, headers=()):
        self.send(status, "text/html; charset=utf-8", text.encode("utf-8"), headers)

    # ---- input

    def read_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise bad("bad Content-Length")
        if length < 0:
            raise bad("bad Content-Length")
        if length > MAX_BODY:
            # drain a moderate body so the client sees the answer, then refuse it
            if length <= 64 * 1024 * 1024:
                left = length
                while left > 0:
                    chunk = self.rfile.read(min(left, 65536))
                    if not chunk:
                        break
                    left -= len(chunk)
            self.close_connection = True
            raise ApiError(413, "too_large", "the request body is over 6 MB")
        return self.rfile.read(length) if length else b""

    def json_body(self, raw):
        if not raw.strip():
            return {}
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "bad_json", "the body is not JSON")
        if not isinstance(doc, dict):
            raise ApiError(400, "bad_json", "the body must be a JSON object")
        return doc

    def session_token(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            c = SimpleCookie()
            c.load(raw)
        except CookieError:
            return None
        m = c.get("session")
        return m.value if m else None

    def origin_ok(self):
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        host = self.headers.get("Host", "")
        try:
            return urlsplit(origin).netloc.lower() == host.lower() and host != ""
        except ValueError:
            return False

    # ---- dispatch

    def handle_any(self, method):
        app = self.app
        try:
            parts = urlsplit(self.path)
            path = parts.path
            query = {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        except ValueError:
            self.send_json(400, {"error": "bad_request", "message": "bad request line"})
            return
        is_api = path.startswith("/api/") or path == "/api"
        with app.lock:
            try:
                raw = self.read_body() if method in ("POST", "PUT", "DELETE", "PATCH") else b""
                if not self.origin_ok():
                    raise ApiError(403, "origin", "the request comes from another origin")
                if is_api:
                    self.api(method, path, query, raw)
                else:
                    self.page(method, path, query, raw)
                app.db.commit()
            except ApiError as e:
                app.db.rollback()
                if is_api or e.status in (413,) or path == "/api/login":
                    self.send_error_json(e)
                else:
                    self.send_html(e.status, pages.error_page(e.status, e.message))
            except Exception:  # never show a stack trace
                app.db.rollback()
                traceback.print_exc(file=sys.stderr)
                if is_api:
                    self.send_json(500, {"error": "internal", "message": "internal error"})
                else:
                    self.send_html(500, pages.error_page(500, "internal error"))

    def api(self, method, path, query, raw):
        app = self.app
        if path == "/api/login":
            if method != "POST":
                raise ApiError(405, "method_not_allowed", "use POST")
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype == "application/x-www-form-urlencoded":   # the login page without script
                form = {k: v[0] for k, v in parse_qs(raw.decode("utf-8", "replace")).items()}
                try:
                    doc, token = app.login(form.get("name", ""), form.get("password", ""))
                except ApiError as e:
                    app.db.commit()
                    self.send_html(e.status, pages.login_page(e.message))
                    return
                self.send(303, "text/plain; charset=utf-8", b"", [("Location", "/app"), ("Set-Cookie", self.cookie(token))])
                return
            body = self.json_body(raw)
            try:
                doc, token = app.login(body.get("name"), body.get("password"))
            except ApiError:
                app.db.commit()
                raise
            self.send_json(200, doc, [("Set-Cookie", self.cookie(token))])
            return
        actor = app.actor_from_token(self.session_token())
        if actor is None:
            raise ApiError(401, "login_required", "log in first")
        matched = None
        allowed_methods = False
        for m, rx, roles, fn in ROUTES:
            mo = rx.match(path)
            if mo:
                allowed_methods = True
                if m == method or (method == "HEAD" and m == "GET"):
                    matched = (roles, fn, mo.groups())
                    break
        if matched is None:
            if allowed_methods:
                raise ApiError(405, "method_not_allowed", "this path does not take %s" % method)
            raise not_found()
        if method not in ("GET", "HEAD"):
            sent = self.headers.get("X-CSRF-Token") or ""
            if not hmac.compare_digest(sent.encode("utf-8"), actor["csrf"].encode("utf-8")):
                raise ApiError(403, "csrf", "the X-CSRF-Token header is missing or wrong")
        roles, fn, groups = matched
        if actor["role"] not in roles:
            raise forbidden()
        body = self.json_body(raw) if method in ("POST", "PUT", "PATCH") else {}
        ctx = Ctx(actor, body, query)
        status, doc = fn(app, ctx, *groups)
        headers = list(ctx.extra_headers)
        if ctx.clear_cookie:
            headers.append(("Set-Cookie", "session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"))
        app.db.commit()
        if ctx.raw:
            self.send(status, ctx.raw[0], ctx.raw[1], headers)
        else:
            self.send_json(status, doc, headers)

    def cookie(self, token):
        return "session=%s; Path=/; HttpOnly; SameSite=Strict" % token

    def page(self, method, path, query, raw):
        app = self.app
        if path == "/static/app.js":
            if method not in ("GET", "HEAD"):
                raise ApiError(405, "method_not_allowed", "GET only")
            self.send(200, "application/javascript; charset=utf-8", pages.APP_JS.encode("utf-8"))
            return
        if method not in ("GET", "HEAD"):
            raise ApiError(405, "method_not_allowed", "pages are read with GET")
        if path == "/":
            self.send_html(200, pages.login_page())
            return
        actor = app.actor_from_token(self.session_token())
        known = pages.match_page(path)
        if known is None:
            raise ApiError(404, "not_found", "no such page")
        if actor is None:
            self.send_html(401, pages.login_needed_page())
            return
        name, args = known
        self.send_html(200, pages.render(app, actor, name, args, query))


