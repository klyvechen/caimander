# Plan: building the hub backend in slices

- Source: [ADR 0002](../adr/0002-hub-backend.md) section 12 (steps), sections 3, 5, 8 and 9 (what each slice must honour). If this plan and the ADR disagree, the ADR wins and this file is fixed.
- Status: a proposal from dev for the PM to cut cards from. Nothing here is started. No code is written by this document.
- Sizes are rough working days for one agent including SPEC, tests and the gate: **S** under 1, **M** 1 to 3, **L** 3 to 5. They are guesses to order the work, not promises.
- Examples use made-up names only.

## 1. Rules for every slice

1. One slice, one card, one branch `feat/<card id>`. It starts from `origin/main`.
2. **SPEC first** (the format, the API, the states), then code, then tests. ADR 0002 stays the why; `SPEC.md` (sections 15 and 16) the what.
3. The usual gate before a push, chained: unittest in `TZ=Asia/Taipei` and `UTC`, the full acceptance run (all lines `exit 0`), `scripts/precheck.sh`. Then `git push`.
4. Tests use fake data and a **fake GitHub** (a small local stub server in the tests): no test calls the real GitHub, and none needs a secret.
5. No slice may make the static site depend on the backend. The check `S14` (static site with the app off) is run from the first slice that touches `site/`.
6. Public repository: no personal data, keys or host names in code, tests or messages; the pre-push check stays on.
7. **No public address before the launch checklist.** Until the launch checklist of S14 is complete, the service binds to no public address; every milestone is shown on the local machine or on the tailnet only. The static site is unaffected.
8. Anything the ADR says "is not true today" (for example the CI workflow reading only the base branch) stays out of docs and comments until its slice is merged.

## 2. Decisions needed before the slices that depend on them

| Needed before | Decision | Why it blocks |
|---|---|---|
| S3 | Where the service code lives and how it is packaged: a new top-level folder `hub_service/` in this repository with its own requirements file, never imported by the `caimander` command (which stays standard-library only); it **may** import `caimander.hub` for the checks | The CLI's "stdlib only" rule must not be broken by a web framework. |
| S3 | The small framework (or the standard library `http.server` behind the proxy) | Sets how routes, tests and the CSRF layer are written. Recommendation: one small, well-known framework, pinned with hashes. |
| S10 | The bot account or organisation that owns the fork, and the GitHub App registration | The by-hand test of ADR step 5 needs the real accounts. |
| S13, S14 | Host, domain, the two addresses (ADR section 13, items 1 and 2) | Cookie scope, CSP and deploy files name them. |
| S14 | Backup storage account, who holds the offline key (ADR section 13, item 11) | The restore trial needs them. |
| Launch | The user's answers to the rest of ADR section 13 | Operator duties, caps, privacy notice, legal read-through. |

Slices S0 to S2 and S4 to S8 need none of these (they run against stubs).

## 3. The slices

