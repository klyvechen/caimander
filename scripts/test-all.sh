#!/bin/sh
# Runs every check once and prints how long each segment took.
#   sh scripts/test-all.sh            everything
#   sh scripts/test-all.sh -q         only the failing segments' output
# Segments: precheck, unit tests (split over several processes), every tests/accept_*.py in each time zone.
# m6, m7, m9 and tailnet use no local date, so they run in one zone only.
# The scripts that already run both zones themselves (accept_skills.py, accept_guard.py) run once.
# The two zone passes run side by side; so do the pieces inside each script (each makes its own temp HOME).
cd "$(dirname "$0")/.." || exit 2
quiet=0; [ "$1" = "-q" ] && quiet=1
out=$(mktemp -d) || exit 2
trap 'rm -rf "$out"' EXIT
PY="python3 -B"
now() { python3 -c 'import time; print(time.time())'; }

# seg <label> <command...>: run, keep output, write "<seconds> <status> <label>" to $out/<label>.t
seg() {
    label=$1; shift
    t0=$(now)
    "$@" >"$out/$label.log" 2>&1 </dev/null; code=$?
    python3 -c "import sys,time; print('%6.1fs  %s  %s' % (time.time()-$t0, 'ok  ' if $code == 0 else 'FAIL', sys.argv[1]))" "$label" >"$out/$label.t"
    return $code
}

unit() {
    # one process per few tests: the slow ones (each starts git or a server) then run side by side
    $PY -c '
import sys, unittest
def walk(s):
    for t in s:
        yield from walk(t) if isinstance(t, unittest.TestSuite) else [t.id()]
print("\n".join(walk(unittest.defaultTestLoader.discover("tests", top_level_dir="."))))' |
        xargs -n 6 -P 8 $PY -m unittest -q
}

zone_pass() {  # <zone>
    zone=$1; fail=0
    for f in tests/accept_*.py; do
        name=$(basename "$f" .py)
        case $name in accept_skills|accept_guard) continue ;; esac
        # these only stamp UTC times and compare nothing against local dates, months or weeks: one zone is enough
        case $name in accept_m6|accept_m7|accept_m9|accept_tailnet) [ "$zone" = UTC ] && continue ;; esac
        TZ=$zone seg "$name@${zone##*/}" $PY "$f" || fail=1
    done
    return $fail
}

start=$(now)
status=0
seg precheck sh scripts/precheck.sh </dev/null || status=1
seg unit unit &
pid_unit=$!
zone_pass Asia/Taipei & pid_a=$!
zone_pass UTC & pid_b=$!
for f in tests/accept_skills.py tests/accept_guard.py; do
    [ -f "$f" ] && { seg "$(basename "$f" .py)@both-zones" $PY "$f" || status=1; }
done
wait $pid_unit || status=1
wait $pid_a || status=1
wait $pid_b || status=1

for t in "$out"/*.t; do cat "$t"; done | sort -k3
python3 -c "import time; print('%6.1fs  total' % (time.time() - $start))"
for log in "$out"/*.log; do
    label=$(basename "$log" .log)
    if grep -q FAIL "$out/$label.t" 2>/dev/null; then echo "---- $label"; tail -40 "$log"
    elif [ $quiet = 0 ]; then
        # accept scripts print "N failure(s)"; show it so a silent pass is visible
        grep -h "failure(s)" "$log" | sed "s|^|$label: |"
    fi
done
exit $status
