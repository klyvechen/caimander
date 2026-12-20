"""The HTML pages, their style and their script. Every text from the data goes through esc()."""
import base64
import hashlib
import html
import re

import rm_core as core
import rm_db
import rm_money as money
import rm_notify as notify
from rm_errors import forbidden, not_found

PRINT_CSS = "@media print{nav,form,.noprint{display:none}body{background:#fff;color:#000}main{max-width:none;padding:0}}"
PRINT_STYLE_HASH = "'sha256-%s'" % base64.b64encode(hashlib.sha256(PRINT_CSS.encode()).digest()).decode()

CSS = """*{box-sizing:border-box}
body{margin:0;font-family:system-ui,sans-serif;line-height:1.45;color:#1a1a1a;background:#fff;overflow-wrap:anywhere}
main,nav{max-width:50rem;margin:0 auto;padding:.75rem}
nav{display:flex;flex-wrap:wrap;gap:1rem;align-items:center;border-bottom:1px solid #ccc}
a{color:#0645ad}
:focus-visible{outline:3px solid #d97700;outline-offset:2px}
label{display:block;margin-top:.5rem}
input,select,button{font:inherit;max-width:100%;min-height:2.5rem;padding:.35rem .5rem}
input:not([type=checkbox]),select{width:100%}
input[type=checkbox]{min-height:0;width:1.2rem;height:1.2rem;margin-right:.4rem}
button{margin-top:.75rem;cursor:pointer}
nav button{margin:0}
fieldset{min-width:0;margin:.75rem 0;border:1px solid #bbb}
legend{max-width:100%}
table{width:100%;border-collapse:collapse;margin:.5rem 0}
th,td{border:1px solid #bbb;padding:.3rem .4rem;text-align:left;vertical-align:top}
[role=alert]{color:#a40000;font-weight:600}
[role=alert]:empty,[role=status]:empty{display:none}
.warning,[role=status]{border-left:.3rem solid #d97700;padding:.25rem .5rem}
summary{cursor:pointer;padding:.5rem 0}
@media (max-width:34rem){
thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
table,tbody,tfoot,tr,td,tbody th,tfoot th{display:block;width:100%}
tr{border:1px solid #888;margin-bottom:.5rem}
th,td{border:0}
td[data-label]::before{content:attr(data-label) ": ";font-weight:600}
}
""" + PRINT_CSS + "\n"

JS = r"""'use strict';
const token = document.querySelector('meta[name="csrf"]');

async function send(method, url, body) {
  const headers = {'Content-Type': 'application/json'};
  if (token) headers['X-CSRF-Token'] = token.content;
  const answer = await fetch(url, {method, headers, body: JSON.stringify(body), credentials: 'same-origin'});
  let data = {};
  try { data = await answer.json(); } catch (e) { /* no JSON */ }
  if (!answer.ok) throw new Error(data.message || 'The request failed.');
  return data;
}

function whole(text) {
  const t = text.trim();
  return /^-?[0-9]+$/.test(t) ? Number(t) : t;
}

function collect(form) {
  const body = {};
  for (const field of form.querySelectorAll('[data-key]')) {
    let value = field.value;
    if (field.dataset.type === 'int') value = whole(value);
    if (value === '' && field.dataset.optional !== undefined) continue;
    const path = field.dataset.key.split('.');
    let at = body;
    for (const key of path.slice(0, -1)) at = at[key] = at[key] || {};
    at[path[path.length - 1]] = value;
  }
  if (form.dataset.deductions !== undefined) {
    body.deductions = [];
    for (const row of form.querySelectorAll('[data-item]')) {
      const amount = row.querySelector('[name="amount"]').value;
      const reason = row.querySelector('[name="reason"]').value;
      if (amount.trim() || reason.trim()) body.deductions.push({item: row.dataset.item, amount: whole(amount), reason});
    }
  }
  if (form.dataset.kinds !== undefined) {
    body.disabled = [...form.querySelectorAll('[data-kind]:not(:checked):not(:disabled)')].map((box) => box.dataset.kind);
  }
  const rows = form.querySelectorAll('[data-meter]');
  if (form.dataset.readings !== undefined) {
    body.readings = [];
    for (const row of rows) {
      const get = (name) => row.querySelector('[name="' + name + '"]');
      const item = {meter_id: Number(row.dataset.meter), start: whole(get('start').value), end: whole(get('end').value)};
      if (get('rollover').checked) item.rollover = true;
      if (get('replaced').checked) item.replaced = {old_end: whole(get('old_end').value), new_start: whole(get('new_start').value)};
      body.readings.push(item);
    }
  }
  return body;
}

for (const form of document.querySelectorAll('form[data-api]')) {
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const alert = form.querySelector('[role="alert"]');
    alert.textContent = '';
    for (const field of form.querySelectorAll('[aria-invalid]')) field.removeAttribute('aria-invalid');
    try {
      const data = await send(form.dataset.method || 'POST', form.dataset.api, collect(form));
      let warnings = (data.warnings || []).map((w) => w.message).join(' ');
      if (data.created !== undefined) {
        warnings = 'Tick done: ' + Object.entries(data).map(([key, n]) => key + ' ' + n).join(', ') + '.';
      }
      if (warnings) sessionStorage.setItem('notice', warnings);
      if (form.dataset.next) location.assign(form.dataset.next.replace('{id}', data.id));
      else location.reload();
    } catch (error) {
      alert.textContent = error.message;
      const first = form.querySelector('input, select');
      if (first) { first.setAttribute('aria-invalid', 'true'); first.focus(); }
    }
  });
}

const notice = document.getElementById('notice');
if (notice) {
  notice.textContent = sessionStorage.getItem('notice') || '';
  sessionStorage.removeItem('notice');
}

const logout = document.getElementById('logout');
if (logout) logout.addEventListener('click', async () => {
  try { await send('POST', '/api/logout', {}); } finally { location.assign('/'); }
});
"""

