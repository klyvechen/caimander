"""Token totals from other machines: "caimander usage --json" over ssh, summed rows only.

Each machine's last good answer is kept whole and replaced whole, so nothing is counted twice.
"""
import json
import os
import threading
import time
from datetime import date, datetime, timedelta

from ..i18n import day, t
from ..sources import command
from ..sources.base import Unavailable
from ..sources.ssh import remote_path, ssh_args
from ..spec import NAME
from .common import MODEL, save_json

MAX_OUTPUT = 8 * 1024 * 1024
MAX_ROWS = 50000
MAX_COUNT = 10 ** 15  # sums, so far above the limit for one response
TIMEOUT = 60          # the first scan over there reads weeks of logs
REFRESH = 300
COUNTS = ("input", "output", "cache_write", "cache_read")

_lock = threading.Lock()
_tried = {}  # machine -> time of the last attempt
_threads = {}


def validate(doc):
    """The same distrust as for a status file. Anything off rejects the whole answer."""
    try:
        rows = doc["rows"]
        if not isinstance(rows, list) or len(rows) > MAX_ROWS:
            raise Unavailable()
        out = {"rows": [], "invalid_lines": _count(doc["invalid_lines"]),
               "truncated_files": _count(doc["truncated_files"])}
        for row in rows:
            clean = {"date": date.fromisoformat(row["date"]).isoformat(),
                     "agent": _match(NAME, row["agent"]), "model": _match(MODEL, row["model"])}
            for field in ("project", "feature"):
                clean[field] = None if row[field] is None else _match(NAME, row[field])
            for field in COUNTS:
                clean[field] = _count(row[field])
            out["rows"].append(clean)  # nothing else is kept; the machine name is ours
        return out
    except (KeyError, TypeError, ValueError):
        raise Unavailable()


def _match(pattern, value):
    if not pattern.fullmatch(value):  # TypeError for non-strings
        raise ValueError()
    return value


def _count(value):
    if type(value) is not int or not 0 <= value <= MAX_COUNT:
        raise ValueError()
    return value


def fetch(host, program="caimander"):
    out = command.run(ssh_args(host, "%s usage --json" % remote_path(program)), limit=MAX_OUTPUT, timeout=TIMEOUT)
    try:
        return validate(json.loads(out.decode("ascii")))
    except (ValueError, RecursionError):
        raise Unavailable()


def _path(cache, machine):
    return os.path.join(cache, "remote-%s.json" % machine)  # machine passed the name rule


def load(cache, machine):
    """(answer, time it was fetched), or (None, None)."""
    try:
        with open(_path(cache, machine), encoding="utf-8") as f:
            stored = json.load(f)
        return validate(stored), datetime.fromisoformat(stored["at"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError, Unavailable):
        return None, None


def _one(cache, remote):
    try:
        answer = fetch(remote.host, remote.caimander_bin)
        os.makedirs(cache, mode=0o700, exist_ok=True)
        save_json(_path(cache, remote.machine),
                  dict(answer, at=datetime.now().astimezone().isoformat()))
    except (Unavailable, OSError):
        pass  # the old answer stays; the board says how old it is


def refresh(config, cache, wait=False):
    """Fetch what is due, in the background; wait=True for a one-off render."""
    for remote in config.remotes:
        if not remote.usage:
            continue
        with _lock:
            thread = _threads.get(remote.machine)
            due = time.monotonic() - _tried.get(remote.machine, -REFRESH) >= REFRESH
            if due and not (thread and thread.is_alive()):
                _tried[remote.machine] = time.monotonic()
                thread = threading.Thread(target=_one, args=(cache, remote), daemon=True)
                _threads[remote.machine] = thread
                thread.start()
        if wait and thread:
            thread.join()


def rows(config, cache, now, oldest):
    """Rows of every usage remote for the ledger's period, plus what to tell the user."""
    found, notes, invalid, truncated, read = [], [], 0, 0, set()
    # A day of slack for time zones; later than that is a wrong clock or worse.
    latest = (now.astimezone().date() + timedelta(days=1)).isoformat()
    for remote in config.remotes:
        if not remote.usage:
            continue
        answer, at = load(cache, remote.machine)
        if answer is None:
            notes.append(t("remote.no_tokens", machine=remote.machine))
            continue
        read.add(remote.machine)
        if now - at > timedelta(seconds=3 * REFRESH):
            notes.append(t("remote.old_tokens", machine=remote.machine, time="%s %s" % (day(at.astimezone()), at.astimezone().strftime("%H:%M"))))
        invalid += answer["invalid_lines"]
        truncated += answer["truncated_files"]
        found += [dict(row, machine=remote.machine) for row in answer["rows"]
                  if oldest.isoformat() <= row["date"] <= latest]
    return found, tuple(notes), invalid, truncated, read
