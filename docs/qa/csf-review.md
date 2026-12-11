# CSF v0 審查（M0）

審查對象：`SPEC.md`（f50991a）和 `docs/proposal.md` 4.2 節。標「實測」的項目在本機 Python 3.9.6 重現過；其他是讀規格推論。測試檔在 `tests/fixtures/bad/`。

優先度：**高**＝照規格寫會出錯、外洩或漏掉待拍板的事；**中**＝兩個實作會做出不同結果；**低**＝補充。

## A. 照字面實作就會壞（高）

| # | 問題 | 怎麼利用或誤讀 | 建議 |
|---|---|---|---|
| A1 | 64 KiB 上限的估算只在「不跳脫非 ASCII」時成立。（實測） | Python `json.dump` 預設 `ensure_ascii=True`：50 張寫滿的中文卡是 87 KB，emoji 是 171 KB。完全合格的內容被拒，整個 agent 從看板消失。 | 寫入端規定直接寫 UTF-8（`ensure_ascii=False`），skill 和 snippet 附寫法；或上限提高到 256 KiB。 |
| A2 | §3 只寫「ISO 8601 帶時區或 `Z`」。（實測） | Python 3.9 的 `fromisoformat` 不收 SPEC 允許的 `Z`，也不收 `+0800`。週日期、無分隔符等寫法各實作收的不一樣。 | 只收 `YYYY-MM-DDTHH:MM:SS[.ffffff](Z\|±HH:MM)`，寫進 SPEC 和 schema。極端年份轉 UTC 會 `OverflowError`（實測），年份限 2000–2999。 |
| A3 | §6 規定「遮罩 → HTML 跳脫 → 截斷」。 | 截斷跳脫後的字串會切出 `&am`；80 字上限也會被實體長度吃掉。若有人自行改成先截斷再遮罩，跨過第 20 字的金鑰只剩前半，遮罩認不出來就露出。 | 改成「遮罩 → 截斷（依碼位）→ HTML 跳脫」。 |
| A4 | 深度上限 8 沒說怎麼算；沒提溢位數字和遞迴錯誤。（實測） | 最外層算 0 或 1 結果不同。`1e999` 變成 inf，`parse_constant` 攔不到。6 萬個 `[` 丟 `RecursionError`，沒接住整頁就掛。 | 寫明最外層物件算第 1 層；非有限浮點數一律錯；任何解析例外都轉成「格式錯誤」。 |
| A5 | `csf` 寫「整數」，沒說布林不算。（實測） | `False == 0`，`"csf": false` 通過版本檢查。 | 型別必須是整數且不是布林。順序固定為：安全解析 → 看版本 → 驗欄位，否則新版檔案會被報成「格式錯誤」。 |
| A6 | §1 的名稱規則寫成 `^…$`。（實測） | 照抄到 Python `re.match`，`$` 會放過結尾換行，`"dev\n"` 通過，之後進到網址和合併鍵。 | 寫明整串比對（`fullmatch`）。 |
| A7 | 只要一張卡有錯，整個檔就是「格式錯誤」，而且沒說錯誤的檔在看板長什麼樣、分到哪條泳道。 | agent 打錯一個 status，它所有 `waiting` 卡一起消失，使用者以為沒有事要拍板。 | 維持整檔拒絕，但規定錯誤檔要用跟 `waiting` 一樣醒目的方式顯示（agent 名取自檔名，專案列「未知」）。 |

## B. 安全漏洞（高）

| # | 問題 | 怎麼利用或誤讀 | 建議 |
|---|---|---|---|
| B1 | §3 的控制字元只含 C0、DEL、C1。 | 雙向覆寫（U+202E）可讓「待拍板」的 title 讀起來跟實際相反；U+2028、零寬字元通過；零寬字元還能切開金鑰躲遮罩。 | 禁 Unicode 類別 Cc、Cf、Cs、Zl、Zp（desc 只例外 `\n`）。若要保留 emoji 組合用的 U+200D，單獨列例外，且遮罩前先移除。 |
| B2 | 孤立代理碼 `\ud800` 是合法 JSON。（實測） | 驗證通過，輸出頁面時 `UnicodeEncodeError`，一個檔讓整個看板掛掉。 | 同 B1，Cs 一律拒絕。 |
| B3 | §6「token-like strings」沒定義。 | 沒法驗收；遮太鬆會外洩，遮太兇（高熵）會把 commit hash、任務代號遮掉。email、電話、帶 token 的私密網址禁止寫入，但讀取端沒要求遮。 | SPEC 列出最低要遮的樣式（`sk-`、`ghp_`、`github_pat_`、`AKIA`、`xox?-`、JWT、PEM 標頭、長隨機字串的長度門檻、email、URL），並附正反例。 |

