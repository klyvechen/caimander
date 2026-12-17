"""Render the real board with the pool row (design/pool.md) pasted under the header, made-up data, both languages.

    python3 design/render_pool.py [outdir]      (default: <temp dir>/caimander-pool-render)

board.py does not draw pools yet. pool_row() below is the intended markup and copy: dev can lift it,
with COPY moved into i18n.py. Fields follow dev's proposal: name, used, budget, level, remaining,
per_day_avg, projected_end, by_project, over_committed. Nothing is read from this machine.
"""
import os
import re
import sys
import tempfile
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render_guard as rg  # noqa: E402  (same fictional agents, cards and budgets)
from render_guard import board, collect, i18n  # noqa: E402

COPY = {
    "zh-Hant": {
        "pool.title": "額度池・本週", "pool.note": "各供應商分開算；週額度是你在 config 填的估計，不同池的 token 不相加。",
        "pool.ok": "已用", "pool.warn": "接近額度", "pool.over": "超出額度",
        "pool.figures": "{used} / 估 {budget}", "pool.aria": "{name} 本週已用估計額度的 {p}%",
        "pool.pace": "每天約 {avg}，照這速度約 {day}用完", "pool.pace_ok": "每天約 {avg}，照這速度本週用不完",
        "pool.pace_over": "每天約 {avg}，已超過估計額度 {gap}", "pool.est": "估計",
        "pool.top": "用最多：{project}（{share}%）",
        "pool.uncounted": "未計入", "pool.uncounted_why": "還讀不到 {name} 的用量，所以不是 0，而是不知道。",
        "pool.uncounted_budget": "估計週額度 {budget}",
        "pool.committed": "各專案配額加起來 {sum}，比這個池多 {gap}",
    },
    "en": {
        "pool.title": "Pools · this week", "pool.note": "Each provider counts on its own; the weekly allowance is your estimate in config, and tokens of different pools don't add up.",
        "pool.ok": "Used", "pool.warn": "Near allowance", "pool.over": "Over allowance",
        "pool.figures": "{used} of ~{budget}", "pool.aria": "{name}: {p}% of this week's estimated allowance used",
        "pool.pace": "About {avg} a day: runs out around {day}", "pool.pace_ok": "About {avg} a day: lasts the week",
        "pool.pace_over": "About {avg} a day: {gap} past the estimate", "pool.est": "estimate",
        "pool.top": "Most used by {project} ({share}%)",
        "pool.uncounted": "Not counted", "pool.uncounted_why": "{name} usage can't be read yet, so this is unknown, not zero.",
        "pool.uncounted_budget": "Estimated weekly allowance {budget}",
        "pool.committed": "Project budgets add up to {sum}, {gap} more than this pool",
    },
}
LEVEL = {"ok": "ok", "warn": "warn", "over": "over", "hold": "over", "stop": "over"}  # whatever dev names past 100%


def when(d, lang):
    """zh 12/18（五）; en Fri Dec 18 (design/i18n.md: no bare 12/18 in English)."""
    return i18n.weekday_day(d) if lang == "en" else "%s（%s）" % (i18n.day(d), "一二三四五六日"[d.weekday()])


def pool_row(pools, lang, today):
    c = COPY[lang]
    def tok(n):  # pools run to millions: two decimals, so "1.25M of ~1.20M" still tells them apart
        return "%.2fM" % (n / 10 ** 6) if n >= 10 ** 6 else i18n.tokens(n)
    cells = []
    for p in pools:
        name = board.e(p["name"])
        if p["used"] is None:  # not counted: never a 0 and never a bar
            cells.append('<div class="pool bud none"><div class="bl"><span><b class="pn">%s</b>%s</span>'
                         '<span class="pu">%s</span></div><p class="pf">%s</p><p class="pf">%s</p></div>' % (
                             name, "", c["pool.uncounted"], c["pool.uncounted_why"].format(name=name),
                             c["pool.uncounted_budget"].format(budget=tok(p["budget"]))))
            continue
        level = LEVEL[p["level"]]
        percent = round(p["used"] * 100 / p["budget"])
        if p["remaining"] <= 0:
            pace = c["pool.pace_over"].format(avg=tok(p["per_day_avg"]), gap=tok(-p["remaining"]))
        elif p["projected_end"] is None:
            pace = c["pool.pace_ok"].format(avg=tok(p["per_day_avg"]))
        else:
            pace = c["pool.pace"].format(avg=tok(p["per_day_avg"]), day=when(p["projected_end"], lang))
        top, share = max(p["by_project"].items(), key=lambda kv: kv[1])
        lines = ['<p class="pf">%s <span class="est">%s</span></p>' % (pace, c["pool.est"]),
                 '<p class="pf">%s</p>' % c["pool.top"].format(project=board.e(top), share=round(share * 100 / p["used"]))]
        if p["over_committed"]:
            lines.append('<p class="pc">%s</p>' % c["pool.committed"].format(
                sum=tok(p["over_committed"]), gap=tok(p["over_committed"] - p["budget"])))
        cells.append(
            '<div class="pool bud %s"><div class="bl"><span><b class="pn">%s</b>%s <b>%d%%</b></span><span>%s</span></div>'
            '<span class="bt" role="img" aria-label="%s"><i style="width:%.1f%%"></i></span>%s</div>' % (
                level, name, c["pool." + level], percent, c["pool.figures"].format(used=tok(p["used"]), budget=tok(p["budget"])),
                c["pool.aria"].format(name=name, p=percent), min(percent, 100), "".join(lines)))
    return ('<section class="pools" aria-labelledby="pools-h"><div class="wrap"><div class="poh">'
            '<h2 id="pools-h">%s</h2><p>%s</p></div><div class="pgrid">%s</div></div></section>\n') % (
                c["pool.title"], c["pool.note"], "".join(cells))


def pools(over=False):
    claude = {"name": "claude", "used": 1032000, "budget": 1200000, "level": "warn", "remaining": 168000,
              "per_day_avg": 258000, "projected_end": date(2026, 12, 18),
              "by_project": {"acme-web": 408600, "orbit-ml": 409100, "kiwi-docs": 162300, "lab-notes": 52000},
              "over_committed": 1260000}
    if over:
        claude.update(used=1248000, level="over", remaining=-48000, projected_end=date(2026, 12, 17))
    return [claude,
            {"name": "codex", "used": 174000, "budget": 600000, "level": "ok", "remaining": 426000, "per_day_avg": 43500,
             "projected_end": None, "by_project": {"pixel-app": 126000, "kiwi-docs": 48000}, "over_committed": None},
            {"name": "agy", "used": None, "budget": 400000, "level": None, "remaining": None, "per_day_avg": None,
             "projected_end": None, "by_project": {}, "over_committed": None}]


def main(out):
    os.makedirs(out, exist_ok=True)
    data = collect.Collected(rg.AGENTS, (), 2, rg.NOW)
    for lang in ("zh-Hant", "en"):
        i18n.set_lang(lang)
        for name, over, stale in (("board", False, None), ("board-over", True, None), ("board-stale", False, 42 * 60)):
            html = board.render_board(data, rg.BUDGETS, rg.usage(stale=stale), base="./")
            # under the header and the stall band, above "needs attention" (the stall band says these numbers may be old)
            html, n = re.subn(r'(?=<div class="probs">|<main)', lambda m: pool_row(pools(over), lang, rg.NOW.date()), html, count=1)
            assert n == 1
            with open(os.path.join(out, "%s-%s.html" % (lang, name)), "w", encoding="utf-8") as f:
                f.write(html)
    print("wrote %d files to %s" % (len(os.listdir(out)), out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "caimander-pool-render"))
