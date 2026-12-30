"""The published programs of the xiangqi notes (docs/experiments/xiangqi/) write the same prompts as the games used: every
recorded prompt is rebuilt from the record. Standard library only; the rules library and the engine are not needed."""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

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


class OneFolderOneGameTest(unittest.TestCase):
    def test_a_game_never_goes_on_with_other_prompts(self):
        folder = os.path.join(ROOT, "docs", "experiments", "xiangqi")
        rules = types.SimpleNamespace(start_fen=lambda v: START)       # stands in for pyffish, which the tests do not need
        with mock.patch.dict(sys.modules, {"pyffish": rules}), mock.patch.object(sys, "path", [folder] + sys.path), \
                mock.patch.object(sys, "dont_write_bytecode", True), tempfile.TemporaryDirectory() as work:
            for name in ("common", "prompt"):
                sys.modules.pop(name, None)
            found = importlib.util.spec_from_file_location("xiangqi_play", os.path.join(folder, "play.py"))
            play = importlib.util.module_from_spec(found)
            found.loader.exec_module(play)
            state = os.path.join(work, "game.json")
            for how in ({"how": {"first_game": True, "red": "none", "black": "none"}}, {}):      # another kind, and an unknown one
                with open(state, "w", encoding="utf-8") as f:
                    json.dump(dict(how, moves=["h3e3"], plies=[], fouls={"w": 0, "b": 0}, result=None), f)
                before = read(state)
                with mock.patch.object(play.c, "Engine") as engine, mock.patch.object(play.c, "ask") as ask, \
                        contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(2, play.main(["--engine", "none", "--dir", work, "--black", "ahead"]))
                self.assertIn("--dir", out.getvalue())
                self.assertEqual((0, 0, before), (engine.call_count, ask.call_count, read(state)))
            for name in ("common", "prompt"):
                sys.modules.pop(name, None)


class NotShippedTest(unittest.TestCase):
    def test_pyffish_is_in_no_package_dependency_or_workflow(self):
        """It is under the GPL-3: the programs that load it are read and run by the reader, and nothing of ours installs or ships it."""
        named = [os.path.join(ROOT, "pyproject.toml")]
        for top in (".github", "caimander", "hub_service", "deploy", "scripts", "site"):
            for folder, _, files in os.walk(os.path.join(ROOT, top)):
                named += [os.path.join(folder, n) for n in files if n.endswith((".py", ".yml", ".yaml", ".toml", ".sh", ".txt", ".service"))]
        for path in named:
            with open(path, encoding="utf-8", errors="replace") as f:
                self.assertNotIn("pyffish", f.read(), os.path.relpath(path, ROOT))


if __name__ == "__main__":
    unittest.main()
