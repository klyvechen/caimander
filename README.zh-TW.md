# caimander

[English](README.md)

caimander 是一個看板，讓你同時指揮好幾個專案、好幾台機器上的 AI agent：每個 agent 在做什麼、哪些事在等你拍板、token 花在哪裡，一眼就看得到。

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

總覽上方可選「專案」、「清單」或「逐題」。「專案」把待回覆最多的專案排在前面。「清單」合併所有專案，等最久的問題排在最前面，可按「選擇」、「填寫」或「終端機」篩選。「逐題」先列出能在看板回答的問題。按「略過」會保留問題，重新整理就從第一題開始。等待時間從看板第一次看到問題時起算，沒有紀錄就顯示「未知」。

網址加上 `?view=list` 就能把清單存成書籤。點檢視連結時，看板會用一個 cookie 記住這個瀏覽器的選擇。這個 cookie 不授予任何權限。尚未選過的瀏覽器會用設定檔中的 `board_view`，可填 `"projects"`（預設）、`"list"` 或 `"one"`。匯出靜態頁也可指定檢視，例如 `caimander render --view list`。靜態頁保留所有卡片，不提供回答表單。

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

**回答卡片只能在這台機器上做。** 有問題的 waiting 卡（SPEC 3.1）只對這台機器上的讀者（`127.0.0.1` 或 `localhost`）顯示按鈕和輸入框。手機經 Serve 看到的是卡片和一行說明，答案要回到這台機器上送出。只要請求帶有 `X-Forwarded-For`、`X-Forwarded-Host`、`X-Forwarded-Proto`、`Forwarded`、`X-Real-IP`、`Via`、`CF-Connecting-IP` 或任何 `Tailscale-*` 標頭，不管 `Host` 寫什麼，都不當成本機（否則 tailnet 上的人可以自己寫 `Host: 127.0.0.1:<port>`）。**請從 tailnet 的另一台裝置實測一次：**開了 `local_no_token` 且登入名稱不在 `tailnet_logins` 時，`curl -i -H 'Host: 127.0.0.1:8791' https://<你的 serve 位址>/` 必須被拒（404）；`curl -i -X POST -H 'Host: 127.0.0.1:8791' -H 'Origin: http://127.0.0.1:8791' -H 'Content-Type: application/x-www-form-urlencoded' -d 't=x' https://<你的 serve 位址>/b/<token>/answer` 也必須被拒（403）。**看板分辨不出來的一種情況：**不加上面任何標頭、又把 `Host` 改成看板自己位址的代理（nginx 預設就是這樣），看起來跟本機讀者一模一樣，拿到 token 連結的人就能用瀏覽器以外的工具作答。所以看板前面不要放這種代理；Tailscale Serve 和上面說的通道都會送出標頭。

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
| `lang` | `"en"`（預設）、`"zh-Hant"` 或 `"zh-Hans"`：看板和訊息的語言。沒有設定檔時，指令依 `LANG`：`zh_CN`、`zh_SG`、含 `Hans` 的用簡體（以前所有 `zh` 都是繁體），其他 `zh` 用繁體。agent 寫在卡片上的內容一律不轉換。 |
| `status_required` | agent 名稱樣式（`a-z 0-9 . _ -` 加上 `*` 和 `?`），預設 `["*-pm", "ceo"]`。只有符合樣式的 agent 在執行中（herdr）卻沒有進度檔時，才會列進「需要留意」。設成 `[]` 就完全不警告。其他 agent 的 herdr 狀態照常顯示。 |
| `local_no_token` | `true`：在本機開看板不用 token，直接開 `/`（預設關閉）。只接受來自本機、而且網址是 `127.0.0.1`、`localhost` 或 `[::1]` 加上正確 port 的請求。**前面接了通道或代理就絕對不要開**（見上方警告）。 |
| `tailnet_logins` | 最多 8 個 Tailscale 登入名稱（通常是 email；1 到 254 個可見 ASCII 字元，不含空白），預設 `[]`。經 Tailscale Serve 進來、帳號在這份名單裡的請求不用 token。見「用手機透過 Tailscale 看」。 |
| `skills` | 專案頁每張卡片列出用過哪些 skill 和次數（近 7 天，只算這台機器上的 Claude Code）：`"all"`（預設）、`"none"`，或要顯示的名稱陣列，例如 `["commit", "plugin:review"]`。只記次數：caimander 只從 `Skill` 工具呼叫或使用者打的 `/名稱` 讀出 skill 名稱（`/clear` 這類工具本身的指令不算），那一行的其他內容都不讀。對到卡片的方式和 token 相同（見 SPEC 7.1）。 |
| `projects.<name>.owner` | 這個專案的溝通對象，通常是它的 PM。 |
| `reply_url` | 外部傳話工具（例如 Relay）的 `https://` 網址樣板，用在「跟負責人溝通」和「回覆」連結。`{project}`、`{owner}`、`{task}` 只能當完整的查詢值，例如 `https://relay.example.com/c/w/<compose-token>?project={project}&owner={owner}&task={task}`。專案有設 owner 才會顯示，`caimander render` 產生的檔案裡不會有。這個連結由你自己按，看板不會透過它送出任何東西。 |
| `machine` | 這台機器在看板上的名稱。 |
| `status_dirs` | 除了 `~/.caimander/status/` 之外，還要讀的進度檔目錄。 |
| `remotes` | 用 ssh 讀取進度檔的其他機器（只讀，遠端要有 `python3`）。每台遠端可另外設 `herdr_bin`、`caimander_bin`：要在那台機器上執行的程式（預設 `herdr`、`caimander`），見「其他機器」。 |
| `herdr` | 從 herdr 讀 agent 狀態（工作中、閒置、卡住）。 |
| `projects` | `{"<project>": {"paths": [...], "description": "...", "links": {"github": "https://...", "qa": "https://...", "staging": "https://...", "live": "https://..."}}}`。`paths` 底下的工具工作階段，token 會算給這個專案。`description` 和 `links` 顯示在專案詳細頁；連結必須是 `https://`，而且只能寫在這個設定檔，進度檔永遠不能設定連結。 |
| `agents` | `{"<agent>": {"project": "<project>"}}`：記錄檔看不出專案資料夾的 agent，指定它屬於哪個專案。 |
| `images` | `{"enabled": true, "max_kb": 500}`：顯示任務截圖，預設關閉。`max_kb` 是每張圖的上限，預設 500，最多 10240（10 MB）。截圖沒辦法像文字一樣遮罩，確定 agent 不會把機密截進去，再打開。 |
| `budgets` | `{"<project>": {"weekly_tokens": N}}`：每週 token 配額。input、output、寫入快取都算；讀取快取會顯示，但不算進配額。每週從本機時間週一 00:00 開始。 |

