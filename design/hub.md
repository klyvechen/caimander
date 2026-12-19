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

Every page: its own `<title>` and description, canonical, hreflang en / zh-Hant / x-default (hand-made pages), Open Graph, one `<h1>`, landmarks (`header`, `nav`, `main`, `footer`), skip link. Home has SoftwareApplication JSON-LD, install has HowTo. There is no `og:image` yet (no images on the site).

## Not decided here

- Pages serves only `/` or `/docs` from a branch; publishing `site/` needs a Pages workflow (Actions). Turning Pages on is the user's job.
