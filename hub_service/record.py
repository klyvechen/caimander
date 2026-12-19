"""The web process's only way to the off-machine record: one line over a local socket to the appender (SPEC 16.13). It can
add a line; it cannot read, change or remove one. If the appender does not answer, the action is not done (fail closed)."""
import json
import socket


class Unavailable(Exception):
    """The appender did not take the line. Carries no text."""


def find(path, content_hash, timeout=2):
    """The approvals the off-machine record holds for one content hash (a list, empty when there is none). Asked of the
    appender, which reads its own file: the database is never consulted. Unavailable when it does not answer."""
    if not path:
        raise Unavailable()
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(timeout)
            sock.connect(path)
            sock.sendall(json.dumps({"find": content_hash}).encode() + b"\n")
            answer = json.loads(sock.makefile("rb").readline(65536))
        found = answer["found"]
    except (OSError, ValueError, KeyError, TypeError):
        raise Unavailable()
    if not isinstance(found, list):
        raise Unavailable()
    return found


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
