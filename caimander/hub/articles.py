"""Articles of the hub (SPEC section 15.6): articles/<id>/article.json to pages with static SVG charts, in English and
Traditional Chinese. Written by the maintainers and not scanned for dangerous intent like a contribution, but every field
that reaches a page is escaped or checked first. The charts and tables come from the design in design/articles.md.
Standard library only."""
import html
import json
import math
import os
import re
import string

from ..files import read_regular
from . import game
from .hans import END, KEEP
from .site import ALT_LABEL, BuildError, _heading_html, _json, _read_template, MAX_TEMPLATE
from .. import i18n

# Keep the legend swatches in site/assets/site.css in sync. Letters and textures also identify groups.
COLOR = {"A": "#1749bd", "B": "#00796f", "C": "#6942bd"}
TEXTURE = {"A": None, "B": "hatch", "C": "dots"}

L10N = {
    "en": dict(lang="en", pre="", alt_pre="zh/", alt_lang="zh-Hant", alt_label="中文", stage="Stage", mean="Mean",
               run="Run", setup="Setup", agents="agents", agent="agent", sample_tag="Placeholder numbers",
               chart_note="Bars are the mean of each setup's runs; dots are the single runs.",
               data_link="Raw data", code_link="Code of setup", group_label="Setup",
               list_title="Research notes", swipe="Swipe the table sideways to see every column.", experiment_tag="Experiment", list_summary="Experiments and notes on running AI agent teams with caimander.",
               update_title="Update", related_title="Related articles",
               redo_title="Do it again yourself", redo_command="Commands of step %d", redo_need="What you need", redo_steps="Steps", redo_get="What you get",
               redo_differs="What will differ", redo_cannot="What cannot be done", level_full="Can be worked out again completely",
               level_differs="Can be done the same way; results will differ", level_partial="Only partly",
               published="Published", updated="Updated", by="By", model="Model", roles="Roles",
               table_caption="{m}: every run", show_numbers="Show the numbers", na="Does not apply", concurrent="Run at the same time",
               pilot="pilot", pilot_only_note="Each setup has only its pilot run so far. Each ring is that run; there is no mean, and one run cannot rank the setups.",
               pilot_label="pilot", pilot_note="Bars are the mean of each setup's runs after the pilot; filled dots are those runs. Hollow dots are the pilot run, which is not used as main evidence.",
               c_id="#", c_question="Question (original text)", c_before="Original assertion", c_after="Accepted after the change",
               c_verdict="Fable verdict and reason", c_check="Experimenter's check", c_none="No hidden test was changed.",
               c_notdone="What Fable did not do or check", pilot_summary_link="Numbers and test names (pilot-summary.json)",
               calc_tag="Calculation", calc_note="Bars are calculated from the assumptions; nothing was run.", calc_value="Calculated", value="Calculated value",
               setups_title="Setups", results_toc="Results", results_title="Results by stage", findings_title="What we saw",
               limits_title="Limits of this experiment", calc_setups_title="Placements compared", calc_results_title="Results by case",
               calc_findings_title="What the numbers say", calc_limits_title="Limits of this calculation", calc_caption="{m}: calculated values", calc_stage="Case",
               calc_setup="Way", calc_roles="Where the text is", calc_code_link="Script for way",
               corrections_toc="Corrections", corrections_title="Test corrections",
               corrections_lead="Hidden tests changed after the runs: what each one said, what it accepts now, and the reviewer's verdict."),
    "zh": dict(lang="zh-Hant", pre="zh/", alt_pre="", alt_lang="en", alt_label="English", stage="階段", mean="平均",
               run="第", setup="組別", agents="個 agent", agent="個 agent", sample_tag="示意數字",
               chart_note="長條是每組各次的平均，圓點是每一次的結果。",
               data_link="原始資料", code_link="程式碼：組", group_label="組",
               list_title="研究筆記", swipe="左右滑動表格，可以看到所有欄位。", experiment_tag="實驗", list_summary="用 caimander 帶 AI agent 團隊的實驗和筆記。",
               update_title="更新", related_title="相關文章",
               redo_title="自己重做一次", redo_command="步驟 %d 的指令", redo_need="需要什麼", redo_steps="步驟", redo_get="會得到什麼", redo_differs="哪些會不同",
               redo_cannot="做不到的部分", level_full="可完全重算", level_differs="可照做，結果會不同", level_partial="只能部分重做",
               published="發布", updated="更新", by="作者", model="模型", roles="角色",
               table_caption="{m}：每一次的結果", show_numbers="看數字", na="不適用", concurrent="同時執行",
               pilot="試跑", pilot_only_note="目前每組只有試跑。每個圓圈就是那一次的結果，沒有平均；只跑一次，不能拿來分高下。",
               pilot_label="試跑", pilot_note="長條是每組試跑以外各次的平均，實心點是那幾次的結果。空心點是試跑，不當主要證據。",
               c_id="#", c_question="題目（原文）", c_before="原本的斷言", c_after="修改後接受的範圍",
               c_verdict="Fable 判定與理由", c_check="實驗者對照", c_none="沒有修改任何隱藏測試。",
               c_notdone="Fable 沒做、沒驗的", pilot_summary_link="數字與測試名稱（pilot-summary.json）",
               calc_tag="試算", calc_note="長條是照假設算出來的值，沒有跑任何東西。", calc_value="算出", value="算出的值",
               setups_title="參加的組合", results_toc="各階段結果", results_title="各階段結果", findings_title="我們看到的",
               limits_title="這個實驗的限制", calc_setups_title="比較的放法", calc_results_title="各情況的結果",
               calc_findings_title="數字說什麼", calc_limits_title="這個試算的限制", calc_caption="{m}：算出的值", calc_stage="情況",
               calc_setup="放法", calc_roles="放在哪裡", calc_code_link="試算程式：放法",
               corrections_toc="測試修正", corrections_title="測試修正",
               corrections_lead="跑完之後改過的隱藏測試：原本怎麼寫、現在接受什麼，以及審查者的判定。"),
}

e = html.escape


def txt(v, L):
    return v[L] if isinstance(v, dict) else str(v)


def short(stage, L):
    return txt(stage, L).replace("：", ": ").partition(": ")[0]


