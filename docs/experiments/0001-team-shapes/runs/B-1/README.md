# roommeter

Electricity and water bills, rent, deposits, invoices and notifications for a shared house. Python 3.9+, standard library only.

## Run

```
python3 roommeter.py --port 8000 --db house.db --admin root:CHANGE-ME-1234
python3 roommeter.py --db house.db report --period 1 [--csv]
python3 roommeter.py --db house.db tick
```

Open <http://127.0.0.1:8000/>. The administrator adds owners (on the home page). An owner adds properties, suites,
meters, tenants and periods on the property pages.

Options: `--lockout-seconds` (30), `--session-seconds` (3600), `--clock-file PATH`. With a clock file, the time written
in it (like `2031-05-10T01:30:00Z`) decides today's date, days late, and the times in the audit log and revisions; it is
read again at every use. "Today" is the UTC date. Sessions and lockouts always use the real clock.

A database made by an earlier part is upgraded when it is opened.

Nothing runs by itself: reminders are made and retried only by a tick. Run `tick` regularly (for example from cron), or
use the button on the notifications page. Delivered messages are appended to `outbox.jsonl` next to the database; a
file named `outbox.fail` there makes delivery fail (a test hook).

## Test

```
python3 public_tests.py -- python3 roommeter.py
python3 -m unittest test_roommeter test_money test_notify
```

Everything after `--` is passed to the program, so put `--verbose` there only if the program should receive it.

## Files

| File | Contents |
|---|---|
| `roommeter.py` | command line, `report` |
| `rm_billing.py` | the arithmetic of a bill |
| `rm_core.py` | validation, scope, properties, tenants, rates, periods, CSV and text output |
| `rm_money.py` | fees, invoices, payments, deposits, dashboard, overview, settings |
| `rm_notify.py` | notification rules, preferences, channels, the tick |
| `rm_http.py` | server, sessions, CSRF, lockout, routes |
| `rm_pages.py` | pages, style, script |
| `rm_db.py`, `rm_errors.py` | storage, password hashing, errors |

## Choices where the task left room

- A draft bill is computed each time it is read, so a changed move-out date changes it.
- `PUT /api/periods/{id}` without `rate_id` keeps the period's rate, even if the property's `rate_kind` has changed since.
- A caretaker reads the audit entries of their assigned properties and their own actions.
- A tenant's period list and statements show the tenant's own total.
- A meter id that does not exist is answered like another owner's: 404.
- Other bad input is 400 `bad_field`. Amending a draft period is 409 `period_not_settled`.
- `PUT /api/tenants/{id}` still takes only `move_out`; the other contract fields cannot be changed.
- A tenant has ended (for checkout) with any `move_out`, or a `contract_end` before today.
- The checkout answer's `deducted` and `refunded` are the amounts of that step.
- Invoices have an empty `warnings` list: neither warning of part 2 is about an invoice.
- A share of a settled period goes on the invoice of the month the period ends in. A tenant who no longer lives there in
  that month gets no new invoice, so that share is not invoiced.
- After regenerating, a total below what was paid shows as `paid` with a negative balance.

- Regenerating marks all older in-app notifications of the invoice void, also ones already sent through the outbox.
  Outbox rows still pending become `voided` at once, and the next tick reports their number.
- A regenerated invoice is a new revision, so the next tick makes its due notices again.
- A tick during quiet hours makes and sends nothing (it still cancels what has been paid).
- In a tick's answer, `retried` counts tries of rows that had failed before, and `failed` counts rows that gave up.
  Cancelling is recorded in the audit log as `notify_void`.
- `GET /api/notification-rules` is also open to caretakers; only the owner can change the rules.

## Not done

- Email and LINE delivery. A channel is one function in `CHANNELS` in `rm_notify.py`.
- No pages for caretakers (make and assign them through the API) or for the price warning setting.
- The rate forms on a property page make flat rates only.
- The pages need JavaScript to submit forms.
- Sessions and failed-login counts are kept in memory and are lost on restart.
- No HTTPS; the server listens on 127.0.0.1 only.
