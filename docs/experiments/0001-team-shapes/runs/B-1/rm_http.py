"""The HTTP server: requests, sessions, CSRF, lockout and the route table."""
import hmac
import json
import re
import secrets
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import rm_core as core
import rm_db
import rm_money as money
import rm_notify as notify
import rm_pages as pages
from rm_errors import ApiError, bad_field, not_found

MAX_BODY = 6 * 1024 * 1024
DRAIN_LIMIT = 64 * 1024 * 1024
CSP = ("default-src 'self'; style-src 'self' %s; object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'none'" % pages.PRINT_STYLE_HASH)


class Response:
    def __init__(self, status, body, content_type, headers=()):
        self.status, self.body, self.content_type, self.headers = status, body, content_type, list(headers)


def json_response(data, status=200, headers=()):
    return Response(status, json.dumps(data).encode("utf-8"), "application/json; charset=utf-8", headers)


def html_response(text, status=200):
    return Response(status, text.encode("utf-8"), "text/html; charset=utf-8", [("Content-Security-Policy", CSP)])


def error_response(error):
    return json_response({"error": error.code, "message": error.message}, error.status)


class App:
    """Shared state: sessions and failed logins live in memory and are timed by the real clock."""

    def __init__(self, db_path, lockout_seconds, session_seconds):
        self.db_path, self.lockout_seconds, self.session_seconds = db_path, lockout_seconds, session_seconds
        self.sessions = {}
        self.failures = {}
        self.state_lock = threading.Lock()
        self.db_lock = threading.Lock()  # one request at a time on the database, so check-then-write is safe
        self.dummy = rm_db.hash_password(secrets.token_hex(16))

    def session(self, token):
        with self.state_lock:
            found = self.sessions.get(token) if token else None
            if found and time.monotonic() >= found["expires"]:
                del self.sessions[token]
                found = None
            return found

    def drop_session(self, token):
        with self.state_lock:
            self.sessions.pop(token, None)

    def login(self, body, old_token):
        name, password = body.get("name"), body.get("password")
        if not core.text_ok(name) or not core.text_ok(password):
            raise bad_field("name and password are needed.")
        stamp = time.monotonic()
        with self.state_lock:
            for key in [k for k, v in self.failures.items() if not v or stamp - v[-1] >= self.lockout_seconds]:
                del self.failures[key]
            recent = [t for t in self.failures.get(name, []) if stamp - t < self.lockout_seconds]
            if len(recent) >= 5:
                raise ApiError(429, "too_many_attempts", "Too many failed logins. Try again later.")
            # counted before the slow check, so that parallel guesses cannot pass the limit
            self.failures[name] = recent + [stamp]
        with self.db_lock:
            db = rm_db.connect(self.db_path)
            try:
                account = db.execute("SELECT * FROM accounts WHERE name=?", (name,)).fetchone()
            finally:
                db.close()
        salt, digest = (account["salt"], account["hash"]) if account else self.dummy
        ok = rm_db.check_password(password, salt, digest) and account is not None
        if ok:
            with self.state_lock:
                if stamp in self.failures.get(name, []):
                    self.failures[name].remove(stamp)
        with self.db_lock:
            db = rm_db.connect(self.db_path)
            try:
                with db:
                    property_id = None
                    if account and account["role"] == "tenant":
                        property_id = min(core.property_ids(db, account), default=None)
                    rm_db.audit(db, name[:64], "login_ok" if ok else "login_fail",
                                "account:%d" % account["id"] if account else "account",
                                account["owner_id"] if account else None, property_id)
            finally:
                db.close()
        if not ok:
            raise ApiError(401, "invalid_login", "Wrong name or password.")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        with self.state_lock:
            now = time.monotonic()
            for key in [k for k, v in self.sessions.items() if now >= v["expires"] or k == old_token]:
                del self.sessions[key]
            self.sessions[token] = {"csrf": csrf, "expires": now + self.session_seconds,
                                    "user": {k: account[k] for k in ("id", "name", "role", "owner_id")}}
        cookie = "session=%s; HttpOnly; SameSite=Strict; Path=/" % token
        return json_response({"token": token, "csrf": csrf, "role": account["role"], "name": account["name"]},
                             headers=[("Set-Cookie", cookie)])


# ---- route table: (pattern, {method: handler(db, user, ids, body, query)})

def query_int(query, key):
    value = query.get(key)
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{1,18}", value):
        raise not_found()
    return int(value)


def created(data):
    return json_response(data, 201)


def csv_response(text, filename):
    return Response(200, text.encode("utf-8"), "text/csv; charset=utf-8",
                    [("Content-Disposition", 'attachment; filename="%s"' % filename)])


def csv_route(db, user, ids, body, query):
    return csv_response(core.bill_csv(core.bill_for(db, user, ids[0])), "bill-%d.csv" % ids[0])


def ok(fn):
    return lambda db, user, ids, body, query: json_response(fn(db, user, *ids))


def make(fn):
    return lambda db, user, ids, body, query: created(fn(db, user, *ids, body))


