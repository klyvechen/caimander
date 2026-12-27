# Hub host plan: the VM and the Tunnel

Status: **reviewed and agreed by the CEO (2026-12-20); nothing is built.** ADR 0002 section 13 item 1 decided the host (the owner's existing
home machine, in its own VM, with a small VPS as the fallback) on seven conditions. This page says what would be built, what each step touches,
what it costs, what can go wrong and how to back out, and **the decisions that came with the review** (section 6). It answers none of the open
questions of section 13 of the ADR. A Traditional Chinese twin is `hub-vm-tunnel.zh-TW.md`.

## 1. What gets built, in order, and what each step waits for

| # | Step | Touches | Waits for |
|---|---|---|---|
| 0 | Agree the **reboot and maintenance windows** (condition 7; section 6, decision 2); write them in the runbook | nothing yet | the owner's "go" to work on the existing host |
| 1 | Make the VM: 2 cores, 2 GB memory, a disk of a fixed size (for example 20 GB), no shared folders, no clipboard or device pass-through, no access to the Docker socket (section 6, decision 4) | the host: one VM | the owner's "go" to work on the existing host |
| 2 | Put the VM on its **own NAT network**; on the host, firewall rules that drop traffic from the VM to every private range, to the host's own addresses and to the tailnet except what section 3 says; inside the VM, `deploy/hub/nftables-vm.conf` (out only to Cloudflare, GitHub, the record target and one resolver) | the host's firewall, the VM | the owner's "go" to work on the existing host |
| 3 | Install the VM's system: the OS's long-term release, automatic security updates, the three system users plus the admin and backup users, `sshd` on the tailnet address only (`deploy/hub/sshd-hub.conf`), the tailnet client with its tag | the VM | the owner's "go" to work on the existing host |
| 4 | Domain and **its own Cloudflare Tunnel** (`deploy/hub/cloudflared.yml`): the Tunnel is an outgoing connection from the VM, no port is opened on the home router | the domain's DNS, one Tunnel | **the domain `caimander.com` is bought** |
| 5 | The program files and settings: `deploy/hub/*.service`, `env.example` filled with values made **on the VM** (no secret travels through the repository or a chat), the nginx proxy, the append-only record file (`chattr +a`) | the VM | steps 3 and 4 |
| 6 | The off-machine record and the backup target (section 6, decision 3), with a credential that can only add; the read credential lives with the owner | the cloud storage | the owner's agreement to the cost |
| 7 | Run the checks of `docs/runbook/launch-checklist.md` and the drills DR1 to DR5 of `docs/runbook/drills.md`; keep the results in the checklist | the VM | everything above |

**Opening to the public** waits for step 7 **and** drills DR1 to DR5 to pass (and, as the checklist says, the test with a real account). Until then
the service listens on no public address (plan rule 7); the Tunnel stays unconfigured or points at a page that says "not open".

## 2. What the existing services on the host can feel

- **Resources**: the VM is capped (2 cores, 2 GB, a fixed disk). A flood against the hub can fill those and no more. The host's own memory pressure
  is watched while the VM runs for the first week.
- **Network**: the VM cannot open a connection to the home network, to the host or to a tailnet node (sections 3 and 4); the check script tries a
  neighbour service, the host, a private address and a tailnet host from inside the VM and the checklist records that each fails.
- **Reboots**: the VM stops when the host stops. Its start order (appender, web and admin, worker last) is in the unit files and `virsh autostart`
  starts it with the host; after an unplanned host reboot the hub comes back on its own and the worker finds its pull requests again by branch
  name (SPEC 16.17). **An unplanned reboot is reported to the host's operator's product manager at once** (decision 2).
- **Root inside the VM can reach any public address.** The host's guard blocks the private ranges, the host itself and every resolver but one; it does not repeat the VM's list of allowed destinations (Cloudflare, GitHub, the record target, and so on). A person who gets root in the VM can therefore send data to any public address through the host, whatever the VM's own firewall said. The allow-list in the VM limits a broken-into program, not root.
- **What it does not remove**: sharing hardware stays a **residual risk** (ADR section 13): a flaw in the hypervisor would reach the host. That is
  why the fallback is a small separate VPS, and why nothing of the host's other services is reachable by name or path from the VM.

