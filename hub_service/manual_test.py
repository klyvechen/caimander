"""The by-hand test of the fork design against the real GitHub, done by a command (docs/plans/hub-github-manual-test.md):

    python3 -m hub_service.manual_test --app-id N --key /absolute/path --repo owner/name --fork bot/name --bot-user-id N

It runs F1, F2, F3 and F5 with the same signing and installation tokens as the worker (`publish.py`), makes one test branch in the
fork and one test pull request, and removes both at the end. **It prints one line a step** (`F1 pass`, `F1 FAIL HTTP 422`) and
nothing else: no token, no key path, no answer of GitHub. F4 (what CI does on the pull request) is a look at the screen and is
only named. Run it by the person who owns the accounts, never from the web process or the worker."""
import argparse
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


def _step(report, step, work):
    """Run one step; True when it passed. Only the number of GitHub's answer is ever shown."""
    try:
        work()
    except publish.ApiError as error:
        report.bad(step, error)
        return False
    report.ok(step)
    return True


def run(cfg, report, now):
    api = publish.Api(cfg.api_url)
    try:
        fork_token, repo_token = publish.tokens(cfg, api, now)
        base = api.call("GET", "/repos/%s/git/ref/heads/%s" % (cfg.repo, cfg.base_branch), repo_token)[1]["object"]["sha"]
    except (publish.ApiError, KeyError, TypeError) as error:
        report.bad("setup", error if isinstance(error, publish.ApiError) else publish.ApiError())
        return
    owner = cfg.fork.split("/")[0]
    branch = "hub/manualtest-" + secrets.token_hex(4)
    path = "/repos/%s/contents/workflows/manual-test/workflow.json" % cfg.fork
    state = {"pull": None, "branch": False}

    def f2():
        api.call("POST", "/repos/%s/git/refs" % cfg.fork, fork_token, {"ref": "refs/heads/" + branch, "sha": base})
        state["branch"] = True

    def f3():
        import base64
        api.call("PUT", path, fork_token, {"message": "manual test", "content": base64.b64encode(TEST_FILE).decode("ascii"), "branch": branch})
        _, got = api.call("GET", path + "?ref=" + urllib.parse.quote(branch, safe=""), fork_token)
        if hashlib.sha256(base64.b64decode(got["content"])).digest() != hashlib.sha256(TEST_FILE).digest():
            raise publish.ApiError(422)

    def f1():
        _, made = api.call("POST", "/repos/%s/pulls" % cfg.repo, repo_token, {
            "title": "Manual test, to be closed", "head": "%s:%s" % (owner, branch), "base": cfg.base_branch,
            "body": "Closed by the test itself.", "maintainer_can_modify": False})
        state["pull"] = made["number"]

    def f5():
        number = state["pull"]
        try:
            api.call("POST", "/repos/%s/pulls/%d/reviews" % (cfg.repo, number), repo_token, {"event": "APPROVE"})
        except publish.ApiError as refused:
            if refused.status in (403, 422):
                return                                   # refused: the App cannot approve at all, which also passes
            raise
        for _ in range(5):
            _, pull = api.call("GET", "/repos/%s/pulls/%d" % (cfg.repo, number), repo_token)
            if pull.get("mergeable_state") not in (None, "unknown"):
                break
            time.sleep(2)
        if pull.get("mergeable_state") in ("clean", "unstable", "has_hooks"):
            raise publish.ApiError(200)                 # the approval made it mergeable: it counted

    try:
        _step(report, "F2", f2)
        _step(report, "F3", f3)
        if _step(report, "F1", f1):
            _step(report, "F5", f5)
        else:
            report.line("manual.skipped", step="F5")
        report.line("manual.f4")
    finally:
        _cleanup(cfg, api, report, repo_token, fork_token, state["pull"], branch if state["branch"] else None)


def _cleanup(cfg, api, report, repo_token, fork_token, pull, branch):
    bad = None
    try:
        if pull is not None:
            api.call("PATCH", "/repos/%s/pulls/%d" % (cfg.repo, pull), repo_token, {"state": "closed"})
        if branch is not None:
            api.call("DELETE", "/repos/%s/git/refs/heads/%s" % (cfg.fork, branch), fork_token, ok404=True)
    except publish.ApiError as error:
        bad = error
    if bad is None:
        report.line("manual.cleanup_ok")
    else:
        report.failed = True
        report.line("manual.cleanup_fail", status=bad.status if bad.status else "-")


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
    run(cfg, report, int(time.time()) if now is None else now)
    return 1 if report.failed else 0


if __name__ == "__main__":
    import os
    if os.environ.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(os.environ["CAIMANDER_LANG"])
    sys.exit(main())
