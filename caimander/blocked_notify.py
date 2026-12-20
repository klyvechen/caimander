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
ADDRESS = re.compile(r"https://[A-Za-z0-9.-]{1,253}(:[0-9]{1,5})?(/[A-Za-z0-9._~-]{1,100}){1,4}")  # no user, no query, no fragment
MAX_FILE = 512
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
    except (OSError, ValueError):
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
        names = sorted({a["name"] for p in view["projects"] for a in p["agents"] if a["state"] == chef_watch.BLOCKED and AGENT.fullmatch(a["name"])})
        keys = {"blocked:" + n for n in names}
        for key in list(state["since"]):
            if key not in keys:
                del state["since"][key]   # it has cleared: the next time starts the clock again
        for key in list(state["sent"]):
            if key not in keys:
                del state["sent"][key]
        due = []
        for name in names:
            first = state["since"].setdefault("blocked:" + name, now)
            if now - first >= settings.blocked_minutes * 60 and "blocked:" + name not in state["sent"]:
                due.append((name, max(settings.blocked_minutes, int((now - first) // 60))))
        texts = [t("blocked.notify", agent=name, minutes=minutes) for name, minutes in due]
        has_topic = bool(settings.ntfy_topic_file) and topic_address(settings.ntfy_topic_file) is not None
        result = {"events": texts, "sent": False, "channels": ["macos"] + (["ntfy"] if has_topic else []), "reason": ""}
        if dry_run or not due:
            result["reason"] = "dry_run" if dry_run and due else ""
            if not dry_run:
                chef_watch.save(path, state, now)
            return result
        for (name, _), text in zip(due, texts):
            delivered = bool(mac(text))
            if settings.ntfy_topic_file:
                address = topic_address(settings.ntfy_topic_file)   # read now and dropped after: never kept
                if address is None:
                    _log("blocked.log_topic")
                else:
                    delivered = bool(ntfy(address, text)) or delivered
                del address
            if delivered:
                state["sent"]["blocked:" + name] = now
                result["sent"] = True
            else:
                _log("blocked.log_send")
        chef_watch.save(path, state, now)
        return result


def run(config, dry_run=False, wait=True, now=None):
    from . import i18n
    i18n.set_lang(config.lang)
    view, _, now = chef_watch.scan(config, wait, now)
    return check(view, config, now, dry_run=dry_run)
