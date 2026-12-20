"""The app's HTML pages (SPEC 16.20): templates read once from `hub_service/templates/`, texts from the i18n tables (`app.*`, `notice.*`),
files from `hub_service/static/`. **Every value that is not our own template or text is escaped** (`render`), nothing is inline (CSP,
16.2), and a page that holds a person's own data carries the security headers of every answer (`no-store` included).

A page route is open (`protected=False`): it looks at the session itself (`viewer`), because a signed-out visitor gets a page or a redirect,
not the JSON refusal of an API route. The data of a page comes from the same functions as the API routes, so a page shows nothing the API
would not, and no page route changes anything: every change is a call of the API by `app.js`, with the token and the Origin."""
import html
import json
import os
import re
import string
import urllib.parse

from caimander import i18n

from . import accounts, auth, blocks, clock, discover, limits, review, roles, submissions
from .app import ERRORS, Raw, Reject, Route

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES, STATIC = os.path.join(HERE, "templates"), os.path.join(HERE, "static")
LANGS = {"en": "en", "zh": "zh-Hant"}                    # the `?lang=` value and the Accept-Language prefix -> the table
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".ico": "image/x-icon"}
FILE = re.compile(r"[a-z0-9][a-z0-9._-]*")
NOTICE_VERSION = submissions.NOTICE_VERSION

# Which row of the privacy notice tells about which stored column (ADR 0002 section 9). A column of the schema that is in no row and is not
# listed in NOT_PERSONAL fails the test of this file, so a new column cannot be added without a line in the notice.
NOTICE_ROWS = {
    "account": ["users.id", "users.github_id", "users.login", "users.role", "users.github_created", "users.created", "users.last_signin",
                "role_cache.github_id", "role_cache.role"],
    "session": ["sessions.token_hash", "sessions.user_id", "sessions.created", "sessions.expires", "oauth_attempts.state_hash",
                "oauth_attempts.verifier", "oauth_attempts.expires", "oauth_attempts.used", "oauth_attempts.handle_hash", "oauth_attempts.lang"],
    "consent": ["consents.user_id", "consents.notice_version", "consents.at", "submissions.notice_version", "submissions.licence_at"],
    "submission": ["submissions.id", "submissions.user_id", "submissions.state", "submissions.workflow", "submissions.content_hash",
                   "submissions.scan_result", "submissions.created", "submissions.updated", "submissions.workflow_id", "submissions.returned_hash",
                   "submissions.claimed", "submissions.confirmed", "submissions.confirmed_by", "submissions.pr_number", "submissions.pr_branch",
                   "submissions.close_reason", "submissions.pr_fail", "submissions.pr_next", "submissions.pr_retry",
                   "pr_notes.submission_id", "pr_notes.kind", "pr_notes.note_id", "pr_notes.github_id", "pr_notes.body", "pr_notes.updated"],
    "review": ["reviews.id", "reviews.submission_id", "reviews.maintainer_id", "reviews.decision", "reviews.reason", "reviews.hash_approved",
               "reviews.at"],
    "reservation": ["reservations.workflow_id", "reservations.user_id", "reservations.expires", "workflow_owners.workflow_id",
                    "workflow_owners.owner_github_id"],
    "likes": ["likes.user_id", "likes.workflow_id", "favourites.user_id", "favourites.workflow_id"],
    "blocks": ["blocks.id_hash", "blocks.reason_code", "blocks.at", "deletions.id_hash", "deletions.at"],
    "audit": ["audit.id", "audit.at", "audit.actor", "audit.action", "audit.target"],
    "limits": ["rate_events.rule", "rate_events.key", "rate_events.at"],
}
# Tables with no data about a person: the public workflows' own index, the service's own state.
NOT_PERSONAL = {"published", "index_state", "intake_state", "maintainer_sync", "schema_migrations", "stray_check"}
POINTS = range(1, 11)                                      # the ten statements of the notice (ADR 0002 section 9)
STATES = ("draft", "pending", "returned", "scan_failed", "approved", "pr_open", "published", "closed", "withdrawn")
STATE_CLASS = {"draft": "draft", "pending": "wait", "returned": "you", "scan_failed": "you", "approved": "wait", "pr_open": "wait",
               "published": "done", "closed": "you", "withdrawn": "off"}
