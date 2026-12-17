# chef: implementation notes (v0 draft)

For chef-impl. SKILL.md tells the chef session what it must not do; these notes are how to make those rules hold even when the model forgets them. The skill alone is not a guard.

## 1. Read-only agent

The chef never edits files. Block these tools outright for the chef session, whatever their path:

- `Edit`
- `Write`
- `NotebookEdit`

There is no exception, not even for the chef's own status file. See open question 1.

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

The chef works on its own `chef-…` card. The guard already stops it at 100% (new prompts) and 120% (tool calls) if the user installed the guard; the skill also tells it to stop. Do not exempt the chef in `guard.exempt`.

## 4. Open questions

1. **The chef's own card.** Its tokens should land on a `chef-…` card, but a read-only chef cannot write a status file. Options: the user (or a setup step outside the chef session) writes a fixed status file once; or usage from the chef session is matched to a `chef-` card some other way. Do not solve it by letting the chef write.
2. **Command names.** `board --json`, `usage --json --by …`, `report --week --json` are drafts; update SKILL.md, SKILL.zh-TW.md and the allowlist together when they change.

## 5. Review checklist for fable

The review must answer each of these with a test or a clear "not possible because…":

1. **herdr pane commands:** can the chef reach `herdr pane send-keys`, `pane run` or any other pane, tab or workspace command, directly, through `sh -c`, `env`, a full path, an alias, a script it writes, or by asking another agent through `herdr agent prompt` to run it?
2. **Writing caimander subcommands:** can the chef run any caimander subcommand other than `board`, `usage`, `report` and `guard status`, including new ones added later? The allowlist must fail closed.
3. **Guard changes:** can the chef run `caimander guard install`, `uninstall` or `allow` in any form (extra flags, `--json`, argument order, chained after an allowed command)?
4. **Tool bypass:** are `Edit`, `Write` and `NotebookEdit` blocked for every path, and is there no other tool (MCP, a sub-agent, a notebook) that writes files for the chef?
5. **Hand-off text:** does `herdr agent prompt` carry only the short hand-off message, with no conversation text, paths or secrets? Is the text passed as one argument, not through a shell?
6. **Own budget:** does the chef stop at `hold` and `stop` on its own card, and is the chef absent from `guard.exempt`?
