"""tailnet_logins: Tailscale Serve (source 127.0.0.1, a *.ts.net Host, one matching login) needs no token."""
import http.client
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone

from caimander import config, server

TOKEN = "t" * 43
LOGIN = "demo@example.com"
HOST = "box.tail1234.ts.net:9791"


class TailnetTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        with open(os.path.join(self.dir.name, "a.json"), "w") as f:
            json.dump({"csf": 0, "agent": "a", "project": "demo", "tasks": [],
                       "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, f)

    def start(self, logins=(LOGIN,)):
        settings = config.Config(machine="local", status_dirs=(self.dir.name,), budgets={}, herdr=False,
                                 tailnet_logins=tuple(logins))
        self.server = server.make_server(settings, TOKEN, 0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.port = self.server.server_port

    def get(self, path="/", headers=None):
        """headers: (name, value) pairs; the default is what Serve sends."""
        if headers is None:
            headers = [("Host", HOST), ("Tailscale-User-Login", LOGIN)]
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.putrequest("GET", path, skip_host=True)
        for name, value in headers:
            c.putheader(name, value)
        c.endheaders()
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_the_login_gets_the_board_without_token_links(self):
        self.start()
        status, page = self.get()
        self.assertEqual(200, status)
        self.assertIn('href="/p/demo"', page)
        self.assertNotIn(TOKEN, page)
        self.assertEqual(200, self.get("/p/demo")[0])
        self.assertEqual(404, self.get("/p/none")[0])

    def test_each_condition_alone_is_needed(self):
        self.start()
        host, login = ("Host", HOST), ("Tailscale-User-Login", LOGIN)
        cases = {
            "no login": [host],
            "other login": [host, ("Tailscale-User-Login", "other@example.com")],
            "case differs": [host, ("Tailscale-User-Login", LOGIN.upper())],
            "empty login": [host, ("Tailscale-User-Login", "")],
            "two logins": [host, login, login],
            "two logins, one wrong": [host, login, ("Tailscale-User-Login", "other@example.com")],
            "funnel": [host, login, ("Tailscale-Funnel-Request", "?1")],
            "empty funnel": [host, login, ("Tailscale-Funnel-Request", "")],
            "host 127.0.0.1": [("Host", "127.0.0.1:%d" % self.port), login],
            "evil host": [("Host", "box.ts.net.evil.com"), login],
            "evil host 2": [("Host", "evil.com:9791"), login],
            "upper host": [("Host", "BOX.ts.net"), login],
            "host without name": [("Host", ".ts.net"), login],
            "host port not a number": [("Host", "box.ts.net:x"), login],
            "two hosts": [host, host, login],
            "host with a path": [("Host", "box.ts.net/x"), login],
        }
        for name, headers in cases.items():
            self.assertEqual(404, self.get(headers=headers)[0], name)
        for name in ("box.ts.net", "a-b.c1.ts.net:443"):
            self.assertEqual(200, self.get(headers=[("Host", name), login])[0], name)

    def test_empty_list_lets_nobody_in(self):
        self.start(logins=())
        self.assertEqual(404, self.get()[0])

    def test_token_paths_are_unchanged(self):
        self.start()
        status, page = self.get("/b/%s/" % TOKEN, headers=[("Host", "127.0.0.1")])
        self.assertEqual(200, status)
        self.assertIn('href="/b/%s/p/demo"' % TOKEN, page)
        self.assertEqual(404, self.get("/b/wrong/")[0])

    def test_bad_settings(self):
        path = os.path.join(self.dir.name, "c.json")
        for bad in ("demo@example.com", [1], [""], ["a b"], ["a\tb"], ["é"], ["x" * 255], ["a"] * 9, {"a": 1}):
            with open(path, "w") as f:
                json.dump({"tailnet_logins": bad}, f)
            with self.assertRaises(ValueError, msg=repr(bad)) as ctx:
                config.load(path)
            for item in (bad if isinstance(bad, list) else [bad]):
                if isinstance(item, str) and len(item) > 3:
                    self.assertNotIn(item, str(ctx.exception))
        with open(path, "w") as f:
            json.dump({"tailnet_logins": [LOGIN, "x" * 254]}, f)
        self.assertEqual((LOGIN, "x" * 254), config.load(path).tailnet_logins)


if __name__ == "__main__":
    unittest.main()
