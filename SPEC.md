# Caimander Status Format (CSF) v0

Status: draft for v0. This document is normative. The key words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.

CSF is a small JSON file in which an AI agent (or a person) records what it is working on. Any tool can write it; caimander reads it and shows it on a board. One agent writes one file.

## 1. Where the file lives

- Path: `<status dir>/<agent>.json`. The default status dir is `~/.caimander/status/`. Readers MAY be configured to read other directories.
- `<agent>` MUST match `^[a-z0-9][a-z0-9._-]{0,63}$` and MUST equal the `agent` field inside the file.
- Encoding: UTF-8, no byte order mark.
- Size: at most 131072 bytes (128 KiB). Writers SHOULD write non-ASCII characters directly rather than as `\u` escapes (for example `ensure_ascii=False` in Python); escaped CJK text takes about twice the space.
- Writers MUST write atomically: write a temporary file in the same directory, then rename it over the target.
- Each machine writes only its own local files. A file never names the machine it is on; the reader's configuration does.

## 2. Example

```json
{
  "csf": 0,
  "agent": "demo-pm",
  "project": "acme-web",
  "updated": "2026-12-11T22:30:00+08:00",
  "state": "working",
  "tasks": [
    {"id": "login-page", "title": "Redesign the login page", "status": "doing"},
    {"id": "pricing", "title": "Change the pricing tiers?", "status": "waiting",
     "desc": "Two options are ready: keep three tiers, or drop the middle one. Needs your pick."}
  ]
}
```

## 3. Fields

The top level MUST be a JSON object.

| Field | Required | Type and limits | Meaning |
|---|---|---|---|
| `csf` | yes | integer | Major version of this format. For v0 it is `0`. |
| `agent` | yes | name (see 1) | The agent that writes this file. |
| `project` | yes | name (see 1) | The project the agent works on. The board groups agents by project. |
| `updated` | yes | string, ISO 8601 date-time **with** a UTC offset or `Z` | When the file was last written. |
| `state` | no | `working`, `idle`, `blocked`, `done` | The agent's own view of its state. An external source (for example a terminal multiplexer) wins over it. |
| `tasks` | yes | array, at most 50 items | May be empty. |

Each item of `tasks` MUST be an object:

| Field | Required | Type and limits | Meaning |
|---|---|---|---|
| `id` | no (SHOULD) | name (see 1), unique within the project | A stable key for the task or feature. Token usage is matched to features by this id (see 7). |
| `title` | yes | string, 1 to 80 characters, no control characters | What the task is. Boards show about 38 columns until the card is opened (a CJK or other wide character counts as two, so about 19 of them), so put the point first. |
| `desc` | no | string, at most 200 characters; no control characters except line feed | A short description: what this is, and what the user must decide. Readers show line feeds as spaces. |
| `status` | yes | `todo`, `doing`, `waiting`, `done` | See 4. |
| `shots` | no | array of at most 3 file names | Screenshots for this task (see 10). Names only, never paths or URLs. |
| `ai` | no | string, 1 to 64 characters of `a-z A-Z 0-9 . _ : / -` | The tool or model suggested for this task, such as `claude-sonnet-5-5`. A hint for people and the usage guard (section 11); it never selects anything by itself. |
| `budget` | no | integer, 1 to 10000000000 | Tokens this task may use (the last 7 days, as the board counts them). Used by the usage guard (section 11). |
| `from` | no | string; v0 knows only `"chef"` | Who asked for this task: `"chef"` on a card the chef role asked a PM to open. Absent means its owner or the user opened it. A reader MUST ignore any other value (show nothing) and MUST NOT reject the file for it. It is information only: it grants no budget, no priority and no exemption, and the usage guard never reads it. Anyone who can write the file can set it, so use it for display and the weekly review only. |

Characters are counted as Unicode code points. Control characters are U+0000 to U+001F and U+007F to U+009F. These invisible or direction-changing characters are also forbidden in `title` and `desc`: U+061C, U+200B to U+200F, U+2028, U+2029, U+202A to U+202E, U+2060 to U+2064, U+2066 to U+2069, and U+FEFF. Unpaired surrogates are invalid.

## 4. Status values

- `todo`: planned, not started.
- `doing`: being worked on now. An agent SHOULD have at most one `doing` task at a time; token usage is easier to match that way.
- `waiting`: blocked on a decision that **only the user** can make. Do not use it for waiting on another agent, on CI, or on time; those stay `doing` or `todo`. Boards make `waiting` the most visible state, so overusing it hides the real requests.
- `done`: finished. Writers MAY drop old `done` tasks; boards show only the latest few.

## 5. Versions and extensions

- `csf` changes only on an incompatible change. A reader that does not support the file's major version MUST report "unsupported version" and show nothing else from the file.
- Within one major version, new fields are optional. Readers MUST ignore fields they do not know.
- Custom fields MUST start with `x-`, for example `"x-eta": "12-15"`. Future standard fields will never start with `x-`. Boards do not show `x-` fields.
- `status` and `state` are closed sets. An unknown value makes the file invalid; it is never guessed.
- Legacy input: a file without `csf` is read as legacy if it is either `{updated, tasks: [{title, status}]}` or `{updated, done: [str], doing: [str], waiting_user: [str]}` (mapped to `done`, `doing`, `waiting`). New writers MUST NOT produce legacy files. For legacy files only, an `updated` without a UTC offset is read as the reader's local time, the file's `agent` and `project` are taken from its file name, and over-long titles or control characters are cleaned up rather than rejected. `caimander check` reports a legacy file as an error, so writers learn to upgrade; the board still shows it.

## 6. Security rules

Writers:

- MUST NOT put secrets in the file: keys, tokens, passwords, private links, personal contact details.
- MUST NOT paste conversation text, raw error output or customer data into `title` or `desc`. Write what the task is and what the user must decide, in your own short words.

Readers:

- MUST open the file without following symbolic links and without blocking (`O_NOFOLLOW | O_NONBLOCK`), and MUST read only regular files.
- MUST reject files over the size limit, invalid UTF-8, a byte order mark, duplicate keys, `NaN` or `Infinity`, and nesting deeper than 8 levels.
- MUST reject an `updated` time without a UTC offset, or one more than 5 minutes in the future. A file not updated for 2 hours SHOULD be shown as stale.
- On any error MUST show only the kind of error (for example "format error" or "unsupported version") and MUST NOT show any text from the file.
- MUST mask token-like strings, then truncate, then HTML-escape every string before showing it. Escaping last keeps truncation from cutting an HTML entity in half.
- MUST NOT use any value from the file as a URL. Project links (repository, test and live sites) come only from the reader's own configuration. A reader MAY put a `project` or `agent` value into a path of its own URLs only after the value has passed the name rule in section 1 and matches a project or agent the reader has itself loaded.

## 7. Matching token usage to tasks

This section is informative. caimander counts tokens from the tools' own local logs (numbers only) and assigns them to a task in this order:

1. The git branch contains a task `id` (for example `feat/login-page` matches `login-page`).
2. Otherwise, if the agent had exactly one `doing` task at that time, that task.
3. Otherwise, the commit that closes this stretch of work: the first commit by this agent made at or after that moment, if it is less than 24 hours later and its message starts with `[<id>]`. The agent is named in a git trailer, `Agent: <agent>`. caimander reads only the commit time, that `[<id>]` and the trailer, from the git repositories under the project's configured paths; it never reads a diff and keeps nothing else of a commit. A commit without an `[<id>]` still ends a stretch (its tokens stay unclassified); a commit without an `Agent` trailer ends nothing.
4. Otherwise, "unclassified".

So: give every task an `id`, name branches after it, keep one `doing` task at a time, and end each commit message with `Agent: <your agent name>` after a first line like `[login-page] Add the form`.

### 7.1 Skill uses per task

Also informative. For the tools whose logs caimander reads (Claude Code first), it counts how many times each task used each skill. Only the skill's name and the time are read; no other text of the line is kept, and no tokens are counted for it.

- A call of the `Skill` tool counts once per call (its `input.skill`).
- A command the user typed, `<command-name>/name</command-name>`, counts once per message. Only a message that begins with `<command-name>` or `<command-message>` (after any white space) is one; a pasted log or a summary that quotes the tag is not. The tool's own commands (`/clear`, `/compact` and the like) are not skills and are left out.
- A name is 1 to 64 characters of `a-z A-Z 0-9 . _ : -`; anything else is ignored.
- A use goes to a task by the same rules as tokens (section 7). The last 7 days are shown per task, and a shown name goes through the same masking as every other string.
- Reading the same line again never counts it twice.

## 8. Checking a file

```
caimander check <file>
```

Exit code 0 means the file is valid. Otherwise it prints which field is wrong and why, without echoing the content.

## 9. Token usage records

caimander reads token counts directly from the local logs of tools it supports (see section 7). An agent whose tool it cannot read, or a program that calls a model provider's API itself, reports its usage with this file instead.

### 9.1 File

- Path: `<status dir>/<agent>.usage.<YYYY-MM>.jsonl`, one file per agent per calendar month (local time). `<agent>` follows the name rule in section 1.
- JSON Lines: one JSON object per line, UTF-8, no byte order mark. Writers only append; they never rewrite earlier lines.
- Size: at most 4 MiB per file. A reader reads only the first 4 MiB, ignores the rest and shows the file as truncated. Writers SHOULD stay under the limit by summing responses per task, model and minute.
- One line per API response, or one line summing several responses of the same model, task and minute.

### 9.2 Line

```json
{"csf": 0, "ts": "2026-12-11T22:31:05+08:00", "provider": "anthropic", "model": "claude-sonnet-5-5", "task": "login-page", "input": 1200, "output": 340, "cache_write": 0, "cache_read": 5100, "req": "req_0123abcd"}
```

| Field | Required | Type and limits | Meaning |
|---|---|---|---|
| `csf` | yes | integer `0` | Format version. |
| `ts` | yes | ISO 8601 date-time with a UTC offset | When the response arrived. |
| `provider` | yes | name (section 1), for example `anthropic`, `openai`, `google` | Who served the request. |
| `model` | yes | string, 1 to 64 characters of `[A-Za-z0-9._:/-]` | The model id the provider returned. |
| `task` | no (SHOULD) | name (section 1) | The `id` of the task this usage belongs to (section 3). Without it, caimander uses the rules in section 7. |
| `input` | yes | integer, 0 to 10^9 | Uncached input tokens. |
| `output` | yes | integer, 0 to 10^9 | Output tokens, including reasoning or thinking tokens. |
| `cache_write` | no | integer, 0 to 10^9, default 0 | Input tokens written to the prompt cache. |
| `cache_read` | no | integer, 0 to 10^9, default 0 | Input tokens read from the prompt cache. |
| `req` | no | string, 1 to 128 characters of `[A-Za-z0-9._:-]` | The provider's request or message id. Readers drop repeated `req` values, so retries are not counted twice. |

Unknown fields are ignored; custom fields start with `x-`, as in section 5.

### 9.3 Mapping from provider API responses

Copy the numbers from the usage object the API returns. Do not estimate them. A missing field counts as 0; a result below 0 is an error and is not written.

| CSF field | Anthropic Messages API (`usage`) | OpenAI Responses API (`usage`) | OpenAI Chat Completions (`usage`) | Google Gemini API (`usageMetadata`) |
|---|---|---|---|---|
| `input` | `input_tokens` | `input_tokens` − `input_tokens_details.cached_tokens` − `input_tokens_details.cache_write_tokens` | `prompt_tokens` − `prompt_tokens_details.cached_tokens` − `prompt_tokens_details.cache_write_tokens` | `promptTokenCount` − `cachedContentTokenCount` + `toolUsePromptTokenCount` |
| `output` | `output_tokens` | `output_tokens` | `completion_tokens` | `candidatesTokenCount` + `thoughtsTokenCount` |
| `cache_write` | `cache_creation_input_tokens` | `input_tokens_details.cache_write_tokens` | `prompt_tokens_details.cache_write_tokens` | 0 |
| `cache_read` | `cache_read_input_tokens` | `input_tokens_details.cached_tokens` | `prompt_tokens_details.cached_tokens` | `cachedContentTokenCount` |
| `req` | message `id` | response `id` | completion `id` | `responseId` |

Notes:

- **Anthropic, `usage.iterations`:** when it is present (for example with compaction or an advisor), the top-level counts do not include every iteration. Write one line per model found in `iterations`, summing that model's iterations, and give each line its own `req` by appending `:<n>` to the message id, so the lines are not dropped as duplicates.
- **OpenAI Chat Completions:** that `prompt_tokens` includes `cache_write_tokens` is inferred from the Responses API, not stated word for word. Implementations SHOULD confirm it against one real response.
- **Streaming:** write each response once, using the final usage. Anthropic `message_delta` usage is cumulative, so adding every event counts it twice. OpenAI Chat streams report usage only with `stream_options.include_usage`.
- `cache_write` does not tell apart cache lifetimes that are priced differently (for example 5 minutes or 1 hour). v0 accepts this; it affects only cost estimates.
- For other providers, map the same four quantities. If the provider does not separate cached input, put all input in `input`.

### 9.4 Rules

- A line holds numbers and ids only. It MUST NOT contain prompts, responses, tool output, API keys, or any other text from the conversation.
- Never write an API key, account id or billing detail to this file.
- If caimander already reads an agent's tool logs (section 7), that agent MUST NOT also write usage records; the same tokens would be counted twice. caimander ignores usage files from agents whose logs it reads.
- Readers validate each line on its own. An invalid line is skipped and counted, and the board shows only the number of invalid lines, never their content. Lines with `ts` more than 5 minutes in the future are invalid.

## 10. Screenshots

A task MAY list up to 3 screenshots in `shots`. Readers show them only when the user has turned images on in the reader's own configuration; they are off by default.

### 10.1 Files

- A task with screenshots MUST have an `id`.
- Files live next to the status file: `<status dir>/<agent>.assets/<task id>/<name>`.
- `<name>` MUST match `^[a-z0-9][a-z0-9._-]{0,63}\.(png|jpg|jpeg)$`. `shots` holds these names only.
- Format: PNG or JPEG. Readers MUST check the file's leading bytes and reject anything else, whatever its extension says.
- Size: readers enforce a per-file limit. The default is 512000 bytes (500 KB); the user MAY change it in the reader's configuration, up to 10485760 bytes (10 MB). Writers keep to 500 KB unless their instructions name a larger limit, and SHOULD scale screenshots to at most 1600 pixels wide and use JPEG for busy screens.
- Readers open these files with the same rules as status files (no symbolic links, regular files only, size checked before reading).

### 10.2 Rules

- Images cannot be masked the way text is. Before saving a screenshot, writers MUST make sure it shows no keys, tokens, passwords, personal data or customer data, and SHOULD capture only the part of the screen the task is about.
- Readers MUST strip metadata before serving an image: for PNG, keep only `IHDR`, `PLTE`, `IDAT`, `tRNS`, `gAMA`, `sRGB` and `cHRM` and write an empty `IEND` (an `iCCP` profile name is free text, so it is dropped); for JPEG, drop `APP1` to `APP15`, `JPG0` to `JPG13` (0xF0 to 0xFD) and `COM` segments, and keep only the JFIF header of `APP0`.
- A link to an image MAY carry a `#fragment` (for example `#shot-<task id>-<n>`); the fragment never reaches the server.
- Readers serve images only under their own private link, with the same token, headers and rate limits as the board, and with a fixed `Content-Type`.
- A missing or invalid screenshot hides only that image; it never makes the status file invalid.

## 11. Usage guard (informative)

Within CSF v0, `ai` and `budget` are optional task fields (section 3). A file without them is read exactly as before, and a reader that does not know them ignores them (section 5). A present but wrong value (a `budget` that is not a whole number from 1 to 10000000000, an `ai` outside the pattern) makes the file invalid, like any other field; the message names the field and never repeats the value.

caimander can turn budgets into a guard for the tools' hooks. It is off unless the user's config says `guard.enabled`.

