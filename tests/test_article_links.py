"""The research notes: each opens with its key points, says its limit in the first sentence wherever only that is shown, keeps
its own address, and every link between them leads somewhere."""
import json
import os
import re
import shutil
import tempfile
import unittest

from caimander.hub import articles, game, site
from tests.test_hub_game import ROOT, read

BASE = "https://caimander.com"
# the words of the limit that the first sentence must carry, by article and language
LIMIT = {"xiangqi": {"en": "unfinished game", "zh": "只有一盤、沒有下完"},
         "xiangqi-look-ahead": {"en": "no difference to be seen", "zh": "看不出差別"},
         "roommeter": {"en": "one run", "zh": "每組只跑一次"},
         "decision-placement": {"en": "no model", "zh": "沒有跑"},
         "xiangqi-play": {"en": "not measured", "zh": "棋力沒有量過"}}
RELATED = {"xiangqi": "xiangqi-look-ahead", "xiangqi-look-ahead": "xiangqi", "roommeter": "decision-placement", "decision-placement": "roommeter",
           "xiangqi-play": "xiangqi"}


class ArticleLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.out)
        cls.arts = {d["id"]: d for d in articles.load(os.path.join(ROOT, "articles"))}
        shutil.copytree(os.path.join(ROOT, "site"), cls.out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("templates"))
        site.build([], cls.out, os.path.join(ROOT, "site", "templates"), "klyvechen/caimander", BASE, list(cls.arts.values()))

    def page(self, prefix, i):
        return read(self.out, prefix, "articles", i, "index.html")

    def test_the_first_sentence_carries_the_limit(self):
        self.assertEqual(set(self.arts), set(LIMIT))
        for i, d in self.arts.items():
            for lang, prefix in (("en", ""), ("zh", "zh")):
                for field in ("summary", "card"):
                    text = d.get(field, d["summary"])[lang]
                    first = re.split(r"。|\.(?= )", text)[0]
                    self.assertIn(LIMIT[i][lang], first.lower(), (i, lang, field))
                page = self.page(prefix, i)
                described = re.search(r'<meta name="description" content="([^"]*)"', page).group(1)
                mark = {"en": "calculation", "zh": "試算"}[lang] if d.get("kind") == "calculation" else LIMIT[i][lang]     # its page opens with the label
                self.assertIn(mark, re.split(r"。|\.(?= )", described)[0].lower(), (i, lang))

    def test_key_points_over_the_article_and_related_at_its_end(self):
        for i, d in self.arts.items():
            for prefix in ("", "zh", "zh-hans"):
                page = self.page(prefix, i)
                head = page.split('class="mtoc"')[0]
                points = re.search(r'<ul class="points">(.*?)</ul>', head, re.S)
                self.assertIn(points.group(1).count("<li>"), (3, 4), (i, prefix))
                self.assertNotIn('class="note warn"', head, (i, prefix))
                self.assertNotIn("&lt;b&gt;", head, (i, prefix))
                self.assertIn('href="../%s/"' % RELATED[i], page.split('id="related"')[1], (i, prefix))

    def test_every_article_says_how_to_do_it_again(self):
        levels = {"decision-placement": "full", "roommeter": "partial", "xiangqi": "differs", "xiangqi-look-ahead": "differs", "xiangqi-play": "full"}
        self.assertEqual(levels, {i: d["reproduce"]["level"] for i, d in self.arts.items()})
        for i, d in self.arts.items():
            for prefix in ("", "zh", "zh-hans"):
                page = self.page(prefix, i)
                self.assertEqual(1, page.count('id="reproduce"'), (i, prefix))
                self.assertIn('href="#reproduce"', page.split('class="mtoc"')[0], (i, prefix))
            for step in d["reproduce"]["steps"]:                    # every program a command names is in the repository
                for name in re.findall(r"(?:docs|scripts)/[\w./-]+\.(?:py|sh)", step.get("run", "")):
                    self.assertTrue(os.path.isfile(os.path.join(ROOT, name)), name)

    def test_no_placeholder_is_left_in_anything_built(self):
        """A {name} in a page or a file for AI was not filled in. Not looked at: code (<pre>, <code>, fenced blocks, backticks),
        <script> (JSON-LD) and <style>, whose braces are their own, and the JSON, CSS and JS files."""
        looked = 0
        for folder, _, files in os.walk(self.out):
            for name in (n for n in files if n.endswith((".html", ".md", ".txt", ".xml"))):
                text = read(folder, name)
                text = re.sub(r"<(pre|code|script|style)\b.*?</\1>|```.*?```|`[^`\n]*`", "", text, flags=re.S)
                self.assertEqual([], re.findall(r"\{[a-z][A-Za-z0-9_]*\}", text), os.path.relpath(os.path.join(folder, name), self.out))
                looked += 1
        self.assertGreater(looked, 20)

    def test_commands_and_tables_can_be_told_apart_and_reached(self):
        for i in self.arts:
            for prefix in ("", "zh", "zh-hans"):
                page = self.page(prefix, i)
                names = re.findall(r'role="region" aria-label="([^"]*)"', page)
                self.assertEqual(len(names), len(set(names)), (i, prefix, names))
                for tag in re.findall(r"<pre\b[^>]*>", page):
                    self.assertIn('class="rerun" tabindex="0" role="region" aria-label="', tag, (i, prefix))

    def test_the_look_of_the_commands_elsewhere_is_left_alone(self):
        """The install and workflow pages' commands are .cmd; the block of an article has a class of its own."""
        for folder, _, files in os.walk(self.out):
            for name in (n for n in files if n.endswith(".html")):
                for box in re.findall(r'<div class="snippet">.*?</div>', read(folder, name), re.S):
                    self.assertNotIn("rerun", box, os.path.relpath(os.path.join(folder, name), self.out))
        rules = [line for line in read(ROOT, "site", "assets", "site.css").split("\n") if "pre." in line or "rerun" in line]
        self.assertEqual([".doc pre.rerun"], [line.split(" {")[0] for line in rules])

    def test_headings_keep_their_words_together(self):
        page = self.page("zh", "xiangqi-look-ahead")
        headings = "".join(re.findall(r"<h[12][^>]*>(.*?)</h[12]>", page, re.S))
        for word in ("配對測試", "第 54 步", "不合法答案", "比較好", "比較多"):
            self.assertIn('<span class="phrase">%s</span>' % word, headings)

    def test_the_wide_tables_say_they_scroll(self):
        for prefix, said in (("", "Swipe the table"), ("zh", "左右滑動表格"), ("zh-hans", "左右滑动表格")):
            self.assertEqual(2, self.page(prefix, "xiangqi-look-ahead").count('<p class="swipe">' + said), prefix)

    def test_the_dates_agree(self):
        months = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
        for i, d in self.arts.items():
            self.assertLessEqual(d["published"], d["updated"], i)
            if "update" in d:
                year, month, day = (int(x) for x in d["updated"].split("-"))
                self.assertTrue(d["update"]["zh"].startswith("%d 年 %d 月 %d 日：" % (year, month, day)), i)
                self.assertTrue(d["update"]["en"].startswith("%d %s %d:" % (day, months[month - 1], year)), i)

    def test_the_commands_can_be_followed_in_order(self):
        for i in ("xiangqi", "xiangqi-look-ahead"):
            for step in self.arts[i]["reproduce"]["steps"]:
                for line in step.get("run", "").split("\n"):
                    if "play.py" in line:
                        self.assertIn(" --dir game", line, (i, line))
        dry = self.arts["roommeter"]["reproduce"]["steps"][-1]["run"]
        for option in ("--runs", "--control", "--projects", "--tmp"):       # none of the runner's defaults in the reader's home
            self.assertIn(option + " ../dry/", dry)
        for name in ("README.md", "README.zh-TW.md"):
            self.assertNotIn("\\n", read(ROOT, "docs", "experiments", "xiangqi", name))

    def test_one_block_does_not_hold_a_small_and_a_large_number_of_requests(self):
        for i, d in self.arts.items():
            for step in d["reproduce"]["steps"]:
                asking = [line for line in step.get("run", "").split("\n") if "play.py" in line or "pairs.py ask" in line]
                large = [line for line in asking if "--all" in line or "--moves" in line]
                self.assertTrue(not large or len(asking) == 1, (i, asking))
                if any("--all" in line for line in large):
                    self.assertIn("144", step["zh"])
                    self.assertIn("144", step["en"])

    def test_an_article_without_the_section_does_not_build(self):
        for change in (lambda d: d.pop("reproduce"), lambda d: d["reproduce"].update(level="easy"), lambda d: d["reproduce"].update(steps=[]),
                       lambda d: d["reproduce"]["steps"][0].update(en=" ")):
            folder = tempfile.mkdtemp()
            self.addCleanup(shutil.rmtree, folder)
            os.makedirs(os.path.join(folder, "roommeter"))
            data = json.loads(read(ROOT, "articles", "roommeter", "article.json"))
            change(data)
            with open(os.path.join(folder, "roommeter", "article.json"), "w", encoding="utf-8") as f:
                json.dump(data, f)
            with self.assertRaises(site.BuildError):
                articles.load(folder)

    def test_each_page_names_its_own_address(self):
        sitemap = read(self.out, "sitemap.xml")
        for i in self.arts:
            urls = {lang: "%s/%sarticles/%s/" % (BASE, folder, i) for lang, folder in (("en", ""), ("zh-Hant", "zh/"), ("zh-Hans", "zh-hans/"))}
            for lang, url in urls.items():
                page = self.page(url[len(BASE) + 1:].split("articles/")[0].strip("/"), i)
                self.assertIn('<link rel="canonical" href="%s">' % url, page)
                for other, address in urls.items():
                    self.assertIn('hreflang="%s" href="%s"' % (other, address), page, (url, other))
                self.assertIn("<loc>%s</loc>" % url, sitemap)
            with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f, open(os.path.join(ROOT, "README.zh-TW.md"), encoding="utf-8") as g:
                self.assertIn(urls["en"], f.read())
                self.assertIn(urls["zh-Hant"], g.read())

    def test_every_link_to_an_article_and_its_section_exists(self):
        found = 0
        for folder, _, files in os.walk(self.out):
            for name in (n for n in files if n.endswith(".html")):
                text = read(folder, name)
                for ref, anchor in re.findall(r'href="((?:\.\./|[a-z-]+/)*[a-z0-9-]+/)(#[a-z0-9-]+)?"', text):
                    target = os.path.normpath(os.path.join(folder, ref))
                    if os.path.basename(os.path.dirname(target)) != "articles":
                        continue
                    found += 1
                    there = read(target, "index.html")
                    if anchor:
                        self.assertIn('id="%s"' % anchor[1:], there, (folder, ref, anchor))
        self.assertGreater(found, 20)


if __name__ == "__main__":
    unittest.main()