| `guard` | `{"enabled": false, "warn": 80, "block_prompt": 100, "block_tool": 110, "max_age": 600, "exempt": [], "agent_budgets": {}, "read_only_agents": []}`：用量守門（見下方「用量守門」）。預設關閉。百分比是相對於卡片或專案的額度；`max_age` 單位是秒；`exempt` 列出永遠不擋的 agent（`"tool:codex"` 是豁免 Codex 這個工具）。`agent_budgets`（`{"chef": 300000}`）依名稱限制某個 agent 本週的額度，沒有進度檔也算，等級相同；`read_only_agents`（`["chef"]`）依 session 的名稱把 agent 的工具縮成唯讀清單（見 [skills/chef](skills/chef/README.zh-TW.md)）；用 `CAIMANDER_ROLE=chef claude` 啟動的 session 不管叫什麼名稱都是唯讀；`pm_agents`（`["acme-pm"]`）列出它唯一可以傳訊息的對象。這些只有你能在這個檔案裡設定（agent 不能自己加），而且出現在 `agent_budgets` 或 `read_only_agents` 的 agent 不能同時在 `exempt`。只對 Claude Code 的 session 有效。 |
| `routing` | `[{"prefix": "fix-", "ai": "claude-haiku-5-5", "budget": 200000}]`：id 以 `prefix` 開頭的卡片，預設建議用哪個 AI 和多少 token 額度。第一筆符合的生效；卡片自己寫的 `ai`、`budget` 優先。 |
| `chef_watch` | `{"enabled": false, "agent": "chef", "every": 600, "max_per_hour": 2, "max_per_day": 6, "waiting_min": 3, "waiting_hours": 24, "unassigned_percent": 30, "blocked_minutes": 30, "stalled_hours": 6}`：選用。依固定規則檢查看板資料（專案或額度池超額、等你拍板的卡堆積、很多用量沒對到卡片、agent 卡住、資料過舊），有規則觸發而且主廚閒著時，用只含 id 和數字的短訊息叫醒它（絕不帶標題）。預設關閉；用 `caimander chef-watch --once --dry-run` 看它會做什麼，用你自己的排程跑 `caimander chef-watch --once`，或打開後讓 `caimander serve` 每 `every` 秒檢查一次。每小時／每天叫醒有上限，同一個原因只叫一次，直到消失。各規則的預設值：`waiting_min`（3）張卡在等你拍板就算堆積，`waiting_hours`（24）一張卡等了這麼久，`unassigned_percent`（30）本週 token 沒對到卡片的比例，`blocked_minutes`（30）agent 卡住這麼久，`stalled_hours`（6）有卡片在 doing 的 agent 進度檔這麼久沒寫；`quiet_hours` 預設沒設（沒有安靜時段）；例如設成 `"quiet_hours": ["23:00", "07:00"]`（本地時間），這段時間只有緊急的原因會叫醒主廚。**v1 只管本機的 PM，其他機器上的 PM 收不到主廚的訊息。**細節見 [skills/chef](skills/chef/README.zh-TW.md)。 |
| `notify` | `{"enabled": false, "blocked_minutes": 5, "ntfy_topic_file": null}`：選用。agent 被權限提示卡住 `blocked_minutes` 分鐘時通知你：一則固定的短訊息，`<agent 名> 等你確認，已 N 分鐘`（名字超過 32 個字元就寫成「一個 agent」），同一次卡住只送一次（放行後再卡住會重新計時）。它絕不代答提示，訊息也絕不帶提示內容、標題、路徑或指令。一律顯示 macOS 通知；若 `ntfy_topic_file` 設成**你自己檔案**的路徑（絕對路徑或 `~/…`，權限 `0600`、屬於你、檔內只有一個 `https://` 的 ntfy 網址；要送訊息時才讀），也會送到那個網址，手機就收得到。網址不放在這份 config、日誌或看板；檔案不存在、別人讀得到或不是 https 網址時，不送手機，並記一行說明。只看板上有的 agent；回答完一個提示、下一個提示在下次檢查（60 秒）前又出現，不會再通知一次。`--dry-run` 要在真正檢查或 `serve` 看過那個 agent 之後才會顯示通知。不需要打開 `chef_watch`。用 `caimander blocked-notify --once --dry-run` 試；打開後 `caimander serve` 每 60 秒檢查一次。 |
| `pools` | `{"claude": {"weekly_tokens": 40000000, "models": ["claude-"]}}`：你在某個供應商或帳號那邊真正的每週額度，是你自己估的數字，單位是計入的 token（input＋output＋cache write）。模型名稱以哪個池的 `models` 前綴開頭，就屬於第一個符合的池；各池互相獨立，因為不同供應商的 token 不能相加。caimander 還沒讀的工具對應的池會顯示「未計入」，不會顯示 0。最多 8 個。顯示在看板標頭下面的一排進度條，也由 `caimander report` 輸出；只報告，不擋任何事。可另設 `window_hours`（Claude 方案是 5）和 `window_tokens`，看板會多一行「本段」：一段從上一段結束後的第一筆用量開始，持續那麼多小時，不是固定的時鐘。這是用本機自己的紀錄推算的，不是供應商的官方數字，其他機器的用量也不算在內。同一個池裡有兩個帳號時，這一行沒有意義（每個帳號各算各的段，而紀錄分不出是哪個帳號）。 |

