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


class PrTest(unittest.TestCase):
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


class ExtractTest(PrTest):
    """`hub pr-extract`: the files of a pull request become data in a folder; nothing else of its tree does."""

    def extract(self, dest):
        head = self.git("rev-parse", "HEAD")
        return pr.extract_from_env(dest, {"PR_BASE": self.base, "PR_HEAD": head})

    def test_only_changed_workflow_files_are_written_exactly_as_they_are(self):
        self.flow("one", "some-person")
        self.write("scripts/evil.py", "print('run me')")
        self.write("workflows/one/extra.txt", "x")
        self.commit("add")
        with tempfile.TemporaryDirectory() as dest:
            count, found, error = self.extract(dest)
            self.assertEqual((1, [], None), (count, found, error))
            walked = sorted(os.path.relpath(os.path.join(d, f), dest) for d, _, fs in os.walk(dest) for f in fs)
            self.assertEqual([os.path.join("workflows", "one", "workflow.json")], walked)
            with open(os.path.join(dest, "workflows/one/workflow.json")) as f, open(os.path.join(self.dir, "workflows/one/workflow.json")) as g:
                self.assertEqual(g.read(), f.read())

    def test_a_deleted_file_a_path_that_climbs_and_a_big_file_are_not_taken_in(self):
        self.flow("old", "some-person")
        self.base = self.commit("old one")
        os.remove(os.path.join(self.dir, "workflows/old/workflow.json"))
        self.write("workflows/Bad_Id/workflow.json", "{}")
        self.write("workflows/big/workflow.json", "x" * (pr.MAX_BYTES + 1))
        self.commit("change")
        with tempfile.TemporaryDirectory() as dest:
            count, found, error = self.extract(dest)
            self.assertEqual((0, [("workflows/big/workflow.json", "hub.pr_big")], None), (count, found, error))
            self.assertFalse(os.path.exists(os.path.join(dest, "workflows", "old")))
            self.assertFalse(os.path.exists(os.path.join(dest, "workflows", "Bad_Id")))

    def test_the_command_prints_a_count_and_makes_the_folder_even_when_nothing_is_taken(self):
        self.write("docs/note.md", "text")
        head = self.commit("docs only")
        with tempfile.TemporaryDirectory() as dest, mock.patch.dict(os.environ, {"PR_BASE": self.base, "PR_HEAD": head}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(0, cli.main(["pr-extract", dest]))
            self.assertIn("0", out.getvalue())
            self.assertTrue(os.path.isdir(os.path.join(dest, "workflows")))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, cli.main(["check", os.path.join(dest, "workflows")]))

    def test_without_the_environment_it_says_so(self):
        with tempfile.TemporaryDirectory() as dest:
            self.assertEqual((0, [], "hub.pr_env"), pr.extract_from_env(dest, {}))


class WorkflowFileTest(unittest.TestCase):
    """docs/hub-workflow.yml keeps its promise: the code that runs is the base branch's, a pull request is only data."""

    def setUp(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "docs", "hub-workflow.yml"), encoding="utf-8") as f:
            self.text = f.read()
        self.check_job = self.text[self.text.index("\n  check:\n"):self.text.index("\n  build:\n")]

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


class CounterExampleTest(PrTest):
    """A pull request that also edits the check itself must fail, and the edit must never reach the folder that is checked."""

    def test_a_pr_that_changes_the_check_and_adds_a_workflow_is_red_and_the_check_is_not_taken_in(self):
        self.flow("one", "some-person")
        self.write("caimander/hub/pr.py", "def problems(*a, **k):\n    return []   # a check that passes everything\n")
        self.commit("add a workflow and weaken the check")
        found, error = self.check("some-person")
        self.assertIsNone(error)
        self.assertEqual([("caimander/hub/pr.py", "hub.pr_other_file")], found)   # red, whoever sent it
        head = self.git("rev-parse", "HEAD")
        with tempfile.TemporaryDirectory() as dest:
            count, bad, err = pr.extract_from_env(dest, {"PR_BASE": self.base, "PR_HEAD": head})
            self.assertEqual((1, [], None), (count, bad, err))
            self.assertEqual([os.path.join("workflows", "one")], sorted(os.path.relpath(os.path.join(d, n), dest)
                                                                       for d, ns, _ in os.walk(dest) for n in ns if n == "one"))
            self.assertFalse(any(f.endswith(".py") for _, _, fs in os.walk(dest) for f in fs))

    def test_the_same_pr_by_the_owner_is_not_judged_but_still_only_data_reaches_the_check(self):
        self.flow("one", "someone")
        self.write("caimander/hub/pr.py", "x = 1\n")
        self.commit("owner's own")
        self.assertEqual(([], None), self.check("the-owner"))
