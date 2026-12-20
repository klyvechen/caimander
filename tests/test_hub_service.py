"""The hub service skeleton (SPEC 16): settings, migrations, answers, the log, the dependency pins. Fake data only."""
import contextlib
import importlib.util
import socket
import stat
import time
import io
import json
import logging
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from wsgiref.simple_server import make_server

from caimander import i18n
from hub_service import __main__ as service_main
from hub_service import app, config, db, log
from hub_service.app import Route

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = "k" * 32


def spec(name, path):
    s = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.env = {"HUB_DB_PATH": os.path.join(self.dir, "hub.db"), "HUB_ADDRESS_KEY": KEY}


class ConfigTest(Base):
    def test_defaults_are_local_only(self):
        c = config.load(self.env)
        self.assertEqual(("127.0.0.1", 8765), (c.host, c.port))

    def test_each_wrong_setting_names_the_variable_and_never_the_value(self):
        secret = "SECRET-" + "z" * 40
        bad = [({"HUB_DB_PATH": ""}, "HUB_DB_PATH"), ({"HUB_ADDRESS_KEY": "short" + secret[:0]}, "HUB_ADDRESS_KEY"),
               ({"HUB_HOST": "0.0.0.0"}, "HUB_HOST"), ({"HUB_HOST": "203.0.113.5"}, "HUB_HOST"), ({"HUB_HOST": "::"}, "HUB_HOST"), ({"HUB_HOST": "::1"}, "HUB_HOST"), ({"HUB_PROXY_HEADER": "X Forwarded"}, "HUB_PROXY_HEADER"),
               ({"HUB_HOST": "hub.example.org"}, "HUB_HOST"), ({"HUB_PORT": "80"}, "HUB_PORT"), ({"HUB_PORT": "70000"}, "HUB_PORT"),
               ({"HUB_PORT": "abc"}, "HUB_PORT"), ({"HUB_PORT": "８０８０"}, "HUB_PORT")]
        for change, name in bad:
            with self.assertRaises(config.ConfigError) as caught:
                config.load(dict(self.env, **change))
            self.assertEqual(name, caught.exception.name, change)
        with self.assertRaises(config.ConfigError):
            config.load(dict(self.env, HUB_ADDRESS_KEY=secret[:10]))
        self.addCleanup(i18n.set_lang, i18n.lang())
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(2, service_main.main(dict(self.env, HUB_ADDRESS_KEY=secret[:10], CAIMANDER_LANG="en")))
        self.assertIn("HUB_ADDRESS_KEY", out.getvalue())
        self.assertNotIn(secret[:10], out.getvalue())

    def test_loopback_names_are_accepted(self):
        for host in ("127.0.0.1", "127.5.5.5", "localhost"):
            self.assertTrue(config.load(dict(self.env, HUB_HOST=host)).host)

    def test_the_messages_exist_in_both_languages_and_the_english_has_no_cjk(self):
        for key in ("svc.config_missing", "svc.config_key", "svc.config_bind", "svc.config_port", "svc.config_header", "svc.db_too_new", "svc.listening"):
            self.assertIn(key, i18n.EN)
            self.assertIn(key, i18n.ZH)
            self.assertFalse(any("\u4e00" <= ch <= "\u9fff" for ch in i18n.EN[key]), key)


