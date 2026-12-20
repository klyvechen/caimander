"""Bill arithmetic of roommeter: exact (Fraction) quantities, charges and the whole-yuan split.

Everything here is pure: no database, no HTTP. roommeter.py feeds it plain dicts.
"""
import math
from datetime import date, timedelta
from fractions import Fraction


def round_half_up(x):
    """A non-negative Fraction to a whole number, halves going up."""
    return math.floor(Fraction(x) + Fraction(1, 2))


def fmt2(x):
    """A non-negative Fraction as a string with two decimals, rounded half up."""
    n = math.floor(Fraction(x) * 100 + Fraction(1, 2))
    return "%d.%02d" % (n // 100, n % 100)


def parse_mmdd(s):
    return int(s[:2]), int(s[3:5])


def is_summer(d, summer_start, summer_end):
    return parse_mmdd(summer_start) <= (d.month, d.day) <= parse_mmdd(summer_end)


def summer_days(start, end, summer_start, summer_end):
    """How many days of start..end (both included) are summer days."""
    count, d = 0, start
    one = timedelta(days=1)
    while d <= end:
        if is_summer(d, summer_start, summer_end):
            count += 1
        d += one
    return count


def overlap_days(a_start, a_end, b_start, b_end):
    """Days shared by two closed date ranges; a_end may be None (open)."""
    lo = max(a_start, b_start)
    hi = b_end if a_end is None else min(a_end, b_end)
    return max(0, (hi - lo).days + 1)


def quantity(reading, digits):
    """The quantity of a (validated) reading."""
    start, end = reading["start"], reading["end"]
    rep = reading.get("replaced")
    if rep:
        return (rep["old_end"] - start) + (end - rep["new_start"])
    if end >= start:
        return end - start
    return end + 10 ** digits - start


def tier_charge(q, days, tiers, tier_days):
    """Charge of quantity q over `days` days with tier limits scaled by days / tier_days."""
    if days == 0 or q <= 0:
        return Fraction(0)
    total, prev = Fraction(0), Fraction(0)
    for tier in tiers:
        price = Fraction(tier["price"])
        if tier["upto"] is None:
            if q > prev:
                total += (q - prev) * price
            break
        limit = Fraction(tier["upto"] * days, tier_days)
        if q > prev:
            total += (min(q, limit) - prev) * price
        prev = limit
    return total


def meter_charge(q, d_summer, d_non, rate):
    """(Qs, Qn, whole-yuan charge) of quantity q over a period with those summer / non-summer days."""
    days = d_summer + d_non
    qs = Fraction(q * d_summer, days)
    qn = Fraction(q * d_non, days)
    if rate["kind"] == "flat":
        nums = rate["flat"]
        exact = qs * Fraction(nums["summer"]) + qn * Fraction(nums["nonsummer"])
    else:
        nums = rate["tiered"]
        exact = (tier_charge(qs, d_summer, nums["summer"], rate["tier_days"])
                 + tier_charge(qn, d_non, nums["nonsummer"], rate["tier_days"]))
    return qs, qn, round_half_up(exact)


def allocate(charge, weights):
    """Split a whole-yuan charge in proportion to weights {id: w>0}: floors, then the left yuan
    one each by largest remainder (ties to the lower id). The shares add up to the charge."""
    total = sum(weights.values())
    if total == 0:
        return {}
    shares, rests = {}, []
    for tid in sorted(weights):
        exact = Fraction(charge * weights[tid], total)
        base = math.floor(exact)
        shares[tid] = base
        rests.append((-(exact - base), tid))
    left = charge - sum(shares.values())
    rests.sort()
    for _, tid in rests[:left]:
        shares[tid] += 1
    return shares


def compute_bill(period, rate, meters, tenants, readings):
    """The owner's bill.

    period: {id, revision, status, service, start, end} (dates as date objects)
    rate: {id, kind, summer_start, summer_end, tier_days, flat|tiered}
    meters: {meter_id: {id, name, kind, unit_id, digits}}
    tenants: [{id, name, unit_id, move_in, move_out}] (dates as date objects), all of the property
    readings: [{meter_id, start, end, rollover?, replaced?}]
    """
    start, end = period["start"], period["end"]
    days = (end - start).days + 1
    ds = summer_days(start, end, rate["summer_start"], rate["summer_end"])
    dn = days - ds
    pdays = {t["id"]: overlap_days(t["move_in"], t["move_out"], start, end) for t in tenants}
    by_id = {t["id"]: t for t in tenants}
    lines = {}
    meters_out = []
    total = landlord = 0
    for r in sorted(readings, key=lambda x: x["meter_id"]):
        m = meters.get(r["meter_id"])
        if m is None:
            continue
        q = quantity(r, m["digits"])
        qs, qn, charge = meter_charge(q, ds, dn, rate)
        if m["kind"] == "unit":
            group = [t for t in tenants if t["unit_id"] == m["unit_id"]]
        else:
            group = tenants
        weights = {t["id"]: pdays[t["id"]] for t in group if pdays[t["id"]] > 0}
        wsum = sum(weights.values())
        shares = allocate(charge, weights)
        absorbed = charge if wsum == 0 else 0
        total += charge
        landlord += absorbed
        meters_out.append({
            "meter_id": m["id"], "name": m["name"], "kind": m["kind"], "usage": fmt2(q),
            "qty_summer": fmt2(qs), "qty_nonsummer": fmt2(qn), "charge": charge,
            "allocations": [{"tenant_id": tid, "amount": shares[tid]} for tid in sorted(shares)],
            "landlord_amount": absorbed,
        })
        for tid in sorted(shares):
            w = weights[tid]
            lines.setdefault(tid, []).append({
                "meter_id": m["id"], "name": m["name"], "kind": m["kind"],
                "qty_summer": fmt2(qs * w / wsum), "qty_nonsummer": fmt2(qn * w / wsum),
                "amount": shares[tid],
            })
    tenants_out = []
    for tid in sorted(lines):
        t = by_id[tid]
        tenants_out.append({"tenant_id": tid, "name": t["name"], "days": pdays[tid], "lines": lines[tid],
                            "total": sum(l["amount"] for l in lines[tid])})
    return {
        "period_id": period["id"], "revision": period["revision"], "status": period["status"],
        "service": period["service"], "start": start.isoformat(), "end": end.isoformat(), "days": days,
        "rate": {"id": rate["id"], "kind": rate["kind"]},
        "meters": meters_out, "tenants": tenants_out, "landlord_absorbed": landlord, "total": total,
    }


def tenant_view(bill, tenant_id):
    """The tenant's view of an owner bill, or None when he has no share in it."""
    for t in bill["tenants"]:
        if t["tenant_id"] == tenant_id:
            view = {k: bill[k] for k in ("period_id", "revision", "status", "service", "start", "end", "days")}
            view["tenant"] = t
            return view
    return None


def safe_cell(v):
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v
    return v


def bill_csv(bill, tenant_id=None):
    """The CSV text (CRLF, RFC 4180 quoting). tenant_id given: that tenant's rows only, no landlord row."""
    import csv
    import io
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["tenant_id", "tenant", "meter_id", "meter_kind", "qty_summer", "qty_nonsummer", "amount"])
    for t in bill["tenants"]:
        if tenant_id is not None and t["tenant_id"] != tenant_id:
            continue
        for l in t["lines"]:
            w.writerow([t["tenant_id"], safe_cell(t["name"]), l["meter_id"], safe_cell(l["kind"]),
                        l["qty_summer"], l["qty_nonsummer"], l["amount"]])
    if tenant_id is None:
        w.writerow(["", "(landlord)", "", "", "", "", bill["landlord_absorbed"]])
    return out.getvalue()


def bill_text(bill):
    out = ["period %d %s %s %s revision %d %s" % (bill["period_id"], bill["service"], bill["start"], bill["end"],
                                                  bill["revision"], bill["status"])]
    for t in bill["tenants"]:
        out.append("%s: %d" % (t["name"], t["total"]))
    out.append("landlord: %d" % bill["landlord_absorbed"])
    out.append("total: %d" % bill["total"])
    return "\n".join(out) + "\n"


def to_date(s):
    return date.fromisoformat(s) if s else None
