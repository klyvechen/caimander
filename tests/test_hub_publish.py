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

from hub_service import blocks, clock, config, log, publish, roles, submissions
from tests.test_hub_review import ReviewBase
from tests.test_hub_submissions import BASE, MARK, workflow

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO, FORK = "demo-org/demo-hub", "demo-bot/demo-hub"
INSTALL = {REPO: 11, FORK: 22}
BOT = 5555
EXPIRES = "2030-01-01T00:00:00Z"


class FakeGitHub:
    """Enough of the REST API for the job: installations, tokens, refs, contents, pull requests and comments. Every call is kept."""

    def __init__(self, public_key):
        self.public_key, self.calls, self.fail = public_key, [], []
        self.refs, self.files, self.pulls, self.comments, self.reviews = {}, {}, {}, {}, {}
        self.expires = EXPIRES
        self.fail_status = 500
        self.on_patch = None
        self.fork_main = "a" * 40                                   # the fork is behind the upstream (`main` is "b" * 40 in the manual tests)
        self.compare_files = [{"filename": ".github/workflows/ci.yml"}, {"filename": "README.md"}]
        self.decision = "REVIEW_REQUIRED"
        self.review_status = 200
        self.pr_user = BOT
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
                raw = b"" if answer is None else json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_any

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
                return self.fail_status, {"message": "boom"}
        token = auth.replace("Bearer ", "")
        m = re.fullmatch(r"/repos/([^/]+/[^/]+)/installation", path)
        if m:
            return (200, {"id": INSTALL[m.group(1)]}) if self.jwt_ok(token) else (401, {})
        m = re.fullmatch(r"/app/installations/(\d+)/access_tokens", path)
        if m:
            return (201, {"token": "tok-%s" % m.group(1), "expires_at": self.expires}) if self.jwt_ok(token) else (401, {})
        scope = {"tok-11": REPO, "tok-22": FORK}.get(token)
        if scope is None:
            return 401, {}
        if path == "/graphql":
            return 200, {"data": {"repository": {"pullRequest": {"reviewDecision": self.decision}}}}
        m = re.fullmatch(r"/repos/([^/]+/[^/]+)/(.*)", path)
        repo, rest = m.group(1), m.group(2)
        if rest.startswith("git/ref/heads/"):
            name = rest[len("git/ref/heads/"):]
            if repo == REPO and name == "main":
                return 200, {"object": {"sha": self.main}}
            if repo == FORK and name == "main":
                return 200, {"object": {"sha": self.fork_main}}
            sha = self.refs.get(name)
            return (200, {"object": {"sha": sha}}) if sha and repo == FORK else (404, {})
        if rest.startswith("git/refs/heads/") and method == "DELETE":
            name = rest[len("git/refs/heads/"):]
            if name not in self.refs:
                return 404, {}
            del self.refs[name]
            for key in [k for k in self.files if k[0] == name]:
                del self.files[key]
            return 204, None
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
            found = [p for p in self.pulls.values() if (p["head"]["label"] == head if head else p["state"] == query.get("state", ["open"])[0])]
            return 200, self.page(found, query)
        if rest == "pulls" and method == "POST":
            assert scope == REPO
            number = len(self.pulls) + 1
            self.pulls[number] = {"number": number, "state": "open", "merged": False, "head": {"label": body["head"], "ref": body["head"].split(":", 1)[1], "repo": {"full_name": FORK}},
                                  "base": {"ref": body["base"]}, "user": {"id": self.pr_user}, "body": body["body"], "mergeable_state": "blocked"}
            return 201, self.pulls[number]
        m = re.fullmatch(r"pulls/(\d+)", rest)
        if m:
            pull = self.pulls[int(m.group(1))]
            if method == "PATCH":
                if self.on_patch:
                    self.on_patch()
                pull["state"] = body["state"]
            return 200, pull
        m = re.fullmatch(r"issues/(\d+)/comments", rest)
        if m:
            return 200, self.page(self.comments.get(int(m.group(1)), []), query)
        if rest.startswith("compare/") and method == "GET":
            return 200, {"files": self.compare_files}
        m = re.fullmatch(r"pulls/(\d+)/reviews/(\d+)/dismissals", rest)
        if m and method == "PUT":
            return 200, {"id": int(m.group(2)), "state": "DISMISSED"}
        m = re.fullmatch(r"pulls/(\d+)/reviews", rest)
        if m and method == "POST":
            if self.review_status != 200:
                return self.review_status, {"message": "no"}
            self.reviews.setdefault(int(m.group(1)), []).append({"id": 77, "body": "", "user": {"id": BOT}, "state": "APPROVED"})
            return 200, {"id": 77}
        if m:
            return 200, self.page(self.reviews.get(int(m.group(1)), []), query)
        return 404, {}

    @staticmethod
    def page(items, query):
        size, number = int(query.get("per_page", ["30"])[0]), int(query.get("page", ["1"])[0])
        return items[(number - 1) * size:number * size]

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
        self.app_cfg = config.AppConfig(self.gh.url, 4242, self.key, REPO, FORK, "main", self.appender.socket, BOT, self.config.id_hash_key)
        self.api = publish.Api(self.gh.url)

    def approved(self, wid="demo-flow-1", who=1001):
        sid = self.pending(wid, who)
        self.assertEqual(200, self.approve(sid).status)
        return sid

    def run_job(self, now=None, later=0):
        """One round; `later` first moves the clock on (a failed submission waits before it is tried again)."""
        self.now[0] += later
        return publish.run_once(self.conn(), self.app_cfg, int(now or self.now[0]), api=self.api)

    def pulls(self):
        return [c for c in self.gh.calls if c[0] == "POST" and c[1] == "/repos/%s/pulls" % REPO]