class MigrationTest(Base):
    def tables(self, conn):
        return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def test_from_empty_creates_every_table_of_the_adr_and_again_changes_nothing(self):
        conn = db.connect(self.env["HUB_DB_PATH"])
        self.assertEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13], db.migrate(conn))
        first = self.tables(conn)
        for name in ("users", "sessions", "oauth_attempts", "consents", "submissions", "reviews", "workflow_owners", "reservations",
                     "likes", "favourites", "blocks", "deletions", "audit", "schema_migrations"):
            self.assertIn(name, first)
        self.assertEqual([], db.migrate(conn))
        self.assertEqual(first, self.tables(conn))
        self.assertEqual(13, conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0])
        self.assertEqual("wal", conn.execute("PRAGMA journal_mode").fetchone()[0])
        self.assertEqual(1, conn.execute("PRAGMA foreign_keys").fetchone()[0])

    def test_likes_and_favourites_have_no_time_and_a_session_holds_only_a_hash_column(self):
        conn = db.connect(self.env["HUB_DB_PATH"])
        db.migrate(conn)
        for table in ("likes", "favourites"):
            self.assertEqual({"user_id", "workflow_id"}, {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)})
        self.assertIn("token_hash", {r[1] for r in conn.execute("PRAGMA table_info(sessions)")})
        self.assertNotIn("token", {r[1] for r in conn.execute("PRAGMA table_info(sessions)")})

    def test_a_bad_row_is_refused_and_deleting_a_user_removes_the_rows_that_follow(self):
        conn = db.connect(self.env["HUB_DB_PATH"])
        db.migrate(conn)
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (1, 'demo-user', 't', 't')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO users (github_id, login, role, github_created, created) VALUES (2, 'x', 'root', 't', 't')")
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (1, 'nope', x'00', 'h', 't', 't')")
        conn.execute("INSERT INTO likes VALUES (1, 'demo-flow')")
        conn.execute("DELETE FROM users WHERE id = 1")
        self.assertEqual(0, conn.execute("SELECT COUNT(*) FROM likes").fetchone()[0])

    def test_a_failing_migration_leaves_nothing_half_done_and_a_newer_file_is_not_touched(self):
        conn = db.connect(self.env["HUB_DB_PATH"])
        old = db.MIGRATIONS
        try:
            db.MIGRATIONS = [(1, "CREATE TABLE one (x); CREATE TABLE one (x);")]
            with self.assertRaises(sqlite3.OperationalError):
                db.migrate(conn)
            self.assertNotIn("one", self.tables(conn))
            self.assertEqual(0, conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0])
            db.MIGRATIONS = old
            db.migrate(conn)
            conn.execute("INSERT INTO schema_migrations VALUES (99)")
            with self.assertRaises(db.TooNew):
                db.migrate(conn)
        finally:
            db.MIGRATIONS = old


class Client:
    """Calls the WSGI app directly."""
    def __init__(self, application):
        self.app = application

    def call(self, method, path, body=b"", content_type="application/json", headers=None, length=None, addr="203.0.113.9", query=""):
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "wsgi.input": io.BytesIO(body),
                   "CONTENT_LENGTH": str(len(body) if length is None else length), "REMOTE_ADDR": addr}
        if content_type:
            environ["CONTENT_TYPE"] = content_type
        environ.update(headers or {})
        seen = {}
        out = self.app(environ, lambda status, hdrs: seen.update(status=int(status.split()[0]), headers=dict(hdrs)))
        return seen["status"], json.loads(b"".join(out)), seen["headers"]


def echo(ctx):
    return 200, {"seen": ctx.json is not None}


def boom(ctx):
    raise RuntimeError("SECRET-BODY-TEXT in an exception")


