"""The admin program of the hub service (SPEC 16.14): a Unix socket, host and origin, identity, operators, every action audited, the
approval lookup. Fake data only."""
import io
import json
import os
import socket
import stat
import tempfile
import threading
import unittest

from hub_service import admin, app, appender, blocks, config, db, limits, log, record, roles
from tests.test_hub_auth import BASE, Base, Reply, person
from tests.test_hub_limits import HEX, Running

HEADER = "X-Tailnet-User"
HOST = "admin.demo.test"


class AdminBase(Base):
    def setUp(self):
        super().setUp()
        self.appender = Running(self)
        self.admin_env = {"HUB_DB_PATH": self.env["HUB_DB_PATH"], "HUB_ID_HASH_KEY": "i" * 32, "HUB_APPENDER_SOCKET": self.appender.socket,
                          "HUB_ADMIN_SOCKET": "/tmp/demo-admin.sock", "HUB_ADMIN_HOST": HOST, "HUB_ADMIN_HEADER": HEADER,
                          "HUB_ADMIN_OPERATORS": "demo-op:7,demo-two:8"}
        self.config = config.load_admin(self.admin_env)
        self.admin = admin.make_admin_app(self.config, lambda: self.now[0])
        self.public = app.make_app(config.load(dict(self.env, HUB_APPENDER_SOCKET=self.appender.socket)), clock=lambda: self.now[0])

    def ask(self, method, path, who="demo-op", body=None, query="", content_type="application/json", application=None, host=HOST, origin=None):
        raw = b"" if body is None else json.dumps(body).encode()
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "wsgi.input": io.BytesIO(raw),
                   "CONTENT_LENGTH": str(len(raw)), "REMOTE_ADDR": "local"}
        if host is not None:
            environ["HTTP_HOST"] = host
        if origin is not None:
            environ["HTTP_ORIGIN"] = origin
        if content_type:
            environ["CONTENT_TYPE"] = content_type
        if who is not None:
            environ["HTTP_X_TAILNET_USER"] = who
        seen = {}
        out = (application or self.admin)(environ, lambda status, headers: seen.update(status=int(status.split()[0]), headers=headers))
        return Reply(seen["status"], seen["headers"], b"".join(out))

    def code(self, reply):
        return reply.json["error"]["code"]

    def audit_rows(self):
        return [(r["actor"], r["action"], r["target"]) for r in self.rows("audit")]


