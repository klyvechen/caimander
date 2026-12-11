import argparse
import json
import sys

from . import board, config, spec, usage
from .collect import collect
from .server import serve


def check(path) -> int:
    result = spec.load(path)
    if result.status != "ok":
        print("錯誤：" + result.error, file=sys.stderr)
        return 1
    if result.data["legacy"]:  # the board still reads these; writers must upgrade
        print("錯誤：舊版格式：請升級成 CSF v0（加上 csf、agent、project）", file=sys.stderr)
        return 1
    print("OK（過期：超過 2 小時沒更新）" if result.data["stale"] else "OK")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="caimander")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="驗證一個進度檔").add_argument("file")
    serving = commands.add_parser("serve", help="啟動看板（只聽 127.0.0.1）")
    serving.add_argument("--port", type=int, default=8787)
    commands.add_parser("render", help="把看板輸出成靜態 HTML")
    summing = commands.add_parser("usage", help="輸出本機的 token 加總（給另一台機器讀）")
    summing.add_argument("--json", action="store_true", required=True)
    args = parser.parse_args(argv)
    if args.command == "check":
        return check(args.file)
    try:
        settings = config.load()
        if args.command == "usage":
            here = settings._replace(remotes=(), herdr=False)
            print(json.dumps(usage.export(collect(here), here)))
        elif args.command == "serve":
            serve(settings, args.port)
        else:
            usage.refresh_remotes(settings, wait=True)
            data = collect(settings)
            html = board.render_board(data, settings.budgets, usage.safe_update(data, settings))
            sys.stdout.buffer.write(html.encode())
    except (OSError, ValueError, OverflowError) as error:
        print("錯誤：%s" % error, file=sys.stderr)
        return 1
    return 0
