"""HTML pages from collected data. Pure functions; layout and CSS follow design/."""
import html
import os
from datetime import date, datetime
from typing import Dict, FrozenSet, NamedTuple, Optional, Tuple

from .mask import mask

with open(os.path.join(os.path.dirname(__file__), "board.css"), encoding="utf-8") as _f:
    CSS = _f.read()

# (status, css letter, heading)
SECTIONS = (("waiting", "w", "等你確認"), ("doing", "d", "進行中"),
            ("todo", "t", "待辦"), ("done", "f", "完成"))
STATE = {"working": ("working", "工作中"), "idle": ("idle", "閒置"),
         "blocked": ("blocked", "卡住"), "done": ("idle", "完成"), None: ("na", "狀態無法取得")}
ERRORS = {"bad": "進度檔格式錯誤", "unsupported": "進度檔版本不支援", "missing": "尚無進度檔"}
PER_PAGE = 3
DONE_SHOWN = 10
WEEKDAYS = "一二三四五六日"


class Usage(NamedTuple):
    """Counted tokens (input + output + cache write); filled in by the usage module."""
    last_week: int
    prev_week: int
    this_week: int
    projects: Dict[str, int]  # this week
    cache_read: Dict[str, int] = {}                     # per project, this week; not counted
    days: Dict[str, Tuple[Tuple[date, int], ...]] = {}  # per project, Monday to today
    tables: Dict[str, dict] = {}  # project -> {feature or None: {agent: tokens}}, last 7 days
    unreadable: FrozenSet[str] = frozenset()  # projects whose logs are all on other machines
    invalid_lines: int = 0
    truncated_files: int = 0
    notes: Tuple[str, ...] = ()  # machines whose numbers are missing or old


class Project(NamedTuple):
    name: str
    agents: list
    tasks: list  # task dicts with "agent" and "machine" added

    def of(self, status):
        return [t for t in self.tasks if t["status"] == status]

    @property
    def blocked(self):
        return sum(a.state == "blocked" for a in self.agents)


def projects(agents):
    """Ranked: waiting on the user, then blocked, then the rest."""
    names = {}
    for a in agents:
        if a.project and not a.error:
            names.setdefault(a.project, []).append(a)
    result = []
    for name, members in names.items():
        tasks, seen = [], {}
        # Newest file first, so a shared task id shows its latest version; waiting is never hidden.
        for a in sorted(members, key=lambda a: a.updated, reverse=True):
            for t in a.tasks:
                t = dict(t, agent=a.agent, machine=a.machine)
                if t["id"] is None:
                    tasks.append(t)
                elif t["id"] not in seen:
                    seen[t["id"]] = len(tasks)
                    tasks.append(t)
                elif t["status"] == "waiting" and tasks[seen[t["id"]]]["status"] != "waiting":
                    tasks[seen[t["id"]]] = t
        result.append(Project(name, sorted(members, key=lambda a: (a.agent, a.machine)), tasks))
    return sorted(result, key=lambda p: (not p.of("waiting"), -len(p.of("waiting")),
                                         not p.blocked, p.name))


def e(text, limit=None):
    """Every string from data goes through here: mask, cut, escape."""
    text = mask(str(text))
    if limit and len(text) > limit:
        text = text[:limit - 1] + "…"
    return html.escape(text)


def clock(when, now):
    when, now = when.astimezone(), now.astimezone()
    return when.strftime("%H:%M" if when.date() == now.date() else "%m/%d %H:%M")


def k(tokens):
    return "%.1fk" % (tokens / 1000)


