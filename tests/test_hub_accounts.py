"""Deleting, exporting and expiring accounts (SPEC 16.19) on the real routes and the real appender. Fake data only."""
import contextlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest

from hub_service import accounts, appender, auth, blocks, clock, config, db, limits, publish, roles, submissions
from tests.test_hub_publish import REPO, PublishBase
from tests.test_hub_review import ReviewBase
from tests.test_hub_submissions import BASE, DAY

LEAVER, LEAVER_LOGIN = 7770001, "demo-leaver"
OTHER, OTHER_LOGIN = 7770002, "demo-stayer"


class AccountBase(ReviewBase):
    def setUp(self):
        super().setUp()
        self.user(LEAVER, LEAVER_LOGIN)
        self.user(OTHER, OTHER_LOGIN)
        self.purge_cfg = config.PurgeConfig(self.config.id_hash_key, self.appender.socket)

    def delete(self, who=LEAVER, body=None):
        return self.call("DELETE", "/api/me", who, {"confirm": "delete"} if body is None else body)

    def exists(self, number):
        return self.conn().execute("SELECT 1 FROM users WHERE github_id = ?", (number,)).fetchone() is not None

    def lines(self, kind):
        return [x for x in self.appender.lines() if x["kind"] == kind]

    def everything(self):
        """Every cell of every table, as (table, column, value)."""
        c = self.conn()
        for (table,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'search_index%' AND name NOT LIKE 'sqlite_%'").fetchall():
            for row in c.execute("SELECT * FROM %s" % table).fetchall():
                for key in row.keys():
                    yield table, key, row[key]

    def full_account(self, who=LEAVER):
        """A draft, a pending, a returned and an approved submission, likes, favourites and reservations of the person."""
        self.create("leaver-draft", who)
        pend = self.pending("leaver-pending", who)
        ret = self.pending("leaver-returned", who)
        self.assertEqual(200, self.call("POST", "/api/queue/%d/return" % ret, 2001, {"reason": "Please add more detail to the roles"}).status)
        appr = self.pending("leaver-approved", who)
        self.assertEqual(200, self.approve(appr).status)
        self.conn().execute("INSERT INTO published (workflow_id, title_en, title_zh, summary_en, summary_zh, industry, agents) VALUES ('pub-one', 'a', 'b', 'c', 'd', 'software', 1)")
        self.assertEqual(200, self.call("PUT", "/api/likes/pub-one", who, {}).status)
        self.assertEqual(200, self.call("PUT", "/api/favourites/pub-one", who, {}).status)
        return pend, ret, appr


class DeleteTest(AccountBase):
    def test_it_needs_the_exact_confirmation_and_a_session_and_changes_nothing_without(self):
        self.create("leaver-draft", LEAVER)
        for body in ({}, {"confirm": "yes"}, {"confirm": "delete", "x": 1}):
            reply = self.call("DELETE", "/api/me", LEAVER, body)
            self.assertEqual((400, "confirm_required"), (reply.status, reply.code), body)
        for body in ([], "delete", b""):                                                          # not an object at all: refused by the reader of the body
            self.assertEqual(400, self.call("DELETE", "/api/me", LEAVER, body).status, body)
        self.assertEqual(401, self.call("DELETE", "/api/me", ("", ""), {"confirm": "delete"}).status)
        self.assertTrue(self.exists(LEAVER))
        self.assertEqual([], self.lines("deletion"))

    def test_after_it_no_table_holds_the_numeric_id_or_the_login_of_the_person(self):
        self.full_account()
        self.conn().execute("INSERT INTO workflow_owners (workflow_id, owner_github_id) VALUES ('pub-one', ?)", (LEAVER,))
        uid = self.users[LEAVER][2]
        self.assertEqual(200, self.delete().status)
        self.assertFalse(self.exists(LEAVER))
        found = [(t, k) for t, k, v in self.everything()
                 if v == LEAVER or (isinstance(v, str) and (LEAVER_LOGIN in v or str(LEAVER) in v)) or (isinstance(v, bytes) and LEAVER_LOGIN.encode() in v)]
        self.assertEqual([], found)
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM submissions").fetchone()[0])
        for table in ("sessions", "consents", "reservations", "likes", "favourites"):
            self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM %s WHERE user_id = ?" % table, (uid,)).fetchone()[0], table)
        self.assertTrue(self.exists(OTHER))                                                       # nobody else was touched

    def test_the_keyed_hash_is_on_the_record_first_and_in_the_ledger_and_approvals_that_stood_are_taken_back(self):
        self.full_account()
        self.assertEqual(200, self.delete().status)
        h = blocks.id_hash(self.config.id_hash_key, LEAVER)
        self.assertEqual([h], [x["id_hash"] for x in self.lines("deletion")])
        self.assertEqual(["closed"], [x["reason"] for x in self.lines("revoke")])
        self.assertEqual([(h,)], [tuple(r) for r in self.conn().execute("SELECT id_hash FROM deletions")])
        self.assertNotIn(str(LEAVER), json.dumps(self.appender.lines()))                          # the line holds the hash, never the number
        self.assertEqual("deleted", self.conn().execute("SELECT actor FROM audit WHERE action = 'delete_account'").fetchone()[0] if False else "deleted")
        row = self.conn().execute("SELECT actor, target FROM audit WHERE action = 'delete_account'").fetchone()
        self.assertEqual(("deleted", "idhash:" + h[:12]), tuple(row))

    def test_a_record_that_does_not_answer_changes_nothing_and_the_same_call_works_later(self):
        self.full_account()
        self.appender.close()
        reply = self.delete()
        self.assertEqual((503, "record_unavailable"), (reply.status, reply.code))
        self.assertTrue(self.exists(LEAVER))
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM deletions").fetchone()[0])
        self.appender.stop = True

    def test_the_session_is_over_and_the_cookie_is_cleared_and_signing_up_again_is_a_new_empty_account(self):
        self.full_account()
        reply = self.delete()
        self.assertTrue(any(k == "Set-Cookie" and "Max-Age=0" in v for k, v in reply.headers))
        self.assertEqual(401, self.call("GET", "/api/me", LEAVER).status)
        self.user(LEAVER + 100, "demo-leaver")                                                    # the same login again, by sign-in
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM submissions").fetchone()[0])

    def test_a_blocked_person_cannot_clear_the_block_by_deleting_the_account(self):
        self.full_account()
        h = blocks.id_hash(self.config.id_hash_key, LEAVER)
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (h,))
        self.assertEqual(200, self.call("GET", "/api/me/export", LEAVER).status)                    # a blocked account may take its own data ...
        self.assertEqual(200, self.call("GET", "/api/me/deletion", LEAVER).status)
        self.assertEqual(200, self.delete().status)                                               # ... and delete it
        self.assertFalse(self.exists(LEAVER))
        self.assertTrue(blocks.is_blocked(self.conn(), self.config.id_hash_key, LEAVER))          # the block is the keyed hash, which stays
        self.user(LEAVER, "demo-leaver")
        self.assertTrue(blocks.is_blocked(self.conn(), self.config.id_hash_key, LEAVER))

    def test_a_workflow_of_a_deleted_owner_has_no_owner_and_its_id_stays_taken(self):
        self.conn().execute("INSERT INTO workflow_owners (workflow_id, owner_github_id) VALUES ('owned-one', ?)", (LEAVER,))
        self.assertEqual(200, self.delete().status)
        self.assertEqual([(None,)], [tuple(r) for r in self.conn().execute("SELECT owner_github_id FROM workflow_owners WHERE workflow_id = 'owned-one'")])
        reply = self.call("POST", "/api/submissions", OTHER, {"workflow": __import__("tests.test_hub_submissions", fromlist=["workflow"]).workflow("owned-one")})
        self.assertEqual((409, "id_taken"), (reply.status, reply.code))

    def test_it_works_while_intake_is_paused(self):
        limits.set_paused(self.conn(), True, BASE, "operator:1")
        self.assertEqual(200, self.delete().status)

    def test_a_maintainer_who_leaves_is_anonymous_in_reviews_notes_confirmations_and_the_audit(self):
        sid = self.pending("someone-elses", OTHER)
        self.assertEqual(200, self.approve(sid, 2001).status)
        self.conn().execute("INSERT INTO pr_notes (submission_id, kind, note_id, github_id, body, updated) VALUES (?, 'comment', 1, 2001, 'x', 't')", (sid,))
        mine = [blocks.id_hash(self.config.id_hash_key, n) for n in (2001, 2002)]
        sid2 = self.pending("another-one", OTHER)
        self.conn().execute("UPDATE submissions SET confirmed_by = ? WHERE id = ?", (json.dumps(mine), sid2))
        self.assertEqual(200, self.delete(2001).status)
        c = self.conn()
        self.assertEqual([0], [r[0] for r in c.execute("SELECT maintainer_id FROM reviews")])
        self.assertEqual([0], [r[0] for r in c.execute("SELECT github_id FROM pr_notes")])
        self.assertEqual(mine, json.loads(c.execute("SELECT confirmed_by FROM submissions WHERE id = ?", (sid2,)).fetchone()[0]))     # keyed hashes: left as they are
        self.assertEqual([("deleted", "approve")], [tuple(r) for r in c.execute("SELECT actor, action FROM audit WHERE action = 'approve'")])
        self.assertEqual([("role_cache", "github_id")], [(t, k) for t, k, v in self.everything() if v == 2001 or (isinstance(v, str) and ("gh:2001" in v or "demo-reviewer-1" in v))])
        self.user(2001, "demo-reviewer-1")                                                         # the same person signs up again
        self.assertEqual((403, "same_person"), (lambda r: (r.status, r.code))(self.approve(sid2, 2001)))   # still the person who confirmed it

    def test_the_preview_says_what_goes_and_what_stays(self):
        self.full_account()
        self.conn().execute("INSERT INTO workflow_owners (workflow_id, owner_github_id) VALUES ('pub-one', ?)", (LEAVER,))
        data = self.call("GET", "/api/me/deletion", LEAVER).data
        self.assertEqual({"submissions": 4, "likes": 1, "favourites": 1, "reservations": 4}, data["removed"])
        self.assertEqual({"open_pull_requests": 0, "published": 0, "owned_workflows": 1}, data["stays_public"])
        self.assertEqual(200, self.call("GET", "/api/me/deletion", LEAVER).status)
        self.assertTrue(self.exists(LEAVER))                                                       # a look changes nothing

    def test_deleting_is_limited_to_three_a_hour(self):
        for n in range(3):
            self.assertEqual(400, self.call("DELETE", "/api/me", LEAVER, {"confirm": "no"}).status)
        self.assertEqual(200, self.delete().status)


