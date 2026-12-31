# caimander

[中文說明](README.zh-TW.md)

One board for commanding many AI agents across projects and machines: see what each agent is doing, what needs your decision, and how many tokens went where.

caimander is two things:

1. **A format** ([SPEC.md](SPEC.md), CSF v0): a small JSON status file any AI agent or person can write.
2. **A tool**: reads those files (plus token counts from tool logs) and shows a board. Python 3.9+, standard library only, no dependencies.

It is not tied to one AI tool: anything that can write a file can report to it.

## Quick start

**1. Teach your agents the format.** Pick one:

- **Claude Code**: install the skill as a plugin.
  ```
  /plugin marketplace add klyvechen/caimander
  /plugin install caimander@caimander
  ```
  Then add one line to your project's `CLAUDE.md`, so the agent never forgets:
  `When a task's status changes, update the caimander status file (caimander-status skill).`
- **Codex, Gemini CLI, Cursor and others**: paste [docs/agents-snippet.md](docs/agents-snippet.md) into `AGENTS.md`, `GEMINI.md` or your rules file.
- **Any AI**: tell it "Write your progress to `~/.caimander/status/<agent>.json` following https://raw.githubusercontent.com/klyvechen/caimander/main/SPEC.md".

**2. Install and check.**

```
pipx install git+https://github.com/klyvechen/caimander     # recommended (brew install pipx)
caimander check ~/.caimander/status/<agent>.json
```

Without pipx: `python3 -m pip install --user git+https://github.com/klyvechen/caimander`. If `caimander` is then not found, add the `bin` folder under the path that `python3 -m site --user-base` prints to your `PATH`.

**3. Open the board.**

```
caimander serve            # http://127.0.0.1:8787/b/<token>/
```

Choose **Projects**, **List** or **One by one** at the top of the overview. Projects puts the most unanswered cards first. List combines projects, oldest question first, with links for Choose, Write and Terminal. One by one starts with questions the board can accept. Skip leaves the question unanswered. Reload to start again. Waiting time starts when the board first sees a question. Missing observations show as unknown.

Bookmark a view with `?view=list`. Opening a view link saves that choice in one browser cookie for this board. It grants no access. Set `"board_view": "projects"` (the default), `"list"` or `"one"` in config for browsers without a preference. The same names work with `caimander render --view list`. Static exports include all cards and have no answer forms.

The private link token is created on first start in `~/.config/caimander/token` (mode 0600). To change the link, delete that file and restart. To see the board from another device, put your own tunnel in front of it (for example Tailscale Serve); caimander itself only listens on 127.0.0.1. `caimander render > board.html` writes a static page instead.

If you only look at the board on the machine that runs it, set `"local_no_token": true` and open `http://127.0.0.1:8787/`.

> **Warning:** do not turn on `local_no_token` if a tunnel or reverse proxy (Tailscale, cloudflared, ssh port forwarding, nginx and the like) leads to this port. What comes through it also arrives from this machine, so the board could be open to others with no token at all. Any other user or program on this machine can read it too.

### Phone over Tailscale

To open the board from your phone without the token, put Tailscale Serve in front of it and list your own Tailscale login in `tailnet_logins`:

```
tailscale serve --bg --https=9791 http://127.0.0.1:8791
```

```json
{"tailnet_logins": ["demo@example.com"]}
```

Serve adds a `Tailscale-User-Login` header with the account that is really calling. caimander answers the paths without `/b/<token>` only when all of this holds: `tailnet_logins` is not empty, the request comes from this machine, there is exactly one `Tailscale-User-Login` and it is exactly one of your logins, there is no `Tailscale-Funnel-Request` header, and there is exactly one `Host` header of the form `<name>.ts.net` or `<name>.ts.net:<port>`. Anything else gets 404 (429 after more than 20 failed tries from one address in a row). The token links work as before.

**Do not use Funnel.** Funnel can only listen on ports 443, 8443 and 10000, so the board on 9791 cannot be made public that way. If someone did start a Funnel to it, requests through a Funnel carry no login header (and Serve strips a forged one), so they are refused.

