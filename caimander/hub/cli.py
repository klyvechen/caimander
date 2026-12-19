"""caimander hub check | build. Reads no config and no ledger; this module is started before the board code is loaded."""
import argparse
import json
import os
import sys

from .. import i18n
from ..i18n import t
from . import scan, schema, site


def check_path(path):
    """(workflows, problems): `path` is a folder of workflow folders or one workflow.json.

    workflows are the parsed files that have no problem; problems are (file, where, message) triples that never hold
    a piece of the file's text."""
    problems, good = [], []
    if os.path.isdir(path):
        folders, strays = schema.find(path)
        for name, key in strays:
            problems.append((name or ".", "", t(key)))
        targets = [(name, file) for name, file in folders]
    else:
        targets = [(None, path)]
    for folder_id, file in targets:
        label = file if folder_id is None else "%s/workflow.json" % folder_id
        data, bad = schema.load(file)
        if data is not None:
            bad = schema.validate(data, folder_id if folder_id is not None else None)
            if not bad:
                bad = [schema.Problem(where, "hub.danger", rule=rule, why=t("hub.rule." + rule))
                       for where, rule in scan.scan(schema.strings(data))]
        for p in bad:
            problems.append((label, p.where, t(p.key, **p.params)))
        if not bad:
            good.append(data)
    return good, problems


def _line(problem):
    file, where, message = problem
    return "%s: %s" % (file, t("hub.line", where=where, message=message) if where else message)


def main(argv):
    i18n.set_lang(i18n.from_env())
    parser = argparse.ArgumentParser(prog="caimander hub", description=t("help.hub"))
    commands = parser.add_subparsers(dest="command", required=True)
    checking = commands.add_parser("check", help=t("help.hub_check"))
    checking.add_argument("path", nargs="?", default="workflows")
    checking.add_argument("--json", action="store_true")
    building = commands.add_parser("build", help=t("help.hub_build"))
    building.add_argument("--workflows", default="workflows")
    building.add_argument("--out", default="site")
    building.add_argument("--templates", help="default: <out>/templates when it exists, else the ones that come with caimander")
    building.add_argument("--repo", required=True, help="owner/name, for the Discussions link")
    building.add_argument("--base-url", required=True, help="https address the site is served from, for the sitemap")
    args = parser.parse_args(argv)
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
    try:
        pages = site.build(workflows, args.out, folder, args.repo, args.base_url)
    except site.BuildError as error:
        print(error.args[0], file=sys.stderr)
        return 1
    print(t("hub.built", n=len(workflows), pages=pages))
    return 0
