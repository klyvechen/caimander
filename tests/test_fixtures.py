"""Every file in tests/fixtures/bad/ against the expectation written in its README."""
import glob
import os
import re
import unittest
from datetime import datetime

from caimander import spec

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "bad")
NOW = datetime.fromisoformat("2026-12-11T22:40:00+08:00")  # fixed by the README
EXPECTED = {"接受": "ok", "格式錯誤": "bad", "版本不支援": "unsupported"}
# SPEC d199dde and the PM's M1.1 decisions came after these README rows.
OVERRIDES = {
    "title-bidi-override.json": "bad",
    "ok-title-key-zero-width.json": "bad",
    "time-overflow-min.json": "bad",
    "legacy-mixed-both.json": "ok",
}


def readme_rows():
    with open(os.path.join(FIXTURES, "README.md"), encoding="utf-8") as f:
        rows = re.findall(r"^\| `([^`]+\.json)` \| (接受|格式錯誤|版本不支援)", f.read(), re.M)
    return {name: EXPECTED[word] for name, word in rows}


class FixtureTest(unittest.TestCase):
    def test_every_fixture_is_listed(self):
        files = {os.path.basename(p) for p in glob.glob(os.path.join(FIXTURES, "*.json"))}
        self.assertEqual(files, set(readme_rows()))

    def test_results(self):
        for name, expected in readme_rows().items():
            with self.subTest(name):
                result = spec.load(os.path.join(FIXTURES, name), now=NOW)
                self.assertEqual(OVERRIDES.get(name, expected), result.status, result.error)