**Answering a card works only on this machine.** A waiting card that asks something (SPEC 3.1) shows buttons and a box only to a reader on this machine, at `127.0.0.1` or `localhost`. A phone through Serve sees the card and a note; the answer is filed on the machine itself. Any request that carries `X-Forwarded-For`, `X-Forwarded-Host`, `X-Forwarded-Proto`, `Forwarded`, `X-Real-IP`, `Via`, `CF-Connecting-IP` or a `Tailscale-*` header is never treated as local, whatever its `Host` says (it would otherwise let a tailnet reader write `Host: 127.0.0.1:<port>`). **Check it once from another device on the tailnet:** `curl -i -H 'Host: 127.0.0.1:8791' https://<your serve address>/` must be refused (404) when `local_no_token` is on and the login is not in `tailnet_logins`, and `curl -i -X POST -H 'Host: 127.0.0.1:8791' -H 'Origin: http://127.0.0.1:8791' -H 'Content-Type: application/x-www-form-urlencoded' -d 't=x' https://<your serve address>/b/<token>/answer` must be refused (403). **One thing the board cannot tell:** a proxy that adds none of these headers and rewrites `Host` to the board's own address (nginx does, by default) looks exactly like a local reader, and whoever holds a token link could then answer with a tool that is not a browser. So do not put such a proxy in front of the board; Tailscale Serve and the tunnels above send their headers.

What remains: another program or another OS account on this machine can connect to `127.0.0.1` directly and send these headers itself. A program of your own account can already read the token file, so this only matters on a machine shared with other people.

## Things to know before you start

1. **The link is the password.** Anyone with `/b/<token>/` sees the board, including task titles, descriptions and token use. Do not paste it into chats or tickets. If it leaks, delete `~/.config/caimander/token` and restart.
2. **The board only shows what agents write.** If an agent forgets, the board is wrong, not broken: a file not updated for 2 hours is marked stale. Add the one line to `CLAUDE.md` or `AGENTS.md` (quick start, step 1) in every project.
3. **`waiting` is for you only.** Ask agents to use it only when you must decide; otherwise it stops standing out.
4. **Names are lowercase.** `agent`, `project` and task `id` use `a-z 0-9 . _ -`. A capital letter or a non-ASCII letter makes the whole file invalid; `caimander check` tells you which field.
5. **Times need a time zone, from the clock.** A guessed time more than 5 minutes ahead makes the file invalid.
6. **Token numbers need a first scan.** The first start reads three weeks of logs (tens of seconds). Usage counts for the right project only if `projects.paths` lists its folders, and for the right task only if branches are named after task ids; tokens no branch name places can go to a commit instead (below); the rest shows as unclassified.
7. **Budgets warn, they do not stop.** caimander never stops an agent.
8. **Screenshots are off by default.** Images cannot be masked; turn them on only if your agents keep secrets out of them.
9. **Other machines need ssh without a password**, and `python3` (plus `caimander` for token counts) on the non-interactive `PATH` (see below).
10. **Port in use?** `caimander serve --port 8791`.

## Configuration

Optional, in `~/.config/caimander/config.json` (never in the repo). See [config.example.json](config.example.json):

