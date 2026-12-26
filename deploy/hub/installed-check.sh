#!/bin/sh
# ONLY READS. Which commit /opt/hub is at, and which installed units and scripts differ from it. They are copies: after /opt/hub moved,
# install the changed ones again and write the commit down.
set -eu
code=${1:-/opt/hub}
units=${2:-/etc/systemd/system}
bin=${3:-/usr/local/bin}
echo "code: $(git -C "$code" rev-parse HEAD 2>/dev/null || echo unknown)"
differs=0
for f in "$code"/deploy/hub/*.service "$code"/deploy/hub/*.timer "$code"/deploy/hub/*.socket "$code"/deploy/hub/*.path \
         "$code"/deploy/hub/hub-site "$code"/deploy/hub/hub-site-notify "$code"/deploy/hub/hub-site-waiting "$code"/deploy/hub/hub-approve; do
    [ -e "$f" ] || continue
    name=$(basename "$f")
    case $name in *.*) there="$units/$name" ;; *) there="$bin/$name" ;; esac
    if [ ! -e "$there" ]; then echo "not installed: $name"
    elif ! cmp -s "$f" "$there"; then echo "DIFFERS: $there"; differs=1
    fi
done
exit $differs