class IdentityTest(AdminBase):
    def test_no_identity_an_unlisted_one_or_a_near_miss_is_refused_on_every_route(self):
        for who in (None, "", "stranger", "DEMO-OP", "demo-op ", "demo-op,demo-two", "7"):
            for method, path in admin.ROUTES:
                reply = self.ask(method, path, who=who, body={} if method == "POST" else None)
                self.assertEqual((401, "unauthorized"), (reply.status, self.code(reply)), (who, path))
        self.assertEqual([], self.audit_rows())
        self.assertFalse(limits.paused(db.connect(self.config.db_path)))

    def test_the_admin_program_has_no_public_route_and_the_public_one_has_no_admin_route(self):
        for path in ("/api/health", "/api/me", "/auth/github", "/auth/github/callback"):
            self.assertEqual(404, self.ask("GET", path).status, path)
        for method, path in admin.ROUTES:
            reply = self.ask(method, path, application=self.public, body={} if method == "POST" else None, host="127.0.0.1:8765")
            self.assertEqual(404, reply.status, path)

    def test_a_post_must_be_json_and_a_form_is_refused_before_anything_happens(self):
        reply = self.ask("POST", "/admin/pause", body={}, content_type="application/x-www-form-urlencoded")
        self.assertEqual((415, "unsupported_media_type"), (reply.status, self.code(reply)))
        self.assertEqual(415, self.ask("POST", "/admin/pause", body=None, content_type=None).status)
        self.assertFalse(limits.paused(db.connect(self.config.db_path)))

    def test_a_host_that_is_not_its_own_name_is_400_before_anything_else_even_with_a_good_identity(self):
        for host in (None, "", "evil.example", "127.0.0.1:8766", HOST + ".evil.example", "x" + HOST):
            reply = self.ask("GET", "/admin/state", host=host)
            self.assertEqual((400, "bad_host"), (reply.status, self.code(reply)), host)
        self.assertEqual(200, self.ask("GET", "/admin/state", host=HOST.upper()).status)                 # a name has no case
        self.assertEqual((400, "bad_host"), (self.ask("GET", "/admin/state", who=None, host="evil.example").status, "bad_host"))

    def test_an_origin_that_is_not_its_own_is_403_on_reads_and_writes_and_no_origin_is_fine(self):
        for origin in ("https://evil.example", "http://" + HOST, "https://" + HOST + ".evil.example", "null", "", "https://" + HOST + "/"):
            for method, path, body in (("GET", "/admin/state", None), ("GET", "/admin/approval", None), ("POST", "/admin/pause", {})):
                reply = self.ask(method, path, body=body, origin=origin, query="hash=" + HEX if "approval" in path else "")
                self.assertEqual((403, "bad_origin"), (reply.status, self.code(reply)), (origin, path))
        self.assertEqual(200, self.ask("GET", "/admin/state", origin="https://" + HOST).status)
        self.assertEqual(200, self.ask("POST", "/admin/pause", body={}, origin="https://" + HOST).status)
        self.assertEqual([("operator:7", "pause", None)], self.audit_rows())               # the refused ones left nothing, not even a lookup row

    def test_the_settings_are_its_own_and_are_checked(self):
        env = self.admin_env
        for change in ({"HUB_ADMIN_OPERATORS": ""}, {"HUB_ADMIN_OPERATORS": "demo-op"}, {"HUB_ADMIN_OPERATORS": "demo-op:0"},
                       {"HUB_ADMIN_OPERATORS": "a:1,a:2"}, {"HUB_ADMIN_OPERATORS": "a:1,b:1"}, {"HUB_ADMIN_OPERATORS": "a b:1"},
                       {"HUB_ADMIN_HEADER": ""}, {"HUB_ADMIN_HEADER": "bad header"}, {"HUB_ADMIN_HOST": ""}, {"HUB_ADMIN_HOST": "Bad Host"},
                       {"HUB_ADMIN_HOST": "https://x"}, {"HUB_ADMIN_SOCKET": "rel.sock"}, {"HUB_ADMIN_SOCKET": ""}, {"HUB_ADMIN_SOCKET": "/tmp/" + "a" * 120},
                       {"HUB_ADMIN_GROUP": "Bad Group"}, {"HUB_ID_HASH_KEY": "short"}, {"HUB_APPENDER_SOCKET": ""}, {"HUB_DB_PATH": ""}):
            with self.assertRaises(config.ConfigError, msg=change):
                config.load_admin(dict(env, **change))
        self.assertEqual({"demo-op": 7, "demo-two": 8}, config.load_admin(env).operators)
        loaded = config.load_admin(dict(env, HUB_ADMIN_GROUP="demo-proxy", HUB_ADMIN_HOST="localhost:9"))
        self.assertEqual("demo-proxy", loaded.admin_group)
        self.assertEqual(["https://localhost:9", "http://localhost:9"], loaded.origins)
        self.assertEqual(["https://" + HOST], self.config.origins)
        # it reads nothing of the public service's: not the sign-in secret, not the address key
        for name in ("oauth_client_secret", "address_key", "oauth_client_id"):
            self.assertIsNone(getattr(self.config, name, None), name)
        self.assertFalse(hasattr(self.config, "port"))


