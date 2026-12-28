"""The user's answers to waiting cards (SPEC 13.1): the answer file, told once, never replaced by a second answer."""
import errno
import json
import os
import re
import secrets
import stat
import subprocess
import threading
import time
from datetime import datetime

from .chef_watch import wake
from .spec import MAX_ANSWER, NAME, _INVISIBLE, _is_control

DIR = "~/.local/state/caimander/answers"
MAX_FILE = 4096
MAX_FORM = 8192          # the most a POST body may hold: 500 Chinese characters are 4500 bytes once encoded
PREFIX = "〔caimander 看板・使用者回答〕"
TOKEN_LIFE = 2 * 3600   # a page open longer than this must be loaded again
MAX_TOKENS = 500
MIN_AGE = 1.0           # a tap sooner than this after its page was made is the second of a double tap


class Refused(Exception):
    """A field rule failed: `code` is one of empty, long, option (the board's 400 page, SPEC 13.1)."""

    def __init__(self, code, length=0):
        super().__init__(code)
        self.code, self.length = code, length


class Taken(Exception):
    """The card has an answer already (409)."""


def clean(text, limit):
    """The typed text: line breaks and tabs become spaces, other control and invisible characters go, the ends are trimmed.
    Raises Refused (empty, long)."""
    text = re.sub(r"[\r\n\t]+", " ", text if isinstance(text, str) else "")
    text = "".join(c for c in _INVISIBLE.sub("", text) if not _is_control(c)).strip()
    if not text:
        raise Refused("empty")
    if len(text) > min(limit, MAX_ANSWER):
        raise Refused("long", len(text))
    return text


def choose(ask, option, text):
    """(option id or None, text or None) for a POST of this card's ask; Refused when a field rule fails."""
    if ask.get("options") is not None:
        if option == "other":
            return "other", clean(text, MAX_ANSWER)
        if option not in {o["id"] for o in ask["options"]} or text:
            raise Refused("option")
        return option, None
    if option:
        raise Refused("option")
    return None, clean(text, ask["text"]["max"])


def _folder(agent, root):
    base = os.path.expanduser(root or DIR)
    return os.path.join(base, agent)


def read(agent, card, root=None):
    """The answer record of a card, or None. A file that is not a plain small JSON object of ours counts as none."""
    if not (NAME.fullmatch(agent) and NAME.fullmatch(card)):
        return None
    path = os.path.join(_folder(agent, root), card + ".json")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        raw = os.read(fd, MAX_FILE + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    try:
        record = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_FILE else None
    except ValueError:
        return None
    if not (isinstance(record, dict) and record.get("card") == card and isinstance(record.get("at"), str)
            and isinstance(record.get("q"), str)):
        return None
    record["untold"] = os.path.exists(path[:-5] + ".untold")
    return record


def _real_folder(path):
    """A folder of ours that is a real folder: a link in its place would send the answer somewhere else."""
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except FileNotFoundError:
        return True   # not made yet


def write(agent, card, q, option, text, now, root=None):
    """Write the answer once. Returns (record, path). Raises Taken when this question has an answer, OSError when writing fails.
    An answer to an older question of the same card (another `q`) is the one stale file this may replace."""
    folder = _folder(agent, root)
    if not (_real_folder(os.path.dirname(folder)) and _real_folder(folder)):
        raise OSError(errno.ELOOP, "answers folder is a link")
    os.makedirs(os.path.dirname(folder), mode=0o700, exist_ok=True)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    if not (_real_folder(os.path.dirname(folder)) and _real_folder(folder)):
        raise OSError(errno.ELOOP, "answers folder is a link")
    record = {"card": card, "agent": agent, "q": q, "at": now.isoformat(timespec="seconds"), "via": "board"}
    record["option" if option else "text"] = option or text
    if option == "other":
        record["text"] = text
    body = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
    path = os.path.join(folder, card + ".json")
    temporary = os.path.join(folder, ".%s.%s.tmp" % (card, secrets.token_hex(6)))
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        for _ in range(2):
            try:
                os.link(temporary, path)   # fails when the file is there: the first answer stays
                break
            except FileExistsError:
                old = read(agent, card, root)
                if old is None or old["q"] == record["q"]:   # a file we cannot read counts as an answer: nothing is overwritten
                    raise Taken()
                os.unlink(path)            # the card asked something else since: that answer is not this one's
        else:
            raise Taken()
    finally:
        os.unlink(temporary)
    for stale in (path[:-5] + ".untold",):
        try:
            os.unlink(stale)
        except FileNotFoundError:
            pass
    return record, path


def message(record, path):
    """The one line for the agent. Typed text is never in it: the agent reads the file."""
    if record.get("option") and record["option"] != "other":
        return "%s card=%s option=%s" % (PREFIX, record["card"], record["option"])
    return "%s card=%s %stext-file=%s" % (PREFIX, record["card"], "option=other " if record.get("option") else "", path)


def tell(record, path, run=subprocess.run):
    """Send it with herdr; when that fails leave a marker beside the answer so the board shows "saved, not delivered"."""
    sent = wake(record["agent"], message(record, path), run)
    if not sent:
        try:
            fd = os.open(path[:-5] + ".untold", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            os.close(fd)
        except OSError:
            pass
    return sent


class Tokens:
    """The one-time tokens of the forms: made for a page view, kept in memory, good for one answer, gone on a restart."""

    def __init__(self, clock=time.monotonic):
        self.clock, self.live, self.lock = clock, {}, threading.Lock()
        self.used = {}      # the last MAX_TOKENS spent ones, to tell "sent already" from "never heard of"

    def make(self, context=True):
        token = secrets.token_urlsafe(24)
        with self.lock:
            now = self.clock()
            self.live = {k: v for k, v in self.live.items() if now - v[0] < TOKEN_LIFE}
            if len(self.live) >= MAX_TOKENS:
                for k in sorted(self.live, key=lambda k: self.live[k][0])[:len(self.live) - MAX_TOKENS + 1]:
                    del self.live[k]
            self.live[token] = (now, context)
        return token

    def take(self, token):
        """(state, page context). "ok": a token of ours that is not too old, spent now. "early": younger than MIN_AGE, so
        left as it was. "used": spent before. "unknown" (no context): never made here, too old or forgotten."""
        with self.lock:
            made, context = self.live.get(token, (None, None))
            age = None if made is None else self.clock() - made
            if age is not None and age < MIN_AGE:
                return "early", context
            if age is None:
                return ("used", self.used[token]) if token in self.used else ("unknown", None)
            del self.live[token]
            if age >= TOKEN_LIFE:
                return "unknown", None
            self.used[token] = context
            if len(self.used) > MAX_TOKENS:
                del self.used[next(iter(self.used))]
        return "ok", context


def now_local():
    return datetime.now().astimezone()
