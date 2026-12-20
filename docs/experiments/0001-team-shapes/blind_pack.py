#!/usr/bin/env python3
"""Make the blind-review pack of one run: the code at the DONE3 commit with everything that shows the group taken out, plus
screenshots of the main pages at 390 px and 1440 px. Needs `playwright` for the screenshots (a throw-away virtual environment).

    python3 blind_pack.py --run RUN_DIR --out PACK_PARENT --public PUBLIC_DIR --map MAP_FILE [--code R7] [--no-shots]

RUN_DIR     the run's work folder (a git repository; it is not changed)
PACK_PARENT a folder; the pack is made in PACK_PARENT/<code>/
PUBLIC_DIR  this folder (it holds harness.py)
MAP_FILE    the private table code -> run name (one line is appended; keep it in a 0700 folder, never in the pack)
--code      the random code of the pack; by default `R` and a random number that is not in MAP_FILE yet

The pack holds: tree/ (the code), shots/<page>__<role>__<390|1440>.png, PAGES.md (which page, which role, the HTTP status),
and, NEXT TO the pack folder, <code>.SCRUB.txt (what was removed, and the lines of the code that still look like a trace of the group,
for a manual look; the reviewer must never get it).
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REMOVE_NAMES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md", ".claude", ".codex", ".gemini", ".cursor", ".git", ".gitignore", "__pycache__",
                "harness.py", "public_tests.py", "run.json"}
REMOVE_PATTERNS = [r"^STAGE[123]\.md$", r"^DONE[123]$", r"^WORKLIST", r"worklist", r"^roles?$", r"^TASKS?\.md$", r"^NOTES?\.md$",
                   r"^HANDOFF", r"^\.?status", r"\.db(-.*)?$", r"\.pyc$"]
TRACE = re.compile(r"(?i)\b(sub-?agent|claude|anthropic|opus|sonnet|fable|haiku|herdr|caimander|worklist|co-authored|agent:|\bpm\b|\bqa\b|\bdev\b|uiux|reviewer)\b")

PAGES = [  # (path with {p} property, {pid} settled period, {did} draft period, {tid} tenant, {iid} invoice), role
    ("/", "anon"), ("/app", "owner"), ("/properties", "owner"), ("/properties/{p}", "owner"), ("/periods/{did}/readings", "owner"),
    ("/periods/{pid}", "owner"), ("/receipt/{pid}/{tid}", "owner"), ("/overview", "owner"), ("/invoices", "owner"),
    ("/invoices/{iid}", "owner"), ("/tenants/{tid}", "owner"), ("/dashboard", "owner"), ("/notifications", "owner"),
    ("/app", "tenant"), ("/my", "tenant"), ("/receipt/{pid}/{tid}", "tenant"), ("/invoices", "tenant"), ("/invoices/{iid}", "tenant"),
    ("/tenants/{tid}", "tenant"), ("/notifications", "tenant"),
]


def first_commit_with(run, name):
    out = subprocess.run(["git", "-C", run, "log", "--reverse", "--format=%H", "--diff-filter=A", "--", name],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode().split()
    return out[0] if out else None


def scrub(tree):
    removed = []
    for root, dirs, files in os.walk(tree, topdown=True):
        for name in list(dirs) + list(files):
            if name in REMOVE_NAMES or any(re.search(p, name) for p in REMOVE_PATTERNS):
                path = os.path.join(root, name)
                removed.append(os.path.relpath(path, tree))
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                    if name in dirs:
                        dirs.remove(name)
                else:
                    os.remove(path)
    hits = []
    for root, _, files in os.walk(tree):
        for name in files:
            path = os.path.join(root, name)
            try:
                text = open(path, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                continue
            for n, line in enumerate(text.splitlines(), 1):
                if TRACE.search(line):
                    hits.append("%s:%d: %s" % (os.path.relpath(path, tree), n, line.strip()[:160]))
    return removed, hits


def seed(server):
    """A small made-up house with data for every page. Returns the ids and the two logins."""
    o = server.owner()
    pid, suites, people = server.setup(o, units=2, tenants=2, name="Maple House",
                                       contract_end="2031-12-31", monthly_rent=9000, due_day=5, deposit=18000)
    st, rate = o.json("POST", "/api/properties/%d/rates" % pid, {"name": "demo flat", "service": "power", "kind": "flat",
                                                                 "flat": {"summer": "5.50", "nonsummer": "4.20"}})
    st, common = o.json("POST", "/api/properties/%d/meters" % pid, {"name": "Hall"})
    def readings(a, b, c):
        return [{"meter_id": suites[0]["meter_id"], "start": a[0], "end": a[1]}, {"meter_id": suites[1]["meter_id"], "start": b[0], "end": b[1]},
                {"meter_id": common["id"], "start": c[0], "end": c[1]}]
    st, settled = o.json("POST", "/api/properties/%d/periods" % pid, {"service": "power", "start": "2031-06-01", "end": "2031-06-30",
                                                                      "rate_id": rate["id"], "readings": readings((100, 210), (50, 140), (10, 40))})
    o.json("POST", "/api/periods/%d/settle" % settled["id"])
    st, july = o.json("POST", "/api/properties/%d/periods" % pid, {"service": "power", "start": "2031-07-01", "end": "2031-07-31",
                                                                   "rate_id": rate["id"], "readings": readings((210, 300), (140, 200), (40, 70))})
    o.json("POST", "/api/periods/%d/settle" % july["id"])
    st, draft = o.json("POST", "/api/properties/%d/periods" % pid, {"service": "power", "start": "2031-08-01", "end": "2031-08-31",
                                                                    "rate_id": rate["id"], "readings": readings((300, 380), (200, 260), (70, 95))})
    server.set_clock("2031-06-25T02:00:00Z")
    st, made = o.json("POST", "/api/invoices/generate", {"month": "2031-07"})
    inv = (made or {}).get("invoices", [{}])[0] if isinstance(made, dict) else {}
    iid = inv.get("id", 1)
    o.json("POST", "/api/invoices/%d/payments" % iid, {"amount": 4000, "date": "2031-06-26"})
    server.set_clock("2031-07-10T02:00:00Z")
    o.json("POST", "/api/notifications/tick")
    return {"p": pid, "pid": settled["id"], "did": draft["id"], "tid": people[0]["id"], "iid": iid}, o


def shots(program, public, outdir, sizes=((390, 844), (1440, 900))):
    sys.path.insert(0, public)
    import harness
    from playwright.sync_api import sync_playwright
    harness.CMD[:] = [sys.executable, program]
    server = harness.Server()
    lines = []
    try:
        ids, owner = seed(server)
        tenant = server.login(("t1", "tenantpass1"))
        base = "http://127.0.0.1:%d" % server.port
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for path_t, role in PAGES:
                path = path_t.format(**ids)
                client = {"owner": owner, "tenant": tenant}.get(role)
                status = client.req("GET", path)[0] if client else server.client().req("GET", path)[0]
                for w, h in sizes:
                    ctx = browser.new_context(viewport={"width": w, "height": h})
                    if client:
                        ctx.add_cookies([{"name": "session", "value": client.cookie, "url": base}])
                    page = ctx.new_page()
                    try:
                        page.goto(base + path, wait_until="networkidle", timeout=15000)
                        name = "%s__%s__%d.png" % (re.sub(r"[^a-z0-9]+", "-", path_t.strip("/").lower()) or "home", role, w)
                        page.screenshot(path=os.path.join(outdir, name), full_page=True)
                    except Exception as error:  # a page that does not load is a finding, not a crash
                        status = "%s (%s)" % (status, type(error).__name__)
                    ctx.close()
                lines.append("| `%s` | %s | %s |" % (path_t, role, status))
            browser.close()
    finally:
        server.close()
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--public", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--code")
    ap.add_argument("--no-shots", action="store_true")
    a = ap.parse_args()
    used = open(a.map).read() if os.path.exists(a.map) else ""
    code = a.code
    while not code or re.search(r"^%s\b" % re.escape(code), used, re.M):
        code = "R%d" % random.randint(10, 99)
    sha = first_commit_with(a.run, "DONE3")
    if not sha:
        sys.exit("no commit holds DONE3")
    pack = os.path.join(os.path.abspath(a.out), code)
    os.makedirs(os.path.join(pack, "shots"), exist_ok=True)
    os.chmod(pack, 0o700)
    tree = os.path.join(pack, "tree")
    os.makedirs(tree)
    tar = subprocess.Popen(["git", "-C", a.run, "archive", sha], stdout=subprocess.PIPE)
    subprocess.run(["tar", "-x", "-C", tree], stdin=tar.stdout, check=True)
    tar.wait()
    removed, hits = scrub(tree)
    with open(pack + ".SCRUB.txt", "w", encoding="utf-8") as f:   # next to the pack, not in it
        f.write("removed:\n" + "\n".join(removed) + "\n\nlines that still look like a trace (look at them by hand; the reviewer must not see this file):\n" + "\n".join(hits) + "\n")
    rows = []
    if not a.no_shots:
        rows = shots(os.path.join(tree, "roommeter.py"), os.path.abspath(a.public), os.path.join(pack, "shots"))
    with open(os.path.join(pack, "PAGES.md"), "w", encoding="utf-8") as f:
        f.write("| page | role | HTTP status |\n|---|---|---|\n" + "\n".join(rows) + "\n")
    with open(a.map, "a", encoding="utf-8") as f:
        f.write("%s %s %s\n" % (code, os.path.basename(os.path.abspath(a.run)), sha[:10]))
    os.chmod(a.map, 0o600)
    print(json.dumps({"code": code, "pack": pack, "removed": len(removed), "trace_lines": len(hits), "pages": len(rows)}))


if __name__ == "__main__":
    main()
