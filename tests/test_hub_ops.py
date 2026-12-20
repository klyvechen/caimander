"""Operations (SPEC 16.21): backup and restore, the checks of the deployed host, the static site without the app. Fake data only."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

from caimander import i18n
from caimander.hub import articles, site
from hub_service import app, appender, config, db, ops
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
        name = ops.backup(source, ops.DirTarget(vault), plain=True)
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
        name = ops.backup(source, ops.DirTarget(vault), plain=True)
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
        name = ops.backup(source, ops.DirTarget(vault), now=moment, plain=True)
        with open(os.path.join(vault, name), "rb") as f:
            first = f.read()
        with self.assertRaises(ops.OpsError) as raised:
            ops.backup(source, ops.DirTarget(vault), now=moment, plain=True)                            # the same name again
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
        name = ops.backup(source, ops.CommandTarget([script]), plain=True)
        self.assertIn(name, os.listdir(out))
        with self.assertRaises(ops.OpsError):
            ops.backup(source, ops.CommandTarget(["false"]), plain=True)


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
        self.assertEqual((False, [up]), ops.unreachable([up], timeout=0.5))              # a refusal is a machine that answered: it is not cut off

    def test_only_a_dropped_packet_counts_as_cut_off(self):
        real = socket.create_connection

        def failing(error):
            def connect(address, timeout=None):
                raise error
            return connect
        try:
            for error, cut in ((socket.timeout(), True), (PermissionError(1, "Operation not permitted"), True),
                               (ConnectionRefusedError(), False), (OSError(101, "Network is unreachable"), False)):
                socket.create_connection = failing(error)
                self.assertEqual((cut, [] if cut else [("192.0.2.1", 22)]), ops.unreachable([("192.0.2.1", 22)]), repr(error))
        finally:
            socket.create_connection = real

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

class MisjudgementTest(Base):
    """The four ways a check used to say PASS when it should not (fable's review of S14, I4), and the plain copy that could leave (I5)."""

    def test_a_forged_header_check_needs_the_name_the_service_believes_and_a_fresh_allowance(self):
        believing = lambda url, headers=None: (302, {}, b"")
        limited_from_the_start = lambda url, headers=None: (429, {}, b"")
        trips_later = lambda seen=[]: (lambda url, headers=None: (seen.append(1) or ((429 if len(seen) > 20 else 302), {}, b"")))
        self.assertFalse(ops.check_forged_proxy_header("https://hub.example.org", "", trips_later())[0])               # no name: proves nothing
        self.assertFalse(ops.check_forged_proxy_header("https://hub.example.org", "X-Hub-Client-Address", believing)[0])
        self.assertFalse(ops.check_forged_proxy_header("https://hub.example.org", "X-Hub-Client-Address", limited_from_the_start)[0])
        self.assertTrue(ops.check_forged_proxy_header("https://hub.example.org", "X-Hub-Client-Address", trips_later())[0])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), unittest.mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HUB_PROXY_HEADER", None)
            self.assertEqual(2, ops.main(["check", "https://hub.example.org"]))              # the command line has no default name either
        self.assertIn("proxy_header_required", err.getvalue())

    def test_the_admin_check_passes_only_the_web_processs_not_found_for_both_requests(self):
        def answering(*statuses):
            queue = list(statuses)
            return lambda url, headers=None: (queue.pop(0), {}, b'{"ok":false,"error":{"code":"not_found"}}')
        reached = lambda status: (lambda url, headers=None: (status, {}, b'{"ok":false,"error":{"code":"forbidden"}}'))
        ok, seen = ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "X-Hub-Identity", answering(404, 404))
        self.assertEqual((True, [404, 404]), (ok, seen))
        for status in (401, 403, 200, 400):                                                  # the admin program's own refusal is still a reachable program
            self.assertFalse(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "X-Hub-Identity", reached(status))[0], status)
        self.assertFalse(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "X-Hub-Identity", answering(404, 403))[0])
        self.assertFalse(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "X-Hub-Identity",
                                                     lambda url, headers=None: (404, {}, b"<html>blocked at the edge</html>"))[0])   # not our 404

    def test_the_admin_check_sends_the_other_host_only_to_the_proxy_on_the_vm_and_fails_when_that_does_not_answer(self):
        calls = []

        def get(url, headers=None):
            calls.append((url, dict(headers or {})))
            return 404, {}, b'{"ok":false,"error":{"code":"not_found"}}'
        self.assertTrue(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "Tailscale-User-Login", get)[0])
        public, local = calls
        self.assertEqual(("https://hub.example.org/admin/state", {"Tailscale-User-Login": "demo-op"}), public)      # no Host at the public address
        self.assertEqual("http://127.0.0.1:8080/admin/state", local[0])
        self.assertEqual("admin.example.org", local[1]["Host"])

        def down(url, headers=None):
            if "127.0.0.1" in url:
                raise ConnectionRefusedError()
            return 404, {}, b"not_found"
        self.assertFalse(ops.check_admin_unreachable("https://hub.example.org", "admin.example.org", "Tailscale-User-Login", down)[0])

    def test_the_port_scan_can_read_an_ipv6_address(self):
        if not socket.has_ipv6:
            self.skipTest("no IPv6 here")
        try:
            listener = socket.socket(socket.AF_INET6)
            listener.bind(("::1", 0))
        except OSError:
            self.skipTest("no IPv6 loopback here")
        with listener:
            listener.listen(1)
            port = listener.getsockname()[1]
            self.assertEqual([port], ops.open_ports("::1", [port]))

    def test_without_an_encryption_command_nothing_is_delivered_unless_it_was_asked_for_in_plain(self):
        source = self.make_db()
        vault = self.path("vault")
        os.makedirs(vault)
        with self.assertRaises(ops.OpsError) as raised:
            ops.backup(source, ops.DirTarget(vault))
        self.assertEqual("not_encrypted", raised.exception.code)
        self.assertEqual([], os.listdir(vault))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(2, ops.main(["backup", source, "--dir", vault]))                   # the command line refuses the same way
        self.assertEqual([], os.listdir(vault))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, ops.main(["backup", source, "--dir", vault, "--no-encrypt"]))   # a plain copy must be asked for by name
        self.assertTrue(any(open(os.path.join(vault, n), "rb").read().startswith(b"SQLite format 3") for n in os.listdir(vault) if n.endswith(".db")))

    def test_a_command_with_dashes_and_spaces_is_one_setting_and_the_heartbeat_waits_for_the_delivery(self):
        source = self.make_db()
        vault, beat = self.path("vault"), self.path("beat")
        os.makedirs(vault)
        with contextlib.redirect_stdout(io.StringIO()):
            code = ops.main(["backup", source, "--dir", vault, "--encrypt-cmd", "env -u NOTHING LC_ALL=C tr a-z n-za-m",
                             "--heartbeat-cmd", "sh -c 'echo ping >> \"$0\"' %s" % beat])
        self.assertEqual(0, code)
        self.assertEqual("ping\n", open(beat).read())
        self.assertTrue(any(n.endswith(".db.enc") for n in os.listdir(vault)))
        other = self.path("vault2")
        os.makedirs(other)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, ops.main(["backup", source, "--dir", other, "--encrypt-cmd", "false", "--heartbeat-cmd", "sh -c 'echo ping >> \"$0\"' %s" % beat]))
        self.assertEqual("ping\n", open(beat).read())                                       # a failed backup sends no ping

    def test_a_notify_command_that_cannot_send_is_an_error_not_a_quiet_night(self):
        with self.assertRaises(ops.OpsError) as raised:
            ops.disk_alert(self.tmp, 10 ** 12, ["false"])
        self.assertEqual("notify_failed", raised.exception.code)