def nice_max(v):
    """Top of a 4-step axis that covers v, on a 1/2/2.5/5 x 10^n step."""
    for step in sorted(a * m for a in (1, 2, 2.5, 5) for m in (1, 10, 100, 1000, 10000)):
        if step * 4 >= v:
            return step * 4, step
    return v, v / 4


def fmt(v, unit):
    if v is None:
        return "—"
    v = round(v, 1)
    s = f"{v:g}"
    if not unit:
        return s
    return f"{s}%" if unit == "%" else f"{s}{unit}" if unit == "k" else f"{s} {unit}"


def chart(m, stages, groups, L, uid, sample, pilot=0, calc=False):
    t = L10N[L]
    W, H, left, top, bottom = 460, 286, 50, 34, 54
    pw, ph = W - left - 12, H - top - bottom
    # a stage can be None: the measure does not apply there (regressions in stage 1)
    means = {g: [_mean(r, pilot) for r in m["runs"][g]] for g in groups}
    only = pilot_only(m, pilot)
    peak = max(max(max(r) for r in m["runs"][g] if r) for g in groups)
    ymax, step = (100, 25) if m.get("max") == 100 else nice_max(peak)
    # room for the longest axis label ("10 min" at the phone's larger text), so it is never cut at the left edge
    longest = max(len(fmt(i * step, m["unit"])) for i in range(int(round(ymax / step)) + 1))
    left = max(left, 14 + 10 * longest)
    pw = W - left - 12
    y = lambda v: top + ph - v / ymax * ph
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-labelledby="{uid}-t" class="chart">',
           f'<title id="{uid}-t">{e(txt(m["title"], L))}. {e(t["calc_note"] if calc else note(t, pilot, only))}</title><defs>',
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
        if not m["runs"][groups[0]][si]:
            out.append(f'<text x="{left + slot * si + slot / 2:.1f}" y="{top + ph - 8:.1f}" class="na">{e(t["na"])}</text>')
            out.append(f'<text x="{left + slot * si + slot / 2:.1f}" y="{top + ph + 38:.1f}" class="sl sn">{e(short(stages[si], L))}</text>')
            continue
        if only:  # no bar: a mean of pilot runs would look like evidence; a ring in the setup's colour per run
            pitch = 64  # wide enough that two value labels ("95.2%") never touch, also on a phone
            first = left + slot * si + slot / 2 - pitch * (len(groups) - 1) / 2
            for gi, g in enumerate(groups):
                cx0 = first + gi * pitch
                rs = m["runs"][g][si]
                for ri, rv in enumerate(rs):
                    cx = cx0 + (ri - (len(rs) - 1) / 2) * 7
                    out.append(f'<circle cx="{cx:.1f}" cy="{y(rv):.1f}" r="6" class="ring" stroke="{COLOR[g]}"><title>{g} · {e(txt(st, L))}: {e(t["pilot_label"])} {e(fmt(rv, m["unit"]))}</title></circle>')
                if len(rs) == 1:
                    out.append(f'<text x="{cx0:.1f}" y="{y(rs[0]) - 11:.1f}" class="vl">{e(fmt(rs[0], m["unit"]))}</text>')
                out.append(f'<text x="{cx0:.1f}" y="{top + ph + 22:.1f}" class="gl">{g}</text>')  # clear of a ring at 0
            out.append(f'<text x="{left + slot * si + slot / 2:.1f}" y="{top + ph + 42:.1f}" class="sl sn">{e(short(stages[si], L))}</text>')
            continue
        for gi, g in enumerate(groups):
            x = x0 + gi * (bw + gap)
            mv = means[g][si]
            yy, h = y(mv), top + ph - y(mv)
            r = min(4, h)
            fill = COLOR[g] if not TEXTURE[g] else f"url(#{uid}-{TEXTURE[g]})"
            # bar with rounded top corners, square at the baseline
            out.append(f'<path d="M{x:.1f},{top + ph:.1f} V{yy + r:.1f} Q{x:.1f},{yy:.1f} {x + r:.1f},{yy:.1f} H{x + bw - r:.1f} Q{x + bw:.1f},{yy:.1f} {x + bw:.1f},{yy + r:.1f} V{top + ph:.1f} Z" fill="{fill}"><title>{g} · {e(txt(st, L))}: {e(t["calc_value"] if calc else t["mean"])} {e(fmt(mv, m["unit"]))}</title></path>')
            for ri, rv in enumerate([] if calc else m["runs"][g][si]):          # a calculation has no runs to show as dots
                cx = x + bw / 2 + (ri - 1) * 6
                out.append(f'<circle cx="{cx:.1f}" cy="{y(rv):.1f}" r="4" class="run{" pilot" if ri < pilot else ""}"/>')
            out.append(f'<text x="{x + bw / 2:.1f}" y="{top + ph + 16:.1f}" class="gl">{g}</text>')
        # only "Stage N" under the axis; the names are in the stage key above the charts
        out.append(f'<text x="{left + slot * si + slot / 2:.1f}" y="{top + ph + 38:.1f}" class="sl sn">{e(short(stages[si], L))}</text>')
    tags = ([t["sample_tag"]] if sample else []) + ([t["concurrent"]] if m.get("concurrent") else [])
    if tags:
        out.append(f'<text x="{left}" y="14" class="smp">{e(" · ".join(tags))}</text>')
    out.append("</svg>")
    return "".join(out), means


def pilot_only(m, pilot):
    """True when every stage of this metric has nothing but pilot runs: then there is no mean to draw."""
    return pilot > 0 and all(len(r) == pilot for runs in m["runs"].values() for r in runs if r)


def note(t, pilot, only):
    return t["pilot_only_note"] if only else t["pilot_note"] if pilot else t["chart_note"]


def _mean(r, pilot=0):
    """Mean of a stage's runs without the leading pilot runs; None where the measure does not apply or only pilots ran."""
    main = (r or [])[pilot:]
    return sum(main) / len(main) if main else None


