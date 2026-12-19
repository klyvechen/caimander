# Hub articles

Card hub-articles. An "Articles" section on the hub site: a list page and an article page, in English and Traditional Chinese. The first article is the roommeter role-mix experiment. Until its runs finish, every number in `design/articles/roommeter.json` is a placeholder, and the page says so in three places: a dashed note at the top, a dashed frame round every chart, and "Placeholder numbers" written inside each chart. The marking turns off when `"sample": false`.

## Files

| File | What it is |
|---|---|
| `site/templates/{en,zh}/article.html` | Article page. `string.Template` fields, same rules as the workflow templates. |
| `site/templates/{en,zh}/articles.html` | List page. |
| `site/templates/{en,zh}/article-item.html` | One list entry. |
| `design/articles/<id>.json` | One article's data. Text fields are `{"en": .., "zh": ..}`. |
| `design/render_article.py` | Builds the SVG charts and tables and fills the templates: `python3 design/render_article.py <out>`. Standard library only. The hub generator can import `build_page()` and `build_list()`, or run it as it is. |

Generated pages go to `<out>/articles/` and `<out>/zh/articles/`. Like the workflow pages, they are build output and are not committed.

## The article page, top to bottom

1. **Small-sample reminder** (amber, fixed in the template): "A few runs of one task: read this as one case, not a conclusion." It appears again after "What we saw". The template carries it, so an article cannot drop it.
2. **Placeholder note** (only while `sample` is true).
3. **Method in short**: question, task, what was measured, and what was held fixed.
4. **The three setups**: a table with agents, model, roles, and a link to each setup's code.
5. **Results by stage**: one chart for each measure (hidden-test pass rate, tokens, wall-clock minutes).
6. **What we saw**, **Data and code** (raw data plus each setup's code), **Discuss** (GitHub Discussions link).

Article JSON-LD is `Article` with headline, description, language, datePublished, dateModified, author, image (og.png) and mainEntityOfPage. The list page carries `ItemList`. The `article:published_time` and `article:modified_time` meta tags are also set.

## Charts

- **Form:** grouped bars. Stages run along x, with one bar per setup. The bar is the mean of that setup's runs, and each single run is drawn on it as a white dot. With 3 runs the spread matters as much as the mean, and the dots show it without an error bar.
- **No dual axis:** pass rate, tokens and minutes get three charts, never one chart with two scales. The pass-rate axis is always 0 to 100%; the others start at 0 and round up to a 1/2/2.5/5 step.
- **Colour:** A `#257de0`, B `#00a19a`, C `#6a4ce2`, checked with the dataviz palette validator on the white chart surface. Lightness, chroma, colour-blind separation (worst ΔE 16.2) and contrast all pass. The board's calling orange stays reserved for "waiting on you" and is not used.
- **Not colour alone:** A is solid, B is hatched and C is dotted. Each bar has its letter under it. The legend and the setups table show the same swatches.
- **Screen readers:** each SVG has `role="img"` and a `<title>`. Each bar has its own `<title>` (setup, stage and mean), which also gives a hover tooltip with no script. Under every chart, a closed `<details>` "Show the numbers" holds a real table with each run and the mean.
- **Phone:** the chart scales with the column. Its text is 16px in SVG units under 600px, so it stays readable at 390 wide. Stage labels are two lines ("Stage 1" / "core features"), so neighbouring labels never collide.

## Site changes made for this

- "Articles" is added to the top nav. On phones, GitHub leaves the top nav (the footer still links it), so Install, Workflows, Articles and Contribute fit in one row with 44px targets.
- The phone `.doc` grid now uses `minmax(0, 1fr)`. Before this, a wide table could push the whole page past 390px.

## Detector

- **Low-contrast (6):** the same false positive as the rest of the site. Text on the teal header band is compared against the page grey.
- **Repeating-stripes-gradient (2):** this is the legend swatch for setup B. The stripes are deliberate: they match the hatch in the chart, so B can be told apart without colour.

## Not done

- The generator does not build articles yet. `render_article.py` is the reference; dev decides whether to fold it into `caimander/hub`, and whether articles join the sitemap.
- The setup C model is "to be filled in", and so are the findings. They wait for the real runs.
- The code and data links point to `experiments/roommeter/...` paths that do not exist yet.
