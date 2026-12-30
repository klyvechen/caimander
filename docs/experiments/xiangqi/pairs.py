#!/usr/bin/env python3
"""The paired test: twelve positions of the first game; GPT answers each as usual and in four other ways, Claude only as usual,
twice each (144 requests). Asks ONE question unless --all is given. Shows no scores until every answer is in.

    python3 pairs.py ask                              one question
    python3 pairs.py ask --all                        all 144
    python3 pairs.py score --engine /path/to/stockfish"""
import argparse
import json
import os
import random
import sys

import common as c
from prompt import AHEAD, CHECK, prompt

PLIES = [n for n in range(9, 31) if n % 4 in (1, 2)]          # before moves 9, 10, 13, 14 … 29, 30: both colours, no choice by eye
ARMS = {"b": ("base", "A_ahead", "B_check", "C_xhigh", "D_list"), "w": ("base",)}
NAME = {"r": "車", "n": "馬", "c": "炮", "a": "士", "b": "象", "p": "兵卒", "k": "將帥"}
NODES, CAP, SAME = 3000000, 1000, 20
LIMIT = 0.05 / 4                                              # four ways are compared, so each has to pass this


def game():
    return [c.shift(p["move"], 1) for p in c.records()["game1"]]


def board(fen):
    out = {}
    for i, row in enumerate(fen.split()[0].split("/")):
        x = 0
        for ch in row:
            if ch.isdigit():
                x += int(ch)
            else:
                out["abcdefghi"[x] + str(9 - i)] = ch
                x += 1
    return out


def takes(moves):
    """[(move, piece taken)] for the side to move, by the rules only: no engine, no scores."""
    b = board(c.fen_after(moves))
    return [(m, NAME[b[m[2:]].lower()]) for m in sorted(c.shift(x, -1) for x in c.legal(moves)) if m[2:] in b]


def listed(moves):
    """What a program can list by the rules: my captures, and what each of my moves would leave to be taken."""
    mine = []
    for m, what in takes(moves):
        back = [r for r, _ in takes(moves + [c.shift(m, 1)]) if r[2:] == m[2:]]
        mine.append("%s 吃%s（%s）" % (m, what, "會被吃回" if back else "不會被吃回"))
    safe, risky = [], []
    for m in sorted(c.shift(x, -1) for x in c.legal(moves)):
        lost = sorted({"%s吃%s" % (r, what) for r, what in takes(moves + [c.shift(m, 1)]) if what in "車馬炮"})
        (risky if lost else safe).append(m + ("→" + "、".join(lost) if lost else ""))
    return ("以下是程式依規則列出的事實（不是建議，沒有評分）：\n你現在能吃的子：%s\n走完後，對方下一步吃不到你車馬炮的走法：%s\n走完後，對方下一步能吃到你車馬炮的走法：%s"
            % ("；".join(mine) or "沒有", " ".join(safe) or "沒有", "；".join(risky) or "沒有"))


def text_for(all_moves, n, arm):
    moves = all_moves[:n - 1]
    sentence = {"base": "", "A_ahead": AHEAD, "B_check": CHECK, "C_xhigh": "", "D_list": None}[arm]
    return prompt(c.fen_after(moves), [c.shift(m, -1) for m in moves], c.in_check(moves), "w" if n % 2 else "b",
                  listed(moves) if sentence is None else sentence)


def jobs(round_):
    out = [(n, m, arm) for n in PLIES for m in "wb" for arm in ARMS[m]]
    random.Random(20261230 + round_).shuffle(out)              # a fixed random order for each round
    return out


