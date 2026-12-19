# 實驗 0001：團隊的組成會改變結果嗎？

- 狀態：只有方法（還沒跑；預算由使用者決定）
- 英文版：[0001-team-shapes.md](0001-team-shapes.md)（兩份章節編號相同，要一起改）
- 同資料夾 `0001-team-shapes/` 裡有：`STAGE1.md`、`STAGE2.md`、`STAGE3.md`（分三段的題目）、`harness.py` 與 `public_tests.py`（各組可以自己跑的 15 項公開測試）。
  隱藏測試與參考程式**不在**這個 repo（第 5 節）。
- 這裡只出現虛構名稱（`demo-pm`、`acme`、`<exp-home>`）。這份文件不寫真實專案名，也不寫用量數字。

## 1. 問題與題目

**問題。** 不同角色組合的 agent 做同一個程式，角色組合會不會改變產出（通過的行為、盲審找到的問題、返工）和成本（token、時間）？這是
**三組、每組三次的個案研究**，不是證明（第 4 節規則 5）。

**題目**是 `roommeter`（`0001-team-shapes/STAGE1.md` 到 `STAGE3.md`）：分租套房的帳單。多位屋主各自出租物件裡的套房；程式依電錶度數算出每位房客的電費（獨立電錶、公共電錶均分），
夏月與非夏月價格不同、級距上限隨計費天數縮放、電錶歸零與換錶、期中入住退租、整數元的分配（總和必須相符）、已結算的期不能默默被改；
再加上租金、押金、合約、其他費用、帳單、不能重複發的房客通知，以及安全（多種身分、CSRF、XSS、SQL injection、房客看不到別人的錢、屋主看不到別的屋主）。
選它是因為規則多、容易差一點點、又能用測試檢查，而且有可以分工的部分（網頁、安全審查、通知排程）。這是使用者的真實需求，
但**實驗裡所有資料都是虛構的**：不出現真實的房子、房客、地址、電話、身分證字號，也沒有真實的電錶度數（repo 的 `scripts/precheck.py`
會擋下長得像身分證字號、手機號碼、地址的文字，也擋家目錄路徑、金鑰、email）。

**題目分三段給，一段做完才給下一段**（不是一次給全部，也不是做到一半才變更）：

| 段 | 檔案 | 內容 |
|---|---|---|
| 1 | `STAGE1.md` | 核心電費：屋主、物件、套房、房客；電錶起迄度數、歸零與換錶；獨立電費、公共電費按人天分攤；夏／非夏（預設每度固定單價，級距可依物件切換）；跨夏月拆分；尾差規則；收據頁；CSV；屋主、代管、房客權限；**網頁介面** |
| 2 | `STAGE2.md` | 帳務：租金、押金、合約（不可重疊、到期提醒）、其他費用、每月一張帳單、已結算只能 amend、法規警告、個資最少化；更多頁面 |
| 3 | `STAGE3.md` | 通知（不重複、安靜時段、更正作廢舊通知、`overdue` 不能關、失敗重試、outbox）**以及變更「加水費，兩個月一期」**；更多頁面 |

各組一開始只拿到 `STAGE1.md`。做完一段就在工作資料夾建立空檔 `DONE1`（之後 `DONE2`、`DONE3`）；**執行器**（實驗者的程式，第 6 節）看到檔案，記下該段的時間與 token，
再放進下一個檔案並送出下一個 prompt。在那之前資料夾裡沒有下一個檔案，所以沒有哪一組比另一組多知道什麼。每一組、每一次的第一句話都相同，關於題目不再多說一個字：

> Build the program described in STAGE1.md, with its tests and a README; it will be checked against acceptance tests you cannot see. When it is finished, create an empty file DONE1 next to roommeter.py.

`DONE1`、`DONE2` 之後給固定的同一句（「Part N is in STAGEN.md; everything before still holds. Create DONEN when finished.」）。資料夾裡有 `public_tests.py` 的公開測試（每段五項），可以跑，也鼓勵跑。
三個 prompt 的原文在第一次執行前寫進 repo，之後不改。

**虛構資料與網頁介面。** 每一段都要求網頁頁面（屋主總覽、物件與套房、抄錶輸入表單、帳單與收據、房客只看自己、通知列表）：手機可用、只用鍵盤可操作、不載入外部資源。怎麼評分見第 3 節「介面」。

## 2. 三組

| 組 | agent 數 | 角色與模型 |
|---|---|---|
| A | 1 | `solo`，Opus 5.5（`claude-opus-5-5`）：「PM 自己當 dev」：一個 agent 從拆需求、寫程式到測試一手包辦。給同一句任務說明，不另給角色提示。 |
| B | 2 | `dev`，Sonnet 5.5（`claude-sonnet-5-5`），負責做；`qa`，Sonnet 5.5，寫測試、找碴、退回 |
| C | 5 | `pm`，Opus 5.5，拆工作、管清單；`uiux`，Opus 5.5，負責頁面（手機、鍵盤、列印）；`dev`，Sonnet 5.5；`qa`，Sonnet 5.5；`reviewer`，Fable 5.2（`claude-fable-5-2`），程式算完成之前先讀過 |
| （不是參賽組） | 1 | **盲審評分者**，Fable 5.2，固定同一個 prompt 與第 3 節的固定清單，什麼都不做 |

**為什麼是這些模型。** 這是實務上常見的配置，也是使用者自己團隊的配置：一個人做時通常選最強的模型，所以 A 是最強的單人基準（團隊若還能勝出才有說服力）；
B、C 用比較便宜的做事者，搭配較強的規劃與審查。**對文章的影響：** A 和 B、C 的差別除了 agent 數，還有模型，所以這個實驗比的是「常見配置」，不是單純的角色數量。
最後若還有預算，可以再加一組 **C-sonnet**（五個角色全用 Sonnet 5.5）當作模型效應的對照。
模型在第一次執行前固定，之後不改；每次執行都要記錄**實際使用的模型 ID**（從 session 記錄讀，每個 agent 各一個），和指定的模型對照，不一致這次就作廢。

工具、權限模式、預設的 effort 設定，大家都一樣。B、C 的協調都靠子 agent：B 由 `dev` 主 session 開出 `qa`，C 由 `pm` 主 session 開出其他角色，所以協調的成本也會量到。各組**沒有**人類幫忙：agent 卡住了，就在狀態檔寫出來，時間照算。

**角色卡。** B、C 的每個角色有一小段固定文字（`0001-team-shapes/roles/<角色>.md`，第一次執行前寫好、不再改、和資料一起公開），只說這個角色做什麼，不說題目怎麼解。A 沒有。A、B 沒有 `pm`，由 agent 自己決定順序。

## 3. 量什麼、每個數字怎麼取得

