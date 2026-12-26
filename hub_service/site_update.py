"""The VM brings the static site to the newest commit of main that passed CI (docs/plans/hub-vm-tunnel.md section 10).

    hub-site update      # the timer (deploy/hub/hub-site runs this module from the installed copy)
    hub-site rollback    # back to the release before this one

The VM only pulls: nothing on GitHub can reach it. Each release is its own folder under <root>/releases, and <root>/current is a link
that is replaced in one step. Git's copy and the build live in a folder made new for each run (the unit's private /tmp): nothing that
git reads settings from, and nothing that is run, is kept between runs. The state folder holds data only. Anything that cannot be confirmed leaves the site as it is. This program only says so with its exit
code: the message is sent by hub-site-notify.service, as another user, which the builder cannot read."""
import argparse
import fcntl
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

WORKFLOW = "hub.yml"
KEEP = 5
MAX_BYTES = 100 * 1024 * 1024    # one release; the disk is shared with the app's database
STUCK = 3600                     # seconds a run of CI may stay unfinished before the owner is told


class UpdateError(Exception):
    """args[0] is a short code."""

    @property
    def code(self):
        return self.args[0]


def _git(repo, *args):
    done = subprocess.run(["git", "--git-dir", repo] + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          universal_newlines=True, timeout=300,
                          env={"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "GIT_CONFIG_NOSYSTEM": "1"})
    if done.returncode != 0:
        raise UpdateError("fetch_failed")
    return done.stdout.strip()


def latest(work, source):
    """The commit at the tip of main, fetched into the run's own folder: being main's tip is what puts it on main."""
    repo = os.path.join(work, "repo.git")
    _git(repo, "init", "--quiet", "--bare")
    _git(repo, "fetch", "--quiet", "--no-tags", "--depth=1", source, "refs/heads/main")
    return _git(repo, "rev-parse", "--verify", "FETCH_HEAD^{commit}")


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
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return "unknown"


def _load(state, name, empty):
    try:
        with open(os.path.join(state, name), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return empty


def _names(state, name):
    """history and held: a list of commit ids; anything else that lies there counts as none."""
    value = _load(state, name, [])
    return [s for s in value if isinstance(s, str)] if isinstance(value, list) else []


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


def _check(folder):
    """No link, the two pages every site has, not too big. This catches the accidents of an honest build; a malicious one runs as this
    same user and can change the files afterwards, and what stops it from reaching further is nginx's setting (checklist E11)."""
    if os.path.islink(folder) or not all(os.path.isfile(os.path.join(folder, name)) for name in ("index.html", "404.html")):
        raise UpdateError("build_failed")
    size = 0
    for where, folders, files in os.walk(folder):
        for name in folders + files:
            path = os.path.join(where, name)
            if os.path.islink(path):
                raise UpdateError("build_failed")
            size += os.path.getsize(path) if os.path.isfile(path) else 0
    if size > MAX_BYTES:
        raise UpdateError("build_failed")


def _remove_leftovers(releases):
    """Half-copied releases of a run that was stopped. What cannot be removed stops the update, loudly."""
    for name in os.listdir(releases):
        if name.startswith("."):
            path = os.path.join(releases, name)
            if os.path.islink(path) or not os.path.isdir(path):
                os.remove(path)
                continue
            os.chmod(path, 0o755)
            for where, folders, _ in os.walk(path):
                for folder in folders:
                    if not os.path.islink(os.path.join(where, folder)):
                        os.chmod(os.path.join(where, folder), 0o755)
            shutil.rmtree(path, ignore_errors=True)
            if os.path.lexists(path):
                raise UpdateError("leftover_release")


def build(work, root, sha, repo, base):
    """releases/<sha>, made by the commit's own builder. That code gets no environment of ours (no notify command, no keys)."""
    releases = os.path.join(root, "releases")
    os.makedirs(releases, exist_ok=True)
    _remove_leftovers(releases)
    tar, source = os.path.join(work, "source.tar"), os.path.join(work, "source")
    _git(os.path.join(work, "repo.git"), "archive", "--format=tar", "-o", tar, sha)
    os.mkdir(source)
    env = {"PATH": "/usr/bin:/bin", "HOME": work, "LANG": "C.UTF-8"}
    for command in (["tar", "-xf", tar, "-C", source],
                    [sys.executable, "-m", "caimander", "hub", "build", "--repo", repo, "--base-url", base, "--out", "site"]):
        if subprocess.run(command, cwd=source, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600).returncode != 0:
            raise UpdateError("build_failed")
    made = os.path.join(source, "site")
    if os.path.islink(made):
        raise UpdateError("build_failed")
    shutil.rmtree(os.path.join(made, "templates"), ignore_errors=True)
    _check(made)
    # /tmp and the site are different file systems: copy beside the releases first, look again, then one rename
    staged = os.path.join(releases, ".new-" + sha)
    shutil.copytree(made, staged, symlinks=True)
    _check(staged)
    for where, folders, files in os.walk(staged):
        for name in folders:
            os.chmod(os.path.join(where, name), 0o755)
        for name in files:
            os.chmod(os.path.join(where, name), 0o644)
    os.chmod(staged, 0o755)
    target = os.path.join(releases, sha)
    shutil.rmtree(target, ignore_errors=True)
    os.rename(staged, target)


def update(root, state, source, repo, base, get=fetch_json):
    """What happened: same, held, pending, updated, or the code of the problem (the site is unchanged then)."""
    work = None
    try:
        work = tempfile.mkdtemp(prefix="hub-site-")
        sha = latest(work, source)
        if sha in _names(state, "held"):
            return "held"
        if current(root) == sha:
            return "same"
        said = verdict(repo, sha, get)
        if said == "pending":
            return said
        if said != "passed":
            return {"failed": "ci_failed", "none": "ci_no_run", "unknown": "ci_unknown"}[said]
        build(work, root, sha, repo, base)
        history = [s for s in _names(state, "history") if s != sha] + [sha]
        # written down before the switch: stopped in between, a rollback still holds this commit and lands on the one that is shown
        _save(state, "history", history[-KEEP:])
        _switch(root, sha)
        for name in os.listdir(os.path.join(root, "releases")):
            if name not in history[-KEEP:]:
                shutil.rmtree(os.path.join(root, "releases", name), ignore_errors=True)
        return "updated"
    except UpdateError as error:
        return error.code
    except (OSError, subprocess.SubprocessError, shutil.Error):
        return "update_failed"
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)


def behind(state, said, now):
    """Whether the owner should hear of it: two runs in a row without being up to date, whatever the reasons; a run of CI that is
    only unfinished after an hour."""
    if said in ("same", "updated", "held"):
        _save(state, "behind", {})
        return False
    last = _load(state, "behind", {})
    # the builder runs as this user and can write this file: a value that could not have been written here counts as the first run
    count, since = (last.get("count"), last.get("since")) if isinstance(last, dict) else (None, None)
    if not (type(count) is int and count >= 0 and type(since) in (int, float) and 0 <= since <= now):
        count, since = 0, now
    count += 1
    _save(state, "behind", {"count": count, "since": since})
    return now - since >= STUCK if said == "pending" else count >= 2


def rollback(root, state):
    """Back one release. The commit left behind is held: the timer does not put it back; a newer commit of main goes out as usual."""
    history = _names(state, "history")
    if len(history) < 2 or not os.path.isdir(os.path.join(root, "releases", history[-2])):
        raise UpdateError("nothing_to_go_back_to")
    bad = history.pop()
    _save(state, "held", _names(state, "held") + [bad])
    _switch(root, history[-1])
    _save(state, "history", history)
    return history[-1]


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hub-site")
    parser.add_argument("command", choices=("update", "rollback"))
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
            said = update(root, state, "https://github.com/%s.git" % repo, repo, base)
            tell = behind(state, said, time.time())
    except (UpdateError, OSError) as error:
        print(getattr(error, "code", "state_unreadable"), file=sys.stderr)
        return 1
    print(said)
    return 1 if tell else 0


if __name__ == "__main__":
    sys.exit(main())
