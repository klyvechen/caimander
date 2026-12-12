"""Every config field lands where it belongs, with all of them set at once."""
import json
import os
import tempfile
import unittest

from caimander import config

TEMPLATE = "https://relay.example.com/c/w/COMPOSE-TOKEN?project={project}&owner={owner}&task={task}"


class AllFieldsTest(unittest.TestCase):
    def load(self, doc):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "config.json")
            with open(path, "w") as f:
                json.dump(doc, f)
            return config.load(path)

    def test_reply_url_and_status_required_are_not_swapped(self):
        c = self.load({"reply_url": TEMPLATE, "status_required": ["*-lead"], "lang": "zh-Hant",
                       "local_no_token": True, "projects": {"demo": {"owner": "demo-pm"}}})
        self.assertEqual(TEMPLATE, c.reply_url)
        self.assertEqual(("*-lead",), c.status_required)
        self.assertEqual({"demo": "demo-pm"}, c.owners)
        self.assertEqual(("zh-Hant", True), (c.lang, c.local_no_token))
        self.assertIn("task=t1", config.reply_link(c, "demo", "t1"))

    def test_defaults_with_an_empty_file(self):
        c = self.load({})
        self.assertEqual("", c.reply_url)
        self.assertEqual(config.DEFAULT_REQUIRED, c.status_required)

    def test_placeholder_after_a_fragment_is_refused(self):
        with self.assertRaises(ValueError):
            self.load({"reply_url": "https://relay.example.com/c#?x={project}"})


if __name__ == "__main__":
    unittest.main()
