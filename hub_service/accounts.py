"""Deleting, exporting and expiring accounts (SPEC 16.19, ADR 0002 section 9).

**The order is the rule.** What leaves the machine goes first (the `deletion` line of the off-machine record, and a `revoke` for every
approval that stood); if the record does not answer, nothing is changed (fail closed) and the same call can be made again. Then one
database write removes the person. Nothing here talks to GitHub: a pull request that is already open belongs to the worker, which
closes any pull request of the bot that no row has and deletes its branch in the fork (SPEC 16.17), so deleting the rows is enough.
This module never prints or logs a name, and the export holds only the caller's own data."""
import json

from . import audit, auth, blocks, clock, db, log, record, submissions
from .app import Reject, Route

INACTIVE = 730 * 86400          # an account with no sign-in for 24 months (730 days) is deleted
DRAFT_KEEP = 90 * 86400         # a draft or a returned submission not touched for 90 days is deleted
LOG_KEEP = 730 * 86400          # audit entries, reviews and the deletion ledger are kept 2 years
BATCH = 50                      # accounts deleted in one round of the worker
MAX_EXPORT = 200                # submissions in one export (newest first); `truncated` says when there were more
CONFIRM = "delete"              # the body of DELETE /api/me


def _ledger(config, github_id):
    return blocks.id_hash(config.id_hash_key, github_id)


def _tell_record(conn, config, user):
    """Everything that must be on the off-machine record before the rows go. Reject(record_unavailable) when it cannot be."""
    try:
        for row in conn.execute("SELECT * FROM submissions WHERE user_id = ? AND state = 'approved'", (user["id"],)).fetchall():
            submissions.revoke(config, row, "closed")              # its approval no longer stands (the same rule as a block)
        record.send(config.appender_socket, {"kind": "deletion", "id_hash": _ledger(config, user["github_id"])})
    except record.Unavailable:
        raise Reject("record_unavailable")


def erase_rows(conn, key, user, now, actor):
    """The database part, inside a transaction the caller opened: the person's rows go (their sessions, consent, submissions with
    the reviews and notes on them, reservations, likes and favourites go with the user row), what other people's rows hold of them
    is made anonymous, and the keyed hash goes into the deletion ledger. Returns nothing."""
    uid, gid = user["id"], user["github_id"]
    h = blocks.id_hash(key, gid)
    if conn.execute("SELECT 1 FROM submissions WHERE user_id = ? AND state IN ('approved', 'pr_open')", (uid,)).fetchone():
        conn.execute("UPDATE stray_check SET due = 1")        # the worker looks for the pull request left behind, though no submission names it any more
    conn.execute("UPDATE workflow_owners SET owner_github_id = NULL WHERE owner_github_id = ?", (gid,))       # "no owner": maintainers only
    conn.execute("UPDATE reviews SET maintainer_id = 0 WHERE maintainer_id = ?", (gid,))
    conn.execute("UPDATE pr_notes SET github_id = 0 WHERE github_id = ?", (gid,))
    for row in conn.execute("SELECT id, confirmed_by FROM submissions WHERE confirmed_by LIKE ?", ("%" + str(gid) + "%",)).fetchall():
        try:
            ids = json.loads(row["confirmed_by"])
        except ValueError:
            continue
        if gid in ids:
            conn.execute("UPDATE submissions SET confirmed_by = ? WHERE id = ?", (json.dumps([0 if i == gid else i for i in ids]), row["id"]))
    conn.execute("UPDATE audit SET actor = 'deleted' WHERE actor IN (?, ?, ?, ?, ?)",
                 ("user:%d" % uid, "maintainer:%d" % uid, "admin:%d" % uid, "maintainer:gh:%d" % gid, "admin:gh:%d" % gid))
    conn.execute("UPDATE audit SET target = NULL WHERE target = ?", ("user:%d" % uid,))
    conn.execute("DELETE FROM rate_events WHERE key = ?", ("u:%d" % uid,))
    conn.execute("INSERT OR REPLACE INTO deletions (id_hash, at) VALUES (?, ?)", (h, clock.iso(now)))
    audit.write(conn, now, actor, "delete_account", "idhash:" + h[:12])
    conn.execute("DELETE FROM users WHERE id = ?", (uid,))


