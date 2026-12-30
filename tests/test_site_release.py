"""scripts/site-release.py (the built site on the branch site-live), its _headers file, scripts/compare_site.py and the site's links into this
repository."""
import contextlib
import hashlib
import http.server
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINK = re.compile(r"github\.com/klyvechen/caimander/(?:blob|tree)/main/([^\"'<>)\s#?`]+)")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import compare_site  # noqa: E402
spec = importlib.util.spec_from_file_location("site_release", os.path.join(ROOT, "scripts", "site-release.py"))
site_release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site_release)


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def git(folder, *args):
    return subprocess.run(["git", "-C", folder, "-c", "user.name=demo-dev", "-c", "user.email=demo-dev@users.noreply.github.com",
                           *args], check=True, capture_output=True, text=True).stdout.strip()


class Release(unittest.TestCase):
    """A repository of its own holding this commit's files, with a bare one as its origin."""
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.repo, cls.origin = os.path.join(cls.work.name, "repo"), os.path.join(cls.work.name, "origin.git")
        tar = os.path.join(cls.work.name, "head.tar")
        os.mkdir(cls.repo)
        subprocess.run(["git", "-C", ROOT, "archive", "--format=tar", "-o", tar, "HEAD"], check=True)
        subprocess.run(["tar", "-xf", tar, "-C", cls.repo], check=True)
        subprocess.run(["git", "init", "-q", "--bare", cls.origin], check=True)
        git(cls.repo, "init", "-q")
        git(cls.repo, "config", "user.name", "demo-dev")
        git(cls.repo, "config", "user.email", "demo-dev@users.noreply.github.com")
        git(cls.repo, "remote", "add", "origin", cls.origin)
        cls.first = cls.main_commit("first")

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    @classmethod
    def main_commit(cls, message):
        git(cls.repo, "add", "-A")
        git(cls.repo, "commit", "-q", "-m", message)
        git(cls.repo, "push", "-q", "origin", "HEAD:refs/heads/main")
        return git(cls.repo, "rev-parse", "HEAD")

    def release(self, sha, push, rollback=False):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            return site_release.release(self.repo, sha, push, rollback=rollback), out.getvalue()

    def setUp(self):
        words = mock.patch.object(site_release.precheck, "load_words", return_value=["a-private-word-of-the-test"])
        words.start()
        self.addCleanup(words.stop)

    def test_no_push_without_the_list_of_private_words(self):
        with mock.patch.object(site_release.precheck, "load_words", return_value=[]):
            with self.assertRaisesRegex(SystemExit, "private words"):
                self.release(self.first, True)

    def live(self, *args):
        return git(self.origin, *args)

    def test_publishing_again_and_going_back(self):
        commit, out = self.release(self.first, False)
        self.assertIn("A\tindex.html", out)
        self.assertEqual("", self.live("for-each-ref", "refs/heads/site-live"))       # shown, not pushed
        commit, _ = self.release(self.first, True)
        self.assertEqual(commit, self.live("rev-parse", "site-live"))
        self.assertEqual(1, len(self.live("rev-list", "site-live").split()))          # a history of its own
        names = self.live("ls-tree", "-r", "--name-only", "site-live").split("\n")
        for name in ("index.html", "404.html", "_headers", "sitemap.xml", "zh/index.html"):
            self.assertIn(name, names)
        self.assertEqual([], [n for n in names if n.startswith(("templates/", "deploy/", "caimander/")) or n == ".nojekyll"])
        self.assertIn("Source: " + self.first, self.live("log", "-1", "--format=%B", "site-live"))
        self.assertIsNone(self.release(self.first, True)[0])                          # the same content: no commit
        with open(os.path.join(self.repo, "site", "favicon.svg"), "a") as f:
            f.write("<!-- changed -->\n")
        second = self.main_commit("second")
        newer, out = self.release(second, True)
        self.assertIn("M\tfavicon.svg", out)
        self.assertEqual(commit, self.live("rev-parse", "site-live^"))
        _, out = self.release(self.first, False)
        self.assertIn("GOING BACK", out)
        with self.assertRaises(SystemExit):
            self.release(self.first, True)
        self.assertEqual(newer, self.live("rev-parse", "site-live"))
        back, _ = self.release(self.first, True, rollback=True)                       # going back is a new commit on top
        self.assertEqual(newer, self.live("rev-parse", "site-live^"))
        self.assertEqual(self.live("rev-parse", commit + "^{tree}"), self.live("rev-parse", back + "^{tree}"))

    def test_it_stops_when_site_live_moved_while_building(self):
        real, other = site_release.build, git(self.repo, "commit-tree", "HEAD^{tree}", "-m", "someone else")

        def build_and_move(*args):
            site = real(*args)
            git(self.repo, "push", "-q", "-f", "origin", other + ":refs/heads/site-live")     # the made-up origin only
            return site

        git(self.repo, "push", "-q", "origin", ":refs/heads/site-live") if self.live("for-each-ref", "refs/heads/site-live") else None
        with mock.patch.object(site_release, "build", build_and_move), self.assertRaises(SystemExit) as stopped:
            self.release(self.first, True)
        self.assertIn("changed while this ran", str(stopped.exception))
        self.assertEqual(other, self.live("rev-parse", "site-live"))
        git(self.repo, "push", "-q", "origin", ":refs/heads/site-live")

    def test_only_a_full_sha_on_main(self):
        aside = git(self.repo, "commit-tree", "HEAD^{tree}", "-m", "not on main")
        for word in ("HEAD", "main", self.first[:12], aside, "0" * 40):
            with self.assertRaises(SystemExit, msg=word):
                self.release(word, False)


