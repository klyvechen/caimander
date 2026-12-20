#!/bin/sh
# HUB_RECORD_LOCAL_FETCH of the daily record check: copies the appender's own record file from the hub's VM, over ssh as the user `hub-recordread`
# (a forced command prints that one file and nothing else), and saves it as `<folder>/record.log`. The folder is the last argument.
# The VM's host key is PINNED: /etc/hub-restore/known_hosts holds it (taken from the VM itself over a channel you trust) and a different key fails.
# Setting: HUB_RECORD_VM (the VM's tailnet address). The key file is /etc/hub-restore/record-read (mode 0400, the restore user's).
for folder; do :; done                                      # the last argument
[ -n "${HUB_RECORD_VM:-}" ] || { echo "fetch-local-record: HUB_RECORD_VM is not set" >&2; exit 1; }
ssh -i /etc/hub-restore/record-read -o IdentitiesOnly=yes -o BatchMode=yes \
    -o StrictHostKeyChecking=yes -o UserKnownHostsFile=/etc/hub-restore/known_hosts -o ConnectTimeout=15 \
    "hub-recordread@$HUB_RECORD_VM" > "$folder/record.log"
