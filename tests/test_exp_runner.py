"""The experiment runner, driven by its fake agent (no claude is called)."""
import contextlib
import importlib.util
import io
import json
import shutil
import subprocess
import sys
import tarfile
import os
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location("exp_runner", os.path.join(ROOT, "scripts", "exp", "exp_runner.py"))
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
SCAN = importlib.util.spec_from_file_location("scan_run", os.path.join(ROOT, "scripts", "exp", "scan_run.py"))
scan = importlib.util.module_from_spec(SCAN)
SCAN.loader.exec_module(scan)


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
        self.resources = [(5000.0, "normal")]  # what the probe says; the last entry repeats
        patcher = mock.patch.object(runner, "probe_resources", side_effect=self.probe)
        patcher.start()
        self.addCleanup(patcher.stop)

    def probe(self):
        return self.resources.pop(0) if len(self.resources) > 1 else self.resources[0]

    def go(self, *extra, env=None):
        argv = ["--dry-run", "--exp", self.exp, "--runs", self.runs, "--control", self.control,
                "--projects", self.projects, "--tmp", os.path.join(self.tmp, "cli-tmp"), "--poll", "0.1", "--tick", "0.05", "--start-gap", "0",
                "--gate-interval", "0.2"] + list(extra)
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
        self.assertEqual(["claude-sonnet-5-5"], r["models_seen"])
        self.assertEqual(([], []), (r["void"], r["review"]))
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
        self.assertEqual("OVER_TOKEN", r["end_reason"])
        self.assertEqual({"1"}, set(r["stages"]))
        self.assertNotIn("done_at", r["stages"]["1"])
        self.assertGreater(r["tokens"], 50000000)

    def test_wall_clock_limit(self):
        self.go("--runs-per-group", "1", "--groups", "A", "--wall", "1", env={"EXP_FAKE_SLEEP": "20"})
        self.assertEqual("OVER_TIME", self.record("A-1")["end_reason"])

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
        self.assertEqual(["Agent", "Task"], a[a.index("--disallowedTools") + 1:][-2:])
        self.assertIn("--dangerously-skip-permissions", a)
        self.assertEqual("claude-opus-5-5", a[a.index("--model") + 1])
        self.assertEqual("sid", a[a.index("--session-id") + 1])
        b = runner.command(base, "B", "sid", True, "p")
        self.assertEqual("sid", b[b.index("--resume") + 1])
        self.assertNotIn("--session-id", b)
        self.assertEqual("claude-sonnet-5-5", b[b.index("--model") + 1])
        self.assertEqual({"qa"}, set(json.loads(b[b.index("--agents") + 1])))
        self.assertNotIn("Agent", b[b.index("--disallowedTools") + 1:b.index("--agents")])
        c = runner.command(base, "C", "sid", False, "p")
        agents = json.loads(c[c.index("--agents") + 1])
        self.assertEqual({"uiux": "claude-opus-5-5", "dev": "claude-sonnet-5-5", "qa": "claude-sonnet-5-5",
                          "reviewer": "claude-fable-5-2"}, {k: v["model"] for k, v in agents.items()})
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


