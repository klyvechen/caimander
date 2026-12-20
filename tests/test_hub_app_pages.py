"""The app's pages on the real routes (SPEC 16.20): who sees what, the restricted state, escaping in both languages, the two statements. Fake data only."""
import html
import io
import json
import os
import re
import tempfile
import unittest

from caimander import i18n
from hub_service import auth, blocks, clock, discover, pages, submissions
from tests.test_hub_review import ReviewBase
from tests.test_hub_submissions import BASE, ORIGIN, workflow

ANON = ("", "")
HOSTILE = "<script>alert(1)</script>"
APP_SCRIPT = '<script src="/assets/app.js" defer></script>'


class PageBase(ReviewBase):
    def setUp(self):
        super().setUp()
        i18n.set_lang("en")
        self.addCleanup(i18n.set_lang, i18n.lang())
        self.seen = []

    def consent(self, number):
        self.conn().execute("INSERT INTO consents (user_id, notice_version, at) VALUES (?, ?, ?)", (self.uid(number), submissions.NOTICE_VERSION, clock.iso(BASE)))

    def get(self, path, who=1001, lang=None, query=""):
        reply = self.call("GET", path, who, query="&".join(x for x in ("lang=" + lang if lang else "", query) if x))
        if reply.status == 200:
            self.seen.append(reply.body.decode())
        return reply

    def where(self, reply):
        return dict(reply.headers).get("Location")


class AccessTest(PageBase):
    def test_a_signed_out_visitor_reads_search_and_the_notice_and_is_sent_to_sign_in_for_the_rest(self):
        for path in ("/", "/search", "/signin", "/privacy", "/deleted"):
            self.assertEqual(200, self.get(path, ANON).status, path)
        for path in ("/mine", "/queue", "/queue/1", "/account", "/submit", "/submit/1", "/notice"):
            reply = self.get(path, ANON)
            self.assertEqual((302, "/signin"), (reply.status, self.where(reply)), path)

    def test_a_person_who_has_not_read_the_current_notice_is_sent_to_it_and_continuing_records_the_version(self):
        self.user(7001, "demo-new", consent=False)
        for path in ("/mine", "/account", "/submit", "/queue", "/search"):
            reply = self.get(path, 7001)
            self.assertEqual((302, "/notice"), (reply.status, self.where(reply)), path)
        page = self.get("/notice", 7001).body.decode()
        self.assertIn('data-act="consent" data-version="%s"' % submissions.NOTICE_VERSION, page)
        self.assertIn(html.escape(i18n.EN["app.signin.notice_changed"]), page)
        self.assertEqual(200, self.call("POST", "/api/consent", 7001, {"notice_version": submissions.NOTICE_VERSION}).status)
        self.assertEqual(200, self.get("/mine", 7001).status)

    def test_a_blocked_person_reaches_the_account_page_and_the_notice_and_nothing_else(self):
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 5001),))
        for path in ("/mine", "/submit", "/queue", "/search", "/", "/signin"):
            reply = self.get(path, 5001)
            self.assertEqual((302, "/account"), (reply.status, self.where(reply)), path)
        for lang in ("en", "zh"):
            account = self.get("/account", 5001, lang).body.decode()
            self.assertIn(html.escape(i18n.TEXT[pages.LANGS[lang]]["app.account.restricted"]), account)
            self.assertNotIn('href="/submit"', account)
            self.assertNotIn('href="/queue"', account)
            self.assertIn('data-act="delete-account"', account)
            self.assertNotIn("spam", account)                                                  # no reason, nobody who blocked
        self.assertEqual(200, self.get("/privacy", 5001).status)

    def test_a_blocked_session_older_than_12_hours_is_a_signed_out_visitor_on_the_pages_too(self):
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 5001),))
        self.conn().execute("UPDATE sessions SET created = ? WHERE user_id = ?", (clock.iso(BASE - 13 * 3600), self.uid(5001)))
        self.assertEqual("/signin", self.where(self.get("/account", 5001)))

    def test_the_menu_shows_the_queue_to_maintainers_only(self):
        self.assertNotIn('href="/queue"', self.get("/mine", 1001).body.decode())
        self.assertIn('href="/queue"', self.get("/mine", 2001).body.decode())
        self.assertEqual(403, self.get("/queue", 1001).status)


