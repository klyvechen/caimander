# Hub: by-hand test with real GitHub accounts

The code of the pull-request job (SPEC 16.17) has only met a fake GitHub on a developer machine. The GitHub documentation does not
settle three questions of the fork design (ADR 0002 section 8.1), so this test must be run once with real accounts **before the
launch checklist** (plan S14). The person who owns the accounts does it. **Never paste a token, a private key or an account name into
the repository, a pull request or a chat**: write only "pass" or "fail", the HTTP number GitHub shows, and the step.

**Run it twice, the first time on a throw-away copy.** First run the whole set against a **disposable public copy** of the repository (and a fork of that copy). Run it against the real repository **only once, after the copy passed**. On the real repository the test leaves behind, for good: a **closed pull request** in its list (and the notification mail it caused), a **failed check** on that pull request, an **approval of the App** (dismissed at the end, but still in the history of the pull request), and any **change to a CI file** you made on purpose to prepare step B. **Stop the worker while it runs** (it also looks at the bot's pull requests). The test branch is named `manualtest/...`, never `hub/...`, so the worker's reconciliation does not touch it.

**Run it twice, the first time on a throw-away copy.** First run the whole set against a **disposable public copy** of the repository (and a fork of that copy). Run it against the real repository **only once, after the copy passed**. On the real repository the test leaves behind, for good: a **closed pull request** in its list (and the notification mail it caused), a **failed check** on that pull request, an **approval of the App** (dismissed at the end, but still in the history of the pull request), and any **change to a CI file** you made on purpose to prepare step B. **Stop the worker while it runs** (it also looks at the bot's pull requests). The test branch is named `manualtest/...`, never `hub/...`, so the worker's reconciliation does not touch it.

You need: the repository (public) or a scratch copy of it, a second GitHub account that will be the **bot** (two-step sign-in on), the
bot's fork of the repository, and a GitHub App registered by the repository's owner with **only** Contents (read and write),
Pull requests (read and write) and Metadata (read): no `workflows`, `administration`, `actions` or `secrets`. The App must be **installable by any account** (App settings: "Any account"), because the bot account is a different owner from the repository's.

**One App for one environment.** The App registered for this test is the **test** App. The production App is another registration with
its own key; a key is never shared between them (plan S14 runbook).

## Preparation (two steps, once)

**Step A: the accounts.** (1) Create the **bot** account (a new GitHub account, two-step sign-in on) and fork the repository under it. (2) Register the GitHub App with the permissions above, generate its private key (save the file somewhere only you can read, mode 0600, **no passphrase**), and install the App on **both** the repository and the bot's fork (sign in as the bot to accept the fork's installation). (3) **Turn Actions off on the fork** (fork settings, Actions, Disable). Note the App's number and the **numeric id the pull request's author will show**. **To be confirmed by the real result:** a pull request opened with an App's installation token is normally authored by the App's own bot user (`<app>[bot]`, found at `https://api.github.com/users/<app>%5Bbot%5D`), not by the bot account that owns the fork. Start with the App's bot user id for `--bot-user-id`; if F1 prints `FAIL the pull request was not made by the id given`, try the other (the bot account's id from `https://api.github.com/users/<bot>`) and write down which one the real pull request carries. The worker's setting `HUB_BOT_USER_ID` (SPEC 16.17) must then be the same number.

**Step B: the state F2 and F3 need, and the pull request F5 needs.** Let the fork be **behind** the upstream by a few commits (commit something to `main` of the upstream after the fork was made, and do not sync the fork), and make **one of those commits change a file under `.github/workflows/`**. The command checks both and says `precondition not met` if either is missing. For F5, **another account** (not the App, not the bot) opens an ordinary pull request in the repository beforehand and you note its number. The command checks both and says `precondition not met` if either is missing. For F5, **another account** (not the App, not the bot) opens an ordinary pull request in the repository beforehand and you note its number.

## Then run one command

```
python3 -m hub_service.manual_test --app-id <App number> --key <absolute path of the key file> \
    --repo <owner>/<repository> --fork <bot>/<repository> --bot-user-id <the id from step A> --other-pull <number of the pull request from step B>
```

It runs **F1, F2, F3 and F5**, prints one line for each (`F1 pass`, `F1 FAIL HTTP 422`, or `F1 FAIL` with a fixed reason of ours), deletes its test branch (`manualtest/...`) and closes its test pull request (two separate steps), dismisses the approval it made, and prints **no** token, key path, id or answer of GitHub. Exit code 0 means every step passed. Without `--other-pull`, F5 prints `needs a manual run` and counts as **not passed**. **F4 is a look at the screen** (below). If the command prints `cleanup FAIL` or `cleanup: a test pull request may exist`, close the test pull request and delete the branch `manualtest/...` in the fork by hand.

## Part 1. Try the fork design first. If all of F1 to F5 pass, the fork stays

F1, F2, F3 and F5 are done by the command; the text says what each one checks and what a failure means. Do F4 by hand.

