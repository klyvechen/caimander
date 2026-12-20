"""HTML pages of roommeter. Every page: lang, viewport, title, one <main>, labels on every control,
no inline event handlers, nothing from another origin, every data text escaped."""
import html
import json
import re

import billing
from errors import ApiError


def e(v):
    return html.escape("" if v is None else str(v), quote=True)


CSS = """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0 auto;padding:1rem;max-width:62rem;line-height:1.5;color:#111;background:#fff}
header nav{display:flex;flex-wrap:wrap;gap:.5rem 1rem;align-items:center;margin-bottom:1rem}
a{color:#0b4fa8}
a:focus,button:focus,input:focus,select:focus{outline:3px solid #e66100;outline-offset:2px}
h1{font-size:1.5rem}h2{font-size:1.2rem;margin-top:1.5rem}
.scroll{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%}
th,td{border:1px solid #bbb;padding:.3rem .5rem;text-align:left;vertical-align:top}
td.num,th.num{text-align:right}
form{margin:.5rem 0 1rem;padding:.5rem;border:1px solid #ddd;max-width:100%}
label{display:block;margin-top:.5rem;font-weight:600}
input,select,button{font-size:1rem;max-width:100%}
input[type=text],input[type=password],input[type=date],input[type=number],select{width:100%;max-width:22rem;padding:.35rem}
table input[type=number]{width:7rem}
button{margin-top:.6rem;padding:.45rem 1rem;cursor:pointer}
.inline{display:inline;border:0;padding:0;margin:0}
[role=alert]{color:#a40000;font-weight:600}
.sr{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
.note{color:#444}
label.inline-label{display:inline;font-weight:400}
@media print{header,nav,form,.noprint{display:none}body{padding:0;max-width:none}a{color:#000;text-decoration:none}}
"""


def page(title, body, actor=None, csrf=None, status_note=""):
    nav = ""
    if actor:
        links = ['<a href="/app">Home</a>']
        if actor["role"] in ("owner", "caretaker"):
            links.append('<a href="/properties">Properties</a>')
            links.append('<a href="/invoices">Invoices</a>')
            links.append('<a href="/dashboard">Dashboard</a>')
            links.append('<a href="/overview">Overview</a>')
            links.append('<a href="/notifications">Notifications</a>')
        if actor["role"] == "tenant":
            links.append('<a href="/my">My bills</a>')
            links.append('<a href="/invoices">My invoices</a>')
            links.append('<a href="/notifications">My notifications</a>')
            if actor.get("tenant_id"):
                links.append('<a href="/tenants/%d">My contract</a>' % actor["tenant_id"])
        links.append('<span>Signed in as %s (%s)</span>' % (e(actor["name"]), e(actor["role"])))
        links.append('<form class="inline" data-api="/api/logout" data-method="POST" data-next="/" data-alert="logout-err">'
                     '<button type="submit">Log out</button><span id="logout-err" role="alert"></span></form>')
        nav = "<header><nav aria-label=\"Main\">%s</nav></header>" % " ".join(links)
    meta = '<meta name="csrf" content="%s">' % e(csrf) if csrf else ""
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n%s"
            "<title>%s - roommeter</title>\n<style>%s</style>\n<script src=\"/static/app.js\" defer></script>\n</head>\n"
            "<body>\n%s<main>\n%s\n</main>\n</body>\n</html>\n") % (meta, e(title), CSS, nav, body)


def login_page(error=None):
    err = e(error) if error else ""
    body = """<h1>roommeter</h1>
<p>Log in to see the properties you look after, or your own bills.</p>
<form method="post" action="/api/login" data-api="/api/login" data-method="POST" data-next="/app" data-alert="login-err">
<label for="login-name">Name</label>
<input type="text" id="login-name" name="name" autocomplete="username" required aria-describedby="login-err">
<label for="login-password">Password</label>
<input type="password" id="login-password" name="password" autocomplete="current-password" required aria-describedby="login-err">
<p id="login-err" role="alert">%s</p>
<button type="submit">Log in</button>
</form>""" % err
    return page("Log in", body)


def login_needed_page():
    return page("Log in first", '<h1>Log in first</h1><p>This page needs a login. <a href="/">Go to the login page</a>.</p>')


def error_page(status, message):
    return page("Error %d" % status, '<h1>Error %d</h1><p>%s</p><p><a href="/app">Home</a> &middot; <a href="/">Log in</a></p>'
                % (status, e(message)))


PAGES = [
    ("app", re.compile(r"^/app$")),
    ("properties", re.compile(r"^/properties$")),
    ("property", re.compile(r"^/properties/(\d+)$")),
    ("readings", re.compile(r"^/periods/(\d+)/readings$")),
    ("period", re.compile(r"^/periods/(\d+)$")),
    ("receipt", re.compile(r"^/receipt/(\d+)/(\d+)$")),
    ("my", re.compile(r"^/my$")),
    ("overview", re.compile(r"^/overview$")),
    ("invoices", re.compile(r"^/invoices$")),
    ("invoice", re.compile(r"^/invoices/(\d+)$")),
    ("tenant", re.compile(r"^/tenants/(\d+)$")),
    ("dashboard", re.compile(r"^/dashboard$")),
    ("notifications", re.compile(r"^/notifications$")),
]


def match_page(path):
    for name, rx in PAGES:
        m = rx.match(path)
        if m:
            return name, [int(g) for g in m.groups()]
    return None


def need_role(actor, *roles):
    if actor["role"] not in roles:
        raise ApiError(403, "forbidden", "this account may not use this page")


