"""The "game" kind of article (SPEC section 15.6): a xiangqi game, move by move, from articles/<id>/game.json.
Boards are inline SVG, every move is in the page as text, and site/assets/board.js only steps through the boards.
Standard library only."""
import html
import json
import re

from . import hans
from ..files import read_regular

e = html.escape
START = "rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR"
MOVE = re.compile(r"[a-i][0-9][a-i][0-9]")
FEN = re.compile(r"([rnbakcpRNBAKCP1-9]{1,9}/){9}[rnbakcpRNBAKCP1-9]{1,9}( [wb0-9 -]*)?")
GLYPH = dict(zip("KABNRCPkabnrcp", "帥仕相馬車炮兵將士象馬車炮卒"))
LETTER = dict(zip("KABNRCP", "KAEHRCP"))            # WXF writes N as H and B as E
NUMBER = {"w": "一二三四五六七八九", "b": "１２３４５６７８９"}
OPS = {"+": "進", "-": "退", "=": "平"}

WORDS = {
    "en": dict(red="Red", black="Black", ply="Move {n}", said="What the model wrote (original Chinese)", none="No explanation (moves only from move 25 on)",
               note="Editor's note", sent_back="Sent back as illegal",
               verdict="Engine check", same="Same as the engine's first choice.", close="Close to the engine's first choice.",
               small="A small loss; the engine's first choice was {best}.", big="A big mistake; the engine's first choice was {best}.",
               how="The line marked “Engine check” is a fixed rule applied to the engine's numbers, not a person's or a model's opinion: "
                   "the same move as the engine's first choice; less than {close} hundredths of a pawn worse, close; {close} to under {big}, "
                   "a small loss; {big} or more, a big mistake.",
               this_move="This move", downloads="The full record", dl_json="All data (JSON)", dl_text="Readable record (plain text, Chinese)", size="{kb} KB",
               dl_note="Both files hold every move with its prompt, the model's own words, moves sent back, engine scores, time and tokens, "
                       "the two requests that gave no move, and the rules, models and settings. The prompts were rebuilt afterwards by the program that ran the game; they were not saved at the time. At moves 11, 25, 27 and 31 the tool added a continuation message of its own, which is not among them.", best="Engine's first choice before the move",
               depth="depth {d}", before="with that choice", after="after the move played", score="Red {s:+d}",
               time="{s} s, {t} output tokens", start="Start position", board="Board after move {n}", final="Board after move {n} (last)",
               controls="Step through the game", first="Start", prev="Back", next="Next", last="End", legend="Black is at the top. The two marked points are the last move.",
               all_moves="Every move", stats="Time and output tokens", side="Player", moves="Moves", seconds="Seconds", tokens="Output tokens",
               phase="Moves {a} to {b}", tag="Unfinished game",
               measure="Measure", g1="First game, first {n} moves", g3="This game, first {n} moves", all="This game, all {n} moves",
               m_big="Big mistakes", m_mean="Mean loss", m_taken="Taken at once",
               m_fouls="Illegal moves", of="{k} of {n}", at="(moves {list})", in_game="Game", calls="Requests", t_in="Input tokens",
               t_out="Output tokens", t_think="of which reasoning", game1="First game", game3="This game",
               p_way="Way of asking", p_n="Positions", p_mean="Mean loss", p_change="Against plain", p_better="Better / worse / same",
               p_p="p", p_big="Losses of 200+ (of 24)", p_illegal="Illegal", p_position="Position before", p_positions="Position by position",
               arm_base="Plain", arm_A="A: look three moves ahead", arm_B="B: check the captures", arm_C="C: think harder (xhigh)",
               arm_D="D: given a list by the rules",
               then="(scores taken during play)", then_tables="The same tables with the scores taken during play",
               out_both="Output tokens of each player", per_move="{name}, per move (repeats included)",
               full_rules="The full text, as written before the game (Chinese)", full_next="The full text, as written before the test (Chinese)",
               hashes="Hashes and times", h_set="Written for", h_time="Time", h_file="File", h_sha="sha256"),
    "zh": dict(red="紅", black="黑", ply="第 {n} 步", said="模型寫的解說（原文）", none="無解說（第 25 步起只回走法）",
               note="編註", sent_back="不合法，退回重走",
               verdict="引擎點評", same="和引擎首選一樣。", close="和首選差不多。", small="小虧，首選是 {best}。", big="大失誤，首選是 {best}。",
               how="「引擎點評」是用固定規則比引擎分數得出的，不是人或模型的評論：走法和引擎首選相同＝一樣；比首選差不到 {close}（百分之一兵）＝差不多；"
                   "差 {close} 到未滿 {big}＝小虧；差 {big} 以上＝大失誤。",
               this_move="這一步的解說", downloads="完整紀錄下載", dl_json="全部資料（JSON）", dl_text="好讀版紀錄（純文字）", size="{kb} KB",
               dl_note="兩個檔都有每一步的提示詞、模型解說原文、退回的棋、引擎分數、用時、token，沒有走法的兩次提問，以及規則、模型與設定。提示詞是事後用下棋的同一支程式重建的，不是當場存檔。第 11、25、27、31 步另有工具自動加的接續訊息，不在提示詞裡。", best="走之前引擎的首選", depth="深度 {d}", before="照首選走", after="照實際走完後",
               score="紅 {s:+d}", time="用時 {s} 秒，輸出 {t} token", start="開局", board="第 {n} 步走完的盤面", final="第 {n} 步走完的盤面（最後一步）",
               controls="逐步看棋", first="開頭", prev="上一步", next="下一步", last="最後", legend="黑方在上。兩個標出的點是上一步。",
               all_moves="全部棋步", stats="用時與輸出 token", side="棋手", moves="步數", seconds="秒", tokens="輸出 token",
               phase="第 {a} 到 {b} 步", tag="未下完的棋局",
               measure="項目", g1="第一局前 {n} 步", g3="這局前 {n} 步", all="這局全部 {n} 步",
               m_big="大失誤", m_mean="平均虧分", m_taken="大子被吃", m_fouls="犯規",
               of="{k}／{n} 手", at="（第 {list} 步）", in_game="哪一局", calls="提問次數", t_in="輸入 token", t_out="輸出 token",
               t_think="其中思考", game1="第一局", game3="這局",
               p_way="問法", p_n="題數", p_mean="平均虧分", p_change="比原本", p_better="變好／變差／一樣", p_p="p", p_big="虧 200 以上（24 次中）",
               p_illegal="不合法", p_position="哪一步之前", p_positions="逐題結果", arm_base="原本", arm_A="A：先推三步", arm_B="B：先檢查吃子",
               arm_C="C：想更久（xhigh）", arm_D="D：附上規則清單",
               then="（當時的分數）", then_tables="同一組表，用下棋當時的分數",
               out_both="兩邊的輸出 token", per_move="{name}，平均每手（含退回重問）",
               full_rules="全文（開局前寫定）", full_next="全文（開跑前寫定）", hashes="雜湊與時間", h_set="哪一份", h_time="時間", h_file="檔案", h_sha="sha256"),
}


