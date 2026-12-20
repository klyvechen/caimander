"""The pull-request job of the worker (SPEC 16.17): an approved submission becomes one cross-repository pull request from the bot
account's fork, then its state is followed until it is merged or closed. This is the **only** code that reads the GitHub App's
private key (by handing the file to `openssl`, so the key never enters this process's memory), and the web process never
imports it. Outgoing calls only; every step looks first at what GitHub already holds, so a retry after a crash does not make a
second branch or a second pull request."""
import base64
import hashlib
import json
import os
import re
import stat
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
MAX_FAILS = 8                   # a submission that cannot be opened this many times in a row is closed with a visible reason
POLL_EVERY = 300                # seconds between two looks at the pull requests that are open
PAGE = 100
MAX_PAGES = 5
HUB_BRANCH = re.compile(r"hub/[0-9]{1,12}-[0-9a-f]{64}(-[0-9]{1,2})?")     # a branch name this job makes
BRANCH_TRIES = 10               # branch names tried when earlier pull requests of the same hash were closed unmerged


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
        self.cache = {}                 # installation tokens until shortly before they run out: (token, expires)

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
            if error.code in (404, 422) and ok404:
                return error.code, None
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


class KeyFileError(Exception):
    """The key file or the signing tool is not as it must be. Carries no text."""


def check_key_file(app):
    """At start-up: the key file exists, is a plain file of the worker's own user and nobody else can read it, and the signing tool
    is a real executable at the absolute path in the settings. The key must have no passphrase (`openssl` is run without a terminal)."""
    try:
        st = os.lstat(app.key_file)
    except OSError:
        raise KeyFileError()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise KeyFileError()
    if not os.path.isfile(app.openssl) or not os.access(app.openssl, os.X_OK):
        raise KeyFileError()