## 3. Containers and the VM firewall share one host (added at review)

Docker and libvirt both write firewall rules, and each can undo the other's. So:

- **Two files, never mixed.** `deploy/hub/nftables-vm.conf` is for the VM only (its first line says never to load it on the host: it drops by
  default and would cut the host's own services and containers). `deploy/hub/nftables-host.nft` is for the host: **its own table**
  (`hub_vm_guard`), **named in every rule by the VM's bridge**, a default of `accept`, and **no flush**: a packet that is not the VM's is never
  touched, so Docker's chains and libvirt's NAT go on as they were. It runs ahead of Docker's chains (a lower priority number) so the
  VM's drops come first.
- **The VM's path to the host itself is a different chain.** A forward rule never sees a packet for the host's own address (its SSH, its
  services). The host file has an input chain for the VM's bridge that answers the address lease and drops the rest. The libvirt network
  of `deploy/hub/libvirt-network.xml` has `dns enable='no'`: libvirt's own resolver would otherwise answer the VM and reach the home resolver
  through the host.
- **Before any firewall change**, `deploy/hub/host-guard.sh apply` saves `nft list ruleset` and `iptables-save` in dated files **for reading**,
  checks the file (`nft -c`) and loads it. **The undo is `host-guard.sh undo`: it deletes our own table and nothing else.** An old whole-system
  snapshot is never loaded back: containers are rebuilt at every release with new addresses and rules, and the snapshot would put the old ones
  over the current ones. The change is made between two release batches, after the product manager of the services on the host and the CI/CD
  role agreed, and the undo is tried once on a quiet moment first.
- **Installing libvirt is a step of its own.** It adds packages and services, its own firewall chains or tables, and (once a network runs) `ip_forward`,
  a bridge and a dnsmasq; `host-guard.sh undo` does not take any of that back. The state of the host is written down before and after
  (`deploy/hub/host-snapshot.sh`: bridges, the `ip_forward` and `br_netfilter` settings, nft and iptables rules, listening ports, containers) and
  compared; libvirt's `default` network is never started and never set to autostart. Only the hub's own network is used.
- **The guard is undone by itself unless confirmed.** `host-guard.sh apply` first schedules an undo with systemd (10 minutes; it runs also when the
  SSH session drops) and loads nothing if that fails; `host-guard.sh confirm` cancels it. `hub-host-guard.service` is enabled only after `confirm`, and libvirtd requires it
  and looks for its table before it starts (`deploy/hub/libvirtd-after-guard.conf`; that it then cannot be started, socket activation included, **is
  tested on the host on the build day, before any VM exists: failed or untested, no VM is built**). Every
  drop rule counts, so the host's guard is tested alone, before the VM loads its own firewall.
- **Stop, undo and report** when an existing service's health check fails, the remote connection has dropped, or a reboot or the BIOS would be needed.
  Nothing is forced from anywhere but on site. The line-by-line commands are in `docs/runbook/vm-build-steps.zh-TW.md` (Chinese); the tailnet's tags
  and rules, done by the user, are in `docs/runbook/tailnet-acl.zh-TW.md`.
- **After every step of 1 to 3, the existing services' health is checked** (their own health checks, and a look at what is listening); a step that
  makes any of them unhealthy is undone with `host-guard.sh undo` before the next step starts.

## 4. The tailnet must not be a way round the isolation (added at review)

A VM that joins the tailnet could reach every node on it and so skip the separation from the home network. Rules:

- The tailnet's access rules give the VM **a tag**. They allow **only the owner's devices to connect to the VM**, and only to **port 22 and the admin
  interface**, **and the restore machine's own tag to port 22** (it reads the appender's record file by one forced command for the daily check of the
  record, `docs/runbook/hub-runbook.md` section 7). **The tailnet's rules can limit devices and ports, not users**: which user may log in from where is
  the job of sshd (`deploy/hub/00-hub.conf`: `AllowUsers hub-operator@<the owner's device address> hub-recordread@<the restore machine's address>`, and a
  forced command for the second). **Tailscale SSH stays off on the VM**: with it on, tailscaled answers on port 22 and sshd's settings do not apply. **Every connection the VM starts to any tailnet node is refused.** If the off-machine record target is itself a tailnet node, the rules
  open **that one port** from the VM to that one node and nothing else.