class SocketTest(AdminBase):
    """The real server on a real Unix socket."""

    def start(self, group=None):
        tmp = tempfile.TemporaryDirectory(dir="/tmp", prefix="h")
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "admin.sock")
        cfg = config.load_admin(dict(self.admin_env, HUB_ADMIN_SOCKET=path))
        server = admin.UnixServer(path, admin.Handler)
        server.set_app(admin.make_admin_app(cfg, lambda: self.now[0]))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        return path, server

    def get(self, path, request):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(5)
            s.connect(path)
            s.sendall(request)
            data = b""
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    return data
                data += chunk

    def test_it_listens_on_a_unix_socket_only_with_mode_0660_and_no_tcp_port_at_all(self):
        path, server = self.start()
        self.assertEqual(socket.AF_UNIX, server.socket.family)
        self.assertEqual(0o660, stat.S_IMODE(os.stat(path).st_mode))
        self.assertTrue(stat.S_ISSOCK(os.stat(path).st_mode))
        self.assertFalse(hasattr(self.config, "port"))                                       # there is no port to set
        source = open(admin.__file__, encoding="utf-8").read()
        self.assertNotIn("make_server(", source)
        self.assertNotIn("AF_INET", source)

    def test_a_request_over_the_socket_without_an_identity_is_401_and_with_one_it_is_answered(self):
        path, _ = self.start()
        base = b"GET /admin/state HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n" % HOST.encode()
        self.assertIn(b" 401 ", self.get(path, base + b"\r\n").split(b"\r\n")[0] + b" ")
        good = self.get(path, base + b"X-Tailnet-User: demo-op\r\n\r\n")
        self.assertTrue(good.startswith(b"HTTP/1.0 200") or good.startswith(b"HTTP/1.1 200"), good[:40])
        self.assertIn(b'"paused":false', good)
        bad_host = self.get(path, b"GET /admin/state HTTP/1.1\r\nHost: evil.example\r\nX-Tailnet-User: demo-op\r\n\r\n")
        self.assertIn(b" 400 ", bad_host.split(b"\r\n")[0] + b" ")

    def test_the_underscore_spelling_of_the_header_is_the_same_header_and_so_only_the_proxys_socket_can_say_it(self):
        # WSGI turns both `X-Tailnet-User` and `X_Tailnet_User` into one name: nothing in the program can tell them apart, so the
        # protection is that only the proxy can connect at all (the socket's mode and group), which this test pins down.
        path, _ = self.start()
        spelled = self.get(path, b"GET /admin/state HTTP/1.1\r\nHost: %s\r\nX_Tailnet_User: demo-op\r\n\r\n" % HOST.encode())
        self.assertIn(b" 200 ", spelled.split(b"\r\n")[0] + b" ")
        self.assertEqual(0, stat.S_IMODE(os.stat(path).st_mode) & 0o007)                      # nobody outside the owner and the group connects

    def test_a_left_over_socket_file_is_replaced_and_anything_else_at_that_path_is_not_touched(self):
        path, _ = self.start()
        regular = os.path.join(os.path.dirname(path), "regular")
        open(regular, "w").write("a file")
        with self.assertRaises(OSError):
            admin.UnixServer(regular, admin.Handler)
        self.assertEqual("a file", open(regular).read())


