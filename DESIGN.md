---
name: caimander
description: A project board for one developer and many AI agents.
colors:
  board-ink: "#152342"
  board-blue: "#1749bd"
  board-sky: "#e6f3ff"
  board-wait: "#a33508"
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
  project-row:
    minHeight: "54px"
    typography: "{typography.summary}"
    textColor: "{colors.board-ink}"
    openBackground: "{colors.board-sky}"
  answer-button:
    minHeight: "44px"
    textColor: "{colors.board-blue}"
    rounded: "5px"
---

# Design System: caimander

## Board

The default Projects overview answers two questions in order. Which project needs me most? Which question has been waiting longest? Keep every project on the same page. Rank by unanswered count, then blocked work, then name. A row opens independently and preserves the other open rows.

The view switch stays near the top. List puts the project first in small type, with the agent and answer method together on phones. Opening the row reveals the full owner and machine. One by one shows the position, the full question, its controls or read-only options, then a single line for Skip and the next project and title. Keep the remaining questions, project rows, health and token totals collapsed. Leave warnings visible in the header.

Use a sky header, a short gold underline on the name, navy text, blue actions and thin rules on white. The waiting count and proportional bars use burnt orange. A zero count returns to the normal text colour. Label every state, quota level and problem in words. Distinguish the guard’s stop levels with symbols and borders. Numbers use tabular figures throughout.

| Role | Light | Dark |
| --- | --- | --- |
| Paper | #ffffff | #101a2b |
| Header and open rows | #e6f3ff | #1c304a |
| Text | #152342 | #eff6ff |
| Secondary text | #425677 | #bbcde5 |
| Action and focus | #1749bd | #9cc4ff |
| Waiting | #a33508 | #ffae82 |
| Rule | #bbcbdc | #465d79 |

The content spans 92% of the viewport up to 1120px. Use system fonts, 16px body text, 14px secondary labels and 22px section headings. Keep the project name, waiting bar and longest wait in view at all widths. At 850px and below, show the other figures with their labels when the row opens. Wide data tables scroll within their own focusable region. Narrow task and member tables become labelled lists.

Use native disclosures with 44px minimum targets and a visible focus ring. Keep forms beside the question. On the project page, put questions and work beside the member list and task distribution, stacking them below 1001px. Give usage and the seven-day matrix the full width. The [board map](design/board.md) lists where to find each item.

Serve the stylesheet in one inline `style` element. No scripts, inline style attributes or external resources. Screenshots are optional and same-origin. Only configured links can lead outside the board. See [answering](design/ask.md), [guard levels](design/guard.md) and [pools](design/pool.md) for behaviour.

## Public site

The website has its own visual design, documented in [design/hub.md](design/hub.md) and [design/articles.md](design/articles.md).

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
