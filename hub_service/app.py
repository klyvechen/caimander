"""The WSGI app (SPEC 16.3 and 16.4): one envelope, fixed error codes, a 128 KiB body limit, a request id on every answer."""
import datetime
import ipaddress
import json
import re
import secrets

from caimander.hub import schema

from . import db, log

MAX_BODY = 128 * 1024
# The error codes and their statuses. A message never carries text from the request.
ERRORS = {"bad_json": 400, "not_found": 404, "method_not_allowed": 405, "length_required": 411, "too_large": 413,
          "unsupported_media_type": 415, "internal": 500}


class Reject(Exception):
    """A handler raises it to answer with one of the fixed codes."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class Context:
    def __init__(self, config, request_id, body, environ):
        self.config, self.request_id, self.json, self._environ, self._db = config, request_id, body, environ, None

    @property
    def db(self):
        if self._db is None:
            self._db = db.connect(self.config.db_path)
        return self._db

    def address_hash(self):
        day = datetime.datetime.utcnow().strftime("%Y-%m-%d")
        return log.address_hash(self.config.address_key, client_address(self._environ, self.config.proxy_header), day)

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
    if address.version == 6:
        return str(ipaddress.ip_network("%s/64" % address, strict=False))
    return str(address)


def health(ctx):
    return 200, {"status": "ok"}


# (method, route template) -> handler(ctx) -> (status, data). A template with {name} matches one path segment.
ROUTES = {("GET", "/api/health"): health}


def _compile(routes):
    table = []
    for (method, template), handler in routes.items():
        table.append((method, template, re.compile(re.sub(r"\\\{[a-z_]+\\\}", "([A-Za-z0-9._-]{1,64})", re.escape(template))), handler))
    return table


def _body(environ):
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
    if length == 0:
        return None, None
    if environ.get("CONTENT_TYPE", "").split(";")[0].strip().lower() != "application/json":
        return None, "unsupported_media_type"
    raw = environ["wsgi.input"].read(length)
    try:
        value = schema.loads_strict(raw.decode("utf-8"))
    except (ValueError, KeyError, UnicodeDecodeError, RecursionError):
        return None, "bad_json"
    return (value, None) if isinstance(value, dict) else (None, "bad_json")        # a body is one object


def make_app(config, routes=None):
    """The WSGI callable. `routes` adds to the defaults (the later slices register theirs; tests register their own)."""
    table = _compile({**ROUTES, **(routes or {})})

    def respond(start_response, status, payload, request_id, extra=()):
        data = json.dumps(payload, separators=(",", ":")).encode()
        start_response("%d %s" % (status, "OK" if status < 400 else "Error"),
                       [("Content-Type", "application/json"), ("Content-Length", str(len(data))), ("X-Request-Id", request_id),
                        ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff")] + list(extra))
        return [data]

    def app(environ, start_response):
        request_id = secrets.token_hex(8)      # made here; a request id sent by the caller is never used or echoed
        method, path, route, user_id, ctx = environ.get("REQUEST_METHOD", ""), environ.get("PATH_INFO", ""), "unmatched", None, None
        allowed, handler = [], None
        for m, template, pattern, h in table:
            if pattern.fullmatch(path):
                allowed.append(m)
                if m == method:
                    route, handler = template, h
        try:
            if handler is None:
                code = "method_not_allowed" if allowed else "not_found"
                extra = [("Allow", ", ".join(sorted(set(allowed))))] if allowed else []
                status, payload = ERRORS[code], {"ok": False, "error": {"code": code}, "request_id": request_id}
            else:
                extra = []
                body, code = _body(environ)
                if code:
                    status, payload = ERRORS[code], {"ok": False, "error": {"code": code}, "request_id": request_id}
                else:
                    ctx = Context(config, request_id, body, environ)
                    try:
                        status, data = handler(ctx)
                        payload = {"ok": True, "data": data, "request_id": request_id}
                    except Reject as rejected:
                        status = ERRORS[rejected.code]
                        payload = {"ok": False, "error": {"code": rejected.code}, "request_id": request_id}
                    finally:
                        ctx.close()
        except Exception as error:
            # Only the class name reaches the log, and the answer is the same fixed text whatever went wrong.
            log.logger.error("failure", exc_info=(type(error), None, None))
            status, payload, extra = 500, {"ok": False, "error": {"code": "internal"}, "request_id": request_id}, []
        log.request(route, status, request_id, user_id)
        return respond(start_response, status, payload, request_id, extra)

    return app