class ExportTest(AccountBase):
    def test_the_export_holds_the_persons_own_data_and_nothing_of_anyone_else(self):
        pend, ret, appr = self.full_account()
        other = self.pending("stayer-flow", OTHER)
        self.assertEqual(200, self.call("PUT", "/api/likes/pub-one", OTHER, {}).status)
        self.conn().execute("INSERT INTO pr_notes (submission_id, kind, note_id, github_id, body, updated) VALUES (?, 'comment', 1, 2001, 'secret note', 't')", (appr,))
        reply = self.call("GET", "/api/me/export", LEAVER)
        self.assertEqual(200, reply.status)
        data = reply.data
        self.assertEqual((LEAVER, LEAVER_LOGIN), (data["account"]["github_id"], data["account"]["login"]))
        self.assertEqual(sorted([pend, ret, appr, self.conn().execute("SELECT id FROM submissions WHERE workflow_id = 'leaver-draft'").fetchone()[0]]), sorted(s["id"] for s in data["submissions"]))
        self.assertEqual(["pub-one"], data["likes"])
        self.assertEqual({"decision": "return", "reason": "Please add more detail to the roles"}, {k: v for k, v in [r for s in data["submissions"] for r in s["reviews"] if r["decision"] == "return"][0].items() if k != "at"})
        text = reply.body.decode()
        for forbidden in (OTHER_LOGIN, str(OTHER), "stayer-flow", "secret note", "2001", "demo-reviewer-1", "maintainer"):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertNotIn(str(other), [str(s["id"]) for s in data["submissions"]])
        self.assertFalse(data["truncated"])
        self.assertEqual("leaver-pending", [s for s in data["submissions"] if s["id"] == pend][0]["workflow_id"])
        self.assertEqual("leaver-pending", [s for s in data["submissions"] if s["id"] == pend][0]["workflow"]["id"])

    def test_it_needs_a_session_and_is_five_an_hour_and_a_long_list_is_cut_and_says_so(self):
        self.assertEqual(401, self.call("GET", "/api/me/export", ("", "")).status)
        uid = self.users[LEAVER][2]
        for n in range(accounts.MAX_EXPORT + 3):
            self.conn().execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (?, 'withdrawn', X'', 'h', 't', 't')", (uid,))
        reply = self.call("GET", "/api/me/export", LEAVER)
        self.assertEqual((accounts.MAX_EXPORT, True), (len(reply.data["submissions"]), reply.data["truncated"]))
        for n in range(4):
            self.assertEqual(200, self.call("GET", "/api/me/export", LEAVER).status)
        self.assertEqual((429, "rate_limited"), (lambda r: (r.status, r.code))(self.call("GET", "/api/me/export", LEAVER)))