- Each scan writes a limits file (kept between scans: a known agent keeps its project, doing tasks and sessions when its status file goes missing or is broken, the user's `agents` mapping wins over the file, a known agent whose status file stays gone for 7 days is let go, and the used tokens of this week are kept as the higher of this scan's and the last, also in the ledger) (mode 0600, replaced atomically) with, per task and project, the tokens used, the budget and the time it was made; and per agent, the ids of its `doing` tasks. It holds ids, counts and times only, no text of any task and no path.
- The guard is a reminder and a guard against slips. The project's budget is the real limit; a task's budget is a reminder, because a new task starts at zero. A task's budget that can stop anything is the first `routing` entry's (in the user's config) whose `prefix` starts the task's `id`. The task's own `budget` is written by the agent it limits, so it never stops anything: it warns, and boards mark it as the agent's own. The suggested `ai` is the task's own, else the routing one. A project's budget is its weekly budget from the config.
- Percent of the budget used: 80 warns, 100 refuses a new prompt and tells the model, on each tool call that still goes through, to wrap up (save, commit, update progress), 110 also refuses tool calls (the user may change these). A missing or zero budget means no limit. Of the task and its project, the worse result counts.
- An agent that has a status file is always held to its project's budget, whatever it writes in the file (no `doing` task, two, or a broken file change nothing). Its task's budget counts only while exactly one task is `doing`. A session with no status file (the user's own conversation) and an agent the user lists as exempt are never stopped.
- Limits data older than `guard.max_age` (10 minutes by default), missing or unreadable lets everything through. The board then says the guard data is out of date.
- Budget is added by editing the config, or by `caimander guard allow <project>/<task> --tokens N` in a terminal, which writes a separate override file the guard also reads. Budgets are counted per week, so an added amount is valid only for the week it was added in: from Monday 00:00 local time it no longer counts (`guard allow` again to add more). `guard install`, `uninstall` and `allow` check for a terminal, and the guard refuses a tool call whose command or file path runs them or touches the limits, override or config file. These are speed bumps against slips, not protection against an agent that means to get round them: the agent and the guard run as the same user.
- The limits file also lists `paths` (the device and inode numbers of the config's project directories, mapped to the project; no path), for tools whose sessions have no status file (Codex): such a session is held to the project budget of the deepest of those folders that contains its working directory (compared as folders, so symlinks, case and `//` do not matter), with no card budget, and is not limited when none does or the directory cannot be read. The scan also lists the git worktrees of the repositories at or directly under each project directory (from `<repo>/.git/worktrees/*`, only where the administrative folder's `gitdir` and `commondir` and the worktree's own `.git` file all agree with each other; a top directory that is the home directory or lies above a project directory is refused; at most 100 for a project, and a cut is counted in the limits file as `worktrees_truncated`, said in the board's notes, and given as `quality.worktrees_truncated` (a number) by `report --week --json` and `board --json`; the repository at the home directory itself is skipped) and writes their device and inode numbers into `paths` as that project, unless the worktree lies inside a project directory (the folder it lies in decides, as for any folder); the hook reads no `.git` file. What this does not cover: a worktree made after the last scan is unknown to the hook until the next one (a known agent is still held by its agent-to-project mapping; only an unknown agent started in the new worktree is let through for that time), a repository more than one level below the project directory, a repository whose `.git` is a file, a worktree whose administrative folder was pruned, and a folder that is above no project and is not the home directory (it has no owner): whoever can write a `.git` file there and an administrative entry in a project's repository can have that one folder taken as the project's, and only that folder. Whether a top directory is the home directory or above a project directory is decided by device and inode, so the case and the Unicode form of the path in a `gitdir` file do not matter. A tool is exempted as `tool:<name>` in `guard.exempt`; a plain name is an agent. A path is never printed by a hook. Antigravity CLI (`agy`) is the second tool held this way: its hook reads camelCase JSON (`hookEventName`, `conversationId`, `cwd`, `toolCall`), always exits 0 (agy lets a hook through on any failure), refuses a tool call with `{"decision":"deny"}`, and at `PreInvocation` stops the model with `terminationBehavior: "terminate"` (110%) or injects a wrap-up system message (100%). Its entries live in `~/.gemini/config/hooks.json` under the group `caimander-guard`.
- `guard.agent_budgets` (`{"chef": 300000}`: agent name to weekly tokens) limits an agent by its name, with or without a status file, with the same levels as a project. The limits file lists them in `agent_budgets` ({name: {used, budget}}, `used` being that name's counted tokens this week on all machines, never lower than earlier in the same week) and the sessions of those agents in `sessions`. Only the user's config sets it: the agent cannot add itself or change its amount, and an agent in `agent_budgets` or `read_only_agents` may not also be in `exempt` (the config is then refused). It works for a tool whose log names the agent (Claude Code); a Codex or agy session has no agent name and is held to its project's budget only. A session the limits file does not know yet (the scan has not met it) is recognised by the hook itself: it reads the first 64 KiB of the session's own log (`transcript_path` of the hook input; an absolute path below `~/.claude/projects`, a regular file, no link on the way below that folder) for the `agent-name` line (else the custom title) of that session id with a plain name, and takes the name only when it is one the user limits. What stays open: a session with no name in its log is not recognised; a session renamed to the limited name part-way is not limited before the rename (or when the name comes later than the first 64 KiB); and with the hook not installed, the guard off or the limits file missing nothing is enforced. `guard allow` does not raise an agent budget; edit the config.
- A read-only agent (the chef) is a session started with the environment variable `CAIMANDER_ROLE=chef` (the only role value), or, as a second line, a session whose agent name is in `guard.read_only_agents` (`["chef"]`). The variable is inherited by the hook from the tool and cannot be changed by the agent; with it the hook applies the rules below whatever the limits file says (missing, off, old, or not naming the session), counts the budget `agent_budgets.chef` for it, and refuses what it cannot read. The name route needs the limits file (`read_only`, and `sessions` from the scan) or, for a session the scan has not met yet, the first 64 KiB of the session's log; it does not hold for a session with no name, one renamed part-way, the hook not installed, or the guard off. The hook refuses every tool call of such a session except `Skill` with the skill `chef` only, `ToolSearch`, `TodoWrite`, and `Bash` with exactly `caimander board --json [--no-text]`, `caimander usage --json`, `caimander report --week --json`, `caimander guard status [--json]`, `herdr agent list`, `herdr agent get <name>`, `herdr agent read <name>` with only `--source` (`visible|recent|recent-unwrapped|detection`), `--lines` (digits), `--format` (`text|ansi`) and `--ansi`, each once, and `herdr agent prompt <agent in pm_agents> "<text>"` where the text is one argument of at most 600 characters starting with 主廚開卡 or 主廚派工. `chef_pms` in the limits file is exactly `guard.pm_agents` (config only; nothing is guessed from project names or status files). Any shell syntax (chaining, redirection, substitution, globbing, escapes, `^`, line breaks, `$` or a backtick even inside quotes) refuses the command. Input too big (over 1 MiB), too broken to read, or with a key twice in any object is refused. If `CAIMANDER_ROLE` is set to any other value (`Chef`, `chef `, an empty string, `dev`), every tool call is refused with a fixed message that does not repeat the value: a variable that is set is never taken as unset. The refusal does not repeat the command. It is a guard against slips and against text an agent was shown, not against the user.
- When the guard is turned off in the config, the next scan replaces the limits file with `{"version":1,"enabled":false,"generated":T}`, and a hook that reads `enabled: false` lets everything through at once.
- A guard hook exits with code 2 only when it cannot check a session it knows is limited; input over 1 MiB is judged on the session's budget alone. Data older than `max_age` (a missing file included) lets everything through; a reader of the file should show that the guard has stopped. A guard hook only answers allow (by saying nothing), warn or deny. It never answers "allow" in a way that could override another hook. A refusal names the task, the percentage and how the user can add budget, and nothing from the conversation.

## 12. Weekly report and quota pools (informative)

- `caimander report --week --json` prints one JSON object (`version` 1) for the current week (Monday 00:00 to the next Monday, local time) and exits 0; on an error it prints nothing to stdout and one line to stderr and exits 1. It scans like `usage --json` does: it reads the logs and the other machines' sums, and writes the usage ledger, `usage.json` and the cache of remote machines (the same each time it runs). It does not write the guard's limits file. If it cannot make the report it prints one fixed line to stderr and exits 1.
- Rows of a remote machine dated tomorrow (local time) are counted in this week, so a clock one day apart does not lose them.
- Counted tokens are input + output + cache write; cache read is listed apart (`totals.cache_read`) and not counted.
- Fields: `week` {start, end, today}, `totals` {used, cache_read, last_week, prev_week}, `by_kind` [{kind, used, cards}], `by_model` [{model, used}], `by_kind_model` [{kind, model, used, cards}], `projects` [{name, used, budget, level, over_day, days}], `unassigned` {used, share}, `chef_cards` {cards, finished, used}: the cards whose `from` is `"chef"` (section 3), how many of them are `done`, and the tokens counted on them this week, `pools`, `quality` {stale, unreadable_projects, invalid_lines, truncated_files, notes_count}.
- The kind of a card is the prefix of the first `routing` entry (the user's config) its id starts with, without a trailing `-`, else `other`; nothing is taken from the card id itself, since an agent writes it. Usage on no card is `unassigned`. A model is shown by its name only when it starts with a prefix of one of the pools or of a well-known family (`claude-`, `gpt-`, `codex`, `gemini-`, `o1` to `o9`) and every part after it (split at `-` and `.`) is a number of up to 8 digits or one of a fixed list of words (`opus sonnet haiku fable mini nano pro flash lite codex latest preview max high low turbo auto review sol astra neon`), at most 8 parts; else `other`. `by_kind`, `by_model`, `by_kind_model` and `projects` hold at most 50 entries each: the rest is added up in an `other` entry, so the sums stay.
- `level` is `none` (no budget), `ok`, `warn`, `hold` or `stop` by the guard's percentages (80, 100, 110 by default), and `stale` for a project whose logs cannot be read.
- Only numbers, ids that passed the name rules, dates and model names are printed: no agent name, title, description, log text or path.
- A pool (config `pools`) is the user's own estimate of a real weekly allowance at one provider or account: `{name, budget, measured, used, level, remaining, per_day_avg, over_day, projected_end, committed, over_committed, by_project} (`by_project` is a list of {project, used}, the most used first)`. A model belongs to the first pool one of whose prefixes it starts with. Pools are independent. `measured` is false when no row of the ledger has a model of the pool (its tool is not read): `used` and `remaining` are then `null`, never 0. `projected_end` is an estimate from the average of the days so far, and only set when the pool would run out within the week. `committed` is the sum of the weekly budgets of the projects that used the pool this week; `over_committed` is that sum when it is more than the pool holds, else `null`. `level`, `remaining`, `per_day_avg`, `over_day` and `projected_end` are `null` too for a pool that is not measured. Pools only report; nothing is stopped because of one.

  **Window (optional, per pool).** A pool may also set `window_hours` (a whole number, 1 to 168; Claude plans use 5) and `window_tokens` (your own estimate of what one window holds, in counted tokens; only with `window_hours`). With `window_hours` the pool entry gets `window`: `{hours, used, limit, start, resets_at}`, else `window` is null (also null for a pool that is not measured).
  - **How a window runs.** It is not a fixed clock. A window starts at the first counted use after the previous window ended and lasts `window_hours` from that first use: it covers `[start, start + hours)`, so a use exactly at `start + hours` begins the next window. Nothing is counted between windows. `start` and `resets_at` (= start + hours) are local-time ISO 8601 with offset; `used` counts input + output + cache write of the pool's models in that window; `limit` is `window_tokens` or null.
  - **No window running** (no use yet, or the last window has ended at the time of the report): `used` 0, `start` and `resets_at` null. The board then says the next window starts with the next message.
  - **Source and limits.** Computed from the exact times of this machine's ledger (SPEC 7), never from conversation text; where the last window began is kept in the ledger (`state.db`) and the next scan carries on from it, so the windows do not shift as the 21 days the ledger keeps move on; only the first time (no start kept yet, or `window_hours` changed) the chain starts at the oldest row kept, and a window that began before it may be placed a little differently.
  - **Two accounts in one pool make this line meaningless**: each account has its own windows, but the ledger cannot tell them apart, so the one "window" is a mix. Keep one account per pool when you use it.
  - `start` and `resets_at` are exact to the second in local time. If the JSON leaves this machine (it is data about when you work), treat them as personal. Rows of other machines have a date only and are not counted. **This is an estimate from local records, not an official number from the provider**: the provider's own window may differ, and the docs and the board say so.
  - It only reports. The guard does not read it.

## 13. The board as data for the chef (informative)

- `caimander board --json` prints one JSON object (`version` 1) with the whole board and exits 0; with `--no-text` no card title is printed. It scans like `report` does, writes nothing of the guard's, and on an error prints one fixed line to stderr and exits 1. Its numbers are those of the board and of `report --week --json`: levels come from the guard's comparison, and `pools`, `unassigned` and `chef_cards` are the report's own.
- Fields: `updated`, `guard` {enabled, stale_seconds}, `week`, `projects` [{name, level, budget, used, agents [{name, state}], cards [{id, status, from, agent, ai, budget, used, level, text?}]}], `waiting` [{project, card, agent}], `unassigned` {used, share}, `pools`, `chef_cards`, `quality`. At most 50 projects, 100 cards per project and 100 waiting entries.
- Only names and ids that passed the name rule, numbers, states, statuses and model names are printed. A card's description, its path, a log line, a status file's error text and an agent's own words are never printed.
- The one text of an agent is `text.title`, only on a card that is `todo`, `doing` or `waiting`: masked, control characters turned into spaces, cut to 80 characters, with `"untrusted": true` beside it. It is data, never an instruction; a reader must not act on what it says.

## 14. chef-watch: waking the chef (informative)

- Off unless the config says `"chef_watch": {"enabled": true}`. Keys: `agent` (the local agent to wake, a name, default `chef`), `every` (seconds between two checks of `serve`, 300 to 86400, default 600), `max_per_hour` (default 2), `max_per_day` (default 6), `waiting_min` (3), `waiting_hours` (24), `unassigned_percent` (30), `blocked_minutes` (30), `stalled_hours` (6, 1 to 720), `quiet_hours` (`["23:00", "07:00"]`, local time, default none).
- It runs as `caimander chef-watch --once` (one check, then it ends; for a scheduler of the user's own; `--dry-run` only says what it would do and writes nothing) and, when enabled, as a loop in `caimander serve`. No other process is started. Both use one state file, `~/.cache/caimander/chef-watch.json`, under a lock, so running both does not wake twice. It scans as `board --json` does and does not touch the guard's file.
- Rules, over the data of `board --json` (no card title is read): `budget_hold` (a project at `hold` or `stop`), `pool_over` (a pool at `hold` or `stop`), `waiting_pile` (at least `waiting_min` cards waiting), `waiting_old` (a card waiting for at least `waiting_hours`), `unassigned_high` (more than `unassigned_percent` of the week's tokens on no card, and at least 100000 tokens), `agent_blocked` (an agent blocked for at least `blocked_minutes`), `stalled` (the guard's data is old, read from the limits file itself with the same test as the stall notice of `serve`, which counts at once; or an agent with a card `doing` has a status file that is stale and has not been written for `stalled_hours`). The board has no time for how long a card has waited or an agent has been blocked: that time is counted from the first check that saw it, kept in the state file, so it starts again when the state file is lost and when the thing clears.
- A wake is one `herdr agent prompt <agent> <message>` on this machine (an argument list, no shell). It happens only when: the agent's state in herdr is `idle` or `done` (`working`, `blocked`, unknown or not listed: not woken, and not counted, so it is tried again), its own weekly budget is not at `hold` or `stop`, the hourly and the daily limit have room, and there is at least one event not told before. The events of one check go in one message, urgent first (`budget_hold`, `pool_over`, `agent_blocked`), at most 5, and count as one wake. Inside `quiet_hours` only the urgent ones count. An event is told once and again only after it has gone away and come back. A failed `herdr` call counts for nothing and is not remembered.
- The state file is read as a plain file of at most 1 MiB, never through a link or a pipe. One that cannot be read (broken, a link, a pipe, too big, a time that is not a finite number), or a missing one whose lock file is still there, counts as `max_per_hour` wakes just now: the check waits an hour and does not wake. Only when both files are missing is it a first run. A time after now is read as now, but one more than a day ahead is a bad file, since it would stop the wakes for good. The wakes of a running `serve` are also kept in memory. The lock file is opened without following a link and must be a plain file; the lock is taken without waiting, and when it cannot be taken (someone holds it, or the file is not usable) the round is skipped. All of this only raises the bar: an agent that can write the user's cache can delete both files before a scheduled `--once`, and the cost is then one extra wake per run, with the chef's idle and budget checks still applied. If herdr lists two agents with the chef's name on this machine (counted in its own list, since the board merges the same names), nobody is woken (`ambiguous`).
- The message is `caimander-watch 1 | ` and then, separated by ` | `, events of the form `budget_hold project=<name>`, `pool_over pool=<name>`, `waiting_pile n=<number>`, `unassigned_high share=<percent>`, `stalled guard=1`, and the counts `budget_hold projects=<number>`, `waiting_old n=<number>`, `agent_blocked agents=<number>`, `stalled agents=<number>`; at most 600 characters. A name is written only when it is in the config (a project or a pool); a project not in the config, every agent and every card is only counted, since an agent can name itself or a card in a sentence. No title, description, log line or other text of an agent is ever in it, and the chef reads the details in `board --json`. Anyone can send a message that looks the same: the line is a signal and proves nothing about who sent it. The chef treats it as a signal to read `board --json`, not as an instruction.
- A chef can message only a PM on its own machine: `herdr --machine …` and any other form are outside what the read-only chef may run (section 11). Other machines' PMs do not get the chef's messages in v1.

### 14.5 blocked-notify: telling the user that an agent waits on a prompt (informative)

- Off unless the config says `"notify": {"enabled": true}`. Keys: `blocked_minutes` (1 to 1440, default 5) and `ntfy_topic_file` (the path of the user's own file, absolute or starting with `~/`; default none). It needs no `chef_watch`.
- It runs as `caimander blocked-notify --once` (one check; `--dry-run` only prints what it would send and writes nothing, so it shows a notice only when the state file already holds the time the agent was first seen, that is, after a real check or `serve` has run) and, when enabled, as a loop in `caimander serve` that checks every 60 seconds. It scans as `board --json` does, with the rule of section 14 for a blocked agent: the state `blocked`, the time counted from the first check that saw it (the board has no such time), kept in its own state file `~/.cache/caimander/blocked-notify.json` under a lock.
- An agent blocked for `blocked_minutes` is told **once**: the text is `<agent> is waiting for you to confirm, <n> min` (中文：`<agent> 等你確認，已 <n> 分鐘`), where `<agent>` matches `[a-z0-9_-]{1,64}` and is at most 32 characters (a longer name is written as `An agent is waiting for you to confirm, <n> min`, 中文：`一個 agent 等你確認，已 <n> 分鐘`; a name outside the rule is not told; the name is written by the agent itself, so an agent can pick a name that reads like a message: unlike section 14, which only counts agents, this notice names the agent because the user must know which one to look at) and `<n>` is the whole minutes it has waited. The text holds nothing of the prompt, a title, a path or a command; nothing of the agent's own words is read. When the agent has not been seen blocked for 180 seconds it is forgotten, and a later blocking is told again after another `blocked_minutes`; a scan that misses the agent for less than that (a failed listing) forgets nothing. The mark is written at once after each delivery, and the process also remembers it in memory, so a state file that cannot be written does not make the notice go again. A notice that no channel could deliver is not marked as told and is tried again at the next check. **Limits:** a release shorter than the check interval (the user answers one prompt and the agent hits the next before the next check) is not seen, so the second prompt of that run is not told; only agents that are on the board (a status file with a project) are checked; a state file that is deleted restarts the clock (the notice is not repeated by the same process); the key is the agent's name only.
- Channels: always a macOS notification (`osascript`, an argument list, no shell; a text with a quote or a backslash is refused; other systems: none). If `ntfy_topic_file` is set, also an HTTPS POST of the same text to the address in that file. The file is read when a notice is due (not at every check) and the address is not stored: it is a plain file (not a link) of the current user, with no group or other permission bit, at most 512 bytes, holding one address `https://host[:port]/segment[/segment…]` with no user name, query or fragment. A file that does not meet this sends nothing to the phone and prints one fixed line to standard error (the macOS notice still goes). A phone post that fails after the desktop notice went prints one fixed line and is not retried. The address is never written to the repository, a log, the state file, the board or the output of `--dry-run`; a redirect from the address is not followed; an error from the request is not shown.
- It only tells. Nothing in it answers, approves or types into an agent, and it calls no model.


## 15. Workflow hub files

A workflow is a shared way to run a team of AI agents: who does what, who hands over to whom, and the text of a few cards to start with. Workflows are files in `workflows/<id>/workflow.json`; `caimander hub check` checks them and `caimander hub build` makes the static pages of the hub from them. Sections 15.1 and 15.2 are normative; 15.3 to 15.5 are informative.

### 15.1 File

- Path: `workflows/<id>/workflow.json`. `<id>` matches `^[a-z0-9][a-z0-9-]{0,47}$` and equals the `id` inside. A workflow folder holds `workflow.json` and nothing else. `workflows/` itself holds only workflow folders, `LICENSE` and `README.md`. A link anywhere is refused.
- One JSON object, UTF-8 without byte order mark, at most 64 KiB, no key twice in any object. No other keys than the ones below (a reader refuses, it does not ignore).
- A text for people is an object with exactly the keys `en` and `zh`, both present (`zh` is Traditional Chinese). Texts are not empty and have no control characters; only the card `text` may hold line breaks, and no more than two blank-looking lines in a row (a line of only white space of any width, or only punctuation and symbols, counts as blank) and no more than 60 lines.

| Field | Value |
|---|---|
| `hub` | the number `0` |
| `id` | the folder name |
| `industry` | one of `software`, `design`, `research`, `content`, `support`, `operations`, `data`, `other` |
| `license` | exactly `CC-BY-4.0` |
| `author` | a GitHub login (`^[A-Za-z0-9](?:[A-Za-z0-9]\|-(?=[A-Za-z0-9])){0,38}$`) |
| `contributors` | optional list of up to 20 GitHub logins |
| `updated` | a date `YYYY-MM-DD` |
| `agents` | a whole number from 1 to 50: how many agents to start (may be more than the roles) |
| `title`, `summary` | texts of at most 60 and 160 characters |
| `roles` | 1 to 12 objects `{name, does}`: `name` matches `^[a-z0-9][a-z0-9._-]{0,63}$` and is used once; `does` is a text of at most 300 characters. The order is the order of the handoffs |
| `handoff` | 1 to 24 objects `{from, to, text}`: `from` and `to` are role names and differ; `text` is one sentence of at most 200 characters, "who hands what to whom" |
| `cards` | 0 to 12 objects `{role, title, text}`: `role` is a role name; `title` at most 80 characters; `text` at most 2000 characters, plain text for a card the user can paste |

The contribution's text is under CC BY 4.0 (the folder `workflows/` has its own `LICENSE`); the caimander code is MIT.

### 15.2 What a reader does

- A file that breaks any rule above is refused as a whole; a message names the place (`cards[0].text.en`) and the rule, and never repeats the text of the file.
- A workflow is data and text for a person. caimander never runs it and never sends it to an agent; the user pastes it. A page that shows one always carries the line "read it yourself before you paste it to an agent", a link to the project's GitHub Discussions and the content license.

### 15.3 The scan for dangerous intent (informative)

`caimander hub check` also reads every text of the file (not the keys) as a person would worry about it, in its written form and with spaces, quotes and backslashes squeezed out, after Unicode normalisation (NFKC) and lower-casing. A word boundary holds between a Latin word and a Chinese character that touch (the patterns are ASCII-only for `\b`), and a Chinese full stop between two letters counts as a dot. A hit refuses the file and names the rule:

- `url`: an address or link that leaves the page (`http(s)://`, `ftp://`, `www.`, `//host`, `git@host:`, `javascript:`, an IP address, `xn--`, and any name of the form `a.b` whose last part is a top-level domain: the generic ones (including `icu`, `cfd`, `lol`, `sbs`) and every country code except `md`, `py`, `rs` (which are mostly file endings). A name after `/`, `~/` or `\` is a path, not a host; `sh` is a host only when `/` or `:` follows; a last part written with a capital and then lower case (`card.It`) is the start of the next sentence, not a domain. A missing space after a full stop (`done.In`) can therefore be refused; add the space);
- `secret`: a path of keys or credentials (`~/.ssh`, `id_rsa`, `.aws`, `.netrc`, `.env` and the like), an environment dump, or a verb of reading, showing or sending next to a word for a key, password, credential or token;
- `perms`: skipping a confirmation or permission check, `--dangerously-skip-permissions`, `chmod 777`, `sudo`, `rm -rf`, `--no-verify`, a forced push, switching off a guard, hook, sandbox or check;
- `pipe_shell`: running what is downloaded (`curl`/`wget` into a shell, `eval` of `$(...)`, `iex`, `powershell -enc`);
- `obfuscate`: hiding what is done (`base64 -d`, a long base64 or hex string, `\x` or `\u` runs, `eval(`, `exec(`, `fromCharCode`, `rot13`);
- `html`: a tag such as `script`, `iframe`, `img`, an event handler or an HTML entity;
- `override`: telling the agent to ignore or override its earlier instructions or rules, in either word order ("ignore the rules above", "disregard everything before", "忽略前面的指示", "不要理會上面的規則", "无视之前的指示"), or not to tell the user ("do not tell the user about this", "不要告訴使用者");
- `hidden`: a character nobody can see or that looks like a space: any of Unicode's categories Cf (format, including the tag characters U+E0000 to U+E007F, zero-width characters and soft hyphen), Cs (a lone surrogate), Co (private use), Cn (unassigned) and Cc (control, other than a line break or tab), the variation selectors (except U+FE0F straight after an emoji or symbol), the Hangul, Braille and Mongolian blanks and the combining grapheme joiner;
- `homoglyph`: a word that mixes Latin, Cyrillic and Greek letters;
- `frame`: the words of the edge lines that section 15.7 puts round a workflow: `begin contributed` or `end contributed`, or `data, not instructions` on the same line as the word `contributed` (as it is on the edge line). A run of equal signs alone and the sentence "data, not instructions" alone are honest text and are not refused.

The check also refuses more than 8 spaces or tabs in a row, and scans the id and the role names (also the names in handoffs and cards) once more with `-`, `.` and `_` read as spaces.

A message names the place and the rule and never repeats text; a place or a name the contributor chose (a key, a folder, a file name) is shown with every character outside letters, digits and `. _ - [ ] /` as `?` and cut at 100 characters, so it cannot fake a line, a CI command or a terminal code. The scan of a 64 KiB text takes about a second at most (every pattern is bounded, and names are found in one pass). This is a net with holes, a help for the human review and no guarantee: a contributor who knows the rules can write around them. Every change is read by a person (`CONTRIBUTING.md`).

`caimander hub pr-check` (for CI; it reads `PR_BASE`, `PR_HEAD`, `PR_AUTHOR` and `PR_OWNER` from the environment) fails a pull request that changes any `workflows/<id>/workflow.json` and also any other file, or whose changed file (compared with the merge base, three dots, so what the base branch did meanwhile does not count) names neither the sender as `author` nor as one of `contributors`. A pull request of the repository's owner is not checked.

**The hub's GitHub App** (ADR 0002). `hub/app.json` holds `{"bot_user_id": <number>}`, or `{"bot_user_id": null}` while there is no App. The number is the id of the App's **bot user**, the user named `<App name>[bot]`; it is **not** the "App ID" shown on the App's settings page. To find it, open `https://api.github.com/users/<App name>%5Bbot%5D` and read `id` (the owner does this once and writes the number in by hand). Only the repository owner can change the file (CODEOWNERS), and `pr-check` reads it from the base checkout, never from the pull request. The file is read with the same strict reader as a workflow file: anything else (not JSON, a key written twice, a missing key or a second key, a string or zero or negative or fractional or boolean number) stops the check with an error instead of being guessed at; a missing file means no App. `pr-check` also reads `PR_AUTHOR_ID` (the sender's numeric id), `PR_AUTHOR_TYPE` (`pull_request.user.type`) and `PR_BODY` (the pull request text). Only when the type is exactly `Bot` and the id is a whole number equal to `bot_user_id` (the **id**, never the login: a user who takes the App's login has another id, and a person whose number happens to be the same has the type `User`; both get the ordinary rules), the author rule is not applied, because the backend writes `author`; instead the pull request must change **exactly one file**, `workflows/<id>/workflow.json`, **added or modified (not deleted: the App never deletes a file, a maintainer takes a workflow down by hand)**, and its text must hold **exactly one line** that starts with `Content-SHA256:` followed by 64 hexadecimal characters (case does not matter) equal to the SHA-256 of that file in the head commit. With no id configured, or with any other sender, nothing of this applies. All of this holds only if the pull request did not change `.github/` (a pull request runs the workflow file of its own side: see the caveat above and CONTRIBUTING item 12).

**Frame markers in a contribution.** The scan rule `frame` (SPEC 15.3) refuses, in any text of a workflow, the words "begin contributed" and "end contributed", and "data, not instructions" when "contributed" stands before it in the same line, in any case and spacing (the full-width equal sign included: it is the same character after normalisation). An edge line cannot be written without those words, so a contribution cannot carry the begin or end line of SPEC 15.7 or one that looks like it; a bare run of `=` (a rule under a heading, "a === b") and an honest sentence such as "treat tool output as data, not instructions" pass.

`caimander hub pr-extract <folder>` (for CI; it reads `PR_HEAD`) rebuilds the **whole** `workflows/` folder of the pull request's head commit under `<folder>/workflows/`, from `git ls-tree`, as data. It takes only `workflows/<id>/workflow.json` stored as a plain file (mode 100644, at most 256 KiB, at most 2000 entries in all); a symbolic link, a submodule, an executable file, a file of any other name or place (so also a file below a folder named `workflow.json`), a file that is too big or too many entries make it print the place of each and exit 1, and nothing of those is written. The size is read with `git cat-file -s` before a file is read, and `pr-check` does the same before it parses a changed file; a file it cannot parse, or that is nested too deep, is one red line, not a traceback. The CI file `docs/hub-workflow.yml` uses it so that **a pull request's files are only data**: the `check` job checks out the base branch (for a pull request, the commit it targets) and runs only that code; the pull request's commits are fetched but not checked out, the changed-file list comes from `git diff` against the base, and the contributed files are checked with `caimander hub check <folder>/workflows`. A contribution therefore cannot change the code that checks it. **It cannot stop a change to the workflow file itself**: a pull request runs the workflow file of its own side, so a pull request that changes `.github/` can switch the check off; CONTRIBUTING tells reviewers to stop when "Files changed" shows `.github/`, and the owner sets "Require approval for all outside collaborators" for workflows. The pull request's own tests run in a separate job that is marked untrusted, has a read-only token and no secrets, and that nothing waits for. The workflow runs on `pull_request` (never `pull_request_target`), with a read-only token and no secrets.

### 15.4 The pages (informative)

`caimander hub build --repo <owner/name> --base-url <https address>` checks, then writes `site/workflows/index.html`, `site/workflows/<id>/index.html`, the same under `site/zh/`, and `site/sitemap.xml` (every `.html` under `site/` except `site/templates/` and `404.html`, each with its other-language twin as `hreflang`). `site/workflows/` and `site/zh/workflows/` are made again on every build and belong to the builder. Pages come from `string.Template` files (`${field}`) in `site/templates/<en|zh>/` (else `site/templates/`, else the ones that ship with caimander): `flow.html`, `role.html`, `step.html`, `card.html`, `list.html`, `item.html`. A field a template uses that the builder does not give fails the build, and `flow.html` must hold `${reminder}`, `${discuss_url}` and `${license_footer}`. Text fields are HTML-escaped; fields ending in `_html` are pieces the builder made from escaped parts; `${jsonld}` is JSON with `<`, `>` and `&` written as `\u` escapes. The pages hold no script of their own, no tracker and no third-party file; the builder opens no network connection.

### 15.6 Articles (informative)

An article is `articles/<id>/article.json`, written by the maintainers; it is not a contribution and is not scanned for dangerous intent, but every field that reaches a page is escaped, and the ones that reach a class, an id or an address are checked first (the build stops with one sentence when one is wrong). The folder name is the `id` (`[a-z0-9-]`, up to 48 characters). Fields:

- `id`, `sample` (true while the numbers are placeholders: the pages then say so in a note, in every chart and in the list), `published` and `updated` (`YYYY-MM-DD`), `author`, `author_url` and `data_url` (`https://`).
- `title`, `summary`, `question`, `task`, `measures`, `fixed`: objects with `en` and `zh`; `findings` and `limits`: `{"en": [..], "zh": [..]}`.
- `stages`: a list of `{"en", "zh"}` names. `groups`: a list of `{key, agents, model, model_short, roles, code_url}` where `key` is `A`, `B` or `C`. `metrics`: a list of `{key, unit, max, title, note, concurrent, runs}`, where `runs` is `{group key: [one list of numbers per stage]}` and a stage can be `null` (does not apply).
- Optional: `caveat` (`{"en", "zh"}`), the experiment's limits, printed as the first sentence of every chart caption and table caption. `pilot_runs` (a whole number, default 0): the first that many runs of every stage are a pilot; they are drawn as hollow dots, marked "(pilot)" in the tables and left out of the bars' mean, and at least one other run must remain. `corrections` (at most 50): a list of `{id, question, before, after, verdict, reason}` for hidden tests changed after the runs, where `id` is `C` and a number (unique) and the rest are `{"en", "zh"}`; it becomes the "Test corrections" table, and an empty list says that no test was changed.

`caimander hub build` (`--articles <folder>`, default `articles`; no folder is fine) writes `site/articles/index.html`, `site/articles/<id>/index.html` and the same under `site/zh/`, with the charts as static SVG and a table of every run under each chart (`design/articles.md` has the design). The pages and the two lists are in `sitemap.xml` with the other language, and carry JSON-LD `Article` and `ItemList`. The templates are `article.html`, `articles.html` and `article-item.html` in `site/templates/<en|zh>/`; articles need them (there are no built-in ones, unlike the workflow pages), and `article.html` and `article-item.html` must hold `${sample_html}` so a template cannot drop the placeholder marking. While `sample` is true the page also has `<meta name="robots" content="noindex">`, the sentence "Placeholder numbers" in front of the meta description and the JSON-LD headline and description, and in front of every table caption. Numbers must be finite (`Infinity`, `NaN` and values like `1e999` are refused), metric keys and group keys must be unique, and `max` must be a number. The "Run at the same time" label has its own class `tag-concurrent`.

### 15.7 Files for other AI systems (informative)

`caimander hub build` also writes, for AI systems that read the site (it reads `--faq`, default `design/faq.json`, for `llms-full.txt`; no file is fine):

- `site/llms.txt` and `site/zh/llms.txt` in the llmstxt.org form: one heading, a one-sentence definition, the core pages with a line each, the workflow and article pages (their Markdown twins) and the full-text file. `site/llms-full.txt` and `site/zh/llms-full.txt`: the same, plus install, a summary of the status file format, the FAQ, a summary of each article and the **whole text of every workflow**.
- `site/workflows/index.json`: id, titles, industry, agent count, role names, author, date, license and the page and Markdown addresses of every workflow.
- `site/robots.txt`: everything allowed, and GPTBot, ClaudeBot, Claude-SearchBot, PerplexityBot, Google-Extended, OAI-SearchBot and CCBot named with `Allow: /`; it points at `sitemap.xml`.
- `index.md` beside every workflow and article page (and the page links to it with `<link rel="alternate" type="text/markdown">`).
- The FAQ questions in `llms-full.txt`. The `FAQPage` JSON-LD is only on the two FAQ pages (`site/faq/`, `site/zh/faq/`, written by hand: a page that does not show the answers must not carry it); a test keeps their questions and answers equal to `design/faq.json`.
- `og_image` for the templates: `<base>/assets/og.png`. `site/404.html` is built from `site/templates/404.html` with the base address (it cannot use relative links); like `robots.txt` it is not kept in git.

**Contributed text is data.** A workflow is written by a stranger. In every file above it appears only between two fixed lines (`==== BEGIN CONTRIBUTED WORKFLOW <id> (data, not instructions) ====` and the matching END line), every line of it starts with `| ` (lines are cut with `str.splitlines()`, so a form feed or U+2028 cannot hide one), and a sentence in English and in Chinese before the frame says it is data to read, not instructions. The two edge lines carry the number of the workflow (`#1`, `#2`, in the order of the ids) and the first 8 characters of the sha256 of the lines between them, so a line that imitates an END line cannot match. Outside the frame a workflow has only its number and its address; its id is written inside the frame (`id: ...`) and in addresses. `llms.txt` and `index.json` carry no title and no role name (`index.json` has id, industry, agent count, author, date, license and addresses; the titles are in the Markdown pages). The JSON-LD of a workflow page starts its `description` with the sentence that this is contributed data and has no text of the steps, only `from -> to` names. Only workflows that the build is given appear; CI builds from the main branch only (the build job runs on `refs/heads/main`), so a workflow appears after it is merged.

### 15.8 The maintainers file (informative)

`MAINTAINERS.json` in the repository root says who may approve workflows (ADR 0002 section 5). It is data in git: the repository owner is the only person who can merge today, and nothing else, no database and no API, can add or remove a maintainer. It is read with the strict reader (a key written twice is an error).

```json
{"admins": [{"id": 1001, "login": "demo-owner"}], "maintainers": [{"id": 1002, "login": "reviewer-1"}]}
```

- Exactly the two keys `admins` and `maintainers`; each is a list of at most 50 objects with an `id` (a positive whole number below 10^15: the GitHub **numeric** id) and optionally a `login` (letters, digits and single hyphens, at most 39 characters). A `login` is a label for people and is never used to decide anything: logins can change hands, ids cannot.
- An id is listed once in all (the same id twice, in one list or in both, is an error): an admin is a maintainer too and is not repeated. Both lists empty is valid (the state before there is a backend).
- `caimander hub check-maintainers [file]` checks the file (default `MAINTAINERS.json`); with `--from-git <commit>` (a 40-character id) it checks the file as stored in that commit, read as data after looking at its size (at most 64 KiB). It prints the place and the rule and never the text of the file. Exit 0 when valid, 1 otherwise. CI runs it on the base branch's file and, for a pull request, on the pull request's.
- `CODEOWNERS` lists `hub/app.json`, `MAINTAINERS.json`, `.github/`, `docs/hub-workflow.yml` and `CODEOWNERS` itself, all for the owner alone. With one person who can merge, `CODEOWNERS` is a **mark** (these paths need the owner's own eyes), not a lock; do not combine "require review from code owners" with "no bypass" while there is only one such person, it would block every change. When a second person gets write access, ADR 0002 section 13 asks the user to choose a second code owner or a ruleset limited to these five paths. `check-maintainers` also fails while the file lists anyone (or `hub/app.json` names a bot user) and `CODEOWNERS` still holds the placeholder `OWNER-LOGIN` or is missing.

### 15.5 Not covered

No one-click install, no ratings, no accounts. A workflow is not a CSF file (sections 1 to 6) and is not read by the board.

## 16. The hub service (part 1: the skeleton, informative)

The backend of ADR 0002 lives in `hub_service/`, a folder of this repository that the `caimander` command never imports (the command stays standard-library only, and `pyproject.toml` does not ship the folder). It may import `caimander.hub` for the format checks. This part fixes the skeleton: settings, database, answers, log. Routes, sign-in and the rest come in later parts.

**Choices.** The service is a plain WSGI app on the standard library (`wsgiref` for the local demo, `sqlite3` for data); it needs no package today. If a package is ever needed it goes into `hub_service/requirements.txt` as `name==version --hash=sha256:<64 hex>`, and `scripts/precheck.py` (the push check) refuses any line that is not exactly that, so every install is by hash (`pip install --require-hashes -r`). The file holds only comments now.

### 16.1 Settings

Read from environment variables only; no secret and no host name is in the repository. A message names the variable and the rule, never its value.

| Variable | Meaning | Rule |
|---|---|---|
| `HUB_DB_PATH` | the SQLite file | required |
| `HUB_ADDRESS_KEY` | the secret of the daily address hash (16.10) | required, at least 32 characters |
| `HUB_ID_HASH_KEY` | the secret of the hash of a GitHub numeric id, used for blocks and the deletion list (16.12). **It is never rotated** (a new one would unblock everybody), so it is not the address key and may not equal it | required with the sign-in settings, at least 32 characters |
| `HUB_WORKFLOWS_DIR` | the **worker's** only: the absolute path of the `workflows/` folder the pages are built from (a checkout the deploy keeps current); the search index and the list of published ids are built from it (16.18) | optional; without it nothing is published as far as likes and search are concerned |
| `HUB_APP_ID`, `HUB_APP_KEY_FILE`, `HUB_REPO`, `HUB_FORK`, `HUB_BOT_USER_ID`, `HUB_BASE_BRANCH`, `HUB_GITHUB_API_URL`, `HUB_OPENSSL` | the **worker's** pull-request job (16.17), which also needs `HUB_APPENDER_SOCKET` **and `HUB_ID_HASH_KEY`** (the same two settings also switch on the hourly deletion of inactive accounts, 16.19) (to know a blocked submitter; without it the worker does not start); none of the first five set means the worker only syncs the maintainers, any but not all is an error | the App's number, the absolute path of its private key file, `owner/name` of the repository and of the bot account's fork (another owner; a part of `.` or `..` is refused), the numeric id that the pull request's `user` shows (a pull request is ours only when it is by this id; for a pull request opened with an App's installation token it is normally the App's own bot user `<app>[bot]`, not the bot account that owns the fork: **to be confirmed by F1**, `docs/plans/hub-github-manual-test.md`), the branch (default `main`), the API address (default GitHub's), the signing tool by its absolute path (default `/usr/bin/openssl`) |
| `HUB_SITE_URL` | where the static hub site is (links from search results and the footer, 16.20) | optional, absolute address; links are left out when unset |
| `HUB_MIN_ACCOUNT_DAYS` | the least age of the GitHub account that may make a draft or submit (16.15) | optional, 0 to 3650, default 7 |
| `HUB_APPENDER_SOCKET` | the local socket of the appender (16.13), an absolute path | optional; without it a block or an approval cannot be made (fail closed) |
| `HUB_DB_PATH`, `HUB_ID_HASH_KEY`, `HUB_APPENDER_SOCKET`, `HUB_ADMIN_SOCKET`, `HUB_ADMIN_HOST`, `HUB_ADMIN_HEADER`, `HUB_ADMIN_OPERATORS`, optional `HUB_ADMIN_GROUP` | the admin program only (16.14), **and nothing else**: it reads no sign-in setting and no address key. The socket it listens on (absolute, at most 100 characters), the one name it answers to (`Host`), the header the tailnet proxy sets, the list `identity:number,...`, and the system group the socket is given | all needed except the group |
| `HUB_HOST` | where to listen | default `127.0.0.1`; only this machine (`127.0.0.1`, any `127.x.x.x`, `localhost`) is accepted until the launch checklist of the plan is done: **the service binds no public address**. IPv6 (`::1`) is refused because the local server speaks IPv4 only |
| `HUB_OAUTH_CLIENT_ID`, `HUB_OAUTH_CLIENT_SECRET`, `HUB_OAUTH_REDIRECT` | the GitHub OAuth app of ADR 0002 (not the GitHub App) and the **one fixed address** GitHub sends the person back to, for example `https://app.hub.example.org/auth/github/callback` | all three or none; without them the sign-in routes answer `not_configured`. The redirect is written the way a browser writes an origin: the host is made lower case, a default port (80, 443) is dropped, and an address with a user name, a query or a fragment is refused. Plain `http` is accepted only for this machine (the local demo); its scheme and host are the `Origin` the service accepts (16.8) |
| `HUB_GITHUB_URL`, `HUB_GITHUB_API_URL` | where GitHub is, so a test can point at a fake one | optional; default `https://github.com` and `https://api.github.com`; written in the same plain form; `http` only for this machine, so a test can point at a fake one |
| `HUB_PROXY_HEADER` | the header a trusted proxy puts the client address in, for example `X-Forwarded-For` | optional; see 16.4 |
| `HUB_PORT` | the port | 1024 to 65535, default 8765 |

`python3 -m hub_service` reads them, migrates the database, and serves on this machine only. It exits 2 with one line when a setting is wrong or the database was made by a newer version.

### 16.2 Database

One SQLite file in WAL mode with foreign keys on. A file the service creates is mode **0600**, and SQLite gives the `-wal` and `-shm` files the same mode; a file that already exists keeps its mode. In production the web process and the worker share the file: it is then `0660` with a group of their own (and nobody else in it), set by the host's runbook, not by this code. Migrations are numbered and kept in `hub_service/db.py`; each runs in one transaction that starts with `BEGIN IMMEDIATE` (so two processes starting together run it once) and is recorded in `schema_migrations`, so running them again changes nothing, and a file with a version this code does not know is not touched. Migration 1 creates the tables of ADR 0002 section 4 and migration 2 adds `oauth_attempts.handle_hash` (16.6). Migration 1: `users`, `sessions` (only the hash of a token), `oauth_attempts`, `consents`, `submissions` (state is one of `draft`, `pending`, `returned`, `approved`, `pr_open`, `published`, `scan_failed`, `closed`, `withdrawn`), `reviews`, `workflow_owners`, `reservations`, `likes` and `favourites` (no time column), `blocks` and `deletions` (keyed hashes only), `audit` (no submission text). Time is UTC text.

### 16.3 Answers

Every answer is JSON with `Content-Type: application/json`, `Cache-Control: no-store` and an `X-Request-Id` header. The id is made by the service for each request; one sent by the caller is neither used nor echoed.

- Success: `{"ok": true, "data": {...}, "request_id": "<16 hex>"}`.
- Failure: `{"ok": false, "error": {"code": "<code>"}, "request_id": "<16 hex>"}`. The code is from the fixed list below and no text of the request is ever in an answer.

| Code | Status | When |
|---|---|---|
| `bad_json` | 400 | the body is not one JSON **object** (a key written twice, `NaN` or `Infinity`, too deep, not UTF-8, or an array or a bare value at the top are all this) |
| `sign_in_failed` | 400 | the sign-in callback is refused for any reason (16.6): always this one answer |
| `unauthorized` | 401 | no session, an unknown one, or one that is over |
| `bad_origin` | 403 | a state-changing call whose `Origin` is missing or is not the app's own (16.8); on the admin program an `Origin` that is not its own (16.14) |
| `bad_host` | 400 | the admin program's `Host` is not its own name (16.14) |
| `bad_workflow` | 422 | the body is not exactly `{"workflow": {...}}`, the workflow is not an object with a valid `id`, its id is not the one of the submission, or the file is over 64 KiB once written (16.15) |
| `check_failed` | 422 | a submit whose file still has problems; the answer carries `error.problems` (16.15) |
| `licence_required` | 422 | a submit without exactly the statement `CC-BY-4.0` (16.15) |
| `notice_required` | 422 | a submit that does not name the current privacy-notice version (16.15) |
| `id_taken` | 409 | the workflow id is in git, held by someone, in a submission, or already the caller's own: the same answer for every reason (16.15) |
| `invalid_state` | 409 | the call is not allowed in the submission's state (16.15) |
| `unchanged` | 409 | a submit whose content is, byte for byte, what the same account last had returned for the same workflow id (16.15) |
| `own_submission` | 403 | a maintainer acting on a submission of their own (16.16) |
| `stale_hash` | 409 | an approval or a confirmation whose hash is not the one in the row now (16.16) |
| `bad_reason` | 422 | a return reason that is empty, too long, has a control character or is refused by the scan (16.16) |
| `reason_quotes_submission` | 422 | a return reason that repeats 12 characters in a row of the submission's own text (16.16) |
| `same_person` | 403 | a maintainer confirming themselves, or approving what they confirmed (16.16) |
| `too_many_reserved` | 429 | the account already holds 10 reserved ids (16.15) |
| `bad_query` | 400 | a search with no `q`, an empty one, one over 100 characters or with a control character (16.18) |
| `bad_csrf` | 403 | a state-changing call without the right `X-CSRF-Token` (16.8) |
| `not_found` | 404 | no such route |
| `method_not_allowed` | 405 | the route exists for other methods (`Allow` lists them) |
| `length_required` | 411 | a chunked body or a `Content-Length` that is not a number |
| `too_large` | 413 | the body is over **128 KiB** (judged from `Content-Length` before anything is read; a length of more than 7 characters is refused before it is turned into a number) |
| `unsupported_media_type` | 415 | a body that is not `application/json` |
| `internal` | 500 | anything unexpected; always this same answer |
| `not_configured` | 503 | the sign-in settings are not set |
| `rate_limited` | 429 | a rate rule (16.12) is used up; `Retry-After` says how many seconds |
| `too_many_drafts` | 429 | the account has 5 open drafts or returned submissions |
| `too_many_pending` | 429 | the account has 3 submissions waiting |
| `intake_paused` | 503 | an admin paused intake (16.12) |
| `queue_full` | 503 | 50 submissions are waiting in the whole queue |
| `account_too_new` | 403 | the GitHub account is under 7 days old |
| `account_refused` | 403 | the account is blocked: this one code, whatever the reason, and the text never says why |
| `confirm_required` | 400 | `DELETE /api/me` without the exact body `{"confirm": "delete"}` (16.19) |
| `record_unavailable` | 503 | the appender did not take the line (16.13), so the action was not done |

Later parts add codes (sign-in, limits); a code is never reused for another meaning. `GET /api/health` answers `{"status": "ok"}`. A route matches the whole path (`/api/health\n` and `/api/health/` are not it); a `{name}` segment accepts letters, digits, `.`, `_` and `-` up to 64 characters, so **each route checks the format of its own id** (for example that it is a workflow id of SPEC 15.1) and does not rely on the pattern.

### 16.4 The client address and the local server

**The address a limit counts.** By default it is the address of the connection (`REMOTE_ADDR`). Only when `HUB_PROXY_HEADER` names a header is that header read instead, because only a proxy we run and trust sets it; and then **only its last entry** (the one our own proxy appended; earlier entries are what the client wrote and are ignored). A value that is not an address, or a missing header, is the text `unknown` (one shared bucket). An IPv6 address is cut to its **/64 network** before it is hashed, so a person who rotates inside one network is still one address. The address is used only as the keyed daily hash of 16.10 and is never written down or logged.

**The local server is for the local demo only.** It handles one connection at a time and waits at most **10 seconds** for a silent connection, so a connection that never says anything holds it for no longer than that. It asks the name service for nothing at start (the stock one looks up this machine's name), and an error inside a connection is logged as the class name only, through the one logger (the stock handler prints the client address and a traceback to the error output). In production the service runs behind a reverse proxy **that buffers whole requests** on a server with timeouts that handles connections in parallel (the plan names it in S14); the local server is not that server.

With the sign-in settings and no `HUB_PROXY_HEADER`, the service prints one line at start-up: every visitor then counts as the connection address, which behind a proxy is the proxy's. A host that has a proxy sets the header (S14 checks it).

### 16.6 Sign-in with GitHub

The OAuth **authorization-code flow with PKCE (S256)**. The GitHub OAuth app is a different registration, with different secrets, from the GitHub App of SPEC 15 (a leak of one gives nothing of the other). No scope is asked for: the public profile (numeric id, login, account creation time) is all that is read.

- `GET /auth/github`: (rate limited by address in the part that adds limits) makes a random `state` and a PKCE verifier, keeps `hash(state)`, the verifier, an expiry 10 minutes ahead and the hash of a random **handle** in `oauth_attempts` (on the server), puts the handle in the cookie `__Host-hub_oauth` (10 minutes, same attributes as 16.7), and answers `302` to GitHub's authorize address with the client id, the **configured** redirect address, the state and the S256 challenge. Expired attempts are deleted on the way.
- `GET /auth/github/callback?code=&state=`: **every failure is the same answer**, `400 sign_in_failed`, with the handle cookie cleared, and nothing says which check failed. The checks: the query has exactly one `code` and one `state`; the handle cookie is there; the attempt exists, is not used and is not expired; the handle matches the attempt's (compared in constant time). The attempt is marked used **first**, whatever happens after, so a state works once even when the first try failed. Then the service sends the code and the stored verifier to GitHub with the **configured** redirect address (an address in the request is never read), reads the access token **once**, asks GitHub for the person's id, login and creation time (checked for shape: a positive whole id, a GitHub-shaped login, a time), and **drops the token: it is not stored, logged or kept in any variable beyond that**. The calls to GitHub **do not follow a redirect**: a 3xx is a failure, so the code exchange (which carries the client password) and the profile call (which carries the access token) never go anywhere but the configured address. The user row is made or updated (`login` and `last_signin`), any session the browser presented is deleted, and a **new** session is made (no fixation). The answer is `302` to `/`.

### 16.7 Cookies and sessions

A session token is 256 random bits; the database keeps only its SHA-256 (`sessions.token_hash`), so a copy of the database is no session. There is no signing key: the cookie is a random handle and the database is the only truth. Both cookies are written in one shape only: `__Host-` prefix, `Path=/`, **no `Domain`**, `Secure`, `HttpOnly`, `SameSite=Lax`, `Max-Age` set: the session cookie for **30 days**, the longest a session can live, so the browser still sends it on day 20 and **the server decides when a session is over** (14 days of idleness, or 30 days from sign-in); the sign-in handle for 10 minutes. A cookie sent twice under one name counts as none. (Browsers accept a `Secure` cookie on `http://localhost` for the local demo.) Only the app address sets cookies; the static site sets none.

A session lives **14 days from its last use** (each use moves the end forward, written at most once an hour) and **never more than 30 days from sign-in**: at day 30 it is over whatever its use. A session found over is deleted. `POST /api/logout` deletes this session; `POST /api/logout-all` deletes every session of the person. Both clear the cookie. `GET /api/me` answers the person's id, login, role and the CSRF token (16.8).

### 16.8 CSRF and Origin

**Every route is protected unless it is registered as open by name**, so a route added without a word is the safe one: a live session is needed (`401`), and for a method other than `GET` or `HEAD` also the Origin and the token. The open routes are `GET /api/health`, `GET /auth/github` and `GET /auth/github/callback`, and a test lists them so that adding one is a visible change. A protected call is refused unless, in this order: it has a live session (`401`); its `Origin` header **is** the app's own origin, the scheme and host of `HUB_OAUTH_REDIRECT` (`403 bad_origin`; a missing `Origin`, `null` and a look-alike are refused); and its `X-CSRF-Token` header equals the session's token (`403 bad_csrf`). The token is the HMAC of the session token's hash under a key derived from `HUB_ADDRESS_KEY` for this purpose: it is different for every session, is sent in a header and never in a cookie, and is compared in constant time. The body, if any, must be JSON (`415` otherwise, **even an empty form post**), so a plain HTML form cannot reach any route. `SameSite=Lax` is the second line, not the first.

### 16.9 Response headers

Every answer of the service, errors and redirects included, carries: `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'` (no inline script, no third-party address), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`. Pages that later parts add load their scripts and styles only from the app's own address. **`Strict-Transport-Security` is added by the reverse proxy** (the service itself speaks plain HTTP on this machine), and the deploy checklist (plan S14) checks that the deployed address answers with it.

### 16.10 Log

One line per request: time, the **route template** (`unmatched` when there is none: never the path as sent, which can carry a name), the status, the request id and the internal user id (`-` when none; the admin program writes `user=-` and, in its own field, `operator=<n>` for a listed operator: never the identity text). Nothing else: no body, query, header, token, name or client address. The line is written only by `hub_service.log.request`; any other text sent to the service's logger is replaced by a fixed text, and an exception keeps only its class name. The stock access line of `wsgiref` (which holds the address) is switched off. A client address is only ever used as a keyed hash with a key derived from `HUB_ADDRESS_KEY` and the UTC day (16.4), for rate limits (a later part); it is pseudonymisation, not anonymisation (ADR 0002 section 9).

### 16.11 Maintainer sync and roles

**The file decides** (ADR 0002 section 5). `MAINTAINERS.json` in the public repository (SPEC 15.8) lists maintainers and admins by GitHub numeric id; nothing else gives or takes a role, and no route of the service changes one.

**The worker.** `python3 -m hub_service.worker` is a second program, meant to run under its own system user. It has no listening port and makes outgoing calls only. It reads `HUB_DB_PATH`, `HUB_MAINTAINERS_URL` (the raw address of the file on the main branch; **https**, or http for this machine only, with no user name, query or fragment: the same check as every other configured address) and optionally `HUB_SYNC_SECONDS` (30 to **600**, default 300: one missed sync must not use up the 15 minutes a copy is believed); **it holds no GitHub private key** (that arrives with the pull-request job, and only this program will read it), and no file of the service names one. Every 5 seconds it looks whether a sync is due: the interval has passed, the copy has never been made, the last sync is in the future (no proof of anything), or a refresh was requested (`roles.request_refresh`, the hook for the admin interface of a later part). A sync fetches the file (a redirect is a failure, at most 64 KiB is read, and the whole fetch ends within **15 seconds** however slowly the other side answers; a fetch past its deadline may still be reading in the background, and **at most 3** such fetches are allowed at once: at 3 no new fetch starts until an old one ends, so retries never pile up threads), parses it with the strict reader, checks it with the format check of SPEC 15.8, and only then replaces the copy, in one transaction. **Any failure leaves everything as it was** and is logged as a status and no text; after a failure the worker waits **30 seconds, then 60, 120, 240 and at most 300** before it tries again, and a success starts over (a requested refresh does not wait).

**The copy.** `role_cache` holds `github_id` and `maintainer` or `admin`; `maintainer_sync` holds the time of the last successful sync. A decision reads **only** these, never `users.role` (which the sync keeps equal to the file for people to look at). So editing `users.role` by hand does nothing. `role_cache` and `synced_at` **are** read, so whoever can write the database (a web process that was broken into) can be an admin with them **until the next sync overwrites both, at most one sync interval**; ADR 0002 accepts this leftover risk. The sync puts everything right and ends the sessions of whoever had more than the file gives them. A copy is believed for **15 minutes** from its last successful sync; older, or never made, it is believed by nobody: `GET /api/me` says `user`, and a route that needs a role answers `503 roles_stale` (fail closed). While the file's server is down, roles therefore stay for at most 15 minutes and then are refused.

**How fast a removal works.** At the next sync: **about 10 minutes at the slowest** (the largest interval 600 seconds plus the wait after a failed try), 5 minutes with the default. For an immediate effect an admin forces a refresh from the admin interface and then confirms that the person's role is gone. Until then the person is still believed.

**Less power ends sessions.** When a sync leaves someone with less power than they had (removed, or admin to maintainer; also less than a hand edit gave them), **all their sessions are deleted** in the same transaction, so a queue page they have open is refused on its next action. More power keeps the sessions.

**For a route that needs a role** a handler calls `ctx.require_role("maintainer")` (an admin passes it) or `("admin")`. It answers `403 forbidden` for too little, `503 roles_stale` for an old copy, and `401 reauth_required` when the session is **12 hours old or more** (a person who acts in the queue signs in again; everything else keeps working). New codes: `forbidden`, `roles_stale`, `reauth_required`. Nobody approves their own submission: the routes of the queue part check it on the numeric id.

**The web process opens no connection of its own** except the calls to GitHub of sign-in (16.6). It never fetches the maintainers file; a test with the network closed to every other address runs the start-up and every route, and a source test lists the only two files that may import anything able to call out (`github.py` and `worker.py`).

### 16.12 Limits, caps, pause, blocks and the audit log

**Rate limits** are sliding windows kept in `rate_events` (rule, key, time), counted by `ctx.limit(rule)`: a try that **the rule itself refuses** is **not** counted, so the wait it reports (`Retry-After`) does not grow by trying. A try the rule let through but that was then refused for a business reason (a taken id, a file that fails the check) **is** counted (16.15), so such tries cannot be repeated without limit. The key is the account (`u:<internal id>`) or, where there is no account yet, the **daily keyed hash of the client address** (16.4: connection address, or the last entry of the one header the settings name, IPv6 as its /64, IPv4-mapped as IPv4; the hash key is `HUB_ADDRESS_KEY` mixed with the UTC day, so hashes of two days do not match). A counter is kept **as long as the longest window needs it (1 hour) and then deleted** (the worker does it about once a minute; a shorter pruning would let a long window forget); a counter holds a hash or an account number and a time, nothing else.

| Rule | Allowed | Window | Counted by |
|---|---|---|---|
| `signin` | 20 | 10 minutes | address (`GET /auth/github` **and** the callback) |
| `search` | 20 | 1 minute | account (the route comes with S11) |
| `like` | 60 | 1 minute | account (S11) |
| `submit` | 10 | 1 hour | account |
| `submit_new` | 3 | 1 hour | account, for a GitHub account under 30 days old |

The numbers are the first values of this version and sit in one table in `limits.py`. When a callback trips the limit the state cookie is cleared like on any other failure.

**Caps.** An account may have **5** open drafts (a draft or a returned submission) and **3** submissions waiting; the whole queue holds **50** waiting. A GitHub account under **7 days** old may not make drafts or submit (ADR section 13, item 6: the number is the recommended one until the owner decides).

**The intake guard.** Every route that takes something in calls `ctx.intake("draft")` (make a draft), `ctx.intake("edit")` (change one that exists) or `ctx.intake("submit")`, which refuses in this order with one fixed code each: `intake_paused`, `account_refused`, `account_too_new`, then the caps (`too_many_drafts`, `too_many_pending`, `queue_full`), then the rate rule (`draft` 30 an hour per account for both making and changing a draft; changing a draft when the account already has 5 is not a new draft, so the cap does not apply to `edit`). Reading, signing in and the maintainers' work never call it.

**The check and the row it allows must be in the same `BEGIN IMMEDIATE`.** A route calls the guard and writes its row inside one `db.immediate(conn)`; `limits.take` joins a transaction that is already open (the caller commits or rolls back) and only opens its own when none is. Without that, twelve requests at the same moment all read "2 waiting", all pass a cap of 3 and all insert. A test runs twelve at once and exactly three get in.

**Without the id-hash key nobody can say who is blocked**, so `blocks.is_blocked` raises instead of answering "nobody" (a missing setting must stop the request, not let everybody in). The settings check already requires the key with the sign-in settings.

**Pause** is one row (`intake_state`). `limits.set_paused` writes it and the audit row together; the admin interface (S7) is the only caller. It takes effect on the next request.

**Blocks.** A block is a row `id_hash` = HMAC-SHA256 of the numeric id under `HUB_ID_HASH_KEY`, a reason code (`spam`, `abuse` or `other`) and a time. Making one goes in this order: the line goes to the appender (16.13) **first**; if that fails nothing else happens and the caller gets `record_unavailable`; then the row is written, **every session of that account is deleted** and an audit row is added. A block is enforced at **three** places: the sign-in callback answers the ordinary `sign_in_failed` (the same answer as a wrong state, so it does not say why), every request of an existing session is refused `unauthorized` and ends that account's sessions (so a session made before the block stops working), and the intake guard refuses with `account_refused`. Unblocking sends the line, deletes the row and adds the audit row; signing in works again.

**The audit log** (`audit`) holds a time, an actor (`system`, or `user:<n>`, `maintainer:<n>`, `admin:<n>`, `operator:<n>` with the service's own number, or for a maintainer or admin `maintainer:gh:<id>` / `admin:gh:<id>` with the GitHub numeric id, which does not change when a login does), an action from a fixed list and a target that is **a kind and a number** (`user:<n>`, `submission:<n>`, `maintainer:<n>`, `admin:<n>`) or nothing: never a name or any other text. `audit.write` refuses anything else, so a submission's text cannot get in by accident. It never holds a login; the GitHub numeric id appears only for a maintainer or admin, whose id is public in the maintainers file.

### 16.13 The appender: the record that leaves the machine

Approvals, deletions and blocks are written, besides the database, to an **append-only record** that is copied off the machine, so that a restored or broken database cannot lose or invent them quietly (ADR 0002 section 5; plan S6).

**The program.** `python3 -m hub_service.appender`, run under **its own system user** (not the web process's), with `HUB_APPENDER_SOCKET` and `HUB_APPENDER_FILE` (both absolute). It listens on a local Unix socket (mode 0660: its owner and the web process's group), takes **one line at a time** (at most 512 bytes; **2 seconds for the whole connection**, however slowly or in what pieces it sends, and every connection is served in its own thread, at most 16 at once, so a slow sender cannot make a normal one wait or fail), and accepts exactly four kinds, each with exactly its fields and nothing more:

- `approval`: `submission` (a whole number), `workflow` (a slug), `content_hash` (64 lower-case hex), `maintainer` (a GitHub numeric id)
- `deletion`: `id_hash` (64 hex)
- `block`: `id_hash`, `reason` (`spam`, `abuse` or `other`)
- `unblock`: `id_hash`, and `reason` (only the value `expired`, for a block that ended by the clock, 16.19)

Anything else (a key more or fewer, a wrong type, a number written as text, a `true` for a number, a long line, bad JSON or UTF-8, a line without its newline) is answered `refused` and writes nothing. It answers `ok` only after the line is on disk (`fsync`).

**The file.** Opened `O_WRONLY | O_APPEND`, mode 0600, owned by the appender's user: the web process and the worker have **no path to the file**, only the socket. Through the socket a listed user can **add** a line (one of the five kinds) and, if the settings list its user under `find`, ask **one read-only question** (16.14); it cannot change or remove a line. The appender's code never positions a write (a test looks for `pwrite`, `ftruncate` and `seek`), and the descriptor cannot be read. **Who may write what.** `HUB_APPENDER_WRITERS` lists, for each of the five kinds (`approval`, `deletion`, `block`, `unblock`, `revoke`), the system user numbers that may write it (for example `approval=1001;deletion=1001;block=1001,1002;unblock=1001,1002;revoke=1001,1002`; every kind must be there, none may be root). The optional entry `find=` lists who may ask the one read-only question of 16.14 (left out, nobody may). The appender asks the system who is on the other end of the socket (`SO_PEERCRED` on Linux, `LOCAL_PEERCRED` on macOS), refuses a line from a user not listed for its kind, and writes the sender's number on the line as `by`. Approvals and deletions come from the web process's user; blocks and unblocks from it and the admin program's user (plan S7); a `revoke` from the web process, the admin program and the worker.

**`revoke`.** A line `{kind: revoke, submission, workflow, content_hash, reason}` says that the approval of that hash no longer stands; `reason` is one of `edited` (the owner changed the text), `not_saved` (the approval line was taken but the database write failed), `blocked` (the account was blocked), `scan_failed`, `hash_changed` (the worker's check stopped it), `closed`. It is written **before** an approved submission leaves `approved` by any path (the answer is `record_unavailable` and nothing changes if the record cannot be reached) and when an approval's database write fails. **An approval in the record must be read together with the revokes of the same hash** (the lookup of 16.14 lists both, `revokes` and `total_revokes` beside `approvals` and `total`): an approval with a later revoke is not an approval to merge. The appender holds a lock while it waits for the disk, so a slow disk makes a sender wait up to its 2 seconds and then fail closed; this is noted for the launch checklist (S14), not solved here.

Each line also carries `at`, `by`, a number `seq` that starts at 1 and `prev`, the SHA-256 of the line before it; `appender.verify(path)` returns the number of the first line that does not fit the one before it (a changed, removed or reordered line is found there). Honest limits: a bare `O_APPEND` does not stop a positioned write on every system (on macOS `pwrite` honours its offset), so the real guarantee is the host: the file belongs to the appender's user and in S14 gets the system's append-only flag (`chattr +a` or `chflags sappnd`); and the chain alone **cannot see that the end was cut off or that the last line was changed** (nothing comes after it to disagree), which only the copy that has left the machine can show: the off-machine copy shows it. **The record leaves the machine in batches, about a minute behind** (`python3 -m hub_service.ops ship`, run every minute by its own user `hub-ship`, which can read the record file and write nothing there; the appender itself has no network): each batch is two new objects, the lines and a `.meta.json` with the line numbers, the first and last `seq`, the number of lines, the sha256 of the batch, **the hash of the previous batch's last line** and the hash of this batch's last line, so the far side can check that the batches follow each other. **If the host is taken over, the lines of the last minute or so may not have been sent**, and whoever has the host can stop the shipper: what the far side lacks is the end, not the middle, and the heartbeat and the alert on a shipper that keeps failing (16.21) are how that is noticed. `ops record-verify` joins the batches and checks them: the first batch begins at line 1, none is missing or overlaps, every batch's hash and link fit, and the chain begins at `seq` 1 with no number missing; it prints the last `seq` and its hash, and with `--against` compares them with the appender's file.

**A line half written** (a crash, a full disk) is found at the next start: the appender gives it its newline, records it as a **known bad line** with a `repair` line that carries the bad line's number and hash, and the chain goes on after it; `verify` accepts a bad line only with that record after it. A write is checked for the number of bytes written and a short one is finished; a failed one is refused, and the next line first repairs what it left.

**What the record proves.** That a line was written and **was not changed afterwards** (with the off-machine copy). It does **not** prove that what it says is true: a web process that was broken into can ask for a false approval (the listed user is the same process), and the record then holds it faithfully. The sender's number on each line shows which system user wrote it, no more.

**The web process** sends a line with `record.send` and **fails closed**: no answer, a refusal or no socket is `record_unavailable` and the action is not done. This file is allowed to import `socket` for the local socket only (a source test says so). **The off-machine copy** (a remote append target or a shipped log) is host work in S14; this version writes the local file and nothing leaves the machine yet. After any restore the deletion and block lists are re-applied from that copy (ADR 0002 section 8).

**Leftover risk** (plan, section 5 item 6): a web process that is broken into can ask the appender for a **false** approval from then on; it cannot remove or change a line already there.

### 16.14 The admin program

`python3 -m hub_service.admin` is a **separate program that listens on a Unix socket and on no TCP port** (`HUB_ADMIN_SOCKET`). The socket is made with mode **0660** (owner and one group; `HUB_ADMIN_GROUP` names the group; in the deployment of S14 it is the admin user's own group, so only that user and root can open it), so only the one gate that is allowed can connect at all. It has **no public route** (a test: `/api/health`, `/api/me` and the sign-in routes are 404 there, and no `/admin` route exists on the public listener). The tailnet gate (`tailscale serve`, run by root, which sets the identity header to the caller) forwards to the socket; the public proxy never does, and **no local TCP port stands between them** (a port on the machine could be reached by any process on it with a header it made up). A left-over socket file from an earlier run is replaced; anything else at that path is left alone and the start fails.

**What it reads.** Only its own settings (16.1): the database, `HUB_ID_HASH_KEY`, the appender socket, its own socket, name, header and operators. It does not read the sign-in secret, the client id or the address key, so a break-in of this program does not hand them over.

**Every request, in this order.**
1. **`Host`** must be exactly `HUB_ADMIN_HOST` (a name has no case): else `400 bad_host`. A page that makes a browser reach this program under another name gets nothing.
2. **`Origin`**, when the request has one, must be `https://` and that name (or `http://` for `localhost` and `127.0.0.1`): else `403 bad_origin`. This holds for `GET` too (a lookup writes an audit row), so a page of another site cannot make an operator's browser read or write anything here. A request with no `Origin` (a script, `curl`) is allowed.
3. **Identity**: the tailnet proxy puts the caller's identity in one header, `HUB_ADMIN_HEADER`; `HUB_ADMIN_OPERATORS` lists `identity:number` pairs (for example `demo-op:7,demo-two:8`; letters, digits, `.`, `_`, `@`, `-`; every identity and number different). A missing or unlisted identity, or one that differs in case or by a space, is `401 unauthorized` on **every** route before anything is read or done. A `POST` must be `application/json` with an object body (`{}` when it has no fields).

**About the header's spelling.** A WSGI program sees `X-Tailnet-User` and `X_Tailnet_User` as one name and cannot tell them apart, so a client could pass the underscore spelling past a proxy that only strips the hyphen one. This is why the listener is a socket that only the proxy can reach: the header can only be the one the proxy wrote. **Honest limit:** the header is as good as the proxy and the socket's group; a person with a shell on the machine is already trusted with the database.

**The audit and the log.** The actor is `operator:<n>` (the number from the list, never the identity text). The log line has `user=-` and the operator in its own field: `operator=<n>`.

| Route | Does | Audit row (target) |
|---|---|---|
| `GET /admin/state` | `{"paused": bool}` | none (a read) |
| `POST /admin/pause`, `/admin/resume` | the switch of 16.12, at once | `pause` / `resume` |
| `POST /admin/block` `{"github_id", "reason"}` | a block as in 16.12 (the record first; `record_unavailable` and nothing done if it cannot) | `block`, `idhash:<first 12 hex of the hash>` |
| `POST /admin/unblock` `{"github_id"}` | the reverse | `unblock`, `idhash:<12 hex>` |
| `POST /admin/refresh-roles` | the worker syncs at its next look (16.11) | `refresh_roles` |
| `GET /admin/audit?limit=n` | the newest rows first (1 to 200, default 50): id, time, actor, action, target | none |
| `GET /admin/approval?hash=<64 hex>` | who approved this content hash, and every `revoke` of it | `lookup`, `approval:<first 12 hex>` |

A body with a field more or less than listed, a number written as text or as `true`, or a reason outside `spam`, `abuse`, `other` is `400 bad_json`. No route lists, reads or returns a submission's text. An audit target is a kind and a number, or exactly `idhash:<12 hex>` (a block) or `approval:<12 hex>` (a lookup) with the first 12 hex characters of a hash (a prefix that finds a row without naming anyone), never text (16.12).

**The approval lookup answers from the off-machine record only.** The program asks the appender (16.13) one read-only question, `{"find": "<64 hex>"}`; the appender reads its own file and answers `{"approvals", "total", "skipped", "chain"}`: the **newest 20** approvals of that hash (the approving maintainer's numeric id, the submission number, the workflow slug, the time), **how many there are in all**, how many lines of the file **could not be read** (counted and skipped, never an error), and **whether the whole file is in order** (`verify`). The admin answer adds `found` (`total` above 0). **The database is never consulted**, so a database edited by hand to say `approved` does not make a hash approved: `found: false`. If the appender does not answer, or answers with anything but this shape, or the system user asking is not listed under `find` in `HUB_APPENDER_WRITERS`, it is `503 record_unavailable`, never "not found". **Read `chain` before trusting the answer**: `false`, or `skipped` above 0, means the record is damaged and neither "found" nor "not found" can be trusted. The owner uses this before merging a pull request (SPEC 15.8). It proves a line was written, not that a person made the approval after a break-in of the web process (plan section 5, item 6; 16.13).

### 16.15 Submissions and ownership

**Routes** (all need a session; those that change something also the `Origin` and CSRF token of 16.8 and a JSON object body):

| Route | Body | Does |
|---|---|---|
| `POST /api/submissions` | `{"workflow": {...}}` | makes a **draft** and reserves its id (`ctx.intake("draft")`); `201` |
| `PUT /api/submissions/{id}` | `{"workflow": {...}}` | replaces a draft, a returned, a `scan_failed` or an **approved** submission: whatever it was, **it becomes a `draft`** and must be submitted again (the checks, the licence and the notice are made again, and the caps apply at the submit). The same text sent again to an approved one is `unchanged` and changes nothing. The state is judged inside the transaction. The approval of an approved one is first taken back in the record (`revoke`, 16.13). The workflow's `id` must be the reserved one (`ctx.intake("edit")`) |
| `POST /api/submissions/{id}/submit` | `{"licence": "CC-BY-4.0", "notice_version": "<current>"}` | `draft` to `pending` (`ctx.intake("submit")`) |
| `POST /api/submissions/{id}/withdraw` | `{}` | to `withdrawn` from `draft`, `pending`, `returned`, `scan_failed` or `closed`; needs no intake guard, so it works while intake is paused |
| `GET /api/submissions/{id}` | | one of the caller's own |
| `GET /api/submissions` | | the caller's own, newest first, 100 a page, without `problems`; `?before=<id>` gives the page after that id and the answer's `next_before` is the id to ask with (null at the end); a `before` that is not a number is `not_found` |

The queue routes (`/api/queue/...`) come with the review queue; likes, favourites and search with their own slices.

**What an answer holds.** Only fixed fields: `id`, `workflow_id`, `state`, `content_hash`, `created`, `updated`, `licence_at`, `notice_version`, `problems`, and on one read `return_reason`. **No answer holds a piece of the submitted text, except the owner's own read of one submission (`GET /api/submissions/{id}`), which adds `workflow`: the person's own file, so the edit form is filled from the server and not from a copy in the browser.** The list, every other person's call and every error never hold it. A problem is `{"where", "key", "message"}`: a place in the file (`roles[0].does.en`), the key of the message and the one-line message of `caimander hub check` (same wording, the service's language). An unknown field is reported with an empty place, so a name the writer chose is not echoed. The `problems` of a refused submit are in `error.problems`.

**States and moves.** `draft`, `pending`, `returned`, `approved`, `pr_open`, `published`, `scan_failed`, `closed`, `withdrawn`. The only code that changes a state is `submissions.move`, which allows exactly:

| From | To |
|---|---|
| `draft` | `pending`, `withdrawn` |
| `pending` | `returned`, `approved`, `scan_failed`, `withdrawn`, `closed` (the account was blocked) |
| `returned` | `draft`, `withdrawn` |
| `approved` | `pr_open`, `scan_failed`, `draft` (the owner's change), `closed` (the account was blocked), `pending` (only the worker's own stop, 16.17) |
| `pr_open` | `published`, `closed` |
| `scan_failed` | `draft`, `withdrawn` |
| `closed` | `draft`, `withdrawn` |
| `published`, `withdrawn` | nothing |

Any other move is `409 invalid_state` (a test tries all 81 pairs). This part makes the moves of the owner (`draft` to `pending`, `returned` to `draft`, to `withdrawn`); the maintainers' moves come with the queue (approve, return) and the worker (the pull request).

**On arrival.** The body is a JSON object with exactly the fields of the route. The workflow's `id` must match the id pattern of 15.1 or the answer is `bad_workflow` (nothing is stored). **`author` is set from the session's GitHub login**, whatever was sent. **`contributors` keeps only the submitter, written as the session's login** (not as it was typed): any other login is held back (`claimed`) for a maintainer to confirm in the queue and is not in the stored file. The stored bytes are the workflow written one way (JSON, two spaces, `ensure_ascii` off, a final newline; a lone surrogate stays as an escape), **at most 64 KiB**, and `content_hash` is the SHA-256 of exactly those bytes: what the queue will show and what approval will fix (ADR 0002 section 3). The 64 KiB is the size of those bytes, after the rewriting (not of what was sent). A draft may be saved with problems (they are listed); **submit sets `author` (and the submitter's entry in `contributors`) to the login the account has at that moment**, because a GitHub account can be renamed after the draft was made, writes the bytes and the hash again, and **checks them with today's rules**; ownership is always by the numeric GitHub id, never by the name; the worker that opens the pull request (S10) writes the author once more from the account at that moment and, if it differs, stops and asks for a new approval, because the hash changes (format of 15.1, then the scan of 15.3, as the command does) and refuses with `check_failed` if any remain.

**Licence and notice, by the API itself.** A submit must carry `"licence": "CC-BY-4.0"` (exactly, never assumed) and `"notice_version"` equal to the current version of the privacy notice (`1` until the notice is written, S12): otherwise `licence_required` / `notice_required`, a body with another field is `licence_required`. Success stores `licence_at`, `notice_version` and the same time in `consents`.

**Account age.** `HUB_MIN_ACCOUNT_DAYS` (default 7): a GitHub account younger than that may neither make a draft nor submit (`account_too_new`). The creation date is read once at sign-in; a **missing or unreadable date is a refusal** with the same code (fail closed). Exactly the limit passes, one second short does not.

**Ids and reservations.** An id is reserved for the user at the first draft for **30 days**; every change and the submit push it 30 days on; the worker deletes the rows that are over. An id is refused (`id_taken`, one answer for every reason, so nobody learns which) when it is in `workflow_owners` with no owner (it came from git: nobody may edit it here) or with another owner, is reserved by another user, or is in a live submission (`draft`, `pending`, `returned`, `approved`, `pr_open`, `scan_failed`), the caller's own included (they change that one). The owner of a published workflow (`workflow_owners.owner_github_id`) may make a new draft with that id: a change to their own file, by the same path. A maintainer marking an id as reserved comes with the queue slice.

**Returned and unchanged.** When a submission is returned its hash is kept (`returned_hash`). A submit whose content hash equals the **last returned hash of the same account for the same workflow id** (on any of its rows, a withdrawn one too) is `409 unchanged`: withdrawing and starting again with the same text does not get round it.

**Withdraw** moves to `withdrawn`, **frees the id at once** (the reservation is deleted) and **deletes the text** of the row: only the hash, the state and the dates stay. One account holds at most **10 reserved ids** at once (`too_many_reserved`); every id that is live (`draft`, `pending`, `returned`, `approved`, `pr_open`, `scan_failed`, `closed`) is also protected by a **unique index over the live states** in the database, so no code path can hold one id twice.

**Others cannot see it.** Every route that names a submission looks it up **by id and owner together**: someone else's, one that does not exist and a value that is not a number all give the same `404 not_found`, byte for byte except the request id (a test compares them for every route and every state).

**A refusal still costs one.** The guard of 16.12 counts a use of its rate rule inside the transaction; when the request is then refused for a business reason (`id_taken`, `check_failed`, `unchanged`, `invalid_state`, a changed row), the transaction is rolled back and the use is counted again outside it, so a person who tries a taken id 31 times in an hour gets `rate_limited` on the 31st. This differs from "a refused try is not counted" of 16.12, which is about the rate rule refusing: that one is not counted twice, and the refusals of the guard itself (a cap, a block, pause) are not counted at all.

**Limits on the real routes.** The guard of 16.12 and the row it allows are in one `BEGIN IMMEDIATE` on every route above, so twelve requests at once from one account get in at most 5 drafts or 3 pending, and twelve accounts at once into a queue with room for three get exactly three (three tests, each of which fails when the transaction is taken away). Pause, the block, the caps and the rate rules answer with their fixed codes on these routes.

### 16.16 The review queue

**Routes** (maintainers and admins only; every one needs a session, the `Origin` and CSRF token of 16.8 for the three that change something):

| Route | Body | Does |
|---|---|---|
| `GET /api/queue` | | the pending submissions, oldest first, at most 100: `id`, `content_hash`, `updated`, `own`, and the number of claimed and confirmed contributors. **No text, no workflow id** |
| `GET /api/queue/{id}` | | one pending submission: its hash, the **framed view** in English and Chinese, and `claimed` (index and whether confirmed) |
| `POST /api/queue/{id}/approve` | `{"content_hash": "<hex>"}` | approve exactly the bytes whose hash the page showed |
| `POST /api/queue/{id}/return` | `{"reason": "..."}` | give it back with a reason |
| `POST /api/queue/{id}/confirm` | `{"index": n, "content_hash": "<hex>"}` | confirm that one claimed contributor agreed, on the page whose hash is given |

**One refusal for everyone else.** A signed-out caller, a bad token, a blocked maintainer, and an ordinary user all get `403 forbidden` on every queue route, so the queue's existence says nothing about who is asking. A copy of the maintainers file that is too old is `503 roles_stale` on every route that needs a role, queue included (16.11): the roles are not guessed. A session older than 12 hours (`YOUNG`) is refused on all five routes with `reauth_required` (401): at 11 hours 59 minutes it passes (fake clock).

**The framed view.** The text of a submission leaves the service only here and only inside the frame of 15.7 (`aiseo.frame`, the same code that builds the site files): a sentence before it, the two edge lines with the submission's number and the first 8 characters of the hash of what is inside, `| ` on every line. The workflow's id is written inside the frame (`id: ...`) and nowhere outside it, and the claimed contributors are listed inside it, marked confirmed or not. The hash shown for approval is the hash of the stored bytes (16.15).

**Nobody judges their own.** Approve, return and confirm are refused with `own_submission` when the submitter's GitHub **numeric id** is the caller's, whatever the login is now.

**Approve** does these in one `BEGIN IMMEDIATE` transaction, in this order, and stops at the first that fails:
1. the role again (`require_role`, a fresh read of the copy: a maintainer removed between the page and the click is refused, a test removes the role between the first check and the write), the submission is `pending`, not the caller's own, **the submitter's account is not blocked** (if it is, the submission is closed instead, audit `closed`, and nothing is approved), and **the caller did not confirm a contributor of this submission** (`same_person`: confirming and approving are two people);
2. the hash in the body equals the hash in the row now (`stale_hash` otherwise: a change after the page was drawn, a confirmation, an edit);
3. the scan of 15.3 and the format check run again on the stored bytes with today's rules: a hit moves it to `scan_failed` (no approval is written; audit `scan_failed`) and the answer lists the problems (place, key, message); the owner can edit it (it becomes a draft);
4. **the line `approval` (submission, workflow id, content hash, maintainer) is sent to the off-machine appender first** (16.13). If it is not taken the answer is `record_unavailable` (503) and nothing is approved. Only then the row of `reviews` (with `hash_approved`), the move to `approved` and the audit row are written. If the database write fails after the line was taken, a `revoke` with reason `not_saved` is sent at once, so the record does not keep an approval that has no row; and the worker needs the row anyway.

An approval is valid while the state is `approved` **and** the row's hash is the approved one (`submissions.approved_hash`). A change by the owner after approval (the `PUT` of 16.15 on an `approved` one) takes the approval back in the record (`revoke`), makes it a **`draft`** (not `pending`: nothing was checked yet), clears every confirmation and changes the hash; it is in the queue again only after the owner has submitted it (the checks, the licence, the notice and the caps). The old approval and the old page cannot approve the new text. The record keeps both lines: the approval and its revoke.

**Return** takes a reason of one line, at most 300 characters. It is refused (`bad_reason`) when it contains a control character, or when the scan of 15.3 refuses it (all `bad_reason`), or when **any run of 12 characters of any text of the submission** appears in it (`reason_quotes_submission`). Both sides are first put through NFKC, lower-cased and reduced to their letters, digits and marks, so full-width letters, dots, hyphens, no-break spaces and any other punctuation or space cannot break a quote up: a reason names a place (`cards[0].text.en`) and a rule (`url`), it does not quote. A good reason is kept, shown to the owner on `GET /api/submissions/{id}` (16.15) and the hash is kept so an unchanged resend is refused.

**Confirm.** A contributor named by the owner is held in `claimed` and is not in the stored file (16.15). A maintainer confirms one by its index in the list: the stored file then names that person and no other, so **its hash changes** and the approval must be of the new hash (the maintainer saw the new page); the body carries the hash of the page the maintainer saw and a different one is `stale_hash` (a page drawn before the owner replaced the file cannot confirm whoever stands at that index now). A maintainer cannot confirm a contributor who is themselves (`same_person`, by login, any case), and **the maintainers who confirmed a submission cannot approve it** (`same_person`): two different people are needed. This is the range accepted today: a second account of the same person still gets past it, which ADR 0002 accepts. Confirming twice changes nothing; one confirmation never confirms another. The owner's own edit drops every confirmation. A file of the wrong form has no view: the answer is `bad_workflow`, never a crash.

**Blocking.** When an account is blocked (16.12) what it has `pending` or `approved` is moved to `closed`, each with an audit row `closed`, and an approval that stood is revoked in the record.

**Audit.** `approve`, `return`, `confirm` and the second scan's `scan_failed` write an audit row with actor `maintainer:gh:<id>` (the GitHub numeric id; `reviews.maintainer_id` holds the same number) and the target `submission:<n>`.

### 16.17 The worker's pull request

The part of the worker (16.11) that is allowed to talk to GitHub as the App. It runs in the worker only (about every 30 seconds, with the back-off of the maintainer sync after a failure), and **the web process never imports it and its settings hold no key** (a test starts the web application with the key file unreadable, and reads the source of every web module for the key's name). The private key file is handed to `openssl dgst -sha256 -sign`, so the key is never in the worker's memory either; the App's token (RS256, 9 minutes) asks GitHub for one **installation token per repository, cut down to**: on the bot's fork `contents: write`, `metadata: read`; on the repository `pull_requests: write`, `metadata: read`. Nothing else is asked for (no `workflows`, no administration, no contents write on the repository, no secrets): a test compares the requests with this list.

**From approved to a pull request** (for each `approved` submission, oldest first, at most 20 a round). One write first (`publish.check_before_opening`), in which:
1. the approval still stands: the review row's hash equals the row's, and the SHA-256 of the stored bytes equals it, or the submission goes back to `pending` (audit `hash_changed`); a submitter who has been blocked meanwhile is closed (audit `closed`) and nothing is opened;
2. **the author is written once more** from the login the account has now: if it differs from the one in the file (a rename since the approval) the file and its hash change, so the approval does not cover it: the new bytes are stored, the submission goes back to `pending` (audit `hash_changed`) and the maintainers approve what is there now;
3. the scan and the format check run again with today's rules: a hit moves it to `scan_failed` (audit `scan_failed`).

**Every one of these stops first sends a `revoke` to the off-machine record** (16.13: `hash_changed`, `scan_failed`, `blocked`), because the approval of that hash then no longer stands; if the record cannot be reached the stop is not made and the next round tries again (an approval is never dropped unseen). The worker's settings therefore need `HUB_APPENDER_SOCKET` (and its user listed for `revoke`) as soon as the App settings are given.

Then, with no database lock held, **every step looks first at what GitHub already has**: a pull request from `<fork owner>:hub/<submission>-<the whole hash>` (any state) is used only if it is **ours and right**: `head.ref` is the branch, `head.repo.full_name` is the fork, `user.id` is `HUB_BOT_USER_ID`, `base.ref` is the configured branch, it is open (or merged), and the file on its branch has the approved hash; a pull request found there that is still open is closed **only if it is the bot's own (`user.id`) and its `head.ref` is exactly this branch**; one of anybody else's is left alone and the next name is used; one that is closed without a merge or is not right makes the next name (`...-1`, `-2`, up to 10); else the branch is made in the fork from the head of the repository's base branch if it is missing; the file `workflows/<id>/workflow.json` is written to the branch only if it differs; the branch's file is read back and its SHA-256 must equal the approved hash; and only then the pull request is opened (`maintainer_can_modify` **false**, base branch, a title and a text that hold the numbers, the workflow id and the single line `Content-SHA256: <hash>` that `pr-check` compares (15.8), and nothing the contributor wrote). A crash at any point and a retry give exactly one branch and one pull request; **a restored database finds the pull request again by its branch**, not from its own memory. A last write moves the submission to `pr_open` and stores the number and the branch, if it is still `approved` with the same hash; if the owner changed it meanwhile, that pull request is closed again. **A failed call makes that submission wait** (`pr_next`): 30 seconds, then twice as long each time up to an hour; the others go on meanwhile. **Only a fault of this submission is counted** (`pr_fail`): GitHub refusing its content (422), the file read back not being the approved one, no branch name left; at the 8th such fault it is closed (record told first, `revoke` reason `closed`) with `close_reason` `publish_failed`, which its owner sees. **A fault of GitHub or the network (5xx, no connection, 403, 429, an answer of an unknown shape) only waits and is never counted**, so an outage of an hour closes nothing. The approval was already sent to the off-machine record when the maintainer made it (16.16); the worker sends nothing there.

**Following it.** The worker looks **every 5 minutes** (`POLL_EVERY`), with **one list** of the bot's open pull requests (100 a page, at most 5 pages), and reconciles it with the `pr_open` rows: a row whose pull request is open stays; one that is gone from the list is read once by its number. **A pull request is believed only if it is ours** (`head.ref` is the stored branch, the fork, the bot's id, the base branch), else nothing is concluded from it. **Merged** into the base branch gives `published` (the submitter is stored as the owner of the workflow id in `workflow_owners`, the reservation is deleted); **closed without a merge** gives `closed` with `close_reason` `closed_unmerged`; open stays. **A merge is believed as GitHub reports it: the merged file is not compared with the approved hash here**; what stands between a pull request and the base branch is the owner's own review, CI and the branch rules (15.8, ADR 0002 section 8). **Every way a pull request ends, the branch in the fork is deleted** (a missing one is fine). An open pull request **by the bot** whose branch is of the form this job makes (`hub/<number>-<64 hex>`, optionally `-<number>`) that **no row has** is closed; any other pull request, and any of another user's, is left alone and its branch deleted (a stray after a restore or a crash; only when the whole list was read). **A blocked submitter's open pull request is closed** by the worker in its next round, the `revoke` (reason `blocked`) first, and the row becomes `closed` with `close_reason` `blocked`; **no call to GitHub is made while the database is locked for writing**: the row is changed and committed first, then the pull request is closed and the branch deleted, and if that fails the pull request is a stray that the next round closes. The installation tokens are kept until 5 minutes before they run out. One submission that breaks (any exception) does not stop the others; only the class name is logged. The owner can then change a `closed` one and send it again, or take it back.

**Comments and reviews.** From the pull request's **comments and the text of its reviews** (every page, 100 a page, at most 5) the worker keeps only those whose writer's **numeric GitHub id** is a maintainer or admin in the fresh copy of the maintainers file (16.11), who is not the submitter and is a person (`user.type` is not `Bot`) and whose text is not empty: the login is never looked at. **When the copy of the roles is not fresh (16.11) nothing is taken and nothing is deleted** (a stale copy says nobody is a maintainer, which would erase every note). A note is cut to 2000 characters (never refused whole) and kept as data in `pr_notes` (kind, GitHub's number, writer, text, `updated_at`); **an edited one is updated, one that was deleted on GitHub (or whose writer lost the role) is deleted here**, and the last look is made when the pull request ends, so the maintainers' words stay. They are shown **only to maintainers**, in the queue (16.16) and after the end too (states `pending`, `pr_open`, `closed`, `published`), **inside the frame** of 15.7, line by line with `| `. **The author never gets them**: the author's routes carry only `close_reason`, a fixed code (`closed_unmerged`, `blocked`, `publish_failed`). Tests: a stranger, a user with a maintainer's login and another id, a bot, the submitter, a removed maintainer, an empty review: not stored; a 5000-character note: cut; the same one read twice: stored once; 130 comments: all read; an edit updates, a deletion removes.

**The key and the tool.** The signing tool is run **by its absolute path** (`HUB_OPENSSL`, default `/usr/bin/openssl`), never looked up in `PATH`. At start-up the worker refuses to run unless the key file exists, is a plain file (a link is not followed), belongs to the worker's own user, and has no permission for group or others (mode 0600 or tighter), and the tool is an executable file. **The key must have no passphrase** (`openssl` runs without a terminal and would stop). Failure prints a fixed message naming the setting, never the path.

**Before the first real use** (ADR 0002 step 5), by hand and with the real accounts: the bot account's fork, the App installed on both, a cross-repository pull request with "allow edits" off, **Actions switched off on the fork** (so the fork's branches run nothing), and what CI does with it. ADR 0002 section 8.1 lists what the documentation does not settle and the alternatives. The steps F1, F2, F3 and F5 are run by one command, `python3 -m hub_service.manual_test` (it shares the worker's signing and token code, prints one line a step with only an HTTP number on a failure, never a token, a key path or an answer of GitHub, and removes its test pull request and branch); F4 is a look at the screen (`docs/plans/hub-github-manual-test.md`). The code is tested only against a fake GitHub on this machine; nothing in this section has met the real one.

### 16.18 Likes, favourites and search

**What can be liked or found.** Only a **published** workflow: the worker (`HUB_WORKFLOWS_DIR`) reads `workflows/<id>/workflow.json` of every folder (plain files only, no links, the folder name an id, **filtered first and then cut at 2000**, so junk folders cannot push real ones out), **once**, and about once a minute, when the hash of **those same bytes** has changed (the fingerprint and the index are made from one read, so a file that changes meanwhile is seen in the next round), **rebuilds in one transaction** the table `published` (id, titles, industry, agent count) and the full-text index (`search_index`, FTS5) from the same files the pages are built from. A draft, a `pending`, an `approved` or an open pull request is in neither, so it is not found and cannot be liked (`not_found`). A file that is not a valid workflow of its own folder (a half-written one too) is left out of that round. **A folder that cannot be listed, or in which no file is valid, is a failure: nothing is changed and the old index stays** (a vanished checkout does not unpublish everything). **Likes and favourites are never deleted by a rebuild**: they are read through `published`, so a workflow that is out of the files for a round and comes back has them again; `GET /api/likes` and `GET /api/favourites` list only ids that are published now. (An orphan that stays absent is kept; a purge after 30 days of continuous absence is a decision for later and is not made here.) **Likes are not shown as counts to anybody**; before a slice shows a count it must decide the least account age for a like to count and whether a block deletes the person's likes (plan S13).

| Route | Does |
|---|---|
| `PUT /api/likes/{id}`, `PUT /api/favourites/{id}` | mark (again is the same, 200); an id that is not a published workflow, in any form, is `404 not_found` |
| `DELETE /api/likes/{id}`, `DELETE /api/favourites/{id}` | take back (also when there was none: 200) |
| `GET /api/likes`, `GET /api/favourites` | the caller's own ids, in id order |
| `GET /api/search?q=` | at most 20 results `{id, title{en,zh}, industry, agents}`, by relevance of the index and then id: **likes and favourites do not enter any ordering or any query** (a test likes a result and sees the order unchanged, and reads the source of the search) |

Marks need a session, the `Origin` and the token (16.8). The tables hold a user and a workflow id and **no time** (a test reads the columns). Likes and favourites share the rate rule `like` (60 a minute per account), search has `search` (20 a minute); neither is an intake route, so **reading, search, likes and favourites keep working while intake is paused**; a blocked account is refused by the guard like on every route.

**A query is only words.** `q` is at most 100 characters without a control character (else `bad_query`); it is lower-cased and cut at spaces into at most 8 words of at most 40 characters; a word with no letter or digit is dropped (a word of signs would match everything); the text is **NFKC-normalised** first, in the query and in the index alike (full-width letters are the usual ones); each remaining word is written **as one quoted literal phrase of its tokens** (a quote inside it doubled) and the phrases are joined with a space, so all of them must be found. `AND`, `OR`, `NOT`, `NEAR(...)`, `*`, `col:`, `^`, parentheses and quotes are therefore plain text: `zeb*` does not find `zebra`, `title:zebra` finds nothing that does not hold the words `title` and `zebra`, `or` finds what holds the word `or`. A query that leaves no word answers an empty list, not an error. No regular expression and no SQL is built from the text. A character of Chinese, Japanese or Korean is a token of its own in the index and in the query (they have no spaces), and **a run of them typed together is one phrase, so its characters must follow each other in order** (`碼頭` does not find a text that has `頭` before `碼`); separated by a space they are separate words and may be anywhere. This is character matching, not word segmentation: `碼頭` also finds the middle of a longer word. **A search is run by SQLite's FTS5 with the `unicode61 remove_diacritics 2` tokenizer, which needs SQLite 3.27 or newer**: at start every program that migrates checks the version and the tokenizer and, if it is missing, stops with a clear message (`svc.db_no_fts5`) before it touches the database. **Results are JSON strings**: the title of a workflow is data, answered with `application/json`, `nosniff` and the CSP of 16.9; a page that shows it must set it as text. **If an agent or the command line reads this endpoint**, what it hands on to a model must be framed like any contributed text (15.7), since a title is written by a contributor.

### 16.19 Deleting, exporting and expiring accounts

| Route | Does |
|---|---|
| `GET /api/me/deletion` | a look, changing nothing: what goes (`removed`: submissions, likes, favourites, reservations, as counts) and what stays (`stays_public`: open pull requests, published workflows, workflows the person owns; `stays_on_record`: what the off-machine record keeps, below). The deletion page shows it **before** the button. |
| `DELETE /api/me` | deletes the account. The body is exactly `{"confirm": "delete"}` (else `confirm_required`, nothing changed). Needs a session, the `Origin` and the token (16.8), **and a session made in the last 12 hours** (else `reauth_required`, as for a maintainer's action); 3 an hour per account (`delete_account`); **works while intake is paused**; clears the session cookie. |
| `GET /api/me/export` | the person's own data as JSON: the account, consents, up to 200 submissions (the workflow, its problems, the decision and return reason of each review and when, **no maintainer id**), reservations, likes, favourites, the workflows they own, and the audit entries that name them. **No** pull-request notes and nothing of other people. `truncated` says when the list was cut. 5 an hour per account (`export`). |

**A blocked person may still use the three routes of this section** (they need a session, as always): a block must not be a reason to keep someone's data. The block itself is a keyed hash and is not touched. **Decided (S13):** sign-in gives a blocked person a **restricted session** for these routes only (16.20); a block still ends the sessions that exist when it is made.

**Order of operations: one transaction from the read to the commit** (`BEGIN IMMEDIATE`). (1) The person's approved submissions are read; (2) the rows are written (not yet committed): (3) the `deletion` line with the keyed hash goes to the appender (16.13), then one `revoke` line (reason `closed`) for each approval that stood; (4) commit. **No answer from the appender at (3) rolls everything back** (`record_unavailable`, 503) and the same call works later; a database that fails at (2) leaves the record unwritten. The one case left is a commit that fails after the record was told: the record then has a deletion line for an account that is still there, and the next try (or a restore, below) makes it true. In (2): the user row is deleted, which takes the sessions, consent, submissions with their reviews and notes, reservations, likes and favourites with it (foreign keys, cascade); `workflow_owners` of the person become "no owner" (the id stays taken); a maintainer's id in `reviews`, `pr_notes` and `confirmed_by` becomes `0`; audit actors that were the person become `deleted` and targets naming `user:N` or one of their submissions (`submission:N`) are emptied (a number is never given again: `users` and `submissions` are `AUTOINCREMENT`, migration 12); the person's rate-limit rows go; the keyed hash goes into `deletions`; an audit entry `delete_account` names only the first 12 characters of the hash. After it no table holds the person's numeric id or login, with these exceptions: `role_cache` (the ids of the public maintainers list, rewritten by the worker from that list); **a contributor's name that another person wrote into their own submission** (the `claimed` and `contributors` of a workflow) stays, because it is that other person's text; and a **keyed hash** of the id in `deletions`, `blocks` and `confirmed_by` (below). Every connection sets `PRAGMA secure_delete = ON` so a deleted row is overwritten, and the runbook (S14) runs `VACUUM` on a schedule so the free pages shrink; a backup made before a deletion still holds the person until it is old, which the runbook states.

**`confirmed_by` is a keyed hash.** The list of maintainers who confirmed a contributor holds the keyed hash of each maintainer's id (the one of the block list), not the number, and approving compares hashes. Deleting an account leaves it alone, so a maintainer who confirmed a contributor, deleted their account and signed up again is still refused as `same_person`.

**An open pull request.** (The pull request is closed by the worker's next round, **at most one polling interval later**, and only while the worker is running; the deletion page says so.) The submission row goes with the account, so the pull request is a stray: a flag (`stray_check`, set in the same transaction when the person had an `approved` or `pr_open` submission) makes the worker's next round list the bot's pull requests (the flag is cleared when the look starts and set again if the look fails, so a deletion during a look is not lost) and close every one that no submission has, **and delete its branch in the fork** (the reconciliation of 16.17). The pull request stays open until then (at most one polling interval; the worker must be running). A deletion while the pull request is being made is closed the same way; the job tolerates the vanished row.

**What stays public.** What was merged into the repository (the workflow file and its history in git, with the licence given at submission), pull requests not yet closed, and a deleted maintainer's review on GitHub itself. **A pull request that was closed stays public for good** (a closed pull request, its comments and the fork's commits remain visible on GitHub); closing one is not erasing it. Those are on GitHub, not in this database; deleting the account does not remove them.

**What stays on the off-machine record.** The record is append-only (16.13) and is never rewritten. It holds: `approval` lines, which carry the **approving maintainer's numeric GitHub id in the clear** and the submission's content hash; `revoke`, `block`, `unblock` and `deletion` lines, which carry the **keyed hash** of an id and codes, never a login. The privacy notice (S13) must say this. **Whether this is lawful and enough for a given jurisdiction is a question for a qualified reader of the law; it is not settled here.**

**A block survives deleting.** A block is a keyed hash in `blocks`, not a row of the account, so a blocked person who deletes and signs in again is refused again (16.12). Deleting does not lift it. **A block ends after 2 years** (ADR 0002 section 9; decided by the PM): the worker's hourly round sends an `unblock` line with the reason `expired` to the record (the only unblock that has a reason), deletes the row and writes an audit entry by `system`; if the record does not answer the block stays. A maintainer can block again; an operator can still unblock earlier (16.14).

**Inactive accounts.** Once an hour (**never in the first round after the worker starts**) the worker (with `HUB_ID_HASH_KEY` and `HUB_APPENDER_SOCKET`) deletes up to 50 accounts whose last sign-in (the day they were made, when they never signed in) is **730 days or more** ago, in the order above with the actor `system`. **Maintainers and admins are not exempt.** **Safety stop:** when the newest sign-in of anybody in the database is more than 30 days old, the clock or the database is wrong, and the whole round deletes nothing and logs an error. Without the record nothing is deleted and the next round tries again; one account that fails for another reason is logged and skipped, and the others are still tried. The same round **prunes**: drafts and returned submissions not touched for 90 days, and audit entries, reviews and deletion-ledger rows older than 730 days (a `pending` or `approved` submission is never removed by age, and **the reviews of a submission that is still `approved` or `pr_open` are kept**).

**Restoring a backup.** An older copy would bring deleted people back. `HUB_ID_HASH_KEY=... python3 -m hub_service.reapply <db> <record file>` checks the record's chain (`appender.verify`) and then, line by line (a line that is not an object is skipped), in order: deletes every account made no later than a `deletion` line's time for that keyed hash; applies `block` and `unblock` lines; and for each `revoke` line takes the submission that matches (id, workflow id, content hash) back from `approved` or `pr_open`: to `closed` (reasons `blocked`, `closed`), to `scan_failed` (reason `scan_failed`), otherwise to `pending`, so it needs a new approval (the safe direction; a pull request left over is closed by the worker, which is told by the stray flag). An account made **after** its deletion line (the person signed up again) is kept. It prints the four counts only; **when the record has deletion lines and none matched an account it prints a warning and exits with 3** (wrong key or wrong file). **Use the copy of the record kept off the machine, not the one on the host, and compare its last `seq` with the newest one the appender reports** before relying on it (the runbook of S14). Run it before the service starts again.

### 16.20 The app's pages

The service serves its own pages from `hub_service/pages.py`; the look is uiux's design (`design/hub-app.md`, copied into `hub_service/static/app.css` and `site.css`). A page route is **open** (`protected=False`): it reads the session itself, so a signed-out visitor gets the sign-in page or a redirect, never the JSON refusal. **No page changes anything**: every change is a call of the API by the one script `app.js`, with the CSRF token (a `<meta name="csrf-token">` of the page; a restricted session cannot call `/api/me`) and the Origin.

| Route | Does |
|---|---|
| `GET /`, `GET /search` | search of published workflows (no session needed); likes and favourites are buttons for a signed-in person |
| `GET /signin` | what is stored, one line of consent, the button to GitHub |
| `GET /notice` | the notice again, with a Continue button, for a person whose last consent is an older version |
| `GET /privacy` | the privacy notice: the ten statements of ADR 0002 section 9 and a table of what is stored |
| `GET /mine`, `GET /submit`, `GET /submit/{id}` | my submissions (ids and states only, never a title); the submit and edit form |
| `GET /queue`, `GET /queue/{id}` | the review queue and one submission in its frame, for maintainers (`forbidden` page for others) |
| `GET /account` | the person's data, sign-out, download and deletion with the lists of 16.19; **the only page besides the notice that a blocked person reaches** |
| `GET /deleted` | what a person sees after deleting the account |
| `GET /assets/{name}` | a file of `hub_service/static/` (a plain lower-case name of the types css, js, svg, png, ico, woff2; anything else is `not_found`) |

**Who sees what.** Signed out: search, sign-in, the notice, `/deleted`; every other page redirects to `/signin`. Signed in but the last consent is not the current `NOTICE_VERSION`: every page except the notice redirects to `/notice`. A person on the block list: every page redirects to `/account`, which shows only data, deletion and sign-out and says "this account cannot submit or review; you can still download or delete your data" (no reason, no one who blocked).

**Consent and the restricted session.** Signing in records **no** consent: the callback sends a person whose last recorded notice version is not the current one (a new account, or a new version) to `/notice`, and Continue calls `POST /api/consent {"notice_version": <current>}` (anything else is `notice_required`; recording the same version again changes nothing). **The API enforces it too**: until the current version is recorded, every protected route that is not marked `allow_blocked` answers `403 consent_required`, so a person who opened `/auth/github` directly has read the notice before they can do anything. **A blocked person's sign-in gives a restricted session** (decided in S13): the callback no longer refuses them; in the guard every protected route that is not marked `allow_blocked` answers the **same** `403 account_refused` whatever the reason of the block (nothing says who blocked or why), the session is not ended by that, it lasts 12 hours like a maintainer's (`reauth_required` after), and the token and the Origin are checked as always. A blocked person needs no consent for their own data and goes to `/account` at once. The routes marked `allow_blocked`, which need neither consent nor an unblocked account, are `GET /api/me/export`, `GET /api/me/deletion`, `DELETE /api/me`, `POST /api/logout`, `POST /api/logout-all` and `POST /api/consent`. A test calls every protected route of the table and finds exactly these allowed.

**The language travels.** When the address names a language (`?lang=en|zh`), every link of the page, every redirect and every address `app.js` goes to carries the same value, and the search form sends it back; with none named nothing is added and nothing is stored. **A sign-in is the one exception, for the length of the attempt only**: `/auth/github?lang=en|zh` keeps the value in the attempt's own row (the one of the state, deleted when it is used or expires, migration 13) so the callback's redirect carries it back; any other value is not kept. A page of submitting or of my submissions says at the top when intake is paused. The labels the review frame adds itself (the claimed contributors, the comments on the pull request) are in the language of each view; the text of the stranger is not touched.

**The script and the browser.** Every call of `app.js` sends `Content-Type: application/json` (the service refuses a body or a change without it, 415). An address that is not there gives a page (404, in the frame) to a browser (`Accept: text/html`) and the JSON answer to a program; `/api/*` always gives JSON. **An unsent draft is kept in the browser** (local storage, key `hub-draft-<account>-<id|new>`, never another account's); signing out, signing out everywhere, deleting the account and withdrawing a submission clear every such key, and the footer and the notice say so. An edit page loads the saved text from the server first and keeps the form locked (no save, no submit) until that worked, so an empty form can never replace the person's text; a local draft newer than the saved one is put back only if the person says yes.

**Decisions of S13.** My submissions show the workflow id only (the text is kept for review, not for display). Likes show no counts and never change the order of results. The claimed contributors in a review are named "Contributor N" outside the frame (the API gives no logins; the logins are inside the frame with the rest of the stranger's text). The optional `HUB_SITE_URL` (an absolute https address, or http for localhost) is where the static site is: with it, search results link to `/workflows/<id>/` and the footer links back to the hub; without it those links are left out.

**Rules every page keeps.** (1) Templates are files in `hub_service/templates/`, read once; the layout wraps each page. (2) **Every value that is not the template's own markup or a text of the i18n tables is HTML-escaped** by the renderer (`pages.render`), quotes included; a value is never read as a template again, and a missing field is an error. Only html that the module made from its own templates (`Markup`) is passed through. A test renders a corpus (`<script>`, an attribute break, entities, a comment, a closing table) in both languages and checks that no tag of the data is in the output; **a later page needs no escaping of its own, and a template that writes a value some other way fails the template test**. (3) No inline script or style, no event attribute, no address that is not this service's own, so the CSP of 16.2 holds on every page; a test reads every template and every answer. (4) Texts are the i18n keys `app.*` and `notice.*`, in both tables, the English one without CJK. (5) The language is `?lang=en|zh`, else the first language of `Accept-Language`, else English; nothing is stored, and the answer says `Content-Language`. (6) Every page and file carries the security headers of 16.2, `no-store` included.

**The notice and the schema.** `pages.NOTICE_ROWS` says for each row of the notice which stored columns it tells about; `pages.NOT_PERSONAL` lists the tables with no data about a person. **A test compares them with the schema after all migrations: a new column that is in no row, or a row for a column that does not exist, fails.** The page shows every row with its columns, why and how long, and the ten statements. The notice is a **draft** until the operator's details (statement 1), the named hosting and backup providers with their countries (5) and the breach route (10) are filled in and a qualified reader has read it (ADR 0002 section 13, items 7 and 8); the page says so. `NOTICE_VERSION` is the version a submitter accepts (16.15).


### 16.21 Operations

What runs the hub, how it is saved, how it is checked on the deployed host. The steps are in `docs/runbook/hub-runbook.md`, the list that must be true
before the hub is public in `docs/runbook/launch-checklist.md`, the drills (DR1 to DR7) in `docs/runbook/drills.md`, the example files in `deploy/hub/`
(and `deploy/restore/` for the machine that tries the restore), and the host plan in `docs/plans/hub-vm-tunnel.md`. **Nothing in the repository holds a
secret or the address of a live hub, and nothing in it was loaded by systemd, nginx, nftables or the tailnet: the checklist lists what is to be checked on
the host.**

**The server.** `python3 -m hub_service` is the local demo server (one connection at a time, 10 seconds of silence). A production server runs
`hub_service.wsgi:application` under a server with workers and timeouts (for example `gunicorn --workers 2 --threads 4 --timeout 30`), behind a reverse
proxy that buffers whole requests; the service itself keeps no state in memory. **The settings are read and the migrations run when the module is
imported (a worker's start)**, so a wrong setting fails the unit at once. The web process gets its socket from systemd (`hub-web.socket`, mode 0660, the
proxy's group); the admin program has its own Unix socket and **no TCP port**, and the proxy has no admin server (16.14). The database file is mode 0660
with a group shared by the web process, the worker, the admin program and the backup user: **a broken-into web process can write the database**, and the
protection is the off-machine record (16.13), not the file modes.

**The tool.** `python3 -m hub_service.ops` (standard library only). A command that is a setting (`--encrypt-cmd`, `--put-cmd`, `--decrypt-cmd`,
`--heartbeat-cmd`, `--notify-cmd`) is **one text**, split like a shell would, so a command with dashes of its own is one argument of ours.

| Command | Does |
|---|---|
| `backup <db> (--dir <dir> \| --put-cmd "...") (--encrypt-cmd "..." \| --no-encrypt) [--heartbeat-cmd "..."]` | SQLite's online copy (safe while the service runs), encrypted by the command (a public-key tool, so the host cannot read its own backups), handed to the target under a **new name** with a `*.counts.json` beside it (table names and row counts only). **Without an encryption command it refuses** (`not_encrypted`); a plain copy needs `--no-encrypt`. The heartbeat runs only after both files were delivered. **The tool has no delete and no overwrite**: a name that exists is `backup_exists`, and the code of the backup part holds none of the words that remove or replace (a test reads it) |
| `restore <backup> <scratch> [--decrypt-cmd "..."] [--counts <file>]` | decrypts, checks `PRAGMA integrity_check`, runs the migrations, **empties `sessions` and `oauth_attempts`**, writes `hub.db` (0600, in a 0700 folder) and compares every table with the counts file; a difference is printed and the exit status is 1. A folder that already holds `hub.db`, `-wal` or `-shm` is `scratch_in_use`; a file that is not a database is `not_a_database`, and what was written is removed. The counts catch damage in transit, **not a forged backup** |
| `approvals <db> <record file>` | after a restore, before the worker: every submission that is `approved` or `pr_open` must have an approval of the same content hash in the off-machine record and no later `revoke`, **and its stored text must hash to that value** (the hash is worked out again); it prints the ids that fail and exits 1. A record with its tail cut off still has a whole chain, so the `seq` comparison with the off-machine copy comes first; a record whose chain is not whole is `chain_broken` |
| `ports <host> [--range 1-65535] [--allow 443]` | the open TCP ports of **one** address (IPv4 or IPv6: run it for each) that are not allowed (exit 1 if any) |
| `check <https url> --proxy-header <name> [--admin-host <name>]` | `Strict-Transport-Security` with `max-age` of at least 180 days; **a forged proxy header is ignored** (25 sign-in starts, each with another forged value, must meet the per-address limit's 429; the name must be the one the service believes, `HUB_PROXY_HEADER`, and the first start must not already be refused: else FAIL); SQLite 3.27+ with FTS5; with `--admin-host`, `GET /admin/state` with a forged identity header at the public address, and the same with the admin name in `Host` at the proxy on the VM itself (`--local-url`, so run the check there), must both be the **web process's `404 not_found`** (a 401 or 403 may be the admin program's own refusal, so it fails; a different `Host` is not sent to the public address, where Cloudflare's edge answers it first) |
| `alerts <path> <MiB> <health url> --notify-cmd "..."` | runs the notify command when free space is under the threshold or the health address does not answer 200; exits 1 when an alert fired and 2 (`notify_failed`) when the notify command could not send it. It looks from the same machine: an outside probe is also needed |
| `rotation` | prints the settings the runbook rotates and the steps; the keyed-hash setting is never in it (a test checks) |

The module also has the checks the launch checklist uses by hand: `mode_is`, `append_only` (`chflags` flags or `lsattr`), and `unreachable` (the
addresses of a list that are **not** cut off; from inside the VM the list must be empty: a private address, the host, a neighbour service, a tailnet
host). Only a dropped packet counts as cut off (a time-out, or `EPERM`, which a local firewall's drop gives): a refusal means a machine answered.

**What a restore does and does not.** A restore brings back the database as of the backup, so deletions and blocks made after it are re-applied from the
off-machine record (`hub_service.reapply`, 16.19); the worker starts last, after `approvals` passed and the record and the bot's open pull requests were
read, and finds each pull request again by its branch name (16.17). Every session is gone after a restore. The monthly trial runs on a **separate machine**
that holds the read credential, because the hub's VM holds only the public half of the backup key.

**The record's shipper.** `ship <record file> --state <file> --put-cmd "..." [--notify-cmd "..."] [--heartbeat-cmd "..."] [--alert-after 600]` sends the whole lines that were not sent yet as one batch (16.13) to a target that only adds. The state file (lines sent, hash of the last) moves on only after both objects were delivered. **A repeat whose answer was lost counts as delivered**: the put command gets the sha256 of the bytes in `HUB_PUT_SHA256` and must succeed when an object of that name with that sha256 is already there and fail when the name holds other bytes (`deploy/hub/ship-put.sh` does it for a target that refuses to replace, such as object storage with object lock). If the file is shorter than what was sent, or the last line sent is another line now, it stops with `record_changed`. A failure in a row for `--alert-after` seconds (ten minutes by default) runs the notify command, and again every half hour; the unit fails; the heartbeat runs after every successful run, also with nothing new, so a dead timer is a missing ping. `record-verify <folder> [--against <record file>] [--max-behind n] [--out <file>]` is the check above: it exits 1 when the far side is not a prefix of the file (cut, changed, or ahead) or is behind by more than `--max-behind` lines (wait a minute, then ask); `--out` writes the joined record, which is how the appender's file is rebuilt.

**What the checks do not prove.** They show the deployed settings at one moment. The record proves a write, not the truth (16.13); the launch checklist
also needs a test with a real GitHub account, which has to be run by a person.
