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
import threading
import time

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
    # An approval that no longer stands: its text was changed, it was never saved, the account was blocked, the second scan or the
    # worker's check refused it. Read together with `approval` (SPEC 16.13).
    "revoke": ({"submission": lambda v: _int(v, 10 ** 12), "workflow": lambda v: _text(v, WORKFLOW), "content_hash": lambda v: _text(v, HEX),
                "reason": lambda v: v in REVOKE_REASONS}),
}
REVOKE_REASONS = ("edited", "not_saved", "blocked", "scan_failed", "hash_changed", "closed")


OPTIONAL = {"unblock": {"reason": lambda v: v == "expired"}}      # an unblock by the clock says so; one by an operator has no reason


def well_formed(record):
    """True only for exactly one of the kinds with exactly its fields (and, for an unblock, perhaps its reason), each of its fixed shape."""
    if not isinstance(record, dict) or record.get("kind") not in KINDS:
        return False
    checks = KINDS[record["kind"]]
    extra = OPTIONAL.get(record["kind"], {})
    keys = set(record) - {"kind"}
    return set(checks) <= keys <= set(checks) | set(extra) and all(check(record[name]) for name, check in {**checks, **extra}.items() if name in record)


def _digest(line):
    return hashlib.sha256(line).hexdigest()


BASE = ("at", "seq", "prev", "by")        # what the appender adds to a line; the rest is what the sender said
DEADLINE = 2                              # seconds for one connection, from accept to answer, however slowly it sends
MAX_CONNECTIONS = 16
REPAIR = {"kind": lambda v: v == "repair", "bad_line": lambda v: _int(v, 10 ** 12), "bad_hash": lambda v: _text(v, HEX)}


def _repair_ok(body):
    return set(body) == set(REPAIR) and all(check(body[name]) for name, check in REPAIR.items())