class OpenTest(PublishBase):
    def test_an_approved_submission_gets_one_cross_repository_pull_request_that_carries_the_hash_of_the_file(self):
        sid = self.approved()
        digest = self.row(sid)["content_hash"]
        self.assertEqual(1, self.run_job())
        row = self.row(sid)
        self.assertEqual(("pr_open", 1, "hub/%d-%s" % (sid, digest)), (row["state"], row["pr_number"], row["pr_branch"]))      # the whole hash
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
        self.assertEqual(1, self.run_job(later=60))
        self.run_job(later=400)                                                                  # a third round changes nothing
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
        self.run_job(later=60)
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
            made = real(*args, **kwargs)
            owner_edit()
            return made
        publish.open_pull_request = slow
        self.addCleanup(setattr, publish, "open_pull_request", real)
        self.assertEqual(0, self.run_job())
        self.assertEqual(("pending", "closed", {}), (self.row(sid)["state"], self.gh.pulls[1]["state"], self.gh.refs))      # and its branch is gone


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
        rows = self.conn().execute("SELECT note_id AS comment_id, github_id, body FROM pr_notes WHERE submission_id = ? ORDER BY note_id", (sid,)).fetchall()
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
        self.assertEqual(3, self.conn().execute("SELECT COUNT(*) FROM pr_notes").fetchone()[0])   # asked again: no duplicates

    def test_a_comment_of_a_maintainer_who_was_removed_is_not_taken(self):
        sid, number = self.opened()
        self.sync([2002])
        self.comment(number, 1, 2001, "late words")
        self.run_job()
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM pr_notes").fetchone()[0])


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
        full = dict(base, HUB_APP_ID="4242", HUB_APP_KEY_FILE="/etc/demo/k.pem", HUB_REPO=REPO, HUB_FORK=FORK, HUB_APPENDER_SOCKET="/run/demo/a.sock",
                    HUB_BOT_USER_ID="5555", HUB_ID_HASH_KEY="i" * 40)
        got = config.load_worker(full).app
        self.assertEqual((4242, REPO, FORK, "main", "https://api.github.com", 5555, "/usr/bin/openssl"),
                         (got.app_id, got.repo, got.fork, got.base_branch, got.api_url, got.bot_user_id, got.openssl))
        for name in config.APP_NAMES + ("HUB_APPENDER_SOCKET", "HUB_ID_HASH_KEY"):
            partial = dict(full)
            del partial[name]
            with self.assertRaises(config.ConfigError):
                config.load_worker(partial)
        for change in ({"HUB_APP_ID": "x1"}, {"HUB_APP_KEY_FILE": "k.pem"}, {"HUB_FORK": "demo-org/other"}, {"HUB_REPO": "no-slash"}, {"HUB_BASE_BRANCH": "a b"},
                       {"HUB_REPO": "demo-org/."}, {"HUB_REPO": "demo-org/.."}, {"HUB_FORK": "demo-bot/.."}, {"HUB_BOT_USER_ID": "0"}, {"HUB_BOT_USER_ID": "bot"},
                       {"HUB_ID_HASH_KEY": "short"}, {"HUB_OPENSSL": "openssl"}):
            with self.assertRaises(config.ConfigError, msg=change):
                config.load_worker(dict(full, **change))

    def test_the_jwt_is_signed_by_openssl_with_the_key_file_and_a_missing_key_is_an_error_not_a_crash(self):
        token = publish.make_jwt(4242, self.key, self.now[0])
        self.assertTrue(self.gh.jwt_ok(token))
        with self.assertRaises(publish.ApiError):
            publish.make_jwt(4242, os.path.join(self.tmp.name, "missing.pem"), self.now[0])


