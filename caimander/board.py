"""HTML pages from collected data and read-only observations."""
import hashlib
import html
import os
import unicodedata
from datetime import date, datetime
from functools import lru_cache
from typing import Callable, Dict, FrozenSet, NamedTuple, Optional, Tuple, Union

from .i18n import clock, lang, t, tokens, total as week_total, weekday_day, when as weekday_when
from .config import BOARD_VIEWS
from .guard import core
from . import waiting as waits
from .mask import mask
from .spec import ask_hash

with open(os.path.join(os.path.dirname(__file__), "board.css"), encoding="utf-8") as _f:
    CSS = _f.read()

# (status, css letter)
SECTIONS = (("waiting", "w"), ("doing", "d"), ("todo", "t"), ("done", "f"))
# state -> (css class of the dot, i18n key)
STATE = {"working": ("working", "state.working"), "idle": ("idle", "state.idle"),
         "blocked": ("blocked", "state.blocked"), "done": ("idle", "state.done"),
         None: ("na", "state.unknown")}
ERRORS = ("bad", "unsupported", "missing")
TITLE_WIDTH = 38  # SPEC 2: a wide character counts as two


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
    skills: Dict[str, dict] = {}  # project -> {feature or None: {skill: uses}}, last 7 days, this machine
    thresholds: Tuple[int, int, int] = (80, 100, 110)  # the guard's warn / stop prompts / stop tools, percent
    guard: bool = False                 # the guard is on: levels are shown instead of the plain budget bar
    new_agents: Tuple[Tuple[str, str], ...] = ()  # (agent, project) the guard took on within the last day
    guard_stale: Optional[int] = None   # seconds since its data was last made, when that is too long ago
    cards: Dict[str, dict] = {}   # "project/card" -> {used, budget, ai}: only cards with a budget or a suggested tool
    pools: Tuple[dict, ...] = ()  # quota pools of the config, this week (usage.report.pools_table)
    agents: Dict[str, int] = {}   # per agent name, this week, counted tokens: for guard.agent_budgets
    agent_budgets: Dict[str, int] = {}  # guard.agent_budgets of the config: agent name -> weekly tokens
    agent_projects: Dict[str, Dict[str, int]] = {}  # agent name -> project -> this week's counted tokens
    worktrees_truncated: int = 0   # git worktrees that did not fit in the guard's list (at most 100 for a project)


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
                t = dict(t, agent=a.agent, machine=a.machine, local=bool(a.directory))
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


class Ask(NamedTuple):
    """What a page needs to show the answer forms (SPEC 13.1). Pages made without one (a static file) show no forms."""
    action: str                    # where the forms post: "<base>answer"
    token: Optional[Union[str, Callable]]           # the one-time token of this page view; None: this reader cannot answer here
    read: Callable                 # (agent, card) -> the answer record or None
    page: str = ""                 # "" on the overview, else the name of the project page
    errors: dict = {}              # (agent, card) -> {"typed" or "other": (the text kept, the message)}


def askable(ask, task):
    """A waiting card of this machine's agents that asks something, on a page that can post: the only kind with a form."""
    return ask is not None and bool(task.get("ask")) and bool(task.get("local"))


def answer_of(ask, task):
    """The answer record of a waiting card, only when it was given to the question the card asks now."""
    if not askable(ask, task):
        return None
    record = ask.read(task["agent"], task["id"])
    return record if record and record["q"] == ask_hash(task) else None


def by_answer(tasks, ask):
    """Waiting cards, the unanswered ones first."""
    return sorted(tasks, key=lambda task: answer_of(ask, task) is not None)


def unanswered(tasks, ask):
    return sum(answer_of(ask, task) is None for task in tasks)


def _hidden(task, ask):
    return "".join('<input type="hidden" name="%s" value="%s">' % (name, html.escape(value, quote=True))
                   for name, value in (("t", ask.token() if callable(ask.token) else ask.token), ("card", task["id"]), ("agent", task["agent"]), ("page", ask.page),
                                       ("q", ask_hash(task))))


def _text_form(task, ask, field, other=False, value="", error=None):
    """The box: a `text` ask, or the one under "Other". The hint (the agent's words) and the limit both describe it."""
    box = task["ask"]["text"] or {}
    limit = 500 if other else box["max"]
    hint = "" if other else box["hint"]
    described = " ".join(filter(None, [hint and field + "-h", field + "-n", error and field + "-e"]))
    return ('<form method="post" action="%s">%s%s<label for="%s">%s</label>%s%s'
            '<textarea id="%s" name="text" maxlength="%d" rows="3" aria-describedby="%s"%s>%s</textarea>'
            '<div class="ak-f"><span class="ak-n" id="%s-n">%s</span><button type="submit">%s</button></div></form>') % (
        html.escape(ask.action, quote=True), _hidden(task, ask),
        '<input type="hidden" name="option" value="other">' if other else "", field, t("ask.yours"),
        '<p class="ak-h" id="%s-h">%s</p>' % (field, e(hint)) if hint else "",
        '<p class="ak-e" id="%s-e">%s</p>' % (field, html.escape(error)) if error else "",
        field, limit, described, ' aria-invalid="true" autofocus' if error else "", html.escape(value),
        field, t("ask.limit", max=limit), t("ask.send"))


def field_id(task, project, ask):
    """An id on the overview carries the project, since two projects may use the same card id."""
    card_id = task["id"] or task["anonymous"]
    if ask and ask.page:
        project = ""
    if project and "anchor" in task:
        return task["anchor"]
    if mask(card_id) != card_id or mask(project) != project:
        # A key-shaped name must not become visible through a fragment.
        return "ak-:" + hashlib.sha256((project + "/" + card_id).encode()).hexdigest()[:20]
    if not project:
        return "ak-" + card_id
    return "ak-" + project + "-" + card_id


