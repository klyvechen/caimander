"""Render hub articles from design/articles/<id>.json into site pages, with static SVG charts.

    python3 design/render_article.py <out-dir>          # e.g. a preview folder, or site/

Charts are plain SVG (no script): one chart per measure, stages on the x axis, a bar per
setup (mean of its runs) with each run drawn as a dot. Setups are told apart by colour,
texture and a letter under every bar; every chart has a data table under it.
Standard library only. The hub-format generator can import build_page() or copy it.
"""
import html
import json
import os
import sys
from string import Template

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "..", "site")
BASE = "https://klyvechen.github.io/caimander/"

# Checked with the dataviz palette validator (light surface): CVD and normal-vision separation pass.
# Not the board's calling orange, which stays reserved for "waiting on you".
COLOR = {"A": "#257de0", "B": "#00a19a", "C": "#6a4ce2"}
TEXTURE = {"A": None, "B": "hatch", "C": "dots"}

L10N = {
    "en": dict(lang="en", pre="", alt_pre="zh/", alt_lang="zh-Hant", alt_label="中文", stage="Stage", mean="Mean",
               run="Run", setup="Setup", agents="agents", agent="agent", sample_tag="Placeholder numbers",
               chart_note="Bars are the mean of each setup's runs; dots are the single runs.",
               data_link="Raw data", code_link="Code of setup", group_label="Setup",
               list_title="Articles", list_summary="Experiments and notes on running AI agent teams with caimander.",
               published="Published", updated="Updated", by="By", model="Model", roles="Roles",
               table_caption="{m}: every run", show_numbers="Show the numbers"),
    "zh": dict(lang="zh-Hant", pre="zh/", alt_pre="", alt_lang="en", alt_label="English", stage="階段", mean="平均",
               run="第", setup="組別", agents="個 agent", agent="個 agent", sample_tag="示意數字",
               chart_note="長條是每組各次的平均，圓點是每一次的結果。",
               data_link="原始資料", code_link="程式碼：組", group_label="組",
               list_title="文章", list_summary="用 caimander 帶 AI agent 團隊的實驗和筆記。",
               published="發布", updated="更新", by="作者", model="模型", roles="角色",
               table_caption="{m}：每一次的結果", show_numbers="看數字"),
}

e = html.escape


def txt(v, L):
    return v[L] if isinstance(v, dict) else str(v)


def nice_max(v):
    """Top of a 4-step axis that covers v, on a 1/2/2.5/5 x 10^n step."""
    for step in sorted(a * m for a in (1, 2, 2.5, 5) for m in (1, 10, 100, 1000, 10000)):
        if step * 4 >= v:
            return step * 4, step
    return v, v / 4


def fmt(v, unit):
    v = round(v, 1)
    s = f"{v:g}"
    return f"{s}%" if unit == "%" else f"{s}{unit}" if unit == "k" else f"{s} {unit}"


def chart(m, stages, groups, L, uid, sample):
    t = L10N[L]
    W, H, left, top, bottom = 460, 300, 50, 34, 68
    pw, ph = W - left - 12, H - top - bottom
    means = {g: [sum(r) / len(r) for r in m["runs"][g]] for g in groups}
    peak = max(max(max(r) for r in m["runs"][g]) for g in groups)
    ymax, step = (100, 25) if m.get("max") == 100 else nice_max(peak)
    y = lambda v: top + ph - v / ymax * ph
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-labelledby="{uid}-t" class="chart">',
           f'<title id="{uid}-t">{e(txt(m["title"], L))}. {e(t["chart_note"])}</title><defs>',
           f'<pattern id="{uid}-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill="{COLOR["B"]}"/><line x1="0" y1="0" x2="0" y2="6" stroke="#fff" stroke-width="2" stroke-opacity=".55"/></pattern>',
           f'<pattern id="{uid}-dots" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill="{COLOR["C"]}"/><circle cx="3" cy="3" r="1.2" fill="#fff" fill-opacity=".6"/></pattern></defs>']
    v = 0
    while v <= ymax + 1e-9:
        yy = y(v)
        out.append(f'<line x1="{left}" x2="{W - 12}" y1="{yy:.1f}" y2="{yy:.1f}" class="{"base" if v == 0 else "grid"}"/>')
        out.append(f'<text x="{left - 8}" y="{yy + 4:.1f}" class="yl">{e(fmt(v, m["unit"]))}</text>')
        v += step
    slot = pw / len(stages)
    bw, gap = 26, 2
    for si, st in enumerate(stages):
        x0 = left + slot * si + (slot - (bw * len(groups) + gap * (len(groups) - 1))) / 2
        for gi, g in enumerate(groups):
            x = x0 + gi * (bw + gap)
            mv = means[g][si]
            yy, h = y(mv), top + ph - y(mv)
            r = min(4, h)
            fill = COLOR[g] if not TEXTURE[g] else f"url(#{uid}-{TEXTURE[g]})"
            # bar with rounded top corners, square at the baseline
            out.append(f'<path d="M{x:.1f},{top + ph:.1f} V{yy + r:.1f} Q{x:.1f},{yy:.1f} {x + r:.1f},{yy:.1f} H{x + bw - r:.1f} Q{x + bw:.1f},{yy:.1f} {x + bw:.1f},{yy + r:.1f} V{top + ph:.1f} Z" fill="{fill}"><title>{g} · {e(txt(st, L))}: {e(t["mean"])} {e(fmt(mv, m["unit"]))}</title></path>')
            for ri, rv in enumerate(m["runs"][g][si]):
                cx = x + bw / 2 + (ri - 1) * 6
                out.append(f'<circle cx="{cx:.1f}" cy="{y(rv):.1f}" r="4" class="run"/>')
            out.append(f'<text x="{x + bw / 2:.1f}" y="{top + ph + 16:.1f}" class="gl">{g}</text>')
        # two lines ("Stage 1" / "core features") so neighbouring labels never collide
        head, _, rest = txt(stages[si], L).replace("：", ": ").partition(": ")
        sx = left + slot * si + slot / 2
        out.append(f'<text x="{sx:.1f}" y="{top + ph + 36:.1f}" class="sl"><tspan class="sn">{e(head)}</tspan><tspan x="{sx:.1f}" dy="16">{e(rest)}</tspan></text>')
    if sample:
        out.append(f'<text x="{left}" y="14" class="smp">{e(t["sample_tag"])}</text>')
    out.append("</svg>")
    return "".join(out), means


