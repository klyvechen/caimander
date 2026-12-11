# caimander 方案評估 v0

狀態：提案，尚未動工。日期：2026-12-11。

caimander 是一套輔助工具，搭配多個 AI 開發工具一起用，不綁定任何特定工具。它分成兩部分：

1. **資料格式規範**（主體）：任何 AI 或人照著寫出進度檔，caimander 就讀得懂。
2. **開源軟體**：讀資料、顯示看板、統計 token。資料來源可以替換，herdr 只是其中一種接法。

另外附一份 skill 和簡介文件，把規範包裝成 AI 好用的形式。規範先定清楚，軟體和 skill 都照規範做。

---

## 1. 資料格式規範 v0（Caimander Status Format，簡稱 CSF）

### 1.1 檔案

- 一個 agent 一個檔：`<status 目錄>/<agent>.json`，編碼 UTF-8。
- 預設目錄是 `~/.caimander/status/`，可以在設定檔加其他目錄，舊的進度檔目錄直接列進去就好，不用搬檔。
- `<agent>` 只能用 `[a-z0-9][a-z0-9._-]{0,63}`，而且必須跟檔案內的 `agent` 欄位一致。
- 寫檔一律用原子寫入：先寫到同目錄的暫存檔，再 rename 過去，避免讀到寫一半的檔。
- 檔案上限 64 KiB。50 張卡都寫滿 title 和 desc 時，大約是 45 KiB。

### 1.2 欄位

```json
{
  "csf": 0,
  "agent": "example-pm",
  "project": "example",
  "updated": "2026-12-11T22:30:00+08:00",
  "state": "working",
  "tasks": [
    {"id": "login-page", "title": "登入頁改版", "status": "doing"},
    {"id": "pricing", "title": "定價要不要改", "status": "waiting"}
  ]
}
```

| 欄位 | 必填 | 型別與限制 | 說明 |
|---|---|---|---|
| `csf` | 是 | 整數 | 規範的主版本號，v0 就填 `0` |
| `agent` | 是 | 同檔名規則 | 寫這個檔的 agent |
| `project` | 是 | 同檔名規則 | 看板依這個欄位分泳道，多個 agent 可以屬於同一個專案 |
| `updated` | 是 | ISO 8601，**必須帶時區** | 最後更新時間；比現在晚超過 5 分鐘算錯，超過 2 小時沒更新標成「過期」 |
| `state` | 否 | `working`、`idle`、`blocked`、`done` | agent 自己回報的狀態；有外部來源（例如 herdr）時以外部來源為準 |
| `tasks` | 是 | 陣列，最多 50 個 | 可以是空陣列 |
| `tasks[].id` | 建議填 | 同檔名規則，同一個專案內唯一 | feature 或任務的代號；token 統計、去重、追蹤都靠它（見第 6 節） |
| `tasks[].title` | 是 | 1 到 80 字，不能含換行或控制字元 | 卡片收合時只顯示前 20 字，點開才看得到全文，所以要把重點寫在前面 |
| `tasks[].desc` | 否 | 最多 200 字；除了換行，不能有控制字元，讀取時換行一律當成空白 | 簡短描述：這件事是什麼、要使用者決定什麼。卡片收合時不顯示，點開才看得到；詳細頁會顯示 |
| `tasks[].status` | 是 | `todo`、`doing`、`waiting`、`done` | `waiting` 只用在**需要使用者拍板**的事 |

### 1.3 版本與擴充

- `csf` 是主版本號，只有不相容的改動才加 1。讀取端遇到不支援的主版本，就顯示「版本不支援」。
- 同一個主版本內，新增的欄位都是選填。讀取端略過看不懂的欄位，不能報錯。
- 自訂欄位一律加 `x-` 前綴，例如 `"x-eta": "12-15"`，這樣就不會撞到未來的標準欄位。看板不顯示 `x-` 欄位。
- `status` 和 `state` 是固定的列舉值，出現沒定義的值就算格式錯誤。這兩個欄位決定看板要不要提醒使用者，所以不能猜。
- 為了相容現行格式，沒有 `csf` 的檔案當成舊版讀：只有 `{updated, tasks[{title, status}]}`，或更早的 `{updated, done, doing, waiting_user}`，兩種都能讀。