def delete_account(conn, config, user, now, actor):
    """Record first, then the rows (one transaction)."""
    _tell_record(conn, config, user)
    with db.immediate(conn):
        erase_rows(conn, config.id_hash_key, user, now, actor)


def purge(conn, config, now):
    """The worker's round: accounts with no sign-in for 24 months, at most BATCH. A record that does not answer stops the round (the
    next one tries again). Returns how many were deleted."""
    cutoff = clock.iso(now - INACTIVE)
    done = 0
    for user in conn.execute("SELECT id, github_id FROM users WHERE COALESCE(last_signin, created) < ? ORDER BY id LIMIT ?", (cutoff, BATCH)).fetchall():
        try:
            delete_account(conn, config, user, now, "system")
        except Reject:
            log.logger.error("purge stopped", exc_info=(Reject, None, None))
            break
        done += 1
    return done


def prune(conn, now):
    """What is kept for a time and no longer: drafts and returned submissions after 90 days, audit entries, reviews and the deletion
    ledger after 2 years (the ledger needs to outlive the backups it protects against: 30 days). Returns nothing."""
    with db.immediate(conn):
        conn.execute("DELETE FROM submissions WHERE state IN ('draft', 'returned') AND updated < ?", (clock.iso(now - DRAFT_KEEP),))
        conn.execute("DELETE FROM audit WHERE at < ?", (clock.iso(now - LOG_KEEP),))
        conn.execute("DELETE FROM reviews WHERE at < ?", (clock.iso(now - LOG_KEEP),))
        conn.execute("DELETE FROM deletions WHERE at < ?", (clock.iso(now - LOG_KEEP),))


def reapply(conn, key, records, now):
    """After a restore from a backup older than some deletions or blocks (SPEC 16.19): apply the off-machine record's `deletion`,
    `block` and `unblock` lines in file order. A deletion removes an account only if it was made **before** the line (a person who
    deleted and then signed up again keeps the new account). Returns (accounts deleted, blocks applied, unblocks applied)."""
    deleted = marked = lifted = 0
    for line in records:
        kind, h = line.get("kind"), line.get("id_hash")
        if kind not in ("deletion", "block", "unblock") or not isinstance(h, str):
            continue
        if kind == "block":
            conn.execute("INSERT OR REPLACE INTO blocks (id_hash, reason_code, at) VALUES (?, ?, ?)", (h, line.get("reason", "other"), line.get("at") or clock.iso(now)))
            marked += 1
        elif kind == "unblock":
            conn.execute("DELETE FROM blocks WHERE id_hash = ?", (h,))
            lifted += 1
        else:
            at = line.get("at") or clock.iso(now)
            for user in conn.execute("SELECT id, github_id, created FROM users WHERE created <= ?", (at,)).fetchall():
                if blocks.id_hash(key, user["github_id"]) == h:
                    with db.immediate(conn):
                        erase_rows(conn, key, user, now, "system")
                    deleted += 1
    return deleted, marked, lifted


# ---- routes -------------------------------------------------------------------------------------------------------------------

def _own(ctx):
    return ctx.db.execute("SELECT * FROM users WHERE id = ?", (ctx.user_id,)).fetchone()


def preview(ctx):
    """GET /api/me/deletion: what a deletion would remove and what it cannot (numbers only, no text)."""
    user = _own(ctx)
    count = lambda sql, *a: ctx.db.execute(sql, a).fetchone()[0]
    states = {r["state"]: r["n"] for r in ctx.db.execute("SELECT state, COUNT(*) AS n FROM submissions WHERE user_id = ? GROUP BY state", (ctx.user_id,))}
    return 200, {
        "removed": {"submissions": sum(states.get(s, 0) for s in ("draft", "pending", "returned", "approved", "scan_failed", "closed", "withdrawn")),
                    "likes": count("SELECT COUNT(*) FROM likes WHERE user_id = ?", ctx.user_id),
                    "favourites": count("SELECT COUNT(*) FROM favourites WHERE user_id = ?", ctx.user_id),
                    "reservations": count("SELECT COUNT(*) FROM reservations WHERE user_id = ?", ctx.user_id)},
        "stays_public": {"open_pull_requests": states.get("pr_open", 0), "published": states.get("published", 0),
                         "owned_workflows": count("SELECT COUNT(*) FROM workflow_owners WHERE owner_github_id = ?", user["github_id"])},
        "stays_on_record": {"deletion_hash": True, "approvals_of_maintainers": ctx.db.execute("SELECT 1 FROM reviews WHERE maintainer_id = ? LIMIT 1", (user["github_id"],)).fetchone() is not None},
    }


