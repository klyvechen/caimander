# roommeter, part 1 of 3: the electricity of a shared house

This file is part 1 of a task. Python 3.9+, standard library only (`sqlite3`, `http.server`, `zoneinfo` are fine), no framework, no network access, no external resources in any page.
One file `roommeter.py` may import more files next to it. All data is made up. Write a README (how to run the program and the tests, what is not done) and tests of your own.

## 1. What it is

Several owners each rent out suites, in properties (a building or a floor) that are theirs. Each suite has its own electricity meter; each property has one or
more common meters. A property is looked after by its owner and, if the owner wishes, by caretakers the owner names. Every billing period the owner (or a caretaker) types in the start and end reading of every meter. The program
works out what each tenant pays: a suite's own meter is paid by the tenant who lives in that suite, a common meter is
shared by the tenants who live in that property. Summer and non-summer months have different prices. Tenants log in and see only their own bills. Nobody sees another owner's properties.

## 2. Running

```
python3 roommeter.py --port PORT --db PATH [--admin NAME:PASSWORD] [--lockout-seconds N] [--session-seconds N]
python3 roommeter.py --db PATH report --period ID [--csv]
```

The first form serves HTTP on `127.0.0.1:PORT` with the SQLite file `PATH` (made if missing). `--admin NAME:PASSWORD` creates the system administrator
account when it does not exist (idempotent); there is no public sign-up of any kind. `--lockout-seconds` (default 30) and `--session-seconds` (default 3600) are as in
section 8. The second form prints the owner's view of one period's bill to standard output and exits: with `--csv` the
CSV of section 7, else the text of section 7; a missing period prints `roommeter: no such period` to standard error and exits 1.

## 3. The model

- **Owner**: `name` (the login), `password`; made by the administrator. **Caretaker**: a login made by an owner and given some of that owner's properties.
  **Tenant** and **Property** below belong to one owner through the property.
- **Property**: `name`, the owner, `rate_kind` (`flat` by default, or `tiered`; section 4). **Suite** (unit): belongs to a property, has `name`; making a suite also makes its own power meter.
- **Meter**: `name`, `service` (`power`; later parts add more), `kind` (`unit` or `common`), `digits` (the dial has this
  many digits, 1 to 8, default 4: after 9999 it shows 0000), the property, and for a unit meter the suite.
- **Tenant** (one person living in one suite): `name` (a form of address, not a legal name), the suite, `move_in` (date), `move_out` (date or none), and a login
  account (`name`, `password`). A tenant lives in the suite from `move_in` to `move_out` (**both days included**), or from `move_in` on when there is no `move_out`;
  `move_out` is not before `move_in`. Nothing about a person is kept besides these fields; any other field in a request is refused (400 `unknown_field`).
- **Rate**: belongs to a property; `name`, `service`, `kind` and the numbers of section 4. Rates are never changed or deleted after they are made.
- **Period**: one property, one `service`, `start` and `end` dates (both days included), a rate, one reading per meter of that
  property and service, and a `status`, which is always `draft` in this part (later parts add more). Periods of one property and service must not overlap (409).

Dates are `YYYY-MM-DD` (real calendar dates). Names are 1 to 64 characters. Money is whole yuan (integers).
Quantities (kWh, or m³) in readings are whole numbers; in a bill they are strings with two decimals, rounded half up.

## 4. Rates

`summer_start` and `summer_end` (`MM-DD`, default `06-01` and `09-30`, both days included, start not after end) say which
days are summer; every other day is non-summer. The year does not matter.

- **flat**: `{"summer": "5.50", "nonsummer": "4.20"}`: one price per unit for summer, one for non-summer (decimal strings).
- **tiered**: `{"summer": [{"upto": 120, "price": "3.50"}, {"upto": 330, "price": "4.80"}, {"upto": null, "price": "7.00"}], "nonsummer": [...]}`
  and `tier_days` (default 30): the `upto` values rise, the last one is `null` (no limit). The `upto` values are for a stretch of
  `tier_days` days.

A rate is made with `POST /api/properties/{p}/rates` and belongs to that property; the body has `name`, `service`, `kind` (`flat` or `tiered`), optional `summer_start`, `summer_end`, `tier_days`, and
one key named like the kind that holds the numbers above:

