"""hub_service.site_approve: the owner sees what would be published, types the commit, and only that is recorded."""
import os
import subprocess
import unittest

from hub_service import site_approve, site_update
from tests.test_hub_site_update import ROOT, Case


class ApproveTest(Case):
    def run_it(self, typed):
        out = []

        def read(prompt):
            out.append(prompt)
            if typed is None:
                raise EOFError
            return typed

        code = site_approve.main(self.root, self.state, "demo/demo", self.record, self.github, read, out.append)
        return code, "\n".join(out)

    def recorded(self):
        return [a["sha"] for a in site_update.approvals(self.record)]

    def test_nothing_is_recorded_unless_the_commit_is_typed(self):
        sha = self.commit("one")
        for typed in ("", "y", sha[:7], "0" * 8, None):
            self.assertEqual(1, self.run_it(typed)[0], typed)
        self.assertEqual([], self.recorded())
        code, screen = self.run_it(sha[:8])
        self.assertEqual((0, [sha]), (code, self.recorded()), screen)
        self.assertIn(sha, screen)
        self.assertEqual(0o644, os.stat(self.record).st_mode & 0o777)
        self.assertEqual([], self.built())                                   # approving runs nothing of the commit

    def test_the_screen_shows_the_change_marks_what_can_change_the_checks_and_cleans_the_title(self):
        first = self.commit("one")
        self.approve(first)
        self.update()
        os.makedirs(os.path.join(self.source, ".github", "workflows"))
        open(os.path.join(self.source, ".github", "workflows", "hub.yml"), "w").close()
        self.commit("two \x1b[2Jfake‮ screen " + "x" * 200)
        screen = self.run_it(None)[1]
        self.assertNotIn("\x1b", screen)
        self.assertNotIn("‮", screen)
        self.assertNotIn("x" * 100, screen)
        self.assertIn(".github/", screen)
        self.assertIn(".github/workflows/hub.yml", screen)
        self.assertIn("https://github.com/demo/demo/compare/%s...%s" % (first, self.git("rev-parse", "main")), screen)

    def test_going_back_is_offered_and_called_going_back(self):
        first = self.commit("one")
        self.approve(first, "1")
        self.update()
        second = self.commit("two")
        self.approve(second, "2")
        self.update()
        code, screen = self.run_it(first[:8])
        self.assertEqual((0, first), (code, self.recorded()[-1]))
        self.assertIn("退回", screen)

    def test_a_commit_whose_ci_is_not_a_success_is_not_offered_and_the_check_runs_again_at_the_end(self):
        sha = self.commit("one")
        self.github.conclusion = "failure"
        self.assertNotIn(sha, self.run_it(sha[:8])[1])
        self.github.conclusion = "success"
        answers = []

        def read(prompt):
            self.github.conclusion = "failure"          # the run is redone while the screen stands open
            return sha[:8]

        code = site_approve.main(self.root, self.state, "demo/demo", self.record, self.github, read, answers.append)
        self.assertEqual((1, []), (code, self.recorded()))

    def test_the_ssh_user_can_run_this_and_nothing_else(self):
        with open(os.path.join(ROOT, "deploy", "hub", "00-hub.conf")) as f:
            sshd = f.read()
        block = sshd[sshd.index("Match User hub-approve"):]
        for line in ("ForceCommand /usr/local/bin/hub-approve", "DisableForwarding yes", "PermitUserRC no", "AllowTcpForwarding no"):
            self.assertIn(line, block)
        self.assertRegex(sshd, r"(?m)^AllowUsers .*hub-approve@")
        with open(os.path.join(ROOT, "deploy", "hub", "hub-approve")) as f:
            self.assertNotIn("$@", f.read())                                 # nothing the client sends reaches the program
        self.assertEqual(0, subprocess.run(["sh", "-n", os.path.join(ROOT, "deploy", "hub", "hub-approve")]).returncode)


if __name__ == "__main__":
    unittest.main()