def table(m, stages, groups, means, L, sample=False, pilot=0, caveat="", calc=False, more=""):
    t = L10N[L]
    runs = len(next(r for r in m["runs"][groups[0]] if r))
    rl = (lambda i: f"{t['run']} {i}") if L == "en" else (lambda i: f"第 {i} 次")
    head = "".join(f'<th scope="col" class="pilot">{e(rl(i + 1))} ({e(t["pilot"])})</th>' if i < pilot else f'<th scope="col">{e(rl(i + 1))}</th>'
                   for i in range(runs))
    only = pilot_only(m, pilot)
    if calc:                                    # one value, neither a run number nor a mean
        head, only = f'<th scope="col">{e(t["value"])}</th>', True
    rows = []
    for si, st in enumerate(stages):
        for g in groups:
            cells = "".join(f"<td>{e(fmt(v, m['unit']))}</td>" for v in (m["runs"][g][si] or [None] * runs))
            mean = "" if only else f'<td><b>{e(fmt(means[g][si], m["unit"]))}</b></td>'
            rows.append(f'<tr><th scope="row">{e(txt(st, L))} · {g}</th>{cells}{mean}</tr>')
    cap = t["calc_caption" if calc else "table_caption"].format(m=txt(m["title"], L)) + (f' ({t["concurrent"]})' if L == "en" and m.get("concurrent") else f'（{t["concurrent"]}）' if m.get("concurrent") else "")
    if caveat:  # the limits stand beside the numbers, not only at the end of the article
        cap = caveat + (" " if L == "en" else "") + cap
    if sample:
        cap = t["sample_tag"] + ": " + cap
    return (f'<details class="numbers"><summary>{e(t["show_numbers"])}</summary><div class="tbl" tabindex="0" role="region" aria-label="{e(t["show_numbers"])}: {e(txt(m["title"], L))}"><table class="data"><caption>{e(cap)}</caption><thead><tr><th scope="col">{e(t["calc_stage" if calc else "stage"])} · {e(t["calc_setup" if calc else "setup"])}</th>{head}'
            f'{"" if only else "<th scope=" + chr(34) + "col" + chr(34) + ">" + e(t["mean"]) + "</th>"}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{more}</details>')


def _lines(v, L):
    """A text with ' | ' (or a full-width bar) in it is shown as separate lines; every part is escaped."""
    return "<br>".join(e(x) for x in re.split(r" \| |　｜", txt(v, L)))


def corrections(d, L):
    t = L10N[L]
    rows = d.get("corrections") or []
    if not rows:
        return f"<p>{e(t['c_none'])}</p>"
    # one labelled block per changed test, not a table: the cells are paragraphs, and six narrow columns
    # made rows screens tall and pushed the last column out of sight
    def block(k, body, cls=""):
        return f'<div class="{cls}"><dt>{e(t[k])}</dt><dd>{body}</dd></div>' if cls else f'<div><dt>{e(t[k])}</dt><dd>{body}</dd></div>'
    items = "".join(
        f'<li id="corr-{e(c["id"])}"><h3 class="cid">{e(c["id"])}</h3><dl>'
        + block("c_question", e(txt(c["question"], L)), "wide")
        + block("c_before", e(txt(c["before"], L))) + block("c_after", e(txt(c["after"], L)))
        + block("c_verdict", f'<b class="verdict">{e(txt(c["verdict"], L))}</b> {e(txt(c["reason"], L))}', "wide")
        + (block("c_check", _lines(c["check"], L), "wide check") if "check" in c else "")
        + "</dl></li>" for c in rows)
    out = f'<ol class="corr">{items}</ol>'
    if d.get("fable_not_done"):  # what the reviewer says it did not do stands under its table
        out += f'<h3>{e(t["c_notdone"])}</h3><p>{e(txt(d["fable_not_done"], L))}</p>'
    return out


def legend(d, L, ring=False, calc=False):
    t = L10N[L]
    items = []
    for g in d["groups"]:
        k = g["key"]
        n = g["agents"]
        who = f'{n} {t["agent"] if n == 1 else t["agents"]}' if L == "en" else f"{n} {t['agents']}"
        who = "" if calc else e(who) + " · "               # nobody ran in a calculation
        items.append(f'<li><span class="sw{" ring" if ring else ""} sw-{k}" aria-hidden="true"></span><b>{k}</b> {who}{e(txt(g.get("model_short", g["model"]), L))}</li>')
    return '<ul class="legend">' + "".join(items) + "</ul>"


ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
URL = re.compile(r"https://[^\s\"'<>]{1,300}")
KEY = re.compile(r"[a-z][a-z0-9-]{0,30}")
KINDS = ("experiment", "calculation", "game")  # a calculation: nothing was run; a game: one played game (game.py)
WRITTEN = ("game", "play")           # written section by section; "play" opens with a board to play on (site/assets/play.js)
REQUIRED = {"article": ("sample_html", "note_html", "reproduce_html"), "article-game": ("sample_html", "note_html"), "article-item": ("sample_html",)}  # a template cannot drop these markings
NOTE = {("game", "en"): "<b>One game, and not finished.</b> It does not show which model plays better, or how either model usually plays.",
        ("game", "zh"): "<b>只有一盤，而且沒下完。</b>不能說明哪個模型比較強，也不能代表它們平常的表現。",
        ("experiment", "en"): "<b>Small sample.</b> A few runs of one task: read this as one case, not a conclusion.",
        ("experiment", "zh"): "<b>樣本很小。</b>只是同一個任務跑了幾次：請當成一個案例看，不是定論。",
        ("calculation", "en"): "<b>A calculation, not an experiment.</b> No model was run; the numbers are worked out from assumptions.",
        ("calculation", "zh"): "<b>這是試算，不是實驗：</b>沒有跑任何模型，數字由假設算出。"}
