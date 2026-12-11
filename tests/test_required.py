"""M10: only agents matching status_required are warned about when their status file is missing."""
import unittest

from caimander import collect, config
from caimander.sources.base import AgentSnapshot

STATES = [AgentSnapshot("m", name, state="working") for name in ("demo-pm", "ceo", "worker-1", "pm-notes")]


def missing(*args):
    return sorted(s.agent for s in collect.merge([], STATES, *args) if s.error == "missing")


class RequiredTest(unittest.TestCase):
    def test_default(self):
        self.assertEqual(("*-pm", "ceo"), config.Config("m", (), {}).status_required)
        self.assertEqual(["ceo", "demo-pm"], missing())

    def test_custom_and_empty(self):
        self.assertEqual(["worker-1"], missing(("worker-*",)))
        self.assertEqual(["ceo", "pm-notes"], missing(("ceo", "pm-?otes")))
        self.assertEqual([], missing(()))

    def test_others_keep_their_state(self):
        shown = {s.agent: s for s in collect.merge([], STATES, ())}
        self.assertEqual({"working"}, {s.state for s in shown.values()})
        self.assertEqual(4, len(shown))

    def test_validation(self):
        self.assertEqual(("a*", "b?"), config._required(["a*", "b?"]))
        self.assertEqual((), config._required([]))
        for bad in ("*-pm", None, 5, [1], ["A*"], ["a b"], ["[ab]"], ["a/b"], [""], ["x" * 65], [["a"]], {"a": 1}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                config._required(bad)


if __name__ == "__main__":
    unittest.main()
