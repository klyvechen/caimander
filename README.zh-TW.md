# caimander

[English](README.md)

caimander 是一個唯讀看板，讓你同時指揮好幾個專案、好幾台機器上的 AI agent：每個 agent 在做什麼、哪些事在等你拍板、token 花在哪裡，一眼就看得到。

caimander 包含兩個部分：

1. **一份格式**（[SPEC.md](SPEC.md)，CSF v0）：一個小小的 JSON 進度檔，任何 AI agent 或人都能寫。正式規範以英文版為準，另有[中文說明](docs/SPEC.zh-TW.md)。
2. **一套工具**：讀取這些進度檔，加上從工具記錄檔讀到的 token 數字，顯示成看板。需要 Python 3.9 以上，只用標準函式庫，不需要安裝其他套件。

它不綁定任何一種 AI 工具，只要能寫檔案，就能回報給它。

## 快速開始

**1. 教 agent 寫進度檔。** 三種方式擇一：

- **Claude Code**：把 skill 當成 plugin 安裝。
  ```
  /plugin marketplace add klyvechen/caimander
  /plugin install caimander@caimander
  ```
  然後在專案的 `CLAUDE.md` 加一行，避免 agent 做到一半忘記：
  `When a task's status changes, update the caimander status file (caimander-status skill).`
- **Codex、Gemini CLI、Cursor 等其他工具**：把 [docs/agents-snippet.md](docs/agents-snippet.md) 裡的段落貼進 `AGENTS.md`、`GEMINI.md` 或規則檔。
- **任何 AI**：直接跟它說「照 https://raw.githubusercontent.com/klyvechen/caimander/main/SPEC.md 把進度寫到 `~/.caimander/status/<agent>.json`」。

**2. 安裝並檢查。**

```
pipx install git+https://github.com/klyvechen/caimander     # 建議用 pipx（brew install pipx）
caimander check ~/.caimander/status/<agent>.json
```

不用 pipx 的話：`python3 -m pip install --user git+https://github.com/klyvechen/caimander`。裝完如果找不到 `caimander` 指令，先執行 `python3 -m site --user-base`，再把它印出的路徑底下的 `bin` 資料夾加進 `PATH`。

**3. 打開看板。**

```
caimander serve            # http://127.0.0.1:8787/b/<token>/
```

第一次啟動時，會在 `~/.config/caimander/token`（權限 0600）產生私密連結用的 token。要換連結，就刪掉這個檔再重啟。想從其他裝置看，請自己在前面接通道，例如 Tailscale Serve；caimander 本身只聽 127.0.0.1。也可以用 `caimander render > board.html` 產生靜態頁。

如果只在執行看板的這台機器上看，可以設 `"local_no_token": true`，直接開 `http://127.0.0.1:8787/`。

> **警告：** 只要有通道或反向代理（Tailscale、cloudflared、ssh port forwarding、nginx 等）接到這個 port，就不要開 `local_no_token`。通道轉進來的請求也是從本機來的，看板可能不用任何 token 就被別人看到。這台機器上的其他使用者和程式也都讀得到。

### 用手機透過 Tailscale 看

想在手機上不用 token 開看板，可以在前面放 Tailscale Serve，並把自己的 Tailscale 登入名稱寫進 `tailnet_logins`：

```
tailscale serve --bg --https=9791 http://127.0.0.1:8791
```

```json
{"tailnet_logins": ["demo@example.com"]}
```

Serve 會加上 `Tailscale-User-Login` 標頭，內容是真正在連線的帳號。只有下列條件全部成立，caimander 才會放行不帶 `/b/<token>` 的路徑：`tailnet_logins` 不是空的、請求來自本機、`Tailscale-User-Login` 剛好只有一個而且完全等於其中一個登入名稱、沒有 `Tailscale-Funnel-Request` 標頭、`Host` 剛好只有一個而且格式是 `<名稱>.ts.net` 或 `<名稱>.ts.net:<port>`。其他一律回 404；同一個來源連續失敗超過 20 次後，會改回 429。帶 token 的連結照舊。

**不要用 Funnel。** Funnel 只能開在 443、8443、10000 這幾個 port，所以 9791 上的看板不可能被這樣公開。就算有人對它開了 Funnel，經過 Funnel 的請求沒有登入標頭（偽造的也會被 Serve 拿掉），一樣進不來。

剩下的風險：這台機器上的其他程式或其他 OS 帳號，可以直接連 `127.0.0.1` 自己送出這些標頭。同一個帳號的程式本來就讀得到 token 檔，所以只有在多人共用的機器上才有差別。

## 開始前要知道的事

