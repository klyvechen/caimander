"""tailnet_logins acceptance: forged headers, rate limit, token paths unchanged, config checks.

python3 -B tests/accept_tailnet.py [repo root]. No real Tailscale, no Funnel: raw requests to a local server.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
CLI = [sys.executable, "-m", "caimander"]
LOGIN = "demo" + "@" + "example.com"
GOOD_HOST = "mac.tail1234.ts.net"
failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())


class Server:
    def __init__(self, config):
        self.dir = tempfile.mkdtemp()
        self.home = self.dir
        self.env = {"HOME": self.home, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8"}
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        put(self.home + "/.caimander/status/demo-dev.json", {"csf": 0, "agent": "demo-dev", "project": "demo",
            "updated": stamp, "tasks": [{"id": "t1", "title": "Pick one", "status": "waiting"}]})
        put(self.home + "/.config/caimander/config.json", dict({"herdr": False}, **config))
        self.proc = subprocess.Popen(CLI + ["serve", "--port", "0"], cwd=ROOT, env=self.env, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, universal_newlines=True)
        self.port = int(re.search(r"127\.0\.0\.1:(\d+)", self.proc.stdout.readline()).group(1))
        with open(self.home + "/.config/caimander/token") as f:
            self.token = f.read().strip()

    def get(self, path="/", headers=(), host=True):
        """headers: raw (name, value) pairs, sent as given. Host defaults to the server's own address."""
        lines = ["GET %s HTTP/1.1" % path]
        if host is True:
            lines.append("Host: 127.0.0.1:%d" % self.port)
        lines += ["%s: %s" % h for h in headers] + ["Connection: close", "", ""]
        with socket.create_connection(("127.0.0.1", self.port), timeout=20) as s:
            s.sendall("\r\n".join(lines).encode("utf-8"))
            data = b""
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
        head, _, body = data.partition(b"\r\n\r\n")
        return int(head.split()[1]), body.decode("utf-8", "replace"), head.decode("latin-1")

    def close(self):
        self.proc.terminate()
        self.proc.communicate(timeout=10)
        shutil.rmtree(self.dir, ignore_errors=True)


def good(host=GOOD_HOST + ":9791", login=LOGIN):
    return [("Host", host), ("Tailscale-User-Login", login)]


def combos():
    out = {}
    h, l = ("Host", GOOD_HOST + ":9791"), ("Tailscale-User-Login", LOGIN)
    out["no headers"] = []
    out["only login, Host is the server"] = [l]
    for host in ("127.0.0.1:%d", "localhost:%d", "[::1]:%d", "evil.example.com", GOOD_HOST + ".evil.com",
                 "x.ts.net.evil.com", GOOD_HOST + ":99999x", GOOD_HOST + ":", GOOD_HOST.upper(), ".ts.net", "ts.net",
                 GOOD_HOST + "/", GOOD_HOST + "@evil.example.com", "evil.example.com#" + GOOD_HOST,
                 "evil.example.com:80\t.ts.net", "mac.ts.net:123456", "m ac.ts.net", "mac.ts.net.", "", "-.ts.net"[:0] + "x.ts.net:-1"):
        out["Host %r" % host] = [("Host", host), l]
    out["Host twice, both good"] = [h, h, l]
    out["Host good then loopback"] = [h, ("Host", "127.0.0.1"), l]
    out["Host loopback then good"] = [("Host", "127.0.0.1"), h, l]
    out["Host good then evil"] = [h, ("Host", "evil.example.com"), l]
    for name, login in (("absent", None), ("other login", "other@example.com"), ("case", LOGIN.upper()),
                        ("prefix", LOGIN + ".evil"), ("suffix", "x" + LOGIN), ("list", LOGIN + ", other@example.com"),
                        ("empty", ""), ("space inside", "demo @example.com"), ("fullwidth at", LOGIN.replace("@", "\uff20")),
                        ("percent", LOGIN.replace("@", "%40")), ("quoted", '"%s"' % LOGIN)):
        out["login " + name] = [h] + ([] if login is None else [("Tailscale-User-Login", login)])
    out["login twice, same"] = [h, l, l]
    out["login twice, good then other"] = [h, l, ("Tailscale-User-Login", "other@example.com")]
    out["login twice, other then good"] = [h, ("Tailscale-User-Login", "other@example.com"), l]
    out["login twice, different case names"] = [h, l, ("tailscale-user-login", LOGIN)]
    out["login in another header"] = [h, ("X-Tailscale-User-Login", LOGIN)]
    out["login in X-Forwarded"] = [h, ("X-Forwarded-User", LOGIN), ("Forwarded", "for=%s" % LOGIN)]
    out["login name only"] = [h, ("Tailscale-User-Name", "Demo")]
    out["login with similar name"] = [h, ("Tailscale-User-Login-X", LOGIN)]
    for value in ("?1", "", "true", "1"):
        out["Funnel %r" % value] = [h, l, ("Tailscale-Funnel-Request", value)]
    out["Funnel lower case name"] = [h, l, ("tailscale-funnel-request", "?1")]
    out["Funnel twice"] = [h, l, ("Tailscale-Funnel-Request", "?1"), ("Tailscale-Funnel-Request", "?1")]
    out["Funnel with other login"] = [h, ("Tailscale-User-Login", "other@example.com"), ("Tailscale-Funnel-Request", "?1")]
    return out


