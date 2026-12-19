"""The week in numbers, from the same totals the board is drawn from: quota pools and the weekly report (SPEC 12).

Pure functions: the totals the ledger gives (and the other machines' rows) go in, plain numbers and ids come out.
Nothing here reads a log, a title, a path or a name an agent wrote; a kind or a model is checked before it is shown."""
import math
import re
from datetime import date, datetime, timedelta

VERSION = 1
# Models shown in the report by their own name: those of a pool's prefixes, and these well-known families. Any other
# name (it comes from a log, or from another machine) is "other": a name is never a way to carry text to the reader.
KNOWN_MODELS = re.compile(r"claude-|gpt-|codex|gemini-|o[1-9]")
# After the prefix every part (split at "-" and ".") is a number (a version, an 8-digit date) or one of these words, so a
# name cannot carry a sentence or a path (a "/" turned into "."). Add a word here when a real model name needs it.
MODEL_WORDS = frozenset("opus sonnet haiku fable mini nano pro flash lite codex latest preview max high low turbo "
                        "auto review sol astra neon".split())
MAX_ITEMS = 50  # of each list in the report; the rest is added up as "other", so the sums stay the same
LEVELS = ("ok", "warn", "hold", "stop")


def level(used, budget, thresholds):
    """"none" without a budget, else ok / warn / hold / stop by the guard's percentages (whole numbers, as the hook compares)."""
    if not budget:
        return "none"
    percent = used * 100 // budget
    return ("stop" if percent >= thresholds[2] else "hold" if percent >= thresholds[1]
            else "warn" if percent >= thresholds[0] else "ok")


def kind_of(feature, routing):
    """The kind of a card: the prefix of the first routing entry (the user's config) it starts with, else "other".
    "unassigned" for usage that is on no card. Nothing is taken from the card's id itself: an agent writes it."""
    if not feature:
        return "unassigned"
    for route in routing:
        if feature.startswith(route.prefix):
            return route.prefix.rstrip("-") or "other"
    return "other"


def shown_model(model, pools):
    """The model's name when it starts with a pool's prefix or a well-known family and the rest is only numbers and
    known words, else "other"."""
    if not isinstance(model, str) or not re.fullmatch(r"[a-z0-9._-]{1,64}", model):
        return "other"
    prefix = KNOWN_MODELS.match(model)
    prefix = prefix.group() if prefix else next((p for pool in pools for p in pool.models if model.startswith(p)), None)
    if prefix is None:
        return "other"
    parts = re.split(r"[-.]", model[len(prefix):].lstrip("-."))
    if parts == [""]:
        return model
    ok = len(parts) <= 8 and all(p in MODEL_WORDS or re.fullmatch(r"[0-9]{1,8}", p) for p in parts)
    return model if ok else "other"


def capped(items, key, merge, other):
    """The first MAX_ITEMS of the items (sorted by the caller), the rest merged into one entry made by other();
    an entry whose key is already that of other() takes the rest in as well. merge(a, b) adds two entries."""
    if len(items) <= MAX_ITEMS:
        return items
    head, rest = items[:MAX_ITEMS - 1], items[MAX_ITEMS - 1:]
    tail = other()
    for item in rest:
        tail = merge(tail, item)
    for n, item in enumerate(head):
        if key(item) == key(tail):  # "other" is already there
            head[n] = merge(item, tail)
            tail = None
            break
    result = head if tail is None else head + [tail]
    return sorted(result, key=lambda x: -x["used"])  # stable: largest first, "other" where its size puts it


def pool_of(model, pools):
    """The name of the first pool one of whose prefixes the model starts with, or None."""
    if not isinstance(model, str):
        return None
    for pool in pools:
        if any(model.startswith(prefix) for prefix in pool.models):
            return pool.name
    return None


def _week(day, monday):
    back = (monday - day).days
    return 0 if back <= 0 else (back + 6) // 7


def _chain(events, hours, now):
    """(start of the last window begun at or before now, its tokens), or (None, 0). See window_of."""
    start, used, length = None, 0, hours * 3600
    for at, counted in sorted(events):
        if at > now:
            break
        if start is None or at >= start + length:
            start, used = at, 0
        used += counted
    return start, used


