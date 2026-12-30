#!/usr/bin/env python3
"""Checks the published games without asking any model.

    python3 rescore.py --rules-only                        every move legal, every position as recorded (needs only pyffish)
    python3 rescore.py --engine /path/to/stockfish         also scores every move again under one fixed condition

The second scores each position with a fixed number of nodes and a new engine process for every search; the result goes to
rescore-mine.json and is compared with rescore.json beside this file, when that is there. The scores in the games' records were
taken during play, four seconds a position: they are kept as the record of that time and are not expected to come out again."""
import argparse
import json
import os
import sys

import common as c

NODES, CAP, BIG = 3000000, 1000, 200
HERE = os.path.dirname(os.path.abspath(__file__))


def check(name, plies):
    """The moves of one game as the rules library writes them; stops at the first that is not legal or does not give the recorded position."""
    moves = []
    for p in plies:
        move = c.shift(p["move"], 1)
        if move not in c.legal(moves):
            raise SystemExit("%s: move %d %s is not legal" % (name, p["n"], p["move"]))
        moves.append(move)
        if c.fen_after(moves) != p["fen"]:
            raise SystemExit("%s: the position after move %d differs from the record" % (name, p["n"]))
    return moves


def stats(rows):
    return {"n": len(rows), "mean_capped": round(sum(min(CAP, r["loss"]) for r in rows) / len(rows), 1),
            "big": [r["n"] for r in rows if r["loss"] >= BIG]} if rows else None


def main(argv):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--engine", help="path of the Fairy-Stockfish binary")
    a.add_argument("--rules-only", action="store_true")
    a.add_argument("--game", action="append", choices=["game1", "game3", "extension", "game4", "game5"], help="only this game (may be given again)")
    a.add_argument("--nodes", type=int, default=NODES)
    o = a.parse_args(argv)
    if not o.rules_only and not o.engine:
        a.error("--engine or --rules-only")
    games = {k: v for k, v in c.records().items() if not o.game or k in o.game}
    checked = {name: check(name, plies) for name, plies in games.items()}
    for name, moves in checked.items():
        print(name, "%d moves, all legal and all positions as recorded" % len(moves))
    if o.rules_only:
        return 0
    memo = {}

    def at(moves):
        key = tuple(moves)
        if key not in memo:
            if c.legal(moves):
                engine = c.Engine(o.engine)          # a new process each time: only then does a search repeat
                memo[key] = engine.look(moves, "nodes %d" % o.nodes)[0]
                engine.close()
            else:
                memo[key] = -30000
        return memo[key]

    out = {"nodes": o.nodes, "games": {}}
    for name, moves in checked.items():
        rows = []
        for i, p in enumerate(games[name]):
            if name == "extension" and p["n"] <= 54:       # the first 54 moves are game three's and are counted there
                continue
            before, after = at(moves[:i]), -at(moves[:i + 1])
            rows.append({"n": p["n"], "side": p["side"], "move": p["move"], "loss": max(0, before - after), "red_score": after if p["side"] == "w" else -after})
        out["games"][name] = {"plies": rows, "stats": {s: {"first30": stats([r for r in rows if r["side"] == s and r["n"] <= 30]),
                                                           "all": stats([r for r in rows if r["side"] == s])} for s in "wb"}}
        print(name, json.dumps(out["games"][name]["stats"]))
        with open("rescore-mine.json", "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    published = os.path.join(HERE, "rescore.json")
    if os.path.exists(published):
        with open(published, encoding="utf-8") as f:
            theirs = json.load(f)
        if theirs["nodes"] != o.nodes:
            print("rescore.json was made with %d nodes: not compared" % theirs["nodes"])
        for name, game in out["games"].items():
            if theirs["nodes"] == o.nodes and name in theirs["games"]:
                was = {r["n"]: r["loss"] for r in theirs["games"][name]["plies"]}
                differ = [r["n"] for r in game["plies"] if was.get(r["n"]) != r["loss"]]
                print(name, "same as rescore.json" if not differ else "differs from rescore.json at moves %s" % differ)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
