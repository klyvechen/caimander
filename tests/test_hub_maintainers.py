"""MAINTAINERS.json (SPEC 15.8): who may approve, by numeric id; and CODEOWNERS, which keeps that file the owner's alone."""
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

from caimander import i18n
from caimander.hub import cli, maintainers

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", "-c", "commit.gpgsign=false"]


def good():
    return {"admins": [{"id": 1001, "login": "demo-owner"}], "maintainers": [{"id": 1002, "login": "reviewer-1"}, {"id": 1003}]}


class ValidateTest(unittest.TestCase):
    def test_a_good_file_and_the_empty_one_pass(self):
        self.assertEqual([], maintainers.validate(good()))
        self.assertEqual([], maintainers.validate({"admins": [], "maintainers": []}))
        self.assertEqual({1001: "admin", 1002: "maintainer", 1003: "maintainer"}, maintainers.ids(good()))

    def test_each_kind_of_mistake_is_refused_with_its_place_and_never_the_value(self):
        secret = "SECRET-VALUE"
        cases = {
            "hub.maint_keys": [[], "text", {"admins": []}, dict(good(), extra=[]), {"admins": [], "maintainers": [], "owner": 1}],
            "hub.maint_list": [{"admins": {}, "maintainers": []}, {"admins": [], "maintainers": "x"},
                               {"admins": [{"id": n} for n in range(1, 52)], "maintainers": []}],
            "hub.maint_entry": [{"admins": [5], "maintainers": []}, {"admins": [{}], "maintainers": []},
                                {"admins": [{"id": 1, "role": "x"}], "maintainers": []}, {"admins": [{"login": "a"}], "maintainers": []}],
            "hub.maint_id": [{"admins": [{"id": v}], "maintainers": []} for v in ("1002", True, 0, -4, 1.5, 10 ** 15, None, [1])],
            "hub.maint_dup": [{"admins": [{"id": 5}], "maintainers": [{"id": 5}]}, {"admins": [{"id": 5}, {"id": 5}], "maintainers": []}],
            "hub.maint_login": [{"admins": [{"id": 1, "login": v}], "maintainers": []}
                                for v in (5, "", "-a", "a-", "a" * 40, "a b", "a/b", "ａｂ", secret + "!", "ab\n")],
        }
        for key, values in cases.items():
            for value in values:
                found = maintainers.validate(value)
                self.assertIn(key, [k for _, k in found], (key, value))
                self.assertNotIn(secret, json.dumps(found))

    def test_a_login_is_a_label_only_and_the_numeric_id_alone_counts(self):
        a = {"admins": [{"id": 7, "login": "one"}], "maintainers": []}
        b = {"admins": [{"id": 7, "login": "two"}], "maintainers": []}
        self.assertEqual(maintainers.ids(a), maintainers.ids(b))


class LoadTest(unittest.TestCase):
    def test_a_missing_big_broken_or_deep_file_is_one_problem(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "MAINTAINERS.json")
            self.assertEqual((None, [(".", "hub.maint_missing")]), maintainers.load(path))
            for text in ("{", "\xff", "[" * 200000, " " * (maintainers.MAX_BYTES + 1), '{"admins": [], "admins": [], "maintainers": []}',
                         '{"admins": [{"id": 1, "id": 2}], "maintainers": []}', '{"admins": [{"id": 1, "login": "a", "login": "b"}], "maintainers": []}'):
                with open(path, "wb") as f:
                    f.write(text.encode("latin-1", "replace") if text == "\xff" else text.encode())
                self.assertEqual((None, [(".", "hub.maint_json")]), maintainers.load(path), text[:5])

    def test_the_repository_file_is_valid_and_blank_until_a_backend_exists(self):
        data, found = maintainers.load(os.path.join(HERE, "MAINTAINERS.json"))
        self.assertEqual([], found)
        self.assertEqual([], maintainers.validate(data))


class GitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.git("init", "-q")

    def git(self, *args):
        return subprocess.run(GIT + list(args), cwd=self.dir, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, text):
        with open(os.path.join(self.dir, "MAINTAINERS.json"), "w") as f:
            f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def test_the_file_as_stored_in_a_commit_is_read_as_data(self):
        here = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, here)
        head = self.commit(json.dumps(good()))
        self.assertEqual((good(), []), maintainers.load_from_git(head))
        bad = self.commit('{"admins": [{"id": "x"}], "maintainers": []}')
        data, found = maintainers.load_from_git(bad)
        self.assertEqual([("admins[0].id", "hub.maint_id")], maintainers.validate(data))
        self.assertEqual((None, [(".", "hub.maint_missing")]), maintainers.load_from_git("a" * 40))
        self.assertEqual((None, [(".", "hub.maint_missing")]), maintainers.load_from_git("HEAD"))     # only a full commit id
        big = self.commit(" " * (maintainers.MAX_BYTES + 1))
        self.assertEqual((None, [(".", "hub.maint_json")]), maintainers.load_from_git(big))

    def test_the_command_prints_places_only_and_sets_the_exit_code(self):
        i18n.set_lang("en")
        here = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, here)
        self.commit('{"admins": [{"id": 5, "login": "SECRET LOGIN"}], "maintainers": []}')
        err, out = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            self.assertEqual(1, cli.main(["check-maintainers"]))
        self.assertIn("admins[0].login", err.getvalue())
        self.assertNotIn("SECRET", err.getvalue())
        self.commit(json.dumps(good()))
        with open("CODEOWNERS", "w") as f:                     # somebody is trusted now, so the owner must be named
            f.write("/hub/app.json @demo-owner\n")
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(out):
            self.assertEqual(0, cli.main(["check-maintainers"]))
            self.assertEqual(0, cli.main(["check-maintainers", "--from-git", self.git("rev-parse", "HEAD")]))


class OwnerPlaceholderTest(unittest.TestCase):
    """Somebody is trusted (a maintainer, or a bot user) while CODEOWNERS still has the placeholder: the check fails."""

    def run_in(self, maintainers_data, codeowners, bot=None):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "hub"))
            with open(os.path.join(d, "MAINTAINERS.json"), "w") as f:
                json.dump(maintainers_data, f)
            with open(os.path.join(d, "hub", "app.json"), "w") as f:
                json.dump({"bot_user_id": bot}, f)
            if codeowners is not None:
                with open(os.path.join(d, "CODEOWNERS"), "w") as f:
                    f.write(codeowners)
            here = os.getcwd()
            os.chdir(d)
            try:
                with contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
                    return cli.main(["check-maintainers"]), err.getvalue()
            finally:
                os.chdir(here)

    def test_the_placeholder_or_no_file_fails_once_somebody_is_trusted(self):
        blank, one = {"admins": [], "maintainers": []}, good()
        self.assertEqual(0, self.run_in(blank, "/hub/app.json OWNER-LOGIN\n")[0])                 # nobody is trusted yet
        self.assertEqual(0, self.run_in(blank, None)[0])
        for codeowners in ("/hub/app.json OWNER-LOGIN\n", None):
            code, err = self.run_in(one, codeowners)
            self.assertEqual(1, code)
            self.assertIn("CODEOWNERS", err)
            self.assertEqual(1, self.run_in(blank, codeowners, bot=424242)[0])
        self.assertEqual(0, self.run_in(one, "/hub/app.json @demo-owner\n")[0])
        self.assertEqual(0, self.run_in(blank, "/hub/app.json @demo-owner\n", bot=424242)[0])

    def test_the_repository_itself_passes(self):
        here = os.getcwd()
        os.chdir(HERE)
        try:
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, cli.main(["check-maintainers"]))
        finally:
            os.chdir(here)


class CodeownersTest(unittest.TestCase):
    PATHS = ["/hub/app.json", "/MAINTAINERS.json", "/.github/", "/docs/hub-workflow.yml", "/CODEOWNERS"]

    def rules(self):
        with open(os.path.join(HERE, "CODEOWNERS"), encoding="utf-8") as f:
            return [line.split() for line in f.read().splitlines() if line.strip() and not line.startswith("#")]

    def test_exactly_the_five_paths_each_with_one_and_the_same_owner(self):
        rules = self.rules()
        self.assertEqual(self.PATHS, [r[0] for r in rules])
        owners = {tuple(r[1:]) for r in rules}
        self.assertEqual(1, len(owners))
        self.assertEqual(1, len(next(iter(owners))))
        self.assertTrue(next(iter(owners))[0].startswith("@"))

    def test_every_path_it_names_exists_in_the_repository(self):
        for path in self.PATHS:
            self.assertTrue(os.path.exists(os.path.join(HERE, path.lstrip("/"))), path)


class WorkflowStepsTest(unittest.TestCase):
    def test_ci_checks_the_maintainers_file_on_both_sides(self):
        with open(os.path.join(HERE, "docs", "hub-workflow.yml"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("python3 -m caimander hub check-maintainers\n", text)
        self.assertIn('python3 -m caimander hub check-maintainers --from-git "$PR_HEAD"', text)