class Links(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as work:
            site = site_release.build(ROOT, git(ROOT, "rev-parse", "HEAD"), work)
            cls.files = {}
            for where, _, names in os.walk(site):
                for name in names:
                    with open(os.path.join(where, name), "rb") as f:
                        cls.files[os.path.relpath(os.path.join(where, name), site)] = f.read()

    def test_every_link_into_the_repository_names_a_tracked_file(self):
        listed = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8")
        tracked = set(listed.split("\0"))
        folders = {path.rsplit("/", i)[0] for path in tracked for i in range(1, path.count("/") + 1)}
        found = set()
        for data in self.files.values():
            found.update(LINK.findall(data.decode("utf-8", "replace")))
        self.assertIn("SPEC.md", found)
        missing = sorted(p for p in found if urllib.parse.unquote(p).rstrip("/") not in tracked | folders)
        self.assertEqual([], missing)


def site_with(folder, files):
    for name, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(folder, name)), exist_ok=True)
        with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
            f.write(text)
    return folder


class Refused(unittest.TestCase):
    def found(self, extra, drop=()):
        files = {"index.html": "a", "404.html": "b", **extra}
        with tempfile.TemporaryDirectory() as folder:
            return "\n".join(site_release.problems(site_with(folder, {n: t for n, t in files.items() if n not in drop})))

    def test_what_stops_the_packing(self):
        self.assertEqual("", self.found({}))
        self.assertIn("no 404.html", self.found({}, drop=("404.html",)))
        for name in ("templates/a.html", ".nojekyll", "zh/.nojekyll", ".github/w.yml", "README.md", "functions/a.js", "_worker.js", "_routes.json", "_redirects"):
            self.assertIn("must not be uploaded", self.found({name: "x"}), name)
        self.assertIn("1001 files", self.found({"f/%d" % i: "" for i in range(999)}))
        home = "/" + "Users/demo-user/notes"                     # in two pieces: this file is scanned too
        self.assertIn("a.txt line 1: ", self.found({"a.txt": home}))
        with mock.patch.object(site_release, "MAX_FILE", 3):
            self.assertIn("over 3 bytes", self.found({"big": "abcd"}))


