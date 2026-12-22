"""M6 acceptance: task screenshots (SPEC section 10).

python3 -B tests/accept_m6.py [repo root]. Temporary HOME, real server, made-up images.
"""
import http.client
import json
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

ROOT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from caimander import images, spec  # noqa: E402

PLANTED = b"PLANTED7Q"
failures = []
T = tempfile.mkdtemp()
STATUS = T + "/.caimander/status"
CONFIG = T + "/.config/caimander/config.json"
ENV = {"HOME": T, "PATH": os.environ["PATH"], "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"}
CLI = [sys.executable, "-m", "caimander"]


def check(ok, what):
    if not ok:
        failures.append(what)
        print("FAIL " + what)


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


HEAD = chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
DATA = chunk(b"IDAT", zlib.compress((b"\0" + b"\x80" * 6) * 2))
PNG = images.PNG + HEAD + DATA + chunk(b"IEND", b"")


def png(*extra, end=b"", tail=b""):
    return images.PNG + HEAD + b"".join(extra) + DATA + chunk(b"IEND", end) + tail


def seg(marker, body):
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


JFIF = seg(0xE0, b"JFIF\0\x01\x02\0\0\x01\0\x01\0\0")
SCAN = seg(0xDA, b"\x01\x01\0\0\x3f\0") + b"\x12\xff\x00\x34\xff\xd0\x56"
BASE = seg(0xDB, b"\0" + b"\x01" * 64) + seg(0xC0, b"\x08\0\x02\0\x02\x01\x01\x11\0") + SCAN


def jpeg(*extra, app0=JFIF, between=b"", tail=b""):
    return b"\xff\xd8" + app0 + b"".join(extra) + BASE + between + b"\xff\xd9" + tail


DIRTY_PNG = {
    "tEXt": png(chunk(b"tEXt", b"Comment\0" + PLANTED)),
    "iTXt": png(chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + PLANTED)),
    "zTXt": png(chunk(b"zTXt", b"k\0\0" + zlib.compress(b"x") + PLANTED)),
    "eXIf": png(chunk(b"eXIf", b"MM\0*" + PLANTED)),
    "tIME-pHYs-private": png(chunk(b"tIME", PLANTED[:7]), chunk(b"pHYs", PLANTED[:9]), chunk(b"prVt", PLANTED)),
    "trailing": png(tail=PLANTED),
    "second image appended": png(tail=png(chunk(b"tEXt", b"a\0" + PLANTED))),
    "IEND with data": png(end=PLANTED),
}
THUMB = b"\xff\xd8" + PLANTED + b"\xff\xd9"
DIRTY_JPEG = {
    "APP1 EXIF with thumbnail": jpeg(seg(0xE1, b"Exif\0\0" + PLANTED + THUMB)),
    "APP1 XMP": jpeg(seg(0xE1, b"http://ns.adobe.com/xap/1.0/\0" + PLANTED)),
    "APP2 APP13 APP15": jpeg(seg(0xE2, PLANTED), seg(0xED, PLANTED), seg(0xEF, PLANTED)),
    "COM": jpeg(seg(0xFE, PLANTED)),
    "JFIF thumbnail": jpeg(app0=seg(0xE0, b"JFIF\0\x01\x02\0\0\x01\0\x01\x03\x01" + PLANTED)),
    "JFXX thumbnail": jpeg(seg(0xE0, b"JFXX\0\x10" + THUMB)),
    "COM between scans": jpeg(between=seg(0xFE, PLANTED) + SCAN),
    "trailing": jpeg(tail=PLANTED + THUMB),
    "JPGn extension segment": jpeg(seg(0xF0, PLANTED)),
}


def cleaning():
    for group, kind in ((DIRTY_PNG, "image/png"), (DIRTY_JPEG, "image/jpeg")):
        for name, data in group.items():
            out = images.clean(data)
            check(out is not None and out[0] == kind, "%s %s: rejected" % (kind, name))
            check(out is None or PLANTED not in out[1], "%s %s: hidden data is served" % (kind, name))
    rng = random.Random(1)
    seeds = list(DIRTY_PNG.values()) + list(DIRTY_JPEG.values())
    for _ in range(20000):
        data = bytearray(rng.choice(seeds))
        for _ in range(rng.randint(1, 6)):
            data[rng.randrange(len(data))] = rng.choice((0, 1, 0xD8, 0xD9, 0xDA, 0xFF, rng.randrange(256)))
        data = bytes(data[:rng.randint(0, len(data))] if rng.random() < .3 else data)
        try:
            images.clean(data)
        except Exception as error:
            check(False, "clean() raises %s on a damaged file" % type(error).__name__)
            break


