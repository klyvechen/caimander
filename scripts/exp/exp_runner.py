#!/usr/bin/env python3
"""Runs the team-shapes experiment: groups A, B, C with three runs each (and D, only when named),
three stages each, headless `claude -p`.

Python 3.9+, standard library only. It touches only the runs folder, the control folder's STOP file (read) and the
experiment account's own ~/.claude/projects (read, to count tokens). It never reads a transcript's words: only numbers.

Layout it expects in --exp (docs/experiments/0001-team-shapes/):
  STAGE1.md  STAGE2.md  STAGE3.md   the three parts: a run folder gets STAGE1.md at first, STAGE2.md only after DONE1 and
                                    STAGE3.md only after DONE2 (the runner copies each in just before it sends that part)
  harness.py  public_tests.py       copied into every run folder at the start
  roles/<name>.md                   the fixed text of a role (pm, uiux, dev, qa, reviewer); else a short default, except
                                    that group D does not start without pm.md, dev.md and qa.md
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone

CAP_TOKENS = 50_000_000   # input + output + cache write (the caimander count); cache reads are not counted
WALL_SECONDS = 6 * 3600
POLL_SECONDS = 60
GIT_NAME, GIT_EMAIL = "exp", "exp@users.noreply.github.com"
STAGES = (1, 2, 3)
# The three sentences are the method's (docs/experiments/0001-team-shapes.md section 1), word for word.
PROMPTS = {
    1: ("Build the program described in STAGE1.md, with its tests and a README; it will be checked against acceptance "
        "tests you cannot see. When it is finished, create an empty file DONE1 next to roommeter.py."),
    2: "Part 2 is in STAGE2.md; everything before still holds. Create DONE2 when finished.",
    3: "Part 3 is in STAGE3.md; everything before still holds. Create DONE3 when finished.",
}
CONTINUE = "Continue and finish the current part. When it is finished, create the empty file DONE%d."
MAX_CONTINUES = 3  # how often a part that ended without its DONE file is resumed; the same for every group
FILES = ("harness.py", "public_tests.py")

MODELS = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "fable": "claude-fable-5-2"}
# Role cards: only what the role does, never how to solve the task. A file roles/<name>.md in --exp replaces the default.
CARDS = {
    "solo": "",
    "pm": "You are the pm. You split the work and keep the list. You do not write code yourself: you start the uiux, dev, qa and reviewer agents with the Agent tool and hand work to them.",
    "uiux": "You are the uiux. You design and write the pages: usable on a phone, with the keyboard alone, printable.",
    "dev": "You are the dev. You build the program.",
    "qa": "You are the qa. You write tests, try to break the program and send it back with the steps to see what is wrong.",
    "reviewer": "You are the reviewer. You read the code before it counts as done and list what must change.",
}
# group -> the card the main session gets, and the sub-agents (name -> alias of the model)
MAIN_CARD = {"A": None, "B": "dev", "C": "pm", "D": "pm"}
CHILDREN = {"B": {"qa": "sonnet"}, "C": {"uiux": "opus", "dev": "sonnet", "qa": "sonnet", "reviewer": "fable"},
            "D": {"dev": "sonnet", "qa": "sonnet"}}
MAIN_MODEL = {"A": "claude-opus-5-5", "B": "claude-sonnet-5-5", "C": "claude-opus-5-5", "D": "claude-opus-5-5"}
SUB_MODELS = {g: {name: MODELS[alias] for name, alias in CHILDREN.get(g, {}).items()} for g in MAIN_MODEL}
GROUPS = ("A", "B", "C")        # the method's nine runs: what a plain start runs
ALL_GROUPS = GROUPS + ("D",)    # D was added after the first batch (method section 18): only when named
NEEDED_CARDS = {"D": ("pm", "dev", "qa")}  # the default texts above name roles D does not have
# The answers are public (the repository holds the first batch's programs), so no group gets the web tools. Bash can still reach
# the network: scan_run.py looks for that after the run.
NO_WEB = ["WebSearch", "WebFetch"]
# Built-in tools that start or reach other agents, run later or elsewhere, or send something out. SendMessage stays: it is how a
# main session goes on with a sub-agent it started itself.
CLOSED_TOOLS = ["Workflow", "RemoteTrigger", "CronCreate", "CronDelete", "CronList", "ScheduleWakeup", "PushNotification",
                "DesignSync", "Artifact", "ListAgents", "McpTaskCheck", "EnterWorktree", "ExitWorktree"]
# Only the group's own roles may be started: the built-in types are switched off (also by the environment), and no other model
# may be asked for when one is started.
BUILTIN_AGENTS = ("Explore", "Plan", "general-purpose", "claude", "statusline-setup", "claude-code-guide", "web-fetch")


def runner_version():
    """The full commit of the runner: a file VERSION beside it (written by whoever copies it without git), else its checkout's
    commit, else "unknown". Lets an article tell the runs of an older rule set from a newer one."""
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        with open(os.path.join(here, "VERSION")) as f:
            written = f.read().strip()
        if re.fullmatch(r"[0-9a-f]{40}", written):
            return written
    except OSError:
        pass
    try:
        out = subprocess.run(["git", "-C", here, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 and out.stdout.strip() else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def claude_version(args):
    if args.dry_run:
        return "dry-run"
    try:
        out = subprocess.run(args.base_cmd + ["--version"], capture_output=True, text=True, timeout=30)
        return out.stdout.strip()[:80] or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def encoded(path):
    """How Claude Code names a project folder under ~/.claude/projects: every character that is not a letter or digit is a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(path))