## C. 講不清楚的地方（中）

| # | 問題 | 怎麼利用或誤讀 | 建議 |
|---|---|---|---|
| C1 | 「晚超過 5 分鐘算錯」沒說算哪一種錯。 | 遠端機器時鐘快 6 分鐘，整個 agent 變格式錯誤。 | 另立「時間異常」，卡片照顯示並加標示；或明說整檔拒絕。（測試檔目前預期拒絕。） |
| C2 | 舊格式（§5）沒說 `agent`、`project` 從哪來，舊版要不要套同一套長度、數量限制；舊 `tasks` 的 status 值域沒寫。 | 各實作自己猜。另外，v0 檔漏寫 `csf` 或寫成 `CSF` 會被當舊版，錯誤訊息很難懂。 | `agent` 取檔名、`project` 由設定檔指定；有 `agent` 或 `project` 但沒 `csf` 就算錯；舊版套同一套安全與長度限制。 |
| C3 | 多個 status 目錄可能有同名 agent；識別鍵只有 `(機器, agent)`。 | 舊目錄和預設目錄各一份，哪份贏看實作，可能永遠顯示舊資料。 | 取 `updated` 較新的並顯示「重複」。另限制每個目錄最多讀幾個檔（建議 200）。 |
| C4 | 全空白的 title 算不算 1 字；desc 的 `\r\n`。 | 全空白 title 是一張看不見的待拍板卡。Windows 換行的 `\r` 是控制字元，整檔被拒。 | 去掉前後空白後至少 1 字；明定 `\r\n` 視為換行或明說拒絕。 |
| C5 | 選填欄位給 `null` 合不合格沒說。 | AI 常寫 `"desc": null`。 | 明定（建議：視同沒填）。 |
| C6 | `id`「同一個專案內唯一」，但解析器一次只看一個檔；同一檔重複怎麼辦也沒說。 | 兩個 agent 做同一個 feature 本來就會用同一個 id。 | 改成「同一檔內唯一，重複算錯」；跨檔同 id 表示同一個 feature。 |
| C7 | 原子寫入沒規定暫存檔名和權限；目錄沒說讀哪些檔。 | 暫存檔叫 `x.tmp.json` 會被當 agent 讀到一半的內容。共用機器上別人讀得到進度檔。 | 只讀不以 `.` 開頭的 `*.json`；暫存檔用 `.<agent>.json.tmp`；目錄 0700、檔案 0600。 |
| C8 | `agent`、`project`、`id` 也會顯示，但名稱規則放得過 `sk-…`、`ghp_…`；「所有文字都遮罩」又跟「網址用 project」衝突。 | 金鑰當專案名會出現在泳道和網址（瀏覽器歷史、通道紀錄）。 | 長得像金鑰的名稱直接算格式錯誤，不要遮罩後再當網址用。（定案後改 `ok-project-key-shaped` 的預期。） |
| C9 | `check` 的「不回顯內容」沒涵蓋 key 名稱、檔名、例外訊息。 | 重複 key 的例外常帶 key 本身；ANSI 序列印到終端機。 | 只輸出固定錯誤代碼、欄位路徑（只含規格內欄位名和索引）。 |
| C10 | 上限 50 張，但清掉舊 `done` 只是 MAY。 | 做久的 agent 某天突然整檔失效。 | 寫入端改 SHOULD（例如只留最近 10 張 `done`），skill 照做。 |
| C11 低 | proposal 的遠端讀取要符合 §6 開檔規則，沒說怎麼做。 | 用 `cat` 讀遠端會跟著 symlink、卡在 FIFO。 | 遠端指令也要只讀一般檔、不跟 symlink、限制大小和檔數。 |
| C12 高 | §6「MUST NOT turn any value from the file into a URL」跟 proposal 2.3 用 `project` 組 `/p/<project>` 衝突。 | 照 SPEC 就不能做詳細頁；照 proposal 就違反規範，審查時沒有依據。 | SPEC 加例外：僅通過名稱規則且非金鑰形狀的 `project` 可組站內固定路徑。 |

