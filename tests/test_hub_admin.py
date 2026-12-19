"""The admin program of the hub service (SPEC 16.14): identity, operators, every action audited, the approval lookup. Fake data only."""
import io
import json
import os
import unittest

from hub_service import admin, app, appender, blocks, config, db, limits, log, record, roles
from tests.test_hub_auth import BASE, Base, Reply, person
from tests.test_hub_limits import HEX, Running

HEADER = "X-Tailnet-User"


class AdminBase(Base):
    def setUp(self):
        super().setUp()
        self.appender = Running(self)
        self.config = config.load_admin(dict(self.env, HUB_APPENDER_SOCKET=self.appender.socket, HUB_ADMIN_PORT="8766",
                                             HUB_ADMIN_HEADER=HEADER, HUB_ADMIN_OPERATORS="demo-op:7,demo-two:8"))
        self.admin = admin.make_admin_app(self.config, lambda: self.now[0])
        self.public = app.make_app(self.config, clock=lambda: self.now[0])

    def ask(self, method, path, who="demo-op", body=None, query="", content_type="application/json", application=None):
        raw = b"" if body is None else json.dumps(body).encode()
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "wsgi.input": io.BytesIO(raw),
                   "CONTENT_LENGTH": str(len(raw)), "REMOTE_ADDR": "127.0.0.1", "HTTP_HOST": "127.0.0.1:8766"}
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
        routes = [(m, p) for (m, p) in admin.ROUTES]
        for who in (None, "", "stranger", "DEMO-OP", "demo-op ", "demo-op,demo-two", "7"):
            for method, path in routes:
                reply = self.ask(method, path, who=who, body={} if method == "POST" else None)
                self.assertEqual((401, "unauthorized"), (reply.status, self.code(reply)), (who, path))
        self.assertEqual([], self.audit_rows())
        self.assertFalse(limits.paused(db.connect(self.config.db_path)))

    def test_the_admin_listener_has_no_public_route_and_the_public_one_has_no_admin_route(self):
        for path in ("/api/health", "/api/me", "/auth/github", "/auth/github/callback"):
            self.assertEqual(404, self.ask("GET", path).status, path)
        for method, path in admin.ROUTES:
            reply = self.ask(method, path, application=self.public, body={} if method == "POST" else None)
            self.assertEqual(404, reply.status, path)

    def test_a_post_must_be_json_and_a_form_is_refused_before_anything_happens(self):
        reply = self.ask("POST", "/admin/pause", body={}, content_type="application/x-www-form-urlencoded")
        self.assertEqual((415, "unsupported_media_type"), (reply.status, self.code(reply)))
        reply = self.ask("POST", "/admin/pause", body=None, content_type=None)
        self.assertEqual(415, reply.status)
        self.assertFalse(limits.paused(db.connect(self.config.db_path)))

    def test_the_settings_are_checked(self):
        env = dict(self.env, HUB_APPENDER_SOCKET="/tmp/x.sock", HUB_ADMIN_HEADER=HEADER, HUB_ADMIN_OPERATORS="demo-op:7")
        for change in ({"HUB_ADMIN_OPERATORS": ""}, {"HUB_ADMIN_OPERATORS": "demo-op"}, {"HUB_ADMIN_OPERATORS": "demo-op:0"},
                       {"HUB_ADMIN_OPERATORS": "a:1,a:2"}, {"HUB_ADMIN_OPERATORS": "a:1,b:1"}, {"HUB_ADMIN_OPERATORS": "a b:1"},
                       {"HUB_ADMIN_HEADER": ""}, {"HUB_ADMIN_HEADER": "bad header"}, {"HUB_ADMIN_PORT": "8765"}, {"HUB_ADMIN_PORT": "80"}):
            with self.assertRaises(config.ConfigError, msg=change):
                config.load_admin(dict(env, **change))
        self.assertEqual({"demo-op": 7}, config.load_admin(env).operators)
        bare = {k: v for k, v in env.items() if k != "HUB_ID_HASH_KEY"}
        bare.pop("HUB_OAUTH_CLIENT_ID"), bare.pop("HUB_OAUTH_CLIENT_SECRET"), bare.pop("HUB_OAUTH_REDIRECT")
        with self.assertRaises(config.ConfigError):                   # blocking needs its key
            config.load_admin(bare)