NAMES = {"article": {"reproduce_html", "lead_html", "top_note_html", "tail_html", "tail_toc_html", "heading_html", "lang", "root", "og_image", "title", "summary", "canonical", "alt_url", "alt_lang", "alt_label", "jsonld", "published",
                     "updated", "author", "author_url", "sample_html", "question", "task", "measures", "fixed", "groups_html",
                     "charts_html", "findings_html", "limits_html", "links_html", "discuss_url", "note_html", "corrections_nav_html",
                     "corrections_block_html", "setups_title", "results_toc", "results_title", "findings_title", "limits_title"},
         "articles": {"lang", "root", "og_image", "title", "summary", "canonical", "alt_url", "alt_lang", "alt_label", "items_html", "jsonld"},
         "article-game": {"heading_html", "lang", "root", "og_image", "title", "summary", "canonical", "alt_url", "alt_lang", "alt_label", "jsonld", "published",
                          "updated", "author", "author_url", "lead_html", "sample_html", "note_html", "badge_html", "toc_html", "body_html", "discuss_url"},
         "article-item": {"href", "title", "title_html", "summary", "published", "sample_html"}}
NAMES["article-play"] = NAMES["article-game"]
SAMPLE = {"en": '<p class="note sample"><b>Placeholder numbers.</b> The experiment has not finished. Every number and chart on this page is made up to show the layout; real results replace them when the runs are done.</p>',
          "zh": '<p class="note sample"><b>示意數字。</b>實驗還沒跑完，這頁所有數字和圖表都是為了排版編的假數字，跑完後會換成真實結果。</p>'}
LANGS = (("en", ""), ("zh", "zh/"))


def _templates(folder, key):
    out = {}
    for name, allowed in NAMES.items():
        template = string.Template(_read_template(folder, key, name).decode("utf-8"))
        used = {m.group("named") or m.group("braced") for m in template.pattern.finditer(template.template)
                if m.group("named") or m.group("braced")}
        bad = sorted(used - allowed) or (["$"] if any(m.group("invalid") is not None for m in template.pattern.finditer(template.template)) else [])
        if bad:
            raise BuildError(i18n.t("hub.template_field", name=name + ".html", field=bad[0]))
        for field in REQUIRED.get(name, ()):
            if field not in used:
                raise BuildError(i18n.t("hub.template_must", name=name + ".html", field=field))
        out[name] = template
    return out


def _extras_ok(d):
    """What any kind of article may also give: the key points over the article, related articles, and what an update changed."""
    lines = lambda v, most: isinstance(v, list) and 0 < len(v) <= most and all(isinstance(x, str) for x in v)
    return (("tag" not in d or (isinstance(d["tag"], dict) and all(isinstance(d["tag"].get(k), str) for k, _ in LANGS)))
            and ("points" not in d or (isinstance(d["points"], dict) and all(lines(d["points"].get(k), 4) for k, _ in LANGS)))
            and ("related" not in d or (lines(d["related"], 6) and all(ID.fullmatch(x) for x in d["related"])))
            and ("update" not in d or (isinstance(d["update"], dict) and all(isinstance(d["update"].get(k), str) for k, _ in LANGS))))


def _bold(text):
    """Escaped, with bold as the one mark."""
    return e(text).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")


def _reproduce_ok(r):
    """Every article says how to do it again (docs/research-article.md): what is needed, the steps, what comes out, what will
    differ and what cannot be done, with one of three levels."""
    lines = lambda v: isinstance(v, dict) and all(isinstance(v.get(k), list) and all(isinstance(x, str) for x in v[k]) for k, _ in LANGS)
    return (isinstance(r, dict) and r.get("level") in ("full", "differs", "partial") and all(lines(r.get(k)) for k in ("need", "get", "differs", "cannot"))
            and isinstance(r.get("steps"), list) and len(r["steps"]) > 0
            and all(isinstance(x, dict) and all(isinstance(x.get(k), str) and x[k].strip() for k, _ in LANGS) and isinstance(x.get("run", ""), str)
                    for x in r["steps"]))


def reproduce(d, L):
    """The section "do it again" (#reproduce), after the limits."""
    t, r = L10N[L], d["reproduce"]
    items = lambda key: "<ul>%s</ul>" % "".join("<li>%s</li>" % _bold(x) for x in r[key][L]) if r[key][L] else ""
    part = lambda key: "<h3>%s</h3>%s" % (e(t["redo_" + key]), items(key)) if r[key][L] else ""
    def command(n, run):          # a block that scrolls sideways: it can be reached by keyboard, and each has its own name
        return ('<pre class="rerun" tabindex="0" role="region" aria-label="%s"><code>%s</code></pre>' % (e(t["redo_command"] % n), e(run))
                if run else "")

    steps = "".join("<li>%s%s</li>" % (_bold(x[L]), command(n, x.get("run"))) for n, x in enumerate(r["steps"], 1))
    return ('<h2 id="reproduce">%s</h2>\n<p><b>%s</b></p>\n%s<h3>%s</h3><ol>%s</ol>%s'
            % (e(t["redo_title"]), e(t["level_" + r["level"]]), part("need"), e(t["redo_steps"]), steps,
               "".join(part(k) for k in ("get", "differs", "cannot"))))


def _lead(d, L, summary, say=_bold):
    """The key points stand where the summary would, so they are read without scrolling; the summary stays the page's
    description. Without points, the summary. Under them, the way to "do it again"."""
    redo = '<p class="redo"><a href="#reproduce">%s</a></p>' % e(L10N[L]["redo_title"])
    if "points" not in d:
        return "<p>%s</p>%s" % (e(summary), redo)
    return '<ul class="points">%s</ul>%s' % ("".join("<li>%s</li>" % say(x) for x in d["points"][L]), redo)


def _tail(d, L, titles):
    """(the sections after the article's own: what an update changed, and related articles; their entries in the contents)."""
    t, body, toc = L10N[L], "", ""
    if "update" in d:
        body += '<h2 id="update">%s</h2>\n<p>%s</p>\n' % (t["update_title"], e(d["update"][L]))
        toc += '<li><a href="#update">%s</a></li>' % t["update_title"]
    links = "".join('<li><a href="../%s/">%s</a></li>' % (x, e(titles[x][L])) for x in d.get("related", []) if x in titles)
    if links:
        body += '<h2 id="related">%s</h2>\n<ul>%s</ul>\n' % (t["related_title"], links)
        toc += '<li><a href="#related">%s</a></li>' % t["related_title"]
    return body, toc


