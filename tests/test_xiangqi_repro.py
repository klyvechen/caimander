"""The published programs of the xiangqi notes (docs/experiments/xiangqi/) write the same prompts as the games used: every
recorded prompt is rebuilt from the record. Standard library only; the rules library and the engine are not needed."""
import importlib.util
import json
import os
import unittest

from tests.test_hub_game import ROOT, read

spec = importlib.util.spec_from_file_location("xiangqi_prompt", os.path.join(ROOT, "docs", "experiments", "xiangqi", "prompt.py"))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
START = "rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR w - - 0 1"


class PromptTest(unittest.TestCase):
    def rebuilt(self, plies, past=(), fen=START, **how):
        past = list(past)
        for ply in plies:
            said = ply["prompts"][0]
            sentence = how.get(ply["side"], "none")
            self.assertEqual(said, p.prompt(fen, past, "注意：你現在正被將軍！" in said, ply["side"], p.SENTENCE[sentence], first_game=how.get("first", False)),
                             "move %d" % ply["n"])
            past.append(ply["move"])
            fen = ply["fen"]
        return len(plies)

    def test_every_recorded_prompt_is_rebuilt(self):
        first = json.loads(read(ROOT, "articles", "xiangqi", "game.json"))
        second = json.loads(read(ROOT, "articles", "xiangqi-look-ahead", "game.json"))
        extra = {x["key"]: x["plies"] for x in second["extra"]}
        third = second["plies"]
        self.assertEqual(30, self.rebuilt(first["plies"], first=True))
        self.assertEqual(54, self.rebuilt(third, w="ahead", b="ahead"))
        self.assertEqual(4, self.rebuilt(extra["x"], [x["move"] for x in third], third[-1]["fen"], b="ahead"))
        self.assertEqual(10, self.rebuilt(extra["g4"], b="ahead"))
        self.assertEqual(16, self.rebuilt(extra["g5"], b="check"))
        self.assertEqual(p.SYSTEM, first["system_prompt"])


if __name__ == "__main__":
    unittest.main()
