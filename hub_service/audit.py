"""The audit log (SPEC 16.12): who did what to whom, as short fixed tokens. It cannot hold a submission's text because
nothing here accepts free text: an actor, an action and a target are checked against fixed shapes before they are written."""
import re

from . import clock

ACTIONS = ("block", "unblock", "pause", "resume", "approve", "return", "delete_account", "refresh_roles", "lookup", "confirm", "scan_failed", "closed", "hash_changed", "pr_open", "published")
ACTOR = re.compile(r"(system|deleted|(user|maintainer|admin|operator):[0-9]{1,15}|(maintainer|admin):gh:[0-9]{1,15})")      # `gh:` is the GitHub numeric id
TARGET = re.compile(r"(((user|submission|maintainer|admin):[0-9]{1,15})|((idhash|approval):[0-9a-f]{12}))?")   # a kind and a number, or the first 12 characters of a hash: never a name or a text


def write(conn, now, actor, action, target=""):
    """One row. ValueError (with no text of what was given) when any part is not of its fixed shape."""
    if not ACTOR.fullmatch(actor or "") or action not in ACTIONS or not TARGET.fullmatch(target or ""):
        raise ValueError("audit")
    conn.execute("INSERT INTO audit (at, actor, action, target) VALUES (?, ?, ?, ?)", (clock.iso(now), actor, action, target or None))
