"""The appender (SPEC 16.13): a tiny separate program with its own system user. It listens on a local Unix socket, takes one
line at a time from the web process and the worker, checks it is exactly an approval, a deletion, a block or an unblock, and
appends it to a file it alone can write. Each line carries a sequence number and the hash of the line before it, so a line
changed or removed later is found by `verify`. The file leaves the machine by the host's own means (SPEC 16.13, plan S14)."""
import hashlib
import json
import os
import re
import socket
import sys

from caimander import i18n
from caimander.i18n import t

from . import clock, config

REASONS = ("spam", "abuse", "other")
HEX = re.compile(r"[0-9a-f]{64}")
WORKFLOW = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
MAX_LINE = 512
ZERO = "0" * 64


def _int(value, top):
    return type(value) is int and 0 < value < top


def _text(value, pattern):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


KINDS = {
    "approval": ({"submission": lambda v: _int(v, 10 ** 12), "workflow": lambda v: _text(v, WORKFLOW),
                  "content_hash": lambda v: _text(v, HEX), "maintainer": lambda v: _int(v, 10 ** 15)}),
    "deletion": ({"id_hash": lambda v: _text(v, HEX)}),
    "block": ({"id_hash": lambda v: _text(v, HEX), "reason": lambda v: v in REASONS}),
    "unblock": ({"id_hash": lambda v: _text(v, HEX)}),
}


def well_formed(record):
    """True only for exactly one of the four kinds with exactly its fields, each of its fixed shape."""
    if not isinstance(record, dict) or record.get("kind") not in KINDS:
        return False
    checks = KINDS[record["kind"]]
    return set(record) == set(checks) | {"kind"} and all(check(record[name]) for name, check in checks.items())


def _digest(line):
    return hashlib.sha256(line).hexdigest()


def tail(path):
    """(next sequence number, hash of the last line) of an existing file."""
    seq, last = 0, ZERO
    try:
        with open(path, "rb") as f:
            for line in f:
                seq, last = json.loads(line)["seq"], _digest(line.rstrip(b"\n"))
    except FileNotFoundError:
        pass
    return seq + 1, last


def verify(path):
    """None when the chain is whole; otherwise the number of the first line that is wrong (changed, moved or missing before it)."""
    prev, expect = ZERO, 1
    with open(path, "rb") as f:
        for number, raw in enumerate(f, 1):
            try:
                record = json.loads(raw)
            except ValueError:
                return number
            if record.get("seq") != expect or record.get("prev") != prev or not well_formed({k: v for k, v in record.items() if k not in ("at", "seq", "prev")}):
                return number
            prev, expect = _digest(raw.rstrip(b"\n")), expect + 1
    return None


class Appender:
    def __init__(self, path, clock_now):
        # Append-only at the system level: O_APPEND puts every write at the end, whatever the offset asked for.
        self.fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        self.path = path
        self.seq, self.prev = tail(path)
        self.now = clock_now

    def add(self, line):
        """True when the line was well formed and is now on disk; False (and nothing written) otherwise."""
        if len(line) > MAX_LINE:
            return False
        try:
            record = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return False
        if not well_formed(record):
            return False
        out = dict(record, at=clock.iso(self.now()), seq=self.seq, prev=self.prev)
        raw = json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
        os.write(self.fd, raw + b"\n")
        os.fsync(self.fd)
        self.seq, self.prev = self.seq + 1, _digest(raw)
        return True


def asked(line):
    """The content hash of a well-formed question `{"find": "<64 hex>"}`, else None. A question never writes."""
    try:
        record = json.loads(line.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None
    if isinstance(record, dict) and set(record) == {"find"} and _text(record["find"], HEX):
        return record["find"]
    return None


def find(path, content_hash, limit=20):
    """The approvals in the file for one content hash: [{maintainer, submission, workflow, at}], oldest first."""
    found = []
    try:
        with open(path, "rb") as f:
            for raw in f:
                record = json.loads(raw)
                if record.get("kind") == "approval" and record["content_hash"] == content_hash and len(found) < limit:
                    found.append({k: record[k] for k in ("maintainer", "submission", "workflow", "at")})
    except FileNotFoundError:
        pass
    return found


def serve_one(server, appender):
    conn, _ = server.accept()
    with conn:
        conn.settimeout(2)
        try:
            line = conn.makefile("rb").readline(MAX_LINE + 2)
            wanted = asked(line.rstrip(b"\n")) if line.endswith(b"\n") else None
            if wanted:
                conn.sendall(json.dumps({"found": find(appender.path, wanted)}, separators=(",", ":")).encode() + b"\n")
            else:
                conn.sendall(b"ok\n" if line.endswith(b"\n") and appender.add(line.rstrip(b"\n")) else b"refused\n")
        except OSError:
            pass


def listen(path):
    """The local socket: readable and writable by its owner and group only (the web process's group, nobody else)."""
    if os.path.exists(path):
        os.unlink(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    old = os.umask(0o117)
    try:
        server.bind(path)
    finally:
        os.umask(old)
    server.listen(8)
    return server


def main(env=None, now=None):
    import time
    env = os.environ if env is None else env
    if env.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(env["CAIMANDER_LANG"])
    try:
        cfg = config.load_appender(env)
    except config.ConfigError as error:
        print(t(error.key, name=error.name), file=sys.stderr)
        return 2
    appender = Appender(cfg.file, now or time.time)
    server = listen(cfg.socket)
    try:
        while True:
            serve_one(server, appender)
    except KeyboardInterrupt:
        pass
    finally:
        server.close()
        os.unlink(cfg.socket)
    return 0


if __name__ == "__main__":
    sys.exit(main())
