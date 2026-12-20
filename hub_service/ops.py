"""Operations of the hub service (SPEC 16.21): the backup, the restore, and the checks that run on the deployed host.

    python3 -m hub_service.ops backup  <db> --dir <target> [--encrypt-cmd ...]
    python3 -m hub_service.ops restore <backup file> <scratch dir> [--decrypt-cmd ...] [--counts <file>]
    python3 -m hub_service.ops ports <host> [--allow 443]
    python3 -m hub_service.ops check <public url> [--admin-host name] [--proxy-header name]
    python3 -m hub_service.ops alert-disk <path> <min free MiB> --notify-cmd ...
    python3 -m hub_service.ops alert-up <url> --notify-cmd ...

Standard library only. **This module has no delete and no overwrite**: the backup target takes a new name or refuses, so a host that
is taken over cannot use the backup's own credential to destroy the copies (a test reads this file for the words that remove).
Encryption is a command the owner chooses (a public-key tool such as `age -r <recipient>`, so the host holds only the public key and
can write but not read its backups); nothing secret is in this repository."""
import argparse
import concurrent.futures
import datetime
import json
import os
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

from . import db

KEEP_EMPTY = ("sessions", "oauth_attempts")       # a restored database has none: nobody stays signed in from before the loss
MIN_SQLITE = (3, 27, 0)
FORGED = "203.0.113.77"


class OpsError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ---- backup -----------------------------------------------------------------------------------------------------------------

def table_counts(conn):
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'search_index%' "
                                        "ORDER BY name")]
    return {name: conn.execute('SELECT COUNT(*) FROM "%s"' % name).fetchone()[0] for name in names}