def render(app, actor, name, args, query):
    fn = globals()["page_" + name]
    title, body = fn(app, actor, *args)
    return page(title, body, actor, actor["csrf"])


def table(headers, rows, caption=None):
    cap = "<caption>%s</caption>" % e(caption) if caption else ""
    head = "".join('<th scope="col">%s</th>' % h for h in headers)
    trs = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % c for c in r) for r in rows)
    if not rows:
        trs = '<tr><td colspan="%d">none yet</td></tr>' % len(headers)
    return '<div class="scroll"><table>%s<thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (cap, head, trs)


def form(api, fields, button, alert_id, method="POST", next_url=None, extra=None, wrap=None):
    """fields: html of labelled controls; each control carries aria-describedby=alert_id."""
    attrs = 'data-api="%s" data-method="%s" data-alert="%s"' % (e(api), method, alert_id)
    if wrap:
        attrs += ' data-wrap="%s"' % e(wrap)
    if next_url:
        attrs += ' data-next="%s"' % e(next_url)
    if extra:
        attrs += " data-extra=\"%s\"" % e(json.dumps(extra))
    return '<form %s>%s<p id="%s" role="alert"></p><button type="submit">%s</button></form>' % (attrs, fields, alert_id, e(button))


def text_input(fid, name, label, alert_id, kind="text", required=True, extra=""):
    return '<label for="%s">%s</label><input type="%s" id="%s" name="%s"%s aria-describedby="%s"%s>' % (
        fid, e(label), kind, fid, name, " required" if required else "", alert_id, extra)


def select(fid, name, label, alert_id, options, int_value=False):
    opts = "".join('<option value="%s">%s</option>' % (e(v), e(t)) for v, t in options)
    dt = ' data-type="int"' if int_value else ""
    return '<label for="%s">%s</label><select id="%s" name="%s"%s aria-describedby="%s">%s</select>' % (
        fid, e(label), fid, name, dt, alert_id, opts)


# ---------------------------------------------------------------- pages

def page_app(app, actor):
    role = actor["role"]
    items = []
    extra = ""
    if role in ("owner", "caretaker"):
        items.append('<li><a href="/properties">Properties, suites, tenants and periods</a></li>')
        items.append('<li><a href="/invoices">Invoices and payments</a></li>')
        items.append('<li><a href="/dashboard">Dashboard: contracts ending, overdue invoices</a></li>')
        items.append('<li><a href="/overview">Overview of the month</a></li>')
        items.append('<li><a href="/notifications">Notifications: outbox, tick and rules</a></li>')
    if role == "tenant":
        items.append('<li><a href="/my">My bills and receipts</a></li>')
        items.append('<li><a href="/invoices">My invoices</a></li>')
        items.append('<li><a href="/notifications">My notifications</a></li>')
        items.append('<li><a href="/tenants/%d">My contract and deposit</a></li>' % actor["tenant_id"])
    if role == "admin":
        owners = app.db.all("SELECT id, name FROM accounts WHERE role='owner' ORDER BY id")
        extra = "<h2>Owners</h2>" + table(["Id", "Name"], [[o["id"], e(o["name"])] for o in owners])
        extra += "<h2>Add an owner</h2>" + form(
            "/api/owners", text_input("own-name", "name", "Name", "own-err") +
            text_input("own-pw", "password", "Password (8 characters or more)", "own-err", "password", extra=' autocomplete="new-password"'),
            "Add owner", "own-err")
    if role == "owner":
        cts = app.db.all("SELECT id, name FROM accounts WHERE role='caretaker' AND owner_id=? ORDER BY id", actor["id"])
        rows = []
        for c in cts:
            ids = [str(r["property_id"]) for r in app.db.all("SELECT property_id FROM caretaker_props WHERE caretaker_id=?", c["id"])]
            rows.append([c["id"], e(c["name"]), e(", ".join(ids) or "-")])
        extra = "<h2>Caretakers</h2>" + table(["Id", "Name", "Property ids"], rows)
        extra += "<h2>Add a caretaker</h2>" + form(
            "/api/caretakers", text_input("ct-name", "name", "Name", "ct-err") +
            text_input("ct-pw", "password", "Password (8 characters or more)", "ct-err", "password", extra=' autocomplete="new-password"'),
            "Add caretaker", "ct-err")
    links = "<ul>%s</ul>" % "".join(items) if items else "<p>The administrator makes owner accounts.</p>"
    return "Home", "<h1>Welcome, %s</h1><p>You are signed in as %s.</p>%s%s" % (e(actor["name"]), e(actor["role"]), links, extra)


def page_properties(app, actor):
    need_role(actor, "owner", "caretaker")
    rows = []
    for pid in sorted(app.scope_property_ids(actor)):
        p = app.db.one("SELECT * FROM properties WHERE id=?", pid)
        rows.append(['<a href="/properties/%d">%s</a>' % (p["id"], e(p["name"])), e(p["rate_kind"])])
    body = "<h1>Properties</h1>" + table(["Property", "Rate kind"], rows)
    if actor["role"] == "owner":
        body += "<h2>Add a property</h2>" + form("/api/properties", text_input("prop-name", "name", "Name", "prop-err"),
                                                 "Add property", "prop-err")
    return "Properties", body