def change(fn):
    return lambda db, user, ids, body, query: json_response(fn(db, user, *ids, body))


def me(db, user, ids, body, query):
    return json_response({"name": user["name"], "role": user["role"]})


N = r"([0-9]{1,18})"
ROUTES = [(re.compile(pattern), methods) for pattern, methods in [
    (r"/api/me", {"GET": me}),
    (r"/api/owners", {"GET": ok(core.list_owners), "POST": make(core.create_owner)}),
    (r"/api/caretakers", {"GET": ok(core.list_caretakers), "POST": make(core.create_caretaker)}),
    (r"/api/caretakers/%s/properties" % N, {"PUT": change(core.assign_caretaker)}),
    (r"/api/properties", {"GET": ok(core.list_properties), "POST": make(core.create_property)}),
    (r"/api/properties/%s" % N, {"PUT": change(core.update_property)}),
    (r"/api/properties/%s/rates" % N, {"GET": ok(core.list_rates), "POST": make(core.create_rate)}),
    (r"/api/properties/%s/units" % N, {"POST": make(core.create_unit)}),
    (r"/api/properties/%s/meters" % N, {"GET": ok(core.list_meters), "POST": make(core.create_meter)}),
    (r"/api/properties/%s/periods" % N, {"POST": make(core.create_period)}),
    (r"/api/tenants", {"GET": ok(core.list_tenants), "POST": make(core.create_tenant)}),
    (r"/api/tenants/%s" % N, {"PUT": change(core.update_tenant)}),
    (r"/api/tenants/%s/statements" % N, {"GET": lambda db, user, ids, body, query: json_response(
        core.statements(db, user, ids[0], query.get("service")))}),
    (r"/api/periods", {"GET": lambda db, user, ids, body, query: json_response(
        core.list_periods(db, user, query_int(query, "property_id"), query.get("service")))}),
    (r"/api/periods/%s" % N, {"GET": ok(core.period_detail), "PUT": change(core.update_period),
                              "DELETE": ok(core.delete_period)}),
    (r"/api/periods/%s/bill" % N, {"GET": ok(core.bill_for)}),
    (r"/api/periods/%s/bill\.csv" % N, {"GET": csv_route}),
    (r"/api/audit", {"GET": ok(core.audit_log)}),
    (r"/api/periods/%s/settle" % N, {"POST": change(core.settle_period)}),
    (r"/api/periods/%s/amend" % N, {"POST": change(core.amend_period)}),
    (r"/api/periods/%s/revisions" % N, {"GET": ok(core.list_revisions)}),
    (r"/api/properties/%s/fees" % N, {"POST": make(money.create_fee)}),
    (r"/api/invoices/generate", {"POST": make(money.generate_invoices)}),
    (r"/api/invoices", {"GET": lambda db, user, ids, body, query: json_response(money.list_invoices(
        db, user, query.get("month"), query_int(query, "tenant_id"), query.get("status")))}),
    (r"/api/invoices\.csv", {"GET": lambda db, user, ids, body, query: csv_response(
        money.invoices_csv(db, user, query.get("month")), "invoices.csv")}),
    (r"/api/invoices/%s" % N, {"GET": ok(money.get_invoice)}),
    (r"/api/invoices/%s/regenerate" % N, {"POST": change(money.regenerate_invoice)}),
    (r"/api/invoices/%s/payments" % N, {"POST": make(money.add_payment)}),
    (r"/api/tenants/%s/deposit-entries" % N, {"POST": make(money.add_deposit_entry)}),
    (r"/api/tenants/%s/deposit" % N, {"GET": ok(money.get_deposit)}),
    (r"/api/tenants/%s/checkout" % N, {"POST": change(money.checkout)}),
    (r"/api/dashboard", {"GET": ok(money.dashboard)}),
    (r"/api/overview", {"GET": lambda db, user, ids, body, query: json_response(
        money.overview(db, user, query.get("month")))}),
    (r"/api/settings", {"GET": ok(money.get_settings), "PUT": change(money.put_settings)}),
    (r"/api/notification-rules", {"GET": ok(notify.get_rules), "PUT": change(notify.put_rules)}),
    (r"/api/notifications/tick", {"POST": change(notify.tick)}),
    (r"/api/notifications", {"GET": lambda db, user, ids, body, query: json_response(
        notify.list_outbox(db, user, query_int(query, "tenant_id"), query.get("status")))}),
    (r"/api/me/notifications", {"GET": ok(notify.my_notifications)}),
    (r"/api/me/notification-prefs", {"GET": ok(notify.get_prefs), "PUT": change(notify.put_prefs)}),
]]


def parse_body(raw):
    def refuse(value):
        raise ValueError(value)
    try:
        body = json.loads(raw.decode("utf-8"), parse_constant=refuse)
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise ApiError(400, "bad_json", "The body must be a JSON object.")
    return body


