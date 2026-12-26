#!/bin/sh
# The daily check of the record on the far side. Runs on the RESTORE MACHINE (see hub-record-check.service). It fetches the batches and runs
# `record-verify`: the first batch must begin at line 1, no batch may be missing or overlap, every batch must follow the one before it, and the
# joined record must be a whole chain from seq 1.
#
# HUB_RECORD_LOCAL_FETCH (recommended): puts a read-only copy of the appender's own file in the folder as record.log, and the far side is then compared
# line by line with it, with no lag allowed (see below). **Without it only a gap or an overlap is found, and a batch someone forged after the real end
# shows only when the real shipper's next batch has the same line numbers**: set it. It should be an ssh call with a key that can only run one forced
# command, `cat` of that one file (deploy/hub/00-hub.conf, user hub-recordread); the tailnet's rules let this machine reach that one port of the VM.
#
# The shipper is about a minute behind, so a far side that is behind is looked at again after HUB_RECORD_RETRY_SECONDS (default 240): both are fetched
# again and the second look must agree **exactly** (nothing behind). Any failure sends the notify message; so does a setting that is missing (the
# unit then ends with an error as well). A pass sends the ping HUB_RECORD_HEARTBEAT, so a check that stops running is a missing ping.
work="${RUNTIME_DIRECTORY:-$(mktemp -d)}/run"
mkdir -p "$work"
trap 'rm -rf "$work"' EXIT

fail() {
    if [ -n "${HUB_NOTIFY:-}" ]; then
        # shellcheck disable=SC2086
        $HUB_NOTIFY "the record check failed: $1"
    else
        echo "the record check failed and HUB_NOTIFY is not set: $1" >&2
    fi
    exit 1
}

[ -n "${HUB_NOTIFY:-}" ] || fail "HUB_NOTIFY is not set in restore.env"
[ -n "${HUB_RECORD_FETCH:-}" ] || fail "HUB_RECORD_FETCH is not set in restore.env"
[ -n "${HUB_RECORD_HEARTBEAT:-}" ] || fail "HUB_RECORD_HEARTBEAT is not set in restore.env (a check that stops running shows only as a missing ping)"
[ -n "${HUB_RECORD_LOCAL_FETCH:-}" ] || echo "warning: HUB_RECORD_LOCAL_FETCH is not set: only gaps and overlaps are found, not a forged batch after the end" >&2

look() {
    rm -rf "$work/batches" "$work/local"
    mkdir -p "$work/batches" "$work/local"
    # shellcheck disable=SC2086
    $HUB_RECORD_FETCH "$work/batches" || fail "could not fetch the batches"
    if [ -n "${HUB_RECORD_LOCAL_FETCH:-}" ]; then
        # shellcheck disable=SC2086
        $HUB_RECORD_LOCAL_FETCH "$work/local" || fail "could not fetch the appender's own record"
        python3 -m hub_service.ops record-verify "$work/batches" --against "$work/local/record.log" --max-behind 0
    else
        python3 -m hub_service.ops record-verify "$work/batches"
    fi
}

if ! look; then
    sleep "${HUB_RECORD_RETRY_SECONDS:-240}"
    look || fail "the far side and the appender's file do not agree, or the batches do not join up (neither is trusted: see the runbook, section 7)"
fi
# shellcheck disable=SC2086
$HUB_RECORD_HEARTBEAT || echo "the heartbeat could not be sent" >&2
echo "record check passed"
