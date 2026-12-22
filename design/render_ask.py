"""Render the board-ask design (design/ask.md) on the real board and project page, with made-up data, both languages.

    python3 design/render_ask.py [outdir]     (default: <temp dir>/caimander-ask-render)

board.py does not know `ask` yet, so this script renders the real pages and puts the answer area (ASK below, the
reference markup for dev) into each waiting card, then adds design/ask.css. It also writes the four refusal pages.
Nothing is read from this machine. Open the files at 1440 and 390 px wide.
"""
import html
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from caimander import board, collect, i18n  # noqa: E402
from caimander.sources.base import AgentSnapshot  # noqa: E402

NOW = datetime(2026, 12, 22, 10, 40, tzinfo=timezone(timedelta(hours=8)))

# The words, ready for i18n.py: zh-Hant first, en second.
COPY = {
    "ask.pick": ("選一個回答", "Choose an answer"),
    "ask.other": ("其他（自己打字）", "Other (type it)"),
    "ask.yours": ("你的回答", "Your answer"),
    "ask.limit": ("最多 {max} 字", "Up to {max} characters"),
    "ask.send": ("送出回答", "Send answer"),
    "ask.goes": ("答案會直接送給 {who}，只收第一次。", "Your answer goes straight to {who}. Only the first one counts."),
    "ask.open": ("可在這裡回答", "Answer here"),
    "ask.twice_tag": ("要再確認", "Second yes"),
    "ask.twice": ("這是{kind}的事：送出後，{who} 還會用 PIN、語音或聊天再問你一次，你確認了才動手。",
                  "This is about {kind}: after you send it, {who} asks you once more by PIN, voice or chat, and waits for your yes."),
    "kind.spend": ("花錢", "spending money"), "kind.deploy": ("部署", "a deploy"),
    "kind.publish": ("公開發布", "publishing"), "kind.delete": ("刪除", "deleting"),
    "kind.settings": ("改設定", "changing settings"), "kind.keys": ("金鑰", "keys"),
    "ask.done": ("已回答，等 {who} 處理", "Answered; {who} is on it"),
    "ask.chose": ("你選了 <q>{label}</q>{sep}{time}", "You chose <q>{label}</q>{sep}{time}"),
    "ask.wrote": ("你寫了 <q>{text}</q>{sep}{time}", "You wrote <q>{text}</q>{sep}{time}"),
    "ask.done_twice": ("{who} 還會再問你一次才動手。", "{who} will still ask you once more before acting."),
    "ask.lost": ("已存，未通知", "Saved, not delivered"),
    "ask.lost_how": ("答案存好了，但沒送到 {who}。到它的視窗貼上這一行：",
                     "Your answer is saved, but it did not reach {who}. Paste this line in its window:"),
    "ask.lost_line": ("〔caimander 看板・使用者回答〕 card={id}", "[caimander board: user answer] card={id}"),
    "ask.err_empty": ("還沒寫回答。", "Write an answer first."),
    "ask.err_long": ("現在 {n} 字，上限 {max} 字，請刪短一點。", "That is {n} characters; the limit is {max}. Shorten it."),
    "ask.err_option": ("這個選項已經不在了，重新整理看板再選。", "That option is gone. Reload the board and choose again."),
    "ask.back": ("回到 {project}", "Back to {project}"),
    "ask.403_h": ("這頁已經過期，答案沒有送出", "This page has expired; nothing was sent"),
    "ask.403": ("看板重新啟動過，或這頁開了太久。重新整理看板，再回答一次。",
                "The board restarted, or this page was open too long. Reload the board and answer again."),
    "ask.409_h": ("這張卡已經回答過了", "This card is already answered"),
    "ask.409": ("看板只收第一次的回答：{time} 你選了「{label}」。要改，直接跟 {who} 說。",
                "The board keeps only the first answer: at {time} you chose “{label}”. To change it, tell {who} directly."),
    "ask.410_h": ("這張卡已經不用你拍板", "This card no longer needs you"),
    "ask.410": ("{who} 已經改了這張卡，答案沒有送出。回看板看最新的狀態。",
                "{who} has changed this card, so nothing was sent. Go back to see where it stands."),
    "ask.500_h": ("答案沒存起來", "Your answer was not saved"),
    "ask.500": ("寫入答案檔失敗，所以什麼都沒送出。可以再試一次；一直失敗，就看執行 caimander 的終端機。",
                "Writing the answer file failed, so nothing was sent. Try again; if it keeps failing, check the terminal running caimander."),
}


def w(key, **values):
    text = COPY[key][0 if i18n.lang() == "zh-Hant" else 1]
    return text.format(sep=i18n.t("sep.dot"), **values)


def e(text):
    return html.escape(text, quote=True)


ACTION = "/b/TOKEN/answer"  # dev's real path; every form also carries the page's one-time token


def hidden(task):
    return ('<input type="hidden" name="t" value="ONE-TIME-TOKEN">'
            '<input type="hidden" name="card" value="%s">' % e(task["id"]))


