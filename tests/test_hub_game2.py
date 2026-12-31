"""The second game note: its numbers are worked out from the two records and checked here the other way round."""
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import types
import unittest
from unittest import mock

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

    def test_the_key_points_stand_first_with_the_numbers_of_the_second_scoring(self):
        again = json.loads(read(ROOT, "docs", "experiments", "xiangqi", "rescore.json"))["games"]
        embedded = json.loads(read(ROOT, "articles", "xiangqi-look-ahead", "game.json"))["rescore"]["games"]
        self.assertEqual({k: {str(r["n"]): [r["loss"], r["red_score"]] for r in v["plies"]} for k, v in again.items()}, embedded)
        head = self.pages["zh"].split('class="mtoc"')[0]
        self.assertEqual(4, re.search(r'<ul class="points">(.*?)</ul>', head, re.S).group(1).count("<li>"))
        def figures(game, side, upto):
            rows = [r for r in again[game]["plies"] if r["side"] == side and r["n"] <= upto]
            return [r["n"] for r in rows if r["loss"] >= 200], "%.1f" % (sum(min(1000, r["loss"]) for r in rows) / len(rows))
        self.assertEqual((([17, 27], "107.5"), ([14, 22, 26, 28], "153.1")), (figures("game1", "w", 30), figures("game1", "b", 30)))
        self.assertEqual((([], "28.3"), ([], "23.1")), (figures("game3", "w", 30), figures("game3", "b", 30)))
        self.assertEqual(([43, 49, 53], [50, 54]), (figures("game3", "w", 54)[0], figures("game3", "b", 54)[0]))
        for said in ("都看不出差別", "Claude 2→0、Astra 4→0", "A（先推三步）最低", "只有 12 題、一種棋、兩個模型"):
            self.assertIn(said, head)
        page = self.pages["zh"]
        for said in ("紅方 107.5→28.3，黑方 153.1→23.1", "Claude 有 3 次、Astra 2 次大失誤（當時算是各 2 次）", "<td>106.5</td>", "<td>151.6</td>", "<td>107.5</td>", "約 4.5 兵（當時算 4.9）", "重算這步虧 251 分"):
            self.assertIn(said, page)

    def test_the_paired_test_comes_out_of_its_answers(self):
        folder = os.path.join(ROOT, "docs", "experiments", "xiangqi")
        published = json.loads(read(folder, "pairs-scores.json"))
        rows = json.loads(read(folder, "pairs-results.json"))
        self.assertEqual(144, len(rows))
        rules = types.SimpleNamespace(start_fen=lambda v: "")      # stands in for pyffish: only the counting is used
        with mock.patch.dict(sys.modules, {"pyffish": rules}), mock.patch.object(sys, "path", [folder] + sys.path), \
                mock.patch.object(sys, "dont_write_bytecode", True):
            for name in ("common", "prompt"):
                sys.modules.pop(name, None)
            found = importlib.util.spec_from_file_location("xiangqi_pairs", os.path.join(folder, "pairs.py"))
            pairs = importlib.util.module_from_spec(found)
            found.loader.exec_module(pairs)
            for name in ("common", "prompt"):
                sys.modules.pop(name, None)
        loss = {(int(k.split()[0]), k.split()[1]): v for k, v in published["losses"].items()}
        counted = json.loads(json.dumps(pairs.variants(rows, loss)))
        self.assertEqual({k: published[k] for k in counted}, counted)
        embedded = json.loads(read(ROOT, "articles", "xiangqi-look-ahead", "game.json"))["pairs"]
        self.assertEqual({k: published[k] for k in embedded}, embedded)
        ways = {a: counted["all"]["GPT-6.3 Astra " + a]["against_base"] for a in ("A_ahead", "B_check", "C_xhigh", "D_list")}
        self.assertTrue(all(w["p"] > 0.0125 for w in ways.values()))
        self.assertEqual([-36.1, -16.4, -7.7, -66.5], [w["mean_change"] for w in ways.values()])
        for said in ("<td>A：先推三步</td>" if False else "A：先推三步", "-36.1", "-66.5", "-39.4", "38 步有 8 步差超過 20"):
            self.assertIn(said, self.pages["zh"])

    def test_later_play_is_counted_on_its_own(self):
        pieces = {x["key"]: x for x in json.loads(read(ROOT, "articles", "xiangqi-look-ahead", "game.json"))["extra"]}
        big = lambda x: sum(max(0, min(1000, p["score_best"] - (1 if p["side"] == "w" else -1) * p["red_score"])) >= 200 for p in x["plies"])
        self.assertEqual([(4, 59, 1), (10, 11, 0), (16, 17, 0)], [(len(pieces[k]["plies"]), pieces[k]["stopped_at"], big(pieces[k])) for k in ("x", "g4", "g5")])
        page = self.pages["zh"]
        self.assertIn("紅方大失誤 1 次、平均虧分 505.0（每步最多算 1000），黑方 0 次、0.0", page)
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
        self.assertEqual(["xiangqi-play", "xiangqi-look-ahead", "xiangqi", "decision-placement", "roommeter"], re.findall(r'href="([a-z0-9-]+)/"', self.listed.split("<main")[1]))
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
