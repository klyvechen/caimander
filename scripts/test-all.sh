#!/bin/sh
# Runs every check once and prints how long each segment took.
#   sh scripts/test-all.sh            everything
#   sh scripts/test-all.sh -q         only the failing segments' output
# Segments: precheck, unit tests (split over several processes), every tests/accept_*.py in each time zone.
# m6, m7, m8, m9, m101 and tailnet check no local week or date, so they run in one zone only.
# The scripts that already run both zones themselves (accept_skills.py, accept_guard.py) run once.
# Every segment runs at the same time, and so do the pieces inside each script (each makes its own temp HOME).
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

accept() {  # <zone> <script>: one run, in its own background job
    zone=$1; f=$2; name=$(basename "$f" .py)
    TZ=$zone seg "$name@${zone##*/}" $PY "$f"
}

# Everything starts at once: the longest scripts (guard, skills, commit) then set the total, not the sum.
jobs=""
launch() { "$@" & jobs="$jobs $!"; }
start=$(now)
status=0
launch seg precheck sh scripts/precheck.sh </dev/null
launch seg unit unit
for f in tests/accept_*.py; do
    name=$(basename "$f" .py)
    case $name in
        accept_skills|accept_guard) launch seg "$name@both-zones" $PY "$f" ;;
        # these check no local week or date (at most the local month in a file name): one zone is enough
        accept_m6|accept_m7|accept_m8|accept_m9|accept_m101|accept_tailnet) launch accept Asia/Taipei "$f" ;;
        *) launch accept Asia/Taipei "$f"; launch accept UTC "$f" ;;
    esac
done
for pid in $jobs; do wait "$pid" || status=1; done

for t in "$out"/*.t; do cat "$t"; done | sort -k3
python3 -c "import time; print('%6.1fs  total' % (time.time() - $start))"
for log in "$out"/*.log; do
    label=$(basename "$log" .log)
    if grep -q FAIL "$out/$label.t" 2>/dev/null; then echo "---- $label"; { grep -A14 -E "^(FAIL|ERROR)" "$log" || tail -40 "$log"; } | cut -c1-300 | head -60
    elif [ $quiet = 0 ]; then
        # accept scripts print "N failure(s)"; show it so a silent pass is visible
        grep -h "failure(s)" "$log" | sed "s|^|$label: |"
    fi
done
exit $status
