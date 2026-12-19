"""The two calls to GitHub that sign-in needs, outgoing only (SPEC 16.5). The access token is read once and handed back to
the caller, who drops it: it is never stored or logged."""
import json
import re
import urllib.error
import urllib.parse
import urllib.request

from . import clock

LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")


class Upstream(Exception):
    """GitHub did not answer as expected. Carries no text of its answer."""


def authorize_url(cfg, state, challenge):
    query = urllib.parse.urlencode({"client_id": cfg.oauth_client_id, "redirect_uri": cfg.oauth_redirect, "state": state,
                                    "code_challenge": challenge, "code_challenge_method": "S256"})
    return "%s/login/oauth/authorize?%s" % (cfg.github_url, query)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None             # a 3xx is a failure: the access token and the client password are never sent anywhere else


def _call(request):
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=10) as answer:
            if answer.status != 200:
                raise Upstream()
            data = json.loads(answer.read(65536).decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError, RecursionError):
        raise Upstream()
    if not isinstance(data, dict):
        raise Upstream()
    return data


def exchange(cfg, code, verifier):
    """The access token for a code. The redirect address sent is the configured one, never one from a request."""
    form = urllib.parse.urlencode({"client_id": cfg.oauth_client_id, "client_secret": cfg.oauth_client_secret, "code": code,
                                   "redirect_uri": cfg.oauth_redirect, "code_verifier": verifier}).encode()
    data = _call(urllib.request.Request(cfg.github_url + "/login/oauth/access_token", data=form,
                                        headers={"Accept": "application/json"}))
    token = data.get("access_token")
    if not isinstance(token, str) or not token or len(token) > 512:
        raise Upstream()
    return token


def user(cfg, token):
    """(numeric id, login, account creation time as UTC text) of the signed-in person, checked for shape."""
    data = _call(urllib.request.Request(cfg.github_api_url + "/user", headers={"Accept": "application/json", "Authorization": "Bearer " + token}))
    number, login, created = data.get("id"), data.get("login"), data.get("created_at")
    if type(number) is not int or not 0 < number < 10 ** 15 or not isinstance(login, str) or not LOGIN.fullmatch(login):
        raise Upstream()
    try:
        clock.seconds(created)
    except (TypeError, ValueError):
        raise Upstream()
    return number, login, created