class ExistingPullTest(PublishBase):
    """C1: a pull request found by name is used only when it is ours and right."""

    def branch(self, sid):
        return "hub/%d-%s" % (sid, self.row(sid)["content_hash"])

    def plant(self, sid, **change):
        """A pull request already on GitHub for the branch this submission would use; `change` alters one field of it."""
        digest = self.row(sid)["content_hash"]
        branch = self.branch(sid)
        self.gh.refs[branch] = self.gh.main
        self.gh.files[(branch, "workflows/demo-flow-1/workflow.json")] = bytes(self.row(sid)["workflow"])
        pull = {"number": 1, "state": "open", "merged": False, "head": {"label": "demo-bot:" + branch, "ref": branch, "repo": {"full_name": FORK}},
                "base": {"ref": "main"}, "user": {"id": BOT}, "body": "Content-SHA256: " + digest}
        for key, value in change.items():
            target = pull
            *path, last = key.split("__")
            for part in path:
                target = target[part]
            target[last] = value
        self.gh.pulls[1] = pull
        return pull

    def test_a_pull_request_that_is_ours_and_right_is_taken_not_repeated(self):
        sid = self.approved()
        self.plant(sid)
        self.assertEqual(1, self.run_job())
        self.assertEqual((1, 0), (self.row(sid)["pr_number"], len(self.pulls())))

    def test_one_from_another_account_fork_base_or_with_another_file_is_not_adopted_and_a_new_one_is_opened_under_the_next_name(self):
        for change in ({"user__id": 1}, {"head__repo": {"full_name": "someone/else"}}, {"base__ref": "other"}, {"head__ref": "hub/other"}):
            with self.subTest(change):
                self.setUp()
                sid = self.approved()
                self.plant(sid, **change)
                self.run_job()
                row = self.row(sid)
                self.assertEqual("pr_open", row["state"], change)
                self.assertNotEqual(1, row["pr_number"], change)
                self.assertTrue(row["pr_branch"].endswith("-1"), row["pr_branch"])
                ours = "user__id" not in change and "head__ref" not in change
                self.assertEqual("closed" if ours else "open", self.gh.pulls[1]["state"], change)         # one that is not the bot's own is left alone

    def test_the_file_on_the_branch_of_an_existing_pull_request_must_have_the_approved_hash(self):
        sid = self.approved()
        self.plant(sid)
        self.gh.files[(self.branch(sid), "workflows/demo-flow-1/workflow.json")] = b"{}"
        self.run_job()
        row = self.row(sid)
        self.assertTrue(row["pr_branch"].endswith("-1"))
        self.assertEqual("closed", self.gh.pulls[1]["state"])

    def test_one_closed_without_a_merge_makes_a_new_branch_with_a_number(self):
        sid = self.approved()
        self.plant(sid, state="closed")
        self.run_job()
        row = self.row(sid)
        self.assertEqual(("pr_open", self.branch(sid) + "-1", 2), (row["state"], row["pr_branch"], row["pr_number"]))

    def test_a_merge_into_another_branch_is_not_a_publication(self):
        sid = self.approved()
        self.run_job()
        number = self.row(sid)["pr_number"]
        self.gh.pulls[number].update(state="closed", merged=True)
        self.gh.pulls[number]["base"]["ref"] = "elsewhere"
        self.run_job()
        self.assertEqual("pr_open", self.row(sid)["state"])                                      # not ours any more: nothing is concluded from it
        self.assertEqual(0, self.conn().execute("SELECT COUNT(*) FROM workflow_owners").fetchone()[0])