def make_jwt(app_id, key_file, now, openssl="/usr/bin/openssl"):
    """The App's short-lived token (RS256, 9 minutes). The key file is handed to `openssl` (by its absolute path); this process
    never holds the key."""
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = _b64(json.dumps({"iat": now - 30, "exp": now + 540, "iss": str(app_id)}, separators=(",", ":")).encode())
    signing = head + b"." + claims
    try:
        done = subprocess.run([openssl, "dgst", "-sha256", "-sign", key_file], input=signing, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        raise ApiError()
    if done.returncode != 0 or not done.stdout:
        raise ApiError()
    return (signing + b"." + _b64(done.stdout)).decode("ascii")


def _expires(made, now):
    text = made.get("expires_at")
    if isinstance(text, str):
        try:
            return clock.seconds(text)
        except (ValueError, TypeError, OverflowError):
            pass
    return now + 3300                   # an installation token lives an hour; without the date, believe 55 minutes


def tokens(cfg, api, now):
    """(token for the fork, token for the repository): installation tokens cut down to the permissions above. A token is kept until
    5 minutes before it runs out and then asked for again."""
    out, jwt = [], None
    for full, permissions in ((cfg.fork, FORK_PERMISSIONS), (cfg.repo, REPO_PERMISSIONS)):
        kept = api.cache.get(full)
        if kept is None or kept[1] - 300 <= now:
            jwt = jwt or make_jwt(cfg.app_id, cfg.key_file, now, cfg.openssl)
            _, found = api.call("GET", "/repos/%s/installation" % full, jwt)
            _, made = api.call("POST", "/app/installations/%d/access_tokens" % found["id"], jwt,
                               {"repositories": [full.split("/")[1]], "permissions": permissions})
            kept = api.cache[full] = (made["token"], _expires(made, now))
        out.append(kept[0])
    return tuple(out)


def branch_name(submission_id, digest, n=0):
    """Named by the submission and the **whole** hash (a shorter one could be made to collide); `n` after a pull request of this
    hash was closed without a merge."""
    return "hub/%d-%s%s" % (submission_id, digest, "" if n == 0 else "-%d" % n)


def pr_text(row_id, workflow_id, digest):
    """The text of the pull request: the hash CI compares with the file, and numbers. Nothing the contributor wrote."""
    return ("Submitted through the hub, approved by a maintainer.\n\nSubmission: %d\nWorkflow: %s\nContent-SHA256: %s\n" % (row_id, workflow_id, digest))


def _stop(conn, cfg, row, now, to, action):
    """Leave `approved`: the record is told first (`revoke`; Reject(record_unavailable) rolls the stop back and it is tried again)."""
    submissions.revoke(cfg, row, action)
    submissions.move(conn, row, to, now)
    audit.write(conn, now, "system", action, "submission:%d" % row["id"])


def check_before_opening(conn, cfg, sid, now):
    """Under one write: the approval still stands, the bytes are the ones approved, the author is the login the account has now
    (a rename since the approval changes the file, so the hash: then it stops and asks for a new approval), and today's scan
    still passes. Returns (raw, digest, workflow_id) to go ahead, or None after it has moved the row."""
    with db.immediate(conn):
        row = conn.execute("SELECT s.*, u.login AS login, u.github_id AS submitter FROM submissions s JOIN users u ON u.id = s.user_id WHERE s.id = ?", (sid,)).fetchone()
        if row is None or row["state"] != "approved":
            return None
        if blocks.is_blocked(conn, cfg.id_hash_key, row["submitter"]):
            submissions.revoke(cfg, row, "blocked")
            submissions.move(conn, row, "closed", now)                               # a blocked account's submission is never opened
            conn.execute("UPDATE submissions SET close_reason = 'blocked' WHERE id = ?", (sid,))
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


def _ours(cfg, pull, branch):
    """Is this pull request what we would open: from our fork's branch, by our bot, to our base branch."""
    try:
        return (pull["head"]["ref"] == branch and pull["head"]["repo"]["full_name"].lower() == cfg.fork.lower()
                and pull["user"]["id"] == cfg.bot_user_id and pull["base"]["ref"] == cfg.base_branch)
    except (KeyError, TypeError, AttributeError):
        return False


def _bot_branch(cfg, pull, branch):
    """Is this pull request the bot's own, from this very branch (the only kind this job ever closes)."""
    try:
        return pull["user"]["id"] == cfg.bot_user_id and pull["head"]["ref"] == branch
    except (KeyError, TypeError):
        return False


def _file_hash(cfg, api, fork_token, workflow_id, branch):
    status, got = api.call("GET", "/repos/%s/contents/workflows/%s/workflow.json?ref=%s" % (cfg.fork, workflow_id, urllib.parse.quote(branch, safe="")),
                           fork_token, ok404=True)
    return None if status == 404 else hashlib.sha256(base64.b64decode(got["content"])).hexdigest()


def delete_branch(cfg, api, fork_token, branch):
    """Best effort: a finished or refused branch is removed from the fork (a missing one is fine)."""
    try:
        api.call("DELETE", "/repos/%s/git/refs/heads/%s" % (cfg.fork, branch), fork_token, ok404=True)
    except ApiError:
        pass


def close_pull(cfg, api, repo_token, number):
    try:
        api.call("PATCH", "/repos/%s/pulls/%d" % (cfg.repo, number), repo_token, {"state": "closed"})
    except ApiError:
        pass


def open_pull_request(cfg, api, fork_token, repo_token, sid, workflow_id, raw, digest):
    """(number, branch). Every step first looks at what exists, so running it again after any crash changes nothing. A pull request
    that already exists is used only when it is from our branch, in our fork, by our bot, to our base branch, still open (or merged),
    and the file on its branch has the approved hash; one that is closed without a merge makes the next branch name; one that is
    not ours or not right is closed and the next name is tried."""
    owner = cfg.fork.split("/")[0]
    for n in range(BRANCH_TRIES):
        branch = branch_name(sid, digest, n)
        _, found = api.call("GET", "/repos/%s/pulls?head=%s&state=all" % (cfg.repo, urllib.parse.quote("%s:%s" % (owner, branch))), repo_token)
        moved_on = False
        for pull in found or []:
            if _ours(cfg, pull, branch) and (pull.get("merged") or pull.get("state") == "open") and _file_hash(cfg, api, fork_token, workflow_id, branch) == digest:
                return pull["number"], branch
            if pull.get("state") == "open" and _bot_branch(cfg, pull, branch):
                close_pull(cfg, api, repo_token, pull["number"])                  # only ours; one of anybody else's is left alone
            moved_on = True
        if moved_on:
            continue
        _, there = api.call("GET", "/repos/%s/git/ref/heads/%s" % (cfg.fork, branch), fork_token, ok404=True)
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
        if _file_hash(cfg, api, fork_token, workflow_id, branch) != digest:
            raise ApiError(422)                             # what is on the branch is not what was approved: no pull request (this submission's own fault)
        _, made = api.call("POST", "/repos/%s/pulls" % cfg.repo, repo_token, {
            "title": "Add workflow %s" % workflow_id, "head": "%s:%s" % (owner, branch), "base": cfg.base_branch,
            "body": pr_text(sid, workflow_id, digest), "maintainer_can_modify": False})
        return made["number"], branch
    raise ApiError(422)                                     # no branch name was left


def _failed(conn, cfg, sid, now, own):
    """The job failed for this submission. It waits longer each time (30 s doubling to an hour). **Only a fault of this submission
    counts** (`own`: GitHub refused its content with a 422, the file read back was not the approved one, no branch name was left); at
    MAX_FAILS of those it is closed with the reason `publish_failed`, which the owner sees. A fault of GitHub or the network (5xx, no
    connection, 403, 429, an answer of a shape we do not know) only makes it wait: an outage of an hour closes nothing."""
    with db.immediate(conn):
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        if row is None or row["state"] != "approved":
            return
        fails = row["pr_fail"] + (1 if own else 0)
        if fails >= MAX_FAILS:
            _stop(conn, cfg, row, now, "closed", "closed")
            conn.execute("UPDATE submissions SET close_reason = 'publish_failed', pr_fail = ? WHERE id = ?", (fails, sid))
        else:
            conn.execute("UPDATE submissions SET pr_fail = ?, pr_retry = ?, pr_next = ? WHERE id = ?",
                         (fails, row["pr_retry"] + 1, clock.iso(now + min(30 * 2 ** row["pr_retry"], 3600)), sid))


def _own_fault(error):
    return isinstance(error, ApiError) and error.status == 422


def publish_one(conn, cfg, api, tok, sid, now):
    checked = check_before_opening(conn, cfg, sid, now)
    if checked is None:
        return False
    raw, digest, workflow_id = checked
    number, branch = open_pull_request(cfg, api, tok[0], tok[1], sid, workflow_id, raw, digest)
    with db.immediate(conn):
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        if row is not None and row["state"] == "approved" and submissions.approved_hash(conn, sid) == digest:
            submissions.move(conn, row, "pr_open", now)
            conn.execute("UPDATE submissions SET pr_number = ?, pr_branch = ?, pr_fail = 0, pr_retry = 0, pr_next = NULL WHERE id = ?", (number, branch, sid))
            audit.write(conn, now, "system", "pr_open", "submission:%d" % sid)
            return True
    close_pull(cfg, api, tok[1], number)                    # changed while the call was in flight (the lock is already released): not wanted
    delete_branch(cfg, api, tok[0], branch)
    return False


def _pages(api, path, token):
    """Every item of a list, 100 a page, at most MAX_PAGES pages; (items, complete)."""
    items = []
    for page in range(1, MAX_PAGES + 1):
        _, got = api.call("GET", "%s%sper_page=%d&page=%d" % (path, "&" if "?" in path else "?", PAGE, page), token)
        got = got or []
        items += got
        if len(got) < PAGE:
            return items, True
    return items, False


def take_notes(conn, api, cfg, repo_token, row, now):
    """What maintainers wrote on the pull request: its comments and the text of its reviews. Kept only when the writer's **numeric
    id** is a maintainer's or admin's in the fresh copy of the file, is not the submitter, and is a person (not a bot); the login
    is never looked at. Cut to MAX_COMMENT characters, kept as data. A note that was edited is updated (by `updated_at`), and one
    that was deleted or whose writer lost the role is deleted here too."""
    if not roles.fresh(conn, now):
        return                                              # a stale copy of the roles says nobody is a maintainer: that would delete every note
    submitter = conn.execute("SELECT github_id FROM users WHERE id = ?", (row["user_id"],)).fetchone()["github_id"]
    for kind, path in (("comment", "/repos/%s/issues/%d/comments" % (cfg.repo, row["pr_number"])), ("review", "/repos/%s/pulls/%d/reviews" % (cfg.repo, row["pr_number"]))):
        found, complete = _pages(api, path, repo_token)
        seen = []
        for c in found:
            who, body, number = (c.get("user") or {}), c.get("body"), c.get("id")
            if type(who.get("id")) is not int or type(number) is not int or not isinstance(body, str) or not body.strip() or who.get("type") == "Bot":
                continue
            if who["id"] == submitter or roles.effective(conn, who["id"], now) == "user":
                continue
            seen.append(number)
            updated = str(c.get("updated_at") or c.get("submitted_at") or "")[:40]
            conn.execute("INSERT INTO pr_notes (submission_id, kind, note_id, github_id, body, updated) VALUES (?, ?, ?, ?, ?, ?) "
                         "ON CONFLICT (submission_id, kind, note_id) DO UPDATE SET body = excluded.body, updated = excluded.updated, github_id = excluded.github_id "
                         "WHERE pr_notes.updated != excluded.updated OR pr_notes.body != excluded.body",
                         (row["id"], kind, number, who["id"], body[:MAX_COMMENT], updated))
        if complete:
            conn.execute("DELETE FROM pr_notes WHERE submission_id = ? AND kind = ? AND note_id NOT IN (%s)" % ",".join("?" * len(seen)), (row["id"], kind, *seen))


def follow_one(conn, cfg, api, tok, row, pull, now):
    """One open submission against what GitHub says: a blocked submitter's pull request is closed first; a pull request that is
    not what we opened is left alone; open stays; merged into our base branch is `published`; any other end is `closed`."""
    fork_token, repo_token = tok
    blocked = conn.execute("SELECT u.github_id FROM users u WHERE u.id = ?", (row["user_id"],)).fetchone()
    if blocks.is_blocked(conn, cfg.id_hash_key, blocked["github_id"]):
        with db.immediate(conn):
            row = conn.execute("SELECT * FROM submissions WHERE id = ?", (row["id"],)).fetchone()
            if row["state"] != "pr_open":
                return False
            submissions.revoke(cfg, row, "blocked")                              # the record first (a local socket), then the row
            submissions.move(conn, row, "closed", now)
            conn.execute("UPDATE submissions SET close_reason = 'blocked' WHERE id = ?", (row["id"],))
            audit.write(conn, now, "system", "closed", "submission:%d" % row["id"])
        # After the commit, outside any lock: if this fails the pull request is a stray (no row is `pr_open` for it) and the next round closes it
        if pull is None or _bot_branch(cfg, pull, row["pr_branch"]):
            close_pull(cfg, api, repo_token, row["pr_number"])
        delete_branch(cfg, api, fork_token, row["pr_branch"])
        return True
    if pull is None:
        _, pull = api.call("GET", "/repos/%s/pulls/%d" % (cfg.repo, row["pr_number"]), repo_token)
    if not _ours(cfg, pull, row["pr_branch"]):
        raise ApiError()                                    # the number is not our pull request any more: nothing is concluded from it
    if pull.get("state") == "open":
        take_notes(conn, api, cfg, repo_token, row, now)
        return False
    take_notes(conn, api, cfg, repo_token, row, now)          # the last look, so the maintainers' words are kept after the end
    with db.immediate(conn):
        row = conn.execute("SELECT * FROM submissions WHERE id = ?", (row["id"],)).fetchone()
        if row["state"] != "pr_open":
            return False
        # A merge is believed as GitHub reports it (into our base branch); the merged file is not compared with the approved hash
        # here: the owner's check before merging (SPEC 15.8, 16.17) and CI are what stand between a pull request and the base.
        if pull.get("merged") is True and pull["base"]["ref"] == cfg.base_branch:
            owner = conn.execute("SELECT github_id FROM users WHERE id = ?", (row["user_id"],)).fetchone()["github_id"]
            submissions.move(conn, row, "published", now)
            conn.execute("INSERT OR REPLACE INTO workflow_owners (workflow_id, owner_github_id) VALUES (?, ?)", (row["workflow_id"], owner))
            conn.execute("DELETE FROM reservations WHERE workflow_id = ? AND user_id = ?", (row["workflow_id"], row["user_id"]))
            audit.write(conn, now, "system", "published", "submission:%d" % row["id"])
        else:
            submissions.move(conn, row, "closed", now)
            conn.execute("UPDATE submissions SET close_reason = 'closed_unmerged' WHERE id = ?", (row["id"],))
            audit.write(conn, now, "system", "closed", "submission:%d" % row["id"])
    delete_branch(cfg, api, fork_token, row["pr_branch"])
    return True


def reconcile(conn, cfg, api, tok, now):
    """One look at the bot's open pull requests (one list) against the submissions that are `pr_open`: each submission is followed;
    an open pull request of the bot that no submission has is closed and its branch deleted. Returns how many submissions ended."""
    was_due = conn.execute("SELECT due FROM stray_check").fetchone()[0] == 1
    conn.execute("UPDATE stray_check SET due = 0")        # cleared first: a deletion during this look sets it again, and it is not lost
    try:
        done, complete = _reconcile(conn, cfg, api, tok, now)
    except BaseException:
        if was_due:
            conn.execute("UPDATE stray_check SET due = 1")         # not finished: the next round looks again
        raise
    if was_due and not complete:
        conn.execute("UPDATE stray_check SET due = 1")             # a partial list proves nothing about strays: look again
    return done


def _reconcile(conn, cfg, api, tok, now):
    fork_token, repo_token = tok
    listed, complete = _pages(api, "/repos/%s/pulls?state=open" % cfg.repo, repo_token)
    ours = {p["number"]: p for p in listed if isinstance(p, dict) and (p.get("user") or {}).get("id") == cfg.bot_user_id}
    rows = conn.execute("SELECT * FROM submissions WHERE state = 'pr_open' AND pr_number IS NOT NULL ORDER BY id").fetchall()
    known = {r["pr_number"] for r in rows}
    done = 0
    for row in rows:
        try:
            done += bool(follow_one(conn, cfg, api, tok, row, ours.get(row["pr_number"]), now))
        except Exception as error:                          # one bad pull request does not stop the others; only the class is kept
            log.logger.error("poll failure", exc_info=(type(error), None, None))
    if complete:
        for number, pull in ours.items():
            if number not in known and HUB_BRANCH.fullmatch(str((pull.get("head") or {}).get("ref", ""))):
                close_pull(cfg, api, repo_token, number)
                delete_branch(cfg, api, fork_token, pull["head"]["ref"])
    return done, complete


def run_once(conn, cfg, now, api=None, poll=True):
    """One round: open what is approved (those whose wait is over, oldest first), and when `poll` is true follow what is open and
    reconcile. No work, no call to GitHub at all; a failure of one submission is counted against it and never stops the others."""
    api = api or Api(cfg.api_url)
    waiting = [r["id"] for r in conn.execute("SELECT id FROM submissions WHERE state = 'approved' AND (pr_next IS NULL OR pr_next <= ?) ORDER BY id LIMIT 20", (clock.iso(now),))]
    has_open = conn.execute("SELECT 1 FROM submissions WHERE state = 'pr_open' LIMIT 1").fetchone() is not None
    stray = conn.execute("SELECT due FROM stray_check").fetchone()[0] == 1
    if not waiting and not (poll and (has_open or stray)):
        return 0
    tok = tokens(cfg, api, now)
    done = 0
    for sid in waiting:
        try:
            done += publish_one(conn, cfg, api, tok, sid, now)
        except Reject as error:
            log.logger.error("publish refused", exc_info=(type(error), None, None))        # the record could not be told: not counted, tried again
        except Exception as error:
            log.logger.error("publish failure", exc_info=(type(error), None, None))
            _failed(conn, cfg, sid, now, _own_fault(error))
    if poll:
        try:
            done += reconcile(conn, cfg, api, tok, now)
        except ApiError as error:                           # the list could not be read: nothing is concluded, the next look tries again
            log.logger.error("poll failure", exc_info=(type(error), None, None))
    return done
