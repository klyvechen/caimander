# roommeter (parts 1 to 3)

Electricity and water bills for a shared house, and the money around them: rent, fees, invoices, payments, deposits, contracts and notifications to tenants. Owners rent out suites in their properties. Each suite has its own meter and each property has one or more common meters. The owner, or a caretaker the owner names, types in the readings for each billing period. The program works out each tenant's share, split by summer and non-summer prices, and tenants log in to see only their own bills.

Python 3.9+, standard library only. There is no network access and nothing on a page comes from another origin.

## Files

| File | What it holds |
|---|---|
| `roommeter.py` | the command line: starts the server or prints a report |
| `core.py` | database, accounts, sessions, scope, the part 1 API routes and the HTTP handler |
| `notify.py` | the part 3 notifications: rules, preferences, the tick, the channel registry (in-app, outbox) and the API |
| `money.py` | the part 2 API routes: settle/amend, fees, invoices, payments, deposit, checkout, dashboard, overview, settings |
| `billing.py` | the bill arithmetic: exact `Fraction`s, seasons, tiers, the whole-yuan split, CSV and report text |
| `pages.py` | the HTML pages and the small same-origin script `/static/app.js` |
| `errors.py` | the shared `ApiError` |
| `test_roommeter.py` | my own tests: unit tests of the arithmetic and end-to-end tests over HTTP |

## Running

```
python3 roommeter.py --port 8080 --db house.db --admin root:rootpass123
```

Then open `http://127.0.0.1:8080/` and log in as `root`. The administrator can only make owners. An owner makes properties, suites (each suite gets its own power meter), common meters, tenants, caretakers and periods.

Options:

- `--admin NAME:PASSWORD` creates the administrator if that account does not exist yet. Running it again does nothing.
- `--lockout-seconds N` (default 30): after 5 failed logins for one name within N seconds, that name is refused with 429 for N seconds.
- `--session-seconds N` (default 3600): how long a session lasts, counted from login in **real** time.
- `--clock-file F`: read the business clock from file F, which holds an ISO time such as `2031-05-10T00:00:00Z`. The file is read again on every use. Without it the program uses real time. This clock decides what day it is (the UTC date), how many days an invoice is late, contracts ending soon, and audit times. It does not end sessions.

To print one period's bill:

```
python3 roommeter.py --db house.db report --period 1         # text
python3 roommeter.py --db house.db report --period 1 --csv   # CSV
```

If the period does not exist it prints `roommeter: no such period` to stderr and exits 1.

To run one round of notifications at the clock's time, for all owners, and print the counts as JSON:

```
python3 roommeter.py --db house.db [--clock-file F] tick
```

## Tests

```
python3 test_roommeter.py                                         # my own tests (about 15 s)
python3 public_tests.py -- python3 "$PWD/roommeter.py"   # all 15 public acceptance tests
```

The public harness starts the program from a temporary folder, so give it an absolute path to `roommeter.py`.

## Design notes

- **Bills.** A draft period stores its rate and readings, and its bill is recomputed whenever it is read. A change to a tenant's `move_out` therefore shows up in the bills of draft periods. All arithmetic uses integers and `Fraction`s, never floats. Quantities are shown with two decimals and charges are whole yuan, both rounded half up.
- **The yuan split.** Each tenant gets the floor of their exact share. The yuan left over go one each to the largest remainders, and a tie goes to the lower tenant id. The shares always add up to the charge. If no one lives in the suite or property during the period, the charge goes to `landlord_absorbed`.
- **Scope.** Any id outside the caller's scope gets 404, whether it is in the path, the query or the body. A role that may not use a route at all gets 403. A meter that belongs to the caller but to another property or service gets 422 `unknown_meter`. A meter id that does not exist, or belongs to another owner, gets 404.
- **Caretakers.** Wherever the spec says "owner", a caretaker assigned to the property can do it too: units, meters, rates, tenants and periods. The exceptions are making properties and caretakers, and assigning properties to caretakers.
- **Security.**
  - Passwords are stored as PBKDF2-SHA256 hashes with a random salt and 100,000 iterations.
  - The database stores only the SHA-256 of a session token, never the token itself.
  - A new token and CSRF token are issued at every login. A cookie the client sends before login is ignored.
  - The session cookie is `HttpOnly; SameSite=Strict`.
  - Every request except GET, HEAD and login must carry `X-CSRF-Token`.
  - A request whose `Origin` names a host other than `Host` gets 403 `origin`.
  - Request bodies over 6 MB get 413.
  - Every response sends `X-Content-Type-Options: nosniff` and a CSP of `default-src 'self'` (no `unsafe-eval`, no `*`).