STATIC = {"/static/app.css": ("text/css; charset=utf-8", CSS),
          "/static/app.js": ("text/javascript; charset=utf-8", JS)}


def esc(value):
    return html.escape(str(value), quote=True)


STAFF_LINKS = [("/properties", "Properties"), ("/invoices", "Invoices"), ("/overview", "Overview"),
               ("/dashboard", "Dashboard"), ("/notifications", "Notifications")]


def tenant_links(session):
    links = [("/my", "My bills"), ("/invoices", "Invoices"), ("/notifications", "Notifications")]
    if session.get("tenant_id"):
        links.append(("/tenants/%d" % session["tenant_id"], "My contract"))
    return links


def layout(title, body, session=None, head=""):
    nav, meta = "", ""
    if session:
        user = session["user"]
        meta = '<meta name="csrf" content="%s">' % esc(session["csrf"])
        links = ['<a href="/app">Home</a>']
        if user["role"] in core.STAFF:
            links += ['<a href="%s">%s</a>' % x for x in STAFF_LINKS]
        if user["role"] == "tenant":
            links += ['<a href="%s">%s</a>' % x for x in tenant_links(session)]
        links.append('<span>%s</span><button type="button" id="logout">Log out</button>' % esc(user["name"]))
        nav = "<nav>%s</nav>" % "".join(links)
    return ('<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">%s<title>%s - roommeter</title>'
            '<link rel="stylesheet" href="/static/app.css">%s<script src="/static/app.js" defer></script></head>'
            '<body>%s<main><h1>%s</h1><p id="notice" role="status"></p>%s</main></body></html>\n') % (
                meta, esc(title), head, nav, esc(title), body)


def error_page(status, message):
    return layout("Error %d" % status, '<p role="alert">%s</p><p><a href="/">To the login page</a></p>' % esc(message))


# ---- building blocks

def field(form, key, label, kind="text", value="", extra=""):
    """A labelled input tied to the error message of its form."""
    fid = "%s-%s" % (form, key.replace(".", "-"))
    return ('<label for="%s">%s</label><input id="%s" name="%s" data-key="%s" type="%s" value="%s" '
            'aria-describedby="%s-error"%s>') % (fid, esc(label), fid, key, key, kind, esc(value), form, extra)


def select(form, key, label, options, selected=None, extra=""):
    fid = "%s-%s" % (form, key.replace(".", "-"))
    items = "".join('<option value="%s"%s>%s</option>' % (esc(v), " selected" if v == selected else "", esc(t))
                    for v, t in options)
    return ('<label for="%s">%s</label><select id="%s" name="%s" data-key="%s" aria-describedby="%s-error"%s>%s</select>'
            % (fid, esc(label), fid, key, key, form, extra, items))


def form(form_id, title, api, inner, button, method="POST", attrs=""):
    # method="post" keeps what was typed out of the address bar if the script does not run
    return ('<h2>%s</h2><form id="%s" method="post" action="/" data-api="%s" data-method="%s"%s>'
            '<p id="%s-error" role="alert"></p>%s<button type="submit">%s</button></form>'
            % (esc(title), form_id, esc(api), method, attrs, form_id, inner, esc(button)))


def action(form_id, api, button, method="POST"):
    """A button that posts nothing but itself."""
    return ('<form id="%s" method="post" action="/" data-api="%s" data-method="%s"><p id="%s-error" role="alert"></p>'
            '<button type="submit">%s</button></form>') % (form_id, esc(api), method, form_id, esc(button))


def link_list(links):
    return "<ul>%s</ul>" % "".join('<li><a href="%s">%s</a></li>' % x for x in links)


def warnings_html(warnings):
    return "".join('<p class="warning">%s</p>' % esc(w["message"]) for w in warnings)


