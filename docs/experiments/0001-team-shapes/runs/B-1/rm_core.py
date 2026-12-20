"""Operations of the program: validation, scope and storage. Every function takes the database and the user.

A user is a dict {id, name, role, owner_id}. Scope rule: anything out of scope is answered 404.
"""
import datetime
import json
import re
from fractions import Fraction

import rm_billing
import rm_db
from rm_errors import ApiError, bad_field, forbidden, not_found

STAFF = ("owner", "caretaker")
MAX_ID = 2 ** 62
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
MMDD_RE = re.compile(r"[0-9]{2}-[0-9]{2}")
PRICE_RE = re.compile(r"[0-9]{1,12}(\.[0-9]{1,4})?")
SERVICES = ("power", "water")
PERIOD_DAYS = {"power": (1, 62), "water": (28, 62)}
EXAMPLE_NOTE = "This is an example and not an official current price."
EXAMPLE_RATES = [
    ("Example flat rate", "flat", {"flat": {"summer": "5.50", "nonsummer": "4.20"}}),
    ("Example tiered rate", "tiered", {"tier_days": 30, "tiered": {
        "summer": [{"upto": 120, "price": "3.50"}, {"upto": 330, "price": "4.80"}, {"upto": None, "price": "7.00"}],
        "nonsummer": [{"upto": 120, "price": "3.00"}, {"upto": 330, "price": "4.00"}, {"upto": None, "price": "5.50"}]}}),
]


def need(user, *roles):
    if user["role"] not in roles:
        raise forbidden()


# ---- field checks