def grid(fen):
    """{"e2": "C", ...}"""
    out = {}
    for row, text in enumerate(fen.split()[0].split("/")):
        col = 0
        for c in text:
            if c.isdigit():
                col += int(c)
            else:
                out["abcdefghi"[col] + str(9 - row)] = c
                col += 1
    return out


def notation(fen, move, L):
    """A move in the usual notation: 炮二平五, or WXF (C2=5) for "en". `fen` is the position before the move."""
    board = grid(fen)
    piece, a, b = board[move[:2]], move[:2], move[2:]
    side = "w" if piece.isupper() else "b"
    column = lambda point: (9 - "abcdefghi".index(point[0])) if side == "w" else "abcdefghi".index(point[0]) + 1
    forward = (int(b[1]) - int(a[1])) * (1 if side == "w" else -1)
    op = "=" if forward == 0 else "+" if forward > 0 else "-"
    number = column(b) if op == "=" or piece.upper() in "NBA" else abs(forward)
    twins = [p for p, c in board.items() if c == piece and p[0] == a[0] and p != a]
    front = None
    if twins:   # two of a kind on one file: front or rear instead of the file number
        front = (int(a[1]) > int(twins[0][1])) == (side == "w")
    if L == "en":
        letter = LETTER[piece.upper()]
        head = letter + str(column(a)) if front is None else ("+" if front else "-") + letter
        return head + op + str(number)
    digits = NUMBER[side]
    head = GLYPH[piece] + digits[column(a) - 1] if front is None else ("前" if front else "後") + GLYPH[piece]
    return head + OPS[op] + digits[number - 1]


