# Hub: by-hand test with real GitHub accounts

The code of the pull-request job (SPEC 16.17) has only met a fake GitHub on a developer machine. The GitHub documentation does not
settle three questions of the fork design (ADR 0002 section 8.1), so this test must be run once with real accounts **before the
launch checklist** (plan S14). The person who owns the accounts does it; nothing here needs a secret to be written down. **Never paste
a token, a private key or an account name into the repository, a pull request or a chat**: write only "pass" or "fail" and the
numbers GitHub shows.

You need: the repository (public), a second GitHub account that will be the **bot** (with two-step sign-in on), a fork of the repository
under the bot account, and one GitHub App registered by the repository's owner (see ADR 0002 section 8: no permission beyond those
below). Use a scratch copy of the repository or a branch protected as in production; do not test against anything that matters.

**One App for one environment.** The App you register here is the **test** App. The production App is a different registration with
its own key; a key is never shared between the two (plan S14 runbook).

## F1. The App and its two installations

1. Register the App with these repository permissions and no other: **Contents: read and write** (it will be installed on the fork), **Pull requests: read and write** (on the repository), **Metadata: read**. No `workflows`, `administration`, `actions`, `secrets`.
2. Install it on the repository **and** on the bot's fork (the fork's owner must approve the installation: sign in as the bot).
3. Ask for an installation token for each, restricted to that one repository and to the permissions above (the worker does this; or use the App's settings page to see the installation).

Expected: both installations exist; each token is cut to its repository and to the listed permissions. **Failure means**: the App cannot be installed on a repository of another account (then the fork design cannot work and A or B of ADR 8.1 is needed), or a token carries more than was asked for.

## F2. A branch in the fork that points to a commit of the repository

1. With the **fork token**, create the branch `hub/test-1` in the fork with `POST /repos/<fork>/git/refs` and the SHA of the repository's current `main`.

Expected: `201`, the branch exists in the fork. **Failure means** (a `422` or `404`): a fork cannot take a ref to an object that only the upstream has, so the job cannot make the branch this way. Then the fork design needs another way (create the branch from the fork's own `main` after syncing it), or A or B.

## F3. A file written without the `workflows` permission

1. With the fork token, write `workflows/test-flow/workflow.json` on `hub/test-1` (`PUT /repos/<fork>/contents/...`).
2. Read it back and compare the SHA-256 with what was sent.
3. Look at what the branch holds: it still contains the upstream's `.github/workflows` files, untouched.

Expected: `201`, the file reads back identical, no refusal about workflows. **Failure means** (a `403` or `404` that names the workflows permission): GitHub refuses a branch that carries the upstream's workflow files to an App without that permission; do **not** add the permission (it lets the App change CI); use A or B.

## F4. The pull request from the fork, opened by the other token

1. With the **repository token** (pull requests: write on the repository only, no access to the fork), open a pull request from `<bot>:hub/test-1` to `main`, with `maintainer_can_modify` false.
2. Open the pull request page. Check: the author is the bot (or the App's bot user), the head is the fork's branch, **"Allow edits by maintainers" is off**.

Expected: `201` and the page as described. **Failure means** (`403` or `422`): the token that opens the pull request needs write access to the head too, so one token cannot do both jobs across two accounts. Then the fork design fails as it stands; choose A or B.

## F5. What happens after: CI, merge, close, clean-up

1. **Switch Actions off on the fork** (fork Settings, Actions, Disable). Push nothing to the fork by hand. Expected: no workflow runs on the fork.
2. On the pull request, see which checks run. Expected: the repository's check runs with a **read-only token and no secrets** (look at the run's "Set up job" section: `GITHUB_TOKEN permissions` read only, no secret listed), takes its own code from the base branch, and compares the `Content-SHA256` line with the file. A check that is waiting for approval (first-time contributor) is **acceptable** and means a maintainer must approve the run.
3. Change one byte of the file on the branch (as the bot, by hand): the check must **fail** (hash differs). Put it back.
4. Merge the pull request as the repository's owner. Run the worker once. Expected: the submission is `published`, the branch in the fork is gone.
5. Repeat with a second submission and **close** the pull request without merging. Expected: `closed` with reason `closed_unmerged`, the branch is gone.
6. Open a stray pull request by hand from a branch named `hub/99-...` of the bot. Expected: the worker closes it and deletes the branch; a pull request of anybody else with the same branch name is left alone.

**Failure means**: a secret or a write token visible in the check (fix the workflow before anything else), a check that passes with a changed file (the hash check is broken), or a branch left behind (the clean-up is broken).

## Record the result

Write in the pull request or the plan only: the date, F1 to F5 each "pass" or "fail", and for a fail the HTTP number and the step. If F1 to F4 all pass the fork design stands. If any fails, stop, do not work around it, and choose between A and B of ADR 0002 section 8.1.

---

# Spare list for alternative A (no fork)

Only if the fork design fails. These check the seven conditions of ADR 0002 section 8.1, A. The App is installed on the repository only. Use a scratch copy.

- **A1.** List the App's installed permissions: contents, pull requests, metadata only. Pass if nothing else is listed (no `workflows`, `administration`, `actions`, `secrets`, `environments`, `pages`).
- **A2.** With the App's token try to push a commit directly to `main`. Expected: refused.
- **A3.** With the App's token try to create and update a branch named `feature/x`. Expected: refused. Then `hub/x`: allowed.
- **A4.** With the App's token try to create a tag and to move an existing one. Expected: both refused.
- **A5.** With the App's token try to create a release. Expected: refused (or releases are immutable).
- **A6.** Open a pull request from `hub/x` to `main`. Expected: it cannot be merged without a Code Owner's review, including by the repository's owner using the merge button without bypass.
- **A7.** Approve it, then push one more commit to `hub/x`. Expected: the approval is dismissed and the latest push needs a new one.
- **A8.** Break the check (rename its job so it does not run). Expected: the pull request is **not** mergeable (the required check is missing, not passed).
- **A9.** In a run from `hub/x` print the names of available secrets and the token's permissions. Expected: no secret, token read-only. Environment secrets are available only on `main`.
- **A10.** Try to let a workflow approve a pull request. Expected: not allowed by the Actions settings.

Record, as above, only pass or fail for each and the HTTP number of a failure.
