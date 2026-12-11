import argparse
import sys

from . import spec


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
    args = parser.parse_args(argv)
    return check(args.file)
