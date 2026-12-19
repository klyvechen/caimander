# ADR 0001: FinOps for teams (several accounts, one honest picture)

- Status: proposed (waiting for the user's answers in section 7)
- Chinese version: [0001-finops.zh-TW.md](0001-finops.zh-TW.md) (kept in step with this file)
- `SPEC.md` stays the only source of formats. This ADR says what we want and why; when a step is built, its format goes into `SPEC.md` first.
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
- No promise against a person or agent set on getting round it. Like the guard (SPEC section 11), this is for slips and for tidy separation, not a security boundary inside one operating-system user (section 4).

## 2. Accounts

**What an account is.** One login at one provider that has its own allowance: for example one Claude login, one Codex (ChatGPT) login. It is not a machine and not a person:

- one machine can hold several logins (separate config or log folders);
- one login can be used on several machines (`laptop` and a remote one).

**Naming.** The user names accounts in the config (`acme-team`, `acme-lab`; the name rule of SPEC section 1) and says which log folders and status folders belong to which account. Anything not mapped belongs to `default`. A log folder belongs to exactly one account; a config that maps one folder twice is refused.

**Usage by account.** Every ledger row, usage record line and export row carries `account`. It is decided by where the row was read from (its log folder), never by anything written inside the log, so an agent cannot move its own usage to another account. A remote machine's rows keep the account that machine's config gave them.

**Budgets.**

- A weekly allowance belongs to an account. Today's `pools` already are the user's estimate of one provider or account; in this design each pool names its account.
- A project budget (SPEC section 11) stays per project, counted over the accounts that work on that project, unless the project is private to one account (section 3). A card budget stays a reminder.
- No shared budget across accounts that are isolated from each other (section 3): each sees its own.

**One card done by several accounts.** Inside one workspace (section 3) the card's tokens are summed over accounts, and also shown per account. Across isolated workspaces nothing is joined by default. If the user declares a project as shared (`shared_projects`), the roll-up may add, per card id of that project, the numbers of every account; the card's title, description and agent names are still never exchanged. A card id is only a name that passed the name rules.

## 3. Isolation between accounts (the CEO's requirement)

**Rule.** What account A used, A's cards and A's budgets cannot be read or changed by B.

**Decision: isolate by construction, not by filtering.** Each account gets its own *workspace*: its own config, its own state folder (ledger, limits file, override file, caches), and, when served, its own port. The default stays one workspace, which behaves exactly as today. A process only ever opens the files of the workspace it was started for, so a view or a report cannot show another account's data, however it is filtered or mis-filtered. We chose this over one process that holds everything and hides rows per viewer, because one missed filter in that design is a leak, and here a missed filter has nothing to leak.

**What is never allowed to cross accounts** (not in a file, not in a roll-up, not in a log line):

- card titles, descriptions, task ids of private projects, anything written by an agent;
- budgets, budget overrides (`guard allow`), the limits file, guard decisions and sessions;
- agent names and session ids, paths, the config, keys and tokens;
- usage broken down by agent or by card of another account.

**What may be merged**, because it is only numbers (and only through the export of section 5):

- tokens and estimated cost per day, per model and per kind of work, per account;
- project totals, only for projects the user declared shared, and per-card totals of those projects;
- quality counters (how much usage could not be tied to a card, stale or unreadable sources).

**Board and report.**

- `board`, `usage`, `report` and `guard status` take `--account <name>` (or the workspace they run in). Without it they show the current workspace. Every JSON output says its `account`.
- There is no command that prints several accounts' private data together. The roll-up (section 5) reads only exports, which hold the numbers above.
- A page served for one account never links to another account's page.

## 4. What this does not protect (said plainly)

All workspaces of one operating-system user can read each other's files. Folder modes (0700) and separate ports stop slips and accidental mixing, not an agent or person who means to read a neighbour. For a real boundary the user runs each account under its own operating-system user, container or machine, and the roll-up takes exports only. Docs and the board must say this wherever they speak of isolation.

## 5. First steps, order and acceptance

The order is chosen so that each step is small, measurable and does not change a format twice.

**Step 1. Versioned usage export with a price table.**

- `caimander usage --export` (JSON, `export_version` 1, `account`, week or day rows of tokens per model, kind, project) and a price table (`prices`: model prefix, per million tokens for input, output, cache write and cache read, currency, a date it applies from, a version). Cost is computed in one place only and the board, report and export all read it.
- A model with no price has cost `null`, never 0. The export says which prices were used (version) so two exports can be compared.
- Accounts exist in the export from version 1 (`default` when none are configured), so step 3 does not change the format.
- Accept: the export is numbers only (a test checks no text field is possible); sums equal `report --week --json`; unknown model gives `null`; an old reader ignores new fields; all in `SPEC.md` before code.

**Step 2. Measure how well usage is tied to cards.**

- A read-only measure: of the tokens in a period, how many are tied to a card by each rule of SPEC section 7 (branch, the one doing card, closing commit), and how many stay unclassified, per project and per agent. On one real run a large share was unclassified, which is why this comes before anyone shows money per card.
- Output goes into `quality` of the report and board JSON, and into the export. It is a number to improve, not a gate.
- Accept: a fixture with known answers gives exact shares; the measure changes no attribution; the board shows the share next to any per-card cost.

**Step 3. Several accounts and isolation (sections 2 and 3).**

- Config `accounts`, workspaces, `--account`, the roll-up over exports.
- Accept: with two fake accounts, a test starts both, writes distinct cards and budgets, and checks that no output of A (board, report, export, error text) holds anything of B; a mis-mapped folder is refused; the roll-up of two exports equals the sums of the parts and never prints a title, agent name or path.

Steps 1 and 2 can run in parallel; step 3 starts after the export format of step 1 is in `SPEC.md`.

## 6. Consequences

- Money figures are estimates and labelled so; they are not an invoice.
- A per-card cost is shown only with the share of usage that could not be tied to a card.
- Isolation is real between workspaces and only as strong as the operating system under them.
- More configuration for teams (accounts, prices); a single user sees no change.

## 7. Open questions for the user

1. Is "account" one login at one provider, as in section 2? Does a login that is used for both Claude and Codex count as two accounts?
2. Is one workspace per account acceptable (several ports or services), or must one page show several accounts, which needs the weaker filter design?
3. Should project budgets span accounts, or must each account hold its own budget for the same project?
4. Is `shared_projects` wanted at all (card totals across accounts), or are accounts fully separate and only day, model and kind totals roll up?
5. Prices: who keeps the price table up to date (shipped file or the user's config), and which currency?
6. For flat subscriptions, do we show "value at list price" next to the real fee the user types in?
7. Is a real boundary (separate operating-system users or containers) a requirement for the enterprise version, or is tidy separation enough?
8. Retention: how many weeks of exports are kept, and may an export leave the machine at all?
