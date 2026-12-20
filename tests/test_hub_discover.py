"""Likes, favourites and search of the hub service (SPEC 16.18) on the real routes. Fake data only."""
import json
import os
import tempfile
import unittest

from hub_service import clock, config, discover, limits, worker
from tests.test_hub_submissions import BASE, SubBase, workflow


def titled(wid, en, zh="晨會小隊", summary="Plans the day", **more):
    data = workflow(wid, **more)
    data["title"] = {"en": en, "zh": zh}
    data["summary"] = {"en": summary, "zh": "安排今天的工作"}
    return data


class DiscoverBase(SubBase):
    def setUp(self):
        super().setUp()
        self.user(1001, "demo-owner")
        self.user(1002, "demo-other")
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.put_files({"alpha-squad": titled("alpha-squad", "Zebra quartz harbour squad"),
                        "beta-desk": titled("beta-desk", "Granite wharf desk", zh="碼頭桌面", summary="Keeps the wharf tidy"),
                        "gamma-lab": titled("gamma-lab", "Marker <script>alert(1)</script> lab")})

    def put_files(self, items):
        for name, data in items.items():
            os.makedirs(os.path.join(self.dir.name, name), exist_ok=True)
            with open(os.path.join(self.dir.name, name, "workflow.json"), "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
        return discover.rebuild(self.conn(), self.dir.name, BASE)

    def find(self, q, who=1001):
        reply = self.call("GET", "/api/search", who, query="q=" + q if not q.startswith("q=") else q)
        return reply


def quote(text):
    from urllib.parse import quote as q
    return q(text, safe="")


class SearchTest(DiscoverBase):
    def ids(self, text, who=1001):
        reply = self.call("GET", "/api/search", who, query="q=" + quote(text))
        self.assertEqual(200, reply.status, (text, reply.body))
        return [r["id"] for r in reply.data["results"]]

    def test_words_are_found_in_titles_summaries_and_roles_in_both_languages_whatever_the_case(self):
        self.assertEqual(["alpha-squad"], self.ids("ZEBRA"))
        self.assertEqual(["alpha-squad"], self.ids("quartz harbour"))
        self.assertEqual(["beta-desk"], self.ids("tidy"))                       # the summary
        self.assertEqual(["beta-desk"], self.ids("碼頭"))                         # Chinese has no spaces: every character is a word
        self.assertEqual([], self.ids("nonexistentword"))

    def test_a_run_of_chinese_characters_is_one_phrase_in_order_and_full_width_forms_are_the_usual_ones(self):
        self.assertEqual(["beta-desk"], self.ids("碼頭"))
        self.assertEqual([], self.ids("頭碼"))                                                      # the same characters in another order
        self.assertEqual(["beta-desk"], self.ids("碼頭桌面"))
        self.assertEqual(["beta-desk"], self.ids("碼 頭"))                                          # words apart: any order, but all found
        self.assertEqual(["alpha-squad"], self.ids("ＺＥＢＲＡ"))                                    # full-width letters (NFKC)
        self.assertEqual(["alpha-squad"], self.ids("zebra\u3000quartz"))                           # an ideographic space cuts words
        self.assertEqual('"碼 頭"', discover.match_expression("碼頭"))
        self.assertEqual('"zebra" "碼 頭"', discover.match_expression("ZEBRA 碼頭"))

    def test_the_operators_of_the_index_match_only_as_plain_words(self):
        for text, expected in (("zebra OR nonexistent", []), ("zebra AND nonexistent", []), ("zebra NOT quartz", []), ("zeb*", []), ("zebra*", ["alpha-squad"]),
                               ("title:zebra", []), ("NEAR(zebra quartz)", []), ("NEAR(zebra quartz, 5)", []), ("^zebra", ["alpha-squad"]),
                               ("-zebra", ["alpha-squad"]), ("(zebra)", ["alpha-squad"]), ("{title summary}: zebra", []), ("\"zebra", ["alpha-squad"]),
                               ("zebra\"", ["alpha-squad"]), ("\"\"", []), ("'", []), ("--", []), ("a OR b OR c", []),
                               ("zebra + quartz", ["alpha-squad"]), ("*", []), ("title : zebra", []), ("workflow_id:alpha-squad", [])):
            self.now[0] += 4                                                        # under the 20 a minute
            self.assertEqual(expected, self.ids(text), text)

    def test_an_operator_word_alone_is_the_plain_word_in_any_case(self):
        for word in ("or", "and", "not", "near"):
            self.assertEqual(self.ids(word), self.ids(word.upper()), word)         # the same as the lower-case word, nothing special

    def test_a_query_that_is_missing_empty_too_long_or_has_a_control_character_is_one_fixed_error(self):
        for query in ("", "q=", "q=" + quote("   "), "q=" + "a" * 101, "q=a%00b", "q=a%0Ab", "q=a%C2%85b", "q=a&q=b"):
            reply = self.call("GET", "/api/search", 1001, query=query)
            self.assertEqual((400, "bad_query"), (reply.status, reply.code), query)
        self.assertEqual(200, self.call("GET", "/api/search", 1001, query="q=" + "a" * 100).status)
        self.assertEqual(200, self.call("GET", "/api/search", 1001, query="q=" + "+".join("w%d" % n for n in range(25))).status)       # only the first words count

    def test_results_hold_only_fixed_fields_and_text_comes_back_as_data_never_as_markup(self):
        reply = self.call("GET", "/api/search", 1001, query="q=marker")
        self.assertEqual([{"id": "gamma-lab", "title": {"en": "Marker <script>alert(1)</script> lab", "zh": "晨會小隊"}, "industry": reply.data["results"][0]["industry"],
                           "agents": reply.data["results"][0]["agents"]}], reply.data["results"])
        headers = dict(reply.headers)
        self.assertEqual("application/json", headers["Content-Type"])
        self.assertEqual("nosniff", headers["X-Content-Type-Options"])
        self.assertEqual("Marker <script>alert(1)</script> lab", json.loads(reply.body)["data"]["results"][0]["title"]["en"])      # a string of JSON, nothing else
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])

    def test_search_is_signed_in_only_and_20_a_minute_then_the_rate_code_and_the_window_passes(self):
        self.assertEqual(401, self.call("GET", "/api/search", ("", ""), query="q=zebra").status)
        for _ in range(20):
            self.assertEqual(200, self.call("GET", "/api/search", 1001, query="q=zebra").status)
        reply = self.call("GET", "/api/search", 1001, query="q=zebra")
        self.assertEqual((429, "rate_limited"), (reply.status, reply.code))
        self.assertEqual(200, self.call("GET", "/api/search", 1002, query="q=zebra").status)        # counted by account
        self.now[0] = BASE + 61
        self.relogin(1001)
        self.assertEqual(200, self.call("GET", "/api/search", 1001, query="q=zebra").status)

    def test_a_pending_or_draft_workflow_is_not_found_and_cannot_be_liked(self):
        self.create("quokka-draft", who=1002, title={"en": "Quokka corner", "zh": "矮袋鼠"})
        sid = self.create("quokka-wait", who=1002, title={"en": "Quokka waiting", "zh": "矮袋鼠"})
        self.assertEqual(200, self.submit(sid, 1002).status)
        self.assertEqual([], self.ids("quokka"))
        for name in ("quokka-draft", "quokka-wait"):
            self.assertEqual("not_found", self.call("PUT", "/api/likes/" + name, 1001, {}).code)

    def test_nothing_is_ordered_by_likes(self):
        self.put_files({"delta-zebra": titled("delta-zebra", "Zebra second squad")})
        before = self.ids("zebra")
        self.assertEqual(2, len(before))
        for who in (1001, 1002):
            self.assertEqual(200, self.call("PUT", "/api/likes/" + before[-1], who, {}).status)
        self.assertEqual(before, self.ids("zebra"))
        with open(os.path.join(os.path.dirname(discover.__file__), "discover.py"), encoding="utf-8") as f:
            source = f.read()
        self.assertNotRegex(source.lower().split("def search")[1].split("def _published")[0], r"likes|favourites")      # the search query does not look at them