token 用量從這台機器上 Claude Code 和 Codex 的記錄檔讀取（只讀數字），加上用量紀錄檔（SPEC.md 第 9 節）。其他機器的 token，只有在 remotes 設了 `"usage": true` 才會計算（見下方）。

### 其他機器

```json
"remotes": [{"machine": "build-box", "host": "build-box", "usage": true}]
```

`host` 就是你在 `ssh` 後面會打的名稱，必須能免密碼登入。讀進度檔時，遠端只需要有 `python3`。

`caimander report --week --json` 把本週輸出成 JSON 給別的程式讀（主廚角色會用）：按卡片類型（符合的 `routing` 前綴，沒有就是 `other`）、模型（只有屬於你某個池的前綴、或常見模型家族如 `claude-`、`gpt-`、`codex`、`gemini-`、`o1`，且後面只有數字和 `opus`、`haiku`、`mini` 這類已知字的名稱才照原樣顯示，其餘一律 `other`）、類型加模型、專案（含 level 與超額那天）的 token，沒有對到卡片的用量比例，以及 `pools`。只有計入的 token，沒有 agent 名稱、標題或路徑；每個清單最多 50 筆，其餘加總成 `other`，總數不變。它不會寫守門的限額檔，但照常掃描：會寫用量帳本、`usage.json` 和遠端機器的快取（每次執行結果相同）。產生不出報告時，只在 stderr 印一行固定訊息並 exit 1。

