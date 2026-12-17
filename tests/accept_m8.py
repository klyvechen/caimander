"""M8 acceptance: English and Traditional Chinese.

python3 -B tests/accept_m8.py [repo root] [--shots DIR [--port N]]
Temporary HOME and ASCII-only data, so any CJK on an English page comes from the program.
"""
import glob
import json
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

args = sys.argv[1:]
SHOTS = args[args.index("--shots") + 1] if "--shots" in args else None
PORT = args[args.index("--port") + 1] if "--port" in args else "0"
ROOT = os.path.abspath(args[0] if args and not args[0].startswith("--") else
                       os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from caimander import i18n  # noqa: E402

CJK = re.compile("[⺀-鿿가-힯豈-﫿︰-﹏＀-￯]")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
failures = []


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def tables():
    en, zh = i18n.EN, i18n.TEXT["zh-Hant"]
    base = lambda table: {k[:-4] if k.endswith(".one") else k for k in table}
    check(base(en) == base(zh), "keys differ: %s" % sorted(base(en) ^ base(zh)))
    fields = lambda s: {f for _, f, _, _ in string.Formatter().parse(s) if f}
    for key in base(en) & base(zh):
        check(fields(en[key]) == fields(zh[key]), "%s: placeholders differ" % key)
    check(not [k for k, v in en.items() if CJK.search(v)], "CJK in the English table")
    families = {k.split(".")[0] for k in en}
    for path in glob.glob(ROOT + "/caimander/**/*.py", recursive=True):
        if path.endswith("i18n.py"):
            continue
        with open(path, encoding="utf-8") as f:
            source = f.read()
        for key in re.findall(r'\bt\(\s*"([a-z_.0-9]+)"', source):
            if not key.endswith("."):  # a prefix completed at run time
                check(key in en and key in zh, "%s uses a missing key: %s" % (os.path.basename(path), key))
        # keys chosen at run time are still written out as strings
        for key in re.findall(r'"((?:%s)\.[a-z_]+)"' % "|".join(families), source):
            if not key.endswith((".db", ".json", ".css")):  # file names
                check(key in base(en), "%s names a missing key: %s" % (os.path.basename(path), key))


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data).encode())


def seed(home, lang):
    """Every state the board can be in."""
    now = datetime.now(timezone.utc)
    iso = lambda hours=0: (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    status = home + "/.caimander/status/"

    def agent(name, project, tasks, hours=0, **extra):
        put(status + name + ".json", dict({"csf": 0, "agent": name, "project": project, "updated": iso(hours),
                                          "tasks": tasks}, **extra))

    def task(tid, state, title, **extra):
        return dict({"id": tid, "title": title, "status": state}, **extra)
    agent("shop-dev", "demo-shop", [
        task("pricing", "waiting", "Pick two or three pricing tiers", desc="Both drafts are ready.\nChoose one."),
        task("login", "doing", "Redesign the login page"), task("tests", "todo", "Add unit tests"),
        task("secret", "todo", "Rotate " + "s" + "k-" + "fakefake0000fakefake0000", shots=["a.png"])]
        + [task("d%d" % i, "done", "Finished item %d" % i) for i in range(12)], state="working")
    agent("shop-pm", "demo-shop", [], hours=30, state="blocked")
    agent("docs-writer", "kiwi-docs", [task("api", "doing", "Translate the API reference")], hours=60, state="idle")
    agent("lab-bot", "lab-notes", [], state="done")
    agent("data-bot", "acme-web", [task("mig", "waiting", "Retry the migration?")])
    agent("far-away", "pixel-app", [])
    put(status + "old-bot.json", {"updated": iso(), "tasks": [{"title": "Legacy card", "status": "doing"}]})
    put(status + "broken.json", b"{")
    put(status + "future.json", {"csf": 9})
    put(status + "Bad Name.json", b"{}")
    month = now.astimezone().strftime("%Y-%m")
    line = {"csf": 0, "ts": iso(), "provider": "demo", "model": "m", "input": 2000000, "output": 10, "cache_read": 5000000}
    put("%sshop-dev.usage.%s.jsonl" % (status, month),
        (json.dumps(dict(line, task="login")) + "\n" + json.dumps(line) + "\nbad\n").encode())
    put("%sdata-bot.usage.%s.jsonl" % (status, month), (json.dumps(dict(line, input=850, output=0)) + "\n").encode())
    put("%slab-bot.usage.%s.jsonl" % (status, month), (json.dumps(line) + "\n").encode() * 25000)
    png = glob.glob(ROOT + "/design/**/*.png", recursive=True)
    sys.path.insert(0, ROOT + "/tests")
    import zlib
    chunk = lambda k, b: len(b).to_bytes(4, "big") + k + b + zlib.crc32(k + b).to_bytes(4, "big")
    picture = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", (160).to_bytes(4, "big") + (90).to_bytes(4, "big") + b"\x08\x02\0\0\0")
               + chunk(b"IDAT", zlib.compress((b"\0" + b"\x40\x90\xa0" * 160) * 90)) + chunk(b"IEND", b""))
    put(status + "shop-dev.assets/secret/a.png", picture)
    put(home + "/.config/caimander/config.json", {
        "lang": lang, "machine": "laptop", "herdr": False, "images": {"enabled": True},
        "budgets": {"demo-shop": {"weekly_tokens": 3000000}, "acme-web": {"weekly_tokens": 1000},
                    "kiwi-docs": {"weekly_tokens": 9000000}},
        "remotes": [{"machine": "build-box", "host": "build-box", "usage": True}],
        "projects": {"demo-shop": {"description": "A made-up shop.", "links": {
            "github": "https://github.com/example/demo-shop", "staging": "https://staging.example.com"}}}})


