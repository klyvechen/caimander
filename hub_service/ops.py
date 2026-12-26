"""Operations of the hub service (SPEC 16.21): the backup, the restore, and the checks that run on the deployed host.

    python3 -m hub_service.ops backup  <db> (--dir <target> | --put-cmd "...") (--encrypt-cmd "..." | --no-encrypt) [--heartbeat-cmd "..."]
    python3 -m hub_service.ops restore <backup file> <scratch dir> [--decrypt-cmd "..."] [--counts <file>]
    python3 -m hub_service.ops ports <host> [--allow 443]
    python3 -m hub_service.ops check <public url> [--admin-host name] [--proxy-header name]
    python3 -m hub_service.ops approvals <db> <record file>
    python3 -m hub_service.ops ship <record file> --state <file> --put-cmd "..." [--notify-cmd "..."] [--heartbeat-cmd "..."]
    python3 -m hub_service.ops record-verify <folder of batches> [--against <record file>] [--out <file>]
    python3 -m hub_service.ops alerts <path> <min free MiB> <health url> --notify-cmd "..."

Standard library only. **This module has no delete and no overwrite**: the backup target takes a new name or refuses, so a host that
is taken over cannot use the backup's own credential to destroy the copies (a test reads this file for the words that remove).
Encryption is a command the owner chooses (a public-key tool such as `age -r <recipient>`, so the host holds only the public key and
can write but not read its backups); nothing secret is in this repository."""
import argparse
import concurrent.futures
import datetime
import hashlib
import json
import os
import shlex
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

    def put(self, name, data, sha256=None):
        """With `sha256` (the record's batches): a file of that name that holds exactly these bytes is a success, so a delivery whose answer was
        lost can be repeated; a file of that name with other bytes is still `backup_exists`."""
        try:
            fd = os.open(os.path.join(self.path, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
        except FileExistsError:
            if sha256:
                with open(os.path.join(self.path, name), "rb") as f:
                    if hashlib.sha256(f.read()).hexdigest() == sha256:
                        return
            raise OpsError("backup_exists")
        with os.fdopen(fd, "wb") as f:
            f.write(data)


class CommandTarget:
    """A command that reads the file from its standard input and gets the name as its last argument (for example an `ssh` or `rclone` call
    whose credential on the other side can only add files)."""
    def __init__(self, command):
        self.command = list(command)

    def put(self, name, data, sha256=None):
        """The command gets the sha256 of the bytes in `HUB_PUT_SHA256`: for the record's batches it must succeed when an object of that name
        with that sha256 is already there, and fail when the name is taken by other bytes (deploy/hub/ship-put.sh does it)."""
        env = dict(os.environ, HUB_PUT_SHA256=sha256 or hashlib.sha256(data).hexdigest())
        done = subprocess.run(self.command + [name], input=data, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
        if done.returncode != 0:
            raise OpsError("backup_not_delivered")


def _pipe(command, data, code):
    done = subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if done.returncode != 0:
        raise OpsError(code)
    return done.stdout


def backup(db_path, target, encrypt=None, now=None, plain=False, heartbeat=None):
    """One consistent copy (SQLite's own online backup, safe while the service runs), encrypted by the command, handed to the target with a
    new name, with the row counts beside it. **Without an encryption command it refuses** (`not_encrypted`): a plain copy leaves only when the
    caller says `plain=True` (the command line's `--no-encrypt`). The heartbeat command runs only after both files were delivered.
    Returns the name."""
    if not encrypt and not plain:
        raise OpsError("not_encrypted")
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
    if heartbeat and subprocess.run(list(heartbeat), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        raise OpsError("heartbeat_failed")
    return name


# ---- restore ----------------------------------------------------------------------------------------------------------------

def restore(blob_path, scratch, decrypt=None, counts=None):
    """Puts a backup in `scratch/hub.db` (mode 0600, the folder 0700), brings its tables up to date, **deletes every session and sign-in
    attempt**, checks its integrity, and returns (path, counts, differences against the counts file of the backup). A scratch folder that
    already holds a database (or the `-wal` and `-shm` files of one: SQLite could apply an old log) is refused (`scratch_in_use`), and a file that
    is not a database is `not_a_database`; what was written then is removed, so no plain copy stays behind."""
    with open(blob_path, "rb") as f:
        data = f.read()
    if decrypt:
        data = _pipe(decrypt, data, "decrypt_failed")
    os.makedirs(scratch, mode=0o700, exist_ok=True)
    path = os.path.join(scratch, "hub.db")
    if any(os.path.exists(path + suffix) for suffix in ("", "-wal", "-shm")):
        raise OpsError("scratch_in_use")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    try:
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
    except sqlite3.DatabaseError as error:
        _discard(path)
        raise OpsError("not_a_database") from error
    except OpsError:
        _discard(path)
        raise
    differences = []
    if counts:
        with open(counts, encoding="utf-8") as f:
            wanted = json.load(f)
        for table, n in wanted.items():
            expected = 0 if table in KEEP_EMPTY else n
            if found.get(table) != expected:
                differences.append((table, expected, found.get(table)))
    return path, found, differences


def _discard(path):
    for suffix in ("", "-wal", "-shm"):
        try:
            os.unlink(path + suffix)
        except FileNotFoundError:
            pass


def check_approvals(db_path, record_path):
    """After a restore and before the worker starts: every submission that is `approved` or `pr_open` must have, in the off-machine record, an
    approval of the same content hash that no later `revoke` took back, and its stored text must hash to that value. Returns the ids that fail
    (an old or a made-up backup shows here; the row counts only catch damage in transit). Raises `chain_broken` if the record's own chain is not
    whole. **A record whose tail was cut off still has a whole chain**: compare its last `seq` with the off-machine copy's first (runbook section 8,
    step 4), or this check proves little."""
    from . import appender
    if appender.verify(record_path) is not None:
        raise OpsError("chain_broken")
    standing = {}
    with open(record_path, "rb") as f:
        for raw in f:
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict) and line.get("kind") in ("approval", "revoke") and isinstance(line.get("content_hash"), str):
                standing[line["content_hash"]] = line["kind"] == "approval"
    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    try:
        rows = conn.execute("SELECT id, content_hash, workflow FROM submissions WHERE state IN ('approved', 'pr_open') ORDER BY id").fetchall()
    finally:
        conn.close()
    # the hash is also worked out again from the stored text: a row whose text differs from the approved one but whose hash column was copied
    # from a real approval does not pass
    return [i for i, h, text in rows if not standing.get(h) or hashlib.sha256(bytes(text)).hexdigest() != h]


# ---- the record leaves the machine -------------------------------------------------------------------------------------------

def _whole_lines(path):
    """The lines of the record that end with a newline (a last half line is not sent: the appender repairs it at its next start)."""
    with open(path, "rb") as f:
        data = f.read()
    lines = data.split(b"\n")
    lines.pop()                                              # what follows the last newline: b"" or a half line
    return lines


def _seq_of(raw):
    try:
        seq = json.loads(raw).get("seq")
    except (ValueError, AttributeError):
        return None
    return seq if isinstance(seq, int) and not isinstance(seq, bool) else None


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


HEX64 = __import__("re").compile(r"[0-9a-f]{64}")


def _read_state(path, first_run=False):
    """The shipper's state: lines sent, the hash of the last one, `pending_last` (the last line of a batch that was started and not written down),
    and when a run began to fail. **A state file that is missing is an error** (`state_missing`) unless `first_run` says this is the first
    run: a lost state read as "nothing sent" would send the record again from line 1 under other names and the far side would never join up.
    A file that cannot be read or does not make sense is `state_unreadable`."""
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except FileNotFoundError:
        if not first_run:
            raise OpsError("state_missing")
        state = {}
    except (OSError, ValueError):
        raise OpsError("state_unreadable")
    merged = {"lines": 0, "hash": "0" * 64, "pending_last": None, "failing_since": None, "alerted_at": None}
    if not isinstance(state, dict):
        raise OpsError("state_unreadable")
    merged.update(state)
    if (not isinstance(merged["lines"], int) or isinstance(merged["lines"], bool) or merged["lines"] < 0 or not isinstance(merged["hash"], str)
            or not HEX64.fullmatch(merged["hash"]) or (merged["pending_last"] is not None and not isinstance(merged["pending_last"], int))):
        raise OpsError("state_unreadable")
    return merged


def _write_state(path, state):
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _stop(state_path, now, notify, code, every):
    """A condition that needs a person (a record that was cut or changed, a state file that is lost or broken): the owner is told **at once**
    (and again after `every` seconds; a little file beside the state remembers when, since the state itself may be the broken thing), then
    `OpsError(code)` is raised and nothing is sent."""
    marker = state_path + ".stopped"
    last = None
    try:
        with open(marker, encoding="utf-8") as f:
            last = float(f.read())
    except (OSError, ValueError):
        pass
    if last is not None and last > now:
        last = None                                          # a time in the future is not to be believed
    if notify and (last is None or now - last >= every):
        try:
            with open(marker, "w", encoding="utf-8") as f:
                f.write(repr(now))
        except OSError:
            pass
        try:
            _notify(notify, "the record shipper stopped and nothing is being sent: %s" % code)
        except OpsError:
            pass                                             # the unit fails with `code` anyway
    raise OpsError(code)


def ship(record_path, state_path, target, now=None, notify=None, alert_after=600, alert_every=1800, heartbeat=None, limit=2000, first_run=False):
    """Sends the lines of the record that were not sent yet, as one batch, to a target that only adds. A batch is two objects:
    `record-<first line>-<last line>.jsonl` (the lines as they are) and its `.meta.json` (the line numbers, the first and last `seq`, the number
    of lines, the sha256 of the batch, **the hash of the previous batch's last line** and the hash of this batch's last line), so whoever
    holds the far side can check that the batches follow each other.

    **The end of a batch is written to the state file before anything is sent** (`pending_last`), and a repeat after a failure or a crash uses the
    same end even if the record has grown since, so it sends the same names with the same bytes (a repeat of a delivery whose answer was lost
    counts as delivered) and never a second batch that overlaps the first. The line count and last hash move on only after both objects were
    delivered. If the state file is missing the run stops (`state_missing`) unless `first_run` is given.

    The record file is read only: if it is shorter than what was sent, or the last line sent is another line now, it was changed under us
    (`record_changed`): the owner is told at once and nothing is sent. So it is for a state file that is lost or broken. A delivery that fails is
    remembered; after `alert_after` seconds of failing in a row the notify command runs (and again every `alert_every` seconds) and
    `OpsError("ship_failed")` is raised. The heartbeat runs after every successful run, also when there was nothing new, so a dead timer is a
    missing ping. Returns the number of lines sent."""
    now = now if now is not None else datetime.datetime.utcnow().timestamp()
    try:
        state = _read_state(state_path, first_run)
    except OpsError as error:
        _stop(state_path, now, notify, error.code, alert_every)
    try:
        lines = _whole_lines(record_path)
    except OSError as error:
        _fail(state_path, state, now, notify, alert_after, alert_every)
        raise OpsError("ship_failed") from error
    start, pending = state["lines"], state["pending_last"]
    if start > len(lines) or (start and _digest(lines[start - 1]) != state["hash"]) or (pending is not None and not start < pending <= len(lines)):
        _stop(state_path, now, notify, "record_changed", alert_every)   # shorter than what was sent, or the last sent line is another line now
    end = pending if pending is not None else min(len(lines), start + limit)
    fresh = lines[start:end]
    try:
        if fresh:
            if pending is None:
                state["pending_last"] = end
                _write_state(state_path, state)
            first, last = start + 1, end
            data = b"".join(raw + b"\n" for raw in fresh)
            seqs = [n for n in map(_seq_of, fresh) if n is not None]
            meta = {"first_line": first, "last_line": last, "lines": len(fresh), "first_seq": seqs[0] if seqs else None,
                    "last_seq": seqs[-1] if seqs else None, "sha256": _digest(data), "prev_last_hash": state["hash"], "last_hash": _digest(fresh[-1])}
            stem = "record-%010d-%010d" % (first, last)
            meta_bytes = json.dumps(meta, sort_keys=True).encode()
            target.put(stem + ".jsonl", data, _digest(data))
            target.put(stem + ".meta.json", meta_bytes, _digest(meta_bytes))
            state.update(lines=last, hash=meta["last_hash"], pending_last=None)
        state.update(failing_since=None, alerted_at=None)
        _write_state(state_path, state)
    except (OpsError, OSError) as error:
        _fail(state_path, state, now, notify, alert_after, alert_every)
        raise OpsError("ship_failed") from error
    try:
        os.unlink(state_path + ".stopped")
    except OSError:
        pass
    if heartbeat and subprocess.run(list(heartbeat), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        raise OpsError("heartbeat_failed")                  # the batch is delivered and written down: only the ping failed
    return len(fresh)


def _fail(state_path, state, now, notify, alert_after, alert_every):
    """Remembers that a run failed; tells the owner once it has gone on for `alert_after` seconds, and again every `alert_every`. Times in the
    state that lie in the future are not believed (whoever can write the state could push the alert out of reach with them)."""
    if state["failing_since"] is not None and state["failing_since"] > now:
        state["failing_since"] = None
    if state["alerted_at"] is not None and state["alerted_at"] > now:
        state["alerted_at"] = None
    state["failing_since"] = state["failing_since"] if state["failing_since"] is not None else now
    due = now - state["failing_since"] >= alert_after and (state["alerted_at"] is None or now - state["alerted_at"] >= alert_every)
    if due and notify:
        state["alerted_at"] = now
    try:
        _write_state(state_path, state)
    except OSError:
        pass                                                 # a state that cannot be written must not stop the alert
    if due and notify:
        _notify(notify, "the record has not left the machine for %d minutes" % ((now - state["failing_since"]) // 60))


def verify_batches(folder, out=None):
    """Joins the batches of a folder (as fetched from the far side) in order and checks them: the first starts at line 1, every batch follows the one
    before it (no gap, no overlap, `prev_last_hash` equal to that batch's last hash), each file has the sha256, the number of lines and the last
    hash its meta says, and the whole is a whole chain that begins at `seq` 1 with no number missing (`appender.verify`). Returns
    (the last `seq`, the hash of the last line, the number of lines); writes the joined record to `out` if one is given."""
    from . import appender
    metas = sorted(n for n in os.listdir(folder) if n.startswith("record-") and n.endswith(".meta.json"))
    if not metas:
        raise OpsError("no_batches")
    joined, expect, previous = [], 1, "0" * 64
    for name in metas:
        stem = name[:-len(".meta.json")]
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                meta = json.load(f)
            with open(os.path.join(folder, stem + ".jsonl"), "rb") as f:
                data = f.read()
        except (OSError, ValueError):
            raise OpsError("batch_missing")
        lines = data.split(b"\n")
        if lines.pop() != b"" or not lines:
            raise OpsError("batch_changed")
        if meta.get("first_line") != expect or meta.get("last_line") != expect + len(lines) - 1 or meta.get("lines") != len(lines):
            raise OpsError("batch_gap")
        if meta.get("sha256") != _digest(data) or meta.get("last_hash") != _digest(lines[-1]):
            raise OpsError("batch_changed")
        if meta.get("prev_last_hash") != previous:
            raise OpsError("batch_link")
        joined.append(data)
        expect, previous = meta["last_line"] + 1, meta["last_hash"]
    with tempfile.TemporaryDirectory() as tmp:
        path = out or os.path.join(tmp, "record.log")
        with open(path, "wb") as f:
            f.write(b"".join(joined))
        if appender.verify(path) is not None:
            raise OpsError("chain_broken")
        last_seq = max((n for n in map(_seq_of, b"".join(joined).split(b"\n")) if n is not None), default=0)
    return last_seq, previous, expect - 1


def compare_with_record(folder, record_path):
    """(whether the far side is a prefix of the appender's file, how many lines the far side is behind). The far side may be behind by what was
    written since the last delivery (wait a minute and ask again); it must never be ahead of the file or hold another line than the file does.
    **Every line of the far side is compared with the file's**, not only the last: a line of the file that was changed in the middle shows."""
    with tempfile.TemporaryDirectory() as tmp:
        joined_path = os.path.join(tmp, "far.log")
        verify_batches(folder, joined_path)
        with open(joined_path, "rb") as f:
            far = f.read().split(b"\n")[:-1]
    lines = _whole_lines(record_path)
    if len(far) > len(lines) or far != lines[:len(far)]:
        return False, 0
    return True, len(lines) - len(far)


# ---- checks on the deployed host --------------------------------------------------------------------------------------------

def open_ports(host, ports, timeout=0.5, workers=200):
    """The open TCP ports of one address, IPv4 or IPv6 (whichever `host` is or resolves to first): scan the IPv6 address on its own."""
    family = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)[0][0]

    def probe(port):
        with socket.socket(family) as s:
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
    answers 429 before the end. (It uses up this machine's allowance for ten minutes.) The header **must be the one the service believes**
    (`HUB_PROXY_HEADER`): a check with another name proves nothing, so a missing name fails. If the very first start is already refused the
    result says nothing (the allowance was spent before), so that fails too."""
    if not header:
        return False, "no proxy header name"
    answers = [get(base + "/auth/github", {header: "198.51.100.%d" % n})[0] for n in range(1, tries + 1)]
    if answers[0] == 429:
        return False, "already limited at the first try: wait ten minutes and run it again"
    return 429 in answers, answers[-1]


def check_admin_unreachable(base, admin_host, identity_header, get=fetch, local="http://127.0.0.1:8080"):
    """Two requests that must both be refused. (1) At the public address, with only a forged identity header (a different `Host` is stopped at
    Cloudflare's edge long before the proxy, so it would say nothing): **the web process** must answer `404 not_found`. (2) At `local` (the proxy
    on the VM itself: run the check there), with the admin name in `Host` and the forged identity: the proxy has no server of that name, so a
    plain 404. Any other answer is a failure: a 403 or 401 may come from the admin program itself (reachable, only the identity was wrong).
    A local address that does not answer is a failure too."""
    try:
        answers = [get(base + "/admin/state", {identity_header: "demo-op"}), get(local + "/admin/state", {"Host": admin_host, identity_header: "demo-op"})]
    except OSError as error:
        return False, [str(error)]
    return (b"not_found" in answers[0][2] and all(status == 404 for status, _, _ in answers)), [status for status, _, _ in answers]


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
    """The addresses (host, port) that are **not** cut off: from inside the hub's VM the list must be empty (the home network, the host, a
    neighbour service, a tailnet host). Only a dropped packet counts as cut off: a time-out, or `EPERM` (which a local firewall's output drop
    gives). A refusal means a machine answered (a port that only listens on the tailnet refuses on its ordinary address), so it is listed too."""
    reached = []
    for host, port in targets:
        try:
            socket.create_connection((host, port), timeout).close()
        except (socket.timeout, PermissionError):
            continue
        except OSError:
            pass
        reached.append((host, port))
    return not reached, reached


def _notify(notify, message):
    """Runs the owner's notify command with the message last. A command that fails is an error (`notify_failed`): an alert that cannot be sent
    must not look like a quiet night."""
    if subprocess.run(list(notify) + [message], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode != 0:
        raise OpsError("notify_failed")


def disk_alert(path, min_free_mib, notify):
    """Runs `notify` (a command) when the free space under `path` is under the threshold. Returns whether it did."""
    free = shutil.disk_usage(path).free // (1024 * 1024)
    if free < min_free_mib:
        _notify(notify, "disk low: %d MiB free under the threshold of %d" % (free, min_free_mib))
        return True
    return False


def uptime_alert(url, notify, get=fetch):
    try:
        status = get(url)[0]
    except OSError:
        status = 0
    if status != 200:
        _notify(notify, "hub not answering: status %d" % status)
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
    ("HUB_APP_KEY_FILE", "the App's key file", "make a new one in the App, replace the file (no pass phrase), restart the worker, delete the old one on GitHub"),
    ("HUB_ADDRESS_KEY", "web.env and worker.env", "change both, restart both (the day's address hashes and limit counters reset; every open page's CSRF token stops working: reload the page)"),
    ("HUB_BACKUP_ENCRYPT", "backup.env", "make a new pair, change the public half, keep the old private half for the old backups"),
    ("the backup's write credential", "the backup target", "make a new add-only credential, change HUB_BACKUP_PUT, revoke the old one; try that it can still not delete or overwrite"),
    ("the record's write credential", "the off-machine record target", "make a new add-only credential, change the shipping job's settings, revoke the old one; try an append and a delete"),
    ("HUB_HEARTBEAT and HUB_NOTIFY tokens", "backup.env", "make new ones at the service, change the file, send a test ping and a test message"),
    ("the tailnet's node key and auth keys", "the VM's tailscale", "expire the node key, log in again with a new one with the VM's tag, check the access rules still allow only the owner's devices"),
    ("operator SSH keys", "the operator's authorized_keys file", "add the new public key, test a login, remove the old one"),
    ("HUB_ADMIN_OPERATORS", "admin.env", "edit the list, restart the admin program"),
    ("HUB_APPENDER_WRITERS", "appender.env", "edit the list, restart the appender, then the others"),
    ("tunnel credentials", "/etc/cloudflared/", "make a new Tunnel token, replace it, restart cloudflared"),
    ("the bot account's password and token", "the bot's owner", "reset them, then follow the runbook's section on a taken-over bot account"),
)


def _cmd(text):
    """A command given as ONE text (`--encrypt-cmd "age -r <recipient>"`), split like a shell would: a command with its own dashes is one
    argument of ours, not many."""
    parts = shlex.split(text)
    if not parts:
        raise argparse.ArgumentTypeError("an empty command")
    return parts


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m hub_service.ops")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup")
    b.add_argument("db")
    b.add_argument("--dir", help="a directory that takes each file once")
    b.add_argument("--put-cmd", type=_cmd, help="a command that reads the file on standard input and takes the name as its last argument")
    b.add_argument("--encrypt-cmd", type=_cmd)
    b.add_argument("--no-encrypt", action="store_true", help="send the copy as it is (never for the real hub)")
    b.add_argument("--heartbeat-cmd", type=_cmd, help="run only after both files were delivered")
    r = sub.add_parser("restore")
    r.add_argument("backup")
    r.add_argument("scratch")
    r.add_argument("--decrypt-cmd", type=_cmd)
    r.add_argument("--counts")
    sh = sub.add_parser("ship")
    sh.add_argument("record")
    sh.add_argument("--state", required=True, help="the file that remembers how many lines were sent (the shipper's own, not the record's)")
    sh.add_argument("--put-cmd", type=_cmd, required=True, help="reads the file on standard input, the name last; see deploy/hub/ship-put.sh")
    sh.add_argument("--notify-cmd", type=_cmd)
    sh.add_argument("--heartbeat-cmd", type=_cmd)
    sh.add_argument("--alert-after", type=int, default=600, help="seconds of failing in a row before the owner is told")
    sh.add_argument("--first-run", action="store_true", help="only the very first run: there is no state file yet (a state file that is missing later stops the shipper)")
    rv = sub.add_parser("record-verify")
    rv.add_argument("folder")
    rv.add_argument("--against", help="the appender's own record file: the far side must be a prefix of it")
    rv.add_argument("--max-behind", type=int, default=0, help="how many lines the far side may be behind (a minute's worth)")
    rv.add_argument("--out", help="write the joined record here (to rebuild the appender's file)")
    rv.add_argument("--resume-state", help="write a shipper state file that continues after the last batch (when the shipper's own state was lost)")
    a = sub.add_parser("approvals")
    a.add_argument("db")
    a.add_argument("record")
    p = sub.add_parser("ports")
    p.add_argument("host")
    p.add_argument("--range", default="1-65535")
    p.add_argument("--allow", type=int, nargs="*", default=[443])
    c = sub.add_parser("check")
    c.add_argument("url")
    c.add_argument("--proxy-header", default=os.environ.get("HUB_PROXY_HEADER", ""), help="the header the service believes (HUB_PROXY_HEADER); required")
    c.add_argument("--admin-host")
    c.add_argument("--admin-header", default="Tailscale-User-Login", help="HUB_ADMIN_HEADER")
    c.add_argument("--local-url", default="http://127.0.0.1:8080", help="the proxy as seen from the VM (the admin check's second request)")
    d = sub.add_parser("alerts")
    d.add_argument("path")
    d.add_argument("min_free_mib", type=int)
    d.add_argument("url")
    d.add_argument("--notify-cmd", type=_cmd, required=True)
    sub.add_parser("rotation")
    args = parser.parse_args(argv)
    try:
        if args.command == "backup":
            if bool(args.dir) == bool(args.put_cmd):
                raise OpsError("one_target")
            target = DirTarget(args.dir) if args.dir else CommandTarget(args.put_cmd)
            print(backup(args.db, target, args.encrypt_cmd, plain=args.no_encrypt, heartbeat=args.heartbeat_cmd))
        elif args.command == "restore":
            path, counts, differences = restore(args.backup, args.scratch, args.decrypt_cmd, args.counts)
            print(path)
            for table, expected, found in differences:
                print("DIFFERENT %s expected %s found %s" % (table, expected, found), file=sys.stderr)
            return 1 if differences else 0
        elif args.command == "ship":
            sent = ship(args.record, args.state, CommandTarget(args.put_cmd), notify=args.notify_cmd, alert_after=args.alert_after, heartbeat=args.heartbeat_cmd,
                        first_run=args.first_run)
            print("sent %d lines" % sent)
        elif args.command == "record-verify":
            last_seq, last_hash, count = verify_batches(args.folder, args.out)
            print("last_seq=%d last_hash=%s lines=%d" % (last_seq, last_hash, count))
            if args.resume_state:
                _write_state(args.resume_state, {"lines": count, "hash": last_hash, "pending_last": None, "failing_since": None, "alerted_at": None})
            if args.against:
                prefix, behind = compare_with_record(args.folder, args.against)
                if not prefix:
                    print("the far side is not a prefix of the record file: the file was cut or changed, or the far side is ahead", file=sys.stderr)
                    return 1
                print("behind=%d" % behind)
                return 1 if behind > args.max_behind else 0
        elif args.command == "approvals":
            missing = check_approvals(args.db, args.record)
            if missing:
                print("no standing approval in the record for submissions: %s" % ", ".join(map(str, missing)), file=sys.stderr)
            return 1 if missing else 0
        elif args.command == "ports":
            ok, extra = check_ports(args.host, _ports(args.range), tuple(args.allow))
            print("open and not allowed: %s" % extra if extra else "only the allowed ports are open (this scanned one address; scan the IPv6 one too)")
            return 0 if ok else 1
        elif args.command == "check":
            if not args.proxy_header:
                raise OpsError("proxy_header_required")
            results = [("hsts", check_hsts(args.url)), ("forged proxy header ignored", check_forged_proxy_header(args.url, args.proxy_header)),
                       ("sqlite", check_sqlite())]
            if args.admin_host:
                results.append(("admin unreachable", check_admin_unreachable(args.url, args.admin_host, args.admin_header, local=args.local_url)))
            for name, (ok, detail) in results:
                print("%s %s (%s)" % ("PASS" if ok else "FAIL", name, detail))
            return 0 if all(ok for _, (ok, _) in results) else 1
        elif args.command == "rotation":
            for name, where, how in ROTATION:
                print("%s (%s): %s" % (name, where, how))
        elif args.command == "alerts":
            fired = [disk_alert(args.path, args.min_free_mib, args.notify_cmd), uptime_alert(args.url, args.notify_cmd)]
            return 1 if any(fired) else 0
    except OpsError as error:
        print(error.code, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
