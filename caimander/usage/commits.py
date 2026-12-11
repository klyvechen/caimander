"""Commit times, [id] prefixes and Agent trailers from the project's git repos (SPEC section 7).

Only the commit time, the id and the agent name are kept. No diff is read, and neither the hash nor
the rest of the message is stored.
"""
import os
import re
import time
from bisect import bisect_left

from ..mask import mask
from ..sources import command
from ..sources.base import Unavailable
from ..spec import NAME
from .common import key

REFRESH_SECONDS = 300
MAX_GAP = 24 * 3600  # a token older than this before the commit stays unclassified
MAX_COMMITS = 5000   # per repository
MAX_REPOS = 200      # directly under one configured path
LOG_LIMIT = 2 << 20
LOG_TIMEOUT = 10
TOTAL_SECONDS = 30  # one refresh round, all repositories together
# commit time, the Agent trailer values, the start of the subject
FORMAT = "%ct%x1f%(trailers:key=Agent,valueonly,separator=%x2c)%x1f%<(100,trunc)%s"
SUBJECT_ID = re.compile(r"\[([a-z0-9][a-z0-9._-]{0,63})\]")
GIT = ["git", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false"]


class _OutOfTime(Exception):
    pass


def _timeout(deadline):
    """Seconds one git call may take: its own limit, or what is left of the whole round."""
    left = deadline - time.monotonic()
    if left <= 0:
        raise _OutOfTime()
    return min(LOG_TIMEOUT, left)


def refresh(memo, project_paths, now, since):
    """memo["commits"] = {"key", "at", "repos": {id: {"project", "at", "rows": [[time, id or "", agent], ...]}}}.

    At most every 5 minutes, and a round stops after TOTAL_SECONDS: a repository not read in time keeps what
    the last round found (a round that finishes drops repositories that are gone).
    """
    marker = key(repr(sorted(project_paths)))
    state = memo.get("commits")
    if state and state["key"] == marker and now - state["at"] < REFRESH_SECONDS:
        return
    old = state["repos"] if state and "repos" in state and state["key"] == marker else {}
    deadline = time.monotonic() + TOTAL_SECONDS
    fresh, complete = {}, True
    try:
        found = []
        for path, project in project_paths:
            for common in _git_dirs(path, deadline):
                if (common, project) not in found:
                    found.append((common, project))
        # the repositories read longest ago first, so a slow one cannot starve the others every round
        found.sort(key=lambda item: old.get(key("%s\0%s" % item), {}).get("at", 0))
        for common, project in found:
            repo = key("%s\0%s" % (common, project))
            rows = _log(common, since, _timeout(deadline))
            if rows is not None:
                fresh[repo] = {"project": project, "at": now, "rows": [list(r) for r in sorted(set(rows))[-MAX_COMMITS:]]}
            elif time.monotonic() >= deadline:
                raise _OutOfTime()  # it was cut off, not broken
            elif repo in old:
                fresh[repo] = old[repo]  # git failed for this one: keep what was known
    except _OutOfTime:
        complete = False
    memo["commits"] = {"key": marker, "at": now, "repos": fresh if complete else {**old, **fresh}}


def _git_dirs(path, deadline):
    """The common git directory of each repo at or directly under path, one per repository (worktrees share one)."""
    found = []
    if _has_git(path):
        found.append(path)
    else:
        try:
            names = sorted(os.listdir(path))[:MAX_REPOS]
        except OSError:
            return []
        found = [os.path.join(path, n) for n in names if _has_git(os.path.join(path, n))]
    dirs = []
    for repo in found:
        try:
            out = command.run(GIT + ["-C", repo, "rev-parse", "--git-common-dir"], limit=4096,
                              timeout=_timeout(deadline))
        except Unavailable:
            if time.monotonic() >= deadline:
                raise _OutOfTime()
            continue
        common = os.path.realpath(os.path.join(repo, out.decode("utf-8", "replace").strip()))
        if common not in dirs:
            dirs.append(common)
    return dirs


def _has_git(directory):
    """A .git directory, or a .git file (a worktree's); a symlink named .git is not followed."""
    link = os.path.join(directory, ".git")
    return os.path.exists(link) and not os.path.islink(link) and not os.path.islink(directory)


def _log(common, since, timeout):
    """The commits that carry an Agent trailer, or None when git could not be run (keep the old ones)."""
    try:
        out = command.run(GIT + ["--git-dir=" + common, "log", "--branches", "--no-merges", "--no-show-signature",
                                 "--since=%d" % since, "-n", str(MAX_COMMITS), "--format=" + FORMAT],
                          limit=LOG_LIMIT, timeout=timeout)
    except Unavailable:
        return None
    rows = []
    for line in out.decode("utf-8", "replace").split("\n"):
        parts = line.split("\x1f")
        if len(parts) != 3 or not parts[0].isdigit() or not NAME.fullmatch(parts[1]):
            continue  # no Agent trailer (or more than one): this commit is a boundary for nobody
        found = SUBJECT_ID.match(parts[2].strip())
        task = found.group(1) if found and mask(found.group(1)) == found.group(1) else ""
        rows.append((int(parts[0]), task, parts[1]))
    return rows


def lookup(by, project, agent, at):
    """The id of the first commit by agent at or after `at`, if it is less than a day away and has an id."""
    times = by.get((project, agent))
    if times is None:
        return None
    i = bisect_left(times[0], at)
    if i < len(times[0]) and times[0][i] - at < MAX_GAP:
        return times[1][i] or None
    return None


def by_project(state):
    """{project: [[time, id or "", agent], ...]} from memo["commits"]."""
    out = {}
    for repo in (state or {}).get("repos", {}).values():
        out.setdefault(repo["project"], []).extend(repo["rows"])
    return out


def index(state):
    """{(project, agent): ([times], [ids])} sorted by time, from memo["commits"]."""
    out = {}
    for project, rows in by_project(state).items():
        for when, task, agent in sorted(rows):
            times, ids = out.setdefault((project, agent), ([], []))
            times.append(when)
            ids.append(task)
    return out