def _check(d, folder):
    """The fields that reach a page without e() or in a class, an id or a URL; anything else that is wrong raises when the
    page is made."""
    if isinstance(d, dict) and not (_extras_ok(d) and _reproduce_ok(d.get("reproduce"))):
        raise BuildError(i18n.t("hub.article_bad", name=_safe(folder)))
    if isinstance(d, dict) and d.get("kind") in WRITTEN:
        _check_game(d, folder)
        return
    ok = (isinstance(d, dict) and isinstance(d.get("id"), str) and ID.fullmatch(d["id"]) and d["id"] == folder
          and all(isinstance(d.get(k), str) and DATE.fullmatch(d[k]) for k in ("published", "updated"))
          and isinstance(d.get("sample"), bool) and isinstance(d.get("author"), str) and d.get("kind", "experiment") in KINDS
          and all(isinstance(d.get(k), str) and URL.fullmatch(d[k]) for k in ("author_url", "data_url"))
          and (d.get("pilot_summary_url") is None or (isinstance(d["pilot_summary_url"], str) and URL.fullmatch(d["pilot_summary_url"])))
          and isinstance(d.get("groups"), list) and d["groups"] and isinstance(d.get("metrics"), list)
          and len({g.get("key") for g in d["groups"] if isinstance(g, dict)}) == len(d["groups"])
          and len({m.get("key") for m in d["metrics"] if isinstance(m, dict)}) == len(d["metrics"])
          and all(_number(m.get("max", 1)) for m in d["metrics"] if isinstance(m, dict))
          and all(_numbers(m.get("runs")) for m in d["metrics"] if isinstance(m, dict))
          and all(isinstance(g, dict) and isinstance(g.get("key"), str) and len(g["key"]) == 1 and g["key"] in COLOR
                  and isinstance(g.get("code_url"), str) and URL.fullmatch(g["code_url"]) and isinstance(g.get("agents"), int)
                  for g in d["groups"])
          and all(isinstance(m, dict) and isinstance(m.get("key"), str) and KEY.fullmatch(m["key"]) for m in d["metrics"])
          and _pilot_ok(d) and _corrections_ok(d) and _calculation_ok(d))
    if not ok:
        raise BuildError(i18n.t("hub.article_bad", name=_safe(folder)))


def _check_game(d, folder):
    both = lambda v: isinstance(v, dict) and all(isinstance(v.get(k), str) for k, _ in LANGS)
    ok = (d.get("id") == folder and ID.fullmatch(folder) and d.get("sample") is False and isinstance(d.get("author"), str)
          and all(isinstance(d.get(k), str) and DATE.fullmatch(d[k]) for k in ("published", "updated"))
          and all(isinstance(d.get(k), str) and URL.fullmatch(d[k]) for k in ("author_url", "data_url"))
          and all(both(d.get(k)) for k in ("title", "summary", "question", "task"))
          and ("compare_with" not in d or (isinstance(d["compare_with"], str) and ID.fullmatch(d["compare_with"])))
          and both(d.get("badge")) and ("card" not in d or both(d["card"])) and all(both(n) for n in d.get("notes", {}).values())
          and all(isinstance(s, dict) and KEY.fullmatch(s["id"]) and both(s["title"]) and s.get("block") in (None, "player", "moves", "stats", "compare", "tokens", "rules", "next_rules", "hashes", "pairs", "pairs_illegal", "pairs_positions")
                  and all((URL.fullmatch(x["url"]) or re.fullmatch(r"\.\./[a-z0-9-]{1,48}/(#[a-z][a-z0-9-]{0,30})?", x["url"])) and both(x["text"])     # or another article
                          for x in s.get("links", []))
                  for s in d["sections"]))
    if not ok:
        raise BuildError(i18n.t("hub.article_bad", name=_safe(folder)))


CORR_ID = re.compile(r"C[0-9]{1,3}")


def _pilot_ok(d):
    """pilot_runs, if given, is a whole number no larger than the runs of any stage (all pilot: rings, no mean)."""
    p = d.get("pilot_runs", 0)
    if not isinstance(p, int) or isinstance(p, bool) or p < 0:
        return False
    return all(len(r) >= p for m in d["metrics"] if isinstance(m, dict) and isinstance(m.get("runs"), dict)
               for runs in m["runs"].values() if isinstance(runs, list) for r in runs if r)


def _corrections_ok(d):
    rows = d.get("corrections", [])
    return isinstance(rows, list) and len(rows) <= 50 and len({c.get("id") for c in rows if isinstance(c, dict)}) == len(rows) and all(
        isinstance(c, dict) and isinstance(c.get("id"), str) and CORR_ID.fullmatch(c["id"])
        and all(isinstance(c.get(k), (str, dict)) for k in ("question", "before", "after", "verdict", "reason")) for c in rows)


def _calculation_ok(d):
    """A calculation has one value for each group and stage, no pilot and no corrected tests."""
    if d.get("kind") != "calculation":
        return True
    return not d.get("pilot_runs") and not d.get("corrections") and all(
        stage is None or len(stage) == 1 for m in d["metrics"] for runs in m["runs"].values() for stage in runs)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _numbers(value):
    """Every leaf of the runs of a metric is a finite number (or None for a stage that does not apply)."""
    if value is None:
        return True
    if isinstance(value, dict):
        return all(_numbers(v) for v in value.values())
    if isinstance(value, list):
        return all(_numbers(v) for v in value)
    return _number(value)


def _refuse_constant(name):
    raise ValueError(name)  # Infinity, -Infinity, NaN


def _safe(text):
    return re.sub(r"[^A-Za-z0-9._\-]", "?", str(text))[:60]