def text_form(task, field_id, value="", error=None, other=False):
    """The text box: ask.text, or the box under "Other". The hint (agent text) and the limit both describe the field."""
    ask = task["ask"]
    limit = (ask.get("text") or {}).get("max", 500 if other else 300)
    hint = (ask.get("text") or {}).get("hint", "")
    described = " ".join(filter(None, [hint and field_id + "-h", field_id + "-n", error and field_id + "-e"]))
    return ('<form method="post" action="%s">%s%s<label for="%s">%s</label>%s%s'
            '<textarea id="%s" name="text" maxlength="%d" rows="3" aria-describedby="%s"%s>%s</textarea>'
            '<div class="ak-f"><span class="ak-n" id="%s-n">%s</span><button type="submit">%s</button></div></form>') % (
        ACTION, hidden(task), '<input type="hidden" name="option" value="other">' if other else "",
        field_id, w("ask.yours"),
        '<p class="ak-h" id="%s-h">%s</p>' % (field_id, e(hint)) if hint else "",
        '<p class="ak-e" id="%s-e">%s</p>' % (field_id, error) if error else "",
        field_id, limit, described, ' aria-invalid="true"' if error else "", e(value),
        field_id, w("ask.limit", max=limit), w("ask.send"))


def ask_area(task):
    """The answer area of one waiting card, in the state its `answer` (made-up here) puts it in."""
    ask, who, ans = task["ask"], task.get("agent", "demo-pm"), task.get("answer")
    if ans:  # answered: no form any more
        if ans.get("option") and ans["option"] != "other":
            label = next(o["label"] for o in ask["options"] if o["id"] == ans["option"])
            line = w("ask.chose", label=e(label), time=ans["at"])
        else:
            line = w("ask.wrote", text=e(board.cut(ans["text"], 60)), time=ans["at"])
        out = '<p class="ak-a">%s</p>' % line
        if ask.get("kind"):
            out += '<p class="ak-a">%s</p>' % w("ask.done_twice", who=e(who))
        if ans.get("lost"):
            out += '<p class="ak-x"><b>%s</b>%s<code>%s</code></p>' % (
                w("ask.lost"), w("ask.lost_how", who=e(who)), e(w("ask.lost_line", id=task["id"])))
        return '<div class="ak">%s</div>' % out
    out = []
    if ask.get("kind"):
        out.append('<p class="ak-2"><b>%s</b>%s</p>' % (
            w("ask.twice_tag"), w("ask.twice", kind=w("kind." + ask["kind"]), who=e(who))))
    fid = "ak-" + task["id"]
    if "options" in ask:
        buttons = "".join('<button type="submit" name="option" value="%s">%s</button>' % (e(o["id"]), e(o["label"]))
                          for o in ask["options"])
        out.append('<form method="post" action="%s">%s<fieldset><legend>%s</legend><div class="ak-o">%s</div>'
                   '</fieldset></form>' % (ACTION, hidden(task), w("ask.pick"), buttons))
        other = task.get("other")  # a refused "Other" comes back open, with the text kept
        out.append('<details class="ak-y"%s><summary>%s</summary>%s</details>' % (
            " open" if other else "", w("ask.other"),
            text_form(task, fid + "-o", **(other or {}), other=True)))
    else:
        out.append(text_form(task, fid, **task.get("typed", {})))
    out.append('<p class="ak-h">%s</p>' % w("ask.goes", who=e(who)))
    return '<div class="ak">%s</div>' % "".join(out)


def task(tid, title, ask, desc="", **extra):
    return dict({"id": tid, "title": title, "desc": desc, "status": "waiting", "ask": ask}, **extra)


def opts(*pairs):
    return {"options": [{"id": i, "label": label} for i, label in pairs]}


WAITING = [
    task("pricing-annual", "定價頁要不要改成年繳優先", opts(("annual", "年繳優先"), ("monthly", "維持月繳優先"), ("both", "兩個並排")),
         "年繳優先可以提高續約率，但月繳轉換率會掉。"),
    task("ci-runner", "Upgrade the CI runner to the 8-core plan?",
         dict(opts(("upgrade", "Upgrade, about USD 40 a month"), ("keep", "Keep the current plan")), kind="spend"),
         "Builds take 14 minutes; the bigger runner would cut them to about 5."),
    task("launch-date", "公開測試版的上線日期", {"text": {"max": 300, "hint": "例如：週五下午，或等 QA 通過"}}),
    task("release-notes", "Release notes for 2.4: anything to add?",
         {"text": {"max": 300, "hint": "One or two lines is enough"}, "kind": "publish"}),
    task("old-branches", "清掉 90 天沒動的 12 個分支",
         dict(opts(("delete", "全部刪掉"), ("keep-release", "保留 release 開頭的，其他刪掉"),
                   ("list", "先列給我看，我自己挑一下再決定要刪哪些分支"), ("no", "先不要動")), kind="delete")),
    task("logo-color", "Logo color for the dark theme",
         opts(("teal", "Teal"), ("white", "White")),
         answer={"option": "teal", "at": "10:32"}),
    task("deploy-friday", "週五要不要部署 2.4 到正式環境", dict(opts(("go", "部署"), ("wait", "等下週一")), kind="deploy"),
         answer={"option": "go", "at": "10:21", "lost": True}),
    task("support-reply", "How should we answer the refund request?", {"text": {"max": 300}},
         answer={"text": "Offer a full refund this time, and point them to the annual plan for next year.",
                 "at": "09:58"}),
]
TOO_LONG = "下週三，" + "等設計稿和文案都確認之後再上，" * 20  # over the 300 limit, to show the refused field


