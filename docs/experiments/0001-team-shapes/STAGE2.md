# roommeter, part 2 of 3: the money around the electricity

This is part 2. Everything in part 1 (STAGE1.md) still holds and its tests are run again. Same rules about the language, the library and made-up data. This part adds the following; where it
changes something of part 1, it says so.

## 1. Running, and the clock

`python3 roommeter.py --port PORT --db PATH [--admin NAME:PASSWORD] [--lockout-seconds N] [--session-seconds N] [--clock-file PATH]` and
`python3 roommeter.py --db PATH [--clock-file PATH] report --period ID [--csv]`: the new option `--clock-file` is described in section 3.

## 2. Settling, and changing a settled period

Periods now have the status `settled` as well. A period is `draft` when it is made.

- `draft`: readings can be replaced (`PUT`) and the period deleted. The bill is worked out on every read.
- `settle`: stores the bill and makes it final. After that `PUT` and `DELETE` give 409 `period_settled`.
- `amend` (owner only, settled only, a non-empty `reason` is required, new readings are given): the bill of the period
  becomes the newly worked out one, with `revision` one higher. The old revisions stay and can be listed, each with its
  number, reason, total, time and who did it. Revision 1 is the settled one, with the reason `settled`.


**The tenant record grows.** A tenant now also has: `contact` (text, up to 100, optional), `contract_end` (date, not before `move_in`; optional: without it the contract has no end and no reminder),
`monthly_rent` (whole yuan, default 0), `due_day` (1 to 28, default 1), `deposit` (whole yuan, default 0). `POST /api/tenants` takes these fields too (and nothing else; any other field is 400 `unknown_field`).
`move_out` is not after `contract_end` when there is one. A tenant lives in the suite to `move_out`, else to `contract_end`, else without end. Two contracts of one suite must not overlap in the days
they live there (409 `contract_overlap`). `POST` and `PUT /api/tenants` answers carry `warnings` (below).

## 3. Rent, deposit, contracts, other fees, invoices

**Clock (`--clock-file`).** Every business time (what day it is, how many days late, the audit time, notifications) comes from one clock: the time in
the file named by `--clock-file PATH` (text like `2031-05-10T01:30:00Z`, read again at every use), or the real time when the option is
not given. The tests move this clock. Session lifetime uses real time.

**Invoices.** An invoice is for one tenant and one month `YYYY-MM`. `POST /api/invoices/generate` `{month}` (owner) makes the invoices of
all tenants who live in a suite on at least one day of that month, and returns them (201 `{invoices:[...]}`); a tenant that already has the
invoice for that month keeps it unchanged (the call is repeatable and makes no second one). An invoice has `lines`, the sum `total`, `due_date`
(the `due_day` of that month), `payments`, `paid`, `balance = total - paid`, `payment_status` (`unpaid`, `partial`, `paid`), `overdue_days`
(`max(0, today - due_date)` in days when the balance is above 0, else 0), `revision` (1) and `warnings`. Its lines, in this order:

1. `rent`: `monthly_rent` times the days he lives there in that month over the days of the month, rounded half up to a whole yuan (a full month: `monthly_rent`).
2. `power` / `water`: one line per line of his share in each **settled** period of a service whose `end` date is in that month (its current revision):
   `{type, period_id, meter_kind, qty_summer, qty_nonsummer, amount}`, in order of period `end`, then period id, then meter id.
3. `fee`: one line for each fee of his property that is on in that month. A fee is `POST /api/properties/{p}/fees` `{name, amount, mode, from_month, to_month?}`
   (owner); `mode` `per_unit`: every tenant who lives there in the month pays `amount`; `split`: `amount` is shared by the tenants of the
   property by person-days of that month, whole yuan, by the rule of section 5 of part 1 (point 5), and if nobody lives in the property that month, nobody pays.

`POST /api/invoices/{id}/regenerate` (owner) works the lines out again from the current data (for example after an amended period) and makes `revision` one
higher; payments stay. `POST /api/invoices/{id}/payments` `{amount, date}` (owner, `amount` above 0) adds a payment; one that would make `paid` more than `total`
is refused (422 `overpayment`). `GET /api/invoices?month=&tenant_id=&status=` (owner: all, `status` is a `payment_status` or `overdue`; tenant: his own) and
`GET /api/invoices/{id}` (owner, or the tenant it is for; any other tenant gets 404). `GET /api/invoices.csv?month=` (owner) has the header
`invoice_id,tenant_id,tenant,contact,month,total,paid,balance,payment_status,overdue_days`, one row per invoice, with the text rule of the CSV in part 1.

