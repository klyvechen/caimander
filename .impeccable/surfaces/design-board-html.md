---
version: 1
slug: "design-board-html"
primary_target: "design/board.html"
related_targets: ["design/p-*.html"]
---

# Surface: design/board.html (the caimander board)

Mode: Operate. Static reference board for M3 (`board.py` renders the same markup). Desktop first (>=900px: one vertical column per project, 3 per page), phone portrait second. Each project also has a detail page (design/p-<name>.html; served as /b/<token>/p/<project>).

Audience and job: one developer commanding many AI agents; first question "does anything need my decision now, and where do I go to answer it?", second "where is each project, what did the tokens go to?".
Constraints: no script, external fonts, images, forms or buttons; links only the two program-built in-site forms /b/<token>/ and /b/<token>/p/<project>; inline CSS only (CSP default-src 'none'); `<details>` for collapse; titles shown at most 20 chars collapsed, full title (max 80) when a card is opened; fictional data only (acme-web, demo-pm, ...).
Replaces the private prototype's board (critique 21/40, see design/critique.md).

## Direction contract

THESIS: The board is a service-hall calling display. Every project lane is a counter window; the only thing that lights up is a number that is calling you. It refuses the category default of a grey kanban with one orange pill, and the old board's habit of painting a peach column even when it is empty.
OWN-WORLD: Cool lobby off-white ground (#eef1f0), deep teal shell header (#0e3a40) and teal-ink text, white counter panels with hairline borders; the calling colour is a burnt red-orange used only for waiting (card fill #b33d0c, darkened from #b8400e for contrast margin, lit digits #ff7a4d on a near-black display #101415); an unlit display is pale grey with grey digits. System sans (PingFang TC / Noto Sans TC / system-ui), tabular numerals for every count.
STORY: The visitor sees the master display (等你確認 N, 卡住 M, updated time) and knows in one second whether anything needs them; scans lit counter displays down the lane headers to find which project; reads the waiting card's title and its address line (agent @ machine) and goes there. Errors and stale data say what is wrong and what to do, never hidden.
FIRST VIEWPORT: Desktop 1280: teal header band full width with weekly token totals (last week with change, this week so far) and the master display at its right (big lit 等你確認, 卡住, 超出配額), updated time and machine count at left. Below, a page bar (page number, its project names, its waiting count) and three equal project columns aligned by subgrid: header (project name linking to its detail page, counter display at right, then the weekly budget bar, then agents @ machine), then waiting, doing, collapsed todo N and done N, each heading with its status mark; the project's token table at the foot of the column. Further projects are on later pages (exclusive <details>).
FORM: Grounded candidate 3 of 7 (queue-number calling display), seed:6eb1ced1dd2ec142. Raises: from the split-flap board, lanes ranked by need (waiting > blocked > rest) and columns never move; from the doujin catalog, every waiting card carries its address like a table code; from the Japanese high-density site, hairline-ruled modules with no whitespace inflation; from the airport sign system, the calling colour does exactly one job.
FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
