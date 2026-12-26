"""deploy/hub/host-guard.sh against a fake nft, systemctl and systemd-run: the guard is never left loaded without an undo or a confirm."""
import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deploy", "hub", "host-guard.sh")

# state is a folder of marker files: table, timer, running, enabled, and fail-* to make a command fail
FAKES = {
    "nft": '''case "$*" in
"-c -f "*) exit 0 ;;
"-f "*) [ -e "$S/timer" ] || touch "$S/loaded-without-timer"; [ -e "$S/fail-load" ] && exit 1; touch "$S/table" ;;
"list tables") [ -e "$S/fail-list" ] && exit 1; if [ -e "$S/table" ]; then echo "table inet hub_vm_guard"; fi ;;
"delete table inet hub_vm_guard") [ -e "$S/fail-delete" ] && exit 1; rm "$S/table" ;;
"list "*) echo rules ;;
*) echo "unexpected: nft $*" >&2; exit 9 ;;
esac''',
    "systemd-run": '''echo "$*" > "$S/run-args"; [ -e "$S/fail-run" ] && exit 1; touch "$S/timer"''',
    "systemctl": '''case "$*" in
"is-active --quiet hub-guard-undo.timer") [ -e "$S/timer" ] ;;
"is-active --quiet hub-guard-undo.service") [ -e "$S/running" ] ;;
"is-enabled --quiet hub-host-guard.service") [ -e "$S/enabled" ] ;;
"stop hub-guard-undo.timer") rm -f "$S/timer"; if [ -e "$S/fires-on-stop" ]; then rm -f "$S/table"; fi ;;
"reset-failed "*) exit 0 ;;
*) echo "unexpected: systemctl $*" >&2; exit 9 ;;
esac''',
    "iptables-save": "echo saved",
}


class HostGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "state")
        os.mkdir(self.state)
        bin_dir = os.path.join(self.tmp, "bin")
        os.mkdir(bin_dir)
        for name, body in FAKES.items():
            with open(os.path.join(bin_dir, name), "w") as f:
                f.write("#!/bin/sh\n" + body + "\n")
            os.chmod(os.path.join(bin_dir, name), 0o755)
        self.env = {"PATH": bin_dir + ":/usr/bin:/bin", "S": self.state, "HUB_GUARD_BACKUPS": os.path.join(self.tmp, "backups"),
                    "HUB_GUARD_RETRY": "0"}

    def run_it(self, command):
        done = subprocess.run(["sh", SCRIPT, command], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        return done.returncode, done.stdout

    def has(self, name):
        return os.path.exists(os.path.join(self.state, name))

    def make(self, name):
        open(os.path.join(self.state, name), "w").close()

    def test_apply_schedules_the_undo_before_it_loads_and_confirm_cancels_it(self):
        code, out = self.run_it("apply")
        self.assertEqual(0, code, out)
        self.assertTrue(self.has("table") and self.has("timer"))
        self.assertFalse(self.has("loaded-without-timer"))
        with open(os.path.join(self.state, "run-args")) as f:
            args = f.read()
        self.assertIn("--on-active=10min", args)
        self.assertIn("/bin/sh %s undo" % SCRIPT, args)
        code, out = self.run_it("confirm")
        self.assertEqual(0, code, out)
        self.assertTrue(self.has("table"))
        self.assertFalse(self.has("timer"))
        self.assertEqual(0, self.run_it("confirm")[0])                       # a second confirm says it is loaded already

    def test_nothing_is_loaded_when_the_undo_cannot_be_scheduled(self):
        self.make("fail-run")
        code, out = self.run_it("apply")
        self.assertEqual(1, code)
        self.assertIn("nothing was loaded", out)
        self.assertFalse(self.has("table"))

    def test_a_failed_load_leaves_no_timer_behind(self):
        self.make("fail-load")
        self.assertEqual(1, self.run_it("apply")[0])
        self.assertFalse(self.has("table") or self.has("timer"))

    def test_apply_is_refused_twice_and_while_the_boot_unit_is_enabled(self):
        self.run_it("apply")
        code, out = self.run_it("apply")
        self.assertEqual((1, True), (code, "already waiting" in out))
        self.run_it("confirm")
        code, out = self.run_it("apply")
        self.assertEqual((1, True), (code, "already loaded" in out))
        self.run_it("undo")
        self.make("enabled")
        code, out = self.run_it("apply")
        self.assertEqual((1, False), (code, self.has("table")), out)

    def test_confirm_after_the_undo_ran_says_too_late(self):
        self.run_it("apply")
        self.assertEqual(0, self.run_it("undo")[0])                          # what the timer runs
        code, out = self.run_it("confirm")
        self.assertEqual(1, code)
        self.assertIn("too late", out)
        self.assertFalse(self.has("table"))

    def test_confirm_while_the_undo_runs_or_fires_in_between_says_too_late(self):
        self.run_it("apply")
        self.make("running")
        self.assertIn("too late", self.run_it("confirm")[1])
        os.remove(os.path.join(self.state, "running"))
        self.make("fires-on-stop")
        code, out = self.run_it("confirm")
        self.assertEqual((1, True), (code, "too late" in out))

    def test_a_failed_undo_is_said_loudly_keeps_the_timer_and_is_remembered(self):
        self.run_it("apply")
        for fail in ("fail-delete", "fail-list"):
            self.make(fail)
            code, out = self.run_it("undo")
            self.assertEqual((1, True), (code, "UNDO FAILED" in out), fail)
            self.assertTrue(self.has("timer"))
            os.remove(os.path.join(self.state, fail))
        self.assertIn("FAILED", self.run_it("status")[1])
        self.assertEqual(0, self.run_it("undo")[0])
        self.assertNotIn("FAILED", self.run_it("status")[1])
        self.assertEqual(0, self.run_it("undo")[0])                          # nothing to remove is not a failure


if __name__ == "__main__":
    unittest.main()
