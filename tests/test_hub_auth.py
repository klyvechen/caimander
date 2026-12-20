"""Sign-in, sessions and CSRF of the hub service (SPEC 16.6 to 16.9), against a fake GitHub on this machine. Fake data only."""
import base64
import hashlib
import io
import json
import os
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from hub_service import app, auth, config, db, log
from hub_service.app import Route

BASE = 1_800_000_000
DAY = 86400
CLIENT_PASS = "demo-client-pass-" + "x" * 20
REDIRECT = "http://127.0.0.1:8765/auth/github/callback"
ORIGIN = "http://127.0.0.1:8765"


class FakeGitHub:
    """A small local stand-in for github.com and api.github.com: it checks the client, the redirect address and PKCE."""

    def __init__(self):
        self.grants, self.tokens, self.exchanges, self.counter = {}, {}, [], 0
        self.redirect_token = self.redirect_user = None
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def send(self, status, data):
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def redirect(self, where):
                self.send_response(302)
                self.send_header("Location", where)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                if fake.redirect_token:
                    return self.redirect(fake.redirect_token)
                form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
                fake.exchanges.append(form)
                grant = fake.grants.pop(form.get("code"), None)
                challenge = base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
                if (self.path != "/login/oauth/access_token" or grant is None or form.get("client_id") != "demo-client"
                        or form.get("client_secret") != CLIENT_PASS or form.get("redirect_uri") != REDIRECT or grant[0] != challenge):
                    return self.send(200, {"error": "bad_verification_code"})
                fake.counter += 1
                token = "fake-access-token-%d-abcdefghijklmnop" % fake.counter
                fake.tokens[token] = grant[1]
                self.send(200, {"access_token": token, "token_type": "bearer"})

            def do_GET(self):
                if fake.redirect_user:
                    return self.redirect(fake.redirect_user)
                user = fake.tokens.get(self.headers.get("Authorization", "")[7:])
                if self.path != "/user" or user is None:
                    return self.send(401, {})
                self.send(200, user)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def grant(self, code, challenge, user):
        self.grants[code] = (challenge, user)

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class Recorder:
    """A server that only writes down what reaches it: a redirect must never lead anything here."""

    def __init__(self):
        self.seen = []
        rec = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                rec.seen.append((self.path, self.headers.get("Authorization"), self.headers.get("Content-Length")))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
            do_GET = do_POST = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/elsewhere" % self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def person(number, login):
    return {"id": number, "login": login, "created_at": "2020-01-02T03:04:05Z"}


