"""The skeleton of the app's pages (SPEC 16.20): templates, the CSP, the two languages, escaping, and the privacy notice against the schema. Fake data only."""
import html
import os
import re
import sqlite3
import tempfile
import unittest

from caimander import i18n
from hub_service import app, db, pages
from tests.test_hub_submissions import SubBase

ANON = ("", "")
# What a person may type into a title, a role name, a card text or a reason.
CORPUS = ["<script>alert(1)</script>", '"><img src=x onerror=alert(1)>', "&lt;b&gt; &amp; &#60;", "' onmouseover='alert(1)", "<!-- x -->", "${app.nav.search} $title",
          "</td></tr></table><h1>x</h1>", "‮<b>"]


class PageTest(SubBase):
    def page(self, path, query="", **headers):
        return self.call("GET", path, ANON, query=query)

    def test_every_page_and_the_files_carry_the_csp_and_the_other_security_headers_and_are_not_cached(self):
        for path in ("/", "/privacy", "/assets/app.css", "/nothing", "/assets/..%2f"):
            got = dict(self.page(path).headers)
            self.assertEqual(app.CSP, got["Content-Security-Policy"], path)
            self.assertEqual(("nosniff", "no-referrer", "no-store"), (got["X-Content-Type-Options"], got["Referrer-Policy"], got["Cache-Control"]), path)

    def test_no_page_has_a_script_a_style_attribute_a_handler_or_an_address_that_is_not_ours(self):
        names = [f[:-5] for f in os.listdir(pages.TEMPLATES) if f.endswith(".html")]
        self.assertIn("layout", names)
        for name in names:
            text = open(os.path.join(pages.TEMPLATES, name + ".html"), encoding="utf-8").read()
            text = text.replace('<script src="/assets/app.js" defer></script>', "")          # the one script, from our own address
            self.assertIsNone(re.search(r"<script|<style|\sstyle\s*=|\son[a-z]+\s*=|javascript:|<iframe|<object|<embed|//[a-z0-9.-]+\.[a-z]{2,}", text, re.I), name)
        for path in ("/", "/privacy", "/signin"):
            text = self.page(path).body.decode().replace('<script src="/assets/app.js" defer></script>', "")
            self.assertIsNone(re.search(r"<script|<style|\sstyle\s*=|\son[a-z]+\s*=|https?://", text, re.I), path)
            for ref in re.findall(r'(?:href|src|action)="([^"]*)"', text):
                self.assertTrue(ref.startswith(("/", "#", "?")), ref)

    def test_a_page_is_html_in_the_chosen_language_and_says_which(self):
        self.assertEqual("text/html; charset=utf-8", dict(self.page("/").headers)["Content-Type"])
        en, zh = self.page("/", "lang=en"), self.page("/", "lang=zh")
        self.assertIn('<html lang="en">', en.body.decode())
        self.assertIn('<html lang="zh-Hant">', zh.body.decode())
        self.assertEqual(("en", "zh-Hant"), (dict(en.headers)["Content-Language"], dict(zh.headers)["Content-Language"]))
        self.assertIn(i18n.EN["app.search.title"], en.body.decode())
        self.assertIn(i18n.ZH["app.search.title"], zh.body.decode())

    def test_the_language_comes_from_the_query_then_accept_language_and_otherwise_english(self):
        for query, header, want in (("", "", "en"), ("lang=zh", "", "zh-Hant"), ("", "zh-TW,zh;q=0.9", "zh-Hant"), ("lang=en", "zh-TW", "en"),
                                    ("lang=fr", "zh", "zh-Hant"), ("", "fr-FR", "en"), ("lang=zh%00", "", "en"), ("", "x", "en")):
            self.assertEqual(want, pages.choose_lang({"QUERY_STRING": query, "HTTP_ACCEPT_LANGUAGE": header}), (query, header))

    def test_the_static_route_serves_only_a_plain_name_of_a_known_type(self):
        self.assertEqual((200, "text/css; charset=utf-8"), (lambda r: (r.status, dict(r.headers)["Content-Type"]))(self.page("/assets/app.css")))
        for name in ("missing.css", "app.css%2f", "..", ".hidden", "app.py", "layout.html"):
            self.assertEqual(404, self.page("/assets/" + name).status, name)

    def test_the_page_texts_exist_in_both_languages_and_the_english_has_no_cjk(self):
        keys = [k for k in i18n.EN if k.startswith(("app.", "notice."))]
        self.assertGreater(len(keys), 200)
        for key in keys:
            if not key.endswith(".one"):                       # a plural form of the English only (the Chinese has none)
                self.assertIn(key, i18n.ZH, key)
            self.assertFalse(any("一" <= ch <= "鿿" for ch in i18n.EN[key]), key)
        for key in (k for k in i18n.ZH if k.startswith(("app.", "notice."))):
            self.assertIn(key, i18n.EN, key)
        used = set()
        for name in os.listdir(pages.TEMPLATES):
            used |= set(re.findall(r"\$\{((?:app|notice)\.[a-z0-9_.]+)\}", open(os.path.join(pages.TEMPLATES, name), encoding="utf-8").read()))
        self.assertEqual(set(), {k for k in used if k not in i18n.EN})


