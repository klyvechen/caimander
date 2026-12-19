"""Roles come from the maintainers file and nowhere else (SPEC 16.11). The worker copies the file into `role_cache`; the web
process only reads it. A role is believed only while the copy is fresh (15 minutes).

What an edit by hand does: `users.role` is never read for a decision, so editing it does nothing. `role_cache` and
`synced_at` ARE read, so someone who can write the database (a web process that was broken into) can make themselves admin
with them, until the next sync overwrites both: at most one sync interval (ADR 0002 accepts this leftover risk). The sync also
ends the sessions of whoever had more than the file gives them."""
from caimander.hub import maintainers

from . import clock

MAX_AGE = 15 * 60               # a maintainer action is refused when the copy is older
YOUNG = 12 * 3600               # ... and when the session is older than this (the person signs in again)
RANK = {None: 0, "user": 0, "maintainer": 1, "admin": 2}


def fresh(conn, now):
    row = conn.execute("SELECT synced_at FROM maintainer_sync WHERE id = 1").fetchone()
    return bool(row and row["synced_at"]) and 0 <= now - clock.seconds(row["synced_at"]) <= MAX_AGE


def effective(conn, github_id, now):
    """'admin', 'maintainer' or 'user'. Never from `users.role`; a stale copy gives 'user' (fail closed)."""
    if not fresh(conn, now):
        return "user"
    row = conn.execute("SELECT role FROM role_cache WHERE github_id = ?", (github_id,)).fetchone()
    return row["role"] if row else "user"


def apply(conn, data, now):
    """Replace the copy with a file that passed validation. Whoever has less power than before (or than a hand edit gave)
    loses their sessions at once. All in one transaction."""
    wanted = maintainers.ids(data)
    conn.execute("BEGIN IMMEDIATE")
    try:
        before = {r["github_id"]: r["role"] for r in conn.execute("SELECT github_id, role FROM role_cache")}
        for r in conn.execute("SELECT github_id, role FROM users"):
            before[r["github_id"]] = max((before.get(r["github_id"]), r["role"]), key=lambda x: RANK[x])
        conn.execute("DELETE FROM role_cache")
        conn.executemany("INSERT INTO role_cache (github_id, role) VALUES (?, ?)", sorted(wanted.items()))
        conn.execute("UPDATE users SET role = 'user'")
        conn.executemany("UPDATE users SET role = ? WHERE github_id = ?", [(role, gid) for gid, role in wanted.items()])
        for gid, was in before.items():
            if RANK[wanted.get(gid)] < RANK[was]:
                conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE github_id = ?)", (gid,))
        conn.execute("UPDATE maintainer_sync SET synced_at = ?, refresh_requested = 0 WHERE id = 1", (clock.iso(now),))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def request_refresh(conn):
    """The admin interface's 'refresh now' (a later part): the worker syncs at its next look instead of waiting."""
    conn.execute("UPDATE maintainer_sync SET refresh_requested = 1 WHERE id = 1")


def refresh_requested(conn):
    return bool(conn.execute("SELECT refresh_requested FROM maintainer_sync WHERE id = 1").fetchone()["refresh_requested"])


def due(conn, now, every):
    """Time to sync: never synced, the interval has passed, a refresh was asked for, or the last sync is *in the future*
    (a clock that moved back, or a value written by hand) - that is no proof of anything."""
    row = conn.execute("SELECT synced_at, refresh_requested FROM maintainer_sync WHERE id = 1").fetchone()
    if row["refresh_requested"] or not row["synced_at"]:
        return True
    age = now - clock.seconds(row["synced_at"])
    return age < 0 or age >= every


def require(ctx, role):
    """For a route that needs `maintainer` or `admin`. Raises Reject(forbidden | roles_stale | reauth_required)."""
    from .app import Reject
    github_id = ctx.db.execute("SELECT github_id FROM users WHERE id = ?", (ctx.user_id,)).fetchone()["github_id"]
    if not fresh(ctx.db, ctx.now):
        raise Reject("roles_stale")
    if RANK[effective(ctx.db, github_id, ctx.now)] < RANK[role]:
        raise Reject("forbidden")
    created = ctx.db.execute("SELECT created FROM sessions WHERE token_hash = ?", (ctx.session_hash,)).fetchone()["created"]
    if ctx.now - clock.seconds(created) >= YOUNG:
        raise Reject("reauth_required")
    return github_id