class Reply:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body

    def header(self, name):
        return [v for k, v in self.headers if k.lower() == name.lower()]

    def cookies(self):
        return {c.split("=", 1)[0]: c for c in self.header("Set-Cookie")}

    @property
    def json(self):
        return json.loads(self.body) if self.body else None


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.github = FakeGitHub()
        self.addCleanup(self.github.stop)
        self.env = {"HUB_DB_PATH": os.path.join(tmp.name, "hub.db"), "HUB_ADDRESS_KEY": "k" * 32, "HUB_ID_HASH_KEY": "i" * 32, "HUB_OAUTH_CLIENT_ID": "demo-client",
                    "HUB_OAUTH_CLIENT_SECRET": CLIENT_PASS, "HUB_OAUTH_REDIRECT": REDIRECT,
                    "HUB_GITHUB_URL": self.github.url, "HUB_GITHUB_API_URL": self.github.url}
        self.config = config.load(self.env)
        conn = db.connect(self.config.db_path)
        db.migrate(conn)
        conn.close()
        self.now = [BASE]
        self.stream = io.StringIO()
        handler = log.setup(self.stream)
        self.addCleanup(log.logger.removeHandler, handler)
        self.app = app.make_app(self.config, clock=lambda: self.now[0])

    def call(self, method, path, body=b"", cookies=None, origin=None, csrf=None, content_type="application/json", query="", extra=None):
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "wsgi.input": io.BytesIO(body),
                   "CONTENT_LENGTH": str(len(body)), "REMOTE_ADDR": "203.0.113.9", "HTTP_HOST": "127.0.0.1:8765"}
        if content_type:
            environ["CONTENT_TYPE"] = content_type
        if cookies:
            environ["HTTP_COOKIE"] = "; ".join("%s=%s" % kv for kv in cookies.items())
        if origin:
            environ["HTTP_ORIGIN"] = origin
        if csrf:
            environ["HTTP_X_CSRF_TOKEN"] = csrf
        environ.update(extra or {})
        seen = {}
        out = self.app(environ, lambda status, headers: seen.update(status=int(status.split()[0]), headers=headers))
        return Reply(seen["status"], seen["headers"], b"".join(out))

    def begin(self, user=None, query=""):
        """Starts a sign-in and 'authorizes' it at the fake GitHub. Returns (state, handle cookie value, code)."""
        start = self.call("GET", "/auth/github", query=query)
        self.assertEqual(302, start.status)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(start.header("Location")[0]).query)
        handle = start.cookies()[auth.STATE_COOKIE].split(";")[0].split("=", 1)[1]
        self.codes = getattr(self, "codes", 0) + 1
        code = "code-%d-%s" % (self.codes, query["state"][0][:6])
        self.github.grant(code, query["code_challenge"][0], user or person(1001, "demo-user"))
        return query["state"][0], handle, code

    def finish(self, state, handle, code, **more):
        return self.call("GET", "/auth/github/callback", cookies={auth.STATE_COOKIE: handle, **more.pop("cookies", {})},
                         query=urllib.parse.urlencode({"code": code, "state": state}), **more)

    def sign_in(self, user=None, cookies=None, read_notice=True, query=""):
        state, handle, code = self.begin(user, query)
        reply = self.finish(state, handle, code, cookies=cookies or {})
        self.assertEqual(302, reply.status, reply.body)
        token = reply.cookies()[auth.SESSION_COOKIE].split(";")[0].split("=", 1)[1]
        if read_notice:                  # the person pressed Continue on the notice (the API refuses anyone who has not, 16.20)
            conn = db.connect(self.config.db_path)
            try:
                uid = conn.execute("SELECT user_id FROM sessions WHERE token_hash = ?", (auth.digest(token),)).fetchone()["user_id"]
                conn.execute("INSERT INTO consents (user_id, notice_version, at) VALUES (?, ?, ?)", (uid, "1", "t"))
            finally:
                conn.close()
        return token, reply

    def session(self, token):
        return {auth.SESSION_COOKIE: token}

    def me(self, token):
        return self.call("GET", "/api/me", cookies=self.session(token))

    def rows(self, table):
        conn = db.connect(self.config.db_path)
        try:
            return conn.execute("SELECT * FROM %s" % table).fetchall()
        finally:
            conn.close()


