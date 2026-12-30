"""scripts/vote_merge.py against a made-up GitHub, its local checks against a made-up repository, and the numbers the website,
CONTRIBUTING and SPEC state."""
import contextlib
import copy
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from caimander.hub import schema

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import vote_merge  # noqa: E402

SHA, OTHER, MAIN = "a" * 40, "b" * 40, "c" * 40
NOW = datetime.datetime(2026, 3, 20, tzinfo=datetime.timezone.utc)


def at(day):
    return "2026-03-%02dT00:00:00Z" % day


def run(sha=SHA, day=2, **more):
    return {"id": day, "path": ".github/workflows/hub.yml", "event": "pull_request", "head_sha": sha, "head_branch": "add",
            "head_repository": {"full_name": "demo-user/caimander"}, "created_at": at(day), "status": "completed",
            "conclusion": "success", "pull_requests": [], **more}


def like(uid, day=5, **user):
    return {"content": "+1", "created_at": at(day), "user": {"id": uid, "login": "demo%d" % uid, "type": "User", **user}}


class Fake:
    def __init__(self):
        self.info = {"number": 7, "title": "add demo\x1b[31m‮ team", "state": "open", "draft": False, "created_at": at(2),
                     "mergeable": True, "user": {"id": 1, "login": "demo1", "type": "User"}, "body": "",
                     "base": {"ref": "main", "repo": {"full_name": vote_merge.REPO}},
                     "head": {"sha": SHA, "ref": "add", "repo": {"full_name": "demo-user/caimander"}}}
        self.runs, self.job, self.events = [run()], "success", []
        self.likes = [like(n) for n in range(10, 15)]
        self.born, self.rights, self.commits, self.labels = {}, {}, [], []
        self.merged, self.broken, self.approved = [], None, []
        self.policy = "all_external_contributors"
        self.landed = {"parents": [{"sha": MAIN}], "files": [{"status": "added", "filename": "workflows/demo-team/workflow.json"}],
                       "commit": {"message": "[vote-merge] add workflow demo-team (#7)\n\nAgent: x",
                                  "author": {"email": "demo1@users.noreply.github.com"}}}
        self.reads, self.on_read, self.tip = 0, {}, None

    def get(self, path):
        if self.broken and self.broken in path:
            raise vote_merge.ApiError(path)
        page = int(path.rsplit("page=", 1)[1]) if "page=" in path else 1

        def part(items):
            return copy.deepcopy(items[(page - 1) * 100:page * 100])

        if path.endswith("/fork-pr-contributor-approval"):
            return {"approval_policy": self.policy}
        if "/pulls?state=open" in path:
            return part([{"number": 7}])
        if path.endswith("/pulls/7"):
            self.reads += 1
            self.on_read.get(self.reads, lambda: None)()
            return dict(copy.deepcopy(self.info), merge_commit_sha=OTHER, merged=bool(self.merged))
        if path.endswith("/commits/" + OTHER):
            return copy.deepcopy(self.landed)
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": self.tip or (OTHER if self.merged else MAIN)}}
        if "/workflows/hub.yml/runs?" in path:
            return {"workflow_runs": part(self.runs)}
        if "/jobs?" in path:
            return {"jobs": part([{"name": "check (the base branch's code)", "status": "completed", "conclusion": self.job},
                                  {"name": "nft", "status": "completed", "conclusion": "skipped"}])}
        if "/timeline?" in path:
            return part(self.events)
        if "/reactions?" in path:
            return part(self.likes)
        if "/commits?" in path:
            return part(self.commits)
        if path.endswith("/issues/7/labels"):
            return [{"name": n} for n in self.labels]
        if path.startswith("user/"):
            uid = int(path[5:])
            if self.born.get(uid) == "gone":
                raise vote_merge.ApiError(path, missing=True)
            return {"id": uid, "type": "User", "login": "demo%d" % uid, "created_at": self.born.get(uid, "2025-01-01T00:00:00Z")}
        if path.endswith("/permission"):
            return {"permission": self.rights.get(path.split("/")[-2], "read")}
        raise AssertionError(path)

    def fetch(self, number):
        pass

    def label(self, number, on):
        self.labels = [schema.SUBMISSION_LABEL] if on else []

    def merge(self, *args):
        self.merged.append(args)

    def approve(self, run_id):
        self.approved.append(run_id)


