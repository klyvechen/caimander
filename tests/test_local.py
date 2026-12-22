"""local_no_token: this machine only, by source address and an exact Host header."""
import http.client
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone

from caimander import config, i18n, server

TOKEN = "t" * 43


class LocalNoTokenTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(i18n.set_lang, "en")
        with open(os.path.join(self.dir.name, "a.json"), "w") as f:
            json.dump({"csf": 0, "agent": "a", "project": "demo", "tasks": [],
                       "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, f)

    def start(self, on):
        settings = config.Config("local", (self.dir.name,), {}, herdr=False, local_no_token=on)
        self.server = server.make_server(settings, TOKEN, 0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.port = self.server.server_port

    def get(self, path, *hosts, extra=()):
        """hosts: the Host headers to send; none given means the normal one."""
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.putrequest("GET", path, skip_host=True)
        for name, value in [("Host", h) for h in hosts or ["127.0.0.1:%d" % self.port]] + list(extra):
            c.putheader(name, value)
        c.endheaders()
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_this_machine_needs_no_token(self):
        self.start(True)
        for host in ("127.0.0.1", "localhost", "[::1]"):
            status, page = self.get("/", "%s:%d" % (host, self.port))
            self.assertEqual(200, status, host)
            self.assertIn('href="/p/demo"', page)
            self.assertNotIn(TOKEN, page)
        status, page = self.get("/p/demo")
        self.assertEqual(200, status)
        self.assertIn('href="/"', page)
        status, page = self.get("/b/%s/" % TOKEN, "tunnel.example.com")  # the token link works as before
        self.assertEqual(200, status)
        self.assertIn('href="/b/%s/p/demo"' % TOKEN, page)

    def test_other_hosts_get_nothing(self):
        self.start(True)
        p = self.port
        for hosts in (["evil.example.com:%d" % p], ["evil.example.com"], ["127.0.0.1"], ["localhost"],
                      ["127.0.0.1:%d" % (p + 1)], ["LOCALHOST:%d" % p], ["localhost.:%d" % p], [""],
                      ["127.0.0.1:%d.evil.example.com" % p], ["127.0.0.1:%d" % p, "evil.example.com"]):
            for path in ("/", "/p/demo"):
                self.assertEqual(404, self.get(path, *hosts)[0], hosts)
        forwarded = [("X-Forwarded-Host", "127.0.0.1:%d" % p), ("Forwarded", "host=127.0.0.1:%d" % p)]
        self.assertEqual(404, self.get("/", "evil.example.com", extra=forwarded)[0])
        # a reverse proxy on this machine (Tailscale Serve) passes any Host its reader writes: none of its requests is "local"
        for header in (("X-Forwarded-Host", "evil.example.com"), ("X-Forwarded-For", "100.64.0.9"), ("Forwarded", "for=100.64.0.9"),
                       ("X-Forwarded-Proto", "https"), ("X-Real-IP", "100.64.0.9"), ("Via", "1.1 proxy"), ("CF-Connecting-IP", "198.51.100.7"),
                       ("Tailscale-User-Login", "demo-user@example.org"), ("Tailscale-Funnel-Request", "?1"), ("tailscale-app-capabilities", "{}")):
            self.assertEqual(404, self.get("/", extra=[header])[0], header)
            self.assertEqual(404, self.get("/p/demo", extra=[header])[0], header)
        for path in ("/b/wrong/", "/b/", "/b", "/x"):  # wrong token links are still counted
            self.assertIn(self.get(path)[0], (404, 429), path)

    def test_source_address(self):
        board = server.Board(config.Config("local", (), {}, local_no_token=True), TOKEN)
        hosts = ["127.0.0.1:80"]
        self.assertTrue(board.addressed_here("127.0.0.1", hosts, 80))
        self.assertTrue(board.addressed_here("::1", hosts, 80))
        for source in ("192.0.2.1", "::ffff:192.0.2.1", ""):
            self.assertFalse(board.addressed_here(source, hosts, 80), source)

    def test_off_by_default(self):
        self.start(False)
        for path in ("/", "/p/demo"):
            self.assertEqual(404, self.get(path)[0])
        self.assertEqual(200, self.get("/b/%s/" % TOKEN)[0])
        self.assertFalse(config.load(os.path.join(self.dir.name, "none.json")).local_no_token)


if __name__ == "__main__":
    unittest.main()