class ActionTest(AdminBase):
    def test_pause_and_resume_work_at_once_and_each_leaves_an_audit_row_with_the_operator(self):
        self.assertEqual({"paused": False}, self.ask("GET", "/admin/state").json["data"])
        self.assertEqual(200, self.ask("POST", "/admin/pause", who="demo-two", body={}).status)
        self.assertEqual({"paused": True}, self.ask("GET", "/admin/state").json["data"])
        self.assertEqual(200, self.ask("POST", "/admin/resume", body={}).status)
        self.assertEqual([("operator:8", "pause", None), ("operator:7", "resume", None)], self.audit_rows())

    def test_block_and_unblock_go_through_the_appender_the_table_and_the_audit_with_the_hash_prefix(self):
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.assertEqual(200, self.me(token).status)
        self.assertEqual(200, self.ask("POST", "/admin/block", body={"github_id": 1001, "reason": "abuse"}).status)
        self.assertEqual(401, self.me(token).status)                                   # his session ended with it
        h = blocks.id_hash("i" * 32, 1001)
        self.assertEqual([("block", h)], [(x["kind"], x["id_hash"]) for x in self.appender.lines()])
        self.assertEqual(200, self.ask("POST", "/admin/unblock", who="demo-two", body={"github_id": 1001}).status)
        self.assertEqual(200, self.me(self.sign_in(person(1001, "demo-user"))[0]).status)
        self.assertEqual([("operator:7", "block", "idhash:" + h[:12]), ("operator:8", "unblock", "idhash:" + h[:12])], self.audit_rows())

    def test_a_block_that_cannot_reach_the_record_is_refused_and_changes_nothing(self):
        self.appender.close()
        reply = self.ask("POST", "/admin/block", body={"github_id": 1001, "reason": "spam"})
        self.assertEqual((503, "record_unavailable"), (reply.status, self.code(reply)))
        self.assertEqual(([], 0), (self.audit_rows(), len(self.rows("blocks"))))
        self.appender.stop = True

    def test_odd_bodies_are_refused(self):
        for path, body in (("/admin/block", {"github_id": 1001}), ("/admin/block", {"github_id": "1001", "reason": "spam"}),
                           ("/admin/block", {"github_id": True, "reason": "spam"}), ("/admin/block", {"github_id": 0, "reason": "spam"}),
                           ("/admin/block", {"github_id": 5, "reason": "rude"}), ("/admin/block", {"github_id": 5, "reason": "spam", "x": 1}),
                           ("/admin/unblock", {}), ("/admin/pause", {"now": 1}), ("/admin/refresh-roles", {"a": 1})):
            reply = self.ask("POST", path, body=body)
            self.assertEqual((400, "bad_json"), (reply.status, self.code(reply)), (path, body))
        self.assertEqual([], self.audit_rows())

    def test_force_refresh_asks_the_worker_and_is_audited(self):
        self.assertFalse(roles.refresh_requested(db.connect(self.config.db_path)))
        self.assertEqual(200, self.ask("POST", "/admin/refresh-roles", body={}).status)
        self.assertTrue(roles.refresh_requested(db.connect(self.config.db_path)))
        self.assertEqual([("operator:7", "refresh_roles", None)], self.audit_rows())

    def test_the_audit_is_read_newest_first_with_a_limit_and_never_holds_submission_text(self):
        for _ in range(3):
            self.ask("POST", "/admin/pause", body={})
        entries = self.ask("GET", "/admin/audit", query="limit=2").json["data"]["entries"]
        self.assertEqual([3, 2], [e["id"] for e in entries])
        self.assertEqual({"id", "at", "actor", "action", "target"}, set(entries[0]))
        for bad in ("limit=0", "limit=201", "limit=x", "limit=-1"):
            self.assertEqual(400, self.ask("GET", "/admin/audit", query=bad).status, bad)
        conn = db.connect(self.config.db_path)
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (5, 'demo-x', 't', 't')")
        conn.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (1, 'pending', ?, ?, 't', 't')",
                     (b"SECRET-WORKFLOW-TEXT", HEX))
        for path in ("/admin/audit", "/admin/state"):
            self.assertNotIn(b"SECRET-WORKFLOW-TEXT", self.ask("GET", path).body)

    def test_the_log_has_the_operator_in_its_own_field_and_user_is_empty(self):
        self.ask("POST", "/admin/pause", body={})
        self.ask("GET", "/admin/state", who=None)
        lines = [x for x in self.stream.getvalue().splitlines() if " /admin/" in x]
        self.assertTrue(lines[0].endswith("user=- operator=7"), lines)
        self.assertTrue(lines[1].endswith("user=-"), lines)                                  # an unknown caller has no operator
        self.assertNotIn("demo-op", self.stream.getvalue())

    def test_audit_rows_are_a_kind_and_a_number_or_a_hash_prefix_only(self):
        self.ask("POST", "/admin/block", body={"github_id": 1001, "reason": "spam"})
        self.ask("GET", "/admin/approval", query="hash=" + HEX)
        for row in self.rows("audit"):
            for field in ("actor", "target"):
                self.assertRegex(row[field] or "", r"^(operator:[0-9]+|idhash:[0-9a-f]{12}|approval:[0-9a-f]{12})?$")


