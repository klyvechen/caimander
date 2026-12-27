---
name: caimander
description: A read-only calling display for one developer and many AI agents.
colors:
  lobby-bg: "#eef1f0"
  panel: "#ffffff"
  hairline: "#d3dad8"
  hairline-soft: "#e4e9e7"
  strip: "#e3e9e7"
  row-tint: "#f6f8f7"
  doing-border: "#93b0ab"
  todo-border: "#c5cedb"
  todo-fill: "#f7f8fb"
  done-fill: "#eef6f1"
  done-ink: "#3f5a49"
  note-border: "#8d9a97"
  stale-note-bg: "#fdf6e3"
  stale-note-border: "#e2c47a"
  ink: "#15201f"
  ink-2: "#3a4846"
  ink-3: "#566462"
  shell: "#0e3a40"
  shell-raised: "#14505a"
  shell-ink: "#c3dad7"
  teal: "#0d5862"
  call: "#b33d0c"
  call-ink: "#ffe3d6"
  lit: "#ff7a4d"
  lit-soft: "#ffb79c"
  display: "#101415"
  unlit-bg: "#e2e7e5"
  unlit: "#525f5c"
  mark-todo: "#5b6f8f"
  mark-done: "#2f7d4f"
  budget-warn: "#9a6200"
  working: "#1f8a4c"
  idle: "#7a8784"
  blocked: "#c62828"
  blocked-ink: "#9b1c1c"
  warn-bg: "#fbe6b0"
  warn: "#5f3c00"
typography:
  display-number:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "44px"
    fontWeight: 700
    lineHeight: 1
    fontFeature: "tnum"
  counter-number:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "26px"
    fontWeight: 700
    lineHeight: 1
    fontFeature: "tnum"
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "0em"
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 700
    lineHeight: 1.5
  section:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.5
  card-waiting:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 700
    lineHeight: 1.5
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
    fontFeature: "tnum"
  summary:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: 1.5
  body-sm:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.5
  tag:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 600
    lineHeight: 1.5
  caption:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.5
  site-hero:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "clamp(32px, 4.4vw, 50px)"
    fontWeight: 700
    lineHeight: 1.12
    letterSpacing: "-0.02em"
  site-code:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, Liberation Mono, monospace"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.55
rounded:
  badge: "3px"
  tag: "4px"
  window: "5px"
  tile: "6px"
  panel: "8px"
spacing:
  hair: "2px"
  xxs: "4px"
  xs: "6px"
  sm: "8px"
  md: "10px"
  lg: "12px"
  xl: "14px"
  2xl: "16px"
  gutter: "24px"