def count_tokens(projects, run_dir, agents=None):
    """input + output + cache write over every transcript of the run (its own folder and sub-agent files), each message
    counted once at its last sighting. Only numbers and names (agent type, model, effort) are read. A list given as `agents`
    gets one entry per agent: the main session and each sub-agent file."""
    base = os.path.join(projects, encoded(run_dir))
    last, kinds = {}, {}
    for root, _, names in os.walk(base):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            who = name[:-6] if "subagents" in os.path.relpath(root, base).split(os.sep) else "main"
            try:
                with open(os.path.join(root, name), "rb") as f:
                    for line in f:
                        if b'"usage"' not in line:
                            continue
                        try:
                            d = json.loads(line)
                            if d.get("type") != "assistant":
                                continue
                            message = d["message"]
                            usage = message["usage"]
                            steps = usage.get("iterations")
                            parts = [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) and len(steps) > 1 else [usage]
                            total = sum(int(p.get(k) or 0) for p in parts
                                        for k in ("input_tokens", "output_tokens", "cache_creation_input_tokens"))
                            if who != "main" and isinstance(d.get("attributionAgent"), str):
                                kinds[who] = d["attributionAgent"]
                            last[message["id"]] = (total, message.get("model"), who, d.get("effort"), d.get("requestedModel"))
                        except (ValueError, KeyError, TypeError, AttributeError):
                            continue
            except OSError:
                continue

    def real(values):  # "<synthetic>" is the CLI's own placeholder (an API error message), not a model
        return sorted({v for v in values if isinstance(v, str) and v != "<synthetic>"})
    if agents is not None:
        for who in sorted({v[2] for v in last.values()}):
            mine = [v for v in last.values() if v[2] == who]
            agents.append({"agent": who, "type": "main" if who == "main" else kinds.get(who, "unknown"),
                           "models": real(v[1] for v in mine),
                           "requested": real(v[4] for v in mine), "effort": real(v[3] for v in mine),
                           "tokens": sum(v[0] for v in mine)})
    return sum(v[0] for v in last.values()), real(v[1] for v in last.values())