def readings_rows(meters, alert_id, prefill=None):
    prefill = prefill or {}
    rows = []
    for m in meters:
        r = prefill.get(m["id"], {})
        rep = r.get("replaced") or {}
        mid = m["id"]
        err = "err-m%d" % mid
        desc = "%s %s" % (alert_id, err)

        def num(field, label, value):
            fid = "r%d-%s" % (mid, field)
            return '<label class="sr" for="%s">%s, %s</label><input type="number" min="0" step="1" id="%s" data-f="%s" value="%s" aria-describedby="%s">' % (
                fid, e(label), e(m["name"]), fid, field, e("" if value is None else value), desc)
        cb_id = "r%d-rollover" % mid
        rows.append('<tr data-row="%d" data-service="%s"><th scope="row">%s<br><span class="note">%s, %s</span></th><td>%s</td><td>%s</td>'
                    '<td><input type="checkbox" id="%s" data-f="rollover"%s aria-describedby="%s"><label for="%s">Rollover</label></td>'
                    '<td>%s %s</td><td><span id="%s" role="alert"></span></td></tr>' % (
                        mid, e(m["service"]), e(m["name"]), e(m["kind"]), e(m["service"]),
                        num("start", "Start reading", r.get("start")), num("end", "End reading", r.get("end")),
                        cb_id, " checked" if r.get("rollover") else "", desc, cb_id,
                        num("old_end", "Old meter end reading", rep.get("old_end")),
                        num("new_start", "New meter start reading", rep.get("new_start")), err))
    return ('<div class="scroll"><table><thead><tr><th scope="col">Meter</th><th scope="col">Start</th><th scope="col">End</th>'
            '<th scope="col">Rollover</th><th scope="col">Replaced: old end, new start</th><th scope="col">Problem</th></tr></thead>'
            '<tbody>%s</tbody></table></div>' % "".join(rows))


def rate_options(app, prop):
    return [(r["id"], "%s (%s, %s%s)" % (r["name"], r["kind"], r["service"], ", example" if r["example"] else ""))
            for r in app.rates_list(prop)]


