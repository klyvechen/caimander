"""The Simplified Chinese pages (SPEC section 15.10)."""
import glob
import html
import json
import os
import re
import shutil
import tempfile
import unittest

from caimander import i18n, zhhans
from caimander.hub import aiseo, articles, hans, schema, site

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://caimander.com"
HAND = ("index.html", "install/index.html", "faq/index.html", "contribute/index.html", "what-is/index.html")
# traditional characters that never stand in Simplified text (著 does, in 著作 and 显著)
TRADITIONAL = set(zhhans.CHARS[::2]) - set(zhhans.CHARS[1::2]) - set(zhhans.SAME) - {"著"}


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def outside_originals(text):
    """The page without what stays as written: marked originals, code, the pieces on a board."""
    for tag in ("blockquote", "span", "a"):
        text = re.sub(r'<%s\b[^>]*lang="zh-Hant"[^>]*>.*?</%s>' % (tag, tag), "", text, flags=re.S)
    text = re.sub(r'<svg class="(xq|xq-defs)".*?</svg>', "", text, flags=re.S)
    text = re.sub(r' (href|src)="[^"]*"', "", text)          # an address is not converted: an anchor holds Chinese
    return re.sub(r"<(code|pre)\b.*?</\1>", "", text, flags=re.S)


class TableTest(unittest.TestCase):
    def test_words_are_matched_once_the_longest_first(self):
        for said, meant in (("資料夾裡的檔案和文件", "文件夹里的文件和文档"), ("個人資料、給人讀的資料", "个人资料、给人读的资料"),
                            ("訊息", "消息"), ("工作階段、自訂、遠端", "会话、自定义、远程"), ("進度檔、改檔、存檔、記錄檔", "进度文件、改文件、存档、日志文件"),
                            ("唯讀的紀錄、埠、內文、註解、實作、產業、採 MIT 授權", "只读的记录、端口、正文、注释、实现、行业、采用 MIT 授权"), ("照著做的著作很顯著", "照着做的著作很显著"), ("程式碼與寫程式", "代码与写代码"),
                            ("「帳號」{n} klyvechen/caimander", "“账号”{n} klyvechen/caimander")):
            self.assertEqual(meant, zhhans.convert(said), said)
        self.assertEqual(["代码", "里"], zhhans.convert_parts(["程", "式碼裡"]))       # a word cut apart by markup

    def test_the_table_writes_chinese_only(self):
        self.assertEqual(0, len(zhhans.CHARS) % 2)
        for said, meant in zhhans.TABLE.items():
            self.assertFalse(re.search("[<>&\"'=]", meant), said)       # it can never write markup

    def test_a_chart_is_converted_and_a_board_is_not(self):
        page = hans.page('<body><svg class="chart"><text>階段</text></svg><svg class="xq" aria-hidden="true"><g><text>車</text></g></svg><footer></footer></body>',
                         "a/index.html", BASE)
        self.assertIn("<text>阶段</text>", page)
        self.assertIn("<text>車</text>", page)

    def test_only_our_own_links_move_in_a_text_file(self):
        made = hans.plain("見 %s/zh/faq/ 和 https://example.com/?u=%s/zh/\n| 投稿者寫 %s/zh/faq/" % (BASE, BASE, BASE), BASE)
        self.assertIn("见 %s/zh-hans/faq/ 和 https://example.com/?u=%s/zh/\n| 投稿者写 %s/zh/faq/" % (BASE, BASE, BASE), made)

    def test_a_submission_cannot_mark_text_as_a_quoted_source(self):
        flow = schema.load(os.path.join(ROOT, "workflows", "software-squad", "workflow.json"))[0]
        self.assertEqual([], schema.validate(flow, "software-squad"))
        flow["summary"]["zh"] = "\ue000不轉\ue001"
        self.assertEqual(["summary.zh"], [p[0] for p in schema.validate(flow, "software-squad")])

    def test_a_page_keeps_code_addresses_ids_and_originals(self):
        page = hans.page('<html lang="zh-Hant"><head><title>檔案</title></head><body id="檔案"><p>程<span>式碼</span> <code>檔案 {n}</code> '
                         '<a href="../zh/install/">安裝</a> 車二進一</p><blockquote lang="zh-Hant">這是檔案</blockquote>'
                         '<img alt="圖" src="x.png"><footer></footer></body></html>', "a/index.html", BASE)
        for kept in ('<html lang="zh-Hans">', "<title>文件</title>", 'id="檔案"', "<p>代码<span></span> <code>檔案 {n}</code>",
                     '<a href="../zh-hans/install/">安装</a> <span lang="zh-Hant">車二進一</span>', '<blockquote lang="zh-Hant">這是檔案</blockquote>', 'alt="图"'):
            self.assertIn(kept, page)


class SiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.out)
        for prefix in ("", "zh/"):
            for rel in HAND:
                target = os.path.join(cls.out, prefix + rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copy(os.path.join(ROOT, "site", prefix + rel), target)
        flows = [schema.load(os.path.join(ROOT, "workflows", w, "workflow.json"))[0] for w in schema.FEATURED]
        cls.articles = articles.load(os.path.join(ROOT, "articles"))
        cls.unknown = set()
        site.build(flows, cls.out, os.path.join(ROOT, "site", "templates"), "klyvechen/caimander", BASE, cls.articles,
                   aiseo.load_faq(os.path.join(ROOT, "design", "faq.json")), cls.unknown)
        cls.made = {os.path.relpath(f, cls.out).replace(os.sep, "/"): read(f)
                    for f in glob.glob(os.path.join(cls.out, "**", "*.*"), recursive=True) if f.endswith((".html", ".md", ".txt", ".xml"))}

    def test_every_page_has_its_simplified_twin(self):
        zh = {r[3:] for r in self.made if r.startswith("zh/")}
        self.assertEqual(zh, {r[8:] for r in self.made if r.startswith("zh-hans/")})
        self.assertIn("articles/xiangqi/index.html", zh)

    def test_every_character_of_our_own_text_is_in_the_table(self):
        self.assertEqual(set(), self.unknown)
        self.assertEqual([], zhhans.unknown("".join(i18n.TEXT["zh-Hant"].values())))
        self.assertEqual(["龘", "𠮷"], zhhans.unknown("龘𠮷"))               # a submission's: reported, never a failed build

    def test_no_traditional_character_is_left_outside_the_originals(self):
        for rel, text in self.made.items():
            if rel.startswith("zh-hans/") and rel.endswith(".html"):
                left = set(outside_originals(text)) & TRADITIONAL
                self.assertEqual(set(), left, rel)

    def test_the_words_of_the_real_charts_are_converted(self):
        for name in ("roommeter", "decision-placement"):
            page = self.made["zh-hans/articles/%s/index.html" % name]
            words = "".join(re.findall(r"<text\b[^>]*>([^<]*)</text>", page))
            self.assertRegex(words, "[\u4e00-\u9fff]", name)
            self.assertEqual(set(), set(words) & TRADITIONAL, name)
        self.assertIn(">不适用<", "".join(self.made[r] for r in self.made if r.startswith("zh-hans/articles/")))

    def test_originals_are_word_for_word(self):
        quoted = []
        for name in os.listdir(os.path.join(ROOT, "articles")):
            quoted += [(name, q) for q in re.findall("⟦([^⟧]*)⟧", read(ROOT, "articles", name, "article.json").replace("\\\"", '"'))]
        self.assertGreaterEqual(len(quoted), 20)
        game = json.loads(read(ROOT, "articles", "xiangqi", "game.json"))
        quoted += [("xiangqi", p["explanation"]) for p in game["plies"] if p["explanation"]]
        found = 0
        for name, text in quoted:
            zh, made = (self.made["%s/articles/%s/index.html" % (f, name)] for f in ("zh", "zh-hans"))
            self.assertIn(html.escape(text), zh, text)                 # a mark that is not found would test nothing
            self.assertIn(html.escape(text), made, text)
            found += 1
        self.assertEqual(len(quoted), found)
        for rel, text in self.made.items():
            self.assertNotRegex(text, "[\ue000\ue001⟦⟧]", rel)

    def test_the_reviewers_ten_reasons_stay_as_written(self):
        article = json.loads(read(ROOT, "articles", "roommeter", "article.json"))
        page = self.made["zh-hans/articles/roommeter/index.html"]
        self.assertEqual(10, len(article["corrections"]))
        for c in article["corrections"]:
            body = c["reason"]["zh"].split("：", 1)[1].strip("⟦⟧")
            self.assertIn('<span lang="zh-Hant">%s</span>' % html.escape(body), page, c["id"])
        self.assertNotIn("強模型指揮", page)

    def test_words_to_copy_are_converted_and_commands_are_not(self):
        page = self.made["zh-hans/workflows/software-squad/index.html"]
        cards = re.findall(r'<pre class="cmd" data-prose>(.*?)</pre>', page, re.S)
        self.assertEqual(3, len(cards))
        md = self.made["zh-hans/workflows/software-squad/index.md"]
        for card in cards:
            for line in html.unescape(card).split("\n"):
                self.assertIn(line, md)
        left = []                                               # Traditional characters in any code or pre
        for rel, text in self.made.items():
            if rel.startswith("zh-hans/") and rel.endswith(".html"):
                left += [(rel, body) for body in re.findall(r"<(?:code|pre)\b[^>]*>(.*?)</(?:code|pre)>", text, re.S)
                         if set(body) & TRADITIONAL]
        self.assertEqual([], left)

    def test_the_three_languages_point_at_each_other(self):
        for rel in ("index.html", "install/index.html", "articles/xiangqi/index.html"):
            links = {"en": rel, "zh-Hant": "zh/" + rel, "zh-Hans": "zh-hans/" + rel}
            address = {k: BASE + "/" + v[:-len("index.html")] for k, v in links.items()}
            for lang, path in links.items():
                page = self.made[path]
                self.assertIn('<html lang="%s">' % lang, page)
                self.assertIn('<link rel="canonical" href="%s">' % address[lang], page)
                for key in links:
                    self.assertIn('<link rel="alternate" hreflang="%s" href="%s">' % (key, address[key]), page, path)
                box = re.search(r'<div class="langs".*?</div>', page).group(0)
                for href, key, current in re.findall(r'<a href="([^"]*)" hreflang="([^"]*)" lang="[^"]*"( aria-current="page")?>', box):
                    there = os.path.normpath(os.path.join(os.path.dirname(path), href, "index.html"))
                    self.assertEqual((links[key], key == lang), (there, bool(current)), path)
                self.assertIn('hreflang="zh-Hans" href="%s"' % address["zh-Hans"], self.made["sitemap.xml"])

    def test_the_simplified_page_says_what_it_is(self):
        page = self.made["zh-hans/articles/xiangqi/index.html"]
        for said in ("由繁体自动转换", "引述的原文保留繁体", "record.txt 是繁体原档", '"inLanguage": "zh-Hans"', 'href="../../../articles/xiangqi/record.txt"'):
            self.assertIn(said, page)


if __name__ == "__main__":
    unittest.main()
