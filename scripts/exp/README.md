# Experiment runner

`run-all.sh` runs the team-shapes experiment (`docs/experiments/0001-team-shapes`): three groups, three runs each, three stages each, all with headless `claude -p`. Python 3.9+, standard library only; it needs `git` and a logged-in `claude`.

**Run it only in the isolated experiment account**, never in your own: every run uses `--dangerously-skip-permissions` (no permission prompts), which is acceptable only because that account has a clean `~/.claude` and cannot read your home folder. The runner touches nothing else: its runs folder (`~/runs`), the `STOP` file in the control folder (read) and the account's own `~/.claude/projects` (read, numbers only).

```sh
./run-all.sh                 # --exp defaults to the exp/ folder next to this script
./run-all.sh --dry-run       # no claude: a fake agent walks the whole flow (use it first)
touch <control folder>/STOP   # stop everything (default control folder: the shared one named in --help): running runs are killed, no new one starts
```

The experiment folder (`--exp`, default the `exp/` folder next to the script; in the repository `docs/experiments/0001-team-shapes/`) holds `STAGE1.md`, `STAGE2.md`, `STAGE3.md`, `harness.py` and `public_tests.py`, and optionally `roles/<name>.md` (the fixed text of a role: `pm`, `uiux`, `dev`, `qa`, `reviewer`; without a file a short default is used). A run folder `~/runs/<group>-<n>/` starts with `STAGE1.md`, `harness.py` and `public_tests.py` only, `git init` with the author `exp@users.noreply.github.com`. The prompt is the method's own sentence (`PROMPTS` in `exp_runner.py`), the same for every group; role texts go in the system prompt (`--append-system-prompt`) and the agent definitions (`--agents`), never in the prompt. When `DONE1` appears the runner commits and tags `stage1`, copies `STAGE2.md` in and resumes the same session with the second sentence, the same for `STAGE3.md`; the third `DONE3` ends the run.

| Group | Main session | Sub-agents |
|---|---|---|
| A | claude-opus-5-5 | none (the Agent tool is switched off) |
| B | claude-sonnet-5-5 (dev) | qa (sonnet) |
| C | claude-opus-5-5 (pm, writes no code) | uiux (opus), dev (sonnet), qa (sonnet), reviewer (fable) |

Limits per run: 50 million tokens (input + output + cache write, counted from the run's own transcripts once a minute; cache reads are not counted) ends it as `CAPPED`; 6 hours ends it as `WALL_LIMIT`. The first batch is one run of each group; the second batch (the other six) starts only when all three of the first ended without a harness error. Results: `~/runs/<group>-<n>.run.json` (group, number, models, start and end, tokens, end reason, and per stage the time it was sent, the time of its `DONE` and the token total) and `~/runs/summary.json`. No transcript text is read or kept. Exit code 0 all done, 2 a harness error or missing input, 3 stopped by `STOP`.

## Low memory: slots, gate, second batch alone

- `--max-parallel N`: at most N runs at the same time, the first batch included (0 = no limit).
- Before every new run it reads free swap (`sysctl -n vm.swapusage`) and the memory pressure level
  (`kern.memorystatus_vm_pressure_level`: normal / warn / critical). Free swap below `--swap-min` (300 MB) or a level other than
  normal holds the start back and checks again every `--gate-interval` (120 s). Runs that are going are never stopped.
  Each hold is one line on stdout and one entry in `summary.json` under `_waits` (time, run, free swap in MB, level; no other text).
  `--start-gap` (10 s) is the pause after each start. Where the values cannot be read (not macOS) nothing is held back.
- A file `STOP-<run name>` (for example `STOP-C-2`) in the control folder stops only that run (STOPPED); the others go on. `STOP` still stops everything.
- `--first-run K` numbers the runs from K (`A-K` to `A-<runs-per-group>`); with `--only-runs` all of them are one batch, so the
  second batch can start alone: `run-all.sh --first-run 2 --only-runs`. An existing `summary.json` is kept and added to. An empty
  run folder left by an earlier failed start is reused; a folder with files in it is still refused.
