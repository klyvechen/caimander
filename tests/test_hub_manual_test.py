"""The by-hand test command (hub_service/manual_test.py) against the fake GitHub of the publish tests. Fake data only."""
import contextlib
import io
import os
import subprocess
import tempfile
import unittest

from caimander import i18n
from hub_service import manual_test
from tests.test_hub_publish import BOT, FORK, REPO, FakeGitHub


class ManualTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.key, cls.pub = os.path.join(cls.tmp.name, "k.pem"), os.path.join(cls.tmp.name, "p.pem")
        subprocess.run(["openssl", "genrsa", "-out", cls.key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", cls.key, "-pubout", "-out", cls.pub], check=True, capture_output=True)
        os.chmod(cls.key, 0o600)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.addCleanup(i18n.set_lang, i18n.lang())
        i18n.set_lang("en")
        self.gh = FakeGitHub(self.pub)
        self.addCleanup(self.gh.stop)
        self.gh.main = "b" * 40

    def run_tool(self, **change):
        args = {"--app-id": "4242", "--key": self.key, "--repo": REPO, "--fork": FORK, "--bot-user-id": str(BOT), "--api-url": self.gh.url}
        args.update(change)
        argv = [x for pair in args.items() for x in pair if x is not None]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err):
            code = manual_test.main(argv, out=out, now=1_900_000_000)
        return code, out.getvalue(), err.getvalue()


class RunTest(ManualTestBase):
    def mine(self):
        return [p for p in self.gh.pulls.values() if "manualtest/" in p["head"]["label"]][0]

    def other_pull(self, state="open"):
        """A pull request another account opened beforehand."""
        self.gh.pulls[50] = {"number": 50, "state": state, "merged": False, "head": {"label": "x:y", "ref": "y", "repo": {"full_name": "x/y"}},
                             "base": {"ref": "main"}, "user": {"id": 9}, "body": "", "mergeable_state": "blocked"}
        return {"--other-pull": "50"}

    def test_every_step_passes_one_line_each_and_the_test_pull_request_and_branch_are_removed(self):
        code, out, _ = self.run_tool(**self.other_pull())
        lines = out.strip().split("\n")
        self.assertEqual(0, code, out)
        self.assertEqual(["F2 pass", "F3 pass", "F1 pass", "F5 pass"], lines[:4])
        self.assertTrue(lines[4].startswith("F4 is a look at the screen"))
        self.assertTrue(lines[5].startswith("cleanup done"))
        self.assertEqual(({}, "closed", "open"), (self.gh.refs, self.mine()["state"], self.gh.pulls[50]["state"]))      # the other account's pull request is left alone
        self.assertTrue(self.mine()["head"]["label"].startswith(FORK.split("/")[0] + ":manualtest/"))                    # not `hub/`
        post = [c for c in self.gh.calls if c[0] == "POST" and c[1] == "/repos/%s/pulls" % REPO][0][3]
        self.assertIs(False, post["maintainer_can_modify"])
        self.assertEqual(1, self.gh.count("PUT", "/reviews/77/dismissals"))                                                    # the approval it made is dismissed

    def test_without_an_other_pull_f5_needs_a_manual_run_and_counts_as_not_passed(self):
        code, out, _ = self.run_tool()
        self.assertEqual(1, code)
        self.assertEqual(["F2 pass", "F3 pass", "F1 pass"], out.strip().split("\n")[:3])
        self.assertTrue(out.strip().split("\n")[3].startswith("F5 needs a manual run"))
        self.assertEqual(0, self.gh.count("POST", "/reviews"))                                                                 # it makes no pull request of its own to approve

    def test_f5_reads_the_review_decision_approved_fails_review_required_passes_nothing_fails_and_a_422_is_not_a_pass(self):
        for decision, status, expected in (("APPROVED", 200, "F5 FAIL the App's approval counted towards the required reviews"), ("REVIEW_REQUIRED", 200, "F5 pass"),
                                           (None, 200, "F5 FAIL the branch has no required review, so the question has no answer (set the rule first)"),
                                           ("REVIEW_REQUIRED", 403, "F5 pass"), ("REVIEW_REQUIRED", 422, "F5 FAIL HTTP 422")):
            self.setUp()
            self.gh.decision, self.gh.review_status = decision, status
            code, out, _ = self.run_tool(**self.other_pull())
            self.assertEqual(expected, out.strip().split("\n")[3], (decision, status))
            self.assertEqual(0 if expected == "F5 pass" else 1, code)
        self.assertEqual(0, self.gh.count("PUT", "/dismissals"))                                                               # nothing was approved in the last case

    def test_an_approval_that_was_made_is_dismissed_even_when_it_counted(self):
        self.gh.decision = "APPROVED"
        self.run_tool(**self.other_pull())
        self.assertEqual(1, self.gh.count("PUT", "/reviews/77/dismissals"))

    def test_f1_fails_when_the_author_is_not_the_given_id_without_printing_any_number(self):
        self.gh.pr_user = 31337
        code, out, err = self.run_tool(**self.other_pull())
        self.assertEqual(1, code)
        self.assertIn("F1 FAIL the pull request was not made by the id given in --bot-user-id", out)
        self.assertNotIn("31337", out + err)
        self.assertNotIn(str(BOT), out + err)
        self.assertEqual("closed", self.mine()["state"])

    def test_f2_and_f3_say_when_their_precondition_does_not_hold(self):
        self.gh.fork_main = self.gh.main
        self.gh.compare_files = [{"filename": "README.md"}]
        code, out, _ = self.run_tool(**self.other_pull())
        lines = out.strip().split("\n")
        self.assertEqual(1, code)
        self.assertTrue(lines[0].startswith("F2 FAIL precondition not met: the fork's branch is the same as upstream"))
        self.assertTrue(lines[1].startswith("F3 FAIL precondition not met: upstream has changed no file under .github/workflows/"))
        self.assertEqual({}, self.gh.refs)

    def test_a_refused_step_shows_only_its_number_and_the_cleanup_still_runs(self):
        self.gh.fail_status = 422
        self.gh.fail.append("POST /repos/%s/pulls" % REPO)
        code, out, _ = self.run_tool(**self.other_pull())
        self.assertEqual(1, code)
        self.assertEqual(["F2 pass", "F3 pass", "F1 FAIL HTTP 422"], out.strip().split("\n")[:3])
        self.assertIn("cleanup done", out)                                                                                    # a 422 means nothing was made
        self.assertEqual({}, self.gh.refs)

    def test_an_answer_of_an_unknown_shape_is_a_failure_without_a_number_and_a_made_pull_request_without_a_number_asks_for_a_look(self):
        real = self.gh.handle

        def handle(method, path, query, body, auth):
            status, answer = real(method, path, query, body, auth)
            if method == "POST" and path == "/repos/%s/pulls" % REPO:
                answer = {"no": "number"}
            return status, answer
        self.gh.handle = handle
        code, out, _ = self.run_tool(**self.other_pull())
        lines = out.strip().split("\n")
        self.assertEqual((1, "F1 FAIL HTTP -"), (code, lines[2]))
        self.assertTrue(any(x.startswith("cleanup: a test pull request may exist") for x in lines))
        self.assertNotIn("cleanup done", out)

    def test_a_branch_that_cannot_be_made_fails_f2_and_f3_and_is_still_deleted_at_the_end(self):
        self.gh.fail_status = 503
        self.gh.fail.append("POST /repos/%s/git/refs" % FORK)
        code, out, _ = self.run_tool(**self.other_pull())
        self.assertEqual(1, code)
        self.assertEqual(["F2 FAIL HTTP 503", "F3 FAIL HTTP 404"], out.strip().split("\n")[:2])
        self.assertEqual(1, self.gh.count("DELETE", "/git/refs/heads/manualtest/"))                                           # tried although it may not exist

    def test_the_cleanup_deletes_the_branch_first_and_each_step_stands_alone(self):
        real = self.gh.handle
        calls = []

        def handle(method, path, query, body, auth):
            if method == "DELETE" and "/git/refs/heads/manualtest/" in path:
                calls.append("delete")
                return 500, {"message": "boom"}
            if method == "PATCH":
                calls.append("close")
            return real(method, path, query, body, auth)
        self.gh.handle = handle
        code, out, _ = self.run_tool(**self.other_pull())
        self.assertEqual(["delete", "close"], calls)                                                                           # the failed delete did not stop the close
        self.assertEqual("closed", self.mine()["state"])
        self.assertIn("cleanup FAIL HTTP 500", out)
        self.assertEqual(1, code)

    def test_a_setup_that_fails_says_so_with_its_number_and_makes_nothing(self):
        code, out, _ = self.run_tool(**{"--app-id": "1"})                                          # the fake knows App 4242 only
        self.assertEqual((1, "setup FAIL HTTP 401\n"), (code, out))
        self.assertEqual(({}, {}), (self.gh.refs, self.gh.pulls))

    def test_nothing_secret_or_from_the_answers_is_ever_printed(self):
        self.gh.fail_status = 422
        self.gh.fail.append("POST /repos/%s/pulls" % REPO)
        for change in ({}, {"--app-id": "1"}, {"--key": os.path.join(self.tmp.name, "nope.pem")}, self.other_pull()):
            code, out, err = self.run_tool(**change)
            both = out + err
            for text in ("tok-", self.key, self.tmp.name, "boom", "Bearer", "BEGIN"):
                self.assertNotIn(text, both, (change, text))


class ArgumentTest(ManualTestBase):
    def test_bad_settings_stop_before_any_call_with_exit_code_2(self):
        for change in ({"--key": "relative.pem"}, {"--key": os.path.join(self.tmp.name, "nope.pem")}, {"--app-id": "x"}, {"--repo": "no-slash"},
                       {"--repo": "demo-org/.."}, {"--fork": "demo-org/other"}, {"--bot-user-id": "0"}, {"--openssl": "openssl"}):
            code, out, err = self.run_tool(**change)
            self.assertEqual((2, ""), (code, out), change)
            self.assertNotEqual("", err)
        self.assertEqual([], self.gh.calls)

    def test_a_key_file_others_can_read_is_refused_and_a_missing_option_is_a_usage_error(self):
        os.chmod(self.key, 0o644)
        self.addCleanup(os.chmod, self.key, 0o600)
        code, _, err = self.run_tool()
        self.assertEqual(2, code)
        self.assertNotIn(self.key, err)
        os.chmod(self.key, 0o600)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, manual_test.main(["--app-id", "1"], out=io.StringIO()))

    def test_the_command_is_not_imported_by_the_service(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in os.listdir(os.path.join(root, "hub_service")):
            if name.endswith(".py") and name != "manual_test.py":
                with open(os.path.join(root, "hub_service", name), encoding="utf-8") as f:
                    self.assertNotIn("manual_test", f.read(), name)


if __name__ == "__main__":
    unittest.main()