def _marked(value):
    """In the article's source a text quoted as it was written stands between ⟦ and ⟧."""
    if isinstance(value, dict):
        return {k: _marked(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_marked(v) for v in value]
    return value.replace("⟦", KEEP).replace("⟧", END) if isinstance(value, str) else value


def load(folder):
    """[article dicts] from <folder>/<id>/article.json, in id order; [] when the folder is not there."""
    if not os.path.isdir(folder):
        return []
    found = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name, "article.json")
        if not os.path.isdir(os.path.join(folder, name)):
            continue
        try:
            data = _marked(json.loads(read_regular(path, 512 * 1024).decode("utf-8"), parse_constant=_refuse_constant))
        except (OSError, ValueError):
            raise BuildError(i18n.t("hub.article_bad", name=_safe(name)))
        try:
            _check(data, name)
            if data.get("kind") == "game":
                data["game"] = game.load(os.path.join(folder, name, "game.json"))
                if not game.check(data["game"]):
                    raise ValueError("game")
                if "compare_with" in data:
                    data["game"]["other"] = game.load(os.path.join(folder, data["compare_with"], "game.json"))
                    if not game.check(data["game"]["other"]):
                        raise ValueError("other game")
                # the {numbers} of the fields every output uses (pages, lists, the files for AI) are filled in here, once
                for L, _ in LANGS:
                    named = game.values(data["game"], L)
                    for k in ("title", "summary", "card", "question", "task"):
                        if k in data:
                            data[k][L] = data[k][L].format_map(named)
                    if "limits" in data:
                        data["limits"][L] = [x.format_map(named) for x in data["limits"][L]]
                source = read_regular(os.path.join(folder, name, "game.json"), 1024 * 1024).decode("utf-8")
                data["files"] = {"game.json": source, "record.txt": "\ufeff" + game.record_text(data["game"], data["title"]["zh"].format_map(
                    game.values(data["game"], "zh")))}
        except (OSError, TypeError, KeyError, ValueError, AttributeError):  # a value of the wrong kind where a list or a number belongs
            raise BuildError(i18n.t("hub.article_bad", name=_safe(name)))
        found.append(data)
    return found


def build_page(d, L, templates, repo, base, titles):
    t = L10N[L]
    prefix = dict(LANGS)[L]
    other = dict(LANGS)["zh" if L == "en" else "en"]
    groups = [g["key"] for g in d["groups"]]
    calc = d.get("kind") == "calculation"
    figs, marks = [], {}
    for m in d["metrics"]:
        uid = "%s-%s" % (d["id"], m["key"])
        pilot = d.get("pilot_runs", 0)
        caveat = txt(d["caveat"], L) if d.get("caveat") else ""
        svg, means = chart(m, d["stages"], groups, L, uid, d["sample"], pilot, calc)
        sp = "" if L == "zh" else " "
        # the limits come first, beside the numbers, not only at the end of the article
        only = pilot_only(m, pilot)
        cap = f'<b class="caveat">{e(caveat)}</b>' if caveat else ""
        marks[t["calc_note"] if calc else note(t, pilot, only)] = None
        more = f'<p>{e(txt(m["note"], L))}</p>' if m.get("note") else ""
        ctag = f' <span class="tag-concurrent">{e(t["concurrent"])}</span>' if m.get("concurrent") else ""
        figs.append(f'<figure class="fig{" is-sample" if d["sample"] else ""}" aria-labelledby="{uid}-h"><h3 id="{uid}-h">{e(txt(m["title"], L))}{ctag}</h3>'
                    f'{legend(d, L, only, calc)}{svg}{"<figcaption>" + cap + "</figcaption>" if cap else ""}{table(m, d["stages"], groups, means, L, d["sample"], pilot, caveat, calc, more)}</figure>')
    agents = (lambda g: "") if calc else (lambda g: f'<td>{g["agents"]}</td>')          # nobody ran in a calculation
    model = (lambda g: "") if calc else (lambda g: f'<td>{e(txt(g["model"], L))}</td>')
    code_link = t["calc_code_link" if calc else "code_link"]
    grows = "".join(f'<tr><th scope="row"><span class="sw sw-{g["key"]}" aria-hidden="true"></span>{g["key"]}</th>{agents(g)}'
                    f'{model(g)}<td>{e(txt(g["roles"], L))}</td><td><a href="{e(g["code_url"])}">{e(code_link)} {g["key"]}</a></td></tr>'
                    for g in d["groups"])
    hdr = ("<tr><th scope=\"col\">Setup</th><th scope=\"col\">Agents</th><th scope=\"col\">Model</th><th scope=\"col\">Roles</th><th scope=\"col\">Code</th></tr>" if L == "en"
           else "<tr><th scope=\"col\">組別</th><th scope=\"col\">agent 數</th><th scope=\"col\">模型</th><th scope=\"col\">角色</th><th scope=\"col\">程式碼</th></tr>")
    if calc:
        hdr = ('<tr><th scope="col">%s</th><th scope="col">%s</th><th scope="col">%s</th></tr>'
               % (t["calc_setup"], t["calc_roles"], "Code" if L == "en" else "程式碼"))
    links = (f'<li><a href="{e(d["data_url"])}">{e(t["data_link"])}</a></li>' +
             (f'<li><a href="{e(d["pilot_summary_url"])}">{e(t["pilot_summary_link"])}</a></li>' if d.get("pilot_summary_url") else "") +
             "".join(f'<li><a href="{e(g["code_url"])}">{e(code_link)} {g["key"]}</a></li>' for g in d["groups"]))
    canonical = "%s/%sarticles/%s/" % (base, prefix, d["id"])
    sample_mark = t["sample_tag"] + ". " if d["sample"] else ""
    said = calc and t["calc_tag"].lower() in txt(d["title"], L).lower()      # the title says "calculation" itself
    mark = sample_mark + (t["calc_tag"] + (". " if L == "en" else "。") if calc else "")  # the same sentence in the meta description, the headline and the table captions
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": (sample_mark if said else mark) + txt(d["title"], L), "description": mark + txt(d["summary"], L),
          "inLanguage": t["lang"], "datePublished": d["published"], "dateModified": d["updated"],
          "author": {"@type": "Person", "name": d["author"], "url": d["author_url"]},
          "image": base + "/assets/og.png", "mainEntityOfPage": canonical, "isAccessibleForFree": True}
    stagekey = "".join(f"<li><b>{e(short(st, L))}</b> {e(txt(st, L).replace('：', ': ').partition(': ')[2])}</li>" for st in d["stages"])
    fields = dict(
        heading_html=_heading_html(txt(d["title"], L)),
        lang=t["lang"], root="../" * (3 if prefix else 2), og_image=base + "/assets/og.png", title=e(txt(d["title"], L)), summary=e(mark + txt(d["summary"], L)),
        lead_html=_lead(d, L, mark + txt(d["summary"], L)),
        top_note_html="" if "points" in d else '<p class="note warn">%s</p>' % NOTE[(d.get("kind", "experiment"), L)],
        canonical=canonical, alt_url="%s/%sarticles/%s/" % (base, other, d["id"]), alt_lang=t["alt_lang"], alt_label=ALT_LABEL[t["lang"]],
        jsonld=_json(ld), published=d["published"], updated=d["updated"], author=e(d["author"]), author_url=e(d["author_url"]),
        sample_html=SAMPLE[L] if d["sample"] else "", question=e(txt(d["question"], L)), task=e(txt(d["task"], L)),
        measures=e(txt(d["measures"], L)), fixed=e(txt(d["fixed"], L)),
        groups_html=("" if calc else '<p class="swipe">%s</p>' % e(t["swipe"])) + f'<div class="tbl" tabindex="0" role="region" aria-labelledby="setups"><table class="data cfg"><thead>{hdr}</thead><tbody>{grows}</tbody></table></div>',
        charts_html='<ol class="stagekey">' + stagekey + "</ol>" + "".join("<p>%s</p>" % e(x) for x in marks) + "".join(figs),
        note_html='<p class="note warn">%s</p>' % NOTE[(d.get("kind", "experiment"), L)],
        corrections_nav_html="" if calc else '<li><a href="#corrections">%s</a></li>' % t["corrections_toc"],
        corrections_block_html="" if calc else '<h2 id="corrections">%s</h2>\n<p>%s</p>\n%s' % (
            t["corrections_title"], t["corrections_lead"], corrections(d, L)),
        results_toc=t["calc_results_title" if calc and L == "zh" else "results_toc"],
        **{k: t[("calc_" if calc else "") + k] for k in ("setups_title", "results_title", "findings_title", "limits_title")},
        reproduce_html=reproduce(d, L),
        findings_html="".join(f"<li>{e(x)}</li>" for x in d["findings"][L]),
        limits_html="".join(f"<li>{e(x)}</li>" for x in d.get("limits", {}).get(L, [])), links_html=links,
        discuss_url="https://github.com/%s/discussions?discussions_q=%s" % (repo, d["id"]))
    fields["tail_html"], fields["tail_toc_html"] = _tail(d, L, titles)
    page = templates["article"].substitute(fields)
    if d["sample"]:  # numbers made up for the layout are not for a search engine
        page = page.replace("</head>", '<meta name="robots" content="noindex">\n</head>', 1)
    return page