def table(headers, rows):
    """rows: lists of cells that are already HTML."""
    if not rows:
        return "<p>Nothing yet.</p>"
    head = "".join("<th scope=\"col\">%s</th>" % esc(h) for h in headers)
    body = "".join("<tr>%s</tr>" % "".join('<td data-label="%s">%s</td>' % (esc(h), c) for h, c in zip(headers, row))
                   for row in rows)
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (head, body)


# ---- pages

def login_page():
    inner = (field("login", "name", "Name", extra=' autocomplete="username" required')
             + field("login", "password", "Password", "password", extra=' autocomplete="current-password" required'))
    return layout("Log in", form("login", "Your account", "/api/login", inner, "Log in", attrs=' data-next="/app"'))


def app_page(db, session, ids, query):
    user = session["user"]
    role = user["role"]
    body = "<p>You are %s (%s).</p>" % (esc(user["name"]), esc(role))
    if role in core.STAFF:
        body += link_list(STAFF_LINKS)
    elif role == "tenant":
        body += link_list(tenant_links(dict(session, tenant_id=core.own_tenant(db, user)["id"])))
    else:
        body += table(["Owner"], [[esc(o["name"])] for o in core.list_owners(db, user)])
        inner = field("owner", "name", "Name") + field("owner", "password", "Password (8 or more)", "password")
        body += form("owner", "Add an owner", "/api/owners", inner, "Add owner")
    return layout("Home", body, session)


def properties_page(db, session, ids, query):
    user = session["user"]
    core.need(user, *core.STAFF)
    body = table(["Property", "Rate kind"],
                 [['<a href="/properties/%d">%s</a>' % (p["id"], esc(p["name"])), esc(p["rate_kind"])]
                  for p in core.list_properties(db, user)])
    if user["role"] == "owner":
        body += form("property", "Add a property", "/api/properties", field("property", "name", "Name"), "Add property")
    return layout("Properties", body, session)


def service_meters(db, user, property_id, service):
    return [m for m in core.list_meters(db, user, property_id) if m["service"] == service]


def reading_rows(meters, readings, form_id="period"):
    """One fieldset per meter: start, end, rollover, replaced."""
    out = []
    for m in meters:
        r = readings.get(m["id"], {})
        replaced = r.get("replaced") or {}

        def box(name, label, value, mid=m["id"]):
            fid = "%s-r%d-%s" % (form_id, mid, name)
            return ('<label for="%s">%s</label><input id="%s" name="%s" type="text" inputmode="numeric" value="%s" '
                    'aria-describedby="%s-error">') % (fid, label, fid, name, esc(value), form_id)

        def tick(name, label, on, mid=m["id"]):
            fid = "%s-r%d-%s" % (form_id, mid, name)
            return ('<label for="%s"><input id="%s" name="%s" type="checkbox" aria-describedby="%s-error"%s>%s</label>'
                    % (fid, fid, name, form_id, " checked" if on else "", label))

        out.append('<fieldset data-meter="%d"><legend>%s (%s meter, %d digits)</legend>%s%s%s%s%s%s</fieldset>' % (
            m["id"], esc(m["name"]), esc(m["kind"]), m["digits"],
            box("start", "Start reading", r.get("start", "")), box("end", "End reading", r.get("end", "")),
            tick("rollover", "Rollover (the dial passed zero)", r.get("rollover")),
            tick("replaced", "Meter replaced", replaced),
            box("old_end", "Old meter end reading (if replaced)", replaced.get("old_end", "")),
            box("new_start", "New meter start reading (if replaced)", replaced.get("new_start", ""))))
    return "".join(out)


def rate_options(db, user, prop, service):
    return [(r["id"], "%s (%s)" % (r["name"], "example" if r["example"] else r["kind"]))
            for r in core.list_rates(db, user, prop["id"])
            if r["service"] == service and r["kind"] == (prop["rate_kind"] if service == "power" else "flat")]


def new_period_form(db, user, prop, service="power"):
    pid = prop["id"]
    form_id = "period" if service == "power" else "water"
    inner = (field(form_id, "start", "First day", "date") + field(form_id, "end", "Last day", "date")
             + select(form_id, "rate_id", "Rate", rate_options(db, user, prop, service), extra=' data-type="int"')
             + '<input type="hidden" data-key="service" value="%s">' % service
             + reading_rows(service_meters(db, user, pid, service), {}, form_id))
    title = "Add a power period" if service == "power" else "Add a water period (28 to 62 days)"
    return form(form_id, title, "/api/properties/%d/periods" % pid, inner, "Save period",
                attrs=' data-readings data-next="/periods/{id}"')