def table(m, stages, groups, means, L):
    t = L10N[L]
    runs = len(m["runs"][groups[0]][0])
    rl = (lambda i: f"{t['run']} {i}") if L == "en" else (lambda i: f"第 {i} 次")
    head = "".join(f'<th scope="col">{e(rl(i + 1))}</th>' for i in range(runs))
    rows = []
    for si, st in enumerate(stages):
        for g in groups:
            cells = "".join(f"<td>{e(fmt(v, m['unit']))}</td>" for v in m["runs"][g][si])
            rows.append(f'<tr><th scope="row">{e(txt(st, L))} · {g}</th>{cells}<td><b>{e(fmt(means[g][si], m["unit"]))}</b></td></tr>')
    cap = t["table_caption"].format(m=txt(m["title"], L))
    return (f'<details class="numbers"><summary>{e(t["show_numbers"])}</summary><div class="tbl"><table class="data"><caption>{e(cap)}</caption><thead><tr><th scope="col">{e(t["stage"])} · {e(t["setup"])}</th>{head}'
            f'<th scope="col">{e(t["mean"])}</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>')


def legend(d, L):
    t = L10N[L]
    items = []
    for g in d["groups"]:
        k = g["key"]
        n = g["agents"]
        who = f'{n} {t["agent"] if n == 1 else t["agents"]}' if L == "en" else f"{n} {t['agents']}"
        items.append(f'<li><span class="sw sw-{k}" aria-hidden="true"></span><b>{k}</b> {e(who)} · {e(txt(g["model"], L))}</li>')
    return '<ul class="legend">' + "".join(items) + "</ul>"


