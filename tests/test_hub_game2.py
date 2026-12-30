"""The second game note: its numbers are worked out from the two records and checked here the other way round."""
import json
import os
import re
import shutil
import tempfile
import unittest

from caimander.hub import articles, game, site
from tests.test_hub_game import ROOT, read


def plies(name):
    return json.loads(read(ROOT, "articles", name, "game.json"))["plies"]


def losses(name, side, upto):
    sign = 1 if side == "w" else -1
    return {p["n"]: max(0, min(1000, p["score_best"] - sign * p["red_score"])) for p in plies(name)[:upto] if p["side"] == side}


class SecondGameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, out)
        site.build([], out, os.path.join(ROOT, "site", "templates"), "klyvechen/caimander", "https://caimander.com", articles.load(os.path.join(ROOT, "articles")))
        cls.pages = {L: read(out, *(p + ["articles", "xiangqi-look-ahead", "index.html"])) for L, p in (("en", []), ("zh", ["zh"]), ("hans", ["zh-hans"]))}
        cls.text = read(out, "articles", "xiangqi-look-ahead", "record.txt")
        cls.listed = read(out, "zh", "articles", "index.html")

    def test_the_key_points_stand_first_with_the_numbers_of_the_records(self):
        head = self.pages["zh"].split('class="mtoc"')[0]
        self.assertEqual(4, head.count("<li><b>") + head.count("<li>正在"))
        for name, side, big, mean in (("xiangqi", "w", 2, "106.5"), ("xiangqi", "b", 4, "151.6"), ("xiangqi-look-ahead", "w", 0, "24.3"), ("xiangqi-look-ahead", "b", 0, "19.6")):
            found = losses(name, side, 30)
            self.assertEqual((big, mean), (sum(v >= 200 for v in found.values()), "%.1f" % (sum(found.values()) / len(found))))
        self.assertIn("Claude 2→0、Astra 4→0", head)
        self.assertIn("106.5→24.3、151.6→19.6", head)
        later = {side: [n for n, v in losses("xiangqi-look-ahead", side, 54).items() if v >= 200] for side in "wb"}
        self.assertEqual({"w": [43, 53], "b": [50, 54]}, later)
        self.assertIn("31 步以後兩邊各出現 2 次大失誤", head)

    def test_later_play_is_counted_on_its_own(self):
        pieces = {x["key"]: x for x in json.loads(read(ROOT, "articles", "xiangqi-look-ahead", "game.json"))["extra"]}
        big = lambda x: sum(max(0, min(1000, p["score_best"] - (1 if p["side"] == "w" else -1) * p["red_score"])) >= 200 for p in x["plies"])
        self.assertEqual([(4, 59, 1), (10, 11, 0), (16, 17, 0)], [(len(pieces[k]["plies"]), pieces[k]["stopped_at"], big(pieces[k])) for k in ("x", "g4", "g5")])
        page = self.pages["zh"]
        self.assertIn("紅方大失誤 1 次、平均虧分 503.5（每步最多算 1000），黑方 0 次、1.5", page)
        self.assertIn("只下了 10 步，第 11 步中止；大失誤 0 次", page)
        self.assertIn("下了 16 步，第 17 步中止；大失誤 0 次", page)
        for title in ("延長賽", "第四局", "第五局"):
            self.assertIn("## %s（另一段" % title, self.text)

    def test_the_token_tables(self):
        tokens = game.tokens(dict(game.load(os.path.join(ROOT, "articles", "xiangqi-look-ahead", "game.json")), other={"plies": plies("xiangqi")}))
        self.assertEqual((22475, 881, 775, 22453, 701, 687), tuple(tokens[k][x] for k in ("tok1", "tok3") for x in ("input", "output", "think")))
        for side, name, numbers in (("w", "Claude Opus 5.5", ("2,155", "3,082")), ("b", "GPT-6.3 Astra", ("940", "701"))):
            own = [[p["output_tokens"] for p in plies(g)[:30] if p["side"] == side] for g in ("xiangqi", "xiangqi-look-ahead")]
            self.assertEqual(list(numbers), ["{:,}".format(round(sum(v) / len(v))) for v in own])
            for lang, label in (("zh", "平均每手（含退回重問）"), ("en", "per move (repeats included)"), ("hans", "平均每手（含退回重问）")):
                row = self.pages[lang].split("<th scope=\"row\">%s" % name)[1].split("</tr>")[0]
                self.assertIn("<td>%s</td><td>%s</td>" % numbers, row, (lang, name))
                self.assertIn(label, self.pages[lang])
        for number in ("881", "22,475", "22,453"):                          # per request, in the larger table
            self.assertIn("<td>%s</td>" % number, self.pages["zh"])

    def test_newest_first_and_the_two_notes_link_each_other(self):
        self.assertEqual(["xiangqi-look-ahead", "xiangqi", "decision-placement", "roommeter"], re.findall(r'href="([a-z0-9-]+)/"', self.listed.split("<main")[1]))
        self.assertIn('href="../xiangqi/"', self.pages["zh"])
        self.assertIn('href="../xiangqi/#moves"', self.pages["zh"])

    def test_moves_only_and_nothing_private(self):
        for page in self.pages.values():
            self.assertNotIn("无解说（第", page)
            self.assertNotIn("無解說（第", page)
        source = read(ROOT, "articles", "xiangqi-look-ahead", "game.json")
        for text in [source, self.text] + list(self.pages.values()):
            self.assertNotRegex(text, r"/Users/|/private/|\.codex|session_id|request_id|req_0|msg_0|停止點.{0,6}[0-9]|[0-9]+\s?%")


if __name__ == "__main__":
    unittest.main()
