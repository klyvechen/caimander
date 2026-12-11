import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Built from pieces so this file does not trip the check it tests.
HOME_PATH = "/Us" + "ers/someone/x"
KEY = "gh" + "p_" + "a1B2" * 8
EMAIL = "1+example@users.noreply.github.com"


class PrecheckTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = os.path.join(tmp.name, "repo")
        words = os.path.join(tmp.name, ".config", "caimander", "private-words.txt")
        os.makedirs(os.path.dirname(words))
        with open(words, "w") as f:
            f.write("# comment\nHushword\n")
        self.env = {"PATH": os.environ["PATH"], "HOME": tmp.name, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "a", "GIT_COMMITTER_NAME": "a",
                    "GIT_AUTHOR_EMAIL": EMAIL, "GIT_COMMITTER_EMAIL": EMAIL}
        self.git("init", "-q", self.repo, cwd=tmp.name)

    def git(self, *args, cwd=None, **env):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, env=dict(self.env, **env),
                              check=True, stdout=subprocess.PIPE).stdout.decode().strip()

    def commit(self, text, **env):
        with open(os.path.join(self.repo, "f.txt"), "w") as f:
            f.write(text)
        self.git("add", "f.txt")
        self.git("commit", "-q", "-m", "m", **env)

    def precheck(self):
        head = self.git("rev-parse", "HEAD")
        return subprocess.run([os.path.join(ROOT, "scripts", "precheck.sh"), "origin", "url"],
                              cwd=self.repo, env=self.env, stderr=subprocess.PIPE,
                              input=("refs/heads/m %s refs/heads/m %s\n" % (head, "0" * 40)).encode())

    def test_clean(self):
        self.commit("hello task-list-of-things\n")
        result = self.precheck()
        self.assertEqual(0, result.returncode, result.stderr)

    def test_hits_name_file_and_line_only(self):
        for secret in (HOME_PATH, KEY, "a hushWORD b"):
            self.commit("ok\n" + secret + "\n")
            result = self.precheck()
            err = result.stderr.decode()
            self.assertEqual(1, result.returncode, secret)
            self.assertIn("f.txt:2", err)
            self.assertNotIn(secret, err)
            self.commit("removed\n")  # still caught: every commit is scanned
            self.assertEqual(1, self.precheck().returncode)

    def test_email(self):
        self.commit("hi\n", GIT_COMMITTER_EMAIL="person@example.com")
        result = self.precheck()
        self.assertEqual(1, result.returncode)
        self.assertNotIn(b"person@", result.stderr)