def page_property(app, actor, pid):
    need_role(actor, "owner", "caretaker")
    p = app.property_for(actor, pid)
    units = app.db.all("SELECT * FROM units WHERE property_id=? ORDER BY id", pid)
    meters = app.db.all("SELECT * FROM meters WHERE property_id=? ORDER BY id", pid)
    unit_names = {u["id"]: u["name"] for u in units}
    tenants = app.db.all("SELECT t.*, a.name AS account_name FROM tenants t JOIN units u ON u.id=t.unit_id "
                         "JOIN accounts a ON a.id=t.account_id WHERE u.property_id=? ORDER BY t.id", pid)
    periods = app.periods_visible(actor, pid)
    body = "<h1>%s</h1><p>Rate kind: %s</p>" % (e(p["name"]), e(p["rate_kind"]))
    body += "<h2>Suites and meters</h2>" + table(
        ["Meter", "Kind", "Service", "Suite", "Digits"],
        [[e(m["name"]), e(m["kind"]), e(m["service"]), e(unit_names.get(m["unit_id"], "-")), m["digits"]] for m in meters])
    body += "<h2>Tenants</h2>" + table(
        ["Tenant", "Suite", "Move in", "Move out", "Contract end", "Rent", "Due day", "Deposit", "Account"],
        [['<a href="/tenants/%d">%s</a>' % (t["id"], e(t["name"])), e(unit_names.get(t["unit_id"])), e(t["move_in"]),
          e(t["move_out"] or "-"), e(t["contract_end"] or "-"), t["monthly_rent"], t["due_day"], t["deposit"], e(t["account_name"])]
         for t in tenants])
    fees = app.db.all("SELECT * FROM fees WHERE property_id=? ORDER BY id", pid)
    body += "<h2>Fees</h2>" + table(
        ["Fee", "Amount", "Mode", "From", "To"],
        [[e(f["name"]), f["amount"], e(f["mode"]), e(f["from_month"]), e(f["to_month"] or "-")] for f in fees])
    rates = app.db.all("SELECT * FROM rates WHERE property_id=? ORDER BY id", pid)
    body += "<h2>Rates</h2>" + table(
        ["Rate", "Kind", "Service", "Note"],
        [[e(r["name"]), e(r["kind"]), e(r["service"]),
          e(" ".join([r["note"] or ""] + [w["message"] for w in app.rate_warnings(r, p["owner_id"])]).strip() or "-")] for r in rates])

    def period_actions(x):
        if x["status"] == "draft":
            return ('<a href="/periods/%d/readings">Edit readings of %d</a>' % (x["id"], x["id"]) +
                    form("/api/periods/%d/settle" % x["id"], "", "Settle period %d" % x["id"], "settle-err-%d" % x["id"]))
        if actor["role"] == "owner":
            return '<a href="/periods/%d/readings">Amend period %d</a>' % (x["id"], x["id"])
        return "settled"
    body += "<h2>Periods</h2>" + table(
        ["Period", "Service", "Start", "End", "Status", "Revision", "Total", "Actions"],
        [['<a href="/periods/%d">Bill %d</a>' % (x["id"], x["id"]), e(x["service"]), e(x["start"]), e(x["end"]), e(x["status"]),
          x["revision"], total, period_actions(x)]
         for x, _, total in periods])
    body += "<h2>Add a suite</h2>" + form(
        "/api/properties/%d/units" % pid,
        text_input("unit-name", "name", "Suite name", "unit-err") +
        text_input("unit-digits", "digits", "Meter digits (1 to 8, default 4)", "unit-err", "number", False,
                   ' min="1" max="8" data-type="int"'),
        "Add suite", "unit-err")
    body += "<h2>Add a common meter</h2>" + form(
        "/api/properties/%d/meters" % pid,
        text_input("meter-name", "name", "Meter name", "meter-err") +
        select("meter-service", "service", "Service", "meter-err", [("power", "power (kWh)"), ("water", "water (m³)")]) +
        text_input("meter-digits", "digits", "Digits (1 to 8, default 4)", "meter-err", "number", False, ' min="1" max="8" data-type="int"'),
        "Add meter", "meter-err")
    body += "<h2>Add a tenant</h2>" + form(
        "/api/tenants",
        text_input("ten-name", "name", "Form of address", "ten-err") +
        select("ten-unit", "unit_id", "Suite", "ten-err", [(u["id"], u["name"]) for u in units], True) +
        text_input("ten-in", "move_in", "Move in", "ten-err", "date") +
        text_input("ten-out", "move_out", "Move out (optional)", "ten-err", "date", False) +
        text_input("ten-end", "contract_end", "Contract end (optional)", "ten-err", "date", False) +
        text_input("ten-rent", "monthly_rent", "Monthly rent (yuan)", "ten-err", "number", False, ' min="0" data-type="int"') +
        text_input("ten-due", "due_day", "Due day (1 to 28)", "ten-err", "number", False, ' min="1" max="28" data-type="int"') +
        text_input("ten-dep", "deposit", "Deposit (yuan)", "ten-err", "number", False, ' min="0" data-type="int"') +
        text_input("ten-contact", "contact", "Contact (optional, up to 100 characters)", "ten-err", required=False, extra=' maxlength="100"') +
        text_input("ten-acct", "account.name", "Login name", "ten-err", extra=' autocomplete="off"') +
        text_input("ten-pw", "account.password", "Password (8 characters or more)", "ten-err", "password", extra=' autocomplete="new-password"'),
        "Add tenant", "ten-err")
    body += "<h2>Add a flat rate</h2>" + form(
        "/api/properties/%d/rates" % pid,
        text_input("rate-name", "name", "Rate name", "rate-err") +
        select("rate-service", "service", "Service", "rate-err", [("power", "power"), ("water", "water")]) +
        text_input("rate-s", "flat.summer", "Summer price per unit (for example 5.50)", "rate-err") +
        text_input("rate-n", "flat.nonsummer", "Non-summer price per unit", "rate-err"),
        "Add rate", "rate-err", extra={"kind": "flat"})
    body += "<h2>Add a fee</h2>" + form(
        "/api/properties/%d/fees" % pid,
        text_input("fee-name", "name", "Fee name", "fee-err") +
        text_input("fee-amount", "amount", "Amount (yuan)", "fee-err", "number", True, ' min="0" data-type="int"') +
        select("fee-mode", "mode", "Mode", "fee-err", [("per_unit", "each tenant pays the amount"), ("split", "the amount is shared by person-days")]) +
        text_input("fee-from", "from_month", "From month (YYYY-MM)", "fee-err", extra=' pattern="[0-9]{4}-[0-9]{2}"') +
        text_input("fee-to", "to_month", "To month (optional, YYYY-MM)", "fee-err", required=False, extra=' pattern="[0-9]{4}-[0-9]{2}"'),
        "Add fee", "fee-err")
    body += ("<h2>Add a period</h2><p>Choose the service and fill in a start and end reading for every meter of that service. "
             "A power period is 1 to 62 days, a water period 28 to 62 days (water is billed every two months). "
             "Rows of the other service are left out.</p>") + form(
        "/api/properties/%d/periods" % pid,
        select("per-service", "service", "Service", "per-err", [("power", "power (kWh)"), ("water", "water (m³)")]) +
        text_input("per-start", "start", "First day", "per-err", "date") +
        text_input("per-end", "end", "Last day", "per-err", "date") +
        select("per-rate", "rate_id", "Rate (of the same service)", "per-err", [o for o in rate_options(app, p)], True) +
        readings_rows(meters, "per-err"),
        "Make period", "per-err", next_url="/periods/{id}")
    return p["name"], body


def page_readings(app, actor, period_id):
    need_role(actor, "owner", "caretaker")
    per = app.period_for(actor, period_id)
    prop = app.db.one("SELECT * FROM properties WHERE id=?", per["property_id"])
    meters = app.db.all("SELECT * FROM meters WHERE property_id=? AND service=? ORDER BY id", prop["id"], per["service"])
    prefill = {r["meter_id"]: r for r in json.loads(per["readings"])}
    body = '<h1>Readings of period %d</h1><p>%s, %s, %s to %s. <a href="/periods/%d">See the bill</a>.</p>' % (
        per["id"], e(prop["name"]), e(per["service"]), e(per["start"]), e(per["end"]), per["id"])
    opts = rate_options(app, prop)
    opts.sort(key=lambda o: o[0] != per["rate_id"])
    if per["status"] != "draft":
        body += "<p>This period is %s (revision %d): it cannot be edited, only amended with a reason.</p>" % (e(per["status"]), per["revision"])
        if actor["role"] != "owner":
            return "Readings", body + "<p>Only the owner amends a settled period.</p>"
        body += form("/api/periods/%d/amend" % per["id"],
                     text_input("am-reason", "reason", "Reason for the amendment", "am-err") +
                     select("am-rate", "rate_id", "Rate", "am-err", opts, True) + readings_rows(meters, "am-err", prefill),
                     "Amend period", "am-err", next_url="/periods/%d" % per["id"])
        return "Amend period %d" % per["id"], body
    body += form("/api/periods/%d" % per["id"],
                 select("rd-rate", "rate_id", "Rate", "rd-err", opts, True) + readings_rows(meters, "rd-err", prefill),
                 "Save readings", "rd-err", method="PUT", next_url="/periods/%d" % per["id"])
    return "Readings of period %d" % per["id"], body