def property_page(db, session, ids, query):
    user = session["user"]
    core.need(user, *core.STAFF)
    prop = core.get_property(db, user, ids[0])
    pid = prop["id"]
    meters = core.list_meters(db, user, pid)
    units = core.list_units(db, pid)
    unit_names = {u["id"]: u["name"] for u in units}
    tenants = [t for t in core.list_tenants(db, user) if t["unit_id"] in unit_names]
    periods = core.list_periods(db, user, pid)
    base = "/api/properties/%d" % pid

    body = "<h2>Suites and meters</h2>" + table(
        ["Meter", "Service", "Kind", "Digits"],
        [[esc(m["name"]), m["service"], "suite" if m["kind"] == "unit" else "common", m["digits"]] for m in meters])
    body += "<h2>Tenants</h2>" + table(
        ["Name", "Suite", "Move in", "Move out", "Contract end", "Rent", "Due day", "Deposit", "Login"],
        [['<a href="/tenants/%d">%s</a>%s' % (t["id"], esc(t["name"]), warnings_html(core.tenant_warnings(t))),
          esc(unit_names[t["unit_id"]]), t["move_in"], t["move_out"] or "", t["contract_end"] or "",
          t["monthly_rent"], t["due_day"], t["deposit"], esc(t["account"]["name"])] for t in tenants])
    rows = []
    for p in periods:
        link = '<a href="/periods/%d">%s to %s</a>' % (p["id"], p["start"], p["end"])
        if p["status"] == "draft":
            todo = ('<a href="/periods/%d/readings">Edit readings</a>' % p["id"]
                    + action("settle%d" % p["id"], "/api/periods/%d/settle" % p["id"], "Settle"))
        elif user["role"] == "owner":
            todo = "<details><summary>Amend</summary>%s</details>" % amend_form(db, user, prop, p["id"])
        else:
            todo = "Settled"
        rows.append([link, p["service"], "%s (revision %d)" % (esc(p["status"]), p["revision"]), p["total"], todo])
    body += "<h2>Periods</h2>" + table(["Period", "Service", "Status", "Total", "Actions"], rows)
    body += "<h2>Fees</h2>" + table(
        ["Name", "Amount", "Mode", "From", "To"],
        [[esc(f["name"]), f["amount"], "each tenant" if f["mode"] == "per_unit" else "split",
          f["from_month"], f["to_month"] or ""] for f in money.list_fees(db, pid)])
    rates = core.list_rates(db, user, pid)
    body += "<h2>Rates</h2>" + table(
        ["Name", "Service", "Kind"],
        [[esc(r["name"]) + (" (example, not an official price)" if r["example"] else
                            warnings_html(core.rate_warnings(db, prop["owner_id"], r))),
          esc(r["service"]), esc(r["kind"])] for r in rates])

    digits = ' data-type="int" min="1" max="8"'
    body += form("unit", "Add a suite", base + "/units",
                 field("unit", "name", "Suite name") + field("unit", "digits", "Dial digits", "number", 4, digits),
                 "Add suite")
    body += form("meter", "Add a common meter", base + "/meters",
                 field("meter", "name", "Meter name")
                 + select("meter", "service", "Service", [("power", "power (kWh)"), ("water", "water (m³)")])
                 + field("meter", "digits", "Dial digits", "number", 4, digits),
                 "Add meter")
    if units:
        whole = ' data-type="int" data-optional min="0"'
        body += form("tenant", "Add a tenant", "/api/tenants",
                     field("tenant", "name", "Name")
                     + select("tenant", "unit_id", "Suite", [(u["id"], u["name"]) for u in units],
                              extra=' data-type="int"')
                     + field("tenant", "contact", "Contact (may be empty)", extra=" data-optional")
                     + field("tenant", "move_in", "Move in", "date")
                     + field("tenant", "move_out", "Move out (may be empty)", "date", extra=" data-optional")
                     + field("tenant", "contract_end", "Contract end (may be empty)", "date", extra=" data-optional")
                     + field("tenant", "monthly_rent", "Monthly rent (yuan)", "number", 0, whole)
                     + field("tenant", "due_day", "Rent due day (1 to 28)", "number", 1,
                             ' data-type="int" data-optional min="1" max="28"')
                     + field("tenant", "deposit", "Deposit (yuan)", "number", 0, whole)
                     + field("tenant", "account.name", "Login name", extra=' autocomplete="off"')
                     + field("tenant", "account.password", "Password (8 or more)", "password",
                             extra=' autocomplete="new-password"'), "Add tenant")
    body += new_period_form(db, user, prop)
    if any(m["service"] == "water" for m in meters):
        body += new_period_form(db, user, prop, "water")
    body += form("fee", "Add a fee", base + "/fees",
                 field("fee", "name", "Fee name")
                 + field("fee", "amount", "Amount (yuan)", "number", "", ' data-type="int" min="0"')
                 + select("fee", "mode", "Paid by", [("per_unit", "each tenant pays it"),
                                                     ("split", "split among the tenants")])
                 + field("fee", "from_month", "From month", "month", extra=' placeholder="YYYY-MM"')
                 + field("fee", "to_month", "To month (may be empty)", "month",
                         extra=' data-optional placeholder="YYYY-MM"'), "Add fee")
    body += form("kind", "Rate kind", base,
                 select("kind", "rate_kind", "Rates of this property are", [("flat", "flat"), ("tiered", "tiered")],
                        prop["rate_kind"]), "Save rate kind", "PUT")
    body += form("rate", "Add a flat rate", base + "/rates",
                 field("rate", "name", "Rate name")
                 + field("rate", "flat.summer", "Summer price per kWh")
                 + field("rate", "flat.nonsummer", "Non-summer price per kWh")
                 + '<input type="hidden" data-key="service" value="power">'
                 + '<input type="hidden" data-key="kind" value="flat">', "Add rate")
    body += form("waterrate", "Add a water rate", base + "/rates",
                 field("waterrate", "name", "Rate name")
                 + field("waterrate", "flat.summer", "Summer price per m³")
                 + field("waterrate", "flat.nonsummer", "Non-summer price per m³")
                 + '<input type="hidden" data-key="service" value="water">'
                 + '<input type="hidden" data-key="kind" value="flat">', "Add water rate")
    return layout(prop["name"], body, session)


