"""After restoring a backup (SPEC 16.19): `HUB_ID_HASH_KEY=... python3 -m hub_service.reapply <database> <record file>`. Checks the record's
chain, then deletes the accounts the record says were deleted and applies its blocks and unblocks. Prints three numbers only."""
import json
import os
import sys
import time

from . import accounts, appender, db


def main(argv, env):
    key = env.get("HUB_ID_HASH_KEY", "")
    if len(argv) != 2 or len(key) < 32:
        print("usage: HUB_ID_HASH_KEY=... python3 -m hub_service.reapply <database> <record file>", file=sys.stderr)
        return 2
    database, path = argv
    if not os.path.isfile(database) or appender.verify(path) is not None:
        print("the database is missing or the record's chain is not whole: nothing was changed", file=sys.stderr)
        return 1
    with open(path, "rb") as f:
        records = [json.loads(line) for line in f if line.strip()]
    conn = db.connect(database)
    db.migrate(conn)
    print("deleted %d, blocked %d, unblocked %d" % accounts.reapply(conn, key, records, int(time.time())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
