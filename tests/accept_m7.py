"""M7 acceptance: project description and links, from the user's config only.

python3 -B tests/accept_m7.py [repo root]. Temporary HOME, real server, made-up addresses.
"""
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from caimander import config  # noqa: E402

MARK = "planted7q"
failures = []
T = tempfile.mkdtemp()
CONFIG = T + "/.config/caimander/config.json"
ENV = {"HOME": T, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
CLI = [sys.executable, "-m", "caimander"]


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f)


def project(**item):
    write(CONFIG, {"lang": "zh-Hant", "herdr": False, "projects": {"demo": item}})


def render():
    return subprocess.run(CLI + ["render"], cwd=ROOT, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, timeout=60)


H = "https://"
BAD_URLS = {
    "javascript": "javascript:alert(1)//" + MARK, "JavaScript https": "javascript:" + H + MARK,
    "http": "http://" + MARK + ".example", "data": "data:text/html," + MARK, "file": "file:///" + MARK,
    "protocol relative": "//" + MARK + ".example", "relative": "/" + MARK, "upper scheme": "HTTPS://" + MARK,
    "leading space": " " + H + MARK, "trailing newline": H + MARK + ".example\n", "tab inside": H + MARK + "\t.example",
    "userinfo": H + "user:" + MARK + "@example.com", "user only": H + MARK + "@example.com",
    "empty userinfo": H + "@" + MARK + ".example", "IDN": H + "exämple-" + MARK + ".com",
    # punycode (xn--) is accepted on purpose: the page shows it as written, so look-alike letters cannot hide
    "lookalike dot": H + MARK + "。example",
    "percent host": H + MARK + "%2eexample", "backslash": H + MARK + ".example\\@evil.example",
    "backslash path": H + "example.com/\\" + MARK, "double quote": H + "example.com/\"" + MARK,
    "single quote": H + "example.com/'" + MARK, "angle": H + "example.com/<" + MARK, "close angle": H + "example.com/>" + MARK,
    "backtick": H + "example.com/`" + MARK, "bidi": H + "example.com/‮" + MARK,
    "too long": H + "example.com/" + MARK + "a" * 300, "port letters": H + MARK + ".example:abc",
    "port too big": H + MARK + ".example:99999", "port plus": H + MARK + ".example:+80",
    "port underscore": H + MARK + ".example:8_0", "port negative": H + MARK + ".example:-1",
    "no host": H, "triple slash": H + "/" + MARK, "bad bracket": H + "[" + MARK,
    "number": 5, "null": None, "list": [H + MARK], "object": {"url": H + MARK},
}


def bad_config():
    for name, url in BAD_URLS.items():
        project(links={"github": url})
        try:
            config.load(CONFIG)
            check(False, "URL accepted: %s" % name)
        except ValueError as error:
            check(MARK not in str(error), name + ": error repeats the URL")
        except Exception as error:
            check(False, "%s: %s" % (name, type(error).__name__))
    others = {
        "links list": {"links": [H + MARK]}, "key with space": {"links": {MARK + " x": H + "example.com"}},
        "key html": {"links": {"<" + MARK: H + "example.com"}},
        "five own keys": {"links": {"k%d" % i: H + "example.com" for i in range(5)}},
        "long description": {"description": MARK * 100}, "description not text": {"description": [MARK]},
        "description bidi": {"description": MARK + "‮"}, "description control": {"description": MARK + "\x1b[31m"},
    }
    for name, item in others.items():
        project(**item)
        done = render()
        check(done.returncode == 1 and "config:" in done.stderr, "%s: exit %d" % (name, done.returncode))
        check(MARK not in done.stdout + done.stderr and "Traceback" not in done.stderr, name + ": echoed or traceback")
    project(links={"github": "javascript:alert(1)//" + MARK})
    for command in (["render"], ["serve", "--port", "0"]):
        done = subprocess.run(CLI + command, cwd=ROOT, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=30)
        check(done.returncode == 1 and MARK not in done.stdout + done.stderr and "Traceback" not in done.stderr,
              command[0] + " with a bad URL")