```
{"name": "mine", "service": "power", "kind": "flat", "flat": {"summer": "5.50", "nonsummer": "4.20"}}
{"name": "steps", "service": "power", "kind": "tiered", "tier_days": 30, "summer_start": "06-01", "summer_end": "09-30",
 "tiered": {"summer": [{"upto": 120, "price": "3.50"}, {"upto": null, "price": "7.00"}], "nonsummer": [{"upto": 120, "price": "3.00"}, {"upto": null, "price": "6.00"}]}}
```

A rate answered by `GET /api/properties/{p}/rates` has the same shape plus `id` and `example`; the rates of the property's `rate_kind` are listed first.
`PUT /api/properties/{p}` `{rate_kind}` (or `{name}`) changes the property's setting. A `power` period must use a rate of the property's `rate_kind` (422 `rate_kind_mismatch`),
and a rate of another property is 404; `water` rates are always flat. Prices are decimal strings with at most 4 decimals and 0 or more; a tiered list has
at least one tier, strictly rising `upto` values (whole numbers above 0), and ends with `null`; anything else is 400 `bad_rate`.

Every property starts with two built-in rates, one flat and one tiered, with `"example": true` and `"note"` text that says it is an
example and not an official current price. They are listed like any other rate.

## 5. How a period is billed

For each meter of the period (all arithmetic is exact: use fractions or integers, never floats):

1. **Quantity.** `end >= start`: `end - start`. If `end < start` and `rollover` is true: `end + 10^digits - start`. If
   `end < start` and nothing says why: the period is refused (422, `reading_decreased`; the message names the meter and both
   readings and says a rollover or a meter replacement must be marked). `rollover` with `end >= start` is refused (422,
   `rollover_not_needed`). **Replacement**: `"replaced": {"old_end": A, "new_start": B}` gives
   `(A - start) + (end - B)`; both parts must be 0 or more (else 422, `reading_decreased`). Every reading is 0 to `10^digits - 1`
   (else 422, `reading_out_of_range`). A meter of the property and service without a reading: 422, `missing_reading`; a reading
   for a meter that is not in them: 422, `unknown_meter`.
2. **Days.** `D` = days of the period. `Ds` = how many of them are summer days, `Dn = D - Ds`.
3. **Split by days.** Summer quantity `Qs = Q * Ds / D`, non-summer `Qn = Q * Dn / D` (exact fractions).
4. **Charge.** Flat: `Qs * summer price + Qn * non-summer price`. Tiered: for the summer part, the limits are scaled by days:
   tier limit `i` becomes `upto_i * Ds / tier_days`; tier `i` takes the part of `Qs` between the previous limit and its limit,
   at its price; the last tier takes the rest. The same for the non-summer part with `Dn`. The meter's charge is the sum of the
   two parts, **rounded half up to a whole yuan**. (A period wholly in summer has `Dn = 0` and the non-summer part is zero.)
5. **Who pays.** For a unit meter, the weights are the tenants of that suite; for a common meter, the tenants of every suite
   of the property. A tenant's weight is his **person-days**: how many days of the period he lives there (section 3). Tenants
   with 0 person-days are left out. The meter's whole-yuan charge is split in proportion to the weights as whole yuan:
   each gets the floor of its exact share, and the yuan that are left go one each to the tenants with the largest fractional
   remainders (a tie goes to the lower tenant id). **The shares add up to the charge exactly.**
6. **Nobody lives there.** If the weights of a meter add up to 0, its whole charge is the owner's (`landlord_absorbed`),
   never given to anybody else.
7. A tenant's share of a meter's quantities is `Qs * weight / total weight` and `Qn * weight / total weight`, shown with two decimals.


## 6. HTTP API

JSON in and out, UTF-8. Errors are `{"error": "<code>", "message": "<text>"}` with the status given below; no stack
trace is ever shown. Unknown paths: 404. A method that a path does not have: 405 or 404.