class SignInTest(Base):
    def test_the_good_flow_end_to_end_and_the_cookies_are_exactly_as_specified(self):
        start = self.call("GET", "/auth/github")
        location = urllib.parse.urlsplit(start.header("Location")[0])
        query = urllib.parse.parse_qs(location.query)
        self.assertEqual(self.github.url, "%s://%s" % (location.scheme, location.netloc))
        self.assertEqual("/login/oauth/authorize", location.path)
        self.assertEqual(["demo-client"], query["client_id"])
        self.assertEqual([REDIRECT], query["redirect_uri"])
        self.assertEqual(["S256"], query["code_challenge_method"])
        self.assertNotIn("code_verifier", query)
        self.assertNotIn(CLIENT_PASS, start.header("Location")[0])
        state_cookie = start.cookies()[auth.STATE_COOKIE]
        self.assertRegex(state_cookie, r"^__Host-hub_oauth=[A-Za-z0-9_-]{40,}; Max-Age=600; Path=/; Secure; HttpOnly; SameSite=Lax$")
        self.assertNotIn("Domain", state_cookie)
        token, reply = self.sign_in()
        self.assertEqual(["/notice"], reply.header("Location"))
        cookies = reply.cookies()
        self.assertRegex(cookies[auth.SESSION_COOKIE], r"^__Host-hub_session=[A-Za-z0-9_-]{40,}; Max-Age=2592000; Path=/; Secure; HttpOnly; SameSite=Lax$")
        self.assertEqual("__Host-hub_oauth=deleted; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax", cookies[auth.STATE_COOKIE])
        me = self.me(token).json["data"]
        self.assertEqual(("demo-user", "user"), (me["login"], me["role"]))
        self.assertRegex(me["csrf_token"], r"^[0-9a-f]{64}$")
        users = self.rows("users")
        self.assertEqual([(1001, "demo-user", "2020-01-02T03:04:05Z")], [(u["github_id"], u["login"], u["github_created"]) for u in users])

    def test_a_second_sign_in_updates_the_same_user_and_never_makes_a_second(self):
        self.sign_in(person(1001, "demo-user"))
        self.sign_in(person(1001, "demo-renamed"))
        self.assertEqual(["demo-renamed"], [u["login"] for u in self.rows("users")])

    def test_wrong_missing_or_foreign_state_fails_the_same_way_and_never_asks_github(self):
        state, handle, code = self.begin()
        other_state, other_handle, other_code = self.begin(person(1002, "demo-other"))
        for case in (self.finish("wrong-state", handle, code), self.finish("", handle, code),
                     self.call("GET", "/auth/github/callback", cookies={auth.STATE_COOKIE: handle}, query="code=%s" % code),
                     self.call("GET", "/auth/github/callback", cookies={auth.STATE_COOKIE: handle}, query="state=%s" % state),
                     self.call("GET", "/auth/github/callback", query=urllib.parse.urlencode({"code": code, "state": state})),     # no handle cookie
                     self.finish(state, other_handle, code),          # another browser's handle
                     self.call("GET", "/auth/github/callback", cookies={auth.STATE_COOKIE: handle}, query="code=a&code=b&state=" + state),
                     self.call("GET", "/auth/github/callback")):
            self.assertEqual(400, case.status)
            self.assertEqual({"code": "sign_in_failed"}, case.json["error"])
            self.assertIn("Max-Age=0", case.cookies()[auth.STATE_COOKIE])
        self.assertEqual([], self.github.exchanges)
        self.assertEqual([], self.rows("sessions"))

    def test_a_state_can_be_used_once_even_when_the_first_use_failed(self):
        state, handle, code = self.begin()
        self.assertEqual(302, self.finish(state, handle, code).status)
        self.assertEqual(400, self.finish(state, handle, code).status)
        state, handle, code = self.begin()
        self.assertEqual(400, self.finish(state, "wrong-handle", code).status)          # the failed try used the state up
        self.assertEqual(400, self.finish(state, handle, code).status)
        self.assertEqual([], [r for r in self.rows("oauth_attempts") if r["used"] == 0 and r["handle_hash"] == auth.digest(handle)])

    def test_an_attempt_expires_after_ten_minutes(self):
        state, handle, code = self.begin()
        self.now[0] += auth.ATTEMPT
        self.assertEqual(400, self.finish(state, handle, code).status)
        self.assertEqual([], self.github.exchanges)
        state, handle, code = self.begin()
        self.now[0] += auth.ATTEMPT - 1
        self.assertEqual(302, self.finish(state, handle, code).status)

    def test_a_wrong_verifier_is_refused_by_github_and_signs_nobody_in(self):
        state, handle, code = self.begin()
        conn = db.connect(self.config.db_path)
        conn.execute("UPDATE oauth_attempts SET verifier = 'not-the-verifier'")
        conn.close()
        self.assertEqual(400, self.finish(state, handle, code).status)
        self.assertEqual(1, len(self.github.exchanges))
        self.assertEqual([], self.rows("sessions"))

    def test_a_redirect_address_from_the_request_is_ignored(self):
        state, handle, code = self.begin()
        reply = self.finish(state, handle, code, extra={"HTTP_HOST": "evil.example.org", "HTTP_X_FORWARDED_HOST": "evil.example.org",
                                                         "HTTP_REFERER": "http://evil.example.org/"})
        self.assertEqual(302, reply.status)
        self.assertEqual(["/notice"], reply.header("Location"))
        self.assertEqual([REDIRECT], [e["redirect_uri"] for e in self.github.exchanges])
        state, handle, code = self.begin()
        query = urllib.parse.urlencode({"code": code, "state": state, "redirect_uri": "http://evil.example.org/", "next": "http://evil.example.org/"})
        reply = self.call("GET", "/auth/github/callback", cookies={auth.STATE_COOKIE: handle}, query=query)
        self.assertEqual(["/notice"], reply.header("Location"))
        self.assertEqual([REDIRECT, REDIRECT], [e["redirect_uri"] for e in self.github.exchanges])

    def test_a_new_session_id_after_sign_in_and_the_old_one_is_gone(self):
        first, _ = self.sign_in()
        second, _ = self.sign_in(cookies=self.session(first))
        self.assertNotEqual(first, second)
        self.assertEqual(401, self.me(first).status)
        self.assertEqual(200, self.me(second).status)
        self.assertEqual(1, len(self.rows("sessions")))
        self.assertEqual([auth.digest(second)], [r["token_hash"] for r in self.rows("sessions")])

    def test_a_github_answer_of_the_wrong_shape_signs_nobody_in(self):
        for answer in (person("1001", "demo-user"), person(1001, "bad login!"), person(-5, "demo-user"), dict(person(1001, "demo-user"), created_at="x"),
                       person(True, "demo-user"), person(1001, "-bad")):
            state, handle, code = self.begin(answer)
            self.assertEqual(400, self.finish(state, handle, code).status, answer)
        self.assertEqual([], self.rows("users"))

    def test_without_sign_in_settings_the_sign_in_routes_say_so(self):
        plain = app.make_app(config.load({k: v for k, v in self.env.items() if not k.startswith("HUB_OAUTH") and not k.startswith("HUB_GITHUB")}))
        for path in ("/auth/github", "/auth/github/callback"):
            seen = {}
            out = plain({"REQUEST_METHOD": "GET", "PATH_INFO": path, "wsgi.input": io.BytesIO(), "CONTENT_LENGTH": "0"},
                        lambda status, headers: seen.update(status=status))
            self.assertTrue(seen["status"].startswith("503"))
            self.assertEqual("not_configured", json.loads(b"".join(out))["error"]["code"])

    def test_the_access_token_is_nowhere_in_the_database_or_the_log(self):
        token, _ = self.sign_in()
        self.finish(*self.begin(), cookies={})
        issued = list(self.github.tokens)
        self.assertTrue(issued)
        conn = db.connect(self.config.db_path)
        dump = "\n".join(conn.iterdump())
        conn.close()
        for secret in issued + [CLIENT_PASS, token]:
            self.assertNotIn(secret, dump)
            self.assertNotIn(secret, self.stream.getvalue())
        self.assertIn(auth.digest(token), dump)          # the session is kept by its hash only

    def test_the_log_holds_no_state_handle_code_or_login(self):
        state, handle, code = self.begin()
        self.finish(state, handle, code)
        text = self.stream.getvalue()
        for word in (state, handle, code, "demo-user", "203.0.113.9"):
            self.assertNotIn(word, text)
        self.assertIn("/auth/github/callback 302", text)


