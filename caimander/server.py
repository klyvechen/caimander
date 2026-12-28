"""HTTP server: GET /b/<token>/ and /b/<token>/p/<project> (screenshots under s/), and one POST, /b/<token>/answer, which
files the user's answer to a waiting card (SPEC 13.1). A GET files no answer. An explicit overview view can set a preference cookie.

With local_no_token, the same paths without /b/<token> for requests from and addressed to this machine.
"""
from functools import lru_cache
import hmac
import re
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import json
import subprocess
from datetime import datetime
from urllib.parse import parse_qs

from . import answers, board, code_version, i18n, images, notify, usage, waiting
from .collect import collect
from .config import BOARD_VIEWS, reply_link
from .guard import limits
from .i18n import t
from .spec import ask_hash
from .spec import NAME, SHOT_NAME

TOKEN_PATH = "~/.config/caimander/token"
CACHE_SECONDS = 20
CODE_CHECK = 10  # seconds between two looks at the program files
LOCAL = ("127.0.0.1", "::1")
FORWARDING = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded", "x-real-ip", "via", "cf-connecting-ip")
# and every Tailscale-* header: a proxy made this request


def forwarded(headers):
    """True when a reverse proxy (Tailscale Serve, a tunnel) sent the request: its source is this machine, but the person is not."""
    return any(name.lower() in FORWARDING or name.lower().startswith("tailscale-") for name in headers.keys())
TS_HOST = re.compile(r"[a-z0-9.-]+\.ts\.net(:[0-9]{1,5})?")
MAX_FAILURES = 20  # per source address within WINDOW seconds
WINDOW = 60
def _icons():
    """The board's own mark, the same for every reader: outside the link, so no address or page element names the token."""
    out = {}
    for name, kind in (("icon.svg", "image/svg+xml"), ("apple-touch-icon.png", "image/png")):
        with open(os.path.join(os.path.dirname(__file__), name), "rb") as f:
            out["/" + name] = (kind, f.read())
    return out


ICONS = _icons()
HEADERS = (
    ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; img-src 'self'"),
    # Keep Origin on local form POSTs without sending the secret link to other sites.
    ("Referrer-Policy", "same-origin"),
    ("X-Robots-Tag", "noindex"),
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
    ("Cross-Origin-Resource-Policy", "same-origin"),  # no other site may embed a page or screenshot
)


def load_token(path=TOKEN_PATH):
    """Read the link token, creating it (256 bit, mode 0600) on first start."""
    path = os.path.expanduser(path)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    os.chmod(path, 0o600)
    with open(path, encoding="ascii") as f:
        token = f.read().strip()
    if len(token) < 43:
        raise ValueError(t("token.short", path=path))
    return token


