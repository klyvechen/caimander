"""A blocked person's session (SPEC 16.20): their own data and nothing else; and the consent at sign-in. Fake data only."""
import re
import unittest

from hub_service import app, auth, blocks, clock, db, routes, submissions
from tests.test_hub_limits import LimitBase, person, BASE as LBASE
from tests.test_hub_review import ReviewBase
from tests.test_hub_submissions import BASE, DAY

ALLOWED = {("GET", "/api/me/export"), ("GET", "/api/me/deletion"), ("DELETE", "/api/me"), ("POST", "/api/logout"), ("POST", "/api/logout-all"),
           ("POST", "/api/consent")}


class RestrictedTest(ReviewBase):
    def setUp(self):
        super().setUp()
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 5001),))

    def test_every_other_route_gives_the_one_answer_403_account_refused(self):
        table = {**{("GET", "/api/health"): None}, **routes.ROUTES}
        seen = 0
        for (method, template), route in sorted(table.items()):
            if route is None or route.protected is False or (method, template) in ALLOWED:
                continue
            path = re.sub(r"\{[a-z_]+\}", "x1", template)
            reply = self.call(method, path, 5001, {} if method != "GET" else None)
            self.assertEqual((403, "account_refused"), (reply.status, reply.code), (method, template))
            seen += 1
        self.assertGreater(seen, 15)                                                             # the loop really saw the routes

    def test_the_routes_of_the_persons_own_data_work_and_are_not_special_for_anybody_else(self):
        self.assertEqual(200, self.call("GET", "/api/me/export", 5001).status)
        self.assertEqual(200, self.call("GET", "/api/me/deletion", 5001).status)
        self.assertEqual(200, self.call("POST", "/api/consent", 5001, {"notice_version": submissions.NOTICE_VERSION}).status)
        self.assertEqual(200, self.call("POST", "/api/logout-all", 5001, {}).status)
        self.assertEqual(401, self.call("GET", "/api/me/export", 5001).status)                    # signed out now

    def test_it_still_needs_the_token_and_the_origin_and_ends_after_12_hours(self):
        token, csrf = self.users[5001][:2]
        self.assertEqual("bad_csrf", self.call("POST", "/api/logout", (token, "wrong"), {}).code)
        self.conn().execute("UPDATE sessions SET created = ? WHERE user_id = ?", (clock.iso(BASE - 13 * 3600), self.users[5001][2]))
        self.assertEqual((401, "reauth_required"), (lambda r: (r.status, r.code))(self.call("GET", "/api/me/export", 5001)))

    def test_deleting_works_for_a_blocked_person_and_the_block_stays(self):
        self.assertEqual(200, self.call("DELETE", "/api/me", 5001, {"confirm": "delete"}).status)
        self.assertTrue(blocks.is_blocked(self.conn(), self.config.id_hash_key, 5001))

    def test_a_maintainer_who_is_blocked_has_no_queue(self):
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 2002),))
        self.assertEqual("account_refused", self.call("GET", "/api/queue", 2002).code)


class SignInConsentTest(LimitBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, submissions, "NOTICE_VERSION", submissions.NOTICE_VERSION)

    def consents(self):
        return [tuple(r) for r in self.conn().execute("SELECT notice_version FROM consents ORDER BY rowid")]

    def test_the_first_sign_in_records_the_consent_to_the_current_notice_and_goes_home(self):
        token, reply = self.sign_in(person(1001, "demo-user"))
        self.assertEqual(("/",), tuple(reply.header("Location")))
        self.assertEqual([(submissions.NOTICE_VERSION,)], self.consents())
        self.sign_in(person(1001, "demo-user"))
        self.assertEqual(1, len(self.consents()))                                                # the same version again: nothing more

    def test_a_new_version_sends_the_person_to_the_notice_first_and_is_recorded_only_when_they_continue(self):
        token, _ = self.sign_in(person(1001, "demo-user"))
        submissions.NOTICE_VERSION = "2"
        token, reply = self.sign_in(person(1001, "demo-user"))
        self.assertEqual("/notice", reply.header("Location")[0])
        self.assertEqual([("1",)], self.consents())
        csrf = self.me(token).json["data"]["csrf_token"]
        self.assertEqual("notice_required", self.post("/api/consent", token, csrf, body=b'{"notice_version": "1"}').json["error"]["code"])
        self.assertEqual(200, self.post("/api/consent", token, csrf, body=b'{"notice_version": "2"}').status)
        self.assertEqual(200, self.post("/api/consent", token, csrf, body=b'{"notice_version": "2"}').status)        # again: still one row
        self.assertEqual([("1",), ("2",)], self.consents())

    def test_a_blocked_person_signs_in_to_the_account_page_and_the_consent_is_kept_the_same_way(self):
        self.user(1001, "demo-user")
        blocks.block(self.conn(), self.config, 1001, "spam", self.now[0], "admin:1")
        token, reply = self.sign_in(person(1001, "demo-user"))
        self.assertEqual("/account", reply.header("Location")[0])
        self.assertEqual(1, len([r for r in self.rows("sessions")]))
        submissions.NOTICE_VERSION = "2"
        _, again = self.sign_in(person(1001, "demo-user"))
        self.assertEqual("/notice", again.header("Location")[0])


if __name__ == "__main__":
    unittest.main()
