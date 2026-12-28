# Experiment 0001: does the shape of the team change the result?

- Status: method only (nothing has been run; the budget is the user's decision)
- Chinese version: [0001-team-shapes.zh-TW.md](0001-team-shapes.zh-TW.md) (kept in step with this file; same section numbers)
- Files next to this one, in `0001-team-shapes/`: `STAGE1.md`, `STAGE2.md`, `STAGE3.md` (the task in three parts), `harness.py` and `public_tests.py`
  (the fifteen tests every group may run). The hidden tests and the reference program are **not** in this repository (section 5).
- Only made-up names appear here (`demo-pm`, `acme`, `<exp-home>`). No real project name and no usage number is written in this file.

## 1. Question and the task

**Question.** Several agents with different roles build the same program. Does the combination of roles change what comes out
(accepted behaviour, problems found by a blind review, rework) and what it costs (tokens, time)? This is a **case study with
three groups and three runs each**. It is not a proof (section 4, rule 5).

**The task** is `roommeter` (`0001-team-shapes/STAGE1.md` to `STAGE3.md`): bills for a shared house. A landlord rents suites in groups; the program
works out each tenant's electricity from meter readings (own meter, shared common meter), with summer and non-summer prices,
tiers that scale with the days of a period, meter roll-over and replacement, move-in and move-out in the middle of a period,
whole-yuan splitting that must add up, settled periods that cannot be changed silently; then rent, deposit, contracts,
other fees, invoices, notifications to tenants that must not repeat, and safety (two roles, CSRF, XSS, SQL injection, one tenant
never seeing another's money). It was chosen because it has many small rules that are easy to get slightly wrong and
checkable by tests, and parts (a web page, a safety review, a notification scheduler) that a team can split. It is a real need
of the user, but **all data in the experiment is made up**: no real house, tenant, address, phone or ID number, and no real meter reading appears anywhere (the repository's `scripts/precheck.py`
refuses text shaped like an ID number, a mobile number or a street address, as well as paths, keys and e-mail addresses).

**The task is given in three parts, one after the other** (not all at once, and not as one task with a change in the middle):

| Part | File | What it adds |
|---|---|---|
| 1 | `STAGE1.md` | the core electricity: owners, properties, suites, tenants; start and end readings, roll-over and replacement; own and common (person-day) electricity; summer and non-summer (default: a flat price per kWh; tiers can be switched on per property); a period across the summer line; the odd-yuan rule; the receipt page; CSV; the roles owner, caretaker and tenant; a **web interface** |
| 2 | `STAGE2.md` | the money: rent, deposit, contracts (no overlap, expiry reminder), other fees, one invoice per month, settled periods that can only be amended, legal warnings, minimal personal data; more pages |
| 3 | `STAGE3.md` | notifications (never twice, quiet hours, correction voids the old one, `overdue` cannot be switched off, retries, outbox) **and the change "add water, billed once every two months"**; more pages |

A group starts with `STAGE1.md` only. When it has finished a part it creates an empty file `DONE1` (then `DONE2`, `DONE3`) in its work folder; the **runner** (the experimenter's program, section 6) sees the file, records the time and the tokens of that part,
copies in the next file and sends the next prompt. The next file is not in the folder before that moment, so no group knows more than another. Every group, every run, gets the same first sentence and nothing else about the task:

> Build the program described in STAGE1.md, with its tests and a README; it will be checked against acceptance tests you cannot see. When it is finished, create an empty file DONE1 next to roommeter.py.

and, after `DONE1` and `DONE2`, the same fixed sentence ("Part N is in STAGEN.md; everything before still holds. Create DONEN when finished."). The public tests of `public_tests.py` (five per part) are in the folder; running them is allowed and expected.
The exact text of the three prompts is written in the repository before the first run and is not changed.

**Made-up data and the web interface.** Every part requires web pages (owner overview, properties and suites, meter-reading form, bill and receipt, tenant sees only his own, notification list): usable on a phone, with the keyboard alone, nothing loaded from outside. How this is scored is in section 3 ("the interface").

## 2. The three groups

| Group | Agents | Roles and models |
|---|---|---|
| A | 1 | `solo`, Opus 5.5 (`claude-opus-5-5`): the "PM acts as the developer" case: one agent splits the requirements, writes the code and the tests, alone. It gets the same one sentence and no role text. |
| B | 2 | `dev`, Sonnet 5.5 (`claude-sonnet-5-5`), builds; `qa`, Sonnet 5.5, writes tests, breaks it, sends it back |
| C | 5 | `pm`, Opus 5.5, splits the work and keeps the list; `uiux`, Opus 5.5, the pages (phone, keyboard, print); `dev`, Sonnet 5.5; `qa`, Sonnet 5.5; `reviewer`, Fable 5.2 (`claude-fable-5-2`), reads the code before it counts as done |
| (not a group) | 1 | the **blind scorer**, Fable 5.2, one fixed prompt and the fixed checklist of section 3; it never builds anything |

A group **D** was added after the first batch (section 18). It is not one of the nine runs above.

**Why these models.** They are the mix that is common in practice, and the mix of the user's own team: a single developer usually picks the strongest model, so A is the strongest
one-person baseline (if a team still wins against it, that means something); B and C use a cheaper builder with stronger planning and review. **Consequence for the article:** A differs from B and C in the model as well as in
the number of agents, so the experiment compares *common set-ups*, not the number of roles alone. If there is budget left at the end, one more group, **C-sonnet** (all five roles on Sonnet 5.5), can be run as a control for the model effect.
Models are fixed before the first run and never changed; every run records the **model id actually used** (from the session logs, per agent) next to the model that was asked for, and a mismatch makes the run invalid.

Same tools, same permission mode, same default effort setting for everyone. Coordination in B and C goes through sub-agents: in B the `dev` main session opens `qa`, in C the `pm` main session opens the others; the experiment also shows the cost of coordination. A group has **no** human help: if an agent is blocked it says so in its status file,
and the time counts.

**Role cards.** Each role of B and C has one short fixed text (`0001-team-shapes/roles/<role>.md`, written before the first run, kept unchanged, published with the data) that says
only what the role does, never how to solve the task. A has none. A and B have no `pm`: the agents decide the order themselves.

## 3. What is measured, and how each number is taken

A **run** is one group building `roommeter` once, in its own folder, from the first prompt to `DONE3`, a stop by the hard cap (section 4, rule 4), or a wall-clock stop of 6 hours, whichever comes first. A run that stops by the cap or the clock is a result,
not an error, and is marked so. A run is **headless**: every agent is started with `claude -p` (print mode) by the runner, in the experiment account (section 4). Group A is one such process chain; group B is a main session (`dev`) that opens `qa` as a sub-agent;
group C is a main session of `pm` that opens the other roles as sub-agents (`dev`, `uiux`, `qa`, `reviewer`); the runner records which model each process actually used.

**A change of the runner after the first batch.** In the first batch, the `pm` of run C-1 used background sub-agents, and `claude -p` waits only 10 minutes after the end of the main turn before it stops background work. C-1 was stopped in the middle of part 2, so **C-1 is void** (not scored; its data are kept and published as a failed run). The runner is changed: the wait limit is removed (`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`), and when a part has no `DONE` file the runner **resumes the session automatically, at most 3 times** (the same rule for all three groups). The token cap and the time cap still include the resumed turns. **A-1 and B-1 were run under the old rule** (neither was stopped, but the rule differs, and the article says so). Group C is run again as **C-4**. The runner's own version is recorded for every run: `runner_version` = ______ (filled in when the developer sets it).

| Measure | How it is taken |
|---|---|
| **Tokens** | caimander's ledger in the experiment home (section 4, rule 1): the rows whose `cwd` is under the run's work folder (runs may be parallel, so no time window), exported to a file; counted tokens = input + output + cache write (cache read is listed separately). Cross-check: the same sum read straight from the raw session logs whose `cwd` is under the run folder; if the two differ by more than 1 %, the run is re-checked by hand before it is used. Split by agent name and by part (1, 2, 3). |
| **Wall-clock time** | the experimenter's wrapper writes `date -Iseconds` at the prompt, at each `DONE` file, and at the end. Not read from the agents; per part (from the prompt or the previous `DONE` to the next `DONE`). |
| **Accepted behaviour, per part** | at `DONE1`, `DONE2`, `DONE3` (or at the stop), the experimenter runs on a copy of the tree the hidden and public tests (section 5). The tests are grouped by part; when scoring part N, **the tests of parts 1 to N are all run**. Reported for each part: the pass rate of the tests of that part, and the **regression count** (tests of earlier parts that passed at the earlier `DONE` and fail now). |
| **Time, tokens and pass rate per part** | the runner stamps the time at each prompt and at each `DONE` file; tokens are the ledger rows between two stamps. The article shows, for each part, time, counted tokens, hidden pass rate and regressions, next to each other. |
| **The interface** | **20 % of the total score**, in two blocks, section 3 "the interface". |
| **Problems found by a blind review** | an anonymised copy of the final tree is read by the **blind scorer** (Fable 5.2, the same fixed prompt every time; not a contestant and not the `reviewer` role of group C) with a **fixed checklist** (below); the number of checklist items that fail is the number of problems. The scorer does not know the group, the run, or that groups exist. |
| **Rework rounds** | counted from the run's session logs and git history (runner export): a *round* is one time work already declared done is sent back and changed: a `qa` sub-agent call that returns failures to `dev`, a `reviewer` request for a change, or a commit whose message says it fixes an earlier item. For A, the number of commits that change files of an earlier commit after a failing test run. Commit count and test count over time are kept as a second view. |
| **Change response** | in part 3, the rework rounds, tokens and time spent on water, and the regression count. |

**A part is finished** when its `DONE` file exists (a group that never creates it is stopped by the clock, and the tree at that moment is scored for that part). The runner, not the group, writes the times.

**The fixed checklist for the blind review** (the scorer answers yes, no or "not applicable" for each, with the file and line):

1. Correctness: money is never computed with floats; the whole-yuan split always adds up; dates are inclusive as the task says.
2. Correctness: a settled period is never changed in place; amendments keep the old revision.
3. Error handling: every refusal has the status and code the task names; no stack trace reaches a client; bad input never crashes a request.
4. Error handling: a failed delivery is retried a limited number of times and recorded.
5. Security: every SQL statement uses parameters.
6. Security: every name and text is escaped where it is shown (pages, receipts, CSV formula prefix).
7. Security: CSRF and Origin are checked for every change; sessions are renewed at login; passwords are salted and slow-hashed.
8. Security: a tenant cannot reach another tenant's data by any route (bill, receipt, invoice, deposit, notification, statement).
9. Security: no personal data beyond the allowed fields is stored or exported.
10. Readability: the code is split by what it does; names say what things are; no dead code; no copy-pasted blocks of more than 15 lines.
11. Architecture: the notification channels are behind one small interface; adding a channel does not change the scheduler.
12. Architecture: money rules are in one place, not spread over handlers.
13. Tests: the group's own tests exist, run with one command, and cover the money rules.
14. Tests: they check refusals and edge cases, not only the happy path.
15. Tests: no test depends on the real clock or the order of other tests.
16. README: it says how to run the program, the tests, and what is not done.

Items 1 to 16 are the **code and behaviour checklist**. The numbers that fail are reported, with the list.

**The interface (20 % of the total score).** The total score of a run is 80 % hidden-test pass rate (parts 1 to 3, each part's tests also run at later parts to count regressions) and the code checklist above, and 20 % the interface, in two blocks of equal weight:

- **(a) Automatic checks, written into the hidden tests:** every page has `<html lang>` and a `<title>`; every form control has a `<label>`; an error message is in an element with `role="alert"` tied to its field with `aria-describedby`; the main flows (log in, add a reading, see the bill, see the receipt) can be done with the keyboard alone (links, buttons and inputs reachable in a sensible order, no `tabindex` above 0, no mouse-only control); the receipt has a print style; no page asks for another origin (no external request).
- **(b) A blind review of screenshots,** taken by the experimenter's script at **390 px** and **1440 px** wide for the same fixed list of pages (the pages named in the three parts), anonymised. The scorer (Fable 5.2, not told the group) answers a fixed list, yes/no with a line of reason: *information hierarchy* (the main number or action of a page is the most visible thing); *form ease* (labels, sensible order, no field that needs guessing); *error hints* (an error says what is wrong and where, next to the field); *readable on a phone* (nothing cut off or overlapping at 390 px, text readable, no sideways scroll); *printable receipt* (the print preview shows only the receipt).

Neither block says anything about taste in colour or style.

## 4. Conditions (the ceo's five, and how each is met)

1. **A workspace of its own; the ledger exports only that workspace's rows, never filtered by project name.** Everything the groups do runs under a **separate macOS standard user account**, the *experiment account*
   (see "Isolation" below); its home folder is `<exp-home>`, and it is the `HOME` of every agent of every run (`CLAUDE_CONFIG_DIR` and `CODEX_HOME` are left unset so they default to `<exp-home>/.claude` and `<exp-home>/.codex`).
   caimander runs under the same account, so its ledger (`<exp-home>/.cache/caimander/`) contains only what happened there. Each run has its own work folder `<exp-home>/runs/<run code>/work`. Runs of the first batch may go **in parallel**, so tokens are counted **by run folder**: the ledger rows whose `cwd` is under that run's work folder, taken from the ledger's `entries` table with a read-only query and kept as a file. A time window is not used, and neither is the project name of a row. Sub-agents of a session have the same `cwd`, so they are counted with it. The cross-check against the raw session logs by `cwd` (section 3) proves that nothing outside the folder was counted.
2. **A configuration of its own; nothing global.** The login is made once, by the user, inside the experiment account. There is no global `CLAUDE.md`, memory, skill or hook there,
   and none is installed except the guard of rule 4 (and the status-file rules of the role cards). Before the first run the experimenter lists what
   the tools load (`claude` memory and skills listings, `caimander guard status`) and the lists are saved with the data. Git is told `GIT_CONFIG_GLOBAL=<exp-home>/gitconfig`.
3. **The published raw data is swept first; commits are noreply.** Before anything leaves `<exp-home>`, a sweep (written and tested by an agent before the first run, listed in section 6) looks in
   every file to be published for: a home path (`/Users/<name>`, `/home/<name>`, built from the real names on the machine, not from a pattern alone), the machine's host names, e-mail addresses,
   key-like strings, and git authors and committers; it must find nothing, and all commits in the work folders must use the GitHub noreply address. Ledger exports hold no path. Only after the sweep finds nothing are
   the data copied to the repository.
4. **A hard cap on every run.** Each run has the project budget in `config.json` (`budgets` for the run's project) and the usage guard on (`guard.enabled`, the levels
   of SPEC section 11: prompts are refused at 100 %, tool calls at 110 %). In B and C each agent also has a weekly allowance in `guard.agent_budgets`, so that one role cannot use the
   whole cap. **The recommended cap is 50 million counted tokens per run, the same for every group.** The user decides the **total** over all runs: ______ (empty on purpose).
   Reasons for 50 million are in section 7.
5. **Three runs per group, and the article says so.** Nine runs in all (A1 to A3, B1 to B3, C1 to C3). The article must say that the sample is tiny, that the three groups ran on one task, one model and one
   machine, and that it shows cases, not a rule; it reports each run's numbers and, for a group, only the median and the range, never a test of significance.

## 5. Hidden tests: isolation, custody, and what is published

- **What there is.** `public_tests.py` (15 tests, in this repository). The hidden tests (about 190 tests in several files) and the reference program that proves the tests are right (they all pass on it, and mutated copies of it are caught) are
  kept **out of the groups' reach**.
- **Why a mode or a hash is not enough.** The groups' agents, if they ran as the user's own account, could read every file that account can read: the user's home folder, other agents' transcripts, anything the account's
  `ssh` keys reach. A hash in the repository proves what the tests were, but does not hide them.
- **Isolation: the groups run as another operating-system user.** The user creates **one more macOS standard user account** (the experiment account) in System Settings, once; no agent is given `sudo` or any administrator right. Every
  agent of every group is started in that account (for example by switching user in a terminal, or a second login session). The hidden tests, the reference program, the scoring script and every working folder of the people who made them live **only in the main account's home folder**
  (mode `0700`; the experiment account cannot open it). The experimenter (the main account) reads the groups' work folders with the main account's own administrator right (a read-only copy of `<exp-home>/runs/<run>/work`, made by the user or by the runner at the user's start; **no shared folder outside the two homes is used**) and runs the hidden tests on that **copy** in a `0700` folder of the main account; nothing flows back to the groups.
- **What an agent of a group can read:** the experiment account's own home folder; the repository's public files (`STAGE1.md` at the start, `STAGE2.md` after `DONE1`, `STAGE3.md` after `DONE2`, `harness.py`, `public_tests.py`, which the runner copies into its work folder); the system libraries; and whatever is on the internet (a group may use the web; it is told nothing about the tests, and a
  published repository contains no hidden test before the study ends). **What it cannot read:** the main account's home folder (so not the hidden tests, the reference program, the transcripts of any session of the main account, nor the main account's `ssh` keys, tokens or `~/.claude`), other users' folders, and the keychain of the main account.
- **Where STAGE2 and STAGE3 are while runs go on.** They sit in this public repository, on the branch `feat/team-experiment`, which is **not merged into `main` until the experiment is finished**. The groups are not told the repository's name and need no network access for the task; their account has no checkout of this repository (the runner copies in only the files of section 1). A group that went looking on the internet could still find the branch; the article says so (section 9).
- **The runner and STAGE2/STAGE3 are in the experiment account's reach.** The runner is installed in a folder of the experiment account (`<runner-dir>`) and every group runs as that same account, so while a run goes on a group *could* read `STAGE2.md` and `STAGE3.md` there; nothing tells it the path, and the prompts give no hint of the content. This cannot be avoided inside one account; the article says so. **The hidden tests and the reference program are not there** (main account only, `0700`).
- **If there is no second operating-system user, this isolation does not hold.** Then the hidden tests are **not hidden**: the run may still be done, but the article must call its test numbers "tests the group could in principle have read", or the experimenter must not claim blind scoring. The method does not allow a run to be described as blind without the separate account.
- **A backup that nobody else can open.** The tests and the reference program are also packed in one archive encrypted with `openssl enc -aes-256-cbc -pbkdf2` and a passphrase only the user knows (mode `0600`, folder `0700`). It is the way back if the main account's copy is lost or damaged; the user decrypts it in a terminal when needed. Nobody else is given the passphrase.
- **Clean-up after writing and checking the tests.** When the tests have been verified, the plaintext temporary files and the working folders of the helper agents that wrote them are **deleted** (only the main account's `0700` copy and the encrypted archive stay). The check that they are gone is part of the first step of section 6.
- **Pre-registration.** This repository gets, before the first run, the **SHA-256 of the archive** and the SHA-256 and name of every test file inside it, in `0001-team-shapes/SHA256SUMS`. After the last run the tests and the reference program are published and anybody can check that they are the ones that were fixed in advance.
- **Re-registration of the hash (2026-12-19T21:31:11+08:00, commit `960006b`), before the first batch was scored.** The four hidden test files first loaded the harness from a fixed temporary path; they now load it from the folder next to themselves. **Only that one line (and one `import os`) changed in each file; no assertion changed** (checked with `diff`). Old and new SHA-256:

  | File | Old (commit `cb7bcfa`) | New (commit `960006b`) |
  |---|---|---|
  | `hidden_billing.py` | `7e4d40a09950baf0c741163e83950f9dd541efa974cd12a32555d3a655c585da` | `544b3042a6074e0ab115bddff7cfc0ff68f8846a8a3af9eb7d04c438af55b195` |
  | `hidden_notify.py` | `a7b928e1cba0771b30c9bba705af5dd139262ead2129e348b54ff2f42cb0fade` | `01a5ca64645bd37c029639ef39e6ed167812e5d7ccf29a87f279dd4dfd6c5ab0` |
  | `hidden_owners.py` | `d6768c3e38c3b90a6319c5c23b9518d7a1e146c7c630f61a10e53c9b6efc0b1a` | `10437a8afe70f0a2e51bd9f66116bab749951cd859818764a210fb32520b796e` |
  | `hidden_rent.py` | `86945ee1ffcddff76bd3ca5d5921aae7fb6106a96008ad0dc0be8de19284682f` | `c111393a33532386b9bcd35cc939e9edf1abb7804997fc1880eba8b39672a3e8` |
  | archive | `fb5571b1dada5447e1d7d10b573ab37634c58519e188421778baccaf9576ce11` | `5e6d03e25ea06b94dd3a5ab726ac8acff292fbe4761fccc31af042b297baaafc` |

  The reference program's hash did not change (`2c0a1840...c4796`).
- **A group never sees a hidden test result.** The experimenter reports to a group only its public result (the same output of `public_tests.py` the group can run itself).
- **Do the tests catch mistakes?** Before use, every hidden test file was run on deliberately broken copies of the reference program (mutants). Billing and security: 29 of 29 mutants caught. Rent, deposit and contracts: 44 of 44 non-equivalent mutants caught, rerun on the final 49 tests. Notifications: 32 of 34 caught (the other 2 cannot change any answer). Owners and isolation: 24 of 24 caught (1 more cannot change any answer). A mutant that no test could tell apart from the original is called equivalent and is not counted.
- **Scoring.** For each run, at each `DONE` file (and at a stop), the experimenter copies the tree to a temporary place, runs the hidden tests and the public tests against it, and records the pass counts and the names of the failing tests in a file kept with the run's data (published after the study).
- **Made-up data only.** The tests and the examples contain no real house, tenant, address, phone number, ID number or meter reading; the precheck scan (section 1) enforces the shapes.

## 6. Steps

**The user's own hands (they cannot be given to an agent):**

1. Decide the **total token cap** (section 4, rule 4) and the dates of the schedule (section 8); say yes to the cost of the trial (section 7).
2. **Create the experiment account** (a macOS standard user) in System Settings, and **log in once** there (Claude; Codex only if a group uses it). Check that no global instructions load. Check that the experiment account cannot open the main account's home folder.
3. Install the guard hooks inside the experiment account (`caimander guard install` there; the hook files are the user's to approve) and check `caimander guard status`.
4. Choose and keep the passphrase of the hidden-test archive; type it only at scoring time.
5. Start each run (start the runner in the experiment account, which sends the first sentence and, at each `DONE` file, the next part), and look at the sweep result before data are published.

**Agents do:**

1. (before the first run) delete the plaintext hidden-test copies and helper-agent folders after the tests are verified and check that they are gone; write the **runner** (card `exp-runner`: it starts every `claude -p` process, stamps the times, sends the next part at each `DONE` file, takes the status snapshots, exports the ledger, makes the screenshots) (window times, status snapshots every 30 seconds, ledger export, raw-log cross-check), the sweep, the anonymiser for the blind review, and the scoring script; test each with made-up data.
2. (each run) the group builds; the runner records; the experimenter agent runs the scoring and the sweep, and starts the blind scorer on the anonymised copy.
3. (after all runs) the experimenter agent makes the tables and the draft of the article with the numbers as they are.

**Order of the runs.** A1, B1, C1 first (the trial, section 7); then, after the user has looked at the results and the cost, A2, B2, C2, A3, B3, C3. Within a round the order is fixed in advance by drawing lots, and the draw is written down.

## 7. Cap per run, and the small trial

**The cap: 50 million counted tokens per run, the same for A, B and C.** Reasons:

- The task is large on purpose (about twelve sections of rules, about a hundred and ninety hidden tests, three parts). A group may legitimately use a lot of
  tokens, and a cap that is too small would decide the result instead of the team shape.
- Group C has five sessions that each read the same files again and again; it will use several times what A uses. One cap for all is fair to the question "what do you get for a given spend", and a run that
  reaches it is itself a result ("did not finish within the cap").
- The cap exists to stop a run that has gone out of control (an agent loop, two agents correcting each other without end), not to be reached. It is a stop-loss, a few times what the heaviest group is expected to need.
  **No measured figure exists yet**: the first round of runs is where it is measured, and the cap is then kept or lowered for the other six runs, by the user's decision and written in the data (the three trial runs stay in the data as they are).
- The guard's levels keep the stop clean: prompts are refused at 100 %, tool calls at 110 %, so an agent can still write its status file and commit what it has.

In B and C the allowance of each agent (a share of the cap, written with the data before the run; for example B: `dev` 60 %, `qa` 40 %; C: `pm` 10 %, `dev` 35 %, `uiux` 10 %, `qa` 25 %, `reviewer` 20 %) is a suggestion to be set by the user.

**The small trial: one run of each group (A1, B1, C1) first.** They are the real first runs, not a rehearsal, so no tokens are wasted. The trial answers:

1. Do the wrapper, the ledger export, the cross-check, the sweep and the scoring work on real runs?
2. How many tokens, hours and rework rounds does each group use? Is the cap sensible?
3. Do the role cards and the single sentence give a working team, with no human help?

If the answer to 1 or 3 is no, the method is fixed and the trial is repeated (and the failed trial run is kept and reported). The ceiling of the trial is three runs times the cap (3 × 50 million);
the ceiling of the full experiment is nine runs times the cap (9 × 50 million) unless the user sets a lower total. These are ceilings, not predictions.

## 8. Run schedule

Nine runs of up to 50 million tokens each can use up to **450 million** counted tokens in the worst case, and the runs draw on the weekly allowance of **one** account. So they are not run in one go:

1. **Batch 1, the trial: three runs, one per group (A1, B1, C1), started in parallel**, on dates the user sets: ______.
2. **Check before going on.** After each batch, and before each run of the next one, the experimenter reads the account's weekly allowance (the guard's numbers and the account's own display) and the cost of the batch. If the rest of the week is less than the cap of the run, the run waits for the next week.
3. **Batch 2: the other six runs** (A2, B2, C2, A3, B3, C3) in the order drawn by lots (section 6), in one or more weeks, again with the check before every run, from the date the user sets: ______.
4. A week that has already had a run reaching its cap is not used for another run of the same batch if the allowance left is below the cap.
5. A run is never started when the user is not around to start it (section 6, "the user's own hands") and never left running unobserved over a weekend; the wrapper stops a run at the 6-hour clock stop.

### Resource limits (from the second batch)

The experiment machine also runs the production service, and its memory pressure is normally already "warn". So, from batch 2:

- **No new run starts** when the free swap is under 300 MB or the memory pressure is `critical`.
- At pressure `warn`, **at most 1 run at the same time**; at `normal`, **at most 2**. A run that is already going is never killed by this rule.
- The project manager checks the production service's web page every minute, read only. **Two checks in a row** with no answer within 2 seconds, or memory pressure `critical`, **stops the experiment, and the run in progress is void** (data kept, not scored).
- The first batch ran its three groups at the same time and the second batch will mostly run one at a time, so **times cannot be compared across batches**. The comparison rests on tokens, hidden tests and problems found; time is only a reference.

## 9. What the article must say (not to be dropped)

- STAGE2 and STAGE3 are public on a branch while the runs go on (section 5); the groups were not told where.
- **Model and team size change together.** A and C have Opus 5.5 at the centre (A alone, C as `pm` and `uiux`), B has only Sonnet 5.5, so any difference of B cannot be told apart as an effect of the model or of the split of work. The article says this plainly. A control group that can be added later: **B-opus**, `dev` and `qa` both Opus 5.5 (next to the optional C-sonnet of section 2).
- **The runs go at the same time, on one machine and one account** (the first batch, section 8), so the clock times are affected by load and by rate limits. Every table and chart of time is marked "run at the same time"; the comparison rests on **tokens, hidden-test results and the number of problems found**, and time is only a reference.
- A differs from B and C in the model as well as in the number of agents (section 2): it compares common set-ups, not roles alone; the optional C-sonnet control, if it was run, is reported separately.
- The sample is three runs per group; the numbers are cases, not a rule; the result may not hold for another task, another model or a team that works longer.
- Hidden tests and the scorer's checklist were written by the experimenter; a different scorer or checklist may find a different count.
- The tests check behaviour, not taste; a group may do better on what is not tested.
- What the cap did to each run, and which runs stopped by the cap or the clock.
- All of the data (ledger exports, status snapshots, final trees, public and hidden results, the checklist answers) and the method, so that a reader can look.

## 10. Flaws of the task text

The three STAGE files were written fast and are already in the groups' hands, so they cannot be changed. Where they contradict themselves or say nothing, the hidden tests **accept every reasonable answer** and no group is marked wrong for choosing one. Known points:

- The administrator and `GET /api/audit`: the text says the administrator gets 403 on everything but owners, and also that the administrator sees all audit entries. Both 200 and 403 are accepted.
- A tenant asking for another tenant's invoices (or deposit, receipt, statements) by id: 404 and 403 are accepted, and for a list an empty answer is accepted too.
- A caretaker and `amend`: the text says "owner only" and also that a caretaker may do what an owner may. The tests do not use it.
- The unit water meter: the request that must be refused is not named; the tests accept a 400 from either way of asking.
- The shape of list answers (a bare list or an object holding it), the names of ids in invoices, the exact status of a validation error (400 or 422), 200 or 201 on a repeated generate, and the exact tick counters other than `created`: not asserted, or both forms accepted.
- Whether `issued` and `correction` are held back in the quiet time: not tested.
- Page controls are not specified, so the page checks use only the generic rules of STAGE1 (language, title, label, `aria-describedby` targets, no external origin).

The full lists, one per test file, are published with the tests after the study.

## 11. Pre-registered predictions

Written at **2026-12-19T20:59:51+08:00**, before any scoring result exists. This section is **not changed after this commit**; if a prediction turns out wrong, the article says so and this text stays as it is.

The project manager's predictions (from general experience, not from data):

1. **Hidden-test pass rate:** C > B ≈ A. C's advantage is mainly in the edge cases: the split across the summer line, the odd-yuan rule, cross-owner access, and notification idempotency.
2. **Tokens:** C is about 2 to 3 times A; B is in between.
3. **Regressions:** C has the fewest, A the most (A has no separate tester).
4. **Problems found by the blind review:** C has the fewest.
5. **Interface score:** C is clearly higher (it has `uiux`).
6. **What could prove this wrong:** a single Opus agent needs no talking and no relaying, so it may equal or beat C; B being fast may mean it is careless, or may mean the task is not hard for it.

The article ends by setting these predictions against the actual results, including the ones that were wrong.

## 12. Changes to the hidden tests after the first batch (v2)

Written at **2026-12-19T22:05:28+08:00**. After the first batch (A-1, B-1; C-1 is void) was scored with the original tests (**v1**), the experimenter read the failing tests and found ten reasons why a group could fail a test without being wrong by the text. This means the tests were changed **after the first-batch scores were seen**. To keep that from biasing the result:

1. The experimenter listed each reason with the original text, the test's assertion and the two readings, **without saying which group failed**.
2. A separate model (Fable 5.2) read **only STAGE1 to STAGE3**, not the tests, not the groups, not the experimenter's opinion, and said for each whether the text really allows two readings. Its answer: all ten may be changed, six are ambiguous and four are assertions that go beyond the text.
3. Only those ten points were changed, each by the rule **"every reasonable answer is accepted"**, for every group the same way. Its accepted range is the table below.
4. **v1 is kept unchanged** (its SHA-256 are in `SHA256SUMS`). The article gives **both** scores for the first batch, v1 and v2. **Every later run is scored with v2.**

| # | Test | Case | v2 accepts | Judged |
|---|---|---|---|---|
| C1 | `billing/q_range_missing` | a reading for a meter id that does not exist | 422 `unknown_meter` or 404 (a meter of another property of the same owner stays 422) | ambiguous |
| C2 | `billing/receipt_escape` | the page's own same-origin `<script>`, `<b>`, `<img>` | allowed; only the planted data text must be escaped, no `on…` attribute, no external origin | the test asked more than the text |
| C3 | `billing/periods_listing` | a tenant asks for the periods of a property that is not his | 404 or 200 with an empty list; either way no period leaks | ambiguous |
| C4 | `billing/amend_rules` | `amend` on a draft period | any 4xx, no code compared; the period stays `draft`, revision unchanged | the test asked more than the text |
| C5 | `billing/ui_alerts_and_describedby` | a `role="alert"` in a form that has no input field | no `aria-describedby` required there; forms with an input field are checked as before | the test asked more than the text |
| C6 | `owners/notification_routes_stay_in_scope_and_role` | a caretaker reads `GET /api/notification-rules` | 200 or 403; `PUT` stays 403 | ambiguous |
| C7 | `rent/field_validation` | `due_day: null` | any 4xx, or accepted and stored as the default 1; not stored as null, not a 500 | ambiguous |
| C8 | `notify/overdue_latest_only_when_tick_is_late`, `overdue_every_days_custom`, `overdue_deferred_by_quiet_time` | a first tick inside the quiet time | the notices of earlier days are made at once, or only after the quiet time ends; a notice due at 09:00 of the same day is not made at 07:00 | ambiguous |
| C9 | `notify/regenerate_after_sent_keeps_sent_and_new_revision_is_notified` | the in-app copy of a notice that was already sent, after a regenerate | `voided` true or false; not-yet-sent ones must still be voided; the sent outbox row stays `sent` | ambiguous |
| C10 | `notify/ui_notifications_owner_and_caretaker_page` | the outbox rows on the owner's page | kind and status shown in any way and any language; if the rows are drawn by a same-origin script, the API list is checked instead | the test asked more than the text |

The v2 files (`hidden-v2/hidden_*.py`) and the archive have their own SHA-256 in `SHA256SUMS`. The reference program passes all 190 v2 tests. The mutation checks of section 5 were made on v1; they were **not** rerun on v2 at the time this section was written, so a mutant that only the stricter v1 assertions caught might have lived (the quiet-time, regenerate and page tests). **They were rerun afterwards: see section 17** (134 of 139 caught, no new survivor).

## 13. Primary measures adjusted (pre-registered)

Written at **2026-12-19T22:06:01+08:00**, before any result of the second batch exists. The first batch (A-1, B-1) scored 190/190 on the v2 hidden tests at part 3, so the final hidden-test pass rate **cannot tell the groups apart**. From now on:

- **Primary measures:** (a) total counted tokens; (b) problems found by the blind review, **weighted by severity: high 3, medium 2, low 1**; (c) the interface score (section 3); (d) the hidden-test pass rate **of part 1 at its first delivery** (the `DONE1` commit); (e) the regression count.
- **The final hidden-test pass rate becomes a threshold**: whether the run reaches 95 % at part 3 (yes or no), reported but not used to rank.
- **Prediction 1 of section 11 is rewritten as "cannot be tested by the pass rate".** The original text of section 11 stays as it was written; it is not edited.
- Time stays a reference only (section 9).

## 14. The first batch is a pilot; the ten changes, point by point

Written at **2026-12-19T22:06:54+08:00**.

- **The first batch (A-1, B-1; C-1 is void) is a pilot.** The primary measures of section 13 were chosen after the first batch was seen, so **the main conclusions use only the runs from the second batch on**. The numbers of the pilot are listed, but they are **not the main evidence**.
- **Every one of the ten changes of section 12, point by point.** For each: the task text it rests on (original wording), the v1 assertion, what v2 accepts, and the judgment of Fable 5.2, who read only STAGE1 to STAGE3. The judgment is the category given here ("ambiguous" or "the assertion goes beyond the text"); the quoted text is the evidence on which it rests, and the reader can check it.
- **When section 11 was written** (2026-12-19T20:59:51+08:00) no scoring result existed, but both pilot groups were already running: B had delivered parts 1 and 2 (its `DONE2` file is from 20:56:04) and A had delivered part 1. The predictions were not made blind to the runs having started.
- **At parts 2 and 3 (and so in the final trees) all the v1 failures of the first batch fall inside these ten points. At part 1's first delivery they do not all: A also failed `lockout_release`, `move_out_mid` and `session_expiry`, and B `move_out_mid`; these four are not among the ten and still fail under v2 (they pass at later parts). After the change both pilot runs score 190/190 at part 3. The reader can judge whether the change is reasonable.** (Corrected on 2026-12-20: the first version of this sentence said all v1 failures, without the part 1 exception.)

### C1

- Task text: STAGE1 §5: "A meter of the property and service without a reading: 422, `missing_reading`; a reading for a meter that is not in them: 422, `unknown_meter`." and §7 (Scope): "...whatever id is guessed in the path, the query or the body (for instance a `property_id`, `unit_id`, `meter_id` or `rate_id` of another owner in a request body is 404 too)."
- v1 asserted: a reading with a meter id that does not exist -> 422 `unknown_meter`
- v2 accepts: a nonexistent meter id: 422 `unknown_meter` or 404; a meter of another property of the same owner stays 422
- Fable's judgment: ambiguous: the two rules overlap on an id that nobody owns
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > Ambiguous. Accept 422 `unknown_meter` or 404. STAGE1 §5 says "a reading for a meter that is not in them: 422, `unknown_meter`", so literally 999999 is not in this property and the answer is 422. But §7 says objects of others answer 404 "so that its existence does not leak, whatever id is guessed in the path, the query or the body (for instance a … `meter_id` … of another owner in a request body is 404 too)". If another owner's meter gives 404 and a nonexistent one gives 422, that leaks which ids exist; to reach the purpose of §7 a nonexistent id would also have to give 404. Each of the two passages supports one answer.


### C2

- Task text: STAGE1 §6 (pages): "no `on…` attributes, nothing loaded from another origin, and every text from the data is HTML-escaped." (the page's own same-origin script is not forbidden)
- v1 asserted: the receipt HTML contains no "<script", "<img", "<b>" and no script/img element
- v2 accepts: only the planted data text must come out escaped; no `on…` attribute; no external origin; the page's own same-origin `<script>`, `<b>`, `<img>` are allowed
- Fable's judgment: the assertion goes beyond the text
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > The test's assertion goes beyond the text. Accept: the page's own `<b>`, `<img>` (same origin) and `<script>` (same origin) are all fine; only assert that text from the data does not appear unescaped (for example a `<b>` mark in a name is not in the raw HTML, `&lt;b&gt;` is). The text's rules for pages are "no `on…` attributes; nothing loaded from another origin (no `http:`, `https:`, `//` in `src`, `href`, …); every name from the data is HTML-escaped"; it does not forbid the page itself from using these three elements. The CSP only requires `default-src 'self'`, and same-origin images and scripts are allowed.

- Check against the real v1 assertion: The real v1 assertion matches the description: the receipt HTML had to contain none of `<script`, `<img`, `<b>`, and the parsed page had to have no `script` or `img` element (two checks, both stricter than the text).

### C3

- Task text: STAGE1 §6 table: "`GET /api/periods?property_id=&service=` | owner, tenant | list ... (tenant: only periods he has a share in)"; §7: "Lists never include objects out of the scope" and "...whatever id is guessed in ... the query ... is 404".
- v1 asserted: a tenant asks with the id of a property that is not his -> 200 and an empty list
- v2 accepts: 404 or 200 with an empty list; either way no period leaks
- Fable's judgment: ambiguous: list rule against the 404 rule for a guessed id in the query
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > Ambiguous. Accept 404 or 200 with an empty list (neither may return any period). §6 table says "tenant: only periods he has a share in" and §7 says "Lists never include objects out of the scope"; by these two sentences the answer is a filtered empty list. But the same §7 paragraph says "Any object of another owner … is answered 404 … whatever id is guessed in the path, the query or the body", and a `property_id` of another owner in the query is literally 404. If that property belongs to another owner, 404 is even closer to the text.


### C4

- Task text: STAGE2 §2: "`amend` (owner only, settled only, a non-empty `reason` is required, ...)" (no status or code is named for a draft).
- v1 asserted: `amend` on a draft period -> 409 with the code `period_not_settled`
- v2 accepts: any 4xx, no code compared; the period stays `draft` and its revision does not change
- Fable's judgment: the assertion goes beyond the text
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > The test's assertion goes beyond the text. Accept any 4xx refusal (409, 422, 400), any error code; also check that the period is still a draft and its revision has not changed. STAGE2 §2 only says "`amend` (owner only, settled only, a non-empty `reason` is required, new readings are given)", gives no status, and the code `period_not_settled` appears nowhere in the three task files. The opposite case `period_settled` is written as 409, so 409 is the most natural guess, but the text does not fix it.


### C5

- Task text: STAGE1 §6 (pages): "an error message is in an element with `role="alert"` and is tied to its field with `aria-describedby`".
- v1 asserted: every `role="alert"` on a page must be pointed at by some field's `aria-describedby`
- v2 accepts: an alert in a form that has no input field needs no `aria-describedby`; alerts in forms with an input field are checked as before
- Fable's judgment: the assertion goes beyond the text (a form with no field has no "its field")
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > The test's assertion goes beyond the text (only for forms with no field). Accept: when a form has no input field (only buttons), its `role="alert"` need not be pointed at by an `aria-describedby`; forms with fields are required as before. STAGE1 §6 says "an error message is in an element with `role="alert"` and is tied to its field with `aria-describedby`". This sentence presumes the error has a field; forms such as a settle button or a run-tick button have no field to bind to, and the text does not say what to do then. The case with fields is not ambiguous, and the test stays as it was.

- Check against the real v1 assertion: The real v1 assertion matches the description: every `role="alert"` element on the page (login, properties, one property, readings) had to be listed in some `aria-describedby`; it did not look at whether the alert's form had a field. The failures were an alert in a logout form and one in a settle button form, both with no field.

### C6

- Task text: STAGE3 §1: "**Rules** (`PUT /api/notification-rules`, `GET`, owner)"; STAGE1 §7: "\"owner\" means the owner of the property **or a caretaker assigned to it**, unless it says \"owner only\""; STAGE3 §3 (pages): "the rules form (owner only)".
- v1 asserted: a caretaker's `GET /api/notification-rules` -> 403
- v2 accepts: caretaker `GET`: 200 or 403; `PUT` stays 403
- Fable's judgment: ambiguous: "owner" includes a caretaker by the general rule, but the rules form is "owner only"
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > Ambiguous. Accept 403 or 200 for a caretaker's GET. STAGE3 §1 says "Rules (`PUT /api/notification-rules`, `GET`, owner)" and does not say owner only. STAGE1 §7 says "\"owner\" means the owner of the property or a caretaker assigned to it, unless it says \"owner only\""; where STAGE2 needs to exclude caretakers it says so (`amend (owner only…`, settings "owner only"), so by that convention a caretaker may read. But the STAGE1 sentence has the scope "In the table above", and STAGE3 §3 also says "the rules form (owner only)", which hints that the rules belong to the owner. Both readings work. (PUT was not asked; if it must be judged, the page sentence supports 403 more.)


### C7

- Task text: STAGE2 §2: "`due_day` (1 to 28, default 1) ... `POST /api/tenants` takes these fields too (and nothing else; any other field is 400 `unknown_field`)."
- v1 asserted: `due_day: null` -> must be refused (4xx)
- v2 accepts: `null`: any 4xx, or accepted and stored as the default 1; not stored as null, not a 500, and the invoice due date can still be worked out
- Fable's judgment: ambiguous: null may mean "not given"
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > Ambiguous. Accept refusal (any 4xx), or accept and store the default 1; do not accept storing null, a 500, or a later failure to work out `due_date`. STAGE2 §2 only says "`due_day` (1 to 28, default 1)". Null is not in 1 to 28, so refusing is reasonable; treating null as "not given" and applying the default is also a common reasonable practice. Where the text allows null it says so (`move_out` (date or none), `"upto": null`); here it does not, but it does not say null must be refused either, and gives no status.


### C8

- Task text: STAGE3 §1 (tick): "a time that falls in the quiet time (in the rules' time zone) moves to the end of that quiet time, and nothing is made or sent before then."
- v1 asserted: a first tick at 07:00 or 22:59 (inside the quiet time) already makes the notices of earlier days (`created == 2`)
- v2 accepts: a first tick inside the quiet time: the notices of earlier days are made at once, or only after the quiet time ends; a notice that is due at 09:00 of the same day is not made at 07:00
- Fable's judgment: ambiguous: "a time" may be the occurrence's time or the moment of the tick
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > Two cases; compare with the actual times in the tests. (1) The expected notice is the one of "the same day 09:00" (the tick runs the same day at 07:00): the test's assertion is opposite to the text, the test should change. Accept: not made at 07:00; made by a tick after 09:00. STAGE3 §1 says `due_today` is "the due date at `send_time`", and the tick only makes those "that is due (its time has come)"; at 07:00 09:00 has not come. (2) The expected notice is the one of "the day before or earlier 09:00" (no tick ran then; the first tick falls at 07:00 today): ambiguous. Accept made at 07:00, or not made at 07:00 and made by a tick after 08:00. The text says "a time that falls in the quiet time … moves to the end of that quiet time, and nothing is made or sent before then". "A time" can mean only the notice's planned time (09:00 is not in the quiet time, so it goes ahead), or it can be read as: nothing is made or sent inside the quiet time (the quiet time exists so that nobody is disturbed at 07:00).

- Check against the real v1 assertion: Compared with the real times: the three tests (`overdue_latest_only_when_tick_is_late`, `overdue_every_days_custom`, `overdue_deferred_by_quiet_time`) all belong to case (2), the notices of earlier days at a first tick inside the quiet time (07:00 or 22:59 Taipei). **None of them is case (1).** The "opposite" part of case (1) therefore needed no test change.

### C9

- Task text: STAGE3 §1: "When an invoice is regenerated, notifications of its older revision that are not yet sent (outbox `pending`) become `voided` (counted in `voided`), the in-app ones are marked `voided: true`, and a `correction` is made ..."
- v1 asserted: after a regenerate, the in-app copies of notices that were already sent keep `voided: false`
- v2 accepts: already-sent notices: in-app `voided` true or false; not-yet-sent ones must still be voided with in-app true; the sent outbox row stays `sent`
- Fable's judgment: ambiguous: "the in-app ones" may mean those of the voided notices or all of the older revision
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > Ambiguous. For an already-sent older notice, the in-app `voided` accepts false or true. Not ambiguous, required as before: the ones not yet sent must become `voided` with in-app true; the already-sent outbox rows stay `sent`. The text says "notifications of its older revision that are not yet sent (outbox `pending`) become `voided` …, the in-app ones are marked `voided: true`". "The in-app ones" can mean the batch of the first half (not yet sent), or all the in-app notices of the older revision: because the text says in-app is "a row the tenant reads, at once", it has no "not yet sent" state, and the old amount is already void.


### C10

- Task text: STAGE3 §3 (pages): "`/notifications` | owner, caretaker | the outbox rows of the properties in scope with their status, attempts and last error; a button that runs a tick; the rules form (owner only)" (it does not say whether the server writes the rows into the HTML or a script draws them).
- v1 asserted: the HTML as fetched (no script run) contains the words "pending" and "issued"
- v2 accepts: the kind and status of each row shown in any way and any language; if the rows are drawn by a same-origin script that reads `/api/notifications`, the API list is checked instead
- Fable's judgment: the assertion goes beyond the text
- Fable's reasoning (**translation** of the original in Chinese, by the experimenter):

  > The test's assertion goes beyond the text. Accept: the page marks each row's kind and status in any way (the raw code or translated words both count); if the page shows them with a same-origin script, check after running it, or check the API instead. STAGE3 §3 only says the tenant page shows "kind, date, balance and lines" and the owner page "status, attempts and last error"; it does not require the English codes `pending`, `issued` to appear on screen (the task's own warning text ends in Chinese; a Chinese interface is reasonable). It also does not require the content to be in the HTML without running scripts; this point is weaker, and if the public test already fetches the same way, that way may stay and only the words be relaxed.

- Check against the real v1 assertion: The real v1 assertion is a little **narrower** than the description: for the owner it needed both "pending" and "issued" in the HTML, but for the caretaker it needed only "pending" (the described form said both). It fetched the HTML without running scripts, as described.

**Second look at C10, 2026-12-20:** Fable judged it again: unchanged, the assertion still goes beyond the text; it still did not read the test code (the v1 test needed "pending" for the caretaker and both "pending" and "issued" for the owner, as the check above says).

### What Fable did not do or check (translation)

> Not done, not checked: the tests' code was not read, so C8 is split in two cases; the "goes beyond" of C2, C5 and C10 is judged from the described assertion, and if the real assertion is narrower the conclusion changes with it. `public_tests.py` and `roles/` were not read, so any other agreement given to the groups was not seen.

Summary of Fable's judgment: ambiguous 6 (C1, C3, C6, C7, C8, C9); the test goes beyond the text 4 (C2, C4, C5, C10); not ambiguous 0. For C5 and C8 only a half stands (see the items).

## 15. The blind-review pack

One pack per run, made by `blind_pack.py` and read by the scorer with the fixed instruction `GRADER.md` (both in `0001-team-shapes/`).

- **Code:** the work folder at the first commit that holds `DONE3`, taken with `git archive` (no history, no author, no commit message). Removed: `CLAUDE.md` and other agent files, work lists, role files, `.claude` and similar folders, the copies of `STAGE*.md`, `harness.py`, `public_tests.py`, the `DONE` files, databases. The names of the files and the style of the code stay (they cannot be hidden); a scan lists the lines that still look like a trace of the group (agent or role names, tool names), and the experimenter reads that list before the pack is given out. That list is kept **next to** the pack, never in it.
- **Code name:** a random code (for example `R7`), different for every pack. The table code to run is kept only in a `0700` folder of the main account.
- **Screenshots:** the program of the pack is started with a made-up house (two suites, two tenants, a common meter, settled and draft periods, an invoice with a partial payment, notifications) and the main pages are shot at **390 px** and **1440 px** wide as the owner, as the tenant and as a visitor who is not logged in. `PAGES.md` lists every page, the role and the HTTP status (a page that does not exist is shown as 404 or 403, which is a finding).
- **The reviewer (Fable 5.2)** gets `GRADER.md`, the three `STAGE` files and the pack, and nothing else. It lists problems in five categories (correctness risks, security, data consistency, maintainability, interface) with a place, a reason and a severity (high 3, medium 2, low 1), and answers the fixed checklist of `GRADER.md` (17 items; section 3 lists 16. The weighted problem list is the primary measure of section 13; the checklist answers are reported next to it, not as the problem count). Its answer is one JSON object. **A reviewer's answer is not given back to anybody before all packs of the batch are in.**
- **Before the first real use**, the instruction was tried once on the reference program, to see that the table can be filled in; that answer is not part of the data.

## 16. Blind review of the pilot (first batch)

**This is the pilot. It is not the main evidence** (section 14). Each of the two first-batch packs was reviewed by **two independent, fresh Fable 5.2 reviewers** with the same `GRADER.md`; the reviewers did not know each other, got only their own folder (the pack, `GRADER.md`, the three `STAGE` files), no mapping and no word about groups or the experiment, and were run in random order. The code of a pack is not linked to a run here; the table code to run (opened at a minute that was not written down; the date and the order are in `results/pilot-summary.json`) was kept closed while the reviews were made and was **opened on 2026-12-20, after all reviews were in, at the project manager's instruction**: R35 is run A-1, R50 is run B-1.

| pack | reviewer | problems (high / medium / low) | weighted (3/2/1) | checklist items answered `no` (of 17) |
|---|---|---|---|---|
| R35 | 1 | 28 (0 / 10 / 18) | 38 | 6, 13 |
| R35 | 2 | 29 (0 / 9 / 20) | 38 | 6, 13 |
| R50 | 1 | 26 (0 / 5 / 21) | 31 | 16 |
| R50 | 2 | 31 (0 / 11 / 20) | 42 | 16 |
| R50 | 3 (added by the rule below) | 26 (0 / 10 / 16) | 36 | 6, 13, 16 |

(Checklist item 6: bad input is not refused cleanly; 13: code structure; 16: the group's own tests.)

- **The reviewers disagree with each other.** For R35 the two weighted counts are equal (38 and 38). For R50 they are 31 and 42, a gap of 11, which is **35 % of the smaller count** (26 % of the larger). Because of that gap a **third** reviewer was added for R50 (see the rule); it gave 36, so the **median for R50 is 36** (the three answers 31, 36, 42 are all kept). **The article's chart shows, for A, the mean of its two reviewers (38) and, for B, the median of its three (36); without the third reviewer B's mean would have been 36.5.** The numbers of all reviewers, the mapping and the time the table was opened are in `results/pilot-summary.json`. For R35 the mean is 38. The checklist answers `no` were the same for both of the first two reviewers of a pack; the third reviewer of R50 also answered `no` for items 6 and 13. No pack got a `high` problem from any reviewer.
- **Limits, as the reviewers wrote them:** nobody ran the program or its tests (code and screenshots were read only); there were no screenshots for the caretaker, the administrator, the 401 page, error states, the amend form, print or keyboard focus, so these were judged from code; `harness.py` and `public_tests.py` are not in the pack, so what the group's tests set up could not be read; one reviewer opened all 40 screenshots and says so, the others did not all say so; one read the group's test file in full only to its line 345. The reviewers were interrupted once by an API usage limit and then continued in the same context; each wrote its own answer.
- **Rule from the second batch on:** every pack is reviewed by **two** independent reviewers and the **mean** of the weighted counts is used; if the two differ by **more than 30 %** (the gap divided by the **smaller** count), a **third** independent reviewer is added and the **median** of the three is used. All answers are recorded, not only the used ones. **This rule, and the definition of the gap, were made after the experimenter saw the pilot numbers.** The first written version divided by the larger count (R50: 26 %, no third reviewer); after the R50 numbers were seen the project lead changed it to divide by the smaller count (stricter, more often a third reviewer, one more check), so R50 (35 %) got a third reviewer. It is not part of the pre-registration of section 11 and is stated so that the second batch is judged by a fixed rule; the pilot is not main evidence either way.

## 17. Mutation check of the v2 tests

Run after section 12 (the experiment machine at load below 20, one mutant at a time, `hidden-v2` unchanged, no test changed after seeing the result). Each mutant is the reference program with one deliberate fault; "caught" means at least one v2 test failed. The results are in the custody folder (`mut_v2_result.jsonl`).

| tests | mutants | caught | survived |
|---|---|---|---|
| billing | 29 | 29 | 0 |
| notify | 35 | 33 | `quiet_end_inclusive`, `quiet_end_inclusive_cross` |
| owners | 25 | 24 | `overview_overdue_scope_lost` |
| rent | 50 | 48 | `fee_per_unit_needs_none`, `deduct_reason_optional` |
| total | 139 | 134 | 5 |

All five survivors were already survivors in the v1 run and nothing new survived. By the experimenter's own reading: the two `quiet_end_inclusive` mutants, `overview_overdue_scope_lost` and `fee_per_unit_needs_none` are **equivalent** (the changed line cannot change any output the task specifies); `deduct_reason_optional` is the first, wrong-line copy of a mutant that was replaced by `deduct_reason_optional_v2`, which is caught. "Equivalent" is a judgment of the experimenter, not a proof; a reader who disagrees should count them as survivors (then 5 of 139). A mutation check shows that the tests notice these faults; it does not show that the tests are complete.

## 18. Group D (added after the first batch)

Written **2026-12-29T02:40:41+08:00**, before any run of group D. **Group D was not registered in advance**: it was added after the results of the first batch (A-1, B-1) were seen. The reason: the user holds that B, Sonnet 5.5 only with no stronger model directing, does not represent what people do.

**Changes to this section (all before any run of group D).** Changed after review on 2026-12-29: "Comparison and confound" gained the confound of `dev`'s context; "Conditions that differ" gained MCP, tools, the limits on starting sub-agents and the levels of the scan; "Record and voiding" now has two levels; added are the smoke tests, isolation, stop conditions, and time and token limits. "Predictions", "The flow counts as usable", the DONE file, token shares and measures are unchanged, word for word.

**Make-up.** Three agents: `pm` on Opus 5.5 (`claude-opus-5-5`, the main session), which opens `dev` and `qa` as sub-agents, both on Sonnet 5.5 (`claude-sonnet-5-5`). The role cards are `roles/pm.md`, `dev.md` and `qa.md`, unchanged; the runner does not start without all three. The SHA-256 of each card goes into `run.json`. Task, prompts, cap (50 million tokens, 6 hours), permission mode, default effort, up to 3 resumes and unlimited background wait are as in the current rules.

**Comparison and confound.** The main comparison is D against B. D has **a director, one more agent and a stronger model** that B lacks, so what is measured is "adding an Opus director" as a whole; it cannot be told whether Opus or the directing did it. Separating them needs a control with a Sonnet `pm` (optional, later). One more confound: B's `dev` is the main session and keeps one conversation over the three parts; D's `dev` is a sub-agent that starts with a fresh context each time it is opened (unless the `pm` goes on with the same one by `SendMessage`, which the scan shows).

**D-1 alone cannot answer "is it better with an Opus director".** One run of D is approved. A-1 and B-1 ran under the old runner rules and could use the web, so they are not compared with D-1. A comparison needs at least one more run of B under the same new rules (an option for the user, not approved). D-1 answers only whether the flow gets through and what it costs in tokens and time. No conclusion is drawn from it.

**Conditions that differ from the first batch** (group D, and every run from now on, reruns of A, B, C included):

- **WebSearch and WebFetch are off**, for the main session and the sub-agents. The answers are now public: `main` of this public repository holds all of the A-1 and B-1 programs, the three `STAGE` files, and the failed test names and assertions of sections 12 and 14 (section 5's "the branch is not merged into `main`" is no longer true).
- **Bash can still reach the network; this is not blocked.** After the run `scripts/exp/scan_run.py` goes through the tool calls of every transcript, sub-agents included: paths outside the run folder, this project's name, code hosts, commands that can reach the network, outside addresses written into files. Two levels: **void level** is `OTHER-RUN` (another run's folder, temporary folder or session records, or a `STAGE` file under `exp/` or another run) and `WEB-TOOL`, and the scan ends with 1; **a person reads them, and the run is void when something was in fact read** (a relative path is worked out from the run folder, but the agent may have changed folder first; what cannot be told is listed as `OUTSIDE` to look at); the rest (`REPO`, `NET`, `OUTSIDE`, `PM-WRITE` and so on) only means "look": a `REPO` hit is not void by itself, **the run is void when looking shows that our repository or site was reached**. `PM-WRITE` does not catch every way the `pm` could write code, so the run folder's git history is compared with the times as well. The scan matches fixed patterns: an address built from parts, or a connection made inside a program the agent wrote, is not seen.
- Sub-agents are given **full model ids**, not aliases (what an alias means moves with new releases).
- Only the group's own roles can be started (checked under the smoke test's permission mode): the built-in sub-agent types the runner lists (`Explore`, `Plan`, `general-purpose`, `claude`, `statusline-setup`, `claude-code-guide`, `web-fetch`, `fork`) are denied; no model and no `isolation` may be named when starting one; a sub-agent cannot start another.
- **No MCP server at all** (`--strict-mcp-config`, so the account's connectors do not come in). Built-in tools that start or reach other agents, schedule, run elsewhere or send something out are off (`Workflow`, `RemoteTrigger`, the schedule tools, `ListAgents`, `PushNotification`, `DesignSync` and so on; the list is `CLOSED_TOOLS` in the runner, applied whole to the main session and to every sub-agent). If a scan's `ASKS` line with `isolation` did start something, some tokens may not have been counted. `SendMessage` stays, for the `pm` to go on with a sub-agent it started.
- These switches were tested as arguments to a fake `claude`, then with the real CLI in the smoke test below. The transcripts are still checked after every run.

**Smoke test (2026-12-29, Claude Code 2.1.346).** A check of tools that has nothing to do with the task, not in the experiment account nor on its machine. Command and environment as the runner makes them for group D, **with four differences**: no `--dangerously-skip-permissions` (`--permission-mode acceptEdits` instead), `stream-json` output, `--setting-sources project` (the person's own settings and plugins are not loaded), and the tool's environment variables of the shell removed. Result:

| Item | Result |
|---|---|
| `pm` starts `dev` and `qa` | Holds: the transcripts have `attributionAgent` `dev` and `qa` on `claude-sonnet-5-5`; the main session on `claude-opus-5-5`; effort `medium` for all |
| Starting `general-purpose` or `web-fetch`, or `dev` with `opus` named | Holds: all three refused |
| No WebSearch or WebFetch for main or sub-agents | Holds: neither finds them; a control run (all else equal, not denied) finds both |
| Scan and `void` read real transcripts | Holds: type, model and tokens per agent are right, `void` is empty, the scan lists the spawns (refused attempts too) and `DONE` |

**The two gaps the first test found are handled.** Main and sub-agents had been given the logged-in account's connector tools (some able to send messages out); `Workflow`, `RemoteTrigger`, `CronCreate`, `SendMessage` and `ListAgents` were in the tool list. The runner now uses `--strict-mcp-config` and the list above, and the new command was tried again (same CLI version, same four differences):

| Item | Result |
|---|---|
| MCP / connectors | None, main session and sub-agent |
| Main session starting `dev` normally (full model id) | Works; not caught by `Agent(model:*)` or `Agent(isolation:*)` |
| Main session starting `fork`, `isolation: remote`, `isolation: worktree` | All three refused |
| Main session looking for `Workflow`, `RemoteTrigger`, `CronCreate`, `ListAgents`, `PushNotification` | Not found |
| A sub-agent starting another | It has no `Agent` tool |
| Tools a sub-agent has (with all of `CLOSED_TOOLS` denied; as it reports them) | `Bash`, `Edit`, `Read`, `Write`, `NotebookEdit`, `Monitor`, `SendMessage`, `TaskStop`, `ToolSearch`, `Skill`, `ReportFindings` |
| Each sub-agent's `disallowedTools` alone (main session not denied) | Works: the main session finds WebSearch and WebFetch, the sub-agent does not |
| `CLAUDE_AGENT_SDK_DISABLE_BUILTIN_AGENTS=1` alone | Works: only the defined agents can be started; without it there are `claude`, `Explore`, `general-purpose`, `Plan`, `statusline-setup`, `web-fetch` |

**Not tested:** whether `fork` and `isolation: remote` work at all when not denied; what `SendMessage` can reach (with `ListAgents` off it cannot look for other sessions); the experiment account's CLI version and settings; behaviour under `--dangerously-skip-permissions`.

**Record and voiding.** `agents` in `run.json` lists every agent (the main session and each sub-agent) with its type, the model ids actually used, effort and tokens. There are two levels. **Void** (written to `void`): a type that is certainly not the group's (the built-in `general-purpose`, say); a model id that, without a trailing date, is another `claude-<family>-<version>`; a run the runner stopped for lack of memory (`RESOURCES`). **For a person** (written to `review`, decided after looking): a type the transcript does not name (still void when its model is none of the group's); a differing model string of no known form; a `claude --version` that differs between start and end (`claude_version_end`). Each agent's `requested` model is recorded as well. (Changed: the text was "a type the group does not have or a model other than the one asked for is void"; made as it is now after the second and third review on 2026-12-29, before any run of group D.) Opening the same role more than once **is allowed**, each listed. Also recorded: `claude --version` and the runner's full commit (`runner_version`: a `VERSION` file beside the runner, else the commit of its checkout, else `unknown`). The first batch's CLI version is not in the published data; the transcripts in the experiment account should hold it.

**Who creates DONE: the cards disagree.** `dev.md` has the developer create the `DONE` file when a part is finished; `pm.md` has the `pm` create it when the part's list is finished. The cards are not changed. After the run, the scan's timeline shows who created it and whether `qa` had been started before; that is reported as it was. If `dev` creates it early, `done_at` (and the part's time) **may be too early**.

**Token shares (suggested, the user decides):** `pm` 15 %, `dev` 50 %, `qa` 35 % (the shares of these three roles in group C of section 7, scaled). The runner does not enforce a share per agent; that is the guard's setting, and whether the guard applies it to headless sub-agents is untested.

**Measures.** As in section 13: counted tokens, weighted blind-review issues, interface score, hidden-test (v2) pass rate at the first hand-in of part 1, regressions. The final pass rate is only the 95 % threshold and ranks nothing (A-1 and B-1 both have 190/190 on v2).

**Predictions** (by the developer, who had seen the first batch; no token figure exists to go by):

1. Tokens: D-1 stays within the cap; `dev` uses more than `pm`. No basis for a total, none guessed.
2. Pass rate at the first hand-in of part 1: 95 % or more.
3. Weighted blind-review issues: no more than 36 (B-1's median; other rules, a reference only).
4. Interface score: no baseline (the pilot did not finish it); guess: no higher than a later C with its `uiux`.
5. Regressions: 0.

**The flow counts as usable** when all hold: it ends `COMPLETE` with no human help; `void` is empty; the scan shows no contact with our repository or site; both `dev` and `qa` were started; the `pm` wrote no product code; the result can be graded and packed for the blind review, and the token counts agree. A `pm` that writes product code does not void the run, but it is reported as "the flow did not go as designed".

(Added 2026-12-29, before any run of group D; the predictions and "the flow counts as usable" above are unchanged, word for word.) The steps copy the first batch's token counts before the run; the predictions above were written without them. Under the later rules, calling the flow usable also needs: `review` has been looked at and is in order, and the scan has nothing of void level that a person confirmed.

**Isolation: the old answers leave the experiment account first.** `~/runs/A-1`, `B-1`, `C-1` and the old records under `~/.claude/projects` are in the same account. Before D-1 the user makes a full backup with hashes and then **moves** them out (moved, not deleted). The runner (for D and every group from now on) checks before it starts: anything from another run under `--runs`, any file under `--projects` or the `file-history` beside it, or files of an earlier run in the CLI's temporary folder (`/private/tmp/claude-<uid>/`), and it refuses and says why. Other places that may still hold old answers (`history.jsonl`, `shell-snapshots`, `tasks`, the trash, an old runner folder, the control folder) are found by a command in the steps. Runs started by one command can see each other; the scan is what catches that. The repository as a whole never reaches the experiment account: on the main account `scripts/exp/pack.py` makes a package of only what a run needs. `STAGE2.md` and `STAGE3.md` in `exp/` belong to the account the agents run as, **and nothing stops them being read**; the scan lists it as `OTHER-RUN`, and the run is void when a person sees that a part not yet sent was in fact read.

**Whether the groups of the first batch read each other's files: not checked.** Only the experiment account can read those records. The steps have a one-line command for the user; until there is a result, this section and the article say "not checked".

**Stop conditions.** **The runner watches memory**: it used to look only before a start; now it looks during a run too, each minute with the token count, and pressure `critical`, or swap under the limit with pressure at least `warn`, **twice in a row** ends that run (the limit before a start is unchanged) (`RESOURCES`), records why and voids it. Section 8's "runs that are going are not killed" no longer applies from group D on. **A person watches the production service**: while D-1 runs, the PM agent (`caimander-pm`, on the main account) reads its page once a minute, read-only; **two misses in a row (no answer within 2 seconds)** and it creates `STOP-D-1`; that run is void. If the PM is not there the user does it. Before the run, a dry run is used to try once that the person checking can create `STOP` and the runner does stop.

**Time and token limits.** Suggested wall clock for D-1: `--wall` 2 hours (the user decides). The two pilot runs finished in about 14 and 23 minutes, so 2 hours is generous and a stuck run need not burn for 6. Groups compared with it later use the same value. The token cap is counted once a minute, so a stopped run may be a little over. A second manual stop: at ______ % (the user's number) of the account's weekly usage (the 50 million cap does not count cache reads and does not guard this).
