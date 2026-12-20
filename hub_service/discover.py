"""Likes, favourites and search (SPEC 16.18). Only published workflows can be liked or found: the worker copies the list of ids and
a search index from the same `workflows/<id>/workflow.json` files the pages are built from. Nothing here stores a time with a like,
and nothing orders anything by likes."""
import hashlib
import os
import re
import unicodedata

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
    """NFKC first (full-width and compatibility forms become the usual ones), then a character of Chinese, Japanese or Korean stands
    alone as a token (they have no spaces), in the index and in a query alike."""
    return _CJK.sub(r" \1 ", unicodedata.normalize("NFKC", text))


def read_all(folder):
    """[(id, bytes)] of the plain files `<folder>/<id>/workflow.json` whose folder name is an id: the names are **filtered first** and
    only then cut at MAX_FILES, so junk cannot push real ones out. The bytes are read once; the fingerprint and the index are made
    from these same bytes. Links are never followed. None when the folder cannot be listed."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None
    out = []
    for name in names:
        if len(out) >= MAX_FILES:
            break
        path = os.path.join(folder, name, "workflow.json")
        if not schema.ID.fullmatch(name) or os.path.islink(os.path.join(folder, name)) or not os.path.isdir(os.path.join(folder, name)):
            continue
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        try:
            out.append((name, schema.read_regular(path, schema.MAX_BYTES)))
        except OSError:
            continue
    return out


def fingerprint_of(items):
    h = hashlib.sha256()
    for name, raw in items:
        h.update(name.encode() + b"\0" + hashlib.sha256(raw).digest())
    return h.hexdigest()


def fingerprint(folder):
    """A short hash of the names and bytes of the files: the index is rebuilt only when it changes. None when the folder cannot be read."""
    items = read_all(folder)
    return None if items is None else fingerprint_of(items)


def build(conn, items, now):
    """Replace the list of published ids and the search index with what these files say, in one transaction. A file that is not a valid
    workflow of its own folder (a half-written one too) is left out. **Nothing is touched, and None is returned, when no file is valid**
    (a folder that vanished or is empty is a failure, not a decision to unpublish everything). Likes and favourites are never deleted
    here: they are only read through `published`, so a workflow that comes back has them again. Returns how many were indexed."""
    rows = []
    for name, raw in items:
        data, problems = schema.parse(raw)
        if data is None or problems or schema.validate(data, name):
            continue
        roles = " ".join("%s %s %s" % (r["name"], r["does"]["en"], r["does"]["zh"]) for r in data["roles"])
        rows.append((name, _spread("%s %s" % (data["title"]["en"], data["title"]["zh"])), _spread("%s %s" % (data["summary"]["en"], data["summary"]["zh"])),
                     _spread(roles + " " + data["industry"]), data))
    if not rows:
        return None
    with db.immediate(conn):
        conn.execute("DELETE FROM search_index")
        conn.execute("DELETE FROM published")
        for name, title, summary, roles, data in rows:
            conn.execute("INSERT INTO published (workflow_id, title_en, title_zh, summary_en, summary_zh, industry, agents) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (name, data["title"]["en"], data["title"]["zh"], data["summary"]["en"], data["summary"]["zh"], data["industry"], data["agents"]))
            conn.execute("INSERT INTO search_index (workflow_id, title, summary, roles) VALUES (?, ?, ?, ?)", (name, title, summary, roles))
        conn.execute("UPDATE index_state SET fingerprint = ?, built = ? WHERE id = 1", (fingerprint_of(items), clock.iso(now)))
    return len(rows)


def rebuild(conn, folder, now):
    items = read_all(folder)
    return None if items is None else build(conn, items, now)


def run_if_changed(conn, folder, now):
    """The worker's round: True when the index was rebuilt. An unreadable or empty folder changes nothing."""
    items = read_all(folder)
    if items is None:
        return False
    row = conn.execute("SELECT fingerprint FROM index_state WHERE id = 1").fetchone()
    if row is not None and row["fingerprint"] == fingerprint_of(items):
        return False
    return build(conn, items, now) is not None


def match_expression(q):
    """The FTS5 expression for a typed query: each word (cut at whitespace, after NFKC and lower-casing) is **one quoted phrase** of its
    tokens (a quote inside it doubled), and the phrases are joined with a space so all of them must be found. A run of Chinese,
    Japanese or Korean characters is therefore one phrase: its characters must follow each other in order. `AND`, `NEAR`, `*`,
    `col:`, parentheses and quotes are only text. None when no word with a letter or digit is left. Raises Reject(bad_query) for a
    query that is too long or has a control character."""
    if not isinstance(q, str) or not q.strip() or len(q) > MAX_QUERY or _CONTROL.search(q):
        raise Reject("bad_query")
    words = [w[:MAX_WORD] for w in unicodedata.normalize("NFKC", q).lower().split()[:MAX_WORDS]]
    words = [" ".join(_spread(w).split()) for w in words if any(ch.isalnum() for ch in w)]       # a "word" of signs only would match everything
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
        rows = ctx.db.execute("SELECT t.workflow_id FROM %s t JOIN published p ON p.workflow_id = t.workflow_id WHERE t.user_id = ? ORDER BY t.workflow_id" % table, (ctx.user_id,)).fetchall()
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
