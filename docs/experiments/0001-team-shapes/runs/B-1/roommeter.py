#!/usr/bin/env python3
"""roommeter: the electricity of a shared house. See README.md."""
import argparse
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rm_core  # noqa: E402
import rm_db  # noqa: E402
import rm_http  # noqa: E402
import rm_notify  # noqa: E402


def report(db_path, period_text, as_csv):
    period = None
    if os.path.isfile(db_path) and period_text.isascii() and period_text.isdigit() and len(period_text) <= 18:
        try:
            rm_db.init(db_path)  # brings an older database up to date
        except sqlite3.DatabaseError:
            print("roommeter: no such period", file=sys.stderr)
            return 1
        db = rm_db.connect(db_path)
        try:
            period = db.execute("SELECT * FROM periods WHERE id=?", (int(period_text),)).fetchone()
            bill = rm_core.compute_bill(db, period) if period else None
        except sqlite3.DatabaseError:
            period = None
        finally:
            db.close()
    if period is None:
        print("roommeter: no such period", file=sys.stderr)
        return 1
    text = rm_core.bill_csv(bill) if as_csv else rm_core.report_text(bill)
    sys.stdout.buffer.write(text.encode("utf-8"))
    return 0


def tick(db_path):
    if not os.path.isfile(db_path):
        print("roommeter: no such database", file=sys.stderr)
        return 1
    rm_db.init(db_path)
    db = rm_db.connect(db_path)
    try:
        with db:
            counts = rm_notify.tick_all(db)
    finally:
        db.close()
    print(json.dumps(counts))
    return 0


def make_admin(db_path, spec, parser):
    name, colon, password = spec.partition(":")
    if not colon or not 1 <= len(name) <= 64 or len(password) < 8:
        parser.error("--admin needs NAME:PASSWORD with a password of 8 characters or more")
    db = rm_db.connect(db_path)
    try:
        with db:
            if not db.execute("SELECT 1 FROM accounts WHERE name=?", (name,)).fetchone():
                rm_db.add_account(db, name, password, "admin")
    finally:
        db.close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="roommeter")
    parser.add_argument("command", nargs="?", choices=["report", "tick"])
    parser.add_argument("--db", required=True)
    parser.add_argument("--port", type=int)
    parser.add_argument("--admin")
    parser.add_argument("--lockout-seconds", type=int, default=30)
    parser.add_argument("--session-seconds", type=int, default=3600)
    parser.add_argument("--clock-file", help="read the current time from this file (for tests)")
    parser.add_argument("--period")
    parser.add_argument("--csv", action="store_true")
    args = parser.parse_args(argv)
    rm_db.clock_file = os.path.abspath(args.clock_file) if args.clock_file else None
    if args.command == "report":
        if args.period is None:
            parser.error("report needs --period")
        return report(args.db, args.period, args.csv)
    if args.command == "tick":
        return tick(args.db)
    if args.port is None:
        parser.error("--port is needed")
    rm_db.init(args.db)
    if args.admin:
        make_admin(args.db, args.admin, parser)
    rm_http.serve(args.port, rm_http.App(args.db, args.lockout_seconds, args.session_seconds))
    return 0


if __name__ == "__main__":
    sys.exit(main())
