# M7 專案資訊驗收（m7-info 50463c8，main a9ac2e7）

結論：**通過，有兩項低優先建議（P1、P2）。**

## 通過（`tests/accept_m7.py`）

- 網址檢查拒絕：`javascript:`、`http:`、`data:`、`file:`、相對網址、前後空白與控制字元、帳密、非 ASCII 網域、反斜線、引號、角括號、反引號、超長、非字串、字母或超界 port。錯誤訊息和 `serve`／`render` 的輸出都不重複網址內容，沒有 traceback。
- 進度檔的 title、desc、project，以及自訂的 `links`、`url`、`href`、`description` 欄位，都不會變成連結。
- 外部連結只出現在有設定的那個專案詳細頁；順序正確、`href` 有跳脫、帶 `rel="noopener noreferrer"`；當時為 `Referrer-Policy: no-referrer`（看板加入回答表單後改為 `same-origin`），連結裡沒有看板 token。
- 總覽、其他專案頁、靜態 `render` 沒有任何外部連結。
- 單元測試 69 個全過；`accept_m3`、`m4`、`m41`、`m6` 0 失敗（M6 的 O1、O2 已修好）。

## 低優先（實測）

網址來自使用者自己的設定檔，所以風險低。

| # | 問題 | 建議 |
|---|---|---|
| P1 | punycode 網域（`xn--…`）會被接受。畫面顯示的是 `xn--` 原樣，看得出來，但跟「拒絕 IDN」的要求不符。 | 任一段以 `xn--` 開頭就拒絕；若要允許 punycode，就把要求改掉。 |
| P2 | port 寫 `+80`、`8_0` 會被接受（Python `int()` 認得），瀏覽器不認，變成壞連結。 | port 字串必須全是數字。 |
