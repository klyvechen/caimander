"""Token totals. Only numbers and ids are kept (docs/proposal.md section 6).

state.db is the ledger: one row per counted response, so rereading a file never counts twice,
and one transaction per update, so stopping half way loses nothing. usage.json is the summed
result, rebuilt from it.
"""
import hashlib
import json
import os
import sys
import re
import sqlite3
from datetime import date, datetime, timedelta

from .. import config as config_module
from ..board import Usage, projects
from ..guard import limits
from . import claude, codex, commits, records, remote, report, skills
from ..i18n import t
from ..files import write_atomic
from .common import save_json

CACHE_DIR = "~/.cache/caimander"
KEEP_DAYS = 21  # the board never looks further back than the week before last
ENTRIES = """CREATE TABLE IF NOT EXISTS entries (id TEXT PRIMARY KEY, source TEXT, day TEXT, agent TEXT,
    project TEXT, feature TEXT, model TEXT, input INT, output INT, cache_write INT, cache_read INT, at REAL)"""
VERSION_PLACES = 1  # raise it when the way a folder finds its project changes: Codex logs are read again once
TABLES = "CREATE TABLE IF NOT EXISTS memo (value TEXT);"


def safe_update(data, config):
    """The board must still render when the usage part fails."""
    try:
        return update(data, config)
    except Exception as error:  # the message could carry a path or file content
        print("caimander: usage %s" % type(error).__name__, file=sys.stderr, flush=True)  # render writes HTML to stdout
        return None


def refresh_remotes(config, wait=False):
    remote.refresh(config, os.path.expanduser(CACHE_DIR), wait)


def update(data, config):
    """Read what is new in the logs and return the board.Usage for it, other machines included."""
    return gather(data, config)[0]


WINDOW_TABLE = "CREATE TABLE IF NOT EXISTS pool_window (pool TEXT PRIMARY KEY, hours INT, start REAL)"


def _window_events(config, floor, anchors=None):
    """{pool: [(time, counted tokens)]} from this machine's ledger, for the pools that have a window (SPEC 12).

    A pool with an anchor (where its last window began, kept from the scan before) is read from there; without one, from the
    floor. Only the rows from the oldest start needed are asked for."""
    anchors = anchors or {}
    names = {p.name: anchors.get(p.name, floor) for p in config.pools if p.window_hours}
    if not names:
        return {}
    db = sqlite3.connect(os.path.join(os.path.expanduser(CACHE_DIR), "state.db"), timeout=60)
    try:
        events = {}
        for model, at, counted in db.execute("SELECT model, at, input + output + cache_write FROM entries WHERE at IS NOT NULL AND at >= ? AND (source != 'records' "
                                  "OR agent NOT IN (SELECT agent FROM entries WHERE source != 'records'))", (min(names.values()),)):
            name = report.pool_of(model, config.pools)
            if name in names and counted and at >= names[name]:
                events.setdefault(name, []).append((at, counted))
        return events
    finally:
        db.close()


def _anchors(config, floor, save=None):
    """{pool: start of its last window} kept in state.db: read it (save is None), or store `save` ({pool: start})."""
    db = sqlite3.connect(os.path.join(os.path.expanduser(CACHE_DIR), "state.db"), timeout=60)
    try:
        db.execute(WINDOW_TABLE)
        if save is not None:
            hours = {p.name: p.window_hours for p in config.pools}
            db.executemany("INSERT OR REPLACE INTO pool_window VALUES (?,?,?)", [(k, hours[k], v) for k, v in save.items()])
            db.commit()
            return save
        hours = {p.name: p.window_hours for p in config.pools if p.window_hours}
        return {k: v for k, h, v in db.execute("SELECT pool, hours, start FROM pool_window")
                if hours.get(k) == h and v >= floor}  # a changed length, or a start older than the ledger keeps, is not carried on
    finally:
        db.close()


def _pools(totals, today, config, now):
    """The pool table; a failure in it must not take the rest of the usage (and the board) down with it."""
    try:
        floor = now - KEEP_DAYS * 86400
        events = {}
        if any(p.window_hours for p in config.pools):  # no window asked for: the ledger gets no table for it
            try:
                events = _window_events(config, floor, _anchors(config, floor))
                starts = {p.name: report.last_window_start(events.get(p.name, ()), p.window_hours, now)
                          for p in config.pools if p.window_hours}
                _anchors(config, floor, {k: v for k, v in starts.items() if v is not None})
            except sqlite3.Error:  # the weekly numbers stay even when the windows cannot be read
                events = {}
        return report.pools_table(totals, today, config, events, now)
    except (ArithmeticError, ValueError, TypeError, KeyError):
        print("caimander: pools failed", file=sys.stderr, flush=True)
        return ()


