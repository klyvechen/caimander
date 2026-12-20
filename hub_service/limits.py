"""Rate limits, caps, the pause switch and the intake guard (SPEC 16.12). Limits are sliding windows kept in `rate_events`,
keyed by the daily keyed hash of the address or by the account; they are stricter for a new account."""
from . import blocks, clock

# rule: (how many, in how many seconds, counted by "address" or "account")
RULES = {"draft": (30, 3600, "account"), "signin": (20, 600, "address"), "search": (20, 60, "account"), "like": (60, 60, "account"),
         "submit": (10, 3600, "account"), "submit_new": (3, 3600, "account"),
         "export": (5, 3600, "account"), "delete_account": (3, 3600, "account")}
NEW_ACCOUNT = 30 * 86400         # a GitHub account younger than this gets the stricter rule
MAX_DRAFTS, MAX_PENDING, MAX_QUEUE = 5, 3, 50
KEEP = max(window for _, window, _ in RULES.values())     # a counter is kept as long as the longest window needs it, no longer


def take(conn, rule, key, now):
    """(True, 0) and the event is counted, or (False, seconds until it would pass). A refused try is not counted. Inside a
    transaction the caller already opened (`db.immediate`) it joins that one and the caller commits; with none open it makes its
    own."""
    count, window, _ = RULES[rule]
    start = now - window
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM rate_events WHERE rule = ? AND key = ? AND at <= ?", (rule, key, start))
        used, oldest = conn.execute("SELECT COUNT(*), MIN(at) FROM rate_events WHERE rule = ? AND key = ?", (rule, key)).fetchone()
        if used >= count:
            result = (False, max(1, oldest + window - now))
        else:
            conn.execute("INSERT INTO rate_events (rule, key, at) VALUES (?, ?, ?)", (rule, key, now))
            result = (True, 0)
        if own:
            conn.execute("COMMIT")
        return result
    except BaseException:
        if own:
            conn.execute("ROLLBACK")
        raise


def prune(conn, now):
    conn.execute("DELETE FROM rate_events WHERE at <= ?", (now - KEEP,))


def paused(conn):
    return bool(conn.execute("SELECT paused FROM intake_state WHERE id = 1").fetchone()["paused"])


def set_paused(conn, value, now, actor):
    """The switch of the admin interface (a later part). Written to the audit log in the same go."""
    from . import audit
    conn.execute("UPDATE intake_state SET paused = ?, changed_at = ? WHERE id = 1", (1 if value else 0, clock.iso(now)))
    audit.write(conn, now, actor, "pause" if value else "resume")


def intake(ctx, kind):
    """The guard of every route that takes something in (`kind` is `draft` to make one, `edit` to change one that exists, or
    `submit`). **Call it and write the row inside one `db.immediate(conn)`**, or two requests at once both pass the cap. Refuses with one fixed code each:
    intake_paused, account_refused (a block, whatever the reason), account_too_new, too_many_drafts, too_many_pending,
    queue_full, rate_limited. Reading, signing in and the maintainers' work do not call it."""
    from .app import Reject
    conn = ctx.db
    if paused(conn):
        raise Reject("intake_paused")
    user = conn.execute("SELECT github_id, github_created FROM users WHERE id = ?", (ctx.user_id,)).fetchone()
    if blocks.is_blocked(conn, ctx.config.id_hash_key, user["github_id"]):
        raise Reject("account_refused")
    try:
        age = ctx.now - clock.seconds(user["github_created"])
    except (ValueError, TypeError, OverflowError):
        raise Reject("account_too_new")                         # no readable creation date: fail closed, the same fixed code
    if age < ctx.config.min_account_days * 86400:
        raise Reject("account_too_new")
    count = lambda sql, *a: conn.execute(sql, a).fetchone()[0]
    if kind in ("draft", "edit"):
        # The cap is on making a new one: changing a draft when the account already has 5 is not a new draft.
        if kind == "draft" and count("SELECT COUNT(*) FROM submissions WHERE user_id = ? AND state IN ('draft', 'returned')", ctx.user_id) >= MAX_DRAFTS:
            raise Reject("too_many_drafts")
        ctx.limit("draft")
        ctx.charged = "draft"
        return
    if count("SELECT COUNT(*) FROM submissions WHERE user_id = ? AND state = 'pending'", ctx.user_id) >= MAX_PENDING:
        raise Reject("too_many_pending")
    if count("SELECT COUNT(*) FROM submissions WHERE state = 'pending'") >= MAX_QUEUE:
        raise Reject("queue_full")
    rule = "submit_new" if age < NEW_ACCOUNT else "submit"
    ctx.limit(rule)
    ctx.charged = rule
