import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from caimander import config, i18n, spec
from caimander.sources.files import FilesSource

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


def doc(**changes):
    d = {"csf": 0, "agent": "example-pm", "project": "example", "updated": "2026-12-11T12:00:00Z",
         "tasks": [{"id": "a", "title": "t", "status": "doing"}]}
    d.update(changes)
    return d


def run(d, stem="example-pm"):
    raw = d if isinstance(d, bytes) else json.dumps(d).encode()
    return spec.parse(raw, stem, NOW)


def task(**fields):
    return doc(tasks=[dict({"title": "t", "status": "todo"}, **fields)])


class SpecTest(unittest.TestCase):
    def test_ok_ignores_unknown_and_flattens_desc(self):
        d = task(desc="one\ntwo\nthree", surprise=1)
        d["x-eta"] = {"any": [1]}
        result = run(d)
        self.assertEqual("ok", result.status, result.error)
        self.assertEqual("one two three", result.data["tasks"][0]["desc"])
        self.assertEqual("ok", run(doc(**{"x-a": [[[[[[[1]]]]]]]})).status)  # 8 levels

    def test_examples_are_valid(self):
        paths = glob.glob(os.path.join(ROOT, "examples", "*.json"))
        self.assertTrue(paths)
        for path in paths:
            result = spec.load(path, now=datetime(2026, 12, 12, tzinfo=timezone.utc))
            self.assertEqual("ok", result.status, path + result.error)

    def test_bad(self):
        cases = {
            "csf type": doc(csf="0"), "csf bool": doc(csf=False), "agent": doc(agent="Nope"),
            "agent mismatch": doc(agent="other"), "project": doc(project="a b"),
            "no zone": doc(updated="2026-12-11T12:00:00"), "date": doc(updated="2026-13-11T12:00:00Z"),
            "future": doc(updated="2026-12-11T12:06:00Z"), "state": doc(state="busy"),
            "state null": doc(state=None), "tasks": doc(tasks={}),
            "too many": doc(tasks=[{"title": "t", "status": "todo"}] * 51),
            "status": task(status="paused"), "status type": task(status=["done"]),
            "id": task(id="A"), "title long": task(title="x" * 81), "title empty": task(title=""),
            "title newline": task(title="a\nb"), "surrogate": task(title="\ud800"),
            "desc long": task(desc="x" * 201), "desc tab": task(desc="a\tb"),
            "desc cr": task(desc="a\rb"), "c1": task(title="a\x85b"), "bom": b"\xef\xbb\xbf" + json.dumps(doc()).encode(),
            "depth 9": doc(**{"x-a": [[[[[[[[1]]]]]]]]}),
            "dup id": doc(tasks=[{"id": "a", "title": "t", "status": "todo"}] * 2),
            "nan": b'{"csf": 0, "x-a": NaN}', "inf": b'{"x-a": 1e999}',
            "dup key": b'{"csf": 0, "csf": 0}', "deep": b'{"x":' + b"[" * 5000 + b"]" * 5000 + b"}",
            "big": b" " * (spec.MAX_BYTES + 1), "array": b"[]", "utf8": b"\xff", "syntax": b"{",
        }
        for name, case in cases.items():
            with self.subTest(name):
                self.assertEqual("bad", run(case).status)

    def test_errors_do_not_echo_content(self):
        for case in (task(status="SECRET"), doc(agent="SECRET"), b'{"SECRET":1,"SECRET":2}',
                     b'{"a": SECRET}', doc(updated="SECRET")):
            self.assertNotIn("SECRET", run(case).error)

    def test_unsupported_and_stale(self):
        self.assertEqual("unsupported", run(doc(csf=1)).status)
        old = (NOW - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S.5+0000")
        self.assertTrue(run(doc(updated=old)).data["stale"])
        self.assertFalse(run(doc()).data["stale"])

    def test_legacy(self):
        now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")  # no zone, like old files
        for d in ({"updated": now, "tasks": [{"title": "x" * 100, "status": "waiting"}]},
                  {"updated": now, "done": [], "doing": [], "waiting_user": ["x" * 100]}):
            result = spec.parse(json.dumps(d).encode(), "pm")
            self.assertEqual("ok", result.status, result.error)
            self.assertEqual(("pm", "waiting", 80), (result.data["project"],
                             result.data["tasks"][0]["status"], len(result.data["tasks"][0]["title"])))
        self.assertEqual("bad", spec.parse(b'{"updated": "2026-01-01T00:00:00", "done": []}', "pm").status)
        mixed = {"updated": now, "tasks": [{"title": "same", "status": "doing"}],
                 "waiting_user": ["same", "a\u202eb", "a\u202eb"], "done": ["ignored"]}
        tasks = spec.parse(json.dumps(mixed).encode(), "pm").data["tasks"]
        self.assertEqual([("same", "doing"), ("same", "waiting"), ("a b", "waiting")], [(t["title"], t["status"]) for t in tasks])

    def test_invisible_characters_and_year(self):
        for char in "\u200b\u200f\u202a\u202e\u2060\u2064\u2066\u2069\ufeff":
            self.assertEqual("bad", run(task(title="a" + char)).status, ascii(char))
            self.assertEqual("bad", run(task(desc="a" + char)).status, ascii(char))
        for when in ("0001-01-01T00:00:00+08:00", "1999-12-31T23:59:59Z", "9999-12-31T23:59:59-08:00"):
            self.assertEqual("bad", run(doc(updated=when)).status, when)
        self.assertEqual("ok", run(doc(updated="2000-01-01T00:00:00Z")).status)
        self.assertEqual("ok", run(b" " * (spec.MAX_BYTES - 200) + json.dumps(doc()).encode()).status)


class FilesTest(unittest.TestCase):
    def setUp(self):
        i18n.set_lang("zh-Hant")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def write(self, name, d):
        path = os.path.join(self.dir, name)
        with open(path, "w") as f:
            json.dump(d, f)
        return path

    def test_special_files(self):
        target = self.write("target.txt", doc())
        link = os.path.join(self.dir, "example-pm.json")
        os.symlink(target, link)
        fifo = os.path.join(self.dir, "fifo.json")
        os.mkfifo(fifo)
        self.assertEqual("bad", spec.load(link).status)
        self.assertEqual("bad", spec.load(fifo).status)  # must not block
        self.assertEqual("bad", spec.load(self.dir).status)
        self.assertEqual("none", spec.load(os.path.join(self.dir, "nope.json")).status)

    def test_collect(self):
        updated = datetime.now(timezone.utc).isoformat()
        self.write("example-pm.json", doc(updated=updated))
        self.write("broken.json", [])
        self.write(".tmp.json", [])
        snaps = FilesSource([self.dir, self.dir + "/missing"], "laptop").collect()
        self.assertEqual([("broken", "bad"), ("example-pm", None)],
                         [(s.agent, s.error) for s in snaps])
        self.assertEqual("example", snaps[1].project)
        self.write("Bad One.json", [])
        self.write("<b>.json", [])
        names = [s.agent for s in FilesSource([self.dir], "laptop").collect()]
        self.assertEqual(["broken", "example-pm", "無效檔名 #1", "無效檔名 #2"], names)

    def test_config(self):
        path = self.write("config.json", {"machine": "laptop", "status_dirs": ["/x"]})
        self.assertEqual("/x", config.load(path).status_dirs[1])
        self.assertEqual("local", config.load(path + ".missing").machine)
        for bad in ([], {"A b": {"weekly_tokens": 1}}, {"p": 5}, {"p": {}}, {"p": {"weekly_tokens": 0}},
                    {"p": {"weekly_tokens": True}}, {"p": {"weekly_tokens": 1.5}}):
            self.assertRaises(ValueError, config.load, self.write("b.json", {"budgets": bad}))
        example = config.load(os.path.join(ROOT, "config.example.json"))
        self.assertEqual({"example": 20000000}, example.budgets)
        self.assertRaises(ValueError, config.load, self.write("c.json", {"status_dirs": "x"}))
        self.assertEqual("laptop", config.load(os.path.join(ROOT, "config.example.json")).machine)

    def test_gitignore_only_blocks_the_root_config(self):
        with open(os.path.join(ROOT, ".gitignore")) as f:
            lines = f.read().split()
        self.assertIn("/config.json", lines)
        self.assertNotIn("config.json", lines)

    def test_cli(self):
        def check(path):
            return subprocess.run([sys.executable, "-m", "caimander", "check", path], cwd=ROOT,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        good = self.write("example-pm.json", doc(updated=datetime.now(timezone.utc).isoformat()))
        self.assertEqual(0, check(good).returncode)
        failed = check(self.write("example-dev.json", doc()))
        self.assertEqual(1, failed.returncode)
        self.assertIn("agent", failed.stderr.decode("utf-8", "replace"))
        legacy = check(self.write("pm.json", {"updated": "2026-01-01T00:00:00", "tasks": []}))
        self.assertEqual(1, legacy.returncode)
        self.assertIn("CSF v0", legacy.stderr.decode("utf-8", "replace"))
        self.assertEqual("ok", spec.load(os.path.join(self.dir, "pm.json")).status)  # board still reads it


class QaRoundITest(unittest.TestCase):
    """docs/qa/csf-review.md section I."""

    def test_done_title_does_not_hide_waiting_user(self):
        d = {"updated": "2026-12-11T12:00:00Z", "tasks": [{"title": "A", "status": "done"}],
             "waiting_user": ["A"]}
        statuses = [t["status"] for t in run(d).data["tasks"] if t["title"] == "A"]
        self.assertEqual(["done", "waiting"], statuses)

    def test_more_invisible_characters_rejected(self):
        for c in (" ", " ", "؜"):
            self.assertEqual("bad", run(task(title="a" + c + "b")).status, repr(c))


class QaM3Test(unittest.TestCase):
    """docs/qa/m3-acceptance.md: legacy titles are masked before they are cut."""

    def test_key_across_the_cut_is_masked(self):
        title = "x" * 69 + " AKIA" + "ABCDEFGHIJ234567"
        d = {"updated": "2026-12-11T12:00:00Z", "tasks": [{"title": title, "status": "doing"}]}
        shown = run(d).data["tasks"][0]["title"]
        self.assertNotIn("AKIAABCDEF", shown)
        self.assertLessEqual(len(shown), spec.MAX_TITLE)


class AskTest(unittest.TestCase):
    """SPEC 3.1: the question of a waiting card."""

    def ask(self, ask, status="waiting", id="a"):
        card = {"title": "t", "status": status, "ask": ask}
        if id:
            card["id"] = id
        return run(doc(tasks=[card]))

    def test_options_and_a_text_box_are_read_and_defaults_apply(self):
        data = self.ask({"options": [{"id": "yes", "label": "Go"}, {"id": "no_1", "label": "Stop"}], "kind": "deploy"}).data
        self.assertEqual([], data["ask_errors"])
        self.assertEqual({"kind": "deploy", "options": [{"id": "yes", "label": "Go"}, {"id": "no_1", "label": "Stop"}], "text": None}, data["tasks"][0]["ask"])
        box = self.ask({"text": {}}).data["tasks"][0]["ask"]
        self.assertEqual({"kind": None, "options": None, "text": {"max": 300, "hint": ""}}, box)
        self.assertEqual(500, self.ask({"text": {"max": 500, "hint": "x" * 40}}).data["tasks"][0]["ask"]["text"]["max"])

    def test_only_a_waiting_card_reads_it_and_a_bad_one_elsewhere_is_not_an_error(self):
        for status in ("todo", "doing", "done"):
            data = self.ask("garbage", status=status).data
            self.assertIsNone(data["tasks"][0]["ask"])
            self.assertEqual([], data["ask_errors"])

    def test_a_malformed_ask_is_ignored_with_the_card_shown_and_named_in_the_errors(self):
        good = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
        bad = {
            "string": "yes", "none": {}, "both": {"options": good, "text": {}},
            "one option": {"options": good[:1]}, "five": {"options": [{"id": "o%d" % i, "label": "L"} for i in range(5)]},
            "repeat id": {"options": [good[0], good[0]]}, "upper id": {"options": [{"id": "A", "label": "x"}, good[1]]},
            "long id": {"options": [{"id": "a" * 33, "label": "x"}, good[1]]},
            "no label": {"options": [{"id": "a"}, good[1]]}, "extra key": {"options": [dict(good[0], url="x"), good[1]]},
            "empty label": {"options": [{"id": "a", "label": ""}, good[1]]},
            "long label": {"options": [{"id": "a", "label": "x" * 41}, good[1]]},
            "other id": {"options": [{"id": "other", "label": "x"}, {"id": "b", "label": "B"}]}, "label control": {"options": [{"id": "a", "label": "a\u0007b"}, good[1]]},
            "label invisible": {"options": [{"id": "a", "label": "a\u202eb"}, good[1]]},
            "kind": {"options": good, "kind": "pay"}, "unknown key": {"options": good, "link": "x"},
            "max zero": {"text": {"max": 0}}, "max 501": {"text": {"max": 501}}, "max bool": {"text": {"max": True}},
            "max float": {"text": {"max": 5.0}}, "hint long": {"text": {"hint": "x" * 41}}, "text key": {"text": {"x": 1}},
            "text string": {"text": "free"},
        }
        for name, ask in bad.items():
            result = self.ask(ask)
            self.assertEqual("ok", result.status, name)                      # the card is still there
            self.assertIsNone(result.data["tasks"][0]["ask"], name)
            self.assertEqual(1, len(result.data["ask_errors"]), name)
        self.assertEqual([], self.ask({"options": good, "x-note": 1}).data["ask_errors"])   # x- keys stay free
        self.assertEqual(1, len(self.ask({"options": good}, id=None).data["ask_errors"]))      # the answer is filed under the id

    def test_check_reports_a_malformed_ask_without_echoing_it(self):
        with tempfile.TemporaryDirectory() as folder:
            def check(ask):
                path = os.path.join(folder, "example-pm.json")
                with open(path, "w") as f:
                    json.dump(doc(updated=datetime.now(timezone.utc).isoformat(), tasks=[{"id": "a", "title": "t", "status": "waiting", "ask": ask}]), f)
                return subprocess.run([sys.executable, "-m", "caimander", "check", path], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(0, check({"options": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]}).returncode)
            failed = check({"text": {"max": 9999, "hint": "SECRET-HINT"}})
            self.assertEqual(1, failed.returncode)
            self.assertIn("ask.text.max", failed.stderr.decode())
            self.assertNotIn("9999", failed.stderr.decode())
            self.assertNotIn("SECRET-HINT", failed.stderr.decode() + failed.stdout.decode())

    def test_every_message_has_both_languages(self):
        for key in ("spec.ask_id", "spec.ask_object", "spec.ask_unknown", "spec.ask_one_of", "spec.ask_options", "spec.ask_option",
                    "spec.ask_option_id", "spec.ask_text", "spec.ask_max"):
            self.assertIn(key, i18n.EN)
            self.assertIn(key, i18n.ZH)

    def test_the_spec_names_what_the_board_must_do(self):
        text = open(os.path.join(ROOT, "SPEC.md"), encoding="utf-8").read()
        for need in ("### 3.1 The question of a waiting card", "`link` fails when the name exists", "`403`", "one-time token", "text-file=", "nothing here stops that",
                     "Other (type it)", "Tailscale-*", "no token", ".untold", "form-action 'self'", "`spend`, `deploy`, `publish`, `delete`, `settings`, `keys`"):
            self.assertIn(need, text, need)


if __name__ == "__main__":
    unittest.main()
