"""Sign-in, who am I, sign-out (SPEC 16.5)."""
from . import accounts, auth, blocks, clock, discover, github, pages, review, roles, submissions
from .app import Raw, Reject, Route


def _clear(name):
    return auth.cookie(name, "deleted", 0)


def _need_sign_in(ctx, headers=()):
    if not ctx.config.sign_in:
        raise Reject("not_configured", headers)


def start(ctx):
    """GET /auth/github: a one-time attempt kept on the server, a handle for this browser, then GitHub."""
    _need_sign_in(ctx)
    ctx.limit("signin")
    state, handle, (verifier, challenge) = auth.new_token(), auth.new_token(), auth.pkce()
    ctx.db.execute("DELETE FROM oauth_attempts WHERE expires < ?", (clock.iso(ctx.now),))
    lang = ctx.query.get("lang")        # the language of the page the person pressed the button on comes back with them (en or zh, nothing else is kept)
    ctx.db.execute("INSERT INTO oauth_attempts (state_hash, verifier, expires, used, handle_hash, lang) VALUES (?, ?, ?, 0, ?, ?)",
                   (auth.digest(state), verifier, clock.iso(ctx.now + auth.ATTEMPT), auth.digest(handle), lang if lang in ("en", "zh") else None))
    return Raw(302, [("Location", github.authorize_url(ctx.config, state, challenge)),
                     auth.cookie(auth.STATE_COOKIE, handle, auth.ATTEMPT)])


def callback(ctx):
    """GET /auth/github/callback: every failure is the same answer, and the state is used up first whatever happens."""
    clear = [_clear(auth.STATE_COOKIE)]
    _need_sign_in(ctx, clear)
    try:
        ctx.limit("signin")
    except Reject as limited:
        raise Reject(limited.code, limited.headers + clear)
    query, handle = ctx.query, auth.read_cookie(ctx.environ, auth.STATE_COOKIE)
    code, state = query.get("code"), query.get("state")
    if not code or not state or not handle:
        raise Reject("sign_in_failed", clear)
    row = ctx.db.execute("SELECT verifier, expires, handle_hash, lang FROM oauth_attempts WHERE state_hash = ?", (auth.digest(state),)).fetchone()
    taken = ctx.db.execute("UPDATE oauth_attempts SET used = 1 WHERE state_hash = ? AND used = 0", (auth.digest(state),)).rowcount
    if row is None or taken != 1 or ctx.now >= clock.seconds(row["expires"]) or not auth.same(row["handle_hash"], auth.digest(handle)):
        raise Reject("sign_in_failed", clear)
    try:
        token = github.exchange(ctx.config, code, row["verifier"])
        number, login, created = github.user(ctx.config, token)
    except github.Upstream:
        raise Reject("sign_in_failed", clear)
    finally:
        token = None                    # read once and dropped: it is not stored, and nothing below uses it
    ctx.db.execute("DELETE FROM oauth_attempts WHERE state_hash = ?", (auth.digest(state),))
    restricted = blocks.is_blocked(ctx.db, ctx.config.id_hash_key, number)    # a blocked person gets a session too, but only for their own data (16.20)
    now = clock.iso(ctx.now)
    ctx.db.execute("INSERT INTO users (github_id, login, github_created, created, last_signin) VALUES (?, ?, ?, ?, ?) "
                   "ON CONFLICT(github_id) DO UPDATE SET login = excluded.login, last_signin = excluded.last_signin",
                   (number, login, created, now, now))
    user = ctx.db.execute("SELECT id FROM users WHERE github_id = ?", (number,)).fetchone()["id"]
    old = auth.read_cookie(ctx.environ, auth.SESSION_COOKIE)
    if old:
        auth.end_session(ctx.db, old)                           # a new session id after sign-in: nothing carries over
    session = auth.create_session(ctx.db, user, ctx.now)
    ctx.user_id = user
    where = _after_sign_in(ctx, user, restricted)
    if row["lang"]:
        where += "?lang=" + row["lang"]
    return Raw(302, [("Location", where), auth.cookie(auth.SESSION_COOKIE, session, auth.HARD), _clear(auth.STATE_COOKIE)])


def _after_sign_in(ctx, user, restricted):
    """Where the browser goes. Signing in does not record a consent: a person who has not read the current notice (new, or a new
    version) goes to it first and records it with its Continue button (`POST /api/consent`). A blocked person goes to the account page,
    which tells them what they can still do and needs no consent for it."""
    if restricted:
        return "/account"
    return "/" if auth.consented(ctx.db, user) else "/notice"


def consent(ctx):
    """POST /api/consent {notice_version}: the person has read the notice of that version (the page after a sign-in that found a new one)."""
    body = ctx.json
    if not isinstance(body, dict) or set(body) != {"notice_version"} or body["notice_version"] != submissions.NOTICE_VERSION:
        raise Reject("notice_required")
    last = ctx.db.execute("SELECT notice_version FROM consents WHERE user_id = ? ORDER BY at DESC, rowid DESC LIMIT 1", (ctx.user_id,)).fetchone()
    if last is None or last["notice_version"] != submissions.NOTICE_VERSION:
        ctx.db.execute("INSERT INTO consents (user_id, notice_version, at) VALUES (?, ?, ?)", (ctx.user_id, submissions.NOTICE_VERSION, clock.iso(ctx.now)))
    return 200, {"notice_version": submissions.NOTICE_VERSION}


def me(ctx):
    row = ctx.db.execute("SELECT id, login, github_id FROM users WHERE id = ?", (ctx.user_id,)).fetchone()
    return 200, {"id": row["id"], "login": row["login"], "role": roles.effective(ctx.db, row["github_id"], ctx.now),
                 "csrf_token": auth.csrf_token(ctx.config.address_key, ctx.session_token)}


def logout(ctx):
    auth.end_session(ctx.db, ctx.session_token)
    ctx.headers.append(_clear(auth.SESSION_COOKIE))
    return 200, {"signed_out": True}


def logout_all(ctx):
    auth.end_all(ctx.db, ctx.user_id)
    ctx.headers.append(_clear(auth.SESSION_COOKIE))
    return 200, {"signed_out": True}


ROUTES = {
    ("GET", "/auth/github"): Route(start, False),
    ("GET", "/auth/github/callback"): Route(callback, False),
    ("GET", "/api/me"): Route(me),
    ("POST", "/api/logout"): Route(logout, allow_blocked=True),
    ("POST", "/api/logout-all"): Route(logout_all, allow_blocked=True),
    ("POST", "/api/consent"): Route(consent, allow_blocked=True),
    **submissions.ROUTES,
    **review.ROUTES,
    **discover.ROUTES,
    **accounts.ROUTES,
    **pages.ROUTES,
}
