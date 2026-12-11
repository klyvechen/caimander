---
name: caimander
description: A read-only calling display for one developer and many AI agents.
colors:
  lobby-bg: "#eef1f0"
  panel: "#ffffff"
  hairline: "#d3dad8"
  hairline-soft: "#e4e9e7"
  quiet-fill: "#f3f5f4"
  strip: "#e3e9e7"
  row-tint: "#f6f8f7"
  doing-border: "#93b0ab"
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
  caption:
    fontFamily: "-apple-system, BlinkMacSystemFont, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  badge: "3px"
  tag: "4px"
  window: "5px"
  tile: "6px"
  panel: "8px"
spacing:
  hair: "2px"
  xs: "6px"
  sm: "8px"
  md: "10px"
  lg: "12px"
  xl: "14px"
  2xl: "16px"
  gutter: "24px"
components:
  master-display:
    backgroundColor: "{colors.display}"
    textColor: "{colors.lit}"
    typography: "{typography.display-number}"
    rounded: "{rounded.tile}"
    padding: "8px 16px"
  master-side:
    backgroundColor: "{colors.shell-raised}"
    textColor: "{colors.panel}"
    typography: "{typography.headline}"
    rounded: "{rounded.tile}"
    padding: "8px 14px"
  counter-window-on:
    backgroundColor: "{colors.display}"
    textColor: "{colors.lit}"
    typography: "{typography.counter-number}"
    rounded: "{rounded.window}"
    padding: "5px 12px"
  counter-window-off:
    backgroundColor: "{colors.unlit-bg}"
    textColor: "{colors.unlit}"
    typography: "{typography.counter-number}"
    rounded: "{rounded.window}"
    padding: "5px 12px"
  lane-panel:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    rounded: "{rounded.panel}"
  card-waiting:
    backgroundColor: "{colors.call}"
    textColor: "{colors.panel}"
    typography: "{typography.card-waiting}"
    rounded: "{rounded.tile}"
    padding: "10px 12px"
  card-doing:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.tile}"
    padding: "8px 10px"
  card-todo:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-2}"
    typography: "{typography.body}"
    rounded: "{rounded.tile}"
    padding: "8px 10px"
  card-done:
    backgroundColor: "{colors.quiet-fill}"
    textColor: "{colors.ink-3}"
    typography: "{typography.body}"
    rounded: "{rounded.tile}"
    padding: "8px 10px"
  chip-stale:
    backgroundColor: "{colors.warn-bg}"
    textColor: "{colors.warn}"
    rounded: "{rounded.tag}"
    padding: "3px 8px"
  collapse-summary:
    backgroundColor: "{colors.quiet-fill}"
    textColor: "{colors.ink-2}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.tile}"
    height: "44px"
    padding: "0 12px"
  zero-row:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink-3}"
    typography: "{typography.body-sm}"
    rounded: "{rounded.tile}"
    height: "44px"
    padding: "0 12px"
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
---

# Design System: caimander

## Overview

**Creative North Star: "The Service-Hall Calling Display"**

The board is the number screen in a service hall. Every project lane is a counter window, and the only thing that lights up is a number that is calling you. A deep teal shell runs across the top and carries the master display: a near-black panel with big burnt-orange digits for 等你確認 (waiting on you), and a quieter teal tile for 卡住 (blocked). Below it, lanes are white counters with hairline rules on a cool lobby off-white. Each lane header ends in its own small display, lit when that project is calling and pale grey when it is not.

The system is calm by construction. Nearly everything is ink on white or grey on grey; colour and weight are spent on one job, the waiting decision, so that a lit number always means something. Density is high and honest: hairline-ruled modules, small gaps, no whitespace inflation, tabular numerals for every count. Problems (stale, malformed, missing, unsupported, unavailable) are said plainly in text, inside the lane they belong to.

Rejected looks, confirmed by PRODUCT.md and the direction contract: the generic grey kanban with one orange pill, a fake-terminal "AI ops" costume, cute or gamified decoration, and urgency colour painted everywhere (including painting an empty waiting column).

