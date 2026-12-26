#!/bin/bash
# ONLY IN THE VM: one target that must be cut off.  vm-reach.sh <address> <port>
# Only a time-out is "cut off": a refused connection means the packet arrived. A time-out alone proves nothing either: the counter of
# the host's rule for that target must have gone up (docs/runbook/vm-build-steps.md).
set -u
[ $# = 2 ] || { echo "usage: $0 <address> <port>" >&2; exit 2; }
timeout 5 bash -c 'exec 3<>"/dev/tcp/$0/$1"' "$1" "$2" 2>/dev/null
code=$?
case $code in
    124) echo "OK $1:$2 timed out" ;;
    0) echo "FAIL $1:$2 connected"; exit 1 ;;
    *) echo "FAIL $1:$2 exit code $code"; exit 1 ;;
esac
