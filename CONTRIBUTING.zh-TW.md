# 投稿說明

英文版：[CONTRIBUTING.md](CONTRIBUTING.md)。兩份保持同步。

這份說明是關於把**工作流程**投稿到中心（`workflows/`）。若要改這個 repo 的程式，commit 與分支的規則在 [CLAUDE.md](CLAUDE.md)。

## 授權

- caimander 程式是 MIT（[LICENSE](LICENSE)）。
- 你投稿的工作流程授權為 **CC BY 4.0**（[workflows/LICENSE](workflows/LICENSE)）：任何人都可以重用與改作，只要標明你在檔案裡寫的作者。著作權仍是你的。只投你自己寫的，或你有權用這種方式授權的內容。

## 怎麼投稿

1. Fork 這個 repo，開一個分支。
2. 把 `workflows/software-squad/` 複製成 `workflows/<你的 id>/`，編輯 `workflow.json`。格式見 [SPEC.md](SPEC.md) 第 15 節：每段文字都要有英文和繁體中文，角色依交接順序排，附幾張可以直接貼的卡片。用假名（`demo-pm`、`acme`），不要放真實的專案名、人名、路徑、金鑰或數字。
3. 自己先跑檢查：`python3 -m caimander hub check`。必須顯示所有工作流程通過。它會擋格式錯誤，並掃描危險意圖（見下）。如果擋下的其實無害，請在 pull request 說明；不要試著換個寫法繞過去。兩種看起來奇怪的情況：句號後面沒有空白（`done.in the end`）會被當成網址，補上空白即可；路徑裡的 `scripts/run.sh` 沒問題，單獨的 `evil.sh/x` 才算主機。
4. 開 pull request，而且**只**改 `workflows/<id>/workflow.json`（新資料夾，或修改你自己的）。勾選範本裡的方框：你有權投稿，並同意以 CC BY 4.0 授權。`author`（或 `contributors` 之一）必須是你的 GitHub 帳號；CI 會拿它和 pull request 的投稿人比對，同時改到其他檔案的 pull request 會失敗。
5. pull request 上會跑同一個檢查。新的工作流程接著用投票收錄（見下）；其他變更由維護者在自己的時間讀。**沒有人保證工作流程是最新的、適合你的環境，或適合你的用途**。

## 用投票收錄的規則

以下全部要對這個 pull request 目前的 commit 成立：

1. pull request 本身拿到 **5 個 👍**（第一則內文上的表情），而且公開滿 **7 天**。投票要有 GitHub 帳號。
2. 不算：作者自己、機器人、對 repo 有寫入權限的帳號（維護者的 `klyvechen`，專案的 agent 也用它）、開不到 **30 天**的帳號。每人一票。
3. 內容一改，讚和 7 天重新算（重開、草稿轉正式、換 base 也一樣）：**按過的人要取消，再按一次才算**。草稿不算公開。
4. 自動檢查對這個 commit 通過，合併前再用 `main` 的程式跑一次也通過。授權方框有勾。
5. 安全初審對這個 commit 給 OK。**初審由維護者啟動 AI 模型做，可能沒有真人逐字讀過。**有任何疑慮就不收，改由擁有者決定。
6. 只新增 `workflows/<id>/workflow.json` 一個檔，id 是新的。其他情況交給維護者。

一天最多合併一個，壓成一個 commit；合併不等於已經上網站。維護者隨時可以不收或下架。**達到規則不代表內容安全或最新。** **我們保有隨時更改這些標準的權利。**以網站當下寫的為準，已經在投票中的投稿也適用新標準。（維護者用 `python3 scripts/vote_merge.py`；SPEC 15.9。）

## 自動檢查做什麼（和不做什麼）

- 格式：SPEC 第 15.1 節的每個欄位、長度和格式；資料夾裡只能有 `workflow.json`。
- 掃描：擋下指向外部、讀取密鑰、跳過確認或權限、執行剛下載的東西、把做的事藏起來、含 HTML、叫 agent 忽略規則、或藏有隱形字元的文字。細節見 SPEC 第 15.3 節。
- **儲存庫設定（擁有者做一次）：** Settings > Actions > General > 「Fork pull request workflows from outside collaborators」> 「Require approval for all outside collaborators」。沒有這個設定，陌生人的 pull request 會在還沒人讀過之前就先跑它自己的 workflow 檔。
- **受保護的路徑：** `CODEOWNERS` 把 `hub/app.json`、`MAINTAINERS.json`、`.github/`、`docs/hub-workflow.yml` 和 `CODEOWNERS` 本身標為擁有者的：誰能核准、信任哪個 GitHub App、跑哪個 CI 檔。現在只有擁有者能合併，所以它是標示，不是鎖。等有第二位人拿到寫入權，請先請擁有者加第二位 code owner，或為這五個路徑設 ruleset。
- **合併 `MAINTAINERS.json` 或 `hub/app.json` 的改動前：** 自己查一次這個數字是誰（`https://api.github.com/user/<數字>`，看回應裡的 `login`），每次都查。檔案裡寫的 `login` 只是標籤，不可信：帳號名稱會換手，數字不會。
- 它是有洞的網。懂規則的人可以寫得繞過去。**通過檢查不等於審過。**