class AnswersTest(Base):
    def setUp(self):
        super().setUp()
        conn = db.connect(self.env["HUB_DB_PATH"])
        db.migrate(conn)
        conn.close()
        self.client = Client(app.make_app(config.load(self.env), {("POST", "/api/test/echo"): Route(echo, False), ("POST", "/api/test/boom"): Route(boom, False),
                                                                    ("GET", "/api/test/item/{id}"): Route(lambda ctx: (200, {}), False)}))

    def error(self, response, status, code):
        got_status, payload, headers = response
        self.assertEqual(status, got_status)
        self.assertEqual({"ok", "error", "request_id"}, set(payload))
        self.assertEqual({"code": code}, payload["error"])
        self.assertIn(code, app.ERRORS)
        self.assertEqual(app.ERRORS[code], status)
        self.assertEqual(payload["request_id"], headers["X-Request-Id"])
        self.assertEqual("application/json", headers["Content-Type"])

    def test_health_and_the_envelope(self):
        status, payload, headers = self.client.call("GET", "/api/health")
        self.assertEqual((200, True, {"status": "ok"}), (status, payload["ok"], payload["data"]))
        self.assertRegex(payload["request_id"], r"^[0-9a-f]{16}$")
        self.assertEqual("no-store", headers["Cache-Control"])

    def test_unknown_route_and_wrong_method_give_the_fixed_codes(self):
        self.error(self.client.call("GET", "/api/nothing"), 404, "not_found")
        self.error(self.client.call("GET", "/nothing-here"), 404, "not_found")
        response = self.client.call("POST", "/api/health")
        self.error(response, 405, "method_not_allowed")
        self.assertEqual("GET", response[2]["Allow"])
        self.error(self.client.call("GET", "/api/test/item/a/b"), 404, "not_found")

    def test_malformed_json_gives_the_fixed_code_and_never_repeats_the_text(self):
        for body in (b"{", b"not json", b'{"a": 1, "a": 2}', b"[" * 100000, b"\xff\xfe", b'{"a": "SECRET-BODY"'):
            status, payload, _ = self.client.call("POST", "/api/test/echo", body)
            self.error((status, payload, _), 400, "bad_json")
            self.assertNotIn("SECRET", json.dumps(payload))
        self.assertEqual(200, self.client.call("POST", "/api/test/echo", b'{"a": 1}')[0])
        self.assertEqual(200, self.client.call("POST", "/api/test/echo", b"")[0])

    def test_a_129_kib_body_is_refused_before_it_is_read_and_128_kib_is_not(self):
        big = b"x" * (129 * 1024)
        class Never(io.BytesIO):
            def read(self, *a):
                raise AssertionError("read")
        environ = {"REQUEST_METHOD": "POST", "PATH_INFO": "/api/test/echo", "wsgi.input": Never(), "CONTENT_LENGTH": str(len(big)),
                   "CONTENT_TYPE": "application/json", "REMOTE_ADDR": "203.0.113.9"}
        seen = {}
        out = self.client.app(environ, lambda s, h: seen.update(s=s))
        self.assertTrue(seen["s"].startswith("413"))
        self.assertEqual("too_large", json.loads(b"".join(out))["error"]["code"])
        ok = b'{"a": "' + b"y" * (128 * 1024 - 20) + b'"}'
        self.assertEqual(200, self.client.call("POST", "/api/test/echo", ok)[0])
        self.error(self.client.call("POST", "/api/test/echo", b"{}" + b" " * (128 * 1024), length=128 * 1024 + 2), 413, "too_large")

    def test_a_chunked_or_unclear_length_and_a_wrong_media_type(self):
        self.error(self.client.call("POST", "/api/test/echo", b"{}", headers={"HTTP_TRANSFER_ENCODING": "chunked"}), 411, "length_required")
        for length in ("abc", "-1", "１２"):
            environ_length = self.client.call("POST", "/api/test/echo", b"{}", headers={"CONTENT_LENGTH": length})
            self.error(environ_length, 411, "length_required")
        self.error(self.client.call("POST", "/api/test/echo", b"{}", content_type="text/plain"), 415, "unsupported_media_type")
        self.error(self.client.call("POST", "/api/test/echo", b"{}", content_type=""), 415, "unsupported_media_type")

    def test_an_unexpected_error_is_always_the_same_answer_without_its_text(self):
        status, payload, headers = self.client.call("POST", "/api/test/boom", b'{"a": 1}')
        self.error((status, payload, headers), 500, "internal")
        self.assertNotIn("SECRET", json.dumps(payload))

    def test_a_request_id_from_the_caller_is_not_used(self):
        _, payload, headers = self.client.call("GET", "/api/health", headers={"HTTP_X_REQUEST_ID": "caller-chosen-id"})
        self.assertNotIn("caller-chosen-id", json.dumps(payload) + str(headers))
        ids = {self.client.call("GET", "/api/health")[1]["request_id"] for _ in range(20)}
        self.assertEqual(20, len(ids))