components:
  site-button-primary:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.shell}"
    rounded: "{rounded.tile}"
    height: "46px"
    padding: "0 20px"
  site-button-ghost:
    backgroundColor: "transparent"
    textColor: "{colors.panel}"
    rounded: "{rounded.tile}"
    height: "46px"
    padding: "0 20px"
  site-role-tag:
    backgroundColor: "transparent"
    textColor: "{colors.teal}"
    typography: "{typography.site-code}"
    rounded: "{rounded.tag}"
    padding: "0 6px"
  site-reminder:
    backgroundColor: "{colors.warn-bg}"
    textColor: "{colors.warn}"
  master-display:
    backgroundColor: "{colors.display}"
    textColor: "{colors.lit}"
    typography: "{typography.display-number}"
    rounded: "{rounded.tile}"
    padding: "8px 16px"
  master-display-off:
    backgroundColor: "{colors.display}"
    textColor: "{colors.shell-ink}"
    typography: "{typography.display-number}"
    rounded: "{rounded.tile}"
    padding: "8px 16px"
  master-side:
    backgroundColor: "{colors.shell-raised}"
    textColor: "{colors.panel}"
    typography: "{typography.headline}"
    rounded: "{rounded.tile}"
    padding: "8px 14px"
  page-bar:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-2}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.panel}"
    height: "48px"
    padding: "0 16px"
  page-bar-open:
    backgroundColor: "{colors.shell}"
    textColor: "{colors.panel}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.panel}"
    height: "48px"
    padding: "0 16px"
  page-waiting-on:
    backgroundColor: "{colors.display}"
    textColor: "{colors.lit}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    padding: "2px 8px"
  page-waiting-off:
    backgroundColor: "{colors.unlit-bg}"
    textColor: "{colors.unlit}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    padding: "2px 8px"
  project-column:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
  counter-window-on:
    backgroundColor: "{colors.display}"
    textColor: "{colors.lit}"
    typography: "{typography.counter-number}"
    rounded: "{rounded.window}"
    padding: "4px 10px"
  counter-window-off:
    backgroundColor: "{colors.unlit-bg}"
    textColor: "{colors.unlit}"
    typography: "{typography.counter-number}"
    rounded: "{rounded.window}"
    padding: "4px 10px"
  detail-tag:
    textColor: "{colors.teal}"
    typography: "{typography.tag}"
    rounded: "{rounded.tag}"
    padding: "1px 6px"
  status-mark-waiting:
    backgroundColor: "{colors.call}"
    rounded: "{rounded.badge}"
    size: "10px"
  status-mark-doing:
    backgroundColor: "{colors.teal}"
    rounded: "{rounded.badge}"
    size: "10px"
  budget-bar-ok:
    backgroundColor: "{colors.teal}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    height: "8px"
  budget-bar-warn:
    backgroundColor: "{colors.budget-warn}"
    textColor: "{colors.budget-warn}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
    height: "8px"
  budget-bar-over:
    backgroundColor: "{colors.call}"
    textColor: "{colors.panel}"
    typography: "{typography.label}"
    rounded: "{rounded.tile}"
    padding: "8px 10px"
  shot-tag:
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
    rounded: "{rounded.badge}"
    padding: "0 5px"
  shot-thumb:
    backgroundColor: "{colors.lobby-bg}"
    rounded: "{rounded.tag}"
    width: "88px"
  shot-unreadable:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
    rounded: "{rounded.tag}"
  project-link:
    textColor: "{colors.ink-2}"
    rounded: "{rounded.tile}"
    padding: "5px 10px"
  master-over:
    backgroundColor: "{colors.call}"
    textColor: "{colors.panel}"
    typography: "{typography.headline}"
    rounded: "{rounded.tile}"
    padding: "8px 14px"
  status-mark-todo:
    backgroundColor: "{colors.mark-todo}"
    rounded: "{rounded.badge}"
    size: "10px"
  status-mark-done:
    backgroundColor: "{colors.mark-done}"
    rounded: "{rounded.badge}"
    size: "10px"
  card-waiting:
    backgroundColor: "{colors.call}"
    textColor: "{colors.panel}"
    typography: "{typography.card-waiting}"
    rounded: "{rounded.tile}"
    padding: "10px 28px 10px 12px"
  card-doing:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.tile}"
    padding: "8px 26px 8px 10px"
  card-todo:
    backgroundColor: "{colors.todo-fill}"
    textColor: "{colors.ink-2}"
    typography: "{typography.body}"
    rounded: "{rounded.tile}"
    padding: "8px 26px 8px 10px"
  card-done:
    backgroundColor: "{colors.done-fill}"
    textColor: "{colors.done-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.tile}"
    padding: "8px 26px 8px 10px"
  chip-stale:
    backgroundColor: "{colors.warn-bg}"
    textColor: "{colors.warn}"
    rounded: "{rounded.tag}"
    padding: "2px 8px"
  status-summary:
    textColor: "{colors.ink}"
    typography: "{typography.summary}"
    height: "44px"
    padding: "0 2px"
  zero-row:
    textColor: "{colors.ink-2}"
    typography: "{typography.summary}"
    height: "44px"
    padding: "0 2px"
  share-badge:
    backgroundColor: "{colors.warn-bg}"
    textColor: "{colors.warn}"
    typography: "{typography.caption}"
    rounded: "{rounded.badge}"
    padding: "0 5px"
  problems-strip:
    backgroundColor: "{colors.strip}"
    textColor: "{colors.ink-2}"
    typography: "{typography.label}"
  detail-section:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
    padding: "14px 16px"
  day-bar-track:
    backgroundColor: "{colors.hairline-soft}"
    rounded: "{rounded.badge}"
    height: "12px"
  day-bar-fill:
    backgroundColor: "{colors.teal}"
    rounded: "{rounded.badge}"
    height: "12px"
---

# Design System: caimander

The website has its own visual design, documented in [design/hub.md](design/hub.md) and [design/articles.md](design/articles.md).
## Overview

**Creative North Star: "The Service-Hall Calling Display"**

The board is the number screen in a service hall. Every project is a counter window, and the only thing that lights up is a number that is calling you. A deep teal shell runs across the top and carries the master display: a near-black panel with big burnt-orange digits for 等你確認 (waiting on you), and a quieter teal tile for 卡住 (blocked). Below it, projects stand side by side as tall white counters, three to a page, with hairline rules on a cool lobby off-white. Each project header ends in its own small display, lit when that project is calling and pale grey when it is not. Each project also has its own detail page built from the same parts: the same shell, its own master display, then white panels with the full record.

