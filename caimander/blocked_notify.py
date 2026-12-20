"""blocked-notify (SPEC section 14.5): tell the user that an agent has waited on a prompt. It only tells: nothing here answers,
approves or types into an agent.

The text is fixed words, the agent's name (only letters, digits, `_` and `-`) and a number of minutes: never the prompt, a title,
a path or a command. It goes to a macOS notification and, if the user named a file of their own that holds an ntfy address, to
that address. The address is read from that file at the moment of sending and is never kept, logged or printed."""
import json
import os
import re
import stat
import sys
import time
import urllib.request

from . import chef_watch, notify
from .i18n import t

STATE = "~/.cache/caimander/blocked-notify.json"
AGENT = re.compile(r"[a-z0-9_-]{1,64}")
SHOWN = 32   # a longer name is not written in the notice: it reads as "an agent"
ADDRESS = re.compile(r"https://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?(/[A-Za-z0-9._~-]{1,100}){1,4}")  # no user, no query, no fragment
MAX_FILE = 512
GRACE = 180  # seconds an agent may be missing from a scan (a failed listing, a short gap) before it is forgotten
TOLD = {}    # key -> time, kept by this process: a notice is not repeated when the state file cannot be written
EVERY = 60   # seconds between two checks of serve: the wait is minutes, so a slow loop would make it late


def topic_address(path):
    """The https address in the user's own file, or None. The file must be a plain file (no link) of the current user that
    nobody else can read (no group or other bit, as for an ssh key), at most 512 bytes, holding one address."""
    try:
        fd = os.open(os.path.expanduser(path), os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > MAX_FILE:
            return None
        raw = os.read(fd, MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            return None
    except OSError:
        return None
    finally:
        os.close(fd)
    try:
        text = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return None
    return text if ADDRESS.fullmatch(text) else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None   # an answer that points elsewhere is not followed


def post(address, text):
    """POST text to the ntfy address. True on a 2xx answer. Nothing of the error is kept: it could hold the address."""
    request = urllib.request.Request(address, data=text.encode("utf-8"), method="POST",
                                     headers={"Title": "caimander", "Content-Type": "text/plain; charset=utf-8"})
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10) as answer:
            return 200 <= answer.status < 300
    except Exception:   # a garbage answer (HTTPException), a port out of range (OverflowError), anything: never raised, never shown
        return False


def _log(key):
    print(t(key), file=sys.stderr)


def check(view, config, now, path=STATE, dry_run=False, mac=notify.send, ntfy=post):
    """One check. Returns {"events": [text], "sent": bool, "channels": [...], "reason": str}. Nothing is sent or written with
    dry_run. An agent that has been blocked for blocked_minutes is told once; when it is no longer blocked it is forgotten, and
    the next time it is blocked starts a new count."""
    settings = config.notify
    with chef_watch._locked(path, dry_run) as existed:
        if existed is None:
            return {"events": [], "sent": False, "channels": [], "reason": "locked"}
        state = chef_watch.load(path, now, existed, 1)
        blocked = {a["name"] for p in view["projects"] for a in p["agents"]
                   if a["state"] == chef_watch.BLOCKED and isinstance(a["name"], str) and AGENT.fullmatch(a["name"])}
        names = sorted(blocked)
        for name in names:
            state["sent"]["seen:" + name] = now   # when it was last seen blocked: a scan that misses it for a moment forgets nothing
        for key in list(TOLD):
            if key[len("blocked:"):] not in blocked and now - TOLD[key] > GRACE:
                del TOLD[key]
        for table in (state["since"], state["sent"]):
            for key in list(table):
                name = key.split(":", 1)[1] if ":" in key else key
                if name not in blocked and now - state["sent"].get("seen:" + name, 0) > GRACE:
                    del table[key]   # it has cleared: the next time starts the clock again
        due = []
        for name in names:
            key = "blocked:" + name
            first = state["since"].setdefault(key, now)
            if now - first >= settings.blocked_minutes * 60 and key not in state["sent"] and key not in TOLD:
                due.append((name, max(settings.blocked_minutes, int((now - first) // 60))))
        texts = [t("blocked.notify", agent=name, minutes=minutes) if len(name) <= SHOWN else t("blocked.notify_anon", minutes=minutes)
                 for name, minutes in due]
        result = {"events": texts, "sent": False, "channels": [], "reason": ""}
        if not due:
            if not dry_run:
                _save(path, state, now)
            return result
        address = topic_address(settings.ntfy_topic_file) if settings.ntfy_topic_file else None   # read when a notice is due, dropped below
        result["channels"] = ["macos"] + (["ntfy"] if address else [])
        if dry_run:
            result["reason"] = "dry_run"
            return result
        if settings.ntfy_topic_file and address is None:
            _log("blocked.log_topic")
        for (name, _), text in zip(due, texts):
            desktop = bool(mac(text))
            phone = bool(ntfy(address, text)) if address else None
            if phone is False:
                _log("blocked.log_phone")
            if desktop or phone:
                key = "blocked:" + name
                TOLD[key] = now
                state["sent"][key] = now
                result["sent"] = True
                _save(path, state, now)   # at once: a later failure must not make this one go again
            else:
                _log("blocked.log_send")
        address = None
        _save(path, state, now)
        return result


def _save(path, state, now):
    try:
        chef_watch.save(path, state, now)
    except OSError:
        pass   # the process remembers (TOLD); the next check may write


def run(config, dry_run=False, wait=True, now=None):
    from . import i18n
    i18n.set_lang(config.lang)
    view, _, now = chef_watch.scan(config, wait, now)
    return check(view, config, now, dry_run=dry_run)
