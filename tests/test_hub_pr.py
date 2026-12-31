"""`caimander hub pr-check`: a contribution touches only workflows/<id>/workflow.json, and its author sent it."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from caimander import i18n
from caimander.hub import cli, pr

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", "-c", "commit.gpgsign=false"]


class GitCase(unittest.TestCase):
    """A scratch git repository with a base commit; the pull request is whatever is committed after it."""
    def setUp(self):
        i18n.set_lang("en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        here = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, here)
        self.git("init", "-q")
        self.write("README.md", "start")
        self.base = self.commit("base")

    def git(self, *args):
        return subprocess.run(GIT + list(args), cwd=self.dir, check=True, capture_output=True, text=True).stdout.strip()

    def write(self, path, text):
        full = os.path.join(self.dir, path)
        os.makedirs(os.path.dirname(full) or ".", exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def flow(self, name, author, contributors=()):
        self.write("workflows/%s/workflow.json" % name, json.dumps({"author": author, "contributors": list(contributors)}))

    def check(self, author, owner="the-owner"):
        head = self.git("rev-parse", "HEAD")
        env = {"PR_BASE": self.base, "PR_HEAD": head, "PR_AUTHOR": author, "PR_OWNER": owner}
        return pr.run_from_env(env)


def two_starting_points(git, write, commit):
    """main has two merge bases with the returned commit, whose three-dot difference is only the new workflow file while merging
    it takes a file away from main. Returns (main, attack)."""
    start = git("rev-parse", "HEAD")
    # git's three dots take the newer of the two: the attacker picks the dates, and here they are fixed, not the clock's
    with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2030-01-02T00:00:00Z"}):
        write("kept-a", "a")
        first = commit("a")
    git("checkout", "-q", "--detach", start)
    with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2030-01-01T00:00:00Z"}):
        write("kept-b", "b")
        second = commit("b")
    git("checkout", "-q", "--detach", first)
    git("merge", "-q", "--no-ff", "-m", "main", second)
    main = git("rev-parse", "HEAD")
    git("checkout", "-q", "--detach", first)
    write("workflows/demo-team/workflow.json", json.dumps({"author": "some-person"}))
    git("add", "-A")
    attack = git("commit-tree", git("write-tree"), "-p", first, "-p", second, "-m", "attack")
    git("checkout", "-q", "-f", main)
    return main, attack


class KeptFilesTest(GitCase):
    def test_the_repository_s_own_files_under_workflows_are_passed_over_by_the_extract_only(self):
        self.write("workflows/LICENSE", "text")
        self.write("workflows/README.md", "text")
        self.base = self.commit("main has them")
        self.flow("one", "some-person")
        head = self.commit("add")
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((1, [], None), pr.extract_from_env(dest, {"PR_HEAD": head}))
            self.assertEqual(["one"], os.listdir(os.path.join(dest, "workflows")))
        for name in ("workflows/LICENSE", "workflows/README.md"):
            self.write(name, "changed")
            self.commit("touch")
            found, error = self.check("some-person")
            self.assertIn((name, "hub.pr_other_file"), found)
        os.chmod(os.path.join(self.dir, "workflows/README.md"), 0o755)
        self.write("workflows/other.md", "x")
        with tempfile.TemporaryDirectory() as dest:
            found = pr.extract_from_env(dest, {"PR_HEAD": self.commit("not plain, and another name")})[1]
        self.assertEqual([("workflows/README.md", "hub.pr_not_plain"), ("workflows/other.md", "hub.pr_stray")], found)


class PrTest(GitCase):
    def test_two_merge_bases_can_not_hide_what_the_merge_takes_away(self):
        main, attack = two_starting_points(self.git, self.write, self.commit)
        self.assertEqual("workflows/demo-team/workflow.json", self.git("diff", "--name-only", main + "..." + attack))   # the trick
        would = self.git("merge-tree", "--write-tree", main, attack).split()[0]
        self.assertIn("D\tkept-b", self.git("diff", "--name-status", main, would))
        env = {"PR_BASE": main, "PR_HEAD": attack, "PR_AUTHOR": "some-person", "PR_OWNER": "the-owner"}
        self.assertEqual(([("(pull request)", "hub.pr_merge")], None), pr.run_from_env(env))

    def test_a_branch_behind_main_passes_and_a_conflict_or_an_old_git_does_not(self):
        self.flow("one", "some-person")
        head = self.commit("add")
        self.git("checkout", "-q", "--detach", self.base)
        self.write("README.md", "main moved")
        main = self.commit("main")
        env = {"PR_BASE": main, "PR_HEAD": head, "PR_AUTHOR": "some-person", "PR_OWNER": "the-owner"}
        self.assertEqual(([], None), pr.run_from_env(env))

        def old_git(args, **kw):
            if "merge-tree" in args:
                raise subprocess.CalledProcessError(129, args)
            return subprocess.run(args, **kw)

        self.assertEqual(([("(pull request)", "hub.pr_merge")], None), pr.run_from_env(env, run=old_git))
        self.git("checkout", "-q", "--detach", main)
        self.write("workflows/one/workflow.json", "something else")
        env["PR_BASE"] = self.commit("same place")
        self.assertEqual(([("(pull request)", "hub.pr_merge")], None), pr.run_from_env(env))

    def test_a_contribution_that_changes_only_its_own_file_by_its_author_passes(self):
        self.flow("one", "Some-Person")
        self.commit("add")
        self.assertEqual(([], None), self.check("some-person"))

    def test_a_listed_contributor_may_send_a_change(self):
        self.flow("one", "somebody-else", ["some-person"])
        self.commit("add")
        self.assertEqual(([], None), self.check("some-person"))

    def test_another_file_in_the_same_pull_request_fails(self):
        self.flow("one", "some-person")
        self.write("caimander/x.py", "print(1)")
        self.write("workflows/README.md", "x")
        self.commit("add")
        found, error = self.check("some-person")
        self.assertIsNone(error)
        self.assertEqual({("caimander/x.py", "hub.pr_other_file"), ("workflows/README.md", "hub.pr_other_file")}, set(found))

    def test_an_author_that_is_not_the_sender_fails(self):
        self.flow("one", "someone-else")
        self.commit("add")
        self.assertEqual(([("workflows/one/workflow.json", "hub.pr_author")], None), self.check("some-person"))

    def test_a_file_that_is_not_json_fails(self):
        self.write("workflows/one/workflow.json", "not json")
        self.commit("add")
        self.assertEqual(([("workflows/one/workflow.json", "hub.pr_unreadable")], None), self.check("some-person"))

    def test_the_owner_and_changes_that_hold_no_workflow_are_not_checked(self):
        self.flow("one", "someone-else")
        self.write("caimander/x.py", "print(1)")
        self.commit("owner work")
        self.assertEqual(([], None), self.check("The-Owner"))
        self.git("checkout", "-q", self.base)
        self.write("caimander/y.py", "print(2)")
        self.commit("code only")
        self.assertEqual(([], None), self.check("some-person"))

    def test_main_moving_on_is_not_the_pull_requests_doing(self):
        self.git("checkout", "-q", "-b", "topic")
        self.flow("one", "some-person")
        topic = self.commit("add")
        self.git("checkout", "-q", "-")
        self.write("caimander/new.py", "print(3)")  # main goes on while the pull request waits
        main = self.commit("main moves")
        env = {"PR_BASE": main, "PR_HEAD": topic, "PR_AUTHOR": "some-person", "PR_OWNER": "o"}
        self.assertEqual(([], None), pr.run_from_env(env))

    def test_a_deleted_workflow_is_allowed_by_this_rule(self):
        self.flow("one", "someone-else")
        self.base = self.commit("seed")
        os.remove(os.path.join(self.dir, "workflows", "one", "workflow.json"))
        self.commit("remove")
        self.assertEqual(([], None), self.check("some-person"))

    def test_missing_or_odd_values_are_an_error_not_a_pass(self):
        self.assertEqual(([], "hub.pr_env"), pr.run_from_env({"PR_BASE": "x", "PR_HEAD": "y", "PR_AUTHOR": "a", "PR_OWNER": "o"}))
        self.assertEqual(([], "hub.pr_env"), pr.run_from_env({}))

    def test_cli_exit_codes_and_names_are_made_safe(self):
        self.flow("one", "someone-else")
        self.write("odd\x1b[2J name.txt", "x")
        self.commit("add")
        env = {"PR_BASE": self.base, "PR_HEAD": self.git("rev-parse", "HEAD"), "PR_AUTHOR": "some-person", "PR_OWNER": "o"}
        err = io.StringIO()
        with mock.patch.dict(os.environ, dict(env, LANG="en_US.UTF-8")), contextlib.redirect_stderr(err):
            self.assertEqual(1, cli.main(["pr-check"]))
        self.assertNotIn("\x1b", err.getvalue())
        self.assertIn("workflows/one/workflow.json", err.getvalue())
        with mock.patch.dict(os.environ, {"PR_BASE": "", "PR_HEAD": "", "PR_AUTHOR": "", "PR_OWNER": ""}), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(1, cli.main(["pr-check"]))


if __name__ == "__main__":
    unittest.main()


class ExtractTest(GitCase):
    """`hub pr-extract`: the whole workflows/ of the head commit is rebuilt as data; nothing else of its tree is, and anything
    that is not a plain workflows/<id>/workflow.json is reported."""

    def extract(self, dest):
        return pr.extract_from_env(dest, {"PR_HEAD": self.git("rev-parse", "HEAD")})

    def files(self, dest):
        return sorted(os.path.relpath(os.path.join(d, f), dest) for d, _, fs in os.walk(dest) for f in fs)

    def add_link(self, path, target):
        full = os.path.join(self.dir, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        os.symlink(target, full)

    def test_plain_workflow_files_are_written_under_workflows_exactly_as_they_are(self):
        self.flow("one", "some-person")
        self.flow("two", "other")
        self.write("scripts/evil.py", "print('run me')")
        self.commit("add")
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((2, [], None), self.extract(dest))
            self.assertEqual([os.path.join("workflows", n, "workflow.json") for n in ("one", "two")], self.files(dest))
            with open(os.path.join(dest, "workflows/one/workflow.json")) as f, open(os.path.join(self.dir, "workflows/one/workflow.json")) as g:
                self.assertEqual(g.read(), f.read())

    def test_a_link_to_a_system_file_is_reported_and_never_followed(self):
        self.add_link("workflows/evil/workflow.json", "/etc/hosts")
        self.commit("link")
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((0, [("workflows/evil/workflow.json", "hub.pr_not_plain")], None), self.extract(dest))
            self.assertEqual([], self.files(dest))

    def test_a_folder_where_the_file_should_be_is_reported(self):
        self.write("workflows/odd/workflow.json/inner.txt", "x")
        self.commit("folder")
        with tempfile.TemporaryDirectory() as dest:
            count, found, error = self.extract(dest)
            self.assertEqual((0, [("workflows/odd/workflow.json/inner.txt", "hub.pr_stray")], None), (count, found, error))

    def test_a_submodule_an_executable_a_stray_file_and_a_bad_id_are_reported(self):
        self.flow("good", "x")
        self.write("workflows/good/notes.md", "x")
        self.write("workflows/Bad_Id/workflow.json", "{}")
        self.write("workflows/exec/workflow.json", "{}")
        os.chmod(os.path.join(self.dir, "workflows/exec/workflow.json"), 0o755)
        self.git("add", "-A")
        self.git("update-index", "--add", "--cacheinfo", "160000,%s,workflows/sub/workflow.json" % self.base)   # a gitlink
        self.git("commit", "-q", "-m", "mixed")
        with tempfile.TemporaryDirectory() as dest:
            count, found, error = self.extract(dest)
            self.assertEqual(None, error)
            self.assertEqual(1, count)       # only workflows/good/workflow.json was a plain, well-named file
            self.assertEqual({("workflows/good/notes.md", "hub.pr_stray"), ("workflows/Bad_Id/workflow.json", "hub.pr_stray"),
                              ("workflows/exec/workflow.json", "hub.pr_not_plain"), ("workflows/sub/workflow.json", "hub.pr_not_plain")},
                             set(found))
            self.assertEqual([os.path.join("workflows", "good", "workflow.json")], self.files(dest))

    def test_a_workflows_link_at_the_top_is_reported(self):
        self.add_link("workflows", "/etc")
        self.commit("top link")
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((0, [("workflows", "hub.pr_not_plain")], None), self.extract(dest))

    def test_a_big_file_is_reported_without_being_read(self):
        self.write("workflows/big/workflow.json", "x" * (pr.MAX_BYTES + 1))
        self.commit("big")
        calls = []

        def spy(cmd, **kw):
            calls.append(cmd)
            return subprocess.run(cmd, **kw)
        head = self.git("rev-parse", "HEAD")
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((0, [("workflows/big/workflow.json", "hub.pr_big")], None), pr.extract_from_env(dest, {"PR_HEAD": head}, run=spy))
        self.assertFalse(any(c[:3] == ["git", "cat-file", "blob"] for c in calls))

    def test_too_many_entries_are_refused_not_walked(self):
        with mock.patch.object(pr, "MAX_FILES", 3):
            for n in range(4):
                self.flow("w%d" % n, "x")
            self.commit("many")
            with tempfile.TemporaryDirectory() as dest:
                self.assertEqual((0, [("workflows", "hub.pr_too_many")], None), self.extract(dest))
                self.assertEqual([], self.files(dest))

    def test_the_command_then_check_passes_a_good_file_end_to_end(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "workflows", "software-squad", "workflow.json"), encoding="utf-8") as f:
            self.write("workflows/software-squad/workflow.json", f.read())
        head = self.commit("a real workflow")
        with tempfile.TemporaryDirectory() as dest, mock.patch.dict(os.environ, {"PR_HEAD": head}):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, cli.main(["pr-extract", dest]))
                self.assertEqual(0, cli.main(["check", os.path.join(dest, "workflows")]))

    def test_the_command_fails_on_a_link_and_prints_the_place_only(self):
        self.add_link("workflows/evil/workflow.json", "/etc/hosts")
        head = self.commit("link")
        with tempfile.TemporaryDirectory() as dest, mock.patch.dict(os.environ, {"PR_HEAD": head}):
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                self.assertEqual(1, cli.main(["pr-extract", dest]))
            self.assertIn("workflows/evil/workflow.json", err.getvalue())
            self.assertNotIn("/etc/hosts", err.getvalue())

    def test_nothing_under_workflows_gives_an_empty_folder_that_checks_clean(self):
        self.write("docs/note.md", "text")
        head = self.commit("docs only")
        with tempfile.TemporaryDirectory() as dest, mock.patch.dict(os.environ, {"PR_HEAD": head}):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, cli.main(["pr-extract", dest]))
                self.assertTrue(os.path.isdir(os.path.join(dest, "workflows")))
                self.assertEqual(0, cli.main(["check", os.path.join(dest, "workflows")]))

    def test_without_the_environment_it_says_so(self):
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((0, [], "hub.pr_env"), pr.extract_from_env(dest, {}))


class ReadLimitsTest(GitCase):
    """pr-check reads a changed file only after looking at its size, and a nesting it cannot parse is a red line, not a traceback."""

    def test_a_deeply_nested_file_is_one_red_line(self):
        self.write("workflows/deep/workflow.json", "[" * 100000 + "]" * 100000)
        self.commit("deep")
        self.assertEqual(([("workflows/deep/workflow.json", "hub.pr_unreadable")], None), self.check("some-person"))

    def test_a_file_over_the_size_limit_is_unreadable_and_never_loaded(self):
        self.write("workflows/big/workflow.json", '{"author": "%s"}' % ("x" * (pr.MAX_BYTES + 10)))
        self.commit("big")
        seen = []

        def spy(cmd, **kw):
            seen.append(cmd)
            return subprocess.run(cmd, **kw)
        head = self.git("rev-parse", "HEAD")
        env = {"PR_BASE": self.base, "PR_HEAD": head, "PR_AUTHOR": "some-person", "PR_OWNER": "the-owner"}
        self.assertEqual(([("workflows/big/workflow.json", "hub.pr_unreadable")], None), pr.run_from_env(env, run=spy))
        self.assertFalse(any(c[:3] == ["git", "cat-file", "blob"] for c in seen))

    def check(self, author):
        head = self.git("rev-parse", "HEAD")
        return pr.run_from_env({"PR_BASE": self.base, "PR_HEAD": head, "PR_AUTHOR": author, "PR_OWNER": "the-owner"})



class CounterExampleTest(GitCase):
    """A pull request that also edits the check itself must fail, and the edit must never reach the folder that is checked."""

    def test_a_pr_that_changes_the_check_and_adds_a_workflow_is_red_and_the_check_is_not_taken_in(self):
        self.flow("one", "some-person")
        self.write("caimander/hub/pr.py", "def problems(*a, **k):\n    return []   # a check that passes everything\n")
        head = self.commit("add a workflow and weaken the check")
        found, error = pr.run_from_env({"PR_BASE": self.base, "PR_HEAD": head, "PR_AUTHOR": "some-person", "PR_OWNER": "the-owner"})
        self.assertIsNone(error)
        self.assertEqual([("caimander/hub/pr.py", "hub.pr_other_file")], found)   # red, whoever sent it
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((1, [], None), pr.extract_from_env(dest, {"PR_HEAD": head}))
            self.assertFalse(any(f.endswith(".py") for _, _, fs in os.walk(dest) for f in fs))

    def test_the_same_pr_by_the_owner_is_not_judged_but_still_only_data_reaches_the_check(self):
        self.flow("one", "someone")
        self.write("caimander/hub/pr.py", "x = 1\n")
        head = self.commit("owner's own")
        self.assertEqual(([], None), pr.run_from_env({"PR_BASE": self.base, "PR_HEAD": head, "PR_AUTHOR": "the-owner", "PR_OWNER": "the-owner"}))


class WorkflowFileTest(unittest.TestCase):
    """docs/hub-workflow.yml keeps its promise: the code that runs is the base branch's, a pull request is only data."""

    def setUp(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "docs", "hub-workflow.yml"), encoding="utf-8") as f:
            self.text = f.read()
        self.check_job = self.text[self.text.index("\n  check:\n"):self.text.index("\n  pr-code:\n")]
        self.untrusted_job = self.text[self.text.index("\n  pr-code:\n"):self.text.index("\n  nft:\n")]

    def test_the_trigger_is_pull_request_never_pull_request_target(self):
        self.assertIn("pull_request:", self.text)
        self.assertNotIn("pull_request_target", self.text)

    def test_the_checkout_takes_the_base_and_never_the_head(self):
        self.assertIn("ref: ${{ github.event.pull_request.base.sha || github.sha }}", self.check_job)
        self.assertEqual(1, self.check_job.count("actions/checkout@"))
        checkout = self.check_job[self.check_job.index("actions/checkout@"):self.check_job.index("actions/setup-python@")]
        self.assertNotIn("head", checkout.replace("fetch-depth", ""))
        self.assertIn("persist-credentials: false", checkout)

    def test_nothing_runs_a_file_of_the_pull_request(self):
        for line in self.check_job.splitlines():
            if "RUNNER_TEMP" in line and "run:" not in line:
                self.assertIn("python3 -m caimander hub ", line)      # the folder is only ever handed to our own command as data
        self.assertNotIn("bash ", self.check_job.replace("bash -", ""))
        self.assertIn('python3 -m caimander hub check "${RUNNER_TEMP}/pr/workflows"', self.check_job)

    def test_values_of_the_pull_request_go_through_env_not_into_commands(self):
        for line in self.check_job.splitlines():
            if "run:" in line or line.strip().startswith(("python3", "git ")):
                self.assertNotIn("${{", line, line)

    def test_the_token_stays_read_only_and_there_are_no_secrets(self):
        self.assertIn("permissions:\n  contents: read", self.text)
        self.assertNotIn("secrets.", self.check_job)

    def test_the_untrusted_job_is_separate_read_only_and_nothing_waits_for_it(self):
        self.assertIn("if: github.event_name == 'pull_request'", self.untrusted_job)
        self.assertIn("permissions:\n      contents: read", self.untrusted_job)
        self.assertNotIn("secrets.", self.untrusted_job)
        self.assertNotIn("needs:", self.untrusted_job)
        self.assertIn("persist-credentials: false", self.untrusted_job)

    def test_the_whole_suite_runs_after_a_push_only_reading_and_needs_node(self):
        job = self.text[self.text.index("\n  tests:\n"):]
        self.assertIn("if: github.event_name == 'push'\n", job)
        self.assertIn("permissions:\n      contents: read", job)
        self.assertIn("persist-credentials: false", job)
        for word in ("secrets.", "needs:", "continue-on-error"):
            self.assertNotIn(word, job)
        self.assertIn("run: node --version\n", job)
        self.assertIn("run: python3 -m unittest discover -s tests -t .\n", job)

    def test_the_workflow_publishes_nothing(self):
        for word in ("deploy-pages", "upload-pages-artifact", "HUB_PAGES", "pages: write", "id-token"):
            self.assertNotIn(word, self.text, word)
        self.assertNotIn("pr-code", self.check_job)

    def test_the_job_names_say_what_a_green_light_means(self):
        self.assertIn("does not mean the pull request's own code was tested", self.check_job)
        self.assertIn("untrusted", self.untrusted_job.splitlines()[2])

    def test_a_name_is_a_plain_value_without_a_colon_that_would_break_the_yaml(self):
        for line in self.text.splitlines():
            if line.strip().startswith("name:") and not line.strip()[5:].strip().startswith(("'", '"')):
                self.assertNotIn(": ", line.strip()[5:], line)

    def test_the_header_says_what_the_check_cannot_stop(self):
        head = self.text.split("\nname: hub")[0]
        self.assertIn(".github/", head)
        self.assertIn("Require approval for all outside collaborators", head)


