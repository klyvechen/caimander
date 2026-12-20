"""Every internal link on the deployed site (the static pages plus the built ones) has a page behind it."""
import os
import re
import shutil
import tempfile
import unittest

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
        for folder, _, files in os.walk(out):
            if os.path.relpath(folder, out).split(os.sep)[0] == "templates":   # the build's own source, not a served page
                continue
            for name in files:
                if not name.endswith(".html"):
                    continue
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                for ref in re.findall(r'href="([^"#?]*)"', text):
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


if __name__ == "__main__":
    unittest.main()
