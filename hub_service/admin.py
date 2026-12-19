"""The admin program (SPEC 16.14): a second, separate listener (`python3 -m hub_service.admin`) with its own port and no public
route. Every request carries the caller's identity in the header the tailnet proxy sets; only listed operators pass, and every
action writes the operator to the audit log."""
import re
import sys

from caimander import i18n
from caimander.i18n import t

from . import app, audit, blocks, clock, config, db, limits, log, record, roles
from .app import Reject, Route

HEX = re.compile(r"[0-9a-f]{64}")


def guard(ctx, method):
    """The caller is a listed operator, named by the proxy's header; a POST must also be JSON (a browser form or a cross-site
    page cannot send that without a preflight, which this listener never answers)."""
    who = ctx.environ.get("HTTP_" + ctx.config.admin_header.upper().replace("-", "_"), "")
    number = ctx.config.operators.get(who)
    if number is None:
        raise Reject("unauthorized")
    ctx.user_id, ctx.operator = number, "admin:%d" % number


def _fields(ctx, names):
    body = ctx.json or {}
    if set(body) != set(names):
        raise Reject("bad_json")
    return body


def _whole(value):
    if type(value) is not int or not 0 < value < 10 ** 15:
        raise Reject("bad_json")
    return value


def state(ctx):
    return 200, {"paused": limits.paused(ctx.db)}


def pause(ctx):
    _fields(ctx, ())
    limits.set_paused(ctx.db, True, ctx.now, ctx.operator)
    return 200, {"paused": True}


def resume(ctx):
    _fields(ctx, ())
    limits.set_paused(ctx.db, False, ctx.now, ctx.operator)
    return 200, {"paused": False}


def block(ctx):
    body = _fields(ctx, ("github_id", "reason"))
    if body["reason"] not in blocks.REASONS:
        raise Reject("bad_json")
    try:
        blocks.block(ctx.db, ctx.config, _whole(body["github_id"]), body["reason"], ctx.now, ctx.operator)
    except record.Unavailable:
        raise Reject("record_unavailable")
    return 200, {"blocked": True}


def unblock(ctx):
    body = _fields(ctx, ("github_id",))
    try:
        blocks.unblock(ctx.db, ctx.config, _whole(body["github_id"]), ctx.now, ctx.operator)
    except record.Unavailable:
        raise Reject("record_unavailable")
    return 200, {"blocked": False}


def refresh(ctx):
    _fields(ctx, ())
    roles.request_refresh(ctx.db)
    audit.write(ctx.db, ctx.now, ctx.operator, "refresh_roles")
    return 200, {"requested": True}


def read_audit(ctx):
    limit = ctx.query.get("limit", "50")
    if not limit.isascii() or not limit.isdigit() or not 1 <= int(limit) <= 200:
        raise Reject("bad_json")
    rows = ctx.db.execute("SELECT id, at, actor, action, target FROM audit ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    return 200, {"entries": [dict(r) for r in rows]}


def approval(ctx):
    """Who approved this content hash, **from the off-machine record only** (never the database). The owner reads it before
    merging a pull request (SPEC 15.8, ADR 0002 section 8)."""
    value = ctx.query.get("hash", "")
    if not HEX.fullmatch(value):
        raise Reject("bad_json")
    try:
        found = record.find(ctx.config.appender_socket, value)
    except record.Unavailable:
        raise Reject("record_unavailable")
    audit.write(ctx.db, ctx.now, ctx.operator, "lookup")
    if not found:
        raise Reject("not_found")
    return 200, {"approvals": found}


ROUTES = {
    ("GET", "/admin/state"): Route(state),
    ("POST", "/admin/pause"): Route(pause),
    ("POST", "/admin/resume"): Route(resume),
    ("POST", "/admin/block"): Route(block),
    ("POST", "/admin/unblock"): Route(unblock),
    ("POST", "/admin/refresh-roles"): Route(refresh),
    ("GET", "/admin/audit"): Route(read_audit),
    ("GET", "/admin/approval"): Route(approval),
}


def make_admin_app(cfg, clock_now=None):
    import time
    return app.make_app(cfg, ROUTES, clock_now or time.time, guard=guard)


def main(env=None):
    import os
    from wsgiref.simple_server import make_server
    from .__main__ import Quiet, Server
    env = os.environ if env is None else env
    if env.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(env["CAIMANDER_LANG"])
    try:
        cfg = config.load_admin(env)
    except config.ConfigError as error:
        print(t(error.key, name=error.name), file=sys.stderr)
        return 2
    conn = db.connect(cfg.db_path)
    try:
        db.migrate(conn)
    except db.TooNew:
        print(t("svc.db_too_new"), file=sys.stderr)
        return 2
    finally:
        conn.close()
    log.setup(sys.stderr)
    with make_server(cfg.host, cfg.port, make_admin_app(cfg), server_class=Server, handler_class=Quiet) as server:
        print(t("svc.listening", host=cfg.host, port=server.server_port), file=sys.stderr)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