class LogTest(Base):
    def setUp(self):
        super().setUp()
        conn = db.connect(self.env["HUB_DB_PATH"])
        db.migrate(conn)
        conn.close()
        self.stream = io.StringIO()
        self.handler = log.setup(self.stream)
        self.addCleanup(log.logger.removeHandler, self.handler)
        self.client = Client(app.make_app(config.load(self.env), {("POST", "/api/test/echo"): Route(echo, False), ("POST", "/api/test/boom"): Route(boom, False),
                                                                    ("GET", "/api/users/{name}"): Route(lambda ctx: (200, {}), False)}))

    def test_a_set_of_requests_leaves_no_body_token_address_or_name_in_the_log(self):
        secrets_ = ["SECRET-BODY", "SECRETTOKEN", "203.0.113.9", "2001:db8::77", "demo-login", "SECRET-QUERY", "SECRET-COOKIE"]
        headers = {"HTTP_AUTHORIZATION": "Bearer SECRETTOKEN", "HTTP_COOKIE": "session=SECRET-COOKIE"}
        self.client.call("GET", "/api/health", headers=headers)
        self.client.call("GET", "/api/users/demo-login", headers=headers, query="q=SECRET-QUERY")
        self.client.call("GET", "/api/not/demo-login/here", headers=headers, query="q=SECRET-QUERY")
        self.client.call("POST", "/api/test/echo", b'{"login": "demo-login", "t": "SECRET-BODY"}', headers=headers)
        self.client.call("POST", "/api/test/echo", b'{"t": "SECRET-BODY"', headers=headers)
        self.client.call("POST", "/api/test/boom", b'{"t": "SECRET-BODY"}', headers=headers)
        self.client.call("POST", "/api/test/echo", b'{"t": "SECRET-BODY"}', addr="2001:db8::77")
        text = self.stream.getvalue()
        self.assertEqual(8, len(text.splitlines()), text)          # seven requests and the one failure line
        self.assertIn("unlogged text (RuntimeError)", text)
        for word in secrets_:
            self.assertNotIn(word, text)
        self.assertIn("/api/users/{name} 200", text)
        self.assertIn("unmatched 404", text)
        self.assertRegex(text.splitlines()[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ /api/health 200 [0-9a-f]{16} user=-$")

    def test_text_written_to_the_logger_by_hand_is_replaced_and_an_exception_keeps_only_its_class(self):
        log.logger.info("login demo-login with SECRETTOKEN from 203.0.113.9")
        try:
            raise ValueError("SECRET-BODY")
        except ValueError:
            log.logger.exception("failed for demo-login")
        text = self.stream.getvalue()
        for word in ("demo-login", "SECRETTOKEN", "203.0.113.9", "SECRET-BODY", "Traceback"):
            self.assertNotIn(word, text)
        self.assertIn("unlogged text (ValueError)", text)

    def test_two_handlers_on_the_logger_both_see_only_the_class_of_an_exception(self):
        second = io.StringIO()
        other = log.setup(second)
        self.addCleanup(log.logger.removeHandler, other)
        try:
            raise ValueError("SECRET-BODY demo-login")
        except ValueError:
            log.logger.exception("failed")
        for text in (self.stream.getvalue(), second.getvalue()):
            self.assertIn("unlogged text (ValueError)", text)
            self.assertNotIn("SECRET", text)

    def test_the_address_hash_is_keyed_and_changes_every_day(self):
        a = log.address_hash(KEY, "203.0.113.9", "2030-01-01")
        self.assertEqual(a, log.address_hash(KEY, "203.0.113.9", "2030-01-01"))
        self.assertNotEqual(a, log.address_hash(KEY, "203.0.113.9", "2030-01-02"))
        self.assertNotEqual(a, log.address_hash("j" * 32, "203.0.113.9", "2030-01-01"))
        self.assertNotEqual(a, log.address_hash(KEY, "203.0.113.10", "2030-01-01"))
        self.assertNotIn("203", a)


class LocalDemoTest(Base):
    def test_it_serves_on_this_machine_over_real_http_and_prints_no_access_line(self):
        conn = db.connect(self.env["HUB_DB_PATH"])
        db.migrate(conn)
        conn.close()
        stream = io.StringIO()
        handler = log.setup(stream)
        self.addCleanup(log.logger.removeHandler, handler)
        server = make_server("127.0.0.1", 0, app.make_app(config.load(self.env)), handler_class=service_main.Quiet)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = "http://127.0.0.1:%d" % server.server_port
        with urllib.request.urlopen(base + "/api/health", timeout=10) as r:
            self.assertEqual({"status": "ok"}, json.loads(r.read())["data"])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(base + "/api/nope", timeout=10)
        self.assertEqual(404, caught.exception.code)
        caught.exception.close()
        self.assertEqual(["127.0.0.1"], [server.server_address[0]])
        self.assertNotIn("127.0.0.1", stream.getvalue())


class PinTest(unittest.TestCase):
    H = "--hash=sha256:" + "a1" * 32

    def problems(self, text):
        precheck = spec("precheck_under_test", "scripts/precheck.py")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "requirements.txt")
            with open(path, "w") as f:
                f.write(text)
            return precheck.pin_problems(path)

    def test_hashed_exact_pins_pass_with_comments_and_continuation_lines(self):
        self.assertEqual([], self.problems("# nothing\n\nexample-pkg==1.2.3 %s\nother[extra]==2.0 %s \\\n  %s  # why\n" % (self.H, self.H, self.H)))
        self.assertEqual([], self.problems(""))

    def test_a_line_without_a_hash_or_an_exact_version_fails_with_its_number_and_not_its_text(self):
        for line in ("example-pkg==1.2.3", "example-pkg>=1.2 " + self.H, "example-pkg~=1.2 " + self.H, "example-pkg " + self.H,
                     "example-pkg==1.2.3 --hash=sha256:abc", "example-pkg==1.2.3 --hash=md5:" + "a" * 32,
                     "-r other.txt", "git+https://example.org/x.git#egg=x", "https://example.org/x.whl", "-e .",
                     "example-pkg==1.2.3 " + self.H + " --index-url https://example.org/simple", "example-pkg==*  " + self.H):
            found = self.problems("# fine\n" + line + "\n")
            self.assertEqual(1, len(found), line)
            self.assertIn("第 2 行", found[0])
            self.assertNotIn("example-pkg", found[0])

    def test_the_services_own_file_passes(self):
        precheck = spec("precheck_real", "scripts/precheck.py")
        self.assertEqual([], precheck.pin_problems())
        self.assertTrue(os.path.exists(os.path.join(ROOT, "hub_service", "requirements.txt")))

    def test_the_command_never_imports_the_service_and_the_package_does_not_ship_it(self):
        with open(os.path.join(ROOT, "pyproject.toml")) as f:
            self.assertNotIn("hub_service", f.read())
        for folder, _, files in os.walk(os.path.join(ROOT, "caimander")):
            for name in files:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        self.assertNotIn("hub_service", f.read(), name)


class FileModeTest(Base):
    def test_the_database_and_its_wal_and_shm_files_are_0600(self):
        old = os.umask(0o022)                   # a loose umask must not matter
        self.addCleanup(os.umask, old)
        conn = db.connect(self.env["HUB_DB_PATH"])
        db.migrate(conn)
        conn.execute("INSERT INTO audit (at, actor, action) VALUES ('t', 'a', 'b')")      # the wal and shm files exist while it is open
        for suffix in ("", "-wal", "-shm"):
            path = self.env["HUB_DB_PATH"] + suffix
            self.assertTrue(os.path.exists(path), suffix)
            self.assertEqual(0o600, stat.S_IMODE(os.stat(path).st_mode), suffix)
        conn.close()

    def test_an_existing_file_keeps_its_mode(self):
        path = self.env["HUB_DB_PATH"]
        with open(path, "w"):
            pass
        os.chmod(path, 0o660)
        db.connect(path).close()
        self.assertEqual(0o660, stat.S_IMODE(os.stat(path).st_mode))


class MigrationRaceTest(Base):
    def test_two_connections_starting_together_apply_each_migration_once(self):
        results, errors = [], []

        def run():
            try:
                conn = db.connect(self.env["HUB_DB_PATH"])
                results.append(db.migrate(conn))
                conn.close()
            except Exception as error:      # reported below
                errors.append(repr(error))
        threads = [threading.Thread(target=run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual([], errors)
        self.assertEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13], sorted(v for applied in results for v in applied))      # each exactly once, by whoever got there
        conn = db.connect(self.env["HUB_DB_PATH"])
        self.assertEqual(13, conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0])


