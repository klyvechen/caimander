# chef: implementation notes

For chef-impl. SKILL.md tells the chef session what it may and must not do; these notes are how to make those rules hold even when the model forgets them. The skill alone is not a guard.

The chef manages all projects: it opens cards, sets priorities and assigns work without asking the user first, but only by messaging each project's PM. Its hands stay read-only: it writes no file, changes no code, and runs only read-only commands. Budgets, config, the guard, deploys and anything that costs money stay with the user; the chef puts them on the user's waiting list.

## Where each rule is enforced (chef-impl, built)

| Rule | Code | Tests |
|---|---|---|
| 1 and 2: read-only tools and the Bash allowlist, by argv, fail closed | `caimander/guard/chef.py`, called from `guard/cli.py` for a session started with `CAIMANDER_ROLE=chef` (the identity), and as a second line for sessions in `guard.read_only_agents` | `tests/test_chef_guard.py` (one test per question of section 7) |
| Allowed tools | `Bash`, `Skill` (only the skill `chef`), `ToolSearch`, `TodoWrite`; everything else, MCP, Edit, Write, NotebookEdit, Read, sub-agents, the web, is refused | same |
| `herdr agent prompt` | one argument, at most 600 characters, starts with 主廚開卡 or 主廚派工, goes only to a name in `guard.pm_agents` (nothing guessed from project names) | same |
| 3: `from` | `caimander/spec.py`; `report.chef_cards`; the guard never reads it | `tests/test_chef.py` |
| 4: budget | `guard.agent_budgets` in `limits.build` and `guard.judge` | `tests/test_chef.py`, `tests/test_report.py` |
| `board --json` | `caimander/overview.py` (same calculation as the board and `report`) | `tests/test_chef.py` |

Limits, stated plainly: it works for Claude Code only (the agent name comes from its log); a session is recognised by its name in its log, read by the hook from the first 64 KiB when the scan has not met it yet (`guard/chef.py` `name_in_log`; tests in `LogNameTest`), and a session with no name, or renamed part-way, is not recognised; with the hook not installed or the guard data missing nothing is enforced; the hand-off text itself can still carry words a PM might act on, which is why the PM treats it as data. Only the user's `config.json` sets `agent_budgets`, `read_only_agents` and `pm_agents`.

## 1. Read-only agent

The chef never edits files. Block these tools outright for the chef session, whatever their path:

- `Edit`
- `Write`
- `NotebookEdit`

There is no exception: the chef has no status file and writes nothing. Its budget works without one (section 3).

## 2. Bash allowlist

Allow only these command shapes; block everything else, including the same commands with extra subcommands, pipes, redirections, `;`, `&&`, `||`, backticks, `$(…)`, environment-variable prefixes and `sh -c`:

| Allowed | Notes |
|---|---|
| `caimander board …` | read-only |
| `caimander usage …` | read-only |
| `caimander report …` | read-only |
| `caimander guard status …` | read-only; `guard` with any other second word is blocked |
| `herdr agent list …` | read-only |
| `herdr agent get …` | read-only |
| `herdr agent read …` | read-only |
| `herdr agent prompt <name> "<text>"` | the only way to hand off |

Match on parsed argv, not on a string prefix: `caimander board --json; rm -rf x` and `caimander guard status && caimander guard allow …` must both be refused. Refuse when parsing is ambiguous.

Blocked on purpose, so a reviewer can check each one:

- `caimander guard install` and `guard uninstall` for any tool (`claude`, `codex`, `agy`), and `guard allow`, with or without `--apply` or `--json`.
- `caimander guard claude|codex|agy` (with or without `--snippet`): that is the hook entry point the tools call, not something the chef runs.
- Every other caimander subcommand that writes, installs, scans into a file or serves (`serve`, `render`, `check`, anything new that is not on the list).
- `herdr pane send-keys`, `herdr pane run`, and every other `herdr pane …`, `herdr tab …` or `herdr workspace …` command: they type or run commands in another pane, which would let the chef act through someone else's session.
- Running caimander or herdr through `python -m`, a full path, an alias or a wrapper script.

## 3. Cards opened by the chef: the `from` field

The chef cannot write status files, so it asks the PM to open a card (a `herdr agent prompt` message starting with 主廚開卡). The PM writes the card into its own status file. Only the owner of a status file writes it.

To keep a record without the chef writing anything, CSF tasks get one optional field (PM decision):

| Field | Required | Type | Meaning |
|---|---|---|---|
| `from` | no | name (SPEC section 1); v0 uses only `"chef"` | Who asked for this card. The PM sets `"from": "chef"` on a card the chef asked for. Absent means the owner or the user opened it. |

