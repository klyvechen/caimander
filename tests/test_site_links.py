"""Every internal link on the deployed site (the static pages plus the built ones) has a page behind it."""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from caimander import i18n
from caimander.hub import articles, site
from tests.test_hub_aiseo import BASE, REPO, ROOT, TEMPLATES, demo, faq


class SiteLinksTest(unittest.TestCase):
    def test_every_internal_link_has_its_page(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "site")
        shutil.copytree(os.path.join(ROOT, "site"), out)   # the folder as it is deployed: its own files, then the built pages
        site.build([demo()], out, TEMPLATES, REPO, BASE, articles.load(os.path.join(ROOT, "articles")), faq())
        missing, checked = set(), 0
        self.assertTrue(os.path.exists(os.path.join(out, "zh-hans", "articles", "xiangqi", "index.html")))
        for folder, _, files in os.walk(out):
            if os.path.relpath(folder, out).split(os.sep)[0] == "templates":   # the build's own source, not a served page
                continue
            for name in files:
                if not name.endswith(".html"):
                    continue
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                for ref in re.findall(r'href="([^"#?]*)(?:\?v=[0-9a-f]+)?"', text):
                    if ref.startswith(BASE):
                        ref = ref[len(BASE):]
                    elif re.match(r"[a-z]+:", ref) or ref.startswith("//") or not ref:
                        continue
                    if ref.startswith("/demo/") or ref == "/demo":   # the path part of BASE
                        ref = ref[len("/demo"):]
                    target = os.path.normpath(os.path.join(out, ref.lstrip("/")) if ref.startswith("/") else os.path.join(folder, ref))
                    if os.path.isdir(target):
                        target = os.path.join(target, "index.html")
                    checked += 1
                    if not os.path.exists(target):
                        missing.add("%s -> %s" % (os.path.relpath(os.path.join(folder, name), out), os.path.relpath(target, out)))
        self.assertGreater(checked, 50)
        self.assertEqual(set(), missing)


class AssetVersionTest(unittest.TestCase):
    def test_every_page_asks_for_the_stylesheet_and_scripts_by_their_content(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "site")
        shutil.copytree(os.path.join(ROOT, "site"), out, ignore=shutil.ignore_patterns("templates"))

        def build():
            """The css and js links of every page: {(page, file): version}."""
            site.build([demo()], out, TEMPLATES, REPO, BASE, articles.load(os.path.join(ROOT, "articles")), faq())
            found = {}
            for folder, _, files in os.walk(out):
                for name in (n for n in files if n.endswith(".html")):
                    page = os.path.relpath(os.path.join(folder, name), out).replace(os.sep, "/")
                    text = open(os.path.join(folder, name), encoding="utf-8").read()
                    for asset, version in re.findall(r'(?:href|src)="[^"]*?assets/([\w.-]+\.(?:css|js))([^"]*)"', text):
                        found[page, asset] = version
            return found

        def version(asset):
            with open(os.path.join(out, "assets", asset), "rb") as f:
                return "?v=" + hashlib.sha256(f.read()).hexdigest()[:10]

        first = build()
        for page in ("index.html", "zh/index.html", "zh-hans/index.html", "404.html", "workflows/index.html"):
            self.assertIn((page, "site.css"), first)
        self.assertEqual({k: version(k[1]) for k in first}, first)
        self.assertEqual(first, build())                     # nothing changed, nothing changes, and no second ?v=
        with open(os.path.join(out, "assets", "site.css"), "a", encoding="utf-8") as f:
            f.write("/* changed */")
        after = build()
        self.assertEqual({k: version(k[1]) for k in first}, after)
        self.assertNotEqual(first["index.html", "site.css"], after["index.html", "site.css"])

    def test_the_tracked_pages_carry_no_version(self):
        """A build into site/ writes it into them; that is not to be committed."""
        for folder, _, files in os.walk(os.path.join(ROOT, "site")):
            for name in (n for n in files if n.endswith(".html")):
                rel = os.path.relpath(os.path.join(folder, name), ROOT)
                if subprocess.run(["git", "-C", ROOT, "ls-files", "--error-unmatch", rel], capture_output=True).returncode == 0:
                    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                        self.assertNotRegex(f.read(), r"\.(css|js)\?v=", rel)


class HeadingBoxTest(unittest.TestCase):
    """Headings of lists and the FAQ are flex boxes: a bare text or a second span beside the title becomes a column and overlaps."""
    def test_a_heading_with_phrases_has_one_box_for_its_title(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "site")
        shutil.copytree(os.path.join(ROOT, "site"), out)
        site.build([demo()], out, TEMPLATES, REPO, BASE, articles.load(os.path.join(ROOT, "articles")), faq())
        phrase = r'<span class="phrase">[^<]*</span>'
        box, seen = re.compile(r"<span>(?:[^<]|%s)*</span>(?:<svg.*?</svg>)?" % phrase, re.S), 0
        for folder, _, files in os.walk(out):
            if os.path.relpath(folder, out).split(os.sep)[0] == "templates":
                continue
            for name in files:
                if not name.endswith(".html"):
                    continue
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    text = f.read()
                for inner in re.findall(r"<h[1-3][^>]*>(.*?)</h[1-3]>", text, re.S):
                    link = re.fullmatch(r"<a [^>]*>(.*)</a>", inner, re.S)
                    if "phrase" in inner or (link and "<svg" in inner):
                        seen += 1
                        self.assertIsNotNone(box.fullmatch(link.group(1) if link else inner), (name, inner[:200]))
        self.assertGreater(seen, 15)


class BoardIsNotReadOnlyTest(unittest.TestCase):
    """The board has one form (SPEC 13.1): no text for readers may call it read-only again."""
    WRONG = re.compile(r"read-only (kanban )?board|board is read-only|no forms|sends no prompts|唯讀的?看板|看板是唯讀|沒有表單|不送出提示詞", re.I)

    def test_no_page_readme_or_plugin_text_says_so(self):
        names = ["README.md", "README.zh-TW.md", "PRODUCT.md", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json", "design/faq.json"]
        for folder, _, files in os.walk(os.path.join(ROOT, "site")):
            names += [os.path.relpath(os.path.join(folder, n), ROOT) for n in files if n.endswith(".html")]
        texts = {}
        for name in names:
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                texts[name] = re.sub(r"<[^>]+>", "", f.read())
        for lang, table in i18n.TEXT.items():
            texts["i18n " + lang] = table["hub.ai.definition"]
        for name, text in texts.items():
            self.assertIsNone(self.WRONG.search(text), name)


if __name__ == "__main__":
    unittest.main()