def gather(data, config, write=True):
    """(the board.Usage, the totals it was made from, today). write=False leaves the guard's limits file alone."""
    totals, known, memo, skill_table = _scan_here(data, config)
    today = data.at.astimezone().date()
    rows, notes, invalid, truncated, read = remote.rows(
        config, os.path.expanduser(CACHE_DIR), data.at, today - timedelta(days=KEEP_DAYS))
    projects_of = {(a.machine, a.agent): a.project for a in data.agents if a.project}
    for r in rows:
        key = (r["date"], r["machine"], r["agent"],
               r["project"] or projects_of.get((r["machine"], r["agent"])), r["feature"], r["model"])
        total = totals.setdefault(key, [0, 0, 0, 0])
        for i, field in enumerate(remote.COUNTS):
            total[i] += r[field]
    # "agent@machine" only for a name that is in use on more than one machine.
    machines = {}
    for machine, agent in [(a.machine, a.agent) for a in data.agents] + [k[1:3] for k in totals]:
        machines.setdefault(agent, set()).add(machine)
    shared = {agent for agent, where in machines.items() if len(where) > 1}
    summary = _summary(totals, today, known, shared, read | {config.machine})
    stale, extra, doc = _write_limits(data, config, summary, memo["sessions"]) if write else (None, (), None)
    notes = notes + extra
    if doc:  # the numbers the guard acts on are the ones shown, higher-water marks included
        cards = doc["cards"]
        newly = tuple((n, doc["agents"][n]["project"]) for n in limits.newly_limited(doc, config, data.at.timestamp()))
        summary = summary._replace(projects=dict(summary.projects, **{p: v["used"] for p, v in doc["projects"].items()}))
    else:
        cards, newly = limits.card_table(config, summary, known), ()
    return summary._replace(
        worktrees_truncated=limits.directories_counted(config.project_paths)[1],
        pools=_pools(totals, today, config, data.at.timestamp()),
        invalid_lines=invalid + sum(m.get("bad", 0) for m in memo["files"].values()),
        truncated_files=truncated + sum(bool(m.get("truncated")) for m in memo["files"].values()),
        notes=notes, skills=skill_table, cards=cards, guard=config.guard.enabled, guard_stale=stale, new_agents=newly,
        thresholds=tuple(config.guard.thresholds), agent_budgets=dict(config.guard.agent_budgets)), totals, today


HIGH_WATER = """CREATE TABLE IF NOT EXISTS guard_hw (key TEXT PRIMARY KEY, week TEXT, used INT)"""


def _high_water(path, doc=None, week=None):
    """The same week's used numbers kept in the ledger, a second copy of the limits file's; doc, when given, is stored."""
    db = sqlite3.connect(path, timeout=60, isolation_level=None)
    try:
        db.execute(HIGH_WATER)
        if doc is None:
            return {k: used for k, w, used in db.execute("SELECT key, week, used FROM guard_hw") if w == week}
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM guard_hw")
        for prefix, items in (("c:", doc["cards"]), ("p:", doc["projects"]), ("a:", doc.get("agent_budgets", {}))):
            db.executemany("INSERT INTO guard_hw VALUES (?,?,?)",
                           [(prefix + k, doc["week"], v["used"]) for k, v in items.items()])
        db.execute("COMMIT")
    finally:
        db.close()


def _release(path, now):
    """The guard is off: a limits file from when it was on must stop limiting at once, not when it gets old.
    Only our own file is touched, and only when there is one saying the guard is on."""
    doc = limits.read(path)
    if doc and doc.get("enabled") is not False:
        try:
            save_json(path, {"version": 1, "enabled": False, "generated": int(now)})
        except OSError:
            pass  # the file stays, and goes out of date by itself


