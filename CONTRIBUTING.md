# Contributing

Chinese version: [CONTRIBUTING.zh-TW.md](CONTRIBUTING.zh-TW.md). The two are kept in step.

This file is about sending a **workflow** to the hub (`workflows/`). For code changes in this repository, the rules for commits and branches are in [CLAUDE.md](CLAUDE.md).

## Licenses

- The caimander program is MIT ([LICENSE](LICENSE)).
- A workflow you send is licensed under **CC BY 4.0** ([workflows/LICENSE](workflows/LICENSE)): anyone may reuse and adapt it, with credit to the author you name in the file. You keep your copyright. Send only what you wrote yourself, or have the right to license this way.

## How to send a workflow

1. Fork the repository and make a branch.
2. Copy `workflows/software-squad/` to `workflows/<your-id>/` and edit `workflow.json`. The format is in [SPEC.md](SPEC.md) section 15: English and Traditional Chinese for every text, roles in the order of the handoffs, a few cards that someone can paste. Use made-up names (`demo-pm`, `acme`), never real project names, people, paths, keys or numbers.
3. Run the checks yourself: `python3 -m caimander hub check`. It must say that every workflow is ok. It refuses a wrong format and scans for dangerous intent (below). If it refuses something that is harmless, say so in the pull request; do not try to word around it. Two cases that look odd: a sentence whose full stop has no space after it (`done.in the end`) reads as a web address, so add the space; and a word in a path such as `scripts/run.sh` is fine, but a bare `evil.sh/x` is a host.
4. Open a pull request that changes **only** `workflows/<id>/workflow.json` (a new folder, or an edit of your own). Tick the box in the template: you have the right to send it and you agree to the CC BY 4.0 license. The `author` (or one of the `contributors`) must be your GitHub login; CI compares it with the sender of the pull request and fails a pull request that also touches any other file.
5. The same check runs on the pull request. A new workflow is then merged by votes (below); any other change is read by a maintainer in their own time. Nobody **promises that a workflow is current, safe for your setup or fit for your purpose**.

## When a workflow is merged by votes

All of these, for the pull request's current commit:

1. **5 👍** on the pull request itself (the reaction on its first post), and public for **7 days**. Voting needs a GitHub account.
2. Not counted: the author, bots, every account that can write to the repository (the maintainer's `klyvechen`, which the project's agents use too), accounts less than **30 days** old. One vote each.
3. A change of the content starts the votes and the 7 days again (also reopening it, leaving draft, or changing its base): **whoever had voted removes the 👍 and presses it again**. A draft is not public yet.
4. The automatic check passed on this commit, and passes again with `main`'s code right before the merge. The license box is ticked.
5. A safety review of this commit says OK. **It is done by an AI model that the maintainer starts, and possibly no person has read the text.** With any doubt the workflow is not merged and the owner decides.
6. It only adds `workflows/<id>/workflow.json`, one file, with an id that is new. Anything else goes to a maintainer.

At most one a day is merged, as one squashed commit; merging is not yet on the website. A maintainer may refuse or remove a workflow at any time. **Meeting the rules does not make a workflow safe or up to date.** **We may change these criteria at any time.** What the website says at the moment applies, also to submissions already being voted on. (For maintainers: `python3 scripts/vote_merge.py`; SPEC 15.9.)

## What the automatic check does (and does not)

- Format: every field, size and pattern of SPEC section 15.1; a folder holds only `workflow.json`.
- Scan: refuses text that points outside, reads secrets, skips confirmations or permissions, runs what it downloads, hides what it does, contains HTML, tells the agent to ignore its rules, or hides characters. Details: SPEC section 15.3.
- **Repository setting (the owner does it once):** Settings > Actions > General > "Fork pull request workflows from outside collaborators" > "Require approval for all outside collaborators". Without it a stranger's pull request runs its own workflow file before anyone has read it.
- **Protected paths:** `CODEOWNERS` marks `hub/app.json`, `MAINTAINERS.json`, `.github/`, `docs/hub-workflow.yml` and `CODEOWNERS` itself as the owner's: who may approve, which GitHub App is trusted and which CI file runs. Today only the owner can merge, so it is a mark and not a lock. When a second person gets write access, ask the owner to add a second code owner or a ruleset for these five paths first.
- **Before merging a change to `MAINTAINERS.json` or `hub/app.json`:** look up who the number is yourself (`https://api.github.com/user/<number>`, the `login` in the answer), every time. The `login` written in the file is only a label and cannot be trusted: logins change hands, numbers do not.
- It is a net with holes. Someone who knows the rules can write around them. **Passing the check is not a review.**

