"""The experiment runner, driven by its fake agent (no claude is called)."""
import importlib.util
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location("exp_runner", os.path.join(ROOT, "scripts", "exp", "exp_runner.py"))
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.exp = os.path.join(self.tmp, "exp")
        os.makedirs(self.exp)
        for n in (1, 2, 3):
            with open(os.path.join(self.exp, "STAGE%d.md" % n), "w") as f:
                f.write("Stage %d text.\n" % n)
        for name in ("harness.py", "public_tests.py"):
            with open(os.path.join(self.exp, name), "w") as f:
                f.write("# " + name)
        self.runs, self.control, self.projects = (os.path.join(self.tmp, d) for d in ("runs", "control", "projects"))
        os.makedirs(self.control)

    def go(self, *extra, env=None):
        argv = ["--dry-run", "--exp", self.exp, "--runs", self.runs, "--control", self.control,
                "--projects", self.projects, "--poll", "0.1", "--tick", "0.05"] + list(extra)
        with mock.patch.dict(os.environ, env or {}):
            return runner.main(argv)

    def record(self, name):
        with open(os.path.join(self.runs, name + ".run.json")) as f:
            return json.load(f)


class FlowTest(Base):
    def test_three_groups_three_runs_three_stages(self):
        self.assertEqual(0, self.go(env={"EXP_FAKE_TOKENS": "1000"}))
        names = sorted(f[:-9] for f in os.listdir(self.runs) if f.endswith(".run.json"))
        self.assertEqual(["A-1", "A-2", "A-3", "B-1", "B-2", "B-3", "C-1", "C-2", "C-3"], names)
        r = self.record("B-2")
        self.assertEqual("COMPLETE", r["end_reason"])
        self.assertEqual(["1", "2", "3"], sorted(r["stages"]))
        self.assertEqual([1001, 2002, 3003], [r["stages"][k]["tokens"] for k in "123"])
        self.assertEqual(3003, r["tokens"])
        self.assertEqual("claude-sonnet-5-5", r["model"])
        self.assertEqual({"qa": "claude-sonnet-5-5"}, r["sub_models"])
        self.assertEqual(["fake-model"], r["models_seen"])
        self.assertNotIn("error", r)

    def test_second_batch_starts_after_the_first_three_ended(self):
        self.go()
        first = [self.record("%s-1" % g) for g in "ABC"]
        later = [self.record("%s-%d" % (g, n)) for g in "ABC" for n in (2, 3)]
        self.assertLessEqual(max(r["ended"] for r in first), min(r["started"] for r in later))

    def test_a_part_is_in_the_folder_only_from_the_moment_it_is_sent_and_runs_are_tagged_with_a_noreply_history(self):
        record = os.path.join(self.tmp, "record.txt")
        self.go("--runs-per-group", "1", "--groups", "A", env={"EXP_FAKE_RECORD": record})
        with open(record) as f:
            self.assertEqual(["1 STAGE1.md", "2 STAGE1.md STAGE2.md", "3 STAGE1.md STAGE2.md STAGE3.md"], f.read().splitlines())
        folder = os.path.join(self.runs, "A-1")
        names = set(os.listdir(folder)) - {".git"}
        self.assertEqual({"STAGE1.md", "STAGE2.md", "STAGE3.md", "harness.py", "public_tests.py", "DONE1", "DONE2", "DONE3"}, names)
        tags = subprocess.run(["git", "-C", folder, "tag"], capture_output=True, text=True).stdout.split()
        self.assertEqual(["stage1", "stage2", "stage3"], sorted(tags))
        authors = subprocess.run(["git", "-C", folder, "log", "--format=%ae"], capture_output=True, text=True).stdout.split()
        self.assertEqual({"exp@users.noreply.github.com"}, set(authors))
        shown = subprocess.run(["git", "-C", folder, "show", "stage1", "--stat", "--format="], capture_output=True,
                               text=True).stdout
        self.assertIn("DONE1", shown)
        self.assertNotIn("DONE2", shown)
        r = self.record("A-1")
        self.assertTrue(all("sent_at" in r["stages"][k] and "done_at" in r["stages"][k] for k in "123"))

    def test_no_done_marker_ends_that_run_at_that_stage(self):
        self.go("--runs-per-group", "1", "--groups", "A", env={"EXP_FAKE_NO_DONE": "2"})
        r = self.record("A-1")
        self.assertEqual(("NO_DONE2", ["1"]), (r["end_reason"], sorted(k for k, v in r["stages"].items() if "done_at" in v)))
        self.assertNotIn("3", r["stages"])


