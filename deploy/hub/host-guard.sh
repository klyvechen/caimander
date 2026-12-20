#!/bin/sh
# Applies or removes the host's guard for the hub VM (nftables-host.nft). Run on the HOST, as root, between two release batches, and
# with the product manager of the services on the host and the CI/CD role told first (docs/plans/hub-vm-tunnel.md section 3).
#   host-guard.sh apply   save a dated copy of the rules for reading, check the file, load it (only its own table changes)
#   host-guard.sh undo    delete the guard's own table and nothing else
#   host-guard.sh status  show the table
# For a reboot the file is also loaded by hub-host-guard.service from /etc/hub-host/nftables-host.nft (copy it there after a change).
# After each of them check that the host's own services and containers are healthy.
set -eu
here=$(dirname "$0")
case "${1:-}" in
    apply)
        stamp=$(date -u +%Y%m%dT%H%M%SZ)
        mkdir -p /var/backups/hub-host-guard
        nft list ruleset > "/var/backups/hub-host-guard/nft-$stamp.txt"            # for reading afterwards; never loaded back
        if command -v iptables-save >/dev/null 2>&1; then iptables-save > "/var/backups/hub-host-guard/iptables-$stamp.txt"; fi
        nft -c -f "$here/nftables-host.nft"
        nft -f "$here/nftables-host.nft"
        ;;
    undo)
        nft delete table inet hub_vm_guard
        ;;
    status)
        nft list table inet hub_vm_guard
        ;;
    *)
        echo "usage: $0 apply|undo|status" >&2
        exit 2
        ;;
esac
