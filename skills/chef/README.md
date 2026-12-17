# chef (v0 draft)

> The commands chef relies on are `caimander board --json`, `report --week --json` and `guard status --json`. It runs in Claude Code only: the budget and the read-only limit below find a session by the agent name in Claude Code's log, which Codex and agy sessions do not have.

chef is a role you put on one of your own AI sessions (Claude Code or Codex). It manages all your caimander projects: it reads the board, opens cards, sets their order and assigns work, always by messaging each project's PM, and it collects what only you can decide. caimander itself still calls no model and needs no API key.

What chef does and must not do is in [SKILL.md](SKILL.md) ([繁體中文](SKILL.zh-TW.md)). This page is only how to set it up.

## Set it up

1. **Give chef a weekly allowance**, in `~/.config/caimander/config.json`:

   ```json
   "guard": {"enabled": true, "agent_budgets": {"chef": 300000}, "read_only_agents": ["chef"]}
   ```

   Only you change this number. chef has no status file; the guard checks it by its agent name. The guard itself is set up as in the main [README](../../README.md#usage-guard).
2. **Install the skill** the same way as caimander-status (see the main README, "Quick start"), so the session can load `chef`.
3. **Name the session `chef` first, then start work.** The limits find the session by that name; give it before the first message (with herdr, name the pane `chef`), and only then tell it to act as chef. With herdr, name the pane `chef`, so the board can count its tokens and the PMs can see who is writing to them.
4. **Make it read-only.** `"read_only_agents": ["chef"]` (step 1) does it: the guard's hook, once installed (`caimander guard install claude`), refuses every tool call of that session except `Bash` (only `caimander board`, `usage`, `report`, `guard status` and `herdr agent list`, `get`, `read`, `prompt`), `Skill`, `ToolSearch` and `TodoWrite`. A message with `herdr agent prompt` may go only to `<project>-pm` for the projects in your config, or to a name you list in `"pm_agents": [...]`, must start with 主廚開卡 or 主廚派工, and is at most 600 characters. A session the scan has not met yet is recognised by the hook itself, from the name on the first lines of its own log, so **name the session `chef` first, then start work**. What stays open: a session with no name is not recognised; one renamed to `chef` part-way is not limited before the rename; with the hook not installed or the guard off nothing is enforced. Only you set these keys; the agent cannot. Without the hook installed nothing is enforced: check `caimander guard status`.
5. **Tell your PMs** what to expect: messages starting with 主廚開卡 (open a card, with `"from": "chef"`) and 主廚派工 (assign work or change the order). A PM may say no.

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
