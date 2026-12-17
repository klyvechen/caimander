"""Add or remove our hook entries in a tool's settings file. Dry run unless apply=True. Never run by the guard itself."""
import difflib
import json
import os
import stat
from datetime import datetime

from ..i18n import t

MAX_BYTES = 1024 * 1024


def read(path):
    """(text, parsed) of the settings file; ("", {}) when there is none. ValueError (no file text in it) when it is not JSON."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return "", {}
    except OSError:
        raise ValueError(t("guard.cannot_open"))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError(t("guard.cannot_open"))
        raw = os.read(fd, MAX_BYTES + 1)
    finally:
        os.close(fd)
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


def change(tool, path, remove, apply, now):
    """Plan, or with apply do, adding (or removing) our hook entries. Returns a dict, prints nothing:
    {ok, code, params, changed, applied, diff, backup}; code is an i18n key and params fill it.

    Apply backs the file up (same directory, time in the name) and writes atomically with the same permission.
    A file we do not understand is never written."""
    path = os.path.expanduser(path)
    result = {"ok": True, "code": "guard.already", "params": {}, "changed": False, "applied": False,
              "diff": "", "backup": None}
    try:
        text, settings = read(path)
        new = tool.remove(settings) if remove else tool.add(settings)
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
    existed = os.path.exists(path)
    mode = stat.S_IMODE(os.stat(path).st_mode) if existed else 0o600
    if existed:
        backup = "%s.%s.bak" % (path, now.strftime("%Y%m%d-%H%M%S"))
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(backup, mode)
        result["backup"] = os.path.basename(backup)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = "%s.%d.tmp" % (path, os.getpid())
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(after)
    os.chmod(temp, mode)  # permission stays as it was
    os.replace(temp, path)
    return dict(result, applied=True, code="guard.done")