class RestoreEdgeTest(Base):
    def test_a_restore_into_a_folder_that_holds_a_database_or_its_log_is_refused_and_leaves_it_alone(self):
        source = self.make_db()
        vault = self.path("vault")
        os.makedirs(vault)
        name = ops.backup(source, ops.DirTarget(vault), plain=True)
        for leftover in ("hub.db", "hub.db-wal", "hub.db-shm"):
            scratch = self.path("scratch-" + leftover)
            os.makedirs(scratch)
            with open(os.path.join(scratch, leftover), "wb") as f:
                f.write(b"older")
            with self.assertRaises(ops.OpsError) as raised:
                ops.restore(os.path.join(vault, name), scratch)
            self.assertEqual("scratch_in_use", raised.exception.code)
            self.assertEqual([leftover], os.listdir(scratch))
            self.assertEqual(b"older", open(os.path.join(scratch, leftover), "rb").read())

    def test_a_file_that_is_not_a_database_is_an_error_with_a_code_and_no_copy_stays(self):
        junk = self.path("junk")
        with open(junk, "wb") as f:
            f.write(b"this is not a database" * 100)
        scratch = self.path("scratch")
        with self.assertRaises(ops.OpsError) as raised:
            ops.restore(junk, scratch)
        self.assertEqual("not_a_database", raised.exception.code)
        self.assertEqual([], os.listdir(scratch))
        self.assertEqual(0o700, stat.S_IMODE(os.stat(scratch).st_mode))
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(2, ops.main(["restore", junk, self.path("scratch2")]))             # the command line prints the code, no traceback


