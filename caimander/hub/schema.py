"""Reads and checks workflows/<id>/workflow.json (SPEC section 15). Standard library only.

A problem is (where, key, params): `where` is a path inside the file such as `roles[0].does.en`, never a piece of the
file's text, so a message cannot carry what a contributor wrote."""
import json
import os
import re
import unicodedata
from datetime import date

from ..files import read_regular

MAX_BYTES = 64 * 1024
VERSION = 0
LICENSE = "CC-BY-4.0"
# Merging by votes (scripts/vote_merge.py, the website, CONTRIBUTING, SPEC 15.9): the numbers are only here.
VOTE_LIKES, VOTE_DAYS, VOTE_ACCOUNT_DAYS = 5, 7, 30
SUBMISSION_LABEL = "workflow-submission"   # on the pull requests that only add a workflow; the list page links to them
FEATURED = ("software-squad",)             # chosen by the maintainers, not voted in
LANGS = ("en", "zh")
INDUSTRIES = ("software", "design", "research", "content", "support", "operations", "data", "other")
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
ROLE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
DAY = re.compile(r"\d{4}-\d\d-\d\d", re.ASCII)
TOP = {"hub", "id", "industry", "license", "author", "contributors", "updated", "agents",
       "title", "summary", "roles", "handoff", "cards"}
# Where the field is a text for people: (limit, may hold line breaks)
TITLE, SUMMARY, DOES, STEP, CARD_TITLE, CARD_TEXT = 60, 160, 300, 200, 80, 2000
MAX_ROLES, MAX_STEPS, MAX_CARDS, MAX_CONTRIBUTORS, MAX_AGENTS = 12, 24, 12, 20, 50
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f]")
MAX_LINES = 60
_LONG_GAP = re.compile(r"[^\S\n]{9,}")  # more than 8 spaces or tabs in a row


class Problem(tuple):
    """(where, key, params)"""
    __slots__ = ()

    def __new__(cls, where, key, **params):
        return tuple.__new__(cls, (where, key, params))

    where = property(lambda self: self[0])
    key = property(lambda self: self[1])
    params = property(lambda self: self[2])


def _no_constant(name):
    raise ValueError(name)          # NaN, Infinity and -Infinity are not JSON


def loads_strict(text):
    """json.loads that refuses a key written twice (KeyError), like the workflow files: the repository's own small files
    (hub/app.json, MAINTAINERS.json) must not say one thing to one reader and another to the next."""
    return json.loads(text, object_pairs_hook=_pairs, parse_constant=_no_constant)


def _pairs(items):
    keys = [k for k, _ in items]
    if len(set(keys)) != len(keys):
        raise KeyError("duplicate")
    return dict(items)


def load(path):
    """(data, problems). data is None unless the file parsed as one JSON object."""
    try:
        raw = read_regular(path, MAX_BYTES)
    except OSError:
        return None, [Problem("", "hub.unreadable")]
    return parse(raw)


