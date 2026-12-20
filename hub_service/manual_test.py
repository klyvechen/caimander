"""The by-hand test of the fork design against the real GitHub, done by a command (docs/plans/hub-github-manual-test.md):

    python3 -m hub_service.manual_test --app-id N --key /absolute/path --repo owner/name --fork bot/name --bot-user-id N

It runs F1, F2, F3 and F5 with the same signing and installation tokens as the worker (`publish.py`), makes one test branch in the
fork and one test pull request, and removes both at the end. **It prints one line a step** (`F1 pass`, `F1 FAIL HTTP 422`) and
nothing else: no token, no key path, no answer of GitHub. F4 (what CI does on the pull request) is a look at the screen and is
only named. Run it by the person who owns the accounts, never from the web process or the worker."""
import argparse
import base64
import hashlib
import secrets
import sys
import time
import urllib.parse

from caimander import i18n
from caimander.i18n import t

from . import config, publish

TEST_FILE = b'{"manual_test": true}\n'          # not a workflow: the branch and the pull request are closed and deleted at the end


def _args(argv):
    p = argparse.ArgumentParser(prog="python3 -m hub_service.manual_test", add_help=True)
    p.add_argument("--app-id", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--fork", required=True)
    p.add_argument("--bot-user-id", required=True)
    p.add_argument("--base-branch", default="main")
    p.add_argument("--other-pull", type=int, default=None, help="the number of a pull request another account opened beforehand (for F5)")
    p.add_argument("--api-url", default="https://api.github.com")
    p.add_argument("--openssl", default="/usr/bin/openssl")
    return p.parse_args(argv)


def _config(a):
    """The worker's own checks of the same settings (an App id, absolute key path, owner/name, another owner for the fork, a bot id)."""
    env = {"HUB_APP_ID": a.app_id, "HUB_APP_KEY_FILE": a.key, "HUB_REPO": a.repo, "HUB_FORK": a.fork, "HUB_BOT_USER_ID": a.bot_user_id,
           "HUB_BASE_BRANCH": a.base_branch, "HUB_GITHUB_API_URL": a.api_url, "HUB_OPENSSL": a.openssl,
           "HUB_ID_HASH_KEY": "x" * 40, "HUB_APPENDER_SOCKET": "/run/unused.sock"}         # the last two are the worker's, unused here
    return config._load_app(env)


class Report:
    def __init__(self, out):
        self.out, self.failed = out, False

    def line(self, key, **values):
        print(t(key, **values), file=self.out)

    def ok(self, step):
        self.line("manual.pass", step=step)

    def bad(self, step, error):
        self.failed = True
        self.line("manual.fail", step=step, status=error.status if error.status else "-")

    def why(self, step, code):
        """A failure with a fixed reason of ours (never a number from the answer, never its text)."""
        self.failed = True
        self.line("manual.fail_why", step=step, why=t("manual.why_" + code))


class Refused(Exception):
    """A step failed for a reason of ours: carries a fixed code only."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _step(report, step, work):
    """Run one step; True when it passed. Only a fixed code of ours or the number of GitHub's answer is ever shown. An answer of a shape
    we did not expect is a failure without a number."""
    try:
        work()
    except Refused as why:
        report.why(step, why.code)
        return False
    except publish.ApiError as error:
        report.bad(step, error)
        return False
    except (KeyError, TypeError, ValueError, AttributeError):
        report.bad(step, publish.ApiError())
        return False
    report.ok(step)
    return True


REVIEW_DECISION = "query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){reviewDecision}}}"


def run(cfg, report, now, other_pull=None):
    api = publish.Api(cfg.api_url)
    try:
        fork_token, repo_token = publish.tokens(cfg, api, now)
        base = api.call("GET", "/repos/%s/git/ref/heads/%s" % (cfg.repo, cfg.base_branch), repo_token)[1]["object"]["sha"]
    except (publish.ApiError, KeyError, TypeError) as error:
        report.bad("setup", error if isinstance(error, publish.ApiError) else publish.ApiError())
        return
    owner, repo_owner = cfg.fork.split("/")[0], cfg.repo.split("/")[0]
    branch = "manualtest/" + secrets.token_hex(4)               # not `hub/`: the worker's reconciliation never looks at it
    path = "/repos/%s/contents/workflows/manual-test/workflow.json" % cfg.fork
    state = {"pull": None, "branch": False, "review": None, "unknown": False}

    def f2():
        _, there = api.call("GET", "/repos/%s/git/ref/heads/%s" % (cfg.fork, cfg.base_branch), fork_token)
        behind = there["object"]["sha"] != base                 # the fork must be behind, or F2 proves nothing (the test still goes on)
        state["branch"] = True                                  # from here on the branch is deleted at the end, whatever the answer (a timeout too)
        api.call("POST", "/repos/%s/git/refs" % cfg.fork, fork_token, {"ref": "refs/heads/" + branch, "sha": base})
        if not behind:
            raise Refused("fork_not_behind")

    def f3():
        _, changed = api.call("GET", "/repos/%s/compare/%s:%s...%s" % (cfg.repo, owner, cfg.base_branch, cfg.base_branch), repo_token)
        if not any(str(f.get("filename", "")).startswith(".github/workflows/") for f in changed["files"]):
            raise Refused("no_workflow_change")                 # upstream must have changed a workflow file since the fork was made
        api.call("PUT", path, fork_token, {"message": "manual test", "content": base64.b64encode(TEST_FILE).decode("ascii"), "branch": branch})
        _, got = api.call("GET", path + "?ref=" + urllib.parse.quote(branch, safe=""), fork_token)
        if hashlib.sha256(base64.b64decode(got["content"])).digest() != hashlib.sha256(TEST_FILE).digest():
            raise publish.ApiError(422)

    def f1():
        try:
            _, made = api.call("POST", "/repos/%s/pulls" % cfg.repo, repo_token, {
                "title": "Manual test, to be closed", "head": "%s:%s" % (owner, branch), "base": cfg.base_branch,
                "body": "Closed by the test itself.", "maintainer_can_modify": False})
        except publish.ApiError as error:
            if error.status == 0 or error.status >= 500:
                state["unknown"] = True                         # no answer: it may have been made
            raise
        if not isinstance(made.get("number"), int):
            state["unknown"] = True                             # made, but its number was not read: say so at the end
            raise KeyError("number")
        state["pull"] = made["number"]
        if made["user"]["id"] != cfg.bot_user_id:
            raise Refused("author_mismatch")                    # the number is not printed

    def f5():
        number = other_pull
        try:
            _, review = api.call("POST", "/repos/%s/pulls/%d/reviews" % (cfg.repo, number), repo_token, {"event": "APPROVE"})
        except publish.ApiError as refused:
            if refused.status == 403:
                return                                          # refused for the App: it cannot approve at all, which passes (a 422 proves nothing)
            raise
        state["review"] = (number, review["id"]) if isinstance(review, dict) and isinstance(review.get("id"), int) else None
        _, answer = api.call("POST", "/graphql", repo_token, {"query": REVIEW_DECISION, "variables": {"o": repo_owner, "r": cfg.repo.split("/")[1], "n": number}})
        decision = answer["data"]["repository"]["pullRequest"]["reviewDecision"]
        if decision == "APPROVED":
            raise Refused("approval_counted")
        if decision != "REVIEW_REQUIRED":
            raise Refused("rule_not_set")                       # no required review on the branch: the question has no answer

    try:
        _step(report, "F2", f2)
        _step(report, "F3", f3)
        _step(report, "F1", f1)
        if other_pull is None:
            report.failed = True
            report.line("manual.f5_manual")
        else:
            _step(report, "F5", f5)
        report.line("manual.f4")
    finally:
        _cleanup(cfg, api, report, repo_token, fork_token, state, branch)


def _cleanup(cfg, api, report, repo_token, fork_token, state, branch):
    """Two independent steps, the branch first: whichever fails does not stop the other. A 404 on the branch is a success."""
    bad = None
    if state["branch"]:
        try:
            api.call("DELETE", "/repos/%s/git/refs/heads/%s" % (cfg.fork, branch), fork_token, ok404=True)
        except publish.ApiError as error:
            bad = bad or error
    if state["pull"] is not None:
        try:
            api.call("PATCH", "/repos/%s/pulls/%d" % (cfg.repo, state["pull"]), repo_token, {"state": "closed"})
        except publish.ApiError as error:
            bad = bad or error
    unknown = state["unknown"]
    if state["review"] is not None:
        number, rid = state["review"]
        try:
            api.call("PUT", "/repos/%s/pulls/%d/reviews/%d/dismissals" % (cfg.repo, number, rid), repo_token, {"message": "manual test"})
        except publish.ApiError as error:
            bad = bad or error
    if bad is not None:
        report.failed = True
        report.line("manual.cleanup_fail", status=bad.status if bad.status else "-")
    elif unknown:
        report.failed = True
        report.line("manual.cleanup_check")
    else:
        report.line("manual.cleanup_ok")


def main(argv=None, out=None, now=None):
    out = out or sys.stdout
    try:
        a = _args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    try:
        cfg = _config(a)
        publish.check_key_file(cfg)
    except config.ConfigError as error:
        print(t(error.key, name=error.name), file=sys.stderr)
        return 2
    except publish.KeyFileError:
        print(t("svc.config_key_file", name="--key"), file=sys.stderr)
        return 2
    report = Report(out)
    run(cfg, report, int(time.time()) if now is None else now, a.other_pull)
    return 1 if report.failed else 0


if __name__ == "__main__":
    import os
    if os.environ.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(os.environ["CAIMANDER_LANG"])
    sys.exit(main())