class EscapeTest(unittest.TestCase):
    """Every value a template shows is escaped, in both languages, whatever the template is. A later page needs no test of its own to be safe from this."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        with open(os.path.join(self.tmp.name, "probe.html"), "w", encoding="utf-8") as f:
            f.write('<td>${title}</td><td title="${role}">${card}</td><p>${app.nav.search}</p>')

    def test_a_corpus_in_a_title_a_role_an_attribute_and_a_card_is_text_and_never_a_tag(self):
        for lang in ("en", "zh-Hant"):
            for bad in CORPUS:
                out = pages.render("probe", lang, folder=self.tmp.name, title=bad, role=bad, card=bad)
                self.assertEqual(html.escape(bad, quote=True), re.search(r"<td>(.*?)</td>", out, re.S).group(1))
                self.assertNotIn("<img", out)
                self.assertNotIn("<script", out)
                self.assertNotIn("<h1", out)
                self.assertEqual(3, out.count("<td") + out.count("<p>") - 0)          # the markup is the template's own, nothing was added
                self.assertEqual(i18n.TEXT[lang]["app.nav.search"], re.search(r"<p>(.*?)</p>", out).group(1))

    def test_a_value_is_not_read_as_a_template_again(self):
        out = pages.render("probe", "en", folder=self.tmp.name, title="${role}", role="x", card="$card")
        self.assertIn("${role}", html.unescape(out))

    def test_html_made_by_the_module_is_the_only_thing_not_escaped(self):
        out = pages.render("probe", "en", folder=self.tmp.name, title=pages.Markup("<b>ours</b>"), role="r", card="c")
        self.assertIn("<td><b>ours</b></td>", out)

    def test_a_value_that_is_missing_is_an_error_not_an_empty_place(self):
        with self.assertRaises(KeyError):
            pages.render("probe", "en", folder=self.tmp.name, title="t")


class NoticeTest(SubBase):
    def schema(self):
        c = sqlite3.connect(":memory:")
        c.row_factory = sqlite3.Row
        db.migrate(c)
        found = set()
        for (table,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'search_index%' AND name NOT LIKE 'sqlite_%'").fetchall():
            if table not in pages.NOT_PERSONAL:
                found |= {"%s.%s" % (table, r[1]) for r in c.execute("PRAGMA table_info(%s)" % table)}
        return found

    def test_every_stored_column_has_a_line_in_the_notice_and_every_line_names_a_real_column(self):
        listed = [c for cols in pages.NOTICE_ROWS.values() for c in cols]
        self.assertEqual(len(listed), len(set(listed)), "a column is in two rows")
        self.assertEqual(set(), self.schema() - set(listed), "a column of the schema that the notice does not tell about")
        self.assertEqual(set(), set(listed) - self.schema(), "a line of the notice for a column that does not exist")

    def test_every_row_has_its_three_texts_in_both_languages_and_the_page_shows_each_row_and_its_fields(self):
        for key, cols in pages.NOTICE_ROWS.items():
            for part in ("name", "why", "keep"):
                for table in (i18n.EN, i18n.ZH):
                    self.assertTrue(table["notice.row.%s.%s" % (key, part)].strip(), (key, part))
        for lang, query in (("en", "lang=en"), ("zh-Hant", "lang=zh")):
            text = self.call("GET", "/privacy", ANON, query=query).body.decode()
            for key, cols in pages.NOTICE_ROWS.items():
                self.assertIn('id="notice-%s"' % key, text)
                self.assertIn(html.escape(i18n.TEXT[lang]["notice.row.%s.name" % key], quote=True), text)
                for c in cols:
                    self.assertIn(c, text)

    def test_the_ten_points_of_the_adr_are_all_on_the_page_in_both_languages_with_the_version(self):
        self.assertEqual(10, len(pages.POINTS))
        for lang, query in (("en", "lang=en"), ("zh-Hant", "lang=zh")):
            text = self.call("GET", "/privacy", ANON, query=query).body.decode()
            for n in pages.POINTS:
                self.assertIn(html.escape(i18n.TEXT[lang]["notice.point.%d.h" % n], quote=True), text)
                self.assertIn(html.escape(i18n.TEXT[lang]["notice.point.%d.p" % n], quote=True), text)
            self.assertIn(html.escape(i18n.TEXT[lang]["app.privacy.draft"].format(v=pages.NOTICE_VERSION), quote=True), text)
        self.assertEqual(pages.NOTICE_VERSION, __import__("hub_service.submissions", fromlist=["x"]).NOTICE_VERSION)

    def test_the_notice_tells_the_things_the_adr_says_it_must_in_plain_words(self):
        text = i18n.EN["notice.point.4.p"] + i18n.EN["notice.point.2.p"] + i18n.EN["notice.point.8.p"] + i18n.EN["notice.row.blocks.why"]
        for words in ("cannot be taken back", "CC BY 4.0", "pseudonymised, not anonymous", "24 months"):
            self.assertIn(words, text)


if __name__ == "__main__":
    unittest.main()