PAGES = ("", "p/demo-shop", "p/acme-web", "p/lab-notes", "p/kiwi-docs", "p/old-bot", "p/pixel-app")


def boards():
    langs = ("en", "zh-Hant")
    if PORT != "0":  # a fixed port cannot be shared by two servers
        for lang in langs:
            board(lang)
        return
    with ThreadPoolExecutor(2) as pool:
        for job in [pool.submit(board, lang) for lang in langs]:
            job.result()


def board(lang):
    home = tempfile.mkdtemp()
    put(home + "/bin/ssh", b"#!/bin/sh\nexit 255\n")
    os.chmod(home + "/bin/ssh", 0o700)
    env = {"HOME": home, "PATH": home + "/bin:" + os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONUNBUFFERED": "1", "LANG": "zh_TW.UTF-8" if lang == "en" else "en_US.UTF-8"}  # config wins
    cli = [sys.executable, "-m", "caimander"]
    try:
        seed(home, lang)
        pages = {"static": subprocess.run(cli + ["render"], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                          timeout=120).stdout.decode()}
        server = subprocess.Popen(cli + ["serve", "--port", PORT], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, universal_newlines=True)
        try:
            first = server.stdout.readline()
            port = re.search(r"127\.0\.0\.1:(\d+)", first).group(1)
            with open(home + "/.config/caimander/token") as f:
                base = "http://127.0.0.1:%s/b/%s/" % (port, f.read().strip())
            for path in PAGES:
                pages[path or "overview"] = urllib.request.urlopen(base + path, timeout=120).read().decode()
            if SHOTS:
                os.makedirs(SHOTS, exist_ok=True)
                for label, path, height in (("overview", "", 2200), ("project", "p/demo-shop", 2400)):
                    for width in (1440, 390) if label == "overview" else (1440,):
                        out = "%s/%s-%s-%d.png" % (os.path.abspath(SHOTS), lang, label, width)
                        try:
                            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run",
                                            "--user-data-dir=%s/chrome" % home, "--screenshot=" + out,
                                            "--window-size=%d,%d" % (width, height), base + path],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
                        except subprocess.TimeoutExpired:
                            pass  # headless Chrome writes the file but may not exit
                        check(os.path.exists(out), "no screenshot " + out)
        finally:
            server.terminate()
            first += server.communicate(timeout=10)[0]
        if lang == "en":
            check(not CJK.search(first), "serve output has CJK: " + first.strip()[:80])
        for name, page in pages.items():
            check('<html lang="%s">' % lang in page, "%s %s: html lang" % (lang, name))
            shown = re.sub(r"/\*.*?\*/", "", page, flags=re.S)  # CSS comments are not interface
            if lang == "en":
                found = sorted(set(CJK.findall(shown)))
                check(not found, "en %s: CJK %s" % (name, "".join(found)[:40]))
            text = re.sub(r"<style>.*?</style>|<[^<>]*>", " ", shown, flags=re.S)
            raw = [k for k in i18n.EN if re.search(r"(?<![\w./-])%s(?![\w/-])" % re.escape(k), text)
                   and "." in k]  # one-word keys are also ordinary words
            check(not raw, "%s %s: key on screen %s" % (lang, name, raw))
            check(not re.search(r"\{[a-z_]+\}", text), "%s %s: unfilled placeholder" % (lang, name))
    finally:
        shutil.rmtree(home)


def messages():
    """CLI messages: check and help follow LANG, config errors too."""
    home = tempfile.mkdtemp()
    env = {"HOME": home, "PATH": os.environ["PATH"], "LANG": "en_US.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
           "COLUMNS": "100"}
    cli = [sys.executable, "-m", "caimander"]

    def run(*command, env=env):
        done = subprocess.run(cli + list(command), cwd=ROOT, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)
        check("Traceback" not in done.stdout, "%s: traceback" % command[0])
        check(not CJK.search(done.stdout), "%s %s: CJK in %s" % (command[0], command[-1][-30:], done.stdout[:80]))
        return done
    try:
      with ThreadPoolExecutor(8) as pool:  # the runs share nothing; each wrong config gets a home of its own
        jobs = [pool.submit(run, *([command] if command == "--help" else [command, "--help"]))
                for command in ("--help", "check", "serve", "render", "usage")]
        jobs += [pool.submit(run, "check", path)
                 for path in sorted(glob.glob(ROOT + "/tests/fixtures/bad/*.json")) + [home + "/none.json", home]]
        wrong = [[], {"lang": "fr"}, {"lang": 1}, {"herdr": 1}, {"images": []}, {"images": {"max_kb": 0}},
                 {"images": {"enabled": 1}}, {"projects": []}, {"projects": {"a": {"links": []}}},
                 {"projects": {"a": {"links": {"github": "http://x"}}}}, {"projects": {"a": {"description": 1}}},
                 {"projects": {"a": {"links": {"k%d" % i: "https://example.com" for i in range(5)}}}},
                 {"agents": {"a": {}}}, {"machine": "A B"}, {"status_dirs": 1}, {"remotes": 1},
                 {"remotes": [{"host": "-x"}]}, {"remotes": [{"host": "x", "usage": 1}]}, {"budgets": []},
                 {"budgets": {"A B": {}}}, {"budgets": {"a": {}}}, {"remotes": [{"host": "x", "machine": "local"}]}]
        def render_wrong(doc):
            own = tempfile.mkdtemp(dir=home)
            put(own + "/.config/caimander/config.json", doc)
            check(run("render", env=dict(env, HOME=own)).returncode == 1, "config accepted: %s" % json.dumps(doc))

        jobs += [pool.submit(render_wrong, doc) for doc in wrong]
        for job in jobs:
            job.result()
    finally:
        shutil.rmtree(home)


tables()
boards()
messages()
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
