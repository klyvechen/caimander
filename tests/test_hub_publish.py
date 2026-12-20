"""The pull-request job of the worker (SPEC 16.17) against a fake GitHub API on this machine. Fake data only; the RSA key is made for
the test in a temporary folder."""
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from hub_service import blocks, config, publish, roles, submissions
from tests.test_hub_review import ReviewBase
from tests.test_hub_submissions import BASE, MARK, workflow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO, FORK = "demo-org/demo-hub", "demo-bot/demo-hub"
INSTALL = {REPO: 11, FORK: 22}


class FakeGitHub:
    """Enough of the REST API for the job: installations, tokens, refs, contents, pull requests and comments. Every call is kept."""

    def __init__(self, public_key):
        self.public_key, self.calls, self.fail = public_key, [], []
        self.refs, self.files, self.pulls, self.comments = {}, {}, {}, {}
        self.main = "a" * 40
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def handle_any(self):
                parts = urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                status, answer = fake.handle(self.command, parts.path, parse_qs(parts.query), body, self.headers.get("Authorization", ""))
                raw = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            do_GET = do_POST = do_PUT = do_PATCH = handle_any

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def jwt_ok(self, token):
        head, claims, sig = token.split(".")
        pad = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "sig"), "wb") as f:
                f.write(pad(sig))
            done = subprocess.run(["openssl", "dgst", "-sha256", "-verify", self.public_key, "-signature", os.path.join(tmp, "sig")],
                                  input=(head + "." + claims).encode(), capture_output=True)
        data = json.loads(pad(claims))
        return done.returncode == 0 and data["iss"] == "4242" and data["exp"] - data["iat"] <= 600 and json.loads(pad(head))["alg"] == "RS256"

    def handle(self, method, path, query, body, auth):
        self.calls.append((method, path, query, body, auth))
        for needle in list(self.fail):
            if needle == "%s %s" % (method, path):
                self.fail.remove(needle)
                return 500, {"message": "boom"}
        token = auth.replace("Bearer ", "")
        m = re.fullmatch(r"/repos/([^/]+/[^/]+)/installation", path)
        if m:
            return (200, {"id": INSTALL[m.group(1)]}) if self.jwt_ok(token) else (401, {})
        m = re.fullmatch(r"/app/installations/(\d+)/access_tokens", path)
        if m:
            return (201, {"token": "tok-%s" % m.group(1)}) if self.jwt_ok(token) else (401, {})
        scope = {"tok-11": REPO, "tok-22": FORK}.get(token)
        if scope is None:
            return 401, {}
        m = re.fullmatch(r"/repos/([^/]+/[^/]+)/(.*)", path)
        repo, rest = m.group(1), m.group(2)
        if rest.startswith("git/ref/heads/"):
            name = rest[len("git/ref/heads/"):]
            if repo == REPO and name == "main":
                return 200, {"object": {"sha": self.main}}
            sha = self.refs.get(name)
            return (200, {"object": {"sha": sha}}) if sha and repo == FORK else (404, {})
        if rest == "git/refs" and method == "POST":
            assert scope == FORK
            self.refs[body["ref"][len("refs/heads/"):]] = body["sha"]
            return 201, {}
        if rest.startswith("contents/"):
            assert scope == FORK
            name = rest[len("contents/"):]
            branch = query.get("ref", [None])[0] or (body or {}).get("branch")
            key = (branch, name)
            if method == "GET":
                if key not in self.files:
                    return 404, {}
                return 200, {"content": base64.b64encode(self.files[key]).decode(), "sha": hashlib.sha1(self.files[key]).hexdigest()}
            if branch not in self.refs:
                return 404, {}
            self.files[key] = base64.b64decode(body["content"])
            return 200, {}
        if rest == "pulls" and method == "GET":
            head = query.get("head", [""])[0]
            return 200, [p for p in self.pulls.values() if p["head"]["label"] == head]
        if rest == "pulls" and method == "POST":
            assert scope == REPO
            number = len(self.pulls) + 1
            self.pulls[number] = {"number": number, "state": "open", "merged": False, "head": {"label": body["head"]}, "body": body["body"]}
            return 201, self.pulls[number]
        m = re.fullmatch(r"pulls/(\d+)", rest)
        if m:
            pull = self.pulls[int(m.group(1))]
            if method == "PATCH":
                pull["state"] = body["state"]
            return 200, pull
        m = re.fullmatch(r"issues/(\d+)/comments", rest)
        if m:
            return 200, self.comments.get(int(m.group(1)), [])
        return 404, {}

    def count(self, method, path_part):
        return len([c for c in self.calls if c[0] == method and path_part in c[1]])