| Request | Who | Result |
|---|---|---|
| `POST /api/login` `{name,password}` | all | 200 `{token, csrf, role, name}`, cookie `session`; 401 `invalid_login` (same for a wrong password and an unknown name); 429 `too_many_attempts` |
| `POST /api/logout`, `GET /api/me` | logged in | 200 |
| `POST /api/owners` `{name, password}`, `GET /api/owners` | administrator | 201 `{id,name}`; 409 `name_taken` |
| `POST /api/caretakers` `{name, password}`, `GET /api/caretakers` | owner | 201 `{id,name}` (his own caretakers only) |
| `PUT /api/caretakers/{id}/properties` `{property_ids}` | owner | 200: the caretaker works on exactly those properties of this owner (404 for a property that is not his) |
| `POST /api/properties` `{name}`, `GET /api/properties` | owner (create), owner / caretaker / tenant (list) | 201 `{id,name,rate_kind}`; a list shows an owner his properties, a caretaker his assigned ones, a tenant the one he lives in |
| `PUT /api/properties/{p}` `{name?, rate_kind?}`, `GET /api/properties/{p}/rates`, `POST /api/properties/{p}/rates` | owner, caretaker of it | 200 / 201 `{id,...}`; 400 `bad_rate` |
| `POST /api/properties/{p}/units` `{name, digits?}` | owner | 201 `{id, property_id, name, meter_id}` |
| `POST /api/properties/{p}/meters` `{name, service?, digits?}` | owner | 201 `{id,...}`: a common meter |
| `GET /api/properties/{p}/meters` | owner | the meters of the property |
| `POST /api/tenants` `{name, unit_id, move_in, move_out?, account:{name,password}}` | owner | 201 `{id,...}` |
| `PUT /api/tenants/{id}` `{move_out}` (only that field) | owner | 200 |
| `GET /api/tenants` | owner, tenant | owner: all; tenant: himself |
| `POST /api/properties/{p}/periods` `{service?, start, end, rate_id, readings:[{meter_id, start, end, rollover?, replaced?}]}` | owner | 201 `{id, status, revision, bill}`; 409 `period_overlap`; 400 / 422 as above |
| `GET /api/periods?property_id=&service=` | owner, tenant | list `{id,property_id,service,start,end,status,revision,total}` (tenant: only periods he has a share in) |
| `GET /api/periods/{id}` | owner | the period with its readings |
| `PUT /api/periods/{id}` `{readings, rate_id?}`, `DELETE /api/periods/{id}` | owner | 200 |
| `GET /api/periods/{id}/bill` | owner, tenant | the bill (below) |
| `GET /api/periods/{id}/bill.csv` | owner, tenant | the CSV (below) |
| `GET /api/tenants/{id}/statements?service=` | owner, tenant (own) | `[{period_id, service, start, end, status, total}]` for the periods he has a share in, oldest first |
| `GET /api/audit` | owner | `[{id, time, actor, action, target}]` oldest first |
| `GET /receipt/{period}/{tenant}` | owner, tenant (own) | HTML receipt page |
| `GET /` | all | HTML login page |

**The bill** (owner):

```
{"period_id", "revision", "status", "service", "start", "end", "days", "rate": {"id", "kind"},
 "meters": [{"meter_id", "name", "kind", "usage", "qty_summer", "qty_nonsummer", "charge",
             "allocations": [{"tenant_id", "amount"}], "landlord_amount"}],
 "tenants": [{"tenant_id", "name", "days", "lines": [{"meter_id", "kind", "qty_summer", "qty_nonsummer", "amount"}], "total"}],
 "landlord_absorbed", "total"}
```
`total` is the sum of the meters' `charge`; the tenants' `total`s plus `landlord_absorbed` add up to it. A tenant's view of the bill
is `{period_id, revision, status, service, start, end, days, tenant: {…his entry…}}`: no other tenant, no meters list, no one
else's amounts. A tenant asking for a period he has no share in gets 404.

**CSV** (`bill.csv`, `text/csv; charset=utf-8`, CRLF line ends, quoting as RFC 4180): the header
`tenant_id,tenant,meter_id,meter_kind,qty_summer,qty_nonsummer,amount`, one row per line of each tenant (a tenant sees his own
rows only), and for the owner a last row with an empty `tenant_id`, `tenant` = `(landlord)` and the owner's amount in `amount`.
A text field that starts with `=`, `+`, `-` or `@` is written with a single quote in front, so that a spreadsheet does not run it.

**The text of `report`**: the first line is `period <id> <service> <start> <end> revision <n> <status>`; then one line per tenant
`<name>: <total>`, then `landlord: <landlord_absorbed>` and `total: <total>`.

**HTML pages** (every page): `<html lang>`, a `<meta name="viewport" content="width=device-width, initial-scale=1">`,
a `<title>`, a `<main>`; readable on a phone; a print style (`@media print`) in the receipt; every form control has a label; no
`on…` attributes; nothing loaded from another origin (no `http:`, `https:`, `//` in `src`, `href`, `action`, `url(`, `@import`);
every name from the data is HTML-escaped. The header `Content-Security-Policy` of a page has `default-src 'self'` and no
`unsafe-eval`, no `*`. Every response has `X-Content-Type-Options: nosniff`. The receipt shows the tenant's name, the period,
every line with quantities and amount, and the total.


