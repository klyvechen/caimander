#!/usr/bin/env python3
"""Publishes the static site: builds one commit of main and puts the built files on the branch `site-live`, which the host serves.

    python3 scripts/site-release.py <full commit SHA>           shows which files would change; nothing is pushed
    python3 scripts/site-release.py <full commit SHA> --push    the same, then an ordinary push (never forced): this publishes
    [--rollback]                                                needed when the SHA is not newer than what is published
    [--agent NAME]                                              adds the `Agent:` trailer to the commit

The SHA must be on origin/main. It is built from a clean export (nothing from the working folder) with the same command as the VM
(hub_service/site_update.py) and checked before a commit is made; the working folder and the local branches are not touched.
To go back, run it with an earlier SHA of main and --rollback: that is a new commit too.

site-live has a history of its own (no parent on main) and holds the built files only. Whoever can push to the repository can push
that branch: running this only on a reviewed SHA is an agreement, nothing here or on GitHub enforces it."""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import precheck  # noqa: E402  (the private-string rules of the pre-push check)

MAX_FILES, MAX_FILE = 1000, 25 * 1024 * 1024        # within Cloudflare Pages' limits (25 MiB a file)
FORBIDDEN = {"templates", ".nojekyll", ".github", "README.md", "functions", "_worker.js", "_routes.json", "_redirects"}
# functions and _worker.js would run code on Pages, _routes.json steers it, _redirects can send visitors elsewhere


def problems(site, words=()):
    """Why this folder must not be uploaded; [] when it may."""
    found, count = [], 0
    for where, folders, names in os.walk(site):
        for name in folders + names:
            path = os.path.join(where, name)
            rel = os.path.relpath(path, site).replace(os.sep, "/")
            if os.path.islink(path):
                found.append("%s: a link" % rel)
                continue
            if name in FORBIDDEN:
                found.append("%s: must not be uploaded" % rel)
            if name in folders:
                continue
            count += 1
            if os.path.getsize(path) > MAX_FILE:
                found.append("%s: over %d bytes" % (rel, MAX_FILE))
                continue
            with open(path, "rb") as f:
                data = f.read()
            try:
                lines = [rel] + data.decode("utf-8").split("\n")
            except UnicodeDecodeError:          # shortcut: an image's content is not searched, only its name
                lines = [rel]
            found += ["%s line %d: %s" % (rel, n, r) for n, line in enumerate(lines) for r in precheck.reasons(line, words)]
    if count > MAX_FILES:
        found.append("%d files, over %d" % (count, MAX_FILES))
    if not os.path.isfile(os.path.join(site, "404.html")):
        found.append("no 404.html at the root (Pages would answer every unknown address with the front page)")
    if not os.path.isfile(os.path.join(site, "index.html")):
        found.append("no index.html at the root")
    return found


def build(repo, sha, work):
    """The folder of the built site of that commit, checked."""
    tar, source = os.path.join(work, "source.tar"), os.path.join(work, "source")
    os.mkdir(source)
    subprocess.run(["git", "-C", repo, "archive", "--format=tar", "-o", tar, sha], check=True)
    subprocess.run(["tar", "-xf", tar, "-C", source], check=True)
    headers = os.path.join(source, "deploy", "static", "_headers")
    if not os.path.isfile(headers):
        raise SystemExit("this commit has no deploy/static/_headers: it cannot be published this way")
    subprocess.run([sys.executable, "-m", "caimander", "hub", "build", "--repo", "klyvechen/caimander",
                    "--base-url", "https://caimander.com", "--out", "site"], cwd=source, check=True, stdout=subprocess.DEVNULL,
                   env={"PATH": "/usr/bin:/bin", "HOME": work, "LANG": "C.UTF-8"})
    site = os.path.join(source, "site")
    shutil.rmtree(os.path.join(site, "templates"), ignore_errors=True)
    if os.path.lexists(os.path.join(site, ".nojekyll")):
        os.remove(os.path.join(site, ".nojekyll"))
    shutil.copyfile(headers, os.path.join(site, "_headers"))
    found = problems(site, precheck.load_words())
    if found:
        raise SystemExit("\n".join(found + ["nothing was published"]))
    return site


