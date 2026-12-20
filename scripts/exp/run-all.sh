#!/bin/sh
# Runs the whole team-shapes experiment (docs/experiments/0001-team-shapes): nine runs, three groups, three stages.
# Run it once, as the experiment account, after `claude` is logged in there:  ./run-all.sh
# Options go to exp_runner.py (see --help). STOP: create the file STOP in the control folder to end it.
here=$(cd "$(dirname "$0")" && pwd)
exec python3 -I "$here/exp_runner.py" "$@"
