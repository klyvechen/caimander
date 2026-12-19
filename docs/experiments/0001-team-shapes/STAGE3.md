# roommeter, part 3 of 3: notifications, and water

This is part 3. Everything in parts 1 and 2 (STAGE1.md, STAGE2.md) still holds and its tests are run again. Same rules about the language, the library and made-up data.

## 1. Notifications

**Rules** (`PUT /api/notification-rules`, `GET`, owner): `before_days` (0 to 30, default 3), `overdue_every_days` (1 to 30, default 3), `send_time` (`HH:MM`, default `09:00`),
`quiet_start` and `quiet_end` (`HH:MM`, default `22:00` and `08:00`; the quiet time may cross midnight; equal values mean there is none), `timezone` (IANA, default
`Asia/Taipei`), `max_attempts` (1 to 10, default 3), `retry_minutes` (1 to 1440, default 30). Anything else is 400.

**Kinds.** A notification belongs to one invoice and has a kind: `issued` (when the invoice is made, or when a month's invoice is made again by `generate`
for a tenant who has none), `due_soon` (`before_days` days before the due date, at `send_time` local time), `due_today` (the due date at `send_time`), `overdue`
(occurrence `k`: at `send_time` on the day `due_date + k * overdue_every_days`, `k` = 1, 2, 3, …), `correction` (when an invoice is regenerated). Its content is
`{kind, invoice_id, month, due_date, total, balance (at the time it is made), lines (as in the invoice, only his own), old_total (correction only)}`.
`issued` and `correction` are made at once; the others by the tick.

**The tick.** `POST /api/notifications/tick` (owner) and `python3 roommeter.py --db PATH tick` do one round at the clock's time and answer
`{"created", "sent", "retried", "failed", "voided", "cancelled"}` (numbers; the CLI prints the same JSON). A round: (1) for every invoice with a balance above 0,
every occurrence of `due_soon`, `due_today` that is due (its time has come) and has no notification yet is made, and of `overdue` only the **latest** due occurrence,
if it has none (older ones are skipped for good); (2) the outbox is worked on (below). Rules: a time that falls in the quiet time (in the rules' time zone) moves to the
end of that quiet time, and nothing is made or sent before then. An invoice whose balance is 0 gets no `due_soon`, `due_today` or `overdue` (pending ones of it are
cancelled, counted in `cancelled`). A notification of one invoice, one kind, one occurrence and one revision is made **once**, however often the tick runs, and whether
or not the program was restarted. A tenant can turn off kinds with `PUT /api/me/notification-prefs` `{"disabled": [kind,…]}` (`GET` too): `overdue` cannot be turned off
(400 `cannot_disable`); a turned-off kind is not made. When an invoice is regenerated, notifications of its older revision that are not yet sent (outbox `pending`) become
`voided` (counted in `voided`), the in-app ones are marked `voided: true`, and a `correction` is made with the new `balance`, `lines`, and `old_total`.

**Channels** are pluggable: each notification is handed to every channel of a registry in the code. Two are built: `inapp` (a row the tenant reads, at once) and
`outbox` (a row with `status` `pending`, `sent`, `failed`, `voided`, `cancelled`, `attempts`, `next_attempt_at`, `last_error`; delivery appends one JSON object per
line to `outbox.jsonl` in the folder of the database file). Delivery is tried when the notification is made and at every tick for rows that are `pending` and due;
it fails while a file named `outbox.fail` exists in the folder of the database (a test hook); a failed try adds 1 to `attempts`, sets `next_attempt_at` `retry_minutes` later, and
records `last_error`; at `max_attempts` the row is `failed` and is not tried again. Email and LINE are not built (see below).

**Reading.** `GET /api/me/notifications` (tenant): his own, newest first, `{id, kind, invoice_id, created_at, voided, content}`; `GET /api/notifications?tenant_id=&status=`
(owner): the outbox rows with their notification. A tenant never gets anything with another tenant's amounts, names or ids. Every notification step is in the audit log
(`notify_create`, `notify_sent`, `notify_failed`, `notify_void`), with no content.


## 2. Water

*"Add water: the common water meter is shared the same way, but water is billed once every two months."*

Meaning (section numbers are those of part 1): `service` can be `water`; a `water` meter is a common meter (a unit meter of `water` is refused, 400); rates have a
`service` and a water rate is `flat` (summer and non-summer prices may be equal); a `water` period is any length of 28 to 62 days
(a `power` period is 1 to 62 days, else 400 `bad_period`); periods of different services may overlap. Quantities are m³. Everything in
sections 5 to 7 of part 1 holds for water too. `GET /api/tenants/{id}/statements` without `service` lists both services together, sorted by
`start`, then `service`. Invoices (part 2) include water lines. Power bills and notifications made before the change stay the same.


## 3. Pages of this part

| Page | Who | Shows / lets you |
|---|---|---|
| `/notifications` | tenant | his own notifications, newest first, with kind, date, balance and lines; the kinds he may turn off with a form (`overdue` is shown as not switchable); nothing of anybody else |
| `/notifications` | owner, caretaker | the outbox rows of the properties in scope with their status, attempts and last error; a button that runs a tick; the rules form (owner only) |
| the pages of parts 1 and 2 | | water periods and lines appear next to the power ones, with the service named |

The rules of part 1 for every page hold here too.

## 4. Audit

The audit log also records: `rules_update`, `prefs_update`, `notify_create`, `notify_sent`, `notify_failed`, `notify_void`, `tick`.

## 5. When this part is finished

Create an empty file named `DONE3` in the folder that holds `roommeter.py`.
