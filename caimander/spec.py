"""The only CSF parser (SPEC.md). Error messages never echo file content."""
import errno
import hashlib
import json
import math
import os
import re
import stat
from datetime import datetime, timedelta, timezone
from typing import NamedTuple, Optional

from .i18n import t

from .mask import mask

MAX_BYTES = 128 * 1024
MAX_DEPTH = 8
MAX_TASKS = 50
MAX_TITLE = 80
MAX_DESC = 200
FUTURE_SLACK = timedelta(minutes=5)
STALE_AFTER = timedelta(hours=2)
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
SKILL = re.compile(r"[A-Za-z0-9_.:-]{1,64}")  # a skill: "commit", "plugin:skill"
# Invisible or direction-changing characters, not allowed in title and desc.
_INVISIBLE = re.compile("[\u061c\u200b-\u200f\u2028\u2029\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]")
MAX_SHOTS = 3
MAX_BUDGET = 10 ** 10  # tokens
SHOT_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}\.(png|jpg|jpeg)")
STATES = ("working", "idle", "blocked", "done")
STATUSES = ("todo", "doing", "waiting", "done")
ASK_KINDS = ("spend", "deploy", "publish", "delete", "settings", "keys")
ASK_ID = re.compile(r"[a-z0-9_-]{1,32}")
MAX_LABEL = 40
MAX_ANSWER = 500
DEFAULT_ANSWER = 300
_TIME = re.compile(
    r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d{1,6})?)?(Z|[+-]\d\d:?\d\d)?", re.ASCII)


class Result(NamedTuple):
    status: str                  # "ok" | "bad" | "unsupported" | "none"
    data: Optional[dict] = None  # only when ok
    error: str = ""


class _Bad(Exception):
    pass