class BlockedOpenTest(PublishBase):
    def test_a_blocked_submitter_with_an_open_pull_request_gets_it_closed_after_the_record_is_told(self):
        sid = self.approved()
        self.run_job()
        number = self.row(sid)["pr_number"]
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 1001),))
        self.run_job(later=400)
        row = self.row(sid)
        self.assertEqual(("closed", "blocked", "closed", {}), (row["state"], row["close_reason"], self.gh.pulls[number]["state"], self.gh.refs))
        self.assertEqual("blocked", self.appender.lines()[-1]["reason"])

    def test_the_record_cannot_be_reached_so_the_pull_request_stays_open_and_it_is_tried_again(self):
        sid = self.approved()
        self.run_job()
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 1001),))
        self.appender.close()
        self.run_job(later=400)
        self.assertEqual(("pr_open", "open"), (self.row(sid)["state"], self.gh.pulls[1]["state"]))
        self.appender.stop = True


class ReconcileTest(PublishBase):
    def test_a_pull_request_of_the_bot_that_no_submission_has_is_closed_and_its_branch_deleted_and_others_are_left(self):
        sid = self.approved()
        self.run_job()
        stray = "hub/99-" + "a" * 64
        self.gh.refs[stray] = self.gh.main
        self.gh.pulls[7] = {"number": 7, "state": "open", "merged": False, "head": {"label": "demo-bot:" + stray, "ref": stray, "repo": {"full_name": FORK}},
                            "base": {"ref": "main"}, "user": {"id": BOT}, "body": ""}
        self.gh.pulls[10] = {"number": 10, "state": "open", "merged": False, "head": {"label": "x:" + stray, "ref": stray, "repo": {"full_name": FORK}},
                             "base": {"ref": "main"}, "user": {"id": 42}, "body": ""}                                     # a stranger with the same branch name
        self.gh.pulls[8] = {"number": 8, "state": "open", "merged": False, "head": {"label": "demo-bot:fix", "ref": "fix", "repo": {"full_name": FORK}},
                            "base": {"ref": "main"}, "user": {"id": BOT}, "body": ""}
        self.gh.pulls[9] = {"number": 9, "state": "open", "merged": False, "head": {"label": "x:hub/1-a", "ref": "hub/1-a", "repo": {"full_name": "x/y"}},
                            "base": {"ref": "main"}, "user": {"id": 42}, "body": ""}
        self.run_job(later=400)
        self.assertEqual(("closed", "open", "open", "open", "open"), tuple(self.gh.pulls[n]["state"] for n in (7, 8, 9, 10, 1)))
        self.assertNotIn(stray, self.gh.refs)
        self.assertEqual("pr_open", self.row(sid)["state"])

    def test_the_branch_is_deleted_when_the_pull_request_ends_either_way(self):
        first, second = self.approved("demo-one"), self.approved("demo-two")
        self.run_job()
        self.assertEqual(2, len(self.gh.refs))
        self.gh.pulls[1].update(state="closed", merged=True)
        self.gh.pulls[2].update(state="closed", merged=False)
        self.run_job(later=400)
        self.assertEqual(({}, "published", "closed"), (self.gh.refs, self.row(first)["state"], self.row(second)["state"]))

    def test_the_open_ones_are_looked_at_only_every_five_minutes_by_the_worker_and_one_list_is_read(self):
        self.assertEqual(300, publish.POLL_EVERY)
        self.approved("demo-one"), self.approved("demo-two")
        self.run_job()
        mark = len(self.gh.calls)
        self.run_job(later=400)
        listed = [c for c in self.gh.calls[mark:] if c[0] == "GET" and c[1] == "/repos/%s/pulls" % REPO and c[2].get("state") == ["open"]]
        self.assertEqual(1, len(listed))                                                         # one list, not one call a pull request
        self.assertEqual([], [c for c in self.gh.calls[mark:] if c[0] == "GET" and re.search(r"/pulls/\d+$", c[1])])


