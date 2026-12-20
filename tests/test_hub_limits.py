"""Limits, caps, the pause switch, blocks, the audit log and the appender of the hub service (SPEC 16.12 and 16.13). Fake data only."""
import errno
import time
import json
import os
import socket
import stat
import tempfile
import threading
import unittest

from hub_service import app, appender, audit, blocks, clock, config, db, limits, record
from hub_service.app import Route
from tests.test_hub_auth import BASE, DAY, ORIGIN, Base, person

HEX = "a" * 64


def _draft(ctx):
    ctx.intake("draft")
    return 200, {"taken": True}


def _edit(ctx):
    ctx.intake("edit")
    return 200, {"taken": True}


def _submit(ctx):
    ctx.intake("submit")
    return 200, {"taken": True}


class Running:
    """A real appender on a socket in a short directory, served by a thread, for as long as a test runs."""

    def __init__(self, case):
        tmp = tempfile.TemporaryDirectory(dir="/tmp", prefix="h")
        case.addCleanup(tmp.cleanup)
        self.socket, self.file = os.path.join(tmp.name, "a.sock"), os.path.join(tmp.name, "record.jsonl")
        self.clock = [BASE]
        self.appender = appender.Appender(self.file, lambda: self.clock[0], {k: frozenset({os.getuid()}) for k in config.KINDS + ("find",)})
        self.server = appender.listen(self.socket)
        self.stop = False
        self.thread = threading.Thread(target=self.loop)
        self.thread.start()
        case.addCleanup(self.close)

    def loop(self):
        while not self.stop:
            try:
                appender.serve_one(self.server, self.appender)
            except OSError:
                return

    def close(self):
        self.stop = True
        try:
            record.send(self.socket, {"kind": "unblock", "id_hash": HEX})       # wakes the accept so the thread ends
        except record.Unavailable:
            pass
        self.thread.join()
        self.server.close()

    def lines(self):
        with open(self.file, "rb") as f:
            return [json.loads(x) for x in f]


class LimitBase(Base):
    def setUp(self):
        super().setUp()
        self.appender = Running(self)
        self.config = config.load(dict(self.env, HUB_APPENDER_SOCKET=self.appender.socket))
        self.app = app.make_app(self.config, routes={("POST", "/api/draft"): Route(_draft), ("POST", "/api/edit"): Route(_edit), ("POST", "/api/submit"): Route(_submit)},
                                clock=lambda: self.now[0])

    def user(self, number=1001, login="demo-user", age=3000 * DAY):
        token, _ = self.sign_in(person(number, login) if age is None else dict(person(number, login), created_at=clock.iso(BASE - age)))
        return token, self.me(token).json["data"]["csrf_token"]

    def post(self, path, token, csrf, **kw):
        return self.call("POST", path, cookies=self.session(token), origin=ORIGIN, csrf=csrf, **kw)

    def conn(self):
        c = db.connect(self.config.db_path)
        self.addCleanup(c.close)
        return c

    def add_submissions(self, user_id, state, count):
        c = self.conn()
        for n in range(count):
            c.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (?, ?, ?, ?, ?, ?)",
                      (user_id, state, b"{}", HEX, "t", "t"))

    def code(self, reply):
        return reply.json["error"]["code"]


