# Final trees of the pilot runs

`A-1` and `B-1` are the code of the two pilot runs of experiment 0001 as they stood at the first commit that holds `DONE3` (end of part 3), taken with `git archive`: no history, no author, no commit message. Removed: agent instruction files, work lists, role files, the task text copies (`STAGE*.md`), the public tests and their `harness.py` (the task text and tests are in the folder above), the `DONE` files, databases. The hidden tests are not published; only their SHA-256 values are (`../SHA256SUMS`).

Run it: `python3 roommeter.py --port 8080 --db roommeter.db --admin <name>:<password>`.
