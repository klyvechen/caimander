# Hub articles

Card hub-articles. A "Research" section on the hub site: a list page and an article page, in English and Traditional Chinese. The first article is the roommeter role-mix experiment. Until its runs finish, every number in `design/articles/roommeter.json` is a placeholder, and the page says so in three places: a dashed note at the top, a dashed frame round every chart, and "Placeholder numbers" written inside each chart. The marking turns off when `"sample": false`.

## Files

| File | What it is |
|---|---|
| `site/templates/{en,zh}/article.html` | Article page. `string.Template` fields, same rules as the workflow templates. |
| `site/templates/{en,zh}/articles.html` | List page. |
| `site/templates/{en,zh}/article-item.html` | One list entry. |
| `articles/<id>/article.json` | One article's data (format: SPEC section 15.6). Text fields are `{"en": .., "zh": ..}`. |
| `caimander/hub/articles.py` | Builds the SVG charts and tables and fills the templates, from `caimander hub build`. Standard library only. |

Generated pages go to `<out>/articles/` and `<out>/zh/articles/`. Like the workflow pages, they are build output and are not committed.

## Reading layout

The list uses the home page’s research rows with a kind label, publication date, linked title and summary. The detail page opens on sky blue with the title, summary, dates and author. The section index stays beside the reading column on wide screens and folds into a disclosure above the article on small screens. Method labels and values share a row on desktop and stack on phones. Each chart sits between a keyed legend and its caveat, caption and expandable numbers. Wide tables scroll inside keyboard-focusable regions. Test corrections pair the old and accepted assertions before the verdict and experimenter’s check.

## The article page, top to bottom

