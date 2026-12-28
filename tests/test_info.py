import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timezone

from caimander import board, collect, config, i18n, server, spec
from caimander.sources.base import AgentSnapshot
from caimander.sources.files import snapshot

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = datetime.now(timezone.utc)


def load(projects):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "c.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"projects": projects}, f)
        return config.load(path)


class InfoTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("zh-Hant")

    def test_bad_urls_stop_the_start(self):
        for url in ("javascript:alert(1)", "JavaScript://x.example.com/%0aalert(1)", "http://example.com",
                    "HTTPS://example.com", "//example.com", "https://", "https://user:pw@example.com",
                    "https://user@example.com", 'https://example.com/"x', "https://example.com/'x",
                    "https://example.com/<x>", "https://example.com/a b", "https://example.com/\n",
                    "https://example.com\\@evil.example.com", "https://exаmple.com",
                    "https://example.com:port", "https://[::1", "https://example.com/" + "a" * 300, 5):
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as caught:
                    load({"p": {"links": {"live": url}}})
                self.assertNotIn("alert", str(caught.exception))

    def test_keys_and_description(self):
        link = "https://example.com"
        own = {"a%d" % i: link for i in range(4)}
        info = load({"p": {"links": dict(own, live=link, github=link)}}).project_info["p"]
        self.assertEqual(["github", "live", "a0", "a1", "a2", "a3"], [k for k, _, _ in info.links])
        for bad in ({"links": dict(own, a4=link)}, {"links": {"Bad Key": link}}, {"links": []},
                    {"description": "x" * 501}, {"description": "a\tb"}, {"description": "a‮b"},
                    {"description": 5}):
            self.assertRaises(ValueError, load, {"p": bad})
        self.assertEqual({}, load({"p": {"paths": ["/x"]}}).project_info)
        self.assertIn("example", config.load(os.path.join(ROOT, "config.example.json")).project_info)

    def test_page_masks_escapes_and_shows_only_the_domain(self):
        key = "gh" + "p_" + "a1B2" * 8
        info = load({"p": {"description": "<b>bold</b>\n" + key,
                           "links": {"qa": "https://qa.example.com:8443/secret-path?a=1&b=2"}}}).project_info["p"]
        data = collect.Collected([AgentSnapshot("m", "a", "p", updated=NOW)], (), 1, NOW)
        html = board.render_project(data, "p", {}, info=info)
        self.assertIn("&lt;b&gt;bold&lt;/b&gt;", html)
        self.assertNotIn(key, html)
        self.assertIn('<a href="https://qa.example.com:8443/secret-path?a=1&amp;b=2" '
                      'rel="noopener noreferrer" target="_blank">qa・qa.example.com</a>', html)
        self.assertNotIn("<a href=\"https", board.render_board(data, {}, base="/b/t/"))

    def test_served_project_page_carries_the_info(self):
        settings = load({"p": {"links": {"live": "https://example.com/app"}}})
        web = server.Board(settings, "T" * 43)
        data = collect.Collected([AgentSnapshot("local", "a", "p", updated=NOW)], (), 1, NOW)
        web.collected = lambda: (data, None)
        status, html = web.route("/b/%s/p/p" % ("T" * 43), "x")
        self.assertEqual(200, status)
        self.assertIn('href="https://example.com/app"', html)
        self.assertNotIn("example.com", web.route("/b/%s/" % ("T" * 43), "x")[1])

    def test_nothing_in_a_status_file_becomes_a_link(self):
        url = "https://evil.example.com/x"
        markup = '<a href="%s">x</a>' % url
        doc = {"csf": 0, "agent": "a", "project": "p", "updated": NOW.isoformat(),
               "description": url, "links": {"live": url}, "url": url, "x-link": url,
               "tasks": [{"id": "t1", "title": url, "desc": markup, "status": s, "url": url,
                          "links": {"qa": url}, "shots": [url, "javascript:x.png"]} for s in ("waiting",)]
                        + [{"title": markup, "desc": url, "status": s} for s in ("doing", "todo", "done")]}
        result = spec.parse(json.dumps(doc).encode(), "a", NOW)
        self.assertEqual("ok", result.status, result.error)
        data = collect.Collected([snapshot("m", "a", result)], (), 1, NOW)
        for html in (board.render_board(data, {}, base="/b/t/"),
                     board.render_project(data, "p", {}, base="/b/t/")):
            self.assertIn("evil.example.com", html)  # shown as text
            targets = re.findall(r'<[^>]*?\s(?:href|src|action)\s*=\s*"([^"]*)"', html)
            self.assertTrue(targets)
            for icon in ("/icon.svg", "/apple-touch-icon.png"):   # the board's own two, once each
                targets.remove(icon)
            self.assertEqual([], [t for t in targets if not t.startswith("/b/t/") and t not in {"#main", "#projects", "#health", "#usage", "#queue", "#members", "#work"}])