def window_of(events, hours, now):
    """The window at `now` from [(time, counted tokens)] of one pool (SPEC 12): a window starts at the first use after the
    last one ended and covers [start, start + hours). Returns (start, used) as epoch seconds and a number, or (None, 0) when
    no window is running at `now`. Uses later than `now` are ignored."""
    start, used = _chain(events, hours, now)
    return (start, used) if start is not None and now < start + hours * 3600 else (None, 0)


def last_window_start(events, hours, now):
    """Where the last window began, running or not: the point the next scan carries on from (SPEC 12)."""
    return _chain(events, hours, now)[0]


def _window(pool, events, now):
    if not pool.window_hours:
        return None
    start, used = window_of(events.get(pool.name, ()), pool.window_hours, now)
    iso = lambda at: None if at is None else datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds")
    return {"hours": pool.window_hours, "used": used, "limit": pool.window_tokens, "start": iso(start),
            "resets_at": iso(None if start is None else start + pool.window_hours * 3600)}


def pools_table(totals, today, config, events=None, now=None):
    """One entry per pool of the config, for this week: {name, budget, measured, used, level, remaining, per_day_avg,
    over_day, projected_end, committed, over_committed, by_project, window}.

    measured is False when no row of the ledger has a model of this pool at all (its tool's usage is not read yet): used,
    level, remaining and the rest are then None, never 0. over_committed is the sum of the budgets of the projects that
    used the pool when that is more than the pool holds, else None. projected_end is an estimate from the average of the days so far, and only
    when the pool would run out before the week ends."""
    if not config.pools:
        return ()
    events = events or {}
    now = now if now is not None else datetime.now().timestamp()
    monday = today - timedelta(days=today.weekday())
    elapsed = today.weekday() + 1
    seen, used, per_day, by_project = set(), {}, {}, {}
    for (day, _, _, project, _, model), (i, o, cache_write, _) in totals.items():
        name = pool_of(model, config.pools)
        if name is None:
            continue
        seen.add(name)
        when = date.fromisoformat(day)
        if _week(when, monday) == 0:
            counted = i + o + cache_write
            used[name] = used.get(name, 0) + counted
            per_day[name, when] = per_day.get((name, when), 0) + counted
            if project and counted:
                by_project.setdefault(name, {})[project] = by_project.get(name, {}).get(project, 0) + counted
    table = []
    for pool in config.pools:
        item = {"name": pool.name, "budget": pool.weekly_tokens, "measured": pool.name in seen}
        if not item["measured"]:
            item.update(used=None, level=None, remaining=None, per_day_avg=None, over_day=None, projected_end=None,
                        committed=0, over_committed=None, by_project=[], window=None)
            table.append(item)
            continue
        total = used.get(pool.name, 0)
        over_day, running = None, 0
        for n in range(elapsed):
            running += per_day.get((pool.name, monday + timedelta(days=n)), 0)
            if running > pool.weekly_tokens and over_day is None:
                over_day = (monday + timedelta(days=n)).isoformat()
        average = total // elapsed
        projected = None
        if 0 < total < pool.weekly_tokens:
            days_left = (pool.weekly_tokens - total) / (total / elapsed)  # a number, not yet a date: it can be enormous
            if days_left < (monday + timedelta(days=7) - today).days:
                projected = (today + timedelta(days=int(days_left))).isoformat()
        projects = sorted(by_project.get(pool.name, {}).items(), key=lambda kv: (-kv[1], kv[0]))
        committed = sum(config.budgets.get(p, 0) for p, _ in projects)
        item.update(window=_window(pool, events, now), used=total, level=level(total, pool.weekly_tokens, config.guard.thresholds),
                    remaining=max(0, pool.weekly_tokens - total), per_day_avg=average, over_day=over_day,
                    projected_end=projected, committed=committed,
                    over_committed=committed if committed > pool.weekly_tokens else None,
                    by_project=capped([{"project": p, "used": n} for p, n in projects], lambda x: x["project"],
                                      lambda a, b: dict(a, used=a["used"] + b["used"]), lambda: {"project": "other", "used": 0}))
        table.append(item)
    return tuple(table)


def chef_cards_of(project_list):
    """{(project, card id): status} of the cards whose `from` is "chef" (SPEC section 3). For display and this review only."""
    return {(p.name, task["id"]): task["status"] for p in project_list for task in p.tasks
            if task.get("from") == "chef" and task["id"]}