The system is calm by construction. Nearly everything is ink on white or grey on grey; colour and weight are spent on one job, the waiting decision, so that a lit number always means something. The four status sections each carry a small square mark in their own colour, a quiet key that lets the eye find 待辦 and 完成 without spending the calling colour. Density is high and honest: hairline-ruled modules, small gaps, no whitespace inflation, tabular numerals for every count. Problems (stale, malformed, missing, unsupported, unavailable) are said plainly in text, inside the column they belong to.

Rejected looks, confirmed by PRODUCT.md and the direction contract: the generic grey kanban with one orange pill, a fake-terminal "AI ops" costume, cute or gamified decoration, and urgency colour painted everywhere (including painting an empty waiting section).

**Key Characteristics:**
- One calling colour family (burnt red-orange fill, lit orange digits on near-black) reserved for `waiting`.
- Lit vs unlit counter displays at the right of every project header and in every page bar.
- One project per vertical column, three per page; pages are exclusive disclosures, one open at a time.
- Four fixed status sections per column, waiting first, each with its square status mark; sections never move or reorder.
- Hairline-bordered white panels on a cool off-white ground; no shadows.
- System CJK sans, tabular numerals throughout.
- Static, script-free markup: every collapse is `<details>`; the only links are two fixed in-site forms built by the program.

## Colors

A cool, desaturated teal-grey field with exactly one warm voice, plus four small status keys.

### Primary
- **Calling Red-Orange** (`call`): fill of waiting cards, the colour of the waiting section heading when it has cards, and the waiting status mark. It means "a decision is waiting on you" and nothing else. **Calling Address Peach** (`call-ink`) is the address line on that fill and the dashed rule inside an opened waiting card.
- **Lit Digit Orange** (`lit`) and **Lit Label Peach** (`lit-soft`): digits and label of a lit display, only ever on **Display Black** (`display`).

### Secondary
- **Hall Teal Shell** (`shell`): the full-width header band, the open page bar, and the text-selection colour. `shell-raised` is the 卡住 tile inside the band; `shell-ink` is muted text on the band, the 回總覽 back link, the 目前這頁 word on an open page bar, and the text of a dimmed master display.
- **Signage Teal** (`teal`): small functional accents on white: the agent line under a doing card, the 展開 / 收合 and 打開這頁 words, the 詳細 tag, the doing status mark, the daily token bars, and the focus ring.

### Neutral
- **Lobby Off-White** (`lobby-bg`): page ground.
- **Counter White** (`panel`): project columns, page bars, detail sections, doing cards, table backgrounds.
- **Hairline** (`hairline`) and **Soft Hairline** (`hairline-soft`): outer panel borders and inner rules (header divider, token block rule, table rows, the dashed rule inside an opened card, the day-bar track).
- **Strip Grey** (`strip`): the full-bleed problems strip under the header.
- **Row Tint** (`row-tint`): the 未分類 row in token tables, including its sticky last cell.
- **Muted Teal Border** (`doing-border`): the 1px border of doing cards and of the 詳細 tag.
- **Todo Slate** (`todo-border`, `todo-fill`): border and fill of todo cards; a cool blue-grey that sets todo apart from doing without warmth.
- **Done Sage** (`done-fill`, `done-ink`): fill and text of done cards; receded by tone, still legible.
- **Note Grey** (`note-border`): dashed border of a problem note.
- **Stale Note Amber** (`stale-note-bg`, `stale-note-border`): fill and solid border of a stale-data note.
- **Ink** (`ink`), **Ink 2** (`ink-2`), **Ink 3** (`ink-3`): primary text, secondary text, tertiary labels and section headings.
- **Unlit Grey** (`unlit-bg`, `unlit`): a counter display or page waiting badge with nothing calling.

### Status
- **Status marks**: a 10px square before each status heading, summary and legend item, in the section's own colour: waiting `call`, doing `teal`, todo **Todo Mark Slate** (`mark-todo`), done **Done Mark Green** (`mark-done`). The same four colours fill the detail page's proportion bar.
- **Working Green** (`working`), **Idle Grey** (`idle`), **Blocked Red** (`blocked`): 9px agent status dots. **Blocked Ink** (`blocked-ink`) is the deeper red for a blocked agent's text and for an abnormal progress-file status on the detail page. Always followed by the state in words (工作中, 閒置, 卡住, 狀態無法取得). An unavailable state is a dashed idle-grey ring, not a fill.
- **Stale Amber** (`warn-bg`, `warn`): the 過期 chip and the 未分類 share badge in token tables.