def load(path, now=None) -> Result:
    """Read and validate one status file; <agent> is taken from the file name."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except (FileNotFoundError, NotADirectoryError):
        return Result("none", error=t("spec.not_found"))
    except OSError as e:
        return Result("bad", error=t("spec.symlink" if e.errno == errno.ELOOP else "spec.cannot_open"))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return Result("bad", error=t("spec.not_regular"))
        raw = b""
        while len(raw) <= MAX_BYTES:
            chunk = os.read(fd, MAX_BYTES + 1 - len(raw))
            if not chunk:
                break
            raw += chunk
    except OSError:
        return Result("bad", error=t("spec.cannot_read"))
    finally:
        os.close(fd)
    name = os.path.basename(os.fspath(path))
    return parse(raw, name[:-5] if name.endswith(".json") else "", now)


def parse(raw: bytes, stem: str, now=None) -> Result:
    now = now or datetime.now(timezone.utc)
    try:
        doc = _decode(raw)
        if "csf" in doc:
            if type(doc["csf"]) is not int:
                raise _Bad(t("spec.csf_integer"))
            if doc["csf"] != 0:
                return Result("unsupported", error=t("spec.csf_version"))
            data = _current(doc, stem)
        else:
            data = _legacy(doc, stem)
        age = now - data["updated"]
        if -age > FUTURE_SLACK:
            raise _Bad(t("spec.future"))
        data["stale"] = age > STALE_AFTER
    except _Bad as e:
        return Result("bad", error=str(e))
    return Result("ok", data)


_MODEL = re.compile(r"[A-Za-z0-9._:/-]{1,64}")
_REQ = re.compile(r"[A-Za-z0-9._:-]{1,128}")


def parse_record(line: bytes, now):
    """One usage line (SPEC 9.2) as a dict, or None if it is invalid."""
    try:
        doc = _decode(line)
        if type(doc.get("csf")) is not int or doc["csf"] != 0:
            return None
        when = _time(_required(doc, "ts"))
        if when - now > FUTURE_SLACK:
            return None
        _name(_required(doc, "provider"), "provider")
        record = {"when": when, "model": _match(_MODEL, _required(doc, "model")),
                  "task": _name(doc["task"], "task") if "task" in doc else None,
                  "req": _match(_REQ, doc["req"]) if "req" in doc else None}
        for field in ("input", "output", "cache_write", "cache_read"):
            value = doc.get(field, 0) if field.startswith("cache") else _required(doc, field)
            if type(value) is not int or not 0 <= value <= 10 ** 9:
                return None
            record[field] = value
    except _Bad:
        return None
    return record


def _match(pattern, value):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise _Bad(t("spec.pattern"))
    return value


def _decode(raw):
    if len(raw) > MAX_BYTES:
        raise _Bad(t("spec.too_big"))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _Bad(t("spec.utf8"))
    _check_depth(text)
    try:
        doc = json.loads(text, parse_constant=_reject_number, parse_float=_float,
                         object_pairs_hook=_pairs)
    except json.JSONDecodeError as e:
        raise _Bad(t("spec.syntax", line=e.lineno, column=e.colno))
    except ValueError:  # e.g. an integer too long to convert
        raise _Bad(t("spec.number"))
    if not isinstance(doc, dict):
        raise _Bad(t("spec.top"))
    return doc


def _check_depth(text):
    """Done before json.loads, so deep nesting never reaches the recursive parser."""
    depth, in_string, escaped = 0, False, False
    for c in text:
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
        elif c == '"':
            in_string = True
        elif c in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                raise _Bad(t("spec.depth"))
        elif c in "]}":
            depth -= 1


def _reject_number(_):
    raise _Bad(t("spec.nan"))


def _float(s):
    value = float(s)
    if not math.isfinite(value):
        _reject_number(s)
    return value


def _pairs(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise _Bad(t("spec.duplicate_key"))
    return obj


def _required(obj, key, where=""):
    if key not in obj:
        raise _Bad(t("spec.missing", field=where + key))
    return obj[key]


def _name(value, field):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise _Bad(t("spec.name", field=field))
    return value


def _enum(value, allowed, field):
    if not isinstance(value, str) or value not in allowed:
        raise _Bad(t("spec.enum", field=field, values=t("sep.list").join(allowed)))
    return value


def _is_control(c):
    # SPEC's ranges, plus lone surrogates, which cannot be written back out.
    return c < " " or "\x7f" <= c <= "\x9f" or "\ud800" <= c <= "\udfff"


def _text(value, limit, field, newlines=False):
    if not isinstance(value, str):
        raise _Bad(t("spec.string", field=field))
    if len(value) > limit:
        raise _Bad(t("spec.too_long", field=field, limit=limit))
    if _INVISIBLE.search(value):
        raise _Bad(t("spec.invisible", field=field))
    if any(_is_control(c) and not (newlines and c == "\n") for c in value):
        raise _Bad(t("spec.control_desc" if newlines else "spec.control", field=field))
    return value.replace("\n", " ")


def clean_text(value, limit, field):
    """The desc rules for text from elsewhere (the user's config); raises ValueError."""
    try:
        return _text(value, limit, field, newlines=True)
    except _Bad as error:
        raise ValueError(str(error))


def _time(value, legacy=False):
    match = isinstance(value, str) and _TIME.fullmatch(value)
    if not match or not (legacy or match.group(3)):
        raise _Bad(t("spec.time" if legacy else "spec.time_zone"))
    # Python 3.9 fromisoformat takes neither "Z" nor "+0800" nor 1-5 fraction digits.
    value = re.sub(r"Z$", "+00:00", value)
    value = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", value)
    value = re.sub(r"\.(\d+)", lambda m: "." + m.group(1).ljust(6, "0"), value)
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.year < 2000:  # also keeps later time zone conversions from overflowing
            raise _Bad(t("spec.year"))
        # Only legacy files get here without a zone: SPEC reads them as this machine's local time.
        return parsed if parsed.tzinfo else parsed.astimezone()
    except (ValueError, OverflowError, OSError):
        raise _Bad(t("spec.bad_time"))


def _task_list(value):
    if not isinstance(value, list):
        raise _Bad(t("spec.tasks_array"))
    if len(value) > MAX_TASKS:
        raise _Bad(t("spec.tasks_many", limit=MAX_TASKS))
    for i, task in enumerate(value):
        if not isinstance(task, dict):
            raise _Bad(t("spec.task_object", i=i))
        yield i, "tasks[%d]." % i, task


def _current(doc, stem):
    agent = _name(_required(doc, "agent"), "agent")
    if agent != stem:
        raise _Bad(t("spec.agent_name"))
    data = {"legacy": False, "agent": agent,
            "project": _name(_required(doc, "project"), "project"),
            "updated": _time(_required(doc, "updated")),
            "state": _enum(doc["state"], STATES, "state") if "state" in doc else None,
            "tasks": []}
    data["ask_errors"] = []   # a malformed ask hides only that ask; `check` reports it (SPEC 3.1)
    seen = set()
    for _, where, task in _task_list(_required(doc, "tasks")):
        task_id = _name(task["id"], where + "id") if "id" in task else None
        if task_id is not None and task_id in seen:
            raise _Bad(t("spec.id_repeat", field=where + "id"))
        seen.add(task_id)
        data["tasks"].append({
            "id": task_id,
            "title": _title(_required(task, "title", where), where),
            "desc": _text(task.get("desc", ""), MAX_DESC, where + "desc", newlines=True),
            "status": _enum(_required(task, "status", where), STATUSES, where + "status"),
            "shots": _shots(task.get("shots"), task_id),
            "ai": _match(_MODEL, task["ai"]) if "ai" in task else None,
            "budget": _budget(task["budget"], where + "budget") if "budget" in task else None,
            "from": _origin(task.get("from")),
            "ask": None,
        })
        if data["tasks"][-1]["status"] == "waiting" and "ask" in task:   # only a waiting card reads it
            try:
                if task_id is None:
                    raise _Bad(t("spec.ask_id", field=where + "ask"))
                data["tasks"][-1]["ask"] = _ask(task["ask"], where + "ask")
            except _Bad as error:
                data["ask_errors"].append(str(error))
    return data


def ask_hash(task):
    """A short fingerprint of what the user is shown: the card's title and description and its ask. An answer is only an
    answer to the question it was given to (SPEC 13.1), so a card that changes what it says is another question."""
    ask = task["ask"]
    flat = json.dumps({"title": task["title"], "desc": task["desc"], **{k: ask.get(k) for k in ("kind", "options", "text")}},
                      sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(flat.encode("utf-8")).hexdigest()[:16]


def _ask(value, field):
    """SPEC 3.1: the question a waiting card puts to the user. Texts follow the rules of `title`; nothing is cleaned up."""
    if not isinstance(value, dict):
        raise _Bad(t("spec.ask_object", field=field))
    for key in value:
        if key not in ("options", "text", "kind") and not key.startswith("x-"):
            raise _Bad(t("spec.ask_unknown", field=field))
    if ("options" in value) == ("text" in value):
        raise _Bad(t("spec.ask_one_of", field=field))
    kind = _enum(value["kind"], ASK_KINDS, field + ".kind") if "kind" in value else None
    if "options" in value:
        options = value["options"]
        if not isinstance(options, list) or not 2 <= len(options) <= 4:
            raise _Bad(t("spec.ask_options", field=field + ".options"))
        seen, items = set(), []
        for i, option in enumerate(options):
            where = "%s.options[%d]" % (field, i)
            if not isinstance(option, dict) or set(option) != {"id", "label"}:
                raise _Bad(t("spec.ask_option", field=where))
            if not isinstance(option["id"], str) or not ASK_ID.fullmatch(option["id"]) or option["id"] == "other":   # "other" is the board's own
                raise _Bad(t("spec.ask_option_id", field=where + ".id"))
            if option["id"] in seen:
                raise _Bad(t("spec.id_repeat", field=where + ".id"))
            seen.add(option["id"])
            label = _text(option["label"], MAX_LABEL, where + ".label")
            if not label:
                raise _Bad(t("spec.empty", field=where + ".label"))
            items.append({"id": option["id"], "label": label})
        return {"kind": kind, "options": items, "text": None}
    box = value["text"]
    if not isinstance(box, dict) or set(box) - {"max", "hint"}:
        raise _Bad(t("spec.ask_text", field=field + ".text"))
    limit = box.get("max", DEFAULT_ANSWER)
    if type(limit) is not int or not 1 <= limit <= MAX_ANSWER:
        raise _Bad(t("spec.ask_max", field=field + ".text.max", limit=MAX_ANSWER))
    hint = _text(box.get("hint", ""), MAX_LABEL, field + ".text.hint")
    return {"kind": kind, "options": None, "text": {"max": limit, "hint": hint}}


ORIGINS = ("chef",)


def _origin(value):
    """Who asked for the card. Information only: an unknown or wrong value is ignored, it never breaks the file."""
    return value if isinstance(value, str) and value in ORIGINS else None


def _budget(value, field):
    if type(value) is not int or not 1 <= value <= MAX_BUDGET:
        raise _Bad(t("spec.budget", field=field, limit=MAX_BUDGET))
    return value


def _shots(value, task_id):
    """A wrong entry only hides that image; it never makes the file invalid (SPEC 10)."""
    if task_id is None or not isinstance(value, list):
        return []
    names = [n for n in value if isinstance(n, str) and SHOT_NAME.fullmatch(n)]
    return list(dict.fromkeys(names))[:MAX_SHOTS]


def _title(value, where):
    title = _text(value, MAX_TITLE, where + "title")
    if not title:
        raise _Bad(t("spec.empty", field=where + "title"))
    return title


def _legacy_title(value, field):
    """Old files had no title rules, so long or odd text is cleaned up instead of rejected."""
    if not isinstance(value, str):
        raise _Bad(t("spec.string", field=field))
    value = _INVISIBLE.sub(" ", value)
    # mask before cutting (SPEC section 6), or a key across the cut would show in part
    return mask("".join(" " if _is_control(c) else c for c in value))[:MAX_TITLE]


def _legacy_list(doc, key):
    items = _required(doc, key)
    if not isinstance(items, list) or len(items) > MAX_TASKS:
        raise _Bad(t("spec.list_max", field=key, limit=MAX_TASKS))
    return [_legacy_title(item, "%s[%d]" % (key, i)) for i, item in enumerate(items)]


def _legacy(doc, stem):
    if not NAME.fullmatch(stem):
        raise _Bad(t("spec.file_name"))
    updated = _time(_required(doc, "updated"), legacy=True)
    tasks = []

    def add(title, status):
        tasks.append({"id": None, "title": title, "desc": "", "status": status, "shots": [], "ai": None, "budget": None, "from": None, "ask": None})

    if "tasks" in doc:
        for _, where, task in _task_list(doc["tasks"]):
            add(_legacy_title(_required(task, "title", where), where + "title"),
                _enum(_required(task, "status", where), STATUSES, where + "status"))
        if "waiting_user" in doc:  # a pending decision must not vanish when both formats are mixed
            titles = {t["title"] for t in tasks if t["status"] == "waiting"}  # a done "A" must not hide a waiting "A"
            for title in _legacy_list(doc, "waiting_user"):
                if title not in titles:
                    titles.add(title)
                    add(title, "waiting")
    else:
        for key, status in (("done", "done"), ("doing", "doing"), ("waiting_user", "waiting")):
            for title in _legacy_list(doc, key):
                add(title, status)
    return {"legacy": True, "agent": stem, "project": stem, "updated": updated,
            "state": None, "tasks": tasks}