def check(game):
    """True when every field that reaches a page is of the kind the page expects."""
    ok = isinstance(game, dict) and set(game.get("players", {})) == {"w", "b"} and isinstance(game.get("plies"), list)
    ok = ok and 0 < len(game["plies"]) <= 400 and all(isinstance(b, dict) and isinstance(b.get("ply"), int) and isinstance(b.get("category"), str) and isinstance(b.get("safety_stops"), int)
                    and isinstance(b.get("prompt"), str) and isinstance(b.get("outcome"), dict) and isinstance(b["outcome"].get("zh"), str)
                    for b in game.get("blocked", []))
    texts = lambda v: isinstance(v, list) and len(v) > 0 and all(isinstance(x, str) for x in v)
    both = lambda v: isinstance(v, dict) and all(isinstance(v.get(k), str) for k in WORDS)
    texts_ok = lambda v: isinstance(v, list) and len(v) > 0 and all(isinstance(t, str) for t in v)
    tokens_ok = lambda calls: isinstance(calls, list) and all(isinstance(c, list) and len(c) == 4 and all(type(x) is int for x in c) for c in calls)
    if not (isinstance(game, dict) and isinstance(game.get("plies"), list) and all(isinstance(p, dict) for p in game["plies"])):
        return False
    piece = lambda x: (isinstance(x, dict) and isinstance(x.get("plies"), list) and texts_ok(x.get("rules")) and isinstance(x.get("prompt"), str)
                       and isinstance(x.get("title"), str) and x.get("key") in ("x", "g4", "g5") and isinstance(x.get("from_start"), bool)
                       and all(type(x.get(k)) is int for k in ("stopped_at", "safety_stops")) and type(x.get("empty_at", 0)) is int
                       and all(isinstance(p, dict) and p.get("side") in ("w", "b") and type(p.get("n")) is int and texts_ok(p.get("prompts"))
                               and all(MOVE.fullmatch(p.get(k, "")) for k in ("move", "engine_best")) and FEN.fullmatch(p.get("fen", ""))
                               and all(type(p.get(k)) is int for k in ("score_best", "red_score", "output_tokens")) for p in x["plies"]))
    ok = ok and all(piece(x) for x in game.get("extra", []))
    y = game.get("pairs")
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    way = lambda v: (isinstance(v, dict) and isinstance(v.get("against_base"), dict) and isinstance(v.get("by_position"), dict)
                     and all(number(x) for x in v["by_position"].values())
                     and all(number(v.get(k)) for k in ("positions", "mean_loss", "big_losses_200", "illegal", "tokens_mean"))
                     and all(number(v["against_base"].get(k)) for k in ("better", "worse", "same", "mean_change", "p")))
    ok = ok and (y is None or (isinstance(y, dict) and all(isinstance(y.get(k), dict) and y[k] and all(way(v) for v in y[k].values())
                                                          for k in ("all", "without_illegal"))))
    r = game.get("rescore")
    ok = ok and (r is None or (isinstance(r, dict) and type(r.get("nodes")) is int and isinstance(r.get("games"), dict)
                               and {"game1", "game3", "extension", "game4", "game5"} <= set(r["games"])
                               and all(isinstance(g, dict) and all(isinstance(v, list) and len(v) == 2 and all(type(x) is int for x in v)
                                                                   for v in g.values()) for g in r["games"].values())))
    ok = ok and ("download_note" not in game or both(game["download_note"])) and isinstance(game.get("next_rules", ""), str)
    ok = ok and all(tokens_ok(v) for v in game.get("first_game_usage", {}).values()) and all(tokens_ok(p.get("usage", [])) for p in game["plies"])
    ok = ok and all(isinstance(r.get("name"), str) and isinstance(r.get("time"), str)
                    and all(isinstance(f, list) and len(f) == 2 and all(isinstance(x, str) for x in f) for f in r["files"]) for r in game.get("prereg", []))
    ok = ok and all(MOVE.fullmatch(p["move"]) and FEN.fullmatch(p["fen"]) and p["side"] in ("w", "b") for p in game.get("game2", {}).get("plies", []))
    ok = (ok and isinstance(game.get("continuations"), list)
          and all(isinstance(c, dict) and isinstance(c.get("ply"), int) and both(c.get("text")) for c in game["continuations"]))
    ok = (ok and texts(game.get("rules")) and all(isinstance(game.get(k), str) for k in ("system_prompt", "reasoning_effort"))
          and all(both(game.get(k)) for k in ("status", "system_prompt_note", "prompts_note", "timing_note"))
          and isinstance(game.get("engine"), dict) and isinstance(game.get("fouls"), dict)
          and set(game.get("model_ids", {})) == {"w", "b"} and all(isinstance(v, str) for v in game["model_ids"].values()))
    before = START
    for i, p in enumerate(game["plies"] if ok else []):
        ok = (ok and isinstance(p, dict) and p.get("n") == i + 1 and p.get("side") == "wb"[i % 2]
              and all(isinstance(p.get(k), str) and MOVE.fullmatch(p[k]) for k in ("move", "engine_best"))
              and isinstance(p.get("fen"), str) and FEN.fullmatch(p["fen"]) is not None
              and isinstance(p.get("explanation"), str) and isinstance(p.get("seconds"), (int, float))
              and all(isinstance(p.get(k), int) for k in ("output_tokens", "depth", "score_best", "red_score"))
              and isinstance(p.get("rejected"), list) and texts(p.get("prompts"))
              and ("prompts_note" not in p or both(p["prompts_note"])) and isinstance(p.get("safety_stops", 0), int)
              and all(isinstance(r, dict) and isinstance(r.get("move"), str) and isinstance(r.get("explanation"), str) for r in p["rejected"])
              and p["move"][:2] in grid(before) and p["engine_best"][:2] in grid(before))
        before = p.get("fen") if ok else before
    return bool(ok)


def load(path):
    return json.loads(read_regular(path, 512 * 1024).decode("utf-8"))


def _as_written(move, L):
    """A Chinese move name is the record's own wording: the Simplified pages keep it (SPEC section 15.10)."""
    return hans.KEEP + move + hans.END if L == "zh" else move