def ask(folder, everything):
    path = os.path.join(folder, "results.json")
    os.makedirs(folder, exist_ok=True)
    done = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            done = json.load(f)
    have = {(r["ply"], r["model"], r["arm"], r["round"]) for r in done}
    todo = [(round_, n, model, arm) for round_ in (1, 2) for n, model, arm in jobs(round_) if (n, model, arm, round_) not in have]
    all_moves = game()
    print("This asks your own claude and codex accounts: at least %d requests now; one that errs is asked again, at most 3 times."
          % (len(todo) if everything else min(1, len(todo))))
    for round_, n, model, arm in todo if everything else todo[:1]:
        row = {"ply": n, "model": model, "arm": arm, "round": round_, "move": None, "legal": False, "errors": []}
        while True:
            try:
                said, row["seconds"], row["output_tokens"], row["tool_calls"] = c.ask(
                    model, text_for(all_moves, n, arm), folder, "%d-%03d-%s-%s" % (round_, n, model, arm), "xhigh" if arm == "C_xhigh" else "high")
            except c.Blocked:
                row["blocked"] = True                          # not asked again: the pair is left out
                break
            except c.Pause as x:                               # a time-out or a service error: the same question again, counted
                row["errors"].append(str(x)[:200])
                if len(row["errors"]) >= 3:
                    print("PAUSED:", x)
                    return 1
                continue
            found = c.answer(said)
            if found:
                row["move"] = found["move"].strip().lower()
                row["legal"] = c.shift(row["move"], 1) in c.legal(all_moves[:n - 1])
            else:
                row["unreadable"] = said[:200]
            break
        done.append(row)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(done, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)
        print(len(done), "/", len(jobs(1)) * 2, "round", round_, "ply", n, model, arm)
    return 0


def losses(all_moves, wanted, n, engine_path):
    """{(ply, move): how much worse than the engine's first choice}, 0 to CAP; one search per position."""
    def at(moves):
        engine = c.Engine(engine_path)                         # a new process for every search: only then does it repeat
        score = engine.look(moves, "nodes %d" % n)[0]
        engine.close()
        return score

    best, out = {}, {}
    for ply, move in sorted(wanted):
        before = all_moves[:ply - 1]
        if ply not in best:
            best[ply] = at(before)
        after = before + [c.shift(move, 1)]
        out[ply, move] = min(CAP, max(0, best[ply] - (-at(after) if c.legal(after) else 30000)))
    return out


def sign_flip(diffs):
    """Two-sided: how often would a mean at least this far from 0 come up if every difference could as well have the other sign?"""
    size, n = abs(sum(diffs)), len(diffs)
    hits = sum(abs(sum(d if k >> i & 1 else -d for i, d in enumerate(diffs))) >= size - 1e-9 for k in range(2 ** n))
    return round(hits / 2 ** n, 4)


def mean(v):
    return round(sum(v) / len(v), 1) if v else None


def report(rows, loss):
    """GPT in each of the four other ways against GPT as usual, position by position; Claude as usual for reference."""
    cell = {}
    for r in rows:
        if not r.get("blocked") and not r.get("unreadable"):
            cell.setdefault((r["model"], r["arm"], r["ply"]), {})[r["round"]] = loss[r["ply"], r["move"]] if r["legal"] else CAP
    full = {k: v for k, v in cell.items() if len(v) == 2}                           # both rounds, or the position is left out
    out = {}
    for model in "bw":
        for arm in ARMS[model]:
            got = {p: mean(list(full[model, arm, p].values())) for p in PLIES if (model, arm, p) in full}
            base = {p: mean(list(full[model, "base", p].values())) for p in PLIES if (model, "base", p) in full}
            diff = [got[p] - base[p] for p in got if p in base]
            flip = sign_flip(diff) if diff else None
            out["%s %s" % (model, arm)] = {
                "positions": len(diff), "mean_loss": mean(list(got.values())), "mean_change": mean(diff), "p": flip,
                "better": sum(d < -SAME for d in diff), "worse": sum(d > SAME for d in diff), "same": sum(abs(d) <= SAME for d in diff),
                "says": "a difference" if arm != "base" and diff and flip < LIMIT else "no difference to be seen"}
    return out


def score(folder, engine_path):
    with open(os.path.join(folder, "results.json"), encoding="utf-8") as f:
        rows = json.load(f)
    if len(rows) != len(jobs(1)) * 2:
        print("only %d of %d answers: nothing is scored" % (len(rows), len(jobs(1)) * 2))
        return 1
    res = report(rows, losses(game(), {(r["ply"], r["move"]) for r in rows if r["legal"]}, NODES, engine_path))
    with open(os.path.join(folder, "scores.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def main(argv):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("what", choices=["ask", "score"])
    a.add_argument("--all", action="store_true", help="ask every question (144 requests), not just one")
    a.add_argument("--dir", default="pairs")
    a.add_argument("--engine")
    o = a.parse_args(argv)
    if o.what == "score" and not o.engine:
        a.error("score needs --engine")
    return ask(o.dir, o.all) if o.what == "ask" else score(o.dir, o.engine)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