def real_images():
    """A picture made by the system encoder must still open after cleaning."""
    if not shutil.which("sips"):
        return print("skip: no sips")
    put(T + "/real.png", PNG)
    subprocess.run(["sips", "-s", "format", "jpeg", T + "/real.png", "--out", T + "/real.jpg"],
                   check=True, stdout=subprocess.DEVNULL)
    for name in ("real.png", "real.jpg"):
        with open(T + "/" + name, "rb") as f:
            out = images.clean(f.read())
        check(out is not None, name + ": a real image is rejected")
        if out:
            put(T + "/clean-" + name, out[1])
            got = subprocess.run(["sips", "-g", "pixelWidth", T + "/clean-" + name], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT).stdout
            check(b"pixelWidth: 2" in got, name + ": cleaned image does not open")


def config(**image_settings):
    doc = {"lang": "zh-Hant", "herdr": False}
    if image_settings:
        doc["images"] = image_settings
    put(CONFIG, json.dumps(doc).encode())


# One time for every file: all agents here share project "demo" and the board keeps the newest copy of a shared task
# id ("ok" is in demo and more), so files written either side of a second boundary made the winner depend on speed.
UPDATED = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def status(agent, tasks, directory=STATUS):
    put("%s/%s.json" % (directory, agent), json.dumps({
        "csf": 0, "agent": agent, "project": "demo", "tasks": tasks,
        "updated": UPDATED}).encode())


def task(tid, *shots, **extra):
    return dict({"id": tid, "title": 'card "%s" <b>' % tid, "status": "waiting", "shots": list(shots)}, **extra)


class Server:
    def __enter__(self):
        self.process = subprocess.Popen(CLI + ["serve", "--port", "0"], cwd=ROOT, env=ENV, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, universal_newlines=True)
        self.port = int(re.search(r"127\.0\.0\.1:(\d+)", self.process.stdout.readline()).group(1))
        with open(T + "/.config/caimander/token") as f:
            self.token = f.read().strip()
        self.base = "/b/%s/" % self.token
        return self

    def __exit__(self, *exc):
        self.process.terminate()
        log = self.process.communicate(timeout=10)[0]
        check(self.token not in log and "Traceback" not in log, "server output holds the token or a traceback")

    def get(self, path, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path)
        r = c.getresponse()
        out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
        c.close()
        return out

    def shot(self, tid, name, agent="demo"):
        return self.get(self.base + "s/%s/%s/%s" % (agent, tid, name))


CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"


def check_headers(headers, what, images_on=True):
    want = {"content-security-policy": CSP + ("; img-src 'self'" if images_on else ""),
            "referrer-policy": "no-referrer", "x-robots-tag": "noindex", "cache-control": "no-store",
            "x-content-type-options": "nosniff"}
    for key, value in want.items():
        check(headers.get(key) == value, "%s: header %s is %r" % (what, key, headers.get(key)))