def saved_rate_options(db, user, prop, period):
    rates = core.list_rates(db, user, prop["id"])
    options = [(r["id"], r["name"]) for r in rates
               if r["service"] == period["service"]
               and r["kind"] == (prop["rate_kind"] if r["service"] == "power" else "flat")]
    # the period's own rate stays the default: an empty value sends no rate_id
    options.insert(0, ("", "Keep: " + next(r["name"] for r in rates if r["id"] == period["rate_id"])))
    return options


def correction_fields(db, user, prop, period, form_id):
    saved = {r["meter_id"]: r for r in period["readings"]}
    return (select(form_id, "rate_id", "Rate", saved_rate_options(db, user, prop, period),
                   extra=' data-type="int" data-optional')
            + reading_rows(service_meters(db, user, prop["id"], period["service"]), saved, form_id))


def amend_form(db, user, prop, period_id):
    period = core.period_detail(db, user, period_id)
    form_id = "amend%d" % period_id
    inner = (field(form_id, "reason", "Reason for the change", extra=' maxlength="500" required')
             + correction_fields(db, user, prop, period, form_id))
    return form(form_id, "Amend %s %s to %s" % (period["service"], period["start"], period["end"]), "/api/periods/%d/amend" % period_id,
                inner, "Save amendment", attrs=" data-readings")


def readings_page(db, session, ids, query):
    user = session["user"]
    core.need(user, *core.STAFF)
    if not ids:  # /periods/new/readings?property=N
        value = query.get("property", "")
        if not re.fullmatch(r"[0-9]{1,18}", value):
            raise not_found()
        prop = core.get_property(db, user, int(value))
        service = "water" if query.get("service") == "water" else "power"
        return layout("New period: %s" % prop["name"], new_period_form(db, user, prop, service), session)
    period = core.period_detail(db, user, ids[0])
    prop = core.get_property(db, user, period["property_id"])
    body = '<p>%s, %s, %s to %s</p><p><a href="/periods/%d">Back to the bill</a></p>' % (
        esc(prop["name"]), period["service"], period["start"], period["end"], period["id"])
    if period["status"] == "draft":
        body += form("period", "Readings", "/api/periods/%d" % period["id"],
                     correction_fields(db, user, prop, period, "period"), "Save readings", "PUT",
                     ' data-readings data-next="/periods/%d"' % period["id"])
    elif user["role"] == "owner":
        body += "<p>This period is settled. A change makes a new revision.</p>"
        body += amend_form(db, user, prop, period["id"])
    else:
        body += "<p>This period is settled. Only the owner can amend it.</p>"
    return layout("Readings", body, session)


def period_page(db, session, ids, query):
    user = session["user"]
    core.need(user, *core.STAFF)
    bill = core.bill_for(db, user, ids[0])
    period = core.get_period(db, user, ids[0])
    prop = core.get_property(db, user, period["property_id"])
    meter_names = {m["meter_id"]: m["name"] for m in bill["meters"]}
    body = ('<p>%s: %s to %s, %d days, %s, revision %d</p>'
            '<p><a href="/api/periods/%d/bill.csv">Download CSV</a> <a href="/properties/%d">Back to the property</a></p>'
            % (bill["service"], bill["start"], bill["end"], bill["days"], esc(bill["status"]), bill["revision"], ids[0], prop["id"]))
    body += warnings_html(core.period_warnings(db, prop, period["rate_id"]))
    if period["status"] == "draft":
        body += '<p><a href="/periods/%d/readings">Edit readings</a></p>' % ids[0]
        body += action("settle", "/api/periods/%d/settle" % ids[0], "Settle")
    else:
        if user["role"] == "owner":
            body += '<p><a href="/periods/%d/readings">Amend this settled period</a></p>' % ids[0]
        body += "<h2>Revisions</h2>" + table(
            ["Revision", "Reason", "Total", "Time", "By"],
            [[r["revision"], esc(r["reason"]), r["total"], esc(r["time"]), esc(r["actor"])]
             for r in core.list_revisions(db, user, ids[0])])
    body += "<h2>Meters</h2>" + table(
        ["Meter", "Usage", "Summer", "Non-summer", "Charge", "Owner pays"],
        [[esc(m["name"]), m["usage"], m["qty_summer"], m["qty_nonsummer"], m["charge"], m["landlord_amount"]]
         for m in bill["meters"]])
    for t in bill["tenants"]:
        body += '<h2>%s</h2><p>%d days. Total: <strong>%d</strong>. <a href="/receipt/%d/%d">Receipt</a></p>' % (
            esc(t["name"]), t["days"], t["total"], ids[0], t["tenant_id"])
        body += table(["Meter", "Summer", "Non-summer", "Amount"],
                      [[esc(meter_names[x["meter_id"]]), x["qty_summer"], x["qty_nonsummer"], x["amount"]]
                       for x in t["lines"]])
    body += "<p>Owner absorbs: %d</p><p>Total: <strong>%d</strong></p>" % (bill["landlord_absorbed"], bill["total"])
    return layout("Bill", body, session)


