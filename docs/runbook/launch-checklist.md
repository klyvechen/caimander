# Hub launch checklist

**Until every line is ticked, the service binds to no public address and the Tunnel serves nothing** (plan rule 7). Each line says how it is checked;
the person who checks writes the date, their role (not a name) and what they saw in the last column of their own copy of this page. The checklist
in the repository stays empty. **Nothing here is ticked yet.**

Order: A to E can be done as the host is built; F (the drills) and G (the real-account test) come last; the owner signs H.

## A. The host (ADR 0002 section 13, item 1: the seven conditions)

| # | Condition | Check |
|---|---|---|
| A1 | **Its own VM, not a container.** | From inside the VM: no Docker socket (`ls -l /var/run/docker.sock` fails), none of the other services' files, and none of their addresses answers. |
| A2 | **Its own Cloudflare Tunnel and domain, no inbound port.** | `python3 -m hub_service.ops ports <the host's public address>` finds nothing open from outside; the router has no forwarding to the VM. |
| A3 | **The system users** (web, worker, appender, plus admin, backup and ship) and **the one login user `hub-recordread`**. | `id hub-web hub-worker hub-appender hub-admin hub-backup hub-ship hub-recordread`: each exists, none has a password, **none has a login shell except `hub-recordread`, whose shell is `/bin/sh` on purpose** (ssh runs its forced command through the shell; `nologin` would make the check fail), and `passwd -S hub-recordread` says the password is locked; none is in another's group except the shared ones of `deploy/hub/*.service` (**the exception: `hub-recordread` is in `hub-ship`, to read the record file, and in no other group**); its home directory and `.ssh/authorized_keys` belong to root and the user cannot write them. |
| A4 | **The off-machine record goes to another place, and a separate backup is made** (the host's own backup does not count). The place is cloud object storage with a key that can only add and **object lock** on (or the fallback of `docs/plans/hub-vm-tunnel.md` section 6). | Make a record line (a test block and unblock on the test hub); read it from the other place with the owner's read key. Make a backup; list it on the far side. **Try to delete and to overwrite an object with the hub's own key: both refused.** The read key is not on the VM (`grep` the VM for it finds nothing). |
| A5 | **The VM is cut off from the home network and from the tailnet** (NAT, firewall: out only to Cloudflare, GitHub, the record target and one resolver; the tailnet's rules leave the VM's tag out of every source, so it starts no connection there). | From inside the VM, `hub_service.ops.unreachable([(<a private address>, 22), (<the host's address>, 22), (<a neighbour service>, <its port>), (<a tailnet host>, 22)])`: the answer must be `(True, [])`. **Record the result here.** DNS: a lookup through the home resolver, and a lookup of a neighbour's name, fail from inside the VM. From the owner's device, SSH to the VM works. **Who may reach the VM is not limited by the tailnet's rules in this version** (only its tag is no source): from another tailnet node, measured, only port 22 answers (the VM's own firewall) and no login succeeds (`AllowUsers`). Tightening the rules to the owner's devices on 22 and 443 is a later choice. |
| A6 | **CPU, memory and disk limits on the VM** (for example 2 cores, 2 GB). | A flood test against the hub from outside (more than 20 sign-in starts a minute, large bodies at the limit) leaves the host's other services answering and the host's load under the agreed bound; the VM's disk cannot grow past its fixed size. |
| A7 | **The reboot and maintenance windows are agreed with whoever runs the host** *before* the VM was built (daytime with the owner on site, over two days; **the times are in the one table at the top of `docs/runbook/vm-build-steps.zh-TW.md`**). | The agreement is written in the host's notes (date, who). |
| A8 | The host can run KVM, and the firewall rules of the VM do not disturb the host's containers (`docs/plans/hub-vm-tunnel.md` section 3). | `kvm-ok` says yes before step 1; `deploy/hub/host-guard.sh apply` saved the dated copies of the rules and scheduled its own undo, `confirm` cancelled it (once, on a quiet moment, it was left to fire and the table was gone), `host-guard.sh undo` (it deletes only the guard's own table) was tried once, **every rule of `nftables-host.nft` names the VM's bridge** (the test of the repository checks the file; read `nft list table inet hub_vm_guard` on the host), the change was made between two release batches with the product manager's and the CI/CD role's agreement, and the existing services' own health checks pass before, after the rules are loaded and after the undo. The VM cannot reach the host's own address on any port and cannot ask libvirt's resolver (`dns enable='no'`). |

