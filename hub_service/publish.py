"""The pull-request job of the worker (SPEC 16.17): an approved submission becomes one cross-repository pull request from the bot
account's fork, then its state is followed until it is merged or closed. This is the **only** code that reads the GitHub App's
private key (by handing the file to `openssl`, so the key never enters this process's memory), and the web process never
imports it. Outgoing calls only; every step looks first at what GitHub already holds, so a retry after a crash does not make a
second branch or a second pull request."""
import base64
import hashlib
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from . import audit, blocks, clock, db, log, roles, submissions
from .app import Reject

# What the code asks GitHub for: the list of ADR 0002 section 8, nothing more. There is no `workflows` permission, no
# administration, and on the repository itself no contents write.
FORK_PERMISSIONS = {"contents": "write", "metadata": "read"}
REPO_PERMISSIONS = {"pull_requests": "write", "metadata": "read"}
MAX_COMMENT = 2000              # a maintainer's comment is cut to this many characters, never refused whole
MAX_ANSWER = 1 << 20
DEADLINE = 15


class ApiError(Exception):
    """GitHub did not answer as expected. Carries a number and no text of the answer."""
    def __init__(self, status=0):
        super().__init__(status)
        self.status = status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Api:
    """The GitHub REST API as the worker uses it. `call` returns (status, json or None); a 404 is an answer, anything else that
    is not 2xx is ApiError."""

    def __init__(self, url, timeout=DEADLINE):
        self.url, self.timeout = url, timeout

    def call(self, method, path, token, body=None, ok404=False):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, method=method, headers={
            "Accept": "application/vnd.github+json", "Authorization": "Bearer " + token, "User-Agent": "caimander-hub-worker",
            "Content-Type": "application/json"})
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=self.timeout) as answer:
                raw = answer.read(MAX_ANSWER + 1)
                status = answer.status
        except urllib.error.HTTPError as error:
            if error.code == 404 and ok404:
                return 404, None
            raise ApiError(error.code)
        except (urllib.error.URLError, OSError, ValueError):
            raise ApiError()
        if len(raw) > MAX_ANSWER:
            raise ApiError(status)
        try:
            return status, (json.loads(raw.decode("utf-8")) if raw else None)
        except ValueError:
            raise ApiError(status)


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=")


def make_jwt(app_id, key_file, now):
    """The App's short-lived token (RS256, 9 minutes). The key file is handed to `openssl`; this process never holds the key."""
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = _b64(json.dumps({"iat": now - 30, "exp": now + 540, "iss": str(app_id)}, separators=(",", ":")).encode())
    signing = head + b"." + claims
    done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_file], input=signing, capture_output=True, timeout=10)
    if done.returncode != 0 or not done.stdout:
        raise ApiError()
    return (signing + b"." + _b64(done.stdout)).decode("ascii")


def tokens(cfg, api, now):
    """(token for the fork, token for the repository): installation tokens cut down to the permissions above."""
    jwt = make_jwt(cfg.app_id, cfg.key_file, now)
    out = []
    for full, permissions in ((cfg.fork, FORK_PERMISSIONS), (cfg.repo, REPO_PERMISSIONS)):
        _, found = api.call("GET", "/repos/%s/installation" % full, jwt)
        _, made = api.call("POST", "/app/installations/%d/access_tokens" % found["id"], jwt,
                           {"repositories": [full.split("/")[1]], "permissions": permissions})
        out.append(made["token"])
    return tuple(out)


def branch_name(submission_id, digest):
    return "hub/%d-%s" % (submission_id, digest[:12])


def pr_text(row_id, workflow_id, digest):
    """The text of the pull request: the hash CI compares with the file, and numbers. Nothing the contributor wrote."""
    return ("Submitted through the hub, approved by a maintainer.\n\nSubmission: %d\nWorkflow: %s\nContent-SHA256: %s\n" % (row_id, workflow_id, digest))


def _stop(conn, cfg, row, now, to, action):
    """Leave `approved`: the record is told first (`revoke`; Reject(record_unavailable) rolls the stop back and it is tried again)."""
    submissions.revoke(cfg, row, action)
    submissions.move(conn, row, to, now)
    audit.write(conn, now, "system", action, "submission:%d" % row["id"])


