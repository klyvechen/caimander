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

# written here and nowhere read from the environment: this is the one way to write the record of approvals
ROOT, STATE, REPO, RECORD = "/var/www/caimander", "/var/lib/hub-site", "klyvechen/caimander", site_update.APPROVALS
MAX_FILES = 40                                    # shown; the link has the rest
EARLIER = 3                                       # approved commits offered to go back to
PAGE = (".html", ".css", ".png", ".jpg", ".jpeg", ".webp", ".ico")
CONTENT = (".json", ".md", ".png", ".jpg", ".jpeg", ".webp")


def plain(name):
    """Whether a change to this file is content only. **Everything else is warned about**, so a new kind of file is warned about until
    somebody adds it here with a reason:
    - site/ pages, styles and pictures: shown, never run (the CSP allows no inline script; .js and .svg can carry script and are not
      listed); not site/templates/, from which every generated page is made;
    - articles/ and workflows/ text, data and pictures: the builder escapes what it takes from them;
    - docs/ text and pictures, the *.md files and LICENSE at the top: not published, not run;
    - design/faq.json: the questions of the FAQ, escaped by the builder."""
    ext = os.path.splitext(name)[1]
    if name.startswith("site/"):
        return not name.startswith("site/templates/") and ext in PAGE
    if name.startswith(("articles/", "workflows/")):
        return ext in CONTENT
    if name.startswith("docs/"):
        return ext in (".md", ".png", ".jpg")
    return name == "design/faq.json" or name == "LICENSE" or ("/" not in name and ext == ".md")


def clean(text, limit=80):
    """One line of somebody else's text: no control, format or separator characters, not longer than `limit`."""
    line = str(text).split("\n", 1)[0]
    line = "".join(" " if unicodedata.category(c)[0] in "CZ" else c for c in line)
    return line[:limit].strip()


