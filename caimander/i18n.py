"""Every text a person reads, in English and Traditional Chinese.

A key missing from one table is a test failure (tests/test_i18n.py), never a key on screen.
"X.one" is used instead of "X" when n == 1.
"""
import os

LANGS = ("en", "zh-Hant")

EN = {
    # board: sections and states
    "status.waiting": "Needs you", "status.doing": "In progress", "status.todo": "To do", "status.done": "Done",
    "state.working": "working", "state.idle": "idle", "state.blocked": "blocked", "state.done": "done",
    "state.unknown": "status unavailable", "state.idle_or_done": "idle or done",
    "strip.bad": "{n} malformed status files: {names}", "strip.bad.one": "1 malformed status file: {names}",
    "strip.unsupported": "{n} status files of an unsupported version: {names}",
    "strip.unsupported.one": "1 status file of an unsupported version: {names}",
    "strip.missing": "{n} agents with no status file yet: {names}",
    "strip.missing.one": "1 agent with no status file yet: {names}",
    "masked": "[hidden]",
    "invalid_file_name": "invalid file name #{n}",
    # board: punctuation
    "sep.list": ", ", "sep.dot": " · ",
    # board: cards
    "card.reply_to": "Reply to {who}", "card.title": "Full title", "card.desc": "Description",
    "card.from_chef": "From chef", "card.opened": "Opened by", "card.opened_chef": "chef",
    "card.id": "ID", "card.owner": "Owner", "card.tokens": "Tokens, 7 days", "card.shots": "Screenshots",
    "card.shot_alt": "{title} screenshot {n}",
    "empty.tasks": "0 cards: the status files list no tasks.",
    "empty.waiting": "Nothing needs you", "empty.doing": "Nothing in progress",
    "more_cards": "{n} more", "more_cards.one": "1 more",
    "talk.owner": "Message the project owner", "talk.reply": "Reply",
    # board: project column and header
    "details": "Details", "stale_chip": "Stale · {age}",
    "age.hours": "{n}h ago", "age.days": "{n}d ago",
    "stale_note": "<b>{who} has not updated its status file for over 2 hours</b>. "
                  "Last update {time}; this may be out of date.",
    "tokens_7d": "Tokens · 7 days",
    "tile.waiting": "Needs you", "tile.blocked": "Blocked", "tile.over": "Over budget",
    "strip.title": "Needs attention:", "strip.invalid_lines": "{n} invalid usage lines",
    "strip.invalid_lines.one": "1 invalid usage line",
    "strip.truncated": "{n} usage files over 4 MiB, only the start was read",
    "strip.truncated.one": "1 usage file over 4 MiB, only the start was read",
    "strip.run_check": "Run caimander check on that machine",
    "week.last": "Last week", "week.change": " {percent} vs. prior week", "week.now": "This week (since Mon)",
    "updated_summary": "Updated {time}{sep}{machines}, {agents}{sep}{projects} on {pages}",
    "n.machines": "{n} machines read", "n.machines.one": "1 machine read",
    "n.agents": "{n} agents", "n.agents.one": "1 agent",
    "n.projects": "{n} projects", "n.projects.one": "1 project",
    "n.pages": "{n} pages", "n.pages.one": "1 page",
    "n.cards": "{n} cards", "n.cards.one": "1 card",
    "page.number": "Page {n}", "page.waiting": "Needs you {n}",
    "page.none": "Nothing needs you", "page.open": "Open", "page.current": "Current page",
    "fold.open": "Show", "fold.close": "Hide",
    "board.empty": "No status files yet. Ask your agents to write one to ~/.caimander/status/ "
                   "following SPEC.md.",
    "footer": "Read-only · does not refresh itself, reload for the latest · open a card for details · "
              "select a page bar to switch pages · token tables cover 7 days; budgets start Monday 00:00 "
              "and count input, output and cache writes · k = thousand, M = million tokens",
    # board: budget and usage
    "budget.unreadable": "Can't read this week's usage", "budget.used": "Used this week <b>{used}</b>",
    "budget.none": "No budget set", "budget.limit": "Budget {limit}",
    "budget.over": "Over budget", "budget.warn": "Near budget", "budget.ok": "Weekly budget",
    "budget.aria": "{percent}% of this week's budget used",
    
    "budget.how": "To set a budget, add budgets to config.json.",
    "usage.unreadable": "Can't read token usage.", "usage.empty": "No usage in the last 7 days.",
    "usage.unassigned": "Unassigned", "usage.total": "Total", "usage.sum": "Total",
    "usage.caption": "{project} token usage",
    "skills.title": "Skills each card used · 7 days",
    "skills.caption": "{project} skills used per card, last 7 days", "skills.card": "Card",
    "skills.used": "Skills (times used)",
    "usage.cache_read": "Cache reads <b>{tokens}</b>, not counted toward the budget.",
    # project page
    "page.back": "← Back to board", "page.summary": "Updated {time}{sep}{agents}{sep}{cards}",
    "info.title": "Project", "ask.title": "Your call {n}",
    "ask.small": "Reply to {who}{sep}ID {id}", "ask.small_linked": "{who}{sep}ID {id}",
    "spread.title": "Tasks by status", "agents.title": "Agents and status files",
    "week.title": "This week's budget and usage", "matrix.title": "By feature and agent",
    "all.title": "All tasks",
    "col.agent": "agent", "col.machine": "machine", "col.state": "State", "col.file": "Status file",
    "col.updated": "Updated", "col.status": "Status", "col.title": "Title and description",
    "file.ok": "OK", "file.stale": "Stale", "file.legacy": "legacy",
    # sources
    "source.unreachable": "Can't read {machine}", "source.dirs_unreadable": "{machine}: {n} status folder(s) cannot be read", "source.no_states": "No agent states from {machine}",
    "remote.no_tokens": "No token data from {machine} yet",
    "remote.old_tokens": "Token data from {machine} is as of {time}",
    # cli and server
    "cli.error": "Error: {message}",
    "cli.legacy": "legacy format: upgrade to CSF v0 (add csf, agent, project)",
    "cli.ok": "OK", "cli.ok_stale": "OK (stale: not updated for over 2 hours)",
    "help.check": "validate one status file", "help.serve": "serve the board (127.0.0.1 only)",
    "help.render": "write the board as static HTML",
    "help.usage": "print this machine's token totals (read by another machine)",
    "cli.report_failed": "caimander: the report could not be made ({kind})",
    "guard.role_unknown": "caimander guard: CAIMANDER_ROLE has a value this version does not know, so tool calls are refused. Start the session with CAIMANDER_ROLE=chef, or without the variable.",
    "guard.chef_denied": "caimander guard: this session is the chef and may only run caimander board, usage, report, guard status and herdr agent list, get, read, prompt (a message to a project's PM). Put the rest on the user's waiting list.",
    "help.chef_watch": "check the rules once and, if one fires and the chef is idle, wake it with a short fixed message (--dry-run: only say what it would do)",
    "help.board": "print the whole board as JSON for the chef role: projects, cards, waiting, levels, pools (read-only)",
    "help.report": "print this week's report as JSON: tokens by kind of card, by model and by project, and the quota pools",
    "serve.url": "caimander on http://127.0.0.1:{port}/b/<token>/ , token in {path}",
    "serve.url_local": "caimander on http://127.0.0.1:{port}/ (no token on this machine)",
    "token.short": "token file too short, delete it and restart: {path}",
    # status file errors (never contain file content)
    "spec.not_found": "file not found", "spec.symlink": "must not be a symlink",
    "spec.cannot_open": "cannot open", "spec.not_regular": "not a regular file",
    "spec.cannot_read": "cannot read", "spec.csf_integer": "csf: must be an integer",
    "spec.csf_version": "csf: unsupported version", "spec.future": "updated: more than 5 minutes ahead",
    "spec.pattern": "does not match the format", "spec.too_big": "file larger than 128 KiB",
    "spec.utf8": "not UTF-8", "spec.syntax": "JSON syntax error (line {line}, column {column})",
    "spec.number": "invalid JSON number", "spec.top": "top level must be an object",
    "spec.depth": "nested too deeply", "spec.nan": "NaN and Infinity are not allowed",
    "spec.duplicate_key": "duplicate key", "spec.missing": "{field}: required field is missing",
    "spec.name": "{field}: only a-z 0-9 . _ -, starting with a letter or digit, at most 64 characters",
    "spec.enum": "{field}: must be one of {values}", "spec.string": "{field}: must be a string",
    "spec.too_long": "{field}: longer than {limit} characters",
    "spec.invisible": "{field}: invisible or direction-changing characters are not allowed",
    "spec.control": "{field}: control characters and line breaks are not allowed",
    "spec.control_desc": "{field}: control characters are not allowed (line breaks are fine)",
    "spec.time": "updated: must be an ISO 8601 time",
    "spec.time_zone": "updated: must be an ISO 8601 time with a time zone",
    "spec.year": "updated: year must be 2000 to 9999", "spec.bad_time": "updated: not a valid time",
    "spec.tasks_array": "tasks: must be an array", "spec.tasks_many": "tasks: more than {limit}",
    "spec.task_object": "tasks[{i}]: must be an object",
    "spec.agent_name": "agent: does not match the file name (it must be <agent>.json)",
    "spec.id_repeat": "{field}: repeats an earlier task", "spec.empty": "{field}: must not be empty",
    "spec.list_max": "{field}: must be an array of at most {limit}",
    "spec.file_name": "file name: must be <agent>.json",
    # config errors
    "config.owner": "config: projects.{project}.owner must be an agent name (a-z 0-9 . _ -)",
    "config.reply_url": "config: reply_url may only use {{project}}, {{owner}} and {{task}}, "
                        "each as a whole query value such as ?task={{task}}",
    "config.status_required": "config: status_required must be an array of agent name patterns (a-z 0-9 . _ - with * and ?)",
    "spec.budget": "{field} must be a whole number of tokens from 1 to {limit}",
    "config.guard": "config: guard takes enabled (true/false), warn <= block_prompt <= block_tool (percent), "
                    "max_age (seconds) and exempt (an array of agent names)",
    "config.routing": "config: routing is an array (at most 100) of {{prefix, ai, budget}}; prefix is lower-case "
                      "letters, digits . _ -, and each needs an ai (a model name) or a budget (tokens)",
    "config.pools": "config: pools is an object (at most 8) of name -> {{weekly_tokens, models}}; weekly_tokens is a whole "
                    "number of tokens, models an array of 1 to 10 model-name prefixes",
    "config.chef_watch": "config: chef_watch is an object with only enabled (true/false), agent (a name), every (300 to 86400 seconds), max_per_hour (1 to 12), max_per_day (1 to 48), waiting_min, waiting_hours, unassigned_percent, blocked_minutes, stalled_hours (whole numbers) and quiet_hours (two times like [\"23:00\", \"07:00\"])",
    "pool.title": "Pools · this week",
    "pool.note": "Each provider counts on its own; the weekly allowance is your estimate in config, and tokens of different pools don't add up.",
    "pool.ok": "Used",
    "pool.warn": "Near allowance",
    "pool.over": "Over allowance",
    "pool.figures": "{used} of ~{budget}",
    "pool.aria": "{name}: {p}% of this week's estimated allowance used",
    "pool.pace": "About {avg} a day: runs out around {day}",
    "pool.pace_ok": "About {avg} a day: lasts the week",
    "pool.pace_over": "About {avg} a day: {gap} past the estimate",
    "pool.est": "estimate",
    "pool.top": "Most used by {project} ({share}%)",
    "pool.uncounted": "Not counted",
    "pool.uncounted_why": "{name} usage can't be read yet, so this is unknown, not zero.",
    "pool.uncounted_budget": "Estimated weekly allowance {budget}",
    "pool.committed": "Project budgets add up to {sum}, {gap} more than this pool",
    "card.ai": "Suggested AI", 
    "guard.stalled": "Guard stopped: its data was last made {age}, so nothing is being limited. Keep caimander running.",
    "guard.notify.stalled": "The guard's data has stopped updating ({minutes} min), so nothing is being limited. "
                            "Keep caimander running.",
    "guard.stalled_off": "Guard stopped: its data is dated in the future (is this computer's clock right?), so nothing is being limited. Keep caimander running.",
    "guard.notify.off": "The guard's data is dated in the future (is the clock right?), so nothing is being limited.",
    "guard.subject_unknown": "this work", "age.off": "clock is off",
    "guard.help.stale_off": "The usage data is dated in the future, so this computer's clock may be wrong and these numbers may be off; nothing is paused automatically meanwhile. Check the clock and keep caimander running.",
    "guard.old_note": "The guard's data had gone out of date, so it let everything through until this scan",
    "guard.say_warn": "caimander: {subject} has used {percent}% of its token budget. It is getting close to the limit.",
    "guard.say_wrapup": "caimander: {subject} has used {percent}% of its token budget, so the budget is used up. "
                        "Please wrap up now: save your files, commit, and update your progress.",
    "guard.say_deny": "caimander: {subject} has used {percent}% of its token budget, so this step was stopped. "
                  "Please tell the user.",
    "guard.protected": "caimander: changing the guard's limits is for the user to do, in a terminal. Please tell the user.",
    "guard.unreadable": "caimander: this step could not be checked, so it was stopped. Please tell the user.",
    "guard.terminal_only": "caimander: run this yourself in a terminal; it is not available to an agent.",
    "guard.usage": "usage: caimander guard claude|codex|agy | status | install claude|codex|agy [--apply] | "
                   "uninstall claude|codex|agy [--apply] | allow <project/card> --tokens N",
    "guard.cannot_open": "cannot open the settings file", "guard.not_json": "the settings file is not valid JSON",
    "guard.unknown_format": "Not changed: the settings file is in a form caimander does not know ({error}).",
    "guard.already": "Already installed: nothing to change.",
    "guard.nothing_to_remove": "Nothing of caimander's is installed: nothing to change.",
    "guard.will_change": "Will change {path}:", "guard.dry_run": "Dry run: nothing written. Add --apply to write it.",
    "guard.backup": "Backed up to {name}", "guard.done": "Done.",
    "guard.mismatch": "written in the file, but not run: the command is not the one install writes now ({commands}). "
                      "Run install --apply again",
    "guard.codex_trust": " \u00b7 Codex runs it only after you trust it in /hooks (again after a new install)",
    "guard.slow": ", and it works, but this time it took {n} seconds (the machine may be busy)",
    "guard.data_off": "guard data: the guard is turned off in the config, so nothing is limited",
    "guard.ineffective": "written in the file but not working: its command did not run (or took over 10 seconds). "
                         "Run install --apply again",
    "guard.on": "installed", "guard.off": "not installed", "guard.alongside": ", next to other hooks",
    "guard.alone": ", no other hooks",
    "guard.data_none": "guard data: none yet (it is written by each scan once guard.enabled is true)",
    "guard.data_fresh": "guard data: updated {minutes} min ago",
    "guard.data_stale": "guard data: out of date ({minutes} min ago); the guard lets everything through",
    "guard.bad_key": "name a project or a card as project/card", "guard.unknown_key": "no such project or card in the limits file",
    "guard.bad_tokens": "--tokens must be a whole number from 1 to {limit}",
    "guard.override_unreadable": "the override file cannot be read, so it was left alone",
    "guard.allowed": "Added {tokens} tokens to {key}.",
    "age.minutes": "{n}m ago", "guard.self_over": "Over its own budget {p}%, reminder only", "guard.wiped": "The guard's memory was cleared; its numbers start again from the ledger",
    "guard.worktrees_truncated": "{n} git worktrees were not listed for the guard (at most 100 for a project); a session in one of them is not held to its project",
    "guard.new_agent": "Newly limited by the guard (not in your agents mapping): {names}", "guard.regressed": "Usage went down since the last scan, so the guard kept the higher numbers",
    "guard.io_error": "Could not write the file, so nothing was changed", "guard.self_set": "(set by the agent)",
    "guard.ok": "On track {p}%", "guard.warn": "Running low {p}%",
    "guard.hold": "Budget used up, new work paused {p}%", "guard.stop": "Far over budget, all work stopped {p}%",
    "guard.stale": "Usage unknown for now \u00b7 {age}", "guard.none": "No limit set",
    "guard.suggest": "Suggested <b>{ai}</b>", "guard.budget": "7-day budget <b>{used} / {limit}</b>",
    "guard.no_budget": "used <b>{used}</b>", "guard.card_used": "7-day use <b>{used}</b>", "guard.gap": " ", "guard.sep": " \u00b7 ", "guard.used": "{used} / {limit} this week",
    "guard.chef": "Chef this week \u00b7 {label}", "guard.chef_aria": "{p}% of the chef's weekly allowance used",
    "guard.chef_here": "{used} of it on this project \u00b7 {n} cards opened by the chef",
    "guard.chef_here1": "{used} of it on this project \u00b7 1 card opened by the chef",
    "guard.aria": "{p}% of this week's budget used; reminder at 80%, new work paused at 100%, everything stops at 110%",
    "guard.help.hold": "This week's budget is used up. The AI takes no new prompts and is told to wrap up: save, commit and update its progress. "
                       "To go on, raise this project's weekly budget.",
    "guard.help.stop": "Usage is more than 10% over budget, so the AI has stopped, including the work it was on. "
                       "To go on, raise this project's weekly budget.",
    # not the design's wording: with old data nothing is paused, it does not "follow the real usage"
    "guard.help.stale": "The last usage came in {age}, so these numbers may be out of date, and nothing is "
                        "paused automatically meanwhile. To fix it, keep caimander running.",
    "guard.help.none": "This project has no weekly limit, so it never pauses. To keep usage in check, "
                       "set a weekly budget for it.",
    "guard.notify.warn": "{p}% of this week's budget is used. When it runs out, the AI will pause new work.",
    "guard.how": "To change it, edit weekly_tokens for this project under budgets in config.json.",
    "config.skills": 'config: skills must be "all", "none" or an array of skill names (a-z 0-9 . _ : -)',
    "config.tailnet_logins": "config: tailnet_logins must be an array of at most 8 login names "
                             "(1 to 254 visible ASCII characters, no spaces)",
    "config.bin": "config: {field} must be an absolute path (or start with ~/) using only a-z A-Z 0-9 . _ / -, without ..",
    "config.top": "config: top level must be an object", "config.lang": 'config: lang must be "en" or "zh-Hant"',
    "config.bool": "config: {field} must be true or false",
    "config.machines": "config: machine names must be unique",
    "config.images": 'config: images must look like {{"enabled": true, "max_kb": 500}}',
    "config.max_kb": "config: images.max_kb must be an integer from 1 to 10240",
    "config.named": "config: {field} must map names to objects",
    "config.link_keys": "{field} must be an object with keys of a-z 0-9 . _ -",
    "config.own_links": "{field}: at most {limit} custom keys",
    "config.url": "{field}: only https:// URLs, without credentials, spaces, quotes or angle brackets, "
                  "at most {limit} characters",
    "config.agent_project": "config: agents.{agent}.project is not valid",
    "config.machine": "config: machine may only use a-z 0-9 . _ -",
    "config.status_dirs": "config: status_dirs must be an array of strings",
    "config.remotes": "config: remotes must be an array of objects",
    "config.host": "config: a host in remotes is not valid",
    "config.remote_bool": "config: herdr and usage in remotes must be true or false",
    "config.budgets": "config: budgets must be an object",
    "config.budget_name": "config: project names in budgets may only use a-z 0-9 . _ -",
    "config.weekly": "config: budgets.{project}.weekly_tokens must be a positive integer",
}

