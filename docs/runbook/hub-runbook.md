# Hub runbook

For the person who runs the hub service. English only; the privacy notice and the ADR have their own translations. **No page here holds a secret,
a real name or an address of the live hub**: write those in the host's own notes. The words in angle brackets are for you to fill in.

The files that go with it: `deploy/hub/` (unit files, proxy, firewall), `docs/runbook/launch-checklist.md` (what must be true before the hub is
public), `docs/runbook/drills.md` (the drills and where their results are written), `docs/plans/hub-vm-tunnel.md` (the host).

## 1. The parts and their order

| Part | Program | Own user | Listens on |
|---|---|---|---|
| appender | `python3 -m hub_service.appender` | `hub-appender` | a Unix socket (0660, group of the web, worker and admin users) |
| web | `gunicorn ... hub_service.wsgi:application` | `hub-web` | a Unix socket for the proxy |
| admin | `python3 -m hub_service.admin` | `hub-admin` | a Unix socket for the tailnet side of the proxy; no TCP port |
| worker | `python3 -m hub_service.worker` | `hub-worker` | nothing |

**Start order**: appender first, then web and admin, **the worker last**. Stop in the reverse order. After any loss of the database the worker
starts only after step 6 of section 7. The web process and the worker share the database file (mode 0660, a group only they and the admin
program are in). The worker's user is listed in `HUB_APPENDER_WRITERS` for `deletion` and `unblock`, the web process's user for `approval` and
`deletion`, the admin user for `block`, `unblock` and `find`; **root is in none of them**.

## 2. Every day, with no one looking

- **Backup** (`hub-backup.timer`, 03:10): `python3 -m hub_service.ops backup`: SQLite's own online copy, encrypted by the command in `HUB_BACKUP_ENCRYPT`
  (a public-key tool: the host holds the public half and can write backups but not read them), handed to a target that takes a new name and
  refuses an old one. The credential on the far side can **add** files and nothing else, so a host that is taken over cannot destroy the
  copies. The row counts go beside each backup (`*.counts.json`: table names and numbers only).
- **Heartbeat**: after a delivered backup the unit sends one ping (`HUB_HEARTBEAT`) to a dead-man's-switch service; the far side alerts when a
  day passes **without** one. A backup that fails silently is therefore a missing ping, not a missing message.
- **Alerts** (`hub-alerts.timer`, every 5 minutes): free disk under 2 GiB, and `/api/health` not answering. Both run `HUB_NOTIFY` (a command that
  takes the message last: a mail or a push). Test both at install time (the launch checklist) and again after any change of the host.
- **Monthly restore trial** (`hub-restore-check.timer`): see section 7, trial form.
- **Monthly scan from outside**: `python3 -m hub_service.ops ports <public address of the VM's host side>` finds every open port that is not 443
  (the Tunnel makes none, so the expected answer is "only the allowed ports are open" with nothing open at all).
- **Scheduled `VACUUM`** (monthly, in a maintenance window, with the worker stopped): the database sets `secure_delete`, but free pages and old
  backups still hold deleted rows until they are rewritten or age out. After the `VACUUM`, backups older than the retention you chose are removed
  **on the far side by its owner** (this host cannot).

## 3. The owner's step before merging an App pull request

Every pull request the hub's App opens carries a content hash in its text. **Before you merge:**

1. Read the hash in the pull request's text.
2. Look it up in the admin interface: `GET /admin/approval?hash=<hash>` through the tailnet name. It answers from the **off-machine record** only.
3. Merge **only if** it returns a named maintainer (their numeric id) and the workflow slug and submission number match the pull request.
4. If it returns "not found" (no approval, or a chain that does not hold): **do not merge.** Close the pull request, note the number, pause intake
   (section 5) and go to section 9 (incident). A pull request that looks approved but has no line in the record is what a stolen App key or a
   broken-into web process produces (ADR 0002 section 8).

## 4. Removing a maintainer

Edit `MAINTAINERS.json` by the usual pull request. The service learns it at the worker's next sync, **about 10 minutes at the slowest** (`HUB_SYNC_SECONDS`).
To make it immediate: `POST /admin/refresh-roles`, wait for the worker's next look (a few seconds), then check that the person's role is gone and
their sessions with it (`GET /admin/audit`, and ask the person to open the queue: it must say forbidden). Until then they are still believed. Fetching
the list from the GitHub API instead (faster, a second source of truth) is left for later.

## 5. Pausing intake, and when the appender is down

