"""Add or remove our hook entries in a tool's settings file. Dry run unless apply=True. Never run by the guard itself."""
import difflib
import json
import os
import shlex
import stat
import subprocess
import sys
import time
from datetime import datetime

from . import core
from ..files import read_regular, write_atomic
from ..i18n import t

MAX_BYTES = 1024 * 1024
SELFTEST_SECONDS = 10  # Claude Code's own hook limit is 60 s; a busy machine must not be reported as broken
SLOW_SECONDS = 2  # worth saying, not a failure
# An event of no session the guard knows: the hook has to answer it with nothing, quickly. The text is not a real prompt.
SELFTEST_EVENT = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "caimander-selftest", "prompt": ""})


def command_for(name):
    """The hook command to write: this interpreter by its full path, so it does not depend on PATH."""
    return "%s guard %s" % (shlex.join([sys.executable or "python3", "-m", "caimander"]), name)


def selftest(command, seconds=None):
    """Run the hook command as it is written in the settings on an event the guard has no say in. Returns the seconds
    it took when it ended with exit code 0 within the time, else None. Writes nothing (the hook only reads), and the
    ledger is not touched."""
    started = time.perf_counter()
    try:
        done = subprocess.run(shlex.split(command), input=SELFTEST_EVENT.encode(), stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=seconds or SELFTEST_SECONDS)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return time.perf_counter() - started if done.returncode == 0 else None


def read(path):
    """(text, parsed) of the settings file; ("", {}) when there is none. ValueError (no file text in it) when it is not JSON."""
    try:
        raw = read_regular(path, MAX_BYTES)
    except FileNotFoundError:
        return "", {}
    except OSError:
        raise ValueError(t("guard.cannot_open"))
    try:
        text = raw.decode("utf-8")
        if len(raw) > MAX_BYTES:
            raise ValueError
        return text, json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError(t("guard.not_json"))


def render(settings):
    """Two-space JSON, as the tools write it; an untouched file keeps its own bytes."""
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"


def change(tool, path, remove, apply, now, command=None):
    """Plan, or with apply do, adding (or removing) our hook entries. Returns a dict, prints nothing:
    {ok, code, params, changed, applied, diff, backup}; code is an i18n key and params fill it.

    Apply backs the file up (same directory, time in the name) and writes atomically with the same permission.
    A file we do not understand is never written."""
    path = os.path.expanduser(path)
    if not core.at_terminal():
        return {"ok": False, "code": "guard.terminal_only", "params": {}, "changed": False, "applied": False,
                "diff": "", "backup": None}
    result = {"ok": True, "code": "guard.already", "params": {}, "changed": False, "applied": False,
              "diff": "", "backup": None}
    try:
        text, settings = read(path)
        new = tool.remove(settings) if remove else tool.add(settings, command or command_for(tool.NAME))
    except ValueError as error:
        return dict(result, ok=False, code="guard.unknown_format", params={"error": str(error)})
    if new == settings:
        return dict(result, code="guard.nothing_to_remove" if remove else "guard.already")
    after = render(new)
    before = text if text.endswith("\n") or not text else text + "\n"
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), "before", "after"))
    result.update(changed=True, code="guard.will_change", params={"path": os.path.basename(path)}, diff=diff)
    if not apply:
        return result
    try:
        existed = os.path.exists(path)
        mode = stat.S_IMODE(os.stat(path).st_mode) if existed else 0o600
        if existed:
            result["backup"] = _backup(path, text, mode, now)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_atomic(path, after, mode)  # permission stays as it was
    except OSError:
        return dict(result, ok=False, code="guard.io_error", params={})
    return dict(result, applied=True, code="guard.done")


def _backup(path, text, mode, now):
    """A copy next to the file with the time in its name; a name already taken gets a number."""
    stem = "%s.%s" % (path, now.strftime("%Y%m%d-%H%M%S"))
    for n in range(100):
        backup = "%s%s.bak" % (stem, "-%d" % n if n else "")
        try:
            fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(backup, mode)
        return os.path.basename(backup)
    raise OSError("no free backup name")