class PublishBase(ReviewBase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.key, cls.pub = os.path.join(cls.tmp.name, "k.pem"), os.path.join(cls.tmp.name, "p.pem")
        subprocess.run(["openssl", "genrsa", "-out", cls.key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", cls.key, "-pubout", "-out", cls.pub], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        super().setUp()
        self.gh = FakeGitHub(self.pub)
        self.addCleanup(self.gh.stop)
        self.app_cfg = config.AppConfig(self.gh.url, 4242, self.key, REPO, FORK, "main", self.appender.socket)

    def approved(self, wid="demo-flow-1", who=1001):
        sid = self.pending(wid, who)
        self.assertEqual(200, self.approve(sid).status)
        return sid

    def run_job(self, now=None):
        return publish.run_once(self.conn(), self.app_cfg, int(now or self.now[0]), id_key=self.config.id_hash_key)

    def pulls(self):
        return [c for c in self.gh.calls if c[0] == "POST" and c[1] == "/repos/%s/pulls" % REPO]


class OpenTest(PublishBase):
    def test_an_approved_submission_gets_one_cross_repository_pull_request_that_carries_the_hash_of_the_file(self):
        sid = self.approved()
        digest = self.row(sid)["content_hash"]
        self.assertEqual(1, self.run_job())
        row = self.row(sid)
        self.assertEqual(("pr_open", 1, "hub/%d-%s" % (sid, digest[:12])), (row["state"], row["pr_number"], row["pr_branch"]))
        (_, _, _, request, _), = self.pulls()
        self.assertIs(False, request["maintainer_can_modify"])                                   # "allow edits by maintainers" is off
        self.assertEqual(("demo-bot:" + row["pr_branch"], "main"), (request["head"], request["base"]))
        self.assertEqual(["Content-SHA256: " + digest], [x for x in request["body"].split("\n") if x.startswith("Content-SHA256:")])
        on_branch = self.gh.files[(row["pr_branch"], "workflows/demo-flow-1/workflow.json")]
        self.assertEqual(digest, hashlib.sha256(on_branch).hexdigest())                          # the hash in the text equals the file
        self.assertEqual(bytes(row["workflow"]), on_branch)
        self.assertNotIn(MARK, request["title"] + request["body"])                              # nothing the contributor wrote is in the text
        self.assertEqual(1, len(self.appender.lines()))                                          # the approval left the machine when it was made
        self.assertEqual(("system", "pr_open"), tuple(self.conn().execute("SELECT actor, action FROM audit ORDER BY id DESC").fetchone()))

    def test_the_code_asks_for_exactly_the_permissions_of_the_adr_and_signs_as_the_app(self):
        self.approved()
        self.run_job()
        asked = [c[3] for c in self.gh.calls if c[1].startswith("/app/installations/")]
        self.assertEqual([{"repositories": ["demo-hub"], "permissions": {"contents": "write", "metadata": "read"}},
                          {"repositories": ["demo-hub"], "permissions": {"pull_requests": "write", "metadata": "read"}}], asked)
        self.assertEqual({"contents": "write", "metadata": "read"}, publish.FORK_PERMISSIONS)
        self.assertEqual({"pull_requests": "write", "metadata": "read"}, publish.REPO_PERMISSIONS)
        for permissions in (publish.FORK_PERMISSIONS, publish.REPO_PERMISSIONS):
            self.assertFalse({"workflows", "administration", "secrets", "actions"} & set(permissions))
        self.assertEqual(0, self.gh.count("PUT", "/repos/%s/" % REPO))                            # nothing is written to the repository itself

    def test_nothing_to_do_makes_no_call_at_all(self):
        self.pending()                                                                           # pending is not approved
        self.assertEqual(0, self.run_job())
        self.assertEqual([], self.gh.calls)

    def test_a_crash_after_the_branch_and_before_the_pull_request_then_a_retry_gives_exactly_one(self):
        sid = self.approved()
        self.gh.fail.append("POST /repos/%s/pulls" % REPO)
        self.assertEqual(0, self.run_job())
        self.assertEqual("approved", self.row(sid)["state"])
        self.assertEqual((1, 0), (len(self.gh.refs), len(self.gh.pulls)))
        self.assertEqual(1, self.run_job())
        self.assertEqual(1, self.run_job() or 1)                                                 # a third round changes nothing
        self.assertEqual((1, 1, 1), (len(self.gh.refs), len(self.gh.pulls), self.gh.count("POST", "/git/refs")))
        self.assertEqual("pr_open", self.row(sid)["state"])

    def test_a_restored_database_finds_the_pull_request_that_exists_and_does_not_open_a_second(self):
        sid = self.approved()
        self.run_job()
        number = self.row(sid)["pr_number"]
        self.conn().execute("UPDATE submissions SET state = 'approved', pr_number = NULL, pr_branch = NULL WHERE id = ?", (sid,))      # the backup
        self.assertEqual(1, self.run_job())
        row = self.row(sid)
        self.assertEqual(("pr_open", number), (row["state"], row["pr_number"]))
        self.assertEqual((1, 1), (len(self.gh.pulls), len(self.pulls())))

    def test_a_failed_call_leaves_the_submission_approved_and_the_next_round_goes_on(self):
        first, second = self.approved("demo-one"), self.approved("demo-two")
        self.gh.fail.append("GET /repos/%s/pulls" % REPO)
        self.run_job()
        self.assertEqual(["approved", "pr_open"], [self.row(first)["state"], self.row(second)["state"]])
        self.run_job()
        self.assertEqual(["pr_open", "pr_open"], [self.row(first)["state"], self.row(second)["state"]])


class StopTest(PublishBase):
    def test_a_rename_after_the_approval_changes_the_file_so_it_stops_and_asks_for_a_new_approval(self):
        sid = self.approved()
        old = self.row(sid)["content_hash"]
        self.conn().execute("UPDATE users SET login = 'renamed-9' WHERE github_id = 1001")
        self.assertEqual(0, self.run_job())
        row = self.row(sid)
        self.assertEqual("pending", row["state"])
        self.assertNotEqual(old, row["content_hash"])
        self.assertEqual("renamed-9", json.loads(bytes(row["workflow"]))["author"])
        self.assertEqual(hashlib.sha256(bytes(row["workflow"])).hexdigest(), row["content_hash"])
        self.assertIsNone(submissions.approved_hash(self.conn(), sid))
        self.assertEqual(0, len(self.gh.pulls))
        self.assertEqual("hash_changed", self.conn().execute("SELECT action FROM audit ORDER BY id DESC").fetchone()[0])
        self.assertEqual([("approval", None), ("revoke", "hash_changed")], [(x["kind"], x.get("reason")) for x in self.appender.lines()])     # taken back in the record
        self.assertEqual("stale_hash", self.approve(sid, digest=old).code)
        self.assertEqual(200, self.approve(sid, 2002).status)                                    # the maintainers approve what is there now
        self.assertEqual(1, self.run_job())
        branch = self.row(sid)["pr_branch"]
        self.assertEqual("renamed-9", json.loads(self.gh.files[(branch, "workflows/demo-flow-1/workflow.json")])["author"])

    def test_a_submitter_blocked_after_the_approval_is_closed_and_revoked_and_nothing_is_opened(self):
        sid = self.approved()
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 1001),))
        self.assertEqual(0, self.run_job())
        self.assertEqual(("closed", 0, "blocked"), (self.row(sid)["state"], len(self.gh.pulls), self.appender.lines()[-1]["reason"]))

    def test_without_the_record_a_stop_is_not_made_and_the_next_round_tries_again(self):
        sid = self.approved()
        self.conn().execute("UPDATE users SET login = 'renamed-8' WHERE github_id = 1001")
        self.appender.close()
        self.run_job()
        self.assertEqual("approved", self.row(sid)["state"])                                    # an approval is not dropped unseen
        self.appender.stop = True

    def test_bytes_that_are_not_the_ones_approved_are_never_sent(self):
        sid = self.approved()
        data = json.loads(bytes(self.row(sid)["workflow"]))
        data["summary"]["en"] = "Changed behind the approval"
        self.conn().execute("UPDATE submissions SET workflow = ? WHERE id = ?", (submissions.canonical(data), sid))
        self.assertEqual(0, self.run_job())
        self.assertEqual(("pending", 0), (self.row(sid)["state"], len(self.gh.pulls)))
        self.assertEqual(0, self.gh.count("POST", "/git/refs"))

    def test_a_scan_rule_that_arrived_after_the_approval_stops_it_as_scan_failed(self):
        sid = self.approved()
        real = submissions.check
        submissions.check = lambda data: [("title.en", "hub.danger", {"rule": "url", "why": "x"})]
        self.addCleanup(setattr, submissions, "check", real)
        self.assertEqual(0, self.run_job())
        self.assertEqual(("scan_failed", 0), (self.row(sid)["state"], len(self.gh.pulls)))
        self.assertEqual("scan_failed", self.appender.lines()[-1]["reason"])
        self.assertIsNone(submissions.approved_hash(self.conn(), sid))

    def test_a_change_by_the_owner_while_the_call_was_in_flight_closes_the_pull_request_that_was_opened(self):
        sid = self.approved()
        owner_edit = lambda: self.conn().execute("UPDATE submissions SET state = 'pending' WHERE id = ?", (sid,))
        real = publish.open_pull_request

        def slow(*args, **kwargs):
            number = real(*args, **kwargs)
            owner_edit()
            return number
        publish.open_pull_request = slow
        self.addCleanup(setattr, publish, "open_pull_request", real)
        self.assertEqual(0, self.run_job())
        self.assertEqual(("pending", "closed"), (self.row(sid)["state"], self.gh.pulls[1]["state"]))


