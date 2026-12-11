import argparse
import sys

from . import spec


def check(path) -> int:
    result = spec.load(path)
    if result.status != "ok":
        print("錯誤：" + result.error, file=sys.stderr)
        return 1
    notes = []
    if result.data["legacy"]:
        notes.append("舊版格式（沒有 csf）")
    if result.data["stale"]:
        notes.append("過期：超過 2 小時沒更新")
    print("OK" + ("（%s）" % "；".join(notes) if notes else ""))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="caimander")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="驗證一個進度檔").add_argument("file")
    args = parser.parse_args(argv)
    return check(args.file)