def values(game, L):
    """The numbers and moves an article's text may name, all from game.json: {plies}, {move22}, {best22}, {depth22},
    {before22}, {after22} (engine scores from Red's side)."""
    out, before = {"plies": len(game["plies"])}, START
    for p in game["plies"]:
        n = p["n"]
        out["move%d" % n] = _as_written(notation(before, p["move"], L), L)
        out["best%d" % n] = _as_written(notation(before, p["engine_best"], L), L)
        out["depth%d" % n] = p["depth"]
        out["before%d" % n] = "%+d" % (p["score_best"] if p["side"] == "w" else -p["score_best"])
        out["after%d" % n] = "%+d" % p["red_score"]
        before = p["fen"]
    before = START
    for p in game.get("game2", {}).get("plies", []):
        out["two%d" % p["n"]] = _as_written(notation(before, p["move"], L), L)
        before = p["fen"]
    if "pairs" in game:
        out.update(pair_values(game))
    for x in game.get("extra", []):                      # play after the game ended: each piece is counted on its own
        before, key = START if x["from_start"] else game["plies"][-1]["fen"], x["key"]
        for p in x["plies"]:
            out["%s_%d" % (key, p["n"])] = _as_written(notation(before, p["move"], L), L)
            before = p["fen"]
        sides = judged(x["plies"], len(x["plies"]), scored_again(game, {"x": "extension", "g4": "game4", "g5": "game5"}[key]))
        for side, row in sides.items():
            out.update({"%s_%s_big" % (key, side): len(row["big"]), "%s_%s_mean" % (key, side): "%.1f" % row["mean"]})
        out.update({"%s_len" % key: len(x["plies"]), "%s_stop" % key: x["stopped_at"], "%s_big" % key: sum(len(r["big"]) for r in sides.values()),
                    "%s_empty" % key: x.get("empty_at", "")})
    if "other" in game:                                  # this game beside another one (game["other"])
        for key, (_, sides) in compared(game).items():
            for side, row in sides.items():
                out.update({"%s_%s_big" % (key, side): len(row["big"]), "%s_%s_mean" % (key, side): "%.1f" % row["mean"],
                            "%s_%s_biglist" % (key, side): _numbers(row["big"], L)})
        both = [out["all_w_big"], out["all_b_big"]]     # the same number on both sides is said once
        out["all_big_each"] = str(both[0]) if both[0] == both[1] else _numbers(both, L)
        for key, row in tokens(game).items():
            out.update({"%s_%s" % (key, name): "{:,}".format(v) for name, v in row.items()})
        for key, (_, sides) in compared(game, live=True).items():     # the figures taken during play, for "then"
            for side, row in sides.items():
                out.update({"then_%s_%s_big" % (key, side): len(row["big"]), "then_%s_%s_mean" % (key, side): "%.1f" % row["mean"]})
        last = game["plies"][-1]
        again = scored_again(game, "game3")
        out["lead"] = "%.1f" % (abs(again[str(last["n"])][1] if again else last["red_score"]) / 100)
        out["then_lead"] = "%.1f" % (abs(last["red_score"]) / 100)
        for n, row in (again or {}).items():
            out["again%s" % n] = row[0]
        out["prompt_min"] = min(len(p["prompts"][0]) for p in game["plies"])
        out["prompt_max"] = max(len(p["prompts"][0]) for p in game["plies"])
    return out


def _numbers(found, L):
    return ("、" if L == "zh" else ", ").join(str(n) for n in found) or "—"


def judged(plies, upto, again=None):
    """The counts set before the game, for each side over the first `upto` moves. A move's loss is the engine's score before it,
    with its own first choice, less the score after it (0 to 1000). "Taken": the opponent's next move really takes a rook,
    horse or cannon and the loss is at least 200; the last move of a record has no next move to look at."""
    out = {}
    for side, sign in (("w", 1), ("b", -1)):
        own = [p for p in plies[:upto] if p["side"] == side]
        loss = {p["n"]: max(0, min(1000, again[str(p["n"])][0] if again else p["score_best"] - sign * p["red_score"])) for p in own}
        taken = [p["n"] for p, after in zip(plies, plies[1:]) if loss.get(p["n"], 0) >= BIG
                 and grid(p["fen"]).get(after["move"][2:], "").upper() in ("R", "N", "C")]
        out[side] = dict(moves=len(own), big=[n for n in loss if loss[n] >= BIG], mean=sum(loss.values()) / max(1, len(own)),
                         taken=taken, fouls=sum(len(p["rejected"]) for p in own))
    return out


def scored_again(game, name, live=False):
    """The second scoring of one game, {"<move number>": [loss, Red's score after]}; None when there is none or the live
    figures are asked for."""
    return None if live or "rescore" not in game else game["rescore"]["games"][name]


def compared(game, live=False):
    """{"g1": (moves, the other game), "g3": (the same number of moves, this game), "all": (all, this game)}. From the second
    scoring when the record has one; `live`: from the scores taken during play."""
    other, own = game["other"]["plies"], game["plies"]
    n = min(30, len(other), len(own))
    first, this = scored_again(game, "game1", live), scored_again(game, "game3", live)
    return {"g1": (n, judged(other, n, first)), "g3": (n, judged(own, n, this)), "all": (len(own), judged(own, len(own), this))}