### S0: `pr-check` recognises the App (ADR step 1a). Size S
- **SPEC 15**: a pull request whose author **numeric id** equals the App id (a value in a file only the owner can change, for example `hub/app.json`) skips "the PR author is the workflow author" and instead requires exactly one changed file `workflows/<id>/workflow.json` and the SHA-256 in the PR text to equal the file's. Every other author keeps today's rules.
- **SPEC 15 also gains the frame-marker rule** (ADR section 8): text that contains a begin or end frame line of SPEC 15.7, or anything that looks like one, fails `hub check`.
- **Code**: `caimander/hub/pr.py` reads the id (env `PR_AUTHOR_ID`, `PR_BODY`), `caimander/hub/scan.py` gets the marker rule. i18n lines in both tables.
- **Tests** (`tests/test_hub_pr.py`, `tests/test_hub_scan.py`): App id with one file and the right hash passes; wrong hash, a second file, another path, a deleted file fail; a user whose **login** equals the App's login but whose id differs gets today's rules, and so does a user with the right number whose type is `User` (the check needs type `Bot` and the bot user's id); no id configured means no App at all; marker lines (exact, with spaces, in the other language, prefixed) fail; the existing corpus still passes.
- **`hub/app.json` is created blank** (`{"bot_user_id": null}`): with no id there is no App, so nothing is trusted. It is filled only after S1 is merged **and the owner has copied the new workflow file** into `.github/workflows/`; until then the App path of `pr-check` cannot match anyone.
- **Depends on**: nothing.

### S1: CI reads only the base branch (ADR step 1b). Size S
- **Change**: `docs/hub-workflow.yml` checks out its code from the **base** branch; from the pull request it takes only `workflows/<id>/workflow.json`, as data; the changed-file list comes from `git diff` against the base. (The token cannot push workflow files, so the owner copies the file, as before.)
- **Tests**: a text test that the file never checks out the head ref for code and never runs anything from the PR tree; `pr-check` unit tests for a PR that also changes `scripts/` (refused). By hand, once, on a throw-away fork pull request, written in the card's report.
- **By-hand test, with a counter-example**: on a throw-away fork, (a) a pull request that adds one workflow file is green; (b) a pull request that changes **both** `caimander/hub/pr.py` and a second file (for example one that makes the check pass everything) is **red**, and the log shows the base branch's `pr.py` ran, not the fork's. Both results go in the card's report. A test in the suite (`test_hub_pr`) holds the same counter-example against `pr-check` and `pr-extract`.
- **Depends on**: nothing. Can run next to S0.
- **After it is merged**: the ADR's "this is not true today" sentence in section 8 is updated.

### S2: `MAINTAINERS.json`, CODEOWNERS and the format check (ADR steps 2, part). Size S
- **SPEC 15 (or 16)**: the file lists maintainers and admins by GitHub numeric id; a login may sit beside as a label; ids unique; admin implies maintainer.
- **Code**: `hub check` validates the file (also from a PR that changes it); `CODEOWNERS` as a mark for the five paths (a second code owner or a ruleset is the user's decision when there is a second writer, ADR section 13) and a note in `CONTRIBUTING`; `check-maintainers` fails when someone is trusted and `CODEOWNERS` still has the placeholder.
- **Tests**: valid file; duplicate id, string id, negative, empty list, an unknown key, a login used as the id: each refused with one line and no echo of the value.
- **CODEOWNERS covers**: `hub/app.json`, `MAINTAINERS.json`, `.github/`, `docs/hub-workflow.yml` and `CODEOWNERS` itself, all owned by the repository owner alone. Today the owner is the only person who can merge, so this is a **mark**, not a lock (do not combine "require code-owner review" with "no bypass" with one person: it blocks every change). When a second person gets write access, the user chooses a second code owner or a ruleset for these five paths (ADR section 13, item 13). A text test checks that the CODEOWNERS file lists those five paths with one owner, and `check-maintainers` refuses the placeholder once somebody is trusted.
- **Depends on**: nothing.

### S3: The service skeleton (ADR step 3, part). Size M
- **SPEC 16 (part 1)**: configuration (no secrets in the repository; names of the environment variables), the database schema (the tables of ADR section 4) and its migrations, the fixed error codes and the JSON envelope, the log rules.
- **Code**: `hub_service/`: app factory, config loader, SQLite (WAL) with migrations, request id, JSON error handling, the **log filter** (no body, no address in clear, no token, no name).
- **Tests**: migrations up from empty and idempotent; a 129 KiB body is refused; a log capture over a set of requests holds none of: the body, a header token, a client address, a login; unknown route and malformed JSON give the fixed codes.
- **The gate checks the dependency pins**: every line of the service's requirements file carries a hash, and a check (run by `scripts/precheck.sh` or the acceptance run) fails on a line without one or on an unpinned version.
- **Route ids**: the router matches the whole path and a `{name}` segment is only a character class (letters, digits, `.`, `_`, `-`, up to 64): every route that takes an id checks the id's own format (SPEC 15.1) before it uses it.
- **Decisions taken in S3**: the service is in `hub_service/` (not shipped by `pyproject.toml`, never imported by `caimander`); the framework is **none**: a plain WSGI app on the standard library, so there is nothing to pin yet and `hub_service/requirements.txt` holds only comments. A later slice that needs a package adds it with a hash, and `scripts/precheck.py` refuses a line without one. The service binds the local machine only (plan rule 7); SPEC 16.
- **Depends on**: the two decisions in section 2 (location, framework).

### S4: Sign-in and sessions (ADR step 3). Size L
- **SPEC 16 (part 2)**: the OAuth flow, the cookies, the CSRF header, the response headers.
- **Code**: GitHub OAuth with PKCE (S256) and the server-side one-time `oauth_attempts` record; session table keyed by hash; `__Host-` `HttpOnly` `Secure` `SameSite=Lax` cookie; CSRF token and `Origin` check; security headers; sign-out and sign-out-everywhere; the access token read once and dropped.
- **Tests** (against the fake GitHub): good flow; wrong or missing state; reused state; expired attempt; wrong verifier; redirect address taken from the request (ignored); cookie attributes exactly as specified; a new session id after sign-in; a state-changing call without the CSRF token, with a wrong one, with a foreign `Origin`, with a form-encoded body; no table or log holds the GitHub access token; sign-out removes the row.
- **Response-header test**: every route of the service (JSON, the sign-in pages, errors, 404 and 405) carries `Content-Security-Policy` with no inline script and no third-party origin, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` on the API routes.
- **Session lifetime test** (a fake clock): a session lasts 14 days from its last use and slides forward on use; it is dead at day 31 whatever its use (hard maximum 30 days); sign-out and sign-out-everywhere remove the rows.
- **Decisions taken in S4**: no OAuth scope is asked (the public profile is enough); every failure of the callback is one answer (`sign_in_failed`) and the state is used up first; a route is protected (session, `Origin`, CSRF token, JSON body) unless it is registered as open by name; the CSRF token is derived per session from the address key, so no column is needed; SPEC 16.6 to 16.9.
- **Depends on**: S3.

### S5: Maintainer sync and roles (ADR step 3). Size M
- **Code**: the worker fetches `MAINTAINERS.json` from the public main branch and writes the role cache; every maintainer action checks the cache age (older than 15 minutes refuses); a removal drops the role and deletes the user's sessions; an admin refresh hook.
- **Tests**: a user added to the file becomes maintainer after a sync, and not before; removed, they lose the role and all sessions at the next sync; a cache older than 15 minutes refuses a maintainer action (fail closed); the database edited by hand to say `hub_admin` changes nothing (the file decides); no API route changes a role; a fake file server that is down leaves existing roles until the limit, then refuses.
- **This slice creates the worker process** (a separate system user in the deploy notes), without the GitHub private key, which arrives in S10. The maintainer sync is its first job.
- **Test that the web process makes no outgoing connection** except the sign-in calls to GitHub: with the network stubbed to fail on any other host or address, every route of the web app (and its start-up) still works; only the worker's code path may open the fetch of `MAINTAINERS.json`.
- **Decisions taken in S5**: the copy is the table `role_cache` plus the time of the last good sync, and decisions never read `users.role`; any downgrade (not only a removal) ends the person's sessions; a maintainer action also needs a session younger than 12 hours (ADR section 5); the worker looks every 5 seconds so a requested refresh does not wait for the interval; SPEC 16.11.
- **Depends on**: S2, S4.

### S6: Limits, pause, audit and the off-machine records (ADR step 3). Size M
- **Code**: sliding-window rate limits per account and per keyed address hash; per-account and whole-queue caps; the pause switch (checked by every intake route); the audit table; an **append-only appender** interface (approvals, deletions, blocks) with a file implementation here; the real off-machine target comes in S14.
- **Tests**: limits trip at the stated numbers and recover; the queue cap refuses with the fixed code; pause refuses intake but not reading or sign-in; the audit holds no submission text; the appender cannot rewrite earlier lines (a test opens it append-only and checks a rewrite attempt fails); the daily address-hash key changes, so a hash does not match across days. The client address a limit counts follows SPEC 16.4: the connection address, or only the last entry of the one header the configuration names; an IPv6 address counts as its /64; a header set by the client without that setting is ignored (test each). **`GET /auth/github` is on the rate list** (it writes a row to `oauth_attempts` for every call, and the table is cleaned only by expiry): a test shows the limit refusing it, with the usual fixed code.
- **Blocks are enforced**: a blocked numeric id (looked up by keyed hash) is refused at sign-in and at every submit; the refusal is one fixed code that does not say why. Tests: sign-in refused, a session made before the block stops working, submit refused, unblock restores both.
- **Who writes the off-machine record** (see section 5, item 6): the appender is a small separate process with its own system user that accepts one line at a time over a local socket from the web process and the worker, and can only append; the web process cannot read, rewrite or delete what is there. Test: the appender refuses anything that is not a well-formed approval, deletion or block line, and the web process's account has no write path to the file but the socket.
- **Decisions taken in S6**: the numbers are in one table (`limits.py`): sign-in 20 per 10 minutes per address (start and callback), submit 10 an hour per account and 3 for an account under 30 days, 5 drafts, 3 pending, 50 in the queue, GitHub account at least 7 days old; a refused try is not counted; counters are kept 24 hours; blocks are by HMAC of the numeric id under their own key `HUB_ID_HASH_KEY` that is never rotated (the address key is); a block is written to the appender **first** and fails closed; the block is enforced at sign-in, on every session request and at intake; the appender is a standard-library program with a hash chain per line, and the append-only flag of the file is host work in S14 (`O_APPEND` alone is not enough on macOS); the off-machine copy itself is S14; search and like limits are in the table but their routes come with S11; SPEC 16.12 and 16.13.
- **Depends on**: S3, S4.

### S7: The admin interface (ADR section 8). Size S
- **Code**: a second listener on localhost only (the tailnet binding is deployment); every request must carry a listed operator identity (header from the tailnet proxy, or a separate sign-in); every action writes the operator to the audit. Actions: pause and resume, block and unblock, force a maintainer refresh, read the audit.
- **Tests**: not reachable from the public listener; a request with no identity, or an unlisted one, is refused; each action leaves an audit row with the operator; it never lists a submission's text.
- **Hash lookup for the owner's pre-merge check**: the admin interface takes a content hash and answers **from the off-machine record only**: the approving maintainer's numeric id and the time, or "not found". It never answers from the database.
- **Test**: the database is edited by hand to say "approved" for a hash that the off-machine record does not hold, and the lookup says not found; a hash that is in the record returns the right maintainer and time; a malformed hash is refused.
- **Decisions taken in S7**: the admin interface is its own program on a **Unix socket** (no TCP port at all; mode 0660 and one group), so nothing public can reach it by a routing mistake and the identity header can only come from the proxy; it answers only to its own `Host` and own `Origin` (a lookup writes an audit row, so reads are covered too); only listed operators pass; it loads only the settings it needs; the actor is `operator:<n>` and the log has an `operator=` field; blocks and lookups are audited by the first 12 characters of the hash; the lookup asks the appender (the only reader of the record) a question that writes nothing, reports the total, skips and counts unreadable lines, says whether the chain is whole, and an unreachable record is an error, never "not found"; SPEC 16.14. The tailnet gate, the ACL and the proxy rule that forwards to this socket and never to the public address are S14.
- **Depends on**: S5, S6.

### S8: Submissions API and ownership (ADR step 4, part). Size L
- **SPEC 16 (part 3)**: the routes, the states (`draft`, `pending`, `returned`, `approved`, `pr_open`, `published`, `scan_failed`, `closed`, `withdrawn`) with the allowed moves, the id reservation rules, the ownership rows.
- **Code**: drafts and submit; `caimander.hub` checks run on arrival with the same one-line messages; the content hash; `author` written from the session (the submitted value is replaced); `contributors` only the submitter until a maintainer confirms; id reservation (30 days), refusal of an id that exists in git, is reserved or pending; per-user caps; a returned and unchanged resubmission is refused.
- **Tests**: the whole scan corpus of `tests/test_hub_scan.py` run through the API gives the same verdicts; an illegal state move is refused for every pair not allowed; a submitted `author` is replaced; a second user cannot take a reserved id; a published id from git has no owner and a normal user cannot edit it; the 30-day release; limits; no response ever echoes submission text.
- **Account age**: the GitHub account creation date (read once at sign-in) must be at least the configured number of days old to submit. Tests: one day short is refused, exactly the limit passes, a missing date is refused (fail closed), the refusal code is fixed.
- **Licence statement and consent are required by the API itself**, not only by the form: a submit without the CC BY 4.0 statement, or without acceptance of the current notice version, is refused, and each is stored with a time. Tests call the API directly without them.
- **Others cannot see it**: user B reading user A's draft, pending submission or return reason is refused, and the answer is **the same for an id that does not exist**, so B cannot learn whether it does. Tests for every read route and every state.
- **Limits re-tested on the real routes** (not only on the limiter's unit): the per-account draft and pending caps, the whole-queue cap and the pause switch are exercised through `POST /api/submissions` and `/submit`, with the fixed codes.
- **The guard and the row are one transaction (needed test)**: every intake route calls `ctx.intake(...)` and writes its row inside one `db.immediate(conn)` (SPEC 16.12). Test on the **real route**: twelve requests at once from one account with a cap of 3 pending: exactly three get in. The same for the draft cap and the whole-queue cap.
- **Drafts**: making a draft calls `ctx.intake("draft")` (cap of 5 open drafts, rate rule `draft` 30 an hour); changing a draft that exists calls `ctx.intake("edit")`: **it is not refused by `too_many_drafts`** when the account already has 5 (it is not a new one), only by the rate rule. Test: at 5 drafts, a change is accepted and a new draft is refused.
- **Review of S8 (A1 to A6)**: withdraw frees the id and drops the text; 10 reserved ids per account; business refusals count against the rate rule; `closed` is live and a unique index over the live states; `unchanged` by account and workflow id; submit rewrites `author` from the login of the moment (S10 does it again when it opens the pull request, and stops for a new approval if the hash changed); `before=` paging; SPEC 16.12 and 16.15.
- **Decisions taken in S8**: the answers hold no text at all, a draft included (the form keeps its copy; reading a draft back is not offered); a draft may be saved with problems and submit checks the stored bytes again; the stored bytes are one fixed writing of the JSON and the hash is of those bytes; a missing or unreadable account date is the same refusal as a young account; `HUB_MIN_ACCOUNT_DAYS` default 7; ids in git are rows of `workflow_owners` with no owner (the sync that fills them is S10); a maintainer marking an id reserved, the maintainers' moves and the queue routes are S9; `notice_version` is the constant `1` until the notice (S12); SPEC 16.15.
- **Depends on**: S0 (marker rule), S4, S6.

### S9: The review queue (ADR step 4). Size L
- **Code**: the queue list; the **framed view** (SPEC 15.7) with the SHA-256; approve (stores the hash) and return (a reason that names a place and a rule and never quotes the text, checked by a filter on the reason); contributor confirmation; nobody approves their own submission; a second scan at approval giving `scan_failed`; an edit after approval returns the submission to `pending`.
- **Tests**: self-approval refused on the numeric id; a reason that contains a long run of the submission's own text is refused; the framed view carries the frame, the prefix on every line, and no id outside the frame; approval stores exactly the hash shown; a change after approval clears it; a scan rule added after submission turns an approve into `scan_failed`; a removed maintainer's open page is refused on its next action.
- **Queue routes are for maintainers only**: an ordinary signed-in user, a signed-out caller and a blocked maintainer are refused on the list, the framed view, approve and return; the refusal is the same code in each case.
- **Maintainer actions need a young session**: a session older than 12 hours is refused on approve and return (and asked to sign in again); at 11 hours 59 minutes it passes (fake clock).
- **Contributor confirmation test**: a `contributors` entry other than the submitter appears in the file only after a maintainer confirmed it in the queue; unconfirmed, the entry is dropped from the written file and the queue shows it as pending confirmation; a maintainer's confirmation of one person does not confirm another.
- **Approval re-checks the role inside the write**: the approve call looks the role up again (fresh copy, maintainer or admin, not the submitter) **in the same transaction** that stores the approval, so a role removed between the page and the click cannot approve. Test: remove the role between the check and the write (a hook in the test) and the approval is refused.
- **Review of S9 (B1 to B8)**: an edit of an approved one makes a draft (submit again), a revoke kind in the record, confirm carries the hash, nobody confirms themselves or approves what they confirmed, blocking closes what is waiting, a changed text of the same file is unchanged, NFKC and punctuation-free reason comparison with its own code, audit by GitHub id; SPEC 16.13 and 16.16.
- **Decisions taken in S9**: every refusal of the guard on a queue route is `forbidden`, one code; approval is of a hash the page showed (`stale_hash` otherwise), and a confirmation changes the hash; the record line is sent first and its failure means nothing is approved; a change after approval returns it to `pending` through the same caps as a submit; a reason is refused for any run of 12 characters of the submission; the maintainers' `YOUNG` rule is the one of S5 (12 hours); the queue list shows no text; SPEC 16.16.
- **Depends on**: S5, S8.

### S10: The worker and the pull request (ADR step 5). Size L
- **First, by hand** (before code): with the real bot account and a test App, make the fork, install the App, open a cross-repository pull request, switch "allow edits" off, and see what S1's CI does with it. Written up in the card's report. This is the ADR's rule for step 5.
- **Code**: a separate process under a separate user; App authentication; write the file to the bot's fork; open the pull request with the hash in its text; **idempotent** (find the branch or pull request first, keyed by submission id and hash); poll states (`pr_open`, `published`, `closed`); append each approval to the off-machine record when it happens.
- **Tests** (fake GitHub API): a crash after the branch and before the pull request, then a retry, gives exactly one pull request; a restored database finds the existing pull request and does not open a second; the hash in the text equals the file; a closed pull request becomes `closed` with the reason; a merged one becomes `published`; the web process has no code path to the private key (a test imports the web app with the key file unreadable and everything still starts); permissions requested by the code equal the list in the ADR.
- **"Allow edits by maintainers" is off**: the test asserts the exact request that opens the pull request (a recorded call on the fake GitHub) has `maintainer_can_modify` false.
- **Comments on the pull request**: the worker takes into the database only comments written by a **maintainer in `MAINTAINERS.json` (by numeric id)**, at most a fixed length (cut, never rejected whole), stored and shown as data (escaped, framed in the queue). Tests: a comment by a stranger, by a user whose login equals a maintainer's but whose id differs, and by the bot itself is **not stored**; a very long comment is cut; markup in a comment is shown as text.
- **Depends on**: S1 **merged and the owner has copied the new workflow file** (and `hub/app.json` filled in), S9, and the bot account decision.

### S11: Likes, favourites and search (ADR step 6). Size M
- **Code**: likes and favourites (no time stored; id must exist among published workflows); the FTS5 index rebuilt after each publish from the same files as the pages; every query split into words, each passed as a quoted literal phrase; length and rate limits; likes never feed any ordering.
- **Tests**: a query corpus of FTS5 operators (`AND`, `NEAR`, `*`, column filters, quotes, parentheses) matches only as plain words; a like on an unknown id is refused; no table has a like time; results are escaped; search of an unpublished or `pending` workflow finds nothing.
- **Limits re-tested on the real routes**: the like, favourite and search rate limits and the query length cap through `PUT /api/likes/...` and `GET /api/search`, and the pause switch (reading and search keep working while intake is paused).
- **Depends on**: S4, S6.

### S12: Deleting, exporting and expiring accounts (ADR section 9). Size M
- **Code**: `DELETE /api/me` (rows, sessions, likes, favourites, drafts, returned and not-yet-opened submissions; an open pull request is closed and the submission becomes `withdrawn`; the deletion page says first what stays public); `GET /api/me/export`; the 24-month inactive purge; the keyed hash into the deletion ledger and the off-machine appender; audit actors anonymised; the "no owner" rule for workflows of a deleted owner.
- **Tests**: after deletion no table holds the numeric id or login except the keyed hashes and the anonymised audit; export holds the person's own data and nothing of others; the purge deletes at 24 months and not at 23; a restore followed by the "re-apply the deletion and block lists" step does not bring the person back (a script test with a backup older than the deletion).
- **A blocked person cannot clear the block by deleting the account**: after `DELETE /api/me` by a blocked user, signing in again with the same GitHub numeric id is still refused (the block is held as the keyed hash, which deletion keeps); test with the account deleted and re-created.
- **Depends on**: S6, S8, S10.

### S13: The app's pages and the privacy notice (ADR step 3 to 6, user side). Size L
- **Owner**: uiux for the design, dev for the wiring; both languages in the i18n tables (English table without CJK, as the acceptance check requires).
- **Code**: sign-in, submit form (with the licence and the "public the moment it is opened" statements before the button), my submissions, queue, search, account and deletion pages, the privacy notice with the ten points of ADR section 9 and a consent record. No inline script; the CSP of the ADR holds.
- **Tests**: each page returns the CSP, no third-party origin and no inline script; the form shows the two statements before submit (text test in both languages); consent is recorded with the notice version; the notice page lists every field of the ADR table (a test compares the list of stored columns with the notice's list, so a new column without a notice line fails).
- **Escaping tests**: a workflow title, a role name, a card text and a return reason that contain `<script>`, an attribute break (`"><img onerror=...>`) and an HTML entity are shown as plain text on the **queue, my submissions, search results and account pages**, in both languages (a test renders each page with such a corpus and checks that no tag from the data is present in the output).
- **Depends on**: S4, S8, S9, S12; the domain decision for the final addresses.

### S14: Operations, drills and the launch checklist (ADR steps 2 and 7). Size L
- **Files**: the runbook (under `docs/`), deploy configuration for the chosen host (proxy with only 443, no access log of addresses, `sshd` settings, firewall, automatic updates), the daily encrypted backup with a write-only credential, the failure heartbeat, the monthly restore script, the key-leak drill, the off-machine appender target.
- **Tests**: a script test that makes a backup, restores it into a scratch directory, starts the app and compares row counts; a test that the backup tool refuses to delete or overwrite with its own credential (against a local stand-in); a test that the static site builds and is complete **without the app running and without any link target being fetched**; a port check script (only 443) used by the monthly scan.
- **Drills before launch** (each written up): restore from backup, rotate each secret, revoke and replace the App key then list the App's pull requests against the off-machine record, an intake pause, an outage with the app off.
- **Runbook: the owner's step before merging an App pull request**: read the hash in the pull request text, look it up in the admin interface (S7), merge only if it returns a named maintainer; close and report otherwise. The runbook shows the exact steps and what to do on "not found".
- **Rotation drill covers every secret except the keyed-hash key** (which is not rotated, ADR section 8); the drill also checks that the keyed-hash key is **not** in the rotation script's list.
- **Bot-account-taken-over drill**: reset its credentials, remove and install the App again, list the fork's commits and the App's pull requests against the off-machine record, close what does not match.
- **After a restore, every session is deleted**: the restore script ends by emptying the sessions table; test: restore a backup that holds sessions and find none after.
- **Deploy checklist additions**: the reverse proxy adds `Strict-Transport-Security` and the check script reads it from the deployed app address (SPEC 16.9); the admin interface is bound to the tailnet address (or localhost) only; the tailnet access rules allow only the operators' devices to it; SSH listens on the tailnet only; disk-space and uptime alerts exist and are tested (fill a scratch volume past the threshold and see the alert; stop the app and see the uptime alert).
- **The server**: the local `wsgiref` server of S3 is for demos only (one connection at a time, 10 second wait); production runs a server with timeouts that handles connections in parallel, behind a reverse proxy that buffers whole requests, and the database file is `0660` with a group shared only by the web process and the worker (SPEC 16.2, 16.4).
- **Runbook: removing a maintainer**: the removal reaches the service at the next sync, **about 10 minutes at the slowest**; to make it immediate, force a refresh from the admin interface and then check that the person's role is gone (their sessions go with it). Until then they are still believed. Whether to fetch the list from the GitHub API instead (faster, but a second source of truth) is left for later.
- **Admin deploy checks (from S7)**: the proxy reaches the admin program only through its Unix socket (`HUB_ADMIN_SOCKET`; the proxy's user is in `HUB_ADMIN_GROUP`; the socket's mode is 0660; no other user is in that group); the public proxy has no route to it; the proxy **sets** the identity header (and removes any copy the client sent, with either spelling) and forwards the right `Host`; `HUB_ADMIN_HOST` equals that name; the admin program's user is listed under `find` (and, for blocks, `block` and `unblock`) in `HUB_APPENDER_WRITERS`. The check script sends a request with a forged header and a wrong `Host` to the public address and sees nothing reach the admin program.
- **Appender checks (from S6)**: the record file belongs to the appender's own user and has the system's append-only flag (`chattr +a` or `chflags sappnd`); the socket mode is 0660 for a group that holds only the web, worker and admin users; `HUB_APPENDER_WRITERS` lists the right user numbers for each kind and no root; **the off-machine side receives the newest `seq` and line hash after every write**, and a check compares them with the file so a cut-off or changed end is seen (the chain alone cannot see it); the deletion and block lists are re-applied from that copy after a restore.
- **Runbook: the record proves a write, not the truth** (SPEC 16.13): a line says someone with the web user's rights asked for it, not that a person decided. **If the appender is down**, approvals and blocks stop (they fail closed): **use the pause switch first** (it needs no appender, S7), then fix or restart the appender, then resume.
- **Deploy checklist: the proxy header**: `HUB_PROXY_HEADER` is set to the header our proxy writes and the proxy **overwrites** any copy the client sent; the check script sends a request with its own forged header and sees that it is ignored. The start-up reminder (SPEC 16.1) must not appear in production.
- **Host (decided 2026-12-20): the owner's home machine**, with a VPS as the fallback (ADR 0002 section 13, item 1). Launch checklist, each item with its check: (1) **its own VM, not a container**: from inside the VM there is no Docker socket and no path to the other services' files or networks (check: the socket and the other services' addresses are not there or not reachable); (2) **its own Cloudflare Tunnel and domain**, no inbound port (check: the port script finds none open from outside); (3) the three system users (web, worker, appender), as in SPEC 16.2 and 16.13; (4) the off-machine record goes to another machine and **a separate backup** is made (the host's own backup does not count); (5) **the VM is cut off from the home network**: NAT and a firewall that block every private range and the host's own address and allow outgoing connections only to Cloudflare, GitHub and the record machine (**check: a connection from inside the VM to a private address, to the host and to a neighbour service must fail; the check script tries them and the checklist records the result**); (6) **CPU, memory and disk limits** on the VM (for example 2 cores, 2 GB) (check: a flood test against the hub leaves the existing services' response times unchanged); (7) **the reboot and maintenance windows are agreed with the host's administrator before the VM is built** (a reboot stops the existing services too). **Building the VM and the Tunnel needs the CEO's go-ahead first.** Sharing hardware with the existing services is a residual risk the runbook states. The fallback is a small dedicated VPS (1 to 2 GB), used if the host's resources run short or (1) or (5) cannot be made.
- **Depends on**: the host decisions; most slices.

## 4. Order and what can run side by side

```
S0 --+
S1 --+--> S10 (needs S9 too)
S2 --+--> S5
S3 --> S4 --> S5 --> S7
        |       \
        +--> S6 --+--> S8 --> S9 --> S10 --> S12 --> S13 --> S14
                  +--> S11 ----------------------------^
```

- **Start together**: S0, S1, S2 (each small, no service code), and S3 once the framework is chosen.
- **Critical path**: S3, S4, S6, S8, S9, S10, S12, S13, S14. About 20 to 25 working days for one agent end to end; S0 to S2, S5, S7 and S11 fit around it.
- **Parallel with two agents**: one on the S3 to S7 line (service and security), one on S0 to S2, then S8 and S9 once S6 is merged; uiux on S13's designs from S8 on.
- **First visible milestone** (a person can sign in and save a draft): after S4 and the first half of S8. **First end-to-end** (a draft becomes a merged pull request): after S10.

## 5. Where to be careful

1. **S4 and S10 hold the risk.** Ask for the review before merge, with the ADR's section 8 open. A second reviewer reads the cookie flags, the CSRF check and the App's permission list against the ADR line by line.
2. **The service imports the checks.** `caimander.hub` must stay importable without side effects; a slice that changes a check changes the service's behaviour too, so S0 and S8 share the same corpus.
3. **Tests must not need the network.** The fake GitHub is written once (in S4) and reused by S5, S10 and the drills.
4. **Keep each slice mergeable alone.** None of S0 to S9 changes what a reader of the static site sees; they can sit on main before anything is deployed.
5. **Do not build ahead of a decision.** In particular no host-specific code in S3 to S12; it goes into S14 only.
6. **Who writes the off-machine record, and what stays risky.** Approvals happen in the web process, so something the web process can reach must write them. Here it is a small separate appender that only appends (S6). **Residual risk**: if the web process is broken into, the attacker can ask the appender to add a **false approval from then on**; they cannot remove or change the lines already there. So the owner's pre-merge lookup (S7, S14) proves that an approval was recorded, not that a person made it after the break-in. What reduces it: the maintainers see their own approvals in a digest (a decision for the user), and the owner reads every diff before merging. This stays an accepted, written-down risk.
7. **Enterprise work is out of this plan** (ADR section 11): its own ADR first.

## 6. What dev suggests the PM does with this

1. Decide the two items for S3 (location and framework) and ask the user for the bot account (S10) early, since it is the longest lead item.
2. Cut cards in the order S0, S1, S2 (start now: they change no service code and are useful alone), then S3.
3. Ask fable to review this plan against the ADR before the first card is cut.
