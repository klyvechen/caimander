"""The limits file (written by every scan) and the override file (written only by the user)."""
import json
import os
import re
from datetime import datetime, timedelta

from ..files import read_regular
from ..spec import NAME

LIMITS = "~/.cache/caimander/guard-limits.json"
OVERRIDE = "~/.config/caimander/guard-override.json"
MAX_BYTES = 1024 * 1024
MAX_SESSIONS = 2000
MAX_EXTRA = 10 ** 10
KEY = re.compile(r"%s(/%s)?" % (NAME.pattern, NAME.pattern))  # "project" or "project/card"


def read(path):
    """The parsed file, or None when it is missing, not a regular file, too big or not a JSON object."""
    try:
        raw = read_regular(os.path.expanduser(path), MAX_BYTES)
        doc = json.loads(raw) if len(raw) <= MAX_BYTES else None
    except (OSError, ValueError, RecursionError):
        return None
    return doc if isinstance(doc, dict) else None


def stalled(path, max_age, now, since=None):
    """Seconds the guard's data has been standing still when that is longer than max_age, else None. Negative when
    its time is in the future (a clock that is wrong); the hook does not trust such data either.

    A missing or unreadable file stands still since `since` (when the watcher started), so a first scan gets its time."""
    doc = read(path)
    made = doc.get("generated") if doc else None
    if type(made) is not int:
        made = since
    return int(now - made) if made is not None and abs(now - made) > max_age else None


def _count(value):
    return value if type(value) is int and 0 <= value <= MAX_EXTRA else 0


def extra(overrides, key, now):
    """Tokens the user added to a card or project this week. Budgets are counted per week (Monday 00:00, local
    time), so what was added in an earlier week is gone."""
    allow = (overrides or {}).get("allow")
    item = allow.get(key) if isinstance(allow, dict) else None
    if not isinstance(item, dict) or type(item.get("at")) not in (int, float):
        return 0
    try:
        if week_of(datetime.fromtimestamp(item["at"])) != week_of(datetime.fromtimestamp(now)):
            return 0
    except (ValueError, OverflowError, OSError):
        return 0
    return _count(item.get("tokens"))


def _used(items, key):
    value = (items.get(key) or {}).get("used") if isinstance(items, dict) else None
    return value if type(value) is int and value >= 0 else 0


MAX_PATHS = 500  # directories of the config's projects, kept as device and inode numbers, never as paths
HOLD_DAYS = 7  # a known agent whose status file stays gone this long is let go
NEW_HOURS = 24  # how long the board says an agent is newly limited


def identity(st):
    """What makes a directory the same directory whatever it is called: symlinks, /tmp or /private/tmp, case, NFC or NFD."""
    return "%d:%d" % (st.st_dev, st.st_ino)


def directories(project_paths):
    """{device:inode: project} for the config's project directories that exist, and for the git worktrees of their
    repositories (see worktree_dirs). No path is kept."""
    return directories_counted(project_paths)[0]


def directories_counted(project_paths):
    """(directories(), how many worktrees did not fit in the limits of worktree_dirs)."""
    found = {}
    for path, project in project_paths[:MAX_PATHS]:
        try:
            found.setdefault(identity(os.stat(path)), project)  # the longest directory is first in the config's list
        except OSError:
            pass
    trees, dropped = worktree_dirs(found, project_paths)
    for key, project in trees.items():
        found.setdefault(key, project)
    return found, dropped


MAX_GITFILE = 4096


def _small(path):
    """The text of a small regular file (never a pipe, a link or a big file: reading must not block), or ""."""
    try:
        raw = read_regular(path, MAX_GITFILE)
    except OSError:
        return ""
    return "" if len(raw) > MAX_GITFILE else raw.decode("utf-8", "replace").strip()


MAX_REPOS = 200        # repositories looked at under one project directory
MAX_LISTED = 5000      # folders looked at under one project directory to find them
MAX_WORKTREES = 100    # worktrees taken for one project
MAX_ENTRIES = 1000     # entries of one repository's .git/worktrees looked at


def _repos(path):
    """path itself when it is a repository, else the repositories directly under it (a .git directory, never a link). The
    folders that are not repositories are dropped first, so many plain folders do not push a repository out."""
    def has_git(directory):
        link = os.path.join(directory, ".git")
        return os.path.isdir(link) and not os.path.islink(link) and not os.path.islink(directory)
    if has_git(path):
        return [path]
    try:
        names = sorted(os.listdir(path))[:MAX_LISTED]
    except OSError:
        return []
    return [d for d in (os.path.join(path, n) for n in names) if has_git(d)][:MAX_REPOS]


