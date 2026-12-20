#!/bin/sh
# The put command of the record shipper (`ops ship --put-cmd /usr/local/bin/ship-put.sh`). Reads the object on standard input; the name is the last
# argument; HUB_PUT_SHA256 holds the sha256 of the bytes (the tool sets it). It makes a delivery that was done but not written down repeatable:
#   - the name is free: write it (HUB_PUT_TRY, which must REFUSE to replace an existing object, for example an S3 put with `If-None-Match: *`
#     or `ssh <target> 'set -C; cat > "$1"'`)  -> success
#   - the name is taken: read the sha256 of the object that is there (HUB_PUT_SHA_OF <name> prints it: 64 hex digits, or `sha256sum`'s "<hash>  <file>",
#     or S3's base64 ChecksumSHA256; anything else is an error) -> success only if it is the same,
#     failure if another one (a different file under that name is a real problem: the shipper keeps failing and alerts)
# Both are commands of the owner's own, set in /etc/hub/ship.env. With object lock, the first can only add and the second only reads
# metadata, so the credential of the shipper needs no right to delete or replace.
set -u
for name; do :; done                                # the last argument
tmp=$(mktemp) || exit 1
trap 'rm -f "$tmp"' EXIT
cat > "$tmp"
# the two settings are command lines of the owner's own (quotes allowed); the object's name is added as the last argument. The name is made by the
# tool (digits and fixed words only).
if eval "$HUB_PUT_TRY"' "$name"' < "$tmp"; then
    exit 0
fi
existing=$(eval "$HUB_PUT_SHA_OF"' "$name"' 2>/dev/null) || exit 1
existing=${existing%%[[:space:]]*}                   # `sha256sum` prints "<hash>  <file>": the first word is the hash
if printf '%s' "$existing" | grep -Eq '^[0-9A-Fa-f]{64}$'; then
    existing=$(printf '%s' "$existing" | tr 'A-F' 'a-f')   # hex is compared in lower case (only hex: base64 keeps its case)
else
    # S3's ChecksumSHA256 is the base64 text of the 32 raw bytes: turn it into hex
    decoded=$(printf '%s' "$existing" | base64 -d 2>/dev/null | od -An -v -tx1 | tr -d ' \n')
    if printf '%s' "$decoded" | grep -Eq '^[0-9a-f]{64}$'; then
        existing=$decoded
    else
        echo "ship-put: HUB_PUT_SHA_OF printed something that is neither 64 hex digits nor the base64 of a sha256" >&2
        exit 1
    fi
fi
[ "$existing" = "$HUB_PUT_SHA256" ]
