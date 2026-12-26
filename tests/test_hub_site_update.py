"""hub_service.site_update: only a commit of main that passed CI goes out, anything unsure keeps the old pages, one command goes back."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from hub_service import site_update

# a stand-in for `python3 -m caimander hub build`: writes what the repository's own file says
BUILDER = '''import os, sys
text = open("page.txt").read()
if text == "broken": sys.exit(1)
os.makedirs("site/templates", exist_ok=True)
for name in ("index.html", "404.html", "templates/flow.html"):
    open("site/" + name, "w").write(text)
if text == "link": os.symlink("/etc/passwd", "site/leak")
if os.environ.get("SECRET"): sys.exit(1)
'''


class SiteUpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.source, self.root, self.state = [os.path.join(self.tmp, n) for n in ("source", "root", "state")]
        for folder in (self.source, self.root, self.state, os.path.join(self.source, "caimander")):
            os.makedirs(folder)
        self.git("init", "--quiet")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        with open(os.path.join(self.source, "caimander", "__main__.py"), "w") as f:
            f.write(BUILDER)
        self.told = os.path.join(self.tmp, "told")
        self.notify = [sys.executable, "-c", "import sys; open(%r, 'a').write(sys.argv[1] + chr(10))" % self.told]
        self.conclusion, self.status = "success", "completed"
        os.environ["SECRET"] = "x"
        self.addCleanup(os.environ.pop, "SECRET", None)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.source, "-c", "user.name=demo-dev", "-c", "user.email=demo-dev@example.org"] + list(args),
                              check=True, stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()

    def commit(self, text):
        with open(os.path.join(self.source, "page.txt"), "w") as f:
            f.write(text)
        self.git("add", "-A")
        self.git("commit", "--quiet", "-m", text)
        return self.git("rev-parse", "HEAD")

    def runs(self, url):
        sha = url.rsplit("head_sha=", 1)[1]
        return {"workflow_runs": [{"id": 1, "head_sha": sha, "head_branch": "main", "event": "push",
                                   "status": self.status, "conclusion": self.conclusion}]}

    def update(self, get=None):
        return site_update.update(self.root, self.state, self.source, "demo/demo", "https://hub.example.org", self.notify, get or self.runs)

    def page(self):
        with open(os.path.join(self.root, "current", "index.html")) as f:
            return f.read()

    def test_a_passing_commit_goes_out_and_one_command_goes_back_and_stays_back(self):
        first = self.commit("one")
        self.assertEqual("updated", self.update())
        self.assertEqual("same", self.update())
        self.assertFalse(os.path.exists(os.path.join(self.root, "current", "templates")))
        self.commit("two")
        self.assertEqual("updated", self.update())
        self.assertEqual("two", self.page())
        self.assertEqual(first, site_update.rollback(self.root, self.state))
        self.assertEqual("one", self.page())
        self.assertEqual("held", self.update())
        self.assertEqual("one", self.page())
        self.commit("three")
        self.assertEqual("updated", self.update())
        self.assertEqual("three", self.page())

    def test_nothing_to_go_back_to(self):
        self.commit("one")
        self.update()
        with self.assertRaises(site_update.UpdateError):
            site_update.rollback(self.root, self.state)

    def test_anything_unsure_keeps_the_old_pages_and_tells_once(self):
        self.commit("one")
        self.update()
        self.commit("two")

        def down(url):
            raise OSError("no network")

        self.assertEqual("ci_unknown", self.update(down))
        self.assertEqual("ci_no_run", self.update(lambda url: {"workflow_runs": []}))
        self.assertEqual("ci_unknown", self.update(lambda url: {"message": "rate limited"}))
        other = {"id": 1, "head_sha": "0" * 40, "head_branch": "main", "event": "push", "status": "completed", "conclusion": "success"}
        self.assertEqual("ci_no_run", self.update(lambda url: {"workflow_runs": [other]}))
        self.status = "in_progress"
        self.assertEqual("pending", self.update())
        self.status, self.conclusion = "completed", "failure"
        for _ in range(3):
            self.assertEqual("ci_failed", self.update())
        self.assertEqual("one", self.page())
        with open(self.told) as f:
            self.assertEqual(1, f.read().count("ci_failed"))

    def test_a_build_that_fails_or_holds_a_link_keeps_the_old_pages(self):
        self.commit("one")
        self.update()
        for text in ("broken", "link"):
            self.commit(text)
            self.assertEqual("build_failed", self.update(), text)
            self.assertEqual("one", self.page())

    def test_old_releases_are_removed(self):
        for n in range(site_update.KEEP + 2):
            self.commit(str(n))
            self.update()
        self.assertEqual(site_update.KEEP, len(os.listdir(os.path.join(self.root, "releases"))))


if __name__ == "__main__":
    unittest.main()