def paths_and_links():
    outside = T + "/outside"
    secret = png(chunk(b"IDAT", PLANTED))  # a valid PNG that must never leave
    put(outside + "/secret.png", secret)
    put(outside + "/dir/in.png", secret)
    assets = STATUS + "/demo.assets"
    put(assets + "/ok/a.png", PNG)
    put(assets + "/ok/b.jpg", jpeg(seg(0xE1, b"Exif\0\0" + PLANTED)))
    put(assets + "/ok/mismatch.png", jpeg())
    put(assets + "/ok/unlisted.png", secret)
    put(assets + "/other/c.png", secret)
    os.symlink(outside + "/secret.png", assets + "/ok/link.png")
    os.symlink(outside + "/dir", assets + "/linkdir")
    os.mkfifo(assets + "/ok/pipe.png")
    os.makedirs(assets + "/ok/dir.png")
    os.mkfifo(assets + "/fifodir")
    os.symlink(outside, STATUS + "/linked.assets")
    bad_names = ["../x.png", "/etc/x.png", "a/b.png", ".hidden.png", "A.PNG", 5, None]
    status("demo", [task("ok", "a.png", "b.jpg", "mismatch.png"), task("sym", "x.png"),
                    task("linkdir", "in.png"), task("fifodir", "x.png"),
                    {"id": "ok2", "title": "t", "status": "todo", "shots": bad_names},
                    {"title": "no id", "status": "todo", "shots": ["a.png"]},
                    {"id": "notlist", "title": "t", "status": "todo", "shots": "a.png"}])
    status("linked", [task("dir", "in.png")])
    status("more", [task("ok", "link.png", "pipe.png", "dir.png")])
    status("four", [task("f", "1.png", "2.png", "3.png", "4.png")])
    for n in "1234":
        put(STATUS + "/four.assets/f/%s.png" % n, PNG)
    for name in ("link.png", "pipe.png", "dir.png"):
        os.makedirs(STATUS + "/more.assets/ok", exist_ok=True)
    os.symlink(outside + "/secret.png", STATUS + "/more.assets/ok/link.png")
    os.mkfifo(STATUS + "/more.assets/ok/pipe.png")
    os.makedirs(STATUS + "/more.assets/ok/dir.png")
    for agent in ("demo", "linked", "more", "four"):
        check(spec.load("%s/%s.json" % (STATUS, agent)).status == "ok", agent + ": bad shots invalidate the file")

    config(enabled=True)
    with Server() as s:
        for name, kind in (("a.png", "image/png"), ("b.jpg", "image/jpeg"), ("mismatch.png", "image/jpeg")):
            code, headers, body = s.shot("ok", name)
            check(code == 200 and headers.get("content-type") == kind, "%s: %s %s" % (name, code, headers.get("content-type")))
            check(PLANTED not in body and int(headers["content-length"]) == len(body), name + ": body")
            check_headers(headers, name)
        for tid, name, agent in (("ok", "unlisted.png", "demo"), ("other", "c.png", "demo"), ("sym", "x.png", "demo"),
                                 ("linkdir", "in.png", "demo"), ("fifodir", "x.png", "demo"), ("dir", "in.png", "linked"),
                                 ("ok", "link.png", "more"), ("ok", "pipe.png", "more"), ("ok", "dir.png", "more"),
                                 ("f", "4.png", "four"), ("ok", "a.png", "nobody")):
            code, headers, body = s.shot(tid, name, agent)
            check(code == 404 and body == b"404\n", "%s/%s/%s: %d, want 404" % (agent, tid, name, code))
        check(s.shot("f", "3.png", "four")[0] == 200, "third shot not served")
        good = "s/demo/ok/a.png"
        for path in ("s/demo/ok/../ok/a.png", "s/demo/ok/%2e%2e/c.png", "s/demo/ok/..%2f..%2fdemo.json",
                     "s/demo/ok%2fa.png", "s/demo%2fok/a.png", "s/../demo.assets/ok/a.png", "s/demo/../a.png",
                     "s/demo/ok/..", "s/demo/ok//etc/passwd", "s/demo/ok/%2fetc%2fpasswd", "s//etc/passwd",
                     "s/demo/ok/..\\a.png", "s/demo/ok/a.png%00", "s/demo/ok/a.png/", "s/demo/ok/a.png?x=1",
                     "s/DEMO/ok/a.png", "s/demo/ok/A.PNG", "s/demo/ok", "s/demo/ok/%61.png", good + "/x",
                     "s/demo/ok2/../x.png", "../s/demo/ok/a.png"):
            code, headers, body = s.get(s.base + path)
            check(code == 404 and body == b"404\n", "path %s: %d" % (path, code))
            check_headers(headers, "404")
        for method in ("POST", "HEAD", "PUT"):
            check(s.get(s.base + good, method)[0] == 405, method + " on an image")

        for label, path in (("overview", s.base), ("project page", s.base + "p/demo")):
            code, headers, body = s.get(path)
            page = body.decode()
            check(code == 200, "%s %d" % (label, code))
            check_headers(headers, label)
            tags = re.findall(r"<img [^>]*>", page)
            sources = {re.search(r'src="([^"]*)"', t).group(1) for t in tags}
            want = {s.base + "s/demo/ok/" + n for n in ("a.png", "b.jpg", "mismatch.png")}
            want |= {s.base + "s/four/f/%s.png" % n for n in "123"}
            check(sources == want, "%s: img sources %s" % (label, sorted(x.replace(s.token, "T") for x in sources ^ want)))
            check(all(re.fullmatch(r'<img class="[a-z ]+" src="[^"<>]+" alt="[^"<>]*" loading="lazy">', t) for t in tags),
                  label + ": img tag shape")

        codes = [s.get("/b/wrong%d/%s" % (i, good))[0] for i in range(25)]
        check(codes[0] == 404 and codes[-1] == 429, "no rate limit on image paths: %s" % codes[-3:])
        check_headers(s.get("/b/wrong/" + good)[1], "429")
        check(s.shot("ok", "a.png")[0] == 200, "right token blocked")

    static = subprocess.run(CLI + ["render"], cwd=ROOT, env=ENV, stdout=subprocess.PIPE, timeout=60).stdout
    check(b"<img" not in static, "static render has images")

    # the status dir itself may be a symlink
    shutil.move(STATUS, T + "/real-status")
    os.symlink(T + "/real-status", STATUS)
    with Server() as s:
        check(s.shot("ok", "a.png")[0] == 200, "symlinked status dir not served")


