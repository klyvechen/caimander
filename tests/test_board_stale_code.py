"""A board that runs for days must say so when the program's files changed after it started (it may show an old version's work)."""
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

from caimander import board, code_version, config, i18n, server

TOKEN = "t" * 43
BAND = "The program has been updated since this board started"
BAND_ZH = "程式已更新，請重新啟動看板"


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.join(tmp.name, "pkg")
        os.makedirs(os.path.join(self.root, "sub", "__pycache__"))
        self.write("a.py", "x = 1\n")
        self.write("sub/b.py", "y = 2\n")

    def write(self, name, text):
        with open(os.path.join(self.root, name), "w") as f:
            f.write(text)

    def test_the_same_files_give_the_same_value_and_a_change_in_any_py_file_a_new_one(self):
        first = code_version.fingerprint(self.root)
        self.assertEqual(first, code_version.fingerprint(self.root))
        os.utime(os.path.join(self.root, "a.py"), (1, 1))                 # a new time with the same bytes (a git checkout) is no change
        self.assertEqual(first, code_version.fingerprint(self.root))
        self.write("sub/b.py", "y = 3\n")
        changed = code_version.fingerprint(self.root)
        self.assertNotEqual(first, changed)
        self.write("c.py", "")                                            # a new file
        self.assertNotEqual(changed, code_version.fingerprint(self.root))

    def test_a_removed_file_changes_it_and_other_files_do_not(self):
        first = code_version.fingerprint(self.root)
        self.write("notes.txt", "x")
        self.write("sub/__pycache__/b.cpython-39.py", "junk")            # the cache folder is not the program
        self.assertEqual(first, code_version.fingerprint(self.root))
        os.remove(os.path.join(self.root, "a.py"))
        self.assertNotEqual(first, code_version.fingerprint(self.root))

    def test_the_real_package_has_a_value(self):
        self.assertRegex(code_version.fingerprint(), r"^[0-9a-f]{64}$")


class BandTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n.set_lang, "en")
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        with open(os.path.join(self.dir.name, "a.json"), "w") as f:
            json.dump({"csf": 0, "agent": "a", "project": "demo", "tasks": [],
                       "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}, f)
        self.config = config.Config("laptop", (self.dir.name,), {}, herdr=False)

    def page(self, web, path=""):
        status, body = web.route("/b/%s/%s" % (TOKEN, path), "127.0.0.1")
        self.assertEqual(200, status)
        return body

    def test_the_band_appears_when_the_files_change_and_stays(self):
        web = server.Board(self.config, TOKEN)
        with mock.patch("caimander.server.code_version.fingerprint", return_value="new"), mock.patch("caimander.server.CODE_CHECK", 0):
            self.assertIn(BAND, self.page(web))
            self.assertIn(BAND, self.page(web, "p/demo"))                  # the project page too
        self.assertIn(BAND, self.page(web))                                # no more looking once it is true: it stays

    def test_no_band_while_nothing_changed_and_not_before_the_check_interval(self):
        web = server.Board(self.config, TOKEN)
        self.assertNotIn(BAND, self.page(web))
        with mock.patch("caimander.server.code_version.fingerprint", return_value="new"):   # changed, but looked at 10 s ago at most
            self.assertNotIn(BAND, self.page(web))

    def test_it_shows_in_chinese_and_the_static_page_has_none(self):
        web = server.Board(self.config._replace(lang="zh-Hant"), TOKEN)
        with mock.patch("caimander.server.code_version.fingerprint", return_value="new"), mock.patch("caimander.server.CODE_CHECK", 0):
            self.assertIn(BAND_ZH, self.page(web))
        data = server.collect(self.config)
        i18n.set_lang("zh-Hant")
        self.assertNotIn(BAND_ZH, board.render_board(data, {}, None))
        self.assertIn(BAND_ZH, board.render_board(data, {}, None, restart=True))

    def test_it_shows_even_when_the_usage_part_failed(self):
        web = server.Board(self.config, TOKEN)
        with mock.patch("caimander.server.usage.safe_update", return_value=None), \
                mock.patch("caimander.server.code_version.fingerprint", return_value="new"), mock.patch("caimander.server.CODE_CHECK", 0):
            self.assertIn(BAND, self.page(web))


if __name__ == "__main__":
    unittest.main()
