# GitHub 上要由擁有者做的設定

網站不用 GitHub Pages（不用開 Pages，也不用任何 repo 變數；以前設過 `HUB_PAGES` 或開過 Pages 的話，可以刪掉、關掉）。

1. 把 `docs/hub-workflow.yml` 複製成 `.github/workflows/hub.yml` 並推上 main（推 workflow 檔需要 `workflow` 權限）。**沒有這一步，VM 永遠不會更新網站**：它只發布這個 workflow 在 main 上 push 執行成功的 commit。
2. Settings → Actions → General → 「Fork pull request workflows from outside collaborators」選「Require approval for all outside collaborators」。
3. Settings → General → Features → 勾 Discussions（工作流程頁面的連結指到那裡）。
4. 到 Actions 頁面確認 main 最新那個 commit 的 `hub` 執行是綠色。

合併 pull request 前，「Files changed」裡有 `.github/` 的話要特別看：那個 pull request 可以改掉檢查它的 workflow。