| Key | What it does |
|---|---|
| `lang` | `"en"` (default), `"zh-Hant"` or `"zh-Hans"`: the language of the board and of the messages. Without a config the commands follow `LANG`: `zh_CN`, `zh_SG` and `*Hans*` give Simplified Chinese (before, every `zh` gave Traditional), other `zh` Traditional. What agents write on their cards is never converted. |
| `status_required` | Agent name patterns (`a-z 0-9 . _ -` plus `*` and `?`), default `["*-pm", "ceo"]`. Only an agent matching one of them is listed under "Needs attention" when it runs (in herdr) but has no status file. `[]` never warns. Other agents show their herdr state as usual. |
| `local_no_token` | `true`: open the board on this machine without the token, at `/` (off by default). Only requests from this machine whose address is `127.0.0.1`, `localhost` or `[::1]` with the right port. **Never with a tunnel or proxy in front** (see the warning above). |
| `tailnet_logins` | Up to 8 Tailscale logins (usually an email; 1 to 254 visible ASCII characters, no spaces), default `[]`. Requests that come through Tailscale Serve from one of these accounts need no token. See "Phone over Tailscale". |
| `skills` | Which skills the project page lists per card (last 7 days, Claude Code on this machine): `"all"` (default), `"none"`, or an array of the names to show, such as `["commit", "plugin:review"]`. Counts only: caimander reads the skill's name from a `Skill` tool call or a typed `/name` (not the tool's own commands like `/clear`), and nothing else of the line. Matched to cards like tokens (see SPEC 7.1). |
| `projects.<name>.owner` | The agent you talk to about that project, usually its PM. |
| `reply_url` | An `https://` address template of an outside messenger such as Relay, for the "Message the project owner" and "Reply" links. `{project}`, `{owner}` and `{task}` may only be whole query values, e.g. `https://relay.example.com/c/w/<compose-token>?project={project}&owner={owner}&task={task}`. Shown only with an owner, and never in `caimander render` files. You press the link; the board sends nothing through it. |
| `machine` | This machine's name on the board. |
| `status_dirs` | More status directories to read, besides `~/.caimander/status/`. |
| `remotes` | Other machines whose status directories are read over ssh (read-only; the remote needs `python3`). Optional per remote: `herdr_bin` and `caimander_bin`, the program to run over there (default `herdr` and `caimander`). See "Other machines". |
| `herdr` | Read agent states (working, idle, blocked) from herdr. |
| `projects` | `{"<project>": {"paths": [...], "description": "...", "links": {"github": "https://...", "qa": "https://...", "staging": "https://...", "live": "https://..."}}}`: `paths` counts token usage from tool sessions under those directories for the project. `description` and `links` show on the project's detail page; links must be `https://`, and only this file can set them (never a status file). |
| `agents` | `{"<agent>": {"project": "<project>"}}`: the project for an agent whose logs carry no project directory. |
| `images` | `{"enabled": true, "max_kb": 500}`: show task screenshots (off by default). `max_kb` is the per-image limit, 500 by default, at most 10240 (10 MB). Screenshots cannot be masked like text, so turn this on only if your agents keep secrets out of them. |
| `budgets` | `{"<project>": {"weekly_tokens": N}}`: weekly token budget. Input, output and cache writes count; cache reads are shown but do not count. Weeks start Monday 00:00 local time. |
| `guard` | `{"enabled": false, "warn": 80, "block_prompt": 100, "block_tool": 110, "max_age": 600, "exempt": [], "agent_budgets": {}, "read_only_agents": []}`: the usage guard (see "Usage guard" below). Off by default. Percentages of a card's or project's budget; `max_age` in seconds; `exempt` lists agents that are never stopped (`"tool:codex"` exempts the Codex tool). `agent_budgets` (`{"chef": 300000}`) limits an agent by name for the week even with no status file, same levels; `read_only_agents` (`["chef"]`) cuts an agent's tools down to a read-only list by the session's name (see [skills/chef](skills/chef/README.md)); a session started as `CAIMANDER_ROLE=chef claude` is read-only whatever its name; `pm_agents` (`["acme-pm"]`) lists the only agents it may message. Only you set these in this file (an agent cannot add itself), and an agent in `agent_budgets` or `read_only_agents` may not also be in `exempt`. These work for Claude Code sessions only. |
| `routing` | `[{"prefix": "fix-", "ai": "claude-haiku-5-5", "budget": 200000}]`: a default suggested AI and token budget for every card whose id starts with `prefix`. The first match wins; a card's own `ai` and `budget` win over it. |
| `chef_watch` | `{"enabled": false, "agent": "chef", "every": 600, "max_per_hour": 2, "max_per_day": 6, "waiting_min": 3, "waiting_hours": 24, "unassigned_percent": 30, "blocked_minutes": 30, "stalled_hours": 6}`: optional. Checks fixed rules over the board's data (a project or pool over its allowance, a pile of cards waiting for you, much usage on no card, an agent blocked, stale data) and, when one fires and the chef is idle, wakes it with a short message of ids and numbers (never a title). Off by default; run `caimander chef-watch --once --dry-run` to see what it would do, `caimander chef-watch --once` from your own scheduler, or turn it on and let `caimander serve` do it every `every` seconds. At most `max_per_hour` / `max_per_day` wakes, once per reason until it clears. The rules and their defaults: `waiting_min` (3) cards waiting for you is a pile, `waiting_hours` (24) a card that has waited that long, `unassigned_percent` (30) the share of this week's tokens on no card, `blocked_minutes` (30) an agent blocked that long, `stalled_hours` (6) an agent with a card `doing` whose status file has not been written for that long; `quiet_hours` is not set by default (no quiet time); with e.g. `"quiet_hours": ["23:00", "07:00"]` (local time) only the urgent ones wake the chef in that window. **v1 looks after the PMs on this machine only; a PM on another machine does not get the chef's messages.** Details: [skills/chef](skills/chef/README.md). |
| `notify` | `{"enabled": false, "blocked_minutes": 5, "ntfy_topic_file": null}`: optional. Tells you when an agent has waited on a permission prompt for `blocked_minutes`: one short notice, `<agent> is waiting for you to confirm, N min` (a name longer than 32 characters is written as `An agent`), once per blocking (it starts again after the agent was released). It never answers the prompt and never carries the prompt, a title, a path or a command. It always shows a macOS notification; if `ntfy_topic_file` is the path of **your own file** (absolute or `~/…`, mode `0600`, owned by you, holding only one `https://` ntfy address; read when a notice is due) it also posts to that address, so your phone gets it. The address never goes in this config, a log or the board; if the file is missing, readable by others or not one https address, nothing goes to the phone and one line says so. Only agents that are on the board are watched, and a prompt answered and followed by the next one before the next check (60 seconds) is not told twice. `--dry-run` shows a notice only after a real check or `serve` has seen the agent. Needs no `chef_watch`. Try `caimander blocked-notify --once --dry-run`; `caimander serve` checks every 60 seconds when it is enabled. |
| `pools` | `{"claude": {"weekly_tokens": 40000000, "models": ["claude-"]}}`: your real weekly allowance at one provider or account, as your own estimate in counted tokens (input + output + cache write). A model belongs to the first pool one of whose `models` prefixes it starts with; pools are separate, because tokens of different providers cannot be added up. A pool whose tools caimander does not read yet shows "not counted", never 0. At most 8. Shown as a row of bars under the board's header and by `caimander report`; it only reports, it does not stop anything. Optional `window_hours` (Claude plans: 5) and `window_tokens` add a "this window" line: a window starts at the first use after the last one ended and lasts that many hours, so it is not a fixed clock. It is worked out from this machine's own records, not an official figure from the provider, and other machines are not counted in it. With two accounts in one pool the line means nothing (each account has its own windows, and the records cannot tell them apart). |

