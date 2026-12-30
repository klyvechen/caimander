#!/usr/bin/env python3
"""Plays the game of the research notes, Claude (Red) against GPT (Black). Asks for ONE move unless --moves says more.

    python3 play.py --engine /path/to/stockfish --black ahead                 one move, to see that it works
    python3 play.py --engine /path/to/stockfish --black ahead --moves 200     a whole game

The state is kept in <dir>/game.json and the same command goes on where it stopped. A folder holds one kind of game: with other
prompts, give another --dir."""
import argparse
import json
import os
import sys

import common as c
from prompt import SENTENCE, prompt

FOULS, UNREADABLE, MAX_PLIES = 6, 5, 200


def over(g):
    moves = g["moves"]
    side = "w" if len(moves) % 2 == 0 else "b"
    other = "b" if side == "w" else "w"
    if not c.legal(moves):
        return {"winner": other, "why": "checkmate" if c.in_check(moves) else "stalemate"}
    done, value = c.sf.is_optional_game_end(c.VARIANT, c.START, moves)
    if done:
        return {"winner": None if value == 0 else (side if value > 0 else other), "why": "repetition or move limit"}
    for s in "wb":
        if g["fouls"][s] >= FOULS:
            return {"winner": "b" if s == "w" else "w", "why": "six illegal moves"}
    last = [p["red_score"] for p in g["plies"][-8:]]
    for winner, sign in (("w", 1), ("b", -1)):
        if len(last) == 8 and all(sign * x > 900 for x in last):
            return {"winner": winner, "why": "the engine has one side over 900 ahead for 8 moves in a row"}
    if len(moves) >= MAX_PLIES:
        return {"winner": None, "why": "200 moves"}


def main(argv):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--engine", required=True, help="path of the Fairy-Stockfish binary")
    a.add_argument("--dir", default="game", help="folder for the state and the raw replies (default: game)")
    a.add_argument("--red", choices=sorted(SENTENCE), default="none", help="the sentence added to Red's prompt")
    a.add_argument("--black", choices=sorted(SENTENCE), default="none", help="the sentence added to Black's prompt")
    a.add_argument("--first-game", action="store_true", help="the prompts of the first game (with explanations); --red and --black do not apply")
    a.add_argument("--moves", type=int, default=1, help="how many more moves to play (default: 1)")
    o = a.parse_args(argv)
    os.makedirs(o.dir, exist_ok=True)
    state = os.path.join(o.dir, "game.json")
    # which prompts this game is played with: a game never goes on with other ones
    how = {"first_game": o.first_game, "red": "none" if o.first_game else o.red, "black": "none" if o.first_game else o.black}
    g = {"how": how, "moves": [], "plies": [], "fouls": {"w": 0, "b": 0}, "unreadable": 0, "result": None}
    if os.path.exists(state):
        with open(state, encoding="utf-8") as f:
            g = json.load(f)
        if g.get("how") != how:
            print("%s holds a game played with other prompts: %s\nThis command asks for %s. Give it another folder with --dir."
                  % (o.dir, json.dumps(g.get("how")), json.dumps(how)))
            return 2

    def save():
        with open(state + ".tmp", "w", encoding="utf-8") as f:
            json.dump(g, f, ensure_ascii=False, indent=1)
        os.replace(state + ".tmp", state)

    if g.get("ended"):
        print("this game has ended:", g["ended"])
        return 0
    engine = c.Engine(o.engine)
    print("This asks your own claude and codex accounts, at least one request a move (more when an answer is sent back): up to %d moves now." % o.moves)
    for _ in range(o.moves):
        if g["result"]:
            break
        side, n = "w" if len(g["moves"]) % 2 == 0 else "b", len(g["moves"]) + 1
        moves, past = g["moves"], [c.shift(m, -1) for m in g["moves"]]
        best, best_move, depth = engine.look(moves)
        note, rejected, seconds, tokens, tools = "", [], 0.0, 0, 0
        while True:
            text = prompt(c.fen_after(moves), past, c.in_check(moves), side, SENTENCE[o.red if side == "w" else o.black], note, o.first_game)
            try:
                said, took, used, t, _ = c.ask(side, text, o.dir, "%03d" % n)
            except c.Blocked as x:
                g["ended"] = "move %d: %s" % (n, x)
                save()
                print("ENDED,", g["ended"])
                return 0
            except c.Pause as x:
                print("PAUSED, run the same command again later:", x)
                return 1
            seconds, tokens, tools = seconds + took, tokens + used, tools + t
            found = c.answer(said)
            if found is None:                        # unreadable is no foul
                g["unreadable"] += 1
                save()
                if g["unreadable"] >= UNREADABLE:
                    print("PAUSED: five unreadable answers")
                    return 1
                note = "剛才的回答讀不懂，請只輸出一個 JSON。"
                continue
            move = c.shift(found["move"].strip().lower(), 1)
            if move in c.legal(moves):
                break
            rejected.append(said[:300])
            g["fouls"][side] += 1
            save()
            if g["fouls"][side] >= FOULS:
                g["result"] = over(g)
                save()
                print("RESULT", g["result"])
                return 0
            note = "你剛才走的 %s 不合法，被退回，請重走。" % (c.shift(move, -1) or "（讀不懂的回答）")
            if len(rejected) >= 2:
                note += "這一步所有合法走法：" + " ".join(c.shift(x, -1) for x in c.legal(moves))
        g["moves"].append(move)
        after = -engine.look(g["moves"])[0] if c.legal(g["moves"]) else 30000
        g["plies"].append({"n": n, "side": side, "move": c.shift(move, -1), "explanation": found.get("explanation", ""), "seconds": round(seconds, 1),
                           "output_tokens": tokens, "rejected": rejected, "tool_calls": tools, "engine_best": c.shift(best_move, -1), "depth": depth,
                           "score_best": best, "red_score": after if side == "w" else -after, "fen": c.fen_after(g["moves"])})
        g["result"] = over(g)
        save()
        print(n, side, c.shift(move, -1), "%.0fs" % seconds, "Red %+d" % g["plies"][-1]["red_score"], "tool uses", tools)
    engine.close()
    if g["result"]:
        print("RESULT", g["result"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
