"""Blocked accounts (SPEC 16.12). A block is kept as a keyed hash of the GitHub numeric id (the key never changes: rotating it
would unblock everybody), is written to the off-machine record **first**, and is enforced at sign-in, on every request of an
existing session and at every intake route. The refusal never says why."""
import hashlib
import hmac

from . import audit, clock, record

REASONS = ("spam", "abuse", "other")


def id_hash(key, github_id):
    return hmac.new(hmac.new(key.encode(), b"ids", hashlib.sha256).digest(), str(int(github_id)).encode(), hashlib.sha256).hexdigest()


class NoKey(Exception):
    """There is no id-hash key, so nobody can say who is blocked: an error, never "nobody is"."""


def is_blocked(conn, key, github_id):
    if not key:
        raise NoKey()
    return conn.execute("SELECT 1 FROM blocks WHERE id_hash = ?", (id_hash(key, github_id),)).fetchone() is not None


def block(conn, config, github_id, reason, now, actor):
    """Off the machine first (record.Unavailable if it cannot: nothing is changed), then the table, the sessions and the audit."""
    if reason not in REASONS:
        raise ValueError("reason")
    h = id_hash(config.id_hash_key, github_id)
    record.send(config.appender_socket, {"kind": "block", "id_hash": h, "reason": reason})
    conn.execute("INSERT OR REPLACE INTO blocks (id_hash, reason_code, at) VALUES (?, ?, ?)", (h, reason, clock.iso(now)))
    conn.execute("DELETE FROM sessions WHERE user_id IN (SELECT id FROM users WHERE github_id = ?)", (github_id,))
    audit.write(conn, now, actor, "block", _target(conn, github_id))


def unblock(conn, config, github_id, now, actor):
    h = id_hash(config.id_hash_key, github_id)
    record.send(config.appender_socket, {"kind": "unblock", "id_hash": h})
    conn.execute("DELETE FROM blocks WHERE id_hash = ?", (h,))
    audit.write(conn, now, actor, "unblock", _target(conn, github_id))


def _target(conn, github_id):
    row = conn.execute("SELECT id FROM users WHERE github_id = ?", (github_id,)).fetchone()
    return "user:%d" % row["id"] if row else ""
