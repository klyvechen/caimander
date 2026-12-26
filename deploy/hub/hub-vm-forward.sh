#!/bin/sh
# ONLY FOR THE HOST, and only when the host's FORWARD policy is DROP (a container engine sets it): lets the VM's bridge through the
# chain the engine leaves to its users, DOCKER-USER. The engine's policy and its chains are not changed. hub_vm_guard runs earlier and
# its drops still count.
#   hub-vm-forward.sh add|remove|status
set -eu
bridge=virbr-hub

rule() {    # <-C|-I|-D> <the rest of the rule>
    op=$1
    shift
    iptables "$op" DOCKER-USER "$@"
}
out="-i $bridge -j ACCEPT"
back="-o $bridge -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT"

case "${1:-}" in
    add)
        for r in "$out" "$back"; do rule -C $r 2>/dev/null || rule -I $r; done
        ;;
    remove)
        for r in "$out" "$back"; do
            while rule -C $r 2>/dev/null; do rule -D $r; done
        done
        ;;
    status)
        for r in "$out" "$back"; do
            if rule -C $r 2>/dev/null; then echo "present: $r"; else echo "absent: $r"; fi
        done
        ;;
    *)
        echo "usage: $0 add|remove|status" >&2
        exit 2
        ;;
esac