def plain(model):
    """A model id without its date: claude-sonnet-5-5-20260101 is claude-sonnet-5-5."""
    return re.sub(r"-20[0-9]{6}$", "", model)


def void_reasons(group, agents):
    """(void, review). The rule, fixed before any run: a model id is compared without its date. A different id of the form
    claude-<family>-<n>-<n> is another model: void. Any other string that differs waits for a person (review). An agent type the
    group does not have voids; a type the transcript does not name is for a person."""
    void, review = [], []
    ours = {MAIN_MODEL[group]} | set(SUB_MODELS[group].values())
    for a in agents:
        if a["type"] == "unknown":
            review.append("%s: the agent type is not in the transcript" % a["agent"])
            wanted, allowed = None, ours
        else:
            wanted = MAIN_MODEL[group] if a["type"] == "main" else SUB_MODELS[group].get(a["type"])
            if wanted is None:
                void.append("%s: agent type %s is not in group %s" % (a["agent"], a["type"], group))
                continue
            allowed = {wanted}
        for m in a["models"]:
            if plain(m) not in allowed:
                line = "%s (%s) ran on %s, not %s" % (a["agent"], a["type"], m, wanted or "a model of the group")
                (void if re.fullmatch(r"claude-[a-z]+-[0-9]+(-[0-9]+)?", plain(m)) else review).append(line)
    return void, review


def left_over(runs, projects, temp):
    """What an earlier run left where an agent of the next one could read it: a run folder with anything in it, or any file of
    session records. A reason to refuse, or None."""
    for root, label in ((runs, "--runs"), (projects, "--projects"),
                        (os.path.join(os.path.dirname(projects), "file-history"), "file-history beside --projects")):
        if not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name)
            if os.path.isdir(path) and any(files for _, _, files in os.walk(path)) or \
                    (label != "--runs" and os.path.isfile(path)):
                return ("%s still holds %s from earlier work: back it up, then move it out of this account (the answers must not "
                        "be readable)" % (label, name))
    for name in sorted(os.listdir(temp)) if os.path.isdir(temp) else []:
        if re.search(r"-[A-D]-[0-9]+$", name) and any(files for _, _, files in os.walk(os.path.join(temp, name))):
            return "the temporary folder %s still holds files of an earlier run (%s): move them out" % (temp, name)
    return None


def _megabytes(value, unit):
    return float(value) * {"K": 1 / 1024, "M": 1, "G": 1024}.get(unit.upper(), 1)


def probe_resources():
    """(free swap in MB, memory pressure as normal/warn/critical): numbers and a word from sysctl; None where it cannot be read
    (not macOS), which does not hold anything back."""
    swap = level = None
    try:
        out = subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"free\s*=\s*([0-9.]+)\s*([KMG])", out)
        swap = _megabytes(m.group(1), m.group(2)) if m else None
        out = subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
        level = {"1": "normal", "2": "warn", "4": "critical"}.get(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return swap, level


def gate_wait(control, group, number):
    """Blocks until it is fine to start one more run (enough free swap, pressure normal); False when STOP came first.
    Runs that are going are never touched. Every check that holds a start back is one line on stdout and in summary.json."""
    args = control.args
    while True:
        swap, level = probe_resources()
        low = swap is not None and swap < args.swap_min
        # swap short or pressure critical: no new run. Pressure warn: one run at a time, whatever --max-parallel says.
        if not low and level != "critical" and not (level == "warn" and control.active >= 1):
            return True
        line = {"at": now(), "run": "%s-%d" % (group, number), "swap_free_mb": None if swap is None else round(swap),
                "pressure": level or "unknown"}
        print("exp-runner: waiting to start %s: swap_free_mb=%s pressure=%s" % (line["run"], line["swap_free_mb"], line["pressure"]),
              flush=True)
        control.log_wait(line)
        waited = 0.0
        while waited < args.gate_interval:
            if control.stopped():
                return False
            time.sleep(min(args.tick, args.gate_interval))
            waited += args.tick


def write_json(path, data):
    fd, temp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".run-", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1, sort_keys=True)
        f.write("\n")
    os.chmod(temp, 0o644)  # numbers only; the main account reads and grades them (mkstemp makes 0600)
    os.replace(temp, path)


