"""M9: links to an outside messenger, built from the config only."""
import unittest
from datetime import datetime, timezone

from caimander import board, config, i18n
from caimander.sources.base import AgentSnapshot

BASE = "https://relay.example.com/c/w/compose-token"
URL = BASE + "?project={project}&owner={owner}&task={task}"
NOW = datetime(2026, 12, 11, 14, 0, tzinfo=timezone.utc)


def settings(url=URL, owners=None):
    return config.Config("m", (), {}, owners={"demo": "demo-pm"} if owners is None else owners, reply_url=url)


class TemplateTest(unittest.TestCase):
    def test_bad_templates(self):
        for bad in (URL + "&x={other}", URL + "{", "}" + URL, "http://relay.example.com/?a={task}",
                    "https://user:pw@relay.example.com/?a={task}", "https://{task}.example.com/",
                    "https://relay.example.com/{task}", "https://relay.example.com/?a=x{task}",
                    "https://relay.example.com/?{task}=1", "https://relay.example.com/?a={task}#{owner}",
                    "https://relay.example.com/?a=b c", 5, None):
            with self.assertRaises(ValueError, msg=str(bad)):
                config._template(bad)
        self.assertEqual(URL, config._template(URL))
        self.assertEqual("", config._template(""))

    def test_urls(self):
        s = settings()
        self.assertEqual(BASE + "?project=demo&owner=demo-pm&task=t1", config.reply_link(s, "demo", "t1"))
        self.assertEqual(BASE + "?project=demo&owner=demo-pm", config.reply_link(s, "demo"))
        self.assertIsNone(config.reply_link(s, "other"))  # no owner
        self.assertIsNone(config.reply_link(settings(""), "demo"))  # no template

    def test_values_cannot_become_other_parts(self):
        s = settings()
        for task in ("a&owner=evil", "a#b", "a/b", "../x", "a b", "A", "%41", "x" * 65, ""):
            self.assertEqual(BASE + "?project=demo&owner=demo-pm", config.reply_link(s, "demo", task), task)
        with self.assertRaises(ValueError):
            config._owners({"demo": {"owner": "x&y"}})
        self.assertEqual("https://relay.example.com/?a=1&task=t", config._fill("https://relay.example.com/?a=1&task={task}", {"task": "t"}))
        self.assertEqual("https://relay.example.com/?a=1", config._fill("https://relay.example.com/?a=1&task={task}", {}))
        self.assertEqual("https://relay.example.com/", config._fill("https://relay.example.com/?task={task}", {}))

    def test_config_keys(self):
        self.assertEqual({"demo": "demo-pm"}, config._owners({"demo": {"owner": "demo-pm"}, "x": {}}))


class BoardTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")
        self.addCleanup(i18n.set_lang, "en")
        tasks = [{"id": "t1", "title": "Pick one", "desc": "", "status": "waiting", "shots": []},
                 {"id": None, "title": "No id", "desc": "", "status": "waiting", "shots": []}]
        from caimander.collect import Collected
        self.data = Collected([AgentSnapshot("m", "a", "demo", "idle", tasks, NOW)], (), 1, NOW)

    def test_links_appear_only_when_configured(self):
        s = settings()
        reply = lambda project, task=None: config.reply_link(s, project, task)
        for page in (board.render_board(self.data, {}, None, "/b/x/", reply=reply),
                     board.render_project(self.data, "demo", {}, None, "/b/x/", reply=reply)):
            self.assertIn('href="%s?project=demo&amp;owner=demo-pm&amp;task=t1"' % BASE, page)
            self.assertIn('href="%s?project=demo&amp;owner=demo-pm"' % BASE, page)
            self.assertEqual(page.count("task="), 1)  # the id-less card has no task=
            self.assertNotIn("Reply to a @ m", page)
            self.assertEqual(page.count("noopener noreferrer"), page.count('target="_blank"'))
        for page in (board.render_board(self.data, {}, None, "/b/x/"),
                     board.render_project(self.data, "demo", {}, None, "/b/x/")):
            self.assertNotIn("relay.example.com", page)
            self.assertIn("Reply to a @ m", page)


if __name__ == "__main__":
    unittest.main()