### Named Rules
**The One Caller Rule.** The calling colours (`call`, `lit`, `lit-soft`) appear only where a `waiting` count or card is greater than zero. A waiting section with zero cards keeps a grey heading; a project or page with zero waiting gets the unlit display; a detail page with zero waiting dims its master display to `shell-ink` digits. The 10px waiting status mark follows the same rule: `call` when the section has cards, `idle` grey at zero. The one other thing that calls is a project over its weekly token budget, because it also needs your decision (raise the budget or slow the work): its budget bar becomes a `call` block and the header's 超出配額 tile takes the `call` fill. 80–100% of budget is `budget-warn` amber text and bar only, never a fill. Blocked uses its own red, never the calling orange.

**The Dark Display Rule.** Lit digits sit only on `display` black. Orange digits on white or teal are not part of this system.

**The Words-Not-Just-Dots Rule.** Every status colour is paired with its text label in the same line. Colour never carries state alone: status marks sit beside their section name, dots beside the state word, proportion-bar segments above a labelled count list.

## Typography

**Display Font:** system CJK sans (-apple-system, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui)
**Body Font:** the same stack
**Label/Mono Font:** none; numbers use `font-variant-numeric: tabular-nums` on the body.
**Code Font (hub site only):** the platform mono stack (ui-monospace, SF Mono, Menlo, Consolas), for commands, file paths, status-file samples, agent names and suggested card text. The board itself has no code and no mono.

**Character:** One family, weight and size do the work. The system stack is a hard constraint (no external fonts under the CSP), and it renders Traditional Chinese and English titles together cleanly.

### Hierarchy
- **Display number** (700, 44px, line-height 1, at every width): the master 等你確認 count.
- **Counter number** (700, 26px, line-height 1): the project counter display.
- **Headline** (700, 22px): wordmark `caimander`, the detail page's project name, and the 卡住 count.
- **Title** (700, 18px): project name in the column header (wraps anywhere).
- **Section** (700, 16px): detail page section headings.
- **Card waiting** (700, 16px): the waiting card title, one step above body; also the full title in the detail page's 等你拍板 list.
- **Body** (400, 15px / 1.5): other card titles.
- **Summary** (600, 14px): todo and done summaries and zero rows.
- **Body small** (400, 14px): page bar, notes, table cells, empty-column text.
- **Label** (600, 13px, ink-3): status headings, token block heading, table headers, agent lines, page waiting badge (700 there), strip and footer text (400 there), opened-card detail list (400).
- **Tag** (600, 12px): the 詳細 tag after a project name.
- **Caption** (400, 12px): the small line under a card and the counter window label.

### Named Rules
**The Tabular Count Rule.** Every number on the page is tabular: counts, times, token figures. Columns of numbers must align.

**The No-Kicker Rule.** Headings name the thing (project, status, table, section). There are no eyebrow labels above titles.

## Layout

A centered container (max 1440px, 24px side padding; 12px below 900px). Header band and problems strip are full-bleed with the container inside.

**Board.** Projects are ranked waiting > blocked > rest and filled into pages of three. Each page is an exclusive disclosure (`<details name="pg">`): only one is open at a time, the first opens by default. Its page bar (48px min height) lists 第 N 頁, the page's project names, and its waiting count as a lit or unlit badge; the word 打開這頁 / 目前這頁 sits at the far right. Pages stack 14px apart.

Inside an open page, projects are vertical columns in a grid of `repeat(3, minmax(0, 1fr))` with a 14px column gap, from 900px up (there is no separate breakpoint between 900 and 1199px; three columns hold). Below 900px the grid is one column, 12px apart.

**The Aligned Column Rule.** Each project column is a CSS subgrid spanning three rows: header, status body, token block. Across a page the three headers share one height, the three bodies share one height, and every token block starts on the same line. A short project gets white space inside its body, never a ragged edge.

Column anatomy: header (name link with 詳細 tag and counter window on one row, optional stale chip, agent list), optional problem note, then the four status sections in fixed order 等你確認, 進行中, 待辦, 完成, then the token block at the foot. Waiting and doing always show their cards; todo and done are always `<details>` (closed by default) at every width, or a static zero row when the count is 0. A project with no readable cards shows a single sentence in place of the sections.

**Detail page.** The same shell header with a 回總覽 back link, the project name, and the project's own master display. Below it, sections stack 16px apart: 等你拍板 full width; then a two-column grid (`repeat(2, minmax(0, 1fr))`, 16px gap) of 任務分布 and Agent 與進度檔; 全部任務 full width; then a two-column grid of 每日 token・近 7 天 and the feature × agent token table. Below 900px the grids are one column.