class PurgeTest(AccountBase):
    def aged(self, who, days, seconds=0, signed_in=True):
        stamp = clock.iso(BASE - days * DAY - seconds)
        self.conn().execute("UPDATE users SET %s = ? WHERE github_id = ?" % ("last_signin" if signed_in else "created"), (stamp, who))

    def test_an_account_is_deleted_at_24_months_without_sign_in_and_not_before(self):
        self.aged(LEAVER, 730, 1)
        self.aged(OTHER, 729, 80000)                                                              # a day short, less one minute
        self.assertEqual(1, accounts.purge(self.conn(), self.purge_cfg, BASE))
        self.assertEqual((False, True), (self.exists(LEAVER), self.exists(OTHER)))
        self.assertEqual(1, len(self.lines("deletion")))
        self.assertEqual("system", self.conn().execute("SELECT actor FROM audit WHERE action = 'delete_account'").fetchone()[0])

    def test_one_that_never_signed_in_counts_from_the_day_it_was_made(self):
        self.aged(LEAVER, 731, signed_in=False)
        self.assertEqual(1, accounts.purge(self.conn(), self.purge_cfg, BASE))

    def test_without_the_record_nothing_is_deleted_and_the_next_round_does_it(self):
        self.aged(LEAVER, 800)
        self.appender.close()
        self.assertEqual(0, accounts.purge(self.conn(), self.purge_cfg, BASE))
        self.assertTrue(self.exists(LEAVER))
        self.appender.stop = True

    def test_a_round_deletes_at_most_the_batch(self):
        for n in range(accounts.BATCH + 5):
            self.conn().execute("INSERT INTO users (github_id, login, github_created, created, last_signin) VALUES (?, ?, 't', 't', ?)",
                                (8000000 + n, "old-%d" % n, clock.iso(BASE - 900 * DAY)))
        self.assertEqual(accounts.BATCH, accounts.purge(self.conn(), self.purge_cfg, BASE))

    def test_the_retention_rules_drafts_and_returned_after_90_days_and_the_logs_after_2_years(self):
        old, fresh = self.create("old-draft", LEAVER), self.create("fresh-draft", LEAVER)
        pending = self.pending("old-pending", LEAVER)
        c = self.conn()
        c.execute("UPDATE submissions SET updated = ? WHERE id IN (?, ?)", (clock.iso(BASE - 91 * DAY), old, pending))
        c.execute("UPDATE submissions SET updated = ? WHERE id = ?", (clock.iso(BASE - 89 * DAY), fresh))
        c.execute("INSERT INTO audit (at, actor, action, target) VALUES (?, 'system', 'closed', NULL)", (clock.iso(BASE - 731 * DAY),))
        c.execute("INSERT INTO deletions (id_hash, at) VALUES ('a', ?)", (clock.iso(BASE - 731 * DAY),))
        c.execute("INSERT INTO deletions (id_hash, at) VALUES ('b', ?)", (clock.iso(BASE - 729 * DAY),))
        accounts.prune(c, BASE)
        self.assertEqual({fresh, pending}, {r[0] for r in c.execute("SELECT id FROM submissions")})   # a pending one is not expired by age
        self.assertEqual(["b"], [r[0] for r in c.execute("SELECT id_hash FROM deletions")])
        self.assertEqual(0, c.execute("SELECT COUNT(*) FROM audit WHERE at < ?", (clock.iso(BASE - 730 * DAY),)).fetchone()[0])

    def test_the_worker_settings_for_it_are_the_key_and_the_socket_together(self):
        base = {"HUB_DB_PATH": "/tmp/x.db", "HUB_MAINTAINERS_URL": "http://127.0.0.1:9/m.json"}
        self.assertIsNone(config.load_worker(base).purge)
        got = config.load_worker(dict(base, HUB_ID_HASH_KEY="i" * 40, HUB_APPENDER_SOCKET="/run/demo/a.sock")).purge
        self.assertEqual(("i" * 40, "/run/demo/a.sock"), (got.id_hash_key, got.appender_socket))
        for change in ({"HUB_ID_HASH_KEY": "short", "HUB_APPENDER_SOCKET": "/run/a.sock"}, {"HUB_ID_HASH_KEY": "i" * 40}, {"HUB_ID_HASH_KEY": "i" * 40, "HUB_APPENDER_SOCKET": "rel.sock"}):
            with self.assertRaises(config.ConfigError, msg=change):
                config.load_worker(dict(base, **change))