### 1.4 多台機器

- 每台機器只寫自己的本機檔，不同步，也不共用。
- 機器的名稱由 caimander 的設定檔指定，不寫在進度檔裡。所以同一個進度檔搬到別台機器也能直接用。
- 看板上用 `(機器, agent)` 來識別一個 agent，所以兩台機器上的 agent 同名也不會衝突。
- 遠端機器 v1 用 SSH 只讀：指令的參數固定寫死、有逾時限制、讀取量有上限，跟本機用同一套嚴格驗證。之後如果需要，再加推送模式。

### 1.5 安全規則（規範的一部分，讀寫兩端都要遵守）

寫入端（AI 或使用者）：

- 不能寫入秘密：金鑰、token、密碼、私密連結、個人聯絡方式。
- title 只寫任務名稱，不貼對話內容、錯誤訊息原文或客戶資料。
- desc 只寫這件事是什麼、要你決定什麼，不貼對話原文、錯誤訊息或客戶資料。

讀取端（caimander）：

- 開檔時用 `O_NONBLOCK|O_NOFOLLOW`，只讀一般檔案，超過大小上限就拒絕。
- JSON 解析要嚴格，數字中的 NaN 和 Infinity、重複的 key、過深的巢狀結構都算錯。欄位驗證不過，就只顯示「格式錯誤」，**不顯示原文**。
- 所有要顯示的文字（包含 title 和 desc）都先經過遮罩，遮掉長得像 token 或金鑰的字串，再做 HTML 跳脫，最後截斷長度。看板頁面不放 script。頁面上唯一允許的連結是站內固定格式的連結（見 2.3 節），不會有從資料內容產生的網址。

規範的正式文件放在 `SPEC.md`，另外提供 JSON Schema（`schema/csf-0.json`）。

---

## 2. 軟體架構

### 2.1 技術選擇

- 用 Python 3.9 以上，**只用標準函式庫**，不加任何依賴。這樣好審查、好安裝，也不會有供應鏈風險。
- 設定檔是 `~/.config/caimander/config.json`。Python 3.9 沒有 tomllib，所以用 JSON。設定檔不進 repo，repo 只放 `config.example.json`。

### 2.2 模組

```
caimander/
  spec.py        讀取並驗證 CSF（唯一的解析器，CLI、看板、測試都共用它）
  sources/       資料來源（可替換）
    base.py      介面：collect() -> list[AgentSnapshot]
    files.py     本機 status 目錄
    ssh.py       遠端 status 目錄（只讀，參數固定）
    herdr.py     只提供 agent 狀態（working/idle/…）
  usage/         token 統計（第 6 節）
    claude.py, codex.py
  board.py       產生 HTML（純函式，方便測試）
  server.py      http.server：只收 GET、檢查 token、限流
  cli.py         caimander check <file> | serve | render | usage
```

- **AgentSnapshot**：機器、agent、專案、狀態、任務列表、更新時間、錯誤類型。只有 `spec.py` 會產生任務資料，其他來源只能補充 `state` 這類欄位。
- 合併規則：用 `(機器, agent)` 對齊，`state` 以外部來源為準，任務以進度檔為準。
- 新增一種工具，只要寫一個 source。不需要改看板，也不需要改規範。
- `caimander check <file>` 讓任何 AI 寫完檔後自己驗證。錯誤訊息只寫第幾個欄位錯、錯在哪，不回顯內容。

### 2.3 部署與保護

- 預設只監聽 `127.0.0.1`。要從外部看，由使用者自己接通道，例如 Tailscale Serve、Funnel 或 cloudflared。caimander 本身不處理 TLS，也不碰公網設定。
- 私密連結：`/b/<token>`。token 至少 256 bit，首次啟動時自動產生，存到 `~/.config/caimander/token`（權限 0600）。比對用 `hmac.compare_digest`。token 錯了一律回 404，同一個來源錯太多次就限流。要換 token，刪檔再重啟。
- 只收 GET，其他方法回 405。頁面上沒有表單和按鈕。
- 連結只有兩種，都是站內、固定格式的網址：總覽 `/b/<token>/`，以及專案詳細頁 `/b/<token>/p/<project>`（12-11 使用者需求）。
  - `<project>` 必須先通過 CSF 的名稱規則 `[a-z0-9][a-z0-9._-]{0,63}`，而且必須是這次讀到的專案之一，否則回 404。
  - 詳細頁跟總覽一樣檢查 token、限流，也帶同一組安全標頭。
  - 網址由程式組出來，不直接使用進度檔裡的任何字串。不會有外部連結，也不會有執行動作的連結。
  - token 本來就在網址列上，所以站內連結帶 token 不會增加外洩風險，`no-referrer` 也照舊。
