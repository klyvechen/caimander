# A calculation: should the "why" live in the code or beside it?

Token arithmetic for three ways to give an AI agent the decisions behind the code. No model was run. With 10 decisions per file, full text in the code adds 83% compared with the code the agent reads; one warning line with a number adds 9%; keeping it fully apart adds 2%, but only if the agent looks it up 30% of the time, as we assumed. Four ways were calculated and three are drawn: the fourth, a tool that sends the decisions just before an edit, is not a place to keep the text but a tool to install, so its numbers are given in the text.

This is a calculation, not an experiment: no model was run; the numbers are worked out from assumptions.

## Question
What does each placement of decision notes (ADRs) cost in tokens? Whether an agent then obeys the note is a separate question, not answered here.

## Task
An imagined coding task of 40 steps: the agent reads 10 files, then edits 3 of them. Each edited file has one decision that matters for the change.

## Limits of this calculation
- This is arithmetic, not an experiment: nothing was run, and each bar is one value worked out from the constants in simulate.py.
- The percentages are compared only with the code the agent reads (each file read in full every time). System prompt, conversation, tool output and the edits themselves are not counted, so real percentages would be lower; the order of the ways stays the same only if (a) what is not counted is the same for every way and (b) the guesses that B searches 30% of the time and C opens the text 85% of the time hold. If B always searches, fully apart is +7.0%, above one line and a number with 3 decisions per file (+4.5%): the ranking rests on that guess.
- How often an agent looks up or follows a note (30%, 85%) is our guess. It needs a real test.
- File size, note length and the number of steps are round numbers. Other projects will get other percentages; change the constants in simulate.py.
- Next. On cost alone, one line and a number is far cheaper than the full text, and by these numbers keeping the decisions fully apart is cheaper still. These numbers compare only the tokens spent; they do not show which way breaks fewer rules. Using one line by default and adding the tool for risky files (payment, login, database) is our judgment, a guess and not a conclusion, not tested yet. The test: a project with 10 traps (code that looks worth optimising but must not change), run several times per placement, counting how many traps are hit.

Page: https://caimander.com/articles/decision-placement/
Other language: https://caimander.com/zh/articles/decision-placement/
