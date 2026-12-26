# ADR 0002: A backend for the workflow hub

- Status: proposed (waiting for the user's answers in section 13)
- Chinese version: [0002-hub-backend.zh-TW.md](0002-hub-backend.zh-TW.md) (kept in step with this file)
- This is a design document. Nothing here is built yet. `SPEC.md` stays the only source of formats: when a step in section 12 is built, its format or API goes into `SPEC.md` first.
- Examples use made-up names only (`acme`, `demo-pm`, `hub.example.org`, `reviewer-1`).

## 1. What this is for, and what it is not

**For.** Today the hub (SPEC section 15) is a static site: a contributor opens a pull request on GitHub, CI checks it, a maintainer reads it, and CI builds the pages. The user has decided the hub gets a backend server, to prepare for running it as a service. The backend adds:

- **Submissions**: a form and an API, so a person who does not use git can send a workflow.
- **Accounts**: sign in with GitHub (OAuth). No passwords are stored, ever.
- **A review queue**: maintainers approve or return a submission, with a reason the contributor can read.
- **Likes and favourites**, and **search** over the published workflows.
- Later, an **enterprise edition** (ADR 0001: several accounts, token reconciliation). It shares only the GitHub identity (the numeric id) with the public hub (section 11); its data and its permissions are separate.

**Not.**

- Not a replacement for public review. Every approved submission still goes through git and a pull request (section 3).
- Not a place to store a conversation, a prompt log or any agent output. The hub holds workflow files and the few account fields of section 9.
- Not a payment system. Nothing here takes money.
- No promise against a determined attacker beyond what section 8 says: this is a small service run by few people, and the design keeps its surface small.

## 2. Principles

1. **Git is the public record; the database is the workspace.** What the world can read and cite lives in the repository (`workflows/<id>/workflow.json`) and in the static pages built from it. The database holds what is in progress (drafts, queue, reasons, likes) and what must not be public (sessions, account ids).
2. **The static site stays static, and stays free of cookies and third-party scripts** (changed: one small script of its own, for copy buttons; the pages work without it). The pages (workflows, articles, `llms.txt`) are built by `caimander hub build` and served as files. **Changed since:** they are served at `caimander.com` by the hub's own VM, which builds them from the commit of main that passed CI (not by GitHub Pages; `docs/plans/hub-vm-tunnel.md` section 10), so **the home page going live now waits for the VM too**. Everything interactive lives on a separate address served by the backend (section 4). If the backend is down, readers lose nothing but the forms.
3. **The same scan runs on the way in.** The check of SPEC section 15 (`hub check`, the scan for dangerous intent) runs when the API receives a submission, and again at approval. A submission that fails is returned to its contributor with the same one-line messages the CLI prints (a place and a rule, never a piece of the text).
4. **Submitted text is data, always.** The backend never executes it and never reads it as a command. Wherever it is shown to a maintainer or copied for an AI, it is framed like SPEC 15.7.
5. **Least data.** Section 9 lists the only fields stored.
6. **Small and boring.** One web process, one worker, one database file. Standard parts. Few people will run it.
7. **The files decide who has power, not the database.** Who may approve is written in a file in git that only the repository owner can change (section 5). A stolen or edited database cannot make anyone a maintainer.

## 3. How a submission becomes a public workflow

```
contributor --(form or API)--> backend: size limits, hub check, rate limit
                                  |
                          status: pending (database)  <--- not public
                                  |
                  a maintainer other than the author reads it in the queue
                  (whole text, both languages, framed view, with the content hash)
                          |                                |
                   returned + reason                   approved: the hash is fixed
                   (contributor sees it,                   |
                    may edit and resubmit)       worker (own system user) writes the file
                                                 to the bot account's fork and opens a PR
                                                 from the fork to this repository
                                                         |
                       CI treats it as an untrusted fork: hub check, pr-check,
                       compares the hash in the PR text with the file; owner merges
                                                         |
                                      main branch -> static pages, llms files, sitemap
```

- **The service opens a pull request from a fork; it never pushes to this repository.** A GitHub App cannot own a fork, so the fork belongs to a **dedicated bot account or organisation** (never a person's own account) and the App is installed on it and on this repository. There is no "direct commit" option: the human merge, branch protection and CI stay the only way into `main`. Section 8 says what permissions the App and the bot account have.
- **Who is the author.** The `author` in the written file is set by the backend from the signed-in session's GitHub login. Whatever the submitted text says there is replaced (the form does not offer the field). `contributors` may list only the submitter's own login; any other login is listed only after a maintainer has confirmed, in the queue, that this person agreed. The licence statement (CC BY 4.0, the box of the PR template) is made by the submitter in the form and stored with the submission.
- **Approval is bound to the content.** The queue shows the exact bytes that will become `workflow.json` and their SHA-256. Approval stores that hash. The worker hashes the file again before it opens the pull request, and the PR text carries the hash; CI recomputes it from the file and fails the check if they differ. Any edit after approval makes the submission `pending` again.
- **A maintainer cannot approve their own submission.** Another maintainer must. With one maintainer only, their own workflows go through an ordinary pull request as today.
- **A reason never quotes the submission's text**; it names a field, a line number and a rule. It is shown to the contributor.
- **A published workflow can be edited by its owner** through the same path (a new pull request that changes the file). **Taking one down is always done by a maintainer, by hand**: the owner asks (an issue or the site's contact), and a maintainer opens an ordinary pull request that deletes the folder. The App never deletes a file, and `pr-check` refuses a deletion from it (SPEC 15). See ownership below.
- **Ownership and ids.** The database keeps `workflow id → owner's GitHub numeric id` for everything that came in through the backend.
  - A workflow that came in through git (all today's, and any later hand-made pull request) has no owner row. The backend refuses to edit it for a normal user; a maintainer may, or it is handled in git. Taking down is never done by the backend.
  - An id is reserved when the first draft is saved, for that user only; a reservation unused for 30 days is released. An id that exists in git or is reserved or pending is refused to anyone else. A maintainer can release a reservation or mark an id as reserved (names that would pass as official ones, for example the project's own name).
  - First come, first served at the draft stage; once published, the owner row stays until a maintainer reassigns it.
- **States**: `draft` → `pending` → `returned` (with a reason; back to `draft`) or `approved` → `pr_open` → `published`. Also `scan_failed` (the check at approval failed with the current rules: back to the maintainer and the contributor with the rule messages), `closed` (the pull request was closed without merging: the maintainer's reason is copied from the PR; the contributor may resubmit; nothing is reopened automatically) and `withdrawn`. Only `published` is public, and "public" means "merged into git".
- **Opening the pull request is publication.** A pull request, and the bot account's fork it comes from, is public the moment it is opened and cannot be recalled (GitHub keeps what was public, and other people may have copied it). So approval in the queue is the point of no return, and the form and the privacy notice say so before submission (section 9).

## 4. Parts and data

| Part | What it does |
|---|---|
| Static site | Built by CI from git, as today, at `hub.example.org`. No cookies, no third-party scripts, no calls to the backend. It links to the app address for sign-in, submitting, search and likes. |
| App (web process) | At `app.hub.example.org` (a separate address). It serves its own pages and the JSON API: sign-in, submissions, queue, likes, favourites, search, account page. It has no GitHub key. |
| Database | One SQLite file (WAL). Users, sessions, submissions, reviews, likes, favourites; a search index over published workflows. |
| Worker | A separate process under a separate system user, the only one that can read the GitHub App's private key. It takes approved submissions from the database, opens pull requests, and polls GitHub for their state. It makes outgoing calls only. |
| GitHub App and bot account | The bot account owns the fork; the App is installed on it and on this repository, writes the file to the fork and opens the cross-repository pull request; read access to pull requests for the status poll. |
| GitHub OAuth app | Sign-in only. A different registration from the App, with different secrets. |

**Why two addresses.** The static site has no cookie and no third-party script, and keeps saying so. The sign-in cookie is set by the app address only (host-only, no `Domain`). This also keeps a bug in the app away from the pages that AI crawlers and readers see.

**Likes.** The app counts them; the static pages show no like counts in this version (a count would need either a script or a rebuild per like). If the user wants counts on static pages later, the build may read a public `likes.json` the app publishes once an hour. Reading it at build time changes SPEC 15's rule that the build uses no network (see section 13, item 12). Likes are never used to rank or sort anything (section 8).

**Search** runs over the published workflows only (title, summary, role names, industry), built from the same files as the pages, on the app address. With SQLite it is an FTS5 table rebuilt after each publish. Every query is split into words and each word is passed to FTS5 as a quoted literal phrase: no query operators, no column filters, no wildcards a user can type. A length limit applies. Results show titles as data (escaped), never as markup.

**Tables** (names are examples; the SPEC step fixes them): `users` (internal id, GitHub numeric id, login, role cache, GitHub account creation date, created, last sign-in), `sessions` (hash of the session token, user, created, expires), `oauth_attempts` (state hash, PKCE verifier, expiry; single use), `consents` (user, notice version, time), `submissions` (id, user, state, `workflow.json` bytes, content hash, scan result, created, updated), `reviews` (submission, maintainer id, decision, reason, hash approved, time), `workflow_owners` (workflow id, owner numeric id), `reservations` (id, user, expiry), `likes` and `favourites` (user, workflow id; no time), `blocks` (keyed hash of numeric id, reason code, time), `deletions` (keyed hash of numeric id, time), `audit` (time, actor, action, target; no submission text).

## 5. Accounts and permissions

- **Sign-in is GitHub OAuth only.** No password, no email sign-in, nothing to reset. The service stores the GitHub numeric id and the login (the login is shown as the author; the numeric id is the identity, because logins can change hands).
- **Hub roles** are named `hub_user` (submit, like, favourite), `hub_maintainer` (approve, return, confirm contributors) and `hub_admin` (pause intake, block accounts, delete accounts, read the audit log). They are separate from any workspace role of the enterprise edition (section 11).
- **The file decides.** `MAINTAINERS.json` in the repository lists maintainers and admins **by GitHub numeric id** (a login may sit beside it as a label, never used for a decision).
  - Only the repository owner can merge a change to that file: today the owner is the only person who can merge, and CODEOWNERS marks the file as the owner's (a second code owner or a ruleset becomes necessary when someone else gets write access: section 13, item 13), and the GitHub App can neither push to this repository nor get a change to that path merged.
  - **Only the file counts.** The database holds a cached role per user, refreshed from the file in git at each deploy and by a poll every 5 minutes. The database can never add or remove a maintainer or an admin, and no API route does either. The first admin is the owner's id in the file, not a setting on the host.
  - **A removal takes effect at the next refresh** (about 10 minutes at the slowest, 5 by default; for an immediate effect an admin forces a refresh from the admin interface and then confirms the role is gone): at that refresh the user's role drops and **all their sessions are deleted**, so an open queue page of theirs is refused on its next action. Every maintainer action also checks the role cache's age and refuses if it is older than 15 minutes (fail closed). An admin can force a refresh from the admin interface.
  - **Nobody approves their own submission** (checked on the numeric id).
- **Maintainer sessions are young**: an action in the queue needs a session younger than 12 hours, else the user signs in again.
- **Who reads the file.** The worker (not the web process) fetches `MAINTAINERS.json` from the main branch of the public repository over HTTPS and writes the role cache; the web process only reads the cache.
- **Enterprise later.** See section 11. The public hub's data stays outside every workspace.

## 6. Options for where it runs

All three keep the same design (sections 2 to 5). Money is a rough monthly order of magnitude for a hub with a few thousand visitors a month and a few hundred accounts, in US dollars, and should be re-checked with the host's price list when chosen.

| | (a) One VPS | (b) Managed app host (Fly.io, Render and the like) | (c) Cloudflare Workers + D1 |
|---|---|---|---|
| What | One small Linux machine. A Python service behind a reverse proxy that handles TLS, plus SQLite (Postgres on the same machine later). | The same Python service as a container or web service; a small volume for SQLite, or the host's managed Postgres. | JavaScript/TypeScript (or the Python beta) Workers, D1 (SQLite at the edge) for data, Queues/Cron for the worker. |
| Cost, order of magnitude | $5 to $12 (machine) plus about $1 to $5 (backups in object storage). | $7 to $25 (app, volume, database if managed). | $0 to $5 on the usual plans; limits are per request and per database size. |
| Running it | You patch the OS, watch disk and memory, and do restores (the proxy renews certificates). Most work, most control. | The host patches the platform and restarts; you own the app, the secrets and the backups (volumes are not backups). Little work. | Least work: no machine. Deploys are a command; scaling is not your problem. |
| Security surface | One machine on the internet: SSH, OS packages, the proxy and the app. Small and ordinary, but all yours (hardening list in section 8). | The host's platform plus the app; no SSH by default. Shared tenancy. | The platform plus the Worker; very small for the app. Shared tenancy; limits on CPU time per request. |
| Lock-in | Low: plain Linux; move to another VPS in an afternoon. | Medium: a container image moves anywhere; the volume, networking and secrets setup do not. | High: the code uses the Workers API and D1; a move means a rewrite of the data layer and the worker. |
| Fit with this project | Same language as the tool (Python 3.9+; the hub service is a separate service from the standard-library-only CLI and may use one small framework). | Same as (a), less work. | A second language and toolchain for a Python project; the enterprise part is heavier to build on D1's limits. |

**Recommendation: (a), one VPS, with SQLite first.** Reasons:

1. The load is small and mostly reads of static files, which do not touch the backend. SQLite in WAL mode handles this with room to spare, and one file is trivial to back up and to inspect.
2. Cost is a fixed small number, which suits "prepare the ground" more than a usage price.
3. Lock-in is lowest, and the enterprise edition can move to Postgres later without changing the host.
4. The work of (a) (patching, restores) is real but small, and the checklist is in sections 7 and 8.

If the user would rather have no machine to look after, **(b) is the second choice**: the same app, a little more money, much less work. (c) is cheapest, but costs a rewrite in another language and the highest lock-in; it is not recommended for a service that is meant to grow an enterprise part.

## 7. Who runs it, and what happens when it breaks

**Operator duties** (the user names the people in section 13; the duties are fixed here):

| Duty | Who | How often |
|---|---|---|
| System and dependency updates | the operator (automatic security updates on; a manual pass for the rest) | security updates daily; a review of the rest monthly |
| Backup check: a backup exists, is recent and can be opened | the operator | an alert if a daily backup is missing; a restore trial once a month (section 8) |
| Certificate renewal | automatic in the proxy; the operator watches the expiry alert | alert at 14 days left |
| Attack or outage | the operator on duty, with the repository owner as second; the admin interface is reached over the tailnet | acknowledge within the target time the user sets (section 13) |
| Contact | one published address (security and privacy, `SECURITY.md` and the privacy notice) read by the operator | answered within 30 days at the latest; security reports acknowledged in 3 days |

**If the backend is down, the static site still works** (if the VM or the Tunnel is down, the site is down with it; an edge cache may cover a short while, with no promise). Workflow pages, articles, `llms.txt`, the sitemap and everything a reader or a crawler uses are plain files that do not call the backend. What pauses is only signing in, submitting, likes and favourites, search and the queue. **An outage loses nothing**: drafts are in the database, and the worker retries opening pull requests when it is back. **A restore from backup loses at most one day**: what was written since the last daily backup (a draft, a like, a new submission) is gone; the records that leave the machine at the moment they happen (approvals, deletions and blocks, section 8) are not.

**Monthly cost ceiling.** The user sets a number (section 13). The design must fit under it with one machine, backups and a domain; nothing in it scales its cost with traffic. If a bill nears the ceiling, the operator tells the user before anything is changed.

**Incident steps** (written in the runbook before launch): pause intake (section 8), preserve logs, rotate the secrets involved, restore from backup if the database is in doubt, tell affected people as the privacy notice promises.

## 8. Security

Threats first, then what is done. The attacker we design against: an anonymous visitor, a malicious contributor, a stolen session, a leaked secret, a stolen backup, and a submission written to manipulate whoever or whatever reads it.

**What faces the internet.**
- **Only port 443.** The firewall drops everything else. Certificates are obtained with a method that needs only 443 (TLS-ALPN-01 or DNS-01), so port 80 stays closed.
- **SSH is not on the internet**: it listens only on the tailnet (or on a local address reached by a console), with keys only; no password login, no root login. If the user cannot use a tailnet, SSH is limited to listed addresses and keys only.
- **The admin interface is not public, and is not open to everyone on the network either.** It listens on the tailnet or on localhost only, not reachable from the app address. The tailnet's access rules (ACL) let only the operators' devices reach it, and it asks who is calling (the tailnet identity, or a separate sign-in) and allows only listed operators. **Every action records the operator** in the audit log. The protection of the tailnet account itself is a decision in section 13.
- The services run as unprivileged users with the code directory read-only; only the data directory is writable. The worker and the web process are different system users.
- **Host hardening list** (done once, then monitored): automatic security updates; the firewall rule above; the SSH settings above; no other listening port (checked by a monthly scan from outside, and an alert on any change); time sync; disk and memory alerts; an uptime check of the static site and of the app address from outside; an alert on failed-login bursts; a minimal set of installed packages; the proxy and `sshd` log settings of the Logs paragraph below.

**Sign-in.**
- OAuth authorization-code flow with **PKCE** (S256) and a random **`state`**. State and verifier are kept in a **server-side one-time record** (`oauth_attempts`, bound to the browser by a short-lived `__Host-` cookie holding only a random handle, expires in 10 minutes, deleted on first use, compared in constant time). The redirect address is fixed in configuration, never taken from the request.
- Ask GitHub for the least scope: none beyond the public profile. The service never stores a GitHub access token: it uses it once to read the numeric id, login and account creation date, then drops it.
- **The OAuth app is not the GitHub App.** Two registrations, two secrets: a leak of one does not give the other's powers.

**Sessions and cookies.**
- A random 256-bit session token, looked up by its hash. There is **no signing key**: a cookie is only a random handle, and the database is the only truth, so there is nothing to sign and nothing more to leak.
- The cookie is `__Host-` prefixed, `Secure`, **`HttpOnly`**, `SameSite=Lax`, path `/`, no `Domain`; lifetime 14 days sliding to a hard maximum of 30. Sign-out and "sign out everywhere" delete the rows. A new session id after sign-in (no fixation).
- Only the app address sets cookies. The static site sets none.

**CSRF and browser safety.**
- Every state-changing route needs a **CSRF token** (a per-session value sent in a header, not a cookie) in addition to `SameSite`, and checks `Origin`. JSON bodies only.
- Responses carry a strict `Content-Security-Policy` (no inline script, no third-party origin), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on API routes. The app's pages load scripts only from their own address.

**Abuse, size and rate.**
- **Rate limits** per account and per address (sliding window) on sign-in, submissions, likes and search, stricter for new accounts. A cap on open drafts and pending submissions per account (for example 5 and 3).
- **A cap on pending submissions for the whole queue** (for example 50), after which new submissions are refused with a fixed code and a message that the queue is full. **A pause switch** (admin interface only) stops intake at once, for an attack or a flood; sign-in, reading and the maintainers' work continue.
- **Limits** on every input: 128 KiB per body, the format's own sizes (SPEC 15.1), a ceiling on search query length, 20 search requests a minute, no regular expression built from user input.
- **Spam and abuse**: the GitHub account must be a few days old to submit (decision in section 13); a submission that was returned and is sent again unchanged is refused; maintainers can block an account (the block is in the audit log and kept as a keyed hash of the numeric id).
- **Likes** need a signed-in user and an id that exists among the published workflows (anything else is refused). They are never used to rank, sort or recommend.
- Nothing a contributor sends is public **before approval**: the queue, the drafts and the reasons are visible only to their author and to maintainers.

**The submission as an attack.**
- The check of SPEC 15 runs on arrival and again at approval (the second run uses the current rules; a failure is the state `scan_failed`).
- **The frame markers are forbidden inside submitted text**: a submission containing a begin or end frame line of SPEC 15.7 (or anything that looks like one) fails the check, so text cannot close the frame early.
- Maintainers read the text in the **framed view** (SPEC 15.7): a fixed frame, every line prefixed, numbers instead of ids outside it. **When a maintainer pastes it to an AI to help review, they paste the framed version only**, never the raw text. Reasons for a return do not quote the submission; they name a place and a rule.
- No part of a submission is ever put into a prompt, a command line, a shell, a file path or an SQL string. SQL uses bound parameters only; file names come from the id (a checked name, `[a-z0-9-]`), never from the text.

**The GitHub App.**
- **Least permission.** The bot account's fork is where the file is written (contents write on the fork only). The App has on this repository only **pull requests: write** (to open the cross-repository pull request and read its state) and metadata read. It has **no `workflows` permission**, no administration, no contents write on this repository, no secrets. The pull requests are opened with **"allow edits by maintainers" off**.
- Its pull requests are **untrusted forks to CI**: the workflow must run with the `pull_request` event and a read-only token, never with secrets, take its own code from the base branch only, and read from the pull request only the one file `workflows/<id>/workflow.json`, as data. **This is a requirement of step 1 in section 12 and is not true of today's `hub-workflow.yml` until that step is done.**
- **The private key** is readable only by the worker's system user (file mode 0400, not in the repository, not in the web process's environment). The web process cannot open pull requests; it can only write rows.
- **If the private key leaks, or the web process is broken into (so the database can be written)**: an attacker can open a pull request that looks approved, **with any content and any author name**. The hash check in CI guards against accidents only, because the attacker writes both sides. They still cannot merge, cannot push to this repository, cannot change `MAINTAINERS.json` and cannot touch Actions (no `workflows` permission). So **before merging, the owner checks in the admin interface that the hash in the pull request was approved by a named maintainer**, against the append-only record of approvals that left the machine when each approval happened (an intruder on the server cannot rewrite it). Response: revoke the key in the App's settings and create a new one (minutes), pause intake, rotate, then check: list every pull request and commit by the App on GitHub and compare with that record; any with no approved submission and matching hash is closed and examined; the owner reads the diff of everything merged since the last known good day.
- **If the bot account is taken over** (password, token or its second step stolen): the attacker can write to the fork and open pull requests the same way, with the same limits and the same check before merge. Response: reset the account's credentials, remove the App's installation and install it again, check the fork's commits, and do the same listing as above. The bot account uses two-step sign-in and is held by the owner (decision in section 13).
- **The worker is repeatable.** Opening a pull request is keyed by submission id and hash: before creating a branch or a pull request it looks for an existing one, so a retry, a crash or a restored backup cannot open a second.
- **PR state is polled** by the worker (outgoing calls only, every few minutes); there is no webhook and no inbound endpoint for GitHub.

**8.1 Cross-account pull requests: what the documentation says, and what it does not (checked 2026-12-20).** The design has one App token act on two repositories owned by two accounts (the bot's fork, and this repository). Sources read: [Create a pull request](https://docs.github.com/en/rest/pulls/pulls), [Create a reference](https://docs.github.com/en/rest/git/refs), [Permissions required for GitHub Apps](https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps).
- **Confirmed by the pages.** *Create a pull request* needs the **Pull requests: write** permission of the repository that receives it, and the page says: "To open or update a pull request in a public repository, you must have write access to the head or the source branch." (and `head` is written `username:branch` for a cross-repository pull request).
- **Not stated by the pages (do not rely on it until tried by hand).** (a) Whether a token of an installation on the **base** repository that has no write access to the fork's branch may open a pull request from that fork: the sentence above suggests the opener needs write access to the head, which the pull-request token (installed on the base repository, scoped to it) does not have; the current design uses a **second** token (contents write on the fork) for the branch and the first for the pull request, so the opener may be refused (403 or 422). (b) Whether *Create a reference* in the fork accepts a `sha` that exists only in the upstream repository (a fork shares the object store, so this is believed to work, but the page says only "The SHA1 value for this reference" and lists 422 for "Validation failed"). (c) Whether an App without the `workflows` permission can create a branch whose files include the upstream's `.github/workflows` files: the permissions page lists *Create a reference* and *Create or update file contents* in the table of the Workflows permission (write, with extra requirements), and says nothing more. Our own writes go only under `workflows/<id>/`, never under `.github/`.
- **What follows.** The current design is **not confirmed** by the documentation and the hand test of step 5 must try exactly (a), (b) and (c) with the real accounts, plus a fork with **Actions switched off**. Until then no claim is made that it works.
- **Decision (2026-12-20): keep the fork design and try it with the real accounts first** (the steps are in `docs/plans/hub-github-manual-test.md`). Only if the fork design fails there, the user chooses between A and B below.
- **Alternative A: no fork, the App writes branches in this repository.** The App is installed only on this repository (contents write, pull requests write, metadata read); the worker pushes `hub/<id>-<hash>` here and opens an ordinary same-repository pull request. A ruleset **cannot** say "this App may write only `hub/*`": an installation with contents write can in principle write any ref its token reaches, so A is safe only when **all seven** of these hold, and each is checked by hand before use:
  1. **A branch ruleset** on every branch except `hub/*`: creation, update, deletion and force-push are restricted and the App is **not** in the bypass list; `hub/*` itself may be created and updated by the App only, and a pull request from it is never auto-merged.
  2. **Rules for `main`**: a pull request is required; a **Code Owner** review is required (CODEOWNERS names the maintainers); the approval is **dismissed when new commits are pushed and the latest push must be approved again**; no bypass for anybody including the App and the owner; no force-push, no deletion.
  3. **A tag ruleset**: creating, updating and deleting tags is restricted, the App not in the bypass list (otherwise the App could move a tag that a release or a pin trusts).
  4. **Actions settings**: the default workflow token is read-only; Actions may not approve pull requests; workflows from `hub/*` branches run only the check, which takes its own code from the base branch and **fails closed** (a check that cannot run is a failed required check, not a pass).
  5. **Releases are immutable** (or only the owner publishes them): the App cannot create or edit a release.
  6. **Environment secrets are limited to `main`** (deployment branch rule), and the repository holds no secret a `hub/*` run can read.
  7. **The App has no other permission**: not `workflows`, `administration`, `actions`, `secrets`, `environments` or `pages`; a test lists the permissions the App is installed with.
  What A buys: one account, one installation, one token, no fork and no fork Actions setting. What it costs: a key that can write branches here, which stays safe only while the seven conditions stand.
- **Alternative B: a dedicated bot with a classic personal access token.** The bot account is **a collaborator of no repository**; its token has the `public_repo` scope only; it pushes to its own fork and opens the pull request as any outside user can on a public repository, so its **write access to this repository is zero**. (A fine-grained token has one resource owner and cannot cover the fork and this repository, so a classic one is the only single-token form.) What it costs: a **long-lived token** that sits in the worker's memory (no key file handed to a tool), **rotated by hand**, and a bot account with a second step to keep. B is **on a par with A** if the fork design fails with the App token: A concentrates risk in the App's reach here, B in a token that can only do what any stranger can.

**Secrets.**
- OAuth client secret, App private key, backup keys and the key of the keyed hashes live in the host's secret store or in files readable only by the service user that needs them, **never in the repository** (the pre-push check already refuses secret-shaped strings). Rotated on a schedule and at once on any suspicion, **except the keyed-hash key**: rotating it would make the old block and deletion hashes unmatchable, so it is not rotated; if it leaks, those hashes could be matched against known numeric ids (they are small numbers), which the notice treats as a limit of pseudonymisation (section 9). If it must be replaced, the old lists are recomputed from the off-machine copies only while the old key is still held.

**Backups and recovery.**
- A consistent copy of the database **every day** (SQLite online backup), encrypted before it leaves the machine, stored **off the machine under a different account**, 30 days of history.
- **The encryption key is kept offline and separately** (the owner holds a copy that is not on the server and not in the same storage as the backups); without it the backups are noise, and losing the server does not lose the key.
- **The backup credential can only write, not delete or overwrite** (or the bucket keeps versions or an object lock), so an intruder on the server cannot destroy the backups.
- **A failed or missing backup raises an alert** (a heartbeat the operator watches, not a silent log line).
- **A restore is tried once a month** on a scratch machine: open the newest backup, start the app against it, check the row counts and one known submission. The steps are written down.
- **After any restore**: delete **all sessions**, re-apply the deletion and block lists (accounts deleted or blocked since the backup, from the **append-only copy that leaves the machine at the time of each deletion or block**, so deleted people do not come back and blocked ones stay blocked), and let the worker's idempotent check reconcile open pull requests. Approvals are sent off the machine the same way, append-only.
- The git repository is itself a complete copy of everything public. The service can be rebuilt from git plus a backup plus the secrets; the runbook says how.

**Logs.**
- Application logs hold the time, route, status code, a request id and the internal user id. They do not hold the body, a submission's text, an IP address in clear (a keyed hash with a daily-changing key, for rate limiting only), a session token or a name. Kept 30 days.
- **The reverse proxy's access log is off, or logs without the client address**; its error log is kept 14 days. **`sshd` and authentication logs** (which contain addresses) are kept 14 days. A keyed address hash is pseudonymisation, not anonymisation (section 9).
- The audit log (who approved, returned, blocked, deleted) is kept longer and holds no submission text.

**Updates.** The OS and the app's dependencies are patched on the schedule of section 7; the dependency list is short and pinned with hashes. A security contact address is published (decision in section 13).

## 9. Personal data and the law

**Fields stored, and only these:**

| Field | Why | Kept |
|---|---|---|
| GitHub numeric id | identity | until the account is deleted |
| GitHub login | shown as the author; matched against `author` in the file | until the account is deleted (the author line in a published workflow stays in git, see below) |
| GitHub account creation date | the minimum-age check | until the account is deleted |
| Hub account created, last sign-in, role cache | housekeeping and permissions | as above; last sign-in rounded to the day |
| Workflow owners (workflow id, owner numeric id) | who may edit or remove a workflow | until the workflow is removed; when the owner's account is deleted the row becomes "no owner" (maintainers only) |
| Id reservations (id, user, expiry) | stop id squatting | released after 30 days unused, or when the account is deleted |
| Reviews (submission, maintainer numeric id, decision, approved hash, time) | accountability | 2 years; the maintainer is shown as the internal id |
| Licence statement (CC BY 4.0, time) | the submitter's declaration | with the submission; for a published one it is also in the pull request in git |
| Consent record (notice version, time) | proof that the person accepted the notice | until the account is deleted |
| Session token hash, expiry | sign-in | until expiry or sign-out |
| Submissions, scan results, maintainers' reasons | the work itself | drafts: until deleted by the user or 90 days after the last edit; returned ones 90 days; published: in git |
| Likes, favourites (user, workflow id; **no time**) | the feature | until the user removes them or the account is deleted |
| Block list (keyed hash of the numeric id, reason code, time) | so a blocked account cannot return | 2 years |
| Deletion ledger (keyed hash of the numeric id, time) | so a restore does not bring deleted people back | 2 years |
| Audit entries (actor id, action, target id, time) | accountability | 2 years; the actor of a deleted account is shown as "deleted user" |
| Rate-limit counters (keyed hash of the address, count) | abuse control | 24 hours |

**Not stored**: the email address (not requested), the name or avatar from GitHub, the access token, IP addresses in clear, passwords, the text of anything but submissions and reasons, tracking identifiers. The static site has no cookies and no third-party script; the app sets one session cookie (plus a short-lived sign-in handle) and uses no analytics and no third-party script.

**Pseudonymised is not anonymous.** A keyed hash of an address or a numeric id can still point to a person for someone who holds the key. The notice calls these pseudonymised data, and the key is kept with the other secrets.

**Inactive accounts are deleted automatically** after 24 months without a sign-in. The privacy notice says so; there is no email to warn them, so the period is long and stated.

**Deleting and exporting.** A page and an API call (`DELETE /api/me`) delete the user's row, sessions, likes, favourites, drafts and returned submissions at once, anonymise the audit entries, and add the keyed hash to the deletion ledger. `GET /api/me/export` returns the person's own fields and submissions as JSON. **What is already in git cannot be erased from there**: a published workflow is licensed CC BY 4.0 and carries the author's login in `workflow.json`. The notice says so before the first submission, and offers the choice: on request a maintainer replaces the login in the current file with a placeholder and notes the change; the history keeps the old commit, which is a limit of git that the notice states plainly. **A pull request already opened, and the fork it came from, are public and cannot be recalled** (section 3); the notice says that too, and the form says it before the person presses submit. The service never promises erasure of public history.

**Deleting an account with submissions in progress.** Drafts, pending, returned and approved-but-not-yet-opened submissions are deleted at once (nothing of them is public). If a pull request is already open, the worker closes it and the submission becomes `withdrawn`, but **what was public stays public** (the closed pull request and the fork's commits remain visible on GitHub), and the deletion page says so before it asks for confirmation. A published workflow stays in git as described above.

**The privacy notice** (a page, in both languages, linked from every form and from the footer) must state:

1. who runs the service and how to reach them (a contact address and, where the law asks for it, a postal address or a named controller);
2. the fields in the table above, why each is kept and how long, including the consent record and the block and deletion hashes, and that hashes are pseudonymised, not anonymous;
3. that sign-in is by GitHub, which has its own notice, and that GitHub receives the usual information of the sign-in;
4. that published workflows are public, licensed CC BY 4.0, carry the author's login, and live in git history, **and that a pull request opened after approval is public at once and cannot be taken back**;
5. that there are no ads, trackers, analytics or sale of data, and no transfer except to the hosting provider, the backup storage and GitHub (named), with the country they run in;
6. the rights of the person (see, correct, delete, export) and how to use them (the page and API above; a human answer within 30 days);
7. cookies: the static site sets none; the app sets one session cookie, needed for sign-in;
8. automatic deletion of accounts inactive for 24 months;
9. children: the service is not for people under 16 (or the age the user's law sets);
10. how a data breach would be told to the people concerned.

Which law applies (the GDPR if people in the EU use it, others by place) depends on where the service runs and where its users are; the notice and the deletion path above are written to meet the GDPR's principles (minimum data, purpose, access, deletion), so one document serves. **This ADR is not legal advice**; the user should have the notice read by someone qualified before launch (section 13).

## 10. Interfaces (to be written in SPEC section 16 when built)

A short list, so the shape is clear. Every route returns JSON with a fixed set of fields and fixed error codes, never a piece of the submitted text, and takes at most 128 KiB of body.

- `GET /api/me`, `POST /api/logout`, `DELETE /api/me` (delete the account), `GET /api/me/export`; `GET /auth/github` and `GET /auth/github/callback` (section 8).
- `POST /api/submissions` (create or replace a draft), `POST /api/submissions/{id}/submit`, `GET /api/submissions` (mine), `GET /api/submissions/{id}`.
- `GET /api/queue`, `POST /api/queue/{id}/approve`, `POST /api/queue/{id}/return` (maintainers; refused for the submitter's own).
- `PUT /api/likes/{workflow}`, `DELETE /api/likes/{workflow}`, same for favourites; `GET /api/search?q=`.
- Admin interface (tailnet or localhost only, not part of the public API): pause and resume intake, block and unblock, force a refresh of the maintainer file, read the audit log.

Each state-changing route needs the session and the CSRF token of section 8.

## 11. The enterprise edition: what it shares and what it does not

An earlier draft of this ADR said the enterprise edition would share "the same accounts and permissions". That promised too much. What is promised now:

- **Shared: only the identity** (the GitHub numeric id). The enterprise edition has **its own sessions, its own address and its own OAuth registration**; a person signs in to each separately, and a session of one is never valid for the other.
- **Not shared: data and permissions.** A workspace (ADR 0001) keeps its data **in its own database file at least, and better in its own process or on its own host**, so that a flaw in the public hub's code or a leak of the public database does not reach it. The public hub's database holds no workspace data.
- **Separate role names.** Hub roles are `hub_user`, `hub_maintainer`, `hub_admin`. Workspace roles are `ws_member` and `ws_admin`, named and stored apart. **A hub admin has no power over any workspace**, and a workspace admin has none over the hub.
- Token reconciliation (ADR 0001) arrives as signed exports from each workspace's own caimander; a workspace receives numbers only (SPEC 9 fields), never text.
- Everything else (billing, workspace roles, how the data is isolated, whether it is a separate service) is left to the enterprise edition's own ADR.

## 12. Steps, each starting with SPEC

1. **Change SPEC 15 first** (before any backend code). (a) `pr-check` learns to recognise the GitHub App **by its numeric id only** (a value in a repository file only the owner can change; the login is never trusted). For a pull request from the App, the check that the PR's author is the workflow's author is not applied, because the backend is responsible for `author` (section 3); instead the check requires exactly one changed file, `workflows/<id>/workflow.json`, and compares the SHA-256 in the PR text with the file's. Any other author keeps today's rules. (b) `hub-workflow.yml` is changed so that its code is checked out from the **base branch** only; from the pull request it takes only `workflows/<id>/workflow.json`, read as data; the list of changed files comes from `git diff` against the base, never from the pull request's own files. Until (b) is done, nothing in this ADR may be described as already true of CI.
2. SPEC section 16 (API and states), the privacy notice text, the host runbook (deploy, backup, restore, rotate keys, incident steps, the monthly restore trial), `MAINTAINERS.json` with its CODEOWNERS and branch-protection rules.
3. Sign-in, sessions, CSRF, rate limits, audit, the maintainer-file sync; no feature yet. Review focused on section 8.
4. Submissions: form and API, `hub check` on arrival, the queue with the framed view, ownership and id reservation, return reasons.
5. The GitHub App and the worker: fork under the bot account, cross-repository pull request, hash, polling, states `closed` and `scan_failed`. **Before building it, test the whole path by hand with the real accounts**: the fork owned by the bot account, the App's installation on both, the pull request from the fork, "allow edits" off, and what CI does with it.
6. Likes, favourites, search.
7. Launch checklist: restore test, key-rotation test, key-leak drill (revoke, list the App's pull requests, compare), privacy notice reviewed, a security contact, a load test within the limits above, a test that the static site works with the app switched off.
8. Enterprise work, as its own ADR and steps.

## 13. What the user must decide

1. **Host** — **decided (2026-12-20): the owner's existing home machine**, on these conditions: (1) the hub runs in its **own virtual machine** (not a container) that cannot reach the Docker socket or any other service's network or files; (2) its **own Cloudflare Tunnel and domain**, no inbound port opened; (3) the **three system users** (web, worker, appender) as already planned; (4) the off-machine record goes to **another machine**, and a backup is added (the home machine's own backup does not count); (5) the VM's network is **separated from the home network**: NAT plus a firewall that blocks every private range and the host's own address, and allows outgoing connections only to Cloudflare, GitHub and the off-machine record machine; (6) the VM has **limits on CPU, memory and disk** (for example 2 cores, 2 GB), so a flooded hub cannot hurt the existing services; (7) **before the VM is built, the reboot and maintenance windows are agreed with whoever runs the host** (they stop the existing services too). Building the VM and the Tunnel needs the CEO's go-ahead first. Sharing hardware with existing services stays a **residual risk**. A small dedicated VPS (1 to 2 GB) is the **fallback** if the host's resources run short or the isolation cannot be made. (The first list was: (a) one VPS, (b) a managed host, (c) Cloudflare.)
2. **Domain and addresses**: the registered domain, and the two names (the static site and the app, for example `hub.example.org` and `app.hub.example.org`). A domain costs about $10 to $20 a year.
3. **Monthly cost ceiling** for the first year, and who pays. Rough: $10 to $20 a month for (a) with backups, $10 to $30 for (b). The design must stay under the number the user sets.
4. **Who operates it**: the person (or people) for the duties of section 7, the second person for incidents, the target time to acknowledge an outage or attack, and the published contact address.
5. **Who the maintainers are**: the repository owner as admin, the first maintainers (by GitHub account; the file will hold their numeric ids), how many are needed so that a review does not wait on one person and nobody approves their own work, the target answer time, and **who merges** the pull requests (the owner alone, or the maintainers too; the maintainer file is always owner-only).
6. **Minimum GitHub account age** to submit (recommended: 7 days) and the per-account and whole-queue caps.
7. **The operator in the privacy notice**: a person or an organisation, the contact address, who answers deletion requests.
8. **Legal read-through** of the privacy notice and the terms before launch, by whom.
9. **Security contact**: an address and a policy for reports (recommended: a `SECURITY.md` and a monitored address).
10. **Data location and retention**: confirm the retention times in section 9 (including 24 months of inactivity before automatic deletion), or change them.
11. **Who holds the offline backup key**, and where the second copy of it is kept. Also **which account owns the fork** (a bot account or organisation) and who keeps its credentials, with two-step sign-in. And **the tailnet account**: who is its administrator, that it uses two-step sign-in, and which devices the access rules allow to reach the admin interface.
12. **Likes on the static pages**: not shown in this version (recommended), or shown through an hourly public `likes.json`. The second needs a change to SPEC 15's rule that the build uses no network: CI would fetch the file before the build and hand it in, and the build itself would still read only local files.
13. **Who may change the five protected paths once there is a second person with write access.** Today the repository owner is the only person who can merge, so `CODEOWNERS` is only a mark that the owner must look at `hub/app.json`, `MAINTAINERS.json`, `.github/`, `docs/hub-workflow.yml` and `CODEOWNERS` itself. It is not a lock. When another maintainer gets write access, choose: a second code owner and the rule "require review from code owners" (needs two people), or a repository ruleset that limits these five paths to the owner. Until then, do not turn on "require code-owner review" together with "no bypass": with one person it blocks every change, the owner's own included.
14. **Sign-in limit when many people share one address** (an office, a school or a mobile network behind one address): sign-in is limited to 20 starts per 10 minutes per address. Recommended: keep it; if a real group is turned away, raise it or add an allow-list for a named address by hand. The user decides whether to loosen it before launch.
