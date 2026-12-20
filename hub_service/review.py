"""The review queue (SPEC 16.16): what a maintainer sees, approves, returns and confirms. Only here does contributed text leave the
service, and only in the framed form of SPEC 15.7."""
import hashlib
import json
import re

from caimander.hub import aiseo, scan, schema

from . import audit, clock, db, record, submissions
from .app import Reject, Route

HEX = re.compile(r"[0-9a-f]{64}")
GRAM = 12                       # a reason that repeats this many characters of the submission in a row quotes it
REASON_MAX = 300
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f  ]")
before_write = None             # a test sets it: called between the first role check and the write transaction


def _norm(text):
    return " ".join(text.lower().split())


def reason_ok(reason, data):
    """A reason names a place and a rule and never quotes: no run of 12 characters of any text of the file (case and spaces
    ignored), nothing the scan refuses, no control character, at most 300 characters."""
    if not isinstance(reason, str) or not reason.strip() or len(reason) > REASON_MAX or _CONTROL.search(reason):
        return False
    if scan.rules_hit(reason):
        return False
    plain = _norm(reason)
    grams = set()
    for _, text in schema.strings(data):
        text = _norm(text)
        grams.update(text[i:i + GRAM] for i in range(len(text) - GRAM + 1))
    return not any(plain[i:i + GRAM] in grams for i in range(len(plain) - GRAM + 1))


def _pending(ctx, sid):
    if not submissions.ID_PARAM.fullmatch(sid):
        raise Reject("not_found")
    row = ctx.db.execute("SELECT s.*, u.github_id AS submitter FROM submissions s JOIN users u ON u.id = s.user_id WHERE s.id = ?", (int(sid),)).fetchone()
    if row is None:
        raise Reject("not_found")
    return row


def _not_own(ctx, row, github_id):
    if row["submitter"] == github_id:                  # judged on the numeric id: a renamed login is still the same person
        raise Reject("own_submission")


def _data(row):
    return json.loads(bytes(row["workflow"]).decode("utf-8"))


def _claims(row):
    claimed, confirmed = json.loads(row["claimed"]), json.loads(row["confirmed"])
    return [(login, login in confirmed) for login in claimed]


def _view(conn, row):
    """The text of the submission in both languages, framed (SPEC 15.7) with the claimed contributors inside the frame too, so
    nothing a stranger wrote is outside it."""
    data = _data(row)
    out = {}
    for key, lang, _ in aiseo.LANGS:
        lines = aiseo.workflow_lines(data, key, lang)
        claims = _claims(row)
        if claims:
            lines += ["", "claimed contributors:"] + ["%d. %s (%s)" % (i + 1, login, "confirmed" if ok else "not confirmed") for i, (login, ok) in enumerate(claims)]
        said = conn.execute("SELECT github_id, body FROM pr_comments WHERE submission_id = ? ORDER BY comment_id", (row["id"],)).fetchall()
        if said:                                           # what a maintainer wrote on the pull request: data, inside the frame like the rest
            lines += ["", "comments on the pull request:"] + ["maintainer %d: %s" % (c["github_id"], c["body"]) for c in said]
        out[key] = aiseo.frame(row["id"], lines)
    return out


def staff(handler):
    """A queue route: any refusal of the guard, and a person who is not a maintainer, get `forbidden` and nothing more."""
    def run(ctx):
        ctx.require_role("maintainer")
        return handler(ctx, ctx.route_args[0] if ctx.route_args else None)
    return run


def read_list(ctx, _):
    me = ctx.db.execute("SELECT github_id FROM users WHERE id = ?", (ctx.user_id,)).fetchone()["github_id"]
    rows = ctx.db.execute("SELECT s.id, s.content_hash, s.updated, s.claimed, s.confirmed, u.github_id AS submitter FROM submissions s "
                          "JOIN users u ON u.id = s.user_id WHERE s.state = 'pending' ORDER BY s.id LIMIT 100").fetchall()
    return 200, {"queue": [{"id": r["id"], "content_hash": r["content_hash"], "updated": r["updated"], "own": r["submitter"] == me,
                            "claimed": len(json.loads(r["claimed"])), "confirmed": len(json.loads(r["confirmed"]))} for r in rows]}


def read_one(ctx, sid):
    row = _pending(ctx, sid)
    if row["state"] not in ("pending", "pr_open"):             # a pull request that is open shows what the maintainers wrote on it
        raise Reject("not_found")
    return 200, {"id": row["id"], "state": row["state"], "content_hash": row["content_hash"], "view": _view(ctx.db, row),
                 "claimed": [{"index": i, "confirmed": ok} for i, (_, ok) in enumerate(_claims(row))]}


def _in_write(ctx, sid, body_fields):
    """Everything an action of a maintainer has to be true of, **in the transaction that writes**: the role again (a person
    removed since the page was shown is refused), a pending submission, not the caller's own. Returns (row, github_id)."""
    github_id = ctx.require_role("maintainer")
    row = _pending(ctx, sid)
    if row["state"] != "pending":
        raise Reject("invalid_state")
    _not_own(ctx, row, github_id)
    return row, github_id


