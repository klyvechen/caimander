# Pools on the board (P4)

One row in Token usage, one bar per provider pool (claude, codex, agy…). It answers "will this week's real allowance last, and who is eating it". Markup and copy: `design/render_pool.py` (`pool_row()`, `COPY`); styles: the `/* pools */` block at the end of `caimander/board.css`.

Check it: `python3 design/render_pool.py [outdir]` writes `<lang>-board.html` (claude near, codex fine, agy not counted), `<lang>-board-over.html` (claude past 100%) and `<lang>-board-stale.html` (with the stall band). Look at 1440 and 390 px.

## Where

Header → stall band (if any) → projects → Needs a look → Token usage with totals, **pools** and notes. The stall band stays first: when it shows, these numbers may be old too. The row is not drawn when no pool is configured.

## One pool

Reuses the project budget bar (`.bud ok|warn|over`, `.bl`, `.bt`), so the three colours mean the same thing:

| level | when | look |
|---|---|---|
| `ok` | under 80% | teal bar, label 已用 / Used |
| `warn` | 80% to 100% | amber label and bar, 接近額度 / Near allowance |
| `over` | over 100% | the whole cell takes the calling fill, 超出額度 / Over allowance |

Dev's `level` may use the guard names; `hold` and `stop` both show as `over` (a pool does not block anything; it only tells you).

Lines in a cell, top to bottom:

1. **name, label, percent** · **used / ~budget** (`pool.figures`). Pools run to millions, so numbers of 1M and up use two decimals (`1.25M / 估 1.20M`); below that the usual `tokens()`.
2. **bar**, 0–100%, no tick marks (the guard's 80/100/110 ticks belong to projects and cards).
3. **pace** with an outlined 估計 / estimate tag, from `per_day_avg` and `projected_end`:
   - `projected_end` this week: 每天約 258.0k，照這速度約 12/18（五）用完 / About 258.0k a day: runs out around Fri Dec 18
   - `projected_end` null (lasts the week): 每天約 43.5k，照這速度本週用不完 / About 43.5k a day: lasts the week
   - `remaining` ≤ 0: 每天約 258.0k，已超過估計額度 48.0k / About 258.0k a day: 48.0k past the estimate
4. **top project** from `by_project`: 用最多：orbit-ml（40%）/ Most used by orbit-ml (40%). Share of this pool's `used`.
5. **over-committed**, only when set: ▲ 各專案配額加起來 1.26M，比這個池多 60.0k / ▲ Project budgets add up to 1.26M, 60.0k more than this pool. Amber text with ▲, not a fill: it is a planning hint, not a call.

## Not counted

When caimander cannot read a provider's usage yet (agy today), `used` is null: no bar and never a 0. Dashed border, a dashed 未計入 / Not counted tag, then 還讀不到 agy 的用量，所以不是 0，而是不知道。/ agy usage can't be read yet, so this is unknown, not zero. and the estimated allowance.

## Asks for dev

1. `used: null` (not 0) for a pool whose usage is not read. `level`, `remaining`, `per_day_avg`, `projected_end` null too.
2. `over_committed`: the sum of the project budgets on this pool when it is larger than `budget`, else null. The cell needs the sum to say by how much; a boolean is not enough.
3. `projected_end`: a date, null when the pool lasts past the end of the week.
4. `by_project`: tokens per project in this pool, this week.
5. Copy keys: move `COPY` from `render_pool.py` into `i18n.py` as is (`pool.*`).
6. Header counter: 超出配額 N still counts projects only. A pool over 100% shows in its own cell; no new counter.

## This window (pool-5h)

A pool with `window_hours` gets a "this window" line under the pace lines (dev's build; uiux may restyle): **本段 / This window** · used / ~limit · percent · 約 HH:MM 重置 / resets about HH:MM (local time), and a thin second bar when `window_tokens` is set. With no window running it says 下一段從下一則訊息開始 / The next window starts with the next message. The cell always ends with the line 用本機紀錄推算，不是供應商的官方數字 / Worked out from this machine's records, not an official figure from the provider. It only reports; the guard does not read it.