## D. 防外洩檢查（4.2 節）

| # | 問題 | 怎麼利用或誤讀 | 建議 |
|---|---|---|---|
| D1 高 | 「掃描 diff」若是整段淨 diff。 | 某個 commit 加了金鑰、下一個刪掉，推上去歷史裡還在。 | 逐一掃每個要推的 commit（`git log -p`）。 |
| D2 高 | 只掃 diff。 | commit 訊息、tag、檔名、分支名裡的私人專案名照樣公開；圖片等二進位檔沒掃。 | 這些一起掃；新增的二進位檔列出來要人確認。 |
| D3 高 | 清單檔不在、或有空行時沒定義。 | 新機器沒有 `private-words.txt`，檢查「通過」。空行會比中所有內容。 | 找不到清單就擋下；忽略空行；不分大小寫。 |
| D4 高 | hook 只在有設定 `core.hooksPath` 的 clone 生效，`--no-verify` 可跳過；網頁編輯、網頁合併、雲端 agent 的分支都不經過它。 | repo 上已經有雲端工具建的分支。 | 加 CI 跑同一支 precheck（私人字詞部分只能本機跑），開 GitHub secret scanning 和 push protection。 |
| D5 中 | 信箱規則只認 `@users.noreply.github.com`。 | 網頁合併的提交者是 `noreply@github.com`，會被擋；已存在的兩個舊 commit 若算進範圍也永遠擋。大家改用 `--no-verify`。 | 允許 `noreply@github.com`（僅提交者）；範圍只算遠端還沒有的 commit。 |
| D6 中 | 規則會打到自己：文件裡的 `/Users/<名字>`、`sk-` 說明、測試用假金鑰；高熵掃描會打到 hash。 | 常常誤擋，檢查被關掉。 | 前綴後面要接足夠長度才算；允許清單寫明檔案和行。本批測試檔用 `\u` 跳脫避開前綴。 |
| D7 中 | repo 目前沒有 `.gitignore`；列的 `*.env` 不含 `.env.local`，也沒列 token、`private-words.txt`、`usage.json`。 | 誤 commit。 | M1 第一件事就建，用 `.env*`。 |

## E. §9.3 欄位對應（a2f969a，2026-12-11 對照官方文件）

欄位名稱本身四家都對。「官方明講」以外的部分已標明。