`caimander board --json` 用同樣方式把整個看板輸出給主廚角色（專案、卡片與它們的等級和 token、等待中的事項、沒對到卡片的用量比例、額度池）；數字與看板和 report 相同，只有 id 和數字。卡片標題只印還沒完成的卡片，經過遮罩、切成 80 字，放在 `text` 裡並標 `"untrusted": true`；`--no-text` 完全不印。卡片描述不會印出。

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

### 安裝（Claude Code）

請在你自己的終端機裡做，不要透過 agent：守門的指令沒有終端機就不會執行。

1. **先設額度。**在 `~/.config/caimander/config.json` 替專案設每週額度（`budgets`），或替某一類卡片設預設額度（`routing`），並打開守門：

   ```json
   "budgets": {"acme-web": {"weekly_tokens": 2000000}},
   "guard": {"enabled": true}
   ```

   各個設定鍵見「設定」那張表；卡片自己的 `budget` 欄位見 [SPEC.md](SPEC.md) 第 3 節。
2. **讓 caimander 保持執行：**`caimander serve`。每次掃描（每隔幾秒）都會寫出 hook 要讀的限額檔 `~/.cache/caimander/guard-limits.json`。
3. **先看會改什麼：**`caimander guard install claude`。它會用 diff 顯示 `~/.claude/settings.json` 要改的地方，不寫入任何東西。
4. **安裝：**`caimander guard install claude --apply`。先在同一個目錄備份原檔，再在你其他的 hook 旁邊加兩筆。hook 的指令寫成執行 caimander 的那個 Python 的完整路徑（`<python> -m caimander guard claude`），不靠 `PATH`。不刪除、不改順序，重跑也不會重複加（舊版寫的 `caimander guard claude` 會被改寫成完整路徑）。
5. **檢查：**`caimander guard status`。它會用一個假的事件實際跑一次寫好的 hook 指令（不寫任何檔），要在 10 秒內以 exit code 0 結束（超過 2 秒會提醒）。要看到 `claude: 已安裝`，以及「守門資料：N 分鐘前更新」，N 要小於 10。
6. **看看板。**有額度的卡片和專案會顯示級別：用量正常、配額快用完（80%）、配額用完已暫停新工作（100%）、超出太多已全部停下（110%）。