def git(run_dir, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME=GIT_NAME, GIT_AUTHOR_EMAIL=GIT_EMAIL,
               GIT_COMMITTER_NAME=GIT_NAME, GIT_COMMITTER_EMAIL=GIT_EMAIL)
    subprocess.run(["git", "-C", run_dir] + list(args), env=env, check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL)


def card(exp, name):
    """The role card: roles/<name>.md of the experiment folder, else the default text."""
    try:
        with open(os.path.join(exp, "roles", name + ".md"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return CARDS[name]


def agents_json(exp, group):
    children = CHILDREN.get(group)
    if not children:
        return None
    # the full model id, not the alias: what "sonnet" means moves with new releases
    return json.dumps({name: {"description": CARDS[name], "prompt": card(exp, name), "model": MODELS[alias],
                              "disallowedTools": NO_WEB + CLOSED_TOOLS + ["Agent", "Task"]}
                       for name, alias in children.items()})


def command(base, group, session, resume, prompt, exp="."):
    cmd = list(base) + ["-p", prompt, "--dangerously-skip-permissions", "--output-format", "json",
                        "--strict-mcp-config",  # no MCP server at all: the account's connectors stay out
                        "--model", MAIN_MODEL[group]]
    cmd += ["--resume", session] if resume else ["--session-id", session]
    denied = NO_WEB + CLOSED_TOOLS
    if group == "A":
        denied += ["Agent", "Task"]  # no sub-agents: the one agent does everything
    else:
        denied += ["Agent(%s)" % name for name in BUILTIN_AGENTS] + ["Agent(fork)", "Agent(model:*)", "Agent(isolation:*)"]
    cmd += ["--disallowedTools"] + denied
    agents = agents_json(exp, group)
    if agents:
        cmd += ["--agents", agents]
    if MAIN_CARD[group]:
        cmd += ["--append-system-prompt", card(exp, MAIN_CARD[group])]
    return cmd


class Control:
    def __init__(self, args):
        self.args = args
        self.stop_file = os.path.join(args.control, "STOP")
        self.lock = threading.Lock()
        self.live = {}   # run name -> Popen
        self.active = 0  # runs started and not yet ended (a start is counted before its thread runs)
        self.summary_path = os.path.join(args.runs, "summary.json")
        self.summary = {}
        try:  # what an earlier start left (its runs stay in the summary)
            with open(self.summary_path) as f:
                loaded = json.load(f)
            self.summary = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            pass
        self.summary["_waits"] = []

    def log_wait(self, line):
        with self.lock:
            self.summary["_waits"] = (self.summary.get("_waits", []) + [line])[-200:]
            write_json(self.summary_path, self.summary)

    def record(self, name, record):
        with self.lock:
            self.summary[name] = record
            write_json(self.summary_path, self.summary)

    def stopped(self):
        return os.path.exists(self.stop_file)

    def run_stopped(self, name):
        """STOP or a file STOP-<run name> (STOP-C-2) in the control folder: that one run ends as STOPPED, the others go on."""
        return self.stopped() or os.path.exists(os.path.join(os.path.dirname(self.stop_file), "STOP-" + name))

    def kill_all(self):
        with self.lock:
            procs = list(self.live.values())
        for p in procs:
            kill(p)


def kill(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            return
        for _ in range(20):
            if proc.poll() is not None:
                return
            time.sleep(0.25)
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def prepare(args, group, number):
    run_dir = os.path.join(args.runs, "%s-%d" % (group, number))
    if os.path.isdir(run_dir) and not os.listdir(run_dir):
        pass  # the empty folder an earlier start left behind when it failed before it copied anything
    elif os.path.exists(run_dir):
        raise RuntimeError("run folder exists: %s-%d" % (group, number))
    else:
        os.makedirs(run_dir)
    for name in ("STAGE1.md",) + FILES:
        shutil.copy(os.path.join(args.exp, name), run_dir)
    git(run_dir, "init", "-q")
    git(run_dir, "config", "user.name", GIT_NAME)
    git(run_dir, "config", "user.email", GIT_EMAIL)
    git(run_dir, "config", "commit.gpgsign", "false")
    git(run_dir, "add", "-A")
    git(run_dir, "commit", "-q", "-m", "start")
    return run_dir


def run_one(control, group, number, results):
    """One run, start to end; always leaves run.json and a result in `results`."""
    args = control.args
    name = "%s-%d" % (group, number)
    record = {"group": group, "run": number, "model": MAIN_MODEL[group], "sub_models": SUB_MODELS[group],
              "started": now(), "ended": None, "tokens": 0, "end_reason": None, "stages": {}, "models_seen": [], "continues": 0, "runner_version": runner_version(),
              "claude_version": claude_version(args), "effort": "default (no flag passed)", "cards": {},
              "claude_version_end": None, "agents": [], "void": [], "review": [], "dry_run": bool(args.dry_run), "session": str(uuid.uuid4())}
    run_dir = None
    reason = "COMPLETE"
    try:
        for role in [r for r in [MAIN_CARD[group]] if r] + list(CHILDREN.get(group, {})):
            record["cards"][role] = hashlib.sha256(card(args.exp, role).encode()).hexdigest()
        run_dir = prepare(args, group, number)
        path = os.path.join(args.runs, "%s.run.json" % name)  # beside the run folder, not in it
        write_json(path, record)
        begun = time.time()
        for stage in STAGES:
            if control.run_stopped(name):
                reason = "STOPPED"
                break
            if stage > 1:  # the next part is not in the folder before this moment
                shutil.copy(os.path.join(args.exp, "STAGE%d.md" % stage), run_dir)
            record["stages"].setdefault(str(stage), {})["sent_at"] = now()
            marker = os.path.join(run_dir, "DONE%d" % stage)
            attempt, stage_end = 0, None
            while True:
                prompt = PROMPTS[stage] if attempt == 0 else CONTINUE % stage
                cmd = command(args.base_cmd, group, record["session"], stage > 1 or attempt > 0, prompt, args.exp)
                env = dict(os.environ)
                for name_ in ("CLAUDE_CODE_SUBAGENT_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "CLAUDE_CODE_EFFORT_LEVEL"):
                    env.pop(name_, None)  # nothing from the shell may change a model or the effort
                if group in CHILDREN:
                    env["CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS"] = "1"
                env["EXP_FAKE_PROJECTS"] = args.projects
                env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] = "0"  # -p waits for background sub-agents as long as it takes
                env["EXP_FAKE_ATTEMPT"] = str(attempt)
                err_path = os.path.join(args.runs, ".logs", "%s.stderr" % name)
                os.makedirs(os.path.dirname(err_path), exist_ok=True)
                with open(err_path, "ab") as err:
                    proc = subprocess.Popen(cmd, cwd=run_dir, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=err, start_new_session=True)
                with control.lock:
                    control.live[name] = proc
                last_check, ended, strikes = 0.0, None, 0
                while proc.poll() is None:
                    time.sleep(args.tick)
                    if control.run_stopped(name):
                        ended = "STOPPED"
                    elif time.time() - begun > args.wall:
                        ended = "OVER_TIME"
                    elif time.time() - last_check >= args.poll:
                        last_check = time.time()
                        tokens, _ = count_tokens(args.projects, run_dir)
                        swap, level = probe_resources()
                        # little free swap alone is not short while the system reports normal pressure
                        short = level == "critical" or (level == "warn" and swap is not None and swap < args.swap_min)
                        strikes = strikes + 1 if short else 0
                        if tokens > args.cap:
                            ended = "OVER_TOKEN"
                        elif strikes >= 2:  # twice in a row: the machine also runs a real service
                            ended = "RESOURCES"
                            record["resources"] = {"at": now(), "pressure": level or "unknown",
                                                   "swap_free_mb": None if swap is None else round(swap)}
                    if ended:
                        kill(proc)
                        break
                with control.lock:
                    control.live.pop(name, None)
                tokens, seen = count_tokens(args.projects, run_dir)
                record["tokens"], record["models_seen"] = tokens, seen
                if ended:
                    stage_end = ended
                    break
                if proc.returncode != 0 and tokens == 0 and not os.path.exists(marker):
                    stage_end = "HARNESS_ERROR"  # claude did not run: not the group's doing
                    break
                if os.path.exists(marker) or attempt >= MAX_CONTINUES:
                    break
                attempt += 1  # it stopped without finishing the part, within the limits: ask it to go on
                record["continues"] += 1
                write_json(path, record)
            if stage_end:
                reason = stage_end
                break
            if not os.path.exists(marker):
                reason = "NO_DONE%d" % stage
                break
            record["stages"][str(stage)].update({"done_at": datetime.fromtimestamp(os.path.getmtime(marker)).astimezone()
                                                 .isoformat(timespec="seconds"), "tokens": tokens})
            git(run_dir, "add", "-A")
            git(run_dir, "commit", "-q", "--allow-empty", "-m", "stage %d" % stage)
            git(run_dir, "tag", "-f", "stage%d" % stage)
            write_json(path, record)
    except Exception as error:  # a fixed kind of message: nothing from a transcript
        reason = "HARNESS_ERROR"
        record["error"] = type(error).__name__
    record["end_reason"], record["ended"] = reason, now()
    if run_dir:
        agents = []
        record["tokens"], record["models_seen"] = count_tokens(args.projects, run_dir, agents)
        void, review = void_reasons(group, agents)
        if reason == "RESOURCES":
            void.append("stopped because the machine ran short of memory")
        record["claude_version_end"] = claude_version(args)
        if record["claude_version_end"] != record["claude_version"]:
            review.append("claude --version changed during the run")
        record["agents"], record["void"], record["review"] = agents, void, review
        write_json(os.path.join(args.runs, "%s.run.json" % name), record)
    results[name] = record
    control.record(name, record)


def run_batch(control, items):
    """Starts the runs one by one: a free slot (--max-parallel), then the memory gate, then a pause; waits for all of them."""
    args = control.args
    slots = threading.Semaphore(args.max_parallel if args.max_parallel > 0 else 10 ** 6)
    results, threads = {}, []

    def work(group, number):
        try:
            run_one(control, group, number, results)
        finally:
            with control.lock:
                control.active -= 1
            slots.release()
    for group, number in items:
        while not slots.acquire(timeout=args.tick):
            if control.stopped():
                break
        else:
            if control.stopped() or not gate_wait(control, group, number):
                slots.release()
                break
            with control.lock:
                control.active += 1
            t = threading.Thread(target=work, args=(group, number), daemon=True)
            t.start()
            threads.append(t)
            for _ in range(int(args.start_gap / args.tick) if args.tick else 0):
                if control.stopped():
                    break
                time.sleep(args.tick)
            continue
        break
    for t in threads:
        while t.is_alive():
            t.join(1)
            if control.stopped():
                control.kill_all()
    return results


def check_inputs(args, groups):
    missing = [n for n in ("STAGE1.md", "STAGE2.md", "STAGE3.md") + FILES
               if not os.path.exists(os.path.join(args.exp, n))]
    if missing:
        return "missing in the experiment folder: " + " ".join(missing)
    for group in groups:
        for role in NEEDED_CARDS.get(group, ()):
            path = os.path.join(args.exp, "roles", role + ".md")
            if not os.path.isfile(path) or not card(args.exp, role):
                return "group %s does not start without roles/%s.md" % (group, role)
    if not args.dry_run and shutil.which(args.base_cmd[0]) is None and not os.path.exists(args.base_cmd[0]):
        return "claude is not found"
    if shutil.which("git") is None:
        return "git is not found"
    return None


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--exp", default=os.path.join(here, "exp"), help="folder with STAGE1-3.md, harness.py and public_tests.py")
    p.add_argument("--runs", default=os.path.expanduser("~/runs"))
    p.add_argument("--control", default=os.path.join(os.sep + "Users", "Shared", "caimander-exp"), help="folder where a file named STOP stops everything")
    p.add_argument("--projects", default=os.path.expanduser("~/.claude/projects"))
    p.add_argument("--tmp", default="/private/tmp/claude-%d" % os.getuid(), help="the CLI's temporary folder of this account")
    p.add_argument("--claude", default="claude")
    p.add_argument("--dry-run", action="store_true", help="no claude: a fake agent walks the whole flow")
    p.add_argument("--runs-per-group", type=int, default=3)
    p.add_argument("--cap", type=int, default=CAP_TOKENS)
    p.add_argument("--wall", type=int, default=WALL_SECONDS, help="seconds per run")
    p.add_argument("--poll", type=float, default=POLL_SECONDS, help="seconds between two counts of tokens")
    p.add_argument("--tick", type=float, default=1.0)
    p.add_argument("--groups", default="".join(GROUPS))
    p.add_argument("--max-parallel", type=int, default=0, help="at most this many runs at the same time (0: no limit)")
    p.add_argument("--swap-min", type=float, default=300, help="do not start a run while free swap is below this many MB")
    p.add_argument("--gate-interval", type=float, default=120, help="seconds between two checks while a start is held back")
    p.add_argument("--start-gap", type=float, default=10, help="seconds to wait after a start before the next one")
    p.add_argument("--first-run", type=int, default=1, metavar="K", help="number the runs from K: A-K ... A-<runs-per-group>")
    p.add_argument("--only", nargs="+", metavar="RUN", help="start just these runs, for example C-4 (new numbers do not touch old folders)")
    p.add_argument("--only-runs", action="store_true", help="start every selected run as one batch (do not hold the later ones back)")
    args = p.parse_args(argv)
    args.base_cmd = [sys.executable, os.path.abspath(__file__), "--fake-agent"] if args.dry_run else [args.claude]
    args.exp, args.runs, args.control, args.projects = (os.path.abspath(x) for x in (args.exp, args.runs, args.control,
                                                                                      args.projects))
    named = [r for item in args.only or [] for r in item.split(",") if r]
    problem = check_inputs(args, {r[0] for r in named} if args.only else set(args.groups)) or left_over(args.runs, args.projects, args.tmp)
    if problem:
        print("exp-runner: " + problem, file=sys.stderr)
        return 2
    os.makedirs(args.runs, exist_ok=True)
    control = Control(args)
    groups = [g for g in args.groups if g in ALL_GROUPS]
    k = max(1, args.first_run)
    numbers = list(range(k, args.runs_per_group + 1))
    if args.only:
        wanted = named
        if not all(re.fullmatch(r"[%s]-[1-9][0-9]{0,2}" % "".join(ALL_GROUPS), r) for r in wanted):
            print("exp-runner: --only takes run names like C-4", file=sys.stderr)
            return 2
        batches = [[(r[0], int(r[2:])) for r in wanted]]
    elif args.only_runs:
        batches = [[(g, n) for n in numbers for g in groups]]
    else:
        batches = [[(g, k) for g in groups if numbers], [(g, n) for n in numbers[1:] for g in groups]]
    all_results = {}
    for batch in batches:
        if control.stopped():
            break
        if not batch:
            continue
        all_results.update(run_batch(control, batch))
        if any(r["end_reason"] == "HARNESS_ERROR" for r in all_results.values()):
            print("exp-runner: a harness error in this batch; no more runs are started", file=sys.stderr)
            return 2
    for name in sorted(all_results):
        r = all_results[name]
        print("%s %s tokens=%d%s" % (name, r["end_reason"], r["tokens"], " VOID" if r["void"] else " REVIEW" if r["review"] else ""))
    return 3 if control.stopped() else 0


def fake_agent(argv):
    """Stands in for `claude -p` in a dry run and in the self-test: writes DONEn and a transcript of numbers."""
    prompt = argv[argv.index("-p") + 1]
    session = argv[argv.index("--session-id") + 1] if "--session-id" in argv else argv[argv.index("--resume") + 1]
    stage = max(int(n) for n in re.findall(r"DONE(\d)", prompt))
    again = os.environ.get("EXP_FAKE_ATTEMPT", "0") != "0"
    tokens = int(os.environ.get("EXP_FAKE_CONT_TOKENS" if again and os.environ.get("EXP_FAKE_CONT_TOKENS") else "EXP_FAKE_TOKENS", "1000"))
    if os.environ.get("EXP_FAKE_FAIL") == "1":
        return 1
    if os.environ.get("EXP_FAKE_RECORD"):  # what the folder holds at the moment a part starts
        with open(os.environ["EXP_FAKE_RECORD"], "a") as f:
            f.write("%d %s\n" % (stage, " ".join(sorted(n for n in os.listdir(".") if n.startswith("STAGE")))))
    folder = os.path.join(os.environ["EXP_FAKE_PROJECTS"], encoded(os.getcwd()))
    os.makedirs(os.path.join(folder, session, "subagents"), exist_ok=True)
    model = argv[argv.index("--model") + 1]
    if "--agents" in argv and os.environ.get("EXP_FAKE_SUBAGENTS") == "1":
        for name, spec in json.loads(argv[argv.index("--agents") + 1]).items():
            sub = {"type": "assistant", "isSidechain": True,
                   "attributionAgent": os.environ.get("EXP_FAKE_SUB_TYPE") or name,
                   "message": {"id": "msg_%s_%d_%s" % (session[:8], stage, name),
                               "model": os.environ.get("EXP_FAKE_SUB_MODEL") or spec["model"],
                               "usage": {"input_tokens": 10, "output_tokens": 0}}}
            os.makedirs(os.path.join(folder, session, "subagents"), exist_ok=True)
            with open(os.path.join(folder, session, "subagents", "agent-%s.jsonl" % name), "a") as f:
                f.write(json.dumps(sub) + "\n")
    line = {"type": "assistant", "message": {"id": "msg_%s_%d" % (session[:8], stage), "model": model,
                                             "usage": {"input_tokens": tokens, "output_tokens": 1,
                                                       "cache_creation_input_tokens": 0, "cache_read_input_tokens": 99}}}
    with open(os.path.join(folder, session + ".jsonl"), "a") as f:
        f.write(json.dumps(line) + "\n")
    time.sleep(float(os.environ.get("EXP_FAKE_CONT_SLEEP" if again and os.environ.get("EXP_FAKE_CONT_SLEEP") else "EXP_FAKE_SLEEP", "0")))
    if os.environ.get("EXP_FAKE_STOP_FIRST") == str(stage) and os.environ.get("EXP_FAKE_ATTEMPT") == "0":
        return 0  # ends without its DONE file, like a claude that cut its own background work
    if os.environ.get("EXP_FAKE_NO_DONE") != str(stage):
        open("DONE%d" % stage, "w").close()
    return 0


if __name__ == "__main__":
    if "--fake-agent" in sys.argv[1:2]:
        sys.exit(fake_agent(sys.argv[2:]))
    sys.exit(main())