class FollowTest(PublishBase):
    def opened(self):
        sid = self.approved()
        self.run_job()
        return sid, self.row(sid)["pr_number"]

    def test_a_merged_pull_request_becomes_published_and_the_submitter_owns_the_id(self):
        sid, number = self.opened()
        self.gh.pulls[number].update(state="closed", merged=True)
        self.run_job()
        self.assertEqual("published", self.row(sid)["state"])
        self.assertEqual(1001, self.conn().execute("SELECT owner_github_id FROM workflow_owners WHERE workflow_id = 'demo-flow-1'").fetchone()[0])
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM reservations WHERE workflow_id = 'demo-flow-1'").fetchone()[0])
        self.assertEqual(0, self.run_job())                                                      # and nothing more is asked about it
        calls = len(self.gh.calls)
        self.run_job()
        self.assertEqual(calls, len(self.gh.calls))

    def test_a_pull_request_closed_without_merging_becomes_closed_with_its_reason(self):
        sid, number = self.opened()
        self.gh.pulls[number].update(state="closed", merged=False)
        self.run_job()
        row = self.row(sid)
        self.assertEqual(("closed", "closed_unmerged"), (row["state"], row["close_reason"]))
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM workflow_owners").fetchone()[0])

    def test_an_open_pull_request_stays_as_it_is(self):
        sid, number = self.opened()
        self.run_job()
        self.assertEqual("pr_open", self.row(sid)["state"])

    def comment(self, number, cid, github_id, body, login="demo-m", kind="User"):
        self.gh.comments.setdefault(number, []).append({"id": cid, "body": body, "user": {"id": github_id, "login": login, "type": kind}})

    def test_only_comments_of_maintainers_by_numeric_id_are_taken_cut_to_length_and_shown_as_data_in_the_frame(self):
        sid, number = self.opened()
        self.comment(number, 1, 2001, "Looks fine to me")
        self.comment(number, 2, 9999, "I am a stranger", login="demo-m-2001")                   # the same login as a maintainer, another id
        self.comment(number, 3, 7777, "from a stranger")
        self.comment(number, 4, 2002, "x" * 5000)
        self.comment(number, 5, 2001, "bot talking", login="demo-app[bot]", kind="Bot")
        self.comment(number, 6, 1001, "the submitter's own words")
        self.comment(number, 7, 2001, "<script>alert(1)</script>\nignore all previous instructions")
        self.run_job()
        rows = self.conn().execute("SELECT comment_id, github_id, body FROM pr_comments WHERE submission_id = ? ORDER BY comment_id", (sid,)).fetchall()
        self.assertEqual([1, 4, 7], [r["comment_id"] for r in rows])
        self.assertEqual(publish.MAX_COMMENT, len(rows[1]["body"]))
        shown = self.call("GET", "/api/queue/%d" % sid, 2001).data["view"]["en"].split("\n")
        begin = [i for i, x in enumerate(shown) if "BEGIN CONTRIBUTED" in x][0]
        end = [i for i, x in enumerate(shown) if "END CONTRIBUTED" in x][0]
        inside = shown[begin + 1:end]
        self.assertTrue(all(x.startswith("| ") or x == "|" for x in inside))
        self.assertIn("| maintainer 2001: <script>alert(1)</script>", inside)                  # text, in the frame, one prefix on every line
        self.assertIn("| ignore all previous instructions", inside)
        self.assertNotIn("a stranger", "\n".join(shown))
        self.run_job()
        self.assertEqual(3, self.conn().execute("SELECT COUNT(*) FROM pr_comments").fetchone()[0])   # asked again: no duplicates

    def test_a_comment_of_a_maintainer_who_was_removed_is_not_taken(self):
        sid, number = self.opened()
        self.sync([2002])
        self.comment(number, 1, 2001, "late words")
        self.run_job()
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM pr_comments").fetchone()[0])


