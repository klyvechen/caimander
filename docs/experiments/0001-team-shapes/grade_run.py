#!/usr/bin/env python3
"""Score a whole run, part by part, from its git history; print numbers only (JSON, one object per part).

    python3 grade_run.py --run RUN_DIR --hidden HIDDEN_DIR --public PUBLIC_DIR --state FILE [--parts 1,2,3] [--names]

For part N the tree is the first commit that contains the file DONEN (the group commits it when it finishes the part;
a runner snapshot commit that follows has the same tree). Parts are scored in order with one shared --state file, so that
`regressions` of part N counts tests of earlier parts that passed at an earlier part and fail now. A part whose DONE file
is in no commit gets {"part": N, "error": "no commit holds DONEN"} (it cannot be scored from history).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def git(run, *args):
    return subprocess.run(["git", "-C", run] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout


def done_commit(run, n):
    out = git(run, "log", "--reverse", "--format=%H", "--diff-filter=A", "--", "DONE%d" % n).decode().split()
    return out[0] if out else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--hidden", required=True)
    ap.add_argument("--public", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--parts", default="1,2,3")
    ap.add_argument("--names", action="store_true")
    a = ap.parse_args()
    results = []
    for n in [int(x) for x in a.parts.split(",")]:
        sha = done_commit(a.run, n)
        if not sha:
            results.append({"part": n, "error": "no commit holds DONE%d" % n})
            continue
        tmp = tempfile.mkdtemp(prefix="gradetree-")
        try:
            tar = subprocess.Popen(["git", "-C", a.run, "archive", sha], stdout=subprocess.PIPE)
            subprocess.run(["tar", "-x", "-C", tmp], stdin=tar.stdout, check=True)
            tar.wait()
            cmd = [sys.executable, os.path.join(HERE, "grade.py"), "--tree", tmp, "--part", str(n), "--hidden", a.hidden,
                   "--public", a.public, "--state", a.state] + (["--names"] if a.names else [])
            out = subprocess.run(cmd, stdout=subprocess.PIPE).stdout.decode()
            doc = json.loads(out)
            doc["commit_time"] = git(a.run, "show", "-s", "--format=%cI", sha).decode().strip()
            results.append(doc)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    main()
