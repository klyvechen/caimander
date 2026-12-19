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