| # | 結果 | 依據 | 建議 |
|---|---|---|---|
| E1 高 | **OpenAI Responses 錯**：`cache_write` 填 0 不對。有 `input_tokens_details.cache_write_tokens`，`input_tokens` 同時包含快取讀和快取寫。照現表算，寫入量被記成一般 input。 | 指南範例：input 12000、cached 4000、write 7000，一般 input 是 `12000 - 4000 - 7000`。GPT-5.6 起寫入另計費率（1.25×，12 小時為 2.5×）。<https://developers.openai.com/api/docs/guides/prompt-caching> | `input` = `input_tokens` − `cached_tokens` − `cache_write_tokens`；`cache_write` = `input_tokens_details.cache_write_tokens`。缺欄位當 0，結果小於 0 視為錯誤。 |
| E2 高 | **OpenAI Chat Completions 很可能同樣錯**：有 `prompt_tokens_details.cache_write_tokens`。它是否含在 `prompt_tokens` 裡，文件沒有逐字明講（由 E1 推論）。參考頁的欄位說明是摘要取得，非逐字。 | <https://developers.openai.com/api/reference/resources/chat> | 比照 E1，實作前用一次真實回應確認。 |
| E3 高 | **Anthropic 漏算**：頂層欄位對、`input_tokens` 不含快取（表正確），但用了 compaction 或 advisor 時，頂層 `input_tokens`／`output_tokens` 不含 `usage.iterations` 裡 `compaction`、`advisor_message` 的量。advisor 還是另一個模型、另一個費率。 | <https://platform.claude.com/docs/en/agents-and-tools/tool-use/advisor-tool>、<https://platform.claude.com/docs/en/build-with-claude/compaction-threshold> | 有 `iterations` 時：加總各筆，不同 `model` 另寫一行（`req` 加後綴，否則會被去重丟掉）。 |
| E4 中 | **Gemini 漏欄位**：`toolUsePromptTokenCount` 沒對應。`totalTokenCount` = prompt + tool-use prompt + thoughts + candidates，可推知它不在 `promptTokenCount` 裡（文件沒逐字說）。 | <https://ai.google.dev/api/generate-content> | `input` = `promptTokenCount` − `cachedContentTokenCount` + `toolUsePromptTokenCount`。 |
| E5 正確 | Gemini `output` = candidates + thoughts；`promptTokenCount` 含 cached。 | 同上、<https://ai.google.dev/gemini-api/docs/thinking> | 不用改。 |
| E6 正確 | OpenAI Responses 的 `output_tokens` 含 reasoning。Chat 的 `completion_tokens` 文件沒逐字說，現表照用即可。 | <https://developers.openai.com/api/docs/guides/reasoning> | 不用改。 |
| E7 低 | 串流用量沒寫。Anthropic `message_delta` 的 usage 是累計值，逐筆加會重複；OpenAI Chat 要開 `stream_options.include_usage`，中斷時可能拿不到。 | <https://platform.claude.com/docs/en/build-with-claude/streaming>、<https://developers.openai.com/api/reference/resources/chat> | 9.3 補一句「每個回應只寫一次，用最後的累計值」。 |
| E8 低 | 單一 `cache_write` 分不出 Anthropic 5 分鐘／1 小時（1.25×／2×）；Gemini 文件預告 2027-01-12 起 Gemini 4 寫入收 1.25×，目前沒有對應欄位。只影響估價。 | <https://platform.claude.com/docs/en/build-with-claude/prompt-caching>、<https://ai.google.dev/gemini-api/docs/caching> | v0 接受誤差並寫明。 |

## F. §9 其他問題

| # | 問題 | 怎麼利用或誤讀 | 建議 |
|---|---|---|---|
| F1 高 | 每檔 4 MiB，沒說超過怎麼辦。一行約 200 byte，約 2 萬次回應就滿。 | 整檔拒絕的話，重度使用者的當月用量全部消失，配額顯示歸零。 | 寫入端滿了開新分檔，或提高上限；讀取端超過時要明顯顯示，不能顯示 0。 |
| F2 中 | 「只附加」不是原子的。 | 讀到寫一半的最後一行；兩個程序同時寫會交錯。 | 沒有換行結尾的最後一行先略過、不算錯；每行一次 `O_APPEND` 寫完。 |
| F3 中 | `req` 去重沒說範圍、保留哪一筆。合併行沒有單一 `req`。 | 先寫了串流中的部分值，最終值被丟掉；跨月重試被算兩次。 | 範圍定為同一 agent 全部月份；同 `req` 取最後一行；合併行不得帶 `req`。 |
| F4 中 | 每行驗證沒引用 §6 的嚴格規則，也沒限制單行長度、整數型別。 | 重複 key、NaN、`true` 當 1、`1.0`、4 MiB 的單行。非 UTF-8 的一行讓整檔解碼失敗。 | 逐行（以 bytes 切）解碼和嚴格解析；整數不含布林和浮點；單行上限 2 KiB；開檔規則同 §6。 |
| F5 中 | `model` 字元集放得過網址和金鑰形狀（`:`、`/`、`-`）。 | 模型名會上看板。 | 顯示前同樣遮罩；regex 整串比對。 |
| F6 中 | 「能讀 log 的 agent 就忽略它的 usage 檔」以 agent 名稱判斷。 | 同一個 agent 用 CLI 工作、自己的程式又呼叫 API，後者整批被默默丟掉。 | 改用 `req`／`message.id` 去重，或看板顯示「已忽略 N 行」。 |
| F7 低 | 檔名月份用本機時間，`ts` 帶任意時區。 | 月底的行落在別的月份。 | 統計一律以 `ts` 為準，檔名只用來挑檔。 |

## G. M1 實作對照（main c8d18cb）