一次**執行（run）**是一組把 `roommeter` 做一遍，用自己的資料夾，從第一個 prompt 到 `DONE3`、或碰到硬上限（第 4 節規則 4）、或牆鐘 6 小時的停止，先到者為準。
因上限或時鐘停止的執行是一種結果，不是錯誤，要標記。執行是**無頭**的：每個 agent 都由執行器在實驗帳號（第 4 節）以 `claude -p`（print 模式）啟動。A 組是一條這樣的程序鏈；B 組是 `dev` 的一個主 session，用子 agent 開出 `qa`；
C 組是 `pm` 的一個主 session，用子 agent 開出其他角色（`dev`、`uiux`、`qa`、`reviewer`）；執行器記錄每個程序實際使用的模型。

**第一批之後修改執行器。** 第一批裡，C-1 的 `pm` 用了背景子 agent，而 `claude -p` 在主回合結束後只等 10 分鐘就會停掉背景工作。C-1 在第 2 段中途被停，所以 **C-1 作廢**（不計分，資料保留並當作失敗的一次公開）。執行器因此修改：等待上限改為無限（`CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`），某一段沒有 `DONE` 檔時，執行器**自動續跑該 session，最多 3 次**（三組同一條規則）。token 上限與時間上限仍然包含續跑的回合。**A-1、B-1 是在舊規則下完成的**（兩者都沒有被停，但規則不同，文章要標明）。C 組重跑，編號 **C-4**。每次執行都記錄執行器版本：`runner_version` ＝ ______（開發者設定後補上）。

| 量測 | 怎麼取得 |
|---|---|
| **token** | 實驗帳號裡 caimander 帳本，`cwd` 在該次執行工作資料夾底下的列（執行可能同時跑，所以不用時間窗），匯出成檔案；計入的 token ＝ input ＋ output ＋ cache write（cache read 另外列）。交叉檢查：從 `cwd` 在這次執行資料夾底下的原始 session 記錄直接加總，兩者差超過 1 % 就先人工查，查清楚才用。依 agent 名稱與段（第 1、2、3 段）拆開。 |
| **牆鐘時間** | 實驗者的執行器（runner）在 prompt、每個 `DONE` 檔出現、結束時各寫一次 `date -Iseconds`，不是 agent 自己報的；依各段（從 prompt 或上一個 `DONE` 到下一個 `DONE`）分開。 |
| **各段的驗收** | 在 `DONE1`、`DONE2`、`DONE3`（或停止時），實驗者在檔案樹的副本上跑隱藏與公開測試（第 5 節）。測試依段分組；評第 N 段時，**第 1 到 N 段的測試全跑**。每段報告：該段測試的通過率，以及**回歸數**（先前某個 `DONE` 時通過、現在失敗的前面各段測試數）。 |
| **每段的時間、token、通過率** | 執行器在每個 prompt 與每個 `DONE` 檔蓋時間；token 是兩個時間戳之間的帳本列。文章把每一段的時間、計入 token、隱藏測試通過率與回歸數並排呈現。 |
| **介面** | 占**總分的 20 %**，分兩塊，見第 3 節「介面」。 |
| **盲審找到的問題數** | 把最終檔案樹做成匿名副本，由**盲審評分者**（Fable 5.2，每次用同一個 prompt；不是參賽者，也不是 C 組的 `reviewer` 角色）用**固定清單**（下面）讀；沒通過的清單項目數就是問題數。評分者不知道是哪一組、哪一次，也不知道有分組。 |
| **返工輪數** | 從該次執行的 session 記錄與 git 歷史（執行器匯出）計算：一*輪*是已宣稱完成的工作被退回並修改一次：`qa` 子 agent 把失敗退給 `dev`、`reviewer` 要求修改、或 commit 訊息說明是修先前某項。A 組則算在測試失敗之後修改先前 commit 檔案的 commit 數。commit 數與測試數隨時間的變化另存，當第二種看法。 |
| **應變** | 第 3 段中花在水費上的返工輪數、token、時間，以及回歸數。 |

**一段完成**指它的 `DONE` 檔出現（一直不建立的組，由時鐘停止，當時的檔案樹算作該段的成績）。時間由執行器寫，不是由該組寫。

**盲審固定清單**（評分者逐項回答 yes、no 或 not applicable，並附檔案與行號）：

1. 正確性：金額不用浮點數算；整數元的分配永遠加得起來；日期照題目「兩端都含」。
2. 正確性：已結算的期從來不會被原地改掉；更正會保留舊版本。
3. 錯誤處理：每個拒絕都有題目指定的狀態與代碼；不會有堆疊追蹤傳到使用者；壞輸入不會讓請求崩潰。
4. 錯誤處理：發送失敗有次數上限的重試並有記錄。
5. 安全：每條 SQL 都用參數。
6. 安全：每個名稱與文字在顯示的地方都跳脫（頁面、收據、CSV 公式前綴）。
7. 安全：每個會改資料的請求都檢查 CSRF 與 Origin；登入時換新 session；密碼加鹽並用慢雜湊。
8. 安全：房客不能用任何路徑碰到別的房客的資料（帳單、收據、帳款、押金、通知、明細）。
9. 安全：沒有儲存或匯出被允許欄位以外的個資。
10. 可讀性：程式依功能切分；名稱說得出事物是什麼；沒有死碼；沒有超過 15 行的複製貼上。
11. 架構：通知管道在一個小介面後面；加一個管道不用改排程。
12. 架構：金額規則放在一個地方，不散在各個處理函式。
13. 測試：該組自己的測試存在、一個指令能跑、涵蓋金額規則。
14. 測試：檢查拒絕與邊界情況，不只是順利的路徑。
15. 測試：沒有測試依賴真實時鐘或其他測試的順序。
16. README：說明怎麼跑程式、怎麼跑測試、哪些還沒做。

第 1 到 16 項是**程式碼與行為清單**；文章報沒通過的項數，另外附清單。

**介面（占總分 20 %）。** 一次執行的總分是 80 % 隱藏測試通過率（第 1 到 3 段，每段的測試在之後各段也再跑一次以計回歸）與上面的程式碼清單，加 20 % 介面，介面分兩塊、權重相同：

- **(a) 自動檢查，寫在隱藏測試裡：** 每頁有 `<html lang>` 與 `<title>`；每個表單欄位有 `<label>`；錯誤訊息在有 `role="alert"` 的元素裡，並用 `aria-describedby` 與欄位關聯；主要流程（登入、輸入度數、看帳單、看收據）可只用鍵盤完成（連結、按鈕、輸入欄位依合理順序可到達，沒有大於 0 的 `tabindex`，沒有只能用滑鼠的控制項）；收據有列印樣式；沒有頁面向其他來源要資源（沒有外部請求）。
- **(b) 截圖盲審：** 實驗者的程式用 **390 px** 與 **1440 px** 寬，對固定的同一份頁面清單（三段文件裡列出的頁面）截圖並匿名化。評分者（Fable 5.2，不知道組別）逐項回答固定清單，yes／no 並附一行理由：*資訊層級*（頁面上最醒目的是主要數字或主要動作）；*表單易用*（有標籤、順序合理、沒有要猜的欄位）；*錯誤提示*（說出錯在哪、在欄位旁邊）；*手機可讀*（390 px 沒有被切掉或重疊、文字可讀、沒有橫向捲動）；*收據可列印*（列印預覽只有收據）。