def only_fields(body, *allowed):
    extra = sorted(set(body) - set(allowed))
    if extra:
        raise ApiError(400, "unknown_field", "Unknown field: %s." % ", ".join(extra)[:200])


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def text_ok(value):
    """A string that can be stored (no lone surrogates)."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def name_field(body, key="name"):
    value = body.get(key)
    if not text_ok(value) or not 1 <= len(value) <= 64 or "\x00" in value:
        raise bad_field("%s must be 1 to 64 characters." % key)
    return value


def password_field(body):
    value = body.get("password")
    if not text_ok(value) or not 8 <= len(value) <= 1024:
        raise bad_field("password must have at least 8 characters.")
    return value


def date_field(body, key):
    value = body.get(key)
    if isinstance(value, str) and DATE_RE.fullmatch(value):
        try:
            datetime.date.fromisoformat(value)
            return value
        except ValueError:
            pass
    raise bad_field("%s must be a date YYYY-MM-DD." % key)


def id_value(value, what):
    if not is_int(value):
        raise bad_field("%s must be a whole number." % what)
    if not 0 < value < MAX_ID:
        raise not_found()
    return value


def digits_field(body):
    value = body.get("digits", 4)
    if not is_int(value) or not 1 <= value <= 8:
        raise bad_field("digits must be 1 to 8.")
    return value


# ---- scope

def property_ids(db, user):
    role = user["role"]
    if role == "owner":
        rows = db.execute("SELECT id FROM properties WHERE owner_id=?", (user["id"],))
    elif role == "caretaker":
        rows = db.execute("SELECT p.id FROM properties p JOIN assignments a ON a.property_id=p.id "
                          "WHERE a.caretaker_id=? AND p.owner_id=?", (user["id"], user["owner_id"]))
    elif role == "tenant":
        rows = db.execute("SELECT u.property_id FROM tenants t JOIN units u ON u.id=t.unit_id WHERE t.account_id=?",
                          (user["id"],))
    else:
        return set()
    return {r[0] for r in rows}


def get_property(db, user, property_id):
    if property_id not in property_ids(db, user):
        raise not_found()
    return db.execute("SELECT * FROM properties WHERE id=?", (property_id,)).fetchone()


def own_tenant(db, user):
    return db.execute("SELECT * FROM tenants WHERE account_id=?", (user["id"],)).fetchone()


def get_tenant(db, user, tenant_id):
    row = db.execute("SELECT t.*, u.property_id FROM tenants t JOIN units u ON u.id=t.unit_id WHERE t.id=?",
                     (tenant_id,)).fetchone()
    if not row or row["property_id"] not in property_ids(db, user):
        raise not_found()
    if user["role"] == "tenant" and row["account_id"] != user["id"]:
        raise not_found()
    return row


def get_period(db, user, period_id):
    row = db.execute("SELECT * FROM periods WHERE id=?", (period_id,)).fetchone()
    if not row or row["property_id"] not in property_ids(db, user):
        raise not_found()
    return row


def log(db, user, action, target, property_id=None):
    rm_db.audit(db, user["name"], action, target, user["owner_id"], property_id)


# ---- accounts

def check_name_free(db, name):
    if db.execute("SELECT 1 FROM accounts WHERE name=?", (name,)).fetchone():
        raise ApiError(409, "name_taken", "That name is taken.")


def create_owner(db, user, body):
    need(user, "admin")
    only_fields(body, "name", "password")
    name, password = name_field(body), password_field(body)
    check_name_free(db, name)
    new_id = rm_db.add_account(db, name, password, "owner")
    rm_db.audit(db, user["name"], "owner_create", "owner:%d" % new_id, new_id)
    return {"id": new_id, "name": name}


def list_owners(db, user):
    need(user, "admin")
    return [dict(r) for r in db.execute("SELECT id, name FROM accounts WHERE role='owner' ORDER BY id")]


def create_caretaker(db, user, body):
    need(user, "owner")
    only_fields(body, "name", "password")
    name, password = name_field(body), password_field(body)
    check_name_free(db, name)
    new_id = rm_db.add_account(db, name, password, "caretaker", user["id"])
    log(db, user, "caretaker_create", "caretaker:%d" % new_id)
    return {"id": new_id, "name": name}


def list_caretakers(db, user):
    need(user, "owner")
    return [dict(r) for r in db.execute("SELECT id, name FROM accounts WHERE role='caretaker' AND owner_id=? ORDER BY id",
                                        (user["id"],))]


def assign_caretaker(db, user, caretaker_id, body):
    need(user, "owner")
    if not db.execute("SELECT 1 FROM accounts WHERE id=? AND role='caretaker' AND owner_id=?",
                      (caretaker_id, user["id"])).fetchone():
        raise not_found()
    only_fields(body, "property_ids")
    wanted = body.get("property_ids")
    if not isinstance(wanted, list):
        raise bad_field("property_ids must be a list.")
    mine = property_ids(db, user)
    for pid in wanted:
        if id_value(pid, "property id") not in mine:
            raise not_found()
    db.execute("DELETE FROM assignments WHERE caretaker_id=?", (caretaker_id,))
    for pid in sorted(set(wanted)):
        db.execute("INSERT INTO assignments VALUES(?,?)", (caretaker_id, pid))
    log(db, user, "caretaker_assign", "caretaker:%d" % caretaker_id)
    return {"id": caretaker_id, "property_ids": sorted(set(wanted))}


# ---- properties, suites, meters

def property_json(row):
    return {"id": row["id"], "name": row["name"], "rate_kind": row["rate_kind"]}


def list_properties(db, user):
    need(user, "owner", "caretaker", "tenant")
    ids = property_ids(db, user)
    return [property_json(r) for r in db.execute("SELECT * FROM properties ORDER BY id") if r["id"] in ids]


def create_property(db, user, body):
    need(user, "owner")
    name = name_field(body)
    new_id = db.execute("INSERT INTO properties(name, owner_id) VALUES(?,?)", (name, user["id"])).lastrowid
    for rate_name, kind, numbers in EXAMPLE_RATES:
        stored = dict(numbers, summer_start="06-01", summer_end="09-30")
        db.execute("INSERT INTO rates(property_id, name, service, kind, body, example) VALUES(?,?,'power',?,?,1)",
                   (new_id, rate_name, kind, json.dumps(stored)))
    log(db, user, "property_create", "property:%d" % new_id, new_id)
    return {"id": new_id, "name": name, "rate_kind": "flat"}


def update_property(db, user, property_id, body):
    need(user, *STAFF)
    row = get_property(db, user, property_id)
    only_fields(body, "name", "rate_kind")
    if not body:
        raise bad_field("Give name or rate_kind.")
    name = name_field(body) if "name" in body else row["name"]
    kind = body.get("rate_kind", row["rate_kind"])
    if kind not in ("flat", "tiered"):
        raise bad_field("rate_kind must be flat or tiered.")
    db.execute("UPDATE properties SET name=?, rate_kind=? WHERE id=?", (name, kind, property_id))
    log(db, user, "property_update", "property:%d" % property_id, property_id)
    return {"id": property_id, "name": name, "rate_kind": kind}


def meter_json(row):
    return {k: row[k] for k in ("id", "property_id", "unit_id", "name", "service", "kind", "digits")}


def create_unit(db, user, property_id, body):
    need(user, *STAFF)
    get_property(db, user, property_id)
    name, digits = name_field(body), digits_field(body)
    if body.get("service", "power") != "power":
        raise bad_field("A suite has a power meter; water has common meters only.")
    unit_id = db.execute("INSERT INTO units(property_id, name) VALUES(?,?)", (property_id, name)).lastrowid
    meter_id = db.execute("INSERT INTO meters(property_id, unit_id, name, service, kind, digits) "
                          "VALUES(?,?,?,'power','unit',?)", (property_id, unit_id, name, digits)).lastrowid
    log(db, user, "unit_create", "unit:%d" % unit_id, property_id)
    return {"id": unit_id, "property_id": property_id, "name": name, "meter_id": meter_id}


def create_meter(db, user, property_id, body):
    need(user, *STAFF)
    get_property(db, user, property_id)
    name, digits = name_field(body), digits_field(body)
    service = body.get("service", "power")
    if service not in SERVICES:
        raise bad_field("service must be power or water.")
    if service == "water" and body.get("kind", "common") != "common":
        raise bad_field("A water meter is a common meter.")
    meter_id = db.execute("INSERT INTO meters(property_id, name, service, kind, digits) VALUES(?,?,?,'common',?)",
                          (property_id, name, service, digits)).lastrowid
    log(db, user, "meter_create", "meter:%d" % meter_id, property_id)
    return meter_json(db.execute("SELECT * FROM meters WHERE id=?", (meter_id,)).fetchone())


def list_meters(db, user, property_id):
    need(user, *STAFF)
    get_property(db, user, property_id)
    return [meter_json(r) for r in db.execute("SELECT * FROM meters WHERE property_id=? ORDER BY id", (property_id,))]


def list_units(db, property_id):
    return db.execute("SELECT * FROM units WHERE property_id=? ORDER BY id", (property_id,)).fetchall()


# ---- tenants

MAX_MONEY = 10 ** 12
LAW_NOTE = "請以最新法規為準"
DEFAULT_MAX_PRICE = "6.00"


def money_field(body, key, default=None, least=0):
    value = body.get(key, default)
    if not is_int(value) or not least <= value <= MAX_MONEY:
        raise bad_field("%s must be a whole number of yuan, %d or more." % (key, least))
    return value


def warning(code, message):
    return {"code": code, "message": "%s %s" % (message, LAW_NOTE)}


def max_price(db, owner_id):
    row = db.execute("SELECT power_max_price FROM settings WHERE owner_id=?", (owner_id,)).fetchone()
    return row[0] if row else DEFAULT_MAX_PRICE


def rate_warnings(db, owner_id, rate):
    """price_above_cap for a power rate (a rate_json dict) with a price above the owner's setting."""
    if rate["service"] != "power":
        return []
    if rate["kind"] == "flat":
        prices = list(rate["flat"].values())
    else:
        prices = [tier["price"] for tiers in rate["tiered"].values() for tier in tiers]
    cap = max_price(db, owner_id)
    if max(map(Fraction, prices)) <= Fraction(cap):
        return []
    return [warning("price_above_cap", "The rate %s has a price above the maximum of %s." % (rate["name"], cap))]