Spacing rhythm is tight and stepwise (2, 4, 6, 8, 10, 12, 14, 16, 24px). Gaps between cards are 6px; column padding is 12 to 14px; detail sections pad 14px 16px.

## Elevation & Depth

Flat. There are no shadows anywhere. Depth is conveyed by tone and hairlines: white panels with 1px `hairline` borders on the off-white ground, `hairline-soft` for inner rules, a darker band (`shell`) for the header and the open page bar, and near-black for displays. Receded content uses a tonal fill (`done-fill`, `todo-fill`) rather than fading the whole card.

**The Hairline Not Shadow Rule.** Separation is a 1px rule or a tonal step, never a drop shadow.

## Shapes

Small, consistent rounding that reads as hardware, not pills: 8px on project columns, page bars and detail sections, 6px on cards, displays and notes, 5px on counter windows, 4px on chips, the page waiting badge, the 詳細 tag and the proportion bar, 3px on the 未分類 share badge, status marks and day bars. Status dots are full circles (9px). Borders are 1px solid, except the dashed ring for an unavailable agent, the dashed border of a problem note (solid amber when the note is about stale data), and the dashed rule inside an opened card. Todo and done summaries and zero rows are square: a hairline top rule, no box.

## Components

### Master Display (signature)
Two tiles at the right of the teal header. The first is the calling display: `display` black, label 等你確認 in `lit-soft` 15px/600, the count in `lit` at display-number size. The second is the 卡住 tile in `shell-raised` with `shell-ink` label and white headline-size count, at least 88px wide. On a detail page with zero waiting the display stays black but its label and digits turn `shell-ink` (dimmed, not lit). A third tile, 超出配額 N, sits after 卡住 with the same shape: `shell-raised` at 0, `call` fill with `call-ink` label when any project is over budget. Below 900px the calling display stretches to fill the row and the tiles wrap.