def pages():
    evil = "https://evil.example/" + MARK
    links = {"live": H + "example.com/a?x=1&y=2#z", "zz": H + "docs.example.com:8443/p", "github": H + "github.com/example/demo",
             "staging": H + "[::1]:8000/", "qa": H + "qa.example.com/(a);b=1", "mine": H + "example.org/" + "a" * 270}
    description = "Made-up <b>project</b> & \"notes\"\nsee " + evil
    project(links=links, description=description)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # every field a progress file has, plus the config's own field names, all pointing outside
    task = {"id": "login", "title": '<a href="%s">x</a>' % "https://e.example", "status": "waiting",
            "desc": '"><a href=//e.example> [l](%s) %s' % (evil, evil), "links": {"github": evil}, "url": evil, "href": evil}
    write(T + "/.caimander/status/demo-dev.json",
          {"csf": 0, "agent": "demo-dev", "project": "demo", "updated": now, "tasks": [task],
           "links": {"github": evil}, "description": MARK, "x-links": {"live": evil}})
    write(T + "/.caimander/status/other-dev.json",
          {"csf": 0, "agent": "other-dev", "project": "javascript.alert", "updated": now,
           "tasks": [{"id": "x", "title": "javascript:alert(1)", "status": "doing", "desc": evil}]})
    server = subprocess.Popen(CLI + ["serve", "--port", "0"], cwd=ROOT, env=ENV, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True)
    try:
        port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
        with open(T + "/.config/caimander/token") as f:
            token = f.read().strip()
        base = "/b/%s/" % token
        got = {}
        for name, path in (("overview", ""), ("demo", "p/demo"), ("other", "p/javascript.alert")):
            response = urllib.request.urlopen("http://127.0.0.1:%s%s%s" % (port, base, path), timeout=30)
            check(response.headers["Referrer-Policy"] == "same-origin", name + ": referrer policy")
            got[name] = response.read().decode()
    finally:
        server.terminate()
        server.communicate(timeout=10)
    got["static"] = render().stdout
    internal = r"(?:#(?:main|projects|health|usage|queue|members|work)|" + re.escape(base) + r"(p/[a-z0-9][a-z0-9._-]{0,63}|\?view=(?:projects|list|one))?)"
    for name, page in got.items():
        markup = re.sub(r"<style>.*?</style>", "", page, flags=re.S)
        anchors = re.findall(r"<a\b[^>]*>", markup)
        outside = [a for a in anchors if not re.search(r'href="%s"' % internal, a)]
        if name == "demo":
            hrefs = [re.search(r'href="([^"]*)"', a).group(1) for a in outside]
            order = ["github", "qa", "staging", "live", "zz", "mine"]
            check(hrefs == [html.escape(links[k]) for k in order], "demo: external links %s" % hrefs)
            check(all(re.fullmatch(r'<a href="[^"<>]+" rel="noopener noreferrer" target="_blank">', a) for a in outside),
                  "demo: anchor shape")
            texts = re.findall(r'target="_blank">([^<]*)</a>', markup)
            check(texts == ["github・github.com", "qa・qa.example.com", "staging・::1", "live・example.com",
                            "zz・docs.example.com", "mine・example.org"], "demo: link text %s" % texts)
            check("&lt;b&gt;project&lt;/b&gt; &amp;" in markup, "demo: description not escaped")
        else:
            check(not outside, "%s: external link %s" % (name, outside))
            check("專案資訊" not in markup, name + ": shows project info")
        check(not re.search(r"<(script|form|iframe|base|meta[^>]+refresh)\b", markup), name + ": active element")
        tags = "".join(re.findall(r"<[^<>]*>", markup))  # escaped text is not a tag
        check(not re.search(r'(href|src|action)=["\']?(javascript:|data:|http:|//)', tags), name + ": bad scheme in a tag")
        check(token not in "".join(outside), name + ": token inside an external link")


try:
    bad_config()
    pages()
finally:
    shutil.rmtree(T)
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
