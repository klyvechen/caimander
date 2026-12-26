"""The VM brings the static site to the newest commit of main that passed CI (docs/plans/hub-vm-tunnel.md section 10).

    python3 -m hub_service.site_update update [--notify-cmd "..."]    # the timer
    python3 -m hub_service.site_update rollback                       # back to the release before this one

The VM only pulls: nothing on GitHub can reach it. Each release is its own folder under <root>/releases, and <root>/current is a link
that is replaced in one step. Anything that cannot be confirmed leaves the site as it is."""
import argparse
import fcntl
import json
import os
import shlex
import shutil
import subprocess
import sys
import urllib.request

WORKFLOW = "hub.yml"
KEEP = 5


class UpdateError(Exception):
    """args[0] is a short code."""

    @property
    def code(self):
        return self.args[0]


def _git(state, *args):
    done = subprocess.run(["git", "--git-dir", os.path.join(state, "repo.git")] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, universal_newlines=True, timeout=300)
    if done.returncode != 0:
        raise UpdateError("fetch_failed")
    return done.stdout.strip()


def latest(state, source):
    """The commit at the tip of main, fetched: being main's tip is what puts it on main."""
    if not os.path.isdir(os.path.join(state, "repo.git")):
        _git(state, "init", "--quiet", "--bare")
    _git(state, "fetch", "--quiet", "--no-tags", "--depth=1", source, "refs/heads/main")
    return _git(state, "rev-parse", "--verify", "FETCH_HEAD^{commit}")


def fetch_json(url):
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "hub-site-update"})
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.loads(answer.read(4 * 1024 * 1024))


def verdict(repo, sha, get=fetch_json):
    """passed, failed, pending, none (no run of the workflow for this commit) or unknown (GitHub could not be asked)."""
    url = "https://api.github.com/repos/%s/actions/workflows/%s/runs?branch=main&event=push&head_sha=%s" % (repo, WORKFLOW, sha)
    try:
        runs = [r for r in get(url)["workflow_runs"] if r["head_sha"] == sha and r["head_branch"] == "main" and r["event"] == "push"]
        if not runs:
            return "none"
        run = max(runs, key=lambda r: r["id"])
        if run["status"] != "completed":
            return "pending"
        return "passed" if run["conclusion"] == "success" else "failed"
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown"