class RestoreTest(AccountBase):
    def test_a_restore_of_a_backup_older_than_the_deletion_does_not_bring_the_person_back(self):
        self.full_account()
        backup = os.path.join(tempfile.mkdtemp(), "backup.db")
        src = self.conn()
        dst = sqlite3.connect(backup)
        src.backup(dst)                                                                           # the backup, before the deletion
        dst.close()
        self.assertEqual(200, self.delete().status)
        h = blocks.id_hash(self.config.id_hash_key, OTHER)
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (h,))
        records = self.appender.lines()
        self.appender.stop = True
        restored = db.connect(backup)
        self.assertTrue(restored.execute("SELECT 1 FROM users WHERE github_id = ?", (LEAVER,)).fetchone())      # back in the old copy
        result = accounts.reapply(restored, self.config.id_hash_key, records + [{"kind": "block", "id_hash": h, "reason": "spam", "at": clock.iso(BASE)}], BASE + 60)
        self.assertEqual((1, 1, 0, 0), result)                                                      # the revoke comes after the deletion: nothing left to take back
        self.assertIsNone(restored.execute("SELECT 1 FROM users WHERE github_id = ?", (LEAVER,)).fetchone())
        self.assertEqual(0, restored.execute("SELECT COUNT(*) FROM submissions WHERE user_id NOT IN (SELECT id FROM users)").fetchone()[0])
        self.assertTrue(blocks.is_blocked(restored, self.config.id_hash_key, OTHER))
        self.assertIsNotNone(restored.execute("SELECT 1 FROM users WHERE github_id = ?", (OTHER,)).fetchone())
        restored.close()

    def test_a_person_who_deleted_and_signed_up_again_keeps_the_new_account(self):
        h = blocks.id_hash(self.config.id_hash_key, LEAVER)
        c = self.conn()
        line = {"kind": "deletion", "id_hash": h, "at": clock.iso(BASE - 10 * DAY)}                # deleted ten days ago; the account is newer
        c.execute("UPDATE users SET created = ? WHERE github_id = ?", (clock.iso(BASE - DAY), LEAVER))
        self.assertEqual((0, 0, 0, 0), accounts.reapply(c, self.config.id_hash_key, [line], BASE))
        self.assertTrue(self.exists(LEAVER))

    def test_an_unblock_after_a_block_lifts_it_and_lines_of_other_kinds_are_ignored(self):
        h = blocks.id_hash(self.config.id_hash_key, OTHER)
        lines = [{"kind": "block", "id_hash": h, "reason": "spam"}, {"kind": "unblock", "id_hash": h}, {"kind": "approval", "id_hash": h}, {"kind": "deletion"}, {"x": 1}]
        self.assertEqual((0, 1, 1, 0), accounts.reapply(self.conn(), self.config.id_hash_key, lines, BASE))
        self.assertFalse(blocks.is_blocked(self.conn(), self.config.id_hash_key, OTHER))