1. **連結就是密碼。** 拿到 `/b/<token>/` 的人都看得到看板，包括任務標題、描述和 token 用量。不要貼進聊天室或工單。外流的話，刪掉 `~/.config/caimander/token` 再重啟。
2. **看板只顯示 agent 寫的內容。** agent 忘了寫，看板就會不準，但不會壞掉。超過 2 小時沒更新的進度檔會標成「過期」。每個專案都要在 `CLAUDE.md` 或 `AGENTS.md` 加上快速開始第 1 步那一行。
3. **「等你確認」只留給你。** 請 agent 只在真的需要你決定時才用 `waiting`，不然它就不醒目了。
4. **名稱一律小寫。** `agent`、`project` 和任務 `id` 只能用 `a-z 0-9 . _ -`。有大寫或中文，整個進度檔都會失效；`caimander check` 會告訴你是哪個欄位。
5. **時間要帶時區，而且要從時鐘取得。** 用猜的時間如果比現在晚 5 分鐘以上，整個檔會失效。
6. **token 數字要先掃描一次。** 第一次啟動會讀三週的記錄檔，需要幾十秒。要讓用量算到正確的專案，`projects.paths` 要列出專案的資料夾；要算到正確的任務，分支名要用任務 id 命名。分支名對不到的，可以改用 commit 對（見下）；還是對不到的會顯示成「未分類」。
7. **配額只提醒，不阻擋。** caimander 不會停掉任何 agent。
8. **截圖預設關閉。** 圖片沒辦法像文字一樣遮罩，確定 agent 不會把機密截進去，再打開。
9. **其他機器要能免密碼 ssh 登入**，而且非互動模式的 `PATH` 裡要找得到 `python3`（要讀 token 的話，還要有 `caimander`），見下方說明。
10. **埠被佔用了？** 改用 `caimander serve --port 8791`。

## 設定

設定檔在 `~/.config/caimander/config.json`，可以不寫，而且永遠不要放進 repo。範例見 [config.example.json](config.example.json)：

| 欄位 | 用途 |
|---|---|
| `lang` | `"en"`（預設）或 `"zh-Hant"`：看板的語言。 |
| `status_required` | agent 名稱樣式（`a-z 0-9 . _ -` 加上 `*` 和 `?`），預設 `["*-pm", "ceo"]`。只有符合樣式的 agent 在執行中（herdr）卻沒有進度檔時，才會列進「需要留意」。設成 `[]` 就完全不警告。其他 agent 的 herdr 狀態照常顯示。 |
| `local_no_token` | `true`：在本機開看板不用 token，直接開 `/`（預設關閉）。只接受來自本機、而且網址是 `127.0.0.1`、`localhost` 或 `[::1]` 加上正確 port 的請求。**前面接了通道或代理就絕對不要開**（見上方警告）。 |
| `tailnet_logins` | 最多 8 個 Tailscale 登入名稱（通常是 email；1 到 254 個可見 ASCII 字元，不含空白），預設 `[]`。經 Tailscale Serve 進來、帳號在這份名單裡的請求不用 token。見「用手機透過 Tailscale 看」。 |
| `skills` | 專案頁每張卡片列出用過哪些 skill 和次數（近 7 天，只算這台機器上的 Claude Code）：`"all"`（預設）、`"none"`，或要顯示的名稱陣列，例如 `["commit", "plugin:review"]`。只記次數：caimander 只從 `Skill` 工具呼叫或使用者打的 `/名稱` 讀出 skill 名稱（`/clear` 這類工具本身的指令不算），那一行的其他內容都不讀。對到卡片的方式和 token 相同（見 SPEC 7.1）。 |
| `projects.<name>.owner` | 這個專案的溝通對象，通常是它的 PM。 |
| `reply_url` | 外部傳話工具（例如 Relay）的 `https://` 網址樣板，用在「跟負責人溝通」和「回覆」連結。`{project}`、`{owner}`、`{task}` 只能當完整的查詢值，例如 `https://relay.example.com/c/w/<compose-token>?project={project}&owner={owner}&task={task}`。專案有設 owner 才會顯示，`caimander render` 產生的檔案裡不會有。看板本身不送出任何東西。 |
| `machine` | 這台機器在看板上的名稱。 |
| `status_dirs` | 除了 `~/.caimander/status/` 之外，還要讀的進度檔目錄。 |
| `remotes` | 用 ssh 讀取進度檔的其他機器（只讀，遠端要有 `python3`）。每台遠端可另外設 `herdr_bin`、`caimander_bin`：要在那台機器上執行的程式（預設 `herdr`、`caimander`），見「其他機器」。 |
| `herdr` | 從 herdr 讀 agent 狀態（工作中、閒置、卡住）。 |
| `projects` | `{"<project>": {"paths": [...], "description": "...", "links": {"github": "https://...", "qa": "https://...", "staging": "https://...", "live": "https://..."}}}`。`paths` 底下的工具工作階段，token 會算給這個專案。`description` 和 `links` 顯示在專案詳細頁；連結必須是 `https://`，而且只能寫在這個設定檔，進度檔永遠不能設定連結。 |
| `agents` | `{"<agent>": {"project": "<project>"}}`：記錄檔看不出專案資料夾的 agent，指定它屬於哪個專案。 |
| `images` | `{"enabled": true, "max_kb": 500}`：顯示任務截圖，預設關閉。`max_kb` 是每張圖的上限，預設 500，最多 10240（10 MB）。截圖沒辦法像文字一樣遮罩，確定 agent 不會把機密截進去，再打開。 |
| `budgets` | `{"<project>": {"weekly_tokens": N}}`：每週 token 配額。input、output、寫入快取都算；讀取快取會顯示，但不算進配額。每週從本機時間週一 00:00 開始。 |