## B. Network and proxy

| # | Item | Check |
|---|---|---|
| B1 | Only 443 is reachable. | `python3 -m hub_service.ops ports <address>` from a machine outside (the monthly scan uses the same). |
| B2 | `Strict-Transport-Security` is on every answer. | `python3 -m hub_service.ops check <https address>`: `PASS hsts`. |
| B3 | **The proxy overwrites the client address header; the service believes only that.** `HUB_PROXY_HEADER` is set. | The same command **with `--proxy-header` set to that very name** (it fails without one): `PASS forged proxy header ignored` (it sends 25 starts, each with another forged value; a 429 must come back, and the first start must not already be refused). **The start-up reminder of SPEC 16.1 does not appear** in the production log. |
| B4 | The admin interface is reachable only through the tailnet, and a forged identity or a wrong `Host` at the public address reaches nothing. | `python3 -m hub_service.ops check <https address> --proxy-header <name> --admin-host <name>` **run on the VM** (`--admin-header` is `Tailscale-User-Login` by default): `PASS admin unreachable` (the web process's `404 not_found` for a forged identity at the public address and for the admin name in `Host` at `127.0.0.1:8080`; a 401 or 403 is a FAIL). From a device **not** in the tailnet rules, the admin name does not answer. **There is no local TCP port for the admin program**: `ss -tlnp` shows only the proxy's `127.0.0.1:8080` (and the Tunnel's own), and nginx has no admin server. The admin socket is 0660 `hub-admin:hub-admin` in a 0750 directory, the group holds nobody else (`ls -l`, `getent group hub-admin`); `/run/hub-web.sock` is 0660 `hub-web:hub-proxy` and the group holds only the proxy's user. |
| B5 | SSH listens on the tailnet address only, keys only. | `ss -tlnp` shows no `:22` on another address; `sshd -T | grep -i passwordauthentication` says `no`. |
| B6 | The alerts exist and **were tested**, including one that does not run on the VM. | Fill a scratch volume past the threshold: the `HUB_NOTIFY` message arrives. Stop the web process: the uptime message arrives within 10 minutes. **Stop the whole VM (or the Tunnel): the outside probe (a monitor on another network that fetches the public `/api/health`) tells the owner**; the VM's own alert cannot. |
| B7 | The clock is right, and the VM's own needs get through its firewall. | `timedatectl timesync-status` (or `chronyc tracking`) shows a synchronised clock; `tailscale status` is up; `apt update` (or the system's update command) reaches the mirror; the notify and heartbeat messages arrive; the object storage answers; DHCP renews (or the address is fixed). |

## C. The service

| # | Item | Check |
|---|---|---|
| C1 | SQLite 3.27+ with FTS5 on the host. | `PASS sqlite` in the same check, and the web process starts. |
| C2 | The database file is mode 0660, `/var/lib/hub` is 2770, the group is shared only by web, worker, admin and backup (the runbook says what that means). | `ls -ld /var/lib/hub`; `ls -l`; `getent group hub-svc`; after a restart of the web process, the new `-wal` and `-shm` files have the group `hub-svc`. |
| C3 | The appender's record file is its own user's, group `hub-ship`, mode 0640 (set once, **before** `chattr +a`; `/var/lib/hub-appender` is 0711), and **append-only**; the appender has no network (`RestrictAddressFamilies=AF_UNIX`) and the shipper's user can read the file and write nothing under it; the socket is 0660 for a group of the three users; `HUB_APPENDER_WRITERS` lists the right numbers per kind and no root. | `ls -l`; `python3 -c "from hub_service import ops; print(ops.append_only('<file>'))"` is True; read the setting. |
| C4 | **The record leaves the machine in batches about a minute behind, and the far side is checked against the file.** (`hub-ship.timer`; runbook section 7.) The last minute may be missing if the host is taken over; that is said in SPEC 16.13. | Add a line; after two minutes `python3 -m hub_service.ops record-verify <fetched folder> --against <record file>` on the restore machine prints `last_seq=` and `behind=0` (compare the number with the appender's last line). Repeat the delivery by hand: the same batch is accepted (`ship-put.sh`), another file under a batch's name is refused. Remove one batch from a **copy** of the folder, change one line of another, truncate a copy of the record: each is a failure. Make the target unreachable: after ten minutes the notify message arrives, and the ping stops. |
| C5 | The production server is not the demo one. | `ps` shows `gunicorn` with workers and a timeout, behind the proxy that buffers whole requests (`proxy_request_buffering on`). |
| C6 | Migrations: the database is at version **13**. | `sqlite3 <db> "select max(version) from schema_migrations"` says 13 (one more for each later migration). |
| C7 | One App for one environment; the key file is mode 0400, the worker's, **and has no pass phrase**; the test App has no installation. | Read the App's settings page; `ls -l`; `openssl pkey -in <key file> -noout </dev/null` reads it without asking for a pass phrase. |
| C8 | Every secret is in a file readable only by the process that needs it, **none in the repository**. | `scripts/precheck.sh` passes on the repository; `ls -l /etc/hub`. |

## D. Backup, restore, record

| # | Item | Check |
|---|---|---|
| D1 | The daily backup runs, is encrypted, and **its credential cannot delete or overwrite**. | Run `hub-backup.service`; run it again with the same name (`now` the same): `backup_exists`. With the backup's own credential on the far side, try to delete and overwrite one object: both refused. |
| D2 | The heartbeat arrives only after a delivered backup. | Make the target unwritable, run the unit: no ping, and the far side's alert fires within a day. |
| D3 | **A restore works**: drill DR1 of `drills.md`. | Written up there. |
| D4 | After a restore **every session is gone**. | `python3 -m hub_service.ops restore` prints counts with `sessions` and `oauth_attempts` at 0 (the test of the repository checks the same). |
| D5 | The deletion and block lists are re-applied from the off-machine copy after a restore. | Drill 1 includes `python3 -m hub_service.reapply`. |

## E. The static site and the repository

| # | Item | Check |
|---|---|---|
| E1 | **The static site builds and is complete with the app off and without fetching any link.** | `python3 -m unittest tests.test_hub_ops` (the build runs with the network refused and no built page links into the app); `python3 -m unittest tests.test_site_links` walks every internal link of the site and fails on a missing target. |
| E2 | `CODEOWNERS` and branch protection hold: the maintainers' file and the workflows folder need the owner's review; the App cannot merge. | Read the ruleset; try to push a branch change as the App to a protected path: refused. |
| E3 | Privacy notice: the operator's details (point 1), the named hosting and backup providers with their countries (5) and the breach route (10) are filled in; **a qualified reader has read it for the law that applies** (ADR section 13, items 7 and 8); the page no longer says it is a draft. | The notice at `/privacy` after the change; the reader's note in the host's notes. |
| E4 | A security contact exists and is on the notice and in `SECURITY.md`. | Send it a test message; a person answers. With the report button in place of a mailbox (section I): open the repository's **Security** tab signed out or with another account and see **Report a vulnerability**. |

| E5 | **The two names are apart.** | `curl -sI https://caimander.com/` shows no `Set-Cookie`; a request to the VM's proxy with an unknown `Host` gets 404. |
| E6 | **Only an approved commit is published.** | Push a commit and approve nothing: `journalctl -u hub-site` says `waiting`, the pages stay, the message arrives once; nothing of the commit was run. Approve it from the phone: `updated`. `sudo -u hub-site cat /var/lib/hub/hub.db /etc/hub/web.env` is refused, and `hub-site` cannot write `/var/lib/hub-approve`. |
| E7 | **What happens to the home page with the VM off, measured.** | Open the home page, stop the VM, open it again at once and after an hour, from two places. Write down what was seen; the plan (section 10) promises nothing. |
| E8 | The cache rules match `caimander.com` only. | The answer of `app.caimander.com` has `cf-cache-status: BYPASS` or `DYNAMIC`. |
| E9 | AI crawlers reach the site. | Fetch `/` and `/llms.txt` with the User-Agent of common AI crawlers: 200. `/robots.txt` is byte for byte what the build writes. **A User-Agent test is not the real crawler**: look at the dashboard's records as well. |
| E10 | A page that was missing is not cached as missing for hours. | Ask for a path that does not exist yet twice, note `cf-cache-status` and how long the 404 stays after the page appears. |
| E11 | The updater's limits hold on the VM. | `/opt/hub` and `/usr/local/bin/hub-site` cannot be written by `hub-site`; `hub-site update` typed by hand is refused; a `current` link pointed at `/etc` by `hub-site` is refused by nginx; **not tested until done on an isolated machine or the VM**. |
| E12 | `main` cannot be rewritten. | A ruleset of `main` blocks force pushes and deletion (`docs/runbook/github-settings.zh-TW.md`); a force push is refused. |
| E13 | **The approval cannot be got round by what runs on the Mac, and only by the listed means.** | (a) An unapproved commit whose builder is hostile does not go live. (b) Approve A, push B before the updater runs: A goes live or the old pages stay, never B. (c) From the phone: `ssh hub-approve@<VM> 'id'` shows the screen, not `id`; `sftp` and `-L` are refused. (d) The Mac holds no copy of the phone's key and no sudo password of the VM; the steps for a lost phone were walked through. The limits are those of the plan section 10 (root on the host and the Cloudflare account are not stopped). |
| E14 | **Read in full before it is installed** on the VM or the restore machine: the hub units changed to start from `/opt/hub`, `deploy/hub/hub-site` (with `hub-approve`, `00-hub.conf` and the site's units) and the two services of `deploy/restore`. | The reviewer's (fable's) answer names the commit that is installed; nothing later is installed without the same. |
| E15 | **Tailscale in the VM is updated in a safe, tried way** (must be settled before the launch). Decided: the package is downloaded on a Linux machine that has the official source and sent in from the user's device (`docs/runbook/vm-build-steps.md` section 6); the VM's firewall is not touched. | It was done once for real: the console login checked first, the new version shown by `tailscale version`, SSH works again; the monthly routine compares the version. |
| E16 | **Every page that writes is sent once from a real browser** (before the app opens). The browser sets `Origin` and `Referrer-Policy` applies; a test's request does neither. | Send every page that has a form or a `fetch` write once in a real browser; on the VM do one real GitHub sign-in there and back (in the test so far the session cookie was added by hand). | |

## F. Drills (each written up in `drills.md`, with its date and result; named DR1 to DR7 so that they are not mixed up with the rows of this page or with the manual test's F1 to F5)

DR1 restore from backup (on the restore machine, with the approvals check) · DR2 rotate each secret, and the rotation list does **not** hold `HUB_ID_HASH_KEY` · DR3 revoke the App's key, replace it, list the
App's pull requests against the off-machine record · DR4 the bot account taken over · DR5 an intake pause (and resume) · DR6 an outage with the app off
(the static site still serves, the alerts fire, the outside probe fires) · DR7 the load test within the limits of SPEC 16.12.

## G. The test with a real account (**must pass; not run yet**)

`docs/plans/hub-github-manual-test.md` (and its zh-TW twin): a person with a real GitHub account signs in (the **real** sign-in, not the local fake),
accepts the notice, submits a workflow, a maintainer approves it, the App opens the pull request, it is merged, the workflow appears in search; then the
same person deletes the account and the lists of SPEC 16.19 are what the page said. **This has not been run.** Until it has, and its result is written
in the host's notes with the date, the hub does not open. The test App and its fork are made for it and removed or left without an installation after.

## To check on the host (what a program in the repository could not check)

The repository's tests read these files and check their shape; none of them was loaded by systemd, nginx, nftables, sshd (only its parser, where one
is installed), gunicorn, the tailnet or libvirt on Linux. **Each line is to be checked on the host and the result written in the host's notes.**

- `systemd-analyze verify /etc/systemd/system/hub-*.service /etc/systemd/system/hub-web.socket` says nothing; `systemd-analyze security hub-web.service` (and the others) is read.
- `${NAME}` in `ExecStart` reaches the tool as one argument (run the backup once; run `systemctl show hub-backup -p ExecStart`).
- gunicorn takes the socket from systemd as `fd://3` (the web process answers on `/run/hub-web.sock` after `systemctl start hub-web.socket`), and a wrong setting stops the unit.
- `nginx -t` passes; `error_log ... crit` and `access_log off` are what the running server does; a request to a stopped upstream leaves no request line in the log.
- `nft -c -f nftables-vm.conf` (in the VM) and `nft -c -f nftables-host.nft` (on the host) pass; the VM file reloads without clearing tailscaled's own rules.
- `tailscale serve` accepts a Unix socket as its target and sets `Tailscale-User-Login` to the caller (and removes a copy the caller sent). If this version cannot, the fallback is nginx on a Unix socket in a 0750 directory owned by root, with `tailscale serve` as its only client; do not go back to a local TCP port.
- libvirt: `virsh net-dumpxml hub` shows `<dns enable='no'/>`; the VM cannot resolve through the host; `virsh autostart` is set; `kvm-ok` passes.
- `sshd -T` shows the settings of `00-hub.conf` (and no later file changed one); after a reboot of the VM the SSH port answers on the tailnet address.
- **The restore machine's two services with their limits, and their messages** (not tested on a machine): `systemd-analyze verify`; start each once by hand (`systemctl start hub-record-check.service`, `hub-restore-check.service`): the ssh fetch, the decryption, the checks, the heartbeat and the notify command work; `journalctl` shows no refused system call. Then **make each fail twice and see the message arrive**, changing files of that machine only, never the repository: (a) set the fetch command in `/etc/hub-restore/restore.env` to `/bin/false` (the script's own message); put it back; (b) add a drop-in with `ExecStartPre=/bin/false` (`systemctl edit`), start the service: the message of `hub-restore-notify@` arrives; remove the drop-in, `systemctl daemon-reload`, see with `systemctl cat` that it is gone. Then one more successful run of each, and both heartbeats (the daily record check's and the monthly trial's, `HUB_RESTORE_HEARTBEAT`: a monthly check at the service) are seen to arrive. **What still sends no message:** a broken `restore.env` or notify command (the message needs both) and a `hub-restore-notify@.service` that was not installed; drills (a) and (b) find these, a missing heartbeat shows a check that no longer runs.
- `chattr +a` on the record file works on this file system; the appender still appends to it.
- `age` (or the chosen tool) encrypts on the VM with the public half only, and the restore machine decrypts it.
- **The guard survives a reboot of the host.** After a reboot of the host, `host-guard.sh status` shows the table `hub_vm_guard` **before the VM is up** (`systemctl status hub-host-guard.service` ran before `libvirtd`; compare the times). The host does **not** have `nftables.service` enabled, and `/etc/nftables.conf` was not touched (it usually starts with `flush ruleset`, which would clear Docker's rules). `hub-host-guard.service` and `libvirtd` start in that order (`systemd-analyze critical-chain libvirtd.service`).
- **Docker and the VM together.** With Docker running, the VM reaches the outside. If it cannot, the only change allowed is one accept rule in `DOCKER-USER` limited to the VM's bridge; Docker's default policy and its chains are not changed.
- **A container rebuild is a release.** After the guard is loaded, rebuild a container the way a release does and check that the existing services stay healthy.
- **`IPAddressDeny=localhost` does not break name lookups.** `/etc/resolv.conf` of the VM is the plain file of `resolv.conf.example` (no stub on 127.0.0.53). For every unit that has `IPAddressDeny`: log in once for real (web), let the worker sync the roles once, run the backup once; each resolves its names.
- **The VM firewall does not lock the owner out.** After `nftables-vm.conf` is loaded the owner's device still opens the admin's tailnet name (the input chain lets in only port 22 on `tailscale0`; whether the 443 of `tailscale serve` needs its own accept is to be found out here).
- **A made-up identity is refused.** From a device on the tailnet that is **not** an operator, call the admin name with `Tailscale-User-Login` set to an operator's account: it must be refused (`tailscale serve` must overwrite the header). `tailscale funnel status` says it is off.
- **`ProtectHome=true` and the credentials.** The commands of `HUB_BACKUP_PUT` (upload) and `HUB_RESTORE_FETCH` (fetch) find their own credential files (they must not live under a home directory).
- **Groups.** `id <the proxy's user>` shows `hub-proxy` as the only service group. After `systemctl restart hub-web.service`, `/run/hub-web.sock` is still there with the same mode and group (it belongs to `hub-web.socket`).
- **The shipper on Linux.** `systemd-analyze verify hub-ship.service hub-ship.timer`; `sudo -u hub-ship cat /var/lib/hub-appender/record.log` reads and `sudo -u hub-ship sh -c 'echo x >> /var/lib/hub-appender/record.log'` is refused; `chattr +a` was set after `chgrp hub-ship` and `chmod 0640`; the appender still appends and the shipper still reads; the appender cannot open a network connection.
- **The put command against the real target.** With object lock on: a new batch is written; the same bytes again are accepted (`If-None-Match: *` gives the refusal that `HUB_PUT_SHA_OF` then settles by the stored SHA-256 checksum; check that the checksum is really stored for objects the shipper uploads); other bytes under the same name are refused; the shipper's credential cannot delete or replace an object. For an ssh target: `set -C` refuses an existing file and `sha256sum` agrees with `HUB_PUT_SHA256`.
- **The shipper resolves names and keeps its pace.** `hub-ship.service` has `IPAddressDeny=localhost` too: with the VM's `resolv.conf.example` it resolves the target's name (run it once and read the log). Make the put fail (block the target): the unit is started again **every minute** (`OnCalendar=minutely`, which does not depend on the last run having succeeded), the notify message arrives after ten minutes and not before, and it stops after the target is back. Delete the state file: the next run **stops at once** with a notify message (`state_missing`) and sends nothing; `record-verify --resume-state` makes a state that works.
- **The daily record check on the restore machine** (`deploy/restore/hub-record-check.timer`) runs, passes, and fails (with a notify message) when a batch is removed from a copy, when a forged batch is added after the real end, and when one middle line of the local copy is changed; `HUB_RECORD_LOCAL_FETCH` **is set** (the ssh key can run only the forced `cat` of the record file: try another command with it and see it refused; the tailnet lets the restore machine reach only that port); a far side that is a minute behind passes after the repeat; with a variable missing from `restore.env` the check sends the notify message and does not just stop; a pass sends the ping. **The first run needs a batch on the far side**: with none yet the check says `no_batches` and tells the owner, so make one line first (a test deletion or block on the test hub, wait two minutes for the shipper) before the timer is enabled.
- **The checksum of the far side.** `HUB_PUT_SHA_OF` for the real target prints something `ship-put.sh` accepts (64 hex, `<hash>  <file>`, or the base64 of a sha256): repeat one delivery by hand and see it accepted.
- **Tailscale SSH is off on the VM** (`tailscale status` and the admin console: the VM does not advertise SSH). With it on, tailscaled takes port 22 and the forced command does not apply.
- **`hub-recordread` can do one thing.** From the restore machine with its key: `ssh ... <any other command>` prints the record file anyway (the forced command wins), never what was asked; `sftp` and `scp` are refused; `-L`, `-R` and `-D` do not open anything, **and `-L` to a Unix socket (`-L /tmp/x:/run/hub-appender/appender.sock`) neither**; no pseudo-terminal. From any other address the user is refused (`AllowUsers hub-operator@... hub-recordread@...`). `sshd -T -C user=hub-recordread,host=<name>,addr=<the restore machine's address>` shows `forcecommand /bin/cat /var/lib/hub-appender/record.log`, `disableforwarding yes`, `allowstreamlocalforwarding no`, `permituserrc no`, `permittty no`; the same with `user=hub-operator,addr=<the owner's device address>` shows **no** forcecommand and `allowtcpforwarding no`, `allowagentforwarding no`.
- **The restore machine pins the VM's host key.** Its `known_hosts` for this user holds the VM's host key (taken from the VM itself, over a channel you trust) and the fetch uses `StrictHostKeyChecking yes`; with a wrong key in the file the fetch fails and the check tells the owner.
- **After a reboot of the VM** `nft list table inet hub` shows the table, `tailscale status` is up and the clock is synchronised.

## H. Signing

The owner reads this page with every line ticked and the drills written up, and writes the date the hub opened. Only then does the Tunnel serve
`app.caimander.com` and `HUB_HOST`'s public side exist. **The answers to the open questions of ADR 0002 section 13 are the owner's and are not
written in this repository by the developer**; the lines above that depend on them (E3 and the host names) wait for those answers.

## I. Opening the static site alone (before the app)

`https://caimander.com` may open before the app. `cloudflared.yml` then lists **`caimander.com` only, never the app's name**.

- **Required:** A1, A2, A3 (only the users the static site uses: `hub-site`, `hub-notify`), A5, A6, A7, A8, B1, B2, B5, B6, B7, E1, E2, E4, E5, E6, E7, E9, E10, E11, E12, E13, E14; under "To check on the
  host" the lines about systemd, nginx, nftables and reboots; H, signed by the owner.
- **B2 for this stage** is read with `curl -sI https://caimander.com/` (`Strict-Transport-Security` there): `ops check` asks for the app's pages.
- **E4 for this stage:** GitHub's private vulnerability reporting turned on, plus `SECURITY.md`; a mailbox is not needed yet.
- **Not required yet:** A4, B3, B4, C, D, E3, E8, G.
- **Drills:** only the static-site part of DR6.
- **The date of the opening** (2026-12-28) is `published` and `updated` of `articles/decision-placement/article.json` and its date on both home pages.

## J. Cloudflare Pages first (the static site only, before the VM)

Section I stays for the VM. This section is the other way to open `https://caimander.com`: Cloudflare Pages takes the files from the branch
`site-live` of this repository (Git integration: production branch `site-live`, preview branches left on (the owner's decision of 2026-12-29: a pushed branch can get a public preview address; to be narrowed to `preview/*` once submission previews exist), no build command, the root as output). The branch
has a history of its own and holds only built static files; **a push to `main` publishes nothing**. `scripts/site-release.py` makes each commit on it
from one SHA of `main`. No API token exists. The app is not part of this. The owner's phone steps: `pages-connect.zh-TW.md`.

- **The limit of this:** an agent with write access to the repository can push `site-live`. "Publish only a SHA that fable and the CEO accepted" is an
  agreement of how we work; **nothing technical stops another push.**
- **A Pages project made with the Git integration cannot be changed to direct upload later** (Cloudflare's documentation). Cloudflare now points new
  Git-connected projects to Workers Builds; this section is written for Pages.
- **The `_headers` file and everything said here about Pages come from Cloudflare's documentation and have not been tried.**

**P. Before the first publication** (connecting the project makes it public)

| # | Item | Check |
|---|---|---|
| P1 | The gate passed, the commit is on `main`, E1 holds, fable and the CEO said OK to that SHA. | `python3 scripts/site-release.py <full SHA>` (shows the files, pushes nothing). |
| P2 | Every link of the site into its own repository answers 200, Discussions included (step 7 of `github-settings.zh-TW.md`: done). | Open them. |
| P3 | Private vulnerability reporting is on (step 10 of `github-settings.zh-TW.md`: done). | The Security tab offers it. |
| P4 | The owner has seen what goes up (both languages, desktop and phone) and the list of what becomes public. | Top of `pages-connect.zh-TW.md`. |
| P5 | The articles carry the day of the first publication. If the day it becomes public differs, change the dates and publish again. | A new commit on `main`, then P1 again. |
| P6 | Two-step sign-in on the Cloudflare account; the domain renews by itself. | Read the account's settings. |
| P7 | Publish: `python3 scripts/site-release.py <full SHA> --push`. | It prints the new commit of `site-live`. |

**Q. On pages.dev (public from the moment the project is connected)**

| # | Item | Check |
|---|---|---|
| Q1 | Every file online is the file on `site-live`. | `git fetch`, then `python3 scripts/compare_site.py origin/site-live https://<project>.pages.dev` |
| Q2 | The headers of the front page, a `.md` file and an unknown address. | Read what Q1 printed. Whether the unknown address gets the headers is written down as it is; it does not stop the opening. |
| Q3 | An unknown address answers 404. | Q1. |
| Q4 | pages.dev says `noindex`. | `X-Robots-Tag: noindex` in what Q1 printed. |
| Q5 | The domain keeps the cache times of `_headers`. Its Browser Cache TTL setting overrides them (seen: `max-age=14400` on the domain, `300` on pages.dev, and the old stylesheet for up to 4 hours). Pages link `site.css` and the scripts with `?v=<hash of the file>`, so a new page gets the new file either way. | Not urgent: set Browser Cache TTL to "Respect Existing Headers" (owner). Q1 against the public address includes the stylesheet. |

**After every publication:** wait until Cloudflare shows that deployment (its commit) as finished, then Q1 against the public address; compared too early, the old files look like a difference. If it differs or the front page is not 200, publish the previous source SHA again
(`--push --rollback`, the command is printed by the script) and report it.

**R. After the domain is added** (only after Q1 to Q4 passed)

| # | Item | Check |
|---|---|---|
| R1 | https answers 200, http goes to https, no `Set-Cookie`, no `noindex`; Q1 to Q3 again. | `curl -sI https://caimander.com/`, `curl -sI http://caimander.com/`, then Q1 with this address. |
| R2 | `robots.txt`, `llms.txt` and the sitemap are byte for byte what was built, and the usual AI crawlers get 200. | Q1; `curl -s -o /dev/null -w '%{http_code}' -A GPTBot https://caimander.com/` and the same for `ClaudeBot`, `PerplexityBot`, `OAI-SearchBot`. |
| R3 | Web Analytics, Email Address Obfuscation and Rocket Loader are off; the browser console shows no CSP error. | The dashboard; the console. |
| R4 | On a phone: the front page in both languages, the install page, one article. | Open them. |
| R5 | The way back from the first opening is known: **first delete the DNS CNAME, then remove the domain under Custom domains.** | |

`www` to the bare name: optional. Moving to the VM later: section 10 of `docs/plans/hub-vm-tunnel.md`.

**Before the texts about votes are published** (the list page's "Being voted on", the contribute page), in this order: the owner puts `hub.yml` in
`.github/workflows/`; the PM sees it run on a pull request; one test submission goes through the whole flow **without being merged** (`vote_merge.py`
without `--merge`), also from a fork, to see that its run is found. On that test submission also force-push once and close and reopen it once, and
write down for each which time is earlier, the event (timeline) or the new run: if the run is the earlier one, the script needs a minute of grace at
that lower limit (a change of its own). Only then are they published. Without `hub.yml` the sentences about the automatic
check are not true and nothing can be merged. The label `workflow-submission` is put on by `vote_merge.py --label` or `--merge`, once a day by the PM,
only on submissions whose current commit passed: a new or changed one appears or disappears only at that run.