ZH = {
    "status.waiting": "等你確認", "status.doing": "進行中", "status.todo": "待辦", "status.done": "完成",
    "state.working": "工作中", "state.idle": "閒置", "state.blocked": "卡住", "state.done": "完成",
    "state.unknown": "狀態無法取得", "state.idle_or_done": "閒置或完成",
    "strip.bad": "進度檔格式錯誤 {n}：{names}", "strip.unsupported": "進度檔版本不支援 {n}：{names}",
    "strip.missing": "尚無進度檔 {n}：{names}",
    "masked": "[已遮罩]",
    "invalid_file_name": "無效檔名 #{n}",
    "sep.list": "、", "sep.dot": "・",
    "card.reply_to": "到 {who} 回覆", "card.title": "完整標題", "card.desc": "描述",
    "card.from_chef": "主廚開卡", "card.opened": "開卡", "card.opened_chef": "主廚",
    "card.id": "代號", "card.owner": "負責", "card.tokens": "Token 7 天", "card.shots": "截圖",
    "card.shot_alt": "{title} 截圖 {n}",
    "empty.tasks": "0 張卡：進度檔裡沒有任務。",
    "empty.waiting": "沒有等你的事", "empty.doing": "沒有進行中的事",
    "more_cards": "另有 {n} 張",
    "talk.owner": "跟負責人溝通", "talk.reply": "回覆",
    "details": "詳細", "stale_chip": "過期・{age}",
    "age.hours": "{n} 小時前", "age.days": "{n} 天前",
    "stale_note": "<b>{who} 超過 2 小時沒更新進度檔</b>，最後更新 {time}，內容不一定還是現況。",
    "tokens_7d": "Token・近 7 天",
    "tile.waiting": "等你確認", "tile.blocked": "卡住", "tile.over": "超出配額",
    "strip.title": "需要留意：", "strip.invalid_lines": "usage 紀錄有 {n} 行無效",
    "strip.truncated": "{n} 個 usage 檔超過 4 MiB，只讀前段",
    "strip.run_check": "請在該機器上用 caimander check 檢查",
    "week.last": "上週 token", "week.change": " 比前一週 {percent}", "week.now": "本週到目前（週一起）",
    "updated_summary": "更新於 {time}{sep}{machines}、{agents}{sep}{projects}，{pages}",
    "n.machines": "讀到 {n} 台機器", "n.agents": "{n} 個 agent", "n.projects": "{n} 個專案",
    "n.pages": "分 {n} 頁", "n.cards": "{n} 張卡",
    "page.number": "第 {n} 頁", "page.waiting": "等你確認 {n}",
    "page.none": "沒有等你的事", "page.open": "打開這頁", "page.current": "目前這頁",
    "fold.open": "展開", "fold.close": "收合",
    "board.empty": "還沒有任何進度檔。請 agent 照 SPEC.md 寫到 ~/.caimander/status/。",
    "footer": "只讀・不會自動更新，重新整理頁面看最新狀態・點卡片看詳細・點頁碼列換頁・"
              "token 表是近 7 天；配額週一 00:00 起算，計入 input、output、寫入快取；k = 千、M = 百萬 token",
    "budget.unreadable": "本週用量讀不到", "budget.used": "本週已用 <b>{used}</b>",
    "budget.none": "未設配額", "budget.limit": "配額 {limit}",
    "budget.over": "超出配額", "budget.warn": "接近配額", "budget.ok": "本週配額",
    "budget.aria": "本週已用 {percent}%",
    
    "budget.how": "要設配額，在 config.json 加 budgets。",
    "usage.unreadable": "讀不到 token 用量。", "usage.empty": "近 7 天沒有用量。",
    "usage.unassigned": "未分類", "usage.total": "總計", "usage.sum": "合計",
    "usage.caption": "{project} token 用量",
    "skills.title": "每張卡用到的 skill・近 7 天",
    "skills.caption": "{project} 每張卡用到的 skill，近 7 天", "skills.card": "卡片",
    "skills.used": "Skill（次數）",
    "usage.cache_read": "讀取快取另計 <b>{tokens}</b>，不算進配額。",
    "page.back": "← 回總覽", "page.summary": "更新於 {time}{sep}{agents}{sep}{cards}",
    "info.title": "專案資訊", "ask.title": "等你拍板 {n}",
    "ask.small": "到 {who} 回覆{sep}代號 {id}", "ask.small_linked": "{who}{sep}代號 {id}",
    "spread.title": "任務分布", "agents.title": "Agent 與進度檔",
    "week.title": "本週配額與用量", "matrix.title": "依 feature 與 agent", "all.title": "全部任務",
    "col.agent": "agent", "col.machine": "機器", "col.state": "狀態", "col.file": "進度檔",
    "col.updated": "最後更新", "col.status": "狀態", "col.title": "完整標題與描述",
    "file.ok": "正常", "file.stale": "過期", "file.legacy": "舊版",
    "source.unreachable": "讀不到 {machine}", "source.dirs_unreadable": "{machine} 有 {n} 個狀態目錄無法讀取", "source.no_states": "{machine} 的 agent 狀態無法取得",
    "remote.no_tokens": "{machine} 的 token 還讀不到",
    "remote.old_tokens": "{machine} 的 token 資料停在 {time}",
    "cli.error": "錯誤：{message}",
    "cli.legacy": "舊版格式：請升級成 CSF v0（加上 csf、agent、project）",
    "cli.ok": "OK", "cli.ok_stale": "OK（過期：超過 2 小時沒更新）",
    "help.check": "驗證一個進度檔", "help.serve": "啟動看板（只聽 127.0.0.1）",
    "help.render": "把看板輸出成靜態 HTML", "help.usage": "輸出本機的 token 加總（給另一台機器讀）",
    "cli.report_failed": "caimander: 無法產生報告（{kind}）",
    "guard.role_unknown": "caimander guard：CAIMANDER_ROLE 的值不認得，所以工具呼叫一律拒絕。請用 CAIMANDER_ROLE=chef 啟動，或不要設這個變數。",
    "guard.chef_denied": "caimander guard：這個 session 是主廚，只能執行 caimander board、usage、report、guard status，以及 herdr agent list、get、read、prompt（傳訊息給專案的 PM）。其餘請放進使用者的等待清單。",
    "help.chef_watch": "檢查一次規則；有規則觸發而且主廚閒著時，用一則固定格式的短訊息叫醒它（--dry-run：只說明會做什麼）",
    "help.board": "把整個看板輸出成 JSON 給主廚角色：專案、卡片、等待、等級、額度池（唯讀）",
    "help.report": "把本週報告輸出成 JSON：按卡片類型、模型、專案的 token，以及額度池",
    "serve.url": "caimander 在 http://127.0.0.1:{port}/b/<token>/ ，token 在 {path}",
    "serve.url_local": "caimander 在 http://127.0.0.1:{port}/ （本機不用 token）",
    "token.short": "token 檔太短，刪掉它再重啟：{path}",
    "spec.not_found": "找不到檔案", "spec.symlink": "不能是 symlink",
    "spec.cannot_open": "無法開啟", "spec.not_regular": "不是一般檔案",
    "spec.cannot_read": "無法讀取", "spec.csf_integer": "csf: 必須是整數",
    "spec.csf_version": "csf: 版本不支援", "spec.future": "updated: 比現在晚超過 5 分鐘",
    "spec.pattern": "格式不符", "spec.too_big": "檔案超過 128 KiB",
    "spec.utf8": "不是 UTF-8", "spec.syntax": "JSON 語法錯誤（第 {line} 行第 {column} 字）",
    "spec.number": "JSON 數字不合法", "spec.top": "最外層必須是物件",
    "spec.depth": "巢狀太深", "spec.nan": "不允許 NaN 或 Infinity",
    "spec.duplicate_key": "有重複的 key", "spec.missing": "{field}: 缺少必填欄位",
    "spec.name": "{field}: 只能用 a-z 0-9 . _ -，開頭是字母或數字，最多 64 字",
    "spec.enum": "{field}: 只能是 {values}", "spec.string": "{field}: 必須是字串",
    "spec.too_long": "{field}: 超過 {limit} 字",
    "spec.invisible": "{field}: 不能有看不見或改變文字方向的字元",
    "spec.control": "{field}: 不能有控制字元或換行",
    "spec.control_desc": "{field}: 不能有控制字元（換行除外）",
    "spec.time": "updated: 必須是 ISO 8601 時間",
    "spec.time_zone": "updated: 必須是帶時區的 ISO 8601 時間",
    "spec.year": "updated: 年份要在 2000 到 9999 之間", "spec.bad_time": "updated: 不是有效的時間",
    "spec.tasks_array": "tasks: 必須是陣列", "spec.tasks_many": "tasks: 超過 {limit} 個",
    "spec.task_object": "tasks[{i}]: 必須是物件",
    "spec.agent_name": "agent: 跟檔名不一致（檔名要是 <agent>.json）",
    "spec.id_repeat": "{field}: 跟前面的任務重複", "spec.empty": "{field}: 不能是空的",
    "spec.list_max": "{field}: 必須是最多 {limit} 個的陣列",
    "spec.file_name": "檔名: 必須是 <agent>.json",
    "config.owner": "config: projects.{project}.owner 必須是 agent 名稱（a-z 0-9 . _ -）",
    "config.reply_url": "config: reply_url 只能用 {{project}}、{{owner}}、{{task}}，而且要放在完整的查詢值，例如 ?task={{task}}",
    "config.status_required": "config: status_required 必須是 agent 名稱樣式的陣列（a-z 0-9 . _ - 加上 * 和 ?）",
    "spec.budget": "{field} 必須是 1 到 {limit} 的整數 token 數",
    "config.guard": "config: guard 只能有 enabled（true/false）、warn <= block_prompt <= block_tool（百分比）、"
                    "max_age（秒）和 exempt（agent 名稱陣列）",
    "config.routing": "config: routing 是最多 100 筆的陣列，每筆 {{prefix, ai, budget}}；prefix 是小寫字母、數字和 . _ -，"
                      "且至少要有 ai（模型名稱）或 budget（token）",
    "config.pools": "config: pools 是最多 8 個的物件，名稱對應 {{weekly_tokens, models}}；weekly_tokens 是 token 整數，"
                    "models 是 1 到 10 個模型名稱前綴的陣列",
    "config.chef_watch": "config: chef_watch 是物件，只能有 enabled（true/false）、agent（名稱）、every（300 到 86400 秒）、max_per_hour（1 到 12）、max_per_day（1 到 48）、waiting_min、waiting_hours、unassigned_percent、blocked_minutes、stalled_hours（整數），以及 quiet_hours（兩個時間，例如 [\"23:00\", \"07:00\"]）",
    "pool.title": "額度池・本週",
    "pool.note": "各供應商分開算；週額度是你在 config 填的估計，不同池的 token 不相加。",
    "pool.ok": "已用",
    "pool.warn": "接近額度",
    "pool.over": "超出額度",
    "pool.figures": "{used} / 估 {budget}",
    "pool.aria": "{name} 本週已用估計額度的 {p}%",
    "pool.pace": "每天約 {avg}，照這速度約 {day}用完",
    "pool.pace_ok": "每天約 {avg}，照這速度本週用不完",
    "pool.pace_over": "每天約 {avg}，已超過估計額度 {gap}",
    "pool.est": "估計",
    "pool.top": "用最多：{project}（{share}%）",
    "pool.uncounted": "未計入",
    "pool.uncounted_why": "還讀不到 {name} 的用量，所以不是 0，而是不知道。",
    "pool.uncounted_budget": "估計週額度 {budget}",
    "pool.committed": "各專案配額加起來 {sum}，比這個池多 {gap}",
    "card.ai": "建議用的 AI", 
    "guard.stalled": "守門資料停了：最後一次更新是 {age}，目前不會擋任何工作。請讓 caimander 保持執行。",
    "guard.notify.stalled": "守門資料停了（{minutes} 分鐘沒更新），目前不會擋任何工作。請讓 caimander 保持執行。",
    "guard.stalled_off": "守門資料停了：它的時間在未來（這台電腦的時間對嗎？），目前不會擋任何工作。請讓 caimander 保持執行。",
    "guard.notify.off": "守門資料停了：它的時間在未來（電腦時間對嗎？），目前不會擋任何工作。",
    "guard.subject_unknown": "這項工作", "age.off": "時間有誤",
    "guard.help.stale_off": "用量資料的時間在未來，可能是這台電腦的時間不對，所以這裡的數字可能不準，這段時間也不會自動暫停任何工作。請確認電腦時間，並讓 caimander 保持執行。",
    "guard.old_note": "守門資料曾經過舊，到這次掃描之前一律放行",
    "guard.say_warn": "caimander：{subject} 已用掉 token 額度的 {percent}%，快到上限了。",
    "guard.say_wrapup": "caimander：{subject} 已用掉 token 額度的 {percent}%，預算用完了。請收尾：存檔、commit、更新進度。",
    "guard.say_deny": "caimander：{subject} 已用掉 token 額度的 {percent}%，所以這一步先擋下。"
                  "請告訴使用者。",
    "guard.protected": "caimander：改守門的額度要由使用者在終端機自己做。請告訴使用者。",
    "guard.unreadable": "caimander：這一步無法檢查，所以先擋下。請告訴使用者。",
    "guard.terminal_only": "caimander：請自己在終端機執行，agent 不能用這個指令。",
    "guard.usage": "用法：caimander guard claude|codex|agy | status | install claude|codex|agy [--apply] | "
                   "uninstall claude|codex|agy [--apply] | allow <專案/卡片> --tokens N",
    "guard.cannot_open": "打不開設定檔", "guard.not_json": "設定檔不是合法的 JSON",
    "guard.unknown_format": "沒有改動：設定檔的格式 caimander 不認得（{error}）。",
    "guard.already": "已經裝好了，沒有要改的。",
    "guard.nothing_to_remove": "沒有 caimander 加的項目，沒有要改的。",
    "guard.will_change": "會修改 {path}：", "guard.dry_run": "只是預覽，沒有寫入。要寫入請加 --apply。",
    "guard.backup": "已備份為 {name}", "guard.done": "完成。",
    "guard.mismatch": "已寫入，但沒有執行：指令和目前的安裝不同（{commands}）。請再跑一次 install --apply",
    "guard.codex_trust": "・Codex 要在 /hooks 信任後才會執行（重新 install 後要再信任一次）",
    "guard.slow": "，生效，但這次花了 {n} 秒（機器可能很忙）",
    "guard.data_off": "守門資料：config 裡守門是關閉的，所以不會限制任何工作",
    "guard.ineffective": "已寫入但未生效：hook 的指令跑不起來（或超過 10 秒）。請再執行一次 install --apply",
    "guard.on": "已安裝", "guard.off": "未安裝", "guard.alongside": "，和其他 hook 並列",
    "guard.alone": "，沒有其他 hook",
    "guard.data_none": "守門資料：還沒有（guard.enabled 開啟後，每次掃描都會寫）",
    "guard.data_fresh": "守門資料：{minutes} 分鐘前更新",
    "guard.data_stale": "守門資料：過舊（{minutes} 分鐘前），守門一律放行",
    "guard.bad_key": "請用 專案/卡片 指定專案或卡片", "guard.unknown_key": "限額檔裡沒有這個專案或卡片",
    "guard.bad_tokens": "--tokens 必須是 1 到 {limit} 的整數",
    "guard.override_unreadable": "放行檔讀不了，所以沒有動它",
    "guard.allowed": "已替 {key} 加 {tokens} 個 token。",
    "age.minutes": "{n} 分鐘前", "guard.self_over": "超過自訂額度 {p}%，只提醒", "guard.wiped": "守門記憶被清掉了，數字從帳本重新算起",
    "guard.worktrees_truncated": "有 {n} 個 git worktree 沒列進守門名單（一個專案最多 100 個）；在那裡的工作階段不受專案額度限制",
    "guard.new_agent": "守門新納管（不在你的 agents 對照裡）：{names}", "guard.regressed": "用量比上次掃描還低，守門沿用較高的數字",
    "guard.io_error": "寫不進檔案，所以沒有改動", "guard.self_set": "（agent 自訂）",
    "guard.ok": "用量正常 {p}%", "guard.warn": "配額快用完 {p}%",
    "guard.hold": "配額用完，已暫停新工作 {p}%", "guard.stop": "超出太多，已全部停下 {p}%",
    "guard.stale": "用量暫時不明・{age}", "guard.none": "沒設上限",
    "guard.suggest": "建議 <b>{ai}</b>", "guard.budget": "7 天配額 <b>{used} / {limit}</b>",
    "guard.no_budget": "已用 <b>{used}</b>", "guard.card_used": "7 天已用 <b>{used}</b>", "guard.gap": "", "guard.sep": "\u3000", "guard.used": "本週 {used} / {limit}",
    "guard.chef": "主廚本週額度\u30fb{label}", "guard.chef_aria": "主廚本週額度已用 {p}%",
    "guard.chef_here": "其中用在這個專案 {used}\u30fb主廚開的卡 {n} 張",
    "guard.chef_here1": "其中用在這個專案 {used}\u30fb主廚開的卡 1 張",
    "guard.aria": "本週配額已用 {p}%；用到 80% 提醒，100% 暫停新工作，110% 全部停下",
    "guard.help.hold": "本週的配額用完了，AI 不再接新的指令，並被要求收尾：存檔、commit、更新進度。要繼續，請提高這個專案的本週配額。",
    "guard.help.stop": "用量超過配額一成，AI 已經全部停下，連手上的工作也暫停了。要繼續，請提高這個專案的本週配額。",
    # 和設計稿不同：資料過舊時什麼都不會被暫停，並不是「仍照實際用量判斷」
    "guard.help.stale": "最後一次收到用量是 {age}，所以這裡的數字可能不是最新的，這段時間也不會自動暫停任何工作。要恢復，請讓 caimander 保持執行。",
    "guard.help.none": "這個專案沒設每週上限，所以不會暫停。想控制用量，可以替它設一個本週配額。",
    "guard.notify.warn": "本週配額已用 {p}%，用完後 AI 會暫停接新工作。",
    "guard.how": "設定方法：在 config.json 的 budgets 改這個專案的 weekly_tokens。",
    "config.skills": 'config: skills 必須是 "all"、"none" 或 skill 名稱的陣列（a-z 0-9 . _ : -）',
    "config.tailnet_logins": "config: tailnet_logins 必須是最多 8 個登入名稱的陣列（1 到 254 個可見 ASCII 字元，不含空白）",
    "config.bin": "config: {field} 必須是絕對路徑（或以 ~/ 開頭），只能用 a-z A-Z 0-9 . _ / -，不能有 ..",
    "config.top": "config: 最外層必須是物件", "config.lang": 'config: lang 只能是 "en" 或 "zh-Hant"',
    "config.bool": "config: {field} 必須是 true 或 false",
    "config.machines": "config: machine 名稱不能重複",
    "config.images": 'config: images 要寫成 {{"enabled": true, "max_kb": 500}}',
    "config.max_kb": "config: images.max_kb 必須是 1 到 10240 的整數",
    "config.named": "config: {field} 必須是 名稱 -> 物件",
    "config.link_keys": "{field} 必須是物件，key 只能用 a-z 0-9 . _ -",
    "config.own_links": "{field}: 自訂的 key 最多 {limit} 個",
    "config.url": "{field}: 只接受 https:// 網址，不能有帳密、空白、引號、角括號，最長 {limit} 字",
    "config.agent_project": "config: agents.{agent}.project 不合法",
    "config.machine": "config: machine 只能用 a-z 0-9 . _ -",
    "config.status_dirs": "config: status_dirs 必須是字串陣列",
    "config.remotes": "config: remotes 必須是物件陣列",
    "config.host": "config: remotes 的 host 不合法",
    "config.remote_bool": "config: remotes 的 herdr 和 usage 必須是 true 或 false",
    "config.budgets": "config: budgets 必須是物件",
    "config.budget_name": "config: budgets 的專案名稱只能用 a-z 0-9 . _ -",
    "config.weekly": "config: budgets.{project}.weekly_tokens 必須是正整數",
}