- 專案詳細頁可以顯示專案資訊（12-12 使用者需求）：說明、GitHub 連結、qa、staging、live 網址。這些資料**只能寫在使用者自己的 config.json**，不讀進度檔，因為 agent 寫進進度檔的網址不可信。網址必須是 `https://`，而且通過嚴格的網址檢查（不能含帳密、空白或控制字元）。連結加上 `rel="noopener noreferrer"`，在新分頁開啟。總覽頁不放外部連結。
- 卡片可以點開看詳細內容（用 `<details>`）：完整標題（最多 80 字，同樣經過遮罩和跳脫）、任務 id、負責的 agent 和機器，以及這個 feature 近 7 天的 token。
- 圖表一律用 CSS 或內嵌 SVG 畫，不用 script，所以 CSP 不用放寬。
- 標頭：`Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'`、`Referrer-Policy: no-referrer`、`X-Robots-Tag: noindex`、`Cache-Control: no-store`。
- 也可以不開伺服器：`caimander render > board.html` 產生靜態檔，自己找地方放。
- 外部指令（herdr、ssh）一律用固定參數、5 秒逾時、結果快取 20 秒。指令失敗時，只有那一欄顯示「無法取得」，頁面不會壞。

### 2.4 跟現有私人原型的關係

現有的私人看板原型已經驗證過嚴格讀檔、token、遮罩這些做法，caimander 從頭重寫，沿用這些做法。原型的進度檔格式就是 1.3 節說的舊版格式，可以直接讀，不用遷移。原型的看板要不要退役、什麼時候退役，交給原型的負責人決定，caimander 這邊不碰。

---

## 3. Skill 與簡介文件

規範只有一份（`SPEC.md`），另外包裝成三種形式：

1. **`skills/caimander-status/SKILL.md`**（給 Claude Code 這類支援 skill 的工具）：
   - 時機：接到任務、狀態改變、需要使用者拍板、做完的時候，就更新進度檔。另外至少每小時更新一次。
   - 步驟：讀舊檔、改內容、原子寫入、跑 `caimander check`。
   - 附上規則清單：`waiting` 只用在需要使用者拍板的事、title 的重點寫在前 20 字、填 `id`、不放秘密。
   - 附上合格和不合格的範例各三個。
2. **`docs/agents-snippet.md`**：一段 20 行左右的說明，可以直接貼進 `AGENTS.md`、`CLAUDE.md`、`GEMINI.md` 或 Cursor rules，給不支援 skill 的工具用。
3. **`examples/`**：合格的範例檔，同時也是測試資料，確保文件和程式不會脫節。

驗收標準：拿這份 snippet 給 Claude、Codex、Gemini 各寫 3 個進度檔，全部通過 `caimander check`。

### 3.1 skill 要怎麼讓 agent 確實記得寫（12-11 使用者確認做成 skill）

skill 的做法是：agent 在產出的過程中順手寫進度檔，看板就有東西可以顯示。不過 skill 是 AI 判斷「跟現在的工作有關」才會載入，做到一半可能會忘記。所以搭配兩個保險：

- 在專案的 `CLAUDE.md` 或 `AGENTS.md` 加一行：「任務狀態改變時，依 caimander-status skill 更新進度檔。」這一行每次都會載入。
- skill 要求寫完一定要跑 `caimander check`。看板上超過 2 小時沒更新的檔會標成過期，所以漏寫一眼就看得到。

plugin 裡不放 hook 這類自動執行的程式。理由是對方能直接審查 skill 的內容，也比較願意安裝。

### 3.2 發佈與安裝（網址就是 GitHub repo）

