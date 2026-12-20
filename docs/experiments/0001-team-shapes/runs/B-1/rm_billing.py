"""The arithmetic of section 5. Pure functions, exact (int and Fraction only, never float)."""
import datetime
from fractions import Fraction

from rm_errors import ApiError


def day(text):
    return datetime.date.fromisoformat(text)


def overlap_days(start, end, lo, hi):
    """Days in both [start, end] and [lo, hi], all ends included; hi None means no end."""
    first = max(start, lo)
    last = end if hi is None else min(end, hi)
    return max(0, (last - first).days + 1)


def last_day(tenant):
    """The last day a tenant lives in the suite (move_out, else contract_end), or None for no end."""
    text = tenant["move_out"] or tenant["contract_end"]
    return day(text) if text else None


def _summer_bound(year, mmdd, is_end):
    month, dom = int(mmdd[:2]), int(mmdd[3:])
    try:
        return datetime.date(year, month, dom)
    except ValueError:  # 02-29 in a year without it
        return datetime.date(year, 2, 28) if is_end else datetime.date(year, 3, 1)


def summer_days(start, end, summer_start, summer_end):
    return sum(overlap_days(start, end, _summer_bound(y, summer_start, False), _summer_bound(y, summer_end, True))
               for y in range(start.year, end.year + 1))


def quantity(meter_name, digits, reading):
    """The whole units used, from a reading dict {start, end, rollover, old_end, new_start}."""
    start, end = reading["start"], reading["end"]
    old_end, new_start = reading["old_end"], reading["new_start"]
    top = 10 ** digits
    replaced = old_end is not None
    for value in (start, end) + ((old_end, new_start) if replaced else ()):
        if not 0 <= value < top:
            raise ApiError(422, "reading_out_of_range",
                           "Meter %s: the reading %d is outside 0 to %d." % (meter_name, value, top - 1))
    if replaced:
        if old_end - start < 0 or end - new_start < 0:
            raise ApiError(422, "reading_decreased",
                           "Meter %s: the replaced meter goes down (start %d, old end %d, new start %d, end %d)."
                           % (meter_name, start, old_end, new_start, end))
        return (old_end - start) + (end - new_start)
    if end >= start:
        if reading["rollover"]:
            raise ApiError(422, "rollover_not_needed",
                           "Meter %s: rollover is marked but the end reading %d is not below the start reading %d."
                           % (meter_name, end, start))
        return end - start
    if reading["rollover"]:
        return end + top - start
    raise ApiError(422, "reading_decreased",
                   "Meter %s: the end reading %d is below the start reading %d. Mark a rollover or a meter replacement."
                   % (meter_name, end, start))


def _tiered(qty, days, tiers, tier_days):
    charge, below = Fraction(0), Fraction(0)
    for tier in tiers:
        if tier["upto"] is None:
            part = max(Fraction(0), qty - below)
        else:
            limit = Fraction(tier["upto"] * days, tier_days)
            part = max(Fraction(0), min(qty, limit) - below)
            below = limit
        charge += part * Fraction(tier["price"])
    return charge


def charge_for(rate, qs, qn, ds, dn):
    """Whole yuan for one meter. rate = {kind, tier_days, flat|tiered}."""
    if rate["kind"] == "flat":
        exact = qs * Fraction(rate["flat"]["summer"]) + qn * Fraction(rate["flat"]["nonsummer"])
    else:
        exact = (_tiered(qs, ds, rate["tiered"]["summer"], rate["tier_days"])
                 + _tiered(qn, dn, rate["tiered"]["nonsummer"], rate["tier_days"]))
    return round_half_up(exact)


def round_half_up(value):
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def two(value):
    hundredths = round_half_up(Fraction(value) * 100)
    return "%d.%02d" % divmod(hundredths, 100)


def split(charge, weights):
    """Largest remainder split of whole yuan. weights: {tenant_id: positive int}."""
    total = sum(weights.values())
    shares = {t: charge * w // total for t, w in weights.items()}
    order = sorted(weights, key=lambda t: (-(charge * weights[t] % total), t))
    for tenant_id in order[:charge - sum(shares.values())]:
        shares[tenant_id] += 1
    return shares


def make_bill(period, rate, meters, readings, tenants):
    """meters: rows with id, name, kind, unit_id, digits; readings: {meter_id: reading};
    tenants: rows with id, name, unit_id, move_in, move_out (of the property)."""
    start, end = day(period["start"]), day(period["end"])
    days = (end - start).days + 1
    ds = summer_days(start, end, rate["summer_start"], rate["summer_end"])
    dn = days - ds
    lived = {}
    for t in tenants:
        n = overlap_days(start, end, day(t["move_in"]), last_day(t))
        if n:
            lived[t["id"]] = (t, n)
    lines = {tenant_id: [] for tenant_id in lived}
    out_meters, total, absorbed = [], 0, 0
    for meter in sorted(meters, key=lambda m: m["id"]):
        q = quantity(meter["name"], meter["digits"], readings[meter["id"]])
        qs, qn = Fraction(q * ds, days), Fraction(q * dn, days)
        charge = charge_for(rate, qs, qn, ds, dn)
        weights = {tid: n for tid, (t, n) in lived.items()
                   if meter["kind"] == "common" or t["unit_id"] == meter["unit_id"]}
        weight = sum(weights.values())
        shares = split(charge, weights) if weight else {}
        landlord = 0 if weight else charge
        for tid in sorted(shares):
            lines[tid].append({"meter_id": meter["id"], "kind": meter["kind"],
                               "qty_summer": two(qs * weights[tid] / weight),
                               "qty_nonsummer": two(qn * weights[tid] / weight), "amount": shares[tid]})
        out_meters.append({"meter_id": meter["id"], "name": meter["name"], "kind": meter["kind"], "usage": two(q),
                           "qty_summer": two(qs), "qty_nonsummer": two(qn), "charge": charge,
                           "allocations": [{"tenant_id": tid, "amount": shares[tid]} for tid in sorted(shares)],
                           "landlord_amount": landlord})
        total += charge
        absorbed += landlord
    out_tenants = [{"tenant_id": tid, "name": lived[tid][0]["name"], "days": lived[tid][1], "lines": lines[tid],
                    "total": sum(x["amount"] for x in lines[tid])} for tid in sorted(lived) if lines[tid]]
    return {"period_id": period["id"], "revision": period["revision"], "status": period["status"],
            "service": period["service"], "start": period["start"], "end": period["end"], "days": days,
            "rate": {"id": rate["id"], "kind": rate["kind"]}, "meters": out_meters, "tenants": out_tenants,
            "landlord_absorbed": absorbed, "total": total}