BANNERS = ("sign_in_failed", "unauthorized", "reauth_required", "forbidden", "roles_stale", "bad_origin", "bad_csrf", "rate_limited",
           "intake_paused", "queue_full", "account_too_new", "account_refused", "not_configured", "internal", "not_found")
NUMBER = re.compile(r"[0-9]{1,12}")
WORKFLOW_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")


class _Page(string.Template):
    idpattern = r"[a-z][a-z0-9_.]*"


class Markup:
    """Html that this module made from its own templates (the body of a page inside the layout). Never made from data."""
    def __init__(self, text):
        self.html = text


class _Fields:
    """`${app.x}` and `${notice.x}` are texts of ours; every other name is a value of the caller. All of it is escaped."""
    def __init__(self, lang, values):
        self.table, self.values = i18n.TEXT[lang], values

    def __getitem__(self, name):
        if name.startswith(("app.", "notice.")):
            return html.escape(self.table[name], quote=True)
        value = self.values[name]
        return value.html if isinstance(value, Markup) else html.escape(str(value), quote=True)


_cache = {}


def template(page_name, folder=TEMPLATES):
    key = (folder, page_name)
    if key not in _cache:
        with open(os.path.join(folder, page_name + ".html"), encoding="utf-8") as f:
            _cache[key] = _Page(f.read())
    return _cache[key]


def render(page_name, lang, *, folder=TEMPLATES, **values):
    """The names `page_name`, `lang` and `folder` are the function's own, so a template may not use them as fields."""
    return template(page_name, folder).substitute(_Fields(lang, values))


def many(page_name, lang, items):
    """One template for each of a list of dicts, joined (the rows of a list)."""
    return Markup("".join(render(page_name, lang, **item) for item in items))


def text(lang, key, **values):
    """A text of ours, not escaped: for a value that goes into `render` (which escapes it once)."""
    table = i18n.TEXT[lang]
    if values.get("n") == 1 and key + ".one" in table:
        key += ".one"
    return table[key].format(**values)


def choose_lang(environ):
    """`?lang=en|zh` first, then the first language of Accept-Language, else English. Nothing is stored."""
    asked = re.search(r"(?:^|&)lang=(en|zh)(?:&|$)", environ.get("QUERY_STRING", ""))
    if asked:
        return LANGS[asked.group(1)]
    first = re.match(r"\s*([A-Za-z]{2})", environ.get("HTTP_ACCEPT_LANGUAGE", ""))
    return LANGS.get(first.group(1).lower(), "en") if first else "en"


def day(stamp):
    return str(stamp or "")[:10]


# ---- who is looking -------------------------------------------------------------------------------------------------------------

class Viewer:
    def __init__(self, row, role, restricted, csrf, consented, session_created):
        self.id, self.github_id, self.login = row["id"], row["github_id"], row["login"]
        self.role, self.restricted, self.csrf, self.consented, self.session_created = role, restricted, csrf, consented, session_created
        self.last_signin = row["last_signin"]


