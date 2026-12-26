# Deploy files of the hub service (SPEC 16.21)

Examples for the VM of `docs/runbook/launch-checklist.md`. The two public names (`caimander.com` for the static site,
`app.caimander.com` for the app) are the real ones; every other name and address (`hub-web`, the tailnet address) is
a placeholder: copy the files, change the names, keep the shape. **No file here holds a secret**: secrets live in `/etc/hub/*.env`
files that are mode 0600 and owned by root (systemd reads them before it drops to the service's user), and in the key files they point to. Nothing in this folder starts
by itself and nothing is public until the launch checklist is complete (plan rule 7).

| File | What it is for |
|---|---|
| `env.example` | every setting of the three processes and the admin program, with a placeholder value |
| `hub-appender.service`, `hub-web.service` (+ `hub-web.socket`), `hub-worker.service`, `hub-admin.service` | the four programs, each under its own user, start order appender, web and admin, worker last; each has systemd's sandbox settings and a memory limit; the web socket is made by systemd (mode 0660, group `hub-proxy`) |
| `hub-ship.service` + `.timer`, `ship-put.sh` | every minute: the new lines of the record go to the add-only far side in batches, from their own user (`hub-ship`, read-only on the record, the only one with a network); `ship-put.sh` makes a repeated delivery of the same bytes a success; the first run is by hand with `--first-run`, a lost state file stops it |
| `hub-backup.service` + `.timer` | the daily backup (`hub_service.ops backup`), encrypted by a public-key command, written to a target that only adds files |
| `hub-alerts.service` + `.timer` | every five minutes: free disk space and the uptime of `/api/health` seen from this machine (an outside probe is also needed), each with the owner's notify command |
| `nginx-hub.conf` | the reverse proxy: only the Tunnel reaches it, HSTS, no access log, only `crit` errors, the client address from the Tunnel header only; **no admin server**: the admin program's own socket is reached by `tailscale serve` |
| `00-hub.conf`, `ssh-after-tailnet.conf` | SSH on the tailnet address only, keys only, no agent forwarding; the first starts with `00` because sshd uses the first value it reads; the second makes sshd wait for the tailnet address at boot |
| `nftables-vm.conf` | **only for the VM**: nothing in, out only to the listed services (resolver, time, mirror, Tailscale, Cloudflare, GitHub, record and backup, heartbeat), no private range, host or tailnet node; replaces only its own table |
| `hub-host-guard.service`, `resolv.conf.example` | the host unit that loads the guard table at boot, before libvirt starts the VM (not through the host's `nftables.service`); the VM's resolver file |
| `nftables-host.nft`, `host-guard.sh`, `libvirt-network.xml` | **only for the host**: its own table that names the VM's bridge in every rule and flushes nothing; `host-guard.sh apply` schedules its own undo and `confirm` keeps the guard; `host-snapshot.sh` records the host before and after installing libvirt; `host-guard.sh undo` deletes that table; the libvirt network without a resolver of its own |
| `net-render.py`, `vm-reach.sh` (run in the VM: one target that must time out), `apt-plan.py`, `hub-vm-forward.sh` + `.service`, `libvirtd-after-guard.conf` | **only for the host**: the VM's address range filled in and checked; the package lists for install and removal read from apt's simulation; the two `DOCKER-USER` rules when the host's FORWARD policy is DROP; libvirtd does not start without the guard |
| `hub-site.service` + `.timer`, `hub-site-approved.path`, `hub-approve`, `hub-site-waiting` and `hub-site-notify` (+ units) | the static site: only the commit the owner approved from the phone is built and switched in (`hub-site`), the ssh user `hub-approve` records the approval, `hub-notify` sends the messages (plan section 10) |
| `cloudflared.yml` | the Tunnel of this hub alone: the public names only (the app's is commented out until it opens) |

**Where the program lives.** `/opt/hub` is a copy of this repository that root owns, **pinned to a reviewed commit**, on the VM and on the restore
machine; every unit starts there (`WorkingDirectory=/opt/hub`), and a command typed by hand is run from there
(`cd /opt/hub && sudo -u <user> python3 -m hub_service.ops ...`). Never `git pull` there. First install:
`sudo git clone https://github.com/klyvechen/caimander /opt/hub && sudo git -C /opt/hub checkout --detach <SHA>`. Update, by the user:
`sudo git -C /opt/hub fetch origin`, look at `https://github.com/klyvechen/caimander/compare/<SHA_NOW>...<SHA>`, then
`sudo git -C /opt/hub checkout --detach <SHA>` and restart the services in the order of the runbook (section 1). Check with
`sudo git -C /opt/hub rev-parse HEAD` and `sudo git -C /opt/hub status --porcelain` (nothing). Back: `checkout --detach <SHA_NOW>`. This is server code,
a different thing from approving what the site publishes. The units and the scripts in `/usr/local/bin` are copies: install the changed ones again
and write the commit down; `sh deploy/hub/installed-check.sh` (read only) lists what differs. **Not tested** on a host.

The monthly restore trial and the daily record check are in `../restore/` (their two services, their timers and `hub-restore-notify@.service`, which tells the
owner when one of them fails; install all of them into the restore machine's `/etc/systemd/system/`, then `systemctl daemon-reload`): it belongs on a separate machine that holds the read credential, not on the hub's VM.
Nothing in these files was loaded by a program in the repository's tests: the checks that need Linux, systemd, nginx, nftables or the
tailnet are listed in `docs/runbook/launch-checklist.md` under "To check on the host".