用 `spec.load` 跑 `tests/fixtures/bad/` 的 69 個狀態檔：沒有任何 crash；除下列兩項外都符合預期。`usage/` 還沒有對應程式，沒跑。FIFO、symlink 等現場建立的情況、`precheck.sh` 本身，這次沒測。

| # | 問題 | 影響 | 建議 |
|---|---|---|---|
| G1 中 | `updated: 0001-01-01T00:00:00+08:00` 被接受。 | `spec.py` 本身沒事，但之後任何 `astimezone` 轉到 UTC 會丟 `OverflowError`（實測），一個檔就能讓看板整頁掛掉。 | `_time` 限制年份 2000–2999。 |
| G2 中 | 舊檔同時有 `tasks` 和 `waiting_user` 時只讀 `tasks`。 | `waiting_user` 裡待拍板的項目無聲消失。 | 兩種同時出現就算錯。 |
| G3 中 | `sources/files.py` 用 agent 名當 key，檔名不合規則的一律是 `?`（讀程式推論，沒實跑）。 | 多個壞檔只剩一個顯示。 | `?` 的項目不要合併。 |

## H. 實測 precheck 與 FIFO／symlink（main d199dde）

**precheck**：在暫時的 repo（假 HOME、假資料、本機 bare remote）實際 `git push`。被擋的輸出沒有回顯命中內容。

- 會擋：`/Users`、`/home` 路徑；`sk-`、`ghp_`、`github_pat_`、`AKIA`、PEM、`AIza`、Slack token、高熵字串；清單內字詞（不分大小寫）出現在內容、提交訊息、作者名稱、檔名、目錄名、二進位檔、附註 tag 訊息；加了又刪的中間 commit；只在合併 commit 加入的內容；非 noreply 的作者或提交者信箱。

| # | 放行的情況 | 建議 |
|---|---|---|
| H1 中 | 沒有 `private-words.txt` 時只印警告就放行（新機器上私人字詞完全沒檢查）。 | 找不到清單就擋下。 |
| H2 中 | 分支名、tag 名（附註和輕量）含清單字詞。 | 掃 stdin 裡的遠端 ref 名稱。 |
| H3 低 | JWT；純小寫 hex 密碼；短密碼；清單外的個人信箱；電話；UTF-16 檔裡的清單字詞。 | 加 JWT 和 email 樣式（email 排除 noreply 與 `example.*`）；其餘接受並寫明限制。 |

**FIFO／symlink**：`spec.load`、`FilesSource.collect`、`caimander check` 都立刻返回，沒有卡住或崩潰。涵蓋剛好上限、上限+1、1 GB、symlink（合格檔、`/dev/zero`、斷掉）、FIFO（無寫入端、寫入端開著、有資料）、目錄叫 `.json`、`chmod 000`、暫存檔略過。唯一問題是 G3，已實跑確認：`Bad Name.json` 和 `<b>.json` 只剩一筆 `?`。上限測的是程式目前的 64 KiB，SPEC 已改 128 KiB，待 m1-fix。

## I. M1.1 驗收（main dd4a4a4）

19 個測試全過（含全部狀態檔，`OVERRIDES` 已移除）；FIFO／symlink 重跑，沒有卡住或崩潰。A、G 節相關項目（128 KiB、看不見的字元、年份下限、舊版混合、無效檔名編號）通過。`precheck` 實際推送：分支名和 tag 名、JWT、非 noreply 的 email、`git＠github.com（SSH 位址）` 都擋；`example.com`／`.org` 含子網域、`users.noreply`、`noreply＠anthropic.com` 放行。`usage/` 仍沒有對應程式。

| # | 問題 | 建議 |
|---|---|---|
| I1 中 | 舊版混合檔用 title 對**所有** tasks 去重：`tasks` 裡有一張 `done` 的「甲」，`waiting_user` 的「甲」就被丟掉，待拍板項目消失。前 80 字相同的長標題也一樣。（實測） | 只跟 `status` 是 `waiting` 的任務去重。 |
| I2 低 | email 樣式會擋 `icon@2x.png` 這類檔名和引用（Retina 圖檔常見）。（實測） | 排除常見圖檔副檔名。 |
| I3 低 | U+2028、U+2029、U+061C 不在 SPEC 的禁用清單，title 仍可帶換行或方向字元。 | 下次改 SPEC 時加入。 |
