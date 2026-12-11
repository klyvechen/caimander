# Caimander 進度回報

開始、切換、完成任務、遇到阻礙或需要使用者決定時，使用 `caimander-status` 更新進度。長時間工作時至少每小時更新一次。

本專案的 Codex 使用獨立的 agent 名稱 `codex`、專案名稱 `caimander`。從 `~/.config/caimander/codex-status-dir` 讀取本機看板的狀態目錄；若未設定，使用 skill 的預設目錄。依 CSF v0 原子寫入該目錄的 `codex.json`，每次更新後執行 `python3 -m caimander check <狀態檔路徑>`。
