# caimander hub site (site/)

Static pages for GitHub Pages, in the board's visual world (DESIGN.md: shell teal band, lobby ground, hairlines, system sans; the calling orange only on the sample waiting card). No scripts, cookies, trackers, embeds or outside fonts.

## Files

| Path | Who writes it |
|---|---|
| `site/index.html`, `site/install/`, `site/contribute/`, `site/zh/…` | uiux, by hand |
| `site/assets/site.css`, `site/favicon.svg`, `site/404.html`, `site/robots.txt`, `site/.nojekyll` | uiux |
| `site/templates/en/*.html`, `site/templates/zh/*.html` | uiux; filled by the hub-format generator |
| `site/workflows/`, `site/zh/workflows/`, `site/sitemap.xml` | generator only (rebuilt every time) |

Links are relative (`${root}`), so the pages work under `/caimander/` and from a local folder. `404.html` uses `/caimander/` because Pages serves it at any depth.

## Template fields

Templates use `string.Template.substitute`, so every field below must be supplied. Fields from the generator spec (dev), plus five this design needs:

- `root`: relative path from the page to `site/`, ending in `/`.
- `jsonld`: JSON-LD built with `json.dumps`, `<` written as `<` (HowTo on a workflow page, ItemList on the list page).
- `industry_label`: the industry in the page's language.
- Templates per language: `site/templates/<en|zh>/` first, then `site/templates/`.
- Sitemap leaves out `site/templates/` and `404.html`.

`flow.html` keeps `${reminder}` (an amber band above the header, on every workflow page), `${discuss_url}` and `${license_footer}`.

## SEO

Every page: its own `<title>` and description, canonical, hreflang en / zh-Hant / x-default (hand-made pages), Open Graph, one `<h1>`, landmarks (`header`, `nav`, `main`, `footer`), skip link. Home has SoftwareApplication JSON-LD, install has HowTo. Every page, templates included, points `og:image` at `assets/og.png` (1200×630: shell teal, logo, the tagline; no screenshots or real data) with `twitter:card` `summary_large_image`. The image URL is absolute and names the Pages address; change it in the templates if the site moves.

Command and prompt blocks (`pre.cmd`) wrap instead of scrolling, so nothing is cut at the box edge; one click selects the whole block for copying.

## Detector findings judged false positives

- **Low contrast, white or `shell-ink` text on `#eef1f0`:** the text sits on the shell teal band (`.band`, `.close`); the detector resolves the page ground instead. Screenshots at 1440 and 390 show it on teal.
- **Black `h1` and skip link outside DESIGN.md colours:** same cause; they inherit white from the band. On `404.html` the detector also cannot follow the `/caimander/` stylesheet path that Pages serves.
- **Monospace not in DESIGN.md:** resolved; DESIGN.md now declares the hub's code font (`site-code`).
- **Primary action not in the first viewport (1440×900):** the check picks the closing band's Install button lower on the page; the hero's Install button sits around y 575.

## Not decided here

- Pages serves only `/` or `/docs` from a branch; publishing `site/` needs a Pages workflow (Actions). Turning Pages on is the user's job.

## Impeccable audit (2026-12-19, after 2fb2f70)

| # | Dimension | Score | Key finding |
|---|-----------|-------|-------------|
| 1 | Accessibility | 3 | Fixed: the closing Install band sat outside `<main>`, and the workflow reminder was an unlabelled `div` outside any landmark (now `<aside aria-label>`). Every text pair measured passes AA (lowest: `call-ink` on `call` 4.79:1; `ink-3` on the page ground 5.44:1). |
| 2 | Performance | 4 | One 11 KB stylesheet, one SVG icon, no scripts, no web fonts. `og.png` (64 KB) is only fetched by link previews. |
| 3 | Theming | 3 | Colours come from the board's tokens; a few hairline and note values are written out in the CSS (`#93b0ab`, `#e2c47a`, `#fdf6e3`), all of them DESIGN.md tokens. Light only, as DESIGN.md decides. |
| 4 | Responsive | 3 | Checked at 1440 and 390. Nav wraps to two rows on a phone; nav and table-of-contents links are about 32–36px tall (above the 24px AA minimum, below 44px). Later fixed: the language link sits beside the logo, the four nav links share the second row on a phone, and every header link is at least 44px tall. The page contents links (desktop only) stay about 30px. |
| 5 | Implementation integrity | 3 | Fixed: the primary button's hover used the calling peach, against The One Caller Rule; now `shell-ink`. Detector findings that remain are listed below as false positives. |
| | **Total** | **16/20** | |

Fixed earlier in this card: a class clash (`.sec` on a button) that stretched the secondary action; role names that looked like input fields (now `site-role-tag`); command and prompt lines cut at the box edge (now wrapping); a heading scale flatter than 1.25× per step.