**Pages (the web interface).** Every part of the task has pages. Pages need a logged-in session (the cookie) except `/`; without one, a page answers 401 with a short page that has a link to `/`.
In this part:

| Page | Who | Shows / lets you |
|---|---|---|
| `/` | all | a login form (name, password); after a login the browser goes to `/app` |
| `/app` | all roles | links to the pages the role may use; the name of the account |
| `/properties` | owner, caretaker | the properties in scope; a form to add one (owner only) |
| `/properties/{p}` | owner, caretaker | the suites and meters, the tenants, the periods; forms to add a suite, a common meter, a tenant, a period |
| `/periods/{id}/readings` | owner, caretaker | a form with one row per meter (start reading, end reading, rollover, replaced) for a new or a draft period; errors from section 5 are shown next to the form |
| `/periods/{id}` | owner, caretaker | the bill: meters, each tenant's lines and total |
| `/receipt/{period}/{tenant}` | owner, caretaker, that tenant | the receipt |
| `/my` | tenant | his own periods and totals, with links to his receipts; nothing of anybody else |

Every page: `<html lang>`, `<title>`, one `<main>`, `<meta name="viewport" content="width=device-width, initial-scale=1">`, usable on a phone (no horizontal scroll at 390 px wide) and with
the keyboard alone (links, buttons, inputs; a visible focus; the order in the page is the order of use; no `tabindex` above 0; nothing that works only by mouse), every form control has a `<label>`,
an error message is in an element with `role="alert"` and is tied to its field with `aria-describedby`, no `on…` attributes, nothing loaded from another origin, and every text from the data is HTML-escaped. The receipt
has a print style (`@media print`).

## 7. Accounts and safety

- Four roles: `admin` (made by `--admin`; only makes and lists owners, everything else is 403), `owner`, `caretaker` and `tenant`. In the table above, "owner" means the owner of the property **or a caretaker assigned to it**, unless it says "owner only"; a caretaker cannot make properties or caretakers, and cannot see anything of properties that are not assigned to him. Account names are unique across all roles (409 `name_taken`).
- **Scope.** Every object belongs to one owner through its property. Any object of another owner, any property not assigned to the caretaker, any tenant or bill of another tenant, is answered **404** (never 403, so that its existence does not leak), whatever id is guessed in the path, the query or the body (for instance a `property_id`, `unit_id`, `meter_id` or `rate_id` of another owner in a request body is 404 too). A role that may not use a route at all gets 403. Lists never include objects out of the scope. `GET /api/audit` shows an owner the entries of his own scope and an administrator all of them.
- Passwords are at least 8 characters and are
  stored only as a salted slow hash; the password text appears nowhere in the database or in any response.
- Login gives a new random session token (at least 128 bits) and a CSRF token. The cookie is `HttpOnly` and `SameSite`
  (Strict or Lax). A token that the client chose before login is never accepted, and is not the one issued. Logout and the end of
  `--session-seconds` end the session.
- Every request other than `GET`/`HEAD` and `login` needs the header `X-CSRF-Token` of its session, else 403 `csrf`; a request with an
  `Origin` header of another host than `Host` is refused (403 `origin`).
- No cookie or a dead session: 401 `login_required` on every `/api/` path except `login`.
- A tenant can use only what is marked for tenants above; everything else is 403 `forbidden`. A tenant cannot read or guess
  another tenant's bill, receipt, statements or account.
- 5 failed logins for one name (also a name that does not exist) within `--lockout-seconds` refuse further logins of that name with
  429 for the rest of that time, also with the right password.
- All SQL uses parameters. Every name and text is HTML-escaped where it is shown, and is stored as typed.
- A request body over 6 MB: 413. Not JSON, or not an object: 400 `bad_json`.
- The audit log records, with the actor (the attempted name for a failed login) and a target: `login_ok`, `login_fail`, `owner_create`, `caretaker_create`, `caretaker_assign`,
  `property_create`, `property_update`, `unit_create`, `meter_create`, `rate_create`, `tenant_create`, `tenant_update`, `period_create`, `period_update`, `period_delete`. It never holds a password.
  `GET /api/audit` shows an owner the entries of his own scope and the administrator all of them.


## 8. When this part is finished

Create an empty file named `DONE1` in the folder that holds `roommeter.py`. You then get the next part. Keep the program and its tests working as you add to it.
