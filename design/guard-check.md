# 守門與主廚畫面：用實際渲染檢查（卡 guard-board）

這份記錄用 guard-core 實際渲染出來的頁面檢查守門顯示的結果，也說明主廚相關畫面的設計，最後列出要 dev 改的地方。守門各級別的設計本身見 feat/guard-board 的 `design/guard.md`，這裡不重複。

## 1. 怎麼重現

```
python3 design/render_guard.py [輸出目錄]
```

這支腳本用虛構資料（acme-web、orbit-ml、kiwi-docs、lab-notes、pixel-app）呼叫 `board.render_board` 和 `board.render_project`，中英兩語各輸出一份看板、一份守門資料過舊的看板，以及每個專案的專案頁，共 16 個檔。它不讀這台機器上的任何資料。

資料涵蓋所有級別：

- **卡片：**ok、warn、hold、stop、none，以及一張「（agent 自訂）」的卡。
- **專案：**ok、warn、hold、stop、none。
- **過舊：**stale 另外輸出看板和專案頁各一份。

我在 1440px 和 390px（手機直式）兩種寬度截圖檢查過，中英文都看了；rebase 到 guard-core 8fef8e2 之後重新渲染再看一次。

主廚的部分現在由 `board.py` 直接輸出（chef-budget-bar，main 0f17c34），`chef_mock()` 已刪掉。假資料裡的卡帶 `"from": "chef"`，`Usage` 帶主廚的 `agents`、`agent_budgets`、`agent_projects`；另外輸出 `<lang>-p-acme-web-chef-warn|hold|stop.html` 三頁看主廚額度條的各級別（ok 在每個專案頁，stale 在 `p-acme-web-stale`）。

## 2. 檢查結果與這次的修正

這次只改 `caimander/board.css`，沒有改 Python。

| 看到的問題 | 修正 |
|---|---|
| 級別符號（● ▲ ‖ ✕ ? –）用固定寬度 1.1em，小字時符號和文字黏在一起 | 改成符號後面留 0.35em 間距（專案欄是 0.4em） |
| 手機上英文的配額數字從中間斷行（`41.6k /` 換行 `40.0k`） | `.gs b` 不換行，數字整組換到下一行 |

在實際頁面上確認沒問題的部分：

- **六個級別：**卡片、專案欄、專案頁、等你確認的橘色卡上都分得出來；擋下的兩級在橘色卡上反白。
- **手機直式：**頁首三個窗口、配額條、卡片的守門行都沒有溢出。
- **英文標籤：**最長的「Far over budget, all work stopped 126%」在 390px 寬的卡片裡放得下。
- **「（agent 自訂）」：**接在配額後面，中英都正常。

## 3. 主廚相關畫面

CSS 已經加進 `caimander/board.css`（`.fc`、`.gd.chef`、`.gx`）。HTML 由 dev 照下面的寫法輸出。

### 3.1 主廚開的卡（`"from": "chef"`）

卡片標題後面加一個小標籤：灰色細框、灰字、不填底、不加符號。級別用的是青、琥珀、叫號色和 ● ▲ ‖ ✕ ? – 這些符號，標籤一個都不用，所以不會被看成級別。中文寫「主廚開卡」，英文寫「From chef」（對應欄位 `from`）。標題和標籤之間要有一個半形空格，標籤被擠到下一行時才會靠左對齊：

```html
<summary>Login times out on slow networks <span class="fc">主廚開卡</span><small>demo-pm</small>…</summary>
```

- **點開的卡片：**詳細列表在「代號」後面加一列 `<dt>開卡</dt><dd>主廚</dd>`。
- **專案頁：**「等你拍板」卡的標題寫成 `<b>標題 <span class="fc">主廚開卡</span></b>`；「全部任務」表格的標題後面也加同一個標籤。
- **等你確認的橘色卡：**標籤自動改成淡橘字、淡橘框，比卡片標題的白字低一階。
- **其他值：**`from` 不是 `"chef"`，或沒有這個欄位時，什麼都不顯示。這個欄位只供顯示，不影響排序、額度或守門。

### 3.2 主廚本週的額度（專案頁）

放在「本週配額與用量」那一區，專案配額條的下面、「讀取快取另計」的上面。用跟專案同一套級別（`g-ok` 到 `g-stop`、`g-stale`），再加上 `chef`：

