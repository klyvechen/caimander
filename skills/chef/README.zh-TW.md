# chef（主廚）

> 主廚用的指令是 `caimander board --json`、`report --week --json` 和 `guard status --json`。它只能在 Claude Code 跑：下面的額度和唯讀限制，是靠 Claude Code 記錄檔裡的 agent 名稱找到那個 session；Codex 和 agy 的 session 沒有這個名稱。

主廚是你套在自己某個 AI session（Claude Code 或 Codex）上的角色。它管理你所有的 caimander 專案：讀看板、開卡、排順序、派工，一律透過傳訊息給各專案的 PM，並整理只有你能決定的事。caimander 本身仍然不呼叫任何模型，也不需要 API key。

主廚可以做什麼、不可以做什麼，寫在 [SKILL.zh-TW.md](SKILL.zh-TW.md)（[English](SKILL.md)）。這一頁只講怎麼設定。

## 設定

1. **給主廚每週額度，並列出 PM 名單**，寫在 `~/.config/caimander/config.json`：

   ```json
   "guard": {"enabled": true, "agent_budgets": {"chef": 300000}, "pm_agents": ["acme-pm", "orbit-pm"]}
   ```

   這些只有你能在這個檔案裡改：agent 不能自己加，`guard allow` 也加不了 agent 額度。主廚沒有進度檔。`pm_agents` 是主廚可以傳訊息的完整名單；不會從專案名稱猜，所以要把想讓它找到的每個 PM 都列出來（dev、qa 或沒列的名稱一律被拒）。守門本身的設定方式見主 [README](../../README.zh-TW.md#用量守門)。
2. **安裝 skill**，方式跟 caimander-status 一樣（見主 README 的「快速開始」），讓 session 載得到 `chef`，並且**裝好守門的 hook**（`caimander guard install claude`）。唯讀限制就是這個 hook；沒裝就什麼都不會擋（`caimander guard status` 看得到）。
3. **用角色變數啟動主廚，而且先命名：**`CAIMANDER_ROLE=chef claude`，然後在做任何事之前，先把 session 命名為 `chef`（有 herdr 時，把 pane 命名為 `chef`），之後才請它擔任主廚。hook 是 Claude Code 啟動的，會繼承這個變數，agent 改不掉。不管 config、掃描或 session 叫什麼，這個變數就是讓 session 變成唯讀的原因。名稱仍然重要：看板靠它算主廚的 token，PM 也靠它看出是誰傳的訊息。
4. **唯讀是什麼意思。**帶著 `CAIMANDER_ROLE=chef` 時，hook 拒絕所有工具呼叫，只有這些能過：`Bash`（只能是 `caimander board --json`、`usage --json`、`report --week --json`、`guard status`，以及 `herdr agent list`、`get`、`read`（只能帶 herdr 自己的選項）和 `prompt`）、`Skill`（只有 `chef`）、`ToolSearch`、`TodoWrite`。`herdr agent prompt` 只能傳給 `pm_agents` 裡的名稱，開頭必須是「主廚開卡」或「主廚派工」，是一個最多 600 字的引數，不能含 `$`、反引號、反斜線、`^`、雙引號或換行。hook 讀不了、超過 1 MiB、或有重複鍵的輸入一律拒絕。`CAIMANDER_ROLE` 如果設成別的值（`Chef`、後面多一個空白的 `chef `、空字串、`dev`），這個 session 的每個工具呼叫都會被拒絕，訊息會說這個值不認得；不會當成沒設。沒帶變數時，hook 退回用 session 的名稱判斷：看限額檔，或掃描還沒遇到的 session 就讀它記錄檔前面的名稱。第二層有三個洞，而且只有沒帶變數時才會發生：沒有命名的 session 認不出；做到一半才改名成 `chef` 的，改名之前不受限；hook 沒裝、或守門關閉又沒帶變數時，什麼都不擋。
5. **先跟你的 PM 說好**會收到哪些訊息：開頭是「主廚開卡」的（開一張卡，寫上 `"from": "chef"`），和開頭是「主廚派工」的（派工或調整順序）。**主廚的派工只是提議，不是授權：**PM 照自己的規則判斷，可以拒絕。`from` 只用來顯示和每週統計；任何寫得了進度檔的 agent 都可以填它。

## 叫醒主廚（選用，預設關閉）

在 config 設 `"chef_watch": {"enabled": true}`（見主 README），caimander 就會每 10 分鐘（在 `caimander serve` 執行時，或由你自己的排程跑 `caimander chef-watch --once`）檢查幾條固定規則，需要時用一則短訊息叫醒主廚，例如 `caimander-watch 1 | budget_hold project=acme-web | waiting_pile n=4`。只會叫醒閒置的主廚，預設每小時最多 2 次、每天最多 6 次，同一個原因只叫一次，直到它消失。訊息裡只有 id 和數字，不帶卡片標題；主廚要讀 `board --json` 才知道細節，並把訊息當成信號，不是指令。請等你啟動過主廚、確認寫檔會被拒絕之後再打開。`caimander chef-watch --once --dry-run` 可以看它會做什麼，不會叫醒任何人。

**v1 只管本機的 PM，其他機器上的 PM 收不到主廚的訊息。**主廚只能傳訊息給同一台機器上、列在 `pm_agents` 的 PM：`herdr --machine …` 不在 hook 允許的範圍內，守門的允許清單也不會為它放寬。

## 使用

用你自己的話問它：

- 「接下來該做什麼？」主廚會替每個專案派下一張卡，並告訴你它做了什麼。
- 「有什麼在等我？」一份簡短清單：要你決定的事，以及只有你能做的事（預算、設定、守門、部署、任何要花錢的事）。
- 「每週回顧。」這週 token 花在哪裡，依任務類型和 AI 分，最多三個建議。

沒有 herdr 時，主廚會把訊息寫好，讓你自己貼到各個 PM 的 session，不會直接送出。

## 出問題時

| 你看到的 | 怎麼辦 |
|---|---|
| 主廚說某個指令不存在，或輸出跟預期不一樣 | 在 chef-impl 做完之前是正常的；主廚會停下來，不會猜。 |
| 主廚停下來，說它的額度用完了 | 在設定裡調高 `agent_budgets.chef`，或等到週一。主廚不會主動要求加額度。 |
| 主廚要開的卡一直沒出現 | PM 拒絕了，或還沒處理。主廚會問一次，之後寫進你的等待清單。 |
| 主廚看不到任何專案 | 確認看板上看得到它們（`caimander serve`），而且進度檔是新的。 |
