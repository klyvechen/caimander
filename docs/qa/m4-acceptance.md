# M4 驗收（m4-usage 08a6ebb）

結論：**原文和路徑沒有外流；有一項要修（L1）。** 全部用臨時 HOME 和合成資料，沒有讀真實的 `~/.claude` 或 `~/.codex`。

## 通過

- `tests/accept_m4.py`（真的跑 `render` 和 `serve`）：在對話內容、工具結果、摘要、標題、cwd、分支名、日誌目錄名、codex 指示與訊息、usage 檔多餘欄位和壞行都埋字串；`~/.cache/caimander/`（`state.db`、`usage.json`）、總覽、詳細頁、靜態檔、server 輸出都找不到，也找不到任何臨時 HOME 路徑。快取檔其他人不可讀。
- 去重：Claude 同一 `message.id` 重複行（取後面的大數字）、subagent 檔、第二個 `.claude*` 目錄；Codex 重複事件和 fork 重播；records 的 `req`；重讀一次總數不變。
- `usage/` 惡意行：總數和無效行數（28）符合預期。
- 配額：`cache_read` 不計入；週一 00:00（本地時間，含用 UTC 寫的同一瞬間）算本週，週日 23:59:59 算上週。
- `accept_m3.py` 0 失敗；單元測試 47 個全過。

## 要修

| # | 問題 | 建議 |
|---|---|---|
| L1 中 | usage 檔裡只要有一個單獨的 `\r`，那之後的行永遠不會被讀，也不計入無效行：`_Capped` 用 `bytes.splitlines`（`\r` 也切），`new_lines` 遇到不是 `\n` 結尾的片段就停。用量和配額無聲少算。（實測） | `usage/records.py` 改用 `io.BytesIO(data).readlines()`（只切 `\n`）。在匯出副本試改後 `accept_m4.py` 0 失敗。 |
| L2 低 | Claude／Codex 日誌裡有一個極端未來時間（`9999-12-31T23:59:59Z`）時，轉本地時間 `OverflowError`，整個 token 統計消失（看板仍會顯示）。records 有擋未來時間，日誌沒有。（實測） | 日誌事件晚於現在超過 5 分鐘就略過。 |

## 沒測

真實工具寫出的日誌格式（只用依程式白名單合成的資料）、大量日誌的首次讀取時間、兩個程序同時更新。