class Handler(BaseHTTPRequestHandler):
    app = None
    timeout = 60
    server_version = "roommeter"
    sys_version = ""

    def log_message(self, *args):
        pass

    def send(self, response):
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for key, value in response.headers:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(response.body)

    def send_error(self, code, message=None, explain=None):
        """Errors found by the base class (bad request line, unknown method...) in the same JSON form."""
        if code == 501:
            code = 405
        self.close_connection = True
        self.send(error_response(ApiError(code, "bad_request", "The request cannot be handled.")))

    def read_body(self):
        if self.headers.get("Transfer-Encoding"):
            raise ApiError(400, "bad_json", "Send the body with Content-Length.")
        length = self.headers.get("Content-Length", "0").strip()
        if not re.fullmatch(r"[0-9]{1,15}", length):
            raise ApiError(400, "bad_json", "Bad Content-Length.")
        length = int(length)
        if length > MAX_BODY:
            left = min(length, DRAIN_LIMIT)  # read it away so that the client can see the answer
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
            raise ApiError(413, "too_large", "The body is over 6 MB.")
        return self.rfile.read(length)

    def token(self):
        for part in self.headers.get("Cookie", "").split(";"):
            key, _, value = part.strip().partition("=")
            if key == "session":
                return value
        return None

    def respond(self):
        method = "GET" if self.command == "HEAD" else self.command
        raw = self.read_body()
        try:
            url = urlsplit(self.path)
        except ValueError:
            raise not_found()
        path = url.path
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        origin = self.headers.get("Origin")
        if origin is not None:
            try:
                host = urlsplit(origin).netloc.lower()
            except ValueError:
                host = None
            if host != self.headers.get("Host", "").lower():
                raise ApiError(403, "origin", "Requests from another origin are refused.")
        token = self.token()
        if path == "/api/login":
            if method != "POST":
                raise ApiError(405, "method_not_allowed", "Use POST.")
            return self.app.login(parse_body(raw), token)
        session = self.app.session(token)
        api = path == "/api" or path.startswith("/api/")
        if api and not session:
            raise ApiError(401, "login_required", "Log in first.")
        if method != "GET":
            if session:
                given = self.headers.get("X-CSRF-Token", "")
                if not hmac.compare_digest(given.encode("utf-8"), session["csrf"].encode("utf-8")):
                    raise ApiError(403, "csrf", "Missing or wrong X-CSRF-Token.")
            elif not api:
                raise ApiError(405, "method_not_allowed", "Only GET here.")
        if path == "/api/logout":
            if method != "POST":
                raise ApiError(405, "method_not_allowed", "Use POST.")
            self.app.drop_session(token)
            return json_response({}, headers=[("Set-Cookie", "session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")])
        if not api:
            return self.page(method, path, query, session)
        for pattern, methods in ROUTES:
            match = pattern.fullmatch(path)
            if not match:
                continue
            if method not in methods:
                raise ApiError(405, "method_not_allowed", "That method is not for this path.")
            body = None
            if method in ("POST", "PUT"):  # settle and regenerate have nothing to say
                body = {} if not raw and path.endswith(("/settle", "/regenerate", "/tick")) else parse_body(raw)
            return self.with_db(methods[method], session["user"], [int(g) for g in match.groups()], body, query,
                                write=method != "GET")
        raise not_found()

    def with_db(self, fn, *args, write=False):
        with self.app.db_lock:
            db = rm_db.connect(self.app.db_path)
            try:
                with db:  # commit on success, roll back on an exception
                    if write:  # take the write lock now: the command line tick may be running too
                        db.execute("BEGIN IMMEDIATE")
                    return fn(db, *args)
            finally:
                db.close()

    def page(self, method, path, query, session):
        if path in pages.STATIC and method == "GET":
            content_type, text = pages.STATIC[path]
            return Response(200, text.encode("utf-8"), content_type)
        found = pages.find(path)
        if not found:
            raise not_found()
        if method != "GET":
            raise ApiError(405, "method_not_allowed", "Only GET here.")
        fn, ids, public = found
        if public:
            return html_response(fn())
        if not session:
            return html_response(pages.error_page(401, "Please log in."), 401)
        def render(db, *args):
            if session["user"]["role"] == "tenant":  # for the link to the contract page
                return fn(db, dict(session, tenant_id=core.own_tenant(db, session["user"])["id"]), ids, query)
            return fn(db, session, ids, query)

        try:
            return html_response(self.with_db(render))
        except ApiError as error:
            return html_response(pages.error_page(error.status, error.message), error.status)

    def handle_any(self):
        try:
            try:
                response = self.respond()
            except ApiError as error:
                response = error_response(error)
            except (ConnectionError, TimeoutError, OSError):
                raise
            except Exception:
                traceback.print_exc(file=sys.stderr)
                response = error_response(ApiError(500, "server_error", "Something went wrong."))
            self.send(response)
        except (ConnectionError, TimeoutError, OSError):
            self.close_connection = True

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = handle_any


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


def serve(port, app):
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = Server(("127.0.0.1", port), handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