Token usage is read from Claude Code and Codex logs on this machine (numbers only), plus usage records (SPEC.md section 9). Tokens used on other machines are counted for remotes with `"usage": true` (below).

### Other machines

```json
"remotes": [{"machine": "build-box", "host": "build-box", "usage": true}]
```

`host` is what you would type after `ssh`; it must log in without a password prompt. Status files are read with only `python3` on the other side.

`caimander report --week --json` prints this week as JSON for another program (the chef role reads it): tokens by kind of card (the prefix of your `routing` entry it matches, else `other`), by model (a name is shown only when it is one of your pools' prefixes or a well-known family such as `claude-`, `gpt-`, `codex`, `gemini-`, `o1`, and the rest of the name only numbers and known words such as `opus`, `haiku`, `mini`; else `other`), by kind and model, by project with its level and the day it went over, the share of usage on no card, and the `pools`. Each list has at most 50 entries; the rest is added up as `other`, so the sums stay. Counted tokens only, no names of agents, no titles, no paths. It does not write the guard's limits file, but it scans as usual: it writes the usage ledger, `usage.json` and the cache of remote machines (the same each time you run it). If it cannot make the report it prints one fixed line to stderr and exits 1.

`caimander board --json` prints the whole board the same way (projects, cards with their level and tokens, what is waiting, the share of usage on no card, the pools) for the chef role; same numbers as the board and the report, ids and numbers only. A card title is printed only for cards not done, masked and cut to 80 characters, under `text` with `"untrusted": true`; `--no-text` leaves it out. Card descriptions are never printed.

`"usage": true` also counts that machine's tokens. It needs caimander installed over there (`pip install git+https://github.com/klyvechen/caimander`): your board runs `ssh <host> caimander usage --json` and gets back sums only, no paths, branch names or message ids. Put that machine's `projects` and `agents` mapping in **its own** `config.json`. Numbers are refreshed in the background every 5 minutes, and the board says so when they are missing or old.

ssh runs commands in a non-interactive shell, which often does not have pip's script directory (or herdr's) in `PATH`. **The simplest fix is the full path in your config; you do not need to touch the other machine's shell files:**