class LikeTest(DiscoverBase):
    def test_like_and_favourite_a_published_workflow_idempotently_and_take_it_back(self):
        for kind in ("likes", "favourites"):
            self.assertEqual(200, self.call("PUT", "/api/%s/alpha-squad" % kind, 1001, {}).status)
            self.assertEqual(200, self.call("PUT", "/api/%s/alpha-squad" % kind, 1001, {}).status)
            self.assertEqual(200, self.call("PUT", "/api/%s/beta-desk" % kind, 1001, {}).status)
            self.assertEqual(["alpha-squad", "beta-desk"], self.call("GET", "/api/" + kind, 1001).data["workflows"])
            self.assertEqual([], self.call("GET", "/api/" + kind, 1002).data["workflows"])                    # each person sees their own
            self.assertEqual(200, self.call("DELETE", "/api/%s/alpha-squad" % kind, 1001, {}).status)
            self.assertEqual(200, self.call("DELETE", "/api/%s/alpha-squad" % kind, 1001, {}).status)
            self.assertEqual(["beta-desk"], self.call("GET", "/api/" + kind, 1001).data["workflows"])
        self.assertEqual(2, self.conn().execute("SELECT COUNT(*) FROM likes").fetchone()[0] + self.conn().execute("SELECT COUNT(*) FROM favourites").fetchone()[0])

    def test_an_id_that_is_not_published_or_not_an_id_is_refused_the_same_way(self):
        for name in ("no-such-workflow", "Alpha-Squad", "alpha_squad", "a" * 80, "%2e%2e", "alpha-squad%00"):
            reply = self.call("PUT", "/api/likes/" + name, 1001, {})
            self.assertIn(reply.status, (404,), name)
            self.assertEqual("not_found", reply.code, name)
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM likes").fetchone()[0])

    def test_no_table_holds_the_time_of_a_like_or_a_favourite(self):
        c = self.conn()
        for table in ("likes", "favourites"):
            self.assertEqual(["user_id", "workflow_id"], [r["name"] for r in c.execute("PRAGMA table_info(%s)" % table)])
        self.call("PUT", "/api/likes/alpha-squad", 1001, {})
        self.assertEqual([(self.uid(1001), "alpha-squad")], [tuple(r) for r in c.execute("SELECT * FROM likes")])

    def test_60_a_minute_for_likes_and_favourites_together_then_the_rate_code(self):
        for n in range(60):
            kind = "likes" if n % 2 else "favourites"
            self.assertEqual(200, self.call("PUT", "/api/%s/alpha-squad" % kind, 1001, {}).status, n)
        reply = self.call("PUT", "/api/likes/beta-desk", 1001, {})
        self.assertEqual((429, "rate_limited"), (reply.status, reply.code))
        self.assertEqual(200, self.call("PUT", "/api/likes/beta-desk", 1002, {}).status)

    def test_a_change_needs_the_origin_and_the_token_and_a_session(self):
        token, csrf = self.users[1001][:2]
        self.assertEqual(401, self.call("PUT", "/api/likes/alpha-squad", ("", ""), {}).status)
        self.assertEqual("bad_csrf", self.call("PUT", "/api/likes/alpha-squad", (token, "wrong"), {}).code)

    def test_reading_search_and_likes_keep_working_while_intake_is_paused(self):
        limits.set_paused(self.conn(), True, BASE, "operator:1")
        self.assertEqual("intake_paused", self.call("POST", "/api/submissions", 1001, {"workflow": workflow("x-one")}).code)
        self.assertEqual(200, self.call("GET", "/api/search", 1001, query="q=zebra").status)
        self.assertEqual(200, self.call("PUT", "/api/likes/alpha-squad", 1001, {}).status)
        self.assertEqual(200, self.call("GET", "/api/likes", 1001).status)

    def test_a_blocked_account_cannot_like_or_search(self):
        from hub_service import blocks
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 1002),))
        self.assertEqual((403, "account_refused"), (lambda r: (r.status, r.code))(self.call("PUT", "/api/likes/alpha-squad", 1002, {})))
        self.assertEqual(403, self.call("GET", "/api/search", 1002, query="q=zebra").status)


