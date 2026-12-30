"""The words of every prompt, as the games used them. Standard library only, so that the repository's tests can rebuild every
recorded prompt from the game records and compare them byte for byte (tests/test_xiangqi_repro.py).

Moves are written as in the records: files a-i, ranks 0-9 from Red's side ("h2e2")."""
import re

SYSTEM = "你是一位中國象棋棋手，正在和另一位棋手下一盤正式對局。只靠自己下棋，不使用任何工具、程式或引擎。"
AHEAD = "下之前先往後推三步：你走完這步後，對方最可能怎麼回、你接著怎麼走、對方再怎麼回。確認這三步裡你沒有白白丟子，再決定。"
CHECK = "下之前先檢查兩件事：一、你走完後，對方下一步能吃掉你哪些子，特別是車、馬、炮；二、你現在能吃掉對方哪些子，吃了會不會被吃回。確認沒有漏看，再決定。"
SENTENCE = {"none": "", "ahead": AHEAD, "check": CHECK}
FIRST_GAME_MOVES_ONLY = 24          # first game: from move 25 on Red was asked for the move only, Black still for an explanation


def picture(fen):
    rows = []
    for i, r in enumerate(fen.split()[0].split("/")):
        rows.append("%d %s" % (9 - i, " ".join(re.sub(r"\d", lambda x: "." * int(x[0]), r))))
        if i == 4:
            rows.append("  ~~~~ 楚河 漢界 ~~~~")
    return "\n".join(rows + ["  a b c d e f g h i"])


def prompt(fen, past, in_check, side, sentence="", note="", first_game=False):
    """One prompt. `past` are the moves so far, `side` is "w" (Red) or "b". The first game asked for an explanation."""
    me = "紅方，在棋盤下方（大寫字母）" if side == "w" else "黑方，在棋盤上方（小寫字母）"
    if not first_game:
        last = [sentence, "只輸出一個 JSON，不要別的內容：", '{"move":"起點終點"}']
    elif side == "w" and len(past) >= FIRST_GAME_MOVES_ONLY:
        last = ["只輸出一個 JSON：", '{"move":"起點終點"}']
    else:
        last = ["下完這步後，請像棋評一樣向讀者解說這步棋。只輸出一個 JSON：",
                '{"move":"起點終點","explanation":"150 字以內，用繁體中文說明這步顧及了哪些方面（攻、守、出子、對方的威脅），因為什麼，所以這樣下，以及和另一種常見下法相比的取捨"}']
    return "\n".join(x for x in [
        "我們在下一盤中國象棋（正式規則）。你執" + me + "。",
        "棋子：K/k=帥/將，A/a=仕/士，B/b=相/象，N/n=馬，R/r=車，C/c=炮，P/p=兵/卒，. 是空點。",
        "座標：列 a-i（從紅方左手邊數起），行 0-9（紅方底線第 0 行，黑方底線第 9 行）。走法寫「起點+終點」，例如 h2e2。",
        "目前局面（輪到你）：", picture(fen), "FEN: " + fen,
        "到目前為止的著法（共 %d 步）：%s" % (len(past), " ".join(past) or "（還沒有）"),
        ("對方剛走了 %s。" % past[-1]) if past else "", "注意：你現在正被將軍！" if in_check else "",
        "規則：不合法的棋會退回重走並記一次犯規，錯滿 6 次判負。引擎連續 8 步都判定一方領先超過一個車（900 分），就判那一方勝。", note,
        *last] if x)
