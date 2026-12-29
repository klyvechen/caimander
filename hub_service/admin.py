"""The admin program (SPEC 16.14): a separate program (`python3 -m hub_service.admin`) that listens on a **Unix socket**, not on
a TCP port, and has no public route. Only the proxy's system user can connect. Every request carries the caller's identity in
the header the tailnet proxy sets; only listed operators pass, and every action writes the operator to the audit log."""
import os
import re
import socket
import socketserver
import stat
import sys
from wsgiref.simple_server import WSGIServer

from caimander import i18n
from caimander.i18n import t

from . import app, audit, blocks, clock, config, db, limits, log, record, roles
from .__main__ import Quiet, Server
from .app import Reject, Route

HEX = re.compile(r"[0-9a-f]{64}")


# The pages call these with fetch: a form POST would send Origin: null (Referrer-Policy no-referrer) and get 403.
def guard(ctx, method):
    """In this order: the `Host` is the admin interface's own name (`bad_host`, so a page that rebinds a name to this machine gets
    nothing); an `Origin`, when there is one, is its own (`bad_origin`, so another site's page cannot make a browser call it, a
    read that writes an audit row included); the caller is a listed operator named by the proxy's header (`unauthorized`). A POST
    must also be JSON, which a browser form cannot send. The header can only come from the proxy: the socket is the proxy's alone."""
    if ctx.environ.get("HTTP_HOST", "").lower() != ctx.config.admin_host:
        raise Reject("bad_host")
    origin = ctx.environ.get("HTTP_ORIGIN")
    if origin is not None and origin not in ctx.config.origins:
        raise Reject("bad_origin")
    who = ctx.environ.get("HTTP_" + ctx.config.admin_header.upper().replace("-", "_"), "")
    number = ctx.config.operators.get(who)
    if number is None:
        raise Reject("unauthorized")
    ctx.operator, ctx.actor = number, "operator:%d" % number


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
    limits.set_paused(ctx.db, True, ctx.now, ctx.actor)
    return 200, {"paused": True}


def resume(ctx):
    _fields(ctx, ())
    limits.set_paused(ctx.db, False, ctx.now, ctx.actor)
    return 200, {"paused": False}


def block(ctx):
    body = _fields(ctx, ("github_id", "reason"))
    if body["reason"] not in blocks.REASONS:
        raise Reject("bad_json")
    try:
        blocks.block(ctx.db, ctx.config, _whole(body["github_id"]), body["reason"], ctx.now, ctx.actor)
    except record.Unavailable:
        raise Reject("record_unavailable")
    return 200, {"blocked": True}


def unblock(ctx):
    body = _fields(ctx, ("github_id",))
    try:
        blocks.unblock(ctx.db, ctx.config, _whole(body["github_id"]), ctx.now, ctx.actor)
    except record.Unavailable:
        raise Reject("record_unavailable")
    return 200, {"blocked": False}


def refresh(ctx):
    _fields(ctx, ())
    roles.request_refresh(ctx.db)
    audit.write(ctx.db, ctx.now, ctx.actor, "refresh_roles")
    return 200, {"requested": True}


def read_audit(ctx):
    limit = ctx.query.get("limit", "50")
    if not limit.isascii() or not limit.isdigit() or not 1 <= int(limit) <= 200:
        raise Reject("bad_json")
    rows = ctx.db.execute("SELECT id, at, actor, action, target FROM audit ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
    return 200, {"entries": [dict(r) for r in rows]}


def approval(ctx):
    """Who approved this content hash, **from the appender's own file only** (the record on this machine; never the database, and the far side
    is not asked): the newest 20 approvals, how
    many there are in all, how many lines could not be read, and whether the whole file is in order. "Not found" is `found:
    false` with `chain: true`; a chain that is not whole means the answer cannot be trusted either way. The owner reads it before
    merging a pull request (SPEC 15.8, ADR 0002 section 8)."""
    value = ctx.query.get("hash", "")
    if not HEX.fullmatch(value):
        raise Reject("bad_json")
    try:
        answer = record.find(ctx.config.appender_socket, value)
    except record.Unavailable:
        raise Reject("record_unavailable")
    audit.write(ctx.db, ctx.now, ctx.actor, "lookup", "approval:" + value[:12])
    return 200, dict(answer, found=answer["total"] > 0)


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


class Handler(Quiet):
    def get_environ(self):
        if not self.client_address:                 # a Unix socket has no peer address
            self.client_address = ("local", 0)
        return super().get_environ()


class UnixServer(WSGIServer):
    """The WSGI server on a Unix socket: made with mode 0660 (its owner and one group), and the group set when the settings name one."""
    address_family = socket.AF_UNIX
    allow_reuse_address = False

    def server_bind(self):
        path = self.server_address
        try:
            if stat.S_ISSOCK(os.stat(path).st_mode):        # only a left-over socket is removed, never anything else
                os.unlink(path)
        except FileNotFoundError:
            pass
        old = os.umask(0o117)
        try:
            socketserver.TCPServer.server_bind(self)
        finally:
            os.umask(old)
        self.server_name, self.server_port = "admin", 0
        self.setup_environ()

    def handle_error(self, request, client_address):
        Server.handle_error(self, request, client_address)


def main(env=None):
    import grp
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
    except db.Unsupported:
        print(t("svc.db_no_fts5"), file=sys.stderr)
        return 2
    finally:
        conn.close()
    log.setup(sys.stderr)
    with UnixServer(cfg.admin_socket, Handler) as server:
        server.set_app(make_admin_app(cfg))
        if cfg.admin_group:
            try:
                os.chown(cfg.admin_socket, -1, grp.getgrnam(cfg.admin_group).gr_gid)
            except (KeyError, OSError):
                print(t("svc.config_group", name="HUB_ADMIN_GROUP"), file=sys.stderr)
                return 2
        print(t("svc.listening_socket", path=cfg.admin_socket), file=sys.stderr)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
