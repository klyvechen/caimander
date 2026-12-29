#!/usr/bin/env python3
"""Merges a contributed workflow that the readers voted in (CONTRIBUTING.md, "When a workflow is merged by votes").

    python3 scripts/vote_merge.py                            lists what each open pull request still lacks; changes nothing
    python3 scripts/vote_merge.py --label                    also puts the label the website links to on the checked submissions
    python3 scripts/vote_merge.py --merge                    labels, then merges at most ONE that meets every rule (one a day)
    python3 scripts/vote_merge.py approve-ci <pr>            approves a fork's waiting CI run, if it only adds one workflow (by the PM)
    python3 scripts/vote_merge.py review <pr> <sha> ok|no [sha256 of the file]
                                                             records the safety review of exactly that commit (by the PM)

Run from a clean checkout of the current main, with `gh` signed in as an account with write access. Everything that comes from a
pull request is data: nothing of it is run, and whatever cannot be read for sure counts as "not met". `--merge` does nothing
while the file ~/.config/caimander/vote-merge.pause exists. The review record is a local file outside the repository; any
program of this user could write it, so "only the PM records reviews" is an agreement, not a lock. Fork CI runs waiting for
approval are only listed by the daily run; `approve-ci` approves one, never the daily run."""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from caimander.hub import pr, schema  # noqa: E402

REPO = "klyvechen/caimander"
MAINTAINER_ACCOUNTS = ("klyvechen",)      # the owner's account, which the agents use too: its 👍 does not count
WORKFLOW = "hub.yml"                      # the automatic check (.github/workflows/hub.yml, a copy of docs/hub-workflow.yml)
LICENSED = re.compile(r"(?m)^[ \t]*[-*] \[[xX]\] .*CC BY 4\.0")   # the box of the pull-request template, ticked
PAUSE = "~/.config/caimander/vote-merge.pause"
RESETS = ("head_ref_force_pushed", "base_ref_changed", "reopened", "ready_for_review")
STALES = ("head_ref_force_pushed", "reopened")   # a run from before one of these is not a run of what is offered now
REVIEWS = "~/.config/caimander/vote-reviews.json"
PAGES = 30                                # of 100 each; more is refused, not cut


class ApiError(Exception):
    def __init__(self, path, missing=False):
        super().__init__("GitHub did not answer %s" % path)
        self.missing = missing


def when(text):
    return datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)


def clean(text, limit=80):
    """Text of a stranger, fit to print: no control or format characters, cut."""
    return "".join(c for c in str(text) if unicodedata.category(c)[0] != "C")[:limit]