class RateLimitTest(LimitBase):
    def test_sign_in_start_trips_at_the_21st_in_ten_minutes_says_when_to_retry_and_recovers(self):
        for _ in range(20):
            self.assertEqual(302, self.call("GET", "/auth/github").status)
        again = self.call("GET", "/auth/github")
        self.assertEqual((429, "rate_limited"), (again.status, self.code(again)))
        self.assertEqual(["600"], again.header("Retry-After"))
        self.now[0] += 599
        self.assertEqual(429, self.call("GET", "/auth/github").status)           # a refused try is not counted, so the wait does not grow
        self.now[0] += 2
        self.assertEqual(302, self.call("GET", "/auth/github").status)

    def test_the_callback_is_counted_too_and_the_state_cookie_is_cleared_when_it_trips(self):
        state, handle, code = self.begin()
        conn = self.conn()
        for _ in range(19):
            limits.take(conn, "signin", self.keyed("203.0.113.9"), self.now[0])
        reply = self.finish(state, handle, code)
        self.assertEqual((429, "rate_limited"), (reply.status, self.code(reply)))
        self.assertTrue(any("Max-Age=0" in c for c in reply.header("Set-Cookie")))

    def keyed(self, address):
        return app.Context.address_hash(type("C", (), {"now": self.now[0], "config": self.config, "environ": {"REMOTE_ADDR": address}})())

    def test_another_address_is_not_slowed_by_the_first(self):
        for _ in range(20):
            self.call("GET", "/auth/github")
        self.assertEqual(429, self.call("GET", "/auth/github").status)
        self.assertEqual(302, self.call("GET", "/auth/github", extra={"REMOTE_ADDR": "198.51.100.4"}).status)

    def test_a_header_the_client_sets_does_not_move_it_to_another_bucket_unless_the_setting_names_it(self):
        for n in range(20):
            self.assertEqual(302, self.call("GET", "/auth/github", extra={"HTTP_X_FORWARDED_FOR": "198.51.100.%d" % n}).status)
        self.assertEqual(429, self.call("GET", "/auth/github", extra={"HTTP_X_FORWARDED_FOR": "198.51.100.99"}).status)
        self.config = config.load(dict(self.env, HUB_PROXY_HEADER="X-Forwarded-For"))                    # behind our own proxy
        self.app = app.make_app(self.config, clock=lambda: self.now[0])
        self.assertEqual(302, self.call("GET", "/auth/github", extra={"HTTP_X_FORWARDED_FOR": "1.2.3.4, 198.51.100.50"}).status)
        self.assertEqual(302, self.call("GET", "/auth/github", extra={"HTTP_X_FORWARDED_FOR": "9.9.9.9, 198.51.100.51"}).status)

    def test_the_address_key_changes_every_day_so_hashes_do_not_match_across_days(self):
        one = self.keyed("203.0.113.9")
        self.assertEqual(one, self.keyed("203.0.113.9"))
        self.assertNotEqual(one, self.keyed("203.0.113.10"))
        self.now[0] += DAY
        self.assertNotEqual(one, self.keyed("203.0.113.9"))

    def test_counters_hold_a_hash_and_nothing_else_and_are_deleted_after_24_hours(self):
        self.call("GET", "/auth/github")
        conn = self.conn()
        rows = conn.execute("SELECT * FROM rate_events").fetchall()
        self.assertEqual(1, len(rows))
        self.assertNotIn("203.0.113.9", repr(tuple(rows[0])))
        self.assertEqual(3600, limits.KEEP)                          # the longest window, not a day
        limits.prune(conn, self.now[0] + limits.KEEP - 1)
        self.assertEqual(1, conn.execute("SELECT COUNT(*) FROM rate_events").fetchone()[0])
        limits.prune(conn, self.now[0] + limits.KEEP)
        self.assertEqual(0, conn.execute("SELECT COUNT(*) FROM rate_events").fetchone()[0])

    def test_pruning_never_removes_what_the_longest_window_still_counts(self):
        conn = self.conn()
        for _ in range(10):
            self.assertTrue(limits.take(conn, "submit", "u:1", self.now[0])[0])
        self.now[0] += 3000
        limits.prune(conn, self.now[0])
        self.assertFalse(limits.take(conn, "submit", "u:1", self.now[0])[0])          # all ten are still counted

    def test_an_account_limit_counts_the_account_and_not_the_address(self):
        a, csrf_a = self.user(1001, "demo-user")
        b, csrf_b = self.user(1002, "demo-other")
        for _ in range(10):
            self.assertEqual(200, self.post("/api/submit", a, csrf_a).status)
        over = self.post("/api/submit", a, csrf_a)
        self.assertEqual((429, "rate_limited"), (over.status, self.code(over)))
        self.assertEqual(200, self.post("/api/submit", b, csrf_b).status)       # same address, other account
        self.now[0] += 3601
        self.assertEqual(200, self.post("/api/submit", a, csrf_a).status)

    def test_a_new_account_is_held_to_3_an_hour_and_one_under_7_days_old_may_not_submit(self):
        young, csrf = self.user(1003, "demo-young", age=10 * DAY)
        for _ in range(3):
            self.assertEqual(200, self.post("/api/submit", young, csrf).status)
        self.assertEqual("rate_limited", self.code(self.post("/api/submit", young, csrf)))
        baby, csrf_b = self.user(1004, "demo-baby", age=2 * DAY)
        self.assertEqual("account_too_new", self.code(self.post("/api/submit", baby, csrf_b)))
        self.assertEqual("account_too_new", self.code(self.post("/api/draft", baby, csrf_b)))
        self.assertEqual(200, self.call("GET", "/api/me", cookies=self.session(baby)).status)            # reading is not intake


class DraftRateTest(LimitBase):
    def test_30_drafts_or_edits_an_hour_per_account_then_the_rate_code(self):
        token, csrf = self.user()
        for n in range(30):
            self.assertEqual(200, self.post("/api/edit" if n % 2 else "/api/draft", token, csrf).status)
        for path in ("/api/draft", "/api/edit"):
            self.assertEqual("rate_limited", self.code(self.post(path, token, csrf)))
        self.now[0] += 3601
        self.assertEqual(200, self.post("/api/edit", token, csrf).status)


