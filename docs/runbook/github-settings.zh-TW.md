# GitHub 上要由擁有者做的設定（手機瀏覽器就能做）

**等 pm 通知「程式已經合進 main」再做。** 網站不用 GitHub Pages，也不用任何 repo 變數。
手機瀏覽器找不到某個按鈕時，在瀏覽器選單切成「電腦版網站」。

1. 開 repo 的 `docs/hub-workflow.yml`，按右上角的複製按鈕（Copy raw file）。
2. 回 repo 首頁，確認分支是 `main`，按 **Add file → Create new file**。
3. 檔名欄輸入 `.github/workflows/hub.yml`（打 `/` 會自動變成資料夾）。
4. 內容欄貼上剛才複製的全部，按 **Commit changes…**，選「Commit directly to the main branch」。
   **沒有這一步，VM 永遠不會更新網站**：它只發佈這個 workflow 在 main 上 push 執行成功的 commit。
5. 到 **Actions** 分頁，等最新那個 `hub` 執行變成綠色。
6. **Settings → Actions → General → Fork pull request workflows from outside collaborators** 選「Require approval for all outside collaborators」。
7. **Settings → General → Features** 勾 **Discussions**（工作流程頁面的連結指到那裡）。
8. **Settings → Pages**：如果開著，**要關掉**（頁面的網址已經改成 caimander.com，舊的 Pages 會指向還打不開的網域）。以前設過 `HUB_PAGES` 變數的話也刪掉。

之後合併 pull request 前，「Files changed」裡有 `.github/` 的要特別看：那個 pull request 可以改掉檢查它的 workflow。