def tenant_warnings(tenant):
    if tenant["deposit"] <= 2 * tenant["monthly_rent"]:
        return []
    return [warning("deposit_above_two_months", "The deposit is more than two months of rent.")]


def check_contract(db, unit_id, move_in, move_out, contract_end, skip_id=None):
    """Refuse days in the suite that another tenant of it already has."""
    last = move_out or contract_end or "9999-12-31"
    if db.execute("SELECT 1 FROM tenants WHERE unit_id=? AND id IS NOT ? AND move_in<=? "
                  "AND COALESCE(move_out, contract_end, '9999-12-31')>=?", (unit_id, skip_id, last, move_in)).fetchone():
        raise ApiError(409, "contract_overlap", "Another contract of this suite covers some of these days.")


def check_move_out(move_out, move_in, contract_end):
    if move_out and move_out < move_in:
        raise bad_field("move_out must not be before move_in.")
    if move_out and contract_end and move_out > contract_end:
        raise bad_field("move_out must not be after contract_end.")


def tenant_json(db, tenant_id):
    r = db.execute("SELECT t.*, a.name AS login FROM tenants t JOIN accounts a ON a.id=t.account_id WHERE t.id=?",
                   (tenant_id,)).fetchone()
    return {"id": r["id"], "name": r["name"], "unit_id": r["unit_id"], "move_in": r["move_in"],
            "move_out": r["move_out"], "contact": r["contact"], "contract_end": r["contract_end"],
            "monthly_rent": r["monthly_rent"], "due_day": r["due_day"], "deposit": r["deposit"],
            "account": {"name": r["login"]}}


