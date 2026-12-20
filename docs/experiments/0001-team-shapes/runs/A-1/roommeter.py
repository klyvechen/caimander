#!/usr/bin/env python3
"""roommeter: the electricity of a shared house, and the money around it.

    python3 roommeter.py --port PORT --db PATH [--admin NAME:PASSWORD] [--lockout-seconds N] [--session-seconds N] [--clock-file F]
    python3 roommeter.py --db PATH [--clock-file F] report --period ID [--csv]
    python3 roommeter.py --db PATH [--clock-file F] tick

Standard library only. core.py: database, accounts, part 1 API and HTTP; money.py: part 2 API;
notify.py: part 3 notifications;
billing.py: the arithmetic; pages.py: the HTML.
"""
import argparse
import json
import os
import sys
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import billing  # noqa: E402
import core  # noqa: E402
import money  # noqa: E402,F401  (registers the part 2 routes)
import notify  # noqa: E402  (registers the part 3 routes)


# ---------------------------------------------------------------- main

def serve(args):
    clock = core.Clock(args.clock_file)
    app = core.App(args.db, clock, args.lockout_seconds, args.session_seconds)
    if args.admin:
        if ":" not in args.admin:
            print("roommeter: --admin is NAME:PASSWORD", file=sys.stderr)
            return 2
        name, pw = args.admin.split(":", 1)
        try:
            core.need_name(name)
            core.need_password(pw)
        except core.ApiError as e:
            print("roommeter: --admin: %s" % e.message, file=sys.stderr)
            return 2
        app.ensure_admin(name, pw)
    core.Handler.app = app
    server = ThreadingHTTPServer(("127.0.0.1", args.port), core.Handler)
    server.daemon_threads = True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def report(args):
    app = core.App(args.db, core.Clock(args.clock_file))
    p = app.db.one("SELECT * FROM periods WHERE id=?", args.period)
    if not p:
        print("roommeter: no such period", file=sys.stderr)
        return 1
    bill = app.bill(p)
    out = billing.bill_csv(bill) if args.csv else billing.bill_text(bill)
    sys.stdout.buffer.write(out.encode("utf-8"))
    sys.stdout.flush()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="roommeter.py", description="electricity bills of a shared house")
    ap.add_argument("--port", type=int)
    ap.add_argument("--db", required=True)
    ap.add_argument("--admin")
    ap.add_argument("--lockout-seconds", type=int, default=30)
    ap.add_argument("--session-seconds", type=int, default=3600)
    ap.add_argument("--clock-file")
    sub = ap.add_subparsers(dest="command")
    rp = sub.add_parser("report", help="print one period's bill")
    rp.add_argument("--period", type=int, required=True)
    rp.add_argument("--csv", action="store_true")
    rp.add_argument("--clock-file", dest="clock_file_sub")
    tp = sub.add_parser("tick", help="one round of notifications at the clock's time")
    tp.add_argument("--clock-file", dest="clock_file_sub")
    args = ap.parse_args(argv)
    if getattr(args, "clock_file_sub", None):
        args.clock_file = args.clock_file_sub
    if args.command == "tick":
        app = core.App(args.db, core.Clock(args.clock_file))
        print(json.dumps(notify.cli_tick(app)))
        return 0
    if args.command == "report":
        if getattr(args, "clock_file_sub", None):
            args.clock_file = args.clock_file_sub
        return report(args)
    if args.port is None:
        ap.error("--port is needed to serve (or use the report command)")
    return serve(args)


if __name__ == "__main__":
    sys.exit(main())