def _load(state, name, empty):
    try:
        with open(os.path.join(state, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return empty


def _save(state, name, value):
    path = os.path.join(state, name)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(path + ".tmp", path)


def current(root):
    try:
        return os.path.basename(os.readlink(os.path.join(root, "current")))
    except OSError:
        return None


def _switch(root, sha):
    """One rename: a request sees the old release or the new one, never a mix of the two links."""
    link = os.path.join(root, "current.new")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(os.path.join("releases", sha), link)
    os.replace(link, os.path.join(root, "current"))


def build(state, root, sha, repo, base):
    """releases/<sha>, made by the commit's own builder. That code gets no environment of ours (no notify command, no keys)."""
    work = os.path.join(root, ".build")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    tar = os.path.join(work, "source.tar")
    _git(state, "archive", "--format=tar", "-o", tar, sha)
    source = os.path.join(work, "source")
    os.mkdir(source)
    env = {"PATH": "/usr/bin:/bin", "HOME": work, "LANG": "C.UTF-8"}
    for command in (["tar", "-xf", tar, "-C", source],
                    [sys.executable, "-m", "caimander", "hub", "build", "--repo", repo, "--base-url", base, "--out", "site"]):
        if subprocess.run(command, cwd=source, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600).returncode != 0:
            raise UpdateError("build_failed")
    made = os.path.join(source, "site")
    shutil.rmtree(os.path.join(made, "templates"), ignore_errors=True)
    if not all(os.path.isfile(os.path.join(made, name)) for name in ("index.html", "404.html")):
        raise UpdateError("build_failed")
    for folder, folders, files in os.walk(made):
        for name in folders + files:
            path = os.path.join(folder, name)
            if os.path.islink(path):                     # the web server would follow it to any file it can read
                raise UpdateError("build_failed")
            os.chmod(path, 0o755 if os.path.isdir(path) else 0o644)
    os.chmod(made, 0o755)
    releases = os.path.join(root, "releases")
    os.makedirs(releases, exist_ok=True)
    target = os.path.join(releases, sha)
    shutil.rmtree(target, ignore_errors=True)
    os.rename(made, target)
    shutil.rmtree(work, ignore_errors=True)


def _problem(state, notify, sha, code):
    """Tells the owner once per commit and reason, on the second run in a row that sees it (a run of CI takes a moment to appear)."""
    last = _load(state, "problem", {})
    count = last.get("count", 0) + 1 if (last.get("sha"), last.get("code")) == (sha, code) else 1
    _save(state, "problem", {"sha": sha, "code": code, "count": count})
    if count == 2 and notify:
        told = subprocess.run(list(notify) + ["the site was not updated, the old pages stay: %s %s" % (code, sha[:12])],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        if told.returncode != 0:
            print("notify_failed", file=sys.stderr)


def update(root, state, source, repo, base, notify=None, get=fetch_json):
    """What happened: same, held, pending, updated, or the code of the problem (the site is unchanged then)."""
    sha = "-"
    try:
        sha = latest(state, source)
        if sha in _load(state, "held", []):
            return "held"
        if current(root) == sha:
            return "same"
        said = verdict(repo, sha, get)
        if said == "pending":
            return said
        if said != "passed":
            raise UpdateError({"failed": "ci_failed", "none": "ci_no_run", "unknown": "ci_unknown"}[said])
        build(state, root, sha, repo, base)
        history = [s for s in _load(state, "history", []) if s != sha] + [sha]
        _switch(root, sha)
        _save(state, "history", history[-KEEP:])
        for name in os.listdir(os.path.join(root, "releases")):
            if name not in history[-KEEP:]:
                shutil.rmtree(os.path.join(root, "releases", name), ignore_errors=True)
        _save(state, "problem", {})
        return "updated"
    except (UpdateError, OSError, subprocess.SubprocessError) as error:
        code = error.code if isinstance(error, UpdateError) else "update_failed"
        _problem(state, notify, sha, code)
        return code


def rollback(root, state):
    """Back one release. The commit left behind is held: the timer does not put it back; a newer commit of main goes out as usual."""
    history = _load(state, "history", [])
    if len(history) < 2 or not os.path.isdir(os.path.join(root, "releases", history[-2])):
        raise UpdateError("nothing_to_go_back_to")
    bad = history.pop()
    _save(state, "held", _load(state, "held", []) + [bad])
    _switch(root, history[-1])
    _save(state, "history", history)
    return history[-1]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m hub_service.site_update")
    parser.add_argument("command", choices=("update", "rollback"))
    parser.add_argument("--notify-cmd", type=shlex.split)
    args = parser.parse_args(argv)
    root = os.environ.get("SITE_ROOT", "/var/www/caimander")
    state = os.environ.get("SITE_STATE", "/var/lib/hub-site")
    repo = os.environ.get("SITE_REPO", "klyvechen/caimander")
    base = os.environ.get("SITE_BASE_URL", "https://caimander.com")
    try:
        with open(os.path.join(state, "lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.command == "rollback":
                print("the site is now %s" % rollback(root, state))
                return 0
            said = update(root, state, "https://github.com/%s.git" % repo, repo, base, args.notify_cmd)
    except (UpdateError, OSError) as error:
        print(getattr(error, "code", "state_unreadable"), file=sys.stderr)
        return 1
    print(said)
    return 0 if said in ("same", "held", "pending", "updated") else 1


if __name__ == "__main__":
    sys.exit(main())