```json
"remotes": [{"machine": "build-box", "host": "build-box", "usage": true, "herdr": true,
             "caimander_bin": "~/.local/bin/caimander", "herdr_bin": "/opt/homebrew/bin/herdr"}]
```

Each value must be an absolute path (`/...`) or start with `~/` (the other machine's home), use only `a-z A-Z 0-9 . _ / -`, and contain no `..`; anything else is a configuration error, because the value is put into the command that ssh runs. To find the path, run `command -v caimander` in a normal terminal on that machine (or `python3 -m site --user-base`, then `bin/`).

If you would rather not set paths, make `ssh <host> command -v caimander` print something: add the directory to `PATH` in `~/.zshenv` (zsh) or near the top of `~/.bashrc`, above any "not interactive, return" line (bash), or link the program into a directory that is already there, such as `/usr/local/bin`.

### Tokens by commit

For tokens that no branch name and no `doing` card could place, caimander looks at the git repositories at (or directly under) each of the project's `paths`. End every commit message with `Agent: <agent name>` and start the first line with the task id:

```
[login-page] Add the form

Agent: demo-dev
```

The tokens an agent used between its previous commit and this one go to `login-page`, if that commit is less than 24 hours after them (older tokens stay unclassified, rather than being counted wrongly). caimander reads only the commit time, the `[id]` and the `Agent` trailer, never a diff, and keeps nothing else. Worktrees of one repository are read once. For an agent on another machine, that machine counts it with its own `projects.paths`.

## Usage guard

The guard reminds and stops an agent that has used up its project's (or card's) token budget. **It is a guard against slips and a reminder, not a lock against an agent that tries to get round it:** the agent runs as the same operating system user as the guard, so it can in principle edit the same files. Use it to keep honest agents in check, and keep your normal permission rules.

The hook answers with exit code 2 only when it cannot check a session it knows is limited (its input is unreadable); a big input is judged by its session's budget like any other. An agent whose status file goes missing, breaks or is renamed stays limited under the project it was last known in, for 7 days; the board marks an agent that is newly limited for a day (name it under `agents` in the config to settle it). While working on caimander itself: a Bash command that spells out `caimander guard allow`, `install` or `uninstall`, or reads or writes the three files above (`guard-limits.json`, `guard-override.json`, `config.json` under a `caimander` directory), is stopped too. Use the Read and Edit tools instead, or ask the user to run it. Budget added with `guard allow` counts only for the week it was added in (budgets are weekly): from Monday 00:00 local time it is gone, so run it again if you still need it. If the guard's data stops updating, the guard lets everything through; the strip at the top of the board then says "Guard stopped", and `caimander serve` sends one macOS notification for each stop (a fixed sentence and the minutes, nothing else; no notification on other systems yet). To release one by hand, delete the limits file (`~/.cache/caimander/guard-limits.json`): the next scan writes it again from the status files that exist. A card gets a budget from its `budget` field (SPEC section 3) or from `routing`; a project's comes from `budgets`. At 80% the user is warned, at 100% new prompts are refused and every tool call that still goes through carries a note to the model to wrap up (save, commit, update progress), at 110% tool calls are refused too. The guard only ever says "allow" (by saying nothing), "warn" or "deny": it can never override another hook's refusal. An agent with a status file is always held to its project's budget; its card's budget counts only while exactly one card is `doing`. **The project's budget is the real limit.** What can stop an agent is only the project's budget and the `routing` budget of a card. The `budget` a card writes for itself is written by the agent it limits, so it is marked "set by the agent" and only warns, and it counts from zero for each new card. A session with no status file (your own conversation) and agents listed in `guard.exempt` are never stopped.