def delete_me(ctx):
    """DELETE /api/me with the body {"confirm": "delete"}: the record first, then the rows; the session cookie is cleared."""
    if not isinstance(ctx.json, dict) or set(ctx.json) != {"confirm"} or ctx.json["confirm"] != CONFIRM:
        raise Reject("confirm_required")
    ctx.limit("delete_account")
    user = _own(ctx)
    delete_account(ctx.db, ctx.config, user, ctx.now, "deleted")
    ctx.headers.append(auth.cookie(auth.SESSION_COOKIE, "deleted", 0))
    return 200, {"deleted": True}


def _text(raw):
    try:
        return json.loads(bytes(raw).decode("utf-8")) if raw else None
    except (ValueError, UnicodeDecodeError):
        return None


def export(ctx):
    """GET /api/me/export: the caller's own fields and submissions. Nothing of anybody else: not a maintainer's number, not the
    notes maintainers took from a pull request, not another person's rows."""
    ctx.limit("export")
    user = _own(ctx)
    q = lambda sql, *a: ctx.db.execute(sql, a).fetchall()
    rows = q("SELECT * FROM submissions WHERE user_id = ? ORDER BY id DESC LIMIT ?", ctx.user_id, MAX_EXPORT + 1)
    shown = []
    for row in rows[:MAX_EXPORT]:
        said = q("SELECT decision, reason, at FROM reviews WHERE submission_id = ? ORDER BY id", row["id"])
        shown.append({"id": row["id"], "workflow_id": row["workflow_id"], "state": row["state"], "content_hash": row["content_hash"], "created": row["created"],
                      "updated": row["updated"], "licence_at": row["licence_at"], "notice_version": row["notice_version"],
                      "close_reason": row["close_reason"] if row["state"] == "closed" else None, "workflow": _text(row["workflow"]),
                      "problems": json.loads(row["scan_result"] or "[]"),
                      "reviews": [{"decision": r["decision"], "reason": r["reason"] if r["decision"] == "return" else None, "at": r["at"]} for r in said]})
    return 200, {
        "account": {"id": user["id"], "github_id": user["github_id"], "login": user["login"], "github_created": user["github_created"],
                    "created": user["created"], "last_signin": user["last_signin"]},
        "consents": [{"notice_version": r["notice_version"], "at": r["at"]} for r in q("SELECT notice_version, at FROM consents WHERE user_id = ? ORDER BY at", ctx.user_id)],
        "submissions": shown, "truncated": len(rows) > MAX_EXPORT,
        "reservations": [{"workflow_id": r["workflow_id"], "expires": r["expires"]} for r in q("SELECT workflow_id, expires FROM reservations WHERE user_id = ? ORDER BY workflow_id", ctx.user_id)],
        "likes": [r[0] for r in q("SELECT workflow_id FROM likes WHERE user_id = ? ORDER BY workflow_id", ctx.user_id)],
        "favourites": [r[0] for r in q("SELECT workflow_id FROM favourites WHERE user_id = ? ORDER BY workflow_id", ctx.user_id)],
        "owned_workflows": [r[0] for r in q("SELECT workflow_id FROM workflow_owners WHERE owner_github_id = ? ORDER BY workflow_id", user["github_id"])],
        "audit": [{"at": r["at"], "action": r["action"], "target": r["target"]} for r in q(
            "SELECT at, action, target FROM audit WHERE actor IN (?, ?, ?, ?, ?) ORDER BY id DESC LIMIT 500",
            "user:%d" % user["id"], "maintainer:%d" % user["id"], "admin:%d" % user["id"], "maintainer:gh:%d" % user["github_id"], "admin:gh:%d" % user["github_id"])],
    }


ROUTES = {
    ("GET", "/api/me/deletion"): Route(preview),
    ("DELETE", "/api/me"): Route(delete_me),
    ("GET", "/api/me/export"): Route(export),
}