移除：`caimander guard uninstall claude --apply` 只拿掉執行 `caimander guard claude` 的那幾筆。`status`、`install`、`uninstall`、`allow` 加上 `--json` 會輸出機器可讀的結果。

Codex 也支援：上面的指令把 `claude` 換成 `codex` 即可（改的是 `~/.codex/hooks.json`，同樣寫完整路徑、`status` 同樣實際跑一次檢查）。

Antigravity CLI（`agy`）也支援：把 `claude` 換成 `agy`（改的是 `~/.gemini/config/hooks.json`，用一個名叫 `caimander-guard` 的獨立群組，同樣寫完整路徑、30 秒 `timeout`、`status` 同樣實際跑一次檢查）。

- **跟 Codex 一樣照資料夾管。** 對話受「工作目錄（`cwd`，沒有就取第一個 workspace）所屬專案」的額度限制；要豁免寫 `"tool:agy"`。它自己的用量還沒算進專案。
- **110% 擋模型，100% 請收尾。** `PreInvocation` 在每次呼叫模型前觸發，所以超過 100% 時模型會收到收尾提醒，超過 110% 就不呼叫模型（同樣用 systemMessage 說明，這是 agy 文件唯一確認過的回應形狀；還沒在真的 agy 上驗過）、工具呼叫也被拒。沒有工作目錄時，每個 workspace 資料夾都會比一次（`workspacePaths` 只看前 32 個），取最嚴的結果。agy 分不出「新 prompt」和「同一輪的後續」，所以 100% 時不會拒絕新 prompt。
- **agy 的 hook 失敗時是放行。** 自己寫的 hook 當掉、逾時或輸出看不懂，agy 都當沒事繼續，所以這個守門是提醒不是牆；它的拒絕是 exit 0 加 JSON。想確認有沒有載入，在 agy 裡開 `/hooks`，`uninstall` 之後也一樣。


- **要在 Codex 裡信任。** Codex 要你在它的 `/hooks` 畫面審核並信任後，新的 hook 才會執行；重新 `install` 改了項目之後，要再信任一次（項目也帶有 30 秒的 `timeout`，所以升級後的第一次 `install` 會改一次）。`guard status` 的 `codex` 那一行也會提醒。
- **`uninstall` 之後**，請到 Codex 的 `/hooks` 確認你其他的 hook 仍在執行。
- **限制什麼。** Codex 的 session 沒有進度檔，所以它受「工作目錄所屬專案」的額度（`budgets`）限制：目錄取設定檔 `projects.<名稱>.paths` 裡最深的符合者。比對的是「同一個資料夾」，不是文字，所以 symlink、`/tmp` 對 `/private/tmp`、大小寫、`//` 都沒有影響。限額檔只存資料夾的 device 和 inode 數字，不存路徑。沒有卡片額度；工作目錄不屬於任何專案的 session 不會被擋。要讓 Codex 通過，在 `guard.exempt` 寫 `"tool:codex"`（單寫 `"codex"` 指的是名叫 codex 的 agent，不是這個工具）。
- **是減速丘，不是牆。** Codex 讓模型自己指定指令的工作目錄（`workdir`），所以離開專案目錄的 session 就不再受這個專案限制。
- **它自己的用量會算進專案。** Codex 的 token 用量依 session 的工作資料夾歸專案，找法跟守門一樣：同一個資料夾不論叫什麼名字都算，git worktree 算它的主 repo。從另一個 session 開出來的（subagent、審核）跟著鏈最上面的那個（讀的是每個 session 檔第一行的 `parent_thread_id`，不讀對話），最多往上 8 層。（守門只看 session 自己的資料夾，所以在專案外開的 review／subagent 子 session，用量會算進專案，但不會被該專案的額度擋下。）不在 `projects.<名稱>.paths` 任何資料夾底下的 session 沒有專案；所以 `~/Documents/Codex` 底下從 ChatGPT 轉來的對話維持不歸屬，想算進去就自己把那個路徑加進某個專案的 `paths`。設定檔還沒有該資料夾時記下的舊 session，下次讀紀錄時會補上專案，數字不變。
- **先看數字再打開守門。** Codex 的用量算進專案後，專案可能立刻超過額度；請先用 `guard status` 和看板看過數字，再打開守門。