def shown(name, limit=100):
    """A file name: everything outside ASCII as an escape (nothing can reorder or imitate), a long one with its two ends."""
    text = str(name).encode("unicode_escape").decode("ascii")
    return text if len(text) <= limit else text[:limit // 2] + "..." + text[-(limit // 2):]


def changes(repo, base, sha, get):
    """(found, names, cut): GitHub's comparison, every old and new file name, and whether its list was cut; None when it cannot be had."""
    found = site_update.compare(repo, base, sha, get)
    if found is None:
        return None
    files = [f for f in found.get("files", []) if isinstance(f, dict)]
    names = [str(f.get("filename", "")) for f in files] + [str(f["previous_filename"]) for f in files if f.get("previous_filename")]
    return found, names, len(files) >= 300                   # GitHub lists 300 at most


def listed(found, header):
    """The lines of one direction of a comparison: (lines, names to warn about, whether the list is incomplete)."""
    if found is None:
        return [t("approve.unknown_diff")], [], True
    _, names, cut = found
    lines = [t(header, n=len(names))] + ["  " + shown(n) for n in names[:MAX_FILES]]
    if len(names) > MAX_FILES or cut:
        lines.append(t("approve.more"))
    return lines, [n for n in names if not plain(n)], cut


def describe(repo, bases, sha, get):
    """The lines about what publishing `sha` changes against each of `bases` (the last approved commit, and the one before when what
    the site reports does not fit it). GitHub compares from the common ancestor: it lists only what the second commit adds. So a way
    back is asked the other way round (what it takes away), and two commits that went apart are asked both ways. The warning is made
    over everything listed; a list that is missing or cut warns by itself."""
    if not bases:
        return [t("approve.first"), t("approve.link", url="https://github.com/%s/commit/%s" % (repo, sha))]

    def link(a, b):
        return t("approve.link", url="https://github.com/%s/compare/%s...%s" % (repo, a, b))

    lines, watched, incomplete = [], [], False
    for base in bases:
        forward = changes(repo, base, sha, get)
        status = forward[0]["status"] if forward else None
        parts = []                                            # (comparison, header, link)
        if status == "behind":
            lines.append(t("approve.rollback"))
            parts.append((changes(repo, sha, base, get), "approve.removes", link(sha, base)))
        else:
            parts.append((forward, "approve.files", link(base, sha)))
            if status == "diverged":
                lines.append(t("approve.diverged"))
                parts.append((changes(repo, sha, base, get), "approve.removes", link(sha, base)))
        for found, header, url in parts:
            more, names, cut = listed(found, header)
            lines += more + [url]
            watched += [n for n in names if n not in watched]
            incomplete = incomplete or cut
    if watched or incomplete:
        lines.append(t("approve.watch", what=", ".join(shown(n, 60) for n in watched[:8]) or "?"))
        if len(watched) > 8:
            lines.append(t("approve.watch_more", n=len(watched) - 8))
        if incomplete:
            lines.append(t("approve.cut"))
    return lines


def main(root=ROOT, state=STATE, repo=REPO, record=RECORD, get=site_update.fetch_json, read=None, say=print):
    lang = os.environ.get("CAIMANDER_LANG")
    i18n.set_lang(lang if lang in i18n.LANGS else "zh-Hant")
    try:
        return screen(root, state, repo, record, get, read, say)
    except site_update.RateLimited as error:
        say(t("approve.limited", minutes=error.args[0]))
        return 1


def screen(root, state, repo, record, get, read, say):
    reported = site_update.current(root)
    reported = reported if reported and site_update.SHA.fullmatch(reported) else None
    known = site_update.approvals(record)
    approved = []                                             # distinct commits, the latest first
    for entry in reversed(known):
        if entry["sha"] not in approved:
            approved.append(entry["sha"])
    say(t("approve.title"))
    say(t("approve.base", sha=approved[0]) if approved else t("approve.none_base"))
    say(t("approve.live", sha=reported) if reported else t("approve.none_live"))
    done = site_update._load(state, "done", {})
    done = done if isinstance(done, dict) else {}
    odd = bool(approved) and reported != approved[0]
    if known and done.get("approval") != "%s@%s" % (known[-1]["sha"], known[-1]["at"]):
        say(t("approve.unprocessed", sha=known[-1]["sha"][:8]))
        odd = True
    elif known and done.get("result") != "updated":
        say(t("approve.failed_before", sha=known[-1]["sha"][:8], result=clean(done.get("result"), 30)))
        odd = True
    if odd:
        say(t("approve.odd"))
    bases = approved[:2] if odd else approved[:1]
    offered = []
    newest = site_update.tip(repo, get)
    if newest is None:
        say(t("approve.no_answer"))
    elif not approved or newest != approved[0] or newest != reported:
        result = site_update.verdict(repo, newest, get)
        if result == "passed" and (not approved or newest != approved[0]):
            offered.append(newest)
            say("")
            say(t("approve.new", sha=newest))
            say(t("approve.wrote", title=clean(site_update.title(repo, newest, get))))
            say(t("approve.ci", result=result))
            for line in describe(repo, bases, newest, get):
                say(line)
        elif result != "passed":
            say(t("approve.not_passed", sha=newest[:8], result=result))
    for sha in approved[:EARLIER]:
        offered.append(sha)
        say("")
        say(t("approve.again" if sha == reported else "approve.previous", sha=sha))
        others = [base for base in bases if base != sha]
        if others:
            for line in describe(repo, others, sha, get):
                say(line)
    if not offered:
        say(t("approve.nothing"))
        return 0
    say("")
    try:
        typed = (read or input)(t("approve.ask")).strip().lower()
    except (EOFError, KeyboardInterrupt, UnicodeError):
        typed = ""
    chosen = sorted({sha for sha in offered if typed == sha[:8]})
    if len(chosen) != 1:
        say(t("approve.no"))
        return 1
    sha = chosen[0]
    # asked again at the moment of approving: the screen may have stood open for hours
    if site_update.on_main(repo, sha, get) is not True or site_update.verdict(repo, sha, get) != "passed":
        say(t("approve.recheck"))
        return 1
    line = json.dumps({"sha": sha, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")}) + "\n"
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