def tokens(game):
    """The mean tokens of one request to the black player, over the same first moves of the two games."""
    n = compared(game)["g1"][0]
    calls = {"tok1": [c for k, v in game["first_game_usage"].items() if int(k) <= n for c in v],
             "tok3": [c for p in game["plies"][:n] for c in p.get("usage", [])]}
    mean = lambda rows, i: round(sum(c[i] for c in rows) / len(rows))
    return {key: dict(calls=len(rows), input=mean(rows, 0), output=mean(rows, 2), think=mean(rows, 3)) for key, rows in calls.items()}


ARMS = (("base", "base"), ("A", "A_ahead"), ("B", "B_check"), ("C", "C_xhigh"), ("D", "D_list"))     # the paired test's ways of asking


def _arm(game, variant, arm, model="GPT-6.3 Astra"):
    return game["pairs"][variant]["%s %s" % (model, arm)]


def _signed(v):
    return "%+.1f" % v if v else "0.0"


def pair_values(game):
    """{p_A_change}, {p_D_tokens}, {ill_A_change}, {check_over} … from the paired test's scores."""
    out = {}
    for short, arm in ARMS:
        for prefix, variant in (("p", "all"), ("ill", "without_illegal")):
            row = _arm(game, variant, arm)
            out.update({"%s_%s_%s" % (prefix, short, k): v for k, v in (
                ("n", row["positions"]), ("mean", "%.1f" % row["mean_loss"]), ("change", _signed(row["against_base"]["mean_change"])),
                ("p", "%.2f" % row["against_base"]["p"]), ("tokens", "{:,}".format(round(row["tokens_mean"]))),
                ("noise", "%.0f" % row["noise_between_rounds"]["mean"]))})
    claude = _arm(game, "all", "base", "Claude Opus 5.5")
    out.update({"claude_stopped": claude["stopped_no_move"], "claude_continued": claude["stopped_then_continued"],
                "claude_illegal": claude["illegal"], "claude_positions": claude["positions"],
                "check_moves": game["pairs"]["engine_check"]["moves"], "check_over": game["pairs"]["engine_check"]["over_20"]})
    return out


def pairs_table(game, L, variant="all", name=None):
    """Each way of asking against the plain one: the main count, or the one with the illegal answers left out."""
    w = WORDS[L]
    head = [w[k] for k in ("p_way", "p_change", "p_p", "p_mean", "p_n", "p_better", "p_big", "p_illegal", "t_out")]     # a phone shows the first
    rows = []
    for short, arm in ARMS:
        row, against = _arm(game, variant, arm), _arm(game, variant, arm)["against_base"]
        base = arm == "base"
        rows.append([w["arm_" + short], "—" if base else _signed(against["mean_change"]), "—" if base else "%.2f" % against["p"],
                     "%.1f" % row["mean_loss"], row["positions"], "—" if base else "%d／%d／%d" % (against["better"], against["worse"], against["same"]),
                     row["big_losses_200"], row["illegal"], "{:,}".format(round(row["tokens_mean"]))])
    return _table(name or w["p_way"], head, rows, "ways")            # named by its section: the two are told apart


def pairs_positions(game, L):
    """Each position's loss in each way (the mean of its two answers), closed until asked for."""
    w = WORDS[L]
    rows = [[w["ply"].format(n=n)] + ["%g" % _arm(game, "all", arm)["by_position"][str(n)] for _, arm in ARMS]
            for n in sorted(int(p) for p in _arm(game, "all", "base")["by_position"])]
    return '<details class="numbers"><summary>%s</summary>%s</details>' % (
        e(w["p_positions"]), _table(w["p_positions"], [w["p_position"]] + [w["arm_" + s] for s, _ in ARMS], rows))


def output_per_move(game, side):
    """One player's mean output tokens a move, repeated requests included, over the same first moves of the two games."""
    n = compared(game)["g1"][0]
    out = []
    for plies in (game["other"]["plies"], game["plies"]):
        own = [p["output_tokens"] for p in plies[:n] if p["side"] == side]
        out.append(round(sum(own) / len(own)))
    return out


def _table(label, head, rows, kind="", caption=""):
    return ('<div class="tbl" tabindex="0" role="region" aria-label="%s"><table class="data numbers%s">%s<thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
            % (e(label), " " + kind if kind else "", "<caption>%s</caption>" % e(caption) if caption else "", "".join('<th scope="col">%s</th>' % e(x) for x in head),
               "".join('<tr><th scope="row">%s</th>%s</tr>' % (e(r[0]), "".join("<td>%s</td>" % e(str(x)) for x in r[1:])) for r in rows)))