### 被擋下時

agent 的這一步會被拒絕，並顯示一則短訊息：哪張卡、用了幾 %，以及「請告訴使用者」。要讓它繼續，可以到設定檔調高 `budget` 或 `budgets`，或在你的終端機替它在額度之上再加 token（也可以用專案名稱）：

```
caimander guard allow <專案>/<卡片> --tokens 50000
```

### 排錯

| 你看到的 | 原因 | 怎麼辦 |
|---|---|---|
| `guard status` 顯示 `claude: 已寫入但未生效` | hook 裡的指令跑不起來（它指的 Python 被移走或刪了），或超過 10 秒，所以工具會一律放行。（另一種：「沒有執行：指令和目前的安裝不同」；`status` 只會執行 install 寫的那條指令，其他的只列出名字。） | 再做一次第 4 步，會寫入現在跑得起來的指令。 |
| `guard status` 顯示 `claude: 未安裝` | `~/.claude/settings.json` 裡沒有守門的 hook。 | 做第 3、4 步。 |
| 「沒有改動：設定檔的格式 caimander 不認得」 | `settings.json` 不是預期結構的純 JSON（例如有註解），caimander 不會動它。 | 改成純 JSON，再做一次第 4 步。 |
| 「守門資料：還沒有」 | 還沒有任何一次掃描寫出限額檔。 | 確認設定裡有 `"guard": {"enabled": true}`，再啟動 `caimander serve`（第 2 步）。 |
| 「守門資料：過舊」；看板頂端有一條橘色的「守門資料停了：…」，卡片顯示「用量暫時不明」 | 限額檔比 `max_age`（10 分鐘）舊，通常是 `caimander serve` 停了。資料過舊時，**守門一律放行**。 | 重新啟動 `caimander serve`，讓它保持執行。 |
| 「請自己在終端機執行，agent 不能用這個指令」 | `install`、`uninstall`、`allow` 是 agent 執行的，或不是在終端機執行。 | 自己在終端機執行。 |
| 「這一步無法檢查，所以先擋下」 | hook 收到一個已知受管 session 的輸入卻讀不懂，與其不檢查就放行，不如先擋下（exit code 2）。 | 一直發生的話，先跑 `caimander guard status`；更新 Claude Code 或 caimander 之後，再做一次第 4 步。 |
| 看板顯示「配額用完」，agent 卻還在做 | 100% 只擋*新的*指令，並請 agent 收尾（存檔、commit、更新進度），所以正在做的那一步會做完；工具呼叫到 110% 才擋。 | 等它收尾，或看下面幾列。 |
| 某個 agent 從來沒被擋過 | 它沒有進度檔（你自己的 session 永遠不擋）、列在 `guard.exempt`、守門資料過舊，或它不是 Claude Code 的 session（目前只支援 Claude Code）。卡片額度只在 agent 剛好有一張 `doing` 卡時才算；專案額度一律算。 | 用 `guard status` 和看板逐項確認。 |
| 看板顯示「守門新納管（不在你的 agents 對照裡）：…」 | 守門依看板的判斷，開始讓這個 agent 受某個專案的額度限制（或它的進度檔不見了，7 天內仍受最後已知的專案限制）。這個標示會留一天。 | 專案沒錯的話，在設定檔的 `agents` 寫上這個 agent。要立刻解除，刪掉 `~/.cache/caimander/guard-limits.json`，下次掃描會重新寫出。 |
| 看板顯示「守門記憶被清掉了，數字從帳本重新算起」 | 限額檔被刪了，但帳本（`state.db`）還記得本週的用量，所以守門看到的數字不會變低。 | 如果是你為了解除 agent 刪的，不用做什麼；不是的話，查查是什麼刪了它。 |
| 卡片顯示「（agent 自訂）」 | 卡片的額度是 agent 自己寫的，沒有 `routing` 涵蓋這張卡。這種額度只提醒，不會擋。 | 想要卡片額度真的能擋，就替這類卡片加一筆 `routing`。 |
| 卡片額度用完了，工作卻換一張新卡繼續 | 卡片額度只是提醒：換一張新卡，用量就從零算。 | 以專案額度（`budgets`）為準，它才是真正的上限。 |

