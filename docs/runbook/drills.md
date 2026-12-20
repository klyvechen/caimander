# Hub drills

Each drill is done **on the test hub** (its own App, key file, fork, database and record: never on the live one), then written up in the host's own
notes with the date, the role of the person, what happened and what was changed afterwards. This page holds the steps and an **empty** result line
for each; the filled-in results are not committed. **None has been done yet.** The launch checklist (`launch-checklist.md`, F) needs DR1 to DR7 (not named F, which the manual test of `docs/plans/hub-github-manual-test.md` uses).

## DR1. Restore from backup

1. Make a backup on the test hub (`hub-backup.service`); put in the database a test account with a session, a deletion and a block first.
2. **On the restore machine** (not the hub's VM): `python3 -m hub_service.ops restore <backup> <new empty folder> --decrypt-cmd "<command>" --counts <counts file>`.
   **Expect**: the integrity check passes, every table matches the counts file except `sessions` and `oauth_attempts`, which are 0. A second run
   into the same folder gives `scratch_in_use`. Then try a backup someone else made (a database of your own, put on the far side with the add-only
   credential under the newest name): the counts file you made for it matches, so **this step passes it**; step 3 must not.
3. `python3 -m hub_service.ops approvals <restored db> <off-machine copy of the record>`. **Expect**: exit 0 for the real backup; for the made-up
   one, the ids of the submissions that are `approved` or `pr_open` without an approval of their hash in the record, and exit 1.
   Then `( set -a; . <the admin env file>; set +a; python3 -m hub_service.reapply <restored db> <off-machine copy of the record> )` (the key comes from its file,
   never typed on the command line).
   **Expect**: the deleted account is gone again and the block is back; exit 3 only if a deletion line matched nothing (read why).
4. Start the appender, the web process and the admin program, then follow section 7 of the runbook for the worker (record and pull requests read first).
   **Expect**: `GET /api/health` is 200; the worker opens no second pull request for a submission that already has one.
5. Compare the copy's last `seq` and hash with the appender's: `python3 -m hub_service.ops record-verify <folder of batches> --against <the appender's file>`.
6. **Rebuild the record from the far side alone**: `record-verify <folder> --out <new file>` gives a file that `appender.verify` accepts; start a scratch appender on it and add one line (the next `seq` continues). Then stop the shipper for ten minutes (make the target unreachable): the notify message must arrive, and the heartbeat must stop.

Result: ______ (date, role, what was seen, what was changed)

## DR2. Rotate every secret

Rotate, one by one, each secret of section 9 of the runbook (`python3 -m hub_service.ops rotation` prints the list and the steps), and note that after `HUB_ADDRESS_KEY` an open page needs a reload.
After each: the service starts, a sign-in works, a backup runs, a pull request opens. **Also check that `HUB_ID_HASH_KEY` is not in the rotation
list**: `python3 -m hub_service.ops rotation | grep -c ID_HASH` must say 0. Then confirm that the old OAuth secret, the old App key and the old tunnel token no longer work.

Result: ______

## DR3. Revoke the App's key, replace it, compare the pull requests

1. On GitHub revoke the test App's key. **Expect**: the worker's next pull-request job fails closed (the submission stays `approved`, nothing is opened by other means).
2. Make a new key, put it in place, restart the worker. **Expect**: it resumes; each approved submission gets exactly one pull request.
3. List the App's open and recent pull requests (GitHub) and compare each with a line of the **off-machine record** (`GET /admin/approval?hash=...`).
   **Expect**: every pull request has an approval line with a named maintainer. Close any that does not.

Result: ______

## DR4. The bot account taken over

Pretend the bot's credentials leaked: reset them, remove the App's installation and install it again, list the fork's commits and the App's pull
requests, compare with the record, close what does not match and delete its branch. **Expect**: nothing unmatched remains, and the checks of the
launch checklist (C7) still hold.

Result: ______

## DR5. An intake pause

`POST /admin/pause`. **Expect**: a new draft and a submit give `intake_paused` at once; search, sign-in, withdrawing, the queue and the account page work; the submit and "my submissions" pages say so at the top. Then **stop the appender** and pause again: the pause works with no appender, approvals and blocks fail closed. Restart the appender, `POST /admin/resume`.

Result: ______

## DR6. An outage with the app off

Stop the web process. **Expect**: the static site (served elsewhere) still answers; the uptime alert reaches `HUB_NOTIFY` within 10 minutes; stop the whole VM too and **the outside probe** tells the owner (the VM's own alert cannot); the heartbeat of
the backup still arrives (the backup reads the database, not the web process). Start the web process again: sessions that were open before still work.

Result: ______

## DR7. The load test, within the limits

From outside, against the test hub: 100 requests a second to search for a minute (**expect** 200s and the host's load under the agreed bound), then
sign-in starts past 20 in ten minutes from one address (**expect** 429), then a body at 128 KiB and one at 130 KiB (**expect** 4xx, never a crash), then
12 submits at once from one account (**expect** exactly three in, SPEC 16.12). The existing services on the host are watched throughout (A6).

Result: ______