class Gh:
    """GitHub through the `gh` program; every argument is one element of the list, no shell."""

    def _run(self, args):
        try:
            done = subprocess.run(["gh", *args], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            raise ApiError(args[1])
        if done.returncode != 0:
            raise ApiError(args[1], missing=b"HTTP 404" in done.stderr)
        return done.stdout

    def get(self, path):
        try:
            return json.loads(self._run(["api", path]))
        except ValueError:
            raise ApiError(path)

    def label(self, number, on):
        if on:
            self._run(["api", "-X", "POST", "repos/%s/issues/%d/labels" % (REPO, number), "-f",
                       "labels[]=" + schema.SUBMISSION_LABEL])
        else:
            self._run(["api", "-X", "DELETE", "repos/%s/issues/%d/labels/%s" % (REPO, number, schema.SUBMISSION_LABEL)])

    def merge(self, number, sha, subject, body):
        self._run(["pr", "merge", str(number), "--repo", REPO, "--squash", "--match-head-commit", sha,
                   "--subject", subject, "--body", body])

    def approve(self, run_id):
        self._run(["api", "-X", "POST", "repos/%s/actions/runs/%d/approve" % (REPO, run_id)])

    def fetch(self, number):
        """The objects of main and of the pull request; nothing is checked out."""
        try:
            subprocess.run(["git", "-C", ROOT, "fetch", "-q", "--no-tags", "origin", "main", "refs/pull/%d/head" % number],
                           capture_output=True, check=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            raise ApiError("git fetch")


def every(gh, path, key=None):
    """All pages of a list."""
    out = []
    for page in range(1, PAGES + 1):
        got = gh.get("%s%sper_page=100&page=%d" % (path, "&" if "?" in path else "?", page))
        got = got[key] if key else got
        if not isinstance(got, list):
            raise ApiError(path)
        out += got
        if len(got) < 100:
            return out
    raise ApiError(path)


def check_locally(repo, info, main):
    """(workflow id, why not): the checks of CI, run again here with main's code against the current main. The pull request's
    files are read as git objects only."""
    head, number = info["head"]["sha"], info["number"]

    def git(*args):
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True, timeout=60).stdout.decode("utf-8", "replace")

    # what merging it would change on the current main (pr.merged_tree): exactly one file, added, a plain file
    try:
        merged = pr.merged_tree(main, head, lambda args, **kw: subprocess.run(["git", "-C", repo, *args[1:]], timeout=60, **kw))
    except pr.Unmergeable:
        return None, "it does not merge cleanly from one common starting point: a rebase is needed"
    raw = git("diff", "--raw", "--no-renames", "--abbrev=40", "-z", main, merged).split("\0")
    if len(raw) != 3 or raw[2]:
        return None, "not exactly one changed file: a maintainer's decision"
    fields, path = raw[0].split(), raw[1]
    match = pr.PATH.fullmatch(path)
    if not match or fields[4] != "A" or fields[1] != "100644":
        return None, "not one new plain file workflows/<id>/workflow.json: a maintainer's decision"
    wid = match.group(1)
    taken = "workflows/%s" % wid
    names = git("ls-tree", "-r", "--name-only", "-z", main, "--", "workflows").lower().split("\0")
    if any(n == taken or n.startswith(taken + "/") for n in names):
        return wid, "a workflow with this id exists already"
    env = dict(os.environ, PYTHONPATH=ROOT, PR_BASE=main, PR_HEAD=head, PR_OWNER=MAINTAINER_ACCOUNTS[0],
               PR_AUTHOR=info["user"]["login"], PR_AUTHOR_ID=str(info["user"]["id"]), PR_AUTHOR_TYPE=info["user"]["type"],
               PR_BODY=info.get("body") or "")
    with tempfile.TemporaryDirectory() as work:
        for command in (["pr-check"], ["pr-extract", work], ["check", os.path.join(work, "workflows")]):
            if subprocess.run([sys.executable, "-m", "caimander", "hub", *command], cwd=repo, env=env, capture_output=True,
                              timeout=300).returncode != 0:
                return wid, "`caimander hub %s` of main refuses it" % command[0]
    if not LICENSED.search(re.sub(r"(?s)<!--.*?(-->|$)", "", info.get("body") or "")):   # a box inside a comment is not shown
        return wid, "the license box of the pull request is not ticked"
    return wid, None


def timeline(gh, number):
    return every(gh, "repos/%s/issues/%d/timeline" % (REPO, number))


def checked(gh, info):
    """(the newest run of the automatic check for this commit, whether its `check` job passed); (None, False) when there is
    none. The run is matched by repository, branch and commit: GitHub leaves `pull_requests` empty for a fork."""
    head = info["head"]
    path = "repos/%s/actions/workflows/%s/runs?event=pull_request&head_sha=%s" % (REPO, WORKFLOW, head["sha"])
    runs = [r for r in every(gh, path, "workflow_runs")
            if r["path"] == ".github/workflows/" + WORKFLOW and r["event"] == "pull_request" and r["head_sha"] == head["sha"]
            and r["head_branch"] == head["ref"] and (r.get("head_repository") or {}).get("full_name") == head["repo"]["full_name"]]
    floor = max([when(info["created_at"])] + [when(e["created_at"]) for e in timeline(gh, info["number"]) if e.get("event") in STALES])
    runs = [r for r in runs if when(r["created_at"]) >= floor]
    if not runs:
        return None, False
    run = max(runs, key=lambda r: (when(r["created_at"]), r["id"]))
    jobs = [j for j in every(gh, "repos/%s/actions/runs/%d/jobs?filter=latest" % (REPO, run["id"]), "jobs")
            if j["name"] == "check" or j["name"].startswith("check (")]
    return run, len(jobs) == 1 and jobs[0]["status"] == "completed" and jobs[0]["conclusion"] == "success"


def public_since(gh, info, run):
    """The latest of: that run, the opening, a reopening, the end of a draft, another base, a forced push. All are GitHub's
    times: a commit's own dates are the author's to choose."""
    since = max(when(run["created_at"]), when(info["created_at"]))
    for event in timeline(gh, info["number"]):
        if event.get("event") in RESETS:
            since = max(since, when(event["created_at"]))
    return since


def likes(gh, info, since, now):
    """How many 👍 count, up to the number that is needed."""
    seen, count = set(), 0
    old_enough = now - datetime.timedelta(days=schema.VOTE_ACCOUNT_DAYS)
    for reaction in every(gh, "repos/%s/issues/%d/reactions?content=%%2B1" % (REPO, info["number"])):
        user = reaction.get("user") or {}
        uid, login = user.get("id"), str(user.get("login", ""))
        if (reaction.get("content") != "+1" or not isinstance(uid, int) or uid in seen or uid == info["user"]["id"]
                or user.get("type") != "User" or login.lower() in MAINTAINER_ACCOUNTS + ("ghost",) or login.endswith("[bot]")
                or when(reaction["created_at"]) <= since):
            continue
        seen.add(uid)
        try:
            account = gh.get("user/%d" % uid)
        except ApiError as error:
            if error.missing:                        # a deleted account
                continue
            raise
        if account.get("type") != "User" or account.get("id") != uid or when(account["created_at"]) > old_enough:
            continue
        rights = gh.get("repos/%s/collaborators/%s/permission" % (REPO, urllib.parse.quote(account["login"], safe="")))
        if rights["permission"] in ("read", "none"):          # who can write to the repository does not vote
            count += 1
            if count >= schema.VOTE_LIKES:
                break
    return count


def reviewed(path, number, sha):
    """True when the newest record for exactly this pull request and commit says ok."""
    verdict = None
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                record = json.loads(line)
                if record["pr"] == number and record["sha"] == sha:
                    verdict = record["verdict"]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return verdict == "ok"


def record_review(gh, record, number, sha, verdict, digest, local, read, now):
    """Writes the reviewer's answer. An ok needs: the pull request's head is still that commit, and the sha256 the reviewer
    gives is that of the file in it. A no is always taken. `read(sha, path)`: the file's bytes."""
    if not pr.SHA.fullmatch(sha):
        raise SystemExit("give the full 40-character commit SHA")
    if verdict == "ok":
        info = gh.get("repos/%s/pulls/%d" % (REPO, number))
        if info["head"]["sha"] != sha:
            raise SystemExit("the pull request's head is now %s: nothing was recorded" % clean(info["head"]["sha"]))
        gh.fetch(number)
        wid, why = local(info, gh.get("repos/%s/git/ref/heads/main" % REPO)["object"]["sha"])
        if not wid:
            raise SystemExit("%s: nothing was recorded" % why)
        if not digest or hashlib.sha256(read(sha, "workflows/%s/workflow.json" % wid)).hexdigest() != digest.lower():
            raise SystemExit("the sha256 is not that of the file in this commit: nothing was recorded")
    os.makedirs(os.path.dirname(record), mode=0o700, exist_ok=True)
    with open(record, "a", encoding="utf-8") as f:
        f.write(json.dumps({"pr": number, "sha": sha, "verdict": verdict, "sha256": digest,
                            "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}) + "\n")


def judge(gh, number, record, now, local):
    """{"sha", "wid", "title", "missing": [...], "listable"}; eligible only when nothing is missing."""
    out = {"sha": None, "wid": None, "title": "", "missing": [], "listable": False}
    missing = out["missing"]
    try:
        info = gh.get("repos/%s/pulls/%d" % (REPO, number))
        out["sha"], out["title"] = info["head"]["sha"], clean(info["title"])
        sha = out["sha"]
        if (info["number"] != number or not pr.SHA.fullmatch(sha) or info["state"] != "open" or info["draft"] is not False
                or info["base"]["ref"] != "main" or info["base"]["repo"]["full_name"] != REPO or not info["head"].get("repo")):
            missing.append("not an open, ready pull request against main")
            return out
        gh.fetch(number)
        main = gh.get("repos/%s/git/ref/heads/main" % REPO)["object"]["sha"]
        out["wid"], why = local(info, main)
        if why:
            missing.append(why)
        if info.get("mergeable") is False:
            missing.append("it conflicts with main")
        run, passed = checked(gh, info)
        if run and "action_required" in (run["status"], run["conclusion"]) and out["wid"] and not why:
            missing.append("its CI run waits for approval; only one new workflow file, so the PM may approve it: "
                           "python3 scripts/vote_merge.py approve-ci %d" % number)
        elif not passed:
            missing.append("the automatic check has not passed on this commit")
        out["listable"] = passed and not why
        if run:
            since = public_since(gh, info, run)
            left = since + datetime.timedelta(days=schema.VOTE_DAYS) - now
            if left > datetime.timedelta(0):
                missing.append("public for less than %d days (%.1f to go)" % (schema.VOTE_DAYS, left.total_seconds() / 86400))
            count = likes(gh, info, since, now)
            if count < schema.VOTE_LIKES:
                missing.append("%d of %d 👍 that count" % (count, schema.VOTE_LIKES))
        if not reviewed(record, number, sha):
            missing.append("no safety review with OK for %s" % sha)
    except ApiError as error:
        missing.append(str(error))
        out["listable"] = False
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, OSError, subprocess.SubprocessError):
        missing.append("an answer or an object that cannot be read")
        out["listable"] = False
    return out


def approve_ci(gh, number, local):
    """Approves the waiting run of the pull request's present head, after looking at the files of exactly that commit.
    Returns the run's id, or None with the reason printed. Anything that cannot be read: not approved."""
    def no(why):
        print("#%d: CI NOT approved: %s" % (number, why))

    setting = approvals_needed(gh)
    if setting:
        return no("the setting for outside pull requests is %s, not all_external_contributors" % setting)
    try:
        info = gh.get("repos/%s/pulls/%d" % (REPO, number))
        if info["state"] != "open" or info["base"]["ref"] != "main" or not pr.SHA.fullmatch(info["head"]["sha"]):
            return no("not an open pull request against main")
        run = checked(gh, info)[0]
        if not run or "action_required" not in (run["status"], run["conclusion"]):
            return no("no run of the present head waits for approval")
        gh.fetch(number)
        main = gh.get("repos/%s/git/ref/heads/main" % REPO)["object"]["sha"]
        wid, why = local(dict(info, head=dict(info["head"], sha=run["head_sha"])), main)      # the files of the run's commit
        if not wid:
            return no(why)
        if gh.get("repos/%s/pulls/%d" % (REPO, number))["head"]["sha"] != run["head_sha"]:   # pushed to meanwhile
            return no("new content was pushed meanwhile: look again")
        gh.approve(run["id"])
    except (ApiError, KeyError, TypeError, ValueError, AttributeError, IndexError, OSError, subprocess.SubprocessError) as error:
        return no(clean(error))
    print("#%d: approved CI run %d of %s (it adds only workflows/%s/workflow.json)" % (number, run["id"], run["head_sha"], wid))
    return run["id"]


def approvals_needed(gh):
    """None when CI of every outside pull request waits for a click, else what the setting says."""
    try:
        policy = gh.get("repos/%s/actions/permissions/fork-pr-contributor-approval" % REPO)["approval_policy"]
    except (ApiError, KeyError, TypeError):
        policy = "unknown"
    return None if policy == "all_external_contributors" else clean(policy)


def still_open(gh, number, sha):
    """The last question before the merge: GitHub binds the merge to the head, not to the base."""
    info = gh.get("repos/%s/pulls/%d" % (REPO, number))
    return (info["state"] == "open" and info["draft"] is False and info["base"]["ref"] == "main"
            and info["base"]["repo"]["full_name"] == REPO and info["head"]["sha"] == sha)


def merged_as_expected(gh, number, wid):
    """After the merge command, however it ended. True: the pull request is merged into main, its merge commit is main's new
    tip, has one parent and differs from it by that one added file. None: it is clearly not merged (still open). False: anything
    else, or it cannot be told. The message and the author's address are printed to be looked at."""
    try:
        info = gh.get("repos/%s/pulls/%d" % (REPO, number))
        if info["state"] == "open" and info["merged"] is False:
            return None
        sha = info["merge_commit_sha"]
        if info["merged"] is not True or info["base"]["ref"] != "main" or gh.get("repos/%s/git/ref/heads/main" % REPO)["object"]["sha"] != sha:
            return False
        commit = gh.get("repos/%s/commits/%s" % (REPO, sha))
        files = commit["files"]
        good = (len(commit["parents"]) == 1 and len(files) == 1 and files[0]["status"] == "added"
                and files[0]["filename"] == "workflows/%s/workflow.json" % wid)
    except (ApiError, KeyError, TypeError, IndexError):
        return False
    try:                                                                  # to be read by a person; nothing is done about it
        message, email = str(commit["commit"]["message"]), str(commit["commit"]["author"]["email"])
        print("commit %s\n  message: %s\n  author address: %s" % (clean(sha), clean(message, 300), clean(email)))
        if message.split("\n")[0] != "[vote-merge] add workflow %s (#%d)" % (wid, number):
            print("  NOTE: the message is not the one the script wrote")
        if not email.endswith("@users.noreply.github.com"):
            print("  NOTE: the author address is not a GitHub noreply address")
    except (KeyError, TypeError):
        print("  NOTE: the message and the author address cannot be read")
    return good


def label(gh, number, listable):
    """The website's list shows exactly the submissions whose current commit passed the checks."""
    have = any(entry["name"] == schema.SUBMISSION_LABEL for entry in gh.get("repos/%s/issues/%d/labels" % (REPO, number)))
    if listable != have:
        gh.label(number, listable)
        print("#%d: %s the label %s" % (number, "added" if listable else "removed", schema.SUBMISSION_LABEL))


def merged_today(gh, now):
    since = (now - datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return any(c["commit"]["message"].startswith("[vote-merge] add workflow ")
               for c in every(gh, "repos/%s/commits?sha=main&since=%s" % (REPO, since)))


def run(gh, record, now, local, merge=False, mark=False, agent="caimander-pm", pause=PAUSE, current=lambda main: True):
    """Returns the number of the merged pull request, or None. `current(main)`: this checkout is that commit, unchanged."""
    setting = approvals_needed(gh)
    if setting:
        print("CI of outside pull requests does not always wait for approval (setting: %s): no label is set and nothing is "
              "merged; see github-settings.zh-TW.md step 6" % setting)
        merge = mark = False
    numbers = sorted(p["number"] for p in every(gh, "repos/%s/pulls?state=open" % REPO))
    ready = []
    for number in numbers:
        found = judge(gh, number, record, now, local)
        print("#%d %s  %s\n    %s" % (number, found["sha"], found["title"], "; ".join(found["missing"]) or "meets every rule"))
        if merge or mark:
            try:
                label(gh, number, found["listable"])
            except (ApiError, KeyError, TypeError) as error:
                print("#%d: the label could not be set (%s)" % (number, clean(error)))
        if not found["missing"]:
            ready.append((number, found["sha"]))
    if not merge or not ready:
        return None
    if os.path.exists(os.path.expanduser(pause)):
        print("paused (%s exists): nothing was merged" % pause)
        return None
    if merged_today(gh, now):
        print("one was merged in the last 24 hours: the next one waits")
        return None
    if not current(gh.get("repos/%s/git/ref/heads/main" % REPO)["object"]["sha"]):
        print("this checkout is not a clean copy of the current main: nothing was merged")
        return None
    number, sha = ready[0]
    again = judge(gh, number, record, now, local)                    # once more, right before
    if again["missing"] or again["sha"] != sha:
        print("#%d changed while this ran: nothing was merged" % number)
        return None
    wid = again["wid"]
    if not still_open(gh, number, sha):
        print("#%d changed while this ran: nothing was merged" % number)
        return None
    failed = False
    try:
        gh.merge(number, sha, "[vote-merge] add workflow %s (#%d)" % (wid, number), "Agent: %s\n" % agent)
    except ApiError as error:                    # a time limit or an error does not say that nothing happened
        failed = True
        print("#%d: the merge command failed or did not answer (%s): looking at what happened" % (number, clean(error)))
    landed = merged_as_expected(gh, number, wid)
    if landed is None and failed:                # GitHub may still be doing it: read once more
        time.sleep(20)
        landed = merged_as_expected(gh, number, wid)
    if landed is None:
        print("#%d was NOT merged" % number)
        if failed:
            print("  in a few minutes, run the list again and look at main: the merge may still arrive")
        return None
    if not landed:
        stop(pause, number, wid)
        return number
    print("merged #%d at %s (workflows/%s). TELL THE OWNER: the pull request, the id, and that taking it down is a revert of "
          "that commit and a site release (docs/runbook/vote-review.md). It is not on the website until that release." % (number, sha, wid))
    return number


def stop(pause, number, wid):
    """Says it first, then writes the pause file; a file that cannot be written is said too, and ends the run with 1."""
    print("STOP: #%d: the merge of workflows/%s is not what it should be, or that cannot be told. TELL THE OWNER AND THE CEO. "
          "Nothing was reverted: look first." % (number, wid), flush=True)
    try:
        os.makedirs(os.path.dirname(os.path.expanduser(pause)), mode=0o700, exist_ok=True)
        with open(os.path.expanduser(pause), "a", encoding="utf-8") as f:
            f.write("#%d: the merge was not the one added file, or that could not be checked\n" % number)
    except OSError:
        raise SystemExit("THE PAUSE FILE %s WAS NOT MADE: do not run --merge again until it is there" % pause)
    print("merging is paused (%s)" % pause)


def checkout_is(main):
    def git(*args):
        return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout.strip()
    return git("rev-parse", "HEAD") == main and not git("status", "--porcelain", "--", "caimander", "scripts", "hub")


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--merge", action="store_true")
    parser.add_argument("--label", action="store_true")
    parser.add_argument("--agent", default="caimander-pm")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("approve-ci").add_argument("pr", type=int)
    keeping = commands.add_parser("review")
    keeping.add_argument("pr", type=int)
    keeping.add_argument("sha")
    keeping.add_argument("verdict", choices=("ok", "no"))
    keeping.add_argument("sha256", nargs="?")
    args = parser.parse_args(argv)
    record = os.path.expanduser(os.environ.get("CAIMANDER_VOTE_REVIEWS", REVIEWS))
    now = datetime.datetime.now(datetime.timezone.utc)
    if args.command == "review":
        def read(sha, path):
            return subprocess.run(["git", "-C", ROOT, "cat-file", "blob", "%s:%s" % (sha, path)], capture_output=True, check=True).stdout

        try:
            record_review(Gh(), record, args.pr, args.sha, args.verdict, args.sha256,
                          lambda info, main: check_locally(ROOT, info, main), read, now)
        except (ApiError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print("nothing was recorded: %s" % clean(error), file=sys.stderr)
            return 1
        return 0
    if args.command == "approve-ci":
        return 0 if approve_ci(Gh(), args.pr, lambda info, main: check_locally(ROOT, info, main)) else 1
    try:
        run(Gh(), record, now, lambda info, main: check_locally(ROOT, info, main), merge=args.merge, mark=args.label,
            agent=args.agent, current=checkout_is)
    except ApiError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