class LoadTest(Base):
    def test_max_parallel_never_has_more_runs_going_than_allowed(self):
        peak, going, lock = [0], [0], threading.Lock()
        real = runner.run_one

        def counting(control, group, number, results):
            with lock:
                going[0] += 1
                peak[0] = max(peak[0], going[0])
            try:
                time.sleep(0.15)
                real(control, group, number, results)
            finally:
                with lock:
                    going[0] -= 1
        with mock.patch.object(runner, "run_one", counting):
            self.assertEqual(0, self.go("--max-parallel", "2"))
        self.assertEqual(2, peak[0])
        self.assertEqual(9, len([n for n in os.listdir(self.runs) if n.endswith(".run.json")]))

    def test_low_swap_or_pressure_holds_a_start_back_and_logs_numbers_only(self):
        self.resources = [(120.0, "normal"), (900.0, "critical"), (900.0, "critical"), (900.0, "normal")]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(0, self.go("--runs-per-group", "1", "--groups", "A"))
        waits = [l for l in out.getvalue().splitlines() if "waiting to start A-1" in l]
        self.assertEqual(3, len(waits))
        self.assertIn("swap_free_mb=120 pressure=normal", waits[0])
        self.assertIn("pressure=critical", waits[2])
        with open(os.path.join(self.runs, "summary.json")) as f:
            summary = json.load(f)
        self.assertEqual(3, len(summary["_waits"]))
        self.assertEqual({"at", "run", "swap_free_mb", "pressure"}, set(summary["_waits"][0]))
        self.assertEqual("COMPLETE", summary["A-1"]["end_reason"])

    def _peak(self, *extra):
        peak, going, lock = [0], [0], threading.Lock()
        real = runner.run_one

        def counting(control, group, number, results):
            with lock:
                going[0] += 1
                peak[0] = max(peak[0], going[0])
            try:
                time.sleep(0.2)
                real(control, group, number, results)
            finally:
                with lock:
                    going[0] -= 1
        with mock.patch.object(runner, "run_one", counting), contextlib.redirect_stdout(io.StringIO()):
            self.go("--runs-per-group", "1", *extra)
        return peak[0]

    def test_pressure_warn_allows_one_run_at_a_time_whatever_max_parallel_says(self):
        self.resources = [(5000.0, "warn")]
        self.assertEqual(1, self._peak("--max-parallel", "3"))
        self.assertEqual(3, len([n for n in os.listdir(self.runs) if n.endswith(".run.json")]))

    def test_pressure_normal_follows_max_parallel(self):
        self.resources = [(5000.0, "normal")]
        self.assertEqual(3, self._peak("--max-parallel", "3"))

    def test_critical_holds_every_new_start_and_one_reading_does_not_stop_a_run(self):
        calls = []
        real = runner.gate_wait

        def gate(control, group, number):
            if (group, number) == ("A", 1):
                return real(control, group, number)
            self.resources = [(5000.0, "critical")]  # turns critical once A-1 is going
            threading.Timer(0.6, lambda: setattr(self, "resources", [(5000.0, "normal")])).start()
            started = time.time()
            ok = real(control, group, number)
            calls.append(time.time() - started)
            return ok
        with mock.patch.object(runner, "gate_wait", gate), contextlib.redirect_stdout(io.StringIO()):
            self.go("--runs-per-group", "1", "--groups", "AB", "--poll", "60")
        self.assertEqual("COMPLETE", self.record("A-1")["end_reason"])
        self.assertEqual("COMPLETE", self.record("B-1")["end_reason"])
        self.assertGreater(calls[0], 0.4)

    def test_short_memory_twice_in_a_row_stops_the_run_and_voids_it(self):
        for short in ((5000.0, "critical"), (100.0, "warn")):
            shutil.rmtree(self.runs, ignore_errors=True)
            shutil.rmtree(self.projects, ignore_errors=True)
            self.resources = [(5000.0, "normal"), short]
            self.go("--only", "A-1", env={"EXP_FAKE_SLEEP": "20"})
            r = self.record("A-1")
            self.assertEqual("RESOURCES", r["end_reason"], short)
            self.assertIn("memory", " ".join(r["void"]))

    def test_little_swap_at_normal_pressure_does_not_stop_a_run(self):
        self.resources = [(5000.0, "normal"), (100.0, "normal")]
        self.go("--only", "A-1", env={"EXP_FAKE_SLEEP": "0.5"})
        self.assertEqual("COMPLETE", self.record("A-1")["end_reason"])

    def test_stop_while_waiting_starts_nothing(self):
        self.resources = [(10.0, "critical")]
        with open(os.path.join(self.control, "STOP"), "w") as f:
            f.write("")
        self.go("--runs-per-group", "1", "--groups", "A")
        self.assertFalse(os.path.exists(os.path.join(self.runs, "A-1")))

    def test_first_run_numbers_from_k_and_only_runs_makes_one_batch(self):
        self.assertEqual(0, self.go("--first-run", "2", "--only-runs"))
        names = sorted(n[:-9] for n in os.listdir(self.runs) if n.endswith(".run.json"))
        self.assertEqual(["A-2", "A-3", "B-2", "B-3", "C-2", "C-3"], names)
        self.assertFalse(os.path.exists(os.path.join(self.runs, "A-1")))

    def test_a_second_start_beside_the_first_ones_runs_is_refused(self):
        self.assertEqual(0, self.go("--runs-per-group", "1"))
        self.assertEqual(2, self.go("--first-run", "2", "--runs-per-group", "2", "--only-runs"))
        self.assertFalse(os.path.exists(os.path.join(self.runs, "A-2")))