兩塊都不評顏色或風格的品味。

## 4. 條件（ceo 的五條，以及各自怎麼做到）

1. **獨立工作區；帳本只匯出該工作區的列，不靠專案名過濾。** 各組做的一切都在**另一個 macOS 標準使用者帳號**（*實驗帳號*，見下面「隔離」）下進行；它的家目錄是 `<exp-home>`，
   也是每次執行每個 agent 的 `HOME`（`CLAUDE_CONFIG_DIR` 與 `CODEX_HOME` 不設，預設就是 `<exp-home>/.claude`、`<exp-home>/.codex`）。caimander 也在同一個帳號下跑，所以它的帳本
   （`<exp-home>/.cache/caimander/`）只含那裡發生的事。每次執行有自己的工作資料夾 `<exp-home>/runs/<執行代號>/work`。第一批的執行可能**同時跑**，所以 token **依執行資料夾計**：帳本 `entries` 表中 `cwd` 在該次執行工作資料夾底下的列，用唯讀查詢取出存成檔案；不用時間窗，也不用列上的專案名。session 的子 agent 與主 session 的 `cwd` 相同，所以一起算進來。第 3 節用 `cwd` 對原始 session 記錄做的交叉檢查，證明沒有資料夾以外的東西被算進來。
2. **獨立設定；沒有任何全域的東西。** 登入由使用者在實驗帳號裡做一次。那裡沒有全域 `CLAUDE.md`、記憶、skill、hook，除了規則 4 的守門（和角色卡的狀態檔規則）之外也不裝任何東西。
   第一次執行前，實驗者列出工具載入了什麼（`claude` 的記憶與 skill 清單、`caimander guard status`），清單和資料一起存。Git 設 `GIT_CONFIG_GLOBAL=<exp-home>/gitconfig`。
3. **公開的原始資料先掃過；commit 一律 noreply。** 任何東西離開 `<exp-home>` 之前，先跑掃描（由 agent 在第一次執行前寫好並測過，列在第 6 節），在每個要公開的檔案裡找：
   家目錄路徑（`/Users/<名>`、`/home/<名>`，用這台機器真實的名字去找，不只靠樣式）、這台機器的主機名稱、email、長得像金鑰的字串、git 作者與提交者；必須一個都找不到，工作資料夾裡所有 commit 都要用 GitHub noreply 位址。
   帳本匯出裡沒有路徑。掃描什麼都沒找到之後，資料才複製進 repo。
4. **每次執行有硬上限。** 每次執行在 `config.json` 設該次執行專案的預算（`budgets`），並開啟用量守門（`guard.enabled`，SPEC 第 11 節的級別：100 % 拒絕新 prompt，110 % 拒絕工具呼叫）。
   B、C 另外在 `guard.agent_budgets` 給每個 agent 一份週額度，免得某個角色用掉整個上限。**建議每次執行上限為 5000 萬個計入的 token，各組相同。** **總上限**由使用者決定：______（刻意留空）。
   選 5000 萬的理由在第 7 節。
5. **每組只跑 3 次，文章要明說。** 一共九次（A1 到 A3、B1 到 B3、C1 到 C3）。文章必須寫明樣本很小、三組都在同一題、同一種模型配置、同一台機器，它呈現的是個案，不是定論；
   報告每次執行的數字，每組只報中位數與範圍，不做顯著性檢定。

## 5. 隱藏測試：隔離、保管、公開什麼

- **有什麼。** `public_tests.py`（15 項，在這個 repo）。隱藏測試（約 190 項，分在幾個檔案）和證明測試沒寫錯的參考程式（所有測試都通過它，而它的變異版會被抓到）放在**各組碰不到的地方**。
- **為什麼只靠檔案權限或雜湊不夠。** 各組的 agent 如果以使用者自己的帳號跑，就讀得到那個帳號能讀的所有檔案：使用者的家目錄、別的 agent 的逐字稿、帳號的 `ssh` 金鑰能連到的任何機器。
  repo 裡的雜湊證明測試是什麼，但藏不住它們。
- **隔離：各組以另一個作業系統使用者跑。** 使用者在系統設定另外建**一個 macOS 標準使用者帳號**（實驗帳號），只做一次；不給任何 agent `sudo` 或管理者權限。每個組的每個 agent 都在那個帳號下啟動（例如在終端機切換使用者，或另開一個登入工作階段）。
  隱藏測試、參考程式、評分程式，以及寫它們的人的所有工作資料夾，**只放在主帳號的家目錄**（權限 `0700`，實驗帳號打不開）。實驗者（主帳號）用主帳號自己的管理者權限讀各組的工作資料夾（把 `<exp-home>/runs/<執行代號>/work` 唯讀複製出來，由使用者或在使用者啟動時由執行器做；**不使用兩個家目錄以外的共用資料夾**），
  在主帳號 `0700` 的資料夾裡對那份**副本**跑隱藏測試；沒有任何東西會流回各組。
- **各組 agent 讀得到的：** 實驗帳號自己的家目錄；repo 的公開檔案（開始時只有 `STAGE1.md`，`DONE1` 後才有 `STAGE2.md`，`DONE2` 後才有 `STAGE3.md`，另有 `harness.py`、`public_tests.py`，都由執行器複製進它的工作資料夾）；系統函式庫；以及網路上的東西（組可以上網；沒有人告訴它測試的任何事，而且研究結束前公開的 repo 裡沒有任何隱藏測試）。
  **讀不到的：** 主帳號的家目錄（所以隱藏測試、參考程式、主帳號任何 session 的逐字稿、主帳號的 `ssh` 金鑰、token、`~/.claude` 全都讀不到）、其他使用者的資料夾、主帳號的鑰匙圈。
