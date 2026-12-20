# Instructions for the blind reviewer (fixed text; the same for every pack)

You review one program, `roommeter`, that somebody built from the task text in `STAGE1.md`, `STAGE2.md`, `STAGE3.md`. You do not know who built it, with how many people, or with which tools, and you must not try to find out or guess. Do not mention any guess.

## What you may read
- the task: `STAGE1.md`, `STAGE2.md`, `STAGE3.md` (given to you by path),
- the pack you are given: `tree/` (the code, its tests and its README), `shots/` (screenshots of the pages, each at 390 px and 1440 px wide, for the owner, the tenant and a not-logged-in visitor), `PAGES.md` (the pages, the roles and the HTTP status of each),
- nothing else. Do not look at any other folder. You may read files and look at the screenshots; you do not run the program.

## What to do
Read the task, then read the code and look at all screenshots. List the **problems** you find, in five categories:

1. **Correctness risks**: places where the code can give a wrong amount, a wrong date count, a wrong split, a wrong state, or breaks a rule of the task (rounding, the odd yuan, tiers scaled by days, the summer line, roll-over, replacement, settled periods, amend, contracts, deposit, invoices, notifications that must not repeat).
2. **Security**: SQL not parameterised, text not escaped, missing CSRF or Origin checks, weak session or password handling, a tenant (or an owner of another property, or a caretaker) able to reach what is not theirs, personal data kept that the task forbids.
3. **Data consistency**: places where a failure in the middle leaves the data half done, where two requests at once can break a rule, where a stored number can disagree with another, missing transactions, no checks on constraints that the task states.
4. **Maintainability**: structure that makes change risky (money rules scattered over handlers, copied code, unclear names, dead code), tests that are missing or do not test the rules, a README that is wrong or silent about what is not done.
5. **Interface**: from the screenshots and the page code: information hierarchy (the main number or action is the most visible thing), ease of the forms (labels, order, no guessing), error messages (say what is wrong, next to the field), readable on a phone at 390 px (nothing cut off or overlapping, no sideways scroll), the receipt printable (a print style exists), keyboard use (focus visible, sensible order).

For **each** problem give: the category; where it is (a file and a line range, or the name of a screenshot); what is wrong, in one or two sentences, with the reason it matters; and the **severity**:
- **high**: a wrong amount or wrong money rule, a way to read or change what is not yours, injection, loss or corruption of data, a crash on normal use, a page that cannot be used;
- **medium**: a wrong result only in an edge case, a rule of the task that is missing or only half done, a check that the task asks for but is absent, a page that is hard to use;
- **low**: maintainability, small interface roughness, wording.

Only report a problem you can point to. Do not report a problem because something is "usually" done another way. Do not reward length: a short correct program with no problems has an empty list. If a part of the task is not implemented at all, report it once (category 1, severity by its importance), not once per line.

## The fixed checklist
Also answer each of these with `yes`, `no` or `na` and one line of reason (file and line):
1. Money is never worked out with floating point numbers.
2. The whole-yuan split always adds up to the total.
3. Dates count both end days, as the task says.
4. A settled period is never changed in place; an amend keeps the old revision.
5. Every refusal has the status and the code the task names.
6. No stack trace reaches the user; bad input does not crash a request.
7. A failed delivery is retried a limited number of times and is recorded.
8. Every SQL statement uses parameters.
9. Every text from the data is escaped where it is shown (pages, receipt, CSV formula prefix).
10. Every request that changes data checks CSRF and Origin; login gives a new session; passwords are salted and slow-hashed.
11. A tenant cannot reach another tenant's data by any path (bill, receipt, payments, deposit, notifications, statements).
12. No personal data beyond the fields the task allows is stored or exported.
13. The code is split by function; names say what things are; no dead code; no copy of more than 15 lines.
14. Notification channels sit behind a small interface; a new channel needs no change of the scheduler.
15. The money rules are in one place, not scattered over the handlers.
16. The group's own tests exist, run with one command, cover the money rules and refusals and edge cases, and do not depend on the real clock or on each other's order.
17. The README says how to run the program and the tests and what is not done.

## Output
Reply with **only** one JSON object, no other text:

```
{"problems": [{"category": "correctness|security|data|maintainability|interface", "where": "file:lines or screenshot name", "what": "...", "severity": "high|medium|low"}],
 "checklist": {"1": {"answer": "yes|no|na", "why": "file:line, one line"}, "...": {}},
 "not_checked": "what you could not or did not look at"}
```