def ask_area(task, ask, project, now):
    """The answer area of a waiting card that has an `ask`: read-only options, forms or a receipt."""
    question, who_ = task["ask"], e(task["agent"])
    record = answer_of(ask, task)
    if record:
        try:
            when = clock(datetime.fromisoformat(record["at"]), now)
        except ValueError:
            when = ""
        if record.get("option") and record["option"] != "other":
            label = next((o["label"] for o in question["options"] or () if o["id"] == record["option"]), "")
            line = t("ask.chose", label=e(label), sep=t("sep.dot"), time=when)
        elif ask.token is None:
            line = t("board.typed")
        else:
            line = t("ask.wrote", text=e(record.get("text", ""), 60), sep=t("sep.dot"), time=when)
        out = '<p class="ak-a">%s</p>' % line
        if question["kind"]:
            out += '<p class="ak-a">%s</p>' % t("ask.done_twice", who=who_)
        if record["untold"]:
            out += '<p class="ak-x"><b>%s</b>%s<code>%s</code></p>' % (
                t("ask.lost"), t("ask.lost_how", who=who_), html.escape(t("ask.lost_line", id=task["id"])))
        return '<div class="ak">%s</div>' % out
    if not askable(ask, task) or ask.token is None:
        options = "".join("<li>%s</li>" % e(o["label"]) for o in question["options"] or ())
        where = t("ask.remote", who=who_) if task.get("local") else t("ask.terminal", who=e(who(task)))
        return '<div class="ak">%s<p class="ak-h">%s</p></div>' % (
            "<ul>%s</ul>" % options if options else "", where)
    fid = "field:" + field_id(task, project, ask) + ":"
    kept = ask.errors.get((task["agent"], task["id"]), {})
    out = []
    if kept.get("pick"):
        out.append('<p class="ak-e" role="alert" tabindex="-1" autofocus>%s</p>' % html.escape(kept["pick"]))
    if question["kind"]:
        out.append('<p class="ak-2"><b>%s</b>%s</p>' % (
            t("ask.twice_tag"), t("ask.twice", kind=t("kind." + question["kind"]), who=who_)))
    if question["options"] is not None:
        buttons = "".join('<button type="submit" name="option" value="%s">%s</button>' % (
            html.escape(o["id"], quote=True), e(o["label"])) for o in question["options"])
        out.append('<form method="post" action="%s">%s<fieldset><legend>%s</legend><div class="ak-o">%s</div></fieldset></form>' % (
            html.escape(ask.action, quote=True), _hidden(task, ask), t("ask.pick"), buttons))
        other = kept.get("other")
        out.append('<details class="ak-y"%s><summary>%s</summary>%s</details>' % (
            " open" if other else "", t("ask.other"),
            _text_form(task, ask, fid + "-o", True, *(other or ("", None)))))
    else:
        out.append(_text_form(task, ask, fid, False, *(kept.get("typed") or ("", None))))
    out.append('<p class="ak-h">%s</p>' % t("ask.goes", who=who_))
    return '<div class="ak">%s</div>' % "".join(out)


def cut(text, width):
    """text, or its start plus "…", at most width columns wide."""
    used, end = 0, 0
    for i, char in enumerate(text):
        used += 2 if unicodedata.east_asian_width(char) in "WF" else 1
        if used > width:
            return text[:end] + "…"
        if used < width:
            end = i + 1
    return text


def e(text, width=None):
    """Every string from data goes through here: mask, cut, escape."""
    text = mask(str(text))
    return html.escape(cut(text, width) if width else text)


def who(item):
    return "%s @ %s" % (item["agent"], item["machine"])


def budget_bar(name, budget, usage, big=False):
    classes = "bud big" if big else "bud"
    used = None if usage is None or name in usage.unreadable else usage.projects.get(name, 0)
    if budget is None or used is None:
        left = t("budget.unreadable") if used is None else t("budget.used", used=tokens(used))
        right = t("budget.none") if budget is None else t("budget.limit", limit=tokens(budget))
        return '<div class="%s none"><span>%s%s%s</span></div>' % (classes, left, t("sep.dot"), right)
    percent = used * 100 / budget
    level = "over" if percent > 100 else "warn" if percent >= 80 else "ok"
    return ('<div class="%s %s"><div class="bl"><span>%s <b>%d%%</b></span><span>%s / %s</span></div>'
            '<span class="bt" role="img" aria-label="%s"><meter aria-hidden="true" max="100" value="%.1f"></meter></span>'
            '</div>') % (classes, level, t("budget." + level), round(percent), tokens(used), tokens(budget),
                         t("budget.aria", percent=round(percent)), min(percent, 100))


GUARD_CLASS = {core.ALLOW: "g-ok", core.WARN: "g-warn", core.BLOCK_PROMPT: "g-hold", core.BLOCK_TOOL: "g-stop"}