| 對象 | 安裝方式 |
|---|---|
| Claude Code | repo 放 `.claude-plugin/marketplace.json`，讓 repo 本身就是 plugin 來源：`/plugin marketplace add klyvechen/caimander`，再 `/plugin install caimander@caimander` |
| 其他支援 SKILL.md 的工具 | 下載 Release 附件裡的 `caimander-status` 資料夾，放進該工具的 skills 目錄 |
| 任何 AI | 把 snippet 貼進 `AGENTS.md`、`GEMINI.md` 或規則檔，或直接跟 AI 說「照 SPEC.md（raw 網址）寫進度檔」 |
| 看板本身 | `pip install git+https://github.com/klyvechen/caimander`，再執行 `caimander serve`；穩定後再上 PyPI |

README 的「快速開始」寫成三步驟：裝 skill、跑 `caimander check`、開看板。每次發佈都打版本標籤，對方可以固定在某一版。這些都歸 M5，大約多 40k token。

---

## 4. 開源時的個資處理

### 4.1 已發現的問題（使用者已決定）

GitHub 上現有的兩個 commit（Initial commit、Add MIT License）是從網頁介面建立的，**作者信箱是個人信箱，不是 GitHub 匿名信箱**。repo 已經公開，所以這個信箱已經外流。

- **決定（12-11）：這兩個 commit 維持原樣，不改寫，也不強制推送。** 之後新的 commit 一律用匿名信箱，並由 pre-push 檢查把關。
- 建議同時開啟 GitHub 設定裡的「Keep my email addresses private」和「Block command line pushes that expose my email」。
- 補充：已經外流的資訊無法完全收回，因為 fork 和快取可能還留著。不過越早處理，留下的副本越少。

### 4.2 防止再犯

- `.gitignore`：設定檔、token、status 目錄、`*.env`、`.secret/`。
- **私人字詞清單放在 repo 外**：`~/.config/caimander/private-words.txt`，內容是個人信箱、主機名稱、私人專案名、家目錄路徑。這份清單本身就是個資，所以不能進 repo。
- `scripts/precheck.sh`，同時當作 pre-push hook（`git config core.hooksPath .githooks`）：
  1. 要推送的每個 commit，作者和提交者的信箱都必須是 `@users.noreply.github.com`。
  2. 掃描 diff，找私人字詞清單裡的字、`/Users/<名字>`、`/home/<名字>`，以及金鑰形狀的字串（高熵字串、`sk-`、`ghp_`、`-----BEGIN`）。
  3. 本機有 gitleaks 就再跑一次 gitleaks。現在本機沒有裝，所以不強制。
  4. 有任何一項命中就擋下推送，只印出檔名和行號，不印內容。
- 寫程式的規矩：預設值和範例都用虛構名稱，不寫進任何真實的專案名、機器名或 agent 名。

---

## 5. 第一版範圍與分工

### 5.1 v1 包含

- `SPEC.md`、JSON Schema、範例檔
- `spec.py` 和 `caimander check`
- 三個 source：files、ssh、herdr
- 看板（server 和 render 兩種模式）：專案直欄加分頁、`waiting` 卡片最醒目、過期提示、卡片可以點開看詳細、專案詳細頁（M3）
- 詳細頁的每日 token 長條圖和 feature 乘 agent 的表（M4）
- token 統計 v1（第 6 節）：Claude Code 和 Codex，依 agent 和 feature 加總，以表格顯示在看板頁
- skill、agents-snippet、README
- precheck 和 pre-push hook
- 測試：格式的正反例、惡意檔案（大檔、FIFO、symlink、深層巢狀）、token 和標頭、遮罩、jsonl 原文不外流

### 5.2 v1 不做

寫入動作（看板上不能改任何東西）、推送與 HTTP 收件 API、多使用者與帳號、資料庫、JavaScript 圖表、Gemini、opencode 和其他工具的 token 接法、通知推播。

### 5.3 分工與估算（token 是每人整段工作的總用量，含讀程式和重試）

| 階段 | 負責 | 內容 | 估算 |
|---|---|---|---|
| M0 規範 | pm | SPEC.md、schema、範例 | 80k |
| M0 審查 | qa | 用規範找漏洞，提出反例 | 60k |
| M1 核心 | dev | spec.py、CLI check、files source、precheck | 200k |
| M2 設計 | uiux | 用 impeccable 做看板與 token 表的設計 | 300k（Opus） |
| M3 看板 | dev | board.py、server.py、ssh、herdr | 250k |
| M4 token | dev | usage/claude.py、usage/codex.py、對應規則 | 200k |
| M5 文件 | pm | skill、snippet、README | 80k |
| M6 驗收 | qa | 安全測試、跨 AI 驗收（第 3 節） | 200k |
| 全程 | pm | 協調、審 PR、回報 | 100k |