def create_tenant(db, user, body):
    need(user, *STAFF)
    only_fields(body, "name", "unit_id", "move_in", "move_out", "account", "contact", "contract_end",
                "monthly_rent", "due_day", "deposit")
    account = body.get("account")
    if isinstance(account, dict):
        only_fields(account, "name", "password")
    unit_id = id_value(body.get("unit_id"), "unit_id")
    unit = db.execute("SELECT * FROM units WHERE id=?", (unit_id,)).fetchone()
    if not unit or unit["property_id"] not in property_ids(db, user):
        raise not_found()
    name = name_field(body)
    move_in = date_field(body, "move_in")
    move_out = date_field(body, "move_out") if body.get("move_out") is not None else None
    contract_end = date_field(body, "contract_end") if body.get("contract_end") is not None else None
    if contract_end and contract_end < move_in:
        raise bad_field("contract_end must not be before move_in.")
    check_move_out(move_out, move_in, contract_end)
    contact = body.get("contact")
    contact = "" if contact is None else contact
    if not text_ok(contact) or len(contact) > 100 or "\x00" in contact:
        raise bad_field("contact is up to 100 characters.")
    rent, deposit = money_field(body, "monthly_rent", 0), money_field(body, "deposit", 0)
    due_day = body.get("due_day", 1)
    if not is_int(due_day) or not 1 <= due_day <= 28:
        raise bad_field("due_day must be 1 to 28.")
    if not isinstance(account, dict):
        raise bad_field("account must be {name, password}.")
    login, password = name_field(account), password_field(account)
    check_name_free(db, login)
    check_contract(db, unit_id, move_in, move_out, contract_end)
    account_id = rm_db.add_account(db, login, password, "tenant", user["owner_id"])
    tenant_id = db.execute("INSERT INTO tenants(name, unit_id, move_in, move_out, account_id, contact, contract_end, "
                           "monthly_rent, due_day, deposit) VALUES(?,?,?,?,?,?,?,?,?,?)",
                           (name, unit_id, move_in, move_out, account_id, contact, contract_end, rent, due_day,
                            deposit)).lastrowid
    log(db, user, "tenant_create", "tenant:%d" % tenant_id, unit["property_id"])
    out = tenant_json(db, tenant_id)
    out["warnings"] = tenant_warnings(out)
    return out


def update_tenant(db, user, tenant_id, body):
    need(user, *STAFF)
    row = get_tenant(db, user, tenant_id)
    only_fields(body, "move_out")
    if "move_out" not in body:
        raise bad_field("Give move_out.")
    move_out = date_field(body, "move_out") if body["move_out"] is not None else None
    check_move_out(move_out, row["move_in"], row["contract_end"])
    old_last = row["move_out"] or row["contract_end"] or "9999-12-31"
    if (move_out or row["contract_end"] or "9999-12-31") > old_last:  # only a longer stay can collide
        check_contract(db, row["unit_id"], row["move_in"], move_out, row["contract_end"], tenant_id)
    db.execute("UPDATE tenants SET move_out=? WHERE id=?", (move_out, tenant_id))
    log(db, user, "tenant_update", "tenant:%d" % tenant_id, row["property_id"])
    out = tenant_json(db, tenant_id)
    out["warnings"] = tenant_warnings(out)
    return out


def list_tenants(db, user):
    need(user, "owner", "caretaker", "tenant")
    if user["role"] == "tenant":
        return [tenant_json(db, own_tenant(db, user)["id"])]
    ids = property_ids(db, user)
    rows = db.execute("SELECT t.id, u.property_id FROM tenants t JOIN units u ON u.id=t.unit_id ORDER BY t.id").fetchall()
    return [tenant_json(db, r["id"]) for r in rows if r["property_id"] in ids]


def property_tenants(db, property_id):
    return db.execute("SELECT t.* FROM tenants t JOIN units u ON u.id=t.unit_id WHERE u.property_id=? ORDER BY t.id",
                      (property_id,)).fetchall()


# ---- rates

def bad_rate(message):
    return ApiError(400, "bad_rate", message)


def price(value):
    if not isinstance(value, str) or not PRICE_RE.fullmatch(value):
        raise bad_rate("A price is a decimal string of 0 or more with at most 4 decimals.")
    return value


