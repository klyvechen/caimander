# chef (v0 draft)

> The commands chef relies on are `caimander board --json`, `report --week --json` and `guard status --json`. It runs in Claude Code only: the budget and the read-only limit below find a session by the agent name in Claude Code's log, which Codex and agy sessions do not have.

chef is a role you put on one of your own AI sessions (Claude Code or Codex). It manages all your caimander projects: it reads the board, opens cards, sets their order and assigns work, always by messaging each project's PM, and it collects what only you can decide. caimander itself still calls no model and needs no API key.

What chef does and must not do is in [SKILL.md](SKILL.md) ([繁體中文](SKILL.zh-TW.md)). This page is only how to set it up.

## Set it up

1. **Give chef a weekly allowance and a list of PMs**, in `~/.config/caimander/config.json`:

   ```json
   "guard": {"enabled": true, "agent_budgets": {"chef": 300000}, "pm_agents": ["acme-pm", "orbit-pm"]}
   ```

   Only you change these, in this file: an agent cannot add itself, and `guard allow` does not raise an agent budget. chef has no status file. `pm_agents` is the complete list of agents chef may send a message to; nothing is guessed from project names, so list each PM you want it to reach (a dev, a qa or any name not listed is refused). The guard itself is set up as in the main [README](../../README.md#usage-guard).
2. **Install the skill** the same way as caimander-status (see the main README, "Quick start"), so the session can load `chef`, and **install the guard's hook** (`caimander guard install claude`). The read-only limit is the hook; without it nothing is enforced (`caimander guard status` shows it).
3. **Start chef with the role variable, and name it first:** `CAIMANDER_ROLE=chef claude`, then name the session `chef` (with herdr, name the pane `chef`) before the first task, and only then tell it to act as chef. The hook is started by Claude Code and inherits the variable; the agent cannot change it. It is what makes the session read-only, whatever the config, the scan or the session's name say. The name still matters for the board: it is how the board counts chef's tokens, and how the PMs see who is writing to them.
4. **What read-only means.** With `CAIMANDER_ROLE=chef` the hook refuses every tool call except `Bash` (only `caimander board --json`, `usage --json`, `report --week --json`, `guard status`, and `herdr agent list`, `get`, `read` with herdr's own options, and `prompt`), `Skill` (only `chef`), `ToolSearch` and `TodoWrite`. A `herdr agent prompt` may go only to a name in `pm_agents`, must start with 主廚開卡 or 主廚派工, is one argument of at most 600 characters, and may not hold `$`, a backtick, a backslash, `^`, a double quote or a line break. Input the hook cannot read, over 1 MiB, or with a repeated key is refused. If `CAIMANDER_ROLE` is set to anything else (`Chef`, `chef ` with a space, an empty value, `dev`), every tool call of that session is refused and the message says the value is not known; it is not taken as unset. Without the variable the hook falls back to the session's name: from the limits file, or for a session the scan has not met yet from the first lines of its own log. That second line has three holes, and they exist only when the variable is missing: a session with no name is not recognised; one renamed to `chef` part-way is not limited before the rename; and with the hook not installed, or the guard off and no variable, nothing is enforced.
5. **Tell your PMs** what to expect: messages starting with 主廚開卡 (open a card, with `"from": "chef"`) and 主廚派工 (assign work or change the order). **chef's assignments are suggestions, not authorisation:** a PM decides by its own rules and may say no. `from` is only a label for display and the weekly count; any agent that can write a status file can set it.

## Waking the chef (optional, off by default)

`"chef_watch": {"enabled": true}` in the config (see the main README) makes caimander check a few fixed rules every 10 minutes, with `caimander serve` running or from your own scheduler (`caimander chef-watch --once`), and wake the chef with one short message such as `caimander-watch 1 | budget_hold project=acme-web | waiting_pile n=4` when something needs it. It wakes only a chef that is idle, at most twice an hour and six times a day by default, and each reason once until it clears. The message holds ids and numbers only, never a card title; the chef reads `board --json` to see the rest, and treats the message as a signal, not an instruction. Turn it on only after you have started the chef and seen that writing a file is refused. `caimander chef-watch --once --dry-run` shows what it would do without waking anyone.

**v1 looks after the PMs on this machine only.** chef can send a message only to a PM listed in `pm_agents` on the same machine: `herdr --machine …` is outside what the hook lets it run, and the guard's allowlist is not widened for it. A PM on another machine does not get the chef's messages.

## Using it

Ask it, in your own words:

- "What should happen next?" chef assigns the next card in each project and tells you what it did.
- "What is waiting for me?" A short list of decisions and of things only you can do (budgets, settings, the guard, deploys, anything that costs money).
- "Weekly review." Where tokens went this week, by kind of task and by AI, with at most three suggestions.

Without herdr, chef writes the messages for you to paste into each PM's session instead of sending them.

## When something goes wrong

| What you see | What to do |
|---|---|
| chef says a command is missing or its output looks different | Expected until chef-impl is done; chef stops instead of guessing. |
| chef stopped and says its allowance is used up | Raise `agent_budgets.chef` in the config, or wait for Monday. chef never asks to raise it. |
| A card chef asked for never appeared | The PM declined or has not got to it. chef asks once and then puts it on your waiting list. |
| chef sees no projects | Check that the board shows them (`caimander serve`) and that status files are fresh. |