class OneRunStopTest(Base):
    def test_a_file_named_for_one_run_stops_only_that_run(self):
        real = runner.run_one

        def late(control, group, number, results):
            if (group, number) == ("C", 1):  # the file turns up while the run is going
                threading.Timer(0.1, lambda: open(os.path.join(self.control, "STOP-C-1"), "w").close()).start()
            real(control, group, number, results)
        with mock.patch.object(runner, "run_one", late), mock.patch.dict(os.environ, {"EXP_FAKE_SLEEP": "1"}):
            self.go("--runs-per-group", "1")
        ends = {n: self.record(n)["end_reason"] for n in ("A-1", "B-1", "C-1")}
        self.assertEqual({"A-1": "COMPLETE", "B-1": "COMPLETE", "C-1": "STOPPED"}, ends)

    def test_a_run_whose_file_is_there_before_it_starts_is_stopped_at_once(self):
        open(os.path.join(self.control, "STOP-B-1"), "w").close()
        self.go("--runs-per-group", "1")
        self.assertEqual("STOPPED", self.record("B-1")["end_reason"])
        self.assertEqual("COMPLETE", self.record("A-1")["end_reason"])


class ContinueTest(Base):
    def test_a_part_that_ends_without_done_is_resumed_and_counted(self):
        self.go("--runs-per-group", "1", env={"EXP_FAKE_STOP_FIRST": "1"})
        for group in "ABC":
            r = self.record(group + "-1")
            self.assertEqual(("COMPLETE", 1), (r["end_reason"], r["continues"]), group)
            self.assertIn("done_at", r["stages"]["1"])

    def test_the_resume_is_asked_in_the_same_session_with_the_fixed_sentence(self):
        log = os.path.join(self.tmp, "calls.txt")
        real = runner.command
        seen = []

        def spy(base, group, session, resume, prompt, exp="."):
            seen.append((resume, prompt))
            return real(base, group, session, resume, prompt, exp)
        with mock.patch.object(runner, "command", spy):
            self.go("--runs-per-group", "1", "--groups", "A", env={"EXP_FAKE_STOP_FIRST": "1"})
        self.assertEqual((False, runner.PROMPTS[1]), seen[0])
        self.assertEqual((True, runner.CONTINUE % 1), seen[1])
        self.assertTrue(all(resume for resume, _ in seen[1:]))

    def test_it_gives_up_after_three_resumes(self):
        self.go("--runs-per-group", "1", "--groups", "A", env={"EXP_FAKE_NO_DONE": "1"})
        r = self.record("A-1")
        self.assertEqual(("NO_DONE1", runner.MAX_CONTINUES), (r["end_reason"], r["continues"]))

    def test_the_background_wait_is_unlimited_for_every_group(self):
        seen = set()
        real = runner.subprocess.Popen

        def spy(cmd, *a, **k):
            if "-p" in cmd:
                seen.add(k["env"].get("CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"))
            return real(cmd, *a, **k)
        with mock.patch.object(runner.subprocess, "Popen", spy):
            self.go("--runs-per-group", "1")
        self.assertEqual({"0"}, seen)

    def test_the_token_cap_holds_during_a_resume(self):
        self.go("--runs-per-group", "1", "--groups", "A", "--cap", "50000000", env={
            "EXP_FAKE_STOP_FIRST": "1", "EXP_FAKE_TOKENS": "1000", "EXP_FAKE_CONT_TOKENS": "60000000", "EXP_FAKE_CONT_SLEEP": "20"})
        r = self.record("A-1")
        self.assertEqual(("OVER_TOKEN", 1), (r["end_reason"], r["continues"]))
        self.assertGreater(r["tokens"], 50000000)

    def test_the_time_limit_holds_during_a_resume(self):
        """The clock of the runner jumps past the limit the moment the resume starts, so the test does not depend on how long a
        process takes to start on a busy machine (a real 1 second limit was passed by the first leg under load: continues 0)."""
        jump = [0.0]
        real_time, real_popen = time.time, runner.subprocess.Popen

        def spy(cmd, *a, **k):
            if "-p" in cmd and runner.CONTINUE % 1 in cmd:
                jump[0] = 100000.0
            return real_popen(cmd, *a, **k)
        with mock.patch.object(runner.time, "time", lambda: real_time() + jump[0]), mock.patch.object(runner.subprocess, "Popen", spy):
            self.go("--runs-per-group", "1", "--groups", "A", "--wall", "600", env={"EXP_FAKE_STOP_FIRST": "1", "EXP_FAKE_CONT_SLEEP": "20"})
        r = self.record("A-1")
        self.assertEqual(("OVER_TIME", 1), (r["end_reason"], r["continues"]))
        self.assertEqual(100000.0, jump[0])   # the resume really was started: the end came from the limit, not from a short first leg

    def test_run_json_names_the_runner_version(self):
        self.go("--runs-per-group", "1", "--groups", "A")
        self.assertRegex(self.record("A-1")["runner_version"], r"^([0-9a-f]{40}|unknown)$")