```html
<div class="gd chef g-ok">
  <div class="gl"><span class="gk">主廚本週額度・用量正常 13%</span><span class="gv">41.2k / 300.0k</span></div>
  <span class="gt" role="img" aria-label="主廚本週額度已用 13%"><i style="width:11.4%"></i></span>
  <p class="gx">其中用在這個專案 8.4k・主廚開的卡 1 張</p>
</div>
```

- **長條寬度：**跟專案一樣，`min(百分比 / 1.2, 100)%`。
- **何時顯示：**只有 config 裡有 `guard.agent_budgets.chef`，而且主廚本週在這個專案用過 token 或開過卡時才顯示。其他專案的專案頁不放，避免每一頁都多一塊。
- **主廚被擋下時：**到 hold 或 stop 時，整塊跟專案一樣變成叫號色，但不加說明句。主廚只是協助的角色，提高它的額度不急，所以不在專案頁放「怎麼辦」。

### 3.3 文案 key（建議）

| key | zh-Hant | en |
|---|---|---|
| `card.from_chef` | 主廚開卡 | Opened by chef |
| `card.from` | 開卡 | Opened by |
| `card.from.chef` | 主廚 | chef |
| `guard.chef` | 主廚本週額度・{label} | Chef this week · {label} |
| `guard.chef_here` | 其中用在這個專案 {used}・主廚開的卡 {n} 張 | {used} of it on this project · {n} cards opened by the chef |
| `guard.chef_aria` | 主廚本週額度已用 {p}% | {p}% of the chef's weekly allowance used |

`{label}` 沿用 `guard.ok` 到 `guard.stop` 的文字，例如「用量正常 13%」。`guard.chef_here` 的張數要處理單複數（1 card / 2 cards）。

## 4. 要 dev 改的地方

| # | 項目 | 狀態 |
|---|---|---|
| 1 | 過舊說明句的時間寫錯（「已經 42 分鐘前 沒收到用量」） | 已修（8eecfe1）：句子改成「最後一次收到用量是 {age}…」 |
| 2 | 中文說明句和設定方法之間多一個空白 | 已修：新增 `guard.gap`，中文是空字串，英文是一個空白 |
| 3 | 解析 `from`，輸出「主廚開卡」標籤，`board --json` 帶上 `from` | 留到 chef-impl |
| 4 | `Usage` 帶 `agent_budgets` 的用量，專案頁輸出主廚額度 | 留到 chef-impl |
| 5 | 專案頁「等你拍板」的卡沒有守門行 | 已修；渲染後發現守門行被 `.dw b` 撐成大字分行，這次把規則改成 `.dw>b`（只改 CSS） |
| 6 | 讀取快取是 0 時顯示「0.00M」 | 已修：顯示「0」 |
| 7 | 詳細列「Token 7 天」和守門行對不起來 | 已修：兩邊用同一個數字，守門行改寫「7 天配額」「7 天已用」 |

dev 改動或新增的文案 key（照 8fef8e2 的 `caimander/i18n.py`）：

| key | zh-Hant | en |
|---|---|---|
| `guard.budget` | 7 天配額 <b>{used} / {limit}</b> | 7-day budget <b>{used} / {limit}</b> |
| `guard.card_used`（新） | 7 天已用 <b>{used}</b> | 7-day use <b>{used}</b> |
| `guard.gap`（新） | （空字串） | 一個空白 |
| `guard.help.stale` | 最後一次收到用量是 {age}，… | The last usage came in {age}, … |
| `guard.say_deny` | …，所以這一步先擋下。請告訴使用者。 | … so this step was stopped. Please tell the user. |

`guard.say_deny` 不再附 `guard allow` 指令，加額度的方法只寫在 README。`chef_mock()` 等 `from` 欄位做好後再刪。

## 4.1 第二輪（guard-core 195dd46）

渲染腳本多了三種情況，每一頁都會出現：

- **「守門記憶被清掉」：**放進 `Usage.notes`。
- **「守門新納管」：**放進 `Usage.notes`。
- **agent 自訂的卡：**用到 124%，`own` 額度，`self: true`。

截圖的寬度是 1440 和 390，中英文都看過。

在實際頁面上看起來沒問題的：

- **兩則提示：**出現在頁首下方的「需要留意」列，灰底、不用警示色。手機上會換行，沒有溢出。
- **agent 自訂的卡：**最高只到 g-warn（琥珀色 ▲），不會變成叫號色。

