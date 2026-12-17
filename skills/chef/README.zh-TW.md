# chef（主廚）

> 主廚用的指令是 `caimander board --json`、`report --week --json` 和 `guard status --json`。它只能在 Claude Code 跑：下面的額度和唯讀限制，是靠 Claude Code 記錄檔裡的 agent 名稱找到那個 session；Codex 和 agy 的 session 沒有這個名稱。

主廚是你套在自己某個 AI session（Claude Code 或 Codex）上的角色。它管理你所有的 caimander 專案：讀看板、開卡、排順序、派工，一律透過傳訊息給各專案的 PM，並整理只有你能決定的事。caimander 本身仍然不呼叫任何模型，也不需要 API key。

主廚可以做什麼、不可以做什麼，寫在 [SKILL.zh-TW.md](SKILL.zh-TW.md)（[English](SKILL.md)）。這一頁只講怎麼設定。

## 設定

1. **給主廚每週額度**，寫在 `~/.config/caimander/config.json`：

   ```json
   "guard": {"enabled": true, "agent_budgets": {"chef": 300000}, "read_only_agents": ["chef"]}
   ```

   這個數字只有你能改。主廚沒有進度檔，守門用它的 agent 名稱檢查。守門本身的設定方式見主 [README](../../README.zh-TW.md#用量守門)。
2. **安裝 skill**，方式跟 caimander-status 一樣（見主 README 的「快速開始」），讓 session 載得到 `chef`。
3. **先命名，再開始。**先把 session 命名為 `chef`（有 herdr 時，把 pane 命名為 `chef`），第一句話之前就要命名，限制是靠這個名稱找到它；命名之後才請它擔任主廚。看板才算得到它的 token，PM 也看得出是誰傳的訊息。
4. **設成唯讀。**第 1 步的 `"read_only_agents": ["chef"]` 就是：守門的 hook 裝好之後（`caimander guard install claude`），那個 session 的每一個工具呼叫都會被拒絕，只有 `Bash`（只能是 `caimander board`、`usage`、`report`、`guard status`，以及 `herdr agent list`、`get`、`read`、`prompt`）、`Skill`、`ToolSearch` 和 `TodoWrite` 能過。用 `herdr agent prompt` 傳訊息，只能傳給你 config 裡各專案的 `<專案>-pm`，或你在 `"pm_agents": [...]` 列出的名稱；訊息要以「主廚開卡」或「主廚派工」開頭，最多 600 字。掃描還沒遇到的 session，hook 會自己讀它記錄檔前面的名稱來認，所以**一定要先命名再開始**。仍然沒擋到的：沒有命名的 session 認不出來；做到一半才改名成 `chef` 的，改名之前不受限；hook 沒裝或守門關閉時什麼都不擋。這些設定只有你能改，agent 不能。hook 沒裝就什麼都不會擋：請用 `caimander guard status` 確認。
5. **先跟你的 PM 說好**會收到哪些訊息：開頭是「主廚開卡」的（開一張卡，寫上 `"from": "chef"`），和開頭是「主廚派工」的（派工或調整順序）。PM 可以拒絕。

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