def tier_list(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 100:
        raise bad_rate("A tiered list has at least one tier.")
    out, previous = [], 0
    for i, tier in enumerate(value):
        if not isinstance(tier, dict) or set(tier) != {"upto", "price"}:
            raise bad_rate("A tier is {upto, price}.")
        upto = tier["upto"]
        if i == len(value) - 1:
            if upto is not None:
                raise bad_rate("The last upto is null.")
        else:
            if not is_int(upto) or not previous < upto <= 10 ** 12:
                raise bad_rate("The upto values are whole numbers above 0 that rise.")
            previous = upto
        out.append({"upto": upto, "price": price(tier["price"])})
    return out


def mmdd(body, key, default):
    value = body.get(key, default)
    if isinstance(value, str) and MMDD_RE.fullmatch(value):
        try:
            datetime.date(2000, int(value[:2]), int(value[3:]))
            return value
        except ValueError:
            pass
    raise bad_rate("%s must be MM-DD." % key)


def parse_rate(body):
    kind, service = body.get("kind"), body.get("service")
    if kind not in ("flat", "tiered"):
        raise bad_rate("kind must be flat or tiered.")
    if service not in ("power", "water"):
        raise bad_rate("service must be power or water.")
    if service == "water" and kind != "flat":
        raise bad_rate("Water rates are flat.")
    if set(body) - {"name", "service", "kind", "summer_start", "summer_end", "tier_days", kind}:
        raise bad_rate("Unknown field in the rate.")
    name = body.get("name")
    if not text_ok(name) or not 1 <= len(name) <= 64 or "\x00" in name:
        raise bad_rate("name must be 1 to 64 characters.")
    stored = {"summer_start": mmdd(body, "summer_start", "06-01"), "summer_end": mmdd(body, "summer_end", "09-30")}
    if stored["summer_start"] > stored["summer_end"]:
        raise bad_rate("summer_start must not be after summer_end.")
    numbers = body.get(kind)
    if not isinstance(numbers, dict) or set(numbers) != {"summer", "nonsummer"}:
        raise bad_rate("%s must be {summer, nonsummer}." % kind)
    if kind == "flat":
        stored["flat"] = {k: price(numbers[k]) for k in ("summer", "nonsummer")}
    else:
        tier_days = body.get("tier_days", 30)
        if not is_int(tier_days) or not 1 <= tier_days <= 3660:
            raise bad_rate("tier_days must be a whole number of days.")
        stored["tier_days"] = tier_days
        stored["tiered"] = {k: tier_list(numbers[k]) for k in ("summer", "nonsummer")}
    return name, service, kind, stored


def rate_json(row):
    out = {"id": row["id"], "name": row["name"], "service": row["service"], "kind": row["kind"],
           "example": bool(row["example"])}
    out.update(json.loads(row["body"]))
    if row["example"]:
        out["note"] = EXAMPLE_NOTE
    return out


def list_rates(db, user, property_id):
    need(user, *STAFF)
    prop = get_property(db, user, property_id)
    rows = db.execute("SELECT * FROM rates WHERE property_id=? ORDER BY id", (property_id,)).fetchall()
    return [rate_json(r) for r in sorted(rows, key=lambda r: (r["kind"] != prop["rate_kind"], r["id"]))]


def create_rate(db, user, property_id, body):
    need(user, *STAFF)
    prop = get_property(db, user, property_id)
    name, service, kind, stored = parse_rate(body)
    rate_id = db.execute("INSERT INTO rates(property_id, name, service, kind, body) VALUES(?,?,?,?,?)",
                         (property_id, name, service, kind, json.dumps(stored))).lastrowid
    log(db, user, "rate_create", "rate:%d" % rate_id, property_id)
    out = rate_json(db.execute("SELECT * FROM rates WHERE id=?", (rate_id,)).fetchone())
    out["warnings"] = rate_warnings(db, prop["owner_id"], out)
    return out


# ---- periods and bills

def compute_bill(db, period):
    """The stored bill of a settled period; for a draft, worked out now."""
    if period["status"] == "settled":
        return json.loads(db.execute("SELECT bill FROM revisions WHERE period_id=? AND revision=?",
                                     (period["id"], period["revision"])).fetchone()[0])
    rate = rate_json(db.execute("SELECT * FROM rates WHERE id=?", (period["rate_id"],)).fetchone())
    readings = {r["meter_id"]: r for r in db.execute("SELECT * FROM readings WHERE period_id=?", (period["id"],))}
    meters = [m for m in db.execute("SELECT * FROM meters WHERE property_id=?", (period["property_id"],))
              if m["id"] in readings]
    return rm_billing.make_bill(period, rate, meters, readings, property_tenants(db, period["property_id"]))


def check_rate(db, prop, service, rate_id):
    rate_id = id_value(rate_id, "rate_id")
    rate = db.execute("SELECT * FROM rates WHERE id=? AND property_id=?", (rate_id, prop["id"])).fetchone()
    if not rate:
        raise not_found()
    if rate["service"] != service or (service == "power" and rate["kind"] != prop["rate_kind"]):
        raise ApiError(422, "rate_kind_mismatch",
                       "A %s period of this property needs a %s %s rate."
                       % (service, prop["rate_kind"] if service == "power" else "flat", service))
    return rate_id


def parse_readings(db, user, property_id, service, raw):
    """Check the readings against the meters of the property; returns {meter_id: reading}."""
    if not isinstance(raw, list):
        raise bad_field("readings must be a list.")
    meters = {m["id"]: m for m in db.execute("SELECT * FROM meters WHERE property_id=? AND service=?",
                                             (property_id, service))}
    scope = property_ids(db, user)
    out = {}
    for item in raw:
        if not isinstance(item, dict):
            raise bad_field("A reading is an object.")
        only_fields(item, "meter_id", "start", "end", "rollover", "replaced")
        meter_id = id_value(item.get("meter_id"), "meter_id")
        if meter_id not in meters:
            other = db.execute("SELECT property_id FROM meters WHERE id=?", (meter_id,)).fetchone()
            if not other or other["property_id"] not in scope:
                raise not_found()
            raise ApiError(422, "unknown_meter", "Meter %d is not a %s meter of this property." % (meter_id, service))
        if meter_id in out:
            raise bad_field("Meter %s has two readings." % meters[meter_id]["name"])
        rollover = item.get("rollover")
        rollover = False if rollover is None else rollover
        replaced = item.get("replaced")
        if not isinstance(rollover, bool):
            raise bad_field("rollover must be true or false.")
        if replaced is not None and (not isinstance(replaced, dict) or set(replaced) != {"old_end", "new_start"}):
            raise bad_field("replaced must be {old_end, new_start}.")
        if replaced is not None and rollover:
            raise bad_field("A reading cannot be both a rollover and a replacement.")
        values = [item.get("start"), item.get("end")]
        if replaced is not None:
            values += [replaced["old_end"], replaced["new_start"]]
        if not all(is_int(v) for v in values):
            raise bad_field("Meter %s: readings are whole numbers." % meters[meter_id]["name"])
        reading = {"start": values[0], "end": values[1], "rollover": rollover,
                   "old_end": replaced["old_end"] if replaced else None,
                   "new_start": replaced["new_start"] if replaced else None}
        rm_billing.quantity(meters[meter_id]["name"], meters[meter_id]["digits"], reading)
        out[meter_id] = reading
    for meter_id in sorted(meters):
        if meter_id not in out:
            raise ApiError(422, "missing_reading", "Meter %s has no reading." % meters[meter_id]["name"])
    return out


def store_readings(db, period_id, readings):
    db.execute("DELETE FROM readings WHERE period_id=?", (period_id,))
    for meter_id, r in readings.items():
        db.execute("INSERT INTO readings VALUES(?,?,?,?,?,?,?)",
                   (period_id, meter_id, r["start"], r["end"], int(r["rollover"]), r["old_end"], r["new_start"]))


def period_result(db, period_id):
    period = db.execute("SELECT * FROM periods WHERE id=?", (period_id,)).fetchone()
    return {"id": period_id, "status": period["status"], "revision": period["revision"],
            "bill": compute_bill(db, period)}


def create_period(db, user, property_id, body):
    need(user, *STAFF)
    prop = get_property(db, user, property_id)
    only_fields(body, "service", "start", "end", "rate_id", "readings")
    service = body.get("service", "power")
    if service not in SERVICES:
        raise bad_field("service must be power or water.")
    start, end = date_field(body, "start"), date_field(body, "end")
    low, high = PERIOD_DAYS[service]
    if not low <= (rm_billing.day(end) - rm_billing.day(start)).days + 1 <= high:
        raise ApiError(400, "bad_period", "A %s period is %d to %d days long." % (service, low, high))
    rate_id = check_rate(db, prop, service, body.get("rate_id"))
    readings = parse_readings(db, user, property_id, service, body.get("readings"))
    if db.execute('SELECT 1 FROM periods WHERE property_id=? AND service=? AND start<=? AND "end">=?',
                  (property_id, service, end, start)).fetchone():
        raise ApiError(409, "period_overlap", "The period overlaps another one of this property.")
    period_id = db.execute('INSERT INTO periods(property_id, service, start, "end", rate_id) VALUES(?,?,?,?,?)',
                           (property_id, service, start, end, rate_id)).lastrowid
    store_readings(db, period_id, readings)
    log(db, user, "period_create", "period:%d" % period_id, property_id)
    out = period_result(db, period_id)
    out["warnings"] = period_warnings(db, prop, rate_id)
    return out


def period_warnings(db, prop, rate_id):
    rate = rate_json(db.execute("SELECT * FROM rates WHERE id=?", (rate_id,)).fetchone())
    return rate_warnings(db, prop["owner_id"], rate)


def need_draft(period):
    if period["status"] == "settled":
        raise ApiError(409, "period_settled", "The period is settled.")


def change_readings(db, user, period, body):
    """Store new readings (and perhaps another rate) for a period; returns the property id."""
    prop = get_property(db, user, period["property_id"])
    rate_id = period["rate_id"]
    if body.get("rate_id") is not None:
        rate_id = check_rate(db, prop, period["service"], body["rate_id"])
    readings = parse_readings(db, user, prop["id"], period["service"], body.get("readings"))
    db.execute("UPDATE periods SET rate_id=? WHERE id=?", (rate_id, period["id"]))
    store_readings(db, period["id"], readings)
    return prop["id"]


def add_revision(db, user, period_id, reason):
    """Work the bill out from the current data and keep it as the period's current revision."""
    period = db.execute("SELECT * FROM periods WHERE id=?", (period_id,)).fetchone()
    bill = compute_bill(db, dict(period, status="draft"))
    bill["status"] = "settled"
    db.execute("INSERT INTO revisions VALUES(?,?,?,?,?,?,?)",
               (period_id, period["revision"], reason, bill["total"], rm_db.now(), user["name"], json.dumps(bill)))
    db.execute("UPDATE periods SET status='settled' WHERE id=?", (period_id,))


def settle_period(db, user, period_id, body):
    need(user, *STAFF)
    period = get_period(db, user, period_id)
    only_fields(body)
    need_draft(period)
    add_revision(db, user, period_id, "settled")
    log(db, user, "period_settle", "period:%d" % period_id, period["property_id"])
    return period_result(db, period_id)


def amend_period(db, user, period_id, body):
    need(user, "owner")
    period = get_period(db, user, period_id)
    only_fields(body, "reason", "readings", "rate_id")
    if period["status"] != "settled":
        raise ApiError(409, "period_not_settled", "Only a settled period can be amended.")
    reason = body.get("reason")
    if not text_ok(reason) or not reason.strip():
        raise ApiError(400, "reason_required", "Give a reason for the change.")
    if len(reason) > 500:
        raise bad_field("reason is up to 500 characters.")
    property_id = change_readings(db, user, period, body)
    db.execute("UPDATE periods SET revision=revision+1 WHERE id=?", (period_id,))
    add_revision(db, user, period_id, reason)
    log(db, user, "period_amend", "period:%d" % period_id, property_id)
    return period_result(db, period_id)


def list_revisions(db, user, period_id):
    need(user, *STAFF)
    get_period(db, user, period_id)
    return [dict(r) for r in db.execute("SELECT revision, reason, total, time, actor FROM revisions "
                                        "WHERE period_id=? ORDER BY revision", (period_id,))]


def update_period(db, user, period_id, body):
    need(user, *STAFF)
    period = get_period(db, user, period_id)
    need_draft(period)
    only_fields(body, "readings", "rate_id")
    property_id = change_readings(db, user, period, body)
    log(db, user, "period_update", "period:%d" % period_id, property_id)
    return period_result(db, period_id)


def delete_period(db, user, period_id):
    need(user, *STAFF)
    period = get_period(db, user, period_id)
    need_draft(period)
    db.execute("DELETE FROM readings WHERE period_id=?", (period_id,))
    db.execute("DELETE FROM periods WHERE id=?", (period_id,))
    log(db, user, "period_delete", "period:%d" % period_id, period["property_id"])
    return {"id": period_id, "deleted": True}


def period_detail(db, user, period_id):
    need(user, *STAFF)
    period = get_period(db, user, period_id)
    out = {k: period[k] for k in ("id", "property_id", "service", "start", "end", "status", "revision", "rate_id")}
    out["readings"] = []
    for r in db.execute("SELECT * FROM readings WHERE period_id=? ORDER BY meter_id", (period_id,)):
        item = {"meter_id": r["meter_id"], "start": r["start"], "end": r["end"], "rollover": bool(r["rollover"])}
        if r["old_end"] is not None:
            item["replaced"] = {"old_end": r["old_end"], "new_start": r["new_start"]}
        out["readings"].append(item)
    return out


def share_of(bill, tenant_id):
    for entry in bill["tenants"]:
        if entry["tenant_id"] == tenant_id:
            return entry
    return None


def bill_for(db, user, period_id):
    """The owner's bill, or the tenant's view of it (404 without a share)."""
    need(user, "owner", "caretaker", "tenant")
    bill = compute_bill(db, get_period(db, user, period_id))
    if user["role"] != "tenant":
        return bill
    entry = share_of(bill, own_tenant(db, user)["id"])
    if not entry:
        raise not_found()
    out = {k: bill[k] for k in ("period_id", "revision", "status", "service", "start", "end", "days")}
    out["tenant"] = entry
    return out


def period_summary(period, total):
    out = {k: period[k] for k in ("id", "property_id", "service", "start", "end", "status", "revision")}
    out["total"] = total
    return out


def list_periods(db, user, property_id=None, service=None):
    need(user, "owner", "caretaker", "tenant")
    ids = property_ids(db, user)
    if property_id is not None:
        if property_id not in ids:
            raise not_found()
        ids = {property_id}
    tenant_id = own_tenant(db, user)["id"] if user["role"] == "tenant" else None
    out = []
    for period in db.execute("SELECT * FROM periods ORDER BY start, id").fetchall():
        if period["property_id"] not in ids or (service is not None and period["service"] != service):
            continue
        bill = compute_bill(db, period)
        if tenant_id is None:
            out.append(period_summary(period, bill["total"]))
        else:
            entry = share_of(bill, tenant_id)
            if entry:
                out.append(period_summary(period, entry["total"]))
    return out


def statements(db, user, tenant_id, service=None):
    need(user, "owner", "caretaker", "tenant")
    tenant = get_tenant(db, user, tenant_id)
    out = []
    for period in db.execute('SELECT * FROM periods WHERE property_id=? ORDER BY start, service, id',
                             (tenant["property_id"],)).fetchall():
        if service is not None and period["service"] != service:
            continue
        entry = share_of(compute_bill(db, period), tenant_id)
        if entry:
            out.append({"period_id": period["id"], "service": period["service"], "start": period["start"],
                        "end": period["end"], "status": period["status"], "total": entry["total"]})
    return out


def receipt(db, user, period_id, tenant_id):
    """(bill, tenant entry) for one receipt, within scope."""
    need(user, "owner", "caretaker", "tenant")
    period = get_period(db, user, period_id)
    get_tenant(db, user, tenant_id)
    bill = compute_bill(db, period)
    entry = share_of(bill, tenant_id)
    if not entry:
        raise not_found()
    return bill, entry


# ---- CSV, text, audit

def csv_text(value):
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):  # numbers are never touched
        value = "'" + value
    value = str(value)
    if any(c in value for c in ',"\r\n'):
        value = '"' + value.replace('"', '""') + '"'
    return value