class Votes(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.record = os.path.join(self.folder.name, "reviews")
        self.pause = os.path.join(self.folder.name, "pause")
        self.gh = Fake()
        self.review("ok")

    def review(self, verdict, sha=SHA):
        with open(self.record, "a") as f:
            f.write(json.dumps({"pr": 7, "sha": sha, "verdict": verdict}) + "\n")

    def merge(self, local=lambda info, main: ("demo-team", None), **kw):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            done = vote_merge.run(self.gh, self.record, NOW, local, merge=True, pause=self.pause, **kw)
        self.out = out.getvalue()
        return done

    def refused(self, text, **kw):
        self.assertIsNone(self.merge(**kw), self.out)
        self.assertEqual([], self.gh.merged)
        self.assertIn(text, self.out)

    def test_a_submission_that_meets_every_rule_is_merged_at_its_commit(self):
        self.assertEqual(7, self.merge(), self.out)
        self.assertEqual([(7, SHA, "[vote-merge] add workflow demo-team (#7)", "Agent: caimander-pm\n")], self.gh.merged)
        self.assertNotIn("\x1b", self.out)
        self.assertNotIn("‮", self.out)
        self.assertEqual([schema.SUBMISSION_LABEL], self.gh.labels)

    def merge_that_raises(self, happened):
        def merge(*args):
            if happened:
                self.gh.merged.append(args)
            raise vote_merge.ApiError("merge")

        self.gh.merge = merge

    def test_a_merge_seen_only_at_the_second_look_is_reported_as_merged(self):
        self.merge_that_raises(happened=False)
        arrive = lambda _: self.gh.merged.append((7,))
        with mock.patch.object(vote_merge.time, "sleep", side_effect=arrive):
            self.assertEqual(7, self.merge(), self.out)
        self.assertIn("merged #7", self.out)

    def test_a_merge_command_that_fails_is_still_looked_into(self):
        self.merge_that_raises(happened=True)
        self.assertEqual(7, self.merge(), self.out)
        self.assertIn("merged #7", self.out)
        self.assertFalse(os.path.exists(self.pause))
        self.gh = Fake()
        self.gh.landed["files"] = []
        self.merge_that_raises(happened=True)
        self.merge()
        self.assertIn("STOP", self.out)
        self.assertNotIn("merged #7 at", self.out)
        self.assertTrue(os.path.exists(self.pause))
        os.remove(self.pause)
        self.gh = Fake()
        self.merge_that_raises(happened=False)
        with mock.patch.object(vote_merge.time, "sleep") as sleep:
            self.assertIsNone(self.merge())
        sleep.assert_called_once_with(20)
        self.assertIn("was NOT merged", self.out)
        self.assertIn("run the list again", self.out)
        self.assertFalse(os.path.exists(self.pause))

    def test_a_pause_file_that_cannot_be_written_is_said_and_ends_with_an_error(self):
        self.gh.landed["files"] = []
        self.pause = os.path.join(self.record, "pause")               # below a file: it cannot be made
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as ended:
            vote_merge.run(self.gh, self.record, NOW, lambda i, m: ("demo-team", None), merge=True, pause=self.pause)
        self.assertIn("STOP", out.getvalue())
        self.assertIn("WAS NOT MADE", str(ended.exception.code))

    def test_listing_changes_nothing(self):
        with contextlib.redirect_stdout(io.StringIO()):
            vote_merge.run(self.gh, self.record, NOW, lambda i, m: ("demo-team", None))
        self.assertEqual(([], []), (self.gh.merged, self.gh.labels))

    def test_likes_that_do_not_count(self):
        for name, spoil in (("the author's", lambda: self.gh.likes.__setitem__(0, like(1))),
                            ("a bot's", lambda: self.gh.likes.__setitem__(0, like(10, type="Bot"))),
                            ("the maintainer's", lambda: self.gh.likes.__setitem__(0, like(10, login="KlyveChen"))),
                            ("twice", lambda: self.gh.likes.__setitem__(0, like(11))),
                            ("a new account", lambda: self.gh.born.__setitem__(10, at(1))),
                            ("a deleted account", lambda: self.gh.born.__setitem__(10, "gone")),
                            ("who can write", lambda: self.gh.rights.__setitem__("demo10", "write")),
                            ("before the run", lambda: self.gh.likes.__setitem__(0, like(10, day=1)))):
            with self.subTest(name):
                self.gh = Fake()
                spoil()
                self.refused("4 of 5")

    def test_more_than_a_hundred_reactions_are_all_read(self):
        self.gh.likes = [like(1)] * 100 + [like(n) for n in range(10, 15)]
        self.assertEqual(7, self.merge(), self.out)

    def test_what_starts_the_seven_days_again(self):
        for name, spoil in (("changed content", lambda: self.gh.runs.append(run(day=19))),
                            ("back to an old commit (A, B, A)", lambda: (self.gh.events.append({"event": "head_ref_force_pushed", "created_at": at(19)}),
                                                                         self.gh.runs.append(run(day=19)))),
                            ("closed and opened again", lambda: (self.gh.events.append({"event": "reopened", "created_at": at(19)}),
                                                                 self.gh.runs.append(run(day=19)))),
                            ("was a draft", lambda: self.gh.events.append({"event": "ready_for_review", "created_at": at(19)})),
                            ("another base", lambda: self.gh.events.append({"event": "base_ref_changed", "created_at": at(19)})),
                            ("opened late", lambda: (self.gh.info.__setitem__("created_at", at(19)), self.gh.runs.append(run(day=19))))):
            with self.subTest(name):
                self.gh = Fake()
                spoil()
                self.refused("public for less than 7 days")

    def test_the_check_must_have_passed_on_this_commit(self):
        for name, spoil in (("skipped", lambda: setattr(self.gh, "job", "skipped")),
                            ("failed", lambda: setattr(self.gh, "job", "failure")),
                            ("another commit", lambda: setattr(self.gh, "runs", [run(OTHER)])),
                            ("another file", lambda: setattr(self.gh, "runs", [run(path=".github/workflows/x.yml")])),
                            ("another fork", lambda: setattr(self.gh, "runs", [run(head_repository={"full_name": "demo-op/x"})])),
                            ("another branch", lambda: setattr(self.gh, "runs", [run(head_branch="x")]))):
            with self.subTest(name):
                self.gh = Fake()
                spoil()
                self.refused("has not passed")
                self.assertEqual([], self.gh.labels)

    def test_a_run_from_before_a_forced_push_or_a_reopening_is_not_reused(self):
        for event in ("head_ref_force_pushed", "reopened"):     # B ran, back to A, B again with no new run
            self.gh = Fake()
            self.gh.events = [{"event": event, "created_at": at(3)}]
            self.refused("has not passed")

    def test_the_base_changed_after_the_second_reading(self):
        self.gh.on_read = {3: lambda: self.gh.info["base"].__setitem__("ref", "other")}
        self.refused("changed while this ran")

    def test_the_review_is_recorded_only_for_the_head_and_the_file_it_was_of(self):
        os.remove(self.record)
        digest = hashlib.sha256(b"file").hexdigest()

        def keep(verdict, sha, given, local=lambda i, m: ("demo-team", None)):
            vote_merge.record_review(self.gh, self.record, 7, sha, verdict, given, local, lambda s, p: b"file", NOW)

        for sha, given, local in ((OTHER, digest, None), (SHA, "0" * 64, None), (SHA, None, None), (SHA, digest, lambda i, m: (None, "two files"))):
            with self.assertRaises(SystemExit):
                keep("ok", sha, given, *([local] if local else []))
        self.assertFalse(os.path.exists(self.record))
        keep("ok", SHA, digest)
        self.assertTrue(vote_merge.reviewed(self.record, 7, SHA))
        keep("no", SHA, None)
        self.assertFalse(vote_merge.reviewed(self.record, 7, SHA))

    def test_a_fork_run_that_waits_is_listed_not_approved(self):
        self.gh.runs = [run(status="completed", conclusion="action_required")]
        self.refused("approve-ci 7")
        self.assertEqual([], self.gh.approved)

    def approve(self, local=lambda info, main: ("demo-team", None)):
        with contextlib.redirect_stdout(io.StringIO()):
            return vote_merge.approve_ci(self.gh, 7, local)

    def test_approving_a_fork_run(self):
        waiting = run(conclusion="action_required")
        self.gh.runs = [waiting]
        self.assertEqual(2, self.approve())
        self.gh.approved = []
        self.assertIsNone(self.approve(lambda i, m: (None, "a second file")))
        for part in ("/pulls/7", "/runs?", "/git/ref/heads/main"):
            self.gh.broken = part
            self.assertIsNone(self.approve(), part)
        self.gh.broken = None

        def push_meanwhile(info, main):
            self.assertEqual(SHA, info["head"]["sha"])                 # the run's commit is the one looked at
            self.gh.info["head"]["sha"] = OTHER
            return "demo-team", None

        self.assertIsNone(self.approve(push_meanwhile))
        self.assertIsNone(self.approve())                              # the run is of the old content
        self.assertEqual([], self.gh.approved)

    def test_a_weak_approval_setting_stops_everything(self):
        self.gh.policy = "first_time_contributors"
        self.refused("nothing is merged")
        self.assertEqual([], self.gh.labels)
        self.gh.runs = [run(conclusion="action_required")]
        self.assertIsNone(self.approve())
        self.assertEqual([], self.gh.approved)

    def test_a_merge_that_is_not_the_one_file_pauses_merging(self):
        self.assertEqual(7, self.merge(), self.out)
        self.assertFalse(os.path.exists(self.pause))
        self.assertNotIn("NOTE", self.out)
        self.gh = Fake()
        self.gh.landed["commit"] = {"message": "something else", "author": {"email": "demo@example.com"}}
        self.assertEqual(7, self.merge())
        self.assertEqual(2, self.out.count("NOTE"))
        self.assertFalse(os.path.exists(self.pause))                  # reported only
        for spoil in (dict(files=self.gh.landed["files"] + [{"status": "removed", "filename": "SPEC.md"}]),
                      dict(parents=[1, 2]), dict(files=None), None):
            self.gh = Fake()
            if spoil is None:                                  # main's tip is not the merge commit
                self.gh.tip = MAIN
            else:
                self.gh.landed.update(spoil)
            self.assertEqual(7, self.merge())
            self.assertIn("TELL THE OWNER AND THE CEO", self.out)
            self.assertTrue(os.path.exists(self.pause))
            os.remove(self.pause)

    def test_the_review_is_of_this_commit_and_the_last_word_counts(self):
        self.review("no")
        self.refused("no safety review")
        os.remove(self.record)
        self.review("ok", OTHER)
        self.refused("no safety review")

    def test_an_edit_takes_the_label_off(self):
        self.gh.labels = [schema.SUBMISSION_LABEL]
        self.gh.info["head"]["sha"] = OTHER
        self.refused("has not passed")
        self.assertEqual([], self.gh.labels)

    def test_any_failed_call_means_not_met(self):
        for part in ("/pulls/7", "/git/ref/heads/main", "/runs?", "/jobs?", "/timeline?", "/reactions?", "user/", "/permission", "/commits?"):
            with self.subTest(part):
                self.gh = Fake()
                self.gh.broken = part
                try:
                    self.merge()
                except vote_merge.ApiError:
                    pass
                self.assertEqual([], self.gh.merged)

    def test_a_commit_that_changes_after_the_first_reading(self):
        readings, original = [], self.gh.get

        def get(path):
            answer = original(path)
            if path.endswith("/pulls/7"):
                readings.append(1)
                if len(readings) > 1:
                    answer["head"]["sha"] = OTHER
            return answer

        self.gh.get = get
        self.refused("changed while this ran")

    def test_pause_one_a_day_and_an_old_checkout(self):
        self.gh.commits = [{"commit": {"message": "[vote-merge] add workflow x (#3)"}}]
        self.refused("last 24 hours")
        self.gh.commits = []
        self.refused("not a clean copy", current=lambda main: False)
        open(self.pause, "w").close()
        self.refused("paused")


class Local(unittest.TestCase):
    """The checks run again with this code on a made-up repository."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.repo = cls.folder.name
        with open(os.path.join(ROOT, "workflows", "software-squad", "workflow.json"), encoding="utf-8") as f:
            cls.example = json.load(f)
        cls.git("init", "-q")
        cls.write("workflows/software-squad/workflow.json", json.dumps(cls.example))
        cls.main = cls.commit()

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    @classmethod
    def git(cls, *args):
        return subprocess.run(["git", "-C", cls.repo, "-c", "user.name=demo-dev", "-c", "user.email=demo-dev@users.noreply.github.com",
                               *args], capture_output=True, text=True, check=True).stdout.strip()

    @classmethod
    def write(cls, name, text):
        os.makedirs(os.path.dirname(os.path.join(cls.repo, name)), exist_ok=True)
        with open(os.path.join(cls.repo, name), "w", encoding="utf-8") as f:
            f.write(text)

    @classmethod
    def commit(cls, message="x"):
        cls.git("add", "-A")
        cls.git("commit", "-q", "--allow-empty", "-m", message)
        return cls.git("rev-parse", "HEAD")

    def judge(self, files, body="- [x] I agree to license it under CC BY 4.0", links=(), author="demo-author"):
        self.git("checkout", "-q", "-B", "side", self.main)
        for name, text in files.items():
            self.write(name, text)
        for name in links:
            os.makedirs(os.path.dirname(os.path.join(self.repo, name)), exist_ok=True)
            os.symlink("/etc/hosts", os.path.join(self.repo, name))
        info = {"number": 7, "head": {"sha": self.commit()}, "body": body, "user": {"login": author, "id": 1, "type": "User"}}
        return vote_merge.check_locally(self.repo, info, self.main)[1]

    def workflow(self, wid="demo-team", **more):
        return json.dumps({**self.example, "id": wid, "author": "demo-author", **more})

    def test_one_new_good_file(self):
        self.assertIsNone(self.judge({"workflows/demo-team/workflow.json": self.workflow()}))

    def test_what_is_refused(self):
        path, good = "workflows/demo-team/workflow.json", self.workflow()
        for name, why, args in (
                ("a second file", "exactly one", dict(files={path: good, "README.md": "x"})),
                ("a CI file", "maintainer", dict(files={".github/workflows/hub.yml": "x"})),
                ("an edit", "one new plain file", dict(files={"workflows/software-squad/workflow.json": self.workflow("software-squad")})),
                ("a link", "one new plain file", dict(files={}, links=[path])),
                ("capitals", "maintainer", dict(files={"workflows/Demo-Team/workflow.json": good})),
                ("another's name", "pr-check", dict(files={path: good}, author="demo-op")),
                ("a bad file", "check", dict(files={path: "{}"})),
                ("no license box", "license box", dict(files={path: good}, body="- [ ] CC BY 4.0")),
                ("a ticked box in a comment", "license box", dict(files={path: good}, body="<!--\n- [x] CC BY 4.0\n-->\n- [ ] CC BY 4.0"))):
            with self.subTest(name):
                self.assertIn(why, self.judge(**args) or "")

    def test_an_id_that_exists_in_another_case(self):
        def add(parent, path, text):      # through the index only: a file system without case would fold the two folders
            self.git("read-tree", parent)
            blob = subprocess.run(["git", "-C", self.repo, "hash-object", "-w", "--stdin"], input=text, capture_output=True,
                                  text=True, check=True).stdout.strip()
            self.git("update-index", "--add", "--cacheinfo", "100644,%s,%s" % (blob, path))
            return self.git("commit-tree", self.git("write-tree"), "-p", parent, "-m", "x")

        main = add(self.main, "workflows/Demo-Team/notes", "x")
        head = add(main, "workflows/demo-team/workflow.json", self.workflow())
        info = {"number": 7, "head": {"sha": head}, "body": "", "user": {"login": "demo-author", "id": 1, "type": "User"}}
        self.assertIn("exists already", vote_merge.check_locally(self.repo, info, main)[1])

    def test_two_merge_bases_are_refused(self):
        from tests.test_hub_pr import two_starting_points
        self.git("checkout", "-q", "-f", "--detach", self.main)
        main, attack = two_starting_points(self.git, self.write, self.commit)
        info = {"number": 7, "head": {"sha": attack}, "body": "- [x] CC BY 4.0", "user": {"login": "some-person", "id": 1, "type": "User"}}
        wid, why = vote_merge.check_locally(self.repo, info, main)
        self.assertEqual((None, True), (wid, "common starting point" in why))

    def test_something_hidden_in_an_earlier_commit_is_not_in_the_difference(self):
        self.git("checkout", "-q", "-B", "side", self.main)
        self.write("extra", "x")
        self.commit()
        os.remove(os.path.join(self.repo, "extra"))
        self.write("workflows/demo-team/workflow.json", self.workflow())
        info = {"number": 7, "head": {"sha": self.commit()}, "body": "- [x] CC BY 4.0", "user": {"login": "demo-author", "id": 1, "type": "User"}}
        self.assertIsNone(vote_merge.check_locally(self.repo, info, self.main)[1])     # a squash merge takes the difference only


class WholeWay(unittest.TestCase):
    """A submission on a copy of this repository's own files, through every command that judges it, as CI and the PM run them."""
    def test_a_good_submission_passes_and_the_two_starting_points_trick_does_not(self):
        from tests.test_hub_pr import two_starting_points
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        repo = os.path.join(folder.name, "repo")

        def git(*args):
            return subprocess.run(["git", "-C", repo, "-c", "user.name=demo-dev", "-c", "user.email=demo-dev@users.noreply.github.com",
                                   *args], capture_output=True, text=True, check=True).stdout.strip()

        def write(name, text):
            os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
            with open(os.path.join(repo, name), "w", encoding="utf-8") as f:
                f.write(text)

        def commit(message):
            git("add", "-A")
            git("commit", "-q", "-m", message)
            return git("rev-parse", "HEAD")

        listed = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0")
        for name in filter(None, listed):
            os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, name), os.path.join(repo, name), follow_symlinks=False)
        git("init", "-q")
        main = commit("the repository")
        with open(os.path.join(ROOT, "workflows", "software-squad", "workflow.json"), encoding="utf-8") as f:
            flow = json.dumps({**json.load(f), "id": "demo-team", "author": "some-person"})
        write("workflows/demo-team/workflow.json", flow)
        head = commit("a submission")

        def check_all(main, head):
            env = dict(os.environ, PR_BASE=main, PR_HEAD=head, PR_AUTHOR="some-person", PR_OWNER="the-owner")
            dest = tempfile.mkdtemp(dir=folder.name)
            return [subprocess.run([sys.executable, "-m", "caimander", "hub", *command], cwd=repo, env=env,
                                   capture_output=True).returncode
                    for command in (["pr-check"], ["pr-extract", dest], ["check", os.path.join(dest, "workflows")])]

        def locally(main, head):
            info = {"number": 7, "head": {"sha": head}, "body": "- [x] CC BY 4.0",
                    "user": {"login": "some-person", "id": 1, "type": "User"}}
            return vote_merge.check_locally(repo, info, main)

        git("checkout", "-q", "-f", head)
        self.assertEqual([0, 0, 0], check_all(main, head))
        self.assertEqual(("demo-team", None), locally(main, head))
        git("checkout", "-q", "-f", "--detach", main)
        moved, attack = two_starting_points(git, write, commit)
        git("checkout", "-q", "-f", attack)
        self.assertEqual(1, check_all(moved, attack)[0])
        self.assertIsNone(locally(moved, attack)[0])


