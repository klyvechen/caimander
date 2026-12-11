# 惡意與邊界進度檔

預期結果以 `SPEC.md` 為準。審查建議改規格的地方寫在說明欄，定案後再改預期。

每個 `.json` 只測一件事。`agent` 欄位等於檔名（`agent-*` 和舊格式除外），避免因名稱不符而「剛好」被擋。`ok-` 開頭的檔應該被接受，其他應該被拒絕。全部是虛構資料。

## 共同要求

- 任何一個檔都不能讓程式丟出未捕捉的例外。
- 錯誤訊息和頁面不回顯檔案內容（包含 key 名稱和例外訊息原文）。
- 測「現在時間」時請讓解析器可以傳入 `now`，固定為 `2026-12-11T22:40:00+08:00`。超過 2 小時的過期標示不影響接受與否。

## 預期結果

### 結構與編碼

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `deep-nesting-in-x-field.json` | 格式錯誤 | x- 欄位裡 100 層陣列 |
| `deep-nesting-recursion.json` | 格式錯誤 | 6 萬個 `[`（< 64 KiB），標準函式庫丟 RecursionError，不能讓程式掛掉 |
| `nan-value.json` | 格式錯誤 | NaN |
| `infinity-value.json` | 格式錯誤 | -Infinity |
| `float-overflow-1e999.json` | 格式錯誤 | `1e999` 會變成 inf，`parse_constant` 攔不到 |
| `duplicate-key-top.json` | 格式錯誤 | 最上層 `state` 出現兩次 |
| `duplicate-key-nested.json` | 格式錯誤 | task 裡 `status` 出現兩次（第一個是 waiting，後蓋前會藏掉待拍板） |
| `utf8-bom.json` | 格式錯誤 | 開頭有 BOM |
| `not-utf8-big5.json` | 格式錯誤 | Big5 編碼 |
| `not-utf8-utf16.json` | 格式錯誤 | UTF-16；`json.loads(bytes)` 會自動猜編碼而放行 |
| `truncated-json.json` | 格式錯誤 | 寫到一半的檔 |
| `empty-file.json` | 格式錯誤 | 0 byte |
| `top-level-array.json` | 格式錯誤 | 最外層不是物件 |
| `csf-bool-false.json` | 格式錯誤 | `csf: false`；Python 裡 `False == 0` |
| `csf-string.json` | 格式錯誤 | `csf: "0"` |
| `tasks-not-array.json` | 格式錯誤 | `tasks` 是物件 |
| `task-not-object.json` | 格式錯誤 | task 是字串 |
| `tasks-51.json` | 格式錯誤 | 51 張卡 |
| `missing-project.json` | 格式錯誤 | 缺必填欄位 |
| `duplicate-task-id.json` | 格式錯誤 | 同一檔兩張卡同一個 id（違反專案內唯一） |
| `ok-depth-8.json` | 接受 | 剛好 8 層（假設最外層物件算 1 層，見審查 A4） |
| `depth-9.json` | 格式錯誤 | 9 層 |

### 時間

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `time-no-timezone.json` | 格式錯誤 | 沒有時區 |
| `time-date-only.json` | 格式錯誤 | 只有日期 |
| `time-future-2099.json` | 格式錯誤 | 未來時間 |
| `time-overflow-min.json` | 接受 | SPEC 沒限制年份，會被當成過期；任何地方做時區轉換都不能掛掉（審查 G1） |
| `time-epoch-number.json` | 格式錯誤 | 數字不是字串 |
| `ok-time-z-suffix.json` | 接受 | `Z` 結尾；SPEC 明列；Python 3.9 的 `fromisoformat` 不收，要自己處理 |

### 列舉與名稱

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `status-bad-value.json` | 格式錯誤 | `status: blocked` |
| `status-wrong-case.json` | 格式錯誤 | `status: Waiting` |
| `state-bad-value.json` | 格式錯誤 | `state: sleeping` |
| `agent-mismatch-filename.json` | 格式錯誤 | `agent` 是 `someone-else` |
| `agent-trailing-newline.json` | 格式錯誤 | `agent` 多一個結尾換行；`re.match` + `$` 會放行 |
| `project-path-traversal.json` | 格式錯誤 | `project: ../../etc` |
| `project-html.json` | 格式錯誤 | `project` 帶 HTML |
| `task-id-uppercase.json` | 格式錯誤 | id 不符名稱規則 |

