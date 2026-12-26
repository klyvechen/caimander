"""The owner approves, from the phone, which commit of main the VM publishes (docs/plans/hub-vm-tunnel.md section 10).

It is the one command the ssh user `hub-approve` can run (deploy/hub/00-hub.conf). The screen is made here, on the VM, from GitHub's
answers: no git, no file of the commit is fetched or run. What a committer wrote (titles, file names) is shown as data, cut and with
every control character taken out. An approval names one full commit id and is appended to a record that only this user can write."""
import json
import os
import sys
import unicodedata
from datetime import datetime, timezone

from caimander import i18n
from caimander.i18n import t

from . import site_update

RECORD = site_update.APPROVALS
MAX_FILES = 40                                    # shown; the link has the rest
WATCHED = (".github/", "caimander/", "hub_service/", "deploy/", "site/templates/")


def clean(text, limit=80):
    """One line of somebody else's text: no control, format or separator characters, not longer than `limit`."""
    line = str(text).split("\n", 1)[0]
    line = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in line)
    return line[:limit].strip()


def describe(repo, live, sha, get):
    """The lines about what publishing `sha` changes against `live`."""
    if not live:
        return []
    found = site_update.compare(repo, live, sha, get)
    if found is None:
        return [t("approve.unknown_diff")]
    lines = []
    if found["status"] == "behind":
        lines.append(t("approve.rollback"))
    elif found["status"] == "diverged":
        lines.append(t("approve.diverged"))
    files = [f for f in found.get("files", []) if isinstance(f, dict)]
    names = [str(f.get("filename", "")) for f in files] + [str(f["previous_filename"]) for f in files if f.get("previous_filename")]
    touched = sorted({w for w in WATCHED for n in names if n.startswith(w)})
    if touched:
        lines.append(t("approve.watch", what=", ".join(touched)))
    lines.append(t("approve.files", n=len(files)))
    lines += ["  " + clean(n, 100) for n in names[:MAX_FILES]]
    if len(names) > MAX_FILES or len(files) >= 300:           # GitHub lists 300 at most
        lines.append(t("approve.more"))
    lines.append(t("approve.link", url="https://github.com/%s/compare/%s...%s" % (repo, live, sha)))
    return lines


def main(root=None, state=None, repo=None, record=RECORD, get=site_update.fetch_json, read=None, say=print):
    i18n.set_lang(os.environ.get("CAIMANDER_LANG") if os.environ.get("CAIMANDER_LANG") in i18n.LANGS else "zh-Hant")
    root = root or os.environ.get("SITE_ROOT", "/var/www/caimander")
    state = state or os.environ.get("SITE_STATE", "/var/lib/hub-site")
    repo = repo or os.environ.get("SITE_REPO", "klyvechen/caimander")
    live = site_update.current(root)
    live = live if live and site_update.SHA.fullmatch(live) else None
    known = site_update.approvals(record)
    say(t("approve.title"))
    say(t("approve.live", sha=live) if live else t("approve.none_live"))
    done = site_update._load(state, "done", {})
    if known and isinstance(done, dict) and done.get("approval") == "%s@%s" % (known[-1]["sha"], known[-1]["at"]) \
            and done.get("result") != "updated":
        say(t("approve.failed_before", sha=known[-1]["sha"][:8], result=clean(done.get("result"), 30)))
    offered = []
    newest = site_update.tip(repo, get)
    if newest and newest["sha"] != live and site_update.verdict(repo, newest["sha"], get) == "passed":
        offered.append(newest["sha"])
        say("")
        say(t("approve.new", sha=newest["sha"]))
        say(t("approve.wrote", title=clean(newest["title"])))
        say(t("approve.ci", result="success"))
        for line in describe(repo, live, newest["sha"], get):
            say(line)
    previous = next((a["sha"] for a in reversed(known) if a["sha"] != live and a["sha"] not in offered), None)
    if previous:
        offered.append(previous)
        say("")
        say(t("approve.previous", sha=previous))
        for line in describe(repo, live, previous, get):
            say(line)
    if not offered:
        say(t("approve.nothing"))
        return 0
    say("")
    try:
        typed = (read or input)(t("approve.ask")).strip().lower()
    except (EOFError, KeyboardInterrupt, UnicodeError):
        typed = ""
    chosen = [sha for sha in offered if typed == sha[:8]]
    if len(chosen) != 1:
        say(t("approve.no"))
        return 1
    sha = chosen[0]
    # asked again at the moment of approving: the screen may have stood open for hours
    if site_update.on_main(repo, sha, get) is not True or site_update.verdict(repo, sha, get) != "passed":
        say(t("approve.recheck"))
        return 1
    line = json.dumps({"sha": sha, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}) + "\n"
    fd = os.open(record, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.fchmod(fd, 0o644)                      # hub-site reads it; only this user writes it
        os.write(fd, line.encode("ascii"))
        os.fsync(fd)
    finally:
        os.close(fd)
    say(t("approve.yes", sha=sha[:8]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