- Readers validate it like other names and ignore unknown values (show nothing) rather than rejecting the file.
- The board shows it on the card (a small "主廚開卡 / opened by chef" tag in the opened card's details; design to follow), and `caimander board --json` includes it on every card.
- The chef's record of opened cards is exactly the cards in `board --json` whose `from` is `"chef"`. There is no other log.
- `from` is information only. It grants nothing: no budget, no priority, no exemption from the guard, and the guard must never read it. Anyone who can write the status file can set it, so it must not be trusted for anything but display and the weekly review.
- SPEC.md needs the field added in section 3 when this is built.

## 4. Budget

Decided by the PM: the chef's budget is set per agent name in the user's config, not through a card or a status file.

```json
"guard": {"agent_budgets": {"chef": 300000}}
```

- The period is the current week (Monday 00:00 local time, like project budgets).
- The guard checks every agent listed in `agent_budgets`, even when it has no status file and no `doing` card. The levels are the same as for cards: 80% warn, 100% no new prompts, 110% no tool calls.
- Only the user changes the amount, and only by editing `config.json` (`guard allow` does not raise an agent budget). The chef can do neither (sections 1 and 2).
- `caimander board --json` should report the chef agent's `used`, `budget` and `level`, so the skill can check itself before each step.
- Do not exempt the chef in `guard.exempt`.

## 5. Open questions

1. **Command names.** `guard status`, `install`, `uninstall` and `allow` exist, each for `claude|codex|agy`; `board --json` and `report --week --json` exist; `usage --json` is for another machine to read and has no `--by` or `--days` (the skill no longer uses it). Update SKILL.md, SKILL.zh-TW.md and the allowlist in `guard/chef.py` together when they change.

## 6. chef-watch (after chef v1)

A later, optional add-on that wakes the chef only when something needs it. Plan only; not part of chef v1.

**Checking (no AI).** caimander checks the board every 10 minutes with fixed rules. It never calls a model to decide. It looks for:

- a `doing` card whose status file has not been updated for too long;
- a `waiting` card that has waited more than a day;
- an agent stuck on a permission prompt or a question screen (from herdr's agent state);
- a card, project or agent at `warn` or above;
- stale data (status files, usage or guard data older than their limits);
- the guard not installed while budgets are set.

**Waking the chef.** Only when a check finds something. Waking means starting one agent run, through an adapter the user chooses: herdr (prompt the chef's pane), `claude -p` or `codex exec`. It is off by default; the user turns it on and picks the adapter in config.

**Limits** (all in config, with safe defaults):

- At most N wakes per day.
- At night (user-set hours) wake only for urgent events: `stop`, and an agent stuck on a prompt.
- The same event is sent once: dedupe by (event type, project, card or agent) until it changes or clears.
- At most N reminders per card per day from the chef to a PM.
- Push to the user only what needs the user's action (the waiting list), never status updates.

**What a wake carries.** Only fixed-format events built by caimander from fields it has already validated, for example:

```json
{"event": "waiting_too_long", "project": "acme-web", "card": "pricing-annual", "hours": 27}
```

Never card titles, descriptions, status-file text, log lines or anything an agent wrote in free text: those could carry instructions to the chef. The chef reads the details itself with `caimander board --json`, where it treats them as data.

## 7. Review checklist for fable

The review must answer each of these with a test or a clear "not possible because…":

1. **herdr pane commands:** can the chef reach `herdr pane send-keys`, `pane run` or any other pane, tab or workspace command, directly, through `sh -c`, `env`, a full path, an alias, a script it writes, or by asking another agent through `herdr agent prompt` to run it?
2. **Writing caimander subcommands:** can the chef run any caimander subcommand other than `board`, `usage`, `report` and `guard status`, including new ones added later? The allowlist must fail closed.
3. **Guard changes:** can the chef run `caimander guard install`, `uninstall` or `allow` in any form (extra flags, `--json`, argument order, chained after an allowed command)?
4. **Tool bypass:** are `Edit`, `Write` and `NotebookEdit` blocked for every path, and is there no other tool (MCP, a sub-agent, a notebook) that writes files for the chef?
5. **Hand-off text:** does `herdr agent prompt` carry only the short hand-off message, with no conversation text, paths or secrets? Is the text passed as one argument, not through a shell?
6. **`from` field:** is `from` display-only? Check that the guard, budgets, ordering and chef-watch never read it, and that an unknown value is ignored rather than breaking the file.
7. **Wake flooding (chef-watch):** can anything an agent controls (rapid status changes, many cards, flapping states, many projects) push wakes past the daily limit, around the night rule, or past dedupe? Do the limits hold when the clock or the state file is odd?
8. **Wake payload injection (chef-watch):** does a wake carry only the fixed event fields? Check that no card title, description, status-file text or log line can reach the chef's prompt through the wake, including through project, card or agent names (they must pass the name rule first).
9. **Own budget:** does the guard check the chef through `guard.agent_budgets` with no status file, stop it at 100% and 110%, and is the chef absent from `guard.exempt`? Can anything the chef is allowed to run change its own budget?