def compare_table(game, L, live=False):
    """One table for each side: the first game, this one over the same moves, and all of this one."""
    w, columns, out = WORDS[L], compared(game, live), []
    head = [w["measure"]] + [w[key].format(n=n) for key, (n, _) in columns.items()]
    for side in "wb":
        rows = []
        for key in ("m_big", "m_mean", "m_taken", "m_fouls"):
            cells = [w[key]]
            for _, sides in columns.values():
                row = sides[side]
                if key == "m_mean":
                    cells.append("%.1f" % row["mean"])
                elif key == "m_fouls":
                    cells.append(row["fouls"])
                else:
                    found = row["big" if key == "m_big" else "taken"]
                    text = w["of"].format(k=len(found), n=row["moves"])
                    cells.append(text + (" " + w["at"].format(list=_numbers(found, L)) if found else ""))
            rows.append(cells)
        name = "%s %s" % (w["red" if side == "w" else "black"], game["players"][side])
        if live:
            name += "　" + w["then"]
        out.append(_table(name, head, rows, "compare", name))
    if live:
        return '<details class="numbers"><summary>%s</summary>%s</details>' % (e(w["then_tables"]), "".join(out))
    if "rescore" in game:
        out.append(compare_table(game, L, live=True))
    return "".join(out)


def token_table(game, L):
    w, rows = WORDS[L], tokens(game)
    both = [[w["per_move"].format(name=game["players"][side])] + ["{:,}".format(x) for x in output_per_move(game, side)] for side in "wb"]
    return _table(w["out_both"], [w["out_both"], w["game1"], w["game3"]], both) + _table(w["t_in"], [w[k] for k in ("in_game", "calls", "t_in", "t_out", "t_think")],
                  [[w[name]] + ["{:,}".format(rows[key][k]) for k in ("calls", "input", "output", "think")]
                   for key, name in (("tok1", "game1"), ("tok3", "game3"))])


def full_text(lines, summary, L):
    """A text shown as it was written (Chinese), closed until asked for; the Simplified page keeps it Traditional."""
    return '<details class="numbers"><summary>%s</summary><blockquote lang="zh-Hant">%s</blockquote></details>' % (
        e(summary), "".join("<p>%s</p>" % e(x) for x in lines if x.strip()))


def hash_table(game, L):
    w = WORDS[L]
    return _table(w["hashes"], [w[k] for k in ("h_set", "h_time", "h_file", "h_sha")],
                  [[r["name"], r["time"], name, digest] for r in game["prereg"] for name, digest in r["files"]])


CLOSE, BIG = 50, 200        # hundredths of a pawn lost against the engine's own first choice


def comment(p, moves, L):
    """The comment on one move. `moves` is values(game, L)."""
    w, n = WORDS[L], p["n"]
    loss = p["score_best"] - (1 if p["side"] == "w" else -1) * p["red_score"]
    key = "same" if p["move"] == p["engine_best"] else "close" if loss < CLOSE else "small" if loss < BIG else "big"
    return w[key].format(best=moves["best%d" % n])


def given_away(game, drop=BIG):
    """The plies after which the engine's first choice for the opponent takes a rook, horse or cannon at once, and the
    mover's score is at least `drop` worse than with the mover's own first choice. The last ply has no next search."""
    out = []
    for p, after in zip(game["plies"], game["plies"][1:]):
        sign = 1 if p["side"] == "w" else -1
        taken = grid(p["fen"]).get(after["engine_best"][2:], "")
        if taken.upper() in ("R", "N", "C") and p["score_best"] - sign * p["red_score"] >= drop:
            out.append(p["n"])
    return out


def stats(game, first_moves_only=25):
    """[(first ply, last ply, {side: (moves, seconds, tokens)})] for the two halves, which had different prompts."""
    out = []
    for a, b in ((1, first_moves_only - 1), (first_moves_only, len(game["plies"]))):
        part = game["plies"][a - 1:b]
        if part:
            sides = {s: [p for p in part if p["side"] == s] for s in "wb"}
            out.append((a, b, {s: (len(v), round(sum(p["seconds"] for p in v), 1), sum(p["output_tokens"] for p in v))
                               for s, v in sides.items()}))
    return out


def _xy(point):
    return 30 + 40 * "abcdefghi".index(point[0]), 40 + 40 * (9 - int(point[1]))


