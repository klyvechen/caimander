"""Hub articles: articles/<id>/article.json to pages, list pages, sitemap and JSON-LD; fields are escaped or refused."""
import copy
import html
import importlib.util
import json
import os
import re
import tempfile
import unittest

from caimander import i18n
from caimander.hub import articles, site

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(ROOT, "site", "templates")
BASE, REPO = "https://pages.example/demo", "acme/demo"


def sample():
    with open(os.path.join(ROOT, "tests", "fixtures", "roommeter-sample.json"), encoding="utf-8") as f:
        return json.load(f)


class Case(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def write(self, data, folder=None):
        folder = folder or data["id"]
        os.makedirs(os.path.join(self.tmp, "articles", folder), exist_ok=True)
        with open(os.path.join(self.tmp, "articles", folder, "article.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def build(self, data=None):
        if data is not None:
            self.write(data)
        arts = articles.load(os.path.join(self.tmp, "articles"))
        out = os.path.join(self.tmp, "site")
        site.build([], out, TEMPLATES, REPO, BASE, arts)
        return out

    def page(self, out, rel):
        with open(os.path.join(out, rel), encoding="utf-8") as f:
            return f.read()


class BuildTest(Case):
    def test_home_research_titles_dates_and_kinds_match_articles_in_both_languages(self):
        articles_by_id = {a["id"]: a for a in articles.load(os.path.join(ROOT, "articles"))}
        for lang, prefix in (("en", ""), ("zh", "zh")):
            with open(os.path.join(ROOT, "site", prefix, "index.html"), encoding="utf-8") as f:
                entries = re.findall(r'<article class="entry"[^>]*>(.*?)</article>', f.read(), re.S)
            self.assertEqual(5, len(entries))
            linked = []
            for entry in entries:
                link = re.search(r'<a href="articles/([a-z0-9-]+)/">([^<]+)<svg', re.sub(r"</?span[^>]*>", "", entry))
                self.assertIsNotNone(link)
                key, title = link.groups()
                linked.append(key)
                data = articles_by_id[key]
                with self.subTest(lang=lang, article=key):
                    self.assertEqual(data["title"][lang], html.unescape(title))
                    self.assertIn(f'<time>{data["published"]}</time>', entry)
                    calc = data.get("kind") == "calculation"
                    label = data["tag"][lang] if "tag" in data else {"en": "Unfinished game", "zh": "未下完的棋局"}[lang] if data.get("kind") == "game" else articles.L10N[lang]["calc_tag" if calc else "experiment_tag"]
                    css = "tag calculation" if calc else "tag"
                    self.assertIn(f'<b class="{css}">{label}</b>', entry)
            self.assertEqual(["xiangqi-play", "xiangqi-look-ahead", "xiangqi", "decision-placement", "roommeter"], linked)     # newest first

    def test_the_real_article_builds_in_both_languages_with_a_list_and_a_sitemap(self):
        arts = articles.load(os.path.join(ROOT, "articles"))
        self.assertEqual(["decision-placement", "roommeter", "xiangqi", "xiangqi-look-ahead", "xiangqi-play"], [a["id"] for a in arts])
        out = os.path.join(self.tmp, "site")
        site.build([], out, TEMPLATES, REPO, BASE, arts)
        for rel in ("articles/index.html", "articles/roommeter/index.html", "zh/articles/index.html",
                    "zh/articles/roommeter/index.html"):
            self.assertTrue(os.path.exists(os.path.join(out, rel)), rel)
        en = self.page(out, "articles/roommeter/index.html")
        self.assertIn("<svg", en)
        self.assertIn(BASE + "/articles/roommeter/", en)
        self.assertIn("https://github.com/acme/demo/discussions?discussions_q=roommeter", en)
        smap = self.page(out, "sitemap.xml")
        for rel in ("articles/", "articles/roommeter/", "zh/articles/", "zh/articles/roommeter/"):
            self.assertIn("<loc>%s/%s</loc>" % (BASE, rel), smap)  # the pilot article has real numbers: in the sitemap, indexed
        self.assertNotIn("noindex", self.page(out, "articles/index.html"))
        self.assertNotIn("Placeholder numbers", en)

    def test_the_check_column_the_fable_paragraph_and_the_summary_link_are_shown_in_both_languages(self):
        arts = articles.load(os.path.join(ROOT, "articles"))
        out = os.path.join(self.tmp, "site")
        site.build([], out, TEMPLATES, REPO, BASE, arts)
        for rel, col, title in (("articles/roommeter/index.html", "Experimenter&#x27;s check", "What Fable did not do or check"),
                                ("zh/articles/roommeter/index.html", "實驗者對照", "Fable 沒做、沒驗的")):
            page = self.page(out, rel)
            self.assertIn("<dt>%s</dt>" % col, page)
            self.assertIn("<h3>%s</h3>" % title.replace("'", "&#x27;"), page)
            self.assertIn("pilot-summary.json)</a>" if rel.startswith("articles") else "pilot-summary.json）</a>", page)
            self.assertIn("second look" if rel.startswith("articles") else "補判", page)  # the C10 second look is in its own line of the check cell
            self.assertIn("<br>", page)

    def test_the_check_column_is_left_out_when_no_row_has_a_check(self):
        data = sample()
        out = self.build(data)
        self.assertNotIn("Experimenter", self.page(out, "articles/roommeter/index.html"))
        self.assertNotIn("pilot-summary", self.page(out, "articles/roommeter/index.html"))

    def test_a_real_article_is_in_the_sitemap_with_the_other_language_and_a_date(self):
        data = sample()
        data["sample"] = False
        smap = self.page(self.build(data), "sitemap.xml")
        for rel in ("articles/", "articles/roommeter/", "zh/articles/", "zh/articles/roommeter/"):
            self.assertIn("<loc>%s/%s</loc>" % (BASE, rel), smap)
        self.assertIn('hreflang="zh-Hant" href="%s/zh/articles/roommeter/"' % BASE, smap)
        self.assertRegex(smap, r"<loc>%s/articles/roommeter/</loc>\n<lastmod>\d{4}-\d{2}-\d{2}</lastmod>" % re.escape(BASE))
        self.assertNotIn("noindex", self.page(self.build(data), "articles/index.html"))

    def test_a_list_with_one_real_article_among_samples_stays_indexed(self):
        other = sample()
        other["id"], other["sample"] = "second", False
        self.write(other)
        self.write(sample())
        out = os.path.join(self.tmp, "site")
        site.build([], out, TEMPLATES, REPO, BASE, articles.load(os.path.join(self.tmp, "articles")))
        smap = self.page(out, "sitemap.xml")
        self.assertIn("<loc>%s/articles/</loc>" % BASE, smap)
        self.assertIn("<loc>%s/articles/second/</loc>" % BASE, smap)
        self.assertNotIn("<loc>%s/articles/roommeter/</loc>" % BASE, smap)

    def test_json_ld_is_an_article_and_the_list_an_item_list(self):
        out = self.build(sample())
        ld = json.loads(re.search(r'ld\+json">(.*?)</script>', self.page(out, "articles/roommeter/index.html"), re.S).group(1))
        self.assertEqual("Article", ld["@type"])
        self.assertEqual(BASE + "/articles/roommeter/", ld["mainEntityOfPage"])
        self.assertEqual(BASE + "/assets/og.png", ld["image"])
        lst = json.loads(re.search(r'ld\+json">(.*?)</script>', self.page(out, "zh/articles/index.html"), re.S).group(1))
        self.assertEqual("ItemList", lst["@type"])
        self.assertEqual(BASE + "/zh/articles/roommeter/", lst["itemListElement"][0]["url"])

    def test_sample_true_marks_the_page_and_false_does_not(self):
        data = sample()
        data["sample"] = True
        out = self.build(data)
        self.assertIn("Placeholder numbers", self.page(out, "articles/roommeter/index.html"))
        self.assertIn("示意數字", self.page(out, "zh/articles/roommeter/index.html"))
        self.assertIn("tag-sample", self.page(out, "articles/index.html"))
        data["sample"] = False
        out = self.build(data)
        for rel in ("articles/roommeter/index.html", "zh/articles/roommeter/index.html", "articles/index.html"):
            self.assertNotRegex(self.page(out, rel), r"Placeholder numbers|示意數字|tag-sample\">Placeholder")

    def test_no_articles_folder_builds_no_article_pages_and_old_ones_are_removed(self):
        out = self.build(sample())
        self.assertTrue(os.path.isdir(os.path.join(out, "articles")))
        shutil_target = os.path.join(self.tmp, "articles")
        os.remove(os.path.join(shutil_target, "roommeter", "article.json"))
        os.rmdir(os.path.join(shutil_target, "roommeter"))
        site.build([], out, TEMPLATES, REPO, BASE, articles.load(shutil_target))
        self.assertFalse(os.path.exists(os.path.join(out, "articles")))
        self.assertFalse(os.path.exists(os.path.join(out, "zh", "articles")))


class EscapeTest(Case):
    def test_text_fields_are_escaped_and_json_ld_cannot_close_its_script(self):
        data = sample()
        data["title"]["en"] = 'Hot </script><b onload="x">&'
        data["author"] = "<i>me</i>"
        data["findings"]["en"] = ["<script>alert(1)</script>"]
        data["groups"][0]["roles"]["en"] = "<u>roles</u>"
        out = self.build(data)
        page = self.page(out, "articles/roommeter/index.html")
        for raw in ("<script>alert", "<b onload", "<i>me", "<u>roles"):
            self.assertNotIn(raw, page)
        self.assertEqual(page.count("</script>"), len(re.findall(r"<script", page)))  # nothing of ours closed a script early
        ld = re.search(r'ld\+json">(.*?)</script>', page, re.S).group(1)
        self.assertNotIn("<", ld)
        self.assertTrue(json.loads(ld)["headline"].endswith(data["title"]["en"]))


class MoreChecksTest(Case):
    def test_sample_true_adds_noindex_the_sentence_and_a_caption_mark(self):
        data = sample()
        data["sample"] = True
        page = self.page(self.build(data), "articles/roommeter/index.html")
        self.assertIn('<meta name="robots" content="noindex">', page)
        self.assertIn('content="Placeholder numbers. ', page)
        self.assertIn("<caption>Placeholder numbers: ", page)
        ld = json.loads(re.search(r'ld\+json">(.*?)</script>', page, re.S).group(1))
        self.assertTrue(ld["headline"].startswith("Placeholder numbers. ") and ld["description"].startswith("Placeholder numbers. "))
        data["sample"] = False
        page = self.page(self.build(data), "articles/roommeter/index.html")
        self.assertNotIn("noindex", page)
        self.assertNotIn("<caption>Placeholder", page)

    def test_the_concurrent_label_has_its_own_class(self):
        page = self.page(self.build(sample()), "articles/roommeter/index.html")
        self.assertIn('class="tag-concurrent"', page)

    def test_a_template_without_sample_html_fails_the_build(self):
        tpl = os.path.join(self.tmp, "tpl")
        for lang in ("en", "zh"):
            os.makedirs(os.path.join(tpl, lang))
            for name in os.listdir(os.path.join(TEMPLATES, lang)):
                with open(os.path.join(TEMPLATES, lang, name), encoding="utf-8") as f:
                    text = f.read()
                if name == "article-item.html":
                    text = text.replace("${sample_html}", "")
                with open(os.path.join(tpl, lang, name), "w", encoding="utf-8") as f:
                    f.write(text)
        self.write(sample())
        with self.assertRaises(site.BuildError):
            site.build([], os.path.join(self.tmp, "o"), tpl, REPO, BASE, articles.load(os.path.join(self.tmp, "articles")))

    def test_numbers_must_be_finite(self):
        for raw in ("Infinity", "-Infinity", "NaN", "1e999"):
            os.makedirs(os.path.join(self.tmp, "articles", "roommeter"), exist_ok=True)
            text = json.dumps(sample()).replace("[72, 80, 76]", "[%s, 80, 76]" % raw, 1)
            self.assertIn(raw, text)
            with open(os.path.join(self.tmp, "articles", "roommeter", "article.json"), "w") as f:
                f.write(text)
            with self.assertRaises(site.BuildError, msg=raw):
                articles.load(os.path.join(self.tmp, "articles"))

    def test_duplicate_keys_and_a_max_that_is_not_a_number_are_refused(self):
        for change in (lambda d: d["metrics"].append(copy.deepcopy(d["metrics"][0])),
                       lambda d: d["groups"].append(copy.deepcopy(d["groups"][0])),
                       lambda d: d["metrics"][0].update(max="100"),
                       lambda d: d["metrics"][0].update(max=True)):
            data = sample()
            change(data)
            self.write(data)
            with self.assertRaises(site.BuildError):
                articles.load(os.path.join(self.tmp, "articles"))


class PilotAndCorrectionsTest(Case):
    def test_pilot_runs_are_hollow_and_left_out_of_the_mean(self):
        data = sample()
        data["pilot_runs"] = 1
        data["metrics"][0]["runs"]["A"][0] = [10, 80, 60]
        page = self.page(self.build(data), "articles/roommeter/index.html")
        # one hollow dot per setup and stage where the measure applies, the first run of each
        applies = sum(1 for m in data["metrics"] for g in m["runs"].values() for r in g if r)
        self.assertEqual(applies, page.count('class="run pilot"'))
        self.assertIn("A · Stage 1: core electricity billing: Mean 70%", page)  # (80 + 60) / 2, not with the pilot 10
        self.assertIn("Run 1 (pilot)", page)
        self.assertIn("Hollow dots are the pilot run, which is not used as main evidence.", page)

    def test_without_pilot_runs_no_dot_is_hollow(self):
        data = sample()
        data.pop("pilot_runs", None)
        page = self.page(self.build(data), "articles/roommeter/index.html")
        self.assertNotIn("run pilot", page)

    def test_the_caveat_comes_first_in_every_caption(self):
        page = self.page(self.build(sample()), "articles/roommeter/index.html")
        caps = page.split("<figcaption>")[1:]
        self.assertEqual(len(sample()["metrics"]), len(caps))
        for cap in caps:
            self.assertTrue(cap.startswith('<b class="caveat">3 runs per setup'), cap[:80])

    def test_corrections_are_labelled_blocks_escaped_and_none_says_so(self):
        data = sample()
        data["corrections"][0]["question"]["en"] = "<script>x</script>"
        page = self.page(self.build(data), "articles/roommeter/index.html")
        self.assertIn('<ol class="corr">', page)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", page)
        self.assertNotIn("<script>x", page)
        data["corrections"] = []
        page = self.page(self.build(data), "articles/roommeter/index.html")
        self.assertIn("No hidden test was changed.", page)

    def test_only_pilot_runs_draw_rings_without_a_mean(self):
        data = sample()
        data["pilot_runs"] = 1
        for m in data["metrics"]:
            for g in m["runs"]:
                m["runs"][g] = [r[:1] if r else r for r in m["runs"][g]]
        page = self.page(self.build(data), "articles/roommeter/index.html")
        # The site logo also uses paths. Check every metric's SVG for bars.
        charts = re.findall(r'<svg\b[^>]*class="chart"[^>]*>.*?</svg>', page, re.S)
        self.assertEqual(len(data["metrics"]), len(charts))
        for chart in charts:
            self.assertNotIn("<path", chart)
            self.assertIn('class="ring"', chart)
        self.assertIn('class="ring"', page)
        self.assertIn("there is no mean, and one run cannot rank the setups", page)
        self.assertNotIn('<th scope="col">Mean</th>', page)
        self.assertIn('class="sw ring sw-A"', page)

    def test_bad_pilot_runs_or_corrections_are_refused(self):
        for change in (lambda d: d.update(pilot_runs=4), lambda d: d.update(pilot_runs=-1), lambda d: d.update(pilot_runs=True),
                       lambda d: d["corrections"][0].update(id="X1"), lambda d: d["corrections"].append(copy.deepcopy(d["corrections"][0])),
                       lambda d: d["corrections"][0].pop("reason")):
            data = sample()
            change(data)
            self.write(data)
            with self.assertRaises(site.BuildError):
                articles.load(os.path.join(self.tmp, "articles"))


class PilotGuardTest(Case):
    def test_a_bare_number_where_the_runs_of_a_stage_belong_is_one_sentence_not_a_traceback(self):
        data = sample()
        data["pilot_runs"] = 1
        data["metrics"][0]["runs"]["A"][0] = 5
        self.write(data)
        with self.assertRaises(site.BuildError):
            articles.load(os.path.join(self.tmp, "articles"))


class RefusedTest(Case):
    def refused(self, mutate, folder=None):
        data = sample()
        mutate(data)
        self.write(data, folder)
        with self.assertRaises(site.BuildError) as caught:
            self.build()
        self.assertNotIn("\n", caught.exception.args[0])

    def test_names_that_reach_a_class_an_id_or_a_url_are_refused(self):
        self.refused(lambda d: d.update(id='x"><script>'), folder="x")
        self.refused(lambda d: d.update(id="other"))  # the id is the folder name
        self.refused(lambda d: d.update(updated="yesterday"))
        self.refused(lambda d: d.update(author_url="javascript:alert(1)"))
        self.refused(lambda d: d.update(pilot_summary_url="javascript:alert(1)"))
        self.refused(lambda d: d["groups"][0].update(code_url="http://example.org/x"))
        self.refused(lambda d: d["groups"][0].update(key='A" onload="x'))
        self.refused(lambda d: d["metrics"][0].update(key='a b"'))
        self.refused(lambda d: d.update(sample="yes"))

    def test_a_missing_part_or_a_wrong_number_is_one_sentence_not_a_traceback(self):
        self.refused(lambda d: d.pop("findings"))
        self.refused(lambda d: d["metrics"][0]["runs"].update(A="not numbers"))
        self.refused(lambda d: d["metrics"][0].pop("title"))

    def test_a_file_that_is_not_json_is_refused_and_the_name_is_made_safe(self):
        os.makedirs(os.path.join(self.tmp, "articles", "bad\nname"))
        with open(os.path.join(self.tmp, "articles", "bad\nname", "article.json"), "w") as f:
            f.write("{not json")
        with self.assertRaises(site.BuildError) as caught:
            articles.load(os.path.join(self.tmp, "articles"))
        self.assertNotIn("\n", caught.exception.args[0])

    def test_a_template_with_an_unknown_field_fails_the_build(self):
        tpl = os.path.join(self.tmp, "tpl")
        for lang in ("en", "zh"):
            os.makedirs(os.path.join(tpl, lang))
            for name in os.listdir(os.path.join(TEMPLATES, lang)):
                with open(os.path.join(TEMPLATES, lang, name), encoding="utf-8") as f:
                    text = f.read()
                if name == "article.html":
                    text += "${nothing_like_this}"
                with open(os.path.join(tpl, lang, name), "w", encoding="utf-8") as f:
                    f.write(text)
        self.write(sample())
        with self.assertRaises(site.BuildError):
            site.build([], os.path.join(self.tmp, "o"), tpl, REPO, BASE, articles.load(os.path.join(self.tmp, "articles")))



class CalculationTest(Case):
    def real(self):
        with open(os.path.join(ROOT, "articles", "decision-placement", "article.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_a_calculation_says_so_and_shows_no_runs(self):
        out = self.build(self.real())
        for rel, said, never in (("articles/decision-placement/index.html", "A calculation, not an experiment.", "Small sample"),
                                 ("zh/articles/decision-placement/index.html", "這是試算，不是實驗：", "樣本很小")):
            page = self.page(out, rel)
            self.assertEqual(1, page.count(said), rel)              # after the limits; over the article the key points say it
            self.assertIn("no model was run" if rel.startswith("articles") else "沒有跑模型", page.split('class="mtoc"')[0], rel)
            for title in (("Placements compared", "Results by case", "What the numbers say") if rel.startswith("articles") else ("比較的放法", "各情況的結果", "數字說什麼")):
                self.assertIn(">%s</h2>" % title, page, (rel, title))
            for former in ("Setups<", "Results by stage", "What we saw", "參加的組合", "各階段結果", "我們看到的"):
                self.assertNotIn(former, page, (rel, former))
            self.assertNotIn(never, page, rel)
            self.assertNotRegex(page, r"\bn ?[=＝] ?\d", rel)
            for word in ('class="run', 'id="corrections"', "#corrections", "Hidden tests", "0 agents", "0 個 agent", ">Agents</th>", "agent 數"):
                self.assertNotIn(word, page, (rel, word))
        listed = self.page(out, "articles/index.html")
        self.assertIn('<span class="tag-sample">Calculation</span>', listed)
        self.assertIn('<span class="tag-sample">試算</span>', self.page(out, "zh/articles/index.html"))
        self.assertIn("calculation, not an experiment", self.page(out, "articles/decision-placement/index.md"))
        for rel in ("articles/decision-placement/index.html", "zh/articles/decision-placement/index.html",
                    "articles/decision-placement/index.md", "zh/articles/decision-placement/index.md"):
            page = self.page(out, rel)
            for word in ("every run", "每一次的結果", "this experiment", "這個實驗", "Stage", "階段", "Setup", "組別", ">Model<", ">模型<",
                         ">Roles<", ">角色<", "Code of setup", "程式碼：組"):
                self.assertNotIn(word, page, (rel, word))
        for rel, mark in (("articles/decision-placement/index.html", "Calculation. "), ("zh/articles/decision-placement/index.html", "試算。")):
            page = self.page(out, rel)
            self.assertIn('<meta name="description" content="%s' % mark, page)
            self.assertIn('"description": "%s' % mark, page)
            self.assertNotIn('"headline": "%s' % mark, page)                  # the title says it already
        self.assertIn("): Calculation. No model was run", self.page(out, "llms.txt"))

    def test_a_calculation_with_placeholder_numbers_still_says_so_in_its_headline(self):
        out = self.build(dict(self.real(), sample=True))
        for rel, start in (("articles/decision-placement/index.html", "Placeholder numbers. A calculation"),
                           ("zh/articles/decision-placement/index.html", "示意數字. 試算：")):
            self.assertIn('"headline": "%s' % start, self.page(out, rel))

    def test_an_article_without_a_kind_is_still_an_experiment_and_a_wrong_kind_is_refused(self):
        page = self.page(self.build(sample()), "articles/%s/index.html" % sample()["id"])
        self.assertIn("Small sample", page)
        self.assertIn('class="run', page)
        for change in ({"kind": "guess"}, {"kind": "calculation", "pilot_runs": 1}):
            with self.assertRaises(site.BuildError):
                self.build(dict(self.real(), **change))

    def test_every_number_of_the_calculation_is_what_the_script_gives(self):
        spec = importlib.util.spec_from_file_location("simulate", os.path.join(ROOT, "docs", "experiments", "decision-placement", "simulate.py"))
        simulate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(simulate)
        data, placements = self.real(), {"A": "inline", "B": "separate", "C": "pointer"}
        metrics = {m["key"]: m["runs"] for m in data["metrics"]}
        for group, placement in placements.items():
            for stage, decisions in enumerate((3, 10)):
                context, sent = simulate.percent(placement, decisions)
                self.assertEqual(([context], [sent]), (metrics["context"][group][stage], metrics["sent"][group][stage]), (group, decisions))
        known = {v for n in (3, 10) for p in ("inline", "separate", "pointer", "injected") for v in simulate.percent(p, n)}
        known |= {simulate.percent("separate", 10, look=1)[0], simulate.percent("pointer", 10, follow=1)[0]}
        known |= {simulate.LOOK * 100, simulate.FOLLOW * 100}
        known |= {round(v) for v in known}                                   # the summary rounds 83.3 and 9.2
        texts = [t for field in ("summary",) for t in data[field].values()]
        texts += [x for field in ("findings", "limits") for lines in data[field].values() for x in lines]
        texts += [m["note"][key] for m in data["metrics"] for key in ("en", "zh")]
        for text in texts:
            for number in re.findall(r"(\d+(?:\.\d+)?)%", text):
                self.assertIn(float(number), known, (number, text))
        for text in data["summary"].values():                                # all three placements, not only the two dearer ones
            for placement in placements.values():
                self.assertIn("%d%%" % round(simulate.percent(placement, 10)[0]), text)
        for placement_text in (self.real()["findings"]["en"], self.real()["findings"]["zh"]):
            joined = " ".join(placement_text)
            for n in (3, 10):
                self.assertIn("+%s%%" % simulate.percent("injected", n)[1], joined)


if __name__ == "__main__":
    unittest.main()