class ConcurrencyTest(LimitBase):
    def test_twelve_at_once_with_the_check_and_the_row_in_one_transaction_let_exactly_three_in(self):
        token, _ = self.user()
        uid = self.me(token).json["data"]["id"]
        outcome, gate = [], threading.Barrier(12)

        def one():
            ctx = app.Context(self.config, "t", None, {"REMOTE_ADDR": "203.0.113.9"}, self.now[0])
            ctx.user_id = uid
            try:
                gate.wait()
                with db.immediate(ctx.db):
                    ctx.intake("submit")                                  # the check ...
                    ctx.db.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) "
                                   "VALUES (?, 'pending', ?, ?, 't', 't')", (uid, b"{}", HEX))       # ... and the row it allows
                outcome.append("in")
            except app.Reject as refused:
                outcome.append(refused.code)
            finally:
                ctx.close()
        threads = [threading.Thread(target=one) for _ in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(3, outcome.count("in"), outcome)
        self.assertEqual(9, outcome.count("too_many_pending"), outcome)
        self.assertEqual(3, self.conn().execute("SELECT COUNT(*) FROM submissions").fetchone()[0])

    def test_take_joins_a_transaction_that_is_open_and_leaves_the_commit_to_the_caller(self):
        conn = self.conn()
        with db.immediate(conn):
            self.assertTrue(limits.take(conn, "submit", "u:9", self.now[0])[0])
            self.assertTrue(conn.in_transaction)                          # take did not commit or roll back
        self.assertEqual(1, conn.execute("SELECT COUNT(*) FROM rate_events").fetchone()[0])
        with self.assertRaises(ZeroDivisionError):
            with db.immediate(conn):
                limits.take(conn, "submit", "u:9", self.now[0])
                1 / 0
        self.assertEqual(1, conn.execute("SELECT COUNT(*) FROM rate_events").fetchone()[0])          # the caller's rollback took it back
        self.assertFalse(conn.in_transaction)
        limits.take(conn, "submit", "u:9", self.now[0])                   # with none open it makes its own
        self.assertFalse(conn.in_transaction)


class CapsAndPauseTest(LimitBase):
    def setUp(self):
        super().setUp()
        self.token, self.csrf = self.user()
        self.uid = self.me(self.token).json["data"]["id"]

    def test_5_open_drafts_and_3_pending_per_account_then_a_fixed_code(self):
        self.add_submissions(self.uid, "draft", 4)
        self.assertEqual(200, self.post("/api/draft", self.token, self.csrf).status)
        self.add_submissions(self.uid, "returned", 1)
        over = self.post("/api/draft", self.token, self.csrf)
        self.assertEqual((429, "too_many_drafts"), (over.status, self.code(over)))
        self.assertEqual(200, self.post("/api/edit", self.token, self.csrf).status)        # changing a draft is not a new one
        self.add_submissions(self.uid, "pending", 2)
        self.assertEqual(200, self.post("/api/submit", self.token, self.csrf).status)
        self.add_submissions(self.uid, "pending", 1)
        over = self.post("/api/submit", self.token, self.csrf)
        self.assertEqual((429, "too_many_pending"), (over.status, self.code(over)))

    def test_the_whole_queue_is_capped_at_50_and_refuses_with_its_own_code(self):
        other, _ = self.user(1002, "demo-other")
        other_id = self.me(other).json["data"]["id"]
        self.add_submissions(other_id, "pending", 49)
        self.assertEqual(200, self.post("/api/submit", self.token, self.csrf).status)
        self.add_submissions(other_id, "pending", 1)
        over = self.post("/api/submit", self.token, self.csrf)
        self.assertEqual((503, "queue_full"), (over.status, self.code(over)))
        self.assertEqual(200, self.post("/api/draft", self.token, self.csrf).status)          # a draft is not in the queue

    def test_pause_refuses_intake_at_once_and_leaves_reading_and_sign_in_alone_and_resume_restores(self):
        conn = self.conn()
        limits.set_paused(conn, True, self.now[0], "admin:1")
        for path in ("/api/draft", "/api/submit"):
            reply = self.post(path, self.token, self.csrf)
            self.assertEqual((503, "intake_paused"), (reply.status, self.code(reply)))
        self.assertEqual(200, self.me(self.token).status)
        self.sign_in(person(1005, "demo-late"))                                                # signing in goes on
        limits.set_paused(conn, False, self.now[0], "admin:1")
        self.assertEqual(200, self.post("/api/submit", self.token, self.csrf).status)
        self.assertEqual(["pause", "resume"], [r["action"] for r in conn.execute("SELECT action FROM audit ORDER BY id")])


def auth_csrf(case, token):
    from hub_service import auth
    return auth.csrf_token(case.config.address_key, token)


class BlockTest(LimitBase):
    def setUp(self):
        super().setUp()
        self.token, self.csrf = self.user(1001, "demo-user")
        self.conn_ = self.conn()

    def block(self, number=1001):
        blocks.block(self.conn_, self.config, number, "spam", self.now[0], "admin:1")

    def test_a_block_ends_sessions_made_before_it_and_a_new_sign_in_gives_a_session_for_the_persons_own_data_only(self):
        other, _ = self.user(1002, "demo-other")
        self.block()
        gone = self.me(self.token)
        self.assertEqual((401, "unauthorized"), (gone.status, self.code(gone)))
        self.assertEqual(200, self.me(other).status)                                            # nobody else is touched
        token, reply = self.sign_in(person(1001, "demo-user"))
        self.assertEqual("/account", reply.header("Location")[0])                                # the page that says what is still possible
        refused = self.me(token)
        self.assertEqual((403, "account_refused"), (refused.status, self.code(refused)))         # the one answer, whatever the reason of the block
        self.assertEqual(200, self.post("/api/logout", token, auth_csrf(self, token)).status)

    def test_the_block_is_a_keyed_hash_and_the_audit_row_has_no_login_and_no_numeric_id(self):
        self.block()
        row = self.conn_.execute("SELECT * FROM blocks").fetchone()
        self.assertEqual(blocks.id_hash("i" * 32, 1001), row["id_hash"])
        self.assertNotEqual(blocks.id_hash("j" * 32, 1001), row["id_hash"])
        self.assertNotIn("1001", repr(tuple(row)))
        audit_row = self.conn_.execute("SELECT * FROM audit").fetchone()
        self.assertEqual("block", audit_row["action"])
        self.assertNotIn("demo-user", repr(tuple(audit_row)))

    def test_unblock_restores_sign_in_and_the_block_line_reached_the_record_first(self):
        self.block()
        blocks.unblock(self.conn_, self.config, 1001, self.now[0], "admin:1")
        token, _ = self.sign_in(person(1001, "demo-user"))
        self.assertEqual(200, self.me(token).status)
        kinds = [(x["kind"], x["id_hash"]) for x in self.appender.lines()]
        self.assertEqual([("block", blocks.id_hash("i" * 32, 1001)), ("unblock", blocks.id_hash("i" * 32, 1001))], kinds)

    def test_intake_refuses_a_blocked_account_with_one_code_whatever_the_reason(self):
        self.block()
        self.config.id_hash_key = self.config.id_hash_key
        ctx = type("C", (), {"db": self.conn_, "config": self.config, "user_id": self.me_id(), "now": self.now[0]})()
        for reason in ("spam", "abuse", "other"):
            self.conn_.execute("UPDATE blocks SET reason_code = ?", (reason,))
            with self.assertRaises(app.Reject) as caught:
                limits.intake(ctx, "submit")
            self.assertEqual("account_refused", caught.exception.code)

    def me_id(self):
        return self.conn_.execute("SELECT id FROM users WHERE github_id = 1001").fetchone()["id"]

    def test_without_the_appender_nothing_changes_the_block_is_not_made(self):
        down = config.load(dict(self.env, HUB_APPENDER_SOCKET="/tmp/does-not-exist.sock"))
        with self.assertRaises(record.Unavailable):
            blocks.block(self.conn_, down, 1001, "spam", self.now[0], "admin:1")
        self.assertEqual(0, self.conn_.execute("SELECT COUNT(*) FROM blocks").fetchone()[0])
        self.assertEqual(0, self.conn_.execute("SELECT COUNT(*) FROM audit").fetchone()[0])
        self.assertEqual(200, self.me(self.token).status)

    def test_without_the_id_key_nobody_can_say_who_is_blocked_so_it_is_an_error_and_not_a_pass(self):
        for key in (None, ""):
            with self.assertRaises(blocks.NoKey):
                blocks.is_blocked(self.conn_, key, 1001)

    def test_a_reason_outside_the_list_is_refused_before_anything_is_sent(self):
        with self.assertRaises(ValueError):
            blocks.block(self.conn_, self.config, 1001, "he is rude", self.now[0], "admin:1")
        self.assertEqual([], self.appender.lines())


class AuditTest(LimitBase):
    def test_only_fixed_shapes_are_written_so_no_submission_text_can_get_in(self):
        conn = self.conn()
        audit.write(conn, self.now[0], "admin:7", "pause")
        audit.write(conn, self.now[0], "maintainer:12", "approve", "submission:55")
        for actor, action, target in (("admin:7", "pause", "a long piece of the workflow's own text"), ("admin:7", "block", "demo-user"),
                                      ("admin:7", "block", "user:demo"), ("admin:7", "block", "x" * 64), ("admin:7", "block", "user:1234567890123456"),
                                      ("admin:7", "block", "login:5"), ("someone", "pause", ""),
                                      ("admin:7", "rename", ""), ("admin:7", "pause", "x" * 65), ("admin:7;DROP", "pause", "")):
            with self.assertRaises(ValueError, msg=(actor, action, target)):
                audit.write(conn, self.now[0], actor, action, target)
        audit.write(conn, self.now[0], "operator:7", "block", "idhash:" + "ab12" * 3)
        audit.write(conn, self.now[0], "operator:7", "lookup", "approval:" + "0f" * 6)
        for target in ("hash:" + "ab12" * 3, "idhash:" + "ab12" * 2, "idhash:" + "ab12" * 4, "idhash:" + "AB12" * 3, "approval:" + "g" * 12,
                       "approval:" + "0f" * 6 + "0", "approval: " + "0f" * 6, "idhash:" + "ab12" * 3 + "\n"):
            with self.assertRaises(ValueError, msg=target):
                audit.write(conn, self.now[0], "operator:7", "block", target)
        self.assertEqual(4, conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0])


