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
                         "WebSocket", "sendBeacon", "importScripts", "sessionStorage", "indexedDB", "document.cookie",
                         "serviceWorker", "EventSource", "import(", "new Function", "new Image", ".style.", "setAttribute('style'", "blob:"):
                self.assertNotIn(word, code, (name, word))

    def test_only_the_game_against_the_program_is_kept(self):
        self.assertNotIn("localStorage", read(ROOT, "site", "assets", "xiangqi.js"))
        code = read(ROOT, "site", "assets", "play.js")
        self.assertIn("const KEEP = window.XiangqiOpponent ? null : 'caimander.xiangqi';", code)      # no key of any other kind
        uses = [line for line in code.splitlines() if "localStorage" in line]
        self.assertEqual(2, len(uses))
        for line in uses:
            self.assertIn("if (KEEP)", line)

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
        hans = read(out, "zh-hans", "articles", "xiangqi-play", "index.html")
        for word in ("将军", ">帅仕相马车炮兵<", ">将士象马车炮卒<", ">进退平<"):
            self.assertIn(word, hans)
        for name in SCRIPTS[1:]:          # the characters on the pieces come from the page, not from the script
            self.assertIsNone(re.search("[帥仕相馬車炮兵將士象卒]", read(ROOT, "site", "assets", name)), name)
