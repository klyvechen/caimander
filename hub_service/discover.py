"""Likes, favourites and search (SPEC 16.18). Only published workflows can be liked or found: the worker copies the list of ids and
a search index from the same `workflows/<id>/workflow.json` files the pages are built from. Nothing here stores a time with a like,
and nothing orders anything by likes."""
import hashlib
import os
import re

from caimander.hub import schema

from . import clock, db
from .app import Reject, Route

MAX_QUERY = 100                 # characters of a search
MAX_WORDS = 8
MAX_WORD = 40
MAX_RESULTS = 20
MAX_FILES = 2000
_CJK = re.compile("([⺀-鿿豈-﫿가-힯぀-ヿ])")
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f  ]")


def _spread(text):
    """A character of Chinese, Japanese or Korean stands alone as a word (they have no spaces), in the index and in a query."""
    return _CJK.sub(r" \1 ", text)


def _files(folder):
    """[(id, path)] of the plain files `<folder>/<id>/workflow.json`, at most MAX_FILES, in order. Links are never followed."""
    out = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for name in names[:MAX_FILES]:
        path = os.path.join(folder, name, "workflow.json")
        if schema.ID.fullmatch(name) and os.path.isdir(os.path.join(folder, name)) and not os.path.islink(os.path.join(folder, name)) \
                and os.path.isfile(path) and not os.path.islink(path):
            out.append((name, path))
    return out


def fingerprint(folder):
    """A short hash of the names, sizes and bytes of the files: the index is rebuilt only when it changes."""
    h = hashlib.sha256()
    for name, path in _files(folder):
        try:
            with open(path, "rb") as f:
                raw = f.read(schema.MAX_BYTES + 1)
        except OSError:
            continue
        h.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
    return h.hexdigest()


def rebuild(conn, folder, now):
    """Replace the list of published ids and the search index with what the files say, in one transaction. A file that is not a valid
    workflow of its own folder is left out. Returns how many were indexed."""
    rows = []
    for name, path in _files(folder):
        data, problems = schema.load(path)
        if data is None or problems or schema.validate(data, name):
            continue
        roles = " ".join("%s %s %s" % (r["name"], r["does"]["en"], r["does"]["zh"]) for r in data["roles"])
        rows.append((name, _spread("%s %s" % (data["title"]["en"], data["title"]["zh"])), _spread("%s %s" % (data["summary"]["en"], data["summary"]["zh"])),
                     _spread(roles + " " + data["industry"]), data))
    with db.immediate(conn):
        conn.execute("DELETE FROM search_index")
        conn.execute("DELETE FROM published")
        for name, title, summary, roles, data in rows:
            conn.execute("INSERT INTO published (workflow_id, title_en, title_zh, summary_en, summary_zh, industry, agents) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (name, data["title"]["en"], data["title"]["zh"], data["summary"]["en"], data["summary"]["zh"], data["industry"], data["agents"]))
            conn.execute("INSERT INTO search_index (workflow_id, title, summary, roles) VALUES (?, ?, ?, ?)", (name, title, summary, roles))
        # a like or favourite of something that is no longer published is dropped with it
        conn.execute("DELETE FROM likes WHERE workflow_id NOT IN (SELECT workflow_id FROM published)")
        conn.execute("DELETE FROM favourites WHERE workflow_id NOT IN (SELECT workflow_id FROM published)")
        conn.execute("UPDATE index_state SET fingerprint = ?, built = ? WHERE id = 1", (fingerprint(folder), clock.iso(now)))
    return len(rows)


def run_if_changed(conn, folder, now):
    """The worker's round: True when the index was rebuilt."""
    row = conn.execute("SELECT fingerprint FROM index_state WHERE id = 1").fetchone()
    if row is not None and row["fingerprint"] == fingerprint(folder):
        return False
    rebuild(conn, folder, now)
    return True


def match_expression(q):
    """The FTS5 expression for a typed query: every word a quoted literal phrase (a quote inside it doubled), joined by a space (all
    of them must be found). Words are cut at whitespace, so `AND`, `NEAR`, `*`, `col:`, parentheses and quotes are only text. None
    when no word with a letter or digit is left. Raises Reject(bad_query) for a query that is too long or has a control character."""
    if not isinstance(q, str) or not q.strip() or len(q) > MAX_QUERY or _CONTROL.search(q):
        raise Reject("bad_query")
    words = [w[:MAX_WORD] for w in _spread(q.lower()).split()[:MAX_WORDS]]
    words = [w for w in words if any(ch.isalnum() for ch in w)]          # a "word" of signs only has nothing to find (and would match everything)
    return " ".join('"%s"' % w.replace('"', '""') for w in words) or None


def search(ctx):
    expression = match_expression(ctx.query.get("q"))
    ctx.limit("search")
    if expression is None:
        return 200, {"results": []}
    rows = ctx.db.execute(
        "SELECT p.workflow_id, p.title_en, p.title_zh, p.industry, p.agents FROM search_index s JOIN published p ON p.workflow_id = s.workflow_id "
        "WHERE search_index MATCH ? ORDER BY rank, p.workflow_id LIMIT ?", (expression, MAX_RESULTS)).fetchall()      # by relevance only
    return 200, {"results": [{"id": r["workflow_id"], "title": {"en": r["title_en"], "zh": r["title_zh"]}, "industry": r["industry"], "agents": r["agents"]} for r in rows]}


def _published(ctx, name):
    if not schema.ID.fullmatch(name) or ctx.db.execute("SELECT 1 FROM published WHERE workflow_id = ?", (name,)).fetchone() is None:
        raise Reject("not_found")


def _mark(table, on):
    def handler(ctx):
        name = ctx.route_args[0]
        ctx.limit("like")
        if on:
            _published(ctx, name)                                   # only what is published can be liked
            ctx.db.execute("INSERT OR IGNORE INTO %s (user_id, workflow_id) VALUES (?, ?)" % table, (ctx.user_id, name))
        else:
            ctx.db.execute("DELETE FROM %s WHERE user_id = ? AND workflow_id = ?" % table, (ctx.user_id, name))
        return 200, {"workflow": name, "on": on}
    return handler


def _mine(table):
    def handler(ctx):
        rows = ctx.db.execute("SELECT workflow_id FROM %s WHERE user_id = ? ORDER BY workflow_id" % table, (ctx.user_id,)).fetchall()
        return 200, {"workflows": [r["workflow_id"] for r in rows]}
    return handler


ROUTES = {
    ("GET", "/api/search"): Route(search),
    ("PUT", "/api/likes/{id}"): Route(_mark("likes", True)),
    ("DELETE", "/api/likes/{id}"): Route(_mark("likes", False)),
    ("GET", "/api/likes"): Route(_mine("likes")),
    ("PUT", "/api/favourites/{id}"): Route(_mark("favourites", True)),
    ("DELETE", "/api/favourites/{id}"): Route(_mark("favourites", False)),
    ("GET", "/api/favourites"): Route(_mine("favourites")),
}