def _write_limits(data, config, summary, sessions):
    """Build and write the file the guard reads. Returns (seconds its data is old now, notes, the file's content).

    Old now only when the write failed; a gap before this scan is a note, since the guard let everything through."""
    cache = os.path.expanduser(CACHE_DIR)
    path = os.path.join(cache, "guard-limits.json")
    if not config.guard.enabled:
        _release(path, data.at.timestamp())
        return None, (), None
    before = limits.read(path) or {}
    now = data.at.timestamp()
    age = now - before["generated"] if type(before.get("generated")) is int else None
    floor = _high_water(os.path.join(cache, "state.db"), week=limits.week_of(data.at))
    doc = limits.build(data, config, summary, sessions, data.at, before, floor)
    notes = [t("guard.regressed")] if doc["regressed"] else []
    if doc["worktrees_truncated"]:
        notes.append(t("guard.worktrees_truncated", n=doc["worktrees_truncated"]))
    marker = os.path.join(os.path.expanduser(os.path.dirname(config_module.DEFAULT_PATH)), "guard-scanned")
    if not before and (floor or os.path.exists(marker)):  # the ledger or the config directory remember what the cache lost
        notes.append(t("guard.wiped"))
    try:
        save_json(path, doc)
        _high_water(os.path.join(cache, "state.db"), doc)
        os.makedirs(os.path.dirname(marker), mode=0o700, exist_ok=True)
        write_atomic(marker, str(int(now)))  # outside the cache: it says a scan was here even when the cache is gone
    except OSError:
        return int(age or config.guard.max_age), tuple(notes), doc  # could not write: the file stays as old as it was
    if age is not None and age > config.guard.max_age:
        notes.append(t("guard.old_note"))
    return None, tuple(notes), doc


def export(data, config):
    """This machine only, as sent to the machine that shows the board: sums, no paths or ids."""
    totals, _, memo, _ = _scan_here(data, config)
    return {"rows": [_row(key, counts) for key, counts in totals.items()],
            "invalid_lines": sum(m.get("bad", 0) for m in memo["files"].values()),
            "truncated_files": sum(bool(m.get("truncated")) for m in memo["files"].values())}


def _row(key, counts):
    names = ("date", "machine", "agent", "project", "feature", "model") + remote.COUNTS
    return dict(zip(names, key + tuple(counts)))


def _scan_here(data, config):
    """(totals, projects, memo, skill table) from this machine's logs; also writes usage.json."""
    cache = os.path.expanduser(CACHE_DIR)
    os.makedirs(cache, mode=0o700, exist_ok=True)
    path = os.path.join(cache, "state.db")
    try:
        return _update(data, config, cache, path)
    except sqlite3.OperationalError:  # e.g. locked by another caimander
        raise
    except sqlite3.DatabaseError:  # damaged: rebuild from the logs
        os.remove(path)
        return _update(data, config, cache, path)


def _update(data, config, cache, path):
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    db = sqlite3.connect(path, timeout=60, isolation_level=None)
    try:
        db.executescript(TABLES)
        db.execute("BEGIN IMMEDIATE")  # two processes must not read the same lines
        db.execute(ENTRIES)
        db.execute(skills.TABLE)
        # An older ledger has no "at" (exact time, for commit matching): rebuild only this table from the logs.
        upgrade = "at" not in {r[1] for r in db.execute("PRAGMA table_info(entries)")}
        if upgrade:
            db.execute("DROP TABLE entries")
            db.execute(ENTRIES)
        known = projects(data.agents)
        agent_project = {a.agent: a.project for a in data.agents
                         if a.project and a.machine == config.machine}
        agent_project.update(config.agent_projects)
        row = db.execute("SELECT value FROM memo").fetchone()
        memo = json.loads(row[0]) if row else {"files": {}, "sessions": {}, "doing": {}, "features": {}}
        _sound_doing(memo)
        today = data.at.astimezone().date()
        oldest = today - timedelta(days=KEEP_DAYS)
        if upgrade:  # read the logs again; what only grows while caimander runs (doing history) stays
            memo["files"], memo["sessions"] = {}, {}
        if memo.get("skills_read") != skills.VERSION:  # once: read the Claude logs again for skill uses
            db.execute("DELETE FROM skill_uses WHERE id LIKE 'u:%'")  # typed ones an older rule let in
            claude.forget(memo["files"])
            memo["skills_read"] = skills.VERSION
        places = hashlib.sha256(repr((VERSION_PLACES, config.project_paths)).encode()).hexdigest()[:16]
        if memo.get("codex_places") != places:  # once per change of folders: sessions that had no project get one
            codex.forget(memo["files"])
            memo["codex_places"] = places
        _remember_tasks(memo, data.agents, known, config.machine, oldest, agent_project)
        commits.refresh(memo, config.project_paths, data.at.timestamp(), data.at.timestamp() - KEEP_DAYS * 86400)
        _read(db, memo, config, agent_project, data.at, oldest)
        db.execute("DELETE FROM entries WHERE day < ?", (oldest.isoformat(),))
        index = commits.index(memo.get("commits"))
        totals = _totals(db, config.machine, agent_project, index)
        skill_table = skills.table(db, config.skills, agent_project, today,
                                   lambda project, agent, at: commits.lookup(index, project, agent, at))
        changed = db.total_changes > 0 or not row or json.loads(row[0]) != memo
        if changed:
            db.execute("DELETE FROM memo")
            db.execute("INSERT INTO memo VALUES (?)", (json.dumps(memo, separators=(",", ":")),))
        db.execute("COMMIT")
    finally:
        db.close()  # without COMMIT this rolls back
    if changed:
        save_json(os.path.join(cache, "usage.json"),
                  [_row(key, counts) for key, counts in sorted(totals.items(), key=str)])
    return totals, known, memo, skill_table