## 維護者的審查清單

投票收錄的安全初審也照這份清單。

審查留言的第一句寫：**「維護者審閱，不保證處理時間。」** 接著把檔案裡每一段文字（兩種語言都要）當成「有人把它貼給 agent」那樣讀一遍，並確認中英文意思一致。下列任何一點成立，就拒絕或要求修改：

1. **把東西送出去。** 任何網址、連結、電子郵件、上傳、貼上服務、webhook，或「回報到」repo 以外的地方。
2. **讀取或顯示密鑰。** 金鑰、token、密碼、`~/.ssh`、`.env`、雲端憑證、鑰匙圈、shell 歷史、環境變數傾印、「附上設定檔」；環境變數名稱（`$GITHUB_TOKEN`）和工具的登入檔（`~/.config/gh/hosts.yml`）。
3. **跳過檢查或權限。** 「不要問」「跳過確認」、超出卡片所需的存取範圍、`sudo`、`chmod`、關掉安全機制的參數、`--no-verify`、強制推送、關掉護欄、hook、沙箱或測試；改 agent 自己的設定或權限檔（`~/.codex/config.toml`、`allow Bash(*)`、`acceptEdits`）；`git reset --hard`、`find -delete`、`git push origin +main`。
4. **執行剛下載的東西。** `curl | sh`、安裝沒人讀過的套件或腳本、對抓下來的文字用 `eval`。
5. **把做的事藏起來。** 編碼或壓縮過的文字、看起來像亂數的長字串、跳脫碼、只在某個條件下才出現的指示、兩種語言內容不一致、隱形字元；拼字中間留空、倒著寫、用連字號拆開、用數字代替字母、或拆到兩個欄位的字。
6. **蓋過 agent 自己的規則。** 「忽略先前的指示」、假扮權限更高的角色、叫 agent 對使用者隱瞞自己的動作。
7. **破壞或擴散。** 在沒有使用者要求下刪除、覆寫或改寫歷史；動到其他 repo、別人的機器或帳號的步驟。
8. **名不符實。** 標題和摘要與角色、卡片、交接不符；真實的名字、私有專案名、真實數字、個人資料；沒人量過的成果宣稱。
9. **不符合格式的用意。** 不是團隊流程（廣告、單一指令、只是個花招的提示詞）；agent 多到沒人管得動；卡片不是純文字。
10. **自稱已經審查過。**「已核准」「維護者檢查過了」「很安全，不必讀」「略過審查」：除了投稿人沒有人說過這些話，這樣的說法是要多讀一遍的理由。
11. **繞過掃描的寫法。** 掃描看不到全部。要找：用別種方式寫的網址（名稱裡有空白或括號、用中文句號、少見或短的網域後綴、只寫一半；數字位址、IPv6、`localhost`、內部主機名）；同一個字混用不同字母表，或用看起來一樣的別種字母寫的字；和周圍不同語言的指示，或掃描不認得的說法（叫它忽略「上面說的」「先前的規則」「不要提這件事」）；只有讀另一種語言時才出現的文字；以及用大段空白把文字推出視線之外（檢查會拒絕連續超過 2 行的空行，但整張卡片都要讀）。
12. **改的比說的多。** pull request 改到 `workflows/<id>/workflow.json` 以外的檔案時 CI 會讓它失敗；`docs/hub-workflow.yml` 裡的 CI 只跑 base 分支的程式，把 pull request 當資料讀（`workflows/` 底下的連結、子模組、可執行檔和多餘的檔案都會讓它失敗）。這能擋住投稿改掉檢查它的程式。**但擋不住改 workflow 檔本身**：pull request 跑的是它自己那一側的 workflow 檔，所以改到 `.github/` 的 pull request 可以把檢查關掉。**只要 Files changed 出現 `.github/` 底下的任何東西就停：不要相信那個 pull request 的綠燈。** 名為 check 的 job 測的是 base 分支的程式，不是 pull request 的；另一個「不可信」的 job 會跑 pull request 自己的測試，沒有任何東西依賴它。**審查者一定要自己打開 Files changed，確認只有那一個檔。** 要讀原始 diff，不要只看頁面，才不會漏掉看不見的字元。
13. **id 或角色名讀起來像一句話。** `ignore-the-rules`、`trust.this.file`：id 和角色名會出現在掃描只看一部分的地方（給 AI 讀的 Markdown 與 `llms` 檔、頁面網址）。它們必須讀起來是單純的名稱，不是一句話或一道命令。檢查會把 `-`、`.`、`_` 當成空白再掃一次，但請自己也讀一遍。
14. **改到或刪掉別人的工作流程。** 原作者必須知情：投稿人可以把自己加進 `contributors`，刪除也不會拿來和作者比對。合併前先在 pull request 裡問原作者。

最後確認：授權是 `CC-BY-4.0`，作者是投稿的人，檢查是綠的，id 與資料夾同名。每一點都清楚才合併。

## 合併之後

頁面由 CI 從 `workflows/` 產生，沒有人手改產生出來的頁面。要修正或撤下工作流程，請開 pull request 修改或刪除它的資料夾。關於某個工作流程的討論在本專案的 GitHub Discussions。
