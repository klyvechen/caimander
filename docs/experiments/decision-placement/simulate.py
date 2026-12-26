"""Where should the "why" of a piece of code live? Token arithmetic for four placements.

A calculation, not an experiment: no model is called. Every constant is an assumption; change them and run again.
**Every percentage is compared with the code the agent reads** (FILES_READ files of CODE tokens, each read in full), not with a whole
context: system prompt, conversation, tool output and the edits are not counted.
Standard library only: python3 simulate.py
"""
FILES_READ, FILES_EDITED = 10, 3
CODE = 3000      # tokens of code in one file
FULL = 250       # tokens of one full decision text
SHORT = 20       # tokens of a one-line warning with a decision number
CALL = 50        # overhead of one lookup or one injection
SEARCH = 400     # extra tokens to find the right record when nothing in the code points to it
TURNS = 40       # steps in the task; everything read stays in context and is sent again on each later step
READ_AT = [i * 2 for i in range(FILES_READ)]
EDIT_AT = [22 + i * 5 for i in range(FILES_EDITED)]
FOLLOW = 0.85    # assumed: how often the agent opens the full text behind a number
LOOK = 0.30      # assumed: how often it searches the records with no pointer in the code


def extra(placement, decisions, follow=FOLLOW, look=LOOK):
    """(tokens per file read, expected tokens per file edited) on top of the code."""
    return {
        "inline": (FULL * decisions, 0),
        "separate": (0, look * (SEARCH + CALL + FULL)),
        "pointer": (SHORT * decisions, follow * (FULL + CALL)),
        "injected": (0, FULL * decisions + CALL),
    }[placement]


def percent(placement, decisions, **kw):
    """(extra context at the end, extra tokens sent over the whole task), in percent of the code read in the same task without
    comments: the context of the FILES_READ files, and those tokens as sent again on each later step."""
    per_read, per_edit = extra(placement, decisions, **kw)
    size = (per_read * FILES_READ + per_edit * FILES_EDITED) / (CODE * FILES_READ)
    base = sum(CODE * (TURNS - t) for t in READ_AT)
    sent = (sum(per_read * (TURNS - t) for t in READ_AT) + sum(per_edit * (TURNS - t) for t in EDIT_AT)) / base
    return round(size * 100, 1), round(sent * 100, 1)


if __name__ == "__main__":
    for n in (3, 10):
        print("%d decisions per file" % n)
        for p in ("inline", "separate", "pointer", "injected"):
            print("  %-9s context +%.1f%%  sent +%.1f%%" % ((p,) + percent(p, n)))
    print("if the agent always looks: separate +%.1f%%, pointer +%.1f%% (10 decisions)"
          % (percent("separate", 10, look=1)[0], percent("pointer", 10, follow=1)[0]))
