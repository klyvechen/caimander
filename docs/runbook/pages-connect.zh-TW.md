# 把網站接上 Cloudflare Pages（手機步驟，給擁有者）

**按下「連接並部署」（Save and Deploy）＝公開。** pages.dev 網址任何人都打得開，搜尋引擎會被要求不要收錄（`noindex`），但那不是存取限制。

## 先看：這一版長什麼樣

截圖由 pm 用私人頁面給你。

## 會公開的內容（中英兩版）

- 首頁、「caimander 是什麼」、FAQ、安裝、參與貢獻、找不到頁面的 404。
- 工作流程：清單與 `software-squad`。
- 文章：清單、roommeter 實驗、**決策文章**（`decision-placement`：試算，數字由假設算出，不是實驗）。
- 給程式讀的檔：`llms.txt`、`llms-full.txt`、各頁的 `.md`、`workflows/index.json`、`sitemap.xml`、`robots.txt`，以及分享用的圖 `og.png`。
- 不會放上去：程式原始碼與設定（`site-live` 分支只有建置好的網頁）。repo 本身原本就是公開的。

## 開始前

- pm 回覆「可以接了」（代表 `site-live` 分支已經推上去）。沒有這個分支就不要做。
- 預覽分支開著（使用者 2026-12-29 決定）：推上這個 repo 的其他分支也可能得到公開的預覽網址，內容是那個分支的檔案原樣（未實測）。依官方文件（未實測）：預覽網址任何人打得開、帶 `noindex`；fork 開的 PR 不會有預覽；一般分支的預覽沒有我們的 CSP 標頭（`_headers` 只在打包出的網站裡）。
- Cloudflare 與 GitHub 帳號都開了兩步驟驗證。
- 之後每一段做完，順手用手機打開網址看一下首頁、安裝頁和一篇文章（手機的 Safari 我們沒有自動測過）。
- 用手機瀏覽器開 Cloudflare 後台；畫面太窄就切「電腦版網站」。

按鈕名稱查自官方文件（2026-12-28），**沒有實際操作過**。標「未查證」的是文件沒寫清楚的。畫面和這裡不一樣就停，截圖給 pm。

## 第一段：只接 repo，拿到 pages.dev 網址

| # | 做什麼 | 看到什麼才算好 |
|---|---|---|
| 1 | 左側（手機上看不到左欄就點左上選單，或切電腦版；未查證）**Workers & Pages** → **Create application** → 頁面**最下面**的 **Get started**（或 **Continue to Pages**）連結。Cloudflare 會推薦另一種「Workers」的做法，**不要用那個**。 | 出現 **Import an existing Git repository**。 |
| 2 | 按 **Import an existing Git repository** → **GitHub**。 | 跳到 GitHub 的安裝畫面。 |
| 3 | 在 GitHub 選 **Only select repositories**，只勾 `caimander`。**按安裝之前先把權限那一頁截圖。** | 只有一個 repo 被選。 |
| — | **停的條件：** 不能只選一個 repo；或要求的權限超出「讀程式碼與基本資料、寫入部署／檢查結果／PR 留言」（這份清單未查證，Cloudflare 文件沒有列出權限）。特別是出現組織管理、成員、密鑰、Actions 設定時。停下來，截圖給 pm。 | |
| 4 | 回到 Cloudflare，選 `caimander` → **Begin setup**。 | 標題 **Set up builds and deployments**。 |
| 5 | **Project name** 填 `caimander`（被用掉就換一個，告訴 pm）。**Production branch** 選 `site-live`。 | 下拉選單裡有 `site-live`。沒有就停。 |
| 6 | Framework preset 不要選任何框架（選項名稱未查證，通常是 None）。**Build command** 留空。**Build output directory** 填 `/`（填 `/` 未查證；欄位不接受就留空白，並告訴 pm）。不要加環境變數。 | 三格如上。 |
| 7 | 按 **Save and Deploy**。**這一下就公開了。** | 部署成功，出現 `https://<專案名>.pages.dev` 網址。 |
| 8 | 專案 → **Settings** → **Build** → **Branch control**：**Production branch** 是 `site-live`；預覽分支**不關**（不要改成 None）。投稿預覽做好後會再請你改成 **Custom**、只含 `preview/*`。 | 存檔後 Production branch 仍是 `site-live`。 |
| 9 | 回 pm「接好了」和 pages.dev 網址。**先不要綁網域。** | pm 跑完檢查（上線清單 J 節 Q1–Q4）回「可以綁」。 |

## 第二段：綁 caimander.com（pm 回「可以綁」之後才做）

`caimander.com` 要已經是同一個 Cloudflare 帳號裡的網域（名稱伺服器指向 Cloudflare）。不是的話停下來告訴 pm。

| # | 做什麼 | 看到什麼才算好 |
|---|---|---|
| 1 | 專案 → **Custom domains** → **Set up a custom domain** → 填 `caimander.com` → **Continue**，照畫面確認。 | 狀態變成啟用（Active；狀態字樣未查證）。Cloudflare 自己建 CNAME 紀錄。 |
| 2 | 網域的 **SSL/TLS** → **Edge Certificates** → 開 **Always Use HTTPS**。 | `http://caimander.com` 會跳到 https。 |
| 3 | 網域的 **Security** → **Settings** → **Email Address Obfuscation** 關。 | 開關是 Off。 |
| 4 | 網域的 **Speed** → **Settings** → **Content Optimization** → **Rocket Loader** 關。 | 開關是 Off。 |
| 5 | 帳號的 **Web Analytics**：清單裡有 `caimander.com` 就按 **Manage Site** → **Disable**。Pages 專案的 **Metrics** 裡的 Web Analytics **不要按 Enable**（怎麼關掉已開的，未查證）。 | 沒有任何一處是啟用。 |
| 6 | 回 pm「綁好了」。 | pm 跑完 R1–R3，再請你用手機看 R4 的四頁：中文首頁、英文首頁、安裝頁、一篇文章。 |

**出問題要收回：** 先到網域的 **DNS** 刪掉指向 pages.dev 的那筆 CNAME，再到專案的 **Custom domains** 移除網域。順序不能反。pages.dev 網址仍然公開；要整個撤下只有你能做（pm 沒有 Cloudflare 權限）：上面兩步做完後，到專案的 **Settings** 最下面刪除專案（按鈕名稱未查證）。只是想換回上一版內容，找 pm。

## 限制（請知道）

- 有這個 repo 寫入權限的 agent，技術上可以直接推 `site-live` 改你的網站。「fable 和 ceo 都 OK 才推」是做事的約定，**系統擋不住**。
- 用 Git 整合建的專案，之後不能改成手動上傳。
- `main` 的推送不會發佈網站；只有 `site-live` 更新才會。
