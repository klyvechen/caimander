---
name: caimander-status
description: Keep a caimander status file up to date while you work, so the user's board shows what you are doing and what needs their decision. Use when you start, switch, finish or block on a task, when you need the user to decide something, and at least once an hour during long work.
---

# caimander status

You keep one small JSON file that says what you are working on. The user's caimander board reads it. The full rules are in the Caimander Status Format spec, CSF v0 (https://raw.githubusercontent.com/klyvechen/caimander/main/SPEC.md); this skill is the short version.

## When to update

- You start a task, finish one, or switch to another.
- You need the user to decide something: add a `waiting` task.
- The user has decided: set that task to `done` or back to `doing`.
- At least once an hour while you work, even if nothing changed (otherwise the board marks you stale after 2 hours).

## Where

`~/.caimander/status/<agent>.json`, unless the project's instructions name another status directory. `<agent>` is your agent name: lowercase letters, digits, `.`, `_`, `-`, at most 64 characters, starting with a letter or digit. Use the same name every time.

## What to write

```json
{
  "csf": 0,
  "agent": "demo-pm",
  "project": "acme-web",
  "updated": "2026-12-11T22:30:00+08:00",
  "state": "working",
  "tasks": [
    {"id": "login-page", "title": "Redesign the login page", "status": "doing"},
    {"id": "pricing", "title": "Two or three pricing tiers?", "status": "waiting",
     "desc": "Both options are drafted. Pick one so the page can ship."}
  ]
}
```

- `csf`: always `0`.
- `agent`: the same as the file name without `.json`.
- `project`: a short name for the project, same rule as `agent`.
- `updated`: the current time with its UTC offset. Take it from the clock (for example `date -Iseconds`); never guess it. A time more than 5 minutes ahead makes the file invalid.
- `state` (optional): `working` while you are doing something; `idle` when you are waiting for your next instruction; `blocked` when you cannot go on (an error, missing access, or a decision only the user can make); `done` when your whole assignment is finished.
- `tasks`: at most 50. Each has:
  - `id`: a short stable name for the task, unique in the project, using the same characters as `agent` (lowercase `a-z`, `0-9`, `.`, `_`, `-`; no capitals, spaces or non-ASCII letters, or the whole file is rejected). Name your git branch after it (for example `feat/login-page`), so token usage is counted for the right task.
  - `title`: at most 80 characters. Put the point in the first 20; the board cuts there until the card is opened.
  - `desc` (optional): at most 200 characters. What this is, and what the user must decide.
  - `status`: `todo`, `doing`, `waiting` or `done`.

## Rules

1. `waiting` means only the user can unblock it. Waiting on another agent, a build or a review stays `doing` only while you are not working on anything else; once you pick up other work, set it back to `todo`. Paused work is `todo` too.
2. Keep at most one `doing` task at a time.
3. Never write secrets, tokens, passwords, private links, personal contact details, conversation text, raw error output or customer data. Describe the task in your own short words.
4. Write the file atomically: write `<agent>.json.tmp` in the same directory, then rename it over `<agent>.json`.
5. Write UTF-8 directly (in Python: `json.dump(..., ensure_ascii=False)`).
6. You may drop old `done` tasks; keep the latest few.

## Screenshots (optional)

A task with an `id` may list up to 3 screenshots: `"shots": ["login.png"]`. Save them as `~/.caimander/status/<agent>.assets/<task id>/<name>`; names use lowercase letters, digits, `.`, `_`, `-` and end in `.png`, `.jpg` or `.jpeg`. Each file at most 500 KB, unless your instructions name a larger limit set on the board: scale to at most 1600 pixels wide, and use JPEG for busy screens.

Images cannot be masked like text. Before saving one, make sure it shows no keys, tokens, passwords, personal data or customer data, and capture only the part of the screen the task is about. If in doubt, leave it out.

## Check it

After writing, run:

```
caimander check ~/.caimander/status/<agent>.json
```

`OK` means the board can read it. Otherwise fix what the message names and check again. If `caimander` is not installed, check the file against the rules above by hand.

## Token usage (only if asked)

Do this only if your instructions say caimander cannot read your tool's logs, or you call a model API from your own code. Append one line per API response to `~/.caimander/status/<agent>.usage.<YYYY-MM>.jsonl`:

```json
{"csf": 0, "ts": "2026-12-11T22:31:05+08:00", "provider": "anthropic", "model": "claude-sonnet-5-5", "task": "login-page", "input": 1200, "output": 340, "cache_write": 0, "cache_read": 5100, "req": "msg_0123"}
```

Copy the numbers from the API's usage object, following the mapping table in section 9.3 of https://raw.githubusercontent.com/klyvechen/caimander/main/SPEC.md. Numbers and ids only: never a prompt, a reply or a key. Claude Code and Codex do not need this; caimander reads their logs.