def tail(path):
    """(next sequence number, hash of the last good line, what is left over, how many lines end with a newline). What is left
    over is None, `"newline"` (a whole line that only lacks its newline) or the bytes of a half-written last line."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return 1, ZERO, None, 0
    lines = data.split(b"\n")
    open_end = lines.pop()                                  # b"" when the file ends with a newline
    seq, last, rest = 0, ZERO, None
    for raw in lines:
        try:
            seq, last = json.loads(raw)["seq"], _digest(raw)
        except (ValueError, KeyError, TypeError):
            pass                                            # a line verify() will name; it does not move the chain
    if open_end:
        try:
            seq, last, rest = json.loads(open_end)["seq"], _digest(open_end), "newline"
        except (ValueError, KeyError, TypeError):
            rest = open_end
    return seq + 1, last, rest, len(lines)


def verify(path):
    """None when the chain is whole; otherwise the number of the first line that is wrong (changed, moved or missing before it,
    or cut off). A half-written line the appender found at start-up is allowed only when the next line is its `repair` record."""
    prev, expect, bad, number = ZERO, 1, None, 0
    with open(path, "rb") as f:
        for raw in f:
            number += 1
            if not raw.endswith(b"\n"):
                return number
            line = raw[:-1]
            try:
                record = json.loads(line)
            except ValueError:
                record = None
            if not isinstance(record, dict):
                if bad:
                    return bad[0]
                bad = (number, _digest(line))
                continue
            if bad:
                if record.get("kind") != "repair" or record.get("bad_line") != bad[0] or record.get("bad_hash") != bad[1]:
                    return bad[0]
                bad = None
            body = {k: v for k, v in record.items() if k not in BASE}
            if record.get("seq") != expect or record.get("prev") != prev or not (well_formed(body) or _repair_ok(body)):
                return number
            prev, expect = _digest(line), expect + 1
    return bad[0] if bad else None


def peer_uid(conn):
    """The system user number of the process on the other end of a local socket, or None when the system will not say."""
    import struct
    try:
        if hasattr(socket, "SO_PEERCRED"):                                           # Linux: pid, uid, gid
            return struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))[1]
        return struct.unpack("II", conn.getsockopt(0, 1, 76)[:8])[1]                  # macOS and the BSDs: LOCAL_PEERCRED (xucred)
    except (OSError, struct.error):
        return None


class Appender:
    def __init__(self, path, clock_now, writers=None):
        # Append-only at the system level: O_APPEND puts every write at the end, whatever the offset asked for.
        self.fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        self.path, self.now, self.writers = path, clock_now, writers
        self.lock, self.dirty = threading.Lock(), False
        self._recover()

    def _write_all(self, data):
        """Every byte, or an error: a short write is never taken for a whole one."""
        view, done = memoryview(data), 0
        while done < len(data):
            written = os.write(self.fd, view[done:])
            if written <= 0:
                raise OSError("short write")
            done += written

    def _line(self, body, by=None):
        out = dict(body, at=clock.iso(self.now()), seq=self.seq, prev=self.prev)
        if by is not None:
            out["by"] = by
        raw = json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
        self._write_all(raw + b"\n")
        os.fsync(self.fd)
        self.seq, self.prev = self.seq + 1, _digest(raw)

    def _recover(self):
        """At start (and after a failed write): a last line without its newline gets one; if it is only half a line it is kept
        as a known bad line, named by a `repair` record that carries its hash, and the chain goes on after it."""
        self.seq, self.prev, rest, lines = tail(self.path)
        if rest is not None:
            self._write_all(b"\n")
            if rest != "newline":
                self._line({"kind": "repair", "bad_line": lines + 1, "bad_hash": _digest(rest)})
        self.dirty = False

    def add(self, line, uid=None):
        """True when the line was well formed, came from a user allowed to write that kind, and is now on disk; False (and
        nothing counted as written) otherwise."""
        if len(line) > MAX_LINE:
            return False
        try:
            record = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeDecodeError, RecursionError):
            return False
        if not well_formed(record):
            return False
        if self.writers is not None and (uid is None or uid not in self.writers.get(record["kind"], ())):
            return False
        with self.lock:
            try:
                if self.dirty:
                    self._recover()
                self._line(record, uid)
            except OSError:
                self.dirty = True
                return False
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
    """What the file holds for one content hash: `{"approvals": [newest first, at most `limit`], "total": n, "skipped": bad lines,
    "chain": whether `verify` finds the whole file in order}`. A line that cannot be read is counted and skipped, never an error."""
    found, revoked, total, skipped = [], [], 0, 0
    try:
        with open(path, "rb") as f:
            for raw in f:
                try:
                    record = json.loads(raw)
                    if record.get("kind") == "approval" and record["content_hash"] == content_hash:
                        total += 1
                        found.append({k: record[k] for k in ("maintainer", "submission", "workflow", "at")})
                    elif record.get("kind") == "revoke" and record["content_hash"] == content_hash:
                        revoked.append({k: record[k] for k in ("submission", "workflow", "reason", "at")})
                except (ValueError, KeyError, TypeError, AttributeError):
                    skipped += 1
        chain = verify(path) is None
    except FileNotFoundError:
        chain = True
    return {"approvals": found[::-1][:limit], "total": total, "revokes": revoked[::-1][:limit], "total_revokes": len(revoked), "skipped": skipped, "chain": chain}


def _read_line(conn, deadline):
    """One line (at most MAX_LINE plus its newline) read within the connection's total time; None when there is none."""
    buf = b""
    while b"\n" not in buf and len(buf) <= MAX_LINE:
        left = deadline - time.monotonic()
        if left <= 0:
            raise socket.timeout()
        conn.settimeout(left)
        chunk = conn.recv(512)
        if not chunk:
            break
        buf += chunk
    return buf.split(b"\n", 1)[0] if b"\n" in buf else None


def handle(conn, appender):
    with conn:
        try:
            line = _read_line(conn, time.monotonic() + DEADLINE)
            uid = peer_uid(conn)
            wanted = asked(line) if line is not None else None
            if wanted:
                allowed = appender.writers is None or (uid is not None and uid in appender.writers.get("find", ()))
                conn.sendall(json.dumps(find(appender.path, wanted), separators=(",", ":")).encode() + b"\n" if allowed else b"refused\n")
            else:
                conn.sendall(b"ok\n" if line is not None and appender.add(line, uid) else b"refused\n")
        except Exception:                      # whatever went wrong the other side gets an error and the program goes on
            try:
                conn.sendall(b"error\n")
            except OSError:
                pass


_slots = threading.BoundedSemaphore(MAX_CONNECTIONS)


def serve_one(server, appender):
    """Accepts one connection and serves it in its own thread, so a slow sender holds up nobody else (at most 16 at once)."""
    conn, _ = server.accept()
    if not _slots.acquire(blocking=False):
        conn.close()
        return

    def run():
        try:
            handle(conn, appender)
        finally:
            _slots.release()
    threading.Thread(target=run, daemon=True).start()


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
    env = os.environ if env is None else env
    if env.get("CAIMANDER_LANG") in i18n.LANGS:
        i18n.set_lang(env["CAIMANDER_LANG"])
    try:
        cfg = config.load_appender(env)
    except config.ConfigError as error:
        print(t(error.key, name=error.name), file=sys.stderr)
        return 2
    appender = Appender(cfg.file, now or time.time, cfg.writers)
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