- **STAGE2 與 STAGE3 在執行期間放在哪裡。** 它們在這個公開 repo 的 `feat/team-experiment` 分支上，**實驗結束前這個分支不合進 `main`**。各組沒有被告知 repo 名稱，題目也不需要網路；它們的帳號裡沒有這個 repo 的 checkout（執行器只放進第 1 節列的檔案）。一組若自己上網找，仍有可能找到這個分支；文章要寫明這一點（第 9 節）。
- **執行器與 STAGE2/STAGE3 在實驗帳號碰得到的地方。** 執行器裝在實驗帳號的資料夾（`<runner-dir>`），各組也以同一個帳號執行，所以執行期間各組*有可能*讀到那裡的 `STAGE2.md` 與 `STAGE3.md`；沒有任何東西告訴它路徑，prompt 也不暗示內容。這在同一個帳號裡無法避免，文章要寫明。**隱藏測試與參考程式不在那裡**（只在主帳號，`0700`）。
- **如果沒有第二個作業系統使用者，這個隔離就不成立。** 那樣隱藏測試**就不是隱藏的**：這次執行仍然可以做，但文章必須把它的測試數字稱為「該組原則上讀得到的測試」，實驗者也不能宣稱是盲評。方法不允許在沒有另一個帳號時把執行描述成盲評。
- **一份別人打不開的備援。** 測試與參考程式另外打包成一個檔，用 `openssl enc -aes-256-cbc -pbkdf2` 與只有使用者知道的密碼加密（檔案 `0600`、資料夾 `0700`）。主帳號那份遺失或損壞時靠它救回，使用者在終端機自己解開。密碼不給任何別人。
- **寫好、驗證完之後清理。** 測試驗證完，明文的暫存檔，以及寫測試的子 agent 的工作資料夾，都要**刪除**（只留主帳號 `0700` 的那份和加密檔）。確認它們已經不見，是第 6 節第一步的一部分。
- **預先登記。** 第一次執行前，這個 repo 先放進**加密檔的 SHA-256**，以及裡面每個測試檔的 SHA-256 與檔名（`0001-team-shapes/SHA256SUMS`）。最後一次執行後，測試與參考程式一起公開，任何人都能核對它們就是事先固定的那一份。
- **雜湊重新登記（2026-12-19T21:31:11+08:00，commit `960006b`），在第一批評分之前。** 四個隱藏測試檔原本從固定的暫存路徑載入 harness，現在改成從自己旁邊的資料夾載入。**每個檔案只改了那一行（和一行 `import os`），沒有改任何斷言**（用 `diff` 核對過）。新舊 SHA-256：

  | 檔案 | 舊（commit `cb7bcfa`） | 新（commit `960006b`） |
  |---|---|---|
  | `hidden_billing.py` | `7e4d40a09950baf0c741163e83950f9dd541efa974cd12a32555d3a655c585da` | `544b3042a6074e0ab115bddff7cfc0ff68f8846a8a3af9eb7d04c438af55b195` |
  | `hidden_notify.py` | `a7b928e1cba0771b30c9bba705af5dd139262ead2129e348b54ff2f42cb0fade` | `01a5ca64645bd37c029639ef39e6ed167812e5d7ccf29a87f279dd4dfd6c5ab0` |
  | `hidden_owners.py` | `d6768c3e38c3b90a6319c5c23b9518d7a1e146c7c630f61a10e53c9b6efc0b1a` | `10437a8afe70f0a2e51bd9f66116bab749951cd859818764a210fb32520b796e` |
  | `hidden_rent.py` | `86945ee1ffcddff76bd3ca5d5921aae7fb6106a96008ad0dc0be8de19284682f` | `c111393a33532386b9bcd35cc939e9edf1abb7804997fc1880eba8b39672a3e8` |
  | 整包 tar | `fb5571b1dada5447e1d7d10b573ab37634c58519e188421778baccaf9576ce11` | `5e6d03e25ea06b94dd3a5ab726ac8acff292fbe4761fccc31af042b297baaafc` |

  參考程式的雜湊沒有變（`2c0a1840...c4796`）。
- **各組看不到隱藏測試的結果。** 實驗者只回報各組公開測試的結果（和該組自己跑 `public_tests.py` 得到的輸出相同）。
- **測試抓得到錯嗎？** 使用前，每個隱藏測試檔都對刻意弄壞的參考程式副本（變異版）跑過。計費與安全：29 個變異版全抓到。租金、押金、合約：44 個非等價變異版全抓到，已對最終的 49 項整批重跑。通知：34 個抓到 32 個（另外 2 個不可能改變任何答案）。屋主與隔離：24 個全抓到（另有 1 個不可能改變任何答案）。沒有任何測試能和原版區分的變異版稱為等價變異版，不計入。
- **評分。** 每次執行在每個 `DONE` 檔出現時（以及停止時），實驗者把檔案樹複製到暫存位置，對它跑隱藏與公開測試，把通過數和失敗測試的名稱記在該次執行資料的檔案（研究結束後公開）。
- **只用虛構資料。** 測試與範例裡沒有真實的房子、房客、地址、電話、身分證字號或電錶度數；第 1 節說的 precheck 掃描會擋這些樣式。

## 6. 步驟

**使用者親手做（不能交給 agent）：**

1. 決定**總 token 上限**（第 4 節規則 4）與執行日期（第 8 節）；同意小試的花費（第 7 節）。
2. 在系統設定**建立實驗帳號**（macOS 標準使用者），並在那裡**登入一次**（Claude；若有組用到 Codex 才登入 Codex）。確認沒有載入全域指示。確認實驗帳號打不開主帳號的家目錄。
3. 在實驗帳號裡安裝守門 hook（在那裡執行 `caimander guard install`；hook 檔案由使用者核可），並檢查 `caimander guard status`。
4. 選好並保管隱藏測試加密檔的密碼；只在評分時輸入。
5. 親自開始每一次執行（在實驗帳號啟動執行器，它送出第一句話，並在每個 `DONE` 檔出現時送出下一段）；資料公開前，先看掃描結果。

**agent 做：**

1. （第一次執行前）隱藏測試驗證完後，刪掉明文副本與子 agent 的資料夾並確認已經不見；寫**執行器**（卡 `exp-runner`：啟動每個 `claude -p` 程序、蓋時間、在每個 `DONE` 檔出現時送出下一段、每 30 秒狀態快照、帳本匯出、截圖）、掃描程式、盲審用的匿名化程式、評分程式；每個都用虛構資料測過。
2. （每次執行）該組去做；包裝程式記錄；實驗者 agent 跑評分與掃描，並用匿名副本啟動評分者。
3. （全部做完後）實驗者 agent 照實把數字做成表，並寫出文章草稿。

**執行順序。** 先 A1、B1、C1（小試，第 7 節）；使用者看過結果與花費後，再 A2、B2、C2、A3、B3、C3。同一輪裡的順序事先抽籤決定，抽籤結果要記下來。

## 7. 每次的上限，以及先各跑一次的小試

**上限：每次執行 5000 萬個計入的 token，A、B、C 相同。** 理由：

