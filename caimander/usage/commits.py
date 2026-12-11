"""Commit times, [id] prefixes and Agent trailers from the project's git repos (SPEC section 7).

Only the commit time, the id and the agent name are kept. No diff is read, and neither the hash nor
the rest of the message is stored.
"""
import os
import re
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
# commit time, the Agent trailer values, the start of the subject
FORMAT = "%ct%x1f%(trailers:key=Agent,valueonly,separator=%x2c)%x1f%<(100,trunc)%s"
SUBJECT_ID = re.compile(r"\[([a-z0-9][a-z0-9._-]{0,63})\]")
GIT = ["git", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false"]


def refresh(memo, project_paths, now, since):
    """memo["commits"] = {"key", "at", "by": {project: [[time, id or "", agent], ...]}}, at most every 5 minutes."""
    marker = key(repr(sorted(project_paths)))
    state = memo.get("commits")
    if state and state["key"] == marker and now - state["at"] < REFRESH_SECONDS:
        return
    by, seen = {}, set()
    for path, project in project_paths:
        for common in _git_dirs(path):
            if (common, project) in seen:
                continue
            seen.add((common, project))
            by.setdefault(project, []).extend(_log(common, since))
    memo["commits"] = {"key": marker, "at": now,
                       "by": {p: [list(c) for c in sorted(set(rows))[-MAX_COMMITS:]] for p, rows in by.items()}}


def _git_dirs(path):
    """The common git directory of each repo at or directly under path, one per repository (worktrees share one)."""
    found = []
    if os.path.exists(os.path.join(path, ".git")):
        found.append(path)
    else:
        try:
            names = sorted(os.listdir(path))[:MAX_REPOS]
        except OSError:
            return []
        found = [os.path.join(path, n) for n in names
                 if not os.path.islink(os.path.join(path, n)) and os.path.exists(os.path.join(path, n, ".git"))]
    dirs = []
    for repo in found:
        try:
            out = command.run(GIT + ["-C", repo, "rev-parse", "--git-common-dir"], limit=4096, timeout=LOG_TIMEOUT)
        except Unavailable:
            continue
        common = os.path.realpath(os.path.join(repo, out.decode("utf-8", "replace").strip()))
        if common not in dirs:
            dirs.append(common)
    return dirs


def _log(common, since):
    try:
        out = command.run(GIT + ["--git-dir=" + common, "log", "--branches", "--no-merges", "--no-show-signature",
                                 "--since=%d" % since, "-n", str(MAX_COMMITS), "--format=" + FORMAT],
                          limit=LOG_LIMIT, timeout=LOG_TIMEOUT)
    except Unavailable:
        return []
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


def index(commits):
    """{(project, agent): ([times], [ids])} sorted by time, from memo["commits"]["by"]."""
    out = {}
    for project, rows in commits.items():
        for when, task, agent in sorted(rows):
            times, ids = out.setdefault((project, agent), ([], []))
            times.append(when)
            ids.append(task)
    return out
