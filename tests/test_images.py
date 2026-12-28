"""All images here are synthetic."""
import json
import os
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from unittest import mock

from caimander import board, config, images, server, spec

SECRET = b"PLANTED-METADATA"


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def segment(marker, body):
    return bytes((0xFF, marker)) + struct.pack(">H", len(body) + 2) + body


HEAD = images.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
PIXELS = chunk(b"IDAT", zlib.compress(b"\0\0")) + chunk(b"IEND", b"")
PNG = HEAD + chunk(b"tEXt", b"k\0" + SECRET) + chunk(b"eXIf", SECRET) + PIXELS + SECRET
PNG_CLEAN = HEAD + PIXELS

JFIF = b"JFIF\0\x01\x02\x00\x00\x01\x00\x01"
SCAN = segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56"
JPEG = (b"\xff\xd8" + segment(0xE0, JFIF + b"\x01\x01\xaa\xbb\xcc") + segment(0xE0, b"JFXX\0" + SECRET)
        + segment(0xE1, b"Exif\0\0" + SECRET) + segment(0xED, SECRET) + segment(0xFE, SECRET)
        + segment(0xDB, b"\x00" * 65) + SCAN + segment(0xFE, SECRET) + SCAN + b"\xff\xd9" + SECRET)


class SpecTest(unittest.TestCase):
    def test_bad_shots_only_lose_the_image(self):
        def shots(**task):
            doc = {"csf": 0, "agent": "a", "project": "p", "updated": "2026-12-11T12:00:00Z",
                   "tasks": [dict({"title": "t", "status": "todo"}, **task)]}
            result = spec.parse(json.dumps(doc).encode(), "a", datetime(2026, 12, 11, 12, tzinfo=timezone.utc))
            self.assertEqual("ok", result.status, result.error)
            return result.data["tasks"][0]["shots"]

        self.assertEqual(["a.png", "b.jpg", "c.jpeg"], shots(id="x", shots=[
            "../e.png", "A.png", ".h.png", "a.gif", "d/e.png", "a.png\n", 5, None,
            "a.png", "a.png", "b.jpg", "c.jpeg", "d.png"]))
        self.assertEqual([], shots(shots=["a.png"]))  # no id
        for bad in ("a.png", {"a": 1}, 7, None):
            self.assertEqual([], shots(id="x", shots=bad))


