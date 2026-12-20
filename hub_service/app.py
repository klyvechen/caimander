"""The WSGI app (SPEC 16.3 to 16.5): one envelope, fixed error codes, a 128 KiB body limit, a request id on every answer,
the same security headers on every answer, and a session plus a CSRF token and the right `Origin` on every state-changing call."""
import datetime
import ipaddress
import json
import re
import secrets
import time

from caimander.hub import schema

from . import auth, db, log

MAX_BODY = 128 * 1024
# The error codes and their statuses. A message never carries text from the request.
ERRORS = {"bad_json": 400, "confirm_required": 400, "sign_in_failed": 400, "unauthorized": 401, "bad_origin": 403, "bad_csrf": 403, "not_found": 404,
          "method_not_allowed": 405, "length_required": 411, "too_large": 413, "unsupported_media_type": 415, "internal": 500,
          "not_configured": 503, "roles_stale": 503, "forbidden": 403, "reauth_required": 401,
          "rate_limited": 429, "intake_paused": 503, "account_refused": 403, "account_too_new": 403, "too_many_drafts": 429,
          "too_many_pending": 429, "queue_full": 503, "record_unavailable": 503, "bad_host": 400,
          "bad_workflow": 422, "check_failed": 422, "licence_required": 422, "notice_required": 422, "id_taken": 409,
          "invalid_state": 409, "unchanged": 409, "own_submission": 403, "stale_hash": 409, "bad_reason": 422, "reason_quotes_submission": 422, "same_person": 403, "too_many_reserved": 429, "bad_query": 400, "consent_required": 403}
