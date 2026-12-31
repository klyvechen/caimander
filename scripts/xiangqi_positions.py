#!/usr/bin/env python3
"""Writes tests/data/xiangqi-positions.txt: positions with their legal moves as an established library gives them, to hold
site/assets/xiangqi.js against (tests/test_xiangqi_play.py). Run on a developer's machine only: it needs pyffish (GPL-3),
which is not part of this project and is not installed in CI.

    python3 -m venv v && v/bin/pip install pyffish==0.0.91 && v/bin/python scripts/xiangqi_positions.py

The positions: every board in the records of the published games, then random games from the start, then small random
positions kept only when the side to move has no move, since games seldom reach those (both with a fixed seed). The first
lines name the library and count each kind. Then one line each: <board> <w|b>|<legal moves, sorted, run together>|<1 when the side to move is in check>"""
import glob
import json
import os
import random
import re

import pyffish as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = "xiangqi"
START = sf.start_fen(V)
RANDOM_POSITIONS = 2000
EACH_END = 100          # positions with no legal move: this many checkmates and this many stalemates


def squares(files, ranks):
    return [(f, r) for f in files for r in ranks]


# where each kind of piece can ever stand, seen from red's side
HOMES = {"K": squares(range(3, 6), range(3)), "A": [(3, 0), (5, 0), (4, 1), (3, 2), (5, 2)],
         "B": [(2, 0), (6, 0), (0, 2), (4, 2), (8, 2), (2, 4), (6, 4)], "N": squares(range(9), range(10)),
         "R": squares(range(9), range(10)), "C": squares(range(9), range(10)),
         "P": squares(range(0, 9, 2), range(3, 5)) + squares(range(9), range(5, 10))}


def small_position(rng):
    """A board with both kings and a few other pieces, or None when it could not come up in a game."""
    board = {}
    # one side has little but its king: that is where no move is left
    pieces = ["K", "k"] + [rng.choice("RRNCPPP") for _ in range(rng.randrange(1, 5))] + [rng.choice("aabbp") for _ in range(rng.randrange(3))]
    if rng.random() < 0.5:
        pieces = [p.swapcase() for p in pieces]
    if any(pieces.count(p) > {"K": 1, "P": 5}.get(p.upper(), 2) for p in set(pieces)):
        return None
    for p in pieces:
        f, r = rng.choice(HOMES[p.upper()])
        at = (f, r) if p.isupper() else (f, 9 - r)
        if at in board:
            return None
        board[at] = p
    rows = []
    for r in range(9, -1, -1):
        row = "".join(board.get((f, r), "1") for f in range(9))
        row = re.sub("1+", lambda m: str(len(m[0])), row)
        rows.append(row)
    lone = min("wb", key=lambda c: sum(p.isupper() == (c == "w") for p in pieces))
    side = lone if rng.random() < 0.9 else rng.choice("wb")
    # the side that just moved must not stand in check, nor the two kings face each other
    if sf.gives_check(V, "%s %s - - 0 1" % ("/".join(rows), "b" if side == "w" else "w"), []):
        return None
    (kf, kr), = [at for at, p in board.items() if p == "K"]
    (of, orank), = [at for at, p in board.items() if p == "k"]
    if kf == of and not any((kf, r) in board for r in range(kr + 1, orank)):
        return None
    return "%s %s - - 0 1" % ("/".join(rows), side)


def shift(move, by):
    """The library counts rows from 1, the site from 0."""
    a = 1 + next(i for i, c in enumerate(move[1:]) if not c.isdigit())
    return move[0] + str(int(move[1:a]) + by) + move[a] + str(int(move[a + 1:]) + by)


def line(fen, done=()):
    fen = sf.get_fen(V, fen, list(done))
    board, side = fen.split()[:2]
    moves = "".join(sorted(shift(m, -1) for m in sf.legal_moves(V, fen, [])))
    return "%s %s|%s|%d" % (board, side, moves, sf.gives_check(V, fen, []))


def records(value):
    """Every "fen" in a game record."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "fen" and isinstance(v, str):
                yield v
            else:
                yield from records(v)
    elif isinstance(value, list):
        for v in value:
            yield from records(v)


def main():
    seen = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "articles", "*", "game.json"))):
        with open(path, encoding="utf-8") as f:
            for fen in records(json.load(f)):
                parts = fen.split()
                if len(parts) > 1 and sf.validate_fen(fen if len(parts) == 6 else " ".join(parts[:2] + ["-", "-", "0", "1"]), V) == 1:
                    full = " ".join(parts[:2] + ["-", "-", "0", "1"])
                    seen.setdefault(" ".join(parts[:2]), line(full))
    recorded = len(seen)
    rng = random.Random(20261231)
    while len(seen) < recorded + RANDOM_POSITIONS:
        done = []
        for _ in range(rng.randrange(20, 200)):
            moves = sf.legal_moves(V, START, done)
            if not moves:
                break
            # take what can be taken more often than chance would: it reaches the endgames where the rules differ
            captures = [m for m in moves if sf.is_capture(V, START, done, m)]
            done.append(rng.choice(captures if captures and rng.random() < 0.4 else moves))
            if len(seen) < recorded + RANDOM_POSITIONS and rng.random() < 0.3:
                found = line(START, done)
                seen.setdefault(found.split("|")[0], found)
    ends = {"1": 0, "0": 0}          # checkmates, stalemates
    while min(ends.values()) < EACH_END:
        fen = small_position(rng)
        if fen is None or " ".join(fen.split()[:2]) in seen or sf.legal_moves(V, fen, []):
            continue
        found = line(fen)
        check = found[-1]
        if ends[check] < EACH_END:
            ends[check] += 1
            seen[found.split("|")[0]] = found
    kinds = [x.split("|") for x in seen.values()]
    head = ["# pyffish %s (not part of this project), written by scripts/xiangqi_positions.py" % ".".join(map(str, sf.version())),
            "# %d positions: %d from the published games, %d from random games, %d small ones with no move"
            % (len(seen), recorded, RANDOM_POSITIONS, 2 * EACH_END),
            "# in check: %d; checkmate: %d; stalemate: %d" % (sum(c == "1" for _, _, c in kinds),
                                                          sum(not m and c == "1" for _, m, c in kinds),
                                                          sum(not m and c == "0" for _, m, c in kinds))]
    os.makedirs(os.path.join(ROOT, "tests", "data"), exist_ok=True)
    with open(os.path.join(ROOT, "tests", "data", "xiangqi-positions.txt"), "w", encoding="ascii", newline="\n") as f:
        f.write("".join(x + "\n" for x in head + list(seen.values())))
    print("\n".join(head))


if __name__ == "__main__":
    main()