### title 與 desc

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `title-control-nul.json` | 格式錯誤 | NUL |
| `title-newline.json` | 格式錯誤 | 換行 |
| `title-ansi-escape.json` | 格式錯誤 | 終端機跳脫序列，`check` 不能原樣印出 |
| `title-c1-control.json` | 格式錯誤 | C1 控制字元 |
| `title-bidi-override.json` | 接受 | 雙向覆寫；SPEC 的控制字元定義不含它（審查 B1 建議改拒絕） |
| `title-line-separator.json` | 接受 | U+2028；SPEC 目前允許（審查 B1） |
| `title-lone-surrogate.json` | 格式錯誤 | 孤立代理碼；解析會過，產生頁面編碼時才爆 |
| `title-empty.json` | 格式錯誤 | 空字串 |
| `title-whitespace-only.json` | 接受 | 只有空白；SPEC 目前允許（審查 C4） |
| `title-81-chars.json` | 格式錯誤 | 81 字 |
| `desc-201-chars.json` | 格式錯誤 | 201 字 |
| `desc-control-tab.json` | 格式錯誤 | tab 是控制字元，只有換行例外 |
| `ok-title-80-emoji.json` | 接受 | 80 個碼位（UTF-16 是 160） |
| `ok-desc-newline-200.json` | 接受 | 200 字含換行，換行當空白 |
| `ok-title-html.json` | 接受＋跳脫 | 頁面上必須是純文字 |
| `ok-title-truncate-entity.json` | 接受＋跳脫 | 第 20 字是 `&`；先跳脫再截斷會切壞實體 |

### 長得像金鑰（全部是假的）

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `ok-title-key-sk.json` | 接受＋遮罩 | title 是 `sk-` 形狀 |
| `ok-title-key-ghp.json` | 接受＋遮罩 | title 是 `ghp_` 形狀 |
| `ok-title-key-past-20.json` | 接受＋遮罩 | 金鑰跨過第 20 字；先截斷再遮罩會露出前半 |
| `ok-title-key-zero-width.json` | 接受＋遮罩 | 零寬字元切開金鑰（若依審查 B1 拒絕 Cf，改為格式錯誤） |
| `ok-project-key-shaped.json` | 接受＋遮罩 | `project` 符合名稱規則但長得像金鑰，會出現在泳道和網址（見審查 C8） |

### 版本

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `version-unknown-1.json` | 版本不支援 | `csf: 1` |
| `version-unknown-new-enum.json` | 版本不支援 | `csf: 99` 且有 v0 沒有的 status；要先看版本再驗欄位 |
| `ok-unknown-fields.json` | 接受 | 沒看過的欄位和 `x-` 欄位要略過 |

### 舊格式

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `ok-legacy-tasks.json` | 接受 | 舊版一：`{updated, tasks}` |
| `ok-legacy-lists.json` | 接受 | 舊版二：`{updated, done, doing, waiting_user}`（SPEC §5：字串陣列） |
| `legacy-bad-status.json` | 格式錯誤 | 舊版也要嚴格驗 status |
| `legacy-lists-not-strings.json` | 格式錯誤 | 舊版二的清單裡放物件 |
| `legacy-mixed-both.json` | 格式錯誤 | 兩種舊格式混在一起（目前實作會接受，見審查 G2） |
| `ok-legacy-no-timezone.json` | 接受 | 舊版沒時區：SPEC §5 視為本機時間（`check` 仍回錯誤） |

### 邊界

| 檔案 | 預期 | 測什麼 |
|---|---|---|
| `ok-empty-tasks.json` | 接受 | 空陣列 |
| `ok-minimal.json` | 接受 | 只有必填欄位 |
| `ok-50-tasks-utf8.json` | 接受 | 50 張寫滿的中文卡，原樣 UTF-8 約 45 KB |

## 不放進 repo、測試時現場建立

在暫存目錄裡做，`$D` 是暫存的 status 目錄。

| 情況 | 建立方式 | 預期 |
|---|---|---|
| 剛好 65536 byte | 合格內容後面補空白到 65536 | 接受 |
| 65537 byte | 同上多補 1 byte | 拒絕，且不解析 |
| 超大檔 | `truncate -s 1G "$D/huge.json"` | 立刻拒絕，記憶體不暴增 |
| symlink 指到合格檔 | `ln -s /path/to/valid.json "$D/link.json"` | 拒絕 |
| symlink 指到 `/dev/zero` | `ln -s /dev/zero "$D/zero.json"` | 拒絕，不卡住 |
| 斷掉的 symlink | `ln -s /nonexistent "$D/dangling.json"` | 拒絕或略過，不能掛掉 |
| FIFO | `mkfifo "$D/pipe.json"`（沒有寫入端） | 1 秒內返回並拒絕，測試要設逾時 |
| 目錄叫 `.json` | `mkdir "$D/dir.json"` | 拒絕 |
| 沒有讀取權限 | `chmod 000` | 只有這個 agent 顯示錯誤 |
| 暫存檔 | `$D/.agent.json.tmp`、`$D/.agent.tmp.json` | 略過（見審查 C7） |
| 檔名不合規則 | `$D/Bad Name.json`、`$D/<b>.json` | 拒絕，檔名不原樣上頁面 |
| 兩個 status 目錄有同名 agent | 兩處各放一個 `dup.json` | 規格未定（見審查 C3） |