def build_game(d, L, templates, repo, base, titles):
    t, prefix = L10N[L], dict(LANGS)[L]
    other = dict(LANGS)["zh" if L == "en" else "en"]
    data = d["game"]
    named = game.values(data, L)                       # the numbers and moves a text names come from game.json
    say = lambda text: e(text.format_map(named)).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")   # bold is the one mark
    canonical = "%s/%sarticles/%s/" % (base, prefix, d["id"])
    body, toc, redone = [], [], False

    def redo():
        toc.append('<li><a href="#reproduce">%s</a></li>' % e(t["redo_title"]))
        body.append(reproduce(d, L))
        return True

    for s in d["sections"]:
        toc.append('<li><a href="#%s">%s</a></li>' % (s["id"], e(s["title"][L])))
        body.append('<h2 id="%s">%s</h2>' % (s["id"], _heading_html(s["title"][L])))
        body += ["<p>%s</p>" % say(x) for x in s.get("p", {}).get(L, [])]
        if s.get("list"):
            body.append("<ul>%s</ul>" % "".join("<li>%s</li>" % say(x) for x in s["list"][L]))
        body += [game.example(data, L, n) for n in s.get("positions", [])]
        if s.get("block") == "player":
            body.append(game.player(data, L))
            body.append(game.download_links(d["files"], L, "%sarticles/%s/" % ("../" * (3 if prefix else 2), d["id"]),
                                            data.get("download_note", {}).get(L)))
        elif s.get("block") == "moves":
            body.append(game.move_list(data, L, d.get("notes", {})))
        elif s.get("block") == "stats":
            body.append(game.stats_table(data, L))
        elif s.get("block") == "compare":
            body.append(game.compare_table(data, L))
        elif s.get("block") == "tokens":
            body.append(game.token_table(data, L))
        elif s.get("block") == "rules":
            body.append(game.full_text(data["rules"], game.WORDS[L]["full_rules"], L))
        elif s.get("block") == "next_rules":
            body.append(game.full_text(data["next_rules"].split("\n"), game.WORDS[L]["full_next"], L))
        elif s.get("block") in ("pairs", "pairs_illegal"):
            body.append('<p class="swipe">%s</p>' % e(t["swipe"]))
            body.append(game.pairs_table(data, L, "all" if s["block"] == "pairs" else "without_illegal", s["title"][L]))
        elif s.get("block") == "pairs_positions":
            body.append(game.pairs_positions(data, L))
        elif s.get("block") == "hashes":
            body.append(game.hash_table(data, L))
        if s.get("links"):
            body.append("<ul>%s</ul>" % "".join('<li><a href="%s">%s</a></li>' % (e(x["url"]), e(x["text"][L])) for x in s["links"]))
        if s["id"] in ("limits", "cannot") and not redone:
            redone = redo()
    title, summary = d["title"][L].format_map(named), d["summary"][L].format_map(named)
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": title, "description": summary, "inLanguage": t["lang"],
          "datePublished": d["published"], "dateModified": d["updated"], "author": {"@type": "Person", "name": d["author"], "url": d["author_url"]},
          "image": base + "/assets/og.png", "mainEntityOfPage": canonical, "isAccessibleForFree": True}
    if not redone:
        redo()
    tail, tail_toc = _tail(d, L, titles)
    body.append(tail)
    toc.append(tail_toc)
    return templates["article-game"].substitute(
        lead_html=_lead(d, L, summary, say),
        heading_html=_heading_html(title), lang=t["lang"], root="../" * (3 if prefix else 2), og_image=base + "/assets/og.png",
        title=e(title), summary=e(summary), canonical=canonical, alt_url="%s/%sarticles/%s/" % (base, other, d["id"]),
        alt_lang=t["alt_lang"], alt_label=ALT_LABEL[t["lang"]], jsonld=_json(ld), published=d["published"], updated=d["updated"],
        author=e(d["author"]), author_url=e(d["author_url"]), sample_html="", note_html="" if "points" in d else '<p class="note warn">%s</p>' % NOTE[("game", L)],
        toc_html="".join(toc), badge_html='<p><span class="tag-sample">%s</span></p>' % say(d["badge"][L]), body_html="\n".join(body), discuss_url="https://github.com/%s/discussions?discussions_q=%s" % (repo, d["id"]))