1. **Small-sample reminder** (amber; for `"kind": "calculation"` it says "a calculation, not an experiment" instead): "A few runs of one task: read this as one case, not a conclusion." It appears again after "What we saw". The template carries it, so an article cannot drop it.
2. **Placeholder note** (only while `sample` is true).
3. **Method in short**: question, task, what was measured, and what was held fixed.
4. **The three setups**: a table with agents, model, roles, and a link to each setup's code.
5. **Results by stage**: a stage key (Stage 1 core electricity billing; Stage 2 rent, deposits, contracts; Stage 3 notifications and water), then one chart per measure, in this order: hidden-test pass rate, regressions, issues found in blind review (fewer is better), total score (80% hidden tests, 20% interface), tokens, wall-clock minutes.
6. **Limits of this experiment** (a list in the article JSON, `limits`): setup B changes model and team size at once, with an Opus dev and qa pair as the follow-up control; the setups ran at the same time on one machine and one account, so time is a reference only. All runs share one isolated experiment account (a separate macOS user), each in its own folder and session.
7. **What we saw**, **Data and code** (raw data plus each setup's code), **Discuss** (GitHub Discussions link).

Article JSON-LD is `Article` with headline, description, language, datePublished, dateModified, author, image (og.png) and mainEntityOfPage. The list page carries `ItemList`. The `article:published_time` and `article:modified_time` meta tags are also set.

## Charts

- **Form:** grouped bars. Stages run along x, with one bar per setup. The bar is the mean of that setup's runs, and each single run is drawn on it as a white dot. With 3 runs the spread matters as much as the mean, and the dots show it without an error bar.
- **No dual axis:** every measure gets its own chart, never one chart with two scales. Pass rate and total score always run 0 to 100. The others start at 0 and round up to a 1/2/2.5/5 step.
- **Run at the same time:** a measure with `"concurrent": true` (wall-clock time) carries "Run at the same time" in its heading, inside the chart, in the table caption and in its note, which says to read it as a reference only.
- **A measure that does not apply:** a stage given as `null` (regressions in stage 1, which has no earlier stage to break) has no bars. The chart says "Does not apply" there, and the table shows "—".
- **Colour:** A uses site blue `#1749bd`, B deep teal `#00796f` and C violet `#6942bd` on white. Match SVG colours in `articles.py` to the stylesheet swatches.
- **Not colour alone:** A is solid, B is hatched and C is dotted. Each bar has its letter under it. The legend and the setups table show the same swatches.
- **Screen readers:** each SVG has `role="img"` and a `<title>`. Each bar has its own `<title>` (setup, stage and mean), which also gives a hover tooltip with no script. Under every chart, a closed `<details>` "Show the numbers" holds a real table with each run and the mean.
- **Phone:** the chart scales with the column. Its text is 16px in SVG units under 600px, so it stays readable at 390 wide. Under the axis only "Stage 1/2/3" is written; the full names sit once in the stage key, so long names never collide.

## Navigation and chart patterns

Research comes first in the header. All five navigation links stay available on phones, with the language switch beside the wordmark. Links and disclosure controls have 44px targets. The reading grid lets wide tables scroll independently. The repeating stripes on B and dots on C match the SVG textures.

## Original implementation notes (historical)

- The generator builds articles: `caimander hub build` (`caimander/hub/articles.py`, which took over `render_article.py`); the pages and lists are in the sitemap.
- The templates now take `${og_image}` from the build base URL.
- The findings wait for the real runs.
- In the legend, setup C reads "mixed models"; the full split (Opus 5.5 pm and uiux, Sonnet 5.5 dev and qa, Fable 5.2 reviewer) is in the setups table, so the legend stays one line on desktop.
- The code and data links point to `experiments/roommeter/...` paths that do not exist yet.

## Pilot runs and test corrections

- **Pilot.** `pilot_runs: 1` marks the first run of every stage as a pilot. In the charts it is a hollow dot, while the main runs are filled ink dots. The bar is the mean of the main runs only. The table heads that column "Run 1 (pilot)". The caption then reads: "Bars are the mean of each setup's runs after the pilot; filled dots are those runs. Hollow dots are the pilot run, which is not used as main evidence." Hollow against filled is a shape difference, so it does not depend on colour.
- **Limits first.** `caveat` is the first sentence, in amber bold, of every chart caption, and it opens every table caption (ceo: the limits sit beside the numbers).
- **Test corrections.** A section after the results with one row per changed hidden test (C1 to C10 for roommeter): the question as written, the original assertion, the range accepted now, and Fable's verdict (bold) with its reason. qa supplies the text from the method document. Until then the rows are placeholders. With no corrections, the section says "No hidden test was changed."

## Pilot-only charts and the pilot case voice

- **Only pilot runs.** When every stage of a metric has only its pilot run(s) (`pilot_runs` equals the run count), the chart draws no bars: a mean of pilots would look like evidence. Each run is a white ring in its setup's colour; with one run the value is printed above it. The setups are spread 44px apart so two labels never touch. Letters under the axis carry identity, so colour is not the only cue. The legend swatches become rings too. The table drops its Mean column. The caption reads: "Each setup has only its pilot run so far. Each ring is that run; there is no mean, and one run cannot rank the setups."
- **Headings do not count setups.** The setups heading is "Setups" / 「參加的組合」, so a two-setup pilot does not say "three".
- **Voice of the pilot case** (title and lead, in `article.json`): a case, not a contest. Title: 「試跑案例：兩個 AI 隊形做同一個分租電費系統」 / "Pilot case: two AI team setups build the same shared-rent electricity app". The lead says what was run and what to watch for, and does not name a winner. Avoid "beats", "wins", "better", "勝出", "比較好".
- **Real pilot data check (2026-12-20).** Rings are 64 units apart so close values ("95.2%" and "98.4%") keep apart on a 390px phone; the group letters sit lower so a ring at 0 does not cover them; the left margin grows with the longest axis label, so "10 min" is not cut.
- **Test corrections as blocks (2026-12-20).** The corrections were a six-column table whose cells are paragraphs: rows grew screens tall and the experimenter's check sat off the right edge on every width. Each correction is now a list item: its id, then labelled parts. Question, then original assertion and the accepted range side by side (stacked on a phone), then Fable's verdict and reason, then the experimenter's check under a dashed rule. Text in the article that said "table" or "column" for this part now says "list" or "part".
