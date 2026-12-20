"""SQLite storage, password hashing and the clock."""
import datetime
import hashlib
import hmac
import os
import re
import sqlite3

ITERATIONS = 200_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
  role TEXT NOT NULL, salt BLOB NOT NULL, hash BLOB NOT NULL, owner_id INTEGER);
CREATE TABLE IF NOT EXISTS properties(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
  owner_id INTEGER NOT NULL, rate_kind TEXT NOT NULL DEFAULT 'flat');
CREATE TABLE IF NOT EXISTS assignments(caretaker_id INTEGER NOT NULL, property_id INTEGER NOT NULL,
  PRIMARY KEY(caretaker_id, property_id));
CREATE TABLE IF NOT EXISTS units(id INTEGER PRIMARY KEY AUTOINCREMENT, property_id INTEGER NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meters(id INTEGER PRIMARY KEY AUTOINCREMENT, property_id INTEGER NOT NULL, unit_id INTEGER,
  name TEXT NOT NULL, service TEXT NOT NULL, kind TEXT NOT NULL, digits INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tenants(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, unit_id INTEGER NOT NULL,
  move_in TEXT NOT NULL, move_out TEXT, account_id INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS rates(id INTEGER PRIMARY KEY AUTOINCREMENT, property_id INTEGER NOT NULL, name TEXT NOT NULL,
  service TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, example INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS periods(id INTEGER PRIMARY KEY AUTOINCREMENT, property_id INTEGER NOT NULL,
  service TEXT NOT NULL, start TEXT NOT NULL, "end" TEXT NOT NULL, rate_id INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS readings(period_id INTEGER NOT NULL, meter_id INTEGER NOT NULL, start INTEGER NOT NULL,
  "end" INTEGER NOT NULL, rollover INTEGER NOT NULL, old_end INTEGER, new_start INTEGER, PRIMARY KEY(period_id, meter_id));
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT NOT NULL, actor TEXT NOT NULL,
  action TEXT NOT NULL, target TEXT NOT NULL, owner_id INTEGER, property_id INTEGER);
CREATE TABLE IF NOT EXISTS revisions(period_id INTEGER NOT NULL, revision INTEGER NOT NULL, reason TEXT NOT NULL,
  total INTEGER NOT NULL, time TEXT NOT NULL, actor TEXT NOT NULL, bill TEXT NOT NULL,
  PRIMARY KEY(period_id, revision));
CREATE TABLE IF NOT EXISTS fees(id INTEGER PRIMARY KEY AUTOINCREMENT, property_id INTEGER NOT NULL, name TEXT NOT NULL,
  amount INTEGER NOT NULL, mode TEXT NOT NULL, from_month TEXT NOT NULL, to_month TEXT);
CREATE TABLE IF NOT EXISTS invoices(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id INTEGER NOT NULL,
  month TEXT NOT NULL, lines TEXT NOT NULL, total INTEGER NOT NULL, due_date TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1, UNIQUE(tenant_id, month));
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY AUTOINCREMENT, invoice_id INTEGER NOT NULL,
  amount INTEGER NOT NULL, date TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deposit_entries(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id INTEGER NOT NULL,
  type TEXT NOT NULL, amount INTEGER NOT NULL, date TEXT NOT NULL, item TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS checkouts(tenant_id INTEGER PRIMARY KEY, time TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings(owner_id INTEGER PRIMARY KEY, power_max_price TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rules(owner_id INTEGER PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prefs(tenant_id INTEGER PRIMARY KEY, disabled TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY AUTOINCREMENT, tenant_id INTEGER NOT NULL,
  invoice_id INTEGER NOT NULL, kind TEXT NOT NULL, occurrence INTEGER NOT NULL, revision INTEGER NOT NULL,
  created_at TEXT NOT NULL, voided INTEGER NOT NULL DEFAULT 0, content TEXT NOT NULL,
  UNIQUE(invoice_id, kind, occurrence, revision));
CREATE TABLE IF NOT EXISTS inbox(notification_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, notification_id INTEGER NOT NULL,
  status TEXT NOT NULL, attempts INTEGER NOT NULL, next_attempt_at TEXT, last_error TEXT,
  uncounted INTEGER NOT NULL DEFAULT 0);
"""

# columns added after part 1, so that an older database keeps working
NEW_COLUMNS = {"tenants": ["contact TEXT NOT NULL DEFAULT ''", "contract_end TEXT",
                           "monthly_rent INTEGER NOT NULL DEFAULT 0", "due_day INTEGER NOT NULL DEFAULT 1",
                           "deposit INTEGER NOT NULL DEFAULT 0"]}

clock_file = None


def now():
    """UTC time as text; read from --clock-file when one was given."""
    if clock_file:
        try:
            with open(clock_file, encoding="ascii") as f:
                text = f.read().strip()
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z?", text):
                datetime.datetime.fromisoformat(text.rstrip("Z"))
                return text
        except (OSError, ValueError):
            pass
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def moment():
    """now() as an aware UTC datetime."""
    return datetime.datetime.fromisoformat(now().rstrip("Z")).replace(tzinfo=datetime.timezone.utc)


def today():
    return datetime.date.fromisoformat(now()[:10])


def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    return db


def init(path):
    db = connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    for table, columns in NEW_COLUMNS.items():
        have = {r["name"] for r in db.execute("PRAGMA table_info(%s)" % table)}
        for column in columns:
            if column.split()[0] not in have:
                db.execute("ALTER TABLE %s ADD COLUMN %s" % (table, column))
    db.commit()
    db.close()


def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    return salt, hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)


def check_password(password, salt, expected):
    return hmac.compare_digest(hash_password(password, salt)[1], expected)


def add_account(db, name, password, role, owner_id=None):
    salt, digest = hash_password(password)
    new_id = db.execute("INSERT INTO accounts(name, role, salt, hash, owner_id) VALUES(?,?,?,?,?)",
                        (name, role, salt, digest, owner_id)).lastrowid
    if role == "owner":
        db.execute("UPDATE accounts SET owner_id=? WHERE id=?", (new_id, new_id))
    return new_id


def audit(db, actor, action, target, owner_id=None, property_id=None):
    db.execute("INSERT INTO audit(time, actor, action, target, owner_id, property_id) VALUES(?,?,?,?,?,?)",
               (now(), actor, action, target, owner_id, property_id))