`install`、`uninstall`、`allow` 會檢查有沒有終端機；agent 的工具呼叫如果在 command 或檔案路徑裡執行它們，或碰到限額檔、放行檔、設定檔，守門會擋下。這兩道都只是減速，不是鎖：執行時才拼出來的指令擋不住，同一個使用者也能假造終端機。檔案權限是 0600。每次掃描都會在帳本（`state.db`）另存一份本週用量，取兩者中較高的，所以刪掉限額檔或部分 log 也不會讓守門看到的數字變低；這只是替同一個使用者加高門檻。hook 只讀限額檔，只要幾毫秒（連同 Python 啟動約 30 毫秒）。

## 工作流程中心

`workflows/<id>/workflow.json` 放共用的「怎麼帶一個 agent 團隊」的做法（角色、誰交給誰、幾張起手的卡片）。格式見 [SPEC.md](SPEC.md) 第 15 節；要投稿請讀 [CONTRIBUTING.zh-TW.md](CONTRIBUTING.zh-TW.md)。

```sh
python3 -m caimander hub check                      # 格式檢查與危險意圖掃描；有問題就 exit 1
python3 -m caimander hub build --repo owner/name --base-url https://owner.github.io/name
```

`hub build` 先檢查，再用 `site/templates/` 的模板產生 `site/workflows/`、`site/zh/workflows/` 和 `site/sitemap.xml`（產生出來的資料夾不進版控，由 CI 現場產生）。頁面是純靜態：只有一個我們自己的小腳本（複製按鈕）、沒有追蹤、沒有第三方檔案。每個流程頁都有「貼給 agent 前，請先自己讀過」，並連到本專案的 GitHub Discussions。掃描是有洞的網、給審查人幫忙，不是保證：每個變更都有人讀，你貼之前也要自己讀。

## 研究筆記

我們試過和算過的事，每篇都寫了限制：

- [和程式下一盤象棋](https://caimander.com/zh/articles/xiangqi-play/)
- [叫 AI 先往後推三步，棋會下得比較好嗎？](https://caimander.com/zh/articles/xiangqi-look-ahead/)
- [兩個 AI 下象棋：理由和走法對得上嗎？](https://caimander.com/zh/articles/xiangqi/)
- [試算：「為什麼這樣寫」該放在程式碼裡，還是分開放？](https://caimander.com/zh/articles/decision-placement/)
- [試跑案例：兩個 AI 隊形做同一個分租電費系統](https://caimander.com/zh/articles/roommeter/)

## 安全

- 看板送出 `Referrer-Policy: same-origin`，讓本機表單保留來源，外部網站收不到看板網址。
- 看板沒有 script，表單只有一種：回答等你決定的卡片，而且只給在這台機器上看的人（SPEC 13.1）。其他都只收 GET，從別處打開只能看。外部連結只出現在專案詳細頁，而且只來自你自己的設定檔。
- 進度檔採嚴格讀取（大小上限、不跟隨 symlink、嚴格 JSON）；壞掉的檔只顯示錯誤種類，不顯示內容。
- token 只從工具記錄檔讀數字；對話內容永遠不會出現在看板或快取裡。
- 永遠不要把機密或個資寫進進度檔。見 [SPEC.md](SPEC.md) 第 6 節。

## 授權

caimander 程式（`workflows/` 以外的所有檔案）是 MIT，見 [LICENSE](LICENSE)。`workflows/` 裡的工作流程檔（以及由它們產生的頁面）是投稿內容，授權為 CC BY 4.0，見 [workflows/LICENSE](workflows/LICENSE)。產生出來的頁面在頁尾標明內容授權。
