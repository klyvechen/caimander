# Snippet for AGENTS.md, CLAUDE.md, GEMINI.md or editor rules

Paste the block below into your project's agent instructions. It works with any AI tool, including tools that do not support skills.

```markdown
## Progress status (caimander)

Keep `~/.caimander/status/<agent>.json` up to date (format: CSF v0,
https://github.com/klyvechen/caimander/blob/main/SPEC.md). Update it when you
start, switch, finish or block on a task, when you need the user to decide
something, and at least once an hour.

- Fields: `csf: 0`, `agent` (= file name), `project`, `updated` (now, with UTC
  offset, from the clock), `tasks: [{id, title, status, desc?}]`.
- `agent`, `project` and task `id`: lowercase `a-z 0-9 . _ -` only, at most
  64 characters (anything else makes the whole file invalid).
- `status`: `todo`, `doing`, `waiting`, `done`. `waiting` only when the user
  must decide. At most one `doing`. Paused work, or work waiting on a
  build or review while you do something else, is `todo`.
- `title` at most 80 characters, the point in the first 20. `desc` at most 200.
- Name git branches after the task `id`.
- Never write secrets, links, personal data, conversation text or error output.
- Write to a temp file and rename it. Then run `caimander check <file>`.
```