def release(repo, sha, push=False, agent=None, rollback=False):
    """Returns the new commit of site-live, or None when its content would be the same."""
    def git(*args, env=None, cwd=repo):
        return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def ancestor(early, late):
        return subprocess.run(["git", "merge-base", "--is-ancestor", early, late], cwd=repo, stderr=subprocess.DEVNULL).returncode == 0

    def check_main():
        git("fetch", "-q", "--prune", "origin")
        if not ancestor(sha, "refs/remotes/origin/main"):
            raise SystemExit("%s is not on origin/main: nothing was published" % sha)

    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise SystemExit("give the full 40-character commit SHA")
    if push and not precheck.load_words():
        raise SystemExit("no list of private words on this machine: nothing was published")
    check_main()
    old = subprocess.run(["git", "rev-parse", "-q", "--verify", "refs/remotes/origin/site-live"], cwd=repo,
                         capture_output=True, text=True).stdout.strip()
    published = re.search(r"(?m)^Source: ([0-9a-f]{40})$", git("log", "-1", "--format=%B", old)) if old else None
    published = published.group(1) if published else None
    back = bool(old) and not (published and ancestor(published, sha))       # no readable source: treated as going back
    if back:
        print("GOING BACK: %s is not newer than what site-live was built from (%s)" % (sha, published or "unknown"))
    with tempfile.TemporaryDirectory() as work:
        site = build(repo, sha, work)
        # the tree is made with an index of its own, from the built folder: no checkout, no local branch
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(work, "index"), GIT_DIR=git("rev-parse", "--absolute-git-dir"),
                   GIT_WORK_TREE=site)
        git("add", "-A", "-f", ".", env=env, cwd=site)
        tree = git("write-tree", env=env, cwd=site)
    if old and git("rev-parse", old + "^{tree}") == tree:
        print("site-live already holds what %s builds: nothing to publish" % sha)
        return None
    before = old or git("hash-object", "-t", "tree", os.devnull)      # no site-live yet: against the empty tree
    print(git("-c", "core.quotepath=false", "diff-tree", "-r", "--no-renames", "--name-status", before, tree))
    message = "[site-launch] publish %s\n\nSource: %s\n" % (sha[:12], sha)
    if agent:
        message += "Agent: %s\n" % agent
    commit = git("commit-tree", tree, *(["-p", old] if old else []), "-m", message)
    # the pre-push check, on exactly what would be pushed: also without --push, so that a refusal is seen early
    line = "refs/heads/site-live %s refs/heads/site-live %s\n" % (commit, old or "0" * 40)
    if subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "precheck.py"), "origin"], cwd=repo,
                      input=line, text=True).returncode != 0:
        raise SystemExit("the pre-push check refused: nothing was published")
    if push:
        if back and not rollback:
            raise SystemExit("going back needs --rollback: nothing was published")
        check_main()                                                     # both may have moved while this was building
        seen = git("ls-remote", "origin", "refs/heads/site-live").split()
        if (seen[0] if seen else "") != old:
            raise SystemExit("site-live on origin changed while this ran: nothing was published")
        git("push", "-q", "origin", "%s:refs/heads/site-live" % commit)   # not forced: refused if it moved after all
        print("published: site-live is now %s, built from %s" % (commit, sha))
        print("now compare: python3 scripts/compare_site.py %s <address>" % commit)
        if published:
            print("if it differs or the front page is not 200: publish %s again with --push --rollback" % published)
    else:
        print("not pushed (add --push): built from %s" % sha)
    return commit


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sha")
    parser.add_argument("--push", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--agent")
    args = parser.parse_args(argv)
    release(ROOT, args.sha, args.push, args.agent, args.rollback)


if __name__ == "__main__":
    main(sys.argv[1:])