- The VM's own firewall repeats it (`deploy/hub/nftables-vm.conf` has no outgoing rule for the tailnet interface except that one case).
- **The check script gains the test**: from inside the VM, a connection to a host on the tailnet **must fail**
  (`hub_service.ops.unreachable` with a tailnet address); the launch checklist (A5) records the result.

## 5. DNS (added at review)

The VM asks **one resolver only** (named in `nftables-vm.conf`; any other port 53 or DNS-over-TLS traffic is dropped). The **host's own
home-network DNS is blocked** for the VM, so the VM cannot learn the names of the neighbours. The check from inside the VM: a lookup that goes to the
home resolver, and a lookup of a neighbour's name, fail.

## 6. Decisions of the review (CEO, 2026-12-20)

1. **Gates.** Steps 0 to 3 start only when the owner says the existing host may be worked on. Step 4 waits for the purchase of `caimander.com`.
   Opening to the public waits for step 7 and drills DR1 to DR5 to pass.
2. **Who operates, and when.** The host is operated by the CI/CD role. The build is done in the daytime, over two days, with the owner on site; **the
   times are in the one table at the top of `docs/runbook/vm-build-steps.zh-TW.md`**. The product manager of the services on the host has that day's
   release batches paused. An unplanned reboot is reported to them at once. **Before anything on the host is touched (installing libvirt counts):** the
   owner is present and the existing services have been backed up by hand once. A second remote path is not needed to start, but it must have been tried
   and work **before the owner leaves**; if it does not, the VM is shut down and its autostart removed; the guard stays.
3. **The off-machine record and the backup.** Cloud object storage (Cloudflare R2 or Backblaze B2), with a key that can **only add**, and **object lock
   turned on** so an object cannot be deleted or overwritten until its retention ends. The **read and restore key is held only by the owner**, in the
   owner's password manager, never on the hub's VM. **The cost needs the owner's agreement.** If the owner does not agree, the fallback is
   the owner's second machine as the record target plus an **offline backup**.
4. **VM technology.** KVM with libvirt (qemu). The VM is set to start with the host (`virsh autostart`). Before step 1, `kvm-ok` (or the equivalent)
   must say the host can run KVM, and the result is written in the checklist.

**Order (nothing on the host is touched before its turn; each reboot checks one kind of change, so that a host that does not come up says why, and
base packages have no reliable way back):** day one: in the BIOS, hardware virtualisation and power-on after a power loss → **first reboot** → check;
then only the base packages the libvirt installation would upgrade → **second reboot** → check → the user changes the tailnet's
rules (not done that day: no libvirt on day two). Day two: install libvirt (nothing may need upgrading by
then), build the VM → **third reboot** → acceptance. If the third reboot cannot be done in time, what libvirt added is masked and left for another
day, within seven days (runbook section 5).

**Conditions on the build:**
- **Gate:** hardware virtualisation is on (`/dev/kvm` exists). If not, stop.
- The VM has 2 cores **and a lower CPU weight than the existing services** (set on the slice the VMs live in as well as on the VM, and read back from the
  cgroup files to show it is in force). Its memory is a fixed 2 GB, not overcommitted; the build does not start when the host's available memory is
  under a threshold the operator fills in.
- Around the libvirt installation, note whether `br_netfilter` is loaded, the FORWARD policy and `ip_forward`. If `br_netfilter` became loaded, stop and find
  out why (bridged traffic would pass iptables and could touch the containers).
- Simulate the installation first and list what is new, upgraded and removed. A removal, or a change to the graphics driver, the container engine or the
  kernel, stops it. Base system packages may be upgraded with it: name resolution may drop briefly and the boot image may be rebuilt, so both are checked
  before and after, and a rebuilt boot image is checked to be complete before any reboot is considered.

The restore machine's two checks send a heartbeat when they pass (daily the record check, monthly the restore trial: each its own check at the
dead-man's-switch service), so a check that stops running is noticed.

## 7. Cost and effort

Cloudflare Tunnel and the tailnet: no charge at this size. The domain: a yearly fee. The object storage: a few cents a month for a database of this
size, plus the object-lock retention (a retention of 35 days is suggested; the owner decides). Effort: about one day for steps 1 to 6 once the gates
of section 1 open, then the checks and drills (step 7) of about two days; the real-account test of `docs/plans/hub-github-manual-test.md` is a separate
gate that has **not** been run yet.

