"""hub_service.site_update: only a commit of main that passed CI goes out, anything unsure keeps the old pages, one command goes back."""
import http.client
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from hub_service import site_update

# a stand-in for `python3 -m caimander hub build`: writes what the repository's own file says
BUILDER = '''import os, sys
text = open("page.txt").read()
if text == "broken": sys.exit(1)
if text == "linked-site":
    os.symlink("/etc", "site"); sys.exit(0)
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
        return site_update.update(self.root, self.state, self.source, "demo/demo", "https://hub.example.org", get or self.runs)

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

    def test_anything_unsure_keeps_the_old_pages(self):
        self.commit("one")
        self.update()
        self.commit("two")

        def down(url):
            raise OSError("no network")

        def cut(url):
            raise http.client.IncompleteRead(b"")

        self.assertEqual("ci_unknown", self.update(down))
        self.assertEqual("ci_unknown", self.update(cut))
        self.assertEqual("ci_no_run", self.update(lambda url: {"workflow_runs": []}))
        self.assertEqual("ci_unknown", self.update(lambda url: {"message": "rate limited"}))
        other = {"id": 1, "head_sha": "0" * 40, "head_branch": "main", "event": "push", "status": "completed", "conclusion": "success"}
        self.assertEqual("ci_no_run", self.update(lambda url: {"workflow_runs": [other]}))
        self.status = "in_progress"
        self.assertEqual("pending", self.update())
        self.status, self.conclusion = "completed", "failure"
        self.assertEqual("ci_failed", self.update())
        self.assertEqual("one", self.page())

    def test_the_owner_hears_of_two_runs_behind_whatever_the_reasons_and_of_a_run_stuck_for_an_hour(self):
        def told(said, now):
            return site_update.behind(self.state, said, now)

        self.assertEqual([False, True, True], [told(s, 0) for s in ("ci_no_run", "ci_unknown", "ci_no_run")])
        self.assertFalse(told("same", 1))
        self.assertEqual([False, False, True], [told("pending", t) for t in (10, 600, 10 + site_update.STUCK)])
        self.assertFalse(told("updated", 9000))
        self.assertFalse(told("ci_failed", 9001))

    def test_a_build_that_fails_holds_a_link_is_a_link_or_is_too_big_keeps_the_old_pages(self):
        self.commit("one")
        self.update()
        for text in ("broken", "link", "linked-site"):
            self.commit(text)
            self.assertEqual("build_failed", self.update(), text)
            self.assertEqual("one", self.page())
        self.commit("big")
        with unittest.mock.patch.object(site_update, "MAX_BYTES", 2):
            self.assertEqual("build_failed", self.update())
        self.assertEqual("one", self.page())

    def test_nothing_git_reads_is_kept_between_runs_whatever_lies_in_the_state_folder(self):
        self.commit("one")
        self.update()
        trap = os.path.join(self.state, "repo.git")
        self.assertFalse(os.path.exists(trap))
        for n, make in enumerate((lambda: open(trap, "w").write("gitdir: /nowhere\n"), lambda: os.mkdir(trap, 0o500)), 2):
            make()
            self.commit(str(n))
            self.assertEqual("updated", self.update())
            self.assertEqual(str(n), self.page())
            if os.path.isdir(trap):
                os.rmdir(trap)
            else:
                os.remove(trap)

    def test_a_half_copied_release_is_removed_and_one_that_cannot_be_stops_the_update(self):
        self.commit("one")
        self.update()
        left = os.path.join(self.root, "releases", ".new-demo", "locked")
        os.makedirs(left)
        open(os.path.join(left, "page"), "w").close()
        os.chmod(left, 0o500)
        self.commit("two")
        self.assertEqual("updated", self.update())
        self.assertFalse(os.path.exists(os.path.dirname(left)))
        os.mkdir(os.path.join(self.root, "releases", ".new-demo"))
        self.commit("three")
        with unittest.mock.patch.object(site_update.shutil, "rmtree"):
            self.assertEqual("leftover_release", self.update())
        self.assertEqual("two", self.page())

    def test_a_leftover_that_is_a_file_or_a_read_only_folder_goes(self):
        self.commit("one")
        self.update()
        releases = os.path.join(self.root, "releases")
        open(os.path.join(releases, ".new-file"), "w").close()
        os.mkdir(os.path.join(releases, ".new-folder"))
        open(os.path.join(releases, ".new-folder", "page"), "w").close()
        os.chmod(os.path.join(releases, ".new-folder"), 0o500)
        self.commit("two")
        self.assertEqual("updated", self.update())
        self.assertEqual([], [n for n in os.listdir(releases) if n.startswith(".")])

    def test_a_history_or_held_that_is_not_a_list_counts_as_empty(self):
        for name in ("history", "held"):
            with open(os.path.join(self.state, name), "w") as f:
                f.write('{"a": 1}')
        self.commit("one")
        self.assertEqual("updated", self.update())
        with self.assertRaises(site_update.UpdateError):
            site_update.rollback(self.root, self.state)

    def test_the_starter_refuses_update_outside_its_unit(self):
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        done = subprocess.run(["sh", os.path.join(repo, "deploy", "hub", "hub-site"), "update"], env={"PATH": "/usr/bin:/bin", "HUB_CODE": repo},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((2, True), (done.returncode, "systemctl start hub-site.service" in done.stderr))

    def test_a_count_the_builder_wrote_cannot_silence_the_message(self):
        for text in ('{"count": -999999, "since": 0}', '{"count": 0, "since": 99999999999}', '{"count": "x"}', "7", "[1]"):
            with open(os.path.join(self.state, "behind"), "w") as f:
                f.write(text)
            self.assertFalse(site_update.behind(self.state, "ci_failed", 100), text)
            self.assertTrue(site_update.behind(self.state, "ci_failed", 101), text)

    def test_stopped_between_writing_down_and_switching_a_rollback_holds_the_new_commit(self):
        self.commit("one")
        self.update()
        self.commit("two")
        self.update()
        third = self.commit("three")
        with unittest.mock.patch.object(site_update, "_switch", side_effect=OSError("stopped")):
            self.assertEqual("update_failed", self.update())
        site_update.rollback(self.root, self.state)
        self.assertEqual("two", self.page())
        self.assertIn(third, site_update._load(self.state, "held", []))
        self.assertEqual("held", self.update())

    def test_the_starter_finds_the_program_from_any_folder_and_the_message_is_sent_again_until_it_goes(self):
        repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = dict(os.environ, HUB_CODE=repo, SITE_ROOT=self.root, SITE_STATE=self.state)
        done = subprocess.run(["sh", os.path.join(repo, "deploy", "hub", "hub-site"), "rollback"], cwd=self.tmp, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((1, "nothing_to_go_back_to"), (done.returncode, done.stderr.strip()))
        notify = os.path.join(repo, "deploy", "hub", "hub-site-notify")
        sent = os.path.join(self.tmp, "sent-messages")
        env = {"PATH": "/usr/bin:/bin", "STATE_DIRECTORY": self.state}

        def send(command):
            return subprocess.run(["sh", notify, "sh", "-c", command], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode

        self.assertNotEqual(0, send("exit 1"))
        for _ in range(2):
            self.assertEqual(0, send("echo \"$0\" >> %s" % sent))
        with open(sent) as f:
            self.assertEqual(1, f.read().count("not updated"))

    def test_old_releases_are_removed(self):
        for n in range(site_update.KEEP + 2):
            self.commit(str(n))
            self.update()
        self.assertEqual(site_update.KEEP, len(os.listdir(os.path.join(self.root, "releases"))))


if __name__ == "__main__":
    unittest.main()