class AppenderTest(LimitBase):
    GOOD = {"kind": "approval", "submission": 5, "workflow": "demo-flow", "content_hash": HEX, "maintainer": 1001}

    def test_each_of_the_four_kinds_with_exactly_its_fields_is_taken_and_gets_a_time_a_number_and_a_link(self):
        for record_ in (self.GOOD, {"kind": "deletion", "id_hash": HEX}, {"kind": "block", "id_hash": HEX, "reason": "abuse"}, {"kind": "unblock", "id_hash": HEX}):
            record.send(self.appender.socket, record_)
        lines = self.appender.lines()
        self.assertEqual([1, 2, 3, 4], [x["seq"] for x in lines])
        self.assertEqual("0" * 64, lines[0]["prev"])
        self.assertEqual(clock.iso(BASE), lines[0]["at"])
        self.assertIsNone(appender.verify(self.appender.file))

    def test_a_malformed_line_is_refused_and_nothing_is_written(self):
        bad = [dict(self.GOOD, extra=1), {k: v for k, v in self.GOOD.items() if k != "workflow"}, dict(self.GOOD, submission=True),
               dict(self.GOOD, submission="5"), dict(self.GOOD, submission=0), dict(self.GOOD, workflow="Demo Flow"),
               dict(self.GOOD, content_hash="A" * 64), {"kind": "block", "id_hash": HEX, "reason": "because I said so"},
               {"kind": "rename"}, ["approval"], "approval", 5, None, dict(self.GOOD, workflow="a" * 70)]
        for item in bad:
            with self.assertRaises(record.Unavailable, msg=item):
                record.send(self.appender.socket, item)
        for raw in (b"not json\n", b"\xff\xfe\n", b"{" * 5000 + b"\n", b"x" * 600 + b"\n", b"[" * 100000 + b"\n", b"\n"):
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(2)
                s.connect(self.appender.socket)
                try:
                    s.sendall(raw)
                except OSError:             # it answered and hung up before the long line was all sent: also a refusal
                    pass
                self.assertEqual(b"refused\n", s.makefile("rb").readline(16), raw[:20])
        with socket.socket(socket.AF_UNIX) as s:                                       # no newline at all: it hangs up, writes nothing
            s.settimeout(3)
            s.connect(self.appender.socket)
            s.sendall(b'{"kind":"unblock"')
            s.shutdown(socket.SHUT_WR)
            self.assertEqual(b"refused\n", s.makefile("rb").readline(16))
        self.assertEqual([], self.appender.lines())

    def test_the_file_is_opened_append_only_a_write_after_a_seek_to_the_start_lands_at_the_end_and_it_cannot_be_read(self):
        import fcntl
        record.send(self.appender.socket, self.GOOD)
        before = open(self.appender.file, "rb").read()
        fd = self.appender.appender.fd
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        self.assertTrue(flags & os.O_APPEND)
        self.assertEqual(os.O_WRONLY, flags & os.O_ACCMODE)
        os.lseek(fd, 0, os.SEEK_SET)                              # an attempt to rewrite from the start
        os.write(fd, b"X" * 10)
        after = open(self.appender.file, "rb").read()
        self.assertEqual(before + b"X" * 10, after)               # it only appended: the old line is as it was
        with self.assertRaises(OSError) as caught:
            os.read(fd, 10)
        self.assertEqual(errno.EBADF, caught.exception.errno)
        source = open(appender.__file__, encoding="utf-8").read()
        for word in ("pwrite", "ftruncate", "seek("):               # the appender's own code never positions a write (a bare O_APPEND
            self.assertNotIn(word, source)                        # is not enough on every system: see SPEC 16.13 on the host's flag)

    def test_a_changed_removed_or_reordered_line_is_found_by_verify(self):
        for n in range(4):
            record.send(self.appender.socket, dict(self.GOOD, submission=n + 1))
        path = self.appender.file
        original = open(path, "rb").read().split(b"\n")[:-1]
        cases = {
            "changed": (original[:1] + [original[1].replace(b'"submission":2', b'"submission":9')] + original[2:], 3),   # the line after no longer fits
            "removed": (original[:1] + original[2:], 2),
            "reordered": (original[:1] + [original[2], original[1]] + original[3:], 2),
            "cut": (original[:3], None),
        }
        for name, (lines, wrong) in cases.items():
            with open(path, "wb") as f:
                f.write(b"\n".join(lines) + b"\n")
            self.assertEqual(wrong, appender.verify(path), name)

    def test_a_restart_goes_on_from_the_last_line_with_the_right_link(self):
        record.send(self.appender.socket, self.GOOD)
        again = appender.Appender(self.appender.file, lambda: BASE)
        self.assertTrue(again.add(json.dumps({"kind": "unblock", "id_hash": HEX}).encode()))
        self.assertIsNone(appender.verify(self.appender.file))
        self.assertEqual(2, appender.tail(self.appender.file)[0] - 1)

    def test_a_half_written_last_line_is_kept_as_a_known_bad_line_with_a_newline_and_the_chain_goes_on(self):
        record.send(self.appender.socket, self.GOOD)
        good = open(self.appender.file, "rb").read()
        with open(self.appender.file, "ab") as f:
            f.write(b'{"at":"2027-01-15T08:00:00Z","kind":"appro')                      # a crash in the middle of a write
        again = appender.Appender(self.appender.file, lambda: BASE)
        text = open(self.appender.file, "rb").read()
        self.assertTrue(text.startswith(good + b'{"at":"2027-01-15T08:00:00Z","kind":"appro\n'))
        self.assertIsNone(appender.verify(self.appender.file))                            # known, named and chained over
        self.assertTrue(again.add(json.dumps({"kind": "unblock", "id_hash": HEX}).encode()))
        self.assertIsNone(appender.verify(self.appender.file))
        lines = [json.loads(x) for x in text.split(b"\n")[:-1] if x.startswith(b'{"at":"2027-01-15T08:00:00Z","bad')]
        self.assertEqual((2, appender._digest(b'{"at":"2027-01-15T08:00:00Z","kind":"appro')), (lines[0]["bad_line"], lines[0]["bad_hash"]))
        # a bad line with no repair record after it, or a repair that names the wrong line, is still found
        raw = open(self.appender.file, "rb").read().split(b"\n")
        with open(self.appender.file, "wb") as f:
            f.write(b"\n".join(raw[:1] + [b"garbage"] + raw[3:]))
        self.assertEqual(2, appender.verify(self.appender.file))

    def test_a_whole_last_line_that_only_lacks_its_newline_just_gets_one(self):
        record.send(self.appender.socket, self.GOOD)
        with open(self.appender.file, "rb+") as f:
            f.seek(-1, os.SEEK_END)
            f.truncate()
        self.assertEqual(1, appender.verify(self.appender.file))                         # as it stands it is cut off
        appender.Appender(self.appender.file, lambda: BASE)
        self.assertIsNone(appender.verify(self.appender.file))
        self.assertEqual(1, len(self.appender.lines()))

    def test_a_short_write_is_finished_and_a_failed_one_is_refused_and_repaired_at_the_next_line(self):
        calls, real = [], os.write

        def short(fd, data):
            calls.append(len(data))
            return real(fd, bytes(data)[:7]) if len(calls) == 1 else real(fd, data)
        original = appender.os.write
        appender.os.write = short
        self.addCleanup(setattr, appender.os, "write", original)
        self.assertTrue(self.appender.appender.add(json.dumps({"kind": "unblock", "id_hash": HEX}).encode(), os.getuid()))
        appender.os.write = original
        self.assertGreater(len(calls), 1)                                                # the rest was written too
        self.assertIsNone(appender.verify(self.appender.file))

        def broken(fd, data):
            real(fd, bytes(data)[:5])
            raise OSError(errno.ENOSPC, "full")
        appender.os.write = broken
        self.assertFalse(self.appender.appender.add(json.dumps({"kind": "unblock", "id_hash": HEX}).encode(), os.getuid()))
        appender.os.write = original
        self.assertTrue(self.appender.appender.add(json.dumps({"kind": "unblock", "id_hash": "b" * 64}).encode(), os.getuid()))
        self.assertIsNone(appender.verify(self.appender.file))                           # the torn five bytes are named and chained over
        raw = open(self.appender.file, "rb").read()
        self.assertEqual(2, raw.count(b'"kind":"unblock"'))                               # both whole lines are there
        self.assertEqual(1, raw.count(b'"kind":"repair"'))                                # and the torn bytes are named once

    def test_a_slow_sender_is_cut_off_after_two_seconds_and_does_not_make_a_normal_send_fail(self):
        slow = socket.socket(socket.AF_UNIX)
        slow.connect(self.appender.socket)
        slow.sendall(b'{"kind":')                                                        # and then nothing, or one byte at a time
        started = time.time()
        record.send(self.appender.socket, self.GOOD)                                     # a normal one right behind it
        self.assertLess(time.time() - started, 1)
        slow.sendall(b" ")
        time.sleep(2.3)
        slow.settimeout(1)
        try:
            self.assertIn(slow.recv(16), (b"", b"error\n"))                                  # it was hung up on, at most with an error
        except ConnectionError:
            pass
        slow.close()
        self.assertEqual(1, len(self.appender.lines()))
        started = time.time()
        dribble = socket.socket(socket.AF_UNIX)
        dribble.connect(self.appender.socket)
        for _ in range(8):                                                               # a byte every 0.4 seconds never reaches the end
            try:
                dribble.sendall(b" ")
            except OSError:
                break
            time.sleep(0.4)
        self.assertLess(time.time() - started, 4)
        dribble.close()

    def test_each_kind_is_taken_only_from_the_users_listed_for_it_and_the_sender_is_written_on_the_line(self):
        me = os.getuid()
        picky = appender.Appender(self.appender.file + "2", lambda: BASE, {"approval": frozenset({me + 1}), "deletion": frozenset({me}),
                                                                         "block": frozenset({me, me + 1}), "unblock": frozenset({me})})
        for item, uid, expected in ((self.GOOD, me, False), (self.GOOD, me + 1, True), (self.GOOD, None, False),
                                    ({"kind": "deletion", "id_hash": HEX}, me, True), ({"kind": "deletion", "id_hash": HEX}, me + 1, False),
                                    ({"kind": "block", "id_hash": HEX, "reason": "spam"}, me, True)):
            self.assertEqual(expected, picky.add(json.dumps(item).encode(), uid), (item["kind"], uid))
        lines = [json.loads(x) for x in open(self.appender.file + "2", "rb")]
        self.assertEqual([me + 1, me, me], [x["by"] for x in lines])
        self.assertIsNone(appender.verify(self.appender.file + "2"))

    def test_the_real_socket_reports_the_peer_user_and_a_user_not_listed_is_refused(self):
        self.assertEqual(os.getuid(), appender.peer_uid(self._connected()))
        record.send(self.appender.socket, self.GOOD)
        self.assertEqual(os.getuid(), self.appender.lines()[0]["by"])
        self.appender.appender.writers = {k: frozenset({os.getuid() + 1}) for k in config.KINDS}
        with self.assertRaises(record.Unavailable):
            record.send(self.appender.socket, self.GOOD)
        self.assertEqual(1, len(self.appender.lines()))
        self.appender.appender.writers = {k: frozenset({os.getuid()}) for k in config.KINDS}

    def _connected(self):
        a, b = socket.socketpair(socket.AF_UNIX)
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        return a

    def test_the_socket_is_for_its_owner_and_group_only(self):
        self.assertEqual(0o660, stat.S_IMODE(os.stat(self.appender.socket).st_mode))
        self.assertEqual(0o600, stat.S_IMODE(os.stat(self.appender.file).st_mode))

    def test_the_web_process_and_the_worker_know_the_socket_and_never_the_file_and_never_open_one(self):
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hub_service")
        for name in sorted(os.listdir(here)):
            if not name.endswith(".py") or name in ("appender.py", "config.py"):
                continue
            text = open(os.path.join(here, name), encoding="utf-8").read()
            self.assertNotIn("HUB_APPENDER_FILE", text, name)
        web = config.load(dict(self.env, HUB_APPENDER_SOCKET=self.appender.socket))
        self.assertFalse(hasattr(web, "appender_file"))
        self.assertEqual(self.appender.socket, web.appender_socket)

    def test_no_answer_is_no_deed_a_missing_socket_or_a_silent_one(self):
        with self.assertRaises(record.Unavailable):
            record.send("", self.GOOD)
        with self.assertRaises(record.Unavailable):
            record.send("/tmp/does-not-exist.sock", self.GOOD)
        tmp = tempfile.TemporaryDirectory(dir="/tmp", prefix="h")
        self.addCleanup(tmp.cleanup)
        silent = socket.socket(socket.AF_UNIX)
        silent.bind(os.path.join(tmp.name, "s.sock"))
        silent.listen(1)
        self.addCleanup(silent.close)
        with self.assertRaises(record.Unavailable):
            record.send(os.path.join(tmp.name, "s.sock"), self.GOOD, timeout=0.3)