class HardeningTest(Base):
    def test_the_cookie_lives_30_days_and_a_request_on_day_20_still_has_a_good_cookie(self):
        token, reply = self.sign_in()
        self.assertIn("Max-Age=2592000", reply.cookies()[auth.SESSION_COOKIE])
        self.now[0] = BASE + 10 * DAY
        self.assertEqual(200, self.me(token).status)
        self.now[0] = BASE + 20 * DAY
        self.assertEqual(200, self.me(token).status)               # the browser still holds the cookie, and the server still knows it

    def test_too_many_query_fields_is_a_failed_sign_in_and_not_an_error(self):
        state, handle, code = self.begin()
        query = urllib.parse.urlencode({"code": code, "state": state, **{"f%d" % n: "x" for n in range(19)}})        # 21 fields
        reply = self.call("GET", "/auth/github/callback", cookies={auth.STATE_COOKIE: handle}, query=query)
        self.assertEqual((400, {"code": "sign_in_failed"}), (reply.status, reply.json["error"]))
        self.assertEqual(200, self.call("GET", "/api/health", query="&".join("a%d=1" % n for n in range(500))).status)

    def test_the_attempts_are_indexed_by_expiry(self):
        conn = db.connect(self.config.db_path)
        names = {r["name"] for r in conn.execute("PRAGMA index_list(oauth_attempts)")}
        conn.close()
        self.assertIn("oauth_attempts_expires", names)

    def test_github_answering_with_a_redirect_is_a_failure_and_nothing_is_sent_on(self):
        elsewhere = Recorder()
        self.addCleanup(elsewhere.stop)
        self.github.redirect_token = elsewhere.url                  # the code exchange (it carries the client password)
        state, handle, code = self.begin()
        self.assertEqual(400, self.finish(state, handle, code).status)
        self.github.redirect_token = None
        self.github.redirect_user = elsewhere.url                   # the profile call (it carries the access token)
        state, handle, code = self.begin()
        self.assertEqual(400, self.finish(state, handle, code).status)
        self.assertEqual([], elsewhere.seen)
        self.assertEqual([], self.rows("sessions"))

    def test_a_route_nobody_marked_needs_a_session(self):
        marked = {("GET", "/api/test/new"): lambda ctx: (200, {"ok": 1}), ("POST", "/api/test/new"): lambda ctx: (200, {}),
                  ("GET", "/api/test/public"): Route(lambda ctx: (200, {}), False)}
        self.app = app.make_app(self.config, marked, clock=lambda: self.now[0])
        self.assertEqual(401, self.call("GET", "/api/test/new").status)
        self.assertEqual(401, self.call("POST", "/api/test/new").status)
        self.assertEqual(200, self.call("GET", "/api/test/public").status)
        token, _ = self.sign_in()
        self.assertEqual(200, self.call("GET", "/api/test/new", cookies=self.session(token)).status)
        self.assertEqual(403, self.call("POST", "/api/test/new", cookies=self.session(token)).status)         # and a POST still needs the rest

    def test_the_routes_of_the_service_that_are_open_are_exactly_these(self):
        from hub_service import routes
        open_ones = sorted(path for (method, path), route in {**routes.ROUTES, **app._routes()}.items() if route.protected is False)
        self.assertEqual(["/", "/account", "/api/health", "/assets/{name}", "/auth/github", "/auth/github/callback", "/deleted", "/mine", "/notice", "/privacy", "/queue",
                          "/queue/{id}", "/search", "/signin", "/submit", "/submit/{id}"], open_ones)      # the pages read the session themselves (16.20)