| `guard` | `{"enabled": false, "warn": 80, "block_prompt": 100, "block_tool": 110, "max_age": 600, "exempt": []}`：用量守門（見下方「用量守門」）。預設關閉。百分比是相對於卡片或專案的額度；`max_age` 單位是秒；`exempt` 列出永遠不擋的 agent。 |
| `routing` | `[{"prefix": "fix-", "ai": "claude-haiku-5-5", "budget": 200000}]`：id 以 `prefix` 開頭的卡片，預設建議用哪個 AI 和多少 token 額度。第一筆符合的生效；卡片自己寫的 `ai`、`budget` 優先。 |

token 用量從這台機器上 Claude Code 和 Codex 的記錄檔讀取（只讀數字），加上用量紀錄檔（SPEC.md 第 9 節）。其他機器的 token，只有在 remotes 設了 `"usage": true` 才會計算（見下方）。

### 其他機器

```json
"remotes": [{"machine": "build-box", "host": "build-box", "usage": true}]
```

`host` 就是你在 `ssh` 後面會打的名稱，必須能免密碼登入。讀進度檔時，遠端只需要有 `python3`。

`"usage": true` 會一起計算那台機器的 token。遠端需要先安裝 caimander（`pip install git+https://github.com/klyvechen/caimander`）：你的看板會執行 `ssh <host> caimander usage --json`，只取回加總數字，不包含路徑、分支名或訊息代號。那台機器的 `projects` 和 `agents` 對應，要寫在**它自己的** `config.json`。數字每 5 分鐘在背景更新一次，讀不到或資料太舊時，看板上會註明。

ssh 是用非互動模式的 shell 執行指令，這種 shell 的 `PATH` 常常沒有 pip（或 herdr）安裝程式的目錄。**最簡單的做法是在設定檔寫完整路徑，不必改遠端的 shell 設定檔：**

```json
"remotes": [{"machine": "build-box", "host": "build-box", "usage": true, "herdr": true,
             "caimander_bin": "~/.local/bin/caimander", "herdr_bin": "/opt/homebrew/bin/herdr"}]
```

值必須是絕對路徑（`/...`）或以 `~/`（那台機器的家目錄）開頭，只能用 `a-z A-Z 0-9 . _ / -`，不能有 `..`；其他寫法一律是設定錯誤，因為這個值會被放進 ssh 在遠端執行的指令。要找路徑，在那台機器的一般終端機執行 `command -v caimander`（或 `python3 -m site --user-base`，再看底下的 `bin/`）。

不想設路徑的話，就讓 `ssh <host> command -v caimander` 印得出東西：把目錄加進 `~/.zshenv`（zsh）的 `PATH`，或加在 `~/.bashrc`（bash）的開頭附近、任何「非互動就 return」那一行之前；或者把程式連結到已經在 `PATH` 裡的目錄，例如 `/usr/local/bin`。

### 用 commit 對 token

分支名和 `doing` 任務都對不到的 token，caimander 會去讀專案 `paths` 本身（或底下一層）的 git repo。請每個 commit 訊息的第一行以任務 id 開頭，最後加上 `Agent: <agent 名稱>`：

```
[login-page] Add the form

Agent: demo-dev
```

某個 agent 在「前一個 commit 到這一個 commit」之間用掉的 token，會算給這一個 commit 的 `login-page`，前提是那些 token 比這個 commit 早不到 24 小時（再早的寧可維持「未分類」，不要算錯）。caimander 只讀 commit 的時間、`[id]` 和 `Agent` trailer，不讀 diff，其他內容一概不保存。同一個 repo 的多個 worktree 只讀一次。其他機器上的 agent，由那台機器用它自己的 `projects.paths` 計算。

## 用量守門

守門會提醒、也會擋下已經用完專案（或卡片）token 額度的 agent。**它是防手滑的提醒，不是能擋住故意繞過的 agent 的鎖：**agent 和守門是同一個作業系統使用者，原則上改得到同樣的檔案。請用它管住守規矩的 agent，平常的權限規則照常保留。