def status_text(invoice):
    late = ", %d days late" % invoice["overdue_days"] if invoice["overdue_days"] else ""
    return invoice["payment_status"] + late


def invoices_page(db, session, ids, query):
    user = session["user"]
    invoices = money.list_invoices(db, user)
    names = {t["id"]: t["name"] for t in money.scoped_tenants(db, user)}
    body = table(["Invoice", "Tenant", "Total", "Paid", "Balance", "Due", "Status"],
                 [['<a href="/invoices/%d">%s</a>' % (i["id"], i["month"]), esc(names[i["tenant_id"]]), i["total"],
                   i["paid"], i["balance"], i["due_date"], status_text(i)] for i in invoices])
    if user["role"] in core.STAFF:
        body += '<p><a href="/api/invoices.csv">Download CSV</a></p>'
        body += form("generate", "Make the invoices of a month", "/api/invoices/generate",
                     field("generate", "month", "Month", "month", rm_db.today().isoformat()[:7],
                           ' placeholder="YYYY-MM" required'), "Make invoices")
    return layout("Invoices", body, session)


def line_text(line):
    if line["type"] == "rent":
        return "Rent"
    if line["type"] == "fee":
        return "Fee: %s" % line["name"]
    return "%s, %s meter (summer %s, non-summer %s)" % (
        line["type"], "suite" if line["meter_kind"] == "unit" else "common", line["qty_summer"], line["qty_nonsummer"])


def invoice_page(db, session, ids, query):
    user = session["user"]
    row, tenant = money.find_invoice(db, user, ids[0])
    invoice = money.invoice_json(db, row)
    body = '<p>%s, %s. Due %s. %s. Revision %d.</p>' % (
        esc(tenant["name"]), invoice["month"], invoice["due_date"], status_text(invoice), invoice["revision"])
    body += "<h2>Lines</h2>" + table(["Item", "Amount"],
                                     [[esc(line_text(x)), x["amount"]] for x in invoice["lines"]])
    body += "<p>Total: <strong>%d</strong>. Paid: %d. Balance: <strong>%d</strong>.</p>" % (
        invoice["total"], invoice["paid"], invoice["balance"])
    body += "<h2>Payments</h2>" + table(["Date", "Amount"], [[p["date"], p["amount"]] for p in invoice["payments"]])
    if user["role"] in core.STAFF:
        base = "/api/invoices/%d" % invoice["id"]
        body += form("payment", "Add a payment", base + "/payments",
                     field("payment", "amount", "Amount (yuan)", "number", "", ' data-type="int" min="1" required')
                     + field("payment", "date", "Date", "date", rm_db.today().isoformat(), " required"), "Add payment")
        body += "<h2>Work the lines out again</h2>" + action("regenerate", base + "/regenerate", "Regenerate")
    return layout("Invoice", body, session)


