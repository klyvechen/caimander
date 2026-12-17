# chef (v0 draft)

> Draft. The commands chef relies on (`caimander board --json`, `report --week --json`, and the `--by`/`--days` options of `usage --json`) do not exist yet, so chef cannot be used until chef-impl is done. Names may change.

chef is a role you put on one of your own AI sessions (Claude Code or Codex). It manages all your caimander projects: it reads the board, opens cards, sets their order and assigns work, always by messaging each project's PM, and it collects what only you can decide. caimander itself still calls no model and needs no API key.

What chef does and must not do is in [SKILL.md](SKILL.md) ([繁體中文](SKILL.zh-TW.md)). This page is only how to set it up.

## Set it up

1. **Give chef a weekly allowance**, in `~/.config/caimander/config.json`:

   ```json
   "guard": {"enabled": true, "agent_budgets": {"chef": 300000}}
   ```

   Only you change this number. chef has no status file; the guard checks it by its agent name. The guard itself is set up as in the main [README](../../README.md#usage-guard).
2. **Install the skill** the same way as caimander-status (see the main README, "Quick start"), so the session can load `chef`.
3. **Start a session named `chef`** and tell it to act as chef. With herdr, name the pane `chef`, so the board can count its tokens and the PMs can see who is writing to them.
4. **Make it read-only.** chef must not edit files or run anything but the read-only caimander and herdr commands. The skill says so, but a skill is not a lock: block `Edit`, `Write` and `NotebookEdit` and allow only those commands in the session's permission settings ([IMPL-NOTES.md](IMPL-NOTES.md), sections 1 and 2).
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
