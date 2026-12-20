# Hub host plan: the VM and the Tunnel (for the owner's go-ahead)

Status: **a plan, nothing is built.** ADR 0002 section 13 item 1 decided the host (the owner's home machine, in its own VM, with a small VPS as
the fallback) on seven conditions; the CEO's go-ahead is needed before the VM or the Tunnel is made. This page says what would be built, what
each step touches, what it costs, what can go wrong and how to back out. It answers none of the open questions of section 13.

## 1. What gets built, in order

| # | Step | Touches | Needs |
|---|---|---|---|
| 0 | Agree the **reboot and maintenance windows** with whoever runs the host (condition 7); write them in the runbook | nothing yet | the host's operator |
| 1 | Make the VM: 2 cores, 2 GB memory, a disk of a fixed size (for example 20 GB), no shared folders, no clipboard or device pass-through, no access to the Docker socket | the host: one VM | the CEO's go-ahead |
| 2 | Put the VM on its **own NAT network**; on the host, a firewall rule set that drops traffic from the VM to every private range and to the host's own addresses; inside the VM, `deploy/hub/nftables-vm.conf` (out only to Cloudflare, GitHub, the record machine, the tailnet and one resolver) | the host's firewall, the VM | step 1 |
| 3 | Install the VM's system: the OS's long-term release, automatic security updates, the three system users plus the admin and backup users, `sshd` on the tailnet address only (`deploy/hub/sshd-hub.conf`), the tailnet client | the VM | step 2 |
| 4 | Domain and **its own Cloudflare Tunnel** (`deploy/hub/cloudflared.yml`): the Tunnel is an outgoing connection from the VM, no port is opened on the home router | the domain's DNS, one Tunnel | the CEO's go-ahead, the domain decision |
| 5 | The program files and settings: `deploy/hub/*.service`, `env.example` filled with values made **on the VM** (no secret travels through the repository or a chat), the nginx proxy, the append-only record file (`chattr +a`) | the VM | steps 3 and 4 |
| 6 | The off-machine record and the backup target on **another machine**, with a credential that can only add files; the restore credential lives on a third place | the record machine | its owner |
| 7 | Run the checks of `docs/runbook/launch-checklist.md` and the drills of `docs/runbook/drills.md`; keep the results in the checklist | the VM | everything above |

The service listens on no public address until step 7 is complete (plan rule 7); before that the Tunnel can stay unconfigured or point at a
page that says "not open".

## 2. What the existing services on the host can feel

- **Resources**: the VM is capped (2 cores, 2 GB, a fixed disk). A flood against the hub can fill those and no more. The host's own memory pressure
  is watched while the VM runs for the first week.
- **Network**: the VM cannot open a connection to the home network or to the host (step 2); the check script tries a neighbour service, the host and
  a private address from inside the VM and the checklist records that each fails.
- **Reboots**: the VM stops when the host stops. Its start order (appender, web and admin, worker last) is in the unit files; after an unplanned
  host reboot the hub comes back on its own, the worker finds its pull requests again by branch name (SPEC 16.17).
- **What it does not remove**: sharing hardware stays a **residual risk** (ADR section 13): a flaw in the hypervisor would reach the host. That is
  why the fallback is a small separate VPS, and why nothing of the host's other services is reachable by name or path from the VM.

## 3. Cost and effort

Cloudflare Tunnel and the tailnet: no charge at this size. The domain: a yearly fee. The record machine and the backup target: whatever the owner
already has, or a small object store (a few cents a month for a database of this size). Effort: about one day for steps 1 to 6 once the host's
operator and the domain are settled, then the checks and drills (step 7) of about two days; the real-account manual test of
`docs/plans/hub-github-manual-test.md` is a separate gate that has **not** been run yet.

## 4. Backing out

Every step is undone by itself: stop and delete the VM (its disk holds the only copy of the database, so the latest backup is checked first), delete
the Tunnel and its DNS record, remove the host firewall rules. Nothing on the host's other services was changed, so nothing there needs undoing.

## 5. Decisions for the CEO before step 1

1. Go-ahead to make the VM and the Tunnel (steps 1, 2 and 4).
2. Who runs the host and agrees the windows (step 0).
3. Which machine holds the off-machine record and the backup (step 6), and who holds its read credential.
4. The VM technology of the host (it depends on the host's system); the requirements above do not change with it.