合計約 **1.5M token**：dev 650k（Sonnet）、uiux 300k（Opus）、qa 260k（Sonnet）、pm 260k。

順序：M0 先做完。M1 和 M2 平行進行。M3 和 M4 都要等 M1 完成，兩者之間可以平行。M5 可以在 M1 之後隨時開始。M6 最後做。

---

## 6. Token 統計：每個 agent 在每個 feature 上用掉多少

### 6.1 資料從哪裡來

| 工具 | 來源 | 可用欄位 | 可行性 |
|---|---|---|---|
| Claude Code | `~/.claude*/projects/*/*.jsonl`（包含 `*/subagents/*.jsonl`） | `message.usage`：input、output、cache_creation、cache_read；另有 `message.model`、`timestamp`、`sessionId`、`cwd`、`gitBranch`、`isSidechain`；agent 名稱在 `agent-name`／`custom-title` 那幾行 | 可行，v1 做 |
| Codex CLI | `~/.codex/sessions/**/*.jsonl` | `event_msg` 中 `type=token_count` 的 `info.last_token_usage`（input、cached、output、reasoning）；`session_meta` 有 `cwd`、`git` | 可行，v1 做 |
| Gemini CLI、opencode 等 | 各自的本機紀錄或 telemetry | 待查 | v2 再評估，每種工具寫一個 usage source |

注意事項：

- Claude Code 的同一則回覆，在 jsonl 裡可能會出現好幾行，所以要用 `message.id` 去重，否則會重複計算。
- Codex 的 `total_token_usage` 是累計值，要用 `last_token_usage` 加總，或拿相鄰兩筆的累計值相減。
- 現有的本機 token 統計工具已經示範過讀增量的做法：記住每個檔讀到哪個位置，之後只讀新增的部分。另外也示範了怎麼取得 agent 名稱、怎麼依模型換算價格。caimander 會參考這些做法，但重新實作。

### 6.2 只讀數字的做法（硬性規定）

jsonl 裡有對話內容和個資，所以要這樣處理：

- 讀取時逐行處理。**先判斷這一行是不是需要的類型**，例如 `"type":"assistant"`、`token_count` 這類事件，不是就跳過，不做完整解析。
- 需要的行解析後，只取白名單欄位：數字、模型名、時間、sessionId、cwd、gitBranch、agent 名稱。其他欄位一律丟掉，連記憶體中的暫存資料都不保留。
- cwd 只用來比對專案，不會顯示出來，也不會存下來。gitBranch 要先通過分支名的格式檢查，才能拿來用。
- 統計結果只存加總後的數字：`(日期, 機器, agent, 專案, feature, 模型) → 四種 token 數`，存在 `~/.cache/caimander/usage.json`，不進 repo。
- 測試用的 jsonl 全部用人工合成，內容是假的。測試要包含一項：在合成檔裡埋一段明顯的字串，確認看板和快取裡都找不到這段字串。

### 6.3 怎麼對應到 feature

| 做法 | 優點 | 缺點 |
|---|---|---|
| A. 進度檔的 task 帶 `id` | 跟看板一致，所有工具都能用 | 只知道有哪些 feature，不知道某一則訊息屬於哪個 feature，還要搭配時間區段才能歸屬 |
| B. git 分支名 | Claude Code 每則訊息都帶 `gitBranch`，Codex 的 session 帶 git 資訊，最準確，而且不用另外回報 | 要求一個 feature 對一個分支；在 main 上直接做的 PM 這類角色會歸不到 feature |
| C. 時間區段 | 不用任何設定 | 同時做好幾件事就會分錯；不準 |
| D. agent 自己回報 | 最有彈性 | AI 會忘記回報或回報錯誤，不能當成主要來源 |

**建議：分支為主，task id 為輔，最後才用時間區段。** 依序比對：

