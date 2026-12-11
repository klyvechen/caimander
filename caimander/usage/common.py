"""Shared by the usage readers: the event they produce and incremental line reading."""
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timedelta, timezone
from typing import NamedTuple, Optional

MAX_TOKENS = 10 ** 9
BRANCH = re.compile(r"[A-Za-z0-9._/-]{1,200}")
MODEL = re.compile(r"[A-Za-z0-9_.:/-]{1,64}")
ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}")  # response ids look like "msg_..."


class Event(NamedTuple):
    id: str            # same id again replaces the earlier numbers
    source: str        # "claude" | "codex" | "records"
    when: datetime
    agent: str
    model: str
    input: int
    output: int
    cache_write: int
    cache_read: int
    cwd: str = ""      # only to find the project; never stored
    branch: str = ""
    task: Optional[str] = None
    legacy_id: Optional[str] = None


def number(value):
    return value if type(value) is int and 0 <= value <= MAX_TOKENS else 0


def timestamp(value):
    """A log timestamp ("...Z"), or None."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        # a time far in the future (9999-12-31) would break the weekly sums
        ok = parsed.tzinfo and parsed.year >= 2000 and parsed <= datetime.now(timezone.utc) + timedelta(minutes=5)
        return parsed if ok else None
    except (AttributeError, ValueError):
        return None


def save_json(path, value):
    """Atomic, readable by the user only."""
    temp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(value, f, separators=(",", ":"))
    os.replace(temp, path)


def key(path):
    """Paths carry project directory names, so the cache only holds their hash."""
    return hashlib.sha256(os.fsencode(path)).hexdigest()[:16]


def open_regular(path):
    """A binary file object, or None for anything but a readable regular file."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError:
        return None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None
    return os.fdopen(fd, "rb")


def new_lines(f, memo):
    """Yield (offset, line) for complete lines added since last time; memo keeps the position."""
    info = os.fstat(f.fileno())
    if memo.get("ino") != info.st_ino or info.st_size < memo.get("off", 0):
        memo.clear()
    memo["ino"] = info.st_ino
    offset = memo.get("off", 0)
    f.seek(offset)
    for line in f:
        if not line.endswith(b"\n"):
            break  # still being written
        yield offset, line
        offset += len(line)
        memo["off"] = offset
