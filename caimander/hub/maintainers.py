"""The maintainers file of the hub (SPEC 15.8, ADR 0002 section 5): who may approve workflows, by GitHub numeric id.

Only the format is checked here. The file is data in git that only the repository owner can change; a login may sit beside an
id as a label for people, and is never used to decide anything. Problems never hold a piece of the file's text."""
import json
import re
import subprocess

from . import schema

FILE = "MAINTAINERS.json"
KEYS = ("admins", "maintainers")
MAX_ENTRIES = 50     # per list
MAX_BYTES = 64 * 1024
MAX_ID = 10 ** 15
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?")


def load(path=FILE):
    """(data, problems): problems are (where, i18n key) pairs; a file that is not there is one problem."""
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    except OSError:
        return None, [(".", "hub.maint_missing")]
    if len(raw) > MAX_BYTES:
        return None, [(".", "hub.maint_json")]
    return _parse(raw)


def load_from_git(commit, run=subprocess.run):
    """(data, problems) of MAINTAINERS.json as stored in `commit`, read as data (its size first, nothing is checked out). A
    commit without the file is one problem: the file is part of the repository."""
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return None, [(".", "hub.maint_missing")]
    ref = "%s:%s" % (commit, FILE)
    try:
        size = int(run(["git", "cat-file", "-s", ref], capture_output=True, check=True).stdout.decode("ascii").strip())
        if size > MAX_BYTES:
            return None, [(".", "hub.maint_json")]
        raw = run(["git", "cat-file", "blob", ref], capture_output=True, check=True).stdout
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None, [(".", "hub.maint_missing")]
    return _parse(raw)


def _parse(raw):
    try:
        return schema.loads_strict(raw.decode("utf-8")), []
    except (ValueError, KeyError, UnicodeDecodeError, RecursionError):   # not JSON, a key twice, or nested too deep
        return None, [(".", "hub.maint_json")]


def validate(data):
    """[(where, i18n key)] for what is wrong with the parsed file. An empty file (both lists empty) is valid: that is the state
    before there is a backend. An id is in at most one list in all: an admin is a maintainer too and is not listed twice."""
    if not isinstance(data, dict):
        return [(".", "hub.maint_keys")]
    found = []
    if set(data) != set(KEYS):
        found.append((".", "hub.maint_keys"))
    seen = set()
    for key in KEYS:
        entries = data.get(key)
        if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
            found.append((key, "hub.maint_list"))
            continue
        for n, entry in enumerate(entries):
            where = "%s[%d]" % (key, n)
            if not isinstance(entry, dict) or "id" not in entry or not set(entry) <= {"id", "login"}:
                found.append((where, "hub.maint_entry"))
                continue
            who = entry["id"]
            if type(who) is not int or not 0 < who < MAX_ID:
                found.append((where + ".id", "hub.maint_id"))
            elif who in seen:
                found.append((where + ".id", "hub.maint_dup"))
            else:
                seen.add(who)
            if "login" in entry and not (isinstance(entry["login"], str) and LOGIN.fullmatch(entry["login"])):
                found.append((where + ".login", "hub.maint_login"))
    return found


def ids(data):
    """{numeric id: "admin" or "maintainer"} of a file that passed validate()."""
    return {entry["id"]: ("admin" if key == "admins" else "maintainer") for key in KEYS for entry in data[key]}