**Key Characteristics:**
- One calling colour family (burnt red-orange fill, lit orange digits on near-black) reserved for `waiting`.
- Lit vs unlit counter displays at the right of every lane header.
- Four fixed columns per lane, waiting first; columns never move or reorder.
- Hairline-bordered white panels on a cool off-white ground; no shadows.
- System CJK sans, tabular numerals throughout.
- Static, script-free markup: collapse is `<details>`, nothing is clickable.

## Colors

A cool, desaturated teal-grey field with exactly one warm voice.

### Primary
- **Calling Red-Orange** (`call`): fill of waiting cards and the colour of the waiting column heading when it has cards. It means "a decision is waiting on you" and nothing else. `call-ink` (pale peach) is the address line on that fill.
- **Lit Digit Orange** (`lit`) and **Lit Label Peach** (`lit-soft`): digits and label of a lit display, only ever on **Display Black** (`display`).

### Secondary
- **Hall Teal Shell** (`shell`): the full-width header band; also the text-selection colour. `shell-raised` is the secondary tile inside the band (the 卡住 count); `shell-ink` is muted text on the band.
- **Signage Teal** (`teal`): small functional accents on white: the agent line under a doing card, the 展開 / 收合 toggle word, and the focus ring.

### Neutral
- **Lobby Off-White** (`lobby-bg`): page ground.
- **Counter White** (`panel`): lanes, token tables, card backgrounds.
- **Hairline** (`hairline`) and **Soft Hairline** (`hairline-soft`): outer panel borders and inner rules (lane header divider, table rows, todo card border).
- **Quiet Fill** (`quiet-fill`): done cards and the collapse summaries; the "receded" surface.
- **Strip Grey** (`strip`): the full-bleed problems strip under the header.
- **Row Tint** (`row-tint`): the 未分類 row in token tables, including its sticky last cell.
- **Muted Teal Border** (`doing-border`): the 1px border of doing cards.
- **Note Grey** (`note-border`): dashed border of a problem note.
- **Stale Note Amber** (`stale-note-bg`, `stale-note-border`): fill and solid border of a stale-data note.
- **Ink** (`ink`), **Ink 2** (`ink-2`), **Ink 3** (`ink-3`): primary text, secondary text, tertiary labels and column headings.
- **Unlit Grey** (`unlit-bg`, `unlit`): a counter display with nothing calling.

### Status
- **Working Green** (`working`), **Idle Grey** (`idle`), **Blocked Red** (`blocked`): 9px agent status dots. **Blocked Ink** (`blocked-ink`) is the deeper red for a blocked agent's text. Always followed by the state in words (工作中, 閒置, 卡住, 狀態無法取得). An unavailable state is a dashed idle-grey ring, not a fill.
- **Stale Amber** (`warn-bg`, `warn`): the 過期 chip and the 未分類 share badge in token tables.

### Named Rules
**The One Caller Rule.** The calling colours (`call`, `lit`, `lit-soft`) appear only where a `waiting` count or card is greater than zero. A waiting column with zero cards keeps a grey heading; a lane with zero waiting gets the unlit display. Blocked uses its own red, never the calling orange.

**The Dark Display Rule.** Lit digits sit only on `display` black. Orange digits on white or teal are not part of this system.

**The Words-Not-Just-Dots Rule.** Every status colour is paired with its text label in the same line. Colour never carries state alone.

## Typography

**Display Font:** system CJK sans (-apple-system, PingFang TC, Noto Sans TC, Microsoft JhengHei, system-ui)
**Body Font:** the same stack
**Label/Mono Font:** none; numbers use `font-variant-numeric: tabular-nums` on the body.

**Character:** One family, weight and size do the work. The system stack is a hard constraint (no external fonts under the CSP), and it renders Traditional Chinese and English titles together cleanly.