class ActionTest(AdminBase):
    def test_pause_and_resume_work_at_once_and_each_leaves_an_audit_row_with_the_operator(self):
        self.assertEqual({"paused": False}, self.ask("GET", "/admin/state").json["data"])
        self.assertEqual(200, self.ask("POST", "/admin/pause", who="demo-two", body={}).status)
        self.assertEqual({"paused": True}, self.ask("GET", "/admin/state").json["data"])
        self.assertEqual(200, self.ask("POST", "/admin/resume", body={}).status)
        self.assertEqual([("admin:8", "pause", None), ("admin:7", "resume", None)], self.audit_rows())

    def test_block_and_unblock_go_through_the_appender_the_table_and_the_audit_with_the_operator(self):
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.assertEqual(200, self.me(token).status)
        reply = self.ask("POST", "/admin/block", body={"github_id": 1001, "reason": "abuse"})
        self.assertEqual(200, reply.status)
        self.assertEqual(401, self.me(token).status)                                   # his session ended with it
        self.assertEqual([("block", blocks.id_hash("i" * 32, 1001))], [(x["kind"], x["id_hash"]) for x in self.appender.lines()])
        self.assertEqual(200, self.ask("POST", "/admin/unblock", who="demo-two", body={"github_id": 1001}).status)
        self.assertEqual(200, self.me(self.sign_in(person(1001, "demo-user"))[0]).status)
        self.assertEqual([("admin:7", "block", "user:1"), ("admin:8", "unblock", "user:1")], self.audit_rows())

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
        self.assertEqual([("admin:7", "refresh_roles", None)], self.audit_rows())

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


class ApprovalLookupTest(AdminBase):
    APPROVAL = {"kind": "approval", "submission": 5, "workflow": "demo-flow", "content_hash": HEX, "maintainer": 1001}

    def lookup(self, value=HEX, **kw):
        return self.ask("GET", "/admin/approval", query="hash=" + value, **kw)

    def test_a_hash_in_the_record_gives_the_maintainer_and_time_and_the_lookup_is_audited(self):
        record.send(self.appender.socket, self.APPROVAL)
        reply = self.lookup()
        self.assertEqual(200, reply.status)
        self.assertEqual([{"maintainer": 1001, "submission": 5, "workflow": "demo-flow", "at": "2027-01-15T08:00:00Z"}], reply.json["data"]["approvals"])
        self.assertEqual([("admin:7", "lookup", None)], self.audit_rows())

    def test_the_database_edited_by_hand_to_say_approved_does_not_make_a_hash_approved(self):
        conn = db.connect(self.config.db_path)
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (1001, 'demo-user', 't', 't')")
        conn.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (1, 'approved', ?, ?, 't', 't')",
                     (b"{}", HEX))
        reply = self.lookup()
        self.assertEqual((404, "not_found"), (reply.status, self.code(reply)))

    def test_a_malformed_hash_is_refused_and_nothing_is_asked(self):
        for value in ("", "abc", "A" * 64, "a" * 63, "a" * 65, "g" * 64, HEX + "%0a"):
            reply = self.lookup(value)
            self.assertEqual((400, "bad_json"), (reply.status, self.code(reply)), value)
        self.assertEqual("bad_json", self.code(self.ask("GET", "/admin/approval", query="hash=%s&hash=%s" % (HEX, HEX))))
        self.assertEqual([], self.audit_rows())

    def test_the_other_hashes_approvals_are_not_returned_and_a_silent_record_is_unavailable_not_not_found(self):
        record.send(self.appender.socket, dict(self.APPROVAL, content_hash="b" * 64))
        self.assertEqual(404, self.lookup().status)
        self.assertEqual(200, self.lookup("b" * 64).status)
        self.appender.close()
        reply = self.lookup()
        self.assertEqual((503, "record_unavailable"), (reply.status, self.code(reply)))
        self.appender.stop = True

    def test_a_question_to_the_appender_writes_nothing_and_only_the_exact_shape_is_a_question(self):
        before = open(self.appender.file, "a+b").read() if os.path.exists(self.appender.file) else b""
        self.assertEqual([], record.find(self.appender.socket, HEX))
        self.assertEqual(before, open(self.appender.file, "a+b").read() if os.path.exists(self.appender.file) else b"")
        self.assertIsNone(appender.asked(b'{"find":"%s","extra":1}' % HEX.encode()))
        self.assertIsNone(appender.asked(b'{"find":5}'))
        self.assertEqual(HEX, appender.asked(b'{"find":"%s"}' % HEX.encode()))


if __name__ == "__main__":
    unittest.main()