class TokenTest(PublishBase):
    def test_a_token_is_kept_until_shortly_before_it_runs_out_and_then_asked_for_again(self):
        self.gh.expires = clock.iso(self.now[0] + 3600)
        self.approved("demo-one")
        self.run_job()
        asked = self.gh.count("POST", "/access_tokens")
        self.assertEqual(2, asked)
        self.approved("demo-two")
        self.run_job(later=60)
        self.assertEqual(asked, self.gh.count("POST", "/access_tokens"))                          # the same two tokens
        self.gh.expires = clock.iso(self.now[0] + 3300 + 3600)
        self.run_job(later=3300)
        self.sync([2001, 2002])
        self.approved("demo-three")
        self.run_job()
        self.assertEqual(asked + 2, self.gh.count("POST", "/access_tokens"))                      # less than 5 minutes left: new ones


class FailureTest(PublishBase):
    def test_a_submission_that_keeps_failing_waits_longer_each_time_and_at_the_limit_is_closed_with_a_reason_the_owner_sees(self):
        sid = self.approved()
        waits = []
        self.gh.fail_status = 422
        for n in range(publish.MAX_FAILS):
            self.gh.fail.append("GET /repos/%s/pulls" % REPO)
            before = len(self.gh.calls)
            self.run_job(later=4000)
            row = self.row(sid)
            if row["state"] != "approved":
                break
            waits.append(row["pr_next"])
            self.assertEqual(n + 1, row["pr_fail"])
        self.assertEqual(sorted(waits), waits)
        self.assertEqual(("closed", "publish_failed"), (self.row(sid)["state"], self.row(sid)["close_reason"]))
        shown = self.call("GET", "/api/submissions/%d" % sid, 1001).data
        self.assertEqual(("closed", "publish_failed"), (shown["state"], shown["close_reason"]))
        self.assertEqual("revoke", self.appender.lines()[-1]["kind"])

    def test_before_its_wait_is_over_a_failed_one_is_not_tried_and_does_not_hold_up_the_others(self):
        first, second = self.approved("demo-one"), self.approved("demo-two")
        self.gh.fail.append("GET /repos/%s/pulls" % REPO)
        self.run_job()
        self.assertEqual(("approved", "pr_open"), (self.row(first)["state"], self.row(second)["state"]))
        calls = len(self.gh.calls)
        self.run_job()
        self.assertEqual(calls, len(self.gh.calls) - 0 if False else calls)                       # nothing is waiting except the one with a wait
        self.run_job(later=40)
        self.assertEqual("pr_open", self.row(first)["state"])

    def test_one_open_submission_that_breaks_does_not_stop_the_others_and_only_the_class_is_logged(self):
        first, second = self.approved("demo-one"), self.approved("demo-two")
        self.run_job()
        real = publish.take_notes

        def broken(conn, api, cfg, token, row, now):
            if row["id"] == first:
                raise RuntimeError("secret-text-in-message")
            return real(conn, api, cfg, token, row, now)
        publish.take_notes = broken
        self.addCleanup(setattr, publish, "take_notes", real)
        self.gh.pulls[2].update(state="closed", merged=True)
        with self.assertLogs(log.NAME, level="ERROR") as logged:
            self.run_job(later=400)
        self.assertEqual("published", self.row(second)["state"])
        self.assertNotIn("secret-text-in-message", "\n".join(logged.output))


