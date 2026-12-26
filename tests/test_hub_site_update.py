"""hub_service.site_update: nothing of a commit runs before the owner approved it; then exactly that commit goes out, or nothing changes."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from hub_service import site_update

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# a stand-in for `python3 -m caimander hub build`: writes what the repository's own file says, and leaves a mark that it ran
BUILDER = '''import os, sys
text = open("page.txt").read()
with open(%r, "a") as f: f.write(text + "\\n")
if text == "broken": sys.exit(1)
if text == "linked-site":
    os.symlink("/etc", "site"); sys.exit(0)
os.makedirs("site/templates", exist_ok=True)
for name in ("index.html", "404.html", "templates/flow.html"):
    open("site/" + name, "w").write(text)
if text == "link": os.symlink("/etc/passwd", "site/leak")
if os.environ.get("SECRET"): sys.exit(1)
'''


class GitHub:
    """What the API would answer about the repository in `source`."""

    def __init__(self, case):
        self.case, self.conclusion, self.status, self.down = case, "success", "completed", False

    def __call__(self, url):
        if self.down:
            raise OSError("no network")
        if url.endswith("/commits/main"):
            return {"sha": self.case.git("rev-parse", "main"), "commit": {"message": self.case.git("log", "-1", "--format=%B", "main")}}
        if "/compare/" in url:
            base, head = url.rsplit("/", 1)[1].split("...")
            behind, ahead = self.case.git("rev-list", "--left-right", "--count", "%s...%s" % (head, base)).split()[::-1]
            status = "identical" if (behind, ahead) == ("0", "0") else "behind" if ahead == "0" else "ahead" if behind == "0" else "diverged"
            names = self.case.git("diff", "--name-only", base, head).splitlines()
            return {"status": status, "files": [{"filename": n} for n in names]}
        sha = url.rsplit("head_sha=", 1)[1]
        return {"workflow_runs": [{"id": 1, "head_sha": sha, "head_branch": "main", "event": "push",
                                   "status": self.status, "conclusion": self.conclusion}]}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.source, self.root, self.state = [os.path.join(self.tmp, n) for n in ("source", "root", "state")]
        self.record, self.ran = os.path.join(self.tmp, "approvals"), os.path.join(self.tmp, "ran")
        for folder in (self.source, self.root, self.state, os.path.join(self.source, "caimander")):
            os.makedirs(folder)
        self.git("init", "--quiet")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")           # as GitHub: a commit can be fetched by its id
        with open(os.path.join(self.source, "caimander", "__main__.py"), "w") as f:
            f.write(BUILDER % self.ran)
        self.github = GitHub(self)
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

    def approve(self, sha, at="1"):
        with open(self.record, "a") as f:
            f.write(json.dumps({"sha": sha, "at": at}) + "\n")

    def update(self):
        return site_update.update(self.root, self.state, self.source, "demo/demo", "https://hub.example.org", self.github, self.record)

    def page(self):
        with open(os.path.join(self.root, "current", "index.html")) as f:
            return f.read()

    def built(self):
        try:
            with open(self.ran) as f:
                return f.read().split()
        except FileNotFoundError:
            return []

    def waiting(self):
        try:
            with open(os.path.join(self.state, "waiting")) as f:
                return f.read()
        except FileNotFoundError:
            return None


class SiteUpdateTest(Case):
    def test_a_commit_that_was_not_approved_runs_nothing_and_waits(self):
        sha = self.commit("one")
        self.assertEqual("waiting", self.update())
        self.assertEqual(sha, self.waiting())
        self.assertEqual([], self.built())
        self.assertFalse(os.path.lexists(os.path.join(self.root, "current")))

    def test_the_approved_commit_goes_out_and_not_what_was_pushed_after_it(self):
        first = self.commit("one")
        self.approve(first)
        second = self.commit("two")
        self.assertEqual("updated", self.update())
        self.assertEqual(("one", ["one"]), (self.page(), self.built()))
        self.assertFalse(os.path.exists(os.path.join(self.root, "current", "templates")))
        self.assertEqual("waiting", self.update())                          # two waits; it is not built
        self.assertEqual((second, ["one"]), (self.waiting(), self.built()))

    def test_going_back_is_approving_the_earlier_commit_again(self):
        first = self.commit("one")
        self.approve(first, "1")
        self.update()
        second = self.commit("two")
        self.approve(second, "2")
        self.assertEqual("updated", self.update())
        self.approve(first, "3")
        self.assertEqual("updated", self.update())
        self.assertEqual("one", self.page())

    def test_an_approval_is_checked_again_and_a_refused_one_is_not_tried_twice(self):
        first = self.commit("one")
        self.approve(first)
        self.update()
        self.git("checkout", "--quiet", "-b", "other")
        stray = self.commit("stray")
        self.git("checkout", "--quiet", "main")
        self.approve(stray, "2")
        self.assertEqual("not_on_main", self.update())
        second = self.commit("two")
        self.github.conclusion = "failure"
        self.approve(second, "3")
        self.assertEqual("refused_ci", self.update())
        self.github.conclusion = "success"
        self.assertEqual("same", self.update())                             # the refused approval stays refused
        self.assertEqual("one", self.page())
        self.approve(second, "4")
        self.assertEqual("updated", self.update())

    def test_github_not_answering_keeps_the_pages_and_the_approval(self):
        first = self.commit("one")
        self.approve(first)
        self.github.down = True
        self.assertEqual("ci_unknown", self.update())
        self.github.down = False

        def cut(url):
            raise http.client.IncompleteRead(b"")

        self.assertIsNone(site_update.compare("demo/demo", first, "main", cut))
        self.assertEqual("updated", self.update())

    def test_a_build_that_fails_holds_a_link_is_a_link_or_is_too_big_keeps_the_old_pages_and_is_not_retried(self):
        first = self.commit("one")
        self.approve(first)
        self.update()
        for n, text in enumerate(("broken", "link", "linked-site"), 2):
            self.approve(self.commit(text), str(n))
            self.assertEqual("build_failed", self.update(), text)
            self.assertEqual("one", self.page())
            self.assertNotEqual("build_failed", self.update())
        self.approve(self.commit("big"), "9")
        with unittest.mock.patch.object(site_update, "MAX_BYTES", 2):
            self.assertEqual("build_failed", self.update())
        self.assertEqual("one", self.page())

    def test_old_releases_are_removed_and_leftovers_too(self):
        releases = os.path.join(self.root, "releases")
        for n in range(site_update.KEEP + 2):
            self.approve(self.commit(str(n)), str(n))
            self.assertEqual("updated", self.update())
            if n == 1:
                open(os.path.join(releases, ".new-file"), "w").close()
                os.makedirs(os.path.join(releases, ".new-folder", "locked"))
                os.chmod(os.path.join(releases, ".new-folder"), 0o500)
        self.assertEqual(site_update.KEEP, len(os.listdir(releases)))

    def test_a_leftover_that_cannot_be_removed_stops_the_update(self):
        os.makedirs(os.path.join(self.root, "releases", ".new-demo"))
        self.approve(self.commit("one"))
        with unittest.mock.patch.object(site_update.shutil, "rmtree"):
            self.assertEqual("leftover_release", self.update())

    def test_broken_state_and_records_count_as_nothing(self):
        for name in ("history", "done"):
            with open(os.path.join(self.state, name), "w") as f:
                f.write('[{"a": 1}]')
        with open(self.record, "w") as f:
            f.write('nonsense\n{"sha": "../../etc", "at": "1"}\n[1]\n')
        self.assertEqual([], site_update.approvals(self.record))
        self.approve(self.commit("one"))
        self.assertEqual("updated", self.update())

    def test_the_owner_hears_of_two_runs_behind_whatever_the_reasons_and_of_a_run_stuck_for_an_hour(self):
        def told(said, now):
            return site_update.behind(self.state, said, now)

        self.assertEqual([False, True, True], [told(s, 0) for s in ("ci_no_run", "ci_unknown", "ci_no_run")])
        self.assertFalse(told("waiting", 1))
        self.assertEqual([False, False, True], [told("pending", t) for t in (10, 600, 10 + site_update.STUCK)])

    def test_a_count_a_build_wrote_cannot_silence_the_message(self):
        for text in ('{"count": -999999, "since": 0}', '{"count": 0, "since": 99999999999}', '{"count": "x"}', "7", "[1]"):
            with open(os.path.join(self.state, "behind"), "w") as f:
                f.write(text)
            self.assertFalse(site_update.behind(self.state, "ci_failed", 100), text)
            self.assertTrue(site_update.behind(self.state, "ci_failed", 101), text)

    def test_the_starter_runs_only_inside_its_unit(self):
        done = subprocess.run(["sh", os.path.join(ROOT, "deploy", "hub", "hub-site"), "update"], env={"PATH": "/usr/bin:/bin"},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((2, True), (done.returncode, "systemctl start hub-site.service" in done.stderr))


class MessagesTest(Case):
    def send(self, script, command, **env):
        env = dict({"PATH": "/usr/bin:/bin", "STATE_DIRECTORY": self.state, "HUB_WAITING": os.path.join(self.tmp, "waiting")}, **env)
        return subprocess.run(["sh", os.path.join(ROOT, "deploy", "hub", script), "sh", "-c", command], env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode

    def sent(self):
        try:
            with open(os.path.join(self.tmp, "sent")) as f:
                return f.read().count("\n")
        except FileNotFoundError:
            return 0

    def test_a_failure_is_sent_again_until_it_goes_then_not_for_six_hours(self):
        ok = 'echo "$0" >> %s' % os.path.join(self.tmp, "sent")
        self.assertNotEqual(0, self.send("hub-site-notify", "exit 1"))
        for _ in range(2):
            self.assertEqual(0, self.send("hub-site-notify", ok))
        self.assertEqual(1, self.sent())

    def test_a_waiting_commit_is_said_once_again_after_the_hours_and_only_a_commit_id_is_read(self):
        ok = 'echo "$0" >> %s' % os.path.join(self.tmp, "sent")
        path = os.path.join(self.tmp, "waiting")
        for text in ("", "x" * 40, "ab; rm -rf /"):
            with open(path, "w") as f:
                f.write(text)
            self.assertEqual(0, self.send("hub-site-waiting", ok))
        self.assertEqual(0, self.sent())
        with open(path, "w") as f:
            f.write("a" * 40)
        self.assertNotEqual(0, self.send("hub-site-waiting", "exit 1"))
        for _ in range(2):
            self.assertEqual(0, self.send("hub-site-waiting", ok))
        self.assertEqual(1, self.sent())
        stamp = os.path.join(self.state, "waiting-" + "a" * 40)
        os.utime(stamp, (0, 0))
        self.send("hub-site-waiting", ok, HUB_REMIND_HOURS="0")
        self.assertEqual(1, self.sent())
        self.send("hub-site-waiting", ok)
        self.assertEqual(2, self.sent())


if __name__ == "__main__":
    unittest.main()