class DirTarget:
    """A directory that takes a file once. A name that exists is refused, and nothing here can delete."""
    def __init__(self, path):
        self.path = path

    def put(self, name, data):
        try:
            fd = os.open(os.path.join(self.path, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
        except FileExistsError:
            raise OpsError("backup_exists")
        with os.fdopen(fd, "wb") as f:
            f.write(data)


class CommandTarget:
    """A command that reads the file from its standard input and gets the name as its last argument (for example an `ssh` or `rclone` call
    whose credential on the other side can only add files)."""
    def __init__(self, command):
        self.command = list(command)

    def put(self, name, data):
        done = subprocess.run(self.command + [name], input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if done.returncode != 0:
            raise OpsError("backup_not_delivered")


def _pipe(command, data, code):
    done = subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if done.returncode != 0:
        raise OpsError(code)
    return done.stdout


def backup(db_path, target, encrypt=None, now=None):
    """One consistent copy (SQLite's own online backup, safe while the service runs), encrypted when a command is given, handed to the
    target with a new name, with the row counts beside it. Returns the name."""
    stamp = (now or datetime.datetime.utcnow()).strftime("%Y%m%dT%H%M%SZ")
    with tempfile.TemporaryDirectory() as tmp:
        copy_path = os.path.join(tmp, "copy.db")
        source = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
        try:
            dest = sqlite3.connect(copy_path)
            try:
                source.backup(dest)
                counts = table_counts(dest)
            finally:
                dest.close()
        finally:
            source.close()
        with open(copy_path, "rb") as f:
            data = f.read()
    name = "hub-%s.db" % stamp
    if encrypt:
        data, name = _pipe(encrypt, data, "encrypt_failed"), name + ".enc"
    target.put(name, data)
    target.put("hub-%s.counts.json" % stamp, json.dumps(counts, sort_keys=True).encode())      # table names and numbers only
    return name


# ---- restore ----------------------------------------------------------------------------------------------------------------

def restore(blob_path, scratch, decrypt=None, counts=None):
    """Puts a backup in `scratch/hub.db` (mode 0600), brings its tables up to date, **deletes every session and sign-in attempt**,
    checks its integrity, and returns (path, counts, differences against the counts file of the backup)."""
    with open(blob_path, "rb") as f:
        data = f.read()
    if decrypt:
        data = _pipe(decrypt, data, "decrypt_failed")
    os.makedirs(scratch, exist_ok=True)
    path = os.path.join(scratch, "hub.db")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    conn = db.connect(path)
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise OpsError("integrity_failed")
        db.migrate(conn)
        for table in KEEP_EMPTY:
            conn.execute("DELETE FROM %s" % table)
        conn.commit()
        found = table_counts(conn)
    finally:
        conn.close()
    differences = []
    if counts:
        with open(counts, encoding="utf-8") as f:
            wanted = json.load(f)
        for table, n in wanted.items():
            expected = 0 if table in KEEP_EMPTY else n
            if found.get(table) != expected:
                differences.append((table, expected, found.get(table)))
    return path, found, differences


# ---- checks on the deployed host --------------------------------------------------------------------------------------------

def open_ports(host, ports, timeout=0.5, workers=200):
    def probe(port):
        with socket.socket() as s:
            s.settimeout(timeout)
            return port if s.connect_ex((host, port)) == 0 else None
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        return sorted(p for p in pool.map(probe, ports) if p)


def check_ports(host, ports, allowed=(443,), **more):
    """(ok, the open ports that are not allowed)."""
    extra = [p for p in open_ports(host, ports, **more) if p not in allowed]
    return not extra, extra


def fetch(url, headers=None, timeout=10):
    """(status, headers as a dict with lower-case names, body) of one GET; a 4xx or 5xx is an answer, not an error."""
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, {k.lower(): v for k, v in answer.headers.items()}, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, {k.lower(): v for k, v in error.headers.items()}, error.read()


def check_hsts(base, get=fetch):
    status, headers, _ = get(base + "/privacy")
    value = headers.get("strict-transport-security", "")
    return status == 200 and "max-age=" in value and int(value.split("max-age=")[1].split(";")[0] or 0) >= 15552000, value


def check_forged_proxy_header(base, header, get=fetch, tries=25):
    """Sends sign-in starts that each carry a different forged value of the proxy header. If the header were believed every one would count
    as another visitor and none would be limited; a proxy that overwrites it makes them one visitor, so the limit of 20 per 10 minutes
    answers 429 before the end. (It uses up this machine's allowance for ten minutes.)"""
    answers = [get(base + "/auth/github", {header: "198.51.100.%d" % n})[0] for n in range(1, tries + 1)]
    return 429 in answers, answers[-1]


def check_admin_unreachable(base, admin_host, identity_header, get=fetch):
    """The public address, a forged identity and the admin name in `Host`: nothing of the admin program may answer."""
    status, _, body = get(base + "/admin/state", {"Host": admin_host, identity_header: "demo-op"})
    return status in (404, 401, 403) and b'"data"' not in body, status


def check_sqlite():
    return sqlite3.sqlite_version_info >= MIN_SQLITE and _fts5(), sqlite3.sqlite_version


def _fts5():
    try:
        db.check_support()
        return True
    except db.Unsupported:
        return False


def mode_is(path, expected):
    return stat.S_IMODE(os.stat(path).st_mode) == expected


def append_only(path):
    """The file has the system's append-only flag (`chflags sappnd` on macOS and BSD, `chattr +a` on Linux)."""
    flags = getattr(os.stat(path), "st_flags", None)
    if flags is not None:
        return bool(flags & (getattr(stat, "SF_APPEND", 0) | getattr(stat, "UF_APPEND", 0)))
    try:
        out = subprocess.run(["lsattr", "-d", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True).stdout
    except OSError:
        return False
    return bool(out) and "a" in out.split()[0]


def unreachable(targets, timeout=2.0):
    """The addresses (host, port) that can be reached: from inside the hub's VM the list must be empty (the home network, the host, a
    neighbour service)."""
    reached = []
    for host, port in targets:
        try:
            socket.create_connection((host, port), timeout).close()
            reached.append((host, port))
        except OSError:
            pass
    return not reached, reached


def disk_alert(path, min_free_mib, notify):
    """Runs `notify` (a command) when the free space under `path` is under the threshold. Returns whether it did."""
    free = shutil.disk_usage(path).free // (1024 * 1024)
    if free < min_free_mib:
        subprocess.run(list(notify) + ["disk low: %d MiB free under the threshold of %d" % (free, min_free_mib)], check=False)
        return True
    return False


def uptime_alert(url, notify, get=fetch):
    try:
        status = get(url)[0]
    except OSError:
        status = 0
    if status != 200:
        subprocess.run(list(notify) + ["hub not answering: status %d" % status], check=False)
        return True
    return False


# ---- command line -----------------------------------------------------------------------------------------------------------

def _ports(spec):
    out = []
    for part in spec.split(","):
        low, _, high = part.partition("-")
        out += range(int(low), int(high or low) + 1)
    return out


# The settings the runbook rotates: setting, where it lives, and the steps. The keyed-hash setting is **not** here: changing it would make every
# block and deletion entry meaningless (ADR 0002 section 8); a leak of it is a privacy incident, not a rotation.
ROTATION = (
    ("HUB_OAUTH_CLIENT_SECRET", "web.env", "make a new one in the OAuth App, change the file, restart web, revoke the old one"),
    ("HUB_APP_KEY_FILE", "the App's key file", "make a new one in the App, replace the file, restart the worker, delete the old one on GitHub"),
    ("HUB_ADDRESS_KEY", "web.env and worker.env", "change both, restart both (the day's address hashes and limit counters reset)"),
    ("HUB_BACKUP_ENCRYPT", "backup.env", "make a new pair, change the public half, keep the old private half for the old backups"),
    ("HUB_ADMIN_OPERATORS", "admin.env", "edit the list, restart the admin program"),
    ("HUB_APPENDER_WRITERS", "appender.env", "edit the list, restart the appender, then the others"),
    ("tunnel credentials", "/etc/cloudflared/", "make a new Tunnel token, replace it, restart cloudflared"),
)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m hub_service.ops")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup")
    b.add_argument("db")
    b.add_argument("--dir", help="a directory that takes each file once")
    b.add_argument("--put-cmd", nargs="+", help="a command that reads the file on standard input and takes the name as its last argument")
    b.add_argument("--encrypt-cmd", nargs="+")
    r = sub.add_parser("restore")
    r.add_argument("backup")
    r.add_argument("scratch")
    r.add_argument("--decrypt-cmd", nargs="+")
    r.add_argument("--counts")
    p = sub.add_parser("ports")
    p.add_argument("host")
    p.add_argument("--range", default="1-65535")
    p.add_argument("--allow", type=int, nargs="*", default=[443])
    c = sub.add_parser("check")
    c.add_argument("url")
    c.add_argument("--proxy-header", default="X-Forwarded-For")
    c.add_argument("--admin-host")
    c.add_argument("--admin-header", default="X-Hub-Identity")
    d = sub.add_parser("alert-disk")
    d.add_argument("path")
    d.add_argument("min_free_mib", type=int)
    d.add_argument("--notify-cmd", nargs="+", required=True)
    sub.add_parser("rotation")
    u = sub.add_parser("alert-up")
    u.add_argument("url")
    u.add_argument("--notify-cmd", nargs="+", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            target = DirTarget(args.dir) if args.dir else CommandTarget(args.put_cmd)
            print(backup(args.db, target, args.encrypt_cmd))
        elif args.command == "restore":
            path, counts, differences = restore(args.backup, args.scratch, args.decrypt_cmd, args.counts)
            print(path)
            for table, expected, found in differences:
                print("DIFFERENT %s expected %s found %s" % (table, expected, found), file=sys.stderr)
            return 1 if differences else 0
        elif args.command == "ports":
            ok, extra = check_ports(args.host, _ports(args.range), tuple(args.allow))
            print("open and not allowed: %s" % extra if extra else "only the allowed ports are open")
            return 0 if ok else 1
        elif args.command == "check":
            results = [("hsts", check_hsts(args.url)), ("forged proxy header ignored", check_forged_proxy_header(args.url, args.proxy_header)),
                       ("sqlite", check_sqlite())]
            if args.admin_host:
                results.append(("admin unreachable", check_admin_unreachable(args.url, args.admin_host, args.admin_header)))
            for name, (ok, detail) in results:
                print("%s %s (%s)" % ("PASS" if ok else "FAIL", name, detail))
            return 0 if all(ok for _, (ok, _) in results) else 1
        elif args.command == "rotation":
            for name, where, how in ROTATION:
                print("%s (%s): %s" % (name, where, how))
        elif args.command == "alert-disk":
            return 1 if disk_alert(args.path, args.min_free_mib, args.notify_cmd) else 0
        elif args.command == "alert-up":
            return 1 if uptime_alert(args.url, args.notify_cmd) else 0
    except OpsError as error:
        print(error.code, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