### Set it up (Claude Code)

Do these in your own terminal, not through an agent: the guard commands refuse to run without a terminal.

1. **Give something a budget.** In `~/.config/caimander/config.json`, add a weekly budget for a project (`budgets`) or a default budget per kind of card (`routing`), and turn the guard on:

   ```json
   "budgets": {"acme-web": {"weekly_tokens": 2000000}},
   "guard": {"enabled": true}
   ```

   The keys are in the table under "Configuration"; a card's own `budget` field is in [SPEC.md](SPEC.md) section 3.
2. **Keep caimander running:** `caimander serve`. Every scan (every few seconds) writes the limits the hook reads, `~/.cache/caimander/guard-limits.json`.
3. **See what would change:** `caimander guard install claude`. It prints a diff of `~/.claude/settings.json` and writes nothing.
4. **Install:** `caimander guard install claude --apply`. It backs the file up next to itself, then adds two hook entries beside your others. The hook command is written with the full path of the Python that runs caimander (`<python> -m caimander guard claude`), so it does not depend on `PATH`. Nothing is removed or reordered, and running it again adds nothing (an older entry that says plain `caimander guard claude` is rewritten to the full path).
5. **Check:** `caimander guard status`. It actually runs the written hook command once on a made-up event (it writes nothing) and wants exit code 0 within 10 seconds (it says so when it took longer than 2). You want `claude: installed` and `guard data: updated N min ago` with N under 10.
6. **Look at the board.** Each card and project with a budget shows its level: on track, running low (80%), budget used up and new work paused (100%), far over budget and all work stopped (110%).

To remove it: `caimander guard uninstall claude --apply` takes out exactly the entries that run `caimander guard claude`. Add `--json` to `status`, `install`, `uninstall` or `allow` for machine-readable output.

Codex also works: use `codex` in place of `claude` in the commands above (it edits `~/.codex/hooks.json`, with the same full-path command and the same check by `status`).

Antigravity CLI (`agy`) also works: use `agy` in place of `claude` (it edits `~/.gemini/config/hooks.json`, as its own group named `caimander-guard`, with the same full-path command, a 30-second `timeout` and the same check by `status`).

- **Held by folder, like Codex.** A conversation is held to the budget of the project whose directory it works in (`cwd`, else its first workspace folder); exempt it with `"tool:agy"`. Its own token use is not counted yet.
- **At 110% it stops the model, at 100% it asks for a wrap-up.** `PreInvocation` fires before every model call, so past 100% the model gets a wrap-up note, and past 110% the call to the model is stopped (with the same kind of note, the one answer shape the agy page confirms; this has not been tried on a real agy yet) and tool calls are denied. With no working directory, every workspace folder is checked (only the first 32 `workspacePaths` are read) and the strictest result counts. agy cannot tell a new prompt from the rest of a turn, so a new prompt is not refused at 100%.
- **agy lets a hook through when it fails.** For hooks you write yourself, agy ignores a crash, a timeout or output it cannot read, so the guard is a reminder, not a wall; its refusals are exit 0 with JSON. Open `/hooks` in agy to see that it is loaded, also after `uninstall`.