class SettingsTest(unittest.TestCase):
    ENV = {"HUB_DB_PATH": "x.db", "HUB_ADDRESS_KEY": "k" * 32}

    def test_a_reminder_at_start_only_when_sign_in_is_on_and_no_proxy_header_is_set(self):
        from hub_service import __main__ as entry
        sign_in = {"HUB_OAUTH_CLIENT_ID": "demo-client", "HUB_OAUTH_CLIENT_SECRET": "s" * 30, "HUB_ID_HASH_KEY": "i" * 32,
                   "HUB_OAUTH_REDIRECT": "http://127.0.0.1:8765/auth/github/callback"}
        self.assertEqual([], entry.notes(config.load(self.ENV)))
        self.assertEqual(1, len(entry.notes(config.load(dict(self.ENV, **sign_in)))))
        self.assertIn("HUB_PROXY_HEADER", entry.notes(config.load(dict(self.ENV, **sign_in)))[0])
        self.assertEqual([], entry.notes(config.load(dict(self.ENV, **sign_in, HUB_PROXY_HEADER="X-Forwarded-For"))))

    def test_with_sign_in_the_id_key_is_needed_long_enough_and_not_the_address_key(self):
        sign_in = {"HUB_OAUTH_CLIENT_ID": "demo-client", "HUB_OAUTH_CLIENT_SECRET": "s" * 30, "HUB_OAUTH_REDIRECT": "http://127.0.0.1:8765/auth/github/callback"}
        for extra in ({}, {"HUB_ID_HASH_KEY": "short"}, {"HUB_ID_HASH_KEY": "k" * 32}):
            with self.assertRaises(config.ConfigError, msg=extra) as caught:
                config.load(dict(self.ENV, **sign_in, **extra))
            self.assertEqual("HUB_ID_HASH_KEY", caught.exception.name)
        self.assertEqual("i" * 32, config.load(dict(self.ENV, **sign_in, HUB_ID_HASH_KEY="i" * 32)).id_hash_key)

    def test_the_appender_settings_are_two_absolute_paths_and_the_socket_of_the_web_process_too(self):
        good = {"HUB_APPENDER_SOCKET": "/run/demo/a.sock", "HUB_APPENDER_FILE": "/var/demo/record.jsonl",
                "HUB_APPENDER_WRITERS": "approval=1001;deletion=1001;block=1001,1002;unblock=1001,1002;revoke=1001,1002"}
        loaded = config.load_appender(good)
        self.assertEqual(("/run/demo/a.sock", "/var/demo/record.jsonl"), (loaded.socket, loaded.file))
        self.assertEqual({"approval": {1001}, "deletion": {1001}, "block": {1001, 1002}, "unblock": {1001, 1002}, "revoke": {1001, 1002}}, loaded.writers)
        for bad in ("", "approval=1001", "approval=1001;deletion=1001;block=1001;unblock=1;revoke=", "approval=0;deletion=1;block=1;unblock=1;revoke=1",
                    "approval=1;approval=2;deletion=1;block=1;unblock=1;revoke=1", "approval=x;deletion=1;block=1;unblock=1;revoke=1",
                    "approval=1;deletion=1;block=1;unblock=1;revoke=1;other=1", "approval=-1;deletion=1;block=1;unblock=1;revoke=1",
                    "approval=1;deletion=1;block=1;unblock=1"):
            with self.assertRaises(config.ConfigError, msg=bad) as caught:
                config.load_appender(dict(good, HUB_APPENDER_WRITERS=bad))
            self.assertEqual("HUB_APPENDER_WRITERS", caught.exception.name)
        for name in ("HUB_APPENDER_SOCKET", "HUB_APPENDER_FILE"):
            for value in ("", "relative/path"):
                with self.assertRaises(config.ConfigError) as caught:
                    config.load_appender(dict(good, **{name: value}))
                self.assertEqual(name, caught.exception.name)
        with self.assertRaises(config.ConfigError):
            config.load(dict(self.ENV, HUB_APPENDER_SOCKET="a.sock"))


if __name__ == "__main__":
    unittest.main()