def tenant_page(db, session, ids, query):
    user = session["user"]
    core.need(user, "owner", "caretaker", "tenant")
    row = core.get_tenant(db, user, ids[0])
    t = core.tenant_json(db, row["id"])
    deposit = money.get_deposit(db, user, t["id"])
    body = warnings_html(core.tenant_warnings(t))
    body += "<h2>Contract</h2>" + table(["Field", "Value"], [
        ["Name", esc(t["name"])], ["Contact", esc(t["contact"])], ["Move in", t["move_in"]],
        ["Move out", t["move_out"] or "not set"], ["Contract end", t["contract_end"] or "no end"],
        ["Monthly rent", t["monthly_rent"]], ["Due day", t["due_day"]], ["Agreed deposit", t["deposit"]],
        ["Login", esc(t["account"]["name"])]])
    body += "<h2>Deposit</h2><p>Received %d, deducted %d, refunded %d. Balance: <strong>%d</strong>.</p>" % (
        deposit["received"], deposit["deducted"], deposit["refunded"], deposit["balance"])
    body += table(["Date", "Type", "Amount", "Item", "Reason"],
                  [[e["date"], e["type"], e["amount"], esc(e["item"] or ""), esc(e["reason"] or "")]
                   for e in deposit["entries"]])
    if user["role"] in core.STAFF:
        base = "/api/tenants/%d" % t["id"]
        items = [(x, x.replace("_", " ")) for x in money.DEDUCT_ITEMS]
        body += form("moveout", "Move-out date", base,
                     field("moveout", "move_out", "Move out", "date", t["move_out"] or "", " required"),
                     "Save date", "PUT")
        body += form("deposit", "Add a deposit entry", base + "/deposit-entries",
                     select("deposit", "type", "Type", [(x, x) for x in ("receive", "deduct", "refund")])
                     + field("deposit", "amount", "Amount (yuan)", "number", "", ' data-type="int" min="1" required')
                     + field("deposit", "date", "Date", "date", rm_db.today().isoformat(), " required")
                     + select("deposit", "item", "Item (for a deduction)", [("", "none")] + items,
                              extra=" data-optional")
                     + field("deposit", "reason", "Reason (needed for a deduction)", extra=" data-optional"),
                     "Add entry")
        rows = ""
        for item, label in items:
            rows += '<fieldset data-item="%s"><legend>Deduct: %s</legend>' % (item, label)
            for name, text in (("amount", "Amount (yuan)"), ("reason", "Reason")):
                fid = "checkout-%s-%s" % (item, name)
                rows += ('<label for="%s">%s</label><input id="%s" name="%s" type="text" '
                         'aria-describedby="checkout-error">') % (fid, text, fid, name)
            rows += "</fieldset>"
        body += form("checkout", "Check out", base + "/checkout",
                     "<p>Records the deductions and refunds the rest.</p>" + rows, "Check out",
                     attrs=" data-deductions")
    return layout("Tenant", body, session)


def overview_page(db, session, ids, query):
    out = money.overview(db, session["user"], query.get("month") or None)
    body = ('<form method="get" action="/overview"><label for="month">Month</label>'
            '<input id="month" name="month" type="month" value="%s" placeholder="YYYY-MM">'
            '<button type="submit">Show</button></form>') % out["month"]
    rows = [['<a href="/properties/%d">%s</a>' % (p["property_id"], esc(p["name"])), p["receivable"], p["received"],
             p["overdue"]] for p in out["properties"]]
    rows.append(["<strong>All</strong>", out["receivable"], out["received"], out["overdue"]])
    body += "<p>Overdue counts every late invoice as of today, of any month.</p>"
    body += table(["Property", "Receivable", "Received", "Overdue"], rows)
    return layout("Overview %s" % out["month"], body, session)


def dashboard_page(db, session, ids, query):
    user = session["user"]
    out = money.dashboard(db, user)
    names = {t["id"]: t["name"] for t in money.scoped_tenants(db, user)}
    body = "<p>Today is %s.</p><h2>Contracts ending within 30 days</h2>" % out["today"]
    body += table(["Tenant", "Contract end", "Days left"],
                  [['<a href="/tenants/%d">%s</a>' % (e["tenant_id"], esc(e["name"])), e["contract_end"],
                    e["days_left"]] for e in out["expiring"]])
    body += "<h2>Overdue invoices</h2>" + table(
        ["Invoice", "Tenant", "Balance", "Days late"],
        [['<a href="/invoices/%d">Invoice %d</a>' % (o["invoice_id"], o["invoice_id"]), esc(names[o["tenant_id"]]),
          o["balance"], o["overdue_days"]] for o in out["overdue"]])
    return layout("Dashboard", body, session)


def receipt_page(db, session, ids, query):
    bill, entry = core.receipt(db, session["user"], ids[0], ids[1])
    meter_names = {m["meter_id"]: m["name"] for m in bill["meters"]}
    body = "<p>Tenant: <strong>%s</strong></p><p>Period: %s to %s (%s, %s, revision %d)</p><p>Days lived: %d</p>" % (
        esc(entry["name"]), bill["start"], bill["end"], esc(bill["service"]), esc(bill["status"]), bill["revision"],
        entry["days"])
    body += table(["Meter", "Kind", "Summer quantity", "Non-summer quantity", "Amount"],
                  [[esc(meter_names[x["meter_id"]]), "suite" if x["kind"] == "unit" else "common", x["qty_summer"],
                    x["qty_nonsummer"], x["amount"]] for x in entry["lines"]])
    body += "<p>Total: <strong>%d</strong> yuan</p>" % entry["total"]
    return layout("Receipt", body, session, head="<style>%s</style>" % PRINT_CSS)