def csv_lines(rows):
    return "".join(",".join(csv_text(v) for v in row) + "\r\n" for row in rows)


def bill_csv(bill):
    """CSV of an owner's bill, or of a tenant's view of one."""
    rows = [("tenant_id", "tenant", "meter_id", "meter_kind", "qty_summer", "qty_nonsummer", "amount")]
    owner = "tenants" in bill
    for entry in (bill["tenants"] if owner else [bill["tenant"]]):
        for line in entry["lines"]:
            rows.append((entry["tenant_id"], entry["name"], line["meter_id"], line["kind"], line["qty_summer"],
                         line["qty_nonsummer"], line["amount"]))
    if owner:
        rows.append(("", "(landlord)", "", "", "", "", bill["landlord_absorbed"]))
    return csv_lines(rows)


def report_text(bill):
    lines = ["period %d %s %s %s revision %d %s" % (bill["period_id"], bill["service"], bill["start"], bill["end"],
                                                    bill["revision"], bill["status"])]
    lines += ["%s: %d" % (" ".join(t["name"].splitlines()), t["total"]) for t in bill["tenants"]]
    lines += ["landlord: %d" % bill["landlord_absorbed"], "total: %d" % bill["total"]]
    return "".join(line + "\n" for line in lines)


def audit_log(db, user):
    need(user, "admin", "owner", "caretaker")
    rows = db.execute("SELECT * FROM audit ORDER BY id").fetchall()
    if user["role"] == "owner":
        rows = [r for r in rows if r["owner_id"] == user["id"]]
    elif user["role"] == "caretaker":
        ids = property_ids(db, user)
        rows = [r for r in rows if r["owner_id"] == user["owner_id"]
                and (r["property_id"] in ids or r["actor"] == user["name"])]
    return [{k: r[k] for k in ("id", "time", "actor", "action", "target")} for r in rows]