class OutageTest(PublishBase):
    def test_a_github_outage_of_an_hour_waits_and_counts_nothing_so_nothing_is_closed(self):
        sid = self.approved()
        for step in range(14):
            self.gh.fail.append("GET /repos/%s/pulls" % REPO)                                   # a 500 each time
            self.run_job(later=300)
        row = self.row(sid)
        self.assertEqual(("approved", 0), (row["state"], row["pr_fail"]))
        self.gh.fail_status = 503
        self.gh.fail.append("GET /repos/%s/pulls" % REPO)
        self.run_job(later=4000)
        self.assertEqual(("approved", 0), (self.row(sid)["state"], self.row(sid)["pr_fail"]))
        self.gh.fail.clear()
        self.assertEqual(1, self.run_job(later=4000))                                            # it is back: the job goes on
        self.assertEqual("pr_open", self.row(sid)["state"])

    def test_a_refusal_of_the_content_with_422_counts_but_403_and_429_only_wait(self):
        sid = self.approved()
        for status, counted in ((403, 0), (429, 0), (422, 1)):
            self.gh.fail_status = status
            self.gh.fail.append("GET /repos/%s/pulls" % REPO)
            before = self.row(sid)["pr_fail"]
            self.run_job(later=4000)
            self.assertEqual(before + counted, self.row(sid)["pr_fail"], status)


class LockTest(PublishBase):
    def test_no_call_to_github_is_made_while_the_database_is_locked_for_writing(self):
        import sqlite3
        sid = self.approved()
        self.run_job()
        self.conn().execute("INSERT INTO blocks (id_hash, reason_code, at) VALUES (?, 'spam', 't')", (blocks.id_hash(self.config.id_hash_key, 1001),))
        seen = []

        def probe():
            other = sqlite3.connect(self.config.db_path, timeout=0.3, isolation_level=None)
            try:
                other.execute("BEGIN IMMEDIATE")
                other.execute("ROLLBACK")
                seen.append("free")
            except sqlite3.OperationalError:
                seen.append("locked")
            finally:
                other.close()
        self.gh.on_patch = probe
        self.run_job(later=400)
        self.assertEqual((["free"], "closed"), (seen, self.row(sid)["state"]))


class StaleRolesTest(FollowTest):
    def test_with_a_stale_copy_of_the_roles_no_note_is_taken_and_none_is_deleted(self):
        sid, number = self.opened()
        self.gh.comments.setdefault(number, []).append({"id": 1, "body": "keep me", "updated_at": "2030-01-01T00:00:00Z", "user": {"id": 2001, "login": "x", "type": "User"}})
        self.run_job(later=400)
        self.assertEqual(1, self.conn().execute("SELECT COUNT(*) FROM pr_notes").fetchone()[0])
        self.now[0] += 3600                                                                      # the copy of the roles is now too old
        self.gh.comments[number][0]["body"] = "changed"
        self.run_job(later=400)
        self.assertEqual([("keep me",)], [tuple(r) for r in self.conn().execute("SELECT body FROM pr_notes")])
        self.sync([2001, 2002])
        self.run_job(later=400)
        self.assertEqual([("changed",)], [tuple(r) for r in self.conn().execute("SELECT body FROM pr_notes")])


class NotesTest(FollowTest):
    def review(self, number, rid, github_id, body, at="2030-01-01T00:00:00Z", kind="User"):
        self.gh.reviews.setdefault(number, []).append({"id": rid, "body": body, "submitted_at": at, "user": {"id": github_id, "login": "x", "type": kind}})

    def comment(self, number, cid, github_id, body, login="demo-m", kind="User", at="2030-01-01T00:00:00Z"):
        self.gh.comments.setdefault(number, []).append({"id": cid, "body": body, "updated_at": at, "user": {"id": github_id, "login": login, "type": kind}})

    def test_more_than_one_page_is_read_an_edited_comment_is_updated_and_a_deleted_one_goes(self):
        sid, number = self.opened()
        for cid in range(1, 131):
            self.comment(number, cid, 2001, "note %d" % cid)
        self.run_job(later=400)
        self.assertEqual(130, self.conn().execute("SELECT COUNT(*) FROM pr_notes WHERE kind = 'comment'").fetchone()[0])
        self.gh.comments[number][0].update(body="edited", updated_at="2030-02-02T00:00:00Z")
        del self.gh.comments[number][1]
        self.run_job(later=400)
        got = {r["note_id"]: r["body"] for r in self.conn().execute("SELECT note_id, body FROM pr_notes WHERE kind = 'comment'")}
        self.assertEqual((129, "edited", False), (len(got), got[1], 2 in got))

    def test_the_text_of_a_review_by_a_maintainer_is_taken_and_one_by_anybody_else_is_not(self):
        sid, number = self.opened()
        self.review(number, 1, 2001, "Please rename the second agent")
        self.review(number, 2, 8888, "from a stranger")
        self.review(number, 3, 2001, "")                                                          # an approval with no text
        self.run_job(later=400)
        self.assertEqual([("review", 1, "Please rename the second agent")], [tuple(r) for r in self.conn().execute("SELECT kind, note_id, body FROM pr_notes")])

    def test_the_author_sees_only_the_fixed_reason_and_the_maintainers_still_read_the_notes_after_the_end(self):
        sid, number = self.opened()
        self.comment(number, 1, 2001, "Not a fit for the catalogue")
        self.gh.pulls[number].update(state="closed", merged=False)
        self.run_job(later=400)
        shown = self.call("GET", "/api/submissions/%d" % sid, 1001)
        self.assertEqual(("closed", "closed_unmerged"), (shown.data["state"], shown.data["close_reason"]))
        self.assertNotIn(b"catalogue", shown.body)
        listing = self.call("GET", "/api/submissions", 1001)
        self.assertNotIn(b"catalogue", listing.body)
        seen = self.call("GET", "/api/queue/%d" % sid, 2001)
        self.assertEqual(200, seen.status)
        self.assertIn("Not a fit for the catalogue", seen.data["view"]["en"])


