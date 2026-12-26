#!/bin/sh
# Applies or removes the host's guard for the hub VM (nftables-host.nft). Run on the HOST, as root, between two release batches, and
# with the product manager of the services on the host and the CI/CD role told first (docs/plans/hub-vm-tunnel.md section 3).
#   host-guard.sh apply    schedule an automatic undo (10 minutes), then load the guard (only its own table changes)
#   host-guard.sh confirm  keep the guard: cancel the scheduled undo
#   host-guard.sh undo     delete the guard's own table and nothing else
#   host-guard.sh status   is it loaded, is an undo waiting
# The undo is run by systemd (a transient timer), so it happens also when the SSH session drops or the terminal is closed.
# Keep this file and nftables-host.nft in a root-owned folder (/etc/hub-host): the timer runs this file again as root.
# Enable hub-host-guard.service only AFTER confirm: enabled, it would load the guard again at boot, past the automatic undo.
# After each command check that the host's own services and containers are healthy.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
self="$here/$(basename "$0")"
backups=${HUB_GUARD_BACKUPS:-/var/backups/hub-host-guard}
minutes=${HUB_GUARD_MINUTES:-10}
timer=hub-guard-undo
failed="$backups/UNDO-FAILED"

say() { echo "$*" >&2; }

loaded() {    # stops the script when nft cannot tell
    tables=$(nft list tables) || { say "cannot read the firewall tables (nft list tables failed)"; exit 2; }
    printf '%s\n' "$tables" | grep -qx 'table inet hub_vm_guard'
}

pending() { systemctl is-active --quiet "$timer.timer" || systemctl is-active --quiet "$timer.service"; }

remove() {    # 0 only when the table is seen to be gone
    for try in 1 2 3 4; do
        if tables=$(nft list tables); then
            printf '%s\n' "$tables" | grep -qx 'table inet hub_vm_guard' || return 0
        fi
        [ "$try" = 4 ] && return 1
        nft delete table inet hub_vm_guard || sleep "${HUB_GUARD_RETRY:-5}"
    done
}

case "${1:-}" in
    apply)
        if systemctl is-enabled --quiet hub-host-guard.service 2>/dev/null; then
            say "refused: hub-host-guard.service is enabled, a reboot would load the guard past the automatic undo. Disable it first."
            exit 1
        fi
        if pending; then say "refused: an automatic undo is already waiting. Run confirm or undo first."; exit 1; fi
        if loaded; then say "refused: the guard is already loaded. To change it: shut the VM down, run undo, then apply."; exit 1; fi
        stamp=$(date -u +%Y%m%dT%H%M%SZ)
        mkdir -p "$backups"
        nft list ruleset > "$backups/nft-$stamp.txt"            # for reading afterwards; never loaded back
        if command -v iptables-save >/dev/null 2>&1; then iptables-save > "$backups/iptables-$stamp.txt"; fi
        nft -c -f "$here/nftables-host.nft"
        systemctl reset-failed "$timer.timer" "$timer.service" >/dev/null 2>&1 || true
        if ! systemd-run --unit="$timer" --on-active="${minutes}min" --timer-property=AccuracySec=1s --timer-property=RemainAfterElapse=no \
                /bin/sh "$self" undo || ! pending; then
            say "could not schedule the automatic undo: nothing was loaded"
            exit 1
        fi
        if ! nft -f "$here/nftables-host.nft"; then
            systemctl stop "$timer.timer" || true
            say "loading failed: nothing was loaded"
            exit 1
        fi
        echo "loaded. It is removed again in $minutes minutes unless you run: $self confirm"
        ;;
    confirm)
        if systemctl is-active --quiet "$timer.service"; then say "too late: the automatic undo is running. Wait, then apply again."; exit 1; fi
        if systemctl is-active --quiet "$timer.timer"; then
            systemctl stop "$timer.timer" || { say "could not cancel: the guard will still be removed"; exit 1; }
            if systemctl is-active --quiet "$timer.service" || ! loaded; then say "too late: the guard was removed. Apply again."; exit 1; fi
            echo "confirmed: the guard stays. Now: systemctl enable hub-host-guard.service"
        elif [ -e "$failed" ]; then
            say "the last undo FAILED ($failed): check the table by hand before going on"
            exit 1
        elif loaded; then
            echo "nothing is waiting: the guard is loaded already"
        else
            say "too late, or never applied: the guard is not loaded. Apply again."
            exit 1
        fi
        ;;
    undo)
        if ! remove; then
            mkdir -p "$backups"
            echo "$(date -u +%Y%m%dT%H%M%SZ) the table hub_vm_guard could not be removed" > "$failed"
            say "UNDO FAILED: the table is still there, or nft cannot tell. At the console run: nft delete table inet hub_vm_guard"
            exit 1
        fi
        rm -f "$failed"
        systemctl stop "$timer.timer" >/dev/null 2>&1 || true
        echo "removed: the table hub_vm_guard is not loaded"
        if systemctl is-enabled --quiet hub-host-guard.service 2>/dev/null; then
            say "note: hub-host-guard.service is enabled and would load it again at boot: systemctl disable hub-host-guard.service"
        fi
        ;;
    status)
        if loaded; then nft list table inet hub_vm_guard; else echo "not loaded"; fi
        if pending; then echo "an automatic undo is waiting (systemctl list-timers $timer.timer)"; fi
        if [ -e "$failed" ]; then echo "the last undo FAILED: $failed"; fi
        ;;
    *)
        echo "usage: $0 apply|confirm|undo|status" >&2
        exit 2
        ;;
esac