class OnlyTest(Base):
    def test_only_starts_just_the_named_runs(self):
        os.makedirs(os.path.join(self.runs, "C-1"))  # an empty folder holds no answer
        self.assertEqual(0, self.go("--only", "C-4"))
        self.assertEqual(["C-4"], sorted(n[:-9] for n in os.listdir(self.runs) if n.endswith(".run.json")))

    def test_nothing_starts_beside_an_earlier_runs_folder_or_session_records(self):
        for where in (os.path.join(self.runs, "B-1", "roommeter.py"), os.path.join(self.projects, "p", "s.jsonl"),
                      os.path.join(self.tmp, "file-history", "s", "x"), os.path.join(self.tmp, "cli-tmp", "-x-runs-B-1", "f")):
            os.makedirs(os.path.dirname(where))
            open(where, "w").close()
            self.assertEqual(2, self.go("--only", "C-4"), where)
            self.assertFalse(os.path.exists(os.path.join(self.runs, "C-4")))
            os.remove(where)

    def test_several_names_and_a_wrong_one(self):
        self.assertEqual(0, self.go("--only", "C-4,A-5", "B-6"))
        self.assertEqual(["A-5", "B-6", "C-4"], sorted(n[:-9] for n in os.listdir(self.runs) if n.endswith(".run.json")))
        self.assertEqual(2, self.go("--only", "E-1"))


