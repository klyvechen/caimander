"""The board to play on: its rules against the stored positions (node), and what the page and its scripts may hold."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from caimander.hub import articles, site
from tests.test_hub_game import ROOT, read

SCRIPTS = ("xiangqi.js", "play.js")


class XiangqiPlayTest(unittest.TestCase):
    def test_the_rules_and_the_program(self):
        node = shutil.which("node")
        if not node:
            self.assertFalse(os.environ.get("CI"), "CI must run the rules: node is missing")
            self.skipTest("node is not installed: the rules of site/assets/xiangqi.js were not checked")
        done = subprocess.run([node, os.path.join(ROOT, "tests", "xiangqi_rules.js")], capture_output=True, text=True, timeout=300)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_the_scripts_talk_to_nothing_and_write_only_text(self):
        for name in SCRIPTS:
            code = read(ROOT, "site", "assets", name)
            for word in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "fetch(", "XMLHttpRequest",
                         "WebSocket", "sendBeacon", "importScripts", "localStorage", "sessionStorage", "indexedDB", "document.cookie",
                         "serviceWorker", ".style.", "setAttribute('style'", "blob:"):
                self.assertNotIn(word, code, (name, word))

    def test_the_page_needs_no_more_than_the_site_allows(self):
        out = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, out)
        arts = articles.load(os.path.join(ROOT, "articles"))
        shutil.copytree(os.path.join(ROOT, "site"), out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("templates"))
        site.build([], out, os.path.join(ROOT, "site", "templates"), "klyvechen/caimander", "https://caimander.com", arts)
        for folder in ("", "zh", "zh-hans"):
            page = read(out, folder, "articles", "xiangqi-play", "index.html")
            self.assertIsNone(re.search(r"\sstyle=|\son[a-z]+=|<style|<form", page), folder)
            found = re.findall(r'<script src="[./]*assets/([\w.]+)\?v=[0-9a-f]{10}"></script>', page)
            self.assertEqual(list(SCRIPTS), found, folder)          # the rules first: play.js uses them
            self.assertIn('class="xqp-cells"', page)
            self.assertIn("<noscript>", page)
        self.assertIn("将军", read(out, "zh-hans", "articles", "xiangqi-play", "index.html"))