1. 分支名裡含有某個 task `id`，例如 `feat/login-page` 對到 `id: login-page`，就歸到那個 feature。
2. 分支是 main 或對不到任何 feature 時，看那段時間內這個 agent 的進度檔，**正好只有一張 `doing` 卡**，就歸給那張卡。進度檔每次更新都會留下時間點，caimander 會記錄每次 `doing` 卡的變化。
3. 前兩步都對不到，就歸到「未分類」。看板會顯示未分類的比例，讓使用者知道統計有多準。

D 不另外做機制，因為 agent 在進度檔裡把 task 標成 `doing`，就等於在回報自己正在做哪個 feature。只需要在 skill 裡要求「同一時間只標一張 `doing`」、「開分支時用 task id 命名」，第 1 步和第 2 步的準確率就會提高。

### 6.4 看板上的呈現

- 總覽頁每個專案顯示一張表：列是 feature，欄是 agent，格子是 token 數。估計花費怎麼顯示，留到 M4 決定。
- 專案詳細頁另外有每日 token 長條圖。資料來自 usage.json 依日期的加總，6.2 節的資料格式已經有日期欄位。
- 只顯示數字、feature 標題、agent 名稱，不顯示任何對話文字或路徑。
- 價格表放在設定檔，不寫死在程式裡；只用來比較，不代表實際帳單。

### 6.5 token 配額與成本控制（12-11 使用者需求）

- **頁首**：顯示「上週 token 總量」，並跟前一週比較（例如 +12%）。另外顯示「本週到目前為止」的量。
- **每個專案的配額**：寫在使用者的 `config.json`，不寫在進度檔。這樣 agent 改不了自己的配額。
  ```json
  "budgets": {"acme-web": {"weekly_tokens": 20000000}}
  ```
- **週的定義**：本機時間週一 00:00 開始，到下週一 00:00 為止。
- **計入配額的 token**：input、output、寫入快取三種都算。讀取快取不算，因為它量大但便宜，算進去會讓數字失真；不過會另外顯示讀取快取的量，給使用者參考。
- **看板呈現**：每個專案欄的頂端放一條「本週已用 / 配額」的進度條，顏色依用量變化：
  - 80% 以下：一般色
  - 80% 到 100%：琥珀色
  - 超過 100%：跟等待卡同樣醒目，頁首另外計數「超出配額 N」
  - 沒設配額的專案只顯示用量，不畫進度條。
- **只提醒，不阻擋**：caimander 是唯讀的，不會停掉 agent。之後可以考慮讓 skill 在寫進度檔時，先讀自己專案剩下多少配額，超過時把「要不要追加配額」寫成一張 `waiting` 卡。這不在 v1 範圍內。
- **歸屬**：專案頁首和配額條放 M3，數字由 M4 的 usage 模組提供。大約多 60k token（dev 40k、uiux 20k）。

---

## 7. 需要使用者拍板的事

目前沒有待決事項。最早兩個 commit 的處理方式已經決定（見 4.1）。其他事項都照本文件的建議執行，除非使用者另有指示。


## 8. 跟專案負責人溝通（12-12 使用者決定，M9）

- 每個專案看板的溝通對象是該專案的負責人（PM），不是直接對每個 agent。負責人再把指示轉給底下的 agent。
- caimander 看板**維持唯讀**，不在看板上送出任何訊息。送出交給外部的傳話工具，例如 Relay；這類工具自己負責驗證（PIN、確認）和送達。
- 設定只寫在使用者的 config.json：
  - `projects.<p>.owner`：負責人的 agent 名稱，必須符合名稱規則。
  - `reply_url`：一個 `https://` 網址樣板，只能用 `{project}`、`{owner}`、`{task}` 三個參數，參數值要先通過名稱規則，再做網址編碼。
- 看板呈現：
  - 每個專案欄和詳細頁有一個「跟負責人溝通」的連結。
  - 「等你確認」卡片有「回覆」連結，帶上任務 id。
  - 沒有設定 `reply_url` 時，不顯示這些連結，維持現在「到 agent @ 機器 回覆」的文字說明。
- 連結規則跟專案連結一樣：只來自設定檔、只收 https、`rel="noopener noreferrer"`、新分頁開啟。
- Relay 那邊需要一個能帶入專案和任務的撰寫頁。Relay 不屬於 caimander，要經過 ceo 處理。
