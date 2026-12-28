#!/usr/bin/env python3
"""On the owner's own account: packs only what a run needs from one commit, so the repository (with the answers in it) never
reaches the experiment account.  python3 scripts/exp/pack.py <full commit id> <out.tar.gz>

The package: the runner and the scan, VERSION (the commit), and exp/ with the three STAGE files, harness.py, public_tests.py
and the role cards. Prints the package's SHA-256: check it again on the other side.
"""
import hashlib
import io
import os
import re
import subprocess
import sys
import tarfile

EXPERIMENT = "docs/experiments/0001-team-shapes/"
WANTED = {"scripts/exp/%s" % n: n for n in ("exp_runner.py", "scan_run.py", "run-all.sh", "README.md")}
WANTED.update({EXPERIMENT + n: "exp/" + n for n in (
    "STAGE1.md", "STAGE2.md", "STAGE3.md", "harness.py", "public_tests.py", "roles/pm.md", "roles/dev.md", "roles/qa.md",
    "roles/uiux.md", "roles/reviewer.md")})


def main(argv):
    if len(argv) != 2 or not re.fullmatch(r"[0-9a-f]{40}", argv[0]):
        print("pack.py <full commit id> <out.tar.gz>", file=sys.stderr)
        return 2
    commit, out = argv
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    files = {"VERSION": (commit + "\n").encode()}
    for path, name in WANTED.items():
        files[name] = subprocess.run(["git", "-C", repo, "show", "%s:%s" % (commit, path)], check=True,
                                     capture_output=True).stdout
    with tarfile.open(out, "w:gz") as tar:
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(files[name]), 0o644
            tar.addfile(info, io.BytesIO(files[name]))
    with open(out, "rb") as f:
        print("%s  %s" % (hashlib.sha256(f.read()).hexdigest(), os.path.basename(out)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
