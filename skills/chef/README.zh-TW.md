# chef（主廚，v0 草案）

> 草案。主廚要用的指令（`caimander board --json`、`report --week --json`，以及 `usage --json` 的 `--by`、`--days` 選項）還不存在，所以要等 chef-impl 做完才能用。名稱可能會改。

主廚是你套在自己某個 AI session（Claude Code 或 Codex）上的角色。它管理你所有的 caimander 專案：讀看板、開卡、排順序、派工，一律透過傳訊息給各專案的 PM，並整理只有你能決定的事。caimander 本身仍然不呼叫任何模型，也不需要 API key。

主廚可以做什麼、不可以做什麼，寫在 [SKILL.zh-TW.md](SKILL.zh-TW.md)（[English](SKILL.md)）。這一頁只講怎麼設定。

## 設定

1. **給主廚每週額度**，寫在 `~/.config/caimander/config.json`：

   ```json
   "guard": {"enabled": true, "agent_budgets": {"chef": 300000}}
   ```

   這個數字只有你能改。主廚沒有進度檔，守門用它的 agent 名稱檢查。守門本身的設定方式見主 [README](../../README.zh-TW.md#用量守門)。
2. **安裝 skill**，方式跟 caimander-status 一樣（見主 README 的「快速開始」），讓 session 載得到 `chef`。
3. **開一個名叫 `chef` 的 session**，請它擔任主廚。有 herdr 時，把 pane 命名為 `chef`，看板才算得到它的 token，PM 也看得出是誰傳的訊息。
4. **設成唯讀。**主廚不可以改檔案，也只能執行唯讀的 caimander 和 herdr 指令。skill 裡有寫，但 skill 不是鎖：請在這個 session 的權限設定裡擋掉 `Edit`、`Write`、`NotebookEdit`，只放行那幾個指令（[IMPL-NOTES.md](IMPL-NOTES.md) 第 1、2 節）。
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