def check_before_opening(conn, cfg, sid, now, id_key=None):
    """Under one write: the approval still stands, the bytes are the ones approved, the author is the login the account has now
    (a rename since the approval changes the file, so the hash: then it stops and asks for a new approval), and today's scan
    still passes. Returns (raw, digest, workflow_id) to go ahead, or None after it has moved the row."""
    with db.immediate(conn):
        row = conn.execute("SELECT s.*, u.login AS login, u.github_id AS submitter FROM submissions s JOIN users u ON u.id = s.user_id WHERE s.id = ?", (sid,)).fetchone()
        if row is None or row["state"] != "approved":
            return None
        if id_key and blocks.is_blocked(conn, id_key, row["submitter"]):
            submissions.revoke(cfg, row, "blocked")
            submissions.move(conn, row, "closed", now)                               # a blocked account's submission is never opened
            audit.write(conn, now, "system", "closed", "submission:%d" % sid)
            return None
        approved = submissions.approved_hash(conn, sid)
        raw = bytes(row["workflow"])
        if approved is None or hashlib.sha256(raw).hexdigest() != approved:
            _stop(conn, cfg, row, now, "pending", "hash_changed")                    # not what was approved: a new approval is needed
            return None
        data = json.loads(raw.decode("utf-8"))
        old = data.get("author")
        if old != row["login"]:
            data["author"] = row["login"]
            if isinstance(data.get("contributors"), list):
                data["contributors"] = [row["login"] if c == old else c for c in data["contributors"]]
            new = submissions.canonical(data)
            conn.execute("UPDATE submissions SET workflow = ?, content_hash = ?, scan_result = '[]' WHERE id = ?", (new, hashlib.sha256(new).hexdigest(), sid))
            _stop(conn, cfg, row, now, "pending", "hash_changed")
            return None
        problems = submissions.check(data)
        if problems:
            conn.execute("UPDATE submissions SET scan_result = ? WHERE id = ?", (submissions._store_problems(problems), sid))
            _stop(conn, cfg, row, now, "scan_failed", "scan_failed")
            return None
        return raw, approved, row["workflow_id"]


def open_pull_request(cfg, api, fork_token, repo_token, sid, workflow_id, raw, digest):
    """The pull request's number. Every step first looks at what exists, so running it again after any crash changes nothing."""
    branch = branch_name(sid, digest)
    owner = cfg.fork.split("/")[0]
    path = "/repos/%s/pulls?head=%s&state=all" % (cfg.repo, urllib.parse.quote("%s:%s" % (owner, branch)))
    _, found = api.call("GET", path, repo_token)
    if found:
        return found[0]["number"]
    _, there = api.call("GET", "/repos/%s/git/ref/heads/%s" % (cfg.fork, branch), fork_token, ok404=True)   # the name is hub/<number>-<hex>
    if there is None:
        _, base = api.call("GET", "/repos/%s/git/ref/heads/%s" % (cfg.repo, cfg.base_branch), repo_token)
        api.call("POST", "/repos/%s/git/refs" % cfg.fork, fork_token, {"ref": "refs/heads/" + branch, "sha": base["object"]["sha"]})
    target = "/repos/%s/contents/workflows/%s/workflow.json" % (cfg.fork, workflow_id)
    status, current = api.call("GET", target + "?ref=" + urllib.parse.quote(branch, safe=""), fork_token, ok404=True)
    if status == 404 or base64.b64decode(current["content"]) != raw:
        body = {"message": "Add workflow %s (submission %d)" % (workflow_id, sid), "content": base64.b64encode(raw).decode("ascii"), "branch": branch}
        if status != 404:
            body["sha"] = current["sha"]
        api.call("PUT", target, fork_token, body)
    _, written = api.call("GET", target + "?ref=" + urllib.parse.quote(branch, safe=""), fork_token)
    if hashlib.sha256(base64.b64decode(written["content"])).hexdigest() != digest:
        raise ApiError()                                    # what is on the branch is not what was approved: no pull request
    _, made = api.call("POST", "/repos/%s/pulls" % cfg.repo, repo_token, {
        "title": "Add workflow %s" % workflow_id, "head": "%s:%s" % (owner, branch), "base": cfg.base_branch,
        "body": pr_text(sid, workflow_id, digest), "maintainer_can_modify": False})
    return made["number"]


