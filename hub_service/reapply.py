"""After restoring a backup (SPEC 16.19): `HUB_ID_HASH_KEY=... python3 -m hub_service.reapply <database> <record file>`. Checks the record's
chain, then deletes the accounts the record says were deleted, applies its blocks and unblocks, and takes back the approvals it revoked. Prints four numbers only.
Use the copy kept off the machine (not the one on this host) and compare its last `seq` with the one the appender reports before relying on it."""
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
    records, deletions = [], 0
    with open(path, "rb") as f:
        for raw in f:                                     # line by line: a line that is not an object is skipped, never a reason to stop
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict):
                records.append(line)
                deletions += line.get("kind") == "deletion"
    conn = db.connect(database)
    db.migrate(conn)
    done = accounts.reapply(conn, key, records, int(time.time()))
    print("deleted %d, blocked %d, unblocked %d, revoked %d" % done)
    if deletions and done[0] == 0:
        print("warning: the record has %d deletion lines and none matched an account: check the key (HUB_ID_HASH_KEY) and that this is the record file kept off the machine" % deletions, file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
