#!/usr/bin/env python3
"""Compares a live static site with what was published to it. Sends GET requests only.

    python3 scripts/compare_site.py origin/site-live https://<project>.pages.dev      (after `git fetch`; or a zip instead)

Every file of that commit must come back byte for byte (an index.html at its folder's address, 404.html as the answer to an unknown
address, _headers not at all). A stylesheet or script is asked for as the pages link it, with ?v=<hash of the file>. It prints the status and headers of the front page, one .md file and an unknown address.
Redirects are not followed. Exit code 1 when anything differs."""
import hashlib
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

UNKNOWN = "no-such-page-for-the-check"


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def get(url):
    """(status, headers, body); status 0 when there is no answer."""
    request = urllib.request.Request(url, headers={"User-Agent": "caimander-compare"})
    try:
        with urllib.request.build_opener(_Stay).open(request, timeout=30) as answer:
            return answer.status, answer.headers.items(), answer.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.headers.items(), error.read()
    except (OSError, ValueError):
        return 0, [], b""


def compare(zip_path, base):
    """(number of files compared, [what differs])."""
    base = base.rstrip("/") + "/"
    with zipfile.ZipFile(zip_path) as z:
        files = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    missing_status, missing_headers, missing_body = get(base + UNKNOWN)
    md = next((n for n in sorted(files) if n.endswith(".md")), None)
    shown, wrong = [("front page", "", get(base))], []
    if md:
        shown.append((".md file", md, get(base + urllib.parse.quote(md))))
    shown.append(("unknown address", UNKNOWN, (missing_status, missing_headers, missing_body)))
    for title, path, (status, headers, _) in shown:
        print("== %s: %s%s -> %d" % (title, base, path, status))
        for name, value in headers:
            print("   %s: %s" % (name, value))
    if missing_status != 404:
        wrong.append("%s: status %d, not 404" % (UNKNOWN, missing_status))
    for name, data in sorted(files.items()):
        if name == "_headers":
            status = get(base + name)[0]
            if status != 404:
                wrong.append("_headers: status %d, it should not be served" % status)
            continue
        if name == "404.html":
            status, body = 200, missing_body
        else:
            path = name[:-len("index.html")] if name == "index.html" or name.endswith("/index.html") else name
            stamp = "?v=" + hashlib.sha256(data).hexdigest()[:10] if name.startswith("assets/") and name.endswith((".css", ".js")) else ""
            status, _, body = get(base + urllib.parse.quote(path) + stamp)
        if status != 200:
            wrong.append("%s: status %d" % (name, status))
        elif body != data:
            wrong.append("%s: the content differs" % name)
    return len(files), wrong


def main(argv):
    if len(argv) != 2 or not argv[1].startswith(("https://", "http://")):
        print(__doc__, file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as work:
        source = argv[0]
        if not os.path.isfile(source):                 # a branch or a commit of this repository
            source = os.path.join(work, "site.zip")
            root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            subprocess.run(["git", "-C", root, "archive", "--format=zip", "-o", source, argv[0]], check=True)
        number, wrong = compare(source, argv[1])
    print("\n".join(wrong + ["%d files, %d differences" % (number, len(wrong))]))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