class BodyRulesTest(Base):
    def setUp(self):
        super().setUp()
        db.migrate(db.connect(self.env["HUB_DB_PATH"]))
        self.client = Client(app.make_app(config.load(self.env), {("POST", "/api/test/echo"): Route(echo, False)}))

    def test_nan_infinity_and_a_body_that_is_not_an_object_are_bad_json(self):
        for body in (b'{"a": NaN}', b'{"a": Infinity}', b'{"a": -Infinity}', b"[]", b'"text"', b"5", b"null", b"true"):
            self.assertEqual(400, self.client.call("POST", "/api/test/echo", body)[0], body)
        self.assertEqual(200, self.client.call("POST", "/api/test/echo", b'{"a": 1.5e3}')[0])

    def test_a_long_content_length_is_too_large_before_it_is_turned_into_a_number(self):
        for length in ("12345678", "9" * 5000):
            self.assertEqual(413, self.client.call("POST", "/api/test/echo", b"{}", length=length)[0])
        self.assertEqual(411, self.client.call("POST", "/api/test/echo", b"{}", length="1e3")[0])

    def test_a_path_with_a_trailing_newline_or_extra_text_is_not_a_route(self):
        for path in ("/api/health\n", "/api/health/", "/api/health ", "/api/health\x00", "//api/health"):
            self.assertEqual(404, self.client.call("GET", path.encode().decode("unicode_escape"))[0], repr(path))