def age(when, now):
    hours = int((now - when).total_seconds() // 3600)
    return "%d 天前" % (hours // 24) if hours >= 48 else "%d 小時前" % hours


def who(item):
    return "%s @ %s" % (item["agent"], item["machine"])


def budget_bar(name, budget, usage, big=False):
    classes = "bud big" if big else "bud"
    used = None if usage is None or name in usage.unreadable else usage.projects.get(name, 0)
    if budget is None or used is None:
        left = "本週用量讀不到" if used is None else "本週已用 <b>%s</b>" % k(used)
        right = "未設配額" if budget is None else "配額 %s" % k(budget)
        return '<div class="%s none"><span>%s・%s</span></div>' % (classes, left, right)
    percent = used * 100 / budget
    level, label = (("over", "超出配額") if percent > 100 else
                    ("warn", "接近配額") if percent >= 80 else ("ok", "本週配額"))
    return ('<div class="%s %s"><div class="bl"><span>%s <b>%d%%</b></span><span>%s / %s</span></div>'
            '<span class="bt" role="img" aria-label="本週已用 %d%%"><i style="width:%.1f%%"></i></span>'
            '</div>') % (classes, level, label, round(percent), k(used), k(budget),
                         round(percent), min(percent, 100))


def feature_tokens(usage, project, feature):
    row = usage.tables.get(project, {}).get(feature) if usage and feature else None
    return k(sum(row.values())) if row else "—"


def token_table(project, usage, limit=None):
    """Feature x agent for the last 7 days; a line saying why when there is nothing."""
    if usage is None or project.name in usage.unreadable:
        return '<p class="none">讀不到 token 用量。</p>'
    rows = usage.tables.get(project.name)
    if not rows:
        return '<p class="none">近 7 天沒有用量。</p>'
    titles = {t["id"]: t["title"] for t in project.tasks if t["id"]}
    agents = sorted({a for row in rows.values() for a in row})
    total = sum(sum(row.values()) for row in rows.values())

    def cells(values):
        return "".join("<td>%s</td>" % (k(v) if v else "—") for v in values + [sum(values)])

    body = ""
    for feature, row in sorted(rows.items(), key=lambda i: (i[0] is None, -sum(i[1].values()))):
        values = [row.get(a, 0) for a in agents]
        if feature is None:
            head = '<tr class="un"><th scope="row">未分類<em>%d%%</em></th>' % round(sum(values) * 100 / total)
        else:
            head = '<tr><th scope="row">%s</th>' % e(titles.get(feature, feature), limit)
        body += head + cells(values) + "</tr>"
    return ('<div class="ts"><table><caption class="vh">%s token 用量</caption><thead><tr>%s</tr></thead>'
            '<tbody>%s</tbody><tfoot><tr><th scope="row">總計</th>%s</tr></tfoot></table></div>') % (
        e(project.name), "".join('<th scope="col">%s</th>' % h for h in
                                 ["feature"] + [e(a) for a in agents] + ["合計"]),
        body, cells([sum(row.get(a, 0) for row in rows.values()) for a in agents]))


def day_bars(project, usage):
    if usage is None or project.name in usage.unreadable:
        return ""
    days = usage.days.get(project.name, ())
    most = max([n for _, n in days] + [1])
    bars = "".join(
        '<li><span class="dd">%s %s</span><span class="db"><i style="width:%.1f%%"></i></span>'
        '<span class="dv">%s</span></li>' % (WEEKDAYS[d.weekday()], d.strftime("%m/%d"), n * 100 / most, k(n))
        for d, n in days)
    return '<ul class="days">%s</ul><p class="cr">讀取快取另計 <b>%.2fM</b>，不算進配額。</p>' % (
        bars, usage.cache_read.get(project.name, 0) / 1e6)


def no_shots(task):
    return ()


def shot_images(task, urls, big=False):
    """urls(task) gives the program-built addresses of the images that can be served."""
    return "".join(
        '<img class="%s" src="%s" alt="%s 截圖 %d" loading="lazy">' % (
            "shot big" if big else "shot", url, e(task["title"]), n)
        for n, url in enumerate(urls(task), 1))


def card(task, tokens="—", urls=no_shots):
    status = task["status"]
    small = {"waiting": "到 %s 回覆" % who(task), "doing": task["agent"]}.get(status)
    rows = [("完整標題", e(task["title"]))]
    if task["desc"]:
        rows.append(("描述", e(task["desc"])))
    rows += [("代號", e(task["id"] or "—")), ("負責", e(who(task))), ("Token 7 天", tokens)]
    images = shot_images(task, urls)
    if images:
        rows.append(("截圖", images))
    return '<li class="c %s"><details class="cd"><summary>%s%s</summary><dl class="cm">%s</dl></details></li>' % (
        dict((s, c) for s, c, _ in SECTIONS)[status], e(task["title"], 20),
        "<small>%s</small>" % e(small) if small else "",
        "".join("<dt>%s</dt><dd>%s</dd>" % row for row in rows))


def sections(project, usage=None, urls=no_shots):
    def draw(task):
        return card(task, feature_tokens(usage, project.name, task["id"]), urls)

    if not project.tasks:
        return '<p class="empty">0 張卡：進度檔裡沒有任務。</p>'
    out = []
    for status, letter, label in SECTIONS:
        tasks = project.of(status)
        count = len(tasks)
        if status in ("waiting", "doing"):
            cards = "".join(map(draw, tasks)) or '<li class="none">%s</li>' % (
                "沒有等你的事" if status == "waiting" else "沒有進行中的事")
            out.append('<h3 class="s-%s%s">%s %d</h3><ul class="cards">%s</ul>' % (
                letter, " on" if status == "waiting" and count else "", label, count, cards))
        elif not count:
            out.append('<p class="zero s-%s">%s 0</p>' % (letter, label))
        else:
            cards = "".join(map(draw, tasks[:DONE_SHOWN] if status == "done" else tasks))
            if status == "done" and count > DONE_SHOWN:
                cards += '<li class="none">另有 %d 張</li>' % (count - DONE_SHOWN)
            out.append('<details><summary class="s-%s">%s %d</summary><ul class="cards">%s</ul></details>'
                       % (letter, label, count, cards))
    return '<div class="pb">%s</div>' % "".join(out)


def agent_item(a):
    css, label = STATE[a.state]
    return '<li class="ag%s"><i class="%s"></i>%s <em>@ %s</em> %s</li>' % (
        " blk" if a.state == "blocked" else "", css, e(a.agent), e(a.machine), label)


def column(p, budget, usage, now, base, urls):
    waiting = len(p.of("waiting"))
    name = e(p.name)
    if base:  # p.name passed spec's name rule, so it is safe as a path segment
        name = '<a class="pl" href="%sp/%s">%s<span>詳細</span></a>' % (base, p.name, name)
    stale = [a for a in p.agents if a.stale]
    chip = ('<span class="chip">過期・%s</span>' % age(min(a.updated for a in stale), now)
            if stale else "")
    notes = "".join(
        '<p class="note old"><b>%s @ %s 超過 2 小時沒更新進度檔</b>，最後更新 %s，內容不一定還是現況。</p>'
        % (e(a.agent), e(a.machine), clock(a.updated, now)) for a in stale)
    return ('<section class="proj" aria-label="%s"><header class="ph"><div class="pt"><h2>%s</h2>'
            '<div class="win %s"><span>等你確認</span><b>%d</b></div></div>%s%s<ul class="ags">%s</ul>'
            '</header><div class="ln">%s%s</div><div class="tk"><h3>Token・近 7 天</h3>%s</div></section>') % (
        e(p.name), name, "on" if waiting else "off", waiting, budget_bar(p.name, budget, usage),
        chip, "".join(map(agent_item, p.agents)), notes, sections(p, usage, urls), token_table(p, usage, 20))


def master(waiting, blocked, over=None):
    tiles = '<div class="disp%s"><span>等你確認</span><b>%d</b></div>' % ("" if waiting else " off", waiting)
    tiles += '<div class="side"><span>卡住</span><b>%d</b></div>' % blocked
    if over is not None:
        tiles += '<div class="side%s"><span>超出配額</span><b>%d</b></div>' % (" hot" if over else "", over)
    return '<div class="master">%s</div>' % tiles


def page(title, header, strip, main):
    return ('<!DOCTYPE html>\n<html lang="zh-Hant">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            '<meta name="robots" content="noindex,nofollow">\n<title>%s</title>\n<style>\n%s</style>\n'
            '</head>\n<body>\n<header class="top"><div class="wrap">%s</div></header>\n%s%s\n</body>\n</html>\n'
            ) % (title, CSS, header, strip, main)


def problem_strip(data, usage=None):
    items = list(data.problems) + list(usage.notes if usage else ())
    if usage and usage.invalid_lines:
        items.append("usage 紀錄有 %d 行無效" % usage.invalid_lines)
    if usage and usage.truncated_files:
        items.append("%d 個 usage 檔超過 4 MiB，只讀前段" % usage.truncated_files)
    for error, label in ERRORS.items():
        names = ["%s @ %s" % (a.agent, a.machine) for a in data.agents if a.error == error]
        if names:
            items.append("%s %d：%s" % (label, len(names), "、".join(names)))
    if any(a.error in ("bad", "unsupported") for a in data.agents):
        items.append("請在該機器上用 caimander check 檢查")
    return strip(items)


def strip(items):
    if not items:
        return ""
    return '<div class="probs"><div class="wrap"><strong>需要留意：</strong>%s</div></div>\n' % "".join(
        "<span>%s</span>" % e(i) for i in items)


def render_board(data, budgets, usage: Optional[Usage] = None, base=None, urls=no_shots):
    """base is "/b/<token>/" when served; None (static file) leaves out links."""
    all_projects = projects(data.agents)
    now = data.at
    pages = [all_projects[i:i + PER_PAGE] for i in range(0, len(all_projects), PER_PAGE)]
    over = None
    weekly = ""
    if usage is not None:
        over = sum(usage.projects.get(p.name, 0) > budgets[p.name] for p in all_projects if p.name in budgets)
        change = ("" if not usage.prev_week else
                  " 比前一週 %+d%%" % round((usage.last_week / usage.prev_week - 1) * 100))
        weekly = ('<dl class="wk"><div><dt>上週 token</dt><dd><b>%.2fM</b>%s</dd></div>'
                  '<div><dt>本週到目前（週一起）</dt><dd><b>%.2fM</b></dd></div></dl>') % (
            usage.last_week / 1e6, change, usage.this_week / 1e6)
    header = ('<div class="brand"><h1>caimander</h1><p>更新於 %s・讀到 %d 台機器、%d 個 agent・'
              '%d 個專案，分 %d 頁</p></div>%s%s') % (
        clock(now, now), data.machines, len(data.agents), len(all_projects), len(pages), weekly,
        master(sum(len(p.of("waiting")) for p in all_projects),
               sum(a.state == "blocked" for a in data.agents), over))
    out = []
    for number, group in enumerate(pages, 1):
        waiting = sum(len(p.of("waiting")) for p in group)
        out.append(
            '<details class="pg" name="pg"%s><summary><span class="pk">第 %d 頁</span><span class="pn">%s</span>'
            '<span class="pw%s">%s</span></summary><div class="cols">%s</div></details>' % (
                " open" if number == 1 else "", number, e("、".join(p.name for p in group)),
                " on" if waiting else "", "等你確認 %d" % waiting if waiting else "沒有等你的事",
                "".join(column(p, budgets.get(p.name), usage, now, base, urls) for p in group)))
    if not out:
        out.append('<p class="empty">還沒有任何進度檔。請 agent 照 SPEC.md 寫到 ~/.caimander/status/。</p>')
    footer = ('<footer><span>只讀・不會自動更新，重新整理頁面看最新狀態・點卡片看詳細・點頁碼列換頁・'
              'token 表是近 7 天；配額週一 00:00 起算，計入 input、output、寫入快取；k = 千、M = 百萬 token</span>%s</footer>') % "".join(
        '<span class="ag"><i class="%s"></i>%s</span>' % pair for pair in
        (("working", "工作中"), ("idle", "閒置或完成"), ("blocked", "卡住"), ("na", "狀態無法取得")))
    return page("caimander", header, problem_strip(data, usage),
                '<main class="wrap">%s%s</main>' % ("".join(out), footer))


def project_info(info):
    """info is config.Info: the only place on any page where an outside link comes from."""
    if info is None:
        return ""
    links = "".join(
        '<li><a href="%s" rel="noopener noreferrer" target="_blank">%s・%s</a></li>' % (
            html.escape(url), e(key), e(domain)) for key, domain, url in info.links)
    return '<section class="dsec info"><h2>專案資訊</h2>%s%s</section>' % (
        '<p>%s</p>' % e(info.description) if info.description else "",
        '<ul class="slist">%s</ul>' % links if links else "")


def render_project(data, name, budgets, usage: Optional[Usage] = None, base="/", urls=no_shots,
                   info=None):
    """None when no project of that name was read this time (404)."""
    p = next((p for p in projects(data.agents) if p.name == name), None)
    if p is None:
        return None
    now = data.at
    waiting = p.of("waiting")
    header = ('<div class="brand"><p class="back"><a href="%s">← 回總覽</a></p><h1>%s</h1>'
              '<p>更新於 %s・%d 個 agent・%d 張卡</p></div>%s') % (
        base, e(p.name), clock(now, now), len(p.agents), len(p.tasks), master(len(waiting), p.blocked))
    asks = "".join(
        '<li class="c w dw"><b>%s</b>%s<small>到 %s 回覆・代號 %s</small>%s</li>' % (
            e(t["title"]), '<p class="ds">%s</p>' % e(t["desc"]) if t["desc"] else "",
            e(who(t)), e(t["id"] or "—"), shot_images(t, urls, big=True)) for t in waiting) or '<li class="none">沒有等你的事</li>'
    counts = [(letter, label, len(p.of(status))) for status, letter, label in SECTIONS]
    bar = "".join('<span class="sb s%s" style="width:%.1f%%"></span>' % (c, n * 100 / len(p.tasks))
                  for c, _, n in counts if n)
    legend = "".join('<li class="s-%s%s">%s <b>%d</b></li>' % (c, " on" if n else "", label, n)
                     for c, label, n in counts)
    rows = "".join(
        '<tr><th scope="row">%s</th><td>%s</td><td><span class="ag"><i class="%s"></i>%s</span></td>'
        '<td class="%s">%s</td><td>%s</td><td>%s</td></tr>' % (
            e(a.agent), e(a.machine), STATE[a.state][0], STATE[a.state][1],
            "fs" if a.stale else "", "過期" if a.stale else "正常", clock(a.updated, now),
            "舊版" if a.legacy else "0") for a in p.agents)
    tasks = "".join(
        '<tr><td><span class="s-%s%s">%s</span></td><th scope="row">%s%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            letter, " on" if status == "waiting" else "", label, e(t["title"]),
            ('<span class="ds">%s</span>' % e(t["desc"]) if t["desc"] else "")
            # waiting tasks already show theirs above
            + ("" if status == "waiting" else shot_images(t, urls, big=True)),
            e(t["id"] or "—"), e(t["agent"]), feature_tokens(usage, p.name, t["id"]))
        for status, letter, label in SECTIONS for t in p.of(status))

    def table(css, heads, body):
        return '<div class="ts"><table class="%s"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
            css, "".join('<th scope="col">%s</th>' % h for h in heads), body)

    main = (
        '<main class="wrap dmain">%s'
        '<section class="dsec"><h2 class="s-w%s">等你拍板 %d</h2><ul class="cards">%s</ul></section>'
        '<div class="dgrid"><section class="dsec"><h2>任務分布</h2><div class="sbar">%s</div>'
        '<ul class="slist">%s</ul></section>'
        '<section class="dsec"><h2>Agent 與進度檔</h2>%s</section></div>'
        '<section class="dsec"><h2>本週配額與用量</h2>%s%s%s</section>'
        '<section class="dsec"><h2>依 feature 與 agent</h2>%s</section>'
        '<section class="dsec"><h2>全部任務</h2>%s</section></main>') % (
        project_info(info), " on" if waiting else "", len(waiting), asks, bar, legend,
        table("dt", ("agent", "機器", "狀態", "進度檔", "最後更新", "csf"), rows),
        budget_bar(p.name, budgets.get(p.name), usage, big=True),
        "" if p.name in budgets else '<p class="cr">要設配額，在 config.json 加 budgets。</p>',
        day_bars(p, usage), token_table(p, usage),
        table("dt tl", ("狀態", "完整標題與描述", "代號", "負責", "Token 7 天"), tasks))
    # Without these a machine's missing tokens would look like a real, smaller number.
    notes = list(data.problems) + list(usage.notes if usage else ())
    return page("%s・caimander" % e(p.name), header, strip(notes), main)