- **Trust it in Codex.** Codex runs a new hook only after you have reviewed and trusted it on its `/hooks` screen, and again after a new `install` changes the entry (the entry also carries a 30-second `timeout`, so the next `install` after an upgrade changes it once). `guard status` repeats this on the `codex` line.
- **After `uninstall`,** open `/hooks` in Codex and check that your other hooks are still running.
- **What it limits.** A Codex session has no status file, so it is held to the budget (`budgets`) of the project whose directory (`projects.<name>.paths` in the config) it works in, the deepest matching directory winning. Directories are matched as folders, not as text, so a symlink, `/tmp` against `/private/tmp`, upper or lower case or `//` do not matter. The limits file keeps only the folders' device and inode numbers, no path. There is no card budget; a session in a directory that belongs to no project is not stopped. To let Codex through, write `"tool:codex"` under `guard.exempt` (a plain `"codex"` names an agent, not the tool).
- **A speed bump, not a wall.** Codex lets the model choose the working directory of a command (`workdir`), so a session that moves out of the project is no longer held to it.
- **Its own use is counted in the project.** Codex's token use is placed by the folder a session works in, the same way the guard finds it: the same folder by any name, and a git worktree counts as its main repository (the scan lists the worktrees of the repositories at or directly under a project's folder; one made after the last scan is known from the next one). A session started from another (a subagent, a review) follows the one at the top of its chain (read from the `parent_thread_id` in the first line of each session file, never the conversation), up to 8 steps. (The guard looks only at a session's own folder, so a review or subagent session opened outside the project is counted in the project's usage but is not stopped by the project's budget.) A session that belongs to no folder in `projects.<name>.paths` has no project; so a ChatGPT hand-off conversation under `~/Documents/Codex` stays unassigned, and to count it add that path to a project's `paths` yourself. Sessions logged before the folder was in the config get their project the next time the logs are read, with their numbers unchanged.
- **Check the numbers before you turn the guard on.** Once Codex's use counts in a project, the project may be over its budget straight away. Look at `guard status` and the board first.

### When it stops something

The agent's step is refused with a short message: the card, the percentage and "Please tell the user." To let it go on, raise `budget` or `budgets` in the config, or add tokens on top of the budget from your terminal (a project name works too):

```
caimander guard allow <project>/<card> --tokens 50000
```

### Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| `guard status` says `claude: written in the file but not working` | The command in the hook cannot run (the Python it names was moved or removed) or takes over 10 seconds, so the tool lets everything through. (Or: "not run: the command is not the one install writes now"; `status` runs only the command install writes, and names any other.) | Run step 4 again; it writes the command that runs now. |
| `guard status` says `claude: not installed` | The hooks are not in `~/.claude/settings.json`. | Run steps 3 and 4. |
| `Not changed: the settings file is in a form caimander does not know` | `settings.json` is not plain JSON of the expected shape (for example it has comments), so caimander will not touch it. | Make it plain JSON, then run step 4 again. |
| `guard data: none yet` | No scan has written the limits file yet. | Check `"guard": {"enabled": true}` in the config, then start `caimander serve` (step 2). |
| `guard data: out of date`; the board has an orange band "Guard stopped: …" and says "Usage unknown for now" | The limits file is older than `max_age` (10 minutes), usually because `caimander serve` stopped. While it is old, **the guard lets everything through**. | Start `caimander serve` again and keep it running. |
| `run this yourself in a terminal; it is not available to an agent` | `install`, `uninstall` and `allow` were run by an agent or without a terminal. | Run the command yourself in a terminal. |
| `this step could not be checked, so it was stopped` | The hook got input it could not read for a session it knows is limited, so it stopped the step (exit code 2) rather than let it through unchecked. | If it keeps happening, run `caimander guard status`; reinstall with step 4 after updating Claude Code or caimander. |
| The board shows "budget used up" but the agent keeps working | 100% stops only *new* prompts and tells the agent to wrap up (save, commit, update its progress), so the step in progress finishes. Tool calls stop at 110%. | Wait for it to wrap up, or see the next rows. |
| An agent is never stopped | It has no status file (your own session is never stopped), it is listed in `guard.exempt`, the guard data is out of date, or it is not a Claude Code session (only Claude Code is supported for now). A card's budget counts only while the agent has exactly one `doing` card; the project budget always counts. | Check each in turn with `guard status` and the board. |
| The board says "Newly limited by the guard (not in your agents mapping): …" | The guard has started holding this agent to a project, on the board's guess (or its status file went missing and it stays under the project it was last in, for 7 days). The mark stays for a day. | If the project is right, name the agent under `agents` in the config. To release it now, delete `~/.cache/caimander/guard-limits.json`; the next scan writes it again. |
| The board says "The guard's memory was cleared; its numbers start again from the ledger" | The limits file was deleted, but the ledger (`state.db`) still has this week's numbers, so nothing the guard saw gets lower. | Nothing, if you deleted it to release an agent. If you did not, find out what removed it. |
| A card shows "(set by the agent)" | The agent wrote the card's budget itself and no `routing` entry covers that card. That budget only warns; it never stops anything. | Add a `routing` entry for that kind of card if you want a card budget that can stop work. |
| A card's budget was used up, yet work goes on under a new card | A card's budget is a reminder: a new card starts from zero. | Rely on the project's budget (`budgets`); it is the real limit. |

`install`, `uninstall` and `allow` check for a terminal, and the guard refuses a tool call whose command or file path runs them or touches the limits, override or config file. Both are speed bumps, not locks: a command built at run time gets through, and a terminal can be faked by the same user. The files are mode 0600. Each scan keeps a second copy of this week's used numbers in the ledger (`state.db`) and takes the higher of the two, so deleting the limits file or some logs does not lower what the guard sees; this only raises the bar for the same user. The hook reads only the limits file, which takes a few milliseconds (about 30 ms with Python's start-up).