def bill_tables(bill, period_id, link_receipts=True):
    body = "<h2>Meters</h2>" + table(
        ["Meter", "Kind", "Usage", "Summer qty", "Non-summer qty", "Charge", "Owner pays"],
        [[e(m["name"]), e(m["kind"]), e(m["usage"]), e(m["qty_summer"]), e(m["qty_nonsummer"]), m["charge"], m["landlord_amount"]]
         for m in bill["meters"]])
    body += "<h2>Tenants</h2>"
    for t in bill["tenants"]:
        link = ' <a href="/receipt/%d/%d">Receipt of %s</a>' % (period_id, t["tenant_id"], e(t["name"])) if link_receipts else ""
        body += "<h3>%s: %d yuan (%d days)%s</h3>" % (e(t["name"]), t["total"], t["days"], link)
        body += table(["Meter", "Kind", "Summer qty", "Non-summer qty", "Amount"],
                      [[e(l["name"]), e(l["kind"]), e(l["qty_summer"]), e(l["qty_nonsummer"]), l["amount"]] for l in t["lines"]])
    body += "<p>Owner absorbs: %d yuan. Total: %d yuan.</p>" % (bill["landlord_absorbed"], bill["total"])
    return body


def page_period(app, actor, period_id):
    need_role(actor, "owner", "caretaker")
    per = app.period_for(actor, period_id)
    prop = app.db.one("SELECT * FROM properties WHERE id=?", per["property_id"])
    bill = app.bill(per)
    body = '<h1>Bill of period %d</h1><p><a href="/properties/%d">%s</a>, %s, %s to %s (%d days), revision %d, %s.</p>' % (
        per["id"], prop["id"], e(prop["name"]), e(per["service"]), e(per["start"]), e(per["end"]), bill["days"],
        bill["revision"], e(bill["status"]))
    if per["status"] == "draft":
        body += '<p><a href="/periods/%d/readings">Edit the readings</a></p>' % per["id"]
        body += form("/api/periods/%d/settle" % per["id"], "", "Settle this period", "settle-err")
    elif actor["role"] == "owner":
        body += '<p><a href="/periods/%d/readings">Amend this period</a></p>' % per["id"]
    body += '<p><a href="/api/periods/%d/bill.csv">Download CSV</a></p>' % per["id"]
    body += bill_tables(bill, per["id"])
    revs = app.db.all("SELECT * FROM revisions WHERE period_id=? ORDER BY revision", per["id"])
    if revs:
        body += "<h2>Revisions</h2>" + table(["Revision", "Reason", "Total", "Time", "By"],
                                             [[r["revision"], e(r["reason"]), r["total"], e(r["time"]), e(r["actor"])] for r in revs])
    return "Bill of period %d" % per["id"], body


def page_receipt(app, actor, period_id, tenant_id):
    if actor["role"] == "tenant":
        if tenant_id != actor["tenant_id"]:
            raise ApiError(404, "not_found", "not found")
    elif actor["role"] not in ("owner", "caretaker"):
        raise ApiError(403, "forbidden", "this account may not use this page")
    per, full, _ = app.bill_for(actor, period_id)
    view = billing.tenant_view(full, tenant_id)
    if view is None:
        raise ApiError(404, "not_found", "not found")
    prop = app.db.one("SELECT * FROM properties WHERE id=?", per["property_id"])
    t = view["tenant"]
    body = "<h1>Receipt</h1><p>Tenant: <strong>%s</strong></p><p>%s, %s, period %d: %s to %s (%d days, %d lived here), revision %d, %s.</p>" % (
        e(t["name"]), e(prop["name"]), e(view["service"]), per["id"], e(view["start"]), e(view["end"]), view["days"], t["days"],
        view["revision"], e(view["status"]))
    body += table(["Meter", "Kind", "Summer qty", "Non-summer qty", "Amount (yuan)"],
                  [[e(l["name"]), e(l["kind"]), e(l["qty_summer"]), e(l["qty_nonsummer"]), l["amount"]] for l in t["lines"]])
    body += "<p><strong>Total: %d yuan</strong></p>" % t["total"]
    body += '<p class="noprint">Use the print command of your browser to print this receipt.</p>'
    return "Receipt %d for %s" % (per["id"], t["name"]), body


def page_my(app, actor):
    need_role(actor, "tenant")
    tenant = app.tenant_row(actor["tenant_id"])
    rows = [[e(s["service"]), e(s["start"]), e(s["end"]), e(s["status"]), s["total"],
             '<a href="/receipt/%d/%d">Receipt %d</a>' % (s["period_id"], tenant["id"], s["period_id"])]
            for s in app.statements(tenant)]
    body = "<h1>My bills</h1><p>%s</p>" % e(tenant["name"]) + table(["Service", "Start", "End", "Status", "Total", "Receipt"], rows)
    return "My bills", body


# ---------------------------------------------------------------- part 2 pages

def page_overview(app, actor):
    import money
    need_role(actor, "owner", "caretaker")
    ov = money.overview(app, actor)
    rows = [[e(p["name"]), p["receivable"], p["received"], p["overdue"]] for p in ov["properties"]]
    rows.append(["<strong>All</strong>", ov["receivable"], ov["received"], ov["overdue"]])
    body = "<h1>Overview of %s</h1>" % e(ov["month"])
    body += "<p>Receivable is the total of this month's invoices, received is what was paid on them, overdue is the balance of every late invoice.</p>"
    body += table(["Property", "Receivable", "Received", "Overdue"], rows)
    return "Overview", body


