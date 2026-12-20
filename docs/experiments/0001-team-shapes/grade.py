#!/usr/bin/env python3
"""Score one run's program with the public and the hidden tests; print numbers only (JSON).

    python3 grade.py --tree RUN_DIR --part N --hidden HIDDEN_DIR --public PUBLIC_DIR [--state FILE] [--names]

RUN_DIR     the group's work folder (read only; it is copied to a temporary folder first). It holds roommeter.py.
PART        1, 2 or 3: the part that has just been finished (its DONE file).
HIDDEN_DIR  the folder with hidden_*.py (one level below harness.py).
PUBLIC_DIR  the folder with public_tests.py and harness.py (this repository's 0001-team-shapes).
STATE       a JSON file (kept private by the experimenter) that remembers which tests passed at an earlier part;
            it is read and then rewritten, and it is what the regression count is taken from.
--names     also print the names of the failing tests (otherwise only numbers).

Tests of part N are the tests registered as stageN. Parts 1..N are all run; the `ui` tests are counted from the part
of their file (billing/owners: 1, rent: 2, notify: 3). The output has, for every group, `pass` and `total` over the
tests that belong to parts 1..N, the same split for the tests of part N alone (`this_part`), and `regressions`: tests of
parts before N that passed at an earlier scoring (STATE) and fail now.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HIDDEN_FILES = {"hidden_billing.py": 1, "hidden_owners.py": 1, "hidden_rent.py": 2, "hidden_notify.py": 3}
TIMEOUT = 1500


def run_file(path, program, cwd):
    """Run one test file with --verbose; return {"group/name": True|False}."""
    try:
        out = subprocess.run([sys.executable, path, "--verbose", "--", sys.executable, program], cwd=cwd,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=TIMEOUT).stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as error:
        out = (error.stdout or b"").decode("utf-8", "replace")
    result = {}
    for line in out.splitlines():
        m = re.match(r"ok\s+(\S+/\S+)", line)
        if m:
            result[m.group(1)] = True
        m = re.match(r"FAIL\s+(\S+/[^:\s]+)", line)
        if m:
            result[m.group(1)] = False
    return result


def known_tests(path):
    """Every test of a file, from its source, so that a crash or a timeout counts as failed tests, not as no tests."""
    src = open(path, encoding="utf-8").read()
    names = []
    for m in re.finditer(r'@test\(\s*(?:"([a-z0-9]+)"|(\w+))\s*\)\s*\ndef (\w+)', src):
        group = m.group(1)
        if group is None:                                    # a group held in a variable (notify uses one)
            g = re.search(r"^%s\s*=\s*[\"']([a-z0-9]+)[\"']" % re.escape(m.group(2)), src, re.M)
            group = g.group(1) if g else "stage3"
        names.append("%s/%s" % (group, m.group(3)))
    return names


def part_of(group, file_part):
    m = re.match(r"stage(\d)$", group)
    return int(m.group(1)) if m else file_part            # ui: the part of its file


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tree", required=True)
    ap.add_argument("--part", type=int, required=True, choices=(1, 2, 3))
    ap.add_argument("--hidden", required=True)
    ap.add_argument("--public", required=True)
    ap.add_argument("--state")
    ap.add_argument("--names", action="store_true")
    a = ap.parse_args()
    a.tree, a.hidden, a.public = (os.path.abspath(x) for x in (a.tree, a.hidden, a.public))
    a.state = os.path.abspath(a.state) if a.state else None
    if not os.path.exists(os.path.join(a.tree, "roommeter.py")):
        print(json.dumps({"error": "no roommeter.py in the run folder", "part": a.part}))
        return 2
    state = {}
    if a.state and os.path.exists(a.state):
        with open(a.state, encoding="utf-8") as f:
            state = json.load(f)
    work = tempfile.mkdtemp(prefix="grade-")
    try:
        copy = os.path.join(work, "tree")
        shutil.copytree(a.tree, copy, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.db", "*.pyc"))
        program = os.path.join(copy, "roommeter.py")
        files = [("public", os.path.join(a.public, "public_tests.py"), 1)]
        files += [(name, os.path.join(a.hidden, name), part) for name, part in HIDDEN_FILES.items()]
        tests = {}                                           # "file:group/name" -> (part, passed)
        for label, path, file_part in files:
            expected = known_tests(path)
            got = run_file(path, program, work)
            for t in expected:
                group = t.split("/")[0]
                if label == "public":
                    p = part_of(group, 1)
                else:
                    p = part_of(group, file_part)
                if p <= a.part:
                    tests["%s:%s" % (label, t)] = (p, got.get(t, False), "ui" if group == "ui" else group)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    out = {"part": a.part, "public": {}, "groups": {}, "this_part": {}, "regressions": 0}
    failed = []
    for key, (p, ok, group) in sorted(tests.items()):
        bucket = "public" if key.startswith("public:") else "groups"
        if bucket == "public":
            slot = out["public"].setdefault("part%d" % p, {"pass": 0, "total": 0})
        else:
            slot = out["groups"].setdefault(group, {"pass": 0, "total": 0})
        slot["total"] += 1
        slot["pass"] += ok
        if bucket == "groups" and p == a.part:
            cur = out["this_part"].setdefault(group, {"pass": 0, "total": 0})
            cur["total"] += 1
            cur["pass"] += ok
        if not ok:
            failed.append(key)
        if p < a.part and not ok and state.get(key):
            out["regressions"] += 1
    out["hidden_total"] = sum(v["total"] for v in out["groups"].values())
    out["hidden_pass"] = sum(v["pass"] for v in out["groups"].values())
    if a.names:
        out["failing"] = failed
    if a.state:
        for key, (p, ok, group) in tests.items():
            state[key] = bool(state.get(key)) or ok            # "has passed at some scoring"
        with open(a.state, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.chmod(a.state, 0o600)
    print(json.dumps(out, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
