"""The app's HTML pages (SPEC 16.20): templates read once from `hub_service/templates/`, texts from the i18n tables, files of the page from
`hub_service/static/`. **Every value that is not our own template or text is escaped** (`render`), nothing is inline (CSP, 16.2), and
the page of a person's own data is never cached (the security headers of every answer)."""
import html
import os
import re
import string

from caimander import i18n

from . import submissions
from .app import Raw, Reject, Route

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES, STATIC = os.path.join(HERE, "templates"), os.path.join(HERE, "static")
LANGS = {"en": "en", "zh": "zh-Hant"}                    # the `?lang=` value and Accept-Language prefix -> the table
TYPES = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".ico": "image/x-icon", ".woff2": "font/woff2"}
FILE = re.compile(r"[a-z0-9][a-z0-9._-]*")
NOTICE_VERSION = submissions.NOTICE_VERSION

# Which row of the privacy notice tells about which stored column (ADR 0002 section 9). A column of the schema that is in no row and is not
# listed in NOT_PERSONAL fails the test of this file, so a new column cannot be added without a line in the notice.
NOTICE_ROWS = {
    "account": ["users.id", "users.github_id", "users.login", "users.role", "users.github_created", "users.created", "users.last_signin",
                "role_cache.github_id", "role_cache.role"],
    "session": ["sessions.token_hash", "sessions.user_id", "sessions.created", "sessions.expires", "oauth_attempts.state_hash",
                "oauth_attempts.verifier", "oauth_attempts.expires", "oauth_attempts.used", "oauth_attempts.handle_hash"],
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


class _Page(string.Template):
    idpattern = r"[a-z][a-z0-9_.]*"


class _Fields:
    """`${page.x}` and `${notice.x}` are texts of ours; every other name is a value of the caller. All of it is escaped."""
    def __init__(self, lang, values):
        self.table, self.values = i18n.TEXT[lang], values

    def __getitem__(self, name):
        if name.startswith(("page.", "notice.")):
            return html.escape(self.table[name], quote=True)
        value = self.values[name]
        return value.html if isinstance(value, Markup) else html.escape(str(value), quote=True)


class Markup:
    """Html that this module made from its own templates (the body of a page inside the layout). Never made from data."""
    def __init__(self, text):
        self.html = text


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


def choose_lang(environ):
    """`?lang=en|zh` first, then the first language of Accept-Language, else English. Nothing is stored."""
    asked = re.search(r"(?:^|&)lang=(en|zh)(?:&|$)", environ.get("QUERY_STRING", ""))
    if asked:
        return LANGS[asked.group(1)]
    first = re.match(r"\s*([A-Za-z]{2})", environ.get("HTTP_ACCEPT_LANGUAGE", ""))
    return LANGS.get(first.group(1).lower(), "en") if first else "en"


def page(ctx, page_name, title_key, **values):
    """A whole page: `name` rendered into the layout, with the language of the request."""
    lang = choose_lang(ctx.environ)
    body = render(page_name, lang, **values)
    text = render("layout", lang, title=i18n.TEXT[lang][title_key], body=Markup(body), lang_code=lang, other="zh" if lang == "en" else "en")
    return Raw(200, [("Content-Type", "text/html; charset=utf-8"), ("Content-Language", lang)], text.encode("utf-8"))


def home(ctx):
    return page(ctx, "home", "page.home.title")


def privacy(ctx):
    lang = choose_lang(ctx.environ)
    table = i18n.TEXT[lang]
    rows = "".join(render("notice_row", lang, key=key, name=table["notice.row.%s.name" % key], why=table["notice.row.%s.why" % key],
                          keep=table["notice.row.%s.keep" % key], fields=", ".join(NOTICE_ROWS[key])) for key in NOTICE_ROWS)
    points = "".join(render("notice_point", lang, text=table["notice.point.%d" % n]) for n in POINTS)
    return page(ctx, "privacy", "page.privacy.title", rows=Markup(rows), points=Markup(points), version=NOTICE_VERSION)


def asset(ctx):
    name = ctx.route_args[0]
    path = os.path.join(STATIC, name)
    if not FILE.fullmatch(name) or not os.path.isfile(path) or os.path.splitext(name)[1] not in TYPES:
        raise Reject("not_found")
    with open(path, "rb") as f:
        data = f.read()
    return Raw(200, [("Content-Type", TYPES[os.path.splitext(name)[1]])], data)


ROUTES = {
    ("GET", "/"): Route(home, False),
    ("GET", "/privacy"): Route(privacy, False),
    ("GET", "/assets/{name}"): Route(asset, False),
}