def page_invoices(app, actor):
    import money
    need_role(actor, "owner", "caretaker", "tenant")
    invs = money.invoices_in_scope(app, actor)
    body = "<h1>Invoices</h1>" + table(
        ["Invoice", "Tenant", "Month", "Total", "Paid", "Balance", "Status", "Days late"],
        [['<a href="/invoices/%d">Invoice %d</a>' % (i["id"], i["id"]), e(i["tenant"]), e(i["month"]), i["total"], i["paid"],
          i["balance"], e(i["payment_status"]), i["overdue_days"]] for i in invs])
    if actor["role"] != "tenant":
        body += '<p><a href="/api/invoices.csv">Download all invoices as CSV</a></p>'
        body += "<h2>Make a month's invoices</h2>" + form(
            "/api/invoices/generate",
            text_input("gen-month", "month", "Month (YYYY-MM)", "gen-err", extra=' pattern="[0-9]{4}-[0-9]{2}" value="%s"' % e(app.clock.today().isoformat()[:7])),
            "Make invoices", "gen-err")
    return "Invoices", body


def page_invoice(app, actor, inv_id):
    import money
    need_role(actor, "owner", "caretaker", "tenant")
    inv, t = money.invoice_for(app, actor, inv_id)
    i = money.invoice_out(app, inv, t)

    def line_text(l):
        if l["type"] == "rent":
            return "rent (%d days)" % l["days"]
        if l["type"] == "fee":
            return "fee: %s" % l["name"]
        return "%s, period %d, %s meter (%s summer, %s non-summer)" % (l["type"], l["period_id"], l["meter_kind"], l["qty_summer"], l["qty_nonsummer"])
    body = "<h1>Invoice %d</h1><p>%s, month %s, due %s, revision %d.</p>" % (i["id"], e(i["tenant"]), e(i["month"]), e(i["due_date"]), i["revision"])
    body += "<h2>Lines</h2>" + table(["Line", "Amount"], [[e(line_text(l)), l["amount"]] for l in i["lines"]])
    body += "<p>Total: %d yuan.</p>" % i["total"]
    body += "<h2>Payments</h2>" + table(["Date", "Amount"], [[e(p["date"]), p["amount"]] for p in i["payments"]])
    body += "<p>Paid %d, balance <strong>%d</strong> yuan, %s, %d days late.</p>" % (i["paid"], i["balance"], e(i["payment_status"]), i["overdue_days"])
    if actor["role"] != "tenant":
        body += "<h2>Add a payment</h2>" + form(
            "/api/invoices/%d/payments" % i["id"],
            text_input("pay-amount", "amount", "Amount (yuan)", "pay-err", "number", True, ' min="1" data-type="int"') +
            text_input("pay-date", "date", "Date paid", "pay-err", "date", extra=' value="%s"' % e(app.clock.today().isoformat())),
            "Add payment", "pay-err")
        body += form("/api/invoices/%d/regenerate" % i["id"], "", "Work the lines out again", "regen-err")
    return "Invoice %d" % i["id"], body


def page_tenant(app, actor, tenant_id):
    import money
    from core import tenant_warnings
    need_role(actor, "owner", "caretaker", "tenant")
    t = app.tenant_for(actor, tenant_id)
    unit = app.db.one("SELECT name FROM units WHERE id=?", t["unit_id"])
    body = "<h1>%s</h1>" % e(t["name"])
    body += table(["Field", "Value"], [
        ["Suite", e(unit["name"])], ["Move in", e(t["move_in"])], ["Move out", e(t["move_out"] or "-")],
        ["Contract end", e(t["contract_end"] or "no end")], ["Monthly rent", t["monthly_rent"]], ["Due day", t["due_day"]],
        ["Deposit (agreed)", t["deposit"]], ["Contact", e(t["contact"] or "-")], ["Checked out", e(t["checked_out"] or "no")]])
    warns = tenant_warnings({"deposit": t["deposit"], "monthly_rent": t["monthly_rent"]})
    for w in warns:
        body += '<p class="note">Warning: %s</p>' % e(w["message"])
    d = money.deposit_summary(app, t["id"])
    body += "<h2>Deposit</h2>" + table(
        ["Date", "Type", "Amount", "Item", "Reason"],
        [[e(x["date"]), e(x["type"]), x["amount"], e(x["item"] or "-"), e(x["reason"] or "-")] for x in d["entries"]])
    body += "<p>Received %d, deducted %d, refunded %d, balance <strong>%d</strong> yuan.</p>" % (d["received"], d["deducted"], d["refunded"], d["balance"])
    if actor["role"] != "tenant":
        items = [("rent_arrears", "rent arrears"), ("power_arrears", "power arrears"), ("damage", "damage")]
        body += "<h2>Add a deposit entry</h2>" + form(
            "/api/tenants/%d/deposit-entries" % t["id"],
            select("dep-type", "type", "Type", "dep-err", [("receive", "receive"), ("deduct", "deduct"), ("refund", "refund")]) +
            text_input("dep-amount", "amount", "Amount (yuan)", "dep-err", "number", True, ' min="1" data-type="int"') +
            text_input("dep-date", "date", "Date", "dep-err", "date", extra=' value="%s"' % e(app.clock.today().isoformat())) +
            select("dep-item", "item", "Item (for a deduction)", "dep-err", items) +
            text_input("dep-reason", "reason", "Reason (needed for a deduction)", "dep-err", required=False),
            "Add entry", "dep-err")
        body += "<h2>Change the contract</h2>" + form(
            "/api/tenants/%d" % t["id"],
            text_input("ct-out", "move_out", "Move out", "ctr-err", "date", False, ' value="%s"' % e(t["move_out"] or "")) +
            text_input("ct-end", "contract_end", "Contract end", "ctr-err", "date", False, ' value="%s"' % e(t["contract_end"] or "")) +
            text_input("ct-rent", "monthly_rent", "Monthly rent", "ctr-err", "number", False, ' min="0" data-type="int" value="%d"' % t["monthly_rent"]) +
            text_input("ct-dep", "deposit", "Deposit", "ctr-err", "number", False, ' min="0" data-type="int" value="%d"' % t["deposit"]),
            "Save contract", "ctr-err", method="PUT")
        if not t["checked_out"]:
            body += "<h2>Check out</h2><p>Records the deduction (if any) and refunds the whole rest of the deposit.</p>" + form(
                "/api/tenants/%d/checkout" % t["id"],
                select("co-item", "item", "Deduction item", "co-err", items) +
                text_input("co-amount", "amount", "Deduction amount (leave empty for none)", "co-err", "number", False, ' min="1" data-type="int"') +
                text_input("co-reason", "reason", "Deduction reason", "co-err", required=False),
                "Check out", "co-err", wrap="deductions")
    return t["name"], body