**Deposit.** `POST /api/tenants/{id}/deposit-entries` `{type, amount, date, item?, reason?}` (owner): `receive`; `deduct` (needs `item` of `rent_arrears`,
`power_arrears`, `damage`, and a non-empty `reason`, else 400); `refund`. The balance (received - deducted - refunded) must not go below 0 (422 `deposit_insufficient`).
`GET /api/tenants/{id}/deposit` (owner, or that tenant): `{entries, received, deducted, refunded, balance}`. `POST /api/tenants/{id}/checkout`
`{deductions: [{item, amount, reason}]}` (owner; the tenant must have `move_out` or a `contract_end` before today, else 409 `not_terminated`) records the deductions and
refunds the whole rest in one step; the answer has `deducted`, `refunded` and `balance` (0). A second checkout is 409 `already_checked_out`.

**Contracts and the dashboard.** `GET /api/dashboard` (owner): `{"today", "expiring": [{tenant_id, name, unit_id, contract_end, days_left}], "overdue": [{invoice_id, tenant_id, balance, overdue_days}]}`:
`expiring` are the tenants without `move_out` whose `contract_end` is 0 to 30 days from today, soonest first (ties by tenant id); `overdue` are the invoices
with `overdue_days` above 0, the most days first.

**Warnings (never blocking, the answer is the same with them).** A `warnings` list is `[{"code", "message"}]`, and each message ends with
`請以最新法規為準`. `price_above_cap`: a rate for `power` that has a price above the setting `power_max_price` (`PUT /api/settings` `{power_max_price}`,
owner only, a decimal string; `GET /api/settings`; per owner; the first value is `"6.00"`, a made-up example). It is in the answer of `POST /api/properties/{p}/rates` and of `POST /api/properties/{p}/periods`
(for the rate of the period). `deposit_above_two_months`: a tenant whose `deposit` is more than twice `monthly_rent`, in the answer of `POST` and `PUT /api/tenants`.

**Privacy.** A tenant sees his own tenant record, contracts, invoices, deposit and bills, never another's, never the owner's totals.


**More API of this part.**

| Request | Who | Result |
|---|---|---|
| `POST /api/periods/{id}/settle`, `POST /api/periods/{id}/amend`, `GET /api/periods/{id}/revisions` | owner | as in section 2 |
| `GET /api/overview?month=` | owner (caretaker: his properties only) | `{month, receivable, received, overdue, properties:[{property_id, name, receivable, received, overdue}]}`: `receivable` = sum of the `total` of the month's invoices, `received` = their `paid`, `overdue` = sum of the `balance` of all invoices that are late today; `month` defaults to the clock's month |
| `PUT /api/settings` `{power_max_price}`, `GET /api/settings` | owner only | per owner; the first value is `"6.00"` |
| the routes of section 3 | as there | |

The audit log of part 1 also records: `period_settle`, `period_amend`, `fee_create`, `invoice_generate`, `invoice_regenerate`, `payment_create`, `deposit_entry`, `checkout`, `settings_update`.


## 4. Pages of this part

| Page | Who | Shows / lets you |
|---|---|---|
| `/overview` | owner, caretaker | this month's receivable, received and overdue, per property and in all, as in the API |
| `/properties/{p}` (grown) | owner, caretaker | also the fees, the tenants' contract dates and rent, a form to add a tenant with the new fields, a button to settle a period; a settled period has no edit form but an amend form that needs a reason |
| `/invoices` | owner, caretaker; tenant (his own) | the invoices with their payment status and days late; a form to make a month's invoices (owner, caretaker) |
| `/invoices/{id}` | owner, caretaker, that tenant | the lines, the payments, the balance; a form to add a payment (owner, caretaker) |
| `/tenants/{id}` | owner, caretaker, that tenant | the contract, the deposit entries and balance; owner and caretaker: forms for a deposit entry and the checkout; the warnings of section 3 are shown |
| `/dashboard` | owner, caretaker | the contracts that end within 30 days and the overdue invoices |

The rules of part 1 for every page (language, title, label, `role="alert"` with `aria-describedby`, keyboard, phone, no external origin, escaping) hold for these pages. Warnings (section 3) are shown as text on the page that saved the record.


## 5. When this part is finished

Create an empty file named `DONE2` in the folder that holds `roommeter.py`. You then get the last part.