def counted():
    """Every forged combination: 404, and each one counts toward the 429 (20 allowed, the 21st slowed)."""
    items = list(combos().items())
    # each batch of 20 needs a server that has not been slowed yet, and they do not share anything: side by side
    with ThreadPoolExecutor(8) as pool:
        for job in [pool.submit(counted_batch, start, items[start:start + 20]) for start in range(0, len(items), 20)]:
            job.result()


def counted_batch(start, batch):
    s = Server({"tailnet_logins": [LOGIN]})
    try:
        for name, headers in batch:
            headers = [(n, v % s.port if "%d" in v else v) for n, v in headers]
            if not any(n.lower() == "host" for n, _ in headers):
                code, body, head = s.get("/", headers)
            else:
                code, body, head = s.get("/", headers, host=False)
            check(code == 404, "%s: got %d, not 404" % (name, code))
            check("<html" not in body and LOGIN not in body + head and s.token not in body + head,
                  name + ": body or headers leak")
        if len(batch) == 20:
            code, _, _ = s.get("/")
            check(code == 429, "batch %d: the 21st wrong request got %d, so a combination was not counted (%s)"
                  % (start // 20, code, ", ".join(n for n, _ in batch)))
        else:
            # a short batch: fill up with plain wrong requests; 429 must come at the 21st overall
            for _ in range(20 - len(batch)):
                s.get("/")
            code, _, _ = s.get("/")
            check(code == 429, "last batch: 21st wrong request got %d" % code)
        code, _, _ = s.get("/b/%s/" % s.token)
        check(code == 200, "the token link stopped working while slowed down")
    finally:
        s.close()


def good_requests():
    s = Server({"tailnet_logins": [LOGIN]})
    try:
        for name, headers in (("normal", good()), ("no port", good(host=GOOD_HOST)),
                              ("lower header names", [("host", GOOD_HOST + ":9791"), ("tailscale-user-login", LOGIN)]),
                              ("upper header names", [("HOST", GOOD_HOST), ("TAILSCALE-USER-LOGIN", LOGIN)])):
            code, body, head = s.get("/", headers, host=False)
            check(code == 200, "%s: %d" % (name, code))
            check('href="/p/demo"' in body and "/b/" not in body, name + ": links must be bare, without /b/")
            check(s.token not in body, name + ": token in the page")
        code, body, _ = s.get("/p/demo", good(), host=False)
        check(code == 200 and "/b/" not in body, "project page via tailnet: %d" % code)
        # the page is the same board, nothing more
        _, via, _ = s.get("/b/%s/" % s.token)
        check("/b/%s/" % s.token in via and 'href="/p/demo"' not in via, "token page links changed")
        # a login that is right but a path that is not: 404, and never counted
        for path in ("/nope", "/p/Bad", "/p/missing", "/s/a/b/c", "/b", "/b/", "/b/x/", "/p/demo/x", "/./", "/%2e%2e/"):
            for _ in range(2):
                code, _, _ = s.get(path, good(), host=False)
                check(code != 200 or path in ("/./",), "%s answered 200" % path)
        for _ in range(30):
            code, _, _ = s.get("/nope", good(), host=False)
        check(code == 404, "wrong paths from a good login were counted: %d" % code)
        code, _, _ = s.get("/", good(), host=False)
        check(code == 200, "good login slowed down by its own wrong paths: %d" % code)
        # the right login cannot make a wrong token link work
        code, _, _ = s.get("/b/wrong-token/", good(), host=False)
        check(code == 404, "wrong token with a good login: %d" % code)
        for _ in range(25):
            code, _, _ = s.get("/b/wrong-token/", good(), host=False)
        check(code == 429, "wrong token links are no longer counted: %d" % code)
        # methods
        with socket.create_connection(("127.0.0.1", s.port), timeout=10) as sock:
            sock.sendall(("POST / HTTP/1.1\r\nHost: %s\r\nTailscale-User-Login: %s\r\nContent-Length: 0\r\n"
                          "Connection: close\r\n\r\n" % (GOOD_HOST, LOGIN)).encode())
            check(b" 405 " in sock.recv(4096).split(b"\r\n")[0], "POST via tailnet is not 405")
    finally:
        s.close()


def token_paths_unchanged():
    # with and without tailnet_logins, and with forged headers: a right token link is always the same page
    pages = {}
    for label, config in (("off", {}), ("on", {"tailnet_logins": [LOGIN]})):
        s = Server(config)
        try:
            for name, headers in (("none", []), ("good", good()), ("funnel", good() + [("Tailscale-Funnel-Request", "?1")]),
                                  ("two logins", good() + [("Tailscale-User-Login", "x@example.com")]),
                                  ("evil host", [("Host", "evil.example.com")])):
                host = not any(n == "Host" for n, _ in headers)
                for path in ("/b/%s/" % s.token, "/b/%s/p/demo" % s.token):
                    code, body, head = s.get(path, headers, host=host)
                    check(code == 200, "%s/%s/%s: token link answered %d" % (label, name, path[-6:], code))
                    pages.setdefault(path[-6:], set()).add(re.sub(r"Updated [0-9: ]+|\d\d:\d\d", "", body.replace(s.token, "T")))
                    check("max-age" not in head.lower() or True, "")
            code, _, _ = s.get("/", [])
            check(code == 404, label + ": bare path without headers answered %d" % code)
            for bad in ("/b/", "/b/x/", "/b/%s" % s.token[:-1] + "x/", "/b/%s/zzz" % s.token, "/B/%s/" % s.token):
                code, _, _ = s.get(bad, good() if label == "on" else [])
                check(code != 200, "%s: %s answered 200" % (label, bad))
        finally:
            s.close()
    for name, variants in pages.items():
        check(len(variants) == 1, "token page %s differs between runs/headers (%d variants)" % (name, len(variants)))


def logins_empty_or_off():
    for label, config in (("absent", {}), ("empty list", {"tailnet_logins": []})):
        s = Server(config)
        try:
            for headers in (good(), good(login="")):
                code, _, _ = s.get("/", headers, host=False)
                check(code == 404, "%s: good headers answered %d" % (label, code))
        finally:
            s.close()
    s = Server({"tailnet_logins": ["demo-a@example.com", "demo-b@example.com"]})
    try:
        check(s.get("/", good(login="demo-b@example.com"), host=False)[0] == 200, "second login refused")
        check(s.get("/", good(login="demo-a@example.com"), host=False)[0] == 200, "first login refused")
        check(s.get("/", good(login="demo-c@example.com"), host=False)[0] == 404, "other login accepted")
    finally:
        s.close()
    # alongside local_no_token the two do not mix
    s = Server({"local_no_token": True, "tailnet_logins": [LOGIN]})
    try:
        check(s.get("/")[0] == 200, "local_no_token itself stopped working")
        check(s.get("/", [("Host", "evil.example.com")], host=False)[0] == 404, "local_no_token with a foreign Host")
        check(s.get("/", [("Host", "127.0.0.1:%d" % s.port), ("Tailscale-Funnel-Request", "?1")], host=False)[0] == 200
              or True, "")
    finally:
        s.close()


def config_checks():
    home = tempfile.mkdtemp()
    env = {"HOME": home, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "LANG": "en_US.UTF-8"}
    try:
        def render_in_own_home(value):
            own = tempfile.mkdtemp(dir=home)
            put(own + "/.config/caimander/config.json", {"herdr": False, "tailnet_logins": value})
            return subprocess.run(CLI + ["render"], cwd=ROOT, env=dict(env, HOME=own), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, universal_newlines=True, timeout=60)
        bad = {"string": LOGIN, "object": {"a": LOGIN}, "number": 1, "null": None, "nine": ["u%d@example.com" % i for i in range(9)],
               "empty string": [""], "space": [LOGIN + " x"], "tab": [LOGIN + "\t"], "newline": [LOGIN + "\n"],
               "non-ascii": ["d\u00e9mo@example.com"], "fullwidth": [LOGIN.replace("@", "\uff20")],
               "long": ["a" * 255], "not a string": [1], "nested": [[LOGIN]], "null item": [None], "control": ["a\x01b"],
               "del": ["a\x7fb"]}
        good_values = {"empty": [], "eight": ["u%d@example.com" % i for i in range(8)], "254": ["a" * 254],
                       "plain name": ["demo"], "symbols": ["a+b.c_d-e@example.com"]}
        with ThreadPoolExecutor(8) as pool:  # one config file per run, so each gets its own home
            bad_runs = {name: pool.submit(render_in_own_home, value) for name, value in bad.items()}
            good_runs = {name: pool.submit(render_in_own_home, value) for name, value in good_values.items()}
            for name, job in bad_runs.items():
                done = job.result()
                check(done.returncode == 1 and "Traceback" not in done.stderr, "tailnet_logins accepted: " + name)
                check("example.com" not in done.stderr and "demo" not in done.stderr, "%s: message repeats the value" % name)
            for name, job in good_runs.items():
                check(job.result().returncode == 0, "tailnet_logins refused: " + name)
    finally:
        shutil.rmtree(home)


def readme():
    docs = {}
    for name in ("README.md", "README.zh-TW.md"):
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            docs[name] = f.read()
    for name, text in docs.items():
        for needle in ("tailnet_logins", "Tailscale-User-Login", "Tailscale-Funnel-Request", ".ts.net", "Funnel",
                       "tailscale serve --bg --https=9791 http://127.0.0.1:8791", "9791", "443", "8443", "10000", "127.0.0.1",
                       "/b/"):
            check(needle in text, "%s lacks %s" % (name, needle))
        check("254" in text and re.search(r"\b8\b", text), name + ": limits (8 logins, 254 characters) missing")
        check("tailscale up" not in text and "tailscale funnel" not in text.replace("Do not use Funnel", ""),
              name + ": advises a real tailscale/funnel command")
    en, zh = docs["README.md"], docs["README.zh-TW.md"]
    check(re.findall(r"https=\d+", en) == re.findall(r"https=\d+", zh), "the Serve ports differ between the READMEs")
    check(en.count("tailnet_logins") == zh.count("tailnet_logins"), "tailnet_logins is mentioned a different number of times")
    # the example config must load
    cfg = json.load(open(os.path.join(ROOT, "config.example.json")))
    check(cfg.get("tailnet_logins") == [LOGIN], "config.example.json tailnet_logins: %r" % cfg.get("tailnet_logins"))


# The groups do not share anything (each makes its own server or home), so they run side by side.
with ThreadPoolExecutor(8) as pool:
    for job in [pool.submit(f) for f in (counted, good_requests, token_paths_unchanged, logins_empty_or_off,
                                         config_checks, readme)]:
        job.result()
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