def viewer(ctx):
    """The signed-in person, or None. A blocked person's session is for their own data only and ends after 12 hours (16.20)."""
    token = auth.read_cookie(ctx.environ, auth.SESSION_COOKIE)
    session = auth.find_session(ctx.db, token, ctx.now) if token else None
    if session is None:
        return None
    user = ctx.db.execute("SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    restricted = blocks.is_blocked(ctx.db, ctx.config.id_hash_key, user["github_id"])
    created = clock.seconds(session["created"])
    if restricted and ctx.now - created >= roles.YOUNG:
        return None
    last = ctx.db.execute("SELECT notice_version FROM consents WHERE user_id = ? ORDER BY at DESC, rowid DESC LIMIT 1", (user["id"],)).fetchone()
    ctx.user_id, ctx.session_token, ctx.session_hash = user["id"], token, session["token_hash"]
    return Viewer(user, roles.effective(ctx.db, user["github_id"], ctx.now), restricted, auth.csrf_token(ctx.config.address_key, token),
                  last is not None and last["notice_version"] == NOTICE_VERSION, created)


def explicit_lang(environ):
    """`en` or `zh` when the address names one (`?lang=`), else None: only then does the language travel on every link and redirect (nothing is stored)."""
    asked = re.search(r"(?:^|&)lang=(en|zh)(?:&|$)", environ.get("QUERY_STRING", ""))
    return asked.group(1) if asked else None


def with_lang(environ, where):
    chosen = explicit_lang(environ)
    if not chosen or "lang=" in where:
        return where
    return where + ("&" if "?" in where else "?") + "lang=" + chosen


def go(ctx, where):
    return Raw(302, [("Location", with_lang(ctx.environ, where))])


def member(ctx, restricted_ok=False, notice_ok=False):
    """(viewer, None), or (None, the redirect to send): signed out -> the sign-in page, a blocked person -> the account page, a person
    who has not read the current notice -> the notice."""
    v = viewer(ctx)
    if v is None:
        return None, go(ctx, "/signin")
    if v.restricted and not restricted_ok:
        return None, go(ctx, "/account")
    if not v.consented and not notice_ok and not (v.restricted and restricted_ok):       # a blocked person reaches their data without the notice
        return None, go(ctx, "/notice")
    return v, None


# ---- the frame of every page ----------------------------------------------------------------------------------------------------

MARK = ('<svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true" focusable="false"><rect width="26" height="26" rx="5" fill="#101415"/>'
        '<rect x="6" y="6" width="4" height="14" rx="1" fill="#ff7a4d"/><rect x="12" y="10" width="4" height="10" rx="1" fill="#ffb79c"/>'
        '<rect x="18" y="14" width="2" height="6" rx="1" fill="#525f5c"/></svg>')


def _other_link(ctx, lang):
    other = "zh" if lang == "en" else "en"
    rest = [p for p in ctx.environ.get("QUERY_STRING", "").split("&") if p and not p.startswith("lang=")]
    path = ctx.environ.get("PATH_INFO", "/") or "/"
    if not path.startswith("/") or path.startswith(("//", "/\\")):       # never an address that a browser reads as another site
        path = "/"
    return other, path + "?" + "&".join(rest + ["lang=" + other])


def banner_for(lang, code, ctx=None, **values):
    if code not in BANNERS and "app.err." + code not in i18n.TEXT[lang]:
        code = "internal"
    key = "app.err." + code
    values.setdefault("request_id", getattr(ctx, "request_id", "") if ctx else "")
    values.setdefault("n", 0)
    values.setdefault("days", "")
    return text(lang, key, **values)


def shell(ctx, v, lang, title, body, *, sub="", banner="", current="", wide=False):
    """The whole page. `title` is already text (escaped here once); `body` is Markup from our templates."""
    other, link = _other_link(ctx, lang)
    other_lang = LANGS[other]
    nav_items = [] if v and v.restricted else [("search", "/search")]
    nav_items += [("submit", "/submit"), ("mine", "/mine")] if v and not v.restricted else []
    if v and not v.restricted and v.role in ("maintainer", "admin"):
        nav_items.append(("queue", "/queue"))
    nav_items.append(("account", "/account") if v else ("signin", "/signin"))
    nav = "".join('<li><a href="%s"%s>%s</a></li>' % (href, ' aria-current="page"' if name == current else "",
                                                    html.escape(i18n.TEXT[lang]["app.nav." + name])) for name, href in nav_items)
    msgs = "".join(' data-%s="%s"' % (k.replace(".", "-").replace("_", "-")[4:], html.escape(v_, quote=True))
                   for k, v_ in i18n.TEXT[lang].items() if k.startswith(("app.err.", "app.js.")))
    site = ctx.config.site_url
    page = render("layout", lang, lang_code=lang, title=title, heading=title, csrf=v.csrf if v else "", mark=Markup(MARK),
                  who=Markup(render("who", lang, login=v.login) if v and not v.restricted else ""),
                  other_href=link, other_code=other_lang, other_name=i18n.TEXT[other_lang]["app.lang.self"],
                  nav=Markup(nav), banner=Markup(render("banner", lang, text=banner) if banner else ""),
                  sub=Markup("<p>%s</p>" % html.escape(sub) if sub else ""), body=body, wide=" wide" if wide else "", msgs=Markup(msgs),
                  hub=Markup(render("hublink", lang, href=site) if site else ""))
    chosen = explicit_lang(ctx.environ)
    if chosen:
        def carry(found):
            return 'href="%s"' % with_lang(ctx.environ, found.group(1))
        page = re.sub(r'href="(/(?!assets/|api/|auth/)[^"#]*)"', carry, page)
    return page


def view(ctx, v, lang, title, body, **more):
    """A finished answer: `title` is text."""
    page = shell(ctx, v, lang, title, body, **more)
    return Raw(200, [("Content-Type", "text/html; charset=utf-8"), ("Content-Language", lang)], page.encode("utf-8"))


def refused(ctx, v, lang, error, current=""):
    """A page for a code that stops the whole page (the banner of the design, section 2)."""
    code = error.code if isinstance(error, Reject) else "internal"
    if code in ("unauthorized", "reauth_required") and v is None:
        return go(ctx, "/signin")
    page = shell(ctx, v, lang, text(lang, "app.err." + code if "app.err." + code in i18n.TEXT[lang] else "app.err.internal", request_id=getattr(ctx, "request_id", ""), n=0, days=""),
                 Markup(""), banner=banner_for(lang, code, ctx), current=current)
    return Raw(ERRORS.get(code, 500), [("Content-Type", "text/html; charset=utf-8"), ("Content-Language", lang)], page.encode("utf-8"))


# ---- the pages ------------------------------------------------------------------------------------------------------------------

def signin(ctx):
    lang = choose_lang(ctx.environ)
    v = viewer(ctx)
    if v is not None:
        return go(ctx, "/account" if v.restricted else "/")
    error = ctx.query.get("error")
    banner = banner_for(lang, error, ctx) if error in ("sign_in_failed", "not_configured", "rate_limited") else ""
    return view(ctx, None, lang, text(lang, "app.signin.title"), Markup(render("signin", lang, lang_q="?lang=" + explicit_lang(ctx.environ) if explicit_lang(ctx.environ) else "")), sub=text(lang, "app.signin.sub"), banner=banner, current="signin")


def notice(ctx):
    """The page after a sign-in that found a new notice version: the notice itself, with Continue (which records the version)."""
    lang = choose_lang(ctx.environ)
    v = viewer(ctx)
    if v is None:
        return go(ctx, "/signin")
    return privacy_page(ctx, v, lang, changed=True)


def privacy(ctx):
    return privacy_page(ctx, viewer(ctx), choose_lang(ctx.environ), changed=False)


def privacy_page(ctx, v, lang, changed):
    table = i18n.TEXT[lang]
    rows = many("notice_row", lang, [{"key": key, "name": table["notice.row.%s.name" % key], "why": table["notice.row.%s.why" % key],
                                      "keep": table["notice.row.%s.keep" % key], "fields": ", ".join(NOTICE_ROWS[key])} for key in NOTICE_ROWS])
    points = many("notice_point", lang, [{"n": n, "h": table["notice.point.%d.h" % n], "p": table["notice.point.%d.p" % n]} for n in POINTS])
    panel = render("notice_changed", lang, version=NOTICE_VERSION) if changed else ""
    body = Markup(render("privacy", lang, rows=rows, points=points, draft=text(lang, "app.privacy.draft", v=NOTICE_VERSION), panel=Markup(panel)))
    return view(ctx, v, lang, text(lang, "app.privacy.title"), body, sub=text(lang, "app.privacy.sub"), current="")


def deleted(ctx):
    lang = choose_lang(ctx.environ)
    return view(ctx, None, lang, text(lang, "app.deleted.title"), Markup(render("deleted", lang)))


def _marks(ctx, v, lang, ids):
    """(likes, favourites) of the person among these workflow ids."""
    if v is None or not ids:
        return set(), set()
    out = []
    for table in ("likes", "favourites"):
        rows = ctx.db.execute("SELECT workflow_id FROM %s WHERE user_id = ? AND workflow_id IN (%s)" % (table, ",".join("?" * len(ids))), (v.id, *ids)).fetchall()
        out.append({r[0] for r in rows})
    return out


def search(ctx):
    lang = choose_lang(ctx.environ)
    v = viewer(ctx)
    if v is not None and v.restricted:
        return go(ctx, "/account")
    if v is not None and not v.consented:
        return go(ctx, "/notice")
    query = ctx.query.get("q")
    results, banner, shown = [], "", query is not None
    if shown:
        try:
            results = discover.search(ctx)[1]["results"]
        except Reject as error:
            banner, results = banner_for(lang, error.code, ctx), []
    liked, faved = _marks(ctx, v, lang, [r["id"] for r in results])
    site = ctx.config.site_url
    items = []
    for r in results:
        title = r["title"]["zh" if lang == "zh-Hant" else "en"]
        other = r["title"]["en" if lang == "zh-Hant" else "zh"]
        link = "%s/workflows/%s/" % (site, r["id"]) if site and WORKFLOW_ID.fullmatch(r["id"]) else ""
        marks = (render("marks", lang, id=r["id"], like_on="true" if r["id"] in liked else "false", fav_on="true" if r["id"] in faved else "false",
                        like=text(lang, "app.search.liked" if r["id"] in liked else "app.search.like"),
                        fav=text(lang, "app.search.faved" if r["id"] in faved else "app.search.fav"))
                 if v else render("marks_out", lang))
        items.append({"title": Markup(render("result_link", lang, href=link, title=title) if link else html.escape(title)), "other": other,
                      "other_lang": "en" if lang == "zh-Hant" else "zh-Hant", "industry": r["industry"],
                      "agents": text(lang, "app.search.agents", n=r["agents"]), "marks": Markup(marks)})
    count = text(lang, "app.search.n", n=len(results)) if results else (text(lang, "app.search.none") if shown and not banner else "")
    chosen = explicit_lang(ctx.environ)
    body = Markup(render("search", lang, q=query or "", lang_field=Markup('<input type="hidden" name="lang" value="%s">' % chosen if chosen else ""), count=count, rows=many("result", lang, items), has=Markup("<ul class=\"res\">%s</ul>" % many("result", lang, items).html) if items else Markup("")))
    return view(ctx, v, lang, text(lang, "app.search.title"), body, banner=banner, current="search")


def mine(ctx):
    lang = choose_lang(ctx.environ)
    v, redirect = member(ctx)
    if redirect:
        return redirect
    try:
        data = submissions.read_all(ctx)[1]
    except Reject as error:
        return refused(ctx, v, lang, error, "mine")
    rows, needs = [], 0
    for r in data["submissions"]:
        state, reason = r["state"], r["close_reason"]
        sid = str(r["id"])
        needs += state in ("returned", "scan_failed") or (state == "closed" and reason != "blocked")
        extra = ""
        if state == "returned":
            row = ctx.db.execute("SELECT reason FROM reviews WHERE submission_id = ? AND decision = 'return' ORDER BY id DESC LIMIT 1", (r["id"],)).fetchone()
            extra += render("why", lang, label=text(lang, "app.mine.reason"), body=row["reason"] if row else "")
        if state == "scan_failed":
            problems = json.loads(ctx.db.execute("SELECT scan_result FROM submissions WHERE id = ?", (r["id"],)).fetchone()[0] or "[]")
            extra += render("why", lang, label=text(lang, "app.mine.found"), body="; ".join("%s: %s" % (p.get("where", ""), p.get("message", "")) for p in problems))
        if state == "closed":
            key = "app.close." + (reason if reason in ("closed_unmerged", "publish_failed", "blocked") else "other")
            extra += render("why_plain", lang, body=text(lang, key))
        acts = ""
        if state in ("returned", "scan_failed", "closed") and reason != "blocked":
            acts += render("act_edit", lang, id=sid, label=text(lang, "app.mine.fix" if state == "scan_failed" else "app.mine.edit"))
        elif state == "draft":
            acts += render("act_edit", lang, id=sid, label=text(lang, "app.mine.edit_draft"))
        if state in submissions.WITHDRAWABLE:
            acts += render("act_withdraw", lang, id=sid)
        name = Markup(render("id_link", lang, id=sid, workflow=r["workflow_id"]) if state in ("draft", "returned", "scan_failed") else html.escape(r["workflow_id"] or ""))
        if state == "published" and ctx.config.site_url and WORKFLOW_ID.fullmatch(r["workflow_id"] or ""):
            name = Markup(render("hub_link", lang, href="%s/workflows/%s/" % (ctx.config.site_url, r["workflow_id"]), workflow=r["workflow_id"]))
        rows.append({"name": name, "when": "%s %s" % (text(lang, "app.when." + state), day(r["updated"])), "number": "#%s" % sid,
                     "cls": STATE_CLASS[state], "state": text(lang, "app.st." + state), "extra": Markup(extra), "acts": Markup('<div class="acts2">%s</div>' % acts if acts else "")})
    older = render("older", lang, before=data["next_before"]) if data["next_before"] else ""
    body = Markup(render("mine", lang, counter=Markup(render("counter", lang, label=text(lang, "app.mine.needs"), n=needs, cls="" if needs else " unlit")),
                         list=Markup("<ul class=\"rows\">%s</ul>" % many("mine_row", lang, rows).html if rows else render("empty", lang, text=text(lang, "app.mine.empty"))),
                         older=Markup(older)))
    return view(ctx, v, lang, text(lang, "app.mine.title"), body, current="mine", banner=banner_for(lang, "intake_paused", ctx) if limits.paused(ctx.db) else "")


def queue(ctx):
    lang = choose_lang(ctx.environ)
    v, redirect = member(ctx)
    if redirect:
        return redirect
    try:
        ctx.require_role("maintainer")
        data = review.read_list(ctx, None)[1]["queue"]
    except Reject as error:
        return refused(ctx, v, lang, error if error.code != "unauthorized" else Reject("forbidden"), "queue")
    mine_n = sum(1 for r in data if not r["own"])
    rows = []
    for r in data:
        contrib = text(lang, "app.queue.contrib", named=r["claimed"], confirmed=r["confirmed"]) if r["claimed"] else ""
        rows.append({"number": "#%d" % r["id"], "id": r["id"], "sent": "%s %s" % (text(lang, "app.queue.sent"), r["updated"][:16].replace("T", " ")),
                     "hash": r["content_hash"][:8], "contrib": Markup(render("span", lang, text=contrib) if contrib else ""),
                     "act": Markup(render("queue_review", lang, id=r["id"]) if not r["own"] else render("queue_own", lang)),
                     "idlink": Markup(render("queue_idlink", lang, id=r["id"]) if not r["own"] else html.escape("#%d" % r["id"]))})
    body = Markup(render("queue", lang, counter=Markup(render("counter", lang, label=text(lang, "app.queue.can"), n=mine_n, cls="" if mine_n else " unlit")),
                         lead=text(lang, "app.queue.lead", n=len(data)) if data else text(lang, "app.queue.empty"),
                         list=Markup("<ul class=\"rows\">%s</ul>" % many("queue_row", lang, rows).html if rows else "")))
    return view(ctx, v, lang, text(lang, "app.queue.title"), body, current="queue")


def review_page(ctx):
    lang = choose_lang(ctx.environ)
    v, redirect = member(ctx)
    if redirect:
        return redirect
    sid = ctx.route_args[0]
    try:
        ctx.require_role("maintainer")
        one = review.read_one(ctx, sid)[1]
        row = ctx.db.execute("SELECT updated FROM submissions WHERE id = ?", (one["id"],)).fetchone()
        own = ctx.db.execute("SELECT 1 FROM submissions s JOIN users u ON u.id = s.user_id WHERE s.id = ? AND u.github_id = ?", (one["id"], v.github_id)).fetchone()
    except Reject as error:
        return refused(ctx, v, lang, error if error.code != "unauthorized" else Reject("forbidden"), "queue")
    pending = one["state"] == "pending"
    claims = many("claim", lang, [{"n": text(lang, "app.review.claim", n=c["index"] + 1), "index": c["index"], "cls": "done" if c["confirmed"] else "off",
                                   "state": text(lang, "app.review.confirmed" if c["confirmed"] else "app.review.unconfirmed"),
                                   "button": Markup("" if c["confirmed"] or not pending else render("claim_button", lang, index=c["index"], label=text(lang, "app.review.confirm")))}
                                  for c in one["claimed"]])
    framed = {k: Markup(render_framed(s)) for k, s in one["view"].items()}
    body = Markup(render("review", lang, id=one["id"], hash=one["content_hash"], en=framed["en"], zh=framed["zh"],
                         en_name=i18n.EN["app.lang.self"], zh_name=i18n.ZH["app.lang.self"],
                         claims=Markup(render("claims", lang, items=claims) if one["claimed"] else ""),
                         decide=Markup(render("decide", lang, id=one["id"], hash=one["content_hash"]) if pending and not own else "")))
    return view(ctx, v, lang, text(lang, "app.review.title", id=one["id"]), body, sub=text(lang, "app.review.sent", when=str(row["updated"])[:16].replace("T", " ")), current="queue", wide=True)


def render_framed(framed):
    """The framed view as lines: the first and last (the notice and the BEGIN/END lines) are the frame's own, the rest is data. Every
    line is escaped; the frame's own lines get the class of the design."""
    out = []
    lines = framed.split("\n") if isinstance(framed, str) else list(framed)
    for line in lines:
        edge = not line.startswith("| ")                 # a line of the stranger's text always starts with "| " (aiseo.frame)
        out.append('<span class="edge">%s</span>' % html.escape(line, quote=True) if edge else html.escape(line, quote=True))
    return "\n".join(out)


def account(ctx):
    lang = choose_lang(ctx.environ)
    v, redirect = member(ctx, restricted_ok=True)
    if redirect:
        return redirect
    try:
        preview = accounts.preview(ctx)[1]
    except Reject as error:
        return refused(ctx, v, lang, error, "account")
    consent = ctx.db.execute("SELECT notice_version, at FROM consents WHERE user_id = ? ORDER BY at DESC, rowid DESC LIMIT 1", (v.id,)).fetchone()
    removed, stays, record = preview["removed"], preview["stays_public"], preview["stays_on_record"]
    gone = [text(lang, "app.account.gone1"), text(lang, "app.account.gone2"), text(lang, "app.account.gone3", n=removed["submissions"]), text(lang, "app.account.gone4")]
    keep = []
    if stays["published"]:
        keep.append(text(lang, "app.account.stays1", n=stays["published"]))
    if stays["open_pull_requests"]:
        keep.append(text(lang, "app.account.stays2", n=stays["open_pull_requests"]))
    if stays["owned_workflows"]:
        keep.append(text(lang, "app.account.stays3", n=stays["owned_workflows"]))
    keep.append(text(lang, "app.account.stays4"))
    kept = [text(lang, "app.account.record1")] + ([text(lang, "app.account.record2")] if record["approvals_of_maintainers"] else [])
    li = lambda items: Markup("".join("<li>%s</li>" % html.escape(i) for i in items))
    body = Markup(render("account", lang, login=v.login, role=text(lang, "app.account.role." + v.role), last=day(v.last_signin) or "-",
                         accepted=text(lang, "app.account.version", v=consent["notice_version"], date=day(consent["at"])) if consent else "-",
                         restricted=Markup(render("restricted", lang) if v.restricted else ""), gone=li(gone), stays=li(keep), kept=li(kept),
                         login_value=v.login))
    return view(ctx, v, lang, text(lang, "app.account.title"), body, banner=banner_for(lang, "account_refused", ctx) if v.restricted else "", current="account")


def submit(ctx):
    lang = choose_lang(ctx.environ)
    v, redirect = member(ctx)
    if redirect:
        return redirect
    sid = ctx.route_args[0] if ctx.route_args else ""
    if sid and not NUMBER.fullmatch(sid):
        return refused(ctx, v, lang, Reject("not_found"), "submit")
    own = ctx.db.execute("SELECT workflow_id FROM submissions WHERE id = ? AND user_id = ?", (int(sid), v.id)).fetchone() if sid else None
    if sid and own is None:
        return refused(ctx, v, lang, Reject("not_found"), "submit")
    industries = many("option", lang, [{"value": i, "label": i} for i in submissions.schema.INDUSTRIES])
    schema = submissions.schema

    def pair(key, label, path, area, limit):
        controls = {l: Markup(render("f_area" if area else "f_input", lang, key=key, l=l, path=path, max=limit)) for l in ("en", "zh")}
        return Markup(render("f_pair", lang, key=key, label=label, max=limit, en_name=i18n.EN["app.lang.self"], zh_name=i18n.ZH["app.lang.self"],
                             control_en=controls["en"], control_zh=controls["zh"]))
    t = lambda key: text(lang, key)
    role = render("t_role", lang, does=pair("roles-__N__-does", t("app.submit.does"), "roles.__N__.does", True, schema.DOES))
    handoff = render("t_handoff", lang, text=pair("handoff-__N__-text", t("app.submit.handoff_text"), "handoff.__N__.text", False, schema.STEP))
    card = render("t_card", lang, title=pair("cards-__N__-title", t("app.submit.card_title"), "cards.__N__.title", False, schema.CARD_TITLE),
                  body=pair("cards-__N__-text", t("app.submit.card_text"), "cards.__N__.text", True, schema.CARD_TEXT))
    body = Markup(render("submit", lang, account=v.id, sid=sid, wid=own["workflow_id"] if own else "", industries=industries, notice=NOTICE_VERSION, notice_link=text(lang, "app.submit.notice_link", v=NOTICE_VERSION),
                         title=pair("title", t("app.submit.title_f"), "title", False, schema.TITLE),
                         summary=pair("summary", t("app.submit.summary_f"), "summary", True, schema.SUMMARY),
                         t_role=Markup(role), t_handoff=Markup(handoff), t_card=Markup(card)))
    return view(ctx, v, lang, text(lang, "app.submit.title"), body, sub=text(lang, "app.submit.sub"), current="submit",
                banner=banner_for(lang, "intake_paused", ctx) if limits.paused(ctx.db) else "")


def not_found(ctx):
    """A page that is not there, for a person at the address bar: the same frame, not a line of JSON."""
    return refused(ctx, None, choose_lang(ctx.environ), Reject("not_found"))


def asset(ctx):
    name = ctx.route_args[0]
    path = os.path.join(STATIC, name)
    if not FILE.fullmatch(name) or not os.path.isfile(path) or os.path.splitext(name)[1] not in TYPES:
        raise Reject("not_found")
    with open(path, "rb") as f:
        data = f.read()
    return Raw(200, [("Content-Type", TYPES[os.path.splitext(name)[1]])], data)


ROUTES = {
    ("GET", "/"): Route(search, False),
    ("GET", "/search"): Route(search, False),
    ("GET", "/signin"): Route(signin, False),
    ("GET", "/notice"): Route(notice, False),
    ("GET", "/privacy"): Route(privacy, False),
    ("GET", "/deleted"): Route(deleted, False),
    ("GET", "/mine"): Route(mine, False),
    ("GET", "/queue"): Route(queue, False),
    ("GET", "/queue/{id}"): Route(review_page, False),
    ("GET", "/account"): Route(account, False),
    ("GET", "/submit"): Route(submit, False),
    ("GET", "/submit/{id}"): Route(submit, False),
    ("GET", "/assets/{name}"): Route(asset, False),
}