def page_dashboard(app, actor):
    import money
    need_role(actor, "owner", "caretaker")
    d = money.dashboard(app, actor)
    body = "<h1>Dashboard</h1><p>Today is %s.</p>" % e(d["today"])
    body += "<h2>Contracts ending within 30 days</h2>" + table(
        ["Tenant", "Contract end", "Days left"],
        [['<a href="/tenants/%d">%s</a>' % (x["tenant_id"], e(x["name"])), e(x["contract_end"]), x["days_left"]] for x in d["expiring"]])
    body += "<h2>Overdue invoices</h2>" + table(
        ["Invoice", "Tenant", "Balance", "Days late"],
        [['<a href="/invoices/%d">Invoice %d</a>' % (x["invoice_id"], x["invoice_id"]), e(x["name"]), x["balance"], x["overdue_days"]]
         for x in d["overdue"]])
    return "Dashboard", body


# ---------------------------------------------------------------- part 3 pages

KIND_TEXT = {"issued": "a new invoice", "due_soon": "the due date is near", "due_today": "the invoice is due today",
             "overdue": "the invoice is overdue", "correction": "an invoice was corrected"}


def page_notifications(app, actor):
    import notify
    need_role(actor, "owner", "caretaker", "tenant")
    if actor["role"] == "tenant":
        notify.ensure_schema(app)
        rows = app.db.all("SELECT * FROM notifications WHERE tenant_id=? ORDER BY created_at DESC, id DESC", actor["tenant_id"])
        body = "<h1>My notifications</h1>"
        items = []
        for n in rows:
            c = json.loads(n["content"])
            lines = "; ".join("%s %d" % (l["type"] if l["type"] != "fee" else "fee " + l.get("name", ""), l["amount"]) for l in c.get("lines", []))
            extra = " (was %d)" % c["old_total"] if n["kind"] == "correction" and c.get("old_total") is not None else ""
            items.append([e(n["created_at"]), e("%s: %s" % (n["kind"], KIND_TEXT.get(n["kind"], ""))) + (" <strong>voided</strong>" if n["voided"] else ""),
                          '<a href="/invoices/%d">%s</a>' % (c["invoice_id"], e(c["month"])), e(c["due_date"]),
                          "%d%s" % (c["total"], e(extra)), c["balance"], e(lines)])
        body += table(["Date", "Kind", "Invoice month", "Due", "Total", "Balance", "Lines"], items)
        off = notify.disabled_kinds(app, actor["tenant_id"])
        boxes = ""
        for k in notify.KINDS:
            if k == "overdue":
                continue
            fid = "pref-%s" % k
            boxes += '<div><input type="checkbox" id="%s" name="disabled[]" value="%s"%s aria-describedby="pref-err"> <label for="%s" class="inline-label">Turn off %s (%s)</label></div>' % (
                fid, k, " checked" if k in off else "", fid, e(k), e(KIND_TEXT[k]))
        body += "<h2>Which notices I get</h2><p>Overdue notices cannot be turned off.</p>"
        body += form("/api/me/notification-prefs", boxes, "Save my choices", "pref-err", method="PUT")
        return "My notifications", body
    rows = notify.outbox_rows(app, actor)
    body = "<h1>Notifications</h1><p>The outbox of the properties you look after.</p>"
    body += table(["Id", "Tenant", "Invoice", "Kind", "Status", "Attempts", "Next try", "Last error"],
                  [[r["id"], r["tenant_id"], '<a href="/invoices/%d">%d</a>' % (r["invoice_id"], r["invoice_id"]), e(r["kind"]), e(r["status"]),
                    r["attempts"], e(notify.iso(r["next_attempt_at"])), e(r["last_error"] or "-")] for r in rows])
    body += "<h2>Run a round now</h2>" + form("/api/notifications/tick", "", "Run a tick", "tick-err")
    if actor["role"] == "owner":
        r = notify.rules_of(app, actor["id"])

        def num(key, label, lo, hi):
            return text_input("rule-" + key, key, label, "rule-err", "number", True,
                              ' min="%d" max="%d" data-type="int" value="%d"' % (lo, hi, r[key]))

        def hhmm(key, label):
            return text_input("rule-" + key, key, label, "rule-err", "time", True, ' value="%s"' % e(r[key]))
        body += "<h2>Rules</h2>" + form(
            "/api/notification-rules",
            num("before_days", "Days before the due date for the reminder (0 to 30)", 0, 30) +
            num("overdue_every_days", "Overdue reminder every so many days (1 to 30)", 1, 30) +
            hhmm("send_time", "Send time") + hhmm("quiet_start", "Quiet time starts") + hhmm("quiet_end", "Quiet time ends") +
            text_input("rule-timezone", "timezone", "Time zone (IANA, such as Asia/Taipei)", "rule-err", extra=' value="%s"' % e(r["timezone"])) +
            num("max_attempts", "Delivery attempts (1 to 10)", 1, 10) +
            num("retry_minutes", "Minutes between attempts (1 to 1440)", 1, 1440),
            "Save rules", "rule-err", method="PUT")
    return "Notifications", body


