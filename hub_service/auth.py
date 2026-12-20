"""Sessions, cookies, PKCE and the CSRF token (SPEC 16.5). A cookie holds only a random handle; the database is the truth."""
import base64
import hashlib
import hmac
import secrets

from . import clock

SESSION_COOKIE = "__Host-hub_session"
STATE_COOKIE = "__Host-hub_oauth"
IDLE = 14 * 86400           # a session lives 14 days from its last use ...
HARD = 30 * 86400           # ... and never more than 30 days from sign-in
ATTEMPT = 600               # a sign-in attempt lives 10 minutes


def new_token():
    return secrets.token_urlsafe(32)        # 256 bits


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def pkce():
    """(verifier, S256 challenge)."""
    verifier = secrets.token_urlsafe(48)
    return verifier, base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def cookie(name, value, max_age):
    """The only shape a cookie of this service has: `__Host-` (so Secure, Path=/, no Domain), HttpOnly, SameSite=Lax."""
    return ("Set-Cookie", "%s=%s; Max-Age=%d; Path=/; Secure; HttpOnly; SameSite=Lax" % (name, value, max_age))


def read_cookie(environ, name):
    """The value of the one cookie called `name`; None when absent or sent twice."""
    found = [part.split("=", 1)[1].strip() for part in environ.get("HTTP_COOKIE", "").split(";")
             if part.strip().startswith(name + "=")]
    return found[0] if len(found) == 1 and found[0] else None


def csrf_token(address_key, token):
    """A value for this session only, sent back in a header (never in a cookie)."""
    key = hmac.new(address_key.encode(), b"csrf", hashlib.sha256).digest()
    return hmac.new(key, digest(token).encode(), hashlib.sha256).hexdigest()


def create_session(conn, user_id, now):
    token = new_token()
    conn.execute("INSERT INTO sessions (token_hash, user_id, created, expires) VALUES (?, ?, ?, ?)",
                 (digest(token), user_id, clock.iso(now), clock.iso(now + IDLE)))
    return token


def consented(conn, user_id):
    """The person's last recorded consent is to the notice version that is current."""
    from . import submissions
    last = conn.execute("SELECT notice_version FROM consents WHERE user_id = ? ORDER BY at DESC, rowid DESC LIMIT 1", (user_id,)).fetchone()
    return last is not None and last["notice_version"] == submissions.NOTICE_VERSION


def find_session(conn, token, now):
    """The session row for this cookie value, slid forward by use; None (and the row deleted) when it is over."""
    row = conn.execute("SELECT token_hash, user_id, created, expires FROM sessions WHERE token_hash = ?", (digest(token),)).fetchone()
    if row is None:
        return None
    created = clock.seconds(row["created"])
    if now >= clock.seconds(row["expires"]) or now >= created + HARD:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
        return None
    slid = min(now + IDLE, created + HARD)
    if slid - clock.seconds(row["expires"]) >= 3600:         # not a write on every request
        conn.execute("UPDATE sessions SET expires = ? WHERE token_hash = ?", (clock.iso(slid), row["token_hash"]))
    return row


def end_session(conn, token):
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (digest(token),))


def end_all(conn, user_id):
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