class HardeningTest(PageBase):
    def raw(self, method, path, who=1001, **env):
        token, csrf = self.users[who][:2] if who in self.users else ("", "")
        environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": "", "wsgi.input": io.BytesIO(b""), "CONTENT_LENGTH": "0",
                   "REMOTE_ADDR": "203.0.113.9", "HTTP_HOST": "127.0.0.1:8765", "HTTP_COOKIE": "%s=%s" % (auth.SESSION_COOKIE, token),
                   "HTTP_ORIGIN": ORIGIN, "HTTP_X_CSRF_TOKEN": csrf}
        environ.update(env)
        seen = {}
        body = b"".join(self.app(environ, lambda status, headers: seen.update(status=int(status.split()[0]), headers=dict(headers))))
        return seen["status"], seen["headers"], body

    def test_a_page_cannot_be_framed_and_the_other_headers_stay(self):
        status, headers, _ = self.raw("GET", "/privacy")
        self.assertEqual("DENY", headers["X-Frame-Options"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])

    def test_a_call_without_a_json_content_type_is_refused_and_the_script_always_sends_one(self):
        self.assertEqual(415, self.raw("POST", "/api/logout")[0])
        self.assertEqual(415, self.raw("DELETE", "/api/likes/x")[0])
        with open(os.path.join(pages.STATIC, "app.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('"Content-Type": "application/json" }', js)
        self.assertNotIn('headers["Content-Type"]', js)                                           # not added only when there is a body

    def test_a_browser_gets_a_page_for_an_address_that_is_not_there_and_a_program_gets_json(self):
        status, headers, body = self.raw("GET", "/no-such-page", HTTP_ACCEPT="text/html,application/xhtml+xml")
        self.assertEqual((404, "text/html; charset=utf-8"), (status, headers["Content-Type"]))
        self.assertIn(html.escape(i18n.EN["app.err.not_found"]), body.decode())
        self.assertEqual("application/json", self.raw("GET", "/no-such-page")[1]["Content-Type"])
        self.assertEqual("application/json", self.raw("GET", "/api/no-such", HTTP_ACCEPT="text/html")[1]["Content-Type"])

    def test_a_blocked_person_has_no_search_in_the_menu_and_reaches_the_account_page_even_with_an_old_notice(self):
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 5001),))
        self.conn().execute("DELETE FROM consents WHERE user_id = ?", (self.uid(5001),))
        page = self.get("/account", 5001)
        self.assertEqual(200, page.status)
        self.assertNotIn('href="/search"', page.body.decode())
        self.assertIn('data-act="delete-account"', page.body.decode())

    def test_the_footer_and_the_notice_say_where_an_unsent_draft_is_kept_and_when_it_goes(self):
        for lang in ("en", "zh"):
            table = i18n.TEXT[pages.LANGS[lang]]
            text = self.get("/privacy", ANON, lang).body.decode()
            self.assertIn(html.escape(table["app.foot.drafts"]), text)
            self.assertIn(html.escape(table["app.privacy.drafts"]), text)

    def test_the_script_clears_every_draft_when_the_person_leaves_and_keys_a_draft_by_account(self):
        with open(os.path.join(pages.STATIC, "app.js"), encoding="utf-8") as f:
            js = f.read()
        for call in ('done(r, "/mine", true)', 'done(r, "/deleted", true)'):
            self.assertIn(call, js)
        self.assertEqual(2, js.count('"/signin", true)'))
        self.assertIn("form.dataset.account", js)
        self.assertIn("lock(true)", js)                                                           # an edit page cannot save before the saved text is loaded
        self.assertIn('data-account="%d"' % self.uid(1001), self.get("/submit").body.decode())


