#!/bin/sh
# The monthly restore trial. Runs on the RESTORE MACHINE (see hub-restore-check.service). The settings come from restore.env:
#   HUB_RESTORE_FETCH   a command that takes a folder as its LAST argument and puts in it: `backup` (the newest backup by the object store's
#                       creation time, not by its name), `counts.json` (its counts file) and `batches/` (the folder of the record's batches, as the shipper sent them)
#   HUB_BACKUP_DECRYPT  the decryption command (it holds the private half; for example `age -d -i <identity file>`)
#   HUB_NOTIFY          a command that takes the message last
#   HUB_RESTORE_HEARTBEAT  a command that sends one ping after a passed trial (a monthly check at the dead-man's-switch service)
# Any failure at all, including a failure to fetch, sends the notify message; the folder is removed when the run ends.
set -u
work="${RUNTIME_DIRECTORY:-$(mktemp -d)}/run"
mkdir -p "$work/in"
trap 'rm -rf "$work"' EXIT

fail() {
    # shellcheck disable=SC2086
    $HUB_NOTIFY "monthly restore trial failed: $1"
    exit 1
}

[ -n "${HUB_RESTORE_HEARTBEAT:-}" ] || fail "HUB_RESTORE_HEARTBEAT is not set in restore.env (a trial that stops running shows only as a missing ping)"

# shellcheck disable=SC2086
$HUB_RESTORE_FETCH "$work/in" || fail "could not fetch the backup"
python3 -m hub_service.ops restore "$work/in/backup" "$work/out" --decrypt-cmd "$HUB_BACKUP_DECRYPT" --counts "$work/in/counts.json" \
    || fail "restore, integrity or row counts"
python3 -m hub_service.ops record-verify "$work/in/batches" --out "$work/in/record.log" \
    || fail "the record's batches do not join up (a batch is missing, changed, or does not follow)"
python3 -m hub_service.ops approvals "$work/out/hub.db" "$work/in/record.log" \
    || fail "an approved submission has no approval in the record"
# shellcheck disable=SC2086
$HUB_RESTORE_HEARTBEAT || echo "the heartbeat could not be sent" >&2
echo "restore trial passed"