def _worktree_top(git, name):
    """The top directory of the worktree whose administrative folder is <git>/worktrees/<name>, or "" when it does not check out
    both ways: the folder's gitdir file names <top>/.git, its commondir leads back to this .git, and <top>/.git says
    "gitdir: " this very folder. A folder that only claims to be a worktree (two small files anyone can write) is not.
    Files only, no git run."""
    try:
        admin = os.path.join(git, "worktrees", name)
        if os.path.islink(admin) or not os.path.isdir(admin):
            return ""
        back = _small(os.path.join(admin, "gitdir"))
        common = _small(os.path.join(admin, "commondir"))
        if not back.startswith("/") or os.path.basename(back) != ".git" or not common:
            return ""
        top = os.path.realpath(os.path.dirname(back))
        if os.path.realpath(back) != os.path.join(top, ".git") or os.path.realpath(os.path.join(admin, common)) != os.path.realpath(git):
            return ""
        text = _small(os.path.join(top, ".git"))
        if not text.startswith("gitdir:") or os.path.realpath(os.path.join(top, text[7:].strip())) != os.path.realpath(admin):
            return ""
        return top
    except (OSError, ValueError, IndexError):
        return ""


def worktree_dirs(found, project_paths):
    """({device:inode: project}, how many did not fit) of the git worktrees of the repositories at or directly under each project
    directory.

    Made by the scan, so the guard never has to read a .git file: a worktree is the project of its main repository, except where
    it lies inside a project's own directory (the folder it lies in decides, as for every other folder), and a top directory
    that is above a project directory or is the home directory is no worktree (a real one never is), and the repository at the home directory itself is skipped. At most 100 for a
    project, so one project cannot fill the list. found is the project directories as directories() has them."""
    result, seen, taken, dropped = {}, set(), {}, 0
    home = os.path.expanduser("~")
    try:
        home_id = identity(os.stat(home))
    except OSError:
        home_id = None
    above = set()   # the home directory, each project directory and everything above them, by identity: case and NFC/NFD do not matter
    for where in [home] + [path for path, _ in project_paths[:MAX_PATHS]]:
        for level in _levels(where):
            try:
                above.add(identity(os.stat(level)))
            except OSError:
                pass
    for path, _ in project_paths[:MAX_PATHS]:
        for repo in _repos(path):
            git = os.path.realpath(os.path.join(repo, ".git"))
            try:
                where, mine = identity(os.stat(git)), identity(os.stat(repo))
                names = sorted(os.listdir(os.path.join(git, "worktrees")))
            except OSError:
                continue
            project = project_at(found, repo)
            if project is None or where in seen or mine == home_id:  # a repository at HOME is every folder's
                continue
            seen.add(where)
            dropped += max(0, len(names) - MAX_ENTRIES)
            for name in names[:MAX_ENTRIES]:
                top = _worktree_top(git, name)
                try:
                    if not top or identity(os.stat(top)) in above or project_at(found, top) is not None:
                        continue
                    if taken.get(project, 0) >= MAX_WORKTREES or len(found) + len(result) >= MAX_PATHS:
                        dropped += 1
                        continue
                    key = identity(os.stat(top))
                    if key not in result:
                        result[key] = project
                        taken[project] = taken.get(project, 0) + 1
                except OSError:
                    pass
    return result, dropped


def _levels(cwd):
    """cwd resolved, then each directory above it down to the root (a level that is not there is still named)."""
    while os.path.islink(cwd) and not os.path.exists(cwd):  # a dangling link is where it stands, not where it points
        cwd = os.path.dirname(cwd.rstrip("/"))
    path = os.path.realpath(cwd)
    while True:  # each step makes the path shorter, so this ends at the root
        yield path
        parent = os.path.dirname(path)
        if parent == path:
            return
        path = parent


def _found(directories, path):
    try:
        return directories.get(identity(os.stat(path)))
    except OSError:
        return None


def project_at(directories, cwd):
    """The project of the deepest directory, from cwd upwards, that is one of the directories (by identity), or None.

    The path is resolved first, so a symlink in it leads to where the session really is. A level that cannot be read
    (deleted, not made yet, a dangling symlink) is skipped: the level above it is looked at instead. A git worktree is one of
    the directories too (the scan lists them, see worktree_dirs): this reads no .git file."""
    if not isinstance(directories, dict) or not isinstance(cwd, str) or not cwd.startswith("/"):
        return None
    try:
        for path in _levels(cwd):
            if (project := _found(directories, path)) is not None:
                return project
    except (OSError, ValueError):
        pass
    return None


def week_of(now):
    """The Monday of this week, local time: what "this week" in a limits file means."""
    return (now.astimezone().date() - timedelta(days=now.astimezone().weekday())).isoformat()