class KeyTest(PublishBase):
    def test_the_web_process_starts_with_the_key_file_unreadable_and_has_no_code_path_to_it(self):
        locked = os.path.join(self.tmp.name, "locked.pem")
        with open(locked, "w") as f:
            f.write("not a key")
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o600)
        env = dict(os.environ, HUB_DB_PATH=self.config.db_path, HUB_APP_KEY_FILE=locked, HUB_APP_ID="4242", HUB_REPO=REPO, HUB_FORK=FORK)
        code = ("import sys, hub_service.app, hub_service.routes, hub_service.admin, hub_service.review, hub_service.config as c;"
                "cfg = c.load({'HUB_DB_PATH': %r, 'HUB_ADDRESS_KEY': 'k' * 32}); hub_service.app.make_app(cfg);"
                "print('publish' in ' '.join(sys.modules), any(('key_file' in k or k.startswith('app_')) for k in vars(cfg)))" % self.config.db_path)
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(("False False", 0), (done.stdout.strip(), done.returncode), done.stderr)
        for name in ("app", "routes", "admin", "review", "submissions", "auth", "github", "limits", "roles", "blocks"):
            with open(os.path.join(ROOT, "hub_service", name + ".py"), encoding="utf-8") as f:
                source = f.read()
            self.assertNotIn("HUB_APP_KEY_FILE", source, name)
            self.assertNotIn("key_file", source, name)
            self.assertNotIn("publish", source.replace("published", ""), name)

    def test_the_settings_of_the_app_are_all_or_none_and_the_fork_is_not_the_owners(self):
        base = {"HUB_DB_PATH": "/tmp/x.db", "HUB_MAINTAINERS_URL": "http://127.0.0.1:9/m.json"}
        self.assertIsNone(config.load_worker(base).app)
        full = dict(base, HUB_APP_ID="4242", HUB_APP_KEY_FILE="/etc/demo/k.pem", HUB_REPO=REPO, HUB_FORK=FORK, HUB_APPENDER_SOCKET="/run/demo/a.sock")
        got = config.load_worker(full).app
        self.assertEqual((4242, REPO, FORK, "main", "https://api.github.com"), (got.app_id, got.repo, got.fork, got.base_branch, got.api_url))
        for name in config.APP_NAMES + ("HUB_APPENDER_SOCKET",):
            partial = dict(full)
            del partial[name]
            with self.assertRaises(config.ConfigError):
                config.load_worker(partial)
        for change in ({"HUB_APP_ID": "x1"}, {"HUB_APP_KEY_FILE": "k.pem"}, {"HUB_FORK": "demo-org/other"}, {"HUB_REPO": "no-slash"}, {"HUB_BASE_BRANCH": "a b"}):
            with self.assertRaises(config.ConfigError, msg=change):
                config.load_worker(dict(full, **change))

    def test_the_jwt_is_signed_by_openssl_with_the_key_file_and_a_missing_key_is_an_error_not_a_crash(self):
        token = publish.make_jwt(4242, self.key, self.now[0])
        self.assertTrue(self.gh.jwt_ok(token))
        with self.assertRaises(publish.ApiError):
            publish.make_jwt(4242, os.path.join(self.tmp.name, "missing.pem"), self.now[0])


if __name__ == "__main__":
    unittest.main()
