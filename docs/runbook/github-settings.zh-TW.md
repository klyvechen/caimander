# GitHub 上要由擁有者做的設定（手機瀏覽器就能做）

**等 pm 通知「程式已經合進 main」再做。** 網站不用 GitHub Pages，也不用任何 repo 變數。
手機瀏覽器找不到某個按鈕時，在瀏覽器選單切成「電腦版網站」。

**先做這件，保護你的信箱：** 開 GitHub 的**個人** Settings（右上頭像 → Settings，不是 repo 的）→ **Emails**，勾 **Keep my email addresses private**。用網頁提交時沒勾的話，私人信箱會永久留在公開的提交紀錄裡，刪不掉。

1. 開 repo 的 `docs/hub-workflow.yml`，按右上角的複製按鈕（Copy raw file）。
2. 回 repo 首頁，確認分支是 `main`，按 **Add file → Create new file**。
3. 檔名欄輸入 `.github/workflows/hub.yml`（打 `/` 會自動變成資料夾）。
4. 內容欄貼上剛才複製的全部，按 **Commit changes…**，選「Commit directly to the main branch」。**按下去之前看一下那個視窗的 commit email：必須是 `noreply.github.com` 結尾**。看不到，或顯示的是你平常的信箱：停，不要提交，告訴 pm。
   **沒有這一步，沒有任何版本可以放行**：放行畫面只列這個 workflow 在 main 上 push 執行成功的 commit。
5. 到 **Actions** 分頁，等最新那個 `hub` 執行變成綠色。點進去會看到兩個會跑的工作（名稱是英文，開頭分別是 `check` 和 `the hub's firewall files`），**任何一個紅就停，告訴 pm**（紅的時候 VM 不會發佈任何東西，沒有危險）。另外有一個灰色、標 **skipped** 的工作，它只給 pull request 用，是正常的，不算紅。
6. **Settings → Actions → General → Fork pull request workflows from outside collaborators** 選「Require approval for all outside collaborators」（找不到同名選項就選最嚴的那個）。
7. **Settings → General → Features** 勾 **Discussions**（工作流程頁面的連結指到那裡）。
8. **Settings → Pages**：**確認它是關的**（開著就關掉）。以前設過 `HUB_PAGES` 變數的話刪掉。
9. 讓 `main` 不能被改寫或刪除：**Settings → Rules → Rulesets → New ruleset → New branch ruleset**。名稱隨意（例如 `main`），**Enforcement status** 選 `Active`；**Target branches → Add target → Include default branch**；規則只勾 **Restrict deletions** 和 **Block force pushes**（通常預設就勾著），**不要勾 Require a pull request**（只有一個人時會把自己擋住）；按 **Create**。
   選錯了：同一頁點進那個 ruleset，改勾選後按 **Save changes**；或在頁面右上的選單刪掉它再重建。
10. 開私下回報漏洞：**Settings → Advanced Security**（或 **Code security**）→ **Private vulnerability reporting** → **Enable**。再到 **Security** 分頁確認 `SECURITY.md` 看得到。用**沒登入的瀏覽器或另一個帳號**打開 Security 分頁，要看得到「Report a vulnerability」按鈕。
11. 禁止任何人建立名為 `main` 的**標籤**（和分支同名的標籤會讓「main」指到別的東西）：**Settings → Rules → Rulesets → New ruleset → New tag ruleset**。名稱例如 `no-main-tag`；**Enforcement status** 選 `Active`；**Target tags → Add target → Include by pattern**，填 `main`（完整比對，不加 `*`；畫面要求完整參照時填 `refs/tags/main`）；規則勾 **Restrict creations** 和 **Restrict updates**；按 **Create**。一般版本標籤（例如 `v0.1.0`）不受影響。這條規則日後若被改動或刪掉，當成警訊，告訴 pm。
    選錯了：同一頁點進那個 ruleset 改好按 **Save changes**，或用頁面右上的選單刪掉再重建。

之後合併 pull request 前，「Files changed」裡有 `.github/` 的要特別看：那個 pull request 可以改掉檢查它的 workflow。
