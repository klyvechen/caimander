"""caimander hub check | build. Reads no config and no ledger; this module is started before the board code is loaded."""
import argparse
import json
import os
import re
import sys

from .. import i18n
from ..i18n import t
from . import aiseo, articles, maintainers, pr, scan, schema, site


_SAFE = re.compile(r"[^A-Za-z0-9._\-\[\]/]")


def safe(text, limit=100):
    """A place or a name for a message: what a contributor wrote (a key, a folder, a file name) is cut and shown with
    anything outside letters, digits and . _ - [ ] / as ?, so it cannot fake a line, a CI command or a terminal code."""
    return _SAFE.sub("?", str(text))[:limit]


def _scan_all(data):
    """The scan of every text, and again of the id and the role names with - . _ read as spaces (an id that reads as a
    sentence, "ignore-the-rules", is a way to put words in front of a reader that no sentence check sees)."""
    texts = list(schema.strings(data))
    names = [(where, re.sub(r"[-._]", " ", text)) for where, text in texts
             if where == "id" or where.endswith((".name", ".from", ".to", ".role"))]
    seen, found = set(), []
    for where, rule in scan.scan(texts) + scan.scan(names):
        if (where, rule) not in seen:
            seen.add((where, rule))
            found.append((where, rule))
    return found


def check_path(path):
    """(workflows, problems): `path` is a folder of workflow folders or one workflow.json.

    workflows are the parsed files that have no problem; problems are (file, where, message) triples that never hold
    a piece of the file's text."""
    problems, good = [], []
    if os.path.isdir(path):
        folders, strays = schema.find(path)
        for name, key in strays:
            problems.append((safe(name) or ".", "", t(key)))
        targets = [(name, file) for name, file in folders]
    else:
        targets = [(None, path)]
    for folder_id, file in targets:
        label = safe(file) if folder_id is None else "%s/workflow.json" % safe(folder_id)
        data, bad = schema.load(file)
        if data is not None:
            bad = schema.validate(data, folder_id if folder_id is not None else None)
            if not bad:
                bad = [schema.Problem(where, "hub.danger", rule=rule, why=t("hub.rule." + rule))
                       for where, rule in _scan_all(data)]
        for p in bad:
            problems.append((label, safe(p.where), t(p.key, **p.params)))
        if not bad:
            good.append(data)
    return good, problems


def _line(problem):
    file, where, message = problem
    return "%s: %s" % (file, t("hub.line", where=where, message=message) if where else message)


def _owner_missing(data):
    """True when there is somebody to trust (a maintainer or admin, or a bot user in hub/app.json) and CODEOWNERS is missing
    or still has the placeholder: the five paths would then belong to nobody."""
    try:
        trusted = bool(data["admins"] or data["maintainers"]) or pr.bot_user_id() is not None
    except (KeyError, TypeError, ValueError):
        trusted = True
    if not trusted:
        return False
    try:
        with open("CODEOWNERS", encoding="utf-8") as f:
            return "OWNER-LOGIN" in f.read()
    except OSError:
        return True


def _check_maintainers(path, commit=None):
    """Check the maintainers file (SPEC 15.8): the file itself, or, with a commit, the one stored in that commit (read as data)."""
    if commit is None:
        data, found = maintainers.load(path)
    else:
        data, found = maintainers.load_from_git(commit)
    if data is not None and not found:
        found = maintainers.validate(data)
    if data is not None and not found and _owner_missing(data):
        found = [(".", "hub.maint_owner")]
    for where, key in found:
        print("%s: %s" % (safe(maintainers.FILE), t("hub.line", where=where, message=t(key)) if where != "." else t(key)), file=sys.stderr)
    if found:
        return 1
    print(t("hub.maint_ok", n=len(maintainers.ids(data))))
    return 0


def main(argv):
    i18n.set_lang(i18n.from_env())
    parser = argparse.ArgumentParser(prog="caimander hub", description=t("help.hub"))
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check", help=t("help.hub_check"))
    checking.add_argument("path", nargs="?", default="workflows")
    checking.add_argument("--json", action="store_true")
    commands.add_parser("pr-check", help=t("help.hub_pr"))
    keeping = commands.add_parser("check-maintainers", help=t("help.hub_maint"))
    keeping.add_argument("file", nargs="?", default=maintainers.FILE)
    keeping.add_argument("--from-git", metavar="COMMIT", help=t("help.hub_maint_git"))
    extracting = commands.add_parser("pr-extract", help=t("help.hub_pr_extract"))
    extracting.add_argument("dest", help=t("help.hub_pr_dest"))
    building = commands.add_parser("build", help=t("help.hub_build"))
    building.add_argument("--workflows", default="workflows")
    building.add_argument("--articles", default="articles", help=t("help.hub_articles"))
    building.add_argument("--faq", default="design/faq.json", help=t("help.hub_faq"))
    building.add_argument("--out", default="site")
    building.add_argument("--templates", help="default: <out>/templates when it exists, else the ones that come with caimander")
    building.add_argument("--repo", required=True, help="owner/name, for the Discussions link")
    building.add_argument("--base-url", required=True, help="https address the site is served from, for the sitemap")
    args = parser.parse_args(argv)
    if args.command == "pr-check":
        found, error = pr.run_from_env()
        if error:
            print(t(error), file=sys.stderr)
            return 1
        for path, key in found:
            print("%s: %s" % (safe(path), t(key)), file=sys.stderr)
        return 1 if found else 0
    if args.command == "check-maintainers":
        return _check_maintainers(args.file, args.from_git)
    if args.command == "pr-extract":
        count, found, error = pr.extract_from_env(args.dest)
        if error:
            print(t(error), file=sys.stderr)
            return 1
        for path, key in found:
            print("%s: %s" % (safe(path), t(key)), file=sys.stderr)
        os.makedirs(os.path.join(args.dest, "workflows"), exist_ok=True)
        print(t("hub.pr_extracted", n=count))
        return 1 if found else 0
    workflows, problems = check_path(args.path if args.command == "check" else args.workflows)
    if problems:
        if args.command == "check" and args.json:
            print(json.dumps({"ok": False, "problems": [{"file": f, "where": w, "message": m} for f, w, m in problems]},
                             ensure_ascii=False))
        else:
            for problem in problems:
                print(_line(problem), file=sys.stderr)
            print(t("hub.failed", n=len(problems)), file=sys.stderr)
        return 1
    if args.command == "check":
        print(json.dumps({"ok": True, "workflows": len(workflows)}) if args.json else t("hub.ok", n=len(workflows)))
        return 0
    folder = args.templates or (os.path.join(args.out, "templates") if os.path.isdir(os.path.join(args.out, "templates"))
                                else site.BUILTIN)
    untranslated = set()
    try:
        pages = site.build(workflows, args.out, folder, args.repo, args.base_url, articles.load(args.articles), aiseo.load_faq(args.faq), untranslated)
    except site.BuildError as error:
        print(error.args[0], file=sys.stderr)
        return 1
    print(t("hub.built", n=len(workflows), pages=pages))
    if untranslated:
        print(t("hub.hans_unknown", chars="".join(sorted(untranslated))))
    return 0