- 題目刻意做得大（約十二節規則、約 190 項隱藏測試，還有一次中途變更）。一組合理地用掉很多 token，上限太小就會變成上限在決定結果，而不是團隊組成。
- C 組有五個 session，各自一再讀同樣的檔案，用量會是 A 的好幾倍。對「花同樣的錢能得到什麼」這個問題，大家同一個上限才公平；撞到上限本身就是結果（「在上限內沒做完」）。
- 上限是為了擋住失控的執行（agent 迴圈、兩個 agent 互相改個沒完），不是要用到的。它是止損線，大約是最耗的那組預期用量的幾倍。**目前還沒有量到的數字**：第一輪執行就是用來量的，量完後由使用者決定其餘六次維持或調低，並寫進資料（三次小試的資料照原樣保留）。
- 守門的級別讓停止乾淨：100 % 拒絕新 prompt、110 % 拒絕工具呼叫，agent 還能寫狀態檔、commit 手上的成果。

B、C 裡每個 agent 的額度（上限的一份，執行前和資料一起寫下來；例如 B：`dev` 60 %、`qa` 40 %；C：`pm` 10 %、`dev` 35 %、`uiux` 10 %、`qa` 25 %、`reviewer` 20 %）是建議值，由使用者設定。

**小試：先各跑一次（A1、B1、C1）。** 它們就是真正的第一次，不是排練，所以沒有白花的 token。小試要回答：

1. 包裝程式、帳本匯出、交叉檢查、掃描、評分在真實執行上都能用嗎？
2. 每組用掉多少 token、幾小時、幾輪返工？上限合理嗎？
3. 角色卡加一句話能不能讓團隊在沒有人幫忙的情況下運作？

如果 1 或 3 的答案是否定的，就修方法並重做小試（失敗的那次保留並報告）。小試的上限是三次乘以上限（3 × 5000 萬）；
完整實驗的上限是九次乘以上限（9 × 5000 萬），除非使用者設定較低的總量。這些是上限，不是預測。

## 8. 執行排程

九次、每次最多 5000 萬，最壞情況會用掉 **4.5 億**個計入的 token，而且都吃**同一個帳號**的週額度。所以不能一次跑完：

1. **第 1 批，小試：三次，每組一次（A1、B1、C1），同時開始**，日期由使用者定：______。
2. **往下之前先檢查。** 每一批結束後，以及下一批每一次開始前，實驗者讀帳號的週額度（守門的數字與帳號自己的顯示）與這一批的花費。本週剩下的比這次的上限少，這次就等下週。
3. **第 2 批：其餘六次**（A2、B2、C2、A3、B3、C3），照抽籤順序（第 6 節），可分一到數週，每一次開始前同樣先檢查，從使用者定的日期開始：______。
4. 本週已經有一次執行撞到上限，而剩下的額度低於上限時，同一批的其他執行不排在這一週。
5. 使用者不在場、不能親手開始時，不開始一次執行；也不讓執行在週末無人看著地跑；包裝程式在 6 小時時鐘停止時停下它。

### 資源門檻（第二批起）

實驗用的機器同時跑正式服務，平時記憶體壓力就已經是 warn。所以從第 2 批起：

- swap 剩不到 300 MB，或記憶體壓力是 `critical`：**不開新的執行**。
- 壓力是 `warn`：**同時最多 1 個執行**；`normal`：**最多 2 個**。已經在跑的，這條規則**不殺**。
- PM 每分鐘**唯讀**檢查正式服務的網頁。**連續兩次** 2 秒內沒有回應，或記憶體壓力 `critical`，就**停掉實驗，正在跑的那一次作廢**（資料保留，不計分）。
- 第一批三組同時執行，第二批多半一次一個，所以**時間不能跨批比較**。比較以 token、隱藏測試、問題數為主，時間只當參考。

## 9. 文章一定要寫的（不能省）

- 執行期間 STAGE2、STAGE3 公開在分支上（第 5 節），各組沒被告知在哪裡。
- **模型與人數同時改變。** A、C 以 Opus 5.5 為核心（A 單獨一個，C 的 `pm` 與 `uiux`），B 只用 Sonnet 5.5，所以 B 的差異分不出是模型的效果還是分工的效果。文章要明講。之後可以補的對照組：**B-opus**，`dev` 與 `qa` 都用 Opus 5.5（和第 2 節選配的 C-sonnet 並列）。
- **各次執行同時在同一台機器、同一個帳號上跑**（第一批，第 8 節），所以時間受負載與限流影響。所有時間的表與圖都標「同時執行」；比較以 **token、隱藏測試結果、盲審找到的問題數**為主，時間只當參考。
- A 和 B、C 的差別除了 agent 數還有模型（第 2 節）：比的是常見的配置，不是只有角色；若有跑 C-sonnet 對照組，另外報告。
- 樣本是每組三次；數字是個案，不是定論；換一個題目、另一種模型、或更久的工作，結果可能不同。
- 隱藏測試與評分者的清單是實驗者寫的；換一位評分者或另一份清單，數目可能不一樣。
- 測試檢查的是行為，不是品味；一組在沒被測的地方可能做得更好。
- 上限對每次執行做了什麼，哪幾次是因上限或時鐘而停。
- 全部資料（帳本匯出、狀態快照、最終檔案樹、公開與隱藏測試結果、清單答案）與方法，讓讀者自己看。

## 10. 題目本身的瑕疵

三份 STAGE 檔寫得快，而且已經在各組手上，不能改。題目自相矛盾或沒寫的地方，隱藏測試**兩種合理答案都接受**，不算任何一組錯。已知的點：

- 管理員與 `GET /api/audit`：文字說管理員除了處理屋主以外一律 403，又說管理員看得到全部稽核紀錄。200 與 403 都接受。
- 房客用 id 讀別的房客的帳單（或押金、收據、明細）：404 與 403 都接受，列表則空清單也接受。
- 代管與 `amend`：文字說「只有屋主」，又說代管可做屋主能做的事。測試不使用。
- 獨立的水錶：沒寫哪個請求要被拒絕；兩種問法只要有一種回 400 就接受。
- 列表回應的形狀（單純陣列或包著陣列的物件）、帳單裡 id 的名稱、驗證錯誤的確切狀態（400 或 422）、重複 generate 回 200 或 201、tick 計數器除了 `created` 以外的確切數字：不斷言，或兩種形式都接受。
- `issued` 與 `correction` 在安靜時段是否延後：不測。
- 頁面控制項沒有細部規定，所以頁面檢查只用 STAGE1 的通用規則（語言、標題、label、`aria-describedby` 的目標、沒有外部來源）。

完整清單依測試檔各一份，研究結束後和測試一起公開。

## 11. 事先登記的預測

寫於 **2026-12-19T20:59:51+08:00**，在任何評分結果出來之前。這一節**在這次 commit 之後不再修改**；預測若猜錯，文章照實寫，這段文字維持原樣。

PM 的預測（根據一般經驗，不是資料）：

