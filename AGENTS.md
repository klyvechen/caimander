# Working on caimander

Rules for every AI agent (and person) committing to this repository.

## Commits

1. Start the first line of the message with the card id from your status file: `[<card id>] <what changed>`.
2. Add the trailer `Agent: <your full herdr name>`, for example `Agent: caimander-dev`, not just `dev`.

```
git commit -m "[commit-attribution] read Agent trailers from git log" --trailer "Agent: caimander-dev"
```

caimander uses these two to put the tokens you spent on that card (SPEC section 7). The existing rules stay:

- Commit with the GitHub noreply address only. The pre-push check (`scripts/precheck.py`) refuses anything else.
- End the message with the `Co-Authored-By:` line your tool adds. Do not add session links or other URLs that point at a private account.
- No personal names, home paths, host names or keys in code, tests, docs or messages. Use made-up names (`demo-pm`, `acme`, `laptop`).

## Branches and status

- Name a branch after its card: `feat/<card id>`.
- Keep one `doing` card at a time in your status file; mark `waiting` only what needs the user's own decision or hands.