def _lines():
    out = ['<rect class="paper" x="0" y="0" width="380" height="440" rx="8"/>']
    out += ['<line x1="30" y1="%d" x2="350" y2="%d"/>' % (y, y) for y in range(40, 401, 40)]
    for x in range(30, 351, 40):
        spans = [(40, 400)] if x in (30, 350) else [(40, 200), (240, 400)]
        out += ['<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (x, a, x, b) for a, b in spans]
    out += ['<path d="M150 40l80 80m0-80l-80 80M150 320l80 80m0-80l-80 80" fill="none"/>',
            '<text x="110" y="227">楚河</text><text x="270" y="227">漢界</text>']
    for i in range(9):
        out += ['<text class="file" x="%d" y="16">%s</text>' % (30 + 40 * i, NUMBER["b"][i]),
                '<text class="file" x="%d" y="432">%s</text>' % (30 + 40 * i, NUMBER["w"][8 - i])]
    return "".join(out)


def board(fen, move):
    out = ['<svg class="xq" viewBox="0 0 380 440" aria-hidden="true"><use href="#xq-lines"/>']
    out += ['<circle class="last" cx="%d" cy="%d" r="19"/>' % _xy(p) for p in ((move[:2], move[2:]) if move else ())]
    for point, piece in grid(fen).items():
        x, y = _xy(point)
        out.append('<g class="%s"><circle cx="%d" cy="%d" r="16"/><text x="%d" y="%d">%s</text></g>'
                   % ("red" if piece.isupper() else "black", x, y, x, y + 7, GLYPH[piece]))
    return "".join(out) + "</svg>"


def player(game, L):
    w = WORDS[L]
    moves = values(game, L)
    states = [(START, None, w["start"])]
    for p in game["plies"]:
        n = p["n"]
        states.append((p["fen"], p["move"], "%s　%s %s" % (w["ply"].format(n=n), w["red" if p["side"] == "w" else "black"], moves["move%d" % n])))
    frames = "".join('<div class="xq-frame"%s>%s<p>%s</p></div>'
                     % ("" if i == len(states) - 1 else " hidden", board(f, m), e(label))
                     for i, (f, m, label) in enumerate(states))
    buttons = "".join('<button type="button" data-step="%s">%s</button>' % (k, e(w[k])) for k in ("first", "prev", "next", "last"))
    return ('<svg class="xq-defs" width="0" height="0" aria-hidden="true"><defs><g id="xq-lines" class="xq-grid">%s</g></defs></svg>'
            '<div class="xq-player" data-note="%s"><div class="xq-buttons" role="group" aria-label="%s" hidden>%s</div><div aria-live="polite">%s</div>'
            '<p class="src">%s</p></div><p class="src">%s</p>'
            % (_lines(), e(w["this_move"]), e(w["controls"]), buttons, frames, e(w["legend"]), e(w["how"].format(close=CLOSE, big=BIG))))


def move_list(game, L, notes):
    w, moves, out, before = WORDS[L], values(game, L), [], START
    said_something = any(p["explanation"] for p in game["plies"])
    for p in game["plies"]:
        n = p["n"]
        who = "%s %s" % (w["red" if p["side"] == "w" else "black"], game["players"][p["side"]])
        parts = ['<li id="m%d"><h3>%s<span> %s</span> <b>%s</b></h3>' % (n, e(w["ply"].format(n=n)), e(who), e(moves["move%d" % n]))]
        for r in p["rejected"]:
            sent = r["move"]
            if MOVE.fullmatch(sent) and sent[:2] in grid(before):
                sent = notation(before, sent, L)
            parts.append('<p class="src">%s　%s</p>' % (e(w["sent_back"]), e(_as_written(sent, L))))
        if p["explanation"]:
            parts.append('<p class="src">%s</p><blockquote lang="zh-Hant">%s</blockquote>' % (e(w["said"]), e(p["explanation"])))
        elif said_something:                             # a game of moves only says so once, in the text, not under every move
            parts.append('<p class="src">%s</p>' % e(w["none"]))
        parts.append('<p class="eng"><b>%s</b> %s</p>' % (e(w["verdict"]), e(comment(p, moves, L))))
        if str(n) in notes:
            parts.append('<p class="ed"><b>%s</b> %s</p>' % (e(w["note"]), e(notes[str(n)][L].format_map(moves))))
        parts.append("</li>")
        out.append("".join(parts))
        before = p["fen"]
    return '<ol class="plies">%s</ol>' % "".join(out)


def record_text(game, title):
    """The whole game as one plain text file (Chinese, as the game was played)."""
    moves, w = values(game, "zh"), WORDS["zh"]
    out = [title, game["status"]["zh"], game["prompts_note"]["zh"], game["timing_note"]["zh"], "", "## 模型與設定"]
    out += ["%s：%s（%s）" % (w["red" if x == "w" else "black"], game["players"][x], game["model_ids"][x]) for x in "wb"]
    out += ["推理強度：%s" % game["reasoning_effort"], "引擎：" + json.dumps(game["engine"], ensure_ascii=False),
            "", "## 系統提示", game["system_prompt_note"]["zh"], game["system_prompt"], "", "## 規則"]
    out += ["- " + x for x in game["rules"]]
    stops = sorted([(b["ply"], b["safety_stops"]) for b in game["blocked"]] + [(p["n"], p["safety_stops"]) for p in game["plies"] if "safety_stops" in p])
    out += ["", "回應被安全機制中止共 %d 次：%s。" % (sum(n for _, n in stops), "、".join("第 %d 步 %d 次" % x for x in stops))]
    out += ["", "## 回應被中止、沒有走法的%s次提問" % {1: "一", 2: "兩"}.get(len(game["blocked"]), len(game["blocked"]))]
    for b in game["blocked"]:
        out += ["", "### 第 %d 步（工具回報的類別：%s）" % (b["ply"], b["category"]), b["outcome"]["zh"], "", b["prompt"]]
    out += ["", "## 工具自動加的接續訊息（大意；不在提示詞裡）"]
    out += ["- %s：%s" % (w["ply"].format(n=c["ply"]), c["text"]["zh"]) for c in game["continuations"]]
    for p in game["plies"]:
        n = p["n"]
        out += ["", "## %s　%s %s　%s" % (w["ply"].format(n=n), w["red" if p["side"] == "w" else "black"], game["players"][p["side"]], moves["move%d" % n])]
        if "prompts_note" in p:
            out.append(p["prompts_note"]["zh"])
        if "safety_stops" in p:
            out.append("這一步的回應被安全機制中止過 %d 次，走法來自工具自動接續的那次。" % p["safety_stops"])
        out += ["工具另外加了接續訊息：" + c["text"]["zh"] for c in game["continuations"] if c["ply"] == n]
        for i, text in enumerate(p["prompts"]):
            out += ["", "### 提示詞（第 %d 次）" % (i + 1), text]
        for r in p["rejected"]:
            out += ["", "### 退回的棋（不合法）：%s" % r["move"], r["explanation"]]
        if any(x["explanation"] for x in game["plies"]):
            out += ["", "### 解說原文", p["explanation"] or w["none"]]
        out += ["", "### 走完的盤面（大寫紅、小寫黑）"]
        out += [" ".join(re.sub(r"\d", lambda x: "." * int(x[0]), row)) for row in p["fen"].split()[0].split("/")]
        out += ["FEN: " + p["fen"], "", "引擎首選：%s（深度 %d）" % (moves["best%d" % n], p["depth"]),
                "照首選走：紅 %s；照實際走完後：紅 %s" % (moves["before%d" % n], moves["after%d" % n]),
                "%s：%s" % (w["verdict"], comment(p, moves, "zh")), w["time"].format(s=p["seconds"], t=p["output_tokens"])]
    for x in game.get("extra", []):
        fen = START if x["from_start"] else game["plies"][-1]["fen"]
        out += ["", "## %s（另一段，不併入上面的數字）" % x["title"]] + ["- " + line for line in x["rules"]]
        for p in x["plies"]:
            out += ["", "### %s　%s　%s" % (w["ply"].format(n=p["n"]), w["red" if p["side"] == "w" else "black"], notation(fen, p["move"], "zh")),
                    "引擎首選：%s；走完後：紅 %+d" % (notation(fen, p["engine_best"], "zh"), p["red_score"]),
                    w["time"].format(s=p["seconds"], t=p["output_tokens"]), "", p["prompts"][0]]
            fen = p["fen"]
        if "empty_at" in x:
            out += ["", "第 %d 步 Claude 有一次空白回答（不是安全中止），照規則用同一份提示重問。" % x["empty_at"]]
        out += ["", "### 第 %d 步：回應被安全機制中止 %d 次，沒有走法" % (x["stopped_at"], x["safety_stops"]), "", x["prompt"]]
    if "prereg" in game:
        out += ["", "## 雜湊與時間"]
        out += ["%s　%s　%s　%s" % (r["name"], r["time"], name, digest) for r in game["prereg"] for name, digest in r["files"]]
    if "next_rules" in game:
        out += ["", "## 接下來的配對測試規則", game["next_rules"]]
    return hans.strip("\n".join(out) + "\n")


def download_links(files, L, base, note=None):
    """`files` is {"game.json": text, "record.txt": text}; `base` is the folder that holds them, as a relative address."""
    w = WORDS[L]
    items = "".join('<li><a class="btn" href="%s%s" download>%s</a> <span class="src">%s</span></li>'
                    % (e(base), name, e(w[key]), e(w["size"].format(kb=round(len(files[name].encode("utf-8")) / 1024))))
                    for name, key in (("game.json", "dl_json"), ("record.txt", "dl_text")))
    return '<h3>%s</h3><ul class="downloads">%s</ul><p>%s</p>' % (e(w["downloads"]), items, e(note or w["dl_note"]))


def stats_table(game, L):
    w = WORDS[L]
    rows = "".join('<tr><th scope="row">%s · %s</th><td>%d</td><td>%s</td><td>%d</td></tr>'
                   % (e(w["phase"].format(a=a, b=b)), e(game["players"][s]), *sides[s])
                   for a, b, sides in stats(game) for s in "wb")
    head = "".join('<th scope="col">%s</th>' % e(w[k]) for k in ("side", "moves", "seconds", "tokens"))
    return ('<div class="tbl" tabindex="0" role="region" aria-label="%s"><table class="data numbers"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
            % (e(w["stats"]), head, rows))


def example(game, L, n):
    """The position after move n, for an example in the text."""
    p = game["plies"][n - 1]
    label = WORDS[L]["board"].format(n=n)
    return '<figure class="xq-example">%s<figcaption>%s</figcaption></figure>' % (board(p["fen"], p["move"]), e(label))