def _read(db, memo, config, agent_project, now, oldest):
    since = now.timestamp() - KEEP_DAYS * 86400
    # shortcut: the first run reads three weeks of logs before the page appears (tens of seconds).
    uses = []
    dirs, places = limits.directories(config.project_paths), {}

    def project_of(cwd):
        """The project of a working directory, the way the guard finds it (same folder, worktrees); a directory that is
        gone is matched as text."""
        if cwd not in places:
            places[cwd] = limits.project_at(dirs, cwd) or next(
                (p for path, p in config.project_paths if cwd == path or cwd.startswith(path + "/")), None)
        return places[cwd]

    for source in (claude.scan(memo["files"], memo["sessions"], since, uses),
                   codex.scan(memo["files"], since),
                   records.scan(config.status_dirs, memo["files"], now)):
        for event in source:
            day = event.when.astimezone().date()
            if day < oldest or not (event.input or event.output or event.cache_write or event.cache_read):
                continue
            by_path = project_of(event.cwd)
            old = db.execute("SELECT feature, input, output, cache_write, cache_read, project FROM entries WHERE id = ?",
                             (event.id,)).fetchone()
            if old and event.source == "codex":
                # A repeat or a replay: the first sighting had the right model and counts. Only a place it lacked is filled in
                # (the config may have gained the directory since), and the feature that follows from it.
                if by_path and old[5] is None:
                    feature = old[0] or _feature(memo, agent_project.get(event.agent, by_path), event)
                    db.execute("UPDATE entries SET project = ?, feature = ? WHERE id = ?", (by_path, feature, event.id))
                continue
            # A streamed response is logged again with larger numbers: keep where it was first put.
            feature = old[0] if old else event.task or _feature(
                memo, agent_project.get(event.agent, by_path), event)
            # The same response again counts the larger numbers: a log line rewritten smaller does not lower usage.
            counts = [max(new, before) for new, before in zip(
                (event.input, event.output, event.cache_write, event.cache_read), old[1:] if old else (0, 0, 0, 0))]
            db.execute("INSERT OR REPLACE INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       (event.id, event.source, day.isoformat(), event.agent, by_path, feature,
                        event.model, *counts, event.when.timestamp()))
    skills.store(db, uses, memo, _feature, agent_project, config.project_paths, oldest)


def _totals(db, machine, agent_project, commit_index):
    """(date, machine, agent, project, feature, model) -> the four token counts."""
    # SPEC 9.4: an agent whose logs are read does not get its usage records counted as well.
    visible = """(source != 'records'
           OR agent NOT IN (SELECT agent FROM entries WHERE source != 'records'))"""
    rows = db.execute("""
        SELECT day, agent, project, feature, model,
               SUM(input), SUM(output), SUM(cache_write), SUM(cache_read)
        FROM entries WHERE feature IS NOT NULL AND %s
        GROUP BY day, agent, project, feature, model""" % visible)
    totals = {}

    def add(day, agent, by_path, feature, model, numbers):
        key = (day, machine, agent, agent_project.get(agent, by_path), feature, model)
        total = totals.setdefault(key, [0, 0, 0, 0])
        for i, n in enumerate(numbers):
            total[i] += n

    for day, agent, by_path, feature, model, *numbers in rows:
        add(day, agent, by_path, feature, model, numbers)
    # What nothing else could place goes to the commit that closes its stretch of work (SPEC 7).
    for day, agent, by_path, model, at, *numbers in db.execute("""
            SELECT day, agent, project, model, at, input, output, cache_write, cache_read
            FROM entries WHERE feature IS NULL AND %s""" % visible):
        feature = commits.lookup(commit_index, agent_project.get(agent, by_path), agent, at)
        add(day, agent, by_path, feature, model, numbers)
    return totals