class AddressConfigTest(unittest.TestCase):
    ENV = {"HUB_DB_PATH": "x.db", "HUB_ADDRESS_KEY": "k" * 32, "HUB_ID_HASH_KEY": "i" * 32, "HUB_OAUTH_CLIENT_ID": "demo-client", "HUB_OAUTH_CLIENT_SECRET": CLIENT_PASS}

    def load(self, **more):
        return config.load(dict(self.ENV, **more))

    def test_the_redirect_is_written_the_way_a_browser_writes_an_origin(self):
        cfg = self.load(HUB_OAUTH_REDIRECT="https://App.Hub.Example.ORG:443/auth/github/callback")
        self.assertEqual("https://app.hub.example.org/auth/github/callback", cfg.oauth_redirect)
        self.assertEqual("https://app.hub.example.org", cfg.origin)
        self.assertEqual("http://127.0.0.1:8765", self.load(HUB_OAUTH_REDIRECT="http://127.0.0.1:8765/cb").origin)
        self.assertEqual("http://localhost", self.load(HUB_OAUTH_REDIRECT="http://LOCALHOST:80/cb").origin)
        self.assertEqual("https://app.example.org:8443", self.load(HUB_OAUTH_REDIRECT="https://app.example.org:8443/cb").origin)

    def test_a_redirect_with_a_user_name_a_query_or_plain_http_to_another_host_is_refused(self):
        for value in ("https://user@app.example.org/cb", "https://user:pass@app.example.org/cb", "https://app.example.org/cb?a=b",
                      "https://app.example.org/cb#x", "http://app.example.org/cb", "ftp://app.example.org/cb", "https://app.example.org:99999/cb",
                      " https://app.example.org/cb", "https://app.example.org/cb ", "https://app.exämple.org/cb"):
            with self.assertRaises(config.ConfigError, msg=value) as caught:
                self.load(HUB_OAUTH_REDIRECT=value)
            self.assertEqual("HUB_OAUTH_REDIRECT", caught.exception.name)

    def test_github_is_https_unless_it_is_this_machine(self):
        redirect = "https://app.example.org/cb"
        self.assertEqual("http://127.0.0.1:9", self.load(HUB_OAUTH_REDIRECT=redirect, HUB_GITHUB_URL="http://127.0.0.1:9/").github_url)
        self.assertEqual("https://git.example.org", self.load(HUB_OAUTH_REDIRECT=redirect, HUB_GITHUB_URL="https://Git.Example.org:443").github_url)
        for name in ("HUB_GITHUB_URL", "HUB_GITHUB_API_URL"):
            for value in ("http://github.com", "http://api.github.com", "http://10.0.0.5", "https://user@git.example.org"):
                with self.assertRaises(config.ConfigError, msg=value) as caught:
                    self.load(HUB_OAUTH_REDIRECT=redirect, **{name: value})
                self.assertEqual(name, caught.exception.name)