class ClientAddressTest(unittest.TestCase):
    def test_without_a_setting_it_is_the_connection_address_and_a_header_is_ignored(self):
        env = {"REMOTE_ADDR": "203.0.113.9", "HTTP_X_FORWARDED_FOR": "198.51.100.1"}
        self.assertEqual("203.0.113.9", app.client_address(env))

    def test_with_a_setting_only_the_last_entry_of_that_header_counts(self):
        env = {"REMOTE_ADDR": "10.0.0.1", "HTTP_X_FORWARDED_FOR": "198.51.100.1, 192.0.2.77,203.0.113.9"}
        self.assertEqual("203.0.113.9", app.client_address(env, "X-Forwarded-For"))
        self.assertEqual("unknown", app.client_address({"REMOTE_ADDR": "10.0.0.1"}, "X-Forwarded-For"))        # the header is missing
        self.assertEqual("unknown", app.client_address(dict(env, HTTP_X_FORWARDED_FOR="not an address"), "X-Forwarded-For"))

    def test_an_ipv4_mapped_ipv6_address_is_the_ipv4_address_and_two_of_them_are_two_buckets(self):
        one = app.client_address({"REMOTE_ADDR": "::ffff:203.0.113.9"})
        two = app.client_address({"REMOTE_ADDR": "::ffff:203.0.113.10"})
        self.assertEqual("203.0.113.9", one)
        self.assertNotEqual(one, two)
        self.assertEqual(app.client_address({"REMOTE_ADDR": "203.0.113.9"}), one)

    def test_an_ipv6_address_becomes_its_64_network(self):
        one = app.client_address({"REMOTE_ADDR": "2001:db8:1:2:aaaa:bbbb:cccc:dddd"})
        two = app.client_address({"REMOTE_ADDR": "2001:db8:1:2:1111:2222:3333:4444"})
        other = app.client_address({"REMOTE_ADDR": "2001:db8:1:3::1"})
        self.assertEqual(one, two)
        self.assertNotEqual(one, other)
        self.assertEqual("2001:db8:1:2::/64", one)


class ServerTest(Base):
    def serve(self, handler):
        db.migrate(db.connect(self.env["HUB_DB_PATH"]))
        server = make_server("127.0.0.1", 0, app.make_app(config.load(self.env)), server_class=service_main.Server, handler_class=handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def test_a_connection_that_says_nothing_does_not_hold_health_longer_than_the_timeout(self):
        class Short(service_main.Quiet):
            timeout = 0.5
        server = self.serve(Short)
        silent = socket.create_connection(("127.0.0.1", server.server_port))
        self.addCleanup(silent.close)
        started = time.time()
        with urllib.request.urlopen("http://127.0.0.1:%d/api/health" % server.server_port, timeout=10) as answer:
            self.assertEqual(200, answer.status)
        self.assertLess(time.time() - started, 0.5 + 2)
        self.assertEqual(10, service_main.Quiet.timeout)

    def test_a_client_that_leaves_halfway_prints_no_address_and_a_failure_logs_only_its_class(self):
        server = self.serve(service_main.Quiet)
        stream = io.StringIO()
        handler = log.setup(stream)
        self.addCleanup(log.logger.removeHandler, handler)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            half = socket.create_connection(("127.0.0.1", server.server_port))
            half.sendall(b"POST /api/health HTTP/1.1\r\nContent-Length: 50\r\n\r\n{\"a\"")
            half.close()
            try:
                raise ConnectionResetError("203.0.113.9 SECRET-BODY")
            except ConnectionResetError:
                server.handle_error(None, ("203.0.113.9", 4444))
            with urllib.request.urlopen("http://127.0.0.1:%d/api/health" % server.server_port, timeout=10) as answer:
                self.assertEqual(200, answer.status)
        for text in (err.getvalue(), stream.getvalue()):
            self.assertNotIn("203.0.113.9", text)
            self.assertNotIn("SECRET", text)
            self.assertNotIn("Traceback", text)
            self.assertNotIn("127.0.0.1", text)
        self.assertIn("unlogged text (ConnectionResetError)", stream.getvalue())

    def test_the_server_does_no_name_lookup_when_it_starts(self):
        called = []
        original = socket.getfqdn
        socket.getfqdn = lambda *a: called.append(a) or "x"
        self.addCleanup(setattr, socket, "getfqdn", original)
        self.serve(service_main.Quiet)
        self.assertEqual([], called)