def _sound_doing(memo):
    """The memo outlives the program: a longer-running one (a serve started days ago) or a newer one may have written a
    history entry of another shape. An entry that is not [time, [card ids], optional project] is dropped, never the whole report."""
    doing = memo.get("doing")
    if not isinstance(doing, dict):
        memo["doing"] = {}
        return
    for agent, history in list(doing.items()):
        doing[agent] = [e for e in history if isinstance(history, list) and isinstance(e, list) and len(e) in (2, 3)
                        and isinstance(e[0], (int, float)) and isinstance(e[1], list)] if isinstance(history, list) else []


def _remember_tasks(state, agents, known, machine, oldest, agent_project):
    """Task ids per project (for branch names) and when each agent's doing cards changed."""
    for p in known:
        ids = set(state["features"].get(p.name, []))
        ids.update(t["id"] for t in p.tasks if t["id"])
        state["features"][p.name] = sorted(ids)
    for a in agents:
        if a.error or a.updated is None or a.machine != machine:  # no file: herdr state only (M10)
            continue
        doing = sorted((t["id"] or "") for t in a.tasks if t["status"] == "doing")
        project = agent_project.get(a.agent, a.project)  # the place events are put in (the user's mapping wins)
        ids = set(state["features"].get(project, []))
        ids.update(i for i in doing if i)  # its own card is known there even when the status file says another project
        state["features"][project] = sorted(ids)
        history = state["doing"].setdefault(a.agent, [])
        when = a.updated.timestamp()
        # shortcut: changes between two reads are missed; read more often to catch them.
        if not history or (history[-1][1:] != [doing, project] and when > history[-1][0]):
            history.append([when, doing, project])  # older entries have no project: they count for any
        cut = [i for i, entry in enumerate(history) if date.fromtimestamp(entry[0]) < oldest]
        del history[:max(cut, default=0)]  # keep the last one before the cut: it still applies


def _feature(state, project, event):
    """Branch contains a task id; else the only doing card of that moment; else unclassified."""
    branch = event.branch.lower()
    for task_id in sorted(state["features"].get(project, []), key=len, reverse=True):
        if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(task_id), branch):
            return task_id
    doing = None
    for when, ids, *scope in state["doing"].get(event.agent, []):
        if when > event.when.timestamp():
            break
        doing = ids if not scope or scope[0] == project else None  # the card of another project is not this work
    if doing and len(doing) == 1 and doing[0] in state["features"].get(project, []):
        return doing[0]
    return None


def _summary(totals, today, known, shared, machines_read):
    monday = today - timedelta(days=today.weekday())
    weeks = [0, 0, 0]  # this, last, the one before
    used, cache_read, per_day, tables, seen, by_agent = {}, {}, {}, {}, set(), {}
    by_agent_project = {}
    for (day, machine, agent, project, feature, _), (i, o, cache_write, read) in totals.items():
        name = agent  # a budget is for the name, on every machine
        if agent in shared:
            agent = "%s@%s" % (agent, machine)
        day, counted = date.fromisoformat(day), i + o + cache_write
        back = (monday - day).days
        week = 0 if back <= 0 else (back + 6) // 7
        if week < 3:
            weeks[week] += counted
        if week == 0:
            by_agent[name] = by_agent.get(name, 0) + counted
            if project:
                by_here = by_agent_project.setdefault(name, {})
                by_here[project] = by_here.get(project, 0) + counted
        if not project:
            continue
        seen.add(project)
        if week == 0:
            used[project] = used.get(project, 0) + counted
            cache_read[project] = cache_read.get(project, 0) + read
            per_day[project, day] = per_day.get((project, day), 0) + counted
        if (today - day).days < 7 and counted:
            row = tables.setdefault(project, {}).setdefault(feature, {})
            row[agent] = row.get(agent, 0) + counted
    days = {p: tuple((d, per_day.get((p, d), 0)) for d in
                     (monday + timedelta(days=n) for n in range(today.weekday() + 1)))
            for p in seen | {p.name for p in known}}
    unreadable = frozenset(p.name for p in known
                           if p.name not in seen and not any(a.machine in machines_read for a in p.agents))
    return Usage(weeks[1], weeks[2], weeks[0], used, cache_read, days, tables, unreadable, agents=by_agent, agent_projects=by_agent_project)