## Workflow hub

`workflows/<id>/workflow.json` holds shared ways to run a team of agents (roles, who hands over to whom, a few cards to start with). Format: [SPEC.md](SPEC.md) section 15. To send one, read [CONTRIBUTING.md](CONTRIBUTING.md).

```sh
python3 -m caimander hub check                      # format check and a scan for dangerous intent; exit 1 on a problem
python3 -m caimander hub build --repo owner/name --base-url https://owner.github.io/name
```

`hub build` checks first, then writes `site/workflows/`, `site/zh/workflows/` and `site/sitemap.xml` from the templates in `site/templates/` (the generated folders are not committed; CI makes them). The pages are static: one small script of our own (the copy buttons), no tracker, no third-party file. Every workflow page says "read it yourself before you paste it to an agent" and links to the project's GitHub Discussions. The scan is a net with holes and a help for the reviewer, not a promise: a person reads every change, and you read a workflow yourself before you paste it.

## Research notes

What we tried and calculated, each with its limits:

- [Play xiangqi against a small program](https://caimander.com/articles/xiangqi-play/)
- [Does telling an AI to look three moves ahead make it play better?](https://caimander.com/articles/xiangqi-look-ahead/)
- [Two AIs at xiangqi: do their reasons match their moves?](https://caimander.com/articles/xiangqi/)
- [A calculation: should the "why" live in the code or beside it?](https://caimander.com/articles/decision-placement/)
- [Pilot case: two AI team setups build the same shared-rent electricity app](https://caimander.com/articles/roommeter/)

## Safety

- The board sends `Referrer-Policy: same-origin` so local forms keep their origin and outside links receive no referrer.
- The board has no scripts and one form: the answer to a waiting card, and only for a reader on this machine (SPEC 13.1). Everything else is GET, and readers elsewhere can only look. Outside links appear only on project detail pages, and only from your own config.
- Status files are read strictly (size limit, no symlinks, strict JSON); a bad file shows only the kind of error, never its content.
- Token counts are read from tool logs as numbers only; conversation text never reaches the board or the cache.
- Never put secrets or personal data in a status file. See [SPEC.md](SPEC.md) section 6.

## License

The caimander program (everything outside `workflows/`) is MIT, see [LICENSE](LICENSE). The workflow files in `workflows/` (and the pages made from them) are contributions under CC BY 4.0, see [workflows/LICENSE](workflows/LICENSE). Generated pages carry the content license in their footer.