class ApprovalsAfterRestoreTest(Base):
    """A backup that someone else made (the public half of the key and an add-only credential are enough to put one in) shows here, which the
    row counts cannot: every approved or open submission needs an approval of its own hash in the off-machine record."""

    def record(self, *lines):
        path = self.path("record.log")
        app_ = appender.Appender(path, lambda: 1800000000)
        for line in lines:
            self.assertTrue(app_.add(json.dumps(line).encode()))
        os.close(app_.fd)
        return path

    def approval(self, n, h):
        return {"kind": "approval", "submission": n, "workflow": "demo-flow", "content_hash": h, "maintainer": 7}

    def database(self, rows):
        path = self.make_db()
        conn = sqlite3.connect(path)
        for n, state, h in rows:
            conn.execute("INSERT INTO submissions (id, user_id, state, workflow, content_hash, created, updated) VALUES (?, 1, ?, ?, ?, 't', 't')",
                         (n, state, getattr(self, "texts", {}).get(h, b"{}"), h))
        conn.commit()
        conn.close()
        return path

    def test_every_approved_or_open_submission_needs_a_standing_approval_in_the_record(self):
        import hashlib
        t1, t2, t3 = b"one", b"two", b"three"
        h1, h2, h3 = (hashlib.sha256(t).hexdigest() for t in (t1, t2, t3))
        path = self.record(self.approval(1, h1), self.approval(2, h2),
                           {"kind": "revoke", "submission": 2, "workflow": "demo-flow", "content_hash": h2, "reason": "edited"})
        self.texts = {h1: t1, h2: t2, h3: t3}
        database = self.database([(1, "approved", h1), (2, "pr_open", h2), (3, "approved", h3), (4, "pending", h3), (5, "published", h3)])
        self.assertEqual([2, 3], ops.check_approvals(database, path))                      # revoked, and never approved; pending and published are not asked
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(1, ops.main(["approvals", database, path]))
        os.remove(self.path("hub.db"))
        self.assertEqual([], ops.check_approvals(self.database([(1, "approved", h1)]), path))

    def test_a_row_whose_text_does_not_hash_to_its_approved_hash_fails_even_with_a_copied_hash_column(self):
        import hashlib
        text = b'{"id":"demo-flow"}'
        real = hashlib.sha256(text).hexdigest()
        path = self.record(self.approval(1, real), self.approval(2, real))
        database = self.make_db()
        conn = sqlite3.connect(database)
        for n, body in ((1, text), (2, b'{"id":"other"}')):                              # row 2 has other text under the hash of a real approval
            conn.execute("INSERT INTO submissions (id, user_id, state, workflow, content_hash, created, updated) VALUES (?, 1, 'approved', ?, ?, 't', 't')", (n, body, real))
        conn.commit()
        conn.close()
        self.assertEqual([2], ops.check_approvals(database, path))

    def test_a_record_whose_chain_is_broken_is_not_used(self):
        path = self.record(self.approval(1, "a" * 64), self.approval(2, "b" * 64))
        with open(path, "rb") as f:
            lines = f.read().split(b"\n")
        with open(path, "wb") as f:
            f.write(lines[1] + b"\n" + lines[0] + b"\n")                                    # two lines swapped
        with self.assertRaises(ops.OpsError) as raised:
            ops.check_approvals(self.database([(1, "approved", "a" * 64)]), path)
        self.assertEqual("chain_broken", raised.exception.code)