## Impeccable critique (2026-12-19, after 1b916f0)

Method: dual-agent (A: design review sub-agent · B: detector and rendered-evidence sub-agent)

### Design Health Score (Assessment A)

| # | Heuristic | Score | Key issue |
|---|-----------|-------|-----------|
| 1 | Visibility of System Status | 3 | Current page marked in nav; the page contents list has no active state (no JS) |
| 2 | Match System / Real World | 3 | Plain copy; CSF v0, agy, hook, pipx, skill appear undefined |
| 3 | User Control and Freedom | 3 | Workflow page had no next step after the cards |
| 4 | Consistency and Standards | 3 | Card prompts did not select on click like install's blocks |
| 5 | Error Prevention | 3 | Good guardrails; commands broke mid-word on a phone |
| 6 | Recognition Rather Than Recall | 3 | Workflow page assumed the status skill was already installed |
| 7 | Flexibility and Efficiency | 2 | No "just the commands" fast path for returning experts |
| 8 | Aesthetic and Minimalist Design | 3 | Stray grey strip above the home footer; tall empty middle in one feature row |
| 9 | Error Recovery | 3 | Install explains check output and PATH; bilingual 404 |
| 10 | Help and Documentation | 3 | Page contents list hidden on phones |
| **Total** | | **29/40** | **Good** |

### Design Specificity Verdict

Assessment A: specific to caimander. The first viewport shows the mechanism (status file, "caimander reads it", a board column with one lit counter and one calling card), and the One Caller Rule holds. Below the fold the layout drifts toward a familiar docs/OSS landing pattern, done well but generic apart from the sample widgets.

Deterministic scan (Assessment B): file scan of 11 pages, 30 findings, all low-contrast, all false positives (text on the teal band read against the page ground; the URL scan of the rendered pages reports none). URL scan: stragglers (single last words) on home and workflow pages, advisory; one nested-cards warning on the hero's sample doing card, intended (a miniature of the board). Overlay skipped: no browser injection tool.

### Priority Issues and what was done

- [P1] Hero JSON sample wrapped mid-value at 1440 and 390, so the thesis visual looked broken. Fixed: each task field on its own line, no wrapping (pre, scroll only as a fallback), 12px under 420px.
- [P1] Card prompts, the thing people come to copy, did not select on one click. Fixed: `pre.cmd` on cards. The contribute page now says "a suggested card for the roles that need one", matching samples that do not cover every role.
- [P2] Workflow page dead-ended and assumed setup it never linked. Fixed: a note under the header ("needs caimander and its status skill; Install caimander first") and a "Start it" section (open N agents, read then paste each card, open the board) before Discuss; the reminder is repeated right above the cards, where pasting happens.
- [P2] Install commands broke mid-word on a phone, and step numbers sat alone above headings. Fixed: break opportunities after `/` in long URLs, `overflow-wrap: break-word`, 13px commands and a 28px inline step square under 420px.
- [P3] Grey strip between the closing band and the footer (a sibling selector that never matched). Fixed with `main:has(>.close:last-child)+.foot`.

From Assessment B, also fixed: every page's h1 sat outside `<main>` (skip link jumped past it); the header band now closes after `<header>` and `<main>` starts at the page head. Workflow templates gained `x-default` hreflang and `og:locale:alternate`.

### Persona Red Flags

- First-timer: CSF v0, agy, hook, pipx undefined on home; "install the skill as a plugin" without saying what a skill does.
- Stress tester: contribute promised a card per role (fixed wording); generated pages use an absolute language link (comes from the generator's `alt_url`); supported OS is not stated in visible text.
- Mobile: the calling card sits below the first screen on a phone; page contents list hidden; mid-word command wraps (fixed).
- Developer with agents on several machines: how caimander reaches other machines (ssh) is only behind a README link; token counts cover Claude Code and Codex logs only.

### Minor Observations

- The bordered language link can read as a divider at 1440.
- zh headline breaks 等 / 你 at 1440; one zh link orphans 程 on a phone.
- The 160px role column leaves wide gaps after short tags.

### Questions to Consider

- Should the hero show three columns, two unlit and one lit, to picture "one board across projects"?
- Should "See a workflow" stay a hero action, or should the hero commit to Install alone?

Done in the next round (after cba8ce4):

- Home has a short glossary under "Four parts" for CSF, hook, pipx and agy.
- Install's "Before you start" states the requirements as the README gives them: Python 3.9 or later, standard library only, no operating-system list, and the guard-stopped notification is macOS only. The home JSON-LD no longer claims an operating system.
- Pages with a side contents list (install, contribute, workflow pages) also carry it as a closed `<details>` at the top of the article under 900px.
- Install opens with "Just the commands": install, check, serve, and the two guard commands, for readers who have done it before.