def ago(seconds):
    if seconds < 0:  # data dated in the future: the clock is wrong, not "minus 5 minutes"
        return t("age.off")
    minutes = seconds // 60
    return t("age.minutes", n=minutes) if minutes < 60 else t("age.hours", n=minutes // 60) if minutes < 2880 \
        else t("age.days", n=minutes // 1440)


def guard_level(usage, used, budget, reminder=False):
    """(class, label, percent): the same comparison the hook makes, so a level shown is a level enforced.

    No budget is g-none and old guard data is g-stale, whatever the number was. reminder: a budget the agent
    wrote itself, which never goes past a warning."""
    if not budget:
        return "g-none", t("guard.none"), None
    percent = used * 100 // budget
    if usage.guard_stale is not None:
        return "g-stale", t("guard.stale", age=ago(usage.guard_stale)), percent
    decision = core.decide(used, budget, 0, 0, core.Thresholds(*usage.thresholds))
    if reminder and decision in (core.BLOCK_PROMPT, core.BLOCK_TOOL):  # past its own budget: said as it is
        return "g-warn", t("guard.self_over", p=percent), percent
    css = GUARD_CLASS[decision]
    return css, t("guard." + css[2:], p=percent), percent


def guard_item(usage, project, card_id):
    """{used, budget, ai, self} of a card while the guard is on, else None."""
    return usage.cards.get("%s/%s" % (project, card_id)) if usage and usage.guard and card_id else None


def card_guard(usage, project, card_id):
    """The line under a card's title: level, suggested AI and budget. "" when the guard is off or the card has neither."""
    item = guard_item(usage, project, card_id)
    if not item:
        return ""
    budget = item["budget"] or item["own"]
    css, label, _ = guard_level(usage, item["used"], budget, reminder=item["self"])
    parts = ([t("guard.suggest", ai=e(item["ai"]))] if item["ai"] else []) + [
        t("guard.budget", used=tokens(item["used"]), limit=tokens(budget)) if budget
        else t("guard.card_used", used=tokens(item["used"]))] + ([t("guard.self_set")] if item["self"] else [])
    return '<span class="gc %s"><span class="gk">%s</span><span class="gs">%s</span></span>' % (
        css, label, t("guard.sep").join(parts))


def guard_bar(name, budget, usage, big=False):
    """The project's level, in place of the weekly budget bar when the guard is on (design/guard.md)."""
    used = None if usage is None or name in usage.unreadable else usage.projects.get(name, 0)
    if used is None or not usage.guard:
        return budget_bar(name, budget, usage, big)
    css, label, percent = guard_level(usage, used, budget)
    if budget:
        meter = '<span class="gt" role="img" aria-label="%s"><meter aria-hidden="true" max="100" value="%.1f"></meter></span>' % (
            t("guard.aria", p=percent), min(used * 100 / budget / 1.1, 100))
        figures = t("guard.used", used=tokens(used), limit=tokens(budget))
    else:
        meter, figures = "", t("guard.no_budget", used=tokens(used))
    help_ = ""
    if big and css in ("g-hold", "g-stop", "g-stale", "g-none"):
        age = ago(usage.guard_stale) if usage.guard_stale is not None else ""
        help_ = '<p class="gh">%s%s</p>' % (
            t("guard.help." + (("stale_off" if usage.guard_stale < 0 else "stale") if css == "g-stale" else css[2:]), age=age),
            "" if css == "g-stale" or not budget else t("guard.gap") + t("guard.how"))
    return '<div class="gd %s%s"><div class="gl"><span class="gk">%s</span><span class="gv">%s</span></div>%s%s</div>' % (
        css, " big" if big else "", label, figures, meter, help_)


def chef_bar(p, usage):
    """The chef's own week, under the project's bar (design/guard-check.md 3.2): same levels, same numbers as the hook. Only when
    the config gives the chef a budget and the chef used tokens in this project or opened a card in it."""
    budget = usage.agent_budgets.get("chef") if usage and usage.guard else None
    here = usage.agent_projects.get("chef", {}).get(p.name, 0) if budget else 0
    opened = sum(task.get("from") == "chef" for task in p.tasks)
    if not budget or not (here or opened):
        return ""
    used = usage.agents.get("chef", 0)
    css, label, percent = guard_level(usage, used, budget)
    return ('<div class="gd chef %s"><div class="gl"><span class="gk">%s</span><span class="gv">%s</span></div>'
            '<span class="gt" role="img" aria-label="%s"><meter aria-hidden="true" max="100" value="%.1f"></meter></span><p class="gx">%s</p></div>') % (
        css, t("guard.chef", label=label), t("guard.used", used=tokens(used), limit=tokens(budget)),
        t("guard.chef_aria", p=percent), min(used * 100 / budget / 1.1, 100),
        t("guard.chef_here" if opened != 1 else "guard.chef_here1", used=tokens(here), n=opened))


def feature_tokens(usage, project, feature):
    """The card's tokens, last 7 days: the very number the guard line shows when the card has one."""
    item = guard_item(usage, project, feature)
    row = usage.tables.get(project, {}).get(feature) if usage and feature else None
    return tokens(item["used"]) if item else tokens(sum(row.values())) if row else "—"


def token_table(project, usage, width=None):
    """Feature x agent for the last 7 days; a line saying why when there is nothing."""
    if usage is None or project.name in usage.unreadable:
        return '<p class="none">%s</p>' % t("usage.unreadable")
    rows = usage.tables.get(project.name)
    if not rows:
        return '<p class="none">%s</p>' % t("usage.empty")
    titles = {t["id"]: t["title"] for t in project.tasks if t["id"]}
    agents = sorted({a for row in rows.values() for a in row})
    everything = sum(sum(row.values()) for row in rows.values())

    def cells(values):
        return "".join("<td>%s</td>" % (tokens(v) if v else "—") for v in values + [sum(values)])

    body = ""
    for feature, row in sorted(rows.items(), key=lambda i: (i[0] is None, -sum(i[1].values()))):
        values = [row.get(a, 0) for a in agents]
        if feature is None:
            head = '<tr class="un"><th scope="row">%s<em>%d%%</em></th>' % (
                t("usage.unassigned"), round(sum(values) * 100 / everything))
        else:
            head = '<tr><th scope="row">%s</th>' % e(titles.get(feature, feature), width)
        body += head + cells(values) + "</tr>"
    return ('<div class="ts" tabindex="0"><table><caption class="vh">%s</caption><thead><tr>%s</tr></thead>'
            '<tbody>%s</tbody><tfoot><tr><th scope="row">%s</th>%s</tr></tfoot></table></div>') % (
        t("usage.caption", project=e(project.name)),
        "".join('<th scope="col">%s</th>' % h for h in ["feature"] + [e(a) for a in agents] + [t("usage.sum")]),
        body, t("usage.total"), cells([sum(row.get(a, 0) for row in rows.values()) for a in agents]))


def skill_table(project, usage, width=None):
    """Skills each card used in the last 7 days; nothing at all when there are none to show."""
    rows = usage.skills.get(project.name) if usage else None
    if not rows:
        return ""
    titles = {t["id"]: t["title"] for t in project.tasks if t["id"]}
    body = ""
    for feature, row in sorted(rows.items(), key=lambda i: (i[0] is None, -sum(i[1].values()), str(i[0]))):
        head = t("usage.unassigned") if feature is None else e(titles.get(feature, feature), width)
        uses = "".join("<li>%s <b>%d</b></li>" % (e(name), n)
                       for name, n in sorted(row.items(), key=lambda i: (-i[1], i[0])))
        body += '<tr%s><th scope="row">%s</th><td><ul class="sk">%s</ul></td></tr>' % (
            ' class="un"' if feature is None else "", head, uses)
    return ('<p class="cr">%s</p><div class="ts" tabindex="0"><table class="dt"><caption class="vh">%s</caption><thead><tr><th scope="col">%s</th>'
            '<th scope="col">%s</th></tr></thead><tbody>%s</tbody></table></div>') % (
        t("skills.title"), t("skills.caption", project=e(project.name)), t("skills.card"), t("skills.used"), body)


def day_bars(project, usage):
    if usage is None or project.name in usage.unreadable:
        return ""
    days = usage.days.get(project.name, ())
    most = max([n for _, n in days] + [1])
    bars = "".join(
        '<li><span class="dd">%s</span><span class="db"><meter aria-hidden="true" max="100" value="%.1f"></meter></span>'
        '<span class="dv">%s</span></li>' % (weekday_day(d), n * 100 / most, tokens(n))
        for d, n in days)
    return '<ul class="days">%s</ul><p class="cr">%s</p>' % (
        bars, t("usage.cache_read", tokens=week_total(usage.cache_read.get(project.name, 0))))


def no_shots(task):
    return ()


def shot_images(task, urls, big=False):
    """urls(task) gives the program-built addresses of the images that can be served."""
    return "".join(
        '<img class="%s" src="%s" alt="%s" loading="lazy">' % (
            "shot big" if big else "shot", url, t("card.shot_alt", title=e(task["title"]), n=n))
        for n, url in enumerate(urls(task), 1))


def no_reply(project, task=None):
    return None


def talk(url, key):
    """A link to the configured messenger; url is config.reply_link's, or None."""
    if not url:
        return ""
    return '<p class="talk"><a href="%s" rel="noopener noreferrer" target="_blank">%s</a></p>' % (
        html.escape(url), t(key))


def reply_to(reply, project, task):
    """The reply address of a waiting task. An id that looks like a secret stays out of the address."""
    tid = task["id"]
    return reply(project, tid if tid and mask(tid) == tid else None)


def from_chef(task):
    """" <span class="fc">From chef</span>" for a card the chef asked for (`from` is "chef"), else "". A label for display
    only (design/guard-check.md 3.1): nothing else reads `from`."""
    return ' <span class="fc">%s</span>' % t("card.from_chef") if task.get("from") == "chef" else ""


def overview_anchors(groups):
    """Keep legacy fragments, disambiguating e.g. a/b-c and a-b/c."""
    seen = set()
    for p in sorted(groups, key=lambda p: p.name):
        for task in p.of("waiting"):
            if task["id"]:
                anchor = field_id(task, p.name, None)
                if anchor in seen:
                    anchor = "ak-" + p.name + ":" + task["id"]
                task["anchor"] = anchor
                seen.add(anchor)


def queue(project, ask, now, saved):
    tasks = waits.ordered(project.of("waiting"), now.timestamp(), saved)
    for i, task in enumerate(tasks):
        if not task["id"]:
            task["anonymous"] = ":%d" % i
    return by_answer(tasks, ask)


def duration(task, now):
    if not task["since"]:
        return '<span aria-hidden="true">—</span><span class="vh">%s</span>' % t("board.unknown")
    minutes = int(now.timestamp() - task["since"]) // 60
    if minutes < 60:
        return t("board.minutes", n=minutes)
    if minutes < 1440:
        return t("board.hours", n=minutes // 60)
    return t("board.days", n=minutes // 1440)


def card(task, spent, urls, link, guard, ask, project, now, opened=False, big=False, layout=""):
    status = task["status"]
    small = {"waiting": who(task) if link else t("card.reply_to", who=who(task)), "doing": task["agent"]}.get(status)
    area, css, method = "", dict(SECTIONS)[status], ""
    if status == "waiting":
        method = t("talk.reply" if link else "board.terminal")
    if status == "waiting" and task.get("ask"):
        question = task["ask"]
        method = t("board.choose" if question["options"] else "board.type")
        if question["kind"]:
            method += t("sep.dot") + t("board.confirm")
        record = answer_of(ask, task)
        area = ask_area(task, ask, project, now)
        if record:
            small, css, link = t("ask.done", who=task["agent"]), "ak-d", None
            opened = opened or record["untold"]
            method = t("ask.lost") if record["untold"] else ""
        elif askable(ask, task) and ask.token is not None:
            small, link = "%s%s%s" % (who(task), t("sep.dot"), t("ask.open")), None
    if layout == "list" and css == "w":
        small = task["agent"]
        method = t("view." + method_of(task))
        if task.get("ask") and task["ask"]["kind"]:
            method += t("sep.dot") + t("board.confirm")
    title = e(task["title"], None if big or layout == "one" else TITLE_WIDTH)
    full = e(task["title"])
    rows = [(t("card.title"), full)] if title != full else []
    if task["desc"] and layout != "one":
        rows.append((t("card.desc"), e(task["desc"])))
    rows.append((t("card.id"), e(task["id"] or "—")))
    if not big and task.get("from") == "chef":
        rows.append((t("card.opened"), t("card.opened_chef")))
    rows += [(t("card.owner"), e(who(task))), (t("card.tokens"), spent)]
    images = shot_images(task, urls, big)
    if images:
        rows.append((t("card.shots"), images))
    anchor, extra = "", ""
    if status == "waiting":
        anchor = ' id="%s"' % html.escape(field_id(task, "" if big else project, ask))
        extra = '<span class="method">%s</span><span class="age">%s</span>' % (method, duration(task, now))
    if layout == "one":
        # Keep the question and its description ahead of the controls. Move bookkeeping out of the way.
        description = '<p>%s</p>' % e(task["desc"]) if task["desc"] else ""
        area = description + area + talk(link, "talk.reply")
    if layout == "list":
        title = '<span class="subject">%s</span>' % title
    if layout:
        title = '<span class="source">%s</span> %s' % (e(project), title)
    title += from_chef(task)
    if big:
        title = "<b>%s</b>" % title
    face = '<span>%s%s%s</span>' % (title, "<small>%s</small>" % e(small) if small else "", guard)
    info = '<dl class="cm">%s</dl>' % "".join("<dt>%s</dt><dd>%s</dd>" % row for row in rows)
    if layout == "one":
        info = '<details class="metadata"><summary>%s</summary>%s</details>' % (t("details"), info)
        content = area + info
    else:
        content = info + area + talk(link, "talk.reply")
    return ('<li class="c %s"><details class="cd"%s%s><summary>%s%s</summary>'
            '<div class="answer">%s</div></details></li>') % (
        css, anchor, " open" if opened else "", face, extra,
        content)


def draw_card(p, task, usage, urls, reply, ask, now, focus, big=False, layout=""):
    link = reply_to(reply, p.name, task) if task["status"] == "waiting" else None
    return card(task, feature_tokens(usage, p.name, task["id"]), urls, link,
                card_guard(usage, p.name, task["id"]), ask, p.name, now, task is focus, big, layout)


def sections(project, waiting, count, usage, urls, reply, ask, now, focus, base):
    if not project.tasks:
        return '<p class="empty">%s</p>' % t("empty.tasks")
    out = []
    for status, letter in SECTIONS:
        if status == "waiting" and waiting is None:
            continue
        tasks = waiting if status == "waiting" else project.of(status)
        n = count if status == "waiting" else len(tasks)
        title = '%s %d' % (t("status." + status), n)
        more = ""
        if status == "done" and n > 10:
            tasks = tasks[:10]
            label = t("board.more", n=n - 10)
            more = '<a href="%sp/%s#work">%s</a>' % (base, project.name, label) if base else "<p>%s</p>" % label
        cards = "".join(draw_card(project, task, usage, urls, reply, ask, now, focus) for task in tasks)
        if status in ("waiting", "doing"):
            out.append('<h3 class="s-%s%s">%s</h3><ul class="cards">%s</ul>' % (
                letter, " on" if status == "waiting" and count else "", title,
                cards or '<li class="none">%s</li>' % t("empty." + status)))
        elif cards:
            out.append('<details><summary class="s-%s">%s</summary><ul class="cards">%s</ul>%s</details>'
                       % (letter, title, cards, more))
        else:
            out.append('<p class="zero s-%s">%s</p>' % (letter, title))
    return '<div class="pb">%s</div>' % "".join(out)


def agent_item(a):
    css, key = STATE[a.state]
    return '<li class="ag%s"><i class="%s"></i>%s <em>@ %s</em> %s</li>' % (
        " blk" if a.state == "blocked" else "", css, e(a.agent), e(a.machine), t(key))


def refusal_page(code, project, base, who="", record=None, task=None, on="", to="", mode=("projects", "all")):
    """The page of a refused answer (403, 409, 410, 500, or "used": a token sent twice): what happened and the way back. Never says which check failed."""
    values = {"who": e(who)}
    key = "ask.%s" % code
    if code == 409 and not record:
        key = "ask.409_unread"   # a file is there that the board cannot read: it says so and writes nothing
    if code == 409 and record:
        try:
            when = clock(datetime.fromisoformat(record["at"]), datetime.now().astimezone())
        except ValueError:
            when = ""
        values["time"] = when
        if record.get("option") and record["option"] != "other":
            values["label"] = e(next((o["label"] for o in (task["ask"]["options"] or ()) if o["id"] == record["option"]), ""))
        else:
            key, values["text"] = "ask.409_text", e(record.get("text", ""), 60)
    name = e(project) if project else "caimander"
    link = base + ("?open=" + project + "#project-" + project if project else "")
    if code == 500:
        link = base + ("p/" + on if on and project else "")
    view, method = mode
    if view != "projects" and code != 500:   # back to the arrangement the reader was in
        link = base + ("?open=list:" + method if view == "list" else "")
    link = to or link
    head = '<div class="brand"><p class="back"><a href="%s">%s</a></p><h1>caimander</h1></div>' % (
        html.escape(link, quote=True), t("ask.back", project=name))
    main = ('<main class="wrap" id="main"><section class="akp" role="alert"><h2>%s</h2><p>%s</p><a href="%s">%s</a></section></main>'
            % (t("ask.%s_h" % code), t(key, **values), html.escape(link, quote=True), t("ask.back", project=name)))
    return page(t("ask.%s_h" % code) + t("sep.dot") + t("board.title"), head, "", main)


def focus_card(tasks, ask, opened):
    if ask and ask.errors:
        return next((task for task in tasks if (task["agent"], task["id"]) in ask.errors), None)
    return tasks[0] if opened and tasks else None


HEADS = ("board.project", "tile.waiting", "board.longest", "board.agents",
         "status.doing", "status.todo", "status.done", "board.week")


def project_row(p, waiting, count, peak, budget, usage, now, base, urls, reply, ask, opened, grouped=True):
    focus = focus_card(waiting, ask, opened) if grouped else None
    longest = duration(waiting[0], now) if count else "—"
    used = t("board.unknown") if not usage or p.name in usage.unreadable else tokens(usage.projects.get(p.name, 0))
    values = [len(p.agents)] + [len(p.of(status)) for status, _ in SECTIONS[1:]] + [used]
    stats = "".join('<span class="stat"><span class="vh">%s </span>%s</span>' % (t(key), v)
                    for key, v in zip(HEADS[3:], values))
    link = '<a class="pl" href="%sp/%s">%s · %s</a>' % (base, p.name, e(p.name), t("details")) if base else ""
    name = e(p.name)
    if p.blocked:
        name += ' <small class="blk">%s %d</small>' % (t("tile.blocked"), p.blocked)
    return (
        '<div id="project-%s"><details class="row project"%s><summary><b>%s</b>'
        '<span class="volume%s"><span class="vh">%s </span><meter aria-hidden="true" value="%d" max="%d"></meter>'
        '<strong>%d</strong></span><span><span class="vh">%s </span>%s</span>%s</summary>'
        '<section class="inside" aria-label="%s"><h2 class="vh">%s</h2><div class="actions">%s%s</div>%s'
        '<ul class="ags">%s</ul>%s<details class="tk"><summary>%s</summary>%s</details></section></details></div>') % (
        e(p.name), " open" if opened or focus else "", name, " wait" if count else "", t("tile.waiting"), count,
        peak, count, t("board.longest"), longest, stats, e(p.name), e(p.name), link, talk(reply(p.name), "talk.owner"),
        guard_bar(p.name, budget, usage), "".join(map(agent_item, p.agents)),
        sections(p, waiting if grouped else None, count, usage, urls, reply, ask, now, focus, base), t("tokens_7d"), token_table(p, usage, TITLE_WIDTH))


def master(waiting, blocked):
    tiles = '<div class="disp%s"><span>%s</span><b>%d</b></div>' % (
        "" if waiting else " off", t("tile.waiting"), waiting)
    tiles += '<div class="side"><span>%s</span><b>%d</b></div>' % (t("tile.blocked"), blocked)
    return '<div class="master">%s</div>' % tiles


ICON_LINKS = ('<link rel="icon" href="/icon.svg" type="image/svg+xml">\n'
              '<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
              '<meta name="apple-mobile-web-app-title" content="%s">\n')


def page(title, header, strip, main, compact=False, served=True):
    """served=False: a file written by `render` has no server to ask for the icons."""
    words = (("id", "card.id"), ("owner", "card.owner"), ("tokens", "card.tokens"),
             ("machine", "col.machine"), ("state", "col.state"), ("file", "col.file"),
             ("updated", "col.updated"))  # the phone task and agent lists label their lines
    labels = ":root{%s}\n" % ";".join('--l-%s:"%s"' % (name, t(key)) for name, key in words)
    return ('<!DOCTYPE html>\n<html lang="%s">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            '<meta name="robots" content="noindex,nofollow">\n<title>%s</title>\n%s<style>\n%s%s</style>\n'
            '</head>\n<body>\n<a class="skip" href="#main">%s</a><header class="top%s"><div class="wrap">%s</div></header>\n%s%s\n</body>\n</html>\n'
            ) % (lang(), title, ICON_LINKS % t("board.title") if served else "", labels, CSS, t("board.skip"), " compact" if compact else "", header, strip, main)


def new_agent_notes(usage, project=None):
    """The "newly limited" line: on the board for every agent, on a project page only for that project's own."""
    names = [a for a, p in usage.new_agents if project in (None, p)] if usage else []
    return [t("guard.new_agent", names=t("sep.list").join(names))] if names else []


POOL_LEVEL = {"ok": "ok", "warn": "warn", "over": "over", "hold": "over", "stop": "over"}  # a pool past 100% is "over" whatever the guard calls it


def pool_row(usage):
    """One bar per quota pool in the usage section (design/pool.md). "" when no pool is configured. A pool whose provider's
    usage is not read yet (used is None) is drawn as "not counted": never a bar and never a 0."""
    cells = []
    for p in (usage.pools if usage else ()):
        name = e(p["name"])
        if p["used"] is None:
            cells.append('<div class="pool bud none"><div class="bl"><span><b class="pn">%s</b></span><span class="pu">%s</span></div>'
                         '<p class="pf">%s</p><p class="pf">%s</p></div>' % (
                             name, t("pool.uncounted"), t("pool.uncounted_why", name=name),
                             t("pool.uncounted_budget", budget=tokens(p["budget"]))))
            continue
        level = POOL_LEVEL.get(p["level"], "ok")
        percent = round(p["used"] * 100 / p["budget"])
        if p["used"] >= p["budget"]:
            pace = t("pool.pace_over", avg=tokens(p["per_day_avg"]), gap=tokens(p["used"] - p["budget"]))
        elif p["projected_end"] is None:
            pace = t("pool.pace_ok", avg=tokens(p["per_day_avg"]))
        else:
            pace = t("pool.pace", avg=tokens(p["per_day_avg"]), day=weekday_when(date.fromisoformat(p["projected_end"])))
        lines = ['<p class="pf">%s <span class="est">%s</span></p>' % (pace, t("pool.est"))]
        if p["by_project"] and p["used"]:
            top = p["by_project"][0]
            lines.append('<p class="pf">%s</p>' % t("pool.top", project=e(top["project"]), share=round(top["used"] * 100 / p["used"])))
        if p["over_committed"]:
            lines.append('<p class="pc">%s</p>' % t("pool.committed", sum=tokens(p["over_committed"]),
                                                     gap=tokens(p["over_committed"] - p["budget"])))
        win = p.get("window")
        if win:
            if win["start"] is None:
                lines.append('<p class="pf pw"><b>%s</b> %s</p>' % (t("pool.win"), t("pool.win_none")))
            else:
                end = datetime.fromisoformat(win["resets_at"]).astimezone()
                reset = end.strftime("%H:%M") if end.date() == datetime.now().astimezone().date() else "%s %s" % (weekday_when(end.date()), end.strftime("%H:%M"))
                if win["limit"]:
                    wp = round(win["used"] * 100 / win["limit"])
                    figs = "%s · <b>%d%%</b>" % (t("pool.win_figures", used=tokens(win["used"]), limit=tokens(win["limit"])), wp)
                    bar = '<span class="bt bw" role="img" aria-label="%s"><meter aria-hidden="true" max="100" value="%.1f"></meter></span>' % (
                        t("pool.win_aria", name=name, p=wp), min(wp, 100))
                else:
                    figs, bar = t("pool.win_used", used=tokens(win["used"])), ""
                lines.append('<p class="pf pw"><b>%s</b> %s · %s</p>%s' % (t("pool.win"), figs, t("pool.win_reset", time=reset), bar))
            lines.append('<p class="pf pn2">%s</p>' % t("pool.win_note"))
        cells.append(
            '<div class="pool bud %s"><div class="bl"><span><b class="pn">%s</b>%s <b>%d%%</b></span><span>%s</span></div>'
            '<span class="bt" role="img" aria-label="%s"><meter aria-hidden="true" max="100" value="%.1f"></meter></span>%s</div>' % (
                level, name, t("pool." + level), percent, t("pool.figures", used=tokens(p["used"]), budget=tokens(p["budget"])),
                t("pool.aria", name=name, p=percent), min(percent, 100), "".join(lines)))
    if not cells:
        return ""
    return ('<section class="pools" aria-labelledby="pools-h"><div class="wrap"><div class="poh"><h2 id="pools-h">%s</h2><p>%s</p></div>'
            '<div class="pgrid">%s</div></div></section>') % (t("pool.title"), t("pool.note"), "".join(cells))


def stall_band(usage, restart=False):
    """The band above everything when the guard's data has stopped (nothing is being limited meanwhile), or when the
    program's files changed after this board started (restart: what it shows may come from the old code)."""
    bands = ""
    if restart:
        bands += '<div class="stall" role="status"><div class="wrap">%s</div></div>\n' % e(t("board.restart"))
    if not (usage and usage.guard and usage.guard_stale is not None):
        return bands
    words = t("guard.stalled", age=ago(usage.guard_stale)) if usage.guard_stale >= 0 else t("guard.stalled_off")
    return bands + '<div class="stall" role="status"><div class="wrap">%s</div></div>\n' % e(words)


def health(data, untold, contents=False):
    groups = ['<p>%s · %s</p>' % (t("ask.lost"), link) for link in untold]

    def group(label, lines):
        if lines:
            groups.append('<details%s><summary>%s · %d</summary>%s</details>' % (
                " open" if len(lines) <= 3 else "", label, len(lines), "".join("<p>%s</p>" % line for line in lines)))

    group(t("tile.blocked"), [e("%s @ %s · %s" % (a.agent, a.machine, a.project or "—"))
                              for a in data.agents if a.state == "blocked"])
    group(t("board.stale"), [t("stale_note", who=e("%s @ %s" % (a.agent, a.machine)), time=clock(a.updated, data.at))
                              for a in data.agents if a.stale and a.updated])
    for error in ERRORS:
        names = [e("%s @ %s" % (a.agent, a.machine)) for a in data.agents if a.error == error]
        if len(names) == 1:
            groups.append("<p>%s</p>" % t("strip." + error, n=1, names=names[0]))
        elif names:
            groups.append('<details%s><summary>%s</summary>%s</details>' % (
                " open" if len(names) <= 3 else "", t("strip." + error, n=len(names), names="").rstrip(":： "),
                "".join("<p>%s</p>" % name for name in names)))
    if any(a.error in ("bad", "unsupported") for a in data.agents):
        groups.append("<p>%s</p>" % t("strip.run_check"))
    group(t("board.sources"), [e(problem) for problem in data.problems])
    body = "".join(groups) or "<p>%s</p>" % t("board.clear")
    return body if contents else '<section id="health"><h2>%s</h2>%s</section>' % (t("board.health"), body)


def problem_strip(usage):
    items = list(usage.notes if usage else ()) + new_agent_notes(usage)
    if usage and usage.invalid_lines:
        items.append(t("strip.invalid_lines", n=usage.invalid_lines))
    if usage and usage.truncated_files:
        items.append(t("strip.truncated", n=usage.truncated_files))
    return strip(items)


def strip(items):
    if not items:
        return ""
    return '<div class="probs"><div class="wrap"><strong>%s</strong>%s</div></div>\n' % (
        t("strip.title"), "".join("<span>%s</span>" % e(i) for i in items))


def navigation(items):
    return '<nav>%s</nav>' % "".join('<a href="#%s">%s</a>' % (target, t(key)) for target, key in items)


METHODS = ("all", "choose", "write", "terminal")


def switches(base, view, filters=False):
    items = METHODS if filters else BOARD_VIEWS
    prefix = "?open=list:" if filters else "?view="
    links = "".join('<a href="%s%s%s"%s>%s</a>' % (
        base, prefix, item, ' aria-current="page"' if item == view else "", t("view.single" if item == "one" else "view." + item)) for item in items)
    return '<nav class="views" aria-label="%s">%s</nav>' % (t("view.filter" if filters else "view.label"), links)


def method_of(task):
    """What kind of answer it wants, also when that has to be given on another machine."""
    if not task.get("ask"):
        return "terminal"
    return "choose" if task["ask"]["options"] else "write"


def across(rows, ask, view, method):
    items = [(p, task) for p, tasks, _ in rows for task in tasks
             if method == "all" or method_of(task) == method]
    # Keep ties stable even when a project changes rank after an answer.
    return sorted(items, key=lambda pair: (
        answer_of(ask, pair[1]) is not None, view == "one" and not (pair[1].get("ask") and pair[1].get("local")),   # first what can be answered here
        pair[1]["since"] or float("inf"), pair[0].name))


def questions(rows, view, method, target, skip, base, usage, urls, reply, ask, now):
    items = across(rows, ask, view, method)
    pending = [(p, task) for p, task in items if not answer_of(ask, task)]
    out = ['<section id="questions" class="%s">' % view]
    focus = focus_card([task for _, task in items], ask, False)
    if focus is None:
        focus = next((task for p, task in items if field_id(task, p.name, ask) == target), None)

    def cards(entries, layout):
        return '<ul class="cards">' + "".join(
            draw_card(p, task, usage, urls, reply, ask, now, focus, layout=layout)
            for p, task in entries) + "</ul>"

    if view == "list" or not pending:
        out.append('<h2>%s %d</h2>' % (t("tile.waiting"), len(pending)))
        if view == "list" and base:
            out.append(switches(base, method, True))
        if not pending:
            out.append('<p class="none">%s</p>' % t("empty.waiting"))
        out.append(cards(items, "list"))
    else:
        index = next((i for i, (_, task) in enumerate(pending) if task is focus), 0)
        p, focus = pending[index]
        out.append("<h2>%s</h2>" % t("view.position", index=index + 1, total=len(pending)))
        out.append(cards([(p, focus)], "one"))
        rest = pending[index + 1:] + pending[:index]
        if rest:
            after, task = rest[0]
            action = '<a href="%s">%s</a>' % (skip(field_id(task, after.name, ask)), t("view.skip")) if skip else ""
            out.append('<p class="next">%s<span>%s · %s · %s</span></p>' % (
                action, t("view.next"), e(after.name), e(task["title"])))
            out.append('<details class="rest"><summary>%s</summary>' % t("view.rest", n=len(rest)))
            if skip:
                out.append("<ul>" + "".join(
                    '<li><a href="%s">%s · %s</a></li>' % (skip(field_id(q, item.name, ask)), e(item.name), e(q["title"]))
                    for item, q in rest) + "</ul>")
            else:
                out.append(cards(rest, "list"))
            out.append("</details>")
        receipts = items[len(pending):]
        if receipts:
            out.append('<details class="receipts"%s><summary>%s</summary>%s</details>' % (
                " open" if any(field_id(q, g.name, ask) == target for g, q in receipts) else "",
                t("view.receipts"), cards(receipts, "list")))
    return "".join(out) + "</section>"


def render_board(data, budgets, usage: Optional[Usage] = None, base=None, urls=no_shots, reply=no_reply, ask=None,
                 restart=False, opened="", view="projects", method="all", target="", skip=None):
    """Render the chosen overview. A page reads each answer at most once."""
    if ask:
        ask = ask._replace(read=lru_cache(maxsize=None)(ask.read))
    now, saved = data.at, waits.read()
    rows = []
    groups = projects(data.agents)
    overview_anchors(groups)
    for p in groups:
        waiting = queue(p, ask, now, saved)
        rows.append((p, waiting, unanswered(waiting, ask)))
    rows.sort(key=lambda row: (-row[2], not row[0].blocked, row[0].name))
    peak = max(1, rows[0][2]) if rows else 1
    untold = []
    for p, tasks, _ in rows:
        for task in tasks:
            record = answer_of(ask, task)
            if record and record["untold"]:
                link = "%s?open=%s#%s" % (base or "", p.name, field_id(task, p.name, ask))
                untold.append('<a href="%s">%s · %s</a>' % (html.escape(link), e(p.name), e(task["title"])))
    over = None
    weekly = ""
    if usage is not None:
        over = sum(usage.projects.get(name, 0) > limit for name, limit in budgets.items())
        change = ("" if not usage.prev_week else t(
            "week.change", percent="%+d%%" % round((usage.last_week / usage.prev_week - 1) * 100)))
        weekly = ('<dl class="wk"><div><dt>%s</dt><dd><b>%s</b>%s</dd></div>'
                  '<div><dt>%s</dt><dd><b>%s</b></dd></div></dl>') % (
            t("week.last"), week_total(usage.last_week), change, t("week.now"), week_total(usage.this_week))
    summary = t("updated_summary", time=clock(now, now), sep=t("sep.dot"),
                machines=t("n.machines", n=data.machines), agents=t("n.agents", n=len(data.agents)),
                projects=t("n.projects", n=len(rows)))
    blocked = sum(a.state == "blocked" for a in data.agents)
    attention = blocked + len(data.problems) + sum(a.error in ERRORS for a in data.agents) + len(untold)
    notices = ""
    if attention:
        notices = '<p><a href="#health">%s %d</a> %s</p>' % (
            t("board.health"), attention, t("board.incomplete") if data.problems else "")
    pools = sum(p["used"] is not None and POOL_LEVEL.get(p["level"], "ok") != "ok"
                for p in usage.pools) if usage else 0
    alerts = ["%s %d" % (t(key), n) for key, n in (("board.pool_alert", pools), ("board.over", over)) if n]
    if alerts:
        notices += '<p><a href="#usage">%s</a></p>' % t("sep.dot").join(alerts)
    header = '<div class="brand"><h1>caimander</h1><p>%s</p>%s</div>%s' % (
        summary, notices, master(sum(n for _, _, n in rows), blocked))
    nav = switches(base, view) if base else ""
    if view == "projects":
        nav += navigation([("projects", "board.projects"), ("health", "board.health"), ("usage", "board.usage")])
    head = '<div class="head" aria-hidden="true"><span></span>%s</div>' % "".join(
        '<span>%s</span>' % t(key) for key in HEADS)
    body = "".join(project_row(p, waiting, count, peak, budgets.get(p.name), usage, now, base, urls, reply, ask,
                               p.name == opened, view == "projects") for p, waiting, count in rows)
    if view != "projects":
        nav += questions(rows, view, method, target, skip, base, usage, urls, reply, ask, now)
    if any(count for _, _, count in rows) and not any(
            task["since"] for _, waiting, _ in rows for task in waiting):
        body += '<p class="age-note">%s</p>' % t("board.age_note")
    if over is not None:
        weekly += '<p>%s <b>%d</b></p>' % (t("tile.over"), over)
    else:
        weekly = '<p>%s</p>' % t("usage.unreadable")
    if view == "one":
        groups = (("projects", "board.projects", head + body if body else t("board.empty")),
                  ("health", "board.health", health(data, untold, contents=True)),
                  ("usage", "board.usage", weekly + pool_row(usage) + problem_strip(usage)))
        wanted = {"health": attention, "usage": alerts}   # what the header points at is there to read
        panels = "".join('<details class="panel" id="%s"%s><summary>%s</summary>%s</details>' %
                         (key, " open" if wanted.get(key) else "", t(label), content) for key, label, content in groups)
        main = '<main class="wrap" id="main">%s%s<footer>%s</footer></main>' % (nav, panels, t("footer"))
        return page(t("board.title"), header, stall_band(usage, restart), main, compact=view != "projects", served=bool(base))
    main = ('<main class="wrap" id="main">%s<section id="projects" aria-label="%s">%s</section>%s'
            '<section id="usage"><h2>%s</h2>%s%s%s</section><footer>%s</footer></main>') % (
        nav, t("board.projects"), head + body if body else '<p class="empty">%s</p>' % t("board.empty"),
        health(data, untold), t("board.usage"), weekly, pool_row(usage), problem_strip(usage), t("footer"))
    return page(t("board.title"), header, stall_band(usage, restart), main, compact=view != "projects", served=bool(base))


def project_info(info):
    """info is config.Info: the only place on any page where an outside link comes from."""
    if info is None:
        return ""
    links = "".join(
        '<li><a href="%s" rel="noopener noreferrer" target="_blank">%s%s%s</a></li>' % (
            html.escape(url), e(key), t("sep.dot"), e(domain)) for key, domain, url in info.links)
    return '<section class="dsec info"><h2>%s</h2>%s%s</section>' % (
        t("info.title"),
        '<p>%s</p>' % e(info.description) if info.description else "",
        '<ul class="slist">%s</ul>' % links if links else "")


def render_project(data, name, budgets, usage: Optional[Usage] = None, base="/", urls=no_shots,
                   info=None, reply=no_reply, ask=None, restart=False):
    """None when no project of that name was read this time (404)."""
    p = next((p for p in projects(data.agents) if p.name == name), None)
    if p is None:
        return None
    now = data.at
    if ask:
        ask = ask._replace(read=lru_cache(maxsize=None)(ask.read))
    waiting = queue(p, ask, now, waits.read())
    open_count = unanswered(waiting, ask)
    header = '<div class="brand"><p class="back"><a href="%s">%s</a></p><h1>%s</h1><p>%s</p>%s</div>%s' % (
        base, t("page.back"), e(p.name),
        t("page.summary", time=clock(now, now), sep=t("sep.dot"), agents=t("n.agents", n=len(p.agents)),
          cards=t("n.cards", n=len(p.tasks))),
        talk(reply(p.name), "talk.owner"), master(open_count, p.blocked))
    focus = focus_card(waiting, ask, True)
    asks = "".join(draw_card(p, task, usage, urls, reply, ask, now, focus, big=True)
                   for task in waiting) or '<li class="none">%s</li>' % t("empty.waiting")
    counts = [(status, letter, t("status." + status), len(p.of(status))) for status, letter in SECTIONS]
    bar = '<svg class="sbar" aria-hidden="true" viewBox="0 0 %d 1" preserveAspectRatio="none">' % max(1, len(p.tasks))
    offset = 0
    for _, c, _, n in counts:
        bar += '<rect class="s%s" x="%d" width="%d" height="1"/>' % (c, offset, n)
        offset += n
    bar += "</svg>"
    legend = "".join('<li class="s-%s%s">%s <b>%d</b></li>' % (c, " on" if n else "", label, n)
                     for _, c, label, n in counts)
    rows = "".join(
        '<tr><th scope="row">%s</th><td>%s</td><td><span class="ag"><i class="%s"></i>%s</span></td>'
        '<td class="%s">%s</td><td>%s</td><td>%s</td></tr>' % (
            e(a.agent), e(a.machine), STATE[a.state][0], t(STATE[a.state][1]),
            "fs" if a.stale else "", t("file.stale" if a.stale else "file.ok"), clock(a.updated, now),
            t("file.legacy") if a.legacy else "0") for a in p.agents)
    tasks = "".join(
        '<tr><td><span class="s-%s%s">%s</span></td><th scope="row">%s%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            letter, " on" if status == "waiting" else "", label, e(task["title"]) + from_chef(task),
            ('<span class="ds">%s</span>' % e(task["desc"]) if task["desc"] else "")
            # waiting tasks already show theirs above
            + ("" if status == "waiting" else card_guard(usage, p.name, task["id"]) + shot_images(task, urls, big=True)),
            e(task["id"] or "—"), e(task["agent"]), feature_tokens(usage, p.name, task["id"]))
        for status, letter, label, _ in counts for task in (waiting if status == "waiting" else p.of(status)))

    def table(css, heads, body):
        return '<div class="ts" tabindex="0"><table class="%s"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
            css, "".join('<th scope="col">%s</th>' % h for h in heads), body)

    main = (
        '<main class="wrap dmain" id="main">%s'
        '<div class="layout"><div><section id="queue" class="dsec"><h2 class="s-w%s">%s</h2><ul class="cards">%s</ul></section>'
        '<section id="work" class="dsec"><h2>%s</h2>%s</section>%s</div>'
        '<aside id="members"><section class="dsec"><h2>%s</h2>%s'
        '<ul class="slist">%s</ul></section>'
        '<section class="dsec"><h2>%s</h2>%s</section></aside></div>'
        '<section id="usage" class="dsec"><h2>%s</h2>%s%s%s</section>'
        '<section class="dsec"><h2>%s</h2>%s</section></main>') % (
        navigation([("queue", "tile.waiting"), ("members", "agents.title"), ("work", "all.title"),
                    ("usage", "board.usage")]), " on" if open_count else "", t("ask.title", n=open_count), asks,
        t("all.title"),
        table("dt tl", [t("col.status"), t("col.title"), t("card.id"), t("card.owner"), t("card.tokens")],
              tasks), project_info(info),
        t("spread.title"), bar, legend,
        t("agents.title"),
        table("dt da", [t("col." + c) for c in ("agent", "machine", "state", "file", "updated")] + ["csf"], rows),
        t("week.title"), guard_bar(p.name, budgets.get(p.name), usage, big=True) + chef_bar(p, usage),
        "" if p.name in budgets else '<p class="cr">%s</p>' % t("budget.how"),
        day_bars(p, usage),
        t("matrix.title"), token_table(p, usage) + skill_table(p, usage, TITLE_WIDTH))
    # Without these a machine's missing tokens would look like a real, smaller number.
    notes = list(data.problems) + list(usage.notes if usage else ()) + new_agent_notes(usage, p.name)
    return page(e(p.name) + t("sep.dot") + t("board.title"), header, stall_band(usage, restart) + strip(notes), main)