class AppTest(GitCase):
    """The hub's GitHub App (ADR 0002): recognised by its numeric id only; one file and its hash decide."""
    APP = 424242

    def setUp(self):
        super().setUp()
        outside = tempfile.TemporaryDirectory()      # not in the repository under test: it would be part of the pull request
        self.addCleanup(outside.cleanup)
        self.app_file = os.path.join(outside.name, "app.json")
        self.set_app(self.APP)

    def set_app(self, value):
        with open(self.app_file, "w") as f:
            f.write(json.dumps({"bot_user_id": value}))

    def sha(self, path):
        import hashlib
        with open(os.path.join(self.dir, path), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def run_pr(self, sender_id=None, body=None, login="hub-bot[bot]", file="workflows/one/workflow.json", kind="Bot"):
        head = self.git("rev-parse", "HEAD")
        body = "Approved by a maintainer.\nContent-SHA256: %s\n" % self.sha(file) if body is None else body
        env = {"PR_BASE": self.base, "PR_HEAD": head, "PR_AUTHOR": login, "PR_OWNER": "the-owner",
               "PR_AUTHOR_ID": str(self.APP if sender_id is None else sender_id), "PR_AUTHOR_TYPE": kind, "PR_BODY": body}
        return pr.run_from_env(env, app_file=self.app_file)

    def test_the_app_with_one_file_and_the_right_hash_passes_whatever_the_file_says_about_its_author(self):
        self.flow("one", "someone-the-app-does-not-know")
        self.commit("add")
        self.assertEqual(([], None), self.run_pr())

    def test_wrong_or_missing_or_doubled_hash_fails(self):
        self.flow("one", "x")
        self.commit("add")
        self.assertEqual("hub.pr_hash_differs", self.run_pr(body="Content-SHA256: " + "0" * 64)[0][0][1])
        self.assertEqual("hub.pr_hash_missing", self.run_pr(body="no hash here")[0][0][1])
        good = self.sha("workflows/one/workflow.json")
        self.assertEqual("hub.pr_hash_missing", self.run_pr(body="Content-SHA256: %s\nContent-SHA256: %s" % (good, good))[0][0][1])
        self.assertEqual("hub.pr_hash_missing", self.run_pr(body="see Content-SHA256: " + good)[0][0][1])   # not at the start of a line
        self.assertEqual([], self.run_pr(body="Content-SHA256: " + good.upper())[0])

    def test_a_second_file_another_path_or_a_deleted_file_fails(self):
        self.flow("one", "x")
        self.flow("two", "x")
        self.commit("two files")
        self.assertEqual([("(pull request)", "hub.pr_app_one")], self.run_pr(file="workflows/one/workflow.json")[0])
        self.git("reset", "-q", "--hard", self.base)
        self.write("notes/readme.md", "x")
        self.commit("other path")
        self.assertEqual("hub.pr_app_path", self.run_pr(body="Content-SHA256: " + "0" * 64, file="notes/readme.md")[0][0][1])
        self.git("reset", "-q", "--hard", self.base)
        self.flow("old", "x")
        self.base = self.commit("old exists")
        os.remove(os.path.join(self.dir, "workflows/old/workflow.json"))
        self.commit("delete it")
        self.assertEqual("hub.pr_app_path", self.run_pr(body="Content-SHA256: " + "0" * 64)[0][0][1])

    def test_a_file_too_big_for_a_workflow_is_unreadable_even_with_a_hash(self):
        self.write("workflows/one/workflow.json", "x" * (pr.MAX_BYTES + 1))
        self.commit("big")
        self.assertEqual([("workflows/one/workflow.json", "hub.pr_unreadable")], self.run_pr()[0])

    def test_a_user_whose_login_is_the_apps_but_whose_id_differs_gets_the_ordinary_rules(self):
        self.flow("one", "somebody-else")
        self.commit("add")
        found, error = self.run_pr(sender_id=7, login="hub-bot[bot]")
        self.assertEqual((None, [("workflows/one/workflow.json", "hub.pr_author")]), (error, found))   # the author rule, not the App path

    def test_the_right_number_but_a_user_of_type_user_gets_the_ordinary_rules(self):
        self.flow("one", "somebody-else")
        self.commit("add")
        for kind in ("User", "Organization", "", None, "bot"):
            self.assertEqual([("workflows/one/workflow.json", "hub.pr_author")], self.run_pr(kind=kind)[0], kind)

    def test_with_no_id_configured_there_is_no_app(self):
        self.set_app(None)
        self.flow("one", "somebody-else")
        self.commit("add")
        self.assertEqual([("workflows/one/workflow.json", "hub.pr_author")], self.run_pr()[0])
        os.remove(self.app_file)
        self.assertEqual([("workflows/one/workflow.json", "hub.pr_author")], self.run_pr()[0])

    def test_a_broken_app_file_stops_the_check(self):
        self.flow("one", "x")
        self.commit("add")
        for bad in ("{", '{"bot_user_id": "424242"}', '{"bot_user_id": true}', '{"bot_user_id": 0}', '{"bot_user_id": -3}', '{"bot_user_id": 1.5}',
                    "[]", "{}", '{"app_id": 424242}', '{"bot_user_id": 424242, "bot_user_id": 7}', '{"bot_user_id": null, "bot_user_id": 424242}'):
            with open(self.app_file, "w") as f:
                f.write(bad)
            self.assertEqual(([], "hub.pr_app_file"), self.run_pr(), bad)

    def test_a_sender_id_that_is_not_a_number_is_not_the_app(self):
        self.flow("one", "somebody-else")
        self.commit("add")
        for sender in ("", "abc", "424242 ", "0x67932", "424242.0"):
            self.assertEqual([("workflows/one/workflow.json", "hub.pr_author")], self.run_pr(sender_id=sender)[0], sender)

    def test_the_repository_file_is_blank_and_valid(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assertIsNone(pr.bot_user_id(os.path.join(here, "hub", "app.json")))