class CleanTest(unittest.TestCase):
    def test_metadata_and_trailing_bytes_are_gone(self):
        self.assertEqual(("image/png", PNG_CLEAN), images.clean(PNG))
        kind, out = images.clean(JPEG)
        self.assertEqual("image/jpeg", kind)
        self.assertNotIn(SECRET, out)
        self.assertNotIn(b"\xaa\xbb\xcc", out)  # the JFIF thumbnail
        self.assertEqual(2, out.count(SCAN))  # picture data is untouched
        self.assertTrue(out.endswith(b"\xff\xd9"))
        self.assertEqual(out, images.clean(out)[1])

    def test_broken_files_are_refused(self):
        for data in (b"<svg/>", images.PNG, images.PNG + PIXELS, HEAD, PNG_CLEAN[:-4], b"\xff\xd8\xff",
                     b"\xff\xd8" + segment(0xDB, b"x"), b"\xff\xd8\xff\xe1\xff\xff", JPEG[:40]):
            self.assertIsNone(images.clean(data), data[:20])


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        env = mock.patch.dict(os.environ, HOME=self.root)
        env.start()
        self.addCleanup(env.stop)
        self.dir = os.path.join(self.root, "status")
        self.write("outside/x/secret.png", PNG)
        self.write("status/demo.assets/t1/ok.png", PNG)
        self.write("status/demo.assets/t1/photo.jpg", JPEG)
        self.write("status/demo.assets/t1/unlisted.png", PNG)
        self.write("status/demo.assets/t2/fake.png", b"<html>")
        self.write("status/demo.assets/t2/big.png", PNG_CLEAN + b"x" * (1536 * 1024))  # 1.5 MB
        os.symlink(self.root + "/outside/x/secret.png", self.dir + "/demo.assets/t2/link.png")
        os.symlink(self.root + "/outside/x", self.dir + "/demo.assets/t3")  # a linked directory
        tasks = [{"id": i, "title": "T " + i, "status": s, "shots": shots} for i, s, shots in (
            ("t1", "waiting", ["ok.png", "photo.jpg", "missing.png"]),
            ("t2", "doing", ["fake.png", "big.png", "link.png"]), ("t3", "todo", ["secret.png"]))]
        self.write("status/demo.json", json.dumps(
            {"csf": 0, "agent": "demo", "project": "p", "tasks": tasks,
             "updated": datetime.now(timezone.utc).isoformat()}).encode())

    def write(self, path, data):
        path = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)

    def start(self, on, **more):
        settings = config.Config("laptop", (self.dir,), {}, False, images=on, **more)
        web = server.make_server(settings, "T" * 43, 0)
        threading.Thread(target=web.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        self.base = "http://127.0.0.1:%d/b/%s/" % (web.server_port, "T" * 43)
        return web

    def get(self, url):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    def test_only_listed_good_files_are_served_clean(self):
        self.start(True)
        for name, kind in (("ok.png", "image/png"), ("photo.jpg", "image/jpeg")):
            status, headers, body = self.get(self.base + "s/demo/t1/" + name)
            self.assertEqual((200, kind), (status, headers["Content-Type"]))
            self.assertNotIn(SECRET, body)
            self.assertIn("img-src 'self'", headers["Content-Security-Policy"])
            self.assertEqual(("no-store", "same-origin"), (headers["Cache-Control"], headers["Referrer-Policy"]))
        for path in ("demo/t1/unlisted.png", "demo/t1/missing.png", "demo/t2/fake.png", "demo/t2/big.png",
                     "demo/t2/link.png", "demo/t3/secret.png", "demo/t1/../t1/ok.png", "demo/../ok.png",
                     "../demo/t1/ok.png", "demo/t1/%2e%2e", "demo/t9/ok.png", "none/t1/ok.png",
                     "demo/t1/ok.png/", "demo/t1/ok.png?x=1"):
            self.assertEqual(404, self.get(self.base + "s/" + path)[0], path)
        wrong = self.base.replace("T" * 43, "wrong") + "s/demo/t1/ok.png"
        self.assertEqual(404, self.get(wrong)[0])

        for page in (self.base, self.base + "p/p"):
            body = self.get(page)[2].decode()
            self.assertIn('src="/b/%s/s/demo/t1/ok.png"' % ("T" * 43), body)
            self.assertEqual(2, body.count("<img "))  # only the two that can be served

    def test_size_limit_is_configurable(self):
        path = os.path.join(self.root, "c.json")

        def load(value):
            self.write("c.json", json.dumps({"images": value}).encode())
            c = config.load(path)
            return c.images, c.image_max_kb

        self.assertEqual((True, 500), load({"enabled": True}))
        self.assertEqual((False, 2048), load({"max_kb": 2048}))
        for bad in (False, {"max_kb": 99999}, {"max_kb": 0}, {"max_kb": True}, {"max_kb": 1.5},
                    {"enabled": "yes"}):
            self.assertRaises(ValueError, load, bad)
        self.start(True, image_max_kb=2048)
        status, _, body = self.get(self.base + "s/demo/t2/big.png")
        self.assertEqual((200, PNG_CLEAN), (status, body))

    def test_off_by_default(self):
        self.assertFalse(config.load(os.path.join(self.root, "none.json")).images)
        self.start(False)
        status, headers, _ = self.get(self.base + "s/demo/t1/ok.png")
        self.assertEqual(404, status)
        self.assertTrue(headers["Content-Security-Policy"].endswith("; img-src 'self'"))   # for the board's own icons only
        for page in (self.base, self.base + "p/p"):
            self.assertNotIn(b"<img", self.get(page)[2])

    def test_static_render_has_no_images(self):
        from caimander.collect import collect
        data = collect(config.Config("laptop", (self.dir,), {}, False, images=True))
        self.assertNotIn("<img", board.render_board(data, {}))
