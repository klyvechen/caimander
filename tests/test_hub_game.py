import html
import json
import os
import re
import shutil
import tempfile
import unittest

from caimander.hub import articles, game, hans, site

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
        cls.json = read(out, "articles", "xiangqi", "game.json")
        cls.text = read(out, "articles", "xiangqi", "record.txt")
        cls.listed = {"en": read(out, "articles", "index.html"), "zh": read(out, "zh", "articles", "index.html")}

    def test_the_list_shows_the_short_card_and_the_article_keeps_its_summary(self):
        for lang, page, one in (("en", self.en, "One unfinished game"), ("zh", self.zh, "只有一盤、沒有下完")):
            card, full = self.article["card"][lang], self.article["summary"][lang]
            self.assertIn(one, card)
            self.assertLess(len(card), len(full))
            self.assertIn(html.escape(card), self.listed[lang])
            self.assertNotIn(html.escape(full), self.listed[lang])
            self.assertIn(html.escape(full), page)

    def test_notation(self):
        # every recorded WXF move (pyffish wrote them) comes out of our own converter
        before = game.START
        for p in self.data["plies"]:
            self.assertEqual(p["wxf"], game.notation(before, p["move"], "en"), p["n"])
            before = p["fen"]
        self.assertEqual("炮二平五", hans.strip(game.values(self.data, "zh")["move1"]))
        self.assertEqual("馬８進７", hans.strip(game.values(self.data, "zh")["move2"]))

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
        said = next(s for s in self.article["sections"] if s["id"] == "seen")["p"]["zh"][0]
        for n in picked:
            self.assertRegex(said, r"第 [0-9、]*\b%d\b[0-9、]* 步" % n)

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

    def test_the_title_and_the_place_of_the_rule(self):
        self.assertIn('<span class="phrase">走法</span>', self.zh)
        player = self.zh[self.zh.index('<div class="xq-player" data-note="這一步的解說">'):]
        self.assertNotIn("固定規則", player[:player.index("</div><p ")])      # the explanation, added inside, comes before the rule
        self.assertIn("固定規則", player)

    def test_the_safety_stops(self):
        stopped = [b["safety_stops"] for b in self.data["blocked"]] + [p.get("safety_stops", 0) for p in self.data["plies"]]
        self.assertEqual(5, sum(stopped))
        self.assertEqual([27], [p["n"] for p in self.data["plies"] if p.get("safety_stops")])
        self.assertIn("共 5 次：第 25 步 2 次、第 27 步 1 次、第 31 步 2 次", self.text)
        self.assertIn("共 5 次：第 25、27、31 步", self.zh)
        self.assertIn("中止一次", self.article["notes"]["27"]["zh"])

    def test_the_interrupted_moves(self):
        self.assertEqual([11, 25, 27, 31], [c["ply"] for c in self.data["continuations"]])
        for c in self.data["continuations"]:
            self.assertIn(c["text"]["zh"], self.text)
        self.assertIn("第 11、25、27、31 步", self.zh)
        self.assertIn("第 11、25、27、31 步", self.text)
        for where in (self.article["notes"]["27"]["zh"], self.article["sections"][[s["id"] for s in self.article["sections"]].index("seen2")]["p"]["zh"][0]):
            self.assertIn("條件和其他步不同", where)
        self.assertIn("條件和其他步不同", self.article["points"]["zh"][-1])

    def test_the_time_and_token_caveat(self):
        first = self.data["plies"][10]
        for part in (str(first["seconds"]), str(first["output_tokens"]), "不能拿來比快慢"):
            self.assertIn(part, self.data["timing_note"]["zh"])
            self.assertIn(part, self.article["notes"]["11"]["zh"] if part[0].isdigit() else self.zh)
        self.assertIn(self.data["timing_note"]["zh"], self.text)
        self.assertEqual(0, sum(p["tool_calls"] for p in self.data["plies"]))     # "the record shows none was used"

    def test_the_sentence_over_the_board(self):
        # "from move 25 on Claude gave no explanation", and only those moves have none
        silent = [p["n"] for p in self.data["plies"] if not p["explanation"]]
        self.assertEqual([p["n"] for p in self.data["plies"] if p["side"] == "w" and p["n"] >= 25], silent)
        self.assertIn("第 25 步起 Claude 沒有寫解說", self.zh)

    def test_the_record_has_nothing_private(self):
        for text in (read(FOLDER, "game.json"), self.json, self.text):
            for word in ("/Users", "/home/", "session", "codex_used", "rate_limit", "使用者"):
                self.assertNotIn(word, text)
            self.assertNotRegex(text, r"[0-9]+ ?%|[0-9]+k token|@[a-z]")

    def test_every_prompt_rebuilds_the_record(self):
        moves, before = [], game.START
        for p in self.data["plies"]:
            for prompt in p["prompts"]:
                self.assertEqual(before.split()[0], re.search(r"^FEN: (\S+) ([wb]) ", prompt, re.M)[1], p["n"])
                self.assertEqual(p["side"], re.search(r"^FEN: \S+ ([wb]) ", prompt, re.M)[1], p["n"])
                past = re.search(r"到目前為止的著法（共 (\d+) 步）：(.*)$", prompt, re.M)
                self.assertEqual(moves or ["（還沒有）"], past[2].split(), p["n"])
                self.assertEqual(p["n"] - 1, int(past[1]))
            self.assertEqual(1 + len(p["rejected"]), len(p["prompts"]), p["n"])
            moves.append(p["move"])
            before = p["fen"]
        self.assertEqual(30, len(moves))
        self.assertEqual([25, 31], [b["ply"] for b in self.data["blocked"]])
        for b in self.data["blocked"]:      # asked of the position after the move before
            fen = self.data["plies"][b["ply"] - 2]["fen"]
            self.assertIn("FEN: %s " % fen.split()[0], b["prompt"])
            self.assertIn("（共 %d 步）：%s\n" % (b["ply"] - 1, " ".join(moves[:b["ply"] - 1])), b["prompt"])
            self.assertIn(b["prompt"], self.text)
            self.assertNotIn(b["prompt"].split("\n")[0], self.zh)

    def test_every_big_mistake_has_a_note(self):
        moves = game.values(self.data, "zh")
        big = [p["n"] for p in self.data["plies"] if game.comment(p, moves, "zh").startswith("大失誤")]
        self.assertEqual([14, 17, 22, 26, 27, 28], big)
        self.assertLessEqual({str(n) for n in big}, set(self.article["notes"]))
        ply27 = self.data["plies"][26]             # the note on 26: Red's first choice next takes nothing
        self.assertNotIn(ply27["engine_best"][2:], game.grid(self.data["plies"][25]["fen"]))

    def test_the_comment_is_the_rule(self):
        moves = game.values(self.data, "zh")
        kinds = []
        for p in self.data["plies"]:
            loss = p["score_best"] - p["red_score"] if p["side"] == "w" else p["score_best"] + p["red_score"]
            if p["move"] == p["engine_best"]:
                want = "和引擎首選一樣。"
            elif loss < 50:
                want = "和首選差不多。"
            else:
                want = ("小虧" if loss < 200 else "大失誤") + "，首選是 %s。" % moves["best%d" % p["n"]]
            self.assertEqual(want, game.comment(p, moves, "zh"), p["n"])
            kinds.append(want[:2])
        self.assertEqual(30, self.zh.count("<b>引擎點評</b>"))
        base = dict(self.data["plies"][0], move="b0c2", red_score=0)
        for loss, start in ((49, "和首"), (50, "小虧"), (199, "小虧"), (200, "大失")):
            self.assertTrue(game.comment(dict(base, score_best=loss), moves, "zh").startswith(start), loss)

    def test_downloads(self):
        self.assertEqual(self.data, json.loads(self.json))
        for p in self.data["plies"]:
            for part in p["prompts"] + [p["explanation"], p["fen"]] + [r["explanation"] for r in p["rejected"]]:
                self.assertIn(part, self.text, p["n"])
        for part in self.data["rules"] + [self.data["system_prompt"], "claude-opus-5-5", "gpt-6.3-astra", "reasoning_extraction", "事後"]:
            self.assertIn(part, self.text)
        for page, root in ((self.zh, "../../../"), (self.en, "../../")):
            for name in ("game.json", "record.txt"):
                self.assertIn('href="%sarticles/xiangqi/%s" download' % (root, name), page)
            self.assertNotIn(self.data["system_prompt"], page)        # prompts are in the files, not on the page
            self.assertNotIn("到目前為止的著法", page)

    def test_a_bad_record_is_refused(self):
        for key, value in (("fen", "x"), ("move", "a1\">"), ("red_score", "1")):
            data = json.loads(json.dumps(self.data))
            data["plies"][3][key] = value
            self.assertFalse(game.check(data), key)


if __name__ == "__main__":
    unittest.main()