class ApprovalLookupTest(AdminBase):
    APPROVAL = {"kind": "approval", "submission": 5, "workflow": "demo-flow", "content_hash": HEX, "maintainer": 1001}

    def lookup(self, value=HEX, **kw):
        return self.ask("GET", "/admin/approval", query="hash=" + value, **kw)

    def test_a_hash_in_the_record_gives_the_maintainer_and_time_the_count_and_the_chain_and_is_audited_with_its_prefix(self):
        record.send(self.appender.socket, self.APPROVAL)
        data = self.lookup().json["data"]
        self.assertEqual({"approvals": [{"maintainer": 1001, "submission": 5, "workflow": "demo-flow", "at": "2027-01-15T08:00:00Z"}],
                          "total": 1, "revokes": [], "total_revokes": 0, "skipped": 0, "chain": True, "found": True}, data)
        self.assertEqual([("operator:7", "lookup", "approval:" + HEX[:12])], self.audit_rows())

    def test_a_revoke_of_the_same_hash_is_listed_with_the_approval_so_the_owner_sees_it_was_taken_back(self):
        record.send(self.appender.socket, self.APPROVAL)
        record.send(self.appender.socket, {"kind": "revoke", "submission": 5, "workflow": "demo-flow", "content_hash": HEX, "reason": "edited"})
        record.send(self.appender.socket, {"kind": "revoke", "submission": 6, "workflow": "demo-flow", "content_hash": "b" * 64, "reason": "edited"})
        data = self.lookup().json["data"]
        self.assertEqual((1, 1), (data["total"], data["total_revokes"]))
        self.assertEqual([{"submission": 5, "workflow": "demo-flow", "reason": "edited", "at": "2027-01-15T08:00:00Z"}], data["revokes"])
        for bad in ({"reason": "other"}, {"reason": None}, {"extra": 1}):
            with self.assertRaises(record.Unavailable):
                record.send(self.appender.socket, dict({"kind": "revoke", "submission": 5, "workflow": "demo-flow", "content_hash": HEX, "reason": "edited"}, **bad))

    def test_the_newest_20_come_first_and_the_total_counts_them_all(self):
        for n in range(25):
            record.send(self.appender.socket, dict(self.APPROVAL, submission=n + 1))
        data = self.lookup().json["data"]
        self.assertEqual((25, 20), (data["total"], len(data["approvals"])))
        self.assertEqual([25, 24], [a["submission"] for a in data["approvals"][:2]])

    def test_the_database_edited_by_hand_to_say_approved_does_not_make_a_hash_approved(self):
        conn = db.connect(self.config.db_path)
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (1001, 'demo-user', 't', 't')")
        conn.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (1, 'approved', ?, ?, 't', 't')",
                     (b"{}", HEX))
        reply = self.lookup()
        self.assertEqual(200, reply.status)
        self.assertEqual((False, 0, True), (reply.json["data"]["found"], reply.json["data"]["total"], reply.json["data"]["chain"]))

    def test_a_bad_line_in_the_file_is_counted_and_skipped_and_the_chain_says_it_is_not_whole(self):
        record.send(self.appender.socket, self.APPROVAL)
        with open(self.appender.file, "ab") as f:
            f.write(b"garbage that is not json\n\xff\xfe\n[1,2]\n")
        record.send(self.appender.socket, dict(self.APPROVAL, submission=6))
        reply = self.lookup()
        self.assertEqual(200, reply.status)
        data = reply.json["data"]
        self.assertEqual((2, 3, False), (data["total"], data["skipped"], data["chain"]))     # both approvals still found; the owner is told

    def test_a_malformed_hash_is_refused_and_nothing_is_asked(self):
        for value in ("", "abc", "A" * 64, "a" * 63, "a" * 65, "g" * 64, HEX + "%0a"):
            reply = self.lookup(value)
            self.assertEqual((400, "bad_json"), (reply.status, self.code(reply)), value)
        self.assertEqual("bad_json", self.code(self.ask("GET", "/admin/approval", query="hash=%s&hash=%s" % (HEX, HEX))))
        self.assertEqual([], self.audit_rows())

    def test_a_silent_record_or_one_that_answers_wrongly_is_unavailable_and_never_not_found(self):
        record.send(self.appender.socket, dict(self.APPROVAL, content_hash="b" * 64))
        self.assertEqual(0, self.lookup().json["data"]["total"])
        self.assertEqual(1, self.lookup("b" * 64).json["data"]["total"])
        self.appender.close()
        reply = self.lookup()
        self.assertEqual((503, "record_unavailable"), (reply.status, self.code(reply)))
        self.appender.stop = True

    def test_an_exception_inside_the_appender_is_answered_as_an_error_and_it_goes_on(self):
        real = appender.find
        appender.find = lambda *a, **k: 1 / 0
        self.addCleanup(setattr, appender, "find", real)
        reply = self.lookup()
        self.assertEqual((503, "record_unavailable"), (reply.status, self.code(reply)))
        appender.find = real
        self.assertEqual(200, self.lookup().status)                                           # the next question is served

    def test_only_a_user_listed_for_find_may_ask_and_a_question_writes_nothing(self):
        self.appender.appender.writers = {k: frozenset({os.getuid()}) for k in config.KINDS}       # `find` is not listed: nobody
        self.assertEqual(503, self.lookup().status)
        self.appender.appender.writers["find"] = frozenset({os.getuid()})
        self.assertEqual(200, self.lookup().status)
        self.assertEqual([], self.appender.lines())
        self.assertIsNone(appender.asked(b'{"find":"%s","extra":1}' % HEX.encode()))
        self.assertIsNone(appender.asked(b'{"find":5}'))
        self.assertEqual(HEX, appender.asked(b'{"find":"%s"}' % HEX.encode()))


if __name__ == "__main__":
    unittest.main()