## 8. Backing out

Every step is undone by itself: stop and delete the VM (its disk holds the only copy of the database, so the latest backup is checked first), delete
the Tunnel and its DNS record, remove the host firewall rules with `host-guard.sh undo` (section 3). Nothing on the host's other services was changed,
so nothing there needs undoing. The libvirt installation is taken back item by item (`docs/runbook/vm-build-steps.zh-TW.md`, step 1); a saved
rule set is never loaded back.

## 9. Still the owner's to decide

The go for steps 0 to 3; the purchase of the domain; the cost of the object storage and the retention; the windows (with the product manager). None of
these is decided by the developer.

## 10. The static site on the same VM (decided after section 6: no GitHub Pages)

The site goes live at `https://caimander.com`, served by the VM's nginx from files; the app is `https://app.caimander.com`, through the same Tunnel.
**So the home page now waits for the VM too**: it needs steps 0 to 4, this section, and goes down with the VM (below). Which checks of
`docs/runbook/launch-checklist.md` the static site alone must pass before it opens is **not decided here**; until the app opens, its name is left out of
`cloudflared.yml`.

**Two names, two servers** (`deploy/hub/nginx-hub.conf`). The static server only reads files: no proxy, no cookie. The app's sign-in cookie is
`__Host-`, so it is bound to `app.caimander.com` and has no `Domain`. The admin program is not in the Tunnel. A name nginx does not know gets 404.

**Putting a new version up: the owner approves it, the VM pulls, nothing pushes.** No port, webhook or self-hosted runner is opened for GitHub (a
self-hosted runner of a public repository would run code from pull requests). **No code of a commit runs on the VM before the owner approved that very
commit.**
- `hub-site.timer` runs the updater every ten minutes as the user `hub-site`, which writes `/var/www/caimander` and its own state and can read no data,
  setting or key of the web, worker or appender processes. Without a new approval it only asks GitHub for the tip of `main` and whether the **push run on
  main** of `.github/workflows/hub.yml` for that commit succeeded; if so and it is not what is live, it writes the commit id down as waiting.
  `hub-site-waiting.service` (user `hub-notify`) then tells the owner: once, again after a day (`HUB_REMIND_HOURS`), again at the next run when sending
  failed.