class StopTest(Base):
    def test_cap_stops_a_run(self):
        self.go("--runs-per-group", "1", "--groups", "A", "--cap", "50000000",
                env={"EXP_FAKE_TOKENS": "60000000", "EXP_FAKE_SLEEP": "20"})
        r = self.record("A-1")
        self.assertEqual("CAPPED", r["end_reason"])
        self.assertEqual({"1"}, set(r["stages"]))
        self.assertNotIn("done_at", r["stages"]["1"])
        self.assertGreater(r["tokens"], 50000000)

    def test_wall_clock_limit(self):
        self.go("--runs-per-group", "1", "--groups", "A", "--wall", "1", env={"EXP_FAKE_SLEEP": "20"})
        self.assertEqual("WALL_LIMIT", self.record("A-1")["end_reason"])

    def test_stop_file_ends_running_runs_and_starts_no_new_ones(self):
        def later():
            time.sleep(1.0)
            open(os.path.join(self.control, "STOP"), "w").close()
        threading.Thread(target=later, daemon=True).start()
        code = self.go(env={"EXP_FAKE_SLEEP": "30"})
        self.assertEqual(3, code)
        self.assertEqual(["STOPPED"] * 3, [self.record("%s-1" % g)["end_reason"] for g in "ABC"])
        self.assertFalse(os.path.exists(os.path.join(self.runs, "A-2")))

    def test_harness_error_stops_the_second_batch(self):
        code = self.go(env={"EXP_FAKE_FAIL": "1"})
        self.assertEqual(2, code)
        self.assertEqual("HARNESS_ERROR", self.record("A-1")["end_reason"])
        self.assertFalse(os.path.exists(os.path.join(self.runs, "A-2")))

    def test_missing_input_is_refused_before_anything_starts(self):
        os.remove(os.path.join(self.exp, "STAGE3.md"))
        self.assertEqual(2, self.go())
        self.assertFalse(os.path.exists(os.path.join(self.runs, "A-1")))


class PartsTest(Base):
    def test_count_tokens_counts_input_output_cache_write_once_per_message_and_reads_sub_agent_files(self):
        run = os.path.join(self.tmp, "r")
        os.makedirs(run)
        folder = os.path.join(self.projects, runner.encoded(run))
        os.makedirs(os.path.join(folder, "s", "subagents"))

        def line(mid, i, o, cw, cr, model="m1"):
            return json.dumps({"type": "assistant", "message": {"id": mid, "model": model, "usage": {
                "input_tokens": i, "output_tokens": o, "cache_creation_input_tokens": cw,
                "cache_read_input_tokens": cr}}}) + "\n"
        with open(os.path.join(folder, "s.jsonl"), "w") as f:
            f.write(line("a", 1, 1, 1, 1000) + line("a", 10, 20, 30, 1000) + "not json\n" + line("b", 5, 0, 0, 0, "m2"))
            f.write(json.dumps({"type": "user", "message": {"usage": {"input_tokens": 99}}}) + "\n")
        with open(os.path.join(folder, "s", "subagents", "agent-1.jsonl"), "w") as f:
            f.write(line("c", 100, 0, 0, 0))
        total, models = runner.count_tokens(self.projects, run)
        self.assertEqual(60 + 5 + 100, total)
        self.assertEqual(["m1", "m2"], models)

    def test_commands_per_group(self):
        base = ["claude"]
        a = runner.command(base, "A", "sid", False, "p")
        self.assertEqual(["Agent", "Task"], a[a.index("--disallowedTools") + 1:a.index("--disallowedTools") + 3])
        self.assertIn("--dangerously-skip-permissions", a)
        self.assertEqual("claude-opus-5-5", a[a.index("--model") + 1])
        self.assertEqual("sid", a[a.index("--session-id") + 1])
        b = runner.command(base, "B", "sid", True, "p")
        self.assertEqual("sid", b[b.index("--resume") + 1])
        self.assertNotIn("--session-id", b)
        self.assertEqual("claude-sonnet-5-5", b[b.index("--model") + 1])
        self.assertEqual({"qa"}, set(json.loads(b[b.index("--agents") + 1])))
        self.assertNotIn("--disallowedTools", b)
        c = runner.command(base, "C", "sid", False, "p")
        agents = json.loads(c[c.index("--agents") + 1])
        self.assertEqual({"uiux": "opus", "dev": "sonnet", "qa": "sonnet", "reviewer": "fable"},
                         {k: v["model"] for k, v in agents.items()})
        self.assertEqual("claude-opus-5-5", c[c.index("--model") + 1])

    def test_the_three_prompts_are_the_methods_words(self):
        self.assertEqual("Build the program described in STAGE1.md, with its tests and a README; it will be checked against "
                         "acceptance tests you cannot see. When it is finished, create an empty file DONE1 next to roommeter.py.",
                         runner.PROMPTS[1])
        self.assertEqual("Part 2 is in STAGE2.md; everything before still holds. Create DONE2 when finished.", runner.PROMPTS[2])
        self.assertEqual("Part 3 is in STAGE3.md; everything before still holds. Create DONE3 when finished.", runner.PROMPTS[3])

    def test_roles_go_in_the_system_prompt_and_the_agents_never_in_the_prompt(self):
        a = runner.command(["claude"], "A", "sid", False, runner.PROMPTS[1], self.exp)
        self.assertNotIn("--append-system-prompt", a)
        b = runner.command(["claude"], "B", "sid", False, runner.PROMPTS[1], self.exp)
        self.assertIn("dev", b[b.index("--append-system-prompt") + 1])
        c = runner.command(["claude"], "C", "sid", True, runner.PROMPTS[2], self.exp)
        self.assertIn("pm", c[c.index("--append-system-prompt") + 1])
        self.assertEqual(runner.PROMPTS[2], c[c.index("-p") + 1])

    def test_a_role_card_file_replaces_the_default(self):
        os.makedirs(os.path.join(self.exp, "roles"))
        with open(os.path.join(self.exp, "roles", "qa.md"), "w") as f:
            f.write("Custom qa card.\n")
        b = runner.command(["claude"], "B", "sid", False, "p", self.exp)
        self.assertEqual("Custom qa card.", json.loads(b[b.index("--agents") + 1])["qa"]["prompt"])


if __name__ == "__main__":
    unittest.main()