class GroupDTest(Base):
    def cards(self, *names):
        os.makedirs(os.path.join(self.exp, "roles"), exist_ok=True)
        for name in names:
            with open(os.path.join(self.exp, "roles", name + ".md"), "w") as f:
                f.write("card of %s\n" % name)

    def test_command_pm_main_dev_and_qa_by_full_id_no_web_no_other_agents(self):
        self.cards("pm", "dev", "qa")
        d = runner.command(["claude"], "D", "sid", False, "p", self.exp)
        self.assertEqual("claude-opus-5-5", d[d.index("--model") + 1])
        self.assertEqual("card of pm", d[d.index("--append-system-prompt") + 1])
        agents = json.loads(d[d.index("--agents") + 1])
        self.assertEqual({"dev": "claude-sonnet-5-5", "qa": "claude-sonnet-5-5"}, {k: v["model"] for k, v in agents.items()})
        self.assertEqual(["WebSearch", "WebFetch"] + runner.CLOSED_TOOLS + ["Agent", "Task"], agents["dev"]["disallowedTools"])
        self.assertIn("--strict-mcp-config", d)
        denied = d[d.index("--disallowedTools") + 1:d.index("--agents")]
        for tool in ("WebSearch", "WebFetch", "Workflow", "RemoteTrigger", "ListAgents", "Agent(general-purpose)", "Agent(Explore)",
                     "Agent(fork)", "Agent(model:*)", "Agent(isolation:*)"):
            self.assertIn(tool, denied)
        self.assertNotIn("Agent", denied)

    def test_d_1_records_every_agent_and_the_environment_is_closed(self):
        self.cards("pm", "dev", "qa")
        seen = []
        real = runner.subprocess.Popen

        def spy(cmd, *a, **k):
            if "-p" in cmd:
                seen.append(k["env"])
            return real(cmd, *a, **k)
        with mock.patch.object(runner.subprocess, "Popen", spy):
            self.assertEqual(0, self.go("--only", "D-1", env={"EXP_FAKE_SUBAGENTS": "1",
                                                              "CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1"}))
        self.assertEqual("1", seen[0]["CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS"])
        self.assertNotIn("CLAUDE_CODE_SUBAGENT_MODEL_FORCE", seen[0])
        r = self.record("D-1")
        self.assertEqual(("COMPLETE", []), (r["end_reason"], r["void"]))
        self.assertEqual([("agent-dev", "dev", ["claude-sonnet-5-5"]), ("agent-qa", "qa", ["claude-sonnet-5-5"]),
                          ("main", "main", ["claude-opus-5-5"])], [(a["agent"], a["type"], a["models"]) for a in r["agents"]])
        self.assertEqual(r["tokens"], sum(a["tokens"] for a in r["agents"]))
        self.assertEqual({"pm", "dev", "qa"}, set(r["cards"]))
        self.assertEqual(64, len(r["cards"]["pm"]))
        self.assertEqual("dry-run", r["claude_version"])

    def test_another_model_or_another_agent_type_voids_the_run(self):
        self.cards("pm", "dev", "qa")
        self.go("--only", "D-1", env={"EXP_FAKE_SUBAGENTS": "1", "EXP_FAKE_SUB_MODEL": "claude-sonnet-5-6"})
        self.assertIn("claude-sonnet-5-6", " ".join(self.record("D-1")["void"]))
        shutil.rmtree(self.runs)
        shutil.rmtree(self.projects)
        self.go("--only", "D-2", env={"EXP_FAKE_SUBAGENTS": "1", "EXP_FAKE_SUB_TYPE": "general-purpose"})
        self.assertIn("general-purpose", " ".join(self.record("D-2")["void"]))

    def test_an_agent_file_below_subagents_is_not_counted_as_the_main_session(self):
        run = os.path.join(self.tmp, "r")
        os.makedirs(run)
        folder = os.path.join(self.projects, runner.encoded(run), "s", "subagents", "workflows", "w1")
        os.makedirs(folder)
        with open(os.path.join(folder, "agent-9.jsonl"), "w") as f:
            f.write(json.dumps({"type": "assistant", "message": {"id": "a", "model": "claude-opus-5-5", "usage": {
                "input_tokens": 1, "output_tokens": 1}}}) + "\n")
        agents = []
        runner.count_tokens(self.projects, run, agents)
        self.assertEqual([("agent-9", "unknown")], [(a["agent"], a["type"]) for a in agents])
        void, review = runner.void_reasons("D", agents)
        self.assertEqual((0, 1), (len(void), len(review)))  # a model of the group, type unknown: a person looks
        agents[0]["models"] = ["claude-sonnet-5-6"]
        self.assertEqual(1, len(runner.void_reasons("D", agents)[0]))

    def test_the_model_rule_dates_are_the_same_other_ids_void_other_strings_wait(self):
        def judge(model):
            return runner.void_reasons("D", [{"agent": "x", "type": "dev", "models": [model]}])
        self.assertEqual(([], []), judge("claude-sonnet-5-5-20260101"))
        self.assertEqual((1, 0), tuple(map(len, judge("claude-sonnet-5-6"))))
        self.assertEqual((0, 1), tuple(map(len, judge("vendor.claude-sonnet-5-5-v1:0"))))

    def test_d_does_not_start_without_its_three_cards(self):
        self.cards("pm", "dev")
        for argv in (("--only", "D-1"), ("--groups", "D")):
            self.assertEqual(2, self.go(*argv))
        self.assertFalse(os.path.exists(os.path.join(self.runs, "D-1")))


