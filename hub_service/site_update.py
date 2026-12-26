"""The VM publishes the commit of the static site that the owner approved, and tells the owner when a newer one is waiting
(docs/plans/hub-vm-tunnel.md section 10).

    hub-site update      # the timer and the approval's path unit (deploy/hub/hub-site runs this module from the installed copy)

The VM only pulls: nothing on GitHub can reach it. **No code of a commit runs before the owner has approved that very commit**
(hub_service.site_approve, another user, who alone can write the record of approvals): until then this program only asks GitHub which
commit is the tip of main. An approved commit is fetched by its id into a folder made new for the run (the unit's private /tmp),
built there, and switched in by replacing one link. Earlier releases are not kept as a way back: going back is approving the earlier
commit again. Anything that cannot be confirmed leaves the site as it is. This program only says so with its exit code: the
messages are sent by other units, as another user, which the builder cannot read."""
import argparse
import fcntl
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

WORKFLOW = "hub.yml"
KEEP = 5                          # releases kept on the disk
APPROVALS = "/var/lib/hub-approve/records/approvals"      # written by hub-approve alone, read here
SHA = re.compile(r"[0-9a-f]{40}")
RELEASE = re.compile(r"([0-9a-f]{40})(-[0-9]{1,40})?")     # releases/<commit>-<digits of the approval's time>
MAX_BYTES = 100 * 1024 * 1024    # one release; the disk is shared with the app's database
STUCK = 3600                     # seconds a run of CI may stay unfinished before the owner is told


class RateLimited(Exception):
    """GitHub answered that this address asked too often. args[0]: minutes until it answers again."""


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


def fetch(work, source, sha):
    """The approved commit and nothing else, into the run's own folder."""
    repo = os.path.join(work, "repo.git")
    _git(repo, "init", "--quiet", "--bare")
    _git(repo, "fetch", "--quiet", "--no-tags", "--depth=1", source, sha)
    if _git(repo, "rev-parse", "--verify", "FETCH_HEAD^{commit}") != sha:
        raise UpdateError("fetch_failed")


def fetch_json(url):
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "hub-site-update"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return json.loads(answer.read(4 * 1024 * 1024))
    except urllib.error.HTTPError as error:
        minutes = limited(error.code, error.headers, time.time())
        if minutes:
            raise RateLimited(minutes) from None
        raise


def limited(code, headers, now):
    """Minutes to wait when this answer is GitHub's rate limit, else 0."""
    if code not in (403, 429):
        return 0
    if headers is None:
        return 60 if code == 429 else 0
    try:
        if headers.get("Retry-After"):
            return int(headers["Retry-After"]) // 60 + 1
        if headers.get("X-RateLimit-Remaining") == "0":
            return max(int(headers.get("X-RateLimit-Reset", "0")) - int(now), 0) // 60 + 1
    except (ValueError, TypeError):
        return 60
    return 60 if code == 429 else 0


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


def compare(repo, base, head, get=fetch_json):
    """GitHub's comparison of two commits: {"status": ahead|behind|identical|diverged, "files": [...], ...}; None when it cannot be had."""
    try:
        answer = get("https://api.github.com/repos/%s/compare/%s...%s" % (repo, base, head))
        return answer if answer["status"] in ("ahead", "behind", "identical", "diverged") else None
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None


def on_main(repo, sha, get=fetch_json):
    """True, False, or None when GitHub could not be asked: whether the branch main holds this commit (its tip or an ancestor of it).
    Ids are compared with ids: a tag called main cannot answer for the branch."""
    head = tip(repo, get)
    if head is None:
        return None
    found = compare(repo, sha, head, get)
    return None if found is None else found["status"] in ("ahead", "identical")


def tip(repo, get=fetch_json):
    """The commit id at the tip of the **branch** main (a tag of that name is not asked for), or None."""
    try:
        answer = get("https://api.github.com/repos/%s/git/ref/heads/main" % repo)
        sha = answer["object"]["sha"]
        return sha if answer["ref"] == "refs/heads/main" and SHA.fullmatch(sha) else None
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return None


def title(repo, sha, get=fetch_json):
    """The commit's message: whatever the committer wrote."""
    try:
        message = get("https://api.github.com/repos/%s/git/commits/%s" % (repo, sha))["message"]
        return message if isinstance(message, str) else ""
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return ""


def approvals(path=APPROVALS):
    """The approvals, oldest first: [{"sha", "at"}]. A line that is not one is skipped."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    if SHA.fullmatch(entry["sha"]) and isinstance(entry["at"], str):
                        out.append({"sha": entry["sha"], "at": entry["at"]})
                except (ValueError, KeyError, TypeError):
                    continue
    except FileNotFoundError:
        pass
    return out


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
    """The commit `current` says it shows; None for a link that is not to a release."""
    try:
        found = RELEASE.fullmatch(os.path.basename(os.readlink(os.path.join(root, "current"))))
    except OSError:
        return None
    return found.group(1) if found else None


def _switch(root, name):
    """One rename: a request sees the old release or the new one, never a mix of the two links."""
    link = os.path.join(root, "current.new")
    if os.path.lexists(link):
        os.remove(link)
    os.symlink(os.path.join("releases", name), link)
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


def build(work, root, sha, release, repo, base):
    """releases/<release>, a folder that does not exist yet, made by the commit's own builder. That code gets no environment of ours (no notify command, no keys)."""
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
    while os.path.lexists(os.path.join(releases, release)):  # never over a folder that may be the one shown now
        release += "0"
    os.rename(staged, os.path.join(releases, release))
    return release