class SupportTest(unittest.TestCase):
    def test_an_sqlite_without_fts5_or_too_old_is_a_clear_error_and_not_a_half_made_database(self):
        import sqlite3
        from hub_service import db
        db.check_support()                                                                          # this machine has it
        real = sqlite3.sqlite_version_info
        try:
            sqlite3.sqlite_version_info = (3, 26, 0)
            with self.assertRaises(db.Unsupported):
                db.check_support()
        finally:
            sqlite3.sqlite_version_info = real
        conn = db.connect(os.path.join(tempfile.mkdtemp(), "x.db"))
        try:
            sqlite3.sqlite_version_info = (3, 8, 0)
            with self.assertRaises(db.Unsupported):
                db.migrate(conn)
            self.assertEqual([], conn.execute("SELECT name FROM sqlite_master WHERE name = 'schema_migrations'").fetchall())      # nothing was made
        finally:
            sqlite3.sqlite_version_info = real
            conn.close()


class IndexTest(DiscoverBase):
    def liked(self):
        return self.call("GET", "/api/likes", 1001).data["workflows"], self.call("GET", "/api/favourites", 1001).data["workflows"]

    def test_the_index_follows_the_files_and_a_workflow_that_goes_and_comes_back_has_its_likes_and_favourites_again(self):
        c = self.conn()
        self.assertEqual({"alpha-squad", "beta-desk", "gamma-lab"}, {r[0] for r in c.execute("SELECT workflow_id FROM published")})
        self.call("PUT", "/api/likes/beta-desk", 1001, {})
        self.call("PUT", "/api/favourites/beta-desk", 1001, {})
        self.assertFalse(discover.run_if_changed(c, self.dir.name, BASE))                       # nothing changed: nothing rebuilt
        import shutil
        keep = os.path.join(self.dir.name, "beta-desk", "workflow.json")
        with open(keep, "rb") as f:
            saved = f.read()
        shutil.rmtree(os.path.join(self.dir.name, "beta-desk"))
        self.assertTrue(discover.run_if_changed(c, self.dir.name, BASE + 60))
        self.assertEqual((["alpha-squad", "gamma-lab"], ([], [])), (sorted(r[0] for r in c.execute("SELECT workflow_id FROM published")), self.liked()))    # not shown
        self.assertEqual(1, c.execute("SELECT COUNT(*) FROM likes").fetchone()[0])              # but not deleted
        self.assertEqual([], [r["id"] for r in self.call("GET", "/api/search", 1001, query="q=" + quote("碼頭")).data["results"]])
        os.makedirs(os.path.dirname(keep))
        with open(keep, "wb") as f:
            f.write(saved)
        self.assertTrue(discover.run_if_changed(c, self.dir.name, BASE + 120))
        self.assertEqual((["beta-desk"], ["beta-desk"]), self.liked())

    def test_a_folder_that_cannot_be_listed_or_has_nothing_valid_changes_nothing(self):
        import shutil
        c = self.conn()
        before = c.execute("SELECT fingerprint FROM index_state").fetchone()[0]
        self.call("PUT", "/api/likes/alpha-squad", 1001, {})
        for name in ("alpha-squad", "beta-desk", "gamma-lab"):
            with open(os.path.join(self.dir.name, name, "workflow.json"), "w") as f:
                f.write('{"id": "half-written')                                                    # half a file in every folder
        self.assertFalse(discover.run_if_changed(c, self.dir.name, BASE + 60))
        self.assertIsNone(discover.rebuild(c, self.dir.name, BASE + 60))
        self.assertEqual(3, c.execute("SELECT COUNT(*) FROM published").fetchone()[0])
        self.assertEqual(before, c.execute("SELECT fingerprint FROM index_state").fetchone()[0])
        shutil.rmtree(self.dir.name)                                                              # the whole folder is gone
        self.assertFalse(discover.run_if_changed(c, self.dir.name, BASE + 120))
        self.assertIsNone(discover.rebuild(c, self.dir.name, BASE + 120))
        self.assertEqual((3, ["alpha-squad"]), (c.execute("SELECT COUNT(*) FROM published").fetchone()[0], self.liked()[0]))
        self.assertEqual(["alpha-squad"], [r["id"] for r in self.call("GET", "/api/search", 1001, query="q=zebra").data["results"]])

    def test_one_half_written_file_leaves_only_that_workflow_out_and_it_comes_back_whole(self):
        c = self.conn()
        self.call("PUT", "/api/likes/beta-desk", 1001, {})
        path = os.path.join(self.dir.name, "beta-desk", "workflow.json")
        with open(path, "rb") as f:
            whole = f.read()
        with open(path, "wb") as f:
            f.write(whole[:len(whole) // 2])
        self.assertTrue(discover.run_if_changed(c, self.dir.name, BASE + 60))
        self.assertEqual((["alpha-squad", "gamma-lab"], []), (sorted(r[0] for r in c.execute("SELECT workflow_id FROM published")), self.liked()[0]))
        with open(path, "wb") as f:
            f.write(whole)
        self.assertTrue(discover.run_if_changed(c, self.dir.name, BASE + 120))
        self.assertEqual(["beta-desk"], self.liked()[0])

    def test_the_fingerprint_is_made_from_the_bytes_that_were_indexed(self):
        items = discover.read_all(self.dir.name)
        self.assertEqual(discover.fingerprint_of(items), discover.fingerprint(self.dir.name))
        discover.build(self.conn(), items, BASE)
        path = os.path.join(self.dir.name, "alpha-squad", "workflow.json")
        with open(path, "ab") as f:
            f.write(b" ")                                                                         # changed after they were read
        self.assertEqual(discover.fingerprint_of(items), self.conn().execute("SELECT fingerprint FROM index_state").fetchone()[0])
        self.assertTrue(discover.run_if_changed(self.conn(), self.dir.name, BASE + 60))         # the next round sees the new bytes

    def test_junk_folders_are_filtered_before_the_cut_so_they_cannot_push_real_ones_out(self):
        for n in range(discover.MAX_FILES + 5):
            os.makedirs(os.path.join(self.dir.name, "A%05d" % n), exist_ok=True)       # not ids: capital letters
        self.assertEqual(["alpha-squad", "beta-desk", "gamma-lab"], [n for n, _ in discover.read_all(self.dir.name)])

    def test_a_file_that_is_not_a_valid_workflow_of_its_own_folder_or_is_a_link_is_left_out(self):
        bad = titled("wrong-folder", "Wrong folder squad")
        self.put_files({"other-name": bad})                                                     # its id says something else
        os.makedirs(os.path.join(self.dir.name, "broken-one"))
        with open(os.path.join(self.dir.name, "broken-one", "workflow.json"), "w") as f:
            f.write("{not json")
        os.symlink(os.path.join(self.dir.name, "alpha-squad"), os.path.join(self.dir.name, "linked-one"))
        os.makedirs(os.path.join(self.dir.name, "file-link"))
        os.symlink(os.path.join(self.dir.name, "alpha-squad", "workflow.json"), os.path.join(self.dir.name, "file-link", "workflow.json"))
        discover.rebuild(self.conn(), self.dir.name, BASE)
        self.assertEqual(["alpha-squad", "beta-desk", "gamma-lab"], sorted(r[0] for r in self.conn().execute("SELECT workflow_id FROM published")))

    def test_the_worker_builds_the_index_from_its_setting_and_the_folder_must_be_an_absolute_path(self):
        c = self.conn()
        c.execute("DELETE FROM published")
        c.execute("DELETE FROM search_index")
        c.execute("UPDATE index_state SET fingerprint = NULL")
        env = {"HUB_DB_PATH": self.config.db_path, "HUB_MAINTAINERS_URL": "http://127.0.0.1:9/m.json", "HUB_WORKFLOWS_DIR": self.dir.name, "CAIMANDER_LANG": "en"}
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, worker.main(env, clock=lambda: BASE, sleep=lambda s: None, rounds=1))
        self.assertEqual(3, self.conn().execute("SELECT COUNT(*) FROM published").fetchone()[0])
        with self.assertRaises(config.ConfigError) as caught:
            config.load_worker(dict(env, HUB_WORKFLOWS_DIR="relative/dir"))
        self.assertEqual("HUB_WORKFLOWS_DIR", caught.exception.name)
        self.assertIsNone(config.load_worker({k: v for k, v in env.items() if k != "HUB_WORKFLOWS_DIR"}).workflows_dir)


if __name__ == "__main__":
    unittest.main()
