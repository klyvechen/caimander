"""<agent>.usage.<YYYY-MM>.jsonl files (SPEC section 9)."""
import io
import os
import re

from .. import spec
from .common import Event, key, new_lines, open_regular

MAX_BYTES = 4 * 1024 * 1024
FILE = re.compile(r"([a-z0-9][a-z0-9._-]{0,63})\.usage\.\d{4}-(0[1-9]|1[0-2])\.jsonl")


def scan(dirs, files, now):
    """files: per-file memo, which also keeps the invalid line count and the truncated flag."""
    for directory in dirs:
        try:
            names = sorted(os.listdir(directory))
        except OSError:
            continue
        for name in names:
            match = FILE.fullmatch(name)
            if not match:
                continue
            path = os.path.join(directory, name)
            f = open_regular(path)
            if f is None:
                continue
            with f:
                yield from _file(f, files.setdefault("r" + key(path), {}), match.group(1), key(path), now)


def _file(f, memo, agent, file_key, now):
    head = f.read(MAX_BYTES)  # never more than this, however long a line is
    truncated = os.fstat(f.fileno()).st_size > MAX_BYTES
    view = _Capped(head, f.fileno())
    for offset, line in new_lines(view, memo):
        if not line.strip():
            continue
        record = spec.parse_record(line.rstrip(b"\r\n"), now)
        if record is None:
            memo["bad"] = memo.get("bad", 0) + 1
            continue
        # req drops retries; a line without one is identified by where it is.
        record_id = "r:%s:%s" % (agent, record.pop("req") or "%s@%d" % (file_key, offset))
        yield Event(id=record_id, source="records", agent=agent, **record)
    memo["truncated"] = truncated


class _Capped:
    """The first MAX_BYTES of a file, in the shape new_lines reads."""

    def __init__(self, data, fd):
        # split on \n only: a lone \r must not swallow the lines after it
        self.lines, self.fd, self.at = io.BytesIO(data).readlines(), fd, 0

    def fileno(self):
        return self.fd

    def seek(self, offset):
        self.at = offset

    def __iter__(self):
        position = 0
        for line in self.lines:
            if position >= self.at:
                yield line
            position += len(line)