def _publish(root, state, source, repo, base, approval, get):
    """Puts the approved commit on the site. An approval is dealt with once: done, or refused for good; what cannot be told yet
    (GitHub does not answer, the fetch failed) is tried again at the next run."""
    sha, key = approval["sha"], "%s@%s" % (approval["sha"], approval["at"])
    done = _load(state, "done", {})
    if isinstance(done, dict) and done.get("approval") == key:
        return "same"

    def settle(result):
        _save(state, "done", {"approval": key, "result": result})
        if result != "updated":                              # its own message, once for this approval (hub-site-waiting)
            with open(os.path.join(state, "failed"), "w", encoding="utf-8") as f:
                f.write("%s %s" % (sha, re.sub(r"[^0-9]", "", approval["at"])))
        return result

    # every new approval is built again, also of the commit the site says it shows: that link is one a build can change
    holds, said = on_main(repo, sha, get), verdict(repo, sha, get)
    if holds is None or said == "unknown":
        return "ci_unknown"
    if not holds:
        return settle("not_on_main")
    if said != "passed":
        return settle("refused_ci")
    work = tempfile.mkdtemp(prefix="hub-site-")
    try:
        fetch(work, source, sha)
        try:
            name = build(work, root, sha, "%s-%s" % (sha, re.sub(r"[^0-9]", "", approval["at"])[:30] or "0"), repo, base)
        except UpdateError as error:
            if error.code != "build_failed":
                raise
            return settle("build_failed")                       # the old pages stay; only a new approval tries again
        _switch(root, name)
        result = settle("updated")
        _prune(root, state, name)
        return result
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _prune(root, state, latest):
    history = _load(state, "history", [])
    history = [s for s in history if isinstance(s, str) and s != latest] if isinstance(history, list) else []
    history = (history + [latest])[-KEEP:]
    _save(state, "history", history)
    for name in os.listdir(os.path.join(root, "releases")):
        if name not in history:
            shutil.rmtree(os.path.join(root, "releases", name), ignore_errors=True)


def _waiting(root, state, repo, approved, get):
    """Writes down the commit of main that passed CI and waits for the owner (hub-site-waiting.service reads it); removes it when none
    does. Only GitHub's answers are read: nothing of that commit is fetched."""
    sha, path = tip(repo, get), os.path.join(state, "waiting")
    if sha is None:
        return "ci_unknown"
    said = "same"
    if sha not in (current(root), approved):
        said = verdict(repo, sha, get)
        if said == "passed":
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(sha)
            os.replace(path + ".tmp", path)
            return "waiting"
    if os.path.lexists(path):
        os.remove(path)
    return {"same": "same", "pending": "pending", "failed": "ci_failed", "none": "ci_no_run", "unknown": "ci_unknown"}[said]


def update(root, state, source, repo, base, get=fetch_json, record=APPROVALS):
    """What happened: same, updated, waiting, pending, or the code of the problem (the site is unchanged then)."""
    try:
        known = approvals(record)
        approval = known[-1] if known else None
        if approval:
            said = _publish(root, state, source, repo, base, approval, get)
            if said != "same":
                return said
        return _waiting(root, state, repo, approval and approval["sha"], get)
    except UpdateError as error:
        return error.code
    except RateLimited:
        return "rate_limited"
    except (OSError, subprocess.SubprocessError, shutil.Error, UnicodeError):
        return "update_failed"


def behind(state, said, now):
    """Whether the owner should hear of it: two runs in a row without being up to date, whatever the reasons; a run of CI that is
    only unfinished after an hour."""
    if said in ("same", "updated", "waiting"):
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


REFUSED = ("not_on_main", "refused_ci", "build_failed")            # an approval that will not be tried again: said at once


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hub-site")
    parser.add_argument("command", choices=("update",))
    parser.parse_args(argv)
    root = os.environ.get("SITE_ROOT", "/var/www/caimander")
    state = os.environ.get("SITE_STATE", "/var/lib/hub-site")
    repo = os.environ.get("SITE_REPO", "klyvechen/caimander")
    base = os.environ.get("SITE_BASE_URL", "https://caimander.com")
    try:
        with open(os.path.join(state, "lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            said = update(root, state, "https://github.com/%s.git" % repo, repo, base)
            tell = behind(state, said, time.time()) or said in REFUSED
    except (UpdateError, OSError) as error:
        print(getattr(error, "code", "state_unreadable"), file=sys.stderr)
        return 1
    print(said)
    return 1 if tell else 0


if __name__ == "__main__":
    sys.exit(main())
