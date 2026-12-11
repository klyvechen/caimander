#!/bin/sh
# Blocks a push that would publish private data (docs/proposal.md 4.2).
# As pre-push hook: refs come on stdin. By hand: checks commits not on any remote.
exec python3 -I "$(dirname "$0")/precheck.py" "$@"
