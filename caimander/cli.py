import argparse
import json
import sys

from . import board, config, i18n, spec, usage
from . import blocked_notify, chef_watch, overview as _overview
from .usage import report as _report
from .collect import collect
from .i18n import t
from .server import serve


def check(path) -> int:
    result = spec.load(path)
    if result.status != "ok":
        print(t("cli.error", message=result.error), file=sys.stderr)
        return 1
    if result.data["legacy"]:  # the board still reads these; writers must upgrade
        print(t("cli.error", message=t("cli.legacy")), file=sys.stderr)
        return 1
    if result.data["ask_errors"]:  # the board ignores a wrong ask; the writer must hear about it
        for message in result.data["ask_errors"]:
            print(t("cli.error", message=message), file=sys.stderr)
        return 1
    print(t("cli.ok_stale" if result.data["stale"] else "cli.ok"))
    return 0


def main(argv=None) -> int:
    i18n.set_lang(i18n.from_env())  # until a config says otherwise
    parser = argparse.ArgumentParser(prog="caimander")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help=t("help.check")).add_argument("file")
    serving = commands.add_parser("serve", help=t("help.serve"))
    serving.add_argument("--port", type=int, default=8787)
    commands.add_parser("render", help=t("help.render")).add_argument("--view", choices=config.BOARD_VIEWS)
    summing = commands.add_parser("usage", help=t("help.usage"))
    summing.add_argument("--json", action="store_true", required=True)
    reporting = commands.add_parser("report", help=t("help.report"))
    reporting.add_argument("--week", action="store_true", required=True)
    reporting.add_argument("--json", action="store_true", required=True)
    watching = commands.add_parser("chef-watch", help=t("help.chef_watch"))
    watching.add_argument("--once", action="store_true", required=True)
    watching.add_argument("--dry-run", action="store_true")
    telling = commands.add_parser("blocked-notify", help=t("help.blocked_notify"))
    telling.add_argument("--once", action="store_true", required=True)
    telling.add_argument("--dry-run", action="store_true")
    overview = commands.add_parser("board", help=t("help.board"))
    overview.add_argument("--json", action="store_true", required=True)
    overview.add_argument("--no-text", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "check":
        return check(args.file)
    try:
        settings = config.load()
        i18n.set_lang(settings.lang)
        if args.command == "usage":
            here = settings._replace(remotes=(), herdr=False)
            print(json.dumps(usage.export(collect(here), here)))
        elif args.command == "report":
            usage.refresh_remotes(settings, wait=True)
            data = collect(settings)
            try:
                numbers, totals, today = usage.gather(data, settings, write=False)  # the guard's limits file is not touched
                chef = _report.chef_cards_of(board.projects(data.agents))
                text = json.dumps(_report.build(numbers, totals, today, settings, data.at, chef))
            except Exception as error:  # the message could carry a path or a line of a log: a fixed one is given instead
                print(t("cli.report_failed", kind=type(error).__name__), file=sys.stderr)
                return 1
            print(text)
        elif args.command == "chef-watch":
            if not settings.chef_watch.enabled and not args.dry_run:
                print(json.dumps({"events": [], "woke": False, "reason": "off"}))
                return 0
            try:
                result = chef_watch.run(settings, args.dry_run)
            except Exception as error:  # a fixed message: the real one could carry a path or a line of a log
                print(t("cli.report_failed", kind=type(error).__name__), file=sys.stderr)
                return 1
            print(json.dumps(result))
        elif args.command == "blocked-notify":
            if not settings.notify.enabled and not args.dry_run:
                print(json.dumps({"events": [], "sent": False, "channels": [], "reason": "off"}))
                return 0
            try:
                result = blocked_notify.run(settings, args.dry_run)
            except Exception as error:  # a fixed message: the real one could carry a path or an address
                print(t("cli.report_failed", kind=type(error).__name__), file=sys.stderr)
                return 1
            print(json.dumps(result))
        elif args.command == "board":
            usage.refresh_remotes(settings, wait=True)
            data = collect(settings)
            try:
                numbers, totals, today = usage.gather(data, settings, write=False)
                text = json.dumps(_overview.build(data, numbers, totals, today, settings, data.at, not args.no_text))
            except Exception as error:  # a fixed message: the real one could carry a path or a line of a log
                print(t("cli.report_failed", kind=type(error).__name__), file=sys.stderr)
                return 1
            print(text)
        elif args.command == "serve":
            serve(settings, args.port)
        else:
            usage.refresh_remotes(settings, wait=True)
            data = collect(settings)
            html = board.render_board(data, settings.budgets, usage.safe_update(data, settings),
                                      view=args.view or settings.board_view)
            sys.stdout.buffer.write(html.encode())
    except (OSError, ValueError, OverflowError) as error:
        print(t("cli.error", message=error), file=sys.stderr)
        return 1
    return 0