def publish_one(conn, cfg, api, tok, sid, now, id_key=None):
    checked = check_before_opening(conn, cfg, sid, now, id_key)
    if checked is None:
        return False
    raw, digest, workflow_id = checked
    number = open_pull_request(cfg, api, tok[0], tok[1], sid, workflow_id, raw, digest)
    with db.immediate(conn):
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        if row["state"] == "approved" and submissions.approved_hash(conn, sid) == digest:
            submissions.move(conn, row, "pr_open", now)
            conn.execute("UPDATE submissions SET pr_number = ?, pr_branch = ? WHERE id = ?", (number, branch_name(sid, digest), sid))
            audit.write(conn, now, "system", "pr_open", "submission:%d" % sid)
            return True
    try:                                                   # changed while the call was in flight: that pull request is not wanted
        api.call("PATCH", "/repos/%s/pulls/%d" % (cfg.repo, number), tok[1], {"state": "closed"})
    except ApiError:
        pass
    return False


def take_comments(conn, api, cfg, repo_token, row, now):
    """A comment is kept only when its writer's numeric id is a maintainer's or admin's in the fresh copy of the file, is not the
    submitter, and is a person (not a bot). The login is never looked at. It is cut to MAX_COMMENT characters and kept as data."""
    _, found = api.call("GET", "/repos/%s/issues/%d/comments?per_page=50" % (cfg.repo, row["pr_number"]), repo_token)
    submitter = conn.execute("SELECT github_id FROM users WHERE id = ?", (row["user_id"],)).fetchone()["github_id"]
    for c in found or []:
        who, body, number = (c.get("user") or {}), c.get("body"), c.get("id")
        if type(who.get("id")) is not int or type(number) is not int or not isinstance(body, str) or who.get("type") == "Bot":
            continue
        if who["id"] == submitter or roles.effective(conn, who["id"], now) == "user":
            continue
        conn.execute("INSERT OR IGNORE INTO pr_comments (submission_id, comment_id, github_id, body, at) VALUES (?, ?, ?, ?, ?)",
                     (row["id"], number, who["id"], body[:MAX_COMMENT], clock.iso(now)))


def poll_one(conn, cfg, api, repo_token, row, now):
    _, pull = api.call("GET", "/repos/%s/pulls/%d" % (cfg.repo, row["pr_number"]), repo_token)
    take_comments(conn, api, cfg, repo_token, row, now)
    if pull.get("state") != "closed":
        return
    with db.immediate(conn):
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (row["id"],)).fetchone()
        if row["state"] != "pr_open":
            return
        if pull.get("merged") is True:
            owner = conn.execute("SELECT github_id FROM users WHERE id = ?", (row["user_id"],)).fetchone()["github_id"]
            submissions.move(conn, row, "published", now)
            conn.execute("INSERT OR REPLACE INTO workflow_owners (workflow_id, owner_github_id) VALUES (?, ?)", (row["workflow_id"], owner))
            conn.execute("DELETE FROM reservations WHERE workflow_id = ? AND user_id = ?", (row["workflow_id"], row["user_id"]))
            audit.write(conn, now, "system", "published", "submission:%d" % row["id"])
        else:
            submissions.move(conn, row, "closed", now)
            conn.execute("UPDATE submissions SET close_reason = 'closed_unmerged' WHERE id = ?", (row["id"],))
            audit.write(conn, now, "system", "closed", "submission:%d" % row["id"])


def run_once(conn, cfg, now, api=None, id_key=None):
    """One round: open what is approved, follow what is open. Returns the number of things done; an ApiError for one
    submission leaves it as it was and goes on with the next. No work, no call to GitHub at all."""
    api = api or Api(cfg.api_url)
    waiting = [r["id"] for r in conn.execute("SELECT id FROM submissions WHERE state = 'approved' ORDER BY id LIMIT 20")]
    open_ones = conn.execute("SELECT * FROM submissions WHERE state = 'pr_open' AND pr_number IS NOT NULL ORDER BY id LIMIT 50").fetchall()
    if not waiting and not open_ones:
        return 0
    tok = tokens(cfg, api, now)
    done = 0
    for sid in waiting:
        try:
            done += publish_one(conn, cfg, api, tok, sid, now, id_key)
        except (ApiError, Reject, KeyError, TypeError, ValueError, subprocess.SubprocessError) as error:
            log.logger.error("publish failure", exc_info=(type(error), None, None))
    for row in open_ones:
        try:
            poll_one(conn, cfg, api, tok[1], row, now)
            done += 1
        except (ApiError, KeyError, TypeError, ValueError) as error:
            log.logger.error("poll failure", exc_info=(type(error), None, None))
    return done