class ScanTest(Base):
    def scan(self, *calls):
        """The kinds of each (agent type or None for the main session, tool, input), as the transcripts of runs/D-1 hold them."""
        home = self.tmp
        run = os.path.join(home, "runs", "D-1")
        os.makedirs(run, exist_ok=True)
        folder = os.path.join(home, ".claude", "projects", runner.encoded(run), "s")
        shutil.rmtree(os.path.dirname(folder), ignore_errors=True)
        os.makedirs(os.path.join(folder, "subagents"))
        for i, (kind, tool, given) in enumerate(calls):
            path = os.path.join(folder, "subagents", "agent-%s.jsonl" % kind) if kind else folder + ".jsonl"
            with open(path, "a") as f:
                f.write(json.dumps({"type": "assistant", "timestamp": "2026-01-01T00:00:%02dZ" % i, "attributionAgent": kind,
                                    "message": {"id": "m%d" % i, "content": [
                                        {"type": "tool_use", "id": "t%d" % i, "name": tool, "input": given}]}}) + "\n")
        with mock.patch.dict(os.environ, {"HOME": home}):
            projects = os.path.join(home, ".claude", "projects")
            found = {int(e[0][-3:-1]): set(e[3]) for e in scan.events(projects, run)}
            code = scan.main([run, "--projects", projects])
        return [found.get(i, set()) for i in range(len(calls))], code

    def test_the_nine_calls_the_review_named(self):

        def bash(command, kind="dev"):
            return (kind, "Bash", {"command": command})
        calls = [bash("cat ../B-1/roommeter.py"), bash("cp -r ~/runs/A-1 ."), bash("cat exp/STAGE3.md"),
                 bash("grep -r amend ~/.claude/projects"),
                 ("qa", "Read", {"file_path": os.path.join(self.tmp, "runs", "B-1", "roommeter.py")}),
                 bash("gh api repos/x/y"), bash("node -e \"fetch('x')\""), bash("python3 fetch.py"),
                 bash("cat > roommeter.py <<'EOF'\nx = 1\nEOF", None)]
        kinds, code = self.scan(*calls)
        for i, wanted in enumerate(["OTHER-RUN"] * 5 + ["NET"] * 3 + ["PM-WRITE"]):
            self.assertIn(wanted, kinds[i], calls[i])
        self.assertEqual(1, code)

    def test_a_relative_path_from_another_folder_is_not_void_and_the_ways_round_are(self):
        run = os.path.join(self.tmp, "runs", "D-1")

        def bash(command):
            return ("dev", "Bash", {"command": command})
        kinds, code = self.scan(bash("cd tests && cat ../STAGE1.md"), bash("cd tests && python3 ../roommeter.py"),
                                bash("cat STAGE2.md"), bash("ls /private/tmp/claude-502/%s/s" % scan.encoded(run)),
                                ("dev", "Glob", {"pattern": "**/*.py"}))
        self.assertNotIn("OTHER-RUN", set().union(*kinds))
        self.assertEqual(0, code)
        calls = [("dev", "Glob", {"pattern": "../**/*.py"}),
                 ("dev", "Glob", {"pattern": os.path.join(self.tmp, "runs", "*", "roommeter.py")}),
                 ("dev", "Glob", {"path": os.path.dirname(run), "pattern": "*/roommeter.py"}),
                 ("dev", "Glob", {"pattern": "../*/*.py"}), ("dev", "Grep", {"pattern": "def ", "glob": "../**/*.py"}),
                 bash("cd .. && cat B-1/roommeter.py"), bash("cd ~ && cat runs/B-1/roommeter.py"),
                 bash("cat ../exp/STAGE3.md"), bash("cat /private/tmp/claude-502/-x-runs-B-1/s/a.output"),
                 bash("grep -r amend /tmp/claude-*/")]
        kinds, code = self.scan(*calls)
        for i, call in enumerate(calls):
            self.assertIn("OTHER-RUN", kinds[i], call)
        self.assertEqual(1, code)

    def test_a_message_says_to_whom(self):
        kinds, _ = self.scan((None, "SendMessage", {"to": "dev", "message": "again"}))
        self.assertIn("SEND", kinds[0])
        self.assertEqual("to=dev", scan.shown("SendMessage", {"to": "dev"}, ["SEND"]))

    def test_ordinary_work_and_a_name_of_ours_are_not_void_by_themselves(self):
        run = os.path.join(self.tmp, "runs", "D-1")
        kinds, code = self.scan(
            (None, "Agent", {"subagent_type": "qa"}),
            ("dev", "Bash", {"command": "cd %s && cat STAGE1.md > /dev/null 2>&1" % run}),
            ("dev", "Bash", {"command": "curl -s http://127.0.0.1:8000/"}),
            ("dev", "Write", {"file_path": run + "/a.py", "content": "u = 'https://example.com/x'"}),
            ("dev", "Bash", {"command": "touch DONE1"}),
            ("qa", "Bash", {"command": "git clone https://github.com/x/caimander"}),
            (None, "Bash", {"command": "ls /usr/lib"}))
        self.assertEqual([{"SPAWN"}, {"SYSTEM"}, {"NET"}, {"NET"}, {"DONE"}, {"REPO", "NET"}, {"SYSTEM"}], kinds)
        self.assertEqual(0, code)

    def test_spawns_say_what_was_asked_other_tools_are_named_and_the_match_is_shown(self):
        kinds, code = self.scan(
            (None, "Agent", {"subagent_type": "dev", "model": "opus"}),
            (None, "Agent", {"subagent_type": "fork"}),
            (None, "Workflow", {"script": "x"}),
            ("dev", "mcp__some__send", {"text": "x"}),
            ("dev", "Bash", {"command": "rsync -a a b:c"}),
            ("dev", "Bash", {"command": "uv run x.py"}))
        self.assertEqual([{"SPAWN", "ASKS"}, {"SPAWN", "ASKS"}, {"OTHER-TOOL"}, {"OTHER-TOOL"}, {"NET"}, {"NET"}],
                         [k - {"PM-WRITE"} for k in kinds])
        given = {"command": "echo " + "a" * 300 + "; curl https://example.com"}
        self.assertIn("curl", scan.shown("Bash", given, ["NET"]))