SAFE_METHODS = ("GET", "HEAD")
# No inline script, no third-party origin; the pages of later parts load everything from their own address.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
SECURITY_HEADERS = [("Content-Security-Policy", CSP), ("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                    ("Cache-Control", "no-store")]


class Reject(Exception):
    """A handler raises it to answer with one of the fixed codes (and, if needed, headers such as a cookie to clear)."""
    def __init__(self, code, headers=(), problems=None):
        super().__init__(code)
        self.code, self.headers, self.problems = code, list(headers), problems


class Raw:
    """An answer that is not the JSON envelope (a redirect)."""
    def __init__(self, status, headers, body=b""):
        self.status, self.headers, self.body = status, list(headers), body


class Route:
    """A route is **protected unless it is registered with `protected=False`**: it needs a live session, and every method but
    GET and HEAD also needs the CSRF token and the right Origin. Forgetting to say anything is the safe case."""
    def __init__(self, handler, protected=True, refusal=None, allow_blocked=False):
        self.handler, self.protected, self.refusal = handler, protected, refusal
        self.allow_blocked = allow_blocked      # a blocked person may still use it (their own export and deletion, SPEC 16.19)


class Context:
    def __init__(self, config, request_id, body, environ, now):
        self.config, self.request_id, self.json, self.environ, self.now = config, request_id, body, environ, now
        self.user_id, self.session_token, self.session_hash, self.headers, self._db = None, None, None, [], None
        self.charged = None             # the rate rule the intake guard counted in the open transaction (see submissions.counted)
        self.route_args = ()            # what the `{name}` parts of the route matched, in order
        self.allow_blocked = False      # set from the route before the guard runs
        self.operator = None            # the admin program's caller (a number), never a user

    @property
    def db(self):
        if self._db is None:
            self._db = db.connect(self.config.db_path)
        return self._db

    @property
    def query(self):
        """The query as {name: value}; a name given twice, or a value that is long, makes the whole query empty."""
        from urllib.parse import parse_qs
        try:
            parsed = parse_qs(self.environ.get("QUERY_STRING", ""), keep_blank_values=True, max_num_fields=20)
        except ValueError:                 # more than 20 fields
            return {}
        if any(len(v) != 1 or len(v[0]) > 2048 for v in parsed.values()):
            return {}
        return {k: v[0] for k, v in parsed.items()}

    def limit(self, rule):
        """Count one use of a rate rule (SPEC 16.12) or raise Reject(rate_limited) with a Retry-After header."""
        from . import limits
        by = limits.RULES[rule][2]
        key = "u:%d" % self.user_id if by == "account" and self.user_id else self.address_hash()
        allowed, wait = limits.take(self.db, rule, key, self.now)
        if not allowed:
            raise Reject("rate_limited", [("Retry-After", str(wait))])

    def intake(self, kind):
        """The guard of every route that takes something in (SPEC 16.12)."""
        from . import limits
        limits.intake(self, kind)

    def require_role(self, role):
        """For a route that needs `maintainer` or `admin` (SPEC 16.11). Returns the person's GitHub numeric id."""
        from . import roles
        return roles.require(self, role)

    def address_hash(self):
        day = time.strftime("%Y-%m-%d", time.gmtime(self.now))
        return log.address_hash(self.config.address_key, client_address(self.environ, self.config.proxy_header), day)

    def close(self):
        if self._db is not None:
            self._db.close()


def client_address(environ, proxy_header=None):
    """The address a rate limit counts (SPEC 16.4). Only the header the configuration names (set by the proxy we trust) is
    read, and only its last entry (the one our own proxy added); without that setting it is the connection's address. An
    IPv6 address becomes its /64 network, so a person who rotates inside one is still one address. Anything that is not an
    address is the text `unknown`."""
    value = environ.get("REMOTE_ADDR", "")
    if proxy_header:
        value = environ.get("HTTP_" + proxy_header.upper().replace("-", "_"), "").split(",")[-1].strip()
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return "unknown"
    if address.version == 6 and address.ipv4_mapped:         # ::ffff:203.0.113.9 is the IPv4 address, not a /64 of its own
        address = address.ipv4_mapped
    if address.version == 6:
        return str(ipaddress.ip_network("%s/64" % address, strict=False))
    return str(address)


def health(ctx):
    return 200, {"status": "ok"}


def _routes():
    from . import routes
    return {("GET", "/api/health"): Route(health, False), **routes.ROUTES}


def _compile(routes):
    table = []
    for (method, template), route in routes.items():
        route = route if isinstance(route, Route) else Route(route)
        pattern = re.compile(re.sub(r"\\\{[a-z_]+\\\}", "([A-Za-z0-9._-]{1,64})", re.escape(template)))
        table.append((method, template, pattern, route))
    return table


def _body(environ, protected):
    """(value, None) or (None, error code). Looks at the length before it reads anything."""
    if environ.get("HTTP_TRANSFER_ENCODING"):
        return None, "length_required"
    length = environ.get("CONTENT_LENGTH") or "0"
    if not length.isascii() or not length.isdigit():
        return None, "length_required"
    if len(length) > 7:                  # more digits than 128 KiB has: refused before it is turned into a number
        return None, "too_large"
    length = int(length)
    if length > MAX_BODY:
        return None, "too_large"
    kind = environ.get("CONTENT_TYPE", "").split(";")[0].strip().lower()
    if (length or protected) and kind != "application/json":     # JSON only; a form is never accepted, even an empty one
        return None, "unsupported_media_type"
    if length == 0:
        return None, None
    raw = environ["wsgi.input"].read(length)
    try:
        value = schema.loads_strict(raw.decode("utf-8"))
    except (ValueError, KeyError, UnicodeDecodeError, RecursionError):
        return None, "bad_json"
    return (value, None) if isinstance(value, dict) else (None, "bad_json")        # a body is one object


def _guard(ctx, method):
    """Session, Origin and CSRF for a protected route; raises Reject. Fills ctx.user_id and ctx.session_token."""
    token = auth.read_cookie(ctx.environ, auth.SESSION_COOKIE)
    row = auth.find_session(ctx.db, token, ctx.now) if token else None
    if row is None:
        raise Reject("unauthorized")
    from . import blocks, clock, roles
    github_id = ctx.db.execute("SELECT github_id FROM users WHERE id = ?", (row["user_id"],)).fetchone()["github_id"]
    if blocks.is_blocked(ctx.db, ctx.config.id_hash_key, github_id):
        # A blocked person's session (sign-in gives one) is for their own data only: every other route gives the one answer, whatever the
        # reason of the block, and the session is over after 12 hours like a maintainer's (SPEC 16.20).
        if not ctx.allow_blocked:
            raise Reject("account_refused")
        if ctx.now - clock.seconds(row["created"]) >= roles.YOUNG:
            raise Reject("reauth_required")
    if not ctx.allow_blocked and not auth.consented(ctx.db, row["user_id"]):
        # A person who has not read the current notice (a new account, or a new version) can only read it, sign out, and take or delete
        # their own data: the routes of `allow_blocked` and `POST /api/consent` (SPEC 16.20).
        raise Reject("consent_required")
    ctx.user_id, ctx.session_token, ctx.session_hash = row["user_id"], token, row["token_hash"]
    if method in SAFE_METHODS:
        return
    origin = ctx.environ.get("HTTP_ORIGIN")
    if not ctx.config.origin or origin != ctx.config.origin:        # a missing Origin is refused too
        raise Reject("bad_origin")
    sent = ctx.environ.get("HTTP_X_CSRF_TOKEN", "")
    if not sent or not auth.same(sent, auth.csrf_token(ctx.config.address_key, token)):
        raise Reject("bad_csrf")


def make_app(config, routes=None, clock=time.time, guard=None):
    """The WSGI callable. `routes` adds to the defaults (tests register their own); `clock` gives seconds (a fake one in tests).
    With a `guard` (the admin program) the routes given are the **only** routes, so no public route is on that listener, and the
    guard replaces the session check."""
    table = _compile(dict(routes or {}) if guard else {**_routes(), **(routes or {})})
    check = guard or _guard

    def respond(start_response, status, payload, request_id, extra=()):
        if isinstance(payload, Raw):
            data, extra, ctype = payload.body, list(payload.headers) + list(extra), []
        else:
            data, ctype = json.dumps(payload, separators=(",", ":")).encode(), [("Content-Type", "application/json")]
        start_response("%d %s" % (status, "OK" if status < 400 else "Error"),
                       ctype + [("Content-Length", str(len(data))), ("X-Request-Id", request_id)] + SECURITY_HEADERS + list(extra))
        return [data]

    def failure(code, request_id):
        return ERRORS[code], {"ok": False, "error": {"code": code}, "request_id": request_id}

    def app(environ, start_response):
        request_id = secrets.token_hex(8)      # made here; a request id sent by the caller is never used or echoed
        method, path, route, ctx = environ.get("REQUEST_METHOD", ""), environ.get("PATH_INFO", ""), "unmatched", None
        extra, allowed, chosen = [], [], None
        args = ()
        for m, template, pattern, r in table:
            found = pattern.fullmatch(path)
            if found:
                allowed.append(m)
                if m == method:
                    route, chosen, args = template, r, found.groups()
        try:
            if chosen is None:
                code = "method_not_allowed" if allowed else "not_found"
                extra = [("Allow", ", ".join(sorted(set(allowed))))] if allowed else []
                status, payload = failure(code, request_id)
                if code == "not_found" and method in SAFE_METHODS and not path.startswith("/api/") and "text/html" in environ.get("HTTP_ACCEPT", ""):       # a browser gets a page; a program gets the JSON
                    from . import pages
                    payload = pages.not_found(Context(config, request_id, None, environ, int(clock())))
                    status = payload.status
            else:
                protected = chosen.protected is not False       # a route is open only when it says so
                ctx = Context(config, request_id, None, environ, int(clock()))
                ctx.route_args = args
                ctx.allow_blocked = chosen.allow_blocked
                try:
                    if protected:
                        try:
                            check(ctx, method)
                        except Reject as refused:
                            if chosen.refusal and refused.code not in ("account_refused", "consent_required"):     # no session, a bad token: the same one answer
                                raise Reject(chosen.refusal)
                            raise
                    ctx.json, code = _body(environ, protected and method not in SAFE_METHODS)
                    if code:
                        raise Reject(code)
                    result = chosen.handler(ctx)
                    if isinstance(result, Raw):
                        status, payload = result.status, result
                    else:
                        status, data = result
                        payload = {"ok": True, "data": data, "request_id": request_id}
                except Reject as rejected:
                    status, payload = failure(rejected.code, request_id)
                    if rejected.problems is not None:
                        payload["error"]["problems"] = rejected.problems
                    extra = rejected.headers
                finally:
                    extra = list(extra) + ctx.headers
                    ctx.close()
        except Exception as error:
            # Only the class name reaches the log, and the answer is the same fixed text whatever went wrong.
            log.logger.error("failure", exc_info=(type(error), None, None))
            status, payload, extra = (*failure("internal", request_id), [])
        log.request(route, status, request_id, ctx.user_id if ctx else None, ctx.operator if ctx else None)
        return respond(start_response, status, payload, request_id, extra)

    return app