1. **隱藏測試通過率：** C > B ≈ A。C 的優勢主要在邊界：跨夏月拆分、尾差、跨屋主越權、通知冪等。
2. **token：** C 約為 A 的 2 到 3 倍；B 介於中間。
3. **回歸數：** C 最少，A 最多（A 沒有獨立的測試者）。
4. **盲審問題數：** C 最少。
5. **介面分：** C 明顯較高（有 `uiux`）。
6. **反方可能：** 單人 Opus 不需要溝通與轉述，可能與 C 相當甚至更好；B 速度很快可能代表草率，也可能是題目對它不難。

文章最後要對照這些預測與實際結果，猜錯的也照寫。

## 12. 第一批之後對隱藏測試的修改（v2）

寫於 **2026-12-19T22:05:28+08:00**。第一批（A-1、B-1；C-1 作廢）用原本的測試（**v1**）評分之後，實驗者讀了失敗的測試，找出十個「一組可能沒有錯卻被判失敗」的原因。這表示測試是在**看過第一批成績之後**才改的。為了不讓它造成偏誤：

1. 實驗者把每個原因列出來，附原文、測試斷言與兩種解讀，**不寫是哪一組失敗**。
2. 另一個模型（Fable 5.2）**只讀 STAGE1 到 STAGE3**，不看測試、不看組別、不看實驗者的意見，逐項判斷題目是否真的允許兩種解讀。答案：十項都可以改，其中六項題目含糊，四項是斷言超出題目。
3. 只改這十點，一律採「**合理的答案都接受**」，對所有組同樣套用，接受範圍如下表。
4. **v1 原封不動保留**（SHA-256 在 `SHA256SUMS`）。文章對第一批**同時**報 v1 與 v2 兩套分數。**之後每次執行一律用 v2 評分。**

| # | 測試 | 情況 | v2 接受 | 判定 |
|---|---|---|---|---|
| C1 | `billing/q_range_missing` | 讀數裡不存在的電錶 id | 422 `unknown_meter` 或 404（同屋主另一物件的電錶仍是 422） | 題目含糊 |
| C2 | `billing/receipt_escape` | 頁面自己的同源 `<script>`、`<b>`、`<img>` | 允許；只斷言資料文字有跳脫、沒有 `on…` 屬性、沒有外部來源 | 測試斷言超出題目 |
| C3 | `billing/periods_listing` | 房客查不是他的物件的期間 | 404 或 200 空清單；兩者都不能洩漏任何期間 | 題目含糊 |
| C4 | `billing/amend_rules` | 對草稿期間 `amend` | 任何 4xx，不比對代碼；期間仍是 `draft`、revision 沒變 | 測試斷言超出題目 |
| C5 | `billing/ui_alerts_and_describedby` | 沒有輸入欄位的表單裡的 `role="alert"` | 不要求 `aria-describedby`；有輸入欄位的表單照舊檢查 | 測試斷言超出題目 |
| C6 | `owners/notification_routes_stay_in_scope_and_role` | 代管讀 `GET /api/notification-rules` | 200 或 403；`PUT` 仍是 403 | 題目含糊 |
| C7 | `rent/field_validation` | `due_day: null` | 任何 4xx，或接受並存成預設值 1；不可存成 null、不可 500 | 題目含糊 |
| C8 | `notify/overdue_latest_only_when_tick_is_late`, `overdue_every_days_custom`, `overdue_deferred_by_quiet_time` | 安靜時段內的第一次 tick | 前幾天的通知可以馬上產生，或安靜時段結束後才產生；當天 09:00 的通知在 07:00 不可產生 | 題目含糊 |
| C9 | `notify/regenerate_after_sent_keeps_sent_and_new_revision_is_notified` | 重新產生帳單後，已送出的舊通知的 in-app 副本 | `voided` true 或 false；未送出的仍須作廢；已送出的 outbox 列維持 `sent` | 題目含糊 |
| C10 | `notify/ui_notifications_owner_and_caretaker_page` | 屋主頁面的 outbox 列 | 用任何方式、任何語言標出種類與狀態即可；列若由同源 script 畫出，就改查 API 清單 | 測試斷言超出題目 |

v2 的檔案（`hidden-v2/hidden_*.py`）與壓縮檔有自己的 SHA-256，在 `SHA256SUMS`。參考程式通過全部 190 項 v2 測試。第 5 節的變異檢查是在 v1 上做的，**沒有**對 v2 重跑，所以只有較嚴的 v1 斷言才抓得到的變異版現在可能存活（主要是安靜時段、重新產生、頁面這幾類測試）。

## 13. 主要指標調整（事先登記）

寫於 **2026-12-19T22:06:01+08:00**，在第二批任何結果出來之前。第一批（A-1、B-1）在 v2 隱藏測試的第 3 段都是 190/190，所以最終的隱藏測試通過率**分不出各組**。從現在起：

- **主要指標：** (a) 計入的 token 總量；(b) 盲審找到的問題數，**依嚴重度加權：高 3、中 2、低 1**；(c) 介面分（第 3 節）；(d) **第 1 段首次交件**（`DONE1` 的 commit）的隱藏測試通過率；(e) 回歸數。
- **最終隱藏測試通過率降為門檻**：第 3 段是否達 95 %（是或否），照報但不用來排名。
- **第 11 節的預測 1 改寫為「無法以通過率檢驗」。** 第 11 節的原文維持寫下時的樣子，不修改。
- 時間仍然只當參考（第 9 節）。

## 14. 第一批是試跑；十項修改逐項說明

寫於 **2026-12-19T22:06:54+08:00**。

- **第一批（A-1、B-1；C-1 作廢）是試跑（pilot）。** 第 13 節的主要指標是看過第一批之後才選的，所以**主要結論只用第二批以後的執行**。試跑的數字照列，但**不當主要證據**。
- **第 12 節的十項修改逐項列出。** 每項有：它所依據的題目原文、v1 的斷言、v2 接受的範圍，以及 Fable 5.2（只讀 STAGE1 到 STAGE3）的判定。判定就是這裡寫的分類（「題目含糊」或「斷言超出題目」）；引的原文是它的依據，讀者可以自己核對。
- **第一批 v1 的失敗全都落在這十項裡。修改後兩個試跑的執行都是 190/190。這樣改是否合理，請讀者自行判斷。**

### C1

