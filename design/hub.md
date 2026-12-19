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
| 4 | Responsive | 3 | Checked at 1440 and 390. Nav wraps to two rows on a phone; nav and table-of-contents links are about 32–36px tall (above the 24px AA minimum, below 44px). |
| 5 | Implementation integrity | 3 | Fixed: the primary button's hover used the calling peach, against The One Caller Rule; now `shell-ink`. Detector findings that remain are listed below as false positives. |
| | **Total** | **16/20** | |

Fixed earlier in this card: a class clash (`.sec` on a button) that stretched the secondary action; role names that looked like input fields (now `site-role-tag`); command and prompt lines cut at the box edge (now wrapping); a heading scale flatter than 1.25× per step.