def my_page(db, session, ids, query):
    user = session["user"]
    core.need(user, "tenant")
    tenant = core.own_tenant(db, user)
    rows = [["%s to %s" % (s["start"], s["end"]), s["service"], esc(s["status"]), s["total"],
             '<a href="/receipt/%d/%d">Receipt for %s %s</a>' % (s["period_id"], tenant["id"], s["service"], s["start"])]
            for s in core.statements(db, user, tenant["id"])]
    return layout("My bills", "<p>%s</p>" % esc(tenant["name"]) + table(["Period", "Service", "Status", "Total", "Receipt"], rows),
                  session)


KIND_NAMES = {"issued": "New invoice", "due_soon": "Due soon", "due_today": "Due today", "overdue": "Overdue",
              "correction": "Correction"}


def tenant_notifications(db, user):
    body = ""
    off = notify.get_prefs(db, user)["disabled"]
    boxes = ""
    for kind in notify.KINDS:
        fid = "prefs-%s" % kind
        fixed = kind == "overdue"
        boxes += ('<label for="%s"><input id="%s" type="checkbox" data-kind="%s" aria-describedby="prefs-error"%s%s>'
                  '%s%s</label>') % (fid, fid, kind, "" if kind in off else " checked", " disabled" if fixed else "",
                                     KIND_NAMES[kind], " (always on, cannot be turned off)" if fixed else "")
    body += form("prefs", "What to tell me", "/api/me/notification-prefs", boxes, "Save", "PUT", " data-kinds")
    notes = notify.my_notifications(db, user)
    if not notes:
        body += "<p>No notifications yet.</p>"
    for n in notes:
        c = n["content"]
        body += "<h2>%s, %s</h2>" % (KIND_NAMES[n["kind"]], esc(n["created_at"][:10]))
        if n["voided"]:
            body += '<p class="warning">Void: the invoice has been changed since.</p>'
        body += '<p><a href="/invoices/%d">Invoice for %s</a>, due %s. Total %d, balance %d%s.</p>' % (
            n["invoice_id"], c["month"], c["due_date"], c["total"], c["balance"],
            ", was %d before" % c["old_total"] if "old_total" in c else "")
        body += table(["Item", "Amount"], [[esc(line_text(x)), x["amount"]] for x in c["lines"]])
    return body


def staff_notifications(db, user):
    names = {t["id"]: t["name"] for t in money.scoped_tenants(db, user)}
    body = action("tick", "/api/notifications/tick", "Run a tick")
    body += "<h2>Outbox</h2>" + table(
        ["Tenant", "Kind", "Invoice", "Status", "Attempts", "Last error"],
        [[esc(names[r["tenant_id"]]), KIND_NAMES[r["kind"]],
          '<a href="/invoices/%d">Invoice %d</a>' % (r["invoice_id"], r["invoice_id"]), r["status"], r["attempts"],
          esc(r["last_error"] or "")] for r in notify.list_outbox(db, user)])
    if user["role"] == "owner":
        rules = notify.get_rules(db, user)
        inner = ""
        for key, label in (("before_days", "Days before the due date (0 to 30)"),
                           ("overdue_every_days", "Days between overdue notices (1 to 30)"),
                           ("send_time", "Send time (HH:MM)"), ("quiet_start", "Quiet from (HH:MM)"),
                           ("quiet_end", "Quiet until (HH:MM)"), ("timezone", "Time zone"),
                           ("max_attempts", "Delivery attempts (1 to 10)"),
                           ("retry_minutes", "Minutes between attempts (1 to 1440)")):
            whole = key in notify.RANGES
            inner += field("rules", key, label, "number" if whole else "text", rules[key],
                           ' data-type="int"' if whole else "")
        body += form("rules", "Rules", "/api/notification-rules", inner, "Save rules", "PUT")
    return body


def notifications_page(db, session, ids, query):
    user = session["user"]
    core.need(user, "owner", "caretaker", "tenant")
    body = tenant_notifications(db, user) if user["role"] == "tenant" else staff_notifications(db, user)
    return layout("Notifications", body, session)


PAGES = [(re.compile(p), fn) for p, fn in [
    (r"/app", app_page), (r"/properties", properties_page), (r"/properties/([0-9]{1,18})", property_page),
    (r"/periods/new/readings", readings_page), (r"/periods/([0-9]{1,18})/readings", readings_page),
    (r"/periods/([0-9]{1,18})", period_page), (r"/receipt/([0-9]{1,18})/([0-9]{1,18})", receipt_page),
    (r"/my", my_page), (r"/invoices", invoices_page), (r"/invoices/([0-9]{1,18})", invoice_page),
    (r"/tenants/([0-9]{1,18})", tenant_page), (r"/overview", overview_page), (r"/dashboard", dashboard_page),
    (r"/notifications", notifications_page)]]


def find(path):
    """(function, ids, public) for a page path, else None."""
    if path == "/":
        return login_page, [], True
    for pattern, fn in PAGES:
        match = pattern.fullmatch(path)
        if match:
            return fn, [int(g) for g in match.groups()], False
    return None
