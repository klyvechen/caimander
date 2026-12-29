# Building the hub's VM, line by line (steps 0 to 3 of the VM plan)

Traditional Chinese: `vm-build-steps.zh-TW.md`. For the CI/CD role, after `docs/plans/hub-vm-tunnel.md`. **None of these commands has been run on a real
host**; when an output differs from "expect", stop; do not improvise a command and push on.
Nothing after step 4 is here: no domain, DNS, Tunnel, program roll-out, off-machine backup or opening to the public. The VM is fixed at 2 cores, 2 GB,
20 GB: not made bigger, no extra services.

**[sudo]** marks what needs root (who types it is the user's decision). `virsh` and `virt-install` always take `sudo`.

## Times

**The times are written in one place only: the table at the top of `vm-build-steps.zh-TW.md`.** Both days are in the daytime with the user on site, and
that day's release batches are paused by the product manager of the services on the host. The automatic undo of the guard (10 minutes) comes on top:
apply it early enough that the undo falls before the day's stop time.

## Order, and why (nothing later is done until what is before has passed; the host is not touched before its turn)

Each reboot checks one kind of change, so that a host that does not come up says why. Base packages have no reliable way back, so they are upgraded and
checked alone.

1. Day one: BIOS → **first reboot** → check.
2. Day one: upgrade only the base packages → **second reboot** → check.
3. Day one, after the second reboot passed: the user changes the tailnet's rules (`tailnet-acl.md`). Not done that day: no libvirt on day two.
4. Day two: install libvirt, the guard test that must pass (2.5), build the VM.
5. Day two: **third reboot** → acceptance (section 4). Test not passed, too late or out of time: section 5.

## Placeholders (fill them in before starting; the filled copy does not go into the repository)

| Placeholder | Meaning |
|---|---|
| `<REPO_DIR>` | the folder of the repository's copy on the host |
| `<OUTBOUND_CHECK>` | a command that shows the existing services' containers can connect out |
| `<LAN_HOST>`, `<CONTAINER_ADDR>`, `<TAILNET_ADDR>`, `<OTHER_RESOLVER>`, each with its `<PORT>` | the targets of the connection test: a machine of the home network, an address of a container network, a tailnet address, a DNS server that is not the listed one (`<OTHER_RESOLVER>` is a public address); pick ports that are known to be open |
| `<FILLED_DIR>` | the folder on the host with the filled-in files (not in the repository) |
| `<PHONE_ADDR>` | the tailnet address of the phone that approves (leave it out while there is none) |
| `<DOWNLOAD_HOST>` | the Linux machine the Tailscale package is downloaded on (same architecture as the VM) |
| `<DOWNLOAD_DIR>` | the new, empty folder on that machine the package is downloaded into (a full path) |
| `<MIRROR_HOST>` | the name of the package mirror listed as `mirror` in `nftables-vm.conf` |
| `<HEALTHCHECK>` | the existing services' health checks (one or more), exit 0 when healthy |
| `<GPU_CHECK>` | a command that shows the graphics card and its driver are fine (only when the host has one) |
| `<DNS_TEST_NAME>` | a public name the host normally resolves |
| `<BACKUP_CMD>` | the command that backs up the existing services once by hand |
| `<OPERATOR_ACCOUNT>` | the ordinary account on the host that runs these steps |
| `<MIN_AVAIL_MB>` | the least available memory of the host (MB), filled in by cicd from normal use; at least 2048 plus headroom |
| `<CPU_WEIGHT>` | the CPU weight of the VM's level, **20 by default**. It counts only when the CPU is contended: the level of the existing services is 100, so 20 means the VM gets at most about one sixth (20 to 100) under full load and is not limited otherwise |
| `<HUB_NET>` | the first three numbers of the VM's virtual network, 10.x.y. Must not overlap a container network, the home network or 100.64.0.0/10 (`net-render.py` checks; 192.168 and 172.16/12 are not used) |
| `<RESOLVER>` | the one DNS server the VM uses, a **public address** |
| `<IMAGE_URL>`, `<IMAGE_SHA256>` | the official cloud image of the OS's long-term release and its published hash |
| `<OPERATOR_PUBKEY>` | the SSH public key of the user's device |
| `<OPERATOR_TAILNET_ADDR>`, `<VM_TAILNET_ADDR>`, `<RESTORE_TAILNET_ADDR>` | tailnet addresses of the user's device, the VM and the restore machine (leave the last out while there is none) |
| `<VM_ADDR>` | the VM's address in its virtual network |
| firewall lists | the address range of every `define` in `deploy/hub/nftables-vm.conf` |

Host and VM are assumed to be Debian or Ubuntu. If not, stop.

## When to stop (any one of these: stop and report; nothing is forced from anywhere but on site)

**At every stop, first:** `grep -q '# hub-build' /usr/sbin/policy-rc.d && sudo rm /usr/sbin/policy-rc.d` (a dropped connection or a failed apt leaves it
behind, and then no service starts).

| Condition | What to do |
|---|---|
| any `<HEALTHCHECK>` fails | **go back**: the VM (rollback of section 3) → the hub network and the guard (rollback of section 2) → libvirt (rollback of section 1) |
| an unplanned reboot, or the BIOS would be needed again | stop, report |
| the remote connection has dropped | stop. A guard not yet confirmed undoes itself; do not reconnect and carry on |
| an output differs and nothing says what to do | stop at this step, do not guess |
| the time is up (the stop time of the table) | **stop at the last save point, do not take libvirt back**. If the VM exists: `sudo virsh shutdown hub`, no autostart. A hurried apt remove is more dangerous than stopping at a whole point |
| the VM build stops halfway (any reason) | remove the build key and `user-data` (the `shred` line of 3.10). While the passwordless sudo is still in the VM, **the VM must be off** |
| the guard has to go | only when the guard itself is the problem, or for a whole rollback, always in the order of **the rollback of section 2**; there is no second procedure |

Save points: end of section 1, of 2.4, of 3.5, of 3.10.

## To check on the day (what follows is written from memory, not checked against official documents)

- Day two: `systemctl list-unit-files 'ssh.s*'` in the VM shows `ssh.socket` and `ssh.service` (step 3.9 supports `ssh.service` only).
- Whether installing libvirt puts the members of `sudo` into the group `libvirt` (1.7 must be read).
- Whether needrestart is installed and its default mode (1.4 uses list-only).
- **libvirtd does not start without the table, socket activation included**: tested on the day in 2.5; failed or untested means no VM.
- Whether the hub bridge and dnsmasq stay when `libvirtd` is stopped (looked at in step 2 of 2.5).
- `hub-vm-forward` after a reboot, after a restart of the container engine, and after it is stopped and started.
- Whether `mask` holds for each unit; what an automatic package update does with a masked unit.
- The format of apt's simulation output (`apt-plan.py` relies on it).
- Whether the build connection hangs when the VM's firewall is loaded (3.8: expected; the console is used from then on).
- The very short gap when `host-guard.sh confirm` and the undo happen together: after `confirm`, **`status` must show the table**.
- Whether libvirt writes its rules with nft or iptables, and whether the container engine's FORWARD policy stops the VM (measured in 3.6).

## A. Day one

### A.1 First reboot (no package is upgraded)

**[sudo]** Write down the present state:

```sh
sudo mkdir -p /root/hub-snap
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/day1-before
uname -r
for f in /boot/initrd.img-*; do sudo lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
sudo grep -E '^[[:space:]]*(menuentry|submenu) ' /boot/grub/grub.cfg | cut -d"'" -f2
<HEALTHCHECK>
<GPU_CHECK>
```
Expect: every boot image `OK`, the running kernel among the boot entries. Any `BROKEN`: stop, no reboot.

The user, at the machine, turns on hardware virtualisation and power-on after a power loss in the BIOS. Reboot. Then:

```sh
ls -l /dev/kvm
uname -r
systemctl --failed
<HEALTHCHECK>
<GPU_CHECK>
```
Expect: `/dev/kvm` is there, the same kernel as before, 0 failed units, healthy, graphics card fine. **If not, stop here; nothing later is done.**

### A.2 Upgrade only the base packages, second reboot (at the machine's keyboard, not over SSH)

First simulate what day two installs, to find the packages it would upgrade (the lists lie in `/root/hub-snap`, not where anyone can write):

```sh
sudo apt-get update
apt-get install -s --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils dnsmasq-base | sudo tee /root/hub-snap/a2-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-install /root/hub-snap/a2-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py upgrades /root/hub-snap/a2-plan.txt | sudo tee /root/hub-snap/a2-upgrades.txt
```
Expect: `check-install` prints nothing. `STOP:` (an empty plan file too): stop.
**The last command printed nothing: there is nothing to upgrade; skip everything below up to and including the second reboot** (never run an apt command
without package names) and go to A.3.

There is something to upgrade:

```sh
apt-get install -s --only-upgrade $(sudo cat /root/hub-snap/a2-upgrades.txt) | sudo tee /root/hub-snap/a2-upgrade-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-install /root/hub-snap/a2-upgrade-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py new /root/hub-snap/a2-upgrade-plan.txt
```
Expect: both print nothing (no removal, no change to the container engine, the kernel or the graphics driver, nothing newly installed). Else stop.

```sh
sudo env NEEDRESTART_MODE=l apt-get install --only-upgrade $(sudo cat /root/hub-snap/a2-upgrades.txt)
```
**No `autoremove`, no `upgrade` or `dist-upgrade`.** Then:

```sh
for f in /boot/initrd.img-*; do sudo lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
sudo grep -E '^[[:space:]]*(menuentry|submenu) ' /boot/grub/grub.cfg | cut -d"'" -f2
getent hosts <DNS_TEST_NAME>
<HEALTHCHECK>
```
Expect: all `OK`, the old kernel's boot entry still there, the name resolves, healthy. Any `BROKEN`: **no reboot**, stop.
Second reboot, then the checks after the reboot of A.1 again. Not passed: stop. Upgraded packages are **not downgraded**.

### A.3 The tailnet's rules (the user, in person)

After the second reboot (or once it is clear none is needed) passed, do `tailnet-acl.md`. **Not done that day: no libvirt on day two.**

## 0. Before day two starts (all must hold; **installing libvirt counts as touching the host**)

- [ ] The user is on site. The time fits the table.
- [ ] **[sudo]** `<BACKUP_CMD>` succeeds and the new backup file is there.
- [ ] `<HEALTHCHECK>` and `<GPU_CHECK>` are fine; `systemctl --failed` shows 0.
- [ ] `ls -l /dev/kvm` exists.
- [ ] `df -h /var/lib` shows 30 GB or more free.
- [ ] `awk '/^MemAvailable/{print int($2/1024)}' /proc/meminfo` is not below `<MIN_AVAIL_MB>`.
- [ ] `ls /usr/sbin/policy-rc.d` does not exist (there and without the `# hub-build` mark: somebody else's, stop).
- [ ] **Simulate as in A.2 again: the `upgrades` list must be empty** (there may be new versions overnight). Not empty: stop.
- [ ] No deployment or test is starting or stopping containers.
- [ ] `sudo git -C <REPO_DIR> rev-parse HEAD` is the reviewed commit and `sudo git -C <REPO_DIR> status --porcelain` prints nothing.
- [ ] The tailnet's rules were changed on day one after `tailnet-acl.md` (A.3).

A second remote path is not needed to start (the user is on site), but it **must have been tried and work before the user leaves**; if it does not, the
VM is shut down and its autostart removed (as in section 5). **The guard is not undone and stays enabled** (when it was `confirm`ed and `status` shows
the table).

## 1. Install libvirt

**What it changes:** new packages and services (libvirtd, virtlogd and others, started at boot by default); the groups `libvirt` and `kvm`; libvirtd adds
chains or tables named `libvirt` or `LIBVIRT*`; starting a virtual network turns on `ip_forward`, makes a bridge and starts a dnsmasq.
`host-guard.sh undo` **does not take this step back**.

1.1 **[sudo]** Write down the present state:

```sh
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/1-before
lsmod | grep -c '^br_netfilter'
sudo iptables -S FORWARD | head -1
sysctl net.ipv4.ip_forward
getent hosts <DNS_TEST_NAME>
```
Note the last four.

1.2 **[sudo]** Simulate (`dnsmasq-base` is named: some releases do not install it, and the hub network then does not start):

```sh
apt-get install -s --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils dnsmasq-base | sudo tee /root/hub-snap/apt-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-install /root/hub-snap/apt-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py upgrades /root/hub-snap/apt-plan.txt
sudo <REPO_DIR>/deploy/hub/apt-plan.py new /root/hub-snap/apt-plan.txt | sudo tee /root/hub-snap/apt-new.txt
sudo test -s /root/hub-snap/apt-new.txt && echo LIST-OK
```
Expect: the first two print nothing; `apt-new.txt` holds every newly installed package; `LIST-OK` at the end. Else stop.

1.3 **[sudo]** No service starts by itself during the installation:

```sh
test ! -e /usr/sbin/policy-rc.d && printf '#!/bin/sh\n# hub-build\nexit 101\n' | sudo tee /usr/sbin/policy-rc.d >/dev/null && sudo chmod 755 /usr/sbin/policy-rc.d
grep -c '# hub-build' /usr/sbin/policy-rc.d
```
Expect: `1`. Otherwise (the file was there before): stop, **do not overwrite or delete it**.

1.4 **[sudo]** Install, and remove that file at once:

```sh
sudo env NEEDRESTART_MODE=l apt-get install --no-install-recommends qemu-system-x86 qemu-utils libvirt-daemon-system libvirt-clients virtinst nftables cloud-image-utils dnsmasq-base
grep -q '# hub-build' /usr/sbin/policy-rc.d && sudo rm /usr/sbin/policy-rc.d
ls /usr/sbin/policy-rc.d
```
Expect: installed; the last line says it does not exist. A failed installation: remove the file first, then stop.
(`policy-rc.d` does not stop needrestart, hence `NEEDRESTART_MODE=l`; 1.6 compares when the containers started.)

1.5 **[sudo]** Turn off the autostart of the `default` network before libvirtd starts:

```sh
sudo rm -f /etc/libvirt/qemu/networks/autostart/default.xml
systemctl list-unit-files 'virtnetworkd*' 'libvirtd*'
sudo systemctl start libvirtd
sudo virsh net-list --all
```
Expect: there is `libvirtd.service` (only split `virt*d` units: stop); `default` is `inactive`, autostart `no`. If `active`:
`sudo virsh net-destroy default && sudo virsh net-autostart default --disable`.

1.6 **[sudo]** Compare and check:

```sh
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/1-after
sudo diff -ru /root/hub-snap/1-before /root/hub-snap/1-after
lsmod | grep -c '^br_netfilter'
sudo iptables -S FORWARD | head -1
sysctl net.ipv4.ip_forward
getent hosts <DNS_TEST_NAME>
for f in /boot/initrd.img-*; do sudo lsinitramfs "$f" >/dev/null && echo "OK $f" || echo "BROKEN $f"; done
sudo test -s /root/hub-snap/apt-new.txt && apt-get -s remove $(sudo cat /root/hub-snap/apt-new.txt) | sudo tee /root/hub-snap/remove-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-remove /root/hub-snap/remove-plan.txt /root/hub-snap/apt-new.txt
<GPU_CHECK>
<HEALTHCHECK>
```
The only differences expected: the new packages, libvirt's chains or tables, the `kvm` modules and group, the stopped `default` network, new enabled units
(note them, section 5 needs them). `containers`, `container-starts`, `listening` (ports open to outside) and `sysctl` must not differ; a difference must be
explained by its source, not waved through.
Stop: `br_netfilter` went from 0 to 1 (bridged traffic would pass iptables and could touch the containers); the FORWARD policy or `ip_forward` changed;
the name still does not resolve after a minute; any `BROKEN` (**no reboot**); `check-remove` prints something (the rollback would take something else
apart); graphics card or health check failed.

1.7 **[sudo]** Empty the group `libvirt` (the package adds everyone in `sudo`; its members control the system's virtual machines without a password,
which equals root). Keep only those the user says to keep:

```sh
getent group libvirt
for u in $(getent group libvirt | cut -d: -f4 | tr , ' '); do sudo gpasswd -d "$u" libvirt; done
getent group libvirt
```
Expect: the last field of the last line is empty. Open sessions must log in again for it to count. The group `kvm` is only noted.
An account that is still in the group `docker` equals root anyway; taking it out of `libvirt` only opens no second way, **it does not isolate it**.

**Rollback of section 1** (**do the rollbacks of sections 3 and 2 first**; item by item; **never load a saved rule set back**; **no `autoremove`**):

```sh
for u in libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket libvirtd.service libvirt-guests.service virtlogd.socket virtlockd.socket; do sudo systemctl disable --now "$u"; done
sudo test -s /root/hub-snap/apt-new.txt && apt-get -s remove $(sudo cat /root/hub-snap/apt-new.txt) | sudo tee /root/hub-snap/remove-plan.txt >/dev/null
sudo <REPO_DIR>/deploy/hub/apt-plan.py check-remove /root/hub-snap/remove-plan.txt /root/hub-snap/apt-new.txt
sudo test -s /root/hub-snap/apt-new.txt && sudo apt-get remove $(sudo cat /root/hub-snap/apt-new.txt)
```
- Units are stopped one at a time; an error for one that does not exist is fine.
- `check-remove` prints anything: stop, remove nothing. The last line takes **neither `-y` nor `--purge`**; if apt's list differs from `apt-new.txt`,
  answer n.
- Upgraded packages are not downgraded.
- sysctl: set back, one by one, what differs from `1-before/sysctl`: `sudo sysctl -w <name>=<old value>`.
- Rules: delete only what the diff shows as added and named `libvirt`/`LIBVIRT`. nft tables: `sudo nft delete table <family> <name>`. iptables: `-D` the
  jump first, then `-F` and `-X` the chain.
- Then `host-snapshot.sh` again, compare with `1-before`, run `<HEALTHCHECK>`.

## 2. The VM's network and the host's guard

2.1 **[sudo]** Make the hub's own network only:

```sh
sudo install -d -m 0755 /etc/hub-host
sudo <REPO_DIR>/deploy/hub/net-render.py <HUB_NET> /etc/hub-host/libvirt-network.xml
sudo virsh net-define /etc/hub-host/libvirt-network.xml
sudo virsh net-autostart hub
sudo virsh net-start hub
sudo virsh net-list --all
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/2-net
sudo diff -ru /root/hub-snap/1-after /root/hub-snap/2-net
<HEALTHCHECK>
```
Also compare with the container engine's list of networks (`sudo docker network ls`, `inspect` each for its range): a network that is not up is not in
the routing table.
Expect: `net-render.py` prints nothing (a message: take another `<HUB_NET>`); `hub` is `active`, autostart `yes`; `default` still `inactive`, `no`; the
only differences are the hub bridge, its address and route, libvirt's rules, dnsmasq and `ip_forward`. This is the first time libvirt really writes rules:
the health check must pass.

2.2 **[sudo]** Put the guard in place (owned by root: the timed undo runs this script as root) and fill in the `resolver`:

```sh
sudo install -m 0755 <REPO_DIR>/deploy/hub/host-guard.sh /etc/hub-host/host-guard.sh
sudo install -m 0644 <REPO_DIR>/deploy/hub/nftables-host.nft /etc/hub-host/nftables-host.nft
sudo sed -i 's/198\.51\.100\.53/<RESOLVER>/' /etc/hub-host/nftables-host.nft
sudo nft -c -f /etc/hub-host/nftables-host.nft
systemctl is-enabled hub-host-guard.service
```
Fill `lan` and `containers` of `nftables-host.nft` with the real ranges (a range outside the private ones must be filled in, or it is not blocked).
If a container range lies inside the home network's rule, put it into `containers` **and narrow `lan` so that it does not cover it**; else the counter
goes up on `lan` and the container item of 3.6 fails for nothing.
Expect: `nft -c` prints nothing (an error: stop); the last line is `not-found` or `disabled` (`enabled`: stop).

2.3 **[sudo]** Apply and confirm (apply early enough that the 10-minute undo falls before the stop time):

```sh
sudo /etc/hub-host/host-guard.sh apply
systemctl list-timers hub-guard-undo.timer
```
Expect: `loaded. It is removed again in 10 minutes unless you run: ...`, and the timer in the list. `refused:` or `could not schedule`: nothing was
loaded; if unclear, stop.
In a **second** SSH connection check that you still get in, run `<HEALTHCHECK>`. Only when all is well:

```sh
sudo /etc/hub-host/host-guard.sh confirm
sudo /etc/hub-host/host-guard.sh status
```
Expect: `confirmed`, and `status` **shows the table `hub_vm_guard`** (must be read), no undo waiting. `too late`: it was removed, find out why. `UNDO
FAILED`: at the console `sudo nft delete table inet hub_vm_guard`, stop. Any check fails: do not confirm, `undo`, stop.

2.4 **[sudo]** Only after `confirm`: load it at boot, and let libvirtd not start without it:

```sh
sudo install -m 0644 <REPO_DIR>/deploy/hub/hub-host-guard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable hub-host-guard.service
sudo systemctl start hub-host-guard.service
sudo install -d /etc/systemd/system/libvirtd.service.d
sudo install -m 0644 <REPO_DIR>/deploy/hub/libvirtd-after-guard.conf /etc/systemd/system/libvirtd.service.d/after-guard.conf
sudo systemctl daemon-reload
systemctl show libvirtd -p Requires -p After | tr ' ' '\n' | grep hub-host-guard
sudo /etc/hub-host/host-guard.sh status
```
Expect: `grep` prints **two lines** (one for `Requires`, one for `After`); the table is there. **Do not** enable the distribution's `nftables.service` (it
flushes every rule).
Note: from now on `systemctl stop hub-host-guard` stops libvirtd too, but **the VM does not stop with it**; shut the VM down first.
**Warning: never `restart hub-host-guard` while the VM runs**: it deletes the table and loads it again, the VM has no host guard in between, and
libvirtd restarts as well. Reload the rules with `sudo nft -f /etc/hub-host/nftables-host.nft` only (delete and make in one transaction).

2.5 **The test that must pass: without the table libvirtd does not start** (socket activation included). **Failed, or not tested: no VM is built.** The
commands' behaviour is from memory; what happens on the day counts.
Why it can be done on the real host: the worst state is no table, libvirtd unable to start, the hub network up with no VM at all. Then nothing needs
blocking, the existing services are not affected, and at a reboot the boot unit loads the table again.

Before (all must hold): the user is on site; `sudo virsh list --all` is empty; `host-guard.sh status` shows the table and no undo waiting;
`hub-host-guard` is enabled; the drop-in is installed; `<HEALTHCHECK>` is fine.
Take the picture to compare with first: `sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/2-guard-before`.

1. The safety net (if it cannot be scheduled, do not test):
   `sudo systemd-run --unit=hub-guard-test-restore --on-active=10min /usr/sbin/nft -f /etc/hub-host/nftables-host.nft`
2. **Before stopping** note `systemctl show libvirtd.service -p ExecMainStartTimestampMonotonic` (below `<MAIN_START>`).
   `sudo systemctl stop libvirtd.service`, leaving the sockets (systemctl warns that they can still wake it: expected).
   `systemctl is-active libvirtd.service libvirtd.socket`: the service is not active, the socket is. Look at `ip link show virbr-hub` and
   `pgrep -a dnsmasq` (only note whether they stay).
3. `sudo nft delete table inet hub_vm_guard`; `sudo /etc/hub-host/host-guard.sh status` says `not loaded`. `hub-host-guard` still shows active, which is
   the case under test.
4. Woken through the socket: note the time (`date '+%F %T'`, `<TIME_OF_STEP_4>`), check once more that the table is gone, then
   `sudo timeout 30 virsh list; echo $?`. Nobody typed a start in this step: a start attempt in the journal proves it came through the socket.
5. **First** `sudo systemctl reset-failed libvirtd.service` (else `start` is refused by the start limit and the check before the start does not even run).
   Note the time again (`<TIME_OF_STEP_5>`), check that the table is gone, then `sudo systemctl start libvirtd.service; echo $?`.

Steps 4 and 5 count as held back **each** only when all of the following hold; one that does not means failed:
- (a) the exit code is not 0 (a time-out of step 4 counts); `systemctl is-active libvirtd.service` is not active; `pgrep -x libvirtd` prints nothing.
- (b) `sudo journalctl -u libvirtd.service --since '<THE_TIME_OF_THIS_STEP>'`: the nft of ExecStartPre says it cannot find that table, and there is no
  start message of libvirtd itself. `Starting…` is systemd's attempt, which step 4 is expected to show; only `Started…` or a message of libvirtd itself
  means it came up (inferred, not tested).
- (c) the main program never started: `systemctl show libvirtd.service -p ExecMainStartTimestampMonotonic` is **not larger** than `<MAIN_START>` (equal
  or 0 both mean it never started, equality is not asked for). By systemd's source code the next start attempt clears this value to 0, so (c) cannot
  stand alone: it counts only together with (a) and (b) (read in the source, not tested).

`systemctl show libvirtd.service -p Result` and `systemctl show libvirtd.socket -p Result` are only noted, they decide nothing (which one a retry up to
the limit ends in depends on timing).

6. Closing, **run it wherever you stopped**:
   ```sh
   sudo nft -f /etc/hub-host/nftables-host.nft
   sudo /etc/hub-host/host-guard.sh status     # the table is there
   sudo systemctl stop libvirtd.service                                              # stop first: its own retry may have started it once the table was back, and the sockets then fail
   sudo systemctl reset-failed libvirtd.service libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket
   sudo systemctl start libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket     # sockets first
   sudo systemctl start libvirtd.service                                             # the service after
   sudo systemctl stop hub-guard-test-restore.timer
   systemctl list-timers hub-guard-test-restore.timer                                # gone
   ```
7. Acceptance: `sudo virsh net-list --all` works, `hub` active, `default` inactive; the table is there (counters at zero is normal); `systemctl --failed`
   shows 0; `host-snapshot.sh /root/hub-snap/2-guard-after` equals `2-guard-before` (counters are not recorded); `<HEALTHCHECK>` is fine.

**Passed** = 4 and 5 both held back for the right reason, and 6 and 7 restored everything. When any step's output differs from what is expected, stop and
restore with step 6.
**Not passed:** finish 6, then section 5 (mask everything, keep the guard, **do not remove libvirt**). If there is time (before the latest time of the
third reboot), reboot once after masking and check "basics" + h, to see the host comes up in the disabled state; if not, no reboot. Whether to remove
libvirt is the user's decision, within 7 days and before the user next leaves.
A guard unit that fails to load at boot results in no table, which this test covers. What is really untested is the `Requires=` dependency itself
(**untested**; check with `systemctl show` that it exists); the order at boot is checked by item b of the third reboot.
(If the last review judges this test unsafe after all: no libvirt that day, and day two is not done.)

**Rollback of section 2** (the order is fixed: with the drop-in installed, once the table is gone libvirtd does not start and `virsh` cannot be used, so
what needs `virsh` comes first):

With `hub-vm-forward` installed, remove it first as the rollback in 3.7 says.

1. With a VM: `sudo virsh shutdown hub`, go on **only when `sudo virsh list --all` shows `shut off`**; `sudo virsh autostart --disable hub`.
2. `sudo rm /etc/systemd/system/libvirtd.service.d/after-guard.conf && sudo systemctl daemon-reload`
3. `sudo virsh net-destroy hub; sudo virsh net-undefine hub`
4. `sudo systemctl disable hub-host-guard.service` (**disable the boot unit first**)
5. `sudo /etc/hub-host/host-guard.sh undo`, then `sudo rm /etc/systemd/system/hub-host-guard.service && sudo systemctl daemon-reload`

## 3. Build the VM and install its system

3.1 **[sudo]** Download the image and check it:

```sh
sudo curl -fsSLo /var/lib/libvirt/images/base.img <IMAGE_URL>
echo "<IMAGE_SHA256>  /var/lib/libvirt/images/base.img" | sudo sha256sum -c
```
Expect: `OK`. Else delete the file, stop.

3.2 **[sudo]** The disk, and a key used only during the build:

```sh
sudo qemu-img convert -O qcow2 /var/lib/libvirt/images/base.img /var/lib/libvirt/images/hub.qcow2
sudo qemu-img resize /var/lib/libvirt/images/hub.qcow2 20G
sudo ssh-keygen -t ed25519 -N '' -f /root/hub-snap/build-key
sudo cat /root/hub-snap/build-key.pub
```

3.3 **[sudo]** Write `/root/hub-snap/user-data`:

```yaml
#cloud-config
users:
  - name: hub-operator
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    ssh_authorized_keys:
      - <OPERATOR_PUBKEY>
      - <BUILD_PUBKEY>
ssh_pwauth: false
bootcmd:
  - systemctl disable --now systemd-resolved || true
  - rm -f /etc/resolv.conf
  - printf 'nameserver <RESOLVER>\noptions timeout:2 attempts:2\n' > /etc/resolv.conf
```

3.4 **[sudo]** Create the VM:

```sh
sudo virt-install --name hub --vcpus 2 --memory 2048 --import \
  --disk /var/lib/libvirt/images/hub.qcow2,bus=virtio --network network=hub,model=virtio \
  --osinfo detect=on,require=off --graphics none --sound none --memballoon none --noautoconsole \
  --cloud-init user-data=/root/hub-snap/user-data
sudo virsh dumpxml hub | grep -cE '<(filesystem|hostdev|graphics)'
sudo virsh dumpxml hub | grep -c '<channel'
sudo virsh net-dhcp-leases hub
```
Expect: created; the first number `0`. `channel` not `0`:
`sudo virsh dumpxml hub | sed '/<channel/,/<\/channel>/d' | sudo tee /root/hub-snap/hub.xml >/dev/null && sudo virsh define /root/hub-snap/hub.xml`.
The lease list may be empty right after creation, **wait up to a minute**; note the address as `<VM_ADDR>`.

3.5 **[sudo]** Let the existing services go first at busy times:

```sh
stat -fc %T /sys/fs/cgroup
sudo virsh dumpxml hub | grep -E '<(memory|currentMemory|vcpu)'
sudo systemctl set-property machine.slice CPUWeight=<CPU_WEIGHT>
sudo virsh schedinfo hub --set cpu_shares=<CPU_WEIGHT> --live --config
cat /sys/fs/cgroup/machine.slice/cpu.weight /sys/fs/cgroup/system.slice/cpu.weight
systemd-cgls /machine.slice
```
Expect: `cgroup2fs` (else stop); memory and currentMemory equal, vcpu 2; the first weight is `<CPU_WEIGHT>`, the second (usually 100) is larger; the hub's
qemu is under `machine.slice`. If the existing containers are not under `system.slice`, compare with the level they are really in. (The VM's own value
alone does not compare with another slice.) Back: `sudo systemctl revert machine.slice`.

3.6 **[sudo]** **The host's guard is tested alone** (the VM just started, its own firewall not yet loaded). The VM has no protection of its own now:
**install no hub program, put no key on it, and do this in one go.**

`<FILLED_DIR>/nftables-vm.conf` is a copy with every `define` filled in on the host beforehand. Put the script and the files used later into the VM at once (no key among them), compare their hashes, and open a second terminal on the host for the counters:

```sh
sudo sha256sum <REPO_DIR>/deploy/hub/vm-reach.sh <FILLED_DIR>/nftables-vm.conf <REPO_DIR>/deploy/hub/00-hub.conf <REPO_DIR>/deploy/hub/ssh-after-tailnet.conf
sudo scp -i /root/hub-snap/build-key <REPO_DIR>/deploy/hub/vm-reach.sh <FILLED_DIR>/nftables-vm.conf <REPO_DIR>/deploy/hub/00-hub.conf <REPO_DIR>/deploy/hub/ssh-after-tailnet.conf hub-operator@<VM_ADDR>:
sudo ssh -i /root/hub-snap/build-key hub-operator@<VM_ADDR>          # the build connection
sha256sum vm-reach.sh nftables-vm.conf 00-hub.conf ssh-after-tailnet.conf    # in the VM (on the build connection)
```

The targets, **one at a time** (the host itself is `<HUB_NET>.1`, port 22):

| Target | The counter that must go up |
|---|---|
| `<HUB_NET>.1` 22 | input chain `tcp dport 22` |
| `<LAN_HOST>` `<PORT>` | forward chain `daddr $lan` |
| `<CONTAINER_ADDR>` `<PORT>` | forward chain `daddr $containers` |
| `<TAILNET_ADDR>` `<PORT>` | forward chain `daddr $tailnet` |
| `<OTHER_RESOLVER>` 53 | forward chain `tcp dport { 53, 853 }` |

For each target:
1. A target the host can reach is connected from the host first, to show it is alive: `timeout 5 bash -c '</dev/tcp/<ADDRESS>/<PORT>' && echo ALIVE`.
   If it cannot, take one that is known to be open; where that is not possible, write "counter only".
2. Host: `sudo nft list table inet hub_vm_guard`, note the number of that rule.
3. VM: `./vm-reach.sh <ADDRESS> <PORT>`.
4. Host: read that rule again.

It passes only with `OK ... timed out` **and** that rule's counter gone up this time. Connected, refused or another error is `FAIL`; a counter that did
not go up means failed, time-out or not. Any one failed: `sudo virsh shutdown hub`, stop.

3.7 The VM connects out (in the VM):

```sh
getent hosts deb.debian.org && timeout 10 bash -c '</dev/tcp/deb.debian.org/443' && echo OUT-OK
```
Expect: `OUT-OK`. If not and on the host `sudo iptables -S FORWARD | head -1` is `-P FORWARD DROP`: the container engine blocks it. **[sudo]** Install the
prepared boot unit on the host (two rules in `DOCKER-USER` only; the engine's policy and chains are untouched, and `hub_vm_guard`'s drops still come
first):

```sh
sudo install -m 0755 <REPO_DIR>/deploy/hub/hub-vm-forward.sh /etc/hub-host/
sudo install -d /usr/local/lib/systemd/system
sudo install -m 0644 <REPO_DIR>/deploy/hub/hub-vm-forward.service /usr/local/lib/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now hub-vm-forward.service
sudo /etc/hub-host/hub-vm-forward.sh status
<HEALTHCHECK>
```
Expect: two times `present`, and `OUT-OK` when the VM tries again. Back: `sudo systemctl disable --now hub-vm-forward.service && sudo rm
/usr/local/lib/systemd/system/hub-vm-forward.service && sudo systemctl daemon-reload`.

3.8 In the VM. **Where to type: up to the firewall on the build connection; from the line that loads the firewall until the user's SSH of 3.9 works, everything on `virsh console`.**

First set the console password and **really log in at the console once**, and only then load the firewall (a dropped build connection with no password
would leave no way into the VM):

```sh
sudo passwd hub-operator        # in the VM (build connection); the user types it in person; it goes into no file, command line or record
```
In a second host terminal: `sudo virsh console hub`, log in with that password, then `exit` and `Ctrl+]` to leave the console. Cannot log in: stop, do not
load the firewall.

(On the build connection.) **Before** the firewall, install Tailscale's package by the official "add the repository by hand" steps, **not by a one-line
script that downloads and runs**; install only, no `up`. Then switch its apt source off (it cannot be reached behind the firewall, and `apt-get update`
would fail on it) and see that `apt-get update` has no error without it:

```sh
tailscale version
sudo mv /etc/apt/sources.list.d/tailscale.list /etc/apt/sources.list.d/tailscale.list.disabled
sudo apt-get update
```
(The source file's name is from memory; if it is another, find it with `grep -rl tailscale /etc/apt/sources.list.d/`. Tailscale in the VM therefore does
not update by itself: how it is updated is to be settled before the launch, see the launch checklist.)

Then the VM's own firewall (`nftables-vm.conf` is the one put there in 3.6 with every `define` filled in; **never load this file on the host**).

**Move to the console now:** on the host `sudo virsh console hub`, log in with that password, and type what follows there. **The build connection is
expected to hang the moment the firewall is loaded; that is no reason to stop** (the VM tracked no connection before, so the old one's packets count as
new and are dropped; if it does not hang, fine).

```sh
hostname    # must be the VM
command -v nft || { sudo apt-get update && sudo apt-get -y install nftables; }
sudo nft -c -f nftables-vm.conf && sudo install -m 0644 nftables-vm.conf /etc/nftables.conf && sudo systemctl enable --now nftables
```
Run `vm-reach.sh` again over the table of 3.6 (every one `OK`; now the VM's own firewall blocks, the host's counters do not move). What is allowed must connect (take the port the apt source really uses, usually 80; **the main proof is that the `apt-get update` right after
succeeds**):

```sh
timeout 10 bash -c '</dev/tcp/<MIRROR_HOST>/80' && echo OUT-OK
```
Then:

```sh
sudo apt-get update && sudo apt-get -y upgrade && sudo apt-get -y install unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
sudo unattended-upgrade --dry-run
sudo groupadd --system hub-svc && sudo groupadd --system hub-proxy
for u in hub-web hub-worker hub-appender hub-admin hub-backup hub-ship; do sudo useradd --system --user-group --no-create-home --shell /usr/sbin/nologin $u; done
sudo useradd --system --shell /bin/sh --home-dir /var/lib/hub-recordread --create-home --groups hub-ship hub-recordread
sudo passwd -l hub-recordread
sudo chown root:root /var/lib/hub-recordread && sudo chmod 755 /var/lib/hub-recordread
getent passwd hub-web hub-worker hub-appender hub-admin hub-backup hub-ship hub-recordread
```
Expect: the dry run of the automatic updates has no connection error; all seven users are there, and all but `hub-recordread` (`/bin/sh`) have `nologin`.

3.9 In the VM: tailnet and sshd (`ssh.service` only). The package was installed in 3.8; only `up` here. **All of this step is typed on the console** (copy the login address into a browser by hand):

```sh
sudo tailscale up --advertise-tags=tag:hub-vm --ssh=false --accept-dns=false
tailscale ip -4
```
**The user** opens the login address and approves. (Without `--accept-dns=false` it rewrites `resolv.conf`.)

**The line of the block below that takes `hub-approve@…` out: do not run it when the approving phone is already set up**; use
`sudo sed -i 's/100\.64\.0\.40/<PHONE_ADDR>/' 00-hub.conf` instead.

```sh
tailscale ip -4
sudo sed -i 's/100\.64\.0\.10/<VM_TAILNET_ADDR>/; s/100\.64\.0\.20/<OPERATOR_TAILNET_ADDR>/; s/100\.64\.0\.30/<RESTORE_TAILNET_ADDR>/' 00-hub.conf
sudo sed -i 's/ hub-approve@100\.64\.0\.40//' 00-hub.conf
sudo install -m 0644 00-hub.conf /etc/ssh/sshd_config.d/00-hub.conf
sudo install -d /etc/systemd/system/ssh.service.d && sudo install -m 0644 ssh-after-tailnet.conf /etc/systemd/system/ssh.service.d/
sudo sshd -t && sudo systemctl daemon-reload
sudo systemctl disable --now ssh.socket
sudo systemctl enable ssh.service && sudo systemctl restart ssh.service
sudo ss -tlnp | grep ':22 '
tailscale status
```
(See that `tailscale ip -4` gives an address before sshd is changed: without it sshd does not start. While there is no restore machine, take
`hub-recordread@...` out of `AllowUsers` first. `hub-approve@100.64.0.40` is the phone that approves: see the sentence before the block.)
Expect: port 22 on `<VM_TAILNET_ADDR>` only; the user's SSH from their own device works. If it does not: `sudo virsh console hub` on the host.
**Reboot the VM once more** (`sudo reboot`); after it the user can still SSH, `ss` shows the same, `tailscale status` is fine. Record it in item A5 of the
launch checklist.

3.10 Wrap up (the "in the VM" commands are run from the SSH connection **of the user's own device**: the build connection is gone since the firewall was
loaded):

```sh
# in the VM
sed -i '/<LAST_FIELD_OF_BUILD_PUBKEY>/d' ~/.ssh/authorized_keys
sudo sed -i 's/NOPASSWD:ALL/ALL/' /etc/sudoers.d/90-cloud-init-users
# on the host
sudo shred -u /root/hub-snap/build-key /root/hub-snap/build-key.pub /root/hub-snap/user-data
sudo virsh autostart hub
sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/3-after
<HEALTHCHECK>
```
Expect: `hub` is set to autostart; against `2-net` only the VM itself and its rules are new.

**Rollback of section 3** (**only during the build**; once the VM holds data `--remove-all-storage` must not be used):

```sh
sudo virsh destroy hub; sudo virsh undefine hub --remove-all-storage; sudo rm -f /var/lib/libvirt/images/base.img
sudo shred -u /root/hub-snap/build-key /root/hub-snap/build-key.pub /root/hub-snap/user-data    # if still there
sudo systemctl disable --now hub-vm-forward.service; sudo rm -f /usr/local/lib/systemd/system/hub-vm-forward.service; sudo systemctl daemon-reload    # if installed
sudo systemctl revert machine.slice
```
Then remove the machine in Tailscale's admin console.

## 4. Third reboot and acceptance (the user on site; times as in the table)

Before the reboot: `sudo <REPO_DIR>/deploy/hub/host-snapshot.sh /root/hub-snap/reboot3-before`. After it:

**Basics:** the same kernel as before; `ls -l /dev/kvm`; `<GPU_CHECK>`; the key containers all Up, and the list of containers the same as before
(`host-snapshot.sh /root/hub-snap/reboot3-after`, then `sudo diff /root/hub-snap/reboot3-before/containers /root/hub-snap/reboot3-after/containers`); the
existing services' production and test addresses answer 200; the outbound containers are Up; `systemctl --failed` shows 0; no new alerts.

| | Item | How |
|---|---|---|
| a | the guard's table is there | `sudo nft list table inet hub_vm_guard`: a forward and an input chain, every rule names the VM's bridge |
| b | the guard came up first | `systemctl show hub-host-guard -p ActiveState -p Result` (active, success); `systemctl show libvirtd -p Requires -p After` both hold it; the guard's `ActiveEnterTimestampMonotonic` (`systemctl show hub-host-guard -p ActiveEnterTimestampMonotonic`) must be earlier (smaller) than libvirtd's `InactiveExitTimestampMonotonic` (`systemctl show libvirtd -p InactiveExitTimestampMonotonic`); the displayed time is to the second only and cannot tell which came first |
| c | networks | `sudo virsh net-list --all`: `default` inactive, autostart no; `hub` active, autostart yes |
| d | the VM came up by itself | `sudo virsh list --all` running, `sudo virsh dominfo hub` autostart enable; the user's device gets in by SSH; `uptime -s` in the VM is just now |
| e | the VM cannot reach what it must not | in the VM `vm-reach.sh` over the table of 3.6 (the gateway and container networks included): only a time-out counts, all `OK` (only the time-out is asked here: the counters prove something in 3.6 alone, before the VM's own firewall was loaded) |
| f | the VM's way out is still there | what is allowed connects (a target listed in `nftables-vm.conf`, e.g. `<MIRROR_HOST>` 80 (the port the apt source really uses); do not test with a name outside the lists), what is not does not (e.g. a public port not in any list); with `hub-vm-forward` installed, `sudo /etc/hub-host/hub-vm-forward.sh status` shows both `present` (it came back by itself) |
| g | the second remote path | one real connection over a phone's mobile network; once more before leaving |
| h | the existing services go out | `<OUTBOUND_CHECK>` succeeds, production addresses answer 200, the outbound containers are Up |

VM built: basics and a to h. Any one failed: `sudo virsh shutdown hub`, `sudo virsh autostart --disable hub`, then by the table of when to stop.
a only shows the rules exist and e cannot tell whether the host or the VM blocked, so the separate test of 3.6 cannot be left out.

**Look at the test of 2.5 first:** not passed or not tested: always section 5 (mask everything); reboot if there is time and check only "basics" + h.
**Test passed but the VM is not finished in time:** VM off, no autostart. libvirt installed and the reboot still fits before the latest time: do the third
reboot with it enabled and check basics plus a, b, c, h. **Past the latest time: no reboot, section 5.**

## 5. Third reboot put off: disable, keep, enable another day

The aim: at the host's next boot (a power cut too) nothing untested runs for the first time. **The VM, its disk and the packages stay**; this section and
the rollbacks of sections 1 to 3 are different things, do not mix them.

The order is fixed. The `virsh` commands must be done before libvirtd is stopped (a `virsh` afterwards wakes it through its socket):

```sh
sudo virsh shutdown hub; sudo virsh list --all                 # until shut off
sudo virsh autostart --disable hub
sudo virsh net-destroy hub; sudo virsh net-autostart --disable hub
sudo systemctl disable --now hub-vm-forward.service            # if installed; ExecStop removes the two DOCKER-USER rules
sudo /etc/hub-host/hub-vm-forward.sh status                    # both must be absent (removed, not kept)
comm -13 <(sudo sort /root/hub-snap/1-before/enabled-units) <(sudo sort /root/hub-snap/1-after/enabled-units)
```
The last line lists the enabled units the installation brought. Mask those that belong to libvirt or qemu; find out first about any other. Add libvirtd's
service and all its sockets, the service and sockets of virtlogd and virtlockd, libvirt-guests (if there), units shipped by the qemu packages and
`hub-vm-forward.service`, one by one (**sockets before services**, else one may be woken in between):

```sh
sudo systemctl stop <UNIT>; sudo systemctl mask <UNIT>
```
`mask`, not only `disable`: `disable` does not stop socket activation, and a package update may enable a unit again.

`hub-host-guard` stays enabled, the one exception, **on condition** that it was `confirm`ed that day and `status` shows the table. Not confirmed or
undone: `disable` it too. Why: it limits only the VM's bridge and does not affect the existing services; if the VM did start it is still guarded.

Check (without `virsh`):

```sh
systemctl is-enabled <EACH_UNIT>          # all masked
systemctl is-active <EACH_UNIT>           # all inactive
sudo nft list table inet hub_vm_guard    # as the exception above says
ip link show virbr-hub                   # does not exist
<HEALTHCHECK>
```

**The risk that stays:** with libvirt installed and no reboot tried since, a power cut is the first one, so make the check up soon. Deadline: before the
user next leaves, **at most 7 days**; if it cannot be done the user decides whether libvirt is removed by the rollback of section 1; it is not left
open-ended.

**Acceptance on another day** (the user on site). **While the test of 2.5 has not passed nothing may be enabled**: before the deadline either remove
libvirt, or the user decides to keep it masked and sets the next date. If it passed, in this order, with `<HEALTHCHECK>` after each step:

```sh
sudo systemctl unmask <EVERY_UNIT_MASKED>
sudo systemctl enable --now hub-host-guard.service      # if it was disabled above
sudo /etc/hub-host/host-guard.sh status                 # the table is there
sudo systemctl start libvirtd.socket libvirtd-ro.socket libvirtd-admin.socket
sudo systemctl start libvirtd.service                   # after unmask its enabled state is still there, start is enough
sudo virsh net-list --all                               # default still inactive
sudo virsh net-autostart hub && sudo virsh net-start hub
sudo systemctl enable --now hub-vm-forward.service      # if it had been installed (it was disabled)
sudo virsh autostart hub && sudo virsh start hub
```
When all is up, **a reboot is required**, followed by every item of section 4.

## 6. Later: updating Tailscale in the VM (not one line of the VM's firewall changes)

Its apt source is off in the VM, so it does not update by itself. Do it **every month** with the address lists, and **at once on a security notice of
Tailscale** (subscribe to them). **First see that `sudo virsh console hub` logs in, and do it only while the user can get to the host**: the update
restarts `tailscaled` and SSH drops for a moment. It must have been done once before the launch (launch checklist E15).

On a Linux machine that already has Tailscale's official package source and has **the VM's architecture** (`dpkg --print-architecture` is the same on both; apt checks the signature).
There and on the user's device, **take a new, empty folder each time and delete it afterwards**, or next month `tailscale_*.deb` matches the old file too:

```sh
mkdir <DOWNLOAD_DIR> && cd <DOWNLOAD_DIR>
sudo apt-get update
apt-get download tailscale
sha256sum tailscale_*.deb
```
On the user's device, fetch it from that machine, compare the hash, then send it into the VM:

```sh
mkdir tailscale-update && cd tailscale-update
scp <DOWNLOAD_HOST>:'<DOWNLOAD_DIR>/tailscale_*.deb' .
shasum -a 256 tailscale_*.deb
scp tailscale_*.deb hub-operator@<VM_TAILNET_ADDR>:
```
The install line is typed **on the console** (`sudo virsh console hub`), not in an SSH session that goes over Tailscale: that session drops halfway.

```sh
sha256sum tailscale_*.deb
sudo apt-get install ./tailscale_*.deb
tailscale version
rm tailscale_*.deb
```
Expect: the new version, and SSH gets in again. A hash that differs from the download machine's at any step: delete the file, stop. An installation cut off, or SSH does not get in: on the console
`sudo dpkg --configure -a`, then `systemctl status tailscaled`. The monthly routine gets one line that compares
`tailscale version`.