class Numbers(unittest.TestCase):
    def test_every_text_states_the_numbers_of_the_code(self):
        likes, days, age = schema.VOTE_LIKES, schema.VOTE_DAYS, schema.VOTE_ACCOUNT_DAYS
        for name, parts in (("site/contribute/index.html", ("%d 👍" % likes, "%d days</b>" % days, "%d days old" % age)),
                            ("site/zh/contribute/index.html", ("%d 個 👍" % likes, "%d 天</b>" % days, "%d 天的帳號" % age)),
                            ("CONTRIBUTING.md", ("%d 👍" % likes, "**%d days**" % days, "**%d days** old" % age)),
                            ("CONTRIBUTING.zh-TW.md", ("%d 個 👍" % likes, "**%d 天**" % days, "**%d 天**的帳號" % age)),
                            (".github/PULL_REQUEST_TEMPLATE.md", ("%d 👍" % likes, "%d days" % days)),
                            ("SPEC.md", ("%d `+1`" % likes, "%d days, counted" % days, "%d days" % age))):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                text = f.read()
            for part in parts:
                self.assertIn(part, text, "%s: %s" % (name, part))

    def test_the_right_to_change_the_criteria_is_stated(self):
        for name, part in (("site/contribute/index.html", "We may change these criteria at any time."),
                           ("CONTRIBUTING.md", "We may change these criteria at any time."),
                           ("site/zh/contribute/index.html", "我們保有隨時更改這些標準的權利"),
                           ("CONTRIBUTING.zh-TW.md", "我們保有隨時更改這些標準的權利")):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                text = f.read()
            self.assertIn(part, text, name)


if __name__ == "__main__":
    unittest.main()
