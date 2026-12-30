"""Both languages have every message, render without a missing key, and English has no CJK."""
import sys
import subprocess
import glob
import os
import re
import string
import unittest
from datetime import date, datetime, timedelta, timezone

from caimander import answers, board, config, i18n, spec
from caimander.collect import Collected
from caimander.sources.base import AgentSnapshot

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CJK = re.compile("[　-ヿ㐀-鿿豈-﫿＀-￯]")
NOW = datetime(2026, 12, 11, 14, 32, tzinfo=timezone.utc)


def fields(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def task(task_id, status, title="A task title that is long enough to be cut off on the card face"):
    return {"id": task_id, "title": title, "desc": "what to decide", "status": status, "shots": []}


def pages():
    """Both pages, with every state, error, level and note a board can show."""
    old = NOW - timedelta(days=3)
    agents = [AgentSnapshot("box", "a-%s" % state, "demo", state, [], NOW)
              for state in ("working", "idle", "blocked", "done", None)]
    tasks = [task("t%d" % i, "done") for i in range(11)] + [task("w", "waiting"), task("d", "doing")]
    agents.append(AgentSnapshot("box", "lead", "demo", "working", tasks, old, None, True, True))
    agents += [AgentSnapshot("box", name, error=error)
               for name, error in (("b1", "bad"), ("b2", "bad"), ("u1", "unsupported"), ("m1", "missing"))]
    agents.append(AgentSnapshot("box", "solo", "other", "idle", [task("x", "todo")], NOW))
    data = Collected(agents, ("note",), 1, NOW)
    usage = board.Usage(2 * 10 ** 6, 10 ** 6, 5000, {"demo": 900, "other": 10}, {"demo": 10 ** 7},
                        {"demo": [(date(2026, 12, 7), 5)]}, {"demo": {"w": {"lead": 5}, None: {"lead": 5}}},
                        {"gone"}, 1, 2, ())
    info = {"demo": config.Info("A demo", (("github", "example.com", "https://example.com/x"),))}
    budgets = {"demo": 500, "other": 10 ** 6}
    shots = lambda t: ["/shot"] if t["id"] == "w" else []
    yield board.render_board(data, budgets, usage, "/b/x/", shots)
    yield board.render_board(data, {}, None)
    yield board.render_board(Collected([], (), 0, NOW), {})
    for name in ("demo", "other"):
        yield board.render_project(data, name, budgets, usage, "/b/x/", shots, info.get(name))
        yield board.render_project(data, name, {}, None)


class I18nTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_lang("en")

    def test_tables_match(self):
        en = {k for k in i18n.EN if not k.endswith(".one")}
        self.assertEqual(en, set(i18n.ZH))
        for key, text in i18n.EN.items():
            plain = key[:-4] if key.endswith(".one") else key
            extra = {"n"} if key.endswith(".one") else set()  # "1 card" needs no {n}
            self.assertEqual(fields(i18n.ZH[plain]), fields(text) | (extra & fields(i18n.ZH[plain])), key)

    def test_every_key_in_the_code_exists(self):
        for path in glob.glob(os.path.join(ROOT, "caimander", "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as f:
                for key in re.findall(r'\bt\("([a-z0-9_.]+)"[,)]', f.read()):
                    self.assertIn(key, i18n.EN, path)

    def test_both_languages_render(self):
        for lang in i18n.LANGS:
            i18n.set_lang(lang)
            for page in pages():  # a missing key raises KeyError
                self.assertIn('<html lang="%s">' % lang, page)
                if lang == "en":
                    self.assertEqual(None, CJK.search(page), CJK.search(page) and page[CJK.search(page).start() - 80:][:160])

    def test_english_numbers_dates_and_plurals(self):
        i18n.set_lang("en")
        self.assertEqual(("1.20M", "408.6k", "Mon Dec 7"),
                         (i18n.tokens(1200000), i18n.tokens(408600), i18n.weekday_day(date(2026, 12, 7))))
        self.assertEqual(("1 card", "0 cards"), (i18n.t("n.cards", n=1), i18n.t("n.cards", n=0)))
        with self.assertRaises(KeyError):
            i18n.t("no.such.key")

    def test_token_units(self):
        for lang in i18n.LANGS:
            i18n.set_lang(lang)
            for fmt in (i18n.tokens, i18n.total):
                self.assertEqual(["999.9k", "1.00M", "2.14M"], [fmt(n) for n in (999900, 1000000, 2140000)])
            self.assertIn("1,000k = 1M", i18n.t("footer"))

    def test_titles_are_cut_by_width(self):
        self.assertEqual("x" * 38, board.cut("x" * 38, 38))
        self.assertEqual("x" * 37 + "…", board.cut("x" * 39, 38))
        self.assertEqual("中" * 19, board.cut("中" * 19, 38))
        self.assertEqual("中" * 18 + "…", board.cut("中" * 20, 38))

    def test_simplified_is_made_from_traditional_and_never_converts_what_is_filled_in(self):
        self.addCleanup(i18n.set_lang, "en")
        i18n.set_lang("zh-Hans")
        self.assertEqual("到 專案檔案 回复", i18n.t("card.reply_to", who="專案檔案"))       # the name stays as written
        self.assertEqual("config: 最外层必须是对象", i18n.t("config.top"))

    def test_the_simplified_table_is_not_paid_for_by_the_other_languages(self):
        code = ("import sys\nfrom caimander import i18n\nimport caimander.guard.cli\n"
                "for lang in ('en', 'zh-Hant'):\n    i18n.set_lang(lang); i18n.t('config.top')\n"
                "assert 'caimander.zhhans' not in sys.modules\n"
                "i18n.set_lang('zh-Hans'); assert i18n.t('config.top') == 'config: 最外层必须是对象'\n")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        done = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True)
        self.assertEqual(0, done.returncode, done.stderr.decode())

    def test_what_an_agent_reads_by_its_opening_is_not_converted(self):
        self.addCleanup(i18n.set_lang, "en")
        i18n.set_lang("zh-Hans")
        line = i18n.t("ask.lost_line", id="pick")
        self.assertEqual("%s card=pick" % answers.PREFIX, line)
        self.assertEqual("没有 caimander 加的条目，没有要改的。", i18n.t("guard.nothing_to_remove"))
        self.assertEqual("条目", i18n.t("app.privacy.col.what"))

    def test_language_choice(self):
        self.assertEqual("zh-Hant", i18n.from_env({"LANG": "zh_TW.UTF-8"}))
        self.assertEqual("en", i18n.from_env({"LANG": "ja_JP.UTF-8"}))
        self.assertEqual("en", i18n.from_env({}))
        for value in ("zh_CN.UTF-8", "zh_SG.UTF-8", "zh-Hans", "zh_Hans_CN"):
            self.assertEqual("zh-Hans", i18n.from_env({"LANG": value}), value)
        for value in ("zh_HK.UTF-8", "zh_Hant_TW", "zh"):
            self.assertEqual("zh-Hant", i18n.from_env({"LANG": value}), value)
        i18n.set_lang("zh-Hant")
        self.assertEqual("最外層必須是物件", spec.parse(b"[]", "a").error)
        i18n.set_lang("en")
        self.assertEqual("top level must be an object", spec.parse(b"[]", "a").error)


if __name__ == "__main__":
    unittest.main()