class CsrfTest(Base):
    def setUp(self):
        super().setUp()
        self.token, _ = self.sign_in()
        self.csrf = self.me(self.token).json["data"]["csrf_token"]

    def post(self, path="/api/logout", **kw):
        kw.setdefault("origin", ORIGIN)
        kw.setdefault("csrf", self.csrf)
        kw.setdefault("cookies", self.session(self.token))
        return self.call("POST", path, **kw)

    def refused(self, reply, status, code):
        self.assertEqual(status, reply.status)
        self.assertEqual({"code": code}, reply.json["error"])
        self.assertEqual(1, len(self.rows("sessions")))             # nothing was done

    def test_a_state_changing_call_needs_the_session_the_origin_and_the_token(self):
        self.refused(self.post(cookies={}), 401, "unauthorized")
        self.refused(self.post(cookies=self.session("not-a-session")), 401, "unauthorized")
        self.refused(self.post(csrf="0" * 64), 403, "bad_csrf")
        self.refused(self.post(csrf=""), 403, "bad_csrf")
        self.refused(self.post(origin="http://evil.example.org"), 403, "bad_origin")
        self.refused(self.post(origin=""), 403, "bad_origin")
        self.refused(self.post(origin=ORIGIN + ".evil.example.org"), 403, "bad_origin")
        self.refused(self.post(origin="null"), 403, "bad_origin")

    def test_the_token_of_another_session_is_not_accepted(self):
        other, _ = self.sign_in(person(1002, "demo-other"))
        other_csrf = self.me(other).json["data"]["csrf_token"]
        self.assertNotEqual(self.csrf, other_csrf)
        reply = self.post(csrf=other_csrf)
        self.assertEqual(403, reply.status)
        self.assertEqual(2, len(self.rows("sessions")))

    def test_a_form_body_is_refused_even_with_every_other_check_passing(self):
        self.refused(self.post(body=b"a=1", content_type="application/x-www-form-urlencoded"), 415, "unsupported_media_type")
        self.refused(self.post(content_type="application/x-www-form-urlencoded"), 415, "unsupported_media_type")
        self.refused(self.post(content_type="text/plain", body=b"{}"), 415, "unsupported_media_type")
        self.refused(self.post(content_type=""), 415, "unsupported_media_type")

    def test_a_get_needs_the_session_but_no_token(self):
        self.assertEqual(200, self.call("GET", "/api/me", cookies=self.session(self.token)).status)
        self.assertEqual(401, self.call("GET", "/api/me").status)

    def test_two_session_cookies_of_the_same_name_are_no_session(self):
        reply = self.call("GET", "/api/me", extra={"HTTP_COOKIE": "%s=%s; %s=%s" % (auth.SESSION_COOKIE, self.token, auth.SESSION_COOKIE, self.token)})
        self.assertEqual(401, reply.status)

    def test_sign_out_removes_the_row_and_clears_the_cookie(self):
        reply = self.post()
        self.assertEqual(200, reply.status)
        self.assertEqual("__Host-hub_session=deleted; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax", reply.cookies()[auth.SESSION_COOKIE])
        self.assertEqual([], self.rows("sessions"))
        self.assertEqual(401, self.me(self.token).status)

    def test_sign_out_everywhere_removes_every_session_of_this_person_and_nobody_elses(self):
        second, _ = self.sign_in()
        other, _ = self.sign_in(person(1002, "demo-other"))
        self.assertEqual(3, len(self.rows("sessions")))
        self.assertEqual(200, self.post("/api/logout-all").status)
        self.assertEqual([auth.digest(other)], [r["token_hash"] for r in self.rows("sessions")])
        self.assertEqual(401, self.me(second).status)
        self.assertEqual(200, self.me(other).status)


