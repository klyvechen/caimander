# Pilot case: two AI team setups build the same shared-rent electricity app

The first pilot of the team-shape experiment: one Opus 5.5 agent (A) and a Sonnet 5.5 dev and qa pair (B) each built roommeter, a shared-rent electricity app, once, in three parts. One run per setup is a case, not a conclusion. After we relaxed ten hidden assertions, both reached 190 of 190; every change is listed below. The five-role setup (C) was voided this time.

## Question
Does splitting the work across roles buy better software, and what does it cost? This pilot only checks that the method works.

## Task
roommeter, a billing system for shared houses with several owners (electricity, rent, deposits, notifications; HTTP API, web pages, a command line), built from one written brief in three parts. The task text is public: STAGE1.md, STAGE2.md, STAGE3.md.

## Limits of this experiment
- One run per setup: nothing here shows how much a single setup varies from run to run. Read every number as one example.
- B changes the model (Sonnet 5.5; A uses Opus 5.5) and the team size at once, so a difference cannot be put down to either one. A control with an Opus 5.5 dev and qa pair would separate them. Setup B has no agent whose job is to direct, so it does not stand for the common arrangement in which a stronger model directs and cheaper ones do the work. A setup D for that is planned; it has no results yet.
- The hidden tests were relaxed after the results were seen (ten items). The v2 numbers are the ones to read, together with the list of changes; the v1 numbers are shown so that nothing is hidden.
- A and B ran at the same time on one machine, so minutes depend on load. Whether one group read another's files has not been checked. C-1 was voided and C-4 has not run.
- The blind review: reviewers read code and screenshots, never ran the program, saw no screenshots of the caretaker, the administrator, error states, print or keyboard focus, and could not read the groups' own test harness. The same pack reviewed twice gave 38 and 38 for A and 31 and 42 for B.
- Not done in the pilot: tokens (not readable yet), the interface score, a total score. The v2 tests were mutation-checked afterwards: 134 of 139 faults are caught; of the five survivors we judge four equivalent (our judgment) and the fifth is a copy with the wrong line, replaced by another that is caught (method section 17).

Page: https://caimander.com/articles/roommeter/
Other language: https://caimander.com/zh/articles/roommeter/