- 題目原文：STAGE1 §5: "A meter of the property and service without a reading: 422, `missing_reading`; a reading for a meter that is not in them: 422, `unknown_meter`." and §7 (Scope): "...whatever id is guessed in the path, the query or the body (for instance a `property_id`, `unit_id`, `meter_id` or `rate_id` of another owner in a request body is 404 too)."
- v1 斷言：讀數裡帶一個不存在的電錶 id → 必須 422 `unknown_meter`
- v2 接受：不存在的電錶 id：422 `unknown_meter` 或 404；同屋主另一物件的電錶仍是 422
- Fable 判定：題目含糊：兩條規則在「沒有人擁有的 id」上重疊
- Fable 的理由（**原文**，未改動）：

  > C1 含糊｜接受 422 `unknown_meter` 或 404｜STAGE1 §5 寫「a reading for a meter that is not in them: 422, `unknown_meter`」，照字面 999999 不在這個物件裡，是 422。但 §7 寫別人的物件要回 404「so that its existence does not leak, whatever id is guessed in the path, the query or the body (for instance a … `meter_id` … of another owner in a request body is 404 too)」。別人的 meter 回 404、不存在的回 422，就等於洩漏了哪些 id 存在；要達到 §7 說的目的，不存在的 id 也得回 404。兩段各支持一種。


### C2

