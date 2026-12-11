import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app import load_cards, redact


class DashboardTests(unittest.TestCase):
    def test_redacts_labeled_and_recognizable_secrets(self):
        examples = [
            ("API key: short-value", "short-value"),
            ('token="two words"', "two words"),
            ("Authorization: " + "Bearer " + "abc123", "abc123"),
            ("Bearer " + "abc123", "abc123"),
            ("sk-" + "a" * 20, "a" * 20),
            ("ghp_" + "b" * 30, "b" * 30),
            ("c" * 32, "c" * 32),
        ]
        for text, secret in examples:
            with self.subTest(text=text):
                self.assertNotIn(secret, redact(text))
                self.assertIn("[REDACTED]", redact(text))
        self.assertEqual(redact("Build the navigation"), "Build the navigation")

    def test_loads_latest_data_and_redacts_every_field(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cards.json"
            card = {
                "id": "token=abc",
                "project": "token=def",
                "title": "token=ghi",
                "status": "Backlog",
                "updated_at": "token=jkl",
                "extra": "should not be returned",
            }
            with patch.dict(os.environ, {"CAIMANDER_DATA_FILE": str(path)}):
                path.write_text(json.dumps([card]), encoding="utf-8")
                result = load_cards()
                self.assertEqual(set(result[0]), set(card) - {"extra"})
                for field in ("id", "project", "title", "updated_at"):
                    self.assertEqual(result[0][field], "token=[REDACTED]")
                card["status"] = "Done"
                path.write_text(json.dumps([card]), encoding="utf-8")
                self.assertEqual(load_cards()[0]["status"], "Done")

    def test_invalid_or_missing_data_returns_generic_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cards.json"
            with patch.dict(os.environ, {"CAIMANDER_DATA_FILE": str(path)}):
                for data in (None, "not json", "{}", '[{"status": "Unknown"}]'):
                    if data is not None:
                        path.write_text(data, encoding="utf-8")
                    with self.subTest(data=data), self.assertRaises(HTTPException) as error:
                        load_cards()
                    self.assertEqual(error.exception.status_code, 503)
                    self.assertEqual(error.exception.detail, "Unable to load card data")


if __name__ == "__main__":
    unittest.main()