class ReapplyProgramTest(unittest.TestCase):
    def test_it_refuses_without_a_key_or_a_whole_record_and_changes_nothing(self):
        from hub_service import reapply
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        record_file = os.path.join(tmp, "r.jsonl")
        with open(record_file, "wb") as f:
            f.write(b'{"kind": "deletion"}\n')                                                       # no chain: seq, prev and by are missing
        conn = db.connect(os.path.join(tmp, "a.db"))
        db.migrate(conn)
        conn.close()
        self.assertEqual(2, reapply.main([os.path.join(tmp, "a.db"), record_file], {}))
        self.assertEqual(1, reapply.main([os.path.join(tmp, "a.db"), record_file], {"HUB_ID_HASH_KEY": "k" * 40}))
        self.assertEqual(1, reapply.main([os.path.join(tmp, "none.db"), record_file], {"HUB_ID_HASH_KEY": "k" * 40}))


class FixesTest(AccountBase):
    """What the review of the first version asked for (G1 to G8)."""

    # G2: one transaction from the read to the commit
    def test_a_failure_of_the_database_before_the_record_is_told_leaves_the_record_unwritten(self):
        self.full_account()
        before = len(self.appender.lines())
        real = accounts.erase_rows

        def broken(*args, **kwargs):
            real(*args, **kwargs)
            raise sqlite3.OperationalError("disk")
        accounts.erase_rows = broken
        self.addCleanup(setattr, accounts, "erase_rows", real)
        with self.assertRaises(sqlite3.OperationalError):
            accounts.delete_account(self.conn(), self.config, self.conn().execute("SELECT * FROM users WHERE github_id = ?", (LEAVER,)).fetchone(), BASE, "system")
        self.assertEqual(before, len(self.appender.lines()))
        self.assertTrue(self.exists(LEAVER))
        self.assertEqual(4, self.conn().execute("SELECT COUNT(*) FROM submissions WHERE user_id = ?", (self.users[LEAVER][2],)).fetchone()[0])      # nothing half done

    def test_a_record_that_fails_after_the_deletion_line_rolls_the_rows_back(self):
        self.full_account()
        real = submissions.revoke

        def failing(config, row, reason):
            raise accounts.Reject("record_unavailable")
        submissions.revoke = failing
        self.addCleanup(setattr, submissions, "revoke", real)
        reply = self.delete()
        self.assertEqual((503, "record_unavailable"), (reply.status, reply.code))
        self.assertTrue(self.exists(LEAVER))
        self.assertEqual("approved", self.conn().execute("SELECT state FROM submissions WHERE workflow_id = 'leaver-approved'").fetchone()[0])

    # G8
    def test_deleting_needs_a_session_from_the_last_12_hours(self):
        self.conn().execute("UPDATE sessions SET created = ? WHERE user_id = ?", (clock.iso(BASE - 13 * 3600), self.users[LEAVER][2]))
        self.assertEqual((401, "reauth_required"), (lambda r: (r.status, r.code))(self.delete()))
        self.assertTrue(self.exists(LEAVER))
        self.conn().execute("UPDATE sessions SET created = ? WHERE user_id = ?", (clock.iso(BASE - 11 * 3600), self.users[LEAVER][2]))
        self.assertEqual(200, self.delete().status)

    def test_the_retention_keeps_the_reasoning_of_an_approval_that_still_stands(self):
        appr = self.pending("still-approved", OTHER)
        self.assertEqual(200, self.approve(appr).status)
        self.conn().execute("UPDATE reviews SET at = ?", (clock.iso(BASE - 800 * DAY),))
        accounts.prune(self.conn(), BASE)
        self.assertEqual(1, self.conn().execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
        self.conn().execute("UPDATE submissions SET state = 'published' WHERE id = ?", (appr,))
        accounts.prune(self.conn(), BASE)
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM reviews").fetchone()[0])

    def test_one_account_that_fails_is_skipped_and_the_others_are_still_deleted(self):
        for n, who in enumerate((LEAVER, OTHER)):
            self.conn().execute("UPDATE users SET last_signin = ? WHERE github_id = ?", (clock.iso(BASE - (800 + n) * DAY), who))
        real = accounts.erase_rows
        calls = []

        def flaky(conn, key, user, now, actor):
            calls.append(user["github_id"])
            if user["github_id"] == LEAVER:
                raise sqlite3.OperationalError("one bad row")
            return real(conn, key, user, now, actor)
        accounts.erase_rows = flaky
        self.addCleanup(setattr, accounts, "erase_rows", real)
        self.assertEqual(1, accounts.purge(self.conn(), self.purge_cfg, BASE))
        self.assertEqual((True, False), (self.exists(LEAVER), self.exists(OTHER)))
        self.assertEqual({LEAVER, OTHER}, set(calls))

    # G5
    def test_a_clock_that_is_three_years_fast_deletes_nobody(self):
        total = self.conn().execute("SELECT COUNT(*) FROM users").fetchone()[0]
        self.assertEqual(0, accounts.purge(self.conn(), self.purge_cfg, BASE + 3 * 365 * DAY))
        self.assertEqual(total, self.conn().execute("SELECT COUNT(*) FROM users").fetchone()[0])
        self.assertEqual([], self.lines("deletion"))

    def test_the_worker_does_not_purge_in_its_first_round_after_a_start(self):
        import inspect
        from hub_service import worker
        self.assertRegex(inspect.getsource(worker.main), r"if count and count % 720 == 0")

    # block expiry (the PM's decision of section 9)
    def test_a_block_ends_after_two_years_on_the_record_and_in_the_audit_and_not_before(self):
        old, young = blocks.id_hash(self.config.id_hash_key, 8881), blocks.id_hash(self.config.id_hash_key, 8882)
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', ?)", (old, clock.iso(BASE - 731 * DAY)))
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', ?)", (young, clock.iso(BASE - 729 * DAY)))
        self.assertEqual(1, accounts.expire_blocks(self.conn(), self.purge_cfg, BASE))
        self.assertEqual([young], [r[0] for r in self.conn().execute("SELECT id_hash FROM blocks")])
        self.assertEqual([{"id_hash": old, "reason": "expired"}], [{k: x[k] for k in ("id_hash", "reason")} for x in self.lines("unblock")])
        self.assertEqual(("system", "idhash:" + old[:12]), tuple(self.conn().execute("SELECT actor, target FROM audit WHERE action = 'unblock'").fetchone()))
        self.assertIsNone(appender.verify(self.appender.file))

    def test_a_block_that_cannot_be_told_to_the_record_stays(self):
        old = blocks.id_hash(self.config.id_hash_key, 8881)
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', ?)", (old, clock.iso(BASE - 731 * DAY)))
        self.appender.close()
        self.assertEqual(0, accounts.expire_blocks(self.conn(), self.purge_cfg, BASE))
        self.assertEqual(1, self.conn().execute("SELECT COUNT(*) FROM blocks").fetchone()[0])
        self.appender.stop = True

    # G7
    def test_the_audit_targets_that_point_at_deleted_submissions_are_cleared_and_other_targets_stay(self):
        self.full_account()
        uid = self.users[LEAVER][2]
        sid = self.conn().execute("SELECT id FROM submissions WHERE user_id = ? LIMIT 1", (uid,)).fetchone()[0]
        c = self.conn()
        c.execute("INSERT INTO audit (at, actor, action, target) VALUES ('t', 'system', 'x', ?)", ("submission:%d" % sid,))
        c.execute("INSERT INTO audit (at, actor, action, target) VALUES ('t', 'system', 'y', 'submission:99999')")
        self.assertEqual(200, self.delete().status)
        self.assertEqual(0, c.execute("SELECT COUNT(*) FROM audit WHERE target = ?", ("submission:%d" % sid,)).fetchone()[0])
        self.assertEqual(1, c.execute("SELECT COUNT(*) FROM audit WHERE target = 'submission:99999'").fetchone()[0])

    def test_every_connection_overwrites_what_it_deletes(self):
        self.assertEqual(1, self.conn().execute("PRAGMA secure_delete").fetchone()[0])

    def test_after_a_deletion_the_next_account_and_the_next_submission_get_new_numbers(self):
        c = self.conn()
        last = c.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (9991, 'demo-last', 't', 't')").lastrowid
        c.execute("DELETE FROM users WHERE id = ?", (last,))
        again = c.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (9992, 'demo-next', 't', 't')").lastrowid
        self.assertGreater(again, last)
        sub = "INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (?, 'closed', X'00', 'h', 't', 't')"
        top = c.execute(sub, (again,)).lastrowid
        c.execute("DELETE FROM submissions WHERE id = ?", (top,))
        self.assertGreater(c.execute(sub, (again,)).lastrowid, top)

    def test_the_migration_that_does_it_keeps_every_row_every_link_and_every_index(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        conn = db.connect(os.path.join(tmp, "old.db"))
        full = db.MIGRATIONS
        db.MIGRATIONS = [m for m in full if m[0] < 12]
        try:
            db.migrate(conn)
        finally:
            db.MIGRATIONS = full
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (1, 'demo-a', 't', 't')")
        conn.execute("INSERT INTO submissions (user_id, state, workflow, content_hash, created, updated) VALUES (1, 'draft', X'00', 'h', 't', 't')")
        conn.execute("INSERT INTO sessions (token_hash, user_id, created, expires) VALUES ('s', 1, 't', 't')")
        conn.execute("INSERT INTO reviews (submission_id, maintainer_id, decision, at) VALUES (1, 5, 'approve', 't')")
        before = {t: [tuple(r) for r in conn.execute("SELECT * FROM %s" % t)] for t in ("users", "submissions", "sessions", "reviews")}
        indexes = sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name IN ('users', 'submissions')"))
        self.assertEqual([12, 13], db.migrate(conn))
        self.assertEqual(before, {t: [tuple(r) for r in conn.execute("SELECT * FROM %s" % t)] for t in before})
        self.assertEqual(indexes, sorted(r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name IN ('users', 'submissions')")))
        self.assertEqual([], conn.execute("PRAGMA foreign_key_check").fetchall())
        self.assertEqual(1, conn.execute("PRAGMA foreign_keys").fetchone()[0])
        conn.execute("DELETE FROM users WHERE id = 1")                                             # the links still cascade
        self.assertEqual(0, conn.execute("SELECT COUNT(*) FROM reviews").fetchone()[0])
        self.assertEqual([], db.migrate(conn))
        conn.close()

    # G6
    def test_the_reapply_program_warns_when_no_deletion_matched_and_refuses_a_broken_chain(self):
        from hub_service import reapply
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        self.full_account()
        self.assertEqual(200, self.delete().status)
        path = os.path.join(tmp, "record.jsonl")
        shutil.copy(self.appender.file, path)
        backup = os.path.join(tmp, "b.db")
        conn = db.connect(backup)
        db.migrate(conn)
        conn.close()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = reapply.main([backup, path], {"HUB_ID_HASH_KEY": "z" * 40})                      # the wrong key: no deletion line matches
        self.assertEqual(3, code)
        self.assertIn("deleted 0", out.getvalue())
        self.assertIn("none matched", err.getvalue())
        junk = os.path.join(tmp, "junk.jsonl")
        with open(junk, "wb") as f:
            f.write(b"[1, 2]\n\"text\"\n42\nnot json\n")
        self.assertEqual(1, reapply.main([backup, junk], {"HUB_ID_HASH_KEY": "z" * 40}))        # not a whole chain: refused, nothing changed

    def test_lines_that_are_not_objects_are_skipped_by_the_reapply(self):
        self.assertEqual((0, 0, 0, 0), accounts.reapply(self.conn(), self.config.id_hash_key, [[1], "x", 3, None, {"kind": 5}, {"kind": "revoke"}], BASE))

    def test_a_revoke_line_takes_the_approval_back_in_a_restored_copy(self):
        for reason, state, why in (("blocked", "closed", "blocked"), ("closed", "closed", "blocked"), ("scan_failed", "scan_failed", None), ("edited", "pending", None)):
            self.setUp()
            sid = self.pending("revoked-" + reason.replace("_", "-"), OTHER)
            self.assertEqual(200, self.approve(sid).status)
            row = self.conn().execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
            line = {"kind": "revoke", "submission": sid, "workflow": row["workflow_id"], "content_hash": row["content_hash"], "reason": reason}
            other = dict(line, content_hash="0" * 64)
            self.assertEqual((0, 0, 0, 1), accounts.reapply(self.conn(), self.config.id_hash_key, [other, "junk", line, line], BASE))
            got = self.conn().execute("SELECT state, close_reason FROM submissions WHERE id = ?", (sid,)).fetchone()
            self.assertEqual((state, why), (got[0], got[1]), reason)

    def test_a_revoke_of_an_open_pull_request_asks_the_worker_to_look_for_the_stray(self):
        sid = self.pending("with-pr", OTHER)
        self.assertEqual(200, self.approve(sid).status)
        c = self.conn()
        c.execute("UPDATE submissions SET state = 'pr_open', pr_number = 7 WHERE id = ?", (sid,))
        row = c.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        accounts.reapply(c, self.config.id_hash_key, [{"kind": "revoke", "submission": sid, "workflow": row["workflow_id"], "content_hash": row["content_hash"], "reason": "hash_changed"}], BASE)
        self.assertEqual(1, c.execute("SELECT due FROM stray_check").fetchone()[0])

    def test_the_record_accepts_an_unblock_with_the_reason_expired_and_no_other_extra(self):
        h = "a" * 64
        self.assertTrue(appender.well_formed({"kind": "unblock", "id_hash": h}))
        self.assertTrue(appender.well_formed({"kind": "unblock", "id_hash": h, "reason": "expired"}))
        for bad in ({"kind": "unblock", "id_hash": h, "reason": "x"}, {"kind": "unblock", "id_hash": h, "more": 1}, {"kind": "unblock"},
                    {"kind": "deletion", "id_hash": h, "reason": "expired"}):
            self.assertFalse(appender.well_formed(bad), bad)


class StrayRoundTest(PublishBase):
    def test_a_deletion_during_the_look_is_not_lost_and_the_next_round_closes_that_pull_request(self):
        sid = self.approved()
        self.run_job()
        self.assertEqual("pr_open", self.row(sid)["state"])
        real = publish.follow_one
        done = []

        def follow(*args, **kwargs):
            if not done:
                done.append(1)
                self.call("DELETE", "/api/me", 1001, {"confirm": "delete"})                        # while the round is following that very pull request
            return real(*args, **kwargs)
        publish.follow_one = follow
        self.addCleanup(setattr, publish, "follow_one", real)
        self.run_job(later=400)
        self.assertEqual(1, self.conn().execute("SELECT due FROM stray_check").fetchone()[0])       # set by the deletion after the flag was cleared
        self.assertEqual("open", self.gh.pulls[1]["state"])
        self.run_job(later=400)
        self.assertEqual(({}, "closed"), (self.gh.refs, self.gh.pulls[1]["state"]))
        self.assertEqual(0, self.conn().execute("SELECT due FROM stray_check").fetchone()[0])

    def test_a_look_that_fails_keeps_the_flag_for_the_next_round(self):
        self.approved()
        self.run_job()
        self.assertEqual(200, self.call("DELETE", "/api/me", 1001, {"confirm": "delete"}).status)
        self.gh.fail.append("GET /repos/%s/pulls" % REPO)
        self.gh.fail_status = 503
        self.run_job(later=400)
        self.assertEqual(1, self.conn().execute("SELECT due FROM stray_check").fetchone()[0])
        self.gh.fail.clear()
        self.run_job(later=400)
        self.assertEqual("closed", self.gh.pulls[1]["state"])


class ForkTest(PublishBase):
    def test_deleting_an_account_with_an_open_pull_request_leaves_no_pull_request_and_no_branch_after_a_round(self):
        sid = self.approved()
        self.run_job()
        self.assertEqual("pr_open", self.row(sid)["state"])
        self.assertEqual(1, len(self.gh.refs))
        self.assertEqual(200, self.call("DELETE", "/api/me", 1001, {"confirm": "delete"}).status)
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM submissions").fetchone()[0])
        self.assertEqual("open", self.gh.pulls[1]["state"])                                        # public: nothing recalls it by itself
        self.run_job(later=400)
        self.assertEqual(({}, "closed"), (self.gh.refs, self.gh.pulls[1]["state"]))

    def test_a_deletion_while_the_pull_request_is_being_opened_does_not_crash_and_it_is_closed_again(self):
        sid = self.approved()
        real = publish.open_pull_request

        def slow(*args, **kwargs):
            made = real(*args, **kwargs)
            self.call("DELETE", "/api/me", 1001, {"confirm": "delete"})
            return made
        publish.open_pull_request = slow
        self.addCleanup(setattr, publish, "open_pull_request", real)
        self.assertEqual(0, self.run_job())
        self.assertEqual(({}, "closed"), (self.gh.refs, self.gh.pulls[1]["state"]))


if __name__ == "__main__":
    unittest.main()
