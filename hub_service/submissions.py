"""Submissions and their ownership (SPEC 16.15): drafts, the checks on arrival, ids, the states and the moves between them. No
answer here ever holds a piece of the submitted text: a problem is a place in the file and a fixed key, nothing the writer chose."""
import contextlib
import hashlib
import json
import re

from caimander.hub import cli, scan, schema
from caimander.i18n import t

from . import clock, db
from .app import Reject, Route

LICENCE = schema.LICENSE
NOTICE_VERSION = "1"            # the version of the privacy notice a submitter accepts (the notice itself comes with S12)
RESERVE_SECONDS = 30 * 86400
LIVE = ("draft", "pending", "returned", "approved", "pr_open", "scan_failed", "closed")     # states in which an id is in use
MAX_RESERVED = 10               # ids one account holds at once

# state -> the states it may move to (ADR 0002 section 3). Anything else is refused.
MOVES = {
    "draft": {"pending", "withdrawn"},
    "pending": {"returned", "approved", "scan_failed", "withdrawn", "closed"},
    "returned": {"draft", "withdrawn"},
    "approved": {"pr_open", "scan_failed", "pending", "draft", "closed"},     # a change by the owner makes it a draft again; pending only by the worker's own stop
    "pr_open": {"published", "closed"},
    "scan_failed": {"draft", "withdrawn"},
    "closed": {"draft", "withdrawn"},
    "published": set(),
    "withdrawn": set(),
}
EDITABLE = ("draft", "returned", "approved", "scan_failed")        # a change makes it a draft again; an approved one must then be submitted again
WITHDRAWABLE = ("draft", "pending", "returned", "scan_failed", "closed")
ID_PARAM = re.compile(r"[0-9]{1,12}")


def move(conn, row, new_state, now):
    """The one place a state changes. Raises Reject(invalid_state) for a move that is not in MOVES."""
    if new_state not in MOVES.get(row["state"], ()):
        raise Reject("invalid_state")
    conn.execute("UPDATE submissions SET state = ?, updated = ? WHERE id = ?", (new_state, clock.iso(now), row["id"]))


def revoke(config, row, reason):
    """Tell the off-machine record that the approval of this hash no longer stands. Reject(record_unavailable) when it cannot be
    told: nothing that leaves `approved` does so unseen."""
    from . import record
    try:
        record.send(config.appender_socket, {"kind": "revoke", "submission": row["id"], "workflow": row["workflow_id"], "content_hash": row["content_hash"], "reason": reason})
    except record.Unavailable:
        raise Reject("record_unavailable")


def canonical(data):
    """The exact bytes that would become workflow.json: what the queue shows, and what the hash is of."""
    try:
        return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    except UnicodeEncodeError:                                    # a lone surrogate cannot be written as UTF-8: it stays as an escape
        return (json.dumps(data, ensure_ascii=True, indent=2) + "\n").encode("ascii")