TEXT = {"en": EN, "zh-Hant": ZH}
# One language per process: the config's, or LANG's for commands that read no config.
_lang = "en"


def set_lang(value):
    global _lang
    if value not in LANGS:
        raise ValueError(value)
    _lang = value


def lang():
    return _lang


def from_env(env=None):
    return "zh-Hant" if (os.environ if env is None else env).get("LANG", "").lower().startswith("zh") else "en"


def t(key, /, **values):
    table = TEXT[_lang]
    if values.get("n") == 1 and key + ".one" in table:
        key += ".one"
    return table[key].format(**values)


def tokens(n):
    """A token count in a table or bar."""
    if _lang == "en" and n >= 10 ** 6:
        return "%.1fM" % (n / 10 ** 6)
    return "%.1fk" % (n / 1000)


def total(n):
    """A weekly total."""
    if n == 0:
        return "0"
    return tokens(n) if _lang == "en" else "%.2fM" % (n / 10 ** 6)


def day(date):
    return "%s %d" % (date.strftime("%b"), date.day) if _lang == "en" else date.strftime("%m/%d")


def weekday_day(date):
    name = date.strftime("%a") if _lang == "en" else "一二三四五六日"[date.weekday()]
    return "%s %s" % (name, day(date))


def when(date):
    """A weekday with its day: "Fri Dec 18", 12/18（五）."""
    return weekday_day(date) if _lang == "en" else "%s（%s）" % (day(date), "一二三四五六日"[date.weekday()])


def clock(when, now):
    """Local time; with the date when it is not today."""
    when, now = when.astimezone(), now.astimezone()
    time = when.strftime("%H:%M")
    return time if when.date() == now.date() else "%s %s" % (day(when), time)