APP_JS = r"""(function () {
  'use strict';
  var meta = document.querySelector('meta[name="csrf"]');
  var csrf = meta ? meta.getAttribute('content') : '';
  function put(obj, path, value) {
    var parts = path.split('.'), o = obj;
    for (var i = 0; i < parts.length - 1; i++) { if (typeof o[parts[i]] !== 'object') o[parts[i]] = {}; o = o[parts[i]]; }
    o[parts[parts.length - 1]] = value;
  }
  function num(s) { var n = Number(s); return (s !== '' && isFinite(n)) ? n : s; }
  function collect(form) {
    var body = {};
    var els = form.querySelectorAll('input[name], select[name], textarea[name]');
    for (var i = 0; i < els.length; i++) {
      var el = els[i], v;
      if (el.name.slice(-2) === '[]') {
        var key = el.name.slice(0, -2);
        if (!Array.isArray(body[key])) body[key] = [];
        if (el.checked) body[key].push(el.value);
        continue;
      }
      if (el.type === 'checkbox') { v = el.checked; }
      else {
        v = el.value;
        if (v === '') continue;
        if (el.getAttribute('data-type') === 'int' || el.type === 'number') v = num(v);
      }
      put(body, el.name, v);
    }
    var rows = form.querySelectorAll('[data-row]');
    if (rows.length) {
      var list = [];
      for (var j = 0; j < rows.length; j++) {
        var row = rows[j];
        var svc = form.querySelector('select[name="service"]');
        if (svc && row.getAttribute('data-service') && row.getAttribute('data-service') !== svc.value) continue;
        var g = function (f) { var x = row.querySelector('[data-f="' + f + '"]'); return x ? x.value.trim() : ''; };
        var s = g('start'), en = g('end');
        if (s === '' && en === '') continue;
        var r = { meter_id: Number(row.getAttribute('data-row')), start: num(s), end: num(en) };
        var ro = row.querySelector('[data-f="rollover"]');
        if (ro && ro.checked) r.rollover = true;
        var oe = g('old_end'), ns = g('new_start');
        if (oe !== '' || ns !== '') r.replaced = { old_end: num(oe), new_start: num(ns) };
        list.push(r);
      }
      body.readings = list;
    }
    var wrap = form.getAttribute('data-wrap');
    if (wrap) { var inner = body; body = {}; body[wrap] = (inner.amount !== undefined) ? [inner] : []; }
    var extra = form.getAttribute('data-extra');
    if (extra) { var x = JSON.parse(extra); for (var k in x) if (Object.prototype.hasOwnProperty.call(x, k)) body[k] = x[k]; }
    return body;
  }
  document.addEventListener('submit', function (ev) {
    var form = ev.target;
    var api = form.getAttribute('data-api');
    if (!api) return;
    ev.preventDefault();
    var alertEl = document.getElementById(form.getAttribute('data-alert'));
    var cells = form.querySelectorAll('[id^="err-m"]');
    for (var i = 0; i < cells.length; i++) cells[i].textContent = '';
    if (alertEl) alertEl.textContent = '';
    var headers = { 'Content-Type': 'application/json' };
    if (csrf) headers['X-CSRF-Token'] = csrf;
    fetch(api, { method: form.getAttribute('data-method') || 'POST', headers: headers, credentials: 'same-origin',
                 body: JSON.stringify(collect(form)) })
      .then(function (res) {
        return res.json().then(function (d) { return { ok: res.ok, d: d }; }, function () { return { ok: res.ok, d: {} }; });
      })
      .then(function (r) {
        if (r.ok) {
          var warns = (r.d && r.d.warnings) || [];
          if (warns.length) {
            var text = 'Saved, with warnings: ' + warns.map(function (w) { return w.message; }).join(' ');
            if (alertEl) alertEl.textContent = text;
            var more = document.createElement('a');
            more.href = form.getAttribute('data-next') ? form.getAttribute('data-next').replace('{id}', String(r.d && r.d.id)) : window.location.pathname;
            more.textContent = ' Continue';
            if (alertEl) alertEl.appendChild(more);
            return;
          }
          var next = form.getAttribute('data-next');
          if (next) { window.location.href = next.replace('{id}', String(r.d && r.d.id)); } else { window.location.reload(); }
          return;
        }
        var msg = (r.d && (r.d.message || r.d.error)) || 'Something went wrong.';
        if (alertEl) alertEl.textContent = msg;
        if (r.d && r.d.meter_id) {
          var cell = document.getElementById('err-m' + r.d.meter_id);
          if (cell) cell.textContent = msg;
        }
      }, function () { if (alertEl) alertEl.textContent = 'The server cannot be reached.'; });
  });
})();
"""