def parse(raw):
    """(data, problems) of bytes already read (the same checks as `load`)."""
    if len(raw) > MAX_BYTES:
        return None, [Problem("", "hub.too_big", limit=MAX_BYTES // 1024)]
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
    except KeyError:
        return None, [Problem("", "hub.dup_key")]
    except (ValueError, RecursionError):
        return None, [Problem("", "hub.not_json")]
    if not isinstance(data, dict):
        return None, [Problem("", "hub.not_object")]
    return data, []


def validate(data, folder_id=None):
    """Every problem of a parsed workflow, in file order."""
    out = []
    for key in sorted(set(data) - TOP):
        out.append(Problem(key, "hub.unknown_field"))
    for key in sorted(TOP - {"contributors"} - set(data)):
        out.append(Problem(key, "hub.missing_field"))
    if data.get("hub") != VERSION or isinstance(data.get("hub"), bool):
        out.append(Problem("hub", "hub.bad_version"))
    wid = data.get("id")
    if not _is(wid, str) or not ID.fullmatch(wid):
        out.append(Problem("id", "hub.bad_pattern", what="a-z 0-9 -, 1 to 48"))
    elif folder_id is not None and wid != folder_id:
        out.append(Problem("id", "hub.id_folder"))
    if "industry" in data and data["industry"] not in INDUSTRIES:
        out.append(Problem("industry", "hub.bad_choice", choices=" ".join(INDUSTRIES)))
    if "license" in data and data["license"] != LICENSE:
        out.append(Problem("license", "hub.bad_license", value=LICENSE))
    if "author" in data and not (_is(data["author"], str) and LOGIN.fullmatch(data["author"])):
        out.append(Problem("author", "hub.bad_pattern", what="GitHub login"))
    if "contributors" in data:
        c = data["contributors"]
        if not isinstance(c, list) or len(c) > MAX_CONTRIBUTORS:
            out.append(Problem("contributors", "hub.bad_list", low=0, limit=MAX_CONTRIBUTORS))
        else:
            for i, login in enumerate(c):
                if not (_is(login, str) and LOGIN.fullmatch(login)):
                    out.append(Problem("contributors[%d]" % i, "hub.bad_pattern", what="GitHub login"))
    if "updated" in data and not _day(data["updated"]):
        out.append(Problem("updated", "hub.bad_pattern", what="YYYY-MM-DD"))
    if "agents" in data and not (_is(data["agents"], int) and 1 <= data["agents"] <= MAX_AGENTS):
        out.append(Problem("agents", "hub.bad_range", low=1, high=MAX_AGENTS))
    _lang_text(out, data, "title", TITLE)
    _lang_text(out, data, "summary", SUMMARY)
    names = _roles(out, data)
    _handoff(out, data, names)
    _cards(out, data, names)
    return out


def _is(value, kind):
    return isinstance(value, kind) and not isinstance(value, bool)


def _day(value):
    if not (isinstance(value, str) and DAY.fullmatch(value)):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _text(out, where, value, limit, lines=False):
    if not isinstance(value, str) or not value.strip():
        out.append(Problem(where, "hub.bad_text"))
    elif len(value) > limit:
        out.append(Problem(where, "hub.too_long", limit=limit))
    elif _CONTROL.search(value) or (not lines and ("\n" in value or "\t" in value)) or any(unicodedata.category(c) == "Co" for c in value):
        out.append(Problem(where, "hub.bad_chars"))
    elif lines and (value.count("\n") >= MAX_LINES or _blank_run(value) > 2):
        out.append(Problem(where, "hub.blank_lines"))
    elif _LONG_GAP.search(value):
        out.append(Problem(where, "hub.long_gap"))


def _lang_text(out, holder, key, limit, where=None, lines=False):
    where = where or key
    value = holder.get(key) if isinstance(holder, dict) else None
    if key not in (holder or {}):
        return
    if not isinstance(value, dict) or set(value) != set(LANGS):
        out.append(Problem(where, "hub.langs", langs=" ".join(LANGS)))
        return
    for lang in LANGS:
        _text(out, "%s.%s" % (where, lang), value[lang], limit, lines)


def _empty(line):
    """A line with nothing in it but white space (a full-width space, a no-break space) or punctuation and symbols."""
    return all(c.isspace() or unicodedata.category(c)[0] in "PS" for c in line)


def _blank_run(value):
    """The longest stretch of lines that look empty."""
    longest = run = 0
    for line in value.split("\n"):
        run = run + 1 if _empty(line) else 0
        longest = max(longest, run)
    return longest


def _items(out, data, key, low, limit, fields):
    """The list under key, each item an object with exactly `fields`; only the good items come back."""
    if key not in data:
        return []
    items = data[key]
    if not isinstance(items, list) or not low <= len(items) <= limit:
        out.append(Problem(key, "hub.bad_list", low=low, limit=limit))
        return []
    good = []
    for i, item in enumerate(items):
        where = "%s[%d]" % (key, i)
        if not isinstance(item, dict) or set(item) != fields:
            out.append(Problem(where, "hub.item_fields", fields=" ".join(sorted(fields))))
        else:
            good.append((where, item))
    return good


def _roles(out, data):
    names = []
    for where, role in _items(out, data, "roles", 1, MAX_ROLES, {"name", "does"}):
        if not (_is(role["name"], str) and ROLE.fullmatch(role["name"])):
            out.append(Problem(where + ".name", "hub.bad_pattern", what="a-z 0-9 . _ -, 1 to 64"))
        elif role["name"] in names:
            out.append(Problem(where + ".name", "hub.duplicate"))
        else:
            names.append(role["name"])
        _lang_text(out, role, "does", DOES, where + ".does")
    return names


def _handoff(out, data, names):
    for where, step in _items(out, data, "handoff", 1, MAX_STEPS, {"from", "to", "text"}):
        for end in ("from", "to"):
            if step[end] not in names:
                out.append(Problem("%s.%s" % (where, end), "hub.unknown_role"))
        if step["from"] == step["to"]:
            out.append(Problem(where, "hub.self_handoff"))
        _lang_text(out, step, "text", STEP, where + ".text")


def _cards(out, data, names):
    for where, card in _items(out, data, "cards", 0, MAX_CARDS, {"role", "title", "text"}):
        if card["role"] not in names:
            out.append(Problem(where + ".role", "hub.unknown_role"))
        _lang_text(out, card, "title", CARD_TITLE, where + ".title")
        _lang_text(out, card, "text", CARD_TEXT, where + ".text", lines=True)


def strings(data, where=""):
    """Every (path, text) of the file, for the scan. Keys are fixed by the format, so only values are visited."""
    if isinstance(data, str):
        yield where, data
    elif isinstance(data, dict):
        for key, value in data.items():
            yield from strings(value, "%s.%s" % (where, key) if where else key)
    elif isinstance(data, list):
        for i, value in enumerate(data):
            yield from strings(value, "%s[%d]" % (where, i))


def find(root):
    """(folders, strays): the workflow folders under root (id, path) and what else is in it that must not be.

    Only workflow folders, LICENSE and README.md are allowed; a link, a file of another name, or a folder with
    anything but workflow.json in it is a stray, so that nothing that is not read by the checks can ride along."""
    folders, strays = [], []
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name)
    except OSError:
        return folders, [("", "hub.unreadable")]
    for entry in entries:
        if entry.is_symlink():
            strays.append((entry.name, "hub.stray"))
        elif entry.is_dir(follow_symlinks=False):
            inner = sorted(os.scandir(entry.path), key=lambda e: e.name)
            for item in inner:
                if item.name != "workflow.json" or item.is_symlink() or not item.is_file(follow_symlinks=False):
                    strays.append(("%s/%s" % (entry.name, item.name), "hub.stray"))
            if any(i.name == "workflow.json" for i in inner):
                folders.append((entry.name, os.path.join(entry.path, "workflow.json")))
            else:
                strays.append((entry.name, "hub.no_workflow"))
        elif entry.name not in ("LICENSE", "README.md") or not entry.is_file(follow_symlinks=False):
            strays.append((entry.name, "hub.stray"))
    return folders, strays