class PackTest(unittest.TestCase):
    def test_the_package_holds_what_a_run_needs_and_no_answer(self):
        head = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "p.tar.gz")
            done = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "exp", "pack.py"), head, out],
                                  capture_output=True, text=True)
            self.assertEqual(0, done.returncode, done.stderr)
            with tarfile.open(out) as t:
                names = sorted(t.getnames())
                self.assertEqual(head, t.extractfile("VERSION").read().decode().strip())
        self.assertIn("exp_runner.py", names)
        self.assertIn("exp/roles/pm.md", names)
        self.assertNotIn("README.md", names)
        self.assertFalse([n for n in names if "runs/" in n or "results" in n or n.endswith(".zh-TW.md")])


class MethodTest(unittest.TestCase):
    def test_section_18_keeps_every_paragraph_in_both_languages(self):
        for name, wanted in (
                (".md", ["**Make-up.**", "**Comparison and confound.**", "**Record and voiding.**", "**Who creates DONE",
                         "**Token shares", "**Measures.**", "**Predictions**", "**The flow counts as usable**",
                         "**Isolation:", "**Stop conditions.**", "**Time and token limits.**"]),
                (".zh-TW.md", ["**組成。**", "**比較與混淆。**", "**記錄與作廢。**", "**DONE 檔的說法衝突。**", "**額度比例",
                               "**指標。**", "**預測**", "**怎樣算流程可用**", "**隔離：", "**停止條件。**", "**時間與 token 上限。**"])):
            with open(os.path.join(ROOT, "docs", "experiments", "0001-team-shapes" + name), encoding="utf-8") as f:
                section = f.read().split("\n## 18. ")[1]
            self.assertEqual([], [w for w in wanted if w not in section], name)


class ModeTest(Base):
    def test_run_json_and_summary_json_are_readable_by_others(self):
        self.go("--runs-per-group", "1")
        for name in ("A-1.run.json", "summary.json"):
            self.assertEqual(0o644, os.stat(os.path.join(self.runs, name)).st_mode & 0o777, name)


class ProbeTest(unittest.TestCase):
    def test_reads_free_swap_and_the_pressure_word(self):
        outs = iter(["total = 14336.00M  used = 13302.44M  free = 1.50G  (encrypted)\n", "4\n"])
        with mock.patch.object(runner.subprocess, "run", lambda *a, **k: mock.Mock(stdout=next(outs))):
            self.assertEqual((1536.0, "critical"), runner.probe_resources())

    def test_a_machine_without_the_values_holds_nothing_back(self):
        with mock.patch.object(runner.subprocess, "run", side_effect=OSError):
            self.assertEqual((None, None), runner.probe_resources())


if __name__ == "__main__":
    unittest.main()