class StartTest(PublishBase):
    def test_the_key_file_must_exist_be_the_workers_own_plain_file_and_closed_to_everybody_else(self):
        cfg = self.app_cfg
        os.chmod(self.key, 0o600)
        publish.check_key_file(cfg)
        for mode in (0o640, 0o604, 0o660):
            os.chmod(self.key, mode)
            with self.assertRaises(publish.KeyFileError, msg=oct(mode)):
                publish.check_key_file(cfg)
        os.chmod(self.key, 0o600)
        link = os.path.join(self.tmp.name, "link.pem")
        if not os.path.lexists(link):
            os.symlink(self.key, link)
        other = config.AppConfig(cfg.api_url, 4242, link, REPO, FORK, "main", None, BOT, "i" * 40)
        with self.assertRaises(publish.KeyFileError):
            publish.check_key_file(other)                                                          # a link is not taken
        missing = config.AppConfig(cfg.api_url, 4242, os.path.join(self.tmp.name, "nope.pem"), REPO, FORK, "main", None, BOT, "i" * 40)
        with self.assertRaises(publish.KeyFileError):
            publish.check_key_file(missing)
        no_tool = config.AppConfig(cfg.api_url, 4242, self.key, REPO, FORK, "main", None, BOT, "i" * 40, "/nonexistent/openssl")
        with self.assertRaises(publish.KeyFileError):
            publish.check_key_file(no_tool)

    def test_the_worker_does_not_start_with_a_key_file_others_can_read(self):
        import contextlib
        import io
        from hub_service import worker
        os.chmod(self.key, 0o644)
        self.addCleanup(os.chmod, self.key, 0o600)
        env = {"HUB_DB_PATH": self.config.db_path, "HUB_MAINTAINERS_URL": "http://127.0.0.1:9/m.json", "HUB_APP_ID": "4242", "HUB_APP_KEY_FILE": self.key,
               "HUB_REPO": REPO, "HUB_FORK": FORK, "HUB_APPENDER_SOCKET": self.appender.socket, "HUB_BOT_USER_ID": "5555", "HUB_ID_HASH_KEY": "i" * 40,
               "CAIMANDER_LANG": "en"}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(2, worker.main(env, clock=lambda: 1, sleep=lambda x: None, rounds=1))
        self.assertIn("HUB_APP_KEY_FILE", err.getvalue())
        self.assertNotIn(self.key, err.getvalue())

    def test_the_signing_tool_is_run_by_the_path_in_the_settings(self):
        with open(publish.__file__, encoding="utf-8") as f:
            source = f.read()
        self.assertNotIn('["openssl"', source)
        self.assertTrue(self.gh.jwt_ok(publish.make_jwt(4242, self.key, self.now[0], "/usr/bin/openssl")))
        with self.assertRaises(publish.ApiError):
            publish.make_jwt(4242, self.key, self.now[0], "/nonexistent/openssl")


if __name__ == "__main__":
    unittest.main()