### Hierarchy
- **Display number** (700, 44px, line-height 1, at every width): the master 等你確認 count.
- **Counter number** (700, 26px, line-height 1): the lane counter display.
- **Headline** (700, 22px): wordmark `caimander` and the 卡住 count.
- **Title** (700, 18px): project name in the lane header (wraps anywhere) and the token section heading.
- **Card waiting** (700, 16px): the waiting card title, one step above body.
- **Body** (400, 15px / 1.5): other card titles.
- **Body small** (400, 14px): notes, summaries, table cells, empty-lane text.
- **Label** (600, 13px, ink-3): column headings, table headers, agent lines, strip and footer text (400 there).
- **Caption** (400, 12px): the small line under a card (address or agent).

### Named Rules
**The Tabular Count Rule.** Every number on the page is tabular: counts, times, token figures. Columns of numbers must align.

**The No-Kicker Rule.** Headings name the thing (project, column, table). There are no eyebrow labels above titles.

## Layout

A centered container (max 1440px, 24px side padding; 12px below 900px). Header band and problems strip are full-bleed with the container inside. Lanes stack vertically in a single column, 14px apart, ranked waiting > blocked > rest.

Lane anatomy: header row (project name and agent list on the left, optional stale chip, counter display at far right), optional problem note, then the body.

**Wide (>= 900px):** the lane body is a four-column grid of equal tracks (`repeat(4, minmax(0,1fr))`, 12px gap): 等你確認, 進行中, 待辦, 完成, in that fixed order. Token tables sit below the lanes in an auto-fit grid (`minmax(min(100%, 480px), 1fr)`), one table per project; a note line under the section intro names the projects that have no table and why.

**Narrow (< 900px):** the header stacks (wordmark and updated line, then the master display full width, digits staying at 44px); the lane header wraps with the project name on its own line first. The lane body becomes one column showing waiting, then doing; todo and done render as `<details>` disclosures (closed by default). A todo or done column with zero cards renders as a static zero row (e.g. 待辦 0) instead of a disclosure: there is nothing to open.

**The Twin-Markup Rule.** Todo and done are emitted twice in the HTML: once as columns marked for wide screens (hidden below 900px) and once as `<details>` blocks (hidden at 900px and up). CSS alone picks which one shows. `board.py` must emit both, with identical cards; for a zero count the narrow copy is a `.zero` row, not `<details>`.

Spacing rhythm is tight and stepwise (2, 6, 8, 10, 12, 14, 16, 24px). Gaps between cards are 6px; panel padding is 10 to 14px.

## Elevation & Depth

Flat. There are no shadows anywhere. Depth is conveyed by tone and hairlines: white panels with 1px `hairline` borders on the off-white ground, `hairline-soft` for inner rules, a darker band (`shell`) for the header, and near-black for lit displays. Receded content uses `quiet-fill` rather than lower opacity.

**The Hairline Not Shadow Rule.** Separation is a 1px rule or a tonal step, never a drop shadow.

## Shapes

Small, consistent rounding that reads as hardware, not pills: 8px on lane panels and table wrappers, 6px on cards, displays, notes, summaries and zero rows, 5px on counter windows, 4px on chips, 3px on the 未分類 share badge. Status dots are full circles (9px). Borders are 1px solid, except the dashed ring for an unavailable agent and the dashed border of a problem note (solid amber when the note is about stale data).

## Components

### Master Display (signature)
Two tiles at the right of the teal header. The first is the calling display: `display` black, label 等你確認 in `lit-soft` 15px/600, the count in `lit` at display-number size. The second is the 卡住 tile in `shell-raised` with `shell-ink` label and white headline-size count, at least 88px wide. Below 900px the calling display stretches to fill the row.

### Counter Window (signature)
The last item in each lane header: label 等你確認 (13px) and count (26px), baseline-aligned, at least 104px wide. **On** when the lane's waiting count is above zero (`display` / `lit-soft` / `lit`); **off** otherwise (`unlit-bg` / `unlit`). Pushed to the right edge on narrow screens.

### Cards
Plain blocks, 6px corners, title text wraps anywhere, optional 12px small line beneath.
- **Waiting:** `call` fill, white 16px/700 title, `call-ink` 13px address line "到 agent @ machine 回覆". The address is mandatory; it tells the user where to go.
- **Doing:** white with a 1px `doing-border`, `ink` title, agent name in `teal`.
- **Todo:** white with `hairline-soft` border, `ink-2` title.
- **Done:** `quiet-fill`, `ink-3` title, no border.
- **Empty column:** a single 13px `ink-3` line (沒有待辦, 沒有等你的事, 還沒有完成的), never a coloured empty block.

