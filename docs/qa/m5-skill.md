# M5 skill 驗收（main 181782c）

結論：**通過。** 一個沒看過本專案的 subagent，只讀 `skills/caimander-status/SKILL.md`（不跑 `caimander`），寫了 3 個情境的進度檔，第一次就全部通過 `caimander check`。情境裡放的假金鑰和 email 沒有寫進檔案；`waiting` 只用在要使用者決定的事；每檔最多一張 `doing`；中文 title 和長背景都在限制內。

只測了一個模型、一次。Codex、Gemini 和 `docs/agents-snippet.md`（proposal 第 3 節的驗收標準）沒測。

## 建議改（都不擋）

| # | 問題 | 建議 |
|---|---|---|
| K1 中 | `id` 沒寫命名規則（只說 short stable name），寫成 `Login Page` 或中文就整檔失效。snippet 的 `agent`、`project`、`id` 也都沒寫。 | 寫明跟 `agent` 同一個規則。 |
| K2 中 | skill 叫人照 `SPEC.md` 9.3 對應 usage 欄位、手動檢查時也靠規則，但發佈的 skill 資料夾沒有 `SPEC.md`。 | 附 SPEC 的 raw 網址，或把對應表放進 skill 資料夾。 |
| K3 低 | 做到一半暫停、或送審中的工作沒有合適的 status（subagent 的回饋；它標成 `todo`）。 | 一句話指定用 `todo`。 |
| K4 低 | `state` 四個值沒說明何時用哪個（同上）。 | 例如：卡在使用者身上、沒別的事可做才用 `blocked`。 |

## snippet 驗收（main c3a4639）

另一個沒看過本專案的 subagent，只讀 `docs/agents-snippet.md` 裡可貼上的那段（不開 `SPEC.md` 網址、不跑 `caimander`），3 個情境的進度檔第一次全部通過 `caimander check`。假密碼和連線字串沒寫進去；`Pixel_Dev`、`Pixel App (iOS)` 轉成了合法名稱。只測一個模型一次；Codex、Gemini 沒測。

| # | 問題 | 建議 |
|---|---|---|
| K5 低 | 「waiting on a build or review stays `doing`」和「At most one `doing`」衝突：一件在跑 CI、手上做另一件時無法兩者都遵守（subagent 把 CI 那件標 `todo`）。 | 改成：手上沒做別的事才維持 `doing`，否則標 `todo`。 |