def agents():
    tasks = [dict(t, agent="demo-pm") for t in WAITING]
    return [AgentSnapshot("mac-mini", "demo-pm", "acme-web", "working",
                          tasks + [{"id": "fix-login", "title": "Login times out on slow networks", "desc": "",
                                    "status": "doing"}], NOW - timedelta(minutes=2)),
            AgentSnapshot("mac-mini", "demo-dev", "orbit-ml", "working",
                          [{"id": "eval", "title": "模型評估報表", "desc": "", "status": "doing"}], NOW - timedelta(minutes=5))]


def with_errors(tasks):
    """The refused answers come back in place: an empty "Other", opened, and a text answer over its limit, kept."""
    out = []
    for t in tasks:
        t = dict(t)
        if t["id"] == "pricing-annual":
            t["other"] = {"value": "", "error": w("ask.err_empty")}
        if t["id"] == "launch-date":
            t["typed"] = {"value": TOO_LONG, "error": w("ask.err_long", n=len(TOO_LONG), max=300)}
        out.append(t)
    return out


CSS = open(os.path.join(HERE, "ask.css"), encoding="utf-8").read()


def inject(page, tasks, overview):
    page = page.replace("</style>", CSS + "</style>", 1)
    for t in tasks:
        title = re.escape(board.e(t["title"], board.TITLE_WIDTH if overview else None))
        area = ask_area(t)
        if overview:  # the card's <details>: open, with the area after the facts
            m = re.search(r'<li class="c w"><details class="cd">(<summary>%s.*?)</details></li>' % title, page, re.S)
            body = m.group(1)
            small = w("ask.done", who="demo-pm") if t.get("answer") else "demo-pm @ mac-mini%s%s" % (
                i18n.t("sep.dot"), w("ask.open"))
            body = re.sub(r"<small>.*?</small>", "<small>%s</small>" % small, body, 1, re.S)
            cls = "c ak-d" if t.get("answer") else "c w"
            page = page.replace(m.group(0), '<li class="%s"><details class="cd" open>%s%s</details></li>' % (
                cls, body, area))
        else:
            m = re.search(r'<li class="c w dw"><b>%s.*?</li>' % title, page, re.S)
            li = m.group(0)
            new = li[:-5] + area + "</li>"
            if t.get("answer"):
                new = new.replace('class="c w dw"', 'class="c dw ak-d"', 1)
                new = re.sub(r"<small>.*?</small>", "<small>%s</small>" % w("ask.done", who="demo-pm"), new, 1, re.S)
            else:  # the answer is right here, so not "Reply to ..." any more
                new = re.sub(r"<small>.*?</small>", "<small>demo-pm @ mac-mini%s%s %s</small>" % (
                    i18n.t("sep.dot"), "代號" if i18n.lang() == "zh-Hant" else "ID", e(t["id"])), new, 1, re.S)
            page = page.replace(li, new)
    return page


def refusal(code, project="acme-web", **values):
    header = '<div class="brand"><p class="back"><a href="./">%s</a></p><h1>caimander</h1></div>' % w(
        "ask.back", project=project)
    main = ('<main class="wrap"><section class="akp" role="alert"><h2>%s</h2><p>%s</p><a href="./">%s</a></section></main>'
            % (w("ask.%d_h" % code), w("ask.%d" % code, who="demo-pm", **values), w("ask.back", project=project)))
    return board.page("%s%scaimander" % (w("ask.%d_h" % code), i18n.t("sep.dot")), header, "", main).replace(
        "</style>", CSS + "</style>", 1)


def main(out):
    os.makedirs(out, exist_ok=True)
    data = collect.Collected(agents(), (), 2, NOW)
    for lang in ("zh-Hant", "en"):
        i18n.set_lang(lang)
        tasks = WAITING
        pages = {
            "p-acme-web": inject(board.render_project(data, "acme-web", {}, None, base="./"), tasks, False),
            "p-acme-web-errors": inject(board.render_project(data, "acme-web", {}, None, base="./"),
                                       with_errors(tasks), False),
            "board": inject(board.render_board(data, {}, None, base="./"), tasks, True),
            "403": refusal(403), "409": refusal(409, time="10:32", label="Teal"),
            "410": refusal(410), "500": refusal(500),
        }
        for name, page in pages.items():
            with open(os.path.join(out, "%s-%s.html" % (lang, name)), "w", encoding="utf-8") as f:
                f.write(page)
    print("wrote %d files to %s" % (len(os.listdir(out)), out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "caimander-ask-render"))