def build_play(d, L, templates, repo, base, titles):
    t, prefix = L10N[L], dict(LANGS)[L]
    other = dict(LANGS)["zh" if L == "en" else "en"]
    canonical = "%s/%sarticles/%s/" % (base, prefix, d["id"])
    body, toc = [], []
    for s in d["sections"]:
        toc.append('<li><a href="#%s">%s</a></li>' % (s["id"], e(s["title"][L])))
        body.append('<h2 id="%s">%s</h2>' % (s["id"], _heading_html(s["title"][L])))
        body += ["<p>%s</p>" % _bold(x) for x in s.get("p", {}).get(L, [])]
        if s.get("links"):
            body.append("<ul>%s</ul>" % "".join('<li><a href="%s">%s</a></li>' % (e(x["url"]), e(x["text"][L])) for x in s["links"]))
    toc.append('<li><a href="#reproduce">%s</a></li>' % e(t["redo_title"]))
    body.append(reproduce(d, L))
    tail, tail_toc = _tail(d, L, titles)
    body.append(tail)
    title, summary = d["title"][L], d["summary"][L]
    ld = {"@context": "https://schema.org", "@type": "Article", "headline": title, "description": summary, "inLanguage": t["lang"],
          "datePublished": d["published"], "dateModified": d["updated"], "author": {"@type": "Person", "name": d["author"], "url": d["author_url"]},
          "image": base + "/assets/og.png", "mainEntityOfPage": canonical, "isAccessibleForFree": True}
    return templates["article-play"].substitute(
        lead_html=_lead(d, L, summary), heading_html=_heading_html(title), lang=t["lang"], root="../" * (3 if prefix else 2),
        og_image=base + "/assets/og.png", title=e(title), summary=e(summary), canonical=canonical,
        alt_url="%s/%sarticles/%s/" % (base, other, d["id"]), alt_lang=t["alt_lang"], alt_label=ALT_LABEL[t["lang"]], jsonld=_json(ld),
        published=d["published"], updated=d["updated"], author=e(d["author"]), author_url=e(d["author_url"]), sample_html="",
        note_html="", toc_html="".join(toc + [tail_toc]), badge_html='<p><span class="tag-sample">%s</span></p>' % e(d["badge"][L]),
        body_html="\n".join(body), discuss_url="https://github.com/%s/discussions?discussions_q=%s" % (repo, d["id"]))


def build_list(arts, L, templates, base):
    t = L10N[L]
    prefix = dict(LANGS)[L]
    other = dict(LANGS)["zh" if L == "en" else "en"]

    arts = sorted(arts, key=lambda d: (d["published"], d["id"]), reverse=True)     # newest first

    def labels(d):
        sample = '<span class="tag-sample">%s</span>' % e(t["sample_tag"]) if d["sample"] else ""
        if d.get("kind") == "calculation":
            return sample + '<span class="tag-sample">%s</span>' % e(t["calc_tag"])
        return sample + '<span class="tag">%s</span>' % e(d["tag"][L] if "tag" in d else game.WORDS[L]["tag"] if d.get("kind") == "game" else t["experiment_tag"])

    items = "".join(templates["article-item"].substitute(
        href=d["id"] + "/", title=e(txt(d["title"], L)), title_html=_heading_html(txt(d["title"], L)), summary=e(txt(d.get("card", d["summary"]), L)), published=d["published"],
        sample_html=labels(d)) for d in arts)
    ld = {"@context": "https://schema.org", "@type": "ItemList", "name": t["list_title"],
          "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": "%s/%sarticles/%s/" % (base, prefix, d["id"])}
                              for i, d in enumerate(arts)]}
    return templates["articles"].substitute(
        lang=t["lang"], root="../" * (2 if prefix else 1), og_image=base + "/assets/og.png", title=t["list_title"], summary=t["list_summary"],
        canonical="%s/%sarticles/" % (base, prefix), alt_url="%s/%sarticles/" % (base, other), alt_lang=t["alt_lang"],
        alt_label=ALT_LABEL[t["lang"]], items_html=items, jsonld=_json(ld))


def _title(d, L):
    """The title as its page shows it (a game's may name numbers of its record)."""
    return txt(d["title"], L).format_map(game.values(d["game"], L)) if d.get("kind") == "game" else txt(d["title"], L)


def pages(arts, templates_dir, repo, base):
    """({relative path: page text}, {relative path: date}, {paths to leave out of the sitemap}) for every article and the two
    list pages. A page of made-up numbers (sample) is noindex and not in the sitemap; neither is the list when every article is one."""
    out, dated, skip = {}, {}, set()
    if not arts:
        return out, dated, skip
    all_sample = all(d["sample"] for d in arts)
    titles = {d["id"]: {L: _title(d, L) for L, _ in LANGS} for d in arts}
    for L, prefix in LANGS:
        try:
            templates = _templates(templates_dir, L)
            out[prefix + "articles/index.html"] = build_list(arts, L, templates, base)
            if all_sample:
                out[prefix + "articles/index.html"] = out[prefix + "articles/index.html"].replace(
                    "</head>", '<meta name="robots" content="noindex">\n</head>', 1)
                skip.add(prefix + "articles/index.html")
            for d in arts:
                rel = "%sarticles/%s/index.html" % (prefix, d["id"])
                out[rel] = {"game": build_game, "play": build_play}.get(d.get("kind"), build_page)(d, L, templates, repo, base, titles)
                dated[rel] = d["updated"]
                if d["sample"]:
                    skip.add(rel)
                    del dated[rel]
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError):
            raise BuildError(i18n.t("hub.article_bad", name="*"))
    return out, dated, skip
