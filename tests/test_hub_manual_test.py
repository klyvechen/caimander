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
    def test_every_step_passes_one_line_each_and_the_test_pull_request_and_branch_are_removed(self):
        code, out, _ = self.run_tool()
        lines = out.strip().split("\n")
        self.assertEqual(0, code, out)
        self.assertEqual(["F2 pass", "F3 pass", "F1 pass", "F5 pass"], lines[:4])
        self.assertTrue(lines[4].startswith("F4 is a look at the screen"))
        self.assertTrue(lines[5].startswith("cleanup done"))
        self.assertEqual(({}, ["closed"]), (self.gh.refs, [p["state"] for p in self.gh.pulls.values()]))        # nothing is left behind
        self.assertTrue(self.gh.pulls[1]["head"]["label"].startswith(FORK.split("/")[0] + ":hub/manualtest-"))
        post = [c for c in self.gh.calls if c[0] == "POST" and c[1] == "/repos/%s/pulls" % REPO][0][3]
        self.assertIs(False, post["maintainer_can_modify"])

    def test_a_refused_step_shows_only_its_number_and_the_steps_that_need_it_are_skipped(self):
        self.gh.fail_status = 422
        self.gh.fail.append("POST /repos/%s/pulls" % REPO)
        code, out, _ = self.run_tool()
        self.assertEqual(1, code)
        self.assertEqual(["F2 pass", "F3 pass", "F1 FAIL HTTP 422", "F5 skipped (it needs F1)"], out.strip().split("\n")[:4])
        self.assertEqual({}, self.gh.refs)                                                         # the branch is still deleted

    def test_a_branch_that_cannot_be_made_fails_f2_and_f3_and_the_cleanup_still_runs(self):
        self.gh.fail_status = 422
        self.gh.fail.append("POST /repos/%s/git/refs" % FORK)
        code, out, _ = self.run_tool()
        self.assertEqual(1, code)
        self.assertEqual(["F2 FAIL HTTP 422", "F3 FAIL HTTP 404"], out.strip().split("\n")[:2])
        self.assertIn("cleanup done", out)

    def test_an_approval_that_made_the_pull_request_mergeable_fails_f5_and_a_refused_one_passes(self):
        real = self.gh.handle

        def handle(method, path, query, body, auth):
            status, answer = real(method, path, query, body, auth)
            if method == "GET" and path.endswith("/pulls/1") and isinstance(answer, dict):
                answer = dict(answer, mergeable_state="clean")
            return status, answer
        self.gh.handle = handle
        code, out, _ = self.run_tool()
        self.assertEqual((1, "F5 FAIL HTTP 200"), (code, out.strip().split("\n")[3]))
        self.gh.handle = real
        self.gh.fail_status = 403
        self.gh.fail.append("POST /repos/%s/pulls/1/reviews" % REPO)
        self.gh.pulls.clear()
        self.gh.refs.clear()
        code, out, _ = self.run_tool()
        self.assertEqual((0, "F5 pass"), (code, out.strip().split("\n")[3]))

    def test_a_setup_that_fails_says_so_with_its_number_and_makes_nothing(self):
        code, out, _ = self.run_tool(**{"--app-id": "1"})                                          # the fake knows App 4242 only
        self.assertEqual((1, "setup FAIL HTTP 401\n"), (code, out))
        self.assertEqual(({}, {}), (self.gh.refs, self.gh.pulls))

    def test_nothing_secret_or_from_the_answers_is_ever_printed(self):
        self.gh.fail_status = 422
        self.gh.fail.append("POST /repos/%s/pulls" % REPO)
        for change in ({}, {"--app-id": "1"}, {"--key": os.path.join(self.tmp.name, "nope.pem")}):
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
