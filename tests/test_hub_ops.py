"""Operations (SPEC 16.21): backup and restore, the checks of the deployed host, the static site without the app. Fake data only."""
import contextlib
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import tempfile
import unittest

from caimander import i18n
from caimander.hub import articles, site
from hub_service import app, config, db, ops
from tests.test_hub_aiseo import BASE, REPO, ROOT, TEMPLATES, demo, faq


class Base(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("en")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def make_db(self):
        path = self.path("hub.db")
        conn = db.connect(path)
        db.migrate(conn)
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (1, 'demo-user', 't', 't')")
        conn.execute("INSERT INTO users (github_id, login, github_created, created) VALUES (2, 'demo-two', 't', 't')")
        conn.execute("INSERT INTO sessions (token_hash, user_id, created, expires) VALUES ('s1', 1, 't', 't')")
        conn.execute("INSERT INTO sessions (token_hash, user_id, created, expires) VALUES ('s2', 2, 't', 't')")
        conn.execute("INSERT INTO oauth_attempts (state_hash, verifier, expires, used, handle_hash) VALUES ('a', 'v', 't', 0, 'h')")
        conn.execute("INSERT INTO consents (user_id, notice_version, at) VALUES (1, '1', 't')")
        conn.commit()
        conn.close()
        return path


class BackupRestoreTest(Base):
    def test_a_backup_restores_into_a_scratch_directory_with_the_same_rows_no_session_and_a_working_app(self):
        source = self.make_db()
        vault = self.path("vault")
        os.makedirs(vault)
        name = ops.backup(source, ops.DirTarget(vault))
        self.assertEqual(["%s" % name, name.replace(".db", ".counts.json")], sorted(os.listdir(vault), key=lambda n: n.endswith(".json")))
        path, counts, differences = ops.restore(os.path.join(vault, name), self.path("scratch"), counts=os.path.join(vault, name.replace(".db", ".counts.json")))
        self.assertEqual([], differences)
        self.assertEqual((2, 1), (counts["users"], counts["consents"]))
        self.assertEqual((0, 0), (counts["sessions"], counts["oauth_attempts"]))             # nobody stays signed in after a loss
        self.assertEqual(0o600, stat.S_IMODE(os.stat(path).st_mode))
        cfg = config.load({"HUB_DB_PATH": path, "HUB_ADDRESS_KEY": "k" * 32})
        seen = {}
        body = b"".join(app.make_app(cfg)({"REQUEST_METHOD": "GET", "PATH_INFO": "/api/health", "QUERY_STRING": "", "wsgi.input": io.BytesIO(b""),
                                          "CONTENT_LENGTH": "0", "REMOTE_ADDR": "127.0.0.1", "HTTP_HOST": "127.0.0.1"},
                                         lambda status, headers: seen.update(status=status)))
        self.assertTrue(seen["status"].startswith("200"), body)
        conn = sqlite3.connect(path)
        self.assertEqual(2, conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
        conn.close()

    def test_a_changed_count_is_reported(self):
        source = self.make_db()
        vault = self.path("vault")
        os.makedirs(vault)
        name = ops.backup(source, ops.DirTarget(vault))
        counts = os.path.join(vault, name.replace(".db", ".counts.json"))
        with open(counts) as f:
            wanted = json.load(f)
        wanted["users"] = 99
        counts = self.path("wrong.counts.json")                                     # the backup's own file is read-only: a changed copy beside it
        with open(counts, "w") as f:
            json.dump(wanted, f)
        self.assertEqual([("users", 99, 2)], ops.restore(os.path.join(vault, name), self.path("scratch"), counts=counts)[2])

    def test_the_copy_can_be_encrypted_by_a_command_and_a_failing_command_delivers_nothing(self):
        source = self.make_db()
        vault = self.path("vault")
        os.makedirs(vault)
        name = ops.backup(source, ops.DirTarget(vault), encrypt=["env", "LC_ALL=C", "tr", "a-z", "n-za-m"])      # a stand-in cipher: the host holds only the command
        self.assertTrue(name.endswith(".db.enc"))
        with open(os.path.join(vault, name), "rb") as f:
            self.assertNotIn(b"SQLite format", f.read())
        path, counts, differences = ops.restore(os.path.join(vault, name), self.path("scratch"), decrypt=["env", "LC_ALL=C", "tr", "n-za-m", "a-z"])
        self.assertEqual(2, counts["users"])
        other = self.path("vault2")
        os.makedirs(other)
        with self.assertRaises(ops.OpsError):
            ops.backup(source, ops.DirTarget(other), encrypt=["false"])
        self.assertEqual([], os.listdir(other))

    def test_the_backup_tool_cannot_overwrite_or_remove_what_it_wrote(self):
        source = self.make_db()
        vault = self.path("vault")
        os.makedirs(vault)
        from datetime import datetime
        moment = datetime(2027, 1, 1, 3, 0, 0)
        name = ops.backup(source, ops.DirTarget(vault), now=moment)
        with open(os.path.join(vault, name), "rb") as f:
            first = f.read()
        with self.assertRaises(ops.OpsError) as raised:
            ops.backup(source, ops.DirTarget(vault), now=moment)                            # the same name again
        self.assertEqual("backup_exists", raised.exception.code)
        with open(os.path.join(vault, name), "rb") as f:
            self.assertEqual(first, f.read())
        with self.assertRaises(PermissionError):                                           # and the file itself is read-only
            open(os.path.join(vault, name), "r+b")
        text = open(ops.__file__, encoding="utf-8").read()
        backup_part = text[text.index("# ---- backup"):text.index("# ---- restore")]
        for word in ("os.remove", "os.unlink", "rmtree", "os.rename", "os.replace", "O_TRUNC", "DELETE FROM"):
            self.assertNotIn(word, backup_part)
        self.assertFalse(any(name in dir(ops) for name in ("delete", "remove", "prune", "overwrite")))

    def test_a_put_command_gets_the_file_on_standard_input_and_the_name_last_and_a_failing_one_is_an_error(self):
        source = self.make_db()
        out = self.path("got")
        os.makedirs(out)
        script = self.path("put.sh")
        with open(script, "w") as f:
            f.write('#!/bin/sh\ncat > "%s/$1"\n' % out)
        os.chmod(script, 0o700)
        name = ops.backup(source, ops.CommandTarget([script]))
        self.assertIn(name, os.listdir(out))
        with self.assertRaises(ops.OpsError):
            ops.backup(source, ops.CommandTarget(["false"]))


class CheckTest(Base):
    def test_the_port_check_finds_an_open_port_that_is_not_allowed_and_passes_one_that_is(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            ok, extra = ops.check_ports("127.0.0.1", [port, port + 1] if port < 65535 else [port], allowed=(443,))
            self.assertEqual((False, [port]), (ok, extra))
            self.assertEqual((True, []), ops.check_ports("127.0.0.1", [port], allowed=(port,)))
        self.assertEqual([], ops.open_ports("127.0.0.1", [port]))

    def test_the_hsts_check_wants_the_header_with_a_long_age(self):
        def serving(value):
            return lambda url, headers=None: (200, {"strict-transport-security": value} if value else {}, b"")
        self.assertTrue(ops.check_hsts("https://hub.example.org", serving("max-age=31536000; includeSubDomains"))[0])
        self.assertFalse(ops.check_hsts("https://hub.example.org", serving("max-age=60"))[0])
        self.assertFalse(ops.check_hsts("https://hub.example.org", serving(""))[0])

    def test_a_forged_proxy_header_is_ignored_only_when_the_limit_still_trips(self):
        seen = []

        def limited(url, headers=None):                         # a service that counts one visitor whatever the header says
            seen.append(headers)
            return (429 if len(seen) > 20 else 302), {}, b""

        def believing(url, headers=None):                       # a service that believes the header: every try is a new visitor
            return 302, {}, b""
        self.assertTrue(ops.check_forged_proxy_header("https://hub.example.org", "X-Forwarded-For", limited)[0])
        self.assertFalse(ops.check_forged_proxy_header("https://hub.example.org", "X-Forwarded-For", believing)[0])
        self.assertEqual(len(set(h["X-Forwarded-For"] for h in seen)), len(seen))      # each try really carried another forged value

    def test_the_admin_check_fails_when_anything_of_the_admin_program_answers(self):
        none = lambda url, headers=None: (404, {}, b'{"ok":false,"error":{"code":"not_found"}}')
        some = lambda url, headers=None: (200, {}, b'{"ok":true,"data":{"paused":false}}')
        self.assertTrue(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "X-Hub-Identity", none)[0])
        self.assertFalse(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "X-Hub-Identity", some)[0])

    def test_sqlite_is_recent_enough_with_fts5(self):
        self.assertTrue(ops.check_sqlite()[0])

    def test_file_modes_and_the_append_only_flag(self):
        path = self.path("record")
        open(path, "w").close()
        os.chmod(path, 0o660)
        self.assertTrue(ops.mode_is(path, 0o660))
        self.assertFalse(ops.mode_is(path, 0o600))
        self.assertFalse(ops.append_only(path))                 # an ordinary file has no append-only flag

    def test_an_address_that_can_be_reached_is_listed_and_one_that_cannot_is_not(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            up = ("127.0.0.1", listener.getsockname()[1])
            self.assertEqual((False, [up]), ops.unreachable([up]))
        self.assertEqual((True, []), ops.unreachable([up], timeout=0.5))

    def test_the_disk_alert_fires_below_the_threshold_and_the_uptime_alert_when_the_app_is_off(self):
        marker = self.path("alerted")
        notify = ["sh", "-c", 'echo "$1" >> "%s"' % marker, "sh"]
        self.assertFalse(ops.disk_alert(self.tmp, 1, notify))
        self.assertFalse(os.path.exists(marker))
        self.assertTrue(ops.disk_alert(self.tmp, 10 ** 12, notify))                  # a threshold no volume reaches stands for a volume filled past it
        self.assertIn("disk low", open(marker).read())
        self.assertFalse(ops.uptime_alert("http://x", notify, lambda url: (200, {}, b"")))
        self.assertTrue(ops.uptime_alert("http://x", notify, lambda url: (503, {}, b"")))
        self.assertTrue(ops.uptime_alert("http://x", notify, lambda url: (_ for _ in ()).throw(ConnectionRefusedError())))
        self.assertEqual(3, len(open(marker).read().strip().splitlines()))


class StaticSiteTest(Base):
    def test_the_site_builds_without_the_app_and_without_a_network_and_no_page_links_into_the_app(self):
        """That every internal link has its file is checked by tests/test_site_links.py; this one is about the app being off and the network refused."""
        out = self.path("site")
        shutil.copytree(os.path.join(ROOT, "site"), out)                              # the site folder as it is deployed: its own files, then the built pages

        def no_network(*a, **k):
            raise AssertionError("the build touched the network")
        real = (socket.socket.connect, socket.create_connection)
        socket.socket.connect, socket.create_connection = no_network, no_network
        try:
            n = site.build([demo()], out, TEMPLATES, REPO, BASE, articles.load(os.path.join(ROOT, "articles")), faq())
        finally:
            socket.socket.connect, socket.create_connection = real
        self.assertGreater(n, 4)
        for folder, _, files in os.walk(out):
            if os.path.relpath(folder, out).split(os.sep)[0] == "templates":          # the build's own source, not a served page
                continue
            for name in files:
                if name.endswith(".html"):
                    text = open(os.path.join(folder, name), encoding="utf-8").read()
                    self.assertNotRegex(" ".join(re.findall(r'(?:href|src|action)="([^"]*)"', text)), r"/api/|/auth/|hub_service", name)      # no link to the app


class DeployFilesTest(unittest.TestCase):
    """The example files agree with each other and with the program (they are the template of a real host, so a typo here is a typo there)."""
    DIR = os.path.join(ROOT, "deploy", "hub")

    def read(self, name):
        with open(os.path.join(self.DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_every_program_a_unit_starts_exists(self):
        import importlib
        for name in sorted(os.listdir(self.DIR)):
            if name.endswith(".service"):
                for module in re.findall(r"-m (hub_service\.[a-z_.]+)|(hub_service\.[a-z_]+):application", self.read(name)):
                    importlib.import_module([m for m in module if m][0].split(":")[0])

    def test_the_proxy_and_the_settings_name_the_same_header_and_the_same_admin_host(self):
        env, nginx = self.read("env.example"), self.read("nginx-hub.conf")
        header = re.search(r"HUB_PROXY_HEADER=(\S+)", env).group(1)
        self.assertIn("proxy_set_header %s " % header, nginx)
        admin_host = re.search(r"HUB_ADMIN_HOST=(\S+)", env).group(1)
        self.assertIn("proxy_set_header Host %s;" % admin_host, nginx)
        identity = re.search(r"HUB_ADMIN_HEADER=(\S+)", env).group(1)
        self.assertIn("proxy_set_header %s $http_tailscale_user_login;" % identity, nginx)
        self.assertIn('proxy_set_header %s "";' % identity, nginx)                       # the public side removes any copy ...
        self.assertIn('proxy_set_header %s "";' % identity.replace("-", "_"), nginx)     # ... with either spelling
        self.assertIn("proxy_request_buffering on", nginx)
        self.assertIn("access_log off", nginx)
        self.assertIn("Strict-Transport-Security", nginx)

    def test_the_settings_in_the_example_are_known_to_the_service_or_the_spec(self):
        spec = open(os.path.join(ROOT, "SPEC.md"), encoding="utf-8").read()
        for name in set(re.findall(r"HUB_[A-Z_]+", self.read("env.example"))):
            units = "".join(self.read(n) for n in os.listdir(self.DIR) if n.endswith((".service", ".timer")))
            self.assertIn(name, spec + open(ops.__file__).read() + units, name)       # the owner's own wiring (backup, notify) is used by a unit

    def test_the_firewall_has_no_way_into_the_tailnet_or_the_home_network_and_one_resolver(self):
        rules = self.read("nftables-vm.conf")
        self.assertIn("policy drop", rules)
        self.assertNotRegex(rules, r'oifname "tailscale0" accept')                      # the VM starts no connection to a tailnet node
        self.assertIn("ip daddr $private drop", rules)
        self.assertIn("{ 53, 853 } ip daddr != ", rules)
        self.assertNotRegex(rules, r"dport (22|443|80) accept\n.*# inbound public")

    def test_ssh_is_keys_only_on_one_address_and_no_file_holds_a_home_path_or_a_real_key(self):
        sshd = self.read("sshd-hub.conf")
        self.assertIn("PasswordAuthentication no", sshd)
        self.assertEqual(1, sshd.count("ListenAddress"))
        for name in os.listdir(self.DIR):
            self.assertNotIn("/Users/", self.read(name), name)
            self.assertNotRegex(self.read(name), r"BEGIN [A-Z ]*PRIVATE KEY", name)


class RotationTest(unittest.TestCase):
    def test_the_keyed_hash_setting_is_not_in_the_rotation_list_and_the_runbook_says_why(self):
        self.assertNotIn("ID_HASH", repr(ops.ROTATION))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, ops.main(["rotation"]))
        self.assertNotIn("ID_HASH", out.getvalue())
        self.assertGreater(len(out.getvalue().splitlines()), 4)
        runbook = open(os.path.join(ROOT, "docs", "runbook", "hub-runbook.md"), encoding="utf-8").read()
        self.assertIn("`HUB_ID_HASH_KEY` is not rotated", runbook)

    def test_the_docs_hold_no_home_path(self):
        for name in os.listdir(os.path.join(ROOT, "docs", "runbook")):
            text = open(os.path.join(ROOT, "docs", "runbook", name), encoding="utf-8").read()
            self.assertNotIn("/Users/", text, name)


if __name__ == "__main__":
    unittest.main()
