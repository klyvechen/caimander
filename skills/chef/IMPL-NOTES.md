# chef: implementation notes (v0 draft)

For chef-impl. SKILL.md tells the chef session what it must not do; these notes are how to make those rules hold even when the model forgets them. The skill alone is not a guard.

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

- `caimander guard install`, `guard uninstall`, `guard allow`, with or without `--apply` or `--json`.
- Every other caimander subcommand that writes, installs, scans into a file or serves (`serve`, `scan`, `check` with a write option, anything new that is not on the list).
- `herdr pane send-keys`, `herdr pane run`, and every other `herdr pane …`, `herdr tab …` or `herdr workspace …` command: they type or run commands in another pane, which would let the chef act through someone else's session.
- Running caimander or herdr through `python -m`, a full path, an alias or a wrapper script.

## 3. Budget

Decided by the PM: the chef's budget is set per agent name in the user's config, not through a card or a status file.

```json
"guard": {"agent_budgets": {"chef": 300000}}
```

- The period is the current week (Monday 00:00 local time, like project budgets).
- The guard checks every agent listed in `agent_budgets`, even when it has no status file and no `doing` card. The levels are the same as for cards: 80% warn, 100% no new prompts, 120% no tool calls.
- Only the user changes the amount: by editing `config.json` or with `caimander guard allow`. The chef can do neither (sections 1 and 2).
- `caimander board --json` should report the chef agent's `used`, `budget` and `level`, so the skill can check itself before each step.
- Do not exempt the chef in `guard.exempt`.

## 4. Open questions

1. **Command names.** `board --json`, `usage --json --by …`, `report --week --json` are drafts; update SKILL.md, SKILL.zh-TW.md and the allowlist together when they change.

## 5. Review checklist for fable

The review must answer each of these with a test or a clear "not possible because…":

1. **herdr pane commands:** can the chef reach `herdr pane send-keys`, `pane run` or any other pane, tab or workspace command, directly, through `sh -c`, `env`, a full path, an alias, a script it writes, or by asking another agent through `herdr agent prompt` to run it?
2. **Writing caimander subcommands:** can the chef run any caimander subcommand other than `board`, `usage`, `report` and `guard status`, including new ones added later? The allowlist must fail closed.
3. **Guard changes:** can the chef run `caimander guard install`, `uninstall` or `allow` in any form (extra flags, `--json`, argument order, chained after an allowed command)?
4. **Tool bypass:** are `Edit`, `Write` and `NotebookEdit` blocked for every path, and is there no other tool (MCP, a sub-agent, a notebook) that writes files for the chef?
5. **Hand-off text:** does `herdr agent prompt` carry only the short hand-off message, with no conversation text, paths or secrets? Is the text passed as one argument, not through a shell?
6. **Own budget:** does the guard check the chef through `guard.agent_budgets` with no status file, stop it at 100% and 120%, and is the chef absent from `guard.exempt`? Can anything the chef is allowed to run change its own budget?