class Board:
    """What the handler needs: the token, the cached data and the failure counts."""

    def __init__(self, config, token):
        self.config, self.token = config, token
        i18n.set_lang(config.lang)
        self.lock = threading.Lock()
        self.data, self.usage, self.read_at = None, None, 0.0
        self.failures = {}
        self.started, self.notified = time.time(), False
        self.tokens = answers.Tokens()
        self.jumps = {}
        self.answering = threading.Lock()   # one answer at a time: this server is the only process that files them
        self.tell = answers.tell     # replaced in tests
        self.fresh = lambda: collect(self.config)
        self.code, self.code_checked, self.code_changed = code_version.fingerprint(), time.monotonic(), False

    def collected(self):
        with self.lock:
            if self.data is None or time.monotonic() - self.read_at > CACHE_SECONDS:
                self.data = collect(self.config)
                try:
                    waiting.observe(self.data)
                except Exception:
                    pass  # A failed age cache must never prevent a page load.
                usage.refresh_remotes(self.config)  # in the background; shows on a later load
                self.usage = usage.safe_update(self.data, self.config)
                self.read_at = time.monotonic()
            return self.data, self.with_stall(self.usage)

    def restart_needed(self):
        """True once the program's files differ from what this board loaded (checked at most every 10 seconds; stays true)."""
        with self.lock:
            if not self.code_changed and time.monotonic() - self.code_checked >= CODE_CHECK:
                self.code_checked = time.monotonic()
                self.code_changed = code_version.fingerprint() != self.code
            return self.code_changed

    def stall(self, now=None):
        """Seconds the guard's data has stood still (None: it is fine, or the guard is off). Read from the file itself,
        so it holds when a scan fails or hangs."""
        if not self.config.guard.enabled:
            return None
        return limits.stalled(limits.LIMITS, self.config.guard.max_age, time.time() if now is None else now, self.started)

    def with_stall(self, summary):
        stall = self.stall()
        return summary._replace(guard_stale=stall) if stall is not None and summary is not None else summary

    def watch(self, now=None, send=notify.send):
        """One check: tell the user once when the guard's data has stopped, and again only after it has come back."""
        stall = self.stall(now)
        if stall is None:
            self.notified = False
        elif not self.notified:
            i18n.set_lang(self.config.lang)
            self.notified = bool(send(t("guard.notify.stalled" if stall >= 0 else "guard.notify.off", minutes=stall // 60)))
        return self.notified

    def keep_watching(self):
        while True:
            try:
                self.watch()
            except Exception:  # a failed check must not end the loop
                pass
            time.sleep(min(60, self.config.guard.max_age / 3))

    def keep_chef_watch(self):
        from . import chef_watch
        while True:
            try:
                chef_watch.run(self.config, wait=False)
            except Exception:  # one failed check must not end the loop
                pass
            time.sleep(self.config.chef_watch.every)

    def keep_blocked_notify(self):
        from . import blocked_notify
        while True:
            try:
                blocked_notify.run(self.config, wait=False)
            except Exception:  # one failed check must not end the loop
                pass
            time.sleep(blocked_notify.EVERY)

    def keep_fresh(self):
        while True:
            try:
                self.collected()
            except Exception:  # one failed scan must not end the loop; the guard goes stale and lets everything through
                pass
            time.sleep(min(CACHE_SECONDS, self.config.guard.max_age / 3))

    def reply(self, project, task=None):
        return reply_link(self.config, project, task)

    def shot_urls(self, data, base):
        """For board's urls=: addresses of the listed screenshots that can really be served."""
        if not self.config.images:
            return board.no_shots
        directories = self._directories(data)

        def urls(task):
            directory = directories.get((task["machine"], task["agent"]))
            if not directory:
                return []
            return ["%ss/%s/%s/%s" % (base, task["agent"], task["id"], name)
                    for name in task["shots"]
                    if images.read(directory, task["agent"], task["id"], name,
                                   self.config.image_max_kb * 1024, head_only=True)]

        return urls

    def _directories(self, data):
        # Only this machine: a snapshot from elsewhere has no local directory.
        return {(a.machine, a.agent): a.directory for a in data.agents if a.directory and not a.error}

    def shot(self, agent, task_id, name):
        """(content type, bytes) for a screenshot that a file read this time lists, else None."""
        if not (self.config.images and NAME.fullmatch(agent) and NAME.fullmatch(task_id)
                and SHOT_NAME.fullmatch(name)):
            return None
        data, _ = self.collected()
        for a in data.agents:
            if a.agent == agent and a.directory and not a.error:
                if any(t["id"] == task_id and name in t["shots"] for t in a.tasks):
                    raw = images.read(a.directory, agent, task_id, name, self.config.image_max_kb * 1024)
                    return images.clean(raw) if raw else None
        return None

    def failed(self, source):
        """Record a wrong link; True when this source should be slowed down."""
        now = time.monotonic()
        with self.lock:
            if len(self.failures) > 1000:
                self.failures.clear()
            recent = [t for t in self.failures.get(source, []) if now - t < WINDOW]
            self.failures[source] = (recent + [now])[-MAX_FAILURES - 1:]
            return len(recent) >= MAX_FAILURES

    def addressed_here(self, source, hosts, port, proxied=False):
        """A request from this machine that also names this machine: a rebound domain name does not, and neither does one that
        a reverse proxy on this machine passed on with a Host of its reader's choosing."""
        return (source in LOCAL and not proxied and len(hosts) == 1
                and hosts[0] in ("127.0.0.1:%d" % port, "localhost:%d" % port, "[::1]:%d" % port))

    def via_tailscale(self, source, hosts, logins, funnel):
        """Tailscale Serve runs on this machine and adds the login of the tailnet account; Funnel adds none."""
        return (bool(self.config.tailnet_logins) and source in LOCAL and not funnel
                and len(logins) == 1 and logins[0] in self.config.tailnet_logins
                and len(hosts) == 1 and TS_HOST.fullmatch(hosts[0]) is not None)

    def link(self, path, source, hosts, port, logins, funnel, proxied=False):
        """(base, rest) for a path that may be served: a right token, or the local or tailnet way in; else (None, status)."""
        parts = path.split("/")  # "", "b", token, then "", "p"/project or "s"/agent/task/name
        if (len(parts) >= 4 and parts[:2] == ["", "b"]
                and hmac.compare_digest(parts[2].encode("utf-8", "replace"), self.token.encode())):
            # A right token is always served: behind a tunnel everyone shares one source address.
            return "/b/%s/" % self.token, parts[3:]
        if self.config.local_no_token and len(parts) >= 2 and parts[0] == "" and parts[1] != "b":
            if not self.addressed_here(source, hosts, port, proxied):
                return None, 404  # no secret to guess here, so nothing to slow down
            return "/", parts[1:]
        if (len(parts) >= 2 and parts[0] == "" and parts[1] != "b"
                and self.via_tailscale(source, hosts, logins, funnel)):
            return "/", parts[1:]
        return None, (429 if self.failed(source) else 404)

    def destinations(self, base, view="one", method="all", redirect=False):
        # Bound the cache by pages, so a long queue cannot evict its own Skip link.
        key = secrets.token_hex(8)
        anchors = {}

        def link(anchor):
            with self.lock:
                if not anchors:
                    if len(self.jumps) >= 500:
                        self.jumps.pop(next(iter(self.jumps)))
                    self.jumps[key] = anchors
                index = str(len(anchors))
                anchors[index] = anchor
            fragment = anchor if redirect else "questions"
            return "%s?open=%s:%s:%s:%s#%s" % (base, view, method, key, index, fragment)

        return link

    def chosen_view(self, cookies):
        """The arrangement this browser chose, else the config's."""
        remembered = [part.strip()[len("board_view="):] for header in cookies
                      for part in header.split(";") if part.strip().startswith("board_view=")]
        return next((v for v in remembered if v in BOARD_VIEWS), self.config.board_view)

    def ask_for(self, data, base, page="", here=False, context=("projects", "all")):
        # One token, only when the first visible form needs it.
        token = lru_cache(maxsize=1)(lambda: self.tokens.make(context)) if here else None
        return board.Ask(base + "answer", token, answers.read, page)

    def route(self, path, source, hosts=(), port=0, logins=(), funnel=False, proxied=False,
              cookies=(), set_cookie=None):
        """Return (status, html or (content type, bytes) or None)."""
        if path in ICONS:   # the exact path only; asked for by anyone, so it is no sign of a right link and no wrong guess
            return 200, ICONS[path]
        path, sep, query = path.partition("?")
        params = {}
        if sep:
            for pair in query.split("&", 2):
                key, eq, value = pair.partition("=")
                if not eq or key not in ("open", "view") or key in params:
                    return 404, None
                params[key] = value
        opened = params.get("open", "")
        jump = re.fullmatch(r"(one|list):(all|choose|write|terminal)(?::([0-9a-f]{16}):([0-9]{1,9}))?", opened)
        if "open" in params and not NAME.fullmatch(opened) and not jump:
            return 404, None
        if jump and jump[1] == "one" and (jump[2] != "all" or not jump[3]):
            return 404, None
        base, rest = self.link(path, source, hosts, port, logins, funnel, proxied)
        here = self.addressed_here(source, hosts, port, proxied) and hosts[0] != "[::1]:%d" % port
        if base is None:
            return rest, None
        if base:
            # Links stay in the style of the request: a visitor with a token link never gets bare ones.
            if rest == [""]:
                data, used = self.collected()
                selected = params.get("view")
                view = self.chosen_view(cookies)
                method, target = "all", ""
                if jump:
                    view, method, key, index = jump.groups()
                    opened = ""
                    with self.lock:
                        destinations = self.jumps.get(key, {})
                        target = destinations.pop(index, "")
                        if not destinations:
                            self.jumps.pop(key, None)
                elif opened:
                    view = "projects"
                if selected in BOARD_VIEWS:
                    if selected != view:
                        method, target = "all", ""
                    view = selected
                    if set_cookie:
                        set_cookie("board_view=%s; Path=%s; Max-Age=31536000; HttpOnly; SameSite=Lax" % (view, base))
                return 200, board.render_board(data, self.config.budgets, used, base=base,
                                               urls=self.shot_urls(data, base), reply=self.reply,
                                               ask=self.ask_for(data, base, "", here, (view, method)), opened=opened,
                                               view=view, method=method, target=target,
                                               skip=self.destinations(base),
                                               restart=self.restart_needed())
            if sep:
                return 404, None
            if len(rest) == 2 and rest[0] == "p" and NAME.fullmatch(rest[1]):
                data, used = self.collected()
                body = board.render_project(data, rest[1], self.config.budgets, used, base=base,
                                            urls=self.shot_urls(data, base),
                                            info=self.config.project_info.get(rest[1]), reply=self.reply,
                                            ask=self.ask_for(data, base, rest[1], here),
                                            restart=self.restart_needed())
                if body:
                    return 200, body
            if len(rest) == 4 and rest[0] == "s":
                image = self.shot(*rest[1:])
                if image:
                    return 200, image
            return 404, None

    def answer(self, path, source, headers, body_of, port):
        """One POST to <base>answer (SPEC 13.1). Returns (status, html or None, Location or None). body_of(n) reads n bytes."""
        proxied = forwarded(headers)
        base, rest = self.link(path, source, headers.get_all("Host", []), port,
                               headers.get_all("Tailscale-User-Login", []), "Tailscale-Funnel-Request" in headers, proxied)
        if base is None:
            return rest, None, None
        if rest != ["answer"]:
            return 405, None, None
        back = lambda code: (code, board.refusal_page(code, "", base), None)
        hosts, origins = headers.get_all("Host", []), headers.get_all("Origin", [])
        same = ("127.0.0.1:%d" % port, "localhost:%d" % port)
        types = headers.get_all("Content-Type", [])
        lengths = headers.get_all("Content-Length", [])
        if not (source in LOCAL and not proxied and len(hosts) == 1 and hosts[0] in same and origins == ["http://" + hosts[0]]
                and types == ["application/x-www-form-urlencoded"] and len(lengths) == 1
                and lengths[0].isdigit() and 0 < int(lengths[0]) <= answers.MAX_FORM):
            return back(403)
        form = self._form(body_of(int(lengths[0])))
        if form is None:
            return back(403)
        state, context = self.tokens.take(form["t"])
        if state == "used":
            return 403, self._already(form, base, context), None
        if state == "unknown":
            project = form["page"]
            snapshot = self.data
            if not project and snapshot:
                project = next((a.project for a in snapshot.agents if a.directory and a.agent == form["agent"]), "")
            if project and NAME.fullmatch(project):
                # the cookie picks only where "back" goes; nothing is accepted or refused by it
                view = "projects" if form["page"] else self.chosen_view(headers.get_all("Cookie", []))
                return 403, board.refusal_page(403, project, base, mode=(view, "all")), None
            return back(403)
        return self._file_answer(form, base, context, state == "early")

    def _already(self, form, base, context):
        """A token sent twice: the first post may have been taken. Says so and links to that card."""
        agent, card, page = form["agent"], form["card"], form["page"]
        project, to = "", ""
        if NAME.fullmatch(agent) and NAME.fullmatch(card) and (page == "" or NAME.fullmatch(page)):
            groups = board.projects(self.fresh().agents)
            board.overview_anchors(groups)
            for p in groups:
                for item in p.of("waiting"):
                    if (item["agent"], item["id"]) == (agent, card) and page in ("", p.name):
                        view = board.Ask("", None, answers.read, page)
                        anchor = board.field_id(item, p.name, view)
                        where = "p/%s#%s" % (page, anchor) if page else "?open=%s#%s" % (p.name, anchor)
                        if not page and context[0] != "projects":   # as after an answer: stay in this arrangement
                            where = self.destinations("", context[0], context[1], redirect=True)(anchor)
                        project, to = p.name, base + where
        return board.refusal_page("used", project, base, to=to, mode=context)

    def _form(self, raw):
        try:
            fields = parse_qs(raw.decode("utf-8"), keep_blank_values=True, strict_parsing=True, max_num_fields=8)
        except (ValueError, UnicodeDecodeError):
            return None
        if any(len(v) != 1 for v in fields.values()) or not set(fields) <= {"t", "card", "agent", "page", "q", "option", "text"}:
            return None
        form = {k: v[0] for k, v in fields.items()}
        return form if {"t", "card", "agent", "page", "q"} <= set(form) else None

    def _file_answer(self, form, base, context=("projects", "all"), early=False):
        agent, card, page = form["agent"], form["card"], form["page"]
        if not (NAME.fullmatch(agent) and NAME.fullmatch(card) and (page == "" or NAME.fullmatch(page))):
            return 403, board.refusal_page(403, "", base), None
        data = self.fresh()
        owner = next((a for a in data.agents if a.agent == agent and a.directory and not a.error), None)
        found = next((task for task in owner.tasks if task["id"] == card), None) if owner else None
        project = owner.project if owner else page
        away = base + ("p/%s" % page if page else "")
        if not found or found["status"] != "waiting" or not found.get("ask") or page not in ("", project):
            return 410, board.refusal_page(410, project or "", base, who=agent, mode=context), None
        task = dict(found, agent=agent)
        if form["q"] != ask_hash(task):   # what the user read is not what the card says now: nothing is filed (SPEC 13.1)
            return 410, board.refusal_page(410, project, base, who=agent, mode=context), None
        with self.answering:
            status, body, saved = self._answer_once(form, base, data, task, project, page, context, early)
        if not saved:
            return status, body, None
        record, path = saved
        delivered = self.tell(record, path)  # herdr may take long, outside the lock
        groups = board.projects(data.agents)
        if not page:
            board.overview_anchors(groups)
            mode, method = context
            if mode != "projects":
                # Reconstruct the order before this answer, including a question skipped to.
                def before(a, c):
                    return None if (a, c) == (agent, card) else answers.read(a, c)
                ask = board.Ask("", None, lru_cache(maxsize=None)(before))
                saved_times = waiting.read()
                rows = [(g, board.queue(g, ask, data.at, saved_times), 0) for g in groups]
                pending = [(g, item) for g, item in board.across(rows, ask, mode, method)
                           if not board.answer_of(ask, item)]
                for i, (g, item) in enumerate(pending):
                    if (item["agent"], item["id"]) == (agent, card):
                        if delivered:
                            g, item = pending[(i + 1) % len(pending)]
                        return status, None, self.destinations(base, mode, method, redirect=True)(board.field_id(item, g.name, ask))
                return status, None, self.destinations(base, mode, method, redirect=True)("questions")
            away += "?open=" + project
        p = next(p for p in groups if p.name == project)
        view = board.Ask("", None, answers.read, page)
        if delivered:
            target = board.queue(p, view, data.at, waiting.read())[0]
        else:
            target = next((item for item in p.of("waiting") if item["id"] == card), task)
        return status, None, away + "#" + board.field_id(target, project, view)

    def _answer_once(self, form, base, data, task, project, page, context, early):
        agent, card, ask, q = task["agent"], task["id"], task["ask"], ask_hash(task)
        existing = answers.read(agent, card)
        if existing and existing["q"] == q:
            return 409, board.refusal_page(409, project, base, who=agent, record=existing, task=task, mode=context), None
        try:
            if early:   # nothing filed, nobody told; the page comes back with the words kept and one more press sends it
                raise answers.Refused("early")
            option, text = answers.choose(ask, form.get("option"), form.get("text"))
        except answers.Refused as refused:
            shown = (form.get("text") or "")[:2000]
            where = "other" if form.get("option") == "other" else "typed"
            limit = 500 if where == "other" else (ask["text"] or {}).get("max", 500)
            message = board_error(refused, limit)
            slot = {"pick": message} if refused.code in ("option", "early") and ask["options"] is not None and where != "other" \
                else {where: (shown, message)}
            view = self.ask_for(data, base, page, True, context)._replace(errors={(agent, card): slot})
            return 400, self._page(data, base, page, view, context), None
        try:
            record, path = answers.write(agent, card, q, option, text, answers.now_local())
        except answers.Taken:
            return 409, board.refusal_page(409, project, base, who=agent, record=answers.read(agent, card), task=task, mode=context), None
        except OSError:
            return 500, board.refusal_page(500, project, base, who=agent, on=page), None
        with self.lock:
            self.data = None   # the next page is read again, with the answer in it
        return 303, None, (record, path)

    def _page(self, data, base, page, view, context):
        used = self.collected()[1]
        if page:
            return board.render_project(data, page, self.config.budgets, used, base=base, urls=self.shot_urls(data, base),
                                        info=self.config.project_info.get(page), reply=self.reply, ask=view,
                                        restart=self.restart_needed())
        return board.render_board(data, self.config.budgets, used, base=base, urls=self.shot_urls(data, base),
                                  reply=self.reply, ask=view, restart=self.restart_needed(),
                                  view=context[0], method=context[1],
                                  skip=self.destinations(base))


def board_error(refused, limit):
    """The words for a refused field."""
    if refused.code == "early":
        return t("ask.early")
    if refused.code == "empty":
        return t("ask.err_empty")
    if refused.code == "long":
        return t("ask.err_long", n=refused.length, max=limit)
    return t("ask.err_option")


class Handler(BaseHTTPRequestHandler):
    server_version = "caimander"
    sys_version = ""
    timeout = 10

    def do_GET(self):
        cookies = []
        try:
            status, body = self.server.board.route(self.path, self.client_address[0],
                                                   self.headers.get_all("Host", []), self.server.server_port,
                                                   self.headers.get_all("Tailscale-User-Login", []),
                                                   "Tailscale-Funnel-Request" in self.headers, forwarded(self.headers),
                                                   self.headers.get_all("Cookie", []), cookies.append)
        except Exception as error:  # never a traceback or a path to the client
            print("caimander: %s" % type(error).__name__, flush=True)
            status, body = 500, None
        self.reply(status, body, cookie=cookies[0] if status == 200 and cookies else None)

    def do_POST(self):
        try:
            status, body, where = self.server.board.answer(self.path, self.client_address[0], self.headers,
                                                           lambda n: self.rfile.read(n), self.server.server_port)
        except Exception as error:  # never a traceback or a path to the client
            print("caimander: %s" % type(error).__name__, flush=True)
            status, body, where = 500, None, None
        self.reply(status, body, where)

    def __getattr__(self, name):
        if name.startswith("do_"):  # every other method
            return lambda: self.reply(405)
        raise AttributeError(name)

    def reply(self, status, body=None, location=None, cookie=None):
        if isinstance(body, tuple):
            content_type, data = body
        else:
            content_type = "text/%s; charset=utf-8" % ("html" if body else "plain")
            data = (body or "%d\n" % status).encode("utf-8", "replace")
        self.send_response(status)
        for name, value in HEADERS:
            self.send_header(name, value)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if status == 405:
            self.send_header("Allow", "GET, POST")
        if location:
            self.send_header("Location", location)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_error(self, code, message=None, explain=None):
        self.reply(code)  # the default page echoes the request

    def log_message(self, format, *args):
        pass  # the default log line contains the token


def make_server(config, token, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.board = Board(config, token)
    return server


def serve(config, port):
    server = make_server(config, load_token(), port)
    print(t("serve.url_local" if config.local_no_token else "serve.url", port=server.server_port, path=TOKEN_PATH),
          flush=True)
    # Reading the logs the first time takes a while; do not wait for a visitor to start it.
    threading.Thread(target=server.board.collected, daemon=True).start()
    if config.notify.enabled:  # the optional blocked-notify (SPEC 14.5): it needs no chef-watch
        threading.Thread(target=server.board.keep_blocked_notify, daemon=True).start()
    if config.chef_watch.enabled:  # the optional chef-watch (SPEC 14): the same check as `caimander chef-watch --once`
        threading.Thread(target=server.board.keep_chef_watch, daemon=True).start()
    if config.guard.enabled:  # the guard reads a file each scan writes, so scan without waiting for a visitor
        threading.Thread(target=server.board.keep_fresh, daemon=True).start()
        threading.Thread(target=server.board.keep_watching, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
