# ADR 0002: A backend for the workflow hub

- Status: proposed (waiting for the user's answers in section 12)
- Chinese version: [0002-hub-backend.zh-TW.md](0002-hub-backend.zh-TW.md) (kept in step with this file)
- This is a design document. Nothing here is built yet. `SPEC.md` stays the only source of formats: when a step in section 11 is built, its format or API goes into `SPEC.md` first.
- Examples use made-up names only (`acme`, `demo-pm`, `hub.example.org`, `reviewer-1`).

## 1. What this is for, and what it is not

**For.** Today the hub (SPEC section 15) is a static site: a contributor opens a pull request on GitHub, CI checks it, a maintainer reads it, and CI builds the pages. The user has decided the hub gets a backend server, to prepare for running it as a service. The backend adds:

- **Submissions**: a form and an API, so a person who does not use git can send a workflow.
- **Accounts**: sign in with GitHub (OAuth). No passwords are stored, ever.
- **A review queue**: maintainers approve or return a submission, with a reason the contributor can read.
- **Likes and favourites**, and **search** over the published workflows.
- Later, an **enterprise edition** (several accounts in one workspace, token reconciliation across accounts, ADR 0001) that uses the same accounts and the same permissions.

**Not.**

- Not a replacement for public review. Every approved submission is still written to git (section 3).
- Not a place to store a conversation, a prompt log or any agent output. The hub holds workflow files, and the few account fields of section 9.
- Not a payment system. Nothing here takes money.
- No promise against a determined attacker beyond what section 8 says: this is a small service run by few people, and the design is meant to keep its surface small.

## 2. Principles

1. **Git is the public record; the database is the workspace.** What the world can read and cite lives in the repository (`workflows/<id>/workflow.json`) and in the static pages built from it. The database holds what is in progress (drafts, queue, reasons, likes) and what must not be public (sessions, account ids).
2. **The static site stays static.** The pages (workflows, articles, `llms.txt`) are still built by `caimander hub build` in CI and served as files. The backend serves only `/api/*` and the sign-in pages. If the backend is down, readers lose nothing but the forms.
3. **The same scan runs on the way in.** The check of SPEC section 15 (`hub check`, the scan for dangerous intent) runs when the API receives a submission, not only in CI. A submission that fails is returned to its contributor at once with the same one-line messages the CLI prints (a place and a rule, never a piece of the text).
4. **Submitted text is data, always.** The backend never executes it, never interprets it as a command, and wherever it is shown to a reader or copied for an AI it is framed like section 15.7 (a fixed frame, every line prefixed).
5. **Least data.** Section 9 lists the only fields stored.
6. **Small and boring.** One process, one database file or one database, standard parts. Few people will run this.

## 3. How a submission becomes a public workflow

```
contributor --(form or API)--> backend: size limits, hub check, rate limit
                                  |
                          status: pending (database)  <--- not public
                                  |
                  maintainer reads it in the queue (the whole text, both languages,
                  in the same framed view the review checklist in CONTRIBUTING.md uses)
                          |                                |
                   returned + reason                   approved
                   (contributor sees it,                   |
                    may edit and resubmit)        backend opens a pull request
                                                   as a GitHub App:
                                                   workflows/<id>/workflow.json only
                                                           |
                                      CI: hub check, pr-check, build; a maintainer merges
                                                           |
                                      main branch -> static pages, llms files, sitemap
```

- **The service opens a pull request; it does not push to main.** The preferred way is a GitHub App with permission only on this repository (contents and pull requests), whose private key sits in the host's secret store (section 8). A pull request keeps the existing gates (CI checks, branch protection, a human merge) and the existing audit trail. "Commit directly" is a second option for the case where the maintainer's approval in the queue is itself the review; the user decides (section 12). Either way the commit message carries the contributor's GitHub login as `author`/`contributors` in the file, so the licence line (CC BY 4.0, the box in the PR template) is stated by them in the form.
- **Approval is the maintainer's act, recorded.** The queue stores who approved or returned it, when, and the reason. The reason is shown to the contributor and is also posted on the pull request, so the public record has it.
- **The file is what is reviewed.** The queue shows the exact bytes that will become `workflow.json`. An edit after approval makes the submission `pending` again.
- **A published workflow can be edited or removed** by its author through the same path (a new pull request that changes or deletes the folder); the maintainer rule of CONTRIBUTING (the original author must know) applies unchanged.
- **States**: `draft` → `pending` → `returned` (with a reason; back to `draft`) or `approved` → `pr_open` → `published`, and `withdrawn`. Only `published` is public, and "public" means "it is in git".

## 4. Parts and data

| Part | What it does |
|---|---|
| Web/API process | Serves `/api/*` and the sign-in pages. No page of the public site depends on it. |
| Database | Users, sessions, submissions, reviews, likes, favourites; a search index over published workflows only. |
| Queue worker (same process at first) | Opens pull requests for approved submissions, retries with back-off, records the result. |
| GitHub App | Opens pull requests; reads pull request status to move a submission to `published`. |
| Static site | Built by CI from git, as today. |

**Tables** (names are examples; the SPEC step will fix them): `users` (internal id, GitHub numeric id, login, role, created, last seen), `sessions` (hash of the session token, user, created, expires), `submissions` (id, user, state, `workflow.json` bytes, scan result, created, updated), `reviews` (submission, maintainer, decision, reason, time), `likes` and `favourites` (user, workflow id, time), `audit` (time, actor, action, target; no text of submissions).

**Search** runs over the published workflows only (title, summary, role names, industry), built from the same files as the pages. With SQLite it is an FTS5 table rebuilt after each publish; with Postgres, a full-text index. Search results show titles as data (escaped), never as markup.

**Likes and favourites** need a signed-in user, one per user and workflow; the counts are public numbers, the list of who liked is not.

## 5. Accounts and permissions

- **Sign-in is GitHub OAuth only.** No password, no email sign-in, nothing to reset. The service stores the GitHub numeric id and the login (the login is shown as the author; the numeric id is the identity, because logins can change hands).
- **Roles**: `user` (can submit, like, favourite), `maintainer` (can approve and return), `admin` (can add and remove maintainers, delete accounts, read the audit log). The first admin is set in the host's configuration, never by a request.
- **Maintainers are listed in the repository as well** (a file in git), so that who may approve is also public; the database role follows that file at each deploy. (Decision in section 12.)
- **Enterprise later.** A workspace (ADR 0001) is a group of accounts that share data. It adds `workspaces` and `memberships` (user, workspace, role) to the same tables; the sign-in, sessions and the permission checks are the ones above, with the check "is this user a member of that workspace with this role" in front of every workspace route. The hub's public data stays outside every workspace.

## 6. Options for where it runs

All three keep the same design (sections 2 to 5). Money is a rough monthly order of magnitude for a hub with a few thousand visitors a month and a few hundred accounts, in US dollars, and should be re-checked with the host's price list when chosen.

| | (a) One VPS | (b) Managed app host (Fly.io, Render and the like) | (c) Cloudflare Workers + D1 |
|---|---|---|---|
| What | One small Linux machine. A Python service behind a reverse proxy that handles TLS, plus SQLite (a Postgres on the same machine later). | The same Python service as a container or a web service; a small volume for SQLite, or the host's managed Postgres. | JavaScript/TypeScript (or the Python beta) Workers, D1 (SQLite at the edge) for data, Queues/Cron for the worker. |
| Cost, order of magnitude | $5 to $12 (machine) plus about $1 to $5 (backups in object storage). | $7 to $25 (app, volume, database if managed). | $0 to $5 on the usual plans; limits are per request and per database size. |
| Running it | You patch the OS, renew nothing by hand (the proxy renews certificates), watch disk and memory, and do restores. Most work, most control. | The host patches the platform and restarts; you own the app, the secrets and the backups (volumes are not backups). Little work. | Least work: no machine. Deploys are a command; scaling is not your problem. |
| Security surface | One machine on the internet: SSH, OS packages, the proxy and the app. Small and ordinary, but all yours. | The host's platform plus the app; no SSH by default. Shared tenancy. | The platform plus the Worker; very small for the app. Shared tenancy; limits on CPU time per request. |
| Lock-in | Low: plain Linux; move to another VPS in an afternoon. | Medium: a container image moves anywhere; the volume, networking and secrets setup do not. | High: the code uses the Workers API and D1; a move means a rewrite of the data layer and the worker. |
| Fit with this project | Same language as the tool (Python 3.9+; the hub service may use one small framework, since it is a separate service from the standard-library-only CLI). | Same as (a), less work. | A second language and a second toolchain for a Python project; the enterprise part (reconciliation, workspaces) is heavier to build on D1's limits. |

**Recommendation: (a), one VPS, with SQLite first.** Reasons:

1. The load is small and mostly reads of static files, which do not touch the backend. SQLite in WAL mode handles this with room to spare, and one file is trivial to back up and to inspect.
2. Cost is a fixed small number, which suits "prepare the ground" more than a usage price.
3. Lock-in is lowest, and the enterprise edition can move to Postgres later without changing the host.
4. The work of (a) (patching, restores) is real but small, and it is mostly done once; the checklist is in section 8.

If the user would rather have no machine to look after, **(b) is the second choice**: the same app, a little more money, much less work. (c) is cheapest, but costs a rewrite in another language and the highest lock-in; it is not recommended for a service that is meant to grow an enterprise part.

## 7. Interfaces (to be written in SPEC section 16 when built)

A short list, so the shape is clear. Every route returns JSON with a fixed set of fields and fixed error codes, never a piece of the submitted text, and takes at most 128 KiB of body (the size of a workflow file plus slack).

- `GET /api/me`, `POST /api/logout`; `GET /auth/github` and `GET /auth/github/callback` (section 8).
- `POST /api/submissions` (create or replace a draft), `POST /api/submissions/{id}/submit`, `GET /api/submissions` (mine), `GET /api/submissions/{id}`.
- `GET /api/queue`, `POST /api/queue/{id}/approve`, `POST /api/queue/{id}/return` (maintainers).
- `PUT /api/likes/{workflow}`, `DELETE /api/likes/{workflow}`, same for favourites; `GET /api/search?q=`.

Each state-changing route needs the session and the CSRF token of section 8.

## 8. Security

Threats first, then what is done. The attacker we design against: an anonymous visitor, a malicious contributor, a stolen session, a leaked secret, and a submission written to manipulate whoever or whatever reads it.

**Sign-in.**
- OAuth authorization-code flow with **PKCE** (S256) and a random **`state`** bound to the browser (stored in a short-lived cookie, compared in constant time, single use). The redirect address is fixed in configuration, never taken from the request.
- Ask GitHub for the least scope: none beyond reading the public profile (`read:user` is not needed for the public id and login). No repository permission is requested from users; the App has its own.
- The service never stores a GitHub access token: it uses it once to read the id and login, then drops it.

**Sessions and cookies.**
- A random 256-bit session token; the database stores only its hash. The cookie is `__Host-` prefixed, `Secure`, `HttpOnly`, `SameSite=Lax`, path `/`, no `Domain`, lifetime 14 days sliding to a hard maximum of 30. Sign-out and "sign out everywhere" delete the rows.
- A new session id after sign-in (no fixation). Maintainer actions ask for a session younger than 12 hours, else the user signs in again.

**CSRF and browser safety.**
- Every state-changing route needs a **CSRF token** (a per-session value sent in a header, not a cookie) in addition to `SameSite`, and checks `Origin`. JSON bodies only (a form-encoded body is refused).
- Responses carry a strict `Content-Security-Policy` (no inline script, no third-party origin), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on API routes. The sign-in pages use no script that is not served by the same origin.

**Abuse, size and rate.**
- **Rate limits** per account and per address (sliding window) on sign-in, submissions, likes and search, with stricter limits for new accounts. A cap on open drafts and pending submissions per account (for example 5 and 3). A burst beyond the cap is refused with a fixed code and a retry time.
- **Limits** on every input: 128 KiB per body, the format's own sizes (SPEC 15.1), a maximum of 20 requests a minute to search, a ceiling on search query length, no regular expression built from user input.
- **Spam and abuse**: an account must be at least a few days old on GitHub to submit (decision in section 12); returned submissions with the same text are refused; maintainers can block an account (the block is in the audit log).
- Nothing a contributor sends is public **before approval**: the queue, the drafts and the reasons are visible only to their author and to maintainers.

**The submission as an attack.**
- The check of SPEC section 15 runs on arrival and again at approval (the file may not have changed between, and the scan may have; the second run uses the current rules).
- The maintainer reads the text in the **framed view** (section 15.7): a fixed frame, every line prefixed, numbers instead of ids outside it, so that text in a submission cannot pass as the interface or as an instruction.
- No part of a submission is ever put into a prompt, a command line, a shell, a file path or an SQL string. SQL uses bound parameters only; file names come from the id (a checked name, `[a-z0-9-]`), never from the text.
- The GitHub App pull request contains only the one file. The existing `pr-check` and the human merge remain.

**Secrets.**
- OAuth client secret, App private key, session signing and database keys live in the host's secret store or in an environment file readable only by the service user, **never in the repository** (the pre-push check already refuses secret-shaped strings). They are rotated on a schedule and at once after any suspicion of a leak; the App key can be revoked on GitHub.
- The service runs as an unprivileged user, with a read-only code directory and a writable data directory only.

**Backups and recovery.**
- A consistent copy of the database every hour (SQLite online backup, or `pg_dump`), encrypted, kept off the machine in object storage under a different account, with 30 days of history. **A restore is tested** once before launch and then every quarter, and the steps are written down. The git repository is itself a complete backup of everything public.
- The service can be rebuilt from git plus a backup plus the secrets; the document in `docs/` says how.

**Logs.**
- Logs hold the time, route, status code, a request id and the internal user id. They do not hold the body, a submission's text, an IP address in clear (a salted hash with a daily salt for rate limiting only), a session token or a name. Kept 30 days.
- The audit log (who approved, returned, blocked, deleted) is kept longer and holds no submission text.

**Updates.** The OS and the app's dependencies are patched on a schedule; the dependency list is short and pinned with hashes. A security contact address is published (decision in section 12).

## 9. Personal data and the law

**Fields stored, and only these:**

| Field | Why | Kept |
|---|---|---|
| GitHub numeric id | identity | until the account is deleted |
| GitHub login | shown as the author; matched against `author` in the file | until the account is deleted (the author line in a published workflow stays in git, see below) |
| Role, created, last seen | permissions and housekeeping | as above; last seen rounded to the day |
| Session token hash, expiry | sign-in | until expiry or sign-out |
| Submissions, reasons from maintainers | the work itself | drafts: until deleted by the user or 90 days after the last edit; returned ones 90 days; published: in git |
| Likes, favourites (user, workflow id, time) | the feature | until the user removes them or the account is deleted |
| Audit entries (actor id, action, target id, time) | accountability | 2 years; the actor is shown as the internal id |
| Rate-limit counters (hashed address, count) | abuse control | 24 hours |

**Not stored**: the email address (not requested), the name or avatar from GitHub, the access token, IP addresses in clear, passwords, the text of anything but submissions and reasons, tracking identifiers. The site has no cookies other than the session cookie, no analytics and no third-party script (as today).

**Deleting an account.** A page and an API call delete the user's row, sessions, likes, favourites, drafts and returned submissions at once, and anonymise the audit entries (the actor becomes "deleted user"). **What is already in git cannot be erased from there**: a published workflow is licensed CC BY 4.0 and carries the author's login in `workflow.json`. The privacy notice says so before the first submission, and offers the choice: on request a maintainer replaces the login in the current file with a placeholder and notes the change; the history keeps the old commit, which is a limit of git that the notice must state plainly. The service never promises erasure of public history.

**The privacy notice** (a page, in both languages, linked from every form and from the footer) must state:

1. who runs the service and how to reach them (a contact address and, where the law asks for it, a postal address or a named controller);
2. the fields in the table above, why each is kept, and how long;
3. that sign-in is by GitHub, which has its own notice, and that GitHub receives the usual information of the sign-in;
4. that published workflows are public, licensed CC BY 4.0, carry the author's login, and live in git history;
5. that there are no ads, trackers, analytics or sale of data, and no transfer except to the hosting provider and the backup storage (named), with the country they run in;
6. the rights of the person (see, correct, delete, export their data) and how to use them (the page and API above; a human answer within 30 days);
7. cookies: one session cookie, needed for sign-in, set only after sign-in begins;
8. children: the service is not for people under 16 (or the age the user's law sets);
9. how a data breach would be told to the people concerned.

Which law applies (the GDPR if people in the EU use it, others by place) depends on where the service runs and where its users are; the notice and the deletion path above are written to meet the GDPR's principles (minimum data, purpose, access, deletion), so one document serves. **This ADR is not legal advice**; the user should have the notice read by someone qualified before launch (section 12).

## 10. The enterprise edition on the same base

- Accounts, sessions and roles are those of section 5. A **workspace** adds a membership table and a rule: every route that touches a workspace's data first checks the membership and the role. The isolation principle of ADR 0001 (isolate by construction) applies: a workspace's data lives in separate tables keyed by workspace id and is read only through functions that take the workspace id from the session, never from the request.
- Token reconciliation (ADR 0001 section 4) arrives as signed exports from each workspace's own caimander; the hub's backend would receive numbers only (SPEC section 9 fields), never text.
- Billing is out of scope here and would be its own ADR.

## 11. Steps, each starting with SPEC

1. SPEC section 16 (API and states), the privacy notice text, the host runbook (deploy, backup, restore, rotate keys).
2. Sign-in, sessions, CSRF, rate limits, audit; no feature yet. Review focused on section 8.
3. Submissions: form and API, `hub check` on arrival, the queue with the framed view, the return reasons.
4. The GitHub App: pull request for an approved submission; status back to `published`.
5. Likes, favourites, search.
6. Launch checklist: restore test, secret rotation test, privacy notice reviewed, a security contact, a load test within the limits above.
7. Enterprise work, as its own ADR and steps.

## 12. What the user must decide

1. **Host**: (a) one VPS, (b) a managed host, or (c) Cloudflare. Recommended: (a); second choice (b). If (a) or (b), which provider and which country (it decides where personal data sits).
2. **Domain**: the name for the service and the site (the site now lives on the repository's GitHub Pages address). A domain cost is about $10 to $20 a year. Decide whether the API lives on the same name (recommended: a sub-path or a sub-domain of the same registered domain) so that cookies stay one-origin.
3. **Monthly budget**: recommended ceiling for the first year, and who pays. Rough: $10 to $20 a month for (a) with backups, $10 to $30 for (b).
4. **Who the maintainers are**: the first admin, the first maintainers, and whether the list is a file in the repository (recommended). How many maintainers are needed so that a review does not wait on one person, and what the target answer time is.
5. **Direct commit or pull request** for an approved submission (recommended: pull request).
6. **Minimum GitHub account age** to submit (recommended: 7 days) and the per-account caps.
7. **The operator in the privacy notice**: a person or an organisation, and the contact address; who answers deletion requests.
8. **Legal read-through** of the privacy notice and the terms before launch, by whom.
9. **Security contact**: an address and a policy for reports (recommended: a `SECURITY.md` and a monitored address).
10. **Data location and retention**: confirm the retention times in section 9, or change them.
