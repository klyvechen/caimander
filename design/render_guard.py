"""Render the real board and project pages with made-up data, every guard level, in both languages.

    python3 design/render_guard.py [outdir]     (default: <temp dir>/caimander-guard-render)

Writes <lang>-board.html, <lang>-board-stale.html and <lang>-p-<project>.html. Nothing is read from
this machine: all data below is fictional. Open the files in a browser at 1440 and 390 px wide.

The chef parts (a card's "from": "chef" tag and the chef's weekly allowance on the project page) are
not rendered by board.py yet. Until they are, chef_mock() pastes the intended markup (design/guard-check.md,
section 3) into the real pages, so the design can be checked in place. Remove it once board.py does this.
stall_mock() likewise moves the guard.stalled line out of "Needs attention" into its own band (design/guard.md, 5.1).
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from caimander import board, collect, i18n  # noqa: E402
from caimander.sources.base import AgentSnapshot  # noqa: E402

NOW = datetime(2026, 12, 17, 14, 32, tzinfo=timezone(timedelta(hours=8)))


def task(task_id, title, status, desc=""):
    return {"id": task_id, "title": title, "desc": desc, "status": status}


def agent(name, project, state, *tasks, machine="mac-mini"):
    return AgentSnapshot(machine, name, project, state, tasks, NOW - timedelta(minutes=3))


# one project per level: ok, warn, hold, stop, none (the stale page uses the same data)
AGENTS = [
    agent("demo-pm", "acme-web", "working",
          task("pricing-annual", "定價頁要不要改成年繳優先", "waiting", "年繳優先可以提高續約率，但月繳轉換率會掉。"),
          task("fix-login-timeout", "Login times out on slow networks", "doing"),
          task("docs-api-ref", "API 參考文件重寫，每個端點附一個範例", "todo")),
    agent("demo-dev", "acme-web", "working", task("fix-oauth-retry", "OAuth callback 錯誤處理與重試機制整理", "doing")),
    agent("orbit-pm", "orbit-ml", "blocked",
          task("eval-drop-2023", "訓練資料要不要排除 2023 年的舊標註資料", "waiting"),
          task("eval-report", "模型評估報表", "doing"), machine="build-box"),
    agent("kiwi-pm", "kiwi-docs", "working", task("docs-tutorial", "新手教學", "doing"),
          task("docs-changelog-en", "英文版 changelog", "todo")),
    agent("lab-pm", "lab-notes", "idle", task("lab-notes-index", "整理實驗筆記索引", "doing")),
    agent("pixel-pm", "pixel-app", "working", task("ui-onboarding", "第一次開啟的引導畫面", "doing"), machine="build-box"),
]
BUDGETS = {"acme-web": 480000, "orbit-ml": 380000, "kiwi-docs": 400000, "pixel-app": 100000}
PROJECT_USED = {"acme-web": 408600, "orbit-ml": 409100, "kiwi-docs": 210000, "lab-notes": 52000, "pixel-app": 126000}
# "project/card" -> {used, budget, ai, self}: one card at every level
CARDS = {
    "acme-web/pricing-annual": {"used": 36800, "budget": 40000, "ai": "claude-sonnet-5-5"},
    "acme-web/fix-login-timeout": {"used": 61000, "budget": 200000, "ai": "claude-haiku-5-5"},
    "acme-web/fix-oauth-retry": {"used": 172000, "budget": 200000, "ai": "claude-haiku-5-5"},
    "acme-web/docs-api-ref": {"used": 0, "budget": 0, "ai": "claude-haiku-5-5"},
    "orbit-ml/eval-drop-2023": {"used": 41600, "budget": 40000, "ai": "codex-gpt-5-5"},
    "orbit-ml/eval-report": {"used": 50400, "budget": 40000, "ai": "codex-gpt-5-5"},
    # a budget the agent wrote itself ("own"): 124% used, but it may only ever show as a warning
    "kiwi-docs/docs-tutorial": {"used": 62000, "budget": 0, "own": 50000, "ai": "claude-haiku-5-5", "self": True},
    "pixel-app/ui-onboarding": {"used": 30000, "budget": 0, "ai": ""},
}


FROM_CHEF = {"fix-login-timeout", "eval-report"}  # cards a PM opened because the chef asked
CHEF = {"used": 41200, "budget": 300000, "here": {"acme-web": 8400, "orbit-ml": 3100}}
MOCK = {
    "zh-Hant": {"tag": "主廚開卡", "dt": "開卡", "dd": "主廚", "label": "主廚本週額度・用量正常 {p}%",
                "used": "{used} / {limit}", "here": "其中用在這個專案 {used}・主廚開的卡 {n} 張",
                "aria": "主廚本週額度已用 {p}%"},
    "en": {"tag": "Opened by chef", "dt": "Opened by", "dd": "chef", "label": "Chef this week · On track {p}%",
           "used": "{used} / {limit}", "here": "{used} of it on this project · {n} cards opened by the chef",
           "aria": "{p}% of the chef's weekly allowance used"},
}


def chef_mock(lang, html, project=None):
    """Mock of what board.py should render for the chef (see the module docstring)."""
    m = MOCK[lang]
    for a in AGENTS:
        for item in a.tasks:
            if item["id"] in FROM_CHEF:
                html = html.replace("<summary>%s" % item["title"], '<summary>%s<span class="fc">%s</span>' % (item["title"], m["tag"]), 1)
                html = html.replace('<dd>%s</dd>' % item["id"], '<dd>%s</dd><dt>%s</dt><dd>%s</dd>' % (item["id"], m["dt"], m["dd"]), 1)
                html = html.replace('<th scope="row">%s' % item["title"], '<th scope="row">%s<span class="fc">%s</span>' % (item["title"], m["tag"]), 1)
    if project in CHEF["here"]:
        p = CHEF["used"] * 100 // CHEF["budget"]
        n = sum(1 for a in AGENTS if a.project == project for item in a.tasks if item["id"] in FROM_CHEF)
        block = ('<div class="gd chef g-ok"><div class="gl"><span class="gk">%s</span><span class="gv">%s</span></div>'
                 '<span class="gt" role="img" aria-label="%s"><i style="width:%.1f%%"></i></span><p class="gx">%s</p></div>') % (
            m["label"].format(p=p), m["used"].format(used=i18n.tokens(CHEF["used"]), limit=i18n.tokens(CHEF["budget"])),
            m["aria"].format(p=p), p / 1.2, m["here"].format(used=i18n.tokens(CHEF["here"][project]), n=n))
        html = html.replace('<p class="cr">', block + '<p class="cr">', 1)
    return html


CARDS = {key: dict({"own": 0, "self": False}, **item) for key, item in CARDS.items()}


def stall_mock(html):
    """Mock of the band board.py should render for guard.stalled (see the module docstring)."""
    import re
    m = re.search(r'<span>([^<]*)</span>', html[html.find('<div class="probs">'):]) if '<div class="probs">' in html else None
    stalled = i18n.t("guard.stalled", age="")
    if not m or not m.group(1).startswith(stalled.split("{")[0][:6]):
        return html
    html = html.replace("<span>%s</span>" % m.group(1), "", 1)
    return html.replace('<div class="probs">', '<div class="stall" role="status"><div class="wrap">%s</div></div>\n<div class="probs">' % m.group(1), 1)


def usage(stale=None):
    """The two guard notes (memory cleared, an agent newly limited) are on every page, to check how they read."""
    notes = (i18n.t("guard.wiped"), i18n.t("guard.new_agent", names="lab-pm"))
    return board.Usage(1284500, 1146900, 990000, dict(PROJECT_USED), guard=True, guard_stale=stale, cards=CARDS,
                       notes=notes)


def main(out):
    os.makedirs(out, exist_ok=True)
    data = collect.Collected(AGENTS, (), 2, NOW)
    for lang in ("zh-Hant", "en"):
        i18n.set_lang(lang)
        pages = {"board": board.render_board(data, BUDGETS, usage(), base="./"),
                 "board-stale": board.render_board(data, BUDGETS, usage(stale=42 * 60), base="./")}
        for name in sorted({a.project for a in AGENTS}):
            pages["p-" + name] = board.render_project(data, name, BUDGETS, usage(), base="%s-board.html" % lang)
        pages["p-acme-web-stale"] = board.render_project(data, "acme-web", BUDGETS, usage(stale=42 * 60),
                                                         base="%s-board.html" % lang)
        for name, html in pages.items():
            html = stall_mock(chef_mock(lang, html, name[2:].replace("-stale", "") if name.startswith("p-") else None))
            with open(os.path.join(out, "%s-%s.html" % (lang, name)), "w", encoding="utf-8") as f:
                f.write(html)
    print("wrote %d files to %s" % (len(os.listdir(out)), out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "caimander-guard-render"))
