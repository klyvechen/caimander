# Caimander Status Format (CSF) v0

Status: draft for v0. This document is normative. The key words MUST, MUST NOT, SHOULD and MAY are used as in RFC 2119.

CSF is a small JSON file in which an AI agent (or a person) records what it is working on. Any tool can write it; caimander reads it and shows it on a board. One agent writes one file.

## 1. Where the file lives

- Path: `<status dir>/<agent>.json`. The default status dir is `~/.caimander/status/`. Readers MAY be configured to read other directories.
- `<agent>` MUST match `^[a-z0-9][a-z0-9._-]{0,63}$` and MUST equal the `agent` field inside the file.
- Encoding: UTF-8, no byte order mark.
- Size: at most 65536 bytes (64 KiB).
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
| `title` | yes | string, 1 to 80 characters, no control characters | What the task is. Boards show the first 20 characters until the card is opened, so put the point first. |
| `desc` | no | string, at most 200 characters; no control characters except line feed | A short description: what this is, and what the user must decide. Readers show line feeds as spaces. |
| `status` | yes | `todo`, `doing`, `waiting`, `done` | See 4. |

Characters are counted as Unicode code points. Control characters are U+0000 to U+001F and U+007F to U+009F.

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
- Legacy input: a file without `csf` is read as legacy if it is either `{updated, tasks: [{title, status}]}` or `{updated, done: [str], doing: [str], waiting_user: [str]}` (mapped to `done`, `doing`, `waiting`). New writers MUST NOT produce legacy files.

## 6. Security rules

Writers:

- MUST NOT put secrets in the file: keys, tokens, passwords, private links, personal contact details.
- MUST NOT paste conversation text, raw error output or customer data into `title` or `desc`. Write what the task is and what the user must decide, in your own short words.

Readers:

- MUST open the file without following symbolic links and without blocking (`O_NOFOLLOW | O_NONBLOCK`), and MUST read only regular files.
- MUST reject files over the size limit, invalid UTF-8, a byte order mark, duplicate keys, `NaN` or `Infinity`, and nesting deeper than 8 levels.
- MUST reject an `updated` time without a UTC offset, or one more than 5 minutes in the future. A file not updated for 2 hours SHOULD be shown as stale.
- On any error MUST show only the kind of error (for example "format error" or "unsupported version") and MUST NOT show any text from the file.
- MUST mask token-like strings, then HTML-escape, then truncate every string before showing it.
- MUST NOT turn any value from the file into a URL.

## 7. Matching token usage to tasks

This section is informative. caimander counts tokens from the tools' own local logs (numbers only) and assigns them to a task in this order:

1. The git branch contains a task `id` (for example `feat/login-page` matches `login-page`).
2. Otherwise, if the agent had exactly one `doing` task at that time, that task.
3. Otherwise, "unclassified".

So: give every task an `id`, name branches after it, and keep one `doing` task at a time.

## 8. Checking a file

```
caimander check <file>
```

Exit code 0 means the file is valid. Otherwise it prints which field is wrong and why, without echoing the content.
