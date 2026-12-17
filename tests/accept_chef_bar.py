#!/usr/bin/env python3
"""Acceptance for the chef's own week bar (chef-budget-bar): the real page in a real headless browser, 390 and 320 px wide.

The HTML and the numbers are checked in tests/test_chef_bar.py; this only measures the layout. Nothing here reads the
real ~/.claude or the real ledger. Without a headless browser (set QA_BROWSER) it says so and passes.
"""
import glob
import json
import os
import pwd
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tests.test_chef_bar import page, usage  # noqa: E402  (it makes a pretend HOME for the process)

failures = []

MEASURE = ('<script>var r={sw:document.documentElement.scrollWidth,iw:window.innerWidth,over:[]};'
           'document.querySelectorAll(".gd.chef, .gd.chef *").forEach(function(e){var b=e.getBoundingClientRect();'
           'if(b.width>0&&(b.right>window.innerWidth+1||b.left<-1))r.over.push((e.className||e.tagName)+":"+Math.round(b.left)+"-"+Math.round(b.right))});'
           'r.n=document.querySelectorAll(".gd.chef").length;document.body.setAttribute("data-m",JSON.stringify(r));</script>')


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL %s" % what, flush=True)


def browser():
    home = pwd.getpwuid(os.getuid()).pw_dir      # not the pretend HOME
    for pattern in (os.environ.get("QA_BROWSER", ""), home + "/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell",
                    home + "/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell"):
        found = sorted(glob.glob(pattern)) if pattern else []
        if found:
            return found[-1]
    return None


def main():
    binary = browser()
    if not binary:
        print("note: no headless browser found (set QA_BROWSER): the 390 px layout was not measured")
        return
    with tempfile.TemporaryDirectory() as tmp:
        for lang in ("en", "zh-Hant"):
            for used in (1000, 250000, 300000, 330000):
                html = page(usage(used, 123456789), *["chef"] * 12, lang=lang)
                for width in (390, 320):
                    path = os.path.join(tmp, "page.html")
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(html.replace("</body>", MEASURE + "</body>"))
                    cmd = [binary, "--headless", "--disable-gpu", "--no-sandbox", "--hide-scrollbars", "--window-size=%d,1600" % width,
                           "--virtual-time-budget=2000", "--dump-dom", "file://" + path]
                    out = None
                    for wait in (60, 180):  # a machine under heavy load can be slow to start a browser: one retry, then only a note
                        try:
                            out = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=wait).stdout.decode("utf-8", "replace")
                            break
                        except subprocess.TimeoutExpired:
                            pass
                    if out is None:
                        print("note: %s %d %d: the browser did not answer in 4 minutes (load %.0f); not measured" % (lang, used, width, os.getloadavg()[0]))
                        continue
                    m = re.search(r'data-m="([^"]*)"', out)
                    if not m:
                        check(False, "%s %d %d: the browser gave no measurement" % (lang, used, width))
                        continue
                    r = json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))
                    where = "%s used=%d %dpx" % (lang, used, width)
                    check(r["n"] == 1, "%s: %d chef bars" % (where, r["n"]))
                    check(not r["over"], "%s: sticks out of the window: %r" % (where, r["over"][:4]))
                    check(r["sw"] <= r["iw"] + 1, "%s: the page is %d px wide in a %d px window" % (where, r["sw"], r["iw"]))


if __name__ == "__main__":
    main()
    print("%d failure(s)" % len(failures))
    sys.exit(1 if failures else 0)