class HeadersTest(Base):
    def test_every_route_and_every_error_carries_the_security_headers(self):
        token, _ = self.sign_in()
        csrf = self.me(token).json["data"]["csrf_token"]
        replies = [self.call("GET", "/api/health"), self.call("GET", "/auth/github"), self.call("GET", "/auth/github/callback"),
                   self.call("GET", "/api/me"), self.me(token), self.call("GET", "/nothing"), self.call("POST", "/api/health"),
                   self.call("POST", "/api/logout"), self.call("POST", "/api/logout", cookies=self.session(token), origin=ORIGIN, csrf="bad"),
                   self.call("POST", "/api/logout", b"x", content_type="text/plain"), self.call("GET", "/api/me", extra={"CONTENT_LENGTH": "abc"}),
                   self.call("POST", "/api/logout", cookies=self.session(token), origin=ORIGIN, csrf=csrf)]
        self.assertEqual({200, 302, 400, 401, 403, 404, 405}, {r.status for r in replies} - {411, 415})
        for reply in replies:
            csp = reply.header("Content-Security-Policy")
            self.assertEqual(1, len(csp), reply.status)
            self.assertNotIn("unsafe-inline", csp[0])
            self.assertNotIn("unsafe-eval", csp[0])
            self.assertNotIn("*", csp[0])
            self.assertNotIn("http:", csp[0])
            self.assertNotIn("https:", csp[0])
            self.assertIn("default-src 'none'", csp[0])
            self.assertIn("frame-ancestors 'none'", csp[0])
            self.assertEqual(["nosniff"], reply.header("X-Content-Type-Options"))
            self.assertEqual(["no-referrer"], reply.header("Referrer-Policy"))
            self.assertEqual(["no-store"], reply.header("Cache-Control"))
            self.assertEqual(1, len(reply.header("X-Request-Id")))


class LifetimeTest(Base):
    def test_a_session_lasts_14_days_from_its_last_use_and_slides_forward(self):
        token, _ = self.sign_in()
        self.now[0] = BASE + 13 * DAY
        self.assertEqual(200, self.me(token).status)               # used on day 13: now good until day 27
        self.now[0] = BASE + 26 * DAY
        self.assertEqual(200, self.me(token).status)
        self.now[0] = BASE + 26 * DAY + 14 * DAY
        self.assertEqual(401, self.me(token).status)               # idle for 14 days
        self.assertEqual([], self.rows("sessions"))                # and the row is gone

    def test_an_unused_session_is_dead_after_14_days(self):
        token, _ = self.sign_in()
        self.now[0] = BASE + 14 * DAY - 1
        self.assertEqual(200, self.me(token).status)
        token, _ = self.sign_in()
        self.now[0] += 14 * DAY
        self.assertEqual(401, self.me(token).status)

    def test_it_is_dead_at_day_31_whatever_its_use_and_never_lives_past_30(self):
        token, _ = self.sign_in()
        for day in (10, 20, 29):
            self.now[0] = BASE + day * DAY
            self.assertEqual(200, self.me(token).status, day)
        self.assertEqual(BASE + 30 * DAY, __import__("hub_service.clock", fromlist=["x"]).seconds(self.rows("sessions")[0]["expires"]))
        self.now[0] = BASE + 30 * DAY
        self.assertEqual(401, self.me(token).status)
        token, _ = self.sign_in()
        for day in range(1, 31):
            self.now[0] = BASE + 30 * DAY + day * DAY
            self.me(token)
        self.now[0] = BASE + 30 * DAY + 31 * DAY
        self.assertEqual(401, self.me(token).status)


class FrameworkTest(Base):
    def test_a_route_can_opt_out_of_protection_only_by_saying_so(self):
        marker = []
        local = app.make_app(self.config, {("POST", "/api/test/open"): Route(lambda ctx: marker.append(1) or (200, {}), False),
                                           ("POST", "/api/test/closed"): lambda ctx: marker.append(2) or (200, {})}, clock=lambda: self.now[0])

        def post(path):
            seen = {}
            out = local({"REQUEST_METHOD": "POST", "PATH_INFO": path, "wsgi.input": io.BytesIO(b"{}"), "CONTENT_LENGTH": "2",
                         "CONTENT_TYPE": "application/json"}, lambda status, headers: seen.update(status=int(status.split()[0])))
            b"".join(out)
            return seen["status"]
        self.assertEqual(200, post("/api/test/open"))
        self.assertEqual(401, post("/api/test/closed"))
        self.assertEqual([1], marker)


if __name__ == "__main__":
    unittest.main()