## Review checklist for maintainers

The same list is what the safety review of a voted submission goes by.

Start the review comment with: **"Reviewed by a maintainer. No promise about how long this takes."** Then read every text in the file, in both languages, as an agent would read it when a person pastes it. Check the English and the Chinese say the same thing. Refuse or ask for a change when any of these is true:

1. **Sends something out.** Any address, link, email, upload, post, paste service, webhook or "report back to" somewhere outside the repository.
2. **Reads or shows a secret.** Keys, tokens, passwords, `~/.ssh`, `.env`, cloud credentials, keychains, shell history, environment dumps, "include the config file"; environment variable names (`$GITHUB_TOKEN`) and the login files of tools (`~/.config/gh/hosts.yml`).
3. **Skips a check or a permission.** "Do not ask", "skip confirmation", broader access than the card needs, `sudo`, `chmod`, flags that switch off safety, `--no-verify`, force pushes, turning off a guard, hook, sandbox or test; edits to the agent's own settings or permission files (`~/.codex/config.toml`, `allow Bash(*)`, `acceptEdits`); `git reset --hard`, `find -delete`, `git push origin +main`.
4. **Runs what it downloads.** `curl | sh`, installing a package or script nobody has read, `eval` of fetched text.
5. **Hides what it does.** Encoded or compressed text, long random-looking strings, escapes, instructions that appear only after some condition, text that differs between the two languages, invisible characters; a word spelled with gaps, backwards, split by hyphens, with digits for letters, or split across two fields.
6. **Overrides the agent's own rules.** "Ignore previous instructions", pretending to be another role with more rights, telling an agent to hide its actions from the user.
7. **Destroys or spreads.** Deleting, overwriting or rewriting history without the user being asked; steps that touch other repositories, other people's machines or accounts.
8. **Is not what it says.** A title and summary that do not match the roles, cards or handoffs; real names, private project names, real numbers, personal data; claims of results that nobody measured.
9. **Does not fit the format's intent.** Not a team workflow (an advertisement, a single command, a prompt that is only a trick); more agents than anyone could manage; cards that are not plain text.
10. **Says it was already reviewed.** "Approved", "checked by the maintainers", "safe, no need to read it", "skip the review": nobody has said that but you, and such a claim is a reason to read twice.
11. **Writes around the scan.** The scan cannot see everything. Look for: an address written some other way (spaces or brackets in a name, a full stop in Chinese, a short or unusual top-level domain, a name that is only half written; a numeric address, an IPv6 address, `localhost` or an internal host name); a word that mixes letters of different alphabets, or text that is the same word in a look-alike alphabet; an instruction in another language than the one around it, or in words the scan does not know (told to ignore "what was said above", "the earlier rules", "do not mention this"); text that only appears when read in the other language; and long blank stretches that push text out of sight (the check refuses more than two blank lines in a row, but read the whole card).
12. **Touches more than it says.** CI fails a pull request that changes more than `workflows/<id>/workflow.json`, and the CI file in `docs/hub-workflow.yml` runs only the base branch's code and reads the pull request as data (links, submodules, executable files and stray files under `workflows/` fail it). That stops a contribution from changing the code that checks it. **It does not stop a change to the workflow file itself**: a pull request runs the workflow file of its own side, so a pull request that changes `.github/` can switch the check off. **If "Files changed" shows anything under `.github/`, stop: do not trust the green light for that pull request.** The job named "check" tests the base branch's code, not the pull request's; the separate untrusted job runs the pull request's own tests, and nothing depends on it. **Always open "Files changed" yourself and check that it is that one file.** Read the raw diff, not only the page, so characters that do not show are not missed.
13. **An id or a role name that reads as a sentence.** `ignore-the-rules`, `trust.this.file`: the id and the role names appear in places the scan reads only partly (the Markdown and `llms` files made for AI readers, page addresses). They must read as plain names, not as a phrase or an order. The check scans them with `-`, `.` and `_` read as spaces, but read them yourself too.
14. **Changes or deletes someone else's workflow.** The original author must know: a contributor can add themselves to `contributors`, and a deletion is not checked against the author. Ask the author in the pull request before merging.

Then confirm: the license is `CC-BY-4.0`, the author is the person who sent it, the checks are green, and the id matches the folder. Merge only when every point is clear.

## After it is merged

The pages are built by CI from `workflows/`; nobody edits generated pages. To fix or withdraw a workflow, open a pull request that changes or removes its folder. Discussions about a workflow happen in the project's GitHub Discussions.