### Weekly Totals
A `<dl class="wk">` in the header band between the wordmark and the master display: 上週 token (last week's counted total, 18px/700 white, in M with two decimals) followed by 比前一週 +12% as plain `shell-ink` text, and 本週到目前（週一起） with this week's total. The change carries no colour or arrow: more tokens is not by itself good or bad. Counted tokens are input + output + cache write; the week starts Monday 00:00 local time.

### Budget Bar
At the top of each project column, directly under the name row, so bars line up across the page. A 13px label line (left: state word and percent; right: used / budget in k) over an 8px bar on a `hairline-soft` track, 4px corners, fill width capped at 100%.
- **Under 80%:** label 本週配額 in `ink-2`, `teal` fill.
- **80% to 100%:** label 接近配額 in bold `budget-warn`, `budget-warn` fill. No background, no icon.
- **Over 100%:** the whole bar becomes a `call` block (6px corners, 8px 10px padding, 700 weight, 15px label 超出配額 N%), used / budget in `call-ink`, the track in `call-ink` with a `display` black fill. Same weight as a waiting card.
- **No budget set:** one `ink-3` line, 本週已用 44.3k・未設配額, no bar. **Usage unreadable:** 本週用量讀不到・未設配額.
Budgets live in the user's config.json, never in progress files. caimander only reports; it never stops an agent.

### Page Bar (signature)
The `<summary>` of each page. Closed: white, hairline border, 8px corners, `ink-2` 14px text, bold 第 N 頁, project names wrapping anywhere, then the page waiting badge (13px/700, lit `display`/`lit` when the page has waiting cards, `unlit-bg`/`unlit` reading 沒有等你的事 otherwise), and 打開這頁 in `teal` at the far right. Open: `shell` fill and border, white text, 目前這頁 in `shell-ink`. Native marker hidden; default cursor. Below 900px the bar wraps with 8px 12px padding.

### Counter Window (signature)
The last item on the project header's name row: label 等你確認 (12px) and count (26px), baseline-aligned, 4px 10px padding. **On** when the project's waiting count is above zero (`display` / `lit-soft` / `lit`); **off** otherwise (`unlit-bg` / `unlit`).

### Project Name Link
The project name in the column header is a link to that project's detail page, in inherited ink with no underline at rest, followed by a small 詳細 tag (12px/600 `teal`, 1px `doing-border`, 4px corners, 1px 6px padding). Hover underlines the name (4px offset). Focus is a 2px `teal` outline with 3px offset. The detail page's 回總覽 back link is 13px `shell-ink` on the shell, underlined on hover.

### Status Headings
等你確認 and 進行中 are 13px/600 headings in `ink-3` (the waiting heading turns `call` when it has cards); 待辦 and 完成 are `<details>` summaries. Each carries a 10px status mark (3px corners) via `::before`, 8px before the text, in its own colour (waiting `call`, doing `teal`, todo `mark-todo`, done `mark-done`), including when the count is zero.

### Cards
Every card is a list item holding a `<details>`: the summary shows the title (wraps anywhere) and an optional small line, with a CSS chevron at the right (a 6px L of 2px `currentColor` borders at 60% opacity, rotated to point down when closed and up when open). Opening a card reveals a two-column detail list in place: 完整標題 (the full title), 描述 (the short task description, only when the task has one), 截圖 (only when the task lists screenshots; see Screenshots), 代號 (task id), 負責 (agent @ machine), Token 7 天, at 13px/400 with labels at 75% opacity, under a 1px dashed rule in `hairline` (`call-ink` on waiting cards).
- **Waiting:** `call` fill, white 16px/700 title, `call-ink` 13px address line "到 agent @ machine 回覆". The address is mandatory; it tells the user where to go.
- **Doing:** white with a 1px `doing-border`, `ink` title, agent name in `teal` (12px).
- **Todo:** `todo-fill` with a 1px `todo-border`, `ink-2` title.
- **Done:** `done-fill`, `done-ink` title, no border.
- **Empty waiting or doing:** a single 13px `ink-3` line (沒有等你的事), never a coloured empty block.

**Title truncation.** Titles are 1 to 80 characters in the data. Card summaries and board token-table rows show at most 20: longer titles are cut to the first 19 characters plus `…`. The full title appears only in the opened card and on the detail page.

**Task description.** A task may carry an optional short description (up to 200 characters), masked and escaped like the title and never truncated. It appears only in the opened card's 描述 row, the 等你拍板 cards and the 全部任務 table. A task without one shows nothing extra: no empty row, no placeholder.

### Screenshots
A task may list up to 3 screenshots (SPEC 10). The reader shows them only when the user has turned images on in config.json (`"images": {"enabled": true, "max_kb": 500}`); off is the default. Images are served under the private board link with metadata stripped; the page needs `img-src 'self'` and nothing wider.
- **Tag:** a collapsed card with screenshots carries a quiet tag after the title, 圖 N (12px/600, 1px `ink-3` border, `call-ink` border on waiting cards, 3px corners, 70% opacity). It shows whether images are on or off, so the user knows there is something to look at. It never uses the calling colour.
- **Thumbnail row (opened card):** the 截圖 row holds up to three 88px-wide 16:10 thumbnails (1px `hairline`, 4px corners, 6px gaps). Each is a link to the detail page at that picture's anchor (`/b/<token>/p/<project>#shot-<task id>-<n>`); hover darkens the border, focus is the 2px `teal` outline.
- **Gallery (detail page):** a 截圖 N section listing each task that has screenshots in status order, two per row at 900px and up, one below. Each task shows its status mark and full title, a row of 120px thumbnails when it has more than one picture, and one large picture with the caption n / total・file name (13px `ink-3`). The first picture shows by default; clicking a thumbnail shows that one instead with `:target` and `:has()`, no script. Browsers without `:has()` show the first picture and the chosen one together.
- **Unreadable picture:** a missing, oversized, non-PNG/JPEG or otherwise refused file keeps its slot as a dashed `ink-3` tile on `panel`: 讀不到 on thumbnails; on the large view 讀不到這張截圖 plus the reason (找不到檔案, 超過 {max_kb} KB 上限 with the configured `images.max_kb`, 檔案內容不是 PNG 或 JPEG) and 其他截圖和任務內容不受影響. The caption ends with ・讀不到. It never turns the card, column or file status into an error.
- **Images off:** the opened card's 截圖 row reads 有 N 張截圖，看板未開啟圖片 in the card's own text colour; no thumbnails, no links. The detail page's 截圖 N section keeps its place with one `ink-3` line (看板未開啟圖片，所以只列出哪些任務有截圖。要看圖，請在 config.json 加上 "images": {"enabled": true}。) and a list of status mark, title and count.
- Mockup pictures are CSS-drawn blocks in system colours (`ink`, `teal`, `hairline`, `panel`, `lobby-bg`); real screenshots never go in the repo.

### Project Info
The first section of the detail page, 專案資訊, filled only from the user's own config.json (never from a status file). A description of up to 500 characters (15px `ink`, line-height 1.65, max 44em), then a wrap row of link chips: 1px `hairline`, 6px corners, 5px 10px padding, 14px `ink-2`, the label in 600 `teal` and the host after a middle dot (GitHub・github.com), never the full URL, and a 12px `ink-3` ↗ marking a new tab. Order: GitHub, qa, staging, live, then up to 4 custom links labelled with their config key. Links are `https://` only, open in a new tab with `rel="noopener noreferrer"` so the private board URL never leaks as a referrer. With a description but no links, or links but no description, the missing half is a one-line hint; with neither set, the section says in one `ink-3` line how to add `description` and `links` under `projects` in config.json. The board itself carries no external links.

### Status Summary
The `<summary>` of the todo and done disclosures, at every width: 44px minimum height, no fill, a 1px `hairline` top rule, 4px top margin, 2px side padding, status mark plus name and count in 14px/600 `ink`, and the word 展開 / 收合 in `teal` 13px at the far right via `::after`. Native marker hidden. Focus is a 2px `teal` outline with 2px offset. Default cursor: it is a disclosure, not a link.

### Zero Row
A static `<p>` standing in for an empty todo or done disclosure: the same 44px height, top rule and status mark as a summary, `ink-2` 14px/600 text (待辦 0). No toggle word, because nothing opens.

### Chips
- **Stale chip:** `warn-bg` / `warn`, 13px/700, 4px corners, 2px 8px padding, e.g. 過期・3 小時前. Sits in the project header under the name row.

### Agent Line
A stacked list of `dot + name @ machine + state word` items (13px, `ink-2`; the `@ machine` part in `ink-3`). A blocked agent's whole item turns `blocked-ink` at 600 weight.

### Problem Note
Inside the column, above the status sections: 1px dashed `note-border`, 6px corners, 14px `ink-2` text with the problem in bold `ink`, then what to do. Stale-data notes switch to a solid `stale-note-border` on `stale-note-bg`. Raw file contents are never shown.

### Problems Strip
A full-bleed band under the header (`strip`, hairline bottom border), 13px: 需要留意： followed by each problem kind with its count.

### Token Table
On the board, each project's token table sits at the foot of its own column, under a `hairline-soft` top rule, headed Token・近 7 天 (13px/600 `ink-3`); the table caption is visually hidden. Columns are agents plus 合計; rows are features plus a 未分類 row (`row-tint`, with an amber share badge) and a bold 總計 footer. Numbers right-aligned and tabular, `k` = thousand tokens, missing values as `—`. The table scrolls sideways inside its block; the first column (feature, min 7em) wraps, and the last column (合計) is sticky at the right edge with a solid background. Below 900px the feature column drops to min 6.5em, cells pad 6px, and the sticky 合計 column gets a 2px `hairline` rule on its left, the cue that agent columns scroll under it. When a project has no data the block keeps its heading and says why in one 13px `ink-3` line (no reachable machine, no usage in 7 days, no progress file); it is never dropped.

### Detail Section
White panel, 1px `hairline`, 8px corners, 14px 16px padding, 10px gap, a 16px/700 heading. The sections:
- **專案資訊:** first, before 等你拍板; see Project Info.
- **等你拍板:** waiting cards at full title (16px/700 white on `call`), then the task description when present (14px/400 `panel` white, 4px above, 2px below), then a 13px `call-ink` line: address, 代號, Token 7 天. Heading carries the waiting mark.
- **任務分布:** a 16px proportion bar (4px corners, 2px gaps, segments min 4px, zero-count segments omitted) in the four status-mark colours, above a 14px `ink-2` list of each status with its mark and bold count.
- **Agent 與進度檔:** a left-aligned table: agent, 機器, 狀態 (dot plus word), 進度檔, 最後更新, csf. An abnormal file status (過期, 格式錯誤, 版本不支援, 尚無進度檔) is bold `blocked-ink`.
- **全部任務:** a table of every task under the header 完整標題與描述: full title (min 14em, 500 weight) with the description, when present, on its own line beneath (13px/400 `ink-3`, max-width 44em), with status (mark plus word), 代號, 負責 and a right-aligned Token 7 天.
- **本週配額與每日用量:** placed before 全部任務 so an over-budget project is seen early. The budget bar at large size (14px label, 14px bar, no top margin), then a CSS bar list with one row per day of this week (weekday and date, 5.5em, no wrap; a 12px `teal` bar on a `hairline-soft` track scaled to the busiest day; value right-aligned 4.5em; 13px `ink-2`). Under it, 13px `ink-3`: 讀取快取另計 X，不算進配額. A project with no budget gets a line saying how to add one in config.json.
- **依 feature 與 agent:** the token table at full feature names.
- **截圖:** after the budget and token row, before 全部任務, only when a task has screenshots; see Screenshots.

### Hub Site (site/)

The public site wears the board's world turned outward: a full-bleed `shell` band holds the header (wordmark, Install, Workflows, Contribute, GitHub, a bordered language link) and each page's title; the body sits on `lobby-bg` with hairline rules, never shadows. Copy is set to a 68ch measure with a sticky "On this page" list from 900px up.

- **Home first viewport:** headline (`site-hero`, white), one sentence in `shell-ink`, two actions, and beside them a status-file sample on `display` black turning into a board column. This sample is the only place the site uses the calling colours, and only on its waiting card and lit counter (The One Caller Rule still holds). It is captioned as sample data.
- **Actions:** `site-button-primary` is white on the band, hover `shell-ink`; `site-button-ghost` is a 1px `shell-ink` outline; on light ground the outline is `teal`. Never orange.
- **Steps:** a 32px `display` square with the white step number, then the step heading at 26px.
- **Command and prompt blocks:** `site-code` on `panel`, 1px hairline, 6px corners, wrapping (pre-wrap), one click selects the whole block.
- **Workflow pages:** an amber `site-reminder` band above the header on every page ("read it yourself before you paste it to an agent"); role names and card roles as `site-role-tag`, a tag that hugs its text, never a field-like box.
- **Glossary:** a two-column definition list under the home's "Four parts" (terms in `site-code` `teal`, definitions 15px `ink-2`), one column on a phone.
- **Just the commands:** a `panel` box at the top of install holding the command blocks on `lobby-bg`, for returning readers.
- **Phone contents:** under 900px the side "On this page" list becomes a closed `<details>` at the top of the article, 44px summary row.
- **Footer:** both licences (code MIT, workflow content CC BY 4.0) and the no-cookies, no-trackers, no-scripts line.
- **Share image:** `site/assets/og.png`, 1200×630: `shell` field, the wordmark, the headline in both languages and an unlit-to-lit counter; no screenshots or real data.

## Do's and Don'ts

### Do:
- **Do** reserve `call`, `lit` and `lit-soft` for waiting counts and waiting cards greater than zero (The One Caller Rule), including the 10px waiting status mark (grey at zero).
- **Do** keep the four status sections in the fixed order 等你確認, 進行中, 待辦, 完成, and rank projects waiting > blocked > rest, three per page.
- **Do** build each project column as a three-row subgrid so headers, bodies and token blocks line up across the page.
- **Do** print every waiting card's address line (到 agent @ machine 回覆).
- **Do** pair every status dot, mark and badge with its text label.
- **Do** keep all CSS inline in one `<style>` element; the page must render under `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`.
- **Do** use `<details>`/`<summary>` for every collapse: pages (exclusive, `name="pg"`), todo and done at every width (a static zero row when the count is 0), and every card.
- **Do** truncate titles to 20 characters (19 + `…`) on cards and board tables; show the full title in the opened card and on the detail page.
- **Do** show a task description only where it exists (opened card, 等你拍板, 全部任務); omit the row or line entirely when it is absent.
- **Do** build links only in the two fixed in-site forms: the board `/b/<token>/` and a project detail page `/b/<token>/p/<project>`, where the project passes the name rule and is one of the projects read this time (else 404). Mockups use relative `p-<name>.html` and `board.html`.
- **Do** draw charts only with CSS or inline SVG.
- **Do** keep screenshots behind the reader's images setting (off by default), and keep a broken or switched-off picture's slot with a plain sentence instead of hiding it silently.
- **Do** keep the phone token-table cues: feature column min 6.5em, sticky 合計 with a 2px `hairline` rule on its left.
- **Do** use only fictional names (acme-web, demo-pm, mac-mini, build-box) in examples and fixtures, and Traditional Chinese for UI strings.

### Don't:
- **Don't** add `<script>`, buttons or forms other than the answer area of a waiting card that carries an `ask` (design/ask.md: options as buttons, "Other" and text as a box, the six kinds with a second-yes sentence, answered cards off the calling fill), or external fonts; that answer only tells the agent what the user chose. The only images are task screenshots served under the private link.
- **Don't** add links that perform actions, any link whose target is built from file data, or external links anywhere but the detail page's 專案資訊 (from the user's config.json only).
- **Don't** paint an empty waiting section or an idle counter in the calling colour.
- **Don't** use the calling orange for blocked, errors or emphasis; blocked has its own red, problems use amber or plain text.
- **Don't** add shadows, gradients or glows; separation is hairline and tone.
- **Don't** add eyebrow labels or kickers above headings.
- **Don't** hide stale, malformed, missing, unsupported or unavailable data; say what is wrong and what to do in the column.
- **Don't** show raw file contents, conversation text, paths or `x-` fields.