class LangTravelsTest(PageBase):
    def test_a_page_opened_with_a_language_keeps_it_on_every_link_and_redirect_and_one_opened_without_adds_nothing(self):
        page = self.get("/mine", 1001, "zh").body.decode()
        for href in re.findall(r'href="(/[^"]*)"', page):
            if href.startswith(("/assets/", "/api/", "/auth/")):
                continue
            self.assertIn("lang=", href, href)
        self.assertEqual("/signin?lang=zh", self.where(self.get("/mine", ANON, "zh")))
        self.assertEqual("/signin?lang=en", self.where(self.get("/queue/1", ANON, "en")))
        plain = self.call("GET", "/mine", 1001).body.decode()
        self.assertNotIn("lang=zh\"", plain.replace('hreflang="zh-Hant"', "").replace("?lang=zh", "?LANG", 1))
        self.assertEqual("/signin", self.where(self.call("GET", "/mine", ANON)))
        search = self.get("/search", ANON, "zh").body.decode()
        self.assertIn('<input type="hidden" name="lang" value="zh">', search)

    def test_the_script_adds_the_language_to_the_addresses_it_goes_to(self):
        with open(os.path.join(pages.STATIC, "app.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertEqual(1, js.count("window.location.assign("))                                  # only inside nav()
        self.assertIn("function nav(where)", js)


class Round3Test(PageBase):
    def test_the_sign_in_button_carries_the_language_and_the_script_shows_a_missing_statement_by_the_checkbox_and_the_button(self):
        self.assertIn('href="/auth/github?lang=zh"', self.get("/signin", ANON, "zh").body.decode())
        self.assertIn('href="/auth/github"', self.get("/signin", ANON).body.decode())
        with open(os.path.join(pages.STATIC, "app.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('"statement-err-"', js)
        self.assertIn("missing[0].focus()", js)

    def test_the_fields_column_of_the_notice_wraps(self):
        with open(os.path.join(pages.STATIC, "app.css"), encoding="utf-8") as f:
            self.assertIn("table.fields td:nth-child(4){white-space:normal", f.read())


class OtherLinkTest(PageBase):
    def test_the_language_switch_never_points_at_another_site(self):
        for path in ("//evil.example/x", "/\\evil.example", "evil", ""):
            class Ctx:
                environ = {"PATH_INFO": path, "QUERY_STRING": "a=1"}
            self.assertEqual("/?a=1&lang=zh", pages._other_link(Ctx, "en")[1], path)
        class Plain:
            environ = {"PATH_INFO": "/mine", "QUERY_STRING": "lang=en"}
        self.assertEqual("/mine?lang=zh", pages._other_link(Plain, "en")[1])

    def test_a_queue_route_gives_consent_required_to_a_person_who_has_not_read_the_notice_and_forbidden_to_the_rest(self):
        self.user(7002, "demo-unread", consent=False)
        self.assertEqual("consent_required", self.call("GET", "/api/queue", 7002).code)
        self.assertEqual("forbidden", self.call("GET", "/api/queue", 1001).code)


class FrameAndFormTest(PageBase):
    def test_the_labels_inside_the_chinese_frame_are_chinese_and_the_english_ones_english(self):
        sid = self.pending("demo-claims", contributors=["demo-owner", "demo-friend"])
        en = self.get("/queue/%d" % sid, 2001, "en").body.decode()
        zh = self.get("/queue/%d" % sid, 2001, "zh").body.decode()
        for page in (en, zh):                                                  # both languages are on the page, side by side
            english, chinese = page.split('<pre class="framed"')[1:3]
            self.assertIn("claimed contributors:", english)
            self.assertNotIn("claimed contributors:", chinese)
            self.assertIn(i18n.ZH["review.claimed"], chinese)

    def test_a_paused_intake_is_told_on_the_pages_of_submitting_and_the_form_names_where_the_draft_lives(self):
        for path in ("/submit", "/mine"):
            self.assertNotIn('class="banner"', self.get(path).body.decode())
        from hub_service import limits
        conn = self.conn()
        limits.set_paused(conn, True, self.now[0], "admin:1")
        for path in ("/submit", "/mine"):
            self.assertIn('<div class="banner" role="alert"><div class="wrap">' + html.escape(i18n.EN["app.err.intake_paused"]), self.get(path).body.decode())
        page = self.get("/submit").body.decode()
        self.assertIn(html.escape(i18n.EN["app.submit.local"]), page)
        self.assertIn(html.escape(i18n.ZH["app.submit.local"]), self.get("/submit", 1001, "zh").body.decode())


class ContentTest(PageBase):
    def test_my_submissions_show_ids_and_states_and_only_the_actions_that_fit(self):
        draft = self.create("demo-draft")
        waiting = self.pending("demo-waiting")
        page = self.get("/mine").body.decode()
        self.assertIn('href="/submit/%d"' % draft, page)
        self.assertIn(i18n.EN["app.st.draft"], page)
        self.assertIn(i18n.EN["app.st.pending"], page)
        self.assertIn('data-act="withdraw" data-id="%d"' % waiting, page)
        self.assertNotIn('href="/submit/%d"' % waiting, page)
        self.assertIn("demo-waiting", page)
        self.assertNotIn("Zebra", page)                                                       # no title: only the id
        zh = self.get("/mine", lang="zh").body.decode()
        self.assertIn(i18n.ZH["app.st.pending"], zh)

    def test_the_queue_lists_numbers_and_the_review_page_shows_both_texts_in_their_frames_and_names_claimed_people_by_number(self):
        mine = self.pending("demo-mine", who=1001)
        self.user(1003, "demo-third")
        other = self.pending("demo-other", who=1003, contributors=["demo-third", "demo-friend"])
        page = self.get("/queue", 1001 + 1000).body.decode()
        self.assertIn('href="/queue/%d"' % mine, page)
        self.assertIn('href="/queue/%d"' % other, page)
        own = self.get("/queue", 2001)
        self.assertEqual(200, own.status)
        review = self.get("/queue/%d" % other, 2001).body.decode()
        self.assertEqual(2, review.count('<pre class="framed"'))
        self.assertIn("BEGIN CONTRIBUTED WORKFLOW", review)
        self.assertIn(i18n.EN["app.review.claim"].format(n=1), review)
        self.assertIn('data-act="approve"', review)
        self.assertIn('data-act="confirm" data-index="0"', review)
        self.assertEqual(1, review.count("<script"))                                           # only the one file of ours

    def test_a_person_cannot_open_the_review_of_their_own_submission_to_decide_it(self):
        mine = self.pending("demo-mine", who=2001)
        review = self.get("/queue/%d" % mine, 2001).body.decode()
        self.assertNotIn('data-act="approve"', review)

    def test_the_account_page_lists_what_goes_and_what_stays_and_asks_for_the_login(self):
        self.create("demo-draft")
        page = self.get("/account").body.decode()
        self.assertIn('data-login="demo-owner"', page)
        self.assertIn(i18n.EN["app.account.gone3"].format(n=1), page)
        self.assertIn('data-act="delete-account" disabled', page)
        self.assertIn('href="/api/me/export"', page)
        zh = self.get("/account", lang="zh").body.decode()
        self.assertIn(i18n.ZH["app.account.gone3"].format(n=1), zh)

    def test_the_submit_form_shows_both_statements_before_the_button_in_both_languages_and_every_field_in_both_languages(self):
        for lang in ("en", "zh"):
            table = i18n.TEXT[pages.LANGS[lang]]
            page = self.get("/submit", lang=lang).body.decode()
            first, second = (page.index(html.escape(table[k])) for k in ("app.submit.s1", "app.submit.s2"))
            button = page.index('data-act="submit"')
            self.assertLess(first, second)
            self.assertLess(second, button)
            self.assertIn('id="s-licence" value="CC-BY-4.0"', page)
            self.assertIn('id="s-notice" value="%s"' % submissions.NOTICE_VERSION, page)
            for field in ("f-title", "f-summary"):
                self.assertIn('id="%s-en"' % field, page)
                self.assertIn('id="%s-zh"' % field, page)
            self.assertIn('id="f-roles-__N__-does-zh"', page)          # the template of one role, numbered by the script
            self.assertNotIn("f-author", page)                          # the author is the session, never a field

    def test_editing_is_only_for_my_own_submission_and_carries_its_id_which_cannot_change(self):
        mine = self.create("demo-draft")
        page = self.get("/submit/%d" % mine).body.decode()
        self.assertIn('data-sid="%d" data-wid="demo-draft"' % mine, page)
        self.assertEqual(404, self.get("/submit/%d" % mine, 1001 + 1000).status)
        self.assertEqual(404, self.get("/submit/abc").status)

    def test_a_workflow_link_to_the_site_exists_only_when_the_site_address_is_set(self):
        discover_dir = tempfile.TemporaryDirectory()
        self.addCleanup(discover_dir.cleanup)
        os.makedirs(os.path.join(discover_dir.name, "alpha-squad"))
        data = workflow("alpha-squad")
        data["title"] = {"en": "Zebra quartz squad", "zh": "晨會小隊"}
        with open(os.path.join(discover_dir.name, "alpha-squad", "workflow.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        discover.rebuild(self.conn(), discover_dir.name, BASE)
        page = self.get("/search", ANON, query="q=zebra").body.decode()
        self.assertIn("Zebra quartz squad", page)
        self.assertNotIn("/workflows/", page)
        self.config.site_url = "https://hub.example.org"
        page = self.get("/search", ANON, query="q=zebra").body.decode()
        self.assertIn('href="https://hub.example.org/workflows/alpha-squad/"', page)
        self.assertIn('href="https://hub.example.org"', page)


class EscapeTest(PageBase):
    def test_hostile_text_in_a_title_a_login_and_a_queue_entry_is_text_on_every_page_in_both_languages(self):
        self.user(6001, "<b>x</b>&'\"")
        discover_dir = tempfile.TemporaryDirectory()
        self.addCleanup(discover_dir.cleanup)
        os.makedirs(os.path.join(discover_dir.name, "gamma-lab"))
        data = workflow("gamma-lab")
        data["title"] = {"en": "Marker " + HOSTILE + " lab", "zh": "標記 " + HOSTILE}
        with open(os.path.join(discover_dir.name, "gamma-lab", "workflow.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        discover.rebuild(self.conn(), discover_dir.name, BASE)
        sid = self.pending("demo-hostile", who=1001)
        row = self.conn().execute("SELECT workflow FROM submissions WHERE id = ?", (sid,)).fetchone()
        evil = json.loads(row["workflow"])
        evil["title"] = {"en": HOSTILE, "zh": '"><img src=x onerror=alert(1)>'}       # the scan refuses this on the way in; the page must still be safe if it ever got in
        self.conn().execute("UPDATE submissions SET workflow = ? WHERE id = ?", (submissions.canonical(evil), sid))
        for lang in ("en", "zh"):
            for who in (ANON, 6001, 1001):
                self.get("/search", who, lang, "q=marker" if lang == "en" else "q=%E6%A8%99%E8%A8%98")
            self.get("/account", 6001, lang)
            self.get("/mine", 1001, lang)
            self.get("/queue", 2001, lang)
            self.get("/queue/%d" % sid, 2001, lang)
            self.get("/submit", 1001, lang)
            self.get("/privacy", ANON, lang)
        self.assertGreater(len(self.seen), 15)
        for text in self.seen:
            self.assertEqual(1, text.count("<script"), "only the script of ours")
            self.assertNotIn("<img", text)
            self.assertNotIn("<b>x</b>", text)
        joined = "".join(self.seen)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", joined)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", joined)

    def test_no_page_has_an_inline_script_style_or_handler(self):
        self.pending("demo-flow-x")
        for path, who in (("/", ANON), ("/signin", ANON), ("/privacy", ANON), ("/mine", 1001), ("/queue", 2001), ("/account", 1001), ("/submit", 1001)):
            text = self.get(path, who).body.decode().replace(APP_SCRIPT, "")
            self.assertIsNone(re.search(r"<script|<style|\sstyle\s*=|\son[a-z]+\s*=|javascript:", text, re.I), path)


class MessagesTest(PageBase):
    def test_the_page_carries_the_error_texts_the_script_shows_in_the_language_of_the_page(self):
        for lang, key in (("en", "en"), ("zh", "zh-Hant")):
            page = self.get("/submit", 1001, lang).body.decode()
            for code in ("licence_required", "notice_required", "check_failed", "internal") + (("check_failed.one",) if lang == "en" else ()):
                self.assertIn('data-err-%s="%s"' % (code.replace("_", "-").replace(".", "-"), html.escape(i18n.TEXT[key]["app.err." + code], quote=True)), page)


class SiteUrlTest(unittest.TestCase):
    def test_the_site_address_is_optional_and_a_plain_web_address_in_its_one_form(self):
        from hub_service import config
        env = {"HUB_DB_PATH": "/x/hub.db", "HUB_ADDRESS_KEY": "k" * 32}
        self.assertIsNone(config.load(env).site_url)
        self.assertEqual("https://hub.example.org", config.load({**env, "HUB_SITE_URL": "https://Hub.example.org/"}).site_url)
        for bad in ("hub.example.org", "javascript:alert(1)", "http://hub.example.org", "https://u:p@hub.example.org", "https://hub.example.org/?a=b"):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load({**env, "HUB_SITE_URL": bad})


class ScriptTest(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(pages.STATIC, "app.js"), encoding="utf-8") as f:
            self.js = f.read()

    def test_the_script_puts_nothing_on_the_page_as_html_except_the_templates_of_our_own_page(self):
        for bad in (r"insertAdjacentHTML", r"outerHTML\s*=", r"document\.write", r"\beval\(", r"new Function", r"\.src\s*=", r"importScripts"):
            self.assertIsNone(re.search(bad, self.js), bad)
        self.assertIsNone(re.search(r"innerHTML", self.js))                                      # a list item is a clone of the template, its numbers set on attributes
        self.assertIn("cloneNode(true)", self.js)

    def test_the_script_talks_only_to_its_own_address_and_sends_the_token_with_every_change(self):
        self.assertIsNone(re.search(r"https?://", self.js))
        self.assertIn('"X-CSRF-Token"', self.js)

    def test_every_error_the_script_can_show_has_its_text_in_the_page_in_both_languages(self):
        for lang in ("en", "zh-Hant"):
            table = i18n.TEXT[lang]
            for code in ("licence_required", "notice_required", "check_failed", "internal", "bad_workflow", "stale_hash", "same_person", "rate_limited",
                         "invalid_state", "account_refused", "bad_reason", "unchanged", "id_taken"):
                self.assertTrue(table["app.err." + code])


if __name__ == "__main__":
    unittest.main()