hook 只有在「無法檢查一個已知受管的 session」（輸入讀不了）時才回 exit code 2；很大的輸入照該 session 的額度判斷，和其他輸入一樣。進度檔消失、壞掉或改名的 agent，7 天內仍受它最後已知的專案限制；新納管的 agent 看板會標一天（在設定檔的 `agents` 寫上它就算確認）。開發 caimander 本身時：Bash 裡完整寫出 `caimander guard allow`、`install`、`uninstall`，或讀寫上面那三個檔（`caimander` 目錄下的 `guard-limits.json`、`guard-override.json`、`config.json`），也會被擋；請改用 Read／Edit 工具，或請使用者執行。用 `guard allow` 加的額度只在加入的那一週有效（額度本來就是每週算）：週一 00:00（本地時間）起失效，還需要就再執行一次。守門資料停止更新時，守門一律放行；看板最上方的提示條會寫「守門資料停了」，`caimander serve` 也會為每一段停擺送一則 macOS 通知（只有固定的一句話和分鐘數；其他系統目前沒有通知）。要手動解除，刪掉限額檔（`~/.cache/caimander/guard-limits.json`），下次掃描會依現有的進度檔重新寫出。卡片的額度來自它的 `budget` 欄位（SPEC 第 3 節）或 `routing`；專案的額度來自 `budgets`。用到 80% 提醒使用者，100% 擋新的指令，之後每次工具呼叫照樣放行、但附上「請收尾：存檔、commit、更新進度」給模型看，110% 連工具呼叫也擋。守門只會回「放行」（什麼都不說）、「提醒」或「拒絕」，永遠不會蓋過別的 hook 的拒絕。有進度檔的 agent 一律受專案額度限制；卡片額度只在剛好一張 `doing` 卡片時才算。**真正的上限是專案額度。**能擋下 agent 的只有專案額度和卡片的 `routing` 額度。卡片自己寫的 `budget` 是被限制的 agent 自己寫的，所以標示「agent 自訂」，只提醒、不擋，而且換一張新卡就從零算。沒有進度檔的 session（你自己的對話）和列在 `guard.exempt` 的 agent 不會被擋。

三行裝好（Claude Code；加 `--apply` 之前不會改任何東西）：

```
caimander guard install claude            # 先看會改哪個檔，以 diff 顯示
caimander guard install claude --apply    # 先在同一個目錄備份原檔，再加上 hook
caimander guard status                    # 裝好了嗎？有沒有和其他 hook 並列？資料幾分鐘前更新？
```

接著在 `config.json` 設 `"guard": {"enabled": true}`，每次掃描就會寫出 `~/.cache/caimander/guard-limits.json`；請讓 `caimander serve` 保持執行，它會每隔幾秒更新一次。安裝只會在你其他的 hook 旁邊加兩筆（不刪除、不改順序），重跑也不會重複加。`caimander guard uninstall claude [--apply]` 只移除執行 `caimander guard claude` 的那幾筆。設定檔如果不是預期結構的 JSON，就完全不動它。`status`、`install`、`uninstall`、`allow` 加上 `--json` 會輸出機器可讀的結果。

hook 只讀限額檔（幾毫秒；連同 Python 啟動約 30 毫秒）。檔案不存在、讀不了，或比 `max_age`（10 分鐘）舊，就一律放行，看板會顯示「守門資料過舊」。

要讓某張卡多一點空間，由使用者自己在終端機執行（在額度之上加 token；也可以用專案名稱）：

```
caimander guard allow <專案>/<卡片> --tokens 50000
```

或到設定檔調高 `budget`、`budgets`。`install`、`uninstall`、`allow` 會檢查有沒有終端機，沒有就拒絕；agent 的工具呼叫如果在 command 或檔案路徑裡執行它們，或碰到限額檔、放行檔、設定檔，守門會擋下。這兩道都只是減速，不是鎖：執行時才拼出來的指令擋不住，同一個使用者也能假造終端機。檔案權限是 0600。每次掃描還會在帳本（`state.db`）留一份本週用量的副本，兩邊取較高的，所以刪掉限額檔或一部分記錄檔，不會讓守門看到的用量變低；限額檔不見、帳本還記得時，看板會顯示「守門記憶被清掉了」。這只是替同一個使用者加高門檻。守門擋下時只說卡片、百分比和「請告訴使用者」。

## 安全

- 看板是唯讀的：只收 GET，沒有 script，也沒有表單。外部連結只出現在專案詳細頁，而且只來自你自己的設定檔。
- 進度檔採嚴格讀取（大小上限、不跟隨 symlink、嚴格 JSON）；壞掉的檔只顯示錯誤種類，不顯示內容。
- token 只從工具記錄檔讀數字；對話內容永遠不會出現在看板或快取裡。
- 永遠不要把機密或個資寫進進度檔。見 [SPEC.md](SPEC.md) 第 6 節。

## 授權

MIT
