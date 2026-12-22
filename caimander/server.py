"""Read-only HTTP server: GET /b/<token>/ and /b/<token>/p/<project> only (screenshots under s/).

With local_no_token, the same paths without /b/<token> for requests from and addressed to this machine.
"""
import hmac
import re
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import board, code_version, i18n, images, notify, usage
from .collect import collect
from .config import reply_link
from .guard import limits
from .i18n import t
from .spec import NAME, SHOT_NAME

TOKEN_PATH = "~/.config/caimander/token"
CACHE_SECONDS = 20
CODE_CHECK = 10  # seconds between two looks at the program files
LOCAL = ("127.0.0.1", "::1")
TS_HOST = re.compile(r"[a-z0-9.-]+\.ts\.net(:[0-9]{1,5})?")
MAX_FAILURES = 20  # per source address within WINDOW seconds
WINDOW = 60
HEADERS = (
    ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'"),
    ("Referrer-Policy", "no-referrer"),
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
        self.code, self.code_checked, self.code_changed = code_version.fingerprint(), time.monotonic(), False

    def collected(self):
        with self.lock:
            if self.data is None or time.monotonic() - self.read_at > CACHE_SECONDS:
                self.data = collect(self.config)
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

    def addressed_here(self, source, hosts, port):
        """A request from this machine that also names this machine: a rebound domain name does not."""
        return (source in LOCAL and len(hosts) == 1
                and hosts[0] in ("127.0.0.1:%d" % port, "localhost:%d" % port, "[::1]:%d" % port))

    def via_tailscale(self, source, hosts, logins, funnel):
        """Tailscale Serve runs on this machine and adds the login of the tailnet account; Funnel adds none."""
        return (bool(self.config.tailnet_logins) and source in LOCAL and not funnel
                and len(logins) == 1 and logins[0] in self.config.tailnet_logins
                and len(hosts) == 1 and TS_HOST.fullmatch(hosts[0]) is not None)

    def route(self, path, source, hosts=(), port=0, logins=(), funnel=False):
        """Return (status, html or (content type, bytes) or None)."""
        parts = path.split("/")  # "", "b", token, then "", "p"/project or "s"/agent/task/name
        base, rest = None, []
        if (len(parts) >= 4 and parts[:2] == ["", "b"]
                and hmac.compare_digest(parts[2].encode("utf-8", "replace"), self.token.encode())):
            # A right token is always served: behind a tunnel everyone shares one source address.
            base, rest = "/b/%s/" % self.token, parts[3:]
        elif self.config.local_no_token and len(parts) >= 2 and parts[0] == "" and parts[1] != "b":
            if not self.addressed_here(source, hosts, port):
                return 404, None  # no secret to guess here, so nothing to slow down
            base, rest = "/", parts[1:]
        elif (len(parts) >= 2 and parts[0] == "" and parts[1] != "b"
              and self.via_tailscale(source, hosts, logins, funnel)):
            base, rest = "/", parts[1:]
        if base:
            # Links stay in the style of the request: a visitor with a token link never gets bare ones.
            if rest == [""]:
                data, used = self.collected()
                return 200, board.render_board(data, self.config.budgets, used, base=base,
                                               urls=self.shot_urls(data, base), reply=self.reply,
                                               restart=self.restart_needed())
            if len(rest) == 2 and rest[0] == "p" and NAME.fullmatch(rest[1]):
                data, used = self.collected()
                body = board.render_project(data, rest[1], self.config.budgets, used, base=base,
                                            urls=self.shot_urls(data, base),
                                            info=self.config.project_info.get(rest[1]), reply=self.reply,
                                            restart=self.restart_needed())
                if body:
                    return 200, body
            if len(rest) == 4 and rest[0] == "s":
                image = self.shot(*rest[1:])
                if image:
                    return 200, image
            return 404, None
        return (429 if self.failed(source) else 404), None


class Handler(BaseHTTPRequestHandler):
    server_version = "caimander"
    sys_version = ""
    timeout = 10

    def do_GET(self):
        try:
            status, body = self.server.board.route(self.path, self.client_address[0],
                                                   self.headers.get_all("Host", []), self.server.server_port,
                                                   self.headers.get_all("Tailscale-User-Login", []),
                                                   "Tailscale-Funnel-Request" in self.headers)
        except Exception as error:  # never a traceback or a path to the client
            print("caimander: %s" % type(error).__name__, flush=True)
            status, body = 500, None
        self.reply(status, body)

    def __getattr__(self, name):
        if name.startswith("do_"):  # every other method
            return lambda: self.reply(405)
        raise AttributeError(name)

    def reply(self, status, body=None):
        if isinstance(body, tuple):
            content_type, data = body
        else:
            content_type = "text/%s; charset=utf-8" % ("html" if body else "plain")
            data = (body or "%d\n" % status).encode("utf-8", "replace")
        self.send_response(status)
        for name, value in HEADERS:
            if name == "Content-Security-Policy" and self.server.board.config.images:
                value += "; img-src 'self'"
            self.send_header(name, value)
        if status == 405:
            self.send_header("Allow", "GET")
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