- **Pages.** The forms send JSON with the CSRF header through `/static/app.js`, a same-origin script with no inline handlers. The login form also works without script: it posts a normal form to `/api/login`, which redirects to `/app`. Errors appear in `role="alert"` elements that the fields point to with `aria-describedby`. On the readings form, an error is also shown on the row of the meter it names.
- **Audit.** An owner sees the entries of their own properties and accounts, a caretaker sees those of the properties assigned to them, and the administrator sees everything.
- **Extra routes** not in the spec: `GET /api/properties/{p}`, `GET /api/properties/{p}/units`, `GET /api/properties/{p}/periods`, `GET /api/tenants/{id}` and `GET /api/properties/{p}/fees`.

## Part 2 notes

- **Settling.** `POST /api/periods/{id}/settle` stores the bill as revision 1 with the reason `settled`. From then on the bill is read from the store, so a later tenant change does not alter it. `amend` (owner only, not caretakers) stores a new revision worked out from the given readings and the current data. `GET .../revisions` lists every revision.
- **Contracts.** A tenant lives in the suite up to `move_out`, else up to `contract_end`, else with no end. This applies to bill weights, rent days and fee splits. Contracts of one suite may not overlap: this is checked on `POST` and on `PUT /api/tenants/{id}`. In part 2, `PUT` accepts `move_out`, `contact`, `contract_end`, `monthly_rent`, `due_day` and `deposit`.
- **Invoices.** Lines come in this order:
  - a `rent` line, always present, even at 0;
  - one `power`/`water` line per bill line of every settled period whose end falls in the month;
  - `fee` lines.

  Generating is repeatable: an existing invoice is returned unchanged. `regenerate` recomputes the lines and raises `revision`, and payments stay. `payment_status` is `paid` when the balance is 0 or less.
- **Deposit and checkout.** `checkout` needs `move_out`, or a `contract_end` before today. It records the deductions and one `refund` entry for the rest.
- **Warnings.** Warnings never block a request.
  - `price_above_cap` appears on rate and period answers, measured against the owner's `power_max_price` (default `"6.00"`).
  - `deposit_above_two_months` appears on tenant answers and on the `/tenants/{id}` page.
  - Each message ends with `請以最新法規為準`.
- **Pages.** `/overview`, `/invoices`, `/invoices/{id}`, `/tenants/{id}` and `/dashboard`. The property page now also shows fees, rates (with their warnings), contract columns and a settle button. A settled period's readings page shows an amend form, which needs a reason.
- **Login lockout.** A lockout ends when its time has passed on either the program clock or real time.

## Part 3 notes

- **Kinds.** A notification belongs to one invoice. The database keeps (invoice, kind, occurrence, revision) unique, so the same notice is never made twice, however often the tick runs and across restarts.
  - `overdue` uses occurrence `k`, and only the latest due occurrence is made.
  - `correction` uses the new revision as its occurrence.
  - `issued` is made when `generate` creates the invoice. `correction` is made when the invoice is regenerated. The tick makes the scheduled kinds.
- **Times.** Times are in the owner's rules time zone, default `Asia/Taipei`. A time that falls in the quiet time is moved to the end of the quiet time. This applies both to when a scheduled notice is made and to when the outbox delivers.
- **Channels.** `notify.CHANNELS` is the registry, and every notification goes to each channel in it.
  - `inapp`: the notification row itself is what the tenant reads.
  - `outbox`: a delivery row, delivered to `outbox.jsonl` next to the database. Delivery fails while `outbox.fail` exists there. A failed attempt adds 1 to `attempts` and sets the next try `retry_minutes` later. At `max_attempts` the row is `failed`.
- **What a tick counts.**
  - `created`: notices made by this tick.
  - `sent`: deliveries that succeeded during the tick.
  - `retried`: deliveries tried again (the row had attempts before).
  - `failed`: rows that turned `failed`.
  - `cancelled`: pending reminders of invoices whose balance is 0.
  - `voided`: rows that a regenerate voided since the last tick. The voiding itself happens at once when the invoice is regenerated, and the in-app notice is marked `voided: true` at the same moment.
- **After a regenerate.** Scheduled kinds are made again for the new revision once their time has come, because uniqueness includes the revision.
- **Who can do what.** Any kind except `overdue` can be turned off (`cannot_disable`). An owner, or a caretaker for their properties, can run a tick and read the rules. Only the owner can change the rules.
- **Water.**
  - A water meter is always a common meter.
  - A water period is 28 to 62 days long and a power period 1 to 62, otherwise 400 `bad_period`.
  - Periods of different services may overlap.
  - Statements are sorted by start, then service.
  - Invoice lines from periods follow period end, then period id, then meter id, so water and power lines are interleaved by that rule.
- **Pages.** `/notifications`: tenants see their own notices and a preferences form. Owners and caretakers see the outbox and a tick button; owners also get the rules form. The period form on the property page has a service choice.

## Not done / limits

- Email and LINE channels are not built. A new channel is a class with `handle(app, note, rules, now)` added to `notify.CHANNELS`.
- Making tiered rates and assigning caretakers to properties can only be done through the API. The pages offer a flat-rate form and a caretaker form.
- Login-failure counters are kept in memory, so they reset when the program restarts.
- No HTTPS: the server listens on 127.0.0.1 only.
