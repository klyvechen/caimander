#!/bin/sh
# The daily check of the record on the far side. Runs on the RESTORE MACHINE (see hub-record-check.service). It fetches the batches and runs
# `record-verify`: the first batch must begin at line 1, no batch may be missing or overlap, every batch must follow the one before it, and the
# joined record must be a whole chain from seq 1. **A batch added by someone who only holds the shipper's credential shows here as a gap or a
# broken link**, which the shipper itself never notices. With HUB_RECORD_LOCAL_FETCH the far side is also compared line by line with the
# appender's own file. Any failure sends the notify message; the folder is removed when the run ends.
set -u
work="${RUNTIME_DIRECTORY:-$(mktemp -d)}/run"
mkdir -p "$work/batches" "$work/local"
trap 'rm -rf "$work"' EXIT

fail() {
    # shellcheck disable=SC2086
    $HUB_NOTIFY "the record check failed: $1"
    exit 1
}

# shellcheck disable=SC2086
$HUB_RECORD_FETCH "$work/batches" || fail "could not fetch the batches"
if [ -n "${HUB_RECORD_LOCAL_FETCH:-}" ]; then
    # shellcheck disable=SC2086
    $HUB_RECORD_LOCAL_FETCH "$work/local" || fail "could not fetch the appender's own record"
    python3 -m hub_service.ops record-verify "$work/batches" --against "$work/local/record.log" --max-behind "${HUB_RECORD_MAX_BEHIND:-50}" \
        || fail "the far side and the appender's file do not agree (neither is trusted: see the runbook, section 7)"
else
    python3 -m hub_service.ops record-verify "$work/batches" \
        || fail "the batches do not join up (a batch is missing, changed, or does not follow the one before)"
fi
echo "record check passed"