def build(data, config, summary, sessions, now, previous=None, floor=None):
    """What the guard reads: no text of any card, no path, only ids, counts and times.

    previous is the file written last time, floor the same week's used numbers kept in the ledger ("c:project/card",
    "p:project"). Of both the higher counts, and from previous the new file keeps what the agent it limits should
    not be able to reset by itself: who a known agent is (project, doing cards, sessions). Raises the bar, no more."""
    from ..board import projects  # not at the top: the guard command must start fast
    previous = previous if isinstance(previous, dict) else {}
    floor = floor or {}
    when = now.timestamp()
    week = week_of(now)
    same_week = previous.get("week") == week
    cards = card_table(config, summary, projects(data.agents))
    shown = {p: {"used": summary.projects.get(p, 0), "budget": b} for p, b in config.budgets.items()}
    guard = config.guard
    chefs = {n: {"used": summary.agents.get(n, 0), "budget": b} for n, b in guard.agent_budgets}
    regressed = []
    for key, prefix, items in (("cards", "c:", cards), ("projects", "p:", shown), ("agent_budgets", "a:", chefs)):
        for name, item in items.items():
            before = max(_used(previous.get(key), name) if same_week else 0, floor.get(prefix + name, 0))
            if item["used"] < before:  # logs or the ledger were cut
                item["used"] = before
                regressed.append(name)
    agents = {n: dict(a) for n, a in previous["agents"].items() if isinstance(a, dict)} \
        if isinstance(previous.get("agents"), dict) else {}
    for a in data.agents:  # a missing, broken or renamed status file keeps what was known (above)
        usable = not a.error and a.updated is not None
        project = config.agent_projects.get(a.agent) or a.project  # the user's mapping wins over the file
        if a.machine == config.machine and (usable or a.agent not in agents) and project:
            known = agents.get(a.agent, {})
            agents[a.agent] = {"project": project, "first": known.get("first", int(when)),
                               "seen": int(when) if usable else known.get("seen", int(when)),
                               "doing": [t["id"] for t in a.tasks if t["status"] == "doing"] if usable else []}
    for name, project in config.agent_projects.items():
        if name in agents:
            agents[name]["project"] = project
    agents = {n: a for n, a in agents.items()  # gone for a week: let go
              if when - (a["seen"] if type(a.get("seen")) is int else when) <= HOLD_DAYS * 86400}
    named = dict(previous["sessions"]) if isinstance(previous.get("sessions"), dict) else {}
    for session, agent in sessions.items():
        named.setdefault(session, agent)  # a later agent-name in the log does not move a session out of its limits
    special = set(chefs) | set(guard.read_only_agents)  # agents with no status file whose session must still be known
    named = {s: a for s, a in named.items() if a in agents or a in special}
    paths, dropped = directories_counted(config.project_paths)
    return {"version": 1, "generated": int(when), "week": week, "lang": config.lang, "worktrees_truncated": dropped,
            "thresholds": list(guard.thresholds), "max_age": guard.max_age, "exempt": list(guard.exempt),
            "paths": paths,
            "agents": agents, "cards": cards, "projects": shown, "regressed": regressed,
            "agent_budgets": chefs, "read_only": list(guard.read_only_agents), "chef_pms": _pms(config),
            "sessions": dict(list(named.items())[-MAX_SESSIONS:])}


def _pms(config):
    """The agents a read-only agent may send a message to: exactly the names the user lists in guard.pm_agents. Not guessed
    from project names and never from a status file: an agent could write itself in."""
    return sorted(config.guard.pm_agents)


def newly_limited(doc, config, now):
    """Agents first seen within a day and not named in the user's own `agents` mapping."""
    return sorted(n for n, a in doc["agents"].items()
                  if n not in config.agent_projects and now - a.get("first", 0) < NEW_HOURS * 3600)


def card_table(config, summary, known):
    """"project/card" -> card_numbers, for the cards that have a budget or a suggested tool."""
    table = {}
    for p in known:
        for task in p.tasks:
            card = card_numbers(config, summary, p.name, task) if task["id"] else None
            if card:
                table["%s/%s" % (p.name, task["id"])] = card
    return table


def card_numbers(config, summary, project, task):
    """{used, budget, own, ai, self} for a card with a budget or a suggested tool, else None.

    budget: the routing one, the only card number that can stop anything. own: what the card itself says, written by
    the agent it limits, so it only reminds. self: that is all there is (boards mark it)."""
    route = next((r for r in config.routing if (task["id"] or "").startswith(r.prefix)), None)
    own, routed = task.get("budget"), route.budget if route else None
    ai = task.get("ai") or (route.ai if route else None)
    if not (own or routed or ai):
        return None
    used = sum(summary.tables.get(project, {}).get(task["id"], {}).values())
    return {"used": used, "budget": routed, "own": own, "ai": ai, "self": bool(own and not routed)}
