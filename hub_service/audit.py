"""The audit log (SPEC 16.12): who did what to whom, as short fixed tokens. It cannot hold a submission's text because
nothing here accepts free text: an actor, an action and a target are checked against fixed shapes before they are written."""
import re

from . import clock

ACTIONS = ("block", "unblock", "pause", "resume", "approve", "return", "delete_account", "refresh_roles", "lookup")
ACTOR = re.compile(r"(system|(user|maintainer|admin):[0-9]{1,15})")
TARGET = re.compile(r"([a-z_]{1,20}:[0-9]{1,15}|[A-Za-z0-9._-]{1,64})?")


def write(conn, now, actor, action, target=""):
    """One row. ValueError (with no text of what was given) when any part is not of its fixed shape."""
    if not ACTOR.fullmatch(actor or "") or action not in ACTIONS or not TARGET.fullmatch(target or ""):
        raise ValueError("audit")
    conn.execute("INSERT INTO audit (at, actor, action, target) VALUES (?, ?, ?, ?)", (clock.iso(now), actor, action, target or None))