class WsgiStartTest(unittest.TestCase):
    def run_import(self, environ):
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": ROOT}
        env.update(environ)
        return subprocess.run([sys.executable, "-c", "import hub_service.wsgi"], env=env, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_a_wrong_setting_stops_the_start_and_a_right_one_starts(self):
        self.assertNotEqual(0, self.run_import({}).returncode)                            # the unit would show as failed at once, not answer 500 to everyone
        with tempfile.TemporaryDirectory() as tmp:
            done = self.run_import({"HUB_DB_PATH": os.path.join(tmp, "hub.db"), "HUB_ADDRESS_KEY": "k" * 32})
            self.assertEqual(0, done.returncode, done.stderr)




DEPLOY = os.path.join(ROOT, "deploy")
HUB = os.path.join(DEPLOY, "hub")
RESTORE = os.path.join(DEPLOY, "restore")


def read(*parts):
    with open(os.path.join(DEPLOY, *parts), encoding="utf-8") as f:
        return f.read()


def units():
    return {n: read("hub", n) for n in sorted(os.listdir(HUB)) if n.endswith((".service", ".socket", ".timer"))}


def rule_lines(text):
    """The lines of an nftables file that are rules: not comments, not the structure around them."""
    out = []
    for line in text.splitlines():
        code = line.split("#")[0].strip()
        if code and not code.startswith(("define", "table", "delete", "chain", "type")) and code not in ("{", "}"):
            out.append(code)
    return out


class DeployFilesTest(unittest.TestCase):
    def test_every_program_a_unit_starts_exists(self):
        for folder in (HUB, RESTORE):
            for name in sorted(os.listdir(folder)):
                if name.endswith((".service", ".sh")):
                    for module in re.findall(r"-m (hub_service\.[a-z_]+)|(hub_service\.[a-z_]+):application", read(os.path.basename(folder), name)):
                        found = [m for m in module if m][0]
                        self.assertIsNotNone(importlib.util.find_spec(found), found)

    def test_the_settings_in_the_example_are_known_to_the_service_or_the_spec(self):
        spec = open(os.path.join(ROOT, "SPEC.md"), encoding="utf-8").read()
        text = spec + open(ops.__file__).read() + "".join(units().values()) + read("restore", "hub-restore-check.sh")
        for name in set(re.findall(r"HUB_[A-Z_]+", read("hub", "env.example") + read("restore", "restore.env.example"))):
            self.assertIn(name, text, name)

    def test_every_setting_a_unit_hands_to_a_program_is_in_the_env_example_of_its_own_machine(self):
        env = read("hub", "env.example")
        for name, text in units().items():
            for setting in re.findall(r"\$\{(HUB_[A-Z_]+)\}", text):
                self.assertIn(setting + "=", env, (name, setting))
        for setting in re.findall(r"\$(HUB_[A-Z_]+)", read("restore", "hub-restore-check.sh")):
            self.assertIn(setting + "=", read("restore", "restore.env.example"), setting)

    def test_the_units_pass_settings_as_one_argument_and_no_shell_hides_a_failure(self):
        for name, text in units().items():
            self.assertNotIn("/bin/sh -c", text.replace("ExecStartPre", ""), name)           # no unquoted expansion through a shell
            self.assertNotIn("; true", re.sub(r"(?m)^#.*", "", text), name)                                          # a broken alert must not end well
        for name in ("hub-backup.service", "hub-alerts.service"):
            self.assertRegex(units()[name], r"--(put|encrypt|heartbeat|notify)-cmd \$\{HUB_[A-Z_]+\}")
        self.assertIn("--encrypt-cmd", units()["hub-backup.service"])                       # the hub's backup is never sent without it
        self.assertNotIn("--no-encrypt", "".join(units().values()))

    def test_the_services_are_sandboxed_the_way_the_review_asked(self):
        common = ("ProtectSystem=strict", "PrivateTmp=true", "NoNewPrivileges=true", "ProtectHome=true", "PrivateDevices=true", "ProtectKernelTunables=true",
                  "ProtectKernelModules=true", "CapabilityBoundingSet=", "MemoryMax=", "TasksMax=", "RestrictAddressFamilies=")
        for name, text in units().items():
            if name.endswith(".service") and name != "hub-host-guard.service":                # the host's one-shot loader needs the host's own rights
                for line in common:
                    self.assertIn(line + "" if line.endswith("=") else line, text, (name, line))
        for name in ("hub-appender.service", "hub-admin.service"):
            self.assertIn("RestrictAddressFamilies=AF_UNIX\n", units()[name], name)           # these two talk to nothing but local sockets
        for name in ("hub-appender.service", "hub-admin.service", "hub-web.service", "hub-worker.service", "hub-backup.service"):
            self.assertIn("IPAddressDeny=localhost", units()[name], name)                   # a local port is not a way in for a broken-into neighbour

    def test_the_web_socket_belongs_to_the_proxys_group_and_the_admin_one_to_its_own(self):
        socket_unit = units()["hub-web.socket"]
        self.assertIn("SocketGroup=hub-proxy", socket_unit)
        self.assertIn("SocketMode=0660", socket_unit)
        self.assertIn("fd://3", units()["hub-web.service"])
        self.assertIn("--umask 007", units()["hub-web.service"])
        env = read("hub", "env.example")
        self.assertIn("HUB_ADMIN_GROUP=hub-admin", env)
        self.assertNotIn("HUB_ADMIN_GROUP=hub-proxy", env)
        self.assertRegex(units()["hub-admin.service"], r"(?m)^Group=hub-admin$")

    def test_the_proxy_has_no_admin_side_no_second_port_and_the_header_the_service_believes(self):
        env, nginx = read("hub", "env.example"), read("hub", "nginx-hub.conf")
        header = re.search(r"HUB_PROXY_HEADER=(\S+)", env).group(1)
        self.assertIn("proxy_set_header %s " % header, nginx)
        self.assertEqual(["127.0.0.1:8080"], re.findall(r"listen (\S+);", nginx))           # no 8081, no other local port
        identity = re.search(r"HUB_ADMIN_HEADER=(\S+)", env).group(1)
        self.assertEqual("Tailscale-User-Login", identity)
        self.assertIn('proxy_set_header %s "";' % identity, nginx)                         # the public side removes any copy ...
        self.assertIn('proxy_set_header %s "";' % identity.replace("-", "_"), nginx)       # ... with either spelling
        self.assertNotIn("admin", re.sub(r"#.*", "", nginx))
        self.assertIn("proxy_request_buffering on", nginx)
        self.assertIn("access_log off", nginx)
        self.assertIn("Strict-Transport-Security", nginx)
        self.assertRegex(nginx, r"(?m)^error_log \S+ crit;")                              # an upstream error line holds the sign-in's code and state
        self.assertIn("/run/hub-web.sock", nginx)
        self.assertIn("/run/hub-web.sock", units()["hub-web.socket"])
        self.assertNotIn("8081", read("hub", "cloudflared.yml") + nginx)
        self.assertIn("Manage this Tunnel from THIS FILE only", read("hub", "cloudflared.yml"))

    def test_the_vm_firewall_is_only_for_the_vm_replaces_only_its_own_table_and_has_no_way_into_the_tailnet(self):
        rules = read("hub", "nftables-vm.conf")
        self.assertRegex(rules.splitlines()[0], r"ONLY FOR THE VM\. NEVER LOAD THIS FILE ON THE HOST")
        self.assertNotRegex(rules, r"(?m)^\s*flush ")                                       # the old file flushed the host's containers away
        self.assertRegex(rules, r"table inet hub \{ \}\ndelete table inet hub\ntable inet hub \{")
        self.assertIn("policy drop", rules)
        self.assertNotRegex(rules, r"(?m)^[^#\n]*oifname \"tailscale0\"")                # the VM starts no connection to a tailnet node
        self.assertRegex(rules, r"ip daddr \$private drop")
        self.assertLess(rules.index("ip daddr $private drop"), rules.index("ip daddr $mirror"))   # private ranges first: no later accept can reach one
        self.assertIn("udp dport 53 ip daddr $resolver accept", rules)
        self.assertIn("tcp dport { 53, 853 } drop", rules)
        for need in ("$ntp", "$mirror", "$tailscale", "$record_store", "$services", "$cloudflare", "$github_raw", "udp sport 67 udp dport 68"):
            self.assertIn(need, rules, need)                                                # what the VM itself needs to stay alive and reachable
        self.assertIn("Residual risk", rules)

    def test_the_host_firewall_is_its_own_table_flushes_nothing_and_names_the_vm_in_every_rule(self):
        rules, script = read("hub", "nftables-host.nft"), read("hub", "host-guard.sh")
        self.assertRegex(rules.splitlines()[0], r"ONLY FOR THE HOST")
        self.assertNotRegex(rules, r"(?m)^\s*flush ")
        self.assertNotIn("policy drop", rules)                                             # default accept: what is not the VM's is not touched
        self.assertEqual(2, len(re.findall(r"policy accept", rules)))
        self.assertEqual(["inet hub_vm_guard"], sorted(set(re.findall(r"table (inet \S+)", re.sub(r"#.*", "", rules)))))
        for line in rule_lines(rules):
            self.assertTrue(line.startswith("iifname $vm_if "), line)                       # every rule names the VM's bridge in its first words
        self.assertRegex(rules, r"hook forward priority -\d+")                              # ahead of Docker's own chains, so a drop here is first
        self.assertIn("iifname $vm_if udp sport 68 udp dport 67 accept", rules)
        self.assertRegex(rules, r"(?m)^\s*iifname \$vm_if drop\s*(#.*)?$")                   # the host's own addresses and libvirt's resolver
        # the undo deletes our table; nothing in the script loads a saved whole-system file back
        self.assertIn("nft delete table inet hub_vm_guard", script)
        for word in ("iptables-restore", "nft flush", "nft -f /var", "restore"):
            self.assertNotIn(word, script.split("undo)")[1].split(";;")[0] + script.split("apply)")[1].split(";;")[0], word)
        self.assertIn("nft -c -f", script)                                                  # the file is checked before it is loaded
        self.assertEqual(0, subprocess.run(["sh", "-n", os.path.join(HUB, "host-guard.sh")]).returncode)

    def test_the_guard_comes_back_after_a_host_reboot_before_the_vm_and_not_through_the_hosts_own_nftables_service(self):
        unit = read("hub", "hub-host-guard.service")
        self.assertRegex(unit, r"(?m)^Before=.*libvirtd\.service")
        self.assertRegex(unit, r"(?m)^Before=.*libvirt-guests\.service")
        self.assertIn("ExecStart=/usr/sbin/nft -f /etc/hub-host/nftables-host.nft", unit)
        self.assertIn("RemainAfterExit=yes", unit)
        code = re.sub(r"(?m)^#.*", "", unit)
        self.assertNotIn("nftables.service", code)                                         # that one starts with `flush ruleset` on most systems
        self.assertNotIn("flush", code)
        self.assertNotIn("nftables.conf", code)

    def test_the_vm_names_its_resolver_itself_so_the_units_that_deny_local_addresses_can_look_names_up(self):
        resolv = read("hub", "resolv.conf.example")
        servers = re.findall(r"(?m)^nameserver (\S+)", resolv)
        self.assertEqual(1, len(servers))
        self.assertFalse(servers[0].startswith("127."))
        self.assertRegex(read("hub", "nftables-vm.conf"), r"define resolver\s*= " + re.escape(servers[0]))        # the same one the firewall lets through

    def test_tailscale_stun_is_limited_to_its_servers_and_the_resolver_has_tcp_too(self):
        rules = re.sub(r"(?m)#.*", "", read("hub", "nftables-vm.conf"))
        self.assertIn("ip daddr $tailscale udp dport 3478 accept", rules)
        self.assertNotIn("41641", rules)                                                   # no UDP to any address
        self.assertNotRegex(rules, r"(?m)^\s*udp dport \{")
        self.assertIn("tcp dport 53 ip daddr $resolver accept", rules)
        self.assertLess(rules.index("tcp dport 53 ip daddr $resolver accept"), rules.index("tcp dport { 53, 853 } drop"))

    def test_the_plan_says_root_in_the_vm_can_reach_any_public_address(self):
        for name in ("hub-vm-tunnel.md", "hub-vm-tunnel.zh-TW.md"):
            text = open(os.path.join(ROOT, "docs", "plans", name), encoding="utf-8").read()
            self.assertTrue("root" in text and ("any public address" in text or "任何公網位址" in text), name)

    def test_the_vm_network_gives_the_vm_no_resolver_of_the_hosts(self):
        import xml.dom.minidom
        net = xml.dom.minidom.parse(os.path.join(HUB, "libvirt-network.xml"))
        self.assertEqual("no", net.getElementsByTagName("dns")[0].getAttribute("enable"))
        self.assertEqual("virbr-hub", net.getElementsByTagName("bridge")[0].getAttribute("name"))
        self.assertIn('define vm_if    = "virbr-hub"', read("hub", "nftables-host.nft"))     # the same name in both

    def test_ssh_is_keys_only_on_one_address_without_forwarding_and_waits_for_the_tailnet(self):
        sshd = read("hub", "00-hub.conf")
        self.assertIn("PasswordAuthentication no", sshd)
        self.assertEqual(1, len(re.findall(r"(?m)^ListenAddress", sshd)))
        for setting in ("AllowAgentForwarding no", "AllowTcpForwarding no", "X11Forwarding no", "PermitRootLogin no"):
            self.assertIn(setting, sshd)
        self.assertFalse(os.path.exists(os.path.join(HUB, "sshd-hub.conf")))                # the name sorted after other files: the first value wins
        drop_in = read("hub", "ssh-after-tailnet.conf")
        for need in ("After=tailscaled.service", "Restart=on-failure", "tailscale0"):
            self.assertIn(need, drop_in)
        if shutil.which("sshd"):                                                            # the real parser, where one is installed
            done = subprocess.run(["sshd", "-G", "-f", os.path.join(HUB, "00-hub.conf")], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            if done.returncode == 0:
                for line in ("passwordauthentication no", "allowagentforwarding no", "permitrootlogin no"):
                    self.assertIn(line, done.stdout)

    def test_the_restore_trial_is_not_on_the_hubs_vm_and_cleans_up_after_itself(self):
        self.assertEqual([], [n for n in os.listdir(HUB) if "restore" in n])
        everything = "".join(units().values()) + read("hub", "env.example")
        self.assertNotIn("DECRYPT", everything)                                             # the hub's VM never holds the private half or a read credential
        self.assertNotIn("RESTORE_FETCH", everything)
        unit, script = read("restore", "hub-restore-check.service"), read("restore", "hub-restore-check.sh")
        self.assertIn("RuntimeDirectoryPreserve=no", unit)
        self.assertIn("trap 'rm -rf", script)
        self.assertEqual(0, subprocess.run(["sh", "-n", os.path.join(RESTORE, "hub-restore-check.sh")]).returncode)
        # every command of the script that can fail ends in `fail` (the notify), the fetch included
        self.assertRegex(script, r'\$HUB_RESTORE_FETCH "\$work/in" \|\| fail')
        self.assertIn("ops restore", script)
        self.assertIn("ops approvals", script)
        self.assertNotIn("set -e", script)
        for name in os.listdir(DEPLOY + "/restore"):
            self.assertNotRegex(read("restore", name), r"BEGIN [A-Z ]*PRIVATE")

    def test_no_deploy_file_holds_a_home_path_or_a_real_key(self):
        for folder in (HUB, RESTORE):
            for name in os.listdir(folder):
                text = read(os.path.basename(folder), name)
                self.assertNotIn("/Users/", text, name)
                self.assertNotRegex(text, r"BEGIN [A-Z ]*PRIVATE", name)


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
