"""hub_service.site_approve: the owner sees what would be published, types the commit, and only that is recorded."""
import os
import re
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

    def publish(self, text, at):
        sha = self.commit(text)
        self.approve(sha, at)
        self.assertEqual("updated", self.update())
        return sha

    def add(self, *names):
        for name in names:
            path = os.path.join(self.source, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            open(path, "w").close()

    def test_the_first_publication_says_so_and_links_the_commit(self):
        sha = self.commit("one")
        screen = self.run_it(None)[1]
        self.assertIn("第一次發佈", screen)
        self.assertIn("https://github.com/demo/demo/commit/%s" % sha, screen)

    def test_everything_that_is_not_plain_content_is_warned_about(self):
        for name in ("site/index.html", "site/zh/faq/index.html", "site/assets/site.css", "articles/x/article.json",
                     "workflows/x/workflow.json", "docs/a.md", "README.md", "design/faq.json"):
            self.assertTrue(site_approve.plain(name), name)
        for name in ("string.py", "sitecustomize.py", "pyproject.toml", "site/copy.js", "site/a.svg", "site/templates/en/flow.html",
                     ".github/workflows/hub.yml", "docs/hub-workflow.yml", "scripts/a.py", "tests/a.py", "hub/app.json",
                     "caimander/x.py", "CODEOWNERS", ".gitattributes", "articles/x/run.py", "site/A.HTML"):
            self.assertFalse(site_approve.plain(name), name)

    def test_the_screen_shows_the_change_warns_and_cleans_what_the_committer_wrote(self):
        first = self.publish("one", "1")
        self.add("string.py", "site/copy.js")
        self.commit("two \x1b[2Jfake\u202e screen " + "x" * 200)
        screen = self.run_it(None)[1]
        self.assertNotIn("\x1b", screen)
        self.assertNotIn("\u202e", screen)
        self.assertNotIn("x" * 100, screen)
        self.assertIn("!!", screen)
        for name in ("string.py", "site/copy.js"):
            self.assertIn(name, screen)
        self.assertIn("https://github.com/demo/demo/compare/%s...%s" % (first, self.git("rev-parse", "main")), screen)
        self.assertEqual("\\u05d0.py", site_approve.shown("\u05d0.py"))
        self.assertTrue(site_approve.shown("a" * 300 + ".py").endswith(".py"))

    def test_a_cut_or_missing_list_of_files_is_warned_about(self):
        first = self.publish("one", "1")
        self.add(*["docs/%03d.md" % n for n in range(300)])
        second = self.commit("many")
        self.assertIn("清單不完整", self.run_it(None)[1])
        real = self.github

        def no_compare(url):
            if "/compare/%s...%s" % (first, second) in url:
                raise OSError("no")
            return real(url)

        self.github = no_compare
        self.assertIn("清單不完整", self.run_it(None)[1])

    def test_going_back_lists_what_it_takes_away_and_warns(self):
        first = self.publish("one", "1")
        self.add("hub_service/new.py")
        second = self.publish("two", "2")
        screen = self.run_it(None)[1]
        back = screen[screen.index("放行過、可以退回" if "放行過、可以退回" in screen else first):]
        self.assertIn("退回會拿掉這些改動", back)
        self.assertIn("hub_service/new.py", back)
        self.assertIn("!!", back)
        self.assertIn("compare/%s...%s" % (first, second), back)

    def test_commits_that_went_apart_are_listed_both_ways(self):
        self.commit("one")
        self.git("checkout", "--quiet", "-b", "other")
        self.add("scripts/gone.py")
        side = self.commit("side")
        self.git("checkout", "--quiet", "main")
        self.add("articles/a/b.md")
        tip = self.commit("forward")
        lines = "\n".join(site_approve.describe("demo/demo", [side], tip, self.github))
        self.assertIn("articles/a/b.md", lines)
        self.assertIn("scripts/gone.py", lines)
        self.assertIn("compare/%s...%s" % (tip, side), lines)
        self.assertIn("!!", lines)

    def test_a_published_build_that_moved_the_link_can_still_be_left(self):
        first = self.publish("one", "1")
        self.add("site/copy.js")
        second = self.publish("two", "2")
        third = self.commit("three")
        # what a process left by the second build does: point the link at the first release and fill it with its own pages
        os.remove(os.path.join(self.root, "current"))
        os.symlink(os.path.join("releases", first), os.path.join(self.root, "current"))
        screen = self.run_it(None)[1]
        self.assertIn("對不上", screen)
        self.assertIn("compare/%s...%s" % (second, third), screen)
        self.assertIn("compare/%s...%s" % (first, third), screen)
        self.assertIn("site/copy.js", screen)                                 # the warning covers the longer range
        code, screen = self.run_it(first[:8])
        self.assertEqual((0, first), (code, self.recorded()[-1]))
        self.assertIn("重新建置", screen)
        self.assertEqual("updated", self.update())
        self.assertEqual("one", self.page())

    def test_three_earlier_commits_are_offered_going_back_is_called_that_and_the_unprocessed_is_said(self):
        shas = [self.publish(str(n), str(n)) for n in range(5)]
        screen = self.run_it(None)[1]
        for sha in shas[-3:]:
            self.assertIn(sha, screen)
        self.assertNotIn(shas[1], screen.replace("compare/%s" % shas[1], ""))
        self.assertIn("退回", screen)
        self.approve(shas[3], "9")
        self.assertIn("尚未處理", self.run_it(None)[1])

    def test_a_newer_commit_without_a_passed_run_and_a_limited_github_are_said(self):
        self.publish("one", "1")
        self.commit("two")
        self.github.status = "in_progress"
        self.assertIn("CI 還沒通過", self.run_it(None)[1])

        def limited(url):
            raise site_update.RateLimited(7)

        self.github = limited
        code, screen = self.run_it("x")
        self.assertEqual(1, code)
        self.assertIn("約 7 分鐘後", screen)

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

    def requests_of_a_worst_case_screen(self):
        """Four approvals on branches that went apart (every comparison is asked both ways), a newer commit, and a report that
        does not fit; then one is approved. Returns how often GitHub was asked."""
        shas = [self.publish("base", "1")]
        for n in (2, 3, 4):
            self.git("checkout", "--quiet", "-b", "side%d" % n, shas[0])
            sha = self.commit("side%d" % n)
            self.git("checkout", "--quiet", "main")
            self.git("merge", "--quiet", "--no-ff", "-X", "theirs", "-m", "take side%d" % n, "side%d" % n)
            self.approve(sha, str(n))
            shas.append(sha)
        self.commit("newest")
        link = os.path.join(self.root, "current")                  # the report fits no approval: two bases
        os.remove(link)
        os.symlink("releases/" + "a" * 40, link)
        asked, real, typed = [], self.github, []

        def counted(url):
            asked.append(url)
            if "/compare/" in url and not typed:                 # the worst answer for the screen: every pair went apart
                return {"status": "diverged", "files": []}
            return real(url)

        def read(prompt):
            typed.append(prompt)
            return shas[1][:8]

        self.assertEqual(0, site_approve.main(self.root, self.state, "demo/demo", self.record, counted, read, lambda line: None))
        dealt = len(asked)
        self.github = counted
        del asked[:]
        self.update()                                            # the run that deals with that approval
        return dealt, len(asked)

    def test_the_plan_states_the_number_of_requests_a_screen_can_take(self):
        screen, run = self.requests_of_a_worst_case_screen()
        for name, words in (("hub-vm-tunnel.md", "at most %d requests"), ("hub-vm-tunnel.zh-TW.md", "最多 %d 次")):
            with open(os.path.join(ROOT, "docs", "plans", name), encoding="utf-8") as f:
                text = f.read()
            for number in (screen, run):
                self.assertIn(words % number, text, (name, screen, run))

    def test_the_ssh_user_can_run_this_and_nothing_else(self):
        with open(os.path.join(ROOT, "deploy", "hub", "00-hub.conf")) as f:
            sshd = f.read()
        block = sshd[sshd.index("Match User hub-approve"):]
        for line in ("ForceCommand /usr/local/bin/hub-approve", "DisableForwarding yes", "PermitUserRC no", "AllowTcpForwarding no"):
            self.assertIn(line, block)
        self.assertRegex(sshd, r"(?m)^AllowUsers .*hub-approve@")
        with open(os.path.join(ROOT, "deploy", "hub", "hub-approve")) as f:
            script = f.read()
        self.assertNotIn("$", script)                                        # nothing the client sends, or sets, reaches the program
        self.assertIn("cd /opt/hub && exec /usr/bin/python3 -E -s -m hub_service.site_approve", script)
        with open(os.path.join(ROOT, "hub_service", "site_approve.py")) as f:
            self.assertEqual(["CAIMANDER_LANG"], re.findall(r"environ(?:\.get\(|\[)\"(\w+)", f.read()))
        self.assertEqual(0, subprocess.run(["sh", "-n", os.path.join(ROOT, "deploy", "hub", "hub-approve")]).returncode)


if __name__ == "__main__":
    unittest.main()
