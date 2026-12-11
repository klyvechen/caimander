# caimander

A read-only board for commanding many AI agents across projects and machines: see what each agent is doing, what needs your decision, and how many tokens went where.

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
pip install git+https://github.com/klyvechen/caimander
caimander check ~/.caimander/status/<agent>.json
```

**3. Open the board.**

```
caimander serve            # http://127.0.0.1:8787/b/<token>/
```

The private link token is created on first start in `~/.config/caimander/token` (mode 0600). To change the link, delete that file and restart. To see the board from another device, put your own tunnel in front of it (for example Tailscale Serve); caimander itself only listens on 127.0.0.1. `caimander render > board.html` writes a static page instead.

## Configuration

Optional, in `~/.config/caimander/config.json` (never in the repo). See [config.example.json](config.example.json):

| Key | What it does |
|---|---|
| `machine` | This machine's name on the board. |
| `status_dirs` | More status directories to read, besides `~/.caimander/status/`. |
| `remotes` | Other machines whose status directories are read over ssh (read-only; the remote needs `python3`). |
| `herdr` | Read agent states (working, idle, blocked) from herdr. |
| `projects` | `{"<project>": {"paths": [...]}}`: token usage from a tool session running under one of these directories counts for that project. |
| `agents` | `{"<agent>": {"project": "<project>"}}`: the project for an agent whose logs carry no project directory. |
| `budgets` | `{"<project>": {"weekly_tokens": N}}`: weekly token budget. Input, output and cache writes count; cache reads are shown but do not count. Weeks start Monday 00:00 local time. |

Token usage is read from Claude Code and Codex logs on this machine (numbers only), plus usage records (SPEC.md section 9). Usage on remote machines is not read yet.

## Safety

- The board is read-only: GET only, no scripts, no forms, no outside links.
- Status files are read strictly (size limit, no symlinks, strict JSON); a bad file shows only the kind of error, never its content.
- Token counts are read from tool logs as numbers only; conversation text never reaches the board or the cache.
- Never put secrets or personal data in a status file. See [SPEC.md](SPEC.md) section 6.

## License

MIT
