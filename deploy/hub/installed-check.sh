#!/bin/sh
# ONLY READS. Which commit /opt/hub is at, and which installed units and scripts differ from it. They are copies: after /opt/hub moved,
# install the changed ones again and write the commit down.
set -eu
code=${1:-/opt/hub}
units=${2:-/etc/systemd/system}
bin=${3:-/usr/local/bin}
echo "code: $(git -C "$code" rev-parse HEAD 2>/dev/null || echo unknown)"
differs=0
dirty=$(git -C "$code" status --porcelain 2>/dev/null || echo "git cannot say")
if [ -n "$dirty" ]; then echo "DIFFERS: $code has changes that are not committed:"; echo "$dirty"; differs=1; fi
for f in "$code"/deploy/hub/*.service "$code"/deploy/hub/*.timer "$code"/deploy/hub/*.socket "$code"/deploy/hub/*.path \
         "$code"/deploy/hub/hub-site "$code"/deploy/hub/hub-site-notify "$code"/deploy/hub/hub-site-waiting "$code"/deploy/hub/hub-approve; do
    [ -e "$f" ] || continue
    name=$(basename "$f")
    case $name in *.*) there="$units/$name" ;; *) there="$bin/$name" ;; esac
    if [ ! -e "$there" ]; then echo "not installed: $name"
    elif ! cmp -s "$f" "$there"; then echo "DIFFERS: $there"; differs=1
    fi
done
echo "not compared: 00-hub.conf, the nginx config and the firewall files (filled with real values), ship-put.sh, the restore machine's files"
exit $differs