要 dev 改的：

| # | 項目 | 建議 |
|---|---|---|
| 8 | 已修（9b044fb）：agent 自訂的卡超過 100% 時，標籤仍寫「配額快用完 124%」或「Running low 124%」，數字和字面互相矛盾 | 超過 100% 改用另一個 key：`guard.self_over`，zh「超過自訂額度 124%，只提醒」，en「Over its own budget 124%, reminder only」。樣式維持 g-warn |
| 9 | 已修（9b044fb）：「守門新納管：lab-pm」出現在所有專案頁，包括跟 lab-pm 無關的 kiwi-docs | 看板上保留；專案頁只在這個 agent 屬於該專案時顯示 |

## 4.2 第三輪（guard-core 4074959：門檻 80／100／110）

- **門檻同步：**`design/guard.md`、`guard.css`、`guard.html` 都改成 110%。長條的刻度在 72.73% 和 90.91%，寬度是 `min(百分比 / 1.1, 100)%`，說明句照 i18n 的新文字。
- **頁首「守門資料停了」：**`guard.stalled` 改成獨立的叫號色橫帶，設計見 `design/guard.md` 5.1；CSS 是 `.stall`，已加進 `caimander/board.css`。渲染腳本裡的 `stall_mock()` 先把它從「需要留意」搬出來示範。

要 dev 改的：

| # | 項目 | 建議 |
|---|---|---|
| 10 | `guard.stalled` 現在是「需要留意」列裡的第一個 `<span>`，跟其他灰色提示混在一起 | 從 `items` 拿出來，在 `<div class="probs">` 前面另外輸出 `<div class="stall" role="status"><div class="wrap">{guard.stalled}</div></div>`。沒有其他提示時，就只有這條，不輸出空的「需要留意」。做好後刪掉 `stall_mock()` |
| 11 | 專案頁沒有這條橫帶，只有配額區的 g-stale 虛線框 | 可選：專案頁也輸出同一條橫帶。不做也可以，因為專案頁的配額區已經有過舊的說明句 |

## 4.3 第四輪（guard-core 83ec53a）

dev 做好了 (10)(11)：`board.stall_band()` 在總看板和專案頁都輸出 `.stall` 橫帶，所以 `stall_mock()` 已經刪掉。渲染腳本另外加了守門資料時間在未來 5 分鐘的看板和專案頁（`board-future`、`p-acme-web-future`）。

- **橫帶：**看起來正常。「守門資料停了：它的時間在未來（這台電腦的時間對嗎？）…」中英文都看過，桌機一行，390 寬三行，「?」框沒有被擠掉。

要 dev 改的：

| # | 項目 | 建議 |
|---|---|---|
| 12 | 時間在未來時，卡片和配額區的標籤讀起來不通：「用量暫時不明・時間不對時」「Usage unknown for now · at a wrong time」 | `age.off` 改成 zh「時間有誤」、en「clock is off」 |
| 13 | 專案頁配額區的說明句把 `age.off` 套進 `guard.help.stale`，變成「最後一次收到用量是 時間不對時，…」「The last usage came in at a wrong time, …」 | 時間在未來時改用新的 `guard.help.stale_off`：zh「用量資料的時間在未來，可能是這台電腦的時間不對，所以這裡的數字可能不準，這段時間也不會自動暫停任何工作。請確認電腦時間，並讓 caimander 保持執行。」en「The usage data is dated in the future, so this computer's clock may be wrong and these numbers may be off; nothing is paused automatically meanwhile. Check the clock and keep caimander running.」 |

## 5. 文件

README 中英兩版的「用量守門」：開頭沿用 dev 的版本（防手滑、提醒，不防故意繞過；卡片額度只是提醒；新納管；手動解除；高水位只是加高門檻；exit code 2），接著是六個步驟的安裝、被擋下時怎麼辦、排錯表，最後一段說明哪些只是減速、不是鎖。

- **兩語對齊：**中英兩版段落一一對應，排錯表的列數和順序相同，包含「守門新納管」和「守門記憶被清掉」兩列。表裡引用的訊息，照 `caimander/i18n.py` 裡實際的文字寫。
- **不重抄格式：**格式只連到 SPEC（卡片的 `budget` 欄位見 SPEC 第 3 節）。設定鍵只連到「設定」那張表，不重抄。

主廚的 README 草稿放在 feat/chef 的 `skills/chef/README.md`。