def build(usage, totals, today, config, generated, chef=None):
    """The weekly report (version 1) for `caimander report --week --json`. usage is the board's Usage, so the numbers
    shown on the board and in the report are the same ones."""
    monday = today - timedelta(days=today.weekday())
    kinds, models, crossing, cards, cache_read, unassigned = {}, {}, {}, {}, 0, 0
    chef = chef or {}
    chef_used = 0
    for (day, _, _, project, feature, model), (i, o, cache_write, read) in totals.items():
        when = date.fromisoformat(day)
        if _week(when, monday) != 0:
            continue
        counted = i + o + cache_write
        cache_read += read
        model = shown_model(model, config.pools)
        kind = kind_of(feature, config.routing)
        if (project, feature) in chef:
            chef_used += counted
        kinds[kind] = kinds.get(kind, 0) + counted
        models[model] = models.get(model, 0) + counted
        crossing[kind, model] = crossing.get((kind, model), 0) + counted
        if feature:
            cards.setdefault(kind, set()).add((project, feature))
            cards.setdefault((kind, model), set()).add((project, feature))
        else:
            unassigned += counted
    total = usage.this_week
    names = sorted(set(usage.days) | set(config.budgets))
    projects = []
    for name in names:
        used, budget = usage.projects.get(name, 0), config.budgets.get(name)
        series = usage.days.get(name, ())
        running, over_day = 0, None
        for when, n in series:
            running += n
            if budget and running > budget and over_day is None:
                over_day = when.isoformat()
        projects.append({"name": name, "used": used, "budget": budget,
                         "level": "stale" if name in usage.unreadable else level(used, budget, config.guard.thresholds),
                         "over_day": over_day, "days": [{"date": d.isoformat(), "used": n} for d, n in series]})
    def order(items, *names):
        return sorted(items, key=lambda x: (-x["used"],) + tuple(x[n] for n in names))

    def add(a, b):
        return dict(a, used=a["used"] + b["used"], **({"cards": a["cards"] + b["cards"]} if "cards" in a else {}))

    def add_projects(a, b):
        days = {d["date"]: d["used"] for d in a["days"]}
        for d in b["days"]:
            days[d["date"]] = days.get(d["date"], 0) + d["used"]
        return dict(a, used=a["used"] + b["used"], days=[{"date": k, "used": v} for k, v in sorted(days.items())])

    projects = capped(order(projects, "name"), lambda x: x["name"], add_projects,
                      lambda: {"name": "other", "used": 0, "budget": None, "level": "none", "over_day": None, "days": []})
    return {
        "version": VERSION, "generated": generated.isoformat(timespec="seconds"),
        "week": {"start": monday.isoformat(), "end": (monday + timedelta(days=7)).isoformat(), "today": today.isoformat()},
        "counted": "input+output+cache_write",
        "totals": {"used": total, "cache_read": cache_read, "last_week": usage.last_week, "prev_week": usage.prev_week},
        "by_kind": capped(order([{"kind": k, "used": n, "cards": len(cards.get(k, ()))} for k, n in kinds.items()], "kind"),
                          lambda x: x["kind"], add, lambda: {"kind": "other", "used": 0, "cards": 0}),
        "by_model": capped(order([{"model": m, "used": n} for m, n in models.items()], "model"),
                           lambda x: x["model"], add, lambda: {"model": "other", "used": 0}),
        "by_kind_model": capped(order([{"kind": k, "model": m, "used": n, "cards": len(cards.get((k, m), ()))}
                                       for (k, m), n in crossing.items()], "kind", "model"),
                                lambda x: (x["kind"], x["model"]), add,
                                lambda: {"kind": "other", "model": "other", "used": 0, "cards": 0}),
        "projects": projects,
        "unassigned": {"used": unassigned, "share": round(unassigned / total, 4) if total else 0.0},
        "chef_cards": {"cards": len(chef), "finished": sum(s == "done" for s in chef.values()), "used": chef_used},
        "pools": list(usage.pools),
        "quality": {"stale": usage.guard_stale is not None, "unreadable_projects": sorted(usage.unreadable),
                    "invalid_lines": usage.invalid_lines, "truncated_files": usage.truncated_files,
                    "worktrees_truncated": usage.worktrees_truncated,
                    "notes_count": len(usage.notes)},
    }
