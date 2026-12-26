"""Maintainer sync and roles (SPEC 16.11): the file decides, the worker copies it, the web process only reads the copy."""
import json
import os
import re
import socket
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from hub_service import app, auth, clock, config, db, roles, worker
from hub_service.app import Route
from tests.test_hub_auth import BASE, DAY, Base, person

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MINUTE = 60


def entry(number, login="demo"):
    return {"id": number, "login": login}


def listing(admins=(), maintainers=()):
    return json.dumps({"admins": [entry(n) for n in admins], "maintainers": [entry(n) for n in maintainers]}).encode()


class FakeFiles:
    """The public repository's raw file, as a local server whose answer a test can change or switch off."""

    def __init__(self):
        self.body, self.status, self.redirect, self.hits = listing(), 200, None, 0
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fake.hits += 1
                if fake.redirect:
                    self.send_response(302)
                    self.send_header("Location", fake.redirect)
                    self.end_headers()
                    return
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(fake.body)))
                self.end_headers()
                self.wfile.write(fake.body)

        class Quiet(ThreadingHTTPServer):
            def handle_error(self, request, client_address):      # a client that stops reading a big answer is not news
                pass

        self.server = Quiet(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/MAINTAINERS.json" % self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


class RolesBase(Base):
    def setUp(self):
        super().setUp()
        self.files = FakeFiles()
        self.addCleanup(self.files.stop)
        self.worker_config = config.load_worker({"HUB_DB_PATH": self.config.db_path, "HUB_MAINTAINERS_URL": self.files.url})
        self.app = app.make_app(self.config, {("GET", "/api/test/queue"): Route(lambda ctx: (200, {"id": ctx.require_role("maintainer")}), True),
                                              ("GET", "/api/test/admin"): Route(lambda ctx: (200, {"id": ctx.require_role("admin")}), True)},
                                clock=lambda: self.now[0])

    def sync(self):
        conn = db.connect(self.config.db_path)
        try:
            return worker.sync_once(conn, self.worker_config, int(self.now[0]))
        finally:
            conn.close()

    def role(self, token):
        return self.me(token).json["data"]["role"]

    def queue(self, token, path="/api/test/queue"):
        return self.call("GET", path, cookies=self.session(token))

    def code(self, reply):
        return reply.json["error"]["code"]


class SyncTest(RolesBase):
    def test_a_user_added_to_the_file_is_a_maintainer_after_a_sync_and_not_before(self):
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.files.body = listing(maintainers=[1001])
        self.assertEqual("user", self.role(token))
        self.assertEqual(("roles_stale", 503), (self.code(self.queue(token)), self.queue(token).status))      # nothing synced yet
        self.assertTrue(self.sync())
        self.assertEqual("maintainer", self.role(token))
        self.assertEqual(200, self.queue(token).status)
        self.assertEqual(("forbidden", 403), (self.code(self.queue(token, "/api/test/admin")), self.queue(token, "/api/test/admin").status))
        self.assertEqual(["maintainer"], [u["role"] for u in self.rows("users")])

    def test_an_admin_may_do_what_a_maintainer_does_and_a_person_not_listed_may_not(self):
        admin, _ = self.sign_in(person(1001, "demo-admin"))
        plain, _ = self.sign_in(person(1002, "demo-plain"))
        self.files.body = listing(admins=[1001])
        self.sync()
        self.assertEqual(200, self.queue(admin).status)
        self.assertEqual(200, self.queue(admin, "/api/test/admin").status)
        self.assertEqual("forbidden", self.code(self.queue(plain)))

    def test_someone_who_signs_in_after_the_sync_has_the_role_at_once(self):
        self.files.body = listing(maintainers=[1001])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.assertEqual("maintainer", self.role(token))

    def test_removed_from_the_file_they_lose_the_role_and_all_sessions_at_the_next_sync(self):
        self.files.body = listing(maintainers=[1001, 1002])
        self.sync()
        first, _ = self.sign_in(person(1001, "demo-user"))
        second, _ = self.sign_in(person(1001, "demo-user"))
        other, _ = self.sign_in(person(1002, "demo-other"))
        self.assertEqual(200, self.queue(first).status)
        self.files.body = listing(maintainers=[1002])
        self.now[0] += 5 * MINUTE
        self.sync()
        for token in (first, second):
            self.assertEqual(401, self.me(token).status)
        self.assertEqual("maintainer", self.role(other))
        self.assertEqual([auth.digest(other)], [r["token_hash"] for r in self.rows("sessions")])
        self.assertEqual([1002], [r["github_id"] for r in self.rows("role_cache")])

    def test_less_power_ends_sessions_and_more_power_keeps_them(self):
        self.files.body = listing(admins=[1001])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.files.body = listing(maintainers=[1001])
        self.sync()
        self.assertEqual(401, self.me(token).status)               # admin to maintainer
        self.files.body = listing(maintainers=[1001])
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.files.body = listing(admins=[1001])
        self.sync()
        self.assertEqual("admin", self.role(token))                # maintainer to admin: still signed in

    def test_a_copy_older_than_15_minutes_refuses_and_exactly_15_does_not(self):
        self.files.body = listing(maintainers=[1001])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.now[0] += 15 * MINUTE
        self.assertEqual(200, self.queue(token).status)
        self.now[0] += 1
        reply = self.queue(token)
        self.assertEqual((503, "roles_stale"), (reply.status, self.code(reply)))
        self.assertEqual("user", self.role(token))                  # the page does not claim a role it cannot back

    def test_a_server_that_is_down_leaves_the_roles_until_the_limit_and_then_they_are_refused(self):
        self.files.body = listing(maintainers=[1001])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.files.status = 500
        for minutes in (5, 10):
            self.now[0] = BASE + minutes * MINUTE
            self.assertFalse(self.sync())
            self.assertEqual(200, self.queue(token).status, minutes)
        self.now[0] = BASE + 15 * MINUTE + 1
        self.assertFalse(self.sync())
        self.assertEqual("roles_stale", self.code(self.queue(token)))
        self.files.status = 200
        self.assertTrue(self.sync())                               # and it recovers by itself
        self.assertEqual(200, self.queue(token).status)

    def test_a_file_that_is_wrong_changes_nothing(self):
        self.files.body = listing(maintainers=[1001])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        bad = [b"{", b"[]", b'{"admins": [], "maintainers": [], "maintainers": []}', listing(maintainers=[1001, 1001]),
               b'{"admins": [], "maintainers": [{"id": "1001"}]}', b'{"admins": [], "maintainers": [{"id": NaN}]}',
               b" " * (70 * 1024), b"\xff\xfe"]
        for body in bad:
            self.files.body = body
            self.now[0] += MINUTE
            self.assertFalse(self.sync(), body[:20])
            self.assertEqual("maintainer", self.effective_now(1001), body[:20])
        self.assertEqual(200, self.me(token).status)

    def effective_now(self, github_id):
        conn = db.connect(self.config.db_path)
        try:
            return roles.effective(conn, github_id, int(self.now[0]))
        finally:
            conn.close()

    def test_a_redirect_is_a_failure_and_is_not_followed(self):
        other = FakeFiles()
        self.addCleanup(other.stop)
        other.body = listing(admins=[1001])
        self.files.redirect = other.url
        self.assertFalse(self.sync())
        self.assertEqual(0, other.hits)
        self.assertEqual([], self.rows("role_cache"))

    def test_the_admin_refresh_hook_makes_the_worker_sync_at_its_next_look(self):
        self.files.body = listing(maintainers=[1001])
        conn = db.connect(self.config.db_path)
        self.assertTrue(worker.run_if_due(conn, self.worker_config, int(self.now[0])))            # never synced: due
        hits = self.files.hits
        self.now[0] += MINUTE
        self.assertIsNone(worker.run_if_due(conn, self.worker_config, int(self.now[0])))            # not due, nothing fetched
        self.assertEqual(hits, self.files.hits)
        roles.request_refresh(conn)
        self.files.body = listing(maintainers=[1001, 1002])
        self.assertTrue(worker.run_if_due(conn, self.worker_config, int(self.now[0])))
        self.assertEqual([1001, 1002], [r["github_id"] for r in self.rows("role_cache")])
        self.assertIsNone(worker.run_if_due(conn, self.worker_config, int(self.now[0]) + 1))        # the request is used up
        self.now[0] += 5 * MINUTE
        self.assertTrue(worker.run_if_due(conn, self.worker_config, int(self.now[0])))             # and the interval brings it again
        conn.close()


class FileDecidesTest(RolesBase):
    def test_a_database_edited_by_hand_to_say_admin_changes_nothing(self):
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.files.body = listing(maintainers=[1002])
        self.sync()
        conn = db.connect(self.config.db_path)
        conn.execute("UPDATE users SET role = 'admin'")
        conn.close()
        self.assertEqual("forbidden", self.code(self.queue(token, "/api/test/admin")))
        self.assertEqual("forbidden", self.code(self.queue(token)))
        self.assertEqual("user", self.role(token))
        self.now[0] += 5 * MINUTE
        self.sync()                                                 # the next sync puts it right and ends their sessions
        self.assertEqual(["user"], [u["role"] for u in self.rows("users")])
        self.assertEqual(401, self.me(token).status)

    def test_a_row_added_to_the_copy_by_hand_is_removed_by_the_next_sync(self):
        self.files.body = listing(maintainers=[1002])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        conn = db.connect(self.config.db_path)
        conn.execute("INSERT INTO role_cache VALUES (1001, 'admin')")
        conn.close()
        self.assertEqual(200, self.queue(token, "/api/test/admin").status)          # a person with the database can do this much
        self.now[0] += 5 * MINUTE
        self.sync()
        self.assertEqual([1002], [r["github_id"] for r in self.rows("role_cache")])
        self.assertEqual(401, self.me(token).status)

    def test_no_route_of_the_service_changes_a_role(self):
        for method, path in (("POST", "/api/me"), ("PUT", "/api/me"), ("POST", "/api/me/role"), ("POST", "/api/roles"), ("PUT", "/api/users/1001")):
            self.assertIn(self.call(method, path).status, (404, 405), path)
        writers = []
        for name in sorted(os.listdir(os.path.join(HERE, "hub_service"))):
            if name.endswith(".py"):
                with open(os.path.join(HERE, "hub_service", name), encoding="utf-8") as f:
                    text = f.read()
                if re.search(r"(UPDATE users SET role|INSERT INTO role_cache|DELETE FROM role_cache)", text):
                    writers.append(name)
        self.assertEqual(["roles.py"], writers)                     # only the sync writes a role

    def test_a_maintainer_action_needs_a_session_younger_than_12_hours(self):
        self.files.body = listing(maintainers=[1001])
        self.sync()
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.now[0] += 12 * 3600 - 1
        self.sync()
        self.assertEqual(200, self.queue(token).status)
        self.now[0] += 1
        self.sync()
        reply = self.queue(token)
        self.assertEqual((401, "reauth_required"), (reply.status, self.code(reply)))
        self.assertEqual(200, self.me(token).status)                # still signed in for everything else
        new, _ = self.sign_in(person(1001, "demo-user"))
        self.assertEqual(200, self.queue(new).status)


class WorkerTest(RolesBase):
    def test_the_workers_settings_name_a_database_and_a_file_and_hold_no_key(self):
        for change, name in (({"HUB_DB_PATH": ""}, "HUB_DB_PATH"), ({"HUB_MAINTAINERS_URL": ""}, "HUB_MAINTAINERS_URL"),
                             ({"HUB_MAINTAINERS_URL": "ftp://example.org/x"}, "HUB_MAINTAINERS_URL"),
                             ({"HUB_MAINTAINERS_URL": "https://example.org/x?a=b"}, "HUB_MAINTAINERS_URL"),
                             ({"HUB_SYNC_SECONDS": "5"}, "HUB_SYNC_SECONDS"), ({"HUB_SYNC_SECONDS": "x"}, "HUB_SYNC_SECONDS")):
            with self.assertRaises(config.ConfigError) as caught:
                config.load_worker(dict({"HUB_DB_PATH": "x.db", "HUB_MAINTAINERS_URL": "https://example.org/MAINTAINERS.json"}, **change))
            self.assertEqual(name, caught.exception.name)
        cfg = config.load_worker({"HUB_DB_PATH": "x.db", "HUB_MAINTAINERS_URL": "https://example.org/MAINTAINERS.json", "HUB_ADDRESS_KEY": "k" * 32,
                                  "HUB_OAUTH_CLIENT_SECRET": "s" * 20})
        self.assertEqual({"db_path", "maintainers_url", "interval", "app", "workflows_dir", "purge"}, set(vars(cfg)))
        self.assertIsNone(cfg.app)                        # without the App settings the worker holds no key setting at all
        self.assertEqual(300, cfg.interval)

    def test_no_file_of_the_service_mentions_a_github_private_key_and_the_worker_does_not_load_the_web_parts(self):
        for name in sorted(os.listdir(os.path.join(HERE, "hub_service"))):
            if name.endswith(".py") and name not in ("publish.py", "config.py"):          # only the pull-request job and its settings know a key
                with open(os.path.join(HERE, "hub_service", name), encoding="utf-8") as f:
                    self.assertNotRegex(f.read().lower(), r"private[ _]?key|\bpem\b|\brsa\b", name)
        with open(os.path.join(HERE, "hub_service", "worker.py"), encoding="utf-8") as f:
            imports = " ".join(re.findall(r"^from \. import (.*)$", f.read(), re.M))
        for web_part in ("github", "auth", "routes", "app"):
            self.assertNotIn(web_part, imports.replace(",", " ").split())

    def test_the_loop_runs_syncs_and_survives_a_failure_and_a_bad_setting_exits_with_two(self):
        self.files.body = listing(maintainers=[1001])
        env = {"HUB_DB_PATH": self.config.db_path, "HUB_MAINTAINERS_URL": self.files.url, "CAIMANDER_LANG": "en"}
        naps, times = [], iter(range(BASE, BASE + 1000, 400))
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(0, worker.main(env, clock=lambda: next(times), sleep=naps.append, rounds=3))
        self.assertEqual([5, 5, 5], naps)
        self.assertEqual(3, out.getvalue().count("worker:maintainers 200"))           # a synced round is a log line, with no content
        self.assertEqual([1001], [r["github_id"] for r in self.rows("role_cache")])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(2, worker.main({"HUB_DB_PATH": ""}, rounds=1))
        self.assertIn("HUB_DB_PATH", err.getvalue())


class WorkerHardeningTest(RolesBase):
    BAD = ("http://example.org/MAINTAINERS.json", "https://user@example.org/MAINTAINERS.json", "https://user:pw@example.org/x",
           "http://10.0.0.5/x", "ftp://example.org/x", "https://example.org/x?a=b", "https://example.org/x#y", " https://example.org/x")

    def test_the_maintainers_address_is_https_or_this_machine_with_no_user_name_like_every_other_address(self):
        env = {"HUB_DB_PATH": "x.db", "HUB_ADDRESS_KEY": "k" * 32}
        for value in self.BAD:
            with self.assertRaises(config.ConfigError, msg=value) as caught:
                config.load_worker(dict(env, HUB_MAINTAINERS_URL=value))
            self.assertEqual("HUB_MAINTAINERS_URL", caught.exception.name)
            with self.assertRaises(config.ConfigError, msg=value):          # the same check the GitHub address goes through
                config.load(dict(env, HUB_GITHUB_URL=value))
        for value in ("https://raw.example.org/o/r/main/MAINTAINERS.json", "http://127.0.0.1:9/MAINTAINERS.json", "http://localhost/MAINTAINERS.json"):
            self.assertTrue(config.load_worker(dict(env, HUB_MAINTAINERS_URL=value)).maintainers_url)

    def test_the_interval_stays_under_the_time_a_copy_is_believed(self):
        env = {"HUB_DB_PATH": "x.db", "HUB_MAINTAINERS_URL": "https://example.org/MAINTAINERS.json"}
        for value in ("3600", "601", "29", "0", "-30", "6e2"):
            with self.assertRaises(config.ConfigError, msg=value):
                config.load_worker(dict(env, HUB_SYNC_SECONDS=value))
        self.assertEqual((30, 600), tuple(config.load_worker(dict(env, HUB_SYNC_SECONDS=v)).interval for v in ("30", "600")))
        self.assertLessEqual(config.MAX_INTERVAL * 1.5, roles.MAX_AGE)       # one missed sync still leaves the copy believed

    def test_after_a_failure_it_waits_30_seconds_then_doubles_up_to_5_minutes_and_a_success_starts_over(self):
        calls, mode = [], ["fail"]

        def get(url):
            calls.append(1)
            if mode[0] == "fail":
                raise worker.SyncError()
            return json.loads(listing(maintainers=[1001]))
        conn = db.connect(self.config.db_path)
        retry, now = worker.Retry(), BASE
        waits = []
        for _ in range(7):
            self.assertFalse(worker.run_if_due(conn, self.worker_config, now, get, retry))
            waits.append(retry.delay)
            before = len(calls)
            self.assertIsNone(worker.run_if_due(conn, self.worker_config, now + retry.delay - 1, get, retry))      # not yet
            self.assertEqual(before, len(calls))
            now += retry.delay
        self.assertEqual([30, 60, 120, 240, 300, 300, 300], waits)
        mode[0] = "ok"
        self.assertTrue(worker.run_if_due(conn, self.worker_config, now, get, retry))
        self.assertEqual((0, 0), (retry.delay, retry.not_before))
        mode[0] = "fail"
        later = now + self.worker_config.interval
        self.assertFalse(worker.run_if_due(conn, self.worker_config, later, get, retry))
        self.assertEqual(30, retry.delay)                           # back to the first wait
        roles.request_refresh(conn)                                 # an admin's refresh does not wait for the back-off
        before = len(calls)
        self.assertFalse(worker.run_if_due(conn, self.worker_config, later + 1, get, retry))
        self.assertEqual(before + 1, len(calls))
        conn.close()

    def test_a_last_sync_in_the_future_is_due_and_believed_by_nobody(self):
        self.files.body = listing(maintainers=[1001])
        self.sync()
        conn = db.connect(self.config.db_path)
        conn.execute("UPDATE maintainer_sync SET synced_at = ?", (clock.iso(self.now[0] + 10 * DAY),))
        self.assertTrue(roles.due(conn, int(self.now[0]), 300))
        self.assertFalse(roles.fresh(conn, int(self.now[0])))
        self.assertEqual("user", roles.effective(conn, 1001, int(self.now[0])))
        self.assertTrue(worker.run_if_due(conn, self.worker_config, int(self.now[0])))               # and the next look puts it right
        self.assertTrue(roles.fresh(conn, int(self.now[0])))
        conn.close()

    def test_a_server_that_sends_a_byte_at_a_time_cannot_hold_the_worker_past_the_deadline(self):
        import time
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        stop = threading.Event()

        def drip():
            conn, _ = listener.accept()
            try:
                conn.sendall(b"HTTP/1.0 200 OK\r\nContent-Length: 100000\r\n\r\n")
                while not stop.is_set():
                    conn.sendall(b" ")
                    time.sleep(0.2)
            except OSError:
                pass
            finally:
                conn.close()
        thread = threading.Thread(target=drip)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(listener.close)
        self.addCleanup(stop.set)
        started = time.time()
        with self.assertRaises(worker.SyncError):
            worker.fetch("http://127.0.0.1:%d/MAINTAINERS.json" % listener.getsockname()[1], timeout=2, deadline=1)
        self.assertLess(time.time() - started, 2.5)                 # the 2 second wait per read never got its turn
        self.assertEqual(15, worker.DEADLINE)


    def test_fetches_that_hang_past_the_deadline_never_pile_up_past_three(self):
        release, started = threading.Event(), []
        self.threads_before = threading.active_count()

        def hang(url, timeout):
            started.append(1)
            release.wait(10)
            return b"{}"
        real = worker._get
        worker._get = hang
        self.addCleanup(setattr, worker, "_get", real)
        self.addCleanup(release.set)
        for _ in range(worker.MAX_STUCK):
            with self.assertRaises(worker.SyncError):
                worker.fetch("https://example.org/MAINTAINERS.json", deadline=0.05)
        self.assertEqual(worker.MAX_STUCK, len(started))
        for _ in range(5):                                       # retries while all three still hang: no new thread at all
            with self.assertRaises(worker.SyncError):
                worker.fetch("https://example.org/MAINTAINERS.json", deadline=0.05)
        self.assertEqual(worker.MAX_STUCK, len(started))
        self.assertEqual(worker.MAX_STUCK, threading.active_count() - self.threads_before)
        release.set()                                            # the old ones end, and a fetch is allowed again
        for t in list(worker._stuck):
            t.join(5)
        with self.assertRaises(worker.SyncError):                # (the fake answers `{}`, which is not a good file: still a SyncError, but it ran)
            worker.fetch("https://example.org/MAINTAINERS.json", deadline=2)
        self.assertEqual(worker.MAX_STUCK + 1, len(started))
        self.assertEqual(0, worker._still_stuck())


class NoOutgoingTest(RolesBase):
    """The web process connects to GitHub for sign-in and to nobody else; the maintainers file is the worker's alone."""

    def guarded(self, allowed):
        seen, real_connect, real_lookup = [], socket.socket.connect, socket.getaddrinfo

        def connect(sock, address, *a):
            seen.append(address)
            if address not in allowed:
                raise OSError("blocked in test")
            return real_connect(sock, address, *a)

        def lookup(host, *a, **k):
            if host not in ("127.0.0.1", "localhost"):
                seen.append((host, "lookup"))
                raise OSError("blocked in test")
            return real_lookup(host, *a, **k)
        socket.socket.connect, socket.getaddrinfo = connect, lookup
        self.addCleanup(setattr, socket.socket, "connect", real_connect)
        self.addCleanup(setattr, socket, "getaddrinfo", real_lookup)
        return seen

    def test_every_route_and_the_start_up_work_with_the_network_closed_except_the_sign_in_calls(self):
        github = ("127.0.0.1", int(self.github.url.rsplit(":", 1)[1]))
        seen = self.guarded({github})
        conn = db.connect(self.config.db_path)                      # start-up: the migrations and the app
        db.migrate(conn)
        conn.close()
        local = app.make_app(self.config, clock=lambda: self.now[0])
        self.app = local
        self.call("GET", "/api/health")
        self.call("GET", "/nothing")
        token, _ = self.sign_in(person(1001, "demo-user"))
        csrf = self.me(token).json["data"]["csrf_token"]
        self.assertEqual(200, self.call("POST", "/api/logout", cookies=self.session(token), origin="http://127.0.0.1:8765", csrf=csrf).status)
        token, _ = self.sign_in(person(1001, "demo-user"))
        csrf = self.me(token).json["data"]["csrf_token"]
        self.assertEqual(200, self.call("POST", "/api/logout-all", cookies=self.session(token), origin="http://127.0.0.1:8765", csrf=csrf).status)
        self.assertTrue(seen)
        self.assertEqual({github}, set(seen))                       # sign-in reached GitHub, and nothing reached anyone else

    def test_the_guard_is_real_and_only_the_workers_fetch_opens_the_maintainers_address(self):
        files = ("127.0.0.1", self.files.server.server_port)
        seen = self.guarded(set())
        with self.assertRaises(worker.SyncError):
            worker.fetch(self.files.url)
        self.assertIn(files, seen)

    def test_only_the_sign_in_client_and_the_worker_import_anything_that_can_call_out(self):
        pattern = re.compile(r"^\s*(import urllib\.request|from urllib\.request\b|from urllib import [^\n]*\brequest\b"
                             r"|(import|from) (http\.client|socket|smtplib|ftplib|requests|ssl|asyncio)\b)", re.M)
        found = {}
        for name in sorted(os.listdir(os.path.join(HERE, "hub_service"))):
            if name.endswith(".py"):
                with open(os.path.join(HERE, "hub_service", name), encoding="utf-8") as f:
                    hits = [m.group(0).strip() for m in pattern.finditer(f.read())]
                if hits:
                    found[name] = hits
        # site_update.py is the site's own program, under its own user: it asks GitHub about the CI run; no service imports it either
        self.assertEqual({"github.py", "worker.py", "record.py", "appender.py", "admin.py", "publish.py", "ops.py", "site_update.py"}, set(found), found)
        for name in os.listdir(os.path.join(HERE, "hub_service")):         # ops.py is the operator's own tool (checks the deployed host): no service imports it
            if name.endswith(".py") and name != "ops.py":
                with open(os.path.join(HERE, "hub_service", name), encoding="utf-8") as f:
                    self.assertNotRegex(f.read(), r"(?m)^\s*(from hub_service import [^\n]*\bops\b|from \.?ops\b|import hub_service\.ops)", name)
        with open(os.path.join(HERE, "hub_service", "record.py"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("AF_UNIX", text)              # the web process's record sender only ever talks to a socket on this machine
        self.assertNotIn("AF_INET", text)


if __name__ == "__main__":
    unittest.main()
