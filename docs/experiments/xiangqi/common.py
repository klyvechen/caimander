"""The board rules (pyffish), the referee engine and the two command-line models. Needs `pip install pyffish==0.0.91` and a
Fairy-Stockfish binary (README.md); neither is part of this repository."""
import json
import os
import re
import subprocess
import sys
import time

import pyffish as sf

from prompt import SYSTEM

VARIANT = "xiangqi"
START = sf.start_fen(VARIANT)
CLAUDE, GPT = "claude-opus-5-5", "gpt-6.3-astra"
TIMEOUT = 1500
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def shift(move, by):
    """The records count ranks from 0, the rules library from 1."""
    return re.sub(r"([a-i])(\d+)", lambda x: x[1] + str(int(x[2]) + by), move)


def fen_after(moves):
    return sf.get_fen(VARIANT, START, moves)


def legal(moves):
    return sf.legal_moves(VARIANT, START, moves)


def in_check(moves):
    return sf.gives_check(VARIANT, START, moves)


class Engine:
    """Fairy-Stockfish as the games used it: no NNUE, 128 MB of hash."""
    def __init__(self, path):
        self.p = subprocess.Popen([path], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        for c in ("uci", "setoption name UCI_Variant value xiangqi", "setoption name Use NNUE value false", "setoption name Hash value 128"):
            self.say(c)
        self.say("isready")
        self.until("readyok")

    def say(self, command):
        self.p.stdin.write(command + "\n")

    def until(self, word):
        out = []
        for line in self.p.stdout:
            out.append(line)
            if line.startswith(word):
                return out
        raise RuntimeError("the engine ended")

    def look(self, moves, limit="movetime 4000"):
        """(score for the side to move in hundredths of a pawn, best move, depth). A forced mate counts as 30000 less its length."""
        self.say("position startpos" + (" moves " + " ".join(moves) if moves else ""))
        self.say("go " + limit)
        score, depth, out = 0, 0, self.until("bestmove")
        for line in out:
            m = re.search(r"depth (\d+) .*score (cp|mate) (-?\d+)", line)
            if m and "bound" not in line:
                n = int(m[3])
                depth, score = int(m[1]), n if m[2] == "cp" else (30000 - abs(n)) * (1 if n > 0 else -1)
        return score, out[-1].split()[1], depth

    def close(self):
        self.say("quit")
        self.p.wait()


class Blocked(Exception):
    """A safety system stopped the answer and no move came: the game ends there. It is not asked again or reworded."""


class Pause(Exception):
    """A time-out or an error of the service: run the same command again later."""


def answer(said):
    """The last JSON object with a move in what a model said."""
    found = None
    for m in re.finditer(r"\{", said):
        try:
            d, _ = json.JSONDecoder().raw_decode(said[m.start():])
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("move"), str) and isinstance(d.get("explanation", ""), str):
            found = d
    return found


def ask(side, text, folder, tag, effort="high"):
    """One request on the reader's own account. Red is Claude with its tools off, Black is GPT in a read-only sandbox, each in an
    empty folder. Returns (what it said, seconds, output tokens, number of tool uses, number of safety stops it went on from);
    the raw reply is kept in folder/raw."""
    empty, raw = os.path.join(folder, "empty"), os.path.join(folder, "raw")
    os.makedirs(empty, exist_ok=True)
    os.makedirs(raw, exist_ok=True)
    if side == "w":
        args = ["claude", "-p", "--model", CLAUDE, "--effort", effort, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                "--no-session-persistence", "--system-prompt", SYSTEM, "--output-format", "stream-json", "--verbose"]
    else:
        args = ["codex", "exec", "-m", GPT, "-c", "model_reasoning_effort=" + effort, "--skip-git-repo-check", "-s", "read-only", "--json", "-"]
        text = SYSTEM + "\n" + text
    started = time.time()
    try:
        p = subprocess.run(args, input=text, capture_output=True, text=True, cwd=empty, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Pause("no answer within %d seconds" % TIMEOUT)
    with open(os.path.join(raw, "%s-%d.jsonl" % (tag, time.time_ns())), "x", encoding="utf-8") as f:
        f.write(p.stdout)
    said, tokens, tools, bad = "", 0, 0, ""
    stops = None if side == "w" else 0          # Claude says it in its result line; a version that does not: unknown, not 0
    for line in p.stdout.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "result":
            said, tokens = d.get("result") or "", d.get("usage", {}).get("output_tokens", 0)
            if "safety_stops" in d:
                stops = d["safety_stops"] or 0
            if d.get("stop_reason") == "refusal":
                raise Blocked("the answer was stopped by a safety system and there is no move")
            if d.get("is_error"):
                bad = said
        elif d.get("type") == "turn.completed":
            tokens = d["usage"].get("output_tokens", 0)
        elif d.get("type") in ("turn.failed", "error"):
            bad = json.dumps(d, ensure_ascii=False)
        elif d.get("type") == "item.completed":
            if d["item"]["type"] == "agent_message":
                said = d["item"]["text"]
            elif d["item"]["type"] not in ("reasoning", "error"):
                tools += 1
    if bad or not said:
        raise Pause((bad or p.stderr)[:400])
    if stops is None:
        print("note: this version of claude does not report safety_stops; recorded as unknown", file=sys.stderr)
    return said, time.time() - started, tokens, tools, stops


def records():
    """The five games of the two notes, from the article records: {name: [plies]} with each game's moves from the opening."""
    def load(name):
        with open(os.path.join(ROOT, "articles", name, "game.json"), encoding="utf-8") as f:
            return json.load(f)

    second = load("xiangqi-look-ahead")
    extra = {x["key"]: x["plies"] for x in second["extra"]}
    return {"game1": load("xiangqi")["plies"], "game3": second["plies"], "extension": second["plies"] + extra["x"],
            "game4": extra["g4"], "game5": extra["g5"]}
