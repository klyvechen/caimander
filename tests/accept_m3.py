"""M3 security acceptance (draft): black-box, run by hand. python3 -B tests/accept_m3.py [repo root]

Starts the real server with a temporary HOME. Every value is fake; key shapes are built from
pieces so this file does not trip precheck.
"""
import glob
import http.client
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
TAIL = "FAKEfake0000FAKEfake0000"
KEYS = {
    "sk": "s" + "k-" + TAIL,
    "ghp": "gh" + "p_" + TAIL,
    "pat": "github" + "_pat_" + TAIL,
    "akia": "AK" + "IA" + "FAKE0000FAKE0000",
    "jwt": "ey" + "JhbGciOiJIUzI1NiJ9.eyJzdWIiOiJkZW1vIn0.c2lnbmF0dXJlZGVtbzEyMw",
}
CANARY = "CANARY-must-not-appear-7Q"
failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False))


def status(agent, project, tasks, **extra):
    return dict({"csf": 0, "agent": agent, "project": project, "tasks": tasks,
                 "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, **extra)


def seed(home):
    d = os.path.join(home, ".caimander", "status")
    tasks = [{"id": "k%d" % i, "title": "%s %s" % (name, key), "desc": "desc " + key, "status": "waiting"}
             for i, (name, key) in enumerate(KEYS.items())]
    tasks += [{"title": "x" * 12 + " " + KEYS["sk"], "status": "doing"},  # key straddles the 20-char cut
              {"title": '<img src=x onerror=alert(1)> "q" & <script>', "status": "todo"},
              {"id": KEYS["sk"].lower(), "title": "key shaped id", "status": "todo"}]
    write(d + "/demo-a.json", status("demo-a", "demo", tasks, **{"x-note": CANARY}))
    write(d + "/demo-b.json", status("demo-b", KEYS["sk"].lower(), []))
    write(d + "/demo-bad.json", status("demo-bad", "demo", [{"title": CANARY, "status": CANARY}]))
    for path in glob.glob(os.path.join(ROOT, "tests", "fixtures", "bad", "*.json")):
        shutil.copy(path, d)
    # Tool logs and usage records: only numbers may ever come out of these.
    log = {"type": "assistant", "cwd": CANARY, "gitBranch": CANARY, "agentName": "demo-a",
           "message": {"id": "m1", "model": "demo-model", "content": CANARY,
                       "usage": {"input_tokens": 1, "output_tokens": 1}}}
    write(home + "/.claude/projects/demo/s.jsonl",
          json.dumps(log) + "\n" + json.dumps({"type": "user", "text": CANARY}) + "\n")
    write(home + "/.codex/sessions/s.jsonl", json.dumps({"type": "event_msg", "payload": {"text": CANARY}}) + "\n")
    write("%s/demo-c.usage.%s.jsonl" % (d, datetime.now().strftime("%Y-%m")),
          json.dumps({"csf": 0, "x-text": CANARY}) + "\nnot json " + CANARY + "\n")
    write(home + "/.config/caimander/config.json", {"herdr": False, "budgets": {"demo": {"weekly_tokens": 100}}})


def request(port, method, path):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        c.request(method, path)
        r = c.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read().decode("utf-8", "replace")
    finally:
        c.close()


def check_headers(headers, what):
    for name, value in (("content-security-policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; img-src 'self'"),
                        ("referrer-policy", "same-origin"), ("x-robots-tag", "noindex"),
                        ("cache-control", "no-store")):
        check(headers.get(name) == value, "%s: header %s" % (what, name))
    check("python" not in headers.get("server", "").lower(), what + ": Server header names Python")
    check("set-cookie" not in headers and "access-control-allow-origin" not in headers, what + ": cookie/CORS")


def check_page(body, what, token, home):
    for name, key in KEYS.items():
        check(key not in body, "%s: %s key shown" % (what, name))
    # shortcut: the key-shaped project name may sit in its own href (review C8), so look outside hrefs.
    visible = re.sub(r'href="[^"]*"', "", body)
    check(KEYS["sk"].lower() not in visible, what + ": key-shaped name shown")
    check("FAKEfa" not in visible, what + ": part of a key shown")
    check(CANARY not in body, what + ": file/log text shown")
    check(home not in body and "Traceback" not in body, what + ": path or traceback")
    for icon in ('<link rel="icon" href="/icon.svg" type="image/svg+xml">',   # the board's own two, exactly as written
                 '<link rel="apple-touch-icon" href="/apple-touch-icon.png">'):
        body = body.replace(icon, "")
    markup = re.sub(r"<style>.*?</style>", "", body, flags=re.S).lower()
    check(not re.search(r"<(script|form|button|input|iframe|img|object|embed|link|base)\b", markup),
          what + ": active element")
    check(not re.search(r"<[^>]*\s(on[a-z]+|src|action)=", markup), what + ": event/src attribute")
    for href in re.findall(r'href="([^"]*)"', re.sub(r"<style>.*?</style>", "", body, flags=re.S)):
        ok = token and re.fullmatch(re.escape("/b/%s/" % token) + r"(p/[a-z0-9][a-z0-9._-]{0,63}|\?view=(?:projects|list|one))?", href)
        check(ok or href in {"#main", "#projects", "#health", "#usage", "#queue", "#members", "#work"}, what + ": unexpected link")
    check("url(" not in body and "@import" not in body, what + ": CSS loads a resource")


def main():
    home = tempfile.mkdtemp()
    seed(home)
    env = {"HOME": home, "PATH": os.environ["PATH"], "PYTHONUNBUFFERED": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    cli = [sys.executable, "-m", "caimander"]
    server = subprocess.Popen(cli + ["serve", "--port", "0"], cwd=ROOT, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    log, token = "", None
    try:
        log = server.stdout.readline()
        port = int(re.search(r"127\.0\.0\.1:(\d+)", log).group(1))
        token_file = home + "/.config/caimander/token"
        with open(token_file) as f:
            token = f.read().strip()
        check(stat.S_IMODE(os.stat(token_file).st_mode) == 0o600, "token file mode")
        check(len(token) >= 43, "token under 256 bit")
        if shutil.which("lsof"):
            out = subprocess.run(["lsof", "-nP", "-a", "-p", str(server.pid), "-iTCP", "-sTCP:LISTEN", "-Fn"],
                                 stdout=subprocess.PIPE, universal_newlines=True).stdout
            addresses = [line[1:] for line in out.splitlines() if line.startswith("n")]
            check(addresses == ["127.0.0.1:%d" % port], "listens beyond loopback")

        base = "/b/%s/" % token
        for label, path in (("overview", base), ("project page", base + "p/demo")):
            code, headers, body = request(port, "GET", path)
            check(code == 200, "%s: status %d" % (label, code))
            check_headers(headers, label)
            check("key shaped id" in body, label + ": seeded cards missing (later checks prove nothing)")
            check_page(body, label, token, home)
        for method in ("POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "TRACE", "CONNECT", "BREW"):
            code, headers, body = request(port, method, base)
            check(code == 405, "%s: status %d" % (method, code))
            check_headers(headers, method)
            check(token not in body, method + ": token echoed")
        for path in (base + "p/nope", base + "p/..", base + "p/../..", base + "p/%2e%2e", base + "p/demo/",
                     base + "p/DEMO", base + "x", base + "../" + token):
            code, headers, body = request(port, "GET", path)
            check(code == 404, "right token, bad path %s: %d" % (path.replace(token, "T"), code))
            check_headers(headers, "404")
            check(token not in body and "p/" not in body, "404 echoes the request")

        wrong = ["/", "/b/", "/b/%s" % token, "/b/%s/" % token[:-1], "/b/%sx/" % token,
                 "/b/%s/" % token.swapcase(), "/b/%E3%81%82/", "/favicon.ico"]
        codes = []
        for path in wrong + ["/b/guess%d/" % i for i in range(30)]:
            code, headers, body = request(port, "GET", path)
            codes.append(code)
            check_headers(headers, "wrong link")
            check(token not in body, "wrong link echoes token")
        check(set(codes[:len(wrong)]) == {404}, "wrong links before the limit: %s" % codes[:len(wrong)])
        check(codes[-1] == 429, "no rate limit after %d failures" % len(codes))
        check(request(port, "GET", base)[0] == 200, "right token blocked by others' failures")

        static = subprocess.run(cli + ["render"], cwd=ROOT, env=env, stdout=subprocess.PIPE, timeout=30)
        check(static.returncode == 0, "render failed")
        page = static.stdout.decode("utf-8", "replace")
        check(token not in page, "render: token in static file")
        check_page(page, "render", None, home)

        for path in glob.glob(home + "/.cache/caimander/**/*", recursive=True):
            if os.path.isfile(path):
                with open(path, "rb") as f:
                    check(CANARY.encode() not in f.read(), "cache holds log text")
    finally:
        server.terminate()
        log += server.communicate(timeout=5)[0]
        check(not token or token not in log, "server output contains the token")
        check(CANARY not in log and "Traceback" not in log, "server output holds file text or traceback")
        shutil.rmtree(home)
    print("%d failure(s)" % len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