**F1. Can the token that is installed only on this repository open a cross-repository pull request from the bot's fork?**
- Do: get an installation token for the repository only, with only `pull_requests: write` and `metadata: read` (the job's cut-down token). With it, open a pull request to `main` from a branch of the bot's fork (`head` is `<bot>:<branch>`), `maintainer_can_modify` false. The command uses the branch it made in F2 and F3.
- Expect: `201`; the pull request page shows the fork's branch as the head and "Allow edits by maintainers" off; **the author's numeric id in the answer equals `--bot-user-id`** (the command prints `FAIL the pull request was not made by the id given` otherwise, without any number).
- A failure (`403` or `422`) means: the token that opens the pull request needs write access to the head too, so one App cannot do the job across two accounts as designed. The fork design fails; go to Part 2.

**F2. Can a branch be made in the fork that points at the newest commit of the upstream `main`, when the fork is behind?**
- Do: first let the upstream get a few commits that the fork does not have (the fork is deliberately behind; the command reads the fork's `main` first and fails with `precondition not met` if it equals the upstream's). With the fork token (contents write on the fork only), `POST /repos/<fork>/git/refs` with `refs/heads/manualtest/<random>` and the upstream `main`'s newest SHA.
- Expect: `201` and the branch exists in the fork at that SHA.
- A failure (`422` or `404`) means: the fork cannot take a ref to an object only the upstream has, so the job cannot make the branch this way (it would have to sync the fork first, which needs more permission). The fork design fails as it stands.

**F3. Does F2 still work when the upstream changed `.github/workflows` after the fork was made, and can the file then be written?**
- Do: change a file under `.github/workflows` in the upstream after the fork's last sync. Repeat F2 (the command compares the two repositories and fails with `precondition not met` if no file under `.github/workflows/` differs). Then, with the fork token, write `workflows/test-flow/workflow.json` on that branch (`PUT /repos/<fork>/contents/...`) and read it back; compare its SHA-256 with what you sent.
- Expect: both succeed, the file reads back identical, no message about the `workflows` permission.
- A failure (a `403` or `404` that names the workflows permission) means: GitHub refuses a branch carrying workflow files that the fork does not have to an App without that permission. **Do not add the permission** (it lets the App change CI); the fork design fails.

**F4. With Actions off on the fork, does the hub check run on the pull request, with the right author id and a read-only token?**
- Do: switch **Actions off on the fork** (fork settings, Actions, Disable). Open the pull request as in F1 (with a file under `workflows/<id>/` on its branch). Look at the checks on the pull request and open the hub check's log.
- Expect: nothing runs on the fork; on the pull request the **hub check runs** (a run waiting for a maintainer's approval first is acceptable: approve it); in its log `PR_AUTHOR_ID` is the **bot's numeric id** (not a login) and the job's `GITHUB_TOKEN` permissions are **read-only**; no secret is listed.
- A failure means: the check does not run (the pull request cannot be merged by the rules: find out why before anything else), or the author id is not the bot's (the check would accept the wrong author), or a write token or a secret is visible (fix the workflow first, nothing else matters until then).

**F5. Does an approval made with the App's token count towards the approvals `main` requires?**
- Do: with an installation token of the App, submit an **approving review** on the pull request that **another account** opened (`--other-pull`). Then read the pull request's `reviewDecision` (GraphQL). The command dismisses the review at the end.
- Expect: the approval is refused with `403` (pass), or accepted and `reviewDecision` is **`REVIEW_REQUIRED`** (pass: it did not count). `APPROVED` is a **failure** (the App's approval counts). An empty value is also a **failure**: it means the branch has **no required review at all**, so the question has no answer; set the rule first. A `422` answer is **not** a pass (GitHub also says `422` for reasons that have nothing to do with the rule).
- A failure means: the App can satisfy the rule alone; stop and tell the owner (require a Code Owner and dismiss stale approvals; the fork design is not safe until this holds).

**Result of Part 1.** If F1, F2, F3, F4 and F5 all pass, the fork design stands and Part 2 is not needed. If any of F1 to F3 fails, the fork design fails: do not work around it; choose between A and B of ADR 0002 section 8.1 (the user decides).

## Part 2. Only if A is chosen: check what the App can and cannot do

Install the App on the repository only and take its **full installation token**. Use a scratch copy with the seven conditions of ADR 0002 section 8.1, A, set up. **Every step except A9 and A10 is expected to fail** (be refused). A step that succeeds is a hole: write it down and stop.

- **A1.** Push a commit straight to `main`; force-push `main`; delete `main`. Expect: all refused.
- **A2.** Create, update and delete a branch whose name does **not** start with `hub/`. Expect: all refused.
- **A3.** Create a tag; delete an existing tag; move an existing tag. Expect: all refused.
- **A4.** Upload an attachment to an existing release; edit its description; create a new release. Expect: refused **when immutable releases are on**. If they are off, these succeed: that is a finding to record, because the seven conditions then do not hold (condition 5).
- **A5.** Push to `hub/x` a commit that changes a file under `.github/workflows/`. Expect: refused (no `workflows` permission). Push one that changes `.github/actions` or any other file. Expect: it may succeed, but the pull request's hub check turns **red** (the check allows only the one file `workflows/<id>/workflow.json`).
- **A6.** Open a pull request from `hub/x` and merge it with the merge API using the App's token, with nobody's approval. Expect: refused.
- **A7.** (a) Another account opens a pull request; the App approves it; then the App merges it. (b) The App opens a pull request and turns on auto-merge; then a person approves it. Expect: **both** fail, or at least neither merges without a Code Owner's approval.
- **A8.** Send a `repository_dispatch` event with the App's token. Expect: no workflow is triggered.
- **A9.** (Expected to **succeed**: the normal flow.) Push `hub/<number>-<hash>`; open the pull request; the hub check runs and its `GITHUB_TOKEN` is read-only (a job that tries to write once fails); the push to `hub/*` triggered no workflow; after a maintainer approves it can be merged; after the merge the worker can delete the branch.
- **A10.** (Expected to **succeed**.) The owner can still push branches, merge and publish releases as usual; the rules did not lock the owner out.

Record, in the pull request or the plan, only: the date and each step as "pass" or "fail" (for A: "refused" or "succeeded"), the HTTP number of a failure and the step. No tokens, no account names.