def merged(address):
    """The headers the rules of _headers give an address, by Cloudflare's documented rules (not tried on Pages)."""
    rules = []
    for line in read("deploy", "static", "_headers").splitlines():
        if line.startswith(("/", "https://")):
            rules.append((line, []))
        elif line.strip() and not line.startswith("#"):
            rules[-1][1].append(line.strip())
    path = "/" + address.split("/", 3)[3]
    got = {}
    for pattern, lines in rules:
        assert pattern.count("*") <= 1
        regex = re.sub(r":[a-z]+", "[^./]+", re.escape(pattern).replace(r"\:", ":")).replace(r"\*", ".*")
        if not re.fullmatch(regex, address if pattern.startswith("https://") else path):
            continue
        for line in lines:
            if line.startswith("! "):
                got.pop(line[2:], None)
                continue
            name, value = line.split(": ", 1)
            got[name] = got[name] + ", " + value if name in got else value
    return got


class Headers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nginx = re.sub(r"(?m)(^|\s)#.*", "", read("deploy", "hub", "nginx-hub.conf"))
        static = [b for b in re.split(r"(?m)^server \{", nginx) if "server_name caimander.com;" in b][0]
        sent = re.findall(r'add_header (\S+) (?:"([^"]*)"|([^\s;]+))', static)   # a value with or without quotes
        assert static.count("add_header") == len(sent)
        cls.sent = {name: quoted or bare for name, quoted, bare in sent}
        kind = re.search(r"location ~ \\\.md\$ \{\s*default_type (\S+);", static).group(1)
        cls.markdown = "%s; charset=%s" % (kind, re.search(r"\bcharset (\S+);", static).group(1))

    def test_after_the_rules_are_merged_the_domain_has_what_nginx_sends(self):
        self.assertEqual(self.sent, merged("https://caimander.com/zh/install/"))
        self.assertEqual({**self.sent, "Content-Type": self.markdown}, merged("https://caimander.com/zh/llms.md"))

    def test_only_the_pages_dev_addresses_are_kept_out_of_search(self):
        for address in ("https://demo.pages.dev/", "https://abc123.demo.pages.dev/zh/a.md"):
            self.assertEqual("noindex", merged(address).get("X-Robots-Tag"), address)
        for address in ("https://caimander.com/", "https://www.caimander.com/a.md"):
            self.assertNotIn("X-Robots-Tag", merged(address), address)
        self.assertIn("! Access-Control-Allow-Origin", read("deploy", "static", "_headers"))


class Compare(unittest.TestCase):
    FILES = {"index.html": b"front", "zh/index.html": b"zh", "a.md": b"# a", "404.html": b"gone", "_headers": b"/*"}

    def run_against(self, served):
        methods = []

        class Fake(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                methods.append(self.command)
                body = served.get(self.path)
                self.send_response(404 if body is None else 200)
                self.end_headers()
                self.wfile.write(served["missing"] if body is None else body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.zip")
            with zipfile.ZipFile(path, "w") as z:
                for name, data in self.FILES.items():
                    z.writestr(name, data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = compare_site.main([path, "http://127.0.0.1:%d" % server.server_address[1]])
        return code, out.getvalue()

    def test_a_stylesheet_is_asked_for_as_the_pages_link_it(self):
        """The plain address may still hold an older copy in a cache; the pages do not ask for that one."""
        self.FILES = {"index.html": b"front", "404.html": b"gone", "assets/site.css": b"new"}
        stamped = "/assets/site.css?v=" + hashlib.sha256(b"new").hexdigest()[:10]
        code, out = self.run_against({"/": b"front", "/assets/site.css": b"old", stamped: b"new", "missing": b"gone"})
        self.assertEqual(0, code, out)

    def test_the_same_site_and_a_changed_one(self):
        good = {"/": b"front", "/zh/": b"zh", "/a.md": b"# a", "missing": b"gone"}
        code, out = self.run_against(good)
        self.assertEqual(0, code, out)
        self.assertIn("5 files, 0 differences", out)
        for title in ("front page", ".md file", "unknown address"):
            self.assertIn("== " + title, out)
        code, out = self.run_against({**good, "/zh/": b"other", "/_headers": b"/*", "missing": b"front"})
        self.assertEqual(1, code)
        for line in ("zh/index.html: the content differs", "404.html: the content differs", "_headers: status 200"):
            self.assertIn(line, out)


if __name__ == "__main__":
    unittest.main()