def _fields(ctx, names):
    body = ctx.json or {}
    if set(body) != set(names):
        raise Reject("bad_json")
    return body


def approve(ctx, sid):
    body = _fields(ctx, ("content_hash",))
    if not isinstance(body["content_hash"], str) or not HEX.fullmatch(body["content_hash"]):
        raise Reject("bad_json")
    if before_write:
        before_write(ctx)
    with db.immediate(ctx.db):
        row, github_id = _in_write(ctx, sid, ("content_hash",))
        if body["content_hash"] != row["content_hash"]:
            raise Reject("stale_hash")                      # the person approves what they saw, not what is there now
        problems = submissions.check(_data(row))            # a second scan, with the rules of today
        if problems:
            submissions.move(ctx.db, row, "scan_failed", ctx.now)
            ctx.db.execute("UPDATE submissions SET scan_result = ? WHERE id = ?", (submissions._store_problems(problems), row["id"]))
            return 200, {"id": row["id"], "state": "scan_failed", "problems": submissions.describe(problems)}
        # The record that leaves the machine is written FIRST. If it is not taken, nothing is approved; if the database write
        # below then fails, the record holds an approval nobody can use (it is bound to the hash, and the worker needs the row).
        try:
            record.send(ctx.config.appender_socket, {"kind": "approval", "submission": row["id"], "workflow": row["workflow_id"],
                                                     "content_hash": row["content_hash"], "maintainer": github_id})
        except record.Unavailable:
            raise Reject("record_unavailable")
        now = clock.iso(ctx.now)
        ctx.db.execute("INSERT INTO reviews (submission_id, maintainer_id, decision, hash_approved, at) VALUES (?, ?, 'approve', ?, ?)",
                       (row["id"], ctx.user_id, row["content_hash"], now))
        submissions.move(ctx.db, row, "approved", ctx.now)
        audit.write(ctx.db, ctx.now, "maintainer:%d" % ctx.user_id, "approve", "submission:%d" % row["id"])
    return 200, {"id": row["id"], "state": "approved", "content_hash": row["content_hash"]}


def give_back(ctx, sid):
    body = _fields(ctx, ("reason",))
    if before_write:
        before_write(ctx)
    with db.immediate(ctx.db):
        row, _ = _in_write(ctx, sid, ("reason",))
        if not reason_ok(body["reason"], _data(row)):
            raise Reject("bad_reason")
        ctx.db.execute("INSERT INTO reviews (submission_id, maintainer_id, decision, reason, at) VALUES (?, ?, 'return', ?, ?)",
                       (row["id"], ctx.user_id, body["reason"], clock.iso(ctx.now)))
        submissions.move(ctx.db, row, "returned", ctx.now)
        ctx.db.execute("UPDATE submissions SET returned_hash = content_hash WHERE id = ?", (row["id"],))
        audit.write(ctx.db, ctx.now, "maintainer:%d" % ctx.user_id, "return", "submission:%d" % row["id"])
    return 200, {"id": row["id"], "state": "returned"}


def confirm(ctx, sid):
    """A maintainer confirms that one claimed contributor agreed. The stored file then names them, so the hash changes: the next
    approval must be of the new hash, which the maintainer has seen."""
    body = _fields(ctx, ("index",))
    index = body["index"]
    if type(index) is not int:
        raise Reject("bad_json")
    if before_write:
        before_write(ctx)
    with db.immediate(ctx.db):
        row, _ = _in_write(ctx, sid, ("index",))
        claimed, confirmed = json.loads(row["claimed"]), json.loads(row["confirmed"])
        if not 0 <= index < len(claimed):
            raise Reject("not_found")
        if claimed[index] not in confirmed:
            confirmed.append(claimed[index])
        data = _data(row)
        data["contributors"] = ([data["author"]] + [c for c in claimed if c in confirmed])[:schema.MAX_CONTRIBUTORS]
        raw = submissions.canonical(data)
        digest = hashlib.sha256(raw).hexdigest()
        ctx.db.execute("UPDATE submissions SET workflow = ?, content_hash = ?, confirmed = ?, scan_result = ?, updated = ? WHERE id = ?",
                       (raw, digest, json.dumps(confirmed), submissions._store_problems(submissions.check(data)), clock.iso(ctx.now), row["id"]))
        audit.write(ctx.db, ctx.now, "maintainer:%d" % ctx.user_id, "confirm", "submission:%d" % row["id"])
    return 200, {"id": row["id"], "content_hash": digest, "claimed": [{"index": i, "confirmed": c in confirmed} for i, c in enumerate(claimed)]}


def _route(handler):
    return Route(staff(handler), True, "forbidden")


ROUTES = {
    ("GET", "/api/queue"): _route(read_list),
    ("GET", "/api/queue/{id}"): _route(read_one),
    ("POST", "/api/queue/{id}/approve"): _route(approve),
    ("POST", "/api/queue/{id}/return"): _route(give_back),
    ("POST", "/api/queue/{id}/confirm"): _route(confirm),
}
