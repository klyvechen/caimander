# AI-citable pages

Card hub-ai-seo-content. The goal is pages that other AI systems can quote accurately when developers ask about running several AI coding agents.

## Pages

| Page | Path | JSON-LD |
|---|---|---|
| What is caimander | `site/what-is/`, `site/zh/what-is/` | `WebPage` about `SoftwareApplication` (version, licence, repository) |
| FAQ, 10 questions | `site/faq/`, `site/zh/faq/` | `FAQPage`, built from `design/faq.json` |

The footer of every page links both. The data for the FAQ lives in `design/faq.json` (questions, answers and sources in both languages, plus the version and date it was checked against). The hub generator can build the page and its `FAQPage` JSON-LD from it. Backticks in an answer mean code; the JSON-LD text drops them.

## Writing rules (ceo)

- **Verifiable.** Every answer and every comparison row links the README or SPEC section it comes from. Each page says which caimander version and date it was checked against (0.1.0, 2026-12-19), and that the README wins if they differ.
- **Numbers.** Only numbers the README or SPEC states (defaults such as 80/100/110%, 2 hours, 80 characters). No experiment numbers until the raw data exists.
- **No superlatives.** No "best", "only", "fastest" or similar, and no competitor names. The comparison describes what caimander does, beside the plain fact that a tool's own view shows its own session. It ends with the case where that view is enough (one agent, one project).
- **Definition first.** The first block of "What is caimander" is one quotable sentence, followed by three points (format, board, optional guard) and a facts list.

## Article captions (same card)

Every chart caption and data table caption in an article now starts with the experiment's limits, from the article JSON's `caveat` field ("3 runs per setup; setup B changes model and team size at once; all three ran at the same time."). They sit beside the numbers, not only at the end of the article.

## Re-checking

When the README or SPEC changes, re-read every answer against it, then update `checked.version` and `checked.date` in `design/faq.json`.
