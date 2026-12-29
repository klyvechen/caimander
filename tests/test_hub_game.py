import json
import os
import re
import shutil
import tempfile
import unittest

from caimander.hub import articles, game, site

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = os.path.join(ROOT, "articles", "xiangqi")


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


class GameArticleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = game.load(os.path.join(FOLDER, "game.json"))
        cls.article = json.loads(read(FOLDER, "article.json"))
        out = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, out)
        site.build([], out, os.path.join(ROOT, "site", "templates"), "klyvechen/caimander", "https://caimander.com", articles.load(os.path.join(ROOT, "articles")))
        cls.zh = read(out, "zh", "articles", "xiangqi", "index.html")
        cls.en = read(out, "articles", "xiangqi", "index.html")

    def test_notation(self):
        # every recorded WXF move (pyffish wrote them) comes out of our own converter
        before = game.START
        for p in self.data["plies"]:
            self.assertEqual(p["wxf"], game.notation(before, p["move"], "en"), p["n"])
            before = p["fen"]
        self.assertEqual("炮二平五", game.values(self.data, "zh")["move1"])
        self.assertEqual("馬８進７", game.values(self.data, "zh")["move2"])

    def test_the_positions_follow_the_moves(self):
        before = game.grid(game.START)
        for p in self.data["plies"]:
            before[p["move"][2:]] = before.pop(p["move"][:2])
            self.assertEqual(before, game.grid(p["fen"]), p["n"])

    def test_the_two_examples_hold(self):
        plies = self.data["plies"]
        at = lambda n: plies[n - 1]
        self.assertEqual(at(23)["move"][2:], at(22)["move"][2:])            # the rook of move 22 is taken at once
        self.assertEqual(at(28)["engine_best"][2:], at(27)["move"][2:])     # the engine takes the rook of move 27
        self.assertNotEqual(at(28)["move"], at(28)["engine_best"])
        self.assertEqual("", at(27)["explanation"])

    def test_every_given_away_piece_has_a_note(self):
        picked = game.given_away(self.data)
        self.assertEqual([14, 17, 22, 27], picked)
        self.assertLessEqual({str(n) for n in picked}, set(self.article["notes"]))
        summary = self.article["summary"]["zh"]
        for n in picked:
            self.assertRegex(summary, r"第 [0-9、]*\b%d\b[0-9、]* 步" % n)

    def test_numbers_in_the_text_come_from_the_record(self):
        # no score or move is typed into the article: they are {placeholders}
        text = json.dumps([self.article[k] for k in ("title", "summary", "sections", "notes")], ensure_ascii=False)
        text = re.sub(r"https://[^\"]+", "", text)
        self.assertEqual([], re.findall(r"[+-][0-9]{2,}|[車馬炮][一二三四五六七八九１-９][進退平]", text))
        self.assertIn("+504", self.zh)
        self.assertIn("未下完，第 %d 步停" % len(self.data["plies"]), self.zh)

    def test_page(self):
        for page in (self.zh, self.en):
            self.assertEqual(len(self.data["plies"]), page.count('<li id="m'))     # every move is text, with or without JS
            self.assertEqual(1, page.count('<div class="xq-frame">'))            # without JS one board shows: the last
            self.assertEqual(1, page.count('class="tag-sample"'))                 # the line under the title, once
            self.assertNotIn(" style=", page)                                     # the site's CSP has no inline style
            self.assertNotRegex(page, r"\{(move|best|before|after)[0-9]")
        for p in self.data["plies"]:
            self.assertTrue(p["explanation"] in self.zh, p["n"])
        self.assertEqual(sum(not p["explanation"] for p in self.data["plies"]), self.zh.count("無解說（"))

    def test_the_sentence_over_the_board(self):
        # "from move 25 on Claude gave no explanation", and only those moves have none
        silent = [p["n"] for p in self.data["plies"] if not p["explanation"]]
        self.assertEqual([p["n"] for p in self.data["plies"] if p["side"] == "w" and p["n"] >= 25], silent)
        self.assertIn("第 25 步起 Claude 沒有寫解說", self.zh)

    def test_the_record_has_nothing_private(self):
        text = read(FOLDER, "game.json")
        for word in ("/Users", "/home/", "session", "codex_used", "rate_limit"):
            self.assertNotIn(word, text)

    def test_a_bad_record_is_refused(self):
        for key, value in (("fen", "x"), ("move", "a1\">"), ("red_score", "1")):
            data = json.loads(json.dumps(self.data))
            data["plies"][3][key] = value
            self.assertFalse(game.check(data), key)


if __name__ == "__main__":
    unittest.main()
