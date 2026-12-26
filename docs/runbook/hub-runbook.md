# Hub runbook

For the person who runs the hub service. English only; the privacy notice and the ADR have their own translations. **No page here holds a secret,
a real name or an address of the live hub**: write those in the host's own notes. The words in angle brackets are for you to fill in.

The files that go with it: `deploy/hub/` (unit files, proxy, firewalls), `deploy/restore/` (the restore trial, for another machine),
`docs/runbook/launch-checklist.md` (what must be true before the hub is public), `docs/runbook/drills.md` (the drills and where their results are
written), `docs/plans/hub-vm-tunnel.md` (the host).

## 1. The parts and their order

| Part | Program | Own user | Listens on |
|---|---|---|---|
| appender | `python3 -m hub_service.appender` | `hub-appender` | a Unix socket (0660, the group of the web, worker and admin users) |
| web | `gunicorn ... hub_service.wsgi:application` | `hub-web` | `/run/hub-web.sock`, made by `hub-web.socket` (0660, group `hub-proxy`: the proxy's user and nobody else) |
| admin | `python3 -m hub_service.admin` | `hub-admin` | its own Unix socket (0660, group `hub-admin`): only root can open it besides its user, and `tailscale serve` (root) does; **no TCP port, and nginx has no admin server** |
| worker | `python3 -m hub_service.worker` | `hub-worker` | nothing |
| shipper | `python3 -m hub_service.ops ship` (a timer, every minute) | `hub-ship` | nothing; the only one that sends the record out. It reads the record file (group `hub-ship`, mode 0640) and writes only its own state file |

**Where the program lives**: `/opt/hub`, a copy of the repository that root owns pinned to a reviewed commit, never `git pull` (how to update and go back: `deploy/hub/README.md`; not tested on a host). The
commands of this runbook that say `python3 -m hub_service...` are run from there.

**Start order**: appender first, then web and admin, **the worker last**. Stop in the reverse order. After any loss of the database the worker
starts only after step 8 of section 7. The settings are read when a worker starts: a wrong setting fails the unit at once.

**Who can touch what, as it really is.** The database belongs to the group `hub-svc`; `/var/lib/hub` is mode 2770 (new files, the `-wal` and
`-shm` among them, get that group). **The web process, the worker, the admin program and the backup user can all read and write the database**
(the backup only needs to read; SQLite's read-only connection to a database in WAL mode still touches its `-shm` file). So a web process that is
broken into can write the database: the protection is the off-machine record (an approval must exist there) and section 3, not the file modes.
The worker's user is listed in `HUB_APPENDER_WRITERS` for `deletion` and `unblock`, the web process's user for `approval` and `deletion`, the admin
user for `block`, `unblock` and `find`; **root is in none of them**. The services run in systemd's sandbox (`ProtectSystem=strict`, no home, no
devices, no capabilities, a memory and task limit; the appender and admin program can open Unix sockets only) and may not use a local TCP port.

## 2. Every day, with no one looking

- **Backup** (`hub-backup.timer`, 03:10): `python3 -m hub_service.ops backup`: SQLite's own online copy, **encrypted** by the command in
  `HUB_BACKUP_ENCRYPT` (a public-key tool: the host holds the public half and can write backups but not read them), handed to a target that takes a
  new name and refuses an old one. The tool **refuses to run without an encryption command** (`not_encrypted`); a plain copy needs `--no-encrypt`
  and is never used by the unit. The credential on the far side can **add** files and nothing else, so a host that is taken over cannot destroy the
  copies. The row counts go beside each backup (`*.counts.json`: table names and numbers only).
- **Heartbeat**: the tool sends one ping (`HUB_HEARTBEAT`) only after both files were delivered; the far side (a dead-man's-switch service) alerts when
  a day passes **without** one.
- **Alerts** (`hub-alerts.timer`, every 5 minutes): free disk under 2 GiB, and `/api/health` not answering **as seen from the VM itself**. Both run
  `HUB_NOTIFY`; the unit fails when an alert fired or when the notify command could not send it (`systemctl --failed`). **This does not see the
  VM, the Tunnel or the public proxy being down.** For that an **outside probe** is needed: a monitor on another network that fetches the public
  `/api/health` every few minutes and tells the owner. It is part of the launch checklist (B6).
- **Monthly restore trial**: not on the hub's VM. It runs on the restore machine (`deploy/restore/`), which holds the read credential and the
  private half; see section 7, trial form.
- **Monthly scan from outside**: `python3 -m hub_service.ops ports <public IPv4 address>` and once more for the IPv6 address if there is one (each
  run scans one address). The Tunnel makes no open port, so the expected answer is that only the allowed ports are open, which means none.
- **Clock**: the VM asks one time server (`nftables-vm.conf`). A clock that drifts makes GitHub refuse the App's token and moves the time of the
  deletion safety valve; `timedatectl timesync-status` (or `chronyc tracking`) is read at every check of the checklist.
- **Scheduled `VACUUM`** (monthly, in a maintenance window, with the worker stopped): the database sets `secure_delete`, but free pages and old
  backups still hold deleted rows until they are rewritten or age out. After the `VACUUM`, backups older than the retention you chose are removed
  **on the far side by its owner** (this host cannot; with object lock they age out by themselves).

## 3. The owner's step before merging an App pull request

Every pull request the hub's App opens carries a content hash in its text. **Before you merge:**

1. Read the hash in the pull request's text.
2. Look it up in the admin interface: `GET /admin/approval?hash=<hash>` through the tailnet name. It answers from **the appender's own file** on this machine (the far side is not asked). When it matters, check the same hash against the far side too (`record-verify`, section 7).
3. Merge **only if** it returns a named maintainer (their numeric id) and the workflow slug and submission number match the pull request, and **no
   `revoke` of that hash comes after the approval**.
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
  start-up reminder of SPEC 16.1 ("every visitor counts as the proxy") **must not appear** in the production log. `ops check` needs the name
  (`--proxy-header "$HUB_PROXY_HEADER"` or the setting in its environment): it fails without one, and it fails when the very first start it sends is
  already refused (then ten minutes must pass).
- The admin program is reached only through its own Unix socket by `tailscale serve`, which sets `Tailscale-User-Login` (`HUB_ADMIN_HEADER`) to the
  caller and removes any copy the caller sent; `HUB_ADMIN_HOST` is the tailnet name that arrives in `Host`. The public proxy removes the header
  with either spelling. **There is no local TCP port for the admin program**: nothing on the VM can reach it with a header it made up. The Tunnel
  is managed from its local file only, never from the Cloudflare dashboard.
- The proxy's user is in the group `hub-proxy` and in no service group. `/run/hub-web.sock` is 0660 `hub-web:hub-proxy`.
- SQLite 3.27 or newer with FTS5 (`python3 -c "import sqlite3; print(sqlite3.sqlite_version)"`; the service refuses to start without it).
- The record file belongs to the appender's user and has the system's append-only flag (`chattr +a`, or `chflags sappnd`).
- **One App for one environment**: test, staging and production each have their own App registration, key file and bot fork; a key is never copied
  between them, and the test App is deleted (or kept with no installation) when the by-hand test of `docs/plans/hub-github-manual-test.md` is done.
  **The App's key file has no pass phrase** (the worker reads it with `openssl` and cannot answer a prompt): protect it by mode 0400 and its own user.

## 7. The record that leaves the machine

`hub-ship.timer` runs `python3 -m hub_service.ops ship` every minute as `hub-ship` (it can read the record file and write nothing there; the appender
has no network). Each run sends the whole lines that were not sent yet as one batch of two **new** objects to the add-only target (object storage with
object lock): `record-<first line>-<last line>.jsonl` and its `.meta.json` (the line numbers, the first and last `seq`, the sha256, **the hash of the
previous batch's last line** and the hash of this batch's last line). Set it up once: `chgrp hub-ship` and `chmod 0640` on the record file, `/var/lib/hub-appender`
mode 0711, **then** `chattr +a`; `/etc/hub/ship.env` as in `deploy/hub/env.example`. **The first run is by hand**, once, with `--first-run` (the unit never has it):
as `hub-ship`, with the settings of `ship.env` loaded (`set -a; . /etc/hub/ship.env; set +a`), `python3 -m hub_service.ops ship /var/lib/hub-appender/record.log --state /var/lib/hub-ship/state.json --put-cmd "$HUB_SHIP_PUT" --first-run`;
then `systemctl enable --now hub-ship.timer`. **A state file that is missing stops the shipper** and tells you at once (`state_missing`): do not recreate it as "nothing sent".
Make it again from the far side: `python3 -m hub_service.ops record-verify <folder> --resume-state <file>`, copy the file to `/var/lib/hub-ship/state.json`.

**What this does not give, said plainly.** The far side is about a minute behind. **If the host is taken over, the far side lacks everything from the moment of the
takeover on, not only the last minute**: whoever holds the host can stop the shipper, change its state file or send the heartbeat by hand. The heartbeat and the
alert tell of **faults** (a target that is down, a full disk, a dead timer), not of a takeover. Before the takeover the far side is whole except for the last
minute or so. Nothing on the VM can show a takeover: the checks that can are made **from outside**, on the restore machine (below). The record proves a write, not the truth
(section 3 is still the owner's step).

**The put command and a delivery whose answer was lost.** The batch's name is fixed by its line numbers. If a batch was delivered but the state file did not
get written (a crash, a full disk), the next run sends the same bytes under the same name again, and an object store with object lock refuses to replace
it, which would stop the shipper for good. So the put command (`deploy/hub/ship-put.sh`) treats "the name is taken by an object with the same sha256" as
delivered and "taken by other bytes" as a failure. How, per target: **S3-compatible storage**: `HUB_PUT_TRY` is a put with `If-None-Match: *` (a `412` means it exists)
and `HUB_PUT_SHA_OF` reads the object's stored SHA-256 checksum (upload with `--checksum-algorithm SHA256`) with a head-object call; S3 gives that checksum as the
**base64 text of the 32 raw bytes**, and `ship-put.sh` turns it into hex itself (it also takes 64 hex digits, or `sha256sum`'s `<hash>  <file>`, and says so
plainly if what it gets is none of these: a wrong format would otherwise make every repeat fail and stop the shipper); **an ssh target**:
`HUB_PUT_TRY` is `ssh <target> 'set -C; cat > "$1"'`-style (refuses an existing file) and `HUB_PUT_SHA_OF` runs `sha256sum "$1" | cut -d' ' -f1` there. A different file under a batch's
name is never accepted: the shipper then fails, and after ten minutes of failing in a row the notify message goes out (the heartbeat stops too). The test of
the checklist (C4) repeats a delivery by hand.

**The chain has no key, so the far side is checked every day from outside.** Someone who holds only the shipper's credential can add a batch of lines that join
up with the real end (it passes `record-verify` and rebuilds a file that `appender.verify` accepts). The real shipper's next batch then has the same line numbers
and shows as a gap or an overlap. `deploy/restore/hub-record-check.timer` runs `record-verify` every day on the restore machine and sends the notify message on any
failure. **`HUB_RECORD_LOCAL_FETCH` should be set**: it reads a copy of the appender's own file over ssh (a key that can run one forced command, `cat` of that one file, for the user `hub-recordread`; the tailnet lets the restore machine reach that one port) and the far side is compared with it line by line, **nothing behind allowed**; a failing check is repeated once after four minutes (the shipper is about a minute behind) and the second look must agree exactly. **Without it only a gap or an overlap is found, and a batch someone forged after the real end shows only when the real shipper's next batch has the same line numbers** (a day later at the earliest, and only if new lines were written). A pass sends a ping, so a check that stops is a missing ping (`deploy/restore/fetch-local-record.sh` is the command for `HUB_RECORD_LOCAL_FETCH`: ssh as `hub-recordread` with the VM's host key pinned, the output saved as `record.log`); a setting that is missing in `restore.env` is reported, not ignored. (A key on every line, so that the credential alone
cannot make a line that passes, is another card.) **When the far side and the file disagree, neither is trusted by itself**: stop, keep both, and find out which one holds
what happened. After a rebuild from the far side, **check every approval and every deletion in the rebuilt record by hand against GitHub and the database** (the
`approvals` check of section 8 only proves what the record says); do the same for the time after the last line the far side holds.

**Checking the far side** (on the restore machine, with the read credential): fetch the batches into a folder and run
`python3 -m hub_service.ops record-verify <folder> --against <a copy of the record file>`. It checks that the first batch begins at line 1, that no batch is
missing or overlaps, that every batch's sha256, line count, last hash and link to the one before fit, and that the joined record is a whole chain from `seq` 1
with no number missing. It prints `last_seq=`, `last_hash=` and `lines=` (the number for checklist C4), and with `--against` it fails when the far side is not a
prefix of the file (cut, changed, or ahead of it) or is behind by more than `--max-behind` lines (default 0: wait a minute after the last write).

**If the VM is lost with its disk**, the record is rebuilt from the far side: fetch the batches, run `python3 -m hub_service.ops record-verify <folder> --out <new file>` (it
must print the last `seq` and exit 0), put the file where `HUB_APPENDER_FILE` points (mode 0600, the appender's user), then set group and mode of section 7's
first paragraph and `chattr +a`, and start the appender; its next line continues the numbers. **The rebuilt file ends where the far side ends: lines of the last minute
before the loss may be missing**, and the approvals and deletions of that minute must be looked for by hand (the database backup, the GitHub side, the people
concerned). A far side shorter than the last `seq` you know of is not an incident by itself, a record that is shorter than the far side is.

## 8. Restoring after a loss

**Order matters.** A copy older than a deletion would bring a deleted person back, a made-up copy would bring approvals back that never
happened, and a worker that starts too early would open a second pull request.

1. Stop everything. **Choose the backup from before the incident, by the creation time the object store gives it, never by its file name**: whoever
   holds the public half of the key and the add-only credential (the host has both) can put a self-made backup there under a newest-looking
   name. The row counts catch damage in transit only; **they do not catch a forgery** (step 6 does). Fetch it and its counts file with the
   **read credential kept elsewhere**.
2. `python3 -m hub_service.ops restore <backup> <new empty scratch dir> --decrypt-cmd "<your decrypt command>" --counts <its counts file>`. It decrypts,
   runs SQLite's integrity check, brings the tables up to date (`db.migrate`), **empties `sessions` and `oauth_attempts`** (nobody stays signed in
   from before the loss), and compares every table with the counts file. A difference is printed and the command ends with 1: stop and think. It
   refuses a folder that already holds a database (`scratch_in_use`), and removes what it wrote if the file is not a database.
3. **Move the old `hub.db`, `hub.db-wal` and `hub.db-shm` out of the way together** (keep them for the investigation): an old log next to a new
   database can be applied by SQLite. Then move the restored `hub.db` to `HUB_DB_PATH` (mode 0660, the shared group).
4. Re-apply deletions, blocks and unblocks from the **off-machine copy** of the record, with the key taken from its file and not typed:
   `( set -a; . /etc/hub/admin.env; set +a; python3 -m hub_service.reapply <db> <off-machine copy of the record> )`. Exit 3 is a warning that
   deletion lines matched nothing: read it. Then compare the copy's last `seq` and line hash with the appender's own.
5. Start the appender, then the web process and the admin program. **Do not start the worker.**
6. **Check every approval** (only after the `seq` comparison of step 4 is done: a record whose tail was cut off still has a whole chain, and then this
   check proves little): `python3 -m hub_service.ops approvals <db> <off-machine copy of the record>`. Every submission that is `approved` or
   `pr_open` must have an approval of the same content hash in the record, and no later `revoke`. It prints the ids that have none and ends
   with 1: those rows came from a backup that is not the service's own history, or their text no longer hashes to what was approved (the check works the
   hash out again from the stored text), or the record does not cover their time: do not start the worker.
7. Read the off-machine record and list the bot's open pull requests on GitHub. Then start the worker: it finds each pull request
   again by its branch name and never opens a second, and it closes any open pull request of the bot that no `pr_open` row has (and deletes its branch).
8. Afterwards compare the bot's open pull requests with the `pr_open` rows by hand, once.
9. Run `python3 -m hub_service.ops check <public url> --proxy-header "$HUB_PROXY_HEADER" ...` (section 6 items) and write the time and the backup's name
   in the host's notes.

**Trial form (monthly)**: steps 1, 2 and 6, on the restore machine, by `deploy/restore/hub-restore-check.service` (a passed trial sends `HUB_RESTORE_HEARTBEAT`; the service expects one a month). It restores the newest backup into
a runtime folder that is removed when the run ends, compares the counts, checks the approvals against the record, and sends the notify message
on **any** failure, a failed fetch included. It does not start the web process; starting it on a scratch copy and asking `/api/health` is done by
hand once a quarter (drill DR1 does it).

## 9. Keys and secrets: rotation

`python3 -m hub_service.ops rotation` prints the list and the steps; the table here is the same one. After each: the service starts, a sign-in
works, a backup runs, a pull request opens (drill DR2).

| Secret | Where it lives | Rotate by |
|---|---|---|
| OAuth client secret | `web.env` | make a new one in the OAuth App, change the file, restart web; old one revoked |
| App private key | the key file (worker), no pass phrase | make a new key in the App, replace the file, restart the worker, **delete the old key on GitHub** |
| `HUB_ADDRESS_KEY` | `web.env`, `worker.env` | change both, restart; the day's address hashes and the limit counters reset **and every open page's CSRF token stops working: people reload the page** |
| Backup encryption key pair | the private half is **not on this host** | make a new pair, change `HUB_BACKUP_ENCRYPT`; keep the old private half for the old backups |
| Backup write credential, record write credential | the add-only credentials | make new ones, change the settings, revoke the old; try that they still cannot delete or overwrite |
| Heartbeat and notify tokens | `backup.env` | make new ones, send a test ping and a test message |
| Tailnet node key and auth keys | the VM's tailscale | expire and log in again with the VM's tag; check the access rules |
| Operator SSH keys | the operator's `authorized_keys` | add the new public key, test a login, remove the old one |
| Appender / admin / operator identities | `appender.env`, `admin.env` | edit the lists, restart |
| Tunnel credentials | `/etc/cloudflared/` | make a new Tunnel token, replace, restart `cloudflared` |
| Bot account password and token | the bot's owner | reset, then see section 11 |

**`HUB_ID_HASH_KEY` is not rotated** (ADR 0002 section 8): changing it would make every block and deletion entry meaningless. The rotation list
**does not contain it**, and a test checks that. If it leaks, the hashes can be matched to GitHub numbers: that is a privacy
incident (section 10), not a rotation.

## 10. Incident steps

1. **Pause intake** (`POST /admin/pause`).
2. **Preserve logs**: copy the service log and the proxy's error log aside before anything restarts; do not delete. The proxy logs only `crit`
   errors, but an upstream error line can still hold a sign-in callback's code and state: keep the copy **no longer than seven days** unless an
   investigation needs it, and then in the same restricted place as the secrets.
3. **Rotate the secrets involved** (section 9). For a stolen App key or a suspected break-in of the web process: revoke the App's key first, then
   list the App's pull requests and compare them with the off-machine record (drills DR3 and DR4); close what does not match.
4. **Restore from backup** if the database is in doubt (section 8).
5. **Tell the people concerned** as the privacy notice promises (point 10 of the notice).
6. Resume intake only when you can say what happened. Write it up.

## 11. The bot account is taken over

Reset its credentials. Remove the App's installation and install it again. List the fork's commits and the App's pull requests and compare them with
the off-machine record; close every pull request that has no matching approval, delete the branches of those. Then follow section 10, steps 3 to 6.

## 12. What the host must keep true

Free disk, memory and uptime alerts exist and have been **tested** (fill a scratch volume past the threshold and see the alert; stop the app and see the
uptime alert; stop the whole VM and see the outside probe's alert). SSH listens on the tailnet only (and starts after the tailnet address exists, also
after a reboot); the admin interface is on the tailnet only and the access rules allow only the owner's devices to reach the VM, only on port 22 and the
admin name. The VM starts no connection to a tailnet node, a private range or the host (checked from inside with `hub_service.ops.unreachable`: only a
dropped packet counts as cut off). The proxy adds `Strict-Transport-Security` and `python3 -m hub_service.ops check` reads it from the deployed address.
The host's own firewall changes are made with `deploy/hub/host-guard.sh` (`apply`, then `confirm`; unconfirmed it undoes itself). **While the VM runs, never restart `hub-host-guard.service`** (the table is gone in between and libvirtd restarts too): reload the rules with `nft -f /etc/hub-host/nftables-host.nft`. Changes are made between two release batches (`docs/plans/hub-vm-tunnel.md` section 3).
