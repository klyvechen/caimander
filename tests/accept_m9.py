"""M9 acceptance: reply_url template, owner links. Only the COMPOSE-TOKEN placeholder, never a real token.

python3 -B tests/accept_m9.py [repo root]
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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlsplit

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
TOKEN = "COMPOSE-TOKEN"
HOST = "relay.example.com"
GOOD = "https://%s/c/w/%s?project={project}&owner={owner}&task={task}" % (HOST, TOKEN)
failures = []
CLI = [sys.executable, "-m", "caimander"]


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())


def stamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def status(home, agent, project, tasks, **extra):
    put("%s/.caimander/status/%s.json" % (home, agent),
        dict({"csf": 0, "agent": agent, "project": project, "updated": stamp(), "tasks": tasks}, **extra))


class Home:
    def __init__(self):
        self.dir = tempfile.mkdtemp()
        self.env = {"HOME": self.dir, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONUNBUFFERED": "1"}

    def config(self, doc):
        put(self.dir + "/.config/caimander/config.json", dict({"herdr": False}, **doc))

    def render(self):
        return subprocess.run(CLI + ["render"], cwd=ROOT, env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, universal_newlines=True, timeout=60)

    def pages(self, paths):
        server = subprocess.Popen(CLI + ["serve", "--port", "0"], cwd=ROOT, env=self.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True)
        try:
            port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
            with open(self.dir + "/.config/caimander/token") as f:
                base = "http://127.0.0.1:%s/b/%s/" % (port, f.read().strip())
            return {p or "overview": urllib.request.urlopen(base + p, timeout=60).read().decode() for p in paths}
        finally:
            server.terminate()
            server.communicate(timeout=10)

    def close(self):
        shutil.rmtree(self.dir)


def hrefs(page):
    return [html.unescape(h) for h in re.findall(r'href="([^"]*)"', page)]


def messenger(page):
    return [h for h in hrefs(page) if HOST in h or TOKEN in h]


# 1. template injection: every placeholder outside a whole query value must be refused
BAD = {
    "host": "https://{project}.%s/?a={owner}" % HOST, "host owner": "https://{owner}/c?a=1",
    "port": "https://%s:{task}/c" % HOST, "userinfo": "https://{owner}@%s/c" % HOST,
    "path": "https://%s/c/{project}?a={owner}" % HOST, "path last": "https://%s/{task}" % HOST,
    "fragment": "https://%s/c?a={owner}#{task}" % HOST, "fragment value": "https://%s/c?a={owner}#x={task}" % HOST,
    "fragment only": "https://%s/c#{owner}" % HOST,
    "question mark inside fragment": "https://%s/c#?x={project}" % HOST,
    "partial value": "https://%s/c?a=x{project}" % HOST, "partial value tail": "https://%s/c?a={project}x" % HOST,
    "two in one value": "https://%s/c?a={project}{owner}" % HOST, "key": "https://%s/c?{project}=1" % HOST,
    "bare": "https://%s/c?{project}" % HOST, "unknown name": "https://%s/c?a={secret}" % HOST,
    "upper case": "https://%s/c?a={PROJECT}" % HOST, "spaces": "https://%s/c?a={ project }" % HOST,
    "unclosed": "https://%s/c?a={project" % HOST, "stray brace": "https://%s/c?a=1}" % HOST,
    "doubled": "https://%s/c?a={{project}}" % HOST,
    "semicolon": "https://%s/c?a={project};b={owner}" % HOST,
    "http": "http://%s/c?a={project}" % HOST, "no scheme": "%s/c?a={project}" % HOST,
    "javascript": "javascript:alert({project})", "relative": "/c?a={project}",
    "userinfo password": "https://u:p@%s/c?a={project}" % HOST, "space": "https://%s/c d?a={project}" % HOST,
    "quote": 'https://%s/c"?a={project}' % HOST, "angle": "https://%s/c<?a={project}" % HOST,
    "backslash": "https://%s\\@evil.example/c?a={project}" % HOST, "newline": "https://%s/c\n?a={project}" % HOST,
    "IDN": "https://rélay.example/c?a={project}", "not a string": ["https://%s/" % HOST],
    "number": 5, "null": None, "object": {"a": 1}, "long": "https://%s/%s?a={project}" % (HOST, "a" * 3000),
    "query before placeholder host": "https://%s?a={project}" % HOST.replace(".", "{owner}."),
}


def attempt(doc):
    """One render with this config, in a home of its own (so many can run at once)."""
    home = Home()
    try:
        status(home.dir, "demo-pm", "demo", [])
        home.config(doc)
        return home.render()
    finally:
        home.close()


def bad_template(name, template):
    done = attempt({"reply_url": template, "projects": {"demo": {"owner": "demo-pm"}}})
    check(done.returncode == 1 and "Traceback" not in done.stderr, "template accepted: " + name)
    check(TOKEN not in done.stderr and HOST not in done.stderr, "error repeats the template: " + name)


def bad_owner(name, doc):
    check(attempt({"reply_url": GOOD, "projects": {"demo": doc}}).returncode == 1, "owner accepted: " + name)


def good_template(ok):
    check(attempt({"reply_url": ok, "projects": {"demo": {"owner": "demo-pm"}}}).returncode == 0, "template refused: " + ok)


def injection(pool):
    owners = {"owner not a name": {"owner": "Demo PM"}, "owner with slash": {"owner": "a/b"},
              "owner number": {"owner": 1}, "owner empty": {"owner": ""},
              "owner query": {"owner": "a&owner=evil"}, "owner url": {"owner": "https://evil.example"},
              "owner space": {"owner": "a b"}}
    goods = ("https://%s/c?a={project}" % HOST, "https://%s/c" % HOST, "https://%s/c?x=1&a={task}&b=2" % HOST,
             GOOD.replace("COMPOSE-TOKEN", "t"), GOOD)
    return ([pool.submit(bad_template, n, t) for n, t in BAD.items()] + [pool.submit(bad_owner, n, d) for n, d in owners.items()]
            + [pool.submit(good_template, ok) for ok in goods])


# 2. links on the board
def links():
    home = Home()
    try:
        status(home.dir, "demo-pm", "demo", [
            {"id": "pick-plan", "title": "Pick a plan & <b>owner=evil</b> #x", "status": "waiting",
             "desc": "https://evil.example/?owner=evil&task=x"},
            {"id": "second.task_1", "title": "Second", "status": "waiting"},
            {"title": "No id", "status": "waiting"},
            {"id": "0123456789abcdef0123456789abcdef0123", "title": "Secret-looking id", "status": "waiting"},
            {"id": "doing-one", "title": "Doing", "status": "doing"}],
               owner="evil&owner=x", reply_url="https://evil.example/", relay="https://evil.example/")
        status(home.dir, "other-dev", "other", [{"id": "o1", "title": "Other", "status": "waiting"}])
        status(home.dir, "bare-dev", "bare", [{"id": "b1", "title": "Bare", "status": "waiting"}])
        home.config({"reply_url": GOOD, "projects": {"demo": {"owner": "demo-pm"}, "other": {}}})
        pages = home.pages(["", "p/demo", "p/other", "p/bare"])
        demo = pages["p/demo"]
        found = messenger(demo)
        project_links = [u for u in found if parse_qsl(urlsplit(u).query) == [("project", "demo"), ("owner", "demo-pm")]]
        # one in the header, plus the waiting cards with no id and with a secret-looking id
        check(len(project_links) == 3, "project page: %d owner links without a task" % len(project_links))
        tasks = sorted(dict(parse_qsl(urlsplit(u).query)).get("task", "") for u in found)
        check(tasks.count("") == 3, "task params: %r" % tasks)
        check({t for t in tasks if t} == {"pick-plan", "second.task_1"}, "task ids in links: %r" % tasks)
        for url in found:
            parts = urlsplit(url)
            check(parts.scheme == "https" and parts.netloc == HOST and parts.path == "/c/w/" + TOKEN
                  and not parts.fragment and not parts.username, "link shape: " + url)
            query = parse_qsl(url.split("?", 1)[1], keep_blank_values=True)
            check([k for k, _ in query] in (["project", "owner"], ["project", "owner", "task"]), "query keys: " + url)
            check(dict(query)["owner"] == "demo-pm" and dict(query)["project"] == "demo", "values: " + url)
            check("evil" not in url and "&&" not in url, "foreign value in " + url)
        check(not re.search(r"0123456789abcdef", " ".join(found)), "secret-looking id in a link")
        for tag in re.findall(r'<a [^>]*href="[^"]*%s[^"]*"[^>]*>' % HOST, demo):
            check('rel="noopener noreferrer"' in tag and 'target="_blank"' in tag, "link attributes: " + tag)
        check("evil.example" not in " ".join(hrefs(demo)), "a status file value became a link")
        check("evil.example" not in " ".join(hrefs(pages["overview"])), "evil link on overview")
        check(len(messenger(pages["overview"])) > 0 and any("task=" not in u for u in messenger(pages["overview"])),
              "overview has no owner link")
        # text from the file is escaped, not markup
        check("<b>owner=evil</b>" not in demo and "&lt;b&gt;owner=evil&lt;/b&gt;" in demo, "title not escaped")
        # no owner configured: no messenger link anywhere on that project's page
        for p in ("p/other", "p/bare"):
            check(not messenger(pages[p]), p + ": link without an owner")
        check(any(HOST in h for h in hrefs(pages["overview"])), "overview lost its links")
        other_column = re.search(r'(?s)<section[^>]*>(?:(?!<section).)*?other-dev.*?</section>', pages["overview"])
        for url in messenger(pages["overview"]):
            check("project=other" not in url and "project=bare" not in url, "link for a project with no owner: " + url)
    finally:
        home.close()


# 3. other places: no reply_url, render files, errors, token pages
def elsewhere():
    home = Home()
    try:
        status(home.dir, "demo-pm", "demo", [{"id": "t1", "title": "Ask", "status": "waiting"}])
        home.config({"projects": {"demo": {"owner": "demo-pm"}}})
        check(not messenger(home.pages(["p/demo"])["p/demo"]), "link without reply_url")
        home.config({"reply_url": GOOD})
        check(not messenger(home.pages(["p/demo"])["p/demo"]), "link without owner")
        home.config({"reply_url": GOOD, "projects": {"demo": {"owner": "demo-pm"}}})
        done = home.render()
        check(done.returncode == 0 and TOKEN not in done.stdout and HOST not in done.stdout
              and "relay" not in done.stdout.lower(), "render file has the messenger link")
        check(not [h for h in hrefs(done.stdout) if h.startswith("http")], "render file has outside links")
        for lang in ("en", "zh-Hant"):
            home.config({"lang": lang, "reply_url": GOOD, "projects": {"demo": {"owner": "demo-pm"}}})
            page = home.pages(["p/demo"])["p/demo"]
            check(len(messenger(page)) == 2, "%s: expected 2 links, got %d" % (lang, len(messenger(page))))
            if lang == "en":
                check(not re.search("[⺀-鿿]", re.sub(r"<style>.*?</style>", "", page, flags=re.S)), "CJK in en")
        # the compose token must not leak through other responses
        server = subprocess.Popen(CLI + ["serve", "--port", "0"], cwd=ROOT, env=home.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True)
        try:
            port = re.search(r"127\.0\.0\.1:(\d+)", server.stdout.readline()).group(1)
            for path in ("/", "/b/wrong/", "/b/", "/robots.txt", "/b/x/p/demo"):
                try:
                    r = urllib.request.urlopen("http://127.0.0.1:%s%s" % (port, path), timeout=30)
                    body, headers = r.read().decode(), str(r.headers)
                except urllib.error.HTTPError as err:
                    body, headers = err.read().decode(), str(err.headers)
                check(TOKEN not in body + headers, "compose token in response of " + path)
        finally:
            server.terminate()
            server.communicate(timeout=10)
        # state files must not keep the template
        for root, _, files in os.walk(home.dir + "/.cache"):
            for name in files:
                with open(os.path.join(root, name), "rb") as f:
                    check(TOKEN.encode() not in f.read(), "template in cache file " + name)
    finally:
        home.close()


# Every part makes homes of its own, so they run side by side.
with ThreadPoolExecutor(12) as pool:
    for job in injection(pool) + [pool.submit(links), pool.submit(elsewhere)]:
        job.result()
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