def switched_off():
    for settings in ({}, {"enabled": False}, {"max_kb": 500}):
        config(**settings)
        with Server() as s:
            code, headers, body = s.shot("ok", "a.png")
            check(code == 404, "images %s: image %d" % (settings, code))
            check_headers(headers, "off", images_on=False)
            code, headers, body = s.get(s.base)
            check(code == 200 and b"<img" not in body, "images off: page has img")
            check_headers(headers, "off page", images_on=False)


def sizes_and_settings():
    def sized(total):
        return png(chunk(b"IDAT", b"\0" * (total - len(png()) - 12)))
    status("size", [task("s", "at.png", "over.png")])
    for kb, settings in ((500, {"enabled": True}), (1, {"enabled": True, "max_kb": 1}),
                         (10240, {"enabled": True, "max_kb": 10240})):
        put(STATUS + "/size.assets/s/at.png", sized(kb * 1024))
        put(STATUS + "/size.assets/s/over.png", sized(kb * 1024 + 1))
        config(**settings)
        with Server() as s:
            got = (s.shot("s", "at.png", "size")[0], s.shot("s", "over.png", "size")[0])
            check(got == (200, 404), "max_kb %d: %s" % (kb, got))
            check(b"s/size/s/over.png" not in s.get(s.base)[2], "oversize image linked")
    wrong = [{"enabled": True, "max_kb": v} for v in (0, -1, 10241, "500", 1.5, True, None)]
    wrong += [{"enabled": "yes"}, {"enabled": 1}]
    def refused(value):
        home = tempfile.mkdtemp(dir=T)  # a home of its own: these runs go side by side
        put(home + "/.config/caimander/config.json", json.dumps({"lang": "zh-Hant", "herdr": False, "images": value}).encode())
        done = subprocess.run(CLI + ["render"], cwd=ROOT, env=dict(ENV, HOME=home), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=60)
        check(done.returncode == 1 and b"config: images" in done.stderr and b"Traceback" not in done.stderr,
              "images=%s: exit %d" % (json.dumps(value), done.returncode))
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(refused, wrong + [True, [], "on", None]))


def broken():
    bad = {"magic.png": images.PNG, "short.png": PNG[:-6], "huge.png": images.PNG + b"\xff" * 12,
           "noihdr.png": images.PNG + DATA, "magic.jpg": b"\xff\xd8\xff", "short.jpg": jpeg()[:-2],
           "gif.png": b"GIF89a" + PLANTED, "svg.png": b"<svg onload=x>", "empty.png": b""}
    names = list(bad)
    for i in range(0, len(names), 3):
        status("br%d" % i, [task("b", *names[i:i + 3])])
        for name in names[i:i + 3]:
            put(STATUS + "/br%d.assets/b/%s" % (i, name), bad[name])
        check(spec.load(STATUS + "/br%d.json" % i).status == "ok", "broken image invalidates the file")
    config(enabled=True)
    with Server() as s:
        for i, name in enumerate(names):
            code = s.shot("b", name, "br%d" % (i // 3 * 3))[0]
            check(code == 404, "broken %s: %d" % (name, code))
        code, _, body = s.get(s.base)
        check(code == 200 and b"s/demo/ok/a.png" in body and "格式錯誤".encode() not in body, "broken images hurt the page")
        linked = [n for n in names if n.encode() in body]
        if linked:
            print("note: page still links broken files: " + ", ".join(linked))


try:
    for test in (cleaning, real_images, paths_and_links, switched_off, sizes_and_settings, broken):
        test()
finally:
    shutil.rmtree(T)
print("%d failure(s)" % len(failures))
sys.exit(1 if failures else 0)
