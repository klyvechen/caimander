# ADR 0001: FinOps for teams (several accounts, one honest picture)

- Status: proposed (waiting for the user's answers in section 10)
- Chinese version: [0001-finops.zh-TW.md](0001-finops.zh-TW.md) (kept in step with this file)
- `SPEC.md` stays the only source of formats. This ADR says what we want and why; when a step is built, its format goes into `SPEC.md` first (section 8 lists what must be written there).
- Examples use made-up names only (`acme`, `demo-pm`, `laptop`, `acme-team`, `acme-lab`).

## 1. What this is for, and what it is not

**For.** A team that runs AI coding agents on several logins wants to answer, from numbers it can trust:

- how many tokens, and how much money at list price, did each account, project, kind of work and card use;
- who is about to run out of a weekly allowance, and which card ate it;
- how much of the usage can be tied to a card at all (so nobody trusts a per-card figure more than it deserves).

**Not.**

- No billing, invoicing or chargeback. Money here is an estimate at list price. It is not what a provider charges (a flat subscription has no per-token price at all).
- No conversation text, prompts, diffs or file contents are collected, exported or stored. Only what SPEC sections 7 and 9 already allow: counts, times, model names, ids that passed the name rules.
- No user directory, single sign-on, roles or permissions inside caimander. Who may read a folder is the operating system's job.
- No promise against a person or agent set on getting round it. Like the guard (SPEC section 11), this is for slips and for tidy separation, not a security boundary inside one operating-system user (section 6).

## 2. Accounts and workspaces

**Account.** One login at one provider that has its own allowance: for example one Claude login, one Codex (ChatGPT) login. It is not a machine and not a person: one machine can hold several logins (separate config or log folders), and one login can be used on several machines (`laptop` and a remote one).

**Workspace is the unit of isolation. An account is only a label.** A workspace is one config plus the state it owns (section 3). Several accounts may sit in one workspace; they are then **not** isolated from each other: they see each other's cards, usage and budgets, and the account is only a column to count by. Whoever wants two accounts kept apart puts them in two workspaces. A workspace has a name of its own; the accounts it holds are given by the mapping file only (the workspace config does not list them, so the two cannot disagree). `--workspace <name>` chooses which workspace's files a command opens; it never filters rows of a workspace that holds several accounts, and there is no `--account` flag (an account name is only looked up to find the workspace it sits in).

**Which account a row belongs to.** It is decided by where the row was read from (its log folder, which the mapping file of section 3 gives to one workspace and one account), never by anything written in the log:

- a reader ignores an `account` inside a log line or usage record (the format does not have one);
- for a remote machine, the account is the one the local config gives that remote; an account named in the remote's reply is not used, and a reply that names a different one is rejected;
- a folder is listed in the mapping file under exactly one workspace and one account; a mapping that lists one twice is refused.

**Two logins that share one config folder are not supported**: their usage cannot be told apart. The docs say so; a setup that does it gets one account.

**Budgets.**

- A weekly allowance (pool) belongs to an account. Its total may cross workspaces, because it is one number (section 4).
- A project budget (SPEC section 11) is held by the workspace that runs the project. By default each workspace holds its own budget for a project, counted from its own usage. Summing a project over accounts of different workspaces is not done by default; section 4 says what it would need.
- A card budget stays a reminder.

**One card done by several accounts.** Inside one workspace the card's tokens are summed over accounts and also shown per account. Across workspaces nothing is joined by default. If the user declares a project as shared (`shared_projects`), the roll-up may add, per card id of that project, the numbers of every account (section 4).

## 3. Isolation between workspaces (the CEO's requirement)

**Rule.** What the account of workspace A used, A's cards and A's budgets cannot be read or changed by B.

**Decision: isolate by construction, not by filtering.** A process only ever opens the files of the workspace it was started for, so a view or a report cannot show another workspace's data however it is filtered. We chose this over one process that holds everything and hides rows per viewer, because one missed filter in that design is a leak, and here a missed filter has nothing to leak. The default stays one workspace that behaves as today.

**What a workspace owns** (nothing in this list is read, written or shown by another workspace):

- its config (which does not list folders or agents: the mapping file below is the only place that does). The folders it reads are log folders (today `~/.claude*/projects`, `~/.codex/sessions`) and status folders (today `~/.caimander/status`). Today these are fixed and shared; with workspaces the mapping file gives each folder to one workspace, and a workspace never reads a folder the mapping does not give it. The `default` workspace is no exception: it does not read every account's folders; once any other workspace exists, its folders are in the mapping like the rest;
- its state folder: `state.db` (ledger, memo, doing history, known cards), `usage.json`, the caches of remote machines, the scan markers;
- the guard's limits file and override file; the chef-watch state file and its lock; the hook's root for reading a session's own log;
- its web page port and its token file. With `local_no_token` a separate port is not isolation (any local process can open it), and the docs must say so;
- the contents of its system notifications (only its own data);
- its export files (section 4).

**One mapping decides who owns what, and it is the only source.** A single file, written only by the user and read by every workspace, lists folder → workspace and account, and agent name → workspace. The workspace configs do not repeat it. It is protected like the config file (the guard refuses an agent touching it). Folders are compared by real path **and** by device and inode, so symlinks, case and Unicode forms of a path do not matter.

- A mistake that can be seen in the file itself (a folder listed twice, a folder inside another listed folder, an agent name listed for two workspaces) makes the mapping refused when it is checked.
- What only shows at run time (a folder that has gone, two folders that resolve to the same one) skips that folder alone and marks it on the board; every other folder and workspace carries on. Otherwise an agent that moves or re-links a folder would stop every workspace's scan, and a limits file gone stale lets everything through (SPEC section 11).
- **The mapping is the one necessary exception to "never crosses"**, because every workspace has to read it. So a process never prints an entry that is not its own, and that includes the error text of a refused config or mapping: it never repeats another workspace's path or agent name.

**herdr is one per machine, shared by every workspace.** A workspace keeps only the agents the mapping gives it and drops the rest: not shown, not counted. An agent name belongs to one workspace on a machine; the same name (`dev` in both) for two workspaces is refused when the mapping is checked. Two panes on one machine with the same name are unknown: neither is accepted. The chef (read-only agent) may only read and prompt names of its own workspace. The allow-list of commands has no argument that picks a workspace: the workspace is the one the chef was started in.

**What is never allowed to cross workspaces** (not in a file, not in a roll-up, not in a log line):

- card titles, descriptions, ids of private projects, anything written by an agent;
- budgets, budget overrides (`guard allow`), the limits file, guard decisions and sessions;
- agent names and session ids, paths, the config, keys and tokens;
- usage broken down by agent or by card of another workspace, other than the shared-project cards of section 4.

**Board and report.** `board`, `usage`, `report` and `guard status` run in one workspace (`--workspace` picks which, see section 2) and every JSON output says its `workspace`. No command prints several workspaces' private data together. A page served for one workspace never links to another's.

## 4. Export and roll-up

**What may leave a workspace is only numbers, through the export** (step 1, section 7). The export has a closed list of fields (section 7 lists them); anything else cannot be written.

- Private projects and the per-agent dimension stay inside the workspace's own reports. They are not in the export.
- Kind of work in the export comes from a fixed list in `SPEC.md` (the user's own prefixes are mapped to it, else `other`), so a user's free text never goes into an export.
- **A shared project is a decision the user makes and accepts the cost of:** the other side will see the project's name and its card ids. Titles, descriptions and agent names are still never exported.
- With one agent or one card only, day / model / kind totals are that card's usage and working rhythm. Exports say so in the docs; a team that minds does not export those.

**Cross-workspace budgets.**

- A pool's total may be shared as a number.
- A project budget summed over workspaces needs, before it is allowed: the data path (which file, which folder, which mode), what the guard does when that data is older than `max_age` (it must ignore it and use the local number, and the board says it is out of date, as the guard already does), and the consequence that the other workspace can inflate its number and make this one hold. Because of the last point it is off by default.

**The roll-up reads exports as untrusted input.**

- Fixed fields only; a field it does not know is dropped and never printed.
- Limits on every number and on the count of rows and files; model names pass the allow-list of SPEC section 12; a file is opened as a regular file only (no link, no pipe), with a size cap.
- The workspace of a row is decided by where the file was read from, never by the file's content. The `account` in a row must be one of the accounts the roll-up's own config lists for that workspace; otherwise the row (the file) is rejected.
- Where exports are written and read, and their mode (a 0700 folder, 0600 files), are written in `SPEC.md`.

## 5. Guard and hooks with several workspaces

- The hook picks its workspace at install time: the choice is written into that login's own hook setting (the command names that workspace). At run time nothing else selects it: no environment variable, no working directory. Where it cannot be selected, the hook follows the single-workspace rules (it refuses what it cannot check for a session it knows is limited, as SPEC section 11 says).
- The guard's self-protection (the files and commands an agent may not touch or run) covers every workspace's config, limits and override file and the mapping file.
- `guard allow --workspace <name>` still requires a terminal.
- A hook installed before the upgrade names no workspace. It reads the `default` workspace's limits file, the one it read before. `guard status` lists every login whose hook names no workspace or names one that does not exist, so the user can see which ones are not yet set.
- Acceptance (section 7, step 3): after accounts are added, no session whose hook names a workspace is less restricted than it was with one workspace. A login that was moved to another workspace in the mapping while its hook is not yet reinstalled is shown on the board as a problem (not only by `guard status`).

## 6. What this does not protect (said plainly)

All workspaces of one operating-system user can read each other's files. Folder modes (0700) and separate ports stop slips and accidental mixing, not an agent or person who means to read a neighbour. For a real boundary the user runs each account under its own operating-system user, container or machine, and the roll-up takes exports only. Docs and the board must say this wherever they speak of isolation.

An agent name is not an identity either: herdr names can be changed by the agent itself, so the name → workspace mapping is for tidy separation and cannot stop an agent that renames itself.

## 7. First step: the order of three things, and acceptance

The order is chosen so that each step is small, measurable and does not change a format twice.

**Step 1. Versioned usage export with a price table.**

- `caimander usage --export` (JSON, `export_version` 1). The closed field list, in three kinds of row:
  - usage rows: `export_version`, `account`, `price_version`, `day`, `model`, `kind`, `input`, `output`, `cache_write`, `cache_read`, `cost`, `currency`, and, for shared projects only, `project` and `card`;
  - quality rows (from step 2), per day and account, whole numbers only: `tied_branch`, `tied_doing`, `tied_commit`, `unclassified` (tokens tied by each rule of SPEC section 7, and not tied). The split per project or per agent stays inside the workspace and is not exported;
  - pool rows, per week and account: `pool` (a name that passed the name rule), `pool_budget`, `pool_used`, whole numbers (`pool_used` is `null` for a pool that is not measured). This is what "who is about to run out" needs.

  Nothing else. `day` is a local calendar date `YYYY-MM-DD`; `price_version` is 1 to 32 characters of `a-z 0-9 . _ -`.
- A price table (`prices`: model prefix, price per million tokens for input, output, cache write and cache read, currency, a date it applies from, a version). Cost is computed in one place only; the board, report and export all read it.
- A model with no price has cost `null`, never 0. The export says which prices were used so two exports can be compared.
- `account` exists from version 1 (`default` when none is configured) so step 3 does not change the format.
- Accept: the only text fields are `account`, `model`, `kind`, `project`, `card`, `pool`, `currency`, `day` and `price_version`, and a test shows each passes its rule (the name rule, the model allow-list, the fixed kind list, the currency code pattern, the date and version patterns above); sums equal `report --week --json`; unknown model gives `null`; an old reader ignores new fields; all of it is in `SPEC.md` before code.

**Step 2. Measure how well usage is tied to cards.**

- A read-only measure: of the tokens in a period, how many are tied to a card by each rule of SPEC section 7 (branch, the one doing card, closing commit), and how many stay unclassified, per project and per agent. On one real run a large share was unclassified, which is why this comes before anyone shows money per card.
- Output goes into `quality` of the report and board JSON, and into the export as a number. It is a number to improve, not a gate.
- Accept: a fixture with known answers gives exact shares; the measure changes no attribution; the board shows the share next to any per-card cost.

**Step 3. Several workspaces and isolation (sections 2 to 5).**

- Config for accounts and workspaces, the mapping file, `--workspace`, the hook choice, the roll-up over exports.
- Accept: with two fake workspaces, a test starts both, writes distinct cards, budgets, agents and folders, and checks that no output of A (board, report, export, notifications, error text) holds anything of B; a folder mapped twice or nested, and the same agent name for two workspaces, make the mapping refused; a folder that goes away or is re-linked while running only skips that folder, the other workspace's scan goes on and its limits file stays fresh; neither the error text of a refused mapping nor any other output of A holds a path or agent name of B; a roll-up of two exports equals the sums of the parts and never prints a title, agent name or path, and drops an unknown field and a hand-made file with a wrong account; no session whose hook names a workspace is less restricted than with one workspace.

Steps 1 and 2 can run in parallel; step 3 starts after the export format of step 1 is in `SPEC.md`.

## 8. To write in `SPEC.md` before building

1. The closed export field list, the fixed kind list, and the rules for each text field (section 4, section 7 step 1).
2. How a hook chooses its workspace, what it does when it cannot, which files the guard protects, that `guard allow --workspace` needs a terminal, what a hook that names no workspace reads, and that `guard status` lists such logins (section 5).
3. That `account` is never read from a log line or a remote reply; how a remote's account is set and what is rejected (section 2).
4. That two logins sharing one config folder are unsupported (section 2).
5. Everything a workspace owns (section 3), including web port and token file, the `local_no_token` caveat, notifications, chef-watch state and lock, scan markers, the hook's transcript root and `state.db`.
6. How the roll-up reads exports: untrusted input, limits, regular files, where files are and their mode (section 4).
7. The sentence about a single agent or card (section 4).
8. The folder / agent → workspace mapping file, how it is compared (real path, device and inode), what makes it refused (what the file shows) and what only skips a folder (what shows at run time), that it is the one necessary exception to "never crosses", and that no output prints an entry that is not its own (section 3).
9. The three kinds of export row are told apart by one field, `row`, with the values `usage`, `quality` and `pool`. Every row carries `export_version`, `account` and `row`, and a date: `day` on usage and quality rows, `week` (the local calendar date of that week's Monday, `YYYY-MM-DD`) on pool rows. Each kind has its own closed field list (section 7, step 1, with `week` added to the pool row); a row with a field outside its kind's list is rejected.
10. When two mapped folders resolve to the same place, the one skipped is the one whose real location differs from what the mapping file recorded (the one whose link was changed); the one whose location did not change is read as usual. The mapping records, for each folder, the real path and the device and inode seen when it was approved (section 3).
11. An account is decided by the mapping file only; a workspace config does not list accounts (section 2).
12. A login that the mapping moved to another workspace, whose hook has not been reinstalled yet, is shown on the board as a problem and listed by `guard status`; the acceptance sentence reads: a session whose hook names a workspace is never less restricted than with one workspace (section 5, step 3).

## 9. Consequences

- Money figures are estimates and labelled so; they are not an invoice.
- A per-card cost is shown only with the share of usage that could not be tied to a card.
- Separate storage, as strong as the operating system underneath it.
- More configuration for teams (accounts, workspaces, prices); a single user sees no change.

## 10. Open questions for the user

1. Is "account" one login at one provider, as in section 2? Does a login that is used for both Claude and Codex count as two accounts?
2. Is one workspace per isolated account acceptable (several ports or services), or must one page show several accounts that are isolated from each other, which needs the weaker filter design?
3. Should a project budget span workspaces (with the risks in section 4), or does each workspace hold its own?
4. Is `shared_projects` wanted at all (the other side sees the project name and card ids), or are workspaces fully separate and only day, model and kind totals roll up?
5. Prices: who keeps the price table up to date (shipped file or the user's config), and which currency?
6. For flat subscriptions, do we show "value at list price" next to the real fee the user types in?
7. Is a real boundary (separate operating-system users or containers) a requirement for the enterprise version, or is tidy separation enough?
8. Retention: how many weeks of exports are kept, and may an export leave the machine at all?