- **Approving:** the owner connects from the phone as `hub-approve`. That user can run one command (`deploy/hub/00-hub.conf`), no shell, no forwarding.
  The screen is made on the VM from GitHub's answers alone (it asks for the branch `refs/heads/main` by that name and compares commit ids with commit
  ids, so a tag called `main` answers for nothing): the commit id, its title (marked as the committer's words, cut and without control characters), the
  changed files (every non-ASCII character of a name escaped), the CI result and compare links. The baseline is **the last commit you approved**, from
  `hub-approve`'s own record; what the site says is live is shown as a report that a published build can change, and when it does not fit, or the last
  approval failed or is not processed yet, the changes are counted against the approval before as well. **Everything that is not plain content is warned
  about**. A way back is asked the other way round (GitHub lists only what a newer side adds) and lists what it takes away; commits that went apart
  are listed both ways. What a former approval listed is not listed again. **No warning does not mean harmless**: a page can send people elsewhere, so
  look at the changes anyway. (Plain content is: site pages, styles and pictures without `.js`, `.svg` or `site/templates/`; text and data of `articles/` and `workflows/`; `docs/` text and
  pictures; top-level `*.md`, `LICENSE`, `design/faq.json`), and a list that GitHub cut or did not give is warned about too. A release folder is made anew for every approval, so building the shown commit again has no
  moment without pages. The first publication says it is the first
  and links the commit. A newer commit whose CI run has not passed is named. Typing the first 8 characters records the approval of that one full commit;
  closing records nothing. It is checked again at that moment (still on main, CI a success). The record (`/var/lib/hub-approve/records/approvals`) is
  written by `hub-approve` alone; the repository's name is written into the program, so it must be the same as in `/etc/hub/site.env`.
- **Publishing:** the path unit `hub-site-approved.path` (or the timer) starts the updater: it checks again that main holds the approved commit (an
  ancestor or the tip; if GitHub cannot say, nothing happens) and that its CI run succeeded, fetches **that commit by its id** into a folder made new for
  the run in the unit's private `/tmp`, builds it, and switches the `current` link; every new approval is built again, also of the commit the site says it shows. What was pushed after the approval is not looked at. A commit that is no
  longer on main, fails CI or does not build (a release over 100 MB, a link in it) keeps the old pages, sends the failure message, and is not tried again
  until it is approved again. The files come from `git archive`, which follows the commit's own `.gitattributes`; submodules are not fetched. Nothing is
  built before the approval, so there are no prepared files that a build could change in the meantime.
- **Going back:** the same screen offers the last three approved commits and says when that goes back. There is no other way; on the VM an administrator
  can run `sudo -u hub-approve /usr/local/bin/hub-approve`. Then purge the cache of `caimander.com` in the Cloudflare dashboard: the edge may keep the
  newer page for up to 4 hours.
- **Taking the site down without GitHub** (going back needs GitHub to answer and the CI record to exist): as `hub-operator` on the VM
  `sudo systemctl stop cloudflared`, then purge Cloudflare's cache. **The app goes offline with the site.** Back: `sudo systemctl start cloudflared`.

**The messages.** An approved commit that was not published is said once for that approval, whatever else was sent, and again at the next run if sending
failed (`hub-site-waiting`). A waiting commit is said once, again after `HUB_REMIND_HOURS` (24), and not sooner than `HUB_MIN_MINUTES` (60) after the
message about another one. The updater itself ends in failure for a refused or unbuildable approval, after two runs in a row that could not do their
work, or a run of CI unfinished for an hour; `hub-site-notify` then sends one message, at most once in six hours.

**GitHub's limit** without a sign-in is 60 requests an hour for the whole address of the home network, everything behind it included. The updater uses
2 per run in the usual case (12 an hour) and at most 3 requests in the run that deals with an approval; one approval screen takes
at most 18 requests (every comparison asked both ways, against two baselines; counted by a test). An hour with one screen stays at about 30. When limited, the old pages stay and the screen says to try again in N minutes.

**What it protects against, and what not.** **Nothing is published unless you confirm it yourself; how good that confirmation is depends on your reading
the screen and the compare link.** An agent can still push to `main`, make CI pass and make a commit look harmless. It does not stop someone with root on
the host (an account in the `docker` group there equals root and reaches the VM's disk), with the phone and its unlock, or signed in to the Cloudflare or
domain dashboard. It rests on this: the Mac has neither that key nor the VM's sudo password; GitHub's answers are all the screen knows. Whoever can merge
into `main` can change `hub.yml` so that CI passes; the screen warns when `.github/` changed. The build runs the approved commit's code as `hub-site`: it
cannot reach the app's data or write an approval, but it can change the site's own files and leave things that make later builds fail. **After a bad
commit was published:** approve an earlier commit; purge Cloudflare's cache; if it was hostile or the builds keep failing, on the VM stop the timer and
the path unit, remove `/var/lib/hub-site/*` and `/var/www/caimander/*`, start them again, and approve. A record that names a commit GitHub does not know
is never settled (it says `ci_unknown`); the next approval replaces it. While it lies there every run takes 3 requests (18 an hour, not 12; with one
approval screen about 36, still under 60).

- **The program in `/opt/hub` is pinned to a reviewed commit**, never `git pull` (that would make the newest main into server code, the approval tool
  included). First install: `sudo git clone https://github.com/klyvechen/caimander /opt/hub && sudo git -C /opt/hub checkout --detach <SHA>`. Update, by
  the user: `sudo git -C /opt/hub fetch origin`, look at `https://github.com/klyvechen/caimander/compare/<SHA_NOW>...<SHA>`, then
  `sudo git -C /opt/hub checkout --detach <SHA>`. Check: `sudo git -C /opt/hub rev-parse HEAD` shows `<SHA>` and `sudo git -C /opt/hub status --porcelain`
  prints nothing. Back: `checkout --detach <SHA_NOW>`.
- **The units and the scripts in `/usr/local/bin` are copies.** After `/opt/hub` moves to another commit, install again the ones that changed and write
  the commit down; `sh /opt/hub/deploy/hub/installed-check.sh` (it only reads) prints the commit and every copy that differs.
- **A VM built before the site** (the build of sections 1 to 9) has no `hub-approve`: install `00-hub.conf` again with the phone's tailnet address. Do not
  lock `hub-operator` out: keep the present connection open, `sudo cp /etc/ssh/sshd_config.d/00-hub.conf /root/00-hub.conf.bak`, install, `sudo sshd -t`,
  `sudo systemctl reload ssh`, and **log in as `hub-operator` from a new connection before closing the old one**; if that fails, copy the backup back and
  reload. The last way in is `virsh console` on the host.
- **First time, by hand:** check that `/etc/resolv.conf` does not name `127.0.0.53` (use `deploy/hub/resolv.conf.example`). `/opt/hub` as above.
  `useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin hub-site`, the same for `hub-notify`;
  `useradd --system --user-group --shell /bin/sh --home-dir /var/lib/hub-approve --create-home hub-approve && passwd -l hub-approve`, the home and
  `.ssh/authorized_keys` owned by root and not writable by the user; `install -d -o hub-approve -g hub-approve -m 0755 /var/lib/hub-approve/records`;
  `install -d -o hub-site -g hub-site -m 0755 /var/www/caimander`; install `git`; install `deploy/hub/hub-site`, `hub-approve`, `hub-site-notify` and
  `hub-site-waiting` into `/usr/local/bin` (0755, root); fill `/etc/hub/site.env` and `site-notify.env` (`deploy/hub/env.example`); copy the units and
  `00-hub.conf`; `systemctl enable --now hub-site.timer hub-site-waiting.timer hub-site-approved.path`. The CI workflow must be in the repository
  (`docs/runbook/github-settings.zh-TW.md`).
- **The phone is lost:** on the VM remove its line from `/var/lib/hub-approve/.ssh/authorized_keys` (and the phone from the tailnet); make a new key on the
  new phone and add its line. Nothing gets published meanwhile.

**When the VM or the Tunnel is down, the home page goes down with it.** A cache at Cloudflare's edge softens a short outage but is no promise: HTML is not
cached without a rule, a cached copy may be dropped at any time, each edge location has its own, and Cloudflare's documents do not promise a stale copy
when a Tunnel is down (Always Online lists errors 520 to 527, not the Tunnel's 530).
- **Cache rule 1** (Cloudflare dashboard, by the owner): when `http.host eq "caimander.com"`: eligible for cache; edge TTL: ignore the origin's header, 4
  hours; browser TTL: respect the origin (the server sends 5 minutes).
- **Cache rule 2:** when `http.host eq "app.caimander.com"`: bypass cache. No caching rule may match the app.
- **How long an old page can stay after an update:** up to 4 hours at the edge, plus 5 minutes in a browser. The VM holds no Cloudflare token and purges
  nothing; the owner can purge by hand in the dashboard.
- Off in the dashboard, so that "no cookies, no third-party scripts" stays true: Web Analytics' automatic script, Email Address Obfuscation, Rocket Loader, Bot Fight Mode.
- **AI crawlers are welcome on the site and not on the app.** In the dashboard, for `caimander.com`: "block AI bots" and the managed `robots.txt` are
  **off** (the site's own `robots.txt` comes from the build); for `app.caimander.com` AI bots stay blocked. Look at the values a new domain starts with,
  do not assume them. If a switch works only for the whole domain: turn it off and block AI crawlers on the app with a custom rule that matches
  `http.host eq "app.caimander.com"`.
- **`www.caimander.com`:** a DNS record proxied by Cloudflare and a redirect rule to `https://caimander.com` (path kept). It is not put into the Tunnel,
  and there is no wildcard record.
- **The CI result is that of the whole workflow**, its `nft` job (the two firewall files parse with `nft -c` on the VM's release) included: when it fails
  the site is not updated either. That is the safe direction (the old pages stay, the owner is told), and a deploy file broken on `main` is fixed first; a
  passing failure (installing a package) is re-run in Actions, which does not change the code.

### Moving from Pages to the VM later

If the site opened on Cloudflare Pages first (section J of the launch checklist): test the VM another way first; then delete the
DNS CNAME to Pages, remove the domain under the project's Custom domains, and make the Tunnel's record. The site may not open for a
short while in between.
