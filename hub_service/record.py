"""The web process's only way to the off-machine record: one line over a local socket to the appender (SPEC 16.13). It can
add a line; it cannot read, change or remove one. If the appender does not answer, the action is not done (fail closed)."""
import json
import socket


class Unavailable(Exception):
    """The appender did not take the line. Carries no text."""


def find(path, content_hash, timeout=2):
    """What the off-machine record holds for one content hash: {"approvals": newest first (at most 20), "total", "revokes" (the same for the lines that take an approval back), "total_revokes", "skipped" (lines
    it could not read), "chain" (the file is whole)}. Asked of the appender, which reads its own file: the database is never
    consulted. Unavailable when it does not answer or answers with anything else."""
    if not path:
        raise Unavailable()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(path)
            sock.sendall(json.dumps({"find": content_hash}).encode() + b"\n")
            answer = json.loads(sock.makefile("rb").readline(65536))
        ok = (isinstance(answer, dict) and set(answer) == {"approvals", "total", "revokes", "total_revokes", "skipped", "chain"} and isinstance(answer["approvals"], list)
              and isinstance(answer["revokes"], list) and type(answer["total"]) is int and type(answer["total_revokes"]) is int
              and type(answer["skipped"]) is int and type(answer["chain"]) is bool)
    except (OSError, ValueError, TypeError):
        raise Unavailable()
    if not ok:
        raise Unavailable()
    return answer


def send(path, record, timeout=2):
    if not path:
        raise Unavailable()
    line = json.dumps(record, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(path)
            sock.sendall(line)
            answer = sock.makefile("rb").readline(16)
    except (OSError, ValueError):
        raise Unavailable()
    if answer != b"ok\n":
        raise Unavailable()