def build_page(d, L, root):
    t = L10N[L]
    groups = [g["key"] for g in d["groups"]]
    figs = []
    for m in d["metrics"]:
        uid = f'{d["id"]}-{m["key"]}'
        svg, means = chart(m, d["stages"], groups, L, uid, d["sample"])
        figs.append(f'<figure class="fig{" is-sample" if d["sample"] else ""}" aria-labelledby="{uid}-h"><h3 id="{uid}-h">{e(txt(m["title"], L))}</h3>'
                    f'{legend(d, L)}{svg}<figcaption>{e(t["chart_note"])}</figcaption>{table(m, d["stages"], groups, means, L)}</figure>')
    grows = "".join(f'<tr><th scope="row"><span class="sw sw-{g["key"]}" aria-hidden="true"></span>{g["key"]}</th><td>{g["agents"]}</td>'
                    f'<td>{e(txt(g["model"], L))}</td><td>{e(txt(g["roles"], L))}</td><td><a href="{e(g["code_url"])}">{e(t["code_link"])} {g["key"]}</a></td></tr>'
                    for g in d["groups"])
    hdr = ("<tr><th scope=\"col\">Setup</th><th scope=\"col\">Agents</th><th scope=\"col\">Model</th><th scope=\"col\">Roles</th><th scope=\"col\">Code</th></tr>" if L == "en"
           else "<tr><th scope=\"col\">組別</th><th scope=\"col\">agent 數</th><th scope=\"col\">模型</th><th scope=\"col\">角色</th><th scope=\"col\">程式碼</th></tr>")
    links = (f'<li><a href="{e(d["data_url"])}">{e(t["data_link"])}</a></li>' +
             "".join(f'<li><a href="{e(g["code_url"])}">{e(t["code_link"])} {g["key"]}</a></li>' for g in d["groups"]))
    canonical = BASE + t["pre"] + f'articles/{d["id"]}/'
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": txt(d["title"], L), "description": txt(d["summary"], L),
          "inLanguage": t["lang"], "datePublished": d["published"], "dateModified": d["updated"],
          "author": {"@type": "Person", "name": d["author"], "url": d["author_url"]},
          "image": BASE + "assets/og.png", "mainEntityOfPage": canonical, "isAccessibleForFree": True}
    sample_html = ""
    if d["sample"]:
        sample_html = ('<p class="note sample"><b>Placeholder numbers.</b> The experiment has not finished. Every number and chart on this page is made up to show the layout; real results replace them when the runs are done.</p>'
                       if L == "en" else
                       '<p class="note sample"><b>示意數字。</b>實驗還沒跑完，這頁所有數字和圖表都是為了排版編的假數字，跑完後會換成真實結果。</p>')
    fields = dict(
        lang=t["lang"], root=root, title=e(txt(d["title"], L)), summary=e(txt(d["summary"], L)),
        canonical=canonical, alt_url=BASE + t["alt_pre"] + f'articles/{d["id"]}/', alt_lang=t["alt_lang"], alt_label=t["alt_label"],
        jsonld=json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c"),
        published=d["published"], updated=d["updated"], author=e(d["author"]), author_url=e(d["author_url"]),
        sample_html=sample_html, question=e(txt(d["question"], L)), task=e(txt(d["task"], L)),
        measures=e(txt(d["measures"], L)), fixed=e(txt(d["fixed"], L)),
        groups_html=f'<div class="tbl"><table class="data cfg"><thead>{hdr}</thead><tbody>{grows}</tbody></table></div>',
        charts_html="".join(figs), findings_html="".join(f"<li>{e(x)}</li>" for x in d["findings"][L]), links_html=links,
        discuss_url=f'https://github.com/klyvechen/caimander/discussions?discussions_q={d["id"]}')
    tpl = Template(open(os.path.join(SITE, "templates", L, "article.html"), encoding="utf-8").read())
    return tpl.substitute(fields)


def build_list(arts, L, root):
    t = L10N[L]
    item = Template(open(os.path.join(SITE, "templates", L, "article-item.html"), encoding="utf-8").read())
    items = "".join(item.substitute(href=f'{d["id"]}/', title=e(txt(d["title"], L)), summary=e(txt(d["summary"], L)),
                                    published=d["published"], sample_html=('<span class="tag-sample">' + e(t["sample_tag"]) + "</span>") if d["sample"] else "")
                    for d in arts)
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": t["list_title"],
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": BASE + t["pre"] + f'articles/{d["id"]}/'} for i, d in enumerate(arts)]}
    tpl = Template(open(os.path.join(SITE, "templates", L, "articles.html"), encoding="utf-8").read())
    return tpl.substitute(lang=t["lang"], root=root, title=t["list_title"], summary=t["list_summary"],
                          canonical=BASE + t["pre"] + "articles/", alt_url=BASE + t["alt_pre"] + "articles/",
                          alt_lang=t["alt_lang"], alt_label=t["alt_label"], items_html=items,
                          jsonld=json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c"))


def main(out):
    src = os.path.join(HERE, "articles")
    arts = [json.load(open(os.path.join(src, f), encoding="utf-8")) for f in sorted(os.listdir(src)) if f.endswith(".json")]
    for L in ("en", "zh"):
        pre = L10N[L]["pre"]
        depth = "../" if L == "en" else "../../"
        os.makedirs(os.path.join(out, pre, "articles"), exist_ok=True)
        open(os.path.join(out, pre, "articles", "index.html"), "w", encoding="utf-8").write(build_list(arts, L, depth))
        for d in arts:
            p = os.path.join(out, pre, "articles", d["id"])
            os.makedirs(p, exist_ok=True)
            open(os.path.join(p, "index.html"), "w", encoding="utf-8").write(build_page(d, L, depth + "../"))


if __name__ == "__main__":
    # self-check: the axis top covers the data, and a template field missing would raise in substitute()
    assert nice_max(960) == (1000, 250) and nice_max(70) == (80, 20)
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(SITE))
    print("ok")