**Title truncation.** Titles are 1 to 80 characters in the data; the board shows at most 20: titles longer than 20 are cut to the first 19 characters plus `…`. Table row labels use the same rule.

### Chips
- **Stale chip:** `warn-bg` / `warn`, 13px/700, 4px corners, 3px 8px padding, no wrap, e.g. 過期・3 小時前. Sits in the lane header before the counter window.

### Agent Line
A wrapping row of `dot + name @ machine + state word` items (13px, `ink-2`; the `@ machine` part in `ink-3`). A blocked agent's whole item turns `blocked-ink` at 600 weight.

### Problem Note
Inside the lane, above the body: 1px dashed `note-border`, 6px corners, 14px `ink-2` text with the problem in bold `ink`, then what to do. Stale-data notes switch to a solid `stale-note-border` on `stale-note-bg`. Raw file contents are never shown.

### Collapse Summary (narrow only)
`<details>` with a full-width `<summary>`: 44px minimum height, `quiet-fill`, column name and count on the left, the word 展開 / 收合 in `teal` on the right via CSS `::after`. Native marker hidden. Focus is a 2px `teal` outline with 2px offset. Default cursor: it is a disclosure, not a link.

### Zero Row (narrow only)
A static `<p>` standing in for an empty todo or done disclosure: same 44px height and 6px corners as a summary, but white with a `hairline-soft` border and `ink-3` 14px text (待辦 0). No toggle word, because nothing opens.

### Problems Strip
A full-bleed band under the header (`strip`, hairline bottom border), 13px: 需要留意： followed by each problem kind with its count.

### Token Table
White panel per project. Caption = project name plus agent count; columns are agents plus 合計; rows are features plus a 未分類 row (`row-tint`, with an amber share badge) and a bold 總計 footer. Numbers right-aligned and tabular, `k` = thousand tokens, missing values as `—`. The table scrolls sideways inside its panel; the first column (feature, min 8em) wraps, and the last column (合計) is sticky at the right edge with a solid background so the total stays visible while scrolling. Below 900px the feature column drops to min 6.5em and the sticky 合計 column gets a 2px `line` rule on its left, which is the cue that agent columns scroll under it. The section heading is 18px; projects without a table are named in a note line, never silently dropped.

## Do's and Don'ts

### Do:
- **Do** reserve `call`, `lit` and `lit-soft` for waiting counts and waiting cards greater than zero (The One Caller Rule).
- **Do** keep the four columns in the fixed order 等你確認, 進行中, 待辦, 完成, and rank lanes waiting > blocked > rest.
- **Do** print every waiting card's address line (到 agent @ machine 回覆).
- **Do** pair every status dot and badge with its text label.
- **Do** keep all CSS inline in one `<style>` element; the page must render under `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`.
- **Do** use `<details>`/`<summary>` for every collapse, and emit the twin markup for todo/done (columns at >= 900px, `<details>` below, a static zero row when the count is 0).
- **Do** truncate titles to 20 characters (19 + `…`).
- **Do** use only fictional names (acme-web, demo-pm, mac-mini, build-box) in examples and fixtures.

### Don't:
- **Don't** add `<script>`, links, forms, buttons, images or external fonts; the board is read-only and the user acts elsewhere.
- **Don't** paint an empty waiting column or an idle counter in the calling colour.
- **Don't** use the calling orange for blocked, errors or emphasis; blocked has its own red, problems use amber or plain text.
- **Don't** add shadows, gradients or glows; separation is hairline and tone.
- **Don't** add eyebrow labels or kickers above headings.
- **Don't** hide stale, malformed, missing, unsupported or unavailable data; say what is wrong and what to do in the lane.
- **Don't** show raw file contents, conversation text, paths, `x-` fields, or any link derived from data.