`POST /admin/pause` stops new drafts and submissions at once (reading, search, sign-in, withdrawing and the maintainers' work go on); `POST /admin/resume`
reverses it. **The pause needs no appender.** If the appender is down, approvals and blocks stop on their own (they fail closed: nothing is done
without the record): **pause first**, then fix or restart the appender, then resume. **The record proves a write, not the truth** (SPEC 16.13):
a line says someone with the web user's rights asked for it, not that a person decided; that is why section 3 exists.

## 6. Settings that must be right (checked by `launch-checklist.md`)

- `HUB_PROXY_HEADER` is the header our proxy writes, and the proxy **overwrites** any copy the client sent (`deploy/hub/nginx-hub.conf`). The
  start-up reminder of SPEC 16.1 ("every visitor counts as the proxy") **must not appear** in the production log.
- The admin program is reached only through its Unix socket; the proxy's user is in `HUB_ADMIN_GROUP` and nobody else; the proxy **sets** the
  identity header and removes any client copy with either spelling; `HUB_ADMIN_HOST` equals the name the proxy forwards.
- SQLite 3.27 or newer with FTS5 (`python3 -c "import sqlite3; print(sqlite3.sqlite_version)"`; the service refuses to start without it).
- The record file belongs to the appender's user and has the system's append-only flag (`chattr +a`, or `chflags sappnd`); **the off-machine side
  receives the newest `seq` and line hash after every write** (a cut-off end is invisible to the chain alone), and the check in section 7 compares them.
- **One App for one environment**: test, staging and production each have their own App registration, key file and bot fork; a key is never copied
  between them, and the test App is deleted (or kept with no installation) when the by-hand test of `docs/plans/hub-github-manual-test.md` is done.

## 7. Restoring after a loss

**Order matters.** A copy older than a deletion would bring a deleted person back, and a worker that starts too early would open a second pull request.

1. Stop everything. Fetch the newest backup and its counts file from the far side with the **read credential kept elsewhere**.
2. `python3 -m hub_service.ops restore <backup> <scratch dir> --decrypt-cmd <your decrypt command> --counts <its counts file>`. It decrypts, checks
   SQLite's own integrity check, brings the tables up to date (`db.migrate`), **empties `sessions` and `oauth_attempts`** (nobody stays signed in from
   before the loss), and compares every table with the counts file. A difference is printed and the command ends with 1: stop and think.
3. Move the restored `hub.db` to `HUB_DB_PATH` (mode 0660, the shared group).
4. Re-apply deletions, blocks and unblocks from the **off-machine copy** of the record:
   `HUB_ID_HASH_KEY=<key> python3 -m hub_service.reapply <db> <off-machine copy of the record>`. Exit 3 is a warning that deletion lines matched nothing: read it.
   Then compare the copy's last `seq` and line hash with the appender's own (the appender's file is the record's source; the copy must not be shorter).
5. Start the appender, then the web process and the admin program. **Do not start the worker.**
6. Before the worker: read the off-machine record and list the bot's open pull requests on GitHub. Then start the worker: it finds each pull request
   again by its branch name and never opens a second, and it closes any open pull request of the bot that no `pr_open` row has (and deletes its branch).
7. Afterwards compare the bot's open pull requests with the `pr_open` rows by hand, once.
8. Run `python3 -m hub_service.ops check <public url> ...` (section 6 items) and write the time and the backup's name in the host's notes.

**Trial form (monthly)**: steps 1 to 2 and a start of the web process on the scratch copy (`GET /api/health` answers 200); the unit
`hub-restore-check` does it and runs `HUB_NOTIFY` on any difference.

## 8. Keys and secrets: rotation

| Secret | Where it lives | Rotate by |
|---|---|---|
| OAuth client secret | `web.env` | make a new one in the OAuth App, change the file, restart web; old one revoked |
| App private key | `app-key.pem` (worker) | make a new key in the App, replace the file, restart the worker, **delete the old key on GitHub** |
| `HUB_ADDRESS_KEY` | `web.env`, `worker.env` | change both, restart; only the daily address hashes (and limits counters) reset |
| Backup encryption key pair | the private half is **not on this host** | make a new pair, change `HUB_BACKUP_ENCRYPT`; keep the old private half for the old backups |
| Appender / admin / operator identities | `appender.env`, `admin.env` | edit the lists, restart |
| Tunnel credentials | `/etc/cloudflared/` | make a new Tunnel token, replace, restart `cloudflared` |
| Bot account password and token | the bot's owner | reset, then see section 10 |

**`HUB_ID_HASH_KEY` is not rotated** (ADR 0002 section 8): changing it would make every block and deletion entry meaningless. The rotation script's
list **must not** contain it, and the rotation drill checks that. If it leaks, the hashes can be matched to GitHub numbers: that is a privacy
incident (section 9), not a rotation.

## 9. Incident steps

1. **Pause intake** (`POST /admin/pause`).
2. **Preserve logs**: copy the service log and the proxy's error log aside before anything restarts; do not delete.
3. **Rotate the secrets involved** (section 8). For a stolen App key or a suspected break-in of the web process: revoke the App's key first, then
   list the App's pull requests and compare them with the off-machine record (drills 3 and 4); close what does not match.
4. **Restore from backup** if the database is in doubt (section 7).
5. **Tell the people concerned** as the privacy notice promises (point 10 of the notice).
6. Resume intake only when you can say what happened. Write it up.

## 10. The bot account is taken over

Reset its credentials. Remove the App's installation and install it again. List the fork's commits and the App's pull requests and compare them with
the off-machine record; close every pull request that has no matching approval, delete the branches of those. Then follow section 9, steps 3 to 6.

## 11. What the host must keep true

Free disk, memory and uptime alerts exist and have been **tested** (fill a scratch volume past the threshold and see the alert; stop the app and see the
uptime alert). SSH listens on the tailnet only; the admin interface is on the tailnet only and the access rules allow only the operators' devices.
The proxy adds `Strict-Transport-Security` and `python3 -m hub_service.ops check` reads it from the deployed address.
