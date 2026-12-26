#!/bin/sh
# Writes what installing libvirt can change on the HOST into a folder, one file per thing, so two folders can be compared:
#   host-snapshot.sh /root/hub-snap/before ; (the step) ; host-snapshot.sh /root/hub-snap/after ; diff -ru before after
# It only reads. Counters, times and process numbers are left out so that a difference is a real change. Run as root.
# These files are for reading: NEVER load a saved rule set back.
set -eu
out=${1:?usage: host-snapshot.sh <folder>}
if [ -e "$out" ]; then echo "$out exists already: take a new name" >&2; exit 1; fi
umask 077
mkdir -p "$out"

take() {    # <file> <command...>; a missing tool or a failure is written down, not hidden
    file=$out/$1
    shift
    if ! command -v "$1" >/dev/null 2>&1; then echo "not installed: $1" > "$file"; return; fi
    "$@" > "$file" 2>&1 || echo "failed: $*" >> "$file"
}

take links ip -br link
take addresses ip -br addr
take routes ip route
take sysctl sysctl net.ipv4.ip_forward net.ipv4.conf.all.forwarding net.ipv6.conf.all.forwarding \
    net.bridge.bridge-nf-call-iptables net.bridge.bridge-nf-call-ip6tables net.bridge.bridge-nf-call-arptables
take modules sh -c 'lsmod | awk "{print \$1}" | grep -E "^(br_netfilter|bridge|kvm|kvm_intel|kvm_amd)\$" | sort || true'
take nft nft -s list ruleset
take iptables sh -c 'iptables-save | sed -e "/^#/d" -e "s/ *\[[0-9]*:[0-9]*\]//"'
take ip6tables sh -c 'ip6tables-save | sed -e "/^#/d" -e "s/ *\[[0-9]*:[0-9]*\]//"'
take listening sh -c 'ss -Hltnu | awk "{print \$1, \$5}" | sort'
take containers sh -c 'docker ps -a --format "{{.Names}} {{.State}} {{.Ports}}" | sort'
take unhealthy sh -c 'docker ps --filter health=unhealthy --format "{{.Names}}"'
take docker-networks sh -c 'docker network ls --format "{{.Name}} {{.Driver}}" | sort'
take libvirt-networks virsh net-list --all
take packages sh -c 'dpkg-query -W -f "\${Package} \${Version}\n" | sort'
take container-starts sh -c 'docker ps -q | xargs -r docker inspect -f "{{.Name}} {{.State.StartedAt}}" | sort'
take groups sh -c 'getent group libvirt kvm || true'
take enabled-units sh -c 'systemctl list-unit-files --state=enabled --no-legend | awk "{print \$1}" | sort'
take kernel uname -r
take boot-files sh -c 'ls -1 /boot | sort'
take boot-entries sh -c 'grep -E "^[[:space:]]*(menuentry|submenu) " /boot/grub/grub.cfg | cut -d"\x27" -f2'
echo "written: $out"