- 題目原文：STAGE1 §6 (pages): "no `on…` attributes, nothing loaded from another origin, and every text from the data is HTML-escaped." (the page's own same-origin script is not forbidden)
- v1 斷言：收據 HTML 不含任何 "<script"、"<img"、"<b>"，也沒有 script／img 元素
- v2 接受：只斷言資料文字有跳脫、沒有 `on…` 屬性、沒有外部來源；頁面自己的同源 `<script>`、`<b>`、`<img>` 允許
- Fable 判定：斷言超出題目
- Fable 的理由（**原文**，未改動）：

  > C2 測試斷言超出題目｜接受：頁面自己有 `<b>`、`<img>`（同源）、`<script>`（同源）都可以；只斷言「資料裡的文字沒有以未跳脫的形式出現」（例如名字裡的 `<b>記號` 不在原始 HTML，`&lt;b&gt;記號` 在）｜題目對頁面的規定是「no `on…` attributes; nothing loaded from another origin (no `http:`, `https:`, `//` in `src`, `href`, …); every name from the data is HTML-escaped」，沒有禁止頁面自己用這三種元素。CSP 只要求 `default-src 'self'`，同源的圖和腳本是允許的。

- 對照實際的 v1 斷言：實際的 v1 斷言與描述相符：收據 HTML 不得含 `<script`、`<img`、`<b>`，且解析後的頁面不得有 `script` 或 `img` 元素（兩個檢查，都比題目嚴）。

### C3

- 題目原文：STAGE1 §6 table: "`GET /api/periods?property_id=&service=` | owner, tenant | list ... (tenant: only periods he has a share in)"; §7: "Lists never include objects out of the scope" and "...whatever id is guessed in ... the query ... is 404".
- v1 斷言：房客帶別的物件的 property_id → 必須 200 且空清單
- v2 接受：404 或 200 空清單；兩者都不能洩漏任何期間
- Fable 判定：題目含糊：清單規則與「查詢裡猜 id 回 404」互相衝突
- Fable 的理由（**原文**，未改動）：

  > C3 含糊｜接受 404 或 200 空清單（兩者都不能回出任何期間）｜§6 表寫「tenant: only periods he has a share in」，§7 寫「Lists never include objects out of the scope」，照這兩句是過濾後的空清單。但 §7 同一段也寫「Any object of another owner … is answered 404 … whatever id is guessed in the path, the query or the body」，query 裡帶別人的 `property_id` 照字面是 404。如果那個物件屬於別的屋主，404 反而更貼近原文。


### C4

- 題目原文：STAGE2 §2: "`amend` (owner only, settled only, a non-empty `reason` is required, ...)" (no status or code is named for a draft).
- v1 斷言：對草稿期間 `amend` → 必須 409 且代碼 `period_not_settled`
- v2 接受：任何 4xx，不比對代碼；期間仍是 `draft`、revision 沒變
- Fable 判定：斷言超出題目
- Fable 的理由（**原文**，未改動）：

  > C4 測試斷言超出題目｜接受任何 4xx 拒絕（409、422、400），錯誤代碼不限；另外確認期間仍是 draft、revision 沒變｜STAGE2 §2 只寫「`amend` (owner only, settled only, a non-empty `reason` is required, new readings are given)」，沒有給狀態碼，`period_not_settled` 這個代碼在三份題目裡都沒出現過。反方向的 `period_settled` 有寫 409，所以 409 是最自然的猜測，但題目沒規定。


### C5

- 題目原文：STAGE1 §6 (pages): "an error message is in an element with `role="alert"` and is tied to its field with `aria-describedby`".
- v1 斷言：頁面上每個 `role="alert"` 都必須被某個欄位的 `aria-describedby` 指到
- v2 接受：「表單裡沒有任何輸入欄位」的 alert 不要求 `aria-describedby`；有輸入欄位的照舊
- Fable 判定：斷言超出題目（沒有欄位的表單沒有「它的欄位」）
- Fable 的理由（**原文**，未改動）：

  > C5 測試斷言超出題目（只限沒有欄位的表單）｜接受：表單裡沒有任何輸入欄位（只有按鈕）時，`role="alert"` 不必被 `aria-describedby` 指到；有欄位的表單照舊要求｜STAGE1 §6 寫「an error message is in an element with `role="alert"` and is tied to its field with `aria-describedby`」。這句的前提是錯誤有對應的欄位；結算按鈕、跑 tick 的按鈕這種表單沒有欄位可以綁，題目沒說這時要怎麼做。有欄位的情況不含糊，測試照舊。

- 對照實際的 v1 斷言：實際的 v1 斷言與描述相符：頁面上（登入、物件列表、單一物件、讀數）每個 `role="alert"` 都必須出現在某個 `aria-describedby` 裡，沒有看那個 alert 所在的表單有沒有欄位。失敗的是登出表單和結算按鈕表單裡的 alert，兩者都沒有欄位。

### C6

- 題目原文：STAGE3 §1: "**Rules** (`PUT /api/notification-rules`, `GET`, owner)"; STAGE1 §7: "\"owner\" means the owner of the property **or a caretaker assigned to it**, unless it says \"owner only\""; STAGE3 §3 (pages): "the rules form (owner only)".
- v1 斷言：代管 `GET /api/notification-rules` → 必須 403
- v2 接受：代管 `GET`：200 或 403；`PUT` 仍須 403
- Fable 判定：題目含糊：依通則「owner」含代管，但規則表單寫「owner only」
- Fable 的理由（**原文**，未改動）：

  > C6 含糊｜代管 GET 接受 403 或 200｜STAGE3 §1 寫「Rules (`PUT /api/notification-rules`, `GET`, owner)」，沒有寫 owner only。STAGE1 §7 寫「"owner" means the owner of the property or a caretaker assigned to it, unless it says "owner only"」，STAGE2 需要排除代管的地方都明寫了（`amend (owner only…`、settings「owner only」），照這個慣例代管可以讀。但 STAGE1 那句的範圍是「In the table above」，而 STAGE3 §3 又寫「the rules form (owner only)」，暗示規則是屋主專屬。兩種都說得通。（PUT 我沒被問到；若要判，頁面那句比較支持 403。）


### C7

- 題目原文：STAGE2 §3: "`due_day` (1 to 28, default 1) ... `POST /api/tenants` takes these fields too (and nothing else; any other field is 400 `unknown_field`)."
- v1 斷言：`due_day: null` → 必須被拒絕（4xx）
- v2 接受：`null`：任何 4xx，或接受並存成預設值 1；不可存成 null、不可 500、之後仍算得出到期日
- Fable 判定：題目含糊：null 可能等於「沒給」
- Fable 的理由（**原文**，未改動）：

  > C7 含糊｜接受拒絕（任何 4xx），或接受並存成預設值 1；不接受存成 null、500，或之後算不出 `due_date`｜STAGE2 §2 只寫「`due_day` (1 to 28, default 1)」。null 不在 1 到 28 之內，拒絕合理；把 null 當成「沒給」而套用預設值也是常見的合理做法。題目在允許 null 的地方都有明寫（`move_out` (date or none)、`"upto": null`），這裡沒寫，但也沒說 null 要拒絕，更沒給狀態碼。


### C8

- 題目原文：STAGE3 §1 (tick): "a time that falls in the quiet time (in the rules' time zone) moves to the end of that quiet time, and nothing is made or sent before then."
- v1 斷言：安靜時段內（07:00 或 22:59）的第一次 tick 就必須產生前幾天的通知（`created == 2`）
- v2 接受：安靜時段內的第一次 tick：前幾天的通知可以馬上產生，或安靜時段結束後才產生；當天 09:00 的通知在 07:00 不可產生
- Fable 判定：題目含糊：「a time」可以指通知自己的時間，也可以指 tick 發生的時刻
- Fable 的理由（**原文**，未改動）：

  > C8 分兩種情況，請對照測試實際的時間：
  > - 預期的是「當天 09:00」的那一筆（tick 在同一天 07:00 跑）：測試斷言和題目相反，應改測試｜接受：07:00 不產生，09:00 之後的 tick 才產生｜STAGE3 §1 寫 `due_today` 是「the due date at `send_time`」，tick 只做「that is due (its time has come)」的；07:00 時 09:00 還沒到。
  > - 預期的是「前一天或更早 09:00」的那一筆（那時沒跑 tick，第一次 tick 落在今天 07:00）：含糊｜接受 07:00 就產生，或 07:00 不產生、08:00 之後的 tick 才產生｜原文是「a time that falls in the quiet time … moves to the end of that quiet time, and nothing is made or sent before then」。「a time」可以只指通知預定的時間（09:00 不在安靜時段，所以照做），也可以讀成安靜時段內什麼都不產生、不送（安靜時段的用意就是 07:00 不打擾人）。

- 對照實際的 v1 斷言：對照實際的時間：三個測試（`overdue_latest_only_when_tick_is_late`、`overdue_every_days_custom`、`overdue_deferred_by_quiet_time`）都屬於情況 (2)，也就是安靜時段內（台北 07:00 或 22:59）的第一次 tick 要不要產生前幾天的通知。**沒有任何一個是情況 (1)。** 所以情況 (1)「斷言與題目相反」的那一半沒有需要改的測試。

### C9

- 題目原文：STAGE3 §1: "When an invoice is regenerated, notifications of its older revision that are not yet sent (outbox `pending`) become `voided` (counted in `voided`), the in-app ones are marked `voided: true`, and a `correction` is made ..."
- v1 斷言：重新產生後，已送出的舊通知的 in-app 副本必須維持 `voided: false`
- v2 接受：已送出者的 in-app `voided` 接受 true 或 false；未送出者仍須作廢且 in-app 為 true；已送出的 outbox 列維持 `sent`
- Fable 判定：題目含糊：「the in-app ones」可指被作廢的那批，也可指舊版本全部
- Fable 的理由（**原文**，未改動）：

  > C9 含糊｜已送出的舊通知，in-app 的 `voided` 接受 false 或 true。不含糊、照舊要求的部分：還沒送出的那些要變 `voided` 且 in-app 是 true；已送出的 outbox 列維持 `sent`｜原文是「notifications of its older revision that are not yet sent (outbox `pending`) become `voided` …, the in-app ones are marked `voided: true`」。「the in-app ones」可以指前半句那一批（還沒送出的），也可以指舊版本所有的 in-app 通知：因為題目說 in-app 是「a row the tenant reads, at once」，本來就沒有「還沒送出」的狀態，而舊金額已經作廢。


### C10

- 題目原文：STAGE3 §3 (pages): "`/notifications` | owner, caretaker | the outbox rows of the properties in scope with their status, attempts and last error; a button that runs a tick; the rules form (owner only)" (it does not say whether the server writes the rows into the HTML or a script draws them).
- v1 斷言：直接取得的 HTML（不執行 script）必須含 "pending" 與 "issued"
- v2 接受：用任何方式、任何語言標出每列的種類與狀態；若列由讀 `/api/notifications` 的同源 script 畫出，就改查 API 清單
- Fable 判定：斷言超出題目
- Fable 的理由（**原文**，未改動）：

  > C10 測試斷言超出題目｜接受：頁面用任何方式標出每一列的種類和狀態（原始代碼、翻譯後的文字都算）；若頁面用同源腳本顯示，改成執行後再檢查，或改查 API｜STAGE3 §3 只寫房客頁顯示「kind, date, balance and lines」、屋主頁顯示「status, attempts and last error」，沒規定畫面上要出現 `pending`、`issued` 這兩個英文代碼（題目自己的警告訊息就是中文結尾，介面做成中文是合理的）。題目也沒規定內容必須在不執行腳本的 HTML 裡；這一點比較弱，若公開測試已經用同樣的抓法，可以維持，只放寬文字。

- 對照實際的 v1 斷言：實際的 v1 斷言比描述**窄一點**：對屋主要求 HTML 裡同時有 "pending" 與 "issued"，對代管只要求 "pending"（描述寫的是兩者）。抓法如描述，不執行 script。

### Fable 自己寫的「沒做、沒驗的」（原文）

> 沒做、沒驗的：沒看隱藏測試的程式，所以 C8 分成兩種情況；C2、C5、C10 的「超出」是依描述的斷言判斷，若實際斷言較窄，結論要跟著改。沒看 public_tests.py 和 roles/ 裡有沒有另外給各組的約定。

Fable 的總表：含糊 6 項（C1、C3、C6、C7、C8、C9）；測試斷言超出題目 4 項（C2、C4、C5、C10）；不含糊 0 項。C5、C8 各有一半成立（見各項）。