def check(data):
    """[(where, key, params)] for a workflow object: the format (SPEC 15.1) and then the scan, like `caimander hub check`.
    Nothing the writer typed is in it: an unknown field is named by no place."""
    problems = []
    raw = canonical(data)
    if len(raw) > schema.MAX_BYTES:
        problems.append(("", "hub.too_big", {"limit": schema.MAX_BYTES // 1024}))
    for p in schema.validate(data):
        problems.append(("" if p.key == "hub.unknown_field" else p.where, p.key, p.params))
    if not problems:
        problems = [(where, "hub.danger", {"rule": rule, "why": t("hub.rule." + rule)}) for where, rule in cli._scan_all(data)]
    return problems


def describe(problems):
    """The answer form: a place, the key, and the one-line message of the command line (in the service's language)."""
    return [{"where": where, "key": key, "message": t(key, **params)} for where, key, params in problems]


def prepare(data, login):
    """(bytes, hash, problems, claimed): the author is set from the session whatever was sent, and `contributors` keeps only the
    submitter; any other login is held back for a maintainer to confirm (SPEC 16.15)."""
    data = dict(data)
    data["author"] = login
    claimed = []
    if isinstance(data.get("contributors"), list):
        for entry in data["contributors"]:
            if isinstance(entry, str) and schema.LOGIN.fullmatch(entry) and entry.lower() != login.lower() and entry not in claimed:
                claimed.append(entry)
        data["contributors"] = [login] if any(isinstance(x, str) and x.lower() == login.lower() for x in data["contributors"]) else []
    raw = canonical(data)
    return raw, hashlib.sha256(raw).hexdigest(), check(data), claimed[:schema.MAX_CONTRIBUTORS]


def release_expired(conn, now):
    conn.execute("DELETE FROM reservations WHERE expires <= ?", (clock.iso(now),))


def reserve(conn, user_id, github_id, workflow_id, now):
    """The id is the user's for 30 days from now, or Reject(id_taken): the same answer whether it is in git, held by someone,
    in somebody's submission, or the user's own already (they edit that one)."""
    release_expired(conn, now)
    owner = conn.execute("SELECT owner_github_id FROM workflow_owners WHERE workflow_id = ?", (workflow_id,)).fetchone()
    if owner is not None and owner[0] != github_id:                 # from git (no owner) or somebody else's
        raise Reject("id_taken")
    held = conn.execute("SELECT user_id FROM reservations WHERE workflow_id = ?", (workflow_id,)).fetchone()
    if held is not None and held[0] != user_id:
        raise Reject("id_taken")
    marks = ",".join("?" * len(LIVE))
    if conn.execute("SELECT 1 FROM submissions WHERE workflow_id = ? AND state IN (%s)" % marks, (workflow_id,) + LIVE).fetchone():
        raise Reject("id_taken")
    if held is None and conn.execute("SELECT COUNT(*) FROM reservations WHERE user_id = ?", (user_id,)).fetchone()[0] >= MAX_RESERVED:
        raise Reject("too_many_reserved")
    conn.execute("INSERT OR REPLACE INTO reservations (workflow_id, user_id, expires) VALUES (?, ?, ?)",
                 (workflow_id, user_id, clock.iso(now + RESERVE_SECONDS)))


def touch(conn, user_id, workflow_id, now):
    conn.execute("UPDATE reservations SET expires = ? WHERE workflow_id = ? AND user_id = ?", (clock.iso(now + RESERVE_SECONDS), workflow_id, user_id))


@contextlib.contextmanager
def counted(ctx, kind):
    """The intake guard and the write in one transaction (SPEC 16.12). A refusal that comes **after** the guard (an id that is
    taken, a file that fails the check, a state that does not allow it) rolls the transaction back, and the use of the rate rule
    the guard counted is counted again outside it: a try that is refused still costs one. A refusal of the guard itself
    (a cap, a block, the rate rule) is not counted twice."""
    ctx.charged = None
    try:
        with db.immediate(ctx.db):
            ctx.intake(kind)
            yield
    except Reject as refused:
        if ctx.charged and refused.code != "rate_limited":
            rule, ctx.charged = ctx.charged, None
            try:
                ctx.limit(rule)
            except Reject:
                pass                                              # at the limit already: the refusal that was meant stands
        raise


def _login(ctx):
    return ctx.db.execute("SELECT login, github_id FROM users WHERE id = ?", (ctx.user_id,)).fetchone()


def _workflow(ctx, fields):
    """The workflow object of the body; the body has exactly `fields`. bad_workflow when it is not an object with a good id."""
    body = ctx.json or {}
    if set(body) != set(fields):
        raise Reject("bad_workflow")
    data = body.get("workflow")
    if not isinstance(data, dict) or not isinstance(data.get("id"), str) or not schema.ID.fullmatch(data["id"]):
        raise Reject("bad_workflow")
    return data


def _mine(ctx, sid):
    """The caller's own submission. A number that is not one, one that does not exist and one that is somebody else's are
    the same answer, so nobody learns which ids exist."""
    if not ID_PARAM.fullmatch(sid):
        raise Reject("not_found")
    row = ctx.db.execute("SELECT * FROM submissions WHERE id = ? AND user_id = ?", (int(sid), ctx.user_id)).fetchone()
    if row is None:
        raise Reject("not_found")
    return row


def _shape(row, problems=None):
    shown = {"id": row["id"], "workflow_id": row["workflow_id"], "state": row["state"], "content_hash": row["content_hash"],
             "created": row["created"], "updated": row["updated"], "licence_at": row["licence_at"], "notice_version": row["notice_version"],
             "close_reason": row["close_reason"] if row["state"] == "closed" else None}
    stored = problems if problems is not None else json.loads(row["scan_result"] or "[]")
    shown["problems"] = stored
    return shown


def _store_problems(problems):
    return json.dumps(describe(problems), separators=(",", ":"))


def create(ctx):
    data = _workflow(ctx, ("workflow",))
    who = _login(ctx)
    raw, digest, problems, claimed = prepare(data, who["login"])
    if len(raw) > schema.MAX_BYTES:
        raise Reject("bad_workflow")
    now = clock.iso(ctx.now)
    with counted(ctx, "draft"):
        reserve(ctx.db, ctx.user_id, who["github_id"], data["id"], ctx.now)
        cursor = ctx.db.execute(
            "INSERT INTO submissions (user_id, state, workflow, content_hash, scan_result, created, updated, workflow_id, claimed) "
            "VALUES (?, 'draft', ?, ?, ?, ?, ?, ?, ?)",
            (ctx.user_id, raw, digest, _store_problems(problems), now, now, data["id"], json.dumps(claimed)))
        row = ctx.db.execute("SELECT * FROM submissions WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return 201, _shape(row)


def replace(ctx, sid):
    """PUT: the whole workflow again. Whatever it was (returned, approved, failed the scan), it is a draft again and must be
    submitted again: the checks, the licence and the notice are then made once more."""
    row = _mine(ctx, sid)
    data = _workflow(ctx, ("workflow",))
    if data["id"] != row["workflow_id"]:
        raise Reject("bad_workflow")                              # the id is the one that was reserved
    who = _login(ctx)
    raw, digest, problems, claimed = prepare(data, who["login"])
    if len(raw) > schema.MAX_BYTES:
        raise Reject("bad_workflow")
    with counted(ctx, "edit"):
        row = _mine(ctx, sid)                                         # the state is judged here, inside: it may have changed meanwhile
        if row["state"] not in EDITABLE:
            raise Reject("invalid_state")
        if row["state"] == "approved":
            if digest == row["content_hash"]:
                raise Reject("unchanged")                             # the same text changes nothing, and does not take the approval away
            revoke(ctx.config, row, "edited")
        if row["state"] != "draft":
            move(ctx.db, row, "draft", ctx.now)
        ctx.db.execute("UPDATE submissions SET workflow = ?, content_hash = ?, scan_result = ?, claimed = ?, confirmed = '[]', confirmed_by = '[]', updated = ? WHERE id = ?",
                       (raw, digest, _store_problems(problems), json.dumps(claimed), clock.iso(ctx.now), row["id"]))
        touch(ctx.db, ctx.user_id, row["workflow_id"], ctx.now)
        row = ctx.db.execute("SELECT * FROM submissions WHERE id = ?", (row["id"],)).fetchone()
    return 200, _shape(row)


def submit(ctx, sid):
    row = _mine(ctx, sid)
    body = ctx.json or {}
    if set(body) != {"licence", "notice_version"}:
        raise Reject("licence_required")
    if body["licence"] != LICENCE:
        raise Reject("licence_required")                           # the statement itself, made by the submitter, never assumed
    if body["notice_version"] != NOTICE_VERSION:
        raise Reject("notice_required")                            # the version of the notice that is current
    if row["state"] != "draft":
        raise Reject("invalid_state")
    who = _login(ctx)
    with counted(ctx, "submit"):
        row = _mine(ctx, sid)
        if row["state"] != "draft":
            raise Reject("invalid_state")
        # The author is the login the account has now (it may have been renamed since the draft); the file and its hash follow.
        data = json.loads(bytes(row["workflow"]).decode("utf-8"))
        data["author"] = who["login"]
        if data.get("contributors"):
            data["contributors"] = [who["login"]]
        raw = canonical(data)
        digest = hashlib.sha256(raw).hexdigest()
        last = ctx.db.execute("SELECT returned_hash FROM submissions WHERE user_id = ? AND workflow_id = ? AND returned_hash IS NOT NULL AND returned_hash != '' "
                              "ORDER BY id DESC LIMIT 1", (ctx.user_id, row["workflow_id"])).fetchone()
        if last is not None and last["returned_hash"] == digest:
            raise Reject("unchanged")                              # it was returned as it is (also after a withdraw and a new draft)
        problems = check(data)                                     # again, with today's rules, on the bytes that will be kept
        if problems:
            raise Reject("check_failed", problems=describe(problems))
        now = clock.iso(ctx.now)
        move(ctx.db, row, "pending", ctx.now)
        ctx.db.execute("UPDATE submissions SET workflow = ?, content_hash = ?, licence_at = ?, notice_version = ?, scan_result = '[]' WHERE id = ?",
                       (raw, digest, now, NOTICE_VERSION, row["id"]))
        ctx.db.execute("INSERT INTO consents (user_id, notice_version, at) VALUES (?, ?, ?)", (ctx.user_id, NOTICE_VERSION, now))
        touch(ctx.db, ctx.user_id, row["workflow_id"], ctx.now)
        row = ctx.db.execute("SELECT * FROM submissions WHERE id = ?", (row["id"],)).fetchone()
    return 200, _shape(row)


def withdraw(ctx, sid):
    row = _mine(ctx, sid)
    if row["state"] not in WITHDRAWABLE:
        raise Reject("invalid_state")
    with db.immediate(ctx.db):
        row = _mine(ctx, sid)
        if row["state"] not in WITHDRAWABLE:
            raise Reject("invalid_state")
        move(ctx.db, row, "withdrawn", ctx.now)
        # Only the hash and the state are kept; the id is free for anyone at once.
        ctx.db.execute("UPDATE submissions SET workflow = x'', scan_result = '[]', claimed = '[]' WHERE id = ?", (row["id"],))
        ctx.db.execute("DELETE FROM reservations WHERE workflow_id = ? AND user_id = ?", (row["workflow_id"], ctx.user_id))
        row = ctx.db.execute("SELECT * FROM submissions WHERE id = ?", (row["id"],)).fetchone()
    return 200, _shape(row)


def read_one(ctx, sid):
    row = _mine(ctx, sid)
    shown = _shape(row)
    review = ctx.db.execute("SELECT reason FROM reviews WHERE submission_id = ? AND decision = 'return' ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
    shown["return_reason"] = review["reason"] if review and row["state"] in ("returned", "draft") else None
    shown["workflow"] = json.loads(row["workflow"])                # the person's own text, to fill the edit form from the server (the author is theirs)
    return 200, shown


def read_all(ctx):
    """The caller's own, newest first, 100 at a time; `before=<id>` asks for the page after the one that ended at that id."""
    before = ctx.query.get("before")
    if before is not None and not ID_PARAM.fullmatch(before):
        raise Reject("not_found")
    rows = ctx.db.execute("SELECT * FROM submissions WHERE user_id = ? AND id < ? ORDER BY id DESC LIMIT 100",
                          (ctx.user_id, int(before) if before else 10 ** 13)).fetchall()
    return 200, {"submissions": [{k: v for k, v in _shape(r).items() if k != "problems"} for r in rows],
                 "next_before": rows[-1]["id"] if len(rows) == 100 else None}


def _with_id(handler):
    return lambda ctx: handler(ctx, ctx.route_args[0])


ROUTES = {
    ("POST", "/api/submissions"): Route(create),
    ("GET", "/api/submissions"): Route(read_all),
    ("GET", "/api/submissions/{id}"): Route(_with_id(read_one)),
    ("PUT", "/api/submissions/{id}"): Route(_with_id(replace)),
    ("POST", "/api/submissions/{id}/submit"): Route(_with_id(submit)),
    ("POST", "/api/submissions/{id}/withdraw"): Route(_with_id(withdraw)),
}


def approved_hash(conn, submission_id):
    """The hash a maintainer approved and that still stands: the submission is `approved` and the file has not changed since.
    None otherwise (a change after approval clears it by changing the state and the hash)."""
    row = conn.execute("SELECT state, content_hash FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if row is None or row["state"] != "approved":
        return None
    review = conn.execute("SELECT hash_approved FROM reviews WHERE submission_id = ? AND decision = 'approve' ORDER BY id DESC LIMIT 1", (submission_id,)).fetchone()
    return row["content_hash"] if review and review["hash_approved"] == row["content_hash"] else None
